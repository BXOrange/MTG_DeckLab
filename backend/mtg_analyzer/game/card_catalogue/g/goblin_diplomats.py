from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _goblin_diplomats() -> list[AbilitySpec]:
    """{T}: Each creature attacks this turn if able.

    — BUG-100 (RULE 611.2c). The parser reads this as a `for_each` that stamps the flag on the creatures present. "Attacks
    this turn if able" is a requirement, not a characteristic, so it also binds a creature that enters later this turn:
    a group `pump` of the synthetic ``attacks_if_able`` flag over every creature (any controller) parks it on one
    floating static (`PumpEffect`, `TURN_REQUIREMENT_FLAGS`).
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("pump", {
                "keywords": ["attacks_if_able"],
                "selector": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature"}},
            })],
            cost={"text": "{T}"},
        ),
    ]


register("Goblin Diplomats", _goblin_diplomats)
