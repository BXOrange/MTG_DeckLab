from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _rootpath_purifier() -> list[AbilitySpec]:
    """Lands you control and land cards in your library are basic.

    MEC-195. A layer-4 `type_change` ``add_supertypes`` over the lands you control, with ``off_battlefield:
    your_library`` for the land cards in your library (MEC-192's off-battlefield layer; RULE 205.4a, 613.1d). Becoming
    basic grants no basic land type and removes nothing (ruling 2022-10-14); a basic land is no longer "nonbasic", so
    Blood Moon-style filters stop reaching it.
    """
    return [AbilitySpec("static", [EffectSpec("type_change", {
        "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "land"}},
        "add_supertypes": ["basic"], "off_battlefield": "your_library"})])]


register('Rootpath Purifier', _rootpath_purifier)
