"""Destruction, life, prevention, sacrifice, and player-resource effects."""
from __future__ import annotations

from ..control import exchange_control, gain_control

from .core import GameEffect, EffectRegistry, GROUP_REFERENCES
from ._runtime import install, register
from .. import continuations
from ...models.cards.type_line import type_line_has_type

install(globals())


class SnortEffect(GameEffect):
    """Choose in APNAP order, then discard/draw, then deal the printed damage."""
    def apply(self, context, targets=None):
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        _continue_snort(context.engine, {
            "players": [player.id for player in context.state.living_players_apnap()],
            "accepted": [], "controller_id": controller.id,
            "source_id": getattr(self.source, "instance_id", None),
        })


def _continue_snort(rules, frame):
    if frame["players"]:
        rules.open_choice({
            "kind": "snort_decision", "player_id": frame["players"][0], "optional": True,
            "prompt": "Hand abwerfen und 5 Karten ziehen?", "frame": frame,
            "options": [{"id": "do", "label": "Ja"}, {"id": "decline", "label": "Nein"}],
        })
        return
    from .core import GameContext, _apply_effects_partitioned
    from .damage_draw import DrawCardEffect, DealDamageEffect

    source = rules.state.find_object(frame["source_id"])
    players = [player for pid in frame["accepted"]
               if (player := rules.state.player_by_id(pid)) is not None and not player.has_lost]
    context = GameContext(rules.state, rules)
    with rules.state.simultaneous():
        for player in players:
            rules.discard(player, len(player.hand), cause=source)
    effects = [DrawCardEffect(count=5, player=player, source=source) for player in players]
    effects.extend(DealDamageEffect(amount=5, target=player, target_kind=None, source=source)
                   for player in players if player.id != frame["controller_id"])
    _apply_effects_partitioned(effects, context, None, None, source=source)


@continuations.choice("snort_decision", rule="101.4")
def _resume_snort(rules, choice, answer):
    if answer not in (None, "do"):
        rules.open_choice(choice)
        raise ValueError("Choose whether to discard your hand")
    frame = choice["frame"]
    player_id = frame["players"].pop(0)
    if answer == "do":
        frame["accepted"].append(player_id)
    _continue_snort(rules, frame)


EffectRegistry.register("snort", lambda params: SnortEffect())

class DestroyEffect(GameEffect):
    """Destroy a target permanent — or, with ``count`` > 1, every one of a
    fixed/"up to N" set of chosen target permanents (RULE 115.1a
    generalized to N>=2 — "destroy two target creatures"/"destroy up to two
    target artifacts and/or enchantments") — or, with ``selector`` set, a
    mass "destroy all X [with condition]" board wipe (RULE 601.2c, untargeted,
    same shape as `DealDamageEffect.selector`). ``can_be_regenerated=False``
    is Wrath of God's "They can't be regenerated." tail. ``max_mana_value``
    is Abrupt Decay-shaped "target nonland permanent with mana value 3 or
    less" — a target-offer-time cap (`targeting.TargetSpec.max_mana_value`),
    not a resolve-time check. ``creature_filter`` is the power/toughness/
    keyword quality filter (`targeting.TargetSpec.creature_filter`,
    "destroy target creature with power 4 or greater"/"…with flying"-shaped)
    — a different, orthogonal narrowing from ``filter`` above (which only
    ever applies to the untargeted ``selector`` mass-wipe path).

    ``distinct_controllers`` (Run Away Together/Protector of the Wastes-
    shaped "N target creatures/permanents controlled by **different
    players**") is `targeting.TargetSpec.distinct_controllers` — see its
    docstring; only meaningful with ``count >= 2``.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "permanent",
        optional: bool = False,
        count: int = 1,
        count_max: Optional[int] = None,
        selector: Optional[str] = None,
        filter: Optional[dict[str, Any]] = None,
        can_be_regenerated: bool = True,
        color: Optional[str] = None,
        colors: Optional[list[str]] = None,
        max_mana_value: Optional[int] = None,
        exact_mana_value: Optional[int | str] = None,
        creature_filter: Optional[dict[str, Any]] = None,
        distinct_controllers: bool = False,
        exclude_created: bool = False,
        min_mana_value: Optional[int] = None,
        target_from_trigger_event: Optional[str] = None,
        group: Optional[dict[str, Any]] = None,
        group_player: Optional[str] = None,
        count_selector: Optional[str] = None,
        source_only: bool = False,
        source_incarnation: Optional[int] = None,
        previous_subject: bool = False,
        remember_attached_controller: bool = False,
        trigger_related: bool = False,
        related_filter: Optional[dict] = None,
        any_number: bool = False,
        group_relation: Optional[str] = None,
        at_random: bool = False,
    ) -> None:
        super().__init__(source)
        #: "Choose three target nonenchantment permanents. Destroy one of them at random." (Wild Swing): the engine's RNG
        #: picks one of the targets that are still legal as it resolves (RULE 608.2b), nobody is asked (RULE 706).
        self.at_random = bool(at_random)
        self.trigger_related = trigger_related
        self.related_filter = related_filter or {}
        self.target = target
        self.attached_subject = target_kind == "attached_permanent"
        self.remember_attached_controller = remember_attached_controller
        #: "Target opponent chooses a creature they control. Destroy **that creature**." (Imperial Edict) -- RULE 608.2c's
        #: referent: the object a preceding choose-step stamped as `GameContext.previous_targets`, with no RULE 115
        #: target of its own.
        self.previous_subject = bool(previous_subject)
        #: "…When that creature dies this turn, destroy **~**." (Sandals of Abdallah, PAR-154) — the ability's own
        #: source, no RULE 115 target. ``source_incarnation`` (stamped by `CreateTurnTriggerEffect` when it binds the
        #: delayed body) is the zone stay the ability came from: a source that left and came back is a new object
        #: (RULE 400.7) and is not destroyed.
        self.source_only = bool(source_only)
        self.source_incarnation = source_incarnation if isinstance(source_incarnation, int) else None
        #: "Destroy **X** target artifacts" (By Force) — `TargetSpec.count_selector`
        #: (``"source_x_paid"``), read at announce time off `GameObject.x_paid`.
        self._count_selector = count_selector
        #: PAR-128: "destroy all white permanents" / "…all creatures you don't control" /
        #: "…all lands target player controls" — a structured battlefield selector for the
        #: mass groups `_MASS_RELATIVE_SELECTORS` has no name for (`_group_objects`).
        self.group = dict(group) if isinstance(group, dict) and group.get("zone", "battlefield") == "battlefield" else None
        self.group_player = group_player if group_player in GROUP_SCOPE_PLAYERS else None
        #: "destroy target `<c1>` or `<c2>` creature" (Deathmark) —
        #: `TargetSpec.colors`' OR narrowing, the multi-letter sibling of
        #: ``color``'s single-letter form; checked at offer time by
        #: `targeting._color_ok`.
        self.colors = tuple(colors) if colors else None
        self.selector = selector if isinstance(selector, str) and selector in _MASS_RELATIVE_SELECTORS else None
        self.filter = filter
        self.can_be_regenerated = can_be_regenerated
        #: "Whenever a Human deals damage to you, destroy it." (Mikaeus,
        #: the Unhallowed) — "it" is the *source* of the very DAMAGE event
        #: that fired this trigger (a group-subject trigger, so there's no
        #: single chosen creature to fall back on the way a self-subject
        #: "when ~ deals damage" trigger's implicit "it" would be) — the
        #: event field name to read off `GameContext.trigger_event` (its
        #: own ``"source_id"``), resolved fresh at apply-time since the
        #: dealer varies firing to firing. Same "read this firing's own
        #: payload" idiom `DealDamageEffect.amount_from_trigger_event` uses
        #: for a magnitude instead of an object reference.
        self.target_from_trigger_event = target_from_trigger_event
        #: "Create X tokens. If X is 5 or more, destroy all **other**
        #: creatures." (Martial Coup) — RULE 608.2's "the tokens" referent
        #: excluded from a mass wipe in the *same* resolution
        #: (`GameContext.created_objects`), the mirror image of
        #: `AttachEffect`'s ``target_kind="created"`` reading the same list.
        self.exclude_created = exclude_created
        if self.group is not None:
            if self.group_player in ("player", "opponent"):
                self.target_spec = TargetSpec(kind=self.group_player)
        elif (self.selector is None and target_from_trigger_event is None and not self.source_only
              and not self.previous_subject and not self.trigger_related and target_kind != "attached_permanent"):
            self.target_spec = TargetSpec(
                kind=target_kind, optional=optional, count=count, count_max=count_max, color=color,
                colors=self.colors,
                max_mana_value=max_mana_value, min_mana_value=min_mana_value, exact_mana_value=exact_mana_value,
                creature_filter=creature_filter,
                distinct_controllers=distinct_controllers, count_selector=count_selector,
                # "any number of target creatures with equal toughness" (V.A.T.S.): RULE 601.2c group relation.
                any_number=bool(any_number), group_relation=group_relation,
            )

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.trigger_related:
            from ...game.combat import matches_object_filter

            event = context.trigger_event or {}
            related = event.get("destruction_related")
            if related is None:
                related = [
                    [iid, obj.zone_incarnation] for iid in event.get("related_ids") or []
                    if (obj := context.state.find_object(iid)) is not None
                    and matches_object_filter(obj, self.related_filter, reference=self.source, state=context.state)
                ]
            for iid, incarnation in related:
                obj = context.state.find_object(iid)
                if obj is not None and obj.zone == Zone.BATTLEFIELD and obj.zone_incarnation == incarnation:
                    context.destroy(obj, can_be_regenerated=self.can_be_regenerated)
            return
        if self.attached_subject:
            source_visit = context.resolving_source_incarnation
            if self.source is not None and self.source.zone == Zone.BATTLEFIELD and source_visit in (
                None, self.source.zone_incarnation,
            ):
                host = context.state.find_object(self.source.attached_to)
            else:
                host = None
            last_host = None
            if host is None:
                relationship = getattr(context.resolving_stack_item, "source_attachment_lki", None)
                host = context.state.find_object(relationship[0]) if relationship is not None else None
                if host is not None and host.zone_incarnation != relationship[1]:
                    host = None
                last_host = context.state.zone_visit_sources.get(relationship)
            if self.remember_attached_controller:
                controller = getattr(host or last_host, "controller_id", None)
                context.previous_targets = [context.state.player_by_id(controller)] if controller else []
            if host is not None and host.zone == Zone.BATTLEFIELD:
                context.destroy(host, can_be_regenerated=self.can_be_regenerated)
            return
        if self.previous_subject:
            for referent in list(context.previous_targets):
                if referent.zone == Zone.BATTLEFIELD:
                    context.destroy(referent, can_be_regenerated=self.can_be_regenerated)
            return
        if self.source_only:
            src = self.source
            if (
                src is not None and src in context.state.battlefield
                and (self.source_incarnation is None or src.zone_incarnation == self.source_incarnation)
            ):
                context.destroy(src, can_be_regenerated=self.can_be_regenerated)
            return
        if self.target_from_trigger_event:
            event = context.trigger_event or {}
            source_id = event.get(self.target_from_trigger_event)
            target = context.state.find_object(source_id) if source_id is not None else None
            if target is not None:
                context.destroy(target, can_be_regenerated=self.can_be_regenerated)
            return
        if self.group is not None:
            chosen = (targets or [self.target])[0] if (targets or self.target is not None) else None
            excluded = set(context.created_objects) if self.exclude_created else ()
            for obj in _mass_group_objects(context, self.group, self.group_player, self.source, chosen, self.filter) or []:
                if obj in excluded:
                    continue
                context.destroy(obj, can_be_regenerated=self.can_be_regenerated)
            return
        if self.selector is not None:
            excluded = set(context.created_objects) if self.exclude_created else ()
            for obj in _mass_selector_objects(context, self.selector, self.filter, source=self.source):
                if obj in excluded:
                    continue
                context.destroy(obj, can_be_regenerated=self.can_be_regenerated)
            return
        # RULE 601.2c: an "any number of" requirement's cap is however many were announced, not the printed count.
        cap = len(targets or []) if self.target_spec.any_number else self.target_spec.effective_count
        chosen = _chosen_targets(targets, cap, self.target)
        if self.at_random and chosen:
            chosen = [chosen[context.engine.random_int(len(chosen))]]
        for target in chosen:
            context.destroy(target, can_be_regenerated=self.can_be_regenerated)


class RegenerateEffect(GameEffect):
    """Give a target permanent a regeneration shield (RULE 701.16).

    ``target_kind=None`` (unlike the default ``"creature"``) makes it act on
    the effect's own source with no player choice involved — "Regenerate
    ~."/"Regenerate this creature.", mirroring `TapEffect`'s self mode.
    ``target_kind="attached_permanent"`` regenerates whatever this Aura/
    Equipment is attached to ("{G}: Regenerate enchanted creature." —
    Nurturing Licid), read live off ``source.attached_to``.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = "creature",
        creature_filter: Optional[dict] = None,
        counter_on_regeneration: Optional[str] = None,
        take_control_on_regeneration: bool = False,
        choose_opponent_draw: bool = False,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.counter_on_regeneration = counter_on_regeneration
        self.take_control_on_regeneration = take_control_on_regeneration
        self.choose_opponent_draw = choose_opponent_draw
        self._attached_mode = target_kind == "attached_permanent"
        if choose_opponent_draw:
            self.target_spec = TargetSpec(kind="opponent")
        elif target_kind is not None and not self._attached_mode:
            self.target_spec = TargetSpec(kind=target_kind, creature_filter=creature_filter)
        else:
            self.target_spec = None

    def target_polarity(self) -> Optional[str]:
        return "beneficial"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self._attached_mode:
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            if host is not None:
                context.regenerate(host)
            return
        chosen = targets[0] if targets else None
        victim = self.source if self.choose_opponent_draw else chosen or self.target
        if victim is None and self.target_spec is None:
            victim = self.source
        if victim is None:
            return
        if victim is self.source and context.resolving_source_incarnation not in (None, victim.zone_incarnation):
            return
        if self.choose_opponent_draw and chosen is None:
            return
        context.engine.regenerate(
            victim, controller_id=getattr(_controller_of(self.source, context), "id", None),
            counter=self.counter_on_regeneration, take_control=self.take_control_on_regeneration,
            drawer_id=chosen.id if self.choose_opponent_draw else None,
        )


class GainLifeEffect(GameEffect):
    """The effect's controller (or an explicitly given ``player``) gains
    ``amount`` life — untargeted by default.

    ``target_kind="player"`` (Abuna's Chant-shaped "target player gains N
    life") opts into a real RULE 115 target, mirroring `LoseLifeEffect`'s
    own ``target_kind``. Without it, this effect declares no `target_spec`
    of its own, so any ``targets`` passed to `apply` belong to a *different*
    effect on the same ability/spell (e.g. Deathrite Shaman's "Exile target
    creature card from a graveyard. You gain 2 life." — the exiled card,
    not a player) — reading `targets[0]` unconditionally would silently hand
    `RulesEngine.gain_life` a `GameObject` instead of a `Player`.
    """

    def __init__(
        self,
        amount: int = 0,
        player: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        creature_filter: Optional[dict] = None,
        count_selector: Optional[str] = None,
        count_selector_multiplier: int = 1,
        life_from_target_creature: Optional[str] = None,
        target_creature_kind: Optional[str] = None,
        selector: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        #: ``"event_damaged_player"`` — "…you and **that player** each gain that much life" (Angel of Destiny): the
        #: player a damage trigger's event names as ``target_id``, instead of the controller.
        self.selector = selector
        #: How much: a number or an `effect_amounts` operand ("you gain that much life", "gain
        #: life equal to its power" — El-Hajjâj, Bottle Golems, Angelic Chorus).
        self.amount = amount
        self.player = player
        #: "You gain life equal to the power of target creature you control." (Wall of Reverence) — the RULE 115
        #: target is a *creature* (``target_creature_kind``), the recipient stays the controller, and the amount
        #: is that creature's ``power``/``toughness`` (``life_from_target_creature``).
        self.life_from_target_creature = (
            life_from_target_creature if life_from_target_creature in ("power", "toughness") else None
        )
        if target_creature_kind is not None:
            target_kind = target_creature_kind
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        self.count_selector = count_selector
        #: "…you gain 2 life for each creature in your party." (Shepherd of
        #: Heroes, PAR-72) — ``count_selector``'s per-unit amount is always
        #: implicitly 1 elsewhere on this effect (the count *is* the life
        #: total); this multiplies it, the `PumpEffect.x_multiplier`
        #: sibling for a fixed count-selector scale rather than {X}.
        self.count_selector_multiplier = count_selector_multiplier

    def target_polarity(self) -> Optional[str]:
        return "beneficial"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.life_from_target_creature:
            creature = (targets or [None])[0]
            gainer = _controller_of(self.source, context)
            if creature is None or gainer is None:
                return
            amount = int(getattr(creature, self.life_from_target_creature, 0) or 0)
            if amount > 0:
                context.gain_life(gainer, amount)
            return
        if self.selector == "event_damaged_player":
            player = _event_player(context, key="target_id")
            if player is None:
                return
        else:
            player = self._resolve_target_or_controller(context, targets, explicit=self.player)

        def _from_count_selector() -> int:
            from .. import continuous  # avoid the continuous↔effects import cycle

            return self.count_selector_multiplier * continuous.count_selector(
                context.state, player.id, self.count_selector, source=self.source
            )

        amount = self._resolve_amount_override(
            self._measured(self.amount, context, targets),
            [
                (
                    # "You gain life equal to the life lost this way." (Gray
                    # Merchant of Asphodel-shaped RULE 119 drain) — a
                    # per-resolution accumulator (`GameContext.
                    # life_lost_this_way`), not a board count, so it's read
                    # directly rather than through `continuous.
                    # count_selector`'s vocabulary.
                    self.count_selector == "life_lost_this_way",
                    lambda: context.life_lost_this_way,
                ),
                (
                    # "…gain 1 life for each `<kind>` counter removed this
                    # way." (Lily Bowen/Essence Bottle, PAR-66) —
                    # `GameContext.counters_removed_this_way`'s own
                    # per-resolution accumulator, the counter-removal
                    # sibling of ``life_lost_this_way`` just above.
                    self.count_selector == "counters_removed_this_way",
                    lambda: context.counters_removed_this_way,
                ),
                (bool(self.count_selector) and player is not None, _from_count_selector),
            ],
            stop_at_first=True,
        )
        context.gain_life(player, amount)


class SetLifeEffect(GameEffect):
    """RULE 118.5 / 119.5: "`<player>`'s life total becomes N." (Sorin Markov's -3, Magister Sphinx, Repay in Kind,
    Biorhythm) -- modelled purely as the resulting gain or loss: current > N loses ``current - N``, current < N
    gains ``N - current`` (RULE 119.5 -- "becomes" is a one-shot set, not a lock). ``target_kind`` picks the player the
    same way `GainLifeEffect` does; default targets a player. ``selector="each_player"`` / ``"each_opponent"``
    (RULE 101.4: APNAP order) sets every matching player's total instead.

    ``amount`` is a number or an `effect_amounts` operand. A plain operand is measured once, before any total changes
    (RULE 608.2c: "the highest life total among all players" is the same for everyone); ``measure_per_player`` measures
    it for each affected player in turn ("the number of creatures they control", RULE 109.5).
    """

    def __init__(
        self,
        amount: Union[int, dict] = 0,
        target_kind: Optional[str] = "player",
        source: Optional["GameObject"] = None,
        only_reduce: bool = False,
        optional: bool = False,
        fraction_of_starting: Optional[int] = None,
        selector: Optional[str] = None,
        measure_per_player: bool = False,
        round_up: bool = False,
    ) -> None:
        super().__init__(source)
        self.amount = amount if isinstance(amount, dict) else int(amount)
        #: "up to one target player" (RULE 601.2c): the target may be declined. A mass ``selector`` names no target.
        self.selector = selector if selector in _LOSE_LIFE_SELECTORS else None
        if self.selector is not None:
            target_kind = None
        self.target_spec = TargetSpec(kind=target_kind, optional=optional) if target_kind is not None else None
        #: RULE 119.5: the life total becomes this fraction of the player's own starting life total, rounded down
        #: (Torgaar, Famine Incarnate: ``2`` for "half their starting life total"); ``1`` is "your starting life
        #: total" itself (Exquisite Archangel). ``round_up`` is The Endstone's "rounded up".
        self.fraction_of_starting = fraction_of_starting
        self.round_up = bool(round_up)
        self.measure_per_player = bool(measure_per_player)
        #: "If your life total is greater than N, it becomes N." (You
        #: Compleat Me, MEC-54) -- the conditional half-set: never raises a
        #: lower total, only clamps a higher one down.
        self.only_reduce = bool(only_reduce)

    def target_polarity(self) -> Optional[str]:
        return None  # can help or hurt depending on the target's current life

    def _new_total(self, player: Any, shared: int, context: GameContext) -> int:
        if self.fraction_of_starting:
            starting = int(getattr(player, "starting_life", 0))
            divisor = int(self.fraction_of_starting)
            return -(-starting // divisor) if self.round_up else starting // divisor
        if self.measure_per_player and isinstance(self.amount, dict):
            from ..effect_amounts import amount_of

            return amount_of({**self.amount, "of": "target"}, context, self.source, [player])
        return shared

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.selector is not None:
            controller_id = getattr(self.source, "controller_id", None)
            affected = [
                p for p in context.state.living_players()
                if not (self.selector == "each_opponent" and p.id == controller_id)
            ]
        else:
            player = self._resolve_target_or_controller(context, targets)
            affected = [player] if player is not None else []
        shared = self._measured(self.amount, context, targets) if not self.measure_per_player else 0
        for player in affected:
            amount = self._new_total(player, shared, context)
            current = int(getattr(player, "life", 0))
            if current > amount:
                context.lose_life(player, current - amount)
            elif current < amount and not self.only_reduce:
                context.gain_life(player, amount - current)


class SetMaxLifeTotalEffect(GameEffect):
    """MEC-54: "For the rest of the game, your maximum life total is N."
    (You Compleat Me) — installs a permanent `RulesEngine.set_max_life_total`
    cap on the effect's controller. Untargeted (always "your")."""

    def __init__(self, amount: int = 0, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.amount = int(amount)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.engine.set_max_life_total(player, self.amount)


class PreventDamageEffect(GameEffect):
    """RULE 615: "Prevent all/the next N damage that would be dealt to you
    this turn" (Riot Control's spell-level "all"; Thought Lash's own
    repeatable "the next 1") — a one-shot effect that grants its own
    controller a turn-scoped damage-prevention shield, Regenerate-shaped:
    this class just triggers `RulesEngine.prevent_damage_to_player`, which
    builds+attaches the actual `ReplacementEffect` shield (unlike
    `RegenerateEffect`'s shield, this one lives on `Player.player_effects`,
    not a permanent's `replacement_effects` — nothing is being regenerated,
    the target is always the caster/activator, never chosen).

    ``amount="all"`` prevents every point of damage the player would take
    for the rest of the turn; an int prevents a cumulative bank of that
    many points total (Thought Lash's activated ability can be paid
    multiple times, each adding to the same turn's bank).

    PAR-15's targeted sibling ("prevent the next N damage that would be
    dealt this turn to any number of targets, divided as you choose" —
    Embolden/Remedy/Angel of Salvation) sets ``target_kind`` — the pool is
    then divided (RULE 601.2d-shaped, `DealDamageEffect(divided=True)`'s
    same as-evenly-as-possible split) among whichever targets were chosen
    and each gets its own `RulesEngine.prevent_damage_to_target` shield,
    rather than the single fixed "you" shield the untargeted shape above
    grants. ``amount`` may itself be an `effect_amounts` ``if`` operand — Pollen Remedy's own
    trailing "if this spell was kicked, prevent the next N damage this way instead" is an
    *override*, not an addition, so it rides the amount rather than a generic kicked-conditional
    wrapper (RULE 702.33b already covers the additive "if kicked, `<effect>`" shape via
    `ConditionalEffect`; this is the narrower override some cards use instead).
    """

    def __init__(
        self,
        amount: Union[int, str] = "all",
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        target: Any = None,
        count: int = 1,
        optional: bool = False,
        creature_filter: Optional[dict] = None,
        divided: bool = False,
        self_only: bool = False,
        watched_source_is_self: bool = False,
        recipient_is_activator: bool = False,
        combat_only: bool = False,
        rider: Optional[dict] = None,
        source_filter: Optional[dict] = None,
        recipient_scope: Optional[str] = None,
        recipient_creatures_scope: Optional[str] = None,
        recipient_filter: Optional[dict] = None,
        attached_only: bool = False,
        previous_subject: bool = False,
        by_sources_only: bool = False,
        and_dealt_by: bool = False,
        count_max: Optional[int] = None,
        count_selector: Optional[str] = None,
        duration: Optional[str] = None, condition: Optional[dict] = None,
    ) -> None:
        super().__init__(source)
        self.duration, self.duration_condition = duration, condition
        self.amount = amount
        #: "Prevent all combat damage that would be dealt to **and dealt by** that creature this turn." (Maze of Ith,
        #: Fog Bank, PAR-216): the recipient shield below plus the same creature's own combat damage (RULE 615.1).
        self.and_dealt_by = bool(and_dealt_by)
        #: "Prevent all damage that would be dealt **by creatures** this turn." (Chant of Vitu-Ghazi, PAR-215): no
        #: recipient at all, only ``source_filter`` decides what is prevented (`RulesEngine._prevent_damage_by_sources`).
        self.by_sources_only = bool(by_sources_only)
        #: "Untap target creature. Prevent all damage that would be dealt
        #: to **it** this turn." (PAR-78, Djeru's Resolve/Leap of Faith) —
        #: "it"/"that creature" naming the *preceding* clause's own RULE
        #: 115 target (`GameContext.previous_targets`), the same pronoun
        #: idiom `TapEffect`/`AddCountersEffect` already read.
        self.previous_subject = bool(previous_subject)
        #: "Prevent all damage that would be dealt to **enchanted
        #: creature**." (PAR-78, Inviolability) — mirrors `RegenerateEffect`'s
        #: own ``target_kind="attached_permanent"`` mode: no RULE 115 choice
        #: at all, read live off `source.attached_to`.
        self.attached_only = bool(attached_only)
        #: PAR-78 — "…by creatures"/"…by sources you don't control"/… — see
        #: `RulesEngine._damage_source_matches`'s own whitelist.
        self.source_filter = source_filter
        #: "Prevent all damage that would be dealt to you and **permanents**
        #: you control this turn." (PAR-78, Endure/Channel Harm) vs. the
        #: pre-existing "…and **creatures** you control" (Shadowbane) —
        #: `RulesEngine.prevent_damage_to_player_and_their_creatures`'s own
        #: ``scope`` param. ``None`` (the untargeted default) means no
        #: recipient union at all — just the plain "…to you" shield.
        self.recipient_scope = recipient_scope
        #: "Prevent all damage that would be dealt to creatures[ you
        #: control] this turn." (PAR-78, Forfend/Inner Sanctum/…) — a
        #: board-wide creature-recipient shield with no player-shield half
        #: at all (`RulesEngine._prevent_damage_to_creatures`), unlike every
        #: mode above (all keyed to one player, this effect's controller).
        #: ``"all"`` or ``"you_control"``; ``None`` (default) means this
        #: mode is off. ``recipient_filter`` narrows further — see that
        #: method's own docstring.
        self.recipient_creatures_scope = recipient_creatures_scope
        self.recipient_filter = recipient_filter
        self.divided = divided
        self.target = target
        #: Inkshield — "Prevent all **combat** damage that would be dealt to
        #: you this turn. For each 1 damage prevented this way, create a …
        #: token." ``combat_only`` narrows the untargeted "…to you" shield to
        #: RULE 510 combat damage; ``rider`` is the "for each 1 prevented"
        #: follow-up, a `RulesEngine.apply_prevent_rider` payload (here a
        #: ``create_tokens_scaled`` rider).
        self.combat_only = combat_only
        self.rider = rider
        #: "Prevent the next N damage that would be dealt to `<this
        #: permanent>` this turn." (Opal-Eye, Konda's Yojimbo, MEC-30) — the
        #: object-recipient sibling of the untargeted "…to you" default:
        #: shields this effect's own source, not its controller.
        self.self_only = self_only
        #: "The next time **this creature** would deal damage to you this
        #: turn, prevent that damage." (Mercenaries, MEC-30) — narrows the
        #: untargeted "…to you" shield to one fixed, already-known source
        #: (this effect's own source), the no-chooser-needed sibling of
        #: `RequestPreventDamageSourceEffect`'s "a source of your choice".
        self.watched_source_is_self = watched_source_is_self
        #: RULE 602.2b: "you" resolves to whoever *activated* this ability,
        #: not this permanent's own printed controller — only ever diverges
        #: from `_controller_of` under a standing `ActivationCost.any_
        #: player_may_activate` exception (Mercenaries is the only card so
        #: far). Read via `GameContext.resolving_controller_id`, falling
        #: back to `_controller_of` when unset (a direct `effect.apply()`
        #: call outside real stack resolution — tests, a fixture).
        self.recipient_is_activator = recipient_is_activator
        self.target_spec = (
            TargetSpec(
                kind=target_kind, optional=optional, count=count, count_max=count_max, count_selector=count_selector,
                creature_filter=creature_filter,
            )
            if target_kind is not None
            else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..durations import apply_timed_prevention
        if self.self_only:
            # RULE 400.7: a shield for this permanent cannot protect a later visit.
            visit = context.resolving_source_incarnation
            if self.source is None or (visit is not None and self.source.zone_incarnation != visit):
                return
        if apply_timed_prevention(self, context, targets):
            return
        self._apply_shield(context, targets)
        if not self.and_dealt_by:
            return
        # RULE 615 / 514.2: the dealt-by half is the creature's own turn-scoped flag (`RulesEngine.deal_damage` reads it).
        if self.attached_only:
            host_id = getattr(self.source, "attached_to", None)
            subjects = [context.state.find_object(host_id)] if host_id is not None else []
        elif self.previous_subject:
            subjects = list(context.previous_targets)[:1]
        elif self.self_only:
            subjects = [self.source]
        elif self.target_spec is not None:
            subjects = _chosen_targets(targets, self.target_spec.effective_count, self.target)
        else:
            subjects = []
        for obj in subjects:
            if obj is not None and hasattr(obj, "instance_id"):
                obj.temp_prevent_combat_damage_dealt = True

    def _apply_shield(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        amount = self._measured(self.amount, context, targets)
        if self.by_sources_only:
            player = _controller_of(self.source, context)
            if player is not None:
                source_filter = dict(self.source_filter or {})
                if source_filter.get("controller") == "target":
                    # "creatures target opponent controls" (Encircling Fissure): the announced player's creatures.
                    chosen_players = _chosen_targets(targets, 1, self.target) if self.target_spec is not None else []
                    source_filter.pop("controller")
                    if not chosen_players:
                        return
                    source_filter["controller_id"] = chosen_players[0].id
                if source_filter.pop("except_target", False):
                    # "creatures other than target creature" (Terrifying Presence): every source but the announced one.
                    chosen_dealer = _chosen_targets(targets, 1, self.target) if self.target_spec is not None else []
                    if not chosen_dealer:
                        return
                    source_filter["object_filter"] = {
                        **source_filter.get("object_filter", {}), "without_instance_id": chosen_dealer[0].instance_id,
                    }
                if source_filter.pop("other", False) and self.source is not None:
                    # "other creatures" (Haze Frog): every source but this ability's own permanent.
                    source_filter["object_filter"] = {
                        **source_filter.get("object_filter", {}), "without_instance_id": self.source.instance_id,
                    }
                context.engine._prevent_damage_by_sources(
                    player, source_filter, rider=self.rider, shield_source=self.source, combat_only=self.combat_only,
                )
            return
        if self.attached_only:
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            if host is not None:
                context.prevent_damage_to_target(host, amount, source_filter=self.source_filter, combat_only=self.combat_only)
            return
        if self.previous_subject:
            prev = list(context.previous_targets)
            target = prev[0] if prev else None
            if target is not None:
                context.prevent_damage_to_target(target, amount, source_filter=self.source_filter, combat_only=self.combat_only)
            return
        if self.self_only:
            if self.source is not None:
                context.prevent_damage_to_target(self.source, amount, source_filter=self.source_filter, combat_only=self.combat_only)
            return
        if self.recipient_creatures_scope is not None:
            player = _controller_of(self.source, context)
            if player is not None:
                context.engine._prevent_damage_to_creatures(
                    player, recipient_scope=self.recipient_creatures_scope,
                    recipient_filter=self.recipient_filter, source_filter=self.source_filter,
                )
            return
        if self.target_spec is None:
            player = None
            if self.recipient_is_activator and context.resolving_controller_id is not None:
                try:
                    player = context.state.player_by_id(context.resolving_controller_id)
                except (KeyError, ValueError):
                    player = None
            if player is None:
                player = _controller_of(self.source, context)
            if player is not None:
                watched_source_id = self.source.instance_id if self.watched_source_is_self and self.source is not None else None
                if self.recipient_scope is not None:
                    context.engine.prevent_damage_to_player_and_their_creatures(
                        player, amount, watched_source_id=watched_source_id,
                        rider=self.rider, scope=self.recipient_scope, source_filter=self.source_filter,
                        shield_source=self.source,
                    )
                else:
                    context.prevent_damage_to_player(
                        player, amount, watched_source_id=watched_source_id,
                        rider=self.rider, combat_only=self.combat_only, source_filter=self.source_filter,
                        shield_source=self.source,
                    )
            return
        chosen = _chosen_targets(targets, self.target_spec.effective_count, self.target)
        if not chosen:
            return
        if self.divided:
            total = amount if isinstance(amount, int) else 0
            base, extra = divmod(total, len(chosen))
            shares = [base + (1 if i < extra else 0) for i in range(len(chosen))]
        else:
            shares = [amount] * len(chosen)
        controller = _controller_of(self.source, context)
        for target, share in zip(chosen, shares):
            if share == "all" or (isinstance(share, int) and share > 0):
                context.prevent_damage_to_target(
                    target, share, source_filter=self.source_filter, rider=self.rider,
                    combat_only=self.combat_only,
                    shield_controller_id=controller.id if controller is not None else None,
                    shield_source=self.source,
                )


class GrantCantLoseThisTurnEffect(GameEffect):
    """"You can't lose the game this turn." (RULE 104.3a — Angel's Grace,
    MEC-43 round 4E) — installs the existing `WinConditionEffect`/
    `_loss_prevented` machinery directly onto this effect's own
    controller's `Player.player_effects`, turn-scoped instead of standing.
    See `RulesEngine.grant_cant_lose_this_turn`.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.grant_cant_lose_this_turn(player)


class DamageLifeFloorEffect(GameEffect):
    """"Until end of turn, damage that would reduce your life total to
    less than `floor` reduces it to `floor` instead." (RULE 104.3a-
    adjacent, Angel's Grace, MEC-43 round 4E) — see `RulesEngine.
    cap_damage_life_floor`.
    """

    def __init__(self, floor: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.floor = int(floor)
        self.target_spec = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.cap_damage_life_floor(player, self.floor)


class PreventLifeGainEffect(GameEffect):
    """RULE 119.3/616.1: "Your opponents can't gain life this turn."
    (Roiling Vortex's activated-ability rider). ``recipient`` picks who
    gets the shield — ``"opponents"`` (this effect's own controller's
    opponents, the only printed phrasing so far) — via `RulesEngine.
    prevent_life_gain_this_turn`, the absolute-cancel sibling of
    `PreventDamageEffect`'s numeric shield.
    """

    def __init__(self, recipient: str = "opponents", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.recipient = recipient

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if self.recipient == "all":
            # "Players can't gain life this turn." (Skullcrack / Erebos's
            # Intervention / Rain of Gore) — every living player, no
            # controller needed.
            players = list(context.state.living_players())
        elif controller is None:
            return
        elif self.recipient == "opponents":
            players = [p for p in context.state.living_players() if p.id != controller.id]
        else:
            players = [controller]
        if players:
            context.prevent_life_gain_this_turn(players)


class DoubleTokensThisTurnEffect(GameEffect):
    """RULE 614/616: "Until end of turn, if one or more tokens would be created under your control,
    twice that many of those tokens are created instead." (Kaya, Geist Hunter's −2) — the turn-scoped
    sibling of the standing `double_tokens` replacement. A `ReplacementEffect` on the controller's
    `Player.player_effects` (already scanned by `_all_replacement_effects`, the `prevent_life_gain_this_turn`
    home), tied to the turn it was made in: once that turn is over its own condition removes it, so it needs
    no cleanup hook in the turn loop. ``multiplier`` is 2 for every real card.
    """

    def __init__(self, multiplier: int = 2, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.multiplier = int(multiplier)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        multiplier = self.multiplier
        turn = context.state.internal_turn.number
        effect = ReplacementEffect(
            event_type=EventType.CREATE_TOKENS,
            replacement_fn=lambda e, c: e,
            description=f"{player.name}: Tokens werden bis zum Zugende vervielfacht",
        )

        def _applies(event: GameEvent, ctx: GameContext) -> bool:
            if ctx.state.internal_turn.number != turn:
                if effect in player.player_effects:
                    player.player_effects.remove(effect)  # the turn is over: the effect has ended
                return False
            return event.get("controller_id") == player.id

        def _replace(event: GameEvent, ctx: GameContext) -> Optional[GameEvent]:
            amount = int(event.get("amount", 0) or 0)
            if amount <= 0:
                return event
            return event.copy_with(
                amount=amount * multiplier,
                additional_tokens=[{**batch, "amount": batch["amount"] * multiplier}
                                   for batch in event.get("additional_tokens", [])],
            )

        effect.replacement_fn = _replace
        effect.condition = _applies
        player.player_effects.append(effect)


class PlusCountersThisTurnEffect(GameEffect):
    """RULE 614/616, RULE 122.6: "Until end of turn, if 1 or more counters would be put on a permanent you control,
    that many plus 1 of each of those kinds of counters are put on that permanent instead." (Brad Boimler, Eager
    Ensign) -- the turn-scoped sibling of the standing `double_counters` ``plus`` replacement. Built exactly like
    `DoubleTokensThisTurnEffect`: a `ReplacementEffect` on the controller's `Player.player_effects` that removes
    itself once its turn is over. The standing replacement's own scoping (`recipient`) is reused by building it
    through `ReplacementRegistry` with the effect's source, so the two never drift apart.
    """

    def __init__(self, plus: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.plus = int(plus)
        self.target_spec = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        from .replacements import ReplacementRegistry  # function-scoped: replacements imports this package

        effect = ReplacementRegistry.create("double_counters", {
            "plus": self.plus, "recipient": "permanent_you_control",
            "description": f"{player.name}: Zusaetzliche Marken bis zum Zugende",
        })
        effect.source = self.source
        turn = context.state.internal_turn.number
        standing_applies = effect.condition

        def _applies(event: GameEvent, ctx: GameContext) -> bool:
            if ctx.state.internal_turn.number != turn:
                if effect in player.player_effects:
                    player.player_effects.remove(effect)  # the turn is over: the effect has ended
                return False
            return standing_applies(event, ctx)

        effect.condition = _applies
        player.player_effects.append(effect)


class DisableDamagePreventionEffect(GameEffect):
    """RULE 615: "Damage can't be prevented this turn." (Insult //
    Injury/Isengard Unleashed, MEC-30) — untargeted, no recipient at all;
    just flips `GameState.damage_prevention_disabled` via `RulesEngine.
    disable_damage_prevention_this_turn`.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        context.disable_damage_prevention_this_turn()


class GrantDamageMultiplierThisTurnEffect(GameEffect):
    """RULE 616: "If a source you control would deal damage this turn, it
    deals double/triple that damage instead." (Insult // Injury/Isengard
    Unleashed, MEC-30) — the spell-cast sibling of `_double_damage_
    replacement`'s permanent-attached shape; see `RulesEngine.grant_damage_
    multiplier_this_turn`'s own docstring for why a separate method exists
    rather than reusing that factory directly from here.
    """

    def __init__(
        self, multiplier: int = 2, to_opponent_only: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.multiplier = multiplier
        self.to_opponent_only = to_opponent_only

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None or self.source is None:
            return
        context.grant_damage_multiplier_this_turn(
            controller, self.source, multiplier=self.multiplier,
            to_opponent_only=self.to_opponent_only,
        )


class PreventAllCombatDamageEffect(GameEffect):
    """RULE 615: "Prevent all combat damage that would be dealt this turn."
    (Fog) — deliberately a separate class from `PreventDamageEffect`
    rather than a third mode on it: that class's two modes both shield one
    resolved *recipient* (the caster, or a chosen target); this one has no
    recipient at all — every attacker's and every blocker's combat damage
    to *anyone* is prevented, for the rest of the turn, which is why it
    calls `RulesEngine.prevent_all_combat_damage_this_turn` instead of
    either of that class's per-recipient shield builders.

    ``exclude_subtype`` (Galadhrim Ambush) threads straight through to
    that method's own qualifier — see its docstring.
    """

    def __init__(
        self, source: Optional["GameObject"] = None, exclude_subtype: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.exclude_subtype = exclude_subtype

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.prevent_all_combat_damage_this_turn(player, exclude_subtype=self.exclude_subtype)


class RequestPreventDamageSourceEffect(GameEffect):
    """RULE 615/616.1d: "The next time a source of your choice [matching
    ``source_filter``] would deal damage to `<recipient>` this turn, prevent
    [half] that damage[, rounded up/down]." — the Circle of Protection/Rune
    of Protection family. Opens `RulesEngine._request_choose_objects`'s
    general chooser (a ``"remember_source"`` action) over every battlefield
    permanent matching ``source_filter`` (a `combat.matches_object_filter`-
    shaped dict — a colour, "an artifact source", a creature of an
    ETB-chosen type…), then grants a `RulesEngine.prevent_damage_to_player`/
    `_to_target`-shaped shield scoped to whichever one gets picked (RULE
    615's "next time" — self-expiring even if that source never actually
    deals damage this turn).

    Scoped to battlefield permanents only — RULE 609.7a's other two source
    kinds (a spell or an ability still on the stack) aren't offered, since
    `_request_choose_objects` only ever candidates `GameObject`s already on
    the battlefield. No card in this family's real pool needs to name an
    unresolved spell/ability, so this is a deliberate, documented
    simplification rather than a silent gap.

    ``target_kind``/``target`` (Circle of Despair/Martyr's Cause/Sanctum
    Guardian's "…would deal damage to **any target** this turn") route the
    *recipient* through ordinary RULE 115 targeting instead of this effect's
    own controller — the overwhelming majority of real cards ("…would deal
    damage to **you** this turn") leave both unset, so the shield simply
    protects the caster. ``amount``/``rider`` mirror
    `_prevent_damage_replacement`'s own vocabulary (an ``int``, ``"all"``, or
    ``{"half": "up"|"down"}``; `RulesEngine.apply_prevent_rider`'s follow-up
    shape) — Deflecting Palm/Reverse Damage-shaped.
    """

    def __init__(
        self,
        source_filter: Optional[dict] = None,
        target_kind: Optional[str] = None,
        target: Any = None,
        amount: Any = "all",
        rider: Any = None,
        optional: bool = False,
        recipient: Optional[str] = None,
        source: Optional["GameObject"] = None,
        once: bool = False,
    ) -> None:
        super().__init__(source)
        self.source_filter = dict(source_filter or {})
        self.amount = amount
        #: RULE 615: "the **next time** a source of your choice would deal damage ..." -- the shield ends after its
        #: first matching hit instead of lasting the whole turn (Dark Sphere).
        self.once = bool(once)
        self.rider = list(rider) if isinstance(rider, list) else (dict(rider) if rider else None)
        self.optional = optional
        self.target = target
        #: "…would deal damage to **enchanted creature** this turn" (Kithkin
        #: Armor, MEC-30) — the chosen-source family's own sibling of Family
        #: A's ``to="attached_permanent"``: reads ``self.source.attached_to``
        #: instead of the caster/an RULE 115 target. Mutually exclusive with
        #: ``target_kind`` (no real card needs both).
        self.recipient = recipient
        self.target_spec = (
            TargetSpec(kind=target_kind, count=1) if target_kind is not None else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        player = _controller_of(src, context)
        if player is None:
            return
        # "…would deal damage to you and/or creatures you control this
        # turn" (Shadowbane, MEC-30) — a dynamic recipient *set*, not one
        # resolved object, so it skips the single-``recipient_obj``
        # resolution below entirely; `_apply_chosen_object` reads this
        # scope key straight off ``prevent_shield`` instead of a fixed id.
        # ``"any"`` (Penance, MEC-30 — "…would deal damage this turn,
        # prevent that damage.", no "to you" at all) is the same idea taken
        # further: no recipient qualifier whatsoever, so `recipient_obj`
        # legitimately stays unresolved — `RulesEngine.prevent_damage_from_
        # source`'s own unscoped shape, reached via `_apply_chosen_object`'s
        # matching branch below.
        if self.recipient == "any":
            recipient_obj = None
        elif self.recipient == "you_and_creatures_you_control":
            recipient_obj = player
        elif self.recipient == "attached_permanent":
            host_id = getattr(src, "attached_to", None)
            recipient_obj = context.state.find_object(host_id) if host_id is not None else None
        elif self.target_spec is not None:
            chosen = _chosen_targets(targets, self.target_spec.effective_count, self.target)
            recipient_obj = chosen[0] if chosen else None
        else:
            recipient_obj = player
        if recipient_obj is None and self.recipient != "any":
            return
        from .. import combat  # local: avoid the combat<->effects import cycle

        candidates = [
            obj for obj in context.state.battlefield
            if combat.matches_object_filter(obj, self.source_filter, reference=src)
        ]
        recipient_is_player = recipient_obj is not None and not hasattr(recipient_obj, "instance_id")
        context.engine._request_choose_objects(
            player, candidates, "remember_source", count=1, optional=self.optional,
            prompt=f"{src.name}: Quelle wählen",
            source=src,
            prevent_shield={
                "recipient_id": (
                    (recipient_obj.id if recipient_is_player else recipient_obj.instance_id)
                    if recipient_obj is not None else None
                ),
                "recipient_is_player": recipient_is_player,
                "recipient_scope": (
                    self.recipient
                    if self.recipient in ("you_and_creatures_you_control", "any")
                    else None
                ),
                "amount": self.amount,
                "rider": self.rider,
                "once": self.once,
            },
        )


class RequestPreventDamageChosenColorEffect(GameEffect):
    """RULE 615/616.1d's "sources of **the color of your choice**" (Avacyn,
    Guardian Angel, PAR-78) — `RequestPreventDamageSourceEffect`'s sibling
    for a *colour* choice rather than a *source* choice: the shield ends up
    matching every source of the picked colour for the rest of the turn,
    not one pinned permanent, so there's no object chooser to open — just
    `RulesEngine._request_prevent_damage_chosen_color`'s own small WUBRG
    choice, which feeds the answer into the ordinary ``source_filter=
    {"color": …}`` key (PAR-78) once resolved.

    ``target_kind``/``target`` route the recipient through RULE 115
    targeting (Avacyn's own "another target creature"/"target player or
    planeswalker" shield); unset (no real printed card needs it) falls back
    to protecting the caster, matching `RequestPreventDamageSourceEffect`'s
    own default.
    """

    def __init__(
        self,
        target_kind: Optional[str] = None,
        target: Any = None,
        amount: Any = "all",
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.amount = amount
        self.target = target
        self.target_spec = (
            TargetSpec(kind=target_kind, count=1) if target_kind is not None else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        player = _controller_of(src, context)
        if player is None:
            return
        if self.target_spec is not None:
            chosen = _chosen_targets(targets, self.target_spec.effective_count, self.target)
            recipient = chosen[0] if chosen else None
        else:
            recipient = player
        if recipient is None:
            return
        context.engine._request_prevent_damage_chosen_color(player, recipient, amount=self.amount)


class RequestRedirectDamageSourceEffect(GameEffect):
    """RULE 616.1c "the next time a source of your choice would deal damage
    this turn, that damage is dealt to `<X>` instead" (Opal-Eye, Konda's
    Yojimbo, MEC-30) — `RequestPreventDamageSourceEffect`'s redirect
    sibling: opens the exact same chooser (a ``"remember_source_redirect"``
    action this time) over every battlefield permanent matching
    ``source_filter``, then grants a `RulesEngine.redirect_damage_from_
    source` shield instead of a prevention one. ``recipient="self"`` (the
    only real printed shape — "dealt to `<this permanent>` instead") reads
    this effect's own source as the new recipient.
    """

    def __init__(
        self,
        source_filter: Optional[dict] = None,
        amount: Any = "all",
        recipient: str = "self",
        optional: bool = False,
        source: Optional["GameObject"] = None,
        only_to_you: bool = False,
        once: bool = False,
        target_kind: str = "creature",
        protected_target_kind: Optional[str] = None,
        protected_scope: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        #: Harm's Way / Shining Shoal: "... would deal damage to **you and/or permanents | creatures you control**": the
        #: shielded recipients are this controller plus the named class of their permanents (RULE 109.4).
        self.protected_scope = protected_scope
        self.source_filter = dict(source_filter or {})
        self.amount = amount
        #: "the **next time** a source of your choice would deal damage to you this turn" (Beacon of Destiny): ends
        #: after the first matching hit (RULE 615/616.1).
        self.once = bool(once)
        self.recipient = recipient
        self.optional = optional
        #: "...would deal damage **to you** this turn" (Nova Pentacle): only damage headed for this effect's
        #: controller is redirected, not damage to anything else.
        self.only_to_you = only_to_you
        #: Kor Chant / Oracle's Attendants: "all damage that would be dealt this turn to **target creature** by a source
        #: of your choice is dealt to ~ / another target creature instead" -- the protected creature is an announced
        #: target (first); a target recipient follows it as a second, different one (RULE 115.1, 115.3).
        self.protected_target_kind = protected_target_kind
        if protected_target_kind is not None:
            self.target_spec = TargetSpec(kind=protected_target_kind)
            if recipient == "target":
                self.extra_target_specs = (TargetSpec(kind=target_kind, distinct_from_others=True),)
        elif recipient == "target":
            # "...is dealt to target creature [of an opponent's choice] instead" -- announced with the ability.
            self.target_spec = TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        player = _controller_of(src, context)
        if player is None:
            return
        picks = [t for t in (targets or []) if t is not None]
        protected_obj = None
        if self.protected_target_kind is not None:
            if not picks:
                return
            protected_obj, picks = picks[0], picks[1:]
        recipient_obj: Any = src if self.recipient == "self" else (picks[0] if picks else None)
        if recipient_obj is None and self.recipient != "source_controller":
            return
        recipient_is_player = recipient_obj is not None and not hasattr(recipient_obj, "instance_id")
        from .. import combat  # local: avoid the combat<->effects import cycle

        candidates = [
            obj for obj in context.state.battlefield
            if combat.matches_object_filter(obj, self.source_filter, reference=src)
        ]
        context.engine._request_choose_objects(
            player, candidates, "remember_source_redirect", count=1, optional=self.optional,
            prompt=f"{src.name}: Quelle wählen",
            source=src,
            redirect_shield={
                "recipient_id": (
                    None if recipient_obj is None
                    else recipient_obj.id if recipient_is_player else recipient_obj.instance_id
                ),
                "recipient_is_player": recipient_is_player,
                "protected_scope": self.protected_scope,
                "recipient_is_source_controller": self.recipient == "source_controller",
                "amount": self.amount,
                "only_to_player_id": player.id if self.only_to_you else None,
                "scope_player_id": player.id if self.protected_scope else None,
                "only_to_object_id": protected_obj.instance_id if protected_obj is not None else None,
                "once": self.once,
            },
        )


class RedirectDamageToTargetCreatureEffect(GameEffect):
    """"The next N damage that would be dealt to ~ this turn is dealt to
    target creature you control instead." (en-Kor family)."""

    def __init__(self, amount: Any = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.amount = amount
        self.target_spec = TargetSpec(kind="creature_you_control")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets or [None])[0]
        if self.source is not None and target is not None:
            context.engine.redirect_damage_from_target(self.source, target, self.amount)


class RedirectDamageShieldEffect(GameEffect):
    """RULE 616.1: a turn-scoped one-shot damage redirect -- "the next N damage that would be dealt to `<protected>` this
    turn is dealt to `<recipient>` instead" (Zealous Inquisitor, Vassal's Duty, Ward of Piety), "all [combat] damage that
    would be dealt to `<protected>` this turn is dealt to `<recipient>` instead" (Sivvi's Valor, Turn the Tables) and "the
    next time damage would be dealt to `<protected>` this turn, that damage is dealt to `<recipient>` instead"
    (Mirrorwood Treefolk, ``once``).

    ``protected`` is ``"self"`` / ``"you"`` / ``"you_and_self"`` / ``"you_and_permanents"`` / ``"attached"`` /
    ``"target"`` (RULE 115, ``target_kind`` + ``creature_filter``); ``recipient`` is ``"self"`` / ``"you"`` /
    ``"attached"`` / ``"target"``. At most one of the two is a target. A finite ``amount`` is a budget: a hit larger than
    what is left redirects only the remainder and the rest lands on the original recipient (RULE 616.1). A redirect is
    not a prevention (RULE 615), so it is not marked ``prevents_damage``. ``source_filter`` narrows the damage source with
    the standing-shield vocabulary (`replacements._source_relation_matches`: ``unblocked``, ``object_filter`` ...).
    """

    def __init__(
        self,
        amount: Any = "all",
        protected: str = "self",
        recipient: str = "self",
        target_kind: Optional[str] = None,
        creature_filter: Optional[dict] = None,
        optional: bool = False,
        once: bool = False,
        combat_only: bool = False,
        source_filter: Optional[dict] = None,
        source: Optional["GameObject"] = None,
        recipient_target_kind: Optional[str] = None,
        from_target_kind: Optional[str] = None,
        from_creature_filter: Optional[dict] = None,
        from_spell_filter: Optional[dict] = None,
    ) -> None:
        super().__init__(source)
        self.amount = amount
        self.protected = protected
        self.recipient = recipient
        self.once = bool(once)
        self.combat_only = bool(combat_only)
        self.source_filter = dict(source_filter or {})
        self.target_spec = (
            TargetSpec(kind=target_kind, optional=optional, creature_filter=creature_filter)
            if target_kind is not None else None
        )
        #: Mirror Strike / Shimian Night Stalker / Reverberation: "... that would be dealt [to you] this turn **by target
        #: `<creature | spell>`** is dealt to `<recipient>` instead" -- the one announced target is the damage *source*
        #: (RULE 115.1), so neither the protected nor the recipient role is a target.
        self.from_target_kind = from_target_kind
        if from_target_kind is not None:
            self.target_spec = TargetSpec(
                kind=from_target_kind, creature_filter=from_creature_filter, spell_filter=from_spell_filter,
            )
        #: Carom / Razia ("... to target creature ... is dealt to **another target** creature instead"): both roles are
        #: announced targets, the protected one first (RULE 115.1, printed order) and the recipient a different object
        #: (RULE 115.3 "another").
        self.two_targets = protected == "target" and recipient == "target" and from_target_kind is None
        if self.two_targets and recipient_target_kind is not None:
            self.extra_target_specs = (TargetSpec(kind=recipient_target_kind, distinct_from_others=True),)

    def _resolve(self, role: str, context: GameContext, controller: Any, chosen: list[Any]) -> Any:
        if role == "source_controller":
            return None  # read per damage event (`RulesEngine._redirect_damage_shield`)
        if role == "target":
            return chosen[0] if chosen else None
        if role == "you":
            return controller
        if role == "attached":
            host_id = getattr(self.source, "attached_to", None)
            return context.state.find_object(host_id) if host_id is not None else None
        return self.source

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        chosen = _chosen_targets(targets, 2 if self.two_targets else 1, None) if self.target_spec is not None else []
        source_filter = dict(self.source_filter)
        if self.from_target_kind is not None:
            if not chosen:
                return  # RULE 608.2b: the announced source is gone, nothing to redirect
            source_filter["source_instance_id"] = chosen[0].instance_id
            chosen = []  # the target was the damage source, not a protected / recipient role
        if self.two_targets and len(chosen) < 2:
            return
        recipient = self._resolve(self.recipient, context, controller, chosen[1:] if self.two_targets else chosen)
        if recipient is None and self.recipient != "source_controller":
            return
        protected_ids: set[Any] = set()
        scope_permanents = self.protected == "you_and_permanents"
        if self.protected in ("you", "you_and_self", "you_and_permanents"):
            protected_ids.add(controller.id)
        if self.protected in ("self", "you_and_self", "attached", "target"):
            obj = self._resolve("self" if self.protected == "you_and_self" else self.protected, context, controller, chosen)
            if obj is None:
                return
            protected_ids.add(getattr(obj, "instance_id", None) or obj.id)  # a permanent's instance id or a player's id
        context.engine._redirect_damage_shield(
            controller, self.source, recipient, protected_ids, scope_permanents,
            amount=self.amount, once=self.once, combat_only=self.combat_only, source_filter=source_filter,
            protect_any=self.protected == "any",
        )


class ChooseSourceCoinFlipEffect(GameEffect):
    """"Choose a source you control and flip a coin. If you win the flip,
    the next time that source would deal damage this turn, it deals
    double that damage instead. If you lose the flip, the next time it
    would deal damage this turn, prevent that damage." (Desperate Gambit,
    MEC-30 — the last card of the family, closing it out.)

    Structurally the chosen-source chooser family's third member: unlike
    `RequestPreventDamageSourceEffect`/`RequestRedirectDamageSourceEffect`,
    the candidate pool is narrowed to **battlefield permanents this
    effect's own controller controls** ("a source **you control**", RULE
    609.7a — not "of your choice" over anyone's permanents), and nothing
    is decided about win/lose until the pick actually resolves — the
    ``"remember_source_coinflip"`` action flips the coin (`RulesEngine.
    coin_flip`, RULE 705.1) *at that point* and branches into `RulesEngine.
    grant_damage_multiplier_from_source` (win) or the already-shipped
    `prevent_damage_from_source` (lose), both scoped to the one chosen
    permanent. No shield payload needed on the choice itself, since the
    chosen object already carries everything both branches need.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        player = _controller_of(src, context)
        if player is None:
            return
        candidates = list(context.state.permanents_controlled_by(player.id))
        context.engine._request_choose_objects(
            player, candidates, "remember_source_coinflip", count=1,
            prompt=f"{src.name}: Quelle für den Münzwurf wählen",
            source=src,
        )


class PreventDamageFromTargetEffect(GameEffect):
    """RULE 615/616.1d: "The next time target creature would deal damage
    this turn, prevent that damage." (Awe Strike/Dazzling Reflection) — the
    targeted, no-chooser-needed sibling of `RequestPreventDamageSourceEffect`:
    the source is already pinned by ordinary RULE 115 targeting, so this just
    opens `RulesEngine.prevent_damage_from_source`'s unscoped-recipient
    shield directly (protects *whoever* the target would have hit, not one
    fixed recipient) — no interactive "choose a source" step needed.
    """

    def __init__(
        self,
        target_kind: str = "creature",
        target: Any = None,
        count: int = 1,
        amount: Any = "all",
        rider: Any = None,
        source: Optional["GameObject"] = None,
        spell_filter: Optional[dict] = None,
        count_max: Optional[int] = None,
        count_selector: Optional[str] = None,
        combat_only: bool = False,
        creature_filter: Optional[dict] = None,
        duration: Optional[str] = None, condition: Optional[dict] = None,
    ) -> None:
        super().__init__(source)
        self.duration, self.duration_condition = duration, condition
        self.target = target
        self.amount = amount
        #: "prevent all combat damage that would be dealt by target **blocked** creature" (Benalish Missionary,
        #: Songstitcher's "attacking creature with flying"): the announced source is narrowed by the RULE 115 filter.
        #: "prevent all **combat** damage X target creatures would deal this turn" (Serene Sunset, RULE 510.2).
        self.combat_only = bool(combat_only)
        self.rider = list(rider) if isinstance(rider, list) else (dict(rider) if rider else None)
        #: "prevent all damage target instant or sorcery spell would deal this turn" (Hallow, PAR-216): the source is a
        #: spell on the stack, narrowed by `targeting.TargetSpec.spell_filter`.
        self.target_spec = TargetSpec(
            kind=target_kind, count=count, count_max=count_max, count_selector=count_selector,
            optional=count_selector is not None, spell_filter=spell_filter, creature_filter=creature_filter,
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..durations import apply_timed_prevention
        if apply_timed_prevention(self, context, targets):
            return
        chosen = _chosen_targets(targets, self.target_spec.effective_count, self.target)
        for obj in chosen:
            context.engine.prevent_damage_from_source(obj, self.amount, rider=self.rider, combat_only=self.combat_only)


class ExtraLandPlayEffect(GameEffect):
    """A one-shot "you may play N additional land(s) this turn" grant
    (Explore/Escape to the Wilds/Kiora's -1-shaped, RULE 305.2) — the
    resolve-time, single-turn sibling of the standing `"extra_land_drop"`
    `StaticAbility` a permanent like Exploration grants continuously
    (`game/continuous.py`'s `extra_land_plays_for`).

    Bumps the controller's `Player.extra_land_plays_this_turn` counter,
    which `GameEngine.can_play_land` adds to the per-turn cap alongside the
    standing static grant; `GameEngine.begin_turn` resets it to 0 each turn
    the same way `lands_played_this_turn` resets.
    """

    def __init__(self, count: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            player.extra_land_plays_this_turn += self.count


class GraveyardPlayPermissionThisTurnEffect(GameEffect):
    """"Until end of turn, you may play lands and cast spells from your
    graveyard." (Yawgmoth's Will-shaped, MEC-12) — a *player*-scoped
    standing permission, unlike `GraveyardCastPermissionEffect` (Lurrus-
    shaped), which lives on a permanent's own `static_effects` and vanishes
    the instant that permanent leaves the battlefield. The sorcery granting
    this one is already gone (to the graveyard, or — thanks to Yawgmoth's
    Will's own second clause below — exile) long before end of turn, so the
    permission is tracked on the player directly rather than scanned off a
    permanent. Stamps `Player.graveyard_play_permission_until_turn` to the
    current turn number; `game/graveyard_cast.py`'s `has_temporary_
    graveyard_play_permission` reads it back — a stamped turn number
    naturally "expires" the moment `GameState.internal_turn.number` advances, so
    nothing needs a separate sweep. Unlike every existing graveyard-cast
    permission source, this one covers lands too.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            player.graveyard_play_permission_until_turn = context.state.internal_turn.number


class GraveyardRedirectToExileEffect(GameEffect):
    """"If a card would be put into your graveyard from anywhere this
    turn, exile that card instead." (Yawgmoth's Will's own second clause,
    MEC-12) — the player-scoped, turn-limited sibling of
    `GraveyardCastPermissionEffect.exile_if_would_be_put_into_graveyard`'s
    per-*object* redirect (which only ever catches the one spell cast via
    its own permission): this one catches every card this player *owns*,
    from any zone, for any reason, for the rest of the turn. Stamps
    `Player.graveyard_redirect_to_exile_until_turn`, checked directly in
    `RulesEngine._move_to_graveyard` — the one choke point every
    graveyard-bound move funnels through — against whichever player owns
    the moving card, since a card only ever enters its own owner's
    graveyard (RULE 404.4/700.4), which is exactly what "your graveyard"
    means here.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            player.graveyard_redirect_to_exile_until_turn = context.state.internal_turn.number


class ExileTriggeringDiscardMayPlayThisTurnEffect(GameEffect):
    """"Whenever you discard a card, you may exile that card from your
    graveyard. If you do, you may play that card this turn." (Containment
    Construct; Conspiracy Theorist's "…cast it this turn"; Currency
    Converter's exile-only first half, PAR-60).

    Reads the firing `DISCARD_CARD` event's ``instance_id``, moves that
    object graveyard -> exile, and — unless ``play_permission`` is False —
    stamps `GameState.temp_play_permissions[iid]` to the current turn
    (the same turn-scoped play window `impulsive_draw`/Lukka use, read back
    by `GameEngine.can_play_land`/`can_cast`). Documented simplification:
    the printed "you may" is modeled as always doing it — exiling a
    just-discarded card to enable playing it is essentially always what the
    controller wants for these cards.
    """

    def __init__(self, play_permission: bool = True,
                 track_exiled_with: bool = False,
                 source: Optional["GameObject"] = None,
                 same_turn_only: bool = True) -> None:
        super().__init__(source)
        self.play_permission = bool(play_permission)
        #: ``False`` is "until the end of **your next turn**, you may play that card" (RULE 611.2; Moonstone, Harsh
        #: Mistress) -- the window the shared sweep ends at the holder's next-turn cleanup (`durations.py`).
        self.same_turn_only = bool(same_turn_only)
        #: Currency Converter (PAR-60) — "you may exile that card from your
        #: graveyard" with **no** play window: instead the exiled card's
        #: instance id is appended to this ability's own source
        #: `GameObject.exiled_with_ids` (MEC-21's accumulating tracker), so
        #: its separate ``{T}`` ability can cash one back out later.
        self.track_exiled_with = bool(track_exiled_with)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        iid = event.get("instance_id")
        if iid is None:
            return
        obj = context.state.find_object(iid)
        if obj is None or obj.zone != Zone.GRAVEYARD:
            return
        owner = None
        try:
            owner = context.state.player_by_id(obj.owner_id)
        except (KeyError, ValueError):
            return
        if obj in owner.graveyard:
            owner.graveyard.remove(obj)
        obj.zone = Zone.EXILE
        owner.exile.append(obj)
        if self.play_permission:
            # Held by this ability's controller ("you may play that card"); the shared grant records the holder, which
            # the cleanup sweep needs to end a permission at all (an unheld one was never swept).
            holder = _controller_of(self.source, context) or owner
            context.engine._grant_temp_play_permission(
                obj, holder, self.source.name if self.source is not None else None, self.same_turn_only, None,
            )
        if self.track_exiled_with and self.source is not None:
            context.state.track_exiled_with(self.source, obj, context.resolving_source_incarnation)


class CurrencyConverterCashOutEffect(GameEffect):
    """"{T}: Put a card exiled with this artifact into its owner's graveyard.
    If it's a land card, create a Treasure token. If it's a nonland card,
    create a 2/2 black Rogue creature token." (Currency Converter, PAR-60.)

    Reads this ability's own source `GameObject.exiled_with_ids` (the
    accumulating MEC-21 tracker `ExileTriggeringDiscardMayPlayThisTurnEffect`
    with ``track_exiled_with=True`` fills from the discard trigger). With one
    candidate it acts directly; with several it opens the general
    `_request_choose_objects` chooser (``"choose_permanent"`` action — a bare
    "stamp the pick, act in ``then_specs``" idiom, no zone concept of its
    own), running `currency_converter_resolve` once answered.
    """

    def _cash_out(self, context: GameContext, obj: "GameObject") -> None:
        from ...services.token_database import synthesize_token_card

        try:
            owner = context.state.player_by_id(obj.owner_id)
        except (KeyError, ValueError):
            return
        context.engine._move_to_graveyard(obj)  # RULE 614.1: exile to graveyard; a replacement may keep it exiled
        if self.source is not None and obj.instance_id in self.source.exiled_with_ids:
            self.source.exiled_with_ids.remove(obj.instance_id)
        controller_id = getattr(self.source, "controller_id", None) or owner.id
        if type_line_has_type(obj.card.type_line, "land"):  # RULE 205.2a: not the "Lander" subtype
            card = synthesize_token_card("Treasure")
        else:
            card = synthesize_token_card(
                "Rogue", power=2, toughness=2, colors=["B"], subtypes=["Rogue"],
            )
        context.create_token(controller_id, card, 1)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        player = _controller_of(self.source, context)
        if player is None:
            return
        from ..linked_exile import linked_cards
        cands = linked_cards(context.state, self.source, context.resolving_source_incarnation)
        if not cands:
            return
        if len(cands) == 1:
            self._cash_out(context, cands[0])
            return
        context.engine._request_choose_objects(
            player, cands, "choose_permanent", count=1, optional=False,
            prompt="Currency Converter: verbannte Karte in den Friedhof legen",
            source=self.source,
            then_specs=[{"type": "currency_converter_resolve", "params": {}}],
        )


class CurrencyConverterResolveEffect(CurrencyConverterCashOutEffect):
    """``then_specs`` tail of `CurrencyConverterCashOutEffect`'s multi-card
    branch: reads the pick back off ``source.chosen_permanent_id`` (stamped
    by the ``"choose_permanent"`` action) and cashes just that one out."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        iid = getattr(self.source, "chosen_permanent_id", None)
        self.source.chosen_permanent_id = None
        if iid is None:
            return
        obj = context.state.find_object(iid)
        if obj is not None and obj.zone == Zone.EXILE:
            self._cash_out(context, obj)


class ExchangeLifeTotalsEffect(GameEffect):
    """"Two target players exchange life totals." (Soul Conduit, MEC-43
    round 2; PAR-29) — a genuine simultaneous swap, distinct from every
    other life effect in this file (`GainLifeEffect`/`LoseLifeEffect`, both
    single-player deltas): neither player's life total is set *to* a
    number, each just receives the *other's* current one, in one atomic
    step so a same-resolution "then" clause reading either player's life
    sees the post-swap value.

    RULE 701.10's other printed shape — "`<source's controller>` exchange[s]
    life totals with target opponent/player." (Magus of the Mirror/Mister
    Negative) — is this effect's own controller plus one `TargetSpec`
    rather than two, the same self+target/two-target split
    `ExchangeControlEffect` uses: ``target_kind=None`` (the default) keeps
    the original two-target mode, a real ``target_kind`` switches to it.

    Not modeled as a gain/loss for either player (no `GAIN_LIFE`/
    `LOSE_LIFE` event fires) — an exchange is its own RULE 119 category,
    and every real card of this shape prints no "you gain/lose life"
    follow-up that would depend on one firing.
    """

    def __init__(
        self, source: Optional["GameObject"] = None, target_kind: Optional[str] = None,
        life_difference_at_most: Optional[int] = None,
    ) -> None:
        super().__init__(source)
        self._two_target_mode = target_kind is None
        self.target_spec = (
            TargetSpec(kind="player", count=2) if self._two_target_mode
            else TargetSpec(kind=target_kind)
        )
        #: PAR-30 (RULE 701.10 residue, Psychic Transfer) — "if the
        #: difference between your life total and target player's life
        #: total is N or less, exchange life totals with that player." A
        #: pre-effect numeric gate RULE 115 has no vocabulary for (the
        #: comparison is between two *life totals*, not a static creature
        #: characteristic `ConditionalEffect` could read off a target) —
        #: checked here at resolution instead, the same "no `legal_targets`/
        #: client change" idiom `ExchangeControlEffect._cross_target_ok`
        #: uses: the swap just doesn't happen if the gap is too wide.
        self.life_difference_at_most = life_difference_at_most

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        chosen = list(targets or [])
        if self._two_target_mode:
            if len(chosen) != 2:
                return
            a, b = chosen
        else:
            a = _controller_of(self.source, context)
            b = chosen[0] if chosen else None
            if a is None or b is None:
                return
        if self.life_difference_at_most is not None and abs(
            (a.life or 0) - (b.life or 0)
        ) > self.life_difference_at_most:
            return
        a.life, b.life = b.life, a.life


class ExchangeLifeTotalWithToughnessEffect(GameEffect):
    """"Exchange target opponent's life total with this creature's toughness."
    (Tree of Perdition — RULE 701.12; rulings 2016-07-13.)

    Not a player↔player swap like `ExchangeLifeTotalsEffect`. On resolution:

    * the opponent's life total becomes ~'s *former* (derived) toughness,
      reached by an ordinary life gain/loss so replacement/"whenever you
      gain/lose life" effects interact (ruling 1);
    * ~'s **base** toughness is set to the opponent's former life total — a
      permanent layer-7b `pt_set` (``power=None``, toughness only) parked in
      `GameState.floating_statics`, so Auras/Equipment/counters still stack
      on top afterward (ruling 2);
    * if ~ has left the battlefield by the time this resolves, nothing
      happens at all (ruling 3).
    """

    def __init__(self, source: Optional["GameObject"] = None, player_scope: str = "opponent") -> None:
        super().__init__(source)
        #: ``"you"`` — "Exchange **your** life total with ~'s toughness." (Tree of Redemption): no target, the
        #: controller's own life.
        self.player_scope = player_scope
        self.target_spec = TargetSpec(kind="opponent") if player_scope == "opponent" else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        picks = list(targets or [])
        player = _controller_of(self.source, context) if self.player_scope == "you" else (picks[0] if picks else None)
        src = self.source
        if player is None or src is None:
            return
        # ruling 3 — ~ must still be on the battlefield to make the exchange.
        if src not in context.state.battlefield:
            return
        former_toughness = int(getattr(src, "toughness", 0) or 0)
        former_life = int(getattr(player, "life", 0) or 0)
        delta = former_toughness - former_life
        if delta > 0:
            context.gain_life(player, delta)
        elif delta < 0:
            context.lose_life(player, -delta)
        # ~'s base toughness becomes the opponent's former life total,
        # permanently (no duration) — later P/T layers still apply.
        ability = EffectRegistry.create("pt_set", {"power": None, "toughness": former_life})
        if isinstance(ability, StaticAbility):
            ability.source = src
            ability.timestamp = context.state.next_timestamp()
            ability.affects = "objects"
            ability.object_ids = [src.instance_id]
            context.state.floating_statics.append(ability)
        context.recompute()


class TripleExchangeEffect(GameEffect):
    """"Exchange life totals with that player, exchange control of all
    permanents you and that player control, and exchange cards in your
    hands, cards in your libraries, and cards in your graveyards." (Mirror
    Mirror, delayed to "the beginning of the next end step" — see
    `CreateDelayedTriggerEffect`'s ``capture="target_player"``, which
    stamps ``player`` here with the player chosen when the ability first
    resolved, since the delayed firing itself carries no target of its own).

    RULE 701.10's three swaps, all at once. Not modeled as three separate
    registered effects composed in the delayed trigger's own ``effects``
    list: `ExchangeControlEffect`'s battlefield swap only ever handles ONE
    RULE 115-targeted pair, never "every permanent both players control" —
    an untargeted mass form this card is the only one to want — so the
    whole thing is one bespoke effect instead of three ordinary ones.

    Hand/library/graveyard are all owner-scoped zones (RULE 400.3 — each
    player has their own), so "exchanging" their contents genuinely swaps
    **ownership** of every card in them (RULE 701.10h), unlike the
    battlefield swap (control only, ownership never moves for a permanent
    exchange). Exile/command/the stack are untouched — not part of the
    printed effect.
    """

    def __init__(self, source: Optional["GameObject"] = None, player: Optional["Player"] = None) -> None:
        super().__init__(source)
        self.player = player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        you = _controller_of(self.source, context)
        them = self.player
        if you is None or them is None or you is them:
            return
        you.life, them.life = them.life, you.life
        for obj in context.state.permanents():
            if obj.controller_id == you.id:
                gain_control(context.state, obj, them.id)
                obj.summoning_sick = True
            elif obj.controller_id == them.id:
                gain_control(context.state, obj, you.id)
                obj.summoning_sick = True
        context.recompute()
        for zone in (Zone.HAND, Zone.LIBRARY, Zone.GRAVEYARD):
            you_cards = list(you.zones.get(zone, []))
            them_cards = list(them.zones.get(zone, []))
            for obj in you_cards:
                obj.owner_id = them.id
                obj.controller_id = them.id
            for obj in them_cards:
                obj.owner_id = you.id
                obj.controller_id = you.id
            you.zones[zone], them.zones[zone] = them_cards, you_cards


class JuxtaposeEffect(GameEffect):
    """"You and target player exchange control of the creature you each
    control with the greatest mana value. Then exchange control of
    artifacts the same way." (Juxtapose) — RULE 701.10's own "the X with
    the greatest mana value" dynamic selection, run twice (creatures, then
    artifacts) against the same pair of players.

    **Documented simplification**: "If two or more permanents a player
    controls are tied for greatest, their controller chooses one of them."
    is read as the lowest ``instance_id`` among the tied permanents (the
    one that entered the battlefield first) rather than an interactive
    choice — a real board tie has no gameplay-relevant difference between
    the tied permanents' mana values, so this one card doesn't justify a
    new interactive-choice type of its own.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="player")

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    @staticmethod
    def _greatest(state: "GameState", player_id: str, want_creature: bool) -> Optional["GameObject"]:
        candidates = [
            o for o in state.permanents()
            if o.controller_id == player_id
            and (o.is_creature if want_creature else bool(o.is_artifact))
        ]
        if not candidates:
            return None
        best_mv = max(o.mana_value or 0 for o in candidates)
        tied = [o for o in candidates if (o.mana_value or 0) == best_mv]
        return min(tied, key=lambda o: o.instance_id)

    def _swap_round(self, context: GameContext, you: "Player", them: "Player", want_creature: bool) -> None:
        mine = self._greatest(context.state, you.id, want_creature)
        theirs = self._greatest(context.state, them.id, want_creature)
        if mine is None or theirs is None:
            return
        exchange_control(context.state, mine, theirs)
        mine.summoning_sick = True
        theirs.summoning_sick = True

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        you = _controller_of(self.source, context)
        them = targets[0] if targets else None
        if you is None or them is None or you is them:
            return
        self._swap_round(context, you, them, want_creature=True)
        self._swap_round(context, you, them, want_creature=False)
        context.recompute()


class CulturalExchangeRound2Effect(GameEffect):
    """`CulturalExchangeEffect`'s own second interactive round — see its
    docstring. Threaded through as a plain `EffectSpec` payload (``from_
    player_id``/``to_player_id``, both resolved player ids from the first
    round's own two RULE 115 targets, not card text) rather than a second
    `GameContext.previous_targets`-style referent, since the first round's
    ``_request_choose_objects`` needs a concrete `EffectSpec` to hand its own
    ``then_specs``/``else_specs`` — the "run round 2 regardless of round 1's
    outcome" combination `CulturalExchangeEffect.apply` sets both to.
    """

    def __init__(
        self, source: Optional["GameObject"] = None,
        from_player_id: Optional[str] = None, to_player_id: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.from_player_id = from_player_id
        self.to_player_id = to_player_id

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from_player = context.state.player_by_id(self.from_player_id) if self.from_player_id else None
        caster = _controller_of(self.source, context)
        if from_player is None or self.to_player_id is None or caster is None:
            return
        candidates = [
            o for o in context.state.permanents()
            if o.controller_id == from_player.id and o.is_creature
        ]
        if not candidates:
            return
        context.engine._request_choose_objects(
            caster, candidates, "gain_control_for", count=len(candidates), optional=True,
            source=self.source, control_recipient_id=self.to_player_id,
            prompt="Kreatur an den anderen Spieler abgeben?",
        )


class CulturalExchangeEffect(GameEffect):
    """"Choose any number of creatures target player controls. Choose the
    same number of creatures another target player controls. Those players
    exchange control of those creatures. (This effect lasts indefinitely.)"
    (Cultural Exchange) — two independent RULE 115 player targets, then two
    chained interactive rounds: this ability's own controller picks any
    number of the *first* target's creatures to hand to the *second*
    (`RulesEngine._request_choose_objects`, action ``"gain_control_for"``),
    then — via `CulturalExchangeRound2Effect`, run through the first
    round's own ``then_specs``/``else_specs`` so it fires either way — the
    same from the second target's creatures back to the first.

    **Documented simplification**: the printed "choose the **same**
    number" — the second round's count matching however many the first
    round picked exactly — isn't modeled; both rounds are independently
    "any number of" instead (`_request_choose_objects` has no "count =
    however many a separate, already-finished choice ended up with"
    primitive, and this is the only card that would ever need one). The
    actual control transfer — every creature picked from the first target
    moves to the second and vice versa — is otherwise exact, including
    "lasts indefinitely" (a bare `controller_id` reassignment, permanent
    like every other exchange-control effect, never a duration-bounded
    grab).
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="player")
        self.extra_target_specs = (TargetSpec(kind="player"),)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        a = targets[0] if targets and len(targets) > 0 else None
        b = targets[1] if targets and len(targets) > 1 else None
        caster = _controller_of(self.source, context)
        if a is None or b is None or a is b or caster is None:
            return
        round2 = [{
            "type": "cultural_exchange_round2",
            "params": {"from_player_id": b.id, "to_player_id": a.id},
        }]
        a_creatures = [
            o for o in context.state.permanents() if o.controller_id == a.id and o.is_creature
        ]
        if not a_creatures:
            context.apply_effect_specs(round2, self.source)
            return
        context.engine._request_choose_objects(
            caster, a_creatures, "gain_control_for", count=len(a_creatures), optional=True,
            source=self.source, control_recipient_id=b.id,
            prompt="Kreatur an den anderen Spieler abgeben?",
            then_specs=round2, else_specs=round2,
        )


#: `LoseLifeEffect`'s mass-selector vocabulary ("each opponent loses N
#: life"/"each player loses N life", RULE 601.2c) — the same closed,
#: untargeted-group shape `DealDamageEffect`'s `_DAMAGE_SELECTORS` uses (no
#: "each_creature" here — life loss never targets a creature).
_LOSE_LIFE_SELECTORS: frozenset[str] = frozenset({"each_player", "each_opponent"})


class LoseLifeEffect(GameEffect):
    """A player loses ``amount`` life (RULE 118/119) — untargeted.

    ``selector="defending_player"`` (afflict, RULE 702.130) resolves the
    player dynamically at apply-time via `_defending_player_of`, since the
    same bound ability fires against a different defender each combat;
    a plain ``player``/target keeps the shape every other simple player
    effect (`GainLifeEffect`, `DiscardEffect`) already uses.
    ``selector="each_opponent"``/``"each_player"`` (RULE 601.2c) instead
    hits every matching player, the same mass-effect shape
    `DealDamageEffect.selector` uses for "~ deals N damage to each player".
    ``selector="event_player"`` (Sheoldred, the Apocalypse's "whenever an
    opponent draws a card, **they** lose 2 life.") resolves against
    whoever the *firing event itself* names (`_event_player`, the same
    "that player" idiom `DealDamageEffect.selector` already uses for a
    damage trigger) rather than this ability's controller.

    Like `GainLifeEffect`, the plain (no-selector) path never falls back to
    a shared ``targets`` list — this effect declares no `target_spec` of
    its own, so any ``targets`` passed to `apply` belong to a *different*
    effect in the same chain (Infernal Grasp's "Destroy target creature.
    You lose 2 life.", Deathrite Shaman's exile-then-drain ability, …).
    """

    def __init__(
        self,
        amount: int = 0,
        player: Any = None,
        selector: Optional[str] = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        player_id: Optional[str] = None,
        previous_subject: bool = False,
        measure_per_player: bool = False,
    ) -> None:
        super().__init__(source)
        self.measure_per_player = measure_per_player
        #: How much: a number or an `effect_amounts` operand (Sanguine Bond's "that much life",
        #: Throne of the God-Pharaoh's "equal to the number of tapped creatures you control",
        #: Rug of Smothering's "for each spell they've cast this turn").
        self.amount = amount
        #: "Target player draws cards… **and loses** half their life."
        #: (MEC-43 round 2, Peer into the Abyss) — the same player
        #: `DrawCardEffect`'s own target requirement already picked
        #: (`GameContext.previous_targets`, the "It fights…"/"Tap target
        #: land. It doesn't untap…" pronoun idiom `FightEffect`/
        #: `GrantUntilEffect` already use), not a second RULE 115 target of
        #: this effect's own — the real card only ever targets once.
        self.previous_subject = previous_subject
        self.player = player
        #: A specific player named by *id* rather than by object — the only
        #: form a serialized `EffectSpec` can carry (Professor Onyx's
        #: per-opponent "if you don't, they lose 3 life" branch, built fresh
        #: at answer time from spec data).
        self.player_id = player_id
        self.selector = selector
        # "Target player … loses 2 life" (Sign in Blood-shaped, sharing its
        # target with a sibling `DrawCardEffect` on the same spell) — opt-in
        # only, so every existing untargeted/selector caller keeps reading
        # no shared ``targets`` list at all (see the class docstring).
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        amount = self._measured(self.amount, context, targets)
        if amount <= 0 and not self.measure_per_player:
            return
        if self.selector in _LOSE_LIFE_SELECTORS:
            controller_id = getattr(self.source, "controller_id", None)
            for p in context.state.living_players():
                if self.selector == "each_opponent" and p.id == controller_id:
                    continue
                measured = amount
                if self.measure_per_player:
                    from ..effect_amounts import amount_of
                    measured = amount_of({**self.amount, "of": "target"}, context, self.source, [p])
                context.lose_life(p, measured)
            return
        player = self._operand_player(context, targets, self.player) or (
            None if isinstance(self.player, (str, dict)) else self.player
        )
        if player is None and isinstance(self.player, dict):
            # RULE 506.2 / 508.1b: an explicit player operand ("defending player", "that player") the event can't
            # name leaves nobody to lose the life -- never fall back to the ability's controller.
            return
        if player is None and self.player_id is not None:
            player = context.state.player_by_id(self.player_id)
        if player is None and self.previous_subject and context.previous_targets:
            player = context.previous_targets[0]
        if player is None and self.target_spec is not None:
            player = targets[0] if targets else None
        if player is None and self.selector == "defending_player":
            player = _defending_player_of(self.source, context)
        if player is None and self.selector == "event_player":
            player = _event_player(context, key="player_id")
        if player is None and self.selector == "cause_controller":
            # "…causes you to discard this card, that player loses 5 life."
            # (Psychic Purge, PAR-126) — whoever controls the spell/ability
            # that caused the discard (`DISCARD_CARD.cause_controller_id`).
            player = _event_player(context, key="cause_controller_id")
        if player is None and self.selector == "counter_recipient_controller":
            # "…its controller loses 1 life." (Auntie Ool) — the player
            # controlling the creature the firing `EventType.COUNTER`'s
            # counters went on.
            player = _event_player(context, key="recipient_controller_id")
        if player is None and self.selector == "attached_permanent_controller":
            # "Whenever enchanted creature attacks, its controller loses N
            # life." (Parasitic Impetus / Sinister Possession) — "its" is
            # the enchanted creature (RULE 303.4c); read the host live off
            # this Aura's own `attached_to`, then its current controller.
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            host_controller = getattr(host, "controller_id", None)
            if host_controller is not None:
                try:
                    player = context.state.player_by_id(host_controller)
                except (KeyError, ValueError):
                    player = None
        if player is None and self.selector == "active_player":
            # "At the beginning of each player's draw step, that player
            # loses 3 life…" (MEC-43 round 4F — Maralen of the Mornsong) —
            # the unscoped-trigger idiom `ExileTopOfLibraryEffect`'s own
            # ``player_selector="active_player"`` already uses (only the
            # active player ever has a draw step, so an unnarrowed "at the
            # beginning of the draw step" trigger fires once per turn, for
            # whoever that is); same sentinel `DealDamageEffect.selector`
            # already recognizes.
            player = context.state.active_player
        if player is None:
            player = _controller_of(self.source, context)
        context.lose_life(player, amount)


class AddPlayerCountersEffect(GameEffect):
    """"[Player] get[s] N [kind] counters." (RULE 122 — only "rad", RULE
    729, in practice today) — the oracle-text-facing sibling of
    `RulesEngine.add_player_counters`. Same target_kind/selector split as
    `GainLifeEffect`/`LoseLifeEffect`: untargeted (the effect's controller)
    by default, ``target_kind="player"`` for a real RULE 115 target, or
    ``selector="each_player"``/``"each_opponent"``/``"defending_player"``
    for a mass/combat-relative recipient.

    ``selector="defending_player"`` resolves against the *attacking*
    object, which for an Aura/Equipment-hosted "whenever enchanted/equipped
    creature attacks, defending player gets ~" ability (Acquired Mutation)
    is ``self.source``'s *host*, not the Aura/Equipment itself — only the
    actual attacker gets `combat_defender` stamped on it by
    `declare_attackers` (RULE 506.4). Resolved here rather than widening
    the shared `_defending_player_of` helper, since every existing caller
    (afflict) is already the attacking creature itself.
    """

    def __init__(
        self,
        amount: Any = 0,
        kind: str = "rad",
        player: Any = None,
        selector: Optional[str] = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.amount = amount
        self.kind = kind
        self.player = player
        self.selector = selector
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        # "you get that many {E}" (Empyreal Voyager) measures the firing event's amount.
        amount = self._measured(self.amount, context, targets)
        if self.selector in ("each_player", "each_opponent"):
            controller_id = getattr(self.source, "controller_id", None)
            for p in context.state.living_players():
                if self.selector == "each_opponent" and p.id == controller_id:
                    continue
                context.add_player_counters(p, amount, self.kind, source=self.source)
            return
        player = self.player
        if isinstance(player, (str, dict)):
            # A player operand ("that player" — `{"of": "event_player"}`): no referent means nobody gets them.
            player = self._operand_player(context, targets, player)
            if player is None:
                return
        if player is None and self.target_spec is not None:
            player = targets[0] if targets else None
        if player is None and self.selector == "defending_player":
            host = self.source
            attached_to = getattr(host, "attached_to", None)
            if attached_to is not None:
                resolved = context.state.find_object(attached_to)
                if resolved is not None:
                    host = resolved
            player = _defending_player_of(host, context)
        if player is None:
            player = _controller_of(self.source, context)
        if player is not None:
            context.add_player_counters(player, amount, self.kind, source=self.source)


class LoseAllPlayerCountersEffect(GameEffect):
    """"[Player] loses all [kind] counters." (RULE 122's removal sibling —
    Survivor's Med Kit's "Target player loses all rad counters.") Reads the
    live count at apply time and removes exactly that many via
    `RulesEngine.add_player_counters`'s existing non-positive-amount path
    (bypasses RULE 616.1 replacements, same as any other counter removal).
    """

    def __init__(
        self,
        kind: str = "rad",
        player: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        selector: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.kind = kind
        self.player = player
        #: "Each opponent loses all counters." (Final Act): ``"each_opponent"`` / ``"each_player"`` act on every such
        #: player instead of one chosen or default player. ``kind`` of ``"all"`` / ``"*"`` (the any-kind marker the
        #: counter vocabulary reserves) removes counters of every kind the player has.
        self.selector = selector if selector in ("each_opponent", "each_player") else None
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None

    def _lose_all(self, context: GameContext, player: Any) -> None:
        # RULE 122.1: poison is a player counter too, stored on its own attribute (`Player.add_counters`).
        kinds = [*player.counters, "poison"] if self.kind in ("all", "*") else [self.kind]
        for kind in kinds:
            current = player.poison if kind == "poison" else player.counters.get(kind, 0)
            if current > 0:
                context.add_player_counters(player, -current, kind, source=self.source)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.selector is not None:
            # RULE 101.4: each affected player loses their own counters, in APNAP order.
            controller = _controller_of(self.source, context)
            for victim in context.state.living_players_apnap():
                if self.selector == "each_player" or (controller is not None and victim.id != controller.id):
                    self._lose_all(context, victim)
            return
        player = self.player
        if player is None and self.target_spec is not None:
            player = targets[0] if targets else None
        if player is None:
            player = _controller_of(self.source, context)
        if player is None:
            return
        self._lose_all(context, player)


#: The fractions of a pool an edict can name: "half" and "a third" (every printed card).
POOL_FRACTION_DIVISORS = (2, 3)


#: The actions a `SacrificeEffect` pick can take: a player acts on a permanent they control that they choose.
OWN_POOL_PICK_ACTIONS: tuple[str, ...] = ("sacrifice", "exile", "return_to_hand")


class SacrificeEffect(GameEffect):
    """A player sacrifices up to ``count`` permanents matching ``what``
    (RULE 701.17) — untargeted; a real RULE 601.2c-style choice via
    `RulesEngine.sacrifice`/`_request_choose_objects`, not an auto-pick
    (`GameEngine._sacrifice_candidate`'s non-interactive convention is a
    *cost*-payment concern, a synchronous call that can't pause for a
    chooser — this is an effect resolving, which can).

    ``selector="defending_player"`` (annihilator, RULE 702.86) resolves the
    player dynamically at apply-time, the same way `LoseLifeEffect` does;
    ``selector="each_opponent"`` runs the sacrifice once per opponent
    (Professor Onyx's −3).

    ``greatest_power`` narrows the choice to "a creature with the greatest
    power among creatures that player controls" (Professor Onyx again) —
    still an auto-pick (`max()`) among the tied leaders rather than routed
    through the chooser, since only a tie among several actually leaves
    anything to decide and no shipped card sacrifices more than one this
    way (recomputing "greatest" between interactive picks isn't modeled).

    ``player`` also accepts a ``{"of": …, "as": "controller"|"owner"}``
    referent (PAR-117 — "whenever enchanted creature leaves the
    battlefield, **its controller** sacrifices a creature of their
    choice." / "whenever a creature enters, **its controller** sacrifices
    a creature or land of their choice.") — resolved the same way
    `GainLifeEffect`/`LoseLifeEffect`/`DrawCardEffect`/`DiscardEffect`
    already read one, through `GameEffect._operand_player`. Unlike those,
    this class's untargeted fallback is `targets[0] if targets else None`
    rather than `_resolve_target_or_controller`'s own chain (see the
    ``target_spec`` field below), so the operand is tried first and the
    existing fallback continues unchanged when it resolves to nobody.
    """

    def __init__(
        self,
        count: "int | str" = 1,
        what: str = "permanent",
        player: Any = None,
        selector: Optional[str] = None,
        greatest_power: bool = False,
        target_kind: Optional[str] = None,
        source: Optional["GameObject"] = None,
        greatest: Optional[str] = None,
        action: str = "sacrifice",
        chooser: Optional[str] = None,
        object_filter: Optional[dict[str, Any]] = None,
        least: Optional[str] = None,
        pool_fraction: Optional[dict[str, Any]] = None,
        unable_effects: Optional[list[dict[str, Any]]] = None,
        exclude_source: bool = False,
        shares_type_with: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        #: ENG-64 / RULE 603.2: "each opponent sacrifices a permanent of their choice **that shares a card type with
        #: it**" (Martyr's Bond) -- an `effects.core.GROUP_REFERENCES` name whose object (last known information if it
        #: left the battlefield, RULE 608.2h) the sacrificed permanent must share a card type with. Only the mass edict
        #: (`_sacrifice_each_simultaneously`) reads it; any other shape does nothing rather than ignore the condition.
        self.shares_type_with = shares_type_with if shares_type_with in GROUP_REFERENCES else None
        #: "sacrifice a creature **other than ~**" / "sacrifice **another** artifact" (Lord of the Pit, Rust
        #: Elemental; RULE 109.5): the ability's own source is not an eligible pick.
        self.exclude_source = bool(exclude_source)
        #: PAR-320: "sacrifices **half** the non-god creatures they control of their choice, rounded down" (Zodiark,
        #: Rakdos the Defiler, Lord Xander) / "a third of ..." -- ``{"divisor": 2|3, "round_up": bool}``. The number is
        #: counted per player over that player's own eligible pool when they choose (RULE 107.1a: rounded down unless
        #: the card says up); ``count`` is ignored then.
        divisor = (pool_fraction or {}).get("divisor") if isinstance(pool_fraction, dict) else None
        self.pool_fraction = (
            {"divisor": divisor, "round_up": bool(pool_fraction.get("round_up"))}
            if isinstance(divisor, int) and not isinstance(divisor, bool) and divisor in POOL_FRACTION_DIVISORS else None
        )
        #: PAR-320 "...If the player can't, they lose 5 life." (Cruel Reality): serialized specs run against the
        #: sacrificing player when that player had fewer eligible permanents than the count (nothing, or not enough, to
        #: sacrifice). A single-player edict only: a mass edict keeps the sequential path's no-rider reading.
        self.unable_effects = list(unable_effects or [])
        #: PAR-317: "sacrifices a creature with the **least power** among creatures they control" (Witch-king, Bringer
        #: of Ruin) -- the mirror of ``greatest``: the pick narrows to the tied *lowest* (``"power"`` or
        #: ``"mana_value"``), and a tie is that player's own choice among the tied (RULE 701.17a).
        self.least = least if least in ("power", "mana_value") and not greatest and not greatest_power else None
        #: PAR-281: "sacrifices a creature of their choice **with flying**" / "**with mana value 3 or less**" (Clip Wings,
        #: Exile into Darkness) -- a `combat.matches_object_filter` dict narrowing the candidates beside ``what``
        #: (RULE 701.17a: only a permanent that has the quality can be sacrificed to it). Plain edicts only.
        self.object_filter = dict(object_filter) if isinstance(object_filter, dict) and object_filter else None
        #: ``"opponent"`` -- "sacrifice a land **of an opponent's choice**" (Demonic Hordes, MEC-118): resolve-time,
        #: untargeted, so the sacrificing player keeps the sacrifice but an opponent picks which permanent goes
        #: (the controller names the opponent first when there are several).
        self.chooser = chooser if chooser == "opponent" else None
        #: "…a creature or planeswalker **with the greatest mana value** among creatures and planeswalkers they
        #: control" (Blot Out, Flare of Malice, Soul Shatter): ``"power"`` (the original ``greatest_power``) or
        #: ``"mana_value"`` narrow the pick to the tied leaders, among which that player chooses (RULE 601.2c).
        self.greatest = "power" if greatest_power and not greatest else (greatest if greatest in ("power", "mana_value") else None)
        #: ``"exile"`` — "target opponent **exiles** a creature or planeswalker they control with the greatest
        #: mana value" (Blot Out, End of the Hunt): the same pick, a different action on it.
        #: PAR-291 M2: ``"return_to_hand"`` -- "each player returns a creature they control to its owner's hand" (Curfew):
        #: the same per-player pick of their own permanent, a different action on it (RULE 400.7 hand move).
        self.action = action if action in OWN_POOL_PICK_ACTIONS else "sacrifice"
        #: An int, or the ``"all_but_one"`` sentinel (`RulesEngine.sacrifice`
        #: resolves it against the live candidate count at apply-time).
        self.count = count
        self.what = what
        self.player = player
        self.selector = selector
        self.greatest_power = self.greatest == "power"
        #: The measured characteristic of either extreme (``greatest`` and ``least`` are mutually exclusive).
        self._extreme_stat = self.greatest or self.least
        #: ``target_kind="player"`` ("target player sacrifices a creature of
        #: their choice" — Diabolic Edict, and villainous/vote option bodies,
        #: ENG-33) opts into a real RULE 115 player target, exactly as
        #: `DiscardEffect`/`GainLifeEffect` do. Without a declared
        #: `target_spec` this effect keeps its untargeted `targets[0]`-when-
        #: present convention (villainous choice passes `targets=[facing]`).
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None

    #: A resumed continuation's own remaining-players list (see
    #: `_sacrifice_each_in_order`) — never set by a parsed `EffectSpec`
    #: (outside the whitelisted-param security boundary on purpose: this is
    #: pure runtime state, constructed only by this class itself), only by
    #: this class re-scheduling its own remainder.
    _remaining_players: Optional[list["Player"]] = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self._remaining_players is not None:
            self._sacrifice_each_in_order(context, self._remaining_players)
            return
        if self._sacrifice_each_simultaneously(context):
            return
        if self.shares_type_with is not None:
            return  # ENG-64: the shared-type condition has no sequential reading; never sacrifice without it
        if self.selector in ("each_opponent", "each_opponent_who_lost_life_this_turn"):
            controller_id = getattr(_controller_of(self.source, context), "id", None)
            # RULE 101.4: each affected player chooses in APNAP order, starting with the active player.
            players = [p for p in context.state.living_players_apnap() if p.id != controller_id]
            if self.selector == "each_opponent_who_lost_life_this_turn":
                # "Each opponent who lost life this turn sacrifices…" (Papalymo Totolymo).
                lost = getattr(context.state, "life_lost_this_turn", None) or {}
                players = [p for p in players if int(lost.get(p.id, 0) or 0) > 0]
            self._sacrifice_each_in_order(context, players)
            return
        if self.selector == "each_player":
            # RULE 601.2c mass edict — "each player sacrifices <what> of
            # their choice" (Accursed Marauder/Liliana, Dreadhorde General's
            # -4) — the `each_opponent` sibling that also includes the
            # ability's own controller.
            self._sacrifice_each_in_order(context, list(context.state.living_players_apnap()))
            return
        player = self._operand_player(context, targets, self.player) or (
            None if isinstance(self.player, (str, dict)) else self.player
        ) or (targets[0] if targets else None)
        if player is None and self.selector == "controller":
            controller_id = getattr(self.source, "controller_id", None)
            player = context.state.player_by_id(controller_id) if controller_id is not None else None
        if player is None and self.selector == "defending_player":
            player = _defending_player_of(self.source, context)
        if player is None and self.selector == "active_player":
            # "At the beginning of each opponent's end step, that player …" (Archfiend of Depravity) — whose turn it is.
            player = context.state.active_player
        if player is None:
            return
        self._sacrifice_one(context, player)

    def _sacrifice_each_simultaneously(self, context: GameContext) -> bool:
        """RULE 101.4 / 608.2e: "each opponent/player sacrifices a `<pool>` of their choice" -- every affected player
        chooses in APNAP order, and only after the last choice do all the chosen permanents leave together. The
        APNAP chooser (`ChoosePlayerObjectsEffect`) owns that; a player with nothing eligible is skipped.

        Returns whether it ran (the ranking / opponent-chooser / count>1 / "who lost life" shapes keep the sequential
        path: each of them picks per player by some other rule).
        """
        if (self.selector not in ("each_opponent", "each_player") or self._extreme_stat is not None or self.chooser
                or self.exclude_source or not isinstance(self.count, int) or self.count < 1 or self.unable_effects
                or self.action != "sacrifice" or _controller_of(self.source, context) is None):
            return False
        from .choices_actions import ChoosePlayerObjectsEffect

        shared_types = None
        if self.shares_type_with is not None:
            from .. import effect_conditions  # function-scoped: effects<->conditions cycle
            from ..continuous import card_types_of

            reference = effect_conditions.last_known_subject(self.shares_type_with, context, self.source)
            # RULE 205.2a: the card types of the referent, frozen now so a later player's choice still reads them.
            shared_types = sorted(card_types_of(reference)) if reference is not None else []
        ChoosePlayerObjectsEffect(
            player_scope=self.selector, action="sacrifice", source=self.source,
            permanent_filter=self.object_filter, sacrifice_what=self.what,
            sacrifice_count=self.count, sacrifice_fraction=self.pool_fraction,
            card_types_any=shared_types,
        ).apply(context)
        return True

    def _sacrifice_each_in_order(self, context: GameContext, players: list["Player"]) -> None:
        """`each_opponent`/`each_player` — one player's choice at a time.

        `context.sacrifice` opens a real `pending_choice` (RULE 601.2c)
        whenever a player has more matching permanents than ``count``.
        Looping every player synchronously in one `apply()` would silently
        overwrite an earlier player's still-unanswered prompt with a later
        one's — the game state holds exactly one `pending_choice` at a time
        (RULE 608.2, the same reason `_apply_effects_partitioned` parks a
        resolution's remaining *effects*; this is that same idiom one level
        down, for remaining *players* within a single effect). If a choice
        actually opened for this player and others remain, the rest are
        parked on `GameState.deferred_effects` as a fresh `SacrificeEffect`
        carrying just its own remaining-players list, resumed by
        `RulesEngine.resume_deferred_effects` once this one is answered.
        """
        state = context.state
        for i, player in enumerate(players):
            before = getattr(state, "pending_choice", None)
            self._sacrifice_one(context, player)
            opened = getattr(state, "pending_choice", None)
            if opened is not None and opened is not before and i + 1 < len(players):
                remainder = SacrificeEffect(
                    count=self.count, what=self.what, greatest=self.greatest, least=self.least, action=self.action,
                    source=self.source, object_filter=self.object_filter, pool_fraction=self.pool_fraction,
                    exclude_source=self.exclude_source,
                )
                remainder._remaining_players = players[i + 1:]
                state.deferred_effects.append(
                    {
                        "effects": [remainder],
                        "targets": None,
                        "target_groups": None,
                        "group_index": 0,
                        "source": self.source,
                        "previous_targets": list(getattr(context, "previous_targets", [])),
                        "created_objects": list(getattr(context, "created_objects", [])),
                    }
                )
                return

    def _pick_and_act_on_own(self, context: GameContext, player: "Player") -> None:
        """"<player> exiles / returns to its owner's hand `<pool>` they control": that player picks which of their
        own matching permanents (RULE 701.21-style, the affected player chooses), nothing when they control none.
        Unlike a sacrifice, an exile or a bounce is not stopped by "can't be sacrificed" (RULE 701.17a)."""
        from ..combat import matches_object_filter
        from ..rules.damage_death_mixin import _matches_permanent_type  # function-scoped: rules<->effects cycle

        pool = [
            o for o in context.state.permanents_controlled_by(player.id)
            if _matches_permanent_type(o, self.what)
            and (not self.object_filter or matches_object_filter(o, self.object_filter, state=context.state))
            and not (self.exclude_source and o is self.source)
        ]
        count = self.count if isinstance(self.count, int) else 1
        if not pool or count < 1:
            return
        context.engine._request_choose_objects(
            player, pool, self.action, count=min(count, len(pool)), source=self.source,
            prompt="Wähle eine eigene bleibende Karte",
        )

    def _sacrifice_one(self, context: GameContext, player: "Player") -> None:
        if self.chooser == "opponent" and self._extreme_stat is None:
            context.engine._request_opponent_sacrifice(player, self.what, self.count)
            return
        if self._extreme_stat is None and self.action != "sacrifice":
            self._pick_and_act_on_own(context, player)
            return
        if self._extreme_stat is None:
            count = self.count
            if self.pool_fraction is not None or self.unable_effects:
                from ..effect_amounts import pool_fraction as measure_fraction

                eligible = len(context.engine._sacrifice_candidates(
                    player, self.what, self.object_filter, self.source if self.exclude_source else None))
                if self.pool_fraction is not None:
                    from ..combat import matches_object_filter
                    from ..rules.damage_death_mixin import _matches_permanent_type
                    population = sum(_matches_permanent_type(o, self.what)
                        and (not self.object_filter or matches_object_filter(o, self.object_filter, state=context.state))
                        and (not self.exclude_source or o is not self.source)
                        for o in context.state.permanents_controlled_by(player.id))
                    count = measure_fraction(population, self.pool_fraction["divisor"], self.pool_fraction["round_up"])
                    if count <= 0:
                        return
                if self.unable_effects and isinstance(count, int) and eligible < count:
                    # RULE 701.17a: a player can't sacrifice what they don't control -- the rider is "if they can't".
                    specs = [{"type": "sacrifice", "params": {
                        "count": count, "what": self.what, "target_kind": "player", "object_filter": self.object_filter,
                        "exclude_self": self.exclude_source}}, *self.unable_effects]
                    context.engine._apply_effect_specs(
                        [{"type": "seq", "params": {"effects": specs}}], self.source, [player])
                    return
            if self.object_filter or self.exclude_source:
                context.engine.sacrifice(
                    player, self.what, count, object_filter=self.object_filter,
                    exclude=self.source if self.exclude_source else None, source=self.source)
            else:
                context.engine.sacrifice(player, self.what, count, source=self.source)
            return
        from ..combat import matches_object_filter
        from ..rules.damage_death_mixin import _matches_permanent_type  # function-scoped: rules↔effects cycle

        measure = (lambda o: o.power or 0) if self._extreme_stat == "power" else (lambda o: o.mana_value or 0)
        pool = [
            o for o in context.state.permanents_controlled_by(player.id)
            if _matches_permanent_type(o, self.what)
            and (not self.object_filter or matches_object_filter(o, self.object_filter, state=context.state))
            and not (self.action == "sacrifice" and o.cant_be_sacrificed_this_turn)
        ]
        if not pool or self.count != 1:
            return  # every printed "greatest" edict takes exactly one permanent
        top = (min if self.least else max)(measure(o) for o in pool)
        leaders = [o for o in pool if measure(o) == top]
        # With one leader there is nothing to choose, which `_request_choose_objects` resolves unasked; a tie is
        # that player's choice among the tied (Tariff's "if 2 or more … are tied for greatest, that player chooses 1";
        # RULE 701.17a for the "least" mirror: the tied owner picks which one goes).
        context.engine._request_choose_objects(
            player, leaders, self.action, count=1, source=self.source,
            prompt="Wähle eine Permanent mit dem niedrigsten Wert" if self.least else "Wähle eine Permanent mit dem höchsten Wert",
        )


class SacrificeChosenThenEffect(GameEffect):
    """"You may sacrifice up to N / any number of / one or more `<what>`.
    When you sacrifice one or more of them this way, `<payoff>` [with "that
    many"]." (MEC-103 — Ravenous Rotbelly, Nyssa of Traken.)

    The controller picks which permanents go through the ordinary
    `_request_choose_objects` chooser (RULE 701.21, untargeted — a *choice*,
    not a RULE 115 target). ``count`` is the ceiling: an int, or ``"any"`` for
    every matching permanent. What happened is then read back from the
    chooser: ``then_that_many`` carries the follow-up specs, whose ``"x"``
    sentinel is bound to the number actually sacrificed (`RulesEngine.
    _apply_choose_objects_tail`); ``trigger`` becomes a real RULE 603.12
    reflexive trigger, so its payoff may itself target ("tap up to that many
    target creatures"). Nothing fires when nothing was sacrificed.

    ``what`` is a type or subtype word (`continuous.matches_permanent_word` —
    a subtype word never falls through to "any permanent").
    """

    def __init__(
        self,
        what: str = "permanent",
        count: "int | str" = "any",
        effects: Optional[list[dict[str, Any]]] = None,
        trigger: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
        optional: bool = True,
        exclude_self: bool = False,
        measure: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.what = what
        self.count = count
        self.effects = list(effects or [])
        self.trigger = list(trigger or [])
        #: ``False`` for a mandatory "sacrifice another creature" (Disciple of Bolas) rather than
        #: the "you may" the MEC-103 cards print.
        self.optional = optional
        #: "…sacrifice **another** creature" — the source itself is not in the pool.
        self.exclude_self = exclude_self
        #: ``"power"`` binds the follow-up's ``"x"`` to the sacrificed creatures' total power
        #: ("…where X is that creature's power") instead of how many were sacrificed.
        self.measure = measure

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous  # function-scoped: effects↔continuous cycle

        player = _controller_of(self.source, context)
        if player is None:
            return
        pool = [
            o for o in context.state.permanents_controlled_by(player.id)
            if continuous.matches_permanent_word(o, self.what) and not o.cant_be_sacrificed_this_turn
            and not (self.exclude_self and o is self.source)
        ]
        count = len(pool) if self.count == "any" else min(int(self.count), len(pool))
        if count <= 0:
            return
        context.engine._request_choose_objects(
            player, pool, "sacrifice", count=count, optional=self.optional, source=self.source,
            prompt="Wähle Permanents zum Opfern",
            then_that_many={
                "effects": self.effects, "trigger": self.trigger,
                **({"measure": self.measure} if self.measure else {}),
            },
        )


class DiscardChosenThenEffect(GameEffect):
    """"You may discard one or more `<what>` cards. When you do, `<payoff>` [with "that many"]." (Loamcrafter Faun)
    — `SacrificeChosenThenEffect`'s hand-zone sibling: the controller picks any number of matching cards from
    their hand through the ordinary `_request_choose_objects` chooser (action ``discard``), ``then_that_many``
    binds the follow-up's ``"x"`` to how many were discarded, and ``trigger`` becomes a real RULE 603.12
    reflexive trigger so its payoff may target ("return up to that many target … cards from your graveyard").
    Nothing fires when nothing was discarded. ``what`` is a type word (`continuous.matches_permanent_word`)."""

    def __init__(
        self,
        what: str = "land",
        effects: Optional[list[dict[str, Any]]] = None,
        trigger: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.what = what
        self.effects = list(effects or [])
        self.trigger = list(trigger or [])

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous  # function-scoped: effects↔continuous cycle

        controller_id = getattr(self.source, "controller_id", None)
        if controller_id is None:
            return
        player = context.state.player_by_id(controller_id)
        pool = [card for card in player.hand if continuous.matches_permanent_word(card, self.what)]
        if not pool:
            return
        context.engine._request_choose_objects(
            player, pool, "discard", count=len(pool), optional=True, source=self.source,
            prompt="Karten zum Abwerfen wählen",
            then_that_many={"effects": self.effects, "trigger": self.trigger},
        )


class SacrificeSelfEffect(GameEffect):
    """"Sacrifice ~."/"Sacrifice this enchantment." (Dress Down/Underworld
    Breach-shaped standing end-step self-sac) — the effect's own source
    sacrifices itself, no player choice or RULE 115 target involved (RULE
    701.17). Uses `RulesEngine.put_into_graveyard` rather than `destroy`
    (RULE 701.16c: sacrifice isn't destruction, so it can't be regenerated),
    the same distinction `GameEngine._pay_activation_cost`'s own sacrifice
    cost-payment already makes.

    ``target_kind="trigger_subject"`` (PAR-123/128) is a bare "sacrifice it" under a group
    trigger — "Whenever another Goblin you control becomes blocked, sacrifice it" (Ib
    Halfheart): the permanent that fired the trigger (``trigger_event_key`` names the event
    field), not the Ability's own source.
    """

    def __init__(
        self, source: Optional["GameObject"] = None, target_kind: Optional[str] = None,
        trigger_event_key: Optional[str] = None, require_source_incarnation: bool = False,
    ) -> None:
        super().__init__(source)
        self.require_source_incarnation = bool(require_source_incarnation)
        self._trigger_subject_mode = target_kind == "trigger_subject"
        self.trigger_event_key = trigger_event_key or "instance_id"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        subject = self.source
        if self._trigger_subject_mode:
            iid = (context.trigger_event or {}).get(self.trigger_event_key)
            subject = context.state.find_object(iid) if iid is not None else None
            # RULE 701.17a: only a permanent on the battlefield can be sacrificed.
            if subject is not None and subject not in context.state.battlefield:
                return
        if self.require_source_incarnation:
            incarnation = context.resolving_source_incarnation
            player = _controller_of(self.source, context)
            if (subject is None or subject not in context.state.battlefield
                    or subject.cant_be_sacrificed_this_turn or player is None
                    or subject.controller_id != player.id
                    or (incarnation is not None and subject.zone_incarnation != incarnation)):
                return
        if subject is not None:
            context.put_into_graveyard(subject)


class SacrificeTargetEffect(GameEffect):
    """Sacrifice the loop item's permanent, with no new target selection.

    Used after a per-creature "unless" payment (Killing Wave).  The item
    was selected by the surrounding untargeted iteration, so it must not
    accidentally become a fresh RULE 115 target.
    """

    def __init__(self, controller_only: bool = False, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.controller_only = bool(controller_only)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        subject = (targets or [None])[0]
        if subject is not None and subject in context.state.battlefield:
            if self.controller_only:
                player = _controller_of(self.source, context)
                if player is None or subject.controller_id != player.id or subject.cant_be_sacrificed_this_turn:
                    return
                context.engine.note_sacrificed(self.source, subject)
            context.put_into_graveyard(subject)


class SacrificeControllerPermanentEffect(GameEffect):
    """Have the loop item's controller sacrifice a permanent of their choice."""

    def __init__(self, what: str = "permanent", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.what = what

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        subject = (targets or [None])[0]
        controller_id = getattr(subject, "controller_id", None)
        if controller_id is None:
            return
        player = context.state.player_by_id(controller_id)
        context.sacrifice(player, self.what, 1)


class SacrificeUnlessAttackedEffect(GameEffect):
    """"Sacrifice ~ unless it attacked this turn." (Instill Furor).

    This is an objective conditional consequence, not a payment choice:
    RULE 508's declaration path already records ``attacked_this_turn`` on
    the permanent, and that marker survives combat until cleanup.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is not None and not getattr(self.source, "attacked_this_turn", False):
            context.put_into_graveyard(self.source)


class HofriGhostforgeDiesEffect(GameEffect):
    """"Whenever another nontoken creature you control dies, exile it. If you
    do, create a token that's a copy of that creature, except it's a Spirit
    in addition to its other types and it has 'When this token leaves the
    battlefield, return the exiled card to its owner's graveyard.'" (Hofri
    Ghostforge, PAR-60.)

    Reads the firing DIES event's ``instance_id`` (the dead creature, now in
    its owner's graveyard), exiles it, and makes a token copy with Spirit
    added to its types (`RulesEngine.copy_permanent`'s ``add_subtypes``).
    Documented simplification: the "when this token leaves … return the
    exiled card to its owner's graveyard" rider is dropped — the reanimated
    Spirit copy is the effect's payoff.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        cid = getattr(self.source, "controller_id", None)
        iid = (context.trigger_event or {}).get("instance_id")
        if cid is None or iid is None:
            return
        dead = context.state.find_object(iid)
        if dead is None or dead.zone != Zone.GRAVEYARD:
            return
        context.exile(dead)
        context.engine.copy_permanent(cid, dead, 1, add_subtypes=["Spirit"])
        context.recompute()


class BrudicladCombatEffect(GameEffect):
    """"At the beginning of combat on your turn, create a 2/1 blue Phyrexian
    Myr artifact creature token. Then you may choose a token you control. If
    you do, each other token you control becomes a copy of that token."
    (Brudiclad, Telchor Engineer, PAR-60.)

    Makes the Myr, then opens an optional pick among the tokens this
    ability's controller controls; `brudiclad_become_copies` (its
    ``then_specs`` tail) turns every *other* token into a copy of the pick
    (RULE 707.2 permanent mutation via `RulesEngine.become_copy`).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...services.token_database import synthesize_token_card

        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        card = synthesize_token_card(
            "Myr", power=2, toughness=1, colors=["U"], subtypes=["Phyrexian", "Myr"],
        )
        card.type_line = "Artifact Creature — Phyrexian Myr"
        context.create_token(cid, card, 1)
        try:
            player = context.state.player_by_id(cid)
        except (KeyError, ValueError):
            return
        tokens = [
            o for o in context.state.permanents_controlled_by(cid)
            if getattr(o, "is_token", False)
        ]
        if len(tokens) < 2:
            return
        context.engine._request_choose_objects(
            player, tokens, "choose_permanent", count=1, optional=True,
            prompt="Brudiclad: einen Spielstein waehlen (andere werden zu Kopien)",
            source=self.source,
            then_specs=[{"type": "brudiclad_become_copies", "params": {}}],
        )


class BrudicladBecomeCopiesEffect(GameEffect):
    """``then_specs`` tail of `BrudicladCombatEffect`: every other token this
    ability's controller controls becomes a copy of ``source.chosen_
    permanent_id``."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        iid = getattr(self.source, "chosen_permanent_id", None)
        self.source.chosen_permanent_id = None
        chosen = context.state.find_object(iid) if iid is not None else None
        if chosen is None:
            return
        cid = getattr(self.source, "controller_id", None)
        for o in list(context.state.permanents_controlled_by(cid)):
            if getattr(o, "is_token", False) and o is not chosen:
                context.become_copy(o, chosen)
        context.recompute()


class SurgeToVictoryEffect(GameEffect):
    """"Exile target instant or sorcery card from your graveyard. Creatures
    you control get +X/+0 until end of turn, where X is that card's mana
    value. Whenever a creature you control deals combat damage to a player
    this turn, copy the exiled card. You may cast the copy without paying
    its mana cost." (Surge to Victory, PAR-60.)

    Documented simplification: the "copy the exiled card on combat damage"
    rider is dropped (no per-firing "copy a remembered exiled card" delayed
    trigger primitive) — the anthem (+X/+0 for the alpha strike) is the
    card's dominant effect and is kept.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="graveyard_instant_or_sorcery")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        card_obj = targets[0] if targets else None
        if card_obj is None:
            return
        mv = int(getattr(card_obj, "mana_value", 0) or 0)
        context.exile(card_obj)
        if mv > 0:
            context.engine._apply_effect_specs(
                [{"type": "pump", "params": {
                    "power": mv, "toughness": 0,
                    "selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}},
                }}],
                self.source,
            )


class RedoubledStormsingerCopiesEffect(GameEffect):
    """"Whenever this creature attacks, for each creature token you control
    that entered this turn, create a tapped and attacking token that's a
    copy of that token." (Redoubled Stormsinger, PAR-60.)

    Each copy is appended to `GameContext.created_objects` so a following
    ``create_delayed_trigger`` with ``capture="created_objects"`` +
    ``sacrifice_specific`` picks them up for the "sacrifice those tokens at
    the beginning of the next end step" clause.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        turn = context.state.internal_turn.number
        originals = [
            o for o in context.state.permanents_controlled_by(cid)
            if o.is_creature and getattr(o, "is_token", False) and o is not self.source
            and getattr(o, "turn_entered", None) == turn
        ]
        for tok in originals:
            for copy in context.engine.copy_permanent(cid, tok, 1) or []:
                context.set_tapped(copy, tapped=True)
                context.engine.put_onto_battlefield_attacking(copy)
                context.created_objects.append(copy)
        context.recompute()


class OversimplifyEffect(GameEffect):
    """"Exile all creatures. Each player creates a 0/0 green and blue Fractal
    creature token and puts a number of +1/+1 counters on it equal to the
    total power of creatures they controlled that were exiled this way."
    (Oversimplify, PAR-60.)

    Per-player power totals are snapshotted before the exile (RULE 400.7),
    then one Fractal token per player gets that many +1/+1 counters.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...services.token_database import synthesize_token_card

        totals: dict[str, int] = {}
        creatures = [o for o in list(context.state.battlefield) if o.is_creature]
        for o in creatures:
            pid = o.controller_id
            if pid is not None:
                totals[pid] = totals.get(pid, 0) + max(0, int(o.power or 0))
        for o in creatures:
            context.exile(o)
        for player in list(context.state.players):
            card = synthesize_token_card(
                "Fractal", power=0, toughness=0, colors=["G", "U"], subtypes=["Fractal"],
            )
            made = context.create_token(player.id, card, 1)
            n = totals.get(player.id, 0)
            for tok in made or []:
                if n > 0:
                    context.add_counters(tok, n, "+1/+1", source=self.source)
        context.recompute()


class TragicArroganceEffect(GameEffect):
    """"For each player, you choose from among the permanents that player
    controls an artifact, a creature, an enchantment, and a planeswalker.
    Then each player sacrifices all other nonland permanents they control."
    (Tragic Arrogance, PAR-60.)

    Documented simplification: the caster's per-(player, type) choice is
    auto-resolved rather than interactive — keep the **highest** mana value
    of each type among the caster's own permanents, and the **lowest** of
    each type among every opponent's (the strategic intent: keep your best,
    leave them their worst). Every other nonland permanent is sacrificed.
    """

    _TYPE_WORDS = ("artifact", "creature", "enchantment", "planeswalker")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        caster_id = getattr(self.source, "controller_id", None)
        for player in list(context.state.players):
            perms = [
                o for o in context.state.permanents_controlled_by(player.id)
                if not o.is_land
            ]
            keep: set[int] = set()
            want_high = player.id == caster_id
            for word in self._TYPE_WORDS:
                of_type = [
                    o for o in perms
                    if word in o.type_words or o.has_subtype(word)
                ]
                if not of_type:
                    continue
                pick = (max if want_high else min)(
                    of_type,
                    key=lambda o: int(getattr(o, "mana_value", 0) or 0),
                )
                keep.add(pick.instance_id)
            for o in perms:
                if o.instance_id not in keep:
                    context.put_into_graveyard(o)


#: `SacrificeUnlessPayEffect`'s cost sentinel for "an amount of {E} equal to its mana value" (Satya, Aetherflux Genius).
ENERGY_EQUAL_MANA_VALUE_COST = "energy_equal_mana_value"


class SacrificeUnlessPayEffect(GameEffect):
    """"Sacrifice ~ unless you pay `<cost>`." (RULE 701.17 + an "unless"
    payment) — the single most common upkeep-trigger body on old cards
    (Arcades Sabboth, Breeding Pit, Child of Gaea, Kuro; Aura Flux/Coral Net
    grant it onto another permanent).

    ``cost`` is the printed cost *text* ("{G}{G}", "1 life", "a card"),
    parsed by `costs.parse_activation_cost` at resolution into the same
    `ActivationCost` an activated ability's cost uses — that's what makes
    the whole real vocabulary these cards print (mana / pay N life /
    discard a card / sacrifice another permanent) work without a bespoke
    cost model. Resolution itself is `RulesEngine.request_sacrifice_unless_
    pay`, which reuses ward's pay-or-lose-it choice machinery.
    """

    def __init__(
        self, cost: str = "", source: Optional["GameObject"] = None,
        target: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.cost_text = str(cost or "")
        #: "…sacrifice **it** unless you pay `<cost>`." naming a *different*
        #: permanent than this ability's own source (Ashling, the
        #: Limitless, MEC-42 — the token its own sacrifice trigger just
        #: made, not Ashling itself) — filled in by `CreateDelayedTrigger
        #: Effect`'s ``capture="created_objects"`` the same way it already
        #: fills `SacrificeSpecificEffect.target`-shaped effects; falls
        #: back to ``source`` (every existing caller's own shape) when unset.
        self.target = target

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..costs import parse_activation_cost  # function-scoped: costs↔effects cycle

        subject = self.target or self.source
        if subject is None:
            return
        player = _controller_of(subject, context)
        if player is None:
            return
        # "Sacrifice this creature unless you pay its mana cost" (Pendrell
        # Flux) prices the payment from the permanent currently bearing the
        # ability, not the Aura that granted it.  The source is exactly that
        # grantee after layer-6 regranting; `target` remains the explicit
        # delayed-trigger override, so prefer it when present.
        cost_text = self.cost_text
        if cost_text == "source_mana_cost":
            cost_text = getattr(subject.card, "mana_cost_string", "")
        elif cost_text == ENERGY_EQUAL_MANA_VALUE_COST:
            # "…sacrifice that token unless you pay an amount of {E} equal to its mana value" (Satya): one {E}
            # per point of the token's mana value (RULE 122 energy; a mana value of 0 costs nothing to keep).
            cost_text = "{E}" * int(subject.mana_value or 0)
            if not cost_text:
                return
        cost = parse_activation_cost(cost_text)
        if cost.is_free:
            # `parse_activation_cost` returns a *free* cost for text it
            # doesn't recognize rather than raising. Honouring that here
            # would silently mean "pay nothing to keep it" — do nothing at
            # all instead. (The parser front end only claims cost shapes it
            # can express, so this is a belt-and-braces guard for a
            # hand-authored entry, not a path real oracle text reaches.)
            return
        context.engine._request_sacrifice_unless_pay(player, cost, subject)


class DestroyUnlessPayEffect(GameEffect):
    """"Destroy ~ unless you pay `<cost>`." (RULE 701.16 + an "unless"
    payment) — the real-destruction sibling of `SacrificeUnlessPayEffect`
    above (The Tabernacle at Pendrell Vale's mass granted upkeep trigger,
    "All creatures have 'At the beginning of your upkeep, destroy this
    creature unless you pay {1}.'"). Kept a distinct effect/verb rather than
    a shared "unless pay" flag: RULE 701.16c means destruction (unlike
    sacrifice) still runs through the replacement-effect pass, so a
    regeneration shield can save the permanent — `RulesEngine.request_
    destroy_unless_pay` calls `destroy`, not `put_into_graveyard`.

    ``cost`` is the printed cost text, resolved the same way as
    `SacrificeUnlessPayEffect`.
    """

    def __init__(
        self, cost: str = "", source: Optional["GameObject"] = None,
        target: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.cost_text = str(cost or "")
        #: See `SacrificeUnlessPayEffect.target` — falls back to ``source``.
        self.target = target

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..costs import parse_activation_cost  # function-scoped: costs↔effects cycle

        subject = self.target or self.source
        if subject is None:
            return
        player = _controller_of(subject, context)
        if player is None:
            return
        cost = parse_activation_cost(self.cost_text)
        if cost.is_free:
            # See `SacrificeUnlessPayEffect.apply`'s matching guard.
            return
        context.engine._request_destroy_unless_pay(player, cost, subject)


class TaxedDrawEffect(GameEffect):
    """"Whenever an opponent casts a spell, you may draw a card unless that
    player pays `<cost>`." (RULE 118.3's "unless" idiom applied to a draw
    rather than a sacrifice/counter — Rhystic Study/Mystic Remora/Esper
    Sentinel-shaped taxes).

    The *payer* is the triggering spell's own caster — read off the firing
    event's ``player_id`` (`GameContext.trigger_event`), not this ability's
    controller — so this only makes sense on a trigger whose condition
    already scopes the firing event to an opponent (``"controller":
    "not_you"``). Reuses `_request_pay_cost_then`'s pay-or-lose-it machinery
    exactly like `SacrificeUnlessPayEffect` does: paying does nothing,
    declining (or being unable to pay) draws a card for this ability's own
    controller (`DrawCardEffect`'s untargeted default).

    ``amount`` is a generic-mana cost of that many, for a tax that is *measured* rather than
    printed (Esper Sentinel: "unless that player pays {X}, where X is this creature's power" —
    a `bind` over the source's power supplies it).
    """

    def __init__(
        self,
        cost: str = "",
        amount: Optional[int] = None,
        count: int = 1,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.cost_text = str(cost or "")
        self.amount = amount
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..costs import parse_activation_cost  # function-scoped: costs↔effects cycle

        source = self.source
        if source is None:
            return
        event = context.trigger_event or {}
        payer_id = event.get("player_id")
        payer = None
        for p in context.state.players:
            if p.id == payer_id:
                payer = p
                break
        if payer is None:
            return
        cost_text = self.cost_text if self.amount is None else "{" + str(int(self.amount)) + "}"
        cost = parse_activation_cost(cost_text)
        if cost.is_free:
            return
        context.engine._request_pay_cost_then(
            payer, cost, [], source,
            else_effect_specs=[{"type": "draw", "params": {"count": self.count}}],
        )


class EachPlayerPayOrEffect(GameEffect):
    """RULE 101.4's APNAP mass "unless" (PAR-13 — "Each player loses N life
    unless they discard a card."/"...unless they sacrifice a creature,
    artifact, or land of their choice." — Bellowing Mauler/Lim-Dûl's Hex/
    Tomb of Annihilation's own two dungeon rooms), the *mass* sibling of
    `SacrificeUnlessPayEffect`: every living player is asked in turn order,
    and ``effects`` lands on whoever doesn't (or can't) pay — never the
    ability's own controller, unlike that class's single fixed subject.

    ``cost`` is printed cost text exactly like `SacrificeUnlessPayEffect`'s
    own; ``effects`` are serialized `EffectSpec` dicts applied with the
    declining player as the sole target (`RulesEngine.
    _request_each_player_pay_or` passes ``targets=[player]`` through to
    `_request_pay_cost_then`), so a spec here should carry a matching
    ``target_kind`` (``"player"`` for `lose_life`/`discard`/etc.) rather
    than relying on an untargeted default.
    """

    def __init__(
        self,
        cost: str = "",
        effects: Optional[list[dict[str, Any]]] = None,
        scope: str = "each_player",
        effect_targets: str = "decliner",
        sacrifice_or_discard: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.cost_text = str(cost or "")
        self.inner_specs = list(effects or [])
        #: "…unless they discard a card **or** sacrifice a creature."
        #: (Polygraph Orb) — the OR form of the mass cost, ORed onto the
        #: parsed `ActivationCost` at resolve time (`sacrifice_or_discard`),
        #: same as `PayCostThenEffect`'s own knob, since the plain regex
        #: cost parser AND-combines its fragments.
        self.sacrifice_or_discard = bool(sacrifice_or_discard)
        #: ``"active_player"`` asks only the player whose turn it is (Jace, Multiverse Architect's "they may pay {2}").
        #: "…**for each opponent**, `<effect>` unless that player
        #: `<pays>`." (MEC-43, Acererak the Archlich) — ``"each_player"``
        #: (default, every existing caller's shape) asks every living
        #: player including this ability's own controller; ``"each_
        #: opponent"`` excludes the controller from the sweep entirely.
        self.scope = scope
        #: Who ``effects`` targets when a player doesn't (or can't) pay:
        #: ``"decliner"`` (default) is every existing caller's shape — the
        #: player who declined. ``"controller"`` is Acererak's own "**you**
        #: create a token" — the effect lands on this ability's controller
        #: regardless of which opponent declined, so no ``targets`` are
        #: threaded through and each inner spec resolves against its own
        #: untargeted controller default instead.
        self.effect_targets = effect_targets

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..costs import parse_activation_cost  # function-scoped: costs↔effects cycle

        cost = parse_activation_cost(self.cost_text)
        if self.sacrifice_or_discard:
            cost.sacrifice_or_discard = True
        if cost.is_free:
            return  # see SacrificeUnlessPayEffect's identical guard
        only_ids: Optional[list[str]] = None
        if self.scope in ("event_player", "controller"):
            # PAR-320: "that player sacrifices a permanent unless they pay {1}" (Aether Barrier -- the player the
            # trigger event names, `player_id`) / "sacrifice a permanent unless you discard a card" (Bebop & Rocksteady
            # -- the controller): one asked player instead of a sweep.
            asked = (_event_player(context, key="player_id") if self.scope == "event_player"
                     else _controller_of(self.source, context))
            if asked is None and self.scope == "event_player":
                # PAR-291 M2 / RULE 102.1: a step head ("at the beginning of each player's upkeep, that player ...",
                # Blood Clock) or a damage head names its player through the shared antecedent, not ``player_id``.
                from ..targeting import trigger_player_antecedent  # function-scoped: targeting<->effects cycle

                antecedent = trigger_player_antecedent(context.state, context.trigger_event)
                asked = context.state.player_by_id(antecedent) if antecedent is not None else None
            if asked is None:
                return
            only_ids = [asked.id]
        context.engine._request_each_player_pay_or(
            cost, self.inner_specs, self.source,
            scope=self.scope, effect_targets=self.effect_targets, only_ids=only_ids,
        )



register(globals())
