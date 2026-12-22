from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _alter_reality() -> list[AbilitySpec]:
    """Change the text of target spell or permanent by replacing all instances of one color word with another. (This effect lasts indefinitely.)
Flashback {1}{U} (You may cast this card from your graveyard for its flashback cost. Then exile it.)

    RULE 612.2: the words are chosen as the spell resolves (`text_change_chosen`, `TextChangeRulesMixin`); with no stated duration the change lasts indefinitely (RULE 611.2b), and it carries on to the permanent a targeted permanent spell becomes (RULE 400.7a). Flashback is the printed keyword (RULE 702.34)."""
    return [
        AbilitySpec('spell_effect', [EffectSpec('text_change_chosen', {'word_classes': ['color']})]),
    ]


register('Alter Reality', _alter_reality)
