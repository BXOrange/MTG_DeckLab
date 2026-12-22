from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _wall_of_deceit() -> list[AbilitySpec]:
    """Defender
    {3}: Turn this creature face down.
    Morph {U}

    — MEC-196. The in-place `turn_face_down` on the source as an activated ability (Mischievous Quanar's shape);
    Defender and Morph are keywords.
    """
    return [
        AbilitySpec("activated", [EffectSpec("turn_face_down", {})], cost={"mana": "{3}"}),
    ]


register("Wall of Deceit", _wall_of_deceit)
