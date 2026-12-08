from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "fewer than seven cards in hand": the hand size the cast trigger tops up to.
_HAND_SIZE = 7


def _kozilek_the_great_distortion() -> list[AbilitySpec]:
    """When you cast this spell, if you have fewer than seven cards in hand, draw cards equal to the difference.
    Menace
    Discard a card with mana value X: Counter target spell with mana value X.

    Menace is the keyword catalogue's. The cast trigger is Kozilek, Butcher of Truth's own-spell `SPELL_CAST` head
    (RULE 603.2); its intervening "if" (RULE 603.4) is `cards_in_hand_at_most` six, and the count is the `abs_diff`
    between seven and the hand size (the spell already left the hand when it was cast). The counter ability is Knollspine
    Invocation's `discard_mana_value_x` cost (RULE 602.2b: X is announced as the discarded card's mana value, RULE
    202.3) over `counter`'s ``mana_value: "x"`` spell filter ("counter target spell with mana value X").
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("draw", {"count": {
                "kind": "abs_diff", "left": _HAND_SIZE,
                "right": {"kind": "count_selector", "selector": "cards_in_your_hand"},
            }}, condition={"kind": "cards_in_hand_at_most", "amount": _HAND_SIZE - 1})],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("counter", {"mana_value": "x"})],
            cost={"discard": 1, "discard_mana_value_x": True},
        ),
    ]


register("Kozilek, the Great Distortion", _kozilek_the_great_distortion)
