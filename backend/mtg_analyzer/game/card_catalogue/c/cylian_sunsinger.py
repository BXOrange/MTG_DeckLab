from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _cylian_sunsinger() -> list[AbilitySpec]:
    """{R}{G}{W}: This creature and each other creature with the same name as it get +3/+3 until end of turn.

    PAR-342. A group `pump` over every creature (any controller) with the source's own name (``named_as_reference``,
    RULE 201.2), which includes Cylian Sunsinger itself; the group is fixed as the ability resolves (RULE 611.2c).
    """
    return [
        AbilitySpec("activated", [EffectSpec("pump", {
            "power": 3, "toughness": 3,
            "selector": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "named_as_reference": True}}})],
            cost={"text": "{R}{G}{W}"}),
    ]


register('Cylian Sunsinger', _cylian_sunsinger)
