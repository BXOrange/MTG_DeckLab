from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _witness_protection() -> list[AbilitySpec]:
    """Enchant creature
    Enchanted creature loses all abilities and is a green and white Citizen creature with base power and toughness 1/1 named Legitimate Businessperson. (It loses all other colors, card types, creature types, and names.)

    Kenrith's Transformation's static shape (RULE 613: layer 3 name, layer 4 types, layer 5 colour, layer 6 abilities,
    layer 7b base P/T) plus the layer-3 `name_change` (RULE 612.8). "Enchant creature" is the keyword catalogue's.
    """
    return [
        AbilitySpec(
            "static",
            [
                EffectSpec("remove_all_abilities", {"affects": "attached_permanent"}),
                EffectSpec("name_change", {"affects": "attached_permanent", "name": "Legitimate Businessperson"}),
                EffectSpec("type_change", {
                    "affects": "attached_permanent", "add_types": ["creature"],
                    "set_subtypes": ["Citizen"], "power": 1, "toughness": 1,
                }),
                EffectSpec("color_change", {"affects": "attached_permanent", "colors": ["G", "W"], "set": True}),
            ],
        ),
    ]


register("Witness Protection", _witness_protection)
