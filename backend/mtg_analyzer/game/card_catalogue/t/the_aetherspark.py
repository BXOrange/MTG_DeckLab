"""The Aetherspark (RULE 508.1c / 506.2): an Equipment planeswalker that "can't be attacked" while attached.

Hand-authored for the one clause the parser had no row for as a whole: "As long as ~ is attached to a creature, ~ can't
be attacked and has "Whenever equipped creature deals combat damage during your turn, put that many loyalty counters on
~."" The granted trigger is the parser's own reading of the quoted ability: its subject is the attached permanent, so
it can only fire while the Aetherspark is attached, which is exactly the "as long as" gate; it needs no separate
conditional grant. The bar is the `cant_be_attacked` combat restriction behind the shared `source_attached` gate, read
by `GameEngine.legal_defenders_for`. The three loyalty abilities are the parser's.
"""

from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _the_aetherspark() -> list[AbilitySpec]:
    return [
        AbilitySpec(
            'activated',
            [EffectSpec('attach', {"target_kind": {'pools': [{'object': 'permanent', 'zone': 'battlefield', 'scope': 'you', 'honours': ['color', 'creature_filter'], 'terms': [{'types': ['creature']}]}]}}), EffectSpec('add_counters', {"count": 1, "kind": '+1/+1', "previous_subject": True})],
            cost={"loyalty": 1},
            raw_text='+1: attach ~ to up to 1 target creature you control. put a +1/+1 counter on that creature.',
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('draw', {"count": 2})],
            cost={"loyalty": -5},
            raw_text='−5: draw 2 cards.',
        ),
        AbilitySpec(
            'activated',
            [EffectSpec('add_mana', {"colors": ['any'], "any_amount": 10})],
            cost={"loyalty": -10},
            raw_text='−10: add 10 mana of any 1 color.',
        ),
        AbilitySpec(
            'static',
            [EffectSpec('combat_restriction', {"kind": 'cant_be_attacked', "affects": 'self',
                                               "active_if": {"kind": 'source_attached'}})],
            raw_text="as long as ~ is attached to a creature, ~ can't be attacked.",
        ),
        AbilitySpec(
            'triggered',
            [EffectSpec('bind', {'name': 'n', 'amount': {'kind': 'trigger_event', 'field': 'amount'},
                                 'effects': [{'type': 'add_counters', 'params': {'count': '$n', 'kind': 'loyalty'}}]})],
            trigger={'event': 'DAMAGE', 'condition': {'subject': 'attached_permanent'}, 'filter': {'combat': True},
                     'phase_relation': 'you'},
            raw_text='whenever equipped creature deals combat damage during your turn, put that many loyalty counters on ~.',
        ),
    ]


register('The Aetherspark', _the_aetherspark)
