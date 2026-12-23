"""Bind `AbilitySpec` data into live `GameEffect` objects (docs/09 back-end).

Reference: docs/concepts/09_ORACLE_EFFECT_PARSER.md ("RUNTIME LINKING: parse-on-load,
bind-per-game" and the two-stage compiler).

This is the parser *back-end*: it takes the pure `AbilitySpec` IR the
front-end produced and turns it into the engine's `GameEffect` objects,
using only the whitelisted `EffectRegistry`. It is the one place allowed to
bridge `parser.oracle` (pure data) and `game.effects` (behaviour).

Binding is **per game instance** (each `GameEffect` carries its own
`source`), so it runs when a `GameObject` is created — never persisted.
Unknown effect types are refused here (`BindError`) rather than executing
anything derived from card text: the security boundary from docs/09.
"""

from __future__ import annotations

import dataclasses
import logging
import re

from typing import Any, Callable, Optional, Union

from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import Zone
from ...models.mana.mana_cost import ManaCost
from ...parser.oracle.catalogue.clause_primitives import (
    ACTION_ONCE_PER_TURN_MARKER,
    ACTIVATE_ONLY_ONCE_MARKER,
    ACTIVATION_CONDITION_MARKER,
    FROM_HAND_MARKER,
    ONCE_PER_TURN_MARKER,
    ONLY_DURING_YOUR_TURN_MARKER,
    ONLY_BEFORE_ATTACKERS_MARKER,
    POWERUP_COST_REDUCTION_MARKER,
    SORCERY_SPEED_MARKER,
    X_CAP_MARKER,
    X_SPEND_COLOR_MARKER,
)
from ...parser.oracle.spec import GROUP_SUBJECT_KEY_SENTINEL, AbilitySpec, EffectSpec, fold_action_limit
from ..costs import ActivationCost, parse_activation_cost
from ..static_conditions import condition_holds
from .entry_origin import entry_origin_predicates
from . import count_predicates
from .spell_target_predicates import SPELL_TARGET_CLAUSE_KEY, spell_target_clause_predicate
from ..targeting import PER_PLAYER_SCOPES
from ..effects.core import (
    ActivatedAbility,
    AddCountersEffect,
    AddManaEffect,
    RecordBendEffect,
    AttachEffect,
    BecomeSaddledEffect,
    CumulativeUpkeepEffect,
    RemoveCounterOrSacrificeEffect,
    SoulbondPairEffect,
    ChooseBasicLandTypeReplacement,
    ChooseCardTypeReplacement,
    ChooseCardNameReplacement,
    ChooseColorReplacement,
    ChooseCreatureTypeReplacement,
    ChooseEnterCounterReplacement,
    ChooseNamedModeReplacement,
    ChooseNumberReplacement,
    ChooseOpponentReplacement,
    ChooseTributeReplacement,
    ConditionalEffect,
    EffectRegistry,
    EmbalmEternalizeEffect,
    ExploitEffect,
    GameEffect,
    GetCityBlessingEffect,
    GiftGiveEffect,
    CrewedEventEffect,
    TrainedEventEffect,
    EvolvedEventEffect,
    GrantUntilEffect,
    HauntEffect,
    LivingWeaponEffect,
    LoseLifeEffect,
    PumpEffect,
    RenownEffect,
    ReplacementEffect,
    ReplacementRegistry,
    PutSelfOntoBattlefieldFromHandEffect,
    ReturnSelfFromGraveyardToBattlefieldEffect,
    ReturnSelfFromGraveyardToHandEffect,
    SacrificeEffect,
    UnearthEffect,
    StaticAbility,
    TriggeredAbility,
)

logger = logging.getLogger(__name__)

#: Ability kinds `bind_ability` realizes into `GameEffect` objects. Keyword
#: abilities don't produce effects — flag keywords dock onto the object's
#: `intrinsic_keywords` in `attach_to_object` instead — so they're handled
#: there, not here.
_SUPPORTED_KINDS: frozenset[str] = frozenset(
    {"spell_effect", "triggered", "activated", "static", "replacement", "enter_replacement"}
)

#: Params that make a keyword *parametric* (kicker cost, annihilator N,
#: protection quality). Every parametric keyword's parameter is carried onto
#: `GameObject.parametric_keywords`; landwalk, annihilator/afflict/bushido
#: (`_keyword_triggered_abilities`) and equip/fortify/reconfigure
#: (`_keyword_activated_ability`) also get real behaviour wired in at bind
#: time. The rest (kicker/ward/rampage/protection quality/…) are still
#: carried-but-inert — see `docs/implementation-state/BACKLOG.md` (PAR/MEC
#: tickets) for which of them are still open.
_PARAMETRIC_KEYWORD_KEYS: frozenset[str] = frozenset(
    {"n", "cost", "quality", "exile_hand_card_color"}
)


class BindError(ValueError):
    """A spec could not be bound to a `GameEffect` (e.g. unknown effect type)."""


# RULE 707.10c: seal permission in the IR at binding, including suspended nested bodies.
_COPY_TARGET_TYPES = frozenset({"copy_spell", "copy_ability", "copy_self_spell", "copy_target_ability"})
_COPY_TARGET_WORDS = re.compile(r"\bmay choose (?:a )?new targets?\b", re.IGNORECASE)


#: `CARDS_MILLED` card snapshots name the zone the card reached; this is the ordinary one (RULE 701.17a).
MILLED_GRAVEYARD_ZONE = "graveyard"
#: RULE 505.1: the steps of a turn's two main phases (`GameState.current_step` names).
MAIN_PHASE_STEPS = ("main1", "main2")

def _seal_copy_permission(value, permission):
    if isinstance(value, list):
        return [_seal_copy_permission(v, permission) for v in value]
    if not isinstance(value, dict):
        return value
    result = {k: _seal_copy_permission(v, permission) for k, v in value.items()}
    if isinstance(result.get("type"), str) and result["type"] in _COPY_TARGET_TYPES:
        params = result.setdefault("params", {})
        params.setdefault("choose_new_targets", permission)
    return result


def build_effects(effects: list[EffectSpec], source: Optional[Any] = None, *, copy_targets_text: Optional[str] = None) -> list[GameEffect]:
    """Instantiate one-shot `GameEffect`s from their specs via the registry.

    Refuses any effect ``type`` the `EffectRegistry` doesn't know — nothing
    from card text ever becomes behaviour outside the whitelist.
    """
    built: list[GameEffect] = []
    for spec in effects:
        if not EffectRegistry.is_registered(spec.type):
            raise BindError(f"no registered effect for type {spec.type!r}")
        printed = copy_targets_text if copy_targets_text is not None else getattr(getattr(source, "card", source), "oracle_text", "")
        permission = bool(_COPY_TARGET_WORDS.search(printed or ""))
        params = _seal_copy_permission(spec.params, permission)
        if spec.type in _COPY_TARGET_TYPES:
            params.setdefault("choose_new_targets", permission)
        bound_spec = dataclasses.replace(spec, params=params)
        effect = EffectRegistry.create(spec.type, _seal_copy_permission(params, permission))
        effect.source = source
        card = getattr(source, "card", None)
        if card is not None and (card.is_instant or card.is_sorcery):
            # Retain selected spell-mode instructions so a copy does not reselect modes.
            effect._bound_spec = bound_spec
        per_player = spec.params.get("per_player")
        if per_player in PER_PLAYER_SCOPES and getattr(effect, "target_spec", None) is not None:
            # PAR-130: "for each opponent/player, … target `<X>` that player
            # controls" — stamped here once rather than threaded through every
            # verb's factory; `targeting.expand_counts` does the rest.
            effect.target_spec = dataclasses.replace(effect.target_spec, per_player=per_player)
        if spec.params.get("excluding_trigger_subject") and getattr(effect, "target_spec", None) is not None:
            # PAR-123: "…other than that creature" — the firing object is not a legal choice.
            effect.target_spec = dataclasses.replace(
                effect.target_spec, excluding_trigger_subject=True,
                excluding_trigger_subject_key=spec.params.get("excluding_trigger_subject_key"),
            )
        if spec.params.get("distinct_from_others") and getattr(effect, "target_spec", None) is not None:
            # ENG-52 (RULE 109.5/115.3): "…another target creature gets -2/-2" — stamped here for every verb whose
            # factory does not read the flag itself; the requirement then drops what an earlier one chose.
            effect.target_spec = dataclasses.replace(effect.target_spec, distinct_from_others=True)
        if spec.condition is not None:
            effect = ConditionalEffect(spec.condition, effect, source=source)
        built.append(effect)
    return built


def build_replacements(
    effects: list[EffectSpec], source: Optional[Any] = None
) -> list[ReplacementEffect]:
    """Instantiate `ReplacementEffect`s from their specs via the whitelist.

    A ``replacement`` `AbilitySpec` carries its family in each `EffectSpec`'s
    ``type`` (e.g. ``"prevent_damage"``) — only names in the
    `ReplacementRegistry` bind, so nothing from card text becomes an arbitrary
    callable (docs/09 security boundary).

    ``spec.params["active_if"]`` (RULE 613.6's "as long as `<condition>`, …"
    vocabulary, `static_conditions.py`) gates *any* replacement generically —
    wrapping whatever `condition` the factory itself set, rather than each
    replacement factory reimplementing its own level/turn/board gate. This is
    what lets a Leveler's per-band amount (Hedron-Field Purists — MEC-30)
    ship as two plain `EffectSpec("prevent_damage", {..., "active_if": {...}})`
    entries instead of new bespoke code, reusing `condition_from_legacy_
    params`'s existing ``source_counters`` min/max translation of
    ``min_level``/``max_level``.
    """
    built: list[ReplacementEffect] = []
    for spec in effects:
        if not ReplacementRegistry.is_registered(spec.type):
            raise BindError(f"no registered replacement for type {spec.type!r}")
        params = dict(spec.params)
        active_if = params.pop("active_if", None)
        effect = ReplacementRegistry.create(spec.type, params)
        effect.source = source
        effect.spec_type = spec.type
        if active_if is not None:
            inner_condition = effect.condition
            controller_id = getattr(source, "controller_id", None)

            def _gated(
                event: Any, context: Any,
                _active_if: dict = active_if, _inner: Any = inner_condition,
                _source: Any = source, _controller_id: Any = controller_id,
            ) -> bool:
                if not condition_holds(_active_if, context.state, _source, _controller_id):
                    return False
                return _inner is None or _inner(event, context)

            effect.condition = _gated
        built.append(effect)
    return built


#: RULE 603.1's "you control" scoping reads a different event-data key
#: depending on the event: `ENTERS_BATTLEFIELD`/`DIES` carry `controller_id`,
#: while `ATTACKS`/`BLOCKS` carry `player_id` — always that permanent's
#: controller (RULE 508.1a/509.1b — you can only attack/block with creatures
#: you control) — instead; see the firing sites in `game/game_engine.py`.
_GROUP_CONTROLLER_EVENT_KEYS: dict[str, str] = {
    "ATTACKS": "player_id",
    # RULE 122.5, PAR-138: "whenever 1 or more +1/+1 counters are put on a creature **you control**" —
    # `RulesEngine.add_counters`' COUNTER event names the *recipient's* controller (the causer's is
    # ``source_controller_id``).
    "COUNTER": "recipient_controller_id",
    "COUNTERS_PLACED": "recipient_controller_id",
    # "Whenever you lose life for the first time each turn, …" (Intermediate
    # Chirography level 2, PAR-60) — `RulesEngine.lose_life` fires
    # `LIFE_LOST` per player, keyed by ``player_id``.
    "LIFE_LOST": "player_id",
    # RULE 702.19b's "whenever you exert a creature, …" (Ahn-Crop
    # Champion-cycle payoffs) — `GameEngine.declare_attackers` fires this
    # per-exert, same ``player_id`` convention as `ATTACKS` above.
    "EXERTED": "player_id",
    # RULE 700.13: the player committing the crime, independent of the targeted object's controller.
    "CRIME_COMMITTED": "player_id",
    # PAR-207: the player whose library was shuffled (RULE 701.20) / who lost the game (RULE 104.3) -- neither event
    # carries a ``controller_id``.
    "SHUFFLE": "player_id", "PLAYER_LOST": "player_id",
    # RULE 506.5's "whenever a Samurai or Warrior you control attacks alone"
    # — same payload shape as `ATTACKS`, just fired once per combat rather
    # than once per attacker (`GameEngine._fire_attacks_alone_event`).
    "ATTACKS_ALONE": "player_id",
    # RULE 506.4's "whenever you attack, …" (MEC-28, Karlach, Fury of
    # Avernus-shaped) — `GameEngine._fire_player_attacked_events`' own
    # aggregate event names the attacker as ``attacking_player_id`` (it also
    # carries a ``defending_player_id``, unlike every other player-subject
    # event above), fired once per combat rather than once per attacker.
    "PLAYER_ATTACKED": "attacking_player_id",
    "ATTACKERS_DECLARED": "player_id",
    "ATTACKERS_AT_DEFENDER": "player_id",
    "ATTACKER_UNBLOCKED": "player_id",
    "BLOCKS": "player_id",
    # RULE 509.5: "whenever a creature you control becomes blocked" — the
    # attacker-side event names its controller as ``player_id`` (the same
    # convention `ATTACKS`/`BLOCKS` use), not ``controller_id``.
    "BECOMES_BLOCKED": "player_id",
    "SPELL_CAST": "player_id",
    "SPELL_COPIED": "player_id",
    "COIN_FLIP": "player_id",
    "EXPEND": "player_id",  # RULE 700.14 (MEC-107) — "whenever you expend N"
    "PROLIFERATED": "player_id",
    # "When you play another land, …" (City of Traitors) / "Untap all
    # permanents you control during each other player's untap step."
    # (Seedborn Muse) — both fire per-player events keyed by ``player_id``
    # rather than ``controller_id``.
    "LAND_PLAYED": "player_id",
    "UNTAP": "player_id",
    # "Whenever an opponent searches their library, …" (Archivist of Oghma)
    # — `RulesEngine._request_search` fires this keyed by ``player_id`` too.
    "LIBRARY_SEARCHED": "player_id",
    # "Whenever a player/an opponent mills a nonland card, …" (RULE 729's
    # Glowing One/Infesting Radroach, The Wise Mothman) — `RulesEngine.mill`
    # fires this per nonland card, keyed by whose library it came from.
    "MILL_CARD": "player_id",
    "CARDS_MILLED": "player_id",
    "MILLED_CARD": "player_id",
    # "Whenever you discard a card, …" (MEC-38, Necropotence) — same
    # per-card-sibling-of-an-aggregate shape as `MILL_CARD` above.
    "DISCARD_CARD": "player_id",
    # "Whenever a creature you control deals combat damage to a player, …"
    # (RULE 120.3, Bident of Thassa/Deepfathom Skulker) — a DAMAGE event
    # names the damage's *source*, so "you control" is that source's
    # controller (`RulesEngine.deal_damage`'s ``source_controller_id``), not
    # a bare ``controller_id`` the event doesn't carry at all.
    "DAMAGE": "source_controller_id",
    # "Whenever you scry/surveil, …" (Chance-Met Elves, Dimir Spybug) — both
    # keyword actions fire a per-player event naming who looked
    # (`RulesEngine._look_at_top`), the same ``player_id`` convention as
    # every other player-subject event above.
    "SCRY": "player_id",
    "SURVEIL": "player_id",
    # "Whenever you gain life, …" (RULE 119.3, Ajani's Pridemate-shaped) —
    # `RulesEngine.gain_life` fires `LIFE_GAINED` per-player, same
    # convention as every other player-subject event above.
    "LIFE_GAINED": "player_id",
    "BECAME_MONARCH": "player_id",  # "Whenever you become the monarch, …" (RULE 726.2, Custodi Lich)
    # "Whenever you lose life, …" (RULE 118/119, Vilis Broker of Blood-
    # shaped, MEC-43) — `RulesEngine.lose_life` fires `LIFE_LOST` per-player
    # (the single choke point for every cause of life loss, including
    # combat/noncombat damage — see its own docstring), same ``player_id``
    # convention as `LIFE_GAINED` just above.
    "LIFE_LOST": "player_id",
    # "Whenever the Ring tempts you, …" (RULE 701.51a, Tales of Middle-
    # earth) — `RulesEngine.the_ring_tempts_you` fires this per-player, same
    # convention as SCRY/SURVEIL/LIFE_GAINED above.
    "RING_TEMPTED": "player_id",
    # "Whenever an opponent draws a card, …" (Smothering Tithe-shaped,
    # MEC-12) — `RulesEngine.draw` already fires this per-player
    # (`draw_discard_mixin.py`), same ``player_id`` convention as every
    # other player-subject event above; only this table entry was missing.
    "DRAW": "player_id",
    # "Whenever you discard a card, …" (Glint-Horn Buccaneer) — `RulesEngine.
    # discard`/`discard_specific` fire `DISCARD` per-player, same
    # ``player_id`` convention as every other player-subject event above.
    "DISCARD": "player_id",
    # "Whenever a creature/permanent **you control** becomes the target of a
    # spell or ability, …" (MEC-19, Battle Mammoth/Shapers' Sanctuary-
    # shaped) — `BECOMES_TARGET` names the *targeted* object's own
    # controller as ``target_controller_id`` (not a bare ``controller_id``,
    # which this event uses for the unrelated *caster* — see its own
    # docstring), so "you control" scopes to the target, not whoever cast
    # the targeting spell.
    "BECOMES_TARGET": "target_controller_id",
    # "Whenever one or more creatures you control … deal combat damage to a
    # player, …" (MEC-29) — the aggregate event already names the
    # contributing creatures' controller as ``player_id``, the same
    # convention every other player-subject aggregate event above uses.
    "CREATURES_DEALT_COMBAT_DAMAGE_TO_PLAYER": "player_id",
    # "Whenever you clash, …" / "Whenever you win a clash, …" (RULE 701.30,
    # PAR-29) — `RulesEngine.clash` fires `CLASHED`/`WON_CLASH` per-player,
    # the same ``player_id`` convention as SCRY/SURVEIL/LIFE_GAINED above.
    "CLASHED": "player_id",
    "WON_CLASH": "player_id",
    # "Whenever you collect evidence, …" (RULE 701.59b, PAR-29) —
    # `RulesEngine.collect_evidence` fires `COLLECTED_EVIDENCE` per-player.
    "COLLECTED_EVIDENCE": "player_id",
    # "Whenever you forage, …" (RULE 701.61b, PAR-29) — `RulesEngine.forage`
    # fires `FORAGED` per-player.
    "FORAGED": "player_id",
    # "Whenever you behold …" (RULE 701.4b, PAR-29) — `RulesEngine.behold`
    # fires `BEHELD` per-player.
    "BEHELD": "player_id",
    # "Whenever you waterbend, earthbend, firebend, or airbend, …" (RULE
    # 701.6x, Avatar Aang) — `RulesEngine.record_bend` fires `BENT`
    # per-player, same ``player_id`` convention as every player-subject
    # event above.
    "BENT": "player_id",
    # "Whenever you face a dilemma, …" (RULE 700.17, Elim Garak) — `RulesEngine._face_dilemma` fires `FACED_DILEMMA`
    # once per spell/ability that had modes chosen, keyed by the choosing player's ``player_id``.
    "FACED_DILEMMA": "player_id",
    # "Whenever you roll one or more dice, …" (RULE 706, Farideh, Devil's
    # Chosen / Vrondiss, Rage of Ancients / Barbarian Class) —
    # `RulesEngine.roll_die` fires `DICE_ROLLED` per roll instruction,
    # keyed by ``player_id``, same convention as CLASHED/SCRY above.
    "DICE_ROLLED": "player_id",
    "DIE_RESULT": "player_id",  # PAR-147: one event per kept die ("whenever you roll a 4 or higher")
}

#: Which event-data key identifies *which object* an event is about — RULE
#: 603.1's "self"/"attached_permanent" subject scoping (below) matches this
#: key against an instance id. Every event `ENTERS_BATTLEFIELD`/`DIES`/
#: `ATTACKS`/`BLOCKS` fires carries ``instance_id`` (the default); `DAMAGE`
#: is the one exception — its subject (who *dealt* the damage) is
#: ``source_id`` (`RulesEngine.deal_damage`), since ``instance_id`` isn't
#: even a key that event carries. `COUNTER` (RULE 122, `RulesEngine.
#: add_counters`) names the permanent counters were put *on* as
#: ``target_id`` — a self-subject "whenever counters are put on ~" grant
#: (Danny Pink) needs that key, not the default.
_SUBJECT_EVENT_KEYS: dict[str, str] = {
    "DAMAGE": "source_id", "COUNTER": "target_id", "COUNTERS_PLACED": "target_id",
}


def attacked_player_lowest_life_predicate(controller_id: Optional[str]) -> Callable[[Any, Any], bool]:
    """"if no opponent has more life than that player" (PAR-32, Guild
    Artisan cycle) — a RULE 603.4 gate on an "~ attacks a player" trigger:
    the attacked player (the ATTACKS event's ``defending_player_id``) has
    life ≤ every non-eliminated opponent of ``controller_id``. Shared by
    `_trigger_condition` (printed form) and
    `continuous._apply_layer_6_ability` (the "Commander creatures you own
    have '…'" re-granted form)."""

    def _ok(event: Any, context: Any, me=controller_id) -> bool:
        state = getattr(context, "state", None)
        did = (event or {}).get("defending_player_id")
        if state is None or did is None:
            return False
        try:
            defender = state.player_by_id(did)
        except (KeyError, ValueError):
            return False
        opponents = [
            p for p in state.players
            if p.id != me and not getattr(p, "has_lost", False)
        ]
        return bool(opponents) and all(defender.life <= p.life for p in opponents)

    return _ok


def defender_has_most_life_predicate() -> Callable[[Any, Any], bool]:
    """"~ attacks the player with the most life or tied for most life"
    (PAR-79, Undercover Butler/Seraphic Greatsword/Preacher of the Schism) —
    the ``>=`` mirror of `attacked_player_lowest_life_predicate` just above,
    with one deliberate difference: it takes no ``controller_id``. "The
    player with the most life" is a global descriptor of the table, not
    relative to this ability's own controller the way "if no opponent has
    more life than that player" is (that phrasing names *opponents* of a
    specific player; this one doesn't) — so it compares the attacked
    player's life against **every other non-eliminated player** in the
    game, with no player excluded from the comparison set."""

    def _ok(event: Any, context: Any) -> bool:
        state = getattr(context, "state", None)
        did = (event or {}).get("defending_player_id")
        if state is None or did is None:
            return False
        try:
            defender = state.player_by_id(did)
        except (KeyError, ValueError):
            return False
        others = [
            p for p in state.players
            if p.id != did and not getattr(p, "has_lost", False)
        ]
        return all(defender.life >= p.life for p in others)

    return _ok


def spell_filter_predicate(
    filt: dict[str, Any], source: Any = None, event_key: str = "instance_id"
) -> Callable[[Any, Any], bool]:
    """PAR-119's composed spell filter: a `combat.matches_object_filter` dict
    read against the cast object (still on the stack when ``SPELL_CAST``
    fires). ``source`` is the ability's own source — "of the chosen color/
    type" reads its ETB choice. Shared by printed and re-granted triggers. ``event_key`` names the event field that
    holds the spell (a cast event's own ``instance_id``; a `BECOMES_TARGET` event's ``item_instance_id``)."""

    def _spell_filter_ok(event: Any, context: Any, f=dict(filt), src=source) -> bool:
        from ..combat import matches_object_filter  # function-scoped: see combat.py

        state = getattr(context, "state", None)
        instance_id = (event or {}).get(event_key)
        if state is None or instance_id is None:
            return False
        obj = state.find_object(instance_id)
        return obj is not None and matches_object_filter(obj, f, reference=src, state=state)

    return _spell_filter_ok


def spell_cast_from_predicate(zones: Any) -> Callable[[Any, Any], bool]:
    """RULE 601.2a: the zone a spell was cast from (``from_zone`` on the
    ``SPELL_CAST`` event) is one of ``zones``."""
    wanted = tuple(str(z).lower() for z in zones)

    def _spell_cast_from_ok(event: Any, context: Any, w=wanted) -> bool:
        return str((event or {}).get("from_zone") or "").lower() in w

    return _spell_cast_from_ok


def recipient_relation_predicate(relation: str, source: Any = None) -> Callable[[Any, Any], bool]:
    """RULE 120.3: a DAMAGE event's player recipient is ``source``'s
    controller (``"you"``) or another player (``"opponent"``) — "~ deals
    combat damage to an opponent", "enchanted creature deals damage to you".
    Read at firing time, so a control change is honoured."""

    def _recipient_relation_ok(event: Any, context: Any, rel=relation, src=source) -> bool:
        target_id = (event or {}).get("target_id")
        if not (event or {}).get("is_player") or target_id is None:
            return False
        you = getattr(src, "controller_id", None)
        return target_id == you if rel == "you" else target_id != you

    return _recipient_relation_ok


def recipient_filter_predicate(filt: dict[str, Any], source: Any = None) -> Callable[[Any, Any], bool]:
    """A DAMAGE event's object recipient matches ``filt`` ("~ deals damage
    to a creature" — a planeswalker or battle is not one)."""

    def _recipient_filter_ok(event: Any, context: Any, f=dict(filt), src=source) -> bool:
        from ..combat import matches_object_filter  # function-scoped: see combat.py

        state = getattr(context, "state", None)
        target_id = (event or {}).get("target_id")
        if state is None or (event or {}).get("is_player") or target_id is None:
            return False
        recipient = state.find_object(target_id)
        return recipient is not None and matches_object_filter(recipient, f, reference=src, state=state)

    return _recipient_filter_ok


def controls_none_matching_predicate(flt: dict[str, Any], source: Any) -> Callable[[Any, Any], bool]:
    """RULE 603.8 state condition, read against the ability's current controller."""
    from .. import continuous  # function-scoped, as the other layer-engine reads here

    def _ok(event: Any, context: Any) -> bool:
        state = getattr(context, "state", None)
        if state is None:
            return False
        controller_id = getattr(source, "controller_id", None)
        return not any(
            o.controller_id == controller_id
            and (not flt.get("legendary") or o.is_legendary)
            and (not flt.get("subtype") or continuous.has_subtype(o, str(flt["subtype"])))
            for o in state.battlefield
        )

    return _ok


def regrant_trigger_gate_predicate(
    key: str, controller_id: Optional[str], source: Any = None, value: Any = None
) -> Optional[Callable[[Any, Any], bool]]:
    """A firing-event gate for a *re-granted* trigger (PAR-32 — "Commander
    creatures you own have 'Whenever …'"), by the trigger-dict key that
    carried it. `continuous._apply_layer_6_ability` ANDs the result onto the
    granted `TriggeredAbility.condition`; each gate is the same event-field
    read the printed-trigger path uses in `_trigger_condition`. ``source``
    is the granted-to permanent, for the source-relative keys; ``value`` is
    the key's own payload for the valued keys (``spell_filter`` /
    ``spell_cast_from`` / ``recipient_relation`` / ``recipient_filter``)."""
    if key == "attacked_player_has_lowest_life":
        return attacked_player_lowest_life_predicate(controller_id)
    if key == "controls_none_matching" and isinstance(value, dict):
        return controls_none_matching_predicate(value, source)
    if key == "spell_from_exile":
        return lambda event, context: bool((event or {}).get("from_exile"))
    if key == "spell_filter" and isinstance(value, dict):
        return spell_filter_predicate(value, source)
    if key == "spell_cast_from" and isinstance(value, (list, tuple)):
        return spell_cast_from_predicate(value)
    if key == "recipient_relation" and value in ("you", "opponent"):
        return recipient_relation_predicate(value, source)
    if key == "recipient_filter" and isinstance(value, dict):
        return recipient_filter_predicate(value, source)
    if key == "spell_exclude_card_types":
        def _not_creature_spell(event: Any, context: Any) -> bool:
            state = getattr(context, "state", None)
            spell = state.find_object((event or {}).get("instance_id")) if state is not None else None
            return spell is not None and not bool(getattr(spell, "is_creature", False))
        return _not_creature_spell
    if key == "spell_shares_creature_type_with_source":
        def _shares(event: Any, context: Any, src=source) -> bool:
            state = getattr(context, "state", None)
            spell = state.find_object((event or {}).get("instance_id")) if state is not None else None
            if spell is None or src is None:
                return False

            def _subs(o: Any) -> set[str]:
                tl = getattr(getattr(o, "card", None), "type_line", "") or ""
                return {w.lower() for w in tl.partition("—")[2].split()}

            return bool(_subs(spell) & _subs(src))

        return _shares
    return None


def regrant_active_if_predicate(active_if: dict[str, Any], source: Any) -> Callable[[Any, Any], bool]:
    """PAR-32: a re-granted phase trigger's RULE 603.4 intervening-if
    (`static_conditions` `active_if` dict — Cloakwood Hermit / Dragon
    Cultist), evaluated against the *granted-to* permanent and its
    controller. `continuous._apply_layer_6_ability` ANDs it."""
    cid = getattr(source, "controller_id", None)

    def _ok(event: Any, context: Any, cond=dict(active_if), src=source, c=cid) -> bool:
        state = getattr(context, "state", None)
        return state is not None and condition_holds(cond, state, src, c)

    return _ok


def _subject_event_key(trigger: dict[str, Any]) -> str:
    # RULE 603.1's *recipient*-side damage trigger (MEC-11, Enrage-shaped
    # "whenever ~ is dealt damage" — `parser/oracle/catalogue/
    # object_trigger_head.py`'s recipient head) needs the *other* end of the same
    # `DAMAGE` event: who was hit, not who hit them. The segmenter marks
    # this with ``condition["recipient"] = True`` rather than a second
    # `EventType`, since it's still the same event, just read from the
    # other side.
    if trigger.get("event") == "DAMAGE" and (trigger.get("condition") or {}).get("recipient"):
        return "target_id"
    event = trigger.get("event")
    if isinstance(event, list):
        # "whenever a Detective you control enters or is turned face up" — one subject key if the events agree
        # (the per-object events all name the object as ``instance_id``), else the default.
        keys = {_SUBJECT_EVENT_KEYS.get(e, "instance_id") for e in event}
        return keys.pop() if len(keys) == 1 else "instance_id"
    return _SUBJECT_EVENT_KEYS.get(event, "instance_id")


def _subject_condition(
    trigger: dict[str, Any], source: Optional[Any]
) -> Optional[Callable[[Any, Any], bool]]:
    """RULE 603.1's trigger *subject* → its predicate, from the ``condition``
    dict the oracle-text segmenter emits (`parser/oracle/segmenter.py`'s
    `_trigger_condition`) — ``None`` when the spec carries no such dict (a
    hand-authored `card_catalogue` entry, or an older/synthetic spec),
    so those keep their pre-existing unscoped behaviour.

    ``{"subject": "self"}`` — the event must be about this ability's own
    source, matched by ``instance_id``. Missing ``instance_id`` on the event
    → fail-closed ``False``, never "fires for everything" (the over-firing
    bug this grammar exists to close: "when ~ enters the battlefield, draw a
    card" must not fire when *some other* permanent enters).

    ``{"subject": "group", "type", "controller", "other"}`` — the event must
    be about *some* battlefield object matching the filter: ``type`` checks
    `GameObject.type_words`, preferring the event's own ``object_types`` the
    firing site stamped at fire time (a `DIES` object has already left the
    battlefield by the time this runs, so a live lookup wouldn't see it),
    falling back to `GameState.find_object` when the event predates that
    payload (e.g. a hand-built test event); ``controller`` ``"you"`` checks
    the event's controller against the source's; ``other`` excludes the
    source's own instance (fail-closed ``False`` if the event carries no
    ``instance_id`` to check against).

    ``{"subject": "attached_permanent"}`` — RULE 303.4/301.5's "equipped/
    enchanted creature" trigger subject (Argentum Armor's "whenever
    equipped creature attacks", a Sword's "whenever equipped creature deals
    combat damage to a player"): the event must be about whatever the
    ability's own source (the Aura/Equipment) is *currently* `attached_to`
    — re-read live every check (an Equipment can move), so this naturally
    stops firing the instant it's unattached, no separate teardown needed.
    ``{"subject": "self_or_attached_permanent"}`` is the same, but also
    matches the source's own instance (Simian Sling's "whenever this
    creature or equipped creature becomes blocked" — Simian Sling is both a
    creature and, via Reconfigure, sometimes an Equipment attached to
    something else). Both read `_subject_event_key` for *which* event key
    identifies the acting object (``instance_id`` by default, ``source_id``
    for `DAMAGE`).

    ``{"subject": "you"}`` — the odd one out, and deliberately so: RULE
    603.1 conditions whose subject is a **player** rather than an object
    ("whenever **you** scry", "whenever **you** surveil"). There is no
    acting object to match at all, so this compares the event's *player*
    key (`_GROUP_CONTROLLER_EVENT_KEYS`, ``player_id`` for these) against
    the source's controller — the same key the "group … you control"
    subjects use for their controller half, just used on its own. Missing
    that key on the event → fail-closed ``False``, exactly like the
    object subjects.
    """
    condition = trigger.get("condition")
    if not condition:
        return None
    subject = condition.get("subject")
    # PAR-124/PAR-125: `CreateTurnTriggerEffect.target_kind` (Graceful
    # Reprieve — "when **target creature** dies this turn, …") needs the
    # RULE 603.1 condition to match a *specific chosen object*, baked in at
    # apply time, while the ability itself stays bound to its own source
    # (the spell) — so "you"/an untargeted effect body still reads the
    # spell's own controller, not the target's (PAR-125's own bug: rebinding
    # the whole ability's source to the target made "you gain life" read
    # the target's controller instead). ``instance_id_override`` lets the
    # condition name that object without touching ``source`` at all; absent
    # (every other card), behaviour is unchanged.
    instance_id = condition.get("instance_id_override", getattr(source, "instance_id", None))
    event_key = _subject_event_key(trigger)

    if subject == "global":
        # RULE 732.1a: designation transitions do not name a permanent.
        return lambda event, context: True

    if subject == "you":
        controller_key = _GROUP_CONTROLLER_EVENT_KEYS.get(
            trigger.get("event"), "controller_id"
        )
        if trigger.get("event") == "DAMAGE" and condition.get("recipient"):
            controller_key = "target_id"
        elif trigger.get("event") == "BECOMES_TARGET" and condition.get("recipient"):
            # RULE 115.1a: "you become the target of ..." -- the targeted *player* (PAR-236).
            controller_key = "target_player_id"
        # RULE 508.3a batch attack: "one or more <filter> creatures you
        # control attack" — the `PLAYER_ATTACKED` aggregate carries only the
        # attacking player, so the ``<filter>`` (a negated creature subtype
        # or a main type, `object_trigger_head._parse_group_attack_head`) is checked
        # against the live attacking group, which is still on the battlefield
        # when triggers are put on the stack (RULE 508.3).
        group_filter = condition.get("group_filter") or None

        def _you_ok(
            event: Any, context: Any, src=source, key=controller_key, gf=group_filter
        ) -> bool:
            actor = event.get(key)
            expected_controller = condition.get("controller_id_override", getattr(src, "controller_id", None))
            if actor is None or actor != expected_controller:
                return False
            if gf is None:
                return True
            # RULE 508.3d: one trigger per declaration, not one per defender (`PLAYER_ATTACKED` is per defender).
            if event.get("first_of_declaration") is False:
                return False
            return _any_attacking_matches(context, actor, gf)

        return _you_ok

    if subject == "player":
        # PAR-119: a player-event head whose actor is not (only) you — "whenever an
        # opponent loses life", "whenever a player cycles a card". The same actor key as
        # the "you" subject, compared against this ability's controller by ``scope``.
        actor_key = _GROUP_CONTROLLER_EVENT_KEYS.get(trigger.get("event"), "controller_id")
        if trigger.get("event") == "DAMAGE" and condition.get("recipient"):
            actor_key = "target_id"
        scope = condition.get("scope", "any")

        def _player_ok(event: Any, context: Any, src=source, key=actor_key, wanted=scope, iid=instance_id) -> bool:
            actor = event.get(key)
            if actor is None:
                return False
            if wanted == "enchanted":
                # "Whenever enchanted player casts a spell" (Curse of Silence, RULE 303.4): the Aura's `attached_to` holds the
                # player id; read live (it can be re-attached) off the current object, never a stale bind-time copy.
                state = getattr(context, "state", None)
                live_source = state.find_object(iid) if state is not None else src
                return getattr(live_source, "attached_to", None) == actor
            mine = actor == getattr(src, "controller_id", None)
            return wanted == "any" or (wanted == "not_you" and not mine) or (wanted == "you" and mine)

        return _player_ok

    if subject == "self":
        # PAR-286 (RULE 700.4 / 603.10a): "when it dies **under your control**" (Desperate Measures) -- the object's
        # controller as it died, which the DIES event snapshots, must be this ability's controller.
        wants_own_control = condition.get("controller") == "you" and trigger.get("event") == "DIES"
        # RULE 506.4 / 508.1: "~ attacks 1 of your opponents" (a goaded creature, Maeve) / "~ attacks you" -- the
        # defending player the ATTACKS event names, against this ability's controller.
        wants_attacks_opponent = bool(condition.get("attacks_opponent")) and trigger.get("event") == "ATTACKS"
        wants_attacks_you = bool(condition.get("attacks_you")) and trigger.get("event") == "ATTACKS"

        def _self_ok(event: Any, context: Any, iid=instance_id, key=event_key, src=source) -> bool:
            event_instance = event.get(key)
            if not (event_instance is not None and event_instance == iid
                    and (condition.get("graveyard_incarnation_override") is None
                         or event.get("graveyard_incarnation") == condition["graveyard_incarnation_override"])
                    and (not wants_own_control or (
                        event.get("controller_id") is not None
                        and event.get("controller_id") == getattr(src, "controller_id", None)))):
                return False
            if wants_attacks_opponent or wants_attacks_you:
                defender_id = event.get("defending_player_id")
                mine = getattr(src, "controller_id", None)
                if defender_id is None or (defender_id == mine) != wants_attacks_you:
                    return False
            return True

        return _self_ok

    if subject == "self_as_recipient":
        # "Whenever ~ is dealt damage, …" (Stuffy Doll) — unlike plain
        # "self" (keyed to `_subject_event_key`'s per-event *actor* field,
        # ``source_id`` for DAMAGE), this checks the *recipient* instead
        # — always ``target_id`` regardless of event type, since a
        # "dealt damage" subject only ever makes sense for DAMAGE.
        def _self_recipient_ok(event: Any, context: Any, iid=instance_id) -> bool:
            target_id = event.get("target_id")
            return target_id is not None and target_id == iid

        return _self_recipient_ok

    if subject == "attached_permanent":

        def _attached_ok(event: Any, context: Any, src=source, iid=instance_id, key=event_key) -> bool:
            state = getattr(context, "state", None)
            live_source = state.find_object(iid) if state is not None else src
            host_id = getattr(live_source, "attached_to", None)
            if host_id is None:
                return False
            event_instance = event.get(key)
            return event_instance is not None and event_instance == host_id

        return _attached_ok

    if subject == "self_or_attached_permanent":

        def _self_or_attached_ok(event: Any, context: Any, src=source, iid=instance_id, key=event_key) -> bool:
            event_instance = event.get(key)
            if event_instance is None:
                return False
            if event_instance == iid:
                return True
            state = getattr(context, "state", None)
            live_source = state.find_object(iid) if state is not None else src
            return event_instance == getattr(live_source, "attached_to", None)

        return _self_or_attached_ok

    if subject in ("group", "self_or_group"):
        group_ok = _build_group_ok(condition, source, trigger, instance_id)
        if subject == "group":
            return group_ok

        # "self_or_group": RULE 603.1's "~ or another <group> ..." union —
        # either this ability's own source, or a matching battlefield
        # object (The Ghoul, Gunslinger). A real OR, not the usual AND-
        # composition `_trigger_condition` builds every other predicate
        # from, since RULE 603.1 wants *either* firing condition to place
        # the trigger, not both simultaneously.
        # The self half reads the same event field the group half does (a DAMAGE
        # event names its dealer as ``source_id``, not ``instance_id``).
        self_ok = _subject_condition(
            {"event": trigger.get("event"), "condition": {"subject": "self"}}, source
        )

        def _self_or_group_ok(event: Any, context: Any, self_check=self_ok, group_check=group_ok) -> bool:
            return self_check(event, context) or group_check(event, context)

        return _self_or_group_ok

    return None


#: ``condition["controller"]`` value for "<objects> enchanted player controls": the controller is the player the Aura
#: (the trigger's source) is attached to, not a fixed relation to the ability's controller.
ENCHANTED_PLAYER_CONTROLLER = "enchanted"


def _build_group_ok(
    condition: dict[str, Any], source: Optional[Any], trigger: dict[str, Any], instance_id: Optional[int]
) -> Callable[[Any, Any], bool]:
    """The predicate a ``{"subject": "group"}``/``"self_or_group"`` condition
    needs to check *some* matching battlefield object — shared by both
    subject kinds (`_subject_condition`), since "self_or_group" is just this
    same filter OR-ed with the self check.

    ``type`` (a main card type) and ``subtypes``/
    ``nontoken`` (a creature-subtype tribal filter, The Ghoul Gunslinger's
    "another nontoken Zombie or Mutant you control dies") are mutually
    exclusive per condition dict (the segmenter only ever emits one or the
    other) but both read the event's own stamped payload rather than a live
    board lookup: a DIES event's object has already left the battlefield by
    the time a trigger check runs (RULE 400.7), so `object_types`/
    ``subtypes``/``is_token`` are snapshotted onto the event at fire time
    (`RulesEngine.destroy`/`put_into_graveyard`'s DIES firing) exactly like
    ``object_types`` already was for the plain ``type`` filter.

    *Which* event key names the acting object is `_subject_event_key`'s
    call, the same one the "self"/"attached_permanent" subjects use —
    ``instance_id`` for the RULE 603.1 object-subject events, ``source_id``
    for `DAMAGE` ("whenever a creature you control deals combat damage to a
    player", RULE 120.3: the damage event names its source rather than
    stamping an ``instance_id``).

    ``crewed_by_self`` (MEC-29, RULE 702.122c) — the acting object's own
    live `GameObject.crewed_by_ids` must contain this ability's own source
    ("whenever a Vehicle crewed by ~ this turn attacks", Balthier and Fran).
    Read off the board (never snapshotted onto the event) since the acting
    object is always still on the battlefield for every event kind this key
    is meaningful for (ATTACKS).
    """
    controller_id = getattr(source, "controller_id", None)
    subject_key = _subject_event_key(trigger)
    type_word = condition.get("type")
    subtypes = [str(s).lower() for s in condition.get("subtypes") or []]
    nontoken = bool(condition.get("nontoken"))
    # "a creature **token** you control deals combat damage to a player"
    # (Curiosity Crafter) — the positive mirror of ``nontoken`` (RULE 111.9).
    want_token = bool(condition.get("is_token"))
    # "a **non-Human** creature you control attacks" (Winota) — the negated
    # mirror of ``subtypes``: the acting object must NOT have any of these
    # creature subtypes. Read off the event's live subtypes (ATTACKS keeps
    # the object on the battlefield, RULE 508.3), fail-closed if unknowable.
    excluded_subtypes = [s.lower() for s in condition.get("excluded_subtypes") or []]
    # RULE 701.15b: a *designation* filter on the acting object rather than a
    # characteristic — "whenever a **goaded** creature attacks" (Vengeful
    # Ancestor), "whenever a **goaded attacking or blocking** creature dies"
    # (Baeloth Barrityl). Read live off the board where it can be, and off the
    # event where it can't (a DIES event's object has already left, RULE
    # 400.7, so `RulesEngine`'s DIES firing snapshots both keys).
    goaded = bool(condition.get("goaded"))
    in_combat = bool(condition.get("in_combat"))
    wants_you = condition.get("controller") == "you"
    # "during each OTHER player's untap step" (Seedborn Muse) — the
    # mirror image of ``"you"``: the event's player must be someone
    # *besides* this ability's own controller.
    # RULE 102.2: without teams, every other player is an opponent, so "an opponent" (Karazikar, Valgavoth) is the same
    # scope; it used to fall through and match every player, the ability's own controller included.
    wants_not_you = condition.get("controller") in ("not_you", "opponent")
    wants_owner_you = condition.get("owner") == "you"
    # RULE 400.3 (PAR-235): "put into an opponent's graveyard" -- the card's *owner* is not this ability's controller.
    wants_owner_not_you = condition.get("owner") == "not_you"
    other_only = bool(condition.get("other"))
    # RULE 603.1 recipient-scoped "you control" (Rite of Passage's "a
    # creature you control is dealt damage") needs `target_controller_id`
    # (`RulesEngine.deal_damage`), the recipient's own controller, not
    # `source_controller_id`'s — same ``condition["recipient"]`` marker
    # `_subject_event_key` reads.
    if trigger.get("event") == "DAMAGE" and condition.get("recipient"):
        controller_key = "target_controller_id"
    else:
        controller_key = _GROUP_CONTROLLER_EVENT_KEYS.get(trigger.get("event"), "controller_id")
    # "Whenever a Human deals damage to **you**, …" (Mikaeus, the
    # Unhallowed) — unlike ``condition["recipient"]``/``target_controller_
    # id`` above (a *permanent* recipient's controller — "a creature you
    # control is dealt damage"), the recipient here is the player
    # directly: `RulesEngine.deal_damage`'s DAMAGE event stamps
    # ``target_id`` as the player's own id and ``target_controller_id`` as
    # `None` for a player target (a player has no controller), so that key
    # can never match a player recipient. Checked separately rather than
    # folded into ``controller_key`` so a permanent-recipient condition and
    # a player-recipient one never get confused for each other.
    wants_recipient_you = bool(condition.get("recipient_is_you"))
    # "…deals combat damage to **an opponent**" — a player recipient other than
    # this ability's controller; and "…to **a creature**" — an object recipient
    # read through the shared filter (a planeswalker is not a creature).
    wants_recipient_opponent = bool(condition.get("recipient_is_opponent"))
    # "…deals combat damage to **that player** this turn" (Great Train Heist): the one player a `create_turn_trigger`
    # target baked in (RULE 603.7c), not "an opponent" in general.
    recipient_player_id = condition.get("recipient_player_id_override")
    recipient_filter = condition.get("recipient_filter")
    # RULE 702.122c: "whenever a Vehicle crewed by ~ this turn attacks"
    # (Balthier and Fran) — a filter on the acting object's own state
    # (`GameObject.crewed_by_ids`, stamped when a creature is tapped to pay
    # a Crew cost), the same "read the board, not the event" idiom the
    # goaded/in-combat filters below already use, just keyed on this
    # ability's own source rather than a designation.
    want_crewed_by_self = bool(condition.get("crewed_by_self"))
    # "Whenever a player taps a **nonbasic** land for mana, …" (Burning
    # Earth) — a supertype, not a main type (`object_types`) or a subtype
    # (after the printed em dash), so it needs its own live board check
    # rather than either existing filter above.
    want_nonbasic = bool(condition.get("nonbasic"))
    # RULE 903.3: "whenever this creature or a commander you control attacks alone" (Ironsoul Enforcer) — the acting
    # object is a commander, read off the live board like `nonbasic` (the attacker is still on the battlefield).
    want_commander = bool(condition.get("commander"))
    # "Whenever a **nonland** creature/permanent you control dies, …"
    # (Beifong's Bounty Hunters) — a negated main type on the acting object.
    # Checked against the DIES event's snapshotted ``object_types`` (the
    # object has left the battlefield by the time this runs, RULE 400.7),
    # with the same live-lookup fallback the ``type`` filter uses.
    want_nonland = bool(condition.get("nonland"))
    # "whenever a **green** creature dies"/"…enters" (Bereavement, the RTR
    # Denizen cycle, PAR-117) — a WUBRG letter, checked the same "event
    # snapshot, live-board fallback" way as `tword`/`want_nonland` above.
    # RULE 400.7: a DIES/LEAVES_BATTLEFIELD event snapshots ``colors``
    # (`damage_death_mixin.py`'s DIES firing) since a live re-lookup after
    # the object has left the battlefield would find nothing; every other
    # event kind this filter can appear on (ENTERS_BATTLEFIELD, ATTACKS, …)
    # keeps the object around, so the live fallback covers those instead.
    want_color = condition.get("color")
    # "whenever a creature with power `<n>` or `<less/greater>` `<verb>`"
    # (Kavu Lair, PAR-117) — read live off the board: every verb this filter
    # can appear on (ENTERS_BATTLEFIELD, ATTACKS) keeps the acting object on
    # the battlefield when the condition is checked, unlike DIES's colour
    # filter above (RULE 400.7), so no event snapshot is needed here.
    want_min_power = condition.get("min_power")
    want_max_power = condition.get("max_power")
    # "whenever a creature attacks **you**" (Hissing Miasma, PAR-117) —
    # RULE 506.4's defending-player scope: the ATTACKS event's own
    # ``defending_player_id`` (already read by `attacked_player_lowest_
    # life_predicate`'s trigger-level gate, MEC-28) must equal this
    # ability's own controller. Distinct from ``recipient_is_you`` below,
    # which reads a DAMAGE event's player-recipient fields — a different
    # event shape entirely.
    want_attacks_you = bool(condition.get("attacks_you"))
    # PAR-117: "whenever a creature attacks you **or a planeswalker you
    # control**" (Blood Reckoning). `declare_attackers` stamps the
    # defending planeswalker's controller into the same event field it uses
    # for a directly-attacked player; it deliberately does *not* treat a
    # battle protected by that player as a planeswalker.
    want_attacks_you_or_planeswalker = bool(condition.get("attacks_you_or_planeswalker"))
    want_attacks_enchanted_player = bool(condition.get("attacks_enchanted_player"))
    # PAR-120: "attacks 1 of your opponents" (Calculating Lich) — *any*
    # living opponent of this ability's controller, not one fixed player
    # (``attacks_you``'s own check), so this only rejects a defender that
    # either doesn't exist or *is* the controller.
    want_attacks_opponent = bool(condition.get("attacks_opponent"))
    # RULE 603.1 Panharmonicon-shaped self-recursion guard (MEC-43 round
    # 4D, Kodama of the East Tree — "if it wasn't put onto the
    # battlefield with this ability"): the acting object's own live
    # `GameObject.entered_via_ability_id` (stamped by `RulesEngine.
    # _apply_chosen_object`'s ``"hand_to_battlefield"`` action) must not
    # equal this ability's own source — the same "read the board, keyed
    # on this ability's own source" idiom `crewed_by_self` uses above.
    # Fails *open* (doesn't reject) when the guard can't be confirmed —
    # the printed default is "wasn't put here", so an inconclusive lookup
    # shouldn't silently suppress an otherwise-legal trigger.
    want_not_entered_via_self = bool(condition.get("not_entered_via_self"))
    # MEC-49: "whenever a creature **dealt damage by ~ this turn** dies, …"
    # (Baron Sengir, Abattoir Ghoul) — the acting object's `instance_id`
    # must be in `GameState.creatures_damaged_by_source_this_turn` keyed
    # under this ability's own source. A pure history lookup (the object is
    # gone by DIES), keyed on this ability's source like `crewed_by_self`.
    want_damaged_by_self = bool(condition.get("damaged_by_source_this_turn"))
    # "…by **enchanted creature**" (Vampiric Embrace) — the damage source is
    # this Aura's host, not the Aura itself.
    damaged_by_via_attached = bool(condition.get("via_attached"))
    # "whenever a creature [you control / an opponent controls] **with a
    # -1/-1 counter on it** dies" (the -1/-1 & +1/+1 aristocrats archetype
    # — Necroskitter, Skyclave Shadowcat, The Scorpion God, …). Read off
    # the DIES event's snapshotted ``counters`` (RULE 400.7 — the object is
    # gone), with a live-board fallback for verbs that keep the object
    # around (ATTACKS &c.). ``has_counter_kind`` names the counter kind;
    # ``has_counter`` is the kindless "with a counter on it".
    want_has_counter = bool(condition.get("has_counter"))
    want_has_counter_kind = condition.get("has_counter_kind")
    #: "creatures that are enchanted by an Aura you control" (Killian,
    #: Decisive Mentor, PAR-60).
    want_enchanted_by_your_aura = bool(condition.get("enchanted_by_your_aura"))
    # PAR-119: one structured `combat.matches_object_filter` dict describing the
    # acting object ("nontoken", "with power 4 or greater", "a Goblin", …) —
    # what the per-property keys above each re-spell one axis of. Read off the
    # live object, or off the event's last-known snapshot for a departure.
    want_filter = condition.get("filter")
    departed = trigger.get("event") in _DEPARTURE_EVENTS
    # RULE 701.44a/b: an EXPLORED event records whether the revealed card
    # was a land, allowing Nicanzil-shaped "explores a land/nonland card"
    # triggers to distinguish the two outcomes.
    explore_found_land = condition.get("explore_found_land")

    def _group_ok(
        event: Any,
        context: Any,
        iid=instance_id,
        cid=controller_id,
        tword=type_word,
        stypes=subtypes,
        excl_stypes=excluded_subtypes,
        want_nontoken=nontoken,
        want_commander=want_commander,
        want_token=want_token,
        you=wants_you,
        not_you=wants_not_you,
        owner_you=wants_owner_you,
        owner_not_you=wants_owner_not_you,
        other=other_only,
        ckey=controller_key,
        skey=subject_key,
        want_goaded=goaded,
        want_in_combat=in_combat,
        want_recipient_you=wants_recipient_you,
        want_crewed_by_self=want_crewed_by_self,
        want_nonbasic=want_nonbasic,
        want_nonland=want_nonland,
        want_color=want_color,
        want_min_power=want_min_power,
        want_max_power=want_max_power,
        want_attacks_you=want_attacks_you,
        want_attacks_you_or_planeswalker=want_attacks_you_or_planeswalker,
        want_attacks_enchanted_player=want_attacks_enchanted_player,
        want_attacks_opponent=want_attacks_opponent,
        want_not_entered_via_self=want_not_entered_via_self,
        want_damaged_by_self=want_damaged_by_self,
        damaged_by_via_attached=damaged_by_via_attached,
        want_has_counter=want_has_counter,
        want_has_counter_kind=want_has_counter_kind,
        want_enchanted_by_your_aura=want_enchanted_by_your_aura,
        want_explore_found_land=explore_found_land,
        want_filter=want_filter,
        departed=departed,
        filter_source=source,
        want_recipient_opponent=wants_recipient_opponent,
        want_recipient_filter=recipient_filter,
        want_recipient_player_id=recipient_player_id,
    ) -> bool:
        # RULE 109.5: "you" is this ability's current controller, including
        # after a control change or a cloned state reuses the predicate.
        live_source = context.state.find_object(iid) if context is not None else None
        if live_source is not None and not getattr(context, "controller_fixed", False):
            # RULE 108.4/109.4: only a permanent or a spell has a controller; an ability of a card in any other
            # zone (a stolen card exiled by its granted ability) belongs to its owner.
            # An emblem has no zone: it is always controlled by its owner (RULE 114.2).
            cid = (live_source.controller_id
                   if getattr(live_source, "zone", Zone.BATTLEFIELD) in (Zone.BATTLEFIELD, Zone.STACK)
                   else live_source.owner_id)
        if want_explore_found_land is not None and event.get("found_land") is not want_explore_found_land:
            return False
        event_instance = event.get(skey)
        if other and (event_instance is None or event_instance == iid):
            return False
        if you and event.get(ckey) != cid:
            return False
        if not_you and event.get(ckey) == cid:
            return False
        if owner_you and event.get("owner_id") != cid:
            return False
        if owner_not_you and event.get("owner_id") in (None, cid):
            return False
        if want_recipient_you and not (event.get("is_player") and event.get("target_id") == cid):
            return False
        if want_recipient_opponent and not (
            event.get("is_player") and event.get("target_id") not in (None, cid)
        ):
            return False
        if want_recipient_player_id is not None and not (
            event.get("is_player") and event.get("target_id") == want_recipient_player_id
        ):
            return False
        if want_recipient_filter:
            from ..combat import matches_object_filter  # local: see `is_goaded` below

            state = getattr(context, "state", None)
            recipient = (
                state.find_object(event.get("target_id"))
                if state is not None and not event.get("is_player") and event.get("target_id") is not None
                else None
            )
            if recipient is None or not matches_object_filter(
                recipient, want_recipient_filter, reference=filter_source, state=state
            ):
                return False
        # "An opponent sacrifices a nontoken permanent…" (Tergrid, God of
        # Fright, MEC-43 round 4E) — unlike every prior caller, this is a
        # bare "nontoken `<any permanent>`" qualifier with *no* accompanying
        # subtype list, so it must be checked on its own rather than nested
        # inside the ``if stypes:`` block below (which only ever ran when a
        # subtype filter was *also* present, e.g. "another nontoken Zombie
        # or Mutant" — The Ghoul, Gunslinger).
        if want_nontoken and event.get("is_token"):
            return False
        if want_token:
            # The DAMAGE event carries no `is_token` for its *source*, so
            # re-derive it from the still-live acting object (a creature that
            # just dealt combat damage is on the battlefield, RULE 510.2).
            tok = event.get("is_token")
            if tok is None and event_instance is not None:
                state = getattr(context, "state", None)
                obj = state.find_object(event_instance) if state is not None else None
                tok = bool(getattr(obj, "is_token", False)) if obj is not None else None
            if not tok:
                return False
        if tword and tword != "permanent":
            types = event.get("object_types")
            if types is None and event_instance is not None:
                state = getattr(context, "state", None)
                obj = state.find_object(event_instance) if state is not None else None
                types = sorted(obj.type_words) if obj is not None else None
            if not types:
                return False
            # "an ability of a **creature or land**…" (MEC-43 round 2,
            # Runic Armasaur, hand-authored) — `tword` a list means "any of
            # these", the OR sibling of the single-string check below;
            # every parser-emitted condition still passes a bare string.
            words = tword if isinstance(tword, (list, tuple)) else (tword,)
            matched = False
            for word in words:
                if word.startswith("non"):
                    # "whenever you tap a **nonland** permanent for mana"
                    # (Kinnan) — a negated main type, the only shape the
                    # positive `word in types` test can't express.
                    if word[3:] not in types:
                        matched = True
                        break
                elif word in types:
                    matched = True
                    break
            if not matched:
                return False
        if stypes:
            event_subtypes = event.get("subtypes")
            if event_subtypes is None and event_instance is not None:
                state = getattr(context, "state", None)
                obj = state.find_object(event_instance) if state is not None else None
                event_subtypes = _card_subtypes(obj.card) if obj is not None else None
            if not event_subtypes or not any(s in event_subtypes for s in stypes):
                return False
        if excl_stypes:
            event_subtypes = event.get("subtypes")
            if event_subtypes is None and event_instance is not None:
                state = getattr(context, "state", None)
                obj = state.find_object(event_instance) if state is not None else None
                event_subtypes = _card_subtypes(obj.card) if obj is not None else None
            if event_subtypes is None:
                return False  # can't confirm the negation — fail closed
            lowered = {str(s).lower() for s in event_subtypes}
            if any(e in lowered for e in excl_stypes):
                return False
        if want_commander:
            state = getattr(context, "state", None)
            obj = state.find_object(event_instance) if state is not None and event_instance is not None else None
            if obj is None or not getattr(obj, "is_commander", False):
                return False
        if want_nonbasic:
            if event_instance is None:
                return False
            state = getattr(context, "state", None)
            obj = state.find_object(event_instance) if state is not None else None
            if obj is None or obj.has_supertype("basic"):
                return False
        if want_nonland:
            types = event.get("object_types")
            if types is None and event_instance is not None:
                state = getattr(context, "state", None)
                obj = state.find_object(event_instance) if state is not None else None
                types = sorted(obj.type_words) if obj is not None else None
            if types is None or "land" in types:
                return False
        if want_color:
            colors = event.get("colors")
            if colors is None and event_instance is not None:
                state = getattr(context, "state", None)
                obj = state.find_object(event_instance) if state is not None else None
                colors = sorted(obj.colors) if obj is not None else None
            if not colors or want_color not in colors:
                return False
        if want_min_power is not None or want_max_power is not None:
            if event_instance is None:
                return False
            state = getattr(context, "state", None)
            obj = state.find_object(event_instance) if state is not None else None
            if obj is None:
                return False
            power = obj.power or 0
            if want_min_power is not None and power < want_min_power:
                return False
            if want_max_power is not None and power > want_max_power:
                return False
        if want_attacks_you and event.get("defending_player_id") != cid:
            return False
        if want_attacks_you_or_planeswalker and event.get("defending_player_id") != cid:
            return False
        if want_attacks_enchanted_player:
            state = getattr(context, "state", None)
            source = state.find_object(iid) if state is not None and iid is not None else None
            if source is None or event.get("defending_player_id") != source.attached_to:
                return False
        if want_attacks_opponent:
            defender_id = event.get("defending_player_id")
            if defender_id is None or defender_id == cid:
                return False
        if want_crewed_by_self:
            if iid is None or event_instance is None:
                return False
            state = getattr(context, "state", None)
            obj = state.find_object(event_instance) if state is not None else None
            if obj is None or iid not in (getattr(obj, "crewed_by_ids", None) or []):
                return False
        if want_not_entered_via_self and iid is not None and event_instance is not None:
            state = getattr(context, "state", None)
            obj = state.find_object(event_instance) if state is not None else None
            if obj is not None and getattr(obj, "entered_via_ability_id", None) == iid:
                return False
        if want_damaged_by_self:
            if iid is None or event_instance is None:
                return False
            state = getattr(context, "state", None)
            source_id = iid
            if damaged_by_via_attached:
                aura = state.find_object(iid) if state is not None else None
                source_id = getattr(aura, "attached_to", None)
                if source_id is None:
                    return False
            hit_by = (
                getattr(state, "creatures_damaged_by_source_this_turn", {}).get(event_instance, ())
                if state is not None else ()
            )
            if source_id not in hit_by:
                return False
        if want_goaded or want_in_combat:
            snapshot_goaded = event.get("goaded")
            snapshot_combat = event.get("in_combat")
            if snapshot_goaded is None or snapshot_combat is None:
                state = getattr(context, "state", None)
                obj = (
                    state.find_object(event_instance)
                    if state is not None and event_instance is not None else None
                )
                if obj is None:
                    return False
                from ..combat import is_goaded  # local: combat imports models lazily too

                if snapshot_goaded is None:
                    snapshot_goaded = is_goaded(obj)
                if snapshot_combat is None:
                    snapshot_combat = bool(
                        getattr(obj, "attacking", False)
                    ) or getattr(obj, "blocking", None) is not None
            if want_goaded and not snapshot_goaded:
                return False
            if want_in_combat and not snapshot_combat:
                return False
        if want_has_counter or want_has_counter_kind:
            ctrs = event.get("counters")
            if ctrs is None and event_instance is not None:
                state = getattr(context, "state", None)
                obj = state.find_object(event_instance) if state is not None else None
                ctrs = dict(getattr(obj, "counters", {}) or {}) if obj is not None else None
            if not ctrs:
                return False
            if want_has_counter_kind and int(ctrs.get(want_has_counter_kind, 0)) <= 0:
                return False
            if want_has_counter and not any(int(v) > 0 for v in ctrs.values()):
                return False
        # "whenever one or more creatures that are enchanted by an Aura you
        # control attack, …" (Killian, Decisive Mentor, PAR-60) — the acting
        # object (still on the battlefield for ATTACKS, RULE 508.3) must have
        # at least one Aura attached whose controller is this ability's
        # controller.
        if want_enchanted_by_your_aura:
            state = getattr(context, "state", None)
            if state is None or event_instance is None:
                return False
            if not any(
                getattr(o, "attached_to", None) == event_instance
                and o.has_subtype("aura")
                and o.controller_id == cid
                for o in state.battlefield
            ):
                return False
        if want_filter:
            from ..combat import matches_object_filter  # local: see `is_goaded` above

            state = getattr(context, "state", None)
            acting = (
                state.find_object(event_instance)
                if state is not None and event_instance is not None else None
            )
            if acting is None:
                return False
            if departed:
                acting = _LastKnownObject(acting, event)
            if not matches_object_filter(acting, want_filter, reference=filter_source, state=state):
                return False
        return True

    if condition.get("controller") == ENCHANTED_PLAYER_CONTROLLER:
        # RULE 303.4m: "a land enchanted player controls enters" (Curse of the Restless Dead) -- the acting object's controller
        # is the player this Aura is attached to, read live off the Aura (it can be re-attached) like the player subject.
        inner, ckey = _group_ok, controller_key

        def _enchanted_controller_ok(event: Any, context: Any, iid=instance_id, src=source) -> bool:
            state = getattr(context, "state", None)
            live_source = state.find_object(iid) if state is not None else src
            host = getattr(live_source, "attached_to", None)
            return host is not None and event.get(ckey) == host and inner(event, context)

        return _enchanted_controller_ok

    return _group_ok


#: The events that report an object as it was when it left play or its zone —
#: their payload is the last-known information (RULE 603.10a) a filter must read
#: rather than the object's graveyard self. A discarded card is snapshotted for
#: its printed types alone: a card in a graveyard is never a "permanent".
_DEPARTURE_EVENTS = frozenset({"DIES", "LEAVES_BATTLEFIELD", "SACRIFICE", "DISCARD_CARD"})


class _LastKnownObject:
    """``obj`` as it was when a departure event fired (RULE 400.7/603.10a).

    Delegates every attribute to the live object except the characteristics the
    event snapshotted (`RulesEngine`'s DIES/LEAVES firing), so one structured
    filter (`combat.matches_object_filter`) answers a "whenever a creature with
    power 4 or greater dies" without a per-property snapshot key.
    """

    __slots__ = ("_obj", "_snapshot")

    def __init__(self, obj: Any, event: Any) -> None:
        snapshot: dict[str, Any] = {}
        # RULE 603.10a: "attacking" is read as the permanent last was (PAR-235, Kithkin Mourncaller).
        for key in ("power", "toughness", "is_token", "attacking"):
            if event.get(key) is not None:
                snapshot[key] = event.get(key)
        if event.get("counters") is not None:
            snapshot["counters"] = dict(event.get("counters"))
        if event.get("colors") is not None:
            snapshot["colors"] = set(event.get("colors"))
        if event.get("object_types") is not None:
            snapshot["type_words"] = set(event.get("object_types"))
        object.__setattr__(self, "_obj", obj)
        object.__setattr__(self, "_snapshot", snapshot)

    def __getattr__(self, name: str) -> Any:
        snapshot = object.__getattribute__(self, "_snapshot")
        if name in snapshot:
            return snapshot[name]
        return getattr(object.__getattribute__(self, "_obj"), name)


#: `EffectRegistry` types whose whole point is returning the source card from its
#: owner's graveyard — the marker that its trigger functions *from the graveyard*.
_SELF_GRAVEYARD_RETURN_TYPES = frozenset(
    {"return_self_from_graveyard", "return_self_from_graveyard_to_hand"}
)


def _returns_self_from_graveyard(effect: Any) -> bool:
    """Whether ``effect`` returns its own source from the graveyard, directly or as
    the payoff of "you may pay {cost}. If you do, return this card …" (RULE 113.6k
    — Unconventional Tactics, Killian's Confidence), whose payoff `PayCostThenEffect`
    keeps as serialized specs rather than as a built effect."""
    if isinstance(
        effect, (ReturnSelfFromGraveyardToBattlefieldEffect, ReturnSelfFromGraveyardToHandEffect)
    ):
        return True
    return any(
        spec.get("type") in _SELF_GRAVEYARD_RETURN_TYPES
        for spec in getattr(effect, "inner_specs", None) or []
    )


def _card_subtypes(card: Any) -> list[str]:
    """Lowercase subtype words after a printed type line's em dash."""
    type_line = str(getattr(card, "type_line", "") or "")
    return type_line.partition("—")[2].strip().lower().split()


def _any_attacking_matches(
    context: Any, controller_id: Any, group_filter: dict[str, Any]
) -> bool:
    """RULE 508.3a: does ``controller_id`` have at least one *currently
    attacking* creature matching ``group_filter`` (`object_trigger_head.
    _parse_group_attack_head`'s ``{"excluded_subtypes": [...]}`` /
    ``{"type": ...}`` / ``{"is_suspected": True}`` shape)? — the live check for a batch attack trigger
    whose `PLAYER_ATTACKED` aggregate names only the attacking player."""
    state = getattr(context, "state", None)
    if state is None:
        return False
    excluded = [s.lower() for s in group_filter.get("excluded_subtypes") or []]
    want_type = group_filter.get("type")
    want_suspected = bool(group_filter.get("is_suspected"))
    # PAR-148: "one or more Goblins and/or Orcs you control attack" — the attacker has any of the subtypes
    # (RULE 205.3m; derived, so a changeling or a granted type counts).
    subtypes_any = group_filter.get("subtypes_any") or []
    object_filter = group_filter.get("object_filter") or None
    if object_filter:
        from ..combat import matches_object_filter  # function-scoped: see combat.py
    for obj in state.battlefield:
        if not getattr(obj, "attacking", False):
            continue
        if getattr(obj, "controller_id", None) != controller_id:
            continue
        if want_type and want_type not in {t.lower() for t in getattr(obj, "type_words", ())}:
            continue
        # RULE 508.3a / 701.60 (Clandestine Meddler): "whenever one or more
        # **suspected** creatures you control attack, …".
        if want_suspected and not getattr(obj, "is_suspected", False):
            continue
        if subtypes_any:
            from .. import continuous  # function-scoped, as the other layer-engine reads here

            if not any(continuous.has_subtype(obj, s) for s in subtypes_any):
                continue
        if excluded:
            obj_subs = {s.lower() for s in _card_subtypes(getattr(obj, "card", None))}
            if any(e in obj_subs for e in excluded):
                continue
        # PAR-207: "one or more creatures you control **with flying** attack" -- any other noun-phrase quality is
        # the ordinary object filter, read against the live attacker.
        if object_filter and not matches_object_filter(obj, object_filter, state=state):
            continue
        return True
    return False


def _batch_members(
    trigger: dict[str, Any], source: Optional[Any]
) -> Callable[[Any, Any], list[Any]]:
    """RULE 603.2c: the members of an `EVENT_BATCH` this batch trigger counts.

    ``trigger["batch"]`` is ``{"of": <per-object EventType name>, "min": N}``; every
    other key is the ordinary per-object trigger ("a creature you control dies", its
    filters and tails), so the member test is exactly `_trigger_condition` for that
    event — a batch head adds a count, never a second vocabulary.
    """
    batch = trigger["batch"]
    of = str(batch.get("of", ""))
    member_trigger = {k: v for k, v in trigger.items() if k != "batch"}
    # A batch announced under its own name (damage split by recipient) still holds the ordinary events.
    member_trigger["event"] = str(batch.get("member_event", of))
    member_ok = _trigger_condition(member_trigger, source)

    def _members(event: Any, context: Any, of=of, ok=member_ok) -> list[Any]:
        if event.get("batch_of") != of:
            return []
        return [m for m in (event.get("members") or []) if ok is None or ok(m, context)]

    return _members


def _batch_condition(
    trigger: dict[str, Any], source: Optional[Any]
) -> Callable[[Any, Any], bool]:
    """"Whenever one / N or more `<objects>` `<verb>`" — at least ``min`` members match."""
    members = _batch_members(trigger, source)
    need = max(1, int(trigger["batch"].get("min", 1) or 1))

    # RULE 603.4 / 601.2h: "...enter, if none of them were cast or no mana was spent to cast them" (Satoru, the
    # Infiltrator) -- a gate on the whole matched batch: no member may be a spell that had mana spent on it.
    none_cast_with_mana = bool(trigger["batch"].get("none_cast_with_mana"))

    def _batch_ok(event: Any, context: Any, members=members, need=need) -> bool:
        matched = members(event, context)
        if none_cast_with_mana and any(
            m.get("cast_from_zone") is not None and int(m.get("mana_spent_to_cast") or 0) > 0 for m in matched
        ):
            return False
        return len(matched) >= need

    return _batch_ok


def _contributor_members(
    trigger: dict[str, Any], source: Optional[Any]
) -> Callable[[Any, Any], list[Any]]:
    """RULE 510.2 / 603.2c: the creatures of one combat-damage batch this trigger counts.

    `EventType.CREATURES_DEALT_COMBAT_DAMAGE_TO_PLAYER` names its contributors
    (``contributor_ids``/``contributor_amounts``); each is re-read as the per-creature
    ``DAMAGE`` event it stands for ("a creature you control deals combat damage to a
    player"), so the head's condition and filters are exactly the single-creature
    trigger's — the same "a batch adds a count, never a second vocabulary" rule as
    `_batch_members`. The contributors are still on the battlefield: the aggregate
    fires after the step's damage, before state-based actions (RULE 510.2/704.3).
    """
    member_trigger = {k: v for k, v in trigger.items() if k != "contributors"}
    member_trigger["event"] = "DAMAGE"
    member_trigger["filter"] = {"combat": True, "is_player": True}
    member_ok = _trigger_condition(member_trigger, source)

    opponents_batch = bool(trigger.get("opponents_batch"))

    def _members(event: Any, context: Any, ok=member_ok) -> list[Any]:
        ids = event.get("contributor_ids") or []
        amounts = event.get("contributor_amounts") or [None] * len(ids)
        if opponents_batch:
            # MEC-104: "…to one or more of your opponents" counts the step's hits on every
            # opponent of this ability's controller, not only the pair this event names.
            me = getattr(source, "controller_id", None)
            hits = [h for h in (event.get("hits") or []) if h.get("target_id") not in (None, me)]
        else:
            hits = [{"target_id": event.get("target_id"), "ids": ids, "amounts": amounts}]
        members = [
            GameEvent(
                "DAMAGE", source_id=iid, source_controller_id=event.get("player_id"),
                target_id=hit["target_id"], is_player=True, combat=True, amount=amount,
            )
            for hit in hits
            for iid, amount in zip(hit["ids"], hit["amounts"])
        ]
        return [m for m in members if ok is None or ok(m, context)]

    return _members


def _contributor_condition(
    trigger: dict[str, Any], source: Optional[Any]
) -> Callable[[Any, Any], bool]:
    """"Whenever `<n>` or more `<creatures>` deal combat damage to a player"."""
    members = _contributor_members(trigger, source)
    need = max(1, int(trigger["contributors"].get("min", 1) or 1))

    opponents_batch = bool(trigger.get("opponents_batch"))

    def _contributors_ok(event: Any, context: Any, members=members, need=need) -> bool:
        threshold = trigger.get('recipient_life_lost_less_than')
        if threshold is not None:
            # RULE 603.4: Lolth's intervening-if measures the damaged player's turn.
            lost = context.state.life_lost_this_turn.get(event.get('target_id'), 0)
            if lost >= threshold:
                return False
        matched = members(event, context)
        if len({m.get("source_id") for m in matched}) < need:
            return False
        # MEC-104: one trigger for the step — only the pair naming the first opponent hit passes.
        return not opponents_batch or event.get("target_id") == matched[0].get("target_id")

    return _contributors_ok


def _attacked_player_ids(event: Any) -> list[str]:
    """The player(s) a combat event says were attacked: `PLAYER_ATTACKED` names one
    (``defending_player_id``), `ATTACKERS_DECLARED` the whole declaration's
    (``defending_player_ids``)."""
    single = event.get("defending_player_id")
    if single is not None:
        return [single]
    return list(event.get("defending_player_ids") or [])


#: Trigger keys that read the creatures on the other side of a block, so the head is per relation, not per blocker.
_BLOCK_RELATION_KEYS = ("related_filter", "related_min", "related_to_source", "per_blocked_creature")
#: Subject filter keys that make a `BLOCKS` head a per-blocker view of an attacker's blockers (RULE 509.3d).
_PER_BLOCKER_FILTER_KEYS = ("blocking_source", "blocking_attached_host")


def _blocks_once_per_blocker(trigger: dict[str, Any]) -> bool:
    """RULE 509.3a: a plain "whenever <creature> blocks" head (no relation to the creature blocked, no 509.3b / 509.3d
    reading) is one trigger per blocker however many creatures it blocks."""
    if any(trigger.get(key) for key in _BLOCK_RELATION_KEYS):
        return False
    subject_filter = (trigger.get("condition") or {}).get("filter") or {}
    return not any(subject_filter.get(key) for key in _PER_BLOCKER_FILTER_KEYS)


def _trigger_condition(
    trigger: dict[str, Any], source: Optional[Any]
) -> Optional[Callable[[Any, Any], bool]]:
    """The extra `TriggeredAbility.check_trigger` predicate a trigger spec needs.

    Composes independent predicates so a trigger can be scoped by any
    combination the spec sets:

    * ``"condition"`` — RULE 603.1's trigger subject ("self" or a "group"
      filter), the oracle-text segmenter's own scoping — see
      `_subject_condition`.
    * ``"chapter"`` — a Saga (or Class) chapter/level ability must fire only
      for *its own* source (scoped by the event's ``instance_id``, the same
      convention `continuous._granted_trigger_condition` uses) and only at
      the specific counter number(s) its chapter/level line names — a single
      ``SAGA_CHAPTER``/``CLASS_LEVEL`` event otherwise looks identical for
      every instance on the battlefield and every chapter/level on the card.
    * ``"min_level"``/``"max_level"``/``"level_counter"`` — a Leveler tier's
      own triggered ability (RULE 711, e.g. "whenever ~ attacks, it gets
      +1/+0" restricted to ``LEVEL 2-6``) must fire only while the source's
      own counter (``level`` by default) is currently in that tier's range —
      unlike ``chapter``, this checks the source's *current* state, not the
      triggering event's payload.
    * ``"filter"`` — a small exact-match dict AND-ed onto the event's own
      payload (``{k: v}`` means ``event.get(k) == v``). Exists so a single
      broad `EventType` can drive several genuinely different triggers: RULE
      120.3's "deals combat damage to a player" (Sword-cycle/Bloodforged
      Battle-Axe/Rogue's Gloves-shaped) is just `EventType.DAMAGE` filtered
      to ``{"combat": True, "is_player": True}`` — Kaldra Compleat's "deals
      combat damage to a *creature*" is the same event with ``{"combat":
      True, "is_player": False}`` instead. Both fields are only reliably
      present on the event `RulesEngine.deal_damage` broadcasts (see its
      ``copy_with`` comment) — a hand-built/older event missing a filtered
      key fails closed (``None != True``), never over-fires.
    """
    if trigger.get("batch"):
        return _batch_condition(trigger, source)
    if trigger.get("contributors"):
        return _contributor_condition(trigger, source)

    predicates: list[Callable[[Any, Any], bool]] = []

    if trigger.get("first_source_ability_each_turn"):
        source_id = getattr(source, "instance_id", None)

        def _first_source_ability(event, context, iid=source_id):
            visit = event.get("ability_source_incarnation")
            live_source = context.state.find_object(iid)
            if live_source is None or live_source.zone_incarnation != visit:
                return False
            # RULE 603.2: one shared history across activated and triggered
            # abilities, including earlier occurrences before this grant.
            # Nested notifications must not change whether the SAME event
            # was first for a second instance of the granted ability.
            reached_event = False
            for entry in context.state.events_this_turn():
                if entry is event:
                    reached_event = True
                    continue
                if (reached_event and entry.type in (
                        EventType.ACTIVATED_ABILITY, EventType.MANA_ABILITY_ACTIVATED, EventType.ABILITY_TRIGGERED)
                        and entry.get("instance_id") == iid
                        and entry.get("ability_source_incarnation") == visit):
                    return False
            return reached_event

        predicates.append(_first_source_ability)

    subject_ok = _subject_condition(trigger, source)
    if subject_ok is not None:
        predicates.append(subject_ok)

    if trigger.get("graveyard_owner") in ("you", "opponent"):
        # "one or more [creature | artifact and/or creature] cards leave your
        # graveyard" — one card must be both yours and of a named type (PAR-119).
        # PAR-245: "a creature card leaves an opponent's graveyard" -- the owner is anyone but the controller (RULE 404.1).
        left_types = frozenset(trigger.get("left_graveyard_types") or ())
        owner_is_opponent = trigger.get("graveyard_owner") == "opponent"

        def _your_graveyard_exit_ok(event: Any, context: Any, src=source, types=left_types,
                                    opponent=owner_is_opponent) -> bool:
            controller_id = getattr(src, "controller_id", None)
            return controller_id is not None and any(
                ((card.get("graveyard_owner_id") != controller_id) if opponent
                 else (card.get("graveyard_owner_id") == controller_id))
                and (not types or bool(types & set(card.get("object_types") or ())))
                for card in (event.get("cards") or [])
            )

        predicates.append(_your_graveyard_exit_ok)

    # PAR-97 / RULE 701.13: one ``CARDS_MILLED`` event represents the full
    # milling instruction.  A typed “one or more … cards” trigger therefore
    # checks the LKI snapshots, never the post-trigger graveyard (which a
    # prior trigger may already have changed).
    milled_card_type = trigger.get("milled_card_type")
    if trigger.get("event") == "CARDS_MILLED" and not trigger.get("milled_nonland"):
        # RULE 614.1 / 603.6c: "whenever one or more cards are put into your graveyard from your library" does not
        # see a milled card a graveyard replacement exiled instead (Rest in Peace); only the "are milled" form
        # (`milled_nonland`, RULE 701.17c) still does.
        def _reached_graveyard(card: dict[str, Any]) -> bool:
            return card.get("to_zone", MILLED_GRAVEYARD_ZONE) == MILLED_GRAVEYARD_ZONE

        predicates.append(lambda event, context: any(_reached_graveyard(c) for c in (event.get("cards") or [])))
    if milled_card_type:
        wanted_milled_type = str(milled_card_type).lower()

        def _milled_type_ok(event: Any, context: Any, wanted=wanted_milled_type) -> bool:
            cards = event.get("cards")
            if cards is not None:
                return any(wanted in card.get("object_types", ())
                           and card.get("to_zone", MILLED_GRAVEYARD_ZONE) == MILLED_GRAVEYARD_ZONE for card in cards)
            return wanted in (event.get("object_types") or ())

        predicates.append(_milled_type_ok)

    if trigger.get("milled_nonland"):
        # PAR-231, RULE 701.13 / 603.2c: "whenever 1 or more nonland cards are milled" -- any player's milling
        # instruction (Scorchbeast's rulings), once however many nonland cards it moved.
        predicates.append(lambda event, context: int(event.get("nonland_count") or 0) >= 1)

    if trigger.get("milled_source"):
        source_id = getattr(source, "instance_id", None)

        def _milled_source_ok(event: Any, context: Any, iid=source_id) -> bool:
            return iid is not None and any(
                card.get("instance_id") == iid and card.get("to_zone", MILLED_GRAVEYARD_ZONE) == MILLED_GRAVEYARD_ZONE
                for card in (event.get("cards") or []))

        predicates.append(_milled_source_ok)

    if trigger.get("exile_creature_pool"):
        from ..effects.exile_creature_token_copy import matching_exile_members

        predicates.append(lambda event, context, src=source:
            bool(matching_exile_members(event, getattr(src, "controller_id", None))))

    # "Whenever one or more cards are put into exile from your library and/or
    # your graveyard, …" (Laelia, the Blade Reforged, PAR-60) — an
    # `EventType.EXILE` predicate keyed on the event's own ``from_zone``
    # (stamped by `RulesEngine.exile`) and the card's owner. Documented
    # simplification: `EXILE` fires per card, so this fires once per card
    # exiled from those zones rather than once per "one or more" batch —
    # exact for the single-card exiles that dominate (Laelia's own attack
    # trigger, impulse draws), an over-count only on a true mass exile.
    if trigger.get("exiled_from_your_library_or_graveyard"):
        def _exiled_from_your_lib_or_gy_ok(event: Any, context: Any, src=source) -> bool:
            controller_id = getattr(src, "controller_id", None)
            if controller_id is None:
                return False
            owner = event.get("owner_id")
            if owner is None:
                owner = event.get("player_id")
            return (
                owner == controller_id
                and event.get("from_zone") in ("library", "graveyard")
            )

        predicates.append(_exiled_from_your_lib_or_gy_ok)

    # PAR-231, RULE 111.1 / 406: "cards [you / an opponent owns] are put into exile" -- the
    # `EXILE` event's own ``is_token`` / ``owner_id`` (``player_id`` on the older direct-fire sites).
    if trigger.get("exile_cards_only"):
        predicates.append(lambda event, context: not event.get("is_token"))
    exile_owner = trigger.get("exile_owner")
    if exile_owner in ("you", "opponent"):
        def _exiled_card_owner_ok(event: Any, context: Any, src=source, scope=exile_owner) -> bool:
            controller_id = getattr(src, "controller_id", None)
            owner = event.get("owner_id")
            if owner is None:
                owner = event.get("player_id")
            if controller_id is None or owner is None:
                return False
            return (owner == controller_id) == (scope == "you")

        predicates.append(_exiled_card_owner_ok)

    if trigger.get("during_your_turn"):
        def _during_your_turn_ok(event: Any, context: Any, src=source) -> bool:
            state = getattr(context, "state", None)
            return getattr(getattr(state, "active_player", None), "id", None) == getattr(src, "controller_id", None)

        predicates.append(_during_your_turn_ok)

    # "…is put into a graveyard from anywhere **other than the battlefield**" (Syr
    # Konrad, Disa) — the negated origin of `PUT_INTO_GRAVEYARD`'s ``from_zone``.
    not_from_zone = trigger.get("from_zone_not")
    if not_from_zone:
        def _not_from_zone_ok(event: Any, context: Any, zone=str(not_from_zone)) -> bool:
            return event.get("from_zone") != zone

        predicates.append(_not_from_zone_ok)

    # "…entered from a graveyard or was cast from a graveyard" (Kotis, Sibsig Champion) — an enters event whose
    # origin zone, or the zone its spell was cast from, is this one.
    from_or_cast_from = trigger.get("from_zone_or_cast_from")
    if from_or_cast_from:
        def _from_or_cast_from_ok(event: Any, context: Any, zone=str(from_or_cast_from)) -> bool:
            return event.get("from_zone") == zone or event.get("cast_from_zone") == zone

        predicates.append(_from_or_cast_from_ok)

    predicates.extend(entry_origin_predicates(trigger))  # "if you didn't cast it from your hand" (Chainer)

    # "…is put into exile from the battlefield" (Psychomancer) — LEAVES_BATTLEFIELD's
    # ``to_zone`` is exactly this zone.
    to_zone = trigger.get("to_zone")
    if to_zone:
        def _to_zone_ok(event: Any, context: Any, zone=str(to_zone)) -> bool:
            return event.get("to_zone") == zone

        predicates.append(_to_zone_ok)

    # "…leaves the battlefield **without dying**" (Dour Port-Mage) — LEAVES_BATTLEFIELD's
    # ``to_zone`` isn't the graveyard; a move that doesn't stamp one isn't a death either.
    not_to_zone = trigger.get("to_zone_not")
    if not_to_zone:
        def _not_to_zone_ok(event: Any, context: Any, zone=str(not_to_zone)) -> bool:
            return event.get("to_zone") != zone

        predicates.append(_not_to_zone_ok)

    # "When ~ enters untapped" (PAR-207, RULE 614.1d) -- the source's own tapped status once its entry replacements
    # (an "enters tapped unless …" land) have run: the trigger is checked right after it is on the battlefield.
    if trigger.get("entered_untapped"):
        def _entered_untapped_ok(event: Any, context: Any, src=source) -> bool:
            # A group head ("an artifact or creature an opponent controls enters untapped", Charismatic Conqueror) asks
            # about the entering permanent the event names, not the ability's own source.
            entering = src
            if (trigger.get("condition") or {}).get("subject") == "group":
                entering = context.state.find_object(event.get("instance_id")) if context.state is not None else None
            return entering is not None and not bool(getattr(entering, "tapped", False))

        predicates.append(_entered_untapped_ok)

    # "…enter **without being played**" (Deep Gnome Terramancer) — RULE 305.1: only
    # `play_land` stamps ``played``; every other way onto the battlefield is "put".
    if trigger.get("not_played"):
        def _not_played_ok(event: Any, context: Any) -> bool:
            return not event.get("played")

        predicates.append(_not_played_ok)

    filt = trigger.get("filter")
    if filt:
        # ``by_you`` (Hapatra, Vizier of Poisons — "whenever **you** put one
        # or more -1/-1 counters on a creature") is causer-scoped rather
        # than an exact-match payload key: the counters' source must be this
        # ability's own controller (`EventType.COUNTER`'s
        # ``source_controller_id``). Popped out so it isn't fed to the
        # exact-match loop below.
        by_you = bool(filt.get("by_you"))
        # ``by_opponent`` (Archfiend of Spite -- "whenever a source **an opponent controls** deals damage to ~"): the
        # causer-scoped mirror of ``by_you`` (RULE 120.1: a source's controller is who "controls" the damage dealer).
        by_opponent = bool(filt.get("by_opponent"))
        recipient_is_placer = bool(filt.get('recipient_is_placer'))
        player_or_planeswalker = bool(filt.get("player_or_planeswalker"))
        # ``recipient_not_you`` (Generous Patron — "counters on a creature **you don't control**"): the counters'
        # recipient is controlled by someone other than this ability's controller.
        recipient_not_you = bool(filt.get("recipient_not_you"))
        # ``target_creature_you_control`` (Professor Hojo — "creatures you control become the target of …"): a `BECOMES_TARGET` event whose target is a
        # creature controlled by this ability's controller.
        target_creature_you_control = bool(filt.get("target_creature_you_control"))
        exact = {
            k: v for k, v in dict(filt).items()
            if k not in ("by_you", "by_opponent", "player_or_planeswalker", "recipient_not_you", "target_creature_you_control", "event_minimums",
                         "event_maximums", "ability_keyword_in", "recipient_is_placer")
        }
        event_minimums = dict(filt.get("event_minimums") or {})
        event_maximums = dict(filt.get("event_maximums") or {})  # PAR-147: "a 1 or 2" is min 1 + max 2

        # ``ability_keyword_in`` ("whenever you activate an eternalize or embalm ability"): the activation's printed
        # keyword label is any one of these (RULE 702.128/702.129), an exact match cannot say "either".
        keyword_in = frozenset(filt.get("ability_keyword_in") or ())

        def _filter_ok(
            event: Any, context: Any, f=exact, keywords_in=keyword_in, want_by_you=by_you, want_by_opponent=by_opponent,
            want_recipient_is_placer=recipient_is_placer,
            want_player_or_planeswalker=player_or_planeswalker, want_not_you=recipient_not_you,
            want_own_creature_target=target_creature_you_control,
            minimums=event_minimums, maximums=event_maximums,
        ) -> bool:
            if not all(event.get(k) == v for k, v in f.items()):
                return False
            if keywords_in and event.get("ability_keyword") not in keywords_in:
                return False
            if any(not isinstance(event.get(key), (int, float)) or event.get(key) < minimum
                   for key, minimum in minimums.items()):
                return False
            if any(not isinstance(event.get(key), (int, float)) or event.get(key) > maximum
                   for key, maximum in maximums.items()):
                return False
            if want_own_creature_target:
                if event.get("is_player") or event.get("target_controller_id") != getattr(source, "controller_id", None):
                    return False
                target_obj = context.state.find_object(event.get("instance_id"))
                if target_obj is None or not target_obj.is_creature:
                    return False
            if want_not_you and event.get("recipient_controller_id") == getattr(source, "controller_id", None):
                return False
            if want_player_or_planeswalker and not event.get("is_player"):
                target_id = event.get("target_id")
                target = context.state.find_object(target_id) if target_id is not None else None
                if target is None or not getattr(target, "is_planeswalker", False):
                    return False
            if want_by_you and event.get("source_controller_id") != getattr(source, "controller_id", None):
                return False
            if want_by_opponent and event.get("source_controller_id") in (None, getattr(source, "controller_id", None)):
                return False
            if want_recipient_is_placer and (event.get('source_controller_id') is None or
                    event.get('recipient_controller_id') != event.get('source_controller_id')):
                return False
            return True

        predicates.append(_filter_ok)

    # "Whenever an equipped creature you control attacks …" (Akiri, Fearless
    # Voyager, simplified — see its catalogue entry) — the ability's own
    # source must itself have an Equipment currently attached to it. Reads
    # the board fresh every check (like `attached_permanent` does the other
    # direction), so it naturally stops applying the instant nothing's
    # attached anymore.
    if trigger.get("requires_equipped"):
        instance_id = getattr(source, "instance_id", None)

        def _equipped_ok(event: Any, context: Any, iid=instance_id) -> bool:
            state = getattr(context, "state", None)
            if state is None or iid is None:
                return False
            return any(
                o.attached_to == iid and o.has_subtype("equipment")
                for o in state.battlefield
            )

        predicates.append(_equipped_ok)

    # "Whenever ~ attacks while saddled, …" (Guardian Sunmare, MEC-40,
    # RULE 702.171c) — the ability's own source must currently carry a
    # live "becomes saddled until end of turn" stamp
    # (`GameObject.saddled_until_turn`, set by `effects.BecomeSaddledEffect`
    # — `_saddle_activated_ability`), the same "checks the source's own
    # live state, not the event's payload" idiom `requires_equipped` uses.
    if trigger.get("requires_saddled"):
        def _saddled_ok(event: Any, context: Any, src=source) -> bool:
            state = getattr(context, "state", None)
            turn = getattr(state.internal_turn, "number", None)
            return turn is not None and getattr(src, "saddled_until_turn", None) == turn

        predicates.append(_saddled_ok)

    # "As long as this Equipment is attached to a creature, …" (Mirrormind
    # Crown) — the mirror image of `requires_equipped` above: the ability's
    # own source (the Equipment/Aura itself) must currently *be* attached to
    # something, not have something attached to it. Reads `GameObject.
    # attached_to` fresh every check, same live-board idiom.
    if trigger.get("requires_attached"):
        def _attached_gate_ok(event: Any, context: Any, src=source) -> bool:
            return getattr(src, "attached_to", None) is not None

        predicates.append(_attached_gate_ok)

    # "Whenever you cast an Aura, Equipment, or Vehicle spell, …" (Sram,
    # Senior Edificer) — a card-*subtype* filter, unlike `"filter"`'s exact
    # key/value match: subtypes ("Equipment"/"Aura"/"Vehicle") live after the
    # type line's em dash, so they're never in a `"group"` condition's
    # `object_types` (main types only) — this reads the live object's
    # printed type line directly instead.
    # "Whenever an opponent casts an **instant or sorcery** spell, …"
    # (Wandering Archaic) — a main-card-type filter on a `SPELL_CAST` event.
    # The `"group"` condition's own ``type`` key takes a single type word;
    # this is the OR-of-several form, read off the event's stamped
    # ``object_types`` exactly the same way.
    spell_card_types = trigger.get("spell_card_types")
    if spell_card_types:
        wanted_types = tuple(str(t).lower() for t in spell_card_types)

        def _spell_type_ok(event: Any, context: Any, words=wanted_types) -> bool:
            types = event.get("object_types") or ()
            return any(w in types for w in words)

        predicates.append(_spell_type_ok)

    # "Whenever you play a card with two or more card types" (Rendmaw, Creaking Nest) — RULE 205.2a: the distinct card
    # types of the played land / cast spell, found live by the event's ``instance_id`` (`SPELL_CAST` and `LAND_PLAYED`
    # both stamp it); supertypes and the synthetic "permanent" marker are not card types.
    min_card_types = trigger.get("min_card_types")
    if min_card_types:
        def _min_card_types_ok(event: Any, context: Any, wanted=int(min_card_types)) -> bool:
            from ..continuous import card_types_of  # function-scoped: continuous imports this package's siblings

            state = getattr(context, "state", None)
            instance_id = event.get("instance_id")
            obj = state.find_object(instance_id) if state is not None and instance_id is not None else None
            return obj is not None and len(card_types_of(obj)) >= wanted

        predicates.append(_min_card_types_ok)

    # "Whenever you cast a **noncreature** spell, …" (Young Pyromancer/
    # Shark Typhoon-shaped) — the negated sibling of `spell_card_types`
    # just above: RULE 603.1 excludes one main type rather than naming
    # several to include, so this is a separate key/predicate rather than
    # a "negate" flag on the existing one.
    spell_exclude_card_types = trigger.get("spell_exclude_card_types")
    if spell_exclude_card_types:
        excluded_types = tuple(str(t).lower() for t in spell_exclude_card_types)

        def _spell_type_excluded_ok(event: Any, context: Any, words=excluded_types) -> bool:
            types = event.get("object_types") or ()
            return not any(w in types for w in words)

        predicates.append(_spell_type_excluded_ok)

    # "Whenever a player casts a spell with mana value 3 or less, …"
    # (Eidolon of the Great Revel/Pyrostatic Pillar-shaped) — `SPELL_CAST`
    # already stamps ``mana_value`` (`RulesEngine`'s own cast-tracking, used
    # by `_track_spell_cast`'s "spells cast this turn" tally), so this is
    # purely a missing predicate, not a missing event field.
    spell_mv_at_most = trigger.get("spell_mana_value_at_most")
    if spell_mv_at_most is not None:
        threshold = int(spell_mv_at_most)

        def _spell_mv_ok(event: Any, context: Any, n=threshold) -> bool:
            mv = event.get("mana_value")
            return mv is not None and mv <= n

        predicates.append(_spell_mv_ok)

    # "Whenever you cast a spell with {X} in its mana cost, …"
    # (Elementalist's Palette, the Quandrix {X}-first-spell cluster, PAR-60)
    # — reads the event's ``has_x`` bool: a mana {X} in SPELL_CAST or an activation cost.
    if trigger.get("spell_has_x"):
        def _spell_has_x_ok(event: Any, context: Any) -> bool:
            return bool(event.get("has_x"))

        predicates.append(_spell_has_x_ok)

    # "Whenever you cast a **historic** spell, …" (Teshar, Ancestor's
    # Apostle, PAR-60) — RULE 700.13: an artifact, legendary, or Saga
    # spell. The `SPELL_CAST` event carries ``object_types`` (main types);
    # legendary/Saga need the live object.
    if trigger.get("spell_is_historic"):
        def _spell_is_historic_ok(event: Any, context: Any) -> bool:
            if "artifact" in (event.get("object_types") or ()):
                return True
            state = getattr(context, "state", None)
            iid = event.get("instance_id")
            obj = state.find_object(iid) if state is not None and iid is not None else None
            if obj is None:
                return False
            tl = (obj.card.type_line or "").lower()
            return bool(getattr(obj.card, "is_legendary", False)) or "saga" in tl

        predicates.append(_spell_is_historic_ok)

    # "…if at least N mana was spent to cast it/that spell, …" (PAR-79
    # sixth increment, Sahagin) — a RULE 603.4 intervening-if reading the
    # *actual* mana paid (`GameObject.mana_spent_to_cast`, already
    # X-resolved and reduction-adjusted, `SPELL_CAST`'s own ``mana_spent``
    # key — see `spell_no_mana_spent` above), not the printed mana value
    # `spell_mana_value_at_least` reads. Deliberately just the plain total-
    # spent threshold; RULE 702.140 Adamant's *per-colour* spent-mana
    # variant needs a new per-colour breakdown the event doesn't carry
    # today and is out of scope here (BACKLOG.md's PAR-79 entry).
    spell_mana_spent_at_least = trigger.get("spell_mana_spent_at_least")
    if spell_mana_spent_at_least is not None:
        threshold = int(spell_mana_spent_at_least)

        def _spell_mana_spent_ok(event: Any, context: Any, n=threshold) -> bool:
            spent = event.get("mana_spent")
            return spent is not None and spent >= n

        predicates.append(_spell_mana_spent_ok)

    # "…if three or more mana from creatures was spent to cast it" (Inga and Esika) — the creature-sourced
    # sibling of `spell_mana_spent_at_least`, read off the SPELL_CAST event's ``creature_mana_spent``.
    spell_creature_mana_spent_at_least = trigger.get("spell_creature_mana_spent_at_least")
    if spell_creature_mana_spent_at_least is not None:
        creature_threshold = int(spell_creature_mana_spent_at_least)

        def _spell_creature_mana_spent_ok(event: Any, context: Any, n=creature_threshold) -> bool:
            return int(event.get("creature_mana_spent") or 0) >= n

        predicates.append(_spell_creature_mana_spent_ok)

    # PAR-96: the complementary half of an "if N or more mana was spent …
    # instead" cast-trigger branch.  Keeping it on the trigger (rather than
    # a resolution-time wrapper) makes the low and high branches mutually
    # exclusive, so the original effect is never doubled.
    spell_mana_spent_less_than = trigger.get("spell_mana_spent_less_than")
    if spell_mana_spent_less_than is not None:
        threshold = int(spell_mana_spent_less_than)

        def _spell_mana_spent_below_ok(event: Any, context: Any, n=threshold) -> bool:
            spent = event.get("mana_spent")
            return spent is not None and spent < n

        predicates.append(_spell_mana_spent_below_ok)

    # "Whenever you cast your first spell with {X} in its mana cost each
    # turn, …" (Zimone Infinite Analyst, Owlin Spiralmancer, Nev, Lattice
    # Library, PAR-60) — `SPELL_CAST`'s ``first_x_spell`` bool, computed in
    # `cast_spell` against `GameState.cast_x_spell_this_turn`.
    if trigger.get("first_x_spell"):
        def _first_x_spell_ok(event: Any, context: Any) -> bool:
            return bool(event.get("first_x_spell"))

        predicates.append(_first_x_spell_ok)

    # "Whenever you cast an instant or sorcery spell with mana value 5 or
    # greater …" (Dirgur Focusmage, Leitmotif Composer, PAR-60) — the
    # ``>=`` mirror of ``spell_mana_value_at_most`` on the same
    # `SPELL_CAST` ``mana_value`` field.
    spell_mv_at_least = trigger.get("spell_mana_value_at_least")
    if spell_mv_at_least is not None:
        min_mv = int(spell_mv_at_least)

        def _spell_mv_min_ok(event: Any, context: Any, n=min_mv) -> bool:
            mv = event.get("mana_value")
            return mv is not None and mv >= n

        predicates.append(_spell_mv_min_ok)

    # "Whenever one or more creatures you control with mana value 3 or less
    # enter, …" (Tocasia's Welcome, PAR-60) — the ENTERS event carries only
    # ``instance_id``, so re-look-up the object for its printed mana value.
    entering_mv_at_most = trigger.get("entering_mana_value_at_most")
    if entering_mv_at_most is not None:
        max_mv = int(entering_mv_at_most)

        def _entering_mv_ok(event: Any, context: Any, n=max_mv) -> bool:
            state = getattr(context, "state", None)
            iid = event.get("instance_id")
            obj = state.find_object(iid) if state is not None and iid is not None else None
            if obj is None:
                return False
            return int(getattr(obj, "mana_value", 0) or 0) <= n

        predicates.append(_entering_mv_ok)

    # "Whenever you attack with two or more creatures, …" (Eiganjo
    # Dynastorian, Firemane Commando, PAR-60) — a threshold on
    # `EventType.PLAYER_ATTACKED`'s own per-(attacker, defender) ``count``.
    # Documented simplification: attackers split across multiple defenders
    # each get their own sub-``count``, so "attack 2 defenders with 1
    # creature each" doesn't reach the threshold — rare, and only in
    # multiplayer.
    attackers_at_least = trigger.get("attackers_at_least")
    if attackers_at_least is not None:
        min_attackers = int(attackers_at_least)

        def _attackers_at_least_ok(event: Any, context: Any, n=min_attackers) -> bool:
            return int(event.get("count", 0) or 0) >= n

        predicates.append(_attackers_at_least_ok)

    # "Whenever ~ blocks a creature with flying" / "…becomes blocked by a non-Wall
    # creature" (PAR-119) — the creature(s) on the other side of the block, named by the
    # event's ``related_ids``, must satisfy an object filter (any one of them, for a
    # multi-blocked attacker).
    if trigger.get("related_to_source"):
        # RULE 509.5: a per-blocker event names the creature it blocks in related_ids.
        predicates.append(lambda event, context, src=source: (
            src is not None and src.instance_id in (event.get("related_ids") or [])
        ))

    related_min = trigger.get("related_min")
    if related_min is not None:
        # "Whenever ~ blocks / becomes blocked by <n> or more <creatures>" (PAR-231, RULE 509.3c/509.3d): one trigger per
        # declaration, counting the matching creatures on the other side of the block. `BLOCKS` fires per relation, so
        # it counts all of the blocker's attackers (``blocked_ids``) and only on its last relation (``final_block``).
        def _related_min_ok(event: Any, context: Any, need=int(related_min), filt=trigger.get("related_filter"),
                            src=source) -> bool:
            from ..combat import matches_object_filter  # function-scoped: see combat.py

            state = getattr(context, "state", None)
            if state is None or event.get("final_block") is False:
                return False
            ids = event.get("blocked_ids") or event.get("related_ids") or []
            seen = 0
            for iid in ids:
                obj = state.find_object(iid)
                if obj is not None and (not filt or matches_object_filter(obj, filt, reference=src, state=state)):
                    seen += 1
            return seen >= need

        predicates.append(_related_min_ok)

    if trigger.get("event") == "BLOCKS" and _blocks_once_per_blocker(trigger):
        # RULE 509.3a: "whenever [a creature] blocks" triggers once for that creature even if it blocks several
        # (Guardian of the Gateless); `BLOCKS` fires per relation, so only the blocker's last one counts (`final_block`).
        predicates.append(lambda event, context: event.get("final_block") is not False)

    related_filter = trigger.get("related_filter") if related_min is None else None
    if related_filter:
        def _related_filter_ok(event: Any, context: Any, filt=related_filter, src=source) -> bool:
            from ..combat import matches_object_filter  # function-scoped: see combat.py

            state = getattr(context, "state", None)
            if state is None:
                return False
            for iid in event.get("related_ids") or []:
                obj = state.find_object(iid)
                if obj is not None and matches_object_filter(obj, filt, reference=src, state=state):
                    return True
            return False

        predicates.append(_related_filter_ok)

    # "Whenever you attack with three or more creatures" / "…with one or more other
    # creatures with flying" / "…~ and at least two other creatures attack" (PAR-119) —
    # a count over the `ATTACKERS_DECLARED` set of attackers that satisfy an object
    # filter, optionally excluding the source or requiring it to be among them.
    declared_attackers = trigger.get("attackers_declared")
    if declared_attackers:
        def _attackers_declared_ok(
            event: Any, context: Any, spec=declared_attackers, src=source
        ) -> bool:
            from ..trigger_quantities import matching_attackers

            if spec.get("includes_source") and getattr(src, "instance_id", None) not in (
                event.get("attacker_ids") or []
            ):
                return False
            attackers = matching_attackers(event, context, spec, src)
            matching = len(attackers)
            if "min_total_power" in spec:
                if sum(int(obj.power or 0) for obj in attackers) < int(spec["min_total_power"]):
                    return False
            low, high = spec.get("min"), spec.get("max")
            return (low is None or matching >= int(low)) and (high is None or matching <= int(high))

        predicates.append(_attackers_declared_ok)

    # "Whenever an opponent attacks with creatures, if two or more of those
    # creatures are attacking you …" (Mangara the Diplomat, Tomik Wielder of
    # Law, PAR-60) — the `PLAYER_ATTACKED` aggregate's ``defending_player_id``
    # must be this ability's own controller.
    if trigger.get("defender_is_you"):
        def _defender_is_you_ok(event: Any, context: Any, src=source) -> bool:
            return getattr(src, "controller_id", None) in _attacked_player_ids(event)

        predicates.append(_defender_is_you_ok)

    # RULE 506.3 / 508.1b: "whenever an opponent attacks you and/or one or more planeswalkers you control" (Cunning
    # Rhetoric) -- one trigger per `ATTACKERS_DECLARED` declaration whose ``defended_player_ids`` (players attacked and
    # controllers of attacked planeswalkers) name this ability's controller; attacking both is still one declaration.
    if trigger.get("declaration_defends_you"):
        def _declaration_defends_you_ok(event: Any, context: Any, src=source) -> bool:
            return getattr(src, "controller_id", None) in (event.get("defended_player_ids") or ())

        predicates.append(_declaration_defends_you_ok)

    # RULE 508.1 / 122.1f / 603.4: "whenever a player attacks, if one or more players being attacked are poisoned" (Norn's
    # Decree) -- the `ATTACKERS_DECLARED` declaration's ``defending_player_ids`` are the *players* attacked (a planeswalker
    # or battle is not a player); any of them with a poison counter satisfies it. Read live at trigger time; the resolution
    # re-check is the effect condition `attacked_players_poisoned` (RULE 603.4).
    if trigger.get("declaration_attacks_poisoned_player"):
        def _declaration_attacks_poisoned_ok(event: Any, context: Any) -> bool:
            state = getattr(context, "state", None)
            if state is None:
                return False
            return any(
                int(getattr(p, "poison", 0) or 0) > 0
                for p in state.players if p.id in (event.get("defending_player_ids") or ())
            )

        predicates.append(_declaration_attacks_poisoned_ok)

    # RULE 701.3b / 603.2: "whenever an Aura becomes attached to ~ / to a creature you control" (Bramble Elemental, Siona) --
    # the `ATTACHED_TO_CREATURE` event's ``target_id`` is the new host; it must be this source, or a creature its controller
    # controls. Read live; a host that already left the battlefield fails closed.
    attach_host = trigger.get("attach_host")
    if attach_host:
        def _attach_host_ok(event: Any, context: Any, src=source, want=attach_host) -> bool:
            host_id = event.get("target_id")
            if host_id is None:
                return False
            if want.get("self"):
                return host_id == getattr(src, "instance_id", None)
            state = getattr(context, "state", None)
            host = state.find_object(host_id) if state is not None else None
            if want.get("max_mana_value") == "attachment":
                attachment = state.find_object(event.get("instance_id")) if state is not None else None
                # RULE 603.2: compare the two permanents when the attachment happens.
                return (host is not None and attachment is not None
                        and (not want.get("nonland") or not host.is_land)
                        and (want.get("controller") != "opponent"
                             or host.controller_id != getattr(src, "controller_id", None))
                        and host.mana_value <= attachment.mana_value)
            return (host is not None and getattr(host, "is_creature", False)
                    and getattr(host, "controller_id", None) == getattr(src, "controller_id", None))

        predicates.append(_attach_host_ok)

    # "Whenever a player attacks enchanted player …" (the Curses, RULE 303.4t) — the attacked player
    # is the one this Aura is attached to.
    if trigger.get("defender_is_enchanted_player"):
        def _defender_is_enchanted_ok(event: Any, context: Any, src=source) -> bool:
            host = getattr(src, "attached_to", None)
            return host is not None and host in _attacked_player_ids(event)

        predicates.append(_defender_is_enchanted_ok)

    # "When you attack enchanted opponent or a planeswalker they control or when they attack you or a planeswalker
    # you control" (Tenuous Truce) — an `ATTACKERS_DECLARED` declaration between this Aura's controller and the
    # player it is attached to, in either direction (``defended_player_ids`` counts planeswalker controllers).
    if trigger.get("attack_between_controller_and_enchanted"):
        def _attack_between_ok(event: Any, context: Any, src=source) -> bool:
            host = getattr(src, "attached_to", None)
            mine = getattr(src, "controller_id", None)
            if host is None or mine is None:
                return False
            attacker = event.get("player_id")
            defended = event.get("defended_player_ids") or ()
            return (attacker == mine and host in defended) or (attacker == host and mine in defended)

        predicates.append(_attack_between_ok)

    # "Whenever one or more creatures an opponent controls attack you and aren't blocked" (Coveted Jewel): an
    # `ATTACKER_UNBLOCKED` fires per attacker, so only the *first* unblocked attacker of each attacking player
    # that is aimed at this ability's controller counts — the "one or more" is a single trigger.
    if trigger.get("first_unblocked_attacker_at_you"):
        def _first_unblocked_at_you_ok(event: Any, context: Any, src=source) -> bool:
            state = getattr(context, "state", None)
            mine = getattr(src, "controller_id", None)
            iid = event.get("instance_id")
            if state is None or mine is None or iid is None:
                return False

            def aimed_at_me(o: Any) -> bool:
                spec = getattr(o, "combat_defender", None) or {}
                return (
                    getattr(o, "attacking", False) and not getattr(o, "blocked_by", None)
                    and spec.get("kind") == "player" and spec.get("id") == mine
                )

            attacker = state.find_object(iid)
            if attacker is None or attacker.controller_id == mine or not aimed_at_me(attacker):
                return False
            first = next(
                (o for o in state.battlefield
                 if o.controller_id == attacker.controller_id and aimed_at_me(o)), None,
            )
            return first is attacker

        predicates.append(_first_unblocked_at_you_ok)

    # "Whenever a player attacks one of your opponents, …" (Combat
    # Calligrapher, Breena the Demagogue, PAR-60) — the `PLAYER_ATTACKED`
    # aggregate's ``defending_player_id`` must be someone *other* than this
    # ability's own controller (an opponent of it). The attacker itself can
    # be anyone, including this controller (they can attack an opponent).
    if trigger.get("defender_is_opponent"):
        def _defender_is_opponent_ok(event: Any, context: Any, src=source) -> bool:
            return any(did != getattr(src, "controller_id", None) for did in _attacked_player_ids(event))

        predicates.append(_defender_is_opponent_ok)

    # "…if that opponent has more life than another of your opponents, …"
    # (Breena, the Demagogue, PAR-60) — an intervening-if on the
    # `PLAYER_ATTACKED` aggregate's ``defending_player_id``: the attacked
    # opponent must have strictly more life than at least one *other*
    # opponent of this ability's controller. Only meaningful with 2+
    # opponents (three-plus-player games).
    if trigger.get("defending_opponent_leads_an_opponent"):
        def _defending_opp_leads_ok(event: Any, context: Any, src=source) -> bool:
            state = getattr(context, "state", None) or context
            did = event.get("defending_player_id")
            cid = getattr(src, "controller_id", None)
            if did is None or did == cid:
                return False
            try:
                attacked = state.player_by_id(did)
            except (KeyError, ValueError, AttributeError):
                return False
            others = [
                p for p in state.players
                if p.id != cid and p.id != did
            ]
            return any((attacked.life or 0) > (p.life or 0) for p in others)

        predicates.append(_defending_opp_leads_ok)

    # "Whenever an opponent draws their **second** card each turn, …"
    # (Faerie Mastermind) — an ordinal on `GameState.cards_drawn_this_
    # turn`'s running per-player total (already incremented before `DRAW`
    # fires, RULE 121.1's own draw-tracking), not a live per-object filter
    # — the same "checked against a numeric field the event itself
    # implies" idiom `spell_mana_value_at_most`/`contributor_power_at_
    # least` use. Compares against the *range* this event's own ``count``
    # covers (not just equality) so a single "draw two cards" instruction
    # that crosses the Nth draw still fires exactly once, matching how a
    # real table would read it.
    nth_draw = trigger.get("is_nth_draw_this_turn")
    if nth_draw is not None:
        n = int(nth_draw)

        def _nth_draw_ok(event: Any, context: Any, n=n) -> bool:
            player_id = event.get("player_id")
            total = context.state.cards_drawn_this_turn.get(player_id, 0)
            count = event.get("count", 1) or 1
            return total - count < n <= total

        predicates.append(_nth_draw_ok)

    # "Whenever you roll your **third** die each turn" (PAR-286, Resolute Veggiesaur): the event-log tally of kept dice
    # (`GameState.dice_rolled_this_turn`) already includes this die when its `DIE_RESULT` is dispatched, so the Nth die
    # is the one that brings the tally to exactly N.
    nth_die = trigger.get("is_nth_die_rolled_this_turn")
    if nth_die is not None:
        def _nth_die_ok(event: Any, context: Any, n=int(nth_die)) -> bool:
            return context.state.dice_rolled_this_turn.get(event.get("player_id"), 0) == n

        predicates.append(_nth_die_ok)

    excluded_draws = trigger.get("skip_first_draws_in_draw_step")
    if excluded_draws is not None:
        def _after_excluded_draws(event: Any, context: Any, n=int(excluded_draws)) -> bool:
            ordinal = event.get("draw_step_ordinal")
            return ordinal is None or int(ordinal) > n

        predicates.append(_after_excluded_draws)

    # "Whenever a player casts their **second** spell each turn, …"
    # (Hearthborn Battler) — `is_nth_draw_this_turn`'s own `SPELL_CAST`
    # sibling, now on the same "already incremented before firing" footing
    # `GameState.spells_cast_this_turn` shares with `cards_drawn_this_turn`
    # (`RulesEngine.__init__`'s subscription order). ``count`` is always 1
    # here (a cast is never batched the way a multi-card draw can be), but
    # the same range comparison is kept for symmetry with the draw row.
    nth_spell = trigger.get("is_nth_spell_cast_this_turn")
    if nth_spell is not None:
        n = int(nth_spell)

        def _nth_spell_ok(event: Any, context: Any, n=n) -> bool:
            player_id = event.get("player_id")
            total = context.state.spells_cast_this_turn.get(player_id, 0)
            return total == n

        predicates.append(_nth_spell_ok)

    # Geralf's "other than your first spell" / Glimmer Lens's "at least one other creature attacks" (count_predicates.py).
    predicates.extend(count_predicates.count_trigger_predicates(trigger))

    # "Whenever you cast your **first noncreature spell each turn**, …" (Plan for All Outcomes) — the noncreature sibling of
    # ``is_nth_spell_cast_this_turn``, over the event-derived `GameState.noncreature_spells_cast_this_turn` tally.
    nth_noncreature = trigger.get("is_nth_noncreature_spell_cast_this_turn")
    if nth_noncreature is not None:
        n_nc = int(nth_noncreature)

        def _nth_noncreature_ok(event: Any, context: Any, n=n_nc) -> bool:
            return context.state.noncreature_spells_cast_this_turn.get(event.get("player_id"), 0) == n

        predicates.append(_nth_noncreature_ok)

    # "Whenever you cast your **first instant or sorcery spell each turn**, …" (Baral and Kari Zev) —
    # the per-type sibling of ``is_nth_spell_cast_this_turn`` above, over `GameState.
    # spell_type_cast_counts_this_turn`'s ``instant_or_sorcery`` tally for the casting player.
    nth_instant_or_sorcery = trigger.get("is_nth_instant_or_sorcery_cast_this_turn")
    if nth_instant_or_sorcery is not None:
        n_ios = int(nth_instant_or_sorcery)

        def _nth_instant_or_sorcery_ok(event: Any, context: Any, n=n_ios) -> bool:
            counts = context.state.spell_type_cast_counts_this_turn.get(event.get("player_id"), {})
            return counts.get("instant_or_sorcery", 0) == n

        predicates.append(_nth_instant_or_sorcery_ok)

    # "Whenever you cast your **first instant or sorcery spell each turn**, …" (PAR-207, Double Vision, Psemilla) --
    # the general form of the per-type tallies above: the Nth `SPELL_CAST` this turn by the casting player that
    # matches the trigger's own ``spell_filter`` (this event is already in the turn's history, so it counts itself).
    # RULE 601.2: the counted spells are those matching the trigger's own ``spell_filter`` and, for "your first
    # instant or sorcery spell **from your graveyard** each turn", the same ``spell_cast_from`` zone. ``exact`` is
    # "your **first** ..." (this is the Nth such cast); ``at_least`` is "**other than** your first ..." (the Nth or later,
    # PAR-236), both counted per casting player over the turn's `SPELL_CAST` events.
    nth_matching = trigger.get("is_nth_matching_spell_cast_this_turn")
    matching_at_least = trigger.get("matching_spells_cast_this_turn_at_least")
    if nth_matching is not None or matching_at_least is not None:
        n_matching = int(nth_matching if nth_matching is not None else matching_at_least)
        counted_filter = (
            spell_filter_predicate(dict(trigger["spell_filter"]), source)
            if isinstance(trigger.get("spell_filter"), dict) else None
        )
        counted_from = (
            spell_cast_from_predicate(trigger["spell_cast_from"]) if trigger.get("spell_cast_from") else None
        )
        # PAR-287 / RULE 601.2: "whenever the **first noncreature spell of a turn** is cast" (Nullstone Gargoyle) counts
        # the spells every player cast this turn, not each caster's own ("their first ..." is per player).
        all_players = bool(trigger.get("nth_spell_counts_all_players"))

        def _nth_matching_spell_ok(
            event: Any, context: Any, n=n_matching, flt=counted_filter, zone=counted_from,
            exact=nth_matching is not None, everyone=all_players,
        ) -> bool:
            player_id = event.get("player_id")
            counted = sum(
                1 for past in context.state.events_this_turn()
                if past.type == EventType.SPELL_CAST and (everyone or past.get("player_id") == player_id)
                and (flt is None or flt(past, context)) and (zone is None or zone(past, context))
            )
            return counted == n if exact else counted >= n

        predicates.append(_nth_matching_spell_ok)

    # "Whenever you tap a permanent for {C}, add an additional {C}." (Forsaken Monument) — the mana the
    # tap actually produced (`TAPPED_FOR_MANA.produced`) includes the named type.
    produced_type = trigger.get("mana_produced_includes")
    if produced_type is not None:
        def _mana_produced_ok(event: Any, context: Any, kind=str(produced_type).upper(), src=source) -> bool:
            if kind == "CHOSEN_COLOR":
                # "Whenever a land's ability causes you to add one or more mana of the chosen color" (Caged Sun): the
                # color the source chose as it entered (RULE 601.2b-style choice, `GameObject.chosen_color`), read live.
                kind = str(getattr(src, "chosen_color", None) or "").upper()
            return (event.get("produced") or {}).get(kind, 0) > 0

        predicates.append(_mana_produced_ok)

    # "Whenever an opponent casts a noncreature spell with mana value less than this creature's power, …" (Pollywog
    # Prodigy) — the cast spell's mana value against the ability source's *current* derived power.
    if trigger.get("printed_rules_lines_at_least") is not None:
        required = int(trigger["printed_rules_lines_at_least"])
        predicates.append(lambda event, context, n=required:
                          type(event.get("printed_rules_lines")) is int and event.get("printed_rules_lines") >= n)

    if trigger.get("spell_mana_value_less_than_source_power"):
        def _mv_below_power(event: Any, context: Any, src=source) -> bool:
            return int(event.get("mana_value", 0) or 0) < int(getattr(src, "power", 0) or 0)

        predicates.append(_mv_below_power)

    # "Whenever you cast a spell, if mana from a Treasure was spent to cast it, …" (Alchemist's Talent) — the
    # cast event's per-source payment tally (`SPELL_CAST.mana_spent_by_source`, the Rain of Riches record).
    mana_source_kind = trigger.get("spell_mana_source_kind")
    if mana_source_kind is not None:
        def _spell_mana_source_ok(event: Any, context: Any, kind=str(mana_source_kind)) -> bool:
            return (event.get("mana_spent_by_source") or {}).get(kind, 0) > 0

        predicates.append(_spell_mana_source_ok)

    # "Whenever a player casts a spell, if no mana was spent to cast it,
    # counter that spell." (Vexing Bauble) — RULE 601.2h's "free spell" hate,
    # off `SPELL_CAST`'s own ``mana_spent`` (`GameObject.mana_spent_to_cast`,
    # already 0 for a free-cast/alt-cost spell — `RulesEngine.cast_spell`'s
    # own ``free_cast``/alt-cost branches never bump it).
    if trigger.get("spell_no_colored_mana_spent"):
        predicates.append(lambda event, context: not event.get("colors_spent"))

    if trigger.get("spell_no_mana_spent"):
        def _spell_no_mana_ok(event: Any, context: Any) -> bool:
            return not event.get("mana_spent")

        predicates.append(_spell_no_mana_ok)

    # "Whenever you cast a spell from exile, …" (Passionate Archaeologist's
    # granted trigger, PAR-32) — RULE 601.2a's cast zone, off the
    # `SPELL_CAST` event's ``from_exile`` key.
    if trigger.get("spell_from_exile"):
        def _spell_from_exile_ok(event: Any, context: Any) -> bool:
            return bool(event.get("from_exile"))

        predicates.append(_spell_from_exile_ok)

    # "Whenever an opponent casts a spell with mana value, power, or
    # toughness equal to the chosen number, …" (Talion, the Kindly Lord,
    # MEC-43) — reads the RULE 601.2b ETB choice this permanent's own
    # `ChooseNumberReplacement` stamped onto `GameObject.chosen_number`
    # (Sanctum Prelate's own sibling primitive) against three of
    # `SPELL_CAST`'s own numeric fields (`mana_value`, and the new
    # `power`/`toughness` this card needed added to the event — a spell
    # still on the stack reports its own printed characteristics via
    # `GameObject.power`/`toughness`'s existing off-battlefield fallback).
    # Any one of the three matching is enough (RULE 601.2b's own "or"
    # reading); an unset field on either side fails closed rather than
    # matching by accident (``None == None``).
    if trigger.get("spell_characteristic_equals_chosen_number") or trigger.get("spell_mana_value_equals_chosen_number"):
        characteristics = (("mana_value",) if trigger.get("spell_mana_value_equals_chosen_number")
                           else ("mana_value", "power", "toughness"))
        def _spell_characteristic_matches_chosen_number(event: Any, context: Any, src=source) -> bool:
            n = getattr(src, "chosen_number", None)
            if n is None:
                return False
            for key in characteristics:
                value = event.get(key)
                if value is not None and value == n:
                    return True
            return False

        predicates.append(_spell_characteristic_matches_chosen_number)

    # "Whenever an instant or sorcery spell you control that targets only a
    # single creature deals damage to that creature, …" (Imodane, the
    # Pyrohammer) — two flags `RulesEngine.deal_damage`/`DealDamageEffect`
    # stamp onto the DAMAGE event at the point where both the source's own
    # card type and its target_spec's shape are known; "you control" is
    # already the ordinary `"subject": "group", "controller": "you"`
    # `_build_group_ok` check (DAMAGE's group-controller key is
    # ``source_controller_id``), so these only need to add the two things
    # that check doesn't cover.
    if trigger.get("requires_source_instant_or_sorcery"):
        def _instant_sorcery_source_ok(event: Any, context: Any) -> bool:
            return bool(event.get("source_is_instant_or_sorcery"))

        predicates.append(_instant_sorcery_source_ok)

    if trigger.get("requires_single_creature_target"):
        def _single_creature_target_ok(event: Any, context: Any) -> bool:
            return bool(event.get("source_targets_only_single_creature"))

        predicates.append(_single_creature_target_ok)

    # "Whenever you cast a spell that targets one or more permanents,
    # incubate 2." (Tiller of Flesh, RULE 608.2b) — reads the SPELL_CAST
    # event's ``targets_a_permanent`` flag, stamped at cast time by
    # `casting_mixin._targets_a_permanent` when the spell's chosen targets
    # include a battlefield permanent. "you cast" is the ordinary
    # ``{"subject": "group", "controller": "you"}`` check on the same
    # event; this only adds the targeting filter that check doesn't cover.
    if trigger.get("requires_spell_targets_permanent"):
        def _spell_targets_permanent_ok(event: Any, context: Any) -> bool:
            return bool(event.get("targets_a_permanent"))

        predicates.append(_spell_targets_permanent_ok)

    # "Whenever you cast a spell with one or more targets, draw that many cards." (Voracious Bibliophile, RULE 115.1)
    # — a floor on the SPELL_CAST event's ``target_count`` (every chosen target, players included).
    min_spell_targets = trigger.get("spell_targets_at_least")
    if min_spell_targets is not None:
        def _spell_targets_at_least_ok(event: Any, context: Any, n=int(min_spell_targets)) -> bool:
            return int(event.get("target_count", 0) or 0) >= n

        predicates.append(_spell_targets_at_least_ok)

    # "…copy that spell if it targets a permanent or player." (Shiko and Narset, Unified) — and its complement,
    # "If you don't copy a spell this way": the SPELL_CAST event's ``targets_permanent_or_player`` flag must equal
    # the trigger's boolean.
    wants_pp = trigger.get("spell_targets_permanent_or_player")
    if wants_pp is not None:
        def _spell_targets_pp_ok(event: Any, context: Any, want=bool(wants_pp)) -> bool:
            return bool(event.get("targets_permanent_or_player")) == want

        predicates.append(_spell_targets_pp_ok)

    # "Whenever you cast a spell that targets ~, put a +1/+1 counter on ~."
    # (RULE 702.34a's un-keyworded template — Akroan Skyguard / Battlewise
    # Hoplite / Hero of Iroas / Legolas, Master Archer) — the spell's chosen
    # targets must include this ability's own source. Reads the SPELL_CAST
    # event's `target_instance_ids` frozenset (`casting_mixin._target_
    # instance_ids`); `source` here is the bound ability's own object.
    if trigger.get("requires_spell_targets_source"):
        def _spell_targets_source_ok(event: Any, context: Any, src=source) -> bool:
            sid = getattr(src, "instance_id", None)
            return sid is not None and sid in (event.get("target_instance_ids") or ())

        predicates.append(_spell_targets_source_ok)

    # "Whenever you cast a spell using teamwork, `<effect>`." (Virtual
    # Assistant, PAR-68, RULE 702.194b) — the SPELL_CAST event's own
    # ``instance_id`` still resolves to the spell on the stack (the same
    # lookup `spell_shares_creature_type_with_source` makes just below), so
    # its live `GameObject.teamwork_paid` flag (stamped at cast time,
    # `casting_mixin.cast_spell`) is readable straight off it — no new event
    # field needed, unlike `requires_tap_reason`'s own TAPPED-event case.
    if trigger.get("requires_spell_cast_via_teamwork"):
        def _spell_cast_via_teamwork_ok(event: Any, context: Any) -> bool:
            state = getattr(context, "state", None)
            spell = state.find_object(event.get("instance_id")) if state is not None else None
            return bool(spell is not None and getattr(spell, "teamwork_paid", False))

        predicates.append(_spell_cast_via_teamwork_ok)

    # "Whenever a creature becomes tapped, if it isn't being declared as an attacker" (Verity Circle, RULE 508.1f): the
    # declaration tap carries `reason == TAP_REASON_ATTACK`, so the negative form excludes exactly that reason.
    if trigger.get("excludes_tap_reason"):
        excluded_reason = trigger["excludes_tap_reason"]

        def _tap_reason_not_ok(event: Any, context: Any, unwanted=excluded_reason) -> bool:
            return event.get("reason") != unwanted

        predicates.append(_tap_reason_not_ok)

    # "Whenever ~ becomes tapped to pay a teamwork cost, `<effect>`." (Agent
    # Maria Hill, PAR-68, RULE 702.194a) — `TAPPED` already fires generically
    # for every genuine tap transition (`set_tapped`'s own docstring); this
    # narrows to the one `reason` Teamwork's own tap-to-pay loop stamps onto
    # that event, so an ordinary attack/tap-ability transition (``reason``
    # unset) correctly doesn't also fire this trigger.
    if trigger.get("requires_tap_reason"):
        wanted_reason = trigger["requires_tap_reason"]

        def _tap_reason_ok(event: Any, context: Any, wanted=wanted_reason) -> bool:
            return event.get("reason") == wanted

        predicates.append(_tap_reason_ok)

    # "Whenever you cast a spell that shares a creature type with ~, …"
    # (Folk Hero's granted trigger, PAR-32) — the spell is still on the
    # stack (`event["instance_id"]`); compare its creature subtypes with
    # the ability's own source's.
    if trigger.get("spell_shares_creature_type_with_source"):
        def _spell_shares_type_ok(event: Any, context: Any, src=source) -> bool:
            state = getattr(context, "state", None)
            spell = state.find_object(event.get("instance_id")) if state is not None else None
            if spell is None or src is None:
                return False

            def _subs(o: Any) -> set[str]:
                tl = getattr(getattr(o, "card", None), "type_line", "") or ""
                return {w.lower() for w in tl.partition("—")[2].split()}

            shared = _subs(spell) & _subs(src)
            return bool(shared)

        predicates.append(_spell_shares_type_ok)

    # "Whenever you cast a creature spell that doesn't share a creature type with a creature you control or a creature
    # card in your graveyard, copy that spell." (Volo, Guide to Monsters, PAR-287) -- RULE 205.3m: the still-on-stack
    # spell is compared with every creature the caster controls and every creature card in the caster's graveyard (the
    # spell itself is on the stack, so it never compares with itself); one shared type anywhere fails the trigger.
    if trigger.get("spell_shares_no_creature_type_with_yours"):
        def _spell_shares_no_type_ok(event: Any, context: Any) -> bool:
            from ..combat import matches_object_filter  # function-scoped: see combat.py
            from ..shared_type_targets import objects_share_creature_type

            state = getattr(context, "state", None)
            spell = state.find_object(event.get("instance_id")) if state is not None else None
            caster_id = event.get("player_id")
            if spell is None or caster_id is None:
                return False
            caster = state.player_by_id(caster_id)
            creature = {"card_type": "creature"}
            others = [o for o in state.battlefield if o.controller_id == caster_id]
            others += list(caster.graveyard)
            return not any(
                o is not spell and matches_object_filter(o, creature, state=state) and objects_share_creature_type(spell, o)
                for o in others
            )

        predicates.append(_spell_shares_no_type_ok)

    # "…a spell with mana value equal to the number of charge counters on
    # this artifact, counter that spell." (Chalice of the Void, MEC-43) —
    # reads the firing SPELL_CAST event's own ``mana_value`` against a live
    # counter count on the ability's own source; the self-referential
    # sibling of `requires_source_instant_or_sorcery`'s "read a flag off
    # the event" idiom, just comparing against board state instead of a
    # precomputed flag.
    counter_kind = trigger.get("mana_value_equals_source_counters")
    if counter_kind:
        def _mv_equals_counters_ok(event: Any, context: Any, src=source, kind=str(counter_kind)) -> bool:
            mana_value = event.get("mana_value")
            if mana_value is None:
                return False
            return int(mana_value) == int((getattr(src, "counters", None) or {}).get(kind, 0))

        predicates.append(_mv_equals_counters_ok)

    # "Whenever a source you control deals noncombat damage to an
    # opponent, …" (Chandra's Incinerator, MEC-45) — the recipient half
    # `_subject_condition`'s ``"group"``/``"controller": "you"`` check
    # doesn't cover (that scopes the *source*, not who was hit): the DAMAGE
    # event's own player target must be some player other than this
    # ability's own controller. Combined with the DAMAGE event's own
    # ``"filter": {"combat": False}`` (an exact-match AND already
    # supported above) for the "noncombat" half.
    if trigger.get("requires_damage_to_opponent"):
        def _damage_to_opponent_ok(event: Any, context: Any, src=source) -> bool:
            if not event.get("is_player"):
                return False
            controller_id = getattr(src, "controller_id", None)
            target_id = event.get("target_id")
            return target_id is not None and target_id != controller_id

        predicates.append(_damage_to_opponent_ok)

    # "Whenever a spell or ability an opponent controls causes you to
    # discard `<X>`, …" (MEC-101 — Pure Intentions, Guerrilla Tactics,
    # Gorilla Tactics, Mangara's Blessing and the rest of the RULE 603.1
    # "caused discard" cycle). `RulesEngine.discard`/`discard_random`/
    # `discard_specific`/`discard_matching` stamp `DISCARD_CARD`'s own
    # ``cause_controller_id`` with whoever controls the responsible spell/
    # ability (``None`` for RULE 514.2 cleanup or a cost the discarding
    # player paid themself) — this only has to compare that against this
    # ability's own controller, the same "is it someone other than me"
    # shape `_damage_to_opponent_ok` just above already uses for a
    # different event.
    if trigger.get("requires_opponent_caused_discard"):
        def _opponent_caused_discard_ok(event: Any, context: Any, src=source) -> bool:
            cause_controller_id = event.get("cause_controller_id")
            controller_id = getattr(src, "controller_id", None)
            return cause_controller_id is not None and cause_controller_id != controller_id

        predicates.append(_opponent_caused_discard_ok)

    # "Whenever you cast a creature spell of the chosen type, draw a card."
    # (Vanquisher's Banner) — unlike `spell_card_types`'s fixed-at-bind-time
    # word list, the wanted subtype is only known once RULE 601.2b's "as
    # this enters, choose a creature type" choice has been made
    # (`GameObject.chosen_type`), so this reads it live off ``source`` at
    # check time rather than capturing it as a closure default. The event
    # itself carries no ``subtypes`` payload (unlike e.g. `SACRIFICE`), so
    # the cast spell is looked up live by its stamped ``instance_id`` —
    # still on the stack, since a trigger checks before it resolves.
    if trigger.get("cast_of_chosen_type"):
        def _chosen_type_cast_ok(event: Any, context: Any, src=source) -> bool:
            wanted = getattr(src, "chosen_type", None)
            if not wanted:
                return False
            state = getattr(context, "state", None)
            instance_id = event.get("instance_id")
            if state is None or instance_id is None:
                return False
            obj = state.find_object(instance_id)
            if obj is None:
                return False
            return wanted.lower() in _card_subtypes(obj.card)

        predicates.append(_chosen_type_cast_ok)

    # "Whenever a nontoken creature you control of the chosen type enters, …" (Molten Echoes): the subtype wanted is the
    # one the source chose as it entered (`GameObject.chosen_type`, read live at check time), and the entering object is
    # looked up by the ENTERS_BATTLEFIELD event's stamped ``instance_id``; a trigger condition (RULE 603.2), not an
    # intervening-if, so it is checked when the creature enters and not again on resolution.
    if trigger.get("entering_of_chosen_type"):
        def _entering_chosen_type_ok(event: Any, context: Any, src=source) -> bool:
            wanted = getattr(src, "chosen_type", None)
            state = getattr(context, "state", None)
            instance_id = event.get("instance_id")
            if not wanted or state is None or instance_id is None:
                return False
            obj = state.find_object(instance_id)
            return obj is not None and wanted.lower() in _card_subtypes(obj.card)

        predicates.append(_entering_chosen_type_ok)

    # "Whenever you cast a red spell, …" (Runaway Steam-Kin) — a colour
    # filter on the cast card, unlike `spell_card_types`'s card-type-word
    # filter; the event carries no colour of its own, so the cast object is
    # looked up live by its stamped ``instance_id``, the same fallback
    # `cast_of_chosen_type` uses.
    cast_of_color = trigger.get("cast_of_color")
    if cast_of_color:
        wanted_color = str(cast_of_color).upper()

        def _cast_of_color_ok(event: Any, context: Any, color=wanted_color) -> bool:
            state = getattr(context, "state", None)
            instance_id = event.get("instance_id")
            if state is None or instance_id is None:
                return False
            obj = state.find_object(instance_id)
            return obj is not None and color in (getattr(obj, "colors", None) or set())

        predicates.append(_cast_of_color_ok)

    cast_of_all_colors = trigger.get("cast_of_all_colors")
    if cast_of_all_colors:
        wanted_colors = {str(color).upper() for color in cast_of_all_colors}

        def _cast_of_all_colors_ok(event: Any, context: Any, colors=wanted_colors) -> bool:
            state = getattr(context, "state", None)
            instance_id = event.get("instance_id")
            if state is None or instance_id is None:
                return False
            obj = state.find_object(instance_id)
            return obj is not None and colors.issubset(set(getattr(obj, "colors", None) or ()))

        predicates.append(_cast_of_all_colors_ok)

    # "Whenever you sacrifice a Food, …" (RULE 122.1a/701.17 — Experimental
    # Confectioner/Trail of Crumbs-shaped) — `EventType.SACRIFICE`'s own
    # `subtypes` payload (`RulesEngine.put_into_graveyard`, the sacrificed
    # card's printed subtype half — "Food"/"Clue"/"Treasure" are subtypes,
    # not main types, so this reads `subtypes` rather than `object_types`
    # the way `spell_card_types` above does for a cast spell's main types).
    sacrifice_type = trigger.get("sacrifice_type")
    if sacrifice_type:
        words = {str(word).lower() for word in (
            sacrifice_type if isinstance(sacrifice_type, (list, tuple, set)) else [sacrifice_type]
        )}

        def _sacrifice_type_ok(event: Any, context: Any, wanted=words) -> bool:
            return bool(wanted & set(event.get("subtypes") or ()))

        predicates.append(_sacrifice_type_ok)

    subtype_any = trigger.get("spell_subtype_any")
    if subtype_any:
        wanted = tuple(str(s).lower() for s in subtype_any)

        def _subtype_ok(event: Any, context: Any, words=wanted) -> bool:
            state = getattr(context, "state", None)
            instance_id = event.get("instance_id")
            if state is None or instance_id is None:
                return False
            obj = state.find_object(instance_id)
            if obj is None:
                return False
            type_line = (obj.card.type_line or "").lower()
            return any(w in type_line for w in words)

        predicates.append(_subtype_ok)

    # "…creature spell with doctor's companion…" (PAR-75, Rose Noble) — a
    # printed-keyword filter on the cast object, unlike `spell_subtype_any`'s
    # type-line substring check. Doctor's companion (RULE 702.124m) is
    # otherwise inert in-game (deck-construction only), so this is its one
    # runtime reading: gating a cast trigger.
    has_keyword = trigger.get("spell_has_keyword")
    if has_keyword:
        wanted_kw = str(has_keyword).lower()

        def _has_keyword_ok(event: Any, context: Any, kw=wanted_kw) -> bool:
            state = getattr(context, "state", None)
            instance_id = event.get("instance_id")
            if state is None or instance_id is None:
                return False
            obj = state.find_object(instance_id)
            if obj is None:
                return False
            return any(str(k).lower() == kw for k in (obj.card.keywords or ()))

        predicates.append(_has_keyword_ok)

    # PAR-119 — the composed spell filter. One key instead of a predicate per
    # adjective: ``spell_filter`` is a `combat.matches_object_filter` dict read
    # against the cast object (still on the stack when the event fires), so
    # "multicolored", "legendary", "kicked", "mana value N or greater", "an
    # instant or sorcery", … compose without a new binder predicate each. The
    # three cast-*context* keys below are the parts that aren't a property of
    # the object: where it was cast from, whose card it is, what it targets.
    spell_filter = trigger.get("spell_filter")
    if spell_filter:
        predicates.append(spell_filter_predicate(spell_filter, source))

    # "…a spell **from your graveyard**" / "**from exile**" / "**from anywhere
    # other than your hand**" (RULE 601.2a) — the cast-from zone snapshot
    # `cast_spell` stamps as ``from_zone``.
    spell_cast_from = trigger.get("spell_cast_from")
    if spell_cast_from:
        predicates.append(spell_cast_from_predicate(spell_cast_from))

    # RULE 120.3: the DAMAGE recipient's scope on a self/attached subject
    # ("~ deals combat damage to an opponent", "enchanted creature deals
    # damage to you") — the group subject reads the same scope in
    # `_build_group_ok`. "You" is the ability's controller at firing time.
    if trigger.get("recipient_relation") in ("you", "opponent"):
        predicates.append(recipient_relation_predicate(trigger["recipient_relation"], source))
    if isinstance(trigger.get("recipient_filter"), dict) and trigger["recipient_filter"]:
        predicates.append(recipient_filter_predicate(trigger["recipient_filter"], source))

    # "...you play a land from anywhere other than your hand" (PAR-236, Shadow of the Goblin): RULE 305.1 -- the
    # `LAND_PLAYED` event's ``from_hand`` is the land's origin zone being the hand.
    if trigger.get("not_played_from_hand"):
        def _land_not_from_hand_ok(event: Any, context: Any) -> bool:
            return not event.get("from_hand")

        predicates.append(_land_not_from_hand_ok)

    # "...an opponent plays a nonbasic land" (PAR-286, Hidden Herd): RULE 205.4a -- basic is a supertype of the played land,
    # read live off the `LAND_PLAYED` event's ``instance_id`` (the land is already on the battlefield).
    land_basic_status = trigger.get("played_land_basic_status")
    if land_basic_status in ("basic", "nonbasic"):
        def _land_basic_status_ok(event: Any, context: Any, want=land_basic_status) -> bool:
            state = getattr(context, "state", None)
            instance_id = event.get("instance_id")
            land = state.find_object(instance_id) if state is not None and instance_id is not None else None
            if land is None:
                return False
            is_basic = land.has_supertype("basic")
            return is_basic == (want == "basic")

        predicates.append(_land_basic_status_ok)

    if trigger.get("source_name_chosen"):
        def _chosen_source_name_ok(event: Any, context: Any, src=source) -> bool:
            from ...models.cards.card_query import name_matches

            chosen = getattr(src, "chosen_card_name", None)
            name = event.get("object") or event.get("spell")
            return bool(chosen and name and name_matches(str(name), chosen))
        predicates.append(_chosen_source_name_ok)

    # "...activate an ability of a card in your graveyard" (PAR-236, Neerdiv): the `ACTIVATED_ABILITY` event's
    # ``from_zone`` (filter) is the graveyard and the card is the activator's own (RULE 404.1, 108.3).
    if trigger.get("source_owned_by_you"):
        def _source_owned_by_you_ok(event: Any, context: Any, src=source) -> bool:
            return event.get("source_owner_id") == getattr(src, "controller_id", None)

        predicates.append(_source_owned_by_you_ok)

    # RULE 701.26a (ENG-63): "whenever **you tap** an untapped creature an opponent controls" -- the `TAPPED` event's
    # ``tapper_id`` (the controller of the tapping effect or the player paying the tap cost) is this ability's
    # controller. A tap with no known tapper (``None``: combat, rules-driven) never fires -- fail closed.
    if trigger.get("tapper_is_you"):
        def _tapper_is_you_ok(event: Any, context: Any, src=source) -> bool:
            tapper = event.get("tapper_id")
            return tapper is not None and tapper == getattr(src, "controller_id", None)

        predicates.append(_tapper_is_you_ok)

    # RULE 303.4m: "deals damage to **enchanted planeswalker**" -- the DAMAGE recipient is whatever this Aura is
    # attached to *now* (re-read per firing; an unattached Aura has no host, so it never fires).
    if trigger.get("recipient_is_attached_host"):
        def _recipient_is_attached_host_ok(event: Any, context: Any, iid=getattr(source, "instance_id", None),
                                           src=source) -> bool:
            state = getattr(context, "state", None)
            live_source = state.find_object(iid) if state is not None else src
            host_id = getattr(live_source, "attached_to", None)
            return host_id is not None and not event.get("is_player") and event.get("target_id") == host_id

        predicates.append(_recipient_is_attached_host_ok)

    # RULE 602.2: "whenever **you** activate a loyalty ability of enchanted planeswalker" -- the activating player
    # (the event's ``player_id``) is the controller of the ability's source, whatever permanent the head's subject
    # names (an Aura's host can be an opponent's planeswalker whose controller, not the Aura's, activates it).
    if trigger.get("activator_is_you"):
        def _activator_is_you_ok(event: Any, context: Any, src=source) -> bool:
            return event.get("player_id") == getattr(src, "controller_id", None)

        predicates.append(_activator_is_you_ok)

    if trigger.get("spell_not_cast_from_hand"):
        def _spell_not_from_hand_ok(event: Any, context: Any) -> bool:
            return not event.get("from_hand")

        predicates.append(_spell_not_from_hand_ok)

    # "…a spell **you don't own**" (Thief of Sanity-adjacent gain-control
    # payoffs) — the cast object's owner isn't the caster (RULE 108.3).
    if trigger.get("spell_not_owned"):
        def _spell_not_owned_ok(event: Any, context: Any) -> bool:
            state = getattr(context, "state", None)
            instance_id = event.get("instance_id")
            obj = state.find_object(instance_id) if state is not None and instance_id is not None else None
            return obj is not None and getattr(obj, "owner_id", None) != event.get("player_id")

        predicates.append(_spell_not_owned_ok)

    # PAR-236: "...a spell that targets an opponent or a creature an opponent controls" / "...targets only ~".
    if isinstance(trigger.get(SPELL_TARGET_CLAUSE_KEY), dict):
        predicates.append(spell_target_clause_predicate(trigger[SPELL_TARGET_CLAUSE_KEY], source))

    # "…a spell **that targets a creature**" / "…**a creature you control**"
    # (RULE 601.2c) — at least one chosen target satisfies the filter;
    # ``you_control`` is relative to the ability's own controller.
    spell_targets = trigger.get("spell_targets")
    if spell_targets:
        target_filter = {k: v for k, v in spell_targets.items() if k != "you_control"}
        need_yours = bool(spell_targets.get("you_control"))

        def _spell_targets_ok(event: Any, context: Any, src=source,
                              or_equipment=bool(trigger.get("spell_targets_or_equipment"))) -> bool:
            from ..combat import matches_object_filter  # function-scoped: see combat.py

            state = getattr(context, "state", None)
            if state is None:
                return False
            # RULE 603.2: Danitha's disjunction is one cast trigger, even
            # when an Equipment spell also targets a creature you control.
            spell = state.find_object(event.get("instance_id")) if or_equipment else None
            if spell is not None and spell.has_subtype("Equipment"):
                return True
            for target_id in event.get("target_instance_ids") or ():
                target = state.find_object(target_id)
                if target is None:
                    continue
                if need_yours and getattr(target, "controller_id", None) != getattr(src, "controller_id", None):
                    continue
                if matches_object_filter(target, target_filter, state=state):
                    return True
            return False

        predicates.append(_spell_targets_ok)

    # "… if it's not that player's turn, …" (Price of Glory) — the player the
    # event is about (its ``controller_id``, the one who tapped the land) must
    # not be the active player. A RULE 603.4 intervening-if scoped to the
    # triggering player rather than the ability's own controller, so it reads
    # the event's controller key (the same one `"group"` scoping uses) against
    # the live active player each check.
    # "At the beginning of your/each opponent's <step>, …" (RULE 500.7,
    # `segmenter._PHASE_TRIGGER_RE`) — unlike RULE 603.1's object-subject
    # events, a `STEP_BEGIN` event carries no controller of its own to key
    # off, so this checks whose turn it currently is against the ability's
    # own source's controller instead of an event field.
    phase_relation = trigger.get("phase_relation")
    if phase_relation in ("you", "not_you"):
        controller_id = getattr(source, "controller_id", None)

        def _phase_relation_ok(event: Any, context: Any, cid=controller_id, rel=phase_relation, src=source) -> bool:
            state = getattr(context, "state", None)
            active = getattr(state, "active_player", None) if state is not None else None
            if active is None:
                return False
            current_controller = getattr(src, "controller_id", cid)
            is_yours = active.id == current_controller
            return is_yours if rel == "you" else not is_yours

        predicates.append(_phase_relation_ok)
    elif phase_relation == "event_player":
        # RULE 500.1 "…during their turn" (The Council of Four): the player the event is about (the drawer / the caster)
        # is the active player, read live off the event's ``player_id``.
        def _phase_relation_event_player_ok(event: Any, context: Any) -> bool:
            state = getattr(context, "state", None)
            active = getattr(state, "active_player", None) if state is not None else None
            return active is not None and event.get("player_id") == active.id

        predicates.append(_phase_relation_event_player_ok)
    elif phase_relation == "enchanted_player":
        # "At the beginning of enchanted opponent's end step" (Tenuous Truce): the Aura is attached to a
        # *player* (``attached_to`` holds the player id), whose turn it must be.
        def _phase_relation_enchanted_player_ok(event: Any, context: Any, src=source) -> bool:
            state = getattr(context, "state", None)
            active = getattr(state, "active_player", None) if state is not None else None
            host = getattr(src, "attached_to", None)
            return active is not None and host is not None and active.id == host

        predicates.append(_phase_relation_enchanted_player_ok)
    elif phase_relation == "monarch":
        # "At the beginning of the monarch's end step" (PAR-286, RULE 724.1, Archivist of Gondor): the step is the
        # turn of whoever is the monarch right now (a step with no monarch has no such player), read live.
        def _phase_relation_monarch_ok(event: Any, context: Any) -> bool:
            state = getattr(context, "state", None)
            active = getattr(state, "active_player", None) if state is not None else None
            monarch_id = getattr(state, "monarch_id", None) if state is not None else None
            return active is not None and monarch_id is not None and active.id == monarch_id

        predicates.append(_phase_relation_monarch_ok)
    elif phase_relation == "chosen_player":
        # "At the beginning of the chosen player's upkeep" (PAR-207, Black Vise, The Rack): the step is the turn of
        # the player this permanent chose as it entered (`GameObject.chosen_player_id`, RULE 700.2g), read live.
        def _phase_relation_chosen_player_ok(event: Any, context: Any, src=source) -> bool:
            state = getattr(context, "state", None)
            active = getattr(state, "active_player", None) if state is not None else None
            chosen = getattr(src, "chosen_player_id", None)
            return active is not None and chosen is not None and active.id == chosen

        predicates.append(_phase_relation_chosen_player_ok)
    elif phase_relation == "attached_permanent":
        # "At the beginning of the upkeep of enchanted creature's
        # controller, …" (MEC-43 round 4F — Dance of the Dead) — unlike
        # ``"you"``/``"not_you"`` (compared against the ability's own
        # source's controller), this compares against whoever currently
        # controls the *host* this Aura/Equipment is attached to — read
        # live off ``source.attached_to`` each check (not snapshotted at
        # bind time), since control of the enchanted/equipped permanent
        # can change independently of the Aura's own controller over its
        # lifetime.
        def _phase_relation_attached_ok(event: Any, context: Any, src=source) -> bool:
            state = getattr(context, "state", None)
            active = getattr(state, "active_player", None) if state is not None else None
            if active is None:
                return False
            # `GameObject.attached_to` is an instance id, not the object
            # itself (`TapEffect`'s own ``target_kind="attached_permanent"``
            # mode resolves it the same way) — ``None`` while this Aura/
            # Equipment isn't attached to anything yet.
            host_id = getattr(src, "attached_to", None)
            host = state.find_object(host_id) if state is not None and host_id is not None else None
            host_controller_id = getattr(host, "controller_id", None)
            return host_controller_id is not None and active.id == host_controller_id

        predicates.append(_phase_relation_attached_ok)

    # MEC-19: "Whenever ~ becomes the target of a spell or ability **an
    # opponent controls**/**you control**, …" — unlike ``phase_relation``
    # (whose event carries no controller at all, so it compares "whose turn
    # is it" against the source) or the "group"/"you" subject's own
    # ``controller`` key (which scopes the *acting* object/player, always
    # read off ``_GROUP_CONTROLLER_EVENT_KEYS``), this compares a THIRD
    # party — the *caster* of the spell/ability doing the targeting
    # (`BECOMES_TARGET`'s own ``controller_id``, deliberately not reused as
    # that event's default subject/group key — see its docstring) — against
    # the triggered ability's own source. "an opponent controls" only makes
    # rules sense when the ability's own source has a controller to compare
    # against (never true off the battlefield), so a sourceless/ownerless
    # ability fails closed rather than matching every caster.
    # "...becomes the target of an **Aura spell**" (PAR-236, RULE 115.1): the targeting spell, not the target.
    if isinstance(trigger.get("targeting_spell_filter"), dict):
        predicates.append(spell_filter_predicate(trigger["targeting_spell_filter"], source, "item_instance_id"))

    if trigger.get("targets_you_or_your_permanents"):
        def _targets_your_group(event: Any, context: Any, src=source) -> bool:
            controller_id = getattr(src, "controller_id", None)
            return controller_id is not None and (
                controller_id in (event.get("target_player_ids") or ())
                or controller_id in (event.get("permanent_controller_ids") or ()))
        predicates.append(_targets_your_group)

    caster_relation = trigger.get("caster_relation")
    if caster_relation in ("opponent", "you"):
        controller_id = getattr(source, "controller_id", None)

        def _caster_relation_ok(event: Any, context: Any, src=source, rel=caster_relation) -> bool:
            cid = getattr(src, "controller_id", None)
            if cid is None:
                return False
            caster_id = event.get("controller_id") or event.get("player_id")
            is_you = caster_id == cid
            return is_you if rel == "you" else (caster_id is not None and not is_you)

        predicates.append(_caster_relation_ok)

    # "… if this artifact is tapped, …" (Mana Vault's draw-step ping) — a
    # RULE 603.4 intervening-if about the ability's **own source's** current
    # state, rather than the event or whose turn it is. Checked live at
    # trigger time (and again at resolution by the rules' own intervening-if
    # re-check, if a card ever needs that); a source that has left the
    # battlefield fails closed.
    source_state = trigger.get("source_state")
    if source_state in ("tapped", "untapped"):
        instance_id = getattr(source, "instance_id", None)

        def _source_state_ok(event: Any, context: Any, iid=instance_id, want=source_state) -> bool:
            state = getattr(context, "state", None)
            obj = state.find_object(iid) if state is not None and iid is not None else None
            if obj is None:
                return False
            return bool(obj.tapped) == (want == "tapped")

        predicates.append(_source_state_ok)

    # "…if this creature has fewer than three +1/+1 counters on it, …"
    # (Runaway Steam-Kin) — the counter-count sibling of `source_state`
    # above, same RULE 603.4 intervening-if-about-the-source shape, just
    # a threshold instead of a tapped/untapped flag.
    source_counters_below = trigger.get("source_counters_below")
    if source_counters_below is not None:
        instance_id = getattr(source, "instance_id", None)
        threshold = int(source_counters_below.get("count", 0))
        kind = str(source_counters_below.get("kind", "+1/+1"))

        def _source_counters_below_ok(
            event: Any, context: Any, iid=instance_id, want=threshold, k=kind,
        ) -> bool:
            state = getattr(context, "state", None)
            obj = state.find_object(iid) if state is not None and iid is not None else None
            if obj is None:
                return False
            return int((obj.counters or {}).get(k, 0)) < want

        predicates.append(_source_counters_below_ok)

    # "When there are nine or more incarnation counters on this
    # enchantment, exile it." (Nine Lives, MEC-30) — the mirror image of
    # `source_counters_below` above (RULE 603.8's "as soon as" a threshold
    # is crossed is checked exactly like an SBA, but since this card's own
    # counters only ever arrive one at a time via its own `prevent_damage`
    # rider, gating an ordinary `EventType.COUNTER` trigger with this
    # "at least" check is rules-equivalent to a real state trigger for this
    # card specifically — no new state-checking subsystem needed).
    source_counters_at_least = trigger.get("source_counters_at_least")
    if source_counters_at_least is not None:
        instance_id = getattr(source, "instance_id", None)
        threshold = int(source_counters_at_least.get("count", 0))
        kind = str(source_counters_at_least.get("kind", "+1/+1"))

        def _source_counters_at_least_ok(
            event: Any, context: Any, iid=instance_id, want=threshold, k=kind,
        ) -> bool:
            state = getattr(context, "state", None)
            obj = state.find_object(iid) if state is not None and iid is not None else None
            if obj is None:
                return False
            return int((obj.counters or {}).get(k, 0)) >= want

        predicates.append(_source_counters_at_least_ok)

    # "When the fourth plan counter is put on ~, …" (PAR-207, RULE 122 / 603.2) -- the COUNTER event whose
    # placement *reached* the Nth counter of that kind: the source holds N or more now and held fewer before
    # (`amount` is how many this placement added), so a fifth counter later does not fire it again.
    source_counter_reaches = trigger.get("source_counter_reaches")
    if source_counter_reaches is not None:
        reach_id = getattr(source, "instance_id", None)
        reach_count = int(source_counter_reaches.get("count", 0))
        reach_kind = str(source_counter_reaches.get("kind", "+1/+1"))

        def _source_counter_reaches_ok(
            event: Any, context: Any, iid=reach_id, want=reach_count, k=reach_kind,
        ) -> bool:
            state = getattr(context, "state", None)
            obj = state.find_object(iid) if state is not None and iid is not None else None
            if obj is None:
                return False
            now = int((obj.counters or {}).get(k, 0))
            return now >= want > now - int(event.get("amount") or 0)

        predicates.append(_source_counter_reaches_ok)

    # "When there are no creatures on the battlefield, sacrifice ~." (PAR-207, RULE 603.8) -- a state trigger
    # whose whole condition is a `static_conditions` predicate, read live against the ability's current
    # controller on every `STATE_CHECK`.
    state_condition = trigger.get("state_condition")
    if state_condition is not None:
        state_gate = dict(state_condition)

        def _state_condition_ok(event: Any, context: Any, src=source, gate=state_gate) -> bool:
            state = getattr(context, "state", None)
            return state is not None and condition_holds(gate, state, src, getattr(src, "controller_id", None))

        predicates.append(_state_condition_ok)

    # "When you control no Swamps, sacrifice ~." (RULE 603.8 state trigger —
    # Bog Serpent / Sea Serpent / Dandân cycle). A `LEAVES_BATTLEFIELD`
    # trigger gated on the ability's controller currently controlling zero
    # permanents of the named printed land subtype — the same live
    # battlefield scan `effects.ConditionalEffect`'s own
    # ``controls_none_of_type`` gate uses, and the same "gate an ordinary
    # event on a state read rather than build a state-trigger subsystem"
    # rationale as `source_counters_at_least` just above.
    controls_none_of_type = trigger.get("controls_none_of_type")
    if controls_none_of_type is not None:
        controller_id = getattr(source, "controller_id", None)
        subtype_word = str(controls_none_of_type).lower()

        def _controls_none_ok(
            event: Any, context: Any, cid=controller_id, w=subtype_word,
        ) -> bool:
            state = getattr(context, "state", None)
            if state is None:
                return False
            # RULE 603.6a "look back in time": LEAVES_BATTLEFIELD fires while
            # the leaving permanent is *still* on the battlefield, so the
            # object that just left is excluded here — the check is "will
            # the controller control none of that type once this leave
            # completes".
            leaving_id = event.get("instance_id")
            return not any(
                o.instance_id != leaving_id
                and o.controller_id == cid
                and o.has_subtype(w)
                for o in state.battlefield
            )

        predicates.append(_controls_none_ok)

    # "When you don't control a legendary Vampire, exile ~." (Olivia, Crimson Bride's granted ability, RULE 603.8) —
    # a state check over a legendary/subtype filter, including entry and control changes.
    if trigger.get("during_combat"):
        predicates.append(lambda event, context: getattr(getattr(context, "state", None), "current_phase", "") == "combat")
    if trigger.get("countered_spell_is_yours"):
        # RULE 701.5a: "a spell you've cast is countered" (Multani's Presence) -- the countered spell's controller, as it
        # was countered, whoever's spell or ability countered it.
        yours = getattr(source, "controller_id", None)
        predicates.append(lambda event, context, cid=yours: cid is not None and event.get("spell_controller_id") == cid)
    if trigger.get("during_main_phase"):
        # RULE 505.1: the precombat and postcombat main phases are the two main steps (the ``phase_relation`` gate
        # beside it scopes whose turn).
        predicates.append(lambda event, context: getattr(getattr(context, "state", None), "current_step", "") in MAIN_PHASE_STEPS)

    controls_none_matching = trigger.get("controls_none_matching")
    if controls_none_matching is not None:
        predicates.append(controls_none_matching_predicate(dict(controls_none_matching), source))

    # "Whenever ~ attacks a player who controls N or more lands, …" (Owlbear
    # Cub — RULE 508.1). Gate the ordinary `ATTACKS` event on the *defending*
    # player's land count, read live off the event's ``defending_player_id``.
    # Same "gate an event on a state read rather than a state-trigger
    # subsystem" rationale as `controls_none_of_type` just above.
    defender_lands_min = trigger.get("defender_controls_lands_at_least")
    if defender_lands_min is not None:
        want_lands = int(defender_lands_min)

        def _defender_lands_ok(
            event: Any, context: Any, want=want_lands,
        ) -> bool:
            state = getattr(context, "state", None)
            did = (event or {}).get("defending_player_id")
            if state is None or did is None:
                return False
            n = sum(
                1 for o in state.battlefield
                if o.controller_id == did
                and (getattr(o, "is_land", False)
                     or "land" in o.type_words)
            )
            return n >= want

        predicates.append(_defender_lands_ok)

    # "Whenever ~ attacks a player, if no opponent has more life than that
    # player, …" (Baldur's Gate "attack whoever's behind" cycle — Guild
    # Artisan &c, PAR-32). RULE 603.4 intervening-if: the attacked player's
    # life is ≤ every *other* opponent's (of this ability's controller),
    # read live off the ATTACKS event's ``defending_player_id``.
    if trigger.get("attacked_player_has_lowest_life"):
        predicates.append(
            attacked_player_lowest_life_predicate(getattr(source, "controller_id", None))
        )

    # "Whenever ~ attacks the player with the most life or tied for most
    # life, …" (PAR-79, Undercover Butler-shaped) — the ``>=`` mirror just
    # above, see `defender_has_most_life_predicate`'s own docstring for why
    # it takes no controller scoping.
    if trigger.get("attacked_player_has_most_life"):
        predicates.append(defender_has_most_life_predicate())

    # PAR-286, RULE 724.1 / 506.2: "~ attacks the monarch" -- the ATTACKS event's defending player is the
    # player who is the monarch when the creature attacks (read live: the monarch designation is one holder).
    if trigger.get("attacked_player_is_monarch"):
        def _attacks_monarch_ok(event: Any, context: Any) -> bool:
            state = getattr(context, "state", None)
            did = (event or {}).get("defending_player_id")
            return state is not None and did is not None and state.monarch_id == did

        predicates.append(_attacks_monarch_ok)

    # PAR-28 / RULE 702.169c Solved / 702.178a Max Speed on a *triggered*
    # ability: "[Ability text]. This ability triggers only if [condition]."
    # The same whitelisted `static_conditions` dict a static's `active_if`
    # carries, checked live at trigger time against the ability's own source
    # and controller (the replacement-effect and static-ability halves of
    # this vocabulary already gate this way — see `build_replacements`).
    trigger_active_if = trigger.get("active_if")
    recipient_filter = trigger.get('counter_recipient_filter')
    if recipient_filter is not None:
        from ..counter_kinds import placement_recipient_matches

        predicates.append(lambda event, context, filt=recipient_filter:
                          placement_recipient_matches(context, event, filt, source))
    if isinstance(trigger_active_if, dict):
        controller_id = getattr(source, "controller_id", None)

        def _trigger_active_if_ok(
            event: Any, context: Any, cond=trigger_active_if,
            src=source, cid=controller_id,
        ) -> bool:
            state = getattr(context, "state", None)
            return state is not None and condition_holds(cond, state, src, getattr(src, "controller_id", cid))

        predicates.append(_trigger_active_if_ok)

    if trigger.get("not_controllers_turn"):
        controller_key = _GROUP_CONTROLLER_EVENT_KEYS.get(trigger.get("event"), "controller_id")

        def _not_their_turn(event: Any, context: Any, ckey=controller_key) -> bool:
            state = getattr(context, "state", None)
            if state is None:
                return False
            actor = event.get(ckey)
            return actor is not None and actor != state.active_player.id

        predicates.append(_not_their_turn)

    if trigger.get("controllers_turn"):
        # "Whenever an opponent loses life for the first time during **each of their turns**" (Valgavoth) — the mirror of
        # ``not_controllers_turn``: the event's player must be the active player.
        controller_key = _GROUP_CONTROLLER_EVENT_KEYS.get(trigger.get("event"), "controller_id")

        def _their_turn(event: Any, context: Any, ckey=controller_key) -> bool:
            state = getattr(context, "state", None)
            if state is None:
                return False
            actor = event.get(ckey)
            return actor is not None and actor == state.active_player.id

        predicates.append(_their_turn)

    chapters = trigger.get("chapter")
    if chapters:
        chapter_set = frozenset(chapters)
        instance_id = getattr(source, "instance_id", None)

        def _chapter_ok(event: Any, context: Any, iid=instance_id, cs=chapter_set) -> bool:
            return event.get("instance_id") == iid and event.get("chapter") in cs

        predicates.append(_chapter_ok)

    min_level = trigger.get("min_level")
    max_level = trigger.get("max_level")
    if min_level is not None or max_level is not None:
        counter_kind = trigger.get("level_counter") or "level"

        def _level_ok(event: Any, context: Any, kind=counter_kind, lo=min_level, hi=max_level) -> bool:
            n = getattr(source, "counters", {}).get(kind, 0)
            return (lo is None or n >= lo) and (hi is None or n <= hi)

        predicates.append(_level_ok)

    # "…if an opponent controls three or more creatures, …" (Defense of the
    # Heart, MEC-43) — a RULE 603.4 intervening-if scoped to the board as a
    # whole (any single opponent meeting the threshold, not a sum across
    # all of them), checked live at trigger time the same as every other
    # predicate here.
    min_opponent_creatures = trigger.get("min_opponent_creatures")
    if min_opponent_creatures is not None:
        controller_id = getattr(source, "controller_id", None)
        threshold = int(min_opponent_creatures)

        def _min_opponent_creatures_ok(event: Any, context: Any, cid=controller_id, n=threshold) -> bool:
            state = getattr(context, "state", None)
            if state is None or cid is None:
                return False
            for player in state.players:
                if player.id == cid:
                    continue
                count = sum(1 for o in state.permanents_controlled_by(player.id) if o.is_creature)
                if count >= n:
                    return True
            return False

        predicates.append(_min_opponent_creatures_ok)

    # "…if you've cast an instant or sorcery spell this turn, …" (Rootha,
    # Mastering the Moment, PAR-60) — a RULE 603.4 intervening-if reading
    # `GameState.cast_instant_or_sorcery_this_turn` for this ability's own
    # controller (the same per-player flag PAR-10's statics read).
    if trigger.get("cast_instant_or_sorcery_this_turn"):
        controller_id = getattr(source, "controller_id", None)

        def _is_cast_this_turn_ok(event: Any, context: Any, cid=controller_id) -> bool:
            state = getattr(context, "state", None)
            if state is None or cid is None:
                return False
            return bool(
                getattr(state, "cast_instant_or_sorcery_this_turn", {}).get(cid, False)
            )

        predicates.append(_is_cast_this_turn_ok)

    # "…if you haven't completed Tomb of Annihilation, …" (Acererak the
    # Archlich, MEC-43) — a RULE 603.4 intervening-if reading `Player.
    # completed_dungeons` (RULE 309.7's own record of which named dungeons
    # this player has finished), scoped to this ability's own controller.
    not_completed_dungeon = trigger.get("not_completed_dungeon")
    if not_completed_dungeon:
        controller_id = getattr(source, "controller_id", None)
        dungeon_name = str(not_completed_dungeon)

        def _not_completed_dungeon_ok(event: Any, context: Any, cid=controller_id, name=dungeon_name) -> bool:
            state = getattr(context, "state", None)
            if state is None or cid is None:
                return False
            player = next((p for p in state.players if p.id == cid), None)
            if player is None:
                return False
            return name not in (getattr(player, "completed_dungeons", None) or [])

        predicates.append(_not_completed_dungeon_ok)

    # "Brotherhood — ..."/"Enclave — ..." (Struggle for Project Purity's
    # own "as this enters, choose Brotherhood or Enclave" — `ChooseNamedModeReplacement`)
    # — this ability only actually fires once its source's own chosen mode
    # (a lowercase slug of the printed label, `RulesEngine.resolve_enter_
    # choice`) matches. Checked live off the source each firing (like every
    # other predicate here), never baked in at bind time, since the choice
    # happens at ETB — after bind-on-load already built this ability.
    named_mode = trigger.get("named_mode")
    if named_mode:

        def _named_mode_ok(event: Any, context: Any, src=source, mode=named_mode) -> bool:
            return getattr(src, "chosen_mode", None) == mode

        predicates.append(_named_mode_ok)

    # RULE 603.4 intervening-if on the *dying* creature's own last-known
    # state (Blight Curse batch) — checked at trigger time so an untriggered
    # ability never prompts for a target. ``dying_toughness_below``:
    # "…dies, if its toughness was less than 1, …" (Massacre Girl, Known
    # Killer). ``dying_had_counter``: "…dies, if it had a -1/-1 counter on
    # it, …" (Blowfly Infestation). Both read the DIES event's snapshotted
    # ``toughness`` / ``counters`` (RULE 400.7), fail closed if absent.
    dying_toughness_below = trigger.get("dying_toughness_below")
    if dying_toughness_below is not None:
        def _dying_toughness_ok(event: Any, context: Any, n=int(dying_toughness_below)) -> bool:
            t = event.get("toughness")
            return t is not None and int(t) < n
        predicates.append(_dying_toughness_ok)

    # "Whenever the **chosen player** casts a spell, …" (Sewer Nemesis): the event's acting player is the one picked as
    # this permanent entered (`GameObject.chosen_player_id`), whoever that is.
    if trigger.get("actor_is_chosen_player"):
        def _actor_is_chosen_player(event: Any, context: Any, src=source) -> bool:
            actor = event.get("player_id")
            return actor is not None and actor == getattr(src, "chosen_player_id", None)
        predicates.append(_actor_is_chosen_player)

    dying_had_counter = trigger.get("dying_had_counter")
    if dying_had_counter is not None:
        def _dying_had_counter_ok(event: Any, context: Any, kind=str(dying_had_counter)) -> bool:
            return int((event.get("counters") or {}).get(kind, 0)) > 0
        predicates.append(_dying_had_counter_ok)

    event_counter_gate = trigger.get("event_counter_gate")
    if isinstance(event_counter_gate, dict):
        def _event_counters_ok(event: Any, context: Any, gate=event_counter_gate) -> bool:
            counters = event.get("counters")
            if counters is None:
                return False
            kind = gate.get("kind")
            count = int(counters.get(kind, 0)) if kind else sum(int(v) for v in counters.values())
            return (count >= int(gate.get("min", 0))
                    and count <= int(gate.get("max", count)))
        predicates.append(_event_counters_ok)

    if not predicates:
        return None
    if len(predicates) == 1:
        return predicates[0]

    def _all(event: Any, context: Any) -> bool:
        return all(p(event, context) for p in predicates)

    return _all


#: ENG-29: which param on a given `EffectSpec.type` carries the RULE 603.1
#: "implicit subject" convention (``None`` → the ability's own source,
#: ``"attached_permanent"`` → whatever the source is currently attached to —
#: `TapEffect`/`PumpEffect`/`CopyPermanentEffect`'s own ``target_kind``,
#: `FightEffect`/`DamageEqualToPowerEffect`'s ``fighter_kind``/``dealer_kind``,
#: the *acting* side, not the RULE 115 ``target_kind``/``other_kind`` half
#: those last two also carry). Deliberately a narrow whitelist, not "rewrite
#: any ``target_kind: None``" — most effect types (`regenerate`/`exile`/
#: `return_to_hand`/`goad`/…) also default an absent/``None`` ``target_kind``
#: to their own source, but have no ``"attached_permanent"`` mode at all
#: (no matching `_attached_mode` branch in `game/effects/core.py`), so retargeting
#: them here would hand a real `TargetSpec` an unrecognized kind instead of
#: leaving them alone.
_ATTACHED_PERMANENT_RETARGET_FIELDS: dict[str, str] = {
    "tap": "target_kind",
    "pump": "target_kind",
    "copy_permanent": "target_kind",
    "fight": "fighter_kind",
    "damage_equal_to_power": "dealer_kind",
}

def _retarget_implicit_subject_effects(
    effect_specs: list[EffectSpec], trigger: dict[str, Any]
) -> list[EffectSpec]:
    """RULE 303.4/301.5: "whenever equipped/enchanted creature `<verb>`, it
    `<effect>`." — the trigger *condition* already scopes correctly to the
    attached permanent (`_subject_condition`'s ``"attached_permanent"``
    branch), but a bare "it" in the *effect body* was parsed with no subject
    context at all (`parser/oracle/segmenter.py`'s generic trigger dispatch
    only unlocks ``self_subject=True`` for an exact ``{"subject": "self"}``
    condition), so it fell through to the same unconditional ``target_kind:
    None`` "it" recognition every self-acting handler uses regardless of that
    flag — silently resolving to the Equipment/Aura itself (Genji Glove's
    "untap it" untapping the Equipment, not the attacking creature).

    Fixed at bind time rather than parse time: rewriting *every* self-acting
    handler in `catalogue/handlers.py` to thread a richer subject context
    through `parse_effect_body` would touch dozens of unrelated handlers for
    one trigger-subject shape. Here, once, for exactly the effect types that
    already understand the ``"attached_permanent"`` sentinel.

    Deliberately scoped to the plain ``"attached_permanent"`` subject only —
    not its ``"self_or_attached_permanent"`` sibling (Simian Sling-shaped
    "whenever this creature or equipped creature becomes blocked"), where a
    bare "it" would need to resolve to *whichever* of the two actually fired
    the event, a dynamic per-firing resolution this static bind-time rewrite
    can't express. No shipped card combines that subject with a self-acting
    "it" effect body today, so leaving it unhandled fails closed rather than
    silently picking the wrong one.

    MEC-28/PAR-123: a ``{"subject": "group"}`` condition ("whenever a creature you
    control attacks alone, ... untap it.", Raiyuu-shaped) is the same "it"
    ambiguity one level removed — *which* object matched varies every firing, so
    there is no static field to repoint. Here the **parser** decides (it alone
    can tell a bare "it"/"that creature" from an explicit "~": the binder sees
    only specs) and stamps ``target_kind: "trigger_subject"`` with the
    ``GROUP_SUBJECT_KEY_SENTINEL`` as ``trigger_event_key``; this pass only
    resolves the sentinel to the real event field (`_subject_event_key`, the
    lookup the trigger *condition* side already uses). An effect the parser left
    at ``target_kind: None`` under a group trigger names the source explicitly
    and keeps acting on it.
    """
    condition = trigger.get("condition") or {}
    subject = condition.get("subject")
    if subject == "attached_permanent":
        retarget_fields = _ATTACHED_PERMANENT_RETARGET_FIELDS
    elif subject in ("group", "self_or_group") or (subject == "self" and "instance_id_override" in condition):
        # A turn-long trigger pinned to one chosen object ("When that creature dies this turn, its controller …")
        # reads its firing object off the event exactly like a group trigger does.
        retarget_fields = {}
    else:
        return effect_specs
    retargeted: list[EffectSpec] = []
    for e in effect_specs:
        field_name = retarget_fields.get(e.type)
        if field_name is not None and field_name in e.params and e.params[field_name] is None:
            params = dict(e.params)
            params[field_name] = "attached_permanent"
            retargeted.append(EffectSpec(e.type, params, condition=e.condition))
        elif GROUP_SUBJECT_KEY_SENTINEL in (e.params.get("trigger_event_key"), e.params.get("event_key")):
            params = dict(e.params)
            for name in ("trigger_event_key", "event_key"):
                if params.get(name) == GROUP_SUBJECT_KEY_SENTINEL:
                    params[name] = _subject_event_key(trigger)
            retargeted.append(EffectSpec(e.type, params, condition=e.condition))
        elif e.type == "add_counters" and e.params.get("trigger_subject_key") == GROUP_SUBJECT_KEY_SENTINEL:
            # PAR-117: `handlers._add_counters_group_subject_it`'s own
            # sentinel — a bare "it" the parser already confirmed means the
            # RULE 603.1 group subject (its own dedicated, narrowly-matched
            # row, unlike the dict-driven rewrite above which can't tell an
            # ambiguous "it" apart from an explicit "~"/card-name self-buff
            # sharing the same untargeted `add_counters` spec shape).
            # `AddCountersEffect` has no `target_kind` sentinel to repoint —
            # its untargeted mode is this separate `trigger_subject_key`
            # field instead — so this resolves the placeholder straight to
            # `_subject_event_key`'s real per-event field name.
            params = dict(e.params)
            params["trigger_subject_key"] = _subject_event_key(trigger)
            retargeted.append(EffectSpec(e.type, params, condition=e.condition))
        elif GROUP_SUBJECT_KEY_SENTINEL in repr(e.params):
            # A composition node ("bind"/"for_each"/…) carries its effects as nested dicts,
            # and the placeholder sits inside one of them (PAR-123: "it gets +1/+1 for each
            # creature you control") — resolve it at any depth, or it never matches an event.
            retargeted.append(EffectSpec(
                e.type, _resolve_group_sentinel(e.params, _subject_event_key(trigger)),
                condition=e.condition,
            ))
        else:
            retargeted.append(e)
    return retargeted


def _resolve_group_sentinel(node: Any, key: Any) -> Any:
    """``node`` with every ``GROUP_SUBJECT_KEY_SENTINEL`` value replaced by ``key``."""
    if isinstance(node, dict):
        return {k: _resolve_group_sentinel(v, key) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve_group_sentinel(v, key) for v in node]
    return key if node == GROUP_SUBJECT_KEY_SENTINEL else node


def bind_ability(
    spec: AbilitySpec, source: Optional[Any] = None
) -> Union[list[GameEffect], list[ReplacementEffect], TriggeredAbility, list[TriggeredAbility], ActivatedAbility]:
    """Bind one validated `AbilitySpec` into its engine representation.

    Returns:
      * ``spell_effect`` → the list of one-shot effects (goes on a spell's
        ``spell_effects`` / a stack item),
      * ``triggered``    → a `TriggeredAbility`, or a *list* of them for a
        compound multi-event trigger ("~ enters or attacks" — see
        `_SELF_MULTI_EVENT_RE`'s docstring in the segmenter),
      * ``static``       → the list of `StaticAbility` effects,
      * ``replacement``  → the list of `ReplacementEffect`s,
      * ``enter_replacement`` → the list of `EnterAsCopyReplacement`/
        `ChooseCreatureTypeReplacement`/`ChooseColorReplacement`-style
        effects (RULE 614.1c/614.12/601.2b "as ~ enters" — a different family
        from ``replacement``'s event-transform `ReplacementEffect`s, bound
        through `EffectRegistry` instead of `ReplacementRegistry`; routed
        onto `GameObject.enter_as_copy_effects`/``enter_choice_effects`` by
        `attach_to_object`, see its ``enter_replacement`` branch),
      * ``activated``    → an `ActivatedAbility`.

    ``source`` is the `GameObject` the ability belongs to (used as each
    effect's source and to default a trigger's controller).
    """
    spec.validate()
    if spec.ability_kind not in _SUPPORTED_KINDS:
        raise BindError(f"binder does not support ability_kind {spec.ability_kind!r} yet")

    # Parser specs carry an exact oracle-text clause as provenance. Hand-authored
    # catalogue specs deliberately leave it blank: their display text must come
    # from the bound card, never from an unofficial translation in source code.
    description = _ability_description(source, spec)

    if spec.ability_kind == "replacement":
        # A different whitelist (ReplacementRegistry, not EffectRegistry) —
        # each `EffectSpec.type` here names a replacement family (e.g.
        # "prevent_damage"), not a one-shot effect.
        replacements = build_replacements(spec.effects, source)
        for effect in replacements:
            if not effect.description:
                effect.description = description
        return replacements

    if spec.ability_kind == "enter_replacement":
        # RULE 614.1c/614.12: bound through `EffectRegistry` (unlike
        # "replacement"'s `ReplacementRegistry`) since these aren't pure
        # event-transform `ReplacementEffect`s.
        effects = build_effects(spec.effects, source)
        for effect in effects:
            if not effect.description:
                effect.description = description
        return effects

    # "Activate only once each turn." (Quirion Ranger/Scryb Ranger-shaped) —
    # `catalogue.handlers`'s once-per-turn handler claims the clause as a
    # marker `EffectSpec` (`ONCE_PER_TURN_MARKER`) rather than a real
    # one-shot effect, since it isn't one; strip it here before building real
    # effects and fold it into `ActivatedAbility.once_per_turn` instead
    # (mirroring `TriggeredAbility.once_per_turn`'s RULE 603.2 stamp).
    once_per_turn = False
    per_turn_limit = 0
    sorcery_speed_only = False
    only_during_your_turn = False
    only_before_attackers = False
    once_per_game = False  # PAR-28 RULE 702.177a Exhaust / Power-up
    keyword_label: Optional[str] = None  # PAR-207: "exhaust" / "power-up", which of the two it was printed as
    powerup_cost_reduction = False  # PAR-28 Power-up
    from_hand = False  # PAR-28 RULE 702.57a Forecast
    activation_condition: Optional[dict[str, Any]] = None
    x_spend_color: Optional[str] = None  # PAR-109: "Spend only black mana on X."
    effect_specs = spec.effects
    if spec.ability_kind == "spell_effect":
        # PAR-109: "Spend only black mana on X." as a spell's own line (Consume Spirit) — the spell-side sibling
        # of the activated fold below: `GameEngine.effective_cast_cost` reads ``x_spend_color_restriction``.
        spell_marker = next((e for e in effect_specs if e.type == X_SPEND_COLOR_MARKER), None)
        if spell_marker is not None:
            source.x_spend_color_restriction = str(spell_marker.params.get("color") or "") or None
            effect_specs = [e for e in effect_specs if e.type != X_SPEND_COLOR_MARKER]
        # MEC-131: "X can't be greater than the number of snow lands you control." (Winter's Chill) — read by
        # `GameEngine.can_cast`, which refuses an announced X above the selector's count.
        cap_marker = next((e for e in effect_specs if e.type == X_CAP_MARKER), None)
        if cap_marker is not None:
            source.x_cap_selector = cap_marker.params.get("selector")
            effect_specs = [e for e in effect_specs if e.type != X_CAP_MARKER]
    if spec.ability_kind == "activated":
        x_color_marker = next((e for e in effect_specs if e.type == X_SPEND_COLOR_MARKER), None)
        if x_color_marker is not None:
            x_spend_color = str(x_color_marker.params.get("color") or "") or None
        limits = [int(e.params.get("count", 1)) for e in effect_specs if e.type == ONCE_PER_TURN_MARKER]
        if limits:
            per_turn_limit = min(limits)
            once_per_turn = per_turn_limit == 1
            # PAR-256: Boast's label rides on its once-per-turn marker (Exhaust/Power-up use the once-per-game one).
            keyword_label = next(
                (e.params["keyword"] for e in effect_specs if e.type == ONCE_PER_TURN_MARKER and e.params.get("keyword")),
                None,
            )
        if any(e.type == SORCERY_SPEED_MARKER for e in effect_specs):
            sorcery_speed_only = True
        if any(e.type == ONLY_DURING_YOUR_TURN_MARKER for e in effect_specs):
            only_during_your_turn = True
        if any(e.type == ONLY_BEFORE_ATTACKERS_MARKER for e in effect_specs):
            only_before_attackers = True
        once_marker = next((e for e in effect_specs if e.type == ACTIVATE_ONLY_ONCE_MARKER), None)
        if once_marker is not None:
            once_per_game = True
            keyword_label = once_marker.params.get("keyword") or None
        if any(e.type == POWERUP_COST_REDUCTION_MARKER for e in effect_specs):
            powerup_cost_reduction = True
        if any(e.type == FROM_HAND_MARKER for e in effect_specs):
            from_hand = True
        # PAR-10: "…and only if `<condition>`." — the same marker-then-strip
        # shape as the two above, folded into `ActivationCost.
        # activation_condition` instead of a flag.
        # PAR-176: several restriction sentences/atoms each carry a condition; every one must hold (RULE 602.5),
        # so they are conjoined rather than the first winning.
        condition_markers = [dict(e.params.get("condition") or {})
                             for e in effect_specs if e.type == ACTIVATION_CONDITION_MARKER]
        if len(condition_markers) == 1:
            activation_condition = condition_markers[0]
        elif condition_markers:
            activation_condition = {"kind": "all", "conditions": condition_markers}
        # Strip every timing/cap/condition marker before building real
        # effects (RULE 602.5d / 603.2) — each is folded into the
        # ActivatedAbility/cost, not a GameEffect.
        effect_specs = [
            e for e in effect_specs
            if e.type not in (
                ONCE_PER_TURN_MARKER, SORCERY_SPEED_MARKER,
                ONLY_DURING_YOUR_TURN_MARKER, ONLY_BEFORE_ATTACKERS_MARKER, ACTIVATION_CONDITION_MARKER,
                ACTIVATE_ONLY_ONCE_MARKER, POWERUP_COST_REDUCTION_MARKER,
                FROM_HAND_MARKER, X_SPEND_COLOR_MARKER,
            )
        ]

    # PAR-135: "Do this only once each turn." — a marker for the optional action's own cap, folded into
    # `TriggeredAbility.action_once_per_turn` (the trigger itself still fires every time).
    action_key: Optional[str] = None
    if spec.ability_kind == "triggered":
        folded = fold_action_limit(effect_specs, ACTION_ONCE_PER_TURN_MARKER, spec.raw_text or description)
        if folded is None:
            raise BindError(f"a 'do this only once each turn' limit with nowhere to record it: {spec.raw_text!r}")
        effect_specs, has_action_limit = folded
        if has_action_limit:
            action_key = spec.raw_text or description

    if spec.ability_kind == "triggered":
        assert spec.trigger is not None  # validate() guarantees this
        effect_specs = _retarget_implicit_subject_effects(effect_specs, spec.trigger)

    effects = build_effects(effect_specs, source, copy_targets_text=spec.raw_text or None)

    if spec.ability_kind == "spell_effect":
        return effects

    if spec.ability_kind == "triggered":
        mode_blocks = spec.modes
        if (mode_blocks and isinstance(spec.trigger["event"], str)
                and (spec.trigger.get("condition") or {}).get("subject") in ("group", "self_or_group")):
            # "turn that creature face up or put a +1/+1 counter on it" (Staff Room): each mode names the
            # firing object, so the group-subject placeholder is resolved inside the mode bodies too.
            key = _subject_event_key(spec.trigger)
            mode_blocks = {**mode_blocks, "options": [
                [
                    EffectSpec(e.type, _resolve_group_sentinel(e.params, key), condition=e.condition)
                    if isinstance(e, EffectSpec) else _resolve_group_sentinel(e, key)
                    for e in option
                ]
                for option in mode_blocks["options"]
            ]}
        modes = _build_mode_entries(mode_blocks, source) if mode_blocks else None
        trigger_event = spec.trigger["event"]

        def _one(event: str, own_effects: list[GameEffect]) -> TriggeredAbility:
            # `_trigger_condition`/`_subject_event_key` key off *this
            # specific* event (e.g. DAMAGE's subject key differs from every
            # other event's) — computed per-event via a single-event trigger
            # dict, never off the original (possibly list-valued) ``event``
            # key, which `_SUBJECT_EVENT_KEYS.get(...)` can't hash anyway.
            single_trigger = {**spec.trigger, "event": event}
            capture_event = None
            if spec.trigger.get("batch"):
                # RULE 603.2: "that many" is the count when it triggered, per ability.
                def capture_event(firing_event, context, members=_batch_members(single_trigger, source)):
                    matched = members(firing_event, context)
                    captured = firing_event.copy_with(
                        matching_count=len(matched),
                        matching_ids=list(dict.fromkeys(
                            m.get(_subject_event_key({**single_trigger, "event": single_trigger["batch"]["of"]}))
                            for m in matched
                        )),
                        matching_opponents=len({m.get("target_id") for m in matched
                                                if m.get("is_player")}),
                        # RULE 603.2c: "each of those opponents" -- the players the batch damaged, in event order.
                        matching_opponent_ids=list(dict.fromkeys(
                            m.get("target_id") for m in matched if m.get("is_player"))),
                        # RULE 603.10a / 608.2h: "the total power of those creatures" is their power as each last
                        # existed, which the DIES member recorded; zero for a member kind that carries no power.
                        matching_power=sum(int(m.get("power") or 0) for m in matched),
                    )
                    captured.turn = firing_event.turn
                    return captured
            if spec.trigger.get("contributors"):
                # RULE 603.2: "those creatures" / "that damage" are the matching
                # contributors as of when it triggered, per ability.
                def capture_event(firing_event, context, members=_contributor_members(single_trigger, source)):
                    matched = members(firing_event, context)
                    ids = list(dict.fromkeys(m.get("source_id") for m in matched))
                    captured = firing_event.copy_with(
                        matching_count=len(ids),
                        matching_ids=ids,
                        matching_amount=sum(int(m.get("amount") or 0) for m in matched),
                        # MEC-104: "the number of opponents dealt damage this way".
                        matching_opponents=len({m.get("target_id") for m in matched}),
                    )
                    captured.turn = firing_event.turn
                    return captured
            if spec.trigger.get("attackers_declared"):
                from ..trigger_quantities import capture_attackers

                def capture_event(firing_event, context, head=spec.trigger["attackers_declared"], src=source):
                    return capture_attackers(firing_event, context, head, src)

            from ..effects.life_sacrifice import DestroyEffect

            from ..effects.composition import TriggerRelatedReferentEffect

            related_destroy = next((effect for effect in own_effects if (
                getattr(effect, "trigger_related", False) and isinstance(effect, DestroyEffect)
            ) or isinstance(effect, TriggerRelatedReferentEffect)), None)
            if related_destroy is not None:
                previous_capture = capture_event

                def capture_event(firing_event, context, prior=previous_capture,
                                  filt=related_destroy.related_filter, src=source):
                    # RULE 603.2/608.2h: the head's quality is tested when it fires; changing colors
                    # afterwards cannot exchange the blockers that "that creature" names.
                    from ..combat import matches_object_filter

                    captured = prior(firing_event, context) if prior else firing_event
                    related = []
                    for iid in firing_event.get("related_ids") or []:
                        obj = context.state.find_object(iid)
                        if obj is not None and matches_object_filter(obj, filt, reference=src, state=context.state):
                            related.append([iid, obj.zone_incarnation])
                    # PAR-227: the same pairs feed `TriggerRelatedReferentEffect`'s per-relation body.
                    result = captured.copy_with(destruction_related=related, block_related=related)
                    result.turn = firing_event.turn
                    return result

            if spec.trigger.get("exile_creature_pool"):
                from ..effects.exile_creature_token_copy import matching_exile_members

                def capture_event(firing_event, context, src=source):
                    members = matching_exile_members(firing_event, getattr(src, "controller_id", None))
                    captured = firing_event.copy_with(exile_pool_visits=[
                        [member.get("instance_id"), member.get("zone_incarnation")] for member in members])
                    captured.turn = firing_event.turn
                    return captured

            ability = TriggeredAbility(
                trigger_event=event,
                capture_event=capture_event,
                effects=own_effects,
                modes=modes,
                modes_or_both=bool(spec.modes.get("or_both", False)) if spec.modes else False,
                modes_choose=int(spec.modes.get("choose", 1)) if spec.modes else 1,
                modes_at_least=bool(spec.modes.get("at_least", False)) if spec.modes else False,
                modes_repeatable=bool(spec.modes.get("repeatable", False)) if spec.modes else False,
                modes_exhaust_per_turn=bool(spec.modes.get("exhaust_per_turn", False)) if spec.modes else False,
                modes_exhaust_permanent=bool(spec.modes.get("exhaust_permanent", False)) if spec.modes else False,
                modes_optional=bool(spec.modes.get("optional", False)) if spec.modes else False,
                modes_random=bool(spec.modes.get("random", False)) if spec.modes else False,
                modes_distinct_players=bool(spec.modes.get("distinct_players", False)) if spec.modes else False,
                haunt_linked=bool(spec.modes) and any(e.type == "haunt_linked_death" for e in spec.effects),
                modes_override=spec.modes.get("override") if spec.modes else None,
                # PAR-30 (Confusion in the Ranks) — "its controller chooses
                # …": `TriggeredAbility.controller_from_trigger_event`.
                controller_from_trigger_event=(
                    spec.trigger.get("chooser") == "trigger_subject_controller"
                ),
                condition=_trigger_condition(single_trigger, source),
                optional=spec.optional,
                controller_id=getattr(source, "controller_id", None),
                source=source,
                description=description,
                reflexive=bool(spec.trigger.get("reflexive", False)),
                # RULE 605.1b/605.4: a triggered *mana* ability resolves
                # immediately instead of using the stack (Wild Growth,
                # Kinnan) — see `TriggeredAbility.mana_ability`.
                mana_ability=bool(spec.trigger.get("mana_ability", False)),
                functions_while_suspended=bool(spec.trigger.get("functions_while_suspended", False)),
                # RULE 603.2/PAR-14: "This ability triggers only once each
                # turn."/"…for the first time each turn." — both printed
                # spellings fold to the same `AbilitySpec.trigger["limit"]`
                # flag in `segmenter.segment_line`; the `once_per_turn`/
                # `_last_triggered_turn` mechanism itself already existed
                # (built for Dionus, Elvish Archdruid's granted ability),
                # this is the first oracle-text path that reaches it.
                once_per_turn=bool(spec.trigger.get("limit", False)),
                # PAR-135: "Do this only once each turn." limits the action (gated `seq` + stamp in the
                # effect list), not the trigger; the key lets a repeat firing skip its prompt.
                action_key=action_key,
                # RULE 113.6a/PAR-16: inferred straight off the effect list,
                # the same "effect and permission always travel together"
                # shape `graveyard_zone` uses below for the activated half.
                functions_from_graveyard=(
                    # RULE 603.10a (PAR-234): "when enchanted Forest is put into a graveyard, return this card from your
                    # graveyard" (Genju) triggers while the Aura is still on the battlefield (the host's departure looks
                    # back at it); only the *resolution* finds it in the graveyard, so it is no graveyard-only ability.
                    (spec.trigger.get("condition") or {}).get("subject") != "attached_permanent"
                    and any(_returns_self_from_graveyard(e) for e in own_effects)
                ) or (
                    # RULE 113.6k / 603.6c: "when ~ is put into a graveyard from
                    # anywhere" can't trigger from the battlefield, so it functions
                    # from the graveyard it was put into (it never looks back).
                    event == EventType.PUT_INTO_GRAVEYARD
                    and (spec.trigger.get("condition") or {}).get("subject") == "self"
                ) or (
                    # RULE 113.6k / 603.6c (PAR-292): "when this card is put into your graveyard from your library"
                    # (Gaea's Blessing, Narcomoeba) names the card's own mill, which it only sees from the graveyard
                    # it arrived in -- whatever the ability's effect is, not just a self-return.
                    event == EventType.CARDS_MILLED and bool(spec.trigger.get("milled_source"))
                ),
                # RULE 601.2i (MEC-43): "When you cast this spell, …" is
                # the one trigger shape genuinely meant to fire while its
                # source is still on the **stack** — inferred purely from
                # the trigger's own shape (a `SPELL_CAST` event scoped to
                # ``{"subject": "self"}``), never from an ordinary "you"/
                # "group" condition that would *also* happen to match the
                # object's own casting (see `TriggeredAbility.
                # functions_from_stack`'s own docstring for why that
                # distinction matters).
                functions_from_stack=(
                    event in (EventType.SPELL_CAST, EventType.CAST_COST_PAID)
                    and isinstance(spec.trigger.get("condition"), dict)
                    and spec.trigger["condition"].get("subject") == "self"
                ),
                functions_from_hand=(event == EventType.RETURNED_TO_HAND
                                     and (spec.trigger.get("condition") or {}).get("subject") == "self"),
            )
            if event == EventType.SAGA_CHAPTER:
                ability.saga_chapters = tuple(single_trigger.get("chapter") or ())
            return ability

        if isinstance(trigger_event, list):
            # RULE 603.1's compound "~ enters or attacks" (The Wise Mothman,
            # `parser.oracle.segmenter._SELF_MULTI_EVENT_RE`) — one
            # `TriggeredAbility` per listed event, each with its own freshly
            # bound effects (never sharing effect instances/state across
            # the two abilities). `attach_to_object` extends
            # `triggered_abilities` with this list instead of appending a
            # single ability.
            siblings = [_one(evt, build_effects(effect_specs, source)) for evt in trigger_event]
            # RULE 603.2: "This ability triggers only once each turn" limits the one printed ability, not each event
            # it watches ("whenever you activate an ability of a creature" watches two events).
            for sibling in siblings[1:]:
                sibling.limit_group = siblings[0]
            return siblings
        return _one(trigger_event, effects)

    if spec.ability_kind == "static":
        # Each effect is a `StaticAbility` (from the anthem/grant_keyword/…
        # registry factories); the continuous-effects engine reads them off
        # the battlefield. Label any that arrived without their own text.
        for effect in effects:
            if isinstance(effect, StaticAbility) and not effect.description:
                effect.description = description
        return effects

    # activated: recognize the full cost (mana, {T}/{Q}, sacrifice, pay life,
    # discard, remove counters) from the spec's cost dict / text.
    cost = parse_activation_cost(spec.cost)
    if x_spend_color:
        cost.x_spend_color = x_spend_color
    if sorcery_speed_only:
        # RULE 602.5d — the "Activate only as a sorcery" body marker folds into
        # the cost's timing flag (`can_activate` already enforces it).
        cost.sorcery_speed_only = True
    if only_during_your_turn:
        # RULE 602.5d's wider sibling — see `ONLY_DURING_YOUR_TURN_MARKER`.
        cost.only_during_your_turn = True
    if only_before_attackers:
        # PAR-165 -- RULE 508.1 step cut-off on top of the own-turn gate.
        cost.only_before_attackers = True
    if activation_condition:
        cost.activation_condition = activation_condition
    if any(
        isinstance(e, (ReturnSelfFromGraveyardToBattlefieldEffect, ReturnSelfFromGraveyardToHandEffect))
        for e in effects
    ):
        # PAR-10/PAR-16: "Return this card from your graveyard to the
        # battlefield[, tapped]/to your hand." is always this ability's
        # entire body on a real card — the ability lives in the graveyard,
        # not the battlefield (`can_activate`'s `graveyard_zone` branch).
        cost.graveyard_zone = True
    if any(isinstance(e, PutSelfOntoBattlefieldFromHandEffect) for e in effects):
        # "{N}: Put this card from your hand onto the battlefield." (Talon
        # Gates of Madara-shaped) — same inference, `hand_zone`'s own
        # branch of `can_activate`.
        cost.hand_zone = True
    if from_hand:
        # PAR-28 / RULE 702.57a: a forecast ability is activated from the
        # card's hand — same `hand_zone` branch of `can_activate`.
        cost.hand_zone = True
    activated_modes = None
    if spec.modes:
        # RULE 700.2 on an *activated* ability (MEC-43, Umezawa's Jitte's
        # "Remove a charge counter: Choose one — …") — the same
        # `_build_mode_entries` a modal spell/triggered ability already
        # uses. Deliberately scoped to the plain "choose one" shape only:
        # `GameEngine._resolve_activation_mode` (the only consumer of
        # `ActivatedAbility.modes`) has no "or both"/"choose N or more"
        # branch, since no activated ability in this cache needs one yet —
        # fail loudly here rather than silently mis-binding a shape the
        # engine side can't actually resolve.
        if spec.modes.get("choose", 1) != 1 or spec.modes.get("or_both") or spec.modes.get("at_least"):
            raise NotImplementedError(
                "modal activated abilities only support plain 'choose one' so far"
            )
        activated_modes = _build_mode_entries(spec.modes, source)
    if powerup_cost_reduction:
        cost.powerup_cost_reduction = True
    cost.ability_keyword = keyword_label
    cost.targets_own_creature = any(
        spec.frame is not None and spec.frame.names_creatures("you")  # RULE 109.4: a creature its controller controls
        for effect in effects for spec in getattr(effect, "target_specs", ())
    )
    return ActivatedAbility(
        effects=effects,
        cost=cost,
        source=source,
        description=description,
        once_per_turn=once_per_turn,
        per_turn_limit=per_turn_limit,
        modes=activated_modes,
        modes_exhaust=(spec.modes.get("exhaust") if spec.modes else None),
        once_per_game=once_per_game,
        attach_kind=cost.attach_kind,
        keyword_label=keyword_label,
    )


def attach_keyword(obj: Any, spec: AbilitySpec) -> bool:
    """Dock a ``keyword`` spec onto the object (RULE 702).

    Returns ``True`` if the keyword was docked. Flag (parameterless) keywords —
    ``flying``, ``deathtouch``, … — join ``obj.intrinsic_keywords``, where the
    combat engine reads them. Parametric keywords are also docked now, each in
    the form the engine that consumes it expects:

    * **landwalk** (``{"name": "landwalk", "quality": "island"}``) → the
      specific variant slug ``"islandwalk"`` joins ``intrinsic_keywords``,
      which `combat.landwalk_subtypes` reads (RULE 702.14);
    * every parametric keyword's full parameter is also kept on
      ``obj.parametric_keywords`` (``name`` → ``{n|cost|quality}``) so the
      cost/combat-math consumers (kicker, annihilator, ward, protection
      quality) can read it — a carried record, behaviour where wired.
    """
    spec.validate()
    keyword = spec.keyword or {}
    name = keyword.get("name")
    if not name:
        return False
    if not hasattr(obj, "intrinsic_keywords"):
        obj.intrinsic_keywords = set()
    is_parametric = bool(_PARAMETRIC_KEYWORD_KEYS & keyword.keys())
    if not is_parametric:
        obj.intrinsic_keywords.add(str(name))
        # RULE 113.2c: "Cascade, cascade" is two instances; the set above can only say "has it".
        counts = getattr(obj, "intrinsic_keyword_instances", None)
        if counts is None:
            counts = obj.intrinsic_keyword_instances = {}
        if int(keyword.get("instances") or 1) > 1:
            counts[str(name)] = int(keyword["instances"])
        else:
            counts.pop(str(name), None)
        return True

    # Parametric: keep the parameter, and dock the shape combat/cost expects.
    params = {k: v for k, v in keyword.items() if k != "name"}
    if not hasattr(obj, "parametric_keywords"):
        obj.parametric_keywords = {}
    obj.parametric_keywords[str(name)] = params
    if name == "landwalk" and keyword.get("quality"):
        # e.g. "island" → the "islandwalk" slug the combat engine recognizes.
        variant = str(keyword["quality"]).strip().lower().split()[0]
        obj.intrinsic_keywords.add(f"{variant}walk")
    return True


def _ability_description(source: Any, spec: AbilitySpec) -> str:
    """Use canonical card text; parser provenance is a fallback."""
    card = getattr(source, "card", source)
    oracle = str(getattr(card, "oracle_text", "") or "")
    # RULE 606.1: a planeswalker's loyalty abilities are separate printed
    # lines. The stack shows only the one being activated, not the whole card.
    loyalty_line = _loyalty_oracle_line(oracle, spec)
    if loyalty_line:
        return loyalty_line
    return oracle or spec.raw_text or ""


_LOYALTY_LINE_RE = re.compile(r"^\s*([+\u2212\-\u2013]?)\s*(\d+|X)\s*:", re.IGNORECASE)


def _loyalty_oracle_line(oracle: str, spec: AbilitySpec) -> str:
    """The oracle line of this spec's loyalty ability ("" if not one / no match)."""
    cost = spec.cost if isinstance(spec.cost, dict) else None
    if not cost or "loyalty" not in cost or "\n" not in oracle:
        return ""
    wanted = str(cost["loyalty"]).lower().lstrip("+")
    for line in oracle.split("\n"):
        m = _LOYALTY_LINE_RE.match(line)
        if not m:
            continue
        sign = "-" if m.group(1) in ("\u2212", "-", "\u2013") else ""
        magnitude = m.group(2).lower()
        if (sign + magnitude).lstrip("0") == wanted.lstrip("0") or (sign + magnitude) == wanted:
            return line.strip()
    return ""


def _keyword_activated_ability(obj: Any, spec: AbilitySpec) -> Optional[ActivatedAbility]:
    """Create a live activated ability for attach-style keywords like Equip,
    and for a card's own bare RULE 702.28/702.29 Cycling (PAR-9)."""
    keyword = spec.keyword or {}
    name = str(keyword.get("name") or "")
    if name == "outlast":
        cost_text = keyword.get("cost")
        if not cost_text:
            return None
        # RULE 702.107a: printed cost plus {T}, with sorcery timing.
        cost = parse_activation_cost(f"{cost_text}, {{T}}")
        cost.sorcery_speed_only = True
        cost.ability_keyword = name
        return ActivatedAbility(
            effects=[AddCountersEffect(source=obj)],
            cost=cost, source=obj, description=f"Outlast {cost_text}", keyword_label=name,
        )
    if name == "reinforce":
        cost_text, amount = keyword.get("cost"), keyword.get("n")
        if not cost_text or not isinstance(amount, int) or amount <= 0:
            return None
        # RULE 702.77a: discard this card from hand to put counters on any target creature.
        cost = parse_activation_cost(f"{cost_text}, Discard this card")
        return ActivatedAbility(
            effects=[AddCountersEffect(amount=amount, target_kind="creature", source=obj)],
            cost=cost, source=obj, description=f"Reinforce {amount} — {cost_text}", keyword_label=name,
        )
    if name == "cycling":
        return _cycling_activated_ability(obj, spec, keyword)
    if name == "craft":
        from ...parser.oracle.catalogue.craft import parse_craft
        from ...parser.oracle.normalize import strip_reminder_text
        from ..craft import CraftReturnEffect

        for line in strip_reminder_text(obj.card.oracle_text).splitlines():
            parsed = parse_craft(line)
            if parsed is not None:
                mana, material = parsed
                cost = ActivationCost(
                    mana=ManaCost.parse(mana), exile_self=True, sorcery_speed_only=True,
                    exile_others=(material["minimum"], material["word"]), craft_materials=material,
                )
                return ActivatedAbility(
                    effects=[CraftReturnEffect(source=obj)], cost=cost, source=obj,
                    description=line.strip(), keyword_label=name,
                )
        return None
    if name == "aura_swap":
        from ..effects.aura_swap import AuraSwapEffect

        cost_text = keyword.get("cost")
        if not cost_text:
            return None
        return ActivatedAbility(
            effects=[AuraSwapEffect(source=obj)], cost=parse_activation_cost(cost_text),
            source=obj, description=f"Aura swap {cost_text}", keyword_label=name,
        )
    if name == "transfigure":
        cost_text = keyword.get("cost")
        if not cost_text:
            return None
        # RULE 702.71a: the sacrificed permanent's last battlefield mana value sets both search bounds.
        cost = parse_activation_cost(f"{cost_text}, Sacrifice this permanent")
        cost.sorcery_speed_only = True
        return ActivatedAbility(
            effects=build_effects([EffectSpec("search", {
                "criteria": {"type": "creature"}, "destination": "battlefield",
                "mana_value_from": {"source": "sacrificed", "cmp": "eq"},
            })], source=obj),
            cost=cost, source=obj, description=f"Transfigure {cost_text}", keyword_label=name,
        )
    if name == "transmute":
        return _transmute_activated_ability(obj, spec, keyword)
    if name == "crew":
        return _crew_activated_ability(obj, spec, keyword)
    if name == "saddle":
        return _saddle_activated_ability(obj, spec, keyword)
    if name == "station":
        return _station_activated_ability(obj, spec)
    if name in {"unearth", "embalm", "eternalize", "encore", "scavenge"}:
        return _graveyard_keyword_activated_ability(obj, spec, keyword)
    if name not in {"equip", "fortify", "reconfigure"}:
        return None

    cost_text = keyword.get("cost")
    if not cost_text:
        # BUG-1: the parser recorded no cost (an unparsed "Equip\u2014<cost>" line); binding it as {0} would make the attach free.
        return None
    target_kind = "permanent"
    # RULE 301.5c/306.2/702.151b: none of Equip/Fortify/Reconfigure tap the
    # source as part of their cost — it's exactly the printed cost, payable
    # (and re-payable) any number of times at sorcery speed. Don't graft a
    # {T} onto it: that would tap the permanent and block re-activation.
    cost = parse_activation_cost(cost_text)
    # Bug report, 2026-09-04: all three keywords' own reminder text ends
    # "Activate only as a sorcery." (RULE 702.6c/702.32b/702.151c) — the
    # comment above already said as much, but nothing here ever actually
    # set the flag `GameEngine._sorcery_speed_ok` checks, so Equip/Fortify/
    # Reconfigure were legal to activate at instant speed.
    cost.sorcery_speed_only = True
    cost.attach_kind = name
    # Equip/Reconfigure target "a creature you control" (RULE 702.6a/702.151a) — what Professor Hojo's discount asks about.
    cost.targets_own_creature = name in ("equip", "reconfigure")
    return ActivatedAbility(
        effects=[AttachEffect(target_kind=target_kind)],
        cost=cost,
        source=obj,
        description=_ability_description(obj, spec) or f"{name}",
        attach_kind=name,
        once_per_turn=bool(keyword.get("once_per_turn")),
    )


#: RULE 702.41 Affinity — quality word (lower-cased, trailing "s" trimmed)
#: → the `continuous.count_selector` name for "for each `<quality>` you
#: control". Only the qualities `count_selector` actually supports; an
#: unrecognised one (a rare tribal "Affinity for Dwarves") synthesizes
#: nothing, leaving the keyword recognised-but-inert rather than wrong
#: (fail-closed, PAR-23).
_AFFINITY_SELECTORS: dict[str, "str | dict[str, Any]"] = {
    # "Affinity for tokens" (Junk Winder) — a structured selector over the tokens you control.
    "token": {"zone": "battlefield", "of": "you", "filter": {"token": True}},
    "artifact": "artifacts_you_control",
    "creature": "creatures_you_control",
    "land": "lands_you_control",
    "plain": "lands_you_control_of_type_plains",
    "island": "lands_you_control_of_type_island",
    "swamp": "lands_you_control_of_type_swamp",
    "mountain": "lands_you_control_of_type_mountain",
    "forest": "lands_you_control_of_type_forest",
}


def _attach_affinity_static(obj: Any, spec: AbilitySpec) -> None:
    """RULE 702.41: "Affinity for `<quality>`" — "This spell costs {1} less
    to cast for each `<quality>` you control." Synthesized as a
    ``layer="cost"``/``affects="self"`` `StaticAbility` on ``obj.static_
    effects`` with ``params={"generic": 1, "per": <count_selector>}`` —
    exactly the shape `continuous.self_cost_reduction_for` /
    `_cost_static_amount` already read for a hand-authored Delve/Affinity-
    style reduction, just now driven by the keyword itself (PAR-23).
    """
    keyword = spec.keyword or {}
    if str(keyword.get("name") or "") != "affinity":
        return
    quality = str(keyword.get("quality") or "").strip().lower()
    quality = quality[:-1] if quality.endswith("s") else quality  # "artifacts" → "artifact"
    selector = _AFFINITY_SELECTORS.get(quality)
    if selector is None:
        return
    obj.static_effects.append(
        StaticAbility(
            layer="cost",
            affects="self",
            params={"generic": 1, "per": selector},
            source=obj,
            description=_ability_description(obj, spec) or f"Affinity for {keyword.get('quality')}",
        )
    )


#: Normalised keyword name the parser gives RULE 702.161 Living metal.
LIVING_METAL_KEYWORD = "living_metal"


def _attach_living_metal_static(obj: Any, spec: AbilitySpec) -> None:
    """RULE 702.161a: "Living metal" means "During your turn, this permanent is an artifact creature in
    addition to its other types." A layer-4 (RULE 613.1d) `type_change` gated on the controller's turn, like
    a crewed Vehicle but standing. RULE 208.1/301.7: a Vehicle's printed P/T lives in ``vehicle_*``, so it is
    passed as the creature's P/T (without it the creature would be 0/0 and die to RULE 704.5f)."""
    if str((spec.keyword or {}).get("name") or "") != LIVING_METAL_KEYWORD:
        return
    params: dict[str, Any] = {"add_types": ["artifact", "creature"], "active_if": {"kind": "your_turn"}}
    vehicle_power = getattr(obj.card, "vehicle_power", None)
    vehicle_toughness = getattr(obj.card, "vehicle_toughness", None)
    if vehicle_power is not None:
        params["power"] = vehicle_power
    if vehicle_toughness is not None:
        params["toughness"] = vehicle_toughness
    obj.static_effects.append(
        StaticAbility(
            layer="type", affects="self", params=params, source=obj,
            description=_ability_description(obj, spec) or "Living metal",
        )
    )


def _graveyard_keyword_activated_ability(
    obj: Any, spec: AbilitySpec, keyword: dict[str, Any]
) -> Optional[ActivatedAbility]:
    """RULE 702.84 Unearth / 702.128 Embalm / 702.129 Eternalize — three
    `KeywordShape.COST` keywords whose whole rules text is a sorcery-speed
    activated ability that functions from the *graveyard* (PAR-25). All
    were parser-recognized (a bare keyword-line claim) but bound to
    nothing, the same "recognized but inert" gap PAR-9 closed for Cycling
    and MEC-29/MEC-40 for Crew/Saddle.

    `ActivationCost.graveyard_zone` (the source must sit in the player's
    graveyard — reused from PAR-10's "return this from your graveyard"
    activated-ability family) + `sorcery_speed_only`. Unearth returns the
    card itself; Embalm/Eternalize exile it and make a modified token copy.
    """
    name = str(keyword.get("name") or "")
    cost = parse_activation_cost(keyword.get("cost") or "{0}")
    cost.graveyard_zone = True
    cost.sorcery_speed_only = True
    cost.ability_keyword = name  # "whenever you activate an eternalize or embalm ability" reads this label
    if name == "unearth":
        effects: list[GameEffect] = [UnearthEffect(source=obj)]
    elif name == "encore":
        from ..effects.keyword_mechanics import EncoreEffect
        cost.exile_self = True
        effects = [EncoreEffect(source=obj)]
    elif name == "scavenge":
        cost.exile_self = True
        effects = [AddCountersEffect(amount=max(0, int(obj.power or 0)), target_kind="creature", source=obj)]
    elif name == "eternalize":
        # RULE 702.129a: the token is a 4/4 (black Zombie) copy.
        effects = [EmbalmEternalizeEffect(set_power=4, set_toughness=4, source=obj)]
    else:  # embalm — RULE 702.128a: same P/T as the card, a white Zombie.
        effects = [EmbalmEternalizeEffect(source=obj)]
    return ActivatedAbility(
        effects=effects,
        cost=cost,
        source=obj,
        description=_ability_description(obj, spec) or name.capitalize(),
    )


def granted_graveyard_keyword_ability(obj: Any, name: str, cost_text: str) -> ActivatedAbility:
    """ENG-67: the activated ability a *granted* graveyard keyword ("Each creature card in your graveyard has unearth
    {2}{B}") gives ``obj`` -- the printed keyword's own builder with the grant's cost (RULE 702.84a, 113.6)."""
    ability = _graveyard_keyword_activated_ability(obj, AbilitySpec("static"), {"name": name, "cost": cost_text})
    ability.description = f"{name.capitalize()} {cost_text}"
    return ability


def granted_outlast_ability(obj: Any, cost_text: str) -> ActivatedAbility:
    return _keyword_activated_ability(obj, AbilitySpec("keyword", keyword={"name": "outlast", "cost": cost_text}))


def _cycling_activated_ability(
    obj: Any, spec: AbilitySpec, keyword: dict[str, Any]
) -> Optional[ActivatedAbility]:
    """RULE 702.29: discard this card to draw, or to search for the type it names."""
    cost_text = keyword.get("cost")
    if not cost_text:
        return None
    typecycling = keyword.get("cycling_type") or keyword.get("quality")
    if not keyword.get("cycling_type") and any(
        getattr(a.cost, "discard_self", False) and not getattr(a.cost, "is_cycling", False)
        for a in obj.activated_abilities
    ):
        return None
    cost = parse_activation_cost(f"{cost_text}, Discard this card")
    cost.is_cycling = True
    return ActivatedAbility(
        effects=build_effects([EffectSpec("search", {
            "criteria": {"type": "land", "basic": True} if typecycling == "basic land" else {"type": typecycling},
            "destination": "hand", "reveal": True, "optional": True, "player": "you",
        }) if typecycling else EffectSpec("draw", {"count": 1})], source=obj),
        cost=cost,
        source=obj,
        description=_ability_description(obj, spec) or "Cycling",
    )


def granted_typecycling_ability(obj, cost_text, card_type):
    return _cycling_activated_ability(
        obj, AbilitySpec("static"), {"cost": cost_text, "cycling_type": card_type},
    )


def _transmute_activated_ability(
    obj: Any, spec: AbilitySpec, keyword: dict[str, Any]
) -> Optional[ActivatedAbility]:
    """RULE 702.53a: discard from hand to tutor for the same mana value."""
    cost_text = keyword.get("cost")
    if not cost_text:
        return None
    cost = parse_activation_cost(f"{cost_text}, Discard this card")
    cost.sorcery_speed_only = True
    return ActivatedAbility(
        effects=build_effects([EffectSpec("search", {
            "criteria": {"min_mana_value": obj.mana_value, "max_mana_value": obj.mana_value},
            "destination": "hand",
            "reveal": True,
        })], source=obj),
        cost=cost,
        source=obj,
        description=spec.raw_text or f"Transmute {cost_text}",
    )


def _crew_activated_ability(
    obj: Any, spec: AbilitySpec, keyword: dict[str, Any]
) -> Optional[ActivatedAbility]:
    """RULE 702.122a: "Crew N" — "Tap any number of other untapped creatures
    you control with total power N or greater: This permanent becomes an
    artifact creature until end of turn." Like Cycling before PAR-9, "Crew N"
    was recognized by the parser (a bare keyword spec, satisfying the
    coverage gate) but bound to nothing — `grep -rn "crewed_by"` in `game/`/
    `models/` found no state at all before MEC-29 — so no Vehicle ever
    actually became a creature through it.

    The cost (``ActivationCost.crew_power``) is resolved by `GameEngine.
    _resolve_crew_cost`/`_crew_pool`, a threshold "any number from a pool"
    choice distinct from `tap_others`' exact count; paying it also stamps
    the tapped creatures' ids onto ``obj.crewed_by_ids`` (RULE 702.122c),
    read by the `"crewed_by_self"` RULE 603.1 group-subject trigger
    condition (`_build_group_ok`) for "whenever a Vehicle crewed by ~ this
    turn attacks"-shaped abilities (Balthier and Fran).

    The effect reuses `GrantUntilEffect` exactly as an oracle-parsed "until
    end of turn" static grant would (``type_change``, ``add_types:
    ["creature"]``, ``target_kind=None`` — a self-targeted grant, per
    `GrantUntilEffect.apply`'s ``affects="self"`` default): RULE 702.122a's
    "becomes an artifact creature" is layer 4 (RULE 613.2d), so it goes
    through the same RULE 613 layer engine as any other type-change static
    rather than a bespoke flag, and correctly stacks with an existing
    printed artifact type instead of replacing it.
    """
    n = keyword.get("n")
    if not isinstance(n, int) or n <= 0:
        return None
    cost = ActivationCost(crew_power=n)
    # RULE 208.1: `Card.power`/`toughness` are refused on a noncreature
    # (`Card.__init__`'s own invariant), so a Vehicle's printed P/T lives in
    # `vehicle_power`/`vehicle_toughness` instead — without passing them
    # through here, ``type_change`` would leave the crewed permanent with no
    # power/toughness at all and RULE 613.3b's copiable-values default (0)
    # would apply, dying to RULE 704.5f the instant the next state-based
    # action check ran.
    type_change_params: dict[str, Any] = {"add_types": ["creature"]}
    vehicle_power = getattr(obj.card, "vehicle_power", None)
    vehicle_toughness = getattr(obj.card, "vehicle_toughness", None)
    if vehicle_power is not None:
        type_change_params["power"] = vehicle_power
    if vehicle_toughness is not None:
        type_change_params["toughness"] = vehicle_toughness
    effects: list[GameEffect] = [
        GrantUntilEffect(
            static={"type": "type_change", "params": type_change_params},
            duration="end_of_turn",
            target_kind=None,
            self_subject=True,
            source=obj,
        ),
        CrewedEventEffect(source=obj),  # RULE 702.122e: "becomes crewed" (Mobilizer Mech)
    ]
    return ActivatedAbility(
        effects=effects,
        cost=cost,
        source=obj,
        description=_ability_description(obj, spec) or f"Crew {n}",
        once_per_turn=bool(keyword.get("once_per_turn")),  # RULE 602.5b: "Activate only once each turn."
    )


def _saddle_activated_ability(
    obj: Any, spec: AbilitySpec, keyword: dict[str, Any]
) -> Optional[ActivatedAbility]:
    """RULE 702.171a: "Saddle N" — "Tap any number of other untapped
    creatures you control with total power N or greater: This permanent
    becomes saddled until end of turn." Same "recognized but inert"
    history as Crew before MEC-29/`_crew_activated_ability` — bare keyword
    recognition satisfied the coverage gate, but nothing bound it to any
    real behaviour (MEC-40).

    The cost (``ActivationCost.saddle_power``) reuses `GameEngine.
    _resolve_crew_cost`/`_crew_pool` unchanged (`activation_mixin.py`'s own
    dispatch checks ``crew_power`` and ``saddle_power`` as two independent
    fields, both routed through the same pool-selection helpers — RULE
    702.171a is worded identically to 702.122a's own "any number of other
    untapped creatures… total power N or greater"). RULE 702.171d:
    sorcery-speed only.
    """
    n = keyword.get("n")
    if not isinstance(n, int) or n <= 0:
        return None
    cost = ActivationCost(saddle_power=n, sorcery_speed_only=True)
    return ActivatedAbility(
        effects=[BecomeSaddledEffect(source=obj)],
        cost=cost,
        source=obj,
        description=_ability_description(obj, spec) or f"Saddle {n}",
    )


def _station_activated_ability(obj: Any, spec: AbilitySpec) -> Optional[ActivatedAbility]:
    """RULE 702.184a/722 Station: "Tap another untapped creature you
    control: Put a number of charge counters on this permanent equal to
    the tapped creature's power. Activate only as a sorcery." "Station" is
    a bare `FLAG` keyword (no ``n``/``cost`` parameter, unlike Crew/Saddle's
    own printed threshold) — the whole ability is fixed, so no keyword
    parameter is read here at all.

    The cost (``ActivationCost.station``) is resolved by `GameEngine.
    _resolve_station_cost`/`_crew_pool` — an exact-count-one choice from
    the same "other untapped creatures you control" pool Crew/Saddle
    already share, unlike their own "any subset meeting a power threshold"
    shape. RULE 722.4: no once-per-turn cap — repeatable regardless of how
    many charge counters are already on the permanent, so (unlike Class's
    own level-up ability) this needs no ``activation_condition`` gate at
    all beyond the cost itself always being payable again.

    The effect reuses the plain, already-registered ``"add_counters"``
    type (``kind="charge"``, RULE 702.184a's own counter kind — see
    `game/card_registry/black.py` for another card that already
    puts charge counters on itself the same way) with
    ``amount_from_count_selector="station_tapped_power"`` — the amount is
    read fresh off `GameObject.station_tapped_power`, stamped by the cost
    payment itself (`GameEngine._pay_activation_cost`'s own ``station``
    branch) rather than a fixed number, so no new `GameEffect` subclass is
    needed for this at all.

    RULE 702.184c's rare "as though its power were equal to a different
    value" static modifier (a hypothetical "Tapestry Warden"-shaped card in
    the rule text's own example) is a deliberate, documented simplification
    — no real printed card checked against the ~35k-card Oracle cache uses
    it; this reads the tapped creature's own printed/derived power only.
    """
    charge_effect = EffectRegistry.create("add_counters", {
        "kind": "charge", "amount_from_count_selector": "station_tapped_power",
    })
    charge_effect.source = obj  # untargeted `AddCountersEffect` defaults its recipient to `self.source`
    cost = ActivationCost(station=True, sorcery_speed_only=True)
    return ActivatedAbility(
        effects=[charge_effect],
        cost=cost,
        source=obj,
        description=_ability_description(obj, spec) or "Station",
    )


def _self_only_condition(instance_id: Optional[int]) -> Callable[[Any, Any], bool]:
    """A trigger condition matching only events about ``instance_id`` itself —
    the same "self" scoping `_subject_condition` gives an oracle-parsed
    trigger, for the hand-synthesized combat-math keyword abilities below
    (which carry no oracle-text ``condition`` dict to read one from)."""

    def _check(event: Any, context: Any, iid=instance_id) -> bool:
        return event.get("instance_id") == iid

    return _check


def _kw_soulbond(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    # RULE 702.95a: "You may pair this creature with another unpaired
    # creature when *either* enters." Two abilities, not one — the pair
    # can form when this creature arrives *or* when a later unpaired
    # creature joins it — but both do the same thing, so the second is
    # just the same effect with a group subject instead of a self one.
    def eligible(event, context, own, source_id=getattr(obj, "instance_id", None)):
        subject = context.state.find_object(source_id)
        entering = context.state.find_object(event.get("instance_id"))
        if (subject is None or subject not in context.state.battlefield or not subject.is_creature
                or subject.paired_with is not None or entering is None
                or entering not in context.state.battlefield or not entering.is_creature
                or entering.controller_id != subject.controller_id):
            return False
        if own:
            return entering is subject and any(other is not subject and other.is_creature and other.paired_with is None
                for other in context.state.permanents_controlled_by(subject.controller_id))
        return entering is not subject and entering.paired_with is None

    return [
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[SoulbondPairEffect(source=obj)],
            condition=lambda event, context: eligible(event, context, True),
            optional=False,  # SoulbondPairEffect offers the optional choice at resolution.
            controller_id=getattr(obj, "controller_id", None),
            source=obj,
            description=_ability_description(obj, spec) or "Soulbond",
        ),
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[SoulbondPairEffect(source=obj)],
            condition=lambda event, context: eligible(event, context, False),
            optional=False,  # SoulbondPairEffect offers the optional choice at resolution.
            controller_id=getattr(obj, "controller_id", None),
            source=obj,
            description=_ability_description(obj, spec) or "Soulbond",
        ),
    ]


def _kw_living_weapon(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    return [
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[LivingWeaponEffect(source=obj)],
            condition=_self_only_condition(getattr(obj, "instance_id", None)),
            source=obj,
            description=_ability_description(obj, spec) or "Living weapon",
        )
    ]


def _kw_job_select(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    # RULE 702.182a: "When this Equipment enters, create a 1/1 colorless Hero creature token, then attach this
    # Equipment to it." — Living Weapon's atomic create-then-attach over a different token.
    return [
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[LivingWeaponEffect(source=obj, token_name="Hero", power=1, toughness=1, colors=[],
                                        subtypes=["Hero"])],
            condition=_self_only_condition(getattr(obj, "instance_id", None)),
            source=obj,
            description=_ability_description(obj, spec) or "Job select",
        )
    ]


def _kw_fading(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    if n is None:
        return []
    # RULE 702.32b: "At the beginning of your upkeep, remove a fade
    # counter from this permanent. If you can't, sacrifice it." The
    # entry counters themselves (RULE 702.32a) are placed by
    # `RulesEngine._apply_entry_counters`, alongside every other
    # enters-with-counters clause.
    controller_id = getattr(obj, "controller_id", None)

    def _your_upkeep(event: Any, context: Any, cid=controller_id) -> bool:
        if event.get("step") != "upkeep":
            return False
        state = getattr(context, "state", None)
        active = getattr(state, "active_player", None) if state is not None else None
        return active is not None and active.id == cid

    return [
        TriggeredAbility(
            trigger_event=EventType.STEP_BEGIN,
            effects=[RemoveCounterOrSacrificeEffect(kind="fade", source=obj)],
            condition=_your_upkeep,
            controller_id=controller_id,
            source=obj,
            description=_ability_description(obj, spec) or f"Fading {n}",
        )
    ]


def _kw_vanishing(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    from ..effects.core import RemoveCountersEffect, SacrificeSelfEffect

    # RULE 702.63: the entry counters, when numbered, are handled separately.
    # Removal of the last counter by any cause triggers the sacrifice.
    def upkeep(event: Any, context: Any) -> bool:
        return (event.get("step") == "upkeep" and context.state.active_player.id == obj.controller_id
                and obj.counters.get("time", 0) > 0)

    def last_counter(event: Any, context: Any) -> bool:
        return event.get("instance_id") == obj.instance_id and event.get("zone") == Zone.BATTLEFIELD.value

    description = _ability_description(obj, spec) or "Vanishing"
    return [
        TriggeredAbility(
            trigger_event=EventType.STEP_BEGIN,
            effects=[RemoveCountersEffect(kind="time", count=1, source=obj, self_only=True)],
            condition=upkeep, source=obj, description=description,
        ),
        TriggeredAbility(
            trigger_event=EventType.LAST_TIME_COUNTER_REMOVED,
            effects=[SacrificeSelfEffect(source=obj, require_source_incarnation=True)],
            condition=last_counter, source=obj, description=description,
        ),
    ]

def _kw_cumulative_upkeep(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    # RULE 702.24b: "At the beginning of your upkeep, put an age counter on
    # this permanent, then sacrifice it unless you pay its upkeep cost for
    # each age counter on it." Cumulative Upkeep is `KeywordShape.COST`, not
    # `NUMBER` — its parsed param lives under `spec.keyword["cost"]`, not the
    # ``n`` this dispatch table's callers all otherwise pass (see
    # `_keyword_triggered_abilities`, which always forwards `keyword.get("n")`
    # regardless of shape); ``n`` is simply unused here.
    cost = (spec.keyword or {}).get("cost")
    if not cost:
        return []
    controller_id = getattr(obj, "controller_id", None)

    def _your_upkeep(event: Any, context: Any, cid=controller_id) -> bool:
        if event.get("step") != "upkeep":
            return False
        state = getattr(context, "state", None)
        active = getattr(state, "active_player", None) if state is not None else None
        return active is not None and active.id == cid

    return [
        TriggeredAbility(
            trigger_event=EventType.STEP_BEGIN,
            effects=[CumulativeUpkeepEffect(cost=cost, source=obj)],
            condition=_your_upkeep,
            controller_id=controller_id,
            source=obj,
            description=_ability_description(obj, spec) or f"Cumulative upkeep {cost}",
        )
    ]


def _kw_echo(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.30a Echo [cost] — "At the beginning of your upkeep, if this permanent came under your control since the
    beginning of your last upkeep, sacrifice it unless you pay [cost]." The intervening "if" reads the control history
    stamped on the object (`keyword_mechanics.echo_due`); the payment is the shared sacrifice-unless-pay choice."""
    from ..effects.keyword_mechanics import EchoEffect, echo_due

    cost = (spec.keyword or {}).get("cost")
    if not cost:
        return []

    def _your_upkeep_and_due(event: Any, context: Any, src=obj) -> bool:
        state = getattr(context, "state", None)
        active = getattr(state, "active_player", None) if state is not None else None
        return (event.get("step") == "upkeep" and active is not None and active.id == src.controller_id
                and echo_due(src, state))

    return [
        TriggeredAbility(
            trigger_event=EventType.STEP_BEGIN,
            effects=[EchoEffect(cost=cost, source=obj)],
            condition=_your_upkeep_and_due,
            source=obj,
            description=_ability_description(obj, spec) or f"Echo {cost}",
        )
    ]


def _bound_keyword_triggers(obj: Any, label: str, effects: list[EffectSpec], trigger: dict[str, Any], *,
                            optional: bool = False) -> list[TriggeredAbility]:
    """Bind one fixed, rules-text-shaped triggered ability for a keyword through the ordinary triggered-ability path
    (targets, optional "you may", stack), so the keyword needs no bespoke engine code. The effect structure is the
    keyword's RULE 702 text, never card text."""
    bound = bind_ability(AbilitySpec("triggered", effects, trigger=trigger, optional=optional,
                                     raw_text=label), source=obj)
    return list(bound) if isinstance(bound, list) else [bound]


_IMPENDING_ACTIVE = {"kind": "all", "conditions": [
    {"kind": "flag", "flag": "impending_cost_paid"},
    {"kind": "source_counters", "counter": "time", "min": 1},
]}


def _kw_impending(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    from ..effects.core import RemoveCountersEffect

    def end_step(event, context):
        source = context.state.find_object(obj.instance_id)
        return bool(source is not None and event.get("step") == "end"
                    and context.state.active_player.id == source.controller_id
                    and source.impending_cost_paid and source.counters.get("time", 0))

    return [TriggeredAbility(
        trigger_event=EventType.STEP_BEGIN,
        effects=[RemoveCountersEffect(kind="time", count=1, source=obj, self_only=True)],
        condition=end_step, source=obj, description="Impending",
    )]


def _kw_copy_for_paid_cost(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    from ..effects.stack import CopySpellEffect

    def paid(event, context):
        source = context.state.find_object(event.get("instance_id"))
        return source is not None and source.instance_id == obj.instance_id and source.additional_cost_paid

    ability = TriggeredAbility(
        trigger_event=EventType.SPELL_CAST,
        effects=[CopySpellEffect(source=obj, spell_from_trigger_event="instance_id", choose_new_targets=True)],
        condition=paid, source=obj, description=str(spec.keyword["name"]).capitalize(),
    )
    ability.functions_from_stack = True
    return [ability]


def _kw_ripple(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    from ..effects.keyword_mechanics import RippleEffect

    if not isinstance(n, int) or n <= 0:
        return []

    def cast_self(event, context):
        return event.get("instance_id") == obj.instance_id

    ability = TriggeredAbility(
        trigger_event=EventType.SPELL_CAST, effects=[RippleEffect(obj, n)],
        condition=cast_self, source=obj, description=f"Ripple {n}",
    )
    ability.functions_from_stack = True
    return [ability]


def _kw_recover(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    from ..effects.keyword_mechanics import RecoverEffect

    cost_text = (spec.keyword or {}).get("cost")
    if not cost_text:
        return []
    cost = parse_activation_cost(cost_text)
    if cost.unrecognized:
        return []

    def creature_died(event, context):
        return event.get("owner_id") == obj.owner_id and "creature" in event.get("object_types", ())

    ability = TriggeredAbility(
        trigger_event=EventType.DIES, effects=[RecoverEffect(obj, cost)],
        condition=creature_died, source=obj, description=f"Recover {cost_text}",
    )
    ability.functions_from_graveyard = True
    return [ability]


def _kw_soulshift(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.46a Soulshift N — "When this permanent is put into a graveyard from the battlefield, you may return
    target Spirit card with mana value N or less from your graveyard to your hand." RULE 702.46b-style: each instance
    triggers separately (`_keyword_triggered_abilities` binds one per instance)."""
    if n is None:
        return []
    return _bound_keyword_triggers(obj, f"Soulshift {int(n)}", [EffectSpec("return_from_graveyard", {
        "target_kind": "graveyard_card", "destination": "hand", "subtype": "Spirit", "max_mana_value": int(n),
    })], {"event": "DIES", "condition": {"subject": "self"}}, optional=True)


def _kw_extort(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.101a Extort — "Whenever you cast a spell, you may pay {W/B}. If you do, each opponent loses 1 life and
    you gain life equal to the total life lost this way." RULE 702.101b: each instance triggers separately. A
    composition of `PayCostThenEffect` and the drain accumulator, as Crypt Ghast's own hand-authored entry was."""
    return _bound_keyword_triggers(obj, "Extort", [EffectSpec("pay_cost_then", {
        "cost": EXTORT_COST,
        "effects": [
            {"type": "lose_life", "params": {"amount": 1, "selector": "each_opponent"}},
            {"type": "gain_life", "params": {"count_selector": "life_lost_this_way"}},
        ],
    })], {"event": EventType.SPELL_CAST, "condition": {"subject": "you"}})


#: RULE 702.101a: the hybrid payment printed in Extort's rules text.
EXTORT_COST = "{W/B}"


#: RULE 603.4: Graft's intervening "if this permanent has a +1/+1 counter on it", asked again as the ability resolves.
GRAFT_RESOLUTION_CONDITION = {"kind": "source_counters", "counter": "+1/+1", "min": 1}


def _kw_graft(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.58a Graft N — "Whenever another creature enters, if this permanent has a +1/+1 counter on it, you may move
    a +1/+1 counter from this permanent onto that creature." The N entry counters are placed by
    `RulesEngine._collect_entry_counters`. The intervening "if" (RULE 603.4) is checked when the trigger would fire and again as it resolves; the
    entering creature may be any player's, as printed."""
    if n is None:
        return []
    abilities = _bound_keyword_triggers(obj, f"Graft {int(n)}", [EffectSpec("trigger_subject_referent", {
        "event_key": GROUP_SUBJECT_KEY_SENTINEL,
        "effects": [{"type": "move_counters", "params": {
            "kind": "+1/+1", "count": 1, "dest_target_kind": "creature", "source_is_self": True}}],
    }, condition=GRAFT_RESOLUTION_CONDITION)], {"event": "ENTERS_BATTLEFIELD",
          "condition": {"subject": "group", "controller": "any", "other": True, "type": "creature"}}, optional=True)
    for ability in abilities:
        group_condition = ability.condition

        def _has_counter(event: Any, context: Any, src=obj, inner=group_condition) -> bool:
            return src.counters.get("+1/+1", 0) > 0 and (inner is None or inner(event, context))

        ability.condition = _has_counter
    return abilities


def _kw_ingest(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.115a Ingest — "Whenever this creature deals combat damage to a player, that player exiles the top card of
    their library." RULE 702.115b-style: each instance triggers separately."""
    return _bound_keyword_triggers(obj, "Ingest", [EffectSpec("exile_top_of_library", {
        "face_down": False, "player": {"of": "trigger_player", "as": "self"}, "count": 1, "position": "top",
    })], {"event": "DAMAGE", "condition": {"subject": "self"}, "filter": {"combat": True, "is_player": True}})


def _kw_provoke(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.39a Provoke — "Whenever this creature attacks, you may have target creature defending player controls
    untap and block this creature this combat if able." RULE 702.39b: each instance triggers separately."""
    return _bound_keyword_triggers(obj, "Provoke", [
        EffectSpec("tap", {"target_kind": "creature_defending_player_controls", "untap": True}),
        EffectSpec("trigger_subject_referent", {"referent": "previous_subject", "effects": [{
            "type": "combat_restriction_this_turn",
            "params": {"target_kind": "creature", "restriction": {"kind": "must_block_target"}, "restrict_to_source": True},
        }]}),
    ], {"event": "ATTACKS", "condition": {"subject": "self"}}, optional=True)


def _kw_increment(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.191a Increment — "Whenever you cast a spell, if this permanent is a creature and the amount of mana spent
    to cast that spell is greater than this creature's power or this creature's toughness, put a +1/+1 counter on this
    creature." The intervening "if" (RULE 603.4) reads the cast event's ``mana_spent`` and the creature's derived power
    and toughness; it is asked again on resolution (RULE 603.4, `ConditionalEffect`). RULE 702.191b: each instance
    triggers separately."""
    from ..effects.core import AddCountersEffect
    from ..effects.game_status import ConditionalEffect

    def _spent_more_than_a_stat(event: Any, context: Any, src=obj) -> bool:
        if event.get("player_id") != src.controller_id or not src.is_creature:
            return False
        spent = int(event.get("mana_spent") or 0)
        return spent > int(src.power or 0) or spent > int(src.toughness or 0)

    return [TriggeredAbility(
        trigger_event=EventType.SPELL_CAST,
        # RULE 603.4: the same "if" is asked again as the ability resolves (`ConditionalEffect`).
        effects=[ConditionalEffect({"kind": "cast_mana_exceeds_source_stat"},
                                   AddCountersEffect(kind="+1/+1", count=1, target_kind=None, source=obj), source=obj)],
        condition=_spent_more_than_a_stat, source=obj, description=_ability_description(obj, spec) or "Increment",
    )]


def _kw_champion(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.72a Champion an [object] — "When this permanent enters, sacrifice it unless you exile another [object] you
    control. When this permanent leaves the battlefield, return the exiled card to the battlefield under its owner's
    control." The first half is `ChampionEffect` (the exile is remembered on the champion), the second the existing
    linked-exile return. RULE 702.72b-style: each instance works separately."""
    from ..effects.keyword_mechanics import ChampionEffect

    quality = (spec.keyword or {}).get("quality")
    if not quality:
        return []
    enters = TriggeredAbility(
        trigger_event=EventType.ENTERS_BATTLEFIELD, effects=[ChampionEffect(quality=quality, source=obj)],
        condition=_self_only_condition(getattr(obj, "instance_id", None)), source=obj, description=f"Champion {quality}",
    )
    leaves = _bound_keyword_triggers(obj, f"Champion {quality}", [EffectSpec("return_linked_exile", {})],
                                     {"event": "LEAVES_BATTLEFIELD", "condition": {"subject": "self"}})
    return [enters, *leaves]


def _kw_decayed(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.147a Decayed — "This creature can't block. When it attacks, sacrifice it at end of combat." The
    can't-block half is read by `GameEngine.can_block` (`combat.keyword_bars_blocking`); this is the attack trigger,
    which arms a delayed sacrifice of that very creature (RULE 603.7: the referent is fixed when it attacks)."""
    return _bound_keyword_triggers(obj, "Decayed", [EffectSpec("create_delayed_trigger", {
        "step": END_COMBAT_STEP, "scope": "any", "capture": "self",
        "effects": [{"type": "sacrifice_specific", "params": {"controlled_only": True}}],
    })], {"event": EventType.ATTACKS, "condition": {"subject": "self"}})


#: The `create_delayed_trigger` step name of the end of combat step (`game/phases.py`).
END_COMBAT_STEP = "end_combat"


def _kw_renown(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    if n is None:
        return []
    instance_id = getattr(obj, "instance_id", None)

    def _renown_ok(event: Any, context: Any, obj=obj, iid=instance_id) -> bool:
        if event.get("source_id") != iid:
            return False
        if not event.get("combat") or not event.get("is_player"):
            return False
        return not getattr(obj, "renowned", False)

    return [
        TriggeredAbility(
            trigger_event=EventType.DAMAGE,
            effects=[RenownEffect(amount=int(n), source=obj)],
            condition=_renown_ok,
            source=obj,
            description=_ability_description(obj, spec) or f"Renown {n}",
        )
    ]


def _kw_annihilator(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    if n is None:
        return []
    n = int(n)
    condition = _self_only_condition(getattr(obj, "instance_id", None))
    return [
        TriggeredAbility(
            trigger_event=EventType.ATTACKS,
            effects=[SacrificeEffect(count=n, selector="defending_player")],
            condition=condition,
            source=obj,
            description=_ability_description(obj, spec) or f"Annihilator {n}",
        )
    ]


def _kw_haunt(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.55a's inherent dies trigger; the card-specific payoff when
    the haunted creature dies is represented separately by PAR-59."""
    return [
        TriggeredAbility(
            trigger_event=EventType.DIES,
            effects=[HauntEffect(source=obj)],
            condition=_self_only_condition(getattr(obj, "instance_id", None)),
            source=obj,
            description=_ability_description(obj, spec) or "Haunt",
        )
    ]


def _kw_afflict(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    if n is None:
        return []
    n = int(n)
    condition = _self_only_condition(getattr(obj, "instance_id", None))
    return [
        TriggeredAbility(
            trigger_event=EventType.BECOMES_BLOCKED,
            effects=[LoseLifeEffect(amount=n, selector="defending_player")],
            condition=condition,
            source=obj,
            description=_ability_description(obj, spec) or f"Afflict {n}",
        )
    ]


def _kw_bushido(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    if n is None:
        return []
    n = int(n)
    condition = _self_only_condition(getattr(obj, "instance_id", None))
    # RULE 702.45a: bushido triggers both when this creature blocks
    # (BLOCKS, this object as the blocker) and when it becomes blocked
    # (BECOMES_BLOCKED, this object as the attacker) — two abilities,
    # each pumping only in the combat where its own event fired.
    abilities = [
        TriggeredAbility(
            trigger_event=EventType.BLOCKS,
            effects=[PumpEffect(power=n, toughness=n)],
            condition=condition,
            source=obj,
            description=_ability_description(obj, spec) or f"Bushido {n}",
        ),
        TriggeredAbility(
            trigger_event=EventType.BECOMES_BLOCKED,
            effects=[PumpEffect(power=n, toughness=n)],
            condition=condition,
            source=obj,
            description=_ability_description(obj, spec) or f"Bushido {n}",
        ),
    ]

    for ability in abilities:
        ability.bushido_amount = n
    return abilities


def _kw_gift(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.174b Gift on a *permanent* — "When this permanent enters, if its gift cost was
    paid, `<gift>`" (MEC-106). An instant/sorcery has no trigger: `RulesEngine.give_gift` runs
    as it begins to resolve (RULE 702.174j), so this builds nothing for one.

    The intervening "if" (RULE 603.4) reads `GameObject.gift_promised`, stamped when the spell
    was cast; the recipient and the gift itself are read off the source when the trigger resolves.
    """
    card = getattr(obj, "card", None)
    if card is None or getattr(card, "is_instant", False) or getattr(card, "is_sorcery", False):
        return []
    return [
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[GiftGiveEffect(source=obj)],
            condition=lambda event, context, src=obj: (
                event.get("instance_id") == src.instance_id and bool(src.gift_promised)
            ),
            source=obj,
            description=_ability_description(obj, spec) or "Gift",
        )
    ]


def _kw_squad(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    from ..effects.keyword_mechanics import SquadCopyEffect

    def eligible(event, context):
        source = context.state.find_object(obj.instance_id)
        return event.get("instance_id") == obj.instance_id and source is not None and source.squad_count > 0

    def capture(event, context):
        return event.copy_with(squad_count=context.state.find_object(obj.instance_id).squad_count)

    return [TriggeredAbility(
        trigger_event=EventType.ENTERS_BATTLEFIELD, effects=[SquadCopyEffect(source=obj)],
        source=obj, condition=eligible, capture_event=capture, description="Squad",
    )]


def _kw_offspring(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.175 Offspring — "When this creature enters, if its offspring cost was paid, create a 1/1
    token that's a copy of it." The optional additional cost rides the Kicker announcement path
    (`GameEngine._kicker_cost` falls back to the offspring cost, `GameObject.kicker_count` records that
    it was paid); the intervening "if" (RULE 603.4) reads that record. The token was never cast, so its
    own `kicker_count` is 0 and it does not make a token of its own.
    """
    from ..effects.core import CopyPermanentEffect

    return [
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[CopyPermanentEffect(
                target_kind=None, referent="source", set_power=1, set_toughness=1, source=obj,
            )],
            condition=lambda event, context, src=obj: (
                event.get("instance_id") == src.instance_id and (src.kicker_count or 0) > 0
            ),
            source=obj,
            description=_ability_description(obj, spec) or "Offspring",
        )
    ]


def _kw_ravenous(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.156 Ravenous — "This permanent enters with X +1/+1 counters on it. If X is 5 or more, draw a card when
    it enters." The counters are put on at entry (`RulesEngine._apply_entry_counters`, off the announced X); this is the
    draw. The intervening "if" (RULE 603.4) reads the paid X stamped on the object at cast time."""
    from ..effects.core import DrawCardEffect

    return [
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[DrawCardEffect(count=1, source=obj)],
            condition=lambda event, context, src=obj: (
                event.get("instance_id") == src.instance_id and (src.x_paid or 0) >= RAVENOUS_DRAW_THRESHOLD
            ),
            source=obj,
            description=_ability_description(obj, spec) or "Ravenous",
        )
    ]


#: RULE 702.156a: Ravenous draws a card when it enters with X of at least this.
RAVENOUS_DRAW_THRESHOLD = 5


def _kw_evolve(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.100 Evolve — "Whenever a creature you control enters, if that creature has greater power or toughness
    than this creature, put a +1/+1 counter on this creature." The intervening "if" (RULE 603.4) compares the entering
    creature's derived power/toughness against this one's, at trigger time (`_collect_triggers` already recomputed the
    entrant). **Documented simplification:** it is not re-checked on resolution."""
    from ..effects.core import AddCountersEffect

    def _greater(event: Any, context: Any, src=obj) -> bool:
        entrant = context.state.find_object(event.get("instance_id")) if getattr(context, "state", None) else None
        if entrant is None or entrant is src or not entrant.is_creature or entrant.controller_id != src.controller_id:
            return False
        return (entrant.power or 0) > (src.power or 0) or (entrant.toughness or 0) > (src.toughness or 0)

    return [
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[AddCountersEffect(kind="+1/+1", count=1, target_kind=None, source=obj),
                     EvolvedEventEffect(source=obj)],  # RULE 702.100b: the creature "evolves" (Renegade Krasis)
            condition=_greater,
            source=obj,
            description=_ability_description(obj, spec) or "Evolve",
        )
    ]


def _kw_prowess(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.108a Prowess — "Whenever you cast a noncreature spell, this
    creature gets +1/+1 until end of turn." Parser-recognized as a flag
    keyword but bound to nothing before PAR-24, so the ~50 UNMODELED and
    ~58 MODELED cache cards carrying it were all inert.

    "You" is read live off ``obj.controller_id`` in the condition (not baked
    at bind time) so a control-change hands the trigger to the new
    controller, RULE 702.108b. "Noncreature" reads the `SPELL_CAST` event's
    own ``object_types`` payload (`RulesEngine._cast_spell`).
    """

    def _cast_noncreature_you(event: Any, context: Any, src=obj) -> bool:
        if event.get("player_id") != getattr(src, "controller_id", None):
            return False
        return "creature" not in (event.get("object_types") or [])

    return [
        TriggeredAbility(
            trigger_event=EventType.SPELL_CAST,
            effects=[PumpEffect(power=1, toughness=1)],
            condition=_cast_noncreature_you,
            source=obj,
            description=_ability_description(obj, spec) or "Prowess",
        )
    ]


def _kw_exalted(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.83a Exalted — "Whenever a creature you control attacks
    alone, that creature gets +1/+1 until end of turn." The lone-attacker
    aggregate `EventType.ATTACKS_ALONE` (`GameEngine._fire_attacks_alone_
    event`) already carries the attacker's ``player_id`` (its controller)
    and ``instance_id``; ``PumpEffect.trigger_subject`` pumps that object,
    "that creature", rather than the source (which may not even be the one
    attacking). RULE 113.2c: each instance triggers separately, which the
    Sublime-Archangel-style "other creatures you control have exalted"
    layer-6 grant already produces as a second keyword instance.
    """

    def _ally_attacks_alone(event: Any, context: Any, src=obj) -> bool:
        return event.get("player_id") == getattr(src, "controller_id", None)

    return [
        TriggeredAbility(
            trigger_event=EventType.ATTACKS_ALONE,
            effects=[PumpEffect(power=1, toughness=1, trigger_subject=True)],
            condition=_ally_attacks_alone,
            source=obj,
            description=_ability_description(obj, spec) or "Exalted",
        )
    ]


def _kw_battle_cry(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.92a Battle Cry — "Whenever this creature attacks, each
    other attacking creature gets +1/+0 until end of turn." A self-only
    `ATTACKS` trigger whose effect is an untargeted group pump over the
    ``other_attacking_creatures`` selector (`continuous.group_selector_
    objects`, PAR-24) — every attacker except this one, regardless of
    controller (multiplayer edge, matching the literal text).
    """
    condition = _self_only_condition(getattr(obj, "instance_id", None))
    return [
        TriggeredAbility(
            trigger_event=EventType.ATTACKS,
            effects=[PumpEffect(power=1, toughness=0, selector={"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "attacking": True, "not_reference": True}})],
            condition=condition,
            source=obj,
            description=_ability_description(obj, spec) or "Battle cry",
        )
    ]


def _kw_flanking(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.25a Flanking — "Whenever a creature without flanking blocks this creature, the blocking creature gets
    -1/-1 until end of turn." Fires off the per-blocker `BLOCKS` event (its ``related_ids`` name the blocked attacker),
    so each blocker is judged on its own and the pump lands on that blocker (``trigger_subject``). RULE 702.25b: each
    flanking instance triggers separately, which one ability per instance (printed bind, layer-6 grant) provides."""
    from ..combat import has as _has_keyword

    def _flanked_by_blocker_without_flanking(event: Any, context: Any, src=obj) -> bool:
        if src.instance_id not in (event.get("related_ids") or []):
            return False
        blocker = context.state.find_object(event.get("instance_id")) if getattr(context, "state", None) else None
        return blocker is not None and not _has_keyword(blocker, "flanking")

    return [
        TriggeredAbility(
            trigger_event=EventType.BLOCKS,
            effects=[PumpEffect(power=-1, toughness=-1, trigger_subject=True)],
            condition=_flanked_by_blocker_without_flanking,
            source=obj,
            description=_ability_description(obj, spec) or "Flanking",
        )
    ]


def _kw_mentor(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.134a Mentor — "Whenever this creature attacks, put a +1/+1
    counter on target attacking creature with lesser power." A self-only
    `ATTACKS` trigger with a *targeted* `AddCountersEffect`: the target is
    an attacking creature whose power is strictly less than this creature's
    own, expressed as a `matches_object_filter` ``creature_filter``
    (``power_vs_reference: "less"`` anchored on the ability's source —
    PAR-24's `targeting._creature_matches_filter` reference pass-through).
    RULE 702.134b: multiple instances trigger separately.
    """
    condition = _self_only_condition(getattr(obj, "instance_id", None))
    return [
        TriggeredAbility(
            trigger_event=EventType.ATTACKS,
            effects=[
                AddCountersEffect(
                    amount=1,
                    kind="+1/+1",
                    target_kind="creature",
                    creature_filter={"attacking": True, "power_vs_reference": "less"},
                )
            ],
            condition=condition,
            source=obj,
            description=_ability_description(obj, spec) or "Mentor",
        )
    ]


def _kw_training(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.149a Training -- "Whenever this creature and at least one other creature with greater power attack,
    put a +1/+1 counter on this creature." A self-only `ATTACKS` trigger whose intervening "if" (RULE 603.4) asks for
    another attacking creature with strictly greater power; the counter is followed by the creature "training"
    (`TrainedEventEffect`), the event "Whenever ~ trains" abilities read. **Documented simplification:** the
    condition is not re-checked on resolution."""
    from ..effects.core import AddCountersEffect

    def _attacks_with_greater_power(event: Any, context: Any, src=obj) -> bool:
        if event.get("instance_id") != src.instance_id:
            return False
        return any(o is not src and o.attacking and o.is_creature and (o.power or 0) > (src.power or 0)
                   for o in context.state.permanents())

    return [
        TriggeredAbility(
            trigger_event=EventType.ATTACKS,
            effects=[AddCountersEffect(kind="+1/+1", count=1, target_kind=None, source=obj), TrainedEventEffect(source=obj)],
            condition=_attacks_with_greater_power,
            source=obj,
            description=_ability_description(obj, spec) or "Training",
        )
    ]


def _kw_backup(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.165a Backup N — "When this creature enters, put N +1/+1
    counters on target creature." (PAR-26 — the keyword was parser-
    recognised but placed no counters at all, `parser_probe.py card "Bola
    Slinger"`.)

    The counter-placement half only. RULE 702.165a's "If it's another
    creature, it gains the following abilities until end of turn." is a
    documented simplification — the "copy this creature's other abilities
    to the target" grant is a separate, un-built primitive (a resolve-time
    ability snapshot, MEC-23-shaped) — so a Backup creature's *own* other
    abilities still work, they just aren't lent out.

    ``target_kind="creature"`` because RULE 702.165a
    explicitly allows targeting the source itself (the common line: it
    entered alone).
    """
    if n is None:
        return []
    n = int(n)
    return [
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[AddCountersEffect(
                amount=n, kind="+1/+1", target_kind="creature",
            )],
            condition=_self_only_condition(getattr(obj, "instance_id", None)),
            source=obj,
            description=_ability_description(obj, spec) or f"Backup {n}",
        )
    ]


def _kw_hideaway(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.75a: a normal ETB trigger with a mandatory hidden pick."""
    if n is None or int(n) <= 0:
        return []
    from ..effects.returns_graveyards import InspectTopChooseEffect

    return [TriggeredAbility(
        trigger_event=EventType.ENTERS_BATTLEFIELD,
        effects=[InspectTopChooseEffect(
            count=int(n), action="exile_face_down_linked", optional=False,
            rest_destination="library_bottom_random", source=obj,
        )],
        condition=_self_only_condition(getattr(obj, "instance_id", None)),
        source=obj, description=_ability_description(obj, spec) or f"Hideaway {n}",
        capture_event=lambda event, context: event.copy_with(hideaway_incarnation=obj.hideaway_incarnation),
    )]


def _kw_exploit(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.110a Exploit — "When this creature enters, you may sacrifice a creature." A flag keyword, so
    ``n`` is unused. The sacrifice (the exploiter itself included) is what fires `EventType.EXPLOITS`, which
    "when ~ exploits a creature" abilities read."""
    return [
        TriggeredAbility(
            trigger_event=EventType.ENTERS_BATTLEFIELD,
            effects=[ExploitEffect(source=obj)],
            condition=_self_only_condition(getattr(obj, "instance_id", None)),
            source=obj,
            description=_ability_description(obj, spec) or "Exploit",
        )
    ]


def _kw_firebending(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.189 (approx) Firebending N (Doctor Who / Avatar: The Last
    Airbender) — "Whenever this creature attacks, add {R}×N. This mana lasts
    until end of combat."

    A self-only `ATTACKS` triggered **mana** ability (RULE 605.4 —
    resolves off-stack, so the {R} is spendable in the same combat). The
    "lasts until end of combat" note is a **documented simplification**:
    the mana is added to the pool now and empties at the ordinary step
    boundary rather than being tagged with a combat-scoped lifetime.

    A second, ordinary (stack-using) self-only `ATTACKS` trigger carries a
    `RecordBendEffect` — attacking with a Firebending creature is how a
    player "firebends" in the Avatar set (RULE 701.6x), and Avatar Aang's
    "whenever you … firebend" trigger reads `EventType.BENT`. Kept separate
    from the mana ability so the latter stays a pure mana effect (RULE
    605.4) and the marker still fires when N is 0 (Firebending X, X=0).

    Only reached from a *printed* Firebending keyword line. A *granted*
    "gains firebending N" (Sozin's Comet, Fire Nation Palace) needs
    parametric keyword grants — ENG-46 — so those cards stay UNMODELED
    (PAR-30).
    """
    if n is None:
        return []
    n = int(n)
    self_only = _self_only_condition(getattr(obj, "instance_id", None))
    return [
        TriggeredAbility(
            trigger_event=EventType.ATTACKS,
            effects=[AddManaEffect(colors=["R"] * n)],
            condition=self_only,
            source=obj,
            mana_ability=True,
            description=_ability_description(obj, spec) or f"Firebending {n}",
        ),
        TriggeredAbility(
            trigger_event=EventType.ATTACKS,
            effects=[RecordBendEffect(kind="firebend", source=obj)],
            condition=_self_only_condition(getattr(obj, "instance_id", None)),
            source=obj,
            description="Firebending — du feuerbändigst",
        ),
    ]


#: `keyword["name"]` → builder, mirroring `EffectRegistry`'s dict-over-
#: if/elif pattern. Each builder takes ``(obj, spec, n)`` and returns the
#: real triggered abilities to synthesize for that keyword (or ``[]`` if
#: its own ``n`` requirement isn't met) — see `_keyword_triggered_abilities`.
def _kw_mobilize(obj: Any, spec: AbilitySpec, n: Any) -> list[TriggeredAbility]:
    """RULE 702.181: attacking Warriors, then sacrifice exactly those tokens."""
    if n is None:
        return []
    return [TriggeredAbility(
        trigger_event=EventType.ATTACKS, source=obj,
        condition=_self_only_condition(obj.instance_id),
        description=_ability_description(obj, spec) or f"Mobilize {n}",
        effects=build_effects([
            EffectSpec("create_token", {
                "count": int(n), "power": 1, "toughness": 1, "colors": ["R"],
                "subtypes": ["Warrior"], "token_name": "Warrior", "tapped": True, "attacking": True,
            }),
            EffectSpec("create_delayed_trigger", {
                "step": "end", "scope": "any", "capture": "created_objects",
                "effects": [{"type": "sacrifice_specific", "params": {}}],
            }),
        ], obj),
    )]


_KEYWORD_TRIGGERED_BUILDERS: dict[str, Callable[[Any, AbilitySpec, Any], list[TriggeredAbility]]] = {
    "mobilize": _kw_mobilize,
    "recover": _kw_recover,
    "ripple": _kw_ripple,
    "conspire": _kw_copy_for_paid_cost,
    "casualty": _kw_copy_for_paid_cost,
    "impending": _kw_impending,
    "hideaway": _kw_hideaway,
    "soulbond": _kw_soulbond,
    "living_weapon": _kw_living_weapon,
    "job_select": _kw_job_select,
    "fading": _kw_fading,
    "vanishing": _kw_vanishing,
    "cumulative_upkeep": _kw_cumulative_upkeep,
    "echo": _kw_echo,
    "soulshift": _kw_soulshift,
    "extort": _kw_extort,
    "graft": _kw_graft,
    "champion": _kw_champion,
    "increment": _kw_increment,
    "ingest": _kw_ingest,
    "provoke": _kw_provoke,
    "renown": _kw_renown,
    "annihilator": _kw_annihilator,
    "haunt": _kw_haunt,
    "afflict": _kw_afflict,
    "bushido": _kw_bushido,
    "prowess": _kw_prowess,
    "gift": _kw_gift,
    "ravenous": _kw_ravenous,
    "evolve": _kw_evolve,
    "offspring": _kw_offspring,
    "squad": _kw_squad,
    "exalted": _kw_exalted,
    "decayed": _kw_decayed,
    "battle_cry": _kw_battle_cry,
    "mentor": _kw_mentor,
    "training": _kw_training,
    "flanking": _kw_flanking,
    "backup": _kw_backup,
    "exploit": _kw_exploit,
    "firebending": _kw_firebending,
}


def _keyword_triggered_abilities(obj: Any, spec: AbilitySpec) -> list[TriggeredAbility]:
    """Synthesize real triggered abilities for combat-math keywords whose
    RULE 702 text *is* a triggered ability — annihilator (702.86), afflict
    (702.130), bushido (702.45) — mirroring `_keyword_activated_ability`'s
    Equip/Fortify/Reconfigure treatment: these route through the ordinary
    stack/priority/response pipeline like any parsed "when ~ attacks..."
    trigger, rather than being special-cased procedurally in `game/combat.py`
    alongside the purely-static evasion keywords (flying, trample, ...),
    since a player can actually respond to any of the three.

    Rampage (702.23) is deliberately *not* built here: its pump amount
    scales with the *specific* block's final blocker count, which a
    bind-on-load `TriggeredAbility` (one fixed `effects` list, reused for
    every firing) can't carry. It's built directly instead — the identical
    "per-firing dynamic amount" problem Ward solves the same way — by
    `RulesEngine.check_rampage`, called from `GameEngine.declare_blockers`
    right where `BECOMES_BLOCKED` fires (which already carries a
    `blocker_count` payload for exactly this).

    Living Weapon (702.92, a flag keyword — no ``n``) and Renown (702.112,
    parametric) are also synthesized here rather than left to the oracle-text
    front-end: both need real behaviour beyond what a plain `AbilitySpec`
    trigger can express (Living Weapon's "attach to the token *this same
    ability* just created"; Renown's "if it isn't renowned" one-time guard),
    the same category of "needs an actual Python condition/atomic effect"
    case docs/11 §8 calls out.
    """
    keyword = spec.keyword or {}
    name = str(keyword.get("name") or "")
    if name in {"fabricate", "afterlife", "modular", "frenzy", "poisonous"}:
        from ..effects.keyword_mechanics import build_keyword_trigger
        return [ability for _ in range(max(1, int(keyword.get("instances") or 1)))
                for ability in build_keyword_trigger(obj, name, keyword.get("n"))]
    builder = _KEYWORD_TRIGGERED_BUILDERS.get(name)
    if builder is None:
        return []
    # RULE 702.108b (and each triggered keyword's own "b" rule): every printed instance
    # ("Prowess, prowess") triggers separately, so each gets its own ability.
    abilities: list[TriggeredAbility] = []
    for _ in range(max(1, int(keyword.get("instances") or 1))):
        abilities.extend(builder(obj, spec, keyword.get("n")))
    for ability in abilities:
        # RULE 613.7: removing a printed keyword suppresses its triggered
        # abilities even if a later effect grants a new instance of it.
        ability.keyword_name = name
    return abilities


def parametric_keyword_triggered_abilities(
    obj: Any, name: str, n: Any
) -> list[TriggeredAbility]:
    """ENG-31: synthesize the triggered abilities for a *granted* parametric
    keyword — "target creature gains firebending N until end of turn" (Fire
    Nation Palace), "creatures you control have firebending N" (Sozin's
    Comet). The printed-keyword path runs the same
    `_KEYWORD_TRIGGERED_BUILDERS` at bind-on-load via
    `_keyword_triggered_abilities`; a *grant* has no bind step, so
    `continuous._apply_layer_6_ability` calls this every recompute onto
    `GameObject._granted_triggered_abilities`. Only the keywords whose RULE
    702 text *is* a triggered ability (firebending / annihilator / afflict /
    bushido) have a builder; anything else returns ``[]``.
    """
    if name in {"fabricate", "afterlife", "modular", "frenzy", "poisonous"}:
        from ..effects.keyword_mechanics import build_keyword_trigger
        return build_keyword_trigger(obj, name, n)
    builder = _KEYWORD_TRIGGERED_BUILDERS.get(str(name))
    if builder is None:
        return []
    spec = AbilitySpec("keyword", keyword={"name": str(name), "n": n})
    return builder(obj, spec, n)


def parametric_keyword_replacements(obj: Any, name: str, n: Any) -> list[Any]:
    """ENG-66: the replacement effects of a *granted* parametric keyword, the sibling of
    `parametric_keyword_triggered_abilities`. Absorb N (RULE 702.64a) is "If a source would deal damage to this
    creature, prevent N of that damage": the printed path binds it onto `obj.replacement_effects` at load
    (`bind_specs`); a grant has no bind step, so `continuous` re-synthesizes it onto
    `GameObject._granted_replacement_effects` every recompute. RULE 702.64b: each instance applies separately, so a
    printed instance plus a granted one prevent N each (they are separate replacement effects)."""
    if str(name) != "absorb" or n is None or int(n) <= 0:
        return []
    effect = ReplacementRegistry.create("prevent_damage", {"to": "self", "amount": int(n)})
    effect.source = obj
    return [effect]


def _build_mode_entries(modes: dict[str, Any], source: Any) -> list[dict[str, Any]]:
    """Bind each mode's effects (RULE 700.2) into ``{"effects": [GameEffect,
    ...], "description": str}`` entries, one per printed mode — shared by a
    modal spell's ``obj.spell_modes`` (`_attach_modes`) and a modal
    triggered ability's own ``TriggeredAbility.modes``
    (`bind_ability`'s ``triggered`` branch).

    A ``"cost"`` key is added per entry when ``modes`` carries
    ``mode_costs`` (RULE 702.172a Spree, MEC-31 — a raw mana-cost string
    per mode, parallel to ``options``/``descriptions``), read by
    `GameEngine._modal_extra_cost` to price a chosen mode combination on
    top of the spell's own printed cost. Absent for every other modal
    shape, same as before this existed.
    """
    mode_costs = modes.get("mode_costs") or []
    entries = []
    for i, (option, description) in enumerate(
        zip(modes.get("options", []), modes.get("descriptions") or [])
    ):
        entry: dict[str, Any] = {"effects": build_effects(option, source), "description": description}
        if i < len(mode_costs) and mode_costs[i]:
            entry["cost"] = mode_costs[i]
        pawprints = modes.get("mode_pawprints") or []
        if i < len(pawprints):
            entry["pawprints"] = int(pawprints[i])  # RULE 700.2i: this mode's {P} count
        entries.append(entry)
    return entries


def _attach_modes(obj: Any, modes: dict[str, Any]) -> None:
    """Bind a modal spell's "Choose one —" options onto ``obj`` (RULE 700.2).

    Each option becomes its own entry in ``obj.spell_modes`` — a flat list
    of ``{"effects": [GameEffect, ...], "description": str}`` dicts, one
    per printed mode — plus ``obj.spell_modes_or_both`` (RULE 700.2e) and
    ``obj.spell_modes_choose`` (RULE 700.2's "choose *N* —", ``1`` for the
    ordinary case). ``obj.spell_modes_at_least`` (RULE 700.2's "choose *N*
    or more —", Farewell-shaped) makes ``spell_modes_choose`` a minimum
    rather than an exact count. The engine (`game/game_engine.py`) offers
    one cast action per *legal combination* of ``spell_modes_choose`` modes
    (every size from ``spell_modes_choose`` to all modes when
    ``spell_modes_at_least``; plus a combined "both" action when ``or_both``
    is set, for the ``choose == 1`` binary case, or when ``entwine`` (RULE
    702.42) prices one) — the same per-face-offer
    treatment MDFC/Adventure casting already uses; casting temporarily swaps
    `obj.spell_effects` to the chosen mode(s) so the existing targeting/
    resolution machinery (which reads that attribute) needs no change to be
    modal-aware.
    """
    entries = _build_mode_entries(modes, obj)
    existing = list(getattr(obj, "spell_modes", None) or [])
    obj.spell_modes = existing + entries
    obj.spell_modes_or_both = bool(modes.get("or_both", False))
    obj.spell_modes_choose = int(modes.get("choose", 1))
    obj.spell_modes_at_least = bool(modes.get("at_least", False))
    obj.spell_modes_repeatable = bool(modes.get("repeatable", False))
    # RULE 700.2i: "choose up to N {P} worth of modes" -- a pawprint budget instead of a mode count.
    budget = modes.get("mode_budget")
    obj.spell_mode_budget = int(budget) if budget else None
    obj.spell_modes_override = modes.get("override")
    # RULE 702.120 Escalate with a non-mana cost: "Escalate—Tap an untapped creature you control." (Collective Effort) — one creature
    # tapped per mode chosen beyond the first (`GameEngine._escalate_tap_count`).
    obj.spell_modes_escalate_tap = bool(modes.get("escalate_tap_creature", False))
    # RULE 702.42a Entwine: the raw mana cost that upgrades "choose one" to
    # "choose all". Read by `GameEngine._entwine_cost` — the "both" offer it
    # unlocks is priced (and lockable), unlike ``spell_modes_or_both``'s.
    entwine = modes.get("entwine")
    if not entwine and obj.spell_modes_choose <= 1 and not (
            obj.spell_modes_at_least or obj.spell_modes_repeatable or obj.spell_mode_budget):
        # RULE 702.42a: a printed "Entwine {2}" / "Entwine--Sacrifice two lands" on a plain "choose one" block is the
        # same upgrade a hand-authored ``modes["entwine"]`` names (Tooth and Nail); a "choose two" block is not offered.
        entwine = ((getattr(obj, "parametric_keywords", None) or {}).get("entwine") or {}).get("cost")
    obj.spell_modes_entwine = str(entwine) if entwine else None


def attach_to_object(obj: Any, specs: list[AbilitySpec]) -> None:
    """Bind each spec and attach it to the `GameObject`'s effect lists.

    ``spell_effect`` specs populate ``obj.spell_effects`` (the hook
    `RulesEngine._effects_for_spell` reads when the spell resolves) — or,
    for a modal spell (RULE 700.2, a ``modes`` block), ``obj.spell_modes``
    instead/as well (see `_attach_modes`); ``triggered``/``activated`` go on
    the matching `GameObject` ability list; ``static``/``replacement``
    extend the matching effect list; ``keyword`` specs dock onto
    ``obj.intrinsic_keywords`` (flag keywords).

    RULE 601.2b/604.3's "as an additional cost to cast this spell, <cost>."
    is its own oracle-text line — the parser emits it as a standalone spec
    carrying no effects of its own (`parser/oracle/segmenter.py`), so it's
    picked up here by scanning every spec for ``additional_cost`` rather than
    by whichever spec happens to carry the spell's "real" effects, keeping
    the parser/binder split simple regardless of line order on the card.

    ``rebound`` is the same "scan every spec" idiom, for a hand-authored
    marker with no effects of its own (`cast_spell`/`resolve_top_of_stack`).
    """
    for spec in specs:
        if spec.additional_cost:
            spec.validate()
            obj.additional_cast_cost = parse_activation_cost(spec.additional_cost)
            # PAR-30 / RULE 601.2b: "as an additional cost to cast this
            # spell, **you may** waterbend {N}." — offered as its own cast
            # variant, `GameObject.additional_cost_paid` recording whether it
            # was taken (`game/engine/casting_mixin.py`).
            if spec.additional_cost_optional:
                obj.additional_cast_cost_optional = True
        if spec.conditional_flash:
            spec.validate()
            obj.conditional_flash = spec.conditional_flash
        if spec.cast_timing_restriction:
            spec.validate()
            obj.cast_timing_restriction = spec.cast_timing_restriction
        if spec.cast_condition:
            spec.validate()
            obj.cast_condition = spec.cast_condition
        if spec.flash_extra_cost:
            spec.validate()
            obj.flash_extra_cost = spec.flash_extra_cost
        if spec.free_cast_condition:
            spec.validate()
            obj.free_cast_condition = spec.free_cast_condition
        if spec.alt_cost:
            # RULE 118.9 (MEC-15): the payment half reuses `additional_cost`'s
            # `parse_activation_cost` dict-to-`ActivationCost` reuse (minus
            # its own ``condition`` key, which isn't a cost component);
            # the optional gate reuses `free_cast_condition`'s own field/
            # evaluator (`condition_query.free_cast_condition_holds`).
            spec.validate()
            payment = {k: v for k, v in spec.alt_cost.items() if k != "condition"}
            obj.alt_cast_cost = parse_activation_cost(payment)
            obj.alt_cast_condition = spec.alt_cost.get("condition")
        if spec.cast_mana_source_restriction:
            # PAR-19: "Spend only mana produced by basic lands/creatures to
            # cast this spell." (Imperiosaur/Myr Superion) — a standing
            # restriction on the ordinary cast, read by `RulesEngine.
            # cast_spell`/`GameEngine.can_cast` via `getattr`, same
            # dynamic-attribute convention as `alt_cast_cost`.
            spec.validate()
            obj.mana_source_kind_restriction = spec.cast_mana_source_restriction
        if spec.cast_x_color_restriction:
            # "Spend only <color> mana on X." (Drain Life, MEC-43) — the
            # X-only sibling of `cast_mana_source_restriction` just above,
            # same dynamic-attribute convention, read by `GameEngine.
            # effective_cast_cost`'s `{X}`-resolution branch.
            spec.validate()
            obj.x_spend_color_restriction = spec.cast_x_color_restriction
        if spec.strive_cost:
            spec.validate()
            obj.strive_cost = ManaCost.parse(spec.strive_cost)
        if spec.rebound:
            spec.validate()
            obj.has_rebound = True
        if spec.ability_kind == "keyword":
            attach_keyword(obj, spec)
            if (spec.keyword or {}).get("name") == "umbra_armor":
                from ..effects.replacements import UmbraArmorReplacement

                obj.replacement_effects.append(UmbraArmorReplacement(obj))
            keyword_ability = _keyword_activated_ability(obj, spec)
            if keyword_ability is not None:
                obj.activated_abilities.append(keyword_ability)
            obj.triggered_abilities.extend(_keyword_triggered_abilities(obj, spec))
            _attach_affinity_static(obj, spec)
            _attach_living_metal_static(obj, spec)
            if str((spec.keyword or {}).get("name") or "") == "tribute" and (spec.keyword or {}).get("n"):
                # RULE 702.104a Tribute N: an as-enters opponent choice (`RulesEngine._offer_tribute`).
                obj.enter_choice_effects.append(ChooseTributeReplacement(int(spec.keyword["n"])))
                obj.enter_choice_template = list(obj.enter_choice_effects)
            if str((spec.keyword or {}).get("name") or "") == "unleash":
                # RULE 702.98a Unleash: "You may have this permanent enter with an additional +1/+1 counter on it",
                # an as-enters choice (`RulesEngine._offer_enter_choices`); the can't-block half is
                # `combat.keyword_bars_blocking`. The declining option puts no counter on it.
                obj.enter_choice_effects.append(ChooseEnterCounterReplacement(options=[
                    {"kind": "+1/+1", "count": 1}, {"kind": "+1/+1", "count": 0}], description="Unleash"))
                obj.enter_choice_template = list(obj.enter_choice_effects)
            if str((spec.keyword or {}).get("name") or "") == "ninjutsu":
                # RULE 702.49a Ninjutsu: "[cost], Reveal this card from your
                # hand, Return an unblocked attacker you control to hand: Put
                # this card onto the battlefield from your hand tapped and
                # attacking." An activated ability from hand
                # (`GameEngine.ninjutsu` pays the costs and stacks it) — the
                # mana cost is read off `obj.ninjutsu_cost`.
                obj.ninjutsu_cost = ManaCost.parse((spec.keyword or {}).get("cost") or "{0}")
                obj.commander_ninjutsu = bool((spec.keyword or {}).get("commander"))  # RULE 702.49: also from the command zone
            if str((spec.keyword or {}).get("name") or "") == "miracle":
                # RULE 702.94a Miracle (PAR-26): "You may cast this card for
                # its miracle cost when you draw it if it's the first card
                # you've drawn this turn." The cast half is a RULE 118.9-
                # style alternative cost (`obj.alt_cast_cost`); the draw
                # window is armed by `draw_discard_mixin._arm_miracle` and
                # `_offer_cast` gates the offer on `obj.miracle_armed`.
                obj.alt_cast_cost = parse_activation_cost((spec.keyword or {}).get("cost") or "{0}")
                obj.miracle = True
            if str((spec.keyword or {}).get("name") or "") == "madness":
                # RULE 702.35a Madness (PAR-26): "If you discard this card,
                # exile it instead of putting it into your graveyard. When
                # you do, you may cast it by paying its madness cost." The
                # cast half is a RULE 118.9-style alternative cost
                # (`obj.alt_cast_cost`, reused from Force of Will) — the
                # discard→exile interception + "to graveyard if not cast"
                # delayed trigger live in `draw_discard_mixin._maybe_madness`.
                obj.alt_cast_cost = parse_activation_cost((spec.keyword or {}).get("cost") or "{0}")
                obj.madness = True
            if str((spec.keyword or {}).get("name") or "") == "dash":
                # RULE 702.109 Dash (PAR-26): "You may cast this spell for
                # its dash cost." — modeled as a RULE 118.9-style
                # alternative cast cost (`obj.alt_cast_cost`, the
                # Force-of-Will machinery — offer/dispatch/payment all
                # already wired), plus a ``dash`` marker so resolution
                # grants haste (702.109c) and arms the "return to hand at
                # the beginning of the next end step" delayed trigger
                # (702.109d). Dash's cost is pure mana, so it needs mana in
                # the pool (the `alt_cost` path skips auto-tap) — a known
                # UX papercut, not a rules gap.
                obj.alt_cast_cost = parse_activation_cost((spec.keyword or {}).get("cost") or "{0}")
                obj.dash = True
            keyword_name = (spec.keyword or {}).get("name")
            if keyword_name == "conspire":
                # RULE 702.78a: two untapped creatures that each share a color with the spell.
                obj.additional_cast_cost = ActivationCost(tap_others=(2, "conspire"))
                obj.additional_cast_cost_optional = True
            if keyword_name == "casualty":
                # RULE 702.153a: sacrifice one creature meeting the keyword's power threshold.
                obj.additional_cast_cost = ActivationCost(sacrifice_count=(1, "casualty"))
                obj.additional_cast_cost_optional = True
            keyword_cost = (spec.keyword or {}).get("cost")
            if keyword_name in {"web_slinging", "sneak"} and keyword_cost:
                # RULE 702.188a / 702.190a: the chosen permanent is returned as part of this alternative cost.
                returned = "tapped_creature" if keyword_name == "web_slinging" else "sneak_attacker"
                obj.alt_cast_cost = ActivationCost(mana=ManaCost.parse(keyword_cost), return_to_hand=returned)
            if keyword_name == "awaken" and keyword_cost:
                obj.alt_cast_cost = parse_activation_cost(keyword_cost)
            if keyword_name == "impending" and keyword_cost:
                # RULE 702.176a: the discounted permanent is not a creature while time counters remain.
                obj.alt_cast_cost = parse_activation_cost(keyword_cost)
                obj.static_effects.append(StaticAbility(
                    layer="type", affects="self", source=obj, description="Impending",
                    params={"remove_types": ["creature"], "active_if": _IMPENDING_ACTIVE},
                ))
            if keyword_cost and keyword_name in {"spectacle", "freerunning", "prowl"}:
                # RULE 702.137a / 702.173a / 702.76a: alternative costs gated by turn history.
                obj.alt_cast_cost = parse_activation_cost(keyword_cost)
                gate = "opponent_lost_life_this_turn" if keyword_name == "spectacle" else keyword_name
                obj.alt_cast_condition = {gate: True}
            # RULE 702.131a: Ascend on an instant/sorcery is a one-shot spell
            # ability ("you get the city's blessing"), checked once at
            # resolution — unlike Ascend on a permanent (702.131b), which
            # stays on `intrinsic_keywords` for `RulesEngine._sba_check_
            # ascend` to watch continuously instead.
            keyword = spec.keyword or {}
            if str(keyword.get("name") or "") == "ascend" and (
                getattr(obj.card, "is_instant", False) or getattr(obj.card, "is_sorcery", False)
            ):
                obj.spell_effects = list(getattr(obj, "spell_effects", [])) + [GetCityBlessingEffect(source=obj)]
            if str(keyword.get("name") or "") == "absorb":
                # RULE 702.64 (MEC-30): "Absorb N" ("If a source would deal
                # damage to this creature, prevent N of that damage.") — a
                # numbered keyword bound straight onto `obj.replacement_
                # effects`, no `AbilitySpec`/oracle-text detour needed since
                # its whole behaviour is the parameter itself. Unlike Ward
                # (fully bespoke/procedural, `RulesEngine.check_ward`) or the
                # triggered-only `_KEYWORD_TRIGGERED_BUILDERS` table just
                # below, this is the first keyword bound directly onto a
                # `ReplacementEffect` — reuses the same `"prevent_damage"`
                # factory an oracle-parsed standing shield (the Sphere
                # cycle/Shield of the Realm) binds through.
                n = int(keyword.get("n", 0) or 0)
                if n > 0:
                    effect = ReplacementRegistry.create("prevent_damage", {"to": "self", "amount": n})
                    effect.source = obj
                    obj.replacement_effects.append(effect)
            continue
        bound = bind_ability(spec, source=obj)
        # RULE 707.9a: remember which printed line each bound ability came from (see `GameEffect.printed_line`).
        for stamped in bound if isinstance(bound, list) else [bound]:
            stamped.printed_line = spec.raw_text
        if spec.ability_kind == "spell_effect":
            existing = list(getattr(obj, "spell_effects", []))
            obj.spell_effects = existing + bound  # type: ignore[union-attr]
            if spec.modes:
                _attach_modes(obj, spec.modes)
        elif spec.ability_kind == "triggered":
            if (spec.trigger or {}).get("printed_rules_lines_at_least") is not None:
                for ability in bound if isinstance(bound, list) else [bound]:
                    ability.printed_rules_lines_required = True
            # A compound multi-event trigger ("~ enters or attacks") binds
            # to a *list* of `TriggeredAbility` (one per event) instead of
            # one (`bind_ability`'s ``triggered`` branch) — extend rather
            # than append in that case.
            if isinstance(bound, list):
                obj.triggered_abilities.extend(bound)
            else:
                obj.triggered_abilities.append(bound)
        elif spec.ability_kind == "activated":
            if bound.cost.unrecognized:
                # ENG-49: part of the printed cost was never read, so it would
                # never be charged — refuse the ability rather than bind it
                # cheaper than printed (the parser already refuses such a
                # line; this catches a hand-authored cost text).
                logger.warning(
                    "%s: activated ability not bound — unrecognized cost %r",
                    getattr(obj, "name", "?"), bound.cost.unrecognized,
                )
                continue
            obj.activated_abilities.append(bound)
        elif spec.ability_kind == "static":
            obj.static_effects.extend(bound)
        elif spec.ability_kind == "replacement":
            obj.replacement_effects.extend(bound)
        elif spec.ability_kind == "enter_replacement":
            # Two different families share this ability_kind (docs/09):
            # `EnterAsCopyReplacement` (RULE 614.1c/614.12, target-choosing)
            # goes on `enter_as_copy_effects`; the "as ~ enters, choose a
            # creature type/color" pair (RULE 601.2b, no target at all) goes
            # on `enter_choice_effects` instead — `RulesEngine._resolve_
            # permanent_spell` offers both in turn before battlefield entry.
            for effect in bound:
                if getattr(effect, "is_enter_effect", False):
                    body = [EffectSpec(type=d["type"], params=dict(d.get("params") or {}),
                                       condition=d.get("condition")) for d in effect.inner_specs]
                    for instruction in build_effects(body, obj):
                        instruction.is_enter_effect = True
                        obj.enter_choice_effects.append(instruction)
                    continue
                if effect.__class__.__name__ == "EstablishDayOnEntryEffect":
                    obj.establishes_day_on_entry = True
                    continue
                if isinstance(
                    effect,
                    (
                        ChooseCreatureTypeReplacement,
                        ChooseColorReplacement,
                        ChooseNamedModeReplacement,
                        ChooseBasicLandTypeReplacement,
                        ChooseCardTypeReplacement,
                        ChooseCardNameReplacement,
                        ChooseEnterCounterReplacement,
                        ChooseNumberReplacement,
                        ChooseOpponentReplacement,
                    ),
                ):
                    obj.enter_choice_effects.append(effect)
                else:
                    obj.enter_as_copy_effects.append(effect)
            obj.enter_choice_template = list(obj.enter_choice_effects)
        else:  # pragma: no cover - bind_ability already refused it
            raise BindError(f"cannot attach ability_kind {spec.ability_kind!r}")


def bind_from_catalogue(obj: Any) -> None:
    """Bind a `GameObject`'s abilities from the catalogue (bind-on-load).

    The single hook the game builder calls for every object it creates, so a
    card's activated/triggered/static abilities are live the moment it exists —
    the "binding on load" that connects card text to behaviour. A no-op for a
    card with no known specs. Import is function-local to avoid an import cycle
    (`card_registry` builds specs, this module binds them)."""
    from ..card_registry import specs_for
    from ..card_registry.core import granted_line_specs, suppressed_keywords_for
    from .. import rooms

    if rooms.is_room(getattr(obj, "card", None)):
        # RULE 709.5: a Room's rules text is its *unlocked* halves' — bound by `rooms.rebind_doors`
        # (and on every unlock), so a Room with no designation, or on the stack, binds nothing.
        obj.suppressed_keywords = set()
        rooms.rebind_doors(obj)
        return
    card = getattr(obj, "card", None)
    specs = specs_for(card, include_granted=False)
    # A keyword Scryfall lists only conditionally (Goddric's celebration flying) is not the card's own.
    obj.suppressed_keywords = set(suppressed_keywords_for(getattr(obj, "card", None)))
    if specs:
        attach_to_object(obj, specs)
    # RULE 707.9a: a copy's granted ability lines are part of its copiable values. Each is bound like a printed
    # ability of the copy (source = the copying object), but described by its own line rather than by the copied
    # card's whole text, so a later "it has this ability" can tell it from the abilities it was copied alongside.
    for line in tuple(getattr(card, "granted_ability_lines", ()) or ()):
        before = {id(a) for a in _ability_objects(obj)}
        attach_to_object(obj, granted_line_specs(card, line))
        for ability in _ability_objects(obj):
            if id(ability) not in before:
                ability.description = line.replace("~", obj.card.name)


def _ability_objects(obj: Any) -> list[Any]:
    """Every bound triggered/static/activated/replacement ability on ``obj``."""
    return [*obj.triggered_abilities, *obj.static_effects, *obj.activated_abilities, *obj.replacement_effects]
