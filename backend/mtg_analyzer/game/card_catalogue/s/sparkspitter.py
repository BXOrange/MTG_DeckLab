from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _sparkspitter() -> list[AbilitySpec]:
    """{R}, {T}, Discard a card: Create a 3/1 red Elemental creature token named Spark Elemental. It has trample,
    haste, and "At the beginning of the end step, sacrifice this token."

    PAR-342. The token's printed trample and haste ride the token; its quoted end-step sacrifice is the usual
    delayed trigger over the created token (Reflection of Kiki-Jiki's shape, RULE 603.7): at the beginning of the next
    end step the token is sacrificed.
    """
    return [
        AbilitySpec("activated", [
            EffectSpec("create_token", {
                "count": 1, "power": 3, "toughness": 1, "colors": ["R"], "subtypes": ["Elemental"],
                "token_name": "Spark Elemental", "keywords": ["trample", "haste"],
            }),
            EffectSpec("create_delayed_trigger", {
                "step": "end", "scope": "any", "capture": "created_objects",
                "effects": [{"type": "sacrifice_specific", "params": {}}],
            }),
        ], cost={"text": "{R}, {T}, Discard a card"}),
    ]


register("Sparkspitter", _sparkspitter)
