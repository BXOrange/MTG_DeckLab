from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _kaervek_s_torch() -> list[AbilitySpec]:
    """As long as Kaervek's Torch is on the stack, spells that target it cost {2} more to cast.
    Kaervek's Torch deals X damage to any target.

    The damage is the parser's own claim. The tax is a `cost_reduction` that functions from the stack (``from_stack``, as a
    static of a card in a graveyard functions there under RULE 112.7a) and taxes every player's spell that targets it
    (``targets_source``, RULE 601.2c before 601.2f)."""
    return [
        AbilitySpec(
            'spell_effect',
            [EffectSpec('damage', {"amount": 'x', "target_kind": {'pools': [{'object': 'permanent', 'zone': 'battlefield', 'honours': ['color', 'creature_filter'], 'terms': [{'types': ['creature']}]}, {'object': 'permanent', 'zone': 'battlefield', 'terms': [{'types': ['planeswalker', 'battle'], 'not_types': ['creature']}]}, {'object': 'player', 'zone': None, 'honours': ['color']}]}})],
            raw_text='~ deals x damage to any target.',
        ),
        AbilitySpec(
            'static',
            [EffectSpec('cost_reduction', {
                "affects": "all_spells", "generic": 2, "increase": True, "targets_source": True, "from_stack": True,
            })],
            raw_text='as long as ~ is on the stack, spells that target it cost {2} more to cast.',
        ),
    ]


register("Kaervek's Torch", _kaervek_s_torch)
