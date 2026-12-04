from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _crashing_wave() -> list[AbilitySpec]:
    """As an additional cost to cast this spell, waterbend {X}.
    Tap up to X target creatures, then distribute three stun counters among
    any number of tapped creatures your opponents control.

    The tap uses the announced X. The counter pool uses all tapped creatures
    opponents control when the spell resolves (RULE 608.2d).
    """
    return [
        AbilitySpec(
            "spell_effect",
            [
                EffectSpec("tap", {
                    "target_kind": "creature",
                    "count_selector": "source_x_paid", "optional": True,
                }),
                EffectSpec("add_counters", {
                    "kind": "stun", "amount": 3, "divided": True,
                    "group": {
                        "zone": "battlefield", "of": "opponents",
                        "filter": {"card_type": "creature", "tapped": True},
                    },
                }),
            ],
            additional_cost={"waterbend": "x"},
        ),
    ]


register("Crashing Wave", _crashing_wave)
