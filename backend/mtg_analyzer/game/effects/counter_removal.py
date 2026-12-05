"""Counter removal and chosen removal quantities (RULE 122)."""
from __future__ import annotations

from .core import GameEffect
from ..counter_kinds import counter_totals
from ._runtime import install, register

install(globals())

class RemoveCountersEffect(GameEffect):
    """Strip counters from a target permanent (Vampire Hexmage-shaped:
    "Remove all counters from target permanent") or from every permanent on
    the battlefield (Oblivion Stone/Aether Snap/Thief of Blood-shaped:
    "Remove all counters from all permanents") — the unconditional "all"
    shape, ``max_count=None``. Goes through `context.add_counters` with a
    negative amount per kind (not a raw dict mutation), the same idiom
    `ProliferateEffect` uses, so a counter-removed trigger still fires
    correctly (RULE 122's `add_counters` already treats a non-positive
    amount as removal, bypassing replacement effects, which only ever apply
    to counters being *added*).

    ``max_count`` (Glissa Sunslayer/Heartless Act/Render Inert-shaped
    "remove up to N counters from target permanent/creature") switches to a
    genuinely different, interactive **chosen**-quantity shape instead:
    resolution opens a `pending_choice` (`RulesEngine.
    _request_remove_counters_choice`) asking how many (0..min(max_count,
    counters present)), then — only if the target carries 2+ counter kinds —
    which kind to remove one at a time, mirroring `_request_search`'s
    "open a choice, the engine's `resolve_*_choice` finishes it" shape
    rather than doing anything synchronously here.

    ``exact_count`` removes a fixed total across all counter kinds. It skips
    the amount choice, but retains the resolving controller's kind choice
    (Thrull Parasite, Medicine Runner, Spinal Parasite; RULE 608.2d).
    """

    def __init__(
        self,
        target_kind: Optional[str] = None,
        source: Optional["GameObject"] = None,
        max_count: Optional[int] = None,
        draw_per_removed: bool = False,
        self_only: bool = False,
        kind: Optional[str] = None,
        keep: int = 0,
        count: Optional[int] = None,
        previous_subject: bool = False,
        exact_count: Optional[int] = None,
        optional: bool = False,
    ) -> None:
        super().__init__(source)
        self.exact_count = (exact_count if isinstance(exact_count, (str, dict)) else
                            max(0, int(exact_count)) if exact_count is not None else None)
        self.max_count = max_count
        self.previous_subject = previous_subject
        #: "Remove a menace counter from ~." (MEC-108, RULE 122.1/701 — a keyword-counter payoff
        #: cost-as-effect) — remove up to exactly this many of ``kind`` (none is a no-op, nothing
        #: is owed), unlike every other mode's "strip them all". ``None`` keeps "all".
        self.count = (count if isinstance(count, (str, dict)) else
                      max(0, int(count)) if count is not None else None)
        #: "Remove all counters from target … . Draw a card for each counter
        #: removed this way." (Nexus Mentality, PAR-60) — the controller
        #: draws N, where N is the positive-counter total actually stripped.
        self.draw_per_removed = bool(draw_per_removed)
        #: RULE 303.4m: "remove a counter from enchanted creature" names the host without targeting it.
        self.attached_host = target_kind == "attached_permanent"
        self.target_spec = (TargetSpec(kind=target_kind, optional=optional)
                            if target_kind is not None and not self.attached_host else None)
        #: "Remove all charge counters from ~." (Coalition Relic/Ventifact
        #: Bottle, PAR-66) — untargeted (RULE 115 never applies to an
        #: ability naming its own source), unlike ``target_spec`` above.
        self.self_only = bool(self_only)
        #: Restrict the strip to one named counter kind (RULE 122.1a) rather
        #: than every kind the object happens to carry — without this, a
        #: permanent that also carries an unrelated counter type would lose
        #: those too. ``None`` keeps every other mode's original "strip
        #: everything" behaviour unchanged.
        self.kind = kind
        #: "Remove all but one +1/+1 counter from it." (Lily Bowen, Raging
        #: Grandma, PAR-67) — a *partial*-removal count, unlike this
        #: effect's other "strip everything of the kind" modes. Only
        #: meaningful alongside ``kind`` (which counter type to leave a
        #: remainder of); ``0`` keeps every other mode's original
        #: "strip everything" behaviour unchanged.
        self.keep = max(0, int(keep))

    def _strip(self, context: GameContext, obj: "GameObject") -> int:
        removed = 0
        for kind in counter_totals(obj):
            if self.kind is not None and kind != self.kind:
                continue
            amount = obj.counters.get(kind, 0)
            if not amount:
                continue
            to_remove = amount
            if self.count is not None and amount > 0:
                to_remove = min(amount, max(0, self._measured(self.count, context, [obj])))
            elif self.keep and amount > 0:
                to_remove = amount - self.keep
                if to_remove <= 0:
                    continue
            if to_remove > 0:
                removed += to_remove
            context.add_counters(obj, -to_remove, kind)
        return removed

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if (self.self_only and self.source is not None and context.resolving_source_incarnation is not None
                and self.source.zone_incarnation != context.resolving_source_incarnation):
            return  # RULE 400.7: the source's later zone visit is a different object.
        if self.attached_host:
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            if host is not None and host in context.state.permanents():
                context.counters_removed_this_way += self._strip(context, host)
            return
        if self.exact_count is not None:
            # RULE 608.2d: the resolving ability's controller chooses the kind.
            if self.self_only:
                target = self.source
            elif self.previous_subject:
                target = next((obj for obj in context.previous_targets if obj in context.state.permanents()), None)
            else:
                target = targets[0] if targets else None
            if target is not None:
                context.engine._continue_remove_counters(
                    target, self._measured(self.exact_count, context, targets), _controller_of(self.source, context)
                )
            return
        if self.previous_subject:
            with context.state.simultaneous():
                for obj in context.previous_targets:
                    if obj in context.state.battlefield:
                        context.counters_removed_this_way += self._strip(context, obj)
            return
        if self.max_count is not None:
            target = targets[0] if targets else None
            if target is not None:
                context.engine._request_remove_counters_choice(
                    target, self._measured(self.max_count, context, targets), _controller_of(self.source, context),
                    counter_kind=self.kind,
                )
            return
        if self.self_only:
            if self.source is not None:
                context.counters_removed_this_way += self._strip(context, self.source)
            return
        if self.target_spec is not None:
            target = targets[0] if targets else None
            if target is not None:
                removed = self._strip(context, target)
                # PAR-66: `GameContext.counters_removed_this_way` — a
                # following effect's own "for each counter removed this
                # way" (Coalition Relic/Ventifact Bottle/Lily Bowen/Garnet).
                context.counters_removed_this_way += removed
                if self.draw_per_removed and removed > 0:
                    caster = _controller_of(self.source, context)
                    if caster is not None:
                        context.draw(caster, removed)
            return
        for obj in list(context.state.battlefield):
            context.counters_removed_this_way += self._strip(context, obj)


register(globals())
