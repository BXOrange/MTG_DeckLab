from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _minthara_merciless_soul() -> list[AbilitySpec]:
    'Minthara has ward {X}, where X is the number of experience counters you have.\nAt the beginning of your end step, if a permanent you controlled left the battlefield this turn, you get an experience counter.\nCreatures you control get +1/+0 for each experience counter you have.'
    # RULE 702.21b: the printed "ward {X}" keeps its "where X is ..." clause in the cost text (the parsed keyword cuts it
    # off at the cost), and `keyword_costs.ward_cost` reads X from it when the ward ability resolves.
    return [
        AbilitySpec('keyword', [], keyword={"name": "ward", "cost": "{X}, where X is the number of experience counters you have"},
                    raw_text='~ has ward {x}, where x is the number of experience counters you have.'),
        AbilitySpec(
            'triggered',
            [EffectSpec('add_player_counters', {"amount": 1, "kind": 'experience'}, condition={"kind": 'event_this_turn', "trigger": {'event': 'LEAVES_BATTLEFIELD', 'condition': {'subject': 'group', 'controller': 'you', 'other': False}}, "min": 1})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {'step': 'end'}, "phase_relation": 'you', "active_if": {'kind': 'event_this_turn', 'trigger': {'event': 'LEAVES_BATTLEFIELD', 'condition': {'subject': 'group', 'controller': 'you', 'other': False}}, 'min': 1}},
            raw_text='at the beginning of your end step, if a permanent you controlled left the battlefield this turn, you get an experience counter.',
        ),
        AbilitySpec(
            'static',
            [EffectSpec('anthem', {"power": 1, "toughness": 0, "power_count": 'experience_counters_you_have', "toughness_count": 'experience_counters_you_have', "affects": {'zone': 'battlefield', 'of': 'you', 'filter': {'card_type': 'creature'}}})],
            raw_text='creatures you control get +1/+0 for each experience counter you have.',
        ),
    ]


register('Minthara, Merciless Soul', _minthara_merciless_soul)
