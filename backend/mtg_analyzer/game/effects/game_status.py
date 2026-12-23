"""Game status, permissions, and resolution-flow effects."""
from __future__ import annotations

from .core import GameEffect
from ._runtime import install, register
from .. import continuations

install(globals())


# ---------------------------------------------------------------------------
# SPECIAL: Win/loss overrides (docs/07 PART 9)
# ---------------------------------------------------------------------------


class WinGameEffect(GameEffect):
    """"You win the game." (RULE 104.2) — Jace, Wielder of Mysteries' "-8:
    Draw seven cards. Then if your library has no cards in it, you win the
    game." tail (``if_empty_library=True`` gates it on the caster's current
    library being empty; unconditional win-the-game clauses would pass
    ``False``, though no card in the pool needs that shape yet). Calls
    `RulesEngine.player_wins` — the ability's own controller wins outright.
    """

    def __init__(self, if_empty_library: bool = False, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.if_empty_library = if_empty_library

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        if self.if_empty_library and player.library:
            return
        context.engine.player_wins(player)


class GiftGiveEffect(GameEffect):
    """RULE 702.174b: "When this permanent enters, if its gift cost was paid, `<gift>`."

    The effect half of a permanent's Gift trigger (`binding.core._kw_gift` builds the trigger
    around it); an instant/sorcery gives its gift at the start of resolution instead
    (`RulesEngine.give_gift`, RULE 702.174j). The gift and its recipient are read off the
    source, where `GameEngine.cast_spell` stamped them.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is not None:
            context.engine.give_gift(self.source)


class BecomeMonarchEffect(GameEffect):
    """"[Player] become[s] the monarch." (RULE 726.1) — untargeted ("you
    become the monarch", Palace Jailer-shaped) by default; ``target_kind="player"``
    opts into a real RULE 115 target ("target player becomes the monarch",
    the Throne of the Damned-adjacent phrasing), mirroring `GainLifeEffect`.
    """

    def __init__(
        self,
        player: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        selector: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.player = player
        #: ``"event_player"``: "**that player** becomes the monarch" under a damage trigger (Starscream, Seeker
        #: Leader) — the firing event's hurt player (``target_id``), else its ``player_id``.
        self.selector = selector if selector == "event_player" else None
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.selector == "event_player":
            player = _event_player(context, key="target_id") or _event_player(context, key="player_id")
        else:
            player = self._resolve_target_or_controller(context, targets, explicit=self.player)
        if player is not None:
            context.become_monarch(player)


class TakeInitiativeEffect(GameEffect):
    """"[Player] take[s] the initiative." (RULE 727.1) — same untargeted/
    targeted split as `BecomeMonarchEffect`.

    All three of RULE 727.2's inherent abilities are live: the combat-damage
    steal, the upkeep venture, and "whenever a player takes the initiative,
    that player ventures into Undercity" — the last one fired off the
    `EventType.TOOK_INITIATIVE` `RulesEngine.take_initiative` announces, which
    is also why RULE 727.5's "taking the initiative while you already have
    it" still ventures.
    """

    def __init__(
        self,
        player: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.player = player
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = self._resolve_target_or_controller(context, targets, explicit=self.player)
        if player is not None:
            context.take_initiative(player)


class IncreaseSpeedEffect(GameEffect):
    """PAR-28 / RULE 702.179d: the sourceless inherent ability "Whenever one
    or more opponents lose life during your turn, if your speed is less than
    4, your speed increases by 1. This ability triggers only once each
    turn." — resolves by raising ``player``'s speed (capped at 4). Built
    fresh per firing by `RulesEngine._collect_inherent_triggers`, never bound
    to a permanent."""

    def __init__(self, player: Any = None, amount: int = 1,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.player = player
        self.amount = amount

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.player is not None:
            context.increase_speed(self.player, self.amount)


class BecomeSolvedEffect(GameEffect):
    """PAR-28 / RULE 720.3a/702.169: "this Case becomes solved." The
    resolution of the "To solve — [Condition]" end-step trigger, whose
    ``[condition]`` was checked as an intervening-if at trigger time
    (`effect_binder._trigger_condition`'s ``active_if`` predicate). Sets the
    persistent ``is_solved`` designation on the trigger's own source (RULE
    720.3b — kept until the Case leaves the battlefield), which every
    ``Solved —`` ability's ``source_solved`` gate then reads. The RULE 720.3a
    "and this Case is not solved" clause is the ``is_solved`` guard here;
    re-checking ``[condition]`` a second time at resolution (RULE 603.4) is
    left as a simplification — a Case's solve condition changing between its
    own end-step trigger and that trigger's resolution needs an empty stack
    plus another end-step effect, which no cached card sets up."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is not None and not getattr(src, "is_solved", False):
            src.is_solved = True
            state = getattr(context, "state", None)
            if state is not None:
                state.fire_event(
                    GameEvent(EventType.SOLVED, instance_id=src.instance_id,
                              controller_id=getattr(src, "controller_id", None))
                )


class GetCityBlessingEffect(GameEffect):
    """RULE 702.131a: Ascend's spell-ability form — "If you control ten or
    more permanents and you don't have the city's blessing, you get the
    city's blessing for the rest of the game." (the resolving instant/
    sorcery's own one-shot check).

    Ascend on a *permanent* (702.131b — "any time you control ten or more
    permanents…") is a continuous check instead, since the permanent must
    keep watching the board for as long as it's out there rather than
    checking once at resolution — see `RulesEngine._sba_check_ascend`, swept
    at SBA cadence like the day/night and Ring-bearer checks. This effect is
    only the spell form; both share `RulesEngine.get_city_blessing`'s
    idempotent flag-set (RULE 702.131c/d).
    """

    def __init__(self, player: Any = None, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.player = player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous  # avoid the continuous<->effects import cycle

        player = self.player or _controller_of(self.source, context)
        if player is None or player.has_city_blessing:
            return
        if continuous.count_selector(context.state, player.id, "permanents_you_control") >= 10:
            context.get_city_blessing(player)


class VentureIntoTheDungeonEffect(GameEffect):
    """"Venture into the dungeon." (RULE 701.49) — enter a dungeon, or move
    the venture marker one room down the one you're in.

    ``dungeon`` names RULE 701.49d's "venture into [quality]" variant
    ("venture into Undercity", RULE 727.2's own wording); ``None`` is the
    plain keyword action, which lets the player choose."""

    def __init__(
        self,
        dungeon: Optional[str] = None,
        player: Any = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.dungeon = dungeon
        self.player = player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = self.player or _controller_of(self.source, context)
        if player is not None:
            context.venture_into_the_dungeon(player, self.dungeon)


class CompleteDungeonEffect(GameEffect):
    """RULE 309.6/309.7: remove the completed dungeon card from the game.

    Appended by `RulesEngine._collect_dungeon_room_triggers` to a *bottommost*
    room's own ability, so it runs exactly when 309.6's condition first holds
    — "the venture marker is on the bottommost room and that dungeon isn't the
    source of a room ability that has triggered but not yet left the stack".
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.complete_dungeon(player)


class RadiationMillEffect(GameEffect):
    """RULE 729.1's rad-counter inherent ability: "that player mills a
    number of cards equal to the number of rad counters they have. For
    each nonland card milled this way, that player loses 1 life and
    removes one rad counter from themselves." Built fresh by
    `RulesEngine._collect_inherent_triggers` for whichever player's
    precombat main phase is beginning — no permanent hosts this ability,
    same shape as `BecomeMonarchEffect`/`TakeInitiativeEffect`. The count
    is read live at resolution time (not frozen at trigger time), matching
    the rule's present-tense "have".
    """

    def __init__(self, player: Any = None, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.player = player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = self.player
        if player is None:
            return
        count = player.counters.get("rad", 0)
        if count <= 0:
            return
        before = len(player.graveyard)
        context.mill(player, count)
        milled = player.graveyard[before:]
        nonland = sum(1 for obj in milled if not obj.is_land)
        if nonland:
            # RULE 729.1a: life lost "from radiation" refers to exactly this.
            context.lose_life(player, nonland, cause="radiation")
            context.add_player_counters(player, -nonland, "rad")


class CreateEmblemEffect(GameEffect):
    """"[Player] get[s] an emblem with '[ability]'." (RULE 114.2) — the
    quoted ability was already recursively parsed into a full nested
    `AbilitySpec` at parse time (`parser/oracle/catalogue/handlers.py`'s
    `_emblem_ability_spec`, the same recursive-`segment_line` idiom
    `static_handlers._quoted_ability_grant_effects` uses for an Aura/
    Equipment's quoted grant) and carried here as a plain JSON dict
    (``self.ability``) — still pure IR, nothing derived from card text has
    executed yet.

    Binding it into a live `TriggeredAbility`/`StaticAbility` happens once,
    at resolve time (`RulesEngine.create_emblem`), against a synthetic
    `Emblem` "source" rather than a real permanent (`models/emblem.py`) —
    an emblem has no permanent to attach to, so this can't happen at
    bind-on-load like every other ability.
    """

    def __init__(
        self,
        ability: Optional[dict] = None,
        player: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        abilities: Optional[list] = None,
        each_opponent: bool = False,
    ) -> None:
        super().__init__(source)
        #: A single ability dict, or (You Compleat Me — "an emblem with 'A'
        #: and 'B'") ``abilities`` a list of them for one emblem.
        self.ability = ability
        self.abilities = list(abilities) if abilities else None
        self.each_opponent = bool(each_opponent)
        self.player = player
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = self.player
        if player is None and self.target_spec is not None:
            player = targets[0] if targets else None
        if player is None:
            player = _controller_of(self.source, context)
        payload = self.abilities or self.ability
        if player is None or not payload:
            return
        if self.each_opponent:
            for opponent in context.state.players:
                if opponent.id != player.id and not opponent.has_lost:
                    context.create_emblem(opponent, payload)
            return
        context.create_emblem(player, payload)


class RequestChoosePlayerEffect(GameEffect):
    """"As this creature enters, choose a player." (Stuffy Doll) — opens
    `RulesEngine._request_choose_player`. ``opponents_only`` is "choose an opponent", ``then_effects`` the
    clauses that follow the pick and read it back through the ``chosen_player`` referent (Intellectual
    Offering's "You and that player each draw three cards").
    """

    def __init__(
        self, opponents_only: bool = False, then_effects: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.opponents_only = bool(opponents_only)
        self.then_effects = [dict(spec) for spec in (then_effects or [])]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        context.engine._request_choose_player(
            player, self.source, opponents_only=self.opponents_only, then_specs=self.then_effects,
        )


class SlithermuseEffect(GameEffect):
    """Slithermuse's non-targeting leaves trigger and live hand delta."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None and self.source is not None:
            context.engine._request_slithermuse_opponent(player, self.source)


class HauntEffect(GameEffect):
    """RULE 702.55a: exile this card haunting the chosen creature."""

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="creature")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets or [None])[0]
        if self.source is None or target is None or target.zone != Zone.BATTLEFIELD:
            return
        if self.source.zone not in (Zone.GRAVEYARD, Zone.BATTLEFIELD):
            return
        event = context.trigger_event or {}
        if event.get("instance_id") == self.source.instance_id and event.get("graveyard_incarnation") is not None:
            # RULE 400.7e: the dies trigger finds only the card just moved
            # to the graveyard, never a later incarnation of that card.
            if (self.source.zone != Zone.GRAVEYARD
                    or self.source.zone_incarnation != event["graveyard_incarnation"]):
                return
        elif (context.resolving_source_incarnation is not None
              and self.source.zone_incarnation != context.resolving_source_incarnation):
            return
        # RULE 611.2b: an ended haunted-control duration cannot restart
        # merely because another card starts haunting before the next SBA.
        context.engine._revert_source_bound_control()
        context.exile(self.source)
        self.source.haunting_instance_id = target.instance_id
        self.source.haunting_incarnation = target.zone_incarnation


class HauntLinkedDeathEffect(GameEffect):
    """The body of ``when the creature this card haunts dies``."""

    def __init__(self, effects: Optional[list[dict[str, Any]]] = None,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.effects = [dict(effect) for effect in (effects or [])]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        if (
            self.source is not None
            and self.source.zone == Zone.EXILE
            and getattr(self.source, "haunting_instance_id", None) == event.get("instance_id")
            and self.source.haunting_incarnation == event.get("graveyard_incarnation", -1) - 1
        ):
            context.engine._apply_effect_specs(self.effects, self.source)


class CastGraveyardInstantSorceryFreeExileEffect(GameEffect):
    """Impulsivity's targeted free-cast window plus exile rider.

    ``pick=True`` is the untargeted sibling ("you may cast an instant or sorcery spell from your graveyard with mana
    value 4 or less without paying its mana cost. If that spell would be put into your graveyard, exile it instead.",
    Diviner of Mist): the controller chooses on resolution among their own graveyard's instant/sorcery cards
    (``max_mana_value`` caps them) and the pick takes the same exile-then-free-cast-window route as the targeted form.
    """

    def __init__(
        self, source: Optional["GameObject"] = None, pick: bool = False, max_mana_value: Optional[int] = None,
        target_kind: str = "any_graveyard_instant_or_sorcery",
        free: bool = True, exile_instead: bool = True, mana_wildcard: Optional[str] = None,
        pool_zones: Optional[list[str]] = None, max_casts: Optional[int] = None,
        total_mana_value_max: Optional[int] = None,
    ) -> None:
        super().__init__(source)
        #: Invoke Calamity ("cast up to two instant and/or sorcery spells with total mana value 6 or less from your
        #: graveyard and/or hand"): the untargeted ``pick`` offer over several of the controller's own zones, at most
        #: ``max_casts`` casts whose mana values add up to at most ``total_mana_value_max`` (RULE 601.2a, 608.2g).
        self.pool_zones = [z for z in (pool_zones or ["graveyard"]) if z in ("graveyard", "hand")]
        self.max_casts = None if max_casts is None else int(max_casts)
        self.total_mana_value_max = None if total_mana_value_max is None else int(total_mana_value_max)
        #: Tinybones, the Pickpocket ("you may cast target nonland permanent card from that player's graveyard, and mana of
        #: any type can be spent to cast that spell"): the targeted window with its own cost paid (RULE 118.9 is the
        #: default; ``free`` False pays the mana cost), no exile rider (RULE 614.1 applies only where printed) and a
        #: ``mana_wildcard`` spend permission (RULE 609.4).
        self.free = bool(free)
        self.exile_instead = bool(exile_instead)
        self.mana_wildcard = mana_wildcard
        self.pick = bool(pick)
        self.max_mana_value = None if max_mana_value is None else int(max_mana_value)
        #: "…cast target instant card from **your** graveyard…" (Torrential Gearhulk) narrows Impulsivity's target.
        self.target_spec = None if self.pick else TargetSpec(kind=target_kind)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        if self.pick:
            candidates = [
                o for zone in self.pool_zones for o in getattr(player, zone)
                if (o.card.is_instant or o.card.is_sorcery)
                and (self.max_mana_value is None or o.mana_value <= self.max_mana_value)
            ]
            if candidates:
                context.engine._request_resolution_play(
                    player, candidates, zone=self.pool_zones[0] if len(self.pool_zones) == 1 else self.pool_zones,
                    free=True, only_spells=True, exile_after_cast=True,
                    repeat=self.max_casts is not None and self.max_casts > 1, max_casts=self.max_casts,
                    mana_value_budget=self.total_mana_value_max,
                )
            return
        target = (targets or [None])[0]
        if target is None or target.zone != Zone.GRAVEYARD:
            return
        # The player, not the engine, chooses whether to cast and supplies
        # every RULE 115 target through the ordinary cast flow. The scoped
        # permission casts directly from the graveyard during resolution.
        context.engine._request_resolution_play(
            player, [target], zone="graveyard", free=self.free, only_spells=True, exile_after_cast=self.exile_instead,
            mana_wildcard=self.mana_wildcard,
        )


class DealDamageToChosenPlayerEffect(GameEffect):
    """"…it deals that much damage to the chosen player." (Stuffy Doll) —
    reads the firing `DAMAGE` event's own ``amount`` (the "that much" it
    was just dealt) against `GameObject.chosen_player_id`.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        player_id = getattr(self.source, "chosen_player_id", None)
        event = context.trigger_event
        if player_id is None or not event:
            return
        amount = int(event.get("amount") or 0)
        if amount <= 0:
            return
        try:
            player = context.state.player_by_id(player_id)
        except (KeyError, ValueError):
            return
        context.deal_damage(player, amount, self.source)


class RequestChooseCreatureTypeGrantEffect(GameEffect):
    """"When this creature enters, choose a creature type. <effect naming
    the chosen type>." (Selfless Safewright) — opens `RulesEngine.
    _request_choose_creature_type_grant`'s resolve-time type choice; see its
    docstring for why this needs its own primitive rather than RULE
    601.2b's as-it-enters `choose_creature_type_on_enter`.
    """

    def __init__(
        self,
        then_specs: Optional[list[dict]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.then_specs = list(then_specs or [])

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        context.engine._request_choose_creature_type_grant(player, self.source, self.then_specs)


class ChooseForSourceEffect(GameEffect):
    """PAR-203 / RULE 608.2d: "Choose a creature type." / "Choose a color." / "Choose a card name." as an
    instruction of a resolving spell or ability. Opens `RulesEngine._request_choose_for_source`; the answer is
    stamped on this effect's source and the clauses after it (a sibling ``seq`` that carries the ``$chosen_*``
    placeholders) read it back. ``kind`` is ``creature_type`` / ``color`` / ``card_name``; ``other_than`` lists the
    creature types a "...other than Wall" wording rules out, ``card_filter`` is a `card_query` filter for
    "a nonland card name"."""

    KINDS = ("creature_type", "color", "card_name", "basic_land_type", "land_type", "colors", "parity", "card_type")

    def __init__(
        self,
        kind: str = "creature_type",
        other_than: Optional[list[str]] = None,
        card_filter: Optional[dict] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        if kind not in self.KINDS:
            raise ValueError(f"unknown named choice {kind!r}")
        self.kind = kind
        self.other_than = list(other_than or [])
        self.card_filter = dict(card_filter) if card_filter else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        context.engine._request_choose_for_source(
            player, self.source, self.kind, self.other_than, self.card_filter,
        )


class GrantKeywordsToChosenTypeUntilEotEffect(GameEffect):
    """"Other permanents you control of that type gain hexproof and
    indestructible until end of turn." (Selfless Safewright) — "that type"
    is this effect's own source's `GameObject.chosen_type`, read live
    (set moments earlier in the same resolution by `RequestChooseCreature
    TypeGrantEffect`'s choice) rather than captured at bind time.
    """

    def __init__(
        self,
        keywords: Optional[list[str]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.keywords = list(keywords or [])

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        wanted = getattr(self.source, "chosen_type", None)
        if not wanted or self.source is None or not self.keywords:
            return
        controller_id = self.source.controller_id
        for obj in context.state.battlefield:
            if obj is self.source or obj.controller_id != controller_id:
                continue
            if wanted.lower() not in obj.type_words and not obj.has_subtype(wanted):
                continue
            for kw in self.keywords:
                obj.temp_keywords.add(kw)
        context.recompute()


class GrantKeywordToTriggerSubjectEffect(GameEffect):
    """"…it gains haste until end of turn…" (Tyvar Kell's emblem, RULE
    603.1 "it" = the spell that triggered this ability) — grants a temporary
    keyword to whatever object `GameContext.trigger_event` named, rather
    than a targeted or self object. The cast spell's own `GameObject`
    persists by identity from the stack onto the battlefield (RULE 400.7's
    "new object" rule doesn't apply mid-cast), so a keyword stamped here
    while it's still a `SPELL_CAST` stack item is still present once it
    resolves.
    """

    def __init__(
        self,
        keyword: str = "haste",
        source: Optional["GameObject"] = None,
        event_key: str = "instance_id",
    ) -> None:
        super().__init__(source)
        self.keyword = keyword
        self.event_key = event_key

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event
        if not event:
            return
        instance_id = event.get(self.event_key)
        if instance_id is None:
            return
        obj = context.state.find_object(instance_id)
        if obj is not None:
            obj.temp_keywords.add(self.keyword)


class WinConditionEffect(GameEffect):
    """Overrides a win/loss check, e.g. "you can't lose the game"."""

    def __init__(
        self,
        condition_type: str = "prevent_loss",
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.condition_type = condition_type

    def prevents_loss(self) -> bool:
        return self.condition_type == "prevent_loss"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None


class TopLibraryPermissionEffect(GameEffect):
    """Standing permission to look at / play lands from / cast spells from
    the top of the controller's library (Oracle of Mul Daya/Glarb, Calamity's
    Augur/Future Sight-shaped) — RULE 701 has no native "play from the top"
    provision, so each real card grants it as its own static ability.

    Bound like any other ``static`` ability (`game/binding/core.py`'s
    ordinary dispatch), so it lands in ``obj.static_effects`` alongside
    `StaticAbility` — but it carries no layer/characteristic behaviour of its
    own: `continuous.recompute` only ever reads `StaticAbility` instances off
    that list (this isn't one, the same precedent as `CantBeCounteredEffect`
    above), so it's inert there. The only consumer is
    `game/top_library.py`, which scans every battlefield permanent a player
    controls for one of these (honouring ``requires_attached`` — an
    Equipment/Reconfigure-shaped grant that only counts while actually
    attached to something) and merges the results: multiple simultaneous
    grants OR together (a spell is castable if *any* active grant's
    ``min_mana_value`` gate — or lack of one — allows it), never AND.

    ``noncreature_only`` narrows ``cast_spells`` to noncreature spells only
    (Elsha of the Infinite's own restriction — a closed vocabulary of one,
    not a general subtype filter, since no other real card needs a different
    restriction here today). ``grants_flash``/``life_payment`` are each
    card's own conditional tail on top of the base permission: Elsha's "you
    may cast it as though it had flash" (consulted by `game/top_library.py`'s
    `may_cast_flash_from_top_of_library`, `GameEngine.can_cast`'s flash
    union) and Bolas's Citadel's "pay life equal to its mana value rather
    than pay its mana cost" (`top_library.top_library_life_payment_required`,
    `GameEngine._top_library_life_payment`) — both apply automatically
    whenever a spell is actually cast via *this* grant, never as a separate
    opt-in choice, matching the printed wording ("If you cast a spell this
    way, ...").
    """

    def __init__(
        self,
        look: bool = False,
        play_lands: bool = False,
        cast_spells: bool = False,
        min_mana_value: Optional[int] = None,
        requires_attached: bool = False,
        noncreature_only: bool = False,
        grants_flash: bool = False,
        life_payment: bool = False,
        chosen_type_creature_only: bool = False,
        creature_only: bool = False,
        subtypes: Optional[list[str]] = None,
        spell_criteria: Optional[dict[str, Any]] = None,
        land_criteria: Optional[dict[str, Any]] = None,
        once_each_turn: bool = False,
        active_if: Optional[dict[str, Any]] = None,
        sacrifice_type: Optional[str] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        #: "You may cast spells from the top of your library **by sacrificing a nonland permanent** in addition to paying
        #: their other costs." (Into the Pit) — a `GameEngine._matches_sacrifice_type` word; every cast through this grant
        #: also sacrifices one such permanent (RULE 601.2b/601.2h). A grant without it is preferred when both apply.
        self.sacrifice_type = str(sacrifice_type) if sacrifice_type else None
        #: RULE 613.6's "as long as `<condition>`, you may cast … from the top of your library" — a
        #: `static_conditions` dict read live by `top_library.active_top_library_grants` (this effect is not
        #: a `StaticAbility`, so the layer engine's own ``active_if`` gate never sees it).
        self.active_if = dict(active_if) if isinstance(active_if, dict) else None
        #: PAR-105: "you may cast `<spells of a kind>` from the top of your library" — the kind as a
        #: `models.cards.card_query` criteria dict, matched against the top card
        #: (`top_library._grant_permits_cast`). ANDs with every narrower flag above. ``None`` = any spell.
        self.spell_criteria = dict(spell_criteria) if spell_criteria else None
        #: The same for "play `<historic>` lands …" (`top_library.may_play_land_from_top_of_library`).
        self.land_criteria = dict(land_criteria) if land_criteria else None
        #: "Once each turn, you may cast a creature spell … from the top of your library" — one use per
        #: turn per granting permanent (`GameObject.top_library_uses_this_turn`, reset at its controller's
        #: untap step), counting a land played this way too (`top_library.record_top_library_use`).
        self.once_each_turn = bool(once_each_turn)
        self.look = look
        self.play_lands = play_lands
        self.cast_spells = cast_spells
        self.min_mana_value = min_mana_value
        self.requires_attached = requires_attached
        self.noncreature_only = noncreature_only
        self.grants_flash = grants_flash
        self.life_payment = life_payment
        #: "You may cast **creature spells of the chosen type** from the top
        #: of your library." (Realmwalker) — narrows `cast_spells` to
        #: creature spells matching this grant's own source's `GameObject.
        #: chosen_type` (RULE 601.2b), read live off ``self.source`` rather
        #: than captured at bind time so a Replay/Puzzle-mode change to the
        #: choice is honoured immediately, the same live-read idiom
        #: `continuous.recompute`'s `subtype_from_source` selectors use.
        self.chosen_type_creature_only = chosen_type_creature_only
        #: "You may cast **creature** spells from the top of your library."
        #: (Eladamri, Korvecdal, MEC-40) — a plain, printed creature-only
        #: restriction (unlike ``chosen_type_creature_only``'s RULE 601.2b
        #: ETB-choice narrowing), the direct mirror of ``noncreature_only``.
        self.creature_only = creature_only
        #: "You may cast **Angel spells and Human spells** from the top of
        #: your library." (Sigarda, Font of Blessings, MEC-40) — a closed
        #: list of printed subtype words; the card qualifies if its type
        #: line contains *any* of them (union, not intersection — matching
        #: how "Angel spells and Human spells" reads as "either").
        self.subtypes = [str(s).lower() for s in subtypes] if subtypes else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # continuous marker — consulted by top_library.py, not applied


class GraveyardCastPermissionEffect(GameEffect):
    """Standing permission to cast [permanent] spells from the controller's
    own graveyard (Lurrus of the Dream-Den-shaped) — the graveyard sibling of
    `TopLibraryPermissionEffect` above, consulted the same "scan on demand"
    way by `game/graveyard_cast.py` rather than a closed keyword vocabulary
    like Flashback/Escape (`GameEngine._graveyard_cast_keyword`): those are
    an alternative *cost* printed on the card itself, this is a *permission*
    granted by some other permanent, paid at the card's own normal mana cost.

    ``permanent_only`` is Lurrus's own "a permanent spell" restriction
    (creature/artifact/enchantment/land/planeswalker); ``max_mana_value`` is
    its "with mana value 2 or less" gate (``None`` = unrestricted).
    ``once_per_turn`` (RULE 500.4-adjacent "once during each of your turns")
    is tracked per *granting object* (`GameObject.graveyard_casts_this_turn`,
    reset every untap step alongside `activated_loyalty_this_turn` — the same
    per-object, not per-player, precedent: two copies of the granting
    permanent each grant their own use).

    ``sacrifice_type`` adds a mandatory sacrifice to casts using this
    permission. Casting validates a joint payment with the spell's own
    additional costs, so one permanent cannot pay two sacrifices. A second
    permission without this cost is preferred when both apply.

    Bound like `TopLibraryPermissionEffect` (an ordinary ``static`` ability,
    inert to `continuous.recompute` — the only consumer is
    `game/graveyard_cast.py`).

    ``exile_if_would_be_put_into_graveyard`` is Lurrus's own trailing "if a
    spell cast this way would be put into a graveyard this turn, exile it
    instead" clause (RULE 616, ``False`` by default — a different card
    reusing this same base permission need not carry it). It isn't checked
    here: `GameEngine.cast_spell`'s dispatch stamps `GameObject.
    cast_via_graveyard_cast_permission_until_turn` with the casting turn
    only when the grant it used has this flag set, and `RulesEngine.
    _move_to_graveyard` (the one choke point every graveyard-bound move —
    destroy, sacrifice, or SBA "dies" — funnels through) redirects to exile
    while that still matches the current turn number. A per-cast turn
    number rather than a per-object bool so a later *normal* recast this
    same turn (no permission involved) correctly clears it, mirroring
    `GameObject.cast_via_flashback`'s own unconditional-reassignment
    pattern.
    """

    def __init__(
        self,
        max_mana_value: Optional[int] = None,
        permanent_only: bool = True,
        once_per_turn: bool = True,
        exile_if_would_be_put_into_graveyard: bool = False,
        source: Optional["GameObject"] = None,
        instant_sorcery_only: bool = False,
        expires_turn: Optional[int] = None,
        per_permanent_type: bool = False,
        lands_only: bool = False,
        spell_criteria: Optional[dict[str, Any]] = None,
        active_if: Optional[dict[str, Any]] = None,
        plays_lands: bool = False,
        sacrifice_type: Optional[str] = None,
        exile_graveyard_cards: int = 0,
        arrived_not_from_battlefield_this_turn: bool = False,
        enters_tapped: bool = False,
        enters_with_counter: Optional[str] = None,
        outside_game: bool = False,
        max_mana_value_counter: Optional[str] = None,
        only_your_turn: bool = False,
    ) -> None:
        super().__init__(source)
        self.outside_game = bool(outside_game)
        #: "…with mana value less than or equal to the number of quest counters on ~." (Arcade Gannon): the cap is the
        #: count of this counter kind on the granting permanent, read live.
        self.max_mana_value_counter = str(max_mana_value_counter) if max_mana_value_counter else None
        #: "Once during each of YOUR turns" (Maestros Ascendancy, Arcade Gannon): unlike "once each turn", never on an
        #: opponent's turn.
        self.only_your_turn = bool(only_your_turn)
        #: "If you cast a spell this way, that artifact creature enters with a finality counter on it." (Overflow
        #: Submatrix) -- the counter kind stamped on the spell as it is cast through this grant (RULE 122.1h/614.1c).
        self.enters_with_counter = str(enters_with_counter) if enters_with_counter else None
        #: "…from among cards in your graveyard that were put there from anywhere other than the battlefield this
        #: turn." (Banon) — only a card whose arrival in the graveyard this turn (a ``PUT_INTO_GRAVEYARD`` event)
        #: did not come from the battlefield.
        self.arrived_not_from_battlefield_this_turn = bool(arrived_not_from_battlefield_this_turn)
        #: "If you cast a spell this way, that artifact enters tapped." (Edgar) — the cast permanent enters tapped.
        self.enters_tapped = bool(enters_tapped)
        #: "…by exiling three other cards from your graveyard in addition to paying its other costs." (Kotis,
        #: Sibsig Champion) — an additional cost of casting through this grant: the other cards in the caster's
        #: graveyard it takes (RULE 601.2h). Documented simplification: the engine picks the cards (the oldest
        #: ones in the graveyard) rather than asking.
        self.exile_graveyard_cards = int(exile_graveyard_cards or 0)
        #: "…you may **play** this card from your graveyard" (Kethis, the Hidden Hand): the grant also
        #: covers land cards matching ``spell_criteria`` (`graveyard_cast.graveyard_land_play_grant_for`).
        self.sacrifice_type = sacrifice_type
        self.plays_lands = plays_lands
        #: PAR-105: "you may cast a `<kind>` spell from your graveyard" — the kind as a `card_query`
        #: criteria dict (`graveyard_cast.graveyard_cast_grant_for`), ANDed with the flags below.
        self.spell_criteria = dict(spell_criteria) if spell_criteria else None
        #: A `static_conditions` gate ("as long as …"), read live by `graveyard_cast.active_graveyard_cast_grants`.
        self.active_if = dict(active_if) if isinstance(active_if, dict) else None
        self.max_mana_value = max_mana_value
        self.permanent_only = permanent_only
        self.once_per_turn = once_per_turn
        self.exile_if_would_be_put_into_graveyard = exile_if_would_be_put_into_graveyard
        #: "Each instant and sorcery card in your graveyard gains flashback
        #: until end of turn." (Backdraft Hellkite) — the mirror image of
        #: ``permanent_only``: only instant/sorcery cards, never a
        #: permanent. Mutually meaningful with ``permanent_only`` off.
        self.instant_sorcery_only = instant_sorcery_only
        #: A one-shot, turn-scoped grant (as opposed to the ordinary
        #: standing-while-attached shape every other consumer uses) —
        #: the internal turn this expires after, appended directly
        #: onto a still-on-the-battlefield permanent's own
        #: `GameObject.static_effects` (`GrantGraveyardCastPermissionThis
        #: TurnEffect`) rather than tied to a printed static ability's own
        #: continuous binding. ``None`` (every existing consumer) means
        #: "as long as the granting permanent is on the battlefield", same
        #: as before this field existed.
        self.expires_turn = expires_turn
        #: Muldrotha: one permanent spell of *each* permanent type, rather
        #: than this grant's ordinary single use per turn.
        self.per_permanent_type = per_permanent_type
        #: PAR-88: Crucible of Worlds/Ramunap Excavator's unrestricted
        #: standing permission to play land cards from the controller's own
        #: graveyard.  Kept distinct from Muldrotha's per-type allowance.
        self.lands_only = lands_only

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None  # continuous marker — consulted by graveyard_cast.py, not applied


class SelfGraveyardOrExileCastPermissionEffect(GameEffect):
    """"You may cast this card from your graveyard or from exile." (Squee,
    the Immortal-shaped) — the card's own standing self-permission, unlike
    `GraveyardCastPermissionEffect` (granted by some *other* permanent,
    scanned off the battlefield by `game/graveyard_cast.py`). Read
    directly off this object's own ``static_effects`` by `GameEngine.
    can_cast`'s ``in_castable_zone`` check (`_self_graveyard_or_exile_
    cast_permission`) regardless of which of the two zones it's currently
    sitting in — no board scan needed since the source *is* the card being
    cast, and bind-on-load already binds every object at every zone (not
    just the battlefield), so the marker survives the card's own trip
    through hand → battlefield → graveyard/exile.
    """

    def __init__(
        self,
        zones: Optional[list[str]] = None,
        active_if: Optional[dict[str, Any]] = None,
        source: Optional["GameObject"] = None,
        enters_with_counter: Optional[str] = None,
        additional_cost: Optional[str] = None,
        exclusive: bool = False,
    ) -> None:
        super().__init__(source)
        #: RULE 601.2b: "…by discarding a card in addition to paying its other costs" -- the imperative cost text charged
        #: on top of the mana cost, only when the card is cast through this permission (never from hand).
        self.additional_cost = str(additional_cost) if additional_cost else None
        #: "…, but not from anywhere else" (Haakon): the permission's zones are the only ones the card may be cast from.
        self.exclusive = bool(exclusive)
        self._parsed_additional_cost = None
        #: "You may cast this card from your graveyard. If you do, it enters with a finality counter on it." (Storied
        #: Veteran) -- the counter kind stamped on the card when it is cast through this permission (RULE 122.1h).
        self.enters_with_counter = str(enters_with_counter) if enters_with_counter else None
        #: Which zones the permission covers — ``("graveyard", "exile")`` for Squee ("from your graveyard or
        #: from exile"), ``("graveyard",)`` for the many "you may cast this card from your graveyard" cards.
        self.zones = tuple(zones) if zones else ("graveyard", "exile")
        #: "…as long as you control a Zombie" / "…if you gained life this turn" — a `static_conditions` gate
        #: evaluated for the casting player when the card is offered (`GameEngine._self_graveyard_or_exile_cast_permission`).
        self.active_if = dict(active_if) if isinstance(active_if, dict) else None

    def parsed_additional_cost(self):
        """The `ActivationCost` of ``additional_cost`` (``None`` without one), parsed once."""
        if self.additional_cost is None:
            return None
        if self._parsed_additional_cost is None:
            from ..costs import parse_activation_cost

            self._parsed_additional_cost = parse_activation_cost(self.additional_cost)
        return self._parsed_additional_cost

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        return None


class GraveyardCastPoolThisTurnEffect(GameEffect):
    """RULE 611.2a: a resolving instruction's filtered graveyard pool survives its source."""

    def __init__(self, spell_criteria=None, any_graveyard=False,
                 exile_if_would_be_put_into_graveyard=False, source=None):
        super().__init__(source)
        self.spell_criteria = dict(spell_criteria or {})
        self.any_graveyard = bool(any_graveyard)
        self.exile_rider = bool(exile_if_would_be_put_into_graveyard)

    def apply(self, context, targets=None):
        player = _controller_of(self.source, context)
        if player is not None:
            context.state.temp_graveyard_pool_permissions.append({
                "player_id": player.id, "turn_number": context.state.internal_turn.number,
                "any_graveyard": self.any_graveyard, "spell_criteria": dict(self.spell_criteria),
                "exile_if_would_be_put_into_graveyard": self.exile_rider,
            })


class GrantGraveyardCastPermissionThisTurnEffect(GameEffect):
    """"Each instant and sorcery card in your graveyard gains flashback
    until end of turn. The flashback cost is equal to its mana cost."
    (Backdraft Hellkite) — "flashback at the printed mana cost" is exactly
    `GraveyardCastPermissionEffect`'s own shape, just turn-scoped and
    instant/sorcery-only rather than a standing permanent-only grant. Appends
    a fresh permission straight onto this effect's own source's
    `GameObject.static_effects` — the source (the attacking creature) is
    already on the battlefield and stays there, so `graveyard_cast.py`'s
    existing per-permanent scan finds it with no new consumer-side code,
    only the expiry check `expires_turn` adds.
    """

    def __init__(
        self,
        spell_criteria: Optional[dict[str, Any]] = None,
        instant_sorcery_only: bool = True,
        plays_lands: bool = False,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        #: Kethis, the Hidden Hand's "each **legendary** card in your graveyard gains 'You may play this
        #: card from your graveyard'": a `card_query` filter, lands included, instead of Hellkite's
        #: instant/sorcery-only flashback.
        self.spell_criteria = dict(spell_criteria) if spell_criteria else None
        self.instant_sorcery_only = instant_sorcery_only
        self.plays_lands = plays_lands

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        self.source.static_effects.append(
            GraveyardCastPermissionEffect(
                permanent_only=False,
                instant_sorcery_only=self.instant_sorcery_only,
                once_per_turn=False,
                expires_turn=context.state.internal_turn.number,
                source=self.source,
                spell_criteria=self.spell_criteria,
                plays_lands=self.plays_lands,
            )
        )


class GrantFlashbackToTargetEffect(GameEffect):
    """"Target instant or sorcery card in your graveyard gains flashback
    until end of turn. The flashback cost is equal to its mana cost."
    (MEC-24 — Recoup/Snapcaster Mage/Slickshot Lockpicker/Sphinx of
    Forgotten Lore/Katilda and Lier/The Fugitive Doctor-shaped) — the
    targeted, single-card sibling of `GrantGraveyardCastPermissionThisTurn
    Effect`'s untargeted "each instant and sorcery card in your graveyard"
    grant (Backdraft Hellkite). That one appends a marker onto the
    *granting permanent's own* `GameObject.static_effects`, discoverable by
    `game/graveyard_cast.py`'s battlefield scan; this one instead marks the
    *targeted graveyard card itself* (`GameState.temp_flashback_grants`),
    since the grant must survive independently of whatever granted it (the
    creature that triggered this may attack into removal, or simply leave
    the battlefield, before the graveyard card is ever cast) and must apply
    to exactly the one chosen card, not every instant/sorcery in the
    graveyard.

    ``cost=None`` (every real card but The Fugitive Doctor) means "equal to
    its mana cost" — read off the target's own `Card.mana_cost_string` at
    the moment this effect resolves, matching *that* card's cost rather
    than a fixed one; a literal ``cost`` string (The Fugitive Doctor's flat
    ``"{2}{R}{G}"``) overrides it. Consulted by `game/engine/casting_mixin.
    py`'s `_graveyard_cast_keyword`/`_flashback_cost`, the same choke point
    a printed Flashback keyword goes through — the exile-after-cast (RULE
    702.34a) and cost-computation machinery need no changes at all.

    ``as_permission`` instead grants normal-cost casting for the exact graveyard
    visit. Its optional graveyard replacement follows the spell onto the stack
    (RULE 400.7h), without flashback’s replacement of every stack departure.
    """

    def __init__(
        self,
        cost: Optional[str] = None,
        target_kind: str = "graveyard_instant_or_sorcery",
        as_permission: bool = False,
        lock_casting: bool = False,
        during_resolution: bool = False,
        exile_if_would_be_put_into_graveyard: bool = False,
        source: Optional["GameObject"] = None,
        free: bool = False,
        max_mana_value: Optional[Any] = None,
        colors: Optional[list[str]] = None,
    ) -> None:
        super().__init__(source)
        self.cost = cost
        #: "…without paying its mana cost" (RULE 118.9): with ``as_permission`` the window is the free-cast kind
        #: (`GameState.free_cast_instance_ids`, dropped with the graveyard permission at cleanup).
        self.free = bool(free)
        self.as_permission = as_permission
        self.exile_if_would_be_put_into_graveyard = bool(exile_if_would_be_put_into_graveyard)
        #: With ``as_permission``: casting the chosen card also bars its caster from casting any further spells this
        #: turn ("If you do, you can't cast additional spells this turn." — Conduit of Worlds).
        self.lock_casting = bool(lock_casting)
        self.during_resolution = bool(during_resolution)
        #: "…with mana value N or less" / "…less than or equal to ~'s power" and a colour narrowing of the
        #: targeted card ("target red instant or sorcery card"), both read by `targeting.legal_targets`.
        self.target_spec = TargetSpec(
            kind=target_kind, count=1, max_mana_value=max_mana_value,
            colors=tuple(colors) if colors else None,
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = targets[0] if targets else None
        if target is None:
            return
        if self.during_resolution:
            context.engine._request_resolution_play(
                _controller_of(self.source, context), [target], zone="graveyard", free=self.free,
                only_spells=True,
                # RULE 614.1: the "would be put into a graveyard, exile it instead" rider also rides a permission cast.
                exile_after_cast=(not self.as_permission) or self.exile_if_would_be_put_into_graveyard,
                lock_casting=self.lock_casting,
            )
            return
        if self.as_permission:
            if self.free:
                context.state.grant_free_cast_permission(target)
            context.state.temp_graveyard_cast_permissions[target.instance_id] = _controller_of(self.source, context).id
            previous = context.state.temp_graveyard_cast_permission_visits.get(target.instance_id)
            exile = self.exile_if_would_be_put_into_graveyard or bool(
                previous and previous[0] == target.zone_incarnation and previous[1]
            )
            context.state.temp_graveyard_cast_permission_visits[target.instance_id] = (target.zone_incarnation, exile)
            if self.lock_casting:
                context.state.cast_lock_instance_ids.add(target.instance_id)
            return
        cost = self.cost or getattr(target.card, "mana_cost_string", None) or "{0}"
        context.state.temp_flashback_grants[target.instance_id] = str(cost)


class GrantSelfActivatedAbilityEffect(GameEffect):
    """"This [permanent] gains '`<cost>`: `<effect>`.'" (Urza's Saga's own
    Saga-chapter shape, RULE 715.2c — a chapter's *lasting* self-grant, not
    a turn-scoped one). Appends a real `grant_activated_ability`-shaped
    `StaticAbility` (``affects="self"``) straight onto this effect's own
    source's `GameObject.static_effects`, the same "append a static at
    resolve time" idiom `GrantGraveyardCastPermissionThisTurnEffect` uses —
    permanent (no expiry) rather than turn-scoped, since a Saga chapter's
    grant lasts for as long as the Saga itself does.
    """

    def __init__(
        self,
        cost: Optional[dict[str, Any]] = None,
        effects: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.granted_cost = dict(cost or {})
        self.granted_effects = list(effects or [])

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        from ..binding.core import build_effects  # function-scoped: effects↔binder cycle
        from ...parser.oracle.spec import EffectSpec

        granted = build_effects(
            [EffectSpec("grant_activated_ability", {
                "affects": "self", "cost": self.granted_cost, "grant_effects": self.granted_effects,
            })],
            self.source,
        )
        self.source.static_effects.extend(granted)


class GainActivatedAbilitiesOfTargetEffect(GameEffect):
    """"~ gains all activated abilities of target creature until end of
    turn." (MEC-23, Quicksilver Elemental) — the resolve-time, single-target
    sibling of `grant_borrowed_activated_ability`'s standing layer-6 grant
    (`continuous._apply_borrowed_activated_abilities`, MEC-21, Agatha's Soul
    Cauldron): that one re-derives its granted set live off a permanent's
    own `GameObject.exiled_with_ids` every `continuous.recompute` pass, so a
    later change to an exiled card's own abilities is picked straight back
    up. This effect instead **snapshots** ``target``'s `activated_abilities`
    once, at resolution, onto a turn-scoped field
    (`GameObject.temp_granted_activated_abilities`, cleared at cleanup
    alongside `temp_keywords` — RULE 514.2) — a later change to the
    target's own ability set doesn't retroactively change what was copied,
    matching Quicksilver Elemental's own ruling that this is a one-time
    copy, not a continuous link to the target.

    Reuses `continuous._retarget_effect_source` (RULE 113.7c: "Any ability
    that a permanent gains by another spell/ability applies to that
    permanent, not to the object that granted it") rather than a second
    implementation — the same shallow-copy-per-effect approach the layer-6
    grant already uses.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="creature", count=1)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None or not targets:
            return
        target = targets[0]
        if target is None:
            return
        from .. import continuous  # local: avoid the continuous<->effects import cycle

        for base in list(getattr(target, "activated_abilities", None) or []):
            self.source.temp_granted_activated_abilities.append(
                ActivatedAbility(
                    effects=[continuous._retarget_effect_source(e, self.source) for e in base.effects],
                    cost=base.cost,
                    source=self.source,
                    description=base.description,
                    once_per_turn=base.once_per_turn,
                    modes=continuous.retarget_modes(base.modes, self.source),
                    modes_exhaust=base.modes_exhaust,
                )
            )


# ---------------------------------------------------------------------------
# SPECIAL: Conditional effect wrapper (parser/oracle/spec.py's EffectSpec.condition)
# ---------------------------------------------------------------------------


class ConditionalEffect(GameEffect):
    """Gates ``inner`` so it only applies when ``condition`` holds (RULE
    702.33b's "if this spell was kicked, <effect>." — a *second, additional*
    effect on the same spell/ability, not a replacement of an earlier one;
    see `parser.oracle.spec.EffectSpec.condition`'s docstring for why "if
    kicked, ... instead" — overriding an *existing* effect's own amount —
    is a different, unmodeled shape). ``{"target_is_controller": True}``
    (The Ghoul, Gunslinger: "target player gets two rad counters. If that
    player is you, create a Treasure token.") is the RULE 603.4-style
    sibling gated on the ability's own *resolved target* instead of an
    announced-cost flag — checked against ``targets`` at apply time, which
    only works because this effect carries no `target_spec` of its own: a
    `target_groups=None` ability (the overwhelming common case) passes its
    *whole* targets list to every sub-effect (`_apply_effects_partitioned`),
    so this effect transparently sees the target chosen for whichever
    *other* effect in the same ability actually declared it.

    Built only by `game/binding/core.py`'s `build_effects`, never directly
    by `EffectRegistry` (``condition`` lives on the `EffectSpec`, not inside
    ``params``, so there's no ``"conditional"`` registry entry to construct
    one from card-text-derived data — keeps the whitelist's shape/behaviour
    split from docs/09 intact).
    """

    def __init__(
        self,
        condition: dict[str, Any],
        inner: GameEffect,
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.condition = condition
        self.inner = inner
        self.target_spec = inner.target_spec
        #: Whether the last `apply` actually ran ``inner``: a later "those creatures" clause (Clinging Mists) names
        #: only what a clause that happened selected (RULE 608.2c), so a skipped gate leaves it nothing.
        self.applied = True

    @property
    def created_objects_are_referent(self) -> bool:
        return bool(getattr(self.inner, "created_objects_are_referent", False))

    @property
    def target_specs(self) -> list[TargetSpec]:
        """RULE 702.174m: a gated part whose condition the cast already decided as false
        announces no target — "if the gift was promised, tap target creature" asks for
        that creature only when it was."""
        if effect_conditions.announced_state(self.condition, self.source) is False:
            return []
        # The inner effect's *own* announcement: a gated `seq` (the "Do this only once each turn" gate, PAR-135) has
        # no single ``target_spec`` but announces its body's targets (RULE 601.2c) — Krile Baldesion's return.
        return list(self.inner.target_specs)

    def _condition_holds(
        self, context: GameContext, targets: Optional[list[Any]] = None
    ) -> bool:
        """Whether ``condition`` gates this effect on (RULE 603.4/702.33b).

        One delegation, where this was 554 lines of flat ``if`` chains — one
        per whitelisted condition key. `game/effect_conditions.py` holds the
        structured vocabulary those keys translate into and the single
        evaluator behind it; see that module for why 44 keys were only ever a
        handful of predicates written out once per referent, threshold and
        attribute. Both spellings still work, so every shipped `AbilitySpec`
        and catalogue entry is untouched.
        """
        return effect_conditions.condition_holds(
            self.condition, context, self.source, targets
        )


    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if getattr(self.inner, 'resets_exile_pool', False):
            context.latest_exiled_visits = []
        if self.inner.source is None:
            self.inner.source = self.source
        self.applied = self._condition_holds(context, targets)
        if self.applied:
            self.inner.apply(context, targets)


class ActionStampEffect(GameEffect):
    """"Do this only once each turn." (PAR-135) — records that this ability's action was performed.

    The parser folds the printed limit into ``seq`` gated by the ``action_unused_this_turn`` condition
    (checked once, before anything in the body happens) with this effect placed **where the action is
    accepted**: first in a plain body, but first *inside* an "you may …" / "you may pay …, if you do"
    node — so declining the optional action never uses the turn's one performance up (Irreverent Gremlin,
    Legolas). ``key`` names the ability (its own text), so two limited abilities on one permanent don't
    share a turn.
    """

    def __init__(self, key: str = "", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.key = str(key)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is not None and hasattr(source, "action_turns"):
            source.action_turns[self.key] = context.state.internal_turn.number


# ---------------------------------------------------------------------------
# Concrete one-shot effects (RULE 608 resolution bodies)
# ---------------------------------------------------------------------------


#: `DealDamageEffect`'s closed vocabulary of *player/relational* recipients for an untargeted hit (RULE 601.2c --
#: not RULE 115 targeting at all, "~ deals 1 damage to each opponent"). A mass hit on a group of permanents ("each
#: creature", "each creature and each player", "each creature and planeswalker your opponents control") is the
#: structured ``group`` (+ ``group_and_players``) instead (ENG-61): one `continuous.group_selector_objects` reader
#: instead of a name per phrase.
_DAMAGE_SELECTORS: frozenset[str] = frozenset(
    {"each_player", "each_opponent",
     # "it deals 1 damage to **you**" (Mana Vault's draw-step ping) -- the source's own controller, untargeted
     # (RULE 115: "you" is never a target). The single-player counterpart of "each_player" above.
     "controller",
     # "~ deals 1 damage to itself." (Stuffy Doll) -- the source's own permanent, unlike "controller" (that
     # permanent's *player*).
     "self",
     "defending_player",
     # "~ deals N damage to that player." (Spellshock/Eidolon of the Great Revel-shaped cast-trigger punishers) --
     # the player named by the currently-resolving trigger's own event (`_event_player`), not a RULE 115 target.
     "event_player",
     # "Whenever a land enters, ~ deals N damage to that land's controller." (Zo-Zu the Punisher) -- unlike
     # ``event_player`` (the *acting* player of a cast/draw/tap-for-mana-shaped event), this reads the event's
     # ``controller_id`` -- the *entering permanent's* controller (`_event_player`'s own default key).
     "event_controller",
     # "Each creature deals 1 damage to its controller." (Rakdos Charm's own third mode) -- the *recipient* varies
     # per creature (that creature's own controller), so this is N independent single-recipient hits.
     "each_creature_controller",
     # "...it deals that much damage to each **other** opponent." (Kediss, Emberclaw Familiar) -- `each_opponent`
     # minus whichever opponent the *firing* DAMAGE event already hit (`GameContext.trigger_event`'s ``target_id``).
     "each_other_opponent",
     # "At the beginning of each player's upkeep, ~ deals 1 damage to them." (Roiling Vortex-shaped) -- whoever's
     # step it is, read live off `GameState.active_player` (`STEP_BEGIN` carries no player).
     "active_player",
     # "Whenever ~ becomes blocked, ... ~ deals N damage to each creature blocking it." (Fire Juggler-shaped) --
     # every battlefield creature whose `GameObject.blocking` names this effect's own source.
     "each_creature_blocking_source"}
)


#: RULE 705 sanity ceiling on flips from one instruction ("flip a coin until you lose a flip" ends with
#: probability 1, but a hostile/garbled count or a replaced coin must not loop forever); far above any
#: printed count (the largest is Ral Zarek's 5) and above the ~1-in-2**64 chance of a longer run.
MAX_COIN_FLIPS = 64


class CoinFlipEffect(GameEffect):
    """RULE 705.1 "flip a coin. If you lose the flip, `<effect>`. If you win
    the flip, `<effect>`." (Ral, Monsoon Mage-shaped) — branches into
    ``win_effects``/``lose_effects`` (serialized ``{"type","params"}``
    dicts, the same shape `CreateDelayedTriggerEffect.effects` takes), off
    `RulesEngine.coin_flip`'s existing reproducible RNG. A "you may" on the winning branch is an
    `optional` node inside ``win_effects`` (BUG-109: Ral, Monsoon Mage), asked once the flip is won.

    PAR-151 adds the *recording* form, used when no inline branch is given: the
    flips' outcome lands on `GameContext.coin_outcome` for the sibling
    ``coin_won``-gated specs ("if you win the flip, …", which announce their own
    targets, RULE 601.2c) and the ``coin_flips`` amount ("for each flip you win").
    ``count`` is "flip N coins" (``"x"`` = the announced {X}); ``until_lose`` is
    "flip a coin until you lose a flip" (RULE 705.1 — each flip is its own event).
    """

    def __init__(
        self,
        win_effects: Optional[list[dict[str, Any]]] = None,
        lose_effects: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
        count: Any = 1,
        until_lose: bool = False,
        by_item: bool = False,
        win_trigger: Optional[list[dict[str, Any]]] = None,
        lose_trigger: Optional[list[dict[str, Any]]] = None,
        target_kind: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        #: "Choose target spell, then flip a coin. If you win the flip, gain control of that spell ... If you lose the
        #: flip, counter that spell." (Invert Polarity): the one RULE 115 target is announced by the flip itself
        #: (RULE 601.2c) and handed to whichever branch runs, so both branches act on the same chosen object.
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        self.win_specs = list(win_effects or [])
        self.lose_specs = list(lose_effects or [])
        self.count = count
        self.until_lose = bool(until_lose)
        #: "each player flips a coin" (Goblin Assassin): inside a ``for_each`` over players, the
        #: iterated player flips, not the ability's controller (RULE 705.1).
        self.by_item = bool(by_item)
        #: RULE 603.12: "When you win|lose the flip, `<effect>`" - a reflexive triggered ability
        #: put on the stack after the flip, so its own targets are chosen then (Breeches).
        self.win_trigger = list(win_trigger or [])
        self.lose_trigger = list(lose_trigger or [])

    def _flipper(self, context: GameContext) -> Optional[Any]:
        """The player flipping: the loop's player for ``by_item``, else ``None`` (the acting player)."""
        if not self.by_item:
            return None
        item = getattr(context, "iteration_item", None)
        return item if getattr(item, "id", None) is not None and hasattr(item, "life") else None

    def _flip_count(self) -> int:
        if self.count == "x":
            return int(getattr(self.source, "x_paid", 0) or 0)
        return self.count if isinstance(self.count, int) and not isinstance(self.count, bool) else 1

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..binding.core import build_effects  # function-scoped: effects↔binder cycle
        from ...parser.oracle.spec import EffectSpec

        if self.win_trigger or self.lose_trigger:
            won = bool(context.engine.coin_flip(self._flipper(context)))
            context.coin_outcome = {"won": won, "wins": int(won), "losses": int(not won)}
            context.enqueue_reflexive_trigger(self.win_trigger if won else self.lose_trigger, self.source)
            return
        if not (self.win_specs or self.lose_specs):
            wins = losses = 0
            won: Optional[bool] = None
            for _ in range(min(self._flip_count(), MAX_COIN_FLIPS) if not self.until_lose else MAX_COIN_FLIPS):
                won = bool(context.engine.coin_flip(self._flipper(context)))
                wins += won
                losses += not won
                if self.until_lose and not won:
                    break
            context.coin_outcome = {"won": won, "wins": wins, "losses": losses} if won is not None else None
            return
        won = bool(context.engine.coin_flip(self._flipper(context)))
        context.coin_outcome = {"won": won, "wins": int(won), "losses": int(not won)}
        specs = self.win_specs if won else self.lose_specs
        if not specs:
            return
        inner = build_effects(
            [EffectSpec(type=d["type"], params=dict(d.get("params") or {})) for d in specs],
            self.source,
        )
        for effect in inner:
            effect.apply(context, targets)


class ClashEffect(GameEffect):
    """RULE 701.30: "Clash with an opponent." — this effect's controller
    clashes (`RulesEngine.clash`), stashing the RULE 701.30d outcome on
    `GameContext.clash_won` for a following `ConditionalEffect(condition=
    {"clash_won": True/False})` — the "if you win, `<effect>`. otherwise,
    `<effect>`." branch the parser emits as sibling specs in printed order.

    ``with_opponent`` is RULE 701.30b's "with an opponent" / "with defending
    player" phrasing (an opponent reveals their top card too); a bare "clash"
    with no such phrasing has no cache card and is treated identically. The
    optional 701.30a bottoming and the win/lose branch effects both live
    elsewhere (`RulesEngine.clash`'s docstring / the sibling `ConditionalEffect`s). With several living opponents the
    controller chooses the one clashed with (RULE 701.30b) before anything is revealed.
    """

    def __init__(
        self, with_opponent: bool = True, source: Optional["GameObject"] = None,
        player: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.with_opponent = bool(with_opponent)
        #: "clash with defending player" (Marvo): a player operand naming the opponent -- no choice is asked.
        self.player = dict(player) if isinstance(player, dict) else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        named = None
        if self.player is not None and player is not None:
            from .. import effect_operands  # function-scoped: keeps this module's import surface unchanged

            named = effect_operands.player_for(self.player, context, self.source, targets)
            if named is not None and (named.has_lost or named.id == player.id):
                named = None
        if self.player is not None:
            # The named player is gone (left the game, or no longer attacked): nobody else clashes (RULE 701.30a).
            won = context.engine.clash(player, with_opponent=named is not None, source=self.source, opponent=named)
        else:
            won = context.engine.clash(player, with_opponent=self.with_opponent, source=self.source)
        if won is None:
            # RULE 608.2d: the controller is choosing the opponent. The rest of the resolution waits behind that
            # question, and the answer fills `clash_won` / `clashed_opponent` into the parked remainder
            # (`RulesEngine._apply_effect_opponent`), so nothing stale is read meanwhile.
            context.clash_won = None
            context.clashed_opponent = None
            return
        context.clash_won = won
        # RULE 701.30b's "that player" referent — the opponent this clash
        # was with (`RulesEngine.clash` recorded its id).
        opp_id = getattr(context.engine, "_last_clash_opponent_id", None)
        context.clashed_opponent = (
            context.state.player_by_id(opp_id) if opp_id is not None else None
        )


class RollDieEffect(GameEffect):
    """RULE 706: "Roll a d20." / "Roll a six-sided die." / "Roll two d6." —
    this effect's controller rolls (`RulesEngine.roll_die`), stashing the
    kept results on `GameContext.die_results`, their sum on ``die_result``
    and RULE 706.5's ``rolled_doubles`` for a following clause ("if any of
    those results was 10 or higher, …", "where X is the result").

    ``outcomes`` is RULE 706.3a's results table: a list of
    ``{"min": int, "max": int | None, "effects": [{"type","params"}, ...]}``
    rows (``max`` ``None`` is the ``N+`` open-ended endpoint). After the
    roll, every row whose range contains the *total* fires, its inner
    effects built through the ordinary `build_effects` whitelist and applied
    in printed order — the same serialized-spec branch idiom `CoinFlipEffect`
    uses for its win/lose bodies. No matching row is legal (RULE 706.3a: "if
    any") and simply does nothing.

    ``ignore_lowest``/``ignore_highest`` are RULE 706.3's ignore rider,
    passed straight through; an advantage/disadvantage replacement (Pixie
    Guide, Barbarian Class) usually sets them on the `ROLL_DICE` event
    instead, so a bare "roll a d20." spec carries 0/0 and still gets the
    rider when one is on the battlefield.
    """

    def __init__(
        self,
        sides: int = 20,
        count: Any = 1,
        ignore_lowest: int = 0,
        ignore_highest: int = 0,
        outcomes: Optional[list[dict[str, Any]]] = None,
        then_trigger: Optional[list[dict[str, Any]]] = None,
        source: Optional["GameObject"] = None,
        count_amount: Optional[dict[str, Any]] = None,
        choose: int = 0,
        modifier: int = 0,
        modifier_amount: Optional[dict[str, Any]] = None,
        modifier_subtract: bool = False,
        referent_ids: Optional[list[int]] = None,
    ) -> None:
        super().__init__(source)
        self.sides = int(sides)
        #: A repeated roll ("you may roll again", Delina) keeps the referent the first roll's table rows read ("that
        #: creature" — the header's chosen target): the objects' ids, restored as `previous_targets` when it rolls.
        self.referent_ids = [int(i) for i in (referent_ids or [])]
        #: RULE 706.4 "roll a d20 **and add / subtract N**": a fixed ``modifier`` or an `effect_amounts` measurement
        #: taken when the roll happens (``modifier_amount``; ``modifier_subtract`` negates it). It changes the
        #: result (`GameContext.die_result`), never the natural dice in ``die_results``.
        self.modifier = int(modifier)
        self.modifier_amount = dict(modifier_amount) if modifier_amount else None
        self.modifier_subtract = bool(modifier_subtract)
        #: "Roll two d8 and **choose one result**" (the Endeavor cycle): the roller picks which kept die is "that
        #: result"; the unpicked one is "the other result" (`GameContext.die_choice`). ``0`` = no choice.
        self.choose = int(choose)
        #: How many dice: a number, ``"x"`` (the announced {X}, RULE 107.3 — "roll X six-sided dice", substituted
        #: at cast like any other X), or — via ``count_amount`` — an `effect_amounts` measurement taken when the
        #: roll happens ("roll X dice, where X is the number of Bobbleheads you control"). Zero rolls nothing.
        self.count = count if count == "x" else int(count)
        self.count_amount = dict(count_amount) if count_amount else None
        self.ignore_lowest = int(ignore_lowest)
        self.ignore_highest = int(ignore_highest)
        self.outcomes = list(outcomes or [])
        # RULE 603.11: a mandatory roll can still have a separate "When you
        # do" ability. Keep its serialized body until the roll succeeds, so
        # targets are chosen for the reflexive trigger, not before it.
        self.then_trigger = list(then_trigger or [])

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if self.referent_ids:
            context.previous_targets = [
                obj for obj in (context.state.find_object(i) for i in self.referent_ids) if obj is not None
            ]
        count = self.count
        if self.count_amount is not None:
            from .. import effect_amounts  # function-scoped: effects↔amounts cycle

            count = effect_amounts.amount_of(self.count_amount, context, self.source, targets)
        if count == "x" or int(count) <= 0:
            # An unannounced X is 0 (RULE 107.3): no die is rolled, so nothing is kept for a following clause.
            context.die_results = []
            context.die_result = 0
            context.rolled_doubles = False
            return
        modifier = self.modifier
        if self.modifier_amount is not None:
            from .. import effect_amounts  # function-scoped: effects↔amounts cycle

            modifier = effect_amounts.amount_of(self.modifier_amount, context, self.source, targets)
        if self.modifier_subtract:
            modifier = -modifier
        roll = context.engine._begin_die_roll(
            player,
            sides=self.sides,
            count=int(count),
            ignore_lowest=self.ignore_lowest,
            ignore_highest=self.ignore_highest,
        )
        if roll is None:  # no roller: nothing rolled
            self._stash_roll(context, [], modifier)
            self._after_roll(context, player, targets)
            return
        pick_finish = _RollDiePickFinishEffect(self, player.id, roll, modifier, targets)
        if (
            getattr(context.state, "interactive_roll_picks", False)
            and pick_finish.next_group() is not None
        ):
            # RULE 706.3 + Krark's Other Thumb: the roller sees every result,
            # then chooses which one of each pair counts. Park the rest of this
            # roll (its events, "that result", the results table) as the next
            # deferred frame and ask; `_resume_choose_die_group` fills the
            # picks, and the frame finishes the roll when the answers are in.
            # The remainder of the effect list is inserted below this frame (at
            # the depth recorded here) by `_apply_effects_partitioned`.
            pick_finish.depth = len(context.state.deferred_effects)
            context.state.deferred_effects.append({
                "effects": [pick_finish], "targets": targets, "target_groups": None,
                "source": self.source, "stack_item": None,
                "acting_player_id": context.acting_player_id,
            })
            pick_finish.open_next_choice(context.engine)
            return
        results = context.engine._finish_die_roll(
            player, roll, [max(group) for group in roll["groups"]], modifier,
        )
        self._stash_roll(context, results, modifier)
        self._after_roll(context, player, targets)

    def _stash_roll(self, context: GameContext, results: list[int], modifier: int) -> None:
        context.die_results = list(results)
        context.die_result = sum(results) + modifier  # RULE 706.4: "the result" is the modified one
        context.rolled_doubles = len(results) > 1 and len(set(results)) == 1
        context.die_choice = None

    def _after_roll(self, context: GameContext, player: Any, targets: Optional[list[Any]]) -> None:
        results = context.die_results
        if self.choose and len(results) == 2:
            if len(set(results)) == 1:
                # Two equal dice leave nothing to choose between.
                context.die_choice = {"chosen": results[0], "other": results[1]}
            else:
                context.engine.open_choice({
                    "kind": CHOOSE_DIE_RESULT_KIND, "player_id": player.id, "optional": False,
                    "prompt": "Wähle ein Würfelergebnis",
                    "results": list(results),
                    "options": [{"id": str(i), "label": str(r)} for i, r in enumerate(results)],
                    "source_id": getattr(self.source, "instance_id", None),
                })
                # The effects after this roll are parked by the caller; the answer lands in their ``die_state``.
        if self.then_trigger:
            # A reflexive trigger resolves in a fresh context, so carry the
            # just-rolled result on its triggering event as well.
            context.enqueue_reflexive_trigger(
                self.then_trigger, self.source,
                GameEvent(EventType.DICE_ROLLED, die_result=context.die_result),
            )
        if not self.outcomes:
            return
        total = context.die_result
        for row in self.outcomes:
            lo = row.get("min")
            hi = row.get("max")
            if lo is not None and total < int(lo):
                continue
            if hi is not None and total > int(hi):
                continue
            specs = row.get("effects") or []
            # RULE 107.3: a row's "draw X cards" reads the spell's announced {X}, like any composed body.
            from .composition import _build  # function-scoped: composition imports this package

            for effect in _build(specs, self.source):
                effect.apply(context, targets)
            if row.get("roll_again") == "may":
                self._offer_roll_again(context, targets)

    def _offer_roll_again(self, context: GameContext, targets: Optional[list[Any]]) -> None:
        """"…You may roll again." closing a results-table row (Delina, Wild Mage): the controller may repeat the whole
        roll — table included — with the same referent."""
        from .composition import OptionalEffect  # function-scoped: composition imports this package

        again = {"type": "roll_die", "params": {
            "sides": self.sides, "count": self.count, "ignore_lowest": self.ignore_lowest,
            "ignore_highest": self.ignore_highest, "outcomes": self.outcomes,
            "referent_ids": [o.instance_id for o in context.previous_targets if getattr(o, "instance_id", None)],
        }}
        OptionalEffect(effects=[again], prompt="Noch einmal würfeln?", source=self.source).apply(context, targets)


CHOOSE_DIE_GROUP_KIND = "choose_die_group"


class _RollDiePickFinishEffect(GameEffect):
    """MEC-117: the parked second half of a `RollDieEffect` whose roller has
    "ignore one" choices to make (RULE 706.3, Krark's Other Thumb: "roll two
    for each one and choose which one counts").

    Sits alone in a deferred tail frame while one `choose_die_group` choice is
    open per group of dice that actually differ; once every group has a pick,
    the frame resumes (`resume_deferred_effects`), announces the kept results
    (`RulesEngine._finish_die_roll`) and runs the roll's tail
    (`RollDieEffect._after_roll`: "that result", reflexive trigger, results
    table). The unchosen dice never happened, so only the kept ones fire
    triggers.
    """

    def __init__(
        self, roll_effect: "RollDieEffect", player_id: str, roll: dict[str, Any], modifier: int,
        targets: Optional[list[Any]],
    ) -> None:
        super().__init__(roll_effect.source)
        self.roll_effect = roll_effect
        self.player_id = player_id
        self.roll = roll
        self.modifier = modifier
        self.targets = targets
        #: Index into `GameState.deferred_effects` of the roll's own remainder (set by `RollDieEffect.apply`).
        self.depth = 0
        #: The kept natural result per group; a group whose dice all show the same face has nothing to choose.
        self.picks: list[Optional[int]] = [
            group[0] if len(set(group)) == 1 else None for group in roll["groups"]
        ]

    def next_group(self) -> Optional[int]:
        return next((i for i, pick in enumerate(self.picks) if pick is None), None)

    def open_next_choice(self, engine: Any) -> None:
        index = self.next_group()
        if index is None:
            return
        group = self.roll["groups"][index]
        # One option per distinct face, highest first: the first option is the
        # automatic pick a bot (or any default answer) takes.
        firsts = {}
        for i, value in enumerate(group):
            firsts.setdefault(value, i)
        options = [{"id": str(i), "label": str(value)} for value, i in sorted(firsts.items(), reverse=True)]
        engine.open_choice({
            "kind": CHOOSE_DIE_GROUP_KIND, "player_id": self.player_id, "optional": False,
            "prompt": "Wähle das Würfelergebnis, das zählt (die übrigen werden ignoriert)",
            "results": list(group), "group": index, "groups": len(self.roll["groups"]),
            "options": options,
            "source_id": getattr(self.source, "instance_id", None),
        })

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = context.state.player_by_id(self.player_id)
        results = context.engine._finish_die_roll(player, self.roll, list(self.picks), self.modifier)
        self.roll_effect._stash_roll(context, results, self.modifier)
        # The roll's own remainder was parked with the pre-roll ``die_state``; hand it the real result.
        deferred = context.state.deferred_effects
        if len(deferred) > self.depth and deferred[self.depth].get("die_state") is not None:
            deferred[self.depth]["die_state"] = {
                "die_result": context.die_result, "die_results": list(context.die_results),
                "rolled_doubles": context.rolled_doubles, "die_choice": None,
            }
        self.roll_effect._after_roll(context, player, self.targets)


@continuations.choice(CHOOSE_DIE_GROUP_KIND, answer=continuations.ANSWER_INT_REQUIRED, rule="706.3")
def _resume_choose_die_group(rules, choice, answer):
    """RULE 706.3: record the chosen die of one group on the parked roll, then ask for the next group."""
    group = list(choice["results"])
    if answer not in range(len(group)):
        rules.open_choice(choice)
        raise ValueError("Choose one of the listed results")
    for entry in reversed(rules.state.deferred_effects):
        effects = entry.get("effects") if isinstance(entry, dict) else None
        frame = effects[0] if effects else None
        if isinstance(frame, _RollDiePickFinishEffect) and frame.next_group() == choice["group"]:
            frame.picks[choice["group"]] = group[answer]
            frame.open_next_choice(rules)
            return


CHOOSE_DIE_RESULT_KIND = "choose_die_result"


@continuations.choice(CHOOSE_DIE_RESULT_KIND, answer=continuations.ANSWER_INT_REQUIRED, rule="706.2")
def _resume_choose_die_result(rules, choice, answer):
    """RULE 706: record which kept die is "that result" in the parked remainder's ``die_state``."""
    results = list(choice["results"])
    if answer not in range(len(results)):
        rules.open_choice(choice)
        raise ValueError("Choose one of the listed results")
    chosen = results[answer]
    others = results[:answer] + results[answer + 1:]
    for entry in reversed(rules.state.deferred_effects):
        die_state = entry.get("die_state") if isinstance(entry, dict) else None
        if die_state is not None and die_state.get("die_choice") is None and "effects" in entry:
            die_state["die_choice"] = {"chosen": chosen, "other": others[0] if others else chosen}
            return


class RandomNumberEffect(GameEffect):
    """RULE 706's other randomization — "a number from ``min_value`` to
    ``max_value`` chosen at random" (Hapato's Might, PAR-80). Deliberately
    **not** `RollDieEffect`: RULE 706.11 only treats literal "roll a die"
    text as a die roll subject to dice-replacement effects (Yenna-shaped
    doublers, Barbarian Class' advantage), so this fires no `ROLL_DICE`
    event at all and stashes its result on the separate `GameContext.
    random_result` rather than `die_result` — a following clause reads it
    via the ``"random_result"`` `effect_amounts` kind.

    Uses `RulesEngine.random_int` — the same game-state-seeded RNG
    `roll_die`/`coin_flip` use — so the result is reproducible across a
    `GameState.clone()` undo, unlike a fresh `random.Random()` each call.
    """

    def __init__(
        self, min_value: int = 0, max_value: int = 6, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.min_value = int(min_value)
        self.max_value = int(max_value)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        span = self.max_value - self.min_value + 1
        context.random_result = self.min_value + context.engine.random_int(max(span, 0))


#: Termination cap for `RepeatProcessEffect` (Hoarder's Greed): a chain of
#: clash wins is unbounded in principle (the same top-of-library card can
#: keep winning), and each iteration also *loses life* — so the loop would
#: usually self-terminate on death, but a defensive ceiling keeps a
#: pathological board (empty opponent library, or life-gain in the mix)
#: from wedging the resolution. 20 iterations is well past any realistic
#: run and past `MAX_EFFECT_MAGNITUDE`'s own spirit for a repeat count.
_MAX_CLASH_REPEAT_ITERATIONS = 20


class _RepeatProcessNextEffect(GameEffect):
    """Resume a process only after its current round's choices finish."""

    def __init__(self, process, iteration, targets=None):
        super().__init__(process.source)
        self.process, self.iteration, self.targets = process, iteration, targets

    def apply(self, context, targets=None):
        if isinstance(self.process.repeat_while, dict):
            from .. import effect_conditions
            repeat = effect_conditions.condition_holds(self.process.repeat_while, context, self.source, None)
        else:
            repeat = self.process.repeat_while != 'clash_won' or bool(context.clash_won)
        if repeat:
            self.process._apply_iteration(context, self.iteration, self.targets)


class RepeatProcessEffect(GameEffect):
    """"`<process>`, then clash with an opponent. If you win, **repeat this
    process**." (Hoarder's Greed — the process is "you lose 2 life and draw
    two cards, then clash with an opponent").

    ``effects`` is the serialized process (`EffectSpec`-shaped dicts, built
    through the ordinary `effect_binder.build_effects` whitelist). It runs
    once, then — while ``repeat_while`` holds (``"clash_won"``, read off
    `GameContext.clash_won`, which the process's own trailing `ClashEffect`
    sets each pass, or an `effect_conditions` dict re-evaluated after each
    pass) — runs again, up to
    `_MAX_CLASH_REPEAT_ITERATIONS`. A round and its repeat test share one
    effect frame, so the test reads that round's clash outcome after all
    interactive choices have completed (RULE 608.2c).
    """

    def __init__(
        self,
        effects: Optional[list[dict[str, Any]]] = None,
        repeat_while: Any = "clash_won",
        source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.inner_specs = list(effects or [])
        self.repeat_while = repeat_while

    @property
    def target_specs(self):
        # RULE 601.2c / 603.3d: a process that targets ("target opponent mills two cards ... repeat this process", Sphinx's
        # Tutelage) names its target once, when the ability is put on the stack; every repetition reads that same target.
        from .composition import _build  # function-scoped: composition imports this module

        return [spec for effect in _build(self.inner_specs, self.source) for spec in effect.target_specs]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        self._apply_iteration(context, 0, targets)

    def _apply_iteration(self, context, iteration, targets=None):
        from ..binding.core import build_effects  # function-scoped: effects↔binder cycle
        from ...parser.oracle.spec import EffectSpec
        from .core import _apply_effects_partitioned

        if not self.inner_specs or iteration >= _MAX_CLASH_REPEAT_ITERATIONS:
            return
        built = build_effects([
            EffectSpec(type=d['type'], params=dict(d.get('params') or {})) for d in self.inner_specs
        ], self.source)
        _apply_effects_partitioned([
            *built, _RepeatProcessNextEffect(self, iteration + 1, targets),
        ], context, targets, None, source=self.source)


class PlaneswalkEffect(GameEffect):
    """"Planeswalk." (RULE 901.10) — this effect's controller planeswalks
    (`RulesEngine.planeswalk`): the face-up plane goes to the bottom of the
    planar deck and the next turns face up. The plain outcome body of Path
    of the Animist / Path of the Enigma's "planeswalk or chaos" vote, and a
    standalone body (Plain Walker). A no-op outside a Planechase game
    (`planeswalk` returns ``None``)."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.engine.planeswalk(player)


class ChaosEnsuesEffect(GameEffect):
    """"Chaos ensues." (RULE 901.13) — fire `CHAOS_ENSUED` for the face-up
    plane so its chaos-triggered ability goes on the stack
    (`RulesEngine.trigger_chaos`). The tie / minority outcome body of the
    same "planeswalk or chaos" vote. A no-op with no active plane."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is not None:
            context.engine.trigger_chaos(player)



class AminatousAuguryEffect(GameEffect):
    """"Exile the top eight cards of your library. You may put a land card from among them onto the battlefield. Until
    end of turn, for each nonland card type, you may cast a spell of that type from among the exiled cards without
    paying its mana cost." (Aminatou's Augury, RULE 118.9.)

    The eight cards are exiled; the optional land goes onto the battlefield through the shared chooser
    (``zone_to_battlefield``); every nonland card gets a same-turn play permission *and* a free-cast arming, grouped in
    one `GameState.free_cast_type_pools` entry — casting a spell spends one slot of its card types, and a card left with
    no open type slot stops being free (`RulesEngine._consume_free_cast_type_slot`)."""

    #: "the top eight cards" — the printed count.
    EXILED_CARDS = 8

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        exiled = []
        for _ in range(self.EXILED_CARDS):
            if not player.library:
                break
            top = player.library[-1]
            context.exile(top)
            if top.zone == Zone.EXILE:
                exiled.append(top)
        spells = [o for o in exiled if not o.card.is_land]
        for obj in spells:
            context.engine._grant_temp_play_permission(obj, player, self.source.name, True, None)
            context.state.grant_free_cast_permission(obj)
        if spells:
            context.state.free_cast_type_pools.append({
                "ids": {o.instance_id for o in spells},
                "slots": set(context.engine.FREE_CAST_SLOT_TYPES),
            })
        lands = [o for o in exiled if o.card.is_land]
        if lands:
            context.engine._request_choose_objects(
                player, lands, "zone_to_battlefield", count=1, optional=True, source=self.source,
                prompt="Landkarte aus dem Exil aufs Schlachtfeld legen?",
            )


class GrantSelfAdventureCastFromGraveyardEffect(GameEffect):
    """"When ~ dies, you may cast it from your graveyard as an Adventure until the end of your next turn."
    (Hildibrand Manderville, RULE 716.3a.) The dying card — now in its owner's graveyard — gets a `temp_play_permissions`
    entry held by its last controller (so it lapses at the end of *that player's* next turn, the same sweep every
    "until the end of your next turn" grant uses), restricted to the Adventure half and the graveyard
    (`GameState.temp_play_adventure_only`). Cast that way it goes to exile on an adventure like any Adventure (RULE
    716.4) and can be cast as the creature from there."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        obj = self.source
        if obj is None or obj.zone != Zone.GRAVEYARD or not obj.card.is_adventure:
            return
        holder = _controller_of(obj, context)
        if holder is None:
            return
        context.engine._grant_temp_play_permission(obj, holder, obj.name, False, None)
        context.state.temp_play_adventure_only.add(obj.instance_id)


class PlayCardsExiledWithSourceEffect(GameEffect):
    """"Until end of turn, you may play cards exiled with ~. Spells you cast this way cost {N} less to cast."
    (Urianger Augurelt's Play Arcanum, RULE 607.2a linked exile.) Every card still in exile among this source's
    `GameObject.exiled_with_ids` gets a same-turn `temp_play_permissions` entry (lands too), and — with
    ``spell_discount`` — one `turn_cost_reductions` entry naming exactly those cards (``object_ids``), so only a spell
    cast *this way* is cheaper."""

    def __init__(self, source: Optional["GameObject"] = None, spell_discount: int = 0, from_activation_cost: bool = False) -> None:
        super().__init__(source)
        self.from_activation_cost = from_activation_cost
        self.spell_discount = max(0, int(spell_discount))

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        player = _controller_of(source, context)
        if source is None or player is None:
            return
        event = context.trigger_event or {}
        from ..linked_exile import linked_cards
        ids = (event.get("cost_exiled_ids", []) if self.from_activation_cost else
               [obj.instance_id for obj in linked_cards(context.state, source, context.resolving_source_incarnation)])
        incarnations = event.get("cost_exiled_incarnations", {})
        cards = [
            obj for obj in (context.state.find_object(i) for i in ids)
            if obj is not None and obj.zone == Zone.EXILE
            and (not self.from_activation_cost or obj.zone_incarnation == incarnations.get(obj.instance_id, incarnations.get(str(obj.instance_id))))
        ]
        for obj in cards:
            context.engine._grant_temp_play_permission(obj, player, source.name, True, None)
        if cards and self.spell_discount:
            context.state.turn_cost_reductions.append({
                "player_id": player.id, "amount": self.spell_discount, "next_only": False,
                "source": source.name, "object_ids": [o.instance_id for o in cards],
            })


class ReduceSpellCostsThisTurnEffect(GameEffect):
    """"Spells you cast this turn [that are `<colours>`] cost {N} less" and
    "the next `<type>` spell you cast this turn costs {N} less" (RULE
    601.2f) — a player-scoped discount in `GameState.turn_cost_reductions`,
    not a permanent's static, so it outlives its source for the turn. An X
    ("where X is … as this ability resolves") arrives already measured by
    the enclosing `bind`. ``increase=True`` is the corresponding turn-long
    tax (Academy Loremaster); both expire at cleanup and outlive their source."""

    def __init__(self, source: Optional["GameObject"] = None, amount: Any = 0,
                 spell_filter: Optional[dict[str, Any]] = None, next_only: bool = False, increase: bool = False) -> None:
        super().__init__(source)
        self.amount = amount if isinstance(amount, int) and not isinstance(amount, bool) else 0
        self.spell_filter = dict(spell_filter or {})
        self.next_only = bool(next_only)
        self.increase = bool(increase)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.amount <= 0:
            return
        entry: dict[str, Any] = {
            "player_id": player.id, "amount": self.amount, "next_only": self.next_only,
            "source": getattr(self.source, "name", ""),
        }
        if self.increase:
            entry["increase"] = True
        if self.spell_filter:
            entry["spell_filter"] = self.spell_filter
        context.state.turn_cost_reductions.append(entry)



class GrantEntryCountersToTriggeringSpellEffect(GameEffect):
    """RULE 603 / 614: a cast trigger grants counters for that spell's entry."""

    def __init__(self, mana_value_minus: int = 0, kind: str = "+1/+1",
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.mana_value_minus = mana_value_minus
        self.kind = kind

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        spell = context.state.find_object(event.get("instance_id"))
        if (spell is None or spell.zone != Zone.STACK
                or spell.zone_incarnation != event.get("zone_incarnation", spell.zone_incarnation)):
            return
        amount = max(0, event.get("mana_value", 0) - self.mana_value_minus)
        spell.entry_bonus_counters[self.kind] = spell.entry_bonus_counters.get(self.kind, 0) + amount


class GrantSunburstToTriggeringSpellEffect(GameEffect):
    """"Whenever you cast an artifact creature spell, it gains sunburst." (Lux Artillery, RULE 702.43a)

    "It" is the spell whose `SPELL_CAST` event fired this trigger (``trigger_event["instance_id"]``);
    the trigger resolves above the spell, so the mark is in place when the spell later resolves and
    `RulesEngine._apply_entry_counters` turns it into counters from the colours of mana spent. A spell
    that already left the stack (countered in response) is simply not marked.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = getattr(context, "trigger_event", None) or {}
        spell_id = event.get("instance_id")
        spell = context.state.find_object(spell_id) if spell_id is not None else None
        if spell is not None and spell.zone == Zone.STACK:
            spell.gains_sunburst = True


class AzulaExileEffect(GameEffect):
    """The targeted opponent makes both ordered exile choices."""

    def __init__(self, source=None):
        super().__init__(source)
        self.target_spec = TargetSpec(kind="opponent")

    def apply(self, context, targets=None):
        player = (targets or [None])[0]
        if player is None:
            return
        tail = [{"type": "exile_hand_card", "params": {
            "player_id": player.id, "zone": "graveyard", "nonland": True,
            "track_exiled_with": True,
        }}]
        candidates = [obj for obj in context.state.permanents_controlled_by(player.id)
                      if obj.is_creature and not obj.is_token]
        context.engine._request_choose_objects(
            player, candidates, "exile", count=1, optional=False,
            source=self.source, track_exiled_with=True,
            then_specs=tail, else_specs=tail,
            prompt="Azula: Eine eigene Nichttoken-Kreatur ins Exil schicken",
        )


register(globals())
