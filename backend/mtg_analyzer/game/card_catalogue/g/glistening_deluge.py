from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _glistening_deluge() -> list[AbilitySpec]:
    """All creatures get -1/-1 until end of turn. Creatures that are green and/or white get an additional -2/-2
    until end of turn.

    RULE 611.2c: each is a pump over the creatures on the battlefield when it resolves, so a green or white creature
    takes -3/-3 in all and the two halves stack.
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("pump", {"power": -1, "toughness": -1, "selector": {
                "zone": "battlefield", "of": "any", "filter": {"card_type": "creature"}}}),
            EffectSpec("pump", {"power": -2, "toughness": -2, "selector": {
                "zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "color_any": ["G", "W"]}}}),
        ]),
    ]


register("Glistening Deluge", _glistening_deluge)
