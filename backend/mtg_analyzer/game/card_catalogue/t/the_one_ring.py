from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _the_one_ring() -> list[AbilitySpec]:
    """Indestructible
    When The One Ring enters, if you cast it, you gain protection from
    everything until your next turn.
    At the beginning of your upkeep, you lose 1 life for each burden
    counter on The One Ring.
    {T}: Put a burden counter on The One Ring, then draw a card for each
    burden counter on The One Ring.

    MEC-193: the ETB is the intervening-if "if you cast it" trigger (`was_cast`, as Lutri) granting
    `grant_player_protection_from_everything` (RULE 702.16e) until the controller's next turn.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("grant_player_protection_from_everything", {})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"},
                     "active_if": {"kind": "flag", "flag": "was_cast"}},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("lose_life", {"amount_from_count_selector": "burden_counters_on_self"})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
        ),
        AbilitySpec(
            "activated",
            [
                EffectSpec("add_counters", {"kind": "burden", "amount": 1}),
                EffectSpec("draw", {"count_selector": "burden_counters_on_self"}),
            ],
            cost={"taps_self": True},
        ),
    ]


register("The One Ring", _the_one_ring)
