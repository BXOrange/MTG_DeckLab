from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _noggle_the_mind() -> list[AbilitySpec]:
    """Flash
    Enchant creature
    Enchanted creature loses all abilities and is a colorless Noggle with base power and toughness 1/1. (It loses all colors and all other creature types.)

    PAR-342. Flash and "Enchant creature" are the keyword catalogue's. The Aura body is Kenrith's Transformation's
    standing shape on the attached creature: layer 6 `remove_all_abilities`, layer 4 `type_change` (creature types
    replaced by Noggle, RULE 205.1a), layer 5 `color_change` to no colours (colorless, RULE 105.2c) and the layer 7b base
    1/1 (RULE 613.4b).
    """
    return [
        AbilitySpec("static", [
            EffectSpec("remove_all_abilities", {"affects": "attached_permanent"}),
            EffectSpec("type_change", {
                "affects": "attached_permanent", "set_subtypes": ["Noggle"], "power": 1, "toughness": 1,
            }),
            EffectSpec("color_change", {"affects": "attached_permanent", "colors": [], "set": True}),
        ]),
    ]


register("Noggle the Mind", _noggle_the_mind)
