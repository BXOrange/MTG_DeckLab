from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _rankle_master_of_pranks() -> list[AbilitySpec]:
    """Flying, haste
    Whenever Rankle deals combat damage to a player, choose any number —
    • Each player discards a card.
    • Each player loses 1 life and draws a card.
    • Each player sacrifices a creature of their choice.

    Flying and haste are printed keywords. The trigger is Glissa Sunslayer's combat-damage-to-a-player head over a modal
    block. RULE 700.2 "any number" (zero included) is "one or more" on an `optional` ability: declining the trigger is
    choosing no mode. The three modes are the parser's own readings of each sentence (``each_player`` scopes).
    """
    return [
        AbilitySpec(
            "triggered", [],
            trigger={
                "event": EventType.DAMAGE, "condition": {"subject": "self"},
                "filter": {"combat": True, "is_player": True},
            },
            modes={
                "choose": 1, "at_least": True,
                "options": [
                    [EffectSpec("discard", {"count": 1, "scope": "each_player"})],
                    [EffectSpec("lose_life", {"amount": 1, "selector": "each_player"}),
                     EffectSpec("draw", {"count": 1, "selector": "each_player"})],
                    [EffectSpec("sacrifice", {"selector": "each_player", "what": "creature", "count": 1})],
                ],
                "descriptions": [
                    "Jeder Spieler wirft eine Karte ab.",
                    "Jeder Spieler verliert 1 Leben und zieht eine Karte.",
                    "Jeder Spieler opfert eine Kreatur seiner Wahl.",
                ],
            },
            optional=True,
        ),
    ]


register("Rankle, Master of Pranks", _rankle_master_of_pranks)
