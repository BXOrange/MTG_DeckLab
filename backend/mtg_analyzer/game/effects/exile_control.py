"""Exile, control-changing, and related battlefield-to-zone effects."""
from __future__ import annotations

from ..control import gain_control
from ..continuations import choice

from .core import GameEffect
from ._runtime import install, register

install(globals())

class ExileEffect(GameEffect):
    """Exile a target permanent (RULE 406 / 701.5a) — or, with ``count`` >
    1, every one of a fixed/"up to N" set of chosen targets (RULE 115.1a
    generalized to N>=2 — "exile up to two target creatures you control") —
    or, with ``selector`` set, a mass "exile all X" board wipe (RULE
    601.2c, untargeted — Farewell-shaped), the same shape
    `DestroyEffect.selector` uses.

    ``target_kind=None`` (unlike the default ``"permanent"``) is the *self*
    form — "Exile ~."/"Exile this spell/card." (Teferi's Protection/
    Mnemonic Betrayal-shaped trailing self-exile) — no RULE 115 target at
    all, mirroring `TapEffect`/`RegenerateEffect`'s own self mode.

    ``remember=True`` additionally stamps the exiled target's own
    ``instance_id`` onto this ability's own source (`GameObject.
    linked_exile_id`) — the O-Ring-shaped "when this leaves the
    battlefield, return the exiled card" half (`ReturnLinkedExileEffect`)
    reads it back later, arbitrarily many turns on. Only meaningful with a
    single (``count=1``) real target — a mass/selector exile has nothing
    single to remember.

    ``track_exiled_with=True`` (MEC-21, Agatha's Soul Cauldron) is the
    generalized, *accumulating* sibling of ``remember`` — "exile target
    card. [...] exiled **with** ~" (~185 cached cards print this shape,
    per this ticket's sizing) — appending the exiled target's
    ``instance_id`` onto `GameObject.exiled_with_ids` instead of
    overwriting `linked_exile_id`'s single slot, so a repeatable ability
    (Agatha's Soul Cauldron's own "{T}: Exile target card from a
    graveyard.") builds up a real list across many activations rather than
    only ever remembering its last one. The two flags are independent and
    may combine on a future card; this one is also meaningful with
    ``count > 1`` (unlike ``remember``), appending every target chosen.

    ``distinct_controllers`` (Protector of the Wastes-shaped "up to two
    target artifacts and/or enchantments controlled by **different
    players**") is `targeting.TargetSpec.distinct_controllers` — see its
    docstring; only meaningful with ``count >= 2``.

    ``target_kind="trigger_subject"`` (MEC-38, Necropotence's "whenever
    you discard a card, exile **that card** from your graveyard") is a
    fourth, non-RULE-115 mode alongside the target/self/selector shapes
    above — the acted-on object isn't chosen at all, it's whichever card
    the firing event itself names, read live off `GameContext.
    trigger_event` (``trigger_event_key``, ``"instance_id"`` by default)
    the same way `TapEffect`'s own ``target_kind="trigger_subject"``
    already does. By the time this fires the named card is already
    sitting in the graveyard (`RulesEngine.discard`/`discard_specific`
    move it there before firing), so this is a real zone change, not a
    no-op.
    """

    # RULE 608.2c: even a skipped conditional instruction produces an empty batch.
    resets_exile_pool = True

    def __init__(
        self,
        target: Any = None,
        copy_for_other_players: bool = False,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = "permanent",
        optional: bool = False,
        count: int = 1,
        count_max: Optional[int] = None,
        same_graveyard: bool = False,
        selector: Optional[str] = None,
        filter: Optional[dict[str, Any]] = None,
        remember: bool = False,
        until_source_leaves: bool = False,
        until_opponent_monarch: bool = False,
        creature_filter: Optional[dict[str, Any]] = None,
        distinct_controllers: bool = False,
        track_exiled_with: bool = False,
        max_mana_value: Optional[int] = None,
        min_mana_value: Optional[int] = None,
        exact_mana_value: Optional[Any] = None,
        grant_owner_play_permission: bool = False,
        owner_play_permission_tax: Optional[int] = None,
        owner_play_permission_tax_all: bool = False,
        previous_zone: str = "battlefield",
        owner_play_permission_cost: Optional[str] = None,
        trigger_event_key: Optional[str] = None,
        grant_free_cast_window: bool = False,
        spell_or_permanent: bool = False,
        spell_filter: Optional[dict[str, Any]] = None,
        colors: Optional[list[str]] = None,
        bend_kind: Optional[str] = None,
        count_selector: Optional[str] = None,
        unless_flag: Optional[str] = None,
        kind_if_flag: Optional[dict[str, str]] = None,
        group: Optional[dict[str, Any]] = None,
        group_player: Optional[str] = None,
        exile_counters: Optional[dict[str, int]] = None,
        then_trigger: Optional[list[dict[str, Any]]] = None,
        then_trigger_condition: Optional[dict[str, Any]] = None,
        then_trigger_exiled_power: bool = False,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.copy_for_other_players = copy_for_other_players
        #: "…exile up to one target Assassin creature card from your graveyard **with a memory counter on it**"
        #: (Altaïr Ibn-La'Ahad, RULE 122.1): the card enters exile carrying these counters.
        self.exile_counters = {
            str(kind): n for kind, n in (exile_counters or {}).items()
            if isinstance(n, int) and not isinstance(n, bool) and n > 0
        }
        self._captured_target_incarnation = None
        self._captured_target_zone = None
        #: PAR-128: "exile all artifacts and enchantments your opponents control" — a structured
        #: battlefield selector (`_group_objects`), the mass sibling `DestroyEffect.group` has.
        self.group = dict(group) if isinstance(group, dict) and group.get("zone", "battlefield") == "battlefield" else None
        self.group_player = group_player if group_player in GROUP_SCOPE_PLAYERS else None
        #: "Exile **X** target creatures you control" (Waterbender's
        #: Restoration) — a `TargetSpec.count_selector` (``"source_x_paid"``,
        #: resolved at announce time off `GameObject.x_paid`), not the plain
        #: ``count``, so `has_legal_targets`/`all_requirements_satisfiable`
        #: see a real int rather than the ``"x"`` sentinel.
        self._count_selector = count_selector
        #: RULE 701.65 (Airbend) / 701.6x: when set (always ``"airbend"``,
        #: from `handlers._airbend`/`_airbend_trigger_subject`), fire
        #: `EventType.BENT` after the exile so Avatar Aang's "whenever you …
        #: airbend" trigger sees it. `RulesEngine.record_bend` owns the
        #: event + `GameState.bends_this_turn` stamp; fired once per
        #: resolution that exiled at least one object, not once per object.
        self.bend_kind = bend_kind
        self.then_trigger_specs = list(then_trigger or [])
        self.then_trigger_condition = then_trigger_condition
        self.then_trigger_exiled_power = then_trigger_exiled_power
        #: "exile target `<c1>` or `<c2>` permanent" (Celestial Purge) —
        #: `TargetSpec.colors`' OR narrowing, offer-time (`_color_ok`).
        self.colors = tuple(colors) if colors else None
        self.selector = selector if isinstance(selector, str) and selector in _MASS_RELATIVE_SELECTORS else None
        self.filter = filter
        self.until_source_leaves = bool(until_source_leaves)
        self.remember = remember and not self.until_source_leaves
        self.track_exiled_with = track_exiled_with
        #: "…until an opponent becomes the monarch" (Palace Jailer): the exiled card is stamped with the exiler.
        self.until_opponent_monarch = bool(until_opponent_monarch)
        #: "airbend up to one other target creature **or spell**" (Aang,
        #: Swift Savior — RULE 701.65 applied to a spell). A chosen target
        #: that is currently a spell on the stack is exiled *off the stack*
        #: (RULE 400.1, `RulesEngine.move_spell_off_stack`) so it never
        #: resolves, rather than through `context.exile` (a battlefield
        #: move); the exiled card keeps its `instance_id`/`owner_id`, so the
        #: `_post_exile` recast-permission riders apply unchanged. Mirrors
        #: `ReturnToHandEffect`'s own `spell_or_permanent` (Unsubstantiate).
        self.spell_or_permanent = spell_or_permanent
        #: "…copy it, and you may cast the copy without paying its mana
        #: cost." (MEC-43 round 4C, Mizzix's Mastery) — `grant_owner_play_
        #: permission`'s free-cast sibling: once the target is exiled,
        #: opens `RulesEngine.grant_free_cast_window_from_exile` on it
        #: directly (the same primitive `ExileTopFromEachPlayerCastFree
        #: Effect`/`ReboundFreeCastWindowEffect` already use), rather than
        #: literally instantiating a second "copy" object — nothing this
        #: engine tracks distinguishes an uncast copy from the real exiled
        #: card, and RULE 707.10a means an uncast copy simply ceases to
        #: exist either way, so the two are behaviourally identical.
        self.grant_free_cast_window = grant_free_cast_window
        self._trigger_subject_mode = target_kind == "trigger_subject"
        #: "Exile enchanted creature." (Spiral into Solitude) — an Aura's
        #: own one-shot effect acting on its host, no RULE 115 target of its
        #: own (`GameObject.attached_to`), the same "attached_permanent"
        #: self-acting mode `TapEffect`/`PumpEffect`/
        #: `ShuffleSelfIntoLibraryEffect` already have.
        self._attached_mode = target_kind == "attached_permanent"
        #: "Tap target creature. Metalcraft — If you control three or more artifacts, exile **that creature**."
        #: (Dispatch) — the pronoun names whatever the previous clause targeted (`GameContext.previous_targets`),
        #: so this clause announces no target of its own (the `FightEffect` "previous_target" idiom).
        self._previous_mode = target_kind == "previous_target"
        self.trigger_event_key = trigger_event_key
        #: "For as long as that card remains exiled, its owner may play
        #: it." (MEC-12, Soul Partition/Praetor's Grasp-shaped) — the
        #: standing, unconditional sibling of Lukka's own board-gated
        #: `GameState.exile_cast_condition` grant (an empty condition dict
        #: always holds, per `static_conditions.condition_holds`'s own "no
        #: condition = always true"), keyed to the exiled card's *owner*
        #: rather than this effect's controller.
        self.grant_owner_play_permission = grant_owner_play_permission
        #: "A spell cast by an opponent this way costs {2} more to cast."
        #: (Soul Partition) — stamped directly onto the exiled card's own
        #: ``affects="self"`` static at the moment it's exiled
        #: (`except_same_controller_as` = the exiler's own id), read back
        #: by `continuous.self_cost_reduction_for`'s new ``caster_id``
        #: param whenever/if it's ever actually cast.
        self.owner_play_permission_tax = owner_play_permission_tax
        # Elite Spellbinder/Zero tax any spell cast this way; Soul Partition
        # exempts its own controller. Keep that recipient distinction explicit.
        self.owner_play_permission_tax_all = bool(owner_play_permission_tax_all)
        self.previous_zone = previous_zone
        #: RULE 701.65 (Airbend, PAR-29): "…its owner may cast it for {2}
        #: rather than its mana cost." — a *fixed* alternative cast cost
        #: (a mana string) while exiled, stamped into `GameState.exile_
        #: cast_cost_override` alongside the `grant_owner_play_permission`
        #: grant. Distinct from `owner_play_permission_tax` (which *adds*
        #: to the printed cost); mutually exclusive with it in practice.
        self.owner_play_permission_cost = owner_play_permission_cost
        self.target_spec: Optional[TargetSpec] = None
        if self.group is not None:
            if self.group_player in ("player", "opponent"):
                self.target_spec = TargetSpec(kind=self.group_player)
        elif (
            self.selector is None and target_kind is not None
            and not self._trigger_subject_mode and not self._attached_mode and not self._previous_mode
        ):
            self.target_spec = TargetSpec(
                kind=target_kind, optional=optional, count=count, count_max=count_max, creature_filter=creature_filter,
                spell_filter=spell_filter,
                same_graveyard=same_graveyard,
                distinct_controllers=distinct_controllers, colors=self.colors,
                count_selector=count_selector,
                # "…permanent … with mana value N or less." (MEC-12, Skyclave
                # Apparition) — the same target-offer-time cap `DestroyEffect`
                # already threads (`targeting.TargetSpec.max_mana_value`).
                max_mana_value=max_mana_value,
                # "exile target permanent with mana value 4 or greater" (Despark) — the floor sibling.
                min_mana_value=min_mana_value,
                # "exile target creature card with mana value X from a graveyard" (Sequence Engine): an int or "x".
                exact_mana_value=exact_mana_value,
                # "…with mana value 3 or less. If this spell was cast using
                # teamwork, instead exile target creature[.]" (MEC-85, Cruel
                # Alliance) — see `targeting.TargetSpec.unless_flag`.
                unless_flag=unless_flag,
                # "…If this spell was kicked, exile target nonland permanent instead." (Tear Asunder)
                kind_if_flag=dict(kind_if_flag) if kind_if_flag else None,
            )

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def _remember_mass_exile(self, exiled: list[Any]) -> None:
        """"Exile all … until ~ leaves the battlefield." (Aligned Hedron Network, Temporary Lockdown): link every card
        the mass exile took to the source, for the companion leaves-the-battlefield `ReturnLinkedExileEffect`."""
        if self.remember and self.source is not None:
            self.source.linked_exile_ids = [o.instance_id for o in exiled]
            self.source.linked_exile_id = None

    def _exile_object(self, context: GameContext, obj: Any) -> None:
        source_visit = None
        if (self.track_exiled_with or self.remember) and self.source is not None:
            incarnation = context.resolving_source_incarnation
            source_visit = (self.source.instance_id, self.source.zone_incarnation
                            if incarnation is None else incarnation)
            context.state.linked_exile_visits.setdefault(source_visit, [])
        expected = obj.zone_incarnation + 1
        context.exile(obj)
        if (source_visit is not None and obj.zone == Zone.EXILE
                and obj.zone_incarnation == expected):
            context.state.track_exiled_with(self.source, obj, source_visit[1])
        if obj.zone == Zone.EXILE:
            for kind, n in self.exile_counters.items():
                obj.add_counters(kind, n)
        if self.until_source_leaves and obj.zone == Zone.EXILE:
            context.state.until_source_leaves_exiles.append({
                "source_id": self.source.instance_id,
                "source_incarnation": self.source.zone_incarnation,
                "exile_id": obj.instance_id,
                "exile_incarnation": obj.zone_incarnation,
            })

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        # RULE 603.12: the payoff exists only if this instruction actually
        # exiled its object. Earlier exiles in the resolution do not count.
        before = len(context.exiled_objects)
        copies = []
        if self.copy_for_other_players:
            from .counters_tokens import CopyPermanentEffect
            from ...models.game.game_object import GameObject

            obj = (targets or [self.target])[0]
            if obj is not None:
                # RULE 608.2h: use the departing permanent's copiable face
                # and controller, including a token or another copy effect.
                proxy = GameObject(getattr(obj, "_front_card", obj.card).as_copy(), obj.owner_id, Zone.BATTLEFIELD)
                copies = [CopyPermanentEffect(target=proxy, target_kind=None, source=self.source, controller_id=p.id)
                          for p in context.state.living_players_apnap() if p.id != obj.controller_id]
        # RULE 603.2c: one exile instruction is one "cards are put into exile" event.
        with context.state.simultaneous():
            self._apply_exile(context, targets)
        context.latest_exiled_visits = [(obj, obj.zone_incarnation) for obj in context.exiled_objects[before:]]
        if copies:
            _apply_effects_partitioned(copies, context, None, None, source=self.source)
        if self.then_trigger_specs and len(context.exiled_objects) > before:
            event = None
            if self.then_trigger_exiled_power:
                # RULE 608.2h / 603.12: the reflexive trigger's announced
                # pool reads the exiled creature's last battlefield power.
                obj, exile_visit = context.latest_exiled_visits[0]
                snapshot = context.state.zone_visit_characteristics.get((obj.instance_id, exile_visit - 1), {})
                parent = context.trigger_event or GameEvent(EventType.SPELL_RESOLVED)
                event = parent.copy_with(exiled_power=max(0, snapshot.get("power", 0)))
            context.enqueue_reflexive_trigger(self.then_trigger_specs, self.source, event=event,
                                              condition=self.then_trigger_condition)

    def _apply_exile(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.until_source_leaves:
            incarnation = getattr(context, "resolving_source_incarnation", None)
            if (self.source is None or self.source not in context.state.battlefield
                    or (incarnation is not None and self.source.zone_incarnation != incarnation)):
                return  # RULE 610.3a/b: departure already happened, including a blink.
        if self._captured_target_incarnation is not None:
            if (self.target is None or self.target.zone != self._captured_target_zone
                    or self.target.hideaway_incarnation != self._captured_target_incarnation):
                return  # RULE 603.7c: only the original object in its expected zone.
        if self.group is not None:
            chosen = (targets or [self.target])[0] if (targets or self.target is not None) else None
            exiled_now = []
            for obj in _mass_group_objects(context, self.group, self.group_player, self.source, chosen, self.filter) or []:
                self._exile_object(context, obj)
                exiled_now.append(obj)
            # RULE 608.2: "those cards"/"the exiled cards" in a following clause (a delayed return,
            # PAR-136 — Ghostway, Sudden Disappearance) name exactly what this one exiled.
            context.previous_targets = exiled_now
            self._remember_mass_exile(exiled_now)
            return
        if self.selector is not None:
            exiled_now = []
            for obj in _mass_selector_objects(context, self.selector, self.filter, source=self.source):
                exiled_now.append(obj)
                self._exile_object(context, obj)
            context.previous_targets = exiled_now  # as in the group branch above
            self._remember_mass_exile(exiled_now)
            return
        if self._previous_mode:
            for obj in list(context.previous_targets):
                if (getattr(obj, "instance_id", None) is not None
                        and (obj in context.state.permanents() if self.previous_zone == "battlefield"
                             else obj.zone.value == self.previous_zone)):
                    self._exile_object(context, obj)
                    self._post_exile(context, obj)
            return
        if self._attached_mode:
            # "Exile enchanted creature." — this Aura/Equipment's host.
            visit = context.resolving_source_incarnation
            if (self.source.zone == Zone.BATTLEFIELD
                    and visit in (None, self.source.zone_incarnation)):
                host = context.state.find_object(getattr(self.source, 'attached_to', None))
            else:
                # RULE 608.2h/400.7: a departed Aura's last host is an exact visit.
                relationship = getattr(context.resolving_stack_item, 'source_attachment_lki', None)
                host = context.state.find_object(relationship[0]) if relationship is not None else None
                if host is not None and host.zone_incarnation != relationship[1]:
                    host = None
                if relationship is None:
                    # PAR-323 / RULE 603.10a: a "dies" trigger is queued after the leave event stamped the stack, so
                    # its own item carries no relationship; the departed visit's snapshot kept the host it had.
                    visit_snapshot = context.state.zone_visit_sources.get(
                        (self.source.instance_id, visit if visit is not None else self.source.zone_incarnation - 1))
                    host = context.state.find_object(getattr(visit_snapshot, 'attached_to', None))
            if host is not None and host.zone == Zone.BATTLEFIELD:
                self._exile_object(context, host)
                self._post_exile(context, host)
            return
        if self._trigger_subject_mode:
            event = context.trigger_event
            # A DAMAGE event records the dealt-to object as ``target_id``;
            # ordinary object-subject events use ``instance_id``.  The
            # parser's "exile that creature" referent is valid for both
            # forms, so an omitted explicit key chooses the former only
            # where it exists and otherwise keeps the long-standing latter.
            key = self.trigger_event_key or (
                "target_id" if (event or {}).get("target_id") is not None else "instance_id"
            )
            obj_id = (event or {}).get(key)
            target = context.state.find_object(obj_id) if obj_id is not None else None
            # RULE 400.7: a trigger's creature referent is the captured visit,
            # including the damage source Hixus exiles, not a blinked return.
            incarnation_key = {
                "instance_id": "instance_zone_incarnation",
                "source_id": "source_zone_incarnation",
                "target_id": "target_zone_incarnation",
            }.get(key)
            visits = (event or {}).get("subject_zone_incarnations") or {}
            incarnation = visits.get(key)
            if incarnation is None and incarnation_key and key != "source_id":
                incarnation = (event or {}).get(incarnation_key)
            if (target is not None and incarnation is not None and target.zone_incarnation != incarnation
                    and (event or {}).get("graveyard_incarnation") is None):
                context.previous_targets = []
                return
            if (event or {}).get("graveyard_incarnation") is not None:
                if (target is None or target.zone != Zone.GRAVEYARD
                        or target.zone_incarnation != event.get("graveyard_incarnation")):
                    context.previous_targets = []
                    return  # RULE 400.7: "it" is only the captured graveyard incarnation.
            if target is not None:
                self._exile_object(context, target)
                # RULE 608.2's "it"/"that card" referent — a following clause
                # ("If you do, … create a token that's a copy of **that
                # card**." — The Master, Gallifrey's End) names what this
                # clause just exiled, the same way the RULE 115 targeted
                # branch below leaves its picks in `previous_targets` via
                # `_apply_effects_partitioned`.
                context.previous_targets = [target]
                # "…you may **airbend that creature**." (Monk Gyatso, PAR-30)
                # — the trigger-subject sibling still needs the airbend
                # exile-cast permission / remember / free-cast-window riders,
                # exactly as the RULE 115 targeted branch below applies them.
                self._post_exile(context, target)
                self._record_bend_if_set(context)
            return
        if self.target_spec is None:
            # Self mode ("Exile ~."/"Exile this spell/card.") — like
            # `DrawCardEffect`'s own documented gotcha, this must *not*
            # fall back to a stray `targets[0]` left over from a different
            # targeting effect earlier in the same resolution: Mizzix's
            # Mastery's "Exile target card... . [...] Exile Mizzix's
            # Mastery." (MEC-43 round 4C) is exactly that shape — the
            # first clause's own real RULE 115 target must not get handed
            # to this second, untargeted self-exile as if it were one.
            target = self.target or self.source
            if target is not None:
                self._exile_object(context, target)
                # PAR-74: "exile ~. If you do, return it to the battlefield
                # …" (Hikari, Twilight Guardian) needs `remember`'s
                # `linked_exile_id` stamp same as the RULE 115 targeted
                # branch below — this self mode silently skipped it before
                # (no real card combined ``target_kind=None`` with
                # ``remember`` until now).
                if self.remember and self.source is not None:
                    self.source.linked_exile_id = target.instance_id
            return
        # A `count_selector`-sized spec ("exile X target …" — Waterbender's
        # Restoration / Foggy Swamp Visions) took its real count at announce
        # time; `effective_count` is a static field with no live board
        # access, so trust `targets` as already sized (the `AddCountersEffect`
        # `count_selector` guard). Otherwise slice to this effect's own count
        # off the possibly-shared list.
        chosen = (
            list(targets or [])
            if self.target_spec.count_selector
            else _chosen_targets(targets, self.target_spec.effective_count, self.target)
        )
        if self.remember and self.source is not None:
            self.source.linked_exile_ids = [t.instance_id for t in chosen] if len(chosen) > 1 else []
        for target in chosen:
            if self.remember and self.source is not None:
                self.source.linked_exile_id = target.instance_id
            item = (
                context.engine._stack_item_for(target)
                if self.spell_or_permanent else None
            )
            if item is not None and item.obj is not None:
                context.engine.move_spell_off_stack(item, "exile")
                if (self.track_exiled_with or self.remember) and self.source is not None:
                    context.state.track_exiled_with(self.source, item.obj, context.resolving_source_incarnation)
            else:
                self._exile_object(context, target)
            self._post_exile(context, target)
        if chosen:
            self._record_bend_if_set(context)

    def _record_bend_if_set(self, context: GameContext) -> None:
        """Fire `EventType.BENT` for an airbend (RULE 701.65) — a no-op
        unless `bend_kind` was set (`handlers._airbend`). Called once per
        resolution that exiled at least one object; `RulesEngine.record_bend`
        is idempotent within a turn (`GameState.bends_this_turn` is a set)."""
        if not self.bend_kind:
            return
        player = _controller_of(self.source, context)
        if player is not None:
            context.engine.record_bend(player, self.bend_kind, source=self.source)

    def _post_exile(self, context: GameContext, target: "GameObject") -> None:
        """The free-cast-window / owner-play-permission / import-tax riders a
        just-exiled object may carry — shared by the RULE 115 targeted branch
        and the ``trigger_subject`` one (Monk Gyatso's "airbend that
        creature")."""
        if self.until_opponent_monarch:
            target.exiled_until_opponent_monarch_of = getattr(self.source, "controller_id", None)
        if self.grant_free_cast_window:
            context.engine.grant_free_cast_window_from_exile(target)
        if self.grant_owner_play_permission and target.zone == Zone.EXILE:
            # RULE 400.7: this grant ends when this exact exile visit ends.
            context.state.exile_cast_condition[target.instance_id] = (target.owner_id, {
                "kind": "zone_visit", "zone": Zone.EXILE.value, "incarnation": target.zone_incarnation,
            })
            if self.owner_play_permission_cost:
                context.state.exile_cast_cost_override[target.instance_id] = (
                    self.owner_play_permission_cost
                )
            if self.owner_play_permission_tax:
                from ..binding.core import build_effects  # function-scoped: effects↔binder cycle
                from ...parser.oracle.spec import EffectSpec

                exiler_id = getattr(self.source, "controller_id", None)
                tax = build_effects(
                    [EffectSpec("cost_reduction", {
                        "affects": "self",
                        "generic": self.owner_play_permission_tax,
                        "increase": True,
                        "except_same_controller_as": None if self.owner_play_permission_tax_all else exiler_id,
                    })],
                    target,
                )
                target.static_effects.extend(tax)


class ExileTopOfLibraryEffect(GameEffect):
    """"Exile the top card of your library[, face down]." (MEC-38,
    Necropotence-shaped) — deterministic, no chooser at all, unlike
    `SearchLibraryEffect` (which offers the *whole* zone as a real RULE
    115.1a-ish pick even with ``count=1``): always the literal top card.
    ``face_down=True`` stamps `GameObject.face_down_in_exile`, the same
    flag `RulesEngine._put_searched_card`'s own ``"exile_face_down"``
    destination uses. Appends the exiled card to `GameContext.
    created_objects` so a following clause ("Put that card into your
    hand at the beginning of your next end step.") can reach it — see
    `CreateDelayedTriggerEffect`'s ``capture="created_objects"``.

    ``player_selector="active_player"`` (MEC-33, Omen Machine — "at the
    beginning of **each player's** draw step, **that player** exiles…")
    reads `GameState.active_player` live at resolution instead of this
    effect's own source's controller — a `STEP_BEGIN` trigger with no
    ``phase_relation`` fires once per turn regardless of whose turn it is
    (RULE 500.1: a draw step only ever belongs to the turn's own active
    player, so "each player's draw step" and "the active player's draw
    step, every turn" are the same set of firings), the same "no subject
    of its own, read live off `GameState.active_player`" idiom
    `DealDamageEffect`'s own ``"active_player"`` selector already
    established (Roiling Vortex-shaped). ``player_selector="each_player"``
    (MEC-43 round 4C, Doomsday Excruciator — "**each player** exiles all
    but the bottom six cards of their library…"; also RULE 601.2c mass
    form, Knowledge Pool's own imprint ETB — "**each player** exiles the
    top three cards of their library") is the mass sibling of both: every
    living player does this to their own library, independently, in APNAP
    order (`GameState.living_players()`), the same ``each_player``
    selector `SacrificeEffect`/`LoseLifeEffect` already use.

    ``keep_bottom`` (Doomsday Excruciator's own "all **but the bottom
    six**") makes ``count`` dynamic instead of fixed — the player's own
    current library size minus this many, clamped at 0 — so a library that
    already has ``keep_bottom`` cards or fewer exiles nothing. Overrides
    ``count`` when set. Deterministic either way (no chooser): the bottom
    of the library is whatever `Player.library`'s own front already is,
    library order never having been a real chosen thing this engine
    exposes a distinction for.

    ``count`` (Demonic Bargain: 13, Knowledge Pool: 3) exiles that many
    cards per player instead of just the top one — stopping early if a
    library runs out mid-way, same as every other "exile/mill N cards"
    effect in this file. ``track_exiled_with=True`` (MEC-21) is
    `ExileEffect`'s own accumulating "exiled with ~" tracker, threaded
    here so Knowledge Pool's imprint pool (`GameObject.exiled_with_ids`)
    starts seeded with every card this ETB exiles, not just ones a later
    targeted exile adds.
    """

    # RULE 608.2c: even a skipped conditional instruction produces an empty batch.
    resets_exile_pool = True

    def __init__(
        self, face_down: bool = False, player_selector: str = "controller",
        count: int = 1, keep_bottom: Optional[int] = None,
        track_exiled_with: bool = False,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        position: str = "top",
        player: Optional[dict] = None,
    ) -> None:
        super().__init__(source)
        self.face_down = face_down
        self.player = player
        self.player_selector = player_selector
        #: "Exile the **bottom** card of each opponent's library face down." (Arvinox, the Mind Flail) — which end of
        #: the library the cards come from (`Player.library`: index 0 is the bottom, ``[-1]`` the top).
        self.position = "bottom" if position == "bottom" else "top"
        #: "Exile the top X cards of **target opponent's** library." (Gix, Yawgmoth Praetor) — a real RULE 115
        #: player target of this effect's own, read back by ``player_selector="target"``.
        if target_kind is not None:
            self.target_spec = TargetSpec(kind=target_kind)
        #: "Exile the top **thirteen** cards of your library, …" (MEC-43
        #: round 4C, Demonic Bargain) — the flat-count sibling of the
        #: original top-**one**-card-only shape; each exiled card is still
        #: appended to `GameContext.created_objects` in library order, so a
        #: following clause reading the whole batch (not just the last one)
        #: remains possible for a future card.
        #: "…exile a number of cards from the top of your library equal to the number of differently named
        #: tokens you control" (Neriv, Crackling Vanguard) — an `effect_amounts` operand measured at resolution.
        #: (a ``"$n"`` sentinel survives only on the unbound copy `target_specs` builds to enumerate targets).
        self.count = count if isinstance(count, (dict, str)) and not str(count).isdigit() else int(count)
        self.keep_bottom = keep_bottom
        self.track_exiled_with = track_exiled_with

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        before = len(context.exiled_objects)
        if self.player is not None:
            from ..effect_operands import player_for
            players = [player_for(self.player, context, self.source, targets)]
        elif self.player_selector == "target":
            players = [targets[0]] if targets and hasattr(targets[0], "library") else []
        elif self.player_selector == "active_player":
            players = [context.state.active_player]
        elif self.player_selector == "each_player":
            players = list(context.state.living_players())
        elif self.player_selector == "each_opponent":
            controller_id = getattr(self.source, "controller_id", None)
            players = [p for p in context.state.living_players() if p.id != controller_id]
        else:
            controller = _controller_of(self.source, context)
            players = [controller] if controller is not None else []
        for player in players:
            if player is None:
                continue
            count = int(self._measured(self.count, context, targets))
            if self.keep_bottom is not None:
                count = max(0, len(player.library) - self.keep_bottom)
            for _ in range(count):
                if not player.library:
                    break
                top = player.library[0] if self.position == "bottom" else player.library[-1]
                context.exile(top)
                context.moved_objects.append(top)
                if self.face_down:
                    # Set *after* the move: `RulesEngine._remove_from_
                    # current_zone` (which `exile()` calls to pull the card
                    # out of its old zone) unconditionally clears this flag
                    # as its own RULE 400.7 "a card leaving exile turns
                    # face up" behavior — harmless for that case, but it
                    # would silently undo this card *entering* exile face
                    # down if set beforehand.
                    top.face_down_in_exile = True
                    exiler = _controller_of(self.source, context)
                    if exiler is not None and exiler.id != player.id:
                        # RULE 406.3 / 701.20: another player's card exiled face down is known to the player who looked
                        # at and exiled it (Rev, Extract Power), not to its owner or anyone else.
                        top.face_down_exile_viewers = {exiler.id}
                        top.face_down_exile_viewers_explicit = True
                if self.track_exiled_with and self.source is not None:
                    context.state.track_exiled_with(self.source, top, context.resolving_source_incarnation)
                context.created_objects.append(top)

        context.latest_exiled_visits = [(obj, obj.zone_incarnation) for obj in context.exiled_objects[before:]]


class ExileRandomGraveyardCardEffect(GameEffect):
    """"Exile [a card of type | N cards] at random from your graveyard." (RULE 706 / 701.5a, PAR-325: Tersa
    Lightshatter, Radiant Scrollwielder, Storm of Memories, Capricious Hellraiser) -- uniformly random eligible card(s) of the controller's graveyard,
    chosen through the engine's seeded RNG (`random_choice`, never Python's global ``random``), so a replay or a
    test reproduces the same pick. ``card_filter`` is the `combat.matches_object_filter` fragment narrowing the
    eligible pool (the card is only chosen at random *among those that fit*, RULE 608.2d); an empty pool exiles
    nothing and leaves no referent, so a following "you may play that card" grants nothing. The exiled card (with
    its exact zone visit, RULE 400.7) becomes `GameContext.latest_exiled_visits`, the referent "that card" /
    "it" reads (`GrantPlayWindowToPreviousExiledEffect`, `CastWindowFromExiledPoolEffect`)."""

    def __init__(self, card_filter: Optional[dict] = None, count: int = 1, track_exiled_with: bool = False,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.card_filter = dict(card_filter or {})
        self.count = max(1, int(count))
        #: RULE 607.2a "cards exiled with ~" (Arcane Bombardment): link each exiled visit to this ability's source.
        self.track_exiled_with = bool(track_exiled_with)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import combat  # function-scoped: combat imports the effects package

        context.latest_exiled_visits = []
        player = _controller_of(self.source, context)
        if player is None:
            return
        pool = [obj for obj in player.graveyard
                if combat.matches_object_filter(obj, self.card_filter, state=context.state)]
        # "Exile three cards at random": each pick is uniform among those still left (RULE 706); fewer cards than the
        # count exile them all. One exile instruction is one simultaneous event (RULE 603.2c).
        picked = []
        for _ in range(self.count):
            card = context.engine.random_choice(pool)
            if card is None:
                break
            pool.remove(card)
            picked.append(card)
        if not picked:
            return
        before = len(context.exiled_objects)
        with context.state.simultaneous():
            for card in picked:
                context.exile(card)
                if self.track_exiled_with and self.source is not None:
                    context.state.track_exiled_with(self.source, card, context.resolving_source_incarnation)
        context.latest_exiled_visits = [(obj, obj.zone_incarnation) for obj in context.exiled_objects[before:]]


class ExileTopThenDamageByMvEffect(GameEffect):
    """MEC-52 (Ensnared by the Mara, villainous option B): "that player
    exiles the top four cards of their library and ~ deals damage equal to
    the **total mana value of those exiled cards** to that player."

    Applied inside a villainous choice with ``targets=[the facing player]``
    (`RulesEngine._request_villainous_choice` hands each option its facing
    player as the target). Exiles up to ``count`` cards off the top of that
    player's library and deals damage equal to their summed mana value back
    to them, from this effect's source — the summed-MV amount source the
    RULE 701 keyword trail's damage clauses had no primitive for.
    """

    def __init__(self, count: int = 4, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.count = int(count)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        victim = targets[0] if targets else None
        if victim is None or not hasattr(victim, "library"):
            return
        total = 0
        for _ in range(self.count):
            if not victim.library:
                break
            top = victim.library[-1]
            context.exile(top)
            total += int(getattr(top, "mana_value", 0) or 0)
        if total > 0:
            context.engine.deal_damage(victim, total, source=self.source)


class LandOrFreeCastEffect(GameEffect):
    """"If it's a land card, the player puts it onto the battlefield.
    Otherwise, the player casts it without paying its mana cost if able."
    (MEC-33 — Omen Machine's own tail; the same tail also prints on Wild
    Evocation off a different source card, "reveals a card at random from
    their hand" instead of an exiled top card, confirming this is a real
    shared template worth its own primitive rather than a one-off).

    Acts on whatever card an earlier effect in the same resolution just
    made available — `GameContext.created_objects[-1]`, the same "read
    what a previous clause created" idiom `AttachEffect(target_kind=
    "created")`/`ReturnFromGraveyardEffect(target_kind=
    "self_enchant_target")` already use, rather than a RULE 115 target of
    its own (nothing here is chosen — it's whichever card the source
    effect surfaced). ``player_selector`` matches `ExileTopOfLibraryEffect`'s
    own param exactly (``"controller"`` default, ``"active_player"`` for
    Omen Machine's "each player's draw step, that player…" scoping).

    A land goes straight to the battlefield (RULE 305.1 — no stack, no
    legality check beyond existing). Anything else is cast via
    `RulesEngine.cast_without_paying` (RULE 118.9/601.3b) — but only when
    "able": a spell requiring a target it has none of simply can't be cast,
    the same RULE 601.2c gate `GameEngine.has_legal_targets` checks before
    ever offering a real cast action, replicated here directly off
    `targeting.py` since an effect has no `GameEngine` to call through
    (`GameContext.engine` is the `RulesEngine`). "If able" names no other
    fallback in either printed card, so an uncastable nonland card is left
    exactly where the source effect left it (in exile, or wherever) —
    neither card's text says to do anything else with it.

    A nonland card opens the ordinary per-card free-cast window instead of
    being cast during this resolution. Its controller consciously decides
    whether to cast and supplies all targets through the standard cast flow.
    """

    def __init__(self, player_selector: str = "controller", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.player_selector = player_selector

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        obj = context.created_objects[-1] if context.created_objects else None
        if obj is None:
            return
        if self.player_selector == "active_player":
            player = context.state.active_player
        else:
            player = _controller_of(self.source, context)
        if player is None:
            return
        if obj.card.is_land:
            from_zone = obj.zone.value
            obj.summoning_sick = True
            context.engine._remove_from_current_zone(player, obj)
            context.state.add_to_battlefield(obj)
            context.state.fire_event(
                GameEvent(
                    EventType.ENTERS_BATTLEFIELD,
                    from_zone=from_zone,
                    controller_id=player.id,
                    object=obj.name,
                    instance_id=obj.instance_id,
                    object_types=sorted(obj.type_words),
                )
            )
            return
        context.engine.grant_free_cast_window_from_exile(obj, caster=player)


class ExileAnyNumberYouControlEffect(GameEffect):
    """Abdel Adrian: select other nonland permanents, exile under RULE 610.3,
    then create a Soldier for each actual pick. The chooser retains the count
    independently of cards subsequently leaving exile.
    """

    def __init__(self, other_only: bool = True, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.other_only = other_only

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        incarnation = getattr(context, "resolving_source_incarnation", None)
        if (source is None or source not in context.state.battlefield
                or (incarnation is not None and source.zone_incarnation != incarnation)):
            return
        player = _controller_of(source, context)
        if player is None:
            return
        candidates = [
            obj for obj in context.state.battlefield
            if not obj.is_land and obj.controller_id == player.id
            and (not self.other_only or obj is not source)
        ]
        context.engine._request_choose_objects(
            player, candidates, "exile_until_source_leaves", count=len(candidates), optional=True,
            prompt=f"{source.name}: Permanente exilieren?",
            source=source, then_that_many={"effects": [{"type": "create_token", "params": {
                "count": "x", "power": 1, "toughness": 1, "colors": ["W"], "subtypes": ["Soldier"],
            }}]},
        )


class ImprintEffect(GameEffect):
    """"Imprint — When ~ enters, you may exile a `<filter>` card from your
    hand." (MEC-17, Chrome Mox-shaped) — a resolve-time *choice* among the
    controller's own hand, not a RULE 115 target (the printed line carries
    no "target" word at all, matching every other "exile a card from your
    hand" cost/effect in this codebase).

    Reuses `RulesEngine._request_choose_objects`'s general "choose N of
    these objects" chooser (``action="exile"``) rather than a bespoke
    pending_choice — the same primitive Gemstone Caverns' own "exile a
    card from your hand" pregame tail already rides — with its new
    ``remember=True`` stamping the exiled card's own `instance_id` onto
    this permanent (`GameObject.linked_exile_id`, the same field
    `ExileEffect(remember=True)` uses for the unrelated O-Ring return-
    when-leaves shape) so a later mana ability/static can read back
    *which* card got imprinted — see `ManaAbility.color_selector`'s
    ``"imprinted_card_colors"`` kind (`game/mana_abilities.py`).

    ``exclude_card_types`` is Chrome Mox's own "nonartifact, nonland"
    filter — a list of `Card.is_<word>` flag names to exclude, checked
    against each hand card's printed characteristics. ``include_card_type``
    is the opposite-direction sibling (Isochron Scepter's "an **instant**
    card" — only that single type is eligible, rather than every type but
    a few); ``max_mana_value`` is Isochron's own "with mana value 2 or
    less" cap. Both default to unset (every card type, no cap), matching
    every existing caller.
    """

    def __init__(
        self,
        optional: bool = True,
        exclude_card_types: Optional[list[str]] = None,
        include_card_type: Optional[str] = None,
        max_mana_value: Optional[int] = None,
        source: Optional["GameObject"] = None,
        pool: str = "hand",
    ) -> None:
        super().__init__(source)
        #: ``"graveyards"`` — "exile a creature card from **a graveyard**" (Dermotaxi): the candidates are matching cards in
        #: every player's graveyard rather than the controller's hand.
        self.pool = pool if pool in ("hand", "graveyards") else "hand"
        self.optional = optional
        self.exclude_card_types = [str(t).lower() for t in (exclude_card_types or [])]
        self.include_card_type = str(include_card_type).lower() if include_card_type else None
        self.max_mana_value = max_mana_value

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None:
            return
        player = _controller_of(source, context)
        if player is None:
            return
        pool = (
            [obj for owner in context.state.players for obj in owner.graveyard] if self.pool == "graveyards" else player.hand
        )
        candidates = [
            obj for obj in pool
            if not any(getattr(obj.card, f"is_{t}", False) for t in self.exclude_card_types)
            and (self.include_card_type is None or getattr(obj.card, f"is_{self.include_card_type}", False))
            and (self.max_mana_value is None or obj.mana_value <= self.max_mana_value)
        ]
        context.engine._request_choose_objects(
            player, candidates, "exile", count=1, optional=self.optional,
            prompt=(f"{source.name}: Karte aus einem Friedhof exilieren" if self.pool == "graveyards"
                    else f"{source.name}: Karte aus der Hand exilieren?"),
            source=source, remember=True,
        )


class CopyImprintedCardEffect(GameEffect):
    """"{cost}: You may copy the exiled card. If you do, you may cast the
    copy without paying its mana cost." (RULE 707.10/601 — Isochron
    Scepter's repeatable payoff for `ImprintEffect`'s exiled card,
    `GameObject.linked_exile_id`).

    The *original* imprinted card never itself gets cast — it stays exiled
    for the rest of the game — so, unlike `CopySpellEffect`/`copy_ability`
    (which put a copy directly onto the stack, keyed off a `StackItem`
    that's already there), this has to manufacture a fresh copy from
    scratch. It builds one as a token placed straight into the
    controller's own exile (`RulesEngine.create_token(..., zone=Zone.
    EXILE)` — the same "never really entered the battlefield" idiom RULE
    723.3c's `make_prepared` already uses for a Class's prepared copy),
    then opens `RulesEngine.grant_free_cast_window_from_exile` on it so it
    reaches the ordinary `legal_actions` cast option with full targeting —
    the same MEC-20/Beseech the Mirror idiom, rather than a bespoke
    mid-resolution cast that would skip target selection. Repeatable every
    activation, since the source stays exiled and gets copied fresh each
    time; a copy nobody casts is swept by `_remove_stranded_tokens`'s own
    ``free_cast_instance_ids`` exemption once its window closes at cleanup.

    **Documented simplification**: "you may copy" is read as unconditional
    (no real benefit to declining once {2}, {T} is already paid) — the
    same accepted "may" convention Runic Armasaur/Selvala's own docstrings
    establish; the genuine decision is whether to *cast* the resulting
    copy, which stays real (an offered, not forced, action).
    """

    def __init__(self, from_previous=False, cast_cost=None, from_self=False, source=None, free=True,
                 optional_cast=False, from_latest_exiled=False, card_filter=None, from_linked_exile=False,
                 any_number=False):
        super().__init__(source)
        #: PAR-325 (Arcane Bombardment): "copy each card exiled with ~" -- every card linked to the source (RULE 607.2a),
        #: and "cast any number of the copies" (``any_number``).
        self.from_linked_exile = bool(from_linked_exile)
        self.any_number = bool(any_number)
        #: PAR-325 ("exile three cards at random ... choose a noncreature, nonland card from among them and copy it"):
        #: the card(s) copied are this resolution's latest exile (`GameContext.latest_exiled_visits`) rather than a
        #: targeted card, narrowed by ``card_filter``; the player takes one of the offered copies.
        self.from_latest_exiled = bool(from_latest_exiled)
        self.card_filter = dict(card_filter or {})
        #: ``from_previous`` only: "you may cast the copy" at its normal cost (Nashi, Jacob Frye) when ``False``;
        #: "…without paying its mana cost" (Psionic Ritual, Shiko) by default.
        self.free = bool(free)
        self.from_previous = from_previous
        self.from_self = from_self
        self.cast_cost = cast_cost
        self.optional_cast = bool(optional_cast)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None:
            return
        if self.from_self:
            # RULE 707.12: copy the card, not its layer-4 creature animation.
            # No free-cast instruction here: normal mana costs still apply.
            player = _controller_of(source, context)
            if player is None:
                return
            from ...models.game.game_object import GameObject
            from ..binding.core import bind_from_catalogue

            copy_obj = GameObject(source.card.as_copy(), owner_id=player.id, zone=Zone.EXILE)
            copy_obj.is_copy = True
            bind_from_catalogue(copy_obj)
            player.add_to_zone(copy_obj, Zone.EXILE)
            context.engine._request_resolution_play(player, [copy_obj], free=False, only_spells=True,
                                                    mandatory=not self.optional_cast)
            return
        if self.from_latest_exiled or self.from_linked_exile:
            from ...models.game.game_object import GameObject
            from ..binding.core import bind_from_catalogue
            from .. import combat  # function-scoped: combat imports the effects package

            player = _controller_of(source, context)
            if player is None:
                return
            if self.from_linked_exile:
                from ..linked_exile import linked_cards
                visited = [(obj, obj.zone_incarnation)
                           for obj in linked_cards(context.state, source, context.resolving_source_incarnation)]
            else:
                visited = context.latest_exiled_visits
            pool = [obj for obj, visit in visited
                    if obj is not None and obj.zone == Zone.EXILE and obj.zone_incarnation == visit
                    and not obj.face_down_in_exile
                    and combat.matches_object_filter(obj, self.card_filter, state=context.state)]
            copies = []
            for obj in pool:
                # RULE 707.12: a copy of the card, cast as a spell; RULE 707.10a an uncast copy ceases to exist
                # (the stranded-copy SBA reaps it once this resolution's offer closes).
                copy_obj = GameObject(obj.card.as_copy(), owner_id=player.id, zone=Zone.EXILE)
                copy_obj.is_copy = True
                bind_from_catalogue(copy_obj)
                player.add_to_zone(copy_obj, Zone.EXILE)
                copies.append(copy_obj)
            if copies:
                context.engine._request_resolution_play(
                    player, copies, free=self.free, only_spells=True, repeat=self.any_number)
            return
        if self.from_previous:
            exiled = next((obj for obj in context.previous_targets if obj is not None and obj.zone == Zone.EXILE), None)
            player = _controller_of(source, context)
            if exiled is None or player is None:
                return
            from ...models.game.game_object import GameObject
            from ..binding.core import bind_from_catalogue

            copy_obj = GameObject(exiled.card.as_copy(), owner_id=player.id, zone=Zone.EXILE)
            copy_obj.is_copy = True
            bind_from_catalogue(copy_obj)
            player.add_to_zone(copy_obj, Zone.EXILE)
            if self.cast_cost:
                context.state.exile_cast_cost_override[copy_obj.instance_id] = self.cast_cost
            context.engine._request_resolution_play(
                player, [copy_obj], free=self.free and not bool(self.cast_cost), only_spells=True,
            )
            return
        from ..linked_exile import remembered_card
        exiled = remembered_card(context.state, source, context)
        if exiled is None or exiled.zone != Zone.EXILE:
            return
        controller_id = getattr(source, "controller_id", None)
        if controller_id is None:
            return
        copiable = getattr(exiled, "_front_card", exiled.card).as_copy()
        tokens = context.engine.create_token(controller_id, copiable, zone=Zone.EXILE)
        if not tokens:
            return
        copy_obj = tokens[0]
        copy_obj.is_copy = True
        context.engine.grant_free_cast_window_from_exile(copy_obj)


class ChoosePermanentEffect(GameEffect):
    """"As this creature enters, you may choose a nonland permanent."
    (MEC-26, Scheming Fence) — a resolve-time choice stamped onto this
    permanent's own `GameObject.chosen_permanent_id`, the object-choice
    sibling of `ImprintEffect` just above (same `_request_choose_objects`
    reuse, a different action — ``"choose_permanent"`` stamps a pointer
    rather than exiling).

    Unlike `ChooseObjectsEffect`'s candidates (always ``permanents_
    controlled_by(player.id)``), "a nonland permanent" is deliberately
    unscoped by controller — Scheming Fence borrows an *opponent's*
    abilities just as readily as its controller's own, so candidates are
    every nonland permanent on the whole battlefield. Choosing this
    permanent itself is a legal (if pointless) pick; `continuous.
    _apply_borrowed_activated_abilities`'s own donor-is-grantee guard makes
    it a no-op rather than something that needs excluding here.
    """

    def __init__(self, optional: bool = True, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.optional = optional

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None:
            return
        player = _controller_of(source, context)
        if player is None:
            return
        candidates = [obj for obj in context.state.permanents() if not obj.is_land]
        context.engine._request_choose_objects(
            player, candidates, "choose_permanent", count=1, optional=self.optional,
            prompt=f"{source.name}: nichtländliches Bleibendes wählen?",
            source=source,
        )


class BounceOwnLandFromTriggerEffect(GameEffect):
    """"Whenever a player casts a spell, that player returns a land they
    control to its owner's hand." (Mana Breach, MEC-43) — "that player" is
    the firing `SPELL_CAST` event's own caster (``player_id``), not this
    ability's controller (the trigger's own subject condition is a bare
    "group", matching *any* player's cast — RULE 603.1). Not a RULE 115
    target (the printed line has no "target" word — it's the caster's own
    choice among their own lands, the same non-targeted shape `ReturnToHand
    Effect`'s ``"land_you_control"`` kind is for a fixed controller), so
    this reuses `RulesEngine._request_choose_objects`'s general chooser
    (``action="return_to_hand"``) with the *triggering* player passed in
    directly instead of this effect's own controller.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        player_id = event.get("player_id")
        if player_id is None:
            return
        try:
            player = context.state.player_by_id(player_id)
        except (KeyError, ValueError):
            return
        candidates = [o for o in context.state.permanents_controlled_by(player.id) if o.is_land]
        if not candidates:
            return
        context.engine._request_choose_objects(
            player, candidates, "return_to_hand", count=1, optional=False,
            prompt="Land auf die Hand zurückgeben?",
        )


class FreeCastFromHandEffect(GameEffect):
    """"You may cast a spell with mana value N or less from your hand
    without paying its mana cost." (RULE 601.2f-adjacent — MEC-20, the
    "Expertise" cycle: Kari Zev's/Sram's/Yahenni's/Baral's/Rishkar's
    Expertise, Electrodominance, Epistolary Librarian.

    A resolve-time *choice* among the controller's own hand (RULE 601.3b
    analogue), not a target — none of the printed lines carry "target".
    Opens `RulesEngine._request_choose_objects`'s general chooser with a new
    ``"grant_free_cast"`` action that only *arms* the chosen card's
    `GameState.free_cast_instance_ids` entry rather than casting it
    immediately (unlike the existing ``"cast_free"`` action's
    `RulesEngine.cast_without_paying`, which puts a chosen card straight on
    the stack with no further interaction) — a hand card is already a
    legal cast zone (`can_cast`'s ``in_castable_zone``), so arming the flag
    is enough; the caster then casts it (or doesn't) through the ordinary
    `legal_actions` cast option, getting its full targeting/modal choices
    exactly like `RulesEngine.grant_free_cast_window_from_exile`'s own
    "goes through the ordinary action loop" shape for an *exiled* card.

    ``criteria={"max_mana_value": ...}`` mirrors `SearchLibraryEffect`'s own
    key so the ``"x"`` sentinel `RulesEngine._substitute_x` already walks
    (``filter``/``criteria`` dicts) resolves Electrodominance's own "mana
    value X or less" for free, no separate wiring needed. ``max_mana_value_
    selector`` (Epistolary Librarian's "where X is the number of attacking
    creatures" — a *triggered* ability, never itself cast for an {X} of its
    own) is the `continuous.count_selector` sibling for a cap read off the
    board instead.
    """

    def __init__(
        self,
        criteria: Optional[dict[str, Any]] = None,
        max_mana_value_selector: Optional[str] = None,
        noncreature_only: bool = False,
        source: Optional["GameObject"] = None,
        mana_value_from_trigger: bool = False,
        permanent_only: bool = False,
        else_effects: Optional[list[dict[str, Any]]] = None,
        shares_type_with_trigger: bool = False,
        strictly_less_than_trigger: bool = False,
        arm_all: bool = False,
        during_resolution: bool = False,
        instant_sorcery_only: bool = False,
        zones: Optional[list[str]] = None,
        legendary_only: bool = False,
        max_mana_value_amount: Optional[dict[str, Any]] = None,
        exact_mana_value: bool = False,
        card_criteria: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        #: PAR-167: the mana-value cap as an `effect_amounts` operand measured at resolution ("…with mana value less
        #: than or equal to that damage", "…equal to the number of charge counters on ~", "…where X is twice the
        #: number of legendary Wizards you control"); ``exact_mana_value`` makes "equal to" exact rather than a cap.
        self.max_mana_value_amount = dict(max_mana_value_amount) if max_mana_value_amount else None
        self.exact_mana_value = bool(exact_mana_value)
        #: A `card_query` filter on the offered cards ("a sorcery spell", "a red instant or sorcery card").
        self.card_criteria = dict(card_criteria or {})
        self.zones = list(zones or ['hand'])
        self.legendary_only = bool(legendary_only)
        #: "…cast **an instant or sorcery spell** …" (Arcane Endeavor) — only instant and sorcery cards are offered.
        self.instant_sorcery_only = bool(instant_sorcery_only)
        #: "You may cast **any number of** spells from your hand without paying their mana costs." (Aetherflux
        #: Conduit) — every eligible hand card is armed in `GameState.free_cast_instance_ids` at once (RULE 118.9),
        #: and the caster then casts as many as they like through the ordinary cast action. **Simplification:** the
        #: window lasts the rest of the turn (the armed ids are dropped at cleanup), not only during resolution.
        self.arm_all = bool(arm_all)
        self.during_resolution = during_resolution
        self.criteria = dict(criteria or {})
        #: "…a spell **with lesser mana value that shares a card type with it**…" (Baral and Kari Zev) —
        #: "it" is the spell whose cast fired this ability: the offered card must share one of its card
        #: types (`continuous.card_types_of`) and, with ``strictly_less_than_trigger``, have a strictly
        #: lower mana value (the cap from ``mana_value_from_trigger`` is otherwise inclusive, Kellan).
        self.shares_type_with_trigger = bool(shares_type_with_trigger)
        self.strictly_less_than_trigger = bool(strictly_less_than_trigger)
        #: "…a permanent spell with mana value **equal to or less than that spell's**…" (Kellan, the Kid) — the cap
        #: is the mana value of the spell whose cast triggered this ability (`trigger_event["mana_value"]`).
        self.mana_value_from_trigger = bool(mana_value_from_trigger)
        #: "…cast a **permanent** spell…" — no instants or sorceries (lands are never cast anyway).
        self.permanent_only = bool(permanent_only)
        #: "If you don't, …" — run when nothing was cast for free (declined, or nothing was eligible).
        self.else_effects = list(else_effects or [])
        self.max_mana_value_selector = max_mana_value_selector
        #: ENG-33 (Great Intelligence's Plan) / ENG-32 (Waterbend "cast a
        #: noncreature spell without paying") — an *uncapped* free cast: no
        #: ``max_mana_value``/selector at all, so every nonland hand card is
        #: offered. ``noncreature_only`` further narrows it.
        self.noncreature_only = bool(noncreature_only)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None:
            return
        player = _controller_of(source, context)
        if player is None:
            return
        from .. import continuous  # function-scoped: avoid the continuous<->effects import cycle
        from ...models.cards import card_query

        max_mv: Any = None
        if self.max_mana_value_selector:
            max_mv = continuous.count_selector(
                context.state, player.id, self.max_mana_value_selector, source=source
            )
        elif self.mana_value_from_trigger:
            raw = (getattr(context, "trigger_event", None) or {}).get("mana_value")
            max_mv = int(raw) if isinstance(raw, int) and not isinstance(raw, bool) else None
        elif self.max_mana_value_amount is not None:
            max_mv = self._measured(self.max_mana_value_amount, context, targets)
        elif self.criteria.get("max_mana_value") is not None:
            max_mv = self.criteria.get("max_mana_value")
        # A cap was *asked for* (selector / literal) but didn't resolve to an
        # int → an unresolved "x" sentinel; nothing legal to offer. An
        # uncapped effect (neither given) skips the check entirely.
        capped = (
            self.max_mana_value_selector is not None or self.mana_value_from_trigger
            or self.max_mana_value_amount is not None or self.criteria.get("max_mana_value") is not None
        )
        if capped and not isinstance(max_mv, int):
            return
        if self.strictly_less_than_trigger and isinstance(max_mv, int):
            max_mv -= 1
        shared_types: Optional[set[str]] = None
        if self.shares_type_with_trigger:
            event_types = (getattr(context, "trigger_event", None) or {}).get("object_types") or []
            shared_types = {str(t).lower() for t in event_types}
        pool = [obj for zone in self.zones for obj in getattr(player, zone, [])]
        candidates = [
            obj for obj in pool
            if (obj.zone != Zone.EXILE or obj.owner_id == player.id)
            and (not self.legendary_only or 'legendary' in (obj.card.type_line or '').lower())
            if not obj.card.is_land
            and (not self.noncreature_only or not obj.is_creature
                 or (self.during_resolution and obj.card.layout in {'modal_dfc', 'adventure', 'split'}))
            and (not self.permanent_only or not (obj.card.is_instant or obj.card.is_sorcery))
            and (not self.instant_sorcery_only or (obj.card.is_instant or obj.card.is_sorcery))
            and (not isinstance(max_mv, int) or (obj.mana_value or 0) <= max_mv)
            and (not (self.exact_mana_value and isinstance(max_mv, int)) or (obj.mana_value or 0) == max_mv)
            and (not self.card_criteria or card_query.matches(obj.card, self.card_criteria))
            and (shared_types is None or bool(continuous.card_types_of(obj) & shared_types))
        ]
        if self.during_resolution:
            context.engine._request_resolution_play(
                player, candidates, zone=self.zones, repeat=self.arm_all, only_spells=True,
                max_mana_value=max_mv + 1 if isinstance(max_mv, int) else None,
                noncreature_only=self.noncreature_only,
            )
            return
        if self.arm_all:
            context.state.free_cast_instance_ids.update(o.instance_id for o in candidates)
            return
        context.engine._request_choose_objects(
            player, candidates, "grant_free_cast", count=1, optional=True,
            prompt=f"{source.name}: Karte kostenlos zaubern?",
            source=source,
            else_specs=self.else_effects or None,
        )


class ExileBottomGraveyardCardEffect(GameEffect):
    """"Exile the bottom card of target player's graveyard." (Phyrexian Furnace) — the target is a *player*
    (RULE 115.1); the card is the oldest in that graveyard (``graveyard[0]``, the end of the list is the top).
    Nothing happens if the graveyard is empty."""

    def __init__(self, source: Optional["GameObject"] = None, target_kind: str = "player") -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = targets[0] if targets else None
        player = target if hasattr(target, "graveyard") else (
            context.state.player_by_id(target.get("player_id")) if isinstance(target, dict) else None
        )
        if player is not None and player.graveyard:
            context.exile(player.graveyard[0])


class ExileAllGraveyardsEffect(GameEffect):
    """"Exile all graveyards." (RULE 406 mass exile, Farewell-shaped) —
    every card in every player's graveyard, untargeted.

    ``colors`` (MEC-43 round 2, Sanctifier en-Vec — "exile all cards that
    are **black or red** from all graveyards") narrows this to a colour
    subset, OR semantics (matching "black or red", not "black and red");
    reads `GameObject.colors` the same way every other colour filter in
    this file does.
    """

    def __init__(
        self, source: Optional["GameObject"] = None, colors: Optional[list[str]] = None,
        opponents_only: bool = False, card_type: Optional[str] = None, controller_only: bool = False,
        track_exiled_with: bool = False,
    ) -> None:
        super().__init__(source)
        #: RULE 607.2a: cards exiled by this effect are "exiled with" its source (Yggdrasil's entry trigger).
        self.track_exiled_with = bool(track_exiled_with)
        #: "Exile all creature cards from **your** graveyard." (Zombie Mob) — only the controller's graveyard.
        self.controller_only = bool(controller_only)
        #: "Exile all **creature cards** from all graveyards." (Honor the Fallen) — a `Card.is_<type>` flag name.
        self.card_type = card_type
        self.colors = {str(c).upper() for c in colors} if colors else None
        #: "Exile each **opponent's** graveyard." (Soul-Guide Lantern) — the controller's own graveyard stays.
        self.opponents_only = bool(opponents_only)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller_id = getattr(self.source, "controller_id", None)
        for player in context.players:
            if self.opponents_only and player.id == controller_id:
                continue
            if self.controller_only and player.id != controller_id:
                continue
            for obj in list(player.graveyard):
                if self.colors and not ((obj.colors or set()) & self.colors):
                    continue
                if self.card_type and not getattr(obj.card, f"is_{self.card_type}", False):
                    continue
                context.exile(obj)
                if self.track_exiled_with and self.source is not None:
                    # `track_exiled_with` itself skips an object a replacement sent somewhere other than exile.
                    context.state.track_exiled_with(self.source, obj, context.resolving_source_incarnation)


class ExileGraveyardCardCounterIfPermanentEffect(GameEffect):
    """"{W}: Exile target card from a graveyard. If it was a permanent
    card, put a +1/+1 counter on this permanent." (Lion Sash) — a single
    atomic effect since the counter is conditional on *what* was exiled,
    not a separately-modeled clause."""

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "any_graveyard_card",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        card = target.card
        is_permanent = bool(
            card.is_creature or card.is_artifact or card.is_enchantment
            or card.is_land or getattr(card, "is_planeswalker", False)
        )
        context.exile(target)
        if is_permanent and self.source is not None:
            context.add_counters(self.source, 1, "+1/+1", source=self.source)


class ExileTargetGraveyardEffect(GameEffect):
    """"Exile target player's graveyard." (Bojuka Bog/Tormod's Crypt-shaped)
    — every card in that one graveyard, untargeted per-card unlike
    `_exile_from_graveyard`'s single-card family; the untargeted "every
    graveyard" sibling is `ExileAllGraveyardsEffect` above.

    ``card_type`` (a `Card.is_<type>` flag name — "creature", "land", …)
    narrows it to "exile all `<type>` cards from that graveyard" (Crypt
    Incursion); ``None`` is the whole graveyard. The exiles run through
    `GameContext.exile`, so ``objects_exiled_this_way`` counts them — which
    is how Crypt Incursion's "gain 3 life for each card exiled this way"
    reads the count as an ENG-37 `bind` rather than needing a fused effect."""

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "player",
        card_type: Optional[str] = None,
        player_from_trigger_event: bool = False,
        track_exiled_with: bool = False,
        any_number: bool = False,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.card_type = card_type
        self.player_from_trigger_event = player_from_trigger_event
        #: RULE 607.2a: "exile target opponent's graveyard" whose cards a second ability reads as "exiled with it"
        #: (Assimilation Assessor) links each exile visit to the source's resolving visit.
        self.track_exiled_with = bool(track_exiled_with)
        self.target_spec = None if player_from_trigger_event else TargetSpec(kind=target_kind, any_number=any_number, optional=any_number)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = (targets[0] if targets else None) or self.target
        if self.player_from_trigger_event:
            # RULE 608.2h: read the dying creature's last-known controller,
            # independently of its owner or a later reanimation.
            controller_id = (context.trigger_event or {}).get("controller_id")
            player = next((p for p in context.players if p.id == controller_id), None)
        if player is None:
            return
        players = targets if self.target_spec is not None and self.target_spec.any_number else [player]
        for recipient in players or []:
            self._exile_graveyard(context, recipient)

    def _exile_graveyard(self, context: GameContext, player: Any) -> None:
        for obj in list(player.graveyard):
            if self.card_type and not getattr(obj.card, f"is_{self.card_type}", False):
                continue
            context.exile(obj)
            if self.track_exiled_with and self.source is not None:
                context.state.track_exiled_with(self.source, obj, context.resolving_source_incarnation)


class AttackerCreatesAttackingTokenEffect(GameEffect):
    """"Whenever a player attacks one of your opponents, that attacking
    player creates a tapped 2/1 white and black Inkling creature token with
    flying that's attacking that opponent." (Combat Calligrapher; the same
    "the *other* player makes the token" shape Scriv, Assemble the Legion's
    Inkling family reach for, PAR-60.)

    Reads the firing `PLAYER_ATTACKED` aggregate's ``attacking_player_id``
    (who makes and controls the token — never this ability's controller)
    and ``defending_player_id`` (which opponent it attacks). The token is
    tapped and put into the current combat attacking that specific defender
    via `RulesEngine.put_onto_battlefield_attacking` (RULE 508.4).
    """

    def __init__(
        self,
        power: Optional[int] = None,
        toughness: Optional[int] = None,
        colors: Optional[list[str]] = None,
        subtypes: Optional[list[str]] = None,
        keywords: Optional[list[str]] = None,
        token_name: Optional[str] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.power = power
        self.toughness = toughness
        self.colors = colors or []
        self.subtypes = subtypes or []
        self.keywords = keywords or []
        self.token_name = token_name or (subtypes[0] if subtypes else "Token")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...services.token_database import synthesize_token_card

        event = context.trigger_event or {}
        attacker_id = event.get("attacking_player_id")
        defender_id = event.get("defending_player_id")
        if attacker_id is None:
            return
        try:
            defender_player = (
                context.state.player_by_id(defender_id) if defender_id is not None else None
            )
        except (KeyError, ValueError):
            defender_player = None
        card = synthesize_token_card(
            self.token_name, power=self.power, toughness=self.toughness,
            colors=self.colors, subtypes=self.subtypes, keywords=self.keywords,
        )
        made = context.create_token(attacker_id, card, 1)
        for tok in made or []:
            context.set_tapped(tok, tapped=True)
            defender = (
                {"kind": "player", "id": defender_player.id, "label": defender_player.name}
                if defender_player is not None else None
            )
            context.engine.put_onto_battlefield_attacking(tok, defender=defender)


class DestroyExileThenControllerRevealCreatureEffect(GameEffect):
    """"Destroy/Exile target creature. It can't be regenerated
    [destroy mode only]. Its controller reveals cards from the top of
    their library until they reveal a creature card. [That/The] player
    puts that card onto the battlefield, then shuffles [all other cards
    revealed this way/the rest] into their library." (Polymorph/
    Transmogrify-shaped) — one atomic effect, not a two-effect list,
    since the dig is run by the *target's own controller* (read before the
    removal — RULE 400.7's zone change would otherwise leave nothing to
    read a controller off of once it's in the graveyard/exile) rather than
    this ability's own controller, the same "read before it leaves the
    battlefield" idiom Nature's Claim's composition (`destroy` + a referent recipient, ENG-37) uses.

    ``mode`` picks destroy (``can_be_regenerated=False``, Polymorph) or
    exile (Transmogrify, which has no regeneration clause to carry since
    exile was never regenerable in the first place).
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "creature",
        mode: str = "destroy",
        criteria: Any = "Creature",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)
        self.mode = mode
        self.criteria = criteria

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        controller_id = getattr(target, "controller_id", None)
        if self.mode == "exile":
            context.exile(target)
        else:
            context.destroy(target, can_be_regenerated=False)
        if controller_id is None:
            return
        try:
            player = context.state.player_by_id(controller_id)
        except (KeyError, ValueError):
            return
        context.engine.dig_until(
            player, self.criteria,
            hit_destination="battlefield", rest_destination="library_shuffled",
            reveal=True,  # RULE 701.20a: "reveals cards ... until they reveal" (Polymorph)
        )


class OwnerDrawThenShuffleEffect(GameEffect):
    """Unification I: the creature's owner draws, then shuffles that creature away."""

    def __init__(self, source: Optional["GameObject"] = None, target: Any = None,
                 drawn: bool = False, expected_visit: Optional[int] = None) -> None:
        super().__init__(source)
        self.target = target
        self.drawn = drawn
        self.expected_visit = expected_visit
        self.target_spec = None if drawn else TargetSpec(kind="creature", optional=True)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None or target.zone != Zone.BATTLEFIELD:
            return
        if self.drawn:
            if target.zone_incarnation == self.expected_visit:
                context.shuffle_into_library(target)
            return
        owner = context.state.player_by_id(target.owner_id)
        # Keep the trailing move behind any draw replacement decision.
        _apply_effects_partitioned([
            DrawCardEffect(count=2, player=owner, source=self.source),
            OwnerDrawThenShuffleEffect(source=self.source, target=target, drawn=True,
                                       expected_visit=target.zone_incarnation),
        ], context, None, None, self.source)


class ShuffleTargetIntoLibraryRevealTopEffect(GameEffect):
    """"The owner of target permanent shuffles it into their library, then
    reveals the top card of their library. If it's a permanent card, they
    put it onto the battlefield." (Chaos Warp — RULE 701.20 shuffle + a
    RULE 701.15-style reveal, PAR-60.)

    One atomic effect rather than composed pieces: the reveal is read off
    *the owner's* library right after their own shuffle (the same "the
    target's own controller/owner acts" shape `DestroyExileThenController
    RevealCreatureEffect` uses), and the two halves share no RULE 115
    target. The revealed card entering is not itself a target — Chaos Warp
    famously can hit an indestructible/hexproof-from-you permanent and drop
    a bomb for the opponent."""

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "permanent",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..graveyard_cast import _is_permanent_card  # local: avoid import cycle

        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        owner_id = getattr(target, "owner_id", None)
        context.shuffle_into_library(target)
        if owner_id is None:
            return
        try:
            owner = context.state.player_by_id(owner_id)
        except (KeyError, ValueError):
            return
        if not owner.library:
            return
        top = owner.library[-1]
        if _is_permanent_card(top.card):
            owner.remove_from_zone(top, Zone.LIBRARY)
            top.zone = Zone.BATTLEFIELD
            context.state.add_to_battlefield(top)
            context.state.fire_event(GameEvent(
                EventType.ENTERS_BATTLEFIELD, controller_id=owner.id, object=top.name,
                from_zone=Zone.LIBRARY.value,
                instance_id=top.instance_id, object_types=sorted(top.type_words),
            ))


class GainControlUntilEndOfTurnEffect(GameEffect):
    """"Gain control of target permanent until end of turn. Untap that
    permanent. It gains haste until end of turn." (RULE 108.4-adjacent —
    Zealous Conscripts/Coercive Recruiter-shaped) — a single atomic effect
    bundling the control change, the untap, and the haste grant (every real
    printed instance of this exact clause pairs all three on the *same*
    target), rather than composing 3 separate targeting effects that would
    each need their own copy of the shared target (the "two targeting
    effects double-prompt" reason `TargetPlayerDrawLoseLifeEffect`'s
    docstring gives — no plain `pump`/keyword-grant effect can reach the
    exact object this one just changed control of without `target_groups`
    machinery no real card here needs). Reverts control automatically at
    the next cleanup (`GameEngine._step_cleanup`, `GameObject.control_
    change_until_eot` remembers the original controller) — the haste grant
    is a `temp_keywords` entry, cleared at that same cleanup, matching
    "until end of turn" exactly. `gain_control` resets summoning sickness
    when the controller changes (RULE 302.6); the optional haste grant
    permits immediate attacks and tap abilities. Doesn't move
    the object zones at all (unlike `blink`), so counters/attachments/
    damage marked all carry over exactly as the permanent itself would
    expect.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "permanent",
        haste: bool = True,
        max_mana_value: Optional[int] = None,
        exact_mana_value: Optional[Union[int, str]] = None,
        selector: Optional[str] = None,
        creature_filter: Optional[dict] = None,
        count_selector: Optional[str] = None,
        mass_of_target_player: Optional[str] = None,
        mark_no_sacrifice: bool = False,
        duration: str = "end_of_turn",
        untap: bool = True,
        player_from_trigger_event: Optional[str] = None,
        count: int = 1,
        count_max: Optional[int] = None,
        optional: bool = False,
        while_source: Optional[str] = None,
        while_target_filter: Optional[dict] = None,
        group: Optional[dict] = None,
        group_player: Optional[str] = None,
        condition: Optional[dict] = None,
    ) -> None:
        super().__init__(source)
        self.duration_condition = condition
        self.target = target
        self._captured_target_zone_incarnation = None
        self._captured_target_zone = None
        self.group = dict(group) if group is not None else None
        self.group_player = group_player
        #: PAR-150: RULE 611.2b "...for as long as you control ~" (``"controlled"``) / "...for as long as ~ remains
        #: on the battlefield" (``"on_battlefield"``) -- a no-duration control change that ends when the source
        #: stops qualifying (`RulesEngine._revert_source_bound_control`). Meaningful with ``duration="permanent"``.
        #: ``"tapped"`` is "...for as long as ~ remains tapped" (Preacher): the source must be tapped, which it is
        #: whenever the ability's {T} cost was paid, and the control change ends the moment it untaps.
        self.while_target_filter = dict(while_target_filter or {})
        self.while_source = while_source if while_source in ("controlled", "on_battlefield", "tapped", "controlled_tapped") else None
        #: PAR-150: RULE 115.1a "gain control of up to 3 target creatures" (Jace, Ingenious Mind-Mage) -- the
        #: `TargetSpec` count/range/optional triple every multi-target effect carries.
        self.count, self.count_max, self.optional = count, count_max, optional
        #: "Whenever ~ deals combat damage to a player, gain control of all artifacts **that player** controls." (Hellkite Tyrant) — with
        #: ``mass_of_target_player`` the player is the firing event's field (``"target_id"``) rather than a RULE 115 target.
        self.player_from_trigger_event = player_from_trigger_event
        #: "Gain control of target creature **with mana value X**."
        #: (Entrancing Melody, Mind Control / Control Magic / Persuasion /
        #: Corrupted Conscience family, PAR-60) — ``"permanent"`` makes the
        #: control change a RULE 611.2 no-duration continuous effect (a bare
        #: `controller_id` reassignment that cleanup never reverts), vs the
        #: default ``"end_of_turn"`` (`GameObject.control_change_until_eot`,
        #: reverted by `_step_cleanup`).
        self.duration = duration
        #: The Zealous Conscripts family untaps what it takes; the
        #: Mind-Control family does not — a toggle rather than always-on.
        self.untap = bool(untap)
        #: "You can't sacrifice those creatures this turn." (Call for Aid) —
        #: stamp `GameObject.cant_be_sacrificed_this_turn` on every creature
        #: this effect takes control of, so the anti-abuse rider needs no
        #: separate "which objects" plumbing.
        self.mark_no_sacrifice = mark_no_sacrifice
        #: "Gain control of all creatures/artifacts **target opponent**
        #: controls until end of turn." (Call for Aid, Ashiok Sculptor of
        #: Fears, Tezzeret Master of Metal) — a RULE 115 *player* target
        #: (``target_kind="opponent"``), then every permanent of the named
        #: kind that one player controls. Distinct from ``selector=
        #: "opponents_creatures"`` (Broadcast Takeover — *all* opponents, no
        #: target). Value is a bare type word: ``"creature"`` / ``"artifact"``.
        self.mass_of_target_player = mass_of_target_player
        #: "Untap **all creatures** and gain control of them until end of
        #: turn." (Insurrection) — the untargeted RULE 601.2c mass sibling
        #: of the single-target form above, same ``_mass_selector_objects``
        #: vocabulary `DestroyEffect.selector` uses. Only ``"all_creatures"``
        #: is meaningful here (no real card needs a different mass filter),
        #: but the param is named/shaped like every other mass effect's for
        #: consistency.
        self.selector = selector
        if target_kind is not None and self.selector is None and self.group is None and self.player_from_trigger_event is None:
            #: "Gain control of target creature **with mana value 3 or
            #: less**" (Claim the Firstborn) — a target-offer-time cap, the
            #: same `TargetSpec.max_mana_value` `DestroyEffect`/`destroy_mv`
            #: already use. ``creature_filter`` is the sibling power/
            #: toughness filter ("…**with power 2 or less**" — Enthralling
            #: Victor, PAR-30).
            #: "For each opponent, gain control of up to 1 target creature
            #: **that player controls** …" (Mass Mutiny/Molten Primordial,
            #: PAR-30) — one requirement whose *count* is the opponent
            #: count, RULE 601.2c, the same `count_selector`/`distinct_
            #: controllers` shape `GoadEffect` uses for "for each opponent,
            #: goad up to one target creature that player controls".
            self.target_spec = TargetSpec(
                kind=target_kind, max_mana_value=max_mana_value,
                # "…with **that spell's** mana value." (PAR-74, Skyfire
                # Kirin) — `TargetSpec.exact_mana_value`'s own sentinel-
                # string resolution (`targeting.legal_targets`), the
                # exact-match sibling of `max_mana_value` just above.
                exact_mana_value=exact_mana_value,
                creature_filter=creature_filter, count_selector=count_selector,
                count=count, count_max=count_max, optional=optional or count_selector is not None,
                # "that player" (RULE 115): one pick per opponent, never two from the same one (as `GoadEffect`).
                distinct_controllers=count_selector == "opponents",
            )
        self.haste = haste

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def _take(self, context: GameContext, target: "GameObject", controller: "Player") -> None:
        from .. import durations
        if target not in context.state.permanents():
            return
        controller_before = target.controller_id
        if self.duration_condition or self.duration in ("your_next_turn", "your_next_upkeep", "your_next_end_step", "next_end_step", "end_of_combat"):
            from types import SimpleNamespace
            clock = durations.stamp(SimpleNamespace(), context, self.source, self.duration, self.duration_condition, target)
            if durations.is_expired(clock, context.state, "recompute"):
                return
            data = {"duration": clock.duration, "duration_data": clock.duration_data,
                    "object_ids": clock.object_ids, "source_id": getattr(self.source, "instance_id", None)}
            gain_control(context.state, target, controller.id, duration="clock", window=data)
        elif self.duration == "permanent":
            window = None
            if self.while_source or self.while_target_filter:
                from ..control import control_window_active
                anchor = self.source if self.while_source else target
                if anchor is None:
                    return
                window = {
                    "revert_to": target.controller_id,
                    "player_id": controller.id, "source_id": anchor.instance_id,
                    "incarnation": (context.resolving_source_incarnation
                                    if self.while_source and context.resolving_source_incarnation is not None
                                    else anchor.zone_incarnation),
                    "needs_control": self.while_source in ("controlled", "controlled_tapped"),
                    "needs_tapped": self.while_source in ("tapped", "controlled_tapped"),
                    "target_filter": self.while_target_filter,
                }
                # RULE 611.2b: an already-ended duration must never begin.
                if not control_window_active(context.state, target, window):
                    return
                target.control_change_while_source = window
            # RULE 613.7: record the new effect even if we already control the target;
            # an older effect ending must not erase this later control change.
            gain_control(context.state, target, controller.id,
                         duration="while_source" if window else "permanent", window=window)
        elif self.duration == "end_of_your_next_turn":
            window = target.control_change_until_owner_turn
            target.control_change_until_owner_turn = {
                "revert_to": window["revert_to"] if window else target.controller_id,
                "player_id": controller.id, "turn": context.state.internal_turn.number,
            }
            gain_control(context.state, target, controller.id, duration=self.duration,
                         window=target.control_change_until_owner_turn)
        else:
            if target.control_change_until_eot is None:
                target.control_change_until_eot = target.controller_id
            gain_control(context.state, target, controller.id, duration="end_of_turn")
        if target.controller_id != controller_before:
            # RULE 608.2c: "that opponent" in a rider names the player who just lost control (PAR-277).
            context.former_controller_ids.append(controller_before)
        if self.untap:
            context.set_tapped(target, tapped=False)
        if self.haste:
            target.temp_keywords.add("haste")
        if self.mark_no_sacrifice:
            target.cant_be_sacrificed_this_turn = True

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self._captured_target_zone_incarnation is not None and (
            self.target is None or self.target.zone != self._captured_target_zone
            or self.target.zone_incarnation != self._captured_target_zone_incarnation
        ):
            return
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        if self.group is not None:
            chosen = (targets or [None])[0]
            for obj in _group_objects(context, self.group, self.group_player, self.source, chosen) or []:
                self._take(context, obj, controller)
            context.recompute()
            return
        if self.selector is not None:
            for obj in _mass_selector_objects(context, self.selector, None, source=self.source):
                self._take(context, obj, controller)
            context.recompute()
            return
        chosen = ([self.target] if self._captured_target_zone_incarnation is not None
                  else list(targets or ([self.target] if self.target is not None else [])))
        if self.player_from_trigger_event:
            event_player_id = (context.trigger_event or {}).get(self.player_from_trigger_event)
            chosen = [event_player_id] if event_player_id is not None else []
        if not chosen:
            return
        if self.mass_of_target_player:
            player = chosen[0]
            pid = getattr(player, "id", player)
            want_creature = self.mass_of_target_player == "creature"
            for obj in list(context.state.permanents()):
                if obj.controller_id != pid:
                    continue
                if want_creature and not obj.is_creature:
                    continue
                if self.mass_of_target_player == "artifact" and not obj.is_artifact:
                    continue
                self._take(context, obj, controller)
            context.recompute()
            return
        # RULE 601.2c: a `count_selector` requirement ("for each opponent,
        # gain control of up to 1 target creature that player controls")
        # yields a *list*; the single-target forms still pass exactly one.
        # PAR-150: a shared targets list may hold other effects' picks, so slice to this effect's own count -- except a
        # `count_selector` requirement, whose size is only known at announce time (it takes everything chosen).
        spec = self.target_spec
        if spec is not None and spec.count_selector is None:
            chosen = chosen[:spec.effective_count]
        for target in chosen:
            self._take(context, target, controller)
        context.recompute()


class PreventAttackingPlayerThisTurnEffect(GameEffect):
    """"You can't attack that player this turn." (Call for Aid) — RULE
    508.1a, for the rest of the turn. "That player" is this effect's own
    shared RULE 115 target (no `target_spec` of its own — it reads the
    ability's `targets` list, which a `target_groups=None` ability passes
    whole to every sub-effect, the same idiom `ConditionalEffect` uses);
    "you" is the ability's controller. Records the ``(you, them)`` pair on
    `GameState.no_attack_pairs_this_turn`, swept at cleanup.
    """

    def __init__(self, source: Optional["GameObject"] = None, reversed: bool = False) -> None:
        super().__init__(source)
        self.target_spec = None
        #: "**They** can't attack you or planeswalkers you control that combat." (Illusionist's Gambit) — the
        #: other direction: the *active player* (whose attackers were just taken out of combat) may not attack
        #: this ability's controller, with no target named.
        self.reversed = bool(reversed)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if self.reversed:
            active = context.state.active_player
            if controller is None or active is None or active.id == controller.id:
                return
            context.state.no_attack_pairs_this_turn.add((active.id, controller.id))
            return
        target = (targets or [None])[0]
        them_id = getattr(target, "id", None)
        if controller is None or them_id is None:
            return
        context.state.no_attack_pairs_this_turn.add((controller.id, them_id))


class PreventAttackingPlaneswalkersThisTurnEffect(GameEffect):
    """"Creatures they control can't attack Jaces you control this turn." (Jace, Multiverse Architect, after its owner's
    opponent declines to pay {2}) — RULE 508.1a, for the rest of the turn. "They" is the shared target the pay-or flow threads
    through (`each_player_pay_or`, ``effect_targets="decliner"``); "you" is this ability's controller. Records the
    ``(they, you, subtype)`` bar on `GameState.no_attack_planeswalker_subtypes_this_turn`, which
    `GameEngine.legal_defenders_for` honours, swept at cleanup."""

    def __init__(self, subtype: str = "jace", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = None
        self.subtype = str(subtype).lower()

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        decliner_id = getattr((targets or [None])[0], "id", None)
        if controller is None or decliner_id is None:
            return
        context.state.no_attack_planeswalker_subtypes_this_turn.add((decliner_id, controller.id, self.subtype))


class GainControlBySourceEffect(GameEffect):
    """"An opponent gains control of ~." (RULE 701.10-adjacent — Wishclaw
    Talisman-shaped: an activated ability that hands its own permanent away
    as a drawback, rather than the caster grabbing something). Unlike
    `GainControlUntilEndOfTurnEffect` (temporary, a chosen *target*, control
    moves *to* the ability's controller), this is indefinite, always the
    source itself. ``recipient="target_opponent"`` announces a RULE 115
    player target (Humble Defector); the permanent itself is never targeted.

    ``recipient="opponent"`` is untargeted. With exactly one
    opponent (the common 1v1 goldfish/Replay case) the pick is unambiguous;
    with 2+ (multiplayer), this auto-picks the next player after the
    current controller in seating order — no "choose an opponent" chooser
    exists yet for a *player* (`_request_choose_objects` only offers
    `GameObject` candidates), the same "auto-pick, no chooser in this MVP"
    idiom `put_hand_cards_on_top` already documents for a value-neutral
    selection among equally-valid choices.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        recipient: str = "opponent",
    ) -> None:
        super().__init__(source)
        self.recipient = recipient
        self.target_spec = TargetSpec(kind="opponent") if recipient == "target_opponent" else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        # RULE 400.7: the ability only hands away its source's original
        # battlefield visit, including after a suspended optional sequence.
        if self.source is None or self.source.zone != Zone.BATTLEFIELD:
            return
        incarnation = context.resolving_source_incarnation
        if incarnation is not None and self.source.zone_incarnation != incarnation:
            return
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        players = context.state.players
        if self.recipient == "target_opponent":
            from ..targeting import legal_targets

            target = targets[0] if targets else None
            target_id = getattr(target, "id", None)
            # RULE 115 / 608.2b: use the resolving ability's controller,
            # independent of who controls the permanent now. Revalidate
            # player protection and whether the recipient is still playing.
            options = legal_targets(context.state, controller.id, self.target_spec, self.source)
            if target_id is None or target_id not in {option.get("player_id") for option in options}:
                return
            previous_controller = self.source.controller_id
            if gain_control(context.state, self.source, target_id):
                if previous_controller != target_id:
                    # RULE 506.4: changing control removes a permanent from combat.
                    TapEffect._remove_from_combat(context, self.source)
                context.recompute()
            return
        if self.recipient == "event_player":
            # "…that player draws three cards and gains control of ~." (Coveted Jewel) — the player the firing
            # event names (the unblocked attacker's controller), whoever that opponent is.
            new_controller_id = (context.trigger_event or {}).get("player_id")
            if new_controller_id is None or new_controller_id == self.source.controller_id:
                return
            gain_control(context.state, self.source, new_controller_id)
            context.recompute()
            return
        if self.recipient == "previous_subject_controller":
            # PAR-287, RULE 608.2h: "its controller gains control of ~" (Act of Authority) -- the controller of the
            # antecedent permanent (an exiled object keeps its `controller_id`, never falling back to its owner), not
            # the "next opponent" the plain recipient picks. No antecedent object, no change.
            from .. import effect_operands

            new_controller = effect_operands.player_for(
                {"of": "previous_subject", "as": "controller"}, context, self.source, targets)
            if new_controller is None or new_controller.has_lost or new_controller.id == self.source.controller_id:
                return
            if gain_control(context.state, self.source, new_controller.id):
                TapEffect._remove_from_combat(context, self.source)  # RULE 506.4
                context.recompute()
            return
        if self.recipient == "activator":
            # "Gain control of ~." on an ability only an opponent may
            # activate (Oft-Nabbed Goat, RULE 602.2b) — control moves to
            # whoever activated it, read off the resolving ability.
            activator_id = getattr(context, "resolving_controller_id", None)
            if activator_id is None or activator_id == self.source.controller_id:
                return
            gain_control(context.state, self.source, activator_id)
            context.recompute()
            return
        opponents = [p for p in players if p.id != controller.id and not p.has_lost]
        if not opponents:
            return
        idx = players.index(controller)
        ordered = players[idx + 1:] + players[:idx]
        recipient = next((p for p in ordered if p in opponents), opponents[0])
        gain_control(context.state, self.source, recipient.id)
        context.recompute()


class GiveControlEffect(GameEffect):
    """"Target player gains control of target permanent you control." (Donate, Harmless Offering, Wrong Turn, Bazaar
    Trader, Bill Ferny, Rules of Acquisition) -- RULE 110.2 / 611.2: the permanent's controller becomes someone
    other than the ability's controller, indefinitely (no duration: the new controller keeps it after the source
    leaves, RULE 611.2a), and it stays under the recipient until another effect changes it.

    ``recipient`` names who receives it:

    * ``"target_player"`` / ``"target_opponent"`` -- a RULE 115.1 player target announced *before* the permanent (the
      printed order), so ``target_spec`` is the player and ``extra_target_specs`` the permanent.
    * ``"that_player"`` -- an antecedent, not a target (Blim: the player the combat damage hurt): the player an
      earlier clause targeted, else the firing trigger's player.
    * ``"another_player"`` -- "choose another player. That player gains control of ..." (Discerning Financier): the
      ability's controller picks a player other than themselves while resolving (one candidate is taken without a
      prompt, `RulesEngine._request_give_control_recipient` asks otherwise); the permanent alone is targeted.

    RULE 608.2b: both targets are re-checked at resolution; an illegal permanent or recipient leaves the
    instruction without effect, so a following "if they do" rider never fires (``context.former_controller_ids``
    stays empty). RULE 302.6: `gain_control` makes the permanent summoning sick under its new controller; RULE
    506.4: a changed-control attacker or blocker leaves combat.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        recipient: str = "target_player",
        target_kind: str = "permanent_you_control",
        creature_filter: Optional[dict] = None,
    ) -> None:
        super().__init__(source)
        self.recipient = recipient
        self.target_kind = target_kind
        permanent_spec = self.permanent_spec = TargetSpec(kind=target_kind, creature_filter=creature_filter)
        if recipient in ("target_player", "target_opponent"):
            self.target_spec = TargetSpec(kind="opponent" if recipient == "target_opponent" else "player")
            self.extra_target_specs = (permanent_spec,)
        else:
            self.target_spec = permanent_spec

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    @staticmethod
    def _legal_ids(context: GameContext, controller: "Player", spec: TargetSpec, source, key: str) -> set:
        from ..targeting import legal_targets

        return {option.get(key) for option in legal_targets(context.state, controller.id, spec, source)}

    def _recipient_player(self, context: GameContext, targets: list[Any]) -> Optional["Player"]:
        if self.recipient == "that_player":
            previous = list(getattr(context, "previous_targets", None) or [])
            if previous and getattr(previous[0], "instance_id", None) is None:
                return previous[0]
            return effect_conditions.subject_of("trigger_player", context, self.source, targets)
        return targets[0] if targets else None

    def give(self, context: GameContext, controller: "Player", permanent: Any, recipient_id: Optional[str]) -> bool:
        """Hand ``permanent`` to ``recipient_id``; True only when control really changed (the "if they do" test)."""
        state = context.state
        if permanent is None or recipient_id is None or permanent.zone != Zone.BATTLEFIELD:
            return False
        recipient = state.player_by_id(recipient_id)
        if recipient is None or recipient.has_lost or permanent.controller_id == recipient_id:
            return False
        # RULE 608.2b: the permanent must still be a legal target for the resolving ability's controller.
        if permanent.instance_id not in self._legal_ids(
                context, controller, self.permanent_spec, self.source, "instance_id"):
            return False
        previous_controller = permanent.controller_id
        if not gain_control(state, permanent, recipient_id):
            return False
        # RULE 506.4: changing control removes a permanent from combat.
        TapEffect._remove_from_combat(context, permanent)
        context.former_controller_ids.append(previous_controller)
        context.recompute()
        return True

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        targets = list(targets or [])
        if controller is None:
            return
        if self.recipient in ("target_player", "target_opponent"):
            if len(targets) < 2 or getattr(targets[0], "id", None) is None:
                return
            if targets[0].id not in self._legal_ids(context, controller, self.target_spec, self.source, "player_id"):
                return
            self.give(context, controller, targets[1], targets[0].id)
            return
        permanent = targets[0] if targets else None
        if self.recipient == "that_player":
            recipient = self._recipient_player(context, targets)
            if recipient is not None:
                self.give(context, controller, permanent, recipient.id)
            return
        # "another_player": RULE 800.4: only players still in the game can be chosen.
        candidates = [p for p in context.state.living_players() if p.id != controller.id]
        if permanent is None or not candidates:
            return
        if len(candidates) == 1:
            self.give(context, controller, permanent, candidates[0].id)
            return
        context.engine._request_give_control_recipient(controller, self.source, permanent, candidates, self)


class ContestedLandControlEffect(GameEffect):
    """"…that creature's controller gains control of one of those lands of their choice and
    untaps it." (Turf War) — read off the firing combat-damage event: the damaged player's
    lands carrying a ``contested`` counter are the candidates, and the *dealing creature's
    controller* chooses one (`_request_choose_objects`, ``gain_control_and_untap``).

    The "if that player controls one or more lands with contested counters" intervening-if
    (RULE 603.4) is checked here at resolution only; a trigger whose damaged player has no such
    land is still put on the stack and then does nothing — the only observable difference from a
    trigger-level gate is that stack entry.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event
        if event is None:
            return
        victim_id = event.get("target_id")
        taker = context.state.player_by_id(event.get("source_controller_id"))
        if taker is None:
            return
        lands = [
            obj for obj in context.state.permanents()
            if obj.controller_id == victim_id and obj.is_land and (obj.counters or {}).get("contested", 0) > 0
        ]
        if not lands:
            return
        context.engine._request_choose_objects(
            taker, lands, "gain_control_and_untap", count=1, optional=False,
            prompt="Land mit Contested-Marke übernehmen", source=self.source,
        )


class OwnerDrawOthersLosePerDyingCounterEffect(GameEffect):
    """"When ~ dies, if it had one or more -1/-1 counters on it, its owner
    draws that many cards and each other player loses that much life."
    (Oft-Nabbed Goat.)

    ``N`` is the ``-1/-1`` count on the firing DIES event's RULE 400.7
    snapshot (the object is already gone). "Its owner" is ~'s owner, not its
    controller — Oft-Nabbed Goat's own ability hands control to an opponent,
    so at death the two usually differ; "each other player" is everyone
    except that owner.
    """

    def __init__(self, counter_kind: str = "-1/-1", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.counter_kind = counter_kind

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        event = context.trigger_event or {}
        n = int((event.get("counters") or {}).get(self.counter_kind, 0) or 0)
        if n <= 0:
            return
        owner = next(
            (p for p in context.state.players if p.id == getattr(self.source, "owner_id", None)),
            None,
        )
        if owner is None:
            return
        context.draw(owner, n)
        for player in context.state.players:
            if player.id != owner.id:
                context.lose_life(player, n)


class GainControlAttachedEffect(GameEffect):
    """"Gain control of enchanted creature." / "That player gains control of
    enchanted creature." (Captivating Glance's clash win / otherwise
    branches) — an indefinite control change of this Aura's *host*, moved
    to whichever player ``recipient`` names, no RULE 115 target.

    ``recipient`` ∈ ``"controller"`` (this ability's own controller — the
    "if you win" branch) or ``"clashed_opponent"`` (the opponent the
    preceding `ClashEffect` clashed with — the "otherwise" branch, read off
    `GameContext.clashed_opponent`). Applied as a direct ``controller_id``
    mutation + recompute, the same documented simplification
    `GainControlBySourceEffect` makes for a permanent (not layer-2)
    control change in this MVP.
    """

    def __init__(
        self, recipient: str = "controller", source: Optional["GameObject"] = None
    ) -> None:
        super().__init__(source)
        self.recipient = recipient

    def target_polarity(self) -> Optional[str]:
        return "beneficial" if self.recipient == "controller" else "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        host_id = getattr(self.source, "attached_to", None)
        host = context.state.find_object(host_id) if host_id is not None else None
        if host is None:
            return
        if self.recipient == "clashed_opponent":
            recipient = getattr(context, "clashed_opponent", None)
        else:
            recipient = _controller_of(self.source, context)
        if recipient is None or host.controller_id == recipient.id:
            return
        gain_control(context.state, host, recipient.id)
        context.recompute()


class MayBeholdThenUntapLinkedEffect(GameEffect):
    """"You may behold a(n) `<type>`. If you do, untap that land." (Elven
    Passage — PAR-30) — the reflexive tail of a "search your library for a
    basic land, put it onto the battlefield tapped" activated ability. The
    land searched up is on this ability's own source (`GameObject.
    linked_exile_id`, stamped by the preceding `search` effect's
    ``remember=True``, the O-Ring field); this untaps it when the behold
    succeeds.

    **Documented simplification:** the "you may" is auto-taken whenever the
    controller *can* behold (controls / holds a matching card) — beholding
    reveals a card at no cost and the payoff is pure upside (a fetched land
    untapped), the same "auto-pick, no chooser in this MVP" idiom
    `collect_evidence` / `forage` / `blight` use for a value-neutral or
    strictly-beneficial choice.
    """

    def __init__(self, quality: str = "Elf", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.quality = quality

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        linked_id = getattr(self.source, "linked_exile_id", None)
        self.source.linked_exile_id = None
        if linked_id is None:
            return
        land = context.state.find_object(linked_id)
        if land is None or land.zone != Zone.BATTLEFIELD:
            return
        player = _controller_of(self.source, context)
        if player is None:
            return
        if context.engine.behold(player, self.quality, source=self.source):
            context.engine.set_tapped(land, False)


class BeholdThenEffect(GameEffect):
    """"You may behold a(n) `<type>`. If you do, `<effects>`." (Sarkhan, Dragon Ascendant) — RULE 701.4a.

    **Documented simplification**, shared with `MayBeholdThenUntapLinkedEffect`: the "you may" is taken
    whenever the controller *can* behold (reveals a matching permanent or hand card at no cost), and the
    payoff is then applied.
    """

    def __init__(
        self, quality: str = "Dragon", effects: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.quality = quality
        self.inner_specs = list(effects or [])

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or not context.engine.behold(player, self.quality, source=self.source):
            return
        context.engine._apply_effect_specs(self.inner_specs, self.source)


class StillExiledDamageEffect(GameEffect):
    """The delayed half of Dragonhawk, Fate's Tempest: "At the beginning of your next end step, Dragonhawk deals 2
    damage to each opponent for each of those cards that are still exiled." ``instance_ids`` are the exiled cards;
    plain data, so it survives `GameState.clone` like `ReturnRemainingExiledEffect`."""

    def __init__(self, instance_ids: list[int], amount: int = 2, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.instance_ids = list(instance_ids)
        self.amount = int(amount)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...models.game.game_object import Zone

        remaining = 0
        for iid in self.instance_ids:
            obj = context.state.find_object(iid)
            if obj is not None and obj.zone == Zone.EXILE:
                remaining += 1
        if remaining <= 0 or self.source is None:
            return
        for player in context.state.living_players():
            if player.id != self.source.controller_id:
                context.deal_damage(player, self.amount * remaining, self.source)


class ExileTopPlayThenBurnEffect(GameEffect):
    """"Exile the top X cards of your library, where X is `<a count>`. You may play those cards until your next end
    step. At the beginning of your next end step, `<source>` deals N damage to each opponent for each of those cards
    that are still exiled." (Dragonhawk, Fate's Tempest)

    ``count_selector`` is an `effect_amounts`-free structured selector (`continuous.count_selector` dict form). The
    window is the rest of this turn — on your own turn "your next end step" is this turn's — and the damage is a
    RULE 603.7 delayed trigger on that end step. **Documented simplification:** an entry or attack on another
    player's turn is not a case any real board produces for this card.
    """

    def __init__(
        self, count_selector: Optional[dict[str, Any]] = None, amount: int = 2, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.count_selector = dict(count_selector or {})
        self.amount = int(amount)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous  # function-scoped: continuous imports effects' siblings
        from ...models.game.game_state import DelayedTrigger

        player = _controller_of(self.source, context)
        if player is None:
            return
        count = continuous.count_selector(context.state, player.id, self.count_selector, source=self.source)
        if count <= 0:
            return
        exiled = context.exile_with_play_permission(
            player, count, source_name=getattr(self.source, "name", None), same_turn_only=True,
        )
        if not exiled:
            return
        context.state.delayed_triggers.append(DelayedTrigger(
            controller_id=player.id, step="end", scope="controller",
            effects=[StillExiledDamageEffect([o.instance_id for o in exiled], self.amount, source=self.source)],
            description=f"{getattr(self.source, 'name', '')}: Schaden für jede noch exilierte Karte",
        ))


class CollectEvidenceXThenBoardDamageEffect(GameEffect):
    """Incinerator of the Guilty (PAR-30): "Whenever this creature deals
    combat damage to a player, you may collect evidence X. When you do, this
    creature deals X damage to each creature and planeswalker **that
    player** controls."

    "That player" is the combat-damage recipient, read off the firing
    `DAMAGE` event's ``target_id``.

    **Documented simplification:** X — the player's choice of how much
    evidence to collect — is taken as the maximum (every card in the
    controller's graveyard is exiled), since a larger X is strictly better
    for the payoff and costs nothing beyond those graveyard cards; the same
    "auto-pick the strongest line" idiom `RulesEngine.collect_evidence`'s
    own highest-MV-first exile already uses. The RULE 603.11 reflexive "when
    you do" is folded in here rather than fired as its own trigger, because
    the payoff takes no RULE 115 target (an untargeted mass selector).
    """

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        controller = _controller_of(src, context)
        event = context.trigger_event or {}
        victim = None
        vid = event.get("target_id")
        if vid is not None:
            try:
                victim = context.state.player_by_id(vid)
            except (KeyError, ValueError):
                victim = None
        if controller is None or victim is None:
            return
        x = sum(c.mana_value for c in controller.graveyard)
        if x <= 0:
            return
        context.engine.collect_evidence(controller, x)  # exiles all; fires COLLECTED_EVIDENCE
        for obj in list(context.state.battlefield):
            if obj.controller_id == victim.id and (
                getattr(obj, "is_creature", False) or getattr(obj, "is_planeswalker", False)
            ):
                context.deal_damage(obj, x, src)


class CelestialReunionSearchEffect(GameEffect):
    """Celestial Reunion (PAR-30): "Search your library for a creature card
    with mana value X or less, reveal it, put it into your hand, then
    shuffle. If this spell's additional cost was paid and the revealed card
    is the chosen type, put that card onto the battlefield instead of
    putting it into your hand."

    X is the spell's own announced ``{X}`` (`GameObject.x_paid`). The
    conditional destination rides `_request_search`'s ``destination_if``: a
    ``{"type": <chosen creature type>}`` criteria → ``"battlefield"``,
    active only when the optional "choose a creature type and behold two
    creatures of that type" additional cost was paid
    (`GameObject.additional_cost_paid` + `GameObject.chosen_type`, both
    stamped by `GameEngine._pay_additional_cast_cost`).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        player = _controller_of(src, context)
        if player is None:
            return
        x = getattr(src, "x_paid", 0) or 0
        criteria: dict[str, Any] = {"type": "Creature", "max_mana_value": x}
        destination_if = None
        chosen = getattr(src, "chosen_type", None)
        if getattr(src, "additional_cost_paid", False) and chosen:
            destination_if = [
                {"criteria": {"type": str(chosen)}, "destination": "battlefield"}
            ]
        context._request_search(
            player, criteria, "hand", 1, optional=True,
            destination_if=destination_if, source=src,
        )


class MemoryVampireCombatEffect(GameEffect):
    """Memory Vampire (PAR-30): "Whenever this creature deals combat damage
    to a player, any number of target players each mill that many cards.
    Then you may collect evidence 9. When you do, you may cast target
    nonland card from defending player's graveyard without paying its mana
    cost."

    "That many" / "defending player" are read off the firing `DAMAGE`
    event (``amount`` / ``target_id``).

    **Documented simplifications:**
    * "any number of target players" → every opponent mills ``amount``
      cards (the aggressive intent; a self-mill line isn't auto-taken).
    * "you may collect evidence 9. When you do, you may cast …" → the
      collect and the follow-up cast are auto-taken when able, and the
      RULE 115 "target nonland card" is the highest-mana-value nonland card
      in the damaged player's graveyard — the same "auto-pick the strongest
      line, no chooser in this MVP" idiom `collect_evidence` itself uses.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        controller = _controller_of(src, context)
        event = context.trigger_event or {}
        amount = int(event.get("amount") or 0)
        victim = None
        vid = event.get("target_id")
        if vid is not None:
            try:
                victim = context.state.player_by_id(vid)
            except (KeyError, ValueError):
                victim = None
        if controller is None or victim is None or amount <= 0:
            return
        for player in context.state.living_players():
            if player.id != controller.id:
                context.engine.mill(player, amount)
        if not context.engine.collect_evidence_possible(controller, 9):
            return
        context.engine.collect_evidence(controller, 9)
        candidates = [
            c for c in list(victim.graveyard)
            if not getattr(c.card, "is_land", False)
        ]
        if not candidates:
            return
        pick = max(candidates, key=lambda c: c.mana_value or 0)
        context.engine.cast_without_paying(controller, pick)


class ReturnLinkedExileEffect(GameEffect):
    """"When this leaves the battlefield, return the exiled card to the
    battlefield under its owner's control." (Leonin Relic-Warder/O-Ring-
    shaped) — the return half of an `ExileEffect(remember=True)` pair:
    reads the linked card's ``instance_id`` off this ability's own source
    (stamped by the earlier ETB exile, survives however long the card
    stays exiled) rather than a RULE 115 target — nothing was ever chosen
    here, "the exiled card" is a fixed reference. A no-op if nothing is
    currently linked (the "may exile" ETB was declined) or the linked card
    already left exile some other way (bounced back by a third effect,
    etc.).

    ``destination`` defaults to ``"battlefield"`` (O-Ring). The Lorwyn
    "Champion" cycle reflavoured (Champion of the Clachan &c. — PAR-30)
    prints "return the exiled card to its owner's **hand**" instead, paired
    with a ``behold_exile`` additional cast cost that stamps
    `linked_exile_id`; ``destination="hand"`` covers that.
    """

    def __init__(
        self, destination: str = "battlefield", source: Optional["GameObject"] = None, tracked: bool = False
    ) -> None:
        super().__init__(source)
        self.destination = destination
        self.tracked = tracked

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        if self.tracked:
            # RULE 607.2a / 400.7: separate leave/entry triggers retain
            # their own source visit, not a later incarnation's exiled card.
            incarnation = context.resolving_source_incarnation
            if incarnation is None:
                incarnation = self.source.zone_incarnation
            visits = context.state.linked_exile_visits.pop((self.source.instance_id, incarnation), [])
            for iid, visit in visits:
                obj = context.state.find_object(iid)
                if obj is not None and obj.zone == Zone.EXILE and obj.zone_incarnation == visit:
                    context.return_from_graveyard(obj, self.destination)
            return
        from ..linked_exile import remembered_cards
        cards = remembered_cards(context.state, self.source, context)
        self.source.linked_exile_id = None
        self.source.linked_exile_ids = []
        for card_obj in cards:
            context.return_from_graveyard(card_obj, self.destination)


class ReturnAllExiledWithEffect(GameEffect):
    """"When this leaves the battlefield, each player returns to the
    battlefield all cards they own exiled with it." (MEC-12, Parallax
    Wave/Abdel Adrian, Gorion's Ward-shaped) — the mass sibling of
    `ReturnLinkedExileEffect`: consumes `GameState.linked_exile_visits`,
    keyed by the source visit. Every producer records successful exile visits
    through `GameState.track_exiled_with`; IDs alone never authorize a return.
    Unlike the single-slot `linked_exile_id`, a repeatable
    "remove a counter: exile target creature"-shaped ability can link
    arbitrarily many cards over the source's lifetime, potentially owned
    by several different players. Each returns under **its own owner's**
    control (`return_from_graveyard`'s default), not this source's
    controller — "each player" in the printed text, not "you".

    ``counter_if_creature`` (``{"kind": "+1/+1", "count": 1}``) is Teferi's Time Twist's "If it
    enters as a creature, it enters with an additional +1/+1 counter on it": the counter goes on
    each returned card that is a creature as it arrives, before its entry event.
    ``own_only`` limits the return to cards owned by the resolving ability's
    controller; excluded cards remain linked for later resolutions.
    """

    def __init__(
        self, counter_if_creature: Optional[dict[str, Any]] = None, source: Optional["GameObject"] = None,
        tapped: bool = False,
        sacrifice_source: bool = False,
        under_your_control: bool = False,
        card_types: Optional[list[str]] = None,
        destination: str = "battlefield",
        own_only: bool = False,
    ) -> None:
        super().__init__(source)
        self.counter_if_creature = dict(counter_if_creature or {}) or None
        self.sacrifice_source = bool(sacrifice_source)
        self.under_your_control = bool(under_your_control)
        self.card_types = list(card_types or [])
        self.destination = destination
        self.own_only = bool(own_only)
        self.captured_visits = None
        #: "…return all cards exiled with this Vehicle except this card to the battlefield **tapped** under their owners'
        #: control." (Mechtitan Core)
        self.tapped = bool(tapped)

    def capture_linked_pool(self, context: GameContext) -> None:
        # RULE 603.7c: a delayed ability retains the cards from THIS
        # resolution, even after the spell/source becomes a new object.
        incarnation = context.resolving_source_incarnation
        if incarnation is None:
            incarnation = self.source.zone_incarnation
        key = (self.source.instance_id, incarnation)
        self.captured_visits = list(context.state.linked_exile_visits.get(key, []))
        context.state.linked_exile_visits[key] = []
        if self.source.zone != Zone.BATTLEFIELD or self.source.zone_incarnation == incarnation:
            self.source.exiled_with_ids = []

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        from .battlefield_batches import start_exile_return_batch
        controller_id = _controller_of(self.source, context).id if self.under_your_control else None
        incarnation = context.resolving_source_incarnation
        if incarnation is None:
            incarnation = self.source.zone_incarnation
        if self.sacrifice_source:
            player = _controller_of(self.source, context)
            # RULE 701.21a / 400.7: only this permanent, controlled by
            # the ability's controller, can pay the sacrifice.
            if (self.source.zone != Zone.BATTLEFIELD or
                    self.source.zone_incarnation != incarnation or
                    self.source.controller_id != player.id or
                    self.source.cant_be_sacrificed_this_turn):
                return
        key = (self.source.instance_id, incarnation)
        visits = self.captured_visits
        if visits is None:
            visits = context.state.linked_exile_visits.get(key, [])
        if self.own_only:
            owner_id = _controller_of(self.source, context).id
            visits = [visit for visit in visits
                      if (obj := context.state.find_object(visit[0])) is not None
                      and obj.owner_id == owner_id]
        if self.card_types:
            from ...models.cards import card_query
            visits = [visit for visit in visits
                if (obj := context.state.find_object(visit[0])) is not None
                and card_query.matches(obj.card, {'all_types': self.card_types})]
        if self.captured_visits is None:
            consumed = set(visits)
            context.state.linked_exile_visits[key] = [visit for visit in
                context.state.linked_exile_visits.get(key, []) if visit not in consumed]
            if self.source.zone != Zone.BATTLEFIELD or self.source.zone_incarnation == incarnation:
                consumed_ids = {instance_id for instance_id, _ in consumed}
                self.source.exiled_with_ids = [instance_id for instance_id in self.source.exiled_with_ids
                                               if (self.card_types or self.own_only) and instance_id not in consumed_ids]
        if self.sacrifice_source:
            context.put_into_graveyard(self.source)
        if self.destination == "hand":
            # RULE 607.2a / 400.7: only the exact linked exile visit may return.
            from .core import ReturnToHandEffect, _apply_effects_partitioned
            returned = [obj for iid, incarnation in visits
                        if (obj := context.state.find_object(iid)) is not None
                        and obj.zone == Zone.EXILE and obj.zone_incarnation == incarnation]
            _apply_effects_partitioned(
                [ReturnToHandEffect(target=obj, source=self.source) for obj in returned],
                context, None, None, source=self.source)
            return
        options = {'tapped': self.tapped}
        if self.counter_if_creature:
            options['typed_entry_counters'] = [dict(self.counter_if_creature, types=['creature'])]
        start_exile_return_batch(context.engine, visits, controller_id,
                                entry_options=options, source=self.source)


class CreateTokenForLinkedExileEffect(GameEffect):
    """"When this creature leaves the battlefield, the exiled card's owner
    creates an X/X `<colors>` `<subtypes>` creature token, where X is the
    mana value of the exiled card." (MEC-12, Skyclave Apparition) — reads
    the linked card (`GameObject.linked_exile_id`, the same O-Ring-shaped
    field `ExileEffect(remember=True)`/`ReturnLinkedExileEffect` use) one
    last time for its owner and mana value, then hands off to the ordinary
    token-creation choke point (`GameContext.create_token`) under *that*
    owner's control — unlike every `CreateTokenEffect` caller, the
    recipient here is neither "you" nor a fixed "each_player"/
    "each_opponent" but whoever happens to own the specific card that was
    exiled. A no-op if nothing is linked (the "up to one" ETB was
    declined) — matching `ReturnLinkedExileEffect`'s own treatment of that
    case — or if the linked card has since left exile some other way.
    """

    def __init__(
        self,
        colors: Optional[list[str]] = None,
        subtypes: Optional[list[str]] = None,
        keywords: Optional[list[str]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.colors = colors or []
        self.subtypes = subtypes or []
        self.keywords = keywords or []

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        from ..linked_exile import remembered_card
        card_obj = remembered_card(context.state, self.source, context)
        self.source.linked_exile_id = None
        if card_obj is None or card_obj.zone != Zone.EXILE:
            return
        from ...services.token_database import synthesize_token_card

        x = int(card_obj.mana_value or 0)
        token_card = synthesize_token_card(
            self.subtypes[0] if self.subtypes else "Token",
            power=x, toughness=x, colors=self.colors, subtypes=self.subtypes, keywords=self.keywords,
        )
        made = context.create_token(card_obj.owner_id, token_card) or []
        context.created_objects.extend(made)


class ExileOwnGraveyardCardManaValueXEffect(GameEffect):
    """"Exile target creature card with mana value X from your graveyard.
    ..." (Lazotep Quarry, MEC-41's own ``{X}{2}, {T}, Sacrifice a Desert:``
    activated ability) — opens a `_request_choose_objects` pick among the
    controller's own graveyard creature cards whose mana value equals the
    source's own announced ``{X}`` (`GameObject.x_paid`, now stamped for an
    ability's own source too — see `GameEngine.activate_ability`).

    **Documented simplification**: RULE 115's "target" is read as this
    resolve-time pick instead. A genuine RULE 115 target here would need X
    threaded into `legal_targets` *before* targets are gathered (RULE
    601.2b announces X ahead of RULE 602.2b's targets) — no activated
    ability in this engine does that yet (`GameEngine._ability_target_
    requirements` computes every requirement's legal options with no X
    known), and building that sequencing for one card's own graveyard-only
    pick (where hexproof/protection/an opponent's response don't apply
    regardless) is disproportionate. ``then_specs`` fires once a pick is
    made, via ``remember=True``'s `GameObject.linked_exile_id`.
    """

    def __init__(
        self,
        creature_only: bool = True,
        then_specs: Optional[list[dict]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.creature_only = creature_only
        self.then_specs = list(then_specs or [])

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        x = getattr(self.source, "x_paid", 0) or 0
        candidates = [
            o for o in player.graveyard
            if (o.is_creature or not self.creature_only)
            and o.mana_value == x
        ]
        context.engine._request_choose_objects(
            player, candidates, "exile", count=1, source=self.source,
            remember=True, then_specs=self.then_specs,
        )


class CreateTokenCopyOfLinkedExileEffect(GameEffect):
    """The token-*copy* sibling of `CreateTokenForLinkedExileEffect` just
    above: makes a token that's a genuine copy of the linked exiled card's
    own printed characteristics (RULE 707.2) instead of a synthesized X/X,
    reusing the same override vocabulary `CopyPermanentEffect` already
    exposes (``set_power``/``set_toughness``/``add_subtypes``). Lazotep
    Quarry's own "... Create a token that's a copy of it, except it's a 4/4
    ... Zombie." (MEC-41), paired with `ExileOwnGraveyardCardManaValueX
    Effect`'s own ``remember=True`` pick.

    Colour ("black") is dropped, the same documented simplification The
    Jolly Balloon Man's own catalogue entry accepts — `Card.as_copy` has no
    colour-override mechanism (CLAUDE.md's own documented gotcha).
    """

    def __init__(
        self,
        set_power: Optional[int] = None,
        set_toughness: Optional[int] = None,
        add_subtypes: Optional[list[str]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.set_power = set_power
        self.set_toughness = set_toughness
        self.add_subtypes = add_subtypes

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        from ..linked_exile import remembered_card
        card_obj = remembered_card(context.state, self.source, context)
        self.source.linked_exile_id = None
        if card_obj is None or card_obj.zone != Zone.EXILE:
            return
        controller_id = self.source.controller_id
        made = context.engine.copy_permanent(
            controller_id, card_obj, set_power=self.set_power,
            set_toughness=self.set_toughness, add_subtypes=self.add_subtypes,
        )
        context.created_objects.extend(made or [])


class ChooseVoidCounterCardEffect(GameEffect):
    """"Choose an exiled card an opponent owns with a void counter on it.
    You may play it this turn without paying its mana cost." (Dauthi
    Voidwalker, MEC-42) — gathers the live candidate pool (any card in an
    *opponent's* exile zone still carrying `GameState.void_counter_
    holder`, stamped by `continuous.void_counter_redirect_controller_for`'s
    standing replacement) and opens the already-general chooser via the
    ``"grant_free_cast"`` action (MEC-20's "arm a temporary, same-turn
    free-cast window" shape) — just over a different candidate pool than
    that action's own hand-zone origin.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        candidates = [
            obj
            for other in context.state.players
            if other.id != player.id
            for obj in other.exile
            if obj.instance_id in context.state.void_counter_holder
        ]
        if not candidates:
            return
        context.engine._request_choose_objects(
            player, candidates, "grant_free_cast", count=1, optional=True, source=self.source,
        )


class ExileLibraryEffect(GameEffect):
    """"Exile all cards from your library." (Paradigm Shift-shaped) — an
    untargeted, hidden-zone-to-exile mass move: a library's contents are
    never legal RULE 115 targets, and `ExileEffect.selector`'s mass-board-
    wipe vocabulary only ever reads the *battlefield*, so this is its own
    effect rather than a reused selector.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        for obj in list(player.library):
            context.exile(obj)


class ExileOwnGraveyardCardsEffect(GameEffect):
    """Exile N cards from your graveyard (RULE 701.5a).

    ``card_type`` (PAR-207, "exile a **creature** card from your graveyard") narrows the pool to cards of that type
    (RULE 205.2); with fewer than ``count`` matching cards the instruction cannot be done in full."""

    def __init__(self, count: int = 1, source: Optional["GameObject"] = None, card_type: Optional[str] = None) -> None:
        super().__init__(source)
        self.count = max(1, int(count))
        self.card_type = str(card_type).lower() if card_type else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        candidates = list(controller.graveyard)
        if self.card_type is not None:
            candidates = [o for o in candidates if self.card_type in (o.card.type_line or "").lower().split("—")[0]]
        if not candidates:
            return
        context.engine._request_choose_objects(
            controller, candidates, action="exile", count=self.count,
            source=self.source,
            prompt=f"{self.count} Karten aus deinem Friedhof ins Exil schicken",
        )


class FinishGraveyardShuffleEffect(GameEffect):
    """Finish one graveyard-move event after any RULE 903.9 choices."""
    def __init__(self, player_id, owns_hold, source=None):
        super().__init__(source)
        self.player_id = player_id
        self.owns_hold = owns_hold

    def cancel_batch(self, context):
        # An outer spell may already own the hold; never release its batch.
        if self.owns_hold:
            self.owns_hold = False
            context.state.release_batches()

    def apply(self, context, targets=None):
        player = context.state.player_by_id(self.player_id)
        if player is not None:
            context.shuffle_library(player)
        self.cancel_batch(context)


class ShuffleGraveyardIntoLibraryEffect(GameEffect):
    """"Shuffle your graveyard into your library." (RULE 701.24) — the
    graveyard-only sibling of `RulesEngine.shuffle_hand_and_graveyard_
    into_library`'s "hand AND graveyard" wheel template; reused wherever
    only the graveyard moves (Paradigm Shift).

    ``owner_of_source`` (PAR-139, Emrakul, the Aeons Torn / Ulamog, the Infinite Gyre — "When ~ is put into a
    graveyard from anywhere, **its owner** shuffles their graveyard into their library.") shuffles the
    *owner's* graveyard: the source is a card that may have been controlled by anyone, and its controller
    is stale once it is in a graveyard.
    """

    def __init__(self, owner_of_source: bool = False, source: Optional["GameObject"] = None,
                 target_kind: Optional[str] = None, with_source: bool = False) -> None:
        super().__init__(source)
        self.owner_of_source = owner_of_source
        #: "Shuffle ~ and your graveyard into their owner's library." (Elixir of Immortality): the source goes into
        #: its own owner's library with the graveyard, and each affected library is shuffled once (RULE 701.24a).
        self.with_source = with_source
        self.target_spec = TargetSpec(kind=target_kind) if target_kind else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.target_spec is not None:
            # RULE 115/608.2b: the player is announced and revalidated by the stack.
            player = targets[0] if targets else None
        elif self.owner_of_source and self.source is not None:
            player = context.state.player_by_id(self.source.owner_id)
        else:
            player = _controller_of(self.source, context)
        if player is None:
            return
        # RULE 400.7/603.2: use the shared zone-exit path so graveyard
        # permissions expire and leave-graveyard events see each real move.
        # A commander's RULE 903.9 choice can suspend this list; do not
        # overwrite it by moving a second commander before it is answered.
        # RULE 603.2c: all cards leave in one instruction, including when a
        # commander's choice pauses it. The finalizer survives state cloning.
        owns_hold = not context.state._batch_hold
        if owns_hold:
            context.state.hold_batches()
        moved = list(player.graveyard)
        source = self.source
        if self.with_source and source is not None and source.zone in (Zone.BATTLEFIELD, Zone.STACK):
            moved.insert(0, source)  # RULE 400.7: only a source still in play is the object that activated
        effects = [ReturnToLibraryEffect(target=obj, target_kind=None, source=self.source) for obj in moved]
        if self.with_source and source in moved and source.owner_id != player.id:
            effects.append(FinishGraveyardShuffleEffect(source.owner_id, False, source=self.source))
        effects.append(FinishGraveyardShuffleEffect(player.id, owns_hold, source=self.source))
        _apply_effects_partitioned(effects, context, None, None, source=self.source)


class ShuffleTargetGraveyardCardsIntoLibraryEffect(GameEffect):
    """"Target player shuffles up to three target cards from their graveyard
    into their library." (Quandrix Command's fourth mode) — RULE 701.20 over
    a chosen subset rather than the whole graveyard.

    The picks are the spell's controller's to make (RULE 601.2c), out of the
    *targeted* player's graveyard, and each returns to that player's own
    library (RULE 404 "their"). Modeled as a resolve-time
    `_request_choose_objects` (action ``graveyard_to_library``) rather than
    separate card `TargetSpec`s — an accepted RULE 115 precision loss in line
    with this module's norms. The library is shuffled once after the last pick
    (RULE 701.24a).

    PAR-292 M27: ``count_max=None`` is "any number of target cards" (Loaming
    Shaman) and ``own=True`` the untargeted "you shuffle up to N cards from
    your graveyard into your library" (Stream of Thought): the controller is
    both chooser and owner, with no RULE 115 player target.
    """

    #: Quandrix Command's own "up to three".
    DEFAULT_CARD_CAP = 3

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        count_max: Optional[int] = DEFAULT_CARD_CAP,
        own: bool = False,
    ) -> None:
        super().__init__(source)
        self.count_max = None if count_max is None else int(count_max)
        self.own = bool(own)
        self.target_spec = None if self.own else TargetSpec(kind="player")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        chooser = _controller_of(self.source, context)
        target_player = chooser if self.own else ((targets[0] if targets else None) or getattr(self, "target", None))
        if target_player is None or chooser is None:
            return
        pool = list(target_player.graveyard)
        if not pool:
            return
        count = len(pool) if self.count_max is None else self.count_max
        context.engine._request_choose_objects(
            chooser,
            pool,
            "graveyard_to_library",
            count=count,
            optional=True,
            prompt=("Beliebig viele Karten" if self.count_max is None else f"Bis zu {count} Karten")
            + " aus dem Friedhof in die Bibliothek mischen",
            source=self.source,
            then_specs=[{"type": "shuffle", "params": {"player_id": target_player.id}}],
        )


class NoMaxHandSizeRestOfGameEffect(GameEffect):
    """"You have no maximum hand size for the rest of the game." (Spirit
    Water Revival) — a resolve-time grant, so it lives as a player-id flag
    on `GameState.no_max_hand_size_player_ids` (consulted by `continuous.
    has_no_maximum_hand_size`) rather than a battlefield-static
    `no_max_hand_size` layer. Never expires (rest of the game) and is RULE
    400.7-safe (keyed by the player, not an object)."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.state.no_max_hand_size_player_ids.add(player.id)
            # RULE 613.7: stamp it so a later "maximum hand size is N" can
            # override it (`continuous._hand_size_setting`).
            context.state.no_max_hand_size_stamps[player.id] = context.state.next_timestamp()


class LoseOwnReplacementEffect(GameEffect):
    """"Until end of turn, ~ loses "<replacement ability>"." (Glittering Lion/Lynx's "prevent all
    damage that would be dealt to this creature") — RULE 613.1f layer-6 ability removal, scoped to
    the one named replacement of the source. The matching `ReplacementEffect`s (by the registered
    ``spec_type`` the binder stamped) are switched off by ``suppressed`` and switched back on in
    the cleanup step with the other "until end of turn" effects (RULE 514.2). Keeping the flag on
    the effect object makes it vanish with the permanent (RULE 400.7: a new object rebinds)."""

    def __init__(self, replacement: str, source: Any = None) -> None:
        super().__init__(source)
        self.replacement = replacement

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        for effect in self.source.replacement_effects:
            if getattr(effect, "spec_type", None) == self.replacement:
                effect.suppressed = True


class GraveyardToLibraryBottomRandomEffect(GameEffect):
    """"Up to one target player puts all the cards from their graveyard on
    the bottom of their library in a random order." (Endurance-shaped) —
    RULE 701.20-adjacent; unlike a plain `shuffle_library` call (which
    randomizes the *whole* library), this only randomizes the moved batch's
    own relative order among themselves before appending it to the bottom,
    leaving the existing library order above them untouched.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "player",
        optional: bool = True,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind, optional=optional)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = (targets[0] if targets else None) or self.target
        if player is None:
            return
        moved = list(player.graveyard)
        if not moved:
            return
        random.shuffle(moved)
        for obj in moved:
            player.remove_from_zone(obj, Zone.GRAVEYARD)
        for obj in moved:
            player.library.insert(0, obj)
            obj.zone = Zone.LIBRARY


class TopUpPlayerCounterToThresholdEffect(GameEffect):
    """"If target player has fewer than N [kind] counters, they get a
    number of [kind] counters equal to the difference." (Vraska,
    Betrayal's Sting's -9) — a threshold top-up rather than a flat amount;
    a player already at or past the threshold gets none.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "player",
        kind: str = "poison",
        threshold: int = 9,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.kind = kind
        self.threshold = threshold
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = (targets[0] if targets else None) or self.target
        if player is None:
            return
        current = getattr(player, self.kind, None)
        if current is None:
            current = player.counters.get(self.kind, 0)
        diff = self.threshold - int(current or 0)
        if diff > 0:
            context.add_player_counters(player, diff, self.kind, source=self.source)


class TransformNamedTokensEffect(GameEffect):
    """"Transform all Incubator tokens you control." (Glissa, Herald of
    Predation) — applies the same permanent creature-animation every
    Incubator token's own "{2}: Transform this token" ability does
    (`type_change`'s existing power/toughness-animation static, granted
    at ``duration="rest_of_game"``) to every matching token at once, for
    free, rather than one at a time through its own activated ability.
    An already-transformed (already-creature) token is skipped — nothing
    left to transform.
    """

    def __init__(
        self,
        token_name: str = "Incubator",
        add_types: Optional[list[str]] = None,
        add_subtypes: Optional[list[str]] = None,
        power: int = 0,
        toughness: int = 0,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.token_name = token_name
        self.add_types = list(add_types or ["creature"])
        self.add_subtypes = list(add_subtypes or [])
        self.power = power
        self.toughness = toughness

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller_id = getattr(self.source, "controller_id", None)
        if controller_id is None:
            return
        for obj in list(context.state.battlefield):
            if not (
                obj.controller_id == controller_id
                and obj.card.is_token
                and obj.card.name == self.token_name
                and not obj.is_creature
            ):
                continue
            GrantUntilEffect(
                static={
                    "type": "type_change",
                    "params": {
                        "add_types": self.add_types, "add_subtypes": self.add_subtypes,
                        "power": self.power, "toughness": self.toughness,
                    },
                },
                duration="rest_of_game",
                target_kind=None,
                source=obj,
            ).apply(context)


class EachOpponentCounterOwnCreatureEffect(GameEffect):
    """"Each opponent blights N. (They each put N -1/-1 counters on a
    creature they control.)" (High Perfect Morcant) — RULE 122's per-
    opponent fan-out: each opponent independently puts the counters on a
    creature they control. **Documented simplification**: auto-picked (the
    first creature found) rather than routed through a real per-opponent
    chooser — the same "not worth a chooser for a single pick" convention
    `SacrificeEffect.greatest_power` already uses; an opponent with no
    creature simply gets nothing.
    """

    def __init__(
        self, amount: int = 1, kind: str = "-1/-1", source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.amount = amount
        self.kind = kind

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller_id = getattr(self.source, "controller_id", None)
        for player in context.state.living_players():
            if player.id == controller_id:
                continue
            creatures = [o for o in context.state.permanents_controlled_by(player.id) if o.is_creature]
            if creatures:
                context.add_counters(creatures[0], self.amount, self.kind, source=self.source)


class DamageThenInvestigateIfExcessEffect(GameEffect):
    """"~ deals twice X damage to target creature. If excess damage was
    dealt to that creature this way, investigate." (Torch the Witness) —
    RULE 120.9's "excess damage" (more than needed to be lethal): the
    dealt amount compared against the target's toughness net of damage
    already marked, read *before* this damage lands — a single atomic
    effect since the check needs that pre-damage snapshot, not the
    post-damage `GameObject.damage_marked` total (which could already
    include unrelated damage from earlier this turn).
    """

    def __init__(
        self, target: Any = None, source: Optional["GameObject"] = None, target_kind: str = "creature",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        x_paid = getattr(self.source, "x_paid", 0) or 0
        amount = x_paid * 2
        if self._excess_dealt(context, target, amount) > 0:
            player = _controller_of(self.source, context)
            if player is not None:
                from ...services.token_database import default_token_database

                clue = default_token_database().get_token("Clue")
                if clue is not None:
                    context.create_token(player.id, clue, 1)

    def _excess_dealt(self, context: GameContext, target: Any, amount: int) -> int:
        before = context.excess_damage_this_way
        context.deal_damage(target, amount, self.source)
        return context.excess_damage_this_way - before



class CantBeCounteredThisTurnEffect(GameEffect):
    """"Spells you control can't be countered this turn." (Veil of Summer) / "Creature
    spells you cast this turn can't be countered." (Domri, Anarch of Bolas) / "The next
    spell you cast this turn can't be countered." (Mistrise Village) — records an
    `UncounterableGrant`, which `RulesEngine._is_cant_be_countered` reads. A continuous
    effect, not a trigger: it also covers a spell already on the stack."""

    def __init__(
        self,
        card_types: Optional[list[str]] = None,
        next_only: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.card_types = card_types
        self.next_only = next_only

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine._grant_uncounterable(player, self.card_types, self.next_only)


class ExileHandEffect(GameEffect):
    """"Exile all the cards from your hand." — an untargeted, hidden-zone
    mass move (a hand's contents are never legal RULE 115 targets), the
    exact sibling of `ExileLibraryEffect`. The "…, then draw that many
    cards" tail (Invasion of Kaldheim) is a `bind` over ``resource:
    hand_size`` around this + a `draw` (ENG-37 B7 retired the fused
    `exile_hand_then_draw_that_many` type).

    **Documented simplification** (carried over from the fused class): the
    trailing "until the end of your next turn, you may play cards exiled
    this way" isn't modeled — no primitive grants a *set* of specific
    exiled cards a multi-turn play window the way `ImpulsiveDrawEffect`
    does for a *library* exile; the cards are simply gone.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        for card in list(player.hand):
            context.exile(card)


class ExileTopFromEachPlayerCastFreeEffect(GameEffect):
    """"Exile the top card of each player's library, then you may cast any
    number of spells from among those cards without paying their mana
    costs." (Etali, Primal Storm) — reuses `RulesEngine.grant_free_cast_
    window_from_exile` (Rebound/Beseech the Mirror's own "cast from exile
    free" window) per exiled *nonland* card, one per player, all opened
    for *this* effect's own controller (RAW: "**you** may cast any number
    of spells from among those cards" — not each card's owner) rather
    than the method's own default of the card's ``controller_id``, so a
    control reassignment happens first. A land card is still exiled
    unconditionally (that part of the ability has no filter), but never
    gets a free-cast window — Scryfall's own ruling is explicit that "any
    cards not cast, including land cards, remain in exile," and since this
    ability only ever offers to *cast* what it finds (never "play"), a
    land here must not become playable either; `grant_free_cast_window_
    from_exile`'s permission is generic enough to also satisfy
    `GameEngine.can_play_land` (it backs cards like Ragavan/Light Up the
    Stage that *do* let a found land be played), so leaving lands
    unfiltered here would have wrongly let Etali play them.

    ``until_nonland`` (Etali, Primal Conqueror's ETB trigger — "each
    player exiles cards from the top of their library until they exile a
    nonland card") widens the per-player dig from a fixed single card to
    `RulesEngine._exile_top_until`'s existing "keep exiling past lands
    until a nonland hit, or the library empties" shape — the same
    primitive cascade/discover already use. Every card exiled along the
    way (lands included) stays in exile; only the nonland hit, if any,
    opens a free-cast window.
    """

    def __init__(self, source: Optional["GameObject"] = None, until_nonland: bool = False) -> None:
        super().__init__(source)
        self.until_nonland = bool(until_nonland)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        for p in context.state.living_players():
            if self.until_nonland:
                card, _exiled = context.engine._exile_top_until(p, {}, exclude_lands=True)
            else:
                if not p.library:
                    continue
                card = p.library[-1]
                context.exile(card)
            if card is None or card.card.is_land:
                continue
            card.controller_id = player.id
            context.engine.grant_free_cast_window_from_exile(card, ignore_timing=True)


class LookTopCastFreeEffect(GameEffect):
    """"Look at the top N cards of your library. You may cast a `<kind>` spell with mana value
    less than or equal to `<source>`'s power from among them without paying its mana cost. Put
    the rest on the bottom of your library in a random order." (Velomachus Lorehold)

    The cast goes through the ordinary RULE 608.2g
    resolution-play path (`RulesEngine._request_resolution_play`, the cascade route), which keeps
    targets, modes and additional costs; every card that is not cast then goes to the bottom
    (``bottom_remaining``). Cards stay in the library until cast or reordered. ``criteria`` is a
    `card_query` dict; ``max_mana_value_from="source_power"`` bounds mana value by the
    source's current power (inclusive); ``max_mana_value`` (+ ``mana_value_below`` for "less than") is the
    general printed cap, an int or an `effect_amounts` operand (PAR-292 M19: the parser's `look_top_cast_free` rows).
    """

    def __init__(
        self, count: "int | dict[str, Any]" = 7, criteria: Optional[dict[str, Any]] = None,
        max_mana_value_from: Optional[str] = None, source: Optional["GameObject"] = None,
        prompt: Optional[str] = None, max_mana_value: "int | dict[str, Any] | None" = None,
        mana_value_below: bool = False,
    ) -> None:
        super().__init__(source)
        #: The pending choice's German prompt; the default names Velomachus's instant/sorcery restriction.
        self.prompt = prompt
        #: An int, or an `effect_amounts` operand measured as this resolves ("the top X cards, where X is ...": the
        #: parser binds it through a `bind`, which hands this effect the measured int).
        #: (a ``"$n"`` sentinel survives only on the unbound copy `target_specs` builds to enumerate targets).
        self.count = count if isinstance(count, (dict, str)) and not str(count).isdigit() else int(count)
        self.criteria = dict(criteria) if criteria else None
        self.max_mana_value_from = max_mana_value_from
        #: PAR-292 M19: the printed mana-value cap ("with mana value 3 or less", "... less than or equal to the greatest
        #: power among attacking creatures you control", "... less than X"): an int or an `effect_amounts` operand.
        #: ``mana_value_below`` makes the bound strict ("less than").
        self.max_mana_value = max_mana_value
        self.mana_value_below = bool(mana_value_below)

    def _mana_value_limit(self, context: GameContext) -> Optional[int]:
        """The largest mana value a card may have to be cast (inclusive), ``None`` when unbounded."""
        if self.max_mana_value_from == "source_power":
            return max(0, int(getattr(self.source, "power", 0) or 0))
        if self.max_mana_value is None:
            return None
        bound = int(self._measured(self.max_mana_value, context))
        return bound - 1 if self.mana_value_below else bound

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...models.cards import card_query
        from ...models.game.events import EventType, GameEvent
        from ...models.game.game_object import Zone

        player = _controller_of(self.source, context)
        if player is None:
            return
        count = max(0, int(self._measured(self.count, context, targets)))
        looked = list(reversed(player.library[-count:])) if count > 0 else []
        if not looked:
            return
        limit = self._mana_value_limit(context)
        candidates = [
            o for o in looked
            # RULE 305.1: a land card is played, never cast; "cast a spell" cannot pick it.
            if not o.card.is_land and card_query.matches(o.card, self.criteria)
            and (limit is None or o.mana_value <= limit)
        ]
        rest_ids = [o.instance_id for o in looked]
        if not candidates:
            context.engine._bottom_remaining(player, rest_ids, zone="library")
            return
        context.engine._request_resolution_play(
            player, candidates, only_spells=True, zone="library",
            # `play_resolution_card` demands a *strictly* lesser value, so "<= limit" is "< limit + 1".
            max_mana_value=None if limit is None else limit + 1,
            bottom_remaining=rest_ids,
        )
        choice = context.state.pending_choice
        if choice is not None and choice.get("kind") == "play_during_resolution":
            choice["prompt"] = self.prompt or (
                "Instant oder Sorcery kostenlos wirken?" if self.criteria else "Zauber kostenlos wirken?")


class GrantDieToExileThisTurnEffect(GameEffect):
    """"If that creature would die this turn, exile it instead." (Lava
    Coil/Smite the Deathless/Torch the Tower-shaped) — the resolve-time,
    single-target, single-turn sibling of `ReplacementRegistry`'s standing
    ``"die_to_exile"`` (a *permanent*'s own printed ability, scoped by
    ``subject`` off ``effect.source``). This instead appends a fresh
    `ReplacementEffect` straight onto the target's own `GameObject.
    replacement_effects` — the same "just add to the list" idiom a bind-
    on-load ability normally arrives by — with the turn number baked into
    its condition at grant time so it expires on its own once the turn
    moves on, no `GameState.floating_statics`/duration-sweep machinery
    needed for a grant this narrow.
    """

    def __init__(
        self, target: Any = None, source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None, previous_subject: bool = False,
        damaged_this_way: bool = False, creature_only: bool = False,
    ) -> None:
        super().__init__(source)
        self.target = target
        #: PAR-128: "…**If it's a creature**, it can't be regenerated this turn, and if it
        #: would die this turn, exile it instead." (Carbonize) — the hit set narrowed to
        #: creatures; a planeswalker or battle the damage also hit isn't armed.
        self.creature_only = bool(creature_only)
        #: "~ deals N damage to target creature. **If that creature would
        #: die this turn, exile it instead.**" (PAR-40 — Magma Spray / Feed
        #: the Flames / Bleed Dry) — the trailing sentence has no RULE 115
        #: target of its own; it arms the replacement on whatever creature
        #: the *preceding* clause targeted (`GameContext.previous_targets`),
        #: the same shape `PumpEffect.previous_subject` uses. No
        #: `target_spec` in that mode, so `RulesEngine._trigger_target_specs`
        #: doesn't open a spurious RULE 115 choice for it.
        self.previous_subject = bool(previous_subject)
        #: MEC-81: "~ deals N damage to **each creature**. **If a creature
        #: dealt damage this way would die this turn, exile it instead.**"
        #: (Anger of the Gods / Crush the Weak / Serpentine Spike / Demonfire).
        #: Mass and multi-target damage never populate `previous_targets` with
        #: the hit set, so this arm reads `GameContext.damaged_this_way` —
        #: every permanent an earlier `deal_damage` clause of this same
        #: resolution actually hit — and arms the replacement on exactly that
        #: set. Supersedes `previous_subject` whenever the "before" clause
        #: dealt damage (it's the same set for a single target, and correct
        #: for the mass case where `previous_subject` armed on nobody).
        self.damaged_this_way = bool(damaged_this_way)
        self.target_spec = (
            TargetSpec(kind=target_kind)
            if target_kind is not None
            and not self.previous_subject
            and not self.damaged_this_way
            else None
        )

    def _arm(self, target: Any, context: GameContext) -> None:
        armed_turn = context.state.internal_turn.number
        target_id = target.instance_id

        def _condition(e: GameEvent, c: GameContext, turn=armed_turn, tid=target_id) -> bool:
            return c.state.internal_turn.number == turn and e.get("target_id") == tid

        def _replace(e: GameEvent, c: GameContext) -> Optional[GameEvent]:
            obj = c.state.find_object(e.get("target_id"))
            if obj is not None:
                c.engine.exile(obj)
            return None

        target.replacement_effects.append(
            ReplacementEffect(
                event_type=EventType.WOULD_DIE,
                replacement_fn=_replace,
                condition=_condition,
                description="exile instead of dying this turn",
            )
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.damaged_this_way:  # MEC-81 — the actual hit set
            for hit in list(getattr(context, "damaged_this_way", [])):
                if hasattr(hit, "instance_id") and (
                    not self.creature_only or getattr(hit, "is_creature", False)
                ):
                    self._arm(hit, context)
            return
        if self.previous_subject:
            for prev in list(context.previous_targets):
                if hasattr(prev, "instance_id"):
                    self._arm(prev, context)
            return
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        self._arm(target, context)


class TriggerDoublerEffect(GameEffect):
    """"If `<cause>` causes a triggered ability of a permanent you control to
    trigger, that ability triggers an additional time." / "If a triggered ability
    of `<subject>` triggers, …" (RULE 603.2d — Roaming Throne, Panharmonicon,
    Elesh Norn, Teysa Karlov, Delney …) — a continuous marker like
    `TopLibraryPermissionEffect`/`CantBeCounteredEffect`: no layer behaviour of
    its own (``apply()`` is a no-op), just something `game/rules/triggers_mixin.py`'s
    `_collect_triggers` scans (`continuous.trigger_doubler_bonus`) when deciding how
    many times to place a permanent's triggered ability on the stack.

    Two independent, optional halves (PAR-122 — they replaced seven flat flags,
    one per printed variation):

    ``cause`` is a trigger-shaped dict — the same ``event`` / ``condition`` /
    ``filter`` / ``phase_relation`` / ``spell_filter`` keys an `AbilitySpec.trigger`
    carries — answered by the binder's own `_trigger_condition` predicate against the
    firing event, so "a creature you control attacking" means exactly what "whenever
    a creature you control attacks" means. Absent = any cause.

    ``subject`` scopes the *doubled* permanent: ``filter`` (a
    `combat.matches_object_filter` dict — a creature type, a power bound, "of the
    chosen type" via ``subtype_from_source``, "you control but don't own"),
    ``other`` ("another": not this doubler itself) and ``attached`` ("equipped
    creature"). Absent = any permanent its controller controls.

    ``active_if`` is a RULE 613.6 "as long as …" gate on the whole doubler.

    ``subject`` may also name what isn't a battlefield permanent: ``spell`` (a spell's
    own cast triggers — cascade, storm — while it is on the stack) and ``emblem`` (an
    emblem's triggers, RULE 114.4), each as one side of an ``any_of`` compound.

    ``attached`` (``affects="attached_permanent"``): the doubler is an ability the Equipment/
    Aura *grants* ("equipped creature has \"if … triggers an additional time\""), so it is
    held — its "this creature", its controller — by the permanent it is attached to.

    ``tap_cost`` (``{"filter": …}``, The Fish Brewer): the doubling is paid for — "tap any
    number of `<filter>` you control … triggers an additional time for each tapped this way".
    The number is the controller's choice, made when the trigger is put on the stack
    (`RulesEngine._place_triggers`), so it never counts as a free extra copy.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        cause: Optional[dict[str, Any]] = None,
        subject: Optional[dict[str, Any]] = None,
        active_if: Optional[dict[str, Any]] = None,
        attached: bool = False,
        tap_cost: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.cause = dict(cause) if cause else None
        self.subject = dict(subject) if subject else None
        self.active_if = dict(active_if) if active_if else None
        self.attached = attached
        self.tap_cost = dict(tap_cost) if tap_cost else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None


class GrantFlashUntilEndOfTurnEffect(GameEffect):
    """"You may cast spells this turn as though they had flash." (Borne
    Upon a Wind-shaped) — stamps `GameState.temp_flash_until_turn` for the
    effect's controller, consulted by `GameEngine.can_cast`'s sorcery-speed
    timing gate; naturally expires once the turn number advances, no
    cleanup-step bookkeeping needed (unlike the `temp_*` `GameObject`
    fields `_step_cleanup` clears).

    ``card_types`` (PAR-124, Complete the Circuit's "cast **sorcery**
    spells this turn as though they had flash") narrows the grant to a
    printed type word, stamped onto the sibling `GameState.
    temp_flash_until_turn_types` field instead — kept apart from the
    unrestricted grant above so a type-scoped instance is never mistaken
    for a blanket one.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        card_types: Optional[list[str]] = None,
        next_only: bool = False,
        entry_counters: Optional[dict[str, int]] = None,
        cant_be_countered: bool = False,
        of_chosen_type: bool = False,
        spell_filter: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.next_only = next_only
        self.of_chosen_type = bool(of_chosen_type)
        self.spell_filter = dict(spell_filter or {})
        self.entry_counters = dict(entry_counters or {})
        self.cant_be_countered = bool(cant_be_countered)
        self.card_types = list(card_types) if card_types else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        turn = context.state.internal_turn.number
        if self.next_only or self.spell_filter:
            object_filter = dict(self.spell_filter)
            if self.of_chosen_type:
                visit = context.resolving_source_incarnation
                if self.source is not None and (visit is None or self.source.zone_incarnation == visit):
                    chosen = self.source.chosen_type
                else:
                    chosen = (context.trigger_event or {}).get('source_chosen_type')
                if not chosen:
                    return
                object_filter = {'subtype': chosen}
            context.state.next_spell_flash_grants.append({
                'player_id': player.id, 'turn': turn, 'card_types': self.card_types or [],
                'entry_counters': dict(self.entry_counters), 'cant_be_countered': self.cant_be_countered,
                'object_filter': object_filter, 'next_only': self.next_only})
            return
        if self.card_types:
            context.state.temp_flash_until_turn_types[player.id] = (turn, tuple(self.card_types))
        else:
            context.state.temp_flash_until_turn[player.id] = turn


class ExileControllerSearchesBasicLandEffect(GameEffect):
    """"Exile target creature you don't control. For each creature exiled
    this way, its controller searches their library for a basic land
    card. Those players put those cards onto the battlefield tapped, then
    shuffle." (Winds of Abandon, single-target cast — Overload's "each
    opponent" rewrite isn't modeled, see the catalogue entry) — the search
    is offered to the *exiled creature's own controller*, not the caster,
    the same "read the target's last-known controller off the object after
    the zone change" resolution `create_token` with ``creators="previous_
    target_controller"`` uses.
    The search destination, optionality and reveal flag also support
    70,000 Light-Years from Home's optional revealed basic land into hand.
    Defaults preserve Winds of Abandon's tapped battlefield destination.
    ``target_kind="creature"`` (broader than "you don't control" — no
    target kind carries an ownership exclusion yet) is a documented
    simplification, mirroring `ExileControllerSearchesBasicLandEffect`'s
    siblings elsewhere in this file.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "creature",
        destination: str = "battlefield_tapped",
        optional: bool = False,
        reveal: bool = False,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)
        self.destination = destination
        self.optional = optional
        self.reveal = reveal

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        controller_id = getattr(target, "controller_id", None)
        context.exile(target)
        if controller_id is None:
            return
        try:
            player = context.state.player_by_id(controller_id)
        except (KeyError, ValueError):
            return
        if self.optional:
            # RULE 701.23g: declining the search also skips its shuffle.
            # Capture the last controller before exile; ownership may differ.
            context.engine.open_choice({
                "kind": "exile_controller_search", "player_id": player.id,
                "destination": self.destination, "reveal": self.reveal,
                "prompt": "Nach einem Standardland suchen?",
                "options": [{"id": "search", "label": "Suchen"},
                            {"id": "decline", "label": "Nicht suchen"}],
            })
            return
        context._request_search(
            player, {"basic": True}, self.destination, 1, self.optional,
            reveal=self.reveal,
        )


@choice("exile_controller_search", rule="701.23g")
def _resume_exile_controller_search(rules, payload, answer):
    if str(answer) != "search":
        return
    rules._request_search(
        rules.state.player_by_id(payload["player_id"]), {"basic": True},
        payload["destination"], 1, True, reveal=payload["reveal"],
    )


class DestroyControllerMaySearchBasicLandEffect(GameEffect):
    """"Destroy target artifact, enchantment, or nonbasic land an opponent
    controls. That player may search their library for a land card with a
    basic land type, put it onto the battlefield, then shuffle." (Boseiju,
    Who Endures's Channel ability) — `ExileControllerSearchesBasicLandEffect`'s
    destroy-shaped sibling: destroy (so RULE 616 indestructible/regeneration
    still applies, unlike exile) rather than exile, the search is *optional*
    and untapped rather than Winds of Abandon's mandatory tapped one, and
    "a land card with a basic land type" (any land carrying a basic land
    type, not only a true basic) is `_request_search`'s own criteria dict.
    ``target_kind`` drops the "an opponent controls" restriction — no target
    kind carries an ownership exclusion yet, the same documented
    simplification `ExileControllerSearchesBasicLandEffect` uses.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "artifact_enchantment_or_nonbasic_land",
        can_be_regenerated: bool = True,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.can_be_regenerated = can_be_regenerated
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        controller_id = getattr(target, "controller_id", None)
        context.destroy(target, can_be_regenerated=self.can_be_regenerated)
        if controller_id is None:
            return
        try:
            player = context.state.player_by_id(controller_id)
        except (KeyError, ValueError):
            return
        context._request_search(
            # "a land card with a basic land type" — `card_query`'s "basic"
            # criterion (RULE 205.4h supertype) rather than a stricter
            # basic-land-*type* check; the two coincide for every real card
            # in this cache, the same simplification precedent Winds of
            # Abandon's own basic-land search uses.
            player, {"basic": True}, "battlefield", 1, True,
        )


class TargetPlayerCounterEachCreatureEffect(GameEffect):
    """"Target player puts a `<kind>` counter on each creature they control."
    (Shadrix Silverquill's third mode, PAR-60.) A real RULE 115 player
    target whose creatures — not this ability's controller's — get the
    counters: "one shared player target, mass-counter body". (The
    Sign-in-Blood-shaped "target player draws N and loses M" sibling this
    used to cite is now an ENG-37 B4 `seq` of `draw` + `lose_life`
    (``previous_subject``), not a fused type.)
    """

    def __init__(
        self, amount: int = 1, kind: str = "+1/+1", target: Any = None,
        source: Optional["GameObject"] = None, target_kind: str = "player",
    ) -> None:
        super().__init__(source)
        self.amount = int(amount)
        self.kind = kind
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = (targets[0] if targets else None) or self.target
        if player is None:
            return
        for obj in list(context.state.permanents_controlled_by(player.id)):
            if obj.is_creature:
                context.add_counters(obj, self.amount, self.kind, source=self.source)
        context.recompute()


class EachPlayerExileFromGraveyardThenCountersEffect(GameEffect):
    """"Whenever Augusta attacks, each player exiles a card from their
    graveyard. When one or more nonland cards are exiled this way, put that
    many +1/+1 counters on target attacking creature." (Augusta, Order
    Returned, PAR-60.)

    A single atomic effect over one shared RULE 115 target (``creature`` +
    ``{"attacking": True}``), the same "two targeting effects would
    double-prompt" reason `CounterUntapGrantKeywordEffect` is one effect.
    Documented simplification: "each player exiles a card **of their
    choice**" is modeled as auto-exiling each player's oldest graveyard card
    — the interactive per-player pick would need the `SacrificeEffect.
    _sacrifice_each_in_order` deferred-choice chain threaded through the
    counter payoff, disproportionate for one card; the payoff (growth
    scaled by how many nonland cards were dredged up) is preserved.
    """

    def __init__(
        self, target: Any = None, source: Optional["GameObject"] = None,
        target_kind: str = "creature",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(
            kind=target_kind, creature_filter={"attacking": True},
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        nonland = 0
        for player in context.state.players:
            if not player.graveyard:
                continue
            card_obj = player.graveyard[0]  # oldest — see class docstring
            was_land = bool(getattr(card_obj, "is_land", False))
            context.exile(card_obj)
            if not was_land:
                nonland += 1
        if nonland > 0 and target is not None:
            context.add_counters(target, nonland, "+1/+1", source=self.source)
            context.recompute()


class PeekTopLandBattlefieldTappedEffect(GameEffect):
    """"Look at the top card of your library. If it's a land card, you may
    put it onto the battlefield tapped." (Explorer's Scope) — an "impulse
    peek", distinct from Sword of the Animist's own unconditional library
    *search* for a basic land.

    Bug report, 2026-09-04: the actual interactive "you may", plus the
    library-removal `_put_searched_card` needs before it moves anything
    onto the battlefield (omitting it used to leave the same `GameObject`
    sitting in both the library and the battlefield at once — a later draw
    would then hand that same still-in-library object into hand too), both
    live in `RulesEngine.peek_top_land_battlefield_tapped`/`resolve_peek_
    top_land_choice` now — this just opens that choice.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine.peek_top_land_battlefield_tapped(player, source=self.source)


class PeekTopLandOrHandEffect(GameEffect):
    """Look at the top card; optionally put a land from it onto the
    battlefield tapped, otherwise put that card into hand (Risen Reef).

    With ``reveal_then`` it is instead "look at the top card; you may reveal it if it's a land card" (Fisher's
    Talent): only a land can be revealed, and the given effect specs run if it was."""

    def __init__(
        self, reveal_then: Optional[list[dict[str, Any]]] = None, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.reveal_then = [dict(spec) for spec in reveal_then] if reveal_then is not None else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        if self.reveal_then is not None:
            context.engine.peek_top_land_battlefield_tapped(
                player, source=self.source, reveal_then=self.reveal_then,
            )
            return
        context.engine.peek_top_land_battlefield_tapped(
            player, source=self.source, otherwise_hand=True,
        )


class ReturnCreaturesByPowerParityEffect(GameEffect):
    """"Return each creature with power of the chosen quality to its owner's
    hand. (Zero is even.)" (Zimone's Hypothesis, PAR-60.)

    Untargeted mass bounce filtered by power parity — ``parity`` is fixed at
    "odd"/"even" (the caller's "choose odd or even" is a `modes` choice of
    two of these). RULE 107.3 — power can be negative; Python's ``%`` on a
    negative int already yields the mathematically-correct 0/1 here.
    """

    def __init__(self, parity: str = "even", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.parity = "odd" if str(parity).lower() == "odd" else "even"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        want_odd = self.parity == "odd"
        for obj in list(context.state.battlefield):
            if not obj.is_creature:
                continue
            if (int(obj.power or 0) % 2 == 1) == want_odd:
                context.return_to_hand(obj)



class BecomeCopyOfImprintedUntilEndOfTurnEffect(GameEffect):
    """"Until end of turn, ~ becomes a copy of the exiled card, except it's a Vehicle artifact in addition to its other types."
    (Dermotaxi) — the Imprint payoff: this permanent copies the card it exiled (`GameObject.linked_exile_id`, RULE 707.2) until
    cleanup restores it (`RulesEngine.become_copy_until_end_of_turn`, RULE 514.2). Nothing happens without an imprinted card."""

    def __init__(self, add_types: Optional[list[str]] = None, add_subtypes: Optional[list[str]] = None,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.add_types = list(add_types or [])
        self.add_subtypes = list(add_subtypes or [])

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        from ..linked_exile import remembered_card
        imprinted = remembered_card(context.state, source, context)
        if source is None or imprinted is None or imprinted is source:
            return
        context.become_copy_until_end_of_turn(source, imprinted, self.add_types or None, self.add_subtypes or None)


class TransferExiledWithToCreatedEffect(GameEffect):
    """Hand the cards this source exiled (`GameObject.exiled_with_ids`, RULE 607.2a) to the token(s) the earlier clause of this
    resolution created, so *their* "return all cards exiled with ~" leaves-the-battlefield ability finds them (Mechtitan Core's
    Mechtitan: "return all cards exiled with this Vehicle except this card")."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None:
            return
        incarnation = context.resolving_source_incarnation
        if incarnation is None:
            incarnation = source.zone_incarnation
        visits = list(context.state.linked_exile_visits.get((source.instance_id, incarnation), []))
        for token in list(getattr(context, "created_objects", None) or []):
            context.state.linked_exile_visits[(token.instance_id, token.zone_incarnation)] = list(visits)
            token.exiled_with_ids = [instance_id for instance_id, _ in visits]


class ExileSelfWithCountersEffect(GameEffect):
    """"Exile ~ with three time counters on it." (Suspended Sentence — a resolving instant/sorcery exiles *itself* instead of going to the
    graveyard, `RulesEngine._resolve_spell_post`'s "an effect already moved it" branch honouring it.) With its printed Suspend, the
    time counters then run the card's own suspend upkeep trigger (RULE 702.62a)."""

    def __init__(self, kind: str = "time", count: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.kind = str(kind)
        self.count = max(0, int(count))

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None:
            return
        context.exile(source)
        if source.zone == Zone.EXILE:
            source.add_counters(self.kind, self.count)


class ReturnNamedExiledCardEffect(GameEffect):
    """"Return an exiled card named X to the battlefield under its owner's control." (Sengir Nosferatu's Bat token)

    RULE 201.5: ``name`` is the creating card's printed name, a fixed string carried by the token's own ability, so it
    stays right after the creating card changed zones. RULE 201.2: the name must match exactly. Nothing is targeted
    (the official ruling: the card is chosen on resolution); the pool is every *face-up* card in any player's exile
    zone with that name (a face-down exiled card has no name, RULE 406.3), and it need not be the card that made the
    token. A tied pool is a controller choice; the card enters under its owner's control (RULE 110.2)."""

    def __init__(self, name: str = "", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.name = str(name or "").strip().lower()

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...models.cards import card_query

        player = _controller_of(self.source, context)
        if player is None or not self.name:
            return
        candidates = [
            o for owner in context.state.players for o in owner.exile
            if not o.is_token and not o.face_down_in_exile and card_query.name_matches(o.name, self.name)
        ]
        if not candidates:
            return
        context.engine._request_choose_objects(
            player, candidates, "return_from_exile_to_owner", count=1, optional=False,
            prompt="Exilierte Karte ins Spiel bringen", source=self.source,
        )


register(globals())
