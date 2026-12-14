from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _season_of_the_burrow() -> list[AbilitySpec]:
    """Season of the Burrow: "Choose up to five {P} worth of modes. You may choose the same mode more than once." (RULE 700.2i, 700.2d)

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
                    [EffectSpec('create_token', {'count': 1,
                         'power': 1,
                         'toughness': 1,
                         'colors': ['W'],
                         'subtypes': ['Rabbit'],
                         'keywords': [],
                         'token_name': 'Rabbit'})],
                    [EffectSpec('exile', {'target_kind': {'pools': [{'object': 'permanent',
                                                    'zone': 'battlefield',
                                                    'honours': ['color', 'mana_value', 'creature_filter'],
                                                    'terms': [{'types': ['artifact',
                                                                         'battle',
                                                                         'creature',
                                                                         'enchantment',
                                                                         'planeswalker'],
                                                               'not_types': ['land']}]}]}}),
                    EffectSpec('draw', {'count': 1, 'player': {'of': 'previous_target', 'as': 'controller'}})],
                    [EffectSpec('return_from_graveyard', {'target_kind': {'pools': [{'object': 'card',
                                                    'zone': 'graveyard',
                                                    'scope': 'you',
                                                    'targetable': False,
                                                    'honours': ['color',
                                                                'mana_value',
                                                                'creature_filter',
                                                                'subtype',
                                                                'exclude_legendary'],
                                                    'terms': [{'types': ['artifact',
                                                                         'battle',
                                                                         'creature',
                                                                         'enchantment',
                                                                         'land',
                                                                         'planeswalker']}]}]},
                         'destination': 'battlefield',
                         'max_mana_value': 3,
                         'extra_counters': {'kind': 'indestructible', 'count': 1}})],
                ],
                "descriptions": ['1/1 Kaninchen-Token', 'Nichtland-Permanent exilieren', 'Permanent-Karte zurückbringen'],
            },
        ),
    ]


register('Season of the Burrow', _season_of_the_burrow)
