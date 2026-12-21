from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _bloodline_culling() -> list[AbilitySpec]:
    """Choose one —
    • Target creature gets -5/-5 until end of turn.
    • Creature tokens get -2/-2 until end of turn.

    PAR-342. A modal instant: mode one is a targeted `pump` -5/-5; mode two a group `pump` -2/-2 over every creature
    token (any controller), fixed as it resolves (RULE 611.2c).
    """
    return [
        AbilitySpec("spell_effect", [],
            modes={"or_both": False, "at_least": False, "choose": 1, "options": [
                [EffectSpec("pump", {"power": -5, "toughness": -5, "target_kind": "creature"})],
                [EffectSpec("pump", {"power": -2, "toughness": -2, "selector": {
                    "zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "token": True}}})]],
                "descriptions": ["target creature gets -5/-5 until end of turn.", "creature tokens get -2/-2 until end of turn."]}),
    ]


register('Bloodline Culling', _bloodline_culling)
