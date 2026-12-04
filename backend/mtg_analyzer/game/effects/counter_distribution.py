"""Announced counter pools use the same target shares as divided damage."""

import copy
from dataclasses import replace


class CounterDistributionMixin:
    @property
    def announce_trigger_division(self):
        return self.divided and self.target_spec is not None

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
        if not self.divided or self.target_spec is None:
            return False
        from .core import _apply_effects_partitioned
        from .existing_counter_kinds import _CounterKindChange, _receipt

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
        effects = [_CounterKindChange(_receipt(target), self.kind, source=self.source, amount=share)
                   for target, share in zip(picks, shares) if target is not None and share > 0]
        # RULE 608.2b / 122.1: illegal slots lose their share; replacements
        # and choices cannot redistribute it or lose the remaining recipients.
        depth, held = len(context.state.deferred_effects), context.state._batch_hold
        with context.state.simultaneous():
            _apply_effects_partitioned(effects, context, None, None, source=self.source)
            if context.state.pending_choice and not held:
                context.state.hold_batches()
                context.state.deferred_effects.insert(depth, {'kind': context.engine.DEFERRED_BATCH_END})
        return True
