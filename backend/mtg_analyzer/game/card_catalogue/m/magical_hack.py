from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _magical_hack() -> list[AbilitySpec]:
    """Change the text of target spell or permanent by replacing all instances of one basic land type with another. (For example, you may change "swampwalk" to "plainswalk." This effect lasts indefinitely.)

    RULE 612.2: the words are chosen as the spell resolves (`text_change_chosen`, `TextChangeRulesMixin`); with no stated duration the change lasts indefinitely (RULE 611.2b), and it carries on to the permanent a targeted permanent spell becomes (RULE 400.7a). A land's basic type changes with it, so its intrinsic mana ability follows (RULE 305.6); the name does not change."""
    return [
        AbilitySpec('spell_effect', [EffectSpec('text_change_chosen', {'word_classes': ['basic_land_type']})]),
    ]


register('Magical Hack', _magical_hack)
