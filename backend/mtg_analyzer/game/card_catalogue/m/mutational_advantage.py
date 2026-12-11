from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _mutational_advantage() -> list[AbilitySpec]:
    """Permanents you control with counters on them gain hexproof and indestructible until end of turn. Prevent all damage
    that would be dealt to those permanents this turn. Proliferate.

    RULE 608.2c / 611.2c: "those permanents" is the set fixed when the spell resolves, so one `for_each` over the counter-bearing
    permanents you control (``has_counter``, RULE 122) hands each to a body that grants the keywords (`pump`, Heroic
    Intervention's until-end-of-turn grant) and shields it (`prevent_damage_shield`, RULE 615). A permanent that gets a
    counter later this turn is not covered, as printed. Proliferate (RULE 701.34) then runs, so its new counters do not
    widen the set.
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("seq", {"effects": [
            {"type": "for_each", "params": {
                "over": {"selector": {"zone": "battlefield", "of": "you", "filter": {"has_counter": True}}},
                "effects": [
                    {"type": "pump", "params": {"keywords": ["hexproof", "indestructible"], "target_kind": "permanent"}},
                    {"type": "prevent_damage_shield", "params": {"target_kind": "permanent", "amount": "all"}},
                ],
            }},
            {"type": "proliferate", "params": {}},
        ]})]),
    ]


register("Mutational Advantage", _mutational_advantage)
