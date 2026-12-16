#!/usr/bin/env python3
"""Smoke tier: play every covered card once against a real engine and record `executed` (ENG-74 M3).

`bound` (scripts/behaviour_evidence.py) only proves the abilities attach. This drives each card through the real
`GameSession` dispatch on a standard board and asks whether the state changed in the way its kind implies:

* a spell is cast (the legal `cast_spell` offer, first mode, picked targets) and the stack resolved;
* a permanent is cast (or played) and then, because its own arrival is not evidence of its abilities, each
  activated ability is activated once, a static effect is looked for on the other permanents' derived
  characteristics, and a triggered ability gets a bounded walk through two turns with an attack;
* a card whose cast is not offered (needs a target the board lacks, an alternative cost only) is placed on the
  battlefield directly so its other abilities are still exercised.

Outcomes (`OUTCOMES`, best first for the reader, precedence in `_PRECEDENCE`):
  ok              something observable changed that the card's own ability caused
  no_op           the ability ran (or the effect is static) but nothing observable changed: real bug OR a condition
                  the standard board does not meet (intervening-if, "if you control a ..."); triage noise is expected
  unreached       no ability of the card fired in the scenario (a trigger whose event never occurred)
  pending_choice  the engine stopped on a choice the driver does not answer (the effect did not finish)
  not_castable    no cast/play offer, or every offer locked
  skipped_kind    nothing the driver knows how to drive (no spell, activated, static or triggered ability)
  exception       the engine raised, or refused an action it had just offered (a finding, never hidden)

Only `ok` writes `executed` (through `CoverageDatabase.set_evidence`); everything else leaves the level alone.

Usage (from backend/, venv active):
  python scripts/smoke_modeled.py [--limit N] [--names "A,B"] [--write] [--json OUT] [--coverage-db PATH]
The full-pool run takes minutes and is NOT part of any pytest tier; `tests/test_eng74_smoke.py` (opt in with
`--smoke`) drives a fixed handful of real cards.
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mtg_analyzer.game.binding.core import bind_from_catalogue  # noqa: E402
from mtg_analyzer.game.game_engine import GameEngine  # noqa: E402
from mtg_analyzer.game.shared_type_targets import (  # noqa: E402
    ALL_CREATURE_TYPES_FLAG, RELATION_EQUAL_TOUGHNESS, RELATION_NO_SHARED_CREATURE_TYPE)
from mtg_analyzer.models import Card, EventType, GameObject, Zone  # noqa: E402
from mtg_analyzer.services import coverage_db as cov  # noqa: E402
from mtg_analyzer.game.continuations import DECLINE, SELECTION_CHOICE_KINDS  # noqa: E402
from mtg_analyzer.services.bot_policies.base import Bot  # noqa: E402  (its RULE 601.2d division announcement)
from mtg_analyzer.services.game_session import GOLDFISH, GameSession  # noqa: E402

OK = "ok"
NO_OP = "no_op"
UNREACHED = "unreached"
PENDING_CHOICE = "pending_choice"
NOT_CASTABLE = "not_castable"
SKIPPED_KIND = "skipped_kind"
EXCEPTION = "exception"
#: Closed outcome vocabulary of one card.
OUTCOMES = (OK, NO_OP, UNREACHED, PENDING_CHOICE, NOT_CASTABLE, SKIPPED_KIND, EXCEPTION)
#: Which outcome represents a card whose exercises disagree: an exception is never hidden, then the strongest proof.
_PRECEDENCE = (EXCEPTION, OK, PENDING_CHOICE, NO_OP, UNREACHED, NOT_CASTABLE, SKIPPED_KIND)

#: Cards in each library: enough that no draw effect decks a player (RULE 704.5b) and ends the scenario.
LIBRARY_SIZE = 30
#: Mana of every colour the acting player holds, so payment is never what is being tested.
POOL_PER_COLOUR = 30
#: Activated abilities of one card exercised (most cards have one or two; a pathological few have dozens).
MAX_ACTIVATIONS = 3
#: Pending choices answered per resolution (a "choose N" asks one at a time; a runaway loop must still end).
MAX_CHOICE_ANSWERS = 8
#: Steps of the trigger walk: two full turns of the engine's step list is well under this.
MAX_WALK_STEPS = 60
#: Wall-clock ceiling per card (seconds) when run as a script; a hung effect becomes an `exception`.
CARD_TIMEOUT_SECONDS = 10
#: Longest detail string kept.
DETAIL_MAX_CHARS = 240
#: X chosen for an {X} cost or effect.
STANDARD_X = 2
BASIC_TYPES = ("Plains", "Island", "Swamp", "Mountain", "Forest")
#: Seed of `--sample`, so two runs smoke the same cards.
SAMPLE_SEED = 74
#: Fragments of the engine's refusal to leave the declare-attackers/blockers step while a creature's "attacks if able" /
#: "must block" requirement is unmet; the walk declares attackers but never blockers, so these end it as `unreached`.
FORCED_COMBAT_MARKERS = ("if able", "must block", "must be blocked")
#: Values of a target requirement's `count` that mean "as many as X".
VARIABLE_COUNTS = ("x", 0)
ACTOR = "p1"
OPPONENT = "p2"

#: Engine attributes the state digest ignores: bookkeeping that changes without any card doing anything.
_DIGEST_SKIP = frozenset({
    "battlefield", "stack", "players", "events", "log", "history", "rng_counter", "rng_seed", "id",
    "public_card_knowledge", "turn_history", "priority_passed", "current_step", "current_phase", "internal_turn", "event_log", "departed_spell_colors",
})
#: Attribute-name prefixes that are bookkeeping of the zone moves and copies every resolution makes.
_DIGEST_SKIP_PREFIXES = ("_", "zone_visit", "copiable")


@dataclass
class SmokeResult:
    outcome: str
    detail: str = ""
    exercised: list[str] = field(default_factory=list)


class _Refused(Exception):
    """An action the engine offered was then refused or raised: carried out of the exercise as an `exception`."""


# -- the standard board ---------------------------------------------------------------------------------------


def _vanilla(name: str, power: int = 2, toughness: int = 2) -> Card:
    return Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=power, toughness=toughness,
                mana_cost_string="{1}{G}", converted_mana_cost=2)


def _noncreature(name: str, type_line: str) -> Card:
    return Card(id=name, name=name, type_line=type_line, is_land="Land" in type_line,
                mana_cost_string="" if "Land" in type_line else "{1}", converted_mana_cost=0 if "Land" in type_line else 1)


def _place(engine: GameEngine, card: Card, controller: str, zone: Zone = Zone.BATTLEFIELD) -> GameObject:
    obj = GameObject(card, owner_id=controller, zone=zone)
    obj.controller_id = controller
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    player = engine.state.player_by_id(controller)
    if zone == Zone.BATTLEFIELD:
        engine.state.add_to_battlefield(obj)
    elif zone == Zone.GRAVEYARD:
        player.graveyard.append(obj)
    elif zone == Zone.HAND:
        player.hand.append(obj)
    return obj


def standard_scenario(card: Card) -> tuple[GameEngine, GameSession, GameObject]:
    """Two players, a board with something of every common type on both sides (so a target of any kind exists),
    a creature in each graveyard, two spare cards in the actor's hand, the subject in hand, in the actor's first
    main phase with a full mana pool. Returns the engine, a session over it, and the subject object."""
    filler = [_vanilla(f"Filler {i}") for i in range(LIBRARY_SIZE)]
    # Basic lands near the top, so a "search for a basic land" has something of each type to find.
    filler[:0] = [_noncreature(basic, f"Basic Land — {basic}") for basic in BASIC_TYPES for _ in range(2)]
    engine = GameEngine.new_game([(ACTOR, "Alice", list(filler)), (OPPONENT, "Bob", list(filler))],
                                 starting_life=20, starting_hand=0)
    for who, power in ((ACTOR, 2), (OPPONENT, 3)):
        _place(engine, _vanilla(f"{who} Bear", power, power), who)
        _place(engine, _vanilla(f"{who} Second Bear", power, power), who)
        _place(engine, _noncreature(f"{who} Relic", "Artifact"), who)
        _place(engine, _noncreature(f"{who} Ward", "Enchantment"), who)
        _place(engine, _noncreature(f"{who} Forest", "Basic Land — Forest"), who)
        _place(engine, _vanilla(f"{who} Fallen", power, power), who, Zone.GRAVEYARD)
        _place(engine, _noncreature(f"{who} Fallen Land", "Basic Land — Forest"), who, Zone.GRAVEYARD)
        _place(engine, _noncreature(f"{who} Fallen Spell", "Instant"), who, Zone.GRAVEYARD)
        flier = _place(engine, _vanilla(f"{who} Bird", power, power), who)
        flier.card.keywords = ["Flying"]
        engine.rules.add_counters(next(o for o in engine.state.battlefield if o.card.name == f"{who} Second Bear"), 1)
    for index in range(2):
        _place(engine, _vanilla(f"Spare {index}"), ACTOR, Zone.HAND)
    subject = _place(engine, card, ACTOR, Zone.HAND)
    engine.start()
    while engine.state.current_phase != "precombat_main":
        engine.advance_step()
    for colour in "WUBRGC":
        engine.state.player_by_id(ACTOR).mana_pool.add(colour, POOL_PER_COLOUR)
    engine.recompute_continuous_effects()
    session = GameSession(engine, mode=GOLDFISH, require_setup=False, starting_hand=0, keep_history=False)
    return engine, session, subject


# -- the state digest (the no-op oracle) ----------------------------------------------------------------------


def _object_digest(obj: Any) -> tuple:
    return (obj.card.name, obj.controller_id, bool(obj.tapped), repr(getattr(obj, "power", None)), repr(getattr(obj, "toughness", None)),
            tuple(sorted((k, v) for k, v in dict(getattr(obj, "counters", {}) or {}).items())),
            int(getattr(obj, "damage_marked", 0) or 0), tuple(sorted(getattr(obj, "granted_keywords", ()) or ())),
            bool(getattr(obj, "is_creature", False)), getattr(obj, "attached_to", None) is not None)


def digest(engine: GameEngine, ignore: Optional[int], *, pool: bool = True, floating: bool = True) -> dict[str, Any]:
    """Observable state, minus the subject object (its own zone changes are not its ability's doing): per player
    life, zone contents and counters; the battlefield's derived characteristics; the stack depth; and the size of
    every other container the state keeps (floating effects, delayed triggers, emblems ...)."""
    state = engine.state
    out: dict[str, Any] = {}
    for player in state.players:
        key = f"player:{player.id}"
        out[key] = (
            player.life, len([o for o in player.hand if o.instance_id != ignore]),
            tuple(sorted(o.card.name for o in player.graveyard if o.instance_id != ignore)),
            len(player.library), tuple(sorted(o.card.name for o in getattr(player, "exile", ()) if o.instance_id != ignore)),
            tuple(sorted(str(getattr(player, "poison_counters", 0)) for _ in (0,))),
            tuple(sorted(player.mana_pool.to_dict().items(), key=str)) if pool else (),
        )
    out["battlefield"] = tuple(sorted(_object_digest(o) for o in state.battlefield if o.instance_id != ignore))
    for name, value in vars(state).items() if floating else ():
        if name in _DIGEST_SKIP or name.startswith(_DIGEST_SKIP_PREFIXES):
            continue
        if isinstance(value, (list, dict, set, tuple)):
            out[f"state:{name}"] = len(value)
        elif isinstance(value, (int, str, bool)) or value is None:
            out[f"state:{name}"] = value
    return out


def changed(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    return [key for key in sorted(set(before) | set(after)) if before.get(key) != after.get(key)]


# -- driving --------------------------------------------------------------------------------------------------


def _controller_of(engine: GameEngine, option: dict[str, Any]) -> Optional[str]:
    """Who an offered target belongs to: the player itself, else its object's controller (None off the battlefield)."""
    if option.get("player_id"):
        return option["player_id"]
    return next((o.controller_id for o in engine.state.battlefield if o.instance_id == option.get("instance_id")), None)


def _share_type(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Whether two offered creatures share a creature type, from the per-option wire fields (a changeling shares one
    with any creature that has a type)."""
    every_a, every_b = a.get(ALL_CREATURE_TYPES_FLAG), b.get(ALL_CREATURE_TYPES_FLAG)
    if every_a and every_b:
        return True
    if every_a or every_b:
        return bool(b.get("creature_types") if every_a else a.get("creature_types"))
    return bool(set(a.get("creature_types") or ()) & set(b.get("creature_types") or ()))


def _compatible(relation: Optional[str], picked: list[dict[str, Any]], option: dict[str, Any]) -> bool:
    """Whether ``option`` may join ``picked`` under the requirement's `group_relation` (RULE 601.2c)."""
    if relation == RELATION_NO_SHARED_CREATURE_TYPE:
        return not any(_share_type(other, option) for other in picked)
    if relation == RELATION_EQUAL_TOUGHNESS:
        return all(other.get("toughness") == option.get("toughness") for other in picked)
    return True


def _take(requirement: dict[str, Any], options: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    """Up to ``count`` of ``options`` that satisfy the requirement's group restrictions: all from one graveyard when
    it is a "single graveyard" requirement (the owner with the most offered cards), pairwise compatible under its
    `group_relation`. May return fewer than ``count`` when no such set exists."""
    if requirement.get("same_graveyard"):
        owners: dict[Any, list[dict[str, Any]]] = {}
        for option in options:
            owners.setdefault(option.get("graveyard_owner_id"), []).append(option)
        options = max(owners.values(), key=len, default=[])
    relation = requirement.get("group_relation")
    taken: list[dict[str, Any]] = []
    for option in options:
        if len(taken) < count and _compatible(relation, taken, option):
            taken.append(option)
    return taken


def _pick_targets(engine: GameEngine, action: dict[str, Any], x: int) -> tuple[Optional[list[dict]], Optional[list[list[dict]]], bool]:
    """Targets for an offered action: per requirement the first ``count`` options, an opponent's object first for a
    harmful effect and the actor's own otherwise. ``(targets, groups, feasible)``."""
    groups: list[list[dict]] = []
    for requirement in action.get("targets") or []:
        options = list(requirement.get("options") or [])
        # An effect good for its target (polarity "beneficial") takes the actor's own; anything else the opponent's.
        own_first = requirement.get("polarity") == "beneficial"
        options.sort(key=lambda o: (_controller_of(engine, o) == ACTOR) != own_first)
        # A count that is itself the announced {X} arrives as the letter (or 0). Without an announced X an optional
        # "up to X" offered at 0 means no targets: padding it to 1 is refused by the engine.
        raw = requirement.get("count", 1)
        count = x if raw in VARIABLE_COUNTS else max(1, int(raw or 1))
        taken = {(p.get("player_id"), p.get("instance_id")) for group in groups for p in group}
        options = [o for o in options if (o.get("player_id"), o.get("instance_id")) not in taken
                   or not requirement.get("distinct_from_others")]
        chosen = _take(requirement, options, count)
        if len(chosen) < count and not requirement.get("optional"):
            return None, None, False
        groups.append([{k: v for k, v in o.items() if k in ("player_id", "instance_id", "stack_id")} for o in chosen])
    flat = [pick for group in groups for pick in group]
    return (flat or None), (groups if len(groups) > 1 else None), True


def _build(engine: GameEngine, action: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The payload to send back for an offered action, or ``None`` when no legal target set exists."""
    built = {k: v for k, v in action.items() if k not in ("targets", "target_groups", "locked", "lock_reason")}
    x = min(STANDARD_X, int(action.get("max_x", STANDARD_X))) if action.get("has_x") else 0
    # "X target ..." is offered with a count of "x" or 0 (variable); X may not exceed what the board can supply.
    variable = [len(r.get("options") or []) for r in action.get("targets") or [] if r.get("count") in VARIABLE_COUNTS]
    if variable and x:
        x = max(1, min(x, *variable))
    if action.get("requires_target"):
        targets, groups, feasible = _pick_targets(engine, action, x)
        if not feasible:
            return None
        built["targets"] = targets
        if groups:
            built["target_groups"] = groups
    if action.get("has_x"):
        built["x"] = x
    if not Bot.fill_damage_divisions(action, built):
        return None
    return built


def _apply(session: GameSession, payload: dict[str, Any]) -> None:
    try:
        session.apply_action(payload)
    except Exception as exc:  # noqa: BLE001 -- an offered action that fails is the finding
        if isinstance(exc, IndexError) and exc.__context__ is not None:
            exc = exc.__context__  # a refusal with the history off: the rollback's own pop hides the real error
        raise _Refused(f"{payload.get('type')}: {type(exc).__name__}: {exc}") from exc


def _offers(engine: GameEngine, subject: Optional[GameObject], kind: str,
            player_id: str = ACTOR) -> list[dict[str, Any]]:
    player = engine.state.player_by_id(player_id)
    return [a for a in engine.legal_actions(player)
            if a.get("type") == kind and (subject is None or a.get("instance_id") == subject.instance_id)]


class _Watch:
    """Which of the subject's own abilities fired: ABILITY_TRIGGERED / ACTIVATED_ABILITY events naming it."""

    def __init__(self, engine: GameEngine, subject: GameObject) -> None:
        self.fired: list[str] = []
        self._id = subject.instance_id
        engine.state.subscribe(self._on)

    def _on(self, event: Any) -> None:
        if event.type in (EventType.ABILITY_TRIGGERED, EventType.ACTIVATED_ABILITY) \
                and event.data.get("instance_id") == self._id:
            self.fired.append(event.type)


def _answer_choices(engine: GameEngine, session: GameSession) -> None:
    """Answer an effect's pending choices with the first non-decline option, up to `MAX_CHOICE_ANSWERS`. A choice
    with no usable option, or one the engine refuses, stays pending and the caller reports `pending_choice`."""
    for _ in range(MAX_CHOICE_ANSWERS):
        choice = engine.state.pending_choice
        if not choice:
            return
        options = [o for o in choice.get("options") or [] if isinstance(o, dict) and o.get("id") is not None]
        picks = [o for o in options if o["id"] != DECLINE] or options
        if choice.get("kind") in SELECTION_CHOICE_KINDS:
            payload: dict[str, Any] = {"type": "choose", "selection_id": choice.get("selection_id"),
                                       "option_ids": [o["id"] for o in picks[:1]]}
        elif picks:
            payload = {"type": "choose", "option_id": picks[0]["id"]}
        else:
            payload = {"type": "decline"}
        try:
            session.apply_action(payload)
        except Exception:  # noqa: BLE001 -- an unanswerable choice is reported, not raised
            return
        engine.resolve_until_stable()


def _settle(engine: GameEngine, session: Optional[GameSession] = None) -> None:
    engine.resolve_until_stable()
    if session is not None:
        _answer_choices(engine, session)
    engine.recompute_continuous_effects()


def _verdict(engine: GameEngine, session: GameSession, before: dict[str, Any], ignore: Optional[int], watch: _Watch, label: str,
             ran: Optional[bool] = None) -> SmokeResult:
    _settle(engine, session)
    if engine.state.pending_choice:
        return SmokeResult(PENDING_CHOICE, f"{label}: {engine.state.pending_choice.get('kind')}", [label])
    diff = changed(before, digest(engine, ignore))
    if diff:
        return SmokeResult(OK, f"{label}: changed {', '.join(diff[:12])}", [label])
    ran = bool(watch.fired) if ran is None else ran  # a spell or activation certainly ran; a permanent's ETB only if it fired
    return SmokeResult(NO_OP if ran else UNREACHED, f"{label}: nothing changed", [label])


def _is_permanent(card: Card) -> bool:
    return not (card.is_instant or card.is_sorcery)


def _entered(engine: GameEngine, subject: GameObject) -> bool:
    return any(o.instance_id == subject.instance_id for o in engine.state.battlefield)


def _cast(engine, session, subject, watch) -> tuple[Optional[SmokeResult], str]:
    """Cast or play the subject. Returns (result for the cast itself or None, note). A permanent's cast yields a
    result only when something beyond its own arrival changed (an ETB), since arrival proves nothing about it."""
    land = _offers(engine, subject, "play_land")
    casts = [a for a in _offers(engine, subject, "cast_spell") if not a.get("locked")]
    if land:
        payload: Optional[dict[str, Any]] = _build(engine, land[0])
        label = "play_land"
    elif casts:
        payload = _build(engine, casts[0])
        label = "cast"
    else:
        locked = [a for a in _offers(engine, subject, "cast_spell") if a.get("locked")]
        return SmokeResult(NOT_CASTABLE, locked[0].get("lock_reason", "locked") if locked else "no cast offer"), ""
    if payload is None:
        return SmokeResult(NOT_CASTABLE, "no legal target set"), ""
    _apply(session, payload)
    before = digest(engine, subject.instance_id)
    result = _verdict(engine, session, before, subject.instance_id, watch, label, ran=not _is_permanent(subject.card) or None)
    if not _is_permanent(subject.card):
        return result, label
    return (result if result.outcome in (OK, PENDING_CHOICE, NO_OP) else None), label


def _exercise_permanent(engine, session, subject, watch, results: list[SmokeResult]) -> None:
    """Activated, static and triggered abilities of an object that is on the battlefield."""
    subject.summoning_sick = False
    subject.tapped = False
    engine.recompute_continuous_effects()
    kinds = 0
    # static: the other permanents' derived characteristics against a board that never had the subject
    if subject.static_effects or subject.replacement_effects:
        kinds += 1
    all_abilities = list(subject.activated_abilities)
    done: set[Any] = set()
    for _ in range(MAX_ACTIVATIONS):
        if engine.state.pending_choice:
            return
        # re-offered each time: a once-per-turn or loyalty ability disappears from the offers after it is used
        offer = next((a for a in _offers(engine, subject, "activate_ability")
                      if (a.get("ability_index"), a.get("mode")) not in done), None)
        if offer is None:
            break
        done.add((offer.get("ability_index"), offer.get("mode")))
        kinds += 1 if len(done) == 1 else 0
        payload = _build(engine, offer)
        if payload is None:
            results.append(SmokeResult(NOT_CASTABLE, "activation has no legal target set"))
            continue
        _apply(session, payload)
        before = digest(engine, None)
        results.append(_verdict(engine, session, before, None, watch, f"activate[{offer.get('ability_index')}]", ran=True))
    for offer in _offers(engine, subject, "tap_for_mana")[:1]:
        if engine.state.pending_choice:
            return
        kinds += 1
        before = digest(engine, None)
        _apply(session, {**offer, "option_index": 0})
        results.append(_verdict(engine, session, before, None, watch, "tap_for_mana", ran=True))
    if not done and all_abilities:
        results.append(SmokeResult(NOT_CASTABLE, "activated ability not offered"))
    if subject.triggered_abilities and not engine.state.pending_choice:
        kinds += 1
        if watch.fired:
            pass
        else:
            results.append(_walk(engine, session, subject, watch))
    if not kinds and not results:
        results.append(SmokeResult(SKIPPED_KIND, "no spell, activated, static or triggered ability bound"))


def _walk(engine, session, subject, watch) -> SmokeResult:
    """Two turns of steps with an attack by the actor's vanilla creature, watching for the subject's trigger."""
    before = digest(engine, None, floating=False)
    state = engine.state
    for _ in range(MAX_WALK_STEPS):
        if state.pending_choice or state.game_over or watch.fired:
            break
        if state.current_step == "declare_attackers":
            # whoever's turn it is attacks with everything (a creature that "attacks each combat if able" must)
            attacks = _offers(engine, None, "attack", state.active_player.id)
            if attacks:
                defender = next((d for d in attacks[0].get("legal_defenders") or [] if d.get("kind") == "player"), None)
                try:
                    session.apply_action({"type": "attack", "instance_ids": [a["instance_id"] for a in attacks],
                                          "defender": defender})
                except Exception:  # noqa: BLE001 -- a refused attack only means no attack trigger is exercised
                    pass
        try:
            engine.advance_step()
            _settle(engine, session)
        except Exception as exc:  # noqa: BLE001
            if any(marker in str(exc) for marker in FORCED_COMBAT_MARKERS):
                # a forced attack/block requirement the walk's declarations do not satisfy: a driver limit
                return SmokeResult(UNREACHED, f"walk blocked by a forced-combat requirement: {exc}"[:DETAIL_MAX_CHARS], ["walk"])
            raise _Refused(f"walk: {type(exc).__name__}: {exc}") from exc
    if state.pending_choice:
        return SmokeResult(PENDING_CHOICE, f"walk: {state.pending_choice.get('kind')}", ["walk"])
    if not watch.fired:
        return SmokeResult(UNREACHED, "walk: no triggered ability of the card fired", ["walk"])
    _settle(engine, session)
    diff = changed(before, digest(engine, None, floating=False))
    return SmokeResult(OK if diff else NO_OP, f"walk: fired; changed {', '.join(diff[:12]) or 'nothing'}", ["walk"])


def smoke_card(card: Card) -> SmokeResult:
    """Drive one card; never raises (a crash is the `exception` outcome)."""
    results: list[SmokeResult] = []
    try:
        engine, session, subject = standard_scenario(card)
        watch = _Watch(engine, subject)
        baseline = digest(engine, subject.instance_id, pool=False)
        cast_result, label = _cast(engine, session, subject, watch)
        if cast_result is not None:
            results.append(cast_result)
        if _is_permanent(card):
            if not _entered(engine, subject):
                # not castable / countered: place it so its other abilities are still exercised
                placed = _place(engine, card, ACTOR)
                subject = placed
                watch = _Watch(engine, subject)
            # static: compare the derived board after the subject is in play with the baseline before it
            _settle(engine)
            if engine.state.pending_choice:
                return combine(results or [SmokeResult(PENDING_CHOICE, str(engine.state.pending_choice.get("kind")))])
            statics = bool(subject.static_effects or subject.replacement_effects)
            _exercise_permanent(engine, session, subject, watch, results)
            if statics:
                diff = changed({k: v for k, v in baseline.items() if k.startswith("battlefield")},
                               {k: v for k, v in digest(engine, subject.instance_id, pool=False).items()
                                if k.startswith("battlefield")})
                results.append(SmokeResult(OK if diff else NO_OP, f"static: {'changed battlefield' if diff else 'no derived change'}",
                                           ["static"]))
        elif cast_result is None:
            results.append(SmokeResult(SKIPPED_KIND, "no cast result"))
    except _Refused as exc:
        results.append(SmokeResult(EXCEPTION, f"refused {exc}"[:DETAIL_MAX_CHARS]))
    except Exception as exc:  # noqa: BLE001
        results.append(SmokeResult(EXCEPTION, f"{type(exc).__name__}: {exc}"[:DETAIL_MAX_CHARS]))
    return combine(results)


def combine(results: list[SmokeResult]) -> SmokeResult:
    if not results:
        return SmokeResult(SKIPPED_KIND, "nothing driven")
    for outcome in _PRECEDENCE:
        picked = [r for r in results if r.outcome == outcome]
        if picked:
            return SmokeResult(outcome, picked[0].detail, [e for r in results for e in r.exercised])
    return results[0]


def record(ledger: "cov.CoverageDatabase", card: Card, result: SmokeResult) -> bool:
    """Write `executed` for an `ok` card; every other outcome leaves the card's level untouched (it is only
    reported). Returns whether a row was written."""
    if result.outcome != OK:
        return False
    ledger.set_evidence(card.name, cov.evidence_hash(card), cov.EVIDENCE_EXECUTED, "")
    return True


def exception_category(detail: str) -> str:
    """Group key of an `exception` detail: the exception type plus the message with numbers abstracted."""
    import re
    return re.sub(r"\d+", "N", re.sub(r"'[^']*'|\"[^\"]*\"", "<x>", detail))[:120]


# -- script ---------------------------------------------------------------------------------------------------


class _Timeout(Exception):
    pass


def _alarm(_signum, _frame):  # pragma: no cover - signal handler
    raise _Timeout()


def smoke_with_timeout(card: Card) -> SmokeResult:
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(CARD_TIMEOUT_SECONDS)
    try:
        return smoke_card(card)
    except _Timeout:
        return SmokeResult(EXCEPTION, f"timeout after {CARD_TIMEOUT_SECONDS}s")
    finally:
        signal.alarm(0)


def main() -> None:  # pragma: no cover - exercised by the documented full-pool run
    from scripts import popularity
    from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=None, help="first N covered cards only")
    parser.add_argument("--sample", type=int, default=None, help="N covered cards chosen with a fixed seed")
    parser.add_argument("--names", default=None, help="comma-separated card names")
    parser.add_argument("--write", action="store_true", help="record `executed` for `ok` cards in the ledger")
    parser.add_argument("--coverage-db", type=Path, default=cov.DEFAULT_COVERAGE_DB_PATH)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()

    from mtg_analyzer.game.card_registry import is_card_covered
    cards = CardDatabase(DEFAULT_DB_PATH).list_cards()
    if args.names:
        wanted = {n.strip().casefold() for n in args.names.split(",")}
        cards = [c for c in cards if c.name.casefold() in wanted]
    cards = [c for c in cards if is_card_covered(c)]
    if args.sample:
        import random
        cards = random.Random(SAMPLE_SEED).sample(cards, min(args.sample, len(cards)))
    if args.limit:
        cards = cards[: args.limit]
    ledger = cov.CoverageDatabase(args.coverage_db) if args.write else None
    results: dict[str, SmokeResult] = {}
    started = time.time()
    for card in cards:
        result = smoke_with_timeout(card)
        results[card.name] = result
        if ledger:
            record(ledger, card, result)
    elapsed = time.time() - started
    ranks = popularity.load_ranks()
    totals = Counter(r.outcome for r in results.values())
    print(f"{len(results)} covered cards smoked in {elapsed:.0f}s")
    print(f"  {'bucket':<10s}" + "".join(f"{o:>15s}" for o in OUTCOMES))
    buckets = {o: dict(popularity.bucket_histogram([n for n, r in results.items() if r.outcome == o], ranks))
               for o in OUTCOMES}
    for label in popularity.BUCKET_LABELS:
        print(f"  {label:<10s}" + "".join(f"{buckets[o][label]:>15d}" for o in OUTCOMES))
    print(f"  {'all':<10s}" + "".join(f"{totals[o]:>15d}" for o in OUTCOMES))
    categories: dict[str, list[str]] = {}
    for name, r in results.items():
        if r.outcome == EXCEPTION:
            categories.setdefault(exception_category(r.detail), []).append(name)
    print("\nexception categories:")
    for category, names in sorted(categories.items(), key=lambda kv: -len(kv[1])):
        print(f"  {len(names):5d}  {category}   e.g. {', '.join(names[:3])}")
    if args.json:
        args.json.write_text(json.dumps({
            "seconds": elapsed, "outcomes": dict(totals), "rank_buckets": buckets,
            "cards": {n: {"outcome": r.outcome, "detail": r.detail} for n, r in results.items()},
        }, indent=1), encoding="utf-8")
    if ledger:
        ledger.close()


if __name__ == "__main__":
    main()
