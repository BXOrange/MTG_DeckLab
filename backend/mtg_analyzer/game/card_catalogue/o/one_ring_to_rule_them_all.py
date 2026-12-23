from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _one_ring_to_rule_them_all() -> list[AbilitySpec]:
    """(As this Saga enters and after your draw step, add a lore counter. Sacrifice after III.)
    I — The Ring tempts you, then each player mills cards equal to your Ring-bearer's power.
    II — Destroy all nonlegendary creatures.
    III — Each opponent loses 1 life for each creature card in that player's graveyard.

    PAR-353 batch 6. Chapters II and III are the parser's own claims, reproduced. Chapter I is a `seq`: the Ring tempts
    you (RULE 701.54, which may choose a new Ring-bearer), then ``mill`` of the new ``ring_bearer_power`` count selector,
    measured once after the temptation (RULE 608.2c, sequential instructions) and read for every player alike -- "your
    Ring-bearer's power", never each player's own.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("seq", {"effects": [
                {"type": "the_ring_tempts_you", "params": {}},
                {"type": "bind", "params": {
                    "name": "n", "amount": {"kind": "count_selector", "selector": "ring_bearer_power"},
                    "effects": [{"type": "mill", "params": {"count": "$n", "selector": "each_player"}}],
                }},
            ]})],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [1]},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("destroy", {"group": {"zone": "battlefield", "of": "any", "filter": {"nonlegendary": True, "card_type": "creature"}}})],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [2]},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("for_each", {"over": {"players": "each_opponent"}, "effects": [{"type": "bind", "params": {
                "name": "n",
                "amount": {"kind": "count_selector", "selector": {"zone": "graveyard", "of": "you", "filter": {"card_type": "creature"}}, "of": "target"},
                "effects": [{"type": "lose_life", "params": {"amount": "$n", "target_kind": {"pools": [{"object": "player", "zone": None, "honours": ["active_player"]}]}}}],
            }}]})],
            trigger={"event": EventType.SAGA_CHAPTER, "chapter": [3]},
        ),
    ]


register("One Ring to Rule Them All", _one_ring_to_rule_them_all)
