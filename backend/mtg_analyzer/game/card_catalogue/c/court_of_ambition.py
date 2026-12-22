
from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


#: The printed numbers: base "loses 3 life unless they discard a card", monarch "loses 6 life unless they discard 2 cards".
BASE_LIFE, BASE_DISCARD = 3, 1
MONARCH_LIFE, MONARCH_DISCARD = 6, 2


def _court_of_ambition() -> list[AbilitySpec]:
    """When this enchantment enters, you become the monarch.\nAt the beginning of your upkeep, each opponent loses 3 life unless they discard a card. If you're the monarch, instead each opponent loses 6 life unless they discard two cards.

    PAR-353. RULE 726.1: "if you're the monarch" is read when the trigger resolves (``is_monarch`` on an ``if_else``,
    RULE 608.2c "instead" = the replacing branch); each opponent decides to discard (`discard_or_lose_life`, the
    pay-or-lose prompt Professor Onyx's -8 uses, one round).
    """
    return [
        AbilitySpec(
            'triggered',
            [EffectSpec('become_monarch', {})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {'subject': 'self'}},
            raw_text='when ~ enters, you become the monarch.',
        ),
        AbilitySpec(
            'triggered',
            [EffectSpec('if_else', {
                "condition": {"kind": "is_monarch"},
                "then": [{"type": "discard_or_lose_life", "params": {
                    "count": MONARCH_DISCARD, "amount": MONARCH_LIFE, "times": 1, "selector": "each_opponent"}}],
                "else": [{"type": "discard_or_lose_life", "params": {
                    "count": BASE_DISCARD, "amount": BASE_LIFE, "times": 1, "selector": "each_opponent"}}],
            })],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
            raw_text="at the beginning of your upkeep, each opponent loses 3 life unless they discard a card. "
                     "if you're the monarch, instead each opponent loses 6 life unless they discard 2 cards.",
        ),
    ]


register('Court of Ambition', _court_of_ambition)
