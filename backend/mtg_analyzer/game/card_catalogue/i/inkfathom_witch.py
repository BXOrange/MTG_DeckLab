from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _inkfathom_witch() -> list[AbilitySpec]:
    """Fear
    {2}{U}{B}: Each unblocked creature has base power and toughness 4/1 until end of turn.

    PAR-342. Fear is the keyword. The activation locks the group of attacking creatures that are unblocked as it resolves
    (RULE 611.2c, ``lock_group``; "unblocked" is RULE 506.4 / 509.1h) and sets their base power and toughness to 4/1 as a
    layer-7b `pt_set` until end of turn (RULE 613.4b). Any creature, whoever controls it, is affected.
    """
    return [
        AbilitySpec("activated", [EffectSpec("grant_until", {
            "duration": "end_of_turn", "target_kind": None, "lock_group": True,
            "static": {"type": "pt_set", "params": {
                "power": 4, "toughness": 1,
                "affects": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "unblocked": True}}}},
        })], cost={"mana": "{2}{U}{B}"}),
    ]


register("Inkfathom Witch", _inkfathom_witch)
