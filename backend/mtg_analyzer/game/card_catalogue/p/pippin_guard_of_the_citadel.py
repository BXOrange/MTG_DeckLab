from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _pippin_guard_of_the_citadel() -> list[AbilitySpec]:
    """Vigilance
    Ward {1}
    {T}: Another target creature you control gains protection from the card type of your choice until end of turn.

    PAR-353 batch 6. Vigilance and ward are the printed keywords. The ability is Mother of Runes' interactive
    `grant_protection` over "another creature you control" (``excludes_source``: Pippin cannot target itself, RULE 115), with
    ``card_type_choice`` so the pick offers card types instead of colours (RULE 702.16a: protection from a card type;
    RULE 205.2a). The chosen quality is stored on the target's `temp_protections`, cleared at cleanup (RULE 514.2).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "vigilance"}),
        AbilitySpec("keyword", [], keyword={"name": "ward", "cost": "{1}"}),
        AbilitySpec(
            "activated",
            [EffectSpec("grant_protection", {"target_kind": "creature_you_control", "excludes_source": True, "card_type_choice": True})],
            cost={"taps_self": True},
        ),
    ]


register("Pippin, Guard of the Citadel", _pippin_guard_of_the_citadel)
