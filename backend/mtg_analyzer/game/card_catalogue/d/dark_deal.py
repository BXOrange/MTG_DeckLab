from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _dark_deal() -> list[AbilitySpec]:
    """Each player discards all the cards in their hand, then draws that many cards minus one.

    -- PAR-336. A `for_each` over the players (APNAP, RULE 101.4) whose body `bind`s that player's hand size before
    the discard (RULE 701.8f, the wheel's own count) and draws it minus one, never below zero (RULE 121.1: a negative
    count draws nothing). The iterated player is the ``iteration`` referent and the target of both inner effects.
    """
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("for_each", {"over": {"players": "each_player"}, "effects": [
                {"type": "bind", "params": {
                    "name": "n",
                    "amount": {"kind": "resource", "resource": "hand_size", "of": "iteration"},
                    "effects": [
                        {"type": "discard", "params": {"target_kind": "player", "whole_hand": True}},
                        {"type": "draw", "params": {
                            "target_kind": "player",
                            "count": {"kind": "fixed", "amount": "$n", "minus": 1, "minimum": 0}}},
                    ],
                }},
            ]})],
        ),
    ]


register("Dark Deal", _dark_deal)
