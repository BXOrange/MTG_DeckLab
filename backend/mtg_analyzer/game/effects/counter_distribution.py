"""Counter allocations at announcement or resolution."""

import copy
from collections import Counter
from dataclasses import replace

from ..continuations import choice
from .core import GameEffect


class CounterDistributionMixin:
    @property
    def announce_trigger_division(self):
        return self.divided and self.target_spec is not None and self.group_player is None

    def announced_copy(self, state=None, event=None):
        from .core import GameContext

        frozen = copy.copy(self)
        context = GameContext(state, None)
        context.trigger_event = event
        context.resolving_source_incarnation = (event or {}).get(
            'source_zone_incarnation', getattr(self.source, 'zone_incarnation', None))
        amount = self._measured(self.amount, context)
        if amount == 'x':
            # RULE 107.3m: a permanent's ETB ability reads its cast X.
            amount = getattr(self.source, 'x_paid', 0)
        frozen.amount = frozen.announced_total = max(0, int(amount))
        frozen.division = None
        if frozen.target_spec is not None:
            spec = frozen.target_spec
            maximum = (frozen.announced_total if spec.any_number else
                       min(spec.effective_count, frozen.announced_total))
            frozen.target_spec = replace(
                spec, count=maximum if spec.any_number else spec.count,
                count_max=maximum if spec.count_max is not None else None,
                any_number=False,
            )
        return frozen

    def _apply_counter_distribution(self, context, targets, amount):
        if not self.divided:
            return False
        from .existing_counter_kinds import _receipt

        if self.group is not None or self.previous_subject and self.target_spec is None:
            self._choose_counter_distribution(context, targets, amount)
            return True
        if self.target_spec is None:
            return False

        picks = list(targets or [])
        if self.division is None:
            if self.division_required and len(picks) > 1:
                raise ValueError('counter shares must be announced before resolution')
            # A single recipient has exactly one possible allocation. Retain
            # the legacy even default for explicitly unannounced low-level use.
            base, extra = divmod(amount, len(picks)) if picks else (0, 0)
            shares = [base + (index < extra) for index in range(len(picks))]
        else:
            shares = self.division
        if len(shares) != len(picks):
            raise ValueError('counter shares must retain their original target slots')
        _place_shares(context, self.source, self.kind, (
            (_receipt(target), share) for target, share in zip(picks, shares) if target is not None and share > 0
        ), remove_at=self.remove_allocated_at)
        return True

    def _choose_counter_distribution(self, context, targets, amount):
        from ..continuous import group_selector_objects
        from .core import _controller_of
        from .existing_counter_kinds import _receipt

        player = _controller_of(self.source, context)
        if not isinstance(amount, int) or amount <= 0 or player is None:
            return
        if self.group is not None:
            owner = player
            if self.group_player is not None:
                owner = targets[0] if targets else None
                if owner is None:
                    return
            candidates = group_selector_objects(context.state, owner.id, self.group, src=self.source)
        else:
            candidates = context.previous_targets
        permanents = context.state.permanents()
        recipients = list(dict.fromkeys(
            obj for obj in candidates if obj in permanents and (not self.group_other or obj is not self.source)
        ))
        visit = context.resolving_source_incarnation
        source = self.source
        # RULE 400.7: "it and any number" includes the original source
        # if it is still here. A new visit can qualify only through the group.
        required = (self.include_required_source and source in permanents
                    and (visit is None or visit == source.zone_incarnation))
        if required and source not in recipients:
            recipients.insert(0, source)
        selected = [recipients.index(source)] if required else []
        if required and len(recipients) == 1:
            _place_shares(context, source, self.kind, [(_receipt(source), amount)])
            return
        if recipients:
            frame = {
                'kind': 'counter_distribution',
                'player_id': player.id,
                'source_id': getattr(source, 'instance_id', None),
                'counter_kind': self.kind,
                'remaining': amount - len(selected),
                'recipients': [_receipt(obj) for obj in recipients],
                'selected': selected,
            }
            if frame['remaining']:
                _offer_distribution(context.engine, frame)
            else:
                _finish_distribution(context.engine, frame)


def _offer_distribution(rules, frame):
    from .existing_counter_kinds import _recipient

    options = [
        {'id': str(index), 'label': obj.name}
        for index, receipt in enumerate(frame['recipients'])
        if (obj := _recipient(rules.state, receipt)) is not None
    ]
    if not options:
        return
    if not frame['selected']:
        options.append({'id': 'none', 'label': 'Keine'})
    rules.open_choice({
        **frame,
        'prompt': f"Verbleibende Marken ({frame['counter_kind']}): {frame['remaining']}",
        'options': options,
    })


@choice('counter_distribution', rule='608.2d')
def _resume_counter_distribution(rules, frame, answer):
    if answer not in {option['id'] for option in frame['options']}:
        rules.open_choice(frame)
        raise ValueError('Ungültiger Empfänger')
    if answer == 'none':
        return
    frame = {**frame, 'selected': [*frame['selected'], int(answer)], 'remaining': frame['remaining'] - 1}
    if frame['remaining']:
        _offer_distribution(rules, frame)
        return
    _finish_distribution(rules, frame)


def _finish_distribution(rules, frame):
    source = rules.state.find_object(frame['source_id'])
    _place_shares(rules.context, source, frame['counter_kind'], (
        (frame['recipients'][i], count) for i, count in Counter(frame['selected']).items()
    ))
    rules.context.recompute()


def schedule_counter_removal(context, source, step, placements):
    from ...models.game.game_state import DelayedTrigger
    from .core import _controller_of
    from .existing_counter_kinds import _CounterKindChange

    if not placements:
        return
    effects = [
        _CounterKindChange({'instance_id': iid, 'visit': visit}, kind, source=source, amount=-amount)
        for iid, visit, kind, amount in placements
    ]
    context.state.delayed_triggers.append(DelayedTrigger(
        _controller_of(source, context).id, step, effects, scope='any',
        description='Remove the counters placed by this effect',
    ))


class _ScheduleAllocatedCounterRemoval(GameEffect):
    """RULE 603.7c: one delayed ability remembers the actual placements and zone visits."""

    def __init__(self, source, step, placements):
        super().__init__(source)
        self.step = step
        self.placements = placements

    def apply(self, context, targets=None):
        schedule_counter_removal(context, self.source, self.step, self.placements)


def _place_shares(context, source, kind, shares, *, remove_at=None):
    from .core import _apply_effects_partitioned
    from .existing_counter_kinds import _CounterKindChange

    placements = [] if remove_at else None
    effects = [_CounterKindChange(receipt, kind, source=source, amount=share, placement_log=placements)
               for receipt, share in shares]
    if remove_at:
        effects.append(_ScheduleAllocatedCounterRemoval(source, remove_at, placements))
    # RULE 608.2b / 122.1: illegal slots lose their shares. Replacement
    # choices preserve both the other shares and the simultaneous batch.
    depth, held = len(context.state.deferred_effects), context.state._batch_hold
    with context.state.simultaneous():
        _apply_effects_partitioned(effects, context, None, None, source=source)
        if context.state.pending_choice and not held:
            context.state.hold_batches()
            context.state.deferred_effects.insert(depth, {'kind': context.engine.DEFERRED_BATCH_END})
