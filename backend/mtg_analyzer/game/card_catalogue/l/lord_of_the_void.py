from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "exile the top seven cards".
_CARDS_EXILED = 7


def _lord_of_the_void() -> list[AbilitySpec]:
    """Flying
    Whenever this creature deals combat damage to a player, exile the top seven cards of that player's library, then put
    a creature card from among them onto the battlefield under your control.

    PAR-353 batch 7. Flying is the keyword catalogue's. The trigger exiles the damaged player's top seven cards
    (`exile_top_of_library`, ``player: damaged_player``; RULE 406 each card changes zones), then a mandatory
    `choose_objects` (ruling 2013-01-24: not optional) picks one creature card from exactly the cards that exile just
    moved (``pool_zone: exiled_this_way``, the hook added with this card) and puts it onto the battlefield under the
    controller's control (``zone_to_battlefield``, RULE 110.2). With one creature among them it is chosen without a
    prompt; the other exiled cards stay exiled.
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("exile_top_of_library", {"count": _CARDS_EXILED, "player": {"of": "damaged_player"}}),
                EffectSpec("choose_objects", {
                    "action": "zone_to_battlefield", "what": "creature", "count": 1, "pool_zone": "exiled_this_way",
                    "prompt": "Kreaturenkarte wählen"}),
            ],
            trigger={"event": EventType.DAMAGE, "condition": {"subject": "self"},
                     "filter": {"combat": True, "is_player": True}},
        ),
    ]


register("Lord of the Void", _lord_of_the_void)
