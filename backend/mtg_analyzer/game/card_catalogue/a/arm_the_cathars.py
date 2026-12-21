from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _arm_the_cathars() -> list[AbilitySpec]:
    """Until end of turn, target creature gets +3/+3, up to one other target creature gets +2/+2, and up to one other target creature gets +1/+1. Those creatures gain vigilance until end of turn.

    PAR-342. Three separate targeting `pump` instructions (RULE 115.1a, each its own target group, the second and
    third optional: "up to one"), each also granting vigilance to its own target, which is "those creatures" exactly.
    "Other" is the RULE 115.3 distinctness requirement (``distinct_from_others``): one creature cannot fill two of the groups.
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("pump", {"power": 3, "toughness": 3, "keywords": ["vigilance"], "target_kind": "creature"}),
            EffectSpec("pump", {"power": 2, "toughness": 2, "keywords": ["vigilance"], "target_kind": "creature", "optional": True, "distinct_from_others": True}),
            EffectSpec("pump", {"power": 1, "toughness": 1, "keywords": ["vigilance"], "target_kind": "creature", "optional": True, "distinct_from_others": True}),
        ]),
    ]


register('Arm the Cathars', _arm_the_cathars)
