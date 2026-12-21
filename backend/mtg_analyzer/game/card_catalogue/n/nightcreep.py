from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _nightcreep() -> list[AbilitySpec]:
    """Until end of turn, all creatures become black and all lands become Swamps.

    RULE 305.7 / 613.1d-e: layer 4 sets each land's land type to Swamp (losing its other land types and printed mana
    abilities) and layer 5 sets each creature's color to black, both over the permanents present as it resolves
    (RULE 611.2c).
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("grant_until", {
                "duration": "end_of_turn", "target_kind": None, "lock_group": True,
                "static": {"type": "color_change", "params": {
                    "colors": ["B"], "set": True,
                    "affects": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature"}}}},
            }),
            EffectSpec("grant_until", {
                "duration": "end_of_turn", "target_kind": None, "lock_group": True,
                "static": {"type": "type_change", "params": {
                    "set_land_types": ["Swamp"],
                    "affects": {"zone": "battlefield", "of": "any", "filter": {"card_type": "land"}}}},
            }),
        ]),
    ]


register("Nightcreep", _nightcreep)
