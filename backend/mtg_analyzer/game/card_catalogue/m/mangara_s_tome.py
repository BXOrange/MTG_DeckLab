from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: PAR-330: the exiled pile is linked to this permanent (`GameState.linked_exile_visits`); its "top card" after the printed
#: shuffle is a uniformly random card of the pile, so `linked_exile_move` takes ``position: random``.
_TOP_OF_PILE = {"destination": "hand", "position": "random"}


def _mangara_s_tome() -> list[AbilitySpec]:
    """When this artifact enters, search your library for five cards, exile them in a face-down pile, and shuffle that
    pile. Then shuffle your library.
    {2}: The next time you would draw a card this turn, instead put the top card of the exiled pile into its owner's hand.

    Rulings: the ability is a replacement of one draw (a "do nothing" even when the pile is empty); the search finds up to
    five cards (a smaller library is exiled whole)."""
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("search", {"criteria": "", "destination": "exile_face_down", "count": 5,
                                   "track_exiled_with": True})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("next_draw_replacement", {"effects": [{"type": "linked_exile_move", "params": dict(_TOP_OF_PILE)}]})],
            cost={"text": "{2}"},
        ),
    ]


register("Mangara's Tome", _mangara_s_tome)
