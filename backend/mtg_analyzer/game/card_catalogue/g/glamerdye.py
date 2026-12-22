from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _glamerdye() -> list[AbilitySpec]:
    """Change the text of target spell or permanent by replacing all instances of one color word with another.
Retrace (You may cast this card from your graveyard by discarding a land card in addition to paying its other costs.)

    RULE 612.2: the words are chosen as the spell resolves (`text_change_chosen`, `TextChangeRulesMixin`); with no stated duration the change lasts indefinitely (RULE 611.2b), and it carries on to the permanent a targeted permanent spell becomes (RULE 400.7a). Retrace is the printed keyword (RULE 702.81)."""
    return [
        AbilitySpec('spell_effect', [EffectSpec('text_change_chosen', {'word_classes': ['color']})]),
    ]


register('Glamerdye', _glamerdye)
