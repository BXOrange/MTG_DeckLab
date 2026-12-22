from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _celestial_dawn() -> list[AbilitySpec]:
    """Lands you control are Plains.
    Nonland permanents you control are white.
    The same is true for spells you control and nonland cards you own that aren't on the battlefield.
    You may spend white mana as though it were mana of any color.
    You may spend other mana only as though it were colorless mana.

    MEC-200. Off the battlefield the scope is `cards_you_own` (RULE 611.3c): every nonland card you own in hand,
    graveyard, library and exile (instants and sorceries included) plus every spell you *control* on the stack, whoever
    owns it. The type clause is RULE 305.7 (`set_land_types`); the colour clause reuses MEC-192's off-battlefield layer. The last two (RULE 609.4b) are one
    `spend_mana_as_any_color` static (`others_only_as_colorless`): white mana pays any colored pip, every other mana type pays only generic
    and {C} (`ManaPool.colorless_except`, stamped by `mana_spend_restriction`).
    """
    return [
        AbilitySpec("static", [EffectSpec("type_change", {
            "set_land_types": ["Plains"],
            "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "land"}}})]),
        AbilitySpec("static", [EffectSpec("color_change", {
            "colors": ["W"], "set": True,
            "affects": {"zone": "battlefield", "of": "you", "filter": {"without_card_type": "land"}},
            "off_battlefield": "cards_you_own",
            "off_battlefield_filter": {"without_card_type": "land"},
        })]),
        AbilitySpec("static", [EffectSpec("spend_mana_as_any_color", {"colors": ["W"], "others_only_as_colorless": True})]),
    ]


register("Celestial Dawn", _celestial_dawn)
