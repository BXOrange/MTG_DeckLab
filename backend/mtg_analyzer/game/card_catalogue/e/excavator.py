from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _excavator() -> list[AbilitySpec]:
    """{T}, Sacrifice a basic land: Target creature gains landwalk of each of the land types of the sacrificed land
    until end of turn.

    RULE 702.14 + 608.2h: the cost records the sacrificed land's last-known subtypes (`cost_referents`); ``pump``'s
    ``landwalk_of_cost_referent`` turns each basic land type among them into a ``<type>walk`` grant (MEC-198).
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("pump", {"landwalk_of_cost_referent": "sacrificed", "target_kind": "creature"})],
            cost={"text": "{t}, sacrifice a basic land"},
        )
    ]


register("Excavator", _excavator)
