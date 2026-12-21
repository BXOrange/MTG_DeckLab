from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _razorgrass_invoker() -> list[AbilitySpec]:
    """Vigilance
    {8}: This creature and up to one other target creature each get +3/+3 until end of turn.

    PAR-342. Vigilance is the printed keyword. Two `pump` instructions on one activation: itself (no target) and an
    optional ("up to one") other target creature (RULE 115.1a), each +3/+3.
    """
    return [
        AbilitySpec("activated", [
            EffectSpec("pump", {"power": 3, "toughness": 3}),
            EffectSpec("pump", {"power": 3, "toughness": 3, "target_kind": "creature", "optional": True, "excludes_source": True}),
        ], cost={"text": "{8}"}),
    ]


register('Razorgrass Invoker', _razorgrass_invoker)
