"""Targeted counter movement and its resumable kind/amount selection."""
from __future__ import annotations

from .core import GameEffect
from ..counter_kinds import counter_totals
from .group_counter_movement import _commit as _commit_moves
from ._runtime import install, register

install(globals())

class MoveCountersEffect(GameEffect):
    """"Move a counter from target permanent you control onto a second
    target permanent." (Nesting Grounds, Fractal Harness, Ozolith-adjacent)
    — RULE 122.5: one counter is removed from the first target and put on
    the second (the placement fires "whenever a counter is put on" triggers
    normally; the removal, being a non-positive `add_counters`, does not).

    Kind and amount choices precede one simultaneous move batch. Zone
    visits and the chosen allocation survive suspension and cloning.
    """

    def __init__(
        self,
        source_target_kind: str = "permanent_you_control",
        dest_target_kind: str = "permanent",
        count: int = 1,
        source: Optional["GameObject"] = None,
        move_all_kinds: bool = False,
        any_number: bool = False,
        choose_kind: bool = False,
        kind: Optional[str] = None,
        source_is_self: bool = False,
        dest_is_self: bool = False,
        minimum: int = 0,
        each_kind: bool = False,
        exclude_existing_dest: bool = False,
    ) -> None:
        super().__init__(source)
        self.count = count if isinstance(count, (str, dict)) else int(count)
        #: "Move a **+1/+1** counter …" (PAR-221) — only counters of this kind move; ``None`` keeps the
        #: first-kind-by-iteration reading above.
        self.kind = kind
        self.minimum = max(0, int(minimum))
        self.each_kind, self.exclude_existing_dest = bool(each_kind), bool(exclude_existing_dest)
        #: "Move a counter from ~ onto target creature" / "from target creature onto ~": the named source
        #: is one end of the move and is never targeted (RULE 115.1), so only the other end is announced.
        self.source_is_self, self.dest_is_self = bool(source_is_self), bool(dest_is_self)
        #: "Move **all** counters from target … onto another target …."
        #: (Nexus Mentality, PAR-60) — every counter of every kind, not just
        #: ``count`` of the first kind.
        self.move_all_kinds = bool(move_all_kinds)
        self.any_number, self.choose_kind = bool(any_number), bool(choose_kind)
        if self.source_is_self:
            self.target_spec = TargetSpec(kind=dest_target_kind)
        elif self.dest_is_self:
            self.target_spec = TargetSpec(kind=source_target_kind)
        else:
            self.target_spec = TargetSpec(kind=source_target_kind)
            self.extra_target_specs = (TargetSpec(kind=dest_target_kind, distinct_from_others=True),)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        picks = list(targets or [])
        if self.source_is_self:
            src, dst = self.source, (picks[0] if picks else None)
        elif self.dest_is_self:
            src, dst = (picks[0] if picks else None), self.source
        else:
            src = picks[0] if picks else None
            dst = picks[1] if len(picks) > 1 else None
        if src is None or dst is None or src is dst:
            return
        if src not in context.state.permanents() or dst not in context.state.permanents():
            return
        visit = context.resolving_source_incarnation
        if (self.source_is_self or self.dest_is_self) and visit is not None and self.source.zone_incarnation != visit:
            return
        from ..continuous import counters_prohibited_for
        available = {k: n for k, n in counter_totals(src).items() if n > 0 and (self.kind is None or k == self.kind)}
        available = {k: n for k, n in available.items() if not counters_prohibited_for(context.state, dst, k)
                     and (not self.exclude_existing_dest or dst.counters.get(k, 0) <= 0)}
        if not available:
            return  # RULE 122.5: an impossible placement prevents removal too.
        amount = max(0, self._measured(self.count, context, targets))
        if not (self.move_all_kinds or self.each_kind or self.any_number) and amount <= 0:
            return
        if self.any_number or (not self.move_all_kinds and not self.each_kind and self.kind is None and len(available) > 1):
            _offer_counter_move(context.engine, {
                "kind": "move_counter_selection", "player_id": _controller_of(self.source, context).id,
                "source_id": getattr(self.source, "instance_id", None),
                "from_id": src.instance_id, "to_id": dst.instance_id,
                "from_visit": src.zone_incarnation, "to_visit": dst.zone_incarnation,
                "available": available, "selected": {},
                "minimum": self.minimum if self.any_number else 0,
                "limit": None if self.any_number else min(amount, sum(available.values())),
            })
            return
        selected = ({kind: 1 if self.each_kind else n for kind, n in available.items()}
                    if self.move_all_kinds or self.each_kind else
                    {next(iter(available)): min(amount, next(iter(available.values())))})
        _apply_selected(context.engine, {
            'source_id': getattr(self.source, 'instance_id', None),
            'from_id': src.instance_id, 'to_id': dst.instance_id,
            'from_visit': src.zone_incarnation, 'to_visit': dst.zone_incarnation,
            'selected': selected,
        })


from ..continuations import choice as _choice


def _offer_counter_move(rules, payload):
    options = [{"id": str(i), "label": kind} for i, (kind, n) in enumerate(payload["available"].items())
               if n > payload["selected"].get(kind, 0)]
    if ((payload["limit"] is None and sum(payload["selected"].values()) >= payload.get('minimum', 0))
            or not options):
        options.append({"id": "done", "label": "Fertig"})
    rules.open_choice({**payload, "prompt": "Welche Marken verschieben?", "options": options})


@_choice("move_counter_selection", rule="122.5")
def _resume_counter_move(rules, payload, answer):
    if answer not in {option['id'] for option in payload['options']}:
        rules.open_choice(payload)
        raise ValueError("Ungültige Markenauswahl")
    keys = list(payload["available"])
    if answer != "done":
        try:
            kind = keys[int(answer)]
        except (TypeError, ValueError, IndexError):
            raise ValueError("Ungültige Markenauswahl")
        selected = payload["selected"]
        if selected.get(kind, 0) >= payload["available"][kind]:
            raise ValueError("Keine weitere Marke dieser Art")
        selected[kind] = selected.get(kind, 0) + 1
        if payload["limit"] is None or sum(selected.values()) < payload["limit"]:
            _offer_counter_move(rules, payload)
            return
    elif payload["limit"] is not None and sum(payload["selected"].values()) < payload["limit"]:
        raise ValueError("Eine Marke muss ausgewählt werden")
    _apply_selected(rules, payload)


def _apply_selected(rules, payload):
    src, dst = rules.state.find_object(payload["from_id"]), rules.state.find_object(payload["to_id"])
    if (src not in rules.state.permanents() or dst not in rules.state.permanents()
            or src.zone_incarnation != payload['from_visit'] or dst.zone_incarnation != payload['to_visit']):
        return
    pairs = [{'from': [src.instance_id, src.zone_incarnation], 'to': [dst.instance_id, dst.zone_incarnation],
              'counter_kind': kind, 'available': n} for kind, n in payload['selected'].items()]
    _commit_moves(rules, {'source_id': payload.get('source_id'), 'pairs': pairs},
                  {i: pair['available'] for i, pair in enumerate(pairs)})


register(globals())
