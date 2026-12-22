
from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _forge_anew() -> list[AbilitySpec]:
    """When this enchantment enters, return target Equipment card from your graveyard to the battlefield.
    During your turn, you may activate equip abilities any time you could cast an instant.
    You may pay {0} rather than pay the equip cost of the first equip ability you activate during each of your turns.

    PAR-353: the first and third clauses are the parser's claimed specs. The instant-timing clause is the standing
    `activation_instant_timing` static (``ability_kind: equip``, the key `cost_reduction` already uses), read by
    `continuous.activation_instant_timing` where RULE 702.6a's "activate only as a sorcery" would otherwise apply
    (RULE 602.5d); it is limited to the controller's own turn."""
    return [
        AbilitySpec(
            'triggered',
            [EffectSpec('return_from_graveyard', {"target_kind": {'pools': [{'object': 'card', 'zone': 'graveyard', 'scope': 'you', 'targetable': False, 'honours': ['color', 'mana_value', 'creature_filter', 'subtype', 'exclude_legendary']}]}, "destination": 'battlefield', "subtype": 'Equipment'})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {'subject': 'self'}},
            raw_text='when ~ enters, return target equipment card from your graveyard to the battlefield.',
        ),
        AbilitySpec(
            'static',
            [EffectSpec('cost_reduction', {"scope": 'activation', "ability_kind": 'equip', "activator": 'you', "generic": 1, "set_to_zero": True, "first_each_turn": True, "active_if": {'kind': 'your_turn'}})],
            raw_text='you may pay {0} rather than pay the equip cost of the first equip ability you activate during each of your turns.',
        ),
        AbilitySpec(
            'static',
            [EffectSpec('activation_instant_timing', {"ability_kind": 'equip'})],
            raw_text='during your turn, you may activate equip abilities any time you could cast an instant.',
        ),
    ]


register('Forge Anew', _forge_anew)
