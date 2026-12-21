from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _elder_land_wurm() -> list[AbilitySpec]:
    """Defender, trample
    When this creature blocks, it loses defender.

    RULE 611.2a / 613.1f: a one-shot effect that removes defender from the Wurm with no stated duration, so it lasts
    indefinitely (``rest_of_game``); the keywords themselves are the printed ones.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("grant_until", {
                "duration": "rest_of_game", "target_kind": None,
                "static": {"type": "remove_keyword", "params": {"keywords": ["defender"], "affects": "self"}},
            })],
            trigger={"event": EventType.BLOCKS, "condition": {"subject": "self"}},
        ),
    ]


register("Elder Land Wurm", _elder_land_wurm)
