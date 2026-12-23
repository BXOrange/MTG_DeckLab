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

import copy
import itertools
from contextlib import contextmanager
from typing import Any, Optional

from ...models.cards.card import Card
from ...models.cards.interchangeable_names import matching_name_keys
from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import GameState, StackItem
from ...models.mana.mana_cost import ManaCost
from ...models.game.player import Player
from .. import combat, condition_query, kicker_costs, continuous, durations, face_down, more_than_meets_the_eye, variants, splice, replicate as replicate_mechanic
from ...models.decks import formats as game_format
from ...models.decks.formats import GameFormat, get_format
from ..costs import (
    DISCARD_HAND,
    DISCARD_X,
    EXILE_FROM_GRAVEYARD_X,
    PAY_LIFE_X,
    PAY_ENERGY_X,
    REMOVE_COUNTERS_ANY,
    REMOVE_COUNTERS_X,
    RETURN_SELF_TO_HAND,
    SACRIFICE_COUNT_X,
    SACRIFICE_ENCHANTED,
    SACRIFICE_COUNT_HALF,
    SACRIFICE_COUNT_ANY,
    TAP_OTHERS_X,
    ActivationCost,
    parse_activation_cost,
)
from ..cast_alt_cost_payment import SACRIFICE_SELF
from ..effects.core import ActivatedAbility
from ..mana_abilities import (
    hand_mana_abilities_for,
    mana_abilities_for,
    option_label,
    restriction_predicate_for_activation,
    restriction_predicate_for_cast,
    validate_color_split,
)
from .. import mana_potential
from ..cost_referents import ANNOUNCED_REMOVAL_SELECTOR
from ..phases import GamePhase, GameStep, default_turn_sequence
from ..rules_engine import RulesEngine
from ..rules.graveyard_evidence_mixin import (
    ALT_EVIDENCE_EXILE_SOURCE, EVIDENCE_EXILE_SOURCE, EVIDENCE_EXILE_SOURCES, FORAGE_EXILE_SOURCE, FORAGE_GRAVEYARD_CARDS,
)
from ..targeting import (
    TargetSpec,
    ability_target_specs,
    all_requirements_satisfiable,
    effects_target_specs,
    legal_targets,
    partition_targets,
    requirements_with_targets,
    resolved_count,
    spell_target_specs,
)
from ..graveyard_cast import has_targeted_graveyard_permission, graveyard_cast_grant_for, temporary_graveyard_pool_grant
from ..top_library import (
    may_cast_flash_from_top_of_library,
    may_cast_spell_from_top_of_library,
    may_play_land_from_top_of_library,
    top_library_life_payment_required,
)

#: Maximum hand size enforced at cleanup (RULE 402.2 / 514.1).


class LegalActionsMixin:
    """The `legal_actions` query and the UI-facing action-descriptor builders."""

    def has_legal_targets(self, player: Player, obj: GameObject) -> bool:
        """Whether every target ``obj`` requires can be legally chosen now.

        True for a non-targeting spell (no requirements to satisfy). RULE
        601.2c / 608.2b: a targeting spell needs at least one legal target
        per non-optional requirement, computed from the live board.
        """
        requirements = requirements_with_targets(self.state, player.id, obj)
        return all_requirements_satisfiable(requirements, self.state)
    def _planeswalker_attack_barred(self, player: Player, planeswalker: GameObject) -> bool:
        """"Creatures they control can't attack Jaces you control this turn." (Jace, Multiverse Architect) — RULE 508.1a: a
        ``(attacker, defending player, subtype)`` bar recorded in `GameState.no_attack_planeswalker_subtypes_this_turn`."""
        bars = self.state.no_attack_planeswalker_subtypes_this_turn
        if not bars:
            return False
        subtypes = continuous.derived_subtype_words(planeswalker)
        return any(
            attacker == player.id and defender == planeswalker.controller_id and subtype in subtypes
            for attacker, defender, subtype in bars
        )

    def _blight_cost_choice(self, player: Player, amount: int) -> dict[str, Any]:
        """RULE 701.68 + 601.2b/602.2b: the creatures a "Blight N" cost may put its -1/-1 counters on, so the UI
        can prompt instead of `RulesEngine.blight` auto-picking."""
        return {"count": 1, "amount": amount, "options": [
            {"instance_id": obj.instance_id, "name": obj.name}
            for obj in self.state.battlefield
            if obj.controller_id == player.id and obj.is_creature
        ]}

    def legal_defenders_for(self, player: Player) -> list[dict[str, Any]]:
        """Who ``player``'s creatures may attack (RULE 508.1a).

        Each attacking creature is declared attacking a player, a
        planeswalker an opponent controls, or a battle (RULE 310.5). Returns
        those choices as serializable specs the UI renders as targets (and
        `declare_attackers` validates against). In a solo goldfish there are
        no opponents, so this is empty — attacks become "bare" swings with
        no target.
        """
        defenders: list[dict[str, Any]] = []
        for other in self.state.players:
            if other.id == player.id or other.has_lost:
                continue
            defenders.append({"kind": "player", "id": other.id, "label": other.name})
        for obj in self.state.battlefield:
            if (obj.controller_id != player.id and obj.is_planeswalker and not self._planeswalker_attack_barred(player, obj)
                    # RULE 508.1c: "~ can't be attacked" (The Aetherspark, gated by its own static condition).
                    and not combat.combat_restrictions(obj, "cant_be_attacked")):
                defenders.append(
                    {"kind": "planeswalker", "instance_id": obj.instance_id, "label": obj.name}
                )
        # RULE 310.8b: a battle can be attacked by any player for whom its
        # *protector* is a defending player — i.e. by everyone except the
        # protector themselves. Deliberately not filtered by controller, so
        # a Siege's own controller can attack it (310.8b calls this out
        # explicitly): a Siege is protected by an opponent, and attacking
        # your own Siege to flip it is the card's whole point.
        for obj in self.state.battlefield:
            if not obj.is_battle or obj.protector_id in (None, player.id):
                continue
            defenders.append(
                {"kind": "battle", "instance_id": obj.instance_id, "label": obj.name}
            )
        return defenders
    @staticmethod
    def _target_bounds_read_announced_x(ability: Any, mode: Optional[int] = None) -> bool:
        """Whether one of the ability's target requirements is bounded by the removal its cost announces (MEC-172)."""
        specs = (effects_target_specs(ability.modes[mode]["effects"], ability_source=True)
                 if ability.modes and mode is not None else ability_target_specs(ability))
        return any(
            (spec.creature_filter or {}).get("stat_count_bound", {}).get("selector") == ANNOUNCED_REMOVAL_SELECTOR
            for spec in specs
        )

    def _activate_action(
        self, player: Player, source: GameObject, index: int, ability: ActivatedAbility,
        mode: Optional[int] = None,
    ) -> dict[str, Any]:
        """A ``activate_ability`` legal-action entry (RULE 602), mirroring the
        cast entry: cost label, ``{X}`` prompt, and per-requirement targets
        (marked ``locked`` when a required target has no legal option).

        ``mode`` (RULE 700.2, MEC-43 — Umezawa's Jitte) tags the entry with
        that mode and computes ``targets``/``locked`` under that mode's own
        effects only, mirroring `_cast_action`'s own ``mode`` param;
        `_activate_actions_for` calls this once per mode instead of once
        per ability when ``ability.modes`` is set."""
        action: dict[str, Any] = {
            "type": "activate_ability",
            "instance_id": source.instance_id,
            "ability_index": index,
            "name": source.name,
            "cost_label": self._cost_with_additions(source, ability.cost).label(),
            "description": ability.description or "",
        }
        if mode is not None:
            action["mode"] = mode
            action["mode_description"] = ability.modes[mode].get("description", "")
        if getattr(ability, "attach_kind", None):
            # RULE 301.5c/702.6a/702.151b: which attachment keyword this
            # ability is (equip/fortify/reconfigure) — see `ActivatedAbility.
            # attach_kind`'s docstring for why a bot wants to know.
            action["attach_kind"] = ability.attach_kind
        mana = ability.cost.mana
        remove_counters_x = ability.cost.remove_counters is not None and ability.cost.remove_counters[1] in (
            REMOVE_COUNTERS_X, REMOVE_COUNTERS_ANY,
        )
        # ENG-49: "Sacrifice X lands" announces X too (Copper-Leaf Angel).
        sacrifice_x = bool(ability.cost.sacrifice_count) and ability.cost.sacrifice_count[0] == SACRIFICE_COUNT_X
        tap_x = bool(ability.cost.tap_others) and ability.cost.tap_others[0] == TAP_OTHERS_X
        # PAR-247 (RULE 701.20 / 602.2b): "Reveal X <colour> cards from your hand" announces X too (the Martyrs).
        reveal_x = bool(ability.cost.reveal_x_color)
        if (mana.has_variable or remove_counters_x or sacrifice_x or tap_x or reveal_x
                or ability.cost.pay_energy == PAY_ENERGY_X or ability.cost.exile_others_total_mana_value_x
                or ability.cost.sacrifice_count_mana_value_x or ability.cost.discard_mana_value_x
                or ability.cost.exile_from_graveyard == EXILE_FROM_GRAVEYARD_X):
            action["has_x"] = True
            action["min_x"] = ability.cost.minimum_x
            action["max_x"] = self._max_x_for_activation_cost(player, source, ability.cost)
        announced_values = None
        if ability.cost.sacrifice_count_mana_value_x:
            pool = self._sacrifice_count_pool(player, ability.cost.sacrifice_count[1], source)
            announced_values = sorted({int(o.mana_value or 0) for o in pool})
        elif action.get("has_x") and self._target_bounds_read_announced_x(ability, mode):
            # MEC-172 / RULE 601.2b-c: the announced X is chosen before targets, and the bound depends on it ("power less
            # than or equal to the number of counters removed this way"), so the targets are offered per announced X.
            announced_values = list(range(int(action["min_x"]), int(action["max_x"]) + 1))
        if announced_values is not None:
            previous_x = source.x_paid
            by_x = {}
            try:
                for value in announced_values:
                    if not self.can_activate(player, source, ability, x=value):
                        continue
                    source.x_paid = value
                    options = self._ability_target_requirements(player, ability, source, mode=mode)
                    if all_requirements_satisfiable(options, self.state):
                        by_x[str(value)] = options
            finally:
                source.x_paid = previous_x
            values = [int(value) for value in by_x]
            action["targets_by_x"] = by_x
            action["allowed_x"] = values
            if values:
                action["min_x"], action["max_x"] = values[0], values[-1]
                requirements = by_x[str(values[-1])]
            else:
                requirements = self._ability_target_requirements(player, ability, source, mode=mode)
                action["locked"] = True
                action["lock_reason"] = "Kein gültiges Ziel im Spiel"
        else:
            requirements = self._ability_target_requirements(player, ability, source, mode=mode)
        if requirements:
            action["requires_target"] = True
            action["targets"] = requirements
            if not all_requirements_satisfiable(requirements, self.state):
                action["locked"] = True
                action["lock_reason"] = "Kein gültiges Ziel im Spiel"
        if ability.cost.tap_others:
            action["tap_cost"] = self._tap_cost_choice(player, source, ability.cost)
        if ability.cost.untap_others:
            # PAR-247 / RULE 602.2b: which tapped permanents untap is the player's pick; same `tap_cost` shape,
            # flagged ``untap`` (answered with `tap_choices`).
            action["tap_cost"] = self._untap_cost_choice(player, source, ability.cost)
        if ability.cost.reveal_x_color or ability.cost.reveal_shared_color:
            # PAR-247: the X cards shown; answered with `hand_card_choices` (exactly `x` of `options`).
            action["reveal_cost"] = self._reveal_cost_choice(player, ability.cost)
        if self._picks_counter_holder(ability.cost):
            # PAR-247 / RULE 602.2b: which permanent (and counter kind) pays "remove a counter from a ... you
            # control"; answered with `counter_choice` + `counter_kind`.
            action["counter_cost"] = self._counter_cost_choice(player, source, ability.cost)
        if ability.cost.station:
            # RULE 702.184a: exact-count-one, same `tap_cost` UI shape as
            # `tap_others` — see `_station_cost_choice`.
            action["tap_cost"] = self._station_cost_choice(player, source, ability.cost)
        if ability.cost.crew_power:
            # RULE 702.122a: which (and how many) untapped creatures pay a
            # Crew cost is the player's own choice — the `_crew_cost_choice`
            # UI shape (a power threshold, not `tap_cost`'s exact count).
            action["crew_cost"] = self._crew_cost_choice(player, source, ability.cost)
        if ability.cost.tap_total_power is not None:
            action['power_tap_cost'] = {'power_required': ability.cost.tap_total_power,
                'options': [{'instance_id': obj.instance_id, 'name': obj.name, 'power': int(obj.power or 0)}
                            for obj in self._crew_pool(player, source, crewing=False)]}
        if ability.cost.exile_instant_or_sorcery_spell:
            action['exile_cost'] = {'count': 1, 'spell': True, 'options': [
                {'instance_id': obj.instance_id, 'name': obj.name}
                for obj in self._exile_spell_cost_pool(player)
            ]}
        if ability.cost.exile_others and ability.cost.craft_materials is None:
            count, word = ability.cost.exile_others
            action["exile_cost"] = {"count": count, "options": [
                {"instance_id": obj.instance_id, "name": obj.name}
                for obj in self._sacrifice_count_pool(player, word, source)
            ]}
        if ability.cost.exile_others_total_mana_value_x:
            values = self._exile_value_cost_sums(player, source, ability.cost)
            action['allowed_x'] = values
            if values:
                action['min_x'], action['max_x'] = values[0], values[-1]
            action['exile_value_cost'] = {'options': [
                {'instance_id': obj.instance_id, 'name': obj.name, 'mana_value': obj.mana_value}
                for obj in self._sacrifice_count_pool(player, ability.cost.exile_others[1], source, exclude_source=True)
            ]}
            action.pop('exile_cost', None)
        if ability.cost.exile_from_graveyard_mana_value_x:
            action["graveyard_exile_cost"] = {"count": 1, "mana_value_equals_x": True, "options": [
                {"instance_id": card.instance_id, "name": card.name, "mana_value": card.mana_value}
                for card in player.graveyard
                if self._matches_sacrifice_type(card, ability.cost.exile_from_graveyard_filter, state=self.state)
            ]}
            values = sorted({option["mana_value"] for option in action["graveyard_exile_cost"]["options"]
                             if option["mana_value"] <= action.get("max_x", 0)})
            if values:
                action["min_x"], action["max_x"] = values[0], values[-1]
                action["allowed_x"] = values
        elif self._picks_graveyard_exile(ability.cost):
            # BUG-53 / RULE 602.2b: which graveyard cards pay "exile N cards from your graveyard" is the player's
            # pick; answered with `graveyard_exile_choices` (engine: `hand_card_choices`).
            pool = self._activation_graveyard_exile_pool(player, source, ability.cost)
            if ability.cost.exile_from_graveyard_single:
                # Only graveyards that alone hold enough cards can pay (RULE 602.2b; Night Soil's ruling).
                owners = {c.owner_id for c in pool if sum(o.owner_id == c.owner_id for o in pool)
                          >= ability.cost.exile_from_graveyard}
                pool = [c for c in pool if c.owner_id in owners]
            action["graveyard_exile_cost"] = {"count": "x" if ability.cost.exile_from_graveyard == EXILE_FROM_GRAVEYARD_X else ability.cost.exile_from_graveyard, "options": [
                {"instance_id": card.instance_id, "name": card.name, "mana_value": card.mana_value,
                 "owner_id": card.owner_id}
                for card in pool
            ]}
        if ability.cost.collect_evidence > 0 and "graveyard_exile_cost" not in action:
            # RULE 701.59a / 602.2b: "Collect evidence N" -- any number of graveyard cards whose mana values total N or
            # more; answered with `graveyard_exile_choices`, short picks are refused with nothing paid.
            _evidence_pool = self.rules._evidence_pool(player, exclude=source)
            action["graveyard_exile_cost"] = {
                "count": 0, "count_max": len(_evidence_pool), "minimum_mana_value": ability.cost.collect_evidence,
                "options": [{"instance_id": card.instance_id, "name": card.name, "mana_value": card.mana_value,
                             "owner_id": card.owner_id} for card in _evidence_pool],
            }
        if ability.cost.forage and "graveyard_exile_cost" not in action:
            # RULE 701.61a / 602.2b: a Food to sacrifice or three other graveyard cards, the player's pick; answered with
            # `graveyard_exile_choices` (a Food id alone, or the three card ids).
            action["graveyard_exile_cost"] = self._cast_exile_cost_offer(
                player, source, (FORAGE_EXILE_SOURCE, FORAGE_GRAVEYARD_CARDS, None))
        if ability.cost.put_opponent_exile_to_graveyard:
            # RULE 602.2b: which opponent-owned exiled card pays is the player's pick (`opponent_exile_choices`).
            action["opponent_exile_cost"] = self._opponent_exile_cost_choice(player)
        if ability.cost.return_to_hand and ability.cost.return_to_hand != RETURN_SELF_TO_HAND:
            action["return_cost"] = {"count": 1, "options": [
                {"instance_id": obj.instance_id, "name": obj.name}
                for obj in self._return_to_hand_pool(player, ability.cost.return_to_hand, ability.cost.return_to_hand_state)
            ]}
        elif ability.cost.return_to_hand_count:
            count, word = ability.cost.return_to_hand_count
            action["return_cost"] = {"count": count, "options": [
                {"instance_id": obj.instance_id, "name": obj.name}
                for obj in self._return_count_pool(player, word)
            ]}
        # MEC-138: an added "sacrifice a land" cost is offered like a printed one.
        total_cost = self._cost_with_additions(source, ability.cost)
        if self._offers_sacrifice_choice(total_cost):
            # RULE 602.1: which permanent pays a "Sacrifice a <type>" cost is
            # the player's own choice — offer the pool so the UI can prompt
            # instead of the engine auto-picking (see `_sacrifice_candidate`).
            action["sacrifice_cost"] = self._sacrifice_cost_choice(player, total_cost, source)
        cost = ability.cost
        if cost.discard > 0 and not cost.discard_random and not cost.discard_self:
            # RULE 602.2b / 701.8a: which cards pay "Discard a historic card" is the player's own choice (a random
            # discard and "your hand" / "X cards" are not); the board answers with `discard_choices`.
            action["discard_cost"] = {
                "count": cost.discard,
                'matching_names': cost.discard_matching_names,
                'different_names': cost.discard_different_names,
                "options": [{"instance_id": card.instance_id, "name": card.name, 'names': list(matching_name_keys(card.names)), 'mana_value': card.mana_value}
                            for card in self._discard_cost_pool(player, None, cost.discard_filter, source.name,
                                                                cost.discard if cost.discard_matching_names else 0)],
            }
        if cost.discard_mana_value_x:
            action['discard_cost']['mana_value_equals_x'] = True
            values = sorted({option['mana_value'] for option in action['discard_cost']['options']
                             if option['mana_value'] <= action.get('max_x', 0)})
            if values:
                action['allowed_x'] = values
                action['min_x'], action['max_x'] = values[0], values[-1]
        if cost.sacrifice_count_mana_value_x:
            # MEC-173 / RULE 602.2b: X is announced as the mana value of the permanent sacrificed, so only the mana values
            # that some legal permanent has are announceable, and each option names its own.
            pool = self._sacrifice_count_pool(player, cost.sacrifice_count[1], source)
            sacrifice = action.setdefault("sacrifice_cost", {"options": []})
            sacrifice["count"] = cost.sacrifice_count[0]  # one permanent; the bots read this
            sacrifice["options"] = [{"instance_id": o.instance_id, "name": o.name, "mana_value": int(o.mana_value or 0)}
                                    for o in pool]
            if "slots" in sacrifice:
                sacrifice["slots"] = [sacrifice["options"]]
            sacrifice["mana_value_equals_x"] = True
        if ability.cost.blight:
            action["blight_cost"] = self._blight_cost_choice(player, ability.cost.blight)
        return action
    def _activate_actions_for(
        self, player: Player, source: GameObject, index: int, ability: ActivatedAbility
    ) -> list[dict[str, Any]]:
        """One `activate_ability` action per legal mode (RULE 700.2, MEC-43's
        Umezawa's Jitte) — the `_modal_cast_actions` counterpart for an
        activated ability, or just the ordinary single offer when
        ``ability.modes`` isn't set. Scoped to the plain "choose one" shape
        only (`effect_binder.bind_ability` never builds anything wider for
        an activated ability yet)."""
        if not ability.modes:
            return [self._activate_action(player, source, index, ability)]
        # PAR-255 / RULE 700.2: a mode already chosen under "that hasn't been chosen" is not offered.
        spent = ability.exhausted_modes(self.state.internal_turn.number)
        return [
            self._activate_action(player, source, index, ability, mode=i)
            for i in range(len(ability.modes)) if i not in spent
        ]
    def _land_action(
        self, obj: GameObject, face: Optional[str] = None
    ) -> dict[str, Any]:
        """A ``play_land`` legal-action entry, tagging RULE 614.1's tapped-
        entry prediction (`RulesEngine.predict_land_tapped`) as
        ``enters_tapped`` so a client — `services/bots.py`'s `GreedyBot`,
        chiefly — can prefer an untapped land when it has a choice, without
        actually playing anything to find out. ``face="back"`` previews a
        modal DFC's back face (the same face a `play_land` action carrying
        ``face="back"`` actually plays).
        """
        card = self._face_card(obj, face) if face is not None else obj.card
        action: dict[str, Any] = {
            "type": "play_land",
            "instance_id": obj.instance_id,
            "name": card.name if card is not None else obj.name,
            "enters_tapped": self.rules.predict_land_tapped(obj, card=card),
        }
        if face is not None:
            action["face"] = face
        return action
    def _decorate_buyback_offer(self, player: Player, obj: GameObject, action: dict[str, Any], mode: Any,
                                pay_additional: bool) -> None:
        """RULE 702.27a: stamp the "cast, paying Buyback" offer -- the flag the cast reads back, the whole price, and the
        choices its non-mana cost asks (BUG-105)."""
        param = (obj.parametric_keywords or {}).get("buyback") or {}
        action["buyback"] = True
        action.pop("has_buyback", None)
        action["additional_cost_label"] = f"Buyback {param.get('cost', '')}".strip()
        action["effective_cost"] = self.effective_cast_cost(player, obj, 0, mode=mode, buyback=True).raw
        additional = self._additional_cost_with_escalate(
            obj, mode, 0, getattr(obj, "additional_cast_cost", None), pay_additional, buyback=True)
        if additional is not None:  # a pure-mana buyback asks nothing beyond the mana
            self._additional_cost_choice_fields(player, obj, action, additional, True)

    def _additional_cost_choice_fields(
        self, player: Player, obj: GameObject, action: dict[str, Any], additional_cost: Any, paying_additional: bool,
    ) -> None:
        """RULE 601.2b / 602.1: the choices a paid additional cost asks of the caster, as the offer fields the board and the
        bots answer (``sacrifice_count_cost``, ``discard_cost``, ``tap_cost`` ...). Shared by the spell's own additional cost
        and (BUG-105) the non-mana part of a kicked or bought-back cast."""
        if paying_additional and additional_cost.tap_others:
            # RULE 601.2b / 602.1: which permanents are tapped is the caster's pick, never an engine auto-pick.
            action["tap_cost"] = self._tap_cost_choice(player, obj, additional_cost)
            if additional_cost.tap_others[0] == SACRIFICE_COUNT_ANY:
                # RULE 107.1c: "any number of" -- announced from zero up to the whole pool.
                action["tap_cost"].update(count=0, count_max=len(action["tap_cost"]["options"]))
            if additional_cost.tap_others[1] == "conspire":
                action["additional_cost_label"] = "Conspire"
        if paying_additional and additional_cost.exile_creature:
            # RULE 601.2b: the creature exiled is the caster's pick (answered with `sacrifice_choices`).
            action["sacrifice_count_cost"] = {
                "count": 1, "verb": "exile",
                "options": [{"instance_id": c.instance_id, "name": c.name}
                            for c in self.state.permanents_controlled_by(player.id) if c.is_creature],
            }
        if paying_additional and additional_cost.exile_hand_cards == SACRIFICE_COUNT_ANY:
            pool = self._cast_hand_exile_pool(player, obj, additional_cost)
            action["hand_exile_cost"] = {
                "count": 0, "count_max": len(pool),
                "options": [{"instance_id": c.instance_id, "name": c.name} for c in pool],
            }
        if (paying_additional and additional_cost.remove_counters
                and additional_cost.remove_counters[1] == REMOVE_COUNTERS_ANY):
            kind = additional_cost.remove_counters[0]
            holders = [o for o in self.state.permanents_controlled_by(player.id)
                       if continuous.matches_permanent_word(o, additional_cost.remove_counters_from)
                       and o.counters.get(kind, 0) > 0]
            # RULE 601.2b: one pick per counter removed; a holder is offered as many times as it has counters.
            action["counter_removal_cost"] = {
                "count": 0, "count_max": sum(o.counters.get(kind, 0) for o in holders), "counter_kind": kind,
                "options": [{"instance_id": o.instance_id, "name": o.name, "counters": o.counters.get(kind, 0)}
                            for o in holders],
            }
        if (paying_additional and additional_cost.sacrifice
                and additional_cost.sacrifice not in (SACRIFICE_SELF, SACRIFICE_ENCHANTED)
                and not additional_cost.sacrifice_also and additional_cost.either_alt is None
                and not (additional_cost.sacrifice_count or additional_cost.return_pick
                         or additional_cost.exile_creature or additional_cost.sacrifice_filter)):
            # RULE 601.2b: "As an additional cost to cast this spell, sacrifice a creature." -- which permanent
            # pays is the caster's pick, so every legal one is offered (a bot or the board answers with
            # ``sacrifice_choices``; `cast_spell` reads the single pick back as the cost's ``sacrifice_choice``).
            action["sacrifice_count_cost"] = {
                "count": 1,
                "options": [{"instance_id": c.instance_id, "name": c.name}
                            for c in self._sacrifice_cost_candidates(player, obj, additional_cost.sacrifice)],
            }
        if paying_additional and additional_cost.sacrifice_filter:
            action["sacrifice_count_cost"] = {
                "count": 1,
                "options": [{"instance_id": c.instance_id, "name": c.name}
                            for c in self._cast_sacrifice_filter_pool(player, additional_cost)],
            }
        if paying_additional and additional_cost.choose_creature_type:
            # RULE 601.2b: the creature type is announced with the cast (answered with ``chosen_type``).
            from ...models.cards.creature_types import CREATURE_SUBTYPES
            action["chosen_type_cost"] = {"options": sorted(CREATURE_SUBTYPES)}
        if paying_additional and additional_cost.put_opponent_exile_to_graveyard:
            action["opponent_exile_cost"] = self._opponent_exile_cost_choice(player)
        if paying_additional and additional_cost.sacrifice_count:
            count, kind = additional_cost.sacrifice_count
            if kind == "casualty":
                action["additional_cost_label"] = f"Casualty {obj.parametric_keywords['casualty']['n']}"
            pool = self._sacrifice_count_pool(player, kind, obj)
            if count == SACRIFICE_COUNT_HALF:
                from ..effect_amounts import pool_fraction
                count = pool_fraction(sum(o.is_land for o in self.state.permanents_controlled_by(player.id)),
                                      2, additional_cost.sacrifice_fraction_round_up)
            action["sacrifice_count_cost"] = {
                # RULE 107.1c: "any number of" announces from zero up to the whole pool.
                "count": "x" if count == SACRIFICE_COUNT_X else 0 if count == SACRIFICE_COUNT_ANY else count,
                "options": [{"instance_id": c.instance_id, "name": c.name, "mana_value": c.mana_value}
                            for c in pool],
            }
            if count == SACRIFICE_COUNT_ANY:
                action["sacrifice_count_cost"]["count_max"] = len(pool)
            if additional_cost.sacrifice_count_mana_value_x:
                action["sacrifice_count_cost"]["mana_value_equals_x"] = True
        if paying_additional and additional_cost.return_pick:
            # RULE 601.2b: which permanent is returned is the caster's pick -- the shared one-permanent cost
            # picker, flagged so the UI words it as a return, not a sacrifice.
            action["sacrifice_count_cost"] = {
                "count": "x" if additional_cost.return_pick_count is None else additional_cost.return_pick_count,
                "verb": "return",
                "options": [{"instance_id": c.instance_id, "name": c.name}
                            for c in self._sacrifice_count_pool(player, additional_cost.return_pick, obj)],
            }
        if paying_additional and additional_cost.reveal_from_hand:
            action["reveal_cost"] = {"count": 1, "options": [
                {"instance_id": card.instance_id, "name": card.name}
                for card in self._cast_reveal_candidates(player, obj, additional_cost.reveal_from_hand)
            ]}
        if paying_additional and additional_cost.behold_count:
            # RULE 701.4a: which objects are beheld is the caster's pick -- the shared reveal picker (answered with
            # ``hand_card_choices``), one option per permanent that may be chosen and per hand card that may be revealed.
            count, creature_type = additional_cost.behold_count
            action["reveal_cost"] = {"count": count, "verb": "behold", "options": [
                {"instance_id": item.instance_id, "name": item.name}
                for item in self._cast_behold_pool(player, obj, creature_type)]}
        if paying_additional and additional_cost.blight:
            action["blight_cost"] = self._blight_cost_choice(player, additional_cost.blight)
        discard_n = getattr(additional_cost, "discard", 0)
        if discard_n == DISCARD_X:
            # The client supplies the announced X alongside the cast;
            # the pool is still useful, while its final count is
            # validated by `cast_spell`.
            discard_n = 0
        if paying_additional and discard_n and discard_n != DISCARD_HAND and not additional_cost.discard_random:
            pool = self._discard_cost_pool(player, exclude=obj, filter_word=additional_cost.discard_filter)
            action["discard_cost"] = {
                "count": discard_n,
                "options": [
                    {"instance_id": c.instance_id, "name": c.name}
                    for c in pool
                ],
            }

    def _cast_exile_cost_offer(self, player, obj, source) -> dict[str, Any]:
        """The wire form of one graveyard-exile cost of a cast (`_cast_exile_cost_sources`): what the caster picks from."""
        kind, count, exile_filter = source

        def option(card):
            return {"instance_id": card.instance_id, "name": card.name, "mana_value": card.mana_value,
                    "owner_id": card.owner_id}

        if kind in EVIDENCE_EXILE_SOURCES:
            # RULE 701.59a / 601.2b: "collect evidence N" -- any number of other graveyard cards whose mana values total
            # N or more (``minimum_mana_value``); finishing short of it is refused with nothing paid.
            pool = self.rules._evidence_pool(player, exclude=obj)
            return {"kind": kind, "count": 0, "count_max": len(pool), "minimum_mana_value": count,
                    "options": [option(card) for card in pool]}
        if kind == FORAGE_EXILE_SOURCE:
            # RULE 701.61a / 601.2b: a Food to sacrifice (``food_options``) or three other graveyard cards.
            pool = self.rules._forage_graveyard_pool(player, obj)
            return {"kind": kind, "count": count, "forage": True,
                    "food_options": [{"instance_id": f.instance_id, "name": f.name} for f in self.rules._forage_foods(player)],
                    "options": [option(card) for card in pool] if len(pool) >= count else []}
        return {"kind": kind, "count": count,
                "options": [option(card) for card in self._graveyard_exile_cost_candidates(
                    player, len(player.graveyard), exile_filter) if card is not obj]}

    def _alt_offer_additional_fields(
        self, player: Player, obj: GameObject, action: dict[str, Any], *, alt_cost: bool, pay_additional: bool,
    ) -> None:
        """RULE 118.9d / 601.2b: an alternative cost (or free cast) replaces only the mana cost, so the spell's own additional
        costs are still announced and paid -- BUG-110. The offer carries the caster's picks for them (Village Rites'
        sacrifice under Fist of Suns), locks while the mandatory one is unpayable, and lists Kicker for an
        alternative-cost cast (the optional "pay it" siblings are built by `_offer_cast`)."""
        additional = getattr(obj, "additional_cast_cost", None)
        optional = getattr(obj, "additional_cast_cost_optional", False)
        if additional is not None and additional.either_alt is not None and pay_additional:
            additional = additional.either_alt
        if additional is not None and not additional.is_free:
            paying = not optional or pay_additional
            if optional:
                action["additional_cost_optional"] = True
            if paying:
                if pay_additional:
                    action["pay_additional"] = True
                action["additional_cost_label"] = additional.label()
                picks: dict[str, Any] = {}
                self._additional_cost_choice_fields(player, obj, picks, additional, True)
                for key, value in picks.items():
                    action.setdefault(key, value)  # an Emerge/Offering pick already on the offer stays
                if not self._can_pay_additional_cast_cost(
                        player, obj, getattr(obj, "additional_cast_cost", None), x=0, pay_additional=pay_additional):
                    action["locked"] = True
                    action["lock_reason"] = "Zusätzliche Kosten nicht bezahlbar"
        if alt_cost and self._kicker_cost(obj) is not None:
            # RULE 702.33a: Kicker is an additional cost, payable on top of an alternative cost.
            kicker_cost = self._kicker_cost(obj)
            action["has_kicker"] = True
            kicker_text = ((obj.parametric_keywords or {}).get("kicker") or {}).get("cost")
            action["kicker_cost"] = kicker_text if kicker_text and self._keyword_additional_costs(obj, 1) else kicker_cost.raw
            action["kicker_multi"] = self._repeatable_extra_mana_cost(obj)
            action["max_kicker"] = self.max_affordable_kicker(player, obj, alt_cost=True)
            if kicker_costs.is_multi_cost(obj):
                action["kicker_costs"] = kicker_costs.kicker_cost_texts(obj)

    @splice.with_splice
    @replicate_mechanic.offer_payments
    def _cast_action(
        self,
        player: Player,
        obj: GameObject,
        face: str = "front",
        mode: Optional[Any] = None,
        entwine: bool = False,
        free: bool = False,
        alt_cost: bool = False,
        blitz: Optional[int] = None,
        evoke: bool = False,
        warp: bool = False,
        surge: bool = False,
        help_pay: bool = False,
        bestow: bool = False,
        pay_additional: bool = False,
        bargained: bool = False,
        teamwork: bool = False,
        gift_opponent_id: Optional[str] = None,
        assist_x: Optional[int] = None,
        buyback: bool = False,
    ) -> dict[str, Any]:
        """A ``cast_spell`` legal-action entry, flagging ``{X}`` and targets.

        ``buyback`` (BUG-105, RULE 702.27a) builds the "cast, paying Buyback" sibling offer, the Bargain idiom: its payment
        choices (what a "Buyback--Sacrifice a land" cost sacrifices) are listed on it, so the board and the bots answer them.

        ``free``/``alt_cost`` (MEC-15) build the RULE 601.2f-adjacent
        free-cast / RULE 118.9 alternative-cost sibling offer instead of the
        plain mana-cost one — `_offer_cast` calls this once per castable
        payment method, never more than one of the three flags set at once.
        Both skip the mana-value/{X}/Kicker/Buyback/cost-reduction fields
        below entirely (none of them apply to either alternative), and
        ``alt_cost`` surfaces its own `ActivationCost.label()` the same way
        ``additional_cost_label`` does.

        ``has_x`` tells the UI to prompt for a value; ``max_x`` is the
        highest it can offer up front (still re-validated server-side by
        `cast_spell`, which re-checks payability for the chosen ``x``).

        For a *targeting* spell (RULE 115) it reports ``requires_target`` and
        the per-requirement ``targets`` (the legal choices on the current
        board). When no legal target exists the entry is marked ``locked``
        with a reason — the UI renders it with a 🔒 and can't cast it, which
        is the offer-time face of RULE 601.2c.

        ``face="back"``/``"fuse"`` build this for a second castable face
        (see `_face_card`): ``obj`` is temporarily rebound onto that face
        (so targeting/cost read its *own* abilities, not the front's) then
        restored before returning — a pure preview, unlike `cast_spell`'s
        real (and rollback-on-failure) switch.

        ``mode`` (an index into ``obj.spell_modes``, or ``"both"``) tags the
        entry with that mode (RULE 700.2 — see `_modal_cast_actions`, which
        calls this once per mode instead of once per ``obj``) and computes
        ``targets``/``locked`` under that mode's own effects only.
        """
        if gift_opponent_id is not None:
            # RULE 702.174a: the "cast + promise a gift to `<opponent>`" offer. Previewed with the
            # promise stamped, so a part that exists only if the gift was promised (and its
            # targets, RULE 702.174m) is what the requirements below describe; restored after.
            saved = (obj.gift_promised, obj.gift_recipient_id)
            obj.gift_promised, obj.gift_recipient_id = True, gift_opponent_id
            obj._gift_preview = True
            try:
                action = self._cast_action(player, obj, face=face, mode=mode, entwine=entwine, free=free,
                                           alt_cost=alt_cost, blitz=blitz, evoke=evoke, warp=warp, surge=surge, help_pay=help_pay,
                                           pay_additional=pay_additional)
            finally:
                obj.gift_promised, obj.gift_recipient_id = saved
                del obj._gift_preview
            opponent = self.state.player_by_id(gift_opponent_id)
            action["gift_opponent_id"] = gift_opponent_id
            action["gift_opponent_name"] = getattr(opponent, "name", gift_opponent_id)
            action["gift_quality"] = str(((obj.parametric_keywords or {}).get("gift") or {}).get("quality") or "")
            return action
        # A card in hand promised nothing, whatever an earlier cast of it left stamped (unless
        # this is the gift preview above, which stamped it on purpose).
        if not getattr(obj, "_gift_preview", False):
            obj.gift_promised, obj.gift_recipient_id = False, None
        if face in ("back", "fuse", "prototype", "overload", "cleave"):
            alt = self._face_card(obj, face)
            snapshot = self.rules.snapshot_face(obj)
            self.rules.switch_to_face(obj, alt)
            obj.cleaved = face == "cleave"  # the preview is of a cleaved spell, so its {X} is the cleave cost's
            try:
                action = self._cast_action(player, obj)
            finally:
                obj.cleaved = False
                self.rules.restore_face(obj, snapshot)
            action["face"] = face
            if face in ("prototype", "overload", "cleave"):
                action["cost_label"] = self.effective_cast_cost(player, obj, face=face).raw
                action["effective_cost"] = action["cost_label"]
            return action
        if face == "disturb":
            cost = self.effective_cast_cost(player, obj, face=face)
            back = self._face_card(obj, face)
            snapshot = self.rules.snapshot_face(obj)
            self.rules.switch_to_face(obj, back)
            try:
                action = self._cast_action(player, obj)
            finally:
                self.rules.restore_face(obj, snapshot)
            action.update(face=face, cast_from_graveyard=face, cost_label=cost.raw, effective_cost=cost.raw)
            return action
        if face == more_than_meets_the_eye.CONVERTED_FACE:
            # RULE 702.162a / 712.6b: preview the converted cast — ``obj`` is temporarily the back face (the
            # spell's targets and abilities are its own), then restored; the offer carries the More Than Meets the
            # Eye cost and the front face's mana value (RULE 712.6b: a converted spell's value uses the front cost).
            cost = more_than_meets_the_eye.cost_of(obj)
            front_value = self.rules.mana_cost_of(obj.card).converted_mana_cost
            snapshot = self.rules.snapshot_face(obj)
            setattr(obj, more_than_meets_the_eye.CAST_COST_ATTR, str(cost.raw))
            self.rules.switch_to_face(obj, obj.card.back_face())
            obj.transformed = True
            try:
                action = self._cast_action(player, obj)
            finally:
                obj.transformed = False
                self.rules.restore_face(obj, snapshot)
                delattr(obj, more_than_meets_the_eye.CAST_COST_ATTR)
            for key in ("has_x", "max_x"):
                action.pop(key, None)
            action["name"] = obj.name
            action["face"] = more_than_meets_the_eye.CONVERTED_FACE
            action["more_than_meets_the_eye"] = True
            action["mtmte_cost_label"] = cost.raw
            action["back_name"] = obj.card.back_name
            action["mana_value"] = front_value
            action["cost_label"] = self.effective_cast_cost(
                player, obj, face=more_than_meets_the_eye.CONVERTED_FACE).raw
            if "effective_cost" in action:
                action["effective_cost"] = action["cost_label"]
            return action
        if bestow:
            # RULE 702.103: preview the Bestow cast — reshape ``obj`` to a
            # bestowed Aura spell so the target-requirement tail below
            # synthesizes "enchant creature" (`targeting.spell_target_specs`),
            # then tag the offer with its own cost. Restored before
            # returning — a pure preview, like the second-face branch above.
            self.rules._begin_bestow(obj)
            try:
                action = self._cast_action(player, obj)
            finally:
                self.rules._end_bestow(obj)
            action["face"] = "bestow"
            action["bestow"] = True
            bestow_cost = self._bestow_cost(obj)
            if bestow_cost is not None:
                action["mana_value"] = bestow_cost.converted_mana_cost
                action["base_cost"] = bestow_cost.raw
                action["bestow_cost_label"] = bestow_cost.raw
                action["effective_cost"] = self.effective_cast_cost(player, obj, face="bestow").raw
            if not self.can_cast(player, obj, face="bestow"):
                action["locked"] = True
                action["lock_reason"] = "Manakosten nicht bezahlbar"
            return action
        action = {"type": "cast_spell", "instance_id": obj.instance_id, "name": obj.name}
        escalate_count = self._escalate_tap_count(obj, mode)
        if escalate_count:
            action["tap_cost"] = {"count": escalate_count, "options": [
                {"instance_id": candidate.instance_id, "name": candidate.name}
                for candidate in self._escalate_tap_candidates(player)
            ]}
        if teamwork:
            # Preview the conditional modal header with this optional cost
            # announced; the real cast sets the same ephemeral marker before
            # target legality is checked.
            obj._modal_announced_teamwork = True
            params = (getattr(obj, "parametric_keywords", None) or {}).get("teamwork") or {}
            action["teamwork"] = True
            action["teamwork_power"] = int(params.get("n", 0))
            action["teamwork_candidates"] = [
                {"instance_id": candidate.instance_id, "name": candidate.name, "power": candidate.power}
                for candidate in self._teamwork_candidates(player)
            ]
        if self._can_cast_foretold(player, obj):
            foretell_cost = self._foretell_cost(obj)
            action["foretell"] = True
            if foretell_cost is not None:
                action["foretell_cost_label"] = foretell_cost.raw
        if bargained:
            # RULE 702.166: Bargain is an optional additional cost, so this
            # is a distinct cast offer rather than a decoration on the plain
            # one.  Clients must round-trip this flag when casting.
            action["bargained"] = True
            action["bargain_cost_label"] = "Bargain"
            # RULE 702.166a/b, 601.2b: the sacrificed artifact, enchantment or token is the caster's pick.
            action["sacrifice_count_cost"] = {
                "count": 1, "options": [{"instance_id": c.instance_id, "name": c.name}
                                        for c in self._bargain_pool(player)]}
        if mode is not None:
            action["mode"] = mode
            action["mode_description"] = self._mode_description(obj, mode)
        if blitz is not None:
            from ..blitz import costs_for

            option = costs_for(self.state, player, obj)[blitz]
            payment = option.payment
            action["blitz"] = blitz
            action["blitz_cost_label"] = payment.label()
            action["cost_label"] = self.effective_cast_cost(player, obj, option.minimum_x(obj.card), blitz=blitz, mode=mode).raw
            action["mana_value"] = obj.mana_value
            if payment.discard:
                action["discard_cost"] = {
                    "count": payment.discard,
                    "options": [
                        {"instance_id": candidate.instance_id, "name": candidate.name}
                        for candidate in player.hand if candidate is not obj
                    ],
                }
        if warp:
            action["warp"] = True
            action["warp_cost_label"] = self._warp_cost(obj).raw
            action["cost_label"] = self.effective_cast_cost(player, obj, warp=True, mode=mode).raw
        if free or alt_cost or evoke or surge:
            # RULE 601.2f-adjacent free cast / RULE 118.9 alternative cost
            # (MEC-15) / RULE 702.74b Evoke (MEC-42) / RULE 702.117 Surge — a wholly different
            # payment method from the printed mana cost, so none of the
            # mana-value/{X}/Kicker/Buyback/cost-reduction/additional-cost
            # fields below apply; only the target-requirement tail (below
            # the entwine/mana block) is still relevant, since targets
            # don't depend on how the spell was paid for.
            if free:
                action["free"] = True
            elif alt_cost:
                action["alt_cost"] = True
                emerge = self._emerge_payment(player, obj)
                if emerge is not None:
                    action['alt_cost_label'] = 'Emerge ' + obj.parametric_keywords['emerge']['cost'] + ' — Kreatur opfern; generische Kosten um ihren Manawert reduzieren'
                    # Reuse the board's existing one-permanent cost picker.
                    action['sacrifice_count_cost'] = {'count': 1, 'options': [
                        {'instance_id': candidate.instance_id, 'name': candidate.name}
                        for candidate in self.state.permanents_controlled_by(player.id)
                        if self._emerge_payment(player, obj, candidate.instance_id) is not None
                    ]}
                offering = self._offering_payment(player, obj)
                if offering is not None:
                    quality = obj.parametric_keywords["offering"]["quality"]
                    action["alt_cost_label"] = f"{quality.capitalize()} offering"
                    action["sacrifice_count_cost"] = {"count": 1, "options": [
                        {"instance_id": candidate.instance_id, "name": candidate.name}
                        for candidate in self.state.permanents_controlled_by(player.id)
                        if self._offering_payment(player, obj, candidate.instance_id) is not None
                    ]}
                alt_cast_cost = getattr(obj, "alt_cast_cost", None) or (
                    continuous.granted_alt_cast_cost_for(self.state, player, obj.card, obj)
                    if obj is not None else None
                )
                if alt_cast_cost is not None:
                    action["alt_cost_label"] = alt_cast_cost.label()
                    if alt_cast_cost.collect_evidence > 0:
                        # RULE 118.9 / 701.59a: "collect evidence N rather than pay the mana cost" (Conspiracy Unraveler's
                        # grant) -- the caster names the graveyard cards with the cast (`graveyard_exile_choices`).
                        action["graveyard_exile_cost"] = self._cast_exile_cost_offer(
                            player, obj, (ALT_EVIDENCE_EXILE_SOURCE, alt_cast_cost.collect_evidence, None))
            elif surge:
                action["surge"] = True
                surge_cost = self._surge_cost(obj)
                if surge_cost is not None:
                    action["surge_cost_label"] = surge_cost.raw
            else:
                action["evoke"] = True
                evoke_cost = self._evoke_cost(obj) or continuous.granted_evoke_cost_for(self.state, obj)
                if evoke_cost is not None:
                    action["evoke_cost_label"] = evoke_cost.raw
                else:
                    color = self._evoke_exile_hand_color(obj)
                    if color is not None:
                        action["evoke_cost_label"] = f"Exile a {color} card from your hand"
            self._alt_offer_additional_fields(player, obj, action, alt_cost=alt_cost, pay_additional=pay_additional)
        else:
            # RULE 702.42a: the Entwine offer is the same "both modes" action as
            # RULE 700.2e's, but priced — so it carries its cost and locks when
            # that cost can't be paid, which the free ``or_both`` offer never does.
            if entwine:
                entwine_cost = self._entwine_cost(obj)
                action["entwine"] = True
                action["entwine_cost"] = str(obj.spell_modes_entwine) if entwine_cost is not None else ""  # the whole printed cost
                if not self.can_cast(player, obj, entwine=True):
                    action["locked"] = True
                    action["lock_reason"] = "Verflechten-Kosten nicht bezahlbar"
            cost = self._warp_cost(obj) if warp else self.rules.mana_cost_of(obj.card)
            cast_face = "cleave" if obj.cleaved else "front"
            if obj.cleaved:
                cost = self.effective_cast_cost(player, obj, face=cast_face)  # RULE 702.148a: the cleave cost's own {X}
            # RULE 202.3: the printed mana value, always present — a client
            # ordering offers by cost (`services/bots.py`' cheapest-first line)
            # otherwise has nowhere to read it from, since `GameObject.to_dict`
            # carries board state rather than printed characteristics.
            action["mana_value"] = self.rules.mana_cost_of(obj.card).converted_mana_cost
            # RULE 601.2b (PAR-30 — Crashing Wave / Foggy Swamp Visions /
            # Waterbender's Restoration): a spell whose only {X} lives in a
            # *mandatory* "waterbend {X}" additional cost still announces X
            # (the body reads it as `x_paid`). `effective_cast_cost` already
            # folds `additional_cast_cost.mana.with_x(x)`, so `max_affordable_x`
            # is correct for it — this is purely the missing offer-time flag.
            _add = getattr(obj, "additional_cast_cost", None)
            _add_has_x = (
                _add is not None and not getattr(obj, "additional_cast_cost_optional", False)
                and (
                    (getattr(_add, "mana", None) is not None and _add.mana.has_variable)
                    or getattr(_add, "pay_life", 0) == PAY_LIFE_X
                    or getattr(_add, "discard", 0) == DISCARD_X
                    or getattr(_add, "exile_from_graveyard", 0) == EXILE_FROM_GRAVEYARD_X
                    or (getattr(_add, "sacrifice_count", None) and _add.sacrifice_count[0] == SACRIFICE_COUNT_X)
                    or getattr(_add, "sacrifice_count_mana_value_x", False)
                    or (getattr(_add, "return_pick", None) and _add.return_pick_count is None)
                )
            )
            if cost.has_variable or _add_has_x:
                action["has_x"] = True
                action["max_x"] = assist_x if assist_x is not None else self.max_affordable_x(player, obj, warp=warp, face=cast_face)
                if _add is not None and _add.sacrifice_count and _add.sacrifice_count[0] == SACRIFICE_COUNT_X:
                    action["max_x"] = min(action["max_x"], len(self._sacrifice_count_pool(player, _add.sacrifice_count[1], obj)))
                if _add is not None and _add.sacrifice_count_mana_value_x:
                    # RULE 601.2b (Nahiri's Sacrifice): only the mana values of permanents that can be sacrificed.
                    values = sorted({int(o.mana_value or 0)
                                     for o in self._sacrifice_count_pool(player, _add.sacrifice_count[1], obj)})
                    action["allowed_x"] = values
                    if values:
                        action["min_x"], action["max_x"] = values[0], values[-1]

            # RULE 702.33: surface Kicker/Multikicker so the UI can prompt for
            # how many times to pay it, the same "has_x/max_x" shape as {X}.
            kicker_cost = self._kicker_cost(obj)
            if kicker_cost is not None:
                action["has_kicker"] = True
                kicker_text = ((obj.parametric_keywords or {}).get("kicker") or {}).get("cost")
                action["kicker_cost"] = kicker_text if kicker_text and self._keyword_additional_costs(obj, 1) else kicker_cost.raw
                if "kicker" not in (getattr(obj, "parametric_keywords", None) or {}):
                    action["kicker_keyword"] = "squad" if "squad" in obj.parametric_keywords else "offspring"
                action["kicker_multi"] = self._repeatable_extra_mana_cost(obj)
                action["max_kicker"] = self.max_affordable_kicker(player, obj)
                squad = obj.parametric_keywords.get("squad", {})
                if squad.get("discard"):
                    action["squad_discard_cost"] = {"count": squad["discard"], "options": [
                        {"instance_id": card.instance_id, "name": card.name} for card in player.hand if card is not obj
                    ]}
                if squad.get("exile"):
                    action["squad_exile_cost"] = {"count": squad["exile"], "options": [
                        {"instance_id": card.instance_id, "name": card.name, "owner_id": card.owner_id}
                        for card in player.graveyard if card is not obj
                    ]}
                if kicker_costs.is_multi_cost(obj):
                    # RULE 702.33b/d (ENG-62): "Kicker A and/or B" -- send ``kicked`` as a list of
                    # indices into ``kicker_costs``; ``kicker_options`` are the affordable combinations.
                    action["kicker_costs"] = kicker_costs.kicker_cost_texts(obj)
                    action["kicker_options"] = self.affordable_kicker_combinations(player, obj)
                if kicker_cost.has_variable:
                    # PAR-7: Kicker's own {X} (Emblazoned Golem) — the same
                    # "has_x/max_x" shape as the spell's own {X} above, but for
                    # the value announced *inside* Kicker's cost.
                    action["kicker_has_x"] = True
                    action["kicker_max_x"] = self.max_affordable_kicker_x(player, obj)

            # RULE 702.27: surface Buyback so the UI can offer a "pay to buy
            # back" toggle, locked when its own cost isn't affordable.
            buyback_cost = self._buyback_cost(obj)
            if buyback_cost is not None:
                action["has_buyback"] = True
                action["buyback_cost"] = self._keyword_cost_adjusted(buyback_cost, "buyback", player, obj).raw
                if self._keyword_additional_costs(obj, 0, True):
                    action["buyback_cost"] = obj.parametric_keywords["buyback"]["cost"]  # BUG-105: the whole printed cost
                action["buyback_affordable"] = self.can_cast(player, obj, buyback=True)

            # RULE 702.34/702.138: a graveyard cast is by definition via
            # Flashback/Escape's own alternative cost, not the printed one — tag
            # it so the UI can label the offer distinctly from a normal cast.
            # RULE 601.2h (BUG-54): a standing permission's, Escape's or the spell's own additional "exile N cards
            # from your graveyard" cost is the caster's pick; the first such cost is answered with
            # `graveyard_exile_choices` (`_cast_exile_cost_sources` orders them like the cast path does).
            cast_additional = getattr(obj, "additional_cast_cost", None)
            if self._keyword_additional_costs(obj, 0, False, entwine):
                # MEC-187: Entwine's, each announced Splice card's and each Replicate payment's cost join the spell's own.
                cast_additional = self._additional_cost_with_escalate(
                    obj, mode, 0, cast_additional, pay_additional, entwine=entwine)
            cast_paying = cast_additional is not None and (
                not getattr(obj, "additional_cast_cost_optional", False) or pay_additional)
            exile_sources = self._cast_exile_cost_sources(player, obj, cast_additional, cast_paying, pay_additional, alt_cost=alt_cost)
            if cast_paying and cast_additional.exile_from_graveyard == EXILE_FROM_GRAVEYARD_X:
                # RULE 107.3 / 601.2h (Flash of Insight): "exile X blue cards" -- X is announced, the picks answer it.
                pool = [card for card in self._graveyard_exile_cost_candidates(
                    player, len(player.graveyard), cast_additional.exile_from_graveyard_filter) if card is not obj]
                action["graveyard_exile_cost"] = {
                    "count": "x",
                    "options": [{"instance_id": card.instance_id, "name": card.name,
                                 "mana_value": card.mana_value, "owner_id": card.owner_id} for card in pool],
                }
                if action.get("has_x"):
                    action["max_x"] = min(action.get("max_x", len(pool)), len(pool))
            if exile_sources:
                offers = [self._cast_exile_cost_offer(player, obj, source) for source in exile_sources]
                action["graveyard_exile_cost"] = offers[0]
                if len(offers) > 1:
                    # RULE 601.2b: several graveyard-exile costs on one cast (a standing permission and collect evidence);
                    # one `graveyard_exile_choices` list answers them in this order, each cost taking its own count
                    # (a forage one id for a Food or three, collect evidence the rest).
                    action["graveyard_exile_costs"] = offers
            graveyard_keyword = self._graveyard_cast_keyword(obj) if obj in player.graveyard else None
            if obj.card.has_aftermath and obj in player.graveyard:
                action["cast_from_graveyard"] = "aftermath"
            if graveyard_keyword is not None:
                action["cast_from_graveyard"] = graveyard_keyword
                if graveyard_keyword == "jump_start":
                    action["discard_cost"] = {"count": 1, "options": [
                        {"instance_id": card.instance_id, "name": card.name} for card in player.hand
                    ]}
                if graveyard_keyword == "escape":
                    escape_cost = self._escape_cost(obj)
                    if escape_cost is not None and escape_cost.exile_from_graveyard:
                        action["escape_exile_count"] = escape_cost.exile_from_graveyard
                if graveyard_keyword == "beam_me_up":
                    # RULE 702.196a / 601.2h: which creature is returned is the caster's pick -- the shared
                    # one-permanent cost picker, one option per creature that may be returned (702.196b).
                    action["sacrifice_count_cost"] = {
                        "count": 1, "verb": "return",
                        "options": [{"instance_id": c.instance_id, "name": c.name}
                                    for c in self.beam_me_up_return_pool(player, obj)],
                    }

            # MEC-31: RULE 702.172a Spree / RULE 702.120 Escalate — this
            # specific mode *combination*'s own surcharge on top of the
            # printed cost, distinct from every cost adjustment below (those
            # apply the same regardless of which modes were chosen; this one
            # varies per combination, which is exactly why `_modal_cast_
            # actions` offers one action per combination rather than one
            # shared offer with a menu). Locked the same way Entwine's own
            # priced "both" offer is above, since two combinations of the
            # same card can differ in whether they're affordable at all.
            modal_extra_cost = self._modal_extra_cost(obj, mode) if mode is not None else None

            # Static cost adjustment (RULE 601.2f): surface base vs. reduced so the
            # UI can show "was {3}, now {1}" and the static-effects panel can
            # attribute it. Only attached when something actually changes the cost.
            reduction, contributors = continuous.cost_reduction_for(self.state, player, obj)
            priced = obj
            if bargained:  # RULE 601.2b: the bargain choice is part of this offer
                priced = copy.copy(obj)
                priced.bargained = True
            self_reduction, self_contributors = continuous.self_cost_reduction_for(priced, self.state)
            reduction += self_reduction
            contributors = contributors + self_contributors
            floor = continuous.cost_floor_for(self.state, player, obj)
            tax = self.commander_tax(player, obj)
            if (
                reduction or any(c.get("colored") or c.get("colored_increase") for c in contributors)
                or tax or graveyard_keyword or floor > cost.resolved_value or modal_extra_cost
            ) and cost.raw:
                action["base_cost"] = cost.raw
                action["effective_cost"] = self.effective_cast_cost(player, obj, mode=mode, warp=warp, bargained=bargained).raw
                if reduction or any(c.get("colored") or c.get("colored_increase") for c in contributors):
                    action["cost_reduction"] = contributors
                if tax:
                    action["commander_tax"] = tax
                if modal_extra_cost is not None:
                    action["modal_extra_cost"] = modal_extra_cost.raw
            if modal_extra_cost is not None and not self.can_cast(player, obj, mode=mode):
                action["locked"] = True
                action["lock_reason"] = "Manakosten nicht bezahlbar"

            # RULE 601.2b: surface the additional cast cost (if any) so the UI
            # can show it alongside the mana cost, and lock the offer when its
            # non-X portion (sacrifice/discard) isn't payable — the same
            # "offer-time face" treatment missing targets get above. A pending
            # "pay X life" isn't locked here since X isn't chosen until cast.
            additional_cost = getattr(obj, "additional_cast_cost", None)
            add_optional = getattr(obj, "additional_cast_cost_optional", False)
            if additional_cost is not None and additional_cost.either_alt is not None and pay_additional:
                # RULE 601.2b "<A> or <B>": this offer is the variant that pays branch B.
                action["pay_additional"] = True
                additional_cost = additional_cost.either_alt
            if additional_cost is not None and not additional_cost.is_free:
                action["additional_cost_label"] = additional_cost.label()
                # PAR-30: an *optional* "you may <…>." additional cost never
                # locks the plain offer — this action is the "don't pay it"
                # branch, and the "pay it" branch is a separate `_cast_action`
                # (`pay_additional=True`, added by `_offer_cast`).
                if add_optional:
                    action["additional_cost_optional"] = True
                    if pay_additional:
                        action["pay_additional"] = True
                        action["additional_cost_label"] = additional_cost.label()
                elif not self._can_pay_additional_cast_cost(
                    player, obj, getattr(obj, "additional_cast_cost", None), x=0, pay_additional=pay_additional
                ):
                    action["locked"] = True
                    action["lock_reason"] = "Zusätzliche Kosten nicht bezahlbar"
                if add_optional and pay_additional and not self.can_cast(
                    player, obj, pay_additional=True
                ):
                    action["locked"] = True
                    action["lock_reason"] = "Zusätzliche Kosten nicht bezahlbar"

                # RULE 601.2b + 602.1: when the additional cost being paid on
                # *this* offer is a "discard N cards" clause, surface the hand
                # pool so the UI can prompt for which cards pay it instead of
                # the engine auto-picking (`_resolve_discard_cost`), mirroring
                # `_activate_action`'s own `sacrifice_cost`/`tap_cost`. Skipped
                # on an optional cost's plain "don't pay it" offer — nothing is
                # discarded there. ``DISCARD_HAND`` ("discard your hand") isn't
                # a choice, so it's excluded.
                paying_additional = (not add_optional) or pay_additional
                self._additional_cost_choice_fields(player, obj, action, additional_cost, paying_additional)
            if self._keyword_additional_costs(obj, 0, False, entwine):
                # MEC-187 / RULE 601.2b: Entwine's, every announced Splice card's and every Replicate payment's non-mana cost
                # is this offer's additional cost too, so its picks are listed here and the offer locks while it is unpayable.
                combined = self._additional_cost_with_escalate(
                    obj, mode, 0, getattr(obj, "additional_cast_cost", None), pay_additional, entwine=entwine)
                action["additional_cost_label"] = combined.label()
                self._additional_cost_choice_fields(player, obj, action, combined, True)
                if not self._can_pay_additional_cast_cost(player, obj, combined, x=0, pay_additional=True):
                    action["locked"] = True
                    action["lock_reason"] = "Zusätzliche Kosten nicht bezahlbar"

        escalate_discards = self._escalate_discard_count(obj, mode)
        if escalate_discards:
            # RULE 702.120a/601.2h: choose distinct own cards for all
            # additional discard costs, excluding the spell itself.
            ordinary = action.get("discard_cost", {}).get("count", 0)
            action["discard_cost"] = {
                "count": ordinary + escalate_discards,
                "options": [{"instance_id": card.instance_id, "name": card.name}
                            for card in self._discard_cost_pool(player, exclude=obj)],
            }
            combined = self._additional_cost_with_escalate(
                obj, mode, 0, getattr(obj, "additional_cast_cost", None), pay_additional)
            if (len(action["discard_cost"]["options"]) < action["discard_cost"]["count"]
                    or not self._can_pay_additional_cast_cost(player, obj, combined, 0, pay_additional=True)):
                action["locked"] = True
                action["lock_reason"] = "Zusätzliche Kosten nicht bezahlbar"

        if help_pay:
            # PAR-23: RULE 702.51 Convoke / 702.66 Delve / 702.126 Improvise —
            # a *reduction* of the printed cost paid with a non-mana
            # resource, so (unlike free/alt/evoke) this offer keeps every
            # normal cost/X/target field above; it just tags itself and
            # shows the best-case reduced cost.
            action["help_pay"] = True
            action["help_pay_kind"] = self._help_pay_keyword(obj)
            reduced = self._cast_help_capacity(
                player, obj, self.effective_cast_cost(player, obj, mode=mode, warp=warp)
            )
            action["effective_cost"] = reduced.raw

        from ..damage_division import requirements as division_requirements
        with self._mode_effects_applied(obj, mode, alt_cost=alt_cost):
            original_x = obj.x_paid
            if assist_x is not None:
                obj.x_paid = assist_x
            try:
                requirements = requirements_with_targets(self.state, player.id, obj)
            finally:
                obj.x_paid = original_x
            divisions = division_requirements(getattr(obj, "spell_effects", []), self.state)
        if divisions:
            action["damage_divisions"] = divisions
        if requirements:
            action["requires_target"] = True
            action["targets"] = requirements
            if not all_requirements_satisfiable(requirements, self.state):
                action["locked"] = True
                action["lock_reason"] = "Kein gültiges Ziel im Spiel"
        if blitz is not None:
            cost = self.effective_cast_cost(player, obj, option.minimum_x(obj.card), blitz=blitz, mode=mode)
            if payment.mana.has_variable:
                action["has_x"] = True
                action["min_x"] = option.minimum_x(obj.card)
                action["max_x"] = self.max_affordable_x(player, obj, blitz=blitz)
            else:
                action.pop("has_x", None)
                action.pop("max_x", None)
            action["effective_cost"] = cost.raw
            # Blitz has its own cost; ordinary mana reductions must not show
            # the printed payment alongside this alternative payment.
            action["base_cost"] = payment.mana.raw
            action.pop("cast_from_graveyard", None)
        # RULE 601.2f / 903.8: advertise the effective mana component of
        # this offered payment, so ordinary clients need not infer discounts
        # or commander tax from printed mana value. X remains a parameter.
        if "effective_cost" not in action and not (free or alt_cost):
            action["effective_cost"] = self.effective_cast_cost(
                player, obj, 0, mode=mode, evoke=evoke, warp=warp,
                surge=surge, entwine=entwine, pay_additional=pay_additional, bargained=bargained,
            ).raw
        if buyback:
            self._decorate_buyback_offer(player, obj, action, mode, pay_additional)
        if action.get("has_kicker") and not hasattr(obj, "_modal_announced_kicked"):
            # RULE 601.2b/c/d: preview the announced kicker before the
            # client chooses targets or divides damage for that branch.
            obj._modal_announced_kicked = 1
            try:
                with self._mode_effects_applied(obj, mode):
                    kicked_targets = requirements_with_targets(self.state, player.id, obj)
                    kicked_divisions = division_requirements(getattr(obj, "spell_effects", []), self.state)
                kicker_nonmana = bool(self._keyword_additional_costs(obj, 1))
                if kicked_targets != requirements or kicked_divisions != divisions or kicker_nonmana:
                    variant = copy.deepcopy(action)
                    variant.pop("locked", None)
                    variant.pop("lock_reason", None)
                    variant["kicked"] = 1
                    variant["targets"] = kicked_targets
                    variant["requires_target"] = bool(kicked_targets)
                    variant["damage_divisions"] = kicked_divisions
                    cost = self.effective_cast_cost(player, obj, 0, kicked=1, mode=mode,
                        evoke=evoke, warp=warp, surge=surge, entwine=entwine,
                        pay_additional=pay_additional)
                    variant["cost_label"] = variant["effective_cost"] = cost.raw
                    if kicker_nonmana:
                        # BUG-105 / RULE 702.33a: "Kicker--Sacrifice a land": the picks that pay it are this variant's fields.
                        self._additional_cost_choice_fields(
                            player, obj, variant,
                            self._additional_cost_with_escalate(
                                obj, mode, 0, getattr(obj, "additional_cast_cost", None), pay_additional, kicked=1),
                            True)
                    if not all_requirements_satisfiable(kicked_targets, self.state) or action.get("max_kicker", 0) < 1:
                        variant["locked"] = True
                        variant["lock_reason"] = "Kicker-Kosten oder Ziele nicht verfügbar"
                    action["kicker_variant"] = variant
            finally:
                delattr(obj, "_modal_announced_kicked")
        if teamwork:
            delattr(obj, "_modal_announced_teamwork")
        return action
    def _modal_cast_actions(
        self, player: Player, obj: GameObject, kicked: int = 0, include_kicker: bool = True,
    ) -> list[dict[str, Any]]:
        """One ``cast_spell`` action per mode of a modal spell (RULE 700.2).

        For the ordinary "choose one" case (``spell_modes_choose == 1``):
        one action per single mode, plus a combined "both" action when
        ``obj.spell_modes_or_both`` (RULE 700.2e) or, priced and lockable,
        when the block carries an Entwine cost (RULE 702.42a) — the same
        "an offer per option" treatment `legal_actions` already gives an
        MDFC's two faces.
        For "choose *N*" (``N>=2`` — Kolaghan's Command/Austere Command
        -shaped): one action per legal *combination* of ``N`` modes
        (``itertools.combinations``), each tagged with a list of indices
        instead of a bare int (see `_effects_for_mode`). For "choose *N* or
        more" (``obj.spell_modes_at_least`` — Farewell-shaped): one action
        per combination of *every* size from ``N`` to all modes — the same
        combination sweep RULE 702.172a Spree/RULE 702.120 Escalate reuse
        (MEC-31, ``choose=1, at_least=True`` either way): each combination's
        own `_cast_action` locks independently when *that specific*
        combination's surcharge (`_modal_extra_cost`) isn't affordable,
        since unlike Farewell's flat "choose N or more" every combination
        here can cost a different amount.
        """
        modes = list(getattr(obj, "spell_modes", None) or [])
        obj._modal_announced_kicked = kicked
        choose, at_least = self._modal_choice_config(obj)
        repeatable = getattr(obj, "spell_modes_repeatable", False)
        override = getattr(obj, "spell_modes_override", None) or {}
        condition = override.get("condition") if isinstance(override, dict) else None
        condition_kind = condition.get("kind") if isinstance(condition, dict) else condition
        budget = getattr(obj, "spell_mode_budget", None)
        if budget is not None:
            # RULE 700.2i/700.2d: one offer per multiset of modes whose pawprints fit the budget (repeats allowed).
            actions = [
                self._cast_action(player, obj, mode=list(combo))
                for size in range(1, budget + 1)
                for combo in itertools.combinations_with_replacement(range(len(modes)), size)
                if self._pawprints_within_budget(obj, list(combo))
            ]
            if include_kicker:
                delattr(obj, "_modal_announced_kicked")
            return actions
        if choose <= 1 and not at_least:
            actions = [self._cast_action(player, obj, mode=i) for i in range(len(modes))]
            if getattr(obj, "spell_modes_or_both", False) and len(modes) == 2:
                actions.append(self._cast_action(player, obj, mode="both"))
            elif self._entwine_cost(obj) is not None:
                # RULE 702.42a: the same combined offer, but sold rather
                # than given — see `_cast_action`'s ``entwine`` branch.
                actions.append(self._cast_action(player, obj, mode="both", entwine=True))
            if include_kicker and condition_kind == "kicked" and self._kicker_cost(obj) is not None:
                kicked_actions = self._modal_cast_actions(player, obj, kicked=1, include_kicker=False)
                for action in kicked_actions:
                    action["kicked"] = 1
                actions.extend(kicked_actions)
            if include_kicker:
                delattr(obj, "_modal_announced_kicked")
            return actions
        if repeatable:
            actions = [
                self._cast_action(player, obj, mode=list(combo))
                for combo in itertools.combinations_with_replacement(range(len(modes)), choose)
            ]
        else:
            sizes = range(choose, len(modes) + 1) if at_least else [choose]
            actions = [
                self._cast_action(player, obj, mode=list(combo))
                for size in sizes
                for combo in itertools.combinations(range(len(modes)), size)
            ]
        if include_kicker and condition_kind == "kicked" and self._kicker_cost(obj) is not None:
            kicked_actions = self._modal_cast_actions(player, obj, kicked=1, include_kicker=False)
            for action in kicked_actions:
                action["kicked"] = 1
            actions.extend(kicked_actions)
        if include_kicker:
            delattr(obj, "_modal_announced_kicked")
        return actions
    def _plain_castable_now_or_via_potential(
        self, player: Player, obj: GameObject, face: str = "front",
    ) -> bool:
        """Whether ``obj`` is castable for its own printed mana cost right
        now — either already payable from the real pool (`can_cast`,
        unchanged), or legal except for mana and payable by tapping plain
        untapped sources (`game/mana_potential.py`, never a sacrifice- or
        hand-exile-cost one): clicking "Zaubern" then silently auto-taps
        first (`_auto_tap_for_cast_if_needed`) instead of failing. A
        read-only preview — never taps anything itself. Works for
        ``face="face_down"`` too (MEC-13, fixed 2026-08-04) — RULE
        702.37a's flat {3} morph/disguise cost, which `effective_cast_cost`
        already resolves correctly via `_face_card` on its own, without
        needing ``obj`` to already be turned face down.

        The *mana-cost-specific* half of `_castable_now_or_via_potential`
        (MEC-15 split it out): `_offer_cast` also calls this directly to
        decide whether the plain-cost `cast_spell` offer belongs alongside
        a free/alt-cost one, since the combined check answers only "offer
        *something*", not "offer *this specific* one".
        """
        x = self._least_announceable_x(player, obj)
        if self.can_cast(player, obj, x, face=face):
            return True
        if not self.can_cast(player, obj, x, face=face, assume_mana_available=True):
            return False
        cost = self.effective_cast_cost(player, obj, x, face=face)
        return mana_potential.is_castable_via_potential(
            self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None))

    def _least_announceable_x(self, player: Player, obj: GameObject) -> int:
        """The X a castability probe announces: 0, except that a spell whose additional cost sacrifices a permanent
        "with mana value X" (RULE 601.2b, Nahiri's Sacrifice) can only be announced as the mana value of a permanent
        there is to sacrifice -- the smallest one, or 0 (unpayable) when there is none."""
        additional = getattr(obj, "additional_cast_cost", None)
        if additional is None or not additional.sacrifice_count_mana_value_x:
            return 0
        return min((int(o.mana_value or 0) for o in self._sacrifice_count_pool(player, additional.sacrifice_count[1], obj)),
                   default=0)
    def _castable_now_or_via_potential(
        self, player: Player, obj: GameObject, face: str = "front",
    ) -> bool:
        """Whether a `cast_spell` action should be offered for ``obj`` right
        now — the plain mana-cost path (`_plain_castable_now_or_via_
        potential`), or, since MEC-15, a free-cast permission (`free_cast_
        condition`, Deadly Rollick-shaped) or an alternative cost
        (`alt_cast_cost`, Force of Will/Daze-shaped) reaching castability
        with zero mana in the pool at all, neither of which the mana-
        potential probe (only ever "payable by tapping untapped lands")
        could ever answer.
        """
        if self._plain_castable_now_or_via_potential(player, obj, face=face):
            return True
        if face == "front" and "assist" in obj.intrinsic_keywords:
            from ..assist import can_offer

            if can_offer(self, player, obj):
                return True
        if face == "front" and any(
            alternate in obj.parametric_keywords and self._plain_castable_now_or_via_potential(player, obj, face=alternate)
            for alternate in ("prototype", "overload", "cleave")
        ):
            return True
        # Aluren-shaped: a standing board-wide permission (`continuous.
        # has_standing_free_cast_permission`) is a second source of
        # "free-cast might be legal here", alongside the per-object
        # `free_cast_condition` — neither alone would catch every case, so
        # both gate this cheap pre-check before the real `can_cast` probe.
        card = self._face_card(obj, face)
        if (
            getattr(obj, "free_cast_condition", None) is not None
            or (card is not None and continuous.has_standing_free_cast_permission(self.state, player, card, obj))
        ) and self.can_cast(player, obj, face=face, free=True):
            return True
        if (
            (
                getattr(obj, "alt_cast_cost", None) is not None
                or {'emerge', 'offering'} & obj.parametric_keywords.keys()
                or (card is not None and continuous.granted_alt_cast_cost_for(self.state, player, card, obj))
            )
            and (not getattr(obj, "miracle", False) or getattr(obj, "miracle_armed", False))
            and self.can_cast(player, obj, face=face, alt_cost=True)
        ):
            return True
        from ..blitz import costs_for

        if face == "front":
            for index, option in enumerate(costs_for(self.state, player, obj)):
                minimum_x = option.minimum_x(obj.card)
                if self.can_cast(player, obj, minimum_x, blitz=index, assume_mana_available=True):
                    cost = self.effective_cast_cost(player, obj, minimum_x, blitz=index)
                    if mana_potential.is_castable_via_potential(
                        self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                        return True
        # RULE 702.74b (MEC-42): Evoke pays real mana (just a different
        # amount), so — unlike free/alt_cost's zero-mana paths above — it
        # needs the same mana-potential probe `_plain_castable_now_or_via_
        # potential` runs for the printed cost, just against the evoke cost.
        if self._warp_cost(obj) is not None:
            if self.can_cast(player, obj, warp=True, assume_mana_available=True):
                cost = self.effective_cast_cost(player, obj, warp=True)
                if mana_potential.is_castable_via_potential(
                    self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                    return True
        has_evoke = self._has_evoke(obj)
        if has_evoke:
            if self.can_cast(player, obj, face=face, evoke=True):
                return True
            if self.can_cast(player, obj, face=face, evoke=True, assume_mana_available=True):
                cost = self.effective_cast_cost(player, obj, face=face, evoke=True)
                if mana_potential.is_castable_via_potential(
                    self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                    return True
        # RULE 702.117: Surge is likewise real mana against a different cost,
        # gated on a spell having been cast earlier this turn (`can_cast`).
        if self._surge_cost(obj) is not None and self._surge_enabled(player):
            if self.can_cast(player, obj, face=face, surge=True):
                return True
            if self.can_cast(player, obj, face=face, surge=True, assume_mana_available=True):
                cost = self.effective_cast_cost(player, obj, face=face, surge=True)
                if mana_potential.is_castable_via_potential(
                    self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                    return True
        # PAR-23: RULE 702.51/702.66/702.126 — a spell castable only because
        # Convoke/Delve/Improvise can cover the shortfall (`help_pay=True`
        # folds the best-case reduction into `effective_cast_cost`, so the
        # ordinary mana / mana-potential checks below see the reduced cost).
        if self._help_pay_keyword(obj) is not None and self._cast_help_pool(player, obj):
            if self.can_cast(player, obj, face=face, help_pay=True):
                return True
            if self.can_cast(player, obj, face=face, help_pay=True, assume_mana_available=True):
                cost = self.effective_cast_cost(player, obj, face=face, help_pay=True)
                if mana_potential.is_castable_via_potential(
                    self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                    return True
        # RULE 601.2b: an optional additional cost's *paid* variant (`pay_additional`) can be castable when the plain
        # one is not — "discard a card or pay {5}" with no {5} to spare (Lightning Axe): only the discard branch is.
        _add_cost = getattr(obj, "additional_cast_cost", None)
        if _add_cost is not None and (
            getattr(obj, "additional_cast_cost_optional", False) or _add_cost.either_alt is not None
        ):
            if self.can_cast(player, obj, face=face, pay_additional=True):
                return True
            if self.can_cast(player, obj, face=face, pay_additional=True, assume_mana_available=True):
                cost = self.effective_cast_cost(player, obj, face=face, pay_additional=True)
                if mana_potential.is_castable_via_potential(
                    self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                    return True
        return False
    def _activatable_now_or_via_potential(
        self, player: Player, source: GameObject, ability: ActivatedAbility,
    ) -> bool:
        """`_castable_now_or_via_potential`'s counterpart for an ordinary
        activated ability (RULE 602) — offered once it's either really
        payable, or legal except for mana and payable via plain untapped
        sources (clicking it then silently auto-taps first, `Activation
        Mixin._auto_tap_for_activation_if_needed`)."""
        minimum_x = ability.cost.minimum_x
        if ability.cost.exile_others_total_mana_value_x:
            values = self._exile_value_cost_sums(player, source, ability.cost)
            if not values:
                return False
            minimum_x = values[0]
        if ability.cost.sacrifice_count_mana_value_x:
            values = [int(o.mana_value or 0) for o in self._sacrifice_count_pool(player, ability.cost.sacrifice_count[1], source)]
            if not values:
                return False
            return any(self.can_activate(player, source, ability, x=value) for value in sorted(set(values)))
        if ability.cost.discard_mana_value_x:
            values = [obj.mana_value for obj in self._discard_cost_pool(player, exclude=source)]
            if not values:
                return False
            minimum_x = min(values)
        if ability.cost.exile_from_graveyard_mana_value_x:
            possible = sorted({card.mana_value for card in player.graveyard
                               if self._matches_sacrifice_type(card, ability.cost.exile_from_graveyard_filter, state=self.state)})
            return any(self.can_activate(player, source, ability, x=value) for value in possible)
        if self.can_activate(player, source, ability, x=minimum_x):
            return True
        if not self.can_activate(player, source, ability, x=minimum_x, assume_mana_available=True):
            return False
        cost = ability.cost
        mana = cost.mana.with_x(minimum_x) if cost.mana.has_variable else cost.mana
        mana = self._reduced_activation_mana(
            source, mana, cost, targets=self._activation_probe_targets(player, source, ability),
            activating_player_id=player.id,
        )
        if cost.spend_only_chosen_color:
            locked = self._chosen_color_locked_cost(source, mana)
            if locked is None:
                return False
            mana = locked
        return mana_potential.is_castable_via_potential(self, player, mana,
            reserved_ids=self._activation_reserved_taps(player, source, ability, minimum_x))

    def _offer_alt_cost_additional_variants(self, actions: list[dict[str, Any]], player: Player, obj: GameObject) -> None:
        """RULE 118.9d / 601.2b (BUG-110): beside an alternative-cost cast, the paid siblings for the spell's optional additional
        costs -- Bargain, and a non-evidence "you may <cost>" (evidence has its own sibling in `_offer_cast`)."""
        if "bargain" in getattr(obj, "intrinsic_keywords", set()) and self.can_cast(player, obj, alt_cost=True, bargained=True):
            actions.append(self._cast_action(player, obj, alt_cost=True, bargained=True))
        optional = getattr(obj, "additional_cast_cost", None)
        if (optional is not None and getattr(obj, "additional_cast_cost_optional", False)
                and not optional.collect_evidence and self.can_cast(player, obj, alt_cost=True, pay_additional=True)):
            actions.append(self._cast_action(player, obj, alt_cost=True, pay_additional=True))

    @splice.offer_spliced_casts
    def _offer_cast(self, actions: list[dict[str, Any]], player: Player, obj: GameObject) -> None:
        """Append the right cast offer(s) for ``obj``: one `_cast_action`
        entry, or one per mode via `_modal_cast_actions` if it's modal (RULE
        700.2). The common tail of every per-zone cast-offer loop in
        `legal_actions` below (hand/command/exile/graveyard/library-top),
        which otherwise repeated this identically five times.

        MEC-15: a free-cast permission or an alternative cost is a *second*,
        independent payment method — offered as its own `cast_spell` entry
        (``free``/``alt_cost`` flagged) alongside the plain mana-cost one,
        never in place of it, and each only when that specific method is
        actually payable right now (`_castable_now_or_via_potential`, this
        method's own caller, only proves *some* method is — see its
        docstring). A modal spell keeps its existing per-mode offers only;
        no printed card needs a modal free/alt-cost combination yet.
        """
        if getattr(obj, "spell_modes", None):
            modal_actions = self._modal_cast_actions(player, obj)
            actions.extend(modal_actions)
            # Teamwork is an independent optional additional cost, so every
            # otherwise legal modal choice gets its paid sibling.
            override = getattr(obj, "spell_modes_override", None) or {}
            condition = override.get("condition") if isinstance(override, dict) else None
            teamwork_override = isinstance(condition, dict) and condition.get("kind") == "teamwork_paid"
            for action in modal_actions:
                mode = action.get("mode")
                if not teamwork_override and self.can_cast(player, obj, mode=mode, teamwork=True):
                    actions.append(self._cast_action(player, obj, mode=mode, teamwork=True))
            if (
                isinstance(condition, dict) and condition.get("kind") == "teamwork_paid"
                and self.can_cast(player, obj, teamwork=True)
            ):
                actions.append(self._cast_action(
                    player, obj, mode=list(range(len(obj.spell_modes))), teamwork=True,
                ))
            return
        # RULE 702.35b (PAR-26): a Madness card sitting in exile after a
        # discard may be cast *only* for its madness cost (`alt_cast_cost`),
        # never its printed one — so skip the plain offer for it even though
        # the `temp_play_permissions` window that keeps it in a castable
        # zone would otherwise allow it.
        madness_exiled = getattr(obj, "madness_exiled", False) and obj.zone == Zone.EXILE
        if not madness_exiled:
            for face in ("prototype", "overload", "cleave"):
                if face in obj.parametric_keywords and self._plain_castable_now_or_via_potential(player, obj, face=face):
                    actions.append(self._cast_action(player, obj, face=face))
        if not madness_exiled and self._plain_castable_now_or_via_potential(player, obj):
            actions.append(self._cast_action(player, obj))
        if not madness_exiled and "assist" in obj.intrinsic_keywords:
            from ..assist import affordable_x, generic

            assist_x = affordable_x(self, player, obj)
            if assist_x is not None:
                action = self._cast_action(player, obj, assist_x=assist_x)
                action["face"] = "assist"
                if action.get("has_x"):
                    if not generic(self.effective_cast_cost(player, obj, x=0)):
                        action["min_x"] = max(action.get("min_x", 0), 1)
                actions.append(action)
        if self.can_cast(player, obj, teamwork=True):
            actions.append(self._cast_action(player, obj, teamwork=True))
        # RULE 702.166: offer the paid Bargain variant alongside the ordinary
        # cast when the card actually has Bargain and a legal permanent can
        # pay its sacrifice cost.  Previously the engine accepted
        # ``bargained=True`` but never advertised it, leaving the UI with no
        # way to select the cost.
        if (
            "bargain" in getattr(obj, "intrinsic_keywords", set())
            and self.can_cast(player, obj, bargained=True)
        ):
            actions.append(self._cast_action(player, obj, bargained=True))
        # RULE 702.27a (BUG-105): Buyback is an optional additional cost, so the paid cast is its own offer beside the plain
        # one (the Bargain idiom) and only while its cost -- mana and whatever else it prints -- can be paid right now.
        if self._buyback_cost(obj) is not None and self.can_cast(player, obj, buyback=True):
            actions.append(self._cast_action(player, obj, buyback=True))
        # RULE 702.174a: Gift's additional cost is only a choice, so it costs no mana — one
        # "cast, promising a gift" offer per opponent, beside the plain one.
        if "gift" in (obj.parametric_keywords or {}) and self.can_cast(player, obj):
            for opponent in self.gift_opponents(player):
                actions.append(self._cast_action(player, obj, gift_opponent_id=opponent.id))
        # See `_castable_now_or_via_potential`'s matching comment: a
        # standing permission (Aluren) offers the free-cast action just as
        # readily as a per-object `free_cast_condition` does.
        card = self._face_card(obj)
        if (
            getattr(obj, "free_cast_condition", None) is not None
            or (card is not None and continuous.has_standing_free_cast_permission(self.state, player, card, obj))
        ) and self.can_cast(player, obj, free=True):
            actions.append(self._cast_action(player, obj, free=True))
        # RULE 702.94b (PAR-26): a Miracle card's `alt_cast_cost` (its
        # miracle cost) is only offered while its draw window is open
        # (`obj.miracle_armed`) — otherwise a Miracle card just sits in hand
        # castable normally.
        if (
            (
                getattr(obj, "alt_cast_cost", None) is not None
                or {'emerge', 'offering'} & obj.parametric_keywords.keys()
                or continuous.granted_alt_cast_cost_for(self.state, player, obj.card, obj)
            )
            and (not getattr(obj, "miracle", False) or getattr(obj, "miracle_armed", False))
            and self.can_cast(player, obj, alt_cost=True)
        ):
            actions.append(self._cast_action(player, obj, alt_cost=True))
            _optional = getattr(obj, "additional_cast_cost", None)
            if (
                _optional is not None and _optional.collect_evidence > 0
                and getattr(obj, "additional_cast_cost_optional", False)
                and self.can_cast(player, obj, alt_cost=True, pay_additional=True)
            ):
                # RULE 118.9d: the spell's own "you may collect evidence N" on top of an alternative cost (Analyze the Pollen
                # under Conspiracy Unraveler). Two evidence costs need the graveyard's mana value for both.
                sources = self._cast_exile_cost_sources(player, obj, _optional, True, True, alt_cost=True)
                if self.rules.collect_evidence_possible(
                        player, sum(n for kind, n, _ in sources if kind in EVIDENCE_EXILE_SOURCES), exclude=obj):
                    both = self._cast_action(player, obj, alt_cost=True)
                    offers = [self._cast_exile_cost_offer(player, obj, source) for source in sources]
                    both.update(pay_additional=True, additional_cost_label=_optional.label(), graveyard_exile_cost=offers[0])
                    if len(offers) > 1:
                        both["graveyard_exile_costs"] = offers
                    actions.append(both)
            self._offer_alt_cost_additional_variants(actions, player, obj)
        from ..blitz import costs_for

        for index, option in enumerate(costs_for(self.state, player, obj)):
            minimum_x = option.minimum_x(obj.card)
            if self.can_cast(player, obj, minimum_x, blitz=index, assume_mana_available=True):
                cost = self.effective_cast_cost(player, obj, minimum_x, blitz=index)
                if mana_potential.is_castable_via_potential(
                    self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                    actions.append(self._cast_action(player, obj, blitz=index))
        # RULE 702.74b (MEC-42): a printed or granted Evoke cost is a third,
        # independent payment method — same "offered alongside, never in
        # place of" treatment as free/alt_cost above.
        if self._warp_cost(obj) is not None and self.can_cast(player, obj, warp=True, assume_mana_available=True):
            cost = self.effective_cast_cost(player, obj, warp=True)
            if mana_potential.is_castable_via_potential(
                self, player, cost, require_source_kind=getattr(obj, "mana_source_kind_restriction", None)):
                actions.append(self._cast_action(player, obj, warp=True))
        has_evoke = self._has_evoke(obj)
        if has_evoke and self.can_cast(player, obj, evoke=True):
            actions.append(self._cast_action(player, obj, evoke=True))
        # RULE 702.117a: a Surge cost is a further independent payment
        # method, offered alongside the plain cast only while a spell has
        # already been cast this turn (`can_cast` re-checks).
        if self._surge_cost(obj) is not None and self.can_cast(player, obj, surge=True):
            actions.append(self._cast_action(player, obj, surge=True))
        # RULE 702.103 (PAR-26): a creature card with Bestow may instead be
        # cast for its bestow cost as an Aura — a further independent
        # payment method, offered alongside the plain creature cast, never
        # in place of it. `can_cast(face="bestow")` folds in the substituted
        # cost and (via `_cast_action`'s own locked/target tail) RULE
        # 601.2c's "needs a creature to enchant".
        if self._bestow_cost(obj) is not None and self.can_cast(player, obj, face="bestow"):
            actions.append(self._cast_action(player, obj, bestow=True))
        # PAR-23: RULE 702.51/702.66/702.126 — a "cast using Convoke/Delve/
        # Improvise" offer whenever the spell has one of them and that mode
        # is castable, the same "offered alongside, never in place of" shape
        # as evoke. Only added when it actually changes the outcome (there's
        # at least one help resource to spend).
        if (
            self._help_pay_keyword(obj) is not None
            and self._cast_help_pool(player, obj)
            and self.can_cast(player, obj, help_pay=True)
        ):
            actions.append(self._cast_action(player, obj, help_pay=True))
        # PAR-30 / RULE 601.2b: an *optional* "as an additional cost to cast
        # this spell, you may <waterbend {N}/…>." — a second, independent
        # cast variant (``pay_additional``) alongside the plain one, offered
        # only when actually payable, the same "alongside, never in place of"
        # shape as evoke/help_pay above. Its being paid is recorded on
        # `GameObject.additional_cost_paid` for a later
        # "if this spell's additional cost was paid, <effect>." conditional.
        _add_cost = getattr(obj, "additional_cast_cost", None)
        if (
            _add_cost is not None
            and (getattr(obj, "additional_cast_cost_optional", False) or _add_cost.either_alt is not None)
            and self.can_cast(player, obj, pay_additional=True)
        ):
            actions.append(self._cast_action(player, obj, pay_additional=True))

    def _block_declaration_offers(self, player: Player) -> list[dict[str, Any]]:
        """RULE 509.1a: the declare-blockers offers for defending ``player`` -- one entry per creature they could block with,
        carrying the attackers it may legally be assigned to (`can_block` covers evasion, protection and the RULE 508/509
        restriction family). Each names ``player_id`` (the defender), which differs from the asking seat when someone else
        makes the declaration (MEC-182). A creature already blocking is left out -- `declare_blockers` is additive, but
        re-offering it would let the UI double-assign it."""
        actions: list[dict[str, Any]] = []
        # RULE 509.1a, the mirror of the attack offers above: one entry
        # per creature this *defending* player could block with, carrying
        # the attackers it may legally be assigned to (`can_block` covers
        # evasion, protection and the RULE 508/509 restriction family).
        # A creature already blocking is left out — `declare_blockers` is
        # additive, but re-offering it would let the UI double-assign it.
        attackers = [o for o in self.state.battlefield if o.attacking]
        if self.state.pile_blocks_this_turn:
            # PAR-330 (Camouflage): block piles replace the declaration. Offered whenever this player is defending.
            pile_count = sum(1 for a in attackers if self._attacker_attacks_player(a, player))
            if pile_count:
                actions.append({
                    "type": "declare_block_piles", "player_id": player.id, "pile_count": pile_count,
                    "creatures": [{"instance_id": o.instance_id, "name": o.name,
                                   "max_piles": combat.max_blocks_for(o)}
                                  for o in self.state.permanents_controlled_by(player.id) if o.is_creature],
                })
                # A client that cannot build piles (the board UI) is offered the empty declaration only: one blocker
                # row with no attackers, whose "no block" answer is accepted as zero creatures in the piles.
                first = next((o for o in self.state.permanents_controlled_by(player.id) if o.is_creature), None)
                if first is not None:
                    actions.append({"type": "declare_blockers", "block_tax_amount": 0, "instance_id": first.instance_id,
                                    "name": first.name, "player_id": player.id, "legal_attackers": []})
            attackers = []
        block_caps = [entry for source in self.state.battlefield
                      for entry in combat.combat_restrictions(source, "max_blockers_total")]
        blocking_now = sum(1 for o in self.state.battlefield if combat.blocking_attacker_ids(o)) if block_caps else 0
        for obj in self.state.permanents_controlled_by(player.id):
            if combat.blocking_attacker_ids(obj):
                continue
            # RULE 509.1b: a full "no more than N creatures can block" cap leaves no further blocker to offer.
            if any(blocking_now >= int(entry.get("count", 1)) for entry in block_caps):
                continue
            blockable = [a for a in attackers if self.can_block(player, obj, a)]
            if not blockable:
                continue
            actions.append(
                {
                    "type": "declare_blockers",
                    "block_tax_amount": continuous.block_tax_per_creature(self.state)
                    + max((combat.block_cost_for(self.state, obj, a) for a in blockable), default=0),
                    "instance_id": obj.instance_id,
                    "name": obj.name,
                    "player_id": player.id,
                    # RULE 509.1b: how many more creatures a "no more than N can block" cap lets block.
                    **({"block_headroom": max(0, min(int(e.get("count", 1)) for e in block_caps) - blocking_now)}
                       if block_caps else {}),
                    # The UI collects a whole block (every blocker for
                    # every attacker) and submits it as one action, so
                    # RULE 702.111b menace and its "…except by N or more
                    # creatures" siblings — validated across the complete
                    # assignment in `declare_blockers` — can be satisfied.
                    "legal_attackers": [
                        {"instance_id": a.instance_id, "name": a.name,
                         "life_cost": combat.block_life_cost_for(self.state, obj, a)} for a in blockable
                    ],
                }
            )
        return actions

    def mana_actions(self, player: Player) -> list[dict[str, Any]]:
        """Mana abilities available to a player, including during a RULE 608.2g payment."""
        actions: list[dict[str, Any]] = []
        for source in self.state.permanents_controlled_by(player.id):
            # One offer per mana ability the source has (almost always just
            # one) — `_can_pay_activation_cost` covers tap/summoning-sickness
            # *and* any extra cost component (Selvala's {G}, Gnarlroot
            # Trapper's life payment, Birchlore Rangers' "tap two other
            # Elves" — RULE 602.1), so a source that can't tap itself can
            # still offer an ability that doesn't need to.
            for ability_index, ability in enumerate(mana_abilities_for(source, state=self.state)):
                if not ability.options:
                    continue
                # RULE 602.5d, printed on the ability itself (Vivi Ornitier's
                # "Activate only during your turn and only once each turn.")
                # — `tap_for_mana` re-checks both at payment time too, this
                # just keeps an already-illegal option off the offer list.
                if ability.cost.only_during_your_turn and not self._only_during_your_turn_ok(player):
                    continue
                if ability.cost.only_before_attackers and not self._before_attackers_declared_ok(player):
                    continue
                if ability.cost.only_as_instant and self.state.pending_choice is not None:
                    continue
                if ability.cost.once_per_turn and ability_index in source.mana_abilities_activated_this_turn:
                    continue
                # Existence-only check here (no chosen tap_others yet — the
                # player picks those in the UI *after* choosing to activate,
                # same as a target); `tap_for_mana` re-validates the actual
                # choice at payment time.
                if not self._can_pay_activation_cost(
                    player, source, ability.cost, x=0, is_mana_ability=True
                ):
                    continue
                action = {
                    "type": "tap_for_mana",
                    "instance_id": source.instance_id,
                    "name": source.name,
                    "ability_index": ability_index,
                    "cost_label": ability.cost.label(),
                    # Each option is a distinct choice (dual-land "W or U");
                    # the UI puts multiple choices in a dropdown.
                    "options": [
                        {"index": i, "mana": opt, "label": option_label(opt),
                         **({'cost_land': [ability.cost_land_options[i]['instance_id'],
                                          ability.cost_land_options[i]['zone_incarnation']],
                             'cost_land_name': ability.cost_land_options[i]['name']}
                            if ability.cost_land_options else {})}
                        for i, opt in enumerate(ability.options)
                    ],
                }
                if ability.cost.discard == DISCARD_HAND:
                    action["discards_hand"] = True  # bots never take this on their own (Lion's Eye Diamond)
                if ability.x_scaled:
                    # ENG-51: "Add X mana …" (Springjack Pasture) — the board
                    # asks for X like an {X} activated ability.
                    action["has_x"] = True
                    action["max_x"] = self._max_x_for_activation_cost(player, source, ability.cost)
                if ability.any_combination:
                    # RULE 605.1a "any combination of colours" (Flamebraider/
                    # Gwenna/Smokebraider/Selvala) — the player may split
                    # this total across colours (`color_split`) instead of
                    # picking one of the single-colour ``options`` above;
                    # `gameBoardView.js`'s `colorSplitHtml` offers both: the
                    # single-colour dropdown as a still-legal fallback, plus
                    # this split builder.
                    action["any_combination"] = True
                    action["combination_total"] = sum(ability.options[0].values())
                if ability.cost.tap_others:
                    action["tap_cost"] = self._tap_cost_choice(player, source, ability.cost)
                if ability.cost.untap_others and not ability.cost_land_options:
                    action["tap_cost"] = self._untap_cost_choice(player, source, ability.cost)
                if self._offers_sacrifice_choice(ability.cost):
                    # RULE 602.1: same cost choice as `_activate_action`'s,
                    # for a mana ability whose cost is a sacrifice (Ashnod's
                    # Altar-shaped).
                    action["sacrifice_cost"] = self._sacrifice_cost_choice(player, ability.cost, source)
                if ability.cost.collect_evidence > 0:
                    # BUG-108 / RULE 605.3, 602.2b: a mana ability skips the stack, not the player's choice of what pays
                    # (Cryptex) -- the same offer an activated ability makes, answered with `graveyard_exile_choices`.
                    pool = self.rules._evidence_pool(player, exclude=source)
                    action["graveyard_exile_cost"] = {
                        "count": 0, "count_max": len(pool), "minimum_mana_value": ability.cost.collect_evidence,
                        "options": [{"instance_id": card.instance_id, "name": card.name, "mana_value": card.mana_value,
                                     "owner_id": card.owner_id} for card in pool],
                    }
                elif ability.cost.forage:
                    # BUG-108 / RULE 701.61a, 605.3: a Food or three graveyard cards, the player's pick (Thornvault Forager).
                    action["graveyard_exile_cost"] = self._cast_exile_cost_offer(
                        player, source, (FORAGE_EXILE_SOURCE, FORAGE_GRAVEYARD_CARDS, None))
                actions.append(action)

        for source in list(player.hand):
            # RULE 605.1a "Exile this card from your hand: Add …" (Elvish/
            # Simian Spirit Guide) — the hand-zone counterpart of the
            # battlefield loop above; every real card's cost is just the
            # exile itself, so (unlike `tap_for_mana`'s offer) there's no
            # extra payability check here.
            for ability_index, ability in enumerate(hand_mana_abilities_for(source, state=self.state)):
                if not ability.options:
                    continue
                action = {
                    "type": "activate_hand_mana",
                    "instance_id": source.instance_id,
                    "name": source.name,
                    "ability_index": ability_index,
                    "cost_label": ability.cost.label(),
                    "options": [
                        {"index": i, "mana": opt, "label": option_label(opt)}
                        for i, opt in enumerate(ability.options)
                    ],
                }
                if ability.any_combination:
                    action["any_combination"] = True
                    action["combination_total"] = sum(ability.options[0].values())
                actions.append(action)

        return actions

    def legal_actions(self, player: Player) -> list[dict[str, Any]]:
        """Every action ``player`` may legally take in the current state.

        The single source of truth the UI/bot should consult instead of
        letting any card be "played" with no rule checks (docs/02 R4.3).
        """
        actions: list[dict[str, Any]] = [{"type": "pass_priority"}]
        if self.state.game_over or player.has_lost:
            return actions

        for obj in list(player.sideboard):
            if self.can_play_land(player, obj):
                actions.append(self._land_action(obj))
            if obj.card.back_face() is not None and self.can_play_land(player, obj, face="back"):
                actions.append(self._land_action(obj, face="back"))
            if self._castable_now_or_via_potential(player, obj):
                self._offer_cast(actions, player, obj)
            if obj.card.back_face() is not None and self._castable_now_or_via_potential(player, obj, face="back"):
                actions.append(self._cast_action(player, obj, face="back"))

        for obj in list(player.hand):
            if self.can_play_land(player, obj):
                actions.append(self._land_action(obj))
            if self._castable_now_or_via_potential(player, obj):
                self._offer_cast(actions, player, obj)
            if self.can_foretell(player, obj):
                actions.append({
                    "type": "foretell", "instance_id": obj.instance_id,
                    "name": obj.name, "cost_label": self._foretell_action_cost(player, obj).raw,
                })
            elif self.can_foretell(player, obj, assume_mana_available=True):
                actions.append({
                    "type": "foretell", "instance_id": obj.instance_id,
                    "name": obj.name, "cost_label": self._foretell_action_cost(player, obj).raw, "auto_tap": True,
                })
            if self.can_plot(player, obj, assume_mana_available=True):
                cost = self._plot_action_cost(player, obj)
                paid_from_pool = self.can_plot(player, obj)
                if paid_from_pool or mana_potential.find_tap_plan(
                    self, player, cost, reserved_ids=(obj.instance_id,),
                ) is not None:
                    actions.append({
                        "type": "plot", "instance_id": obj.instance_id, "name": obj.name,
                        "cost_label": cost.raw, "auto_tap": not paid_from_pool,
                    })
            if self.can_suspend(player, obj, assume_mana_available=True):
                params = self._suspend_params(obj) or {}
                action = {
                    "type": "suspend", "instance_id": obj.instance_id,
                    "name": obj.name, "cost_label": str(params.get("cost", "")),
                }
                if params.get("n") == "X":
                    max_x = self.max_affordable_suspend_x(player, obj)
                    if max_x >= int(params.get("min_x", 0)):
                        action.update(has_x=True, min_x=int(params.get("min_x", 0)), max_x=max_x,
                                      time_counters="X", auto_tap=True)
                        actions.append(action)
                else:
                    action["time_counters"] = int(params.get("n", 0))
                    if not self.can_suspend(player, obj):
                        action["auto_tap"] = True
                    actions.append(action)
            # A second castable face offers its own action(s) too — a modal
            # DFC's back (RULE 712.8b), a split card's other half (RULE
            # 709.3), or an Adventure's instant/sorcery half (RULE 716.2b) —
            # a second, independently-gated action for the same hand card.
            if obj.card.back_face() is not None:
                if self.can_play_land(player, obj, face="back"):
                    actions.append(self._land_action(obj, face="back"))
                if self._castable_now_or_via_potential(player, obj, face="back"):
                    actions.append(self._cast_action(player, obj, face="back"))
            # A split card with Fuse offers casting both halves as one spell
            # too (RULE 709.4), for their combined cost.
            if obj.card.fuse_face() is not None and self._castable_now_or_via_potential(player, obj, face="fuse"):
                actions.append(self._cast_action(player, obj, face="fuse"))
            # RULE 702.162a: More Than Meets the Eye — a separate offer to cast the same hand card converted,
            # paying that alternative cost (RULE 118.9) instead of the mana cost.
            if more_than_meets_the_eye.cost_of(obj) is not None and self._castable_now_or_via_potential(
                player, obj, face=more_than_meets_the_eye.CONVERTED_FACE
            ):
                actions.append(self._cast_action(player, obj, face=more_than_meets_the_eye.CONVERTED_FACE))
            # RULE 702.37a/702.168a: a card with morph/disguise may instead be
            # cast **face down** for {3} — a separate offer for the same hand
            # card, like the second-face ones above, and the only way a
            # face-down spell ever reaches the stack. MEC-13: potential-
            # aware like every other offer above (an untapped-lands-only {3}
            # is exactly the common case) — `cast_spell`'s own `face_down`
            # branch now auto-taps for it too, so the click this offers
            # actually succeeds.
            if face_down.cast_face_down_kind(obj) and self._castable_now_or_via_potential(
                player, obj, face="face_down"
            ):
                actions.append(
                    {
                        "type": "cast_spell",
                        "instance_id": obj.instance_id,
                        "name": obj.name,
                        "face": "face_down",
                        "cost_label": face_down.FACE_DOWN_CAST_COST,
                        "face_down_kind": face_down.cast_face_down_kind(obj),
                    }
                )

        for obj in list(player.command):
            if self._castable_now_or_via_potential(player, obj):
                self._offer_cast(actions, player, obj)
            # A modal-DFC commander (RULE 712.8b) gets its *castable* back
            # face offered from the command zone too — previously only the
            # hand-cast loop above did this, so such a commander could only
            # ever be cast as its front face. `can_cast`/`_cast_action`
            # already thread `face="back"` through generically (they're the
            # same calls the hand loop makes); `commander_tax` itself
            # doesn't care which face is being cast, only that `obj` is in
            # `player.command`. Unlike the hand loop, there's no
            # `can_play_land(face="back")` branch here: RULE 903.6 only
            # lets a commander be *cast* from the command zone — playing a
            # land isn't casting a spell, so a land back face is reachable
            # this way only once the card is actually in hand.
            if obj.card.back_face() is not None and self._castable_now_or_via_potential(player, obj, face="back"):
                actions.append(self._cast_action(player, obj, face="back"))
            # RULE 702.162a: a More Than Meets the Eye commander may be cast converted from the command zone too.
            if more_than_meets_the_eye.cost_of(obj) is not None and self._castable_now_or_via_potential(
                player, obj, face=more_than_meets_the_eye.CONVERTED_FACE
            ):
                actions.append(self._cast_action(player, obj, face=more_than_meets_the_eye.CONVERTED_FACE))

        for obj in list(player.exile):
            # RULE 716.3d / 723.3c: an Adventure creature exiled by its own
            # spell half, or a prepared copy, may be cast from exile — or
            # RULE 601.3b analogue's temporary "you may play/cast this"
            # permission (Light Up the Stage/Ragavan/Mnemonic Betrayal/
            # Ephemerate's Rebound-shaped, `_has_temp_play_permission`), or
            # its standing, never-turn-swept sibling (Lukka, Coppercoat
            # Outcast/Soul Partition-shaped, `_has_conditional_exile_
            # permission` — MEC-12 found this one missing here too, the
            # same "never actually offered" gap the comment below already
            # documents for the temp permission).
            # Previously missing here entirely — `can_cast`/`cast_spell`
            # already supported this zone/permission combination, but
            # nothing ever surfaced it as an actual offered action, so no
            # caller (UI or otherwise) could ever actually cast one of
            # these; found end-to-end testing Ephemerate's Rebound.
            castable = (
                self._has_warp_permission(player, obj)
                or self._has_plot_permission(player, obj)
                or self._castable_from_exile(obj)
                or self._has_temp_play_permission(obj, player)
                or self._has_conditional_exile_permission(obj, player)
                or self._can_cast_foretold(player, obj)
            )
            if castable and self._castable_now_or_via_potential(player, obj):
                self._offer_cast(actions, player, obj)
            if (
                self._has_temp_play_permission(obj, player)
                or self._has_conditional_exile_permission(obj, player)
            ) and self.can_play_land(player, obj):
                actions.append(self._land_action(obj))

        # Knowledge Pool (MEC-43 round 4G): the first card whose free-cast
        # permission can point at a card sitting in *another* player's
        # exile zone — its shared imprint pool is seeded from every
        # player's library, and the permission a chooser arms is keyed to
        # whoever answered the choice (`_has_temp_play_permission`'s own
        # ``holder_id``), not to whose zone the card physically sits in.
        # Every prior temp-play-permission grant (Ragavan/Ephemerate/Light
        # Up the Stage) always exiled into the *same* player who'd go on to
        # cast it, so the loop above never needed to look past its own
        # zone — this scans every other player's exile for a permission
        # actually granted to ``player``. `_castable_from_exile` is
        # deliberately excluded here: Adventure/prepared-copy castability
        # is intrinsically owner-scoped, never reaches across players.
        for other in self.state.players:
            if other is player:
                continue
            for obj in list(other.exile):
                castable = (
                    self._has_temp_play_permission(obj, player)
                    or self._has_conditional_exile_permission(obj, player)
                )
                if castable and self._castable_now_or_via_potential(player, obj):
                    self._offer_cast(actions, player, obj)
                if castable and self.can_play_land(player, obj):
                    actions.append(self._land_action(obj))

        # RULE 601.3 / 400.7: a temporary grant follows the exact card's
        # current visit, independently of its owner or its library position.
        for owner in self.state.players:
            for obj in list(owner.graveyard) + list(owner.library):
                if not self._has_temp_play_permission(obj, player):
                    continue
                if self._castable_now_or_via_potential(player, obj):
                    self._offer_cast(actions, player, obj)
                if self.can_play_land(player, obj):
                    actions.append(self._land_action(obj))
                if obj.card.back_face() is not None:
                    if self._castable_now_or_via_potential(player, obj, face="back"):
                        actions.append(self._cast_action(player, obj, face="back"))
                    if self.can_play_land(player, obj, face="back"):
                        actions.append(self._land_action(obj, face="back"))

        from ..blitz import graveyard_permission as blitz_graveyard_permission

        for obj in list(player.graveyard):
            if self._has_temp_play_permission(obj, player):
                continue
            # RULE 702.34 / 702.138: Flashback/Escape let a card be cast
            # from the graveyard for an alternative cost — or some other
            # permanent may grant a standing permission instead (Lurrus of
            # the Dream-Den-shaped, `_graveyard_cast_permission`).
            castable = (
                self._castable_from_graveyard(obj)
                or blitz_graveyard_permission(obj)
                or self._graveyard_cast_permission(player, obj)
                or temporary_graveyard_pool_grant(player, self.state, obj) is not None
            )
            if castable and self._castable_now_or_via_potential(player, obj):
                self._offer_cast(actions, player, obj)
            if self._disturb_cost(obj) is not None and self._castable_now_or_via_potential(player, obj, face="disturb"):
                actions.append(self._cast_action(player, obj, face="disturb"))
            back = obj.card.back_face() if obj.card.is_split else None
            if back is not None and back.has_aftermath and self._castable_now_or_via_potential(player, obj, face="back"):
                actions.append(self._cast_action(player, obj, face="back"))
            if (
                obj.instance_id in self.state.temp_play_adventure_only
                and obj.card.is_adventure
                and self._castable_now_or_via_potential(player, obj, face="back")
            ):
                # Hildibrand Manderville: "cast it from your graveyard as an Adventure".
                actions.append(self._cast_action(player, obj, face="back"))
            # Yawgmoth's Will's own first clause also covers lands, unlike
            # every other graveyard-cast permission source — `can_play_land`
            # already gates on `card.is_land`, so this is cheap to try for
            # every graveyard card.
            if self.can_play_land(player, obj):
                actions.append(self._land_action(obj))

        # A targeted grant or dynamic pool can cover another player's
        # public graveyard. Only the permission holder gets an offer;
        # the normal can_cast/cost/target checks remain the authority.
        for other in self.state.players:
            if other is player:
                continue
            for obj in list(other.graveyard):
                if self._has_temp_play_permission(obj, player):
                    continue
                if ((has_targeted_graveyard_permission(player, self.state, obj)
                     or temporary_graveyard_pool_grant(player, self.state, obj) is not None)
                        and self._castable_now_or_via_potential(player, obj)):
                    self._offer_cast(actions, player, obj)

        if player.library and not self._has_temp_play_permission(player.library[-1], player):
            # Oracle of Mul Daya/Glarb, Calamity's Augur-shaped: a permanent
            # may grant playing lands and/or casting spells straight off the
            # top of the library — see `game/top_library.py`. Only the top
            # card itself is ever offered.
            top = player.library[-1]
            if self.can_play_land(player, top):
                actions.append(self._land_action(top))
            if self._castable_now_or_via_potential(player, top):
                self._offer_cast(actions, player, top)

        if (
            player is self.state.active_player
            and self.state.current_step == "declare_attackers"
        ):
            # The defenders are the same for every attacker this combat, so
            # compute them once and attach to each attack offer. The UI reads
            # the count to decide a one-step declaration (0/1 defender) vs. a
            # two-step "pick a defender" choice (RULE 508.1a).
            defenders = self.legal_defenders_for(player)
            defending_ids = [
                owner.id if (owner := self._defending_player(spec)) else None for spec in defenders
            ]
            for obj in self.state.permanents_controlled_by(player.id):
                # RULE 508.1a: attackers are declared once per combat. A
                # creature already attacking (most visibly a vigilant one,
                # which stays untapped and would otherwise keep satisfying
                # `_can_attack` forever) must drop out of the offer the same
                # way `declare_blockers` already excludes an already-
                # blocking creature just below — omitting this let a bot
                # that greedily takes every "attack" offer (`GreedyBot`)
                # re-declare an already-attacking vigilant creature on every
                # single `legal_actions` poll, re-firing its `ATTACKS`
                # trigger each time (bug report, 2026-09-04: Frodo,
                # Adventurous Hobbit — Vigilance — fired 953 times).
                if obj.attacking:
                    continue
                if self._can_attack(player, obj):
                    allowed = list(range(len(defenders)))
                    if any(entry.get("condition") or entry.get("defender_kind")
                           for entry in combat.combat_restrictions(obj, "attacks_as_though_no_defender")):
                        allowed = [index for index, defender in enumerate(defenders)
                                   if self._can_attack(player, obj, self._defending_player(defender),
                                                       defender_kind=defender.get("kind", "player"))]
                    # MEC-181 (RULE 508.1c): drop the defenders this creature's own bar or a full count cap rules out.
                    allowed = [i for i in allowed if not self._attack_declaration_barred(obj, defenders[i])]
                    if defenders and not allowed:
                        continue
                    if not defenders and self._attack_declaration_barred(obj, None):
                        continue
                    forced = getattr(obj, "must_attack_player_id", None)
                    if forced is not None:
                        allowed = [i for i in allowed if defenders[i].get("kind") == "player"
                                   and defenders[i].get("id") == forced]
                    if forced is not None and not allowed:
                        continue
                    actions.append(
                        {
                            "type": "attack",
                            "instance_id": obj.instance_id,
                            "name": obj.name,
                            "legal_defenders": [defenders[index] for index in allowed],
                            # RULE 508.1g is a may-pay cost. The matching
                            # positional list lets the client ask before it
                            # submits its one-attacker declaration instead
                            # of silently spending floating mana.
                            "attack_tax_amounts": [
                                continuous.attack_tax_per_creature_for(
                                    self.state, defending_ids[index], defenders[index]["kind"], attacker=obj
                                ) + combat.attack_cost_for(self.state, obj)
                                for index in allowed
                            ],
                            "attack_life_amounts": [
                                continuous.attack_tax_per_creature_for(
                                    self.state, defending_ids[index], defenders[index]["kind"], attacker=obj,
                                    payment="life",
                                )
                                for index in allowed
                            ],
                            # RULE 702.19a: whether the client may offer an
                            # "exert as it attacks" checkbox alongside this
                            # declaration (`GameEngine.declare_attackers`'s
                            # own ``exert`` flag).
                            "can_exert": combat.has(obj, "exert"),
                            # MEC-181 (RULE 508.1c): per allowed defender, how many more creatures a count cap lets
                            # the declaration aim there (None = uncapped); a swing-with-everything bot trims to it.
                            "attack_headroom": [self._attack_headroom(defenders[index]) for index in allowed],
                            "enlist_count": combat.keyword_instances(obj, "enlist"),
                            "enlist_options": [
                                {"instance_id": candidate.instance_id, "name": candidate.name}
                                for candidate in self.enlist_options(player, obj)
                            ],
                        }
                    )

        if self.state.current_step == "declare_blockers":
            # MEC-182 (RULE 509.1): a player is offered the declaration of every defending player whose block they make --
            # themselves normally, another seat's when `block_declaration_chooser` says so (Odric, Invasion Plans).
            for defender in self.state.non_active_players():
                if (
                    # RULE 509.1a: "declares no blocks" is itself a complete,
                    # already-submitted answer (see `GameState.declared_blockers_this_combat`).
                    defender.id not in self.state.declared_blockers_this_combat
                    and self.block_declaration_chooser(defender) is player
                ):
                    actions.extend(self._block_declaration_offers(defender))

        # RULE 702.49a/c Ninjutsu: an activated ability, usable by any player
        # with priority who controls an unblocked attacker, from the declare
        # blockers step through end of combat (never under split second).
        # One offer per (ninja in hand, unblocked attacker) pair whose mana
        # cost the player can pay.
        unblocked = self.ninjutsu_unblocked_attackers(player)
        if unblocked:
            for ninja in [*player.hand, *(o for o in player.command if self._commander_ninjutsu_ready(player, o))]:
                cost = self._keyword_cost_adjusted(self._ninjutsu_cost(ninja), "ninjutsu", player, ninja)
                if cost is None or not player.mana_pool.can_pay(cost):
                    continue
                for atk in unblocked:
                    actions.append({
                        "type": "ninjutsu",
                        "instance_id": ninja.instance_id,
                        "name": ninja.name,
                        "returned_attacker_id": atk.instance_id,
                        "returned_attacker_name": atk.name,
                    })

        actions.extend(self.mana_actions(player))

        if self.can_roll_planar_die(player):
            # RULE 901.6: rolling the planar die is a special action too, and
            # only ever offered on its roller's own turn.
            actions.append(
                {
                    "type": "roll_planar_die",
                    "cost_label": self.planar_die_cost(player).raw or "{0}",
                    "rolls_this_turn": self.state.planar_die_rolls_this_turn.get(player.id, 0),
                }
            )

        for obj in self.state.permanents_controlled_by(player.id):
            # RULE 116.2b: turning a face-down permanent face up is a
            # *special action* — no stack, no timing gate beyond holding
            # priority — so it's offered here for every face-down permanent
            # this player controls with a payable route (RULE 702.37e/
            # 702.168d/701.40b/701.58b; a manifested noncreature card offers
            # none, RULE 701.40g).
            actions.extend(self.turn_face_up_actions(player, obj))
            # RULE 709.5e/116.2m: a Room's locked half can be unlocked for its mana cost (special action).
            actions.extend(self.unlock_door_actions(player, obj))

        for obj in self.state.permanents_controlled_by(player.id):
            # RULE 502.1 "you may choose not to untap ~ during your untap
            # step" (Rubinia Soulsinger/Hivis of the Scale/The Pandorica-
            # shaped) — a sticky preference toggle (see `GameObject.
            # skip_untap`'s docstring for why: the untap step has no mid-step
            # pause to ask fresh every turn), so it's offered any time this
            # player controls the permanent, not just during untap.
            if continuous.has_optional_no_untap_permission(self.state, obj):
                actions.append(
                    {
                        "type": "set_skip_untap",
                        "instance_id": obj.instance_id,
                        "name": obj.name,
                        "skip_untap": obj.skip_untap,
                    }
                )

        # Activated abilities (RULE 602) bound onto permanents this player
        # controls — one offer per payable ability (a fetch land's
        # "{T}, Sacrifice: …", a mana rock, a pinger, …). Includes any
        # layer-6-granted ones (Umbral Mantle/Squirrel Nest-shaped) so the
        # index offered here lines up with `activate_ability`'s own combined
        # list — both must enumerate the identical concatenation.
        for source in self.state.permanents_controlled_by(player.id):
            for index, ability in enumerate(source.activated_abilities + source.granted_activated_abilities):
                if self._activatable_now_or_via_potential(player, source, ability):
                    actions.extend(self._activate_actions_for(player, source, index, ability))

        # RULE 602.2b: an ability "any player may activate" (Mercenaries)
        # must be offered to non-controllers too, not just discoverable by a
        # raw can_activate()/activate_ability() call — legal_actions() is the
        # single source of truth the UI/bots consult.
        for source in self.state.battlefield:
            if source.controller_id == player.id or source.phased_out:
                continue
            for index, ability in enumerate(source.activated_abilities + source.granted_activated_abilities):
                if not (
                    getattr(ability.cost, "any_player_may_activate", False)
                    or getattr(ability.cost, "only_opponents_may_activate", False)
                ):
                    continue
                if self._activatable_now_or_via_potential(player, source, ability):
                    actions.extend(self._activate_actions_for(player, source, index, ability))

        # RULE 114.4: an emblem's own activated ability (MEC-8) — offered off
        # `player.emblems` the same way the battlefield loop above offers a
        # permanent's, since `can_activate`/`_activate_action` already accept
        # an `Emblem` source (`models/emblem.py`).
        for emblem in player.emblems:
            for index, ability in enumerate(emblem.activated_abilities):
                if self._activatable_now_or_via_potential(player, emblem, ability):
                    actions.extend(self._activate_actions_for(player, emblem, index, ability))

        # Channel (RULE 702.29)/Cycling (RULE 702.28): a hand-zone card's own
        # "Discard this card: <effect>" activated ability — unlike the
        # battlefield loop above, discovered off `player.hand`, since the
        # card itself (not a permanent) is the ability's source. Combined
        # with `granted_activated_abilities` (PAR-8's "Each card in your
        # hand has cycling `<cost>`.") the same way the battlefield loop
        # combines the two lists — `activate_ability` always indexes into
        # that same concatenation regardless of zone.
        for source in list(player.hand):
            combined = source.activated_abilities + source.granted_activated_abilities
            for index, ability in enumerate(combined):
                if (
                    ability.cost.discard_self or ability.cost.hand_zone or ability.cost.exile_self_from_hand
                    or "hand" in ability.cost.activation_zones
                ) and self.can_activate(player, source, ability):
                    actions.extend(self._activate_actions_for(player, source, index, ability))

        # PAR-10: "Return this card from your graveyard to the
        # battlefield[, tapped]." — a graveyard-zone card's own ability,
        # the same "discovered off the owning zone, not the battlefield"
        # shape as Cycling above.
        for source in list(player.graveyard):
            combined = source.activated_abilities + source.granted_activated_abilities
            for index, ability in enumerate(combined):
                if (ability.cost.graveyard_zone or "graveyard" in ability.cost.activation_zones) and self.can_activate(player, source, ability):
                    actions.extend(self._activate_actions_for(player, source, index, ability))

        # RULE 113.6: explicitly exile-usable abilities are discovered in
        # their owner's exile zone, including Q's granted card-copy ability.
        for source in list(player.exile):
            combined = source.activated_abilities + source.granted_activated_abilities
            for index, ability in enumerate(combined):
                if "exile" in ability.cost.activation_zones and self.can_activate(player, source, ability):
                    actions.extend(self._activate_actions_for(player, source, index, ability))

        # RULE 116.2a (MEC-35, Leonin Arbiter's own "any player may pay
        # {2}…" exemption) — a special action, not tied to any object in a
        # particular zone, so it isn't discovered by any of the loops above.
        actions.extend(self.pay_search_exemption_actions(player))
        return actions
