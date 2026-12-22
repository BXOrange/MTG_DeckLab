from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _ixidron() -> list[AbilitySpec]:
    """As this creature enters, turn all other nontoken creatures face down. (They're 2/2 creatures.)
    Ixidron's power and toughness are each equal to the number of face-down creatures on the battlefield.

    — MEC-196. A before-entry `entry_effect` (RULE 614.12, Mox Diamond's family) so the creatures are face down
    before Ixidron is on the battlefield: nothing triggers off Ixidron entering over a face-up creature (ruling), and
    a creature entering at the same time stays face up because it is not yet on the battlefield. The P/T is a
    characteristic-defining `pt_cda` over the face-down creatures on the battlefield (any controller).
    """
    face_down_creatures = {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "face_down": True}}
    return [
        AbilitySpec("enter_replacement", [EffectSpec("entry_effect", {"effects": [
            {"type": "turn_face_down", "params": {
                "group": {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "nontoken": True}},
            }},
        ]})]),
        AbilitySpec("static", [EffectSpec("pt_cda", {
            "affects": "self", "power_count": face_down_creatures, "toughness_count": face_down_creatures,
        })]),
    ]


register("Ixidron", _ixidron)
