from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _whim_of_volrath() -> list[AbilitySpec]:
    """Buyback {2} (You may pay an additional {2} as you cast this spell. If you do, put this card into your hand as it resolves.)
Change the text of target permanent by replacing all instances of one color word with another or one basic land type with another until end of turn. (For example, you may change "nonred creature" to "nongreen creature" or "plainswalk" to "swampwalk.")

    RULE 612.2: the words are chosen as the spell resolves (`text_change_chosen`, `TextChangeRulesMixin`); the change lasts until end of turn, and it carries on to the permanent a targeted permanent spell becomes (RULE 400.7a). Buyback is the printed keyword (RULE 702.27)."""
    return [
        AbilitySpec('spell_effect', [EffectSpec('text_change_chosen', {'word_classes': ['color', 'basic_land_type'], 'target_kind': 'permanent', 'duration': 'end_of_turn'})]),
    ]


register('Whim of Volrath', _whim_of_volrath)
