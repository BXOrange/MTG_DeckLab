"""Kaervek's Spite (PAR-339 batch 3): sacrifice every permanent and discard the hand as the cost."""
from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _kaervek_s_spite() -> list[AbilitySpec]:
    'As an additional cost to cast this spell, sacrifice all permanents you control and discard your hand.\nTarget player loses 5 life.'
    return [
        AbilitySpec(
            'spell_effect',
            [EffectSpec('lose_life', {"amount": 5, "target_kind": {'pools': [{'object': 'player', 'zone': None, 'honours': ['active_player']}]}})],
            # RULE 701.17a + 701.9a: both halves are paid at once; the hand is discarded after the board is sacrificed.
            additional_cost={"sacrifice_all": "permanent", "discard": "hand"},
            raw_text='target player loses 5 life.',
        ),
    ]


register("Kaervek's Spite", _kaervek_s_spite)
