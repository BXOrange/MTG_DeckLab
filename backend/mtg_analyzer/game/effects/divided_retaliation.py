"""Announced divided damage followed by simultaneous damage back."""
from __future__ import annotations

import copy

from .core import EffectRegistry
from .damage_draw import DealDamageEffect
from ..trigger_division import begin_division  # public compatibility import


class DividedRetaliationEffect(DealDamageEffect):
    announce_trigger_division = True

    def __init__(self):
        super().__init__(amount=0, target_kind="creature_including_self", optional=True, divided=True)
        self.announced_total = None

    @property
    def target_specs(self):
        from ..targeting import TargetSpec

        count = self.announced_total
        if count is None:
            count = max(0, int(getattr(self.source, "power", 0) or 0))
        return [TargetSpec(kind="creature_including_self", optional=True, count=count)]

    def announced_copy(self, state=None, event=None):
        frozen = copy.copy(self)
        visit = (event or {}).get("source_zone_incarnation", getattr(self.source, "zone_incarnation", None))
        source = self.source
        if state is not None and source is not None and source.zone_incarnation != visit:
            source = state.zone_visit_sources.get((source.instance_id, visit), source)
        frozen.announced_total = max(0, int(getattr(source, "power", 0) or 0))
        frozen.source_visit = visit
        frozen.amount = frozen.announced_total
        frozen.division = None
        return frozen

    def apply(self, context, targets=None):
        from ...models.game.game_object import Zone

        picks = list(targets or [])
        if self.division is None:
            return
        # RULE 608.2b: None slots keep illegal targets' original shares.
        dealer = self.source
        source_visit = getattr(self, "source_visit", context.resolving_source_incarnation)
        if dealer is not None and dealer.zone_incarnation != source_visit:
            dealer = context.state.zone_visit_sources.get((dealer.instance_id, source_visit), dealer)
        with context.state.simultaneous():
            for target, amount in zip(picks, self.division):
                if target is not None:
                    context.deal_damage(target, amount, dealer)
        if (self.source is None or self.source.zone != Zone.BATTLEFIELD
                or (source_visit is not None and self.source.zone_incarnation != source_visit)):
            return
        # RULE 120.4: measure all retaliators before the simultaneous damage
        # instruction, and before state-based actions destroy lethal creatures.
        back = [(target, max(0, int(target.power or 0))) for target in picks if target is not None]
        with context.state.simultaneous():
            for target, amount in back:
                context.deal_damage(self.source, amount, target)


EffectRegistry.register("divided_damage_then_retaliate", lambda p: DividedRetaliationEffect())
