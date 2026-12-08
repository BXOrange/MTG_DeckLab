from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _imp_s_mischief() -> list[AbilitySpec]:
    """Change the target of target spell with a single target. You lose life equal to that spell's mana value.

    -- PAR-336. `change_target` with its ``single_target`` filter is Misdirection's own shape (RULE 115.4: the
    changing player picks the new target, mandatory); the life loss is Feed the Swarm's `bind` over the targeted
    object's mana value (RULE 202.3), here the spell on the stack, read after the change.
    """
    return [
        AbilitySpec(
            "spell_effect",
            [
                EffectSpec("change_target", {"single_target": True}),
                EffectSpec("bind", {
                    "name": "mv",
                    "amount": {"kind": "characteristic", "characteristic": "mana_value", "of": "previous_target"},
                    "effects": [{"type": "lose_life", "params": {"amount": "$mv"}}],
                }),
            ],
        ),
    ]


register("Imp's Mischief", _imp_s_mischief)
