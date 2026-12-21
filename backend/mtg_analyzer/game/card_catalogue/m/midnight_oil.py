from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _midnight_oil() -> list[AbilitySpec]:
    """This enchantment enters with seven hour counters on it.
    At the beginning of your draw step, draw an additional card and remove two hour counters from this enchantment.
    Your maximum hand size is equal to the number of hour counters on this enchantment.
    Whenever you discard a card, you lose 1 life.

    The entry counters are read from the printed text by `card_registry.entry_counters`. The hand size is a
    `hand_size_set` (RULE 402.2) whose number is the source's live hour-counter count (``counter_kind``).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("draw", {"count": 1}),
             EffectSpec("remove_counters", {"self_only": True, "kind": "hour", "count": 2})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "draw"}, "phase_relation": "you"},
        ),
        AbilitySpec("static", [EffectSpec("hand_size_set", {"affects": "you", "counter_kind": "hour"})]),
        AbilitySpec(
            "triggered",
            [EffectSpec("lose_life", {"amount": 1})],
            trigger={"event": EventType.DISCARD_CARD, "condition": {"subject": "you"}},
        ),
    ]


register("Midnight Oil", _midnight_oil)
