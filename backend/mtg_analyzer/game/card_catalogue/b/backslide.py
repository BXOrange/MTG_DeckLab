from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _backslide() -> list[AbilitySpec]:
    """Turn target creature with a morph ability face down.
    Cycling {U}

    — MEC-196. `turn_face_down` over a target creature narrowed to ``keyword: morph`` (a face-up creature with the
    morph ability; a face-down one has no abilities, RULE 708.2, and could not change anyway, RULE 708.2b).
    Cycling is a keyword.
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("turn_face_down", {
            "target_kind": "creature", "creature_filter": {"keyword": "morph"},
        })]),
    ]


register("Backslide", _backslide)
