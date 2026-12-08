from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Ferocious (the ability word): "you control a creature with power 4 or greater".
_FEROCIOUS_POWER = 4
_FEROCIOUS = {"kind": "control_count", "selector": "creatures_you_control", "min_power": _FEROCIOUS_POWER, "min": 1}


def _stubborn_denial() -> list[AbilitySpec]:
    """Counter target noncreature spell unless its controller pays {1}.
    Ferocious — If you control a creature with power 4 or greater, counter that spell instead.

    RULE 701.5 / 608.2c: one `if_else` over the ferocious check, made as the spell resolves, whose two branches are
    each a noncreature-spell `counter` (the plain one with the {1} tax, the other outright). Their target requirements
    are identical, so the node announces the single target once (`IfElseEffect.target_specs`) and "that spell" is it.
    """
    noncreature_spell = {"noncreature": True}
    return [
        AbilitySpec("spell_effect", [EffectSpec("if_else", {
            "condition": dict(_FEROCIOUS),
            "then": [{"type": "counter", "params": dict(noncreature_spell)}],
            "else": [{"type": "counter", "params": {**noncreature_spell, "unless_pays": "{1}"}}],
        })]),
    ]


register("Stubborn Denial", _stubborn_denial)
