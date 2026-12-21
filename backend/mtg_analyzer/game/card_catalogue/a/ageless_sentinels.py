from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _ageless_sentinels() -> list[AbilitySpec]:
    """Defender (This creature can't attack.)
    Flying
    When this creature blocks, it becomes a Bird Giant, and it loses defender. (It's no longer a Wall. This effect
    lasts indefinitely.)

    RULE 205.1a / 611.2a: the creature type is replaced (`set_creature_types`, layer 4) and defender removed
    (layer 6), both with no stated duration.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("grant_until", {
                "duration": "rest_of_game", "target_kind": None,
                "static": {"type": "type_change", "params": {"set_creature_types": ["Bird", "Giant"], "affects": "self"}},
                "extra_statics": [
                    {"type": "remove_keyword", "params": {"keywords": ["defender"], "affects": "self"}},
                ],
            })],
            trigger={"event": EventType.BLOCKS, "condition": {"subject": "self"}},
        ),
    ]


register("Ageless Sentinels", _ageless_sentinels)
