from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Mill five cards".
_MILL_COUNT = 5


def _zoological_study() -> list[AbilitySpec]:
    """Mill five cards, then return a creature card milled this way to your hand. (Monster Manual's Adventure half.)

    RULE 716.2b: the Adventure half binds as its own card (`card_registry.core.card_coverage`), so it is registered
    under its own name. The body is Smuggler's Surprise's mill + `choose_objects` over the ``milled`` pool, here a
    mandatory single creature pick (no ``optional``): "a creature card" is not "up to".
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("mill", {"count": _MILL_COUNT}),
            EffectSpec("choose_objects", {
                "pool_zone": "milled", "card_types_any": ["creature"], "what": "card", "count": 1,
                "action": "return_from_graveyard_to_hand",
            }),
        ]),
    ]


register("Zoological Study", _zoological_study)
