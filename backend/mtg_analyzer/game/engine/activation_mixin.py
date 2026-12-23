"""The game engine: turn/phase/step loop, actions, goldfish (docs/02 R4.*).

Reference: docs/requirements/02_MVP_USECASES_REVISED.md R4.1-R4.3 (Game Loop, Priority,
Action Validation), UC3 (Goldfisch), docs/07 PART 1/8.

`RulesEngine` is the toolbox of rules primitives; `GameEngine` is the
loop that drives it: it walks a `TurnSequence`, opens priority windows in
which the stack resolves (RULE 117/608), runs step bodies (untap, draw,
combat damage, cleanup), and exposes validated player actions (play a
land, cast a spell, attack) plus a `legal_actions` query the UI/bot can
ask instead of guessing (docs/02 R4.3 — the frontend has no such check
today). `run_goldfish_turn` wires those together into a solo auto-turn
(UC3).
"""

from __future__ import annotations

import itertools
from math import prod
from dataclasses import replace
from contextlib import contextmanager
from typing import Any, Optional

from ...models.cards.card import Card
from ...models.cards.interchangeable_names import matching_name_keys
from ...models.game.emblem import Emblem
from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import GameState, StackItem
from ...models.mana.mana_cost import ManaCost
from ...models.game.player import Player
from .. import combat, condition_query, loyalty_activations, continuous, cost_referents, durations, face_down, static_conditions, variants
from ...models.decks import formats as game_format
from ...models.decks.formats import GameFormat, get_format
from ..costs import (
    DISCARD_HAND,
    DISCARD_FILTER_SAME_NAME,
    discard_filter_matches_card,
    DISCARD_X,
    EXILE_FROM_GRAVEYARD_X,
    PAY_LIFE_COMMANDER_COLORS,
    PAY_LIFE_HALF_UP,
    PAY_LIFE_X,
    PAY_ENERGY_X,
    REMOVE_COUNTERS_ALL,
    REMOVE_COUNTERS_ANY,
    REMOVE_COUNTERS_ANY_KIND,
    REMOVE_COUNTERS_X,
    RETURN_SELF_TO_HAND,
    SACRIFICE_COUNT_ANY,
    SACRIFICE_COUNT_X,
    TAP_OTHERS_X,
    SACRIFICE_ENCHANTED,
    ActivationCost,
    parse_activation_cost,
)
from ..effects.core import ActivatedAbility
from ..rules.triggers_mixin import _has_suspend
from ..mana_abilities import (
    hand_mana_abilities_for,
    mana_abilities_for,
    option_label,
    restriction_predicate_for_activation,
    restriction_predicate_for_cast,
    validate_color_split,
)
from ..phases import GamePhase, GameStep, default_turn_sequence
from ..rules_engine import RulesEngine
from ..targeting import (
    TargetSpec,
    ability_target_specs,
    all_requirements_satisfiable,
    chooser_requirement_entry,
    chooser_requirement_satisfiable,
    effects_target_specs,
    legal_targets,
    partition_targets,
    requirements_with_targets,
    per_player_target_groups,
    target_rounds,
    validate_that_player_groups,
    with_chooser_slots,
    add_target_budget_metadata,
    resolved_count,
    target_group_within_budget,
    spell_target_specs,
)
from ..graveyard_cast import graveyard_cast_grant_for
from ..top_library import (
    may_cast_flash_from_top_of_library,
    may_cast_spell_from_top_of_library,
    may_play_land_from_top_of_library,
    top_library_life_payment_required,
)

#: PAR-165: the steps that precede the declare attackers step (RULE 508.1) in a turn -- untap/upkeep/draw (RULE 501-504),
#: precombat main (RULE 505.1) and beginning of combat (RULE 507). Anything later is "after attackers are declared".
BEFORE_ATTACKERS_STEPS = frozenset({"untap", "upkeep", "draw", "main1", "begin_combat"})

def _names_other(word: str) -> bool:
    """Whether a cost's permanent word says "another"/"other" (ENG-51) —
    "Sacrifice another creature", "Sacrifice two other creatures", "Tap
    another untapped creature you control": the source can't pay it."""
    return word.startswith("other_") or word == "another"


#: Maximum hand size enforced at cleanup (RULE 402.2 / 514.1).


class ActivationMixin:
    """Activated abilities: legality, cost payment, the cost-choice families."""

    def _activation_probe_targets(self, player, source, ability):
        """Possible targets for a target-dependent activation-cost probe."""
        reduction = ability.cost.dynamic_reduction or {}
        if not (reduction.get("if_targets") or reduction.get("per_target_value")) and not any(
            static.params.get("first_targeting_own_creature") or static.params.get("targets_source")
            or static.params.get("per_target_value") or static.params.get("if_targets")
            for static in continuous._battlefield_static_abilities(self.state)
        ):
            return []
        return continuous.TargetProbe(
            self.state.find_object(option.get("instance_id"))
            for spec in ability_target_specs(ability)
            for option in legal_targets(self.state, player.id, spec, source=source)
        )

    def can_activate(
        self,
        player: Player,
        source: GameObject,
        ability: ActivatedAbility,
        x: int = 0,
        tap_choices: Optional[list[Any]] = None,
        sacrifice_choice: Optional[int] = None,
        discard_choices: Optional[list[int]] = None,
        hand_card_choices: Optional[list[int]] = None,
        assume_mana_available: bool = False,
        sacrifice_also_choice: Optional[int] = None,
        return_choices: Optional[list[int]] = None,
        counter_choice: Optional[tuple[int, str]] = None,
        targets: Optional[list[Any]] = None,
    ) -> bool:
        """Whether ``player`` may activate ``ability`` of ``source`` right now.

        Requires ``source`` to be a permanent ``player`` controls carrying the
        ability, and every part of its cost to be payable (RULE 602.2a):
        mana, tapping/untapping the source, a life/discard/counter payment,
        and a legal thing to sacrifice. ``discard_choices`` is the same RULE
        602.1 cost-choice shape as ``sacrifice_choice``, for a plain
        "discard N cards" cost component (`_resolve_discard_cost`);
        ``hand_card_choices`` is its sibling for a "put a card from your hand
        on top of your library" cost component (Penance, MEC-30 —
        `_resolve_put_hand_card_cost`). Both ``None`` fall back to an
        auto-pick. ``return_choices`` selects the controlled permanents for
        singular subtype or counted return-to-hand costs.

        A ``discard_self`` cost (Channel/Cycling, RULE 702.29/28.2h) or
        ``exile_self_from_hand`` is activated from *hand* — the
        ability still uses the stack like any other (unlike the mana-ability
        shortcut `activate_hand_mana_ability` uses), so it goes through this
        same path with a hand-zone legality check instead.

        ``assume_mana_available`` (default ``False``) — see `can_cast`'s
        identical parameter: skips only the mana-pool payability check,
        everything else about the cost (sacrifice, tap-others, life, …)
        still enforced normally. A read-only probe, never used by
        `activate_ability`'s own real legality gate.
        """
        # RULE 702.61b (Legolas's Quick Reflexes, MEC-43): a split second
        # spell on the stack blocks activating anything but a mana ability —
        # which never reaches `can_activate` at all (see `continuous.
        # split_second_active`'s own docstring), so no exemption is needed.
        if continuous.split_second_active(self.state):
            return False
        granted_visit = getattr(ability, 'granted_zone_incarnation', None)
        if granted_visit is not None and source.zone_incarnation != granted_visit:
            return False  # RULE 400.7: an off-battlefield grant belongs to one zone visit.
        if ability.cost.activation_zones:
            # RULE 113.6/602.2a: a printed multi-zone permission is one ability.
            # Battlefield control and off-battlefield ownership remain distinct.
            zone = getattr(source.zone, "value", source.zone)
            if zone not in ability.cost.activation_zones:
                return False
            if zone == "battlefield":
                if source not in self.state.permanents() or source.controller_id != player.id:
                    return False
            elif source.owner_id != player.id or source not in getattr(player, zone):
                return False
        elif ability.cost.discard_self or ability.cost.exile_self_from_hand:
            if source not in player.hand or source.owner_id != player.id:
                return False
        elif ability.cost.hand_zone:
            # Talon Gates of Madara-shaped "{N}: Put this card from your
            # hand onto the battlefield." — activated from hand like
            # `discard_self`, but the source ends up on the battlefield
            # rather than being discarded as the cost.
            if source not in player.hand or source.owner_id != player.id:
                return False
        elif ability.cost.graveyard_zone:
            # PAR-10: "Return this card from your graveyard to the
            # battlefield[, tapped]." — activated *from* the graveyard,
            # the same "not a battlefield permanent" carve-out `discard_self`
            # gets for the hand.
            if source not in player.graveyard or source.owner_id != player.id:
                return False
        elif isinstance(source, Emblem):
            # RULE 114.4 — an emblem's own activated ability (MEC-8) "functions
            # in the command zone": no permanent, no tap/summoning-sickness
            # state, just membership + controller like every other emblem
            # ability family (`continuous.py`'s static scan, `_collect_triggers`).
            if source not in player.emblems or source.controller_id != player.id:
                return False
        elif source not in self.state.permanents():
            return False  # RULE 702.26c: a phased-out permanent's abilities can't be activated
        elif source.controller_id != player.id and not (
            ability.cost.any_player_may_activate
            or getattr(ability.cost, "only_opponents_may_activate", False)
        ):
            # "Any player may activate this ability." (Mercenaries, MEC-30)
            # is a standing exception to the ordinary "controller only"
            # eligibility gate — the ability's *effect* still protects
            # whoever actually activates it (RULE 602.2b), not this
            # permanent's own controller; see `GameContext.
            # resolving_controller_id`. "Only your opponents may activate this
            # ability." (Oft-Nabbed Goat) widens it the same way, minus the
            # controller themselves — handled by the next branch.
            return False
        elif source.controller_id == player.id and getattr(
            ability.cost, "only_opponents_may_activate", False
        ):
            # Oft-Nabbed Goat: this permanent's own controller is the one
            # player who *can't* activate it.
            return False
        if ability not in source.activated_abilities and ability not in source.granted_activated_abilities:
            return False
        if getattr(source, "loses_all_abilities", False):
            return False  # RULE 613.7f: Humility/Dress Down stripped its abilities
        if continuous.activation_prohibited(self.state, source, is_loyalty_ability=ability.cost.is_loyalty):
            # RULE 602: "Activated abilities of artifacts can't be
            # activated." (Collector Ouphe/Stony Silence/Null Rod) — the
            # single choke point both this validation and `legal_actions`'s
            # offer list already go through.
            return False
        if combat.is_detained(source):
            # RULE 701.35b: a detained permanent's activated abilities can't
            # be activated. (Mana abilities go through `tap_for_mana`, not
            # here — a detained permanent's mana ability staying usable is a
            # known minor deviation, no detain target in the cache has one.)
            return False
        limit = 1 if ability.once_per_turn else ability.per_turn_limit
        if (limit and ability._last_activated_turn == self.state.internal_turn.number
                and (ability.once_per_turn or ability._activations_this_turn >= limit)):
            return False
        once_key = id(ability)
        used_once = getattr(source, "used_once_per_game_abilities", set())
        same_description = [a for a in source.activated_abilities if a.description == ability.description]
        if getattr(ability, "once_per_game", False) and (
            once_key in used_once
            or (len(same_description) == 1 and ability.description in used_once)
        ):
            # PAR-28 / RULE 702.177a: Exhaust & Power-up — "Activate only
            # once." A per-ability, per-game cap keyed on the ability's own
            # printed text (a card with two exhaust abilities tracks them
            # separately); recorded in `activate_ability`, never reset.
            return False
        if ability.cost.is_loyalty and not self._can_activate_loyalty(player, source):
            return False
        if ability.cost.sorcery_speed_only and not self._sorcery_speed_ok(player) and not continuous.instant_activation_timing(
            self.state, player, getattr(ability.cost, "attach_kind", None)
        ):
            # RULE 602.5d: "activate only as a sorcery" holds unless a static (Forge Anew) allows instant timing.
            return False
        if ability.cost.only_during_your_turn and not self._only_during_your_turn_ok(player):
            return False
        if ability.cost.only_before_attackers and not self._before_attackers_declared_ok(player):
            return False
        if ability.cost.not_during_combat and not self._not_during_combat_ok():
            return False
        if ability.cost.activation_condition and not static_conditions.condition_holds(
            ability.cost.activation_condition, self.state, source=source, controller_id=player.id
        ):
            # PAR-10: "…and only if `<condition>`." — the same RULE 613.6
            # whitelist a permanent's own "as long as" static is checked
            # against, evaluated live rather than cached (Hall of Oracles'
            # own instant/sorcery-this-turn flag can flip mid-turn).
            return False
        if ability.cost.class_level is not None and not self._can_activate_class_level(
            source, ability.cost.class_level
        ):
            return False
        if targets is None:
            # A legal-action probe has no announced picks yet. Check whether
            # a legal own-creature target exists; real activations pass their
            # exact picks, including an explicit empty list.
            targets = self._activation_probe_targets(player, source, ability)
        return self._can_pay_activation_cost(
            player, source, ability.cost, x, tap_choices=tap_choices,
            sacrifice_choice=sacrifice_choice, sacrifice_also_choice=sacrifice_also_choice, discard_choices=discard_choices,
            hand_card_choices=hand_card_choices, return_choices=return_choices, counter_choice=counter_choice,
            assume_mana_available=assume_mana_available,
            targets=targets,
        )
    def _sorcery_speed_ok(self, player: Player) -> bool:
        """RULE 117.1a-style sorcery-speed timing: the controller's main
        phase, an empty stack, and it being that player's turn — the same
        shape `can_play_land`/`can_cast`'s sorcery branch already check."""
        return (
            player is self.state.active_player
            and self._in_main_phase()
            and not self.state.stack
        )
    def _only_during_your_turn_ok(self, player: Player) -> bool:
        """RULE 602.5d's "Activate only during your turn." — wider than
        `_sorcery_speed_ok`: still legal at instant speed with a non-empty
        stack or outside the controller's own main phase, only ruled out on
        someone else's turn (Wishclaw Talisman-shaped)."""
        return player is self.state.active_player
    def _before_attackers_declared_ok(self, player: Player) -> bool:
        """PAR-165 "Activate only during your turn, before attackers are
        declared." — the controller's own turn, in a step that precedes the
        declare attackers step (RULE 508.1): beginning phase, precombat main
        (RULE 505) or beginning of combat (RULE 507). A whitelist, so every
        later step of any (extra) combat and the postcombat main are out."""
        return (
            self._only_during_your_turn_ok(player)
            and self.state.current_step in BEFORE_ATTACKERS_STEPS
        )
    def _not_during_combat_ok(self) -> bool:
        """RULE 602.5d's "You can't activate this ability during combat."
        (PAR-30, Djinn of Infinite Deceits) — the only phase this flag
        rules out; still legal on anyone's turn, at any other phase, with a
        non-empty stack."""
        return self.state.current_phase != "combat"
    def _can_activate_loyalty(self, player: Player, source: GameObject) -> bool:
        """Timing gate for a permanent's loyalty ability (RULE 606.2–3).

        Ordinarily only at sorcery speed; a `conditional_flash` (The
        Wandering Emperor's "you may activate loyalty abilities any time
        you could cast an instant" while it entered this turn) grants
        instant-speed activation instead, while its condition holds. Only
        once per turn per permanent either way.
        """
        conditional_flash = getattr(source, "conditional_flash", None)
        has_conditional_flash = (
            conditional_flash is not None
            and condition_query.conditional_flash_holds(conditional_flash, source, self.state)
        )
        from ..emblem_permissions import loyalty_instant_timing
        has_conditional_flash = has_conditional_flash or loyalty_instant_timing(self.state, player)
        return (
            # RULE 606.2: the loyalty cost defines the ability, not the
            # source's printed or derived type (Luxior and granted abilities).
            (self._sorcery_speed_ok(player) or has_conditional_flash)
            # RULE 606.3: once per turn per planeswalker unless Oath of Teferi / The Chain Veil raise the limit.
            and source.loyalty_activations_this_turn < loyalty_activations.loyalty_activation_limit(self.state, player)
        )
    def _can_activate_class_level(self, source: GameObject, target_level: int) -> bool:
        """RULE 717.4c: a Class's level-up ability may only be activated when
        the Class's current level is exactly one less than the ability's
        level — levels can't be skipped or repeated."""
        return source.counters.get("class_level", 0) == target_level - 1
    def _ability_target_requirements(
        self, player: Player, ability: ActivatedAbility, source: GameObject,
        mode: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """Target requirements of an activated ability, with legal options —
        the same shape `_cast_action` uses for spells (RULE 602.2b / 115).

        Reads `GameEffect.target_specs` (not ``target_spec``) so a single
        effect announcing two requirements — "target creature you control
        fights another target creature", Ulvenwald Tracker — offers both,
        and carries the same ``count``/cross-target keys
        `targeting.requirements_with_targets` gives the cast path, so the
        board's targeting rounds behave identically for an ability.

        ``mode`` (RULE 700.2, MEC-43): for a modal ability, ``ability.
        effects`` is empty — the real requirements live on the chosen
        mode's own effects instead (`_modal_activate_actions` always
        passes this; a non-modal ability ignores it)."""
        specs = (
            effects_target_specs(ability.modes[mode]["effects"], ability_source=True)
            if ability.modes and mode is not None
            else ability_target_specs(ability)
        )
        out: list[dict[str, Any]] = []
        for spec in target_rounds(self.state, player.id, source, specs)[0]:
            if spec.chooser:
                # MEC-118: an opponent picks this one, so the activator is never asked (RULE 601.2c).
                blocked = chooser_requirement_entry(self.state, player.id, spec, source)
                if blocked is not None:
                    out.append(blocked)
                continue
            mana_value_from_x = bool(spec.spell_filter and spec.spell_filter.get("mana_value") == "x")
            offered_spec = spec
            if mana_value_from_x:
                # RULE 602.2b/601.2b-c: the UI announces X before targets.
                # Offer the union across payable X, retaining every other
                # restriction; filtering at source.x_paid (or only max X)
                # would hide legal lower-X originals before announcement.
                offered_spec = replace(spec, spell_filter={
                    key: value for key, value in spec.spell_filter.items() if key != "mana_value"
                })
            max_value_from_cost = ability.cost.exile_others_total_mana_value_x and spec.max_mana_value == 'x'
            if max_value_from_cost:
                offered_spec = replace(spec, max_mana_value=self._max_x_for_activation_cost(player, source, ability.cost))
            options = legal_targets(self.state, player.id, offered_spec, source=source)
            if max_value_from_cost:
                options = [{**option, 'mana_value': self.state.find_object(option['instance_id']).mana_value}
                           for option in options]
            if mana_value_from_x:
                max_x = self._max_x_for_activation_cost(player, source, ability.cost)
                values = {item.obj.instance_id: item.obj.mana_value for item in self.state.stack
                          if item.kind == "spell" and item.obj is not None}
                options = [{**option, "mana_value": values[option["instance_id"]]}
                           for option in options
                           if option.get("instance_id") in values
                           and ability.cost.minimum_x <= values[option["instance_id"]] <= max_x]
            entry = {
                "kind": spec.kind,
                "optional": spec.optional,
                # RULE 601.2c — see `targeting.resolved_count`.
                "count": resolved_count(spec, self.state, player.id, source),
                "label": spec.label(),
                "options": options,
                "distinct_controllers": spec.distinct_controllers,
                "distinct_from_others": spec.distinct_from_others,
                "polarity": spec.polarity,
            }
            if mana_value_from_x:
                entry["mana_value_from_x"] = True
            if max_value_from_cost:
                entry['max_mana_value_from_x'] = True
            add_target_budget_metadata(self.state, spec, entry)
            # ENG-30: "N or M target X" range — see `TargetSpec.count_max`.
            if spec.count_max is not None:
                entry["count_max"] = spec.count_max
            out.append(entry)
        return out
    def _max_x_for_activation_cost(
        self, player: Player, source: GameObject, cost: "ActivationCost"
    ) -> int:
        """The highest legal ``x`` for an ability whose cost announces X via
        mana (``{X}``), a "Remove X counters"/"Remove any number of
        counters" clause, or both at once (Chamber Sentry/Marath-shaped,
        where the *same* announced X pays both) — the merged bound is the
        stricter of whichever components are actually variable.
        """
        bound: Optional[int] = None
        if cost.exile_others_total_mana_value_x:
            return max(self._exile_value_cost_sums(player, source, cost), default=0)
        if cost.discard_mana_value_x and not cost.mana.has_variable:
            # RULE 202.3 / 602.2b: with no {X} to pay, X is the mana value of the card discarded as the cost (Kozilek,
            # the Great Distortion), so the costliest card in hand bounds it.
            return max((obj.mana_value for obj in self._discard_cost_pool(player, exclude=source)), default=0)
        if cost.pay_energy == PAY_ENERGY_X:
            bound = player.counters.get("energy", 0)
        if cost.exile_from_graveyard == EXILE_FROM_GRAVEYARD_X:
            pool = self._activation_graveyard_exile_pool(player, source, cost)
            available = (max((sum(obj.owner_id == owner for obj in pool)
                              for owner in {obj.owner_id for obj in pool}), default=0)
                         if cost.exile_from_graveyard_single else len(pool))
            bound = available if bound is None else min(bound, available)
        if cost.mana.has_variable:
            mana_bound = self._max_x_for_mana(player, source, cost.mana, cost.x_spend_color, cost=cost)
            bound = mana_bound if bound is None else min(bound, mana_bound)
        if cost.remove_counters is not None and cost.remove_counters[1] in (
            REMOVE_COUNTERS_X, REMOVE_COUNTERS_ANY,
        ):
            counters_bound = self._removable_counter_total(player, source, cost)
            bound = counters_bound if bound is None else min(bound, counters_bound)
        if cost.sacrifice_count and cost.sacrifice_count[0] == SACRIFICE_COUNT_X:
            # ENG-49: "Sacrifice X lands" — X can't exceed what there is to give up.
            sacrifice_bound = len(self._sacrifice_count_pool(player, cost.sacrifice_count[1], source, cost.sacrifice_with_self))
            bound = sacrifice_bound if bound is None else min(bound, sacrifice_bound)
        if cost.sacrifice_count_mana_value_x:
            # RULE 107.3 / 601.2b (MEC-173): X is the mana value of the permanent sacrificed, so it cannot exceed the
            # greatest mana value among the permanents that could pay.
            values = [int(o.mana_value or 0) for o in self._sacrifice_count_pool(player, cost.sacrifice_count[1], source)]
            value_bound = max(values, default=0)
            bound = value_bound if bound is None else min(bound, value_bound)
        if cost.reveal_x_color:
            # RULE 107.1b + 701.20a: X cannot exceed the cards of that colour there are to show.
            reveal_bound = len(self._reveal_cost_pool(player, cost))
            bound = reveal_bound if bound is None else min(bound, reveal_bound)
        if cost.tap_others and cost.tap_others[0] == TAP_OTHERS_X:
            tap_bound = len([obj for obj in self._tap_others_pool(player, source, cost.tap_others[1])
                             if not (cost.taps_self and obj is source)])
            bound = tap_bound if bound is None else min(bound, tap_bound)
        # RULE 602.2b: helper taps replace mana in the final activation cost.
        if cost.help_pay_kind == "tap_creatures_for_generic":
            mana = self._reduced_activation_mana(source, cost.mana, cost, activating_player_id=player.id)
            bound = min(bound or 0, mana.resolved_value)
        return bound if bound is not None else 0
    @staticmethod
    def _activation_mana_with_x(cost: "ActivationCost", x: int) -> "ManaCost":
        """``cost``'s mana with ``{X}`` resolved — colour-locked when it says "Spend only `<colour>` mana on X"."""
        if not cost.mana.has_variable:
            return cost.mana
        return cost.mana.with_x_colored(x, cost.x_spend_color) if cost.x_spend_color else cost.mana.with_x(x)

    def _max_x_for_mana(
        self, player: Player, source: GameObject, mana: "ManaCost", x_color: Optional[str] = None,
        cost: Optional["ActivationCost"] = None,
    ) -> int:
        bound = player.mana_pool.total()
        if cost is not None:
            # RULE 601.2f / 107.3f: the activation's own reductions and taxes apply to the total, X included, so a
            # larger X can be affordable. Probe at the pool bound to see how much generic they remove (best case).
            probe = self._activation_mana_with_x(cost, bound)
            net = probe.resolved_value - self._reduced_activation_mana(
                source, probe, cost, activating_player_id=player.id).resolved_value
            bound += max(0, net)
        allows_restriction = restriction_predicate_for_activation(source, has_x=True, attach_kind=getattr(cost, "attach_kind", None))
        wildcard = continuous.any_color_for_activation(self.state, player, source)
        # MEC-43: K'rrik, Son of Yawgmoth's standing "pay 2 life instead of
        # a {B} pip" permission (`continuous.life_for_mana_pip_color`).
        extra_life_color = continuous.life_for_mana_pip_color(self.state, player)
        for x in range(bound, -1, -1):
            candidate = mana.with_x_colored(x, x_color) if x_color else mana.with_x(x)
            if cost is not None:
                candidate = self._reduced_activation_mana(source, candidate, cost, activating_player_id=player.id)
            if player.mana_pool.can_pay(
                candidate,
                life_available=player.life, allows_restriction=allows_restriction,
                wildcard=wildcard, extra_life_color=extra_life_color,
            ):
                return x
        return 0
    def _chosen_color_locked_cost(
        self, source: GameObject, mana: "ManaCost"
    ) -> Optional["ManaCost"]:
        """Throne of Eldraine's colour-lock: ``mana`` re-expressed as its full
        mana value in pips of ``source``'s `chosen_color`, so the ordinary
        any-colour generic solve is forced onto that one colour (RULE
        601.2b). ``None`` while no colour has been chosen (nothing legal to
        pay with) — every real card printing this rider also has the "as ~
        enters, choose a color" ETB that sets it. Only the generic total is
        re-coloured; any card that ever paired a differently-coloured pip
        with this rider (none does today) would be mis-modeled, so it's kept
        deliberately simple rather than guessing a multi-colour split."""
        chosen = getattr(source, "chosen_color", None)
        if not chosen:
            return None
        return ManaCost.parse(("{" + chosen + "}") * mana.converted_mana_cost)
    def _reduced_activation_mana(
        self,
        source: GameObject,
        mana: "ManaCost",
        cost: Optional["ActivationCost"] = None,
        is_mana_ability: bool = False,
        targets: Optional[list[Any]] = None,
        activating_player_id: Optional[str] = None,
    ) -> "ManaCost":
        """Apply any "activated abilities cost {N} less/more to activate"
        static scoped to ``source`` (Power Artifact-shaped reduction, RULE
        601.2f-adjacent; Suppression Field/Tithe Taker-shaped *tax*, MEC-12)
        — nothing in the ordinary activation-cost path consulted either
        before this (unlike a spell's cast cost, `continuous.
        cost_reduction_for`). See `continuous.activation_cost_reduction_for`
        for the static's own "can't reduce below N mana" floor, honoured
        here by capping the reduction rather than trusting `reduce_generic`'s
        own floor-at-zero — meaningless for a tax, which only ever grows the
        cost via `increase_generic`, the same "positive reduces, negative
        increases" convention `CastingMixin._adjust_cost` already uses for a
        spell's own net.

        ``is_mana_ability`` is passed straight through to `continuous.
        activation_cost_reduction_for` so a static's "…unless they're mana
        abilities" carve-out actually exempts one; ``tap_for_mana`` is the
        only caller that ever activates one.

        ``cost.dynamic_reduction`` (Mariposa Military Base's own printed
        "costs {1} less for each rad counter you have"; Eiganjo, Seat of the
        Empire's "costs {1} less to activate for each legendary creature you
        control") is a *second*, independent reduction source — the ability's
        own cost, not a separate permanent's static — added on top before the
        floor is applied, since both would stack on a real card that had both.
        Its magnitude comes from either a player-counter ``kind`` or a
        board-reading ``count_selector`` (`continuous.count_selector`),
        whichever the cost names.
        """
        if cost is not None and cost.mana_per_source_counter:
            kind, per = cost.mana_per_source_counter
            mana = mana.increase_generic(per * source.counters.get(kind, 0))
        increase, reduction, floor = continuous.activation_cost_changes(
            self.state, source, is_mana_ability=is_mana_ability, cost=cost,
            targets_own_creature=(None if targets is None else any(
                isinstance(target, GameObject) and target.is_creature
                and target.controller_id == (activating_player_id or source.controller_id)
                for target in targets
            )),
            activating_player_id=activating_player_id, targets=targets,
        )
        colored_reduction: dict[str, int] = {}
        if cost is not None and cost.dynamic_reduction and self._own_cost_change_applies(
            source, cost.dynamic_reduction, targets,
        ):
            own = cost.dynamic_reduction
            colored_reduction = own.get("colored", {})
            per = int(own.get("generic_per", 1))
            selector = own.get("count_selector")
            if selector:
                amount = per * continuous.count_selector(self.state, source.controller_id, selector, source=source)
            elif own.get("kind"):
                try:
                    player = self.state.player_by_id(source.controller_id)
                except (KeyError, ValueError):
                    player = None
                amount = per * player.counters.get(own["kind"], 0) if player is not None else 0
            elif own.get("per_target_value"):
                # "where X is the power of the creature it targets" (Belt of Giant Strength): RULE 601.2c before 601.2f.
                amount = per * continuous._target_value(targets, str(own["per_target_value"]))
            else:
                amount = per
            if own.get("increase"):
                increase += amount  # "this ability costs {1} more to activate for each card in your hand" (Loreseeker's Stone)
            else:
                reduction += amount
        if (
            cost is not None
            and getattr(cost, "powerup_cost_reduction", False)
            and source.turn_entered == self.state.internal_turn.number
        ):
            # PAR-28 / Power-up: "Reduce the cost by its mana cost if it
            # entered this turn." — a generic reduction equal to the
            # source's own printed mana value (RULE 202.3).
            reduction += int(getattr(source, "mana_value", 0) or 0)
        # RULE 601.2f: cost increases first, then reductions; a reduction never goes below zero generic (RULE 118.7)
        # and colored requirements stay (reduce_generic only touches generic).
        if increase:
            mana = mana.increase_generic(increase)
        # RULE 107.3f: an announced {X} is part of the total a floor bounds (`resolved_value`).
        floor_total = min(floor, mana.resolved_value)  # a floor only bounds a reduction, it never adds mana
        if reduction > 0:
            mana = mana.reduce_generic(reduction)
        for color, amount in colored_reduction.items():
            mana = mana.reduce_mana_of_type(color, amount)  # RULE 118.7b/c: the excess comes off the generic part
        if floor_total and mana.resolved_value < floor_total:
            mana = mana.increase_generic(floor_total - mana.resolved_value)
        return mana
    def _own_cost_change_applies(
        self, source: GameObject, change: dict[str, Any], targets: Optional[list[Any]],
    ) -> bool:
        """Whether an ability's own "this ability costs {N} less/more to activate <gate>" (`ActivationCost.dynamic_reduction`)
        holds now: its ``active_if`` condition, and "if it targets <X>" (``if_targets``: ``min_matching_targets`` chosen
        targets that are such an object). RULE 602.2b with 601.2c/601.2f judges the targets once they
        are chosen; an offer-time probe (``None`` or a `TargetProbe`) shows the discount's best case and no tax."""
        active_if = change.get("active_if")
        if active_if and not static_conditions.condition_holds(active_if, self.state, source, source.controller_id):
            return False
        alternatives = change.get("if_targets")
        if not alternatives:
            return True
        if targets is None or (change.get("increase") and isinstance(targets, continuous.TargetProbe)):
            return not change.get("increase")
        matching = sum(1 for t in targets if continuous._spell_targets_hit([t], alternatives, self.state, source))
        return matching >= int(change.get("min_matching_targets", 1))
    def _cost_with_additions(
        self, source: GameObject, cost: "ActivationCost", is_mana_ability: bool = False,
    ) -> "ActivationCost":
        """``cost`` plus the non-mana costs that "... abilities of <group> cost an additional ... to activate" statics add
        (MEC-138, RULE 601.2f / 602.2b). A mana ability already carries them (`mana_abilities.mana_abilities_for`), so
        only an ordinary activation adds them here."""
        if is_mana_ability:
            return cost
        return cost.with_additional_costs(continuous.additional_activation_costs(self.state, source, cost=cost))

    def _can_pay_activation_cost(
        self,
        player: Player,
        source: GameObject,
        cost: "ActivationCost",
        x: int,
        tap_choices: Optional[list[Any]] = None,
        sacrifice_choice: Optional[int] = None,
        discard_choices: Optional[list[int]] = None,
        hand_card_choices: Optional[list[int]] = None,
        assume_mana_available: bool = False,
        is_mana_ability: bool = False,
        sacrifice_also_choice: Optional[int] = None,
        return_choices: Optional[list[int]] = None,
        counter_choice: Optional[tuple[int, str]] = None,
        targets: Optional[list[Any]] = None,
    ) -> bool:
        cost = self._cost_with_additions(source, cost, is_mana_ability)
        if cost.additional_cost_unpayable:
            return False
        if x < cost.minimum_x:
            return False
        if cost.help_pay_kind == "tap_creatures_for_generic" and x > self._max_x_for_activation_cost(player, source, cost):
            return False
        if cost.activation_condition and not static_conditions.condition_holds(
            cost.activation_condition, self.state, source=source, controller_id=player.id,
        ):
            return False
        # {T} needs an untapped source; {Q} a tapped one. Either symbol also
        # needs a non-summoning-sick source unless it has haste (RULE 302.6,
        # 602.5e, 702.10b) — the same rule the mana-tap path enforces.
        if cost.taps_self and (source.tapped or self._summoning_sick_for_tap(source)):
            return False
        if cost.untaps_self and (not source.tapped or self._summoning_sick_for_tap(source)):
            return False
        mana = self._activation_mana_with_x(cost, x)
        mana = self._reduced_activation_mana(source, mana, cost, is_mana_ability=is_mana_ability,
                                             targets=targets, activating_player_id=player.id)
        if cost.help_pay_kind == "tap_creatures_for_generic":
            mana = mana.reduce_generic(x)
        if cost.spend_only_chosen_color:
            # Throne of Eldraine-shaped colour-lock: the whole mana cost must
            # be paid with mana of the source's chosen colour (RULE 601.2b) —
            # modeled by requiring that many pips of `chosen_color` instead
            # of the ordinary any-colour generic solve.
            locked = self._chosen_color_locked_cost(source, mana)
            if locked is None:
                return False  # no chosen colour at all — not a mana-availability question
            if not assume_mana_available and not player.mana_pool.can_pay(
                locked, life_available=player.life
            ):
                return False
        elif mana.symbols and not assume_mana_available:
            allows_restriction = restriction_predicate_for_activation(source, has_x=cost.mana.has_variable, attach_kind=cost.attach_kind)
            wildcard = continuous.any_color_for_activation(self.state, player, source)
            # MEC-43: K'rrik, Son of Yawgmoth's standing "pay 2 life instead
            # of a {B} pip" permission (`continuous.life_for_mana_pip_color`).
            extra_life_color = continuous.life_for_mana_pip_color(self.state, player)
            if not player.mana_pool.can_pay(
                mana, life_available=player.life, allows_restriction=allows_restriction, wildcard=wildcard,
                extra_life_color=extra_life_color,
            ):
                return False
        # Yasharn, Implacable Earth (MEC-40): "Players can't pay life or
        # sacrifice nonland permanents to cast spells or activate
        # abilities." — same choke point as `_can_pay_additional_cast_cost`'s
        # own check, checked before the ordinary payability gates below.
        if cost.pay_life and continuous.cost_restricted(self.state, "pay_life"):
            return False
        if cost.sacrifice and cost.sacrifice != "land" and continuous.cost_restricted(
            self.state, "sacrifice_nonland_permanent"
        ):
            return False
        if cost.sacrifice_count_mana_value_x and cost.sacrifice_count[1].removeprefix("other_") != "land" and (
            continuous.cost_restricted(self.state, "sacrifice_nonland_permanent")
        ):
            return False
        if self._uses_sacrifice_group(cost) and continuous.cost_restricted(
            self.state, "sacrifice_nonland_permanent"
        ) and not (source.is_land and all(word == "land" for word in self._sacrifice_slot_words(cost, x) or ["?"])):
            return False  # PAR-232: Yasharn also stops "sacrifice ~ and a creature" (any nonland among the victims)
        if cost.pay_life and player.life < self._life_cost(player, cost):
            return False
        if cost.pay_energy:
            amount = x if cost.pay_energy == PAY_ENERGY_X else cost.pay_energy
            if amount < 0 or player.counters.get("energy", 0) < amount:
                return False
        if cost.discard and cost.discard != DISCARD_HAND:
            count = x if cost.discard == DISCARD_X else cost.discard
            # A random discard (RULE 701.8d) isn't the payer's pick — only the
            # hand size matters.
            choices = None if cost.discard_random else discard_choices
            if self._resolve_discard_cost(
                player, count, choices, exclude=source, filter_word=cost.discard_filter,
                name=source.name, matching_names=cost.discard_matching_names, different_names=cost.discard_different_names,
                mana_value=x if cost.discard_mana_value_x else None,
            ) is None:
                return False
        if cost.discard_self and source not in player.hand:
            return False
        exile_count = x if cost.exile_from_graveyard == EXILE_FROM_GRAVEYARD_X else cost.exile_from_graveyard
        if cost.exile_from_graveyard == EXILE_FROM_GRAVEYARD_X and (
            x < 0 or (hand_card_choices is not None and len(hand_card_choices) != x)
        ):
            return False
        if exile_count and len(
            self._activation_graveyard_exile_candidates(player, source, exile_count, cost, x, hand_card_choices)
        ) < exile_count:
            # ENG-49: "Exile two cards from your graveyard" (Grim Lavamancer).
            return False
        if cost.bottom_self_from_graveyard and (source not in player.graveyard or source.owner_id != player.id):
            return False
        if cost.exile_self and source not in (
            player.graveyard if cost.graveyard_zone else self.state.battlefield
        ):
            # ENG-49: "Exile this card from your graveyard" is paid from the
            # graveyard the ability is activated from.
            return False
        if cost.put_hand_card_on_library:
            if self._resolve_put_hand_card_cost(player, hand_card_choices) is None:
                return False
        if self._uses_sacrifice_group(cost):
            # PAR-232 / RULE 602.2b: every slot needs its own distinct legal permanent (the source too when it is
            # sacrificed with them); the picks, if announced, ride in `tap_choices` like `sacrifice_count`'s.
            if self._sacrifice_group_plan(
                player, source, cost, x, chosen_ids=tap_choices,
                first_id=sacrifice_choice, second_id=sacrifice_also_choice,
            ) is None:
                return False
        elif cost.sacrifice and self._sacrifice_candidate(
            player, source, cost.sacrifice, chosen_id=sacrifice_choice
        ) is None:
            return False
        if not self._uses_sacrifice_group(cost) and cost.sacrifice_also and self._sacrifice_pair(
            player, source, cost, chosen_id=sacrifice_choice, chosen_second_id=sacrifice_also_choice
        ) is None:
            return False  # Jarad: "a Swamp and a Forest" must be two different permanents
        if cost.exile_creature and self._exile_creature_candidate(
            player, chosen_id=sacrifice_choice
        ) is None:
            return False
        if cost.collect_evidence > 0 and self.rules._evidence_selection(
            player, cost.collect_evidence, self._evidence_picks(cost, hand_card_choices), exclude=source,
        ) is None:
            return False  # RULE 701.59a / 602.2b: the announced cards must be the player's own and reach the total
        if cost.forage and not self.rules.forage_possible(player, exclude=source):
            return False
        forage_picks = self._evidence_picks(cost, hand_card_choices) if cost.forage else None
        if forage_picks is not None and self.rules._forage_selection_from_picks(player, forage_picks, exclude=source) is None:
            return False  # RULE 701.61a / 602.2b: the announced Food or three cards must be the player's own
        if cost.blight and not (self.rules.blight_possible(player) and self.rules._blight_choice_valid(player)):
            return False  # RULE 602.2b: the announced creature must be one the activator controls
        if cost.return_to_hand == RETURN_SELF_TO_HAND:
            if source not in self.state.battlefield:
                return False
        elif cost.return_to_hand and self._return_to_hand_candidate(
            player, cost.return_to_hand, return_choices, cost.return_to_hand_state,
        ) is None:
            return False
        if cost.unattach_self and source.attached_to is None:
            return False
        if cost.tap_grant_source_id is not None:
            grant_source = self.state.find_object(cost.tap_grant_source_id)
            if (grant_source not in self.state.permanents() or grant_source.tapped
                    or grant_source.zone_incarnation != cost.tap_grant_source_incarnation):
                return False
        if cost.unattach_grant_source_id is not None:
            grant_source = self.state.find_object(cost.unattach_grant_source_id)
            if grant_source is None or getattr(grant_source, "attached_to", None) is None:
                return False
        if cost.remove_counters and self._counter_removal_plan(player, source, cost, x, counter_choice) is None:
            # RULE 601.2b analogue for an X/"any number" amount; "remove all"
            # of zero is a legal, empty payment (RULE 602.1's "sacrifice all
            # <x>" precedent). See `_counter_removal_plan`.
            return False
        if cost.exert_self and source not in self.state.battlefield:
            return False
        if cost.mill and len(player.library) < cost.mill:
            # ENG-51: a cost must be paid in full (RULE 118.3).
            return False
        if cost.exile_graveyard_top and self._graveyard_top_candidate(player, cost) is None:
            return False
        if cost.exile_hand_cards and self._resolve_pool_cost(
            self._exile_hand_cost_pool(player, source, cost), cost.exile_hand_cards, hand_card_choices,
        ) is None:
            return False
        if cost.put_opponent_exile_to_graveyard and self._resolve_pool_cost(
            self._opponent_exile_pool(player), 1, hand_card_choices,
        ) is None:
            # RULE 118.3 / 602.2b: no eligible card, or a pick outside the opponent-owned exile pool, is no payment.
            return False
        if cost.tap_attached:
            host = self._attached_host(source)
            if host is None or host.tapped:
                return False
        if cost.return_to_hand_count:
            count, word = cost.return_to_hand_count
            if self._resolve_pool_cost(self._return_count_pool(player, word), count, return_choices) is None:
                return False
        if cost.tap_others:
            count, subtype = cost.tap_others
            count = x if count == TAP_OTHERS_X else count
            if self._resolve_tap_others(player, source, count, subtype, tap_choices, exclude_source=cost.taps_self, shared_creature_type=cost.tap_shared_creature_type) is None:
                return False
        if cost.untap_others:
            count, word = cost.untap_others
            if self._resolve_pool_cost(self._untap_others_pool(player, source, word, cost), count, tap_choices) is None:
                return False
        if cost.reveal_x_color or cost.reveal_shared_color:
            if self._resolve_reveal_cost(player, cost, x, hand_card_choices) is None:
                return False
        if cost.crew_power:
            if self._resolve_crew_cost(player, source, cost.crew_power, tap_choices) is None:
                return False
        if cost.tap_total_power is not None:
            if self._resolve_crew_cost(player, source, cost.tap_total_power, tap_choices, plain_power=True) is None:
                return False
        if cost.saddle_power:
            # RULE 702.171a (Guardian Sunmare, MEC-40) — identical pool
            # shape to `crew_power` just above, reusing the same resolver.
            if self._resolve_crew_cost(player, source, cost.saddle_power, tap_choices, crewing=False) is None:
                return False
        if cost.station:
            # RULE 702.184a: "Tap another untapped creature you control" —
            # an exact-count-one choice from `_crew_pool`'s own "other
            # untapped creatures you control" pool (see `_resolve_station_
            # cost`), unlike `crew_power`/`saddle_power`'s threshold-sized
            # subset just above.
            if self._resolve_station_cost(player, source, tap_choices) is None:
                return False
        if cost.sacrifice_count and not self._uses_sacrifice_group(cost):
            # Reuses the `tap_others` cost's own `tap_choices` slot for its
            # chosen instance ids — no printed card needs both a
            # `tap_others` and a `sacrifice_count` cost component at once,
            # so one "which N did the player pick" parameter suffices
            # rather than growing this already-long signature further.
            count, subtype = cost.sacrifice_count
            if count == SACRIFICE_COUNT_X:
                # RULE 601.2b analogue (Grim Hireling, MEC-43): the amount
                # is the ability's own announced ``x``, mirroring
                # `remove_counters`'s `REMOVE_COUNTERS_X` just above — a
                # negative announced X is never legal to pay.
                if x < 0:
                    return False
                count = x
            if self._resolve_sacrifice_count(
                player, count, subtype, tap_choices, source,
                mana_value=x if cost.sacrifice_count_mana_value_x else None,
            ) is None:
                return False
        if cost.exile_others:
            # Mechtitan Core: "Exile ~ and four other artifact creatures and/or Vehicles you control" — the picks reuse
            # `tap_choices` (as `sacrifice_count` does); the source itself is never one of them.
            chosen = self._resolve_other_exile_cost(player, source, cost, x, tap_choices)
            if chosen is None:
                return False
        if cost.sacrifice_all_lands and any(obj.cant_be_sacrificed_this_turn
                for obj in self.state.permanents_controlled_by(player.id) if obj.is_land):
            return False
        if cost.exile_instant_or_sorcery_spell:
            if self._resolve_pool_cost(self._exile_spell_cost_pool(player), 1, tap_choices) is None:
                return False
        if cost.exile_top_of_library and len(player.library) < cost.exile_top_of_library:
            return False
        if cost.exile_self_from_hand and (source not in player.hand or source.owner_id != player.id):
            return False
        # A minus loyalty ability can't be activated for more loyalty than the
        # planeswalker has (RULE 606.5c / 118.5).
        loyalty_change = cost.loyalty - x if cost.loyalty_is_x else cost.loyalty  # [-X] carries 0 plus any added [+N]
        if loyalty_change is not None and loyalty_change < 0 and source.loyalty < -loyalty_change:
            return False
        return True
    def _tap_others_pool(self, player: Player, source: GameObject, subtype: str) -> list[GameObject]:
        """Every untapped permanent of type ``subtype`` ``player`` controls,
        eligible to pay a "Tap N untapped <type>s you control" cost
        (Birchlore Rangers, Heritage Druid) — **including the ability's own
        source**, since the printed text doesn't say "other" (RULE 602.1;
        the real card lets Birchlore Rangers tap itself as one of the two).
        Not gated by summoning sickness: RULE 302.6 only restricts a
        permanent's own {T}-cost ability, not being tapped to pay a
        *different* ability's cost. This is the full candidate pool the
        player picks from — see `_resolve_tap_others` for the actual choice.

        ``subtype`` is usually a real creature subtype ("Elves"), but a
        RULE 118.9 alt-cast cost can also print the bare main type ("tap an
        untapped creature you control", Dark Triumph's own "cycle"
        siblings) — `continuous.has_subtype` alone would never match that
        (a main type isn't a subtype), so `has_card_type` is tried too.
        """
        if subtype == "conspire":
            from ...models.cards.card_colors import effective_colors

            colors = effective_colors(source)
            return [
                obj for obj in self.state.permanents_controlled_by(player.id)
                if obj.is_creature and not obj.tapped and colors.intersection(effective_colors(obj))
            ]
        return [
            o for o in self.state.permanents_controlled_by(player.id)
            # ENG-51: the shared permanent-phrase matcher — a subtype, a main
            # type, or a qualified/either-type phrase ("legendary creature",
            # "artifact or creature"); "another" leaves the source out.
            # (the source lets a "named ~" phrase read the ability source's own name, RULE 201.2)
            if not o.tapped and continuous.matches_permanent_word(o, subtype, source)
            and not (o is source and _names_other(subtype))
        ]
    def _tap_cost_choice(
        self, player: Player, source: GameObject, cost: "ActivationCost"
    ) -> dict[str, Any]:
        """The offer-time UI shape for a `tap_others` cost: how many to pick
        (``count``) and the full eligible pool (``options``) — the player
        picks exactly ``count`` of them (RULE 602.1's cost *choice*, not an
        engine auto-pick; see `_resolve_tap_others`)."""
        count, subtype = cost.tap_others
        pool = [obj for obj in self._tap_others_pool(player, source, subtype)
                if not (cost.taps_self and obj is source)]
        if cost.tap_shared_creature_type:
            viable = {kind for obj in pool for kind in continuous.creature_types_of(obj)
                      if sum(kind in continuous.creature_types_of(other) for other in pool) >= count}
            pool = [obj for obj in pool if continuous.creature_types_of(obj) & viable]
        return {
            "count": "x" if count == TAP_OTHERS_X else count,
            'shared_creature_type': cost.tap_shared_creature_type,
            "options": [{"instance_id": o.instance_id, "name": o.name,
                         **({'creature_types': sorted(continuous.creature_types_of(o))}
                            if cost.tap_shared_creature_type else {})} for o in pool],
        }
    def _resolve_tap_others(
        self,
        player: Player,
        source: GameObject,
        count: int,
        subtype: str,
        chosen_ids: Optional[list[Any]],
        *, exclude_source: bool = False, shared_creature_type: bool = False,
    ) -> Optional[list[GameObject]]:
        """The permanents to actually tap for a `tap_others` cost.

        ``chosen_ids`` is the player's own pick (instance ids) — this is a
        real cost *choice*, not something the engine should auto-decide, so
        an interactive caller always supplies it. ``None`` falls back to an
        auto-pick of the first ``count`` eligible permanents, for
        non-interactive callers (tests, the goldfish auto-player). See
        `_resolve_pool_cost` for the shared "choose N from a pool" logic.
        """
        pool = [obj for obj in self._tap_others_pool(player, source, subtype)
                if not (exclude_source and obj is source)]
        if shared_creature_type:
            if chosen_ids is None:
                for kind in sorted({kind for obj in pool for kind in continuous.creature_types_of(obj)}):
                    matching = [obj for obj in pool if kind in continuous.creature_types_of(obj)]
                    if len(matching) >= count:
                        return matching[:count]
                return None
            chosen = self._resolve_pool_cost(pool, count, chosen_ids)
            return chosen if chosen and set.intersection(*(continuous.creature_types_of(obj) for obj in chosen)) else None
        return self._resolve_pool_cost(pool, count, chosen_ids)
    def _untap_others_pool(
        self, player: Player, source: GameObject, word: str, cost: "ActivationCost",
    ) -> list[GameObject]:
        """PAR-247: the tapped permanents ``player`` controls that match an "Untap N tapped <phrase> you control" cost.
        With a ``{Q}`` in the same cost the source is already untapped by it (RULE 701.26b: an untapped permanent
        can't be untapped again), so it is not a candidate -- and it can't be one while still untapped either."""
        return [
            o for o in self.state.permanents()
            if ((o.controller_id != player.id) if cost.untap_others_scope == 'opponents'
                else (o.controller_id == player.id))
            and o.tapped and continuous.matches_permanent_word(o, word, source)
            and not (o is source and cost.untaps_self)
        ]

    def _untap_cost_choice(self, player: Player, source: GameObject, cost: "ActivationCost") -> dict[str, Any]:
        """The offer-time shape of an untap-others cost: the `tap_cost` shape (``count`` + ``options``, answered with
        ``tap_choices``) flagged ``untap`` so the board words the prompt as an untap."""
        count, word = cost.untap_others
        return {
            "count": count, "untap": True,
            "options": [{"instance_id": o.instance_id, "name": o.name}
                        for o in self._untap_others_pool(player, source, word, cost)],
        }

    @staticmethod
    def _reveal_cost_pool(player: Player, cost: "ActivationCost") -> list[GameObject]:
        """PAR-247: the cards in ``player``'s hand that can be shown for "Reveal X <colour> cards from your hand"."""
        if cost.reveal_shared_color:
            viable_colors = {color for color in 'WUBRG'
                             if sum(color in card.colors for card in player.hand) >= cost.reveal_shared_color}
            return [card for card in player.hand if card.colors & viable_colors]
        return [c for c in player.hand if continuous.matches_permanent_word(c, cost.reveal_x_color)]

    def _resolve_reveal_cost(
        self, player: Player, cost: "ActivationCost", x: int, chosen_ids: Optional[list[int]],
    ) -> Optional[list[GameObject]]:
        """The ``x`` cards revealed for a "Reveal X <colour> cards" cost (RULE 701.20a), or ``None`` when X is negative
        or the pick is not exactly ``x`` distinct cards of that colour in hand. ``chosen_ids`` is the player's pick;
        without one the first ``x`` eligible cards stand in (tests, bots)."""
        if cost.reveal_shared_color:
            count = cost.reveal_shared_color
            pool = self._reveal_cost_pool(player, cost)
            if chosen_ids is None:
                return next((matching[:count] for color in 'WUBRG'
                             if len(matching := [card for card in pool if color in card.colors]) >= count), None)
            chosen = self._resolve_pool_cost(pool, count, chosen_ids)
            return chosen if chosen and set.intersection(*(card.colors for card in chosen)) else None
        if x < 0:
            return None
        return self._resolve_pool_cost(self._reveal_cost_pool(player, cost), x, chosen_ids)

    def _reveal_cost_choice(self, player: Player, cost: "ActivationCost") -> dict[str, Any]:
        """The offer-time shape of a reveal-X cost: ``count`` is the announced ``x``; the board answers with
        ``hand_card_choices`` (the cards stay in hand, so the same pool serves every X)."""
        return {
            "count": cost.reveal_shared_color or "x", "color": cost.reveal_x_color,
            "shared_color": bool(cost.reveal_shared_color),
            "options": [{"instance_id": c.instance_id, "name": c.name, 'colors': sorted(c.colors)}
                        for c in self._reveal_cost_pool(player, cost)],
        }

    @staticmethod
    def _crew_station_base_power(obj: GameObject) -> int:
        multiplier = prod(int(entry.get("count", 1))
                          for entry in combat.combat_restrictions(obj, "crew_station_power_multiplier"))
        return max(0, obj.power or 0) * multiplier

    @classmethod
    def _crew_power_of(cls, obj: GameObject, crewing: bool = True) -> int:
        """What ``obj`` contributes toward a Crew N (or, with ``crewing=False``, Saddle N) cost: its power plus any
        "crews Vehicles / saddles Mounts as though its power were N greater" bonus (the Pilot token, RULE 702.122a /
        702.171a). The bonus is a cost contribution only; it never changes the creature's real power (RULE 208.1)."""
        kind = "crew_power_bonus" if crewing else "saddle_power_bonus"
        bonus = sum(int(e.get("count", 0)) for e in combat.combat_restrictions(obj, kind))
        base = cls._crew_station_base_power(obj) if crewing else max(0, obj.power or 0)
        return base + bonus

    def _crew_pool(self, player: Player, source: GameObject, *, crewing: bool = True) -> list[GameObject]:
        """Every untapped creature ``player`` controls other than ``source``
        itself — RULE 702.122a's "any number of **other** untapped creatures
        you control" — eligible to crew a Vehicle. Not gated by summoning
        sickness (RULE 302.6, same reasoning as `_tap_others_pool`: crewing
        taps a creature to pay a *different* permanent's cost, not activate
        its own {T} ability).
        """
        return [
            o for o in self.state.permanents_controlled_by(player.id)
            if o is not source and o.is_creature and not o.tapped
            and (not crewing or not combat.has(o, "cant_crew"))
        ]
    def _crew_cost_choice(
        self, player: Player, source: GameObject, cost: "ActivationCost"
    ) -> dict[str, Any]:
        """The offer-time UI shape for a `crew_power` cost: the required
        power threshold and the full eligible pool, each with its own live
        power — the player picks *any subset* summing to at least
        ``power_required``, unlike `_tap_cost_choice`'s exact ``count``."""
        pool = self._crew_pool(player, source)
        return {
            "power_required": cost.crew_power,
            "options": [
                {"instance_id": o.instance_id, "name": o.name, "power": self._crew_power_of(o)}
                for o in pool
            ],
        }
    def _resolve_crew_cost(
        self,
        player: Player,
        source: GameObject,
        power_required: int,
        chosen_ids: Optional[list[Any]],
        crewing: bool = True,
        plain_power: bool = False,
    ) -> Optional[list[GameObject]]:
        """The creatures to actually tap for a `crew_power` cost (RULE
        702.122a's "total power N or greater") — an "any number from a
        pool" choice sized by a power *threshold*, unlike
        `_resolve_pool_cost`'s exact ``count``.

        ``chosen_ids`` is the player's own pick — validated against the
        pool and required to meet the threshold, never trimmed or padded
        (RULE 602.1: any *legal* subset is the player's own choice, not the
        engine's to second-guess). ``None`` falls back to an auto-pick for
        non-interactive callers (tests, the goldfish auto-player): the
        fewest creatures, highest power first, that reach the threshold —
        so an automated caller doesn't tap more of the board than it has to.
        """
        pool = self._crew_pool(player, source, crewing=crewing and not plain_power)
        # RULE 702.171a: a Saddle cost reads only a saddle bonus ("saddles Mounts … as though its power were N greater").
        power_of = lambda o: int(o.power or 0) if plain_power else self._crew_power_of(o, crewing)  # noqa: E731
        by_id = {o.instance_id: o for o in pool}
        if chosen_ids is not None:
            chosen: list[GameObject] = []
            seen: set[Any] = set()
            for iid in chosen_ids:
                if iid in seen or iid not in by_id:
                    return None
                seen.add(iid)
                chosen.append(by_id[iid])
            if sum(power_of(o) for o in chosen) < power_required:
                return None
            return chosen
        ranked = sorted(pool, key=power_of, reverse=True)
        auto_chosen: list[GameObject] = []
        total = 0
        for o in ranked:
            if total >= power_required:
                break
            auto_chosen.append(o)
            total += power_of(o)
        return auto_chosen if total >= power_required else None
    def _station_cost_choice(self, player: Player, source: GameObject, cost: "ActivationCost") -> dict[str, Any]:
        """The offer-time UI shape for a `station` cost (RULE 702.184a): an
        exact count of one, from `_crew_pool`'s own "other untapped
        creatures you control" pool (reused unchanged — RULE 702.184a's own
        pool is worded identically to Crew's) — the same ``count``/
        ``options`` shape `_tap_cost_choice` uses, just sourced from the
        pool that excludes the source itself."""
        pool = self._crew_pool(player, source, crewing=False)
        return {
            "count": 1,
            "options": [
                {"instance_id": o.instance_id, "name": o.name, "power": self._crew_station_base_power(o)}
                for o in pool
            ],
        }
    def _resolve_station_cost(
        self, player: Player, source: GameObject, chosen_ids: Optional[list[Any]]
    ) -> Optional[list[GameObject]]:
        """The single creature to tap for a `station` cost (RULE 702.184a)
        — `_crew_pool`'s own "other untapped creatures you control" pool
        (excludes ``source`` itself, unlike `_tap_others_pool`'s "including
        the ability's own source" convention — RULE 702.184a's "**another**
        untapped creature" is explicit), resolved with `_resolve_pool_cost`'s
        exact-count-one choice rather than `_resolve_crew_cost`'s
        any-subset-meeting-a-threshold one."""
        pool = self._crew_pool(player, source, crewing=False)
        return self._resolve_pool_cost(pool, 1, chosen_ids)
    def _sacrifice_count_pool(
        self, player: Player, subtype: str, source: Optional[GameObject] = None, exclude_source: bool = False,
    ) -> list[GameObject]:
        """Every permanent of type ``subtype`` ``player`` controls, eligible
        to pay a "Sacrifice N `<type>`s" cost (Samwise Gamgee's "Sacrifice
        three Foods:") — the `sacrifice_count` sibling of `_tap_others_pool`,
        subtype-matched the same way (`continuous.has_subtype`) rather than
        `_matches_sacrifice_type`'s broad main-type words, since a printed
        count always names a specific subtype (Food/Clue/Treasure/a
        creature type), never a main type."""
        return [
            o for o in self.state.permanents_controlled_by(player.id)
            # ENG-49: through the sacrifice-type matcher, so a main type
            # ("Sacrifice two lands") pays too; a subtype word still ends up
            # at its `continuous.has_subtype` fallback.
            if self._matches_sacrifice_type(o, subtype, state=self.state, source=source)
            # ENG-51: "Sacrifice two other creatures" — never the source. PAR-232: nor when the source is itself
            # sacrificed alongside ("2 lands and ~", RULE 701.17a: an object is sacrificed once).
            and not (o is source and (exclude_source or _names_other(subtype)))
        ]
    def _resolve_sacrifice_count(
        self, player: Player, count: int, subtype: str, chosen_ids: Optional[list[Any]],
        source: Optional[GameObject] = None, exclude_source: bool = False, mana_value: Optional[int] = None,
    ) -> Optional[list[GameObject]]:
        """The permanents to actually sacrifice for a `sacrifice_count`
        cost — the `_resolve_tap_others` counterpart for sacrifice. ``mana_value`` is the announced X of a
        "sacrifice <permanent> with mana value X" cost (RULE 601.2b / 107.3, MEC-173): only a permanent of exactly
        that mana value pays it."""
        pool = self._sacrifice_count_pool(player, subtype, source, exclude_source)
        if mana_value is not None:
            pool = [o for o in pool if int(o.mana_value or 0) == mana_value]
        return self._resolve_pool_cost(pool, count, chosen_ids)
    def _sacrifice_count_cost_choice(
        self, player: Player, cost: "ActivationCost"
    ) -> dict[str, Any]:
        """The offer-time UI shape for a `sacrifice_count` cost — the
        `_tap_cost_choice` counterpart for sacrifice."""
        count, subtype = cost.sacrifice_count
        pool = self._sacrifice_count_pool(player, subtype)
        return {
            "count": count,
            "options": [{"instance_id": o.instance_id, "name": o.name} for o in pool],
        }
    @staticmethod
    def _exile_hand_cost_pool(player: Player, source: GameObject, cost: "ActivationCost") -> list[GameObject]:
        """RULE 602.2b: the hand cards that may pay an "exile a [nonland] card from your hand" cost -- any card but the
        source itself that has the cost's quality (RULE 205.2 types; `ActivationCost.exile_hand_filter`)."""
        return [c for c in player.hand if c is not source
                and (not cost.exile_hand_filter or continuous.matches_permanent_word(c, cost.exile_hand_filter, source))]

    @staticmethod
    def _resolve_pool_cost(
        pool: list[GameObject], count: int, chosen_ids: Optional[list[Any]]
    ) -> Optional[list[GameObject]]:
        """RULE 602.1's "choose N from a pool" resolution, shared by every
        cost component that picks N objects from a candidate list
        (`_resolve_tap_others`'s tap-others, `_resolve_discard_cost`'s plain
        discard-N): ``chosen_ids`` is the player's own pick (instance ids),
        validated against ``pool``; ``None`` falls back to an auto-pick of
        the first ``count`` eligible objects, for non-interactive callers
        (tests, the goldfish auto-player). Returns ``None`` (not payable /
        not a valid choice) if fewer than ``count`` are eligible, or
        ``chosen_ids`` doesn't name exactly ``count`` distinct eligible
        objects.
        """
        if chosen_ids is None:
            return pool[:count] if len(pool) >= count else None
        if len(chosen_ids) != count or len(set(chosen_ids)) != count:
            return None
        by_id = {o.instance_id: o for o in pool}
        chosen = [by_id[i] for i in chosen_ids if i in by_id]
        return chosen if len(chosen) == count else None
    @staticmethod
    def _offers_sacrifice_choice(cost: "ActivationCost") -> bool:
        """Whether the board should prompt for which permanents pay ``cost``'s sacrifice (RULE 602.1): any
        "Sacrifice a <type>" other than the source itself, or a counted group with a printed number (an announced X
        has no slot count until the player says it)."""
        counted = bool(cost.sacrifice_count) and cost.sacrifice_count[0] != SACRIFICE_COUNT_X and not cost.tap_others
        return bool(cost.sacrifice and cost.sacrifice != "self") or bool(cost.sacrifice_more) or counted

    @staticmethod
    def _uses_sacrifice_group(cost: "ActivationCost") -> bool:
        """Whether ``cost`` sacrifices several distinct objects at once (PAR-232): a third-or-later slot
        ("a green creature, a white creature, and a blue creature") or the source among them ("~ and another
        green creature") -- the shapes `_sacrifice_group_plan` pays; the older one-slot / pair / counted forms keep
        their own paths. An announced "any number of" count (MEC-169) is paid as a group too: its picks are the
        counted slot repeated as often as the player announced (`_announced_any_count`)."""
        return cost.sacrifices_a_group or bool(cost.sacrifice_count and cost.sacrifice_count[0] == SACRIFICE_COUNT_ANY)

    def _announced_any_count(self, cost: "ActivationCost", chosen_ids: Optional[list[Any]]) -> int:
        """RULE 107.1c / 601.2b: how many permanents the player announced for an "any number of" sacrifice -- the picks
        beyond the cost's fixed slots (zero allowed). Without announced picks (a legality probe, a caller that named
        none) nothing beyond the fixed slots is sacrificed."""
        if not (cost.sacrifice_count and cost.sacrifice_count[0] == SACRIFICE_COUNT_ANY) or chosen_ids is None:
            return 0
        return max(0, len(chosen_ids) - len(self._sacrifice_slot_words(cost, 0) or []))

    @staticmethod
    def _sacrifice_slot_words(cost: "ActivationCost", x: int, any_count: int = 0) -> Optional[list[str]]:
        """The permanent word each sacrificed object must match, in pick order: ``sacrifice``,
        ``sacrifice_also``, ``sacrifice_more``, then the counted group's word repeated (``None`` for a negative
        announced X, RULE 107.1c). ``any_count`` is the announced size of an "any number of" group (MEC-169)."""
        words = [w for w in (cost.sacrifice, cost.sacrifice_also) if w and w not in ("self", SACRIFICE_ENCHANTED)]
        words.extend(cost.sacrifice_more)
        if cost.sacrifice_count:
            count, word = cost.sacrifice_count
            count = x if count == SACRIFICE_COUNT_X else any_count if count == SACRIFICE_COUNT_ANY else count
            if count < 0:
                return None
            words.extend([word] * count)
        return words

    def _sacrifice_slot_pools(
        self, player: Player, source: GameObject, cost: "ActivationCost", x: int, any_count: int = 0,
    ) -> Optional[list[list[GameObject]]]:
        """For each pick of the sacrifice cost, every permanent ``player`` could legally sacrifice there (RULE 701.17a:
        a permanent they control that matches the slot's phrase; never the source when it is sacrificed too or the
        phrase says "another", nothing the effects have made unsacrificable)."""
        words = self._sacrifice_slot_words(cost, x, any_count)
        if words is None:
            return None
        return [
            [o for o in self.state.permanents_controlled_by(player.id)
             if self._matches_sacrifice_type(o, word, state=self.state, source=source)
             and not o.cant_be_sacrificed_this_turn
             and not (o is source and (cost.sacrifice_with_self or _names_other(word)))]
            for word in words
        ]

    def _sacrifice_group_plan(
        self, player: Player, source: GameObject, cost: "ActivationCost", x: int,
        chosen_ids: Optional[list[Any]] = None, first_id: Optional[int] = None, second_id: Optional[int] = None,
    ) -> Optional[list[GameObject]]:
        """The distinct permanents that pay a sacrifice cost with several slots, one per slot in pick order (RULE
        602.2b / 701.17), or ``None`` when it can't be paid as chosen.

        ``chosen_ids`` is the player's own pick for every slot, in order (a real cost choice, RULE 602.1): each must
        be a legal candidate of its slot and no object may fill two slots. Without it, ``first_id`` /
        ``second_id`` pin the first two slots (the long-standing pair UI) and the rest is searched -- the
        non-interactive convention (tests, bots, existence-only legality checks) every other cost choice follows."""
        any_count = self._announced_any_count(cost, chosen_ids)
        pools = self._sacrifice_slot_pools(player, source, cost, x, any_count)
        if pools is None:
            return None
        if cost.sacrifice_with_self and (
            source not in self.state.permanents() or source.cant_be_sacrificed_this_turn
        ):
            return None
        if chosen_ids is not None:
            if len(chosen_ids) != len(pools) or len(set(chosen_ids)) != len(chosen_ids):
                return None
            picks = []
            for pool, instance_id in zip(pools, chosen_ids):
                pick = next((o for o in pool if o.instance_id == instance_id), None)
                if pick is None:
                    return None
                picks.append(pick)
            return picks
        pinned = {0: first_id, 1: second_id}
        words = self._sacrifice_slot_words(cost, x, any_count) or []
        # A counted group's slots are interchangeable: take its picks in pool order (a combination, not an ordering)
        # and stop as soon as too few candidates remain, so "thirteen Blood tokens" never enumerates permutations.
        run_left = [0] * len(words)
        for slot in range(len(words) - 1, -1, -1):
            run_left[slot] = 1 + (run_left[slot + 1] if slot + 1 < len(words) and words[slot + 1] == words[slot] else 0)

        def assign(slot: int, used: list[GameObject], floor: int = 0) -> Optional[list[GameObject]]:
            if slot == len(pools):
                return used
            wanted = pinned.get(slot)
            same_as_previous = slot > 0 and words[slot - 1] == words[slot] and not (wanted or pinned.get(slot - 1))
            start = floor if same_as_previous else 0
            for index in range(start, len(pools[slot]) - (run_left[slot] if not pinned.get(slot) else 1) + 1):
                candidate = pools[slot][index]
                if candidate in used or (wanted is not None and candidate.instance_id != wanted):
                    continue
                found = assign(slot + 1, [*used, candidate], index + 1)
                if found is not None:
                    return found
            return None

        return assign(0, [])

    def _record_sacrifice_cost(
        self, source: GameObject, victim: GameObject, record: Optional[dict[str, Any]] = None,
    ) -> None:
        """RULE 608.2h last-known information about what a sacrifice cost put into the graveyard, stamped on
        ``source`` for the ability's effect to read (`sacrificed_cost_*`), then sacrifice it (RULE 701.17a: a
        sacrifice is not destruction). ``record`` is the victim's `cost_referents.referent_record` when the caller took
        the whole group's snapshots before any of them left (a simultaneous sacrifice, RULE 118.3 / 701.17a: one
        creature leaving must not change what another one's last-known power was)."""
        source.sacrificed_cost_counters = {k: v for k, v in (victim.counters or {}).items() if v and v > 0}
        source.sacrificed_cost_attached_ids = [
            o.instance_id for o in self.state.permanents() if o.attached_to == victim.instance_id
        ]
        if record is None:
            record = cost_referents.referent_record(victim)
        sacrificed_mana_value = victim.mana_value
        copiable = getattr(victim, "_front_card", victim.card)
        power, toughness = victim.power, victim.toughness
        suspected = bool(getattr(victim, "is_suspected", False))
        source.sacrificed_cost_words = continuous.last_known_words(victim, self.state)  # RULE 608.2h, before it leaves
        cost_referents.store_referents(source, "sacrificed", [record])
        self.rules.put_into_graveyard(victim)
        cost_referents.note_graveyard_visit(record, victim)
        source.sacrificed_cost_mana_value = sacrificed_mana_value
        source.sacrificed_cost_was_suspected = suspected
        source.sacrificed_cost_power = power
        source.sacrificed_cost_toughness = toughness
        source.sacrificed_cost_copiable_card = copiable

    def _sacrifice_candidate(
        self,
        player: Player,
        source: GameObject,
        what: str,
        chosen_id: Optional[int] = None,
    ) -> Optional[GameObject]:
        """A permanent ``player`` can sacrifice to pay ``what`` (RULE 701.17).

        ``"self"`` is the ability's own source — never a choice. Otherwise
        this is a genuine cost *choice* (RULE 602.1), the same shape
        `_resolve_tap_others` already uses for "tap N untapped <type>s":
        ``chosen_id`` is the player's own pick, validated against every
        legal candidate; ``None`` falls back to the first matching
        permanent, for non-interactive callers (tests, the goldfish
        auto-player) and existence-only legality checks (`legal_actions`
        offering the ability before a choice has been made yet).
        """
        if what == "self":
            # RULE 701.17: a permanent that can't be sacrificed (Quark's Treasure tokens) can't pay its own cost.
            return source if source in self.state.permanents() and not source.cant_be_sacrificed_this_turn else None
        if what == SACRIFICE_ENCHANTED:
            # ENG-51: "Sacrifice enchanted creature" — the Aura's host, and
            # only if its controller can sacrifice it (RULE 701.17a).
            host = self._attached_host(source)
            return host if host is not None and host.controller_id == player.id else None
        candidates = self._sacrifice_cost_candidates(player, source, what)
        if chosen_id is not None:
            return next((o for o in candidates if o.instance_id == chosen_id), None)
        return candidates[0] if candidates else None

    def _sacrifice_cost_candidates(self, player: Player, source: GameObject, what: str) -> list[GameObject]:
        """Every permanent ``player`` could sacrifice to pay a plain "sacrifice a ``what``" cost (RULE 701.17a); the pool
        a cast offer lists so the caster picks (RULE 601.2b) and `_sacrifice_candidate` validates against."""
        return [
            obj
            for obj in self.state.permanents_controlled_by(player.id)
            if self._matches_sacrifice_type(obj, what, state=self.state, source=source)
            # "You can't sacrifice those creatures this turn." (Call for Aid)
            and not obj.cant_be_sacrificed_this_turn
            # ENG-51: "Sacrifice another creature" — never the source itself.
            and not (obj is source and _names_other(what))
        ]
    def _sacrifice_pair(
        self, player: Player, source: GameObject, cost: "ActivationCost", chosen_id: Optional[int] = None,
        chosen_second_id: Optional[int] = None,
    ) -> Optional[tuple[GameObject, GameObject]]:
        """Two *distinct* permanents paying "Sacrifice a `<A>` and a `<B>`" (``cost.sacrifice`` and
        ``cost.sacrifice_also``, RULE 701.17), or ``None``. A permanent of both types (a Swamp Forest) can pay
        either half but never both, so every first pick is tried against a second one."""
        pool = [o for o in self.state.permanents_controlled_by(player.id) if not o.cant_be_sacrificed_this_turn]
        firsts = [o for o in pool if self._matches_sacrifice_type(o, cost.sacrifice, state=self.state, source=source)
                  and (chosen_id is None or o.instance_id == chosen_id)]
        for first in firsts:
            second = next((o for o in pool if o is not first
                           and (chosen_second_id is None or o.instance_id == chosen_second_id)
                           and self._matches_sacrifice_type(o, cost.sacrifice_also, state=self.state, source=source)), None)
            if second is not None:
                return first, second
        return None

    def _exile_creature_candidate(
        self, player: Player, chosen_id: Optional[int] = None,
    ) -> Optional[GameObject]:
        """A creature ``player`` controls, eligible to pay an
        ``exile_creature`` cost (Food Chain, MEC-40 — "Exile a creature you
        control: …") — the exile-cost sibling of `_sacrifice_candidate`,
        reusing the same "chosen id, or first candidate" shape and the same
        ``sacrifice_choice`` UI slot (no printed card needs both an
        ordinary ``sacrifice`` *and* an ``exile_creature`` cost at once).
        """
        candidates = [
            obj for obj in self.state.permanents_controlled_by(player.id) if obj.is_creature
        ]
        if chosen_id is not None:
            return next((o for o in candidates if o.instance_id == chosen_id), None)
        return candidates[0] if candidates else None
    def _sacrifice_cost_choice(
        self, player: Player, cost: "ActivationCost", source: Optional[GameObject] = None,
    ) -> dict[str, Any]:
        """The offer-time UI shape for a ``sacrifice`` cost: every legal
        candidate, so the player can pick which permanent pays it instead of
        the engine auto-choosing (RULE 602.1) — the `_sacrifice_candidate`
        counterpart to `_tap_cost_choice`. Never called for ``"self"``,
        which isn't a choice."""
        candidates = [
            obj
            for obj in self.state.permanents_controlled_by(player.id)
            if cost.sacrifice
            and self._matches_sacrifice_type(obj, cost.sacrifice, state=self.state, source=source)
            and not obj.cant_be_sacrificed_this_turn
            and not (obj is source and _names_other(cost.sacrifice))
        ]
        if cost.sacrifice_also:
            candidates = [o for o in candidates if self._sacrifice_pair(player, source, cost, chosen_id=o.instance_id)]
        result = {"options": [{"instance_id": o.instance_id, "name": o.name} for o in candidates]}
        any_number = bool(cost.sacrifice_count) and cost.sacrifice_count[0] == SACRIFICE_COUNT_ANY
        # MEC-169: an "any number of" group lists its one counted slot once; the board repeats it as often as the player
        # announces (RULE 601.2b), zero allowed, and answers with every pick in `tap_choices`.
        slots = self._sacrifice_slot_pools(player, source, cost, 0, 1 if any_number else 0) if source is not None else None
        if slots is not None and (self._uses_sacrifice_group(cost) or cost.sacrifice_count) and (
            cost.sacrifice_count is None or cost.sacrifice_count[0] != SACRIFICE_COUNT_X
        ):
            # PAR-232 / RULE 602.2b: one option list per pick, in pick order. The board answers with every pick
            # in `tap_choices` (the carrier `sacrifice_count`'s picks already use); `options` stays the first slot.
            result["slots"] = [
                [{"instance_id": o.instance_id, "name": o.name} for o in pool] for pool in slots
            ]
            if slots:
                result["options"] = result["slots"][0]
            if any_number:
                # The last slot is the repeatable one; a client that only reads `count` (the bots) announces none.
                result["any_number"] = True
                result["count"] = 0
            return result
        if cost.sacrifice_also:
            result["second_options"] = [{"instance_id": o.instance_id, "name": o.name}
                for o in self.state.permanents_controlled_by(player.id)
                if not o.cant_be_sacrificed_this_turn
                and self._matches_sacrifice_type(o, cost.sacrifice_also, state=self.state, source=source)]
        return result
    @staticmethod
    def _matches_sacrifice_type(
        obj: GameObject, what: str, state: Optional[GameState] = None, source: Optional[GameObject] = None,
    ) -> bool:
        if what == "casualty":
            threshold = ((source.parametric_keywords or {}).get("casualty") or {}).get("n") if source else None
            return (threshold is not None and obj.is_creature and not obj.cant_be_sacrificed_this_turn
                    and obj.power is not None and obj.power >= threshold)
        if what in ("permanent", "another"):
            return True
        if what == "modified_creature":
            # "Sacrifice a modified creature" (Sephiroth, Fallen Hero) — RULE 700.9: a counter, an Equipment, or an Aura its controller controls.
            if not obj.is_creature:
                return False
            return continuous.is_modified(state, obj) if state is not None else any(
                int(v or 0) > 0 for v in (obj.counters or {}).values()
            )
        if what == "creature":
            return obj.is_creature
        if what == "artifact":
            return obj.is_artifact
        if what == "enchantment":
            return obj.is_enchantment
        if what == "land":
            return obj.is_land
        if what == "creature_or_enchantment":
            # "sacrifice a creature or enchantment or pay {N}" (Betrayer's Bargain, Final Flare).
            return obj.is_creature or obj.is_enchantment
        if what == "creature_or_land":
            # "sacrifice a creature or land" (Merciless Resolve).
            return obj.is_creature or obj.is_land
        if what == "creature_or_planeswalker":
            # RULE 306/302: Tevesh Szat's "another creature or planeswalker".
            # Mirrors `rules.misc_mixin._matches_permanent_type` (the
            # effect-driven sacrifice path) — this is the cost-*payment*
            # counterpart, previously missing every compound word that
            # function already handled, so a cost using one silently fell
            # through to the "any permanent" catch-all below instead of the
            # narrower RAW-correct set.
            return obj.is_creature or obj.is_planeswalker
        if what == "creature_artifact_or_land":
            # PAR-13: "sacrifice a creature, artifact, or land" (Sandfall
            # Cell) — see `_matches_permanent_type`'s matching branch.
            return obj.is_creature or obj.is_artifact or obj.is_land
        if what == "artifact_or_creature":
            # Deadly Dispute/Costly Plunder-shaped additional cost.
            return obj.is_creature or obj.is_artifact
        # Everything else — "an artifact or creature", "a green creature"
        # (Natural Order's hand-authored `green_creature`), "a noncreature
        # artifact", "a basic land", "a creature with defender", "ten
        # nonland permanents", or a genuine subtype word (RULE 205.3,
        # "Sacrifice a Mountain") — is `costs.parse_activation_cost`'s
        # permanent-phrase encoding, read by one shared matcher (ENG-51).
        # A subtype word is matched narrowly there, never falling through to
        # "any permanent" (a latent bug MEC-12's pitch family once surfaced).
        return continuous.matches_permanent_word(obj, what, source)
    def _exile_spell_cost_pool(self, player):
        return [item.obj for item in self.state.stack
                if item.kind == 'spell' and item.obj is not None and item.controller_id == player.id
                and (item.obj.is_instant or item.obj.is_sorcery)]

    def _exile_value_cost_sums(self, player, source, cost):
        sums, nonempty = {0}, set()
        for obj in self._sacrifice_count_pool(player, cost.exile_others[1], source, exclude_source=True):
            added = {value + obj.mana_value for value in sums}
            sums.update(added)
            nonempty.update(added)
        return sorted(nonempty)

    def _resolve_other_exile_cost(self, player, source, cost, x, chosen_ids):
        if cost.craft_materials is not None:
            from ..craft import resolve_materials

            return resolve_materials(self.state, player, source, cost.craft_materials, chosen_ids)
        if cost.exile_others_total_mana_value_x:
            return self._resolve_exile_value_cost(player, source, cost, x, chosen_ids)
        count, word = cost.exile_others
        return self._resolve_sacrifice_count(player, count, word, chosen_ids, source)

    def _resolve_exile_value_cost(self, player, source, cost, x, chosen_ids):
        """RULE 602.2b: a nonempty subset of other permanents totals exactly X."""
        if x < 0:
            return None
        pool = self._sacrifice_count_pool(player, cost.exile_others[1], source, exclude_source=True)
        if chosen_ids is not None:
            if not chosen_ids:
                return None
            chosen = self._resolve_pool_cost(pool, len(chosen_ids), chosen_ids)
            return chosen if chosen and sum(obj.mana_value for obj in chosen) == x else None
        # Every permanent can contribute once. Keep a concrete subset, including
        # a real zero-value payment rather than the empty set for X=0.
        sums = {0: []}
        for obj in pool:
            for value, group in list(sums.items()):
                total = value + obj.mana_value
                if total == x:
                    return group + [obj]
                if total < x and total not in sums:
                    sums[total] = group + [obj]
        return None

    def _discard_cost_pool(
        self, player: Player, exclude: Optional[GameObject] = None,
        filter_word: Optional[str] = None, name: Optional[str] = None,
        matching_names_count: int = 0, mana_value: Optional[int] = None,
    ) -> list[GameObject]:
        """Every card in ``player``'s hand eligible to pay a plain "discard
        N cards" cost component. ``exclude`` keeps a spell's own hand copy
        of itself out of its own additional-cost pool (RULE 601.2b — it
        isn't a legal discard candidate for its own cost); unused for an
        activated ability's cost, whose source is a battlefield permanent,
        not a card in hand. ``filter_word`` (ENG-49 — Fauna Shaman's
        "discard a creature card") narrows it by a type-line word."""
        if filter_word == 'last_drawn_this_turn':
            # RULE 121.2/400.7: only the latest actual draw, and only that
            # hand visit. Losing it does not make an earlier draw eligible.
            event = next((event for event in self.state.events_this_turn()
                          if event.type == EventType.DRAW and event.get('player_id') == player.id
                          and event.get('instance_ids')), None)
            if event is None:
                return []
            instance_id = event.get('instance_ids')[-1]
            visit = (event.get('zone_incarnations') or {}).get(str(instance_id))
            return [obj for obj in player.hand if obj is not exclude
                    and obj.instance_id == instance_id and obj.zone_incarnation == visit]
        if filter_word == DISCARD_FILTER_SAME_NAME:
            # ENG-51: "Discard another card named ~" (Baru's Grandeur).
            return [c for c in player.hand if c is not exclude and c.name == name]
        pool = [
            c for c in player.hand
            if c is not exclude
            and (mana_value is None or c.mana_value == mana_value)
            and (not filter_word or discard_filter_matches_card(filter_word, c))
        ]
        if matching_names_count:
            valid_names = {name for obj in pool for name in matching_name_keys(obj.names)
                           if sum(name in matching_name_keys(other.names) for other in pool) >= matching_names_count}
            pool = [obj for obj in pool if set(matching_name_keys(obj.names)) & valid_names]
        return pool
    def _resolve_discard_cost(
        self,
        player: Player,
        count: int,
        chosen_ids: Optional[list[int]],
        exclude: Optional[GameObject] = None,
        filter_word: Optional[str] = None,
        name: Optional[str] = None,
        matching_names: bool = False, mana_value: Optional[int] = None, different_names: bool = False,
    ) -> Optional[list[GameObject]]:
        """The cards to actually discard for a plain "discard N cards" cost
        component — the `_resolve_tap_others` counterpart for discard (ENG-3:
        this used to be an unconditional back-of-hand auto-pick, ``RulesEngine.
        discard``, even though a cost is a genuine RULE 602.1 choice).

        ``chosen_ids`` is the player's own pick (instance ids); ``None``
        falls back to an auto-pick of the first ``count`` eligible cards,
        for non-interactive callers (tests, the goldfish auto-player) and
        existence-only legality checks (`legal_actions` offering the cast/
        activation before a choice has been made yet). See
        `_resolve_pool_cost` for the shared "choose N from a pool" logic
        (the same "not payable / not a valid choice" signal
        `_resolve_tap_others` uses).
        """
        pool = self._discard_cost_pool(player, exclude, filter_word, name,
                                       count if matching_names else 0, mana_value)
        if different_names:
            # RULE 201.2b/201.3: all names must exist and be pairwise disjoint.
            def find_group(remaining, chosen, used):
                if len(chosen) == count:
                    return chosen
                for index, obj in enumerate(remaining):
                    names = set(matching_name_keys(obj.names))
                    if names and not names & used:
                        found = find_group(remaining[index + 1:], chosen + [obj], used | names)
                        if found is not None:
                            return found
                return None
            if chosen_ids is None:
                return find_group(pool, [], set())
            chosen = self._resolve_pool_cost(pool, count, chosen_ids)
            return find_group(chosen, [], set()) if chosen else None
        if matching_names:
            if chosen_ids is None:
                return next((group[:count] for name in sorted({name for obj in pool for name in matching_name_keys(obj.names)})
                             if len(group := [obj for obj in pool if name in matching_name_keys(obj.names)]) >= count), None)
            chosen = self._resolve_pool_cost(pool, count, chosen_ids)
            return chosen if chosen and set.intersection(*(set(matching_name_keys(obj.names)) for obj in chosen)) else None
        return self._resolve_pool_cost(pool, count, chosen_ids)
    def _counter_holders(self, player: Player, source: GameObject, cost: "ActivationCost") -> list[GameObject]:
        """Where a "remove N counters" cost may take them from (ENG-51): the source, or the controlled permanents
        its phrase names -- plus, for "... or suspended card you own" (Rift Elemental, PAR-247), the player's exiled
        cards that carry Suspend and a time counter (RULE 702.62a)."""
        if not cost.remove_counters_from:
            return [source]
        holders = [
            o for o in self.state.permanents_controlled_by(player.id)
            if continuous.matches_permanent_word(o, cost.remove_counters_from)
            and not (cost.remove_counters_other and o is source)
        ]
        if cost.remove_counters_suspended:
            holders += [
                o for o in player.exile
                if o.owner_id == player.id and _has_suspend(o) and o.counters.get("time", 0) > 0
            ]
        return holders

    @staticmethod
    def _counter_kinds_on(cost: "ActivationCost", holder: GameObject) -> list[tuple[str, int]]:
        """The ``(kind, how many)`` rows of ``holder`` that can pay ``cost``: its one kind, either of two named kinds
        (Ion Storm's "+1/+1 counter or a charge counter"), or any kind present, most plentiful first."""
        kind = cost.remove_counters[0]
        if kind != REMOVE_COUNTERS_ANY_KIND:
            named = [kind, *([cost.remove_counters_alt_kind] if cost.remove_counters_alt_kind else [])]
            return [(k, holder.counters.get(k, 0)) for k in named if holder.counters.get(k, 0) > 0]
        return sorted(((k, n) for k, n in holder.counters.items() if n > 0), key=lambda kn: -kn[1])

    @staticmethod
    def _picks_counter_holder(cost: "ActivationCost") -> bool:
        """Whether the player chooses the permanent (and counter kind) a fixed-count counter cost comes off: one
        other holder carries them all (``from a creature you control``), as opposed to the source or a spread."""
        return bool(
            cost.remove_counters_from and not cost.remove_counters_among and cost.remove_counters
            and cost.remove_counters[1] > 0
        )

    def _counter_cost_choice(self, player: Player, source: GameObject, cost: "ActivationCost") -> dict[str, Any]:
        """The offer-time shape of a pickable counter cost: one option per ``(holder, counter kind)`` that can pay it
        (RULE 602.2b). The board answers with ``counter_choice`` (holder id) and ``counter_kind``."""
        amount = cost.remove_counters[1]
        return {
            "count": amount,
            "options": [
                {"instance_id": holder.instance_id, "counter_kind": kind,
                 "name": f"{holder.name} ({kind})" if kind != REMOVE_COUNTERS_ANY_KIND else holder.name}
                for holder in self._counter_holders(player, source, cost)
                for kind, have in self._counter_kinds_on(cost, holder) if have >= amount
            ],
        }

    def _counter_removal_plan(
        self, player: Player, source: GameObject, cost: "ActivationCost", x: int,
        counter_choice: Optional[tuple[int, str]] = None,
    ) -> Optional[list[tuple[GameObject, str, int]]]:
        """Which counters a "remove N counters" cost takes, as ``(holder,
        kind, n)`` rows, or ``None`` when it can't be paid (RULE 602.1).

        The holder is the source unless the cost names another ("from a
        creature you control" -- one permanent carries all of them; "from
        among creatures you control" -- spread over several, ENG-51). A kind
        of `REMOVE_COUNTERS_ANY_KIND` ("remove a counter from ~") takes
        whichever kinds are there, most plentiful first. A fixed count taken
        from one other holder is the player's pick (PAR-247, RULE 602.2b):
        ``counter_choice`` is ``(holder instance id, counter kind)`` and must
        name a holder and kind that can pay it, else ``None``; without a pick
        the first workable holder stands in (tests, bots, existence probes).
        """
        kind, count = cost.remove_counters
        if count == REMOVE_COUNTERS_ALL:
            return [(source, kind, source.counters.get(kind, 0))]
        amount = x if count in (REMOVE_COUNTERS_X, REMOVE_COUNTERS_ANY) else count
        if amount < 0:
            return None
        holders = self._counter_holders(player, source, cost)
        if counter_choice is not None and self._picks_counter_holder(cost):
            holder_id, picked_kind = counter_choice
            holder = next((h for h in holders if h.instance_id == holder_id), None)
            if holder is None or not any(k == picked_kind and have >= amount
                                         for k, have in self._counter_kinds_on(cost, holder)):
                return None
            return [(holder, picked_kind, amount)]

        def plan_from(candidates: list[GameObject]) -> Optional[list[tuple[GameObject, str, int]]]:
            rows: list[tuple[GameObject, str, int]] = []
            left = amount
            for holder in candidates:
                for k, have in self._counter_kinds_on(cost, holder):
                    if left <= 0:
                        break
                    n = min(have, left)
                    rows.append((holder, k, n))
                    left -= n
            return rows if left <= 0 else None

        if cost.remove_counters_among or not cost.remove_counters_from:
            return plan_from(holders)
        # One permanent must carry all of them.
        for holder in holders:
            rows = plan_from([holder])
            if rows is not None:
                return rows
        return None
    def _removable_counter_total(
        self, player: Player, source: GameObject, cost: "ActivationCost",
    ) -> int:
        """The most counters a "remove X counters" cost could take — the
        announced-X bound `_max_x_for_activation_cost` reads."""
        kind = cost.remove_counters[0]
        if cost.remove_counters_from:
            holders = [
                o for o in self.state.permanents_controlled_by(player.id)
                if continuous.matches_permanent_word(o, cost.remove_counters_from)
                and not (cost.remove_counters_other and o is source)
            ]
        else:
            holders = [source]

        def total(holder: GameObject) -> int:
            if kind == REMOVE_COUNTERS_ANY_KIND:
                return sum(n for n in holder.counters.values() if n > 0)
            return holder.counters.get(kind, 0)

        if cost.remove_counters_from and not cost.remove_counters_among:
            return max((total(h) for h in holders), default=0)
        return sum(total(h) for h in holders)
    def _graveyard_top_candidate(
        self, player: Player, cost: "ActivationCost",
    ) -> Optional[GameObject]:
        """The card an "Exile the top [`<type>`] card of your graveyard" cost
        takes (ENG-51) — the topmost (most recently put there) match."""
        for card in reversed(player.graveyard):
            if cost.exile_graveyard_top == "card" or continuous.matches_permanent_word(
                card, cost.exile_graveyard_top,
            ):
                return card
        return None
    def _attached_host(self, source: GameObject) -> Optional[GameObject]:
        """The battlefield permanent ``source`` (an Aura) is attached to."""
        host_id = getattr(source, "attached_to", None)
        host = self.state.find_object(host_id) if host_id is not None else None
        return host if host is not None and host in self.state.battlefield else None
    def _return_count_pool(self, player: Player, word: str) -> list[GameObject]:
        """Permanents ``player`` controls that can pay "Return N `<type>`s you
        control to their owner's hand" (ENG-51)."""
        return [
            o for o in self.state.permanents_controlled_by(player.id)
            if continuous.matches_permanent_word(o, word)
        ]
    def _life_cost(self, player: Player, cost: "ActivationCost") -> int:
        """The life a cost's ``pay_life`` actually charges — "half your life,
        rounded up" (ENG-51) and "the number of colors in your commanders'
        color identity" (War Room, RULE 903.4) are only known at payment."""
        if cost.pay_life == PAY_LIFE_HALF_UP:
            return -(-max(player.life, 0) // 2)
        if cost.pay_life == PAY_LIFE_COMMANDER_COLORS:
            return len(continuous.commander_color_identity(self.state, player.id))
        return cost.pay_life
    def exert_permanent(self, player: Player, obj: GameObject) -> None:
        """RULE 701.43: exert ``obj`` — it won't untap during its controller's
        next untap step (a one-time flag `_step_untap` consumes). Fires
        `EXERTED` with whether it was already exerted this turn (Combat
        Celebrant's own guard reads that). Shared by the attack declaration's
        optional exert and an "Exert ~" activation cost (ENG-51)."""
        obj.skip_next_untap = True
        already_exerted = obj.exerted_this_turn
        obj.exerted_this_turn = True
        self.state.fire_event(
            GameEvent(
                EventType.EXERTED,
                attacker=obj.name,
                player_id=player.id,
                instance_id=obj.instance_id,
                object_types=sorted(obj.type_words),
                already_exerted=already_exerted,
            )
        )
    def _activation_graveyard_exile_candidates(
        self, player: Player, source: GameObject, count: int, cost: "ActivationCost",
        x: int = 0, chosen_ids: Optional[list[int]] = None,
    ) -> list[GameObject]:
        """The graveyard cards an activated ability's "exile N [`<type>`]
        cards from your graveyard" cost exiles (ENG-49) — the cast-cost
        `_graveyard_exile_cost_candidates` pool, minus the ability's own
        source (a graveyard-zone ability's "two *other* cards")."""
        pool = self._activation_graveyard_exile_pool(player, source, cost, x)
        if chosen_ids is not None and self._picks_graveyard_exile(cost):
            # RULE 602.2b / 601.2h: the player names exactly which graveyard cards pay (`hand_card_choices` carries
            # non-hand exile payments, e.g. Primordial Mist). A wrong pick is not a payable cost.
            if len(chosen_ids) != count or len(set(chosen_ids)) != count:
                return []
            by_id = {c.instance_id: c for c in pool}
            if any(iid not in by_id for iid in chosen_ids):
                return []
            picks = [by_id[iid] for iid in chosen_ids]
            if cost.exile_from_graveyard_single and len({c.owner_id for c in picks}) != 1:
                return []  # "from a single graveyard": every card out of the same player's graveyard
            return picks
        if cost.exile_from_graveyard_single:
            # Non-interactive fallback: the first graveyard (payer's first) that holds enough matching cards.
            for owner_id in dict.fromkeys(c.owner_id for c in pool):
                same = [c for c in pool if c.owner_id == owner_id]
                if len(same) >= count:
                    return same[:count]
            return []
        # Non-interactive fallback (tests, existence probes, X-count costs): the first matching cards.
        return pool[:count]
    def _activation_graveyard_exile_pool(
        self, player: Player, source: GameObject, cost: "ActivationCost", x: int = 0,
    ) -> list[GameObject]:
        """Every graveyard card that may pay the activation's "exile N cards from your graveyard" cost: the
        filter-matching cards, never the ability's own source (a graveyard-zone ability's "two *other* cards")."""
        owners = ([player] + [p for p in self.state.players if p is not player]
                  if cost.exile_from_graveyard_single else [player])
        pool = [c for owner in owners for c in self._graveyard_exile_cost_candidates(
            owner, len(owner.graveyard), cost.exile_from_graveyard_filter,
        )]
        return [c for c in pool if c is not source
                and (not cost.exile_from_graveyard_mana_value_x or c.mana_value == x)]
    @staticmethod
    def _evidence_picks(cost: "ActivationCost", hand_card_choices: Optional[list[int]]) -> Optional[list[int]]:
        """The announced graveyard cards of a "collect evidence N" cost (RULE 602.2b), carried in ``hand_card_choices`` like
        every non-hand exile payment -- unless another cost component of the same ability already consumes that list."""
        if (cost.put_hand_card_on_library or cost.exile_hand_cards or cost.reveal_x_color or cost.reveal_shared_color
                or cost.exile_from_graveyard or cost.exile_from_graveyard_mana_value_x):
            return None
        return hand_card_choices

    @staticmethod
    def _picks_graveyard_exile(cost: "ActivationCost") -> bool:
        """Whether the player chooses graveyard cards for this cost (RULE 602.2b).

        Fixed and announced-X counts share the picker, unless another cost
        component already consumes ``hand_card_choices``.
        """
        if cost.put_hand_card_on_library or cost.exile_hand_cards or cost.reveal_x_color or cost.reveal_shared_color:
            return False
        return bool(cost.exile_from_graveyard_mana_value_x
                    or cost.exile_from_graveyard)
    def _opponent_exile_pool(self, player: Player) -> list[GameObject]:
        """Every card a player's opponent owns that sits in exile (RULE 406): the pool of the "put a card an
        opponent owns from exile into that player's graveyard" cost."""
        return [
            card
            for opponent in self.state.players
            if opponent.id != player.id
            for card in opponent.exile
            if card.owner_id == opponent.id
        ]

    def _opponent_exile_cost_choice(self, player: Player) -> dict[str, Any]:
        """The offer-time shape of the opponent-exile cost (RULE 602.2b / 601.2h): exactly one of ``options`` is the
        activator's pick (a foretold, suspended or "until ~ leaves" card is not interchangeable). Answered with
        ``hand_card_choices`` (session key ``opponent_exile_choices``); no pick falls back to the first option."""
        options = []
        for card in self._opponent_exile_pool(player):
            # RULE 406.3: a face-down card can pay this cost without revealing its identity before payment.
            can_look = (not card.face_down_in_exile
                        or ((card.hideaway_source_id is not None or card.face_down_exile_viewers_explicit)
                            and player.id in card.face_down_exile_viewers))
            options.append({"instance_id": card.instance_id, "name": card.name if can_look else "",
                            "owner_id": card.owner_id})
        return {"count": 1, "options": options}

    def _resolve_put_hand_card_cost(
        self, player: Player, chosen_ids: Optional[list[int]]
    ) -> Optional[list[GameObject]]:
        """The card to actually put on top of the library for a "put a card
        from your hand on top of your library" cost component (Penance,
        MEC-30) — the `_resolve_discard_cost` counterpart for this cost
        shape, sharing its hand pool (any card in hand is eligible; unlike
        `_discard_cost_pool`'s ``exclude``, no activated ability's own source
        is ever a hand card) and `_resolve_pool_cost`'s "chosen_ids, or
        auto-pick" resolution."""
        return self._resolve_pool_cost(list(player.hand), 1, chosen_ids)
    def _return_to_hand_pool(self, player: Player, subtype: str, state: Optional[str] = None) -> list[GameObject]:
        """Controlled permanents eligible for a singular return cost (``state``: "attacking" / "unblocked_attacking" /
        PAR-232 "tapped" -- Urban Retreat's "a tapped creature you control"). ``subtype`` is a subtype or, through the
        shared permanent-phrase matcher, a main type ("creature")."""
        if subtype == "sneak_attacker":
            # RULE 702.190a: unlike Ninjutsu, Sneak is limited to the caster's declare blockers step.
            if self.state.current_step != "declare_blockers" or player is not self.state.active_player:
                return []
            return [obj for obj in self.ninjutsu_unblocked_attackers(player) if obj.is_creature]
        attacking = state in ("attacking", "unblocked_attacking")
        return [obj for obj in self.state.permanents_controlled_by(player.id)
                if continuous.matches_permanent_word(obj, subtype)
                and (not attacking or obj.attacking)
                and (state != "unblocked_attacking" or not obj.blocked_by)
                and (state != "tapped" or obj.tapped)]

    def _return_to_hand_candidate(
        self, player: Player, subtype: str, chosen_ids: Optional[list[int]] = None, state: Optional[str] = None,
    ) -> Optional[GameObject]:
        """RULE 602.2b/601.2h: honor the chosen return-cost permanent.

        Non-interactive callers may omit the choice for a first-match fallback.
        """
        chosen = self._resolve_pool_cost(self._return_to_hand_pool(player, subtype, state), 1, chosen_ids)
        return chosen[0] if chosen else None

    def _pay_activation_cost(
        self,
        player: Player,
        source: GameObject,
        cost: "ActivationCost",
        x: int,
        tap_choices: Optional[list[Any]] = None,
        sacrifice_choice: Optional[int] = None,
        discard_choices: Optional[list[int]] = None,
        hand_card_choices: Optional[list[int]] = None,
        is_mana_ability: bool = False,
        sacrifice_also_choice: Optional[int] = None,
        return_choices: Optional[list[int]] = None,
        counter_choice: Optional[tuple[int, str]] = None,
        targets: Optional[list[Any]] = None,
    ) -> None:
        """Charge every component of ``cost`` (RULE 601.2h analogue for
        abilities) — tap/untap the source, tap other permanents, pay mana,
        pay life, sacrifice, discard, add/remove counters, loyalty. Shared by
        `activate_ability` and `tap_for_mana` (a mana ability's cost is
        charged exactly the same way, just without going on the stack).
        Assumes `_can_pay_activation_cost` already passed (with the same
        ``tap_choices``/``sacrifice_choice``/``discard_choices``/
        ``hand_card_choices``, if any).
        """
        cost = self._cost_with_additions(source, cost, is_mana_ability)
        # RULE 602.2b / 601.2f: determine the total mana cost before any
        # cost payment can sacrifice Hojo or a targeted creature.
        mana = self._activation_mana_with_x(cost, x)
        mana = self._reduced_activation_mana(source, mana, cost, is_mana_ability=is_mana_ability,
                                             targets=targets, activating_player_id=player.id)
        if cost.help_pay_kind == "tap_creatures_for_generic":
            mana = mana.reduce_generic(x)
        # MEC-43: cleared unconditionally, same as `_pay_additional_cast_
        # cost`'s own reset — a stale value from a *previous* activation of
        # this same permanent's sacrifice cost must not leak into a later
        # one that didn't sacrifice anything (or sacrificed nothing found).
        source.sacrificed_cost_mana_value = None
        source.sacrificed_cost_was_suspected = False
        source.sacrificed_cost_power = None
        source.sacrificed_cost_toughness = None
        source.sacrificed_cost_copiable_card = None
        source.sacrificed_cost_counters = {}
        source.sacrificed_cost_attached_ids = []
        source.sacrificed_cost_words = []
        source.discarded_cost_words = []
        cost_referents.reset_referents(source)  # MEC-145: a fresh payment forgets what an earlier one moved
        source.station_tapped_power = None
        if cost.taps_self:
            self.rules.set_tapped(source, True, tapper_id=player.id)
        if cost.untaps_self:
            # `self.rules.set_tapped` (MEC-43 round 4E, Mesmeric Orb), not
            # the plain model-level `source.untap()` — a paid ``{Q}``
            # untap is still a genuine RULE 603.2 "becomes untapped"
            # transition, same as any other untap route.
            self.rules.set_tapped(source, False)
        if cost.tap_others:
            count, subtype = cost.tap_others
            count = x if count == TAP_OTHERS_X else count
            tapped = self._resolve_tap_others(player, source, count, subtype, tap_choices, exclude_source=cost.taps_self, shared_creature_type=cost.tap_shared_creature_type) or []
            cost_referents.store_referents(source, "tapped", cost_referents.snapshot_referents(tapped))  # RULE 608.2h
            self.state.note_tapped_to_pay(source, tapped)  # RULE 602.2b: "tapped this turn to pay for its abilities"
            for obj in tapped:
                self.rules.set_tapped(obj, True, tapper_id=player.id)
        if cost.untap_others:
            # PAR-247 / RULE 602.2b + 701.26b: the picked tapped permanents untap as part of paying the cost.
            count, word = cost.untap_others
            for obj in self._resolve_pool_cost(self._untap_others_pool(player, source, word, cost), count, tap_choices) or []:
                self.rules.set_tapped(obj, False)
        if cost.reveal_hand:
            for card in list(player.hand):
                self.state.reveal_card(card, player.id)
        if cost.reveal_x_color or cost.reveal_shared_color:
            # PAR-247 / RULE 701.20a + 602.2b: the X chosen cards are shown to every player; nothing changes zones.
            for card in self._resolve_reveal_cost(player, cost, x, hand_card_choices) or []:
                self.state.reveal_card(card, player.id)
        if cost.tap_total_power is not None:
            paid_by = self._resolve_crew_cost(player, source, cost.tap_total_power, tap_choices, plain_power=True) or []
            self.state.note_tapped_to_pay(source, paid_by)
            for obj in paid_by:
                self.rules.set_tapped(obj, True, tapper_id=player.id)
        if cost.crew_power:
            # RULE 702.122b: a creature "crews" a Vehicle exactly when
            # tapped to pay this cost — recorded on `source` (RULE
            # 702.122c's "crewed by") regardless of whether the ability
            # later resolves, since the tap already happened.
            turn = self.state.internal_turn.number
            if source.crewed_turn != turn:
                source.crewed_by_ids = []
                source.crewed_by_incarnations = {}
                source.crewed_by_visits = set()
                source.crewed_by_subtypes = set()
            source.crewed_turn = turn
            for obj in self._resolve_crew_cost(player, source, cost.crew_power, tap_choices) or []:
                from ...models.cards.creature_types import CREATURE_SUBTYPES
                source.crewed_by_subtypes.update(
                    subtype for subtype in CREATURE_SUBTYPES if combat._has_subtype(obj, subtype))
                self.rules.set_tapped(obj, True, tapper_id=player.id)
                if obj.instance_id not in source.crewed_by_ids:
                    source.crewed_by_ids.append(obj.instance_id)
                source.crewed_by_incarnations[obj.instance_id] = obj.zone_incarnation
                source.crewed_by_visits.add((obj.instance_id, obj.zone_incarnation))
        if cost.saddle_power:
            # RULE 702.171a (Guardian Sunmare, MEC-40) — same pool/tap
            # mechanics as ``crew_power`` just above. The tapped creatures are remembered for the turn:
            # "a creature that saddled it this turn" (Calamity, Galloping Inferno).
            turn = self.state.internal_turn.number
            saddlers = list(source.saddled_by[1]) if source.saddled_by[0] == turn else []
            visits = dict(source.saddled_by_incarnations) if source.saddled_by[0] == turn else {}
            for obj in self._resolve_crew_cost(player, source, cost.saddle_power, tap_choices, crewing=False) or []:
                self.rules.set_tapped(obj, True, tapper_id=player.id)
                if obj.instance_id not in saddlers:
                    saddlers.append(obj.instance_id)
                visits[obj.instance_id] = obj.zone_incarnation
            source.saddled_by = (turn, saddlers)
            source.saddled_by_incarnations = visits
        if cost.station:
            # RULE 702.184a: tap the chosen creature, then remember its
            # power (`GameObject.station_tapped_power`) for the resolving
            # `add_counters` effect to read — the cost-payment side of the
            # `sacrificed_cost_power` idiom.
            tapped = self._resolve_station_cost(player, source, tap_choices) or []
            for obj in tapped:
                self.rules.set_tapped(obj, True, tapper_id=player.id)
            if tapped:
                source.station_tapped_power = self._crew_station_base_power(tapped[0])
        if cost.sacrifice_count and not self._uses_sacrifice_group(cost):
            count, subtype = cost.sacrifice_count
            if count == SACRIFICE_COUNT_X:
                count = x  # see `_can_pay_activation_cost`'s matching branch
            for obj in self._resolve_sacrifice_count(
                player, count, subtype, tap_choices, source,
                mana_value=x if cost.sacrifice_count_mana_value_x else None,
            ) or []:
                self.rules.put_into_graveyard(obj)
        treasure_before = sum(player.mana_pool.pool_by_source.get("treasure", {}).values())
        if cost.spend_only_chosen_color:
            # See `_can_pay_activation_cost` — pay the whole cost as
            # `chosen_color` pips (Throne of Eldraine).
            locked = self._chosen_color_locked_cost(source, mana)
            if locked is not None and locked.symbols:
                player.mana_pool.pay(locked, life_available=player.life)
        elif mana.symbols:
            allows_restriction = restriction_predicate_for_activation(source, has_x=cost.mana.has_variable, attach_kind=cost.attach_kind)
            wildcard = continuous.any_color_for_activation(self.state, player, source)
            # MEC-43: K'rrik, Son of Yawgmoth's standing "pay 2 life instead
            # of a {B} pip" permission (`continuous.life_for_mana_pip_color`).
            extra_life_color = continuous.life_for_mana_pip_color(self.state, player)
            life_spent = player.mana_pool.pay(
                mana, life_available=player.life, allows_restriction=allows_restriction, wildcard=wildcard,
                extra_life_color=extra_life_color,
            )
            self.rules.lose_life(player, life_spent, cause="cost")
            if cost.note_spent_color:
                # "Note the type of mana spent to pay this activation
                # cost." (Jeweled Amulet, MEC-43) — `ManaPool.pay` just
                # stamped which type(s) actually left the pool; a single
                # generic pip (this card's own cost) always resolves to
                # exactly one type, but fall back to the first key
                # deterministically if a future caller's cost ever mixes
                # colored and generic pips.
                spent = player.mana_pool.last_payment_types
                if spent:
                    source.noted_mana_color = next(iter(spent))
        source.mana_spent_to_activate_treasure = (
            treasure_before - sum(player.mana_pool.pool_by_source.get("treasure", {}).values())
        )
        if cost.pay_life:
            self.rules.lose_life(player, self._life_cost(player, cost), cause="cost")
        if cost.pay_energy:
            # RULE 122: spend energy counters — a player-level resource
            # (`Player.counters["energy"]`), same generic dict "rad"/
            # "poison" already use.
            amount = x if cost.pay_energy == PAY_ENERGY_X else cost.pay_energy
            self.rules.add_player_counters(player, -amount, "energy")
        if cost.exile_others:
            source.last_cost_exiled_ids = []
            source.last_cost_exiled_incarnations = {}
            chosen = self._resolve_other_exile_cost(player, source, cost, x, tap_choices)
            with self.state.simultaneous():
                for obj in chosen or []:
                    self.rules.exile(obj)
                    source.last_cost_exiled_ids.append(obj.instance_id)
                    source.last_cost_exiled_incarnations[obj.instance_id] = obj.zone_incarnation
                    self.state.track_exiled_with(source, obj)  # RULE 607.2a: "exiled with this Vehicle"
        if cost.sacrifice_all_lands:
            # RULE 602.2b/701.17: the whole controlled set, including the
            # source when it is still a land, leaves together as a cost.
            lands = [obj for obj in self.state.permanents_controlled_by(player.id) if obj.is_land]
            with self.state.simultaneous():
                for obj in lands:
                    self.rules.put_into_graveyard(obj)
        if cost.exile_instant_or_sorcery_spell:
            chosen = self._resolve_pool_cost(self._exile_spell_cost_pool(player), 1, tap_choices)
            self.rules.move_spell_off_stack(chosen[0], 'exile')
        if cost.bottom_self_from_graveyard:
            # RULE 602.2b: the zone move is a cost, independent of the ability's eventual resolution.
            player.remove_from_zone(source, Zone.GRAVEYARD)
            player.add_to_zone(source, Zone.LIBRARY)
            player.library.remove(source)
            player.library.insert(0, source)
        if cost.exile_self or cost.exile_self_from_hand:
            # RULE 602.2b: exiled as the cost is paid; the ability still
            # resolves, reading ~'s last-known information (RULE 608.2h).
            self.rules.exile(source)
        if self._uses_sacrifice_group(cost):
            # PAR-232 / RULE 701.17a: the chosen distinct permanents, then the source itself when it is among them.
            victims = self._sacrifice_group_plan(
                player, source, cost, x, chosen_ids=tap_choices,
                first_id=sacrifice_choice, second_id=sacrifice_also_choice,
            ) or []
            sacrifices_source = cost.sacrifice_with_self and source in self.state.permanents()
            # RULE 608.2h / 701.17a: the whole group leaves together, so every member's last-known characteristics are
            # taken before any of them moves ("the total power of the creatures sacrificed this way", Sword of the Ages).
            records = {victim.instance_id: cost_referents.referent_record(victim) for victim in victims}
            source_record = cost_referents.referent_record(source) if sacrifices_source else None
            for victim in victims:
                self._record_sacrifice_cost(source, victim, records[victim.instance_id])
            if sacrifices_source:
                cost_referents.store_referents(source, "sacrificed", [source_record])  # Emrakul's Evangel counts itself
                self.rules.put_into_graveyard(source)
                cost_referents.note_graveyard_visit(source_record, source)
        elif cost.sacrifice:
            victim = self._sacrifice_candidate(
                player, source, cost.sacrifice, chosen_id=sacrifice_choice
            )
            if cost.sacrifice_also:
                pair = self._sacrifice_pair(player, source, cost, chosen_id=sacrifice_choice, chosen_second_id=sacrifice_also_choice)
                if pair is not None:
                    victim = pair[0]
                    # RULE 701.17a: the second permanent of "a Swamp and a Forest" is sacrificed with the first.
                    self.rules.put_into_graveyard(pair[1])
            if victim is not None:
                # RULE 608.2h last-known information: what the victim carried and what was attached to it, before it leaves.
                source.sacrificed_cost_counters = {k: v for k, v in (victim.counters or {}).items() if v and v > 0}
                source.sacrificed_cost_attached_ids = [
                    o.instance_id for o in self.state.permanents() if o.attached_to == victim.instance_id
                ]
                # RULE 701.16c: sacrifice isn't destruction — see the
                # matching comment in `_pay_additional_cast_cost`.
                sacrificed_mana_value = victim.mana_value
                source.sacrificed_cost_words = continuous.last_known_words(victim, self.state)  # RULE 608.2h, before it leaves
                cost_referents.store_referents(source, "sacrificed", [cost_referents.referent_record(victim)])
                self.rules.put_into_graveyard(victim)
                # MEC-43 (Birthing Pod/Oswald Fiddlebender): mirrors
                # `_pay_additional_cast_cost`'s own `sacrificed_cost_mana_
                # value` stamp, which only ever covered a *spell's* RULE
                # 601.2b additional cost — an activated ability's own
                # sacrifice cost had never stamped anything at all, the
                # same "stamp on `source` for cost-payment-driven
                # magnitude" idiom `cost.exile_creature`'s own
                # `last_cost_exiled_object_mv` just below already uses.
                source.sacrificed_cost_mana_value = sacrificed_mana_value
                source.sacrificed_cost_was_suspected = bool(getattr(victim, "is_suspected", False))
                # MEC-43 (Altar of Dementia): the *power* sibling of the
                # stamp just above — read `victim.power` (derived, RULE
                # 613) rather than the card's printed value, since a
                # sacrificed creature's power may have been modified by the
                # layer engine before it left the battlefield.
                source.sacrificed_cost_power = victim.power
                source.sacrificed_cost_toughness = victim.toughness
                # RULE 707.2 / 608.2h: Cleaver Skaab copies "the sacrificed creature" -- keep its copiable card
                # (a token victim ceases to exist, RULE 704.5d).
                source.sacrificed_cost_copiable_card = getattr(victim, "_front_card", victim.card)
        if cost.exile_creature:
            exiled = self._exile_creature_candidate(player, chosen_id=sacrifice_choice)
            if exiled is not None:
                mv = exiled.mana_value or 0
                cost_referents.store_referents(source, "exiled", [cost_referents.referent_record(exiled)])  # RULE 608.2h
                self.rules.exile(exiled)
                # "…where X is 1 plus the exiled creature's mana value."
                # (Food Chain, MEC-40) — the mana ability's own amount
                # depends on *which* creature just paid this cost, only
                # known now; `mana_options_for`'s own pre-resolved
                # ``options`` can't reach it (nothing chosen yet at offer
                # time), so `GameEngine.tap_for_mana` re-reads this stamp
                # and overrides the produced amount right after payment.
                source.last_cost_exiled_object_mv = mv
        if cost.return_to_hand and cost.return_to_hand != RETURN_SELF_TO_HAND:
            bounced = self._return_to_hand_candidate(
                player, cost.return_to_hand, return_choices, cost.return_to_hand_state,
            )
            if bounced is not None:
                self.rules.return_to_hand(bounced)
        if cost.unattach_self:
            source.last_unattached_from_id = source.attached_to
            source.attached_to = None
        if cost.tap_grant_source_id is not None:
            grant_source = self.state.find_object(cost.tap_grant_source_id)
            if grant_source is not None:
                self.rules.set_tapped(grant_source, True, tapper_id=player.id)
        if cost.unattach_grant_source_id is not None:
            grant_source = self.state.find_object(cost.unattach_grant_source_id)
            if grant_source is not None:
                grant_source.last_unattached_from_id = grant_source.attached_to
                grant_source.attached_to = None
        if cost.exile_top_of_library:
            for _ in range(cost.exile_top_of_library):
                if not player.library:
                    break
                cost_referents.store_referents(source, "exiled", [cost_referents.referent_record(player.library[-1])])  # RULE 608.2h
                self.rules.exile(player.library[-1])
        if cost.collect_evidence > 0:
            # RULE 701.59a — exile the graveyard cards the player announced (total mana value `collect_evidence` or
            # more, validated by `_can_pay_activation_cost`); fires `EventType.COLLECTED_EVIDENCE`.
            self.rules.collect_evidence(player, cost.collect_evidence, chosen=self.rules._evidence_selection(
                player, cost.collect_evidence, self._evidence_picks(cost, hand_card_choices), exclude=source))
        if cost.forage:
            # RULE 701.61a — exile three graveyard cards or sacrifice a Food, fires `EventType.FORAGED`; the player's
            # announced pick (validated by `_can_pay_activation_cost`), else the engine's Food-first fallback.
            forage_picks = self._evidence_picks(cost, hand_card_choices)
            forage_pick = (self.rules._forage_selection_from_picks(player, forage_picks, exclude=source)
                           if forage_picks is not None else None)
            self.rules.forage(player, food=forage_pick[0] if forage_pick else None,
                              graveyard=forage_pick[1] if forage_pick else None)
        if cost.blight:
            # RULE 701.68 — put N -1/-1 counters on a creature you control;
            # `interactive=False` auto-picks (payment can't pause).
            self.rules.blight(player, cost.blight, source=source, interactive=False)
        if cost.put_hand_card_on_library:
            chosen = self._resolve_put_hand_card_cost(player, hand_card_choices)
            if chosen:
                self.rules.put_hand_card_on_top_of_library(chosen[0])
        if cost.discard:
            if cost.discard == DISCARD_HAND:
                self.rules.discard(player, len(player.hand), cause=source)
            elif cost.discard_random:
                # RULE 701.8d (ENG-49 — Amok): "discard a card at random".
                in_hand = list(player.hand)
                self.rules.discard_random(player, cost.discard, cause=source)
                # RULE 608.2h: the random pick is made inside the discard, so its record is read off the hand difference.
                cost_referents.store_referents(
                    source, "discarded",
                    cost_referents.snapshot_referents(card for card in in_hand if card not in player.hand))
            else:
                count = x if cost.discard == DISCARD_X else cost.discard
                chosen = self._resolve_discard_cost(
                    player, count, discard_choices, exclude=source,
                    filter_word=cost.discard_filter, name=source.name, matching_names=cost.discard_matching_names, different_names=cost.discard_different_names,
                    mana_value=x if cost.discard_mana_value_x else None,
                )
                # "If the discarded card was a creature card" (Moria Scavenger): remember what the cost threw away
                # before it moves, read back by `discarded_cost_card_is` (same stamp the spell-cost path makes).
                source.discarded_cost_card_types = sorted({t for card in chosen or [] for t in continuous.card_types_of(card)})
                source.discarded_cost_words = sorted({w for card in chosen or [] for w in continuous.last_known_words(card)})
                cost_referents.store_referents(source, "discarded", cost_referents.snapshot_referents(chosen or []))  # RULE 608.2h
                with self.state.simultaneous():  # RULE 603.2c: one cost, one event
                    for card in chosen or []:
                        self.rules.discard_specific(card, cause=source)
        exile_count = x if cost.exile_from_graveyard == EXILE_FROM_GRAVEYARD_X else cost.exile_from_graveyard
        if cost.exile_from_graveyard:
            source.last_cost_exiled_ids = []
            source.last_cost_exiled_incarnations = {}
            with self.state.simultaneous():
                for victim in self._activation_graveyard_exile_candidates(player, source, exile_count, cost, x, hand_card_choices):
                    cost_referents.store_referents(source, "exiled", [cost_referents.referent_record(victim)])  # RULE 608.2h
                    self.rules.exile(victim)
                    source.last_cost_exiled_ids.append(victim.instance_id)
                    source.last_cost_exiled_incarnations[victim.instance_id] = victim.zone_incarnation
        if cost.discard_self:
            instance_id, controller_id, name = source.instance_id, player.id, source.name
            self.rules.discard_specific(source, cause=source)
            if cost.is_cycling:
                # RULE 702.28c: "when you cycle this card" — fired *after*
                # the discard (the card is genuinely in the graveyard by
                # the time the trigger checks), so a "return this from your
                # graveyard" bonus effect on the same cycle sees it there;
                # `_collect_cycled_triggers` is the graveyard-scoped scan
                # that finds the now-discarded source's own trigger.
                source.cycling_x_paid = x
                self.state.fire_event(
                    GameEvent(
                        EventType.CYCLED, instance_id=instance_id,
                        controller_id=controller_id, object=name,
                    )
                )
        if cost.remove_counters:
            plan = self._counter_removal_plan(player, source, cost, x, counter_choice) or []
            amount = 0
            for holder, kind, n in plan:
                # Actual removals can trigger abilities regardless of who supplied the counters.
                self.rules.add_counters(holder, -n, kind)
                amount += n
            # PAR-67 (Sage of Hours): "for each five counters removed this
            # way, take an extra turn" reads this amount back at *resolve*
            # time — a cost-paid removal has no `GameContext` of its own for
            # `RemoveCountersEffect`'s `counters_removed_this_way` tally to
            # land in, so it's stamped on the source directly instead,
            # mirroring `x_paid`'s own "remember what this activation just
            # announced/paid" idiom.
            source.counters_removed_as_cost = amount
        if cost.return_to_hand == RETURN_SELF_TO_HAND:
            # RULE 601.2h/602.2b: pay counters before moving their source;
            # otherwise a zone reset would erase them without paying that cost.
            paid_counters = getattr(source, "counters_removed_as_cost", 0)  # unset when no counters were removed
            self.rules.return_to_hand(source)
            source.counters_removed_as_cost = paid_counters
        if cost.add_counters_cost:
            kind, count = cost.add_counters_cost
            source.add_counters(kind, count)
        if cost.exert_self:
            self.exert_permanent(player, source)  # ENG-51 / RULE 701.43
        if cost.mill:
            self.rules.mill(player, cost.mill)
        if cost.exile_graveyard_top:
            top = self._graveyard_top_candidate(player, cost)
            if top is not None:
                self.rules.exile(top)
        if cost.exile_hand_cards:
            # RULE 400.7 / 608.2c (MEC-188): the cards this cost exiled are "the exiled card" of the ability's text
            # ("Put four time counters on the exiled card"); remember each new exile visit for the resolving effect.
            source.last_cost_exiled_ids = []
            source.last_cost_exiled_incarnations = {}
            for card in self._resolve_pool_cost(
                self._exile_hand_cost_pool(player, source, cost), cost.exile_hand_cards, hand_card_choices,
            ) or []:
                self.rules.exile(card)
                if card.zone == Zone.EXILE:
                    source.last_cost_exiled_ids.append(card.instance_id)
                    source.last_cost_exiled_incarnations[card.instance_id] = card.zone_incarnation
        if cost.put_opponent_exile_to_graveyard:
            # RULE 406 / 400.3: the card goes to its owner's graveyard (the opponent who owns it).
            for card in self._resolve_pool_cost(self._opponent_exile_pool(player), 1, hand_card_choices) or []:
                self.rules._move_to_graveyard(card)  # RULE 406: handles an exile origin
        if cost.tap_attached:
            host = self._attached_host(source)
            if host is not None:
                self.rules.set_tapped(host, True, tapper_id=player.id)
        if cost.return_to_hand_count:
            count, word = cost.return_to_hand_count
            for bounced in self._resolve_pool_cost(self._return_count_pool(player, word), count, return_choices) or []:
                self.rules.return_to_hand(bounced)
        if cost.loyalty is not None:
            # RULE 606.5c: pay by changing loyalty; a loyalty ability is once
            # per turn per planeswalker (RULE 606.3). A ``[-X]`` cost
            # (Jeska, Thrice Reborn) removes the *announced* X rather than a
            # printed constant — see `ActivationCost.loyalty_is_x`.
            self._pay_loyalty_cost(source, cost.loyalty - x if cost.loyalty_is_x else cost.loyalty)
            source.loyalty_activations_this_turn += 1

    def _pay_loyalty_cost(self, obj: GameObject, change: int) -> None:
        """RULE 606.4 / 606.5c: a loyalty ability's cost puts (+N) or removes (-N) loyalty counters.

        Positive loyalty changes use the existing placement path. Removal uses the ordinary
        counter primitive, including its per-counter and last-counter events.
        """
        kind = "loyalty"
        if change < 0:
            self.rules.add_counters(obj, change, kind)
            return
        obj.add_counters(kind, change)
        if change > 0:
            self.state.fire_event(GameEvent(
                EventType.COUNTER, target_id=obj.instance_id, kind=kind, amount=change,
                source_controller_id=obj.controller_id, recipient_controller_id=obj.controller_id,
                recipient_is_creature=bool(getattr(obj, "is_creature", False)),
                recipient_is_artifact=obj.is_artifact, recipient_is_planeswalker=obj.is_planeswalker,
                target_zone_incarnation=obj.zone_incarnation,
            ))

    def _activation_reserved_taps(self, player, source, ability, x=0, tap_choices=None):
        """RULE 118.3: the same tap cannot pay mana and a nonmana cost."""
        cost = ability.cost
        reserved = {source.instance_id} if cost.taps_self else set()
        if cost.tap_attached:
            host = self._attached_host(source)
            if host is not None:
                reserved.add(host.instance_id)
        selected = []
        if cost.tap_others:
            count, subtype = cost.tap_others
            count = x if count == TAP_OTHERS_X else count
            selected = self._resolve_tap_others(player, source, count, subtype, tap_choices,
                                               exclude_source=cost.taps_self, shared_creature_type=cost.tap_shared_creature_type) or []
        elif cost.tap_total_power is not None:
            selected = self._resolve_crew_cost(player, source, cost.tap_total_power, tap_choices, plain_power=True) or []
        elif cost.crew_power:
            selected = self._resolve_crew_cost(player, source, cost.crew_power, tap_choices) or []
        reserved.update(o.instance_id for o in selected)
        return reserved

    def _auto_tap_for_activation_if_needed(
        self,
        player: Player,
        source: GameObject,
        ability: ActivatedAbility,
        x: int,
        tap_choices: Optional[list[Any]] = None,
        sacrifice_choice: Optional[int] = None,
        discard_choices: Optional[list[int]] = None,
        hand_card_choices: Optional[list[int]] = None,
        sacrifice_also_choice: Optional[int] = None,
        return_choices: Optional[list[int]] = None,
        counter_choice: Optional[tuple[int, str]] = None,
        targets: Optional[list[Any]] = None,
    ) -> None:
        """"Automatisches Tappen" for an ordinary activated ability's own
        mana cost — the `activate_ability` counterpart of `CastingMixin.
        _auto_tap_for_cast_if_needed`; see that docstring for the shared
        reasoning (only fires when nothing but mana blocks the activation,
        via the same ``assume_mana_available`` probe, and never spends a
        sacrifice- or hand-exile-cost source — `game/mana_potential.py`).
        """
        if self.can_activate(
            player, source, ability, x, tap_choices=tap_choices,
            sacrifice_choice=sacrifice_choice, sacrifice_also_choice=sacrifice_also_choice, discard_choices=discard_choices,
            hand_card_choices=hand_card_choices, return_choices=return_choices, counter_choice=counter_choice,
            targets=targets,
        ):
            return
        if not self.can_activate(
            player, source, ability, x, tap_choices=tap_choices,
            sacrifice_choice=sacrifice_choice, sacrifice_also_choice=sacrifice_also_choice, discard_choices=discard_choices,
            hand_card_choices=hand_card_choices, return_choices=return_choices, counter_choice=counter_choice,
            assume_mana_available=True,
            targets=targets,
        ):
            return  # illegal for a reason other than mana — never auto-tap
        cost = ability.cost
        mana = self._activation_mana_with_x(cost, x)
        mana = self._reduced_activation_mana(source, mana, cost, targets=targets, activating_player_id=player.id)
        if cost.help_pay_kind == "tap_creatures_for_generic":
            mana = mana.reduce_generic(x)
        if cost.spend_only_chosen_color:
            locked = self._chosen_color_locked_cost(source, mana)
            if locked is None:
                return
            mana = locked
        try:
            self.auto_tap_for(player, cost=mana,
                              reserved_ids=self._activation_reserved_taps(player, source, ability, x, tap_choices))
        except ValueError:
            pass
    def _resolve_activation_mode(
        self, ability: ActivatedAbility, mode: Optional[int]
    ) -> list[Any]:
        """The effects this activation actually resolves with (RULE 700.2,
        `ActivatedAbility.modes` — MEC-43, Umezawa's Jitte's "Remove a
        charge counter: Choose one — …") — ``ability.effects`` unchanged for
        an ordinary (non-modal) ability, or the chosen mode's own effects
        for a modal one. Deliberately scoped to plain "choose one"
        (``ability.modes`` only ever holds that shape — see
        `effect_binder.bind_ability`'s own guard): no activated ability in
        this cache needs "choose N"/"or both" yet.
        """
        if not ability.modes:
            return ability.effects
        if mode is None or not 0 <= mode < len(ability.modes):
            raise ValueError(
                f"{ability.description or 'ability'}: must choose a mode in "
                f"0..{len(ability.modes) - 1}"
            )
        if mode in ability.exhausted_modes(self.state.internal_turn.number):
            # PAR-255 / RULE 700.2: "choose one that hasn't been chosen" -- rejected before any cost is paid.
            raise ValueError(f"{ability.description or 'ability'}: mode {mode} has already been chosen")
        return list(ability.modes[mode]["effects"])
    def activate_ability(
        self,
        player: Player,
        source: GameObject,
        ability_index: int = 0,
        targets: Optional[list[Any]] = None,
        x: int = 0,
        tap_choices: Optional[list[Any]] = None,
        target_groups: Optional[list[list[Any]]] = None,
        sacrifice_choice: Optional[int] = None,
        discard_choices: Optional[list[int]] = None,
        hand_card_choices: Optional[list[int]] = None,
        mode: Optional[int] = None,
        sacrifice_also_choice: Optional[int] = None,
        return_choices: Optional[list[int]] = None,
        counter_choice: Optional[tuple[int, str]] = None,
    ) -> None:
        """Pay an activated ability's cost and put it on the stack (RULE 602.2).

        Costs are paid in one go (RULE 601.2h analogue for abilities): tap /
        untap the source, pay mana, pay life, sacrifice, discard, remove
        counters — then the ability goes on the stack to resolve later like any
        other object. ``tap_choices`` is the player's pick for a "tap N
        untapped <type>s you control" cost, if any (see `tap_for_mana`).
        ``sacrifice_choice`` is the player's pick of *which* permanent pays a
        "Sacrifice a <type>" cost (RULE 602.1 — a genuine cost choice, not an
        engine auto-pick; see `_sacrifice_candidate`); ``discard_choices`` is
        the same shape for a plain "discard N cards" cost component
        (`_resolve_discard_cost`); ``hand_card_choices`` is its sibling for a
        "put a card from your hand on top of your library" cost component
        (Penance, MEC-30 — `_resolve_put_hand_card_cost`). All ``None`` fall
        back to an auto-pick, for non-interactive callers. Raises ValueError
        if the ability can't be paid for. ``return_choices`` selects the
        permanents returned to hand as a cost, independently of targets.

        ``target_groups``, when given, partitions ``targets`` per targeting
        effect (`StackItem.target_groups`) — needed only when the ability
        carries 2+ *different* targeting effects; omitted (``None``), every
        effect reads ``targets`` directly, unchanged from before this existed.

        ``mode`` (RULE 700.2, MEC-43) picks which of a *modal* ability's
        printed modes resolves — required whenever ``ability.modes`` is set
        (`_resolve_activation_mode`), ignored otherwise. The mode is chosen
        before targets are gathered, same ordering RULE 601.2b gives a modal
        spell's own mode-then-target choice: the chosen mode's own effects,
        not ``ability.effects`` (empty for a modal ability), decide what
        target requirements this activation actually has.
        """
        abilities = source.activated_abilities + source.granted_activated_abilities
        if not 0 <= ability_index < len(abilities):
            raise ValueError(f"{source.name} has no activated ability #{ability_index}")
        ability = abilities[ability_index]
        if x < ability.cost.minimum_x:
            raise ValueError(f"X must be at least {ability.cost.minimum_x}")
        resolved_effects = self._resolve_activation_mode(ability, mode)
        resolved_specs = effects_target_specs(resolved_effects, ability_source=True)
        # MEC-118: widen the activator's picks with an empty slot per "of an opponent's choice" requirement.
        target_groups = with_chooser_slots(resolved_specs, targets, target_groups)
        target_groups = per_player_target_groups(
            self.state, player.id, source, resolved_specs, targets, target_groups,
        )
        if target_groups is None:
            # RULE 115.1, same derivation the cast path makes: an ability
            # announcing 2+ requirements needs its flat picks split per
            # targeting effect (Ulvenwald Tracker's "target creature you
            # control fights another target creature").
            target_groups = partition_targets(resolved_specs, targets)
        validate_that_player_groups(resolved_specs, target_groups, source.name)
        if target_groups is not None and targets is None:
            # Same derivation `RulesEngine.cast_spell` does: every flat-
            # ``targets`` consumer (ward, the stack display) still needs to
            # see every chosen target, even when the groups are what the
            # effects actually resolve against.
            targets = [t for group in target_groups for t in group]
        groups = target_groups or ([targets or []] if len(resolved_specs) == 1 else [])
        if len(groups) != len(resolved_specs):
            raise ValueError("the ability's target requirements must be answered")
        # RULE 602.2b/601.2c: choose legal targets before paying costs.
        # Announced X already constrains those targets; a rejected activation
        # must not overwrite the source's previously recorded X.
        previous_x = getattr(source, "x_paid", 0)
        source.x_paid = x
        try:
            for spec, picks in zip(resolved_specs, groups):
                if spec.per_player:
                    continue  # per_player_target_groups validated every scoped round.
                if spec.chooser:
                    # Announced here, picked by the chosen opponent right after the ability is on the stack;
                    # castability was already gated on some opponent having a legal pick.
                    if picks or not chooser_requirement_satisfiable(self.state, player.id, spec, source):
                        raise ValueError("illegal targets for the ability")
                    continue
                count = resolved_count(spec, self.state, player.id, source)
                minimum = 0 if spec.optional else count
                maximum = spec.count_max if spec.count_max is not None else count
                options = legal_targets(self.state, player.id, spec, source=source)
                if spec.any_number:
                    maximum = len(options)
                if not target_group_within_budget(spec, picks):
                    raise ValueError("targets exceed the single graveyard limit" if spec.same_graveyard
                                     else "the targets do not satisfy their required relation"
                                     if spec.group_relation or spec.shared_creature_type
                                     else "targets exceed the total power or mana value limit")
                legal_ids = {o.get("instance_id", o.get("player_id", o.get("stack_id"))) for o in options}
                picked_ids = [p.get("instance_id", p.get("player_id", p.get("stack_id")))
                              if isinstance(p, dict) else
                              getattr(p, "instance_id", getattr(p, "id", getattr(p, "stack_id", None)))
                              for p in picks]
                if (not minimum <= len(picks) <= maximum or len(set(picked_ids)) != len(picked_ids)
                        or any(pid not in legal_ids for pid in picked_ids)):
                    raise ValueError("illegal targets for the ability")
        finally:
            source.x_paid = previous_x
        if ability.cost.craft_materials is not None and tap_choices is None:
            from ..craft import offer_materials

            if not self.can_activate(player, source, ability, assume_mana_available=True):
                raise ValueError("Craft cannot be activated")
            offer_materials(self.rules, player, source, ability_index, ability.cost.craft_materials)
            return
        targets_own_creature = any(isinstance(target, GameObject) and target.is_creature
                                   and target.controller_id == player.id for target in targets or [])
        self._auto_tap_for_activation_if_needed(
            player, source, ability, x, tap_choices=tap_choices,
            sacrifice_choice=sacrifice_choice, sacrifice_also_choice=sacrifice_also_choice, discard_choices=discard_choices,
            hand_card_choices=hand_card_choices, return_choices=return_choices, counter_choice=counter_choice,
            targets=targets or [],
        )
        if not self.can_activate(
            player, source, ability, x, tap_choices=tap_choices,
            sacrifice_choice=sacrifice_choice, sacrifice_also_choice=sacrifice_also_choice, discard_choices=discard_choices,
            hand_card_choices=hand_card_choices, return_choices=return_choices, counter_choice=counter_choice,
            targets=targets or [],
        ):
            raise ValueError(f"cannot activate {source.name}'s ability")

        source_incarnation = getattr(source, 'zone_incarnation', None)
        # RULE 602.2 / 400.7: the zone the ability is activated from, read before the costs can move the source
        # ("activate an ability of a card in your graveyard", PAR-236).
        activated_source_name = source.name
        source_zone = getattr(getattr(source, "zone", None), "value", None)
        hideaway_event = None
        if getattr(source, "chosen_type", None):
            # Preserve the linked entry choice if costs or responses move
            # the source before its activated ability resolves (RULE 400.7).
            hideaway_event = GameEvent(
                EventType.ACTIVATED_ABILITY, controller_id=player.id,
                source_id=source.instance_id, source_chosen_type=source.chosen_type,
            )
        if getattr(source, "hideaway_exile_ids", None):
            linked = [self.state.find_object(iid) for iid in source.hideaway_exile_ids]
            hideaway_event = GameEvent(
                EventType.ACTIVATED_ABILITY, controller_id=player.id, source_id=source.instance_id,
                source_chosen_type=getattr(source, "chosen_type", None),
                hideaway_exile_ids=sorted(source.hideaway_exile_ids),
                hideaway_card_incarnations={str(obj.instance_id): obj.hideaway_incarnation
                                           for obj in linked if obj is not None},
            )
        # RULE 602.2b/601.2h: the total cost is paid in one step, so what it sacrifices or
        # discards is one event (RULE 603.2c).
        if ability.cost.tap_others:
            count, subtype = ability.cost.tap_others
            count = x if count == TAP_OTHERS_X else count
            tapped = self._resolve_tap_others(player, source, count, subtype, tap_choices,
                                              exclude_source=ability.cost.taps_self, shared_creature_type=ability.cost.tap_shared_creature_type) or []
            hideaway_event = hideaway_event or GameEvent(EventType.ACTIVATED_ABILITY, controller_id=player.id)
            hideaway_event["cost_tapped_visits"] = [
                {"instance_id": obj.instance_id, "zone_incarnation": obj.zone_incarnation} for obj in tapped
            ]
        unattached = (self.state.find_object(ability.cost.unattach_grant_source_id)
                      if ability.cost.unattach_grant_source_id is not None else
                      source if ability.cost.unattach_self else None)
        if unattached is not None:
            former_host = self.state.find_object(unattached.attached_to)
            hideaway_event = hideaway_event or GameEvent(EventType.ACTIVATED_ABILITY, controller_id=player.id)
            # RULE 608.2h: this activation remembers the host as the cost was paid,
            # independently of later reattachments, type changes or activations.
            hideaway_event["unattached_from_subtypes"] = (
                sorted(continuous.derived_subtype_words(former_host)) if former_host is not None else [])
            hideaway_event["unattached_source_id"] = unattached.instance_id
            hideaway_event["unattached_source_incarnation"] = unattached.zone_incarnation
        if ability.cost.sacrifice:
            victim = self._sacrifice_candidate(player, source, ability.cost.sacrifice, chosen_id=sacrifice_choice)
            if victim is not None:
                # RULE 608.2h: preserve the sacrificed creature's current subtypes per activation.
                hideaway_event = hideaway_event or GameEvent(EventType.ACTIVATED_ABILITY, controller_id=player.id)
                hideaway_event["sacrificed_cost_subtypes"] = sorted(continuous.derived_subtype_words(victim))
        with self.state.simultaneous():
            self._pay_activation_cost(
                player, source, ability.cost, x, tap_choices=tap_choices,
                sacrifice_choice=sacrifice_choice, sacrifice_also_choice=sacrifice_also_choice, discard_choices=discard_choices,
                hand_card_choices=hand_card_choices, return_choices=return_choices, counter_choice=counter_choice,
                targets=targets or [],
            )
        if ability.cost.exile_self_from_hand or ability.cost.craft_materials is not None:
            # RULE 400.7j: the resolving ability can find the new object its own cost exiled.
            hideaway_event = hideaway_event or GameEvent(EventType.ACTIVATED_ABILITY, controller_id=player.id)
            hideaway_event["cost_exiled_source_incarnation"] = source.zone_incarnation
        if ability.cost.exile_others or ability.cost.exile_from_graveyard or ability.cost.exile_hand_cards:
            hideaway_event = hideaway_event or GameEvent(EventType.ACTIVATED_ABILITY, controller_id=player.id)
            hideaway_event["cost_exiled_ids"] = list(source.last_cost_exiled_ids)
            hideaway_event["cost_exiled_incarnations"] = dict(source.last_cost_exiled_incarnations)
            if ability.cost.exile_others or ability.cost.exile_from_graveyard_mana_value_x:
                hideaway_event["cost_exiled_cards"] = [
                    self.state.find_object(iid).card.to_dict() for iid in source.last_cost_exiled_ids
                    if self.state.find_object(iid) is not None
                ]
        if ability.cost.remove_counters:
            # RULE 601.2h: preserve this activation's payment independently
            # of later activations or source changes (Jar of Eyeballs).
            hideaway_event = hideaway_event or GameEvent(EventType.ACTIVATED_ABILITY, controller_id=player.id)
            hideaway_event["counters_removed_as_cost"] = source.counters_removed_as_cost
        # RULE 107.3c/601.2b: remember the announced X on the ability's own
        # source, mirroring `RulesEngine.cast_spell`'s `obj.x_paid` stamp —
        # every existing X-reading effect (`AddCountersEffect.x_multiplier`,
        # etc.) already reads `getattr(self.source, "x_paid", 0)`, so this
        # is what makes an activated ability's own ``{X}`` cost reach them
        # too (Lazotep Quarry, MEC-41). A second ability activated off the
        # same source before this one resolves would overwrite it — rare
        # enough (no shipped card depends on two X-cost activations of the
        # same permanent racing on the stack) to accept as-is.
        source.x_paid = x
        if ability.once_per_turn or ability.per_turn_limit:
            if ability._last_activated_turn != self.state.internal_turn.number:
                ability._activations_this_turn = 0
            ability._activations_this_turn += 1
            ability._last_activated_turn = self.state.internal_turn.number
        if getattr(ability, "once_per_game", False):
            # PAR-28 / RULE 702.177a: mark this Exhaust/Power-up ability used
            # for the rest of the game (keyed on its printed text so a card
            # with two of them tracks each separately).
            source.used_once_per_game_abilities.add(id(ability))

        if ability.modes and mode is not None:
            # RULE 700.2 + 602.2b: the mode counts as chosen from activation, whether or not the ability
            # later resolves (countered, or its targets gone).
            ability.record_mode(mode, self.state.internal_turn.number)
            self.rules._face_dilemma(player, "activated", source)  # RULE 700.17: one mode chosen for this activation

        # RULE 700.2: a modal ability's `StackItem` carries the chosen
        # mode's own flat effects list directly, not the `ActivatedAbility`
        # wrapper — its own `effects` field is empty, so `apply()` would
        # have nothing to resolve (`_place_trigger`'s `effects_override`
        # is the exact triggered-ability precedent for this).
        item_description = ability.description or f"{source.name} ability"
        if ability.modes:
            item_description = ability.modes[mode].get("description") or item_description
        item = StackItem(
            kind="ability",
            controller_id=player.id,
            effects=resolved_effects if ability.modes else [ability],
            description=item_description,
            targets=targets,
            target_groups=target_groups,
            x=x,
            source=source,
            ability_key=ability.description or None,
            cant_be_copied=ability.cost.cant_be_copied,
            # RULE 607.2a / 400.7: preserve this incarnation's links on
            # the ability, independently of a later source zone change.
            trigger_event=hideaway_event,
        )
        # RULE 602.2b / 400.7: costs may move the source before the
        # stack item is built; its ability still belongs to the old visit.
        item.source_zone_incarnation = source_incarnation
        item.cost_stamps = cost_referents.snapshot_activation_stamps(source)  # RULE 608.2h: this activation's own
        self.state.stack.append(item)
        self.rules._note_crime(item)
        self.state.fire_event(
            GameEvent(
                EventType.ACTIVATED_ABILITY,
                object=activated_source_name,
                player_id=player.id, controller_id=player.id,
                instance_id=source.instance_id,
                # `source` can be an `Emblem` (RULE 114.4's rare own
                # activated ability) — no card frame, so no type words.
                object_types=sorted(getattr(source, "type_words", None) or []),
                # Professor Hojo: whether this activation's effects target a creature its controller controls.
                targets_own_creature=targets_own_creature,
                # RULE 707.10 (Rings of Brighthearth): the ability's own
                # stack identity, so a "copy that ability" trigger can find
                # the exact `StackItem` just pushed above — an ability item
                # has no `GameObject` of its own to name by `instance_id`
                # (ENG-26, `StackItem.stack_id`).
                stack_id=item.stack_id,
                ability_source_incarnation=source_incarnation,
                has_x=ability.cost.mana.has_variable,
                # PAR-207 (RULE 606.3 / 702.177): which kind of ability this was, for "whenever you activate a
                # loyalty ability" / "an exhaust ability".
                is_loyalty_ability=bool(ability.cost.is_loyalty),
                is_exhaust_ability=getattr(ability, "keyword_label", None) == "exhaust",
                is_powerup_ability=getattr(ability, "keyword_label", None) == "power-up",
                # RULE 702.29 / 702.6: told apart for "the first card you cycle / equip ability you activate each turn".
                is_cycling_ability=bool(ability.cost.is_cycling), attach_kind=getattr(ability.cost, "attach_kind", None),
                # RULE 702.142 / 702.128 / 702.129: the keyword the ability was printed as ("whenever you activate a
                # boast ability", "an eternalize or embalm ability"); ``None`` for an ability with no keyword label.
                ability_keyword=getattr(ability.cost, "ability_keyword", None),
                from_zone=source_zone,
                source_owner_id=getattr(source, "owner_id", None),
            )
        )
        self.rules.check_ward(item, player)
        self.rules._begin_opponent_targets(item)  # MEC-118: the chosen opponent picks their targets now
        # RULE 117.3c: taking an action reclaims priority for its taker.
        self.give_priority(player)
