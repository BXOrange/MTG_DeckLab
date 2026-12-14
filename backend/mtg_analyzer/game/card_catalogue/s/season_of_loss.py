from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _season_of_loss() -> list[AbilitySpec]:
    """Season of Loss: "Choose up to five {P} worth of modes. You may choose the same mode more than once." (RULE 700.2i, 700.2d)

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
                    [EffectSpec('sacrifice', {'selector': 'each_player', 'what': 'creature', 'count': 1})],
                    [EffectSpec('bind', {'name': 'n',
                         'amount': {'kind': 'event_count',
                                    'trigger': {'event': 'DIES',
                                                'condition': {'subject': 'group',
                                                              'controller': 'you',
                                                              'other': False,
                                                              'filter': {'card_type': 'creature'}}}},
                         'effects': [{'type': 'draw', 'params': {'count': '$n'}}]})],
                    [EffectSpec('bind', {'name': 'n',
                         'amount': {'kind': 'count_selector',
                                    'selector': {'zone': 'graveyard', 'of': 'you', 'filter': {'card_type': 'creature'}}},
                         'effects': [{'type': 'lose_life', 'params': {'amount': '$n', 'selector': 'each_opponent'}}]})],
                ],
                "descriptions": ['Jeder Spieler opfert eine Kreatur', 'Eine Karte pro gestorbene Kreatur ziehen', 'Gegner verlieren Leben pro Kreaturenkarte im Friedhof'],
            },
        ),
    ]


register('Season of Loss', _season_of_loss)
