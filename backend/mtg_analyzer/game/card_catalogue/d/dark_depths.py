from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _dark_depths() -> list[AbilitySpec]:
    """Dark Depths enters with ten ice counters on it.
    {3}: Remove an ice counter from Dark Depths.
    When Dark Depths has no ice counters on it, sacrifice it. If you do, create Marit Lage, a legendary 20/20 black Avatar creature token with flying and indestructible.

    — PAR-336. The enters-with line and the activation are the parser's. The last line is a RULE 603.8 state trigger
    (``STATE_CHECK`` over a `source_counters` condition with ``max: 0``), the same shape Bloodletter uses; its body is
    the parser's own claim for "sacrifice it. If you do, create <token>" (`seq` with ``if_you_do_from``, RULE 608.2c),
    so the token comes only if the sacrifice happened.
    """
    return [
        AbilitySpec(
            "activated", [EffectSpec("remove_counters", {"self_only": True, "kind": "ice", "count": 1})],
            cost={"text": "{3}"}, raw_text="{3}: remove an ice counter from ~.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("seq", {
                "if_you_do_from": 1,
                "effects": [
                    {"type": "sacrifice_self", "params": {"require_source_incarnation": True}},
                    {"type": "create_token", "params": {
                        "count": 1, "power": 20, "toughness": 20, "colors": ["B"], "subtypes": ["Avatar"],
                        "keywords": ["flying", "indestructible"], "token_name": "Marit Lage", "legendary": True}},
                ],
            })],
            trigger={"event": EventType.STATE_CHECK,
                     "state_condition": {"kind": "source_counters", "counter": "ice", "max": 0}},
            raw_text="when ~ has no ice counters on it, sacrifice it. if you do, create marit lage, a legendary 20/20 "
                     "black avatar creature token with flying and indestructible.",
        ),
    ]


register("Dark Depths", _dark_depths)
