from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _seven_dwarves() -> list[AbilitySpec]:
    """This creature gets +1/+1 for each other creature named Seven Dwarves you control.
    A deck can have up to seven cards named Seven Dwarves.

    PAR-342. The deck-construction line (RULE 100.2a) is a deckbuilding rule, inert in game. The static is the parser's
    own `anthem` on itself, scaled by the other creatures you control with the same name (RULE 201.2).
    """
    return [
        AbilitySpec("static", [EffectSpec("anthem", {
            "affects": "self", "power": 1, "toughness": 1,
            "power_count": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "not_reference": True, "named_as_reference": True}},
            "toughness_count": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "not_reference": True, "named_as_reference": True}}})]),
    ]


register('Seven Dwarves', _seven_dwarves)
