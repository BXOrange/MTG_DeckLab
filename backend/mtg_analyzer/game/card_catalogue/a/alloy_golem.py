from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _alloy_golem() -> list[AbilitySpec]:
    """Alloy Golem (Artifact Creature — Golem, {5}, 4/4)

    "As this creature enters, choose a color.
    This creature is the chosen color. (It's still an artifact.)"

    RULE 105.4 / 613.1e: a layer 5 color-setting static over the source alone; the color is the one the source stamped as it
    entered (``colors_from_source``, the same param Shifting Sky reads). A color change leaves the card types alone, so the
    reminder text ("It's still an artifact") needs no effect of its own.
    """
    return [
        AbilitySpec("enter_replacement", [EffectSpec("choose_color_on_enter", {})]),
        AbilitySpec("static", [EffectSpec("color_change", {"colors_from_source": True, "set": True, "affects": "self"})]),
    ]


register("Alloy Golem", _alloy_golem)
