from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _sword_of_war_and_peace() -> list[AbilitySpec]:
    """Equipped creature gets +2/+2 and has protection from red and from white.
    Whenever equipped creature deals combat damage to a player, this Equipment deals damage to that player equal to the
    number of cards in their hand and you gain 1 life for each card in your hand.
    Equip {2}

    RULE 702.6 equip and the static half are the parser's own claim. The trigger is the claimed `bind` pair with its
    "that player" referent re-pointed from ``event_player`` (the event's contributing controller, which the gate refuses
    for a DAMAGE event) to the DAMAGE event's recipient: ``damaged_player`` for the hand count and `damage`'s
    ``event_damaged_player`` selector for the recipient (RULE 120.3 / 603.7c). The Equipment is the damage source.
    """
    return [
        AbilitySpec(
            "static",
            [
                EffectSpec("anthem", {"power": 2, "toughness": 2, "affects": "attached_permanent"}),
                EffectSpec("grant_protection_static", {"affects": "attached_permanent", "protections": ["red", "white"]}),
            ],
        ),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("bind", {"name": "n", "amount": {
                    "kind": "count_selector", "selector": {"zone": "hand", "of": "you"}, "of": "damaged_player",
                }, "effects": [{"type": "damage", "params": {"amount": "$n", "selector": "event_damaged_player"}}]}),
                EffectSpec("bind", {"name": "n", "amount": {
                    "kind": "count_selector", "selector": {"zone": "hand", "of": "you"},
                }, "effects": [{"type": "gain_life", "params": {"amount": "$n"}}]}),
            ],
            trigger={
                "event": EventType.DAMAGE, "condition": {"subject": "attached_permanent"},
                "filter": {"combat": True, "is_player": True},
            },
        ),
    ]


register("Sword of War and Peace", _sword_of_war_and_peace)
