"""Caller of the Hunt (PAR-339 batch 3): "choose a creature type" as an additional cost to cast."""
from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _caller_of_the_hunt() -> list[AbilitySpec]:
    "As an additional cost to cast this spell, choose a creature type.\nCaller of the Hunt's power and toughness are each equal to the number of creatures of the chosen type on the battlefield."
    return [
        AbilitySpec(
            'static',
            [EffectSpec('pt_cda', {"affects": 'self', "power_count": {'zone': 'battlefield', 'of': 'any', 'filter': {'card_type': 'creature', 'subtype_from_source': True}}, "toughness_count": {'zone': 'battlefield', 'of': 'any', 'filter': {'card_type': 'creature', 'subtype_from_source': True}}})],
            raw_text="~'s power and toughness are each equal to the number of creatures of the chosen type on the battlefield.",
        ),
        # RULE 601.2b: the type is announced as the spell is cast and stays on the permanent it becomes.
        AbilitySpec("spell_effect", [], additional_cost={"choose_creature_type": True},
                    raw_text='as an additional cost to cast this spell, choose a creature type.'),
    ]


register('Caller of the Hunt', _caller_of_the_hunt)
