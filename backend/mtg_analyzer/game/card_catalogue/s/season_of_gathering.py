from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 205.2a: "Choose artifact or enchantment." offers just those two of the nine card types, so the other seven
#: are the answers `choose_for_source` rules out (``other_than``).
_NOT_ARTIFACT_OR_ENCHANTMENT = ["battle", "creature", "instant", "kindred", "land", "planeswalker", "sorcery"]


def _season_of_gathering() -> list[AbilitySpec]:
    """Season of Gathering: "Choose up to five {P} worth of modes. You may choose the same mode more than once." (RULE 700.2i, 700.2d)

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
                    [EffectSpec('add_counters', {'count': 1,
                         'kind': '+1/+1',
                         'group': {'zone': 'battlefield', 'of': 'you', 'filter': {'card_type': 'creature'}},
                         'choose_one': True}),
                    EffectSpec('pump', {'keywords': ['vigilance', 'trample'], 'previous_subject': True})],
                    [
                    EffectSpec("seq", {"effects": [
                        EffectSpec("choose_for_source", {"kind": "card_type", "other_than": _NOT_ARTIFACT_OR_ENCHANTMENT}).to_dict(),
                        # RULE 608.2d: a nested `seq` reads the answer once the pick has been stamped on the source.
                    EffectSpec("seq", {"effects": [EffectSpec("destroy", {"group": {
                        "zone": "battlefield", "of": "any", "filter": {"card_type": "$chosen_card_type"}}}).to_dict()]}).to_dict(),
                    ]}),
                ],
                    [EffectSpec('bind', {'name': 'n',
                         'amount': {'kind': 'count_selector',
                                    'selector': {'zone': 'battlefield',
                                                 'of': 'you',
                                                 'filter': {'card_type': 'creature'},
                                                 'aggregate': 'max',
                                                 'value': 'power'}},
                         'effects': [{'type': 'draw', 'params': {'count': '$n'}}]})],
                ],
                "descriptions": ['+1/+1-Marke und Vigilance/Trample', 'Artefakt oder Verzauberung wählen, alle davon zerstören', 'Karten gleich der größten Stärke ziehen'],
            },
        ),
    ]


register('Season of Gathering', _season_of_gathering)
