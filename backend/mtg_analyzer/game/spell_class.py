"""Which spells a static about a *class of spells* covers (ENG-76): the runtime half of `parser/oracle`'s `SpellClass`.

A cost modifier (RULE 601.2f), a cast limit (RULE 601.3a), a "can't be countered" grant (RULE 101.2) and a one-turn
discount all describe spells with the same `combat.matches_object_filter` dict a cast trigger uses (``spell_filter``),
plus how the spell is cast (``spell_cast_from``, ``not_from_hand``, ``spell_not_owned``) and, for "the first ... each
turn", which cast it is. Everything here reads the spell being cast, never a battlefield selector.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from ..models.game.events import EventType

if TYPE_CHECKING:
    from ..models.game.game_object import GameObject
    from ..models.game.game_state import GameState


#: Zones other than the hand a spell can be cast from (RULE 601.2a with a permission, 903.8 for a commander).
NON_HAND_CAST_ZONES = frozenset({"graveyard", "exile", "command", "library"})


def matches_filter(obj: "Optional[GameObject]", spell_filter: Optional[dict[str, Any]], state: "GameState",
                   source: Any = None) -> bool:
    """Whether ``obj`` is a spell of the class ``spell_filter`` names. No filter covers every spell; a filter with no
    spell to judge (an offer-time probe) covers nothing, so a discount is never promised on a guess."""
    if not spell_filter:
        return True
    if obj is None:
        return False
    from .combat import matches_object_filter  # function-scoped: combat imports the effects package

    return matches_object_filter(obj, spell_filter, reference=source, state=state,
                                 controller_id=getattr(source, "controller_id", None))


def _cast_context_matches(params: dict[str, Any], obj: "Optional[GameObject]", player_id: str) -> bool:
    zones = params.get("spell_cast_from")
    # The card is still in its origin zone while its cost is computed (RULE 601.2a / 601.2f).
    if zones and (obj is None or getattr(getattr(obj, "zone", None), "value", None) not in zones):
        return False
    if params.get("spell_not_owned") and (obj is None or obj.owner_id == player_id):
        return False  # RULE 108.3: "spells you cast but don't own"
    return True


def _as_cast(state: "GameState", event: Any) -> "Optional[GameObject]":
    """The spell a `SPELL_CAST` event announced, with the characteristics it was cast with (RULE 608.2h): the card may
    since have resolved, changed zones or returned to its other face."""
    from ..models.game.game_object import GameObject

    card = event.get("cast_card")
    if card is None:
        return state.find_object(event.get("instance_id"))
    spell = GameObject(card, event.get("player_id"))
    spell.face_down = bool(event.get("cast_face_down"))
    spell.kicker_count = int(event.get("kicker_count") or 0)
    return spell


def casts_this_turn(state: "GameState", player_id: str, params: dict[str, Any], source: Any = None,
                    before: Any = None) -> int:
    """How many spells of the class ``params`` names ``player_id`` has already cast this turn (``before``: only the casts
    that precede that `SPELL_CAST` event, so a later cast never changes the verdict on an earlier spell)."""
    count = 0
    events = list(state.events_this_turn())  # newest first
    if before is not None and any(event is before for event in events):
        events = events[next(i for i, event in enumerate(events) if event is before) + 1:]
    for event in events:
        if event.type != EventType.SPELL_CAST or event.get("player_id") != player_id:
            continue
        zones = params.get("spell_cast_from")
        if (zones and event.get("from_zone") not in zones) or (params.get("not_from_hand") and event.get("from_hand")):
            continue
        kind = params.get("mana_source_kind")
        if kind and not event.get("mana_spent_by_source", {}).get(kind, 0):
            continue
        if params.get("spell_filter") and not matches_filter(_as_cast(state, event), params["spell_filter"], state, source):
            continue
        count += 1
    return count


def covers(params: dict[str, Any], obj: "Optional[GameObject]", state: "GameState", player_id: str,
           source: Any = None) -> bool:
    """Whether the spell ``obj`` that ``player_id`` is casting belongs to the class a static's ``params`` name."""
    if not matches_filter(obj, params.get("spell_filter"), state, source) or not _cast_context_matches(params, obj, player_id):
        return False
    return not params.get("first_each_turn") or casts_this_turn(state, player_id, params, source) == 0


def cast_limit_reached(state: "GameState", player_id: str, obj: "GameObject", card: Any, limits: list[Any]) -> bool:
    """RULE 601.3a: whether a standing "can't cast more than N <class> spells each turn" stops ``player_id`` from
    casting ``obj`` with the face ``card`` (RULE 715.3a: an Adventure half is judged by its own characteristics)."""
    spell = obj
    if card is not obj.card:
        from ..models.game.game_object import GameObject

        spell = GameObject(card, obj.owner_id)
    for ability in limits:
        controller = getattr(ability.source, "controller_id", None)
        scope = ability.params.get("scope", "all")
        if (scope == "you" and controller != player_id) or (scope == "opponents" and controller == player_id):
            continue
        if (matches_filter(spell, ability.params.get("spell_filter"), state, ability.source)
                and casts_this_turn(state, player_id, ability.params, ability.source) >= ability.params["max_per_turn"]):
            return True
    return False


#: Keywords a "spells you cast / control of <class> have <keyword>" static can give (``grant_spell_keyword``), each read
#: by one engine consumer through `keyword_grant_instances`. Closed on purpose: a keyword whose behaviour the engine does
#: not run for a printed spell is not listed, so the clause stays UNMODELED (`type_key_words`).
#: Cost helpers (RULE 702.51 convoke, 702.126 improvise, 702.66 delve): `GameEngine._help_pay_keyword`.
HELP_PAY_KEYWORDS = ("convoke", "improvise", "delve")
#: Read once when the spell is cast: the cast triggers of RULE 702.85 cascade, 702.40 storm and 702.144 demonstrate (the
#: `TriggersMixin` collectors) and RULE 702.88 rebound (`CastingMixin`, again at resolution).
#: RULE 702.60 ripple is the one that carries a number ("ripple 4"), read as the grant's ``amount`` (`keyword_grant_amounts`).
CAST_TIME_KEYWORDS = ("cascade", "storm", "demonstrate", "rebound", "ripple")
#: Flag keywords the spell carries while it is on the stack (`GameObject._granted_spell_keywords`, re-derived by
#: `continuous.recompute`): damage by RULE 702.15 lifelink / 702.2 deathtouch and RULE 702.61 split second via `combat.has`.
STACK_FLAG_KEYWORDS = ("lifelink", "deathtouch", "split_second")
SPELL_KEYWORD_GRANTS = frozenset(HELP_PAY_KEYWORDS + CAST_TIME_KEYWORDS + STACK_FLAG_KEYWORDS)


def _own_cast_event(state: "GameState", obj: "GameObject") -> Any:
    """The `SPELL_CAST` event that put ``obj`` on the stack this turn, or ``None`` before it was cast or logged."""
    if getattr(getattr(obj, "zone", None), "value", None) != "stack":
        return None
    for event in state.events_this_turn():
        if (event.type == EventType.SPELL_CAST and event.get("instance_id") == obj.instance_id
                and event.get("zone_incarnation", obj.zone_incarnation) == obj.zone_incarnation):
            return event
    return None


def _grant_covers(params: dict[str, Any], obj: "GameObject", state: "GameState", player_id: str, source: Any,
                  cast: Any) -> bool:
    """RULE 601.2a: whether the spell ``obj`` (not yet cast, or announced by the event ``cast``) is in the class a
    keyword grant names. A spell still in its origin zone is judged by that zone; a cast spell by the zone it left."""
    if not matches_filter(obj, params.get("spell_filter"), state, source):
        return False
    if params.get("artifact_mana_spent") and not obj.mana_spent_to_cast_artifact:
        return False  # "if mana from an artifact was spent to cast it": only a cast spell knows
    kind = params.get("mana_source_kind")
    if kind and (cast is None or not cast.get("mana_spent_by_source", {}).get(kind, 0)):
        return False  # RULE 601.2h: which mana paid for the spell is known only once it is cast
    origin = (cast.get("from_zone") if cast is not None
              else getattr(getattr(obj, "zone", None), "value", None))
    zones = params.get("spell_cast_from")
    if zones and origin not in zones:
        return False
    if params.get("not_from_hand") and origin == "hand":
        return False
    if params.get("spell_not_owned") and obj.owner_id == player_id:
        return False
    # RULE 601.2: "the first <class> spell you cast each turn" counts the matching casts before this one -- those
    # made before the source arrived included, which the event log already holds.
    return not params.get("first_each_turn") or casts_this_turn(state, player_id, params, source, before=cast) == 0


def keyword_grant_amounts(state: "GameState", obj: "Optional[GameObject]", keyword: str,
                          abilities: Optional[list] = None, cast: Any = None) -> list[Any]:
    """One entry per instance of ``keyword`` that "spells you cast / control of <class> have <keyword>" statics give
    the spell ``obj`` (RULE 702.85c: each static and each repetition in its list is its own instance): the static's
    ``amount`` for a numbered keyword ("ripple 4", RULE 702.60a), else ``None``. ``obj`` is judged before its cast (a
    card in hand, for a cost helper) or while it is on the stack, from the same `SPELL_CAST` event, so the answer does
    not change as later spells are cast. ``abilities``: the statics a recompute pass already gathered; ``cast``: the
    `SPELL_CAST` event being collected, which the log may not hold yet."""
    if obj is None:
        return []
    from . import continuous, static_conditions  # function-scoped: continuous imports this module

    cast = cast or _own_cast_event(state, obj)
    # RULE 601.2: "spells you cast" belongs to whoever cast it, even if another player now controls the spell.
    player_id, amounts = (obj.cast_by_player_id if cast is not None and obj.cast_by_player_id else obj.controller_id), []
    # RULE 702.61a / 611.3a: "If this spell was kicked, it has split second" (Molten Disaster) is a static the spell
    # carries itself, so it works from the stack, where the battlefield scan cannot see it.
    own = [a for a in getattr(obj, "static_effects", ()) if getattr(a, "layer", None) == "spell_keyword"]
    for ability in [*(abilities if abilities is not None else continuous._battlefield_static_abilities(state)), *own]:
        source = ability.source
        if (ability.layer != "spell_keyword" or keyword not in ability.params.get("keywords", ())
                or getattr(source, "controller_id", None) != player_id or continuous._static_ability_ceased(ability)
                or getattr(source, "loses_all_abilities", False)):
            continue
        if (static_conditions.condition_holds(ability.params.get("active_if"), state, source, player_id)
                and _grant_covers(ability.params, obj, state, player_id, source, cast)):
            amounts.extend([ability.params.get("amount")] * list(ability.params["keywords"]).count(keyword))
    return amounts


def keyword_grant_instances(state: "GameState", obj: "Optional[GameObject]", keyword: str,
                            abilities: Optional[list] = None, cast: Any = None) -> int:
    """How many instances of ``keyword`` the spell ``obj`` is given (`keyword_grant_amounts`): the one hook behind
    every granted spell keyword."""
    return len(keyword_grant_amounts(state, obj, keyword, abilities, cast))
