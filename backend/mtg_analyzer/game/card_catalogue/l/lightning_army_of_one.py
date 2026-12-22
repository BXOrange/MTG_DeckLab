from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _lightning_army_of_one() -> list[AbilitySpec]:
    """First strike, trample, lifelink
    Stagger — Whenever Lightning deals combat damage to a player, until your next turn, if a source would deal damage to that player or a permanent that player controls, it deals double that damage instead.

    PAR-353 batch 1. The three keywords are the keyword catalogue's. The trigger is a self combat-damage-to-player
    `DAMAGE` head; its body parks the `double_damage` replacement (RULE 614.1 / 616) on the controller until their next
    turn begins (RULE 611.2b, ``until_your_next_turn``) and scopes it to the damaged player and the permanents that player
    controls (``recipient_from_trigger``: the player is fixed as the trigger resolves, RULE 611.2c), for every source
    (any controller's, no source filter).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("damage_replacement_this_turn", {
                "replacement": "double_damage", "params": {},
                "until_your_next_turn": True, "recipient_from_trigger": True,
            })],
            trigger={"event": EventType.DAMAGE, "condition": {"subject": "self"},
                     "filter": {"combat": True, "is_player": True}},
        ),
    ]


register("Lightning, Army of One", _lightning_army_of_one)
