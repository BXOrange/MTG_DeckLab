from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _armament_of_nyx() -> list[AbilitySpec]:
    """Enchant creature
    Enchanted creature has double strike as long as it's an enchantment. Otherwise, prevent all damage that would be dealt by enchanted creature.

    PAR-342. The two halves are complementary gates on the host's enchantment type, both re-read continuously (official
    ruling): double strike while ``is_card_type`` enchantment holds, and the Defang-shaped damage prevention while its
    negation holds ("otherwise").
    """
    is_enchantment = {"kind": "is_card_type", "card_type": "enchantment", "of": "attached"}
    return [
        AbilitySpec("keyword", [], keyword={"name": "enchant", "quality": "creature"}, raw_text="Enchant creature"),
        AbilitySpec("static", [EffectSpec("grant_keyword", {
            "affects": "attached_permanent", "keywords": ["double_strike"], "active_if": is_enchantment})]),
        AbilitySpec("replacement", [EffectSpec("prevent_damage", {
            "to": "any", "amount": "all", "source_filter": {"attached": True},
            "active_if": {"kind": "not", "condition": is_enchantment}})]),
    ]


register("Armament of Nyx", _armament_of_nyx)
