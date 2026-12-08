from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _feldon_of_the_third_path() -> list[AbilitySpec]:
    """{2}{R}, {T}: Create a token that's a copy of target creature card in your graveyard, except it's an artifact in addition to its other types. It gains haste. Sacrifice it at the beginning of the next end step.

    `copy_permanent` over a ``graveyard_creature`` target (RULE 707.10: the copiable values of the card), ``add_types``
    artifact as the printed exception (RULE 707.9b), haste, and the delayed end-step sacrifice of what was created
    (Jaxis' shape).
    """
    return [
        AbilitySpec(
            "activated",
            [
                EffectSpec("copy_permanent", {
                    "target_kind": "graveyard_creature", "haste": True, "add_types": ["artifact"],
                }),
                EffectSpec("create_delayed_trigger", {
                    "step": "end", "scope": "any", "capture": "created_objects",
                    "effects": [{"type": "sacrifice_specific", "params": {}}],
                }),
            ],
            cost={"text": "{2}{R}, {T}"},
        ),
    ]


register("Feldon of the Third Path", _feldon_of_the_third_path)
