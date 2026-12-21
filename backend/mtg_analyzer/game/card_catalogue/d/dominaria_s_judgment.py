from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _dominaria_s_judgment() -> list[AbilitySpec]:
    """Until end of turn, creatures you control gain protection from white if you control a Plains, from blue if you control an Island, from black if you control a Swamp, from red if you control a Mountain, and from green if you control a Forest.

    PAR-342. Five resolve-time grants, one per basic land type, each gated by an effect-level ``condition`` (RULE 608.2c:
    judged as the spell resolves, not continuously) on controlling a land of that subtype (RULE 305.6). Each locks its
    group when it resolves (RULE 611.2c), so creatures that enter later get nothing.
    """
    def grant(land_subtype: str, color: str) -> EffectSpec:
        return EffectSpec("grant_until", {
            "static": {"type": "grant_protection_static", "params": {
                "protections": [color],
                "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}}},
            "duration": "end_of_turn", "target_kind": None, "lock_group": True,
        }, condition={"kind": "control_count", "min": 1, "selector": {
            "zone": "battlefield", "of": "you", "filter": {"subtype": land_subtype}}})

    return [AbilitySpec("spell_effect", [
        grant("plains", "white"), grant("island", "blue"), grant("swamp", "black"),
        grant("mountain", "red"), grant("forest", "green"),
    ])]


register("Dominaria's Judgment", _dominaria_s_judgment)
