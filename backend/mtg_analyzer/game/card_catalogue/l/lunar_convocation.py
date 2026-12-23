from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Pay 2 life" cost of the draw ability is part of the cost text; the Bat token is a 1/1.
BAT_COUNT = 1


def _lunar_convocation() -> list[AbilitySpec]:
    """At the beginning of your end step, if you gained life this turn, each opponent loses 1 life.
    At the beginning of your end step, if you gained and lost life this turn, create a 1/1 black Bat creature token with flying.
    {1}{B}, Pay 2 life: Draw a card.

    PAR-353 batch 6. The first and third abilities are the parser's own claims. The second is an intervening-if (RULE
    603.4: checked when the end step begins and again on resolution) over both turn-scoped life facts: ``gained_life_this
    _turn`` and ``life_lost_this_turn`` (scope you, at least 1), RULE 119.3 / 119.2 events. Paying life for the third
    ability counts as losing life, so it can itself enable the Bat.
    """
    gained_and_lost = {"kind": "all", "conditions": [
        {"kind": "gained_life_this_turn"},
        # The closed vocabulary admits the scope word "you" under a ``condition`` slot but not directly under an ``all``
        # list, so the second fact sits under a double negation (identical truth value).
        {"kind": "not", "condition": {"kind": "not", "condition": {"kind": "life_lost_this_turn", "scope": "you", "min": 1}}},
    ]}
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("lose_life", {"amount": 1, "selector": "each_opponent"}, condition={"kind": "gained_life_this_turn"})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "end"}, "phase_relation": "you",
                     "active_if": {"kind": "gained_life_this_turn"}},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("create_token", {
                "count": BAT_COUNT, "power": 1, "toughness": 1, "colors": ["B"], "subtypes": ["Bat"],
                "token_name": "Bat", "keywords": ["flying"],
            }, condition=gained_and_lost)],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "end"}, "phase_relation": "you",
                     "active_if": gained_and_lost},
        ),
        AbilitySpec("activated", [EffectSpec("draw", {"count": 1})], cost={"text": "{1}{B}, Pay 2 life"}),
    ]


register("Lunar Convocation", _lunar_convocation)
