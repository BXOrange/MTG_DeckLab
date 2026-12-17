"""Swallow Whole (PAR-339 batch 3): the creature tapped for the additional cost gets the counter."""
from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _swallow_whole() -> list[AbilitySpec]:
    "As an additional cost to cast this spell, tap an untapped creature you control.\nExile target tapped creature. Put a +1/+1 counter on the creature tapped to pay this spell's additional cost."
    return [
        AbilitySpec(
            'spell_effect',
            [
                EffectSpec('exile', {"target_kind": 'creature', "creature_filter": {"tapped": True}}),
                # RULE 608.2h: the counter goes to the permanent the cost tapped, whatever else changed since.
                EffectSpec('add_counters', {"amount": 1, "kind": "+1/+1", "referent": "cost:tapped"}),
            ],
            additional_cost={"tap_others": [1, 'creature']},
            raw_text="exile target tapped creature. put a +1/+1 counter on the creature tapped to pay this spell's additional cost.",
        ),
    ]


register('Swallow Whole', _swallow_whole)
