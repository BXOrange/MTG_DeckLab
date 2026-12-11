from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Cards in each of the two piles.
_PILE_SIZE = 4


def _abstract_performance() -> list[AbilitySpec]:
    """Exile the top four cards of your library in a face-down pile, then exile the top four cards of your library in a
    face-up pile. An opponent chooses one of those piles. Put that pile into your graveyard. Look at the cards in the other
    pile. You may cast a spell from among them without paying its mana cost. Put the rest into your hand.

    Rulings (2026-03-20): the controller picks which opponent chooses; the cast happens during resolution; a short library
    leaves the face-up pile smaller or empty. `reveal_split_piles`' prebuilt shape (``piles: 2`` with no divider, the second pile
    face down) with the graveyard-cast-rest-to-hand fate replaces the former auto-resolving special (PAR-330)."""
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("reveal_split_piles", {"count": _PILE_SIZE, "reveal": False, "piles": 2, "face_down": True,
                                              "fate": "graveyard_cast_other_rest_hand"}),
        ]),
    ]


register("Abstract Performance", _abstract_performance)
