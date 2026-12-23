"""Spells and abilities on the stack: counters, copies, wards, and casting restrictions."""
from __future__ import annotations

from ...models.game.game_object import Zone
from .core import GameEffect, _apply_effects_partitioned
from .. import continuations
from ...parser.oracle import target_frames as tf
from ..targeting import SPELL_FILTER_EXTRA_KEYS, stack_source_matches
from ._runtime import install, register

install(globals())

#: Where a countered spell goes instead of its owner's graveyard (PAR-175 M4).
COUNTER_DESTINATIONS: frozenset[str] = frozenset({"exile", "hand", "library_top"})


class CounterSpellEffect(GameEffect):
    """Counter a target spell on the stack (RULE 701.5).

    ``noncreature``/``card_types``/``mana_value`` narrow *which* spells are
    legal targets in the first place (RULE 601.2c/115 — "counter target
    noncreature spell", "… target instant or sorcery spell", "… target spell
    with mana value N"), folded into `target_spec.spell_filter` and enforced
    by `targeting.legal_targets`. ``unless_pays`` (RULE 601's "Mana Leak"
    template — "counter target spell unless its controller pays {N}") is a
    resolve-time condition instead: the target's controller gets an
    interactive choice, handled by `RulesEngine.counter_unless_pays`.
    """

    def __init__(
        self,
        target: Any = None,
        unless_pays: Optional[str] = None,
        noncreature: bool = False,
        card_types: Optional[list[str]] = None,
        subtype_any: Optional[list[str]] = None,
        mana_value: Optional[int] = None,
        color: Optional[str] = None,
        source: Optional["GameObject"] = None,
        target_from_trigger_event: Optional[str] = None,
        suspend_instead: Optional[int] = None,
        on_pay_effect_specs: Optional[list[dict]] = None,
        unless_pays_extra_selector: Optional[str] = None,
        unless_pays_generic: Optional[int] = None,
        target_kind: str = "spell",
        tap_lands_empty_pool_if_unpaid: bool = False,
        exile_then_cast_free: bool = False,
        exile_standing_free_cast: bool = False,
        library_choice: bool = False,
        count: int = 1,
        optional: bool = False,
        destination: Optional[str] = None,
        name_from_source: bool = False,
        counter_source: bool = False,
        resolve_if_color: Optional[str] = None,
        max_mana_value: Optional[int] = None,
        min_mana_value: Optional[int] = None,
        max_power_or_toughness: Optional[int] = None,
        spell_filter_extra: Optional[dict[str, Any]] = None,
        nested_spell_filter: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.target = target
        #: "Counter target spell **if it's blue**." (Pyroblast, Hydroblast, Burnout) -- RULE 601.2c / 608.2b: the colour
        #: is not a targeting restriction (any spell, here narrowed only by ``card_types``, is a legal target); it is
        #: checked as the effect resolves, and a miss counters nothing while the spell stays on the stack. The inline
        #: "counter target blue spell" adjective stays the offer-time ``color`` filter below.
        self.resolve_if_color = resolve_if_color
        #: PAR-208 (RULE 701.5a): "When you cast this spell, any player may ... If a player does, counter ~." (Brain
        #: Gorgers, Dash Hopes) -- the spell the ability came from, not a RULE 115 target.
        self.counter_source = bool(counter_source)
        #: PAR-175 M4: "If that spell is countered this way, exile it / put it on top of its owner's library / put it
        #: into its owner's hand instead of putting it into its owner's graveyard." (Dissipate, Memory Lapse, Remand) --
        #: one of `COUNTER_DESTINATIONS`; anything else is refused (an unknown redirect must not silently be a plain
        #: counter).
        if destination is not None and destination not in COUNTER_DESTINATIONS:
            raise ValueError(f"Unknown counter destination: {destination!r}")
        self.destination = destination
        #: PAR-150: RULE 115.1a "counter up to two target spells" (Double Negative) -- one `TargetSpec` of ``count``
        #: picks, each countered in turn. ``optional`` is the "up to" floor of 0.
        self.count = max(1, int(count))
        #: "…If that spell is countered this way, put that card on your choice of the top or bottom of its owner's
        #: library instead of into that player's graveyard." (Hinder) — the countering ability's controller picks
        #: (`RulesEngine.counter_spell`'s ``library_choice``).
        self.library_choice = bool(library_choice)
        #: "…exile it instead of putting it into its owner's graveyard. You may cast that card without paying its mana
        #: cost **for as long as it remains exiled**." (Kheru Spellsnatcher) — the standing, never turn-swept
        #: sibling of ``exile_then_cast_free``: `GameState.exile_cast_condition` + `free_cast_instance_ids`.
        self.exile_standing_free_cast = bool(exile_standing_free_cast)
        #: "…If that spell is countered this way, exile it instead of putting it into its owner's
        #: graveyard, then you may cast it without paying its mana cost." (Transcendent Dragon) —
        #: the offer goes through RULE 608.2g's resolution play (the cascade route).
        self.exile_then_cast_free = bool(exile_then_cast_free)
        self.unless_pays = unless_pays
        #: "…If that player doesn't, they tap all lands with mana abilities they control and lose all unspent
        #: mana." (Power Sink) — the spell's controller's penalty on every branch where the ``unless_pays`` cost
        #: is *not* paid (declined, or unable to pay). See `RulesEngine.counter_unless_pays`.
        self.tap_lands_empty_pool_if_unpaid = bool(tap_lands_empty_pool_if_unpaid)
        #: "…unless its controller pays {1} plus an additional {1} for each
        #: creature in your party." (Concerted Defense, PAR-72) — a
        #: `continuous.count_selector` name, each point of which adds one
        #: more generic mana to ``unless_pays`` at resolution time (read for
        #: *this effect's own controller* — the counterspell's caster, whose
        #: party size the tax scales with, not the target's controller who
        #: actually pays it).
        self.unless_pays_extra_selector = unless_pays_extra_selector
        #: PAR-284: a measured generic amount ("pays {1} for each card in your hand", "pays {X}, where X is its mana value"),
        #: bound by the enclosing `bind` once the counter resolves (RULE 107.3a: X is a number fixed on resolution).
        self.unless_pays_generic = unless_pays_generic
        #: "…unless its controller pays {4}. **If they do**, you incubate 2."
        #: (Assimilate Essence) — serialized `EffectSpec` dicts applied only
        #: on the branch where the target's controller *pays* the
        #: ``unless_pays`` cost (so the spell resolves). Threaded through
        #: `RulesEngine.counter_unless_pays` and fired from
        #: `_resume_counter_unless_pays`'s "pay" answer; inert on the
        #: countered / can't-pay branches (they didn't pay).
        self.on_pay_effect_specs = list(on_pay_effect_specs or [])
        #: "…if no mana was spent to cast it, counter that spell." (Vexing
        #: Bauble) — "that spell" is the firing SPELL_CAST event's own
        #: object, not a RULE 115 target — the same "resolve off the firing
        #: event" idiom `DestroyEffect.target_from_trigger_event` already
        #: established.
        self.target_from_trigger_event = target_from_trigger_event
        #: RULE 702.62 (Delay, MEC-42): "exile it with N time counters on it
        #: instead of putting it into its owner's graveyard. If it doesn't
        #: have suspend, it gains suspend." Threaded straight through to
        #: `RulesEngine.counter_unless_pays`/`counter_spell`.
        self.suspend_instead = suspend_instead
        spell_filter: dict[str, Any] = {}
        if noncreature:
            spell_filter["noncreature"] = True
        if card_types:
            spell_filter["card_types"] = list(card_types)
        # "counter target **spirit or arcane** spell." (PAR-74, Hisoka's
        # Defiance) — a creature-subtype-or-"Arcane" OR filter, unlike
        # ``card_types``' fixed main-type set (`targeting._spell_matches_
        # filter`'s own ``subtype_any`` branch).
        if subtype_any:
            spell_filter["subtype_any"] = list(subtype_any)
        if mana_value is not None:
            spell_filter["mana_value"] = mana_value
        # PAR-215: "counter target spell with mana value 2 or less / 4 or greater" (RULE 202.3) -- a ceiling / floor
        # on the target spell, enforced at offer time like the exact value above.
        if max_mana_value is not None:
            # An int ceiling, or a per-candidate bound dict (`targeting._candidate_mana_value_bound`).
            spell_filter["max_mana_value"] = max_mana_value if isinstance(max_mana_value, dict) else int(max_mana_value)
        if min_mana_value is not None:
            spell_filter["min_mana_value"] = int(min_mana_value)
        # PAR-281 (Stern Scolding): "counter target creature spell with power or toughness 2 or less" -- either
        # printed stat of the spell meets the ceiling (RULE 208/209, a spell on the stack has its printed values).
        if max_power_or_toughness is not None:
            spell_filter["max_power_or_toughness"] = int(max_power_or_toughness)
        if color:
            spell_filter["color"] = color
        # PAR-285: "red or green" / "nonblue" / "nonartifact" / "non-Faerie" -- the keys `targeting.SPELL_FILTER_EXTRA_KEYS`
        # names, read back by `targeting._spell_matches_filter`.
        spell_filter.update({k: v for k, v in (spell_filter_extra or {}).items() if k in SPELL_FILTER_EXTRA_KEYS})
        # "counter target multicolored spell" / "…spell or ability that targets you" (the structured filter's own two keys,
        # `targeting._spell_matches_filter` / `_item_targets_any`); a class outside `STACK_TARGET_CLASSES` is dropped.
        nested = nested_spell_filter or {}
        if nested.get("multicolored"):
            spell_filter["multicolored"] = True
        if nested.get("legendary"):  # RULE 205.4a: "…or legendary spell" (Tale's End); the ability half is not narrowed by it
            spell_filter["legendary"] = True
        targets_any = [c for c in nested.get("targets_any") or () if c in tf.STACK_TARGET_CLASSES]
        if targets_any:
            spell_filter["targets_any"] = targets_any
        # "counter target spell **with the chosen name**" (Declaration of Naught, MEC-134): the name the source stamped as it
        # entered, read when the targets are offered (`targeting._legal_targets_for`).
        if name_from_source:
            spell_filter["name_from_source"] = True
        if target_from_trigger_event is None and not self.counter_source:
            # "counter target spell **you don't control**" (Counterflux, PAR-128): the
            # controller-scoped ``spell_you_dont_control`` pool.
            # Only a spell requirement (or a spell-or-ability one) is meaningful for a counterspell; anything else is "spell".
            frame = tf.frame_or_none(target_kind)
            kind = target_kind if frame is not None and "spell" in frame.objects and frame.objects <= {"spell", "ability"} else "spell"
            self.target_spec = TargetSpec(
                kind=kind, spell_filter=spell_filter or None, count=self.count, optional=bool(optional),
            )

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def _unless_pays_cost(self, context: GameContext) -> Optional[str]:
        if isinstance(self.unless_pays_generic, int) and not isinstance(self.unless_pays_generic, bool):
            return f"{{{max(self.unless_pays_generic, 0)}}}"  # RULE 107.1b: a negative amount is 0
        if not self.unless_pays_extra_selector:
            return self.unless_pays
        from .. import continuous  # function-scoped: avoid an import cycle

        controller_id = getattr(_controller_of(self.source, context), "id", None)
        extra = continuous.count_selector(
            context.state, controller_id, self.unless_pays_extra_selector, source=self.source,
        )
        base = ManaCost.parse(self.unless_pays or "").converted_mana_cost
        return f"{{{base + extra}}}"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        on_pay = self.on_pay_effect_specs or None
        unless_pays = self._unless_pays_cost(context)
        if self.counter_source:
            if self.source is not None:
                self._counter_one(context, self.source, unless_pays, on_pay)
            return
        if self.target_from_trigger_event == "stack_id":
            # RULE 701.5 / 115.9: "counter that spell or ability" under a becomes-the-target head names the stack
            # item that targeted -- a spell or an ability, found by the event's ``stack_id`` (an ability has no
            # `GameObject` to look up). Gone from the stack already: nothing to counter.
            event = context.trigger_event or {}
            item = next((i for i in context.state.stack if i.stack_id == event.get("stack_id")), None)
            if item is not None:
                self._counter_one(context, item, unless_pays, on_pay)
            return
        if self.target_from_trigger_event:
            event = context.trigger_event or {}
            instance_id = event.get(self.target_from_trigger_event)
            target = context.state.find_object(instance_id) if instance_id is not None else None
            if target is not None:
                context.counter(
                    target, unless_pays=unless_pays, source=self.source,
                    suspend_instead=self.suspend_instead, on_pay_effect_specs=on_pay,
                    tap_lands_empty_pool_if_unpaid=self.tap_lands_empty_pool_if_unpaid,
                    destination=self.destination,
                )
            return
        # RULE 115.1a: only this effect's own ``count`` picks off a possibly shared targets list.
        picks = [t for t in (targets or [])[:self.count] if t is not None] or ([self.target] if self.target is not None else [])
        # A replacement such as Guile can open an immediate play for each
        # counter. Finish that choice before attempting the next spell.
        _apply_effects_partitioned([_CounterPickedSpellEffect(self, target, unless_pays, on_pay)
                                    for target in picks], context, None, None, source=self.source,
                                   previous_targets=list(context.previous_targets))

    def _counter_one(self, context: GameContext, target: Any, unless_pays: Optional[str], on_pay: Optional[list]) -> None:
        if self.resolve_if_color:
            # RULE 608.2b: the spell's colour at resolution (the shared `is_color` matcher, `continuous._has_color`).
            from .. import continuous  # function-scoped: avoid an import cycle

            stack_obj = getattr(context.engine._stack_item_for(target), "obj", None)
            if stack_obj is None or not continuous._has_color(stack_obj, [self.resolve_if_color]):
                return
        if self.target_spec is not None and self.target_spec.frame.only_scoped("spell", "you"):
            # RULE 608.2b: the newly admitted own-spell scope must still
            # hold when control of the original changes in response.
            item = context.engine._stack_item_for(target)
            controller = _controller_of(self.source, context)
            if (item is None or item.kind != "spell" or controller is None
                    or item.controller_id != controller.id):
                return
        if target is not None and getattr(target, "kind", None) == "ability":
            # "counter target spell, activated ability, or triggered ability" (Disallow): the picked
            # stack item is an ability, which has no card to put anywhere (RULE 701.5b).
            context.counter_ability(target)
        elif target is not None:
            countered_obj = getattr(context.engine._stack_item_for(target), "obj", None)
            context.counter(
                target, unless_pays=unless_pays, source=self.source,
                suspend_instead=self.suspend_instead, on_pay_effect_specs=on_pay,
                tap_lands_empty_pool_if_unpaid=self.tap_lands_empty_pool_if_unpaid,
                exile_instead=self.exile_then_cast_free or self.exile_standing_free_cast,
                library_choice=self.library_choice, destination=self.destination,
            )
            if self.exile_then_cast_free and countered_obj is not None and countered_obj.zone == Zone.EXILE:
                caster = _controller_of(self.source, context)
                if caster is not None:
                    context.engine._request_resolution_play(caster, [countered_obj], only_spells=True)
            if self.exile_standing_free_cast and countered_obj is not None and countered_obj.zone == Zone.EXILE:
                caster = _controller_of(self.source, context)
                if caster is not None:
                    context.state.exile_cast_condition[countered_obj.instance_id] = (caster.id, {})
                    context.state.free_cast_instance_ids.add(countered_obj.instance_id)


class _CounterPickedSpellEffect(GameEffect):
    def __init__(self, counter, target, unless_pays, on_pay):
        super().__init__(counter.source)
        self.counter, self.target = counter, target
        self.unless_pays, self.on_pay = unless_pays, on_pay

    def apply(self, context, targets=None):
        self.counter._counter_one(context, self.target, self.unless_pays, self.on_pay)


class CounterAbilityEffect(GameEffect):
    """Counter target activated or triggered ability (RULE 701.6a — Stifle/
    Trickbind, ENG-26).

    The stack-item-identity sibling of `CounterSpellEffect`: an ability
    `StackItem` has no `GameObject` of its own (`.obj` is `None`), so
    ``target_spec`` uses `targeting.py`'s ``"ability"`` kind
    (`StackItem.stack_id`-keyed) rather than ``"spell"``
    (`GameObject.instance_id`-keyed). PAR-191's ``activated_ability`` kind
    narrows the same operation to RULE 602.1 abilities (Bind/Squelch).
    """

    def __init__(self, target: Any = None, source: Optional["GameObject"] = None,
                 target_kind: str = "ability", source_filter: Optional[dict[str, Any]] = None,
                 optional: bool = False, expose_source_types: Optional[list[str]] = None) -> None:
        super().__init__(source)
        self.target = target
        #: "counter **up to one** target activated or triggered ability" (Tishana's Tidebinder): RULE 601.2c zero targets.
        self.target_spec = TargetSpec(kind=target_kind, optional=bool(optional),
                                      stack_source_filter=dict(source_filter) if source_filter else None)
        #: "If an ability of an artifact, creature, or planeswalker is countered this way, **that permanent** ...":
        #: card types (any of) the countered ability's source permanent must have to become the "created" referent
        #: (`GameContext.created_objects`) a following clause reads.
        self.expose_source_types = list(expose_source_types or [])

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        item_before = context.engine._stack_item_for(target) if target is not None and self.expose_source_types else None
        if self.target_spec.frame.names_activated_abilities():
            # RULE 608.2b / 602.1: narrow the resolving stack item as well as its offer.
            item = context.engine._stack_item_for(target)
            if item is None or item.kind != "ability" or item.category != "activated_ability":
                return
        if self.target_spec.stack_source_filter:
            # RULE 608.2b / 113.7a: the source restriction ("from an artifact source") is part of the target's legality.
            item = context.engine._stack_item_for(target)
            if item is None or not stack_source_matches(item.source, self.target_spec.stack_source_filter):
                return
        if target is not None:
            context.counter_ability(target)
            countered = getattr(item_before, "source", None)
            if (countered is not None and countered.zone == Zone.BATTLEFIELD
                    and any(t in countered.type_words for t in self.expose_source_types)
                    and context.engine._stack_item_for(target) is None):
                # RULE 701.5b: the ability really left the stack as countered, so its permanent is the referent.
                context.created_objects.append(countered)


class CopyTargetAbilityEffect(GameEffect):
    """"Copy target activated or triggered ability you control X times." (Gogo, Master of Mimicry) —
    RULE 707.10, the *targeted* sibling of `CopyAbilityEffect` above (which copies "that ability", the one
    that fired a trigger). The target is an ability item on the stack (``TargetSpec(kind="ability_you_control")``,
    named by `StackItem.stack_id`); controller scope is carried by the target kind. ``count`` is fixed
    for Adric and defaults to Gogo's historical ``"x"``. ``X`` is the
    spell/ability's own announced {X} (the resolving stack item), independent of later activations.
    Gogo's minimum X is enforced by its activation cost.

    Target changes are optional and complete before any copy enters the stack.
    """

    def __init__(self, source: Optional["GameObject"] = None, choose_new_targets: bool = False,
                 count: Any = "x", target_kind: str = "ability_you_control",
                 source_filter: Optional[dict[str, Any]] = None) -> None:
        super().__init__(source)
        self.choose_new_targets = choose_new_targets
        self.count = count
        self.target_spec = TargetSpec(kind=target_kind, stack_source_filter=dict(source_filter) if source_filter else None)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None or not targets:
            return
        target = targets[0]
        stack_id = target.get("stack_id") if isinstance(target, dict) else getattr(target, "stack_id", None)
        item = next((i for i in context.state.stack if i.stack_id == stack_id), None)
        controller_id = getattr(_controller_of(self.source, context), "id", None)
        if (item is None or item.kind != "ability" or controller_id is None
                or self.target_spec.frame.only_scoped("ability", "you") and item.controller_id != controller_id
                or self.target_spec.frame.names_triggered_abilities() and item.category != "triggered_ability"):
            return  # RULE 608.2b: the ability left the stack, isn't one you control, or isn't the named kind (RULE 603.1)
        if not stack_source_matches(item.source, self.target_spec.stack_source_filter):
            return  # RULE 608.2b / 113.7a: the target no longer has the required source
        resolving = context.resolving_stack_item
        announced_x = resolving.x if resolving is not None else getattr(self.source, "x_paid", 0)
        count = announced_x if self.count == "x" else self.count
        for _ in range(max(0, int(count or 0))):
            context.copy_ability(item, controller_id, choose_new_targets=self.choose_new_targets, defer_choice=True)
        context.engine._advance_copy_targets()


class CopySpellEffect(GameEffect):
    """Copy a target spell on the stack (RULE 707.10 — Dualcaster Mage/Flare
    of Duplication/Reiterate "copy target instant or sorcery spell").

    ``card_types`` narrows which spells are legal targets (default instant/
    sorcery), folded into ``target_spec.spell_filter`` exactly as
    `CounterSpellEffect` does. ``count`` copies are made (Flare of
    Duplication makes one; a hypothetical "copy it twice" would set 2). The
    copy is controlled by *this effect's source's controller* (RULE 707.10c
    — the copier), created by `RulesEngine.copy_spell`. "You may choose new
    targets for the copy" is a legal-but-optional refinement (RULE 707.10c);
    the controller chooses through state-owned target rounds before any
    copy is put on the stack, retaining any unchanged targets.
    ``spell_filter`` composes the shared type, colour and exact mana-value
    restrictions; its ``"x"`` mana value is this resolving item's X.
    """

    def __init__(
        self,
        card_types: Optional[list[str]] = None,
        count: int = 1,
        source: Optional["GameObject"] = None,
        target_count: int = 1,
        optional: bool = False,
        target_kind: str = "spell",
        spell_from_trigger_event: Optional[str] = None,
        controller_from_trigger_event: Optional[str] = None,
        controller_from_target: bool = False,
        count_selector: Optional[str] = None,
        count_from_trigger_event: Optional[str] = None,
        max_mana_value: Optional[int] = None,
        choose_new_targets: bool = False,
        spell_filter: Optional[dict[str, Any]] = None,
        not_legendary: bool = False,
        permanent_grants: Optional[dict[str, Any]] = None,
        previous_subject: bool = False,
    ) -> None:
        super().__init__(source)
        #: "…Then copy **that spell**." (Wild Ricochet): the spell an earlier clause of this same resolution targeted
        #: (`GameContext.previous_targets`), not a second RULE 601.2c target choice.
        self.previous_subject = bool(previous_subject)
        #: "If it's a permanent spell, the copy gains haste and \"At the beginning of the end step, sacrifice this
        #: permanent.\"" (Nalfeshnee): ``{"keywords": [...], "ability_lines": [...]}`` given to each copy of a permanent
        #: spell. A "gains" is not an "except" (RULE 707.9), so it is not copiable: see `RulesEngine.copy_spell`.
        self.permanent_grants = dict(permanent_grants) if permanent_grants else None
        self.choose_new_targets = bool(choose_new_targets)
        #: "…except the copy isn't legendary" (The Sixth Doctor, Double Major, RULE 707.9b): passed to `copy_spell`.
        self.not_legendary = bool(not_legendary)
        self.count = count
        #: "Copy target instant or sorcery spell with mana value 4 or less." (Expansion // Explosion)
        #: — the spell target's mana-value ceiling, folded into ``target_spec.spell_filter``.
        self.max_mana_value = max_mana_value
        #: "…copy it for each time you've cast your commander from the
        #: command zone this game." (Thunderclap Drake, PAR-60) — the copy
        #: count read live from a `continuous.count_selector` at resolution
        #: rather than a fixed ``count``; 0 makes no copies.
        self.count_selector = count_selector
        self.count_from_trigger_event = count_from_trigger_event
        self.spell_from_trigger_event = spell_from_trigger_event
        self.controller_from_trigger_event = controller_from_trigger_event
        self.controller_from_target = controller_from_target
        spell_filter = dict(spell_filter or {})
        if card_types:
            spell_filter["card_types"] = list(card_types)
        if max_mana_value is not None:
            spell_filter["max_mana_value"] = int(max_mana_value)
        # "Copy any number of target instant and/or sorcery spells." (Display
        # of Power) — ``target_count`` > 1 offers several *distinct* spell
        # targets (each getting ``count`` copies), the RULE 601.2c "any
        # number" idiom Fire Covenant's own ``count=10`` UI cap already
        # established for "any number of target creatures", applied here to
        # a spell target instead of a permanent one. Untargeted when the
        # spell instead comes off the *firing trigger event*
        # (``spell_from_trigger_event`` — "whenever a player casts an
        # instant or sorcery spell, that player copies it", Bonus Round-
        # shaped: RULE 603.1's "it" is the spell that triggered this, not a
        # RULE 601.2c target choice at all) — same ``target_kind=None`` +
        # ``and … is None`` guard `DestroyEffect.target_from_trigger_event`
        # already established.
        if spell_from_trigger_event is None and not self.previous_subject:
            self.target_spec = TargetSpec(
                kind=target_kind, spell_filter=spell_filter or None, count=target_count, optional=optional,
            )
        else:
            self.target_spec = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.spell_from_trigger_event is not None:
            event = context.trigger_event or {}
            from ..copy_event_state import original_or_recipe

            recipe_id = event.get("copiable_stack_id")
            target = original_or_recipe(context.engine, recipe_id) if recipe_id is not None else None
            if target is None:
                instance_id = event.get(self.spell_from_trigger_event)
                target = context.state.find_object(instance_id) if instance_id is not None else None
            if target is None:
                return
            controller_id = (
                event.get(self.controller_from_trigger_event)
                if self.controller_from_trigger_event
                else getattr(_controller_of(self.source, context), "id", None)
            )
            if controller_id is None:
                return
            # RULE 707.10: each instructed player controls their own copy.
            if self.controller_from_target:
                from ...models.game.player import Player
                controller_id = next((p.id for p in (targets or []) if isinstance(p, Player)), None)
                if controller_id is None:
                    return
            n = self._copies(context, controller_id)
            if n > 0:
                if recipe_id is not None:
                    context.engine.copy_spell(target, controller_id, n, choose_new_targets=self.choose_new_targets,
                                              from_recipe=True, not_legendary=self.not_legendary,
                                              permanent_grants=self.permanent_grants)
                else:
                    context.copy_spell(target, controller_id, n, choose_new_targets=self.choose_new_targets,
                                       not_legendary=self.not_legendary, permanent_grants=self.permanent_grants)
            return
        if self.previous_subject:
            # RULE 608.2b: "that spell" is still copied only while it is on the stack (`_stack_item_for`).
            controller_id = getattr(_controller_of(self.source, context), "id", None)
            n = self._copies(context, controller_id) if controller_id is not None else 0
            for target in list(context.previous_targets or []):
                if n > 0 and context.engine._stack_item_for(target) is not None:
                    context.copy_spell(target, controller_id, n, choose_new_targets=self.choose_new_targets,
                                       defer_choice=True, not_legendary=self.not_legendary)
            context.engine._advance_copy_targets()
            return
        if not targets:
            return
        controller_id = getattr(_controller_of(self.source, context), "id", None)
        if controller_id is None:
            return
        n = self._copies(context, controller_id)
        if n <= 0:
            return
        # RULE 608.2b/107.3c: a stack original must still satisfy its kind,
        # controller and mana-value requirements. X belongs to this stack
        # item, independent of later activations of the source permanent.
        from dataclasses import replace
        from ..targeting import legal_targets

        spec = self.target_spec
        if spec.spell_filter and spec.spell_filter.get("mana_value") == "x":
            resolving = context.resolving_stack_item
            announced_x = resolving.x if resolving is not None else getattr(self.source, "x_paid", 0)
            spec = replace(spec, spell_filter={**spec.spell_filter, "mana_value": int(announced_x or 0)})
        legal_ids = {
            ("spell", option["instance_id"]) if "instance_id" in option
            else ("ability", option.get("stack_id"))
            for option in legal_targets(context.state, controller_id, spec, source=self.source)
        }
        for target in targets:
            item = context.engine._stack_item_for(target)
            identity = (("spell", item.obj.instance_id) if item is not None and item.obj is not None
                        else ("ability", getattr(item, "stack_id", None)))
            if item is None or identity not in legal_ids:
                continue
            if {"spell", "ability"} <= self.target_spec.frame.objects and item is not None and item.kind == "ability":
                for _ in range(n):
                    context.copy_ability(item, controller_id, choose_new_targets=self.choose_new_targets, defer_choice=True)
            else:
                context.copy_spell(target, controller_id, n, choose_new_targets=self.choose_new_targets, defer_choice=True,
                                   not_legendary=self.not_legendary)
        context.engine._advance_copy_targets()

    def _copies(self, context: GameContext, controller_id: str) -> int:
        """The fixed ``count``, or the live board/history count ``count_selector`` names."""
        if self.count_from_trigger_event:
            return int((context.trigger_event or {}).get(self.count_from_trigger_event, 0))
        if isinstance(self.count, dict):
            # "Copy it. If this spell was cast from a graveyard, copy that spell twice instead." (Increasing Vengeance):
            # an amount node (RULE 608.2c), read as the spell resolves.
            return max(0, self._measured(self.count, context, None))
        if self.count_selector is None:
            return self.count
        from ..continuous import count_selector as _count_selector  # avoid import cycle

        return _count_selector(context.state, controller_id, self.count_selector, source=self.source)


class DemonstrateCopyEffect(GameEffect):
    """RULE 702.144a: own copy, opponent choice, then the opponent's copy.

    Each copy finishes its targets before entering the stack. Ward checks
    follow the whole instruction sequence, while target events fire as each
    copy enters. Suspended stages use state-owned iteration frames and IDs.
    """

    def __init__(self, stage="controller", controller_id=None, spell_stack_id=None,
                 copy_ids=None, opponent_id=None, source=None):
        super().__init__(source)
        self.stage = stage
        self.controller_id = controller_id
        self.spell_stack_id = spell_stack_id
        self.copy_ids = list(copy_ids or [])
        self.opponent_id = opponent_id

    def _continue(self, context, stage, spell, controller_id, copy_ids):
        params = {"stage": stage, "spell_stack_id": spell.stack_id,
                  "controller_id": controller_id, "copy_ids": copy_ids}
        if context.state.pending_choice:
            context.engine.defer_iteration([], [context.state.player_by_id(controller_id)],
                source=spell.obj, specs=[{"type": "demonstrate_copy", "params": params}])
        else:
            DemonstrateCopyEffect(**params).apply(context)

    def apply(self, context, targets=None):
        if self.stage == "wards":
            for stack_id in self.copy_ids:
                item = next((i for i in context.state.stack if i.stack_id == stack_id), None)
                if item is not None and item.ward_check_deferred:
                    item.ward_check_deferred = False
                    living = {p.id for p in context.state.living_players()}
                    context.state.stack.extend(ward for ward in item.deferred_ward_triggers
                                               if ward.controller_id in living)
                    item.deferred_ward_triggers = []
            return
        from ..copy_event_state import original_or_recipe

        recipe_id = ((context.trigger_event or {}).get("copiable_stack_id")
                     if self.stage == "controller" else self.spell_stack_id)
        spell = (original_or_recipe(context.engine, recipe_id) if recipe_id is not None
                 else context.engine._stack_item_for(self.source))
        if spell is None:
            DemonstrateCopyEffect(stage="wards", copy_ids=self.copy_ids).apply(context)
            return
        controller_id = (getattr(_controller_of(self.source, context), "id", None)
                         if self.stage == "controller" else self.controller_id)
        if controller_id is None:
            return
        if self.stage == "opponent":
            opponents = [p for p in context.state.living_players() if p.id != controller_id]
            if len(opponents) == 1:
                DemonstrateCopyEffect(stage="opponent_copy", controller_id=controller_id,
                    spell_stack_id=spell.stack_id, copy_ids=self.copy_ids,
                    opponent_id=opponents[0].id).apply(context)
            elif opponents:
                context.engine.open_choice({"kind": "demonstrate_opponent", "player_id": controller_id,
                    "prompt": "Wähle einen Gegner für Demonstrate", "optional": False,
                    "spell_stack_id": spell.stack_id, "copy_ids": self.copy_ids,
                    "options": [{"id": p.id, "label": p.name} for p in opponents]})
            else:
                self._continue(context, "wards", spell, controller_id, self.copy_ids)
            return
        copier = controller_id if self.stage == "controller" else self.opponent_id
        copies = context.engine.copy_spell(spell, copier, 1, choose_new_targets=True,
                                            defer_choice=True, from_recipe=True)
        if not copies:
            if self.stage != "controller":
                self._continue(context, "wards", spell, controller_id, self.copy_ids)
            return
        for copy in copies:
            copy.ward_check_deferred = True
        context.engine._advance_copy_targets()
        copy_ids = self.copy_ids + [copy.stack_id for copy in copies]
        self._continue(context, "opponent" if self.stage == "controller" else "wards",
                       spell, controller_id, copy_ids)


@continuations.choice("demonstrate_opponent", answer=continuations.ANSWER_STR, rule="702.144a")
def _resume_demonstrate_opponent(rules, choice, answer):
    living = {p.id for p in rules.state.living_players()}
    if answer not in {o["id"] for o in choice["options"]} or answer not in living:
        rules.open_choice(choice)
        raise ValueError("Choose a listed living opponent")
    DemonstrateCopyEffect(stage="opponent_copy", controller_id=choice["player_id"],
        spell_stack_id=choice["spell_stack_id"], copy_ids=choice["copy_ids"],
        opponent_id=answer).apply(rules.context)


class CopyAbilityEffect(GameEffect):
    """Copy an activated ability on the stack (RULE 707.10 — Rings of
    Brighthearth's "you may pay {2}. If you do, copy that ability. You may
    choose new targets for the copy.").

    "That ability" is a RULE 603.1 pronoun naming *the ability that fired
    this trigger*, not a RULE 601.2c target choice — the same untargeted
    shape `CopySpellEffect.spell_from_trigger_event` already reads off
    `GameContext.trigger_event`, except an ability `StackItem` has no
    `GameObject`/``instance_id`` of its own to name it by (ENG-26); it's
    identified by `StackItem.stack_id` instead, remembered onto
    `GameObject.remembered_stack_id` by the enclosing `PayCostThenEffect`'s
    ``remember_trigger_stack_id=True`` (the trigger-event window has closed
    by the time this "if you do" branch actually runs).

    The copy retains its source and firing event; optional target changes
    are chosen before it is put on the stack.
    """

    def __init__(self, source=None, choose_new_targets=False, ability_from_trigger_event=None):
        super().__init__(source)
        self.choose_new_targets = choose_new_targets
        self.ability_from_trigger_event = ability_from_trigger_event

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        stack_id = ((context.trigger_event or {}).get(self.ability_from_trigger_event)
                    if self.ability_from_trigger_event else getattr(self.source, "remembered_stack_id", None))
        if stack_id is None:
            return
        from ..copy_event_state import original_or_recipe

        item = original_or_recipe(context.engine, stack_id)
        if item is None:
            return
        controller_id = getattr(_controller_of(self.source, context), "id", None)
        if controller_id is None:
            return
        context.engine.copy_ability(item, controller_id, choose_new_targets=self.choose_new_targets,
                                    from_recipe=True)


class CopySelfSpellEffect(GameEffect):
    """"Target player discards two cards. That player may copy this spell
    and may choose a new target for that copy." (Chain of Smog, MEC-43) —
    the copier is whoever the *preceding* clause of this same spell
    targeted (`GameContext.previous_targets`, the same pronoun idiom
    `FightEffect`/`GoadEffect` use), not this spell's own caster.

    An optional composition wrapper asks whether to copy; this effect
    then offers target changes using the resolving spell's original choices.
    """

    def __init__(self, controller: Any = None, source: Optional["GameObject"] = None,
                 choose_new_targets: bool = False) -> None:
        super().__init__(source)
        self.choose_new_targets = choose_new_targets
        self.controller = controller

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        from ..effect_operands import player_for

        controller = player_for(self.controller, context, self.source, targets)
        controller_id = getattr(controller, "id", None)
        if controller_id is None:
            return
        context.copy_self_spell(self.source, controller_id, targets=None,
                                choose_new_targets=self.choose_new_targets)


class CopySelfIfCastFromGraveyardEffect(GameEffect):
    """"If this spell was cast from a graveyard, you may copy this spell
    and may choose a new target for the copy." (Sevinne's Reclamation,
    MEC-42) — reads `GameObject.cast_via_flashback` directly off this
    effect's own source: still ``True`` at this point, since `RulesEngine.
    _finish_resolving_stack_item`'s own "exile instead of graveyard"
    branch (which clears it) only runs *after* every one of the spell's
    effects — this one included — has already resolved. Opens
    `RulesEngine.copy_self_spell` rather than `CopySpellEffect`'s ordinary
    `copy_spell` (which looks up a *live* `StackItem` — the original is
    already off the stack by now).

    **Documented simplification**: "you may" is read as unconditional
    (always copies when cast from a graveyard) — the same accepted
    simplification this engine already gives every other untargeted
    "you may" trigger with no real downside to declining.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None or not getattr(self.source, "cast_via_flashback", False):
            return
        controller_id = getattr(_controller_of(self.source, context), "id", None)
        if controller_id is None:
            return
        context.copy_self_spell(self.source, controller_id, targets=targets)


class ChangeTargetEffect(GameEffect):
    """Change the target of a target spell already on the stack (RULE
    115.4/601.2c — Misdirection/Deflecting Swat).

    The *changing* player (RULE 115.4a: this effect's own controller, not
    the targeted spell's) picks a fresh legal target, recomputed against
    the current board — not whatever was legal when that spell was cast.
    ``single_target`` folds into ``target_spec.spell_filter`` as
    Misdirection's own restriction ("target spell **with a single
    target**"); Deflecting Swat has no such restriction printed, and the
    optional form also re-chooses a multi-target spell's targets one by one
    (RULE 115.7d, `RulesEngine.change_target`). ``optional`` is
    Deflecting Swat's "**you may** choose new targets"; Misdirection's own
    "Change the target" is mandatory.

    ``spell_or_ability`` (ENG-26) is Deflecting Swat's actual printed scope
    ("choose new targets for target spell **or ability**") — the union
    `targeting.py` kind covering both a spell `StackItem` (keyed by its own
    `GameObject.instance_id`, as `single_target`'s ``spell_filter`` still
    only narrows) and an ability one (keyed by `StackItem.stack_id`, which
    has no *spell*-shaped filter to narrow by). `RulesEngine.change_target`
    reads whichever one the chosen `StackItem` turns out to be.

    ``card_types`` narrows the *targeted* spell by its own printed types
    ("target **instant or sorcery** spell with a single target" — Hydroelectric
    Specimen), folded into the same ``target_spec.spell_filter`` dict
    ``single_target`` uses (`targeting._spell_matches_filter`'s
    ``card_types`` key).

    ``redirect_to_source`` is Spellskite's actual printed shape ("Change a
    target of target spell or ability **to this creature**") — not a free
    choice among every legal alternative the way Misdirection/Deflecting
    Swat's own player-facing pick is, but a forced redirect to one specific
    permanent (this effect's own source), silently declining (RULE 115.4a's
    "no legal target, doesn't change") if the source isn't itself a legal
    target of whatever's being retargeted.
    """

    def __init__(
        self,
        target: Any = None,
        single_target: bool = False,
        optional: bool = False,
        spell_or_ability: bool = False,
        card_types: Optional[list[str]] = None,
        redirect_to_source: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.optional = optional
        self.redirect_to_source = redirect_to_source
        if spell_or_ability:
            self.target_spec = TargetSpec(kind="spell_or_ability")
        else:
            spell_filter: dict[str, Any] = {}
            if single_target:
                spell_filter["single_target"] = True
            if card_types:
                spell_filter["card_types"] = list(card_types)
            self.target_spec = TargetSpec(kind="spell", spell_filter=spell_filter or None)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is not None:
            context.change_target(
                target, optional=self.optional, source=self.source,
                redirect_to_source=self.redirect_to_source,
            )


class GainControlOfSpellEffect(GameEffect):
    """"Gain control of target noncreature spell. You may choose new
    targets for it." (Commandeer) — the still-on-the-stack sibling of the
    ordinary battlefield control-change effects (`GainControlUntilEndOfTurn
    Effect`/`GainControlBySourceEffect`), which all assume the target is
    already a permanent. The retarget reuses `RulesEngine.change_target`
    outright rather than a second `TargetSpec` of its own — it's the exact
    same spell already gained, so there's nothing new to choose *which*
    stack item is affected. Run *before* the control change (not after) so
    RULE 115.4a's "you"/"your" in the target description still resolves
    against the spell's *original* controller, matching `change_target`'s
    own documented reading.
    """

    def __init__(self, target: Any = None, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind="spell", spell_filter={"noncreature": True})

    def target_polarity(self) -> Optional[str]:
        return "beneficial"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        controller_id = getattr(_controller_of(self.source, context), "id", None)
        if controller_id is None:
            return
        context.change_target(target, optional=True, source=self.source)
        context.gain_control_of_spell(target, controller_id)


class ExchangeControlSpellEffect(GameEffect):
    """RULE 701.10i: exchanging control of a permanent and a **spell** on
    the stack — the sibling `ExchangeControlEffect` doesn't cover (its own
    swap is a plain `GameObject.controller_id` flip, which only makes sense
    for something already on the battlefield). Two printed shapes:

      * ``reflexive_spell=True`` — "Whenever `<event>`, **you may** exchange
        control of this creature and **that spell**." (Perplexing Chimera,
        RULE 603.3d): the spell is the reflexive trigger subject, never a
        RULE 115 target of this effect's own (``target_spec=None`` — the
        "you may" pause and the target-baking both happen in
        `triggers_mixin._place_triggers`'s reflexive branch before this ever
        runs, see `RulesEngine._pending_trigger_reflexive_target`), so
        ``targets`` here is just ``[that spell]`` and the permanent side is
        always this effect's own source.
      * otherwise — "Exchange control of target noncreature spell and
        target creature." (Sudden Substitution): two independent RULE 115
        targets, the spell always first (``target_spec``) so ``targets[0]``/
        ``targets[1]`` read the same regardless of pick order, mirroring
        `ExchangeControlEffect`'s own ``first_target_kind`` two-target mode.

    Both then let "the spell's controller" (the *new* one, post-swap) choose
    new targets for it (`RulesEngine.change_target`, ``optional=True`` —
    RULE 601.2c/115.5's "may").

    The permanent's controller becomes the spell's controller and
    vice-versa, mirroring `ExchangeControlEffect.apply` exactly for the
    permanent side; the spell side reuses `RulesEngine.gain_control_of_spell`
    (Commandeer's own primitive), which mirrors `StackItem.controller_id`
    onto the underlying `GameObject` too — so a plain `spell.controller_id`
    read is always the spell's *current* controller, no separate stack-item
    lookup needed. A no-op (same controller already, or the spell already
    left the stack) leaves both untouched.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        permanent_target_kind: Optional[str] = None,
        spell_filter: Optional[dict[str, Any]] = None,
        reflexive_spell: bool = False,
    ) -> None:
        super().__init__(source)
        self._reflexive_spell = reflexive_spell
        if reflexive_spell:
            self.target_spec = None
        else:
            self.target_spec = TargetSpec(kind="spell", spell_filter=dict(spell_filter or {}))
            self.extra_target_specs = (
                TargetSpec(kind=permanent_target_kind or "creature"),
            )

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self._reflexive_spell:
            permanent = self.source
            spell = targets[0] if targets else None
        else:
            spell = targets[0] if targets and len(targets) > 0 else None
            permanent = targets[1] if targets and len(targets) > 1 else None
        if permanent is None or spell is None:
            return
        if permanent not in context.state.permanents():
            return
        if not any(item.obj is spell for item in context.state.stack):
            return  # the spell already resolved/was countered/left the stack
        old_permanent_controller = permanent.controller_id
        old_spell_controller = spell.controller_id
        if old_permanent_controller == old_spell_controller:
            return
        permanent.controller_id = old_spell_controller
        permanent.summoning_sick = True  # RULE 302.6, mirroring ExchangeControlEffect
        context.gain_control_of_spell(spell, old_permanent_controller)
        context.recompute()
        context.change_target(spell, optional=True, source=self.source)


class WardEffect(GameEffect):
    """A ward triggered ability's own resolution body (RULE 702.21a):
    "counter that spell or ability unless that player pays [cost]."

    Unlike `CounterSpellEffect`/`CounterSpellEffect.unless_pays` (where the
    *target's controller* decides whether to pay — RULE 601's "Mana Leak"
    template), ward's decision belongs to the *caster* of the countered
    item. ``item``/``caster_id``/``cost`` are fixed the moment the warded
    permanent became a target (RULE 603.3a's trigger-time lock-in), not
    re-derived here — so even if the caster or the item's legality changes
    before this resolves, the ability still asks the right player about the
    right item (RULE 603.6/603.10 "look back in time").

    Never built via `EffectRegistry` — always constructed directly by
    `RulesEngine.check_ward`, one instance per warded target, each wrapped
    in its own `StackItem` placed on top of the triggering spell/ability so
    normal priority-passing carries it (RULE 603.3), rather than resolved
    inline as a synchronous choice.
    """

    def __init__(
        self,
        item: Any,
        caster_id: str,
        cost: Any,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.item = item
        self.caster_id = caster_id
        self.cost = cost

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        ability_controller_id = context.resolving_controller_id or (self.source.controller_id if self.source is not None else None)
        context.engine.resolve_ward_effect(
            self.item, self.caster_id, self.cost, ability_controller_id=ability_controller_id
        )


class CounterUnlessPayEffect(GameEffect):
    """MEC-19: "Counter it/that spell[or ability] unless that player/its
    controller pays `<cost>`." — a genuine printed triggered ability's own
    resolution body (RULE 603.1's "whenever ~ becomes the target of a
    spell/ability [an opponent/you control(s)], …" family), for the ~150
    real cards that spell this out as ordinary card text rather than
    printing the **Ward** keyword (RULE 702.21, already handled by
    `WardEffect`/`RulesEngine.check_ward`/`resolve_ward_effect` — this is
    the same rules outcome, just reached as an ordinary triggered ability
    that goes on the stack and gets a normal priority window, rather than
    Ward's own special-cased RULE 702.21c "push straight on top" timing).

    Deliberately a thin adapter onto `resolve_ward_effect`, not a parallel
    implementation: the targeted spell/ability and its caster are looked up
    fresh, off `GameContext.trigger_event`'s own `stack_id`/`controller_id`
    (`EventType.BECOMES_TARGET`), then handed straight to the exact same
    "can they afford it? open a real pay-or-not choice; if not, counter"
    flow ward already has — including reusing its ``"ward"`` `pending_
    choice` kind, since the two are rules-identical from that point on.
    """

    def __init__(
        self,
        cost: str = "",
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        unless_pays_generic: Optional[int] = None,
    ) -> None:
        super().__init__(source)
        # PAR-284 / RULE 107.3a: "unless that player pays {X}, where X is <amount>" -- the measured generic cost,
        # written by the enclosing `bind`; a negative measurement is 0 (RULE 107.1b).
        if isinstance(unless_pays_generic, int) and not isinstance(unless_pays_generic, bool):
            cost = f"pay {{{max(unless_pays_generic, 0)}}}"
        self.cost_text = cost
        # Usually this effect resolves off a BECOMES_TARGET event.  A small
        # direct-counter family (Perplex) instead names a spell as a normal
        # RULE 115 target, but shares the same non-mana "unless" cost path.
        if target_kind is not None:
            self.target_spec = TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..costs import parse_activation_cost  # function-scoped: import cycle

        event = context.trigger_event
        if event is not None:
            stack_id = event.get("stack_id")
            item = next((i for i in context.state.stack if i.stack_id == stack_id), None)
            if item is None and getattr(event, "type", None) == EventType.SPELL_CAST:
                # RULE 603.1/400.7: a cast trigger names the physical spell
                # and its stack visit, rather than a BECOMES_TARGET stack id.
                item = next((i for i in context.state.stack if i.obj is not None
                             and i.obj.instance_id == event.get("instance_id")
                             and i.obj.zone_incarnation == event.get("zone_incarnation")), None)
            if item is None:
                return  # the targeting spell/ability already left the stack
            caster_id = event.get("controller_id") or event.get("player_id")
            if caster_id is None:
                return
        else:
            item = (targets or [None])[0]
            if item is None or getattr(item, "obj", None) is None:
                return
            caster_id = item.obj.controller_id
        ability_controller_id = context.resolving_controller_id or (self.source.controller_id if self.source is not None else None)
        context.engine.resolve_ward_effect(
            item,
            caster_id,
            parse_activation_cost(self.cost_text),
            ability_controller_id=ability_controller_id,
        )


class CantBeCopiedEffect(GameEffect):
    """RULE 101.2 / 707.10: a spell's own prohibition on creating a copy.

    Read from the spell's bound static/instruction lists before creating a
    copy, so it applies on the stack rather than at resolution.
    """

    def apply(self, context, targets=None):
        return None


class CantBeCounteredEffect(GameEffect):
    """Marker: "This spell can't be countered." (RULE 118-area).

    Bound like any other one-shot effect — via `spell_effect` on an instant/
    sorcery's own body, or `static` on a permanent's standing line — and so
    lands in ``obj.spell_effects``/``obj.static_effects`` respectively
    (`game/binding/core.py`'s ordinary dispatch, no special-casing needed).
    It carries no continuous behaviour: `continuous.recompute` only ever
    reads `StaticAbility` instances off `static_effects` (this isn't one), and
    a spell's own resolution just calls `apply()` like every other effect in
    its list. The only consumer is `RulesEngine._is_cant_be_countered`, which
    scans both lists for this marker *before* the object would otherwise
    leave the stack — the one moment "can't be countered" actually matters.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None


class LookAtCardsEffect(GameEffect):
    """Keep the target requirement for printed targeted looks. An untargeted
    top-card look opens the existing private dialog before later instructions."""

    def __init__(
        self, target: Any = None, source: Optional["GameObject"] = None, target_kind: str = "player",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind) if target_kind else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.target_spec is None:
            player = _controller_of(self.source, context)
            if player is None or not player.library:
                return
            top = player.library[-1]
            context.engine.open_choice({
                "kind": "look_hand", "player_id": player.id, "owner_id": player.id,
                "prompt": "Oberste Karte deiner Bibliothek", "source_name": self.source.name if self.source else None,
                "options": [{"id": "ok", "label": top.name, "instance_id": top.instance_id, "card_id": top.card.id}],
            })


class MarkCantBeCounteredEffect(GameEffect):
    """Marks a spell handed in via ``targets[0]`` — never a RULE 115 target
    of its own — as "can't be countered", by appending a
    `CantBeCounteredEffect` marker onto its `GameObject.spell_effects` so
    `RulesEngine._is_cant_be_countered`'s existing scan finds it with no new
    consumer-side code — the resolve-time counterpart to that class's own
    bind-time marker, for a spell that already exists (Vexing Shusher's
    "Target spell can't be countered."). The "this turn" grants that cover
    spells not yet cast are `CantBeCounteredThisTurnEffect`.

    ``target_kind`` (MEC-40, Vexing Shusher's own "{R/G}: Target spell
    can't be countered.") opts this effect into a genuine RULE 115 target
    of its own instead of relying on some other caller to hand a spell in
    via ``targets[0]`` — ``None`` (the default) leaves that to the caller.
    """

    def __init__(
        self, source: Optional["GameObject"] = None, target_kind: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = targets[0] if targets else None
        if target is None:
            return
        # `GameObject.spell_effects` is only ever populated by `effect_
        # binder.bind_from_catalogue` when the card has a genuine
        # ``"spell_effect"``-kind body (MEC-40 — found while testing Domri,
        # Anarch of Bolas's own "creature spells you cast this turn can't
        # be countered": the overwhelming majority of creature/artifact/
        # enchantment spells have *no* such body at all — only triggered/
        # static/activated abilities — so `hasattr` alone silently dropped
        # this marker for any of them, a dormant bug this ability's own
        # printed wording exercises directly, not just an edge case).
        if not hasattr(target, "spell_effects"):
            target.spell_effects = []
        target.spell_effects.append(CantBeCounteredEffect())


class GrantCantBeCounteredEffect(GameEffect):
    """A standing "Spells you control can't be countered." grant (Hexing
    Squelcher-shaped) — unlike `CantBeCounteredThisTurnEffect`
    (a *resolve-time*, "this turn" grant), this is a bind-time
    `static_effects` marker on the granting permanent itself, scanned by
    `RulesEngine._is_cant_be_countered` for every spell as it's cast
    (never expires while the permanent is in play). ``scope`` is
    ``"you"`` (spells the permanent's controller controls) or ``"all"`` (every player's); ``spell_filter`` narrows it
    to a class of spells ("creature spells", "green spells", "Sliver spells"), a `combat.matches_object_filter` dict.
    """

    def __init__(
        self, scope: str = "you", spell_filter: Optional[dict[str, Any]] = None, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.scope = scope
        self.spell_filter = dict(spell_filter or {})

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None


class GrantSearchProhibitedEffect(GameEffect):
    """"Your opponents can't search libraries." (Stranglehold-shaped, RULE
    701.19a: an effect that instructs a prohibited player to search simply
    doesn't — the search is skipped, not replaced). A bind-time
    `static_effects` marker, the same minimal shape
    `GrantCantBeCounteredEffect` uses; scanned by `RulesEngine.
    _request_search`'s own guard rather than the layer engine (a
    permission, not a characteristic).

    ``scope="opponents"`` (the default, Stranglehold's own shape) prohibits
    only players other than this effect's own controller; ``scope="all"``
    (MEC-35, "**Players** can't search libraries." — Leonin Arbiter) drops
    that exemption, prohibiting the controller too. ``own_effects_only`` (Ashiok, Dream Render's "spells and abilities
    your opponents control can't cause their controller to search") bars only a search that the searching player's *own*
    spell or ability causes (`RulesEngine.is_search_prohibited_for` reads the resolving controller), so this
    controller's own effects can still make an opponent search.
    """

    def __init__(self, scope: str = "opponents", source: Optional["GameObject"] = None,
                 own_effects_only: bool = False) -> None:
        super().__init__(source)
        self.scope = scope if scope in ("opponents", "all") else "opponents"
        self.own_effects_only = own_effects_only

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None


class GrantSearchLimitedToTopNEffect(GameEffect):
    """"If an opponent would search a library, that player searches the
    top N cards of that library instead." (Aven Mindcensor-shaped, RULE
    701.19a-adjacent — a *narrowing* of the search rather than
    `GrantSearchProhibitedEffect`'s outright block). A bind-time
    `static_effects` marker, scanned by `RulesEngine._search_zone_objects`
    exactly where `GrantSearchProhibitedEffect` is scanned by `request_
    search` — the library portion of the pool becomes just its top ``n``
    cards (in order) rather than the whole thing, for anyone who isn't this
    effect's own controller.
    """

    def __init__(self, n: int = 4, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.n = n

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None


class BecomeSaddledEffect(GameEffect):
    """RULE 702.171a: "Saddle N" — "…: This permanent becomes saddled
    until end of turn." (Guardian Sunmare, MEC-40). Not a RULE 613 layer
    effect (being saddled changes no characteristic) — a plain sticky
    `GameObject.saddled_until_turn` stamp, the same "needs no cleanup-step
    reset, just goes stale next turn" idiom `GraveyardCastPermissionEffect.
    expires_turn` uses.
    """

    def __init__(self, previous_subject: bool = False, source: Optional[GameObject] = None) -> None:
        super().__init__(source)
        #: "Whenever a Mount you control enters, **it** becomes saddled until end of turn" (Kolodin, Triumph Caster):
        #: the referent of "it" (`GameContext.previous_targets`) is saddled instead of the source itself.
        self.previous_subject = bool(previous_subject)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.previous_subject:
            saddled = [o for o in (context.previous_targets or []) if getattr(o, "instance_id", None) is not None]
        elif any(getattr(t, "instance_id", None) is not None for t in targets or []):
            # RULE 702.171b: an ability that targets a Mount ("Target Mount you control becomes saddled", Guidelight
            # Matrix) saddles the object handed in by its target step, not the ability's own source.
            saddled = [t for t in targets if getattr(t, "instance_id", None) is not None]
        else:
            saddled = [self.source] if self.source is not None else []
        for obj in saddled:
            obj.saddled_until_turn = context.state.internal_turn.number
            # RULE 702.171b: the permanent "becomes saddled" as its Saddle ability resolves.
            context.fire_event(GameEvent(
                EventType.BECAME_SADDLED, instance_id=obj.instance_id,
                controller_id=obj.controller_id, object=obj.name,
                object_types=sorted(obj.type_words),
            ))


class GrantSkipExtraTurnsEffect(GameEffect):
    """"If an opponent would begin an extra turn, that player skips that
    turn instead." (Stranglehold-shaped, RULE 500.7/700.4). A bind-time
    `static_effects` marker; `GameEngine.begin_turn`'s own extra-turn pop
    loop skips a queued taker matching this grant instead of handing them
    the turn.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None


class MillThenDamageEachOpponentByMvEffect(GameEffect):
    """"You mill a card[ for each past vote], then ~ deals damage to each
    opponent equal to the total mana value of cards milled this way."
    (Fateful Tempest's past-vote outcome, PAR-60.)

    A single atomic effect: mills ``count`` cards from this effect's own
    controller's library (``count`` is already vote-scaled by
    `_tally_and_apply_vote` when this rides a ``per_vote_specs`` entry),
    sums their mana values, and deals that much to each opponent. Keeping
    the mill and the MV tally in one effect sidesteps needing a
    "total-mv-milled-this-resolution" `GameContext` accumulator for the one
    card that wants it.
    """

    def __init__(self, count: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.count = int(count)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.count <= 0:
            return
        context.latest_milled_visits = []
        context.mill(player, self.count)
        milled = [obj for obj, _ in context.latest_milled_visits]  # RULE 701.17c: wherever they went
        total_mv = sum(int(getattr(o, "mana_value", 0) or 0) for o in milled)
        if total_mv <= 0:
            return
        for opp in context.state.players:
            if opp.id != player.id:
                context.deal_damage(opp, total_mv, self.source)


class MillEffect(GameEffect):
    """Put the top ``count`` cards of a player's library into their graveyard.

    Untargeted ("Mill three cards.") mills the effect's controller; a
    ``target_kind`` of ``"player"`` mills a chosen player (RULE 701.13).

    ``count_selector`` (MEC-43, Altar of Dementia — "target player mills
    cards equal to the sacrificed creature's power") makes ``count``
    dynamic instead of fixed: a `continuous.count_selector` name, evaluated
    for this effect's own **source's controller** (not the milled player —
    "the sacrificed creature's power" is a fact about what *this ability's
    controller* just paid, unrelated to who gets milled), overriding the
    fixed ``count`` when set.

    ``selector="event_controller"`` (Mesmeric Orb, MEC-43 round 4E —
    "whenever a permanent becomes untapped, **that permanent's
    controller** mills a card.") mills whoever the firing `EventType.
    UNTAPPED` event names as ``controller_id`` — neither this ability's
    own controller (no target at all here, unlike "target player mills…")
    nor a RULE 115 target (nothing to choose: the group condition already
    picked which permanent untapped), the same "read the firing event's
    own payload" idiom `LoseLifeEffect.selector="event_player"`/
    `DealDamageEffect.selector` already use for an analogous "that player"
    subject.

    ``selector="trigger_subject_controller"`` (PAR-117, Poisonbelly Ogre-
    shaped — "whenever another creature enters, its controller mills a
    card.") is `"event_controller"`'s RULE 603.1 group-subject sibling:
    the firing event names the acting object by ``instance_id`` (MEC-28's
    ``group_subject`` pronoun scope) rather than stamping a
    ``controller_id`` of its own directly, so this reads the object's
    controller off the live board (or its RULE 400.7 last-known one, for a
    DIES-shaped trigger) instead of a flat event field.

    ``selector="attached_permanent_controller"`` (PAR-117, Chronic Flooding
    — "whenever enchanted land becomes tapped, its controller mills three
    cards.") is RULE 303.4c's "enchanted permanent" sibling of
    ``"trigger_subject_controller"`` above: the referent is this Aura's own
    host (`effect_conditions.subject_of("attached", ...)`, its ``attached_to``
    link) rather than a RULE 603.1 group-trigger's firing object.
    `LoseLifeEffect.selector` of the same name already exists for this exact
    referent (Parasitic Impetus) — this is its `MillEffect` sibling.

    ``selector="event_damaged_player"`` (PAR-287, Sword of Body and Mind) is "that player" under a damage-to-a-player
    head: the player the DAMAGE event names as its recipient (`LifeGain` shares the selector name).
    """

    def __init__(
        self,
        count: int = 1,
        target_kind: Optional[str] = None,
        count_selector: Optional[str] = None,
        selector: Optional[str] = None,
        source: Optional["GameObject"] = None,
        half: Optional[str] = None,
        capture_milled: bool = False,
        any_number_of_players: bool = False,
    ) -> None:
        super().__init__(source)
        #: "mills **half their library**, rounded down/up" (Cut Your Losses, Kitsune's Technique): the count
        #: is read off the milled player's library at resolution, RULE 107.1a's rounding as printed.
        self.half = half if half in ("down", "up") else None
        #: How many cards: a number or an `effect_amounts` operand ("target player mills X cards,
        #: where X is that spell's mana value" — Cloudhoof Kirin).
        self.count = count
        self.count_selector = count_selector
        self.selector = selector
        self.capture_milled = capture_milled
        self.any_number_of_players = any_number_of_players
        if target_kind is not None:
            self.target_spec = TargetSpec(
                kind=target_kind, optional=any_number_of_players,
                count_selector="players" if any_number_of_players else None,
            )

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        context.latest_milled_visits = []
        if self.selector == "each_player":
            context.engine._request_shared_mill(self._measured(self.count, context, targets))
            return
        if self.any_number_of_players:
            milled = []
            visits = []
            with context.state.simultaneous():
                for player in targets or []:
                    if player is None:
                        continue
                    count = self._measured(self.count, context, [player])
                    if self.half is not None:
                        count = (len(player.library) + int(self.half == "up")) // 2
                    context.latest_milled_visits = []
                    context.mill(player, count)
                    # RULE 701.17c: the milled cards, wherever a replacement put them (graveyard or exile).
                    milled.extend(obj for obj, _ in context.latest_milled_visits)
                    visits.extend(context.latest_milled_visits)
            context.latest_milled_visits = visits
            context.moved_objects.extend(milled)
            context.milled_objects = list(milled)
            if self.capture_milled:
                context.previous_targets = list(milled)
            return
        if self.selector == "event_player":
            player = _event_player(context, key="player_id")
        elif self.selector == "event_controller":
            player = _event_player(context)
        elif self.selector == "event_damaged_player":
            # RULE 120.3 / 603.7c: "whenever equipped creature deals combat damage to a player, ... **that player** mills
            # ten cards" (Sword of Body and Mind) -- the player the damage event hit (``target_id``), never the
            # equipment's controller or an earlier clause's referent.
            player = _event_player(context, key="target_id")
        elif self.selector == "previous_subject_controller":
            # "Counter target spell … . Clash … . If you win, **that
            # spell's controller** mills four cards." (Broken Ambitions) —
            # `context.previous_targets[0]` is the countered spell, now in
            # a graveyard with no controller (RULE 608.2h last-known info),
            # so fall back to its `owner_id`. PAR-120: "that player" reaches
            # this same selector for an antecedent that already targeted a
            # *player* directly ("target player mills N cards" preceded by
            # a clause naming that player again as "that player") — a
            # referent with no `controller_id`/`owner_id` of its own, so it
            # is the mill's recipient outright rather than looked up.
            prev = list(context.previous_targets)
            obj = prev[0] if prev else None
            if obj is not None and getattr(obj, "instance_id", None) is None:
                player = obj
            else:
                who_id = getattr(obj, "controller_id", None) or getattr(obj, "owner_id", None)
                try:
                    player = context.state.player_by_id(who_id) if who_id is not None else None
                except (KeyError, ValueError):
                    player = None
        elif self.selector == "defending_player":
            # "Whenever ~ attacks, defending player mills half their library, rounded up." (Terisian Mindbreaker)
            player = _defending_player_of(self.source, context)
        elif self.selector == "enchanted_player":
            # RULE 303.4: "enchanted player mills X cards" (Fraying Sanity) -- the player a Curse-style Aura is attached to
            # (``attached_to`` holds the player id), the same referent `effect_conditions.subject_of` names.
            from .. import effect_conditions  # function-scoped: effects<->conditions cycle

            player = effect_conditions.subject_of("enchanted_player", context, self.source, targets)
        elif self.selector == "trigger_subject_controller":
            # RULE 603.1 group-subject sibling of "previous_subject_
            # controller" above — "its" is whichever object satisfied this
            # ability's own group-subject trigger condition (MEC-28), read
            # via the same referent `effect_conditions.subject_of
            # ("entering", ...)` resolves off the firing event's own
            # ``instance_id``. A DIES-shaped trigger's object is gone from
            # the battlefield but keeps its last-known `controller_id`
            # (RULE 400.7 — nothing here resets it), so no owner_id
            # fallback is needed the way the countered-spell case above does.
            from .. import effect_conditions  # function-scoped: effects↔conditions cycle

            obj = effect_conditions.subject_of("entering", context, self.source, targets)
            who_id = getattr(obj, "controller_id", None)
            try:
                player = context.state.player_by_id(who_id) if who_id is not None else None
            except (KeyError, ValueError):
                player = None
        elif self.selector == "attached_permanent_controller":
            # RULE 303.4c's "enchanted land" sibling of "trigger_subject_
            # controller" above — "its" is the Aura's own host, read via the
            # same `effect_conditions.subject_of("attached", ...)` referent
            # `LoseLifeEffect.selector` of the same name already uses
            # (PAR-117, Chronic Flooding: "whenever enchanted land becomes
            # tapped, its controller mills three cards.").
            from .. import effect_conditions  # function-scoped: effects↔conditions cycle

            obj = effect_conditions.subject_of("attached", context, self.source, targets)
            who_id = getattr(obj, "controller_id", None)
            try:
                player = context.state.player_by_id(who_id) if who_id is not None else None
            except (KeyError, ValueError):
                player = None
        elif self.target_spec is not None:
            player = targets[0] if targets else None
        else:
            player = _controller_of(self.source, context)
        if player is None:
            return
        measure = {"kind": "x_paid", "of": "source"} if self.count == "x" else self.count
        count = self._measured(measure, context, targets)
        if self.count_selector:
            from .. import continuous  # function-scoped: avoid an import cycle

            controller_id = getattr(_controller_of(self.source, context), "id", None)
            count = continuous.count_selector(
                context.state, controller_id, self.count_selector, source=self.source
            )
        if self.half is not None:
            count = (len(player.library) + 1) // 2 if self.half == "up" else len(player.library) // 2
        context.latest_milled_visits = []
        context.mill(player, count)
        # RULE 701.17c: the milled cards, wherever a replacement put them (graveyard or exile).
        milled = [obj for obj, _ in context.latest_milled_visits]
        context.moved_objects.extend(milled)
        # RULE 701.13: "this way" is this one mill instruction, not every
        # card moved earlier in the resolution.
        context.milled_objects = list(milled)
        # RULE 101.4 / 701.17: "each player mills three cards" is one instruction carried out player by player
        # (`ForEachEffect` opens the shared pool), so inside that loop every player's cards join "the cards milled
        # this way" (Shadow Kin) rather than only the last player's.
        if context.mill_loop_pool is not None and getattr(context, "iteration_item", None) is not None:
            context.mill_loop_pool.extend(milled)
        if self.capture_milled:
            context.previous_targets = list(milled)



register(globals())
