"""Changes to the existing kinds of counters on one permanent or player."""

from __future__ import annotations

from .core import GameEffect, _apply_effects_partitioned, _controller_of
from ..continuations import choice
from ..targeting import TargetSpec
from ..counter_kinds import counter_totals
from .. import effect_conditions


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


class ExistingCounterKindsEffect(GameEffect):
    """Add one of every existing kind, choose one kind, or adjust each kind.

    The kinds are measured once on resolution (RULE 608.2h); counter
    replacements and the continuation for each kind use ordinary effects.
    """

    def __init__(self, target_kind='permanent', choose_kind=False, choose_delta=False, source=None,
                 counter_group=None, recipient_group=None, exclude_chosen=False, only_missing=False,
                 counter_source='target', recipient_subject=None, copy_amounts=False):
        super().__init__(source)
        self.target_spec = TargetSpec(kind=target_kind) if target_kind else None
        self.choose_kind, self.choose_delta = choose_kind, choose_delta
        self.counter_group, self.recipient_group = counter_group, recipient_group
        self.exclude_chosen, self.only_missing = exclude_chosen, only_missing
        self.counter_source, self.recipient_subject = counter_source, recipient_subject
        self.copy_amounts = copy_amounts

    def apply(self, context, targets=None):
        from ..continuous import group_selector_objects

        player = _controller_of(self.source, context)
        if self.counter_group:
            donors = group_selector_objects(context.state, player.id, self.counter_group, src=self.source)
        else:
            donor = effect_conditions.subject_of(self.counter_source, context, self.source, targets)
            donors = [donor] if donor is not None else []
        if self.recipient_group:
            recipients = group_selector_objects(context.state, player.id, self.recipient_group, src=self.source)
        else:
            obj = effect_conditions.subject_of(self.recipient_subject or 'target', context, self.source, targets)
            recipients = [obj] if obj is not None else []
        recipients = [_receipt(obj) for obj in recipients]
        if not recipients:
            return
        choices = {}
        for i, donor in enumerate(donors):
            counters = counter_totals(effect_conditions.source_counters(context, self.source)
                                      if self.counter_source in ('source', 'self') and not self.counter_group
                                      else donor)
            for kind, amount in sorted(counters.items()):
                if amount <= 0:
                    continue
                key = f'{i}:{kind}' if self.counter_group else kind
                choices[key] = {'counter_kind': kind, 'counter_source': _receipt(donor),
                                'amount': amount if self.copy_amounts else 1}
        if not choices:
            return
        frame = {
            'kind': 'existing_counter_kind', 'player_id': player.id,
            'source_id': getattr(self.source, 'instance_id', None), 'recipients': recipients,
            'exclude_chosen': self.exclude_chosen, 'only_missing': self.only_missing,
            'choices': choices,
        }
        if self.choose_kind:
            context.engine.open_choice({
                **frame,
                'prompt': 'Welche Markenart vermehren?',
                'options': [{'id': key, 'label': (
                    f"{donors[int(key.split(':', 1)[0])].name}: {item['counter_kind']}"
                    if self.counter_group else item['counter_kind'])} for key, item in choices.items()],
            })
            return
        _apply_changes(context.engine, frame, list(choices.values()), self.choose_delta, self.source)


def _apply_changes(rules, frame, selected, choose_delta=False, source=None):
    source = source if source is not None else rules.state.find_object(frame['source_id'])
    effects = [_CounterKindChange(receipt, item['counter_kind'], choose_delta, source,
                                 amount=item['amount'], only_missing=frame['only_missing'])
               for item in selected for receipt in frame['recipients']
               if not frame['exclude_chosen'] or receipt != item['counter_source']]
    # RULE 608.2c: one instruction places these counters simultaneously,
    # retaining the batch while a replacement effect asks for an order.
    depth, held = len(rules.state.deferred_effects), rules.state._batch_hold
    with rules.state.simultaneous():
        _apply_effects_partitioned(effects, rules.context, None, None, source=source)
        if rules.state.pending_choice and not held:
            rules.state.hold_batches()
            rules.state.deferred_effects.insert(depth, {'kind': rules.DEFERRED_BATCH_END})


class _CounterKindChange(GameEffect):
    def __init__(self, recipient, kind, choose_delta=False, source=None, amount=1, only_missing=False, placement_log=None):
        super().__init__(source)
        self.recipient, self.kind, self.choose_delta, self.amount = recipient, kind, choose_delta, amount
        self.only_missing = only_missing
        self.placement_log = placement_log

    def apply(self, context, targets=None):
        obj = _recipient(context.state, self.recipient)
        if obj is None or self.only_missing and counter_totals(obj).get(self.kind, 0) > 0:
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
            context.engine.add_counters(obj, self.amount, self.kind, source=self.source,
                                        placement_log=self.placement_log)


@choice('existing_counter_kind', rule='122.1')
def _resume_existing_counter_kind(rules, frame, answer):
    if answer not in {option['id'] for option in frame['options']}:
        rules.open_choice(frame)
        raise ValueError('Ungültige Markenart')
    selected = frame['choices'][answer]
    if _recipient(rules.state, selected['counter_source']) is not None:
        _apply_changes(rules, frame, [selected])


@choice('existing_counter_delta', rule='122.1')
def _resume_existing_counter_delta(rules, frame, answer):
    if answer not in ('add', 'remove'):
        rules.open_choice(frame)
        raise ValueError('Ungültige Markenauswahl')
    source = rules.state.find_object(frame['source_id'])
    _CounterKindChange(frame['recipient'], frame['counter_kind'], source=source,
                       amount=1 if answer == 'add' else -1).apply(rules.context)
