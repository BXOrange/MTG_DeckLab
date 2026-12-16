from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _acolyte_of_bahamut() -> list[AbilitySpec]:
    """Commander creatures you own have "The first Dragon spell you cast
    each turn costs {2} less to cast."

    — PAR-32 / MEC-60. Hand-authored: the quoted body is a cost-reduction
    static (already MEC-55-grantable via `grant_static_ability`'s
    ``static_specs``) over one class of spells, limited to the first of that
    class each turn (``first_each_turn``, `game/spell_class.py`).
    """
    return [
        AbilitySpec(
            "static",
            [
                EffectSpec("grant_static_ability", {
                    "affects": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "is_commander": True, "owned_by_you": True}},
                    "static_specs": [
                        {"type": "cost_reduction", "params": {
                            "affects": "your_spells",
                            "generic": 2,
                            "spell_filter": {"subtype": "dragon"},
                            "first_each_turn": True,
                        }},
                    ],
                }),
            ],
        ),
    ]


register("Acolyte of Bahamut", _acolyte_of_bahamut)
