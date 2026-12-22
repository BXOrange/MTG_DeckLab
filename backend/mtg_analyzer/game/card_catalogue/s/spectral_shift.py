from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _spectral_shift() -> list[AbilitySpec]:
    """Choose one —
• Change the text of target spell or permanent by replacing all instances of one basic land type with another. (This effect lasts indefinitely.)
• Change the text of target spell or permanent by replacing all instances of one color word with another. (This effect lasts indefinitely.)
Entwine {2} (Choose both if you pay the entwine cost.)

    RULE 612.2: the words are chosen as the spell resolves (`text_change_chosen`, `TextChangeRulesMixin`); with no stated duration the change lasts indefinitely (RULE 611.2b), and it carries on to the permanent a targeted permanent spell becomes (RULE 400.7a). Each mode has its own target; with Entwine both resolve in printed order (RULE 702.42)."""
    return [
        AbilitySpec(
            'spell_effect', [],
            modes={
                "entwine": "{2}",
                "options": [[EffectSpec('text_change_chosen', {'word_classes': ['basic_land_type']})], [EffectSpec('text_change_chosen', {'word_classes': ['color']})]],
                "descriptions": [
                    "Ersetze alle Vorkommen eines Basic-Landtyps durch einen anderen.",
                    "Ersetze alle Vorkommen eines Farbworts durch ein anderes.",
                ],
            },
        ),
    ]


register('Spectral Shift', _spectral_shift)
