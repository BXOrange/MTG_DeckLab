"""Counter allocations at announcement or resolution."""

import copy
from collections import Counter
from dataclasses import replace

from ..continuations import choice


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
        ))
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
        if recipients:
            _offer_distribution(context.engine, {
                'kind': 'counter_distribution',
                'player_id': player.id,
                'source_id': getattr(self.source, 'instance_id', None),
                'counter_kind': self.kind,
                'remaining': amount,
                'recipients': [_receipt(obj) for obj in recipients],
                'selected': [],
            })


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
    source = rules.state.find_object(frame['source_id'])
    _place_shares(rules.context, source, frame['counter_kind'], (
        (frame['recipients'][i], count) for i, count in Counter(frame['selected']).items()
    ))
    rules.context.recompute()


def _place_shares(context, source, kind, shares):
    from .core import _apply_effects_partitioned
    from .existing_counter_kinds import _CounterKindChange

    effects = [_CounterKindChange(receipt, kind, source=source, amount=share) for receipt, share in shares]
    # RULE 608.2b / 122.1: illegal slots lose their shares. Replacement
    # choices preserve both the other shares and the simultaneous batch.
    depth, held = len(context.state.deferred_effects), context.state._batch_hold
    with context.state.simultaneous():
        _apply_effects_partitioned(effects, context, None, None, source=source)
        if context.state.pending_choice and not held:
            context.state.hold_batches()
            context.state.deferred_effects.insert(depth, {'kind': context.engine.DEFERRED_BATCH_END})
