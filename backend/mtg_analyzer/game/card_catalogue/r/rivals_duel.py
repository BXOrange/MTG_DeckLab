from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...shared_type_targets import RELATION_NO_SHARED_CREATURE_TYPE


def _rivals_duel() -> list[AbilitySpec]:
    """Choose two target creatures that share no creature types. Those creatures fight each other.

    RULE 115.3 / 601.2c: ONE requirement of two distinct targets, whose cross-target relation ("share no creature
    types") is part of the announcement (`TargetSpec.group_relation`, re-checked as the spell resolves, RULE 608.2b);
    RULE 701.14: the fight itself is the shared `fight` effect (neither deals damage when either left, 701.14b)."""
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("fight", {"pair_relation": RELATION_NO_SHARED_CREATURE_TYPE})],
            raw_text="choose 2 target creatures that share no creature types. those creatures fight each other.",
        ),
    ]


register("Rivals' Duel", _rivals_duel)
