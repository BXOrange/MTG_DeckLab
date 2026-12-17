from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _voltage_surge() -> list[AbilitySpec]:
    """As an additional cost to cast this spell, you may sacrifice an
    artifact.
    Voltage Surge deals 2 damage to target creature or planeswalker. If
    this spell's additional cost was paid, Voltage Surge deals 4 damage
    instead.

    — Imodane deck batch; BUG-109. RULE 601.2b's optional additional cost is offered as its own cast variant
    (`additional_cost` + `additional_cost_optional`, the Burning Curiosity / Plumb the Forbidden shape) and
    `additional_cost_paid` picks the damage ("instead", RULE 614.1). It used to be dropped, so the spell only ever
    dealt 2.
    """
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("bind", {
                "name": "n",
                "amount": {"kind": "if", "condition": {"additional_cost_paid": True}, "then": 4, "otherwise": 2},
                "effects": [{"type": "damage", "params": {"amount": "$n", "target_kind": "creature_or_planeswalker"}}],
            })],
            additional_cost={"sacrifice": "artifact"},
            additional_cost_optional=True,
        ),
    ]


register("Voltage Surge", _voltage_surge)
