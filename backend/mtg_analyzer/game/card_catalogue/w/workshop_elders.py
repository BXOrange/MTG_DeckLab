from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _workshop_elders() -> list[AbilitySpec]:
    """Artifact creatures you control have flying.
    At the beginning of combat on your turn, you may have target noncreature artifact you control become a 0/0 artifact
    creature. If you do, put four +1/+1 counters on it.

    PAR-342. The static is the parser's claim. The trigger announces the target at the beginning of combat; the "you may"
    is the trigger's ``optional`` (asked as it resolves), and "if you do" is the rest of the same optional body. The
    artifact becomes a creature for the rest of the game (official ruling: it does not wear off at cleanup) through
    a layer-4 `type_change` with base 0/0 (RULE 613.4b, 205.1b: still an artifact), then gets four +1/+1 counters.
    """
    return [
        AbilitySpec("static", [EffectSpec("grant_keyword", {
            "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type_all": ["creature", "artifact"]}},
            "keywords": ["flying"]})]),
        AbilitySpec("triggered", [
            EffectSpec("grant_until", {
                "duration": "rest_of_game", "target_kind": "noncreature_artifact_you_control",
                "static": {"type": "type_change", "params": {"add_types": ["creature"], "power": 0, "toughness": 0}}}),
            EffectSpec("add_counters", {"count": 4, "kind": "+1/+1", "previous_subject": True}),
        ], trigger={"event": "STEP_BEGIN", "filter": {"step": "begin_combat"}, "phase_relation": "you"}, optional=True),
    ]


register("Workshop Elders", _workshop_elders)
