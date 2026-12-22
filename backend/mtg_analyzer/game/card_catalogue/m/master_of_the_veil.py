from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _master_of_the_veil() -> list[AbilitySpec]:
    """Morph {2}{U}
    When this creature is turned face up, you may turn target creature with a morph ability face down.

    — MEC-196. A self `TURNED_FACE_UP` trigger (Kheru Spellsnatcher's) whose optional body is the in-place
    `turn_face_down` on a target creature with the morph ability. It may target itself (ruling), which by then is
    face up again. Morph is a keyword.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("turn_face_down", {"target_kind": "creature", "creature_filter": {"keyword": "morph"}})],
            trigger={"event": EventType.TURNED_FACE_UP, "condition": {"subject": "self"}},
            optional=True,
        ),
    ]


register("Master of the Veil", _master_of_the_veil)
