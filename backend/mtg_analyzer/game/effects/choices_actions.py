"""Choices, voting, keyword actions, combat, and player-turn effects."""
from __future__ import annotations

from ...models.cards.card_query import PERMANENT_CARD_TYPES
from .core import GameEffect, YOUR_CREATURES_GROUP
from .. import continuations
from ._runtime import install, register
from ..targeting import TargetSpec, is_player_requirement

install(globals())

class AddManaEffect(GameEffect):
    """Add mana straight to the effect's controller's pool (RULE 106.4) — a
    spell's own bare "Add {B}{B}{B}." resolve-time body (Dark Ritual-shaped),
    as opposed to a permanent's mana ability (`game/mana_abilities.py`,
    tapped for mana outside the stack entirely, never a resolve-time effect).
    Also covers a *targeted* activated ability's own "Add one mana of any
    color" body (Deathrite Shaman's graveyard-exile abilities) — RULE 605.1a
    excludes anything that targets from ever being a `mana_abilities.py`
    mana ability at all, so that shape can only ever resolve here.

    ``colors`` is one WUBRGC letter per mana symbol printed, in the order
    printed, or the sentinel ``"ANY"`` for "one mana of any color" — a
    genuine player decision, opened as an interactive `add_mana_any_color`
    `pending_choice` (`RulesEngine.add_mana_any_color`/`resolve_add_mana_
    any_color_choice`) rather than guessed at. Untargeted (mana itself
    can't be targeted, RULE 106.4 — unrelated to whatever cost the
    ability/spell producing it might target).
    """

    def __init__(
        self,
        colors: Optional[list[str]] = None,
        source: Optional["GameObject"] = None,
        amount: Optional[int] = None,
        color: str = "C",
        amount_selector: Optional[str] = None,
        amount_from_trigger_event: Optional[str] = None,
        recipient: str = "controller",
        target_kind: Optional[str] = None,
        any_amount: Optional[int] = None,
        once_per_turn_ability: bool = False,
        color_from_source_chosen_color: bool = False,
        color_from_source_noted_color: bool = False,
        any_color_choices: Optional[list[str]] = None,
        any_amount_from_context: Optional[str] = None,
        any_amount_multiplier: int = 1,
        amount_from_context: Optional[str] = None,
        keep_until: Optional[str] = None,
        any_amount_from_trigger_event: Optional[str] = None,
        restriction: Optional[dict] = None,
    ) -> None:
        super().__init__(source)
        #: "Spend this mana only to cast Room spells and unlock doors." (Smoky Lounge, RULE 605.3a): the restriction
        #: dict `mana_abilities._parse_restriction` reads off such a clause, tagged onto the mana as it is added.
        self.restriction = dict(restriction) if restriction else None
        #: "add that much mana of any 1 color" (Photon) / "…in any combination of {R} and/or {G}" (Grand Warlord Radha):
        #: the ``"ANY"`` amount is the firing event's field of this name (a damage head's ``amount``). Under an
        #: attack-count head the segmenter rewrites it into a measured `bind` instead.
        self.any_amount_from_trigger_event = any_amount_from_trigger_event
        #: "Until end of turn, you don't lose this mana as steps and phases end." (Brazen Collector, Savage
        #: Ventmaw, Neheb): ``"end_of_turn"``/``"end_of_combat"`` — `ManaPool.kept`.
        self.keep_until = keep_until
        #: "Add X mana in any combination of {B} and/or {G}." (Culling
        #: Ritual, MEC-40) — narrows the ``colors=["ANY"]`` offer to this
        #: fixed set instead of all five WUBRG, mirroring `add_mana_any_
        #: color`'s own ``colors`` narrowing (Kinnan's "any type **that
        #: permanent produced**"). **Documented simplification**: the real
        #: card lets the caster split the total across *both* colours
        #: independently, mana by mana (RULE 106.1); this offers one colour
        #: choice for the whole amount instead — no "how many of each"
        #: interactive shape exists yet (`add_mana_any_color`'s own
        #: `pending_choice` is a single categorical pick, not a per-unit
        #: split). Still fully usable mana, just less flexible than printed.
        self.any_color_choices = list(any_color_choices) if any_color_choices else None
        #: The `GameContext` accumulator name to size the ``"ANY"`` amount
        #: from instead of `amount_from_target_count_selector` — Culling
        #: Ritual's "for each permanent destroyed this way" reads
        #: `GameContext.permanents_destroyed_this_way`, the same
        #: same-resolution-accumulator idiom `life_lost_this_way` already
        #: established.
        self.any_amount_from_context = any_amount_from_context
        #: "Add **three** mana of the chosen color for each artifact sacrificed"
        #: (Radiant Lotus, MEC-103) — ``any_amount`` (an ``"x"`` sentinel, bound
        #: to the announced X like any other) times this fixed factor.
        self.any_amount_multiplier = int(any_amount_multiplier)
        #: "…adds an additional one mana of **the chosen color**." (Utopia
        #: Sprawl-shaped RULE 601.2b "as ~ enters, choose a color" Auras) —
        #: reads this effect's own source's `GameObject.chosen_color`
        #: (`RulesEngine._offer_enter_choices`'s existing ETB choice) fresh
        #: at apply time instead of a fixed `colors` list, so a later
        #: Replay/Puzzle-mode change to the choice is honoured too.
        self.color_from_source_chosen_color = color_from_source_chosen_color
        #: "Add one mana of this artifact's last noted type." (Jeweled
        #: Amulet, MEC-43) — the `noted_mana_color` sibling of
        #: `color_from_source_chosen_color` just above; reads `GameObject.
        #: noted_mana_color` fresh at apply time instead of a fixed
        #: ``colors`` list. Produces no mana at all if nothing has been
        #: noted yet (the card's own activation-order gate — "Activate
        #: only if there are no charge counters" on the noting ability —
        #: already guarantees a note exists before this one can fire).
        self.color_from_source_noted_color = color_from_source_noted_color
        #: How many mana of the one chosen colour a ``colors=["ANY"]`` offer makes — a number a
        #: `bind` measured ("…add X mana of any one color, where X is the number of Islands
        #: target opponent controls", Carpet of Flowers). Defaults to one.
        self.any_amount = any_amount
        #: "…if you haven't added mana with this ability this turn, you may
        #: add …" (Carpet of Flowers) — the effect's own source gets the
        #: `GameObject.added_mana_with_ability_this_turn` flag (reset each
        #: untap step); already-used-this-turn is a resolve-time no-op
        #: rather than a full RULE 603.4 intervening-if that keeps the
        #: trigger off the stack in the first place — the "you may" is
        #: still offered, it just does nothing if accepted anyway.
        self.once_per_turn_ability = once_per_turn_ability
        #: "Add {R} for each card in target opponent's hand." (Jeska's Will) — the one shape
        #: here that genuinely targets (RULE 601.2c opts this effect into a real `target_spec`,
        #: unlike every other untargeted form above); a `bind` supplies the amount.
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        #: "add that much {R}" (MEC-11's Raphael, Ninja Destroyer, an
        #: Enrage sibling — "whenever ~ is dealt damage, add that much
        #: {R}") — the event field name (``"amount"``) to read off
        #: `GameContext.trigger_event` at resolution, `MirrorProducedManaEffect`'s
        #: "read this firing's own payload" idiom applied to a plain
        #: numeric amount instead of a produced-colour set. **Documented
        #: simplification**: Raphael's own trailing "until end of turn, you
        #: don't lose this mana as steps and phases end" isn't modeled —
        #: `ManaPool` has no persist-past-a-step mechanism yet — so this
        #: mana empties at the current step's end like any other (RULE
        #: 500.4), rather than lasting the rest of the turn.
        self.amount_from_trigger_event = amount_from_trigger_event
        #: Who the mana goes to: ``"controller"`` (the effect's own source's
        #: controller — every ordinary case) or ``"event_controller"``, the
        #: player named by the triggering event (`GameContext.trigger_event`).
        #: Wild Growth needs the latter: "whenever enchanted land is tapped
        #: for mana, **its controller** adds an additional {G}" — the land's
        #: controller, who need not be the Aura's (RULE 110.2 lets those
        #: diverge under a control-change effect).
        self.recipient = recipient
        self.colors = [str(c).upper() for c in (colors or [])]
        # ``amount``/``color`` are the *variable-count* form ("add an amount of
        # {C} equal to that spell's mana value" — Mana Drain): a resolved count
        # of one colour, threaded through the same ``"x"`` sentinel
        # `RulesEngine._substitute_x` rewrites, instead of one letter per
        # printed symbol. Kept separate from ``colors`` so the fixed-symbol
        # form (Dark Ritual's "{B}{B}{B}") is unchanged.
        self.amount = amount
        self.color = str(color).upper()
        #: A `continuous.count_selector` name resolved *at resolution time*
        #: for the board-dependent form — "then add {R} for each card named ~
        #: in each graveyard" (Rite of Flame). Additive with ``colors``
        #: above, so Rite of Flame's flat "{R}{R}" and its per-copy bonus are
        #: one effect rather than two: ``colors=["R","R"]`` plus this.
        #: Distinct from ``amount`` (a value the *caller* already resolved).
        self.amount_selector = amount_selector
        #: "Add {C} for each charge counter removed this way." (Ventifact
        #: Bottle, PAR-66) — ``amount_selector``'s same-resolution-
        #: accumulator sibling: a `GameContext` attribute name
        #: (`counters_removed_this_way`) instead of a board-wide
        #: `continuous.count_selector`, the fixed-colour counterpart of
        #: ``any_amount_from_context`` (which only ever scales the
        #: ``colors=["ANY"]`` branch).
        self.amount_from_context = amount_from_context

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.recipient == "event_controller":
            player = _event_player(context)
        elif self.recipient == "target_player":
            # "Target player adds …" (Radiant Lotus, MEC-103) — the chosen RULE 115 player target.
            player = targets[0] if targets else None
        else:
            player = _controller_of(self.source, context)
        if player is None:
            return
        if self.once_per_turn_ability and getattr(
            self.source, "added_mana_with_ability_this_turn", False
        ):
            return
        used_this_turn = False
        colors = self.colors
        if self.color_from_source_chosen_color:
            chosen = getattr(self.source, "chosen_color", None)
            colors = [chosen] if chosen else []
        elif self.color_from_source_noted_color:
            noted = getattr(self.source, "noted_mana_color", None)
            colors = [noted] if noted else []
        for color in colors:
            if color == "ANY":
                any_amount = 1 if self.any_amount is None else int(self.any_amount)
                any_amount *= self.any_amount_multiplier
                if self.any_amount_from_trigger_event:
                    any_amount = int((context.trigger_event or {}).get(self.any_amount_from_trigger_event) or 0)
                elif self.any_amount_from_context:
                    any_amount = int(getattr(context, self.any_amount_from_context, 0) or 0)
                elif self.amount_selector:
                    # "Add X mana in any combination of {B} and/or {R},
                    # where X is the sacrificed creature's mana value."
                    # (MEC-43, Burnt Offering) — the same `amount_selector`
                    # the fixed-``color`` branch below already reads,
                    # widened to also size the ``colors=["ANY"]`` amount
                    # (previously only ``amount_from_target_count_selector``/
                    # ``any_amount_from_context`` could).
                    from .. import continuous  # function-scoped: avoid an import cycle

                    any_amount = continuous.count_selector(
                        context.state, player.id, self.amount_selector, source=self.source
                    )
                if any_amount > 0:
                    context.add_mana_any_color(
                        player, colors=self.any_color_choices, amount=any_amount, keep_until=self.keep_until,
                        restriction=self.restriction,
                    )
                    used_this_turn = True
            else:
                context.add_mana(player, color, keep_until=self.keep_until, restriction=self.restriction)
                used_this_turn = True
        if self.once_per_turn_ability and used_this_turn and self.source is not None:
            self.source.added_mana_with_ability_this_turn = True
        if isinstance(self.amount, int) and self.amount > 0:
            context.add_mana(player, self.color, self.amount, keep_until=self.keep_until, restriction=self.restriction)
        elif isinstance(self.amount, dict):
            # RULE 106.1/107.1: a measured amount ("add {C} for each creature you control that shares a creature type
            # with it", Mana Echoes) resolved through the shared amount vocabulary at resolution time.
            from .. import effect_amounts  # function-scoped: avoid an import cycle

            measured = effect_amounts.amount_of(self.amount, context, self.source, None)
            if measured > 0:
                context.add_mana(player, self.color, measured, keep_until=self.keep_until, restriction=self.restriction)
        if self.amount_from_trigger_event:
            event = context.trigger_event
            extra = int((event or {}).get(self.amount_from_trigger_event) or 0)
            if extra > 0:
                context.add_mana(player, self.color, extra, keep_until=self.keep_until, restriction=self.restriction)
        if self.amount_selector:
            from .. import continuous  # function-scoped: avoid an import cycle

            extra = continuous.count_selector(
                context.state, player.id, self.amount_selector, source=self.source
            )
            if extra > 0:
                context.add_mana(player, self.color, extra, keep_until=self.keep_until, restriction=self.restriction)
        if self.amount_from_context:
            extra = int(getattr(context, self.amount_from_context, 0) or 0)
            if extra > 0:
                context.add_mana(player, self.color, extra, keep_until=self.keep_until, restriction=self.restriction)


def _mana_value_of(target: Any) -> int:
    """The mana value of a targeted spell (a `StackItem` or its `GameObject`
    or a `Card`) — for a delayed trigger capturing "that spell's mana value"
    (Mana Drain) at setup, before the spell leaves the game."""
    obj = getattr(target, "obj", None) or target
    card = getattr(obj, "card", None) or obj
    return int(getattr(obj, "mana_value", getattr(card, "converted_mana_cost", 0)) or 0)


class CreateDelayedTriggerEffect(GameEffect):
    """Arm a delayed triggered ability (RULE 603.7) at resolution — "at the
    beginning of your next <step>, <effect>." (Mana Drain, the Pacts, Final
    Fortune, Corpse Dance).

    ``step`` is the step-name it waits for (``"upkeep"``/``"main1"``/
    ``"end"``/…); ``scope`` is ``"controller"`` (that controller's next such
    step) or ``"any"`` (the very next one). ``effects`` is a list of
    whitelisted ``{"type", "params"}`` effect descriptors built into live
    one-shot effects here (through the same `effect_binder.build_effects`
    whitelist as any other effect — nothing from card text escapes it) and
    stashed on `GameState.delayed_triggers`; `GameEngine._fire_delayed_
    triggers` places them on the stack when the step arrives.

    ``capture`` reads a dynamic value from this effect's own resolution and
    bakes it into the delayed effects: ``"target_mana_value"`` substitutes the
    ``"x"`` amount/count sentinel with the targeted spell's mana value (Mana
    Drain's "add an amount of {C} equal to that spell's mana value") — captured
    now, since the spell is gone by the time the delayed ability fires.

    ``description`` is a human-readable label for the UI's "planned"
    delayed-trigger panel (`DelayedTrigger.to_dict()`) — e.g. "Mana Drain:
    {C} in Höhe der Manakosten hinzufügen". Optional (defaults to empty);
    hand-authored specs should still set one so the panel isn't blank.
    """

    def __init__(
        self,
        step: str,
        effects: Optional[list[dict[str, Any]]] = None,
        scope: str = "controller",
        capture: Optional[str] = None,
        min_turn_offset: int = 0,
        description: str = "",
        condition: Optional[dict[str, Any]] = None,
        source: Optional["GameObject"] = None,
        related_filter: Optional[dict[str, Any]] = None,
        trigger_event_key: Optional[str] = None,
        step_player: Optional[str] = None,
        this_turn_only: bool = False,
    ) -> None:
        super().__init__(source)
        self.step_player = step_player
        self.step = str(step)
        #: ``capture="trigger_subject"``'s event field name (see `apply`) —
        #: `PAR-123`'s own `GROUP_SUBJECT_KEY_SENTINEL`, resolved by the binder.
        self.trigger_event_key = trigger_event_key
        #: ``capture="trigger_related"``'s object filter (see `apply`).
        self.related_filter = related_filter
        self.inner_specs = list(effects or [])
        self.scope = str(scope)
        self.capture = capture
        # ``min_turn_offset`` arms the trigger to fire no earlier than
        # ``internal_turn.number + offset`` — 1 makes "at the beginning of *that*
        # (extra) turn's end step" (Final Fortune) skip the *current* turn's
        # end step, which would otherwise be the very next one.
        self.min_turn_offset = int(min_turn_offset)
        self.this_turn_only = bool(this_turn_only)
        self.description = str(description)
        #: RULE 603.4 intervening-if on the *whole* delayed ability — "at the
        #: beginning of the next end step, exile that token **unless ~ is
        #: your Ring-bearer**" (Sauron, the Necromancer). A whitelisted
        #: `EffectSpec.condition`-shaped dict (`_ALLOWED_CONDITION_KEYS`),
        #: re-checked by `_fire_delayed_triggers` when the delayed ability
        #: would go on the stack; if it doesn't hold, the ability simply
        #: doesn't trigger. Distinct from a `condition` on an *inner* spec
        #: (which `build_effects` wraps in `ConditionalEffect`, checked at
        #: resolution) — this one gates the firing itself, which is what an
        #: "…unless <X>" rider on the delayed instruction wants.
        from ...parser.oracle.spec import _ALLOWED_CONDITION_KEYS

        self.condition = (
            {k: v for k, v in condition.items() if k in _ALLOWED_CONDITION_KEYS}
            if condition else None
        ) or None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..binding.core import build_effects  # function-scoped: effects↔binder cycle
        from ...parser.oracle.spec import EffectSpec
        from ...models.game.game_state import DelayedTrigger

        inner = build_effects(
            [EffectSpec(type=d["type"], params=dict(d.get("params") or {}), condition=d.get("condition"))
             for d in self.inner_specs],
            self.source,
        )
        # A gated delayed effect ("if you lose the flip, sacrifice that creature", RULE 705.1) is
        # wrapped in a `ConditionalEffect`; the captured referents below belong on what it gates.
        baked = [e.inner if type(e).__name__ == "ConditionalEffect" else e for e in inner]
        for effect in baked:
            if hasattr(effect, 'capture_linked_pool'):
                effect.capture_linked_pool(context)
        if self.capture == "target_mana_value" and targets:
            captured = _mana_value_of(targets[0])
            for effect in baked:
                for attr in ("amount", "count"):
                    if getattr(effect, attr, None) == "x":
                        setattr(effect, attr, captured)
        if self.capture == "created_objects":
            # "…Sacrifice it at the beginning of the next end step."
            # (Kiki-Jiki, Mirror Breaker) / "…exile it." (Puppeteer
            # Clique) — "it" names whatever *this same resolution* just
            # created/returned (RULE 608.2's referent, `GameContext.
            # created_objects`), not a fresh RULE 115 target — baked
            # directly into the delayed effect the same way as every other
            # capture here, since the object has to survive until the
            # delayed firing without being re-chosen.
            made = list(context.created_objects)
            for effect in baked:
                if hasattr(effect, "objects"):
                    effect.objects = made
                elif hasattr(effect, "exiled_object") and made:
                    # "…Put that card into your hand at the beginning of
                    # your next end step." (MEC-38, Necropotence) —
                    # `ReturnUncastExiledEffect.exiled_object`, the same
                    # single-object capture `.target` gets just below,
                    # named differently since this effect already uses
                    # `.target`-shaped semantics for something else (RULE
                    # 608.2's referent here is specifically "the card *this
                    # same resolution* just exiled").
                    effect.exiled_object = made[0]
                elif hasattr(effect, "target") and made:
                    effect.target = made[0]
        if self.capture == "previous_or_self":
            # PAR-30: "…sacrifice/exile it at the beginning of the next end
            # step." as a *trailing split clause* — "it"/"that creature"/
            # "that token"/"them" names whatever this same resolution's
            # earlier clause chose (a RULE 115 target, `previous_targets`)
            # or created (RULE 608.2, `created_objects`), falling back to
            # this ability's own source for a bare self-subject "sacrifice
            # it" with nothing before it (Brackwater Elemental). Baked in
            # now so the object set survives to the delayed firing; an
            # empty chain with no source leaves the delayed effect a no-op.
            made = (
                list(context.previous_targets)
                or list(getattr(context, "created_objects", []))
                or ([self.source] if self.source is not None else [])
            )
            for effect in baked:
                if hasattr(effect, "objects"):
                    effect.objects = made
                elif hasattr(effect, "target") and made:
                    effect.target = made[0]
        if self.capture == "previous_targets":
            # "Sacrifice them at the beginning of the next end step." after an "any number of
            # target …" clause (Depthshaker Titan): exactly what this resolution's earlier
            # clause chose — and unlike ``previous_or_self`` *never* the source, so choosing no
            # target leaves the delayed effect empty instead of sacrificing the ability's own
            # permanent.
            chosen = list(context.previous_targets)
            for effect in baked:
                if hasattr(effect, "objects"):
                    effect.objects = chosen
                elif hasattr(effect, "target"):
                    effect.target = chosen[0] if chosen else None
        if self.capture == "targets":
            # "…its controller may pay {1} or {2}. If that player doesn't, destroy that creature at end of combat."
            # (Winter's Chill, MEC-131) — inside a per-target iteration or payment branch the object is what this
            # effect was *applied to* (RULE 603.7c: fixed now), not the resolving spell's own earlier pick, and never
            # the source. Baked like every other capture so the delayed firing names this very zone visit.
            made = [t for t in (targets or []) if hasattr(t, "instance_id")]
            for effect in baked:
                if hasattr(effect, "objects"):
                    effect.objects = made
                elif hasattr(effect, "target") and made:
                    effect.target = made[0]
        if self.capture == "trigger_related":
            # "Whenever ~ blocks or becomes blocked by a non-Wall creature, destroy **that
            # creature** at end of combat." (the Basilisks, PAR-119) — the creature(s) on the
            # other side of the block the firing event names as ``related_ids`` (those that
            # satisfy the head's filter), baked in now so they survive to the delayed firing.
            from ...game.combat import matches_object_filter

            made = []
            for iid in (context.trigger_event or {}).get("related_ids") or []:
                obj = context.state.find_object(iid)
                if obj is not None and matches_object_filter(
                    obj, self.related_filter, reference=self.source, state=context.state
                ):
                    made.append(obj)
            for effect in baked:
                if hasattr(effect, "objects"):
                    effect.objects = made
                elif hasattr(effect, "target") and made:
                    effect.target = made[0]
        if self.capture == "trigger_subject":
            # "Whenever a Minotaur attacks this turn, it gets +2/+0 until end of turn.
            # Destroy that creature at end of combat." (Consuming Rage, PAR-124) — under a
            # RULE 603.1 group-subject trigger, "that creature" is the object *this firing*
            # named, not whatever an earlier RULE 115 target/creation chose (the
            # `"previous_or_self"`/`"self"` capture `_stamp_group_pronoun` would otherwise
            # leave this on, wrongly falling back to this ability's own source). Baked in now,
            # the same as every other capture here, since the object has to survive to the
            # delayed firing and the triggering event is long gone by then.
            event = context.trigger_event or {}
            obj = context.state.find_object(event.get(self.trigger_event_key))
            made = [obj] if obj is not None else []
            for effect in baked:
                if hasattr(effect, "objects"):
                    effect.objects = made
                    if (isinstance(effect, ReturnSpecificToHandEffect)
                            and context.trigger_event is not None
                            and context.trigger_event.type == EventType.DIES):
                        # RULE 400.7's own exception: the firing event *is* the move
                        # to the graveyard, so "it" names the card sitting there —
                        # see `ReturnSpecificToHandEffect`'s own docstring.
                        effect.allow_graveyard = True
                elif hasattr(effect, "target") and made:
                    effect.target = made[0]
        if self.capture == "self":
            # "Sacrifice ~ at the beginning of the next end step." (Wine of
            # Blood and Iron, PAR-80) — an *explicit* self-reference, unlike
            # "it"/"that creature"'s `previous_or_self` fallback chain
            # above: "~" never means whatever an earlier clause of this same
            # resolution targeted/created (Wine of Blood and Iron's own
            # earlier clause targets the creature it *pumps*, not itself),
            # so this ignores `previous_targets` entirely rather than only
            # falling back to source when that chain is empty.
            expected = context.resolving_source_incarnation
            # RULE 400.7j: the earlier exile instruction in this resolution
            # can hand its exact new visit to the delayed return. A source
            # that left before resolution (or left exile again) still fails.
            exiled_here = any(obj is self.source and visit == obj.zone_incarnation
                              and obj.zone == Zone.EXILE
                              for obj, visit in context.latest_exiled_visits)
            made = [self.source] if (self.source is not None
                and (expected is None or self.source.zone_incarnation == expected or exiled_here)) else []
            for effect in baked:
                if hasattr(effect, "objects"):
                    effect.objects = made
                elif hasattr(effect, "target") and made:
                    effect.target = made[0]
        if self.capture == "source_and_blocked":
            # "When ~ blocks, at end of combat, destroy it and all creatures it blocked this turn." (Defiant
            # Vanguard) — the source plus every attacker it was declared as a blocker of this turn (RULE 509.1a),
            # read off the turn's BLOCKS log keyed by zone stay (RULE 400.7) and baked now, so the set survives to
            # the delayed firing even when the source has died by then (RULE 608.2h last known information).
            made = [self.source] if self.source is not None else []
            if self.source is not None:
                for event in context.state.events_this_turn():
                    if (
                        event.type == "BLOCKS" and event.get("instance_id") == self.source.instance_id
                        and event.get("instance_zone_incarnation") == self.source.zone_incarnation
                    ):
                        incarnations = event.get("related_incarnations") or {}
                        for iid in event.get("related_ids") or []:
                            blocked = context.state.find_object(iid)
                            if (blocked is not None and blocked not in made
                                    and incarnations.get(iid) == blocked.zone_incarnation):
                                made.append(blocked)
            for effect in baked:
                if hasattr(effect, "objects"):
                    effect.objects = made
        for effect in baked:
            # RULE 400.7 / 603.7c: the objects fixed now are this zone stay's; one that left and came back before
            # the delayed ability fires is a new object it no longer names.
            if hasattr(effect, "incarnations") and getattr(effect, "objects", None):
                effect.incarnations = {o.instance_id: o.zone_incarnation for o in effect.objects}
        # "Its controller may draw up to two cards at the beginning of the
        # next turn's upkeep." (Arcane Denial's own first sentence) — the
        # delayed draw belongs to the countered spell's controller, not
        # this ability's caster, so both *whose* upkeep it waits for
        # (`DelayedTrigger.controller_id`, below) and *who* the inner
        # `draw` effect hands cards to need that player instead of the
        # default. Baked directly into the constructed effect objects, the
        # same "capture a resolve-time fact the delayed firing can't see
        # anymore" idiom `target_mana_value` uses just above — by the time
        # this fires, the countered spell is long gone.
        target_controller_id: Optional[str] = None
        if self.capture == "target_controller" and targets:
            target_controller_id = getattr(targets[0], "controller_id", None)
            if target_controller_id is not None:
                target_player = context.state.player_by_id(target_controller_id)
                for effect in baked:
                    if hasattr(effect, "player") and getattr(effect, "player", None) is None:
                        effect.player = target_player
        if self.capture == "target_player" and targets:
            # "Choose target player. At the beginning of the next end step,
            # `<effect against that player>`." (Mirror Mirror) — unlike
            # ``target_controller`` above, ``targets[0]`` here already *is*
            # the chosen player (RULE 115's own player target, `TargetSpec(
            # kind="player")`), not a permanent whose controller has to be
            # looked up. Baked the same way — the only settable-``player``
            # inner effect this feeds is `TripleExchangeEffect`.
            target_player = targets[0]
            target_controller_id = getattr(target_player, "id", None)
            for effect in baked:
                if hasattr(effect, "player") and getattr(effect, "player", None) is None:
                    effect.player = target_player
        for effect in baked:
            if ((hasattr(effect, "_captured_target_incarnation")
                 or hasattr(effect, "_captured_target_zone_incarnation")) and effect.target_spec is None
                    and self.capture in {"created_objects", "previous_or_self", "previous_targets", "targets",
                                         "trigger_related", "trigger_subject", "self"}):
                # RULE 603.7c: an explicit source still names the visit that
                # created this ability if it left before the ability resolved.
                source_visit = context.resolving_source_incarnation
                exact_visit = hasattr(effect, "_captured_target_zone_incarnation")
                incarnation = (
                    source_visit if self.capture == "self" and effect.target is self.source
                    and source_visit is not None
                    else getattr(effect.target, "zone_incarnation" if exact_visit else "hideaway_incarnation", -1)
                )
                setattr(effect, "_captured_target_zone_incarnation" if exact_visit
                        else "_captured_target_incarnation", incarnation)
                effect._captured_target_zone = getattr(effect.target, "zone", None)
            if getattr(effect, "attach_to_previous", False):
                effect.attachment_incarnation = getattr(effect.target, "hideaway_incarnation", None)
                effect.source_incarnation = getattr(self.source, "hideaway_incarnation", None)
        controller_id = (
            target_controller_id
            or context.acting_player_id
            or context.resolving_controller_id
            or getattr(self.source, "controller_id", None)
            or context.active_player.id
        )
        context.state.delayed_triggers.append(
            DelayedTrigger(
                controller_id=controller_id,
                step=self.step,
                effects=inner,
                scope=self.scope,
                step_player_id=getattr(self.source, "owner_id", None) if self.step_player == "owner" else None,
                targets=list(targets or []),
                description=self.description,
                min_turn=context.state.internal_turn.number + self.min_turn_offset,
                max_turn=context.state.internal_turn.number if self.this_turn_only else None,
                condition=self.condition,
            )
        )


class InstallTemporaryPlayerTriggerEffect(GameEffect):
    """Arm a `TemporaryPlayerTrigger` (RULE 603.7-adjacent, but *recurring*
    and player-scoped rather than one-shot and step-scoped) — "until the
    end of defending player's next turn, that player gets two rad counters
    whenever they cast a spell" (Nuka-Nuke Launcher).

    The recipient defaults to the defending player (RULE 506.4). Like
    `AddPlayerCountersEffect.selector="defending_player"`, an Aura/
    Equipment-hosted "whenever equipped creature attacks, ..." trigger's
    own source is the Equipment, not the attacker — `combat_defender` is
    only ever stamped onto the actual attacking creature (RULE 506.4/
    `declare_attackers`), so this resolves the source's own ``attached_to``
    host first, exactly mirroring that effect's own docstring. ``event_type``
    is the `EventType`
    the installed trigger re-fires on (``"SPELL_CAST"`` — the only shape any
    real card in this pool needs); ``effects`` are whitelisted descriptors
    built into live effects immediately (mirroring `CreateDelayedTrigger
    Effect`) and reused for every firing while the trigger stays active —
    each is baked with ``player`` as its recipient (any effect carrying a
    settable, currently-``None`` ``player`` attribute, e.g.
    `AddPlayerCountersEffect`), since the specific player is fixed at
    install time, not re-resolved per firing.
    """

    def __init__(
        self,
        event_type: str,
        effects: Optional[list[dict[str, Any]]] = None,
        description: str = "",
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.event_type = str(event_type)
        self.inner_specs = list(effects or [])
        self.description = str(description)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..binding.core import build_effects  # function-scoped: effects↔binder cycle
        from ...parser.oracle.spec import EffectSpec
        from ...models.game.game_state import TemporaryPlayerTrigger

        host = self.source
        attached_to = getattr(host, "attached_to", None)
        if attached_to is not None:
            resolved = context.state.find_object(attached_to)
            if resolved is not None:
                host = resolved
        player = _defending_player_of(host, context)
        if player is None:
            return
        inner = build_effects(
            [EffectSpec(type=d["type"], params=dict(d.get("params") or {})) for d in self.inner_specs],
            self.source,
        )
        for effect in inner:
            if hasattr(effect, "player") and getattr(effect, "player", None) is None:
                effect.player = player
        context.state.temporary_player_triggers.append(
            TemporaryPlayerTrigger(
                player_id=player.id,
                event_type=self.event_type,
                effects=inner,
                install_turn=context.state.internal_turn.number,
                description=self.description,
            )
        )


#: Events whose "whenever that creature <acts> this turn" trigger stops with the chosen object (RULE 400.7). DIES and
#: leaves-the-battlefield heads are not here: the death itself is the zone change the trigger waits for.
LINKED_OBJECT_STAY_EVENTS = frozenset({"ATTACKS", "BECOMES_BLOCKED", "DAMAGE"})


class CreateTurnTriggerEffect(GameEffect):
    """A spell or ability that creates a triggered ability lasting the turn (RULE
    603.7a) — "whenever a creature you control attacks this turn, create a 1/1 …"
    (Indulge // Excess), "until end of turn, whenever a player casts an instant or
    sorcery spell, that player copies it" (Bonus Round).

    ``trigger`` is the same dict an ordinary triggered ability carries (event +
    subject condition + filters) and ``effects`` its ``{"type", "params"}`` body; both
    are bound here through `bind_ability`, so the trigger is read by exactly the
    predicates a permanent's would be, with this effect's source (the spell) as the
    ability's source and its controller as the ability's controller. The result is
    appended to `GameState.turn_scoped_triggers`. ``once`` makes it the one-shot "when
    you next cast …" variant.

    ``target_kind`` (PAR-124, Graceful Reprieve — "When target creature dies
    this turn, return that card to the battlefield under its owner's
    control.") scopes the RULE 603.1 condition to the *chosen RULE 115
    target* by baking its ``instance_id`` into the trigger condition
    (``instance_id_override``, `binding.core._subject_condition`) rather
    than rebinding the whole ability's ``source`` to it — PAR-125 found that
    rebinding wrong: it also redirects every plain, untargeted effect body
    (a bare "you gain life") onto the *target's* controller instead of the
    spell's own, since those effects' default player-resolution reads
    ``self.source.controller_id``. The ability itself stays bound to
    ``self.source`` (the spell) throughout — "you" in the body still means
    its controller. An inner effect that *does* need the captured object
    itself (Graceful Reprieve's own "return **that card**") reads it off
    `GameContext.trigger_event` the same way a RULE 603.1 group-subject
    pronoun already does (`ReturnSelfToBattlefieldEffect.
    target_kind="trigger_subject"`), not via ``source`` identity.
    """

    def __init__(
        self,
        trigger: Optional[dict[str, Any]] = None,
        effects: Optional[list[dict[str, Any]]] = None,
        optional: bool = False,
        once: bool = False,
        description: str = "",
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        previous_subject: bool = False,
        creature_filter: Optional[dict[str, Any]] = None,
        bake_previous_objects: bool = False,
        bake_source_object: bool = False,
        grant_zone: Optional[str] = None,
        damaged_this_way: bool = False,
        duration: Optional[str] = None,
        created_subject: bool = False,
    ) -> None:
        super().__init__(source)
        #: "Create a 2/2 Spirit token. **When that token leaves the battlefield**, put the exiled card into your
        #: hand." (Ugin, the Ineffable) -- RULE 603.7c: the watched object is the token this same resolution just
        #: made (`GameContext.created_objects`), fixed now and watched for as long as that one battlefield visit
        #: lasts (not the turn); the body reads the cards this resolution linked (RULE 607.2a), captured now so a
        #: later activation of the same source keeps its own, independent link.
        self.created_subject = bool(created_subject)
        #: ``"your_next_turn"`` (RULE 611.2b) keeps the trigger past this turn, until the controller's next turn.
        self.until_your_next_turn = duration == "your_next_turn"
        #: ``"end_of_your_next_turn"`` (RULE 611.2) keeps it through the cleanup of the controller's next turn.
        self.through_your_next_turn = duration == "end_of_your_next_turn"
        self.trigger = dict(trigger or {})
        self.inner_specs = list(effects or [])
        self.optional = bool(optional)
        self.once = bool(once)
        self.description = str(description)
        #: ``creature_filter`` narrows the chosen target ("target creature **with a counter on it**", Together Forever).
        self.target_spec = (
            TargetSpec(kind=target_kind, creature_filter=creature_filter) if target_kind else None
        )
        #: PAR-102: "Target creature gets +2/+0 until end of turn. When **that creature** dies this
        #: turn, draw a card." — the trigger's subject is whatever the *preceding clause* chose
        #: (`GameContext.previous_targets`), not a target of its own.
        self.previous_subject = bool(previous_subject)
        #: PAR-160: "Target creature gets +1/+1 until end of turn. When ~ leaves the battlefield this turn,
        #: sacrifice **that creature**." (Phantasmal Mount) — the *body* names the preceding clause's chosen
        #: creature while the trigger's own subject is something else (here the source), so the chosen
        #: object is baked into the body's `sacrifice_specific` at creation (the delayed-trigger
        #: ``previous_targets`` capture) together with its zone stay (RULE 400.7).
        self.bake_previous_objects = bool(bake_previous_objects)
        self.bake_source_object = bool(bake_source_object)
        self.grant_zone = grant_zone
        #: "Whenever a creature dealt damage this way dies this turn" (Ghired's Belligerence, Reckless Blaze,
        #: Skeletonize): the trigger watches only the creatures the preceding damage clause hit
        #: (`GameContext.damaged_this_way`), captured when this effect resolves.
        self.damaged_this_way = bool(damaged_this_way)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..binding.core import bind_ability  # function-scoped: effects↔binder cycle
        from ...parser.oracle.spec import AbilitySpec, EffectSpec
        from ...models.game.game_object import Zone
        from ...models.game.game_state import TurnScopedTrigger

        dealt_damage_visits = None
        if self.damaged_this_way:
            # RULE 603.7c: the watched set is whatever the damage clause hit; nothing hit means nothing to watch.
            dealt_damage_visits = {
                o.instance_id: o.zone_incarnation for o in context.damaged_this_way
                if getattr(o, "zone", None) == Zone.BATTLEFIELD
            }
            if not dealt_damage_visits:
                return
        if not self.trigger.get("event") or not self.inner_specs:
            return
        if self.grant_zone is not None and (
            self.source is None or self.source.zone != self.grant_zone
            or self.source.is_token or self.target_spec is not None or self.previous_subject
        ):
            return
        trigger = dict(self.trigger)
        chosen_object = None
        created_watch = None
        if self.created_subject:
            made = [o for o in context.created_objects if getattr(o, "zone", None) == Zone.BATTLEFIELD]
            if not made:
                return  # RULE 608.2b: nothing was created, so "that token" names nothing to watch
            created_watch = made[0]
            trigger["condition"] = {**dict(trigger.get("condition") or {}), "instance_id_override": created_watch.instance_id}
        if not self.grant_zone and (trigger.get("condition") or {}).get("subject") == "you":
            controller = _controller_of(self.source, context)
            if controller is None:
                return
            trigger["condition"] = {**trigger["condition"], "controller_id_override": controller.id}
        if self.target_spec is not None or self.previous_subject:
            if self.previous_subject:
                chosen = [t for t in context.previous_targets if t is not None]
                target = chosen[0] if chosen else None
            else:
                target = targets[0] if targets else None
            if target is None:
                return  # RULE 608.2b: fizzle — no legal target remained
            if hasattr(target, "instance_id"):
                chosen_object = target
                trigger["condition"] = {
                    **dict(trigger.get("condition") or {}),
                    "instance_id_override": target.instance_id,
                    **({"graveyard_incarnation_override": target.zone_incarnation + 1}
                       if trigger.get("event") == "DIES" else {}),
                }
            else:
                # RULE 603.7c: a chosen *player* ("choose target opponent. Whenever a creature you control deals combat
                # damage to that player this turn", Great Train Heist) scopes the DAMAGE recipient, not the acting object.
                trigger["condition"] = {
                    **dict(trigger.get("condition") or {}), "recipient_player_id_override": target.id,
                }
        # RULE 400.7: a body that acts on this ability's own source ("destroy ~") must not touch a later
        # incarnation of it, so the zone stay it was created in rides along as a parameter.
        source_stay = getattr(self.source, "zone_incarnation", None)
        spec = AbilitySpec(
            "triggered",
            effects=[
                EffectSpec(
                    type=d["type"],
                    params={**(d.get("params") or {}),
                            **({"source_incarnation": source_stay}
                               if (d.get("params") or {}).get("source_only") else {})},
                    condition=d.get("condition"),
                )
                for d in self.inner_specs
            ],
            trigger=trigger,
            optional=self.optional,
            raw_text=self.description,
        )
        if self.grant_zone is not None:
            # RULE 113.8: a card outside the battlefield has no controller;
            # its granted ability belongs to its owner, even if stolen
            # before exile. Binding captures "you" against that owner.
            previous_controller = self.source.controller_id
            self.source.controller_id = self.source.owner_id
            try:
                ability = bind_ability(spec, source=self.source)
            finally:
                self.source.controller_id = previous_controller
            controller = context.state.player_by_id(self.source.owner_id)
        else:
            ability = bind_ability(spec, source=self.source)
            controller = _controller_of(self.source, context)
        baked_objects = [t for t in context.previous_targets if t is not None] if self.bake_previous_objects else []
        if self.bake_source_object:
            original_visit = context.resolving_source_incarnation
            baked_objects = ([self.source] if self.source is not None
                and self.source in context.state.permanents()
                and (original_visit is None or self.source.zone_incarnation == original_visit) else [])
        if (self.bake_previous_objects or self.bake_source_object) and not baked_objects:
            return  # RULE 608.2b: the earlier clause's target was illegal, so "that creature" names nothing
        for one in ability if isinstance(ability, list) else [ability]:
            if controller is not None:
                one.controller_id = controller.id
            if self.grant_zone is not None:
                # RULE 603.4: a queued trigger must also find the same
                # exiled object when it resolves, after responses.
                from .composition import IfElseEffect
                visit_condition = {
                    'kind': 'zone_visit', 'zone': self.grant_zone, 'incarnation': source_stay,
                }
                guarded = IfElseEffect(condition=visit_condition, source=self.source)

                def guard_choices(value):
                    if isinstance(value, list):
                        return [guard_choices(item) for item in value]
                    if not isinstance(value, dict):
                        return value
                    result = {key: guard_choices(item) for key, item in value.items()}
                    if result.get('type') == 'optional':
                        # A pending choice can survive cloning or replay
                        # edits. Recheck before starting its selected body,
                        # without gating instructions after that body returns
                        # the source and intentionally changes its visit.
                        params = result['params']
                        for branch in ('effects', 'else_effects'):
                            if params.get(branch):
                                params[branch] = [EffectSpec('if_else', {
                                    'condition': visit_condition,
                                    'then': params[branch], 'else': [],
                                }).to_dict()]
                    return result

                guarded.then_specs = guard_choices([effect.to_dict() for effect in spec.effects])
                one.effects = [guarded]
            for effect in getattr(one, "effects", []) if baked_objects else []:
                if isinstance(effect, SacrificeSpecificEffect):
                    effect.objects = list(baked_objects)
                    effect.incarnations = {o.instance_id: o.zone_incarnation for o in baked_objects}
            linked = chosen_object if chosen_object is not None and trigger.get("event") in LINKED_OBJECT_STAY_EVENTS else None
            if created_watch is not None:
                for effect in getattr(one, "effects", []):
                    if hasattr(effect, "capture_linked_pool"):
                        effect.capture_linked_pool(context)
                context.state.turn_scoped_triggers.append(TurnScopedTrigger(
                    one, None, once=True, bound_object_id=created_watch.instance_id,
                    bound_incarnation=created_watch.zone_incarnation))
                continue
            expiry = None
            if self.until_your_next_turn and one.controller_id is not None:
                expiry = (one.controller_id, context.state.internal_turn.number)
            through = None
            if self.through_your_next_turn and one.controller_id is not None:
                through = [one.controller_id, context.state.internal_turn.number, None]
            context.state.turn_scoped_triggers.append(
                TurnScopedTrigger(one, None if self.grant_zone or expiry or through else context.state.internal_turn.number,
                    once=self.once,
                    bound_object_id=linked.instance_id if linked is not None
                    else (self.source.instance_id if self.grant_zone else None),
                    bound_incarnation=linked.zone_incarnation if linked is not None
                    else (source_stay if self.grant_zone else None),
                    bound_zone=self.grant_zone, ends_when_object_moves=linked is not None,
                    dealt_damage_visits=dealt_damage_visits, until_next_turn_of=expiry,
                    through_next_turn_of=through)
            )


class PayEnergyThenEffect(GameEffect):
    """RULE 122/601.2b resolve-time optional cost: "you may pay {E}{E}. If you
    do, `<effect>`." (Aether Chaser/Herder/Inspector/Swooper — "…create a 1/1
    colorless Servo artifact creature token"). The controller may pay
    ``amount`` energy counters; only if they do do the ``effects`` follow —
    a genuine player decision (unlike the flat "Pay {E}" *activated-ability
    cost*, `ActivationCost.pay_energy`), so it opens an interactive yes/no
    `pay_energy_then` `pending_choice` at resolution (`RulesEngine.request_
    pay_energy_then`), mirroring the shock-land pay-life choice.

    ``effects`` are whitelisted descriptor dicts, built into live effects
    lazily at resolution (mirroring `InstallTemporaryPlayerTriggerEffect`);
    an "If you do" follow-up exposes its target requirements on the
    enclosing ability and resumes with those selected targets. If the
    controller can't afford ``amount``
    energy, the payment simply never happens (no choice offered).
    """

    def __init__(
        self,
        amount: int = 0,
        effects: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
        variable: bool = False,
        target_kind: Optional[str] = None,
        amount_from_target_mana_value: bool = False,
    ) -> None:
        super().__init__(source)
        #: "…you may pay an amount of {E} equal to **that permanent's mana value**. If you do, gain control of it."
        #: (Confiscation Coup) — the spell's own target (``target_kind``) prices the payment, and is handed on to the
        #: "if you do" effects (they see it as their target, like `pay_cost_then`'s branches).
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        self.amount_from_target_mana_value = bool(amount_from_target_mana_value)
        self.amount = int(amount)
        self.inner_specs = list(effects or [])
        #: "you may pay **one or more** {E}. If you do, … X …" (Rampaging Aetherhood, Territorial Aetherkite, Pia
        #: Nalaar) — the payer announces how much (one option per affordable amount, RULE 107.1b "X is chosen by the
        #: payer") and the paid amount is bound to the ``"x"`` sentinel in ``effects``. ``amount`` is the minimum.
        self.variable = bool(variable)

    @property
    def target_specs(self) -> list[TargetSpec]:
        # RULE 603.3d/601.2c: an "If you do" branch announces targets
        # before the enclosing trigger resolves and offers its payment.
        from .composition import _build

        if self.target_spec is not None:
            # Confiscation Coup names its existing spell target again in
            # the branch; it does not announce a second independent pick.
            return super().target_specs
        return super().target_specs + [
            spec for effect in _build(self.inner_specs, self.source)
            for spec in effect.target_specs
        ]

    @property
    def owns_x_sentinel(self) -> bool:
        """A variable payment announces its own X when the choice is answered (ENG-48's `PayCostThenEffect` idiom):
        the branch specs' ``"x"`` is the paid amount, so `RulesEngine._substitute_x` must not fill it first."""
        return self.variable

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if self.target_spec is None and len(self.target_specs) == 1 and targets:
            # RULE 608.2b: do not offer payment after its sole target
            # becomes illegal. Inner effects are constructed after payment.
            from ..targeting import legal_targets

            legal_ids = {
                option.get("instance_id", option.get("player_id", option.get("stack_id")))
                for option in legal_targets(context.state, player.id, self.target_specs[0],
                                            source=self.source, trigger_event=context.trigger_event)
            } if player is not None else set()
            targets = [target for target in (targets or [])
                       if getattr(target, "instance_id", getattr(target, "id", None)) in legal_ids]
            if not targets:
                return
        amount = self.amount
        if self.amount_from_target_mana_value:
            target = next((t for t in (targets or []) if t is not None), None)
            if target is None:
                return  # the target is gone — nothing to price or take
            amount = int(getattr(target, "mana_value", 0) or 0)
        floor = max(1, amount) if self.variable else amount
        if player is None or player.counters.get("energy", 0) < floor:
            return  # can't pay — the optional payment simply doesn't happen
        context.engine._request_pay_energy_then(
            player, floor, self.inner_specs, self.source, variable=self.variable, targets=targets,
            trigger_event=context.trigger_event, previous_targets=context.previous_targets,
        )




class PayCostThenPreviousMvEffect(GameEffect):
    """MEC-52 — the "and pay its mana cost" half of Back from the Brink: a
    `_request_pay_cost_then` whose cost is the mana cost of whatever card the
    previous clause of this resolution exiled (`GameContext.previous_
    targets`). Paid ⇒ ``effects`` (a `copy_permanent` ``referent="previous"``
    of that same card); declined ⇒ nothing.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...models.mana.mana_cost import ManaCost  # function-scoped: import cycle
        from ..costs import ActivationCost  # function-scoped: import cycle

        prev = [
            o for o in context.previous_targets
            if getattr(o, "card", None) is not None
        ]
        if not prev:
            return
        card_obj = prev[0]
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        cost = ActivationCost(mana=ManaCost.from_card(card_obj.card))
        context.engine._request_pay_cost_then(
            controller,
            cost,
            effect_specs=[{
                "type": "copy_permanent",
                "params": {"target_kind": None, "referent": "previous"},
            }],
            source=self.source,
            prompt=f"Manakosten von {card_obj.name} bezahlen?",
            captured_previous=[card_obj],
        )


class MayExileSourceThenEffect(GameEffect):
    """``You may exile this card. If you do, <targeted payoff>.``

    Dies abilities need this as a resolution primitive rather than an
    activation cost: by the time the trigger resolves, its source is a card
    in a graveyard. The payoff is emitted as a reflexive trigger so ordinary
    target selection happens after the optional exile has succeeded.
    """

    def __init__(
        self, then_trigger: Optional[list[dict[str, Any]]] = None,
        prompt: Optional[str] = None,
        source: Optional["GameObject"] = None,
        required: bool = False,
    ) -> None:
        super().__init__(source)
        self.then_trigger_specs = list(then_trigger or [])
        self.prompt = prompt
        #: "Exile it. When you do, ..." (Glissa's Retriever, RULE 603.12): the exile is not a choice, so it happens
        #: at once and only the reflexive payoff follows.
        self.required = required

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        context.engine._request_exile_source_then(
            player, self.source, self.then_trigger_specs, prompt=self.prompt,
            event=getattr(context, "trigger_event", None), required=self.required,
        )


#: `ReflexiveTriggerEffect.carry_referent`: the antecedent's object is whatever it made or returned this resolution.
CARRIED_CREATED = "created"


class CarriedAntecedentEffect(GameEffect):
    """RULE 603.12 + 608.2h (PAR-286): the first instruction of a reflexive trigger whose payoff names the antecedent's
    object ("Create a 4/4 token. When you do, **it** deals damage equal to its power ...", "Amass Orcs 2. When you do,
    ~ deals X damage ..., where X is the amassed Army's power").

    The reflexive trigger is a fresh ability with its own resolution, so what the antecedent made is gone from the
    context by then. `RulesEngine.enqueue_reflexive_trigger` records those objects here together with the zone visit
    each was in (RULE 400.7); on resolution this seeds `GameContext.previous_targets`, the referent every payoff
    reader already uses for "it" / "that creature". An object that has since changed zones is a new object (RULE
    400.7), so the payoff never touches the new one: it reads the departed visit's last-known snapshot
    (`GameState.zone_visit_sources`, taken as it left the battlefield, RULE 608.2h / 113.7a) for a source's damage
    or amount, and an instruction that needs the object still in play (a fight, RULE 701.14b) finds it gone and does
    nothing. A visit with no snapshot (it never left the battlefield) is dropped. The seeding consumes no target.
    """

    def __init__(self, objects: list[Any], source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.carried = [(obj, getattr(obj, "zone_incarnation", None)) for obj in objects]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        seeded: list[Any] = []
        for obj, visit in self.carried:
            if getattr(obj, "zone_incarnation", None) == visit:
                seeded.append(obj)
                continue
            last_known = context.state.zone_visit_sources.get((getattr(obj, "instance_id", None), visit))
            if last_known is not None:
                seeded.append(last_known)
        context.previous_targets = seeded


class ReflexiveTriggerEffect(GameEffect):
    """RULE 603.12: put a "When you do, `<effect>`" reflexive triggered
    ability on the stack.

    The body of a `ChooseObjectsEffect`'s ``then`` list ("You may tap
    another untapped Merfolk you control. When you do, return target
    creature card … from your graveyard to the battlefield." — Meanders
    Guide): ``then`` only runs once a pick was actually made, so the
    reflexive trigger exists only if the antecedent happened, and its own
    RULE 115 target is chosen when it is put on the stack, not before.
    Unlike `PayCostThenEffect`'s own ``then_trigger`` this has no payment of
    its own — the antecedent is whatever effect carries this in ``then``.
    """

    def __init__(
        self, then_trigger: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
        then_trigger_condition: Optional[dict[str, Any]] = None,
        then_trigger_modes: Optional[dict[str, Any]] = None,
        carry_referent: Optional[str] = None,
        record_excess: bool = False,
    ) -> None:
        super().__init__(source)
        self.then_trigger_specs = list(then_trigger or [])
        #: RULE 120.4a + 603.12 (MEC-172): "When it deals excess damage this way, <payoff reading that amount>" -- the
        #: trigger exists only when the preceding damage was excess, and carries that amount as a last-known referent
        #: (`cost_referents`, kind ``excess``) readable while its own targets are announced.
        self.record_excess = bool(record_excess)
        #: RULE 603.12 + 608.2h (PAR-286): the antecedent's object the payoff names ("it", "the amassed Army"). The only
        #: vocabulary is `CARRIED_CREATED`: what the instruction before it made / returned / amassed
        #: (`GameContext.created_objects`). Anything else carries nothing (the readers ignore unknown keys).
        self.carry_referent = carry_referent
        #: RULE 603.12 + 700.2b: a modal reflexive trigger ("When you do, choose one —"); its modes are chosen as it is put on the stack.
        self.then_trigger_modes = dict(then_trigger_modes or {})
        #: RULE 603.12 + 603.4: "When you do, if <condition>, <effect>" -- checked as the reflexive trigger is
        #: created, so a false condition puts nothing on the stack and announces no target.
        self.then_trigger_condition = then_trigger_condition

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None or not (self.then_trigger_specs or self.then_trigger_modes):
            return
        carried = (
            [o for o in context.created_objects if o is not None]
            if self.carry_referent == CARRIED_CREATED else None
        )
        if self.record_excess:
            from .. import cost_referents  # function-scoped: cost_referents imports `continuous`, which imports this package

            excess = int(context.excess_damage_this_way or 0)
            if excess <= 0:
                return  # RULE 120.4a: no excess damage, so nothing triggered
            cost_referents.forget_referents(self.source, cost_referents.EXCESS_KIND)
            cost_referents.store_referents(self.source, cost_referents.EXCESS_KIND, [{"amount": excess, "count": 1}])
        context.enqueue_reflexive_trigger(
            self.then_trigger_specs, self.source, condition=self.then_trigger_condition,
            modes=self.then_trigger_modes or None, carried_objects=carried)


class PayCostThenEffect(GameEffect):
    """RULE 118.3-style resolve-time optional payment: "you may pay
    `<cost>`. If you do, `<effect>`." — the general form of
    `PayEnergyThenEffect` above, which only ever handled ``{E}`` pips.

    ``cost`` is free-form cost *text* parsed by `game/costs.py`'s
    `parse_activation_cost`, so mana / life / discard / sacrifice all work
    through the one `_can_pay_player_cost`/`_pay_player_cost` path ward and
    "sacrifice ~ unless you pay" already share, rather than a fourth
    parallel payment implementation.

    ``payer`` says *who* is asked: ``"controller"`` (Mana Vault's own
    upkeep untap), ``"event_controller"``/``"event_player"`` — the player
    named by the triggering event (Wandering Archaic taxes the **opponent
    who cast the spell**, not its own controller) — or
    ``"attached_permanent"`` (MEC-43 round 4F, Dance of the Dead's own
    "enchanted creature's controller may pay…") — whoever currently
    controls the host this ability's own source (an Aura/Equipment) is
    attached to, read live rather than the ability's own source's
    controller.

    ``else_effects`` is the "**If you don't**, `<effect>`." branch, which for
    Wandering Archaic is the entire point: the opponent *declining* is what
    lets you copy their spell.
    """

    def __init__(
        self,
        cost: Any = "",
        effects: Optional[list[dict[str, Any]]] = None,
        else_effects: Optional[list[dict[str, Any]]] = None,
        payer: str = "controller",
        source: Optional["GameObject"] = None,
        remember_trigger_subject: bool = False,
        target_kind: Optional[str] = None,
        sacrifice_or_discard: bool = False,
        capture_previous: bool = False,
        prompt: Optional[str] = None,
        remember_trigger_stack_id: bool = False,
        then_trigger: Optional[list[dict[str, Any]]] = None,
        then_trigger_modes: Optional[dict[str, Any]] = None,
        x_color: Optional[str] = None,
        x_from_trigger_event: Optional[str] = None,
        pay_life_x: bool = False,
        remove_counter_kind_for_x: Optional[str] = None,
        x_cap_from_trigger_event: Optional[str] = None,
        x_cap_selector: Optional[str] = None,
        effects_as_payer: bool = False,
        unless: bool = False,
    ) -> None:
        super().__init__(source)
        #: PAR-339 (RULE 118.12, 601.2c): "<effect> unless <player> pays <cost>" -- ``else_effects`` *is* the main effect, so its
        #: targets are announced with the ability (`target_specs`) and judged again when it resolves: a main effect whose
        #: sole target became illegal asks nobody (RULE 608.2b). The paid branch is empty.
        self.unless = bool(unless)
        #: PAR-298 (RULE 608.2d): the paid / declined branch runs as the payer, so its untargeted "they" is that player
        #: ("that player may pay {2}. If they do, they draw a card", Unifying Theory); `GameContext.acting_player_id`.
        self.effects_as_payer = bool(effects_as_payer)
        #: "…you may pay {X}. If you do, draw X cards. X can't be greater than the amount of life you gained this turn."
        #: (Shanna, Purifying Blade; Mortarion) — a `continuous.count_selector` name evaluated for the payer when the
        #: offer is built, capping the largest X offered (RULE 107.3a: X is announced as part of paying).
        self.x_cap_selector = x_cap_selector
        #: "…you may pay {X}, where X is less than or equal to the amount of life you gained." (Well of Lost Dreams) —
        #: the largest X offered is capped by this field of the firing event.
        self.x_cap_from_trigger_event = x_cap_from_trigger_event
        #: The cost is "Pay X life" with X from ``x_from_trigger_event`` (a literal ``"x"`` in a cost dict would be
        #: rewritten by the composition layer's X substitution before this effect ever ran).
        self.pay_life_x = bool(pay_life_x)
        self.remove_counter_kind_for_x = remove_counter_kind_for_x
        #: "…you may pay X life, where X is that spell's mana value. If you do, … X +1/+1 counters …" (G'raha Tia) —
        #: X is a field of the firing event (``mana_value``): it prices a ``Pay X life`` cost and binds the branch's
        #: ``"$x"`` sentinel, measured when the trigger resolves.
        self.x_from_trigger_event = x_from_trigger_event
        #: "…you may pay **any amount of {R}**." (Leyline Tyrant) — a ``{X}`` cost whose X is paid in this colour.
        self.x_color = x_color
        self.cost_data = cost
        self.inner_specs = list(effects or [])
        self.else_specs = list(else_effects or [])
        #: "You may `<cost>`. **When you do**, `<targeted payoff>`." (Sample
        #: Collector, Curious Forager, Warren Torchmaster) — RULE 603.12's
        #: reflexive triggered ability. Unlike ``effects`` (continuing the
        #: enclosing resolution with its already announced targets), these
        #: serialized `EffectSpec` dicts go on
        #: the stack as their *own* triggered ability once the cost is paid,
        #: with full target selection — see `RulesEngine.
        #: _resume_pay_cost_then`. Mutually exclusive with
        #: ``effects``/``else_effects`` in practice; an "if you don't" on a
        #: reflexive card doesn't occur.
        self.then_trigger_specs = list(then_trigger or [])
        self.then_trigger_modes = dict(then_trigger_modes or {})
        self.payer = payer
        #: "…unless they sacrifice a nonland permanent of their choice or
        #: discard a card." (Tergrid's Lantern, MEC-43 round 4E) — ORed
        #: onto the parsed ``cost_text`` at resolve time (`ActivationCost.
        #: sacrifice_or_discard`) rather than folded into ``cost_text``
        #: itself, since the plain regex cost parser has no grammar for
        #: this compound "sacrifice X **or** discard a card" shape (every
        #: other field on `ActivationCost` is AND-combined).
        self.sacrifice_or_discard = sacrifice_or_discard
        # A deferred "unless" branch may still name the permanent targeted
        # by the preceding instruction (Torment of Venom).  Preserve that
        # RULE 608.2 referent across its payment choice.
        self.capture_previous = capture_previous
        #: A custom prompt (Tergrid, God of Fright, MEC-43 round 4E — "you
        #: may put that card... onto the battlefield") — the default
        #: ``f"{cost_label} bezahlen?"`` reads oddly for a genuinely free
        #: ``cost=""`` "you may `<do something>`" framing, since there's
        #: nothing to name as the cost.
        self.prompt = prompt
        #: "Whenever another creature you control enters, you may pay
        #: `<cost>`. If you do, `<effect>` **it**." (Emiel the Blessed) —
        #: ``context.trigger_event`` is only live for this, the *first*,
        #: still-synchronous `apply()` call; the "if you do" branch runs
        #: later, once the interactive choice is answered, by which point
        #: that window has closed. Stamping the subject onto `GameObject.
        #: remembered_instance_id` here lets the deferred branch's own
        #: effects (`AddCountersEffect`'s ``trigger_subject_key="remembered"``)
        #: read it back.
        self.remember_trigger_subject = remember_trigger_subject
        #: "{T}: **Target player** loses 3 life unless they sacrifice a
        #: nonland permanent of their choice or discard a card."
        #: (Tergrid's Lantern, MEC-43 round 4E) — a genuine RULE 115
        #: target, unlike every other ``payer`` mode below (each derived
        #: from a firing event or this ability's own controller);
        #: meaningful only together with ``payer="target"``.
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        #: The `StackItem.stack_id` sibling of ``remember_trigger_subject``
        #: above — "Whenever you activate an ability, ... you may pay {2}.
        #: If you do, copy **that ability**." (Rings of Brighthearth) names
        #: an ability item, which has no `instance_id` of its own. Stamps
        #: `GameObject.remembered_stack_id`; `CopyAbilityEffect` reads it
        #: back on the deferred side.
        self.remember_trigger_stack_id = remember_trigger_stack_id

    @property
    def target_specs(self) -> list[TargetSpec]:
        # RULE 601.2c: "If you do, target ..." still announces its target
        # with the enclosing spell, before payment is offered. A "When you
        # do" payoff lives in then_trigger_specs and announces nothing here.
        from .composition import _build

        branches = self.inner_specs + (self.else_specs if self.unless else [])
        return super().target_specs + [
            spec for effect in _build(branches, self.source)
            for spec in effect.target_specs
        ]

    @property
    def owns_x_sentinel(self) -> bool:
        """ENG-48: a "you may pay {X}" cost announces its own X when the
        choice is answered (RULE 107.3a), so the branch specs' ``"x"`` is
        *that* X — `RulesEngine._substitute_x` must not fill it with the
        enclosing spell/ability's (usually 0) first."""
        return isinstance(self.cost_data, str) and "{x}" in self.cost_data.lower()

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..costs import parse_activation_cost  # function-scoped: import cycle

        # RULE 608.2b: an optional payment does not happen if its sole
        # announced target has become illegal. The branch is built only
        # after payment, so its own effect cannot guard that earlier action.
        if self.target_spec is None and len(self.target_specs) == 1 and targets:
            from ..targeting import legal_targets

            controller = _controller_of(self.source, context)
            options = legal_targets(
                context.state, controller.id, self.target_specs[0],
                source=self.source, trigger_event=context.trigger_event,
            )
            legal_ids = {
                option.get("instance_id", option.get("player_id", option.get("stack_id")))
                for option in options
            }
            targets = [target for target in targets if
                       getattr(target, "instance_id", getattr(target, "id", getattr(target, "stack_id", None)))
                       in legal_ids]
            if not targets:
                return
        if self.remember_trigger_subject and self.source is not None:
            event = context.trigger_event
            self.source.remembered_instance_id = (event or {}).get("instance_id")
        if self.remember_trigger_stack_id and self.source is not None:
            event = context.trigger_event
            self.source.remembered_stack_id = (event or {}).get("stack_id")
        if self.payer == "target":
            # See ``target_kind`` above — the payer is whoever this
            # ability's own RULE 115 target resolved to.
            player = targets[0] if targets else None
        elif self.payer == "target_controller":
            subject = targets[0] if targets else None
            player = (
                context.state.player_by_id(subject.controller_id)
                if getattr(subject, "controller_id", None) is not None
                else None
            )
        elif self.payer == "event_controller":
            player = _event_player(context)
        elif self.payer == "event_player":
            player = _event_player(context, key="player_id")
        elif self.payer == "defending_player":
            # "Whenever ~ attacks, defending player may pay {4}. If that player doesn't, …" (Shrouded Serpent)
            # — RULE 506.3d/508.1: the player the source is attacking, read off its combat_defender stamp.
            player = _defending_player_of(self.source, context)
        elif self.payer == "trigger_subject_controller":
            # "Whenever a creature deals combat damage to one of your opponents, **its controller** may pay
            # 1 life." (Gix, Yawgmoth Praetor) — whoever controls the creature that satisfied this group
            # trigger (`effect_conditions.subject_of("entering")`, a DAMAGE event's ``source_id`` included).
            from .. import effect_conditions  # function-scoped: effects↔conditions cycle

            subject = effect_conditions.subject_of("entering", context, self.source, targets)
            player = (
                context.state.player_by_id(subject.controller_id)
                if getattr(subject, "controller_id", None) is not None else None
            )
        elif self.payer == "previous_target_controller":
            # "…that permanent's controller may sacrifice a land…" (Chain of
            # Vapor) — the controller of whatever this same resolution's
            # *previous* clause targeted (RULE 608.2's referent,
            # `GameContext.previous_targets`), not this spell's own caster —
            # a bounce spell almost always targets an opponent's permanent,
            # so it's *them* being asked, not the caster.
            prev = list(context.previous_targets)
            player = (
                context.state.player_by_id(prev[0].controller_id)
                if prev and getattr(prev[0], "controller_id", None)
                else None
            )
            if player is None and not prev and context.last_known_controller_id is not None:
                # RULE 608.2h: the trigger's subject is gone; its last-known controller is still the one asked.
                player = context.state.player_by_id(context.last_known_controller_id)
        elif self.payer == "previous_target_owner":
            # "For each Spirit, return it to its owner's hand unless that player pays {3}" (Cut the Tethers): "that
            # player" is the owner the clause just named (RULE 108.3: an owner never changes, so it reads the same for
            # a referent that already moved), not the controller.
            prev = list(context.previous_targets)
            owner_id = getattr(prev[0], "owner_id", None) if prev else None
            player = context.state.player_by_id(owner_id) if owner_id is not None else None
        elif self.payer == "attached_permanent":
            # "At the beginning of the upkeep of enchanted creature's
            # controller, that player may pay …" (MEC-43 round 4F — Dance
            # of the Dead) — the *current* controller of whatever this
            # Aura/Equipment is attached to, read live (not this ability's
            # own source's controller, which can differ after a
            # control-change effect on the host). `GameObject.attached_to`
            # is an instance id, not the object itself (`TapEffect`'s own
            # ``target_kind="attached_permanent"`` mode resolves it the
            # same way).
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            player = context.state.player_by_id(host.controller_id) if host is not None else None
        else:
            player = _controller_of(self.source, context)
        if player is None:
            return
        cost = parse_activation_cost(self.cost_data)
        from ..costs import PAY_LIFE_X
        trigger_x: Optional[int] = None
        if self.x_from_trigger_event:
            raw = (context.trigger_event or {}).get(self.x_from_trigger_event)
            trigger_x = int(raw) if isinstance(raw, int) and not isinstance(raw, bool) else 0
        if cost.pay_life == PAY_LIFE_X:
            cost.pay_life = trigger_x if trigger_x is not None else int(getattr(self.source, "x_paid", 0) or 0)
        elif self.pay_life_x and trigger_x is not None:
            cost.pay_life = trigger_x
        if self.remove_counter_kind_for_x is not None:
            if not trigger_x or self.source not in context.state.permanents():
                return
            cost.remove_counters = (self.remove_counter_kind_for_x, trigger_x)
        if self.sacrifice_or_discard:
            cost.sacrifice_or_discard = True
        # "…its controller may pay 1 life. If they do, **they** draw a card." (Gix) — the paid branch is
        # resolved later, as the payer: its untargeted "you"/"they" default (`_controller_of`) reads
        # `GameContext.acting_player_id`, which `_request_pay_cost_then` snapshots into the pending choice.
        outer_acting = context.acting_player_id
        if self.payer == "trigger_subject_controller" or self.effects_as_payer:
            context.acting_player_id = player.id
        try:
            x_cap: Optional[int] = None
            if self.x_cap_from_trigger_event:
                raw_cap = (context.trigger_event or {}).get(self.x_cap_from_trigger_event)
                x_cap = int(raw_cap) if isinstance(raw_cap, int) and not isinstance(raw_cap, bool) else 0
            if self.x_cap_selector:
                from .. import continuous  # function-scoped: effects<->continuous cycle

                x_cap = max(0, continuous.count_selector(context.state, player.id, self.x_cap_selector, self.source))
            self._open_pay_cost_then(context, player, cost, targets, trigger_x, x_cap)
        finally:
            context.acting_player_id = outer_acting

    def _open_pay_cost_then(
        self, context: GameContext, player: Any, cost: Any, targets: Optional[list[Any]],
        trigger_x: Optional[int] = None, x_cap: Optional[int] = None,
    ) -> None:
        from .composition import BindEffect  # function-scoped: effects↔composition cycle

        def bound(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
            # ``"$x"`` is this trigger's X (BindEffect's ``$name`` sentinel): a plain ``"x"`` would already have been
            # rewritten with the *ability's* X by the enclosing composition layer (`composition._resolve_x`).
            return specs if trigger_x is None else BindEffect._substitute(specs, "$x", trigger_x)

        context.engine._request_pay_cost_then(
            player,
            cost,
            bound(self.inner_specs),
            self.source,
            else_effect_specs=bound(self.else_specs),
            # A reflexive trigger's baked-in "that spell" (Wandering
            # Archaic) has to reach the branch effects, which are built
            # fresh when the choice is answered rather than sitting on the
            # stack item where the usual target dispatch would find them.
            targets=list(targets or []),
            prompt=(self.prompt.replace("{revealed_card}", context.revealed_card.name)
                    if self.prompt and context.revealed_card is not None else self.prompt),
            then_trigger_specs=self.then_trigger_specs or None,
            then_trigger_modes=self.then_trigger_modes or None,
            x_color=self.x_color,
            x_cap=x_cap,
            # The outer trigger's own event, so a "When you do" payoff that
            # names it ("that player", "defending player's graveyard") can
            # read it back off its own `StackItem.trigger_event`.
            then_trigger_event=context.trigger_event,
            # "Otherwise, that creature ..." refers to the target already
            # chosen even though the paid branch never executes.
            captured_previous=(
                list(targets or []) if self.target_specs and self.target_spec is None
                else list(context.previous_targets) if self.capture_previous else None
            ),
        )


class PutEnteringIntoGraveyardEffect(GameEffect):
    """RULE 614.12: "If you don't, put it into its owner's graveyard." -- the
    "instead" half of an entry replacement (Mox Diamond: "If this artifact would
    enter, you may discard a land card instead. If you do, put this artifact onto
    the battlefield. If you don't, put it into its owner's graveyard.").

    Runs as a before-entry instruction (`entry_effect`) on the permanent spell
    that is resolving: the object never becomes a permanent, so no
    `ENTERS_BATTLEFIELD` fires. `RulesEngine._send_to_graveyard_unentered` clears
    the pending entry, which is how `_offer_enter_choices` and `resolve_choice`
    know to stop continuing the entry. Outside a resolving permanent spell
    (a batch entry such as a blink or reanimation) the object is flagged
    ``entry_abandoned`` and `battlefield_batches.advance_battlefield_batch`
    sends it to its owner's graveyard without admitting it.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        entry = context.state.pending_permanent_entry
        if entry is not None and entry["obj"] is self.source:
            context.engine._send_to_graveyard_unentered(self.source)
        else:
            self.source.entry_abandoned = True


class RequestAllPlayersDeclineOrEffect(GameEffect):
    """"Any player may pay `<cost>`. If no one does, `<effect>`." (Rhystic
    Circle, MEC-30, RULE 118.3-adjacent) — the multi-player sibling of
    `PayCostThenEffect`: every living player gets an independent chance to
    pay, in turn order, and ``effects`` only resolves — once, for this
    effect's own controller — if literally every one of them declines (or
    can't pay). The first player to actually pay cancels the whole thing.
    See `RulesEngine._request_all_players_decline_or` for the turn-order
    chaining.

    ``cost`` is free-form cost text (`game/costs.py`'s
    `parse_activation_cost`), same as `PayCostThenEffect`.
    """

    def __init__(
        self,
        cost: str = "",
        effects: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
        paid_effects: Optional[list[dict[str, Any]]] = None,
        opponents_only: bool = False,
        prompt: Optional[str] = None,
        acceptor_is_target: bool = False,
        unless: bool = False,
    ) -> None:
        super().__init__(source)
        #: PAR-339 (RULE 118.12, 601.2c): "<effect> unless any player pays <cost>" -- ``effects`` *is* the main effect, so
        #: its targets are announced with the ability and the payment sweep (turn order, the first payment ends it) judges
        #: them again on resolution: an effect whose sole target became illegal asks nobody (RULE 608.2b). The effect then
        #: runs on those announced targets, not on the controller.
        self.unless = bool(unless)
        self.cost_text = str(cost)
        #: PAR-280: the question put to each player for a free "may have you <benefit>" choice.
        self.prompt = str(prompt) if prompt else None
        #: PAR-280: the accepting player is the paid branch's "that player" (Sin Prodder's damage recipient).
        self.acceptor_is_target = bool(acceptor_is_target)
        self.inner_specs = list(effects or [])
        #: PAR-208: "If a player does, <effect>" -- the payoff run once when the first player pays.
        self.paid_specs = list(paid_effects or [])
        #: PAR-208: "any opponent may ..." -- the ability's controller is not asked.
        self.opponents_only = bool(opponents_only)

    @property
    def target_specs(self) -> list[TargetSpec]:
        if not self.unless:
            return super().target_specs
        from .composition import _build  # function-scoped: effects<->composition cycle

        return super().target_specs + [
            spec for effect in _build(self.inner_specs, self.source) for spec in effect.target_specs
        ]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..costs import parse_activation_cost  # function-scoped: import cycle

        controller = _controller_of(self.source, context)
        if controller is None:
            return
        body_targets: Optional[list[Any]] = [] if self.unless else None
        if self.unless and self.target_specs:
            from ..targeting import legal_targets  # function-scoped: effects<->targeting cycle

            # RULE 608.2b: the announced target is judged again on resolution; with none left nobody is asked.
            legal_ids = {
                option.get("instance_id", option.get("player_id", option.get("stack_id")))
                for spec in self.target_specs
                for option in legal_targets(
                    context.state, controller.id, spec, source=self.source, trigger_event=context.trigger_event,
                )
            }
            body_targets = [t for t in (targets or []) if
                            getattr(t, "instance_id", getattr(t, "id", getattr(t, "stack_id", None))) in legal_ids]
            if not body_targets:
                return
        context.engine._request_all_players_decline_or(
            parse_activation_cost(self.cost_text), self.inner_specs, self.source, controller.id,
            paid_effect_specs=self.paid_specs, opponents_only=self.opponents_only,
            prompt=self.prompt, acceptor_is_target=self.acceptor_is_target, body_targets=body_targets,
        )


class UntapSelfEffect(GameEffect):
    """"Untap this permanent." (Mana Vault's upkeep payoff) — the untap
    sibling of `TapEffect`'s self mode, scoped to the effect's own source.

    Deliberately bypasses `continuous.has_no_untap_static`: that gate is
    about the *untap step* (RULE 502.4), and a permanent whose whole point
    is "doesn't untap during your untap step, but here's how to untap it
    anyway" (Mana Vault, Winter Orb's cousins) must not have this blocked by
    its own restriction.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.source
        if target is not None:
            context.set_tapped(target, False)


class ReboundFreeCastWindowEffect(GameEffect):
    """RULE 702.88: offer the exact exiled card once during the next upkeep."""

    def __init__(self, source=None):
        super().__init__(source)
        self.exile_incarnation = getattr(source, 'zone_incarnation', None)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        obj = self.source
        if (obj is None or obj.zone != Zone.EXILE
                or obj.zone_incarnation != self.exile_incarnation):
            return
        controller = _controller_of(obj, context)
        if controller is not None:
            context.engine._request_resolution_play(controller, [obj], free=True, only_spells=True)


class TheRingTemptsYouEffect(GameEffect):
    """"The Ring tempts you." (RULE 701.51a) — untargeted; the tempted
    player is the source's controller unless ``player`` names one.

    Everything the temptation *does* lives in `RulesEngine.
    the_ring_tempts_you`: level the emblem up, then choose a Ring-bearer
    (interactively when there's a real choice to make).
    """

    def __init__(self, player: Any = None, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.player = player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = self.player or _controller_of(self.source, context)
        if player is not None:
            context.engine.the_ring_tempts_you(player)


class ChooseObjectsEffect(GameEffect):
    """"[You] choose N <kind> you control and <do something to it>." — the
    spec-facing front for `RulesEngine._request_choose_objects`.

    The general answer to every clause that names *what kind* of permanent
    to act on but leaves *which one* to a player: Tevesh Szat's "you may
    sacrifice another creature or planeswalker", Professor Onyx's forced
    per-opponent sacrifice. Distinct from `SacrificeEffect`, which picks its
    own victim by criteria — use that where the rules pick (annihilator's
    "sacrifice N permanents" is still the defender's choice, but no shipped
    card cares which), and this where the player does.

    ``then``/``then_if_commander`` are serialized `EffectSpec` dicts applied
    once the picks are in: "**If you do**, draw two cards", and RULE 903's
    "if a commander was sacrificed this way, draw a card" on top. They can't
    be separate effects in the same list, because whether they apply is only
    known *after* the choice — which is exactly what a "you may" clause
    means.

    ``player_selector="active_player"`` (MEC-43, Sheoldred, Whispering
    One's "At the beginning of **each opponent's** upkeep, **that player**
    sacrifices a creature of their choice.") reads `GameState.active_player`
    live at resolution instead of this effect's own source's controller —
    the same "no subject of its own, read live off `GameState.
    active_player`" idiom `ExileTopOfLibraryEffect`/`LandOrFreeCastEffect`
    already established for Omen Machine's "each player's draw step, that
    player exiles…": a ``STEP_BEGIN`` trigger scoped to "not you" only ever
    fires during an *opponent's* own upkeep, which is exactly whoever is
    active at firing time.

    ``require_untapped=True`` (PAR-79 seventh increment — Gravelgill
    Scoundrel/Tidal Terror's "you may tap another untapped creature you
    control") narrows candidates to permanents that aren't already tapped;
    combined with ``exclude_self`` this is the general "choose N of your
    own untapped `<type>`s, excluding this permanent" shape "…another
    untapped `<type>` you control"/"…`<N>` other untapped `<type>`s you
    control" templates both need — no separate effect type, since
    `_request_choose_objects`'s ``action="tap"`` already does the rest.
    """

    def __init__(
        self,
        action: str = "sacrifice",
        what: str = "permanent",
        count: Union[int, str] = 1,
        optional: bool = False,
        exclude_self: bool = False,
        prompt: str = "",
        then: Optional[list[dict[str, Any]]] = None,
        then_if_commander: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
        player_selector: str = "controller",
        require_untapped: bool = False,
        else_effects: Optional[list[dict[str, Any]]] = None,
        card_types_any: Optional[list[str]] = None,
        permanent_filter: Optional[dict[str, Any]] = None,
        then_that_many: Optional[dict[str, Any]] = None,
        distinct_card_types: bool = False,
        pick_slots: Optional[list[dict[str, Any]]] = None,
        pool_zone: str = "battlefield",
        minimum_card_types: int = 0,
        pool_player_selector: str = "chooser",
        pool_zones: Optional[list[str]] = None,
        mana_value_less_than_trigger: bool = False,
        count_amount: Optional[dict[str, Any]] = None,
        target_kind: Optional[str] = None,
        saddlers_only: bool = False,
        reference: Optional[str] = None,
        all_or_nothing: bool = False,
        record_referent: bool = False,
        requires_source_permanent: bool = False,
        rest_destination: Optional[str] = None,
        random_pick: bool = False,
        attaches_item: bool = False,
    ) -> None:
        super().__init__(source)
        #: PAR-353 (Inventory Management): "for each Aura and Equipment you control, you may attach **it** to a creature you
        #: control" -- under a `for_each` the item handed in as ``targets`` is what gets attached (RULE 301.5c / 303.4); the
        #: pick is its host, drawn only from the creatures it can legally attach to (`_attachment_legal`), so an item with no
        #: legal host asks nothing. Use with ``action="attach_source"``.
        self.attaches_item = bool(attaches_item)
        #: PAR-298 (RULE 706): "choose a creature at random, then destroy the rest" (Last One Standing): the engine's RNG
        #: makes the pick, nobody is asked; ``rest_destination`` still sees the whole candidate pool.
        self.random_pick = bool(random_pick)
        #: RULE 608.2h + 603.12 (MEC-171): record each pick as last-known information on the source, for the reflexive
        #: "When you do, ... that creature's power / the tapped creature's power" that follows (`cost_referents`).
        self.record_referent = bool(record_referent)
        self.requires_source_permanent = requires_source_permanent
        #: PAR-298: "choose up to two creatures, then destroy the rest" (Mount Doom, Selfless Glyphweaver): what happens
        #: to the candidates that were not picked (`RulesEngine._handle_rest_inspected`, e.g. ``"destroy"``).
        self.rest_destination = rest_destination
        #: "return exactly N … or else" (Bull Elephant's "sacrifice it unless you return two Forests"): the controller
        #: either commits to the whole ``count`` or does none of it; fewer than ``count`` candidates is the same as
        #: declining, and ``else_effects`` follows. See `_request_choose_objects`.
        self.all_or_nothing = bool(all_or_nothing)
        #: The object ``permanent_filter``'s relative keys (``power_vs_reference``) compare against, as an
        #: `effect_conditions.EFFECT_SUBJECTS` name -- Kamiz's "another attacking creature with lesser power" than the
        #: creature the earlier clause targeted (``previous_subject``). ``None`` keeps this effect's own source. That
        #: referent is also never a candidate ("another").
        self.reference = reference
        #: "choose a nonlegendary creature **that saddled it this turn**" (Calamity, Galloping Inferno): the pool is
        #: the creatures tapped to pay this source's "Saddle N" during the current turn (RULE 702.171).
        self.saddlers_only = bool(saddlers_only)
        # RULE 115: only an explicitly targeted chooser announces a player target.
        self.target_spec = TargetSpec(kind=target_kind) if target_kind else None
        #: An `effect_amounts` operand measured as this resolves, replacing ``count`` — "untap up to X lands, where X
        #: is the greatest power among those creatures" (Shriekwood Devourer).
        self.count_amount = count_amount
        #: Serialized specs applied when nothing gets picked — an empty candidate pool included ("return a
        #: creature you control to its owner's hand, **then** destroy all creatures" with no creature to
        #: return, Time Wipe): `then` is skipped in that case, so the unconditional tail rides both.
        self.else_effects = else_effects
        self.card_types_any = card_types_any
        self.permanent_filter = permanent_filter
        self.then_that_many = then_that_many
        self.distinct_card_types = distinct_card_types
        #: One card per slot (`RulesEngine._pick_labels`): each slot an object-filter ``{"filter": ...}`` dict here.
        self.pick_slots = [dict(slot) for slot in (pick_slots or [])] or None
        self.minimum_card_types = minimum_card_types
        self.pool_zone = pool_zone
        self.pool_zones = list(pool_zones) if pool_zones else None
        self.mana_value_less_than_trigger = bool(mana_value_less_than_trigger)
        self.pool_player_selector = pool_player_selector
        self.action = action
        self.what = what
        self.count = count
        self.optional = optional
        self.exclude_self = exclude_self
        self.prompt = prompt
        self.then = then
        self.then_if_commander = then_if_commander
        self.player_selector = player_selector
        #: "…tap another untapped creature you control." (Gravelgill
        #: Scoundrel/Tidal Terror, PAR-79 seventh increment) — narrows the
        #: candidate pool to permanents that are currently untapped, the
        #: same qualifier a RULE 115 target's `creature_filter={"tapped":
        #: False}` would apply, but this chooser has no such filter param
        #: of its own since no prior card needed one.
        self.require_untapped = require_untapped

    def _saddled_this_turn(self, context: GameContext, obj: Any) -> bool:
        """Whether ``obj`` was tapped to pay this source's Saddle cost during the current turn."""
        turn, ids = getattr(self.source, "saddled_by", (None, []))
        expected = self.source.saddled_by_incarnations.get(obj.instance_id, obj.zone_incarnation)
        return (turn == context.state.internal_turn.number and obj.instance_id in ids
                and obj.zone_incarnation == expected)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.requires_source_permanent:
            visit = context.resolving_source_incarnation
            if (self.source not in context.state.permanents()
                    or (visit is not None and visit != self.source.zone_incarnation)):
                return  # RULE 610.3b: the duration has already ended.
        pooled = self.pool_candidates(context, targets)
        if pooled is None:
            return
        player, candidates = pooled
        choice_source = self.source
        if self.attaches_item:
            item = targets[0] if targets else None
            if item is None or item.zone != Zone.BATTLEFIELD:
                return
            candidates = [c for c in candidates if context.engine._attachment_legal(item, c, False)]
            choice_source = item
        count = len(candidates) if self.count == "all" else self.count
        if self.count_amount is not None:
            from .. import effect_amounts  # function-scoped: effect_amounts imports this package

            count = effect_amounts.amount_of(self.count_amount, context, self.source, targets)
        pool_ids = [c.instance_id for c in candidates]
        if self.random_pick:
            # RULE 706: a random pick is drawn here, so the forced path below takes it without a prompt.
            remaining, picked = list(candidates), []
            while remaining and len(picked) < count:
                picked.append(remaining.pop(context.engine.random_int(len(remaining))))
            candidates = picked
        context.choose_objects(
            player, candidates, self.action, count=count,
            optional=self.optional and not self.random_pick, prompt=self.prompt, source=choice_source,
            then_specs=self.then, then_specs_if_commander=self.then_if_commander,
            else_specs=self.else_effects, then_that_many=self.then_that_many,
            distinct_card_types=self.distinct_card_types, pick_slots=self.pick_slots,
            minimum_card_types=self.minimum_card_types, all_or_nothing=self.all_or_nothing,
            record_referent=self.record_referent,
            rest_ids=pool_ids if self.rest_destination else None,
            rest_destination=self.rest_destination,
        )

    def _defending_chooser(self, context: GameContext) -> Optional[Any]:
        """The attacked player a combat trigger's event names, else the player the source (or its host) attacks."""
        return _combat_defending_player(context) or _defending_player_of(self.source, context)

    def pool_candidates(
        self, context: GameContext, targets: Optional[list[Any]] = None,
    ) -> Optional[tuple[Any, list[Any]]]:
        """The chooser and the objects they may pick from, or ``None`` when there is no chooser. Also what an
        "if you do" wrapper asks to learn whether this instruction can be performed in full."""
        from .. import combat

        from ..rules_engine import _matches_permanent_type

        if self.player_selector == "target":
            player = targets[0] if targets else None
        elif self.player_selector == "active_player":
            player = context.state.active_player
        elif self.player_selector == "defending_player":
            # PAR-317, RULE 506.2 / 508.1b: "defending player chooses / sacrifices / exiles ..." -- the player the source
            # attacks makes the pick (not its controller), from their own objects. No defender (RULE 506.2: nobody to
            # defend, or the source is not attacking) means no chooser, so nothing happens.
            player = self._defending_chooser(context)
        else:
            player = _controller_of(self.source, context)
        if player is None:
            return None
        pool_player = player
        if self.pool_player_selector == "defending_player":
            event = context.trigger_event or {}
            defender_id = event.get("defending_player_id")
            pool_player = (context.state.player_by_id(defender_id) if defender_id is not None
                           else _defending_player_of(self.source, context))
        elif self.pool_player_selector == "all":
            if self.pool_zone != "battlefield":
                raise ValueError("All-controller choice pools require the battlefield")
        elif self.pool_player_selector != "chooser":
            raise ValueError(f"Unknown choice pool player: {self.pool_player_selector}")
        if self.pool_zones is not None:
            if any(zone not in {"hand", "command", "graveyard", "exile", "battlefield"} for zone in self.pool_zones):
                raise ValueError("Unsupported choice pool zone")
            # PAR-353 (Stinging Study): "a commander you own on the battlefield or in the command zone" -- the battlefield
            # part is every permanent the chooser OWNS, whoever controls it now (it is not the controller's own zone list).
            pool = [obj for zone in self.pool_zones
                    for obj in ((context.state.permanents() if zone == "battlefield"
                                 else getattr(pool_player, zone)) if pool_player else [])
                    if obj.owner_id == player.id]
        elif self.pool_zone == "battlefield":
            pool = (list(context.state.permanents()) if self.pool_player_selector == "all"
                    else context.state.permanents_controlled_by(pool_player.id) if pool_player else [])
        elif self.pool_zone in {"graveyard", "hand"}:
            pool = getattr(pool_player, self.pool_zone) if pool_player else []
        elif self.pool_zone == "exiled_this_way":
            # RULE 608.2c / 406: "exile the top seven cards of that player's library, then put a creature card from among
            # them onto the battlefield" (Lord of the Void) -- only the cards this resolution's exile just moved there.
            # RULE 400.7: the exact zone visit the exile made (`latest_exiled_visits`), so a card that already moved on is gone.
            pool = [obj for obj, visit in (getattr(context, "latest_exiled_visits", None) or [])
                    if obj.zone == Zone.EXILE and obj.zone_incarnation == visit]
        elif self.pool_zone == "batch_members":
            # RULE 603.2c: "a token that's a copy of one of them" (Twilight Diviner) -- only the objects of the firing
            # batch that matched its head, still on the battlefield, whoever controls them.
            found = (context.state.find_object(i) for i in (context.trigger_event or {}).get("matching_ids") or [])
            pool = [obj for obj in found if obj is not None and obj.zone == Zone.BATTLEFIELD]
        elif self.pool_zone == "milled":
            # RULE 701.17: only this mill instruction's cards, not a fresh scan of the player's graveyard.
            # RULE 701.17c: a card a graveyard replacement exiled is still a milled card in that exile visit.
            pool = [obj for obj in (getattr(context, "milled_objects", None) or [])
                    if obj.zone == Zone.GRAVEYARD
                    or (obj.zone == Zone.EXILE and obj.milled_exile_incarnation == obj.zone_incarnation)]
        else:
            raise ValueError(f"Unknown choice pool zone: {self.pool_zone}")
        referent = None
        if self.reference:
            from .. import effect_conditions  # function-scoped: effect_conditions imports this package

            referent = effect_conditions.subject_of(self.reference, context, self.source, targets)
            if referent is None:
                return player, []
        reference = referent if referent is not None else self.source
        candidates = [
            obj
            for obj in pool
            if _matches_permanent_type(obj, self.what)
            and combat.matches_object_filter(obj, self.permanent_filter, reference=reference, state=context.state)
            and obj is not referent
            and (self.card_types_any is None or set(self.card_types_any) & obj.type_words)
            and (not self.mana_value_less_than_trigger
                 or obj.mana_value < (context.trigger_event or {}).get("mana_value", 0))
            and not (self.action == "sacrifice" and obj.cant_be_sacrificed_this_turn)
            and not (self.exclude_self and obj is self.source)
            and not (self.require_untapped and obj.tapped)
            and (not self.saddlers_only or self._saddled_this_turn(context, obj))
        ]
        return player, candidates


class DisorientingChoiceEffect(GameEffect):
    """Announced targets, optional controller exile, then count remaining permanents."""

    def __init__(self, stage="targets", chosen_ids=None, pending_ids=None, chosen_incarnations=None,
                 source=None):
        super().__init__(source)
        self.stage = stage
        self.chosen_ids = list(chosen_ids or [])
        self.pending_ids = list(pending_ids) if pending_ids is not None else None
        self.chosen_incarnations = dict(chosen_incarnations or {})
        if stage == "targets":
            self.target_spec = TargetSpec(kind="artifact_or_enchantment_that_player_controls",
                                          optional=True, per_player="any_opponents")

    def _next(self, context: "GameContext", **params: Any) -> None:
        context.engine._apply_effect_specs(
            [{"type": "disorienting_choice", "params": params}], self.source,
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        state = context.state
        if self.stage == "targets":
            chosen = [obj for obj in targets or [] if obj is not None]
            self._next(context, stage="exile", chosen_ids=[obj.instance_id for obj in chosen],
                       chosen_incarnations={str(obj.instance_id): obj.zone_incarnation for obj in chosen})
            return
        if self.stage == "exile":
            pending = list(self.chosen_ids) if self.pending_ids is None else list(self.pending_ids)
            while pending:
                permanent = state.find_object(pending.pop(0))
                if (permanent is None or permanent.zone != Zone.BATTLEFIELD
                        or permanent.zone_incarnation != self.chosen_incarnations.get(str(permanent.instance_id))):
                    continue
                rest = {"stage": "exile", "chosen_ids": list(self.chosen_ids), "pending_ids": list(pending),
                        "chosen_incarnations": self.chosen_incarnations}
                owner = state.player_by_id(permanent.controller_id)
                context.choose_objects(
                    owner, [permanent], "exile", count=1, optional=True, source=self.source,
                    then_specs=[{"type": "disorienting_choice", "params": rest}],
                    else_specs=[{"type": "disorienting_choice", "params": rest}],
                    prompt=f"{permanent.name} ins Exil schicken?",
                )
                return
            self._next(context, stage="search", chosen_ids=list(self.chosen_ids),
                       chosen_incarnations=self.chosen_incarnations)
            return
        remaining_count = sum(
            1 for iid in self.chosen_ids
            if (o := state.find_object(iid)) is not None and o.zone == Zone.BATTLEFIELD
            and o.zone_incarnation == self.chosen_incarnations.get(str(iid))
        )
        if remaining_count:
            context.engine._apply_effect_specs([{"type": "search", "params": {
                "criteria": {"type": "land"}, "destination": "battlefield_tapped", "count": remaining_count,
            }}], self.source)


class ChooseNumberThenEffect(GameEffect):
    """"Choose a number between 0 and 10. `<effect>` … the chosen number" (Expel the Interlopers) — a resolution-time
    pending choice (`RulesEngine._request_number_choice`) whose answer binds the ``"x"`` sentinel of ``effects`` (the
    serialized body, `_substitute_x_specs`) before they run. Options are the whole range so the board shows buttons."""

    def __init__(self, minimum: int = 0, maximum: int = 10, effects: Optional[list[dict[str, Any]]] = None,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.minimum = int(minimum)
        self.maximum = int(maximum)
        #: The serialized body — deliberately not named ``effects`` (composite nodes' own attribute, which the stack
        #: resolver walks for targets).
        self.then_specs = [dict(spec) for spec in (effects or [])]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine._request_number_choice(player, self.minimum, self.maximum, self.then_specs, self.source)


class SlaughterTheStrongEffect(GameEffect):
    """"Each player chooses any number of creatures they control with total power ``budget`` or less, then sacrifices
    all other creatures they control." (Slaughter the Strong, RULE 101.4)

    Players choose in turn order (APNAP), one `pending_choice` at a time — an optional multi-pick over their own
    creatures whose summed power may not pass the budget (`_request_choose_objects`'s ``total_power_budget``); the
    remainder rides as serialized data on the choice (`DisorientingChoiceEffect`'s idiom). Only once every player has
    chosen are all the unchosen creatures sacrificed together (RULE 608.2e)."""

    def __init__(self, budget: int = 4, stage: str = "choose", player_ids=None, kept_ids=None,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.budget = int(budget)
        self.stage = stage
        self.player_ids = player_ids
        self.kept_ids: list[Any] = []
        for item in kept_ids or []:
            self.kept_ids.extend(item if isinstance(item, list) else [item])

    def _continue(self, context: "GameContext", **params: Any) -> None:
        context.engine._apply_effect_specs(
            [{"type": "slaughter_the_strong", "params": {"budget": self.budget, **params}}], self.source,
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        state = context.state
        if self.stage == "choose":
            remaining = self.player_ids
            if remaining is None:
                remaining = [p.id for p in state.living_players_apnap()]
            if not remaining:
                self._continue(context, stage="sacrifice", kept_ids=list(self.kept_ids))
                return
            player = state.player_by_id(remaining[0])
            mine = [o for o in state.permanents_controlled_by(player.id) if o.is_creature]
            declined = {"stage": "choose", "player_ids": remaining[1:], "kept_ids": list(self.kept_ids)}
            if not mine:
                self._continue(context, **declined)
                return
            picked = {**declined, "kept_ids": self.kept_ids + [{"kind": "chosen_instance_ids"}]}
            context.engine._request_choose_objects(
                player, mine, "select_referent", count=len(mine), optional=True, source=self.source,
                prompt=f"Kreaturen behalten (Gesamtstärke höchstens {self.budget})",
                total_power_budget=self.budget,
                then_specs=[{"type": "slaughter_the_strong", "params": {"budget": self.budget, **picked}}],
                else_specs=[{"type": "slaughter_the_strong", "params": {"budget": self.budget, **declined}}],
            )
            return
        kept = set(self.kept_ids)
        doomed = [o for o in list(state.permanents()) if o.is_creature and o.instance_id not in kept]
        with state.simultaneous():
            for obj in doomed:
                context.engine.note_sacrificed(self.source, obj)
                context.engine.put_into_graveyard(obj)


#: `ChoosePlayerObjectsEffect.action` values whose pool is the source controller's opponents' permanents, whoever chooses.
NOT_YOURS_ACTIONS = ("destroy_not_yours", "exile_not_yours")


class ChoosePlayerObjectsEffect(GameEffect):
    """Players choose a hand card or sacrificable permanent, then act together.

    Selections and remaining players are serialized through choose_objects;
    no zone moves happen until every player has chosen (RULE 608.2e).
    A measured tail counts only cards that actually reach the graveyard.
    """

    def __init__(self, player_ids=None, chosen_ids=None, then_that_many=None, source=None,
                 player_scope="you_and_defending", action="discard_or_sacrifice", optional=False,
                 card_types_any=None, declined_ids=None, else_effects=None, permanent_filter=None,
                 else_simultaneous=False, start_with_next_opponent=False, keep_types=None, keep_state=None,
                 keep_count=None, keep_up_to=False, rest_action="sacrifice", victim_filter=None,
                 act_on_chosen=False, sacrifice_what=None, sacrifice_count=1, sacrifice_fraction=None):
        super().__init__(source)
        #: PAR-320: how many permanents each chooser picks -- a fixed ``sacrifice_count`` ("each player sacrifices X
        #: lands") or ``sacrifice_fraction`` (``{"divisor": 2, "round_up": False}``: "half the creatures they control",
        #: RULE 107.1a rounds down unless the card says up), counted over that chooser's own eligible pool.
        self.sacrifice_count = sacrifice_count if isinstance(sacrifice_count, int) and sacrifice_count > 0 else 1
        self.sacrifice_fraction = dict(sacrifice_fraction) if isinstance(sacrifice_fraction, dict) else None
        #: PAR-319: a `_matches_permanent_type` word narrowing the sacrificable pool beside ``permanent_filter`` -- the
        #: mass edict "each player sacrifices a nontoken creature of their choice" (`SacrificeEffect`) reads it.
        self.sacrifice_what = sacrifice_what
        #: MEC-127 "chooses N <permanents> they control, then sacrifices/destroys the rest": one pick of ``keep_count``
        #: (``keep_up_to`` for "up to N") from the pool instead of one pick per ``keep_types`` category.
        self.keep_count = keep_count  # validated in `_choose_keepers`, which fails closed on a non-positive/non-int value
        self.keep_up_to = bool(keep_up_to)
        #: What happens to the permanents that were not chosen: ``sacrifice`` / ``destroy`` / ``return_to_hand``.
        self.rest_action = rest_action
        #: Which permanents the "rest" covers when wider than the pool one chooses from (Urza's Sylex chooses lands but
        #: destroys every other permanent); ``None`` means the same filter as the pool.
        self.victim_filter = victim_filter
        #: Planar Overlay: the chosen permanents (not the rest) are the ones acted on.
        self.act_on_chosen = bool(act_on_chosen)
        #: "Starting with the next opponent in turn order, each player chooses …" (Sadistic Shell Game) — the seat after the
        #: controller chooses first and the controller last, instead of the usual APNAP order from the active player.
        self.start_with_next_opponent = bool(start_with_next_opponent)
        self.keep_types = (list(keep_types) if isinstance(keep_types, (list, tuple)) else []
                           ) if keep_types is not None else None
        self.keep_state = keep_state
        self.player_ids = player_ids
        self.chosen_ids = []
        for item in chosen_ids or []:
            self.chosen_ids.extend(item if isinstance(item, list) else [item])
        self.then_that_many = then_that_many
        self.player_scope = player_scope
        self.action = action
        self.optional = optional
        self.card_types_any = card_types_any
        self.permanent_filter = permanent_filter
        self.else_simultaneous = else_simultaneous
        self.declined_ids = list(declined_ids or [])
        self.else_effects = list(else_effects or [])

    def apply(self, context, targets=None):
        from .. import combat
        from ..rules.damage_death_mixin import _matches_permanent_type  # function-scoped: rules<->effects cycle

        controller = _controller_of(self.source, context)
        if controller is None:
            return
        if self.keep_types is not None or self.keep_count is not None:
            self._choose_keepers(context, controller.id)
            return
        if self.player_ids is None:
            defender = _defending_player_of(self.source, context)
            wanted = {controller.id, getattr(defender, "id", None)}
            seats = context.state.living_players_apnap()
            if self.start_with_next_opponent:
                # Rotate so the controller is last: the next living seat after them is first.
                index = next((i for i, p in enumerate(seats) if p.id == controller.id), None)
                if index is not None:
                    seats = seats[index + 1:] + seats[:index + 1]
            remaining = [p.id for p in seats
                         if (self.player_scope == "each_player" or
                             (p.id != controller.id if self.player_scope == "each_opponent" else p.id in wanted))]
        else:
            remaining = list(self.player_ids)
        if remaining:
            player = context.state.player_by_id(remaining[0])
            if self.action in NOT_YOURS_ACTIONS:
                # "…each player may choose an artifact or enchantment **you don't control**." (Druid of
                # Purification) — the pool is the source controller's opponents' permanents for every chooser.
                # ``permanent_filter`` narrows it ("with mana value 3 or greater", The Legend of Yangchen).
                candidates = [
                    o for o in context.state.battlefield
                    if o.controller_id != controller.id
                    and (self.card_types_any is None or set(self.card_types_any) & o.type_words)
                    and combat.matches_object_filter(o, self.permanent_filter, reference=self.source, state=context.state)
                ]
            else:
                candidates = (list(player.hand) if self.action == "discard_or_sacrifice" else []) + [
                    o for o in context.state.permanents_controlled_by(player.id)
                    if not o.cant_be_sacrificed_this_turn
                    and (self.sacrifice_what is None or _matches_permanent_type(o, self.sacrifice_what))
                    and (self.card_types_any is None or set(self.card_types_any) & o.type_words)
                    and combat.matches_object_filter(o, self.permanent_filter, reference=self.source, state=context.state)]
            params = {"player_ids": remaining[1:], "chosen_ids": list(self.chosen_ids),
                      "then_that_many": self.then_that_many, "player_scope": self.player_scope,
                      "action": self.action, "optional": self.optional, "card_types_any": self.card_types_any,
                      "declined_ids": self.declined_ids, "else_effects": self.else_effects,
                      "permanent_filter": self.permanent_filter, "else_simultaneous": self.else_simultaneous,
                      "start_with_next_opponent": self.start_with_next_opponent,
                      "sacrifice_what": self.sacrifice_what, "sacrifice_count": self.sacrifice_count,
                      "sacrifice_fraction": self.sacrifice_fraction}
            pick_count = self.sacrifice_count
            if self.sacrifice_fraction is not None:
                from ..effect_amounts import pool_fraction  # function-scoped: effects<->amounts cycle

                # Count all matching controlled permanents, even ones that cannot be sacrificed.
                population = sum(
                    (self.sacrifice_what is None or _matches_permanent_type(o, self.sacrifice_what))
                    and combat.matches_object_filter(o, self.permanent_filter, reference=self.source, state=context.state)
                    for o in context.state.permanents_controlled_by(player.id))
                pick_count = pool_fraction(population, int(self.sacrifice_fraction.get("divisor", 2)),
                                           bool(self.sacrifice_fraction.get("round_up")))
            declined = {"type": "choose_player_objects", "params": {
                **params, "declined_ids": self.declined_ids + [player.id],
            }}
            if not candidates or pick_count <= 0:
                context.engine._apply_effect_specs([declined], self.source)
                return
            continuation = {"type": "choose_player_objects", "params": {
                **params, "chosen_ids": self.chosen_ids + [{"kind": "chosen_instance_ids"}],
            }}
            context.choose_objects(player, candidates, "select_referent", count=min(pick_count, len(candidates)),
                                   source=self.source, then_specs=[continuation], optional=self.optional,
                                   else_specs=[declined],
                                   prompt="Handkarte abwerfen oder Permanent opfern" if self.action == "discard_or_sacrifice"
                                   else "Permanent zum Exilieren wählen" if self.action == "exile_not_yours"
                                   else "Artefakt oder Verzauberung zum Zerstören wählen"
                                   if self.action == "destroy_not_yours" else "Permanent zum Opfern wählen")
            return
        moved = []
        if self.action in NOT_YOURS_ACTIONS:
            # RULE 608.2e: every chooser has chosen — "destroy / exile each permanent chosen this way" at once (a
            # permanent two players picked is destroyed or exiled once).
            with context.state.simultaneous():
                for iid in dict.fromkeys(self.chosen_ids):
                    obj = context.state.find_object(iid)
                    if obj is not None and obj.zone == Zone.BATTLEFIELD:
                        (context.exile if self.action == "exile_not_yours" else context.destroy)(obj)
            return
        with context.state.simultaneous():
            for iid in self.chosen_ids:
                obj = context.state.find_object(iid)
                if obj is None:
                    continue
                if obj.zone == Zone.HAND:
                    context.discard_specific(obj, cause=self.source)
                elif obj.zone == Zone.BATTLEFIELD and not obj.cant_be_sacrificed_this_turn:
                    if self.action == "sacrifice":
                        context.engine.note_sacrificed(self.source, obj)  # RULE 608.2h, as the chooser's own sacrifice does
                    context.engine.put_into_graveyard(obj)
                else:
                    continue
                if obj.zone == Zone.GRAVEYARD and not obj.is_token:
                    moved.append(obj)
        if self.then_that_many:
            from ..rules.misc_mixin import _substitute_x_specs
            card_type = self.then_that_many.get("card_type")
            count = sum(not card_type or card_type in obj.type_words for obj in moved)
            context.engine._apply_effect_specs(
                _substitute_x_specs(self.then_that_many.get("effects", []), count), self.source,
            )
        def apply_declined_effects():
            for player_id in self.declined_ids:
                def bind_decliner(value):
                    if isinstance(value, dict):
                        if value == {"kind": "choosing_player_id"}:
                            return player_id
                        return {key: bind_decliner(item) for key, item in value.items()}
                    if isinstance(value, list):
                        return [bind_decliner(item) for item in value]
                    return value
                context.engine._apply_effect_specs(bind_decliner(self.else_effects), self.source)

        if self.else_simultaneous:
            with context.state.simultaneous():
                apply_declined_effects()
        else:
            apply_declined_effects()


    KEEP_REST_ACTIONS = ("sacrifice", "destroy", "return_to_hand")

    def _keep_params(self, keep_state):
        return {"action": self.action, "keep_types": self.keep_types, "keep_state": keep_state,
                "player_scope": self.player_scope, "permanent_filter": self.permanent_filter,
                "keep_count": self.keep_count, "keep_up_to": self.keep_up_to, "rest_action": self.rest_action,
                "victim_filter": self.victim_filter, "act_on_chosen": self.act_on_chosen,
                "player_ids": self.player_ids}

    def _choose_keepers(self, context, controller_id):
        from copy import deepcopy
        from .. import combat, continuous, effect_conditions

        allowed = {*PERMANENT_CARD_TYPES,  # RULE 110.4
                   *continuous._BASIC_LAND_TYPES}  # RULE 305.6: land-type keepers match by subtype
        counted = self.keep_count is not None
        if (self.action != "sacrifice_rest" or self.rest_action not in self.KEEP_REST_ACTIONS
                or counted == bool(self.keep_types)
                or (counted and (not isinstance(self.keep_count, int) or isinstance(self.keep_count, bool)
                                 or self.keep_count < 1))
                or (self.keep_types and (
                    any(not isinstance(kind, str) or kind not in allowed for kind in self.keep_types)
                    or len(set(self.keep_types)) != len(self.keep_types)))):
            return  # fail closed: an unknown keeper category cannot sacrifice a board.
        # A counted keep is one pick over the whole pool (category ``None``); a per-type keep is one pick per category.
        kinds = [None] if counted else self.keep_types
        frame = deepcopy(self.keep_state)
        if frame is None:
            defender = _defending_player_of(self.source, context)
            wanted = {controller_id, getattr(defender, "id", None)}
            players = [p for p in context.state.living_players_apnap()
                       if self.player_scope == "each_player" or
                       (p.id != controller_id if self.player_scope == "each_opponent" else p.id in wanted)]
            if self.player_ids is not None:
                wanted = set(self.player_ids)
                players = [p for p in players if p.id in wanted]
            filt = effect_conditions.pin_source_reference(
                self.permanent_filter, self.source, context.resolving_source_incarnation,
            )
            frame = {"players": [p.id for p in players], "pools": {}, "kept": {},
                     "player_index": 0, "type_index": 0, "filter": filt}
            for player in players:
                frame["pools"][player.id] = [[o.instance_id, o.zone_incarnation]
                    for o in context.state.permanents_controlled_by(player.id)
                    if combat.matches_object_filter(o, filt, reference=self.source, state=context.state)]
                frame["kept"][player.id] = []
        if "picked" in frame:
            frame["kept"][frame.pop("picked_for")].extend(frame.pop("picked"))

        def current_objects(pid):
            return [obj for iid, visit in frame["pools"][pid]
                    if (obj := context.state.find_object(iid)) is not None
                    and obj.zone == Zone.BATTLEFIELD and obj.zone_incarnation == visit
                    and obj.controller_id == pid]

        while frame["player_index"] < len(frame["players"]):
            pid = frame["players"][frame["player_index"]]
            if frame["type_index"] >= len(kinds):
                frame["player_index"] += 1
                frame["type_index"] = 0
                continue
            kind = kinds[frame["type_index"]]
            if kind is None:
                candidates = current_objects(pid)
            elif kind in continuous._BASIC_LAND_TYPES:
                candidates = [obj for obj in current_objects(pid) if continuous.has_subtype(obj, kind)]
            else:
                candidates = [obj for obj in current_objects(pid) if kind in continuous.card_types_of(obj)]
            frame["type_index"] += 1
            if not candidates:
                continue  # RULE 609.3: choose each available type, even if others are absent.
            keep_n = self.keep_count if counted else 1
            if len(candidates) <= keep_n and not (counted and self.keep_up_to):
                # Nothing to decide: every candidate is chosen ("chooses three" with only two available chooses both).
                frame["kept"][pid].extend([obj.instance_id, obj.zone_incarnation] for obj in candidates)
                continue
            # No object moves during selection. A multitype permanent may
            # fill more than one category (RULE 608.2e).
            frame["picked_for"] = pid
            frame["picked"] = {"kind": "chosen_object_visits"}
            continuation = {"type": "choose_player_objects", "params": self._keep_params(frame)}
            no_pick = deepcopy(frame)
            no_pick.pop("picked")
            no_pick.pop("picked_for")
            skipped = {"type": "choose_player_objects", "params": self._keep_params(no_pick)}
            context.choose_objects(context.state.player_by_id(pid), candidates, "select_referent", count=keep_n,
                                   source=self.source, then_specs=[continuation], else_specs=[skipped],
                                   optional=counted and self.keep_up_to,
                                   prompt=self._keep_prompt(keep_n, counted, kind))
            return
        # RULE 608.2e: every player chooses before anyone acts. Act only
        # on original visits outside the union of that player's keepers
        # (or, for Planar Overlay, on the keepers themselves).
        victims = []
        # RULE 701.8: "Destroy all other permanents" is not limited to the players who chose (each-opponent scope still
        # destroys the controller's permanents); only the choosers have keepers, everyone else keeps nothing.
        victim_pids = frame["players"]
        vfilt = None
        if self.victim_filter is not None and not self.act_on_chosen:
            # Player-independent, so pinned once for every victim player.
            vfilt = effect_conditions.pin_source_reference(
                self.victim_filter, self.source, context.resolving_source_incarnation)
            victim_pids = [p.id for p in context.state.living_players_apnap()]
        for pid in victim_pids:
            kept = {tuple(visit) for visit in frame["kept"].get(pid, [])}
            if self.act_on_chosen:
                victims.extend(obj for obj in current_objects(pid) if (obj.instance_id, obj.zone_incarnation) in kept)
                continue
            if self.victim_filter is None:
                rest = current_objects(pid)
            else:
                # The removal can reach beyond the pool one chose from (Urza's Sylex: choose lands, destroy all
                # other permanents).
                rest = [o for o in context.state.permanents_controlled_by(pid)
                        if combat.matches_object_filter(o, vfilt, reference=self.source, state=context.state)]
            victims.extend(obj for obj in rest if (obj.instance_id, obj.zone_incarnation) not in kept)
        if self.rest_action == "sacrifice":
            context.engine._sacrifice_simultaneously(victims)  # filters "can't be sacrificed" itself
        elif self.rest_action == "destroy":
            # RULE 701.8 / 608.2e: one simultaneous destruction, so each dying permanent sees the others (603.10a).
            context.engine._remove_simultaneously(victims, context.destroy)
        else:
            context.engine._remove_simultaneously(victims, context.return_to_hand)

    #: Prompt suffix per ``rest_action`` when ``act_on_chosen`` is set: the chosen permanents are the ones acted on, so
    #: the generic "behalten" (keep) prompt would mislead (Planar Overlay returns the chosen lands to hand).
    ACT_ON_CHOSEN_PHRASES = {"sacrifice": "opfern", "destroy": "zerstören", "return_to_hand": "zurück auf die Hand"}

    def _keep_prompt(self, keep_n, counted, kind):
        """Selection prompt: "behalten" for keepers, an act-specific phrase when the chosen ones are acted on."""
        label = f"{keep_n} Permanents" if counted else kind.capitalize()
        if self.act_on_chosen and self.rest_action in self.ACT_ON_CHOSEN_PHRASES:
            return f"{label} {self.ACT_ON_CHOSEN_PHRASES[self.rest_action]}"
        return f"{label} behalten"


#: RULE 701.50f: the spec `ConniveEffect` runs after the chosen discard (`ConnivedEventEffect`).
_CONNIVED_EVENT_SPEC = {"type": "connived_event", "params": {}}


class ConniveEffect(GameEffect):
    """"`<permanent>` connives[ N]." (RULE 701.47/701.50, MEC-43 — Ledger
    Shredder; PAR-29): its controller draws a card, then discards a card; if
    a nonland card was discarded this way, put a +1/+1 counter on it.

    The draw is plain `context.draw`; the discard is the general
    interactive hand-card chooser (`RulesEngine._request_choose_objects`,
    ``action="discard"`` — already `_apply_chosen_object`'s own primitive
    for a *chosen* discard, called directly here rather than through
    `ChooseObjectsEffect`, whose own candidate gathering is battlefield-
    permanents-only and so can't reach hand cards), widened with a new
    ``connive`` flag so `_apply_chosen_object` can inspect the picked
    card's own `is_land` after the fact and place the counter — the
    "if you did X" conditional depends on *what* was picked, not just
    *whether* something was, which the existing ``then_specs_if_commander``
    boolean-tracking idiom doesn't cover.

    Same three subject shapes as `GoadEffect`/`ExploreEffect`: bare self
    (``target_kind=None``, not a pronoun — "~ connives"/"it connives" off
    ``self.source``, including a triggered ability whose own subject was
    dynamically retargeted onto e.g. the attached permanent), a `TargetSpec`
    ("target creature [you control] connives"), and ``previous_subject``
    ("that creature connives", `GameContext.previous_targets`).

    ``times``/``times_from_count_selector``/``times_from_trigger_event`` are
    RULE 701.50d's "connives N"/"connives X": the controller draws N cards,
    discards N cards (**one** N-card choice, not N separate 1-and-1
    cycles — `_request_choose_objects`'s own ``count=N`` already offers that
    as N sequential picks, same as any other multi-pick chooser), then a
    counter goes on the conniving permanent for each nonland card among
    those N discards (unbounded — RULE 701.50d, unlike 701.50a's implicit
    cap of one). ``times_from_trigger_event`` reads the firing event's own
    field (`GameContext.trigger_event`, the `DealDamageEffect.
    amount_from_trigger_event` idiom — "the amount of damage it dealt to
    that player", Mask of the Schemer); ``times_from_count_selector`` reads
    a live board count (`continuous.count_selector`, DEVOTION-derived —
    "the number of attacking creatures"/"creatures that died this turn").
    RULE 701.50e: conniving 0 is a no-op (no draw, no discard, no event).

    Every conniving creature's *own* controller draws/discards for it (RULE
    701.47), not necessarily this effect's controller — so with 2+ subjects
    (a `TargetSpec` naming several, e.g. "each of X target creatures you
    control connive") each is processed one at a time via
    `GameState.deferred_effects`, the same RULE 608.2 idiom
    `SacrificeEffect._sacrifice_each_in_order` uses: looping every subject's
    interactive discard synchronously in one `apply()` would silently
    overwrite an earlier subject's still-unanswered prompt with a later
    one's, since the game state holds exactly one `pending_choice` at a
    time.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        previous_subject: bool = False,
        optional: bool = False,
        count: Any = 1,
        count_selector: Optional[str] = None,
        times: Any = 1,
        creature_filter: Optional[dict] = None,
        convoked: bool = False,
    ) -> None:
        super().__init__(source)
        self.previous_subject = bool(previous_subject)
        #: "Each creature that convoked this spell connives" (Lethal Scheme, RULE 702.51c): the subjects are
        #: the original battlefield visits recorded in the source spell's `convoker_visits`.
        self.convoked = bool(convoked)
        #: How many times to connive: a number or an `effect_amounts` operand ("connive X, where X
        #: is the number of …", "that many").
        self.times = times if isinstance(times, dict) else max(1, int(times))
        self.target_spec = (
            TargetSpec(kind=target_kind, optional=optional,
                       count=count if isinstance(count, int) else 1,
                       count_selector=count_selector, creature_filter=creature_filter)
            if target_kind is not None
            else None
        )

    #: A resumed continuation's own remaining-subjects queue (see
    #: `_connive_queue`) — never set by a parsed `EffectSpec` (outside the
    #: whitelisted-param security boundary on purpose: pure runtime state,
    #: constructed only by this class itself), only by this class
    #: re-scheduling its own remainder. The same idiom as
    #: `SacrificeEffect._remaining_players`.
    _remaining_queue: Optional[list["GameObject"]] = None
    #: Carried onto a resumed continuation alongside ``_remaining_queue`` —
    #: every subject in one resolution connives the same N (RULE 701.50c/d
    #: never mixes a per-subject count within a single instruction).
    _resumed_times: int = 1

    def _resolve_times(self, context: GameContext) -> int:
        times = self._measured(self.times, context)
        try:
            return max(0, int(times))
        except (TypeError, ValueError):
            return 0

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self._remaining_queue is not None:
            self._connive_queue(context, self._remaining_queue, self._resumed_times)
            return
        if self.target_spec is not None:
            subjects = list(targets or [])
        elif self.convoked:
            visits = set(self.source.convoker_visits) if self.source is not None else set()
            subjects = [o for o in context.state.permanents() if (o.instance_id, o.zone_incarnation) in visits]
        elif self.previous_subject:
            subjects = [
                obj for obj in context.previous_targets
                if getattr(obj, "instance_id", None) is not None
            ]
        else:
            subjects = [self.source] if self.source is not None else []
        times = self._resolve_times(context)
        if times <= 0:
            # RULE 701.50e: conniving 0 does nothing — no draw, no discard.
            return
        self._connive_queue(context, subjects, times)

    def _connive_queue(
        self, context: GameContext, queue: list["GameObject"], times: int,
    ) -> None:
        state = context.state
        for i, obj in enumerate(queue):
            player = _controller_of(obj, context)
            if player is None:
                continue
            before = getattr(state, "pending_choice", None)
            context.draw(player, times)
            if player.hand:
                # RULE 701.50f: the permanent connives once the discard (and its counters) are done, so the event is
                # the chosen discard's own tail; a pick that never happens (empty hand) fires it below.
                context.engine._request_choose_objects(
                    player, list(player.hand), "discard", count=min(times, len(player.hand)),
                    source=obj, connive=True, then_specs=[_CONNIVED_EVENT_SPEC],
                )
            else:
                ConnivedEventEffect(source=obj).apply(context)
            opened = getattr(state, "pending_choice", None)
            if opened is not None and opened is not before and i + 1 < len(queue):
                remainder = ConniveEffect(source=self.source)
                remainder._remaining_queue = queue[i + 1:]
                remainder._resumed_times = times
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


class RecruitEffect(GameEffect):
    """"Recruit." (RULE 701.70a — Tales of Middle-earth): this effect's
    controller draws a card, then discards a card; if the discarded card was
    a nonland card, they create a 1/1 white Human Soldier creature token.

    Connive's sibling (`ConniveEffect`) — same draw-then-conditional-discard
    shape, different payoff (a token, not a +1/+1 counter on a source), so
    `RulesEngine.recruit` owns it as its own small primitive rather than
    reusing the shared chooser's ``connive`` flag. Bare "you"-subject only —
    every real card says just "recruit."
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine.recruit(player)


class LearnEffect(GameEffect):
    """"Learn." (RULE 701.48a — Strixhaven): this effect's controller may
    discard a card, then draw a card (the "Lesson from outside the game"
    branch is dropped — see `RulesEngine.learn`). Bare "you"-subject only —
    every real card says just "learn.".
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine.learn(player, source=self.source)


class CollectEvidenceEffect(GameEffect):
    """"Collect evidence N." (RULE 701.59a — Murders at Karlov Manor) as a
    *resolving effect* rather than a cost: this effect's controller exiles
    graveyard cards totalling mana value ``amount`` or greater (auto-picked;
    see `RulesEngine.collect_evidence`) and fires
    `EventType.COLLECTED_EVIDENCE`. A no-op if their graveyard can't reach
    the threshold.

    The "you may" that precedes it on every real card is the segmenter's
    outer `_peel_optional` (`AbilitySpec.optional`) — a *non*-peeled "you
    may collect evidence N" whole clause is claimed instead by
    `handlers._collect_evidence_bare` as an interactive `pay_cost_then`.
    """

    def __init__(self, amount: int = 0, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.amount = int(amount)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine._request_collect_evidence(player, self.amount, self.source)


class RecordBendEffect(GameEffect):
    """Mark that this effect's controller performed a bending keyword action
    (RULE 701.6x — ``kind`` in `RulesEngine.BEND_KINDS`) by calling
    `RulesEngine.record_bend` (stamps `GameState.bends_this_turn`, fires
    `EventType.BENT`).

    Not an instruction body of its own — used as the **Firebending** attack
    marker: `effect_binder._kw_firebending` appends it to the firebending
    mana trigger's effects, so "you firebend" is registered the moment that
    trigger resolves (the set has no other "firebend" action). Earthbend,
    the waterbend cost payment and airbend (`ExileEffect.bend_kind`) each
    call `record_bend` from their own primitive directly instead. Kept as a
    registered spec type so any future explicit "you `<bend>`" body has a
    marker to reach.
    """

    def __init__(self, kind: str = "firebend", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.kind = kind

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.engine.record_bend(player, self.kind, source=self.source)


class ForageEffect(GameEffect):
    """"Forage." (RULE 701.61a — Bloomburrow) as a *resolving effect*: this
    effect's controller exiles three cards from their graveyard or
    sacrifices a Food (auto-picked; see `RulesEngine.forage`) and fires
    `EventType.FORAGED`. A no-op if they can do neither.

    The "you may" before it is the segmenter's outer `_peel_optional`
    (`AbilitySpec.optional`); a *non*-peeled "you may forage" whole clause
    is claimed instead by `handlers._forage_bare` as an interactive
    `pay_cost_then`.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine._request_forage(player, self.source)


class VoteEffect(GameEffect):
    """RULE 701.38: "Starting with you, each player votes for one of
    ``options``." An APNAP sweep (`RulesEngine._request_vote`) collects one
    vote per living player, then resolves an outcome:

    * ``majority_specs`` — one serialized effect list per option (same order
      as ``options``); the strict vote leader's list is applied, or
      ``tie_index``'s if no option leads alone (RULE 701.38d, "or the vote
      is tied").
    * ``per_vote_specs`` — ``[{"option": i, "effects": [...], "scale": k}]``:
      each entry's ``count``/``amount`` params are multiplied by ``k`` ×
      option ``i``'s vote total ("… for each `<option>` vote"). MEC-46: an
      entry may instead be ``{"option": i, "per_voter_gain_control": true}``
      (Expropriate's per-money-vote gain-control).
    * ``winner_specs`` (MEC-46) — like ``majority_specs`` but applied for
      *every* option tied for most votes, not only a sole leader ("~ gains
      protection from each color with the most votes or tied for most
      votes" — Council Guardian).

    A bare "you"-subject effect — no target, no pronoun. The vote outcome
    is applied with this effect's own controller as the target ("you").
    """

    def __init__(
        self,
        options: Optional[list[str]] = None,
        majority_specs: Optional[list[list[dict[str, Any]]]] = None,
        tie_index: Optional[int] = None,
        per_vote_specs: Optional[list[dict[str, Any]]] = None,
        winner_specs: Optional[list[Optional[list[dict[str, Any]]]]] = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        card_types: Optional[list[str]] = None,
    ) -> None:
        super().__init__(source)
        #: PAR-298 (RULE 115.1, 608.2b): "Choose target instant or sorcery spell. Each player votes ... if denial gets more
        #: votes, counter the spell" (Split Decision): the vote spell's own target, which the outcome effects act on.
        self.target_spec = TargetSpec(
            kind=target_kind, spell_filter={"card_types": list(card_types)} if card_types else None,
        ) if target_kind else None
        self.options = list(options or [])
        self.majority_specs = majority_specs
        self.tie_index = tie_index
        self.per_vote_specs = per_vote_specs
        self.winner_specs = winner_specs

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or len(self.options) < 2:
            return
        context.engine._request_vote(
            source=self.source,
            controller_id=player.id,
            options=self.options,
            majority_specs=self.majority_specs,
            tie_index=self.tie_index,
            per_vote_specs=self.per_vote_specs,
            winner_specs=self.winner_specs,
            target_ids=[t.instance_id for t in (targets or []) if getattr(t, "instance_id", None) is not None]
            if self.target_spec is not None else None,
        )


class SetForcedVoterEffect(GameEffect):
    """RULE 701.38f (MEC-46): "You choose how each player votes this turn."
    (Illusion of Choice) — a bare "you"-subject effect that marks this
    effect's controller as the answerer of every `vote` / `vote_object`
    choice for the rest of the turn. `RulesEngine._advance_vote` /
    `_advance_object_vote` redirect each ballot's `pending_choice` to this
    player while `GameState.forced_vote_controller_id` is set; it clears at
    cleanup (RULE 514.2, `GameEngine._step_cleanup`) like every other "this
    turn" marker.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.state.forced_vote_controller_id = player.id


class ExpropriateGainControlEffect(GameEffect):
    """MEC-46 (Expropriate): the continuation of "for each money vote,
    choose a permanent owned by the voter and gain control of it".

    Carries the *remaining* voter ids in ``voter_ids`` and re-enters
    `RulesEngine._advance_expropriate_gain_control`, which opens one
    `choose_objects` (``action="gain_control"``) pick for the next voter
    and chains another copy of this effect for the rest — so the whole
    queue lives in serialized `pending_choice` data and survives the undo
    snapshots `GameState` takes.
    """

    def __init__(
        self, voter_ids: Optional[list[str]] = None, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.voter_ids = [str(v) for v in (voter_ids or [])]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None or not self.voter_ids:
            return
        context.engine._advance_expropriate_gain_control(
            self.source, controller.id, list(self.voter_ids)
        )


class ObjectVoteEffect(GameEffect):
    """MEC-46 (RULE 701.38): "Starting with you, each player votes for `<an
    object>`. `<verb>` each `<object>` with the most votes or tied for most
    votes." — the tally-over-objects vote (`RulesEngine.request_object_
    vote`), distinct from `VoteEffect`'s tally-over-named-options.

    ``pool`` picks the candidate set:

    * ``"nonland_permanents_opponents"`` — every nonland permanent this
      effect's controller doesn't control (Council's Judgment).
    * ``"graveyard_cards"`` — cards in this controller's graveyard whose
      type is in ``card_types`` (Custodi Squire — artifact/creature/
      enchantment).

    ``outcome`` is ``"exile"`` or ``"return_to_hand"``.
    """

    def __init__(
        self,
        pool: str = "nonland_permanents_opponents",
        outcome: str = "exile",
        card_types: Optional[list[str]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.pool = pool
        self.outcome = outcome
        self.card_types = [str(t).lower() for t in (card_types or [])]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        if self.pool == "graveyard_cards":
            candidates = [
                o for o in controller.graveyard
                if not self.card_types
                or any(t in o.type_words for t in self.card_types)
            ]
            prompt = "Abstimmung: Karte aus dem Friedhof"
        else:
            candidates = [
                o for o in context.state.permanents()
                if not o.is_land and o.controller_id != controller.id
            ]
            prompt = "Abstimmung: bleibender Nichtland-Permanent"
        if not candidates:
            return
        context.engine._request_object_vote(
            source=self.source,
            controller_id=controller.id,
            candidates=candidates,
            outcome=self.outcome,
            prompt=prompt,
        )


class TimeTravelEffect(GameEffect):
    """RULE 701.56: "Time travel." — a bare "you"-subject keyword action;
    `RulesEngine.time_travel` owns the procedure and its documented
    add-to-Vanishing / remove-from-suspended simplification. "Time travel,
    then time travel." (The Parting of the Ways) is two of these in
    sequence from `parse_effect_body`'s ", then" split.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.engine.time_travel(player)


class FaceVillainousChoiceEffect(GameEffect):
    """RULE 701.55: "`<player>` faces a villainous choice — `<A>`, or
    `<B>`." Each facing player (resolved from ``subject``) chooses one of
    the two options; that option's effects resolve **for that player**
    (`RulesEngine._request_villainous_choice`, an APNAP sweep — the
    `VoteEffect` sweep minus the tally).

    ``subject`` — who faces it:

    * ``"each_opponent"`` — every opponent of this effect's controller.
    * ``"target"`` — a single targeted player (``targets[0]``).
    * ``"trigger_target_player"`` — the player named by the triggering
      event ("Whenever ~ deals combat damage to a player, **that player**
      faces …").

    ``option_a`` / ``option_b`` are serialized `EffectSpec` lists; a
    ``sacrifice``/``discard``/``lose_life`` spec with no selector lands on
    the facing player, a "you …" spec on the controller.
    """

    def __init__(
        self,
        option_a: Optional[list[dict[str, Any]]] = None,
        option_b: Optional[list[dict[str, Any]]] = None,
        subject: str = "each_opponent",
        labels: Optional[list[str]] = None,
        subject_min_life_lost: int = 0,
        capture_previous: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.option_a = list(option_a or [])
        self.option_b = list(option_b or [])
        self.subject = subject
        self.labels = tuple(labels) if labels and len(labels) == 2 else ("A", "B")
        #: "**each opponent who lost N or more life this turn** faces a
        #: villainous choice" (Davros, Dalek Creator) — narrows an
        #: ``"each_opponent"`` sweep to the opponents at/past the threshold
        #: (`GameState.life_lost_this_turn`). 0 = no filter.
        self.subject_min_life_lost = int(subject_min_life_lost)
        #: "…choose an opponent with the most life among your opponents. That
        #: player faces a villainous choice — … or you create a token that's
        #: a copy of **that card**." (The Master, Gallifrey's End) — bake the
        #: RULE 608.2 referent (`context.previous_targets`, the card an
        #: earlier clause of this resolution just exiled) into the choice so
        #: an option body's `copy_permanent` ``referent="previous"`` still
        #: resolves against it once the choice is *answered* — by which point
        #: this resolution's own context is long gone.
        self.capture_previous = bool(capture_previous)
        if subject == "target":
            self.target_spec = TargetSpec(kind="player")
        elif subject == "previous_target_controller":
            #: "Choose up to four target creatures you don't control. For
            #: each of them, **that creature's controller** faces a
            #: villainous choice — …" (MEC-52, Hunted by The Family). The
            #: RULE 115 targets are the *creatures*; each one's controller
            #: is the facing player for its own queued choice, and every
            #: option body acts on that creature (`captured`), not on the
            #: player. "Up to four" ⇒ ``optional`` + ``count=4`` (0..4, per
            #: RULE 115.1a generalized).
            self.target_spec = TargetSpec(
                kind="creature_you_dont_control", optional=True, count=4,
            )
        else:
            self.target_spec = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None or not self.option_a or not self.option_b:
            return
        if self.subject == "previous_target_controller":
            self._face_per_target(context, controller, targets)
            return
        facing: list[Any] = []
        if self.subject == "each_opponent":
            start = context.state.active_player_index
            n = len(context.state.players)
            facing = [
                context.state.players[(start + i) % n]
                for i in range(n)
                if not context.state.players[(start + i) % n].has_lost
                and context.state.players[(start + i) % n].id != controller.id
            ]
        elif self.subject == "target":
            facing = [t for t in (targets or []) if getattr(t, "id", None) is not None]
        elif self.subject == "trigger_target_player":
            ev = context.trigger_event
            pid = (ev or {}).get("player_id") or (ev or {}).get("target_player_id")
            if pid is not None:
                try:
                    facing = [context.state.player_by_id(pid)]
                except (KeyError, ValueError):
                    facing = []
        elif self.subject == "opponent_with_most_life":
            # "choose an opponent with the most life among your opponents" (The Master, Gallifrey's End) -- RULE 701.55's
            # pre-selection. A tie is the controller's choice (RULE 608.2d), asked through the ordinary effect-opponent
            # choice, which also takes a lone leader without asking.
            opps = [
                p for p in context.state.living_players() if p.id != controller.id
            ]
            if opps:
                most = max(p.life for p in opps)
                leaders = [p for p in opps if p.life == most]
                captured = list(context.previous_targets) if self.capture_previous else []
                context.engine._request_effect_opponent(
                    controller, self.source, context.engine.EFFECT_OPPONENT_VILLAINOUS,
                    {
                        "option_a": [dict(spec) for spec in self.option_a], "option_b": [dict(spec) for spec in self.option_b],
                        "labels": list(self.labels) if self.labels else None,
                        "captured_ids": [o.instance_id for o in captured if getattr(o, "instance_id", None) is not None],
                    },
                    candidates=leaders,
                )
            return
        if self.subject_min_life_lost > 0:
            facing = [
                p for p in facing
                if context.state.life_lost_this_turn.get(p.id, 0) >= self.subject_min_life_lost
            ]
        if not facing:
            return
        context.engine._request_villainous_choice(
            source=self.source,
            controller_id=controller.id,
            facing_ids=[p.id for p in facing],
            option_a=self.option_a,
            option_b=self.option_b,
            labels=self.labels,
            captured_previous=(
                list(context.previous_targets) if self.capture_previous else None
            ),
        )

    def _face_per_target(
        self, context: GameContext, controller: Any, targets: Optional[list[Any]],
    ) -> None:
        """MEC-52 (Hunted by The Family): one queued villainous choice per
        chosen creature, faced by *that creature's* controller, with the
        creature itself baked in as the RULE 608.2 referent (`captured`) so
        an option body's `grant_until` ``previous_subject`` / `copy_permanent`
        ``referent="previous"`` acts on the creature, not the facing
        player."""
        creatures = [
            c for c in (targets or []) if getattr(c, "instance_id", None) is not None
        ]
        rounds: list[dict[str, Any]] = []
        for creature in creatures:
            try:
                ctrl = context.state.player_by_id(creature.controller_id)
            except (KeyError, ValueError):
                continue
            if ctrl.has_lost:
                continue
            rounds.append({
                "facing_id": ctrl.id,
                "option_a": self.option_a,
                "option_b": self.option_b,
                "labels": self.labels,
                "captured": [creature],
            })
        if not rounds:
            return
        context.engine._request_villainous_choice(
            source=self.source, controller_id=controller.id, rounds=rounds,
        )


class ExploreEffect(GameEffect):
    """RULE 701.44: "`<permanent>` explores." — reveal the top card of the
    exploring permanent's controller's library; a land goes to hand,
    otherwise a +1/+1 counter goes on the permanent and its controller may
    bin the revealed card. `RulesEngine.explore` owns the whole procedure
    (and the one interactive pause, the "may put it into your graveyard"
    choice); this effect only resolves *which* permanent(s) explore.

    Like `GoadEffect`, the subject is a permanent and comes in three shapes:
    ``target_kind`` set — "target creature you control explores"; ``previous_
    subject`` — "it explores" / "that creature explores", the creature an
    earlier clause of this resolution chose (`GameContext.previous_targets`);
    and the bare self form (``target_kind=None``, not a pronoun) — "when ~
    enters, it explores", exploring `self.source`.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        previous_subject: bool = False,
        optional: bool = False,
    ) -> None:
        super().__init__(source)
        self.previous_subject = bool(previous_subject)
        self.target_spec = (
            TargetSpec(kind=target_kind, optional=optional)
            if target_kind is not None
            else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.target_spec is not None:
            explorers = list(targets or [])
        elif self.previous_subject:
            explorers = [
                obj for obj in context.previous_targets
                if getattr(obj, "instance_id", None) is not None
            ]
        else:
            explorers = [self.source] if self.source is not None else []
        for obj in explorers:
            context.engine.explore(obj)


class PopulateEffect(GameEffect):
    """RULE 701.36: "Populate[ X times]." — put a token onto the
    battlefield that's a copy of a creature token this effect's controller
    controls (701.36a); if they control no creature tokens, populate does
    nothing (701.36b).

    Always the resolving controller's own creature tokens — "populate" never
    takes a target or a pronoun subject (unlike `ExploreEffect`/`GoadEffect`),
    so there is only the one shape. `RulesEngine.populate` owns the whole
    procedure, including the one interactive pause (which token to copy when
    the controller has more than one).

    ``count`` (PAR-29, Full Flowering's "Populate X times.") is the plain
    ``"x"``/``"-x"`` sentinel `RulesEngine._substitute_x` already resolves
    generically on any effect's own ``count`` attribute — no bespoke
    ``count_selector``/``trigger_event`` plumbing needed, unlike
    `ConniveEffect`'s dynamic amount (connive's X can come from a board
    count or a firing trigger's own field; populate's only ever comes from
    the spell's own announced {X}). 2+ repeats are sequenced one at a time
    via `GameState.deferred_effects` — the same RULE 608.2 idiom
    `ConniveEffect`/`SacrificeEffect` use — since looping every repeat's
    interactive "which token?" choice synchronously would silently
    overwrite an earlier repeat's still-unanswered prompt with a later
    one's.
    """

    def __init__(
        self, source: Optional["GameObject"] = None, count: Any = 1,
        tapped: bool = False, attacking: bool = False,
    ) -> None:
        super().__init__(source)
        self.count = count if not isinstance(count, int) else max(1, count)
        #: "…populate. **That token enters tapped and attacking.**" (Ghired,
        #: Conclave Exile — RULE 508.4). Carried to `RulesEngine.populate` as
        #: an ``enter_state`` dict so the copy is tapped/put-into-combat the
        #: instant it enters, including on the interactive 2+-token path.
        self.enter_tapped = bool(tapped)
        self.enter_attacking = bool(attacking)

    #: A resumed continuation's own remaining-repeat count — never set by a
    #: parsed `EffectSpec`, only by this class re-scheduling its own
    #: remainder (the same idiom as `SacrificeEffect._remaining_players`).
    _remaining_count: Optional[int] = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        count = self.count if self._remaining_count is None else self._remaining_count
        count = count if isinstance(count, int) else 1
        if count <= 0:
            return
        player = _controller_of(self.source, context)
        if player is None:
            return
        state = context.state
        enter_state = (
            {"tapped": self.enter_tapped, "attacking": self.enter_attacking}
            if (self.enter_tapped or self.enter_attacking) else None
        )
        for i in range(count):
            before = getattr(state, "pending_choice", None)
            context.engine.populate(player, enter_state=enter_state)
            opened = getattr(state, "pending_choice", None)
            if opened is not None and opened is not before and i + 1 < count:
                remainder = PopulateEffect(source=self.source)
                remainder.enter_tapped = self.enter_tapped
                remainder.enter_attacking = self.enter_attacking
                remainder._remaining_count = count - i - 1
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


class BolsterEffect(GameEffect):
    """RULE 701.39: "Bolster N[/X]." — put N +1/+1 counters on a least-
    toughness creature this effect's controller controls (their own choice
    on a tie), nothing if they control no creatures. Always the resolving
    controller's own creatures — "bolster" never takes a target or a
    pronoun subject, so (like `PopulateEffect`) there is only the one
    shape. `RulesEngine.bolster` owns the whole procedure, including the
    tie-break `pending_choice`.

    ``amount`` may be an `effect_amounts` operand (PAR-29, Dragonscale General/Sunbringer's
    Touch: RULE 701.39a's dynamic "bolster X, where X is `<board count>`"), measured at
    resolution. RULE 701.39e's "bolster 0 does nothing" falls out for free:
    `RulesEngine.bolster` already treats an amount of 0 as trivially satisfied (0 counters placed).
    """

    def __init__(self, source: Optional["GameObject"] = None, amount: Any = 1) -> None:
        super().__init__(source)
        self.amount = amount if isinstance(amount, dict) else max(1, int(amount))

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        amount = self._measured(self.amount, context, targets)
        if amount <= 0:
            return
        context.engine.bolster(player, amount, source=self.source)


class EndureEffect(GameEffect):
    """RULE 701.63a: "`<permanent>` endures N[/X]." (Bloomburrow) — its
    controller either puts N +1/+1 counters on it or creates an N/N white
    Spirit creature token. `RulesEngine.endure` owns the procedure and the
    modal `endure` `pending_choice`; this effect only resolves *which*
    permanent endures.

    Subject shapes, like `ExploreEffect`: bare self ("when ~ enters, it
    endures 3", the bulk), ``previous_subject`` ("that creature endures N"),
    and a `TargetSpec` ("target creature you control endures N").

    ``amount`` (PAR-29, Krumar Initiate's "~ endures X") may be the plain
    ``"x"`` sentinel `RulesEngine._substitute_x` already resolves
    generically on any effect's own ``amount`` attribute — the same idiom
    `PopulateEffect.count`/`MonstrosityEffect.amount` use, so int
    conversion is deferred rather than attempted at construction time
    (``int("x")`` would raise).
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        amount: Any = 1,
        target_kind: Optional[str] = None,
        previous_subject: bool = False,
        optional: bool = False,
    ) -> None:
        super().__init__(source)
        self.amount = amount if not isinstance(amount, int) else max(0, amount)
        self.previous_subject = bool(previous_subject)
        self.target_spec = (
            TargetSpec(kind=target_kind, optional=optional)
            if target_kind is not None
            else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.target_spec is not None:
            endurers = list(targets or [])
        elif self.previous_subject:
            endurers = [
                o for o in context.previous_targets
                if getattr(o, "instance_id", None) is not None
            ]
        else:
            endurers = [self.source] if self.source is not None else []
        amount = self.amount if isinstance(self.amount, int) else 1
        for obj in endurers:
            context.engine.endure(obj, amount)


class BlightEffect(GameEffect):
    """"Blight N." (Bloomburrow — "put N -1/-1 counters on a creature you
    control"). `BolsterEffect`'s negative sibling: a bare "you"-subject
    effect (no target, no pronoun), `RulesEngine.blight` owns the procedure
    and its "which creature" `pending_choice`.

    ``target_kind`` (PAR-30 — Champion of the Weird's "target opponent
    blights 2.") makes *that player* the one who blights: the RULE 115
    target is read as the player, and the -1/-1 counters go on a creature
    **they** control (their own `pending_choice`), not the controller's.
    """

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        amount: int = 1,
        target_kind: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.amount = max(1, int(amount))
        self.target_kind = target_kind
        if target_kind:
            from ..targeting import TargetSpec

            self.target_spec = TargetSpec(target_kind, count=1)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.target_kind:
            from ...models.game.player import Player as _Player

            player = next(
                (t for t in (targets or []) if isinstance(t, _Player)), None
            )
        else:
            player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine.blight(player, self.amount, source=self.source)


class EarthbendEffect(GameEffect):
    """"Earthbend N." (RULE 701.66 — Avatar: The Last Airbender): a target
    land you control becomes a 0/0 creature with haste that's still a land,
    then gets N +1/+1 counters. `RulesEngine.earthbend` owns the procedure.

    Targets a ``land_you_control`` (the reminder text's "target land you
    control") unless ``previous_subject`` — "earthbend N, then <do something
    to> that land" names the land an earlier clause of the same ability
    already earthbended (`GameContext.previous_targets`), the pronoun idiom
    `FightEffect`/`GoadEffect` use. ``amount`` may be the literal ``"x"``
    sentinel `RulesEngine._substitute_x` resolves (int conversion deferred
    to `apply`, as `EndureEffect` does).
    """

    def __init__(
        self,
        amount: Any = 1,
        previous_subject: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        #: How many counters: a number, the ``"x"`` sentinel, or an `effect_amounts` operand
        #: ("earthbend X, where X is that creature's power" — Beifong's Bounty Hunters — or "twice
        #: the number of …").
        self.amount = amount
        self.previous_subject = previous_subject
        self.target_spec = (
            None if previous_subject else TargetSpec(kind="land_you_control")
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.previous_subject:
            lands = [
                t for t in context.previous_targets
                if getattr(t, "is_land", False) or getattr(t, "was_land", False)
            ]
        else:
            lands = [t for t in (targets or []) if getattr(t, "instance_id", None) is not None]
        if not lands:
            return
        from ...parser.oracle.spec import MAX_EFFECT_MAGNITUDE

        try:
            amount = max(0, min(int(self._measured(self.amount, context, targets)), MAX_EFFECT_MAGNITUDE))
        except (TypeError, ValueError):
            amount = 0  # unresolved "x" sentinel — nothing to add
        controller = _controller_of(self.source, context)
        context.engine.earthbend(lands[0], max(0, amount), source=self.source,
                                 controller_id=controller.id if controller is not None else None)


class SacrificeSpecificEffect(GameEffect):
    """Sacrifice the exact permanents baked into this effect (RULE 701.17).

    The named-object counterpart of `SacrificeEffect`, which picks its
    victims by criteria and selector. Used where the rules already fixed
    *which* permanents ("that creature's controller sacrifices it at end of
    combat" — RULE 701.51a's third Ring ability), so there is nothing to
    choose and nothing to target. Silently skips any that already left the
    battlefield by the time this resolves.

    ``delay_step`` defers the sacrifice to a RULE 603.7 delayed trigger at
    that step instead of doing it now — "…sacrifices it **at end of
    combat**". Armed rather than executed, so a blocker that dies in combat
    first is simply gone when the delayed half fires.
    """

    def __init__(
        self,
        objects: list["GameObject"],
        delay_step: Optional[str] = None,
        source: Optional["GameObject"] = None,
        controlled_only: bool = False,
    ) -> None:
        super().__init__(source)
        self.objects = objects
        self.delay_step = delay_step
        #: RULE 701.17a: only a permanent's controller can sacrifice it, so "sacrifice it" resolved by a player who no
        #: longer controls the object does nothing (Time Elemental, "you can't sacrifice it" once control changed).
        self.controlled_only = bool(controlled_only)
        #: instance id -> the zone stay it was baked in; when set, an object that has since left and come
        #: back is a new object (RULE 400.7) and is not sacrificed (PAR-160).
        self.incarnations: Optional[dict[str, int]] = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.delay_step:
            from ...models.game.game_state import DelayedTrigger

            controller_id = getattr(self.source, "controller_id", None) or (
                context.active_player.id if context.active_player else ""
            )
            context.state.delayed_triggers.append(
                DelayedTrigger(
                    controller_id=controller_id,
                    step=self.delay_step,
                    scope="any",
                    effects=[SacrificeSpecificEffect(list(self.objects), source=self.source)],
                    description="Opfern am Ende des Kampfes",
                )
            )
            return
        for obj in list(self.objects):
            if self.incarnations is not None and self.incarnations.get(obj.instance_id) != obj.zone_incarnation:
                continue
            if (self.controlled_only and context.resolving_controller_id is not None
                    and obj.controller_id != context.resolving_controller_id):
                continue
            if obj in context.state.battlefield:
                # RULE 701.17a: a sacrifice is a non-destructive move to the
                # graveyard, so it can't be stopped by a regeneration shield
                # (RULE 701.16c) — `put_into_graveyard`, not `destroy`.
                context.engine.put_into_graveyard(obj)


class SacrificeAttachedPermanentEffect(GameEffect):
    """"When this Aura leaves the battlefield, that creature's controller
    sacrifices it." (MEC-34, RULE 303.4f's reanimator-Aura template —
    Animate Dead/Necromancy) — reads `self.source.attached_to` live at
    resolution rather than baking in a fixed object the way
    `SacrificeSpecificEffect` does, since the acting object here is only
    known once this LEAVES_BATTLEFIELD trigger actually fires.
    `GameState.remove_from_battlefield` never clears `attached_to`, so the
    just-departed Aura's own field still names the creature it was
    attached to the moment it left.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        host_id = getattr(self.source, "attached_to", None)
        if host_id is None:
            return
        host = context.state.find_object(host_id)
        if host is None or host not in context.state.battlefield:
            return
        context.engine.put_into_graveyard(host)


class ExileSpecificEffect(GameEffect):
    """Exile the exact permanents baked into this effect (RULE 406/701.5a).

    The plural counterpart of `SacrificeSpecificEffect` (same "the rules
    already fixed which objects, nothing to choose or target" shape),
    needed for a *delayed* "exile them" tail whose referent is `GameContext.
    created_objects` (MEC-12, Twinflame's "…create a token that's a copy of
    that creature… Exile **those tokens** at the beginning of the next end
    step.") — `CreateDelayedTriggerEffect`'s own ``capture="created_
    objects"`` branch already special-cases any inner effect exposing an
    ``.objects`` list (as `SacrificeSpecificEffect` does for Kiki-Jiki's
    singular "sacrifice it"), but `ExileEffect` only ever carries one
    ``.target``, silently dropping every token past the first for a
    multi-target source like Twinflame. Silently skips any object that
    already left the battlefield by the time this resolves — a token that
    died some other way first has already ceased to exist (RULE 111.7),
    so there is nothing left to move.
    """

    def __init__(
        self,
        objects: list["GameObject"],
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.objects = objects

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        for obj in list(self.objects):
            if obj in context.state.battlefield:
                context.engine.exile(obj)


class DestroySpecificEffect(GameEffect):
    """Destroy the exact permanents baked into this effect (RULE 701.7).

    The destroy sibling of `SacrificeSpecificEffect`/`ExileSpecificEffect`,
    for a *delayed* "destroy it at the beginning of the next end step" tail
    (Old Hob, Alleycat Blues — "create a … token. … Destroy it at the
    beginning of the next end step.") whose referent is `GameContext.
    created_objects` / `previous_targets` (baked in by `CreateDelayedTrigger
    Effect`'s ``capture`` handling, which special-cases any inner effect
    exposing an ``.objects`` list). Unlike sacrifice, this goes through
    `RulesEngine.destroy` — so a regeneration shield or indestructible could
    still save the object, which is the printed wording's actual meaning.
    Silently skips anything already gone (RULE 111.7)."""

    def __init__(
        self,
        objects: list["GameObject"],
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.objects = objects
        #: instance id -> the zone stay it was baked in (`CreateDelayedTriggerEffect`): an object that has since left
        #: and come back is a new object (RULE 400.7) and the delayed destroy leaves it alone.
        self.incarnations: Optional[dict[str, int]] = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        for obj in list(self.objects):
            if self.incarnations is not None and self.incarnations.get(obj.instance_id) != obj.zone_incarnation:
                continue
            if obj in context.state.battlefield:
                context.engine.destroy(obj)


class DamageSpecificEffect(GameEffect):
    """The ability's source deals ``amount`` damage to the exact creatures baked into this effect (RULE 120.3).

    The damage sibling of `DestroySpecificEffect`, for a delayed "~ deals N damage to that creature at end of
    combat" (Sawtooth Ogre): the recipients were fixed when the delayed ability was created (RULE 603.7c). The
    *source* is read by last known information (RULE 608.2h): it still deals the damage when it died or left the
    battlefield in the meantime ("the damage happens even if this card is not on the battlefield at the end of
    combat"). A recipient that left (and, if it came back, is a new object, RULE 400.7) is simply not damaged.
    """

    def __init__(
        self,
        objects: list["GameObject"],
        amount: int = 1,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.objects = objects
        self.amount = int(amount)
        #: instance id -> baked zone stay, as on `DestroySpecificEffect`.
        self.incarnations: Optional[dict[str, int]] = None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        for obj in list(self.objects):
            if self.incarnations is not None and self.incarnations.get(obj.instance_id) != obj.zone_incarnation:
                continue
            if obj in context.state.battlefield:
                context.deal_damage(obj, self.amount, self.source)


class ReturnSpecificToHandEffect(GameEffect):
    """Return the exact permanents baked into this effect to their owners'
    hands (RULE 608.2 / 400.7).

    The hand-return sibling of `SacrificeSpecificEffect`/`ExileSpecificEffect`
    /`DestroySpecificEffect`, for a *delayed* "return that creature to its
    owner's hand at the beginning of the next end step" tail (Ilharg, the
    Raze-Boar; Zara, Renegade Recruiter; Alora, Merry Thief — a "put a
    creature onto the battlefield / make it unblockable, then bounce it end
    of turn" loan). Referent baked in by `CreateDelayedTriggerEffect`'s
    ``capture`` handling, which special-cases any inner effect exposing an
    ``.objects`` list. Silently skips anything that already left the
    battlefield (RULE 111.7 / a token that ceased to exist) — RULE 400.7:
    once this object leaves some *other* way before the delayed return
    fires, it is a new object the loan was never over.

    ``allow_graveyard=True`` (PAR-123, Rienne, Angel of Rebirth's "whenever
    another multicolored creature you control dies, return it to its
    owner's hand …") is the opposite, RULE-correct case: the delayed
    trigger's own firing event *is* the zone change to the graveyard, so
    "it" names the very card sitting there, not a permanent this loan has
    lost track of — `CreateDelayedTriggerEffect` sets it only when the
    captured referent came from a DIES event.
    """

    def __init__(
        self,
        objects: list["GameObject"],
        source: Optional["GameObject"] = None,
        allow_graveyard: bool = False,
    ) -> None:
        super().__init__(source)
        self.objects = objects
        self.allow_graveyard = allow_graveyard

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        for obj in list(self.objects):
            in_graveyard = (
                self.allow_graveyard
                and obj in context.state.player_by_id(obj.owner_id).graveyard
            )
            if obj in context.state.battlefield or in_graveyard:
                context.engine.return_to_hand(obj)


class PutSpecificOnLibraryBottomEffect(GameEffect):
    """Put the exact permanents baked into this effect on the bottom of their owners' libraries (RULE 400.7 / 603.7) --
    the delayed half of "At the beginning of the next end step, put it on the bottom of your library. When you do,
    draw a card." (U.S.S. Farragut). Same "empty default, populated by `CreateDelayedTriggerEffect`'s ``capture``"
    idiom as `ReturnSpecificToHandEffect`; anything that already left the battlefield is skipped (a new object).
    ``then_draw`` is the reflexive "when you do, draw" (RULE 603.12): the controller draws once per card actually put.
    """

    def __init__(self, objects: list["GameObject"], source: Optional["GameObject"] = None, then_draw: int = 0) -> None:
        super().__init__(source)
        self.objects = objects
        self.then_draw = then_draw

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        moved = 0
        for obj in list(self.objects):
            if obj in context.state.battlefield:
                context.return_to_library(obj, "bottom")
                moved += 1
        player = _controller_of(self.source, context)
        if moved and self.then_draw and player is not None:
            context.draw(player, self.then_draw * moved)


class ForceAttackUnattackedOpponentEffect(GameEffect):
    """"Choose an opponent at random that ~ didn't attack during your last combat. ~ attacks that player this
    combat if able. If you can't choose an opponent this way, tap ~." (Territorial Hellkite)

    The candidates are the controller's living opponents minus the ones the source attacked in its
    controller's previous combat (`GameObject.last_combat_attacked_ids`, recorded as each combat ends). The
    pick uses the game-state-seeded `RulesEngine.random_choice` so it reproduces across an undo. The chosen
    player becomes the source's `must_attack_player_id`, enforced as the attack is declared
    (`CombatMixin._enforce_must_attack_player`) and dropped when combat ends; with no candidate the source
    is tapped instead.

    ``avoid_last_attacked=False`` is Ursine Monstrosity's plain "choose an opponent at random. ~ attacks that player
    this combat if able": every living opponent is a candidate and there is no tap fallback.
    """

    def __init__(self, source: Optional["GameObject"] = None, avoid_last_attacked: bool = True) -> None:
        super().__init__(source)
        self.avoid_last_attacked = bool(avoid_last_attacked)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        controller = _controller_of(source, context)
        if source is None or controller is None:
            return
        candidates = [
            p for p in context.state.living_players()
            if p.id != controller.id and (not self.avoid_last_attacked or p.id not in source.last_combat_attacked_ids)
        ]
        if not candidates:
            if self.avoid_last_attacked:
                context.engine.set_tapped(source, True)
            return
        source.must_attack_player_id = context.engine.random_choice(candidates).id


class ReturnSpecificToCommandZoneEffect(GameEffect):
    """Return the exact commanders baked into this effect from the battlefield to the command zone (RULE 903.9 /
    400.7) — the delayed half of "Return it to the command zone at the beginning of the next end step" (Hellkite
    Courser). The command-zone sibling of `ReturnSpecificToHandEffect`, same "empty default, populated by
    `CreateDelayedTriggerEffect`'s ``capture``" idiom. Anything that already left the battlefield is skipped
    (RULE 400.7: a different object by now). Fires `LEAVES_BATTLEFIELD` (``to_zone="command"``, RULE 603.6c)
    before the move, then returns the card, reset as a new object, to its owner's command zone.
    """

    def __init__(self, objects: list["GameObject"], source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.objects = objects

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        for obj in list(self.objects):
            if obj not in context.state.battlefield:
                continue
            context.fire_event(
                GameEvent(
                    EventType.LEAVES_BATTLEFIELD, to_zone="command", object=obj.name,
                    owner_id=obj.owner_id, controller_id=obj.controller_id,
                    instance_id=obj.instance_id, object_types=sorted(obj.type_words),
                    counters=dict(obj.counters), power=obj.power, toughness=obj.toughness,
                )
            )
            context.state.remove_from_battlefield(obj)
            obj.reset_as_new_object()
            context.state.player_by_id(obj.owner_id).add_to_zone(obj, Zone.COMMAND)
        context.recompute()


class ReturnSpecificToBattlefieldEffect(GameEffect):
    """Return the exact exiled cards baked into this effect to the battlefield under their owners'
    control (RULE 400.7 / 603.7) — the delayed half of "Exile target creature. Return that card to
    the battlefield under its owner's control at the beginning of the next end step." (Flickerwisp,
    Turn to Mist, Aetherling's self-blink, …; PAR-136). The battlefield sibling of
    `ReturnSpecificToHandEffect`, same "empty default, populated by `CreateDelayedTriggerEffect`'s
    ``capture``" idiom.

    Only a card **still in exile** is returned: one that left some other way in the meantime is a
    different object (RULE 400.7), and a ``capture="previous_or_self"`` that found no pick (an "up to
    one target" ability with nothing chosen falls back to its own source) must not drag a permanent
    that was never exiled anywhere. Each returns as a new object (`return_from_graveyard` resets it),
    so its enters-the-battlefield abilities fire again.
    """

    def __init__(
        self,
        objects: list["GameObject"],
        source: Optional["GameObject"] = None,
        tapped: bool = False,
        attacking: bool = False,
        under_your_control: bool = False,
        entry_counters: Optional[dict] = None,
        typed_entry_counters: Optional[list[dict]] = None,
        transformed: bool = False,
        face_down_kind: Optional[str] = None,
        return_effects: Optional[list[dict]] = None,
        tapped_if_types: Optional[list[str]] = None,
        source_incarnation: Optional[int] = None,
        source_return_visit=None,
    ) -> None:
        super().__init__(source)
        self.objects = objects
        #: "…to the battlefield **tapped** under their owners' control…" (Disorder in the Court).
        self.tapped = bool(tapped)
        #: "…return it to the battlefield under your control tapped **and attacking** at the beginning of the declare
        #: attackers step on your next turn" (Meandering Towershell, Noctis) — RULE 508.4: it joins the combat that is
        #: starting; under the delayed ability's controller rather than the owner when "under your control".
        self.attacking = bool(attacking)
        self.under_your_control = bool(under_your_control)
        self.entry_counters = entry_counters
        self.typed_entry_counters = typed_entry_counters
        self.transformed = transformed
        self.face_down_kind = face_down_kind
        self.return_effects = return_effects or []
        self.tapped_if_types = tapped_if_types or []
        self.returned_objects = []
        self.source_return_visit = source_return_visit
        self.source_incarnation = (source_incarnation if source_incarnation is not None
                                   else getattr(source, "zone_incarnation", None))

    @property
    def objects(self):
        return self._objects

    @objects.setter
    def objects(self, objects):
        # RULE 400.7: delayed returns remember the exact captured exile visit,
        # not merely an ID that a later visit to exile happens to reuse.
        self._objects = [obj for obj in objects if obj is not None]
        self._exile_visits = [(obj, obj.zone_incarnation) for obj in self._objects]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .battlefield_batches import start_exile_return_batch
        from ..binding.core import build_effects
        controller_id = context.resolving_controller_id if self.under_your_control else None
        frame = start_exile_return_batch(context.engine,
            [(obj.instance_id, incarnation) for obj, incarnation in self._exile_visits],
            controller_id=controller_id,
            entry_options={'tapped': self.tapped, 'attacking': self.attacking, 'entry_counters': self.entry_counters,
                'typed_entry_counters': self.typed_entry_counters,
                'transformed': self.transformed, 'face_down_kind': self.face_down_kind,
                'tapped_if_types': self.tapped_if_types},
            after_effects=(self.after_effects if getattr(self, 'after_effects', None) is not None
                           else build_effects(self.return_effects, self.source)), source=self.source,
            source_incarnation=self.source_incarnation,
            source_return_visit=self.source_return_visit)
        self.returned_objects = [context.state.find_object(iid) for iid, inc in frame['returned_visits']]


class ReturnUncastExiledEffect(GameEffect):
    """The "…if it wasn't cast this way" tail every optional free-cast-from-
    exile window needs: Beseech the Mirror's "put the exiled card into your
    hand", Possibility Storm's and Tibalt's Trickery's "put it on the bottom
    of their library in a random order".

    Armed as a `DelayedTrigger` alongside the window itself and baked onto
    the exiled card (``exiled_object``) — "the exiled card" names one
    specific object, nothing targetable. Being still in exile when this
    fires *is* "wasn't cast this way": casting it moves the card to the
    stack, so the check is a zone read rather than a flag anything has to
    remember to clear.
    """

    def __init__(
        self,
        exiled_object: "GameObject",
        destination: str = "hand",
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.exiled_object = exiled_object
        self.destination = destination

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        obj = self.exiled_object
        if obj is None or obj.zone != Zone.EXILE:
            return
        obj.face_down_in_exile = False
        if self.destination == "library_bottom":
            owner = context.state.player_by_id(obj.owner_id)
            if owner is None:
                return
            owner.remove_from_zone(obj, Zone.EXILE)
            obj.zone = Zone.LIBRARY
            owner.library.insert(0, obj)
            return
        context.engine.return_to_hand(obj)


class CastExiledFaceDownEffect(GameEffect):
    """"You may cast the exiled card without paying its mana cost if that
    spell's mana value is N or less. Put the exiled card into your hand if
    it wasn't cast this way." (Beseech the Mirror.)

    Runs right after a search whose destination was ``"exile_face_down"``,
    and claims every face-down card in the controller's exile — only that
    destination ever sets `GameObject.face_down_in_exile`, and this effect
    always clears it, so the pairing is unambiguous within one resolution.

    ``require_bargained`` gates the *cast* half on the spell having been
    bargained (RULE 701.x, `GameObject.bargained`) — the "put it into your
    hand" half is unconditional, which is why this isn't the existing
    `ConditionalEffect` wrapper around a cast-only effect.

    The window itself is `RulesEngine.grant_free_cast_window_from_exile`'s
    (Rebound's), so the card is cast through the ordinary action loop with
    full targeting rather than a stripped mid-resolution cast. **Documented
    deviation**: the real card offers that cast *during its own resolution*
    and sends the card to hand immediately afterwards; here the window
    stays open until the beginning of the end step, when the delayed
    `ReturnUncastExiledEffect` performs the "if it wasn't cast this
    way" half. The engine has no synchronous mid-resolution chooser for an
    optional cast (the same fidelity limit `ReboundFreeCastWindowEffect`
    documents), and holding the window open only ever helps the caster —
    who, on this card, has already paid for it.
    """

    def __init__(
        self,
        max_mana_value: Optional[int] = None,
        require_bargained: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.max_mana_value = max_mana_value
        self.require_bargained = require_bargained

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...models.game.game_state import DelayedTrigger

        source = self.source
        player = None
        if source is not None:
            player = context.state.player_by_id(source.controller_id)
        player = player or context.active_player
        if player is None:
            return
        may_cast = not self.require_bargained or bool(getattr(source, "bargained", False))
        for obj in list(player.exile):
            if not getattr(obj, "face_down_in_exile", False):
                continue
            cheap_enough = (
                self.max_mana_value is None
                or obj.mana_value <= self.max_mana_value
            )
            if not (may_cast and cheap_enough):
                # Never eligible to be cast — the "put it into your hand"
                # half applies straight away rather than at the end step.
                obj.face_down_in_exile = False
                context.engine.return_to_hand(obj)
                continue
            context.engine.grant_free_cast_window_from_exile(obj)
            context.state.delayed_triggers.append(
                DelayedTrigger(
                    controller_id=player.id,
                    step="end",
                    scope="any",
                    effects=[ReturnUncastExiledEffect(obj, source=source)],
                    description=f"{obj.name}: auf die Hand nehmen, falls nicht gewirkt",
                )
            )


class ScrollRackEffect(GameEffect):
    """"Exile any number of cards from your hand face down." (MEC-43
    round 4F — Scroll Rack, RULE 701.20a-adjacent) — the exile-any-number
    half of the ability. Candidates are the whole hand, unlike
    `ChooseObjectsEffect` (hard-coded to `permanents_controlled_by` —
    battlefield only), so this opens `RulesEngine._request_choose_objects`
    directly rather than going through that registry effect. ``track_
    exiled_with=True`` (MEC-21) accumulates every pick's instance id onto
    this ability's own source (`GameObject.exiled_with_ids`), which
    `ScrollRackFinishEffect` reads once the choice completes — wired as
    ``then_specs``, since "how many cards to draw and which cards need
    reordering" is only known *after* the player answers. Zero cards
    exiled (a legal "any number") correctly does nothing further, since
    `_request_choose_objects` only fires ``then_specs`` once at least one
    pick was made.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        context.engine._request_choose_objects(
            player, list(player.hand), "exile", count=len(player.hand), optional=True,
            prompt="Scroll Rack: Karten verdeckt aus der Hand verbannen",
            source=self.source, track_exiled_with=True,
            then_specs=[{"type": "scroll_rack_finish", "params": {}}],
        )


class ScrollRackFinishEffect(GameEffect):
    """Scroll Rack's own back half (MEC-43 round 4F), run once the
    exile-any-number choice (`ScrollRackEffect`) completes: stamp every
    just-exiled card `GameObject.face_down_in_exile` (RULE 701.20a — the
    same flag Beseech the Mirror's own face-down exile uses, set here
    rather than at the moment of exile since `RulesEngine.
    _request_choose_objects`'s own ``"exile"`` action has no face-down
    concept of its own and several *other* cards share that action
    unchanged); put that many cards from the top of the controller's
    library into their hand (a plain "put into hand", not a draw — RULE
    121.4, the same non-draw idiom `RevealTopThenTakeAndLoseLifeEffect`
    already uses); then open the "look at the exiled cards and put them
    on top of your library in any order" decision
    (`RulesEngine.open_scroll_rack_order_choice`).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        player = _controller_of(self.source, context)
        if player is None:
            return
        from ..linked_exile import linked_cards
        ids = [obj.instance_id for obj in linked_cards(context.state, self.source, context.resolving_source_incarnation)]
        self.source.exiled_with_ids = []
        if not ids:
            return
        for instance_id in ids:
            obj = context.state.find_object(instance_id)
            if obj is not None:
                obj.face_down_in_exile = True
        for _ in range(len(ids)):
            if not player.library:
                break
            top = player.library.pop()
            top.zone = Zone.HAND
            player.hand.append(top)
        context.engine.open_scroll_rack_order_choice(player, ids, source=self.source)


class ReturnDyingSubjectToBattlefieldEffect(GameEffect):
    """RULE 400.7e: return the dying host, distinct from its Aura source."""

    def __init__(self, destination: str = "battlefield", under_your_control: bool = False,
                 tapped: bool = False, extra_counters: Optional[dict] = None,
                 return_source_transformed: bool = False, source_hand_mana_cost: str = "",
                 return_effects: Optional[list[dict]] = None,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        #: PAR-342 (Grave Betrayal): effects that follow a successful return and read the returned permanent as "it" /
        #: "that creature" (RULE 608.2c), e.g. "That creature is a black Zombie in addition to its other colors and types."
        self.return_effects = list(return_effects or [])
        self.destination = destination if destination in {"hand", "battlefield"} else "battlefield"
        self.under_your_control = under_your_control
        self.tapped = tapped
        self.extra_counters = dict(extra_counters or {})
        self.return_source_transformed = return_source_transformed
        self.source_hand_mana_cost = source_hand_mana_cost

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        obj = context.state.find_object(event.get("instance_id"))
        # RULE 400.7e: find only the immediate graveyard incarnation. An exile
        # and return to that same graveyard cannot revive this trigger's card.
        player = _controller_of(self.source, context)
        returned = False
        if (obj is not None and obj.zone == Zone.GRAVEYARD
                and obj.zone_incarnation == event.get("graveyard_incarnation", obj.zone_incarnation)):
            destination = "battlefield_tapped" if self.tapped and self.destination == "battlefield" else self.destination
            context.return_from_graveyard(
                obj, destination,
                controller_id=player.id if self.under_your_control and player is not None else None,
                entry_counters=self.extra_counters,
            )
            expected = Zone.HAND if self.destination == "hand" else Zone.BATTLEFIELD
            returned = obj.zone == expected
            if returned:
                context.created_objects.append(obj)
                if self.return_effects:
                    from .composition import _build  # function-scoped: composition imports this module's siblings
                    from .core import _apply_effects_partitioned

                    _apply_effects_partitioned(
                        _build(self.return_effects, self.source), context, None, None, source=self.source,
                        previous_targets=[obj], created_objects=[obj], created_sink=context.created_objects,
                    )
        source = self.source
        # RULE 400.7f: the host's leaves trigger can find the Aura's immediate
        # graveyard visit after the unattached-Aura SBA, even though it died later.
        source_incarnation = event.get("source_zone_incarnation")
        source_available = (source is not None and getattr(source, "zone", None) == Zone.GRAVEYARD
                            and (source_incarnation is None or source.zone_incarnation == source_incarnation + 1))
        if self.return_source_transformed and source_available:
            context.return_from_graveyard(source, "battlefield", controller_id=player.id,
                                          transformed=True)
        elif self.source_hand_mana_cost and returned and obj.zone == Zone.HAND:
            from ..costs import parse_activation_cost
            # RULE 118.12 / 609.3: the optional cost may still be paid when the
            # ensuing Aura return cannot happen (e.g. it was exiled).
            effects = ([{"type": "return_self_from_graveyard_to_hand", "params": {}}]
                       if source_available else [])
            context.engine._request_pay_cost_then(
                player, parse_activation_cost(self.source_hand_mana_cost), effects, source,
            )






class ReturnSelfFromGraveyardEffect(GameEffect):
    """"...if this creature is in your graveyard, you may return it to your
    hand." (RULE 112.6a, Infesting Radroach) — ``obj`` may be baked in at
    construction, deliberately with no `target_spec` of its own so
    `_place_or_pause_trigger` never opens a target choice for it — "it" is
    always this ability's own source, never a pick. Re-checks ``obj``'s zone at resolution time rather than
    assuming it's still in the graveyard (RULE 603.3c/608.2b: something
    else may have moved it between trigger and resolution, e.g. an
    opponent's graveyard-hate instant).

    ``obj=None`` falls back to ``self.source`` instead — the shape a
    *granted* "when this creature dies, return it to the battlefield…"
    ability needs (Malakir Rebirth-shaped): `continuous.py`'s layer-6
    `grant_triggered_ability` binds a fresh copy of the ability onto each
    affected object with that object as ``source``, so there's no specific
    firing to bake a reference in at — "it" is simply whichever object the
    granted ability ended up on, read live the same way `RegenerateEffect`'s
    self mode reads ``self.source``. ``tapped``/``under_your_control``
    (RULE 400.7's "under **its owner's** control" is the default;
    ``under_your_control`` is only for the rarer "under **your** control"
    phrasing) cover the two real variants beyond the plain Infesting
    Radroach shape.
    """

    def __init__(
        self,
        obj: Optional["GameObject"] = None,
        destination: str = "hand",
        source: Optional["GameObject"] = None,
        tapped: bool = False,
        under_your_control: bool = False,
        transformed: bool = False,
    ) -> None:
        super().__init__(source)
        self.obj = obj
        self.destination = destination
        self.tapped = tapped
        self.under_your_control = under_your_control
        #: "…return it to the battlefield tapped **and transformed** under
        #: its owner's control." (Ojer Axonil, Deepest Might) —
        #: `RulesEngine.return_from_graveyard`'s own ``transformed`` flag.
        self.transformed = transformed

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        obj = self.obj or self.source
        if obj is None or obj.zone != Zone.GRAVEYARD:
            return
        controller_id = None
        if self.under_your_control and self.destination == "battlefield":
            player = _controller_of(self.source, context)
            controller_id = player.id if player is not None else None
        # `self.tapped` had been accepted (Malakir Rebirth's own granted
        # "return it to the battlefield **tapped**…") but never actually
        # applied — a dormant bug, since `RulesEngine.return_from_graveyard`
        # reads "tapped" off the ``destination`` string itself, not a
        # separate flag.
        destination = (
            "battlefield_tapped" if self.tapped and self.destination == "battlefield"
            else self.destination
        )
        context.return_from_graveyard(
            obj, destination, controller_id=controller_id, transformed=self.transformed,
        )
        if self.tapped and self.destination == "battlefield":
            obj.tapped = True


class SacrificeObjectEffect(GameEffect):
    """Sacrifice one specific, already-known permanent (RULE 701.17) — the
    delayed half of "sacrifice the creature at the beginning of the next end
    step" (Sneak Attack/Meek Attack-shaped): baked in at arm time, since
    there's no target left to choose once the delayed trigger fires.
    """

    def __init__(self, obj: "GameObject", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.obj = obj

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.obj in context.state.battlefield:
            context.engine.put_into_graveyard(self.obj)


class CheatCreatureFromHandEffect(GameEffect):
    """"You may put a creature card from your hand onto the battlefield.
    That creature gains haste. Sacrifice the creature at the beginning of
    the next end step." (Sneak Attack/Meek Attack-shaped — RULE 701 "cheat
    into play" plus a RULE 603.7 delayed sacrifice tail). ``max_total_pt``
    is Meek Attack's own "total power and toughness 5 or less" filter
    (``None`` for Sneak Attack's unrestricted version). ``subtypes`` is an
    optional OR-filter for cards such as Incandescent Soulstoke's Elemental
    restriction. The controller chooses the eligible card, including the
    option not to put one onto the battlefield; that choice has to survive
    a session snapshot, so it uses `RulesEngine._request_choose_objects`
    rather than a resolution-time callback.
    """

    def __init__(
        self,
        max_total_pt: Optional[int] = None,
        subtypes: Optional[list[str]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.max_total_pt = max_total_pt
        self.subtypes = tuple(str(subtype) for subtype in (subtypes or []) if subtype)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...models.game.game_state import DelayedTrigger

        player = _controller_of(self.source, context)
        if player is None:
            return
        from .. import continuous  # function-scoped: avoid the module cycle

        candidates = [
            obj for obj in player.hand
            if obj.is_creature
            and (self.max_total_pt is None or (
                (obj.power or 0) + (obj.toughness or 0) <= self.max_total_pt
            ))
            # RULE 702.73a: changeling is visible in every zone, including
            # the hand, through `continuous.has_subtype`.
            and (not self.subtypes or any(continuous.has_subtype(obj, subtype) for subtype in self.subtypes))
        ]
        if not candidates:
            return
        criterion = " oder ".join(self.subtypes) if self.subtypes else "Kreatur"
        context.engine._request_choose_objects(
            player,
            candidates,
            action="hand_to_battlefield_haste_sacrifice",
            count=1,
            optional=True,
            prompt=f"{criterion}-Kreaturenkarte aus deiner Hand ins Spiel bringen",
            source=self.source,
        )


class TakeExtraTurnEffect(GameEffect):
    """Take an extra turn after this one (RULE 500.7) — Final Fortune, the
    Time Warp family. Queues the effect's controller onto
    `GameState.extra_turns`; `GameEngine.begin_turn` takes it right after the
    current turn.

    ``count`` > 1 (MEC-46 — Expropriate's "for each time vote, take an
    extra turn after this one") queues that many, all for the same player:
    RULE 500.7 stacks them so they are taken back to back. The vote's own
    per-vote scaling (`_tally_and_apply_vote`) multiplies this ``count`` by
    the number of "time" votes.
    """

    def __init__(self, count: Any = 1, source: Optional["GameObject"] = None,
                 target_kind: Optional[str] = None) -> None:
        super().__init__(source)
        if target_kind is not None and is_player_requirement(target_kind):
            self.target_spec = TargetSpec(kind=target_kind)
        # Not cast to ``int`` here (PAR-67, Sage of Hours): a `bind`
        # (RULE 608.2) node substitutes its sentinel only at `apply()` time,
        # so a `bind`-measured ``count`` still reads as ``"$n"`` while
        # `target_specs` builds every composed effect once, uncoerced, just
        # to enumerate targeting requirements — the same "store raw, coerce
        # lazily" idiom `AddCountersEffect.amount` and friends already use.
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = (targets[0] if targets else None) if self.target_spec is not None else _controller_of(self.source, context)
        if player is None:
            return
        try:
            count = max(0, int(self.count))
        except (TypeError, ValueError):
            return
        for _ in range(count):
            context.take_extra_turn(player)


class ControlPlayerEffect(GameEffect):
    """MEC-51 (RULE 724): "You control target opponent during that player's
    next turn." (Mindslaver, Emrakul the Promised End's cast trigger, Sorin
    Markov's −7, Worst Fears) — and ``scope="combat"`` for "…during their
    next combat phase." (Secret of Bloodbending).

    Installs a `GameState.TurnControl` (``"waiting"``) naming the effect's
    controller and the chosen player; `RulesEngine._advance_turn_controls`
    then runs the `TURN_BEGIN` state machine. A fresh control over a player
    who already has one replaces it (last effect wins — RULE 721.6-ish),
    rather than stacking two.

    ``target_kind`` — ``"opponent"`` (the usual "target opponent") or
    ``"player"`` (Worst Fears' "target player"). A self-target does nothing.
    """

    def __init__(
        self,
        scope: str = "turn",
        target_kind: str = "opponent",
        grant_extra_turn_after: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.scope = scope if scope in ("turn", "combat") else "turn"
        self.grant_extra_turn_after = bool(grant_extra_turn_after)
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...models.game.game_state import TurnControl

        controller = _controller_of(self.source, context)
        target = targets[0] if targets else None
        if controller is None or target is None:
            return
        controlled_id = getattr(target, "id", None)
        if controlled_id is None or controlled_id == controller.id:
            return
        state = context.state
        state.turn_controls = [
            tc for tc in state.turn_controls if tc.controlled_id != controlled_id
        ]
        tc = TurnControl(
            controlled_id=controlled_id,
            controller_id=controller.id,
            install_turn=state.internal_turn.number,
            scope=self.scope,
            source_name=getattr(getattr(self.source, "card", None), "name", "") or "",
        )
        tc.grant_extra_turn_after = self.grant_extra_turn_after
        state.turn_controls.append(tc)


class WordOfCommandEffect(GameEffect):
    """MEC-51b (RULE 724 / Word of Command): "Look at target opponent's hand
    and choose a card from it. You control that player until ~ finishes
    resolving. The player plays that card if able."

    `RulesEngine._request_word_of_command` opens a `word_of_command`
    `pending_choice` addressed to *this effect's controller* (the hand is
    revealed to them via `game_session`), listing the target's hand;
    `_resume_word_of_command` then has the target player play the
    chosen card — `play_land` if it's a land they can play, else
    `_request_free_cast` (the ordinary free cast cascade/discover use —
    see that method).

    **Documented simplification:** the card is cast *without its mana cost
    paid* (so the RULE 724 "only land mana, only for that card" restriction
    is moot); targets, modes and additional costs are chosen as usual.
    A card that cannot be played or cast stays in hand ("if able").
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="opponent")

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        target = targets[0] if targets else None
        if controller is None or target is None or getattr(target, "id", None) is None:
            return
        context.engine._request_word_of_command(controller, target, source=self.source)


class ExtraCombatPhaseEffect(GameEffect):
    """"After this combat phase, there is an additional combat phase[,
    followed by an additional main phase]." (RULE 500.4-adjacent —
    Combat Celebrant/Godo/Aurelia-shaped triggered abilities; World at
    War/Aggravated Assault's own activated-ability wording sets
    ``main_phase_too``). The same "queue now, the turn loop drains it
    later" shape `TakeExtraTurnEffect`/`GameState.extra_turns` already
    use — this effect can't reach `GameEngine._turn_steps` directly (only
    `GameContext`/`RulesEngine` are visible to it), so it appends to
    `GameState.pending_extra_combats` instead and `GameEngine.
    advance_step` drains it (via `insert_additional_combat_phase`) before
    running the next step.
    """

    def __init__(self, main_phase_too: bool = False, source: Optional["GameObject"] = None,
                 after_current_phase: bool = False, untap_at_beginning: bool = False,
                 after_second_main: bool = False, untap_attacked_this_turn: bool = False) -> None:
        super().__init__(source)
        self.main_phase_too = main_phase_too
        self.after_current_phase = after_current_phase
        self.untap_at_beginning = untap_at_beginning
        self.after_second_main = after_second_main
        self.untap_attacked_this_turn = untap_attacked_this_turn

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.after_current_phase or self.untap_at_beginning or self.after_second_main:
            controller = _controller_of(self.source, context)
            context.state.pending_extra_combats.append({
                "main_phase_too": self.main_phase_too,
                "after_current_phase": self.after_current_phase,
                "after_second_main": self.after_second_main,
                "untap_controller_id": controller.id if controller and (
                    self.untap_at_beginning or self.untap_attacked_this_turn) else None,
                "untap_selector": (
                    {"zone": "battlefield", "of": "any", "filter": {"card_type": "creature", "attacked_this_turn": True}}
                    if self.untap_attacked_this_turn else None),
            })
        else:
            context.state.pending_extra_combats.append(self.main_phase_too)


class GrantProtectionEffect(GameEffect):
    """"Target creature gains protection from the color of your choice until
    end of turn" (RULE 702.16 — Mother of Runes; Giver of Runes adds a
    "colorless" option and targets *another* creature).

    Opens an interactive `grant_protection_color` choice (`RulesEngine.
    grant_protection_choice`) for the effect's controller; the chosen quality
    lands in ``target.temp_protections`` (cleared at cleanup, RULE 514.2).
    ``allow_colorless`` is Giver of Runes' extra option.
    A battlefield ``selector`` grants one chosen color to the entire
    untargeted group, with recipients fixed when the choice opens.
    """

    def __init__(
        self,
        target_kind: Optional[str] = "creature_you_control",
        allow_colorless: bool = False,
        previous_subject: bool = False,
        group: Optional[dict[str, Any]] = None,
        selector: Any = None,
        source: Optional["GameObject"] = None,
        extra_qualities: tuple[str, ...] = (),
        target_controller_chooses: bool = False,
        card_type_choice: bool = False,
    ) -> None:
        super().__init__(source)
        self.allow_colorless = allow_colorless
        #: "protection from the card type of your choice" (Pippin, Guard of the Citadel): the pick is a card type.
        self.card_type_choice = card_type_choice
        #: "protection from artifacts or from the color of your choice" (Apostle's Blessing): further fixed alternatives
        #: offered beside the colours (RULE 702.16a).
        self.extra_qualities = tuple(extra_qualities)
        #: "the color of its controller's choice" (Pale Wayfarer, Wishmonger): the recipient's controller picks, not
        #: the ability's controller.
        self.target_controller_chooses = target_controller_chooses
        #: "Target creature and each other creature that shares a color with it gain protection from the chosen
        #: color" (Bathe in Light, MEC-126): ``{"shares", "filter"}`` — the one colour pick covers the target
        #: and its sharing group (`composition.shared_characteristic_group`).
        self.group = dict(group) if group else None
        self.selector = selector
        #: "~ gains protection from the color of your choice until end of
        #: turn" (Jareth, Cartel Aristocrat, …) — no RULE 115 target, act on
        #: this effect's own source.
        self.previous_subject = previous_subject
        self.target_spec = (
            TargetSpec(kind=target_kind)
            if target_kind is not None and not previous_subject and selector is None else None
        )

    def target_polarity(self) -> Optional[str]:
        return "beneficial"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        if self.selector is not None:
            from ..continuous import group_selector_objects

            members = group_selector_objects(context.state, controller.id, self.selector, src=self.source)
            if members:
                context.engine.grant_protection_choice(
                    members[0], controller, self.allow_colorless, also=members[1:], extra_qualities=self.extra_qualities,
                    card_types=self.card_type_choice,
                )
            return
        if self.previous_subject:
            recipients = list(context.previous_targets)
        elif self.target_spec is None:
            recipients = [self.source] if self.source is not None else []
        else:
            recipients = [targets[0]] if targets else []
        if self.group and recipients and recipients[0] is not None:
            from .composition import shared_characteristic_group  # function-scoped: composition imports core

            members = shared_characteristic_group(
                context, recipients[0], str(self.group.get("shares", "")), self.group.get("filter"),
            )
            if members:
                context.engine.grant_protection_choice(
                    members[0], controller, self.allow_colorless, also=members[1:], extra_qualities=self.extra_qualities,
                    card_types=self.card_type_choice,
                )
            return
        for target in recipients:
            if target is not None:
                chooser = controller
                if self.target_controller_chooses:
                    chooser = context.state.player_by_id(target.controller_id)
                context.engine.grant_protection_choice(
                    target, chooser, self.allow_colorless, extra_qualities=self.extra_qualities,
                    card_types=self.card_type_choice,
                )


class GrantFixedProtectionGroupEffect(GameEffect):
    """Give each selected creature protection from one fixed colour this turn."""

    def __init__(
        self, color: str, selector: "Optional[dict[str, Any]]" = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.color = str(color).upper()
        self.selector = selector if selector is not None else dict(YOUR_CREATURES_GROUP)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..continuous import group_selector_objects

        controller_id = getattr(self.source, "controller_id", None)
        for obj in group_selector_objects(context.state, controller_id, self.selector, src=self.source):
            obj.temp_protections.add(self.color)


class GrantCantBeTargetOfSpellColorEffect(GameEffect):
    """"Creatures you control can't be the targets of blue or black spells
    this turn." (Autumn's Veil, MEC-41) — an untargeted, group-scoped RULE
    115 targeting restriction, narrower than protection/hexproof (see
    `targeting._targetable_by`'s own docstring for why those don't fit):
    only refuses a *spell* whose own color is in ``colors``, checked
    against the new turn-scoped `GameObject.temp_cant_be_target_of_spell_
    colors` (cleared at cleanup like `temp_protections`).
    """

    def __init__(
        self, colors: Optional[list[str]] = None, selector: "Optional[dict[str, Any]]" = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.colors = [str(c).upper() for c in (colors or [])]
        self.selector = selector if selector is not None else dict(YOUR_CREATURES_GROUP)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if not self.colors:
            return
        from .. import continuous  # avoid the continuous↔effects import cycle

        controller_id = getattr(self.source, "controller_id", None)
        for obj in continuous.group_selector_objects(
            context.state, controller_id, self.selector, src=self.source,
        ):
            obj.temp_cant_be_target_of_spell_colors.update(self.colors)


class GrantCantBeTargetOfOpponentsEffect(GameEffect):
    """"Target creature can't be the target of spells or abilities your opponents control this turn" (Vines of
    Vastwood). RULE 115.4: a plain targeting restriction on the object, stored as the turn-scoped
    `GameObject.temp_cant_be_target_of_opponents` -- never the hexproof keyword (RULE 702.11b), so it is not reported
    by `combat.has_hexproof` and a "loses hexproof" effect leaves it alone. ``previous_subject`` reads the creature an
    earlier clause chose."""

    def __init__(
        self, target_kind: Optional[str] = "creature", previous_subject: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.previous_subject = previous_subject
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None and not previous_subject else None

    def target_polarity(self) -> Optional[str]:
        return "beneficial"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        recipients = list(context.previous_targets) if self.previous_subject else list(targets or [])
        for obj in recipients:
            if obj is not None:
                obj.temp_cant_be_target_of_opponents = True


class LoseGameEffect(GameEffect):
    """The effect's controller loses the game (RULE 104.3a) — Final Fortune's
    "you lose the game" downside, resolved via the same `_player_loses` path
    an SBA loss uses."""

    def __init__(
        self, reason: str = "effect", source: Optional["GameObject"] = None, players: Optional[str] = None,
        life: Optional[int] = None, damaged_player: bool = False, target_kind: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.reason = reason
        #: "**Target opponent** loses the game" (Mirrodin Besieged): a real RULE 115 player target instead of the
        #: controller.
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        #: "**that player** loses the game" off a damage trigger (Summon: Primal Odin): the player the firing DAMAGE
        #: event hit, not the controller.
        self.damaged_player = bool(damaged_player)
        #: "each player with exactly N life loses the game" (Triskaidekaphobia): the life total that loses.
        self.life = life
        #: ``"attacked_by_source_this_turn"`` — "each player ~ attacked this turn loses the game" (Angel of Destiny):
        #: every player this effect's source declared an attack against this turn (RULE 508.1a, a *player*, not a
        #: planeswalker or battle), instead of the controller.
        self.players = players

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.target_spec is not None:
            # RULE 104.3a / 608.2b: the chosen player loses; a target that is no longer legal leaves nothing to lose.
            context.lose_games([t for t in (targets or []) if hasattr(t, "life")], self.reason)
            return
        if self.damaged_player:
            # RULE 104.3a: "that player loses the game" -- the player the firing DAMAGE event hit (``target_id``),
            # not the effect's controller (Summon: Primal Odin).
            hit = (context.trigger_event or {}).get("target_id")
            victim = next((p for p in context.state.living_players() if p.id == hit), None)
            if victim is not None:
                context.lose_games([victim], self.reason)
            return
        if self.players == "trigger_subject_owner":
            # RULE 108.3 / 104.3a: "When that creature dies, **its owner** loses the game" (The Deck of Many Things) --
            # the DIES event's own owner (not its last controller, who put it onto the battlefield under their control).
            owner_id = (context.trigger_event or {}).get("owner_id")
            victim = next((p for p in context.state.living_players() if p.id == owner_id), None)
            if victim is not None:
                context.lose_games([victim], self.reason)
            return
        if self.players == "attacked_by_source_this_turn":
            source_id = getattr(self.source, "instance_id", None)
            attacked_ids = {
                event.get("defending_player_id") for event in context.state.events_this_turn()
                if event.type == "ATTACKS" and event.get("declared") and event.get("instance_id") == source_id
                and event.get("defender_kind") == "player" and event.get("defending_player_id") is not None
            }
            context.lose_games([
                player for player in context.state.living_players_apnap() if player.id in attacked_ids
            ], self.reason)
            return
        if self.life is not None:
            # RULE 104.3a / 119.1: "each player with exactly N life loses the game" (Triskaidekaphobia): every living
            # player whose life total is N as the effect resolves, all at once.
            context.lose_games([
                player for player in context.state.living_players_apnap() if player.life == self.life
            ], self.reason)
            return
        player = _controller_of(self.source, context)
        if player is not None:
            context.lose_game(player, self.reason)

class ExileSelectedThenReturnOneEffect(GameEffect):
    """"You may exile any number of cards from your graveyard with four or more card types among them. If you do, put
    a permanent card from among them onto the battlefield with a finality counter on it." (Winter, Cynical
    Opportunist) — the half after the selection.

    The selection itself is `choose_objects` with ``action="select_only"``: it changes nothing, so a set whose
    legality depends on *all* of its members (``min_card_types`` distinct card types, RULE 205.2a) is judged here,
    once, rather than pick by pick. ``instance_ids`` is the chosen set (`{"kind": "chosen_instance_ids"}` in the
    ``then`` specs). A set that falls short does nothing — the cards stay in the graveyard. Otherwise every card is
    exiled and the controller picks one *permanent* card among them (always one: four card types cannot all be
    instant/sorcery) to enter the battlefield with a finality counter (`return_from_exile_finality`).
    """

    def __init__(self, instance_ids: Optional[list[int]] = None, min_card_types: int = 4,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.instance_ids = [int(i) for i in (instance_ids or []) if isinstance(i, int)]
        self.min_card_types = int(min_card_types)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous  # function-scoped: continuous imports this package

        player = _controller_of(self.source, context)
        if player is None:
            return
        cards = [o for o in player.graveyard if o.instance_id in set(self.instance_ids)]
        types: set[str] = set()
        for obj in cards:
            types |= continuous.card_types_of(obj)
        if len(types) < self.min_card_types:
            return
        with context.state.simultaneous():
            for obj in cards:
                context.exile(obj)
        permanents = [o for o in cards if o.zone == Zone.EXILE and not (o.card.is_instant or o.card.is_sorcery)]
        context.engine._request_choose_objects(
            player, permanents, "return_from_exile_finality", count=1, optional=False,
            prompt="Permanente Karte mit Endgültigkeitsmarke ins Spiel bringen", source=self.source,
        )








def offer_opponent_decision(rules, controller, decision):
    """RULE 608.2d: controller selects an opponent, then that opponent answers."""
    opponents = [p for p in rules.state.living_players_apnap() if p.id != controller.id]
    if not opponents:
        return False
    if len(opponents) == 1:
        rules.open_choice({**decision, "player_id": opponents[0].id})
    else:
        rules.open_choice({"kind": "choose_opponent_decider", "player_id": controller.id,
                           "prompt": "Wähle den Gegner, der die Entscheidung trifft",
                           "optional": False, "decision": decision,
                           "options": [{"id": p.id, "label": p.name} for p in opponents]})
    return True


@continuations.choice("choose_opponent_decider", answer=continuations.ANSWER_STR, rule="608.2d")
def _resume_opponent_decider(rules, choice, answer):
    if answer not in {o["id"] for o in choice["options"]}:
        rules.open_choice(choice)
        raise ValueError("Choose a listed opponent")
    rules.open_choice({**choice["decision"], "player_id": answer})


#: The `GameEvent` data kinds the `effect_option` choice carries across the pause: plain scalars, so the choice stays
#: JSON-serialisable for clone / undo / the wire (`GameEvent.to_dict` keeps the same set).
_EVENT_SCALARS = (str, int, float, bool, type(None))


class ChooseEffectOnResolutionEffect(GameEffect):
    """RULE 608.2d: "<instruction A> or <instruction B>" -- the ability's controller picks one instruction as the ability
    *resolves* (not when it is put on the stack, which is what a RULE 700.2 "choose one" mode does), and only that
    instruction is carried out.

    ``options`` is a list of serialized effect lists (``{"type", "params"}`` dicts) and ``descriptions`` labels them. The
    choice is a normal pending choice for the controller (a bot goes through the same path; nothing is auto-picked). It
    keeps the firing event's scalar data and the source, so a trigger-subject reference inside the chosen list still
    reads the object the trigger named when the chosen list is applied after the pause (`_resume_effect_option`).
    """

    def __init__(self, options: Optional[list[list[dict[str, Any]]]] = None,
                 descriptions: Optional[list[str]] = None, source: Optional["GameObject"] = None,
                 target_kind: Optional[str] = None, optional: bool = False) -> None:
        super().__init__(source)
        self.options = [list(option) for option in (options or []) if option]
        self.descriptions = list(descriptions or [])
        # RULE 601.2c / 608.2d: a target the ability announces once, before any instruction is chosen ("target creature
        # gets +X/+X or -X/-X": Liliana of the Dark Realms); the chosen instruction then acts on that same target.
        # ``optional`` is RULE 115.1a's "up to one" (Ballroom Brawlers): declining the target still resolves the choice.
        self.target_spec = TargetSpec(kind=target_kind, optional=optional) if target_kind is not None else None

    def apply(self, context, targets=None):
        controller = _controller_of(self.source, context)
        if controller is None or not self.options:
            return
        event = context.trigger_event
        context.engine.open_choice({
            "kind": "effect_option", "player_id": controller.id,
            "prompt": "Wähle eine Anweisung",
            "options": [
                {"id": str(index), "label": self.descriptions[index] if index < len(self.descriptions) else str(index + 1)}
                for index in range(len(self.options))
            ],
            "effect_lists": self.options,
            "source_id": getattr(self.source, "instance_id", None),
            "target_ids": [t.instance_id if hasattr(t, "instance_id") else t.id for t in (targets or [])],
            "event_type": getattr(event, "type", None),
            "event_data": {k: v for k, v in (getattr(event, "data", None) or {}).items()
                           if isinstance(v, _EVENT_SCALARS)},
        })


@continuations.choice("effect_option", answer=continuations.ANSWER_STR, rule="608.2d")
def _resume_effect_option(rules, choice, answer):
    if answer not in {o["id"] for o in choice["options"]}:
        rules.open_choice(choice)
        raise ValueError("Choose a listed instruction")
    from ...models.game.events import GameEvent  # function-scoped: keep this module's import surface unchanged

    context = rules.context
    saved = context.trigger_event
    if choice.get("event_type") is not None:
        context.trigger_event = GameEvent(choice["event_type"], **choice.get("event_data", {}))
    try:
        # The target announced with the ability (RULE 608.2b): an object or player that is still there.
        state = rules.state
        targets = []
        for ident in choice.get("target_ids") or []:
            found = state.find_object(ident) if isinstance(ident, int) else None
            if found is None and isinstance(ident, str):
                found = next((p for p in state.players if p.id == ident), None)
            if found is not None:
                targets.append(found)
        if choice.get("target_ids") and not targets:
            return  # RULE 608.2b: every target is gone, so the ability does nothing
        rules._apply_effect_specs(choice["effect_lists"][int(answer)], rules._object_by_instance_id(choice.get("source_id")),
                                  targets or None)
    finally:
        context.trigger_event = saved


register(globals())
