from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _phyrexian_portal() -> list[AbilitySpec]:
    """{3}: If your library has ten or more cards in it, target opponent looks at the top ten cards of your library and
    separates them into two face-down piles. Exile one of those piles. Search the other pile for a card, put it into your
    hand, then shuffle the rest of that pile into your library.

    PAR-330: `reveal_split_piles` with the fate ``exile_chosen_search_other``; ``all_or_nothing`` is the "ten or more
    cards" gate. Ruling: a pile may be empty (the cards stay in the library until the piles are settled)."""
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("reveal_split_piles", {
                "count": 10, "reveal": False, "divider": "opponent", "face_down": True, "opponent": "target",
                "fate": "exile_chosen_search_other", "all_or_nothing": True,
            })],
            cost={"text": "{3}"},
        )
    ]


register("Phyrexian Portal", _phyrexian_portal)
