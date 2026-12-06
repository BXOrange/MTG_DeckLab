from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...shared_type_targets import RELATION_EQUAL_TOUGHNESS


def _vats() -> list[AbilitySpec]:
    """Split second (a keyword the RULE 702 catalogue folds in). Choose any number of target creatures with equal
    toughness. Destroy the chosen creatures.

    RULE 601.2c: "any number" of targets (zero is legal) whose cross-target relation ("equal toughness", derived
    toughness, RULE 613) is part of the announcement (`TargetSpec.group_relation`, re-checked as the spell resolves,
    RULE 608.2b)."""
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("destroy", {
                "target_kind": "creature", "any_number": True, "optional": True, "group_relation": RELATION_EQUAL_TOUGHNESS,
            })],
            raw_text="choose any number of target creatures with equal toughness. destroy the chosen creatures.",
        ),
    ]


register("V.A.T.S.", _vats)
