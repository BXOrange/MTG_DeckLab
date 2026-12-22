from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _artificial_evolution() -> list[AbilitySpec]:
    """Change the text of target spell or permanent by replacing all instances of one creature type with another. The new creature type can't be Wall. (This effect lasts indefinitely.)

    RULE 612.2: the words are chosen as the spell resolves (`text_change_chosen`, `TextChangeRulesMixin`); with no stated duration the change lasts indefinitely (RULE 611.2b), and it carries on to the permanent a targeted permanent spell becomes (RULE 400.7a). The new type may not be Wall."""
    return [
        AbilitySpec('spell_effect', [EffectSpec('text_change_chosen', {'word_classes': ['creature_type'], 'excluded_new_words': ['wall']})]),
    ]


register('Artificial Evolution', _artificial_evolution)
