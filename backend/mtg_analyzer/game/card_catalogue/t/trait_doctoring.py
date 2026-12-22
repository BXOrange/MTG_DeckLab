from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _trait_doctoring() -> list[AbilitySpec]:
    """Change the text of target permanent by replacing all instances of one color word with another or one basic land type with another until end of turn.
Cipher (Then you may exile this spell card encoded on a creature you control. Whenever that creature deals combat damage to a player, its controller may cast a copy of the encoded card without paying its mana cost.)

    RULE 612.2: the words are chosen as the spell resolves (`text_change_chosen`, `TextChangeRulesMixin`); the change lasts until end of turn, and it carries on to the permanent a targeted permanent spell becomes (RULE 400.7a). Cipher is the printed keyword (RULE 702.99), handled by the keyword machinery."""
    return [
        AbilitySpec('spell_effect', [EffectSpec('text_change_chosen', {'word_classes': ['color', 'basic_land_type'], 'target_kind': 'permanent', 'duration': 'end_of_turn'})]),
    ]


register('Trait Doctoring', _trait_doctoring)
