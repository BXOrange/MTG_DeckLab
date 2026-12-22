from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _hammerheim() -> list[AbilitySpec]:
    """{T}: Target creature loses all landwalk abilities until end of turn.

    RULE 613.7 / 702.14: a layer-6 removal of the whole landwalk family. ``pump``'s ``removed_keywords`` names the
    family slug (`combat.LANDWALK_FAMILY`), which `combat._landwalk_slugs` reads for printed, text and granted
    landwalk alike (MEC-198). The mana half ({T}: Add {C}) is the land's own printed ability.
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("pump", {"removed_keywords": ["landwalk"], "target_kind": "creature"})],
            cost={"taps_self": True},
        )
    ]


register("Hammerheim", _hammerheim)
