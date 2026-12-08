from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "you have 30 or more life" -- the "as long as" gate on all three riders (RULE 613.6).
_THIRTY_LIFE = 30
_AT_THIRTY_LIFE = {"kind": "life_at_least", "amount": _THIRTY_LIFE}


def _caduceus_staff_of_hermes() -> list[AbilitySpec]:
    """Equipped creature has lifelink.
    As long as you have 30 or more life, equipped creature gets +5/+5 and has indestructible and "Prevent all damage that would be dealt to this creature."
    Equip {W}{W}

    — PAR-336. The lifelink is the parser's claim. The gated line is three standing effects on the host sharing one
    `life_at_least` ``active_if`` (RULE 613.6): the +5/+5 `anthem`, the indestructible `grant_keyword`, and the quoted
    prevention, which is the standing `prevent_damage` replacement (RULE 615) with ``to: attached_permanent`` -- the
    quoted ability only ever protects the creature it is on, which for a grant from Equipment is the host. Modelled on
    the Equipment itself rather than as a granted ability, the same recipient shape Prismatic Ward uses.
    """
    return [
        AbilitySpec(
            "static", [EffectSpec("grant_keyword", {"affects": "attached_permanent", "keywords": ["lifelink"]})],
            raw_text="equipped creature has lifelink.",
        ),
        AbilitySpec(
            "static",
            [EffectSpec("anthem", {"power": 5, "toughness": 5, "affects": "attached_permanent",
                                   "active_if": dict(_AT_THIRTY_LIFE)}),
             EffectSpec("grant_keyword", {"affects": "attached_permanent", "keywords": ["indestructible"],
                                          "active_if": dict(_AT_THIRTY_LIFE)})],
            raw_text="as long as you have 30 or more life, equipped creature gets +5/+5 and has indestructible.",
        ),
        AbilitySpec(
            "replacement",
            [EffectSpec("prevent_damage", {"to": "attached_permanent", "amount": "all",
                                           "active_if": dict(_AT_THIRTY_LIFE)})],
            raw_text='as long as you have 30 or more life, equipped creature has "prevent all damage that would be dealt to this creature."',
        ),
    ]


register("Caduceus, Staff of Hermes", _caduceus_staff_of_hermes)
