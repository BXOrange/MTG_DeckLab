from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

_HOST = "attached_permanent"
_ANY_COLOR = [{color: 1} for color in ("W", "U", "B", "R", "G")]


def _lithoform_blight() -> list[AbilitySpec]:
    """Enchant land
    When this Aura enters, draw a card.
    Enchanted land loses all land types and abilities and has "{T}: Add {C}" and "{T}, Pay 1 life: Add one mana of any
    color."

    MEC-197. The Enchant keyword and the draw are the parser's claims. The static is layer 4 `type_change`
    ``remove_land_types`` (RULE 205.3i; the land keeps its other types and supertypes), then layer 6
    `remove_all_abilities` (RULE 613.1f) and two `grant_mana_ability` grants, listed after the removal so they are the
    later effects and survive it (RULE 613.7). The land's basic-type intrinsic mana ability goes with its types
    (RULE 305.6).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "enchant", "quality": "land"}),
        AbilitySpec(
            "triggered",
            [EffectSpec("draw", {"count": 1})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            raw_text="when ~ enters, draw a card.",
        ),
        AbilitySpec("static", [
            EffectSpec("type_change", {"affects": _HOST, "remove_land_types": True}),
            EffectSpec("remove_all_abilities", {"affects": _HOST}),
            EffectSpec("grant_mana_ability", {"affects": _HOST, "mana": [{"C": 1}]}),
            EffectSpec("grant_mana_ability", {
                "affects": _HOST, "cost": {"text": "{T}, Pay 1 life"}, "mana": [dict(o) for o in _ANY_COLOR],
            }),
        ]),
    ]


register("Lithoform Blight", _lithoform_blight)
