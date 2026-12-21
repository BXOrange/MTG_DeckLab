from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _malboro() -> list[AbilitySpec]:
    """Bad Breath — When this creature enters, each opponent discards a card, loses 2 life, and exiles the top three cards of their library.
    Swampcycling {2}

    — Swampcycling is a keyword. The three verbs are the parser's own per-opponent effects joined in printed order
    (RULE 608.2c): `discard` and `lose_life` over ``each_opponent`` and `exile_top_of_library` for each opponent.
    """
    return [
        AbilitySpec("triggered", [
            EffectSpec("discard", {"count": 1, "scope": "each_opponent"}),
            EffectSpec("lose_life", {"amount": 2, "selector": "each_opponent"}),
            EffectSpec("exile_top_of_library", {
                "face_down": False, "player_selector": "each_opponent", "count": 3, "position": "top",
            }),
        ], trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
    ]


register("Malboro", _malboro)
