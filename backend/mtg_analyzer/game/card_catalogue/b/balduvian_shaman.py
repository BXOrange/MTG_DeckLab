from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _balduvian_shaman() -> list[AbilitySpec]:
    """{T}: Change the text of target white enchantment you control that doesn't have cumulative upkeep by replacing all instances of one color word with another. (For example, you may change "black creatures can't attack" to "blue creatures can't attack.") That enchantment gains "Cumulative upkeep {1}." (At the beginning of its controller's upkeep, that player puts an age counter on it, then sacrifices it unless they pay its upkeep cost for each age counter on it.)

    RULE 612.2 / 611.2b: the colour change and the granted cumulative upkeep (RULE 702.24) both last indefinitely and apply to the one target chosen on activation; the target is a white enchantment its controller controls that has no cumulative upkeep."""
    return [
        AbilitySpec(
            'activated',
            [EffectSpec('text_change_chosen', {
                'word_classes': ['color'], # "target white enchantment you control": the nonland-permanent-you-control kind, narrowed to white (RULE 105) and,
                # by the object filter, to enchantments without cumulative upkeep.
                'target_kind': 'nonland_permanent_you_control', 'target_color': 'W',
                'creature_filter': {'card_type': 'enchantment', 'without_keyword': 'cumulative_upkeep'},
                # "That enchantment gains cumulative upkeep {1}" (RULE 702.24), indefinitely like the text change.
                'granted_statics': [{'type': 'grant_keyword', 'params': {'cumulative_upkeep_cost': '{1}'}}],
            })],
            cost={"taps_self": True},
        ),
    ]


register('Balduvian Shaman', _balduvian_shaman)
