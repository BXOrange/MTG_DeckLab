"""Copy the kind and quantity of a counter-placement event (RULE 122.6)."""

from .core import GameEffect, _apply_effects_partitioned
from ..targeting import TargetSpec
from ..counter_kinds import placement_recipient_matches


class CopyPlacedCountersEffect(GameEffect):
    def __init__(self, source=None, target_kind=None, optional=False, other=False,
                 one_each=False, original_placer=False, recipient_filter=None):
        super().__init__(source)
        self.target_spec = TargetSpec(kind=target_kind, optional=optional, exclude_source=other) if target_kind else None
        self.other = other
        self.one_each = one_each
        self.original_placer = original_placer
        self.recipient_filter = recipient_filter

    def apply(self, context, targets=None):
        event = context.trigger_event or {}
        if self.recipient_filter is not None and not placement_recipient_matches(
                context, event, self.recipient_filter, self.source):
            return
        kind, amount = event.get('kind'), event.get('amount', 0)
        counters = event.get('counters') or ({kind: amount} if isinstance(kind, str) else {})
        if not counters:
            return
        if self.target_spec:
            recipients = (targets or [])[:1]
        else:
            recipients = [self.source] if self.source is not None else []
        placer_id = (event.get('source_controller_id') if self.original_placer else
                     context.resolving_controller_id or getattr(self.source, 'controller_id', None))
        if self.original_placer and placer_id is None:
            return
        effects = []
        for obj in recipients:
            if obj not in context.state.permanents() or self.other and obj is self.source:
                continue
            # RULE 400.7: a source that blinked since triggering is a new object.
            visit = context.resolving_source_incarnation
            if obj is self.source and visit is not None and obj.zone_incarnation != visit:
                continue
            for kind, amount in counters.items():
                if isinstance(amount, int) and amount > 0:
                    effects.append(_PlaceCounter(obj.instance_id, obj.zone_incarnation,
                                                 kind, 1 if self.one_each else amount,
                                                 self.source, placer_id))
        # RULE 608.2c: all kinds are placed together, including after a
        # replacement-order choice. The ordinary continuation owns the tail.
        rules = context.engine
        depth, held = len(context.state.deferred_effects), context.state._batch_hold
        with context.state.simultaneous():
            _apply_effects_partitioned(effects, context, None, None, source=self.source)
            if context.state.pending_choice and not held:
                context.state.hold_batches()
                context.state.deferred_effects.insert(depth, {'kind': rules.DEFERRED_BATCH_END})


class _PlaceCounter(GameEffect):
    def __init__(self, instance_id, visit, kind, amount, source, placer_id):
        super().__init__(source)
        self.instance_id, self.visit = instance_id, visit
        self.kind, self.amount, self.placer_id = kind, amount, placer_id

    def apply(self, context, targets=None):
        obj = context.state.find_object(self.instance_id)
        if obj in context.state.permanents() and obj.zone_incarnation == self.visit:
            context.engine.add_counters(obj, self.amount, self.kind,
                                        source=self.source, placer_id=self.placer_id)
