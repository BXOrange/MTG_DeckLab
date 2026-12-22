from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _new_blood() -> list[AbilitySpec]:
    """As an additional cost to cast this spell, tap an untapped Vampire you control.
Gain control of target creature. Change the text of that creature by replacing all instances of one creature type with Vampire.

    RULE 118.8 / 602.2: the Vampire is tapped as an additional cost (a plain `tap_others` cost, not the {T} symbol, so summoning sickness is irrelevant). The control change has no duration (RULE 611.2b); the old creature type is chosen on resolution and the new one is Vampire (RULE 612.2)."""
    return [
        AbilitySpec(
            'spell_effect',
            [
                EffectSpec('gain_control_until_eot', {
                    "target_kind": "creature", "duration": "permanent", "untap": False, "haste": False,
                }),
                EffectSpec('text_change_chosen', {'word_classes': ['creature_type'], 'previous_subject': True, 'fixed_new_word': 'vampire', 'target_kind': None}),
            ],
            additional_cost={"tap_others": [1, "vampire"]},
        ),
    ]


register('New Blood', _new_blood)
