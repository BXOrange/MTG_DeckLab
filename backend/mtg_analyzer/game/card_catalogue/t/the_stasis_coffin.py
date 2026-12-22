from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _the_stasis_coffin() -> list[AbilitySpec]:
    """{2}, {T}, Exile The Stasis Coffin: You gain protection from everything until your next turn.

    MEC-193. The cost exiles the source itself (`exile_self`); the effect is the new
    `grant_player_protection_from_everything` (RULE 702.16e, 611.2b): the player can't be dealt damage, targeted or
    enchanted by anything, the controller's own spells and abilities included (RULE 702.16b).
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("grant_player_protection_from_everything", {})],
            cost={"mana": "{2}", "taps_self": True, "exile_self": True},
        ),
    ]


register("The Stasis Coffin", _the_stasis_coffin)
