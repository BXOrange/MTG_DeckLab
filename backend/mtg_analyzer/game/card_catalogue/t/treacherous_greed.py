"""Treacherous Greed (PAR-339 batch 3): an additional cost naming a qualified creature to sacrifice."""
from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _treacherous_greed() -> list[AbilitySpec]:
    "As an additional cost to cast this spell, sacrifice a creature that dealt damage this turn.\nDraw three cards. Each opponent loses 3 life and you gain 3 life."
    return [
        AbilitySpec(
            'spell_effect',
            [EffectSpec('draw', {"count": 3}), EffectSpec('lose_life', {"amount": 3, "selector": 'each_opponent'}), EffectSpec('gain_life', {"amount": 3})],
            # RULE 601.2b / 701.17: the sacrificed creature is the caster's pick among creatures that dealt damage this turn.
            additional_cost={"sacrifice_filter": {"card_type": "creature", "dealt_damage_this_turn": "any"}},
            raw_text='draw 3 cards. each opponent loses 3 life and you gain 3 life.',
        ),
    ]


register('Treacherous Greed', _treacherous_greed)
