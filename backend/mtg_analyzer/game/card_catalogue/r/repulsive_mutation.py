from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "pays mana equal to ...": the printed cost has no fixed part, so the counterspell's amount is only the selector.
NO_FIXED_PAYMENT = "{0}"


def _repulsive_mutation() -> list[AbilitySpec]:
    """Put X +1/+1 counters on target creature you control. Then counter up to one target spell unless its controller
    pays mana equal to the greatest power among creatures you control.

    -- PAR-353. Two targets announced together (RULE 601.2c): the creature (`add_counters`, X the announced X) and
    "up to one" spell (`counter`, ``optional``). The payment is `counter`'s ``unless_pays_extra_selector`` over a
    zero base, read when the counter resolves, i.e. after the counters were placed (RULE 608.2c "then"), so the new
    counters count towards the greatest power; the spell's controller decides whether to pay (RULE 701.5b).
    """
    return [
        AbilitySpec(
            "spell_effect",
            [
                EffectSpec("add_counters", {"count": "x", "kind": "+1/+1", "target_kind": "creature_you_control"}),
                EffectSpec("counter", {
                    "optional": True, "unless_pays": NO_FIXED_PAYMENT,
                    "unless_pays_extra_selector": "greatest_power_among_creatures_you_control"}),
            ],
            raw_text="put x +1/+1 counters on target creature you control. then counter up to 1 target spell unless "
                     "its controller pays mana equal to the greatest power among creatures you control.",
        ),
    ]


register('Repulsive Mutation', _repulsive_mutation)
