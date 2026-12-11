from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _parallel_thoughts() -> list[AbilitySpec]:
    """When this enchantment enters, search your library for seven cards, exile them in a face-down pile, and shuffle that
    pile. Then shuffle your library.
    If you would draw a card, you may instead put the top card of the pile you exiled into your hand.

    Rulings: fewer than seven cards in the library exiles them all; the top card may be taken even from an empty pile (a
    skipped draw). The shuffled pile's top card is a uniformly random card of the linked pile (PAR-330)."""
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("search", {"criteria": "", "destination": "exile_face_down", "count": 7,
                                   "track_exiled_with": True})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "replacement",
            [EffectSpec("draw_instead", {"optional": True, "effects": [
                {"type": "linked_exile_move", "params": {"destination": "hand", "position": "random"}}]})],
        ),
    ]


register("Parallel Thoughts", _parallel_thoughts)
