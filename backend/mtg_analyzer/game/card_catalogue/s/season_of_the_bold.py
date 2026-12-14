from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _season_of_the_bold() -> list[AbilitySpec]:
    """Season of the Bold: "Choose up to five {P} worth of modes. You may choose the same mode more than once." (RULE 700.2i, 700.2d)

    One {P} / {P}{P} / {P}{P}{P} mode each. ``mode_budget`` 5 with ``mode_pawprints`` [1, 2, 3] replaces the
    mode count: the engine offers every nonempty multiset of modes whose pawprints sum to at most 5 and resolves each pick
    once, in printed order (RULE 700.2a / 700.2d).
    """
    return [
        AbilitySpec(
            "spell_effect",
            [],
            modes={
                "choose": 1,
                "repeatable": True,
                "mode_budget": 5,
                "mode_pawprints": [1, 2, 3],
                "options": [
                    [EffectSpec('create_token', {'count': 1, 'token_name': 'Treasure', 'tapped': True})],
                    [EffectSpec('exile_top_of_library', {'face_down': False, 'player_selector': 'controller', 'count': 2, 'position': 'top'}),
                    EffectSpec('cast_window_exiled_pool', {})],
                    [EffectSpec('create_turn_trigger', {'trigger': {'event': 'SPELL_CAST', 'condition': {'subject': 'you'}},
                         'effects': [{'type': 'damage',
                                      'params': {'amount': 2,
                                                 'target_kind': {'pools': [{'object': 'permanent',
                                                                            'zone': 'battlefield',
                                                                            'honours': ['color', 'mana_value', 'creature_filter'],
                                                                            'emit_controller': True,
                                                                            'terms': [{'types': ['creature']}]}]},
                                                 'optional': True}}],
                         'optional': False,
                         'description': 'until the end of your next turn, whenever you cast a spell, ~ deals 2 damage to up to 1 '
                                        'target creature.',
                         'duration': 'end_of_your_next_turn'})],
                ],
                "descriptions": ['Getappten Schatz-Token erzeugen', 'Oberste zwei Karten exilieren, spielbar', 'Bei jedem Zauber 2 Schaden'],
            },
        ),
    ]


register('Season of the Bold', _season_of_the_bold)
