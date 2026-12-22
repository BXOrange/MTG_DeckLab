from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _jodah_s_avenger() -> list[AbilitySpec]:
    """{0}: Until end of turn, this creature gets -1/-1 and gains your choice of double strike, protection from red, vigilance, or shadow.

    PAR-342. "Your choice" is made as the ability resolves (RULE 608.2d), so it is one `choose_effect_on_resolution`
    over four options, each the -1/-1 plus one grant until end of turn. Keywords ride the `pump`; protection from red is a
    self `grant_until` of `grant_protection_static` (RULE 702.16).
    """
    shrink = {"type": "pump", "params": {"power": -1, "toughness": -1}}

    def keyword(slug: str) -> list[dict]:
        return [{"type": "pump", "params": {"power": -1, "toughness": -1, "keywords": [slug]}}]

    protection = [shrink, {"type": "grant_until", "params": {
        "self_subject": True, "target_kind": None, "duration": "end_of_turn",
        "static": {"type": "grant_protection_static", "params": {"protections": ["red"]}}}}]
    return [AbilitySpec("activated", [EffectSpec("choose_effect_on_resolution", {
        "options": [keyword("double_strike"), protection, keyword("vigilance"), keyword("shadow")],
        "descriptions": ["Double strike", "Protection from red", "Vigilance", "Shadow"],
    })], cost={"text": "{0}"})]


register("Jodah's Avenger", _jodah_s_avenger)
