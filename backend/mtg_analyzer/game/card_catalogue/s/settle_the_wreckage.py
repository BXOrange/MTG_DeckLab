from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _settle_the_wreckage() -> list[AbilitySpec]:
    """Exile all attacking creatures target player controls. That player may search their library for that many basic land
    cards, put those cards onto the battlefield tapped, then shuffle.

    RULE 115.1 / 701.13: the spell targets only the player (hexproof creatures are exiled all the same); an `exile`
    over the attacking-creature group scoped to that player (``group_player``), then a `bind` measuring
    ``objects_exiled_this_way`` (RULE 608.2: tokens and uncommanded exiles count by what the instruction attempted)
    into a `search` that the *targeted player* performs and answers (RULE 701.19a, ``target_searches``), "up to" that many
    (the search is optional, so fewer is allowed).
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("seq", {"effects": [
            {"type": "exile", "params": {
                "group": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "attacking": True}},
                "group_player": "player",
            }},
            {"type": "bind", "params": {
                "name": "n",
                "amount": {"kind": "this_way", "tally": "objects_exiled_this_way"},
                "effects": [{"type": "search", "params": {
                    "criteria": {"basic": True}, "destination": "battlefield_tapped", "count": "$n",
                    "player_from_target": True, "target_searches": True, "optional": True,
                }}],
            }},
        ]})]),
    ]


register("Settle the Wreckage", _settle_the_wreckage)
