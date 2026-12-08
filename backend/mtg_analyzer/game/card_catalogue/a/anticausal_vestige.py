from __future__ import annotations

from ....models.cards.card_query import PERMANENT_CARD_TYPES
from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _anticausal_vestige() -> list[AbilitySpec]:
    """When this creature leaves the battlefield, draw a card, then you may put a permanent card with mana value less than or equal to the number of lands you control from your hand onto the battlefield tapped.
    Warp {4} (You may cast this card from your hand for its warp cost. Exile this creature at the beginning of the next end step, then you may cast it from exile on a later turn.)

    Warp is the keyword catalogue's. The pick is Zimone's `put_from_hand_onto_battlefield` (``tapped``) over permanent cards,
    its mana value capped by the live ``lands_you_control`` count (``max_mana_value_selector``, read as the pick opens
    after the draw, RULE 608.2c).
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("draw", {"count": 1}),
                EffectSpec("put_from_hand_onto_battlefield", {
                    "criteria": {"type": sorted(PERMANENT_CARD_TYPES)},  # RULE 110.4: a permanent card
                    "count": 1, "tapped": True,
                    "max_mana_value_selector": "lands_you_control",
                }),
            ],
            trigger={"event": EventType.LEAVES_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Anticausal Vestige", _anticausal_vestige)
