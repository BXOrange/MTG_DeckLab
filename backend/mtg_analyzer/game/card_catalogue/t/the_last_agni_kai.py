from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _the_last_agni_kai() -> list[AbilitySpec]:
    """Target creature you control fights target creature an opponent controls. If the creature the opponent controls is dealt excess damage this way, add that much {R}.
    Until end of turn, you don't lose unspent red mana as steps and phases end.

    PAR-353 batch 1. `fight` (RULE 701.14) of a creature you control against a creature an opponent controls, then
    `add_mana` of {R} equal to the `excess_damage_to_fought_this_way` tally (RULE 120.4a: damage past lethal, read from the
    fight's receipt of the hit on the opponent's creature only, never the hit on your own), then the floating `retain_mana` static (RULE 500.4 /
    611.2a) restricted to red for the rest of the turn: the mana added above is not lost as the phase ends.
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("fight", {"fighter_kind": "creature_you_control", "other_kind": "creature_you_dont_control"}),
            EffectSpec("add_mana", {"color": "R", "amount_from_context": "excess_damage_to_fought_this_way"}),
            EffectSpec("grant_until", {
                "duration": "end_of_turn", "target_kind": None,
                "static": {"type": "retain_mana", "params": {"colors": ["R"]}},
            }),
        ]),
    ]


register("The Last Agni Kai", _the_last_agni_kai)
