from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _sylvan_advocate() -> list[AbilitySpec]:
    """Vigilance
    As long as you control six or more lands, this creature and land creatures you control get +2/+2.

    — Vigilance is a keyword. One ``active_if`` (`control_count` over lands you control, RULE 305) gates two `anthem`
    statics: the source itself and every land creature you control (a creature that is also a land: `card_type_all`).
    The group excludes the source (`not_reference`) so a land-creature Advocate is not pumped twice.
    """
    six_lands = {
        "kind": "control_count", "min": 6,
        "selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "land"}},
    }
    return [
        AbilitySpec("static", [EffectSpec("anthem", {
            "affects": "self", "power": 2, "toughness": 2, "active_if": dict(six_lands),
        })]),
        AbilitySpec("static", [EffectSpec("anthem", {
            "affects": {"zone": "battlefield", "of": "you",
                        "filter": {"card_type_all": ["land", "creature"], "not_reference": True}},
            "power": 2, "toughness": 2, "active_if": dict(six_lands),
        })]),
    ]


register("Sylvan Advocate", _sylvan_advocate)
