from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _hela_s_arcanum() -> list[AbilitySpec]:
    """Hela's Arcanum: "Choose up to five {P} worth of modes. You may choose the same mode more than once." (RULE 700.2i, 700.2d)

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
                    [EffectSpec('pump', {'power': 1,
                         'toughness': 0,
                         'keywords': ['deathtouch'],
                         'target_kind': {'pools': [{'object': 'permanent',
                                                    'zone': 'battlefield',
                                                    'honours': ['color', 'mana_value', 'creature_filter'],
                                                    'emit_controller': True,
                                                    'terms': [{'types': ['creature']}]}]}})],
                    [EffectSpec('grant_until', {'static': {'type': 'grant_triggered_ability',
                                    'params': {'trigger_event': 'DIES',
                                               'grant_effects': [{'type': 'return_self_to_battlefield', 'params': {'tapped': True}}],
                                               'optional': False,
                                               'affects': 'attached_permanent'}},
                         'duration': 'end_of_turn',
                         'target_kind': {'pools': [{'object': 'permanent',
                                                    'zone': 'battlefield',
                                                    'honours': ['color', 'mana_value', 'creature_filter'],
                                                    'emit_controller': True,
                                                    'terms': [{'types': ['creature']}]}]}})],
                    [EffectSpec('destroy', {'group': {'zone': 'battlefield',
                                   'of': 'any',
                                   'filter': {'without_subtype': 'zombie', 'card_type': 'creature', 'max_power': 3}}})],
                ],
                "descriptions": ['+1/+0 und Todesberührung', 'Kehrt beim Sterben zurück', 'Nicht-Zombie-Kreaturen mit Stärke 3 oder weniger zerstören'],
            },
        ),
    ]


register("Hela's Arcanum", _hela_s_arcanum)
