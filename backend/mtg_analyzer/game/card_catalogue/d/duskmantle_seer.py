from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _duskmantle_seer() -> list[AbilitySpec]:
    """Flying
    At the beginning of your upkeep, each player reveals the top card of their library, loses life equal to that
    card's mana value, then puts it into their hand.

    PAR-342. A `for_each` over every player (APNAP, RULE 101.4): each item is the body's target, so `reveal_top`
    and `put_revealed_card` ``whose="target"`` act on *that* player's library (RULE 701.20), the revealed card's mana
    value is bound and that player loses that much life, then the card goes to hand (RULE 121.4, not a draw).
    """
    return [
        AbilitySpec("triggered", [EffectSpec("for_each", {
            "over": {"players": "each_player"}, "effects": [
                {"type": "reveal_top", "params": {"whose": "target"}},
                {"type": "bind", "condition": {"kind": "mana_value", "of": "revealed", "min": 0}, "params": {
                    "name": "mv",
                    "amount": {"kind": "characteristic", "of": "revealed", "characteristic": "mana_value"},
                    "effects": [
                        {"type": "lose_life", "params": {"amount": "$mv", "player": {"of": "target"}}},
                        {"type": "put_revealed_card", "params": {"destination": "hand", "whose": "target"}},
                    ]}},
            ]})],
            trigger={"event": "STEP_BEGIN", "filter": {"step": "upkeep"}, "phase_relation": "you"}),
    ]


register("Duskmantle Seer", _duskmantle_seer)
