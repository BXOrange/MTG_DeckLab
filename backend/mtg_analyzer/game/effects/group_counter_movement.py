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

    def __init__(self, group, kind=None, from_group=False, all_counters=False, minimum=0, source=None,
                 previous_subject=False):
        super().__init__(source)
        self.group, self.kind, self.from_group = group, kind, from_group
        #: "…onto that creature" (Slippery Bogbonder): the recipient is the object an earlier clause of this
        #: resolution targeted, not the source; the group donates to it (RULE 122.5, nothing targeted here).
        self.previous_subject = bool(previous_subject)
        self.all_counters = all_counters
        self.minimum = max(0, int(minimum))

    def apply(self, context, targets=None):
        from ..continuous import group_selector_objects

        player = _controller_of(self.source, context)
        source = self.source
        if self.previous_subject:
            # RULE 608.2b: the earlier clause's target, if it is still the same object on the battlefield.
            earlier = list(getattr(context, "previous_targets", []) or [])
            recipient = earlier[0] if earlier else None
            if recipient is None or recipient not in context.state.permanents():
                return
            members = group_selector_objects(context.state, player.id, self.group, src=source)
            donors, recipients = [obj for obj in members if obj is not recipient], [recipient]
        else:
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



class RemoveGroupCountersEffect(GameEffect):
    """Choose removal amounts across a battlefield pool before removing any counters."""

    def __init__(self, group, kind, maximum=None, exact=False, source=None):
        super().__init__(source)
        self.group, self.kind = group, kind
        self.maximum, self.exact = maximum, exact

    def apply(self, context, targets=None):
        from ..continuous import group_selector_objects

        player = _controller_of(self.source, context)
        if player is None:
            return
        members = group_selector_objects(context.state, player.id, self.group, src=self.source)
        pairs = [
            {'from': _visit(obj), 'available': obj.counters[self.kind], 'counter_kind': self.kind}
            for obj in members if obj.counters.get(self.kind, 0) > 0
        ]
        if pairs and (not self.exact or sum(pair["available"] for pair in pairs) >= self.maximum):
            _offer(context.engine, {
                'kind': 'group_counter_move', 'player_id': player.id, 'pairs': pairs,
                'allocations': [], 'remove': True, 'maximum': self.maximum, 'exact': self.exact,
            })


def _offer(rules, frame):
    from ..continuous import counters_prohibited_for

    used = Counter((tuple(frame['pairs'][i]['from']), frame['pairs'][i]['counter_kind']) for i in frame['allocations'])
    removing = frame.get('remove', False)
    options = []
    for i, pair in enumerate(frame['pairs']):
        donor = _object(rules.state, pair['from'])
        recipient = None if removing else _object(rules.state, pair['to'])
        if (donor is None or (not removing and recipient is None)
                or used[tuple(pair['from']), pair['counter_kind']] >= min(pair['available'], donor.counters.get(pair['counter_kind'], 0))
                or (recipient is not None and counters_prohibited_for(rules.state, recipient, pair['counter_kind']))):
            continue
        label = f"{pair['counter_kind']}: {donor.name}"
        if recipient is not None:
            label += f" → {recipient.name}"
        options.append({'id': str(i), 'label': label})
    if frame.get('exact'):
        options.append({'id': 'done', 'label': 'Überspringen'})
    elif len(frame['allocations']) >= frame.get('minimum', 0) or not options:
        options.append({'id': 'done', 'label': 'Fertig'})
    prompt = 'Welche Marken entfernen?' if removing else 'Welche Marken verschieben?'
    rules.open_choice({**frame, 'prompt': prompt, 'options': options})


@choice('group_counter_move', rule='122.5')
def _resume_group_counter_move(rules, frame, answer):
    if answer not in {option['id'] for option in frame['options']}:
        rules.open_choice(frame)
        raise ValueError('Ungültige Markenauswahl')
    if answer != 'done':
        frame = {**frame, 'allocations': [*frame['allocations'], int(answer)]}
        if len(frame['allocations']) != frame.get('maximum'):
            _offer(rules, frame)
            return
    allocation = Counter(frame['allocations'])
    if frame.get('remove'):
        if frame.get('exact') and sum(allocation.values()) != frame['maximum']:
            return
        _commit_removal(rules, frame, allocation)
    else:
        _commit(rules, frame, allocation)


def _commit_removal(rules, frame, allocation):
    removals = []
    for index, count in allocation.items():
        pair = frame['pairs'][index]
        donor = _object(rules.state, pair['from'])
        if donor is not None:
            kind = pair['counter_kind']
            take = min(count, max(0, donor.counters.get(kind, 0)))
            if take:
                removals.append((donor, kind, take))
    if frame.get('exact') and sum(take for _, _, take in removals) != frame['maximum']:
        return
    with rules.state.simultaneous():
        for donor, kind, take in removals:
            rules._remove_target_counters(donor, -take, kind, resuming=True)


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
