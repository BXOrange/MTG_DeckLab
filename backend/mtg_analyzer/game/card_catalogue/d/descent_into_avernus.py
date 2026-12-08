from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _descent_into_avernus() -> list[AbilitySpec]:
    """At the beginning of your upkeep, put two descent counters on this enchantment. Then each player creates X
    Treasure tokens and this enchantment deals X damage to each player, where X is the number of descent counters on
    this enchantment.

    -- PAR-336. The counter step and the damage are the parser's own claims for each half; the parser does not join
    "each player creates X tokens" to a "where X" tail, so both halves share one `bind` of X (RULE 107.3: X is read
    once, after the counters, as the trigger resolves) over `create_token` with ``creators: each_player`` and the
    damage to each player.
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("add_counters", {"count": 2, "kind": "descent"}),
                EffectSpec("bind", {
                    "name": "n", "amount": {"kind": "counters", "counter": "descent", "of": "source"},
                    "effects": [
                        {"type": "create_token", "params": {"count": "$n", "token_name": "Treasure", "creators": "each_player"}},
                        {"type": "damage", "params": {"amount": "$n", "selector": "each_player"}},
                    ],
                }),
            ],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
        ),
    ]


register("Descent into Avernus", _descent_into_avernus)
