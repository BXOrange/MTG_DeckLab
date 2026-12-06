from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Choose three target nonenchantment permanents" (RULE 601.2c): exactly this many targets are announced.
_WILD_SWING_TARGETS = 3


def _wild_swing() -> list[AbilitySpec]:
    """Choose three target nonenchantment permanents. Destroy one of them at random.

    RULE 601.2c: three targets, each a nonenchantment permanent (an announcement-time restriction); RULE 706: the
    engine's RNG picks the one to destroy among the targets still legal as the spell resolves (RULE 608.2b)."""
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("destroy", {
                "target_kind": "permanent", "count": _WILD_SWING_TARGETS, "at_random": True,
                "creature_filter": {"without_card_type": "enchantment"},
            })],
            raw_text="choose 3 target nonenchantment permanents. destroy 1 of them at random.",
        ),
    ]


register("Wild Swing", _wild_swing)
