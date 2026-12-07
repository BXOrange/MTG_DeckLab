"""Return, graveyard, library-recovery, and linked-zone effects."""
from __future__ import annotations

from .core import GameEffect, entry_counter_amounts
from .. import continuations
from ._runtime import install, register
from ...models.cards.card_query import PERMANENT_CARD_TYPES, is_permanent_card
from ..targeting import graveyard_card_matches, graveyard_requirement_frame, legal_targets

install(globals())


def _continue_opponent_graveyard_batch(rules, frame):
    """RULE 608.2d: choose every card before returning the selected group."""
    from .battlefield_batches import start_battlefield_batch

    controller = rules.state.player_by_id(frame["player_id"])
    selected = {record["id"] for record in frame["selected"]}
    while frame["remaining_players"]:
        chooser = frame["remaining_players"].pop(0)
        pool = [obj for obj in controller.graveyard if obj.is_creature and obj.instance_id not in selected]
        if not pool:
            continue
        rules.open_choice({
            "kind": "opponent_graveyard_batch", "player_id": chooser,
            "prompt": "Eine noch nicht gewählte Kreaturenkarte auswählen", "optional": False,
            "frame": frame,
            "options": [{"id": str(obj.instance_id), "instance_id": obj.instance_id, "label": obj.name}
                        for obj in pool],
        })
        return
    objects = [obj for record in frame["selected"]
               if (obj := rules.state.find_object(record["id"])) is not None
               and obj.zone == Zone.GRAVEYARD and obj.zone_incarnation == record["incarnation"]]
    start_battlefield_batch(rules, objects, controller.id)


@continuations.choice("opponent_graveyard_batch", answer=continuations.ANSWER_INT_REQUIRED, rule="608.2d")
def _resume_opponent_graveyard_batch(rules, choice, answer):
    if answer not in {option["instance_id"] for option in choice["options"]}:
        rules.open_choice(choice)
        raise ValueError("Choose an offered creature card")
    obj = rules.state.find_object(answer)
    frame = choice["frame"]
    frame["selected"].append({"id": obj.instance_id, "incarnation": obj.zone_incarnation})
    _continue_opponent_graveyard_batch(rules, frame)


class PlayHideawayCardEffect(GameEffect):
    """RULE 607.2a / 608.2g: play a captured linked exile card now."""

    def __init__(self, condition: Optional[dict[str, Any]] = None, source=None) -> None:
        super().__init__(source)
        self.condition = condition

    def apply(self, context, targets=None) -> None:
        from ..static_conditions import condition_holds

        controller_id = context.resolving_controller_id or getattr(self.source, "controller_id", None)
        if controller_id is None or (
            self.condition and not condition_holds(self.condition, context.state, self.source, controller_id)
        ):
            return
        event = context.trigger_event
        ids = event.get("hideaway_exile_ids", []) if event is not None else []
        if ids:
            cards = [context.state.find_object(iid) for iid in ids]
            cards = [obj for obj in cards if obj is not None and obj.zone == Zone.EXILE
                     and obj.hideaway_source_id == event.get("source_id")
                     and obj.hideaway_incarnation == event.get("hideaway_card_incarnations", {}).get(str(obj.instance_id))]
        else:
            # A *triggered* ability ("Whenever ~ deals combat damage to a player, … you may play one of the
            # exiled cards", Evercoat Ursine) has no activation event carrying the links: read them off
            # the source, which is still the object that exiled them (RULE 607.2a).
            source = self.source
            cards = [context.state.find_object(iid) for iid in sorted(getattr(source, "hideaway_exile_ids", None) or ())]
            cards = [obj for obj in cards if obj is not None and obj.zone == Zone.EXILE
                     and obj.hideaway_source_id == getattr(source, "instance_id", None)]
        # RULE 607.3: "the exiled card" acts on each linked card when a
        # copied Hideaway trigger exiled several, with a separate play choice.
        context.offer_play_during_resolution(context.state.player_by_id(controller_id), cards, repeat=True)


class LivingDeathEffect(GameEffect):
    """RULE 608.2c/e: exile graveyards, sacrifice boards, return only that exile batch."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        returning = [obj for p in context.state.living_players()
                     for obj in list(p.graveyard) if obj.is_creature]
        with context.state.simultaneous():
            for obj in returning:
                context.exile(obj)
        returning = [obj for obj in returning if obj.zone == Zone.EXILE]
        victims = [obj for obj in context.state.battlefield
                   if obj.is_creature and not obj.cant_be_sacrificed_this_turn]
        with context.state.simultaneous():
            for obj in victims:
                context.engine.put_into_graveyard(obj)
        with context.state.simultaneous():
            for obj in returning:
                if obj.zone == Zone.EXILE:
                    ReturnFromGraveyardEffect(source=self.source)._apply_one(context, obj)


class ReturnRememberedGraveyardCardsEffect(GameEffect):
    """A serialized continuation returns previously targeted cards, without targeting again."""

    def __init__(self, instance_ids: list[int], tapped: bool = False,
                 source: Optional["GameObject"] = None, exile_instead_of_leaving: bool = False,
                 graveyard_incarnations: Optional[dict[str, int]] = None) -> None:
        super().__init__(source)
        self.instance_ids = list(instance_ids)
        self.graveyard_incarnations = dict(graveyard_incarnations or {})
        self.tapped = tapped
        #: "…and it gains 'If this permanent would leave the battlefield, exile it instead of putting it anywhere
        #: else.'" (Spirit-Sister's Call) — each returned card is armed like Unearth's (`_exile_instead_of_dying`).
        self.exile_instead_of_leaving = bool(exile_instead_of_leaving)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        with context.state.simultaneous():
            for iid in self.instance_ids:
                obj = context.state.find_object(iid)
                if (obj is not None and obj.zone == Zone.GRAVEYARD
                        and obj.zone_incarnation == self.graveyard_incarnations.get(str(iid), obj.zone_incarnation)):
                    ReturnFromGraveyardEffect(source=self.source, tapped=self.tapped)._apply_one(context, obj)
                    if self.exile_instead_of_leaving and obj.zone == Zone.BATTLEFIELD:
                        _exile_instead_of_dying(context, obj, "Exilieren statt zu verlassen")


class SacrificeSharedTypeToReturnEffect(GameEffect):
    """"Choose target permanent card in your graveyard. You may sacrifice a permanent that shares a card type with the
    chosen card. If you do, return the chosen card from your graveyard to the battlefield and it gains 'If this
    permanent would leave the battlefield, exile it instead of putting it anywhere else.'" (Spirit-Sister's Call.)

    The card is this effect's RULE 115 target (the "choose target" announcement); the sacrifice is Victimize's
    optional resolution-time pick, restricted to permanents sharing one of the target's card types, and only a
    paid sacrifice returns the card (`return_remembered_graveyard_cards`, armed with the exile replacement)."""

    #: The card types a "shares a card type" comparison reads (RULE 205.2a, permanent types).
    _CARD_TYPES = PERMANENT_CARD_TYPES  # RULE 110.4

    def __init__(self, source: Optional["GameObject"] = None, target_kind: str = "graveyard_permanent") -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        target = next((t for t in (targets or []) if t is not None), None)
        if player is None or target is None or target.zone != Zone.GRAVEYARD:
            return  # RULE 608.2b: the chosen card is gone
        shared = self._CARD_TYPES & {w.lower() for w in target.type_words}
        candidates = [
            obj for obj in context.state.permanents_controlled_by(player.id)
            if not obj.cant_be_sacrificed_this_turn and self._CARD_TYPES & {w.lower() for w in obj.type_words} & shared
        ]
        if not candidates:
            return
        context.engine._request_choose_objects(
            player, candidates, "sacrifice", count=1, optional=True, source=self.source,
            prompt="Permanent opfern, um die gewählte Karte zurückzubringen?",
            then_specs=[{"type": "return_remembered_graveyard_cards", "params": {
                "instance_ids": [target.instance_id], "tapped": False, "exile_instead_of_leaving": True,
                "graveyard_incarnations": {str(target.instance_id): target.zone_incarnation},
            }}],
        )


class SacrificeToReturnTargetsEffect(GameEffect):
    """Victimize: targets at casting, creature sacrifice at resolution, return only if paid."""

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="graveyard_creature", count=2)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        candidates = [obj for obj in context.state.permanents_controlled_by(player.id)
                      if obj.is_creature and not obj.cant_be_sacrificed_this_turn]
        context.engine._request_choose_objects(
            player, candidates, "sacrifice", count=1, source=self.source,
            prompt="Kreatur für Victimize opfern",
            then_specs=[{"type": "return_remembered_graveyard_cards", "params": {
                "instance_ids": [obj.instance_id for obj in targets or []
                                 if obj.zone == Zone.GRAVEYARD], "tapped": True,
            }}],
        )


class ReturnMilledCardsEffect(GameEffect):
    """Return cards named by the firing ``CARDS_MILLED`` batch.

    The event's LKI list, rather than a fresh graveyard scan, is the RULE
    701.13 referent for “them” / “one of them”.  This matters when another
    trigger has already moved a card from the same mill, or a later card has
    entered the graveyard before this trigger resolves.
    """

    def __init__(self, card_type: str, choose_one: bool = False, tapped: bool = False,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.card_type = card_type.lower()
        self.choose_one = bool(choose_one)
        self.tapped = bool(tapped)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        candidates = []
        for snapshot in event.get("cards") or []:
            if self.card_type not in snapshot.get("object_types", ()):
                continue
            obj = context.state.find_object(snapshot.get("instance_id"))
            if obj is not None and obj.zone == Zone.GRAVEYARD:
                candidates.append(obj)
        if not candidates:
            return
        controller = _controller_of(self.source, context)
        if self.choose_one:
            if controller is not None:
                context.choose_objects(
                    controller, candidates, "return_from_graveyard", count=1,
                    prompt="Wähle eine gemillte Karte zum Zurückbringen", source=self.source,
                )
            return
        destination = "battlefield_tapped" if self.tapped else "battlefield"
        with context.state.simultaneous():
            for obj in candidates:
                context.return_from_graveyard(obj, destination)


class LoseLifeForMilledCardTypesEffect(GameEffect):
    """Polluted Cistern's count of distinct card types in one mill batch."""

    _CARD_TYPES = frozenset({
        "artifact", "battle", "creature", "enchantment", "instant", "kindred",
        "land", "planeswalker", "sorcery", "tribal",
    })

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        types = {
            word for card in ((context.trigger_event or {}).get("cards") or [])
            for word in card.get("object_types", ()) if word in self._CARD_TYPES
        }
        controller = _controller_of(self.source, context)
        if controller is None or not types:
            return
        for player in context.state.living_players():
            if player.id != controller.id:
                context.lose_life(player, len(types))

class ReturnToHandEffect(GameEffect):
    """Return a target permanent to its owner's hand (RULE 701.3 "return").

    ``target_kind`` is usually ``"creature"``/``"permanent"``/``"any"`` (a
    plain "return target X to its owner's hand"), or a controller-restricted
    kind (``"land_you_control"``/``"creature_you_control"``) for a
    non-"target" resolve-time choice among the controller's own permanents —
    a bounce land's "return a land you control to its owner's hand" — see
    `targeting.legal_targets`. ``count`` > 1 targets several independent
    objects (RULE 115.1a generalized to N>=2, the same shape
    `DestroyEffect.count` uses) — "return two target creatures to their
    owners' hands".

    ``distinct_controllers`` (Run Away Together's "choose two target
    creatures controlled by **different players**. Return those creatures
    to their owners' hands.") is `targeting.TargetSpec.distinct_controllers`
    — see its docstring; only meaningful with ``count >= 2``.

    ``previous_subject=True`` (PAR-1) is Run Away Together's own two-sentence
    "choose N target X [constraint]. Verb **those** [referent]s." shape — a
    different, indirect-referent grammar from the single-sentence "destroy/
    exile N target X controlled by different players" `handlers.
    _MULTI_TARGET_DISTINCT_CONTROLLERS` claims: the *targets* are announced
    by a preceding `ChooseTargetsEffect` (RULE 601.2c, "choose N target
    creatures…") and read back here from `GameContext.previous_targets`
    (the same pronoun idiom `FightEffect`'s ``previous_target``/
    ``GrantUntilEffect.previous_subject`` use) instead of opening a fresh
    RULE 115 choice of its own — mutually exclusive with ``target_kind``,
    which is why it forces ``target_spec`` to ``None`` exactly like the self
    form below.

    ``target_kind=None`` is the **self** form — "Return ~ to its owner's
    hand." with no RULE 115 target and no player choice, mirroring
    `TapEffect`/`AddCountersEffect`'s own untargeted mode. It acts on the
    effect's own source wherever that currently is: Rancor's "When ~ dies,
    return it to its owner's hand." resolves with the source already in a
    *graveyard* (RULE 400.7 — it's a new object there), and
    `RulesEngine.return_to_hand` moves an object out of whatever zone it's
    in, so no separate graveyard path is needed. Flickering Ward's "{W}:
    Return ~ to its owner's hand." is the same effect from the
    battlefield.

    ``spell_or_permanent`` (Sink into Stupor's "Return target spell or
    nonland permanent…") routes through `RulesEngine.
    bounce_spell_or_permanent` instead of `return_to_hand` — a target still
    on the stack needs pulling out of `GameState.stack` (which
    `return_to_hand`'s ordinary battlefield/zone removal doesn't know
    exists), not just a hand-ward move.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = "permanent",
        optional: bool = False,
        count: int = 1,
        count_max: Optional[int] = None,
        distinct_controllers: bool = False,
        previous_subject: bool = False,
        selector: Optional[str] = None,
        filter: Optional[dict[str, Any]] = None,
        spell_or_permanent: bool = False,
        creature_filter: Optional[dict[str, Any]] = None,
        colors: Optional[list[str]] = None,
        to_library_top_if_clash_won: bool = False,
        then_specs: Optional[list[dict]] = None,
        trigger_event_key: Optional[str] = None,
        group: Optional[dict[str, Any]] = None,
        group_player: Optional[str] = None,
        count_selector: Optional[str] = None,
        exact_mana_value: Optional[Union[int, str]] = None,
        max_mana_value: Optional[Union[int, str]] = None,
    ) -> None:
        super().__init__(source)
        self.target = target
        #: "Return **X** target creatures to their owners' hands" (Alexi, Zephyr Mage) —
        #: `TargetSpec.count_selector` (``"source_x_paid"``), read at announce time.
        self._count_selector = count_selector
        #: PAR-128: "return all creatures to their owners' hands" / "return each other creature
        #: you control …" — a structured battlefield selector (`_group_objects`), the mass
        #: sibling of `DestroyEffect.group`.
        self.group = dict(group) if isinstance(group, dict) and group.get("zone", "battlefield") == "battlefield" else None
        self.group_player = group_player if group_player in GROUP_SCOPE_PLAYERS else None
        #: ``target_kind="trigger_subject"`` (PAR-123, Cunning Evasion's "whenever
        #: a creature you control becomes blocked, you may return **it** …") —
        #: the acted-on object is whichever one fired this trigger, read live
        #: off `GameContext.trigger_event` under ``trigger_event_key``, the
        #: same mode `TapEffect`/`ExileEffect` already have.
        self._trigger_subject_mode = target_kind == "trigger_subject"
        self.trigger_event_key = trigger_event_key or "instance_id"
        #: "Clash with an opponent, then return target creature to its
        #: owner's hand. **If you win, you may put that creature on top of
        #: its owner's library instead.**" (Whirlpool Whelm) — the clash
        #: resolved first (RULE 608.2a, printed order), so `context.
        #: clash_won` is already set when this effect applies: on a win the
        #: single target goes to the top of its owner's *library* instead
        #: of hand. The "you may" is auto-taken (a beneficial *may*, the
        #: same convention `CoinFlipEffect` documents) — one effect, so no
        #: stale RULE 400.7 reference to "that creature" after a zone change.
        self.to_library_top_if_clash_won = bool(to_library_top_if_clash_won)
        self.then_specs = list(then_specs or [])
        #: "return target `<c1>` or `<c2>` creature you control to its
        #: owner's hand" (Escape Routes) — `TargetSpec.colors`' OR
        #: narrowing, offer-time (`targeting._color_ok`).
        self.colors = tuple(colors) if colors else None
        self.previous_subject = previous_subject
        self.spell_or_permanent = spell_or_permanent
        # RULE 601.2c mass "return all X [with condition]" (Displacement
        # Wave's "return all nonland permanents with mana value X or less to
        # their owners' hands.") — `DestroyEffect.selector`'s own untargeted
        # board-sweep shape, shared via `_mass_selector_objects`/
        # `_MASS_RELATIVE_SELECTORS`.
        self.selector = selector if isinstance(selector, str) and selector in _MASS_RELATIVE_SELECTORS else None
        self.filter = filter
        # ``target_kind=None`` is the self form — no `TargetSpec` at all, the
        # same way `TapEffect`'s own untargeted modes leave it ``None``, so
        # `RulesEngine._trigger_target_specs` doesn't count this as a
        # targeting effect and open a RULE 115 choice with nothing to pick.
        # ``previous_subject``/``selector`` are the same "nothing of its own
        # to announce" shape, for the same reason (PAR-1) — their targets
        # already were the preceding clause's, or there's no RULE 115 choice
        # to begin with.
        self.target_spec = (
            TargetSpec(
                kind=target_kind, optional=optional, count=count, count_max=count_max,
                distinct_controllers=distinct_controllers, colors=self.colors,
                count_selector=count_selector,
                # "Return target creature with mana value X" (Stolen by the Fae) — `TargetSpec.exact_mana_value`.
                exact_mana_value=exact_mana_value,
                # "…with mana value less than or equal to that spell's mana value" (Hammerhead Tyrant) —
                # a ceiling, or a `legal_targets` sentinel such as ``"trigger_spell_mana_value"``.
                max_mana_value=max_mana_value,
                # "target **Human** you control" (Kogla, the Titan Ape,
                # MEC-43) — the same `TargetSpec.creature_filter` narrowing
                # `BlinkEffect`/`CounterUntapGrantKeywordEffect` already
                # thread through; ``"creature_you_control"`` (and every
                # other kind `legal_targets` already checks it against)
                # picks it up with no new target kind needed.
                creature_filter=creature_filter,
            )
            if target_kind is not None and not previous_subject and self.selector is None
            and not self._trigger_subject_mode and self.group is None
            else TargetSpec(kind=self.group_player)
            if self.group is not None and self.group_player in ("player", "opponent")
            else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.to_library_top_if_clash_won and getattr(context, "clash_won", None):
            bounce = lambda obj: context.return_to_library(obj, "top")  # noqa: E731
        else:
            bounce = (
                context.bounce_spell_or_permanent if self.spell_or_permanent
                else context.return_to_hand
            )
        if self.group is not None:
            chosen = (targets or [self.target])[0] if (targets or self.target is not None) else None
            for obj in _mass_group_objects(context, self.group, self.group_player, self.source, chosen, self.filter) or []:
                bounce(obj)
            return
        if self.selector is not None:
            # "…with mana value X or less" — the ``"x"`` sentinel on
            # ``self.filter`` is already substituted for the spell's real
            # announced {X} by `RulesEngine._substitute_x` at cast time
            # (it walks any effect's ``filter`` dict generically, the same
            # path `DestroyEffect`'s own mass wipes use).
            for obj in _mass_selector_objects(context, self.selector, self.filter, source=self.source):
                bounce(obj)
            return
        if self._trigger_subject_mode:
            obj_id = (context.trigger_event or {}).get(self.trigger_event_key)
            target = context.state.find_object(obj_id) if obj_id is not None else None
            if target is not None:
                bounce(target)
            return
        if self.previous_subject:
            # "Return those creatures to their owners' hands." (PAR-1) — the
            # whole group the preceding "choose N target …" clause announced.
            for target in list(context.previous_targets):
                bounce(target)
            return
        if self.target_spec is None:
            # Self form — the source itself, from whatever zone it's in.
            if self.source is not None:
                bounce(self.source)
            return
        if self.target_spec.effective_count != 1:
            chosen = _chosen_targets(targets, self.target_spec.effective_count, self.target)
            for target in chosen:
                bounce(target)
            return
        target = (targets[0] if targets else None) or self.target
        if target is not None:
            bounce(target)
            if self.then_specs:
                # RULE 608.2h: a nested "if you do" rider reads the
                # returned object by last-known information after its zone
                # change, not an unrelated prior effect's target.
                context.previous_targets = [target]
                context.engine._apply_effect_specs(self.then_specs, self.source)


class PutHandOnBottomEffect(GameEffect):
    """Put the acting player's whole hand under their library in a chosen order."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.engine.open_hand_bottom_order_choice(player, self.source)


#: `ReturnToLibraryEffect.position` value for "shuffles it into their library" (the library is shuffled, not placed).
SHUFFLE_POSITION = "shuffle"


class ReturnToLibraryEffect(GameEffect):
    """"Put target X on top/the bottom of its owner's library." (RULE 701.3
    "put" — Time Ebb/Griptide/Roil Spout/Vedalken Dismisser-shaped tempo
    bounce; 10 SOLO cards on this exact template, `parser_probe.py blocked`).
    `ReturnToHandEffect`'s library-destination sibling — see
    `RulesEngine.return_to_library`.
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = "creature",
        position: str = "top",
        optional: bool = False,
        count: int = 1,
        colors: Optional[list[str]] = None,
        depth: int = 1,
        group: Optional[dict[str, Any]] = None,
        creature_filter: Optional[dict[str, Any]] = None,
        with_source: bool = False,
        same_graveyard: bool = False,
    ) -> None:
        super().__init__(source)
        self.target = target
        #: "Shuffle ~ and target creature into their owners' libraries" (Void Stalker, Gomazoa, Serene Remembrance):
        #: the source itself moves together with the targets / group, every affected library shuffled once (RULE 701.24a).
        self.with_source = bool(with_source)
        #: "up to three target cards from a single graveyard" (RULE 601.2c: the picks share one graveyard).
        self.same_graveyard = bool(same_graveyard)
        #: "Put target attacking creature on the bottom of its owner's library." (Condemn) — narrows the target.
        self.creature_filter = dict(creature_filter) if creature_filter else None
        #: "Put all creatures on the bottom of their owners' libraries." (Terminus, Hallowed Burial) — a structured
        #: battlefield selector (`_group_objects`), `ReturnToHandEffect.group`'s library sibling. Each owner's cards
        #: go in the order found (RULE 401.4 lets them arrange them; the engine keeps one fixed order).
        self.group = dict(group) if isinstance(group, dict) and group.get("zone", "battlefield") == "battlefield" else None
        #: "put it into its owner's library third from the top" (God-Eternal
        #: Oketra) — ``position="top"`` with ``depth`` 3; 1 is plain "on top".
        self.depth = max(1, int(depth))
        #: "put target `<c1>` or `<c2>` creature on top of its owner's
        #: library" (Hunting Drake) — `TargetSpec.colors`' OR narrowing.
        self.colors = tuple(colors) if colors else None
        #: ``"shuffle"`` = "its owner shuffles it into their library" (RULE 701.24a): the card goes into its
        #: owner's library and that library is shuffled, instead of being placed.
        self.position = position if position in ("top", "bottom", SHUFFLE_POSITION) else "top"
        #: ``target_kind=None`` — "Put **this**/~ on top of its owner's
        #: library." (Sensei's Divining Top-shaped) — no RULE 115 target at
        #: all, mirroring `ExileEffect`/`TapEffect`'s own self mode.
        #: ``target_kind="attached_permanent"`` — "{3}{U}{U}: Put enchanted creature into its owner's library third
        #: from the top." (Shattered Ego): the Aura's host, not a target.
        self.attached = target_kind == "attached_permanent"
        self.target_spec = (
            TargetSpec(kind=target_kind, optional=optional, count=count, colors=self.colors,
                       creature_filter=self.creature_filter, same_graveyard=self.same_graveyard)
            if target_kind and self.group is None and not self.attached else None
        )

    def _place(self, context: GameContext, obj: Any) -> None:
        if self.position == SHUFFLE_POSITION:
            context.shuffle_into_library(obj)
        else:
            context.return_to_library(obj, self.position, self.depth)

    def _place_all(self, context: GameContext, objs: list[Any]) -> None:
        if self.position == SHUFFLE_POSITION and len(objs) > 1:
            # RULE 400.3 / 701.24a: each card to its own owner's library, each library shuffled once.
            context.shuffle_objects_into_libraries(objs)
            return
        for obj in objs:
            self._place(context, obj)

    def _source_if_in_play(self) -> list[Any]:
        """The source as one of the moved objects: only the object that activated / was cast (RULE 400.7), so a
        source that already left the battlefield (or the stack) is not dragged out of its new zone."""
        source = self.source
        if self.with_source and source is not None and source.zone in (Zone.BATTLEFIELD, Zone.STACK):
            return [source]
        return []

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.attached:
            from .. import effect_conditions  # function-scoped: effects↔conditions cycle

            host = effect_conditions.subject_of("attached", context, self.source, targets)
            if host is not None:
                self._place(context, host)
            return
        if self.group is not None:
            # The group is read before anything moves: "each creature it's blocking" ends with the blocker's own move.
            moved = self._source_if_in_play()
            moved += [o for o in _group_objects(context, self.group, None, self.source, None) or [] if o not in moved]
            self._place_all(context, moved)
            return
        if self.target_spec is None:
            target = (targets[0] if targets else None) or self.target or self.source
            if target is not None:
                self._place(context, target)
            return
        if self.target_spec.effective_count != 1:
            chosen = _chosen_targets(targets, self.target_spec.effective_count, self.target)
        else:
            target = (targets[0] if targets else None) or self.target
            chosen = [target] if target is not None else []
        self._place_all(context, self._source_if_in_play() + chosen)


class ReturnToLibraryThenDigSharedTypeEffect(GameEffect):
    """"Put target permanent you own on the bottom of your library. Reveal
    cards from the top of your library until you reveal a card that shares
    a card type with that permanent. Put that card onto the battlefield and
    the rest on the bottom of your library in a random order." (Reality
    Scramble) — the type-matching predicate is read live off the
    just-bottomed permanent's own printed type words (RULE 205's main types
    only; ``GameObject.type_words`` also carries a supertype like
    "legendary" and the always-added "permanent", neither of which counts
    as a "card type" a `card_query` type match should require), so one
    effect covers whatever gets targeted rather than a fixed criteria.
    """

    _MAIN_TYPES = (
        "land", "creature", "artifact", "enchantment",
        "planeswalker", "instant", "sorcery", "battle", "kindred",
    )

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "permanent_you_control",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "beneficial"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        player = _controller_of(self.source, context)
        if player is None:
            return
        shared_types = [t for t in self._MAIN_TYPES if t in target.type_words]
        context.return_to_library(target, "bottom")
        if not shared_types:
            return
        context.engine.dig_until(
            player, {"type": shared_types},
            hit_destination="battlefield", rest_destination="library_bottom_random",
            reveal=True,  # RULE 701.20a: "reveal cards ... until you reveal" (Reality Scramble)
        )


class ShuffleSelfIntoLibraryEffect(GameEffect):
    """"Shuffle ~ into its owner's library." (RULE 701.20 — Green Sun's
    Zenith's own trailing sentence, overriding the spell's default RULE
    608.2m "goes to the graveyard as it resolves" routing). Self-only, no
    RULE 115 target, mirroring `ReturnToHandEffect`'s ``target_kind=None``
    self mode; `_apply_stack_item`'s existing ``obj.zone != Zone.STACK``
    check already treats any self-move away from the stack (previously only
    a trailing self-`ExileEffect`) as an override, so nothing else needs to
    know this effect exists.
    """

    def __init__(
        self, subject: str = "self", source: Optional["GameObject"] = None
    ) -> None:
        super().__init__(source)
        self.target_spec = None
        #: ``"attached_permanent"`` — "Enchanted creature's owner shuffles it
        #: into their library." (Watery Grasp, ENG-32): act on whatever this
        #: Aura is currently `attached_to`, re-read live at resolution.
        self.subject = subject

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        obj = self.source
        if self.subject == "attached_permanent":
            host_id = getattr(self.source, "attached_to", None)
            obj = context.state.find_object(host_id) if host_id is not None else None
        if obj is not None:
            context.shuffle_into_library(obj)


def _milled_into_exile(obj: Any) -> bool:
    """RULE 701.17c: a card a graveyard replacement exiled while it was milled, still in that exile visit."""
    return obj.zone == Zone.EXILE and obj.milled_exile_incarnation == obj.zone_incarnation


#: `ReturnFromGraveyardEffect.attach_host` values: the ability's own source / the permanent its source enchants.
ATTACH_HOST_SOURCE = "source"
ATTACH_HOST_ENCHANTED = "enchanted"
ATTACH_HOSTS = (ATTACH_HOST_SOURCE, ATTACH_HOST_ENCHANTED)


class ReturnFromGraveyardEffect(GameEffect):
    """Return/put a target card from a graveyard onto the battlefield or to
    a hand (RULE 701.3, the Regrowth/Reanimate/Deathrite-adjacent recursion
    family — see `targeting.legal_targets`'s `target_frames.GRAVEYARD_KINDS` for
    the full ``target_kind`` vocabulary: own/any/opponent graveyard scope ×
    card/creature/land/artifact/enchantment/instant-or-sorcery/permanent
    type). ``destination`` is ``"battlefield"`` (default) or ``"hand"``.

    ``under_your_control`` is the Reanimate/Rise from the Grave/Virtue of
    Persistence shape — "put target creature card from a graveyard onto
    the battlefield **under your control**" — as opposed to the plain
    Regrowth/Karmic Guide/Kenrith shape (this effect's default), which
    always returns to the card's *owner*'s control, matching how "return
    … to the battlefield"/"under its owner's control" reads. Only
    meaningful with ``destination="battlefield"`` — a card can't go to
    "your hand" when it isn't yours; real cards never combine the two.
    """

    #: Destinations this effect will route to (all handled by the engine's
    #: `_put_searched_card`): battlefield/hand (the recursion default pair)
    #: plus ``library_top`` (Noxious Revival "put … on top of its owner's
    #: library") / ``library_bottom``.
    _DESTINATIONS: frozenset[str] = frozenset(
        {"battlefield", "hand", "library_top", "library_bottom"}
    )

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "graveyard_creature",
        destination: str = "battlefield",
        under_your_control: bool = False,
        optional: bool = False,
        lose_life_equal_mv: bool = False,
        count: int = 1,
        count_max: Optional[int] = None,
        any_number: bool = False,
        total_power_max: Optional[int] = None,
        total_mana_value_max: Optional[int] = None,
        counter_choices_on_return: Optional[list[dict[str, Any]]] = None,
        shuffle_after: bool = False,
        subtype: Optional[str] = None,
        haste: bool = False,
        max_mana_value: Optional[int] = None,
        exact_mana_value: Optional[Union[int, str]] = None,
        tapped: bool = False,
        trigger_subject_key: Optional[str] = None,
        players: Optional[str] = None,
        count_selector: Optional[str] = None,
        colors: Optional[list[str]] = None,
        extra_counters: Optional[dict[str, Any]] = None,
        exclude_legendary: bool = False,
        positional_top_creature: bool = False,
        unless_flag: Optional[str] = None,
        attacking: bool = False,
        pick: bool = False,
        creature_filter: Optional[dict[str, Any]] = None,
        each_player_pick: bool = False,
        destination_if: Optional[dict[str, Any]] = None,
        previous_pool: bool = False,
        controller_target_kind: Optional[str] = None,
        controller_target_active: bool = False,
        chooser: Optional[str] = None,
        previous_subject: bool = False,
        moved_pool: bool = False,
        then_effects: Optional[list[dict[str, Any]]] = None,
        face_down_as: Optional[str] = None,
        at_random: Optional[int] = None,
        else_destination: Optional[str] = None,
        pick_mode: Optional[str] = None,
        attach_to_previous: bool = False,
        attach_host: Optional[str] = None,
        shared_creature_type: bool = False,
        distinct_mana_values: bool = False,
        per_player: Optional[str] = None,
        expected_incarnation: Optional[int] = None,
        include_source: bool = False,
        subtype_any: Optional[list[str]] = None,
        exclude_sacrificed: bool = False,
    ) -> None:
        super().__init__(source)
        self.counter_choices_on_return = list(counter_choices_on_return or [])
        self.target = target
        #: RULE 205.3m: the mass mode's creature-type *union* ("all Klingon and Warrior creature cards"): a card
        #: qualifies when it has any listed type (`subtype` is the single-type form).
        self._mass_subtype_any = list(subtype_any) if subtype_any and players is not None else None
        #: RULE 109.1 "return all **other** ... cards" after "you may sacrifice ...": the sacrificed card itself, now in
        #: the graveyard, is not returned (The Promise of Kahless); read from the source's `note_sacrificed` stamp.
        self._mass_exclude_sacrificed = bool(exclude_sacrificed)
        self.expected_incarnation = expected_incarnation
        self.include_source = bool(include_source)
        #: Who chooses from whose graveyard, one opponent at a time in turn order (RULE 101.4):
        #: ``"controller_from_each_opponent"`` — "for each opponent, you may put up to one target creature card from
        #: that player's graveyard onto the battlefield under your control" (Sepulchral Primordial); and
        #: ``"each_opponent_from_yours"`` — "each opponent chooses a creature card in your graveyard that hasn't been
        #: chosen. Return each card chosen this way … under your control" (Rejoin the Fight).
        self.pick_mode = pick_mode if pick_mode in ("controller_from_each_opponent", "each_opponent_from_yours") else None
        #: "…then return up to two target Aura and/or Equipment cards from your graveyard to the battlefield **attached to that creature**."
        #: (Unfinished Business) — each returned card enters attached to the creature an earlier clause chose
        #: (`GameContext.previous_targets`); one that can't legally be attached there stays in the graveyard.
        self.attach_to_previous = bool(attach_to_previous)
        #: "…return target Aura card from your graveyard to the battlefield **attached to ~**" (Hakim, Magnetic Snuffler) /
        #: "…attached to **enchanted creature**" (Mantle of the Ancients): the host is named by the ability's own source,
        #: read when this resolves (RULE 303.4i / 301.5c, `_entry_host`). One of `ATTACH_HOSTS`.
        self.attach_host = attach_host if attach_host in ATTACH_HOSTS else None
        #: "…any number of target creature cards that each have a different mana value X or less" (Agadeem's Awakening) --
        #: the group constraint lives on `TargetSpec.distinct_mana_values` (validated with the other RULE 601.2c group limits).
        self.distinct_mana_values = bool(distinct_mana_values)
        #: "…return two target creature cards **that share a creature type** from your graveyard to your hand" (Raise the
        #: Draugr): the cross-target relation lives on `TargetSpec.shared_creature_type` (RULE 205.3m / 601.2c, rechecked on
        #: resolution by RULE 608.2b through `targeting.target_group_within_budget`).
        self.shared_creature_type = bool(shared_creature_type)
        #: "return two creature cards **at random** from your graveyard to the battlefield" (Moldgraf Monstrosity) /
        #: "choose a card at random in your graveyard" (Deadbridge Chant) — RULE 706's untargeted random pick: this
        #: many cards (fewer if the graveyard has fewer) matching ``target_kind`` in the controller's graveyard are
        #: drawn with the engine's reproducible `random_choice`; no player chooses and nothing is targeted.
        self.at_random = max(0, int(at_random)) if at_random is not None else None
        #: With ``at_random``: where a drawn card that is *not* a creature card goes ("If it's a creature card, put it
        #: onto the battlefield. Otherwise, put it into your hand.") — ``destination`` stays the creature branch.
        self.else_destination = else_destination if else_destination in self._DESTINATIONS else None
        #: "…return it to the battlefield **face down** … It's a Forest land." (Yedora, Grave Gardener) — a
        #: `face_down.LAND_KINDS` name the object is turned face down as before it enters (RULE 708.3).
        self.face_down_as = face_down_as
        #: "Put **those cards** onto the battlefield under your control." (Afterlife from the Loam) — the cards an
        #: earlier clause chose (`GameContext.previous_targets`) that are still in a graveyard; no target of its own.
        self.previous_subject = bool(previous_subject)
        #: "…return a creature card put into a graveyard **this way** to the battlefield" (Necromantic Selection) —
        #: with ``pick``, the choice is limited to the cards the earlier clauses of this resolution moved
        #: (`GameContext.moved_objects`, which `destroy` feeds).
        self.moved_pool = bool(moved_pool)
        #: Serialized effects run after a ``pick`` is made, with the picked card as their `previous_targets`
        #: referent ("it's a black Zombie in addition to its other colors and types").
        self.then_effects = [dict(spec) for spec in (then_effects or [])]
        #: ``"chosen_player"`` — "return a nonland card **of an opponent's choice** from your graveyard to your
        #: hand" (Tasigur): the pick is made by the player an earlier `_request_choose_player` clause stamped on the
        #: source (`GameObject.chosen_player_id`), not by this effect's controller. Only meaningful with ``pick``.
        self.chooser = chooser if chooser == "chosen_player" else None
        self.controller_target_spec = (
            TargetSpec(kind=controller_target_kind, active_player_only=controller_target_active)
            if controller_target_kind is not None else None
        )
        # "A card from among those [milled] cards": the earlier instruction
        # supplies the pool; this instruction makes an untargeted choice.
        self.previous_pool = previous_pool
        #: "Return target creature card to your hand. **Threshold** — Return that card to the battlefield
        #: **instead** if there are seven or more cards in your graveyard." (Stitch Together) —
        #: ``{"condition": <effect condition>, "destination": "battlefield"}``: the destination swaps when the
        #: condition holds as the effect resolves (the target was chosen once, either way).
        self.destination_if = dict(destination_if) if destination_if else None
        #: "Each player puts a creature card from **their** graveyard onto the battlefield." (Exhume) — every
        #: living player chooses one matching card from their own graveyard, one prompt at a time in turn order
        #: (`_pick_each_in_order`), each coming back under its owner's control.
        self.each_player_pick = bool(each_player_pick)
        #: "…to the battlefield tapped **and attacking**" (Alesha, Interceptor) — RULE 508.4: put into
        #: combat right after it lands (`RulesEngine.put_onto_battlefield_attacking`, the primitive
        #: "create a tapped and attacking token" already uses).
        self.attacking = bool(attacking)
        #: "return **a** land card from your graveyard to the battlefield tapped" (Blossoming Tortoise) —
        #: not a RULE 115 target: the controller picks among the cards the ``target_kind``/filters
        #: describe when this resolves (`RulesEngine._request_choose_objects`), and may pick none only
        #: when ``optional``. An exactly-one pool is taken without asking.
        self.pick = bool(pick)
        self.optional = bool(optional)
        #: "…creature card with power 2 or less…" — a filter on the graveyard card itself
        #: (`TargetSpec.creature_filter`, read by `targeting.legal_targets`' graveyard branch).
        self.creature_filter = dict(creature_filter) if creature_filter else None
        #: "Return the **top** creature card of your graveyard to the
        #: battlefield." (Corpse Dance) — a positional pick (the graveyard's
        #: own insertion order, most-recently-added last), *not* a RULE 115
        #: target, so no `target_spec`. Runs the returned card through the
        #: same `_apply_one` as every other mode (haste/tapped/counters
        #: riders, `created_objects` referent for a trailing "exile it").
        self.positional_top_creature = bool(positional_top_creature)
        #: "return target `<c1>` or `<c2>` creature card from your
        #: graveyard …" (Crypt Angel) — `TargetSpec.colors`' OR narrowing.
        self.colors = tuple(colors) if colors else None
        #: Living Death family — "[each player / you] return[s] all/each
        #: creature card from [their / your] graveyard to the battlefield /
        #: hand". A mass, untargeted return over every matching card in the
        #: named graveyard(s); bypasses ``target_spec`` entirely and runs
        #: each card through the same `_apply_one` (ETB prohibition, owner
        #: control, riders). ``"you"`` = this effect's controller's
        #: graveyard; ``"each_player"`` = every living player's.
        self.players = players if players in ("you", "each_player") else None
        self.destination = destination if destination in self._DESTINATIONS else "battlefield"
        self.under_your_control = under_your_control
        #: "It gains haste." (Puppeteer Clique-shaped reanimate-and-exile) —
        #: a temp keyword grant on the returned permanent, same idiom
        #: `CopyPermanentEffect.haste` uses.
        self.haste = haste
        #: "…return it to the battlefield **tapped** under its owner's
        #: control." (MEC-43 round 2, Tenacious Dead) — Persist/Undying-
        #: shaped, but through the graveyard-recursion effect rather than
        #: an in-place return, since this card's own trigger targets no
        #: pre-existing "persist" mechanic.
        self.tapped = tapped
        #: "When ~ dies, you may pay `<cost>`. If you do, return **it** to
        #: the battlefield…" (Tenacious Dead) — the object to return isn't
        #: a fresh RULE 115 target at all, it's whatever fired this
        #: ability's own trigger (mirrors `AddCountersEffect.
        #: trigger_subject_key`'s ``"remembered"`` idiom exactly: reads
        #: `GameObject.remembered_instance_id`, stamped by an outer
        #: `PayCostThenEffect(remember_trigger_subject=True)` since
        #: `context.trigger_event` is no longer live once the interactive
        #: "if you do" choice resolves).
        self.trigger_subject_key = trigger_subject_key
        # RULE 701.3 rider: "You lose life equal to that creature's mana
        # value." (Reanimate) — read off the returned card, paid by the
        # effect's own controller, after the return resolves.
        self.lose_life_equal_mv = lose_life_equal_mv
        # PAR-15: "shuffle target card(s) from your graveyard into your
        # library" (Piper's Melody/Renewing Touch/Perpetual Timepiece) —
        # RULE 701.3's own recursion, just with an unknown final position
        # rather than a fixed top/bottom; modeled as "put on the bottom,
        # then shuffle" (the position `_put_searched_card`'s
        # ``"library_bottom"`` gives it is immediately randomized away, so
        # the result is exactly "shuffled into the library") rather than a
        # third `_DESTINATIONS` entry, mirroring how `SearchLibraryEffect`
        # already treats a shuffle destination as a placement + a follow-up
        # `shuffle_library` call rather than its own zone.
        self.shuffle_after = shuffle_after
        # RULE 303.4f (MEC-34): "Return enchanted creature card to the
        # battlefield…" (Animate Dead-shaped) — a fifth, non-RULE-115 mode
        # alongside the ordinary target/self shapes `AttachEffect`'s own
        # ``target_kind="created"`` mirrors: the card to return isn't a
        # fresh choice at all, it's the *same* graveyard card this Aura's
        # own spell already targeted when cast, stashed on `GameObject.
        # reanimate_target_id` since it can't attach the ordinary way.
        self._self_enchant_mode = target_kind == "self_enchant_target"
        #: "return X target creature cards from your graveyard …" — the
        #: count is the spell/ability's announced {X}, read at target-
        #: gathering time (`targeting.resolved_count`, ``"source_x_paid"``).
        self.count_selector = count_selector
        #: "…with a -1/-1 counter on it." (Persist) / "Each of them enters
        #: with an additional -1/-1 counter on it." (Aberrant Return) — the
        #: same ``{"kind", "count"}`` shape `ReturnToBattlefieldDelayed`'s
        #: own ``extra_counters`` uses, placed on each returned permanent
        #: right after it lands (via `context.add_counters`, so a "whenever
        #: a -1/-1 counter is put on a creature" trigger still sees it).
        self.extra_counters = dict(extra_counters) if extra_counters else None
        #: "return target **nonlegendary** creature card …" (Persist) — RULE
        #: 205.4a supertype exclusion on the graveyard target pool.
        self.exclude_legendary = bool(exclude_legendary)
        self._kind = target_kind
        #: "return all **Elf** creature cards from your graveyard …" (PAR-203, a chosen creature type): the mass mode's
        #: creature-subtype narrowing, read by `apply`'s ``players`` branch (a targeted return hands it to the TargetSpec).
        self._mass_subtype = subtype if players is not None else None
        #: "return all creature cards **with mana value 2 or less** from your graveyard …" (PAR-215, Raise the Past):
        #: the mass mode's mana-value ceiling (RULE 202.3); ``"x"`` is the resolving spell's announced X.
        self._mass_max_mana_value = max_mana_value if players is not None else None
        spec = (
            TargetSpec(
                kind=target_kind, optional=optional, count=count, count_max=count_max, any_number=any_number, total_power_max=total_power_max,
                total_mana_value_max=total_mana_value_max, distinct_mana_values=distinct_mana_values,
                shared_creature_type=shared_creature_type,
                per_player=per_player,
                subtype=subtype, max_mana_value=max_mana_value,
                # "…creature card with mana value X…" (Isareth the Awakener, PAR-139): an exact match,
                # ``"x"`` until `RulesEngine._substitute_x` binds it.
                exact_mana_value=exact_mana_value,
                count_selector=count_selector, colors=self.colors,
                exclude_legendary=self.exclude_legendary,
                creature_filter=self.creature_filter,
                # "…with mana value 4 or less. If this spell was cast using
                # teamwork, instead choose target creature card in your
                # graveyard[.]" (MEC-85, Too Evil to Stay Dead) — see
                # `targeting.TargetSpec.unless_flag`.
                unless_flag=unless_flag,
            )
            if not self._self_enchant_mode and not self.trigger_subject_key
            and not self.positional_top_creature
            else None
        )
        #: An untargeted pick / mass ("return a land card …", "return all land cards …") announces no
        #: RULE 115 target — a spell must not need a legal one to be cast — but still describes the pool
        #: through the same spec, kept privately for `legal_targets`.
        self._pool_spec = spec
        self.target_spec = None if (
            self.pick or self.each_player_pick or self.players is not None or self.previous_subject
            or self.at_random is not None or self.pick_mode is not None
        ) else spec

    @property
    def target_specs(self) -> list[TargetSpec]:
        specs = super().target_specs
        return ([self.controller_target_spec] + specs) if self.controller_target_spec is not None else specs

    def _apply_one(self, context: GameContext, target: Any, controller_override: Optional[str] = None,
                   shuffle: bool = True) -> None:
        # RULE 400.7e/603.7c/111.8: a captured dying card denotes its
        # original graveyard visit; a token that left cannot return.
        if (self.expected_incarnation is not None
                and (target.is_token or target.zone != Zone.GRAVEYARD
                     or target.zone_incarnation != self.expected_incarnation
                     or target not in context.state.player_by_id(target.owner_id).graveyard)):
            return
        if self.destination == "battlefield":
            # RULE 601.3a-adjacent: "`<type>` cards in graveyards … can't
            # enter the battlefield." (Grafdigger's Cage/Weathered
            # Runestone) — checked against the target's own printed card
            # while it's still sitting in the graveyard, before anything
            # moves; a prohibited card simply stays put; there's no target
            # to fall back to (RULE 608.2b covers a spell fizzling on an
            # illegal target, but this is a static prevention, not that).
            from .. import continuous  # local: continuous imports this module under TYPE_CHECKING

            target_zone = getattr(target, "zone", None)
            if continuous.graveyard_library_entry_prohibited(
                context.state, target.card, zone=getattr(target_zone, "value", None)
            ):
                return
            # "If a nontoken creature would enter and it wasn't cast, exile
            # it instead." (MEC-43 round 4D, Containment Priest) — checked
            # right alongside the prohibition above, the same choke point;
            # unlike a prohibition this redirects the move rather than
            # cancelling it outright.
            if continuous.uncast_creature_entry_exiled(context.state, target.card):
                context.exile(target)
                return
        controller_id = controller_override
        if controller_id is None and self.under_your_control and self.destination == "battlefield":
            player = _controller_of(self.source, context)
            controller_id = player.id if player is not None else None
        attach_to = None
        if self.attach_host and self.destination == "battlefield":
            allowed, attach_to = self._entry_host(context, target)
            if not allowed:
                return  # RULE 303.4i: an Aura that can't legally enchant that host stays in the graveyard
        if self.attach_to_previous and self.destination == "battlefield":
            previous = list(context.previous_targets or [])
            host = previous[0] if previous else None
            if host is None or host not in context.state.battlefield or not context.engine._attachment_legal(
                target, host, check_control=False
            ):
                return  # it stays in the graveyard (RULE 303.4f/301.5)
            attach_to = host
        mv = getattr(target, "mana_value", 0) or 0
        owner_id = getattr(target, "owner_id", None)
        # RULE 110.5b: "…to the battlefield tapped" *enters* tapped — the destination string
        # `return_from_graveyard` reads, so an enters-the-battlefield trigger sees it tapped.
        destination = (
            "battlefield_tapped" if self.tapped and self.destination == "battlefield"
            else self.destination
        )
        context.return_from_graveyard(
            target, destination, controller_id=controller_id,
            face_down_kind=self.face_down_as if self.destination == "battlefield" else None,
            attach_to=attach_to,
        )
        if self.destination == "battlefield":
            # RULE 400.7: the object's `instance_id` stays stable across
            # the zone change (see `GameObject.reset_as_new_object`'s own
            # docstring), so `target` is still the right reference to hand
            # a following "it gains haste"/"exile it" clause — RULE 608.2's
            # referent, `GameContext.created_objects`, the same list
            # `CreateTokenEffect`/`CopyPermanentEffect` populate.
            context.created_objects.append(target)
            if self.haste:
                target.temp_keywords.add("haste")
            if self.attacking:
                context.engine.put_onto_battlefield_attacking(target)
            if self.extra_counters:
                for kind, count in entry_counter_amounts(self.extra_counters, "-1/-1").items():
                    if count > 0:  # a measured "X counters" can be 0
                        context.add_counters(target, count, kind, source=self.source)
        if self.shuffle_after and shuffle and owner_id is not None:
            owner = context.state.player_by_id(owner_id)
            context.shuffle_library(owner)
        if self.lose_life_equal_mv and mv:
            player = _controller_of(self.source, context)
            if player is not None:
                context.lose_life(player, int(mv))

    def _named_host(self, context: GameContext) -> Optional[Any]:
        """The permanent `attach_host` names, when it is on the battlefield: the source itself, or what it enchants."""
        source = self.source
        if source is None or source.zone != Zone.BATTLEFIELD:
            return None
        if self.attach_host == ATTACH_HOST_SOURCE:
            return source
        host = context.state.find_object(source.attached_to) if source.attached_to else None
        return host if host is not None and host.zone == Zone.BATTLEFIELD else None

    def _entry_host(self, context: GameContext, card: Any) -> tuple[bool, Optional[Any]]:
        """``(may_enter, host)`` for one returned card (RULE 303.4i / 301.5c): an Aura enters only attached to a host it
        can legally enchant; an Equipment with no legal host enters unattached."""
        host = self._named_host(context)
        legal = host is not None and context.engine._attachment_legal(card, host, check_control=False)
        if legal:
            return True, host
        return context.engine._attachment_kind(card) != "enchant", None

    def _return_battlefield_batch(self, context, chosen):
        from .. import continuous
        from .battlefield_batches import GRAVEYARD_OR_EXILE, start_zone_return_batch
        from .library import ShuffleLibraryEffect

        cards = []
        for obj in chosen:
            if obj is None or obj.is_token or not (obj.zone == Zone.GRAVEYARD or _milled_into_exile(obj)):
                continue
            if continuous.graveyard_library_entry_prohibited(context.state, obj.card, zone=obj.zone.value):
                continue
            if continuous.uncast_creature_entry_exiled(context.state, obj.card):
                context.exile(obj)
                continue
            cards.append(obj)
        options = dict(tapped=self.tapped, attacking=self.attacking,
            entry_counters=self.extra_counters, face_down_kind=self.face_down_as)
        if self.attach_to_previous:
            host = (context.previous_targets or [None])[0]
            if host is None or host.zone != Zone.BATTLEFIELD:
                return
            cards = [obj for obj in cards if context.engine._attachment_legal(obj, host, check_control=False)]
            options['attach_to'] = (host.instance_id, host.zone_incarnation)
        elif self.attach_host:
            host = self._named_host(context)
            if host is not None:
                # RULE 303.4i: an Aura that can't legally enchant the host stays put; RULE 301.5c: an Equipment that
                # can't equip it still enters, and the state-based action leaves it unattached.
                cards = [obj for obj in cards if context.engine._attachment_kind(obj) != 'enchant'
                         or context.engine._attachment_legal(obj, host, check_control=False)]
                options['attach_to'] = (host.instance_id, host.zone_incarnation)
            else:
                cards = [obj for obj in cards if context.engine._attachment_kind(obj) != 'enchant']
        from .counters_tokens import AddCountersEffect

        after = [AddCountersEffect(
            amount=choice["count"], kind=choice["kind"], source=self.source,
            previous_subject=True, previous_group=True, choose_one=True,
        ) for choice in self.counter_choices_on_return]
        if self.haste:
            after.append(GrantUntilEffect(static={'type': 'grant_keyword', 'params': {'keywords': ['haste']}},
                duration='end_of_turn', target_kind=None, previous_subject=True, source=self.source))
        if self.shuffle_after:
            after.extend(ShuffleLibraryEffect(player=context.state.player_by_id(owner), source=self.source)
                         for owner in dict.fromkeys(obj.owner_id for obj in cards))
        if self.lose_life_equal_mv:
            after.append(LoseLifeEffect(amount=sum(obj.mana_value for obj in cards), source=self.source))
        player = _controller_of(self.source, context)
        start_zone_return_batch(context.engine,
            [(obj.instance_id, obj.zone_incarnation) for obj in cards], GRAVEYARD_OR_EXILE,
            player.id if self.under_your_control and player else None,
            entry_options=options, after_effects=after, source=self.source)

    def _order_new_top_cards(self, context: GameContext, cards: list[Any]) -> None:
        """RULE 401.4: cards put on top of one library at the same time are arranged in any order by the library's
        owner. The cards just landed on top in target order, so the owner re-orders the top ``n`` through the same
        look-and-reorder choice Sensei's Divining Top uses. Only one choice can be open at a time, so a second
        library receiving two or more cards keeps target order (no printed card spreads a batch over two libraries)."""
        for owner in context.state.living_players():
            landed = [c for c in cards if c in owner.library[-len(cards):]]
            if len(landed) >= 2:
                context.engine.look_reorder_top(owner, len(landed), source=self.source)
                return

    #: A resumed continuation's remaining players (see `_pick_each_in_order`) — runtime state, never a spec param.
    _remaining_players: Optional[list[Any]] = None

    def _opponents_in_turn_order(self, context: GameContext) -> list[Any]:
        """The controller's opponents starting with the next one in turn order (RULE 101.4)."""
        controller = _controller_of(self.source, context)
        living = list(context.state.living_players())
        if controller is None or controller not in living:
            return [p for p in living if p is not controller]
        start = living.index(controller)
        return [p for p in living[start + 1:] + living[:start]]

    def _pick_each_in_order(self, context: GameContext, players: list[Any]) -> None:
        """`each_player_pick` — one player's choice at a time (`SacrificeEffect._sacrifice_each_in_order`'s idiom:
        the game state holds one `pending_choice`, so once a prompt opens the remaining players are parked on
        `GameState.deferred_effects` as a copy of this effect and resumed after the answer)."""
        import copy

        state = context.state
        kind = graveyard_requirement_frame(self._kind or "graveyard_creature")
        action = "return_from_graveyard_tapped" if self.tapped else "return_from_graveyard"
        controller = _controller_of(self.source, context)
        if self.pick_mode == "each_opponent_from_yours" and controller is not None:
            _continue_opponent_graveyard_batch(context.engine, {
                "player_id": controller.id, "remaining_players": [player.id for player in players],
                "selected": [], "source_id": getattr(self.source, "instance_id", None),
            })
            return
        for i, player in enumerate(players):
            if self.pick_mode == "controller_from_each_opponent":
                pool_owner, chooser, optional = player, controller, True
            elif self.pick_mode == "each_opponent_from_yours":
                pool_owner, chooser, optional = controller, player, False
            else:
                pool_owner, chooser, optional = player, player, False
            candidates = [o for o in pool_owner.graveyard if graveyard_card_matches(kind, o)]
            if not candidates or chooser is None:
                continue
            before = getattr(state, "pending_choice", None)
            context.engine._request_choose_objects(
                chooser, candidates, action, count=1, optional=optional,
                prompt="Karte aus dem Friedhof zurückbringen", source=self.source,
                control_recipient_id=(getattr(controller, "id", None)
                                      if self.under_your_control else player.id),
            )
            opened = getattr(state, "pending_choice", None)
            if opened is not None and opened is not before and i + 1 < len(players):
                remainder = copy.copy(self)
                remainder._remaining_players = players[i + 1:]
                state.deferred_effects.append({
                    "effects": [remainder], "targets": None, "target_groups": None, "group_index": 0,
                    "source": self.source,
                    "previous_targets": list(getattr(context, "previous_targets", [])),
                    "created_objects": list(getattr(context, "created_objects", [])),
                })
                return

    def _return_at_random(self, context: GameContext) -> None:
        """`at_random` — draw ``at_random`` distinct matching cards from the controller's graveyard (RULE 706) and
        return each, one after another, to ``destination`` (or ``else_destination`` for a non-creature card)."""
        player = _controller_of(self.source, context)
        if player is None:
            return
        kind = graveyard_requirement_frame(self._kind or "graveyard_creature")
        pool = [o for o in player.graveyard if graveyard_card_matches(kind, o)]
        drawn: list[Any] = []
        for _ in range(self.at_random or 0):
            if not pool:
                break
            card = context.engine.random_choice(pool)
            pool.remove(card)
            drawn.append(card)
        original = self.destination
        try:
            for card in drawn:
                if self.else_destination and not card.is_creature:
                    self.destination = self.else_destination
                else:
                    self.destination = original
                self._apply_one(context, card)
        finally:
            self.destination = original

    def _request_pick(self, context: GameContext) -> None:
        """An untargeted "return a `<type>` card from your graveyard" — the controller chooses one."""
        player = _controller_of(self.source, context)
        if player is None or self._pool_spec is None:
            return
        found = legal_targets(context.state, player.id, self._pool_spec, self.source)
        ids = {item["instance_id"] for item in found}
        if self.previous_pool:
            ids &= {obj.instance_id for obj in context.previous_targets
                    if getattr(obj, "instance_id", None) is not None}
        if self.moved_pool:
            ids &= {obj.instance_id for obj in context.moved_objects}
        candidates = [
            o for owner in context.state.living_players() for o in owner.graveyard
            if o.instance_id in ids
        ]
        if not candidates:
            return
        if self.destination == "hand":
            action = "return_from_graveyard_to_hand"
        elif self.destination == "library_top":
            action = "return_from_graveyard_to_library_top"
        else:
            action = "return_from_graveyard_tapped" if self.tapped else "return_from_graveyard"
        chooser = player
        if self.chooser == "chosen_player":
            chosen_id = getattr(self.source, "chosen_player_id", None)
            chooser = next((p for p in context.state.living_players() if p.id == chosen_id), player)
        context.engine._request_choose_objects(
            chooser, candidates, action, count=1, optional=self.optional,
            prompt="Karte aus dem Friedhof zurückbringen", source=self.source,
            control_recipient_id=player.id if self.under_your_control else None,
            then_specs=self.then_effects or None,
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import effect_conditions  # function-scoped: effect_conditions imports this package

        original = self.destination
        swap = self.destination_if
        if swap and effect_conditions.condition_holds(swap.get("condition"), context, self.source, targets):
            destination = swap.get("destination")
            if destination in self._DESTINATIONS:
                self.destination = destination
        # MEC-145 / RULE 608.2c: "the card returned this way" -- the targeted cards this instruction actually moved from a
        # graveyard to a hand, in the pool the amount reads (`effect_amounts.THIS_WAY_POOLS["returned_card"]`).
        from_graveyard = [t for t in targets or [] if getattr(t, "zone", None) == Zone.GRAVEYARD]
        try:
            self._apply_resolved(context, targets)
        finally:
            self.destination = original
        for card in from_graveyard:
            if card.zone == Zone.HAND:
                context.returned_card_objects.append(card)

    def _apply_resolved(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.include_source:
            chosen = list(targets or [])
            expected = context.resolving_source_incarnation
            if (self.source is not None and self.source.zone == Zone.GRAVEYARD
                    and (expected is None or self.source.zone_incarnation == expected)):
                chosen.append(self.source)
            # RULE 608.2c/400.7: return this graveyard visit and the chosen card together.
            self._return_battlefield_batch(context, list(dict.fromkeys(chosen)))
            return
        if self.controller_target_spec is not None:
            controller = _controller_of(self.source, context)
            player_ids = {o["player_id"] for o in legal_targets(
                context.state, controller.id, self.controller_target_spec, source=self.source,
            )}
            recipient = next((t for t in targets or [] if getattr(t, "id", None) in player_ids), None)
            if recipient is None:
                return
            card_ids = {o["instance_id"] for o in legal_targets(
                context.state, controller.id, self.target_spec, source=self.source,
            )}
            for target in targets or []:
                if getattr(target, "instance_id", None) in card_ids:
                    self._apply_one(context, target, controller_override=recipient.id)
            return
        if self._remaining_players is not None:
            self._pick_each_in_order(context, self._remaining_players)
            return
        if self.pick_mode is not None:
            self._pick_each_in_order(context, self._opponents_in_turn_order(context))
            return
        if self.each_player_pick:
            self._pick_each_in_order(context, list(context.state.living_players()))
            return
        if self.at_random is not None:
            self._return_at_random(context)
            return
        if self.positional_top_creature:
            player = _controller_of(self.source, context)
            if player is None:
                return
            creature = next(
                (o for o in reversed(player.graveyard) if o.is_creature), None
            )
            if creature is not None:
                with context.state.simultaneous():
                    self._apply_one(context, creature)
                # RULE 608.2's referent for a trailing "that creature …"
                # clause — `_apply_one` already appended it to
                # `created_objects`; naming it here too lets a following
                # `if_else`/`grant_until` read it via ``previous_target``
                # (the positional pick declared no `target_spec`, so
                # `_apply_effects_partitioned` won't set this itself).
                context.previous_targets = [creature]
            return
        if self.players is not None:
            # Living Death mass return — every matching card in the named
            # graveyard(s), no target choice. Snapshot per player first
            # (``_apply_one`` mutates the graveyard as it goes).
            if self.players == "you":
                ctrl = _controller_of(self.source, context)
                players = [ctrl] if ctrl is not None else []
            else:
                players = list(context.state.living_players())
            kind = graveyard_requirement_frame(self._kind or "graveyard_creature")
            from .. import combat, continuous  # function-scoped: continuous imports the effects package

            with context.state.simultaneous():
                for player in players:
                    # "return all **land** cards from your graveyard to the battlefield tapped"
                    # (Aftermath Analyst, Lumra): the kind's own type filter, not just creature/any.
                    ceiling = self._mass_max_mana_value
                    if ceiling == "x":
                        ceiling = int(getattr(self.source, "x_paid", 0) or 0)
                    excluded_id = getattr(self.source, "sacrificed_cost_instance_id", None) if self._mass_exclude_sacrificed else None
                    cards = [o for o in list(player.graveyard) if graveyard_card_matches(kind, o)
                             and (excluded_id is None or o.instance_id != excluded_id)
                             and (not self._mass_subtype_any
                                  or any(continuous.has_subtype(o, str(sub)) for sub in self._mass_subtype_any))
                             and (not isinstance(ceiling, int) or o.mana_value <= ceiling)
                             and combat.matches_object_filter(o, self.creature_filter, state=context.state)
                             and (not self._mass_subtype
                                  or str(self._mass_subtype).lower() in o.card.type_line.lower().split()
                                  or continuous.has_subtype(o, str(self._mass_subtype)))]
                    for card in cards:
                        self._apply_one(context, card)
            return
        if self.previous_subject:
            if self.destination == 'battlefield':
                self._return_battlefield_batch(context, list(context.previous_targets))
                return
            with context.state.simultaneous():
                for obj in list(context.previous_targets):
                    if getattr(obj, "zone", None) == Zone.GRAVEYARD or _milled_into_exile(obj):
                        self._apply_one(context, obj)
            return
        if self.pick:
            self._request_pick(context)
            return
        if self._self_enchant_mode:
            target_id = getattr(self.source, "reanimate_target_id", None)
            target = context.state.find_object(target_id) if target_id is not None else None
            if target is None:
                return
            self._apply_one(context, target)
            return
        if self.trigger_subject_key:
            obj_id = (
                getattr(self.source, "remembered_instance_id", None)
                if self.trigger_subject_key == "remembered"
                else (context.trigger_event or {}).get(self.trigger_subject_key)
            )
            target = context.state.find_object(obj_id) if obj_id is not None else None
            if target is None or getattr(target, "zone", None) != Zone.GRAVEYARD:
                return  # the card must still be in a graveyard (RULE 400.7: otherwise it is a new object)
            if self.trigger_subject_key == "instance_id":
                visit = (context.trigger_event or {}).get("graveyard_incarnation")
                if visit is not None and target.zone_incarnation != visit:
                    return
            self._apply_one(context, target)
            return
        if self.count_selector or self.target_spec.any_number or self.target_spec.effective_count != 1:
            # A ``count_selector`` spec's real count is resolved by the
            # targeting layer at cast (`resolved_count`), so ``targets``
            # already holds exactly the X picks it offered — take them all
            # rather than the printed ``effective_count`` (still 1 here).
            cap = (
                len(targets or [])
                if (self.count_selector or self.target_spec.any_number) and targets is not None
                else self.target_spec.effective_count
            )
            chosen = _chosen_targets(targets, cap, self.target)
            if self.destination == 'battlefield':
                self._return_battlefield_batch(context, chosen)
                return
            with context.state.simultaneous():
                for target in chosen:
                    self._apply_one(context, target, shuffle=False)
                if self.shuffle_after:
                    for owner_id in dict.fromkeys(target.owner_id for target in chosen
                                                  if target is not None and target.zone == Zone.LIBRARY):
                        context.shuffle_library(context.state.player_by_id(owner_id))
            if self.destination == "library_top" and not self.shuffle_after:
                self._order_new_top_cards(context, chosen)
            return
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        self._apply_one(context, target)


class ReturnCreatureCardsWithTotalMVEffect(GameEffect):
    """Ancient Brass Dragon's any-number graveyard return (RULE 701.3).

    ``measure="power"`` budgets the picked cards' total *power* instead of their total mana value, and
    ``own_graveyard`` limits the pool to the controller's graveyard — "return any number of target creature cards
    with total power 10 or less from your graveyard to the battlefield" (Reunion of the House). **Simplification:** a
    choice at resolution rather than RULE 115 targets chosen as the spell is cast.
    """

    def __init__(
        self, budget: int = 0, source: Optional["GameObject"] = None,
        measure: str = "mana_value", own_graveyard: bool = False,
    ) -> None:
        super().__init__(source)
        self.budget = int(budget)
        self.measure = measure if measure in ("mana_value", "power") else "mana_value"
        self.own_graveyard = bool(own_graveyard)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.budget < 0:
            return
        owners = [player] if self.own_graveyard else list(context.state.living_players())
        candidates = [obj for owner in owners for obj in owner.graveyard if obj.is_creature]
        is_power = self.measure == "power"
        context.engine._request_choose_objects(
            player, candidates, "return_from_graveyard", count=len(candidates), optional=True,
            prompt=(
                f"Kreaturenkarten mit Gesamtstärke bis {self.budget} zurückbringen" if is_power
                else f"Kreaturenkarten mit Gesamtmanawert bis {self.budget} zurückbringen"
            ),
            source=self.source, control_recipient_id=player.id,
            total_mana_value_budget=None if is_power else self.budget,
            total_power_budget=self.budget if is_power else None,
        )


class ReturnCreatureToDeadCreatureOwnerEffect(GameEffect):
    """"Return a creature card from its owner's graveyard to the battlefield under the control of that creature's
    owner." (Reincarnation, PAR-154) — the creature the enclosing DIES trigger fired for names a *player* (its
    owner, as the event snapshotted it, RULE 608.2h): the pool is the creature cards in that player's graveyard and
    the pick is made by this effect's own controller (not the owner), who need not be the card's owner, while the
    chosen card enters under the owner's control. The pick happens as the trigger resolves, so the dying creature
    itself is an ordinary candidate once it is back in the graveyard."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        chooser = _controller_of(self.source, context)
        owner_id = (context.trigger_event or {}).get("owner_id")
        owner = context.state.player_by_id(owner_id) if owner_id is not None else None
        if chooser is None or owner is None:
            return
        candidates = [obj for obj in owner.graveyard if obj.is_creature]
        context.engine._request_choose_objects(
            chooser, candidates, "return_from_graveyard", count=1, optional=False,
            prompt="Kreaturenkarte zurückbringen", source=self.source, control_recipient_id=owner.id,
        )


class ReturnChosenCreatureTypeFromGraveyardEffect(GameEffect):
    """Resolve Haunting Voyage after its creature-type choice.

    The normal branch asks for up to two actual cards.  A foretold source
    returns the whole matching snapshot, exactly as the printed replacement
    clause requires.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        chosen = str(getattr(self.source, "chosen_type", "") or "").lower()
        if not chosen:
            return
        from .. import continuous  # function-scoped: continuous imports effects.core at load
        cards = [
            obj for obj in list(player.graveyard)
            if obj.is_creature and (chosen in obj.card.type_line.lower().split()
                                    or continuous.has_subtype(obj, chosen))
        ]
        if getattr(self.source, "foretold", False):
            with context.state.simultaneous():
                for obj in cards:
                    context.return_from_graveyard(obj, "battlefield")
            return
        context.engine._request_choose_objects(
            player, cards, "return_from_graveyard", count=2, optional=True,
            prompt=f"Bis zu zwei {chosen.capitalize()}-Kreaturenkarten zurückbringen",
            source=self.source,
        )


class CastTargetElementalFromGraveyardFreeEffect(GameEffect):
    """Horde of Notions' targeted graveyard permission.

    The selected card moves to exile and opens the ordinary free-cast window,
    so its controller makes the cast and target choices. The card follows its
    normal later zone changes; Horde's Oracle text has no exile rider.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="graveyard_card", subtype="Elemental")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets or [None])[0]
        player = _controller_of(self.source, context)
        if player is None or target is None or target not in player.graveyard:
            return
        context.exile(target)
        context.engine.grant_free_cast_window_from_exile(target, caster=player)


class KindredSummonsEffect(GameEffect):
    """Resolve Kindred Summons after its creature-type choice (MEC-72).

    Counts creatures controller controls of the chosen type, then reveals
    until that many creature cards of the chosen type are revealed, putting
    them onto the battlefield and shuffling the rest into the library.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        chosen = str(getattr(self.source, "chosen_type", "") or "").lower()
        if not chosen:
            return
        x = sum(
            1 for o in context.state.battlefield
            if o.controller_id == player.id and o.is_creature and continuous.has_subtype(o, chosen)
        )
        context.engine.reveal_until_creature_type(
            player,
            creature_types=[chosen],
            count=x,
            hit_destination="battlefield",
            rest_destination="library_shuffled",
        )


class RevealUntilMatchingEffect(GameEffect):
    """"Reveal cards from the top of your library until you reveal X `<type>`
    cards. Put those onto the battlefield [tapped] / into your hand and the
    rest on the bottom of your library in a random order." (Open the Way,
    PAR-60) — a thin wrapper over `RulesEngine.reveal_until_matching`.

    ``count`` may be the ``"x"`` sentinel (`_substitute_x`). Documented
    simplification for Open the Way: the printed "X can't be greater than
    the number of players in the game" cap is not enforced (the caster
    chooses X and has no reason to over-announce it)."""

    def __init__(
        self,
        criteria: Any = "land",
        count: Any = 1,
        hit_destination: str = "battlefield",
        rest_destination: str = "library_bottom_random",
        tapped: bool = False,
        scope: Optional[str] = None,
        source: Optional["GameObject"] = None,
        entry_choices: bool = False,
        placed_effects: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        super().__init__(source)
        self.criteria = criteria
        self.count = count
        self.hit_destination = hit_destination
        self.rest_destination = rest_destination
        self.tapped = bool(tapped)
        #: ``"each_opponent"`` — "each opponent reveals cards from the top of their library until …" (Consuming
        #: Aberration): every opponent reveals from their *own* library. ``None`` is the controller's.
        self.scope = scope
        self.entry_choices = entry_choices
        self.placed_effects = list(placed_effects or [])

    def _build_placed_effects(self) -> list[GameEffect]:
        """RULE 603.7: riders on the placed cards ("sacrifice those lands at the beginning of your next end step")
        are built into live effects here; the batch frame carries them as state, not as Python callbacks."""
        if not self.placed_effects:
            return []
        from .composition import _build
        return _build(self.placed_effects, self.source)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        revealers = [player]
        if self.scope == "each_opponent":
            revealers = [p for p in context.state.players if p.id != player.id and not p.has_lost]
        # An `effect_amounts` operand ({"kind": "sacrificed_this_way"} -- Empty the Laboratory) is measured now (RULE 608.2h).
        count = self._measured(self.count, context, targets)
        count = count if isinstance(count, int) else 0
        for revealer in revealers:
            hits = context.engine.reveal_until_matching(
                revealer, self.criteria, count=count,
                hit_destination=self.hit_destination,
                rest_destination=self.rest_destination, tapped=self.tapped,
                entry_choices=self.entry_choices,
                after_effects=self._build_placed_effects(), source=self.source,
            )
            if self.hit_destination == "library_bottom_random":
                context.revealed_card = hits[0] if hits else None


class ExileCreaturesRevealThatManyEffect(GameEffect):
    """"Exile all creatures you control, then reveal cards from the top of your library until you reveal that many
    creature cards. Put all creature cards revealed this way onto the battlefield, then shuffle the rest of the revealed
    cards into your library." (Mass Polymorph) — and, with ``delayed``, "Exile all creatures you control. At the beginning
    of the next end step, reveal … that many creature cards, …" (Synthetic Destiny).

    The count is read once, as the creatures are exiled (tokens included — they are creatures you control), and is baked
    into the reveal: immediately, or into a RULE 603.7 delayed trigger armed for the next end step
    (`CreateDelayedTriggerEffect`), which keeps the number after the spell has left the stack.
    """

    def __init__(self, delayed: bool = False, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.delayed = bool(delayed)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        mine = [o for o in context.state.battlefield if o.controller_id == player.id and o.is_creature]
        for obj in mine:
            context.exile(obj)
        count = len(mine)
        if count <= 0:
            return
        reveal = {"type": "reveal_until", "params": {
            "criteria": {"type": "Creature"}, "count": count,
            "hit_destination": "battlefield", "rest_destination": "library_shuffled",
        }}
        if not self.delayed:
            context.engine.reveal_until_matching(
                player, reveal["params"]["criteria"], count=count, hit_destination="battlefield",
                rest_destination="library_shuffled",
            )
            return
        CreateDelayedTriggerEffect(
            step="end", scope="any", effects=[reveal], source=self.source,
            description=f"Synthetic Destiny: bis zu {count} Kreaturenkarten aufdecken und ins Spiel bringen",
        ).apply(context, None)


class ReplaceTargetWithRevealedEffect(GameEffect):
    """"Exile another target planeswalker or creature you control. Reveal cards from the top of your library until you
    reveal a creature or planeswalker card. Put that card onto the battlefield and the rest on the bottom of your library
    in a random order." (Jace, Multiverse Architect's −3) / "Put target creature on the bottom of its owner's library. That
    creature's controller reveals cards from the top of their library until they reveal a creature card. The player puts
    that card onto the battlefield and the rest on the bottom of their library in any order." (Proteus Staff).

    ``removal`` is how the target leaves (``"exile"`` or ``"bottom"`` of its owner's library); ``revealer`` is who reveals
    (``"controller"`` of this ability, or the ``"target_controller"`` as it was before the target left). ``criteria`` is a
    `card_query` dict. ``rest_order="any"`` prepares entry choices before offering the revealer's bottom order.
    """

    def __init__(
        self, target_kind: str = "creature", removal: str = "exile", revealer: str = "controller",
        criteria: Any = None, source: Optional["GameObject"] = None, rest_order: str = "random",
    ) -> None:
        super().__init__(source)
        self.removal = removal if removal in ("exile", "bottom") else "exile"
        self.revealer = revealer if revealer in ("controller", "target_controller") else "controller"
        self.criteria = criteria if criteria is not None else {"type": "Creature"}
        self.target_spec = TargetSpec(kind=target_kind)
        self.rest_order = rest_order

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = targets[0] if targets else None
        if target is None:
            return
        revealer_id = target.controller_id if self.revealer == "target_controller" else getattr(
            self.source, "controller_id", None
        )
        if self.removal == "bottom":
            context.return_to_library(target, "bottom")
        else:
            context.exile(target)
        try:
            revealer = context.state.player_by_id(revealer_id)
        except (KeyError, ValueError):
            return
        if self.rest_order == "any":
            from ...models.cards import card_query
            from .battlefield_batches import BattlefieldBatchEffect

            hits, rest = [], []
            for obj in reversed(list(revealer.library)):
                context.state.fire_event(GameEvent(EventType.REVEAL, player_id=revealer.id,
                    instance_id=obj.instance_id, object=obj.name, from_zone="library"))
                if card_query.matches(obj.characteristic_card(), self.criteria):
                    hits.append(obj.instance_id)
                    break
                rest.append(obj.instance_id)
            _apply_effects_partitioned([
                BattlefieldBatchEffect(hits, revealer.id, self.source),
                _OrderRevealedBottomEffect(rest, revealer.id, self.source),
            ], context, None, None, source=self.source)
            return
        context.engine.reveal_until_matching(
            revealer, self.criteria, count=1, hit_destination="battlefield", rest_destination="library_bottom_random",
        )


class _OrderRevealedBottomEffect(GameEffect):
    def __init__(self, ids, player_id, source=None):
        super().__init__(source)
        self.ids, self.player_id = list(ids), player_id

    def apply(self, context, targets=None):
        player = context.state.player_by_id(self.player_id)
        ids = [iid for iid in self.ids if any(obj.instance_id == iid for obj in player.library)]
        context.engine._advance_look_top_select(player, ids, [], "library_bottom", "any")


class RevealOpponentLibraryStealEffect(GameEffect):
    """"Target opponent reveals cards from the top of their library until they reveal a historic permanent card. You put
    that card onto the battlefield under your control and lose life equal to that permanent's mana value. That player
    puts the rest of the revealed cards on the bottom of their library in a random order." (Jhoira, Weatherlight Corsair)

    The hit is taken from the *opponent's* library but enters under this ability's controller (RULE 110.2); the life loss
    reads the card's mana value as it was revealed. The printed random bottom order is preserved.
    """

    def __init__(self, criteria: Any = None, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.criteria = criteria if criteria is not None else {}
        self.target_spec = TargetSpec(kind="opponent")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        import random

        from ...models.cards import card_query

        opponent = targets[0] if targets else None
        me = _controller_of(self.source, context)
        if opponent is None or me is None:
            return
        revealed: list[Any] = []
        hit = None
        while opponent.library and hit is None:
            obj = opponent.library[-1]
            revealed.append(obj)
            context.state.fire_event(
                GameEvent(EventType.REVEAL, player_id=opponent.id, object=obj.name,
                          instance_id=obj.instance_id, from_zone="library")
            )
            opponent.library.pop()
            if card_query.matches(obj.card, self.criteria) and not (obj.card.is_instant or obj.card.is_sorcery):
                hit = obj
        rest = [o for o in revealed if o is not hit]
        random.shuffle(rest)
        for obj in rest:
            obj.zone = Zone.LIBRARY
            opponent.library.insert(0, obj)
        if hit is None:
            return
        hit.controller_id = me.id
        context.engine._put_searched_card(me, hit, "battlefield")
        mana_value = int(getattr(hit, "mana_value", 0) or 0)
        if mana_value > 0:
            context.lose_life(me, mana_value)


class OwnerChoosesLibraryPositionEffect(GameEffect):
    """"The owner of up to one other target nonland permanent puts it on their choice of the top or bottom of their
    library." (Plan for All Outcomes) — RULE 401.4 puts the decision with the target's *owner*, so a one-option
    `library_position` choice is opened for them (`RulesEngine._request_library_position`).

    ``chooser="controller"`` is the "put it on **your** choice of the top or bottom of its owner's library" form
    (Not Forgotten, Arashin Sovereign): the ability's controller decides, the card still goes to its owner's library.
    ``target_kind=None`` is the self form (the source, wherever it now is — a dies trigger's card is in the graveyard,
    RULE 400.7); a printed "you may" is the trigger's own confirmation."""

    def __init__(
        self, target_kind: Optional[str] = "nonland_permanent", optional: bool = True, chooser: str = "owner",
        source: Optional["GameObject"] = None,
        top_depth: int = 1,
        previous_subject: bool = False,
    ) -> None:
        super().__init__(source)
        self.chooser = "controller" if chooser == "controller" else "owner"
        self.top_depth = max(1, int(top_depth))
        #: "Its owner puts it on their choice of the top or bottom of their library." after an earlier clause chose the
        #: creature (Power of Persuasion's 10-19 row): RULE 608.2c's referent, no target of its own.
        self.previous_subject = bool(previous_subject)
        self.self_target = target_kind is None and not self.previous_subject
        if not self.self_target and not self.previous_subject:
            self.target_spec = TargetSpec(kind=target_kind, optional=optional)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.previous_subject:
            target = next(iter(context.previous_targets), None)
        else:
            target = self.source if self.self_target else (targets[0] if targets else None)
        if getattr(target, "kind", None) == "spell" and getattr(target, "obj", None) is not None:
            target = target.obj  # a spell target is its `StackItem`
        if target is None:
            return
        try:
            owner = context.state.player_by_id(target.owner_id)
        except (KeyError, ValueError):
            return
        chooser = _controller_of(self.source, context) if self.chooser == "controller" else owner
        if chooser is None:
            return
        context.engine._request_library_position(chooser, target, top_depth=self.top_depth)


class ExileCreatureCardMakeSpiritEffect(GameEffect):
    """"You may exile target creature card from a graveyard. If you do, create a 1/1 white Spirit creature token with flying. Put a +1/+1
    counter on it if the exiled card's mana value is 4 or greater." (Summoner's Sending) — an optional target in any graveyard; the Spirit
    (and its counter, at ``min_mana_value_for_counter``) only if the exile actually happened ("if you do")."""

    def __init__(self, min_mana_value_for_counter: int = 4, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.min_mana_value_for_counter = int(min_mana_value_for_counter)
        self.target_spec = TargetSpec(kind="any_graveyard_creature", optional=True)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..binding.core import build_effects  # function-scoped: effects↔binder cycle
        from ...parser.oracle.spec import EffectSpec

        target = targets[0] if targets else None
        if target is None:
            return
        mana_value = int(getattr(target, "mana_value", 0) or 0)
        context.exile(target)
        if target.zone != Zone.EXILE:
            return
        params: dict[str, Any] = {
            "count": 1, "power": 1, "toughness": 1, "colors": ["W"], "subtypes": ["Spirit"], "keywords": ["flying"],
            "token_name": "Spirit",
        }
        if mana_value >= self.min_mana_value_for_counter:
            params["extra_counters"] = {"kind": "+1/+1", "count": 1}
        _apply_effects_partitioned(
            build_effects([EffectSpec("create_token", params)], self.source), context, None, None, source=self.source,
        )


def _offer_greatest_mana_value_creature(rules, frame):
    remaining = list(frame["remaining_player_ids"])
    selected = list(frame.get("selected", []))
    while remaining:
        player_id = remaining.pop(0)
        creatures = [o for o in rules.state.permanents_controlled_by(player_id) if o.is_creature]
        if not creatures:
            continue
        top = max(o.mana_value for o in creatures)
        tied = [o for o in creatures if o.mana_value == top]
        if len(tied) == 1:
            selected.append({"instance_id": tied[0].instance_id, "incarnation": tied[0].zone_incarnation})
            continue
        rules.open_choice({"kind": "greatest_mana_value_creature", "player_id": player_id,
                           "remaining_player_ids": remaining, "selected": selected,
                           "optional": False, "prompt": "Wähle eine Kreatur mit dem höchsten Manabetrag zum Zurücknehmen",
                           "options": [{"id": str(o.instance_id), "instance_id": o.instance_id,
                                        "incarnation": o.zone_incarnation, "label": o.name} for o in tied]})
        return
    # RULE 608.2d: all opponents choose before any chosen creature moves.
    with rules.state.simultaneous():
        for record in selected:
            obj = rules.state.find_object(record["instance_id"])
            if (obj is not None and obj in rules.state.battlefield
                    and obj.zone_incarnation == record["incarnation"]):
                rules.return_to_hand(obj)


@continuations.choice("greatest_mana_value_creature", answer=continuations.ANSWER_INT, rule="608.2d")
def _resume_greatest_mana_value_creature(rules, choice, answer):
    option = next((o for o in choice["options"] if o["instance_id"] == answer), None)
    if option is None:
        rules.open_choice(choice)
        raise ValueError("Choose a listed greatest-mana-value creature")
    _offer_greatest_mana_value_creature(rules, {**choice, "selected": [*choice["selected"], {
        "instance_id": answer, "incarnation": option["incarnation"],
    }]})


class EachOpponentReturnsGreatestManaValueCreatureEffect(GameEffect):
    """Valefor: each opponent chooses a greatest-mana-value creature; return them together."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            _offer_greatest_mana_value_creature(context.engine, {
                "remaining_player_ids": [p.id for p in context.state.living_players_apnap() if p.id != player.id],
                "selected": [],
            })


def _offer_meteor_permanent(rules, frame):
    remaining = list(frame["remaining_player_ids"])
    selected = list(frame["selected"])
    while remaining:
        opponent_id = remaining.pop(0)
        pool = [o for o in rules.state.permanents_controlled_by(opponent_id)
                if "artifact" in o.type_words or o.is_land]
        if not pool:
            continue
        rules.open_choice({**frame, "kind": "meteor_permanent", "optional": False,
                           "remaining_player_ids": remaining, "selected": selected,
                           "prompt": "Meteor: ein Artefakt oder Land dieses Gegners wählen",
                           "options": [{"id": str(o.instance_id), "instance_id": o.instance_id,
                                        "incarnation": o.zone_incarnation, "label": o.name} for o in pool]})
        return
    # RULE 608.2d: collect all choices before destroying the chosen group.
    with rules.state.simultaneous():
        for record in selected:
            obj = rules.state.find_object(record["instance_id"])
            if (obj is not None and obj in rules.state.battlefield
                    and obj.zone_incarnation == record["incarnation"]):
                rules.destroy(obj)


@continuations.choice("meteor_permanent", answer=continuations.ANSWER_INT, rule="608.2d")
def _resume_meteor_permanent(rules, choice, answer):
    option = next((o for o in choice["options"] if o["instance_id"] == answer), None)
    if option is None:
        rules.open_choice(choice)
        raise ValueError("Choose a listed artifact or land")
    _offer_meteor_permanent(rules, {**choice, "selected": [*choice["selected"], {
        "instance_id": answer, "incarnation": option["incarnation"],
    }]})


class DestroyArtifactOrLandPerOpponentEffect(GameEffect):
    """Meteor: its controller chooses one permanent per opponent, then destroys them together."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        me = _controller_of(self.source, context)
        if me is None:
            return
        _offer_meteor_permanent(context.engine, {
            "player_id": me.id,
            "remaining_player_ids": [p.id for p in context.state.living_players_apnap() if p.id != me.id],
            "selected": [],
        })


class ReturnTriggerSubjectToHandEffect(GameEffect):
    """"When that creature dies this turn, return that card to its owner's hand." (Together Forever) — the card the firing DIES event
    names (a turn-scoped trigger bound to the spell/ability, so it cannot read ``source``), moved from its owner's graveyard to their
    hand. Does nothing if the card has left the graveyard again (RULE 400.7: it would be a new object)."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        obj = context.state.find_object(event.get("instance_id"))
        if obj is None or obj.zone != Zone.GRAVEYARD:
            return
        context.return_from_graveyard(obj, "hand")


class ExpressiveIterationEffect(GameEffect):
    """"Look at the top three cards of your library. Put one of them into
    your hand, put one of them on the bottom of your library, and exile one
    of them. You may play the exiled card this turn." (Expressive Iteration,
    PAR-60.)

    Two interactive picks: the hand card (``"library_to_hand"``), then which
    of the remaining two to exile (``"choose_permanent"`` stamps the id,
    `expressive_iteration_exile_step` finishes — exile it with a
    this-turn play window, the last card to the bottom).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context) or context.active_player
        if player is None or not player.library:
            return
        top3 = list(reversed(player.library[-3:]))  # top-of-library first
        # Stashed on the state, not the source: a resolving *spell* has
        # already left the stack by the time `then_specs` run and cannot be
        # recovered by instance id (`_object_by_instance_id`).
        context.state._expressive_iteration_ids = [o.instance_id for o in top3]
        context.state._expressive_iteration_player = player.id
        context.engine._request_choose_objects(
            player, top3, "library_to_hand", count=1, optional=False,
            prompt="Expressive Iteration: eine Karte auf die Hand",
            source=self.source,
            then_specs=[{"type": "expressive_iteration_exile_step", "params": {}}],
        )


class ExpressiveIterationExileStepEffect(GameEffect):
    """``then_specs`` tail of `ExpressiveIterationEffect`: of the two cards
    left on top of the library, pick one to exile with a this-turn play
    window; the last goes to the bottom."""

    def _player(self, context: GameContext) -> Any:
        pid = getattr(context.state, "_expressive_iteration_player", None)
        if pid is not None:
            try:
                return context.state.player_by_id(pid)
            except (KeyError, ValueError):
                pass
        return _controller_of(self.source, context) or context.active_player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = self._player(context)
        ids = list(getattr(context.state, "_expressive_iteration_ids", None) or [])
        remaining = [
            o for o in (context.state.find_object(i) for i in ids)
            if o is not None and o.zone == Zone.LIBRARY
        ]
        if player is None or not remaining:
            return
        if len(remaining) == 1:
            ExpressiveIterationFinishEffect(source=self.source)._mark_playable(
                context, player, remaining[0]
            )
            context.state._expressive_iteration_ids = []
            return
        context.engine._request_choose_objects(
            player, remaining, "exile", count=1, optional=False,
            prompt="Expressive Iteration: eine Karte verbannen (diesen Zug spielbar)",
            source=self.source,
            then_specs=[{"type": "expressive_iteration_finish", "params": {}}],
        )


class ExpressiveIterationFinishEffect(GameEffect):
    """``then_specs`` tail of the exile pick: the ``"exile"`` action already
    moved the chosen card to exile and left it on ``context.previous_targets``
    — grant it a this-turn play window; the last library card to the bottom.
    """

    def _mark_playable(self, context: GameContext, player: Any, obj: "GameObject") -> None:
        if obj is None:
            return
        if obj.zone == Zone.LIBRARY:  # single-remaining shortcut path
            if obj in player.library:
                player.library.remove(obj)
            obj.zone = Zone.EXILE
            player.exile.append(obj)
            context.state.fire_event(GameEvent(
                EventType.EXILE, player_id=player.id, object=obj.name, from_zone="library",
            ))
        context.engine._grant_temp_play_permission(
            obj, player, "Expressive Iteration", True, None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        pid = getattr(context.state, "_expressive_iteration_player", None)
        try:
            player = context.state.player_by_id(pid) if pid is not None else None
        except (KeyError, ValueError):
            player = None
        player = player or context.active_player
        ids = list(getattr(context.state, "_expressive_iteration_ids", None) or [])
        context.state._expressive_iteration_ids = []
        prev = list(context.previous_targets or [])
        exiled = prev[0] if prev else None
        if exiled is not None:
            self._mark_playable(context, player, exiled)
        for o in (context.state.find_object(i) for i in ids):
            if o is not None and o is not exiled and o.zone == Zone.LIBRARY:
                if o in player.library:
                    player.library.remove(o)
                o.zone = Zone.LIBRARY
                player.library.insert(0, o)  # bottom


class PlarggAndNassariEffect(GameEffect):
    """"At the beginning of your upkeep, each player exiles cards from the
    top of their library until they exile a nonland card. An opponent
    chooses a nonland card exiled this way. You may cast up to two spells
    from among the other cards exiled this way without paying their mana
    costs." (Plargg and Nassari, PAR-60.)

    Documented simplification: "an opponent chooses a nonland card exiled
    this way" is auto-resolved — the highest-mana-value nonland exiled is
    the one denied; up to two of the remaining nonland cards (highest mana
    value first) get a this-turn free-cast window.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        cid = getattr(self.source, "controller_id", None)
        name = self.source.name if self.source is not None else "Plargg and Nassari"
        nonlands: list[GameObject] = []
        for player in list(context.state.players):
            while player.library:
                top = player.library.pop()
                top.zone = Zone.EXILE
                player.exile.append(top)
                context.state.fire_event(GameEvent(
                    EventType.EXILE, player_id=player.id, object=top.name,
                    from_zone="library",
                ))
                if not top.card.is_land:
                    nonlands.append(top)
                    break
        if not nonlands:
            return
        nonlands.sort(
            key=lambda o: int(getattr(o, "mana_value", 0) or 0), reverse=True,
        )
        denied = nonlands[0]
        castable = [o for o in nonlands[1:] if not o.card.is_land][:2]
        try:
            caster = context.state.player_by_id(cid) if cid is not None else None
        except (KeyError, ValueError):
            caster = None
        for o in castable:
            holder = caster or context.state.player_by_id(o.owner_id)
            context.engine._grant_temp_play_permission(o, holder, name, True, None)
            context.state.free_cast_instance_ids.add(o.instance_id)
        _ = denied  # stays exiled with no permission


class AbstractPerformanceEffect(GameEffect):
    """"Exile the top four cards of your library in a face-down pile, then
    exile the top four cards of your library in a face-up pile. An opponent
    chooses one of those piles. Put that pile into your graveyard. Look at
    the cards in the other pile. You may cast a spell from among them
    without paying its mana cost. Put the rest into your hand." (Abstract
    Performance, PAR-60.)

    Documented simplification: "an opponent chooses one of those piles" is
    auto-resolved — the pile with the higher total mana value goes to your
    graveyard (the denial an opponent would pick). From the kept pile, the
    highest-mana-value non-land card gets a this-turn free-cast window; the
    rest go to your hand.
    """

    _PILE = 4

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return

        def _take(n: int) -> list[GameObject]:
            out: list[GameObject] = []
            for _ in range(n):
                if not player.library:
                    break
                out.append(player.library.pop())
            return out

        pile_a = _take(self._PILE)
        pile_b = _take(self._PILE)
        if not pile_a and not pile_b:
            return

        def _mv(pile: list[GameObject]) -> int:
            return sum(int(getattr(o, "mana_value", 0) or 0) for o in pile)

        to_graveyard, kept = (
            (pile_a, pile_b) if _mv(pile_a) >= _mv(pile_b) else (pile_b, pile_a)
        )
        for o in to_graveyard:
            context.engine._move_to_graveyard(o)  # RULE 614.1: the pile is put into the graveyard
        spells = sorted(
            (o for o in kept if not o.card.is_land),
            key=lambda o: int(getattr(o, "mana_value", 0) or 0),
            reverse=True,
        )
        free = spells[0] if spells else None
        name = self.source.name if self.source is not None else "Abstract Performance"
        for o in kept:
            if o is free:
                o.zone = Zone.EXILE
                player.exile.append(o)
                context.state.fire_event(GameEvent(
                    EventType.EXILE, player_id=player.id, object=o.name, from_zone="library",
                ))
                context.engine._grant_temp_play_permission(o, player, name, True, None)
                context.state.free_cast_instance_ids.add(o.instance_id)
            else:
                o.zone = Zone.HAND
                player.hand.append(o)


class DanceWithCalamityEffect(GameEffect):
    """"Shuffle your library. As many times as you choose, you may exile the
    top card of your library. If the total mana value of the cards exiled
    this way is 13 or less, you may cast any number of spells from among
    those cards without paying their mana costs." (Dance with Calamity,
    PAR-60.)

    Documented simplification: the "as many times as you choose" gamble is
    auto-resolved greedily — exile from the top while the running total mana
    value stays ``<= budget``, stop before the first card that would exceed
    it — rather than an interactive stop/continue loop. Every non-land card
    exiled this way gets a this-turn free-cast window from exile.
    """

    _BUDGET = 13  # RULE-neutral: the printed threshold.

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine.shuffle_library(player)
        total = 0
        name = self.source.name if self.source is not None else "Dance with Calamity"
        while player.library:
            top = player.library[-1]
            mv = int(getattr(top, "mana_value", 0) or 0)
            if total + mv > self._BUDGET:
                break
            total += mv
            player.library.pop()
            top.zone = Zone.EXILE
            player.exile.append(top)
            context.state.fire_event(GameEvent(
                EventType.EXILE, player_id=player.id, object=top.name, from_zone="library",
            ))
            if not top.card.is_land:
                context.engine._grant_temp_play_permission(top, player, name, True, None)
                context.state.free_cast_instance_ids.add(top.instance_id)


class BudgetDigOntoBattlefieldEffect(GameEffect):
    """"Look at the top N cards of your library. Put any number of nonland
    permanent cards with total mana value M or less from among them onto the
    battlefield. Put the rest on the bottom of your library in a random
    order." (Ao, the Dawn Sky's first mode, PAR-60.)

    Documented simplification: "any number … with total mana value M or
    less" is auto-resolved greedily — take nonland permanent cards
    cheapest-first while the running total stays within ``budget`` — rather
    than an interactive multi-pick.
    """

    def __init__(
        self, look: int = 7, budget: int = 4, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.look = int(look)
        self.budget = int(budget)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        import random

        player = _controller_of(self.source, context)
        if player is None or not player.library:
            return
        looked = []
        for _ in range(min(self.look, len(player.library))):
            obj = player.library[-1]
            context.state.reveal_card(obj, player.id)
            looked.append(player.library.pop())
        cands = sorted(
            (o for o in looked if _is_permanent_card_obj(o) and not o.card.is_land),
            key=lambda o: int(getattr(o, "mana_value", 0) or 0),
        )
        taken: list[GameObject] = []
        total = 0
        for o in cands:
            mv = int(getattr(o, "mana_value", 0) or 0)
            if total + mv <= self.budget:
                total += mv
                taken.append(o)
        for o in taken:
            context.engine._put_searched_card(player, o, "battlefield")
        rest = [o for o in looked if o not in taken]
        random.shuffle(rest)
        for o in rest:
            o.zone = Zone.LIBRARY
            player.library.insert(0, o)
        context.recompute()


def _is_permanent_card_obj(obj: Any) -> bool:
    card = getattr(obj, "card", None)
    return card is not None and is_permanent_card(card)  # RULE 110.4


# ===========================================================================
# PAR-60 round 4 (waves 97-103) — the last Secrets of Strixhaven cards, each
# reducible to an existing primitive + a small extension or a documented
# simplification (per the user's read that "the last cards … have mainly a
# generalization for existing effects or a combination of mechanics that
# already exist").
# ===========================================================================


class Base0CombatDamageFractalEffect(GameEffect):
    """Primo, the Unbounded's second ability — "Whenever one or more
    creatures you control with base power 0 deal combat damage to a player,
    create a 0/0 green and blue Fractal creature token. Put a number of
    +1/+1 counters on it equal to the damage dealt."

    The base-power-0 filter is the trigger's per-contributor ``base_power``
    filter (PAR-131). This effect reads `EventType.CREATURES_DEALT_COMBAT_
    DAMAGE_TO_PLAYER`'s ``base_power_0_amount`` (stamped by
    `combat_mixin._apply_combat_damage`) for the counter count — the combat
    damage those base-power-0 creatures dealt to that player this step.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...services.token_database import synthesize_token_card

        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        event = context.trigger_event or {}
        n = int(event.get("base_power_0_amount") or event.get("amount") or 0)
        card = synthesize_token_card(
            "Fractal", power=0, toughness=0, colors=["G", "U"], subtypes=["Fractal"],
        )
        made = context.create_token(cid, card, 1)
        for tok in made or []:
            if n > 0:
                context.add_counters(tok, n, "+1/+1", source=self.source)
        context.recompute()


class DoubleCastXEffect(GameEffect):
    """Unbound Flourishing's first ability — "Whenever you cast a permanent
    spell with a mana cost that contains {X}, double the value of X."

    Finds the just-cast spell's `StackItem` (via the SPELL_CAST event's
    ``instance_id``) and doubles its announced X (RULE 107.3-adjacent) so
    the spell's own resolution — X entering counters, an X/X body, X tokens
    — sees 2X.

    Documented simplification: the trigger fires for every {X} spell you
    cast; this effect no-ops unless the spell is a *permanent* spell (the
    clause's own scope), and doubles the value on the stack item already
    announced rather than as a RULE 614 cast-announcement replacement —
    the same board state for every permanent spell in scope.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        iid = event.get("instance_id")
        if iid is None:
            return
        for item in list(context.state.stack):
            obj = getattr(item, "obj", None)
            if obj is None or obj.instance_id != iid:
                continue
            if not _is_permanent_card_obj(obj):
                return
            if getattr(item, "x", 0):
                item.x = int(item.x) * 2
            if getattr(obj, "x_paid", 0):
                obj.x_paid = int(obj.x_paid) * 2
            return


class MirrorwingCopyEffect(GameEffect):
    """Mirrorwing Dragon — "Whenever a player casts an instant or sorcery
    spell that targets only this creature, that player copies that spell for
    each other creature they control that the spell could target. Each copy
    targets a different one of those creatures."

    Reuses `RulesEngine.copy_spell` once per creature with a per-copy
    ``new_targets`` list — the "each copy targets a different one" clause
    that `CopySpellEffect`'s shared-``new_targets`` path can't express on
    its own.

    Documented simplification: "that the spell could target" is read as
    "every other creature that player controls" — the per-copy legality
    re-check against the copied spell's own `TargetSpec` is skipped, which
    is exact for the common "target creature"/"any target" burn and pump
    Mirrorwing is built around.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        event = context.trigger_event or {}
        iid = event.get("instance_id")
        item = None
        for entry in list(context.state.stack):
            if getattr(entry, "obj", None) is not None and entry.obj.instance_id == iid:
                item = entry
                break
        if item is None:
            return
        # "targets only this creature": every target of the spell is this
        # permanent, and there is at least one.
        tgts = list(getattr(item, "targets", []) or [])

        def _tid(t: Any) -> Any:
            return t.get("instance_id") if isinstance(t, dict) else getattr(t, "instance_id", None)

        if not tgts or any(_tid(t) != self.source.instance_id for t in tgts):
            return
        caster_id = event.get("player_id") or getattr(item, "controller_id", None)
        if caster_id is None:
            return
        others = [
            o for o in context.state.permanents_controlled_by(caster_id)
            if o.is_creature and o.instance_id != self.source.instance_id
        ]
        for creature in others:
            context.engine.copy_spell(item, caster_id, 1, [creature])


class NilsEndStepCountersEffect(GameEffect):
    """Nils, Discipline Enforcer's first ability — "At the beginning of your
    end step, for each player, put a +1/+1 counter on up to one target
    creature that player controls."

    Documented simplification: "up to one target creature that player
    controls" is auto-resolved per player rather than an interactive pick —
    Nils's controller would spread counters to grow their own board and to
    load opponents' best attackers with the (clause-2) attack tax, so the
    pick is that player's highest-power creature.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        for player in list(context.state.players):
            creatures = [
                o for o in context.state.permanents_controlled_by(player.id) if o.is_creature
            ]
            if not creatures:
                continue
            pick = max(creatures, key=lambda o: int(o.power or 0))
            context.add_counters(pick, 1, "+1/+1", source=self.source)
        context.recompute()


class IntermediateChirographyL3Effect(GameEffect):
    """Intermediate Chirography's level-3 body — "At the beginning of each
    end step, if a modified creature died under your control this turn,
    create a 2/1 white and black Inkling creature token with flying."

    Self-gates on `GameState.modified_creatures_died_this_turn` (a
    ``creatures_died_this_turn`` sibling), the same inline-gate idiom
    `ZimoneAllQuestioningEndStepEffect` uses rather than a `static_
    conditions` intervening-if. Fires at every player's end step (no
    ``phase_relation``); the level-3 gate is on the trigger.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...services.token_database import synthesize_token_card

        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        if context.state.modified_creatures_died_this_turn.get(cid, 0) <= 0:
            return
        card = synthesize_token_card(
            "Inkling", power=2, toughness=1, colors=["W", "B"],
            subtypes=["Inkling"], keywords=["Flying"],
        )
        context.create_token(cid, card, 1)


class AdvancedReconstructionL1Effect(GameEffect):
    """Advanced Reconstruction's level-1 body — "At the beginning of your
    first main phase, mill a card, then exile a card from your graveyard at
    random. You may play the exiled card this turn."

    Mill + a uniformly-random graveyard pick + `RulesEngine._grant_temp_
    play_permission` (a normal-cost "you may play this" window, not a free
    cast).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        import random

        player = _controller_of(self.source, context)
        if player is None:
            return
        context.mill(player, 1)
        if not player.graveyard:
            return
        pick = random.choice(list(player.graveyard))
        context.exile(pick)
        name = self.source.name if self.source is not None else "Advanced Reconstruction"
        context.engine._grant_temp_play_permission(pick, player, name, True, None)


class AnimistsAwakeningEffect(GameEffect):
    """"Reveal the top X cards of your library. Put all land cards from among
    them onto the battlefield tapped and the rest on the bottom of your
    library in a random order. Spell mastery — If there are two or more
    instant and/or sorcery cards in your graveyard, untap those lands."
    (Animist's Awakening, PAR-60.)

    ``count`` accepts the ``"x"`` sentinel `_substitute_x` rewrites with the
    announced {X}. Distinct from `RevealUntilMatchingEffect` (reveal *until*
    N hits): this reveals a *fixed* X and takes *every* land among them.
    """

    #: RULE 702.101a — spell mastery threshold.
    _SPELL_MASTERY_MIN = 2

    def __init__(self, count: Any = "x", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        import random

        player = _controller_of(self.source, context)
        if player is None:
            return
        count = self.count if isinstance(self.count, int) else 0
        if count <= 0 or not player.library:
            return
        revealed: list[GameObject] = []
        for _ in range(count):
            if not player.library:
                break
            obj = player.library[-1]
            context.state.reveal_card(obj, player.id)
            player.library.pop()
            revealed.append(obj)
        lands = [o for o in revealed if o.card.is_land]
        rest = [o for o in revealed if o not in lands]
        placed: list[GameObject] = []
        for land in lands:
            context.engine._put_searched_card(player, land, "battlefield_tapped")
            placed.append(land)
        random.shuffle(rest)
        for o in rest:
            o.zone = Zone.LIBRARY
            player.library.insert(0, o)  # bottom
        # spell mastery
        is_count = sum(
            1 for c in player.graveyard
            if getattr(c.card, "is_instant", False) or getattr(c.card, "is_sorcery", False)
        )
        if is_count >= self._SPELL_MASTERY_MIN:
            for land in placed:
                context.set_tapped(land, tapped=False)


class DescendantsFurySacrificeEffect(GameEffect):
    """Descendants' Fury triggered ability (MEC-72).

    Prompts the controller with an optional choice to sacrifice one of the
    creatures that dealt combat damage to a player.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        event = context.trigger_event
        contributor_ids = event.get("contributor_ids") if event else []
        candidates = [
            context.state.find_object(iid)
            for iid in contributor_ids
        ]
        candidates = [
            c for c in candidates
            if c is not None and c in context.state.battlefield and c.controller_id == player.id
        ]
        if not candidates:
            return
        context.engine._request_choose_objects(
            player,
            candidates,
            action="sacrifice_for_descendants_fury",
            count=1,
            optional=True,
            prompt="Kreatur für Nachfahrenzorn opfern",
            source=self.source,
        )


#: `card_query`'s ``shares_creature_type_with`` placeholders `InspectTopChooseEffect._resolved_criteria` resolves
#: ("shares a creature type with it" = the ability's own source; "... with that creature" = the trigger's creature).
SHARED_TYPE_SOURCE = "source"
SHARED_TYPE_TRIGGER_CREATURE = "trigger_creature"


class InspectTopChooseEffect(GameEffect):
    """Bounded top-N library inspect and filtered pick (MEC-72).

    Inspects top N cards of the library, offers a filtered choice, and puts
    the rest to rest_destination (Eclipsed Flamekin, Cream of the Crop,
    Cavalier of Thorns).

    ``max_picks_if_teamwork`` (MEC-85, Earth's Mightiest Heroes — "You may
    put a creature card from among them onto the battlefield. If this
    spell was cast using teamwork, put any number of creature cards from
    among them onto the battlefield instead.") overrides ``max_picks``
    (the printed cap, 1) the same override-not-additive way `DealDamage
    Effect.amount_if_teamwork` overrides its own ``amount`` — read here,
    not in `RulesEngine.inspect_top_n_choose` itself, so that method stays
    a plain "how many" knob with no Teamwork knowledge of its own. Unlike
    `TargetSpec.unless_flag` (Cruel Alliance/Too Evil to Stay Dead's own
    RULE 115 target-filter gate), there's no target here to offer early —
    "a creature card from among them" is a library-zone pick made after
    the spell has already fully resolved onto the stack, so reading the
    real, final `GameObject.teamwork_paid` at `apply()` time (like
    `amount_if_teamwork`) is correct, not just convenient.
    """

    def __init__(
        self,
        count: Union[int, str] = 1,
        action: str = "library_to_hand",
        filter: Optional[dict[str, Any]] = None,
        rest_destination: str = "library_bottom_random",
        optional: bool = False,
        prompt: str = "Wähle eine Karte",
        decline_leaves_untouched: bool = False,
        max_picks: Union[int, str] = 1,
        max_picks_if_teamwork: Optional[int] = None,
        distinct_card_types: bool = False,
        pick_slots: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
        criteria: Optional[dict[str, Any]] = None,
        else_effects: Optional[list[dict[str, Any]]] = None,
        placed_effects: Optional[list[dict[str, Any]]] = None,
        reveal: bool = False,
        entry_counters: Optional[dict[str, int]] = None,
        entry_specs: Optional[list[dict]] = None,
    ) -> None:
        super().__init__(source)
        self.reveal = bool(reveal)
        self.entry_counters = dict(entry_counters or {})
        self.entry_specs = list(entry_specs or [])
        #: PAR-152: instructions about the card(s) picked ("Until your next turn, it gains trample if you control a
        #: Dwarf…", Doors of Durin) — run once something was picked, with the pick as their "it"
        #: (`_apply_choose_objects_tail`'s `previous_targets`).
        self.placed_effects = list(placed_effects or [])
        #: PAR-144: a `models.cards.card_query` dict ("a creature or land card", "a card with
        #: mana value X or less") — named ``criteria`` so `RulesEngine._substitute_x` rewrites its
        #: ``"x"`` mana-value bound like every other criteria-carrying effect's.
        self.criteria = criteria
        #: PAR-144: serialized `EffectSpec` dicts run when nothing was picked ("if you didn't put
        #: a card into your hand this way, draw a card").
        self.else_effects = else_effects
        self.count = count
        self.action = action
        self.filter = filter
        self.rest_destination = rest_destination
        self.optional = optional
        self.prompt = prompt
        self.decline_leaves_untouched = decline_leaves_untouched
        self.max_picks = max_picks
        self.max_picks_if_teamwork = max_picks_if_teamwork
        #: "For each card type, you may put a card of that type from among them into your hand." (Atraxa,
        #: Grand Unifier) — each pick represents a different card type; multi-type cards may
        #: share types when a distinct assignment exists (`RulesEngine._resume_choose_objects`).
        self.distinct_card_types = bool(distinct_card_types)
        #: "A Cleric card, a Rogue card, and/or a Wizard card" (Harper Recruiter): each pick fills a different slot, each
        #: slot a `card_query` ``criteria`` dict (`RulesEngine._pick_labels`); the pool is ``criteria`` (their union).
        self.pick_slots = [{"criteria": dict(slot)} for slot in (pick_slots or [])] or None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        max_picks = self.max_picks
        if self.max_picks_if_teamwork is not None and bool(getattr(self.source, "teamwork_paid", False)):
            max_picks = self.max_picks_if_teamwork
        count = self._measured(self.count, context, targets)
        criteria = self._resolved_criteria(context)
        context.engine.inspect_top_n_choose(
            player,
            count=count,
            action=self.action,
            filter_criteria=self.filter,
            rest_destination=self.rest_destination,
            optional=self.optional,
            prompt=self.prompt,
            source=self.source,
            decline_leaves_untouched=self.decline_leaves_untouched,
            max_picks=max_picks,
            criteria=criteria,
            else_specs=self.else_effects,
            distinct_card_types=self.distinct_card_types, pick_slots=self.pick_slots,
            then_specs=self.placed_effects or None,
            reveal=self.reveal, entry_counters=self.entry_counters, entry_specs=self.entry_specs,
        )

    def _resolved_criteria(self, context: Optional[GameContext] = None) -> Optional[dict[str, Any]]:
        """``criteria`` with any mana-value bound `_substitute_x` did not reach bound to the
        source's own announced X — a triggered ability ("when you cast this spell, reveal the
        top X cards … mana value X or less", Genesis Hydra) never had an X of its own."""
        if not self.criteria:
            return None
        resolved = dict(self.criteria)
        for key in ("max_mana_value", "min_mana_value"):
            if resolved.get(key) in ("x", "source_x_paid"):
                resolved[key] = int(getattr(self.source, "x_paid", 0) or 0)
            elif resolved.get(key) == "lands_you_control" and context is not None:
                # "…a creature card with mana value less than or equal to the number of lands you control"
                # (Loot, Exuberant Explorer) — counted as the ability resolves.
                from .. import continuous  # function-scoped: continuous imports effects' siblings

                resolved[key] = continuous.count_selector(
                    context.state, getattr(self.source, "controller_id", None), "lands_you_control",
                )
        # "…a creature card of the chosen type" (Herald's Horn) — the type picked as the source entered.
        chosen = getattr(self.source, "chosen_type", None) or "none_chosen"
        if resolved.get("type") == "chosen_type":
            resolved["type"] = chosen
        if "all_types" in resolved:
            resolved["all_types"] = [chosen if t == "chosen_type" else t for t in resolved["all_types"]]
        shared = resolved.get("shares_creature_type_with")
        if isinstance(shared, str) and context is not None:
            resolved["shares_creature_type_with"] = self._creature_types_of_reference(shared, context)
        return resolved

    def _creature_types_of_reference(self, reference: str, context: GameContext) -> list[str]:
        """RULE 205.3m: the creature types of "it" (this source) or "that creature" (the creature whose trigger fired),
        read through the layer-aware `continuous.derived_subtype_words` (a changeling has every creature type). A
        reference that is no longer an object has no types: nothing shares one with it."""
        from ...models.cards.creature_types import CREATURE_SUBTYPES
        from .. import continuous  # function-scoped: continuous imports effects' siblings

        if reference == SHARED_TYPE_SOURCE:
            obj = self.source
        else:
            event = context.trigger_event or {}
            instance_id = event.get("instance_id")
            obj = context.state.find_object(instance_id) if instance_id is not None else None
        if obj is None:
            return []
        continuous.recompute(context.state)  # RULE 613: read the layer-derived types ("is also a Cleric ...")
        return sorted(word for word in continuous.derived_subtype_words(obj) if word in CREATURE_SUBTYPES)


from .exile_sequences import BlinkEffect



register(globals())
