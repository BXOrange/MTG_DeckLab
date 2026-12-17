"""The rules engine: mana, casting, stack, replacements, triggers, SBAs.

Reference: docs/requirements/02_MVP_USECASES_REVISED.md R2.2-R2.8,
docs/concepts/07_GAME_LOOP_EFFECT_SYSTEM.md (PART 2/3).

This owns the *rules primitives* — the operations whose consequences are
defined by the Comprehensive Rules — so they live in exactly one place:

* draw / deal damage / destroy / discard, each routed through replacement
  effects (RULE 614/616) and firing events that collect triggers (603).
* the stack (RULE 608, LIFO resolution).
* state-based actions (RULE 704).
* mana cost lookup and payment (RULE 601.2g / 504) via `ManaPool`.

The higher-level turn/phase/priority loop lives in `game_engine.py`; this
engine is the toolbox that loop drives.
"""

from __future__ import annotations

from ..control import end_control_effects

import re
from dataclasses import dataclass
from typing import Any, Callable, Optional, Union

from ...models.cards import card_query
from ...models.cards.card import Card
from ...models.game.emblem import Emblem
from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import DelayedTrigger, GameState, StackItem
from ...models.mana.mana_cost import ManaCost
from ...models.game.player import Player
from ...parser.oracle.catalogue.keywords import parse_keywords
from ...parser.oracle.catalogue.saga import all_chapter_numbers
from .. import card_registry, combat, continuations, continuous, copy_mechanics, dungeons, face_down, variants
from ..combat import is_protected_from
from ..costs import DISCARD_HAND, ActivationCost, parse_activation_cost
from ..mana_abilities import restriction_predicate_for_cast
from ..effects.core import (
    _apply_effects_partitioned,
    AddCountersEffect,
    CompleteDungeonEffect,
    VentureIntoTheDungeonEffect,
    AddPlayerCountersEffect,
    BecomeMonarchEffect,
    CantBeCounteredEffect,
    ChooseColorReplacement,
    ChooseCreatureTypeReplacement,
    ChooseNamedModeReplacement,
    DiscardEffect,
    DrawCardEffect,
    LoseLifeEffect,
    ReturnUncastExiledEffect,
    SacrificeSpecificEffect,
    TheRingTemptsYouEffect,
    GameContext,
    GameEffect,
    ImpulsiveDrawEffect,
    ProliferateEffect,
    PumpEffect,
    RadiationMillEffect,
    ReboundFreeCastWindowEffect,
    ReplacementEffect,
    ReturnSelfFromGraveyardEffect,
    SiegeDefeatedEffect,
    StaticAbility,
    StaticEffect,
    TakeInitiativeEffect,
    TriggeredAbility,
    WardEffect,
    WinConditionEffect,
)
from ..targeting import TargetSpec, collapse_groups, expand_counts, legal_targets

#: Sentinel `_legend_rule_keep` returns while the controller has not yet picked a survivor.
_LEGEND_CHOICE_PENDING = object()
#: RULE 303.7: the Aura subtype that makes a permanent a Role (RULE 704.5z keeps one per controller on each host).
ROLE_SUBTYPE = "Role"
#: Separator between controller id and card name in a legend group key (a control character no name contains).
_LEGEND_KEY_SEP = "\x1f"


@dataclass
class SbaAction:
    """One RULE 704.5 action found while scanning a frozen derived state (RULE 704.3).

    ``subject`` is the object it acts on; ``apply`` performs it; ``departs`` marks an action that
    makes ``subject`` leave the battlefield, so the whole sweep's departures share one pre-batch
    snapshot of trigger sources (RULE 603.10a) via `RulesEngine._remove_simultaneously`."""

    subject: GameObject
    apply: Callable[[], None]
    departs: bool = False


def _saga_final_chapter(card: Card) -> int:
    """The highest chapter number a Saga has (RULE 715.2c), 0 if unreadable.

    Read off the oracle text's roman-numeral chapter markers ("I —", "II, III —",
    "IV —"); the largest is the final chapter. Shares its numeral grammar with
    the oracle-parser front-end's chapter-ability recognition
    (`parser.oracle.catalogue.saga`, RULE 715.2d) rather than duplicating it."""
    return max(all_chapter_numbers(card.oracle_text or ""), default=0)


def _matches_permanent_type(obj: GameObject, what: str) -> bool:
    """Whether ``obj`` matches a sacrifice cost/effect's type word (RULE
    701.17), e.g. ``"creature"``/``"artifact"``/``"enchantment"``/``"land"``/
    ``"permanent"``. Mirrors `GameEngine._matches_sacrifice_type` (the
    cost-payment path) for the effect-driven path (`RulesEngine.sacrifice`);
    kept as its own small copy rather than a cross-module import, since
    `game_engine.py` imports `rules_engine.py`, not the reverse."""
    if what in ("permanent", "another"):
        return True
    if what == "creature":
        return obj.is_creature
    if what == "artifact":
        return obj.is_artifact
    if what == "enchantment":
        return obj.is_enchantment
    if what == "land":
        return obj.is_land
    if what == "creature_or_planeswalker":
        # RULE 306/302: Tevesh Szat's "another creature or planeswalker" —
        # the one compound word any shipped card needs.
        return obj.is_creature or obj.is_planeswalker
    return True  # unknown type word → any permanent, so the cost is payable


def _creature_type_options(state: GameState, controller_id: Optional[str]) -> list[str]:
    """The creature-type choices to offer for a RULE 601.2b "as ~ enters,
    choose a creature type" pick.

    RAW technically lets a player name *any* creature type, including one no
    card in the game has — an unbounded, ~300-entry vocabulary this engine
    has no canonical list of (unlike a scoped tribal-lord subtype match,
    which just substring-tests against whatever's actually printed,
    `continuous._has_subtype`). Offering every official type as a button
    isn't a real UI, so this instead offers every creature subtype among
    cards ``controller_id`` actually has anywhere in the game (battlefield,
    hand, library, graveyard, exile, command) — the practically relevant
    set for boosting *their own* creatures, which is what every real card in
    this family (Adaptive Automaton/Arcane Adaptation-shaped) is for. A
    puzzle board with no creature cards anywhere offers nothing — see
    `RulesEngine._offer_enter_choices`'s empty-options handling.
    """
    player = state.player_by_id(controller_id) if controller_id else None
    if player is None:
        return []
    objects = [o for o in state.battlefield if o.owner_id == controller_id]
    objects += list(player.library) + list(player.hand) + list(player.graveyard)
    objects += list(player.exile) + list(player.command)
    types: set[str] = set()
    for obj in objects:
        type_line = (getattr(obj.card, "type_line", "") or "").lower()
        if "creature" not in type_line:
            continue
        _, _, sub = type_line.partition("—")
        for word in re.findall(r"[a-z]+", sub):
            types.add(word.capitalize())
    return sorted(types)




class StateBasedActionsMixin:
    """RULE 704 state-based actions and game-loss/game-over bookkeeping."""

    def check_state_based_actions(self) -> bool:
        """Apply SBAs until none apply (RULE 704.3). Returns whether any did.

        Covers the MVP subset (docs/02 R2.8): life <= 0 loss, drawing from
        an empty library loss, 0-toughness creatures, lethal marked damage,
        and the legend rule.
        """
        if self.state.pending_choice or self.state.player_loss_batch or self.state.turn_based_draws:
            return False
        any_action = False
        while True:
            # RULE 704.3: each sweep's actions happen simultaneously, as one event.
            with self.state.simultaneous():
                acted = self._sba_pass()
            if not acted:
                break
            any_action = True
        if self.state.pending_choice or self.state.player_loss_batch or self.state.deferred_effects:
            return any_action
        # RULE 603.8: notice state triggers after the board is stable.
        self._collect_triggers(GameEvent(EventType.STATE_CHECK))
        return any_action
    def _revert_source_bound_control(self) -> bool:
        """RULE 611.2b: "gain control of X for as long as you control ~" (or "...~ remains on the battlefield") ends,
        for good, as soon as the source has left the battlefield (a new object, RULE 400.7 -- compared by
        `zone_incarnation`) or, for the "you control" form, is no longer controlled by the thief. Control goes back
        to whoever had it before the effect (`GameObject.control_change_while_source`)."""
        reverted = False
        for obj in list(self.state.battlefield):
            def expired(window):
                from ..control import control_window_active
                return not control_window_active(self.state, obj, window)

            window = obj.control_change_while_source
            ended = end_control_effects(obj, lambda record: record["duration"] == "while_source"
                                        and expired(record["window"]))
            if not ended and window is not None and expired(window):
                obj.controller_id = window["revert_to"]
                obj.control_change_while_source = None
                ended = True
            if ended and self.state.player_by_id(obj.controller_id).has_lost:
                self.exile(obj)  # RULE 800.4c: the original controller has departed.
            reverted = ended or reverted
        if reverted:
            continuous.recompute(self.state)
        return reverted

    def _sba_pass(self) -> bool:
        """One RULE 704.3 sweep. The status checks first (control windows, day/night,
        ascend/storied/speed, soulbond, Ring-bearer) are not RULE 704.5 actions: each can change
        derived state, so each re-derives it and ends the sweep when it acts. The RULE 704.5
        actions then come from `_sba_collect_actions`/`_sba_collect_player_losses`, all read off one
        frozen derived state and applied together by `_sba_apply`."""
        # A pending_choice (e.g. the RULE 903.9a commander-zone choice) pauses
        # SBA processing until it's answered — mirrors the guard
        # `resolve_until_stable`/`pass_priority` already apply after calling
        # `check_state_based_actions`.
        if self.state.pending_choice:
            return False

        # Re-derive continuous effects first (RULE 613) so P/T, types and
        # granted keywords are current before any SBA reads them — an anthem
        # dropping a creature to 0 toughness must be seen here.
        continuous.recompute(self.state)

        # RULE 611.2b: a source-bound control change ends the moment its condition stops holding.
        if self._revert_source_bound_control():
            return True

        # 702.145c/d/f/g: not itself a state-based action, but "any time" is
        # otherwise unmodeled continuous timing — checked at SBA cadence.
        if self._check_day_night():
            return True

        # RULE 702.131b: Ascend on a permanent is "any time you control ten
        # or more permanents and you don't have the city's blessing, you get
        # it" — a live board check, not an event trigger, so it's swept here
        # rather than fired off any one zone change. (Ascend on a spell is a
        # one-shot resolution effect instead — `GetCityBlessingEffect`.)
        if self._sba_check_ascend():
            return True

        # RULE 702.195a: Storied is the same live-board-count shape as
        # Ascend just above, gated on a three-way type/subtype/supertype
        # OR instead of a flat permanent tally (PAR-51).
        if self._sba_check_storied():
            return True

        # PAR-28 / RULE 702.179a: Start Your Engines! is a state-based action
        # — a permanent's controller with no speed gets speed 1.
        if self._sba_check_start_your_engines():
            return True

        # RULE 702.94c: a Soulbond pair breaks the moment either creature
        # leaves the battlefield, stops being a creature, or the two stop
        # sharing a controller — swept here so none of those sites has to
        # remember to tear the pair down itself.
        if self.break_illegal_soulbond_pairs():
            return True

        # RULE 701.52d: likewise for the Ring-bearer designation — no
        # re-check needed afterwards, since dropping it can't itself change
        # anything else on the board.
        self._sweep_ring_bearer()

        # RULE 704.3: from here on nothing recomputes between two actions. Every applicable action
        # (and every player loss) is collected from this one derived state, then all are applied as
        # a single event; `check_state_based_actions` repeats the sweep until none applies.
        actions = self._sba_collect_actions()
        if self._legend_groups_awaiting_choice:
            # RULE 704.5j + 704.3: a controller must still pick a surviving legend. Nothing of this
            # sweep is applied yet; the answer is stored and the next sweep recollects the very
            # same actions from the unchanged board, so the whole batch lands together.
            self._open_legend_rule_choice(self._legend_groups_awaiting_choice)
            return True
        if self._battles_awaiting_protector:
            # RULE 310.10 + 704.3: the same wait-and-recollect as the legend rule, for a battle's new protector.
            self._open_battle_protector_choice(self._battles_awaiting_protector)
            return True
        self.state.legend_rule_picks.clear()
        self.state.battle_protector_picks.clear()
        losses = self._sba_collect_player_losses()
        if not actions and not losses:
            # RULE 903.9a is an offer, not an action: made only once the board has settled.
            return self._sba_check_graveyard_replacement_choice() or self._sba_check_commander_zone_choice()
        self._sba_apply(actions)
        if losses:
            self._lose_players(losses, prevention_checked=True)  # RULE 704.5a/b/c/u: same event as the rest
        return True

    def _sba_collect_actions(self) -> list[SbaAction]:
        """Every battlefield/zone RULE 704.5 action that applies in the current derived state.

        Collectors run in a fixed order and an object is claimed by the first action that names it
        (a creature at 0 toughness that also carries lethal damage is put into the graveyard, RULE
        701.16c, not destroyed); the legend rule runs last so its default pick can avoid keeping a
        permanent another action already removes."""
        actions: list[SbaAction] = []
        claimed: set[int] = set()
        self._legend_groups_awaiting_choice = []  # RULE 704.5j groups still needing a pick this sweep
        self._battles_awaiting_protector = []  # RULE 310.10 battles whose controller still has to pick a protector

        def take(found: list[SbaAction]) -> None:
            for action in found:
                if action.subject.instance_id not in claimed:
                    claimed.add(action.subject.instance_id)
                    actions.append(action)

        take(self._sba_collect_zero_toughness())
        take(self._sba_collect_zero_loyalty())
        siege = self._sba_collect_siege_defeat()
        take(siege)
        # A Siege whose RULE 310.11b trigger goes on the stack in this very sweep must not also be
        # put into the graveyard by RULE 310.7 (sequentially, the trigger was already on the stack).
        take(self._sba_collect_battle_zero_defense({a.subject.instance_id for a in siege}))
        take(self._sba_collect_battle_protector())
        take(self._sba_collect_saga_completion())
        take(self._sba_collect_lethal_damage())
        take(self._sba_collect_counter_annihilation())
        take(self._illegal_attachment_actions())
        take(self._sba_collect_unbestow())
        # RULE 704.5z / 303.7a: a permanent holds at most one Role per controller.
        take(self._sba_collect_role_uniqueness())
        # Only departures doom a copy: one claimed by an in-place action (counter annihilation) stays.
        take(self._sba_collect_legend_rule({a.subject.instance_id for a in actions if a.departs}))
        take(self._sba_collect_stranded_tokens())
        return actions

    def _sba_apply(self, actions: list[SbaAction]) -> None:
        """Perform one sweep's collected actions together (RULE 704.3).

        In-place changes (counters, un-attaching, protector pick, token cleanup) go first, then
        every departure from the battlefield as one batch sharing a pre-departure snapshot, so a
        dies/leaves trigger sees all of its simultaneous companions (RULE 603.10a)."""
        for action in actions:
            if not action.departs:
                action.apply()
        departures = {a.subject.instance_id: a.apply for a in actions if a.departs}
        self._remove_simultaneously(
            [a.subject for a in actions if a.departs],
            lambda obj: departures[obj.instance_id](),
        )

    def _sba_check_ascend(self) -> bool:
        """RULE 702.131b: a permanent with ascend grants its controller the
        city's blessing the moment they control ten or more permanents, if
        they don't already have it. Read straight off `intrinsic_keywords`/
        `granted_keywords` via `combat.has` — ascend carries no parameters,
        so there's nothing to bind beyond the flag keyword `attach_keyword`
        already docks (`effect_binder.attach_keyword`)."""
        for obj in self.state.permanents():
            if not combat.has(obj, "ascend"):
                continue
            controller = self.state.player_by_id(obj.controller_id)
            if controller is None or controller.has_city_blessing:
                continue
            if continuous.count_selector(self.state, controller.id, "permanents_you_control") >= 10:
                self.get_city_blessing(controller)
                return True
        return False

    def _sba_check_storied(self) -> bool:
        """RULE 702.195a: a permanent with storied grants its controller an
        enduring story designation the moment they control three or more
        permanents that are artifacts, Sagas, and/or legendary — the exact
        same shape as `_sba_check_ascend` above, just a three-way OR'd
        type/subtype/supertype count instead of a flat permanent tally.
        ``card.is_artifact``/the Saga subtype read the object's printed
        characteristics, the same simplification `continuous.py`'s other
        artifact/Saga tallies already make; ``is_legendary`` is the one
        derived property of the three, already covering a granted legendary
        (`GameObject._granted_legendary`)."""
        for obj in self.state.permanents():
            if not combat.has(obj, "storied"):
                continue
            controller = self.state.player_by_id(obj.controller_id)
            if controller is None or controller.has_enduring_story:
                continue
            count = sum(
                1
                for o in self.state.permanents()
                if o.controller_id == controller.id
                and (o.is_artifact or o.is_legendary or continuous.has_subtype(o, "Saga"))
            )
            if count >= 3:
                self.get_enduring_story(controller)
                return True
        return False

    def _sba_check_start_your_engines(self) -> bool:
        """PAR-28 / RULE 702.179a: "If a player controls a permanent with
        start your engines! and that player has no speed, their speed
        becomes 1. This is a state-based action." Read straight off
        `combat.has` like `_sba_check_ascend` above — a flag keyword."""
        for obj in self.state.permanents():
            if not combat.has(obj, "start_your_engines"):
                continue
            controller = self.state.player_by_id(obj.controller_id)
            if controller is None or int(getattr(controller, "speed", 0) or 0) != 0:
                continue
            self.start_engines(controller)
            return True
        return False

    def _sba_collect_player_losses(self) -> list[tuple[str, str]]:
        # RULE 704.7: simultaneous life/poison/draw losses are ONE event
        # per player. RULE 616.1: serialize affected-player choices APNAP.
        losses = []
        for player in self.state.living_players_apnap():
            drew_empty = getattr(player, "attempted_draw_from_empty", False)
            # RULE 704.5b: only occurrences since this check count, even
            # when a standing cannot-lose effect currently prevents losing.
            player.attempted_draw_from_empty = False
            # RULE 704.5a/b/c/u: a prevented life loss must not hide an
            # independently applicable poison, draw or commander-damage loss.
            reasons = (
                ("life", player.life <= 0),
                ("poison", player.poison >= 10),
                ("draw_from_empty", drew_empty),
                ("commander_damage", any(e["amount"] >= 21 for e in player.commander_damage.values())),
            )
            reason = next((kind for kind, applies in reasons
                           if applies and not self._loss_prevented(player, kind)), None)
            if reason is not None:
                losses.append((player.id, reason))
        return losses

    def _departure(self, obj: GameObject) -> SbaAction:
        """A plain "put into its owner's graveyard" action on ``obj``."""
        return SbaAction(obj, lambda: self._move_to_graveyard(obj), departs=True)

    def _sba_collect_zero_toughness(self) -> list[SbaAction]:
        """704.5f: creature with toughness <= 0 goes to graveyard."""
        return [
            self._departure(obj) for obj in self.state.permanents()
            if obj.is_creature and obj.toughness is not None and obj.toughness <= 0
        ]

    def _sba_collect_zero_loyalty(self) -> list[SbaAction]:
        """704.5i: a planeswalker with 0 loyalty is put into its owner's
        graveyard. Only planeswalkers with a printed starting loyalty are
        subject to this (they always enter with loyalty counters)."""
        return [
            self._departure(obj) for obj in self.state.permanents()
            if obj.is_planeswalker and obj.card.loyalty is not None and obj.loyalty <= 0
        ]

    def _sba_collect_siege_defeat(self) -> list[SbaAction]:
        """RULE 310.12b: place Siege abilities recorded when the last
        defense counter was actually removed. Merely entering at zero must
        never create this trigger. Consume each recorded removal once.
        """
        return [
            SbaAction(obj, lambda obj=obj: self._fire_siege_defeat(obj))
            for obj in self.state.permanents()
            if obj.pending_siege_defeats
        ]

    def _fire_siege_defeat(self, obj: GameObject) -> None:
        pending = obj.pending_siege_defeats
        obj.pending_siege_defeats = 0
        for _ in range(pending):
            self._place_siege_defeat_trigger(obj)

    def _place_siege_defeat_trigger(self, obj: GameObject) -> None:
        self._place_trigger(
            TriggeredAbility(
                trigger_event=EventType.BATTLE_DEFEATED,
                effects=[SiegeDefeatedEffect(source=obj)],
                controller_id=obj.controller_id,
                source=obj,
                description=f"{obj.name}: besiegt — ins Exil, dann transformiert wirken",
            )
        )
        # Announced *after* the trigger is placed so anything else
        # watching a battle's defeat sees a stack that already holds
        # the Siege's own ability, matching RULE 603.3's ordering.
        self.state.fire_event(
            GameEvent(
                EventType.BATTLE_DEFEATED,
                instance_id=obj.instance_id,
                controller_id=obj.controller_id,
                object=obj.name,
            )
        )

    def _sba_collect_battle_zero_defense(self, defeated_ids: set[int]) -> list[SbaAction]:
        """RULE 310.7 / 122.1g: a Siege with 0 defense that isn't itself the
        source of an ability which has triggered but not yet left the stack
        is put into its owner's graveyard — the exact shape of the Saga
        check below, and the reason a defeated Siege survives long enough
        for its own 310.11b trigger (`_sba_collect_siege_defeat`) to exile it
        instead. A non-Siege battle with 0 defense is put into the graveyard
        even while it is the source of such an ability (CR 20261106 122.1g).
        A battle that entered without defense counters is also at zero;
        it goes to the graveyard without triggering defeat (RULE 310.4c).
        """
        return [
            self._departure(obj) for obj in self.state.permanents()
            if obj.is_battle and obj.defense <= 0
            and obj.instance_id not in defeated_ids
            and (not obj.card.is_siege
                 or not any(item.source is obj for item in self.state.stack))
        ]

    def _sba_collect_battle_protector(self) -> list[SbaAction]:
        """RULE 310.10: a battle that isn't being attacked and has no valid
        protector gets a fresh one chosen by its controller; with no
        eligible player at all it's put into its owner's graveyard. For the
        only real battle type (Siege, 310.11a) "eligible" means an opponent
        of the controller, so this is what cleans up a Siege whose
        protector has left the game — and what makes a Siege cast in a solo
        goldfish (no opponents at all) fall off the battlefield rather than
        sit there unattackable forever.
        """
        found: list[SbaAction] = []
        for obj in self.state.permanents():
            if not obj.is_battle or self.battle_is_being_attacked(obj):
                continue
            eligible = self._eligible_protectors(obj)
            if obj.protector_id is not None and any(p.id == obj.protector_id for p in eligible):
                continue
            if not eligible:
                found.append(self._departure(obj))
                continue
            # RULE 310.10: the battle's controller chooses the new protector. A single eligible player is no choice at
            # all; with several, the controller's answer is stored and the sweep recollects (like the legend rule).
            if len(eligible) == 1:
                pick = eligible[0].id
            else:
                pick = self.state.battle_protector_picks.get(obj.instance_id)
                if pick not in {p.id for p in eligible}:
                    self._battles_awaiting_protector.append((obj, eligible))
                    continue
            found.append(SbaAction(obj, lambda obj=obj, pick=pick: setattr(obj, "protector_id", pick)))
        return found

    def _open_battle_protector_choice(self, waiting: list) -> None:
        """RULE 101.4: the earliest controller in turn order is asked first; later battles follow on the re-run sweep."""
        order = {p.id: i for i, p in enumerate(self.state.living_players_apnap())}
        obj, eligible = min(waiting, key=lambda w: order.get(w[0].controller_id, len(order)))
        self.open_choice({
            "kind": "battle_protector",
            "player_id": obj.controller_id,
            "battle_id": obj.instance_id,
            "prompt": f"{obj.name}: Neuen Beschützer wählen (Regel 310.10)",
            "options": [{"id": p.id, "label": p.name} for p in eligible],
        })

    @continuations.choice("battle_protector", answer=continuations.ANSWER_STR, rule="310.10")
    def _resume_battle_protector(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Store the controller's pick; the SBA sweep that follows applies it with its batch."""
        if answer not in {str(o["id"]) for o in choice["options"]}:
            self.open_choice(choice)
            raise ValueError("Choose one of the offered players")
        self.state.battle_protector_picks[choice["battle_id"]] = str(answer)

    def _sba_collect_saga_completion(self) -> list[SbaAction]:
        """RULE 704.5s / 715.4: a Saga with lore counters >= its final chapter
        number, and not itself the source of one of its own chapter
        abilities that has triggered but not yet left the stack, is put
        into its owner's graveyard. Checked against *this Saga's own*
        chapter trigger specifically (its `StackItem.source`/
        `trigger_event`, stamped by `_place_trigger_on_stack`) rather than
        "is the whole stack empty" — an unrelated spell/ability sitting on
        the stack (an opponent's instant, another permanent's trigger)
        must not delay this Saga's own sacrifice.
        """
        found: list[SbaAction] = []
        for obj in self.state.permanents():
            if not obj.card.is_saga:
                continue
            final = _saga_final_chapter(obj.card)
            chapter_pending = any(
                ability.source is obj and event.type == EventType.SAGA_CHAPTER
                and event.get('source_zone_incarnation', obj.zone_incarnation) == obj.zone_incarnation
                for ability, event in self.pending_triggers
            )
            if final and obj.lore >= final and not chapter_pending and not any(
                item.source is obj
                and item.source_zone_incarnation in (None, obj.zone_incarnation)
                and item.trigger_event is not None
                and item.trigger_event.type == EventType.SAGA_CHAPTER
                for item in self.state.stack
            ):
                found.append(self._departure(obj))
        return found

    def _sba_collect_lethal_damage(self) -> list[SbaAction]:
        """704.5g: creature with lethal marked damage is destroyed — or one
        that was dealt any damage by a deathtouch source (RULE 702.2b makes
        that lethal). Indestructible (RULE 702.12b) is destroyed by
        neither. Routed through `destroy` (not a raw `_move_to_graveyard`)
        so a regeneration shield (RULE 701.16) gets a chance to intercept
        it — the classic regenerate-a-blocker use case.
        """
        found: list[SbaAction] = []
        for obj in self.state.permanents():
            if not obj.is_creature or obj.toughness is None:
                continue
            if combat.has_indestructible(obj):
                continue
            lethal_marked = obj.toughness > 0 and obj.damage_marked >= obj.toughness
            if lethal_marked or (obj.dealt_deathtouch_damage and obj.damage_marked > 0):
                # RULE 122.1c: a shield counter guards destruction "as the result of an effect",
                # which this state-based action is not.
                found.append(SbaAction(obj, lambda obj=obj: self.destroy(obj, by_effect=False), departs=True))
        return found

    def _sba_collect_counter_annihilation(self) -> list[SbaAction]:
        """704.5q: a permanent with both +1/+1 and -1/-1 counters removes an
        equal number of each. Done before the toughness/damage checks would
        normally settle, so a creature that nets out to 0 toughness after
        annihilation is then caught by 704.5f
        (`_sba_collect_zero_toughness`) on the next pass.
        """
        found: list[SbaAction] = []
        for obj in self.state.permanents():
            plus = obj.counters.get("+1/+1", 0)
            minus = obj.counters.get("-1/-1", 0)
            if plus > 0 and minus > 0:
                found.append(SbaAction(obj, lambda obj=obj, removed=min(plus, minus): self._annihilate_counters(obj, removed)))
        return found

    @staticmethod
    def _annihilate_counters(obj: GameObject, removed: int) -> None:
        obj.add_counters("+1/+1", -removed)
        obj.add_counters("-1/-1", -removed)

    def _sba_collect_unbestow(self) -> list[SbaAction]:
        """RULE 702.103f: a bestowed Aura not attached to a creature ceases
        to be bestowed — it stops being an Aura and is a creature again,
        remaining on the battlefield. `_end_bestow` clears the flag and the
        synthetic "enchant" keyword; the next `recompute` at the top of the
        following SBA pass then re-derives it as a creature.
        """
        return [
            SbaAction(obj, lambda obj=obj: self._end_bestow(obj))
            for obj in self.state.permanents()
            if getattr(obj, "bestowed", False) and obj.attached_to is None
        ]

    def _sba_check_graveyard_replacement_choice(self) -> bool:
        """RULE 616.1 (BUG-61): offer the deferred Dauthi-vs-plain exile choice, once the board has settled.

        A board wipe flags many cards at once; they are grouped per choosing player so one prompt covers a whole
        simultaneous batch instead of one blocking prompt per card. Flags are consumed as the prompt opens."""
        for player in self.state.players:
            flagged = [o for o in player.exile if o.graveyard_replacement_choice]
            if not flagged:
                continue
            chooser_id = flagged[0].graveyard_replacement_choice["player_id"]
            group = [o for o in flagged if o.graveyard_replacement_choice["player_id"] == chooser_id]
            choice = self._graveyard_replacement_choice(chooser_id, group)
            choice["void_holders"] = {str(o.instance_id): o.graveyard_replacement_choice["void_holder_id"] for o in group}
            for o in group:
                o.graveyard_replacement_choice = None
            self.open_choice(choice)
            return True
        return False

    def _sba_check_commander_zone_choice(self) -> bool:
        """903.9a: a commander freshly landed in a graveyard or exile may be
        moved to the command zone by its owner instead — a one-time SBA
        offer (`_flag_commander_zone_choice` marks eligibility at the
        moment it lands there; consumed and cleared here the instant it's
        offered, so it isn't re-asked on every subsequent SBA pass).
        """
        for player in self.state.players:
            for zone in (Zone.GRAVEYARD, Zone.EXILE):
                for obj in player.zones[zone]:
                    if obj.commander_zone_choice_pending:
                        obj.commander_zone_choice_pending = False
                        self.open_choice(self._commander_zone_choice(obj, zone))
                        return True
        return False
    def _sba_collect_stranded_tokens(self) -> list[SbaAction]:
        """Remove any token that has left the battlefield (RULE 704.5d) —
        except a prepared copy still exempt under RULE 723.3c, a token
        with an open free-cast window (`GameState.free_cast_instance_ids`
        — Isochron Scepter's own imprinted-card copy, `CopyImprintedCard
        Effect`: a token placed straight into exile, never on the
        battlefield at all, that stays there only until it's either cast
        or its window closes at cleanup, at which point it's no longer in
        that set and this sweeps it on the very next pass)."""
        found: list[SbaAction] = []
        for player in self.state.players:
            for zone in Player.PERSONAL_ZONES:  # every non-battlefield zone
                cards = player.zones[zone]
                for obj in cards:
                    if (
                        (obj.is_token or getattr(obj, "is_copy", False))
                        and obj.instance_id not in ((self.state.resolution_play_choice or {}).get("instance_ids", []))
                        and not self._is_prepared_copy(obj)
                        and obj.instance_id not in self.state.free_cast_instance_ids
                    ):
                        found.append(SbaAction(obj, lambda obj=obj, cards=cards: self._cease_to_exist(obj, cards)))
        return found

    def _cease_to_exist(self, obj: GameObject, cards: list) -> None:
        self.state.exile_cast_cost_override.pop(obj.instance_id, None)
        if obj in cards:
            cards.remove(obj)
    def _is_prepared_copy(self, obj: GameObject) -> bool:
        """RULE 723.3c: a prepared copy is exempt from the RULE 704.5d token
        cleanup for as long as its source stays on the battlefield with the
        prepared designation — the instant either stops being true (the
        source is unprepared some other way, or leaves the battlefield), the
        next SBA pass reaps the copy via `_remove_stranded_tokens` above.
        """
        if obj.prepared_source_id is None:
            return False
        source = self.state.find_object(obj.prepared_source_id)
        return source is not None and source in self.state.battlefield and source.prepared
    def _sba_collect_legend_rule(self, doomed: set[int]) -> list[SbaAction]:
        """704.5j: of each group of same-named legendary permanents a player controls, all but one
        are put into their owner's graveyard. ``doomed`` holds permanents another action of this
        sweep already removes."""
        groups: dict[tuple[str, str], list[GameObject]] = {}
        for obj in self.state.permanents():
            if not obj.is_legendary:
                continue
            controller = self.state.player_by_id(obj.controller_id)
            if controller is not None and continuous.player_ignores_legend_rule(self.state, controller, obj):
                continue
            groups.setdefault((obj.controller_id, obj.name), []).append(obj)
        found: list[SbaAction] = []
        for group in groups.values():
            if len(group) > 1:
                keep = self._legend_rule_keep(group, doomed)
                if keep is _LEGEND_CHOICE_PENDING:
                    continue
                found.extend(self._departure(obj) for obj in group if obj is not keep)
        return found

    def _sba_collect_role_uniqueness(self) -> list[SbaAction]:
        """RULE 704.5z / 303.7a: of the Roles one player controls that are attached to the same permanent, all but the
        one with the most recent timestamp are put into their owner's graveyard (attaching sets a new timestamp,
        RULE 613.7e, so the Role attached last survives). Known limit: Roles that become attached at the same moment (a
        token doubler) are ranked by entry order, not by their controller's choice (official ruling)."""
        groups: dict[tuple[Any, str], list[GameObject]] = {}
        for obj in self.state.permanents():
            if obj.attached_to is not None and obj.has_subtype(ROLE_SUBTYPE):
                groups.setdefault((obj.attached_to, obj.controller_id), []).append(obj)
        found: list[SbaAction] = []
        for group in groups.values():
            newest = max(group, key=lambda role: role.timestamp)
            found.extend(self._departure(role) for role in group if role is not newest)
        return found

    @staticmethod
    def _legend_group_key(group: list[GameObject]) -> str:
        """Identity of one RULE 704.5j group: the controller and the shared name."""
        return f"{group[0].controller_id}{_LEGEND_KEY_SEP}{group[0].name}"

    def _legend_rule_keep(self, group: list[GameObject], doomed: set[int]):
        """The copy the controller keeps (RULE 704.5j). Copies another action of this sweep already
        removes cannot be the survivor; with one candidate left there is nothing to choose. With
        several, the controller's stored pick is used, or the group is queued for a choice and
        `_LEGEND_CHOICE_PENDING` returned (the sweep then applies nothing)."""
        candidates = [o for o in group if o.instance_id not in doomed]
        if len(candidates) <= 1:
            return candidates[0] if candidates else group[0]
        picked = self.state.legend_rule_picks.get(self._legend_group_key(group))
        keep = next((o for o in candidates if o.instance_id == picked), None)
        if keep is not None:
            return keep
        self._legend_groups_awaiting_choice.append((group, candidates))
        return _LEGEND_CHOICE_PENDING

    def _open_legend_rule_choice(self, waiting: list) -> None:
        """RULE 101.4: choices are made in APNAP order, so the first waiting group of the earliest
        player in turn order is asked; later groups follow on the re-run sweep."""
        order = {p.id: i for i, p in enumerate(self.state.living_players_apnap())}
        group, candidates = min(
            waiting, key=lambda w: order.get(w[0][0].controller_id, len(order)))
        self.open_choice({
            "kind": "legend_rule",
            "player_id": group[0].controller_id,
            "group_key": self._legend_group_key(group),
            "prompt": f"{group[0].name}: Welche Kopie behalten? (Legendenregel)",
            "options": [
                {"id": str(o.instance_id), "instance_id": o.instance_id, "label": o.name}
                for o in candidates
            ],
        })

    @continuations.choice("legend_rule", answer=continuations.ANSWER_INT_REQUIRED, rule="704.5j")
    def _resume_legend_rule(self, choice: dict[str, Any], answer: int) -> None:
        """Store the controller's pick; the SBA sweep that follows applies it with its batch."""
        if answer not in {o["instance_id"] for o in choice["options"]}:
            self.open_choice(choice)
            raise ValueError("Choose one of the offered copies")
        self.state.legend_rule_picks[choice["group_key"]] = answer

    def _loss_prevented(self, player: Player, reason: Optional[str] = None) -> bool:
        return any(
            isinstance(e, WinConditionEffect) and e.prevents_loss()
            for e in player.player_effects
        ) or continuous.player_cant_lose(self.state, player, reason)
    def _lose_players(self, losses, prevention_checked=False):
        """One simultaneous loss event, with resumable RULE 616 APNAP choices."""
        eligible = [
            (pid, reason) for pid, reason in losses
            if (player := self.state.player_by_id(pid)) is not None and not player.has_lost
            and (prevention_checked or reason in ("conceded", "opponent_won") or not self._loss_prevented(player, reason))
        ]
        # RULE 616.1/704.7: one event per player, choices in APNAP order
        # even when an effect supplies its targets in another order.
        reasons = dict(eligible)
        eligible = [(p.id, reasons[p.id]) for p in self.state.living_players_apnap() if p.id in reasons]
        if not eligible:
            return
        if self.state.player_loss_batch is not None:
            self.state.player_loss_batch["queue"].extend(eligible)
            return
        self.state.player_loss_batch = {
            "queue": eligible, "index": 0, "waiting": False, "payload_pending": False,
        }
        self._advance_player_loss_batch()

    def _advance_player_loss_batch(self):
        batch = self.state.player_loss_batch
        if batch is None or batch["waiting"] or batch["payload_pending"]:
            return
        if batch["index"] >= len(batch["queue"]):
            self.state.player_loss_batch = None
            self._check_game_over()
            return
        pid, reason = batch["queue"][batch["index"]]
        batch["index"] += 1
        player = self.state.player_by_id(pid)
        if player is None or player.has_lost:
            self._advance_player_loss_batch()
            return
        batch["waiting"] = True
        batch["current_player_id"] = pid
        batch["recovery_source_id"] = None
        event = GameEvent(EventType.PLAYER_WOULD_LOSE, player_id=pid, reason=reason)
        self.apply_replacements(event, on_resolved={"kind": "player_loss", "player_id": pid, "reason": reason})

    def _finish_player_loss_event(self, player_id, reason, event):
        if event is not None:
            self._commit_player_loss(self.state.player_by_id(player_id), reason)
        batch = self.state.player_loss_batch
        if batch is not None:
            batch["waiting"] = False
            self._advance_player_loss_batch()

    def _finish_loss_replacement_payload(self):
        batch = self.state.player_loss_batch
        if batch is not None:
            batch["payload_pending"] = False
            self._advance_player_loss_batch()

    def _player_loses(self, player: Player, reason: str) -> None:
        if player.has_lost:
            return
        # RULE 104.3a/104.1: concession and another player's actual victory
        # cannot be exchanged for a rescue. Cannot-win is checked at victory.
        if reason in ("conceded", "opponent_won"):
            self._commit_player_loss(player, reason)
            self._check_game_over()
            ending_game = reason == "opponent_won" or self.state.game_over
            physical_cast = self.state.pending_physical_cast
            choice = self.state.pending_choice
            if (physical_cast is not None and (physical_cast["player_id"] == player.id or ending_game)):
                self.state.pending_physical_cast = None
                owned_play = physical_cast.get("resolution_play")
                if owned_play is not None and self.state.resolution_play_choice is owned_play:
                    # RULE 800.4a/608.2g: revoke only this canceled cast's
                    # immediate-play permission. Surviving outer instructions
                    # remain queued and are drained normally, exactly once.
                    self._finish_resolution_play_permission(cancelled=True)
                    followup = self.state.resolution_play_followup
                    if followup is not None and followup.get("player_id") == physical_cast["player_id"]:
                        self.state.resolution_play_followup = None
                    self.state.resolution_play_waiting = bool(
                        self.state.resolution_play_choice or self.state.resolution_play_followup)
            if (choice and choice.get("kind") in {"physical_property_measurement", "physical_environment_measurement",
                                                  "physical_card_story", "landfill_land_type", "landfill_covered_report", "ask_player"}
                    and (choice.get("player_id") == player.id or ending_game)):
                self.state.pending_choice = None
                # RULE 800.4a: an eliminated player's resolving ability has
                # no remaining instructions, including an unknown fact read.
                self.state.deferred_effects = [
                    frame for frame in self.state.deferred_effects
                    if not ending_game and getattr(frame.get("source"), "controller_id", None) != player.id
                ]
            from ..effects.battlefield_batches import cancel_conceded_return_entry
            cancel_conceded_return_entry(self, player.id, ending_game=ending_game)
            from ..effects.hand_entry import cancel_conceded_hand_entry
            cancel_conceded_hand_entry(self, player.id, ending_game=ending_game)
            self._cancel_conceded_turn_draw(player.id, ending_game=ending_game)
            self._cancel_conceded_amount_payment(player.id, ending_game=ending_game)
            self._cancel_conceded_graveyard_shuffle(player.id, ending_game=ending_game)
            self._cancel_conceded_fight(player.id, ending_game=ending_game)
            self._cancel_conceded_combat_damage_division(player.id, ending_game=ending_game)
            self._cancel_conceded_loss_recovery(player.id, ending_game=ending_game)
            return
        self._lose_players([(player.id, reason)])

    def _cancel_conceded_turn_draw(self, player_id, ending_game=False):
        if self.state.turn_based_draws is None and self.state.pending_turn_step is None:
            return
        choice = self.state.pending_choice
        if choice is not None and (choice.get("player_id") == player_id or ending_game):
            self.state.pending_choice = None
            self.state.replacement_continuation = None
            self._pending_replacement_event = None
            self._pending_replacement_applied = set()
            self._pending_replacement_applicable = []
            self._pending_replacement_callback = None
            self.state.pending_dredge_return = None
        if ending_game:
            self.state.turn_based_draws = None
            self.state.pending_turn_step = None
            self.state.turn_draw_pending_triggers = None
            self.state.turn_draw_delayed_triggers.clear()

    def _cancel_conceded_combat_damage_division(self, player_id, ending_game=False):
        """MEC-186: a conceding player's pending combat damage divisions take the engine's default division (their
        creatures leave the game anyway); at game end the whole suspended step is dropped."""
        from ..combat_damage_division import CHOICE_KIND, concede_chooser

        if self.state.combat_damage_division is None:
            return
        if ending_game:
            self.state.combat_damage_division = None
            if (self.state.pending_choice or {}).get("kind") == CHOICE_KIND:
                self.state.pending_choice = None
            return
        concede_chooser(self, player_id)

    def _cancel_conceded_fight(self, player_id, ending_game=False):
        from ..effects.library import _FinishFightEffect
        frame = self.state.replacement_continuation
        callback = frame.get("callback") if frame else None
        choice = self.state.pending_choice
        if (isinstance(callback, dict) and callback.get("kind") == "damage"
                and callback.get("fight_receipt") is not None
                and choice is not None and (choice.get("player_id") == player_id or ending_game)):
            self.state.pending_choice = None
            self.state.replacement_continuation = None
            self._pending_replacement_event = None
            self._pending_replacement_applied = set()
            self._pending_replacement_applicable = []
            self._pending_replacement_callback = None
        if ending_game:
            for deferred in self.state.deferred_effects:
                for effect in deferred.get("effects", []):
                    if isinstance(effect, _FinishFightEffect):
                        effect.cancel_batch(self.context)

    def _cancel_conceded_graveyard_shuffle(self, player_id, ending_game=False):
        """Cancel this shared primitive's pending commander picks, not outer tails."""
        from ..effects.exile_control import FinishGraveyardShuffleEffect
        remaining = []
        canceled = False
        for deferred in self.state.deferred_effects:
            finalizers = [effect for effect in deferred.get("effects", [])
                          if isinstance(effect, FinishGraveyardShuffleEffect)
                          and (effect.player_id == player_id or ending_game)]
            if finalizers:
                canceled = True
                for effect in finalizers:
                    effect.cancel_batch(self.context)
            else:
                remaining.append(deferred)
        self.state.deferred_effects = remaining
        choice = self.state.pending_choice
        if canceled and choice is not None and choice.get("kind") == "commander_zone" and (
            choice.get("player_id") == player_id or ending_game
        ):
            self.state.pending_choice = None

    def _cancel_conceded_loss_recovery(self, player_id, ending_game=False):
        """RULE 104.3a: a departed player never owes a rescue decision.

        Cancel only the current loss/recovery, keeping another player's
        pending choice and the outer resolving spell's deferred instructions.
        """
        batch = self.state.player_loss_batch
        if batch is None:
            return
        current_id = batch.get("current_player_id")
        if current_id != player_id and not ending_game:
            return
        frame = self.state.replacement_continuation
        choice = self.state.pending_choice
        own_frame = frame is not None and frame["callback"].get("player_id") == current_id
        own_choice = choice is not None and choice.get("player_id") == current_id and (
            own_frame or (batch["payload_pending"] and choice.get("kind") == "commander_zone")
        )
        if own_choice or ending_game:
            self.state.pending_choice = None
        if own_frame or ending_game:
            self.state.replacement_continuation = None
            self._pending_replacement_event = None
            self._pending_replacement_applied = set()
            self._pending_replacement_applicable = []
            self._pending_replacement_callback = None
        source_id = batch.get("recovery_source_id")
        remaining = []
        from ..effects.exile_control import FinishGraveyardShuffleEffect
        for deferred in self.state.deferred_effects:
            source = deferred.get("source")
            if source_id is not None and getattr(source, "instance_id", None) == source_id:
                for effect in deferred.get("effects", []):
                    if isinstance(effect, FinishGraveyardShuffleEffect):
                        effect.cancel_batch(self.context)
            else:
                remaining.append(deferred)
        self.state.deferred_effects = remaining
        batch["waiting"] = False
        batch["payload_pending"] = False
        if ending_game:
            self.state.player_loss_batch = None
        else:
            self._advance_player_loss_batch()

    def _commit_player_loss(self, player, reason):
        if player is None or player.has_lost:
            return
        player.has_lost = True
        player.loss_reason = reason
        # RULE 800.4a: this is part of leaving, never a deferred SBA/turn action.
        self.remove_player_from_game(player)
        self.state.fire_event(GameEvent(EventType.PLAYER_LOST, player_id=player.id, reason=reason))

    def concede(self, player: Player) -> None:
        """RULE 104.3a: ``player`` concedes and leaves the game immediately.

        Conceding is the one thing a player may do at *any* time, without
        holding priority — it is not an action that uses the stack, so
        unlike every other action here it isn't gated on timing. Its
        RULE 800.4a cleanup happens immediately; session history retains
        an independent pre-concession position for review and rewind.
        """
        if player.has_lost:
            return
        self._player_loses(player, "conceded")
    def remove_player_from_game(self, player: Player) -> None:
        """RULE 800.4a: ownership, control effects, cardless stack, then exile."""
        # Leaving the game is not dying, exile or another ordinary zone move.
        # An ability already on the stack is independent of its source (113.7a).
        for obj in list(self.state.battlefield):
            if obj.owner_id == player.id:
                self.state.remove_from_battlefield(obj)
        for holder in self.state.players:
            for zone in Player.PERSONAL_ZONES:
                holder.zones[zone][:] = [obj for obj in holder.zones[zone] if obj.owner_id != player.id]
            holder.emblems[:] = [obj for obj in holder.emblems if obj.owner_id != player.id]
        owned_spells = [item for item in self.state.stack
                        if item.obj is not None and item.obj.owner_id == player.id]
        for item in owned_spells:
            self._capture_stack_copy_departure(item)
            self.state.stack.remove(item)

        # A stolen object's original controller can differ from its owner
        # (Bribery); retain that distinction instead of handing it to its owner.
        for obj in self.state.battlefield:
            end_control_effects(obj, lambda record: record["controller_id"] == player.id)
            if obj.control_change_until_owner_turn is not None and obj.control_change_until_owner_turn["player_id"] == player.id:
                obj.control_change_until_owner_turn = None
            if obj.control_change_while_source is not None and obj.control_change_while_source["player_id"] == player.id:
                obj.control_change_while_source = None
            if not any(record["duration"] == "end_of_turn" for record in obj.control_effects):
                obj.control_change_until_eot = None
        for item in self.state.stack:
            if end_control_effects(item, lambda record: record["controller_id"] == player.id) and item.obj is not None:
                end_control_effects(item.obj, lambda record: record["controller_id"] == player.id)
                item.obj.controller_id = item.controller_id
        # RULE 800.4a also ends control of another player, including waiting windows.
        self.state.turn_controls[:] = [window for window in self.state.turn_controls if window.controller_id != player.id]
        word = self.state.word_of_command
        if word is not None and word.get("controller_id") == player.id:
            self.state.word_of_command = None
        self.state.delayed_triggers[:] = [trigger for trigger in self.state.delayed_triggers if trigger.controller_id != player.id]
        self.pending_triggers[:] = [firing for firing in self.pending_triggers if firing[0].controller_id != player.id]
        # Removing an Aura or a source-bound grant can expose a prior controller.
        self._revert_source_bound_control()
        continuous.recompute(self.state)

        for item in list(self.state.stack):
            if item.controller_id == player.id and (item.obj is None or item.obj.is_token):
                self._capture_stack_copy_departure(item)
                self.state.stack.remove(item)
        # Everything still controlled by a departed player is exiled, including
        # cards that originally entered under that player's control (Bribery).
        for obj in list(self.state.battlefield):
            if self.state.player_by_id(obj.controller_id).has_lost:
                self.exile(obj)
        for item in list(self.state.stack):
            if self.state.player_by_id(item.controller_id).has_lost:
                self._capture_stack_copy_departure(item)
                self.state.stack.remove(item)
                if item.obj is not None:
                    self.exile(item.obj)

        continuous.recompute(self.state)
        if self.state.priority_player is player:
            index = self.state.players.index(player)
            count = len(self.state.players)
            self.state.priority_player_index = next(
                ((index + offset) % count for offset in range(1, count)
                 if not self.state.players[(index + offset) % count].has_lost), None)
        self.state.priority_passed.discard(player.id)
        # RULE 726.4/727.4: a departing active holder passes the designation
        # to the next living player, while their turn itself continues (800.4j).
        recipient = next(iter(self.state.living_players_apnap()), None)
        if self.state.monarch_id == player.id:
            self.state.monarch_id = None
            if recipient is not None:
                self.become_monarch(recipient)
        if self.state.initiative_id == player.id:
            self.state.initiative_id = None
            if recipient is not None:
                self.take_initiative(recipient)

    def player_wins(self, player: Player) -> None:
        """RULE 104.2: ``player`` wins the game outright (Jace, Wielder of
        Mysteries/Laboratory Maniac-shaped alternative win condition) —
        every other living player loses, the same "someone wins" case a
        solo/2-player match already reduces to via `_player_loses`. Fires
        no separate "won" event of its own today (no card needs one); the
        derived `GameState.game_over`/`winner_id` `_check_game_over` sets
        is the externally-visible signal, same as any other win/loss path.
        A solo (1-player) match has no "other player" to lose, so the
        win/game-over state is set directly instead.
        """
        if continuous.player_cant_win(self.state, player):
            return  # RULE 104.3b: "your opponents can't win the game" (Herald of Eternal Dawn)
        for other in list(self.state.living_players()):
            if other is not player:
                self._player_loses(other, "opponent_won")
        if len(self.state.players) == 1:
            self.state.game_over = True
            self.state.winner_id = player.id
        else:
            self._check_game_over()
    def _check_game_over(self) -> None:
        living = self.state.living_players()
        # RULE 104.2a: the last surviving player wins even through a cannot-win effect.
        if len(self.state.players) > 1 and len(living) <= 1:
            self.state.game_over = True
            self.state.winner_id = living[0].id if living else None
