from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The printed "ten": the maximum hand size it sets and the hand size its end-step trigger refills to.
TEN_RINGS_HAND_SIZE = 10


def _the_ten_rings() -> list[AbilitySpec]:
    """Your maximum hand size is ten.
    At the beginning of your end step, if you have fewer than ten cards in hand, draw cards equal to the difference.

    RULE 603.4: the "fewer than ten" is an intervening if, checked on trigger and again on resolution. RULE 402.1 / 514.1:
    the difference is read as the ability resolves (RULE 608.2h: the number of cards in the hand then), via the arithmetic
    count ``10 - hand size``, bound once so the draw is a single number."""
    return [
        AbilitySpec(
            "static",
            [EffectSpec("hand_size_set", {"affects": "you", "amount": TEN_RINGS_HAND_SIZE})],
            raw_text="your maximum hand size is 10.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("bind", {
                "name": "n",
                "amount": {"kind": "count_selector", "selector": {
                    "terms": [{"zone": "hand", "of": "you"}], "times": -1, "plus": TEN_RINGS_HAND_SIZE,
                }},
                "effects": [{"type": "draw", "params": {"count": "$n"}}],
            })],
            trigger={
                "event": EventType.STEP_BEGIN, "filter": {"step": "end"}, "phase_relation": "you",
                "active_if": {"kind": "cards_in_hand_at_most", "amount": TEN_RINGS_HAND_SIZE - 1},
            },
            raw_text="at the beginning of your end step, if you have fewer than 10 cards in hand, draw cards equal to the difference.",
        ),
    ]


register("The Ten Rings", _the_ten_rings)
