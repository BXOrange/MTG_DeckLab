from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _venarian_gold() -> list[AbilitySpec]:
    """Enchant creature
    When this Aura enters, tap enchanted creature and put X sleep counters on it.
    Enchanted creature doesn't untap during its controller's untap step if it has a sleep counter on it.
    At the beginning of the upkeep of enchanted creature's controller, remove a sleep counter from that creature.

    PAR-342. The ETB is the parser's own claim. The static is `no_untap` over the host gated by the host holding a
    sleep counter (`source_counters` of the attached object, RULE 122.1); the upkeep trigger uses the
    ``attached_permanent`` phase relation (the host's *current* controller's upkeep) and removes one sleep counter
    from the host (RULE 303.4m, no target). Counters stay on the original creature if the Aura moves (official ruling),
    since they are the host's own.
    """
    return [
        AbilitySpec("triggered", [
            EffectSpec("tap", {"target_kind": "attached_permanent", "untap": False}),
            EffectSpec("add_counters", {"count": "x", "kind": "sleep", "previous_subject": True}),
        ], trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
        AbilitySpec("static", [EffectSpec("no_untap", {
            "affects": "attached_permanent",
            "active_if": {"kind": "source_counters", "of": "attached", "counter": "sleep", "min": 1},
        })]),
        AbilitySpec("triggered", [
            EffectSpec("remove_counters", {"target_kind": "attached_permanent", "kind": "sleep", "count": 1}),
        ], trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "attached_permanent"}),
    ]


register("Venarian Gold", _venarian_gold)
