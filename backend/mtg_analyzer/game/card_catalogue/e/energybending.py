from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 205.3i: the five basic land types. A land with a basic land type has the matching intrinsic mana ability
#: (RULE 305.6), which the engine derives from the subtype.
_BASIC_LAND_TYPES = ["plains", "island", "swamp", "mountain", "forest"]


def _energybending() -> list[AbilitySpec]:
    'Lands you control gain all basic land types until end of turn.\nDraw a card.'
    return [
        AbilitySpec(
            'spell_effect',
            [
                # RULE 611.2c: the lands that gain the types are fixed as the spell resolves (``lock_group``).
                EffectSpec('grant_until', {
                    "static": {"type": "type_change", "params": {
                        "affects": {'zone': 'battlefield', 'of': 'you', 'filter': {'card_type': 'land'}},
                        "add_subtypes": list(_BASIC_LAND_TYPES)}},
                    "duration": "end_of_turn", "target_kind": None, "lock_group": True,
                }),
                EffectSpec('draw', {"count": 1}),
            ],
            raw_text='lands you control gain all basic land types until end of turn.\ndraw a card.',
        ),
    ]


register('Energybending', _energybending)
