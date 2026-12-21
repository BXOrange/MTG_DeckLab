from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _olinda_the_oblivious() -> list[AbilitySpec]:
    """Whenever Olinda enters or attacks, for each opponent, put an odor counter on up to one target creature that player controls without an odor counter on it. Each of those creatures has "At the beginning of your upkeep, you lose 2 life" for as long as it has an odor counter on it. (They continue to smell after Olinda has left the battlefield.)

    PAR-342. Two triggers (enters, attacks) share one body. The counters go on up to one creature per opponent
    (``target_count_selector="opponents"``, RULE 115.1/601.2c) lacking an odor counter; the grant is a floating
    layer-6 triggered ability on those same creatures (``previous_subject``) bounded per creature by RULE 611.2b's
    ``for_as_long_as`` over the creature's own odor counters, so it outlives Olinda. The granted trigger's "your" is
    the creature's controller (`phase_relation`).
    """
    def body() -> list[EffectSpec]:
        return [
            EffectSpec("add_counters", {
                "kind": "odor", "count": 1, "target_kind": "creature_you_dont_control",
                "target_count_selector": "opponents", "creature_filter": {"without_counter_kind": "odor"},
            }),
            EffectSpec("grant_until", {
                "static": {"type": "grant_triggered_ability", "params": {
                    "trigger_event": "STEP_BEGIN", "filter": {"step": "upkeep"}, "phase_relation": "you",
                    "grant_effects": [{"type": "lose_life", "params": {"amount": 2}}]}},
                "previous_subject": True, "target_kind": None, "duration": "end_of_turn",
                "condition": {"kind": "source_counters", "counter": "odor", "min": 1, "of": "affected"},
            }),
        ]

    return [
        AbilitySpec("triggered", body(),
                    trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
        AbilitySpec("triggered", body(),
                    trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}}),
    ]


register("Olinda the Oblivious", _olinda_the_oblivious)
