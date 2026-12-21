from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _drana_kalastria_bloodchief() -> list[AbilitySpec]:
    """Flying
    {X}{B}{B}: Target creature gets -0/-X until end of turn and Drana gets +X/+0 until end of turn.

    PAR-342. Flying is the printed keyword. One activation, two `pump` instructions sharing the paid X: the target
    gets -0/-X, Drana herself (no target) +X/+0.
    """
    return [
        AbilitySpec("activated", [
            EffectSpec("pump", {"power": 0, "toughness": "-x", "target_kind": "creature"}),
            EffectSpec("pump", {"power": "x", "toughness": 0}),
        ], cost={"text": "{X}{B}{B}"}),
    ]


register('Drana, Kalastria Bloodchief', _drana_kalastria_bloodchief)
