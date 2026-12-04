"""Printed and granted Decayed use the same attack-trigger builder."""

from ...models.game.events import EventType
from ..effects.core import TriggeredAbility
from ..effects.choices_actions import CreateDelayedTriggerEffect


def triggered_abilities(obj, spec, n):
    from .core import _self_only_condition

    # RULE 702.147a / 603.7c: resolving the attack trigger arms an end-of-
    # combat sacrifice for this exact visit, independent of later ability loss.
    return [TriggeredAbility(
        trigger_event=EventType.ATTACKS,
        condition=_self_only_condition(obj.instance_id),
        effects=[CreateDelayedTriggerEffect(
            step='end_combat', scope='any', capture='self',
            effects=[{'type': 'sacrifice_specific', 'params': {'controlled_only': True}}],
            source=obj, description='Decayed',
        )],
        source=obj, description='Decayed',
    )]
