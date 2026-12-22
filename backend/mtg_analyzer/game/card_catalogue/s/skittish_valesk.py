from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _skittish_valesk() -> list[AbilitySpec]:
    """At the beginning of your upkeep, flip a coin. If you lose the flip, turn this creature face down.
    Morph {5}{R}

    — MEC-196. Mana Crypt's upkeep `coin_flip` whose lose branch is the new in-place `turn_face_down` on the source
    (RULE 708.2a: it becomes a face-down 2/2; it stays face down until its morph cost is paid, RULE 702.37e). Morph is
    a keyword the binder docks from the card text.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("coin_flip", {"lose_effects": [{"type": "turn_face_down", "params": {}}]})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
        ),
    ]


register("Skittish Valesk", _skittish_valesk)
