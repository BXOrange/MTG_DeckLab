"""Untargeted, player-allocated counter moves (RULE 122.5)."""

from __future__ import annotations

from collections import Counter

from .core import GameEffect, _apply_effects_partitioned, _controller_of
from ..continuations import choice
from ..counter_kinds import counter_totals


def _visit(obj):
    return [obj.instance_id, obj.zone_incarnation]


def _object(state, visit):
    obj = state.find_object(visit[0])
    return obj if obj in state.permanents() and obj.zone_incarnation == visit[1] else None


class MoveGroupCountersEffect(GameEffect):
    """Allocate any number between one source and a group, or the reverse.

    Recipients are chosen at resolution, without targeting. All allocations
    are chosen before moving anything; the frame contains only cloneable IDs
    and zone visits. New counters from replacement effects cannot be moved
    again by this instruction.
    """

    def __init__(self, group, kind=None, from_group=False, all_counters=False, minimum=0, source=None):
        super().__init__(source)
        self.group, self.kind, self.from_group = group, kind, from_group
        self.all_counters = all_counters
        self.minimum = max(0, int(minimum))

    def apply(self, context, targets=None):
        from ..continuous import group_selector_objects

        player = _controller_of(self.source, context)
        source = self.source
        if source not in context.state.permanents():
            return
        visit = context.resolving_source_incarnation
        if visit is not None and source.zone_incarnation != visit:
            return  # RULE 400.7: the named source has left this zone visit.
        members = group_selector_objects(context.state, player.id, self.group, src=source)
        members = [obj for obj in members if obj is not source]
        donors, recipients = (members, [source]) if self.from_group else ([source], members)
        pairs = []
        for donor in donors:
            kinds = [self.kind] if self.kind else list(counter_totals(donor))
            for kind in kinds:
                amount = max(0, donor.counters.get(kind, 0))
                if not amount:
                    continue
                for recipient in recipients:
                    pairs.append({'from': _visit(donor), 'to': _visit(recipient), 'available': amount, 'counter_kind': kind})
        if not pairs:
            return
        frame = {
            'kind': 'group_counter_move', 'player_id': player.id,
            'source_id': source.instance_id, 'counter_kind': self.kind,
            'pairs': pairs, 'allocations': [],
            'minimum': self.minimum,
        }
        if self.all_counters:
            _commit(context.engine, frame, {i: pair['available'] for i, pair in enumerate(pairs)})
        else:
            _offer(context.engine, frame)


def _offer(rules, frame):
    from ..continuous import counters_prohibited_for

    used = Counter((tuple(frame['pairs'][i]['from']), frame['pairs'][i]['counter_kind']) for i in frame['allocations'])
    options = []
    for i, pair in enumerate(frame['pairs']):
        donor, recipient = _object(rules.state, pair['from']), _object(rules.state, pair['to'])
        if (donor is None or recipient is None
                or used[tuple(pair['from']), pair['counter_kind']] >= min(pair['available'], donor.counters.get(pair['counter_kind'], 0))
                or counters_prohibited_for(rules.state, recipient, pair['counter_kind'])):
            continue
        options.append({'id': str(i), 'label': f"{pair['counter_kind']}: {donor.name} → {recipient.name}"})
    if len(frame['allocations']) >= frame.get('minimum', 0) or not options:
        options.append({'id': 'done', 'label': 'Fertig'})
    rules.open_choice({**frame, 'prompt': 'Welche Marken verschieben?', 'options': options})


@choice('group_counter_move', rule='122.5')
def _resume_group_counter_move(rules, frame, answer):
    if answer not in {option['id'] for option in frame['options']}:
        rules.open_choice(frame)
        raise ValueError('Ungültige Markenauswahl')
    if answer != 'done':
        _offer(rules, {**frame, 'allocations': [*frame['allocations'], int(answer)]})
        return
    _commit(rules, frame, Counter(frame['allocations']))


def _commit(rules, frame, allocation):
    source = rules.state.find_object(frame['source_id'])
    moves = [_CounterMove(frame['pairs'][i], count, frame['pairs'][i]['counter_kind'], source)
             for i, count in allocation.items()]
    depth = len(rules.state.deferred_effects)
    held = rules.state._batch_hold
    with rules.state.simultaneous():
        _apply_effects_partitioned(moves, rules.context, None, None, source=source)
        if rules.state.pending_choice and not held:
            rules.state.hold_batches()
            rules.state.deferred_effects.insert(depth, {'kind': rules.DEFERRED_BATCH_END})


class _CounterMove(GameEffect):
    def __init__(self, pair, amount, kind, source):
        super().__init__(source)
        self.pair, self.amount, self.kind = pair, amount, kind

    def apply(self, context, targets=None):
        from ..continuous import counters_prohibited_for

        donor, recipient = _object(context.state, self.pair['from']), _object(context.state, self.pair['to'])
        if donor is None or recipient is None or counters_prohibited_for(context.state, recipient, self.kind):
            return  # RULE 122.5: an impossible placement also prevents removal.
        amount = min(self.amount, donor.counters.get(self.kind, 0))
        if amount > 0:
            context.add_counters(donor, -amount, self.kind, source=self.source)
            context.add_counters(recipient, amount, self.kind, source=self.source)
