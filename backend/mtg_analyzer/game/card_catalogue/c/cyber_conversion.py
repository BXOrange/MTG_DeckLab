from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _cyber_conversion() -> list[AbilitySpec]:
    """Turn target creature face down. It's a 2/2 Cyberman artifact creature.

    — MEC-196. The effect lists characteristics for the face-down permanent (RULE 708.2), so the synthetic face
    carries Artifact and the Cyberman subtype; turning it face up drops them with the rest of the face-down face
    (official ruling: the effect making it a Cyberman ends). No name and no colour, as for every face-down object.
    A double-faced permanent can't be turned face down (ruling), enforced by the engine primitive.
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("turn_face_down", {
            "target_kind": "creature", "add_types": ["Artifact"], "add_subtypes": ["Cyberman"],
        })]),
    ]


register("Cyber Conversion", _cyber_conversion)
