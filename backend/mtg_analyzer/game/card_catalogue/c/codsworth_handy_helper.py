from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _codsworth_handy_helper() -> list[AbilitySpec]:
    """Commanders you control have ward {2}.
    {T}: Add {W}{W}. Spend this mana only to cast Aura and/or Equipment spells.
    {T}: Attach target Aura or Equipment you control to target creature you control. Activate only as a sorcery.

    The ward grant is the parser's claim. The restricted mana ability is bound from the printed text (RULE 605.3a). The
    attach is Brass Squire's `attach_chosen` (the thing attached is itself a target) over the Aura-or-Equipment frame, at
    sorcery speed (RULE 602.5d).
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("grant_keyword", {
                "affects": {"zone": "battlefield", "of": "you", "filter": {"is_commander": True}}, "ward_cost": "{2}",
            })],
            raw_text="commanders you control have ward {2}.",
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("attach_chosen", {
                "what_kind": "aura_or_equipment_you_control", "to_kind": "creature_you_control",
            })],
            cost={"taps_self": True, "sorcery_speed_only": True},
        ),
    ]


register("Codsworth, Handy Helper", _codsworth_handy_helper)
