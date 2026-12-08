from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _temur_battle_rage() -> list[AbilitySpec]:
    """Target creature gains double strike until end of turn.
    Ferocious — That creature also gains trample until end of turn if you control a creature with power 4 or greater.

    PAR-336 M6. The ferocious rider is its own `pump` over ``previous_subject`` (the creature the first clause
    targeted) with an effect-level ``controls_creature_power_at_least`` gate, checked as the spell resolves
    (RULE 608.2c) after the double strike has been granted, like Icy Blast's `skip_next_untap`.
    """
    return [
        AbilitySpec(
            "spell_effect",
            [
                EffectSpec("pump", {"keywords": ["double_strike"], "target_kind": "creature"}),
                EffectSpec(
                    "pump", {"keywords": ["trample"], "previous_subject": True},
                    condition={"controls_creature_power_at_least": 4},
                ),
            ],
        )
    ]


register("Temur Battle Rage", _temur_battle_rage)
