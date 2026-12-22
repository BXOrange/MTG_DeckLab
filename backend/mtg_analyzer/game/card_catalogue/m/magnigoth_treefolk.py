from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _magnigoth_treefolk() -> list[AbilitySpec]:
    """For each basic land type among lands you control, Magnigoth Treefolk has landwalk of that type.

    RULE 702.14 + 305.6: a standing combat grant stamped on the permanent; `combat._landwalk_slugs` reads the
    controller's lands at block time, so it tracks the lands live (MEC-198).
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("combat_restriction", {"kind": "landwalk_of_controlled_types", "affects": "self"})],
        )
    ]


register("Magnigoth Treefolk", _magnigoth_treefolk)
