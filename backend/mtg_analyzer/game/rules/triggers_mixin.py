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

import copy
import re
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
from .. import card_registry, combat, continuous, copy_mechanics, cost_referents, dungeons, face_down, variants
from ..combat import is_protected_from
from ..costs import DISCARD_HAND, ActivationCost, parse_activation_cost
from ..mana_abilities import restriction_predicate_for_cast
from ..effects.core import (
    _apply_effects_partitioned,
    AddCountersEffect,
    CompleteDungeonEffect,
    CopySpellEffect,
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
    HauntLinkedDeathEffect,
    ImpulsiveDrawEffect,
    IncreaseSpeedEffect,
    ProliferateEffect,
    PumpEffect,
    RadiationMillEffect,
    ReboundFreeCastWindowEffect,
    ReplacementEffect,
    ReturnFromGraveyardEffect,
    ReturnSelfFromGraveyardEffect,
    SiegeDefeatedEffect,
    StaticAbility,
    StaticEffect,
    SuspendUpkeepEffect,
    SuspendCastEffect,
    TakeInitiativeEffect,
    TriggeredAbility,
    UndyingPersistReturnEffect,
    WardEffect,
    WinConditionEffect,
)
from ..targeting import budgeted_target_options, TargetSpec, chooser_requirement_satisfiable, stamped_specs, collapse_groups, expand_counts, legal_targets
from .. import continuations
from ..effects.paradigm import collect_paradigm_triggers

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


def _has_suspend(obj: GameObject) -> bool:
    """RULE 702.62: whether ``obj`` carries Suspend, printed or granted
    (Delay's "if it doesn't have suspend, it gains suspend" —
    `GameObject.granted_suspend`). Shared by `_collect_suspend_triggers`
    below so either source is treated identically."""
    if getattr(obj, "granted_suspend", False):
        return True
    return ("suspend" in (getattr(obj, "parametric_keywords", None) or {})
            or "suspend" in (getattr(obj, "intrinsic_keywords", None) or set()))


def _creature_type_options(state: GameState, controller_id: Optional[str]) -> list[str]:
    """The creature-type choices to offer for a RULE 601.2b "as ~ enters,
    choose a creature type" pick.

    RAW technically lets a player name *any* creature type, including one no
    card in the game has — the vocabulary in `creature_types.CREATURE_SUBTYPES`.
    Offering every official type as a button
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




class _TapOfferFiring(tuple):
    """A queued ``(ability, event)`` firing that also carries the paid doublers
    (`TriggerDoublerEffect.tap_cost`) still to be offered to its controller — a plain tuple
    everywhere else, so every consumer of `pending_triggers` unpacks it unchanged."""

    def __new__(cls, firing: tuple, offers: list[tuple[GameObject, Any]]) -> "_TapOfferFiring":
        item = super().__new__(cls, firing)
        item.tap_offers = list(offers)
        return item


class TriggerCollectionMixin:
    """Trigger collection (per-firing built and inherent) and placement/ordering/mode/target interactive choices (RULE 603)."""

    def _queue_firing(
        self, ability: "TriggeredAbility", event: GameEvent, obj: Any, capture: bool = True
    ) -> None:
        """Queue ``ability``'s firing for placement — once, plus one extra copy per free
        doubler that applies (RULE 603.2d, Roaming Throne-shaped "if a triggered ability of
        another creature you control of the chosen type triggers, it triggers an additional
        time"). The extras are independent copies rather than a multiplier baked into the
        ability, since each copy is separately orderable/targetable (RULE 603.3b) once 2+ end
        up pending together.

        A *paid* doubler (`TriggerDoublerEffect.tap_cost`, The Fish Brewer) rides on the first
        copy as `_TapOfferFiring.tap_offers`; `_place_triggers` asks its controller how many
        to tap when that copy is placed.
        """
        from ..copy_event_state import capture_firing

        recipe_id = (capture_firing(self, ability, event)
                     if event.type in (EventType.SPELL_CAST, EventType.ACTIVATED_ABILITY,
                                       EventType.ABILITY_TRIGGERED, EventType.MANA_ABILITY_ACTIVATED,
                                       EventType.CAST_COST_PAID) else None)
        copies = 1 + continuous.trigger_doubler_bonus(
            self.state, obj, event=event, context=self.context
        )
        offers = continuous.trigger_doubler_tap_offers(
            self.state, obj, event=event, context=self.context
        )
        for index in range(copies):
            captured = (
                ability.capture_event(event, self.context)
                if capture and ability.capture_event else event
            )
            # RULE 610.3b: a source that leaves before placement is still the old source.
            captured = copy.copy(captured)
            captured.data = dict(captured.data)
            captured.data["source_zone_incarnation"] = getattr(obj, "zone_incarnation", None)
            # RULE 608.2h: a contextual quantity may name either side of a
            # damage event. Preserve those object visits before any prompt.
            visits = dict(captured.get("subject_zone_incarnations") or {})
            for field in ("instance_id", "source_id", "target_id"):
                subject = self.state.find_object(captured.get(field))
                if subject is not None:
                    visits[field] = (captured.get("zone_incarnation", subject.zone_incarnation)
                                     if field == "instance_id" else subject.zone_incarnation)
            captured.data["subject_zone_incarnations"] = visits
            if recipe_id is not None:
                captured.data["copiable_stack_id"] = recipe_id
            # RULE 715.2: mark the actual chapter ability that fired. Lore
            # placement by itself does not prove the Saga still has that ability.
            final_chapter = (event.type == EventType.SAGA_CHAPTER
                             and event.get("chapter") in ability.saga_chapters
                             and event.get("chapter") == _saga_final_chapter(obj.card))
            if final_chapter:
                captured.data["final_chapter"] = True
            firing_ability = ability
            controller_id = (obj.owner_id if getattr(obj, "zone", None) == Zone.EXILE
                             else getattr(obj, "controller_id", None))
            if controller_id is not None and controller_id != ability.controller_id:
                # RULE 603.3a: the source's controller at triggering time
                # owns this firing. Keep earlier queued firings independent
                # when control changes, rather than mutating the bound ability.
                firing_ability = copy.copy(ability)
                firing_ability.controller_id = controller_id
            firing: tuple = (firing_ability, captured)
            if index == 0 and offers:
                firing = _TapOfferFiring(firing, offers)
            self.pending_triggers.append(firing)
            # RULE 603.2 / 603.3: reserve this firing's identity now; its
            # modes and targets are announced only when it reaches the stack.
            shell = StackItem(kind="ability", controller_id=controller_id or self.state.active_player.id,
                              source=obj)
            captured.data["firing_stack_id"] = shell.stack_id
            self.state.fire_event(GameEvent(
                EventType.ABILITY_TRIGGERED, instance_id=getattr(obj, "instance_id", None),
                controller_id=controller_id, stack_id=shell.stack_id,
                ability_source_incarnation=getattr(obj, "zone_incarnation", None),
                # RULE 603.6a / 603.2: "a creature entering ... causes a triggered ability of that creature to trigger"
                # (Aboleth Spawn): the ability's own source is the permanent whose entry fired it.
                caused_by_own_entry=(event.type == EventType.ENTERS_BATTLEFIELD
                                     and event.get("instance_id") == getattr(obj, "instance_id", None)),
            ))
            if final_chapter:
                self._fire_final_saga_chapter(EventType.SAGA_FINAL_CHAPTER_TRIGGERED, captured, controller_id)

    def _fire_final_saga_chapter(self, event_type, chapter_event, controller_id):
        iid = chapter_event.get("instance_id")
        visit = chapter_event.get("source_zone_incarnation")
        saga = self.state.find_object(iid)
        if saga is None or saga.zone_incarnation != visit:
            saga = self.state.zone_visit_sources.get((iid, visit))
        if saga is not None:
            controller_id = saga.controller_id
        self.state.fire_event(GameEvent(
            event_type, instance_id=iid, zone_incarnation=visit,
            controller_id=controller_id, player_id=controller_id,
            chapter=chapter_event.get("chapter"),
        ))

    def _collect_triggers(self, event: GameEvent) -> None:
        if event.type == EventType.ENTERS_BATTLEFIELD:
            entering = self.state.find_object(event.get("instance_id"))
            host = self.state.find_object(getattr(entering, "attached_to", None)) if entering else None
            if host is not None:
                self._attachment_event(entering, host)
        if event.type == EventType.ENTERS_BATTLEFIELD:
            # RULE 603.6a: continuous effects apply before entry triggers
            # inspect the entrant (Maskwood Nexus changes its creature types).
            entrant = self.state.find_object(event.get("instance_id"))
            if entrant is not None and entrant in self.state.battlefield:
                continuous.recompute(self.state)
                event.data["subtypes"] = sorted(continuous.derived_subtype_words(entrant))
                event.data.setdefault("owner_id", entrant.owner_id)
        if event.type in (EventType.COUNTER, EventType.COUNTERS_PLACED):
            # RULE 613 / 603.2: newly placed counters may change types or
            # control before the placement's trigger conditions are checked.
            continuous.recompute(self.state)
            recipient = self.state.find_object(event.get('target_id'))
            if recipient is not None and recipient in self.state.permanents():
                event.data.update(
                    recipient_controller_id=recipient.controller_id,
                    recipient_is_creature=recipient.is_creature,
                    recipient_is_artifact=recipient.is_artifact,
                    recipient_is_planeswalker=recipient.is_planeswalker,
                )
        if continuous.trigger_suppressed(self.state, event):
            # RULE 603: "Creatures entering don't cause abilities to
            # trigger." (Tocatli Honor Guard/Hushwing Gryff/Torpor Orb) —
            # silences every triggered ability that would otherwise fire off
            # this event, including the entering creature's own, for as long
            # as the static is in play.
            return
        sources = self.state.permanents()
        exile_lookback = (event.type == EventType.EVENT_BATCH and event.get("batch_of") == EventType.EXILE)
        departed_exile_sources = set()
        if exile_lookback:
            # RULE 603.10a: mixed battlefield/graveyard departure heads also look back.
            live_ids = {obj.instance_id for obj in sources}
            for member in event.get("members", []):
                if member.get("from_zone") != "battlefield":
                    continue
                obj = self.state.zone_visit_sources.get((member.get("instance_id"), member.get("from_zone_incarnation")))
                if obj is not None and obj.instance_id not in live_ids and any(
                        getattr(effect, "exile_pool_lookback", False)
                        for ability in obj.triggered_abilities for effect in ability.effects):
                    sources.append(obj)
                    live_ids.add(obj.instance_id)
                    departed_exile_sources.add(obj.instance_id)
        lookback = {EventType.LEAVES_BATTLEFIELD, EventType.DIES, EventType.SACRIFICE}
        departure_sources = getattr(self.state, "_simultaneous_departure_sources", None)
        if (departure_sources is not None
                and (event.type in lookback or
                     (event.type == EventType.EVENT_BATCH and event.get("batch_of") in lookback))):
            sources = departure_sources
        for obj in sources:
            # RULE 613.7f: printed abilities are gone after an ability-removal
            # effect, but later layer-6 grants survive. Recompute has already
            # cleared grants preceding the removal.
            # Elesh Norn, Mother of Machines (MEC-40) — the opponent-scoped
            # sibling of the global check above, decided per candidate
            # object since it depends on *whose* ability would fire.
            if continuous.trigger_suppressed_for(self.state, event, obj.controller_id):
                continue
            # `granted_triggered_abilities` (RULE 613.7f — a layer-6 "X have
            # '<triggered ability>'" static grant, e.g. Dionus, Elvish
            # Archdruid) sits alongside the object's own intrinsic abilities;
            # both fire through the same check/place pipeline.
            for index, ability in enumerate(obj.triggered_abilities + obj.granted_triggered_abilities):
                if obj.instance_id in departed_exile_sources and not any(
                        getattr(effect, "exile_pool_lookback", False) for effect in ability.effects):
                    continue
                if obj.loses_all_abilities and index < len(obj.triggered_abilities):
                    continue
                if getattr(ability, "keyword_name", None) in obj.removed_keywords:
                    continue  # RULE 613.7: this printed instance was removed.
                if (getattr(ability, "functions_from_graveyard", False)
                        or getattr(ability, "functions_while_suspended", False)):
                    # RULE 113.6k: an ability that returns its own source from the graveyard
                    # functions only there (`_collect_graveyard_function_triggers`) -- a
                    # battlefield Eidolon/Radroach has nothing to return.
                    continue
                if event.type == EventType.STATE_CHECK:
                    # RULE 603.8: no repeat until prior firings have left the stack.
                    key = [obj.instance_id, obj.zone_incarnation, index]
                    occupied = any(e.get("state_trigger_key") == key for _, e in self.pending_triggers) or any(
                        (item.trigger_event or {}).get("state_trigger_key") == key for item in self.state.stack
                    )
                    if occupied:
                        continue
                    event = GameEvent(EventType.STATE_CHECK, state_trigger_key=key)
                if isinstance(ability, TriggeredAbility) and ability.check_trigger(
                    event, self.context
                ):
                    if ability.mana_ability:
                        # RULE 605.4: a *triggered mana ability* never uses
                        # the stack — it resolves right here, so its mana is
                        # in the pool in time for the payment that triggered
                        # it (Wild Growth, Kinnan). Queueing it would make
                        # the extra mana arrive a full stack resolution too
                        # late to spend, which is the entire point of both.
                        self._resolve_mana_trigger(ability, event)
                        continue
                    self._queue_firing(ability, event, obj)
        # RULE 114.4: an emblem's abilities function in the command zone —
        # scanned the same way as a permanent's, just off `Player.emblems`
        # instead of the battlefield (see `models/emblem.py`).
        for player in self.state.players:
            for emblem in player.emblems:
                for ability in emblem.triggered_abilities:
                    if ability.check_trigger(event, self.context):
                        self._queue_firing(ability, event, emblem)
        # RULE 901.7/902.4/904.9: likewise for the casual variants' own
        # command-zone cards — the face-up plane's planeswalk/chaos
        # abilities, a scheme's "when you set this scheme in motion", a
        # Vanguard avatar's own triggers.
        for source in variants.command_zone_ability_sources(self.state):
            for ability in getattr(source, "triggered_abilities", []):
                if isinstance(ability, TriggeredAbility) and ability.check_trigger(
                    event, self.context
                ):
                    captured = ability.capture_event(event, self.context) if ability.capture_event else event
                    self.pending_triggers.append((ability, captured))
        self._collect_inherent_triggers(event)
        self._collect_self_cast_triggers(event)
        self._collect_cipher_triggers(event)
        self._collect_self_hand_arrival_triggers(event)
        # RULE 113.6k: the card’s “becomes plotted” ability functions in exile.
        if event.type == EventType.BECOMES_PLOTTED:
            obj = self.state.find_object(event.get("instance_id"))
            if obj is not None and obj.zone == Zone.EXILE:
                for ability in obj.triggered_abilities:
                    if ability.check_trigger(event, self.context):
                        self._queue_firing(ability, event, obj)
        self._collect_replicate_triggers(event)
        self._collect_storm_triggers(event)
        self._collect_demonstrate_triggers(event)
        self._collect_cascade_triggers(event)
        self._collect_granted_ripple_triggers(event)
        self._collect_temporary_player_triggers(event)
        self._collect_turn_scoped_triggers(event)
        self._advance_turn_controls(event)
        self._collect_undying_persist_triggers(event)
        self._collect_graveyard_function_triggers(event)
        self._collect_cycled_triggers(event)
        self._collect_discarded_triggers(event)
        self._collect_suspend_triggers(event)
        self._collect_last_time_counter_triggers(event)
        collect_paradigm_triggers(self, event)  # RULE 702.192a: Paradigm cards in exile
    def _resolve_mana_trigger(self, ability: "TriggeredAbility", event: GameEvent) -> None:
        """Apply a triggered mana ability immediately (RULE 605.4).

        The stack-free counterpart of `_place_trigger`: no `StackItem`, no
        priority window, no targets (RULE 605.1a forbids a mana ability from
        targeting at all, so there is nothing to choose). The firing event is
        exposed as `GameContext.trigger_event` for the duration, exactly as a
        stack resolution would — Kinnan's "one mana of any type **that
        permanent** produced" and Wild Growth's "**its** controller" both
        read it — and restored afterward, since this can run inside another
        resolution.
        """
        from ..copy_event_state import notify_triggered

        recipe = StackItem(kind='ability', controller_id=ability.controller_id or ability.source.controller_id,
                           effects=[ability], source=ability.source, trigger_event=event,
                           description=ability.description)
        notify_triggered(self, recipe)
        outer = self.context.trigger_event
        self.context.trigger_event = event
        try:
            ability.apply(self.context)
        finally:
            self.context.trigger_event = outer
    def _collect_inherent_triggers(self, event: GameEvent) -> None:
        """RULE 726.2/727.2/729.1: the Monarch's, the Initiative's, and rad
        counters' triggered abilities "have no source" — they aren't
        attached to any permanent, so the object scan above can never find
        them. Built fresh here instead, each time a matching event fires:
        for monarch/initiative, since who currently holds either
        designation (and so who controls the ability) can change turn to
        turn; RULE 727.2's "venture into the dungeon" trigger isn't modeled
        (dungeons/RULE 309 aren't built yet — see `TakeInitiativeEffect`'s
        docstring). Rad counters differ in that the ability is always
        controlled by the active player rather than following a
        designation, so no lookup is needed beyond `state.active_player`.
        """
        if event.type == EventType.STEP_BEGIN and event.get("step") == "end":
            from ..effects.life_sacrifice import SacrificeSelfEffect

            for obj in self.state.permanents():
                if obj.granted_haste_sacrifice and not getattr(obj, "loses_all_abilities", False):
                    ability = TriggeredAbility(
                        trigger_event=EventType.STEP_BEGIN, source=obj, controller_id=obj.controller_id,
                        effects=[SacrificeSelfEffect(source=obj, require_source_incarnation=True)],
                        description=f"{obj.name}: im Endsegment opfern",
                    )
                    self._queue_firing(ability, event, obj)
        if event.type == EventType.ATTACKERS_DECLARED:
            from ..effects.core import PumpEffect
            amount = len(set(event.get("defending_player_ids") or []))
            for iid in event.get("attacker_ids") or []:
                attacker = self.state.find_object(iid)
                if attacker is not None and combat.has(attacker, "melee"):
                    ability = TriggeredAbility(
                        trigger_event=EventType.ATTACKERS_DECLARED,
                        effects=[PumpEffect(power=amount, toughness=amount, target_kind=None, source=attacker)],
                        controller_id=attacker.controller_id, source=attacker, description="Melee",
                    )
                    self.pending_triggers.append((ability, event))  # RULE 702.121
        monarch = self.state.player_by_id(self.state.monarch_id) if self.state.monarch_id else None
        if monarch is not None and not monarch.has_lost:
            # "At the beginning of the monarch's end step, that player draws
            # a card."
            if (
                event.type == EventType.STEP_BEGIN
                and event.get("step") == "end"
                and self.state.active_player.id == monarch.id
            ):
                ability = TriggeredAbility(
                    trigger_event=EventType.STEP_BEGIN,
                    effects=[DrawCardEffect(count=1, player=monarch)],
                    controller_id=monarch.id,
                    description="The monarch draws a card.",
                )
                self.pending_triggers.append((ability, event))
            # "Whenever a creature deals combat damage to the monarch, its
            # controller becomes the monarch."
            if (
                event.type == EventType.DAMAGE
                and event.get("combat")
                and event.get("is_player")
                and event.get("target_id") == monarch.id
            ):
                new_monarch_id = event.get("source_controller_id")
                if new_monarch_id and new_monarch_id != monarch.id:
                    ability = TriggeredAbility(
                        trigger_event=EventType.DAMAGE,
                        effects=[BecomeMonarchEffect(player=self.state.player_by_id(new_monarch_id))],
                        controller_id=new_monarch_id,
                        description="Whenever a creature deals combat damage to the monarch, its controller becomes the monarch.",
                    )
                    self.pending_triggers.append((ability, event))
        initiative = (
            self.state.player_by_id(self.state.initiative_id) if self.state.initiative_id else None
        )
        if initiative is not None and not initiative.has_lost:
            # RULE 727.2: "At the beginning of the upkeep of the player who
            # has the initiative, that player ventures into Undercity." —
            # RULE 701.49d's named variant, never a free choice of dungeon.
            if (
                event.type == EventType.STEP_BEGIN
                and event.get("step") == "upkeep"
                and self.state.active_player.id == initiative.id
            ):
                ability = TriggeredAbility(
                    trigger_event=EventType.STEP_BEGIN,
                    effects=[
                        VentureIntoTheDungeonEffect(
                            dungeon=dungeons.UNDERCITY, player=initiative
                        )
                    ],
                    controller_id=initiative.id,
                    description=(
                        "At the beginning of the upkeep of the player who has the "
                        "initiative, that player ventures into Undercity."
                    ),
                )
                self.pending_triggers.append((ability, event))
            # "Whenever one or more creatures a player controls deal combat
            # damage to the player who has the initiative, the controller of
            # those creatures takes the initiative." Simplified to one
            # trigger per damage event rather than batching every attacker
            # a single player controls into one firing — RULE 727.2's own
            # wording ("one or more creatures") makes that batching a
            # presentation detail, not a rules difference: either way only
            # one designation change results.
            if (
                event.type == EventType.DAMAGE
                and event.get("combat")
                and event.get("is_player")
                and event.get("target_id") == initiative.id
            ):
                new_holder_id = event.get("source_controller_id")
                if new_holder_id and new_holder_id != initiative.id:
                    ability = TriggeredAbility(
                        trigger_event=EventType.DAMAGE,
                        effects=[TakeInitiativeEffect(player=self.state.player_by_id(new_holder_id))],
                        controller_id=new_holder_id,
                        description=(
                            "Whenever one or more creatures a player controls deal combat "
                            "damage to the player who has the initiative, the controller of "
                            "those creatures takes the initiative."
                        ),
                    )
                    self.pending_triggers.append((ability, event))
        # RULE 729.1: "At the beginning of each player's precombat main
        # phase, if that player has one or more rad counters, that player
        # mills..." — "each player's precombat main phase" just means
        # whichever player's turn this is (there's exactly one precombat
        # main per turn, always the active player's, `game/phases.py`), not
        # an APNAP loop over every player. Controlled by the active player
        # (an explicit exception to RULE 113.8, unlike monarch/initiative
        # which follow whoever currently holds the designation).
        if event.type == EventType.STEP_BEGIN and event.get("step") == "main1":
            active = self.state.active_player
            if not active.has_lost and active.counters.get("rad", 0) > 0:
                ability = TriggeredAbility(
                    trigger_event=EventType.STEP_BEGIN,
                    effects=[RadiationMillEffect(player=active)],
                    controller_id=active.id,
                    description=(
                        "At the beginning of each player's precombat main phase, if that "
                        "player has one or more rad counters, that player mills a number of "
                        "cards equal to the number of rad counters they have. For each "
                        "nonland card milled this way, that player loses 1 life and removes "
                        "one rad counter from themselves."
                    ),
                )
                self.pending_triggers.append((ability, event))

        # RULE 727.2's third inherent ability: "Whenever a player takes the
        # initiative, that player ventures into Undercity." Keyed off the
        # `TOOK_INITIATIVE` event rather than the designation itself, so RULE
        # 727.5's re-take (same player, no new designation) still ventures.
        if event.type == EventType.TOOK_INITIATIVE:
            taker = self.state.player_by_id(event.get("player_id"))
            if taker is not None and not taker.has_lost:
                ability = TriggeredAbility(
                    trigger_event=EventType.TOOK_INITIATIVE,
                    effects=[
                        VentureIntoTheDungeonEffect(dungeon=dungeons.UNDERCITY, player=taker)
                    ],
                    controller_id=taker.id,
                    description=(
                        "Whenever a player takes the initiative, that player "
                        "ventures into Undercity."
                    ),
                )
                self.pending_triggers.append((ability, event))

        # PAR-28 / RULE 702.179d: the sourceless inherent ability every
        # player with 1+ speed has — "Whenever one or more opponents lose
        # life during your turn, if your speed is less than 4, your speed
        # increases by 1. This ability triggers only once each turn."
        # Controlled by the active player, following whoever's turn it is
        # (like the rad-counter ability above, not a designation).
        if event.type == EventType.LIFE_LOST:
            active = self.state.active_player
            loser_id = event.get("player_id")
            if (
                not active.has_lost
                and 1 <= int(getattr(active, "speed", 0) or 0) < 4
                and not active.speed_increased_this_turn
                and loser_id is not None
                and loser_id != active.id
                and self.state.player_by_id(loser_id) is not None
            ):
                active.speed_increased_this_turn = True
                ability = TriggeredAbility(
                    trigger_event=EventType.LIFE_LOST,
                    effects=[IncreaseSpeedEffect(player=active, amount=1)],
                    controller_id=active.id,
                    description=(
                        "Whenever one or more opponents lose life during your turn, if "
                        "your speed is less than 4, your speed increases by 1. This "
                        "ability triggers only once each turn."
                    ),
                )
                self.pending_triggers.append((ability, event))

        # RULE 309.4c: a room ability of a dungeon in someone's command zone.
        self._collect_dungeon_room_triggers(event)

        self._collect_ring_triggers(event)
    def _collect_ring_triggers(self, event: GameEvent) -> None:
        """RULE 701.51a: the Ring emblem's abilities 2–4, which trigger.

        Source-less like the monarch's and the initiative's above — the Ring
        emblem isn't a permanent, and (unlike a RULE 114 emblem) has no
        quoted card text to bind, so there is nothing for the per-permanent
        trigger scan to find. Built fresh here off live state instead, which
        also means each one automatically follows the *current* Ring-bearer
        rather than whichever creature was bearer when the ability was
        gained. Ability 1 is a static and lives in `game/continuous.py`
        (legendary) and `GameEngine.can_block` (the blocking restriction).
        """
        for player in self.state.players:
            level = int(getattr(player, "ring_level", 0) or 0)
            if level < 2 or player.has_lost:
                continue
            bearer = continuous.ring_bearer_of(self.state, player)
            if bearer is None:
                continue

            # 2: "Whenever your Ring-bearer attacks, draw a card, then
            # discard a card."
            if (
                event.type == EventType.ATTACKS
                and event.get("instance_id") == bearer.instance_id
            ):
                self.pending_triggers.append((
                    TriggeredAbility(
                        trigger_event=EventType.ATTACKS,
                        effects=[
                            DrawCardEffect(count=1, player=player),
                            DiscardEffect(count=1, player=player),
                        ],
                        controller_id=player.id,
                        description="Whenever your Ring-bearer attacks, draw a card, then discard a card.",
                    ),
                    event,
                ))

            # 3: "Whenever your Ring-bearer becomes blocked by a creature,
            # that creature's controller sacrifices it at end of combat."
            # BECOMES_BLOCKED fires once per attacker rather than once per
            # blocker (RULE 509.5), and every blocker is already assigned by
            # then, so one trigger carrying the whole set is equivalent to
            # the per-blocker firings the rules describe — the same batching
            # `_collect_inherent_triggers` justifies for the initiative.
            if (
                level >= 3
                and event.type == EventType.BECOMES_BLOCKED
                and event.get("instance_id") == bearer.instance_id
            ):
                blockers = [
                    obj for obj in self.state.battlefield
                    if obj.instance_id in bearer.blocked_by
                ]
                if blockers:
                    self.pending_triggers.append((
                        TriggeredAbility(
                            trigger_event=EventType.BECOMES_BLOCKED,
                            effects=[
                                SacrificeSpecificEffect(blockers, delay_step="end_combat")
                            ],
                            controller_id=player.id,
                            description=(
                                "Whenever your Ring-bearer becomes blocked by a creature, "
                                "that creature's controller sacrifices it at end of combat."
                            ),
                        ),
                        event,
                    ))

            # 4: "Whenever your Ring-bearer deals combat damage to a player,
            # each opponent loses 3 life."
            if (
                level >= 4
                and event.type == EventType.DAMAGE
                and event.get("combat")
                and event.get("is_player")
                and event.get("source_id") == bearer.instance_id
            ):
                self.pending_triggers.append((
                    TriggeredAbility(
                        trigger_event=EventType.DAMAGE,
                        # ``each_opponent`` is relative to the effect's own
                        # source's controller, so the Ring-bearer stands in
                        # as source — "your" opponents are exactly its
                        # controller's, which is what the emblem means.
                        effects=[
                            LoseLifeEffect(amount=3, selector="each_opponent", source=bearer)
                        ],
                        controller_id=player.id,
                        description=(
                            "Whenever your Ring-bearer deals combat damage to a player, "
                            "each opponent loses 3 life."
                        ),
                    ),
                    event,
                ))
    def _collect_temporary_player_triggers(self, event: GameEvent) -> None:
        """Re-fire and expire `GameState.temporary_player_triggers` (Nuka-
        Nuke Launcher's "until the end of defending player's next turn,
        that player gets rad counters whenever they cast a spell") — see
        `TemporaryPlayerTrigger`'s own docstring for the phase state
        machine this drives off `EventType.TURN_BEGIN`.
        """
        if not self.state.temporary_player_triggers:
            return
        remaining = []
        for trig in self.state.temporary_player_triggers:
            if trig.phase == "waiting":
                if (
                    event.type == EventType.TURN_BEGIN
                    and event.get("player_id") == trig.player_id
                    and int(event.get("turn", 0)) > trig.install_turn
                ):
                    trig.phase = "active"
                    trig.active_since_turn = int(event.get("turn", 0))
                remaining.append(trig)
                continue
            # phase == "active": the *next* TURN_BEGIN (anyone's) after their
            # own turn started means their turn just ended — drop it.
            if (
                event.type == EventType.TURN_BEGIN
                and trig.active_since_turn is not None
                and int(event.get("turn", 0)) > trig.active_since_turn
            ):
                continue
            # RULE 603.1: fires only when the event names this player.
            if event.type == trig.event_type and event.get("player_id") == trig.player_id:
                ability = TriggeredAbility(
                    trigger_event=trig.event_type,
                    effects=trig.effects,
                    controller_id=trig.player_id,
                    description=trig.description,
                )
                self.pending_triggers.append((ability, event))
            remaining.append(trig)
        self.state.temporary_player_triggers = remaining
    def _collect_turn_scoped_triggers(self, event: GameEvent) -> None:
        """RULE 603.7a: fire the triggered abilities a spell or ability created for the
        rest of the turn (`GameState.turn_scoped_triggers`, PAR-124) and drop the ones
        whose turn is over. A ``once`` entry is removed the moment it triggers."""
        entries = self.state.turn_scoped_triggers
        if not entries:
            return
        turn = self.state.internal_turn.number
        remaining = []
        for entry in entries:
            if entry.install_turn is not None and entry.install_turn != turn:
                continue
            if entry.until_next_turn_of is not None:
                player_id, created = entry.until_next_turn_of
                if turn != created and self.state.active_player.id == player_id:
                    continue  # RULE 611.2b: that player's next turn has begun.
            if entry.through_next_turn_of is not None:
                player_id, created, window = entry.through_next_turn_of
                if window is None and turn != created and self.state.active_player.id == player_id:
                    entry.through_next_turn_of[2] = window = turn  # RULE 611.2: that player's next turn has begun.
                if window is not None and turn != window:
                    continue  # ...and its cleanup has passed: "until the end of your next turn" is over.
            if entry.bound_zone is not None:
                # RULE 113.6 / 400.7: a granted off-battlefield ability
                # functions only during the visit that received the grant.
                bound = self.state.find_object(entry.bound_object_id)
                if (bound is None or bound.zone != entry.bound_zone
                        or bound.zone_incarnation != entry.bound_incarnation):
                    continue
            if entry.ends_when_object_moves:
                linked = self.state.find_object(entry.bound_object_id)
                if linked is None or linked.zone_incarnation != entry.bound_incarnation:
                    continue  # RULE 400.7: the chosen object is gone; the new one is not "that creature".
            controller_id = entry.ability.controller_id
            if controller_id is not None and not any(
                p.id == controller_id and not p.has_lost for p in self.state.players
            ):
                continue  # RULE 800.4a: a departed player's effects leave with them.
            if entry.dealt_damage_visits is not None and not (
                event.type == EventType.DIES
                and entry.dealt_damage_visits.get(event.get("instance_id"))
                == event.get("graveyard_incarnation", -1) - 1
            ):
                # RULE 603.7c / 400.7: only a creature the damage clause hit, in the same battlefield visit.
                remaining.append(entry)
                continue
            if entry.ability.check_trigger(event, self.context):
                if entry.bound_zone is not None:
                    self._queue_firing(entry.ability, event, bound)
                else:
                    self.pending_triggers.append((entry.ability, event))
                if entry.once:
                    continue
            if entry.bound_object_id is not None:
                bound = self.state.find_object(entry.bound_object_id)
                if bound is None or bound.zone_incarnation != entry.bound_incarnation:
                    continue  # RULE 400.7: this object's future event can no longer occur.
            remaining.append(entry)
        self.state.turn_scoped_triggers = remaining

    def _advance_turn_controls(self, event: GameEvent) -> None:
        """MEC-51 (RULE 724): run the `TURN_BEGIN` state machine for
        `GameState.turn_controls` — the twin of
        `_collect_temporary_player_triggers`' own phase machine.

        * ``"waiting"`` → ``"active"`` when the controlled player's own next
          turn begins (strictly *after* the turn the control was installed
          on — RULE 721.6: a control taken during that player's turn waits
          for their following one).
        * ``"active"`` entry dropped at the next `TURN_BEGIN` after
          ``active_since_turn`` — "the end of that player's turn".
        """
        controls = self.state.turn_controls
        if not controls:
            return
        if event.type == EventType.TURN_END:
            # Emrakul, the Promised End: "After that turn, that player takes
            # an extra turn." Queue it as the controlled turn *ends*, so it
            # is taken at the very next `begin_turn` (RULE 500.7) — right
            # after the controlled turn, before the normal rotation.
            ended_id = event.get("player_id")
            for tc in controls:
                if (
                    tc.phase == "active"
                    and tc.controlled_id == ended_id
                    and getattr(tc, "grant_extra_turn_after", False)
                    and tc.controlled_id not in self.state.extra_turns
                ):
                    self.state.extra_turns.insert(0, tc.controlled_id)
            return
        if event.type != EventType.TURN_BEGIN:
            return
        turn = int(event.get("turn", 0))
        begun_id = event.get("player_id")
        remaining: list = []
        for tc in controls:
            if tc.phase == "waiting":
                if begun_id == tc.controlled_id and turn > tc.install_turn:
                    tc.phase = "active"
                    tc.active_since_turn = turn
                remaining.append(tc)
                continue
            # phase == "active": expire once a later turn than the one it
            # became active on has begun.
            if tc.active_since_turn is not None and turn > tc.active_since_turn:
                continue
            remaining.append(tc)
        if len(remaining) != len(controls):
            self.state.turn_controls = remaining

    def _collect_undying_persist_triggers(self, event: GameEvent) -> None:
        """RULE 702.93 Undying / 702.79 Persist — "When this creature dies,
        if it had no ``<kind>`` counters on it, return it to the battlefield
        under its owner's control with a ``<kind>`` counter on it" (undying →
        ``+1/+1``, persist → ``-1/-1``).

        Collected here off the `combat._obj_keywords` union rather than
        synthesized at bind time in `effect_binder._KEYWORD_TRIGGERED_
        BUILDERS`, specifically so a *granted* undying/persist works too
        (Mikaeus, the Unhallowed; the hand-authored undying grant in
        `card_registry/graveyard.py`) — the ticket's own headline gap
        was that a granted "undying" did nothing, since a layer-6 grant
        lands in `granted_keywords`, never on the keyword-spec list the bind
        pass reads. A `loses_all_abilities` creature reports no keywords at
        all (`_obj_keywords`), so it correctly loses undying/persist too.

        Self-scoped: fired for the dying object's own keyword, at DIES time
        while it is still findable (RULE 603.6a look-back). The RULE 702.93a/
        702.79a "had no such counter" guard reads the pre-death snapshot off
        the event (``counters``) — the same RULE 603.10 last-known-
        information read a `has_counter_kind` DIES trigger uses.
        """
        if event.type != EventType.DIES:
            return
        if "creature" not in (event.get("object_types") or []):
            return
        dying_id = event.get("instance_id")
        dying_obj = self.state.find_object(dying_id) if dying_id is not None else None
        if dying_obj is None:
            return
        dying_counters = event.get("counters") or {}
        for keyword, counter_kind in (("undying", "+1/+1"), ("persist", "-1/-1")):
            if not combat.has(dying_obj, keyword):
                continue
            if dying_counters.get(counter_kind, 0) > 0:
                continue
            ability = TriggeredAbility(
                trigger_event=EventType.DIES,
                effects=[UndyingPersistReturnEffect(counter_kind=counter_kind, source=dying_obj)],
                controller_id=dying_obj.owner_id,
                source=dying_obj,
                description=f"{dying_obj.name}: {keyword}",
            )
            self.pending_triggers.append((ability, event))
    def _collect_graveyard_function_triggers(self, event: GameEvent) -> None:
        """RULE 113.6a (PAR-16): a triggered ability whose own effect body
        explicitly returns its source "from your graveyard" (`TriggeredAbility.
        functions_from_graveyard`, inferred by `effect_binder.bind_ability`)
        keeps functioning while that source sits in the graveyard — the
        Eidolon/Phoenix family ("Whenever you cast a multicolored spell, you
        may return this card from your graveyard to your hand." — Aurora
        Eidolon; "Whenever a Demon you control enters, return this card from
        your graveyard to your hand." — Blood Speaker; Infesting Radroach's
        MILL_CARD form). This scans the object's own already-bound `triggered_abilities` — the ordinary
        `check_trigger`/subject-condition machinery works unchanged for a
        graveyard-sitting source (a card's `controller_id` already defaults
        to its `owner_id` and never diverges without a control-change effect,
        which can't reach a graveyard card), so nothing per-firing needs to
        be rebuilt here, just fired from a different scan than
        `_collect_triggers`'s battlefield-only one.
        """
        for player in self.state.players:
            for obj in player.graveyard:
                if obj.loses_all_abilities:
                    continue  # RULE 613.1f: Yixlid Jailer stops these from triggering at all
                for ability in obj.triggered_abilities:
                    if not getattr(ability, "functions_from_graveyard", False):
                        continue
                    if isinstance(ability, TriggeredAbility) and ability.check_trigger(event, self.context):
                        self.pending_triggers.append((ability, event))

    def _collect_haunt_triggers(self, event: GameEvent) -> None:
        """RULE 702.55: an exiled haunter sees its linked creature die."""
        if event.type != EventType.DIES:
            return
        dying_id = event.get("instance_id")
        if dying_id is None:
            return
        for owner in self.state.players:
            for obj in owner.exile:
                if (getattr(obj, "haunting_instance_id", None) != dying_id
                        or obj.haunting_incarnation != event.get("graveyard_incarnation", -1) - 1):
                    continue
                for ability in obj.triggered_abilities:
                    if not isinstance(ability, TriggeredAbility):
                        continue
                    if ability.trigger_event != EventType.DIES:
                        continue
                    if not (ability.haunt_linked
                            or any(isinstance(effect, HauntLinkedDeathEffect) for effect in ability.effects)):
                        continue
                    self.pending_triggers.append((ability, event))
    def _collect_cycled_triggers(self, event: GameEvent) -> None:
        """RULE 702.29c: find the cycled card after its discard cost.

        Discard replacements may put it in exile instead of the graveyard.
        Only the cycled object gets this extra scan; other cycling payoffs
        function on the battlefield and are collected by the ordinary scan.
        """
        if event.type != EventType.CYCLED:
            return
        obj = self.state.find_object(event.get("instance_id"))
        if obj is None or obj in self.state.permanents():
            return
        for ability in obj.triggered_abilities:
            if getattr(ability, "trigger_event", None) != EventType.CYCLED:
                continue
            if isinstance(ability, TriggeredAbility) and ability.check_trigger(event, self.context):
                self.pending_triggers.append((ability, event))

    def _collect_discarded_triggers(self, event: GameEvent) -> None:
        """RULE 603.1/701.8: "When a spell or ability an opponent controls
        causes you to discard this card, `<effect>`." (MEC-101 — Pure
        Intentions, Guerrilla Tactics, Mangara's Blessing and the rest of the
        "caused discard" cycle) — a self-subject trigger that has to fire off
        its *own* discard, so `_collect_triggers`'s main loop (`state.
        permanents()`, battlefield-only) can never see it: by the time
        `DISCARD_CARD` fires, `RulesEngine.discard`/`discard_specific` has
        already moved the card into its owner's graveyard (unlike Cycling's
        own graveyard-residence, this one wasn't put there *by* the ability;
        the ability just has to still be watching once it lands there).
        Scoped the same bare-event-identity way `_collect_cycled_triggers`
        just above is: no real card prints a `DISCARD_CARD`-watching ability
        anywhere but on the discarded card's own self-subject "this card"/
        "~", so the event type alone is enough — `check_trigger`'s own
        subject condition (an exact `instance_id` match) already guarantees
        this only ever fires for the card that was actually just discarded,
        never a bystander sitting in the same graveyard.

        Skips any ability `TriggeredAbility.functions_from_graveyard` already
        flagged (RULE 113.6a/PAR-16, `_collect_graveyard_function_triggers`
        just above) — Pure Intentions' own second ability's inner body *is* a
        "return this card from your graveyard" effect (wrapped in a delayed
        trigger), so `binding.core`'s inference already marks it, and both
        scans would otherwise queue the same firing twice.
        """
        if event.type != EventType.DISCARD_CARD:
            return
        for player in self.state.players:
            for obj in player.graveyard:
                for ability in obj.triggered_abilities:
                    if getattr(ability, "trigger_event", None) != EventType.DISCARD_CARD:
                        continue
                    if (getattr(ability, "functions_from_graveyard", False)
                        or getattr(ability, "functions_while_suspended", False)):
                        continue
                    if isinstance(ability, TriggeredAbility) and ability.check_trigger(event, self.context):
                        self.pending_triggers.append((ability, event))

    def _collect_self_cast_triggers(self, event: GameEvent) -> None:
        """RULE 601.2i/603.2: "When you cast this spell, `<effect>`."
        (Kozilek, Butcher of Truth's "draw four cards", the Eldrazi titan
        template) — a triggered ability that belongs to the spell *itself*,
        which is only ever on the stack, never the battlefield, at the
        moment `SPELL_CAST` fires for it (`RulesEngine.cast_spell` sets
        ``obj.zone = Zone.STACK`` before firing the event). `_collect_
        triggers`'s main loop (`state.permanents()`) is battlefield-only —
        the same "no permanent to hang an ability off, or in this case the
        wrong zone to be found in" reason `_collect_cycled_triggers`/
        `_collect_suspend_triggers` each scan a dedicated zone instead of
        relying on it.

        Narrowly scoped to the exact object `SPELL_CAST` names (`GameState.
        find_object` — spans every zone including the stack) rather than
        widening the main loop to include stack objects generally: a
        ``{"subject": "self"}`` condition already matches purely by
        `instance_id` (`effect_binder._subject_condition`), so this only
        needs to *find* the right object, not re-derive any scoping logic.

        Only abilities carrying `TriggeredAbility.functions_from_stack`
        are checked here — *not* every `SPELL_CAST`-watching ability the
        object happens to carry. Without that filter, a permanent with an
        ordinary "whenever **you** cast a spell" static (Crypt Ghast's own
        Extort) would wrongly fire off *its own* casting: at the moment
        `SPELL_CAST` fires, Crypt Ghast is still a spell on the stack, not
        yet a permanent, so Extort shouldn't function at all (RULE 113.6a
        — a permanent's ability functions from the battlefield only,
        absent an explicit "functions from Y" reminder) — but a bare
        ``{"subject": "you"}`` condition can't tell "this object casting
        itself" apart from "this object's controller casting anything
        else," since both compare the same `player_id`/`controller_id`
        pair. `functions_from_stack` is inferred at bind time purely from
        the trigger's own shape (`effect_binder.bind_ability`), so only a
        genuine "self" subject on a `SPELL_CAST` event ever qualifies.
        """
        if event.type not in (EventType.SPELL_CAST, EventType.CAST_COST_PAID):
            return
        instance_id = event.get("instance_id")
        if instance_id is None:
            return
        obj = self.state.find_object(instance_id)
        if obj is None:
            return
        for ability in obj.triggered_abilities + obj.granted_triggered_abilities:
            if not getattr(ability, "functions_from_stack", False):
                continue
            if isinstance(ability, TriggeredAbility) and ability.check_trigger(event, self.context):
                # RULE 603.2d: a spell's own cast trigger (cascade, storm) can be doubled too.
                self._queue_firing(ability, event, obj, capture=False)
    def _collect_self_hand_arrival_triggers(self, event: GameEvent) -> None:
        """RULE 113.6k: self hand-arrival abilities function in the destination zone."""
        if event.type != EventType.RETURNED_TO_HAND:
            return
        obj = self.state.find_object(event.get("instance_id"))
        if obj is None or obj.zone != Zone.HAND:
            return
        for ability in obj.triggered_abilities:
            if (getattr(ability, "functions_from_hand", False)
                    and ability.check_trigger(event, self.context)):
                self._queue_firing(ability, event, obj, capture=False)

    def _collect_cipher_triggers(self, event: GameEvent) -> None:
        if event.type != EventType.DAMAGE or not event.get("is_player") or not event.get("combat"):
            return
        source = self.state.find_object(event.get("source_id"))
        if source is None or source.zone != Zone.BATTLEFIELD or source.loses_all_abilities:
            return
        source_visit = (source.instance_id, source.zone_incarnation)
        from ..effects.cipher import CopyEncodedCardEffect

        for player in self.state.players:
            for card in player.exile:
                if card.cipher_encoded_on == source_visit:
                    ability = TriggeredAbility(
                        EventType.DAMAGE, [CopyEncodedCardEffect(card, source)],
                        source=source, controller_id=event.get("source_controller_id"),
                        description=f"{card.name}: Cipher",
                    )
                    self._queue_firing(ability, event, source)

    def _collect_replicate_triggers(self, event: GameEvent) -> None:
        # RULE 702.56a/b: each paid instance triggers separately; copies aren't casts.
        if event.type != EventType.SPELL_CAST:
            return
        obj = self.state.find_object(event.get("instance_id"))
        if obj is None or obj.zone != Zone.STACK:
            return
        for count in getattr(obj, "_replicate_counts", ()):
            if count == 0:
                continue
            ability = TriggeredAbility(
                EventType.SPELL_CAST,
                [CopySpellEffect(count=count, source=obj,
                                 spell_from_trigger_event="instance_id", choose_new_targets=True)],
                source=obj, controller_id=obj.controller_id, description=f"{obj.name}: Replicate",
            )
            self._queue_firing(ability, event, obj, capture=False)

    def _collect_storm_triggers(self, event: GameEvent) -> None:
        """RULE 702.40: snapshot previous casts and queue each instance of storm.

        Spell copies are not casts. Grants are checked when the spell is cast,
        and the resulting trigger belongs to that spell, surviving removal of
        the granting permanent before the trigger resolves.
        """
        if event.type != EventType.SPELL_CAST:
            return
        obj = self.state.find_object(event.get("instance_id"))
        if obj is None or obj.zone != Zone.STACK:
            return
        instances = int(combat.has(obj, "storm"))
        instances += continuous.granted_cast_keyword_instances(self.state, obj, event, "storm")
        previous_casts = sum(e.type == EventType.SPELL_CAST for e in self.state.events_this_turn()) - 1
        for _ in range(instances):
            ability = TriggeredAbility(
                EventType.SPELL_CAST,
                [CopySpellEffect(count=max(0, previous_casts), source=obj,
                                 spell_from_trigger_event="instance_id", choose_new_targets=True)],
                source=obj, controller_id=obj.controller_id, description=f"{obj.name}: Storm",
            )
            self._queue_firing(ability, event, obj, capture=False)
        # RULE 702.69a Gravestorm: "copy it for each permanent that was put into a graveyard from the battlefield this
        # turn" (a DIES event is that move for any permanent, tokens included); RULE 702.69b: each instance triggers
        # separately.
        graveyard_instances = combat.keyword_instances(obj, "gravestorm")
        if graveyard_instances:
            fallen = sum(e.type == EventType.DIES for e in self.state.events_this_turn())
            for _ in range(graveyard_instances):
                ability = TriggeredAbility(
                    EventType.SPELL_CAST,
                    [CopySpellEffect(count=fallen, source=obj,
                                     spell_from_trigger_event="instance_id", choose_new_targets=True)],
                    source=obj, controller_id=obj.controller_id, description=f"{obj.name}: Gravestorm",
                )
                self._queue_firing(ability, event, obj, capture=False)

    def _collect_demonstrate_triggers(self, event: GameEvent) -> None:
        """RULE 702.144a: "When you cast this spell, you may copy it. If you do, choose an opponent to
        also copy it." The trigger belongs to the spell (like Storm's), so it survives anything
        happening to other permanents before it resolves; the "you may" is an ``optional`` node.
        """
        if event.type != EventType.SPELL_CAST:
            return
        obj = self.state.find_object(event.get("instance_id"))
        if obj is None or obj.zone != Zone.STACK:
            return
        from ..effects.composition import OptionalEffect

        # RULE 702.144a + 113.2c: each instance, printed or granted ("creature spells you cast have demonstrate"), triggers.
        instances = int(combat.has(obj, "demonstrate"))
        instances += continuous.granted_cast_keyword_instances(self.state, obj, event, "demonstrate")
        for _ in range(instances):
            ability = TriggeredAbility(
                EventType.SPELL_CAST,
                [OptionalEffect(
                    effects=[{"type": "demonstrate_copy", "params": {}}],
                    prompt="Demonstrate: Zauberspruch kopieren?", source=obj,
                )],
                source=obj, controller_id=obj.controller_id, description=f"{obj.name}: Demonstrate",
            )
            self._queue_firing(ability, event, obj, capture=False)

    def _collect_granted_ripple_triggers(self, event: GameEvent) -> None:
        """RULE 702.60a: "When you cast this spell, you may reveal the top N cards of your library ..." for a ripple
        that "spells you cast have ripple N" grants (Thrumming Stone); a printed ripple binds its own trigger
        (`binding._kw_ripple`). Each instance is its own trigger (RULE 702.60b), and it belongs to the spell, like storm's."""
        if event.type != EventType.SPELL_CAST:
            return
        obj = self.state.find_object(event.get("instance_id"))
        if obj is None or obj.zone != Zone.STACK:
            return
        from .. import spell_class
        from ..effects.keyword_mechanics import RippleEffect

        for amount in spell_class.keyword_grant_amounts(self.state, obj, "ripple", cast=event):
            ability = TriggeredAbility(
                EventType.SPELL_CAST, [RippleEffect(obj, amount)],
                source=obj, controller_id=obj.controller_id, description=f"{obj.name}: Ripple {amount}",
            )
            self._queue_firing(ability, event, obj, capture=False)

    def _collect_cascade_triggers(self, event: GameEvent) -> None:
        """RULE 702.85a: "When you cast this spell, …" — one trigger per instance of cascade (RULE 702.85c).

        Printed instances ("Cascade, cascade", `combat.keyword_instances`) and "spells you cast have
        cascade" grants (`continuous.granted_cast_keyword_instances`) add up, the same way storm's do.
        """
        if event.type != EventType.SPELL_CAST:
            return
        obj = self.state.find_object(event.get("instance_id"))
        if obj is None or obj.zone != Zone.STACK:
            return
        from ..effects.library import CascadeEffect

        instances = combat.keyword_instances(obj, "cascade")
        instances += continuous.granted_cast_keyword_instances(self.state, obj, event, "cascade")
        grants = self.state.next_spell_cascade_grants
        instances += sum(g["player_id"] == obj.controller_id and g["turn"] == self.state.internal_turn.number
                         for g in grants)
        self.state.next_spell_cascade_grants = [g for g in grants
            if g["turn"] == self.state.internal_turn.number and g["player_id"] != obj.controller_id]
        for _ in range(instances):
            ability = TriggeredAbility(
                EventType.SPELL_CAST,
                [CascadeEffect(mana_value=event.get("mana_value", 0),
                               player=self.state.player_by_id(event.get("player_id")), source=obj)],
                source=obj, controller_id=obj.controller_id, description=f"{obj.name}: Cascade",
            )
            self._queue_firing(ability, event, obj, capture=False)

    def _collect_suspend_triggers(self, event: GameEvent) -> None:
        """RULE 702.62a: Suspend's 2nd/3rd abilities "function in the exile
        zone" — a suspended card is never a permanent, so `_collect_
        triggers`'s main loop (`state.permanents()`) can never see it, the
        same reason `_collect_cycled_triggers`/`_collect_graveyard_function_
        triggers` scan a dedicated zone instead. Built fresh each owner's
        upkeep off live suspended state (zone + `_has_suspend` + a time
        counter, RULE 702.62b's own definition) rather than a bound
        `TriggeredAbility`, the same "no permanent to hang an ability off"
        shape `_collect_inherent_triggers` uses for Monarch/Initiative —
        necessary here regardless of Delay, since Suspend can be *granted*
        mid-game with nothing printed on the card to bind at load time.
        """
        upkeep = event.type == EventType.STEP_BEGIN and event.get("step") == "upkeep"
        active_id = self.state.active_player.id if upkeep else None
        for player in self.state.players:
            for obj in list(player.exile):
                if not _has_suspend(obj) or obj.counters.get("time", 0) <= 0:
                    continue
                # RULE 113.6k: a suspended card's own printed abilities watch every event, not only the upkeep.
                for printed in obj.triggered_abilities:
                    if (getattr(printed, "functions_while_suspended", False)
                            and printed.check_trigger(event, self.context)):
                        self._queue_firing(printed, event, obj)
                if not upkeep or obj.owner_id != active_id:
                    continue
                ability = TriggeredAbility(
                    trigger_event=EventType.STEP_BEGIN,
                    effects=[SuspendUpkeepEffect(source=obj)],
                    controller_id=obj.owner_id,
                    source=obj,
                    description=(
                        "At the beginning of your upkeep, remove a time "
                        "counter from this card. When the last is removed, "
                        "you may cast it without paying its mana cost."
                    ),
                )
                self._queue_firing(ability, event, obj)
    def _collect_last_time_counter_triggers(self, event: GameEvent) -> None:
        """RULE 702.62a: "When the last time counter is removed from this card
        while it's exiled, …" (Riftmarked Knight, Veiling Oddity) — a trigger
        of the *exiled card itself*, which `_collect_triggers`'s battlefield
        scan can't see. `EventType.LAST_TIME_COUNTER_REMOVED` carries the
        card's ``instance_id`` (`RulesEngine.remove_suspend_time_counter`), so
        this looks the card up directly, exactly like
        `_collect_self_cast_triggers` does for a spell on the stack."""
        if event.type not in (EventType.LAST_TIME_COUNTER_REMOVED, EventType.COUNTER_REMOVED):
            return
        obj = self.state.find_object(event.get("instance_id"))
        if (obj is None or obj.zone != Zone.EXILE or event.get("zone") != Zone.EXILE.value
                or event.get("zone_incarnation") != obj.zone_incarnation):
            return
        for ability in obj.triggered_abilities + obj.granted_triggered_abilities:
            if (isinstance(ability, TriggeredAbility)
                    and ability.trigger_event == event.type
                    and ability.check_trigger(event, self.context)):
                self._queue_firing(ability, event, obj)
        if event.type == EventType.LAST_TIME_COUNTER_REMOVED and _has_suspend(obj):
            ability = TriggeredAbility(
                trigger_event=event.type, effects=[SuspendCastEffect(source=obj)],
                controller_id=obj.owner_id, source=obj,
                description="Suspend: you may cast this card without paying its mana cost.",
            )
            self._queue_firing(ability, event, obj)
    def put_triggers_on_stack(self) -> int:
        """Move fired triggers onto the stack (RULE 603.3). Returns count.

        Active player's triggers are placed first so they resolve last
        (RULE 603.3b APNAP ordering). When `state.interactive_ordering` is on
        and the active player has two or more simultaneous triggers, they
        choose the intra-player order via a `pending_choice` (RULE 603.3b)
        instead of a deterministic placement.
        """
        if self.state.player_loss_batch or self.state.turn_based_draws:
            return 0  # RULE 117.5: finish all loss replacements before triggers.
        if not self.pending_triggers:
            return 0
        active_id = self.state.active_player.id
        mine = [t for t in self.pending_triggers if t[0].controller_id == active_id]
        rest = [t for t in self.pending_triggers if t[0].controller_id != active_id]

        if self.state.interactive_ordering and len(mine) >= 2 and not self.state.pending_choice:
            # Defer to the player: stash the sets and open the ordering choice.
            self._ordering_active = mine
            self._ordering_rest = rest
            self.pending_triggers.clear()
            self.open_choice(self._trigger_order_choice())
            return 0

        count = len(self.pending_triggers)
        self.pending_triggers.clear()
        self._place_triggers(mine + rest)  # active first (bottom of stack)
        return count
    @staticmethod
    def _trigger_target_specs(effects: list[Any]) -> list[TargetSpec]:
        """Every targeting effect's requirement in ``effects``, in order
        (RULE 115.1).

        One `TargetSpec` per targeting effect — `_place_or_pause_trigger`
        gathers one target per spec (via `_continue_trigger_multi_target`
        for the 2+ case, `StackItem.target_groups`-partitioned so each
        effect resolves against its own target, not a shared list). Takes a
        raw effects list rather than an ability, since a modal trigger's
        *chosen mode* — not the ability's own (possibly empty) ``effects``
        — is what actually needs a target; RULE 700.2's mode choice is made
        first (see `_place_triggers`), before this ever runs on the mode's
        effects.
        """
        specs: list[TargetSpec] = []
        for effect in effects:
            # `target_specs` (not ``target_spec``) so a single effect that
            # genuinely needs two differently-typed targets — "attach target
            # Equipment you control to target creature you control" — is
            # gathered as two requirements (`GameEffect.extra_target_specs`).
            specs.extend(stamped_specs(effect, polarity=False, ability_source=True))
        return specs
    def _trigger_controller_id(
        self, ability: "TriggeredAbility", event: Optional[GameEvent]
    ) -> str:
        """Which player chooses this firing's target(s)/mode/"you may" —
        ordinarily ``ability.controller_id`` (this ability's own source's
        controller), but for a group-subject trigger built with
        `TriggeredAbility.controller_from_trigger_event` (PAR-30 — Confusion
        in the Ranks' "**its** controller chooses target permanent…") it's
        the firing event's own subject controller instead, since the two can
        genuinely differ: the ability's static source triggers off *any*
        artifact/creature/enchantment entering, not just its controller's
        own. Falls back to the ordinary path if the event carries no
        ``controller_id`` (a player-only event, or no event at all)."""
        if ability.controller_from_trigger_event and event is not None:
            event_controller = event.get("controller_id")
            if event_controller is not None:
                return event_controller
        return ability.controller_id or self.state.active_player.id
    def _place_triggers(self, queue: list[tuple["TriggeredAbility", GameEvent]]) -> None:
        """Place queued triggers (RULE 603.3), pausing on one that's modal
        (RULE 700.2 — the mode is chosen first, before any target/"you may"
        choice its own effects might still need), needs a target, or is a
        "you may" with nothing to target, instead of just resolving/skipping
        it blind (RULE 115/603.3c/603.5).

        A mandatory, non-modal trigger with no targeting effect is placed
        immediately (unaffected — the overwhelming common case). One that's
        modal, targets, or is optional, opens a `pending_choice`:
        `_resume_trigger_mode`/`_resume_trigger_target` places
        it (or not, if declined) and resumes this same queue. A *required*
        target with no legal option at all doesn't go on the stack (RULE
        603.3c) — dropped, not placed.

        A trigger chosen via the (opt-in, off-by-default) RULE 603.3b
        interactive-ordering choice (`_resume_order_triggers`) is
        placed through this same method — as a one-item ``queue`` — so it
        pauses for its own mode/target/"you may" choice exactly like the
        deterministic path; `_maybe_continue_ordering` (called once this
        method's ``queue`` drains without pausing) is what resumes the
        ordering flow for whatever's still unordered afterward.
        """
        if (self.state.pending_choice or {}).get("kind") == "trigger_damage_division":
            self._pending_trigger_queue = queue + self._pending_trigger_queue
            # open_choice captured the frame before the target picker handed
            # back its remaining queue. Keep clone/undo's copy current too.
            if self.state.pending_trigger_frame is not None:
                self.state.pending_trigger_frame["_pending_trigger_queue"] = self._pending_trigger_queue
            return
        while queue:
            if self._opponent_target_pending():
                # MEC-118: an opponent is still picking the previous trigger's target; the choice resumes this queue.
                self._opponent_resume_queue = queue + self._opponent_resume_queue
                return
            firing = queue.pop(0)
            ability, event = firing
            if getattr(ability, "action_key", None) is not None and ability.action_used_this_turn(self.context):
                # PAR-135: "Do this only once each turn" — already done; offering it again would only
                # ask a question whose answer can no longer do anything.
                continue
            if getattr(firing, "tap_offers", None) and self._open_doubler_tap_offer(firing, queue):
                return
            if getattr(ability, "reflexive", False):
                # RULE 603.3d "that permanent/spell": the target is the object
                # that fired ``event``, not a chosen one — bake it in and
                # place directly (no `trigger_target` choice). A vanished
                # object (spell already off the stack) drops the trigger
                # (RULE 603.3c), same as a required target with no legal pick.
                obj = self.state.find_object(event.get("instance_id"))
                if obj is None:
                    continue
                if ability.optional:
                    # RULE 603.5 (Perplexing Chimera — "you may exchange
                    # control of this creature and **that spell**."): still a
                    # real "do it or don't" even though the target is fixed,
                    # not chosen — the same `trigger_target` "do"/"decline"
                    # UI a targetless "you may" uses, just carrying the
                    # already-resolved object across the pause instead of
                    # nothing.
                    self._pending_trigger_ability = ability
                    self._pending_trigger_queue = queue
                    self._pending_trigger_event = event
                    self._pending_trigger_reflexive_target = obj
                    self.open_choice(self._trigger_may_choice(ability, event=event))
                    return
                self._place_trigger(ability, targets=[obj], event=event)
                continue
            if ability.modes:
                if self._trigger_modes_exhaustible(ability):
                    key = (str(getattr(getattr(ability, "source", None), "instance_id", "")), id(ability))
                    if len(self._trigger_exhausted_modes(ability, key)) >= len(ability.modes):
                        # RULE 603.3c analogue: this firing has no legal
                        # mandatory mode, so no trigger object is created.
                        continue
                self._pending_trigger_ability = ability
                self._pending_trigger_queue = queue
                self._pending_trigger_event = event
                self.open_choice(self._trigger_mode_choice(ability))
                if getattr(ability, "modes_random", False):
                    # "choose one at random": the engine answers its own mode prompt.
                    self.resolve_choice(str(self.random_choice(list(range(len(ability.modes))))))
                return
            if not self._place_or_pause_trigger(ability, ability.effects, queue, event=event):
                return
        if self._opponent_target_pending():
            self._opponent_resume_queue = queue + self._opponent_resume_queue
            return
        self._maybe_continue_ordering()
    def _open_doubler_tap_offer(self, firing: "_TapOfferFiring", queue: list[Any]) -> bool:
        """RULE 603.2d: ask the controller how many permanents to tap for the next paid
        doubler (`TriggerDoublerEffect.tap_cost`) on ``firing`` — one extra copy of the
        trigger per permanent tapped. Returns ``True`` when a `trigger_doubler_tap` choice
        is now open (the caller must stop; `_resume_trigger_doubler_tap` re-enters
        `_place_triggers`); an offer with nothing left to tap is dropped and the next tried."""
        while firing.tap_offers:
            holder, effect = firing.tap_offers[0]
            if continuous.doubler_tap_candidates(self.state, holder, effect):
                self._pending_doubler_tap = {
                    "firing": firing, "queue": queue, "holder": holder, "effect": effect, "picked": [],
                }
                self.open_choice(self._doubler_tap_choice())
                return True
            firing.tap_offers.pop(0)
        return False

    def _doubler_tap_choice(self) -> dict[str, Any]:
        """The serializable `trigger_doubler_tap` `pending_choice`: one option per permanent
        still untapped and eligible, plus "done" once the player has tapped enough."""
        pending = self._pending_doubler_tap
        holder, effect = pending["holder"], pending["effect"]
        picked = pending["picked"]
        options = [
            {"id": str(o.instance_id), "label": o.name, "instance_id": o.instance_id}
            for o in continuous.doubler_tap_candidates(self.state, holder, effect)
            if o not in picked
        ]
        options.append({"id": "decline", "label": "Fertig"})
        return {
            "kind": "trigger_doubler_tap",
            "player_id": holder.controller_id,
            "source_id": holder.instance_id,
            "prompt": (
                f"{holder.name}: Tappe beliebig viele Permanents – jedes lässt die "
                f"Fähigkeit ein weiteres Mal auslösen (getappt: {len(picked)})"
            ),
            "options": options,
        }

    @continuations.choice("trigger_doubler_tap", answer=continuations.ANSWER_STR, rule="603.2d")
    def _resume_trigger_doubler_tap(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a `trigger_doubler_tap` choice: add the picked permanent and re-ask while any
        remain, or (on "done"/decline) tap everything picked and place the trigger once plus one
        extra copy per permanent tapped (RULE 603.2d, The Fish Brewer)."""
        pending = self._pending_doubler_tap
        if pending is None:
            return
        picked: list[Any] = pending["picked"]
        if answer is not None and answer != "decline":
            chosen = self._resolve_choice_option(choice["options"], str(answer))
            if chosen is None or chosen in picked:
                raise ValueError(f"{answer} is not a legal choice")
            picked.append(chosen)
            left = continuous.doubler_tap_candidates(self.state, pending["holder"], pending["effect"])
            if any(o not in picked for o in left):
                self.open_choice(self._doubler_tap_choice())
                return
        self._pending_doubler_tap = None
        for permanent in picked:
            self.set_tapped(permanent, True)
        firing = pending["firing"]
        firing.tap_offers.pop(0)
        ability, event = firing
        extra = [(ability, event)] * len(picked)
        # the original re-enters first: any further paid doubler is offered before it is placed
        self._place_triggers([firing, *extra, *pending["queue"]])

    def _place_or_pause_trigger(
        self,
        ability: "TriggeredAbility",
        effects: list[Any],
        queue: list[tuple["TriggeredAbility", GameEvent]],
        event: Optional[GameEvent] = None,
    ) -> bool:
        """Place or pause ``ability`` (`_place_or_pause_trigger_bound`), with the referents its antecedent recorded
        readable while its targets are announced -- MEC-172 / RULE 603.3d + 608.2h: a reflexive trigger's target bound
        ("mana value less than or equal to the discarded card's mana value") is measured as it goes on the stack."""
        with cost_referents.bound_to_resolution(ability.source, getattr(ability, "cost_stamps", None)):
            return self._place_or_pause_trigger_bound(ability, effects, queue, event)

    def _place_or_pause_trigger_bound(
        self,
        ability: "TriggeredAbility",
        effects: list[Any],
        queue: list[tuple["TriggeredAbility", GameEvent]],
        event: Optional[GameEvent] = None,
    ) -> bool:
        """Place ``ability`` using ``effects`` as its resolve-time effects if
        it can go on the stack immediately; otherwise open the matching
        `pending_choice` and return ``False`` (the caller must stop — the
        choice resolver re-enters `_place_triggers` on ``queue`` once
        answered). Returns ``True`` when the caller's loop may continue
        synchronously (placed, or dropped for lacking a legal required
        target).

        ``effects`` is ``ability.effects`` for an ordinary trigger, or a
        modal trigger's already-chosen mode's effects (`_trigger_mode_
        choice`/`_resume_trigger_mode`) — only in the latter case
        does the placed `StackItem` carry ``effects`` directly instead of
        the `TriggeredAbility` wrapper (`_place_trigger`'s
        ``effects_override``), since the ability's own fixed ``effects``
        (empty for a modal trigger) is never what should resolve.
        """
        from ..trigger_division import has_divisions, freeze_divisions, impossible_division
        if has_divisions(effects):
            continuous.recompute(self.state)
            effects = freeze_divisions(effects, self.state, event)
            if impossible_division(effects):
                return True  # RULE 603.3c / 601.2d: no legal positive division.
        specs = self._trigger_target_specs(effects)
        # RULE 601.2c: a requirement wanting N targets (a printed "up to two
        # target creatures", or a `count_selector` resolved against the board
        # right now — "up to **X**", "for each opponent") is gathered as N
        # consecutive single-target rounds by the multi-spec path below, then
        # collapsed back to one group per *original* spec at placement.
        # ``spans`` is that mapping; an all-ones ``spans`` means nothing was
        # expanded and every path below behaves exactly as it did before.
        specs, spans = expand_counts(
            specs,
            self.state,
            self._trigger_controller_id(ability, event),
            ability.source,
            event,
        )
        override = effects if effects is not ability.effects else None
        if not specs:
            if not ability.optional:
                self._place_trigger(ability, effects_override=override, event=event)
                return True
            # RULE 603.5: a "you may" with no target still needs a choice
            # of whether to do it at all.
            self._pending_trigger_ability = ability
            self._pending_trigger_effects = override
            self._pending_trigger_queue = queue
            self._pending_trigger_event = event
            self.open_choice(self._trigger_may_choice(ability, event=event))
            return False
        if len(specs) == 1 and specs[0].chooser:
            # MEC-118, RULE 603.3d / 601.2c: an opponent picks this trigger's target as it is put on the stack.
            # RULE 603.3c: with nobody able to pick a legal target the trigger is removed from the stack.
            if not chooser_requirement_satisfiable(
                self.state, self._trigger_controller_id(ability, event), specs[0], ability.source, event,
            ):
                return True
            self._place_trigger(ability, target_groups=[[]], effects_override=override, event=event)
            return True
        if len(specs) == 1:
            # The overwhelming common case — one targeting effect, unchanged
            # from before `target_groups` existed (a flat ``targets`` list
            # of exactly this one effect's picks).
            spec = specs[0]
            controller_id = self._trigger_controller_id(ability, event)
            options = legal_targets(self.state, controller_id, spec, source=ability.source, trigger_event=event)
            options = budgeted_target_options(self.state, spec, options)
            if not options:
                if spec.optional or spec.scoped_player_id is not None:
                    # RULE 115.1a: "up to one target" is satisfied by
                    # choosing *zero* targets, so an empty board doesn't
                    # stop the ability going on the stack — it resolves with
                    # nothing chosen. Gilded Drake depends on exactly this:
                    # with no opponent's creature to exchange with, the
                    # ability must still resolve in order to make it
                    # sacrifice itself. Only a *required* target the board
                    # can't supply drops the trigger (RULE 603.3c, below).
                    self._place_trigger(ability, effects_override=override, event=event)
                return True  # RULE 603.3c: no legal target — never placed
            self._pending_trigger_ability = ability
            self._pending_trigger_effects = override
            self._pending_trigger_queue = queue
            self._pending_trigger_event = event
            # RULE 115.1a: "up to one target" is its own, target-level
            # optionality (`spec.optional`) distinct from RULE 603.5's
            # whole-ability "you may" (`ability.optional`) — a mandatory
            # trigger can still decline *its own* "up to one" target. Bug
            # found while building Displacer Kitten (MEC-12): the "no legal
            # targets at all" branch just above already reads `spec.
            # optional` correctly; this prompt-building branch didn't, so
            # "up to one" only ever showed a decline button when the whole
            # ability happened to *also* be a "you may".
            self.open_choice(self._trigger_target_choice(
                ability, options, allow_decline=spec.optional or ability.optional, event=event,
            ))
            return False
        # RULE 115.1/603.3c generalized: 2+ *different* targeting effects (or
        # one effect wanting 2+ targets, expanded above) — gather one target
        # per spec, one choice at a time (mirrors `_trigger_mode_choice`'s
        # "pick up to N, one at a time"), then place with `target_groups` so
        # each effect resolves against its own picks.
        return self._continue_trigger_multi_target(
            ability, override, queue, specs, [], event, spans
        )
    @staticmethod
    def _span_bounds(spans: Optional[list[int]], idx: int) -> tuple[int, int]:
        """``(start, length)`` of the expanded span holding spec ``idx`` —
        i.e. which *original* requirement it belongs to and how many rounds
        that requirement was split into (`targeting.expand_counts`).
        ``(idx, 1)`` when nothing was expanded."""
        if not spans:
            return idx, 1
        start = 0
        for span in spans:
            if start <= idx < start + span:
                return start, span
            start += span
        return idx, 1
    @classmethod
    def _span_picks(
        cls, groups: list[list[Any]], spans: Optional[list[int]], idx: int
    ) -> set[Any]:
        """The instance ids already picked for the *same* original
        requirement as expanded spec ``idx`` — see `targeting.expand_counts`.

        Empty when nothing was expanded (``spans`` all ones, or absent), so
        the unexpanded path filters nothing and behaves as it always has.
        """
        if not spans:
            return set()
        start, _ = cls._span_bounds(spans, idx)
        # A player has no instance id: it is picked (and excluded) by its player id (RULE 601.2c — "any number
        # of target opponents" can't name the same opponent twice).
        return {
            getattr(obj, "instance_id", None) if getattr(obj, "instance_id", None) is not None
            else getattr(obj, "id", None)
            for group in groups[start:idx]
            for obj in group
            if getattr(obj, "instance_id", None) is not None or getattr(obj, "id", None) is not None
        }
    def _continue_trigger_multi_target(
        self,
        ability: "TriggeredAbility",
        override: Optional[list[Any]],
        queue: list[tuple["TriggeredAbility", GameEvent]],
        specs: list[TargetSpec],
        groups: list[list[Any]],
        event: Optional[GameEvent] = None,
        spans: Optional[list[int]] = None,
    ) -> bool:
        """`_continue_trigger_multi_target_bound` with the antecedent's recorded referents readable (MEC-172)."""
        with cost_referents.bound_to_resolution(ability.source, getattr(ability, "cost_stamps", None)):
            return self._continue_trigger_multi_target_bound(ability, override, queue, specs, groups, event, spans)

    def _continue_trigger_multi_target_bound(
        self,
        ability: "TriggeredAbility",
        override: Optional[list[Any]],
        queue: list[tuple["TriggeredAbility", GameEvent]],
        specs: list[TargetSpec],
        groups: list[list[Any]],
        event: Optional[GameEvent] = None,
        spans: Optional[list[int]] = None,
    ) -> bool:
        """Gather the next not-yet-filled spec's target (RULE 115.1), one at
        a time, for a trigger with 2+ *different* targeting effects.

        ``groups`` is what's been picked so far, in spec order; once every
        spec has a group, the ability is placed with `target_groups=groups`
        (`_place_trigger`). A spec with no legal option is skipped (empty
        group) if it's "up to N" (``optional``), or drops the whole ability
        (RULE 603.3c — a required target the board can't supply) otherwise.

        ``spans`` maps these specs back onto the *original* requirements when
        `targeting.expand_counts` split a multi-target one into a round each;
        the groups are collapsed by it at placement so every effect still
        receives one flat list of its own picks.
        """
        idx = len(groups)
        if idx >= len(specs):
            self._place_trigger(
                ability,
                target_groups=collapse_groups(groups, spans) if spans else groups,
                effects_override=override,
                event=event,
            )
            return True
        spec = specs[idx]
        controller_id = self._trigger_controller_id(ability, event)
        if spec.chooser:
            # MEC-118: left empty for the chosen opponent (`_begin_opponent_targets`) unless nobody can pick one
            # (RULE 603.3c drops the whole trigger).
            if not chooser_requirement_satisfiable(self.state, controller_id, spec, ability.source, event):
                return True
            return self._continue_trigger_multi_target(
                ability, override, queue, specs, groups + [[]], event, spans
            )
        options = legal_targets(self.state, controller_id, spec, source=ability.source, trigger_event=event)
        # RULE 601.2c: the same object can't be chosen twice for one
        # requirement, so the rounds an expanded multi-target spec was split
        # into exclude each other's picks. Cross-*requirement* exclusion is a
        # different rule and stays `distinct_from_others`' job.
        picked = self._span_picks(groups, spans, idx)
        picked_objects = [self.state.find_object(iid) for iid in picked]
        options = budgeted_target_options(self.state, spec, options, picked_objects)
        if picked:
            options = [
                o for o in options
                if o.get("instance_id", o.get("player_id")) not in picked
            ]
        if getattr(ability, "modes_distinct_players", False):
            # RULE 115.3 / 700.2 ("each mode must target a different player"): a player an earlier chosen mode
            # already targets is no longer offered.
            used = {getattr(o, "id", None) for group in groups for o in group}
            options = [o for o in options if o.get("player_id") not in used]
        if not options:
            # A `per_player` round (PAR-130) whose player controls nothing
            # legal is skipped: no target is chosen for that player.
            if spec.optional or spec.scoped_player_id is not None:
                return self._continue_trigger_multi_target(
                    ability, override, queue, specs, groups + [[]], event, spans
                )
            return True  # RULE 603.3c: no legal target — never placed
        self._pending_trigger_ability = ability
        self._pending_trigger_effects = override
        self._pending_trigger_queue = queue
        self._pending_trigger_event = event
        self._pending_trigger_specs = specs
        self._pending_trigger_groups = groups
        self._pending_trigger_spans = spans
        # RULE 603.5: "you may" is asked once, on the *first* target — from
        # then on the ability is already committed to, so later specs are
        # never declinable on their own.
        choice = self._trigger_target_choice(
            ability, options, kind="trigger_target_multi",
            allow_decline=(idx == 0 and ability.optional), event=event,
        )
        # RULE 115.1a: "up to N target …" lets the player stop before N. That
        # is a *different* answer from the "you may" decline just above —
        # stopping keeps the ability and resolves it against however many
        # were picked, declining abandons it — so it is its own option rather
        # than an overloaded "decline". A single optional target also has
        # an empty group without abandoning later requirements.
        _, span_len = self._span_bounds(spans, idx)
        if spec.optional:
            choice["options"].append({"id": "stop", "label": "Keine weiteren" if span_len > 1 and spec.scoped_player_id is None
                                      else "Kein Ziel"})
        self.open_choice(choice)
        return False
    @staticmethod
    def _trigger_modes_exhaustible(ability: "TriggeredAbility") -> bool:
        """RULE 700.2: whether this modal trigger remembers earlier firings' modes ("that hasn't been chosen [this turn]")."""
        return bool(
            getattr(ability, "modes_exhaust_per_turn", False) or getattr(ability, "modes_exhaust_permanent", False)
        )

    def _trigger_exhausted_modes(self, ability: "TriggeredAbility", history_key: tuple) -> set[int]:
        """The mode indices an earlier firing already used: this turn's (`GameState.trigger_mode_history`), or for the
        unbounded "choose one that hasn't been chosen" the set kept on the ability for as long as its object lasts."""
        if getattr(ability, "modes_exhaust_permanent", False):
            return set(ability._chosen_modes_permanent)
        if getattr(ability, "modes_exhaust_per_turn", False):
            return self.state.trigger_mode_history.get(history_key, set())
        return set()

    def _record_trigger_mode(self, ability: "TriggeredAbility", history_key: tuple, idx: int) -> None:
        if getattr(ability, "modes_exhaust_permanent", False):
            ability._chosen_modes_permanent.add(idx)
        elif getattr(ability, "modes_exhaust_per_turn", False):
            self.state.trigger_mode_history.setdefault(history_key, set()).add(idx)

    def _trigger_modal_choice_config(self, ability: "TriggeredAbility") -> tuple[int, bool]:
        """Active count for a triggered conditional modal header."""
        choose, at_least = ability.modes_choose, ability.modes_at_least
        override = getattr(ability, "modes_override", None) or {}
        condition = override.get("condition") if isinstance(override, dict) else None
        if not isinstance(condition, dict):
            return choose, at_least
        player = next((p for p in self.state.players if p.id == ability.controller_id), None)
        if player is None:
            return choose, at_least
        kind = condition.get("kind")
        active = False
        if kind == "card_types_in_graveyard_at_least":
            types: set[str] = set()
            for card in player.graveyard:
                types |= continuous.card_types_of(card)  # RULE 205.2a: no supertypes
            active = len(types) >= int(condition.get("amount", 0))
        elif kind == "life_total_exactly":
            active = player.life == int(condition.get("amount", -1))
        elif kind == "hand_empty":
            active = not player.hand  # "if you have no cards in hand" (Captain James T. Kirk), read as the trigger is put on the stack
        elif kind == "descended_this_turn":
            active = player.id in (getattr(self.state, "permanent_card_to_graveyard_this_turn", set()) or set())
        elif kind == "controls_commander_as_cast":
            active = any(o.controller_id == player.id and o.is_commander for o in self.state.battlefield)
        if active:
            return int(override.get("choose", choose)), bool(override.get("at_least", False))
        return choose, at_least

    def _trigger_mode_choice(
        self, ability: "TriggeredAbility", chosen: Optional[list[int]] = None
    ) -> dict[str, Any]:
        """Build the `pending_choice` for a modal triggered ability's mode
        (RULE 700.2) — chosen as it's put on the stack, before any target/
        "you may" choice the chosen mode's own effects might still need
        (`_resume_trigger_mode` hands off to `_place_or_pause_
        trigger` for that).

        ``chosen`` is the indices already picked in an earlier round of a
        "choose *N*" (``N>=2``) or "choose *N* or more" ability — excluded
        from this round's offer so the same mode can't be picked twice,
        mirroring the library search's "pick up to N, one at a time"
        pattern (`_search_choice`). Absent/empty for the first round and for
        the ordinary "choose one" case (``modes_choose == 1`` and not
        ``modes_at_least``).
        """
        options = ability.modes or []
        choose, at_least = self._trigger_modal_choice_config(ability)
        picked = set(chosen or [])
        repeatable = bool(getattr(ability, "modes_repeatable", False))
        history_key = (
            str(getattr(getattr(ability, "source", None), "instance_id", "")), id(ability),
        )
        exhausted = self._trigger_exhausted_modes(ability, history_key)
        choice_options: list[dict[str, Any]] = [
            {"id": str(i), "label": opt.get("description") or f"Modus {i + 1}"}
            for i, opt in enumerate(options)
            if (repeatable or i not in picked) and i not in exhausted
        ]
        if (
            ability.modes_or_both and choose == 1 and len(options) == 2 and not picked
            and not ({0, 1} & exhausted)
            and not (ability.modes_distinct_players and self._distinct_player_cap(ability) < len(options))
        ):
            # RULE 700.2e — only offered for the fixed choose-1-of-2 case.
            choice_options.append({"id": "both", "label": "Beides"})
        if at_least and len(picked) >= choose and len(picked) < len(options):
            # RULE 700.2 "choose N or more" — the minimum is met, so the
            # player may stop here instead of picking every remaining mode.
            choice_options.append({"id": "done", "label": "Fertig"})
        if ability.modes_optional and not picked:
            # RULE 700.2 "choose up to one —" (Hullbreaker Horror) — the
            # 0-or-1 sibling of the plain "choose one": a real decline,
            # unlike `modes_at_least`'s "done" (which only appears once a
            # nonzero minimum is already met).
            choice_options.append({"id": "decline", "label": "Nichts wählen"})
        return {
            "kind": "trigger_mode",
            "player_id": ability.controller_id or self.state.active_player.id,
            "prompt": ability.description or "Modus für ausgelöste Fähigkeit wählen",
            "options": choice_options,
            "chosen": list(chosen or []),
            "mode_history_key": history_key,
        }
    def _distinct_player_cap(self, ability: "TriggeredAbility", event: Optional[GameEvent] = None) -> int:
        """RULE 115.3 / 700.2 ("each mode must target a different player"): how many modes can be chosen at most -- the
        players some mode could legally target, since no player may be targeted by two modes."""
        controller_id = self._trigger_controller_id(ability, event)
        players: set[Any] = set()
        for mode in ability.modes or []:
            for spec in self._trigger_target_specs(mode["effects"]):
                for option in legal_targets(self.state, controller_id, spec, source=ability.source, trigger_event=event):
                    if option.get("player_id") is not None:
                        players.add(option["player_id"])
        return len(players)

    @continuations.choice("trigger_mode", answer=continuations.ANSWER_STR, rule="700.2")
    def _resume_trigger_mode(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `trigger_mode` choice (RULE 700.2): pick which
        mode(s) this firing uses, then continue exactly like a non-modal
        trigger via `_place_or_pause_trigger` — the chosen mode's own
        effects may still need their own target/"you may" choice next, so
        this doesn't necessarily place anything itself. ``answer`` is a
        mode's index (as a string), ``"both"`` (RULE 700.2e), or ``"done"``
        (RULE 700.2 "choose N or more", only once the minimum is met); an
        unrecognized/missing answer defaults to the first not-yet-chosen
        mode rather than dropping a mandatory choice.

        For a "choose *N*" ability (``modes_choose > 1``, RULE 700.2) this
        picks one mode per call — once fewer than ``modes_choose`` are
        picked, the choice re-opens (excluding what's already picked)
        instead of placing anything, exactly like `_resume_search`
        offering a library search "one card at a time". For "choose *N* or
        more" (``modes_at_least``) the choice keeps re-opening past the
        minimum too, until either every mode is picked or the player answers
        "done". Once enough are picked, every chosen mode's effects combine
        **in printed order** (not pick order) — RULE 700.2's modes resolve
        in the order the ability's text lists them, same as RULE 700.2e
        "both" already did.
        """
        ability = self._pending_trigger_ability
        queue = self._pending_trigger_queue
        event = self._pending_trigger_event

        options = (ability.modes or []) if ability is not None else []
        if ability is None or not options:
            self.state.pending_choice = None
            self._pending_trigger_ability = None
            self._pending_trigger_queue = []
            self._pending_trigger_event = None
            self._place_triggers(queue)
            return

        already_chosen: list[int] = list(choice.get("chosen") or [])
        choose, at_least = self._trigger_modal_choice_config(ability)
        modes_chosen = 0  # RULE 700.17: how many modes this answer settled on; 0 for a declined "choose up to one"

        if (
            answer == "both" and ability.modes_or_both and ability.modes_choose == 1
            and len(options) == 2 and not self._trigger_modes_exhaustible(ability)
        ):
            effects: list[Any] = []
            for opt in options:
                effects.extend(opt["effects"])
            modes_chosen = len(options)
        elif (
            answer == "done"
            and at_least
            and len(already_chosen) >= choose
        ):
            effects = []
            for i in sorted(already_chosen):
                effects.extend(options[i]["effects"])
            modes_chosen = len(already_chosen)
        elif answer == "decline" and ability.modes_optional and not already_chosen:
            # RULE 700.2 "choose up to one —": nothing chosen, nothing
            # resolves — the same "declined, no effects at all" outcome a
            # plain optional trigger's own decline reaches, not "auto-pick
            # the first mode" (which the generic fallback below would do
            # for an unrecognized answer).
            effects = []
        else:
            history_key = tuple(choice.get("mode_history_key") or ())
            exhausted = self._trigger_exhausted_modes(ability, history_key)
            available = [
                i for i in range(len(options))
                if (getattr(ability, "modes_repeatable", False) or i not in already_chosen)
                and i not in exhausted
            ]
            if not available:
                # Every per-turn mode is exhausted. This firing has no legal
                # mandatory choice, so it simply produces no stack object.
                effects = []
                self.state.pending_choice = None
                self._pending_trigger_ability = None
                self._pending_trigger_queue = []
                self._pending_trigger_event = None
                self._place_triggers(queue)
                return
            try:
                idx = int(answer) if answer is not None else available[0]
            except (TypeError, ValueError):
                idx = available[0]
            if idx not in available:
                idx = available[0]
            self._record_trigger_mode(ability, history_key, idx)
            picked = already_chosen + [idx]
            more_needed = len(picked) < choose or (
                at_least and len(picked) < len(options)
            )
            if more_needed and ability.modes_distinct_players and len(picked) >= self._distinct_player_cap(ability, event):
                more_needed = False  # RULE 700.2: no further mode has a player left to target
            if more_needed:
                # RULE 700.2 "choose N"/"choose N or more": re-open, excluding what's picked.
                self.open_choice(self._trigger_mode_choice(ability, chosen=picked))
                return
            # Enough modes picked — combine in printed order, not pick order.
            effects = []
            for i in sorted(picked):
                effects.extend(options[i]["effects"])
            modes_chosen = len(picked)

        if modes_chosen and not ability.modes_random:
            # RULE 700.17: the controller chose one or more modes, so they face one dilemma for this ability (a
            # declined "choose up to one" chose none; a random mode is picked by the game, not chosen by a player).
            chooser = self.state.player_by_id(ability.controller_id or self.state.active_player.id)
            self._face_dilemma(chooser, "triggered", getattr(ability, "source", None), mode_count=modes_chosen)

        self._pending_trigger_ability = None
        self._pending_trigger_queue = []
        self._pending_trigger_event = None
        if self._place_or_pause_trigger(ability, effects, queue, event=event):
            self._place_triggers(queue)
    def _trigger_target_choice(
        self,
        ability: "TriggeredAbility",
        options: list[dict[str, Any]],
        kind: str = "trigger_target",
        allow_decline: Optional[bool] = None,
        event: Optional[GameEvent] = None,
    ) -> dict[str, Any]:
        """Build the `pending_choice` offering ``options`` as an ability's
        target — one button per legal permanent/player, matching the generic
        choice UI's `{"id", "label", "instance_id"?}` option shape (the same
        one search/cascade/discover/order_triggers already use).

        ``kind``/``allow_decline`` are only overridden by
        `_continue_trigger_multi_target` (2+ *different* targeting effects,
        ``"trigger_target_multi"`` — its own resolver,
        `_resume_trigger_target_multi`, so the single-spec path below
        stays byte-for-byte unchanged); ``allow_decline=None`` keeps this
        method's original behaviour of following ``ability.optional``
        (RULE 603.5 "you may"). ``event`` is only consulted (via
        `_trigger_controller_id`) for a `controller_from_trigger_event`
        ability (PAR-30, Confusion in the Ranks) — every other trigger keeps
        prompting `ability.controller_id` exactly as before.
        """
        choice_options: list[dict[str, Any]] = []
        for opt in options:
            if "instance_id" in opt:
                choice_options.append(
                    {"id": str(opt["instance_id"]), "label": opt["name"], "instance_id": opt["instance_id"]}
                )
            elif "stack_id" in opt:
                # RULE 603.3d / 115.1: ability targets name an exact stack item,
                # separately from a spell/permanent's possibly equal numeric id.
                choice_options.append({"id": f"stack:{opt['stack_id']}", "label": opt["name"],
                                       "stack_id": opt["stack_id"]})
            else:
                choice_options.append({"id": opt["player_id"], "label": opt["name"]})
        decline = ability.optional if allow_decline is None else allow_decline
        if decline:
            choice_options.append({"id": "decline", "label": "Nichts wählen"})
        return {
            "kind": kind,
            "player_id": self._trigger_controller_id(ability, event),
            "prompt": ability.description or "Ziel für ausgelöste Fähigkeit wählen",
            "options": choice_options,
        }
    def _trigger_may_choice(
        self, ability: "TriggeredAbility", event: Optional[GameEvent] = None,
    ) -> dict[str, Any]:
        """Build the `pending_choice` for a targetless "you may" trigger
        (RULE 603.5) — do it, or don't. Reuses the ``trigger_target`` kind
        (same resolver, same generic choice UI); ``"do"`` is the sentinel
        `_resume_trigger_target` recognizes as "yes, without a
        target"."""
        return {
            "kind": "trigger_target",
            "player_id": self._trigger_controller_id(ability, event),
            "prompt": ability.description or "Ausgelöste Fähigkeit ausführen?",
            "options": [
                {"id": "do", "label": "Ausführen"},
                {"id": "decline", "label": "Nichts tun"},
            ],
        }
    @continuations.choice("trigger_target", answer=continuations.ANSWER_STR, rule="603.3")
    def _resume_trigger_target(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `trigger_target` choice, then resume `_place_
        triggers` on whatever was still queued behind it.

        ``answer`` is the chosen option's ``id`` — a permanent's stringified
        ``instance_id``, a player's id, or ``"do"`` for a targetless "you
        may" — or `None`/``"decline"`` to not do the (optional) ability at
        all, which simply never goes on the stack.
        """
        ability = self._pending_trigger_ability
        queue = self._pending_trigger_queue
        effects_override = self._pending_trigger_effects
        event = self._pending_trigger_event
        reflexive_target = self._pending_trigger_reflexive_target
        self._pending_trigger_ability = None
        self._pending_trigger_queue = []
        self._pending_trigger_effects = None
        self._pending_trigger_event = None
        self._pending_trigger_reflexive_target = None

        if answer == "do":
            if ability is not None:
                # RULE 603.3d + 603.5: a reflexive "you may" carries its
                # already-fixed target across the pause instead of a
                # targetless "you may" (`_place_triggers`'s reflexive
                # branch) — see `_pending_trigger_reflexive_target`.
                self._place_trigger(
                    ability,
                    targets=[reflexive_target] if reflexive_target is not None else None,
                    effects_override=effects_override, event=event,
                )
            self._place_triggers(queue)
            return

        if answer is not None and answer != "decline" and ability is not None:
            target = self._resolve_choice_option(choice["options"], str(answer))
            if target is not None:
                self._place_trigger(
                    ability, targets=[target], effects_override=effects_override, event=event
                )
        elif (
            answer in (None, "decline") and ability is not None and not getattr(ability, "optional", False)
            and any(o.get("id") == "decline" for o in choice.get("options", []))
        ):
            # RULE 115.1a: declining the target of a *mandatory* "up to one target" trigger chooses zero targets; the
            # ability still goes on the stack and resolves with nothing chosen (Satya, Aetherflux Genius still
            # gets its energy). Only a "you may" ability (RULE 603.5) drops out altogether.
            self._place_trigger(ability, effects_override=effects_override, event=event)
        self._place_triggers(queue)
    @continuations.choice("trigger_target_multi", answer=continuations.ANSWER_STR, rule="603.3")
    def _resume_trigger_target_multi(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `trigger_target_multi` choice — one target for
        the *next* not-yet-filled targeting effect of a trigger with 2+
        *different* targeting effects (`_continue_trigger_multi_target`).

        ``answer`` is the chosen option's ``id``, same shape as
        `_resume_trigger_target`. A decline (only ever offered on the
        first spec, RULE 603.5 "you may") abandons the whole ability — every
        spec after the first is already committed to. Once every spec has a
        target (or an empty pick for one that's "up to N" with nothing
        legal), the ability is placed with `target_groups` so each effect
        resolves against its own pick, not a shared list.
        """
        ability = self._pending_trigger_ability
        queue = self._pending_trigger_queue
        effects_override = self._pending_trigger_effects
        specs = self._pending_trigger_specs
        groups = self._pending_trigger_groups
        spans = getattr(self, "_pending_trigger_spans", None)
        event = self._pending_trigger_event
        self._pending_trigger_ability = None
        self._pending_trigger_queue = []
        self._pending_trigger_effects = None
        self._pending_trigger_specs = []
        self._pending_trigger_groups = []
        self._pending_trigger_spans = None
        self._pending_trigger_event = None

        if answer == "stop" and ability is not None:
            # RULE 115.1a: stop short of N on an expanded "up to N"
            # requirement — the remaining rounds of *this* span are filled
            # with empty picks and the next requirement (if any) continues.
            start, span_len = self._span_bounds(spans, len(groups))
            if specs[len(groups)].scoped_player_id is not None:
                # PAR-130 / RULE 115.1a: each `per_player` round is that player's own "up to one" ("for each player, destroy
                # up to one target creature that player controls"), so skipping one player's round leaves the others.
                groups = groups + [[]]
            else:
                groups = groups + [[]] * (start + span_len - len(groups))
            if self._continue_trigger_multi_target(
                ability, effects_override, queue, specs, groups, event, spans
            ):
                self._place_triggers(queue)
            return
        if answer is not None and answer != "decline" and ability is not None:
            target = self._resolve_choice_option(choice["options"], str(answer))
            groups = groups + [[target] if target is not None else []]
            if self._continue_trigger_multi_target(
                ability, effects_override, queue, specs, groups, event, spans
            ):
                self._place_triggers(queue)
            return
        # Declined (or nothing left to resolve against) — the whole ability
        # is abandoned, same as a single-spec "you may" decline.
        self._place_triggers(queue)
    def _resolve_choice_option(self, options: list[dict[str, Any]], answer: str) -> Any:
        """The permanent/spell/player a `trigger_target` option ``answer``
        names.

        ``instance_id`` options aren't always a *battlefield* permanent —
        ``kind="spell"`` (`targeting.legal_targets`, Nether Void-shaped
        "whenever a player casts a spell, counter it unless…") offers a
        `StackItem`'s own object, which `state.permanents()` alone would
        never find (RULE 111.7: a spell isn't a permanent). `state.
        find_object` already searches every zone, stack included.
        """
        match = next((o for o in options if o["id"] == answer), None)
        if match is None:
            return None
        if "instance_id" in match:
            return self.state.find_object(match["instance_id"])
        if "stack_id" in match:
            return next((item for item in self.state.stack if item.stack_id == match["stack_id"]), None)
        try:
            return self.state.player_by_id(match["id"])
        except KeyError:
            return None
    def _place_trigger(
        self,
        ability: "TriggeredAbility",
        targets: Optional[list[Any]] = None,
        effects_override: Optional[list[Any]] = None,
        target_groups: Optional[list[list[Any]]] = None,
        event: Optional[GameEvent] = None,
    ) -> None:
        """Push ``ability`` onto the stack. ``effects_override``, when given,
        replaces the usual ``[ability]`` wrapper with a raw effects list — a
        modal trigger's already-chosen mode (`_place_or_pause_trigger`),
        which resolves those effects directly rather than through
        `TriggeredAbility.apply()` reading the ability's own (empty)
        ``effects``. `StackItem._derive_category` still classifies the item
        as ``"triggered_ability"`` either way (any non-spell ability item
        defaults to that), so nothing downstream needs to know.

        ``target_groups``, when given (2+ *different* targeting effects,
        gathered one at a time by `_continue_trigger_multi_target`),
        partitions ``targets`` per effect — see `StackItem.target_groups`.
        ``targets`` itself is then derived as the flattened union (unless
        explicitly given) so every existing flat-``targets`` consumer
        (`check_ward` below, Aura attachment, the stack display) still sees
        every chosen target, same as before ``target_groups`` existed.
        """
        if target_groups is not None and targets is None:
            targets = [t for group in target_groups for t in group]
        controller_id = ability.controller_id or self.state.active_player.id
        # RULE 603.3d: a power-based divided pool is fixed as this trigger
        # goes on the stack, before any player receives priority.
        division_effects = effects_override if effects_override is not None else ability.effects
        from ..trigger_division import has_divisions, freeze_divisions
        if has_divisions(division_effects):
            effects_override = freeze_divisions(division_effects, self.state, event)
        item = StackItem(
            kind="ability",
            controller_id=controller_id,
            effects=effects_override if effects_override is not None else [ability],
            description=ability.description or "triggered ability",
            targets=targets,
            target_groups=target_groups,
            source=ability.source,
            trigger_event=event,
            ability_key=ability.description or None,
            # A cast trigger never announces an X of its own, so an X in its
            # text is the cast spell's (Zaxara, the Exemplary's ruling).
            # RULE 107.3m: likewise a permanent's own enters-the-battlefield ability reads the X announced when it
            # was cast ("When this enchantment enters, create X 1/1 Hero tokens" — Champions from Beyond).
            x=int((event or {}).get("x_paid", 0) or 0)
            if getattr(event, "type", None) == EventType.SPELL_CAST
            else int(getattr(ability.source, "x_paid", 0) or 0)
            if (
                getattr(event, "type", None) == EventType.ENTERS_BATTLEFIELD
                and ability.source is not None
                and (event or {}).get("instance_id") == getattr(ability.source, "instance_id", None)
            ) else 0,
        )
        item.cost_stamps = getattr(ability, "cost_stamps", None)  # RULE 608.2h: a reflexive trigger's carried referents
        from ..targeting import ability_target_specs

        if target_groups is not None and (len(target_groups) > 1 or any(
            spec.per_player or spec.any_number for spec in ability_target_specs(ability)
        )):
            from ..stack_copy_targets import make_frame

            item.copy_target_roles = [slot["specs"] for slot in make_frame(self, item, False)["slots"]]
        firing_id = (event or {}).get("firing_stack_id")
        if firing_id is None:
            from ..copy_event_state import notify_triggered

            notify_triggered(self, item)
        self.state.stack.append(item)
        if firing_id is not None:
            item.stack_id = firing_id
            if firing_id in self.state.copiable_stack_recipes:
                from ..copy_event_state import freeze

                self.state.copiable_stack_recipes[firing_id] = freeze(self, item)
        if has_divisions(item.effects):
            from ..trigger_division import begin_division

            begin_division(self, item)
        self._note_crime(item)
        try:
            controller = self.state.player_by_id(controller_id)
        except KeyError:
            controller = None
        if controller is not None:
            self.check_ward(item, controller)
        self._begin_opponent_targets(item)  # MEC-118: the chosen opponent picks their targets now
    def _trigger_order_choice(self) -> dict[str, Any]:
        """Build the `pending_choice` for ordering the active player's triggers.

        Each option is one still-to-be-placed trigger; the player picks the one
        to put on the stack next (RULE 603.3b). Picked first → placed first →
        resolves last (the stack is LIFO). ``label`` is the ability's own
        oracle text (`description` is `spec.raw_text` wherever the binder set
        it — see `binding/core.py`), and ``source_name`` the permanent/card
        it's on, kept as a separate field (rather than folded into the
        label) so the frontend can tell two identically-worded triggers from
        different sources apart without string-parsing a combined label."""
        options = [
            {
                "id": str(i),
                "label": ability.description or "Ausgelöste Fähigkeit",
                "source_name": ability.source.name if ability.source is not None else None,
            }
            for i, (ability, _event) in enumerate(self._ordering_active)
        ]
        return {
            "kind": "order_triggers",
            "player_id": self.state.active_player.id,
            "prompt": "Reihenfolge der ausgelösten Fähigkeiten wählen",
            "options": options,
        }
    @continuations.choice("order_triggers", answer=continuations.ANSWER_INT, rule="603.3")
    def _resume_order_triggers(self, choice: dict[str, Any], index: Optional[int]) -> None:
        """Place the chosen trigger next (RULE 603.3b), then re-ask or finish.

        ``index`` selects one of the remaining active-player triggers (by its
        option id). Placement goes through `_place_triggers` as a one-item
        queue, so a modal/targeted/optional trigger opens its own choice
        exactly as it would outside an ordering sequence, instead of being
        placed blind — `_maybe_continue_ordering` (invoked once that queue
        drains without pausing) picks up from there: re-opening this same
        choice while 2+ still remain, auto-placing (still pause-aware) once
        only one is left, then flushing the non-active-player triggers the
        same way."""
        if not self._ordering_active:
            return
        # Default to the first if the index is missing/out of range.
        if index is None or not 0 <= index < len(self._ordering_active):
            index = 0
        ability, event = self._ordering_active.pop(index)
        self._place_triggers([(ability, event)])
    def _maybe_continue_ordering(self) -> None:
        """Resume the RULE 603.3b ordering flow once a `_place_triggers`
        queue has drained without pausing for a nested choice.

        No-op outside an ordering sequence — `_ordering_active`/
        `_ordering_rest` are empty except while one is in progress, so this
        runs harmlessly at the end of the ordinary (non-interactive)
        placement path too. Re-opens the order choice while 2+ of the active
        player's triggers remain unordered; once exactly one is left there's
        nothing left to choose, so it's placed directly (still through
        `_place_triggers`, so it still pauses for its own mode/target/"you
        may" choice); once none remain, the non-active-player triggers are
        placed the same pause-aware way."""
        if self._ordering_active:
            if len(self._ordering_active) > 1:
                self.open_choice(self._trigger_order_choice())
                return
            ability, event = self._ordering_active.pop(0)
            self._place_triggers([(ability, event)])
            return
        if self._ordering_rest:
            rest = self._ordering_rest
            self._ordering_rest = []
            self._place_triggers(rest)
