from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _alchemists_retrieval() -> list[AbilitySpec]:
    """Return target nonland permanent [you control] to its owner's hand.

    The normal cast (RULE 702.148a) keeps the bracketed words. The cleave cast (RULE 702.148b, {1}{U}) is the
    parser's variant of the printed text without them (`parser/oracle/catalogue/cleave.py`), so this factory
    serves only the normal cast (`card_registry.core` skips it for a cleaved card).
    """
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("return_to_hand", {
                "target_kind": "nonland_permanent_you_control",
            })],
        )
    ]


register("Alchemist's Retrieval", _alchemists_retrieval)
