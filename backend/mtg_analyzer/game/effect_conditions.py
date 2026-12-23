"""RULE 603.4 / 702.33b resolution-time effect conditions — one structured
vocabulary for "if `<predicate>`, `<effect>`" (ENG-36).

Why this module exists
----------------------
`parser/oracle/spec.py`'s `EffectSpec.condition` grew one flat boolean key
per printed phrasing — 44 of them — and `effects.ConditionalEffect.
_condition_holds` grew one ``if`` per key, 554 lines of them. The keys were
never 44 different questions. They were a handful of predicates written out
once per *referent* (``source_has_subtype`` and
``previous_target_has_subtype``), once per *threshold*
(``ring_tempted_at_least`` and ``ring_tempted_at_most``,
``no_spells_cast_last_turn`` and ``two_or_more_spells_cast_last_turn``), and
once per *attribute* (eight separate keys that all read a boolean the engine
had already stamped on the object). That is the hand-filled cross-product
`docs/concepts/14_PARSER_GRAMMAR_DESIGN.md` describes, one layer below the
one ENG-34 inventoried.

The structured form factors it back apart:

* **which predicate** — ``kind``
* **about what** — ``of``, a referent name (`CONDITION_SUBJECTS`)
* **how many** — ``min``/``max`` on the counted rows
* **combined how** — ``all`` / ``not``

Where the split lives
---------------------
Almost every predicate needs nothing but the game state, so almost every
predicate lives in `static_conditions.py`, which already *was* the shared
state-predicate vocabulary (a RULE 613.6 static's ``active_if``, a RULE
603.4 trigger's intervening-if, a replacement's generic gate). This module
holds only the two things that vocabulary cannot express:

1. **The referents a resolving ability has and a standing one doesn't** —
   the clause's own target, the previous clause's target, the object the
   firing event names. `condition_holds` resolves those and then hands
   `static_conditions.condition_holds` a condition already pointed at that
   object, so there is one implementation of "is it a Detective", not one
   per referent.
2. **The five predicates that read `GameContext` itself** rather than the
   state (`CONTEXT_CONDITION_KINDS`).

So a condition may name any `STATIC_CONDITION_KINDS` row — the resolution
vocabulary is a superset, not a sibling — and a new state predicate written
for a static is immediately usable as an effect gate with no work here.

Three-valued on purpose
-----------------------
`_evaluate` returns ``None`` for "the referent this asks about doesn't
exist", distinct from ``False`` ("it exists and the answer is no"). Only
that distinction makes ``not`` correct: "if that creature **isn't**
suspected" must not fire when no creature was chosen at all, and RULE
701.30d's "**otherwise**, …" must not fire when no clash happened. The flat
vocabulary encoded this by hand where it mattered (the ``previous_target_*``
family shared one "no previous target → false" guard; ``clash_won`` checked
``outcome is None`` before comparing) and had no way to say it where it
didn't. `condition_holds` collapses the three values to a bool at the
boundary, so an unanswerable condition simply never applies — the same
fail-closed direction as an unrecognized ``kind``.

Legacy spellings still work, untranslated, in every shipped `AbilitySpec`
and catalogue entry: `condition_from_legacy` maps them onto the structured
vocabulary at evaluation time so there is one evaluator, not two — the same
move `static_conditions.condition_from_legacy_params` already made for the
statics.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Optional

from ..models.cards.card_query import name_matches as names_match
from ..models.game.events import EventType
from . import kicker_costs, static_conditions

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .effects.core import GameContext


#: Referents an effect condition's ``of`` may name, beyond the ones
#: `static_conditions.CONDITION_SUBJECTS` already resolves (``source``,
#: ``attached``, ``affected``), which are passed through untouched.
#:
#: ``target``            — this ability's own resolved target. A
#:                         `ConditionalEffect` declares no `TargetSpec` of
#:                         its own, so a ``target_groups=None`` ability hands
#:                         it whichever target a *sibling* clause announced.
#: ``previous_target``   — what an earlier clause of this same resolution
#:                         chose (`GameContext.previous_targets`), the
#:                         referent behind "that creature" in a rider.
#: ``chosen``            — ``target`` if this clause has one, else
#:                         ``previous_target``. RULE 701.60c's "if it's
#:                         suspected, exile it. Otherwise, suspect it." is
#:                         two complementary clauses where only the first
#:                         carries the target.
#: ``defending_player``   — the player the source attacks (RULE 506.4), from its ``combat_defender``; survives a
#:                         mid-resolution choice, which the trigger event does not.
#: ``entering``          — the object the firing event names by
#:                         ``instance_id``, i.e. a group trigger's own
#:                         subject rather than the ability's source.
#: ``counter_recipient`` — the `EventType.COUNTER` event's
#:                         ``recipient_controller_id``, as a `Player`.
#: ``revealed``          — the card a `reveal_top` clause earlier in this
#:                         same resolution revealed (`GameContext.
#:                         revealed_card`), still in its owner's library.
#:                         RULE 701.20 — "reveal the top card … if it's a
#:                         land card, …".
#:
#: ``previous_target`` and ``chosen`` resolve only to *objects*: a player in
#: that slot means the earlier clause chose something these predicates can't
#: talk about, which is the guard the flat ``previous_target_*`` family
#: shared by hand.
#:
#: `GameContext.created_objects` is deliberately **not** a referent yet. It
#: is `previous_targets`' sibling and would be a one-row addition here, but
#: no predicate and no printed card needs it today, and choosing between
#: "the first token made" and "the most recent" with nothing to validate the
#: choice against would be a guess baked into a whitelisted vocabulary.
EFFECT_SUBJECTS: frozenset[str] = frozenset(
    {"target", "previous_target", "previous_player", "previous_subject", "iteration", "created", "remembered",
     "chosen", "entering", "trigger_subject", "self", "event_player", "damaged_player", "damage_source_controller", "counter_recipient", "revealed",
     "attacked_player", "attacking_player", "trigger_player", "active_player", "first_drawn_this_turn", "chosen_player",
     "enchanted_player", "previous_entry_controller", "defending_player", "former_controller"}
)

#: Every referent a condition may name here, static-resolved ones included.
CONDITION_SUBJECTS: frozenset[str] = (
    EFFECT_SUBJECTS | static_conditions.CONDITION_SUBJECTS
)

#: The predicates that read `GameContext` rather than `GameState`, and so
#: cannot live in `static_conditions`. Everything else an effect condition
#: can ask is a `STATIC_CONDITION_KINDS` row.
CONTEXT_CONDITION_KINDS: frozenset[str] = frozenset(
    {
        # RULE 701.30d — the outcome an earlier `ClashEffect` in this same
        # resolution stashed on `GameContext.clash_won`, or the firing
        # `CLASHED` event's own ``won`` when the clash *is* the trigger.
        # Unanswerable (``None``) when no clash is in scope, so neither the
        # "if you win" nor the "otherwise" branch fires.
        "clash_won",
        # RULE 702.191a Increment: the firing SPELL_CAST event's ``mana_spent`` is greater than the source creature's
        # power or toughness, read live at resolution (RULE 603.4).
        "cast_mana_exceeds_source_stat",
        "sacrificed_cost_subtype",
        "begun_extra_turn",
        # RULE 705: "if you win the flip" — the last flip `CoinFlipEffect` recorded on
        # `GameContext.coin_outcome` this resolution. ``None`` (neither branch) with no flip.
        "coin_won",
        # RULE 706.5 / 706.3: "if both results are the same" / "if any of those results was 10 or higher" —
        # the dice the last `RollDieEffect` of this resolution kept (`GameContext.die_results`); for a
        # roll-triggered ability, the firing `DICE_ROLLED` event's own kept ``results`` / ``doubles``.
        "rolled_doubles",
        "any_die_result",
        # RULE 702.142a — the firing `EXERTED` event's own snapshot. Read
        # from the event and not `GameObject.exerted_this_turn`, which is
        # already `True` by the time the trigger resolves; only the event's
        # pre-set value still distinguishes a first exert from a repeat.
        "already_exerted",
        "milled_land_this_way",
        # RULE 506: the creature ``of`` names attacked / blocked / was blocked since the controller's previous upkeep.
        "combat_since_your_last_upkeep",
        # RULE 310.8: the battle ``of`` names is protected by an opponent of the ability's controller.
        "protected_by_opponent",
        # RULE 107.1: the player ``of`` names has strictly more of ``selector`` than each other living player ("if that
        # player has more cards in hand than each other player", Battle Angels of Tyr).
        "player_has_most",
        # RULE 201.2 / 108.1: the player ``of`` names controls a permanent with ``name`` ("an opponent who controls an
        # artifact named Wedding Ring"), and RULE 500.1: that player is the active player ("during their turn").
        "player_controls_named",
        "player_is_active",
        # RULE 601.2: "if this spell is the first spell you've cast this game" (First Contact) -- the resolving spell's own
        # cast ordinal, so spells cast in response after it do not disturb the answer.
        "source_is_first_spell_cast_this_game",
        # RULE 601.2 / 201.2: "you've cast another spell named ~ this game" (Approach of the Second Sun) -- the controller has
        # cast at least ``min`` spells with the source's name this game (the resolving spell itself is one of them).
        "source_name_cast_this_game_at_least",
        # PAR-277 / RULE 608.2c: "target opponent gains control of target permanent you control. **If they do**, ..." --
        # an earlier control change of this resolution actually moved a permanent (`GameContext.former_controller_ids`).
        # Always answerable: no control change is a plain ``False``, so the rider is skipped (never "no referent").
        "control_changed_this_way",
        # RULE 608.2d: a note an earlier ``ask_player`` clause of this resolution stored on the source
        # (`GameObject.guess_notes`) equals ``value`` -- the branch behind a guessing game's "if you guessed correctly".
        # Unanswerable (``None``) while no answer was recorded, so neither branch fires.
        "guess_note_is",
        # RULE 201.3 + 400.2: the player ``of`` names has a card in hand whose name is the source's chosen card name
        # (Smart Ass: "if defending player has no cards with the chosen name in their hand" is its negation).
        "hand_has_chosen_name",
        # PAR-132 -- "if a creature card was exiled this way" / "if a noncreature card is exiled this way": a card
        # this resolution's `exile` / `destroy` moved (`GameContext.exiled_objects` / `destroyed_objects`) has
        # (or, with ``negate``, lacks) the card type ``card_type``; no ``card_type`` accepts any moved object.
        "this_way_pool",
        # Grab the Prize — the card discarded as this spell's additional cost had the card type ``card_type``.
        "discarded_cost_card_is",
        # PAR-283 / RULE 608.2h: "if the sacrificed permanent was a Vehicle" / "if the discarded card was a Zombie card" --
        # every characteristic word in ``words`` (types, subtypes, legendary, token) was a characteristic of what the cost
        # sacrificed / discarded. Unanswerable (``None``) while no such cost was paid.
        "sacrificed_cost_is",
        "discarded_cost_is",
        # PAR-283 / RULE 608.2h: "If you controlled that permanent" -- the controller the previous clause's target had
        # *before* the clause moved it (`GameContext.target_controllers_before`); ``None`` when nothing was recorded.
        "previous_target_was_yours",
        # Demonic Covenant — two of the cards this resolution's mill moved have exactly the same set of card types.
        "milled_cards_share_all_types",
        # Sphinx's Tutelage -- two nonland cards milled this way share a color (RULE 105.1/202.2), any pair among them.
        "milled_nonland_cards_share_color",
        # Grist, the Hunger Tide — a card this resolution's mill moved has the creature subtype ``subtype``
        # (``name: "source"``: a card named like the source counts too, for "isn't on the battlefield, it's an Insect").
        "milled_subtype_this_way",
        "source_cast_via_flashback",
        "source_cast_from_zone",
        # Cemetery Gatekeeper — the played land/cast spell the firing event
        # names, against the card this source remembered exiling
        # (`GameObject.linked_exile_id`), sharing a RULE 205.2a card type.
        "shares_type_with_linked_exile",
        "linked_exile_cards_share_type",
        "revealed_card_on_library_top",
        # Descendants' Path — the revealed card is a creature card sharing a creature type (RULE 205.3m) with a creature
        # the ability's controller controls.
        "revealed_shares_creature_type_with_yours",
        # Kinship (RULE 207.2c) — the looked-at/revealed card shares a creature type with the ability's *source* (live types).
        "revealed_shares_creature_type_with_source",
        # Guardian Project — the entering creature (a *group* trigger's
        # subject, off the firing event) is nontoken and shares its name
        # with nothing else you control or have in your graveyard.
        "entering_object_unique_name",
        # RULE 701.6x — every bending keyword action in the controller's
        # `GameState.bends_this_turn`. Needs `RulesEngine.BEND_KINDS`, which
        # is why it reads the context's engine rather than just the state.
        "did_all_bends_this_turn",
        # ENG-37 B5 — compare two `effect_amounts` measurements: ``left`` and
        # ``right`` amount specs + ``op`` ("lt"/"le"/"gt"/"ge"/"eq"/"ne").
        # "if it's a creature card with mana value less than or equal to the
        # number of loyalty counters on ~" (Nissa, Steward of Elements). The
        # only predicate here that reads a *number* off two referents rather
        # than asking a yes/no about one.
        "amount_compare",
        # PAR-120 — "if this is the second time this ability has resolved
        # this turn": `GameContext.ability_resolution_count`, set by
        # `resolve_top_of_stack` for the ability now resolving (1 = first).
        # ``min``/``max`` bound it ("the first or second time"). Unanswerable
        # outside an ability's resolution.
        "ability_resolution_count",
        # RULE 603.4 / 122.1f: "if one or more players being attacked are poisoned" (Norn's Decree), asked again as the
        # trigger resolves -- the `ATTACKERS_DECLARED` event's ``defending_player_ids``, read live.
        "attacked_players_poisoned",
        # RULE 400.7: the dying object's counters survive in the firing
        # event's last-known snapshot, even after it reaches the graveyard.
        "trigger_event_counters",
        # RULE 603.10a/608.2h: what the dying or departing object *was* — "if it was a creature" (Weatherseed
        # Totem), "if it wasn't a Demon" (Infernal Vessel). Off the firing event's last-known snapshot
        # (``object_types``/``subtypes``/``colors``), because by the time the trigger resolves the object is a
        # new one in the graveyard (RULE 400.7) that carries none of what a layer effect gave it.
        "trigger_event_object",
    }
)

#: Combinators, handled here rather than delegated: their sub-conditions may
#: name an effect-only referent, so the recursion has to stay in this module.
#: ``any`` is OR to ``all``'s AND, three-valued the same way (True if any sub
#: is True; None if none is True but any is unanswerable; else False).
COMBINATOR_KINDS: frozenset[str] = frozenset({"all", "any", "not"})

#: Every ``kind`` an effect condition may name.
EFFECT_CONDITION_KINDS: frozenset[str] = (
    CONTEXT_CONDITION_KINDS | COMBINATOR_KINDS | static_conditions.STATIC_CONDITION_KINDS
)


def _in_combat_since_upkeep(state: Any, creature: Any, player_id: Optional[str], roles: set) -> bool:
    """Whether the log shows ``creature`` (this battlefield visit) in one of the combat ``roles`` after
    ``player_id``'s most recent upkeep of an earlier turn."""
    wanted = {event_type for role, event_type in (
        ("attacks", EventType.ATTACKS), ("blocks", EventType.BLOCKS), ("becomes_blocked", EventType.BECOMES_BLOCKED),
    ) if role in roles}
    own_turns = {e.turn for e in state.event_log
                 if e.type == EventType.TURN_BEGIN and e.get("player_id") == player_id}
    current = state.internal_turn.number
    for event in reversed(state.event_log):
        if (event.type == EventType.STEP_BEGIN and event.get("step") == "upkeep"
                and event.turn < current and event.turn in own_turns):
            return False
        visit = event.get("instance_zone_incarnation", event.get("zone_incarnation", creature.zone_incarnation))
        if (event.type in wanted and event.get("instance_id") == creature.instance_id
                and visit == creature.zone_incarnation):
            return True
    return False


def _controller_id(source: Any, context: "GameContext") -> Optional[str]:
    """The player "you" means (RULE 109.4), falling back to the active player.

    An untargeted effect affects its own controller; an effect with no source
    yet (a fixture, a direct call) falls back the same way
    `effects._controller_of` does, which is what every controller-scoped key
    in the flat vocabulary read.
    """
    controller_id = (getattr(context, "acting_player_id", None)
                     or getattr(context, "resolving_controller_id", None)
                     or getattr(source, "controller_id", None))
    if controller_id is not None:
        return controller_id
    return getattr(getattr(context, "active_player", None), "id", None)


def _player_by_id(context: "GameContext", player_id: Optional[str]) -> Any:
    for player in getattr(context.state, "players", []):
        if player.id == player_id:
            return player
    return None


def _object_or_none(candidate: Any) -> Any:
    """``candidate`` if it is a game object, else ``None`` (e.g. a player). An ability on the stack counts
    (it is a `StackItem`, keyed by ``stack_id``): "counter target ability. Its controller …" names it."""
    named = getattr(candidate, "instance_id", None) is not None or getattr(candidate, "stack_id", None) is not None
    return candidate if named else None


def subject_of(
    of: str, context: "GameContext", source: Any, targets: Optional[list[Any]] = None
) -> Any:
    """The referent ``of`` names — see `EFFECT_SUBJECTS`. ``None`` if absent.

    Public because the referent axis is not a condition-only idea: ENG-37's
    `game/effect_amounts.py` asks "how much" about the same referents this
    asks "is it" about, and both must agree on what "that creature" means.
    ``source`` is handled here too (unlike inside `_evaluate`, which lets
    `static_conditions` resolve it), so a caller with no state vocabulary
    behind it still gets a complete answer.
    """
    if of in ("source", "self", "", None):
        return source
    if of == "enchanted_player":
        # "…you and that player each draw a card" (Tenuous Truce) — the player a Curse-style Aura is attached to
        # (``GameObject.attached_to`` holds the player id).
        return _player_by_id(context, getattr(source, "attached_to", None))
    if of == "former_controller":
        # PAR-277 / RULE 110.2: "gain control of target permanent an opponent controls. **That opponent** draws ..." --
        # the player who controlled the permanent before the control change this resolution made (the first one when
        # several permanents changed hands, which no printed card does).
        former = getattr(context, "former_controller_ids", None) or []
        return _player_by_id(context, former[0]) if former else None
    if of == "chosen_player":
        # "Choose an opponent. You and **that player** each draw three cards." — the player a
        # `_request_choose_player` clause stamped on the source (`GameObject.chosen_player_id`).
        return _player_by_id(context, getattr(source, "chosen_player_id", None))
    if of == "damaged_player":
        event = getattr(context, "trigger_event", None) or {}
        return _player_by_id(context, event.get("target_id")) if event.get("is_player") else None
    if of == "damage_source_controller":
        # RULE 608.2h: "that source's controller" -- the DAMAGE event records it, so it survives the source leaving.
        event = getattr(context, "trigger_event", None) or {}
        return _player_by_id(context, event.get("source_controller_id"))
    if of == "event_player":
        # The player the firing event itself names (whoever cast the spell / drew the card).
        event = getattr(context, "trigger_event", None) or {}
        # `PLAYER_ATTACKED` names the attacker as ``attacking_player_id`` (RULE 508.1: "whenever an opponent attacks you").
        return _player_by_id(context, event.get("player_id") or event.get("attacking_player_id"))
    if of == "previous_subject":
        # `previous_target`, but whatever the earlier clause targeted *as it was* — a spell on
        # the stack included (RULE 608.2h last-known information: "that spell's mana value").
        previous = getattr(context, "previous_targets", None) or []
        return previous[0] if previous else None
    if of == "trigger_subject":
        return subject_of("entering", context, source, targets)
    if of == "target":
        return targets[0] if targets else None
    if of == "previous_target":
        previous = getattr(context, "previous_targets", None) or []
        return _object_or_none(previous[0]) if previous else None
    if of == "previous_entry_controller":
        obj = subject_of("previous_target", context, source, targets)
        return _player_by_id(context, getattr(obj, "entry_controller_id", None))
    if of == "remembered":
        # The trigger subject a `pay_cost_then(remember_trigger_subject)` stamped on its source,
        # for the "if you do" branch that resolves after the trigger event's window has closed.
        remembered = getattr(source, "remembered_instance_id", None)
        return context.state.find_object(remembered) if remembered is not None else None
    if of == "created":
        # The object the latest clause of this resolution made available — a card an earlier
        # clause exiled ("that card's mana value", Tavern Brawler), a token it created.
        created = getattr(context, "created_objects", None) or []
        return created[-1] if created else None
    if of == "iteration":
        return getattr(context, "iteration_item", None)
    if of == "previous_player":
        # The player an earlier clause of this resolution targeted ("Target player draws …
        # and loses half their life" — the second clause reads the first one's player).
        previous = getattr(context, "previous_targets", None) or []
        first = previous[0] if previous else None
        return first if first is not None and getattr(first, "instance_id", None) is None else None
    if of == "chosen":
        chosen = _object_or_none(targets[0]) if targets else None
        if chosen is not None:
            return chosen
        return subject_of("previous_target", context, source, targets)
    if of == "entering":
        event = getattr(context, "trigger_event", None) or {}
        instance_id = event.get("instance_id")
        if instance_id is None:
            # PAR-117: a DAMAGE-shaped group-subject trigger (Edric,
            # Spymaster of Trest/the Sliver "deals combat damage" cycle)
            # names its acting object as ``source_id``, not ``instance_id``
            # — `binding.core._SUBJECT_EVENT_KEYS`'s own per-event lookup,
            # mirrored here rather than imported (that module imports this
            # one, not the other way — `game/binding/` sits above `game/
            # effect_conditions.py`). Every other event this referent
            # reaches (ENTERS_BATTLEFIELD, DIES, ATTACKS, BLOCKS) already
            # stamps ``instance_id`` and never ``source_id``, so this is a
            # pure fallback, never a second candidate to choose between.
            instance_id = event.get("source_id")
        return context.state.find_object(instance_id) if instance_id is not None else None
    if of == "active_player":
        # RULE 502.1: "At the beginning of each player's upkeep, that player loses half their life" -- whoever's turn it is.
        return context.state.active_player
    if of == "trigger_player":
        # "that player" / "they" / "defending player" under a trigger whose event names one player as its
        # recipient: the player a DAMAGE event hurt (RULE 120.3), else the defending player an ATTACKS event names
        # (RULE 508.1b). The parser only emits it under those heads (gate `event_player_events`).
        from .targeting import trigger_player_antecedent

        return _player_by_id(context, trigger_player_antecedent(
            context.state, getattr(context, "trigger_event", None),
        ))
    if of == "attacked_player":
        # PAR-120: "whenever a creature attacks 1 of your opponents, **that
        # player** loses 1 life." (Calculating Lich) — the group subject's
        # own referent chain would read the *attacking* creature's
        # controller, which is the wrong side of the attack; RULE 508.1b's
        # defending player is a distinct field on the same ATTACKS event.
        event = getattr(context, "trigger_event", None) or {}
        return _player_by_id(context, event.get("defending_player_id"))
    if of == "defending_player":
        # RULE 506.4: the player the source attacks, read off the attacker's own ``combat_defender`` (unlike
        # ``attacked_player``, which needs the ATTACKS event that is gone once the body waits behind a choice -- Smart Ass).
        from .effects.core import _defending_player_of  # function-scoped: cycle

        return _defending_player_of(source, context)
    if of == "attacking_player":
        # RULE 506.4: "whenever a player attacks you with one or more creatures, **that player** gets …"
        # (Struggle for Project Purity) — the aggregate `PLAYER_ATTACKED` names the attacker as
        # ``attacking_player_id`` (the mirror image of `attacked_player` just above).
        event = getattr(context, "trigger_event", None) or {}
        return _player_by_id(context, event.get("attacking_player_id"))
    if of == "damage_recipient":
        # PAR-84 — a DAMAGE trigger can name the creature it damaged ("tap
        # that creature"), which is neither the triggering source nor a
        # newly chosen target. `deal_damage` snapshots its actual recipient
        # as ``target_id`` after any replacement effects, so this follows the
        # final event rather than a pre-replacement candidate.
        event = getattr(context, "trigger_event", None) or {}
        if bool(event.get("is_player")):
            return None
        instance_id = event.get("target_id")
        return context.state.find_object(instance_id) if instance_id is not None else None
    if of == "attached":
        # RULE 303.4a/301.5c's "enchanted permanent"/"equipped creature" —
        # the host this Aura/Equipment ``source`` is attached to (PAR-117,
        # "whenever enchanted creature attacks or blocks, its controller
        # loses N life."). `static_conditions._subject`'s own ``"attached"``
        # branch resolves the identical relation for a standing condition;
        # this is the resolving-effect sibling, read straight off ``source``
        # rather than through that module (no state predicate involved).
        host_id = getattr(source, "attached_to", None)
        return context.state.find_object(host_id) if host_id is not None else None
    if of == "counter_recipient":
        event = getattr(context, "trigger_event", None) or {}
        return _player_by_id(context, event.get("recipient_controller_id"))
    if of == "revealed":
        return getattr(context, "revealed_card", None)
    if of == "first_drawn_this_turn":
        # "the first card you draw each turn" (Primitive Etchings, RULE 121):
        # the controller's first draw, wherever that card is now.
        controller_id = _controller_id(source, context)
        drawn = (context.state.cards_drawn_this_turn_ids or {}).get(controller_id) or []
        return context.state.find_object(drawn[0]) if drawn else None
    return None


def revealed_card_on_library_top(context: "GameContext") -> Optional[bool]:
    card = context.revealed_card
    if card is None:
        return None
    from ..models.game.game_object import Zone

    if card.zone != Zone.LIBRARY or card.zone_incarnation != context.revealed_card_incarnation:
        return False
    owner = context.state.player_by_id(card.owner_id)
    return bool(owner.library and owner.library[-1] is card)


def _context_holds(
    kind: str,
    condition: dict[str, Any],
    context: "GameContext",
    source: Any,
    targets: Optional[list[Any]],
) -> Optional[bool]:
    """The `CONTEXT_CONDITION_KINDS` rows. ``None`` = no referent in scope."""
    if kind == "cast_mana_exceeds_source_stat":
        event = getattr(context, "trigger_event", None) or {}
        if source is None or not source.is_creature or event.get("mana_spent") is None:
            return False
        spent = int(event.get("mana_spent") or 0)
        # RULE 702.191a Increment compares against power OR toughness; a plain "greater than ~'s power" printing
        # (Liberator) names one stat, passed as ``stat`` (no key = the Increment pair).
        stat = condition.get("stat")
        if stat == "power":
            return spent > int(source.power or 0)
        return spent > int(source.power or 0) or spent > int(source.toughness or 0)
    if kind == "begun_extra_turn":
        controller_id = _controller_id(source, context)
        return controller_id in context.state.players_begun_extra_turn if controller_id is not None else None

    if kind == "sacrificed_cost_subtype":
        event = context.trigger_event or {}
        subtypes = event.get("sacrificed_cost_subtypes")
        if subtypes is None:
            return None
        return str(condition.get("subtype", "")).lower() in {str(t).lower() for t in subtypes}

    if kind == "clash_won":
        outcome = getattr(context, "clash_won", None)
        if outcome is None:
            event = getattr(context, "trigger_event", None)
            if event is not None and getattr(event, "type", None) == EventType.CLASHED:
                outcome = event.get("won")
        return None if outcome is None else bool(outcome)

    if kind == "coin_won":
        outcome = getattr(context, "coin_outcome", None)
        return None if not outcome else bool(outcome.get("won"))

    if kind in ("rolled_doubles", "any_die_result"):
        results = list(getattr(context, "die_results", None) or [])
        event = getattr(context, "trigger_event", None)
        if not results and event is not None:
            results = list(event.get("results") or [])
        if not results:
            return None  # nothing was rolled in scope: neither branch
        if kind == "rolled_doubles":
            return len(results) > 1 and len(set(results)) == 1
        value = int(condition.get("value", 0))
        compare = (lambda r: r <= value) if condition.get("op") == "le" else (lambda r: r >= value)
        return any(compare(r) for r in results)

    if kind == "amount_compare":
        from . import effect_amounts  # function-scoped: effect_amounts imports this module

        def scoped_amount(value):
            if isinstance(value, dict):
                return {key: (condition['of'] if key == 'of' and child == 'trigger_subject' and 'of' in condition
                              else scoped_amount(child)) for key, child in value.items()}
            if isinstance(value, list):
                return [scoped_amount(child) for child in value]
            return value

        left = effect_amounts.amount_of(scoped_amount(condition.get("left")), context, source, targets)
        right = effect_amounts.amount_of(scoped_amount(condition.get("right")), context, source, targets)
        return {
            "lt": left < right, "le": left <= right,
            "gt": left > right, "ge": left >= right,
            "eq": left == right, "ne": left != right,
        }.get(str(condition.get("op", "eq")))  # unknown op → None (fail-closed)

    if kind == "already_exerted":
        event = getattr(context, "trigger_event", None) or {}
        return bool(event.get("already_exerted"))

    if kind == "previous_target_was_yours":
        previous = getattr(context, "previous_targets", None) or []
        before = getattr(context, "target_controllers_before", None) or {}
        recorded = before.get(getattr(previous[0], "instance_id", None)) if previous else None
        return None if recorded is None else recorded == _controller_id(source, context)

    if kind in ("sacrificed_cost_is", "discarded_cost_is"):
        if source is None:
            return None
        recorded = getattr(source, "sacrificed_cost_words" if kind == "sacrificed_cost_is" else "discarded_cost_words", None)
        words = [str(w).lower() for w in condition.get("words") or []]
        if not recorded or not words:
            return None
        return all(w in recorded for w in words)

    if kind == "discarded_cost_card_is":
        if source is None:
            return None
        return str(condition.get("card_type", "")).lower() in (getattr(source, "discarded_cost_card_types", None) or [])

    if kind == "this_way_pool":
        # RULE 608.2c: an object the instruction before this one exiled / destroyed / milled / discarded / sacrificed
        # (`effect_amounts.this_way_objects`) satisfies the optional ``card_type`` (+ ``negate``) / ``subtype`` /
        # ``color`` -- the condition form of the typed "this way" handle.
        from .effect_amounts import THIS_WAY_POOLS, this_way_matching  # function-scoped: cycle

        if str(condition.get("pool")) not in THIS_WAY_POOLS:
            return None
        return bool(this_way_matching(context, source, condition))

    if kind == "guess_note_is":
        notes = getattr(source, "guess_notes", None) or {}
        note = notes.get(str(condition.get("note")))
        return None if note is None else note == str(condition.get("answer"))

    if kind == "hand_has_chosen_name":
        player = subject_of(str(condition.get("of") or "source"), context, source, targets)
        chosen = getattr(source, "chosen_card_name", None)
        if player is None or not chosen or not hasattr(player, "hand"):
            return None
        return any(names_match(obj.name, chosen) for obj in player.hand)

    if kind == "control_changed_this_way":
        return bool(getattr(context, "former_controller_ids", None))

    if kind == "source_is_first_spell_cast_this_game":
        return getattr(source, "cast_game_ordinal", None) == 1

    if kind == "source_name_cast_this_game_at_least":
        if source is None:
            return None
        by_name = context.state.spell_names_cast_this_game.get(_controller_id(source, context), {})
        return by_name.get(source.name, 0) >= int(condition.get("min", 1))

    if kind == "combat_since_your_last_upkeep":
        creature = subject_of(str(condition.get("of") or "source"), context, source, targets)
        if creature is None:
            return None
        return _in_combat_since_upkeep(
            context.state, creature, _controller_id(source, context), set(condition.get("roles") or ()),
        )

    if kind == "protected_by_opponent":
        battle = subject_of(str(condition.get("of") or "target"), context, source, targets)
        if battle is None:
            return None
        protector = getattr(battle, "protector_id", None)
        return protector is not None and protector != _controller_id(source, context)

    if kind in ("player_controls_named", "player_is_active"):
        holder = subject_of(str(condition.get("of") or "event_player"), context, source, targets)
        if holder is None or not hasattr(holder, "hand"):
            return None
        if kind == "player_is_active":
            return getattr(context.state.active_player, "id", None) == holder.id
        name = static_conditions._same_card_name_key(str(condition.get("name") or ""))
        return bool(name) and any(
            static_conditions._same_card_name_key(getattr(o, "name", "") or "") == name
            and o.controller_id == holder.id
            and (not condition.get("card_type")
                 or str(condition["card_type"]).lower() in {w.lower() for w in o.type_words})
            for o in context.state.permanents()
        )

    if kind == "player_has_most":
        holder = subject_of(str(condition.get("of") or "event_player"), context, source, targets)
        selector = condition.get("selector")
        if holder is None or not hasattr(holder, "hand") or not selector:
            return None
        from .continuous import count_selector  # function-scoped: continuous imports this module

        mine = count_selector(context.state, holder.id, selector, source=source)
        return all(mine > count_selector(context.state, other.id, selector, source=source)
                   for other in context.state.living_players() if other.id != holder.id)

    if kind == "milled_land_this_way":
        milled = getattr(context, "milled_objects", None)
        return None if milled is None else any(bool(getattr(obj, "is_land", False)) for obj in milled)

    if kind == "milled_cards_share_all_types":
        # "If two cards that share all their card types were milled this way" (Demonic Covenant) — RULE 205.2a card
        # types only (a Legendary Creature and a Creature share all of theirs), any pair among the milled cards.
        from .continuous import card_types_of  # function-scoped: continuous imports this package

        milled = getattr(context, "milled_objects", None)
        if milled is None:
            return None
        type_sets = [frozenset(card_types_of(obj)) for obj in milled]
        return any(type_sets[i] == type_sets[j] for i in range(len(type_sets)) for j in range(i + 1, len(type_sets)))

    if kind == "milled_nonland_cards_share_color":
        # "If two nonland cards that share a color were milled this way" (Sphinx's Tutelage): colorless cards share none.
        from ..models.cards.card_colors import effective_colors  # function-scoped: the models package imports lazily

        milled = getattr(context, "milled_objects", None)
        if milled is None:
            return None
        colors = [set(effective_colors(obj)) for obj in milled if not getattr(obj, "is_land", False)]
        return any(colors[i] & colors[j] for i in range(len(colors)) for j in range(i + 1, len(colors)))

    if kind == "milled_subtype_this_way":
        from .continuous import has_subtype
        milled = getattr(context, "milled_objects", None)
        if milled is None:
            return None
        subtype = str(condition.get("subtype", "")).lower()
        own_name = getattr(source, "name", None) if condition.get("name") == "source" else None
        return any(
            has_subtype(obj, subtype)
            or (own_name is not None and obj.name == own_name)
            for obj in milled
        )

    if kind == "source_cast_via_flashback":
        return None if source is None else bool(getattr(source, "cast_via_flashback", False))

    if kind == "source_cast_from_zone":
        # RULE 601.2a: the zone a spell was cast from, regardless of the permission used.
        return None if source is None else getattr(source, "cast_from_zone", None) == condition.get("zone")

    if kind == "revealed_card_on_library_top":
        return revealed_card_on_library_top(context)

    if kind == "revealed_shares_creature_type_with_yours":
        from .continuous import creature_types_of  # function-scoped: continuous imports this module lazily

        card = context.revealed_card
        controller_id = _controller_id(source, context)
        if card is None or controller_id is None:
            return None
        if "creature" not in card.type_words:  # a Kindred card has creature types but is not a creature card (RULE 205.3m)
            return False
        mine: set[str] = set()
        for obj in context.state.permanents_controlled_by(controller_id):
            if obj.is_creature:
                mine |= creature_types_of(obj)
        return bool(creature_types_of(card) & mine)

    if kind == "revealed_shares_creature_type_with_source":
        from .continuous import creature_types_of  # function-scoped: continuous imports this module lazily

        # Kinship: "if it shares a creature type with ~". The source's types are read live (RULE 205.3m, layer 4); a
        # changeling on either side shares every type (RULE 702.73a, inside `creature_types_of`). The card need not be a
        # creature card (a Kindred card has creature types too) -- only its creature types matter.
        card = context.revealed_card
        if card is None or source is None:
            return None
        return bool(creature_types_of(card) & creature_types_of(source))

    if kind == "linked_exile_cards_share_type":
        if source is None:
            return None
        from .linked_exile import linked_cards
        from .continuous import CARD_TYPE_WORDS, card_types_of

        # RULE 607.2a / 400.7: inspect only the linked source and exile visits.
        # The TRK release notes explicitly make the empty set true.
        shared = set(CARD_TYPE_WORDS)
        for obj in linked_cards(context.state, source, context.resolving_source_incarnation):
            shared.intersection_update(card_types_of(obj))
        return bool(shared)

    if kind == "shares_type_with_linked_exile":
        event = getattr(context, "trigger_event", None) or {}
        played_id = event.get("instance_id")
        played = context.state.find_object(played_id) if played_id is not None else None
        from .linked_exile import remembered_card
        exiled = remembered_card(context.state, source, context)
        if played is None or exiled is None:
            return None
        # RULE 205.2a's real card types only — `type_words` always carries
        # the synthetic "permanent" marker too, which would make every
        # comparison trivially true.
        real_types = {
            "creature", "artifact", "enchantment", "instant", "sorcery",
            "planeswalker", "land", "battle",
        }
        return bool(played.type_words & exiled.type_words & real_types)

    if kind == "entering_object_unique_name":
        entering = subject_of("entering", context, source, targets)
        if entering is None:
            # The trigger fired but its subject is no longer findable; there
            # is nothing to compare names against, and the shipped behaviour
            # is to let the payoff through rather than swallow it.
            return True
        if getattr(entering, "is_token", False):
            # "…a **nontoken** creature you control enters…" — the trigger
            # condition's own ``nontoken`` flag only ever combines with a
            # ``subtypes`` filter in `binding`, so it is checked here.
            return False
        player = _player_by_id(context, _controller_id(source, context))
        if player is None:
            return True
        name = entering.name
        shares = any(
            other is not entering and other.controller_id == player.id
            and other.is_creature and other.name == name
            for other in context.state.permanents()
        ) or any(
            card.is_creature and card.name == name
            for card in getattr(player, "graveyard", []) or []
        )
        return not shares

    if kind == "attacked_players_poisoned":
        event = getattr(context, "trigger_event", None)
        if event is None or event.get("defending_player_ids") is None:
            return None
        attacked = set(event.get("defending_player_ids") or ())
        return any(int(getattr(p, "poison", 0) or 0) > 0 for p in context.state.players if p.id in attacked)

    if kind == "ability_resolution_count":
        count = getattr(context, "ability_resolution_count", None)
        if count is None:
            return None
        low = condition.get("min")
        high = condition.get("max")
        return (low is None or count >= int(low)) and (high is None or count <= int(high))

    if kind == "trigger_event_counters":
        event = getattr(context, "trigger_event", None)
        if event is None or event.get("counters") is None:
            return None
        counters = event.get("counters") or {}
        counter = condition.get("counter")
        count = int(counters.get(counter, 0)) if counter else sum(int(v) for v in counters.values())
        low, high = condition.get("min"), condition.get("max")
        return (low is None or count >= int(low)) and (high is None or count <= int(high))

    if kind == "trigger_event_object":
        event = getattr(context, "trigger_event", None)
        if event is None or event.get("object_types") is None:
            return None  # no snapshot to read — unanswerable, so the gate fails closed
        wanted_type = condition.get("card_type")
        if wanted_type is not None and str(wanted_type).lower() not in {str(t).lower() for t in event["object_types"]}:
            return False
        wanted_subtype = condition.get("subtype")
        if wanted_subtype is not None and str(wanted_subtype).lower() not in {
            str(t).lower() for t in (event.get("subtypes") or ())
        }:
            return False
        wanted_color = condition.get("color")
        if wanted_color is not None and str(wanted_color).upper() not in {
            str(c).upper() for c in (event.get("colors") or ())
        }:
            return False
        return True

    if kind == "did_all_bends_this_turn":
        done = context.state.bends_this_turn.get(_controller_id(source, context), set())
        return done.issuperset(context.engine.BEND_KINDS)

    return None  # pragma: no cover - CONTEXT_CONDITION_KINDS is total above


def source_counters(context: "GameContext", source: Any) -> dict[str, int]:
    """RULE 608.2h: use live counters, or the resolving source visit's LKI."""
    if source is None:
        return {}
    incarnation = getattr(context, 'resolving_source_incarnation', None)
    if incarnation is not None and incarnation != getattr(source, 'zone_incarnation', None):
        return getattr(context.state, 'zone_visit_counters', {}).get((source.instance_id, incarnation), {})
    return getattr(source, 'counters', None) or {}


def _evaluate(
    condition: Optional[dict[str, Any]],
    context: "GameContext",
    source: Any,
    targets: Optional[list[Any]],
) -> Optional[bool]:
    """``True``/``False``/``None`` (no referent) — see the module docstring."""
    if not condition:
        return True
    kind = condition.get("kind")
    source_history = kind in ("kicked", "crewed_by_filter", "devoured_creature") or (
        kind == "flag" and condition.get("flag") == "emerge_cost_paid"
    )
    if source_history and "of" not in condition and source is not None:
        # RULE 608.2h: retain the ability source's history after it leaves.
        visit = getattr(context, "resolving_source_incarnation", None)
        if visit is not None and visit != source.zone_incarnation:
            original = context.state.zone_visit_sources.get((source.instance_id, visit))
            if original is not None:
                return static_conditions.condition_holds(condition, context.state, original,
                    _controller_id(source, context))
    if kind in ("power", "toughness", "mana_value") and "x" in (condition.get("min"), condition.get("max")):
        # "…if its toughness is X or less" (Welcome to the Fold, PAR-139): X is the resolving spell's own
        # announced X (`GameObject.x_paid`), bound here because a condition dict is not an effect attribute
        # `RulesEngine._substitute_x` walks.
        announced = int(getattr(source, "x_paid", 0) or 0)
        condition = {k: (announced if v == "x" and k in ("min", "max") else v) for k, v in condition.items()}

    if kind == "all":
        results = [
            _evaluate({**({'of': condition['of']} if 'of' in condition else {}), **sub}, context, source, targets)
            for sub in (condition.get("conditions") or [])
        ]
        if any(result is False for result in results):
            return False
        return None if any(result is None for result in results) else True
    if kind == "any":
        results = [
            _evaluate({**({'of': condition['of']} if 'of' in condition else {}), **sub}, context, source, targets)
            for sub in (condition.get("conditions") or [])
        ]
        if any(result is True for result in results):
            return True
        return None if any(result is None for result in results) else False
    if kind == "not":
        inner = condition.get("condition")
        if not inner:
            return False  # an empty negation is fail-closed, not vacuously true
        if 'of' in condition:
            inner = {'of': condition['of'], **inner}
        result = _evaluate(inner, context, source, targets)
        return None if result is None else not result

    if kind in CONTEXT_CONDITION_KINDS:
        return _context_holds(str(kind), condition, context, source, targets)

    if kind not in static_conditions.STATIC_CONDITION_KINDS:
        # Unanswerable, not false. Returning ``False`` here would let a
        # ``not`` around an unmodeled predicate invert into a gate that
        # *always* fires — the opposite of failing closed.
        return None

    controller_id = _controller_id(source, context)
    if kind == 'is_chosen_type':
        # The choice belongs to the ability source even when "it" names a different object.
        choice_source = source
        visit = getattr(context, 'resolving_source_incarnation', None)
        if source is not None and visit is not None and visit != source.zone_incarnation:
            choice_source = context.state.zone_visit_sources.get((source.instance_id, visit))
        chosen = getattr(choice_source, 'chosen_type', None)
        if not chosen:
            return False
        condition = {**condition, 'subtype': chosen}
    of = condition.get("of") or "source"
    if kind in ("source_on_battlefield", "source_controlled_by_you") and of == "source":
        visit = getattr(context, "resolving_source_incarnation", None)
        if source is not None and visit is not None and visit != source.zone_incarnation:
            return False  # RULE 400.7: the old permanent is gone even if its card returned.
    if kind == 'source_counters' and of == 'source' and source is not None:
        from copy import copy
        snapshot = copy(source)
        snapshot.counters = source_counters(context, source)
        return static_conditions.condition_holds(condition, context.state, snapshot, controller_id)
    if of not in EFFECT_SUBJECTS:
        # ``source``/``attached``/``affected`` (or an unrecognized name):
        # `static_conditions` resolves those itself, exactly as it does for a
        # standing ability.
        return static_conditions.condition_holds(condition, context.state, source, controller_id)

    subject = subject_of(of, context, source, targets)
    if subject is None:
        return None
    if (of == 'previous_target' and getattr(getattr(subject, 'zone', None), 'value', None) != 'battlefield'
            and subject in [*context.destroyed_objects, *context.exiled_objects]):
        # RULE 608.2h: a just-destroyed/exiled permanent supplies its last battlefield
        # characteristics, not the reset characteristics of its new-zone object.
        subject = context.state.zone_visit_sources.get(
            (subject.instance_id, subject.zone_incarnation - 1), subject)
    # Point the predicate at the resolved referent and let the one shared
    # implementation answer it.
    return static_conditions.condition_holds(
        {key: value for key, value in condition.items() if key != "of"},
        context.state,
        subject,
        controller_id,
    )


def condition_state(
    condition: Optional[dict[str, Any]],
    context: "GameContext",
    source: Any = None,
    targets: Optional[list[Any]] = None,
) -> Optional[bool]:
    """``condition``'s three-valued answer — ``None`` = unanswerable.

    `condition_holds` is the bool collapse of this and is what a plain gate
    wants. An ``if_else`` composition node needs the third value: RULE
    701.30d's "if you win the clash, A. **Otherwise**, B." must run *neither*
    branch when no clash is in scope, which "not A" cannot express.
    """
    return _evaluate(condition_from_legacy(condition), context, source, targets)


#: Flags the *cast itself* decides, so they are already known when targets are announced.
ANNOUNCED_FLAGS: frozenset[str] = frozenset({"gift_promised", "madness_cost_paid", "surge_cost_paid", "blitz_cost_paid", "teamwork_paid"})


def announced_state(condition: Optional[dict[str, Any]], source: Any) -> Optional[bool]:
    """``condition``'s value if the cast itself already decided it, else ``None``.

    RULE 601.2c/702.174m: a part of a spell that exists only if its gift was promised — and
    any target it has — is chosen only if the gift was promised, and that is settled by
    RULE 601.2b before targets are. Target announcement (`GameEffect.target_specs`) has no
    resolution context, so it asks this instead of `condition_holds`; ``None`` means "not
    an announced condition — announce as if either outcome were possible".
    """
    if not condition or source is None:
        return None
    structured = condition_from_legacy(condition)
    kind = (structured or {}).get("kind")
    if kind == "not":
        inner = announced_state(structured.get("condition"), source)
        return None if inner is None else not inner
    if kind == "kicked" and "of" not in structured:
        if "cost" in structured:
            # RULE 702.33f: "if it was kicked with its {A} kicker" against the announcement still being made,
            # else the cast-time record (a bare count would read as "the first N costs").
            return kicker_costs.was_kicked_with(
                source, structured["cost"], getattr(source, "_modal_announced_kicked", None))
        announced = getattr(source, "_modal_announced_kicked", getattr(source, "kicker_count", 0))
        count = kicker_costs.kicked_count(announced)
        return ((structured.get("min") is None or count >= structured["min"])
                and (structured.get("max") is None or count <= structured["max"]))
    if kind == "flag" and structured.get("flag") in ANNOUNCED_FLAGS and "of" not in structured:
        if structured["flag"] == "teamwork_paid":
            return bool(getattr(source, "_modal_announced_teamwork", getattr(source, "teamwork_paid", False)))
        return bool(getattr(source, structured["flag"], False))
    return None


def pin_source_reference(value: Any, source: Any, incarnation: Optional[int] = None) -> Any:
    """RULE 400.7: an effect's "other" refers to its original source visit."""
    if isinstance(value, dict):
        result = {key: pin_source_reference(child, source, incarnation) for key, child in value.items()}
        if result.get("linked_exile") and incarnation is not None:
            result["linked_source_incarnation"] = incarnation
        if result.get("not_reference") and source is not None:
            result.pop("not_reference")
            result["without_object_visit"] = [source.instance_id,
                source.zone_incarnation if incarnation is None else incarnation]
        return result
    if isinstance(value, list):
        return [pin_source_reference(child, source, incarnation) for child in value]
    return value


def last_known_subject(of: str, context: "GameContext", source: Any, targets: Optional[list[Any]] = None) -> Any:
    """`subject_of`, but an object that has left the battlefield is read as it last existed there.

    RULE 608.2h: when an effect refers to a permanent that has changed zones, it uses that permanent's last known
    information, so "destroy all other creatures that share a color with it" under a dies / leaves trigger compares
    against the colors the creature had on the battlefield (`GameState.zone_visit_sources`, snapshotted as it left),
    not the card's printed characteristics in its new zone. Anything still on the battlefield (or not an object) is
    returned as `subject_of` answers.
    """
    subject = subject_of(of, context, source, targets)
    if subject is None and of in ("trigger_subject", "entering"):
        # A token that left the battlefield ceases to exist (RULE 111.7) and is no longer found by id, but its last
        # battlefield visit was snapshotted as it left.
        event = getattr(context, "trigger_event", None) or {}
        instance_id = event.get("instance_id", event.get("source_id"))
        visits = [
            (visit, snapshot) for (iid, visit), snapshot in context.state.zone_visit_sources.items()
            if instance_id is not None and iid == instance_id
        ]
        return max(visits, key=lambda pair: pair[0])[1] if visits else None
    zone = getattr(subject, "zone", None)
    if subject is None or zone is None or getattr(zone, "value", zone) == "battlefield":
        return subject
    visit = getattr(subject, "zone_incarnation", None)
    snapshot = (
        context.state.zone_visit_sources.get((subject.instance_id, visit - 1)) if visit is not None else None
    )
    return snapshot if snapshot is not None else subject


def condition_holds(
    condition: Optional[dict[str, Any]],
    context: "GameContext",
    source: Any = None,
    targets: Optional[list[Any]] = None,
) -> bool:
    """Whether ``condition`` holds for this resolution. No condition = true.

    Accepts either spelling: a structured ``{"kind": …}`` dict, or the flat
    legacy keys every shipped spec still uses (`condition_from_legacy`).
    """
    condition = pin_source_reference(
        condition_from_legacy(condition), source, getattr(context, "resolving_source_incarnation", None),
    )
    return _evaluate(condition, context, source, targets) is True


# ---------------------------------------------------------------------------
# The legacy flat vocabulary → the structured one


def _negated(condition: dict[str, Any], positive: bool) -> dict[str, Any]:
    """``condition``, wrapped in ``not`` unless ``positive``.

    Roughly half the flat keys were booleans whose ``False`` spelling meant
    "the same question, negated" — which is a combinator, not a second
    predicate.
    """
    return condition if positive else {"kind": "not", "condition": condition}


def _flag(attribute: str) -> Callable[[Any], dict[str, Any]]:
    """A flat boolean key that only ever read one stamped attribute."""
    return lambda value: _negated({"kind": "flag", "flag": attribute}, bool(value))


#: Each flat `EffectSpec.condition` key → the structured condition it means.
#: ``None`` from a builder means the key carried a falsy value that never had
#: a negative reading (a flag-shaped key only ever set to ``True``), so it
#: contributes no gate at all — exactly as it did before.
_FROM_LEGACY: dict[str, Callable[[Any], Optional[dict[str, Any]]]] = {
    # -- RULE 601.2b optional additional costs, and the flags cast time
    # stamps on the object. One predicate at eight attributes; ``kicked``
    # keeps a row of its own only because it is a *count*, not a flag.
    "kicked": lambda v: {"kind": "kicked", "min": 1} if v else {"kind": "kicked", "max": 0},
    "kicked_at_least": lambda v: {"kind": "kicked", "min": int(v)},
    "bargained": _flag("bargained"),
    "gift_promised": _flag("gift_promised"),  # RULE 702.174k (MEC-106)
    "madness_cost_paid": _flag("madness_cost_paid"),  # RULE 702.35 (PAR-139)
    "blitz_cost_paid": _flag("blitz_cost_paid"),  # RULE 702.152
    "prowl_cost_paid": _flag("prowl_cost_paid"),
    "surge_cost_paid": _flag("surge_cost_paid"),  # RULE 702.117
    "teamwork_paid": _flag("teamwork_paid"),  # RULE 702.194b (PAR-56)
    "additional_cost_paid": _flag("additional_cost_paid"),
    "source_was_cast": _flag("was_cast"),
    "tribute_paid": _flag("tribute_paid"),  # RULE 702.104b (PAR-190)
    "source_was_cast_from_hand": _flag("was_cast_from_hand"),  # RULE 601.2/400.1 (PAR-120)
    "source_was_cast_from_graveyard": _flag("was_cast_from_graveyard"),  # RULE 601.2a (Increasing Devotion)
    "source_was_foretold": _flag("foretold"),
    "cast_via_escape": _flag("cast_via_escape"),
    "cast_outside_sorcery_speed": _flag("cast_outside_sorcery_speed"),
    "cast_during_your_main_phase": _flag("cast_during_your_main_phase"),  # Addendum
    "source_is_renowned": _flag("renowned"),
    "source_is_suspected": _flag("is_suspected"),
    "attached_is_suspected": lambda v: _negated(
        {"kind": "flag", "flag": "is_suspected", "of": "attached"}, bool(v)
    ),
    "sacrificed_cost_was_suspected": _flag("sacrificed_cost_was_suspected"),
    "previous_target_is_suspected": lambda v: _negated(
        {"kind": "flag", "flag": "is_suspected", "of": "chosen"}, bool(v)
    ),
    # RULE 614.1-adjacent "when ~ enters **untapped**" — the state vocabulary
    # already carried both polarities of this one as named kinds.
    "source_entered_untapped": lambda v: (
        {"kind": "source_untapped"} if v else {"kind": "source_tapped"}
    ),
    "source_x_paid_at_least": lambda v: {"kind": "x_paid", "min": int(v)},
    # -- One predicate, two referents.
    "source_has_subtype": lambda v: {"kind": "is_subtype", "subtype": str(v)},
    "previous_target_has_subtype": lambda v: {
        "kind": "is_subtype", "of": "previous_target", "subtype": str(v),
    },
    "previous_target_is_creature": lambda v: _negated(
        {"kind": "is_card_type", "of": "previous_target", "card_type": "creature"}, bool(v)
    ),
    "previous_target_is_equipped": lambda v: _negated(
        {"kind": "source_equipped", "of": "previous_target"}, bool(v)
    ),
    "target_is_controller": lambda v: _negated({"kind": "is_you", "of": "target"}, bool(v)),
    "counter_recipient_is_you": lambda v: _negated(
        {"kind": "is_you", "of": "counter_recipient"}, bool(v)
    ),
    "target_is_player": lambda v: _negated({"kind": "is_player", "of": "target"}, bool(v)),
    "is_ring_bearer": lambda v: _negated({"kind": "is_ring_bearer"}, bool(v)),
    # -- One quantity, two thresholds.
    "previous_target_power_at_least": lambda v: {
        "kind": "power", "of": "previous_target", "min": int(v),
    },
    "previous_target_power_at_most": lambda v: {
        "kind": "power", "of": "previous_target", "max": int(v),
    },
    "ring_tempted_at_least": lambda v: {"kind": "ring_tempted", "min": int(v)},
    "ring_tempted_at_most": lambda v: {"kind": "ring_tempted", "max": int(v)},
    "no_spells_cast_last_turn": lambda v: (
        {"kind": "spells_cast_last_turn", "max": 0} if v else None
    ),
    "two_or_more_spells_cast_last_turn": lambda v: (
        {"kind": "spells_cast_last_turn", "min": 2} if v else None
    ),
    "is_first_combat_phase": lambda v: (
        {"kind": "combats_this_turn", "max": 1} if v else {"kind": "combats_this_turn", "min": 2}
    ),
    # -- Counts the state vocabulary already knew how to take.
    "life_gained_this_turn_at_least": lambda v: {
        "kind": "gained_life_this_turn", "amount": int(v),
    },
    "opponent_lost_life_this_turn_at_least": lambda v: {
        "kind": "opponent_lost_life_this_turn", "min": int(v),
    },
    "creatures_died_this_turn_at_least": lambda v: {
        "kind": "creatures_died_this_turn", "min": int(v),
    },
    "cards_in_graveyard_at_least": lambda v: {"kind": "graveyard_count", "min": int(v)},
    # RULE 702.71 Spell mastery — the type filter is a `continuous.
    # count_selector` name that existed long before this gate did.
    "instant_sorcery_cards_in_graveyard_at_least": lambda v: {
        "kind": "control_count",
        "selector": "instant_sorcery_or_adventure_cards_in_your_graveyard",
        "min": int(v),
    },
    "graveyard_has_type": lambda v: {"kind": "subtype_in_graveyard", "types": [str(v).lower()]},
    "controls_none_of_type": lambda v: {
        "kind": "not",
        "condition": {"kind": "controls_subtype", "subtype": str(v).lower(), "min": 1},
    },
    "count_selector_at_least": lambda v: {
        "kind": "control_count",
        "selector": str((v or {}).get("selector", "")),
        "min": int((v or {}).get("count", 0)),
    },
    "controls_creature_power_at_least": lambda v: {
        "kind": "control_count", "selector": "creatures_you_control",
        "min_power": int(v), "min": 1,
    },
    "no_creatures_on_battlefield": lambda v: (
        {"kind": "no_creatures_on_battlefield"} if v else None
    ),
    "is_your_turn": lambda v: _negated({"kind": "your_turn"}, bool(v)),
    "opponent_cast_color_this_turn": lambda v: {
        "kind": "opponent_cast_color_this_turn", "colors": list(v or []),
    },
    # -- The rows that genuinely need the resolution context.
    "did_all_bends_this_turn": lambda v: _negated({"kind": "did_all_bends_this_turn"}, bool(v)),
    "clash_won": lambda v: _negated({"kind": "clash_won"}, bool(v)),
    "not_already_exerted": lambda v: (
        {"kind": "not", "condition": {"kind": "already_exerted"}} if v else None
    ),
    "shares_type_with_linked_exile": lambda v: (
        {"kind": "shares_type_with_linked_exile"} if v else None
    ),
    "entering_object_unique_name": lambda v: (
        {"kind": "entering_object_unique_name"} if v else None
    ),
}

#: The flat keys this module can translate — the set
#: `parser/oracle/spec.py`'s `_ALLOWED_CONDITION_KEYS` must stay equal to.
LEGACY_CONDITION_KEYS: frozenset[str] = frozenset(_FROM_LEGACY)


def condition_from_legacy(condition: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """A flat `EffectSpec.condition` → the structured vocabulary.

    Already-structured dicts (anything carrying a ``kind``) pass through
    untouched, so both spellings are legal input everywhere. A dict with
    several flat keys becomes an ``all`` — the flat form's own AND-fold,
    which is how Frodo, Adventurous Hobbit spells "if ~ is your Ring-bearer
    **and** the Ring has tempted you N or more times".

    An unrecognized key contributes nothing rather than raising: this runs
    inside a resolution, and `parser/oracle/spec.py` is the layer that
    rejects an unknown key outright.
    """
    if not condition or "kind" in condition:
        return condition
    parts: list[dict[str, Any]] = []
    for key, value in condition.items():
        builder = _FROM_LEGACY.get(key)
        if builder is None:
            continue
        translated = builder(value)
        if translated is not None:
            parts.append(translated)
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    return {"kind": "all", "conditions": parts}
