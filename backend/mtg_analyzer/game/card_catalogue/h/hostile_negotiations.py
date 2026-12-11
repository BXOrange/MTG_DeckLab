from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Cards in each of the two face-down piles.
_PILE_SIZE = 3
#: "You lose 3 life."
_LIFE_LOSS = 3


def _hostile_negotiations() -> list[AbilitySpec]:
    """Exile the top three cards of your library in a face-down pile, then exile the top three cards of your library in
    another face-down pile. Look at the cards in each pile, then turn a pile of your choice face up. An opponent chooses
    one of those piles. Put that pile into your hand and the other into your graveyard. You lose 3 life.

    Rulings (2022-10-14): a short library leaves the second pile smaller or empty and the empty pile may be turned face up.
    The piles use `reveal_split_piles`' prebuilt shape (``piles: 2`` with no divider) and its face-up-pick fate (PAR-330)."""
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("reveal_split_piles", {"count": _PILE_SIZE, "reveal": False, "piles": 2,
                                              "fate": "face_up_pick"}),
            EffectSpec("lose_life", {"amount": _LIFE_LOSS}),
        ]),
    ]


register("Hostile Negotiations", _hostile_negotiations)
