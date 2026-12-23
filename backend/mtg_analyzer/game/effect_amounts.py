"""How much — one structured vocabulary for a measured quantity (ENG-37).

The quantity sibling of `effect_conditions.py`. Where that answers "does this
hold", this answers "how many", against the same referents
(`effect_conditions.subject_of`), so "that creature" means the same thing to
both.

Why it exists
-------------
`bind` — RULE 608.2's "…equal to its power", "…that many", "…equal to the
number of X" — is the one composition operator that cannot be built out of
the others: it has to *measure* something and hand the number to its body.
There was no vocabulary to measure with. The engine instead grew one boolean
parameter per measurement per effect: `amount_from_source_power`,
`amount_from_target_power`, `amount_from_trigger_source_toughness`,
`amount_from_half_own_life`, `amount_from_count_selector`,
`amount_from_created_object_mana_value`, `count_from_subject`,
`count_from_context`, … — 25 distinct `amount_from_*`/`count_from_*` names
across `effects/core.py`, each meaning "read *this* number off *that* thing",
and each needing its own `__init__` parameter, its own branch, and a repeat
of the whole set on the next effect that wants the same reading.

`_characteristic_of_subject`'s ``"<who>_<char>"`` mini-grammar (``self_power``
/ ``previous_subject_power`` / ``trigger_subject_mana_value``) was the first
attempt at factoring that, and it is the right shape — a reading times a
referent. This is that shape written out properly, with the referent axis
shared with the condition vocabulary instead of being its own three-name list.

Reading it
----------
``{"kind": <what to measure>, "of": <referent>, …}`` → an ``int``. Unknown or
unmeasurable is **0**, not an error: this runs inside a resolution, and the
fail-safe direction for a magnitude is "nothing happens", matching
`_characteristic_of_subject`'s own documented default.

Not to be confused with `continuous.count_selector`, which this *uses*: that
is the vocabulary of "which permanents", and stays the single place board
counts are defined.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from . import effect_conditions
from ..models.cards.type_line import type_line_type_words

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .effects.core import GameContext


#: The characteristics a ``characteristic`` amount may read (RULE 109.3).
#: ``power``/``toughness`` are the layer engine's *derived* values, so a pump
#: that already resolved counts; ``mana_value`` is read off the printed card
#: (RULE 202.3), which is what every "equal to its mana value" card means.
CHARACTERISTICS: frozenset[str] = frozenset({"power", "toughness", "mana_value", "base_power"})

#: Player resources a ``resource`` amount may read.
RESOURCES: frozenset[str] = frozenset(
    {"life", "hand_size", "graveyard_size", "library_size", "ring_level", "life_lost_this_turn"}
)

#: How a ``resource`` amount collapses a `scope`-worth of players to one
#: number, when ``aggregate`` is set instead of a single-player ``of``.
#: "…equal to the greatest number of cards a player discarded this way"
#: (Windfall, every player discarding their whole hand) is
#: ``aggregate="max"`` over ``hand_size`` measured before the discard.
_RESOURCE_AGGREGATES: dict[str, Any] = {"max": max, "min": min, "sum": sum}

#: A `counters` amount's ``counter`` that counts every kind ("for each counter on it"); the parser spells the same string
#: (`overrides_and_amounts.ANY_COUNTER_KIND`, which may not import `game/`).
ANY_COUNTER_KIND = "*"

#: `GameContext`'s within-one-resolution tallies — "…for each creature
#: destroyed **this way**", "…equal to the life lost **this way**" (RULE
#: 608.2). Maintained by `_apply_effects_partitioned` and reset per
#: resolution, which is exactly the scope "this way" means.
THIS_WAY_TALLIES: frozenset[str] = frozenset(
    {"life_lost_this_way", "excess_damage_this_way", "damage_dealt_this_way", "counters_removed_this_way",
     "permanents_destroyed_this_way", "objects_exiled_this_way"}
)

#: ``color_count``'s ``of`` for the spell a "whenever you cast ..." trigger fired for: the object the firing
#: `SPELL_CAST` event names (RULE 601.2i), not a referent `effect_conditions.subject_of` knows.
TRIGGER_SPELL_REFERENT = "trigger_spell"

#: Every recognized ``kind``. An amount naming anything else is 0.
AMOUNT_KINDS: frozenset[str] = frozenset(
    {
        # A plain number, so a body can be written uniformly whether its
        # magnitude is measured or printed.
        "event_cursor",  # RULE 608.2c: this instruction's serializable event-window start
        "physical_property",  # an explicitly observed printing/face fact
        "fixed",  # + ``amount``
        # RULE 109.3 off a referent — the ``<who>_<char>`` grammar
        # `_characteristic_of_subject` introduced, with the referent axis now
        # shared with `effect_conditions`.
        "characteristic",  # + ``characteristic``, ``of``
        # RULE 105.1: how many of the five colors a referent is ("for each of its colors", "the number of colors that
        # spell is"); + ``of`` (a referent, or ``TRIGGER_SPELL_REFERENT``).
        "color_count",
        # A board count, deferring to the one selector vocabulary rather than
        # restating any of it here.
        "count_selector",  # + ``selector``
        # A player's own resources, scoped by ``of`` (a referent that
        # resolves to a player) or the ability's controller by default.
        "resource",  # + ``resource``, ``of``
        # RULE 107.3c — the {X} this spell/ability was announced for.
        "x_paid",  # + ``of``
        "ability_resolution_count",  # current ability, including this resolution
        # PAR-67: how many counters this activated ability's own cost just
        # removed (`costs.REMOVE_COUNTERS_ALL`/X/ANY) — the cost-paid
        # sibling of ``this_way``'s resolve-time tallies.
        "counters_removed_as_cost",  # + ``of``
        # "…this way" (see `THIS_WAY_TALLIES`).
        "this_way",  # + ``tally``
        # How many targets the resolving ability's targeting effect(s) chose — "…then put a counter for each
        # opponent drawn for this way" (Communal Brewing: one card per chosen opponent).
        "targets_count",
        # The number of players a `for_each`-style player scope covers, which
        # is what "equal to the number of opponents you have" measures.
        "player_count",  # + ``scope`` ("each_player"/"each_opponent")
        # MEC-83: a named counter on a permanent — "for each +1/+1 counter on
        # it", "…for each charge counter on ~". Reads `GameObject.counters`
        # directly (counters aren't a continuous effect), scoped by ``of``.
        "counters",  # + ``counter`` (the counter's name, or `ANY_COUNTER_KIND` for every kind), ``of``
        # "…for each kind of counter on it" (Blitzball Stadium): how many distinct counter kinds the referent has.
        "counter_kinds",  # + ``of``
        # Every kind of counter among creatures controlled by a player.
        "counters_among_creatures",  # + ``of`` (a player referent)
        # Every counter among a named group of the controller's permanents (+ ``scope``, a key of
        # `_COUNTER_SCOPES`).
        "counters_among_permanents",
        # MEC-83 / RULE 702.42a Domain — "for each basic land type among lands
        # you control". Distinct basic land types (RULE 305.6's five) among
        # the ``of`` player's lands; defers to the one selector that already
        # defines this so nothing is restated.
        "domain",  # + ``of`` (a player referent; the controller by default)
        # The referent's *defensive* stat — a player's life total, a
        # planeswalker's loyalty, or a creature's toughness (Drain Life's
        # life-gain cap, measured *before* the damage). A battle (RULE
        # 115.4's fourth "any target") has no cap the printed card names, so
        # it reads 0.
        "target_defense",  # + ``of`` (an object/player referent)
        # A numeric field of the firing trigger's own event
        # (`GameContext.trigger_event`) — "…if it has the same mana value as
        # the revealed card" (Counterbalance) reads ``mana_value`` off the
        # `SPELL_CAST` event. Non-numeric / absent field → 0.
        "trigger_event",  # + ``field`` (the event key to read)
        # RULE 701.38 (MEC-194): how many players are in a finished vote's ``group`` (`voting.VOTE_GROUPS`) -- Erestor of
        # the Council's "scry X, where X is the number of opponents who voted for a choice you didn't vote for".
        "vote_group_count",  # + ``group``
        # RULE 601.2c / 115.1: how many of the cast spell's chosen targets (the firing `SPELL_CAST` event's
        # ``target_instance_ids``) are objects matching ``filter`` — "put that many +1/+1 counters" (Arcee).
        # ``you_control`` restricts to the ability controller's permanents; a distinct target counts once.
        "cast_spell_targets_matching",  # + ``filter``, ``you_control``
        "event_count",  # + ``trigger``: reuse the turn-history condition's event predicate
        # RULE 508.3a: this trigger head's filtered count, captured at declaration.
        "attackers_declared",
        # "N, or M if <condition>" — the override every "…instead" card prints
        # ("~ deals 2 damage. If this spell was kicked, it deals 4 damage instead.").
        # The condition is an `effect_conditions` one, evaluated against the same source and
        # targets as the amount; both branches are themselves amounts.
        "if",  # + ``condition``, ``then``, ``otherwise``
        # A named counter on the firing DIES event's snapshot (RULE 400.7 — the object is gone):
        # "draw a card for each -1/-1 counter on it" (Dusk Urchins). Without ``counter``, every
        # kind summed — "put that number of +1/+1 counters on target creature" after "if it
        # had one or more counters on it" (Yuna, Grand Summoner, PAR-120).
        "trigger_event_counter",  # + ``counter`` (optional)
        # How many of the source's chosen colours (`GameObject.chosen_colors`) the firing event's spell is —
        # "you gain 1 life for each of the chosen colors it is" (Tablet of the Guilds).
        "chosen_colors_shared_with_trigger_spell",
        # How many spells the ``of`` player has cast this turn, this one included —
        # "they lose 1 life for each spell they've cast this turn" (Rug of Smothering).
        "spells_cast_this_turn",  # + ``of`` (a player referent)
        # RULE 120.3: the total damage dealt to the ``of`` player this turn, from any source,
        # combat or not — "Target player loses life equal to the damage already dealt to that
        # player this turn." (Final Punishment). Read off the turn's event log.
        "damage_dealt_this_turn",  # + ``of`` (a player referent)
        # The total characteristic of cards a preceding zone-change moved:
        # "the total mana value of cards milled/exiled this way".
        "moved_sum",  # + ``characteristic`` (usually mana_value)
        # How many cards a preceding zone-change moved, optionally only those of one card type —
        # "for each creature card put into a graveyard this way" (Dread Summons).
        "moved_count",  # + optional ``card_type``
        "created_count",  # actual preceding creations/exiles in this resolution
        "damaged_creatures_since_mark",  # actual damage after mark_event_log
        "counter_recipients_since_mark",  # PAR-287: creatures that actually received counters after mark_event_log
        # PAR-132: cards discarded since `mark_event_log` -- "for each nonland card discarded this way" (Seasoned
        # Pyromancer, Gerrard's Verdict); optional ``card_type`` (+ ``negate``) narrows by card type.
        "discarded_this_way",
        "sacrificed_this_way",  # the same over `SACRIFICE` events (Nahiri's Lithoforming, Visions of Ruin)
        # PAR-175 M4b: ONE typed handle over every "<verb>ed this way" pool (`THIS_WAY_POOLS`): ``pool`` + an optional
        # ``card_type`` / ``subtype`` / ``color`` filter (``negate`` flips the type test). ``this_way_count`` counts the
        # matching objects, ``this_way_sum`` adds a ``characteristic`` (power / toughness / mana_value) over them.
        "this_way_count",
        "this_way_sum",
        "this_way_max",
        # RULE 205.2a (PAR-353, Kefka, Court Mage): how many *distinct card types* the pool's members have -- "a card for
        # each card type among cards discarded this way". ``pool`` only (a multi-type card counts each of its types).
        "this_way_card_types",
        # The larger of two measurements — ``left`` / ``right`` are themselves amounts.
        "greater_of",
        # "the difference between that creature's power and its toughness" (Jaws of Defeat) — |left - right|.
        "abs_diff",
        # RULE 706.3a: this resolution's most recent `RollDieEffect` total
        # (`GameContext.die_result`) — "…where X is the result." (Growth
        # Spurt, PAR-80). MEC-90's own missing half of the dice subsystem.
        "die_result",
        # RULE 706 (PAR-147): how many of the dice the last roll kept satisfy ``which`` — "even" / "odd" results,
        # "different" (distinct values), "equal" (exactly ``value``) or "all" — for "for each even result, …" and
        # "if you rolled 6 exactly seven times".
        "die_results",
        # RULE 706 (PAR-147): "that result" / "the other result" of a roll-two-and-choose-one instruction (the
        # Endeavor cycle) — ``which`` is ``"chosen"`` or ``"other"``. With nothing chosen, "that result" still
        # names the roll's one die (or both equal dice); "the other result" is then undefined and measures 0.
        "die_choice",
        # RULE 706's other randomization — "a number from A to B chosen at
        # random" (Hapato's Might, PAR-80): deliberately a *separate* field
        # from ``die_result`` (`GameContext.random_result`, set by
        # `RandomNumberEffect`) since RULE 706.11 only treats literal
        # "roll a die" text as a die roll subject to dice-replacement
        # effects — this must stay invisible to those.
        "random_result",
        # RULE 705: how many of this resolution's coin flips were won (``won`` true) or
        # lost (``won`` false) — "for each flip you win" (Flock of Rabid Sheep).
        "coin_flips",
    }
)

#: Arithmetic every amount may carry, applied in this order. Named rather
#: than left to per-card kinds because "half its power, rounded up" and "one
#: more than the number of Elves" are printed on cards constantly, and each
#: was otherwise a new ``amount_from_half_*`` parameter.
#: ``divide`` rounds **down** unless ``round_up`` is set — RULE 107.2's
#: default.
_MODIFIER_KEYS = ("power_of", "multiply", "divide", "round_up", "plus", "minus", "minimum", "maximum")

#: Largest exponent ``power_of`` will raise its base to. "Target player draws
#: 2^X cards" (Mathemagics) is unbounded on the card, but nothing can draw more
#: than the library holds and a runaway X must not build a huge integer; 30
#: keeps 2^30 (~1.07 billion) far above any library while staying cheap.
MAX_POWER_OF_EXPONENT = 30


def pool_fraction(size: int, divisor: int, round_up: bool) -> int:
    """"Half / a third of the `size` permanents they control" (PAR-320): RULE 107.1a rounds down unless the card says
    "rounded up". A non-positive size or divisor measures 0."""
    if size <= 0 or divisor <= 0:
        return 0
    return -(-size // divisor) if round_up else size // divisor


def _players(context: "GameContext", controller_id: Optional[str], scope: str) -> list[Any]:
    """The players ``scope`` covers, in APNAP order (RULE 101.4)."""
    living = list(context.state.living_players())
    if scope == "each_opponent":
        return [p for p in living if p.id != controller_id]
    if scope == "you":
        return [p for p in living if p.id == controller_id]
    return living


def _as_player(context: "GameContext", subject: Any, controller_id: Optional[str]) -> Any:
    """``subject`` as a player: itself if it is one, else its controller."""
    if subject is None:
        return effect_conditions._player_by_id(context, controller_id)
    if getattr(subject, "instance_id", None) is None:
        return subject  # already a `Player`
    return effect_conditions._player_by_id(
        context, getattr(subject, "controller_id", None)
    )


def _resource_of(player: Any, resource: str) -> int:
    """One player's ``resource`` (see `RESOURCES`) as an int."""
    if player is None:
        return 0
    if resource == "life":
        return int(getattr(player, "life", 0) or 0)
    if resource == "ring_level":
        return int(getattr(player, "ring_level", 0) or 0)
    zone = {"hand_size": "hand", "graveyard_size": "graveyard",
            "library_size": "library"}.get(resource)
    if zone is None:
        return 0
    return len(getattr(player, zone, []) or [])


def _base(
    amount: dict[str, Any],
    context: "GameContext",
    source: Any,
    targets: Optional[list[Any]],
) -> int:
    kind = amount.get("kind")
    controller_id = effect_conditions._controller_id(source, context)

    if kind == "ability_resolution_count":
        return int(getattr(context, "ability_resolution_count", None) or 0)

    if kind == "fixed":
        value = amount.get("amount", 0)
        return int(value) if isinstance(value, int) and not isinstance(value, bool) else 0

    if kind == "greater_of":
        # "…the number of Zombies you control or the number of Zombie cards in your graveyard, whichever is
        # greater" (Prophet of the Scarab) — the larger of two measurements.
        return max(
            amount_of(amount.get("left"), context, source, targets),
            amount_of(amount.get("right"), context, source, targets),
        )

    if kind == "if":
        holds = effect_conditions.condition_holds(amount.get("condition"), context, source, targets)
        return amount_of(amount.get("then") if holds else amount.get("otherwise"), context, source, targets)

    if kind == "count_selector":
        from .continuous import count_selector  # function-scoped: import cycle

        selector = amount.get("selector")
        if not selector:
            return 0
        if amount.get("each_target"):
            # PAR-284 milestone 23 / RULE 109.5: "the total number of creatures **those players** control" -- the
            # count taken as each distinct chosen player in turn, added up.
            players = {}
            for chosen in targets or []:
                player = _as_player(context, chosen, controller_id) if chosen is not None else None
                if player is not None and getattr(player, "id", None) is not None:
                    players[player.id] = player
            single = {k: v for k, v in amount.items() if k != "each_target"}
            return sum(_base(single, context, source, [player]) for player in players.values())
        if amount.get("of"):
            # "…the number of Islands **target opponent** controls" — the count is taken as
            # that player, not as the ability's controller.
            counted_for = _as_player(
                context, effect_conditions.subject_of(str(amount["of"]), context, source, targets),
                controller_id,
            )
            controller_id = getattr(counted_for, "id", None) or controller_id
        reference = source
        incarnation = getattr(context, 'resolving_source_incarnation', None)
        if (reference is not None and incarnation is not None
                and incarnation != getattr(source, 'zone_incarnation', None)):
            reference = context.state.zone_visit_sources.get((source.instance_id, incarnation))
            if reference is None:
                from copy import copy
                reference = copy(source)
                reference.counters = effect_conditions.source_counters(context, source)
        if amount.get("reference") and amount["reference"] != "self":
            # PAR-123: "for each creature blocking **it**" / "for each **other** attacking creature that
            # shares a creature type with **it**" — the counted-against object is the one a pronoun
            # names (the group trigger's firing object), not the ability's own source.
            reference = effect_conditions.subject_of(str(amount["reference"]), context, source, targets)
            if reference is None:
                return 0
            incarnation = getattr(reference, "zone_incarnation", None)
        selector = effect_conditions.pin_source_reference(selector, reference, incarnation)
        return int(
            count_selector(
                context.state, controller_id,
                selector if isinstance(selector, dict) else str(selector), source=reference,
            ) or 0
        )

    if kind == "abs_diff":
        # "…the difference between that creature's power and its toughness." (Jaws of Defeat) — RULE 107.1, the
        # non-negative difference of two measurements.
        return abs(
            amount_of(amount.get("left"), context, source, targets)
            - amount_of(amount.get("right"), context, source, targets)
        )

    if kind == "targets_count":
        return len([t for t in (targets or []) if t is not None])

    if kind == "player_count":
        return len(_players(context, controller_id, str(amount.get("scope", "each_player"))))

    if kind == "this_way":
        tally = str(amount.get("tally", ""))
        if tally not in THIS_WAY_TALLIES:
            return 0
        return int(getattr(context, tally, 0) or 0)

    if kind == "attackers_declared":
        return int((getattr(context, "trigger_event", None) or {}).get("matching_attacker_count", 0))

    if kind == "cast_spell_targets_matching":
        from .combat import matches_object_filter  # function-scoped: combat imports the models

        event = getattr(context, "trigger_event", None) or {}
        wanted_filter = amount.get("filter") or {}
        count = 0
        for target_id in dict.fromkeys(event.get("target_instance_ids") or ()):
            target = context.state.find_object(target_id)
            if target is None:
                continue
            if amount.get("you_control") and getattr(target, "controller_id", None) != controller_id:
                continue
            if matches_object_filter(target, wanted_filter, state=context.state):
                count += 1
        return count

    if kind == "vote_group_count":
        from .voting import vote_group_members  # function-scoped: voting reads `continuous`

        controller_id = getattr(source, "controller_id", None)
        ballots = (getattr(context, "trigger_event", None) or {}).get("ballots") or []
        return len(vote_group_members(context.state, ballots, controller_id, str(amount.get("group", ""))))

    if kind == "trigger_event":
        field = str(amount.get("field", ""))
        if not field:
            return 0
        raw = (getattr(context, "trigger_event", None) or {}).get(field)
        if isinstance(raw, (list, tuple, set, frozenset)):
            return len(raw)  # "for each of that spell's colors" (Ramos): a collection counts its members
        if isinstance(raw, bool) or not isinstance(raw, int):
            return 0
        return int(raw)

    if kind == "event_cursor":
        # Clone/undo prunes older turns; a current-turn ordinal stays stable.
        return sum(1 for _ in context.state.events_this_turn())

    if kind == "event_count":
        from .static_conditions import _events_this_turn_matching

        trigger = amount.get("trigger")
        if amount.get("of"):
            # PAR-284 milestone 23 / RULE 109.5: "cards put into **target player's** graveyard ... this turn" -- the
            # trigger's "you" is the named player, not the ability's controller.
            named = _as_player(
                context, effect_conditions.subject_of(str(amount["of"]), context, source, targets), controller_id)
            controller_id = getattr(named, "id", None)
        if not isinstance(trigger, dict) or not trigger.get("event") or controller_id is None:
            return 0
        reference = source
        if source is not None and source.controller_id != controller_id:
            from copy import copy

            # RULE 109.5: "you" is the resolving ability's controller, even after its source changes control.
            reference = copy(source)
            reference.controller_id = controller_id
        # RULE 202.3: "the total mana value of the spells you've cast this turn" sums the cast event's own ``mana_value``
        # (the value the spell had as it was cast, X included), the sibling of the counters' ``sum_amount``.
        sum_field = "amount" if amount.get("sum_amount") is True else (
            amount["sum_field"] if amount.get("sum_field") in EVENT_COUNT_SUM_FIELDS else None)
        tally = _events_this_turn_matching(context.state, trigger, reference, controller_id, amount.get("scope"),
                                          sum_field=sum_field)
        # RULE 601.2i: "... other than the first" -- the first matching event is not counted, and no tally goes below 0.
        return max(0, tally - 1) if amount.get("exclude_first") is True else tally

    if kind == "chosen_colors_shared_with_trigger_spell":
        event = getattr(context, "trigger_event", None) or {}
        spell = context.state.find_object(event.get("instance_id")) if event.get("instance_id") is not None else None
        picked = {str(c).upper() for c in (getattr(source, "chosen_colors", None) or [])}
        return len(picked & {str(c).upper() for c in (getattr(spell, "colors", None) or set())})

    if kind == "trigger_event_counter":
        counters = (getattr(context, "trigger_event", None) or {}).get("counters") or {}
        if not amount.get("counter"):
            return sum(int(value or 0) for value in counters.values())
        return int(counters.get(str(amount["counter"]), 0) or 0)

    if kind == "moved_sum":
        characteristic = str(amount.get("characteristic", "mana_value"))
        if characteristic not in CHARACTERISTICS:
            return 0
        total = 0
        for obj in getattr(context, "moved_objects", []) or []:
            if characteristic == "mana_value":
                total += int(getattr(obj, "mana_value", 0) or 0)
            else:
                total += int(getattr(obj, characteristic, 0) or 0)
        return total

    if kind in ("this_way_count", "this_way_sum", "this_way_max"):
        if kind == "this_way_count":
            return len(this_way_matching(context, source, amount))
        characteristic = str(amount.get("characteristic", "mana_value"))
        if characteristic not in CHARACTERISTICS:
            return 0
        if kind == "this_way_max":
            return this_way_greatest(context, source, amount, characteristic)
        return this_way_sum(context, source, amount, characteristic)

    if kind == "this_way_card_types":
        # RULE 608.2h: a discarded / sacrificed member is read from its event's snapshot of the types it had (the object is
        # already elsewhere); the object pools read the objects. Supertypes and subtypes are not card types.
        pool = str(amount.get("pool", ""))
        if pool in THIS_WAY_EVENTS:
            members = [e.get("object_types") or () for e in discarded_this_way(context, source, None, False, pool)]
        else:
            members = [type_line_type_words(o.card.type_line) for o in this_way_objects(context, source, pool)]
        return len({str(t).lower() for words in members for t in words} & CARD_TYPES)

    if kind in ("discarded_this_way", "sacrificed_this_way"):
        return len(discarded_this_way(
            context, source, amount.get("card_type"), bool(amount.get("negate")), kind.split("_")[0]))

    if kind == "damaged_creatures_since_mark":
        start = getattr(source, "window_event_mark", len(context.state.event_log))
        return len({e.get("target_id") for e in context.state.event_log[start:]
                    if e.type == "DAMAGE" and e.get("target_is_creature")
                    and e.get("source_id") == getattr(source, "instance_id", None)
                    and e.get("amount", 0) > 0})
    if kind == "counter_recipients_since_mark":
        # RULE 608.2c: "those creatures" are exactly the creatures the preceding instruction put counters on -- one per
        # distinct recipient, so a replaced or prohibited placement (RULE 101.2) leaves its creature out, and a
        # recipient that left the battlefield still counts (the placement happened).
        start = getattr(source, "window_event_mark", len(context.state.event_log))
        return len({e.get("target_id") for e in context.state.event_log[start:]
                    if e.type == "COUNTER" and not e.get("is_player") and e.get("recipient_is_creature")
                    and int(e.get("amount", 0) or 0) > 0})
    if kind == "created_count":
        return len(context.created_objects)
    if kind == "moved_count":
        wanted = str(amount.get("card_type") or "").lower()
        return sum(
            1 for obj in getattr(context, "moved_objects", []) or []
            if not wanted or wanted in {w.lower() for w in obj.type_words}
        )

    if kind == "die_result":
        result = getattr(context, "die_result", None)
        if result is None:
            result = (getattr(context, "trigger_event", None) or {}).get("die_result")
        return int(result) if isinstance(result, int) else 0

    if kind == "die_choice":
        choice = getattr(context, "die_choice", None)
        kept = list(getattr(context, "die_results", None) or [])
        if choice is not None:
            return int(choice.get("chosen" if amount.get("which") == "chosen" else "other", 0))
        if amount.get("which") == "chosen" and kept and len(set(kept)) == 1:
            return kept[0]
        return 0

    if kind == "die_results":
        kept = list(getattr(context, "die_results", None) or [])
        if not kept:
            kept = list((getattr(context, "trigger_event", None) or {}).get("results") or [])
        which = amount.get("which")
        if which == "even":
            return sum(1 for r in kept if r % 2 == 0)
        if which == "odd":
            return sum(1 for r in kept if r % 2 == 1)
        if which == "different":
            return len(set(kept))
        if which == "equal":
            return sum(1 for r in kept if r == amount.get("value"))
        return len(kept) if which == "all" else 0

    if kind == "coin_flips":
        outcome = getattr(context, "coin_outcome", None) or {}
        return int(outcome.get("wins" if amount.get("won", True) else "losses", 0))

    if kind == "random_result":
        result = getattr(context, "random_result", None)
        return int(result) if isinstance(result, int) else 0

    if kind == "color_count" and amount.get("of") == TRIGGER_SPELL_REFERENT:
        event = getattr(context, "trigger_event", None) or {}
        spell = context.state.find_object(event.get("instance_id")) if event.get("instance_id") is not None else None
        return len(getattr(spell, "colors", None) or ())

    subject = effect_conditions.subject_of(
        str(amount.get("of") or "source"), context, source, targets
    )

    if kind == "color_count":
        # RULE 105.1 / 608.2h: the colors of the referent as it is (a target) or as it last was (an earlier clause's
        # pick, now in another zone: `colors` falls back to the card's printed colors).
        if getattr(subject, "kind", None) == "spell":
            subject = getattr(subject, "obj", None)  # a targeted spell is its `StackItem`
        if (subject is not None and getattr(subject, "zone", None) is not None
                and subject.zone.value != "battlefield"):
            # RULE 608.2h / 400.7: a permanent an earlier clause moved ("destroy target creature. You gain 1 life for
            # each of its colors") counts the colors its battlefield visit had, colour-changing effects included, not
            # the printed colors the card has in its new zone.
            last_visit = context.state.zone_visit_sources.get((subject.instance_id, subject.zone_incarnation - 1))
            if last_visit is not None:
                subject = last_visit
        return len(getattr(subject, "colors", None) or ()) if subject is not None else 0

    if kind == "counters":  # MEC-83
        counter = str(amount.get("counter", ""))
        if not counter or subject is None:
            return 0
        counters = getattr(subject, "counters", None) or {}
        if (amount.get('of') or 'source') == 'source':
            counters = effect_conditions.source_counters(context, source)
        # RULE 603.10a: a leaves-the-battlefield / dies trigger about ``subject``
        # itself counts the counters it had *then* — the object is already in
        # another zone by the time the ability resolves, with its counters gone.
        event = getattr(context, "trigger_event", None) or {}
        if (
            event.get("counters") is not None
            and event.get("instance_id") == getattr(subject, "instance_id", None)
        ):
            counters = event.get("counters")
        if (amount.get("of") == "previous_target" and not counters
                and getattr(subject, "zone", None) is not None and subject.zone.value != "battlefield"):
            # RULE 608.2h / 400.7: "exile target creature. You gain life equal to the number of counters on it" -- the
            # earlier clause moved the target, so its counters are the ones the battlefield visit just before it had.
            counters = context.state.zone_visit_counters.get(
                (subject.instance_id, subject.zone_incarnation - 1), counters)
        if counter == ANY_COUNTER_KIND:
            # RULE 122.1: "for each counter on it" -- counters of every kind (the sum of the positive tallies).
            return sum(int(v) for v in counters.values() if v and v > 0)
        return int(counters.get(counter, 0) or 0)

    if kind == "counter_kinds":
        counters = (effect_conditions.source_counters(context, source)
                    if (amount.get('of') or 'source') == 'source'
                    else getattr(subject, 'counters', None) or {})
        return sum(1 for v in counters.values() if v and v > 0)

    if kind == "counters_among_creatures":
        player_id = getattr(subject, "id", None)
        if player_id is None:
            return 0
        return sum(
            sum(v for v in (getattr(obj, "counters", None) or {}).values() if v and v > 0)
            for obj in context.state.battlefield
            if getattr(obj, "is_creature", False) and obj.controller_id == player_id
        )

    if kind == "counters_among_permanents":
        # "counters among artifacts and creatures you control" (Lux Artillery): every counter of every
        # kind on the permanents ``scope`` names, the controller's own. An artifact creature is one
        # permanent, so it is counted once.
        if scope_types := _COUNTER_SCOPES.get(str(amount.get("scope", ""))):
            return sum(
                sum(v for v in (getattr(obj, "counters", None) or {}).values() if v and v > 0)
                for obj in context.state.battlefield
                if obj.controller_id == controller_id and any(has(obj) for has in scope_types)
            )
        return 0

    if kind == "domain":  # MEC-83 / RULE 702.42a — distinct basic land types
        from .continuous import count_selector  # function-scoped: import cycle

        player = _as_player(context, subject, controller_id)
        player_id = getattr(player, "id", None) or controller_id
        if player_id is None:
            return 0
        return int(count_selector(
            context.state, player_id, "basic_land_types_among_lands_you_control",
            source=source,
        ) or 0)

    if kind == "spells_cast_this_turn":
        player = _as_player(context, subject, controller_id)
        return int(context.state.spells_cast_this_turn.get(getattr(player, "id", None), 0))

    if kind == "damage_dealt_this_turn":
        player = _as_player(context, subject, controller_id)
        return int(context.state.damage_dealt_to_players_this_turn.get(getattr(player, "id", None), 0))

    if kind == "physical_property":
        if subject is None:
            return 0  # An empty library revealed no object to measure.
        from .physical_properties import measured
        value = measured(context.state, subject)
        if value is None:
            raise ValueError("Physical property must be observed before using its amount")
        return value

    if kind == "characteristic":
        # RULE 608.2h: measure a particular member of the prior selection now.
        if amount.get("of") == "amassed_army":
            # RULE 701.47a (MEC-145): "the amassed Army" is the Army the earlier amass instruction of this resolution
            # put counters on (`AmassEffect` lists it in `created_objects`), measured now with those counters.
            from .continuous import has_subtype  # function-scoped: continuous imports this module

            army = next((o for o in reversed(context.created_objects or []) if has_subtype(o, "army")), None)
            if army is None or amount.get("characteristic") not in ("power", "toughness"):
                return 0
            context.recompute()
            return max(0, int(getattr(army, str(amount["characteristic"]), 0) or 0))
        if amount.get("of") == "previous_subject" and "index" in amount:
            index = amount["index"]
            previous = list(context.previous_targets or [])
            subject = previous[index] if isinstance(index, int) and 0 <= index < len(previous) else None
        characteristic = str(amount.get("characteristic", ""))
        if characteristic not in CHARACTERISTICS:
            return 0
        event_key = amount.get("event_key")
        if amount.get("of") == "trigger_subject" and isinstance(event_key, str):
            event = getattr(context, "trigger_event", None) or {}
            subject_id = event.get(event_key)
            subject = context.state.find_object(subject_id)
            expected_visit = (event.get("subject_zone_incarnations") or {}).get(event_key)
            if (expected_visit is not None
                    and (subject is None or subject.zone_incarnation != expected_visit)):
                # RULE 608.2h/400.7: the firing object is the exact old visit,
                # even if its physical card has returned before resolution.
                snapshot = context.state.zone_visit_characteristics.get((subject_id, expected_visit), {})
                return int(snapshot.get(characteristic, 0))
        expected_source = getattr(context, "resolving_source_incarnation", None)
        if (amount.get("of") == "source" and source is not None and expected_source is not None
                and getattr(source, "zone_incarnation", None) != expected_source):
            # RULE 608.2h: the resolving ability still names the original
            # source, not a newer visit of the same physical card.
            snapshot = context.state.zone_visit_characteristics.get((source.instance_id, expected_source), {})
            return int(snapshot.get(characteristic, 0))
        if str(amount.get("of")) == "trigger_subject" and characteristic in ("power", "toughness"):
            # RULE 400.7: for a dies/leaves trigger the subject is gone by now, so its firing
            # event's snapshot of ``power``/``toughness`` beats a stale re-lookup.
            snapshot = (getattr(context, "trigger_event", None) or {}).get(characteristic)
            if snapshot is not None:
                return int(snapshot or 0)
        if getattr(subject, "kind", None) == "spell":
            subject = getattr(subject, "obj", None)  # a targeted spell is its `StackItem`
        if subject is None:
            return 0
        if characteristic == "mana_value":
            # RULE 202.3/709.5: use the live object, including a Room's unlocked costs.
            return int(getattr(subject, "mana_value", 0) or 0)
        return int(getattr(subject, characteristic, 0) or 0)

    if kind == "target_defense":
        # RULE 119.3-adjacent: how much "damage" the target can absorb —
        # life for a player, loyalty for a planeswalker, toughness for a
        # creature. Read live (the caller times the measurement, e.g. a
        # `bind` takes it before its body deals the damage).
        if subject is None:
            return 0
        if getattr(subject, "instance_id", None) is None:
            return int(getattr(subject, "life", 0) or 0)  # a Player
        if getattr(subject, "is_planeswalker", False):
            return int((getattr(subject, "counters", None) or {}).get("loyalty", 0) or 0)
        if getattr(subject, "is_creature", False):
            return int(getattr(subject, "toughness", 0) or 0)
        return 0  # a battle, or something with no defensive stat

    if kind == "x_paid":
        # RULE 107.3m / 608.2h: a permanent's ability retains the X from
        # its original battlefield visit if that permanent has left.
        visit = getattr(context, "resolving_source_incarnation", None)
        if (source is not None and subject is source and visit is not None
                and visit != source.zone_incarnation):
            subject = context.state.zone_visit_sources.get((source.instance_id, visit))
        return int(getattr(subject, "x_paid", 0) or 0)

    if kind == "counters_removed_as_cost":
        event = getattr(context, "trigger_event", None)
        if event is not None and event.get("counters_removed_as_cost") is not None:
            return int(event.get("counters_removed_as_cost"))
        # PAR-67 (Sage of Hours): "Remove all +1/+1 counters from this
        # creature: for each five counters removed this way, take an extra
        # turn after this one." — the removal happened as this ability's own
        # *cost*, not a resolving effect, so it has no `GameContext`
        # accumulator to read the way `this_way`'s tallies do; the amount is
        # stamped on the source directly at payment time instead (see
        # `activation_mixin._pay_activation_cost`), the `x_paid` sibling of
        # "remember what this activation just paid".
        return int(getattr(subject, "counters_removed_as_cost", 0) or 0)

    if kind == "resource":
        resource = str(amount.get("resource", ""))
        if resource not in RESOURCES:
            return 0
        reduce = _RESOURCE_AGGREGATES.get(str(amount.get("aggregate", "")))
        if reduce is not None:
            # A `scope`-worth of players collapsed to one number (Windfall's
            # "greatest number a player discarded this way").
            players = _players(
                context, controller_id, str(amount.get("scope", "each_player"))
            )
            values = [_resource_of(p, resource) for p in players]
            return int(reduce(values)) if values else 0
        # No referent named means "you" -- the acting player of a `trigger_subject_referent` ("each player's upkeep, that
        # player loses half their life") included -- not whoever controls the source.
        player = _as_player(context, subject if amount.get("of") else None, controller_id)
        if player is None:
            return 0
        if resource == "life_lost_this_turn":
            # RULE 119.3: the life this player lost so far this turn (Wound Reflection's "the life they lost this turn"),
            # the per-player entry of the tally `continuous` sums for "your opponents lost".
            return int((getattr(context.state, "life_lost_this_turn", None) or {}).get(player.id, 0) or 0)
        return _resource_of(player, resource)

    return 0  # fail-safe: an unmodelled measurement contributes nothing


#: `counters_among_permanents`'s ``scope`` vocabulary: the predicates (any one matching) a permanent must pass.
_COUNTER_SCOPES: dict[str, tuple[Any, ...]] = {
    "artifacts_and_creatures_you_control": (
        lambda o: bool(getattr(o, "is_creature", False)),
        lambda o: bool(getattr(o.card, "is_artifact", False)),
    ),
}


def amount_of(
    amount: Optional[dict[str, Any]],
    context: "GameContext",
    source: Any = None,
    targets: Optional[list[Any]] = None,
) -> int:
    """Measure ``amount`` right now. No amount, or an unmodelled one, is 0.

    A plain ``int`` is accepted in place of a dict, so a node's parameter can
    be written as the literal it usually is without a ``fixed`` wrapper.
    """
    if amount is None:
        return 0
    if isinstance(amount, bool):
        return 0
    if isinstance(amount, int):
        return amount
    if not isinstance(amount, dict) or amount.get("kind") not in AMOUNT_KINDS:
        return 0

    value = _base(amount, context, source, targets)

    # "2^X" — the measured value becomes the exponent of an integer base.
    power_of = amount.get("power_of")
    if isinstance(power_of, int) and not isinstance(power_of, bool) and power_of >= 0:
        value = power_of ** max(0, min(value, MAX_POWER_OF_EXPONENT))
    multiply = amount.get("multiply")
    if isinstance(multiply, int) and not isinstance(multiply, bool):
        value *= multiply
    divide = amount.get("divide")
    if isinstance(divide, int) and not isinstance(divide, bool) and divide > 0:
        # RULE 107.2: rounded down unless the card says otherwise.
        value = -(-value // divide) if amount.get("round_up") else value // divide
    plus = amount.get("plus")
    if isinstance(plus, int) and not isinstance(plus, bool):
        value += plus
    minus = amount.get("minus")
    if isinstance(minus, int) and not isinstance(minus, bool):
        value -= minus
    elif isinstance(minus, dict):
        # "…equal to the number of cards in defending player's hand **minus** the number of cards in your hand"
        # (Mr. Foxglove) — the subtrahend is itself a measured amount.
        value -= amount_of(minus, context, source, targets)
    minimum = amount.get("minimum")
    if isinstance(minimum, int) and not isinstance(minimum, bool):
        value = max(value, minimum)
    maximum = amount.get("maximum")
    if isinstance(maximum, int) and not isinstance(maximum, bool):
        value = min(value, maximum)
    return value


#: "<verb>ed this way" pools by name -> the event each member is logged as (RULE 701.8 discard, RULE 701.17 sacrifice).
#: PAR-225: a bounce is logged as the permanent leaving the battlefield for the hand (RULE 701.3), so "returned" reads
#: `LEAVES_BATTLEFIELD` events and `THIS_WAY_EVENT_ZONES` narrows them to those whose destination is the hand.
THIS_WAY_EVENTS: dict[str, str] = {
    "discarded": "DISCARD_CARD", "sacrificed": "SACRIFICE", "returned": "LEAVES_BATTLEFIELD",
}
THIS_WAY_EVENT_ZONES: dict[str, str] = {"returned": "hand"}


#: The "<verb>ed this way" pools by name (RULE 608.2c: "this way" is exactly what the instruction before it did).
#: Three live on `GameContext` and are reset per resolution; discard and sacrifice are read from the `mark_event_log`
#: window (`THIS_WAY_EVENTS`) because their instruction can pause for the affected player's answer.
#: RULE 205.2a: the card types (not supertypes, subtypes or the engine's "permanent" marker) a "for each card type among"
#: count looks at.
CARD_TYPES: frozenset[str] = frozenset({
    "artifact", "battle", "creature", "enchantment", "instant", "kindred", "land", "planeswalker", "sorcery",
})
THIS_WAY_POOLS: frozenset[str] = frozenset({"exiled", "destroyed", "milled", "discarded", "sacrificed", "returned", "revealed", "returned_card"})
_CONTEXT_POOL_FIELDS: dict[str, str] = {"exiled": "exiled_objects", "destroyed": "destroyed_objects", "milled": "milled_objects", "revealed": "revealed_objects",
                                         "returned_card": "returned_card_objects"}


#: The numeric event fields an `event_count` amount may sum instead of counting events (``sum_amount`` is the
#: counters' ``amount``): a cast event's ``mana_value``.
EVENT_COUNT_SUM_FIELDS: frozenset[str] = frozenset({"mana_value"})


def this_way_objects(context: "GameContext", source: Any, pool: str) -> list[Any]:
    """The objects ``pool`` holds for the resolution now running -- the one resolver every typed "this way" amount and
    condition reads. An unknown pool, or one nothing has filled yet, is empty (never a guess)."""
    if pool in THIS_WAY_EVENTS:
        found = (context.state.find_object(e.get("instance_id")) for e in discarded_this_way(context, source, None, False, pool))
        return [obj for obj in found if obj is not None]
    field = _CONTEXT_POOL_FIELDS.get(pool)
    found = list(getattr(context, field, None) or []) if field else []
    if pool == "revealed":
        # RULE 701.20a: cards a player revealed by choosing them ("reveal any number of ... cards in your hand",
        # `RevealAnyNumberHandCardsEffect`) are kept on the source, so they survive the pick's pause.
        picked = (context.state.find_object(iid) for iid in getattr(source, "revealed_with_ids", None) or [])
        found += [obj for obj in picked if obj is not None and obj not in found]
    return found


def this_way_matching(context: "GameContext", source: Any, spec: dict[str, Any]) -> list[Any]:
    """The members of ``spec["pool"]`` that satisfy ``spec``'s filter. A discard / sacrifice with only a card-type
    filter is answered from the events themselves (a sacrificed *token* has no object left to look at, but still
    counts); anything finer needs the objects."""
    pool = str(spec.get("pool", ""))
    if pool not in THIS_WAY_POOLS:
        return []
    by_you = getattr(source, "controller_id", None) if spec.get("of") == "you" and pool in THIS_WAY_EVENTS else None
    if pool in THIS_WAY_EVENTS and not (spec.get("subtype") or spec.get("color")):
        events = discarded_this_way(context, source, spec.get("card_type"), bool(spec.get("negate")), pool, by_you)
        if spec.get("nontoken"):
            # RULE 111.1 + 608.2h: "nontoken permanents you returned this way" -- the event snapshots the Token marker.
            events = [e for e in events if "token" not in (e.get("object_types") or ())]
        return events
    found = [o for o in this_way_objects(context, source, pool) if this_way_matches(o, spec)]
    if spec.get("of") == "you" and pool == "destroyed":
        # RULE 608.2h / 400.7: "creatures you controlled that were destroyed this way" (Kaya's Wrath) -- the controller each
        # object had on the battlefield (`GameContext.destroyed_controllers`), recorded for untargeted mass destroys too.
        mine = getattr(source, "controller_id", None)
        found = [o for o in found if context.destroyed_controllers.get(getattr(o, "instance_id", None)) == mine]
    elif spec.get("of") == "you" and pool in _CONTEXT_POOL_FIELDS:
        # RULE 608.2h: "if a creature you controlled was destroyed this way" (Demonic Junker) -- who controlled the object is
        # judged as it was before the instruction moved it (`GameContext.target_controllers_before`), not in its new zone.
        you = getattr(source, "controller_id", None)
        before = getattr(context, "target_controllers_before", None) or {}
        found = [o for o in found if before.get(getattr(o, "instance_id", None)) == you]
    return found


def this_way_sum(context: "GameContext", source: Any, spec: dict[str, Any], characteristic: str) -> int:
    """Total ``characteristic`` over the members of ``spec["pool"]`` that satisfy ``spec``'s filter.

    RULE 608.2h: a discarded / sacrificed object is measured by the characteristics it last had where it was (hand /
    battlefield), which its ``DISCARD_CARD`` / ``SACRIFICE`` event snapshots -- the object itself is already in
    another zone (new object, RULE 400.7) or, for a token, gone. So those pools sum the *event* values, one per zone
    visit (no double counting, tokens included); a subtype / colour filter still looks at the object, which a
    vanished token cannot satisfy. The object pools (exiled / destroyed / milled) read the objects directly."""
    pool = str(spec.get("pool", ""))
    if pool not in THIS_WAY_EVENTS:
        return sum(int(getattr(o, characteristic, 0) or 0) for o in this_way_matching(context, source, spec))
    events = discarded_this_way(context, source, spec.get("card_type"), bool(spec.get("negate")), pool)
    if spec.get("subtype") or spec.get("color"):
        events = [e for e in events
                  if (obj := context.state.find_object(e.get("instance_id"))) is not None and this_way_matches(obj, spec)]
    return sum(int(e.get(characteristic, 0) or 0) for e in events)


def this_way_greatest(context: "GameContext", source: Any, spec: dict[str, Any], characteristic: str) -> int:
    """Largest ``characteristic`` over the members of ``spec["pool"]`` (0 when empty). Like `this_way_sum`, a discarded /
    sacrificed member is read from the characteristics its event snapshot recorded (RULE 608.2h), not the moved object."""
    pool = str(spec.get("pool", ""))
    if pool not in THIS_WAY_EVENTS:
        return max((int(getattr(o, characteristic, 0) or 0) for o in this_way_matching(context, source, spec)), default=0)
    events = discarded_this_way(context, source, spec.get("card_type"), bool(spec.get("negate")), pool)
    if spec.get("subtype") or spec.get("color"):
        events = [e for e in events
                  if (obj := context.state.find_object(e.get("instance_id"))) is not None and this_way_matches(obj, spec)]
    return max((int(e.get(characteristic, 0) or 0) for e in events), default=0)


def type_marker_matches(types: Any, wanted: str) -> bool:
    """Whether the card-type words ``types`` satisfy ``wanted``. RULE 110.4: "permanent" (and "nonland_permanent") is
    not a card type but a marker for having at least one permanent type, so it never appears in a type set itself."""
    from ..models.cards.card_query import PERMANENT_CARD_TYPES  # the one permanent-type list

    words = {str(t).lower() for t in types}
    if wanted == "permanent":
        return bool(words & PERMANENT_CARD_TYPES)
    if wanted == "nonland_permanent":
        return bool(words & PERMANENT_CARD_TYPES) and "land" not in words
    return wanted in words


def this_way_matches(obj: Any, spec: dict[str, Any]) -> bool:
    """Whether a pooled object satisfies the optional ``card_type`` (+ ``negate``) / ``subtype`` / ``color`` of ``spec``."""
    from .continuous import card_types_of, has_subtype  # function-scoped: continuous imports this module

    card_type = str(spec.get("card_type") or "").lower()
    if card_type and (type_marker_matches(card_types_of(obj), card_type) == bool(spec.get("negate"))):
        return False
    if spec.get("nontoken") and getattr(obj, "is_token", False):
        return False
    subtype = str(spec.get("subtype") or "").lower()
    if subtype and not has_subtype(obj, subtype):
        return False
    color = str(spec.get("color") or "").upper()
    return not color or color in {str(c).upper() for c in (getattr(obj, "colors", None) or ())}


def discarded_this_way(
    context: "GameContext", source: Any, card_type: Optional[str] = None, negate: bool = False,
    pool: str = "discarded", player_id: Optional[str] = None,
) -> list[Any]:
    """The ``DISCARD_CARD`` / ``SACRIFICE`` events (``pool``) logged since the source's `MarkEventLogEffect` window opened
    (RULE 608.2c: "this way" is exactly what the instruction before it discarded / sacrificed). The window lives on the
    source rather than on the resolution's `GameContext`, so it survives the `pending_choice` pause of a discard or
    sacrifice the affected player answers later. ``card_type`` keeps objects whose type words include it (``negate``:
    lack it)."""
    mark = getattr(source, "window_event_mark", None)
    start = len(context.state.event_log) if mark is None else int(mark)  # no window opened: nothing is "this way"
    wanted = str(card_type or "").lower()
    kind = THIS_WAY_EVENTS[pool]
    zone = THIS_WAY_EVENT_ZONES.get(pool)
    events = [e for e in context.state.event_log[start:] if e.type == kind and (zone is None or e.get("to_zone") == zone)]
    if player_id is not None:  # "if you sacrificed a creature this way": only that player's own events (RULE 701.17a)
        # A leaves-the-battlefield event (the "returned" pool) names the permanent's last-known controller (RULE 608.2h).
        events = [e for e in events if (e.get("player_id") if e.get("player_id") is not None
                                        else e.get("controller_id")) == player_id]
    if not wanted:
        return events
    return [e for e in events if type_marker_matches(e.get("object_types") or (), wanted) != negate]
