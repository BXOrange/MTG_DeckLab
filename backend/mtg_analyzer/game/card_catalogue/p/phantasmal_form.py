from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _phantasmal_form() -> list[AbilitySpec]:
    """Until end of turn, up to two target creatures each have base power and toughness 3/3, gain flying, and become blue Illusions in addition to their other colors and types.
    Draw a card.

    PAR-342. Draw a card is the parser's reading. The first line is one `grant_until` over up to two ("up to", RULE 115.1a)
    targets, until end of turn, with the layer-4 `type_change` adding the Illusion subtype (RULE 205.1b, in addition to the
    other types) at base 3/3 (RULE 613.4b), plus `extra_statics` for the layer-6 flying and the layer-5 blue added to the
    existing colours (``set`` false).
    """
    return [AbilitySpec("spell_effect", [
        EffectSpec("grant_until", {
            "target_kind": "creature", "optional": True, "count": 2, "duration": "end_of_turn",
            "static": {"type": "type_change", "params": {"add_subtypes": ["Illusion"], "power": 3, "toughness": 3}},
            "extra_statics": [
                {"type": "grant_keyword", "params": {"keywords": ["flying"]}},
                {"type": "color_change", "params": {"colors": ["U"], "set": False}},
            ],
        }),
        EffectSpec("draw", {"count": 1}),
    ])]


register("Phantasmal Form", _phantasmal_form)
