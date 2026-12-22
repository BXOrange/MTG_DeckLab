from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _painter_s_servant() -> list[AbilitySpec]:
    """As this creature enters, choose a color.
    All cards that aren't on the battlefield, spells, and permanents are the chosen color in addition to their other colors.

    MEC-192. RULE 613.1e layer 5 over every permanent (battlefield half) and, through ``off_battlefield: all_cards``
    (RULE 611.3c), every card in every non-battlefield zone and every spell of every owner
    (`continuous._apply_off_battlefield_colors`). ``set: False`` adds the colour (RULE 105.4: a colorless object simply
    becomes the chosen colour) and a later colour-setting effect still overwrites it by timestamp (RULE 613.7).
    """
    return [
        AbilitySpec("enter_replacement", [EffectSpec("choose_color_on_enter", {})]),
        AbilitySpec("static", [EffectSpec("color_change", {
            "colors_from_source": True, "set": False,
            "affects": {"zone": "battlefield", "of": "any", "filter": {}},
            "off_battlefield": "all_cards",
        })]),
    ]


register("Painter's Servant", _painter_s_servant)
