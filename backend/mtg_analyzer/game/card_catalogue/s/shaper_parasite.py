from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _shaper_parasite() -> list[AbilitySpec]:
    """Morph {2}{U}
    When this creature is turned face up, target creature gets +2/-2 or -2/+2 until end of turn.

    PAR-342. A TURNED_FACE_UP self trigger on one target. The +2/-2 versus -2/+2 pick is made as the ability resolves
    (official ruling), so it is a resolution-time yes/no `optional` (accept = +2/-2, decline = -2/+2) over the
    ability's own target rather than an announcement-time mode.
    """
    return [
        AbilitySpec("triggered", [EffectSpec("optional", {
            "prompt": "+2/-2 (ja) oder -2/+2 (nein)?",
            "effects": [{"type": "pump", "params": {"power": 2, "toughness": -2, "target_kind": "creature"}}],
            "else_effects": [{"type": "pump", "params": {"power": -2, "toughness": 2, "target_kind": "creature"}}],
        })], trigger={"event": EventType.TURNED_FACE_UP, "condition": {"subject": "self"}}),
    ]


register("Shaper Parasite", _shaper_parasite)
