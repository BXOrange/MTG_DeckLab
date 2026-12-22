from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _quartzwood_crasher() -> list[AbilitySpec]:
    """Trample
    Whenever one or more creatures you control with trample deal combat damage to a player, create an X/X green Dinosaur Beast creature token with trample, where X is the amount of damage those creatures dealt to that player.

    PAR-353. Trample is the keyword. The trigger is the aggregate combat-damage batch head (RULE 510.2, 603.2c)
    narrowed per contributor to creatures with trample: the captured event's ``matching_amount`` is the damage only
    those creatures dealt to that player (the token's X, fixed when it triggers; official ruling 2020-04-17: the full
    damage of an unblocked tramper counts, and Crasher's own damage counts while it has trample).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "trample"}),
        AbilitySpec(
            "triggered",
            [EffectSpec("create_token", {
                "count": 1, "token_name": "Dinosaur Beast", "colors": ["G"], "subtypes": ["Dinosaur", "Beast"],
                "keywords": ["trample"],
                "pt_amount": {"kind": "trigger_event", "field": "matching_amount"},
            })],
            trigger={
                "event": "CREATURES_DEALT_COMBAT_DAMAGE_TO_PLAYER",
                "condition": {"subject": "group", "controller": "you", "other": False,
                              "filter": {"card_type": "creature", "keyword": "trample"}},
                "contributors": {"min": 1},
            },
        ),
    ]


register('Quartzwood Crasher', _quartzwood_crasher)
