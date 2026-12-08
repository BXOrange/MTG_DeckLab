from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "you gain 3 life".
_LIFE_GAINED = 3


def _most(selector: str) -> dict:
    """"that player has more <selector> than each other player", about the player this creature just hit."""
    return {"kind": "player_has_most", "of": "damaged_player", "selector": selector}


def _battle_angels_of_tyr() -> list[AbilitySpec]:
    """Flying, myriad
    Whenever this creature deals combat damage to a player, draw a card if that player has more cards in hand than each
    other player. Then you create a Treasure token if that player controls more lands than each other player. Then you
    gain 3 life if that player has more life than each other player.

    Flying and myriad are the keyword catalogue's. The trigger is the combat-damage-to-a-player head (Rankle's); each
    "if that player has more ... than each other player" is the `player_has_most` effect condition (RULE 107.1: a
    strict comparison of one count, each read from its own player's side) over the ``damaged_player`` referent the
    DAMAGE event names, checked as that sentence resolves (RULE 608.2c), so a life or land change from an earlier
    sentence is seen.
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("draw", {"count": 1}, condition=_most("cards_in_your_hand")),
                EffectSpec("create_token", {"token_name": "Treasure"}, condition=_most("lands_you_control")),
                EffectSpec("gain_life", {"amount": _LIFE_GAINED}, condition=_most("your_life_total")),
            ],
            trigger={
                "event": EventType.DAMAGE, "condition": {"subject": "self"},
                "filter": {"combat": True, "is_player": True},
            },
        ),
    ]


register("Battle Angels of Tyr", _battle_angels_of_tyr)
