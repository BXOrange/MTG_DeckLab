from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _shay_cormac() -> list[AbilitySpec]:
    '{1}: Permanents your opponents control lose hexproof, indestructible, protection, shroud, and ward until end of turn.\nWhenever a creature an opponent controls becomes the target of a spell or ability you control, put a bounty counter on that creature.\nWhenever a creature with a bounty counter on it dies, put two +1/+1 counters on Shay Cormac.'
    # RULE 613.1f / 611.2c: the first ability is the parser's own "Permanents your opponents control lose <keywords> until
    # end of turn" group pump, with the whole keyword list. Ruling 2024-07-05: it affects only the permanents there when it
    # resolves (a later arrival keeps its abilities), which the resolve-time group selection gives.
    return [
        AbilitySpec(
            'activated',
            [EffectSpec('pump', {"removed_keywords": ['hexproof', 'indestructible', 'protection', 'shroud', 'ward'],
                                 "selector": {'zone': 'battlefield', 'of': 'opponents'}})],
            cost={'text': '{1}'},
            raw_text='{1}: permanents your opponents control lose hexproof, indestructible, protection, shroud, and ward until end of turn.',
        ),
        AbilitySpec(
            'triggered',
            [EffectSpec('trigger_subject_referent', {"event_key": '__group_subject__', "effects": [{'type': 'add_counters', 'params': {'count': 1, 'kind': 'bounty', 'target_kind': {'pools': [{'object': 'permanent', 'zone': 'battlefield', 'honours': ['color', 'mana_value', 'creature_filter'], 'emit_controller': True, 'terms': [{'types': ['creature']}]}]}}}]})],
            trigger={"event": EventType.BECOMES_TARGET, "condition": {'subject': 'group', 'controller': 'not_you', 'other': False, 'filter': {'card_type': 'creature'}}, "caster_relation": 'you'},
            raw_text='whenever a creature an opponent controls becomes the target of a spell or ability you control, put a bounty counter on that creature.',
        ),
        AbilitySpec(
            'triggered',
            [EffectSpec('add_counters', {"count": 2, "kind": '+1/+1'})],
            trigger={"event": EventType.DIES, "condition": {'subject': 'group', 'controller': 'any', 'other': False, 'type': 'creature', 'has_counter_kind': 'bounty'}},
            raw_text='whenever a creature with a bounty counter on it dies, put 2 +1/+1 counters on ~.',
        ),
    ]


register('Shay Cormac', _shay_cormac)
