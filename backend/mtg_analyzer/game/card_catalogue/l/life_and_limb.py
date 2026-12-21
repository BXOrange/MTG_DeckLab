from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _life_and_limb() -> list[AbilitySpec]:
    """All Forests and all Saprolings are 1/1 green Saproling creatures and Forest lands in addition to their other types.

    — RULE 613: two groups (permanents with the Forest subtype; permanents with the Saproling subtype), each given the
    same three layered effects: layer 4 types (creature and land, subtypes Saproling and Forest, all in addition to the
    existing ones), layer 5 colour (green, set), layer 7b base power and toughness 1/1 (`type_change` ``power``/
    ``toughness``). A Forest gains Saproling and so joins the second group, which is harmless: the two groups' effects are
    identical.
    """
    specs: list[AbilitySpec] = []
    for subtype in ("Forest", "Saproling"):
        group = {"zone": "battlefield", "of": "any", "filter": {"subtype": subtype}}
        specs.append(AbilitySpec("static", [
            EffectSpec("type_change", {
                "affects": dict(group), "add_types": ["creature", "land"], "add_subtypes": ["Saproling", "Forest"],
                "power": 1, "toughness": 1,
            }),
            EffectSpec("color_change", {"affects": dict(group), "colors": ["G"], "set": True}),
        ]))
    return specs


register("Life and Limb", _life_and_limb)
