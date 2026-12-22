from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _crystal_spray() -> list[AbilitySpec]:
    """Change the text of target spell or permanent by replacing all instances of one color word with another or one basic land type with another until end of turn.
Draw a card.

    RULE 612.2: the words are chosen as the spell resolves (`text_change_chosen`, `TextChangeRulesMixin`); the change lasts until end of turn, and it carries on to the permanent a targeted permanent spell becomes (RULE 400.7a). RULE 608.2c: the draw follows the text change in printed order."""
    return [
        AbilitySpec('spell_effect', [EffectSpec('text_change_chosen', {'word_classes': ['color', 'basic_land_type'], 'duration': 'end_of_turn'}), EffectSpec('draw', {'count': 1})]),
    ]


register('Crystal Spray', _crystal_spray)
