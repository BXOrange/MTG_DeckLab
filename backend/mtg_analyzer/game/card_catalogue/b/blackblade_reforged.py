from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _blackblade_reforged() -> list[AbilitySpec]:
    """Equipped creature gets +1/+1 for each land you control.
    Equip legendary creature {3}
    Equip {7}

    — Blackblade Reforged. The plain ``Equip {7}`` is the keyword's; "Equip legendary creature {3}" (RULE 702.6a, 702.6e) is a second,
    coexisting equip ability restricted by ``creature_filter`` (BUG-94: it used to be dropped, leaving only the {7} cost).
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("anthem", {
                "affects": "attached_permanent", "power": 1, "toughness": 1,
                "power_count": "lands_you_control", "toughness_count": "lands_you_control",
            })],
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("attach", {"target_kind": "creature_you_control", "creature_filter": {"legendary": True}})],
            cost={"text": "{3}", "sorcery_speed_only": True, "attach_kind": "equip"},
        ),
    ]


register("Blackblade Reforged", _blackblade_reforged)
