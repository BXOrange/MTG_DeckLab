from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _quick_draw() -> list[AbilitySpec]:
    """Flash
    Target creature you control gets +1/+1 and gains first strike until end of turn. Creatures target opponent
    controls lose first strike and double strike until end of turn.

    RULE 115.1 / 611.2c: two targets (your creature, then an opponent). The second half is a pump over that
    opponent's creatures present as it resolves (``group_player="opponent"``) removing both keywords.
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("pump", {
                "power": 1, "toughness": 1, "keywords": ["first_strike"],
                "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield", "scope": "you",
                                           "honours": ["color", "creature_filter"],
                                           "terms": [{"types": ["creature"]}]}]},
            }),
            EffectSpec("pump", {
                "removed_keywords": ["first_strike", "double_strike"], "group_player": "opponent",
                "selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}},
            }),
        ]),
    ]


register("Quick Draw", _quick_draw)
