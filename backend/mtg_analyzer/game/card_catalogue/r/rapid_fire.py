from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _rapid_fire() -> list[AbilitySpec]:
    """Cast this spell only before blockers are declared.
    Target creature gains first strike until end of turn. If it doesn't have rampage, that creature gains
    rampage 2 until end of turn.

    PAR-342. The timing line is the first-combat before-blockers window (RULE 506.8d-e). The body grants first strike,
    then a conditional second grant: a parametric rampage 2 (RULE 702.23) only when the target (read after the first
    grant, as the sentences resolve in order, RULE 608.2c) has no rampage.
    """
    return [
        AbilitySpec("spell_effect", [], cast_timing_restriction={"before_blockers": True, "first_combat": True}),
        AbilitySpec("spell_effect", [EffectSpec("seq", {"effects": [
            {"type": "pump", "params": {"power": 0, "toughness": 0, "keywords": ["first_strike"],
                                         "target_kind": "creature"}},
            {"type": "if_else", "params": {
                "condition": {"kind": "not", "condition": {
                    "kind": "has_keyword", "of": "previous_target", "keyword": "rampage"}},
                "then": [{"type": "pump", "params": {
                    "power": 0, "toughness": 0, "previous_subject": True,
                    "parametric_keywords": [{"name": "rampage", "n": 2}]}}],
            }},
        ]})]),
    ]


register("Rapid Fire", _rapid_fire)
