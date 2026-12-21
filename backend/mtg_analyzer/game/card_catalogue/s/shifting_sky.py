from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _shifting_sky() -> list[AbilitySpec]:
    """As this enchantment enters, choose a color.
    All nonland permanents are the chosen color.

    RULE 105.4 / 613.1e: a layer 5 color-setting static over every nonland permanent; the color is the one the
    source stamped as it entered (``colors_from_source``).
    """
    return [
        AbilitySpec("enter_replacement", [EffectSpec("choose_color_on_enter", {})]),
        AbilitySpec("static", [EffectSpec("color_change", {
            "colors_from_source": True, "set": True,
            "affects": {"zone": "battlefield", "of": "any", "filter": {"without_card_type": "land"}},
        })]),
    ]


register("Shifting Sky", _shifting_sky)
