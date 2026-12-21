from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _gideon_blackblade() -> list[AbilitySpec]:
    """During your turn, Gideon Blackblade is a 4/4 Human Soldier creature with indestructible that's still a planeswalker.
    Prevent all damage that would be dealt to Gideon Blackblade during your turn.
    +1: Up to one other target creature you control gains your choice of vigilance, lifelink, or indestructible until end of turn.
    −6: Exile target nonland permanent.

    — RULE 613.4 / 205.1b: one ``your_turn``-gated layer-4 `type_change` that ADDS the creature type and subtypes (it stays a
    planeswalker) and sets base 4/4 (layer 7b), plus a gated indestructible grant; RULE 615: a gated `prevent_damage` shield on
    itself (``active_if`` wraps any replacement, `build_replacements`). The two loyalty abilities are the parser's own claims.
    """
    your_turn = {"kind": "your_turn"}
    return [
        AbilitySpec("static", [EffectSpec("type_change", {
            "affects": "self", "add_types": ["creature"], "add_subtypes": ["Human", "Soldier"],
            "power": 4, "toughness": 4, "active_if": dict(your_turn),
        })]),
        AbilitySpec("static", [EffectSpec("grant_keyword", {
            "affects": "self", "keywords": ["indestructible"], "active_if": dict(your_turn),
        })]),
        AbilitySpec("replacement", [EffectSpec("prevent_damage", {
            "amount": "all", "to": "self", "active_if": dict(your_turn),
        })]),
        AbilitySpec(
            'activated',
            [EffectSpec('pump', {"keyword_options": ['vigilance', 'lifelink', 'indestructible'], "target_kind": {'pools': [{'object': 'permanent', 'zone': 'battlefield', 'scope': 'you', 'exclude_source': True, 'honours': ['color', 'creature_filter'], 'terms': [{'types': ['creature']}]}]}, "excludes_source": True})],
            cost={"loyalty": 1},
            raw_text='+1: up to 1 other target creature you control gains your choice of vigilance, lifelink, or indestructible until end of turn.',
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('exile', {"target_kind": {'pools': [{'object': 'permanent', 'zone': 'battlefield', 'honours': ['color', 'mana_value', 'creature_filter'], 'terms': [{'types': ['artifact', 'battle', 'creature', 'enchantment', 'planeswalker'], 'not_types': ['land']}]}]}})],
            cost={"loyalty": -6},
            raw_text='−6: exile target nonland permanent.',
        ),
    ]


register("Gideon Blackblade", _gideon_blackblade)
