from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


#: The "to solve" condition (RULE 719.2): it is checked as the end step begins and again on resolution (official ruling
#: 2024-02-02), hence both the trigger gate and the effect condition.
_TOTAL_POWER_EIGHT = {"kind": "control_count", "selector": "total_power_creatures_you_control", "min": 8}


def _case_of_the_trampled_garden() -> list[AbilitySpec]:
    """When this Case enters, distribute two +1/+1 counters among one or two target creatures you control.
    To solve — Creatures you control have total power 8 or greater. (If unsolved, solve at the beginning of your end step.)
    Solved — Whenever you attack, put a +1/+1 counter on target attacking creature. It gains trample until end of turn.

    PAR-342. The enters and Solved abilities are the parser's own readings. "To solve" is the Case idiom (RULE 719.2): a
    `become_solved` trigger at your end step gated on the ``total_power_creatures_you_control`` count reaching 8, checked
    as the step begins and again on resolution (RULE 603.4).
    """
    return [
        AbilitySpec("triggered", [EffectSpec("add_counters", {
            "count": 2, "kind": "+1/+1", "target_kind": "creature_you_control", "divided": True, "division_required": True,
            "target_count": 1, "target_count_max": 2})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
        AbilitySpec("triggered", [EffectSpec("become_solved", {}, condition=_TOTAL_POWER_EIGHT)],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "end"}, "phase_relation": "you",
                     "active_if": _TOTAL_POWER_EIGHT}),
        AbilitySpec("triggered", [
            EffectSpec("add_counters", {"count": 1, "kind": "+1/+1", "target_kind": "creature", "creature_filter": {"attacking": True}}),
            EffectSpec("pump", {"keywords": ["trample"], "previous_subject": True}),
        ], trigger={"event": EventType.ATTACKERS_DECLARED, "condition": {"subject": "you"},
                    "attackers_declared": {"filter": {"card_type": "creature"}, "min": 1},
                    "active_if": {"kind": "source_solved"}}),
    ]


register('Case of the Trampled Garden', _case_of_the_trampled_garden)
