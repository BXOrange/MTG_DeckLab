"""Changes to the existing kinds of counters on one permanent or player."""

from __future__ import annotations

from .core import GameEffect, _apply_effects_partitioned, _controller_of
from ..continuations import choice
from ..targeting import TargetSpec
from ..counter_kinds import counter_totals


def _recipient(state, receipt):
    if 'player_id' in receipt:
        obj = state.player_by_id(receipt['player_id'])
        return obj if not obj.has_lost else None
    obj = state.find_object(receipt['instance_id'])
    return obj if obj in state.permanents() and obj.zone_incarnation == receipt['visit'] else None


def _receipt(obj):
    if hasattr(obj, 'instance_id'):
        return {'instance_id': obj.instance_id, 'visit': obj.zone_incarnation}
    return {'player_id': obj.id}


def _kinds(obj):
    return sorted(kind for kind, amount in counter_totals(obj).items() if amount > 0)


class ExistingCounterKindsEffect(GameEffect):
    """Add one of every existing kind, choose one kind, or adjust each kind.

    The kinds are measured once on resolution (RULE 608.2h); counter
    replacements and the continuation for each kind use ordinary effects.
    """

    def __init__(self, target_kind='permanent', choose_kind=False, choose_delta=False, source=None):
        super().__init__(source)
        self.target_spec = TargetSpec(kind=target_kind)
        self.choose_kind, self.choose_delta = choose_kind, choose_delta

    def apply(self, context, targets=None):
        obj = targets[0] if targets else None
        if obj is None:
            return
        kinds = _kinds(obj)
        if not kinds:
            return
        recipient = _receipt(obj)
        if self.choose_kind:
            context.engine.open_choice({
                'kind': 'existing_counter_kind', 'player_id': _controller_of(self.source, context).id,
                'source_id': getattr(self.source, 'instance_id', None), 'recipient': recipient,
                'prompt': 'Welche Markenart vermehren?',
                'options': [{'id': kind, 'label': kind} for kind in kinds],
            })
            return
        effects = [_CounterKindChange(recipient, kind, self.choose_delta, self.source) for kind in kinds]
        _apply_effects_partitioned(effects, context, None, None, source=self.source)


class _CounterKindChange(GameEffect):
    def __init__(self, recipient, kind, choose_delta=False, source=None, amount=1):
        super().__init__(source)
        self.recipient, self.kind, self.choose_delta, self.amount = recipient, kind, choose_delta, amount

    def apply(self, context, targets=None):
        obj = _recipient(context.state, self.recipient)
        if obj is None:
            return
        if self.choose_delta:
            context.engine.open_choice({
                'kind': 'existing_counter_delta', 'player_id': _controller_of(self.source, context).id,
                'source_id': getattr(self.source, 'instance_id', None), 'recipient': self.recipient,
                'counter_kind': self.kind, 'prompt': f'{self.kind}: Marke hinzufügen oder entfernen?',
                'options': [{'id': 'add', 'label': '+1'}, {'id': 'remove', 'label': '−1'}],
            })
        elif 'player_id' in self.recipient:
            context.add_player_counters(obj, self.amount, self.kind, source=self.source)
        else:
            context.add_counters(obj, self.amount, self.kind, source=self.source)


@choice('existing_counter_kind', rule='122.1')
def _resume_existing_counter_kind(rules, frame, answer):
    if answer not in {option['id'] for option in frame['options']}:
        rules.open_choice(frame)
        raise ValueError('Ungültige Markenart')
    source = rules.state.find_object(frame['source_id'])
    _CounterKindChange(frame['recipient'], answer, source=source).apply(rules.context)


@choice('existing_counter_delta', rule='122.1')
def _resume_existing_counter_delta(rules, frame, answer):
    if answer not in ('add', 'remove'):
        rules.open_choice(frame)
        raise ValueError('Ungültige Markenauswahl')
    source = rules.state.find_object(frame['source_id'])
    _CounterKindChange(frame['recipient'], frame['counter_kind'], source=source,
                       amount=1 if answer == 'add' else -1).apply(rules.context)
