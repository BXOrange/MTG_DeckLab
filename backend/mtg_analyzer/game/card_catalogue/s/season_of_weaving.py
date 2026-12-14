from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _season_of_weaving() -> list[AbilitySpec]:
    """Season of Weaving: "Choose up to five {P} worth of modes. You may choose the same mode more than once." (RULE 700.2i, 700.2d)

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
                    [EffectSpec('draw', {'count': 1})],
                    [EffectSpec("choose_objects", {
                    "action": "select_referent", "what": "permanent", "count": 1,
                    "card_types_any": ["artifact", "creature"], "prompt": "Wähle ein Artefakt oder eine Kreatur",
                    "then": [{"type": "copy_permanent", "params": {"target_kind": None, "referent": "previous"}}],
                })],
                    [EffectSpec('return_to_hand', {'group': {'zone': 'battlefield', 'of': 'any', 'filter': {'without_card_type': 'land', 'nontoken': True}}})],
                ],
                "descriptions": ['Eine Karte ziehen', 'Token-Kopie eines Artefakts oder einer Kreatur', 'Alle Nichtland-Nichttoken-Permanents auf die Hand'],
            },
        ),
    ]


register('Season of Weaving', _season_of_weaving)
