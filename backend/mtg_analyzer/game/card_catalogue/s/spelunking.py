from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _spelunking() -> list[AbilitySpec]:
    """When this enchantment enters, draw a card, then you may put a land card from your hand onto the battlefield. If
    you put a Cave onto the battlefield this way, you gain 4 life.
    Lands you control enter untapped.

    -- PAR-336. The draw and the optional land drop are the parser's own claim (`put_from_hand_onto_battlefield`); the
    life rides on that placement as a `placed_effects` rider whose condition reads the card actually placed
    (RULE 608.2c: "this way" is that one placement; Siren's Ruse's ``previous_target_has_subtype`` idiom). The static
    is Horizon Explorer's `lands_enter_untapped` (RULE 614.1c replacement of the tapped entry).
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("draw", {"count": 1}),
                EffectSpec("put_from_hand_onto_battlefield", {
                    "criteria": {"type": "land"}, "count": 1,
                    "placed_effects": [{
                        "type": "gain_life", "params": {"amount": 4},
                        "condition": {"previous_target_has_subtype": "Cave"},
                    }],
                }),
            ],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec("static", [EffectSpec("lands_enter_untapped", {})]),
    ]


register("Spelunking", _spelunking)
