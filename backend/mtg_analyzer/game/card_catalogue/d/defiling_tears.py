from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _defiling_tears() -> list[AbilitySpec]:
    """Until end of turn, target creature becomes black, gets +1/-1, and gains "{B}: Regenerate this creature."

    PAR-342. One `grant_until` on the target until end of turn (RULE 611.2): layer-5 `color_change` to black (it replaces
    the colours, RULE 613.4b), a layer-7c `anthem` +1/-1 and a layer-6 `grant_activated_ability` carrying the granted
    {B}: Regenerate (RULE 701.19) as the creature's own ability (RULE 113.3).
    """
    return [AbilitySpec("spell_effect", [EffectSpec("grant_until", {
        "target_kind": "creature", "duration": "end_of_turn",
        "static": {"type": "color_change", "params": {"colors": ["B"], "set": True}},
        "extra_statics": [
            {"type": "anthem", "params": {"power": 1, "toughness": -1}},
            {"type": "grant_activated_ability", "params": {
                "cost": {"text": "{B}"},
                "grant_effects": [{"type": "regenerate", "params": {"target_kind": None}}]}},
        ],
    })])]


register("Defiling Tears", _defiling_tears)
