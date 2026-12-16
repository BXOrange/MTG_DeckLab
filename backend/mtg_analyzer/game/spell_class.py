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
    return spell


def casts_this_turn(state: "GameState", player_id: str, params: dict[str, Any], source: Any = None) -> int:
    """How many spells of the class ``params`` names ``player_id`` has already cast this turn."""
    count = 0
    for event in state.events_this_turn():
        if event.type != EventType.SPELL_CAST or event.get("player_id") != player_id:
            continue
        zones = params.get("spell_cast_from")
        if (zones and event.get("from_zone") not in zones) or (params.get("not_from_hand") and event.get("from_hand")):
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
