from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _riptide_mangler() -> list[AbilitySpec]:
    """{1}{U}: This creature's base power becomes equal to target creature's power. (This effect lasts indefinitely.)

    PAR-342. The target creature is announced with the activation; its power is measured once as the ability resolves
    (RULE 608.2h) and set as a layer-7b `pt_set` of power alone (toughness left as it was, RULE 613.4b) for the rest
    of the game (RULE 611.2a). A later activation or effect that sets the base power overwrites by timestamp
    (RULE 613.7), which is the official ruling.
    """
    return [
        AbilitySpec("activated", [
            EffectSpec("choose_targets", {"kinds": ["creature"]}),
            EffectSpec("bind", {
                "name": "becomes_p",
                "amount": {"kind": "characteristic", "characteristic": "power", "of": "previous_subject"},
                "effects": [{"type": "grant_until", "params": {
                    "self_subject": True, "target_kind": None, "duration": "rest_of_game",
                    "static": {"type": "pt_set", "params": {"power": "$becomes_p", "toughness": None}}}}],
            }),
        ], cost={"mana": "{1}{U}"}),
    ]


register("Riptide Mangler", _riptide_mangler)
