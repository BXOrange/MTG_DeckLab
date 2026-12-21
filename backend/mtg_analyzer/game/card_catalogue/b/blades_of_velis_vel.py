from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _blades_of_velis_vel() -> list[AbilitySpec]:
    """Changeling
    Up to two target creatures each get +2/+0 and gain all creature types until end of turn.

    PAR-342. Changeling is the printed keyword. The spell targets up to two creatures (RULE 115.1a): `grant_until`
    adds the layer-4 all-creature-types marker (`continuous.ALL_CREATURE_TYPES`, the Wings of Velis Vel idiom) and a
    `pump` on the same previous targets gives +2/+0.
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("grant_until", {
                "target_kind": "creature", "optional": True, "count": 2, "duration": "end_of_turn",
                "static": {"type": "type_change", "params": {"add_subtypes": ["changeling"]}}}),
            EffectSpec("pump", {"power": 2, "toughness": 0, "previous_subject": True}),
        ]),
    ]


register('Blades of Velis Vel', _blades_of_velis_vel)
