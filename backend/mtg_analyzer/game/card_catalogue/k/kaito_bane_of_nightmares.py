from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _kaito_bane_of_nightmares() -> list[AbilitySpec]:
    """Ninjutsu {1}{U}{B} ({1}{U}{B}, Return an unblocked attacker you control to hand: Put this card onto the battlefield from your hand tapped and attacking.)
    During your turn, as long as Kaito has one or more loyalty counters on him, he's a 3/4 Ninja creature and has hexproof.
    +1: You get an emblem with "Ninjas you control get +1/+1."
    0: Surveil 2. Then draw a card for each opponent who lost life this turn.
    −2: Tap target creature. Put two stun counters on it.

    RULE 613.4 / 205.1b: the Gideon Blackblade shape: one layer-4 `type_change` that adds the creature type and Ninja
    subtype (it stays a planeswalker) and sets base 3/4, plus a hexproof grant, both gated on "your turn AND it has a
    loyalty counter" (RULE 306.5b: a planeswalker's loyalty is its loyalty counters). The three loyalty abilities are the
    parser's own claims.
    """
    gate = {"kind": "all", "conditions": [
        {"kind": "your_turn"},
        {"kind": "source_counters", "counter": "loyalty", "min": 1},
    ]}
    return [
        AbilitySpec("static", [EffectSpec("type_change", {
            "affects": "self", "add_types": ["creature"], "add_subtypes": ["Ninja"],
            "power": 3, "toughness": 4, "active_if": dict(gate),
        })]),
        AbilitySpec("static", [EffectSpec("grant_keyword", {
            "affects": "self", "keywords": ["hexproof"], "active_if": dict(gate),
        })]),
        AbilitySpec(
            'activated',
            [EffectSpec('create_emblem', {"ability": {'ability_kind': 'static', 'effects': [{'type': 'anthem', 'params': {'power': 1, 'toughness': 1, 'affects': {'zone': 'battlefield', 'of': 'you', 'filter': {'card_type': 'creature', 'subtype': 'Ninja'}}}}], 'trigger': None, 'cost': None, 'target': None, 'keyword': None, 'modes': None, 'additional_cost': None, 'additional_cost_optional': False, 'conditional_flash': None, 'cast_timing_restriction': None, 'cast_condition': None, 'flash_extra_cost': None, 'free_cast_condition': None, 'optional': False, 'raw_text': 'ninjas you control get +1/+1.', 'parser': {'version': 'nested', 'source': 'rule:oracle', 'confidence': 1.0}}})],
            cost={"loyalty": 1},
            raw_text='+1: you get an emblem with "ninjas you control get +1/+1."',
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('surveil', {"count": 2}), EffectSpec('for_each', {"over": {'players': 'each_opponent', 'player_condition': {'kind': 'life_lost_this_turn', 'scope': 'you', 'min': 1}}, "effects": [{'type': 'draw', 'params': {'count': 1}}]})],
            cost={"loyalty": 0},
            raw_text='0: surveil 2. then draw a card for each opponent who lost life this turn.',
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('tap', {"target_kind": {'pools': [{'object': 'permanent', 'zone': 'battlefield', 'honours': ['color', 'mana_value', 'creature_filter'], 'emit_controller': True, 'terms': [{'types': ['creature']}]}]}, "untap": False}), EffectSpec('add_counters', {"count": 2, "kind": 'stun', "previous_subject": True})],
            cost={"loyalty": -2},
            raw_text='−2: tap target creature. put 2 stun counters on it.',
        ),
    ]


register("Kaito, Bane of Nightmares", _kaito_bane_of_nightmares)
