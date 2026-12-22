from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _mischievous_quanar() -> list[AbilitySpec]:
    """{3}{U}{U}: Turn this creature face down.
    Morph {1}{U}{U}
    When this creature is turned face up, copy target instant or sorcery spell. You may choose new targets for that copy.

    — MEC-196. The activated ability is the in-place `turn_face_down` on the source (no target); the trigger is
    Reiterate's `copy_spell` on a self `TURNED_FACE_UP` trigger with the new targets chosen by its controller.
    Turning face up is a special action, so it can be done in response to a split-second spell (ruling).
    """
    return [
        AbilitySpec(
            "activated", [EffectSpec("turn_face_down", {})], cost={"mana": "{3}{U}{U}"},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("copy_spell", {"card_types": ["instant", "sorcery"], "choose_new_targets": True})],
            trigger={"event": EventType.TURNED_FACE_UP, "condition": {"subject": "self"}},
        ),
    ]


register("Mischievous Quanar", _mischievous_quanar)
