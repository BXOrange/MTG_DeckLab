"""Damage, card draw, reveal, discard, and shared target helpers."""
from __future__ import annotations

import copy
import random

from .core import GameEffect
from ._runtime import install, register

install(globals())


class PreventCombatDamageDealtEffect(GameEffect):
    """RULE 615: prevent combat damage the source/referent would deal this turn.

    Assignment prohibitions use AssignNoCombatDamageEffect instead.
    """

    def __init__(
        self, subject: Optional[str] = None, source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None, creature_filter: Optional[dict] = None, optional: bool = False,
    ) -> None:
        super().__init__(source)
        self.subject = subject
        self.target_spec = TargetSpec(kind=target_kind, creature_filter=creature_filter, optional=optional) if target_kind else None

    def apply(self, context, targets=None) -> None:
        obj = (targets or [None])[0] if self.target_spec else self.source
        if self.subject:
            from .. import effect_conditions  # avoid the effect_conditions↔effects import cycle

            obj = effect_conditions.subject_of(self.subject, context, self.source, targets)
        if obj is not None:
            obj.temp_prevent_combat_damage_dealt = True

class PreventCombatDamageToAndByEffect(GameEffect):
    """RULE 615: "Prevent all combat damage that would be dealt to and dealt by that creature this combat."
    (Winter's Chill, MEC-131) — the creature is the iteration item / the earlier clause's pick, flagged until the combat
    ends (`RulesEngine.deal_damage` reads the flag, `GameEngine._clear_combat` drops it)."""

    def apply(self, context, targets=None) -> None:
        subject = (list(targets or []) or list(context.previous_targets))[:1]
        for obj in subject:
            if hasattr(obj, "instance_id"):
                obj.prevent_combat_damage_this_combat = True


class PreventCombatDamageByBlockerAndBlockedEffect(GameEffect):
    """RULE 615: "Prevent all combat damage that would be dealt this combat by it and each creature it's blocking."
    (Sewers of Estark) -- the sibling target (or the earlier clause's pick) is the blocker; the creatures it blocks are the
    attackers named by `blocking` / `additional_blocking`. Only damage *dealt by* them is prevented, not damage dealt to
    them, so this reuses the dealt-by flag (`temp_prevent_combat_damage_dealt`) rather than the to-and-by one."""

    def apply(self, context, targets=None) -> None:
        subject = (list(targets or []) or list(context.previous_targets))[:1]
        for blocker in subject:
            if not hasattr(blocker, "instance_id"):
                continue
            blocker.temp_prevent_combat_damage_dealt = True
            for attacker_id in [blocker.blocking, *blocker.additional_blocking]:
                attacker = context.state.find_object(attacker_id) if attacker_id is not None else None
                if attacker is not None:
                    attacker.temp_prevent_combat_damage_dealt = True


class AssignNoCombatDamageEffect(PreventCombatDamageDealtEffect):
    """RULE 510.1: suppress assignment independently of prevention effects."""

    def apply(self, context, targets=None) -> None:
        obj = self.source
        if self.subject:
            from .. import effect_conditions
            obj = effect_conditions.subject_of(self.subject, context, self.source, targets)
        if obj is not None:
            obj.temp_assign_no_combat_damage = True


#: Single-recipient / event-relative `DealDamageEffect` selectors beyond `_DAMAGE_SELECTORS` (the player-and-source
#: vocabulary `library.py`'s power-damage effect shares): the attacker's defender and the random-opponent picks.
_DAMAGE_OTHER_SELECTORS: frozenset[str] = frozenset({
    "attacked_object", "random_opponent", "random_opponent_or_planeswalker",
    # PAR-298 (RULE 706): "a creature an opponent controls chosen at random" (Cinderheart Giant) and "any target chosen
    # at random" (Goblin Test Pilot): the engine RNG picks among the legal recipients, nothing is targeted.
    "random_opponent_creature", "random_any_target", "random_target_opponent",
    # RULE 608.2d / 109.5: the player the body runs as -- the chooser of an "unless <player> has ~ deal N damage to
    # them" punisher (`OptionalEffect` with ``acting="chooser"`` stamps `GameContext.acting_player_id`).
    "acting_player",
    # RULE 120.3 / 603.7c: "whenever equipped creature deals combat damage to a player, ~ deals damage to **that player**"
    # (Sword of War and Peace): the player the DAMAGE event hit (``target_id``), as `mill` / `gain_life` already name it.
    "event_damaged_player",
})


class DealDamageEffect(GameEffect):
    """Deal ``amount`` damage to a target player or creature — or, with
    ``selector`` set, to *every* object/player a closed vocabulary names
    (RULE 601.2c "each creature"/"each player"/"each opponent" — a mass
    effect, not a RULE 115 target, so it carries no ``target_spec`` at all,
    the same untargeted-group shape `PumpEffect.selector` uses).
    """

    def __init__(
        self,
        amount: int,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "any",
        selector: Optional[str] = None,
        optional: bool = False,
        count: int = 1,
        count_max: Optional[int] = None,
        colors: Optional[list[str]] = None,
        creature_filter: Optional[dict[str, Any]] = None,
        group: Optional[dict[str, Any]] = None,
        group_player: Optional[str] = None,
        group_and_players: Optional[str] = None,
        group_amount: Optional[Any] = None,
        divided: bool = False,
        division: Optional[list[int]] = None,
        division_required: bool = False,
        divided_evenly: bool = False,
        distinct_from_others: bool = False,
        double_at: Optional[int] = None,
        amount_if_kicked: Optional[int] = None,
        amount_if_teamwork: Optional[int] = None,
        amount_if_raid: Optional[int] = None,
        amount_if_mana_color_spent: Optional[dict[str, Any]] = None,
        each_target_if_mana_color_spent: Optional[dict[str, Any]] = None,
        amount_if_full_party: Optional[int] = None,
        amount_if_bargained: Optional[Union[int, str]] = None,
        double_if_bargained: bool = False,
        amount_if_target_color: Optional[tuple[Union[int, str], list[str]]] = None,
        amount_if_cast_from_exile: Optional[int] = None,
        amount_if_source_subtype: Optional[tuple[str, int]] = None,
        tap_target_if_colorless: bool = False,
        x_multiplier: Optional[int] = None,
        amount_from_noncreature_spells_cast_this_turn: bool = False,
        amount_from_count_selector: Optional[str] = None,
        amount_plus_count_selector: int = 0,
        amount_multiplier: int = 1,
        amount_from_trigger_event: Optional[str] = None,
        amount_from_defending_player_hand_size: bool = False,
        recipient_subject: Optional[str] = None,
        unpreventable: bool = False,
        dealer_event_key: Optional[str] = None,
        dealer_subject: Optional[str] = None,
        per_player: Optional[str] = None,
        excess_to_controller: bool = False,
        unpreventable_if: Optional[dict[str, Any]] = None,
        count_selector: Optional[str] = None,
        amount_per_recipient: Optional[dict[str, Any]] = None,
        announced_amount: Optional[Any] = None,
    ) -> None:
        super().__init__(source)
        #: "~ deals X damage divided as you choose among any number of targets, where X is the number of Mountains you
        #: control **as you cast this spell**" (Jaws of Stone, Volcanic Wind; RULE 601.2d, 107.3): a count selector read
        #: once, as the spell is announced, whose total the division must sum to. `damage_division.prepare` freezes it
        #: into ``amount`` (and clears this field) when the spell is cast, so resolution never re-measures the board.
        self.announced_amount = announced_amount
        #: The total `damage_division.prepare` froze from ``announced_amount`` (``None`` until a cast announces it).
        self.frozen_amount: Optional[int] = None
        #: "If X is 5 or more, ... the damage can't be prevented." (Banefire, Demonfire, Urza's Rage, Lightning Surge;
        #: RULE 615.6): `unpreventable` gated on a condition read when this effect resolves.
        self.unpreventable_if = dict(unpreventable_if) if unpreventable_if else None
        #: "Excess damage is dealt to that creature's controller instead." (Flame Spill, Pigment Storm; RULE 120.4a +
        #: 614.1): a creature recipient takes only lethal damage (1 from a deathtouch source, RULE 702.2c) and the rest
        #: is dealt to its controller by the same source.
        self.excess_to_controller = bool(excess_to_controller)
        #: ``"previous_target"`` — "**target enchantment** deals damage equal to its mana value to its controller"
        #: (Enchanter's Bane): the object an earlier clause targeted is the damage's source, not this ability's.
        self.dealer_subject = dealer_subject
        #: Set only while `_apply_with_dealer` has swapped the source for an Aura's host (``dealer_subject=
        #: "attached_permanent"``): the host's own ``attached_to`` is empty, so the recipient lookup reads it from here.
        self._attached_host: Optional[Any] = None
        self._base_amount = amount
        self.amount_per_recipient = amount_per_recipient
        #: "The damage can't be prevented." (Combust, RULE 615.6) — this one
        #: instance ignores prevention shields. Implemented by flipping the
        #: same turn-scoped `GameState.damage_prevention_disabled` flag
        #: `disable_damage_prevention_this_turn` sets (`_run_replacement_
        #: loop` reads it to drop every ``prevents_damage`` effect), but only
        #: for the span of this `apply()` so it doesn't leak to unrelated
        #: later damage.
        self.unpreventable = unpreventable
        #: The event field naming the damage's dealer when it is the group trigger's firing
        #: object rather than the source (resolved from the parser's sentinel by the binder).
        self.dealer_event_key = dealer_event_key
        #: "~ deals N damage to **that creature's controller**" where "that
        #: creature" is a creature an *earlier clause* targeted (PAR-30 —
        #: "Destroy target creature. ~ deals 2 damage to that creature's
        #: controller." — Consign to the Pit / Blur of Blades) or the one a
        #: *group/trigger* subject names ("Whenever a creature blocks/dies,
        #: ~ deals N damage to that creature's controller." — Battle Strain /
        #: Dingus Staff). A ``"<who>_controller"`` string: ``previous_
        #: subject_controller`` (`GameContext.previous_targets` — RULE
        #: 608.2h last-known controller, since the creature is usually gone)
        #: or ``trigger_subject_controller`` (the firing event's own
        #: ``instance_id`` / ``controller_id`` payload). No RULE 115 target
        #: of this effect's own.
        self.recipient_subject = recipient_subject
        #: "Imodane deals that much damage to each opponent." — the event
        #: field name to read off `GameContext.trigger_event` at
        #: resolution, the same idiom `LoseLifeEffect.amount_from_trigger_
        #: event` already uses. Overrides everything else when set.
        self.amount_from_trigger_event = amount_from_trigger_event
        #: "…deals X damage to defending player, where X is the number of
        #: cards in their hand." (Unquenchable Fury) — read the combat
        #: defender's live hand at resolution.
        self.amount_from_defending_player_hand_size = bool(amount_from_defending_player_hand_size)
        #: "X is 2 plus the number of cards in your graveyard that are
        #: instant cards, sorcery cards, and/or have an Adventure."
        #: (Frantic Firebolt) — a live `continuous.count_selector` read,
        #: scoped to this effect's own controller, resolved once at
        #: `apply()` time (there's no announced ``{X}`` to substitute —
        #: this card's mana cost carries no X at all, so the value is
        #: purely a resolve-time computation, not RULE 107.3c's X).
        #: ``amount_plus_count_selector`` is the flat addend ("2 plus …").
        self.amount_from_count_selector = amount_from_count_selector
        self.amount_plus_count_selector = amount_plus_count_selector
        #: "~ deals 2 damage to you for each Treasure you control."
        #: (Black Market Tycoon) — unlike the existing ``plus`` form, the
        #: printed numeral multiplies the live count.
        self.amount_multiplier = max(0, int(amount_multiplier))
        #: "If this spell was bargained, it deals twice X damage to that
        #: permanent instead." (Stonesplitter Bolt) / "…instead it deals 3
        #: damage…" (Torch the Tower) — RULE 702.157's own `GameObject.
        #: bargained` flag (already stamped at cast time for any spell
        #: printing the Bargain keyword), the same *override*-not-additive
        #: shape `amount_if_kicked` uses. ``double_if_bargained`` is the
        #: "twice X" phrasing specifically (X isn't known until resolution,
        #: so a fixed override number can't express it); a plain
        #: ``amount_if_bargained`` int/``"x"`` covers every other phrasing.
        self.amount_if_bargained = amount_if_bargained
        self.double_if_bargained = double_if_bargained
        #: "It deals 5 damage instead if that target is white and/or
        #: blue." (Lithomantic Barrage) — ``(override_amount, [colors])``;
        #: checked per resolved target against `GameObject.colors`, since
        #: (unlike every other conditional here) this one can vary target
        #: to target rather than being a single flat override.
        self.amount_if_target_color = amount_if_target_color
        # RULE 702.33b's *override* kicked-conditional ("~ deals 2 damage to
        # any target. If this spell was kicked, it deals 4 damage instead." —
        # Burst Lightning-shaped), distinct from the *additive* "if kicked,
        # <effect>" shape `ConditionalEffect`/`EffectSpec.condition` already
        # cover — mirrors `PreventDamageEffect.amount_if_kicked` exactly, a
        # param on the effect rather than a generic wrapper since it's the
        # specific numeric param being overridden that differs per effect
        # type (amount here, a token count for `CreateTokenCopyEffect`, …).
        # A property (below) rather than resolving once in `__init__` since
        # `kicker_count` is only known once ``source`` is fully bound onto
        # the battlefield object, not necessarily yet at construction time.
        self.amount_if_kicked = amount_if_kicked
        #: RULE 702.194b (PAR-68): "~ deals 2 damage to target attacking or
        #: blocking creature. If this spell was cast using teamwork, it
        #: deals 4 damage to that creature instead." (Helicarrier Strike) —
        #: `GameObject.teamwork_paid`, the same override-not-additive shape
        #: `amount_if_kicked`/`amount_if_bargained` use; same "recipient
        #: unchanged, only the magnitude does" scope (unlike Cruel Alliance/
        #: Too Evil to Stay Dead/Earth's Mightiest Heroes' own teamwork
        #: "instead" clauses, which change *target legality* or *selection
        #: count* rather than a flat magnitude — a still-open engine gap,
        #: `MEC-85`).
        self.amount_if_teamwork = amount_if_teamwork
        #: PAR-64: Raid's two-line "deals N damage instead if you attacked
        #: this turn" replacement. Like Kicker, this replaces this damage
        #: event's magnitude rather than adding a second damage effect.
        self.amount_if_raid = amount_if_raid
        #: PAR-95 / Adamant's amount-replacement form (Slaying Fire): unlike
        #: an additive rider, this replaces the preceding damage amount.
        self.amount_if_mana_color_spent = amount_if_mana_color_spent
        self.each_target_if_mana_color_spent = each_target_if_mana_color_spent
        #: "…it deals 3 damage to each opponent instead." (PAR-76, The
        #: Destined Black Mage) — RULE 700.8's already-shipped
        #: `"creatures_in_your_party"` count selector read as a live
        #: threshold (>= 4, the cap that count can ever reach), the same
        #: override shape Kicker/Raid establish above.
        self.amount_if_full_party = amount_if_full_party
        #: "If this spell was cast from exile, it deals 5 damage … instead."
        #: (Delayed Blast Fireball) — `GameObject.cast_from_exile`, the
        #: same override-not-additive shape `amount_if_kicked`/
        #: `amount_if_bargained` use.
        self.amount_if_cast_from_exile = amount_if_cast_from_exile
        #: "If this creature is a Wizard, it deals 2 damage instead."
        #: (Sorcerer's Wand) — an activated ability's source can change type
        #: between activation and resolution, so inspect its live type line
        #: when resolving the override.
        self.amount_if_source_subtype = amount_if_source_subtype
        #: "If a colorless creature is dealt damage this way, tap it."
        #: (Pathway Arrows) — a rider on this damage event's chosen target.
        self.tap_target_if_colorless = bool(tap_target_if_colorless)
        #: "When ~ enters, it deals X damage to each creature." (Spiteful
        #: Banditry-shaped ETB) — `AddCountersEffect.x_multiplier`'s own
        #: sibling: a self-only ETB trigger reading the source's own
        #: announced {X} (`GameObject.x_paid`), unlike `_substitute_x`'s
        #: ``"x"`` sentinel (spell-resolution-only, no `StackItem.x` exists
        #: for a separately-fired triggered ability to read).
        self.x_multiplier = x_multiplier
        #: "~ deals damage to that player equal to the number of
        #: noncreature spells they've cast this turn." (Magebane Lizard) —
        #: `LoseLifeEffect.amount_from_spells_cast_this_turn`'s own
        #: sibling, reading `GameState.noncreature_spells_cast_this_turn`
        #: for the event's own caster instead of a flat multiplier.
        self.amount_from_noncreature_spells_cast_this_turn = amount_from_noncreature_spells_cast_this_turn
        self.target = target
        self.selector = selector if selector in _DAMAGE_SELECTORS | _DAMAGE_OTHER_SELECTORS else None
        #: "~ deals N damage to each creature you don't control" / "…to each other creature without flying" /
        #: "…to each creature and each player" — a structured battlefield selector (`{"zone","of","filter"}`),
        #: resolved through `continuous.group_selector_objects` (ENG-61: the one mass-damage group form).
        self.group = dict(group) if isinstance(group, dict) and group.get("zone", "battlefield") == "battlefield" else None
        if self.group is not None:
            self.selector = "group"
        #: "…to each other creature without flying **and each player**" (Themberchaud, Conductor
        #: of Cacophony) — the group's damage also goes to every player (``"each_player"``) or
        #: every opponent (``"each_opponent"``); players are never filtered by ``group``.
        #: ``"scoped_player"`` -- "…to target player **and** each creature that player controls" (Chandra, Flame's Fury; the
        #: announced RULE 115 player is hit as well as their group, unlike the distinct recipients of the other values).
        self.group_and_players = (
            group_and_players if group_and_players in ("each_player", "each_opponent", "scoped_player") else None
        )
        #: "…to each creature **defending player controls**" / "…**that player** controls" /
        #: "…**target opponent** controls" (PAR-128) — whose creatures ``group`` (written
        #: ``of: "you"``) names: ``"defending"`` (RULE 506.4), ``"event_player"`` (the trigger's
        #: damaged player), ``"previous_controller"`` (the controller of the preceding clause's
        #: target), or ``"player"``/``"opponent"`` (a RULE 115 player target).
        self.group_amount = group_amount
        self.group_player = (
            group_player if group_player in ("defending", "event_player", "previous_controller", "player", "opponent",
                                            "player_or_planeswalker", "opponent_or_planeswalker")
            else None
        )
        # RULE 601.2d: a *divided* damage spell splits its total ``amount``
        # (typically {X}) among the chosen targets — "N damage divided as you
        # choose among …" (Fire Covenant, Shatterskull Smashing) — rather than
        # dealing the full amount to each (``count`` > 1's default). The "as
        # you choose" split is UI-less here: the total is distributed as
        # evenly as possible across whatever targets were chosen (an explicit
        # ``division`` list, if a caller sets one, wins) — a documented
        # simplification (the total dealt, and which permanents take damage,
        # are exactly right; only the player's freedom to lump it unevenly is
        # auto-made). ``double_at`` is Shatterskull's "if X is 6 or more,
        # deals twice X … instead" (RULE 107.3) — the pool doubles once the
        # resolved amount reaches that threshold.
        self.divided = divided
        #: "…damage divided evenly, rounded down, among any number of targets" (Fireball): each target still legal as
        #: it resolves takes the pool divided by their number, the remainder lost (RULE 601.2d needs no choice here, so
        #: the division is made on resolution, 2017-11-17 ruling), unlike the as-you-choose default that deals it all.
        self.divided_evenly = bool(divided_evenly)
        self.division_required = bool(division_required)
        self.double_at = double_at
        self.division: Optional[list[int]] = list(division) if division is not None else None
        self.target_spec = None
        if self.group is not None and self.group_player in ("player", "opponent", "player_or_planeswalker", "opponent_or_planeswalker"):
            self.target_spec = TargetSpec(kind=self.group_player)
        if self.selector is None and self.recipient_subject is None:
            # Damage targets "any target" by default (RULE 115.4); a card
            # that only hits creatures can narrow this to "creature".
            # ``optional`` is RULE 115.1a "up to one/N target(s)" — fewer
            # than ``count`` (including zero) is then a legal choice, so
            # casting is never locked on it. ``count`` > 1 is "to each of
            # up to N target X" (Volcanic Salvo-shaped) — the full amount
            # applies to *every* chosen target, not divided among them.
            self.target_spec = TargetSpec(
                kind=target_kind, optional=optional, count=count, count_max=count_max, per_player=per_player,
                # "deals 4 damage to each of X targets" (Meteor Blast): the announced X, read at announce time.
                count_selector=count_selector,
                colors=tuple(colors) if colors else None,
                # RULE 115/601.2c power/toughness/keyword quality filter —
                # "target creature with flying"/"…with power 4 or greater"
                # (PAR-40), the same `TargetSpec.creature_filter` narrowing
                # `destroy`/`exile` already carry.
                creature_filter=creature_filter,
                # "…and 3 damage to each of up to two **other** targets." (Drakuseth) — RULE 109.5: never a
                # target an earlier requirement of the same ability already chose.
                distinct_from_others=bool(distinct_from_others),
            )

    @property
    def amount(self) -> Union[int, str]:
        kicker_count = getattr(self.source, "kicker_count", 0) or 0
        raid = bool(
            self.source is not None
            and getattr(self.source, "controller_id", None)
            in (getattr(getattr(self, "_state", None), "players_attacked_this_turn", None) or set())
        )
        bargained = getattr(self.source, "bargained", False)
        source_subtype_match = False
        if self.amount_if_source_subtype is not None and self.source is not None:
            subtype, _ = self.amount_if_source_subtype
            words = self.source.card.type_line.partition("—")[2].strip().lower().split()
            source_subtype_match = subtype.lower() in words

        full_party = False
        state = getattr(self, "_state", None)
        if self.amount_if_full_party is not None and self.source is not None and state is not None:
            from .. import continuous  # avoid the continuous↔effects import cycle

            controller_id = getattr(self.source, "controller_id", None)
            full_party = continuous.count_selector(
                state, controller_id, "creatures_in_your_party", source=self.source,
            ) >= 4

        def _bargained_amount() -> Union[int, str]:
            if self.double_if_bargained:
                base = self._base_amount
                return base * 2 if isinstance(base, int) else base
            return self.amount_if_bargained

        return self._resolve_amount_override(
            self._base_amount,
            [
                (
                    self.x_multiplier is not None,
                    lambda: self.x_multiplier * (getattr(self.source, "x_paid", 0) or 0),
                ),
                (self.amount_if_kicked is not None and kicker_count > 0, lambda: self.amount_if_kicked),
                (
                    self.amount_if_teamwork is not None and bool(getattr(self.source, "teamwork_paid", False)),
                    lambda: self.amount_if_teamwork,
                ),
                (self.amount_if_raid is not None and raid, lambda: self.amount_if_raid),
                (
                    self.amount_if_mana_color_spent is not None
                    and self.source is not None
                    and int((getattr(self.source, "mana_by_color_spent_to_cast", None) or {}).get(
                        str(self.amount_if_mana_color_spent.get("color", "")).upper(), 0
                    )) >= int(self.amount_if_mana_color_spent.get("threshold", 1)),
                    lambda: self.amount_if_mana_color_spent["amount"],
                ),
                (full_party, lambda: self.amount_if_full_party),
                (
                    self.amount_if_cast_from_exile is not None and getattr(self.source, "cast_from_exile", False),
                    lambda: self.amount_if_cast_from_exile,
                ),
                (
                    bargained and (self.double_if_bargained or self.amount_if_bargained is not None),
                    _bargained_amount,
                ),
                (
                    source_subtype_match,
                    lambda: self.amount_if_source_subtype[1],
                ),
            ],
            stop_at_first=True,
        )

    def _amount_for(self, target: Any, context: Optional["GameContext"] = None) -> Union[int, str]:
        """``self.amount``, further narrowed by ``amount_if_target_event``/
        ``amount_from_count_selector``/``amount_if_target_color`` for this
        specific ``target`` (see each field's own docstring)."""

        def _from_count_selector() -> int:
            from .. import continuous  # avoid the continuous↔effects import cycle

            controller_id = getattr(self.source, "controller_id", None)
            return self.amount_plus_count_selector + self.amount_multiplier * continuous.count_selector(
                context.state, controller_id, self.amount_from_count_selector, source=self.source,
            )

        def _from_target_color() -> Union[int, str]:
            override, _ = self.amount_if_target_color
            return override

        target_color_match = False
        if self.amount_if_target_color is not None:
            _, colors = self.amount_if_target_color
            target_colors = {str(c).upper() for c in (getattr(target, "colors", None) or set())}
            target_color_match = bool(target_colors & {str(c).upper() for c in colors})

        return self._resolve_amount_override(
            self.amount,
            [
                (
                    bool(self.amount_from_trigger_event) and context is not None,
                    lambda: int((context.trigger_event or {}).get(self.amount_from_trigger_event) or 0),
                ),
                (bool(self.amount_from_count_selector) and context is not None, _from_count_selector),
                (target_color_match, _from_target_color),
            ],
        )

    @amount.setter
    def amount(self, value: Union[int, str]) -> None:
        # `RulesEngine.resolve_top_of_stack`'s `_substitute_x` rewrites a
        # spell's own "x" sentinel to the announced X in place via plain
        # `setattr` — kept writable (onto `_base_amount`, not a fixed value)
        # so that substitution still composes with `amount_if_kicked`
        # exactly as an X-kicker spell's base amount would.
        self._base_amount = value

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        # An `effect_amounts` operand ("…damage equal to the total mana value of those cards", Combustible Gearhulk) is
        # measured now and stands in for the base amount for this resolution only — one effect instance serves every
        # future firing of the ability.
        operand = self._base_amount if isinstance(self._base_amount, dict) else None
        if operand is not None:
            self._base_amount = self._measured(operand, context, targets)
        try:
            with context.state.simultaneous(), context.engine.damage_batch():
                self._apply_with_dealer(context, targets)
        finally:
            if operand is not None:
                self._base_amount = operand

    def _apply_with_dealer(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.dealer_subject == "attached_permanent":
            # RULE 303.4 / 120.3: "whenever enchanted creature is dealt damage, **it** deals that much damage to its
            # controller" (Spiteful Shadows) -- the Aura's host is the damage's source, read live off `attached_to`.
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            if host is None:
                return
            original = self.source
            self.source, self._attached_host = host, host  # the host is the dealer; it is also still the recipient's anchor
            try:
                self._apply_from(context, targets)
            finally:
                self.source, self._attached_host = original, None
            return
        if self.dealer_subject == "previous_target":
            dealer = context.previous_targets[0] if context.previous_targets else None
            if dealer is None:
                return
            original = self.source
            self.source = dealer
            try:
                self._apply_from(context, targets)
            finally:
                self.source = original
            return
        if self.dealer_event_key is None:
            expected = getattr(context, "resolving_source_incarnation", None)
            original = self.source
            if (original is not None and expected is not None
                    and original.zone_incarnation != expected):
                self.source = context.state.zone_visit_sources.get((original.instance_id, expected), original)
            try:
                self._apply_from(context, targets)
            finally:
                self.source = original
            return
        # PAR-123: under a group trigger "it deals N damage" names the object that fired the
        # trigger, not this ability's source (Dragon Tempest) — deal from it for this resolution
        # only, since one effect instance serves every future firing of the ability.
        dealer_id = (context.trigger_event or {}).get(self.dealer_event_key)
        dealer = context.state.find_object(dealer_id)
        expected = ((context.trigger_event or {}).get("subject_zone_incarnations") or {}).get(self.dealer_event_key)
        if expected is not None and (dealer is None or dealer.zone_incarnation != expected):
            # RULE 608.2h/702.15c: use the firing object's departed source
            # characteristics, including temporary abilities it had then.
            dealer = context.state.zone_visit_sources.get((dealer_id, expected), dealer)
        if dealer is None:
            return
        original = self.source
        self.source = dealer
        try:
            self._apply_from(context, targets)
        finally:
            self.source = original

    def _apply_from(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        # Amount overrides are resolve-time questions; Raid reads the same
        # player declaration history as every other controller-scoped gate.
        self._state = context.state
        from .. import effect_conditions  # avoid the effect_conditions<->effects import cycle

        if not self.unpreventable and not (
            self.unpreventable_if is not None
            and effect_conditions.condition_holds(self.unpreventable_if, context, self.source, targets)
        ):
            self._apply_impl(context, targets)
            return
        # RULE 615.6: for the span of this one effect, no prevention shield
        # applies — flip the flag `_run_replacement_loop` checks, then
        # restore it so unrelated later damage this turn is unaffected.
        prior = context.state.damage_prevention_disabled
        context.state.damage_prevention_disabled = True
        try:
            self._apply_impl(context, targets)
        finally:
            context.state.damage_prevention_disabled = prior

    def _apply_impl(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.selector is not None:
            self._apply_selector(context, targets)
            return
        if self.recipient_subject == "trigger_subject_defender":
            # "~ deals 1 damage to the player or planeswalker **it's attacking**" (PAR-123, Hellrider):
            # what the attacker that fired the trigger was declared against (`combat_defender` — a
            # player, or a planeswalker/battle), read live off that attacker.
            attacker = context.state.find_object((context.trigger_event or {}).get("instance_id"))
            defender = getattr(attacker, "combat_defender", None) or {}
            if defender.get("kind") == "player":
                try:
                    recipient = context.state.player_by_id(defender.get("id"))
                except (KeyError, ValueError):
                    recipient = None
            else:
                recipient = context.state.find_object(defender.get("instance_id"))
            if recipient is not None:
                context.deal_damage(recipient, self._amount_for(recipient, context), self.source)
            return
        if self.recipient_subject == "trigger_subject_object":
            # "Whenever another creature you control enters, ~ deals 2 damage to **it**" (Marauding Raptor): the object the
            # firing event names, damaged only while it is still a battlefield permanent (RULE 608.2b).
            entered = context.state.find_object((context.trigger_event or {}).get("instance_id"))
            if entered is not None and getattr(entered, "zone", None) == Zone.BATTLEFIELD:
                context.deal_damage(entered, self._amount_for(entered, context), self.source)
            return
        if self.recipient_subject == "damage_recipient_target":
            # "…~ deals 2 damage to **that permanent or player**" (Ghyrson Starn, Kelermorph): whatever the firing DAMAGE
            # event dealt damage to (RULE 120.3), a player or a permanent still on the battlefield (RULE 608.2b).
            event = context.trigger_event or {}
            if event.get("is_player"):
                recipient = next((p for p in context.state.players if p.id == event.get("target_id")), None)
            else:
                recipient = context.state.find_object(event.get("target_id"))
                if getattr(recipient, "zone", None) != Zone.BATTLEFIELD:
                    recipient = None
            if recipient is not None:
                context.deal_damage(recipient, self._amount_for(recipient, context), self.source)
            return
        if self.recipient_subject == "attached_permanent_object":
            # "~ deals that much damage to **that creature**" under an Aura's own trigger (Guilty Conscience): the
            # host itself (RULE 303.4), damaged only while it is still a battlefield permanent.
            host_id = getattr(self.source, "attached_to", None)
            host = context.state.find_object(host_id) if host_id is not None else None
            if host is not None and getattr(host, "zone", None) == Zone.BATTLEFIELD:
                context.deal_damage(host, self._amount_for(host, context), self.source)
            return
        if self.recipient_subject == "previous_subject_player":
            recipient = context.previous_targets[0] if context.previous_targets else None
            if recipient in context.state.players:
                context.deal_damage(recipient, self._amount_for(recipient, context), self.source)
            return
        if self.recipient_subject == "previous_subject_object":
            # "~ deals N damage to **that creature**" (Spiked Pit Trap's results rows): the object an earlier
            # clause (or the header, RULE 601.2c) chose. Damage goes to it only while it is still on the
            # battlefield; an object that left is not damaged (the header target itself is rechecked at
            # resolution, RULE 608.2b).
            prev = list(context.previous_targets)
            obj = prev[0] if prev else None
            if obj is not None and getattr(obj, "zone", None) == Zone.BATTLEFIELD:
                context.deal_damage(obj, self._amount_for(obj, context), self.source)
            return
        if self.recipient_subject is not None:
            who = self.recipient_subject.rpartition("_")[0]  # strip trailing "_controller"
            obj = None
            if who == "attached_permanent":
                # MEC-47 (Leeching Licid): "…deals 1 damage to that player."
                # where "that player" is the enchanted creature's
                # controller — read live off the Aura's own `attached_to`.
                host_id = getattr(self.source, "attached_to", None)
                obj = self._attached_host or (context.state.find_object(host_id) if host_id is not None else None)
            elif who == "previous_subject":
                prev = list(context.previous_targets)
                obj = prev[0] if prev else None
            elif who == "damage_recipient":
                # "…that archer deals that much damage to **that creature's** controller" (Greatbow
                # Doyen): the creature the firing DAMAGE event's damage was dealt to.
                obj = context.state.find_object((context.trigger_event or {}).get("target_id"))
            elif who == "trigger_subject":
                ev = context.trigger_event or {}
                obj = context.state.find_object(ev.get("instance_id"))
                # RULE 608.2h / 400.7: a death event records its controller
                # before the move. A returned creature is a new object whose
                # current controller cannot replace that last-known value.
                if (obj is None or getattr(ev, "type", None) == EventType.DIES) and ev.get("controller_id") is not None:
                    try:
                        player = context.state.player_by_id(ev["controller_id"])
                    except (KeyError, ValueError):
                        player = None
                    if player is not None:
                        context.deal_damage(player, self._amount_for(None, context), self.source)
                    return
            controller_id = getattr(obj, "controller_id", None)
            # RULE 608.2h: a permanent this resolution destroyed is back under its owner; read its last-known controller.
            controller_id = (context.destroyed_controllers.get(getattr(obj, "instance_id", None)) or controller_id)
            if controller_id is not None:
                try:
                    player = context.state.player_by_id(controller_id)
                except (KeyError, ValueError):
                    player = None
                if player is not None:
                    context.deal_damage(player, self._amount_for(obj, context), self.source)
            return
        chosen = _chosen_targets(targets, len(targets or []) if (self.target_spec.per_player or self.target_spec.count_selector) else self.target_spec.effective_count, self.target, preserve_slots=self.divided)
        if self.divided:
            override = self.each_target_if_mana_color_spent or {}
            paid = getattr(self.source, "mana_by_color_spent_to_cast", None) or {}
            if override and int(paid.get(str(override.get("color", "")).upper(), 0)) >= int(override.get("threshold", 1)):
                # Sundering Stroke's Adamant branch replaces the divided pool
                # with the full printed amount to every already chosen target.
                for target in chosen:
                    if target is not None:
                        context.deal_damage(target, self._amount_for(target, context), self.source)
                return
            self._apply_divided(context, chosen)
            return
        # "targets only a single creature" (Imodane, the Pyrohammer) is a
        # property of *this effect's own* target_spec, not of the damage in
        # general — computed here, where that shape is known, and carried
        # onto the DAMAGE event by `RulesEngine.deal_damage`.
        single_target_hint = (
            self.selector is None and self.target_spec is not None
            and self.target_spec.count == 1 and not self.target_spec.optional
        )
        for target in chosen:
            amount = self._amount_for(target, context)
            excess = 0
            if self.excess_to_controller and getattr(target, "is_creature", False) and hasattr(target, "instance_id"):
                from .. import combat  # function-scoped: combat is a leaf module, avoid load-order cycles

                lethal = 1 if combat.has_deathtouch(self.source) else max(0, (target.toughness or 0) - (target.damage_marked or 0))
                excess = max(0, amount - lethal)
                amount -= excess
            context.deal_damage(
                target, amount, self.source,
                single_target_hint=single_target_hint,
            )
            if excess:
                owner = context.state.player_by_id(target.controller_id)
                context.deal_damage(owner, excess, self.source)
            if self.tap_target_if_colorless and getattr(target, "is_creature", False):
                colors = {str(c).upper() for c in (getattr(target, "colors", None) or set())}
                if not colors.intersection({"W", "U", "B", "R", "G"}):
                    # Reuse TapEffect so the normal TAPPED event and trigger
                    # path are preserved rather than directly flipping a flag.
                    from .attachments_transforms import TapEffect
                    TapEffect(source=self.source, target_kind="creature").apply(context, [target])

    def _apply_divided(self, context: GameContext, targets: list[Any]) -> None:
        """Split the pool across ``targets`` (RULE 601.2d) — see ``divided``."""
        if not targets:
            return
        # The pool is the resolved amount, so a computed X (Monstrous Onslaught's greatest power) divides too.
        total = self._amount_for(targets[0], context)
        total = total if isinstance(total, int) else 0
        if self.double_at is not None and total >= self.double_at:
            total *= 2  # RULE 107.3: "deals twice X … instead"
        if self.division is not None and len(self.division) == len(targets):
            amounts = [int(a) for a in self.division]
        elif self.divided_evenly:
            amounts = [total // len(targets)] * len(targets)
        else:
            base, extra = divmod(total, len(targets))
            amounts = [base + (1 if i < extra else 0) for i in range(len(targets))]
        for target, amount in zip(targets, amounts):
            if target is not None and amount > 0:
                context.deal_damage(target, amount, self.source)

    def _apply_selector(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.amount_per_recipient is not None and self.selector in ("each_player", "each_opponent"):
            controller = _controller_of(self.source, context)
            recipients = [player for player in context.state.living_players_apnap()
                          if self.selector == "each_player" or player is not controller]
            # RULE 608.2h / 120.3: measure every recipient before this one simultaneous damage instruction.
            amounts = [(player, self._measured(self.amount_per_recipient, context, [player]))
                       for player in recipients]
            for player, amount in amounts:
                context.deal_damage(player, amount, self.source)
            return
        # "Imodane deals that much damage to each opponent." — the mass-
        # selector sibling of `_amount_for`'s single-target read: `self.
        # amount` (the property below) takes no `context`, so the
        # trigger-event override is resolved into a local here instead,
        # once, and threaded through every `context.deal_damage` call this
        # method makes below (shadowing `self.amount` reads inline rather
        # than mutating shared state, since this effect instance is reused
        # across every future firing of the same permanent's ability).
        amount = self.amount
        if self.amount_from_trigger_event:
            event = context.trigger_event
            amount = int((event or {}).get(self.amount_from_trigger_event) or 0)
        if self.amount_from_count_selector:
            # "it deals damage to each opponent equal to your devotion to
            # red." (Fanatic of Mogis) — `_amount_for`'s own read, needed
            # here too since the mass-selector path never calls that method.
            from .. import continuous  # avoid the continuous↔effects import cycle

            controller_id_for_amount = getattr(self.source, "controller_id", None)
            amount = self.amount_plus_count_selector + self.amount_multiplier * continuous.count_selector(
                context.state, controller_id_for_amount, self.amount_from_count_selector, source=self.source,
            )
        if self.amount_from_noncreature_spells_cast_this_turn:
            caster = _event_player(context, key="player_id")
            amount = context.state.noncreature_spells_cast_this_turn.get(getattr(caster, "id", None), 0)
        if self.selector == "group":
            from ..continuous import group_selector_objects  # avoid the continuous↔effects cycle

            controller_id = getattr(_controller_of(self.source, context), "id", None)
            if self.group_player is not None:
                if self.group_player == "defending":
                    scoped = _defending_player_of(self.source, context)
                elif self.group_player == "event_player":
                    scoped = _event_scope_player(context)
                elif self.group_player == "previous_controller":
                    # "…deals 4 damage to target creature an opponent controls. Then ~ deals
                    # 2 damage to each other creature **that player** controls." — the
                    # earlier clause's target's controller (last-known, so it may have died).
                    prev = context.previous_targets[0] if context.previous_targets else None
                    owner_id = getattr(prev, "controller_id", None)
                    scoped = context.state.player_by_id(owner_id) if owner_id is not None else None
                else:
                    scoped = (targets or [self.target])[0] if (targets or self.target is not None) else None
                if scoped is None:
                    return
                # RULE 120.3 / 608.2h: a player supplies their own creatures;
                # a planeswalker supplies its controller's, while taking the hit itself.
                controller_id = (scoped.id if hasattr(scoped, "life")
                                 else getattr(scoped, "controller_id", None))
                if controller_id is None:
                    return
            group_amount = amount if self.group_amount is None else self.group_amount
            # Snapshot first: an early death must not skip a still-owed hit.
            for obj in list(group_selector_objects(context.state, controller_id, self.group, src=self.source)):
                context.deal_damage(obj, group_amount, self.source)
            if self.group_and_players == "scoped_player":
                context.deal_damage(scoped, amount, self.source)
            elif self.group_and_players is not None:
                for player in list(context.state.living_players()):
                    if self.group_and_players == "each_opponent" and player.id == getattr(self.source, "controller_id", None):
                        continue
                    context.deal_damage(player, amount, self.source)
            return
        if self.selector == "attacked_object":
            # "…deals X damage to the player or planeswalker it's attacking." (Myr Battlesphere) — the
            # thing this attacker was declared against (`combat_defender`), a player or a permanent.
            spec = getattr(self.source, "combat_defender", None) or {}
            if spec.get("kind") == "player":
                victim = context.state.player_by_id(spec.get("id"))
            else:
                # RULE 506.3: a planeswalker/battle defender spec names the permanent as ``instance_id``.
                object_id = spec.get("instance_id", spec.get("id"))
                victim = context.state.find_object(object_id) if object_id is not None else None
            if victim is not None:
                context.deal_damage(victim, amount, self.source)
            return
        if self.selector == "defending_player":
            # Simian Sling's "it deals 1 damage to defending player" — the
            # same per-firing dynamic-defender resolution afflict's
            # `LoseLifeEffect` selector uses (`_defending_player_of`), just
            # dealing damage instead of a direct life loss.
            player = _defending_player_of(self.source, context)
            if player is not None:
                if self.amount_from_defending_player_hand_size:
                    amount = len(player.hand)
                context.deal_damage(player, amount, self.source)
            return
        controller_id = getattr(self.source, "controller_id", None)
        if self.selector == "controller":
            # "it deals 1 damage to **you**" (Mana Vault) — the source's own
            # controller, and only them.
            player = _controller_of(self.source, context)
            if player is not None:
                context.deal_damage(player, amount, self.source)
            return
        if self.selector == "acting_player":
            # "...unless that player has ~ deal 2 damage to them." (Blazing Salvo): the damage lands on whoever chose
            # it; a source that left play still deals it (RULE 113.7a / 608.2h last known information).
            acting = context.acting_player_id or context.resolving_controller_id
            player = context.state.player_by_id(acting) if acting is not None else None
            if player is not None:
                context.deal_damage(player, amount, self.source)
            return
        if self.selector == "self":
            # "~ deals 1 damage to itself." (Stuffy Doll)
            if self.source is not None:
                context.deal_damage(self.source, amount, self.source)
            return
        if self.selector == "active_player":
            player = context.state.active_player
            if player is not None:
                context.deal_damage(player, amount, self.source)
            return
        if self.selector == "each_creature_blocking_source":
            src_id = getattr(self.source, "instance_id", None)
            if src_id is None:
                return
            for obj in list(context.state.battlefield):
                if obj.is_creature and getattr(obj, "blocking", None) == src_id:
                    context.deal_damage(obj, amount, self.source)
            return
        if self.selector == "random_opponent":
            # "choose an opponent at random. ~ deals damage equal to that spell's mana value to that player" (Vial Smasher
            # the Fierce) — RULE 706's reproducible pick among the controller's living opponents.
            opponents = [p for p in context.state.living_players() if p.id != controller_id]
            victim = context.engine.random_choice(opponents)
            if victim is not None:
                context.deal_damage(victim, amount, self.source)
            return
        if self.selector in ("random_any_target", "random_target_opponent"):
            # RULE 115.1, 115.4, 706: "any target / target opponent chosen at random" targets, the random pick being the
            # announcement: only a legal target for this source qualifies (no hexproof, shroud or protection from it;
            # `targeting.legal_targets` also applies player hexproof, Leyline of Sanctity).
            from ..targeting import TargetSpec, legal_targets

            kind = "any" if self.selector == "random_any_target" else "opponent"
            options = legal_targets(context.state, controller_id, TargetSpec(kind=kind), source=self.source)
            option = context.engine.random_choice(options)
            victim = None
            if option is not None:
                victim = (context.state.player_by_id(option["player_id"]) if "player_id" in option
                          else context.state.find_object(option["instance_id"]))
            if victim is not None:
                context.deal_damage(victim, amount, self.source)
            return
        if self.selector == "random_opponent_creature":
            # RULE 706: "a creature an opponent controls chosen at random" (Cinderheart Giant) -- not a target.
            pool = [o for o in context.state.permanents() if o.is_creature and o.controller_id != controller_id]
            victim = context.engine.random_choice(pool)
            if victim is not None:
                context.deal_damage(victim, amount, self.source)
            return
        if self.selector == "random_opponent_or_planeswalker":
            # "choose an opponent at random. ~ deals damage … to that player or a planeswalker that player
            # controls" (Vial Smasher the Fierce): the opponent is random (RULE 706), the recipient is the
            # controller's pick between them and their planeswalkers (RULE 120.3) — asked only when there is one.
            opponents = [p for p in context.state.living_players() if p.id != controller_id]
            victim = context.engine.random_choice(opponents)
            if victim is None:
                return
            walkers = [o for o in context.state.battlefield if o.is_planeswalker and o.controller_id == victim.id]
            if not walkers:
                context.deal_damage(victim, amount, self.source)
                return
            context.engine._request_damage_recipient(
                context.state.player_by_id(controller_id), self.source, amount, victim, walkers,
            )
            return
        if self.selector == "event_player":
            # "whenever a player casts a spell, ~ deals 2 damage to that
            # player." (Spellshock) — the caster named by the SPELL_CAST
            # event that fired this trigger, read via the same
            # `_event_player` helper `PayCostThenEffect` uses.
            # `PLAYER_ATTACKED` (Emberwilde Captain: "whenever an opponent attacks you ... deals damage to that
            # player") names the attacker ``attacking_player_id`` instead.
            if _is_defending_combat_event(context):
                # RULE 508.1b: "whenever ~ attacks / becomes blocked, it deals N damage to that player" is the
                # attacked player; the event's ``player_id`` is the attacker's own controller.
                player = _combat_defending_player(context)
            else:
                player = _event_player(context, key="player_id") or _event_player(context, key="attacking_player_id")
            if player is not None:
                context.deal_damage(player, amount, self.source)
            return
        if self.selector == "event_damaged_player":
            player = _event_player(context, key="target_id")
            if player is not None:
                context.deal_damage(player, amount, self.source)
            return
        if self.selector == "event_controller":
            # "Whenever a land enters, ~ deals N damage to that land's
            # controller." (Zo-Zu the Punisher) — see `_DAMAGE_SELECTORS`'
            # own docstring for why this differs from ``event_player``.
            player = _event_player(context)
            if player is not None:
                context.deal_damage(player, amount, self.source)
            return
        if self.selector == "each_creature_controller":
            # "Each creature deals 1 damage to its controller." (Rakdos
            # Charm) — snapshot the list first: a creature's own damage can
            # kill its controller's other creatures via state-based actions
            # mid-loop, which must not skip or reorder anyone still owed a
            # hit.
            for obj in list(context.state.battlefield):
                if not obj.is_creature:
                    continue
                owner = context.state.player_by_id(obj.controller_id)
                if owner is not None:
                    context.deal_damage(owner, amount, obj)
            return
        excluded_recipient = None
        if self.selector == "each_other_opponent":
            # RULE 109.5 / 113.8: "opponent" is relative to the resolving
            # ability's controller, even if its source has changed hands.
            controller_id = getattr(_controller_of(self.source, context), "id", None)
            event = context.trigger_event or {}
            excluded_recipient = event.get("target_id")
        for player in context.state.living_players():
            if self.selector in ("each_opponent", "each_other_opponent") and player.id == controller_id:
                continue
            if player.id == excluded_recipient:
                continue
            context.deal_damage(player, amount, self.source)


#: `DrawCardEffect`'s ``count_selector`` vocabulary — a per-object dynamic
#: draw count (RULE 601.2c-style variable amount), the same "count instead
#: of a flat number" shape `continuous._pt_mod_count` uses for a per-count
#: anthem. Wyleth, Soul of Steel's "draw a card for each Aura and Equipment
#: attached to it"; ``"opponents_you_have"`` (Struggle for Project Purity's
#: Brotherhood mode: "each opponent draws a card. You draw a card for each
#: card drawn this way.") approximates "cards drawn this way" as the
#: opponent count — exact whenever nothing prevented an opponent's draw,
#: the same "auto-resolve the common case" simplification `ProliferateEffect`/
#: `SacrificeEffect` already use elsewhere in this engine.
_DRAW_COUNT_SELECTORS: frozenset[str] = frozenset(
    {
        "auras_and_equipment_attached_to_self", "opponents_you_have", "burden_counters_on_self",
        # "Target player draws cards equal to half the number of cards in
        # their library… Round up." (MEC-43 round 2, Peer into the Abyss)
        # — read off the *resolved drawing player's own* library, not the
        # ability's controller (`amount_from_half_own_life`'s sibling for
        # "half your life" is always the caster; this one is always
        # whoever the target/`player` param resolves to).
        "half_target_library_round_up",
    }
)


def _attached_auras_and_equipment_count(context: GameContext, source: Optional["GameObject"]) -> int:
    if source is None:
        return 0
    return sum(
        1 for o in context.state.battlefield
        if o.attached_to == source.instance_id
        and (o.has_subtype("aura") or o.has_subtype("equipment"))
    )


class DrawIfTriggerObjectGreatestPowerEffect(GameEffect):
    """"…its controller may draw a card if its power is greater than each
    other creature's power." (Selvala, Heart of the Wilds, MEC-43) — "its"
    (RULE 603.1) is the firing `EventType.ENTERS_BATTLEFIELD` event's own
    object, not a fixed subject; the comparison is a strict "greater than
    **each** other creature" (a tie with even one other creature
    disqualifies it), re-evaluated live off the board at resolution rather
    than snapshotted at trigger time.

    The comparison is checked first (nothing is asked when it fails), then the
    entering creature's controller is asked ("its controller **may** draw",
    RULE 603.1) through the same `optional` node every other "its controller
    may draw a card" uses (Edric), so the answer, undo and clone are shared.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        instance_id = event.get("instance_id")
        obj = context.state.find_object(instance_id) if instance_id is not None else None
        if obj is None or not obj.is_creature:
            return
        power = obj.power or 0
        others = [o for o in context.state.permanents() if o.is_creature and o is not obj]
        if any((o.power or 0) >= power for o in others):
            return
        if not obj.controller_id:
            return
        from .composition import OptionalEffect

        controller_referent = {"of": "entering", "as": "controller"}
        OptionalEffect(
            [{"type": "draw", "params": {"count": 1, "player": dict(controller_referent)}}],
            player=dict(controller_referent), source=self.source,
        ).apply(context, targets)


class DiscardDrawnSinceEffect(GameEffect):
    """Internal tail: choose only completed draws from this resolution window."""

    def __init__(self, player_id, before, count=1, source=None):
        super().__init__(source)
        self.player_id, self.before, self.count = player_id, before, count

    def apply(self, context, targets=None):
        player = context.state.player_by_id(self.player_id)
        if player is None:
            return
        visits = {}
        for event in context.state.event_log[self.before:]:
            if event.type == EventType.DRAW and event.get('player_id') == self.player_id:
                for instance_id in event.get('instance_ids') or []:
                    visits[instance_id] = (event.get('zone_incarnations') or {}).get(str(instance_id))
        candidates = [obj for obj in player.hand
                      if obj.instance_id in visits and obj.zone_incarnation == visits[obj.instance_id]]
        context.engine._request_choose_objects(player, candidates, 'discard', count=self.count,
                                              source=self.source, prompt='Wirf eine der gerade gezogenen Karten ab')


class DrawThenDiscardDrawnEffect(GameEffect):
    """RULE 608.2c/400.7: draw, then discard only a card actually drawn this way."""

    def __init__(self, count=2, discard_count=1, source=None):
        super().__init__(source)
        self.count, self.discard_count = count, discard_count

    def apply(self, context, targets=None):
        player = _controller_of(self.source, context)
        if player is None:
            return
        before = len(context.state.event_log)
        _apply_effects_partitioned([
            DrawCardEffect(count=self.count, player=player, source=self.source),
            DiscardDrawnSinceEffect(player.id, before, self.discard_count, source=self.source),
        ], context, None, None, self.source)


#: `DrawCardEffect.player` sentinel: the owner of the card the previous instruction of this resolution moved.
PREVIOUS_TARGET_OWNER = "previous_target_owner"
#: `DrawCardEffect.player` sentinel: the owner of the ability's own source ("~'s owner shuffles it into their library and
#: draws three cards", Gandalf: the source left the battlefield, but an owner never changes, RULE 108.3).
SOURCE_OWNER = "source_owner"


class DrawCardEffect(GameEffect):
    """Draw ``count`` cards for the effect's controller (or a target player)
    — or, with ``count_selector`` set, a per-object dynamic count instead of
    a flat number (Wyleth, Soul of Steel's "draw a card for each Aura and
    Equipment attached to it"). ``selector="each_player"``/``"each_opponent"``
    (Struggle for Project Purity's Brotherhood mode: "each opponent draws a
    card") is instead a mass, untargeted draw for every matching living
    player — mirrors `AddPlayerCountersEffect.selector`'s shape.
    """

    def __init__(
        self,
        count: int = 1,
        player: Any = None,
        source: Optional["GameObject"] = None,
        count_selector: Optional[str] = None,
        target_kind: Optional[str] = None,
        selector: Optional[str] = None,
        target_count: int = 1,
        target_optional: bool = False,
    ) -> None:
        super().__init__(source)
        #: How many cards: a number, or an `effect_amounts` operand measured at resolution
        #: ("draw cards equal to its power", "that many", "a card for each -1/-1 counter on it").
        self.count = count
        self.player = player
        self.count_selector = count_selector if count_selector in _DRAW_COUNT_SELECTORS else None
        self.selector = (
            selector
            if selector in ("each_player", "each_opponent", "attacking_player", "event_player")
            else None
        )
        # "Target player draws N cards" (Sign in Blood-shaped) — a genuine
        # RULE 115 target, unlike the untargeted default (most draw effects
        # just draw for their own controller).
        # ``target_count``/``target_optional`` widen it to "any number of target opponents each draw a card"
        # (Communal Brewing — RULE 115.1a's "up to N"): every chosen player draws.
        self.target_spec = (
            TargetSpec(kind=target_kind, optional=bool(target_optional), count=max(1, int(target_count)))
            if target_kind is not None else None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        count = self._measured(self.count, context, targets)
        if self.target_spec is not None and (self.target_spec.count > 1 or self.target_spec.optional):
            drawers = [chosen for chosen in list(targets or [])[:self.target_spec.count]
                       if getattr(chosen, "instance_id", None) is None and getattr(chosen, "id", None) is not None]
            _apply_effects_partitioned([DrawCardEffect(count=count, player=p, source=self.source) for p in drawers],
                                      context, None, None, self.source)
            return
        if self.player == SOURCE_OWNER:
            try:
                owner = context.state.player_by_id(self.source.owner_id) if self.source is not None else None
            except (KeyError, ValueError):
                owner = None
            if owner is not None:
                context.draw(owner, count)
            return
        if self.player == PREVIOUS_TARGET_OWNER:
            # RULE 608.2c: "The owner of target permanent shuffles it into their library, then draws two cards."
            # (Oblation) -- the later instruction's omitted subject is the same owner, whose card the previous
            # instruction moved (an owner never changes with the zone, RULE 108.3).
            prev = list(context.previous_targets)
            owner = next((getattr(p, "owner_id", None) for p in prev if getattr(p, "owner_id", None) is not None), None)
            try:
                drawer = context.state.player_by_id(owner) if owner is not None else None
            except (KeyError, ValueError):
                drawer = None
            if drawer is not None:
                context.draw(drawer, count)
            return
        if self.selector == "event_player":
            # "…you and the controller of those creatures each draw a card." (Nelly Borca,
            # MEC-104) — the player the firing event names (``player_id``: the combat-damage
            # aggregate's contributing creatures' controller).
            eid = (context.trigger_event or {}).get("player_id")
            try:
                drawer = context.state.player_by_id(eid) if eid is not None else None
            except (KeyError, ValueError):
                drawer = None
            if drawer is not None:
                context.draw(drawer, count)
            return
        if self.selector == "attacking_player":
            # "…that attacking player draws a card…" (Breena, the Demagogue)
            # — whoever the firing `PLAYER_ATTACKED` aggregate names as the
            # attacker, not this ability's controller.
            aid = (context.trigger_event or {}).get("attacking_player_id")
            try:
                drawer = context.state.player_by_id(aid) if aid is not None else None
            except (KeyError, ValueError):
                drawer = None
            if drawer is not None:
                context.draw(drawer, count)
            return
        if self.selector in ("each_player", "each_opponent"):
            controller_id = getattr(self.source, "controller_id", None)
            drawers = [p for p in context.state.living_players_apnap()
                       if self.selector != "each_opponent" or p.id != controller_id]
            _apply_effects_partitioned([DrawCardEffect(count=count, player=p, source=self.source) for p in drawers],
                                      context, None, None, self.source)
            return
        # Like `GainLifeEffect`/`LoseLifeEffect`: only consume the shared
        # `targets` list when this effect actually declared a target_spec
        # of its own (`target_kind` set) — otherwise a `targets[0]` left
        # over from a *different* targeting effect in the same resolution
        # (Deathrite Shaman-shaped "Exile target creature card... Draw a
        # card.", or a delayed trigger that inherited its arming
        # resolution's own targets) would silently get handed to
        # `RulesEngine.draw` as if it were a chosen player.
        explicit = self.player
        if isinstance(explicit, int) and not isinstance(explicit, bool):
            # A granted trigger's body naming its grantor (`continuous.GRANTOR_SENTINEL`, resolved to an object id):
            # "…whenever either of those creatures deals combat damage, **you** draw a card" (Tamiyo, Field
            # Researcher) — the grantor's controller, not the creature's.
            grantor = context.state.find_object(explicit)
            try:
                explicit = context.state.player_by_id(getattr(grantor, "controller_id", None))
            except (KeyError, ValueError):
                return
        player = self._resolve_target_or_controller(context, targets, explicit=explicit)

        count = self._resolve_amount_override(
            count,
            [
                (
                    self.count_selector == "auras_and_equipment_attached_to_self",
                    lambda: _attached_auras_and_equipment_count(context, self.source),
                ),
                (
                    self.count_selector == "opponents_you_have",
                    lambda: sum(
                        1 for p in context.state.living_players()
                        if p.id != getattr(self.source, "controller_id", None)
                    ),
                ),
                (
                    # "…draw a card for each burden counter on The One Ring." — read *after*
                    # this same activation's own ``add_counters`` effect has already placed this
                    # turn's counter (RULE 608.2b, effects in printed order), so the count
                    # includes it.
                    self.count_selector == "burden_counters_on_self",
                    lambda: int((getattr(self.source, "counters", None) or {}).get("burden", 0)),
                ),
                (
                    self.count_selector == "half_target_library_round_up",
                    # ceiling division (RULE 107.3 rounds up)
                    lambda: -(-len(getattr(player, "library", None) or []) // 2),
                ),
            ],
            stop_at_first=True,
        )
        context.draw(player, count)


class DrawPerAttachedAuraControllerEffect(GameEffect):
    """"Whenever an enchanted creature dies, draw a card for each Aura you
    controlled that was attached to it." (Hateful Eidolon, PAR-60.)

    Reads the firing DIES event's ``attached_aura_controller_ids`` snapshot
    (`RulesEngine._move_to_graveyard` records it while the dying creature —
    and its Auras — are still on the battlefield, RULE 603.6a) and draws one
    card per entry equal to this ability's own controller id. Zero matching
    Auras draws nothing.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        ids = list((context.trigger_event or {}).get("attached_aura_controller_ids") or [])
        n = sum(1 for c in ids if c == cid)
        if n <= 0:
            return
        try:
            player = context.state.player_by_id(cid)
        except (KeyError, ValueError):
            return
        context.draw(player, n)






class DrawEachPlayerWithCreaturePowerEffect(GameEffect):
    """Each player controlling a creature with power at least ``min_power`` draws.

    This is a simultaneous-condition sweep: eligibility is checked before a
    following board wipe changes the battlefield (Shatter the Sky).
    """
    def __init__(self, min_power: int = 4, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.min_power = min_power

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        for player in context.state.living_players():
            if any(
                obj.is_creature and obj.power >= self.min_power
                for obj in context.state.permanents_controlled_by(player.id)
            ):
                context.draw(player, 1)


class DrawControlledChosenCreatureTypeEffect(GameEffect):
    """Draw for each creature of this spell's resolve-time chosen type."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from .. import continuous
        player = _controller_of(self.source, context)
        chosen = getattr(self.source, "chosen_type", None)
        if player is None or not chosen:
            return
        count = sum(
            1 for obj in context.state.permanents_controlled_by(player.id)
            if obj.is_creature and continuous.has_subtype(obj, chosen)
        )
        context.draw(player, count)


class SylvanLibraryEffect(GameEffect):
    """"At the beginning of your draw step, you may draw two additional
    cards. If you do, choose two cards in your hand drawn this turn. For
    each of those cards, pay 4 life or put the card on top of your
    library." (Sylvan Library, MEC-40)

    The whole ability's own `TriggeredAbility.optional=True` already models
    the "you may draw" gate (declining draws nothing, so there's nothing
    left to choose from afterward) — this effect is the "if you do"
    continuation: draw ``count`` more, then hand the *specific just-drawn
    objects* to `RulesEngine._request_pay_life_or_return_to_library`'s own
    sequential per-card chooser.

    **Documented simplification**: doesn't offer a genuine "choose which
    two" decision when more than ``count`` cards were drawn this turn (a
    second simultaneous draw effect, rare) — always processes the most
    recently drawn ``count`` (`GameState.cards_drawn_this_turn_ids`), which
    is always exactly this ability's own two in the overwhelming common
    case (nothing else draws in the same window).
    """

    def __init__(
        self, life: int = 4, count: int = 2, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.life = life
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        context.engine.draw(player, self.count)
        drawn_ids = set(
            context.state.cards_drawn_this_turn_ids.get(player.id, [])[-self.count:]
        )
        objs = [o for o in player.hand if o.instance_id in drawn_ids]
        context.engine._request_pay_life_or_return_to_library(player, objs, amount=self.life)


def _reveal_whose_player(
    whose: str, source: Optional["GameObject"], context: GameContext,
    targets: Optional[list[Any]] = None,
) -> Optional["Player"]:
    """The player a `reveal_top` / `put_revealed_card` clause acts on."""
    if whose == "defending_player":
        return _defending_player_of(source, context)
    if whose == "target":
        # "Each player reveals the top card of **their** library" (Selvala) — the `for_each` item handed to the
        # body as its target, whoever it is (not the ability's controller).
        item = targets[0] if targets else None
        return item if item is not None and getattr(item, "instance_id", None) is None else None
    return _controller_of(source, context)


class RevealTopEffect(GameEffect):
    """RULE 701.20 — reveal the top card of a library, and stash it as
    `GameContext.revealed_card` so a following `if_else`/`bind` clause can
    ask about it (``of: "revealed"``) — "reveal the top card of your
    library. If it's a land card, …" (Goblin Guide, Dark Confidant,
    Thrasios). ENG-37 B5: the referent half of retiring the `reveal_top_*`
    fusion family.

    Records the card and emits a public REVEAL event. Acting on it
    (move to hand/battlefield, lose life, …) is a separate body clause. An empty library reveals nothing
    and leaves `revealed_card` as it was reset to (``None``).
    """

    def __init__(self, whose: str = "you", source: Optional["GameObject"] = None, look: bool = False) -> None:
        super().__init__(source)
        self.whose = str(whose or "you")
        #: "look at the top card of your library" (Kinship): the card is remembered for the clauses that follow but no
        #: REVEAL event is published, so it stays hidden until a later `reveal_top` reveals it.
        self.look = bool(look)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        context.revealed_card = None
        context.revealed_objects = []
        if self.look:
            # RULE 701.20 / 400.2: looking is not revealing; only the effect's controller learns the card.
            player = _reveal_whose_player(self.whose, self.source, context, targets)
            if player is not None and player.library:
                context.revealed_card = player.library[-1]
                context.revealed_objects = [context.revealed_card]
            return
        if self.whose == "each_player":
            # RULE 701.20 / 608.2c: finish every reveal before any draw.
            for player in context.state.living_players_apnap():
                if player.library:
                    card = player.library[-1]
                    context.revealed_objects.append(card)
                    context.state.fire_event(GameEvent(
                        EventType.REVEAL, player_id=player.id, object=card.name,
                        instance_id=card.instance_id, from_zone=Zone.LIBRARY.value,
                    ))
            return
        player = _reveal_whose_player(self.whose, self.source, context, targets)
        if player is None or not player.library:
            return
        context.revealed_card = player.library[-1]
        context.revealed_objects = [context.revealed_card]
        context.state.fire_event(GameEvent(
            EventType.REVEAL, player_id=player.id, object=context.revealed_card.name,
            instance_id=context.revealed_card.instance_id, from_zone=Zone.LIBRARY.value,
        ))


class PutRevealedCardEffect(GameEffect):
    """Move `GameContext.revealed_card` (a `RevealTopEffect` clause set it,
    RULE 701.20) from the top of its owner's library to ``destination``:
    ``"hand"`` (RULE 121.4 — *not* a draw, so no draw replacement /
    "whenever you draw" trigger fires), ``"battlefield"`` or
    ``"battlefield_tapped"``.

    A no-op if nothing was revealed, or if the card is no longer on top of
    that library (an intervening clause moved it). ENG-37 B5.
    """

    def __init__(
        self, destination: str = "hand", whose: str = "you",
        source: Optional["GameObject"] = None, fights_source: bool = False,
    ) -> None:
        super().__init__(source)
        self.destination = str(destination or "hand")
        self.whose = str(whose or "you")
        #: "When you put a creature card onto the battlefield this way, **it fights ~**." (Hans Eriksson) — RULE
        #: 603.12 reflexive trigger fired once the card is on the battlefield; the fight (RULE 701.14) is its payoff.
        self.fights_source = bool(fights_source)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        card = getattr(context, "revealed_card", None)
        if card is None:
            return
        player = _reveal_whose_player(self.whose, self.source, context, targets)
        if player is None or not player.library or player.library[-1] is not card:
            return
        from ..effect_conditions import revealed_card_on_library_top
        if not revealed_card_on_library_top(context):
            return
        if self.destination == "exile":
            context.exile(card)
            return
        if self.destination == "battlefield_attacking":
            # RULE 508.4: "…onto the battlefield tapped and attacking" — the shared entry path applies entry
            # counters, fires the enters event and puts the card into the source's combat.
            player.library.pop()
            defending = _defending_player_of(self.source, context) if self.fights_source else None
            context.engine._put_searched_card(
                player, card, "battlefield_attacking",
                attacking_player_id=defending.id if defending is not None else None,
            )
            if self.fights_source and card.zone == Zone.BATTLEFIELD:
                context.enqueue_reflexive_trigger(
                    [{"type": "fight", "params": {"fighter_kind": "trigger_subject", "other_kind": None}}],
                    self.source,
                    GameEvent(
                        EventType.ENTERS_BATTLEFIELD, controller_id=player.id, object=card.name,
                        instance_id=card.instance_id, from_zone="library",
                    ),
                )
            return
        player.library.pop()
        if self.destination == "graveyard":
            # PAR-280, RULE 701.20 + 614.1: Sin Prodder's "put that card into your graveyard" -- the shared mover
            # applies a graveyard replacement to the card just taken off the library.
            context.engine._put_searched_card(player, card, "graveyard")
        elif self.destination in ("battlefield", "battlefield_tapped"):
            card.zone = Zone.BATTLEFIELD
            card.tapped = self.destination == "battlefield_tapped"
            context.state.add_to_battlefield(card)
            context.state.fire_event(GameEvent(
                EventType.ENTERS_BATTLEFIELD, controller_id=player.id, object=card.name,
                from_zone=Zone.LIBRARY.value,
                instance_id=card.instance_id, object_types=sorted(card.type_words),
            ))
        else:
            player.add_to_zone(card, Zone.HAND)


class CastRevealedCardFreeEffect(GameEffect):
    """"You may cast that card without paying its mana cost." acting on
    `GameContext.revealed_card` (a `RevealTopEffect` clause set it) —
    Powerbalance's own "if you do, you may cast that card … if the two
    spells have the same mana value" (the mana-value gate is a sibling
    `if_else` clause). Opens `_request_choose_objects`' existing
    ``"cast_free"`` action over the one revealed card, ``optional`` so the
    player may decline (RULE 601.2b). A no-op if nothing was revealed.
    ENG-37 B5.
    """

    def __init__(self, whose: str = "you", source: Optional["GameObject"] = None, bottom_if_not_cast: bool = False,
                 include_lands: bool = False) -> None:
        super().__init__(source)
        self.whose = str(whose or "you")
        #: "you may play that card without paying its mana cost" (Leaf-Crowned Elder): a land card may be played too
        #: (RULE 305.1), through the resolution-play offer rather than the spell-only "cast_free" pick.
        self.include_lands = bool(include_lands)
        #: "If you don't cast it, put it on the bottom of your library" (Descendants' Path): the revealed card, still in the
        #: library, goes to the bottom once the offer closes without a cast (also when nothing can be cast, RULE 608.2c).
        self.bottom_if_not_cast = bool(bottom_if_not_cast)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        card = getattr(context, "revealed_card", None)
        if card is None:
            return
        player = _reveal_whose_player(self.whose, self.source, context, targets)
        if player is None:
            return
        if self.include_lands:
            context.engine._request_resolution_play(
                player, [card], only_spells=False, zone=card.zone.value, source=self.source,
            )
            return
        if self.bottom_if_not_cast:
            context.engine._request_resolution_play(
                player, [card], only_spells=True, zone=card.zone.value, bottom_remaining=[card.instance_id],
                bottom_visits={str(card.instance_id): card.zone_incarnation}, source=self.source,
            )
            return
        context.choose_objects(
            player, [card], "cast_free", count=1, optional=True, source=self.source,
        )


class DiscardEffect(GameEffect):
    """Make a player discard ``count`` cards — an interactive choice (RULE
    701.8: the discarding player, not this effect's controller, picks which
    cards), the looting-shaped template ("draw a card, then discard a
    card") shares with a directly-targeted forced discard (Mind Rot).

    ``target_kind="player"`` ("target player/opponent discards N cards")
    opts into a real RULE 115 target, exactly as `GainLifeEffect`'s own
    ``target_kind`` does — and for the same reason: without a declared
    `target_spec` this effect must *not* read ``targets[0]``, since any
    targets present would belong to a different effect on the same
    ability. ``scope`` ("each_player"/"each_opponent") is the untargeted
    mass form (RULE 601.2c), which hits everyone rather than one pick.

    ``draw_per_discard`` (MEC-43 round 4C, Syphon Mind — "Each other player
    discards a card. You draw a card for each card discarded this way.")
    queues a ``draw`` `EffectSpec` as `discard_choice`'s own ``then_specs``
    for every player asked to discard, so this effect's own controller
    draws ``count`` cards *per player who actually discarded* — not a flat
    amount, and not double-counted for a player whose hand was already
    empty (`_request_choose_objects` only ever runs its "if you do" tail
    when at least one card was actually picked). Deliberately built on the
    discard's own resolution rather than a `GameContext` same-resolution
    accumulator (`life_lost_this_way`'s idiom): unlike a destroy/life-loss,
    a non-forced discard is *interactive* (RULE 701.8 — the discarding
    player picks which card), so the true count isn't known until each
    `pending_choice` actually resolves, possibly turns of real time later
    in a multiplayer game; threading it through as a follow-up effect
    keeps the draw honest no matter how long that takes.

    ``player`` also accepts a ``{"of": …, "as": "controller"|"owner"}``
    referent (PAR-115, "destroy target creature. **its controller**
    discards a card.") — resolved the same way `GainLifeEffect`/
    `LoseLifeEffect`/`DrawCardEffect` already read one, through
    `GameEffect._operand_player`.
    """

    def __init__(
        self,
        count: int = 1,
        player: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        scope: Optional[str] = None,
        player_from_trigger_event: bool = False,
        draw_per_discard: bool = False,
        previous_subject: bool = False,
        random: bool = False,
        whole_hand: bool = False,
        count_max: Optional[int] = None,
        then_draw_discarded: bool = False,
        then_draw_hand_size: bool = False,
        filter: Optional[dict[str, Any]] = None,
        unless_discard: Optional[dict[str, Any]] = None,
        player_id: Optional[str] = None,
        hand_fraction: Optional[dict[str, Any]] = None,
        hand_criteria: Optional[dict[str, Any]] = None,
        reveal_hand: bool = False,
        any_number: bool = False,
        then_add_mana: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.count = count
        self.player = player
        #: "You may discard **any number of cards**" (Neheb, Dreadhorde Champion): the optional ceiling is the discarding
        #: player's own hand size when they discard (RULE 701.8, 601.2b), not a printed number.
        self.any_number = bool(any_number)
        #: "...add that much {R}" (Neheb): ``{"color": "R", "keep_until": "end_of_turn"}`` queued after the discard as
        #: mana equal to the number actually discarded (see `DiscardCardsDiscardedDeltaDrawEffect`).
        self.then_add_mana = dict(then_add_mana) if then_add_mana else None
        #: PAR-291 M3 "target player reveals their hand and discards all **<class>** cards" (Amnesia, Trapfinder's
        #: Trick, Shatter Assumptions): a `card_query` criteria; every matching hand card is discarded without a
        #: choice (RULE 701.8), ``count`` is ignored. Shown to all by the discard itself.
        self.hand_criteria = dict(hand_criteria) if hand_criteria is not None else None
        #: "...**reveals their hand** and discards all ..." (RULE 701.20a): the whole hand becomes public first.
        self.reveal_hand = bool(reveal_hand)
        #: PAR-320 "target opponent discards **half the cards in their hand**, rounded down" (Lord Xander) --
        #: ``{"divisor": 2, "round_up": bool}``, counted over that player's own hand when they discard (RULE 107.1a
        #: rounds down unless the card says up); ``count`` is ignored then.
        fraction = hand_fraction if isinstance(hand_fraction, dict) else {}
        divisor = fraction.get("divisor")
        self.hand_fraction = (
            {"divisor": divisor, "round_up": bool(fraction.get("round_up"))}
            if isinstance(divisor, int) and not isinstance(divisor, bool) and divisor in (2, 3) else None
        )
        #: "Discard N cards **unless** you discard a `<quality>` card." (Thirst for Knowledge, Compulsive
        #: Research, Alpharael) — the discarding player may instead discard one hand card matching this
        #: filter (``{"card_type": "land"}`` / ``{"nonland": True}`` / ``{"subtype": "pirate"}`` / ``{"card_types": ["instant",
        #: "sorcery"]}`` / ``{"card_type": "land", "basic": True}``); declining —
        #: or holding no such card — discards ``count`` cards as usual (RULE 608.2, the choice is theirs).
        self.unless_discard = dict(unless_discard) if unless_discard else None
        #: An explicit discarding player by id — what the "declined, so discard N" branch of
        #: ``unless_discard`` carries across the choice (serialized specs hold no `Player`).
        self.player_id = player_id
        #: "…discards all cards with that spell's mana value." (PAR-74,
        #: Infernal Kirin) — RULE 601.2c's non-interactive "all `<filter>`"
        #: mass discard, unlike every other mode above (all RULE 701.8
        #: player choices over a *count*). Only ``mana_value_from_trigger_
        #: event`` is recognized so far (`DestroyEffect.filter`'s identical
        #: key, same PAR-71 "that spell's mana value" referent) — a closed,
        #: fail-closed vocabulary the same way `DestroyEffect.filter` is.
        self.filter = dict(filter) if filter else None
        #: "Discard **up to** N cards[, then draw that many]." (Cathartic
        #: Pyre mode 2, Kinetic Augur, Daretti +2 — ENG-37 B7 retired the
        #: fused `discard_up_to_then_draw_that_many` type here.) ``count_max``
        #: makes the interactive discard a ceiling, not a quota (RULE 601.2b
        #: over each pick); ``then_draw_discarded`` queues
        #: `draw_cards_discarded_delta` as the choice's own ``then_specs``,
        #: so the draw is exactly the number *actually* discarded (the
        #: `GameState.cards_discarded_this_turn` delta, which survives the
        #: `pending_choice` pause because it lives on the state).
        self.count_max = int(count_max) if count_max is not None else None
        self.then_draw_discarded = bool(then_draw_discarded)
        #: "…discards their hand…" (RULE 701.8f — the wheel family: Wheel of
        #: Fortune, Windfall, Timetwister). ``count`` is then whatever that
        #: player is holding when this effect reaches them, so a `scope`
        #: sweep discards each player's own hand size rather than one shared
        #: number. Non-interactive (there is nothing to pick), matching the
        #: `context.discard(player, len(hand))` the fused `wheel`/`windfall`
        #: classes used before ENG-37 decomposed them.
        self.whole_hand = bool(whole_hand)
        #: "…discards their hand, then draws that many cards." (Robber Fly, Shocker, Collective Defiance): with
        #: ``whole_hand``, the same player draws as many cards as they discarded (RULE 701.8f; the count is read per
        #: player, before the discard, so a ``scope`` sweep draws each player's own hand size).
        self.then_draw_hand_size = bool(then_draw_hand_size)
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        self.scope = scope
        #: "…discards a card **at random**." (RULE 701.8d — Black Cat /
        #: Bottomless Pit / Hypnotic Specter). Routes to
        #: `RulesEngine.discard_random` (uniform pick, no chooser) instead
        #: of the interactive `discard_choice`, in every player-resolution
        #: branch below.
        self.random = bool(random)
        #: "**That player** discards a card." — the same `Player` an earlier
        #: clause of this resolution RULE 115-targeted (Pulling Teeth's
        #: "…target player discards two cards. Otherwise, that player…"),
        #: OR, when nothing was targeted, whichever player the firing
        #: trigger's own event names: a DAMAGE event's recipient (Abyssal
        #: Specter — "whenever ~ deals damage to a player, that player
        #: discards a card") or a SPELL_CAST's caster (Oppression). One
        #: param covering both "that player" idioms, resolved in priority
        #: order at apply time.
        self.previous_subject = bool(previous_subject)
        #: "Whenever equipped creature deals combat damage to a player,
        #: **that player** discards a card…" (Sword of Feast and Famine,
        #: MEC-43) — "that player" is the DAMAGE event's own recipient
        #: (``target_id``, ``is_player``), not a chosen target at all — the
        #: `GainLifeEffect.amount_from_trigger_source_toughness` idiom
        #: applied to *who* rather than *how much*, mirroring the bespoke
        #: `LoseGameTriggerDamagedPlayerEffect`'s own read of the same
        #: event field but as a reusable param instead of a one-card class.
        self.player_from_trigger_event = player_from_trigger_event
        self.draw_per_discard = draw_per_discard

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def _then_specs(self) -> Optional[list[dict]]:
        if not self.draw_per_discard:
            return None
        return [{"type": "draw", "params": {"count": self.count}}]

    def _matches_unless_discard(self, obj: Any) -> bool:
        """Whether ``obj`` is the kind of card ``unless_discard`` accepts in place of ``count`` discards."""
        spec = self.unless_discard or {}
        type_line = str(getattr(obj.card, "type_line", "") or "").lower()
        types, _, subtypes = type_line.partition("—")
        if spec.get("nonland"):
            return "land" not in types.split()
        if spec.get("subtype"):
            return str(spec["subtype"]).lower() in subtypes.split()
        if spec.get("card_types"):
            # PAR-208 (RULE 205.2): "an instant or sorcery card" -- either type.
            return any(str(word).lower() in types.split() for word in spec["card_types"])
        if spec.get("basic") and "basic" not in types.split():
            return False  # RULE 205.4: "basic" is a supertype of the type line
        return str(spec.get("card_type", "")).lower() in types.split()

    def _discard_from(self, context: GameContext, player: Any) -> None:
        if self.hand_criteria is not None:
            if self.reveal_hand:
                # RULE 701.20a: "reveals their hand" shows every card in it, kept or discarded, to all players
                # (`GameState.public_card_knowledge` keeps the kept ones known).
                for obj in list(player.hand):
                    context.state.reveal_card(obj, player.id)
            context.discard_matching(player, criteria=self.hand_criteria, cause=self.source)
            return
        if self.filter is not None:
            if self.filter.get("mana_value_from_trigger_event"):
                mv = (context.trigger_event or {}).get("mana_value")
                context.discard_matching(player, mana_value=mv, cause=self.source)
            return
        count = self._measured(self.count, context)
        if self.hand_fraction is not None:
            from ..effect_amounts import pool_fraction  # function-scoped: effects<->amounts cycle

            count = pool_fraction(len(player.hand), self.hand_fraction["divisor"], self.hand_fraction["round_up"])
        if count <= 0:
            return
        if self.unless_discard:
            context.engine._request_choose_objects(
                player,
                [o for o in player.hand if self._matches_unless_discard(o)],
                "discard", count=1, optional=True,
                prompt="Wähle die Karte, die du stattdessen abwirfst (oder lehne ab)", source=self.source,
                else_specs=[{"type": "discard", "params": {"count": count, "player_id": player.id}}],
            )
            return
        if self.whole_hand:
            discarded = len(player.hand)
            context.discard(player, discarded, cause=self.source)
            if self.then_draw_hand_size and discarded:
                context.draw(player, discarded)
            return
        if self.count_max is not None or self.any_number:
            if not player.hand:
                return  # nothing to discard, so nothing to draw
            then = list(self._then_specs() or [])
            if self.then_draw_discarded or self.then_add_mana:
                before = int(
                    (context.state.cards_discarded_this_turn or {}).get(player.id, 0) or 0
                )
                then.append({
                    "type": "draw_cards_discarded_delta",
                    "params": {"player_id": player.id, "before": before, "draw": self.then_draw_discarded,
                               **({"then_add_mana": self.then_add_mana} if self.then_add_mana else {})},
                })
            context.discard_choice(
                player, len(player.hand) if self.any_number else self.count_max, source=self.source,
                then_specs=then or None, optional=True,
            )
            return
        if self.random:
            context.discard_random(player, count, cause=self.source)
        else:
            context.discard_choice(
                player, count, source=self.source, then_specs=self._then_specs()
            )

    #: Players still to answer, by id — runtime state of a resumed continuation (see `_discard_each_in_order`),
    #: never set from an `EffectSpec` (the same idiom as `ConniveEffect._remaining_queue`).
    _remaining_players: Optional[list[str]] = None

    def _discard_each_in_order(self, context: GameContext, players: list[Any]) -> None:
        """Each of ``players`` discards, one interactive choice at a time (RULE 608.2).

        The game state holds exactly one `pending_choice`, so looping every player's chooser in one `apply()`
        would overwrite an earlier player's unanswered prompt with the next one's (Junji's "each opponent
        discards two cards" in a 3+ player game silently skipped all but the last). The first prompt that opens
        parks the remaining players on `GameState.deferred_effects` as a resumed copy of this effect.
        """
        state = context.state
        for i, player in enumerate(players):
            before = getattr(state, "pending_choice", None)
            self._discard_from(context, player)
            opened = getattr(state, "pending_choice", None)
            if opened is not None and opened is not before and i + 1 < len(players):
                remainder = copy.copy(self)
                remainder._remaining_players = [p.id for p in players[i + 1:]]
                state.deferred_effects.append({
                    "effects": [remainder],
                    "targets": None,
                    "target_groups": None,
                    "group_index": 0,
                    "source": self.source,
                    "previous_targets": list(getattr(context, "previous_targets", [])),
                    "created_objects": list(getattr(context, "created_objects", [])),
                })
                return

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self._remaining_players is not None:
            self._discard_each_in_order(
                context, [context.state.player_by_id(pid) for pid in self._remaining_players])
            return
        if self.scope:
            controller = _controller_of(self.source, context)
            self._discard_each_in_order(context, [
                other for other in context.state.living_players()
                if not (self.scope == "each_opponent" and other is controller)
            ])
            return
        # A ``{"of": …, "as": "controller"}`` referent ("destroy target
        # creature. its controller discards a card." — PAR-115) resolves
        # through the same shared vocabulary `LoseLifeEffect`/`GainLifeEffect`/
        # `DrawCardEffect` already read via `_operand_player`; an
        # already-resolved `Player` (or ``None``) passes straight through
        # unchanged, so every existing caller of this field keeps working.
        player = self._operand_player(context, targets, self.player) or (
            None if isinstance(self.player, (str, dict)) else self.player
        )
        if player is None and self.previous_subject:
            prev = list(context.previous_targets)
            player = prev[0] if prev else None
            if player is None:
                # No RULE 115 target in this resolution — "that player" is
                # the firing trigger's own event player (Abyssal Specter's
                # damaged player, Oppression's caster).
                event = context.trigger_event or {}
                if event.get("is_player"):
                    try:
                        player = context.state.player_by_id(event.get("target_id"))
                    except (KeyError, ValueError):
                        player = None
                if player is None:
                    player = (
                        _event_player(context, key="player_id")
                        or _event_player(context)
                    )
        if player is None and self.player_from_trigger_event:
            event = context.trigger_event or {}
            if event.get("is_player"):
                try:
                    player = context.state.player_by_id(event.get("target_id"))
                except (KeyError, ValueError):
                    player = None
        if player is None and self.target_spec is not None and targets:
            player = targets[0]
        if player is None and self.player_id is not None:
            try:
                player = context.state.player_by_id(self.player_id)
            except (KeyError, ValueError):
                player = None
        if player is None:
            player = _controller_of(self.source, context)
        self._discard_from(context, player)


class ExileHandCardEffect(GameEffect):
    """Make a player exile ``count`` cards from their own hand (PAR-74 —
    Kyoki, Sanity's Eclipse: "target opponent exiles a card from their
    hand."). The exile-zone sibling of `DiscardEffect` above, trimmed to the
    one shape a real card has needed so far: a RULE 115 ``target_kind=
    "player"`` pick (mirroring `DiscardEffect`'s own), resolved through
    `GameContext.exile_hand_choice` — RULE 701.5a's interactive "that player
    chooses" (not this effect's controller), same `_request_choose_objects`
    chooser `discard_choice` uses, just with its ``"exile"`` action instead
    of ``"discard"``.

    PAR-118 (RULE 702.62, Suspend; the Doctor Who "exile a card from your
    hand with a number of time counters on it equal to its mana value"
    family — The Eleventh Doctor, The Wedding of River Song, Alaundo the
    Seer) widens it with the optional pick and the suspend stamp:

    * ``optional`` — "you **may** exile": the pick gets a decline option.
    * ``nonland`` — "a **nonland** card": lands are not offered (RULE 701.5a
      names the pool; an empty pool simply does nothing).
    * ``time_counters_from_mana_value`` — each exiled card gets that many
      time counters (`TimeCountersOnExiledEffect`, queued as the pick's
      ``then_specs`` so it only runs for a card that really was exiled).
    * ``grant_suspend`` — "if it doesn't have suspend, it gains suspend".
    * ``sweep_time_counters`` — Alaundo's "Then remove a time counter from
      each other card you own in exile" (`RemoveTimeCountersFromExileEffect`),
      run after the stamp and also when nothing was exiled.
    * ``then_opponent`` — The Wedding's "Then target **opponent** does the
      same": the targeted opponent runs this same pick for themselves
      (RULE 701.5a: *they* choose, from their own hand) once the controller's
      pick is settled, whether exiled or declined; two pending choices opened
      in one resolution would overwrite each other, so the second one is
      chained through the first one's ``then_specs``/``else_specs``.
    """

    def __init__(
        self,
        count: int = 1,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = None,
        previous_subject: bool = False,
        zone: str = "hand",
        optional: bool = False,
        nonland: bool = False,
        time_counters_from_mana_value: bool = False,
        grant_suspend: bool = False,
        grant_suspend_cast: bool = False,
        sweep_time_counters: bool = False,
        then_opponent: bool = False,
        player_id: Optional[str] = None,
        track_exiled_with: bool = False,
    ) -> None:
        super().__init__(source)
        self.count = count
        #: ``"graveyard"`` — "target player exiles a card from their graveyard" (Merrow Bonegnawer).
        self.zone = zone if zone in ("hand", "graveyard") else "hand"
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        if then_opponent:
            # "…Then **target opponent** does the same." — a RULE 115 target chosen with the spell, who acts second.
            self.target_spec = TargetSpec(kind="opponent")
        #: "**That player** exiles a card from their hand." — the `Player`
        #: an earlier clause of this resolution RULE 115-targeted, the same
        #: `DiscardEffect.previous_subject` idiom.
        self.previous_subject = bool(previous_subject)
        self.optional = bool(optional)
        self.nonland = bool(nonland)
        self.time_counters_from_mana_value = bool(time_counters_from_mana_value)
        self.grant_suspend = bool(grant_suspend)
        self.grant_suspend_cast = bool(grant_suspend_cast)
        self.sweep_time_counters = bool(sweep_time_counters)
        self.then_opponent = bool(then_opponent)
        #: The chained opponent half's actor (set on the continuation spec, never by the parser).
        self.player_id = player_id
        # RULE 607.2a: the common chooser records exact source/exile visits.
        self.track_exiled_with = bool(track_exiled_with)

    def target_polarity(self) -> Optional[str]:
        return None if self.then_opponent else "harmful"

    def _own_params(self, **override: Any) -> dict[str, Any]:
        """This effect's printed behaviour as spec params (for the chained opponent half)."""
        params: dict[str, Any] = {
            "count": self.count, "zone": self.zone, "optional": self.optional, "nonland": self.nonland,
            "time_counters_from_mana_value": self.time_counters_from_mana_value,
            "grant_suspend": self.grant_suspend, "grant_suspend_cast": self.grant_suspend_cast,
            "track_exiled_with": self.track_exiled_with,
        }
        params.update(override)
        return params

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = None
        if self.player_id is not None:
            player = context.state.player_by_id(self.player_id)
        if player is None and self.previous_subject:
            prev = list(context.previous_targets)
            player = prev[0] if prev else None
        if player is None and self.target_spec is not None and not self.then_opponent and targets:
            player = targets[0]
        if player is None:
            player = _controller_of(self.source, context)
        if player is None or self.count <= 0:
            return
        opponent = targets[0] if self.then_opponent and targets else None
        chain: list[dict[str, Any]] = []
        if opponent is not None:
            chain.append({"type": "exile_hand_card", "params": self._own_params(player_id=opponent.id)})
        # ENG-58: the picked card is the "it" of the next sentence ("If it's a creature card, you gain 2 life").
        then_specs: list[dict[str, Any]] = [{"type": "picked_cards_referent", "params": {}}]
        if self.time_counters_from_mana_value:
            then_specs.append({"type": "time_counters_on_exiled", "params": {"grant_suspend": self.grant_suspend, "grant_suspend_cast": self.grant_suspend_cast}})
        if self.sweep_time_counters:
            then_specs.append({"type": "remove_time_counters_from_exile", "params": {"exclude_previous": True}})
        else_specs: list[dict[str, Any]] = []
        if self.sweep_time_counters:
            else_specs.append({"type": "remove_time_counters_from_exile", "params": {}})
        context.exile_hand_choice(
            player, self.count, source=self.source, zone=self.zone, optional=self.optional,
            nonland=self.nonland, then_specs=then_specs + chain or None, else_specs=else_specs + chain or None,
            track_exiled_with=self.track_exiled_with,
        )


class PickedCardsReferentEffect(GameEffect):
    """ENG-58, RULE 608.2c / 400.7: hand the cards an interactive pick just moved to the rest of the resolution.

    A pick ("Target player exiles a card from their graveyard") resolves in a continuation, after the rest of the
    resolution was parked (`GameState.deferred_effects`), so a later sentence ("If it's a creature card, you gain 2
    life") saw no referent. Queued as the pick's ``then_specs``, it runs with the picked cards as
    `GameContext.previous_targets` and publishes them as `GameContext.created_objects` -- the slot a single-card
    library exile already fills -- for the sentences that follow. The objects are the cards in their new zone: a
    card that changed zones is a new object (RULE 400.7), and `find_object` returns that one.

    Two timings: a forced pick (no prompt) runs inside the live resolution, whose context is extended directly;
    an answered prompt finds the parked remainder of this ability on top of the deferred stack and extends that
    frame, which `resume_deferred_effects` hands back as the resumed context's ``created_objects``."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        picked = [o for o in context.previous_targets if getattr(o, "instance_id", None) is not None]
        if not picked:
            return
        frames = context.state.deferred_effects
        top = frames[-1] if frames else None
        if top is not None and top.get("kind") in (None, "tail") and top.get("source") is self.source:
            top["created_objects"] = list(top.get("created_objects") or []) + picked
        else:
            context.created_objects.extend(picked)


class TimeCountersOnExiledEffect(GameEffect):
    """RULE 702.62 / 122.1: the cards the previous clause just exiled ("it" —
    `GameContext.previous_targets`, set by the chooser's "if you do" tail)
    each get time counters, and, with ``grant_suspend``, "if it doesn't have
    suspend, it gains suspend" (`GameObject.granted_suspend`, collected from
    exile by `_collect_suspend_triggers`).

    * default: a number equal to the card's mana value (a card in exile has
      X = 0, RULE 202.3e, so a hand card needs no special case);
    * ``count`` (MEC-188): a fixed number ("put four time counters on the
      exiled card" -- Jhoira of the Ghitu);
    * ``from_cost_exiled`` (MEC-188): "the exiled card" is the card the
      activation's own cost exiled ("{2}, Exile a nonland card from your
      hand: ..."), read off the activation event's exact exile visits (RULE
      400.7) instead of an earlier effect clause."""

    def __init__(self, grant_suspend: bool = False, grant_suspend_cast: bool = False,
                 source: Optional["GameObject"] = None, count: Optional[int] = None,
                 from_cost_exiled: bool = False) -> None:
        super().__init__(source)
        self.grant_suspend = bool(grant_suspend)
        self.grant_suspend_cast = bool(grant_suspend_cast)
        self.count = count if isinstance(count, int) and not isinstance(count, bool) and count > 0 else None
        self.from_cost_exiled = bool(from_cost_exiled)

    def _cost_exiled_cards(self, context: GameContext) -> list[Any]:
        """RULE 400.7: the cards this ability's cost exiled, only while still in that exact exile visit."""
        event = context.trigger_event or {}
        visits = event.get("cost_exiled_incarnations") or {}
        found = [context.state.find_object(iid) for iid in event.get("cost_exiled_ids") or []]
        return [obj for obj in found if obj is not None and obj.zone_incarnation == visits.get(obj.instance_id)]

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ..rules.triggers_mixin import _has_suspend  # function-scoped: effects must not import rules at load

        exiled = self._cost_exiled_cards(context) if self.from_cost_exiled else list(context.previous_targets)
        for obj in exiled:
            if getattr(obj, "zone", None) != Zone.EXILE:
                continue
            obj.add_counters("time", self.count if self.count is not None else int(obj.mana_value or 0))
            if self.grant_suspend and not _has_suspend(obj):
                obj.granted_suspend = True
            if self.grant_suspend_cast:
                from ...models.game.game_state import TurnScopedTrigger

                instance_id = obj.instance_id
                ability = TriggeredAbility(
                    trigger_event=EventType.LAST_TIME_COUNTER_REMOVED,
                    effects=[SuspendCastEffect(source=obj, haste_duration="end_of_turn")], controller_id=obj.owner_id,
                    condition=lambda event, ctx, iid=instance_id: event.get("instance_id") == iid,
                    source=obj, description="You may cast this card without paying its mana cost.",
                )
                context.state.turn_scoped_triggers.append(TurnScopedTrigger(
                    ability, install_turn=None, once=False, bound_object_id=instance_id,
                    bound_incarnation=obj.zone_incarnation, bound_zone="exile",
                ))


class RemoveTimeCountersFromExileEffect(GameEffect):
    """Alaundo the Seer's "Then remove a time counter from each other card you
    own in exile." (RULE 122.1 / 702.62a): one time counter comes off every
    card the controller owns in exile that has one, through
    `RulesEngine.remove_suspend_time_counter` so removal triggers and any
    granted last-counter cast ability fire through the ordinary stack.
    ``exclude_previous`` leaves out the card the clause before just exiled."""

    def __init__(self, exclude_previous: bool = False, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.exclude_previous = bool(exclude_previous)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        skipped = {id(o) for o in context.previous_targets} if self.exclude_previous else set()
        for obj in list(player.exile):
            if id(obj) in skipped or obj.owner_id != player.id or obj.counters.get("time", 0) <= 0:
                continue
            context.engine.remove_suspend_time_counter(obj)


class LookAtHandEffect(GameEffect):
    """"Look at target player's hand." (Clairvoyance, Peek, Glasses of Urza, Ingenious Thief) — the
    effect's controller is shown that player's hand (`RulesEngine.look_at_hand`); nothing changes."""

    def __init__(
        self,
        source: Optional["GameObject"] = None,
        target_kind: Optional[str] = "player",
        previous_subject: bool = False,
        defending_player: bool = False,
        damaged_player: bool = False,
    ) -> None:
        super().__init__(source)
        #: "Whenever ~ deals combat damage to a player, look at **that player's** hand." (Walker of Secret Ways, PAR-287)
        #: -- the player the firing DAMAGE event names (RULE 120.3), read at resolution; no target.
        self.damaged_player = bool(damaged_player)
        if damaged_player:
            target_kind = None
        #: "Look at **defending player's** hand." (Zara, Renegade Recruiter) — no target: the player the source attacks.
        self.defending_player = bool(defending_player)
        if defending_player:
            target_kind = None
        self.target_spec = TargetSpec(kind=target_kind) if target_kind is not None else None
        #: "…look at **that player's** hand" after an earlier clause aimed at a player.
        self.previous_subject = bool(previous_subject)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        looker = _controller_of(self.source, context)
        owner = None
        if self.previous_subject:
            prev = list(context.previous_targets)
            owner = prev[0] if prev else None
        if owner is None and self.target_spec is not None and targets:
            owner = targets[0]
        if owner is None and self.defending_player:
            owner = _defending_player_of(self.source, context)
        if owner is None and self.damaged_player:
            from ..effect_conditions import subject_of  # function-scoped: cycle

            owner = subject_of("damaged_player", context, self.source, targets)
        if looker is not None and owner is not None:
            context.look_at_hand(looker, owner, source=self.source)


class DiscardCardsDiscardedDeltaDrawEffect(GameEffect):
    """Draw for a player the number of cards they've discarded *since a
    snapshot* — the "then draw that many cards" tail of "discard up to N
    cards, then draw that many cards" (Cathartic Pyre / Kinetic Augur /
    Daretti). Queued as the discard choice's ``then_specs`` by
    `DiscardEffect` when ``count_max`` + ``then_draw_discarded`` are set
    (ENG-37 B7), which records ``before`` (the player's
    `GameState.cards_discarded_this_turn` count) right before opening the
    interactive discard; the delta is exactly how many were actually
    discarded this way.
    """

    def __init__(
        self, player_id: Optional[str] = None, before: int = 0,
        source: Optional["GameObject"] = None, draw: bool = True, then_add_mana: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.player_id = player_id
        self.before = int(before)
        self.draw = bool(draw)
        #: "...and add that much {R}" (Neheb, Dreadhorde Champion): the same delta, paid out as mana of ``color`` that
        #: lasts until ``keep_until`` (RULE 106.4 / 500.5).
        self.add_mana = dict(then_add_mana) if then_add_mana else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        try:
            player = context.state.player_by_id(self.player_id)
        except (KeyError, ValueError):
            return
        after = int((context.state.cards_discarded_this_turn or {}).get(self.player_id, 0) or 0)
        n = after - self.before
        if n > 0 and self.draw:
            context.draw(player, n)
        if n > 0 and self.add_mana:
            context.add_mana(player, str(self.add_mana.get("color", "C")), n, keep_until=self.add_mana.get("keep_until"))


class MayDiscardThenDrawMillEffect(GameEffect):
    """"You may discard a card. If you do, draw N cards, then mill M."
    (Quintorius, History Chaser's +1, PAR-60.) A loot with a *fixed* upside
    — the sibling of `discard` with ``count_max`` + ``then_draw_discarded``
    (there the payoff equals the number discarded); here the discard is a
    single optional
    card and the payoff (``draw``/``mill``) is constant, but only if the
    player actually discarded. Snapshots `GameState.cards_discarded_this_
    turn` before opening the chooser so the tail (`DrawMillIfDiscardedEffect`)
    can tell whether a discard happened.
    """

    def __init__(
        self, draw: int = 2, mill: int = 1, source: Optional["GameObject"] = None
    ) -> None:
        super().__init__(source)
        self.draw = int(draw)
        self.mill = int(mill)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or not player.hand:
            return
        before = int((context.state.cards_discarded_this_turn or {}).get(player.id, 0) or 0)
        context.engine._request_choose_objects(
            player, list(player.hand), "discard", count=1, optional=True,
            source=self.source, prompt="Wirf eine Karte ab",
            then_specs=[{
                "type": "draw_mill_if_discarded",
                "params": {"player_id": player.id, "before": before,
                           "draw": self.draw, "mill": self.mill},
            }],
        )


class DrawMillIfDiscardedEffect(GameEffect):
    """The "if you do, draw N then mill M" tail of `MayDiscardThenDrawMill
    Effect` — fires only when the interactive discard actually removed a
    card (``cards_discarded_this_turn`` delta > 0). Draw precedes mill, as
    printed."""

    def __init__(
        self, player_id: Optional[str] = None, before: int = 0,
        draw: int = 2, mill: int = 1, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.player_id = player_id
        self.before = int(before)
        self.draw = int(draw)
        self.mill = int(mill)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        try:
            player = context.state.player_by_id(self.player_id)
        except (KeyError, ValueError):
            return
        after = int((context.state.cards_discarded_this_turn or {}).get(self.player_id, 0) or 0)
        if after - self.before <= 0:
            return
        if self.draw > 0:
            context.draw(player, self.draw)
        if self.mill > 0:
            context.mill(player, self.mill)


#: `RevealHandChooseDiscardEffect.destination` → the `choose_objects` action that moves each pick.
_HAND_PICK_ACTIONS: dict[str, str] = {
    "discard": "discard", "exile": "exile", "library_top": "hand_to_library_top", "library_third": "hand_to_library_third",
}


class RevealHandChooseDiscardEffect(GameEffect):
    """RULE 701.20 / 701.9: expose a hand and let the controller choose a card.

    Selection belongs to the spell's controller; discard/exile belongs to the
    selected card's owner. Hand filters do not constrain an independently
    worded graveyard alternative (Agonizing Remorse). Resolution visibility is
    attached to the pending choice and snapshots exact hand-zone visits.
    """

    def __init__(
        self,
        target_kind: str = "player",
        target: Any = None,
        source: Optional["GameObject"] = None,
        exclude_land: bool = False,
        exclude_creature: bool = False,
        card_types: Optional[list[str]] = None,
        card_filter: Optional[dict[str, Any]] = None,
        max_mana_value: Optional[int] = None,
        min_mana_value: Optional[int] = None,
        include_graveyard: bool = False,
        graveyard_filtered: bool = False,
        reveal: bool = True,
        track_exiled_with: bool = False,
        optional: bool = False,
        else_specs: Optional[list[dict[str, Any]]] = None,
        count: Any = 1,
        up_to: bool = False,
        destination: str = "discard",
        then_specs: Optional[list[dict[str, Any]]] = None,
        shuffle_if_none: bool = False,
        shuffle_condition: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind=target_kind)
        self.target = target
        #: BUG-83, RULE 608.2c / 701.24a: a same-name sweep's closing "Then that player shuffles" is its own
        #: instruction, so it still happens when the lead picks nothing (an empty or all-basic hand, X = 0, a
        #: declined pick). The revealed player's library is shuffled on every path that skips ``then_specs``.
        self.shuffle_if_none = bool(shuffle_if_none)
        #: The sweep's own gate (Pick the Brain's delirium) also gates this shuffle; nothing the empty pick could
        #: have changed is read by it, so it is evaluated as the pick opens.
        self.shuffle_condition = dict(shuffle_condition) if shuffle_condition else None
        #: "Look at target player's hand and choose X cards from it" (Mind Warp, Extortion's "up to 2", Agonizing
        #: Memories' 2): how many the chooser takes. ``"x"`` is the spell's announced X (`_substitute_x`); ``up_to``
        #: lets the chooser stop early. Looking at a hand is a zero-effect visibility action here, as "reveals".
        self.count = count
        self.up_to = bool(up_to)
        #: What happens to each pick: ``"discard"`` (the owner discards it), ``"library_top"`` (Painful/Agonizing
        #: Memories — "put on top of that player's library", later picks end up higher: the caster's order) or
        #: ``"library_third"`` (Lost Hours — third from the top, RULE 401.7).
        self.destination = str(destination)
        # A successful private selection can feed a composed exile/draw or
        # permission tail without losing its selected-card referent.
        self.then_specs = list(then_specs or [])
        self.exclude_land = exclude_land
        self.exclude_creature = exclude_creature
        self.card_types = card_types
        self.card_filter = card_filter
        self.max_mana_value = max_mana_value
        self.min_mana_value = min_mana_value
        self.include_graveyard = include_graveyard
        #: "a nonland card from that player's graveyard or hand" (Memory Leak): one filter over both zones, unlike
        #: Agonizing Remorse's independently worded graveyard alternative.
        self.graveyard_filtered = graveyard_filtered
        self.reveal = reveal
        self.track_exiled_with = track_exiled_with
        #: "You **may** choose a creature or battle card from it. … If you
        #: don't, incubate 3." (Traumatic Revelation) — the chooser may
        #: decline, and ``else_specs`` (serialized `EffectSpec` dicts) then
        #: resolve instead of the discard.
        self.optional = bool(optional)
        self.else_specs = list(else_specs or [])

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def _matches(self, obj: "GameObject") -> bool:
        card = obj.card
        if self.card_filter:
            from ..combat import matches_object_filter
            if not matches_object_filter(obj, self.card_filter):
                return False
        if self.exclude_land and obj.is_land:
            return False
        if self.exclude_creature and obj.is_creature:
            return False
        if self.card_types:
            from ...models.cards.card_query import card_type_words
            if not set(self.card_types) & card_type_words(card):
                return False
        if self.max_mana_value is not None and (card.converted_mana_cost or 0) > self.max_mana_value:
            return False
        if self.min_mana_value is not None and (card.converted_mana_cost or 0) < self.min_mana_value:
            return False
        return True

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        chosen = _chosen_targets(targets, 1, self.target)
        if not chosen:
            return
        revealed_player = chosen[0]
        caster = _controller_of(self.source, context)
        if caster is None:
            return
        else_specs = list(self.else_specs)
        from .. import effect_conditions  # avoid the effect_conditions<->effects import cycle
        shuffles = self.shuffle_if_none and (
            not self.shuffle_condition
            or effect_conditions.condition_holds(self.shuffle_condition, context, self.source, targets))
        if shuffles:
            else_specs.append({"type": "shuffle", "params": {"player_id": revealed_player.id}})
        if self.reveal:
            for obj in revealed_player.hand:
                context.state.reveal_card(obj, revealed_player.id)
        candidates = [obj for obj in revealed_player.hand if self._matches(obj)]
        if self.include_graveyard:
            candidates.extend(o for o in revealed_player.graveyard if not self.graveyard_filtered or self._matches(o))
        count = max(0, int(self.count)) if not isinstance(self.count, str) else 0
        if count == 0:
            if shuffles:
                context.shuffle_library(revealed_player)
            return  # "choose X cards" with X = 0
        count = max(1, min(count, len(candidates)))
        if not candidates and revealed_player.hand:
            # RULE 701.20 / 608.2c: acknowledge the full hand before an
            # impossible choice's else-branch or the spell's next instruction.
            context.look_at_hand(caster, revealed_player, source=self.source)
            choice = context.state.pending_choice
            choice["hand_else_specs"] = else_specs
            choice["source_id"] = getattr(self.source, "instance_id", None)
            choice["effect_controller_id"] = caster.id
        else:
            context.engine._request_choose_objects(
                caster, candidates, "select_referent" if self.then_specs else _HAND_PICK_ACTIONS[self.destination],
                count=count, source=self.source, then_specs=self.then_specs,
                optional=self.optional or self.up_to,
                else_specs=else_specs or None, force_choice=True,
                track_exiled_with=self.track_exiled_with,
            )
        choice = context.state.pending_choice
        if choice is not None and choice.get("kind") in {"choose_objects", "look_hand"}:
            choice["hand_visibility"] = "public" if self.reveal else "private"
            choice["visible_hand_visits"] = {str(obj.instance_id): obj.zone_incarnation for obj in revealed_player.hand}
            choice["selection_visits"] = {str(obj.instance_id): obj.zone_incarnation for obj in candidates}



class RevealAnyNumberHandCardsEffect(GameEffect):
    """RULE 701.20's "any number" reveal — "Reveal any number of green
    cards in your hand." (Ivy Seer, Scent of Ivy, PAR-80): the reveal-from-
    hand sibling of `discard_choice`/`exile_hand_choice`
    (`RulesEngine._request_choose_objects`'s own ``"reveal"`` action), but
    the pick changes nothing (RULE 701.20 has no mechanical weight of its
    own — `RevealTopEffect`'s own docstring); only the *count* chosen
    matters, accumulated onto `GameObject.revealed_with_ids` (mirroring
    MEC-21's ``exiled_with_ids``/``"exiled_with_count"``) and read back by a
    following clause via the `continuous.count_selector`
    ``"revealed_with_count"``.

    ``count=len(candidates), optional=True`` is this codebase's established
    "any number, 0 or more" idiom (`ImprintTrackedExileEffect`'s own
    identical call). `revealed_with_ids` is cleared first so a repeatable
    ability starts fresh each activation rather than accumulating across
    uses — unlike Imprint's own accumulating list, this one is a per-use
    count with nothing else consuming it between activations.
    """

    def __init__(
        self, colors: Optional[list[str]] = None, source: Optional["GameObject"] = None,
        card_filter: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(source)
        self.colors = [str(c).upper() for c in (colors or [])]
        #: "reveal any number of artifact cards / creature cards with power 5 or greater in your hand" (the Seer cycle,
        #: Metalworker): the structured quality every hand card must satisfy (`combat.matches_object_filter`).
        self.card_filter = dict(card_filter) if card_filter else None

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None:
            return
        player = _controller_of(source, context)
        if player is None:
            return
        source.revealed_with_ids = []
        from ..combat import matches_object_filter  # function-scoped: combat imports the effect layer

        candidates = [
            obj for obj in player.hand
            if (not self.colors or any(c in obj.colors for c in self.colors))
            and (not self.card_filter or matches_object_filter(obj, self.card_filter))
        ]
        context.choose_objects(
            player, candidates, "reveal", count=len(candidates), optional=True,
            source=source,
        )


class RevealRandomHandCardIfNamedEffect(GameEffect):
    """Reveal one random card from an opponent's hand and discard it iff
    its name equals an earlier card-name choice.

    This is a standalone RULE 701.14/701.8 operation: ``named_card`` is a
    plain comparison value supplied by any naming effect, rather than a
    reference to one particular card or a tribal ability.  Revealing itself
    has no mutable state in this engine's non-hidden-information model.
    """

    def __init__(
        self, named_card: str = "", target_kind: str = "opponent",
        target: Any = None, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.named_card = str(named_card)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        chosen = _chosen_targets(targets, 1, self.target)
        if not chosen:
            return
        player = chosen[0]
        if not player.hand:
            return
        revealed = random.choice(player.hand)
        context.state.reveal_card(revealed, player.id)
        if revealed.name.casefold() == self.named_card.casefold():
            context.discard_specific(revealed, cause=self.source)


class RevealRandomHandCardEffect(GameEffect):
    """RULE 701.20/701.14: "Target opponent reveals a card at random from
    their hand." (Planeswalker's Favor, PAR-80) — unlike `RevealRandomHand
    CardIfNamedEffect` above, nothing happens to the pick (no discard); it
    is stashed as `GameContext.revealed_card` (the same referent
    `RevealTopEffect` sets, ``of: "revealed"``) so a following clause can
    read its mana value. Reveal has no mechanical weight of its own in this
    engine — see `RevealTopEffect`'s own docstring. Uses the game-state-
    seeded `RulesEngine.random_choice` (reproducible across a `clone()`
    undo), unlike this file's own plain ``random.choice`` above.
    """

    def __init__(
        self, target_kind: str = "opponent", target: Any = None,
        source: Optional["GameObject"] = None, selector: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        #: PAR-298: ``"controller"`` is "reveal a card from your hand at random" (Goblin Secret Agent) -- the
        #: ability's own controller, so nothing is targeted.
        self.selector = selector
        self.target_spec = None if selector == "controller" else TargetSpec(kind=target_kind)
        self.target = target

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.selector == "controller":
            chosen = [p for p in [_controller_of(self.source, context)] if p is not None]
        else:
            chosen = _chosen_targets(targets, 1, self.target)
        if not chosen:
            return
        player = chosen[0]
        context.revealed_card = context.engine.random_choice(list(player.hand))
        if context.revealed_card is not None:
            context.state.reveal_card(context.revealed_card, player.id)


class PutHandCardsOnTopEffect(GameEffect):
    """Choose N hand cards to put on the top or bottom of the library in any order (RULE 401.4)."""

    def __init__(
        self, count: int = 1, player: Any = None, source: Optional["GameObject"] = None, position: str = "top",
    ) -> None:
        super().__init__(source)
        self.count = count
        self.player = player
        self.position = position

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = self.player or _controller_of(self.source, context)
        context.put_hand_cards_on_top(player, self.count, self.position)


class ChooseHandCardToLibraryBottomEffect(GameEffect):
    """"Put a card from your hand on the bottom of your library." (Jace, Multiverse Architect's +1, after its draw) — the
    controller picks which card (a real RULE 701.20-adjacent choice, through the shared object chooser); an empty hand does
    nothing, a single card is put without a prompt."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or not player.hand:
            return
        context.engine._request_choose_objects(
            player, list(player.hand), "hand_to_library_bottom", count=1, source=self.source,
            prompt="Wähle eine Handkarte, die unter die Bibliothek kommt",
        )


class PutHandCardOnBottomThenDrawEffect(GameEffect):
    """"You may put a card from your hand on the bottom of your library. If
    you do, draw a card." (Volcanic Spite) — see `RulesEngine.put_hand_card_
    on_bottom_then_draw`: the player answers the "may" and picks the card.
    """

    def __init__(self, player: Any = None, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.player = player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        # RULE 109.5: "you" is the spell's controller, not whoever's turn it is (Volcanic Spite is an instant).
        player = self.player or _controller_of(self.source, context)
        if player is not None:
            context.put_hand_card_on_bottom_then_draw(player)


#: The one RULE 601.2c mass "destroy/exile/return all X" name left (ENG-61): a group defined *relative to an earlier
#: clause*, not by characteristics, so it has no structured ``{zone, of, filter}`` spelling. Every other board wipe
#: names its group with the structured ``group`` (`_mass_group_objects`). "destroy all Equipment attached to that
#: creature." (Awaken the Sleeper's after-tail -- "that creature" is the threaten clause's chosen target,
#: `GameContext.previous_targets`). The printed "you may" isn't offered as an interactive choice (documented
#: simplification -- it's the opponent's Equipment about to help a creature leaving your control; a
#: `previous_target_is_equipped` `ConditionalEffect` gate already skips the clause when empty).
_MASS_RELATIVE_SELECTORS: frozenset[str] = frozenset({"equipment_attached_to_previous"})


def _mass_selector_objects(
    context: GameContext, selector: str, filt: Optional[dict[str, Any]] = None,
    source: Optional["GameObject"] = None,
) -> list[Any]:
    """The battlefield objects a relative mass selector (`_MASS_RELATIVE_SELECTORS`) picks, narrowed by the optional
    ``filt`` vocabulary (`_apply_mass_filter`). Any other name selects nothing (fail closed). A snapshot list: the
    caller destroys/exiles each in turn, which mutates ``state.battlefield`` as it goes."""
    # RULE 702.26c: a phased-out permanent is treated as though it doesn't exist -- a board wipe leaves it untouched.
    battlefield = context.state.permanents()
    if selector == "equipment_attached_to_previous":
        prev = context.previous_targets[0] if context.previous_targets else None
        pid = getattr(prev, "instance_id", None)
        result = [
            o for o in battlefield
            if pid is not None and o.attached_to == pid
            and o.has_subtype("equipment")
        ]
    else:
        result = []
    return _apply_mass_filter(context, result, filt, source)


def _mass_group_objects(
    context: GameContext, group: dict[str, Any], group_player: Optional[str], source: Optional["GameObject"],
    chosen: Optional[Any] = None, filt: Optional[dict[str, Any]] = None,
) -> Optional[list[Any]]:
    """ENG-61: a structured mass ``group`` (`{"zone","of","filter"}`) narrowed by the same optional ``filt`` vocabulary
    `_mass_selector_objects` applies to a named selector, so a board wipe may name its group either way and gets the
    same objects. ``None`` when a scoped player can't be found (the effect then does nothing)."""
    from .core import _group_objects

    objects = _group_objects(context, group, group_player, source, chosen)
    if objects is None:
        return None
    return _apply_mass_filter(context, objects, filt, source)


def _apply_mass_filter(
    context: GameContext, result: list[Any], filt: Optional[dict[str, Any]], source: Optional["GameObject"],
) -> list[Any]:
    """The closed numeric/state vocabulary (`_mass_selector_objects`'s ``filt``) applied to an already-picked group."""
    battlefield = context.state.permanents()
    if filt:
        color = filt.get("color")
        if color:
            result = [o for o in result if str(color).upper() in (o.colors or set())]
        min_toughness = filt.get("min_toughness")
        if min_toughness is not None:
            result = [o for o in result if (o.toughness or 0) >= min_toughness]
        max_mv = filt.get("max_mana_value")
        if max_mv is not None:
            result = [o for o in result if o.mana_value <= max_mv]
        min_mv = filt.get("min_mana_value")
        if min_mv is not None:
            result = [o for o in result if o.mana_value >= min_mv]
        # "destroy all permanents with that spell's mana value." (PAR-74,
        # Celestial Kirin) — the exact-match sibling of ``max_mana_value``/
        # ``min_mana_value`` above, reading the firing SPELL_CAST event's
        # own ``mana_value`` field (PAR-71's established "that spell's mana
        # value" referent, `amount_from_trigger_event="mana_value"`'s
        # magnitude idiom applied to a mass-wipe filter instead).
        if filt.get("mana_value_from_trigger_event"):
            mv = (context.trigger_event or {}).get("mana_value")
            result = [o for o in result if mv is not None and o.mana_value == mv]
        # "destroy all creatures with power 3 or greater" (Dusk // Dawn/The
        # Battle of Bywater-shaped) — the power-threshold sibling of
        # ``min_toughness`` above.
        min_power = filt.get("min_power")
        if min_power is not None:
            result = [o for o in result if (o.power or 0) >= min_power]
        max_power = filt.get("max_power")
        if max_power is not None:
            result = [o for o in result if (o.power or 0) <= max_power]
        # "destroy all nonbasic lands." (Ruination-shaped) — paired with
        # ``selector="all_lands"`` rather than its own selector, the same
        # "selector picks the zone/type, filter narrows it" split every
        # other mass-wipe qualifier here uses.
        if filt.get("nonbasic"):
            result = [o for o in result if not o.has_supertype("basic")]
        # "Return all creature **tokens** / all **nontoken** creatures to
        # their owners' hands." (Perplexing Test, PAR-60) — RULE 111.9.
        if filt.get("token") is not None:
            want = bool(filt["token"])
            result = [o for o in result if bool(getattr(o, "is_token", False)) == want]
        # "Destroy all creatures that aren't enchanted." (Winds of Rath,
        # PAR-60) — an Aura attached to it makes a creature enchanted;
        # ``enchanted`` is tri-state (True keeps only enchanted, False only
        # the rest), read off the live attachment graph.
        if filt.get("enchanted") is not None:
            want = bool(filt["enchanted"])
            aura_hosts = {
                o.attached_to for o in battlefield
                if o.has_subtype("aura") and o.attached_to is not None
            }
            result = [o for o in result if (o.instance_id in aura_hosts) == want]
        # "…each nonland permanent with mana value X whose controller was dealt combat damage by this creature
        # this turn." (Steel Hellkite) — the event-derived per-source victim set
        # (`GameState.combat_damage_to_players_this_turn`), keyed by this effect's own source.
        if filt.get("controller_dealt_combat_damage_by_source"):
            victims = context.state.combat_damage_to_players_this_turn.get(getattr(source, "instance_id", None), set())
            result = [o for o in result if o.controller_id in victims]
        # "Return all attacking creatures to their owner's hand." (Aetherize) — RULE 508.1k's attacking status.
        if filt.get("attacking") is not None:
            want = bool(filt["attacking"])
            result = [o for o in result if bool(getattr(o, "attacking", False)) == want]
        subtype = filt.get("subtype")
        if subtype:
            # "exile all Nightmares." (MEC-43 round 2, Chainer, Dementia
            # Master) — delegates to `combat.matches_object_filter`'s own
            # subtype check rather than a bare type-line read, since the
            # subtype here is often *granted* (Chainer's own reanimated
            # creatures), not printed.
            from .. import combat  # local: avoid the combat<->effects import cycle

            result = [o for o in result if combat.matches_object_filter(o, {"subtype": subtype})]
    return result


def _chosen_targets(targets: Optional[list[Any]], count: int, target: Any = None, *, preserve_slots: bool = False) -> list[Any]:
    """RULE 115.1a "up to N target(s)" resolution: only this effect's own
    ``count`` targets, off the front of a possibly-shared list — a stack
    item's ``targets`` list is shared by every effect on it, so a
    single-target effect (``count=1``, the default) must not swallow entries
    meant for something else sharing the same cast. Falls back to an
    explicit single ``target`` (a resolve-time pronoun/self reference) only
    when no shared list was supplied at all. Shared by `DestroyEffect`,
    `ExileEffect`, `ReturnToHandEffect`, `ReturnFromGraveyardEffect`,
    `TapEffect`, `AddCountersEffect` and `DealDamageEffect`, which otherwise
    each reimplemented this identically.
    """
    if targets:
        # RULE 601.2b: an unresolved announced-X cap ("x") cannot slice; the targets chosen at announcement are the cap.
        slots = targets if isinstance(count, str) else targets[:count]
        return slots if preserve_slots else [obj for obj in slots if obj is not None]
    return [target] if target is not None else []



register(globals())
