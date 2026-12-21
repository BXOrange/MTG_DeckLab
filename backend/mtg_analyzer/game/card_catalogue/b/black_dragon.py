from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _black_dragon() -> list[AbilitySpec]:
    """Flying
    Acid Breath — When this creature enters, target creature an opponent controls gets -3/-3 until end of turn.

    PAR-342. Flying is the printed keyword; the enters trigger is a targeted `pump` (-3/-3) restricted to creatures an
    opponent controls.
    """
    return [
        AbilitySpec("triggered", [EffectSpec("pump", {"power": -3, "toughness": -3, "target_kind": "creature_you_dont_control"})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
    ]


register('Black Dragon', _black_dragon)
