from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _exponential_growth() -> list[AbilitySpec]:
    """Until end of turn, double target creature's power X times.

    — RULE 608.2c / 107.3a: a `for_each` repeated X times (the spell's announced X, measured once before the first
    pass) over the one chosen creature, each pass a `pump` with ``self_multiplier: 2`` on ``power``. The pump reads the
    creature's *current* power at each pass (RULE 701.10: doubling is +X/+0 with X its power as the effect begins to apply),
    so the doublings are sequential, not simultaneous (official ruling).
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("for_each", {
                "over": {"repeat": {"kind": "x_paid", "of": "source"}},
                "target_kind": "creature",
                "effects": [{"type": "pump", "params": {"target_kind": "creature", "self_multiplier": 2, "self_multiplier_stat": "power"}}],
            }),
        ]),
    ]


register("Exponential Growth", _exponential_growth)
