"""Counters, continuous modifications, token creation, copying, and copying choices."""
from __future__ import annotations

from types import SimpleNamespace

from .core import GameEffect
from .counter_distribution import CounterDistributionMixin, schedule_counter_removal
from .. import copy_mechanics, effect_conditions
from ...models.game.events import EventType
from ..counter_kinds import counter_totals
from ._runtime import install, register

#: `referent` words of this form name what a cost moved (`cost_referents.COST_REFERENT_KINDS`), e.g. ``cost:tapped``.
COST_REFERENT_PREFIX = "cost:"

install(globals())

class BecomePreparedEffect(GameEffect):
    """A permanent becomes prepared -- or, with ``unprepare``, unprepared (RULE 723.3a/723.3b).

    Four shapes. Preparing goes through `RulesEngine.make_prepared` (which creates the exiled prepare-spell copy, RULE
    723.3c); unpreparing clears the designation and lets the state-based pass drop that copy:

    * no ``target_kind`` / ``selector`` -- the ability's own source ("~ becomes prepared", Paradox Shaper);
    * ``target_kind`` -- one RULE 115 target ("target creature becomes prepared", Skycoach Waypoint), narrowed by
      ``creature_filter`` ("that attacked this turn", Hexhaven Dueling Arena). The target's own controller keeps the
      exile copy, since `make_prepared` reads ``controller_id`` off the permanent that becomes prepared;
    * ``selector`` -- every object `continuous.group_selector_objects` picks for the controller ("each creature you
      control becomes prepared", Codie);
    * ``previous_subject`` -- the object an earlier clause acted on ("tap enchanted creature. It becomes
      unprepared", Infinite Coursework).

    Preparation needs a prepare spell (RULE 723.3a); `make_prepared` silently skips a creature without one, so a mass
    or targeted form never fails on a mixed board.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        selector: Optional[str] = None,
        creature_filter: Optional[dict] = None,
        previous_subject: bool = False,
        unprepare: bool = False,
        optional: bool = False,
    ) -> None:
        super().__init__(source)
        self.unprepare = bool(unprepare)
        self.selector = selector
        self.previous_subject = bool(previous_subject)
        self.target_spec = (
            TargetSpec(kind=target_kind, optional=optional, creature_filter=creature_filter)
            if target_kind is not None else None
        )

    def target_polarity(self) -> Optional[str]:
        # Preparing is a favour (it grants a castable copy); stripping it is aimed at whoever holds it.
        return "harmful" if self.unprepare else "beneficial"

    def _subjects(self, context: GameContext, targets: Optional[list[Any]]) -> list[Any]:
        if self.selector is not None:
            from ..continuous import group_selector_objects  # avoid the continuous<->effects cycle

            controller_id = (getattr(context, "acting_player_id", None)
                             or context.resolving_controller_id) or getattr(self.source, "controller_id", None)
            return list(group_selector_objects(context.state, controller_id, self.selector, src=self.source))
        if self.previous_subject:
            return list(context.previous_targets)
        if self.target_spec is not None:
            return [t for t in (targets or [])[:1] if t is not None]
        return [self.source] if self.source is not None else []

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        for subject in self._subjects(context, targets):
            if self.unprepare:
                # RULE 723.3b: removing the designation is the whole effect. The exiled prepare-spell copy (RULE
                # 723.3c) lives only while the permanent "has the prepared designation", so `_is_prepared_copy`
                # stops exempting it from RULE 704.5d and the next state-based pass removes it -- the same path
                # as casting the copy (`casting_mixin`) or the permanent leaving the battlefield.
                subject.prepared = False
            else:
                context.make_prepared(subject)


class TransferEventCountersEffect(GameEffect):
    """Put each kind of counter from a departing object's snapshot on a target; ``kind`` narrows it to one kind.

    For an activated ability (the source was sacrificed as its cost) the snapshot is the source visit's last known
    information (RULE 608.2h).
    """

    def __init__(self, target_kind: str = "creature", optional: bool = False,
                 source: Optional["GameObject"] = None, kind: Optional[str] = None) -> None:
        super().__init__(source)
        self.kind = kind
        self.created = target_kind == "created"
        self.target_spec = None if self.created else TargetSpec(kind=target_kind, optional=optional)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = ((context.created_objects or [None])[-1] if self.created
                  else (targets[0] if targets else None))
        if target is None:
            return
        event = context.trigger_event
        snapshot = (event or {}).get("counters")
        if snapshot is None and (event is None or event.type == EventType.ACTIVATED_ABILITY):
            snapshot = effect_conditions.source_counters(context, self.source)
        for kind, amount in counter_totals(snapshot or {}).items():
            if int(amount) > 0 and self.kind in (None, kind):
                context.add_counters(target, int(amount), kind, source=self.source)
        context.recompute()


class AddCountersEffect(CounterDistributionMixin, GameEffect):
    """Put ``amount`` +1/+1 counters on a target creature — or on the source.

    Untargeted, it buffs the effect's own source (an activated "put a +1/+1
    counter on this creature"); with a ``target_kind`` it targets (RULE 122),
    optionally as an RULE 115.1a "up to one" pick, or ``count`` > 1 several
    independent targets at once (the same shape `DestroyEffect.count` uses —
    "put a +1/+1 counter on each of up to two target creatures", the
    Support-keyword-shaped family; note ``count`` here is the *target*
    count, distinct from ``amount``, the number of counters placed on each).
    ``group`` (RULE 601.2c, Vastwood Surge's "put two +1/+1 counters on each
    creature you control") is instead a mass, untargeted effect over the
    structured selector `continuous.group_selector_objects` resolves (ENG-61:
    the named ``each_*`` selectors and the ``subtypes`` narrowing were folded
    into that selector's filter; a leftover named ``selector`` is inert).
    ``subtypes`` formerly narrowed that named group (Vault 12: The Necropolis's own chapter III — "each
    creature you control that's a Zombie or Mutant") to an OR-combined creature-subtype filter, checked
    against the *live* object (unlike a DIES trigger's own subtype filter,
    every affected creature here is still on the battlefield) — a real,
    broader gap beyond this one card (tribal mass-counter effects are common).
    """

    def __init__(
        self,
        amount: int = 1,
        target_kind: Optional[str] = None,
        source: Optional["GameObject"] = None,
        kind: str = "+1/+1",
        optional: bool = False,
        selector: Optional[str] = None,
        count: int = 1,
        count_max: Optional[int] = None,
        any_number: bool = False,
        subtypes: Optional[list[str]] = None,
        trigger_subject_key: Optional[str] = None,
        divided: bool = False,
        division: Optional[list[int]] = None,
        division_required: bool = False,
        remove_allocated_at: Optional[str] = None,
        include_required_source: bool = False,
        delayed_removal_count: Optional[int] = None,
        announced_total: Optional[int] = None,
        announced_amount: Optional[dict] = None,
        allow_partial_division: bool = False,
        creature_filter: Optional[dict] = None,
        count_selector: Optional[str] = None,
        ring_bearer: bool = False,
        previous_subject: bool = False,
        distinct_from_others: bool = False,
        previous_group: bool = False,
        previous_selector: bool = False,
        group: Optional[dict] = None,
        previous_group_scope: Optional[str] = None,
        kind_options: Optional[list[dict[str, Any]]] = None,
        random_missing_kind: bool = False,
        choose_existing_kind: bool = False,
        choose_one: bool = False,
        group_other: bool = False,
        per_recipient_stat: Optional[str] = None,
        group_player: Optional[str] = None,
        trigger_contributors: Any = False,
        convoked: bool = False,
        grantor_subject: bool = False,
        referent: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.announced_amount = announced_amount
        self.frozen_amount = None
        self.allow_partial_division = allow_partial_division
        self.remove_allocated_at = remove_allocated_at
        self.include_required_source = include_required_source
        self.delayed_removal_count = delayed_removal_count
        self.convoked = convoked
        #: "Put a +1/+1 counter on **the creature tapped to pay this spell's additional cost**" (Swallow Whole): the
        #: referent word ``"cost:<kind>"`` names the objects the source's own cost moved under that verb
        #: (`cost_referents`, RULE 608.2h), acted on while they are still the same permanent (RULE 400.7).
        self.referent = referent
        self.capture_grantor = bool(grantor_subject)
        self.grantor = None
        self.grantor_incarnation = None
        #: "…put a +1/+1 counter on **each of those creatures**" (Heroes in a Half Shell) — the creatures a batch combat-damage event named
        #: (`CREATURES_DEALT_COMBAT_DAMAGE_TO_PLAYER.contributor_ids`); a dict narrows them by the trigger's own per-creature object filter
        #: (the event lists every creature that connected, not only those the head counts).
        self.trigger_contributors = trigger_contributors if isinstance(trigger_contributors, dict) else bool(trigger_contributors)
        #: "Put a +1/+1 counter on **each creature target player controls**." (Collective Effort) — ``group`` written for "you"
        #: and evaluated for the player this effect targets (``"player"``/``"opponent"``, RULE 115), `PumpEffect.group_player`'s shape.
        self.group_player = group_player if group_player in ("player", "opponent") else None
        #: "…put a number of +1/+1 counters on each other creature you control equal to **that creature's**
        #: toughness." (Canopy Gargantuan) — with ``group``: each member gets its *own* ``toughness``/``power``
        #: (read before any counters are placed, so the amounts are simultaneous) instead of ``amount``.
        self.per_recipient_stat = per_recipient_stat if per_recipient_stat in ("power", "toughness") else None
        #: "put a +1/+1 counter on each **other** Dragon you control" — ``group`` minus this effect's own
        #: source (RULE 109.5), which the structured selector grammar has no spelling for.
        self.group_other = bool(group_other)
        #: PAR-140: "put a menace counter on **a creature you control**" (Blood Curdle, Ajani Fells the
        #: Godsire) — with ``group`` (the structured selector naming which permanents are eligible), the
        #: controller picks **one** of them at resolution instead of every member getting the counter; no
        #: RULE 115 target is involved. One eligible permanent is taken without asking, none does nothing
        #: (`RulesEngine._request_counter_recipient_choice`).
        self.choose_one = bool(choose_one)
        #: MEC-108: "put **your choice of** a flying counter or a lifelink counter on …" (RULE
        #: 122.1b keyword counters — Owen Grady/Assaultron Dominator/Me, the Immortal-shaped):
        #: ``[{"kind", "count"}, …]`` (2+ entries), each option's own amount ("a +1/+1 counter or
        #: 2 charge counters" — Inspirit). The effect's controller picks one at resolution
        #: (`RulesEngine._request_counter_kind_choice`), which then runs a copy of this effect with
        #: that ``kind``/``amount`` and every other parameter — subject, target — untouched.
        self.kind_options = [
            {"kind": str(o["kind"]), "count": max(1, int(o.get("count", 1)))}
            for o in (kind_options or [])
        ] or None
        self.random_missing_kind = random_missing_kind
        self.choose_existing_kind = bool(choose_existing_kind)
        #: ``"not_you"`` — "put a stun counter on each of those creatures **you don't control**"
        #: (Lost in the Maze): `previous_group` narrowed to the objects another player controls.
        self.previous_group_scope = previous_group_scope if previous_group_scope == "not_you" else None
        #: PAR-128: "put an impostor counter on each creature you control" /
        #: "…on each Equipment you control" — a structured battlefield selector
        #: (`{"zone","of","filter"}`) naming the mass group (ENG-61: the only spelling now).
        self.group = dict(group) if isinstance(group, dict) else None
        #: PAR-128: "tap all creatures your opponents control, then put a stun
        #: counter on **each of those creatures**" — the group the preceding
        #: clause's *mass selector* acted on (`GameContext.previous_selector`),
        #: `previous_group`'s untargeted sibling.
        self.previous_selector = bool(previous_selector)
        #: PAR-128: "tap up to 2 target creatures. Put a stun counter on **each
        #: of them**." (Out Cold) — ``previous_subject``'s plural: every object
        #: `GameContext.previous_targets` carries, not just the first.
        self.previous_group = bool(previous_group)
        #: How many counters: a number or an `effect_amounts` operand ("put that many counters",
        #: "put X counters on ~ where X is the number of …", "twice X", "3 instead if you have a
        #: full party").
        self.amount = amount
        #: RULE 109.5 — "put N -1/-1 counters on **another** target creature"
        #: / "a **third** target creature" (Incremental Blight / Incremental
        #: Growth). Each escalating clause is its own `AddCountersEffect`
        #: with its own RULE 115 target; this flag forbids re-picking a
        #: creature an earlier clause already chose
        #: (`TargetSpec.distinct_from_others`, enforced across requirements).
        self.distinct_from_others = bool(distinct_from_others)
        #: "tap [up to one] target creature and put a stun counter on **it**."
        #: (Champions of the Shoal &c., PAR-30) — "it" is the creature the
        #: *preceding* clause of this same body just tapped/targeted
        #: (`GameContext.previous_targets`), the pronoun idiom `TapEffect`/
        #: `FightEffect`/`GoadEffect` already use. Distinct from
        #: `trigger_subject_key` (a RULE 603.1 group-subject read).
        self.previous_subject = previous_subject
        #: MEC-46 (Galadriel, Elven-Queen): "put a +1/+1 counter on your
        #: Ring-bearer" — no RULE 115 target, resolved fresh against
        #: `continuous.ring_bearer_of` for this effect's controller.
        self.ring_bearer = ring_bearer
        # PAR-15: "distribute N +1/+1 counters among any number of target
        # creatures" (Blessings of Nature/Jugan, the Rising Star/Verdurous
        # Gearhulk) — ``amount`` is then a *pool* split across whichever
        # targets were chosen. RULE 601.2d fixes ``division`` before the
        # spell or trigger enters the stack; illegal targets lose their
        # original shares. A non-divided effect gives every target the full amount.
        self.divided = divided
        self.division = list(division) if division is not None else None
        self.division_required = division_required
        self.announced_total = announced_total
        # The counter type: "+1/+1" (default) or "-1/-1" (RULE 122). Both shift
        # net P/T the same machinery, just with opposite sign.
        self.kind = kind
        #: ENG-61: the named ``each_*`` selector vocabulary is retired (a structured ``group`` replaces it). A spec
        #: that still names one is inert: it neither targets nor falls back to counting the source.
        self.retired_selector = selector is not None or bool(subtypes)
        #: "Whenever a creature you control is dealt damage, put a +1/+1
        #: counter on **it**." (MEC-11's Rite of Passage) — an untargeted
        #: "it" here is *not* the ability's own source (Rite of Passage
        #: itself, an Enchantment) the way ``target_kind=None`` everywhere
        #: else in this class means, but whichever *group member* the
        #: RULE 603.1 trigger actually fired for. `parser/oracle/
        #: segmenter.py`'s group-subject damage-recipient handler sets this
        #: to the same event key (``"target_id"``) `effect_binder.
        #: _subject_event_key` resolves the trigger's own condition
        #: against, so the two always agree on which object "it" is.
        self.trigger_subject_key = trigger_subject_key
        #: RULE 702.134a Mentor — "put a +1/+1 counter on target attacking
        #: creature with lesser power": a `matches_object_filter` dict
        #: (``{"attacking": True, "power_vs_reference": "less"}``) narrowing
        #: the RULE 115 target, evaluated against the ability's own source as
        #: the ``reference`` (`targeting._creature_matches_filter`). PAR-24.
        self.creature_filter = creature_filter
        if self.group_player is not None and group is not None and target_kind is None:
            self.target_spec = TargetSpec(kind=self.group_player)
        #: "When this Aura enters, put a +1/+1 counter on **enchanted creature**." (Level Up) — the host this Aura is attached to, not a target.
        self.attached_host = target_kind == "attached_permanent"
        if target_kind is not None and not self.attached_host:
            self.target_spec = TargetSpec(
                kind=target_kind, optional=optional, count=count, count_max=count_max, any_number=any_number,
                creature_filter=creature_filter,
                distinct_from_others=self.distinct_from_others,
                # "Support X." (RULE 702.163, PAR-29 — Blitzball Stadium/The
                # Crowd Goes Wild) — "up to X target creatures" where X is
                # this spell/ability's own announced {X}, the identical
                # `TargetSpec.count_selector="source_x_paid"` reading "up
                # to X target creatures phase out" (March of Swirling
                # Mist)/"each of X target creatures connive" (Change of
                # Plans) already use — resolved at announce time off
                # `GameObject.x_paid`, not this class's own ``count``.
                count_selector=count_selector,
            )

    def target_polarity(self) -> Optional[str]:
        # "-1/-1"/"stun" counters are a downgrade for whoever's stuck with
        # them; every other kind this class ever places (+1/+1 chief among
        # them) is a buff.
        return "harmful" if self.kind in ("-1/-1", "stun") else "beneficial"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.retired_selector:
            return  # ENG-61: a retired named selector selects nothing (never the source, never everything)
        if self.choose_existing_kind:
            from copy import copy as copy_effect
            target = targets[0] if targets else self.source
            if target is None:
                return
            # Class levels are stored in counters for UI compatibility,
            # but are designations rather than counters (RULE 717.2).
            options = [{"kind": kind, "count": 1} for kind, count in target.counters.items()
                       if count > 0 and kind != "class_level"]
            if not options:
                return
            chosen = copy_effect(self)
            chosen.choose_existing_kind = False
            chosen.kind_options = options
            context.engine._request_counter_kind_choice(chosen, context, targets)
            return
        if self.random_missing_kind:
            source = self.source
            incarnation = context.resolving_source_incarnation
            if (source in context.state.permanents()
                    and (incarnation is None or source.zone_incarnation == incarnation)):
                # RULE 608.2c: choose among the kinds missing at resolution.
                missing = list(dict.fromkeys(option["kind"] for option in self.kind_options or []
                                             if not source.counters.get(option["kind"], 0)))
                kind = context.engine.random_choice(missing)
                if kind is not None:
                    context.add_counters(source, 1, kind, source=source)
                    context.recompute()
            return
        if self.kind_options:
            context.engine._request_counter_kind_choice(self, context, targets)
            return
        self._place_counters(context, targets)
        # RULE 613.1: derived P/T updates continuously, so a *later* clause of
        # the same resolution ("Put a +1/+1 counter on target creature you
        # control. It deals damage equal to its power …" — Archdruid's Charm)
        # must read the boosted value now, not at the next SBA. Every other
        # P/T-modifying one-shot (`PumpEffect`, `GrantUntilEffect`) already
        # recomputes at the end of its own `apply` for the same reason;
        # `AddCountersEffect` was the gap that kept `counter_then_fightlike_
        # damage` a fused type (ENG-37 B4).
        context.recompute()

    def _place_counters(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        amount = self._measured(self.amount, context, targets)
        if self._apply_counter_distribution(context, targets, amount):
            return
        if self.capture_grantor:
            # RULE 400.7/122: the named granting permanent, never its new visit.
            grantor = self.grantor
            if (grantor in context.state.permanents()
                    and grantor.zone_incarnation == self.grantor_incarnation):
                context.add_counters(grantor, amount, self.kind, source=self.source)
            return
        if self.ring_bearer:
            from ..continuous import ring_bearer_of  # avoid the continuous↔effects cycle

            controller = _controller_of(self.source, context)
            bearer = ring_bearer_of(context.state, controller) if controller is not None else None
            if bearer is not None:
                context.add_counters(bearer, amount, self.kind, source=self.source)
            return
        if self.trigger_subject_key:
            if self.trigger_subject_key == "remembered":
                # The deferred sibling of the live-event read below — see
                # `PayCostThenEffect.remember_trigger_subject`.
                obj_id = getattr(self.source, "remembered_instance_id", None)
            else:
                event = context.trigger_event
                obj_id = (event or {}).get(self.trigger_subject_key)
            target = context.state.find_object(obj_id) if obj_id is not None else None
            if target is not None:
                context.add_counters(target, amount, self.kind, source=self.source)
            return
        if self.attached_host:
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            if host is not None and amount > 0:
                context.add_counters(host, amount, self.kind, source=self.source)
            return
        if self.referent and self.referent.startswith(COST_REFERENT_PREFIX):
            records = (getattr(self.source, "cost_referents", None) or {}).get(self.referent[len(COST_REFERENT_PREFIX):], [])
            with context.state.simultaneous():
                for record in records:
                    obj = context.state.find_object(record.get("instance_id"))
                    if (obj is not None and obj in context.state.battlefield and amount > 0
                            and obj.zone_incarnation == record.get("zone_incarnation")):
                        context.add_counters(obj, amount, self.kind, source=self.source)
            return
        if self.convoked:
            # RULE 400.7d / 702.51c: the ETB records which exact battlefield visits paid for its spell.
            visits = set((context.trigger_event or {}).get("convoker_visits", ()))
            recipients = [obj for obj in context.state.permanents() if (obj.instance_id, obj.zone_incarnation) in visits]
            with context.state.simultaneous():
                for obj in recipients:
                    context.add_counters(obj, amount, self.kind, source=self.source)
            return
        if self.trigger_contributors:
            event = context.trigger_event or {}
            from .. import combat  # local: combat imports effects lazily

            member_filter = self.trigger_contributors if isinstance(self.trigger_contributors, dict) else None
            # RULE 508.3a / 603.2c: an attack head captures `matching_attacker_ids`, a damage batch lists `contributor_ids`.
            for iid in event.get("matching_attacker_ids", event.get("contributor_ids")) or []:
                obj = context.state.find_object(iid)
                if obj is None or obj not in context.state.battlefield or amount <= 0:
                    continue
                if member_filter and not combat.matches_object_filter(obj, member_filter, reference=self.source, state=context.state):
                    continue
                context.add_counters(obj, amount, self.kind, source=self.source)
            return
        if self.group_player is not None and self.group is not None:
            from ..continuous import group_selector_objects  # avoid the continuous↔effects cycle

            chosen = targets[0] if targets else None
            if chosen is None or getattr(chosen, "instance_id", None) is not None or amount <= 0:
                return  # the player target is gone / illegal: nothing to scope the group to
            for one in list(group_selector_objects(context.state, chosen.id, self.group, src=self.source)):
                if self.group_other and one is self.source:
                    continue
                context.add_counters(one, amount, self.kind, source=self.source)
            return
        if self.target_spec is not None and (
            self.target_spec.any_number or self.target_spec.count_selector or self.target_spec.effective_count != 1
        ):
            # `effective_count` is a static field on a frozen dataclass —
            # it has no live board access, so a `count_selector`-sized spec
            # ("Support X.") always reads back as its printed ``count``
            # (1), never the real live value. `targets` was already
            # gathered by the *real*, state-aware `targeting.resolved_
            # count`, so take it whole rather than re-slicing to that
            # wrong static cap (the same `count_selector or …` guard
            # `GoadEffect.apply` already uses for the identical reason).
            chosen = (
                list(targets or [])
                if self.target_spec.any_number or self.target_spec.count_selector
                else _chosen_targets(targets, self.target_spec.effective_count)
            )
            if not chosen:
                return
            if amount > 0:
                for target in chosen:
                    context.add_counters(target, amount, self.kind, source=self.source)
            return
        if self.target_spec is not None:
            target = targets[0] if targets else None
        elif self.group is not None and self.per_recipient_stat:
            from ..continuous import group_selector_objects  # avoid the continuous↔effects cycle

            members = list(group_selector_objects(
                context.state, getattr(self.source, "controller_id", None), self.group, src=self.source,
            ))
            if self.group_other:
                members = [o for o in members if o is not self.source]
            shares = [(o, int(getattr(o, self.per_recipient_stat, 0) or 0)) for o in members]
            for one, share in shares:
                if share > 0:
                    context.add_counters(one, share, self.kind, source=self.source)
            return
        elif self.group is not None:
            from ..continuous import group_selector_objects  # avoid the continuous↔effects cycle

            if amount > 0:
                # RULE 109.5: a body run as another player ("each opponent may put a counter on each creature they
                # control") reads "you control" as that player.
                controller_id = context.acting_player_id or getattr(self.source, "controller_id", None)
                members = list(group_selector_objects(context.state, controller_id, self.group, src=self.source))
                if self.group_other:
                    members = [o for o in members if o is not self.source]
                if self.creature_filter:
                    from .. import combat  # local: combat<->effects cycle

                    members = [
                        o for o in members
                        if combat.matches_object_filter(o, self.creature_filter, state=context.state)
                    ]
                if self.choose_one:
                    # RULE 608.2h: the permanent picked is "it" for the clauses after this one; a pending pick
                    # is handed to the parked remainder when it is answered.
                    context.previous_targets = [members[0]] if len(members) == 1 else []
                    context.engine._request_counter_recipient_choice(self, amount, members)
                    return
                for one in members:
                    context.add_counters(one, amount, self.kind, source=self.source)
            return
        elif self.previous_selector:
            from .attachments_transforms import previous_group_objects

            selector = getattr(context, "previous_selector", None)
            if selector and amount > 0:
                for one in previous_group_objects(context, self.source, selector):
                    context.add_counters(one, amount, self.kind, source=self.source)
            return
        elif self.previous_subject and self.previous_group:
            if amount > 0:
                mine = getattr(self.source, "controller_id", None)
                members = list(context.previous_targets) or list(context.created_objects)
                if self.choose_one:
                    candidates = [obj for obj in dict.fromkeys(context.previous_targets)
                                  if obj in context.state.permanents()]
                    context.engine._request_counter_recipient_choice(self, amount, candidates, keep_pool=True)
                    return
                for one in members:
                    if getattr(one, "instance_id", None) is None:
                        continue
                    if self.previous_group_scope == "not_you" and one.controller_id == mine:
                        continue
                    context.add_counters(one, amount, self.kind, source=self.source)
            return
        elif self.previous_subject:
            # The previous clause's chosen object, or — when that clause
            # created rather than chose — what it made: "Create a 0/0 Fractal
            # creature token. Put three +1/+1 counters on **it**." (Additive
            # Evolution). `PumpEffect.previous_subject`'s identical fallback.
            prev = list(context.previous_targets) or list(
                getattr(context, "created_objects", None) or []
            )
            target = prev[0] if prev else None
            if target is None:
                return
        else:
            # RULE 400.7: only an instruction acting on this source needs its original zone stay.
            incarnation = getattr(context, "resolving_source_incarnation", None)
            if (self.source is not None and incarnation is not None
                    and self.source.zone_incarnation != incarnation):
                return
            target = self.source

        if target is not None and amount > 0:
            if self.delayed_removal_count:
                from ..continuous import counters_prohibited_for
                if target not in context.state.permanents() or counters_prohibited_for(context.state, target, self.kind):
                    return
                # RULE 118.12 / 603.7c: starting the placement arms a fixed
                # removal on this visit, even if a replacement changes the amount placed.
                schedule_counter_removal(context, self.source, self.remove_allocated_at, [
                    (target.instance_id, target.zone_incarnation, self.kind, self.delayed_removal_count),
                ])
            context.add_counters(target, amount, self.kind, source=self.source)


class RenownEffect(GameEffect):
    """RULE 702.112b: Renown N's own triggered-ability body — put ``amount``
    +1/+1 counters on this creature and it becomes renowned. A single
    atomic effect (not `AddCountersEffect` alone) since the "becomes
    renowned" flag has to flip together with the counters — it's what the
    keyword's own "if it isn't renowned" guard (`effect_binder.
    _keyword_triggered_abilities`) checks to fire only once per creature.
    """

    def __init__(self, amount: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.amount = amount

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        context.add_counters(self.source, self.amount, "+1/+1", source=self.source)
        self.source.renowned = True
        context.fire_event(GameEvent(
            EventType.RENOWNED, instance_id=self.source.instance_id, controller_id=self.source.controller_id,
            object=self.source.name, object_types=sorted(self.source.type_words),
        ))


class EmpowerJaceEffect(GameEffect):
    """RULE 701.71: create if absent, then choose a Jace planeswalker token.

    This is untargeted. Token and counter replacements apply before SBAs.
    """

    def __init__(self, count: Any = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..continuous import derived_subtype_words
        from ...services.token_database import jace_token_card
        from ..effect_amounts import amount_of

        player = _controller_of(self.source, context)
        if player is None:
            return
        measure = {"kind": "x_paid", "of": "source"} if self.count == "x" else self.count
        amount = max(0, amount_of(measure, context, self.source, targets or []))

        def candidates():
            return [o for o in context.state.battlefield
                    if o.controller_id == player.id and o.is_token
                    and "planeswalker" in o.type_words
                    and "jace" in derived_subtype_words(o)]

        def empower(made=None):
            if made:
                context.created_objects.extend(made)
            previous = list(context.previous_targets)
            try:
                context.engine._request_choose_objects(
                    player, candidates(), "select_referent", count=1, source=self.source,
                    prompt="Choose a Jace planeswalker token to empower",
                    then_specs=[{"type": "add_counters", "params": {
                        "amount": amount, "kind": "loyalty", "previous_subject": True,
                    }}],
                )
            finally:
                # Empower does not announce a target or replace a prior
                # clause's "it". A paused resolution preserves it in its frame.
                context.previous_targets = previous

        if candidates():
            empower()
        else:
            context.engine.create_token(player.id, jace_token_card(), on_created=empower)


class AmassEffect(GameEffect):
    """RULE 701.48 Amass `<Type>` N: "If you don't control an Army creature,
    create a 0/0 black Army `<Type>` creature token first. Put N +1/+1
    counters on an Army you control." (Orcish Bowmasters, MEC-42)

    With one Army the counters go on it, with none a fresh one is created first; with several the amassing player
    chooses which one gets them (RULE 701.48b, RULE 608.2d): an `amass_army` pick (`RulesEngine._apply_chosen_object`
    puts the counters on it and records it as the amassed Army), so the rest of the resolution waits for the answer.
    """

    def __init__(self, subtype: str = "Zombies", count: Any = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.subtype = str(subtype)
        # Stored raw, coerced at `apply` (a `bind`-measured "amass X" — Commence the Endgame — still reads as
        # the ``"$n"`` sentinel when `target_specs` builds the composed effect once to enumerate targets).
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...services.token_database import synthesize_token_card  # avoid a services↔effects cycle

        player = _controller_of(self.source, context)
        try:
            count = max(0, int(self.count))
        except (TypeError, ValueError):
            return
        # RULE 701.47 (amass N): with N = 0 -- an announced X of 0 (Assault on Osgiliath, official ruling 2023-06-16) -- an Army
        # is still created when there is none, and only the counters are skipped.
        if player is None or count < 0:
            return
        armies = [
            o for o in context.state.battlefield
            if o.controller_id == player.id and o.is_creature
            and "army" in o.card.type_line.partition("—")[2].strip().lower().split()
        ]
        if len(armies) > 1:
            context.engine._request_choose_objects(
                player, armies, "amass_army", count=1, source=self.source, entry_counters={"+1/+1": count},
                prompt="Wähle die Armee, die die +1/+1-Marken erhält",
            )
            return
        army = armies[0] if armies else None
        if army is None:
            card = synthesize_token_card(
                self.subtype, power=0, toughness=0, colors=["B"],
                subtypes=["Army", self.subtype],
            )
            made = context.create_token(player.id, card, 1) or []
            context.created_objects.extend(made)
            army = made[0] if made else None
        elif army not in context.created_objects:
            # RULE 701.47a: an Army that is not yet of the named type becomes it, in addition to its other types (official
            # rulings 2023-06-16), for good: a floating layer-4 addition parked on exactly that Army.
            if self.subtype.lower() not in army.card.type_line.lower().split():
                from .core import EffectRegistry
                addition = EffectRegistry.create("type_change", {"add_subtypes": [self.subtype]})
                addition.source = self.source
                addition.timestamp = context.state.next_timestamp()
                addition.affects = "objects"
                addition.object_ids = [army.instance_id]
                context.state.floating_statics.append(addition)
            # RULE 701.47a: the Army that received the counters is "the amassed Army" a following "when you do" payoff
            # names (PAR-286), whether this instruction made it or found it.
            context.created_objects.append(army)
        if army is not None:
            if count > 0:
                context.add_counters(army, count, "+1/+1", source=self.source)
            context.engine._record_amassed_army(self.source, army)


class PayLifeEqualToOpponentsCombatDamagedDrawThatManyEffect(GameEffect):
    """"You may pay X life, where X is the number of opponents that were
    dealt combat damage this turn. If you do, draw X cards." (Tymna the
    Weaver, MEC-42) — computes X once (`continuous.count_selector`'s new
    ``"opponents_dealt_combat_damage_this_turn"``), then opens the
    general `RulesEngine._request_pay_cost_then` choice with a
    *dynamically built* ``ActivationCost(pay_life=X)`` and a matching
    draw-X-cards follow-up, rather than `PayCostThenEffect`'s own fixed
    cost-text shape (which has no way to plug in a live board count).
    X=0 skips the choice outright — there's nothing to gain from paying
    0 life to draw 0 cards, the same "don't stall on a choice nobody can
    meaningfully act on" idiom `_request_pay_cost_then` already applies
    to an unpayable cost.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous  # function-scoped: avoid the continuous<->effects import cycle
        from ..costs import ActivationCost  # function-scoped: costs<->effects import cycle

        player = _controller_of(self.source, context)
        if player is None:
            return
        x = continuous.count_selector(context.state, player.id, "opponents_dealt_combat_damage_this_turn")
        if x <= 0:
            return
        context.engine._request_pay_cost_then(
            player, ActivationCost(pay_life=x), [{"type": "draw", "params": {"count": x}}], self.source,
        )


#: ``player_id`` sentinel of a `grant_until` static: bind the grant to the controller of the previous clause's target.
PLAYER_FROM_PREVIOUS_TARGET_CONTROLLER = "previous_target_controller"


class GrantUntilEffect(GameEffect):
    """RULE 611: create a continuous effect that lasts for a stated duration.

    The resolve-time counterpart of a permanent's printed static ability, and
    the general form of every "…until end of turn"-shaped grant: it builds a
    `StaticAbility` (so the grant goes through the RULE 613 layer engine like
    any other, rather than being a special case read by whoever happens to
    look) and parks it in `GameState.floating_statics`, where
    `game/durations.py` sweeps it at the window its ``duration`` names.

    Why this exists next to the ``temp_power``/``temp_keywords`` fields the
    shipped pump/grant effects use: those fields *are* "until end of turn" —
    they're cleared wholesale at cleanup (RULE 514.2) and have nowhere to
    record any other ending. "Until your next turn", "until end of combat"
    and RULE 611.2b's "for as long as `<condition>`" are unreachable that
    way. Existing effects are deliberately left on the old path; anything
    needing a *different* duration comes here.

    ``static`` is the `EffectSpec`-shaped payload for the underlying static
    (``{"type": "grant_keyword", "params": {...}}``), built by the binder
    from the same whitelisted registry every printed static goes through —
    card text never reaches the layer engine except as a registered type.
    """

    def __init__(
        self,
        static: Optional[dict[str, Any]] = None,
        duration: str = "end_of_turn",
        target_kind: Optional[str] = "creature",
        optional: bool = False,
        count: int = 1,
        count_max: Optional[int] = None,
        spell_filter: Optional[dict[str, Any]] = None,
        condition: Optional[dict[str, Any]] = None,
        previous_subject: bool = False,
        referent: Optional[str] = None,
        self_subject: bool = False,
        extra_statics: Optional[list[dict[str, Any]]] = None,
        lock_group: bool = False,
        group_controller: Optional[str] = None,
        creature_filter: Optional[dict[str, Any]] = None,
        attached_subject: bool = False,
        protection_from_previous_target_colors: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        #: "…gain protection from each of that creature's colors" (Eowyn, Fearless Knight): a `grant_protection_static`
        #: payload also carries the colors the previous clause's target had as that clause began (RULE 608.2h).
        self.protection_from_previous_target_colors = protection_from_previous_target_colors
        self.static = dict(static or {})
        #: RULE 303.4 / 301.5: "enchanted creature becomes ..." -- the permanent this Aura or Equipment is attached to
        #: as the effect resolves; no RULE 115 target (Dream Coat, Mistform Mask).
        self.attached_subject = attached_subject
        #: RULE 611.2c: a resolving spell/ability's continuous effect that modifies
        #: characteristics or grants abilities affects only the objects that were in the
        #: group *when it resolved* — "creatures you control gain "…" until end of turn"
        #: must not reach a creature that enters later. Resolve the static's own
        #: ``affects`` selector once, here, instead of re-reading it every recompute.
        self.lock_group = lock_group
        self.group_controller = group_controller if group_controller == "target_player" else None
        #: Additional `EffectSpec`-shaped static payloads applied to the
        #: **same** chosen targets under the same duration/condition as
        #: ``static`` — "target land … becomes a 5/5 green Plant Boar
        #: creature **with haste** …" (Hedge Whisperer) is a layer-4
        #: `type_change` plus a layer-6 `grant_keyword`, and the target is
        #: picked once. Each is built and parked exactly like ``static``.
        self.extra_statics = [dict(s) for s in (extra_statics or [])]
        self.duration = duration
        self.condition = dict(condition) if condition else None
        #: Apply to whatever the *previous clause* of this ability targeted
        #: ("Tap target land. It doesn't untap … for as long as ~ remains
        #: tapped.") instead of declaring a target of this effect's own.
        self.previous_subject = previous_subject
        #: PAR-175: ``"created"`` -- the pronoun names what the preceding clause *made*, even when an earlier clause
        #: of the same resolution chose something else ("Tap up to 2 target creatures. Create a token. It has …").
        self.referent = referent
        #: MEC-46: apply to this effect's own source, no RULE 115 target
        #: ("~ gains protection from each color …" — Council Guardian,
        #: resolved through the vote's `winner_specs` with no duration).
        self.self_subject = self_subject
        self.target_spec = (
            TargetSpec(
                kind=target_kind, optional=optional, count=count, count_max=count_max, creature_filter=creature_filter, spell_filter=spell_filter,
            )
            if target_kind is not None and not previous_subject and not self_subject and not attached_subject
            else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import durations  # local: durations imports effects' siblings

        if (self.condition and self.condition.get("kind") == "source_on_battlefield"
                and self.condition.get("of", "source") == "source"):
            # RULE 611.2b / 400.7: a duration tied to the original source
            # cannot start after that source left and became a new object.
            expected = context.resolving_source_incarnation
            if self.source is None or (expected is not None and self.source.zone_incarnation != expected):
                return

        payloads = [self.static, *self.extra_statics]
        if not any(
            p.get("type") and EffectRegistry.is_registered(str(p.get("type")))
            for p in payloads
        ):
            return  # fail closed — nothing registered to grant

        controller = _controller_of(self.source, context)
        controller_id = controller.id if controller is not None else None
        # Chosen targets are resolved once and shared by every payload.
        chosen_ids: Optional[list[int]] = None
        if self.group_controller == "target_player":
            from ...models.game.player import Player
            # RULE 611.2c: target the player, then capture that player's
            # qualifying objects once; the player is not an affected object.
            selected = next((t for t in targets or [] if isinstance(t, Player)), None)
            if selected is None:
                return
            chosen_ids = self._locked_group_ids(context, selected.id, payloads)
            if not chosen_ids:
                return
        elif self.attached_subject:
            host = context.state.find_object(getattr(self.source, "attached_to", None))
            chosen_ids = [host.instance_id] if host is not None else []
            if not chosen_ids:
                return
        elif self.target_spec is not None or self.previous_subject or self.self_subject:
            if self.self_subject:
                # RULE 400.7: a resolving self grant cannot migrate to a
                # later visit of the source that left before resolution.
                expected = context.resolving_source_incarnation
                chosen = [self.source] if (self.source is not None and
                    (expected is None or self.source.zone_incarnation == expected)) else []
            elif self.previous_subject and self.referent == "trigger_subject":
                event = context.trigger_event or {}
                obj = context.state.find_object(event.get("instance_id"))
                visit = event.get("zone_incarnation")
                chosen = [obj] if (obj is not None and obj.zone == Zone.STACK
                    and (visit is None or obj.zone_incarnation == visit)) else []
            elif self.previous_subject:
                # The previous clause's pick — or, when it created rather than chose ("Create a token that's
                # a copy of …. It gains haste."), what it made (`PumpEffect.previous_subject`'s fallback).
                chosen = (list(getattr(context, "created_objects", None) or []) if self.referent == "created"
                          else list(context.previous_targets) or list(getattr(context, "created_objects", None) or []))
            else:
                chosen = list(targets or [])[: self.target_spec.effective_count]
            chosen_ids = [
                t.instance_id for t in chosen if getattr(t, "instance_id", None) is not None
            ]
            if not chosen_ids:
                return
        elif self.lock_group:
            # RULE 611.2c: the requirement half of a group grant ("creatures your opponents control attack this turn if
            # able") is no characteristic change, so it stays open to later arrivals (BUG-100); the rest is locked.
            payloads, open_payloads = self._split_open_requirements(payloads)
            chosen_ids = self._locked_group_ids(context, controller_id, payloads) if payloads else []
            if not chosen_ids:
                payloads = []
            for payload in open_payloads:
                self._park_static(context, durations, payload, controller_id, None)
            if not payloads:
                if open_payloads:
                    context.recompute()
                return

        for payload in payloads:
            # RULE 611.2b: an affected-object condition ends separately for
            # each member of a multi-object grant, never for the whole group.
            measured_pt = (payload.get("params") or {}).get("pt_selector") == "mana_value"
            if chosen_ids and (measured_pt or (self.condition and (self.condition.get("of") == "affected" or self.condition.get("kind") == "source_attached_to_affected"))):
                for chosen_id in chosen_ids:
                    self._park_static(context, durations, payload, controller_id, [chosen_id])
            else:
                self._park_static(context, durations, payload, controller_id, chosen_ids)
        if self.previous_subject and any(p.get("type") == "remove_all_abilities" for p in payloads):
            self._suppress_own_enters_triggers(context, chosen_ids)
        # A new continuous effect changes derived characteristics immediately
        # (RULE 613.1) — the caller's SBA pass would get there anyway, but a
        # grant whose effect isn't visible until then reads as a bug.
        context.recompute()

    @staticmethod
    def _suppress_own_enters_triggers(context: GameContext, entered_ids: list[Any]) -> None:
        """RULE 614.12 / 603.6a: "Return it to the battlefield. It ... has no abilities." (Xu-Ifit) -- the ability loss is part
        of how the permanent enters, created by the same instruction, so its own enters trigger never triggers. Only the
        enters triggers of the objects this instruction just put onto the battlefield are dropped; an ability loss from any
        other effect does not cancel a trigger that already triggered (RULE 113.7a)."""
        engine = getattr(context, "engine", None)
        pending = getattr(engine, "pending_triggers", None)
        if not pending:
            return
        ids = set(entered_ids)
        pending[:] = [
            firing for firing in pending
            if not (getattr(firing[0], "trigger_event", None) == EventType.ENTERS_BATTLEFIELD
                    and getattr(firing[0], "source", None) is not None
                    and firing[0].source.instance_id in ids
                    and firing[1] is not None and firing[1].get("instance_id") == firing[0].source.instance_id)
        ]

    @staticmethod
    def _split_open_requirements(
        payloads: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """RULE 611.2c: ``(locked, open)`` payloads of a ``lock_group`` grant. A ``grant_keyword`` over a described
        group (`_described_group`) is split: its `TURN_REQUIREMENT_FLAGS` ride an open-ended static, every other
        keyword stays in the locked payload."""
        from .attachments_transforms import TURN_REQUIREMENT_FLAGS, _described_group

        locked: list[dict[str, Any]] = []
        opened: list[dict[str, Any]] = []
        for payload in payloads:
            params = dict(payload.get("params") or {})
            keywords = list(params.get("keywords") or [])
            requirements = [k for k in keywords if k in TURN_REQUIREMENT_FLAGS]
            if payload.get("type") != "grant_keyword" or not requirements or not _described_group(params.get("affects")):
                locked.append(payload)
                continue
            opened.append({**payload, "params": {**params, "keywords": requirements}})
            rest = [k for k in keywords if k not in TURN_REQUIREMENT_FLAGS]
            if rest:
                locked.append({**payload, "params": {**params, "keywords": rest}})
        return locked, opened

    def _locked_group_ids(
        self, context: GameContext, controller_id: Optional[str], payloads: list[dict[str, Any]],
    ) -> list[int]:
        from .. import continuous  # local: continuous imports effects' siblings

        for payload in payloads:
            params = dict(payload.get("params") or {})
            selector = params.get("affects")
            if selector:
                members = continuous.group_selector_objects(
                    context.state, controller_id, selector, params, src=self.source,
                )
                return [o.instance_id for o in members]
        return []

    def _park_static(
        self, context: GameContext, durations: Any, static_payload: dict[str, Any],
        controller_id: Optional[str], chosen_ids: Optional[list[int]],
    ) -> None:
        spec_type = static_payload.get("type")
        if not spec_type or not EffectRegistry.is_registered(str(spec_type)):
            return  # fail closed — an unregistered static grants nothing
        params = dict(static_payload.get("params") or {})
        # `RulesEngine._substitute_x` walks a one-shot effect's own
        # magnitude fields, not a nested `static.params` dict — so an
        # X-scaled grant ("Creatures you control have base power and
        # toughness X/X until end of turn" — Biomass Mutation / Katara,
        # Water Tribe's Hope) still carries the ``"x"`` sentinel here.
        # Resolve it against the spell/ability's announced X (RULE 107.3c),
        # stamped on the source at cast/activate time.
        x_paid = getattr(self.source, "x_paid", 0) or 0
        for k in ("power", "toughness", "count", "amount"):
            if params.get(k) == "x":
                params[k] = x_paid
            elif params.get(k) == "-x":
                params[k] = -x_paid
        if params.get("player_id") == {"kind": PLAYER_FROM_PREVIOUS_TARGET_CONTROLLER}:
            # RULE 608.2h: "Counter target spell. Its controller can't cast spells this turn." (Render Silent) -- the
            # prohibition names the previous target's controller (last known, it is already gone), not this spell's.
            previous = list(getattr(context, "previous_targets", []) or [])
            named_id = getattr(previous[0], "controller_id", None) if previous else None
            if named_id is None:
                return  # nobody to bind the prohibition to
            params["player_id"] = named_id
        if params.get("pt_selector") == "mana_value" and chosen_ids:
            # RULE 611.2d / 608.2h: a resolving animation measures this value once for each affected object.
            obj = context.state.find_object(chosen_ids[0])
            params["power"] = params["toughness"] = getattr(obj, "mana_value", 0) or 0
            params.pop("pt_selector", None)
        if spec_type == "grant_protection_static" and params.pop("protection_from_trigger_spell_colors", False):
            # RULE 608.2h: measure the triggering spell once, including its last known stack colors.
            event = context.trigger_event or {}
            stack_id = event.get("spell_stack_id")
            spell = next((item.obj for item in context.state.stack if item.stack_id == stack_id), None)
            colors = (spell.colors if spell is not None
                      else context.state.departed_spell_colors.get(stack_id, event.get("colors") or ()))
            params["protections"] = [*params.get("protections", []), *sorted(colors)]
        if spec_type == "grant_protection_static" and self.protection_from_previous_target_colors:
            # RULE 608.2h: "protection from each of that creature's colors" (Eowyn, Fearless Knight) -- the colors the
            # previous clause's target had as that clause began (it may already be exiled), measured once.
            before = getattr(context, "target_colors_before", {}) or {}
            previous = list(getattr(context, "previous_targets", []) or [])
            colors = before.get(getattr(previous[0], "instance_id", None), frozenset()) if previous else frozenset()
            params["protections"] = [*params.get("protections", []), *sorted(colors)]
        ability = EffectRegistry.create(str(spec_type), params)
        if not isinstance(ability, StaticAbility):
            return
        ability.source = self.source
        # RULE 613.7b (MEC-43 round 4E): this continuous effect's own
        # ordering key is *when it was created*, not whatever timestamp
        # `self.source` (the affected permanent, in a self-targeted grant
        # like Crew's "becomes a creature") happens to carry from its own
        # battlefield entry -- see `game/continuous.py`'s `_in_layer` and
        # `GameState.next_timestamp`'s own docstring for why that distinction
        # matters (Swift Reconfiguration's granted Crew ability, activated
        # long after the Aura already attached, must apply *after* the
        # Aura's own "loses all other card types" layer-4 static).
        ability.timestamp = context.state.next_timestamp()
        durations.stamp(ability, context, self.source, durations.normalize_duration(self.duration), self.condition)
        if self.duration == "until_source_cast_from_exile":
            # RULE 400.7j / 611.2a: track the exile visit created by the cost,
            # independently of the source's subsequent movements.
            event = context.trigger_event or {}
            ability.duration_data["source_id"] = getattr(self.source, "instance_id", None)
            ability.duration_data["source_exile_incarnation"] = event.get("cost_exiled_source_incarnation")
        if chosen_ids is not None:
            # A targeted grant applies to exactly the permanents chosen once
            # in `apply` (`affects="objects"` reads the ids off the ability),
            # whether via a RULE 115 target, ``previous_subject`` ("Tap
            # target land. **It** doesn't untap … for as long as ~ remains
            # tapped."), or ``self_subject`` (MEC-46, this ability's source).
            # RULE 611.2c: color changes may affect a spell while it is on the stack.
            if any((o := context.state.find_object(iid)) is not None and o.zone == Zone.STACK for iid in chosen_ids):
                ability.params["include_stack"] = True
            ability.affects = "objects"
            ability.object_ids = list(chosen_ids)
            ability.params["object_incarnations"] = {
                iid: obj.zone_incarnation for iid in chosen_ids
                if (obj := context.state.find_object(iid)) is not None
            }
        context.state.floating_statics.append(ability)


class EndTheTurnEffect(GameEffect):
    """"End the turn." (Day's Undoing/Time Stop-shaped reminder text) —
    untargeted, no RULE 115 target at all. See `RulesEngine.end_the_turn`'s
    own docstring for what this actually does (exiles the stack now;
    queues `GameState.end_turn_requested` for `GameEngine.advance_step` to
    drain, since a plain `RulesEngine` effect has no reach into the turn
    loop's own `_turn_steps`/`_cursor`).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        context.end_the_turn()


class GrantConditionalCastFromExileEffect(GameEffect):
    """"Creature cards exiled this way gain 'You may cast this card from
    exile as long as `<condition>`.'" (Lukka, Coppercoat Outcast's +1) —
    reads the batch a preceding `exile_top_of_library` clause surfaced onto
    `GameContext.created_objects` and, for each creature card among them,
    registers a **standing** (never turn-swept) `GameState.exile_cast_
    condition` entry gated on ``condition`` (a `static_conditions` check
    that can also start holding *again* later if the board state returns).
    Unlike every other exile-then-maybe-cast grant in this engine
    (`temp_play_permissions`, all turn-windowed), this one never expires on
    a clock. No player choice — every creature card exiled this way gets it.

    ENG-37 B6 split the fused `exile_top_then_grant_conditional_cast` into
    this + `exile_top_of_library` under a `seq`: the exile is a plain
    positional library move, and "exiled **this way**" is exactly the
    `created_objects` referent the exile clause already populates.
    """

    def __init__(
        self, condition: Optional[dict[str, Any]] = None,
        all_cards: bool = False, linked_source: bool = False,
        source: Optional["GameObject"] = None, cost_override: Optional[str] = None,
        exiled_this_way: bool = False,
        permanent_only: bool = False,
        any_color: bool = False,
        during_resolution: bool = False,
        source_exiled_as_cost: bool = False,
    ) -> None:
        super().__init__(source)
        #: "…you may cast **permanent** spells from among them" (Arvinox) — instants and sorceries get no permission.
        self.permanent_only = bool(permanent_only)
        #: "…and you may spend mana as though it were mana of any color to cast those spells" (Arvinox) — the
        #: card's `GameState.mana_wildcard_permission` (RULE 605.1a).
        self.any_color = bool(any_color)
        self.during_resolution = during_resolution
        self.source_exiled_as_cost = source_exiled_as_cost
        #: Read the cards a preceding `exile` clause moved (`GameContext.exiled_objects`) rather than the library
        #: batch `exile_top_of_library` surfaces on ``created_objects`` (Blue Mage's Cane: a graveyard exile).
        self.exiled_this_way = bool(exiled_this_way)
        self.condition = dict(condition or {})
        self.all_cards = all_cards
        self.linked_source = linked_source
        #: "…cast spells from among cards exiled this way **without paying their mana costs**." (Gix, Yawgmoth
        #: Praetor) — a fixed mana cost ("{0}") the holder pays instead of the printed one, for as long as the
        #: card stays in exile (`GameState.exile_cast_cost_override`, Airbend's own mechanism).
        self.cost_override = cost_override

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        if self.source_exiled_as_cost:
            obj = self.source
            visit = (context.trigger_event or {}).get("cost_exiled_source_incarnation")
            if obj is not None and obj.zone == Zone.EXILE and visit is not None and obj.zone_incarnation == visit:
                # RULE 611.2b: permission lasts only for this uninterrupted exile visit.
                context.engine._grant_temp_play_permission(obj, player, obj.name, False, None)
                context.state.temp_play_permission_standing.add(obj.instance_id)
                context.state.temp_play_spells_only.add(obj.instance_id)
            return
        pool = context.exiled_objects if self.exiled_this_way else getattr(context, "created_objects", [])
        if self.during_resolution:
            context.engine._request_resolution_play(player, list(pool or []), repeat=True)
            return
        for obj in list(pool or []):
            card = getattr(obj, "card", None)
            if self.permanent_only and (getattr(card, "is_instant", False) or getattr(card, "is_sorcery", False)):
                continue
            if self.all_cards or getattr(card, "is_creature", False):
                if self.any_color:
                    context.state.mana_wildcard_permission[obj.instance_id] = "color"
                condition = dict(self.condition)
                if condition.get("scope") == "source" and self.source is not None:
                    # PAR-299 (Goblin Researcher): "attacked with ~" names this very object (RULE 400.7), which stays
                    # the referent after it leaves the battlefield.
                    condition["attacker_id"] = self.source.instance_id
                    condition["incarnation"] = self.source.zone_incarnation
                if self.linked_source:
                    condition["linked_source_id"] = self.source.instance_id
                context.state.exile_cast_condition[obj.instance_id] = (
                    player.id, condition
                )
                if self.cost_override:
                    context.state.exile_cast_cost_override[obj.instance_id] = self.cost_override




class EachCreatureYouControlDamageEachOpponentEffect(GameEffect):
    """"Each creature you control deals damage equal to its power to each
    opponent." (Lukka, Coppercoat Outcast's own −7 ultimate) — a double
    mass effect (every creature the controller has × every opponent),
    each creature's own amount being its own current power; no existing
    `DealDamageEffect` selector composes two independent mass groups like
    this (``each_creature_controller`` is the single-recipient mirror —
    one hit per creature, to *its own* controller, not every opponent).
    """

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        creatures = [
            o for o in list(context.state.battlefield)
            if o.is_creature and o.controller_id == player.id
        ]
        opponents = [p for p in context.state.living_players() if p.id != player.id]
        for creature in creatures:
            power = creature.power or 0
            if power <= 0:
                continue
            for opponent in opponents:
                context.deal_damage(opponent, power, creature)


class SubjectDamagesEachOpponentEqualToPowerEffect(GameEffect):
    """"<subject> deals damage equal to its power to each opponent." — a
    triggered-ability body where the damage *source* and its *amount* are
    one object: the trigger's own subject when the firing event names one
    (``instance_id``: Champion of the Path's just-entered Elemental,
    Pyrotechnic Performer's turned-face-up creature), else the ability's
    own source (Gau, Feral Youth / Giggling Skitterspike, whose "it" is
    "~" itself). PAR-30 — a 6-card SOLO cluster the plain `DealDamageEffect`
    can't express: it sources damage from ``self.source`` and reads a flat
    or event-payload amount, never "this other object's current power".

    "Each opponent" is every living player other than the ability's
    controller (RULE 102.1). Power ≤ 0 deals nothing (RULE 119.8).
    """

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        event = context.trigger_event or {}
        subject = context.state.find_object(event.get("instance_id"))
        if subject is None:
            subject = self.source
        if subject is None:
            return
        power = subject.power or 0
        if power <= 0:
            return
        for opponent in context.state.living_players():
            if opponent.id != controller.id:
                context.deal_damage(opponent, power, subject)


class DiesReturnAsEnchantmentEffect(GameEffect):
    """"When ~ dies, if it was a creature, return it to the battlefield
    under its owner's control. It's an enchantment." (Enduring Vitality)
    — untargeted, self-only (the just-died source, a fresh RULE 400.7
    object in the graveyard by the time this trigger resolves). "If it
    was a creature" reads the firing DIES event's own ``object_types``
    snapshot (RULE 400.7 — the object has already left, so a live
    re-lookup would see nothing). "It's an enchantment" is RULE 613.4b's
    permanent characteristic-setting effect: a fresh ``type``
    `StaticAbility` (``remove_types=["creature"]``) appended straight
    onto the *returned* object's own `static_effects` — the same list a
    permanent's printed statics live in, so it's re-derived every
    `continuous.recompute` pass exactly like a real one, rather than a
    one-time field set the next `reset_derived` would silently wipe.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        event = context.trigger_event or {}
        if "creature" not in (event.get("object_types") or ()):
            return
        context.return_from_graveyard(self.source, "battlefield", controller_id=None)
        context.created_objects.append(self.source)
        self.source.static_effects.append(
            StaticAbility(
                "type", affects="self", params={"remove_types": ["creature"]},
                source=self.source,
            )
        )


class ReturnSelfToBattlefieldEffect(GameEffect):
    """"Return it to the battlefield [tapped] under its owner's control."
    (Nezahal, Primal Tide's own delayed-trigger half — "Discard three
    cards: Exile ~. Return it to the battlefield tapped under its owner's
    control at the beginning of the next end step.") — untargeted,
    self-only. Meant to run as a `CreateDelayedTriggerEffect` inner
    effect: that effect rebuilds against the *same* `GameObject` every
    time (RULE 400.7's `instance_id`/Python identity both survive
    `reset_as_new_object`, which mutates in place rather than replacing
    the reference), so `self.source` is still the right object once the
    delayed step arrives, however many zone changes it's been through
    since.

    ``target_kind="trigger_subject"`` (PAR-124/PAR-125, Graceful Reprieve —
    "When **target creature** dies this turn, return **that card** to the
    battlefield…") reads the object off `GameContext.trigger_event` instead
    of `self.source`: `CreateTurnTriggerEffect.target_kind` keeps the whole
    ability bound to its own source (the spell), so a plain "return it"
    can't mean `self.source` here — the firing DIES event's own subject key
    *is* the chosen target (RULE 603.1's condition only ever matches that
    one instance), the same live-event-reference idiom `TapEffect`'s own
    ``target_kind="trigger_subject"`` already uses for a RULE 603.1
    group-subject pronoun.
    """

    def __init__(
        self, tapped: bool = False, source: Optional["GameObject"] = None,
        under_your_control: bool = False, extra_counters: Optional[dict[str, Any]] = None,
        target_kind: Optional[str] = None, trigger_event_key: Optional[str] = None,
        lose_all_abilities: bool = False,
        face_down_kind: Optional[str] = None, turn_face_up: bool = False,
        return_effects: Optional[list[dict]] = None,
    ) -> None:
        super().__init__(source)
        self.return_effects = list(return_effects or [])
        self.tapped = tapped
        #: "...under **your** control." (Ashcloud Phoenix-adjacent) — the
        #: rarer sibling of RULE 400.7's own default "under its owner's
        #: control."
        self.under_your_control = under_your_control
        #: "...with a +1/+1 counter on it." (Feign Death) — the same
        #: ``{"kind", "count"}`` shape `_request_search`'s own
        #: ``extra_counters`` uses, put on the object right after it lands.
        self.extra_counters = dict(extra_counters) if extra_counters else None
        self.lose_all_abilities = bool(lose_all_abilities)
        self.face_down_kind = face_down_kind
        self.turn_face_up = turn_face_up
        self._trigger_subject_mode = target_kind == "trigger_subject"
        #: ``target_kind="previous_target"`` ("Exile target creature or planeswalker. If its mana value was 3 or less,
        #: return **it** to the battlefield …" — Vindictive Triumph): the pick an earlier clause made.
        self._previous_target_mode = target_kind == "previous_target"
        self.trigger_event_key = trigger_event_key or "instance_id"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        obj = self.source
        if self._previous_target_mode:
            picked = list(context.previous_targets)
            obj = picked[0] if picked and hasattr(picked[0], "instance_id") else None
        elif self._trigger_subject_mode:
            event = context.trigger_event or {}
            iid = event.get(self.trigger_event_key)
            obj = context.state.find_object(iid) if iid is not None else None
            if obj is not None:
                expected_zone = event.get("to_zone")
                expected_incarnation = event.get("graveyard_incarnation")
                if getattr(event, "type", None) == EventType.DIES:
                    expected_zone = "graveyard"
                if event.get("zone_incarnation") is not None:
                    expected_incarnation = event["zone_incarnation"] + 1
                if expected_zone in ("graveyard", "exile") and (
                    obj.zone.value != expected_zone or obj.is_token
                    or (expected_incarnation is not None and obj.zone_incarnation != expected_incarnation)
                ):
                    return  # RULE 400.7: return only the card this event moved.
        if obj is None:
            return
        if self.return_effects:
            from .battlefield_batches import start_zone_return_batch
            from .composition import _build
            event = context.trigger_event or {}
            incarnation = obj.zone_incarnation
            expected = event.get('graveyard_incarnation')
            if expected is None and event.get('zone_incarnation') is not None:
                expected = event['zone_incarnation'] + 1
            # RULE 400.7j: a death's return can find that public-zone visit,
            # but must not adopt a later independent visit of the same card.
            valid = obj.zone in (Zone.GRAVEYARD, Zone.EXILE)
            if event.get('instance_id') == obj.instance_id and expected is not None:
                valid = valid and incarnation == expected
            counters = dict(self.extra_counters or {})
            if 'kind' in counters:
                counters = {str(counters['kind']): counters.get('count', 1)}
            player = _controller_of(self.source, context)
            start_zone_return_batch(context.engine,
                [(obj.instance_id, incarnation)] if valid else [],
                obj.zone.value if obj.zone in (Zone.GRAVEYARD, Zone.EXILE) else 'graveyard',
                player.id if self.under_your_control else None,
                entry_options={'tapped': self.tapped, 'entry_counters': counters,
                               'face_down_kind': self.face_down_kind},
                after_effects=_build(self.return_effects, self.source), source=self.source,
                source_return_visit=(obj.instance_id, incarnation)
                    if valid and obj is self.source else None)
            return
        if obj.zone == Zone.EXILE and not self.lose_all_abilities and not self.turn_face_up:
            # RULE 614.12: a source return has the same entry-choice and
            # replacement phases as every other exact-visit exile return.
            from .choices_actions import ReturnSpecificToBattlefieldEffect
            counters = dict(self.extra_counters or {})
            if 'kind' in counters:
                counters = {str(counters['kind']): counters.get('count', 1)}
            ReturnSpecificToBattlefieldEffect([obj], source=self.source,
                tapped=self.tapped, under_your_control=self.under_your_control,
                entry_counters=counters, face_down_kind=self.face_down_kind).apply(context)
            context.previous_targets = [obj]
            return
        if self.face_down_kind is not None:
            # RULE 400.7 / 708.3: Yarus returns the particular permanent card
            # that died, entering without its face-up abilities.
            event = context.trigger_event or {}
            if (obj.zone != Zone.GRAVEYARD or obj.is_token
                    or obj.card.is_instant or obj.card.is_sorcery
                    or event.get("graveyard_incarnation", obj.zone_incarnation) != obj.zone_incarnation):
                return
        controller_id = None
        if self.under_your_control:
            player = _controller_of(self.source, context)
            controller_id = player.id if player is not None else None
        context.return_from_graveyard(
            obj, "battlefield_tapped" if self.tapped else "battlefield",
            controller_id=controller_id,
            face_down_kind=self.face_down_kind,
            entry_counters=self.extra_counters,
        )
        if self.turn_face_up and obj.zone == Zone.BATTLEFIELD:
            context.engine.turn_face_up(obj)
        if self.lose_all_abilities:
            # RULE 400.7: the returned object is new. Attach a persistent
            # layer-6 effect to *that* object after its zone change.
            obj.static_effects.append(StaticAbility(
                "ability", affects="self", params={"lose_all_abilities": True},
                source=obj,
            ))
        # "Return it to the battlefield …. **It's** a Demon in addition to its other types." (Infernal
        # Vessel) — the returned permanent is the next clause's "it".
        context.previous_targets = [obj]






class MonstrosityEffect(GameEffect):
    """RULE 701.37a: "Monstrosity N" — the body of ``<cost>: Monstrosity N``.

    Untargeted and always about the ability's own source (701.37b: only
    permanents become monstrous, and every printed monstrosity ability is the
    permanent's own), so there is no `TargetSpec` here at all — the
    `RenownEffect` shape rather than the `TapEffect` one.

    ``amount`` accepts the ``"x"`` sentinel `RulesEngine._substitute_x`
    rewrites with the announced {X} ("{X}{X}{R}: Monstrosity X", Fanatic of
    Xenagos-shaped), which is also what makes RULE 701.37c's "other abilities
    may refer to that X" work: `RulesEngine.monstrosity` records the
    substituted value on the permanent.
    """

    def __init__(self, amount: Any = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.amount = amount

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        # A still-unsubstituted "x" means no {X} was announced (a fixture, or
        # an ability reached outside the stack) — 0 is the honest reading.
        amount = self.amount if isinstance(self.amount, int) else 0
        context.monstrosity(self.source, amount)


class HarnessEffect(GameEffect):
    """MEC-79 / RULE 701.64a: "Harness [this permanent]" — the body of the
    Marvel Infinity Stones' ``{cost}, {T}: Harness ~`` ability.

    701.64a only ever defines the self form ("[this permanent]"), so this is
    the `MonstrosityEffect` shape (no `TargetSpec`, always the source) minus
    the counters. An explicit ``targets`` list is still honoured for the
    hypothetical "harness that permanent" a future card might print; absent
    one it harnesses `self.source`.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        objs = [
            t for t in (targets or [])
            if getattr(t, "instance_id", None) is not None
        ] or ([self.source] if self.source is not None else [])
        for obj in objs:
            context.harness(obj)


class AdaptEffect(GameEffect):
    """RULE 701.46a: "Adapt N" — "if this permanent has no +1/+1 counters on
    it, put N +1/+1 counters on it".

    Deliberately its own effect rather than a conditional `AddCountersEffect`:
    the "has no +1/+1 counters" gate is part of the keyword action itself, and
    every real adapt card is an activated ability on the creature, so like
    `MonstrosityEffect` this is untargeted and self-scoped.
    """

    def __init__(self, amount: Any = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.amount = amount

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        amount = self.amount if isinstance(self.amount, int) else 0
        context.adapt(self.source, amount)


class GoadEffect(GameEffect):
    """RULE 701.15a: "Goad target creature" — and its "up to N target
    creatures" (RULE 115.1a) and pronoun forms.

    The goader is the effect's *controller* (701.15b: "a player other than
    the controller of the permanent, spell, or ability that caused it to be
    goaded"), read off the source at resolution rather than baked in at bind
    time, so a stolen/copied source goads for whoever controls it now.

    ``target_kind=None`` is the pronoun form — "…deals 2 damage to target
    creature. Goad that creature." (`GameContext.previous_targets`, the same
    referent `FightEffect` uses), or with ``referent="created"`` the tokens an
    earlier clause of this same resolution just made ("…each player creates a
    tapped 2/2 Bird. **The tokens** are goaded for the rest of the game.",
    `GameContext.created_objects`). ``selector`` is the untargeted mass form
    ("Goad all creatures your opponents control").

    ``permanent`` is the "…for the rest of the game" duration: the same
    designation with no expiry (`RulesEngine.goad`), rather than 701.15a's
    printed default of "until your next turn".
    """

    _REFERENTS = frozenset({"previous", "created"})

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = "creature",
        optional: bool = False,
        count: Any = 1,
        selector: "Optional[dict[str, Any]]" = None,
        count_selector: Optional[str] = None,
        referent: str = "previous",
        permanent: bool = False,
        mass_of_target_player: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.count = count
        #: "Goad each creature **target player** controls." (Geode Rager) -- RULE 701.15a over RULE 115's player target:
        #: the value is the bare type word of the group ("creature", the same vocabulary `GainControlEffect` reads), the
        #: group is whatever that player controls as the effect resolves (RULE 608.2), not a locked set.
        self.mass_of_target_player = mass_of_target_player if mass_of_target_player == "creature" else None
        # ENG-61: the mass group is a structured ``{zone, of, filter}`` selector ("goad all creatures your opponents
        # control", "goad all suspected creatures" = ``{"filter": {"is_suspected": True}}``); the named strings are retired.
        self.selector = dict(selector) if isinstance(selector, dict) else None
        self.referent = referent if referent in self._REFERENTS else "previous"
        self.permanent = bool(permanent)
        self.target_spec = (
            TargetSpec(
                kind=target_kind,
                optional=optional,
                count=count if isinstance(count, int) else 1,
                count_selector=count_selector,
                # "For each opponent, goad up to one target creature **that
                # player** controls" — one requirement of "as many as there
                # are opponents", with the per-opponent half being exactly
                # RULE 115's already-modeled "controlled by different
                # players" constraint.
                distinct_controllers=count_selector == "opponents",
            )
            if target_kind is not None and self.selector is None and self.mass_of_target_player is None
            else (TargetSpec(kind="player") if self.mass_of_target_player else None)
        )

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        goader_id = controller.id if controller is not None else None
        if goader_id is None:
            return
        if self.mass_of_target_player:
            player = next((t for t in targets or [] if hasattr(t, "mana_pool")), None)
            for obj in list(context.state.permanents_controlled_by(player.id)) if player is not None else []:
                if obj.is_creature:
                    context.goad(obj, goader_id, permanent=self.permanent)
            return
        if self.selector is not None:
            from ..continuous import group_selector_objects  # avoid the continuous↔effects cycle

            for obj in group_selector_objects(context.state, goader_id, self.selector):
                context.goad(obj, goader_id, permanent=self.permanent)
            return
        if self.target_spec is None:
            # A pronoun: whatever the previous clause of this same ability
            # targeted, or created (RULE 608.2 resolution order — either way
            # it has already resolved by the time this effect runs).
            chosen = list(
                context.created_objects if self.referent == "created"
                else context.previous_targets
            )
        elif self.target_spec.count_selector or self.target_spec.effective_count != 1:
            # A dynamic count is only known at announce time, so take
            # everything that was actually chosen rather than re-deriving it.
            chosen = list(targets or [])
        else:
            chosen = [targets[0]] if targets else []
        for obj in chosen:
            # A permanent, not a player: `previous_targets` and a shared
            # targets list can both hold either, and only a creature can be
            # goaded (RULE 701.15b). Duck-typed rather than `isinstance` —
            # `game/` must not import `models/` at runtime (the module
            # boundary; `GameObject` here is a TYPE_CHECKING name only).
            if getattr(obj, "instance_id", None) is not None:
                context.goad(obj, goader_id, permanent=self.permanent)


class SuspectEffect(GameEffect):
    """RULE 701.60a: "Suspect `<creature>`." — the creature gains the
    **suspected** designation (menace + can't block, RULE 701.60b). Subject
    shapes, like `GoadEffect` / `ExploreEffect`:

      * bare self (``target_kind=None``, not a pronoun) — "when ~ enters,
        suspect it", suspecting `self.source`;
      * ``previous_subject`` — "gain control of target creature … suspect
        it", the creature an earlier clause chose (`previous_targets`);
      * ``attached`` — "suspect enchanted creature", this Aura's host;
      * a `TargetSpec` — "suspect [up to N] target creature[ an opponent
        controls]".
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        selection_kind: Optional[str] = None,
        previous_subject: bool = False,
        attached: bool = False,
        optional: bool = False,
        count: Any = 1,
        then_specs: Optional[list[dict]] = None,
    ) -> None:
        super().__init__(source)
        self.previous_subject = bool(previous_subject)
        self.attached = bool(attached)
        self.selection_kind = selection_kind
        self.optional = bool(optional)
        self.count = count if isinstance(count, int) else 1
        self.then_specs = list(then_specs or [])
        self.target_spec = (
            TargetSpec(
                kind=target_kind,
                optional=optional,
                count=count if isinstance(count, int) else 1,
            )
            if target_kind is not None
            else None
        )

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.target_spec is not None:
            chosen = list(targets or [])
        elif self.selection_kind == "other_creature_you_control":
            controller = _controller_of(self.source, context)
            if controller is None or self.source is None:
                return
            candidates = [
                obj for obj in context.state.battlefield
                if getattr(obj, "is_creature", False)
                and getattr(obj, "controller_id", None) == controller.id
                and getattr(obj, "instance_id", None) != getattr(self.source, "instance_id", None)
            ]
            # "Whenever one or more other creatures you control enter, … suspect one of
            # the other creatures" (Frantic Scapegoat): only the batch that triggered it
            # (RULE 603.2c, the count `binding.core` captured on the event).
            batch_ids = (getattr(context, "trigger_event", None) or {}).get("matching_ids")
            if batch_ids is not None:
                candidates = [obj for obj in candidates if obj.instance_id in set(batch_ids)]
            context.engine._request_choose_objects(
                controller, candidates, "suspect", count=self.count,
                optional=self.optional, source=self.source,
                then_specs=self.then_specs,
                prompt="Choose another creature to suspect.",
            )
            return
        elif self.attached:
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            chosen = [host] if host is not None else []
        elif self.previous_subject:
            chosen = [
                o for o in context.previous_targets
                if getattr(o, "instance_id", None) is not None
            ]
        else:
            chosen = [self.source] if self.source is not None else []
        for obj in chosen:
            if getattr(obj, "instance_id", None) is not None:
                context.engine.suspect(obj)


class DetainEffect(GameEffect):
    """RULE 701.35a: "Detain [up to N] target `<permanent>` an opponent
    controls." — until the detainer's next turn, each target can't attack or
    block and its activated abilities can't be activated (RULE 701.35b,
    enforced by `_can_attack` / `can_block` / `can_activate` reading
    `combat.is_detained`).

    The detainer is this effect's *controller* (701.35a — "the controller of
    the spell or ability"), read off the source at resolution like
    `GoadEffect`. Always targeted (no self/pronoun form on any real card);
    ``count``/``optional`` cover the "up to two target …" cycle.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        target_kind: str = "creature_you_dont_control",
        optional: bool = False,
        count: int = 1,
    ) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(
            kind=target_kind,
            optional=optional,
            count=count if isinstance(count, int) else 1,
        )

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        detainer_id = getattr(self.source, "controller_id", None)
        if detainer_id is None:
            return
        for obj in list(targets or []):
            if getattr(obj, "instance_id", None) is not None:
                context.engine.detain(obj, detainer_id)


class RemoveSuspectedEffect(GameEffect):
    """"... is/are no longer suspected." (RULE 701.60a's reverse). Subject
    shapes:

      * ``scope="all"`` (default) — the mass "all suspected creatures are no
        longer suspected." standalone clause (Absolving Lammasu's ETB);
      * ``previous_subject`` — the creature an earlier clause of the same
        resolution chose (`GameContext.previous_targets`): "put a +1/+1
        counter on target suspected creature you control. **You may have it
        become no longer suspected.**" (Deadly Complication, ``optional``),
        and Airtight Alibi's conditional tail "if it's suspected, it's no
        longer suspected." (wrapped in a `ConditionalEffect`, not optional);
      * ``attached`` — this Aura's host.

    ``optional`` (the "you may have it …" rider) routes through
    `_request_choose_objects` so declining is a real board choice, not an
    auto-take — a suspected creature has menace, which its controller may
    want to keep.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        scope: str = "all",
        previous_subject: bool = False,
        self_subject: bool = False,
        previous_selector: bool = False,
        attached: bool = False,
        optional: bool = False,
    ) -> None:
        super().__init__(source)
        self.scope = scope
        self.previous_subject = bool(previous_subject)
        self.self_subject = bool(self_subject)
        self.previous_selector = bool(previous_selector)
        self.attached = bool(attached)
        self.optional = bool(optional)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.attached:
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            objs = [host] if host is not None else []
        elif self.previous_subject:
            objs = [
                o for o in context.previous_targets
                if getattr(o, "instance_id", None) is not None
            ]
        elif self.self_subject:
            objs = [self.source] if self.source is not None else []
        elif self.previous_selector:
            from .attachments_transforms import previous_group_objects

            # The group the previous clause named ("goad all creatures your opponents control. ... unsuspect them"),
            # replayed through the one group reader (a structured selector or a damaged-set sentinel).
            selector = context.previous_selector
            objs = previous_group_objects(context, self.source, selector) if selector else []
        else:
            objs = list(context.state.battlefield)
        objs = [o for o in objs if getattr(o, "is_suspected", False)]
        if not objs:
            return
        if self.optional:
            controller = _controller_of(self.source, context)
            if controller is None:
                return
            context.engine._request_choose_objects(
                controller, objs, "remove_suspected", count=len(objs),
                optional=True, source=self.source,
                prompt="Have it become no longer suspected?",
            )
            return
        context.engine.remove_suspected(objs)


class LivingWeaponEffect(GameEffect):
    """RULE 702.92: "When this Equipment enters, create a 0/0 black
    Phyrexian Germ creature token, then attach this Equipment to it."

    A single atomic effect rather than `CreateTokenEffect` + `AttachEffect`:
    the attach target is the *specific* token this same effect just
    created, not a RULE 115 target or an entry off a shared targets list —
    there's no vocabulary for "whatever the previous effect just made" in
    the ordinary effects-list composition.

    RULE 702.182a Job select is the same shape with a different token — "create a 1/1 colorless Hero creature token,
    then attach this Equipment to it" — so the token definition is a parameter (the Germ by default).
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        token_name: str = "Phyrexian Germ",
        power: int = 0,
        toughness: int = 0,
        colors: Optional[list[str]] = None,
        subtypes: Optional[list[str]] = None,
    ) -> None:
        super().__init__(source)
        self.token_name = token_name
        self.power, self.toughness = power, toughness
        self.colors = ["B"] if colors is None and token_name == "Phyrexian Germ" else list(colors or [])
        self.subtypes = list(subtypes) if subtypes is not None else ["Phyrexian", "Germ"]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        from ...services.token_database import synthesize_token_card

        card = synthesize_token_card(
            self.token_name, power=self.power, toughness=self.toughness, colors=self.colors, subtypes=self.subtypes
        )
        tokens = context.engine.create_token(self.source.controller_id, card)
        if tokens:
            context.engine.attach_to_target(self.source, tokens[0])


class CreateAttachedAuraTokenEffect(GameEffect):
    """"Create a `<colors>` Aura enchantment token named `<name>` attached to
    target creature `<...>`. The token has enchant creature and
    `<quoted ability>`." (Scriv, the Obligator's "Contract"; a reusable
    "make an Aura token, attach it to a RULE 115 target" shape, PAR-60.)

    The token's own quoted ability is authored under its token name in the
    ability catalogue (`register("Contract", …)`, picked up by the
    `bind_from_catalogue` `RulesEngine.create_token` already runs on every
    token) rather than passed through here — keeping this effect a plain
    create-then-attach. A no-op with no legal target (RULE 608.2b).
    """

    def __init__(
        self,
        token_name: str = "Aura",
        colors: Optional[list[str]] = None,
        target_kind: str = "creature_you_dont_control",
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.token_name = token_name
        self.colors = colors or []
        self.target_spec = TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...services.token_database import synthesize_token_card

        target = targets[0] if targets else None
        if target is None or self.source is None:
            return
        card = synthesize_token_card(
            self.token_name, colors=self.colors, subtypes=["Aura"],
            oracle_text="Enchant creature",
        )
        made = context.create_token(self.source.controller_id, card, 1)
        for tok in made or []:
            context.engine.attach_to_target(tok, target)


class ClassLevelEffect(GameEffect):
    """Set a Class's class level (RULE 717.2c) — the effect of activating one
    of its "Level N: <cost>" abilities, not the cost itself (mirrors how
    Saga's chapter advance is a dedicated step, not a generic counter add).

    Sets the source's ``class_level`` counter directly to ``level`` (never
    incremented — a Class's level-up abilities are only ever legal one level
    at a time, `GameEngine._can_activate_class_level`) and fires
    `EventType.CLASS_LEVEL` so a rare "when this Class becomes level N"
    trigger can scope to it via the same ``chapter`` trigger key Saga's
    chapter triggers already use (`effect_binder._trigger_condition`).
    """

    def __init__(self, level: int, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.level = level

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = self.source
        if target is None:
            return
        target.counters["class_level"] = self.level
        context.state.fire_event(
            GameEvent(
                EventType.CLASS_LEVEL,
                object=target.name,
                instance_id=target.instance_id,
                controller_id=target.controller_id,
                chapter=self.level,
            )
        )


class TransferSacrificedLegacyEffect(GameEffect):
    """"Target creature you control gains indestructible until end of turn. Put ~'s counters on that creature and attach an Equipment that was
    attached to ~ to that creature." (Zack Fair, after "{1}, Sacrifice ~") — reads the sacrificed source's last-known counters and attachments
    (`GameObject.sacrificed_cost_counters`/`sacrificed_cost_attached_ids`, stamped as the cost was paid, RULE 608.2h) and moves them to the
    chosen creature."""

    def __init__(self, target_kind: str = "creature_you_control", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = targets[0] if targets else None
        if target is None or self.source is None:
            return
        target.temp_keywords.add("indestructible")
        for kind, amount in dict(self.source.sacrificed_cost_counters or {}).items():
            context.add_counters(target, amount, kind, source=self.source)
        for equipment_id in list(self.source.sacrificed_cost_attached_ids or []):
            equipment = context.state.find_object(equipment_id)
            if equipment is not None and equipment in context.state.battlefield and "equipment" in equipment.card.type_line.lower():
                context.engine.attach_to_target(equipment, target)
        context.recompute()


class AddCounterMatchingTypeEffect(GameEffect):
    """"Put a +1/+1 counter on it if it's a creature and a loyalty counter on it if it's a planeswalker." (Forge of Heroes) — one
    counter on the chosen permanent per type it has (a planeswalker creature gets both)."""

    def __init__(self, target_kind: str = "commander_entered_this_turn", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(
            kind=target_kind, creature_filter={"is_commander": True, "entered_this_turn": True},
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = targets[0] if targets else None
        if target is None:
            return
        if target.is_creature:
            context.add_counters(target, 1, "+1/+1", source=self.source)
        if target.is_planeswalker:
            context.add_counters(target, 1, "loyalty", source=self.source)


class ProliferateEffect(GameEffect):
    """RULE 701.34a: choose recipients, then add every existing counter kind.

    Picks are staged until the selection ends; they are not targets. Repeated
    proliferation (including Tekuthal) opens an independent selection each time.
    The complete continuation lives in GameState.pending_choice for clone/undo.
    """

    def __init__(self, times: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.times = times

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous

        controller = _controller_of(self.source, context)
        if controller is None:
            return
        context.proliferated_objects = []
        remaining = self.times * continuous.proliferate_multiplier(context.state, controller.id)
        if remaining > 0:
            self._offer(context, {
                "kind": "proliferate", "player_id": controller.id,
                "source_id": getattr(self.source, "instance_id", None),
                "source_incarnation": getattr(self.source, "zone_incarnation", None),
                "remaining": remaining, "picked": [], "proliferated": [],
            })

    @staticmethod
    def _offer(context: GameContext, choice: dict) -> None:
        while choice["remaining"] > 0:
            options = []
            for obj in context.state.battlefield:
                if not obj.phased_out and any(n > 0 for n in counter_totals(obj).values()):
                    options.append({"id": f"object:{obj.instance_id}", "label": obj.name,
                                    "instance_id": obj.instance_id, "visit": obj.zone_incarnation})
            for player in context.state.players:
                if not player.has_lost and (player.poison > 0 or any(n > 0 for n in player.counters.values())):
                    options.append({"id": f"player:{player.id}", "label": player.name,
                                    "player_id": player.id})
            if options:
                from uuid import uuid4
                choice["selection_id"] = uuid4().hex
                choice["options"] = options + [{"id": "decline", "label": "Auswahl abschließen"}]
                choice["prompt"] = "Proliferate: Beliebig viele bleibende Karten und Spieler wählen (alle vorhandenen Markenarten)."
                context.engine.open_choice(choice)
                return
            # Proliferating with zero recipients still fires its event.
            context.state.fire_event(GameEvent(EventType.PROLIFERATED, player_id=choice["player_id"]))
            choice["remaining"] -= 1
        ProliferateEffect._finish(context, choice)

    @staticmethod
    def resume(context: GameContext, choice: dict, answer: Any) -> None:
        if isinstance(answer, list):
            offered = {o["id"]: o for o in choice["options"] if o["id"] != "decline"}
            if len(set(answer)) != len(answer) or any(i not in offered for i in answer):
                context.engine.open_choice(choice)
                raise ValueError("invalid proliferate selection")
            choice["picked"].extend(offered[i] for i in answer)
            answer = None  # the whole selection is now confirmed
        if answer is not None:
            option = next((o for o in choice["options"] if o["id"] == answer and answer != "decline"), None)
            if option is None:
                context.engine.open_choice(choice)
                raise ValueError("invalid proliferate recipient")
            choice["picked"].append(option)
            choice["options"] = [o for o in choice["options"] if o["id"] != answer]
            if len(choice["options"]) > 1:
                context.engine.open_choice(choice)
                return
        source = context.state.find_object(choice["source_id"]) if choice["source_id"] is not None else None
        if source is not None and source.zone_incarnation != choice["source_incarnation"]:
            source = None
        # RULE 701.34a: all kinds on each chosen recipient, never a subset.
        queue, receipts = [], []
        for option in choice["picked"]:
            if "instance_id" in option:
                obj = context.state.find_object(option["instance_id"])
                if obj is None or obj not in context.state.battlefield or obj.phased_out or obj.zone_incarnation != option["visit"]:
                    continue
                receipts.append({**option, "before": dict(obj.counters)})
                kinds = {k for k, n in counter_totals(obj).items() if n > 0}
            else:
                player = context.state.player_by_id(option["player_id"])
                if player.has_lost:
                    continue
                kinds = {k for k, n in player.counters.items() if n > 0}
                if player.poison > 0:
                    kinds.add("poison")
            queue.extend({**option, "counter_kind": k} for k in sorted(kinds))
        _ProliferatePlacementEffect(choice, queue, receipts, source).apply(context)

    @staticmethod
    def _finish(context: GameContext, choice: dict) -> None:
        context.proliferated_objects = [o for i in choice["proliferated"]
                                       if (o := context.state.find_object(i)) is not None]
        # The innermost paused remainder contains riders such as Ripples of
        # Potential. Preserve this resolution's receipt across its suspension.
        if context.state.deferred_effects:
            context.state.deferred_effects[-1]["proliferated_objects"] = list(context.proliferated_objects)


class _ProliferatePlacementEffect(GameEffect):
    """Resume the chosen placements after any RULE 616 ordering question.

    An effect frame, not a closure: clone remaps sources and receipts, and no
    later proliferation or rider can overwrite a counter replacement choice.
    """
    def __init__(self, choice: dict, queue: list, receipts: list, source=None):
        super().__init__(source)
        self.choice, self.queue, self.receipts = choice, queue, receipts

    def apply(self, context: GameContext, targets=None) -> None:
        while self.queue:
            item = self.queue.pop(0)
            if "instance_id" in item:
                obj = context.state.find_object(item["instance_id"])
                if obj is None or obj.zone_incarnation != item["visit"] or obj not in context.state.battlefield or obj.phased_out:
                    continue
                context.add_counters(obj, 1, item["counter_kind"], source=self.source)
            else:
                player = context.state.player_by_id(item["player_id"])
                if not player.has_lost:
                    context.add_player_counters(player, 1, item["counter_kind"], source=self.source)
            if context.state.pending_choice:
                context.state.deferred_effects.append({
                    "effects": [self], "targets": None, "target_groups": None,
                })
                return
        for receipt in self.receipts:
            obj = context.state.find_object(receipt["instance_id"])
            if obj is not None and obj.zone_incarnation == receipt["visit"] and any(
                    obj.counters.get(k, 0) > n for k, n in receipt["before"].items()):
                if obj.instance_id not in self.choice["proliferated"]:
                    self.choice["proliferated"].append(obj.instance_id)
        context.state.fire_event(GameEvent(EventType.PROLIFERATED, player_id=self.choice["player_id"]))
        self.choice["remaining"] -= 1
        self.choice["picked"] = []
        ProliferateEffect._offer(context, self.choice)


class AddEntryCountersEffect(GameEffect):
    """RULE 614.1c: stage counters to be placed as the source enters."""
    def __init__(self, amount: Any = 0, kind: str = "+1/+1", source=None):
        super().__init__(source)
        self.amount, self.kind = amount, kind

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is not None:
            amount = max(0, self._measured(self.amount, context, targets))
            self.source.entry_bonus_counters[self.kind] = self.source.entry_bonus_counters.get(self.kind, 0) + amount


class AddCountersUpToCappedEffect(GameEffect):
    """"Put up to X +1/+0 counters on ~. This ability can't cause the total number of +1/+0 counters on ~ to be
    greater than N." (the Clockwork cycle).

    RULE 107.1c: "up to" is the controller's own choice, so resolution opens the shared number choice
    (`RulesEngine._request_number_choice`) over ``0 .. min(X, room)`` and the answer binds the ``"x"`` of an
    ordinary untargeted `add_counters` on the source. ``max_total`` is the cap the text states: ``room`` is how
    many more of ``kind`` the source can take before it would exceed it (RULE 122.1: a counter that would put it
    over is simply not placed). A source that has left the battlefield gets nothing (RULE 400.7).
    """

    def __init__(self, amount: Any = 1, kind: str = "+1/+1", max_total: Optional[int] = None,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.amount = amount
        self.kind = kind
        self.max_total = max_total

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None or source not in context.state.battlefield:
            return
        wanted = int(self._measured(self.amount, context, targets) or 0)
        room = wanted if self.max_total is None else max(0, int(self.max_total) - source.counters.get(self.kind, 0))
        upper = min(wanted, room)
        player = _controller_of(source, context)
        if upper <= 0 or player is None:
            return
        context.engine._request_number_choice(
            player, 0, upper, [{"type": "add_counters", "params": {"count": "x", "kind": self.kind}}], source,
        )


from .counter_removal import RemoveCountersEffect


def _battlefield_counter_total(state: Any) -> int:
    """Every positive counter of every kind on every battlefield permanent —
    the tally "…equal to the number of counters removed this way." reads as a
    before/after delta (Eventide's Shadow)."""
    return sum(
        sum(v for v in (getattr(o, "counters", None) or {}).values() if v and v > 0)
        for o in state.battlefield
    )


class RemoveCountersFromAmongThenDrawLoseLifeEffect(GameEffect):
    """"Remove any number of counters from among permanents on the
    battlefield. You draw cards and lose life equal to the number of
    counters removed this way." (Eventide's Shadow.)

    The controller picks counter-bearing permanents through an ``optional``
    `_request_choose_objects` (action ``strip_all_counters`` — each pick
    loses *all* its counters, a documented permanent-granularity
    simplification of "any number of counters", the same RULE 122 precision
    `MoveCountersEffect` already accepts). This effect's controller then
    draws, and loses that much life, equal to the total removed — computed
    as a battlefield counter-total delta in the queued ``then_specs``.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        candidates = [
            o for o in context.state.battlefield
            if any(v for v in (getattr(o, "counters", None) or {}).values() if v and v > 0)
        ]
        if not candidates:
            return
        before = _battlefield_counter_total(context.state)
        context.engine._request_choose_objects(
            controller, candidates, "strip_all_counters",
            count=len(candidates), optional=True, source=self.source,
            prompt="Entferne Marken von bleibenden Karten",
            then_specs=[{
                "type": "draw_lose_life_counter_removed_delta",
                "params": {"player_id": controller.id, "before": before},
            }],
        )


class DrawLoseLifeCounterRemovedDeltaEffect(GameEffect):
    """The "you draw cards and lose life equal to the number of counters
    removed this way" tail of `RemoveCountersFromAmongThenDrawLoseLifeEffect`
    — queued as ``then_specs``, reads the battlefield counter-total delta
    against a snapshot. Not for direct card use.
    """

    def __init__(
        self, player_id: Optional[str] = None, before: int = 0,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.player_id = player_id
        self.before = int(before)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        try:
            player = context.state.player_by_id(self.player_id)
        except (KeyError, ValueError):
            return
        n = self.before - _battlefield_counter_total(context.state)
        if n > 0:
            context.draw(player, n)
            context.lose_life(player, n)


def _your_saga_lore_total(state: Any, player_id: Optional[str]) -> int:
    """Total RULE 715.2b lore counters on Sagas ``player_id`` controls —
    Garnet, Princess of Alexandria's own before/after scope, the delta
    idiom `RemoveCountersFromAmongThenDrawLoseLifeEffect` uses over the
    whole battlefield, narrowed to one player's Sagas."""
    from .. import continuous  # avoid the continuous<->effects import cycle

    return sum(
        (o.counters.get("lore", 0) or 0)
        for o in state.battlefield
        if o.controller_id == player_id and continuous.has_subtype(o, "saga")
    )


class RemoveLoreCounterFromChosenSagasThenAddCountersEffect(GameEffect):
    """"You may remove a lore counter from each of any number of Sagas you
    control. Put a +1/+1 counter on Garnet for each lore counter removed
    this way." (Garnet, Princess of Alexandria, PAR-67.)

    Reuses the ``strip_all_counters`` `_request_choose_objects` action —
    every printed Saga carries only lore counters (RULE 715.2b), so
    stripping "all" of a chosen Saga's counters is the same as removing
    its lore counter(s), the same RULE 122 precision simplification
    `RemoveCountersFromAmongThenDrawLoseLifeEffect` (Eventide's Shadow)
    already accepts — just scoped to the controller's own Sagas instead of
    the whole battlefield. The +1/+1 payoff reads a before/after lore-
    counter total over that same scope, queued as ``then_specs`` exactly
    like Eventide's Shadow's own draw/life-loss tail.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous  # avoid the continuous<->effects import cycle

        controller = _controller_of(self.source, context)
        if controller is None or self.source is None:
            return
        candidates = [
            o for o in context.state.battlefield
            if o.controller_id == controller.id
            and continuous.has_subtype(o, "saga")
            and (o.counters.get("lore", 0) or 0) > 0
        ]
        if not candidates:
            return
        before = _your_saga_lore_total(context.state, controller.id)
        context.engine._request_choose_objects(
            controller, candidates, "strip_all_counters",
            count=len(candidates), optional=True, source=self.source,
            prompt="Entferne einen Kapitelmarker von ausgewählten Sagas",
            then_specs=[{
                "type": "add_counters_from_saga_lore_removed_delta",
                "params": {
                    "source_id": self.source.instance_id,
                    "player_id": controller.id, "before": before,
                },
            }],
        )


class AddCountersFromSagaLoreRemovedDeltaEffect(GameEffect):
    """Garnet, Princess of Alexandria's own +1/+1 payoff tail — see
    `RemoveLoreCounterFromChosenSagasThenAddCountersEffect`. Not for direct
    card use."""

    def __init__(
        self, source_id: Optional[int] = None, player_id: Optional[str] = None,
        before: int = 0, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.source_id = source_id
        self.player_id = player_id
        self.before = int(before)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        obj = context.state.find_object(self.source_id)
        if obj is None:
            return
        n = self.before - _your_saga_lore_total(context.state, self.player_id)
        if n > 0:
            context.add_counters(obj, n, "+1/+1")


class PhaseOutProliferatedEffect(GameEffect):
    """"…then choose any number of permanents you control that had a counter put on them this way. Those
    permanents phase out." (Ripples of Potential) — the second half of a proliferate: reads the permanents
    the *same resolution's* `ProliferateEffect` gave a counter (`GameContext.proliferated_objects`), keeps
    the controller's own, and opens an optional pick-any-number (`choose_objects`, action ``phase_out``,
    RULE 702.26) — a real chooser, not a target, so a permanent the player would rather keep stays."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        candidates = [
            o for o in getattr(context, "proliferated_objects", [])
            if o in context.state.battlefield and o.controller_id == controller.id
        ]
        if candidates:
            context.engine._request_choose_objects(
                controller, candidates, "phase_out", count=len(candidates), optional=True,
                prompt="Permanents wählen, die phasen", source=self.source,
            )


from .counter_movement import MoveCountersEffect


class MoveAllPlusOneCountersFromSelfEffect(GameEffect):
    """"…move any number of +1/+1 counters from this creature onto other
    creatures." (Forgotten Ancient's upkeep ability, PAR-60.)

    Documented simplification: "any number … onto **other creatures**"
    (RULE 122's per-counter distribution across several targets) is modeled
    as moving *all* of this creature's +1/+1 counters onto a single
    up-to-one target creature — the same "no interactive any-number/divide
    prompt" simplification `AddCountersEffect._apply_divided` and
    `MoveCountersEffect`'s own kind-pick already document.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="creature", optional=True)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        tgt = targets[0] if targets else None
        if self.source is None or tgt is None or tgt is self.source:
            return
        n = int((self.source.counters or {}).get("+1/+1", 0))
        if n <= 0:
            return
        context.add_counters(self.source, -n, "+1/+1", source=self.source)
        context.add_counters(tgt, n, "+1/+1", source=self.source)
        context.recompute()


class DoubleCountersOnTargetEffect(GameEffect):
    """"Double the number of [each kind of / +1/+1] counter(s) on <object>."
    (Ferrafor, Young Yew; Vorel of the Hull Clade; Gilder Bairn; Primordial
    Hydra; Tanazir Quandrix; Kalonian Hydra; Growth Curve.) RULE 701.10e: for
    each doubled kind currently on the object, put that many *more* of that
    kind on it — a positive `context.add_counters` per kind, so "whenever a
    counter is put on" triggers fire for the new counters.

    Counts are snapshotted before any placement so a kind processed later
    doubles its *original* amount, not one already grown by an earlier
    kind's placement. When a creature carries both ``+1/+1`` and ``-1/-1``
    counters the net is preserved (RULE 704.5q would annihilate the pair on
    the next SBA regardless); every real single-kind case is exact.

    ``mode`` picks what to double: ``"target"`` (a real RULE 115 target,
    the default), ``"self"`` (the effect's own source — Primordial Hydra's
    upkeep / Dragonsguard Elite), ``"each_you_control"`` (every creature the
    controller has — Kalonian Hydra / Bristly Bill), or ``"previous_
    subject"`` (a creature an earlier clause of the same body picked —
    Growth Curve / Invigorating Surge's "…then double … on that creature").
    ``kind`` limits the doubling to one counter kind (``"+1/+1"`` on all of
    the modern cards); ``None`` doubles every kind (Vorel).
    """

    def __init__(
        self,
        target_kind: str = "creature",
        mode: str = "target",
        kind: Optional[str] = None,
        source: Optional["GameObject"] = None,
        target_count: int = 1,
        optional: bool = False,
    ) -> None:
        super().__init__(source)
        self.mode = mode
        self.kind = kind
        # ``target_count``/``optional`` is RULE 601.2c's "any number of target
        # X" idiom (Deepglow Skate): a UI cap with ``optional`` so zero is legal.
        self.target_spec = (
            TargetSpec(kind=target_kind, count=target_count, optional=optional) if mode == "target" else None
        )

    def _double_on(self, context: GameContext, obj: Any) -> None:
        counters = {k: v for k, v in counter_totals(obj).items() if v and v > 0}
        if self.kind is not None:
            counters = {self.kind: counters.get(self.kind, 0)} if counters.get(self.kind, 0) else {}
        for kind, amount in counters.items():
            context.add_counters(obj, amount, kind, source=self.source)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.mode == "self":
            if self.source is not None:
                self._double_on(context, self.source)
            return
        if self.mode == "player":
            # "Double the number of each kind of counter **you have**." (Aetheric Amplifier) — the controller's
            # own player counters (energy, experience, poison, …), snapshotted before any are added.
            player = context.state.player_by_id(getattr(self.source, "controller_id", None))
            held = {k: v for k, v in dict(player.counters).items() if v and v > 0}
            if getattr(player, "poison", 0) > 0:
                held["poison"] = player.poison
            for kind, amount in held.items():
                context.add_player_counters(player, amount, kind, source=self.source)
            return
        if self.mode == "each_you_control":
            controller_id = getattr(self.source, "controller_id", None)
            for o in list(context.state.battlefield):
                if o.is_creature and o.controller_id == controller_id:
                    self._double_on(context, o)
            return
        if self.mode == "attached":
            from ..effect_conditions import subject_of

            host = subject_of("attached", context, self.source, targets)
            if host is not None:
                self._double_on(context, host)
            return
        if self.mode == "previous_group":
            for obj in context.previous_targets:
                if obj is not None:
                    self._double_on(context, obj)
            return
        if self.mode == "previous_subject":
            previous = list(getattr(context, "previous_targets", []) or [])
            # "Whenever this creature attacks, double the number of +1/+1 counters on **it**." (Big Mother Mouser, Level Up) — with no earlier
            # clause to refer back to, "it" is the ability's own source.
            for o in previous or ([self.source] if self.source is not None else []):
                self._double_on(context, o)
            return
        for target in list(targets or []):
            if target is not None:
                self._double_on(context, target)


class CreateTokensPerCounterAmongTargetPlayerCreaturesEffect(GameEffect):
    """"Create a number of 1/1 green Saproling creature tokens equal to the
    number of counters among creatures target player controls." (Ferrafor,
    Young Yew's ETB.) ``N`` is every counter of every kind on every creature
    the chosen player controls (RULE 122 — any counter kind counts). The
    tokens are created under *this effect's* controller.
    """

    def __init__(
        self,
        power: int = 1,
        toughness: int = 1,
        colors: Optional[list[str]] = None,
        subtypes: Optional[list[str]] = None,
        token_name: str = "Saproling",
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="player")
        self.power = power
        self.toughness = toughness
        self.colors = colors or ["G"]
        self.subtypes = subtypes or ["Saproling"]
        self.token_name = token_name

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...services.token_database import synthesize_token_card

        player = targets[0] if targets else None
        creator_id = getattr(self.source, "controller_id", None)
        if player is None or creator_id is None:
            return
        pid = getattr(player, "id", None)
        n = sum(
            sum(v for v in (getattr(o, "counters", None) or {}).values() if v and v > 0)
            for o in context.state.battlefield
            if getattr(o, "is_creature", False) and o.controller_id == pid
        )
        if n <= 0:
            return
        card = synthesize_token_card(
            self.token_name, power=self.power, toughness=self.toughness,
            colors=self.colors, subtypes=self.subtypes,
        )
        context.create_token(creator_id, card, n)


class PumpEffect(GameEffect):
    """Give a target creature a temporary P/T boost and/or keywords "until end
    of turn" (Giant Growth; RULE 613.4d layer 7d + layer 6 for keywords).
    ``removed_keywords`` is the layer-6 mirror: "loses flying until end of
    turn" is stamped on ``GameObject.temp_removed_keywords`` and swept at
    cleanup with the grants.

    ``power``/``toughness`` may be negative (a "-N/-N" debuff). The change is
    an *effect* with a duration, not counters — it lives on the object's
    ``temp_*`` fields, which `continuous.recompute` folds in and the cleanup
    step (RULE 514.2) clears. Untargeted (no ``target_kind``) it pumps its own
    source, e.g. an activated "~ gets +1/+0 until end of turn". ``selector``
    (e.g. ``"creatures_you_control"``) pumps a whole *group* instead — an
    untargeted resolve-time selection (RULE 601.2c — not a target at all), the
    common Saga-chapter/anthem-spell shape "Creatures you control get +N/+N
    until end of turn" (e.g. History of Benalia's chapter III).

    ``unblockable=True`` additionally sets the target's ``temp_unblockable``
    flag (the same one `UnblockableEffect` sets) — "target creature gets
    +1/+0 until end of turn and can't be blocked this turn" (You Come to a
    River-shaped) is one *ability* with one target, not two independent
    targeting effects, so it's folded into this single effect (mirroring how
    a granted keyword already rides along in ``keywords``) rather than paired
    with a second `UnblockableEffect` that would ask for its own target.

    ``target_kind="attached_permanent"`` is a fourth mode — "{U}: Enchanted
    creature gains flying until end of turn." (Pemmin's Aura-shaped Aura
    activated ability): acts on whatever the effect's own source is
    currently `attached_to`, re-read live at resolution, no RULE 115 target
    at all — the same concept `TapEffect`'s own ``"attached_permanent"``
    mode uses, see its docstring.
    """

    def __init__(
        self,
        power: int = 0,
        toughness: int = 0,
        keywords: Optional[list[str]] = None,
        removed_keywords: Optional[list[str]] = None,
        landwalk_of_cost_referent: Optional[str] = None,
        target_kind: Optional[str] = None,
        selector: Optional[str] = None,
        unblockable: bool = False,
        source: Optional["GameObject"] = None,
        count: int = 1,
        any_number: bool = False,
        count_max: Optional[int] = None,
        optional: bool = False,
        count_selector: Optional[str] = None,
        per_recipient_controller_counter: Optional[str] = None,
        dynamic_amount: Optional[dict] = None,
        amount_from_count_selector_axis: str = "both",
        creature_filter: Optional[dict] = None,
        previous_subject: bool = False,
        referent: Optional[str] = None,
        subtypes: Optional[list[str]] = None,
        trigger_subject: bool = False,
        trigger_event_key: Optional[str] = None,
        self_multiplier: Optional[int] = None,
        self_multiplier_stat: str = "both",
        parametric_keywords: Optional[list[dict[str, Any]]] = None,
        colors: Optional[list[str]] = None,
        power_if_kicked: Optional[int] = None,
        toughness_if_kicked: Optional[int] = None,
        power_if_bargained: Optional[int] = None,
        toughness_if_bargained: Optional[int] = None,
        target_operand: Any = None,
        target_group_index: Optional[int] = None,
        keyword_options: Optional[list[str]] = None,
        keyword_options_removed: bool = False,
        group_player: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        #: "loses your choice of flying, first strike, or trample" (Walking Sponge): the picked ``keyword_options``
        #: entry is removed from the target instead of granted.
        self.keyword_options_removed = bool(keyword_options_removed)
        #: "**Creatures target player controls** get -2/-2 until end of turn" (Arms of Hadar, How to Start a Riot):
        #: the ``selector`` group is written for "you" and evaluated for the player this effect targets
        #: (``"player"`` / ``"opponent"``, RULE 115), the `DealDamageEffect.group_player` shape.
        #: PAR-342 (Silumgar, the Drifting Death): also "that player" (`event_player`) -- the defending player an ATTACKS
        #: event names (RULE 508.1b), read off the firing event, so the group needs no target.
        self.group_player = group_player if group_player in ("player", "opponent", "event_player") else None
        #: PAR-102: "gains your choice of flying, vigilance, or haste until end of turn" — the flag
        #: keywords the controller picks one of at resolution (`RulesEngine._request_keyword_choice`).
        self.keyword_options = [str(k) for k in (keyword_options or [])]
        #: "target `<c1>` or `<c2>` creature gets/gains … until end of
        #: turn" (the Weaver cycle) — `TargetSpec.colors`' OR narrowing,
        #: checked at offer time by `targeting._color_ok`. WUBRG letters.
        self.colors = tuple(colors) if colors else None
        self.power = power
        self.toughness = toughness
        self.keywords = list(keywords or [])
        self.removed_keywords = list(removed_keywords or [])
        #: RULE 702.14 + 608.2h: "gains landwalk of each of the land types of the sacrificed land" (Excavator) -- the
        #: cost-referent kind (`cost_referents.COST_REFERENT_KINDS`) whose basic land types name the landwalk
        #: qualities granted; read from the source's recorded last-known subtypes when the effect resolves.
        self.landwalk_of_cost_referent = landwalk_of_cost_referent
        #: ENG-31: "gains firebending N until end of turn" — a keyword with a
        #: number, which the flat `keywords` slug list can't carry. Written
        #: to the recipient's `temp_parametric_keywords`, the parametric
        #: sibling of `temp_keywords`. ``[{"name": str, "n": int}, ...]``.
        self.parametric_keywords = [dict(pk) for pk in (parametric_keywords or [])]
        self.selector = selector
        #: The power/toughness/keyword quality filter — kept as an attribute
        #: (not only folded into ``target_spec``) so the ``selector``-group
        #: branch of `apply` can narrow its group too ("each creature you
        #: control **with power N or less** gains `<kw>`", Earthshape).
        self.creature_filter = creature_filter
        #: RULE 702.83a Exalted — "*that* creature gets +1/+1 until end of
        #: turn": pump whichever object the firing trigger event names
        #: (`GameContext.trigger_event["instance_id"]`), not the source and
        #: not a RULE 115 target. The pump-family analogue of
        #: `AddCountersEffect.trigger_subject_key` / `GrantKeywordTo
        #: TriggerSubjectEffect` (PAR-24).
        self.trigger_subject = trigger_subject
        #: Which event field names the object (``instance_id`` unless a DAMAGE-shaped group
        #: trigger names it ``source_id`` — the binder resolves `GROUP_SUBJECT_KEY_SENTINEL`).
        self.trigger_event_key = trigger_event_key or "instance_id"
        #: "Birds, Frogs, Otters, and Rats you control get +1/+1 until end
        #: of turn." (Valley Floodcaller, MEC-41) — the ``selector``-group
        #: sibling of `AddCountersEffect.subtypes` (same "any of these
        #: subtypes" membership check against the object's own printed
        #: type line), which this effect never had despite sharing the
        #: exact same `group_selector_objects` base.
        self.subtypes = [s.lower() for s in subtypes] if subtypes else None
        self.unblockable = unblockable
        #: ENG-30: "1 or 2 target creatures … . They gain vigilance and
        #: lifelink until end of turn." (A-Bretagard Stronghold-shaped) — the
        #: pump-family sibling of `TapEffect`/`ReturnToHandEffect`'s own
        #: ``previous_subject`` pronoun mode: no target of its own, acting on
        #: whatever group the *preceding* multi-target clause chose
        #: (`GameContext.previous_targets`), which may be a variable-size
        #: range rather than a fixed count — exactly the shape a target-count
        #: *range* creates and the reason no card needed this before.
        self.previous_subject = previous_subject
        #: PAR-175: ``"created"`` -- "it"/"they" are what the preceding clause made, not an earlier pick.
        self.referent = referent
        #: "Each creature your opponents control gets -1/-1 until end of
        #: turn for each poison counter its controller has." (Phyresis
        #: Outbreak-shaped) — unlike `amount_from_trigger_event` (one
        #: shared magnitude for the whole group), each recipient's own
        #: boost scales independently by *its own controller's* count of
        #: this player-counter kind; ``power``/``toughness`` become the
        #: per-counter multiplier (``-1``) rather than a flat delta.
        #: ``selector``-only (no real card needs this on a single target).
        self.per_recipient_controller_counter = per_recipient_controller_counter
        #: The dynamic "X" in "+X/+X"/"+X/+0" — an `effect_amounts` operand, measured once for
        #: the whole group/target set this pump resolves against ("Whenever you gain life, ~ gets
        #: +X/+X" — Field-Tested Frying Pan; "…trample and +X/+X, where X is the number of
        #: creatures you control" — Craterhoof Behemoth; "-X/-X, where X is your devotion to
        #: black" — Blight-Breath Catoblepas, its operand carrying ``"multiply": -1``).
        #: ``amount_from_count_selector_axis`` says which of ``power``/``toughness`` it lands on.
        self.dynamic_amount = dynamic_amount
        #: "…gets +X/+0 until end of turn, where X is …" (Dina, Soul Steeper;
        #: Renegade Bull; Surge to Victory) — a dynamic count that lands on
        #: only one axis. ``"power"`` / ``"toughness"`` / ``"both"`` (default,
        #: the pre-existing Giant-Growth-shaped symmetric pump).
        self.amount_from_count_selector_axis = (
            amount_from_count_selector_axis
            if amount_from_count_selector_axis in ("both", "power", "toughness")
            else "both"
        )
        #: RULE 701.10/11 "double"/"triple target creature's power and
        #: toughness" (Dragonclaw Strike/Tifa's Limit Break) — a per-object
        #: amount unlike every ``amount_from_*`` above (each recipient's own
        #: *current* power/toughness, not one shared magnitude), so it's
        #: read fresh at `_pump_one` time rather than folded into a single
        #: `apply()`-wide ``self.power``/``self.toughness`` set once. ``2``
        #: doubles (a "+1x/+1x" delta on top of the base), ``3`` triples
        #: (+2x/+2x); ``None`` leaves ``power``/``toughness`` as printed.
        self.self_multiplier = self_multiplier
        #: Which half ``self_multiplier`` scales: ``"both"`` ("double the power and toughness of …"),
        #: ``"power"`` ("double target creature's power" — Bulk Up, Death Kiss; PAR-135) or
        #: ``"toughness"``. The other half is left exactly as it is.
        self.self_multiplier_stat = self_multiplier_stat
        #: MEC-82 / RULE 614: the "if this spell was kicked/bargained, that
        #: creature gets `<P2>`/`<T2>` **instead**" magnitude override — a
        #: *replacement* of this pump's own printed P/T, not a second additive
        #: effect (Final Flourish / Vayne's Treachery / Explosive Growth /
        #: Candy Grapple). The `DealDamageEffect.amount_if_kicked` shape for
        #: the pump axis; resolved once per recipient in `_pump_one` via the
        #: shared `_resolve_amount_override` chain, off the source's
        #: `kicker_count`/`bargained` flags.
        self.power_if_kicked = power_if_kicked
        self.toughness_if_kicked = toughness_if_kicked
        self.power_if_bargained = power_if_bargained
        self.toughness_if_bargained = toughness_if_bargained
        self._attached_mode = target_kind == "attached_permanent"
        self.target_operand = target_operand
        self.target_group_index = target_group_index
        if self.group_player in ("player", "opponent") and selector is not None and target_kind is None:
            self.target_spec = TargetSpec(kind=self.group_player)
        if target_kind is not None and not self._attached_mode and not previous_subject and target_operand is None:
            # PAR-15: "any number of target creatures each get +N/+N [and
            # gain `<keyword>`] until end of turn" (Aerial Formation/Ajani's
            # Presence/Colossal Heroics-shaped) — ``count`` > 1 is the same
            # "each of N gets the *full* amount" shape `AddCountersEffect`'s
            # own N>=2 mode uses (as opposed to a *divided* pool), since a
            # pump spell's whole point is every chosen creature getting the
            # stated boost independently.
            self.target_spec = TargetSpec(any_number=any_number,
                kind=target_kind, optional=optional, count=count, count_max=count_max,
                count_selector=count_selector,
                creature_filter=creature_filter, colors=self.colors,
            )

    def target_polarity(self) -> Optional[str]:
        # RULE 115.1c-adjacent (MEC-43, Grim Hireling): targets are gathered
        # *before* an activated ability's own {X} is announced/resolved
        # (`GameEngine.activate_ability`'s `effects_target_specs` call
        # happens ahead of `RulesEngine._substitute_x`, which only runs at
        # resolution), so an X-scaled "-x"/"x" `power`/`toughness` sentinel
        # can still be a bare string here — comparing it against ``0``
        # would raise. A "-"-prefixed sentinel reads as a debuff (harmful),
        # any other (a bare "x", or an int) as beneficial/neutral, matching
        # what the resolved value would report either way.
        def _is_negative(value: Any) -> bool:
            if isinstance(value, str):
                return value.startswith("-")
            return value < 0

        return "harmful" if (
            self.removed_keywords
            or _is_negative(self.power)
            or _is_negative(self.toughness)
        ) else "beneficial"

    def _kicked_magnitude(
        self, base: Any, if_kicked: Optional[int], if_bargained: Optional[int]
    ) -> Any:
        # MEC-82 / RULE 614: swap ``base`` for the kicked/bargained value when
        # the source spell was cast that way — the same override-not-additive
        # priority chain `DealDamageEffect.amount` uses.
        return self._resolve_amount_override(
            base,
            [
                (
                    if_kicked is not None
                    and (getattr(self.source, "kicker_count", 0) or 0) > 0,
                    lambda: if_kicked,
                ),
                (
                    if_bargained is not None
                    and bool(getattr(self.source, "bargained", False)),
                    lambda: if_bargained,
                ),
            ],
            stop_at_first=True,
        )

    def _referent_landwalks(self) -> list[str]:
        """RULE 702.14c: the ``<type>walk`` keywords for each basic land type the cost moved (RULE 608.2h)."""
        if not self.landwalk_of_cost_referent or self.source is None:
            return []
        from .. import combat
        records = (getattr(self.source, "cost_referents", None) or {}).get(self.landwalk_of_cost_referent, [])
        types = {word for record in records for word in record.get("subtypes", ()) if word in combat.LAND_SUBTYPES}
        return sorted(word + combat.LANDWALK_SUFFIX for word in types)

    def _pump_one(self, obj: "GameObject", keywords: Optional[list[str]] = None) -> None:
        keywords = self.keywords if keywords is None else keywords
        keywords = [*keywords, *self._referent_landwalks()]
        if self.self_multiplier:
            # RULE 701.10/11: each recipient's own *current* power/toughness
            # (post-layer-engine, so an earlier anthem in the same resolution
            # is already reflected) sets its own delta — a group-selector
            # "double each creature you control" scales every creature by
            # its own stats, not by one shared amount.
            delta = self.self_multiplier - 1
            power = delta * obj.power if self.self_multiplier_stat in ("both", "power") else 0
            toughness = delta * obj.toughness if self.self_multiplier_stat in ("both", "toughness") else 0
        else:
            power = self._kicked_magnitude(
                self.power, self.power_if_kicked, self.power_if_bargained
            )
            toughness = self._kicked_magnitude(
                self.toughness, self.toughness_if_kicked, self.toughness_if_bargained
            )
        obj.temp_power += power
        obj.temp_toughness += toughness
        obj.temp_keywords.update(keywords)
        obj.temp_removed_keywords.update(self.removed_keywords)
        for pk in self.parametric_keywords:
            name, n = pk.get("name"), pk.get("n")
            if name and n is not None:
                obj.temp_parametric_keywords[str(name)] = int(n)
        if self.unblockable:
            obj.temp_unblockable = True
        # Record a per-source breakdown for the board's per-card effect
        # summary (display-only — the aggregate ints above drive the math).
        if power or toughness or keywords or self.removed_keywords or self.parametric_keywords:
            obj.temp_effects.append(
                {
                    "source": self.source.name if self.source is not None else "Effekt",
                    "power": power,
                    "toughness": toughness,
                    "keywords": list(keywords),
                    "removed_keywords": list(self.removed_keywords),
                }
            )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.keyword_options:
            context.engine._request_keyword_choice(self, context, targets)
            return
        if self.target_group_index is not None:
            groups = getattr(context, "resolution_target_groups", None) or []
            chosen = list(groups[self.target_group_index]) if self.target_group_index < len(groups) else []
            for obj in chosen:
                self._pump_one(obj)
            if chosen:
                context.recompute()
            return
        if self.target_operand is not None:
            from ..effect_operands import object_for

            target = object_for(self.target_operand, context, self.source, targets)
            if target is not None:
                self._pump_one(target)
                context.recompute()
            return
        if self.previous_subject:
            # "it gains haste until end of turn" (PAR-30) — "it" is whatever
            # the *preceding* clause of this resolution chose (RULE 601.2c,
            # `previous_targets`) or, when that clause created rather than
            # targeted something ("create a token …. It gains haste …" —
            # God-Pharaoh's Gift, Harried Dronesmith, Mordor on the March),
            # what it *made* (`created_objects`).
            chosen = list(getattr(context, "created_objects", [])) if self.referent == "created" else (
                list(context.previous_targets) or list(getattr(context, "created_objects", []))
            )
            for obj in chosen:
                self._pump_one(obj)
            if chosen:
                context.recompute()
            return
        if self.trigger_subject:
            # RULE 702.83a Exalted: pump the object the firing event names.
            event = context.trigger_event or {}
            obj = context.state.find_object(event.get(self.trigger_event_key))
            expected_visit = event.get("instance_zone_incarnation") if self.trigger_event_key == "instance_id" else None
            if obj is not None and obj.zone == Zone.BATTLEFIELD and (
                expected_visit is None or obj.zone_incarnation == expected_visit
            ):
                self._pump_one(obj)
                context.recompute()
            return
        if self.dynamic_amount is not None:
            amount = self._measured(self.dynamic_amount, context, targets)
            if self.amount_from_count_selector_axis in ("both", "power"):
                self.power = amount
            if self.amount_from_count_selector_axis in ("both", "toughness"):
                self.toughness = amount
            if amount == 0:
                return
        if self.selector is not None:
            from ..continuous import group_selector_objects  # avoid the continuous↔effects cycle

            selector = self.selector
            if selector == "previous_selector":
                # MEC-28: "They gain first strike until end of turn."
                # (Karlach, Fury of Avernus) — "they" is whichever group the
                # *preceding clause's own mass selector* acted on, read off
                # `GameContext.previous_selector` (`_apply_effects_
                # partitioned`) rather than a selector name baked in at
                # parse time. No preceding selector clause this resolution
                # (the sentinel is unreachable any other way) → no-op.
                selector = context.previous_selector
                if not selector:
                    return
            if selector == "self_and_shared_creature_type_you_control":
                # MEC-59: RULE 205.3g "shares a creature type with ~" —
                # "it and other creatures you control that share a
                # creature type with it" (Haunted One) is self **plus**
                # every *other* creature this source's controller controls
                # whose printed subtypes overlap the source's own — read
                # directly off the source's *live* subtypes rather than a
                # fixed list, unlike every other selector here (which all
                # take their subtype filter from `self.subtypes`, a param
                # baked in at parse time).
                src = self.source
                if src is None:
                    return
                own_subtypes = set(
                    src.card.type_line.partition("—")[2].strip().lower().split()
                )
                group = [src] + [
                    obj for obj in context.state.battlefield
                    if obj is not src
                    and obj.controller_id == src.controller_id
                    and obj.is_creature
                    and own_subtypes & set(
                        obj.card.type_line.partition("—")[2].strip().lower().split()
                    )
                ]
            elif self.selector == "previous_selector":
                from .attachments_transforms import previous_group_objects

                group = previous_group_objects(context, self.source, selector)
            else:
                controller_id = getattr(_controller_of(self.source, context), 'id', None)
                if self.group_player == "event_player":
                    from .core import _event_scope_player
                    from .attachments_transforms import PLAYER_SCOPED_GROUP_KEY

                    chosen = _event_scope_player(context)
                    if chosen is None:
                        return  # no attacked player on the firing event (RULE 506.2): nobody to scope the group to
                    controller_id = chosen.id
                    context.previous_selector = {PLAYER_SCOPED_GROUP_KEY: selector, "controller_id": controller_id}
                elif self.group_player is not None:
                    chosen = targets[0] if targets else None
                    if chosen is None or getattr(chosen, "instance_id", None) is not None:
                        return  # the player target is gone / illegal: nothing to scope the group to
                    controller_id = chosen.id
                    # RULE 608.2c: "Untap them" names the creatures *that player* controlled, not the ability
                    # controller's: hand the next clause the player-scoped group (`TapEffect`'s own idiom).
                    from .attachments_transforms import PLAYER_SCOPED_GROUP_KEY

                    context.previous_selector = {PLAYER_SCOPED_GROUP_KEY: selector, "controller_id": controller_id}
                group = group_selector_objects(context.state, controller_id, selector, src=self.source)
            if self.subtypes is not None:
                group = [
                    obj for obj in group
                    if any(
                        s in obj.card.type_line.partition("—")[2].strip().lower().split()
                        for s in self.subtypes
                    )
                ]
            if self.creature_filter:
                # "each creature you control **with power N or less** gains
                # `<kw>` until end of turn" (Earthshape, PAR-30) — the
                # power/toughness/keyword quality filter this effect already
                # accepts for its *targeted* branch, applied to a
                # selector-gathered group too. `combat.matches_object_filter`
                # is the same predicate `TargetSpec.creature_filter` uses.
                from ..combat import matches_object_filter  # avoid the import cycle

                group = [o for o in group if matches_object_filter(o, self.creature_filter)]
            if self.per_recipient_controller_counter:
                base_power, base_toughness = self.power, self.toughness
                for obj in group:
                    owner = context.state.player_by_id(obj.controller_id)
                    n = getattr(owner, self.per_recipient_controller_counter, 0) if owner else 0
                    self.power, self.toughness = base_power * n, base_toughness * n
                    self._pump_one(obj)
                self.power, self.toughness = base_power, base_toughness
                context.recompute()
                return
            from .attachments_transforms import TURN_REQUIREMENT_FLAGS, _described_group, install_turn_group_static

            keywords = self.keywords
            requirements = [k for k in keywords if k in TURN_REQUIREMENT_FLAGS]
            if requirements and self.group_player is None and _described_group(self.selector):
                # RULE 611.2c: "creatures you control attack this turn if able" changes no characteristic, so the
                # requirement also binds a creature that arrives later; only the characteristic half stays locked.
                keywords = [k for k in keywords if k not in TURN_REQUIREMENT_FLAGS]
                described = dict(self.selector)
                narrowing = dict(described.get("filter") or {})
                if self.subtypes is not None:
                    narrowing["subtype_any"] = list(self.subtypes)
                narrowing.update(self.creature_filter or {})
                if narrowing:
                    described["filter"] = narrowing
                install_turn_group_static(
                    context, self.source, described, "grant_keyword", {"keywords": requirements})
            for obj in group:
                self._pump_one(obj, keywords)
            context.recompute()
            return
        if self._attached_mode:
            host_id = getattr(self.source, "attached_to", None)
            target = context.state.find_object(host_id) if host_id is not None else None
        elif self.target_spec is not None:
            if self.target_spec.any_number or self.target_spec.effective_count != 1:
                chosen = _chosen_targets(targets, len(targets or []) if self.target_spec.any_number else self.target_spec.effective_count)
                for obj in chosen:
                    self._pump_one(obj)
                if chosen:
                    # Re-derive P/T now so a lethal -X/-X is caught by the
                    # SBA pass the caller runs right after this resolution.
                    context.recompute()
                return
            target = targets[0] if targets else None
        else:
            # RULE 400.7: only an instruction acting on this source needs its original zone stay.
            incarnation = getattr(context, "resolving_source_incarnation", None)
            if (self.source is not None and incarnation is not None
                    and self.source.zone_incarnation != incarnation):
                return
            target = self.source
        if target is None:
            return
        self._pump_one(target)
        # Re-derive P/T now so a lethal -X/-X (toughness → 0) is caught by the
        # SBA pass the caller runs right after this resolution.
        context.recompute()

class SwitchPowerToughnessEffect(GameEffect):
    """RULE 701.28/613.7e: switch a permanent's power and toughness until
    end of turn (Twisted Image-shaped) — the *resolving* one-shot sibling
    of the ``"pt_switch"`` layer 7e `StaticAbility` (a granted/printed
    standing ability, PAR-81's own starting point). Stamps `GameObject.
    temp_pt_switch_count`, read by `continuous.recompute`'s layer 7e pass
    alongside any static `pt_switch` ability on the same object — an odd/
    even counter, not a bool, so two independent switches on one object
    correctly cancel back out (RULE 613 timestamp order); swept at
    cleanup the same way `temp_power`/`temp_unblockable` already are.

    ``target_kind``/``target``/``count``/``count_max`` is an ordinary RULE
    115 pick (up to N target creatures — Invert // Invent's own "up to 2").
    ``selector`` is the untargeted RULE 601.2c mass form ("each creature",
    "each creature you control" — Mannichi, the Fevered Dream), reusing
    `continuous.group_selector_objects`'s existing vocabulary rather than a
    new one. Neither set (and no target offered at all) pumps the effect's
    own ``source`` — "~'s power and toughness" (Twisted Image itself, most
    of this family's activated/triggered abilities).
    """

    def __init__(
        self,
        target_kind: Optional[str] = None,
        target: Any = None,
        count: int = 1,
        count_max: Optional[int] = None,
        optional: bool = False,
        selector: Optional[str] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.selector = selector
        self.target_spec = (
            TargetSpec(kind=target_kind, count=count, count_max=count_max, optional=optional)
            if selector is None and target_kind is not None else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.selector is not None:
            from ..continuous import group_selector_objects  # avoid the continuous<->effects cycle

            controller_id = getattr(self.source, "controller_id", None)
            group = group_selector_objects(context.state, controller_id, self.selector, src=self.source)
        elif self.target_spec is not None:
            group = _chosen_targets(targets, self.target_spec.effective_count, self.target)
        else:
            group = [self.source] if self.source is not None else []
        for obj in group:
            if obj is not None:
                obj.temp_pt_switch_count += 1
        if group:
            context.recompute()


class ScryEffect(GameEffect):
    """Scry ``count`` for the effect's controller (RULE 701.18)."""

    def __init__(
        self,
        count: Any = 1,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        #: How many: a number or an `effect_amounts` operand ("Scry X, where X is the number of
        #: creatures in your party" — Cascade Seer).
        self.count = count
        self.target_spec = TargetSpec(kind=target_kind) if target_kind else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = targets[0] if self.target_spec is not None and targets else _controller_of(self.source, context)
        if player is None:
            return
        context.scry(player, self._measured(self.count, context, targets), source=self.source)


class LookReorderTopEffect(GameEffect):
    """"Look at the top N cards of [target player's] library, then put them back in any order."
    (Sensei's Divining Top, Elemental Augury, Architects of Will.) Scry without the bottom option —
    `RulesEngine.look_reorder_top`. ``target_kind="player"`` aims it at a RULE 115 player target's
    library; the effect's controller still makes the decision."""

    def __init__(
        self,
        count: Any = 1,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        may_shuffle: bool = False,
    ) -> None:
        super().__init__(source)
        self.count = count
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        #: "You may shuffle." / "You may have that player shuffle." — a yes/no once the order is set.
        self.may_shuffle = bool(may_shuffle)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        owner = targets[0] if (self.target_spec is not None and targets) else None
        if self.target_spec is not None and owner is None:
            return
        context.look_reorder_top(
            player, self._measured(self.count, context, targets), library_owner=owner, source=self.source,
            may_shuffle=self.may_shuffle,
        )


class SurveilEffect(GameEffect):
    """Surveil ``count`` for the effect's controller (RULE 701.31)."""

    def __init__(self, count: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.surveil(player, self.count, source=self.source)


class HealEffect(GameEffect):
    """RULE 701.69a: "heal all damage from `<permanent>`" / "damage … is
    healed" — remove all marked damage (`RulesEngine.heal`) from the chosen
    permanent(s).

    ``selector`` (a structured `continuous.group_selector_objects` selector) heals a group; otherwise the
    RULE 115 ``targets``; otherwise, with neither, ``self.source`` (a bare
    "heal all damage from ~"). No amount — see `RulesEngine.heal`.
    """

    def __init__(
        self, selector: Optional[str] = None, source: Optional["GameObject"] = None
    ) -> None:
        super().__init__(source)
        self.selector = selector

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.selector is not None:
            from ..continuous import group_selector_objects  # avoid the continuous↔effects cycle

            controller_id = getattr(self.source, "controller_id", None)
            group = group_selector_objects(
                context.state, controller_id, self.selector, src=self.source
            )
        elif targets:
            # a permanent target has an `instance_id`; a player target doesn't
            group = [t for t in targets if getattr(t, "instance_id", None) is not None]
        elif self.source is not None:
            group = [self.source]
        else:
            group = []
        for obj in group:
            context.engine.heal(obj)


class FateSealEffect(GameEffect):
    """Fateseal ``count`` (RULE 701.29a): the effect's controller looks at
    the top ``count`` cards of an opponent's library and puts any number on
    the bottom, the rest back on top in any order — scry aimed at someone
    else's deck. No target: with several living opponents the controller
    chooses whose library is looked at as the effect resolves (RULE 608.2d,
    `RulesEngine._request_effect_opponent`)."""

    def __init__(self, count: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.fateseal(player, self.count, source=self.source)


class LookTopSelectEffect(GameEffect):
    """"Look at the top N cards of your library. Put M of them into your
    hand and the rest `<destination>`." (RULE 701.19-adjacent — Anticipate/
    Dig Through Time/Diabolic Vision/Ancestral Memories-shaped) — the
    fixed-selection-count sibling of scry/surveil, see
    `RulesEngine.look_top_select`."""

    def __init__(
        self,
        count: int = 1,
        select_count: int = 1,
        rest_destination: str = "library_bottom",
        rest_order: Optional[str] = None,
        select_optional: bool = False,
        select_filter: Optional[dict[str, Any]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.count = count
        self.select_count = select_count
        self.rest_destination = rest_destination
        self.rest_order = rest_order
        #: "You **may** reveal a **creature card with power 3 or less**…"
        #: (Water Tribe Rallier) — see `RulesEngine.look_top_select`.
        self.select_optional = select_optional
        self.select_filter = select_filter

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.look_top_select(
                player, self._measured(self.count, context, targets), self.select_count, self.rest_destination,
                self.rest_order, select_optional=self.select_optional,
                select_filter=self.select_filter,
            )


class ManifestEffect(GameEffect):
    """Manifest (RULE 701.40a) or cloak (RULE 701.58a) the top ``count``
    cards of the effect controller's library.

    One effect for both keyword actions because they *are* the same action
    bar one characteristic — a cloaked permanent has ward {2} (701.58a) —
    which `RulesEngine.manifest` takes as its ``kind``, exactly the way the
    engine already parameterizes morph vs. disguise."""

    def __init__(
        self, count: int = 1, kind: str = "manifest", player: Optional[str] = None,
        source: Optional["GameObject"] = None, library_of: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.count = count
        self.kind = kind
        self.player = player
        #: ``"that_player"``: "manifest the top card of **that player's** library" (Orochi Soul-Reaver) -- the cards come
        #: from the library of the player the firing trigger names, but the face-down permanents enter under this
        #: effect's controller (RULE 701.40a: the manifesting player puts the card onto the battlefield).
        self.library_of = library_of

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if self.player == "previous_target_controller" and context.previous_targets:
            controller_id = getattr(context.previous_targets[0], "controller_id", None)
            if controller_id is not None:
                player = context.state.player_by_id(controller_id)
        library_owner = None
        if self.library_of == "that_player":
            from ..targeting import trigger_player_antecedent  # function-scoped: targeting<->effects cycle

            antecedent_id = trigger_player_antecedent(context.state, context.trigger_event)
            if antecedent_id is None:
                return  # RULE 608.2b: "that player" is not identifiable, so there is no library to take from
            library_owner = context.state.player_by_id(antecedent_id)
        if player is not None:
            # "Manifest the top card of your library, then put X +1/+1
            # counters on **it**." (Wildcall) — the manifested permanent is
            # the next clause's referent, the same `created_objects` a token
            # maker fills.
            context.created_objects.extend(context.manifest(player, self.count, kind=self.kind, library_owner=library_owner))


class ManifestDreadEffect(GameEffect):
    """"Manifest dread": look at the top two cards of your library, put one
    onto the battlefield face down and the other into your graveyard (RULE
    701.40a plus a look-and-choose wrapper).

    The choice is a real interactive one (`RulesEngine._request_manifest_dread`)
    rather than "take the top card", since which of the two is worth
    manifesting — and which is worth *binning*, for a graveyard deck — is
    the whole decision the mechanic exists for."""

    def __init__(self, source: Optional["GameObject"] = None, player: Optional[str] = None) -> None:
        super().__init__(source)
        #: ``"previous_target_controller"``: "counter target spell. **Its controller** manifests dread" (Fear of
        #: Impostors) -- the same referent `ManifestEffect.player` reads.
        self.player = player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if self.player == "previous_target_controller" and context.previous_targets:
            controller_id = getattr(context.previous_targets[0], "controller_id", None)
            if controller_id is not None:
                player = context.state.player_by_id(controller_id)
        if player is not None:
            # "…manifest dread, then attach ~ to that creature": a library of one card manifests at once.
            context.created_objects.extend(context._request_manifest_dread(player))


class ExploitEffect(GameEffect):
    """RULE 702.110a Exploit: "When this creature enters, you may sacrifice a creature." The creature may be
    the exploiter itself; sacrificing one is what makes it "exploit a creature" (RULE 702.110b — the
    ``exploit`` choose-action fires `EventType.EXPLOITS`, which "when ~ exploits a creature" triggers read)."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        candidates = [
            obj for obj in context.state.battlefield
            if getattr(obj, "controller_id", None) == player.id and getattr(obj, "is_creature", False)
        ]
        if not candidates:
            return
        context.engine._request_choose_objects(
            player, candidates, "exploit", count=1, optional=True, source=self.source,
            prompt="Exploit: you may sacrifice a creature.",
        )


class TurnFaceUpChosenEffect(GameEffect):
    """"You may turn a permanent you control face up." (Zimone, Mystery
    Unraveler) — an effect, not the RULE 116.2b special action, so no cost
    is paid; the controller picks one of their face-down permanents.
    `RulesEngine.turn_face_up` keeps an instant or sorcery face down (RULE
    701.40g/701.58g)."""

    def __init__(self, source: Optional["GameObject"] = None, optional: bool = True,
                 creature_only: bool = False, trigger_subject_key: Optional[str] = None) -> None:
        super().__init__(source)
        self.optional = bool(optional)
        self.creature_only = bool(creature_only)
        #: "Turn **that creature** face up" (Staff Room) — the firing event's object instead of a pick from the
        #: controller's face-down permanents, the same read `AddCountersEffect.trigger_subject_key` makes.
        self.trigger_subject_key = trigger_subject_key

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        if self.trigger_subject_key:
            obj_id = (context.trigger_event or {}).get(self.trigger_subject_key)
            subject = context.state.find_object(obj_id) if obj_id is not None else None
            if subject is not None and getattr(subject, "face_down", False):
                context.engine.turn_face_up(subject)
            return
        candidates = [
            obj for obj in context.state.battlefield
            if getattr(obj, "face_down", False)
            and getattr(obj, "controller_id", None) == player.id
            and (not self.creature_only or getattr(obj, "is_creature", False))
        ]
        if not candidates:
            return
        context.engine._request_choose_objects(
            player, candidates, "turn_face_up", count=1, optional=self.optional,
            source=self.source, prompt="Choose a face-down permanent to turn face up.",
        )


class CreateNamedCardTokenEffect(GameEffect):
    """"Create a token that's a copy of `<a specific named real card>`" (RULE
    111.5 / 707.2 — The Joiner of Cats' "a … copy of **Lurrus of the
    Dream-Den**"). Unlike `CopyPermanentEffect` (copies a permanent already
    on the battlefield) or `CreateTokenEffect` (synthesises a vanilla token
    from inline stats / the token catalogue), the copiable values come from
    a real card resolved by name out of the card cache
    (`services.card_database.default_card_database`), so the token has that
    card's actual abilities.

    ``card_name`` is clamped parser data (a string, never code). If the name
    doesn't resolve — an offline/empty cache — the effect is a no-op rather
    than raising: the token simply isn't created (RULE 608.2b, "as much as
    possible")."""

    def __init__(
        self,
        card_name: str = "",
        count: int = 1,
        tapped: bool = False,
        attacking: bool = False,
        not_legendary: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.card_name = card_name
        # clamped like any effect magnitude (`spec._clamp_params` doesn't
        # reach a nested `miss_effect_specs` entry's own params).
        self.count = max(1, min(int(count), 100))
        self.enter_tapped = bool(tapped)
        self.enter_attacking = bool(attacking)
        self.not_legendary = bool(not_legendary)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if not self.card_name:
            return
        from ...services.card_lookup import card_by_name

        card = card_by_name(self.card_name)
        if card is None:
            return
        if self.not_legendary:
            card = card.as_copy(not_legendary=True)
        controller_id = (
            self.source.controller_id if self.source is not None
            else context.active_player.id
        )
        made = context.create_token(controller_id, card, self.count) or []
        if self.enter_tapped:
            for token in made:
                token.tapped = True
        if self.enter_attacking:
            for token in made:
                context.engine.put_onto_battlefield_attacking(token)
        context.created_objects.extend(made)


#: The `GameContext` same-resolution accumulator names `CreateTokenEffect.
#: count_from_context` will read — a closed whitelist so parser-derived text
#: can never name an arbitrary `GameContext` attribute (mirrors the intent of
#: `_resolve_extra_counter_amount`'s own ``count_from_context`` key, which
#: today also only ever carries this one name).
_TOKEN_COUNT_CONTEXT_ACCUMULATORS: frozenset[str] = frozenset({
    "objects_exiled_this_way", "cards_put_into_graveyard_this_way",
    # "…create a token for each nontoken creature you controlled that was
    # destroyed this way." (Ceaseless Conflict, PAR-60) — bumped by
    # `DestroyEffect` in the same resolution. Documented simplification:
    # it counts *every* permanent destroyed this way, not just your
    # nontoken creatures.
    "permanents_destroyed_this_way",
})


class AttackedCurseGoldEffect(GameEffect):
    """"Whenever enchanted player is attacked, create a Gold token. Each opponent attacking that
    player does the same." (Curse of Opulence)

    Fired by `EventType.PLAYER_ATTACKED`, which is one event per *(attacking player, defending
    player)* group; the Curse is a single trigger per combat, so its controller gets their Gold
    only once per turn (``curse_gold_turn`` on the Curse), while every attacking opponent — one
    event each — gets their own. A controller attacking their own Curse's player is not "an
    opponent", so they get no second token.

    ``token`` carries the `CreateTokenEffect` arguments of the token the Curse makes (Gold by default; Curse of
    Disturbance's 2/2 black Zombie is the same shape).
    """

    def __init__(self, token: Optional[dict[str, Any]] = None, source: Optional[GameObject] = None) -> None:
        super().__init__(source)
        self.token = dict(token) if token else {"token_name": "Gold"}

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        turn = context.state.internal_turn.number
        if getattr(self.source, "curse_gold_turn", None) != turn:
            self.source.curse_gold_turn = turn
            CreateTokenEffect(**self.token, source=self.source).apply(context, None)
        attacker_id = (context.trigger_event or {}).get("attacking_player_id")
        if attacker_id is not None and attacker_id != self.source.controller_id:
            CreateTokenEffect(
                **self.token, creators="trigger_attacking_player", source=self.source,
            ).apply(context, None)


class CreateTokenEffect(GameEffect):
    """Create one or more token permanents (RULE 111.5 / 701.6).

    A **named** token (``token_name`` with no inline stats) is looked up in the
    curated `TokenDatabase` so it keeps its real abilities (a Treasure's mana
    ability, a Clue's sacrifice-to-draw); an **inline** token (power/toughness
    + colours + subtypes from the oracle clause) is synthesized. Either way the
    created objects are flagged tokens, so RULE 704.5d removes them the instant
    they leave the battlefield. The tokens are created under the effect's
    controller (its source's controller, else the active player).

    ``count_selector``, when given, overrides ``count`` with a live
    `continuous.count_selector` evaluation at resolve time — "create X
    Treasure tokens, where X is the number of artifacts and enchantments
    your opponents control" (Dockside Extortionist-shaped), scoped to the
    effect's own controller the same way a per-count anthem's ``power_
    count`` is.

    ``creators`` is who does the creating: the effect's own controller by
    default, or **every** player / every opponent ("Each player creates three
    tapped 1/1 white Warrior creature tokens." — The War Games), each getting
    their own ``count`` tokens under their own control. ``tapped`` is the
    "creates a **tapped** …" wording (RULE 110.5a — a permanent enters
    untapped unless an effect says otherwise), applied as the token enters
    rather than as a separate tap, so nothing sees it untapped in between.

    Whatever it creates is appended to `GameContext.created_objects`, which
    is how a following clause says "**the tokens** are goaded".
    """

    #: `attach_host` values (see ``__init__``).
    _ATTACH_HOSTS = ("target", "source", "previous_subject", "iteration_item")

    _CREATORS = frozenset(
        {
            "you", "each_player", "each_opponent", "previous_target_controller", "target",
            "trigger_subject_controller", "trigger_attacking_player", "iteration_item_controller",
            "chosen_player", "source_controller", "trigger_subject_owner",
        }
    )

    def __init__(
        self,
        count: int = 1,
        token_name: Optional[str] = None,
        target_kind: Optional[str] = None,
        power: Optional[int] = None,
        toughness: Optional[int] = None,
        colors: Optional[list[str]] = None,
        subtypes: Optional[list[str]] = None,
        keywords: Optional[list[str]] = None,
        source: Optional["GameObject"] = None,
        count_selector: Optional[str] = None,
        creators: str = "you",
        tapped: bool = False,
        attacking: bool = False,
        blocking: bool = False,
        attacks_event_player: bool = False,
        legendary: bool = False,
        pt_amount: Optional[dict] = None,
        extra_counters: Optional[dict[str, Any]] = None,
        grant_self_anthem: Optional[dict[str, Any]] = None,
        is_artifact: bool = False,
        parametric_keywords: Optional[list[dict[str, Any]]] = None,
        per_opponent: bool = False,
        defender_planeswalker: bool = False,
        token_dies_gain_life: Optional[int] = None,
        oracle_text: str = "",
        vehicle: bool = False,
        is_enchantment: bool = False,
        is_land: bool = False,
        then_trigger: Optional[list[dict[str, Any]]] = None,
        then_trigger_condition: Optional[dict[str, Any]] = None,
        counts_by_player: Optional[dict[str, int]] = None,
        simultaneous_creators: bool = False,
        attach_host: Optional[str] = None,
        attach_target_kind: Optional[str] = None,
        attach_target_optional: bool = False,
        snow: bool = False,
    ) -> None:
        super().__init__(source)
        #: "create a colorless Snow artifact token named Icy Manalith" (RULE 205.4a): the Snow supertype.
        self.snow = bool(snow)
        self.counts_by_player = counts_by_player
        self.simultaneous_creators = simultaneous_creators
        #: "…a 2/2 black Horror **enchantment creature** token" (Phenomenon Investigators).
        self.is_enchantment = bool(is_enchantment)
        #: "create a tapped Planet **land** token named New Planet with \"{T}: Add …\"" (RULE 111.10/205.3i).
        self.is_land = bool(is_land)
        self.then_trigger_specs = list(then_trigger or [])
        self.then_trigger_condition = then_trigger_condition
        #: "create an X/X colorless Vehicle artifact token" (Pia Nalaar, Chief Mechanic) — ``power``/``toughness``
        #: are the Vehicle's printed P/T (`synthesize_token_card` ``vehicle``); its Crew comes from ``oracle_text``.
        self.vehicle = bool(vehicle)
        #: "…creature token with \"when ~ dies, you gain N life.\"" — the
        #: STX Pest token's own printed death trigger (Blight Mound, Feral
        #: Appetite, Pest Rescuer, Hunt for Specimens, …). A `dies` →
        #: `gain_life` `TriggeredAbility` bound onto each created token right
        #: after it enters (RULE 603.6d — the token's own ability, so its
        #: controller is the token's controller), the triggered-ability
        #: sibling of ``grant_self_anthem``'s baked-on static.
        self.token_dies_gain_life = (
            int(token_dies_gain_life) if token_dies_gain_life is not None else None
        )
        #: "…colorless Construct **artifact** creature token…" — see
        #: `synthesize_token_card`'s own ``is_artifact`` docstring for why
        #: this can't just be inferred from ``colors=[]``: plenty of
        #: legitimately colorless non-artifact tokens exist too.
        self.is_artifact = is_artifact
        #: "…create a 0/0 … Construct … token with '~ gets +1/+1 for each
        #: artifact you control.'" (Urza's Saga's own chapter II) — a
        #: self-scaling P/T static baked *onto the created token itself*,
        #: not the effect's source. Built via the same ``anthem`` factory
        #: an oracle-parsed "creatures you control get +N/+N" static uses
        #: (``power``/``toughness``/``power_count``/``toughness_count``,
        #: `continuous._pt_mod_count`'s selector vocabulary), appended to
        #: each created token's own `GameObject.static_effects` right after
        #: it enters — the same "append a static at resolve time" idiom
        #: `GrantGraveyardCastPermissionThisTurnEffect` already uses, just
        #: permanent (no ``expires_turn``) since a token's granted ability
        #: is part of its own definition, not a turn-scoped grant.
        self.grant_self_anthem = dict(grant_self_anthem) if grant_self_anthem else None
        #: How many tokens: a number, or an `effect_amounts` operand measured at resolution
        #: ("create twice X tokens" — Pest Infestation; "that many" — Lathril, Blade of the
        #: Elves; "a token for each +1/+1 counter on it" — Hangarback Walker; "…equal to its
        #: power" — Goldvein Hydra; "…for each creature card exiled this way" — Midnight Ritual).
        self.count = count
        self.token_name = token_name
        #: Inline rules text makes this a specifically-authored token rather
        #: than a lookup of a same-named curated token.  In particular, an
        #: Aura token needs its printed "Enchant creature" text to bind its
        #: attachment keyword before a following `attach` clause resolves.
        self.oracle_text = oracle_text
        self.power = power
        self.toughness = toughness
        self.colors = colors or []
        self.subtypes = subtypes or []
        self.keywords = keywords or []
        #: ENG-31: "create a 2/2 red Soldier creature token with firebending
        #: N" (Fire Nation Attacks/Occupation) — a keyword with a number the
        #: flat `keywords` list can't hold. Docked onto each created token's
        #: own `parametric_keywords` + its ATTACKS mana ability synthesized,
        #: right after it enters — a *printed* part of the token's
        #: definition, not a layer-6 grant. ``[{"name": str, "n": int}, ...]``.
        self.parametric_keywords = [dict(pk) for pk in (parametric_keywords or [])]
        self.count_selector = count_selector
        self.creators = creators if creators in self._CREATORS else "you"
        #: "**Target player** creates a Treasure token." (Prismari Command)
        #: — a real RULE 115 player target whose chosen player does the
        #: creating (``creators="target"``).
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        #: "Create a Wicked Role token attached to [up to one] target creature" (RULE 303.4f/303.4g, 111.10): an Aura
        #: token that enters already attached to a host chosen first. ``attach_host`` is ``"target"`` (this effect's own
        #: RULE 115 requirement, ``attach_target_kind``, optional for "up to one"), ``"source"`` ("attached to it" in an
        #: enters trigger), ``"previous_subject"`` ("attached to it / that creature" after an earlier pick) or
        #: ``"iteration_item"`` (the member a "for each …" pass is on). With no
        #: legal host nothing is created at all (303.4g: an Aura token that can't enchant anything "isn't created").
        self.attach_host = attach_host if attach_host in self._ATTACH_HOSTS else None
        if self.attach_host == "target":
            self.target_spec = TargetSpec(kind=attach_target_kind or "creature", optional=bool(attach_target_optional))
        #: "**For each opponent**, [you] create a … token[ that's tapped and
        #: attacking that opponent]." (Endless Foot Assault, Stampede Surfer)
        #: — the effect's own controller makes one token *per opponent*, and
        #: when ``attacking`` each token is put into combat attacking a
        #: *distinct* opponent (RULE 508.4a's defender choice made per token
        #: rather than by the shared auto-pick). Distinct from
        #: ``creators="each_opponent"`` (there each opponent makes their own).
        self.per_opponent = bool(per_opponent)
        #: "…tapped and attacking **that player or a planeswalker they control**" (Adeline): the token's
        #: controller may attack a planeswalker of the player it was put in against (RULE 508.4a).
        self.defender_planeswalker = bool(defender_planeswalker)
        self.tapped = bool(tapped)
        #: "…create a … token that's **tapped and attacking**." (RULE 508.4 —
        #: Captain's Claws, Basri Ket, Anim Pakal, the "whenever ~ attacks,
        #: make a token" family). ``tapped`` above handles the tap; this puts
        #: the fresh token into the current combat via `RulesEngine.put_onto_
        #: battlefield_attacking` right after it enters.
        self.attacking = bool(attacking)
        #: PAR-353 (Brimaz, King of Oreskos): "...create a token that's **blocking that creature**" -- the token enters the
        #: battlefield blocking the attacker the firing BLOCKS event names (`RulesEngine._put_onto_battlefield_blocking`).
        self.blocking = bool(blocking)
        #: PAR-286, RULE 508.4 / 506.3: "…tapped and attacking **that player**" (Seraphic Greatsword) -- the token
        #: attacks the player the firing attack event names (``defending_player_id``), not an auto-chosen defender.
        self.attacks_event_player = bool(attacks_event_player)
        self.legendary = bool(legendary)
        #: "…create an Incubator token with two +1/+1 counters on it…"
        #: (Glissa, Herald of Predation's Incubate) — ``{"kind": "+1/+1",
        #: "count": 2}``, put on each created token right after it enters,
        #: the same shape `_request_search`'s own ``extra_counters`` uses
        #: for a found card reaching the battlefield.
        self.extra_counters = dict(extra_counters) if extra_counters else None
        #: "…create an X/X blue Shark creature token with flying, where X is that spell's mana
        #: value." (Shark Typhoon-shaped) — an `effect_amounts` operand measured fresh at resolve
        #: time, always symmetric X/X in practice, so one field sets both ``power``/``toughness``.
        self.pt_amount = pt_amount

    def _resolve_extra_counter_amount(self, context: GameContext) -> int:
        """How many ``extra_counters`` to place on each created token.

        A plain ``count`` is a literal; the dynamic PAR-30 forms, all read
        fresh at resolve time and clamped to `spec.MAX_EFFECT_MAGNITUDE` (a
        hostile board count can't wedge the session):

        - ``count_from_count_selector`` — a `continuous.count_selector`
          ("Incubate X, where X is the number of lands you control" —
          Glistening Dawn).
        - ``count_from_trigger_event`` — the firing event's own field
          ("…where X is that spell's mana value" — Chrome Host Seedshark;
          "…where X is its power" off a DIES event — Bloated Processor).
        - ``count_from_context`` — a `GameContext` same-resolution
          accumulator name; only ``"objects_exiled_this_way"`` today
          ("Exile all creatures. Incubate X, where X is the number of
          creatures exiled this way." — Sunfall).
        - ``count_from_subject`` — a ``"<who>_<char>"`` string reading a
          characteristic off an object this effect never targets itself
          (`GainLifeEffect.amount_from_subject`'s idiom): ``who`` is
          ``self`` / ``previous_subject`` / ``trigger_subject``, ``char``
          is ``power`` / ``toughness`` / ``mana_value``. "Exile target
          nonland permanent. Its controller incubates X, where X is its
          mana value." — Excise the Imperfect (``previous_subject_mana_
          value``; RULE 608.2h last-known info, the permanent is gone)."""
        ec = self.extra_counters or {}
        from ...parser.oracle.spec import MAX_EFFECT_MAGNITUDE

        if ec.get("count_from_trigger_event"):
            event = context.trigger_event
            raw = int((event or {}).get(str(ec["count_from_trigger_event"])) or 0)
        elif ec.get("count_from_context"):
            raw = int(getattr(context, str(ec["count_from_context"]), 0) or 0)
        elif ec.get("count_from_subject"):
            raw = _characteristic_of_subject(context, self.source, str(ec["count_from_subject"]))
        elif ec.get("count_from_count_selector"):
            from .. import continuous  # function-scoped: avoid an import cycle

            controller_id = getattr(self.source, "controller_id", None)
            raw = continuous.count_selector(
                context.state, controller_id, ec["count_from_count_selector"],
                source=self.source,
            )
        else:
            raw = int(ec.get("count", 1) or 0)
        return max(0, min(int(raw), MAX_EFFECT_MAGNITUDE))

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        self._create_tokens(context, targets)

    def _create_tokens(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...services.token_database import default_token_database, synthesize_token_card

        power, toughness = self.power, self.toughness
        if self.pt_amount is not None:
            x = self._measured(self.pt_amount, context, targets)
            # RULE 111.4 / 208.2: "an X/1 token, where X is ..." (Urabrask's Forge) states a fixed toughness; a zero
            # or absent toughness is the "X/X" shape, where the measured amount is both.
            power, toughness = x, (self.toughness or x)
        card = None
        # A bare named token (no inline stats) → the curated catalogue, so it
        # keeps its printed abilities. Inline stats always synthesize.
        if self.token_name and power is None and toughness is None and not self.oracle_text:
            card = default_token_database().get_token(self.token_name)
        if card is None:
            card = synthesize_token_card(
                self.token_name or (self.subtypes[0] if self.subtypes else "Token"),
                power=power,
                toughness=toughness,
                colors=self.colors,
                subtypes=self.subtypes,
                keywords=self.keywords,
                oracle_text=self.oracle_text,
                legendary=self.legendary,
                is_artifact=self.is_artifact,
                vehicle=self.vehicle,
                is_enchantment=self.is_enchantment,
                is_land=self.is_land,
                snow=self.snow,
            )
        controller_id = getattr(context, "acting_player_id", None) or (
            self.source.controller_id if self.source is not None
            else context.active_player.id
        )
        count = self.count
        if self.count_selector:
            from .. import continuous  # avoid the continuous↔effects import cycle

            count = continuous.count_selector(
                context.state, controller_id, self.count_selector, source=self.source
            )
        count = self._measured(count, context, targets)
        # "For each opponent, [you] create …" — one token apiece, all under
        # this effect's controller; when ``attacking`` each is paired with a
        # distinct opponent as its defender below.
        per_opp_defenders: list[str] = []
        if self.per_opponent:
            opponents = [
                p.id for p in context.state.living_players() if p.id != controller_id
            ]
            if not opponents:
                return
            # ``self.count`` tokens *per* opponent (usually 1); the defender
            # list repeats each opponent that many times so token i still
            # lines up with an opponent in the ``attacking`` zip below.
            per_opp_defenders = [o for o in opponents for _ in range(max(1, self.count))]
            count = len(per_opp_defenders)
        if count <= 0:
            return
        attach_to = None
        if self.attach_host is not None:
            host = self._attach_host_object(context, targets, card, controller_id)
            if host is None:
                return  # RULE 303.4g: no legal permanent to enchant, so the Aura token is not created
            attach_to = host.instance_id
        if self.per_opponent:
            creator_ids = [controller_id]
        elif self.creators == "each_player":
            creator_ids = [p.id for p in context.state.living_players()]
        elif self.creators == "each_opponent":
            creator_ids = [p.id for p in context.state.living_players() if p.id != controller_id]
        elif self.creators == "source_controller":
            # "…they may tap that permanent. If they don't, **you** create a 1/1 Vampire" (Charismatic Conqueror) --
            # the ability's own controller even though the branch runs as another player (RULE 109.5, `acting_player_id`).
            owner = getattr(self.source, "controller_id", None)
            creator_ids = [owner] if owner is not None else []
        elif self.creators == "previous_target_controller":
            # "Exile target nonland permanent. **Its controller** incubates
            # X…" (Excise the Imperfect) — the token's creator is whoever
            # controlled the just-exiled permanent (its last-known
            # controller, RULE 608.2h — it is already gone), not this
            # spell's own controller. No previous target → nobody incubates.
            prev = list(getattr(context, "previous_targets", []) or [])
            owner = getattr(prev[0], "controller_id", None) if prev else None
            creator_ids = [owner] if owner is not None else []
        elif self.creators == "trigger_subject_controller":
            # "whenever a Sliver deals combat damage to a player, its
            # controller may create a 1/1 colorless Sliver creature token."
            # (Brood Sliver, PAR-117) — RULE 603.1's group-subject sibling
            # of ``previous_target_controller`` above, the same
            # `MillEffect.selector` of this name already reads: whichever
            # object satisfied this ability's own trigger condition, via
            # `effect_conditions.subject_of("entering", ...)`.
            from .. import effect_conditions  # function-scoped: effects↔conditions cycle

            subject = effect_conditions.subject_of("entering", context, self.source, targets)
            owner = getattr(subject, "controller_id", None)
            creator_ids = [owner] if owner is not None else []
        elif self.creators == "iteration_item_controller":
            # "For each creature exiled this way, **its controller** creates a 4/4 …" (Hour of Need, Descent of
            # the Dragons) — the loop item is the just-removed object, so its last-known controller (RULE 608.2h)
            # is the creator, once per item.
            owner = getattr(getattr(context, "iteration_item", None), "controller_id", None)
            creator_ids = [owner] if owner is not None else []
        elif self.creators == "trigger_subject_owner":
            # "When ~ leaves the battlefield, **its owner** creates ..." (Yes Man): RULE 108.3 the owner the leaves event
            # recorded, not the controller (the permanent may have been given away).
            owner = (context.trigger_event or {}).get("owner_id")
            creator_ids = [owner] if owner is not None else []
        elif self.creators == "trigger_attacking_player":
            # "…each opponent attacking that player does the same." (Curse of Opulence) — the
            # attacking player the firing `PLAYER_ATTACKED` event names.
            attacker_id = (context.trigger_event or {}).get("attacking_player_id")
            creator_ids = [attacker_id] if attacker_id is not None else []
        elif self.creators == "chosen_player":
            # "Choose an opponent. You and **that player** each create …" (Benevolent Offering) -- the pick
            # `_request_choose_player` stamped (RULE 608.2d: chosen on resolution, not targeted).
            from .. import effect_conditions  # function-scoped: effects↔conditions cycle

            chosen = effect_conditions.subject_of("chosen_player", context, self.source, targets)
            pid = getattr(chosen, "id", None)
            creator_ids = [pid] if pid is not None else []
        elif self.creators == "target":
            # "Target player creates a Treasure token." (Prismari Command) —
            # the chosen player, from this effect's own RULE 115 target.
            tgt = targets[0] if targets else None
            pid = getattr(tgt, "id", None)
            creator_ids = [pid] if pid is not None else []
        else:
            creator_ids = [controller_id]
        if self.simultaneous_creators:
            from .battlefield_batches import start_token_batch

            creators = set(creator_ids)
            groups = [
                (p.id, card, count if self.counts_by_player is None else
                 self._measured(self.counts_by_player.get(p.id, 0), context, None))
                for p in context.state.living_players_apnap() if p.id in creators
            ]
            start_token_batch(context, groups, self.source)
            return
        self._create_for_players(context, creator_ids, card, count, per_opp_defenders, context.created_objects, attach_to)

    def _attach_host_object(self, context, targets, card, controller_id):
        """The permanent an Aura token enters attached to (see ``attach_host``), or ``None`` when it has no legal one:
        nothing chosen for "up to one", the host gone, or the token could not legally enchant it (protection from
        enchantments, wrong quality, phased out; RULE 303.4g, 702.16)."""
        from ...models.game.game_object import GameObject, Zone

        if self.attach_host == "target":
            host = next((t for t in (targets or []) if t is not None), None)
        elif self.attach_host == "source":
            host = self.source
        elif self.attach_host == "iteration_item":
            # RULE 101.4 / 303.4f: "for each creature …, create a Role token attached to that creature" -- one pass per
            # member, each token entering attached to the member that pass is on.
            host = getattr(context, "iteration_item", None)
        else:
            host = next((t for t in (getattr(context, "previous_targets", None) or []) if t is not None), None)
        if host is None or getattr(host, "zone", None) != Zone.BATTLEFIELD:
            return None
        probe = GameObject(card, owner_id=controller_id, zone=Zone.EXILE, is_token=True)
        from ..binding.core import bind_from_catalogue  # function-scoped: the binder imports the registry

        bind_from_catalogue(probe)  # reads the token's own "Enchant creature" quality
        probe.controller_id = controller_id
        return host if context.engine._attachment_legal(probe, host, check_control=False) else None

    def _create_for_players(self, context, creator_ids, card, count, defenders, created_sink, attach_to=None):
        if not creator_ids:
            return
        payload = {
            "kind": "token_effect", "effect": self, "creator_id": creator_ids[0],
            "remaining_creators": list(creator_ids[1:]), "token_card": card, "count": count,
            "defenders": list(defenders), "created_sink": created_sink,
            "extra_counter_amount": self._resolve_extra_counter_amount(context) if self.extra_counters else 0,
            "trigger_event": getattr(context, "trigger_event", None),
            "source_incarnation": getattr(context, "resolving_source_incarnation", None),
        }
        if isinstance(context, GameContext):
            context.engine.create_token(creator_ids[0], card, count, on_created=payload, attach_to=attach_to)
        else:
            self._finish_creation(context, context.create_token(creator_ids[0], card, count) or [], payload)

    def _finish_creation(self, context, made, payload):
        creator_id, per_opp_defenders = payload["creator_id"], payload["defenders"]
        if self.tapped:
            for token in made:
                token.tapped = True
        defender_picks: list[tuple[Any, Optional[str]]] = []
        if self.attacking and self.per_opponent:
            # RULE 508.4a per token: token i attacks opponent i.
            for token, opp_id in zip(made, per_opp_defenders):
                opp = context.state.player_by_id(opp_id)
                context.engine.put_onto_battlefield_attacking(
                    token,
                    defender={"kind": "player", "id": opp_id,
                              "label": getattr(opp, "name", opp_id)},
                )
                defender_picks.append((token, opp_id))
        elif self.attacking:
            event_defender = (context.trigger_event or {}).get("defending_player_id") if self.attacks_event_player else None
            for token in made:
                if event_defender is not None:
                    named = context.state.player_by_id(event_defender)
                    context.engine.put_onto_battlefield_attacking(
                        token, defender={"kind": "player", "id": event_defender, "label": getattr(named, "name", event_defender)},
                    )
                else:
                    context.engine.put_onto_battlefield_attacking(token)
                defender = getattr(token, "combat_defender", None) or {}
                defender_picks.append((token, defender.get("id") if defender.get("kind") == "player" else None))
        if self.blocking:
            # The attacker is the creature on the other side of the block that fired this trigger (RULE 509.3d).
            related = (context.trigger_event or {}).get("related_ids") or []
            attacker = context.state.find_object(related[0]) if related else None
            for token in made:
                context.engine._put_onto_battlefield_blocking(token, attacker)
        if self.extra_counters:
            kind = str(self.extra_counters.get("kind", "+1/+1"))
            amount = payload["extra_counter_amount"]
            if amount:
                for token in made:
                    context.add_counters(token, amount, kind, source=self.source)
        intrinsic_tokens = [t for t in made if not getattr(t, "_token_definition_substituted", False)]
        if self.grant_self_anthem:
            from ..binding.core import build_effects  # function-scoped: effects↔binder cycle
            from ...parser.oracle.spec import EffectSpec

            for token in intrinsic_tokens:
                anthem = build_effects(
                    [EffectSpec("anthem", {**self.grant_self_anthem, "affects": "self"})],
                    token,
                )
                token.static_effects.extend(anthem)
        if self.token_dies_gain_life is not None:
            # STX Pest: bind the token's own "when ~ dies, you gain N
            # life." — a `dies` (subject self) → `gain_life` trigger,
            # bound onto each token exactly as a printed ability would
            # be at bind-on-load.
            from ..binding.core import bind_ability  # effects↔binder cycle
            from ...parser.oracle.spec import AbilitySpec, EffectSpec

            for token in intrinsic_tokens:
                spec = AbilitySpec(
                    "triggered",
                    [EffectSpec("gain_life", {"amount": self.token_dies_gain_life})],
                    trigger={"event": "DIES", "condition": {"subject": "self"}},
                    raw_text=f"when this creature dies, you gain {self.token_dies_gain_life} life.",
                )
                bound = bind_ability(spec, token)
                if isinstance(bound, list):
                    token.triggered_abilities.extend(bound)
                else:
                    token.triggered_abilities.append(bound)
        if self.parametric_keywords:
            # ENG-31: dock each numbered keyword onto the token itself and
            # synthesize its RULE 702-text triggered ability, the same
            # `attach_keyword` + `_keyword_triggered_abilities` pair a
            # printed keyword line goes through at bind-on-load.
            from ..binding.core import (  # effects↔binder cycle
                parametric_keyword_replacements,
                parametric_keyword_triggered_abilities,
            )

            for pk in self.parametric_keywords:
                name, n = str(pk.get("name") or ""), pk.get("n")
                if not name or n is None:
                    continue
                for token in intrinsic_tokens:
                    token.parametric_keywords[name] = {"n": int(n)}
                    token.triggered_abilities.extend(
                        parametric_keyword_triggered_abilities(token, name, int(n))
                    )
                    # RULE 702.64a: a token "with absorb N" prevents damage to itself like a printed instance.
                    token.replacement_effects.extend(parametric_keyword_replacements(token, name, int(n)))
        # The referent for a following "the tokens are …" clause.
        payload["created_sink"].extend(made)
        if self.defender_planeswalker and defender_picks:
            # Last, so the rest of the resolution parks behind the pick (RULE 608.2).
            context.engine._offer_attack_defenders(context.state.player_by_id(creator_id), defender_picks)
        if payload["remaining_creators"]:
            self._create_for_players(context, payload["remaining_creators"], payload["token_card"],
                                     payload["count"], payload["defenders"], payload["created_sink"])
        elif self.then_trigger_specs and payload["created_sink"]:
            context.enqueue_reflexive_trigger(self.then_trigger_specs, self.source, condition=self.then_trigger_condition)


class CopyPermanentEffect(GameEffect):
    """Create a token that's a copy of a target permanent (RULE 707 / 707.2)
    — or, with ``target_kind=None``, of the effect's own source, untargeted
    (Bloodforged Battle-Axe's "create a token that's a copy of this
    Equipment" — no player choice involved, mirroring `TapEffect`'s/
    `AddCountersEffect`'s same ``target_kind=None`` self-acting mode).

    Targets a permanent (a creature by default — "create a token that's a copy
    of target creature") and makes ``count`` token copies under the effect's
    controller. The copied card carries existing copy effects and their
    exceptions (RULE 707.2/707.9); ordinary temporary grants and counters
    are not copiable values."""

    #: "…create a token that's a copy of target creature. **It** gains haste." — the pronoun that follows
    #: names the copy, not the permanent that was copied, so `_apply_effects_partitioned` hands what this
    #: effect made on as the next clause's `previous_targets` instead of its own target.
    created_objects_are_referent = True

    def __init__(
        self,
        count: Any = 1,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = "creature",
        count_selector: Optional[str] = None,
        haste: bool = False,
        tapped: bool = False,
        attacking: bool = False,
        add_types: Optional[list[str]] = None,
        add_subtypes: Optional[list[str]] = None,
        not_legendary: bool = False,
        target_instance_id: Any = None,
        enter_counters: Optional[dict[str, Any]] = None,
        referent: str = "source",
        target_count: int = 1,
        target_count_selector: Optional[str] = None,
        controller_id: Optional[str] = None,
        target_count_max: Optional[int] = None,
        target_optional: bool = False,
        set_power: Optional[int] = None,
        set_toughness: Optional[int] = None,
        set_colors: Optional[list[str]] = None,
        add_colors: Optional[list[str]] = None,
        extra_temp_keywords: Optional[list[str]] = None,
        add_keywords: Optional[list[str]] = None,
        creature_filter: Optional[dict[str, Any]] = None,
        legendary: bool = False,
        max_mana_value: Any = None,
        other_opponents: bool = False,
        require_exiled_trigger_subject: bool = False,
        attack_iteration_player: bool = False,
        add_ability_lines: Optional[list[str]] = None,
        remove_keywords: Optional[list[str]] = None,
        only_types: Optional[list[str]] = None,
        set_loyalty: Optional[int] = None,
        creators: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.only_types = list(only_types or [])
        #: ``"target"``: "target opponent creates a token that's a copy of it" (Wedding Ring) -- the copy is
        #: made by (so controlled by) the opponent this effect's own RULE 115 target names, not the ability's controller.
        self.creators_target = creators == "target"
        #: ``"trigger_subject_controller"``: "that creature's controller creates a token that's a copy of that creature"
        #: (Bramble Sovereign) -- the token's creator (RULE 111.2, so its controller) is the controller of the object
        #: the firing trigger names, not the ability's controller.
        self.creators_trigger_subject = creators == "trigger_subject_controller"
        #: "…a token that's a copy of ~ that's tapped and attacking **that player or a planeswalker they
        #: control**" (Myriad, RULE 702.116a): inside a `for_each` over players, the copy attacks the iteration
        #: player, and its controller may then pick one of that player's planeswalkers instead (RULE 508.4a).
        self.attack_iteration_player = bool(attack_iteration_player)
        self.add_ability_lines = list(add_ability_lines or [])
        self.remove_keywords = list(remove_keywords or [])
        self.require_exiled_trigger_subject = bool(require_exiled_trigger_subject)
        self.count = count
        self.controller_id = controller_id
        self.other_opponents = bool(other_opponents)
        #: "…a copy of target artifact, except **it's legendary**" (Adagia) — the copy gains the Legendary
        #: supertype (RULE 205.4a); applied to the made token, so `Card.as_copy` needs no new parameter.
        self.legendary = bool(legendary)
        #: "…a copy of target **nonlegendary** creature you control" (Kiki-Jiki, PAR-142) — the same
        #: `TargetSpec.creature_filter` narrowing every other creature target carries.
        self.creature_filter = dict(creature_filter) if creature_filter else None
        #: PAR-18's own pronoun antecedent — "exile up to 1 target creature
        #: card from a graveyard. Create a token that's a copy of **that
        #: card**." (Ardyn/Anikthea-shaped): the copied object is neither a
        #: fresh RULE 115 target nor this effect's own source, but whatever
        #: an *earlier clause of the same ability* just targeted (RULE
        #: 608.2 resolution order — it has already resolved, in whatever
        #: zone it left the card in). ``target_kind=None`` keeps its
        #: existing "copy the source" default (``referent="source"``);
        #: ``referent="previous"`` is the new pronoun mode, the same
        #: `GameContext.previous_targets` `GoadEffect`/`FightEffect` already
        #: read for "goad it"/pronoun fights.
        #: ``referent="trigger_event"`` (Ashling, the Limitless, MEC-42 —
        #: "Whenever you sacrifice a nontoken Elemental, create a token
        #: that's a copy of **it**.") reads the firing event's own
        #: ``instance_id`` and resolves it via `GameState.find_object`,
        #: which searches every zone, not just the battlefield — unlike
        #: ``"previous"``'s RULE 608.2 pronoun (an earlier clause's own
        #: target), this is the trigger's *subject itself*, already gone
        #: from the battlefield by the time a SACRIFICE/DIES trigger
        #: resolves.
        #: ``referent="iteration"`` (PAR-112, Ocelot Pride — "for each token
        #: you control that entered this turn, create a token that's a copy of
        #: **it**") is the object a `for_each` loop is on right now
        #: (`GameContext.iteration_item`, RULE 101.4: one copy per pass).
        #: A departed object pinned by id (Ochre Jelly's delayed copy — the
        #: end-step trigger has no DIES event to read), and counters the copy
        #: enters with ("the token enters with half that many +1/+1 counters").
        self.target_instance_id = (
            target_instance_id if isinstance(target_instance_id, int)
            and not isinstance(target_instance_id, bool) else None
        )
        self.enter_counters = {
            str(kind): n for kind, n in (enter_counters or {}).items()
            if isinstance(n, int) and not isinstance(n, bool) and n > 0
        }
        self.referent = (
            referent
            if referent in (
                "source", "previous", "previous_each", "trigger_event", "linked_exile",
                "attachments_each", "iteration", "exiled_by_source",
            )
            else "source"
        )
        #: "…except it has haste." (Kiki-Jiki, Mirror Breaker-shaped) — a
        #: a copiable exception on the freshly-made token(s), unlike a
        #: separate "that token gains haste" instruction.
        self.haste = haste
        self.add_keywords = list(add_keywords or [])
        #: "…except it's a(n) X in addition to its other types" (the
        #: Cackling Counterpart/artifact-token-cycle "except it's an
        #: artifact…" shape) / "…except it isn't legendary." (Multiversal
        #: Recruitment-shaped) — `Card.as_copy`'s own modifiers, threaded
        #: through `RulesEngine.copy_permanent` rather than applied here, so
        #: the token's bound abilities are derived from the *modified* card
        #: from the start (`create_token` binds off whatever card it's given).
        self.add_types = add_types
        self.add_subtypes = add_subtypes
        self.not_legendary = not_legendary
        #: "…except it's a 1/1 red Balloon creature…" (The Jolly Balloon
        #: Man, MEC-40) — `Card.as_copy`'s own P/T-override params, threaded
        #: through the same way ``add_types``/``add_subtypes`` are.
        self.set_power = set_power
        self.set_toughness = set_toughness
        self.set_loyalty = set_loyalty
        #: "…except it's a 4/4 **black** zombie" (PAR-18 residue — the
        #: Anikthea/Ardyn/God-Pharaoh's Gift/Hour of Eternity reanimator-
        #: token cycle): replace the copied card's colour identity outright
        #: with these WUBRG letters (`Card.as_copy`'s ``set_colors``).
        self.set_colors = list(set_colors) if set_colors is not None else None
        #: "…in addition to its other **colors** and types" (PAR-135, Ratadrabik of Urborg): these WUBRG
        #: letters are added to the copied card's colours instead of replacing them
        #: (`Card.as_copy`'s ``add_colors``).
        self.add_colors = list(add_colors) if add_colors else None
        #: "…and it has flying and haste." (The Jolly Balloon Man, MEC-40)
        #: — ``haste`` above stays its own bool for backward compatibility
        #: (every existing caller already sets it that way); any *other*
        #: keyword granted alongside a copy goes here instead, applied the
        #: same ``temp_keywords`` way.
        self.extra_temp_keywords = list(extra_temp_keywords or [])
        #: "…create a **tapped and attacking** token that's a copy of …" /
        #: "…the token enters tapped and attacking." (RULE 508.4 — Calamity,
        #: Ghired, Stangg). ``tapped`` is applied to each made token; when
        #: ``attacking``, each is then put into combat via `RulesEngine.
        #: put_onto_battlefield_attacking`.
        self.enter_tapped = bool(tapped)
        self.enter_attacking = bool(attacking)
        #: "…create a token that's a copy of ~ **for each card you've
        #: discarded this turn**." (Living Laser) — a `continuous.count_
        #: selector` name resolved at `apply`, overriding ``count`` (like
        #: ``count_from_trigger_event``, but off live state not the event).
        self.count_selector = count_selector
        self.target = target
        #: ``target_kind="attached_permanent"`` (Mirrormind Crown-shaped
        #: "…copies of **equipped** creature") is a third self-acting mode
        #: alongside the plain-target and ``None``-copies-the-source ones:
        #: whatever this Equipment/Aura is currently attached to, re-read
        #: live at resolution, the same concept `TapEffect`'s own
        #: ``"attached_permanent"`` mode uses.
        self._attached_mode = target_kind == "attached_permanent"
        #: "Choose any number of target creatures you control. For each of
        #: them, create a token that's a copy of that creature…" (Twinflame-
        #: shaped, MEC-12) — a genuine *per-target* multi-copy, unlike
        #: ``count``'s existing "N copies of the (one) target" meaning
        #: (Rite of Replication-shaped); named distinctly so both can
        #: combine on some future card without colliding.
        self.target_count = target_count
        self.target_spec = (
            TargetSpec(
                kind=target_kind, count=target_count, count_max=target_count_max, optional=target_optional,
                count_selector=target_count_selector,
                creature_filter=self.creature_filter, max_mana_value=max_mana_value,
            )
            if target_kind is not None and not self._attached_mode else None
        )
        if self.creators_target and self.target_spec is None:
            self.target_spec = TargetSpec(kind="opponent")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.creators_target:
            chosen = [t for t in (targets or []) if t is not None and getattr(t, "instance_id", None) is None]
            if not chosen:
                return  # RULE 608.2b: the targeted opponent is gone, so nobody creates the token
            self.controller_id = chosen[0].id
            self.target = self.source  # the copy is of this permanent; the target named only its creator
            targets = None
        self._iteration_targets = targets  # the `for_each` item, kept across an `optional` pause (Myriad)
        if self.creators_trigger_subject:
            from .. import effect_conditions  # function-scoped: effects<->conditions cycle

            subject = effect_conditions.subject_of("entering", context, self.source, targets)
            self.controller_id = getattr(subject, "controller_id", None) or (context.trigger_event or {}).get("controller_id")
        if self.other_opponents:
            controller_id = _controller_of(self.source, context).id
            defending = (context.trigger_event or {}).get("defending_player_id")
            for opponent in context.state.living_players():
                if opponent.id in (controller_id, defending):
                    continue
                copies = context.copy_permanent(controller_id, self.source, not_legendary=self.not_legendary)
                for obj in copies:
                    obj.tapped = self.enter_tapped
                    if self.enter_attacking:
                        context.engine.put_onto_battlefield_attacking(obj, {"kind": "player", "id": opponent.id})
                context.created_objects.extend(copies)
            return
        if (
            self.target_spec is not None and not self._attached_mode
            and self.target_spec.effective_count != 1
        ):
            controller_id = self.controller_id or _controller_of(self.source, context).id
            # RULE 601.2c: a measured X target count is not the static
            # "any number" UI sentinel; copy every surviving announced slot.
            target_count = len(targets or []) if self.target_spec.count_selector else self.target_spec.effective_count
            # "For each of X target permanents, create X tokens that are copies of that permanent" (Doppelgang): a
            # measured ``count`` is the number of copies made of *each* target (RULE 608.2c); a plain 1 is one each.
            copies_each = max(1, int(self._measured(self.count, context, targets) or 1))
            jobs = [(one, copies_each) for one in _chosen_targets(targets, target_count)]
            self._create_copy_jobs(context, controller_id, jobs, context.created_objects)
            return
        if self.referent == "previous_each" and self.target_spec is None:
            # "For **each** creature card exiled this way, create a token
            # that's a copy of **it**." (Foggy Swamp Visions) — one copy
            # per object an earlier clause of this same resolution acted on
            # (`GameContext.previous_targets`, RULE 608.2 order), each a
            # copy of *that* object. `self.count` copies of each.
            controller_id = self.controller_id or _controller_of(self.source, context).id
            n = max(1, int(self.count) if isinstance(self.count, int) else 1)
            for one in list(context.previous_targets):
                if one is None:
                    continue
                made = context.copy_permanent(
                    controller_id, one, n,
                    add_types=self.add_types, add_subtypes=self.add_subtypes,
                    not_legendary=self.not_legendary,
                    set_power=self.set_power, set_toughness=self.set_toughness,
                    set_colors=self.set_colors, add_colors=self.add_colors,
                    add_ability_lines=self.add_ability_lines, remove_keywords=self.remove_keywords,
                    add_keywords=self.add_keywords + (["Haste"] if self.haste else []),
                )
                context.created_objects.extend(made)
                if self.haste:
                    for obj in made:
                        obj.temp_keywords.add("haste")
                for kw in self.extra_temp_keywords:
                    for obj in made:
                        obj.temp_keywords.add(kw)
                self._apply_enter_state(context, made)
            return
        if self.referent == "attachments_each" and self.target_spec is None:
            # "For each Aura and Equipment attached to ~, create a token
            # that's a copy of it…" (Stangg, Echo Warrior).  This is the
            # live attachment-list sibling of ``previous_each``: all copies
            # remain in `created_objects` for a following `attach` node.
            controller_id = self.controller_id or _controller_of(self.source, context).id
            count = self.count
            if self.count_selector:
                from .. import continuous

                count = continuous.count_selector(
                    context.state, controller_id, self.count_selector, source=self.source
                )
            for one in [
                obj for obj in context.state.permanents()
                if getattr(obj, "attached_to", None) == getattr(self.source, "instance_id", None)
                and ("aura" in str(getattr(obj.card, "type_line", "")).lower()
                     or "equipment" in str(getattr(obj.card, "type_line", "")).lower())
            ]:
                made = context.copy_permanent(
                    controller_id, one, count,
                    add_types=self.add_types, add_subtypes=self.add_subtypes,
                    not_legendary=self.not_legendary,
                    set_power=self.set_power, set_toughness=self.set_toughness,
                    set_colors=self.set_colors, add_colors=self.add_colors,
                    add_ability_lines=self.add_ability_lines, remove_keywords=self.remove_keywords,
                    add_keywords=self.add_keywords + (["Haste"] if self.haste else []),
                )
                context.created_objects.extend(made)
                if self.haste:
                    for obj in made:
                        obj.temp_keywords.add("haste")
                for kw in self.extra_temp_keywords:
                    for obj in made:
                        obj.temp_keywords.add(kw)
                self._apply_enter_state(context, made)
            return
        # A referent/self mode (``target_spec is None``) must not grab a
        # stray ``targets[0]`` left over from a *different* effect in the
        # same resolution — the same gotcha `ExileEffect`'s self mode
        # documents (Mizzix's Mastery). It bites here for a `copy_permanent`
        # inside a villainous-choice option, applied with
        # ``targets=[the facing player]`` (The Master, Gallifrey's End).
        target = (
            self.target if self.target_spec is None
            else ((targets[0] if targets else None) or self.target)
        )
        if self._attached_mode:
            attached_to = getattr(self.source, "attached_to", None)
            target = context.state.find_object(attached_to) if attached_to is not None else None
        elif target is None and self.target_instance_id is not None:
            target = context.state.find_object(self.target_instance_id)
        elif target is None and self.target_spec is None:
            if self.referent == "previous":
                prev = list(context.previous_targets)
                target = prev[0] if prev else None
                if self.require_exiled_trigger_subject and (target is None or target.zone != Zone.EXILE):
                    return
            elif self.referent == "iteration":
                target = getattr(context, "iteration_item", None)
            elif self.referent == "trigger_event":
                event = context.trigger_event
                iid = (event or {}).get("instance_id")
                target = context.state.find_object(iid) if iid is not None else None
                expected = (event or {}).get("subject_zone_incarnations", {}).get("instance_id")
                if expected is not None and (target is None or target.zone_incarnation != expected):
                    # RULE 608.2h/400.7: copy the old battlefield visit, not a returned card.
                    target = context.state.zone_visit_sources.get((iid, expected))
                if self.require_exiled_trigger_subject and not any(
                    o.instance_id == iid and o.zone == Zone.EXILE
                    for o in context.previous_targets
                ):
                    return  # "If you do": the preceding exile actually succeeded.
                copiable = (event or {}).get("copiable_card")
                if copiable is not None:
                    from ...models.game.game_object import GameObject

                    target = GameObject(copiable, owner_id=(event or {}).get("owner_id"), zone=Zone.BATTLEFIELD)
            elif self.referent == "exiled_by_source":
                # RULE 610.3: "…a copy of the exiled card" — the card this very permanent's "exile … until ~
                # leaves the battlefield" took (Phantom Steed). Read, not consumed: it attacks every turn.
                target = None
                for record in reversed(context.state.until_source_leaves_exiles):
                    if (self.source is not None and record["source_id"] == self.source.instance_id
                            and record["source_incarnation"] == self.source.zone_incarnation):
                        candidate = context.state.find_object(record["exile_id"])
                        if (candidate is not None and candidate.zone == Zone.EXILE
                                and candidate.zone_incarnation == record["exile_incarnation"]):
                            target = candidate
                            break
            elif self.referent == "linked_exile":
                from ..linked_exile import remembered_card
                target = remembered_card(context.state, self.source, context)
                if self.source is not None:
                    self.source.linked_exile_id = None
            else:
                target = self.source
        if target is not None and target is self.source and self.target_spec is None and self.referent == "source":
            visit = context.resolving_source_incarnation
            if visit is not None and target.zone_incarnation != visit:
                # RULE 608.2h: a granted self-copy trigger retains the original source visit. Only battlefield
                # departures are snapshotted; a card exiled from its graveyard as the activation cost has none,
                # and its copiable values are the card's own (RULE 707.2).
                retained = context.state.zone_visit_sources.get((target.instance_id, visit))
                resolving = context.resolving_stack_item
                paid_by_leaving = (resolving is not None and resolving.category == "activated_ability"
                                   and target.zone_incarnation == visit + 1)
                target = retained if retained is not None or not paid_by_leaving else target
        if target is None:
            return
        controller_id = self.controller_id or _controller_of(self.source, context).id
        count = self._measured(self.count, context, targets)
        if self.count_selector:
            from .. import continuous  # function-scoped: avoid an import cycle

            count = continuous.count_selector(
                context.state, controller_id, self.count_selector, source=self.source
            )
        if count > 0:
            self._create_copy_jobs(context, controller_id, [(target, count)], context.created_objects)

    def _create_copy_jobs(self, context, controller_id, jobs, sink):
        if not jobs:
            return
        copied, count = jobs[0]
        payload = {"effect": self, "created_sink": sink, "remaining": jobs[1:],
                   "controller_id": controller_id, "copied": copied,
                   "trigger_event": context.trigger_event,
                   "source_incarnation": context.resolving_source_incarnation}
        context.copy_permanent(
            controller_id, copied, count,
            add_types=self.add_types, add_subtypes=self.add_subtypes, not_legendary=self.not_legendary,
            set_power=self.set_power, set_toughness=self.set_toughness,
            set_colors=self.set_colors, add_colors=self.add_colors,
            add_ability_lines=self.add_ability_lines, remove_keywords=self.remove_keywords,
            add_keywords=self.add_keywords + (["Haste"] if self.haste else []), on_created=payload,
            only_types=self.only_types or None, set_loyalty=self.set_loyalty,
        )

    def _finish_creation(self, context, made, payload):
        # RULE 616 / 608.2: a replacement-order or entry choice finishes
        # before copy riders, subsequent copies or the delayed-removal tail.
        payload["created_sink"].extend(made)
        if self.legendary:
            for obj in made:
                obj.card.is_legendary = True
                if "Legendary" not in obj.card.type_line.partition("—")[0]:
                    obj.card.type_line = f"Legendary {obj.card.type_line}"
        for obj in made:
            obj.temp_keywords.update(self.extra_temp_keywords)
        for kind, n in self.enter_counters.items():
            for obj in made:
                obj.counters[kind] = obj.counters.get(kind, 0) + n
        self._apply_enter_state(context, made, copied=payload["copied"])
        self._create_copy_jobs(context, payload["controller_id"], payload["remaining"], payload["created_sink"])

    def _apply_enter_state(self, context: GameContext, made: list[Any], copied: Any = None) -> None:
        """RULE 508.4: a "tapped and attacking" token copy — tap it as it's
        made, then put it into the current combat. It attacks the same player/planeswalker as the creature it copies
        when that one is attacking ("…enters tapped and attacking that player", Echoing Assault), so a table with
        several opponents never leaves the defender ambiguous."""
        if self.enter_tapped:
            for obj in made:
                obj.tapped = True
        if self.enter_attacking and self.attack_iteration_player:
            # RULE 702.116a / 508.4a: attack the player this iteration is about, then offer their planeswalkers.
            iteration = getattr(self, "_iteration_targets", None) or []
            victim = next(
                (t for t in iteration if getattr(t, "instance_id", None) is None and hasattr(t, "id")),
                getattr(context, "iteration_item", None),
            )
            victim_id = getattr(victim, "id", None)
            if victim_id is None:
                return
            for obj in made:
                context.engine.put_onto_battlefield_attacking(
                    obj, defender={"kind": "player", "id": victim_id, "label": getattr(victim, "name", victim_id)},
                )
            controller = context.state.player_by_id(
                self.source.controller_id if self.source is not None else context.active_player.id
            )
            context.engine._offer_attack_defenders(controller, [(obj, victim_id) for obj in made])
            return
        if self.enter_attacking:
            defender = getattr(copied, "combat_defender", None) if getattr(copied, "attacking", False) else None
            inherited = False
            if not defender and getattr(self.source, "attacking", False):
                # "Whenever ~ attacks, create a tapped and attacking token that's a copy of <a card that is not
                # itself attacking>" (Phantom Steed, Gyrus): RULE 508.4a lets the controller pick; absent a
                # choice UI the tokens join their source's attack, and may then be moved to a planeswalker.
                defender = getattr(self.source, "combat_defender", None)
                inherited = bool(defender)
            joined = []
            for obj in made:
                if defender:
                    if context.engine.put_onto_battlefield_attacking(obj, defender=dict(defender)):
                        joined.append(obj)
                else:
                    context.engine.put_onto_battlefield_attacking(obj)
            if inherited and defender.get("kind") == "player" and joined and getattr(context, "iteration_item", None) is None:
                controller = context.state.player_by_id(self.source.controller_id)
                context.engine._offer_attack_defenders(controller, [(obj, defender["id"]) for obj in joined])


class EnterAsCopyReplacement(GameEffect):
    """"You may have this permanent enter the battlefield as a copy of
    target X" (RULE 614.1c/614.12, Clever Impersonator/Phantasmal Image/Copy
    Artifact/Vesuvan Shapeshifter-style) — a pure data holder, never applied
    imperatively (``apply`` returns ``None``, same "consulted elsewhere"
    idiom as `StaticAbility`/`ReplacementEffect`).

    `RulesEngine._offer_enter_as_copy` reads this off `GameObject.
    enter_as_copy_effects` at the one choke point where the permanent is
    about to be added to the battlefield (`resolve_top_of_stack`/
    `create_token`), *before* `add_to_battlefield`/`ENTERS_BATTLEFIELD` — so
    the object is never observably "itself" first, unlike the previous
    ENTERS_BATTLEFIELD-trigger modeling this replaces. A legal-target check
    there resolves the choice (interactively, if 2+ options) and calls
    `copy_mechanics.become_copy` before finishing battlefield entry.

    ``add_types``/``add_subtypes`` cover a card's own "except it's a(n) X in
    addition to its other types" clause (`Card.as_copy`).
    """

    def __init__(
        self,
        target_kind: str = "permanent",
        add_types: Optional[list[str]] = None,
        add_subtypes: Optional[list[str]] = None,
        optional: bool = True,
        description: str = "",
        extra_counter_if_creature: Optional[str] = None,
        extra_counter_if_planeswalker: Optional[str] = None,
        extra_counters_from_x: bool = False,
        grant_mana_option: Optional[dict[str, int]] = None,
        only_types: Optional[list[str]] = None,
        add_keywords: Optional[list[str]] = None,
        add_keywords_if_target_lacks: Optional[list[str]] = None,
        add_ability_lines: Optional[list[str]] = None,
        keep_own_abilities: bool = False,
        max_mana_value_from_mana_spent: bool = False,
        not_legendary: bool = False,
        set_name: Optional[str] = None,
        name_first_letter: Optional[str] = None,
        until_end_of_turn: bool = False,
        creature_filter: Optional[dict[str, Any]] = None,
        token_add_subtypes: Optional[list[str]] = None,
        token_set_colors: Optional[list[str]] = None,
        enter_tapped: bool = False,
        copy_counters: bool = False,
        until_turned_face_down: bool = False,
        as_turned_face_up: bool = False,
    ) -> None:
        super().__init__(None)
        self.target_kind = target_kind
        #: "...until ~ is turned face down, it becomes a copy of that creature" (Vesuvan Shapeshifter, RULE 707.9 /
        #: 708.2): the copy is a duration layer that `RulesEngine.turn_face_down` ends.
        self.until_turned_face_down = bool(until_turned_face_down)
        #: "As ~ enters or is turned face up, you may choose..." (RULE 708.8 / 614.1c): the same choice is offered
        #: again each time the permanent is turned face up (`RulesEngine.turn_face_up`).
        self.as_turned_face_up = bool(as_turned_face_up)
        #: "You may have ~ enter **tapped** as a copy of …" (Callidus Assassin) -- the permanent enters tapped only
        #: when the player takes the copy option (RULE 614.12); declining leaves it entering as itself, untapped.
        self.enter_tapped = bool(enter_tapped)
        self.copy_counters = bool(copy_counters)
        #: "…except if this creature was embalmed, the token … is white, and it's a Zombie in addition to its other
        #: types" (Vizier of Many Faces) — applied only when the entering object is a token (an Embalm token is the
        #: only way such a card becomes one; any other token copy of it gets the same, a documented simplification).
        self.token_add_subtypes = list(token_add_subtypes or [])
        self.token_set_colors = list(token_set_colors) if token_set_colors else None
        #: "…a copy of a creature you control **with power 4 or greater**" (Deceptive Frostkite) — the
        #: `TargetSpec.creature_filter` narrowing the copy's legal choices (`_offer_enter_as_copy`).
        self.creature_filter = dict(creature_filter) if creature_filter else None
        #: "…you may have it become a copy of … until end of turn" (Cursed Mirror) — the copy is made as
        #: it enters but reverted by `GameEngine._step_cleanup` (RULE 514.2) via `GameObject._copy_until_eot_base`,
        #: exactly like the activated `become_copy_until_eot`; applied in `_resume_enter_as_copy`.
        self.until_end_of_turn = bool(until_end_of_turn)
        #: "…except it isn't legendary" (Auton Soldier, PAR-142) — `Card.as_copy`'s ``not_legendary``.
        self.not_legendary = bool(not_legendary)
        #: "…except his name is ~." (Chameleon, Master of Disguise) — the copy keeps this name. Applied by
        #: `RulesEngine._resolve_enter_as_copy` *after* the copied card's abilities are bound (binding is
        #: keyed by name, so renaming first would bind this card's own entry instead of the copied one's).
        self.set_name = str(set_name) if set_name else None
        self.name_first_letter = str(name_first_letter) if name_first_letter else None
        #: "…of any creature on the battlefield with mana value less than
        #: or equal to the amount of mana spent to cast ~." (Mockingbird) —
        #: `GameObject.mana_spent_to_cast`, read live when the choice is
        #: offered (`RulesEngine._offer_enter_as_copy`).
        self.max_mana_value_from_mana_spent = max_mana_value_from_mana_spent
        self.add_types = list(add_types or [])
        self.add_subtypes = list(add_subtypes or [])
        self.optional = optional
        self.description = description
        #: "…except it loses all other card types" (Imposter Mech) — see
        #: `Card.as_copy`'s own ``only_types`` param.
        self.only_types = list(only_types) if only_types is not None else None
        #: "…except it has [keyword]" (Imposter Mech's granted Crew 3) —
        #: unconditional; see `Card.as_copy`'s ``add_keywords``.
        self.add_keywords = list(add_keywords or [])
        #: "…except it has \"<ability>\"" (Copycrook, Evil Twin; RULE 707.9a) -- ability lines added to the copy's
        #: copiable values; see `Card.granted_ability_lines`.
        self.add_ability_lines = list(add_ability_lines or [])
        #: "…except it has [keyword] if [the copied creature] doesn't have
        #: [keyword]" (Flesh Duplicate's conditional Vanishing 3) — each
        #: entry granted only when the *target*'s own printed keywords
        #: don't already include it, checked in `resolve_enter_as_copy_
        #: choice` before `become_copy` runs.
        self.add_keywords_if_target_lacks = list(add_keywords_if_target_lacks or [])
        #: "…except it has ~'s other abilities" (Sakashima of a Thousand
        #: Faces) — RULE 707.2 would otherwise erase ~'s own printed
        #: abilities entirely; see `_resume_enter_as_copy`.
        self.keep_own_abilities = keep_own_abilities
        #: "…except it's an artifact and it has '{T}: Add {U}.'" (Machine
        #: God's Effigy) — a plain ``{T}``-only mana ability granted
        #: *onto the copy itself*, since RULE 707.2's copy replaces the
        #: original card's own printed text (including its own real
        #: "{T}: Add {U}." line) with the copied creature's, so that
        #: ability has to be re-added as part of this same "except" clause
        #: rather than assumed to survive. `GameObject.granted_mana_
        #: options` is the same plain-option list a layer-6 "Elves you
        #: control have '{T}: Add {B}.'" grant already appends to.
        self.grant_mana_option = dict(grant_mana_option) if grant_mana_option else None
        #: "…except it enters with an additional +1/+1 counter on it if
        #: it's a creature[, or a loyalty counter if it's a planeswalker]."
        #: (Spark Double) — a counter *kind* name (`RulesEngine.
        #: add_counters`'s vocabulary), applied once the copy is made and
        #: only when the resulting permanent is that type — a creature
        #: copy of a planeswalker (or vice versa) never happens, but the
        #: two are independent fields since either alone is a real printed
        #: shape elsewhere.
        self.extra_counter_if_creature = extra_counter_if_creature
        self.extra_counter_if_planeswalker = extra_counter_if_planeswalker
        #: "…except it enters with **X** additional +1/+1 counters on it."
        #: (Altered Ego, PAR-60) — the count is the copy spell's own
        #: announced {X} (`GameObject.x_paid`, RULE 107.3c), resolved when
        #: the copy is made rather than a fixed 1.
        self.extra_counters_from_x = bool(extra_counters_from_x)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_as_copy, not applied


class ChooseRiotReplacement(GameEffect):
    """One independent Riot entry choice (RULE 702.136a/b)."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # offered by RulesEngine._offer_enter_choices


class ChooseTributeReplacement(GameEffect):
    """Tribute N (RULE 702.104a): "As this creature enters, an opponent of your choice may put N +1/+1 counters
    on it." Offered by `RulesEngine._offer_enter_choices` before entry, like Riot's `ChooseRiotReplacement`."""

    def __init__(self, n: int = 1) -> None:
        super().__init__(None)
        self.n = max(1, int(n))

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # offered by RulesEngine._offer_enter_choices


class ChooseCreatureTypeReplacement(GameEffect):
    """"As ~ enters, choose a creature type." (RULE 601.2b-style
    characteristic-defining choice made as part of entering — not a
    triggered ability, so it's an ``enter_replacement`` like
    `EnterAsCopyReplacement`, just without a target — a pure data holder
    (``apply`` is never called).

    `RulesEngine._offer_enter_choices` reads this off `GameObject.
    enter_choice_effects` at the same battlefield-entry choke point
    `_offer_enter_as_copy` reads `enter_as_copy_effects` from, and stamps the
    answer onto `GameObject.chosen_type` — read back by `game/continuous.py`'s
    ``subtype_from_source`` selector param (Adaptive Automaton/Arcane
    Adaptation-shaped "creatures you control of the chosen type …"/"~ is the
    chosen type in addition to its other types" lords).
    """

    def __init__(self, description: str = "") -> None:
        super().__init__(None)
        self.description = description

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_choices, not applied


class ChooseOpponentReplacement(GameEffect):
    """"As ~ enters, choose an opponent." (RULE 601.2b / PAR-45).

    A pre-entry choice holder, parallel to the colour/type choices.  The
    engine stamps the selected opponent id on ``chosen_player_id`` before
    the permanent enters, so a later ability can safely refer to it.
    """

    def __init__(self, description: str = "", include_self: bool = False) -> None:
        super().__init__(None)
        self.description = description
        self.include_self = include_self

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None


class ChooseBasicLandTypeReplacement(GameEffect):
    """"As ~ enters, choose a basic land type." (RULE 601.2b, PAR-4 —
    Realmwright/A-Thran Portal-shaped) — the basic-land-type sibling of
    `ChooseCreatureTypeReplacement`; see its docstring. Deliberately its own
    class (rather than a flag on `ChooseCreatureTypeReplacement`) so
    `RulesEngine._offer_enter_choices` can tell which fixed option list to
    offer, but it stamps the very same `GameObject.chosen_type` field —
    "the chosen type" grant clause (`continuous.py`'s ``subtype_from_source``
    selector, already shipped for the creature-type family) reads a bare
    subtype string either way and doesn't care which family produced it.
    """

    def __init__(self, description: str = "", any_land_type: bool = False) -> None:
        super().__init__(None)
        self.description = description
        #: "As ~ enters, choose a land type." (RULE 305.6, 205.3i -- Traveler's Cloak): any land type that exists, basic or
        #: not. The pick is stamped on `GameObject.chosen_land_type` (the field ``$chosen_land_type`` and the
        #: ``landwalk_granted`` reader share) instead of `chosen_type`.
        self.any_land_type = any_land_type

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_choices, not applied


class ChooseCardTypeReplacement(GameEffect):
    """"As ~ enters, choose a card type." (RULE 601.2b — Serra's Emissary) — the card-type sibling of
    `ChooseCreatureTypeReplacement`. Stamps `GameObject.chosen_type` with the *plural quality word*
    (``"artifacts"``, ``"creatures"``, …) that `combat.protections_of_text`/`_quality_matches_type` already speak, so
    ``protection_from_chosen_type`` reads it unchanged."""

    def __init__(self, description: str = "") -> None:
        super().__init__(None)
        self.description = description

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_choices, not applied


class ChooseColorReplacement(GameEffect):
    """"As ~ enters, choose a color." — the colour sibling of
    `ChooseCreatureTypeReplacement`; see its docstring. Stamps
    `GameObject.chosen_color`, read by `continuous.py`'s
    ``color_from_source`` selector param.
    """

    def __init__(self, description: str = "", count: int = 1) -> None:
        super().__init__(None)
        self.description = description
        #: "choose **two** colors" (Tablet of the Guilds): how many distinct colours are picked, one prompt each.
        self.count = max(1, int(count))

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_choices, not applied


class ChooseNamedModeReplacement(GameEffect):
    """"As this enters, choose <Label1> or <Label2>." (Struggle for Project
    Purity: "choose Brotherhood or Enclave") — a third `enter_choice_effects`
    sibling of `ChooseCreatureTypeReplacement`/`ChooseColorReplacement`,
    for a small closed set of *named* flavour modes rather than a creature
    type/colour. Each subsequent named-bullet ability ("Brotherhood — ...",
    "Enclave — ...") stays a normal, always-bound ability, just gated by
    `effect_binder._trigger_condition`'s ``"named_mode"`` predicate
    checking the answer this stamps onto `GameObject.chosen_mode` — so the
    "wrong" mode's ability simply never fires, rather than never being
    bound at all.

    ``options`` is the card's own printed label list (``["Brotherhood",
    "Enclave"]``); `RulesEngine._offer_enter_choices` offers them as a
    lowercase-slug choice and stamps the answer onto `chosen_mode`.
    """

    def __init__(self, options: Optional[list[str]] = None, description: str = "") -> None:
        super().__init__(None)
        self.options = list(options or [])
        self.description = description

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_choices, not applied


class ChooseCardNameReplacement(GameEffect):
    """"As ~ enters the battlefield, choose a card name." (MEC-12, Pithing
    Needle/Phyrexian Revoker-shaped) — a fourth `enter_choice_effects`
    sibling of `ChooseCreatureTypeReplacement`/`ChooseColorReplacement`/
    `ChooseNamedModeReplacement`, but naming any Magic card rather than
    picking from a small enumerable set: `RulesEngine._offer_enter_choices`
    offers a free-text choice (suggestions only, like `_request_name_card`'s
    own "name any card" idiom) and stamps the answer verbatim onto
    `GameObject.chosen_card_name` — read back by `continuous.
    group_selector_objects`'s ``card_name_from_source`` selector param.
    """

    def __init__(
        self, description: str = "", card_filter: Optional[dict] = None, look_at_opponent_hand: bool = False,
    ) -> None:
        super().__init__(None)
        self.description = description
        #: "As ~ enters, look at an opponent's hand, then choose any card name." (Sorcerous Spyglass, Anointed Peacekeeper):
        #: `RulesEngine._offer_enter_choices` queues a `LookAtOpponentHandReplacement` step ahead of the naming.
        self.look_at_opponent_hand = bool(look_at_opponent_hand)
        #: MEC-134: a `card_query` filter for "a nonland card name" / "a noncreature, nonland card name" / "a nonbasic
        #: land card name" (RULE 201.3) -- a name the game knows to fail it is refused, as `_resume_choose_for_source` does.
        self.card_filter = dict(card_filter) if card_filter else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_choices, not applied


class LookAtOpponentHandReplacement(GameEffect):
    """"As ~ enters, look at an opponent's hand, then choose any card name." (Sorcerous Spyglass, Anointed Peacekeeper --
    MEC-134), the looking half: a pre-entry `enter_choice_effects` step queued ahead of the `ChooseCardNameReplacement`.

    `RulesEngine._offer_enter_choices` shows the controller the hand through the one choice only its decider ever sees
    (`RulesEngine.look_at_hand`, RULE 400.2); with several opponents it first asks which one (`ChooseOpponentReplacement`)."""

    def __init__(self, description: str = "") -> None:
        super().__init__(None)
        self.description = description

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_choices, not applied


class ChooseNumberReplacement(GameEffect):
    """"As this creature enters, choose a number." (RULE 601.2b, Sanctum
    Prelate — MEC-43) — a fifth `enter_choice_effects` sibling of
    `ChooseCreatureTypeReplacement`/`ChooseColorReplacement`/
    `ChooseNamedModeReplacement`/`ChooseCardNameReplacement`, the
    free-text-numeric case: `RulesEngine._offer_enter_choices` offers a
    free-text choice (same idiom `ChooseCardNameReplacement` uses for an
    unenumerable answer space) and stamps the parsed integer onto
    `GameObject.chosen_number` — read back by `continuous.cast_prohibited`'s
    ``max_mana_value="chosen_number"`` sentinel.
    A printed ``minimum``/``maximum`` range instead supplies finite options;
    the continuation enforces those bounds, including after clone/undo.
    """

    def __init__(self, description: str = "", minimum: int = 0, maximum: Optional[int] = None) -> None:
        super().__init__(None)
        self.description = description
        self.minimum = max(0, int(minimum))
        self.maximum = max(self.minimum, int(maximum)) if maximum is not None else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_choices, not applied


class ChooseEnterCounterReplacement(GameEffect):
    """"~ enters with your choice of a flying counter or a first strike counter
    on it." (RULE 614.1 + 122.1b — Helica Glider/Boot Nipper/Wingfold Pteron-
    shaped) — a sixth `enter_choice_effects` sibling: the controller picks one
    of ``options`` (``[{"kind", "count"}, …]``) before the permanent joins the
    battlefield, and `RulesEngine._offer_enter_choices` puts the picked
    counters on it right then, so they're already there when
    ENTERS_BATTLEFIELD fires (the same moment `_apply_entry_counters` uses for
    a fixed "enters with").
    """

    def __init__(self, options: Optional[list[dict[str, Any]]] = None, description: str = "",
                 escape_only: bool = False) -> None:
        super().__init__(None)
        self.options = [
            # A zero-count option is the "no counter" answer of an optional entry counter (RULE 702.98a Unleash).
            {"kind": str(o["kind"]), "count": max(0, int(o.get("count", 1)))}
            for o in (options or [])
        ]
        self.description = description
        self.escape_only = bool(escape_only)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # consulted by RulesEngine._offer_enter_choices, not applied


class _BecomeCopyBase(GameEffect):
    """Shared shape of the two "*This* permanent becomes a copy of a target …" effects: the target, and the
    copy's own "except …" clause (PAR-142) — types/keywords added, ``not_legendary``, and
    ``keep_own_abilities`` ("…except it has this ability", Cryptoplasm/Dimir Doppelganger: RULE 707.2 would
    otherwise erase the ability that does the copying, so the object's own are re-added after the copy)."""

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "creature",
        add_types: Optional[list[str]] = None,
        add_subtypes: Optional[list[str]] = None,
        add_keywords: Optional[list[str]] = None,
        not_legendary: bool = False,
        keep_own_abilities: bool = False,
        exact_mana_value: Optional[Any] = None,
        set_name: Optional[str] = None,
        previous_subject: bool = False,
        optional: bool = False,
        retain_trigger_index: Optional[int] = None,
        add_ability_lines: Optional[list[str]] = None,
        copy_of_sacrificed: bool = False,
        copy_of_revealed: bool = False,
        set_power: Optional[int] = None,
        set_toughness: Optional[int] = None,
        creature_filter: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.target = target
        #: RULE 707.9b: "…except it's 4/4" (Hulkling, Volrath): base power/toughness the copy has instead of the copied ones.
        self.set_power = set_power
        self.set_toughness = set_toughness
        #: "…a copy of another target **nonlegendary attacking** creature" / "target **Dinosaur** you control": the
        #: same `TargetSpec.creature_filter` narrowing every other creature target carries.
        self.creature_filter = dict(creature_filter) if creature_filter else None
        #: "…becomes a copy of the sacrificed creature" (The Ever-Changing 'Dane): the copiable values the cost's sacrifice
        #: stamped on the source (`RulesEngine.note_sacrificed`, RULE 608.2h last-known information).
        self.copy_of_sacrificed = bool(copy_of_sacrificed)
        self.copy_of_revealed = bool(copy_of_revealed)
        #: RULE 707.9a: "…except it has "<ability>"" — oracle lines that become part of the copy's copiable values
        #: (`Card.as_copy`), so a later copy of this object copies them too.
        self.add_ability_lines = list(add_ability_lines or [])
        #: "…tap target creature an opponent controls. Then you may have ~ become a copy of **that creature**" (Kimahri,
        #: Valiant Guardian) — the creature an earlier clause chose (`GameContext.previous_targets`), not a target of its own.
        self.previous_subject = bool(previous_subject)
        #: "…except its name is ~" (Sarkhan, Soul Aflame) — the copy keeps this name; applied after the copied
        #: card's abilities are bound, since binding is keyed by the copied name (as `EnterAsCopyReplacement`).
        self.set_name = str(set_name) if set_name else None
        # ``exact_mana_value`` ("with mana value X", The Mycosynth Gardens): an int or the "x" sentinel.
        self.target_spec = (
            None if self.previous_subject or self.copy_of_sacrificed or self.copy_of_revealed else TargetSpec(kind=target_kind, exact_mana_value=exact_mana_value, optional=optional, creature_filter=self.creature_filter)
        )
        self.add_types = list(add_types or [])
        self.add_subtypes = list(add_subtypes or [])
        self.add_keywords = list(add_keywords or [])
        self.not_legendary = bool(not_legendary)
        self.keep_own_abilities = bool(keep_own_abilities)
        self.retain_trigger_index = retain_trigger_index

    def _subject(self, context: GameContext, targets: Optional[list[Any]]) -> Any:
        """The object copied: an earlier clause's pick / the trigger's subject (``previous_subject``) or this effect's target."""
        if self.copy_of_revealed:
            revealed = context.revealed_card
            return revealed if revealed is not None and revealed.card.is_creature else None
        if self.copy_of_sacrificed:
            card = getattr(self.source, "sacrificed_cost_copiable_card", None)
            return None if card is None else SimpleNamespace(card=card, _front_card=card)
        if self.previous_subject:
            previous = list(context.previous_targets or [])
            return previous[0] if previous else None
        return (targets[0] if targets else None) or self.target

    def _become(self, context: GameContext, do_copy: Any, target: Any) -> None:
        obj = self.source
        original_name = obj.name
        own = (
            copy_mechanics.this_ability_only(
                obj, copy_mechanics.resolving_ability(getattr(context, "resolving_stack_item", None)),
                getattr(getattr(context, "resolving_stack_item", None), "ability_key", None),
            )
            if self.keep_own_abilities else None
        )
        if self.retain_trigger_index is not None:
            key = obj.name if self.set_name in (None, "~") else self.set_name
            if key not in obj.retained_copy_triggers:
                original = list(obj.triggered_abilities)
                index = int(self.retain_trigger_index)
                obj.retained_copy_triggers[key] = original[index:index + 1]
            own = [list(obj.retained_copy_triggers[key]), [], [], []]
        added_lines = list(self.add_ability_lines)
        keep_as_line = own is not None and self.retain_trigger_index is None
        if keep_as_line:
            # RULE 707.9a: "it has this ability" is part of the copy's copiable values, not a bound object
            # carried over beside them.
            kept_lines, own = copy_mechanics.keep_as_copiable(obj, own)
            # RULE 707.9a: a line the copied object already carries as copiable (a copy of a copy of this very
            # permanent) is that same "this ability", not a second one.
            inherited = getattr(getattr(target, "card", None), "granted_ability_lines", ())
            added_lines.extend(line for line in kept_lines if line not in added_lines and line not in inherited)
        do_copy(
            obj, target, self.add_types or None, self.add_subtypes or None,
            add_keywords=self.add_keywords or None, not_legendary=self.not_legendary,
            **({"add_ability_lines": added_lines} if added_lines else {}),
            **({"set_power": self.set_power} if self.set_power is not None else {}),
            **({"set_toughness": self.set_toughness} if self.set_toughness is not None else {}),
        )
        if self.set_name:
            import copy as _copy  # function-scoped: rename a shallow copy, never the shared printed `Card`

            renamed = _copy.copy(obj.card)
            renamed.name = original_name if self.set_name == "~" else self.set_name
            obj.card = obj._front_card = renamed
        if own is not None:
            copy_mechanics.restore_own_abilities(obj, own)


class BecomeCopyUntilEndOfTurnEffect(_BecomeCopyBase):
    """*This* permanent becomes a copy of a target creature until end of
    turn (Cursed Mirror-style: "{T}: ~ becomes a copy of target creature
    until end of turn.").

    Unlike `RulesEngine.become_copy` (a permanent mutation, RULE 707.2), this
    reverts automatically at cleanup (RULE 514.2) — see `RulesEngine.
    become_copy_until_end_of_turn` and `GameEngine._step_cleanup`.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.copy_of_revealed and (self.source is None or self.source.zone != Zone.BATTLEFIELD
                or context.resolving_source_incarnation not in (None, self.source.zone_incarnation)):
            # RULE 400.7: this resolving trigger belongs to the departed visit.
            return
        target = self._subject(context, targets)
        if target is None or self.source is None or target is self.source:
            return
        self._become(context, context.become_copy_until_end_of_turn, target)


class BecomeCopyOfTargetUntilEndOfTurnEffect(GameEffect):
    """"Target `<kind>` you control becomes a copy of **another** target `<kind>` you control until end of turn,
    except it's an artifact in addition to its other types." (Saheeli, Sublime Artificer) -- the two-target sibling of
    `BecomeCopyUntilEndOfTurnEffect` (whose copier is always the source): ``targets[0]`` becomes a copy of
    ``targets[1]`` (RULE 707.2). The two requirements are announced together via ``extra_target_specs`` (RULE 115.1,
    printed order).

    PAR-297: the same two-target shape in its other printed forms. ``duration`` is ``"end_of_turn"`` (default; reverts at
    cleanup, RULE 514.2), ``"your_next_turn"`` (Shapesharer; the shared continuous-effect clock, RULE 611.2b) or ``None``
    (True Polymorph: no duration, so the copy effect lasts as long as the first target stays on the battlefield,
    RULE 707.2). ``distinct`` is "**another** target" (RULE 115.3: the same object may otherwise be chosen once for each
    instance of "target", which Shapesharer's rulings confirm). ``not_legendary`` is RULE 707.9b's "except it isn't legendary"
    (Shuri). RULE 608.2b: if either target is illegal on resolution the effect does nothing (True Polymorph's and
    Shapesharer's rulings), since the engine hands this effect only the targets still legal.

    With ``group_word``, each matching permanent the resolving controller
    controls copies the sole target instead. The group is captured at
    resolution, without targeting its members (Gwyndala, the Progeny).
    """

    DURATIONS = ("end_of_turn", "your_next_turn", None)

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        target_kind: str = "artifact_you_control",
        copy_target_kind: str = "artifact_or_creature_you_control",
        add_types: Optional[list[str]] = None,
        group_word: Optional[str] = None,
        duration: Optional[str] = "end_of_turn",
        not_legendary: bool = False,
        distinct: bool = True,
        creature_filter: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.group_word = group_word
        self.duration = duration if duration in self.DURATIONS else "end_of_turn"
        self.not_legendary = bool(not_legendary)
        self.target_spec = TargetSpec(
            kind=copy_target_kind if group_word else target_kind,
            creature_filter=None if group_word else (dict(creature_filter) if creature_filter else None),
        )
        if not group_word:
            self.extra_target_specs = (TargetSpec(kind=copy_target_kind, distinct_from_others=bool(distinct)),)
        self.add_types = list(add_types or [])

    def _become(self, context: GameContext, obj: Any, template: Any) -> None:
        """Apply one copy with this effect's duration (RULE 707.2 / 611.2)."""
        if self.duration == "end_of_turn":
            context.become_copy_until_end_of_turn(obj, template, self.add_types or None, not_legendary=self.not_legendary)
        elif self.duration is None:
            context.become_copy(obj, template, self.add_types or None, not_legendary=self.not_legendary)
        else:
            from .. import copy_mechanics, durations

            clock = durations.stamp(SimpleNamespace(), context, self.source, self.duration, None, obj)
            copy_mechanics.become_copy(
                obj, template, self.add_types or None, not_legendary=self.not_legendary, duration=self.duration,
            )
            obj._duration_copy_layers[-1].update(
                duration=clock.duration, duration_data=clock.duration_data,
                source_id=getattr(self.source, "instance_id", None), object_ids=clock.object_ids,
            )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.group_word:
            from .. import continuous
            target = targets[0] if targets else None
            controller = _controller_of(self.source, context)
            if target is None or controller is None:
                return
            # RULE 611.2c/707.2: capture the affected group now; recipients
            # are not targets and retain their own token status/attachments.
            copiers = [obj for obj in context.state.permanents_controlled_by(controller.id)
                       if continuous.matches_permanent_word(obj, self.group_word)]
            for obj in copiers:
                self._become(context, obj, target)
            return
        objs = [t for t in (targets or [])]
        if len(objs) < 2 or objs[0] is None or objs[1] is None:
            return  # a target became illegal — nothing becomes a copy of nothing (RULE 608.2b)
        if objs[0] is objs[1] and self.extra_target_specs[0].distinct_from_others:
            return
        self._become(context, objs[0], objs[1])
        context.recompute()


class BecomeCopyGroupUntilEndOfTurnEffect(GameEffect):
    """"Each other creature [you control] becomes a copy of **that creature** until end of turn[, except it isn't
    legendary]." (Augmenter Pugilist, Loki, Nanogene Conversion, Naga Fleshcrafter) -- the creature an EARLIER clause chose
    (`GameContext.previous_targets`, RULE 608.2c) is copied by every other creature in scope (RULE 707.2; the copiable values
    are read as the effect begins to apply). The group is captured when this instruction resolves, so a creature that
    enters later is unaffected (RULE 611.2c); recipients are not targets and keep their own token status, counters and
    attachments (RULE 707.2). ``scope`` is ``"you"`` (the resolving controller's creatures) or ``"all"``; the copied creature
    itself is never in the group. The until-end-of-turn copy layer ends at cleanup (RULE 514.2), like every sibling.
    """

    SCOPES = ("you", "all")

    def __init__(self, source: Optional["GameObject"] = None, scope: str = "you", not_legendary: bool = False) -> None:
        super().__init__(source)
        self.scope = scope if scope in self.SCOPES else "you"
        self.not_legendary = bool(not_legendary)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...models.game.game_object import Zone

        copied = next((t for t in (getattr(context, "previous_targets", None) or []) if t is not None), None)
        controller = _controller_of(self.source, context)
        if copied is None or controller is None or getattr(copied, "zone", None) != Zone.BATTLEFIELD:
            return  # nothing to copy: the chosen creature is gone (RULE 608.2b)
        context.recompute()  # RULE 613: an earlier clause (a counter, a type change) may have changed what is a creature
        group = [
            obj for obj in list(context.state.battlefield)
            if obj is not copied and obj.is_creature
            and (self.scope == "all" or obj.controller_id == controller.id)
        ]
        for obj in group:
            context.become_copy_until_end_of_turn(obj, copied, not_legendary=self.not_legendary)


class BecomeCopyPermanentEffect(_BecomeCopyBase):
    """*This* permanent permanently becomes a copy of a target creature
    (RULE 707.2 — Shameless Charlatan's "{2}{U}: ~ becomes a copy of
    another target creature."). Unlike `BecomeCopyUntilEndOfTurnEffect`
    this does *not* revert at cleanup — `RulesEngine.become_copy`."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = self._subject(context, targets)
        if target is None or self.source is None or target is self.source:
            return
        self._become(context, context.become_copy, target)


class SetCopyTargetEffect(GameEffect):
    """Choose/change the target a layer-1 conditional-copy static ability
    copies (Vesuvan Shapeshifter's "you may have it be a copy of another
    target creature") — sets `GameObject.copy_target_id`, which
    `continuous.recompute`'s layer-1 pass (`_apply_copy_layer`) reads fresh
    every pass. A simplified stand-in for RULE 707.9's "special action"
    timing (the same simplification tier `EnterAsCopyReplacement` uses
    elsewhere) — modeled as a costless activated ability instead.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "creature",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None or self.source is None or target is self.source:
            return
        context.set_copy_target(self.source, target)



register(globals())
