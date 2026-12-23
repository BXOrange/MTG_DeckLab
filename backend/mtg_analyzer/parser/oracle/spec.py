"""`AbilitySpec` — the intermediate representation between parse and bind.

Reference: docs/concepts/09_ORACLE_EFFECT_PARSER.md ("THE INTERMEDIATE
REPRESENTATION").

One parsed ability = one `AbilitySpec`: pure, JSON-serializable data that
carries *no behaviour*. It is the contract the whole parser hangs off:

* the **front-end** (later phases) produces it from oracle text,
* it is what gets cached/versioned and, above all, **validated** — it is
  the security boundary, so nothing derived from card text ever becomes
  code; an effect is named by a whitelisted string + a params dict,
* the **back-end** (`game/binding/core.py`) turns it into `GameEffect`
  objects via the `EffectRegistry`.

This module is intentionally **pure** (no `game/` imports). It validates
*structure* and clamps numeric magnitudes; whether an effect *type* is
actually known is the binder's check, because that requires the registry.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from ...models.cards.creature_types import CREATURE_SUBTYPES
from . import frame_check

#: The kinds of ability an `AbilitySpec` can describe (docs/09 IR).
#: Mirrors the effect hierarchy in game/effects/core.py plus "keyword".
#: MEC-118, RULE 115.1 / 601.2c: the ``target_chooser`` param value for "target `<X>` of an opponent's choice".
TARGET_CHOOSER_OPPONENT = "opponent"
#: PAR-295 (RULE 205.2a): a graveyard pick naming a union of card types ("creature or enchantment card") is the target kind
#: ``<scope>_types_<a>_<b>...`` over these words in alphabetical order; `game/targeting.py` generates a filter per subset.
UNION_KIND_PREFIX = "types_"
#: ``creature_filter["arrived_in_graveyard_this_turn"]`` value for "put there from anywhere this turn" (any origin zone).
ARRIVAL_ANYWHERE = "any"
GRAVEYARD_UNION_CARD_TYPES = ("artifact", "battle", "creature", "enchantment", "instant", "land", "planeswalker", "sorcery")

ALLOWED_ABILITY_KINDS: frozenset[str] = frozenset(
    {"spell_effect", "triggered", "activated", "static", "replacement",
     "enter_replacement", "keyword"}
)

#: Ability kinds that resolve one or more one-shot effects (and therefore
#: must carry at least one `EffectSpec`).
_EFFECT_BEARING_KINDS: frozenset[str] = frozenset(
    {"spell_effect", "triggered", "activated", "enter_replacement"}
)

#: `AbilitySpec.strive_cost`'s shape: one or more brace-delimited symbols
#: (``"{2}{U}"``, ``"{1}"``, ``"{X}"``) — mirrors `parser/oracle/catalogue/
#: keywords.py`'s ``_COST_RUN`` (that module can't be imported here without
#: pulling its whole keyword-table machinery in for one regex).
_STRIVE_COST_RE = re.compile(r"(\{[^{}]+\})+")

#: Hard cap on numeric effect parameters. A malformed/hostile spec must not
#: be able to wedge a game session with an absurd loop count (e.g. "draw
#: 10^9 cards"); numeric params are clamped into ``[0, MAX_EFFECT_MAGNITUDE]``
#: at validation time (docs/09 "SECURITY MODEL": clamp params).
MAX_EFFECT_MAGNITUDE: int = 10_000

#: Numeric effect params subject to clamping (includes a keyword's "n", and
#: replacement-effect scale factors ``plus``/``multiplier`` — Angel of
#: Vitality/Hardened Scales/Fiery Emancipation).
_CLAMPED_PARAM_KEYS: tuple[str, ...] = (
    "amount", "group_amount", "count", "exact_count", "max_count", "x", "n", "generic", "plus", "multiplier",
    # RULE 706 dice: a die's face count and the ignore-lowest/highest rider
    # (`RollDieEffect` / `roll_dice_modifier`) — a garbled "roll a d10^9"
    # must not make a results-table row unreachable or wedge the roll loop.
    "sides", "ignore_lowest", "ignore_highest",
    # RULE 113.2c: a flag keyword printed several times on one line ("Cascade, cascade").
    "instances",
)

#: `EffectSpec.condition`'s whitelisted keys — see that field's docstring.
#: ``"target_is_controller"`` (RULE 603.4-style, gated on the *chosen
#: target* rather than an announced-cost flag — "target player gets two
#: rad counters. If that player is you, create a Treasure token." The
#: Ghoul, Gunslinger-shaped) checks the ability's own resolved target
#: (`game/effects/core.py`'s `ConditionalEffect._condition_holds`) against this
#: effect's controller.
#: ``"bargained"`` (RULE 701.x, Beseech the Mirror's "if this spell was
#: bargained, …") is Kicker's own ``"kicked"`` gate for a different optional
#: additional cost — same `GameObject`-flag shape, same resolve-time check.
#: ``"kicked_at_least"`` (PAR-17, RULE 702.34a — "if it was kicked twice,
#: `<effect>`.", Archangel of Wrath) is Multikicker's own count threshold,
#: an int rather than a bool (``kicker_count >= n``).
#: ``"life_gained_this_turn_at_least"`` (RULE 119.3 — "if you gained N or
#: more life this turn, `<effect>`.", Frodo, Adventurous Hobbit) reads
#: `GameState.life_gained_this_turn`. ``"is_ring_bearer"``/``"ring_tempted_
#: at_least"`` (RULE 701.51b/701.52a, Tales of Middle-earth) read `Player.
#: ring_bearer_id`/``ring_level`` — Frodo's own second clause is the first
#: card needing *both* of a condition dict's keys to hold together, which
#: is why `effects.ConditionalEffect._condition_holds` ANDs every key
#: present instead of picking the first recognised one.
_ALLOWED_CONDITION_KEYS: frozenset[str] = frozenset(
    {
        "kicked", "kicked_at_least", "bargained", "gift_promised", "madness_cost_paid", "surge_cost_paid", "prowl_cost_paid", "blitz_cost_paid", "teamwork_paid", "tribute_paid", "target_is_controller",
        "life_gained_this_turn_at_least", "opponent_lost_life_this_turn_at_least",
        "is_ring_bearer", "ring_tempted_at_least",
        # ``ring_tempted_at_most`` is `ring_tempted_at_least`'s upper-bound
        # mirror — "… <effect>. Otherwise, the Ring tempts you." (Frodo,
        # Sauron's Bane) was an if/else over one threshold, written as two
        # complementary conditionals because the IR had no "otherwise"
        # branch. **ENG-37's `if_else` node retired that spelling**: Frodo
        # now carries one node over one `ring_tempted` bound, so nothing
        # produces this key any more. Kept because the upper bound is real
        # vocabulary a future card may print on its own, and because of what
        # it recorded — see below.
        # It was **evaluated by `ConditionalEffect._condition_holds` but
        # missing from this whitelist**, and went unnoticed because Frodo
        # nests it: before ENG-37 made `validate()` recurse, a nested
        # condition was never checked at all, so the same key would have
        # been rejected at depth 0 and accepted one level down. Kept as a
        # standing example of what the depth hole was hiding.
        "ring_tempted_at_most",
        "controls_none_of_type", "source_x_paid_at_least",
        "creatures_died_this_turn_at_least", "graveyard_has_type", "target_is_player",
        "not_already_exerted", "is_first_combat_phase", "is_your_turn",
        "opponent_cast_color_this_turn", "no_creatures_on_battlefield",
        "source_is_renowned", "source_is_suspected", "attached_is_suspected", "sacrificed_cost_was_suspected", "shares_type_with_linked_exile", "source_was_cast",
        "source_was_cast_from_hand",  # PAR-120
        "source_was_cast_from_graveyard",  # RULE 601.2a (Increasing Devotion)
        "source_entered_untapped", "cast_outside_sorcery_speed", "cast_via_escape",
        "cast_during_your_main_phase",  # PAR-120, Addendum
        "cards_in_graveyard_at_least", "entering_object_unique_name",
        # MEC-43 round 4C: Dark Petition's Spell mastery (a graveyard-count
        # gate narrowed to instant/sorcery cards) and Poison the Cup's
        # Foretell-gated scry (wired but unreachable — see `effects.py`'s
        # `_condition_holds` for why nothing sets `GameObject.foretold` yet).
        "instant_sorcery_cards_in_graveyard_at_least", "source_was_foretold",
        # MEC-74: reusable controller-scoped count gate (for example,
        # Omnath's "if you control eight or more lands") and the distinct
        # per-creature derived-power existence gate of Garruk's Uprising.
        "count_selector_at_least", "controls_creature_power_at_least",
        # RULE 701.30d (PAR-29): "clash with an opponent. if you win, … /
        # otherwise, …" — the outcome an earlier `ClashEffect` in the same
        # resolution stashed on `GameContext.clash_won` (or the firing
        # `CLASHED` event's own ``won``).
        "clash_won",
        # PAR-30: the pre-daybound Innistrad werewolf day/night check
        # (RULE 603.4 intervening-if) — "if no spells were cast last turn,
        # transform ~." / "if a player cast 2 or more spells last turn,
        # transform ~." Both read `GameState._last_turn_spell_count`.
        "no_spells_cast_last_turn", "two_or_more_spells_cast_last_turn",
        # PAR-30 / RULE 601.2b: "if this spell's additional cost was paid,
        # `<effect>`." / "… unless <its> additional cost was paid." — the
        # generic optional-additional-cost sibling of ``bargained``, reading
        # `GameObject.additional_cost_paid` (see that field). A bool; ``False``
        # is the "unless … paid" negative.
        "additional_cost_paid",
        # PAR-30 threaten/damage-rider after-tails, gated on the creature a
        # *previous* clause in the same resolution chose
        # (`GameContext.previous_targets`; `effects.ConditionalEffect.
        # _condition_holds`): ``previous_target_has_subtype`` (Goatnap "if
        # that creature is a Goat, …"), ``previous_target_is_equipped``
        # (Awaken the Sleeper), ``previous_target_power_at_most``
        # (Driftgloom Coyote), and ``previous_target_is_creature`` (Searing
        # Barb "~ deals N damage to any target. If it's a creature, it
        # can't block this turn." — the "any target" clause can land on a
        # non-creature). All bool except ``*_at_most``/``*_has_subtype``.
        "previous_target_has_subtype", "previous_target_is_equipped",
        "previous_target_power_at_most", "previous_target_power_at_least",
        "previous_target_is_creature",
        # PAR-30 Suspect one-off shapes / RULE 701.60c: "choose up to one
        # target creature. If it's suspected, exile it. Otherwise, suspect
        # it." (Agrus Kos, Spirit of Justice) — an if/else over the chosen
        # creature's own suspected state, expressed as two mutually
        # complementary conditionals (the `clash_won`/`ring_tempted_at_most`
        # idiom). Read off this effect's own resolved ``targets`` first, then
        # `GameContext.previous_targets`. A bool.
        "previous_target_is_suspected",
        # PAR-30: RULE 603.4 intervening-if on the ability's own source's
        # current (derived) subtypes — "If this creature is a Detective, …"
        # (Tenth District Hero). A string subtype word.
        "source_has_subtype",
        # PAR-30 / RULE 701.6x: "then if you've done all four this turn,
        # transform ~." (Avatar Aang) — every bending keyword action
        # (waterbend/earthbend/firebend/airbend) is in the ability
        # controller's `GameState.bends_this_turn` set. A bool.
        "did_all_bends_this_turn",
        # Blight Curse batch — "draw a card **if you control that
        # creature**. If you don't control it, …" (Auntie Ool, Cursewretch)
        # — the firing `EventType.COUNTER`'s ``recipient_controller_id`` vs
        # this ability's controller. A bool; ``False`` is the "if you don't
        # control it" branch.
        "counter_recipient_is_you",
    }
)

#: The `game/effects/composition.py` node types (ENG-37), which are the only
#: effect types whose ``params`` may carry an `_validate_condition`-shaped
#: ``condition``. Named here rather than imported because `parser/oracle/`
#: must not import `game/` (docs/09); `tests/test_composition_nodes.py`
#: asserts this stays equal to `isa`'s `COMPOSITION` classification.
_COMPOSITION_EFFECT_TYPES: frozenset[str] = frozenset(
    {"seq", "if_else", "optional", "for_each", "bind"}
)

#: PAR-175 (RULE 608.2c): the effect types a "you may X. If you do, Y." antecedent may be, because the engine's
#: `composition.game_fingerprint` -- how it learns that X was actually performed -- observes their footprint (zone
#: membership, life, tapped state, counters, attachment, damage, the source's zone, the stack). An antecedent of any
#: other type (mana, player counters, designations, emblems, ...) leaves no trace the check can see, so the clause
#: stays unclaimed rather than running Y on a guess. ``search`` is the one performed-by-attempting type
#: (`composition.ALWAYS_DONE_ANTECEDENTS`). Kept equal to the engine's view by `tests/test_par175_clause_linkage.py`.
IF_YOU_DO_ANTECEDENT_TYPES: frozenset[str] = frozenset({
    "draw", "discard", "exile", "exile_hand_card", "exile_own_graveyard_cards", "choose_objects", "sacrifice_self", "add_counters",
    "search", "tap", "attach", "create_token", "bind",
    # PAR-207: "mill N cards" moves library cards to the graveyard; "amass" makes an Army or adds counters to one.
    "mill", "amass",
    # PAR-208: "remove a counter from it. If you do, ..." -- the counter totals are part of the fingerprint.
    "remove_counters",
    # A card placed from hand moves zones (Ultra Magnus-shaped "you may put … onto the battlefield. If you do, …").
    "put_from_hand_onto_battlefield", "put_from_defending_hand", "group_put_from_hand",
    # Fire Prophecy: a hand card put on the bottom of the library changes hand and library membership.
    "put_hand_cards_on_library",
    # PAR-228: "each player may shuffle their hand and graveyard into their library. Each player who does draws" --
    # performed by attempting (`composition.ALWAYS_DONE_ANTECEDENTS`), so an empty hand and graveyard still counts.
    "shuffle_hand_and_graveyard_into_library",
})
#: A ``bind`` antecedent measures an amount and runs its body: the body's types must be allowed too.
IF_YOU_DO_BODY_TYPES: frozenset[str] = frozenset({"bind"})


def if_you_do_antecedent_ok(effects: list[dict]) -> bool:
    """Whether every effect of a serialized antecedent (recursing into a ``bind`` body) has an observable footprint."""
    for effect in effects:
        if effect.get("type") not in IF_YOU_DO_ANTECEDENT_TYPES:
            return False
        if effect["type"] in IF_YOU_DO_BODY_TYPES and not if_you_do_antecedent_ok(
            list((effect.get("params") or {}).get("effects") or [])
        ):
            return False
    return True


#: Non-``kind`` keys a **structured** effect condition may carry, and the
#: type each must have (ENG-36). The ``kind`` vocabulary itself lives in
#: `game/effect_conditions.py` and `game/static_conditions.py`, which this
#: package must not import (docs/09) — so the shape is checked here and the
#: name there, exactly as a static's ``active_if`` has always been handled.
#: ``conditions``/``condition`` are the ``all``/``not`` combinators' operands
#: and recurse instead of matching a type here.
_STRUCTURED_CONDITION_FIELDS: dict[str, type] = {
    "roles": list,  # PAR-300 ``combat_since_your_last_upkeep``: attacks / blocks / becomes_blocked
    "designation": str, "of": str, "scope": str, "flag": str, "subtype": str, "card_type": str, "color": str,
    "counter": str, "selector": (str, dict), "name": str, "keyword": str,
    "op": str, "step": str,  # ``during_step`` (Misleading Signpost)
    "phase": str,  # ``during_phase`` (PAR-176)
    "margin": int,  # ``opponent_controls_more_lands`` (PAR-176)
    "of_player": str,  # ``opponent_has_more`` (PAR-336): "active_player" compares only the player whose step it is
    "min": int, "max": int, "amount": int, "min_power": int,
    "zone": str, "incarnation": int,
    "attacker_id": int,  # PAR-299 ``you_attacked_with_this_turn`` (scope "source"): the exiling creature, stamped at resolution
    "colors": list, "types": list,
    "spell_type": str,  # ``another_spell_cast_this_turn`` (RULE 601: "another instant or sorcery spell")
    "value": int,  # ``any_die_result`` threshold (RULE 706.3: "10 or higher")
    "note": str, "answer": str,  # ``guess_note_is`` (RULE 608.2d): which note an ``ask_player`` clause stored, and its answer
    "spell_types": list,  # PAR-283 ``opponent_cast_matching_spell_this_turn``: card-type words of the spell cast
    "words": list,  # PAR-283 ``sacrificed_cost_is`` / ``discarded_cost_is``: the characteristic words a cost object had
    "cost": str,  # ENG-62 ``kicked``: which printed kicker cost ("{1}{U}"), RULE 702.33f
    "stat": str, "extreme": str, "holder": str,  # PAR-298 ``creature_stat_extreme``: power / toughness, greatest / least, who holds it
    "pool": str, "negate": bool,  # PAR-132 ``this_way_pool``: which "this way" pool, and "noncreature card"
}

#: PAR-284 milestone 22: the effect params that may carry a count read as the spell / ability is announced (RULE 601.2c):
#: a dict target count (`TargetSpec.count_selector`), or a divided damage's total (`DealDamageEffect.announced_amount`).
ANNOUNCED_COUNT_PARAMS: tuple[str, ...] = ("count_selector", "target_count_selector", "announced_amount")

#: The literal placeholders for a spell's announced {X} (RULE 107.3) that may sit in
#: a numeric amount field until the engine substitutes the paid value.
X_SENTINELS: frozenset[str] = frozenset({"x", "-x"})

#: The placeholder the parser stamps where a bare "it"/"that creature" under a RULE
#: 603.1 group trigger means the object that fired it: as ``trigger_event_key`` beside
#: ``target_kind: "trigger_subject"`` (or as an ``add_counters`` ``trigger_subject_key``).
#: The parser cannot name the event field — the binder resolves it per event type.
GROUP_SUBJECT_KEY_SENTINEL = "__group_subject__"

#: PAR-203 (RULE 608.2d): where a later clause of the same resolution says "the chosen type" / "that color" /
#: "the chosen name", the parser cannot know the answer, so the clause carries one of these placeholders instead
#: and `composition._build` swaps in the value the ``choose_for_source`` effect stamped on the source (resolved
#: lazily, when the body is built, so a body that waits behind the choice still sees the answer).
CHOSEN_TYPE_SENTINEL = "$chosen_type"
CHOSEN_COLOR_SENTINEL = "$chosen_color"
CHOSEN_NAME_SENTINEL = "$chosen_name"
CHOSEN_LAND_TYPE_SENTINEL = "$chosen_land_type"
#: PAR-298 (RULE 608.2d): "Choose odd or even." ("mana value of the chosen quality") and "Choose a card type." ("each card of the
#: chosen type"), answered by the same ``choose_for_source`` effect (kinds ``parity`` / ``card_type``).
CHOSEN_PARITY_SENTINEL = "$chosen_parity"
CHOSEN_CARD_TYPE_SENTINEL = "$chosen_card_type"

#: PAR-120's structured count selector — ``{"zone", "of", "filter", "distinct"}`` —
#: validated by shape only (the zone/scope/`distinct` vocabularies are named here
#: because this package cannot import `game/`; `tests/test_par120_count_phrase.py`
#: asserts they stay equal to `continuous`'s own).
SELECTOR_ZONES: frozenset[str] = frozenset({"battlefield", "graveyard", "hand", "exile", "library"})
SELECTOR_SCOPES: frozenset[str] = frozenset({"you", "opponents", "any", "chosen", "defending"})
SELECTOR_DISTINCT: frozenset[str] = frozenset({"power", "toughness", "mana_value", "name", "card_type", "creature_type", "permanent_type", "color", "door_name", "color_pair", "keyword", "counter_kind"})
#: PAR-284 milestone 18 / RULE 702: the keyword abilities a ``distinct: "keyword"`` selector may count ("the number of
#: abilities from among flying, first strike, ... found among creatures you control", Odric, Blood-Cursed); its
#: ``keywords`` list is clamped to this vocabulary, which is the evergreen set of RULE 702 slugs (`combat.has` spelling).
SELECTOR_COUNTABLE_KEYWORDS: frozenset[str] = frozenset({
    "flying", "first strike", "double strike", "deathtouch", "haste", "hexproof", "indestructible", "lifelink",
    "menace", "reach", "trample", "vigilance", "defender", "flash", "fear", "intimidate", "shadow", "skulk",
    "horsemanship", "protection", "ward", "infect", "wither",
})
#: PAR-284 milestone 18 / RULE 601.2i: ``with_spells_cast_this_turn`` adds the colors / card types of the spells the
#: controller has cast this turn (the `SPELL_CAST` events' snapshots) to a distinct color / card-type count ("the number
#: of colors among permanents you control and spells you've cast this turn", First Family).
SELECTOR_SPELL_UNION_DISTINCT: frozenset[str] = frozenset({"color", "card_type"})
SELECTOR_AGGREGATES: frozenset[str] = frozenset({"max", "sum"})
#: PAR-318 / RULE 205.3m: ``share`` counts the largest group of selected objects with one characteristic in common.
SELECTOR_SHARES: frozenset[str] = frozenset({"creature_type"})
#: ``power_or_toughness`` (PAR-284 milestone 20): the larger of an object's power and toughness, for "the greatest power and/or
#: toughness among ..." (Freelance Muscle).
SELECTOR_VALUES: frozenset[str] = frozenset({
    "mana_value", "power", "toughness", "power_or_toughness", "counters", "mana_symbols", "unlocked_doors"})

#: PAR-284 milestone 17: a player-count selector ``{"players": <scope>, "where": {"kind": <kind>, ...}}`` counts the
#: players in the scope that satisfy one predicate (`game/player_counts` evaluates it; mirrored here because this package
#: cannot import `game/`). Scope -> RULE 102.2 opponents / every living player.
SELECTOR_PLAYER_SCOPES: frozenset[str] = frozenset({"opponents", "players"})
#: Predicate kind -> the extra keys it requires (all else is refused): ``min`` is a threshold clamped like any count,
#: ``counter`` a player-counter name (RULE 122.1), ``combat`` a flag, ``compare`` more / fewer than the controller with a
#: structured battlefield ``selector``.
SELECTOR_PLAYER_PREDICATES: dict[str, frozenset[str]] = {
    "dealt_damage_this_turn": frozenset({"combat"}),
    "hand_size": frozenset({"min"}),
    "counters": frozenset({"counter", "min"}),
    "drew_this_turn": frozenset({"min"}),
    "lands_entered_this_turn": frozenset({"min"}),
    "controls_compared": frozenset({"compare", "selector"}),
}
SELECTOR_PLAYER_COMPARISONS: frozenset[str] = frozenset({"more", "fewer"})

#: Non-``kind`` keys an `effect_amounts` measurement spec may carry (the
#: operands of an ENG-37 B5 `amount_compare`), and the type each must have.
#: The ``kind`` vocabulary itself is `game/effect_amounts.py`'s (not
#: importable here, docs/09); ``str`` fields are further shape-checked there.
#: Per-effect amount parameters ENG-47 retired in favour of one operand (a `bind` over an
#: `effect_amounts` measurement). The registry's factories read params with ``p.get``, so a spec
#: that still carried one would silently resolve to the unmeasured default; validation refuses it
#: instead. Each value says what replaces it.
RETIRED_EFFECT_PARAMS: dict[str, str] = {
    "amount_from_target_power": "bind{characteristic power of target}",
    "amount_from_half_own_life": "bind{resource life, divide 2, round_up}",
    "amount_from_half_target_life": "bind{resource life of target/previous_player, divide 2, round_up}",
    "amount_from_damage_dealt_this_turn": "bind{damage_dealt_this_turn of target}",
    "amount_from_source_power": "bind{characteristic power of source} over `taxed_draw.amount`",
    "amount_from_created_object_mana_value": "bind{characteristic mana_value of created}",
    "pt_from_count_selector": "bind{count_selector} into create_token power/toughness '$x'",
    "amount_from_target_hand_size": "bind{resource hand_size of target} over add_mana.amount",
    "amount_from_target_count_selector": "bind{count_selector of target} over add_mana.any_amount",
    "amount_if_trigger_subject_subtype": "bind{if is_subtype ...} over add_counters.amount",
    "amount_if_trigger_subject_subtype_value": "bind{if is_subtype ...} over add_counters.amount",
    "count_if_additional_cost_paid": "bind{if additional_cost_paid} over the count",
}

_AMOUNT_SPEC_FIELDS: dict[str, type] = {
    "index": int,
    "property": str,
    "trigger": dict,  # a turn-history event_count uses the existing trigger predicate shape
    "of": str, "reference": str, "characteristic": str, "counter": str, "selector": (str, dict),
    "event_key": str,  # exact trigger subject field, resolved by the trigger binder
    "tally": str, "scope": str, "resource": str, "field": str, "aggregate": str, "card_type": str,
    "amount": int, "multiply": int, "divide": int, "plus": int,
    # PAR-284 milestone 21 / RULE 107.1b: ``minus`` is a literal or a second measured amount ("the number of cards in
    # your hand minus the number of cards in that player's hand", Bulwark); the engine floors the difference at
    # ``minimum`` and validates the subtrahend recursively like ``left`` / ``right``.
    "minus": (int, dict),
    "minimum": int, "maximum": int, "round_up": bool,
    # PAR-284 milestone 18 / RULE 601.2i: an `event_count` that skips the first matching event ("for each spell you've
    # cast this turn other than the first"), floored at 0, before any multiplier.
    "exclude_first": bool,
    # PAR-284 milestone 23 / RULE 109.5: a `count_selector` with ``of: target`` summed over EVERY chosen target player
    # ("the total number of creatures those players control", Officious Interrogation), not just the first.
    "each_target": bool,
    # PAR-284 milestone 19: a `trigger_event` amount's expected firing event ("DAMAGE" / "LIFE_GAINED" / "LIFE_LOST"),
    # checked against the ability's own trigger by `gate._event_amount_antecedent_ok`.
    "event": str,
    # PAR-284 milestone 18 / RULE 122.1: an `event_count` that adds each matching event's ``amount`` ("for each +1/+1
    # counter you've put on creatures under your control this turn") instead of counting the events.
    "sum_amount": bool,
    "negate": bool,  # PAR-132 `discarded_this_way`: count the cards that do NOT have ``card_type``
    # PAR-175 M4b `this_way_count` / `this_way_sum`: which "<verb>ed this way" pool, narrowed by creature subtype / colour.
    "pool": str, "subtype": str, "color": str,
    "nontoken": bool,  # PAR-353 `this_way_count` (Flood of Tears): "nontoken permanents you control" (RULE 111.1)
    "won": bool,  # RULE 705: the `coin_flips` amount counts won (True) or lost (False) flips
    # RULE 706: the `die_results` amount counts the kept dice of the last roll by ``which`` (even / odd / different /
    # equal ``value`` / all).
    "which": str, "value": int,
    "condition": dict, "then": (int, dict), "otherwise": (int, dict),
    "left": (int, dict), "right": (int, dict),
}

#: `AbilitySpec.conditional_flash`'s whitelisted keys — see that field's
#: docstring. A deliberately separate whitelist from `_ALLOWED_CONDITION_KEYS`
#: above: that one gates whether an already-resolving *effect* applies;
#: this one gates a *cast/activation legality* check instead (RULE 601.3a's
#: sorcery-speed timing / RULE 606.3's loyalty timing), so the two security
#: boundaries stay distinct per docs/09.
#: ``"targets_a_commander"`` (Timely Ward-shaped, MEC-7) — see
#: `condition_query.conditional_flash_holds`'s docstring for why this one
#: alone is checked against the caster's actual chosen targets rather than
#: purely off the object/state the way ``"entered_this_turn"`` is.
#: ``"targets_a_permanent_you_control"`` (PAR-226, Flash Photography) is the
#: second target-dependent key, checked the same optimistic-then-real way.
#: ``"active_if"`` (PAR-226 — "you may cast this spell as though it had flash
#: if you control a Human", "this spell has flash as long as …") holds a
#: structured static-condition dict (`game/static_conditions.py`'s
#: vocabulary, checked live against the spell and its controller); an
#: unrecognized ``kind`` fails closed there, exactly as for a static's own
#: ``active_if``.
#: ``"unconditional"`` (MEC-44, Necromancy — "You may cast this spell as
#: though it had flash.", no gate at all) is the trivially-true member every
#: other key here lacked: a plain, unqualified flash grant still needs a
#: `conditional_flash` entry to reach `combat.has(obj, "flash")`-shaped
#: legality (`can_cast`'s own check), it just never has anything to test.
#: ``"controller_beholds_subtype"`` (PAR-30, Molten Exhale — "you may cast
#: this spell as though it had flash if you behold a Dragon as an additional
#: cost") — a string subtype word; holds when the caster controls a
#: permanent of that subtype or holds a card of it in hand (i.e. *could*
#: behold one). **Documented simplification:** the behold reveal itself and
#: its being an additional cost aren't separately modeled — the same "the
#: 'or pay {N}' behold alternative is dropped" precedent PAR-29 set.
ALLOWED_CAST_CONDITION_KEYS: frozenset[str] = frozenset(
    {"entered_this_turn", "targets_a_commander", "unconditional",
     "controller_beholds_subtype", "active_if", "targets_a_permanent_you_control"}
)

#: RULE 601.2f/117.3a-adjacent: "If you control a commander, you may cast
#: this spell without paying its mana cost." (Deadly Rollick/Deflecting
#: Swat/Fierce Guardianship-shaped) — a condition-gated *alternative* cost
#: (free, not just reduced), whitelisted the same way `conditional_flash`
#: gates a cast-*timing* permission; this one instead gates a cast-*cost*
#: permission, so it's its own field/whitelist (`AbilitySpec.
#: free_cast_condition`) rather than reusing that one.
#: Steps a printed "cast this spell only during <step>" may name (`game/phases.py` step names).
CAST_TIMING_STEPS: frozenset[str] = frozenset({"upkeep", "declare_attackers", "declare_blockers", "end"})

ALLOWED_FREE_CAST_CONDITION_KEYS: frozenset[str] = frozenset(
    {
        "control_commander",
        # RULE 500.7-adjacent "if it's not your turn"/"if it's your turn"
        # (Force of Negation/Force of Vigor's own alt-cost gate, MEC-15) —
        # shares this whitelist/evaluator rather than getting its own, since
        # both are "is this alternative cost/cast option available right
        # now" checks (`AbilitySpec.alt_cost`'s own ``condition`` key reuses
        # this exact vocabulary).
        "not_your_turn",
        "your_turn",
        # "If an opponent cast three or more spells this turn, you may pay
        # {0} rather than pay this spell's mana cost." (Mindbreak Trap,
        # MEC-12) — a board-count threshold rather than the other keys'
        # plain booleans, so its value is a positive int instead of
        # ``True``.
        "opponent_spells_cast_this_turn_at_least",
        # "If an opponent controls a Forest and you control an Island, you
        # may cast this spell without paying its mana cost." (Submerge) — a
        # fixed named board-state gate, same boolean shape as
        # ``control_commander``.
        "opponent_controls_forest_and_you_control_island",
        # "If you control a Swamp, you may pay 4 life rather than pay this
        # spell's mana cost." (RULE 118.9, Snuff Out, MEC-12) — a basic
        # land-type word rather than a plain boolean, unlike every other
        # key above.
        "control_land_type",
        # "You may cast a legendary sorcery only if you control a legendary creature or
        # planeswalker." (RULE 205.4d, Urza's Ruinous Blast) — a plain boolean gate.
        "control_legendary_creature_or_planeswalker",
        # PAR-19: "If 3 or more creatures are attacking, you may pay `<cost>`
        # rather than pay this spell's mana cost." (Lethargy Trap/Arrow
        # Volley Trap-shaped RULE 702 "Trap" template) — the combat-count
        # sibling of ``opponent_spells_cast_this_turn_at_least``, same
        # int-threshold shape.
        "creatures_attacking_at_least",
        # PAR-62/Raid: declaration history rather than a live battlefield
        # count, so it remains true after combat ends.
        "you_attacked_this_turn",
        "another_spell_cast_this_turn",
        # "You can't cast this spell during your first, second, or third turns of the game." (Serra Avenger) — the
        # value N is how many of the caster's own turns forbid it; holds on every other turn.
        "own_turn_after",
        # "You can't cast this spell unless an opponent lost life this turn." (Rakdos, Lord of Riots) — a plain boolean gate.
        "opponent_lost_life_this_turn",
        # "If a creature is attacking you and you control a Forest and a Plains, you may cast this creature without
        # paying its mana cost and as though it had flash." (Qasali Ambusher) -- a named combat/board gate, like
        # Submerge's: ``{"land_types": [...], "grants_flash": bool}`` (the flash is part of this one permission).
        "creature_attacking_you_and_control_land_types",
    }
)

#: RULE 118.9 "You may pay `<cost>` rather than pay this spell's mana
#: cost." (Force of Will/Force of Negation/Force of Vigor/Daze-shaped,
#: MEC-15) — a single spell-level alternative *payment*, as opposed to
#: `free_cast_condition`'s alternative of paying *nothing*. A dict from
#: this small closed vocabulary (mirrors `additional_cost`'s "fixed
#: template, not open cost text" reasoning): ``pay_life`` (an int),
#: ``return_to_hand`` (a permanent subtype word — Daze's own Island),
#: ``exile_hand_card_color`` (a WUBRG letter — the Force cycle's own
#: "exile a `<color>` card from your hand"), and ``condition`` (optional,
#: `ALLOWED_FREE_CAST_CONDITION_KEYS`-shaped — Force of Negation/Vigor's
#: own "if it's not your turn" gate). At least one payment key is
#: required; ``game/costs.py``'s `ActivationCost` is the actual charging
#: engine (`game/binding/core.py` builds one from this dict, mirroring
#: `additional_cost`'s own `parse_activation_cost` reuse).
ALLOWED_ALT_COST_KEYS: frozenset[str] = frozenset(
    {
        "pay_life", "return_to_hand", "exile_hand_card_color", "condition",
        # MEC-12's remaining "pitch" shapes: a genuinely different fixed
        # mana cost (the Bringer cycle's "{W}{U}{B}{R}{G}"), a bare
        # sacrifice type word (Downhill Charge's "a Mountain" — reuses
        # `additional_cost`'s own vocabulary rather than duplicating it),
        # a qualifier-filtered sacrifice (Flare of Denial's "a nontoken
        # blue creature" — `combat.matches_object_filter`-shaped),
        # a counted sacrifice (`ActivationCost.sacrifice_count`'s own
        # ``(count, subtype)`` shape), a counted return-to-hand
        # (Gush's "return two Islands"), and Angelic Favor's "tap an
        # untapped creature you control" (`ActivationCost.tap_others`'s own
        # ``(count, subtype)`` shape, reused the same way).
        "mana", "sacrifice", "sacrifice_count", "sacrifice_filter", "return_to_hand_count",
        "tap_others",
        # PAR-19's own wider tail: the counted sibling of
        # ``exile_hand_card_color`` (Soul Spike/Sunscour/Allosaurus Rider's
        # "exile 2 `<color>` cards…") and the discard-zone "Pitch" basic-
        # land cycle (Abolish/Flameshot/Outbreak/Snag's "discard a
        # `<land type>` card…") — see `game/costs.py`'s `ActivationCost.
        # exile_hand_card_color_count`/``discard_land_type``.
        "exile_hand_card_color_count", "discard_land_type",
        # PAR-299 (Invigorate cycle): "[rather than pay ...] you may have `<an opponent | each other player>` gain N
        # life" -- ``[scope, N]``, scope ``opponent`` or ``each_other`` (`ActivationCost.others_gain_life`).
        "others_gain_life",
        # PAR-299 (Blazing/Nourishing/Sickening Shoal): the exiled card's mana value is the spell's X (RULE 107.3).
        "mana_value_x",
        # PAR-19: "Spend only mana produced by Treasures to cast it this
        # way." (Security Rhox) — scopes the ``mana`` key above to one
        # `game/mana_abilities.MANA_SOURCE_KINDS` bucket. Not itself a
        # payment component (it modifies ``mana``, the same way
        # ``condition`` modifies the whole cost rather than paying
        # anything on its own) — excluded from the "at least one real
        # payment component" check below.
        "mana_source_kind",
    }
)

#: RULE 605.3a's ``ManaPool.pool_by_source`` bucket vocabulary (PAR-19) —
#: shared by `AbilitySpec.alt_cost`'s ``mana_source_kind`` key and
#: `AbilitySpec.cast_mana_source_restriction` below, so both validate
#: against the same closed set `game/mana_abilities.MANA_SOURCE_KINDS`
#: defines (not imported directly — `parser/oracle/**` must have no
#: `game/` imports, the front-end security boundary).
MANA_SOURCE_KINDS: frozenset[str] = frozenset({"treasure", "basic_land", "creature"})

#: RULE 601.2b/604.3 "as an additional cost to cast this spell, <cost>." —
#: the closed vocabulary an `AbilitySpec.additional_cost` may name. Kept this
#: small (rather than reusing the free-text `ActivationCost` parser) because
#: an additional cost is recognized off a fixed template, not open cost text;
#: `game/costs.py`'s `parse_activation_cost` still does the actual charging,
#: fed this dict the same way it already accepts an `AbilitySpec.cost` dict.
#: The single additional costs an "…or pay {N}" alternative (`additional_cost["or_mana"]`) may pair with the mana.
_OR_MANA_COST_KEYS: frozenset[str] = frozenset(
    {"sacrifice", "discard", "pay_life", "exile_from_graveyard", "reveal_from_hand", "tap_others", "forage"}
)
#: PAR-285: the closed vocabulary of a qualified "sacrifice a <permanent>" cost word (RULE 701.17, 601.2b): main types
#: (RULE 300.1), narrowing adjectives (colours RULE 105.1, supertypes RULE 205.4a, token / tapped state) and the
#: "with power N or greater" tail (RULE 208.1). `catalogue.sacrifice_clause` reads these same sets when it parses the
#: phrase; the engine's `continuous.matches_permanent_word` reads the resulting word.
PERMANENT_COST_TYPE_WORDS: frozenset[str] = frozenset({
    "artifact", "creature", "enchantment", "land", "planeswalker", "battle", "permanent",
})
PERMANENT_COST_ADJECTIVES: frozenset[str] = frozenset({
    "white", "blue", "black", "red", "green", "colorless", "multicolored", "nontoken", "nonland", "noncreature",
    "nonartifact", "nonenchantment", "basic", "snow", "legendary", "untapped", "tapped",
})
POWER_AT_LEAST_PREFIX = "power>="
#: RULE 700.9's "modified creature": a state word the engine's own `modified_creature` sacrifice type reads (it needs the
#: game state a plain permanent word cannot see), so it is a whole word, never a token of a longer one.
MODIFIED_CREATURE_WORD = "modified_creature"
_POWER_TOKEN_RE = re.compile(re.escape(POWER_AT_LEAST_PREFIX) + r"\d+")


#: PAR-339: the additional-cost components that may be paid together ("discard a card and sacrifice a creature"); each is
#: one plain payment with no alternative branch.
ADDITIONAL_COST_CONJUNCT_KEYS: frozenset[str] = frozenset({
    "discard", "sacrifice", "sacrifice_count", "tap_others", "exile_creature", "blight_required",
    "put_opponent_exile_to_graveyard", "sacrifice_all",
})


def additional_cost_sacrifice_word_ok(word: Any, allow_subtype: bool = False) -> bool:
    """A listed type word, or (PAR-285) a qualified permanent word built only from the vocabulary above
    ("legendary_creature", "creature_power>=4", "nonland_permanent"); anything else fails the spec closed."""
    if not isinstance(word, str):
        return False
    if word in _ADDITIONAL_COST_SACRIFICE_TYPES or word == MODIFIED_CREATURE_WORD:
        return True
    if allow_subtype and word in CREATURE_SUBTYPES:
        return True  # MEC-173: "sacrifice any number of Spirits" -- one creature subtype (RULE 205.3)
    tokens = word.split("_")
    return bool(tokens) and all(
        token in PERMANENT_COST_TYPE_WORDS or token in PERMANENT_COST_ADJECTIVES
        or (token.startswith("non") and token[len("non"):] in PERMANENT_COST_TYPE_WORDS)
        or _POWER_TOKEN_RE.fullmatch(token) is not None
        for token in tokens
    ) and any(token in PERMANENT_COST_TYPE_WORDS for token in tokens)


#: PAR-225: the main-type words an additional "return a `<type>` you control to its owner's hand" cost may name.
_ADDITIONAL_COST_RETURN_TYPES: frozenset[str] = frozenset({"creature", "land", "permanent", "artifact", "enchantment"})
_ADDITIONAL_COST_SACRIFICE_TYPES: frozenset[str] = frozenset(
    {
        "creature", "artifact", "land", "artifact_or_creature",
        # "sacrifice a creature or planeswalker / enchantment or pay {N}" (Silence the Echo, Betrayer's Bargain).
        "creature_or_planeswalker", "creature_or_enchantment", "creature_or_land",
        # "sacrifice a permanent" (Souls of the Lost).
        "permanent", "nonland_permanent",
        # "…sacrifice a green creature." (Natural Order, MEC-43) — the
        # same ``"<color>_creature"`` sentinel `_matches_sacrifice_type`
        # (`game/engine/activation_mixin.py`) already recognizes.
        "white_creature", "blue_creature", "black_creature", "red_creature", "green_creature",
    }
)


class SpecValidationError(ValueError):
    """An `AbilitySpec` was structurally invalid (fail-closed)."""


@dataclass(frozen=True)
class ParserProvenance:
    """Where a spec came from — for audit and cache invalidation (docs/09).

    Present from day one so the (future) LLM tier and human review drop in
    without a data migration. ``source`` is ``"rule:<id>"`` for a catalogue
    handler, ``"llm"`` for the model tier, or ``"manual"`` for a
    hand-authored spec (as in the Phase 0 fixtures).
    """

    version: str = "0"
    source: str = "manual"
    confidence: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "source": self.source, "confidence": self.confidence}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ParserProvenance":
        return cls(
            version=str(data.get("version", "0")),
            source=str(data.get("source", "manual")),
            confidence=float(data.get("confidence", 1.0)),
        )


@dataclass
class EffectSpec:
    """One whitelisted effect named by ``type`` + a ``params`` dict.

    ``type``/``params`` match `EffectRegistry.create(type, params)` exactly,
    so binding is a direct lookup (e.g. ``EffectSpec("damage", {"amount": 3})``).

    ``condition`` (parallel to `AbilitySpec.modes`) gates whether this
    *specific* effect fires at resolve time, checked against runtime state
    the binder wraps in a `game.effects.ConditionalEffect` — today just
    RULE 702.33b's "if this spell was kicked, <effect>." (``{"kicked":
    True}``, checked against ``obj.kicker_count``). A whitelisted shape
    (`_ALLOWED_CONDITION_KEYS`), not an arbitrary predicate — it can only
    gate whether an already-whitelisted effect applies, never choose *which*
    effect runs, so it doesn't widen the security boundary docs/09 sets out.

    A magnitude param (``"amount"``/``"count"``) may also be the literal
    string ``"x"`` instead of an int — the same "tie this to the spell/
    ability's own announced {X}" idiom `additional_cost`'s ``pay_life: "x"``
    uses (RULE 601.2b/107.3c). ``_clamp_params`` only touches ``int``
    values, so the sentinel string passes validation untouched;
    `RulesEngine.resolve_top_of_stack`'s ``_substitute_x`` swaps it for
    `StackItem.x` immediately before the effect applies.
    """

    type: str
    params: dict[str, Any] = field(default_factory=dict)
    condition: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"type": self.type, "params": dict(self.params)}
        if self.condition is not None:
            d["condition"] = dict(self.condition)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EffectSpec":
        condition = data.get("condition")
        return cls(
            type=str(data["type"]),
            params=dict(data.get("params") or {}),
            condition=dict(condition) if condition else None,
        )


@dataclass
class AbilitySpec:
    """A single ability parsed off a card, as pure data (docs/09 IR)."""

    ability_kind: str
    effects: list[EffectSpec] = field(default_factory=list)
    #: Triggered abilities: ``{"event": EventType, "condition": {...}?}``.
    trigger: Optional[dict[str, Any]] = None
    #: Activated abilities: ``{"mana": "{2}{R}", "taps_self": bool, ...}``.
    cost: Optional[dict[str, Any]] = None
    #: What the ability may target, e.g. ``{"kind": "any", "count": 1}``.
    target: Optional[dict[str, Any]] = None
    #: Keyword abilities: the parsed identity + any single parameter, e.g.
    #: ``{"name": "flying"}``, ``{"name": "annihilator", "n": 2}``,
    #: ``{"name": "kicker", "cost": "{2}{R}"}``, ``{"name": "protection",
    #: "quality": "red"}`` (docs/09 "Keyword abilities: the privileged
    #: fast-path handler class"). ``name`` is a catalogue slug (RULE 702.x).
    keyword: Optional[dict[str, Any]] = None
    #: A modal "Choose one —" block (RULE 700.2), ``spell_effect`` or
    #: ``triggered``: ``{"or_both": bool, "at_least": bool, "repeatable": bool, "choose": int,
    #: "options": [[EffectSpec, ...], ...], "descriptions": [str, ...]}`` —
    #: one entry per printed mode, in printed order. ``or_both`` is RULE
    #: 700.2e ("Choose one or both —"): the engine also offers casting/
    #: resolving both modes together. ``choose`` is RULE 700.2's "choose
    #: *N* —" header (``N>=2`` — "Choose two —"/"Choose three —"; ``1`` for
    #: the ordinary "choose one" case, the default when the key is absent so
    #: old specs keep working). ``at_least`` is "Choose *N* or more —" (a
    #: *variable* count, Farewell-shaped): ``choose`` becomes a minimum
    #: rather than an exact count, and any number of modes up to every mode
    #: may be chosen — mutually exclusive with ``or_both`` (Scryfall never
    #: prints both suffixes on one header). When set, the ability carries no
    #: top-level ``effects`` of its own — each mode's effects only apply
    #: once chosen. A ``spell_effect`` offers one cast action per *legal
    #: combination* of ``choose`` modes (`game/game_engine.py`, like an
    #: MDFC's two faces — `itertools.combinations` for ``choose > 1``, every
    #: size from ``choose`` to all modes when ``at_least``); a ``triggered``
    #: ability's mode(s) are instead chosen as it's put on the stack (RULE
    #: 603.3), via an iterative `trigger_mode` interactive choice
    #: (`game/rules_engine.py`'s `_place_triggers`/`resolve_trigger_mode_
    #: choice` — one mode picked per round, already-picked ones excluded
    #: from the next offer, mirroring the existing library-search
    #: `_search_choice`/`_resume_search` "pick up to N one at a time"
    #: pattern, plus a "done" option once ``choose`` are picked when
    #: ``at_least``) — the same "choice made before the target/optional
    #: choice" ordering RULE 601.2c already uses for a spell's own mode.
    #: ``entwine`` (RULE 702.42, ``spell_effect`` only) is the mana-cost
    #: string of an Entwine additional cost: paying it upgrades the header
    #: from "choose one" to "choose *all*", so the engine offers a second,
    #: separately-priced cast action alongside the per-mode ones. Unlike
    #: ``or_both`` — which hands both modes over for free — the combined
    #: offer is locked when the entwine cost isn't affordable.
    modes: Optional[dict[str, Any]] = None
    #: RULE 601.2b/604.3: a spell's "as an additional cost to cast this
    #: spell, <cost>." clause — ``spell_effect`` only, a single-key dict from
    #: a small closed vocabulary: ``{"sacrifice": "creature"|"artifact"|
    #: "land"}``, ``{"discard": <count>}``, or ``{"pay_life": <N>|"x"}`` (the
    #: literal string ``"x"`` ties the payment to the spell's own announced
    #: X, RULE 601.2b). May ride on a spec that otherwise carries no effects
    #: at all — the additional-cost line is its own oracle-text line,
    #: standalone from the spell's actual effect (see
    #: `game/binding/core.py`'s `attach_to_object`, which scans every spec
    #: for this field regardless of which one carries the "real" effects).
    additional_cost: Optional[dict[str, Any]] = None
    #: PAR-30 / RULE 601.2b: whether the ``additional_cost`` above is
    #: *optional* — "as an additional cost to cast this spell, **you may**
    #: waterbend {N}." (Katara Seeking Revenge, Ruinous Waterbending, …).
    #: An optional additional cost is offered as its own cast variant and,
    #: when paid, sets `GameObject.additional_cost_paid` for a following
    #: ``{"additional_cost_paid": …}`` `EffectSpec.condition`. Mandatory
    #: (the default, ``False``) folds in unconditionally as before.
    additional_cost_optional: bool = False
    #: RULE 702.8b/606.3: "you may cast this spell as though it had flash if
    #: <condition>" / "you may activate this permanent's loyalty abilities
    #: any time you could cast an instant if <condition>" (The Wandering
    #: Emperor-shaped) — a single-key dict from `ALLOWED_CAST_CONDITION_KEYS`
    #: (``{"entered_this_turn": True}``, RULE 606.3's "as long as ~ entered
    #: the battlefield this turn", or ``{"targets_a_commander": True}``,
    #: Timely Ward-shaped MEC-7 — the one key checked against the caster's
    #: actual chosen targets rather than purely off the object/state, see
    #: `condition_query.conditional_flash_holds`). A deliberately separate
    #: whitelist from `EffectSpec.condition`'s (see that constant's
    #: docstring) — this one gates *cast/activation timing*
    #: (`game/condition_query.py`, checked live off the object each time),
    #: not whether a resolving effect applies. May ride on any spec
    #: regardless of ``ability_kind``, same "scan every spec, attach to the
    #: object regardless of which one carries the real effects" idiom
    #: `additional_cost` uses (`game/binding/core.py`'s `attach_to_object`).
    conditional_flash: Optional[dict[str, Any]] = None
    #: PAR-35: a narrow spell-local casting window restriction. Unlike
    #: ``conditional_flash`` this removes otherwise legal windows.
    cast_timing_restriction: Optional[dict[str, Any]] = None
    #: RULE 601.2: a condition that must hold to cast this spell at all,
    #: distinct from `free_cast_condition`, which merely enables an
    #: alternative cost.  Uses that field's closed condition vocabulary and
    #: evaluator because both are checked immediately before casting.
    cast_condition: Optional[dict[str, Any]] = None
    #: PAR-35: mana surcharge paid only when this spell uses its own
    #: conditional Flash permission outside a sorcery window.
    flash_extra_cost: Optional[str] = None
    #: RULE 601.2f-adjacent: "If you control a commander, you may cast this
    #: spell without paying its mana cost." — a single-key dict from
    #: `ALLOWED_FREE_CAST_CONDITION_KEYS` (today just ``{"control_commander":
    #: True}``). Checked live off the game state at cast time
    #: (`game/condition_query.py`'s `free_cast_condition_holds`), mirroring
    #: `conditional_flash`'s "may ride on any spec regardless of
    #: ``ability_kind``" idiom — the clause is its own oracle-text line,
    #: standalone from the spell's actual effect.
    free_cast_condition: Optional[dict[str, Any]] = None
    #: RULE 118.9: "You may pay `<cost>` rather than pay this spell's mana
    #: cost." (Force of Will/Negation/Vigor, Daze — MEC-15) — see
    #: `ALLOWED_ALT_COST_KEYS`'s own docstring for the vocabulary. Hand-
    #: authored only (`game/card_catalogue`); no oracle-text grammar
    #: recognizes this shape yet — real cards phrase the payment too
    #: variably for one fixed template. Same "may ride on any spec
    #: regardless of ``ability_kind``, own oracle-text line standalone from
    #: the spell's actual effect" idiom `free_cast_condition` uses.
    alt_cost: Optional[dict[str, Any]] = None
    #: PAR-19: "Spend only mana produced by basic lands/creatures to cast
    #: this spell." (Imperiosaur/Myr Superion) — a standing restriction on
    #: the spell's own *printed* mana cost (unlike `alt_cost`'s own
    #: ``mana_source_kind``, which scopes an *alternative* cost instead — no
    #: real card needs both). One of `MANA_SOURCE_KINDS`. Bound onto the
    #: object as a plain attribute (`effect_binder.attach_to_object` →
    #: `GameObject.mana_source_kind_restriction`, the same "dynamic,
    #: getattr-read" convention `alt_cast_cost`/`alt_cast_condition`
    #: already use), consulted by `RulesEngine.cast_spell`/`GameEngine.
    #: can_cast`'s ordinary mana-payment branch.
    cast_mana_source_restriction: Optional[str] = None
    #: "Spend only `<color>` mana on X." (Drain Life, MEC-43) — a WUBRG
    #: letter naming which color the spell's own printed ``{X}`` (not its
    #: other pips) must be paid with; ``None`` for an ordinary spell.
    #: Distinct from `cast_mana_source_restriction` above (that one scopes
    #: the whole cost by mana *source*, this one scopes only the ``{X}``
    #: portion by *color*) — no real card needs both. Bound the same
    #: "dynamic, getattr-read" way (`GameObject.x_spend_color_restriction`),
    #: consulted by `GameEngine.effective_cast_cost`'s ``{X}``-resolution
    #: branch (`models.mana.mana_cost.ManaCost.with_x_colored`).
    cast_x_color_restriction: Optional[str] = None
    #: "Strive — This spell costs `<cost>` more to cast for each target
    #: beyond the first." (MEC-4) — not a RULE 702 keyword at all (no CR
    #: entry defines it; Scryfall's `keywords` array is the only place it's
    #: named), so it rides as its own field rather than going through
    #: `keywords.py`'s numbered catalogue, same "own oracle-text line,
    #: standalone from the spell's actual effect" idiom `free_cast_condition`
    #: uses just above. The raw mana-cost string (e.g. ``"{2}{U}"``,
    #: ``"{1}"``) — `game/binding/core.py`'s `attach_to_object` parses it
    #: into a real `ManaCost` on `obj.strive_cost`; `GameEngine.
    #: effective_cast_cost` adds one copy of it per target *beyond the
    #: first* in the caster's actually-chosen ``targets`` (RULE 601.2c
    #: precedes 601.2f — the total cost is calculated only after targets are
    #: already chosen, unlike `conditional_flash`'s pre-cast timing check).
    strive_cost: Optional[str] = None
    #: RULE 702.88b Rebound marker: "If you cast this spell from your hand,
    #: exile it as it resolves. At the beginning of your next upkeep, you
    #: may cast this card from exile without paying its mana cost."
    #: (Ephemerate) — hand-authored only, no effects of its own, same "scan
    #: every spec, attach to the object" idiom as `additional_cost`. Read by `RulesEngine.cast_spell` (arms ``obj.rebound_
    #: pending`` when cast from hand) and `resolve_top_of_stack` (exiles
    #: instead of routing to the graveyard, then arms the free-cast window
    #: via `GameState.free_cast_instance_ids` — a *standing* until-end-of-
    #: that-upkeep's-turn permission rather than a forced yes/no choice at
    #: the delayed trigger's own resolution, the same simplification
    #: `exile_with_play_permission`'s impulsive-draw window already uses).
    rebound: bool = False
    optional: bool = False  # "you may"
    raw_text: str = ""
    parser: ParserProvenance = field(default_factory=ParserProvenance)

    def validate(self) -> "AbilitySpec":
        """Structurally validate and normalize (clamp) in place; return self.

        Raises `SpecValidationError` on any structural problem (fail-closed).
        Does **not** check whether an effect *type* is registered — that is
        the binder's job, since it needs the `EffectRegistry`.
        """
        if self.ability_kind not in ALLOWED_ABILITY_KINDS:
            raise SpecValidationError(
                f"unknown ability_kind {self.ability_kind!r} "
                f"(expected one of {sorted(ALLOWED_ABILITY_KINDS)})"
            )

        for effect in self.effects:
            if not isinstance(effect, EffectSpec) or not effect.type:
                raise SpecValidationError(f"malformed effect spec: {effect!r}")
            self._clamp_params(effect.params, 0, effect.type)
            if effect.condition is not None:
                self._validate_condition(effect.condition)

        if (
            self.ability_kind in _EFFECT_BEARING_KINDS
            and not self.effects
            and not self.modes
            and not self.additional_cost
            and not self.free_cast_condition
            and not self.alt_cost
            and not self.conditional_flash
            and not self.cast_timing_restriction
            and not self.cast_condition
            and not self.flash_extra_cost
            and not self.strive_cost
            and not self.cast_mana_source_restriction
            and not self.cast_x_color_restriction
        ):
            raise SpecValidationError(
                f"{self.ability_kind!r} ability must carry at least one effect"
            )

        if self.modes is not None:
            self._validate_modes()

        if self.additional_cost is not None:
            self._validate_additional_cost()

        if self.conditional_flash is not None:
            self._validate_conditional_flash()

        if self.cast_timing_restriction is not None:
            self._validate_cast_timing_restriction()

        if self.cast_condition is not None:
            self._validate_cast_condition()

        if self.flash_extra_cost is not None:
            if not isinstance(self.flash_extra_cost, str) or not _STRIVE_COST_RE.fullmatch(self.flash_extra_cost):
                raise SpecValidationError("'flash_extra_cost' must be a mana-symbol run")

        if self.free_cast_condition is not None:
            self._validate_free_cast_condition()

        if self.alt_cost is not None:
            self._validate_alt_cost()

        if self.cast_mana_source_restriction is not None:
            if self.cast_mana_source_restriction not in MANA_SOURCE_KINDS:
                raise SpecValidationError(
                    f"'cast_mana_source_restriction' must be one of {sorted(MANA_SOURCE_KINDS)}, "
                    f"got {self.cast_mana_source_restriction!r}"
                )

        if self.cast_x_color_restriction is not None:
            if self.cast_x_color_restriction not in ("W", "U", "B", "R", "G"):
                raise SpecValidationError(
                    f"'cast_x_color_restriction' must be a WUBRG letter, "
                    f"got {self.cast_x_color_restriction!r}"
                )

        if self.strive_cost is not None:
            self._validate_strive_cost()

        if not isinstance(self.rebound, bool):
            raise SpecValidationError("'rebound' must be a bool")

        violations = self.vocabulary_violations()
        if violations:
            raise SpecValidationError(f"categorical value outside its closed vocabulary: {violations[:3]!r}")

        if self.ability_kind == "triggered":
            if not self.trigger or "event" not in self.trigger:
                raise SpecValidationError("triggered ability needs a trigger with an 'event'")

        if self.keyword is not None:
            if not isinstance(self.keyword, dict) or not self.keyword.get("name"):
                raise SpecValidationError("keyword spec needs a non-empty 'name'")
            self._clamp_params(self.keyword)  # clamp an integer "n" the same way

        return self

    def subtype_violations(self) -> list[tuple[str, Any]]:
        """BUG-92: every subtype-valued param of this ability whose value names no subtype (CR 205.3 vocabulary).

        One check for both fail-closed places: `validate` raises on it, and the coverage gate leaves the clause
        unclaimed (`gate.spec_subtype_violations`), so a card is never `MODELED` through a filter that matches nothing."""
        from .subtype_forms import impossible_subtype_values  # function-scoped: the vocabulary imports this package

        from .subtype_forms import impossible_protection_qualities  # function-scoped, as above

        nodes = [self.effects, self.modes, self.trigger, self.cost, self.target, self.additional_cost, self.keyword]
        # A protection quality is a creature-type word too ("protection from Elves"), so it shares the check.
        return impossible_subtype_values(nodes) + impossible_protection_qualities(nodes, self.keyword)

    def vocabulary_violations(self) -> list[tuple[str, Any]]:
        """ENG-70 (§9 rule 3): `subtype_violations` plus every other categorical param (card types, colors, keywords,
        zones, `$chosen_*` sentinels) whose value is outside its closed vocabulary (`vocabulary.KEY_CHECKS`), plus
        (ENG-71, §9 rule 2) every effect param outside its type's frame (`frame_check.frame_violations`), plus
        (ENG-74 M1, §9 rule 6) every filter or target frame no object can satisfy (`satisfiability.unsatisfiable`).

        The one fail-closed check `validate` raises on and the coverage gate (`gate.spec_subtype_violations`) leaves
        the clause unclaimed for."""
        from .vocabulary import vocabulary_violations  # function-scoped, as `subtype_violations`

        nodes = [self.effects, self.modes, self.trigger, self.cost, self.target, self.additional_cost, self.keyword]
        # ENG-71: a key outside its type's frame, or a value outside the key's domain, fails the same two places.
        frames = [(f"{kind}.{key}", reason) for kind, key, reason in frame_check.frame_violations(nodes)]
        if frame_check.ENFORCE:
            # ENG-72 M3c: a kind slot is a frame, a named kind or a referent word some effect class reads; nothing else.
            from .target_frames import slot_violations  # function-scoped: target_frames sits above spec in the import graph

            frames += slot_violations(nodes)
        # ENG-74 M1 (§9 rule 6): a filter or target frame whose words cannot hold of one object together matches nothing.
        from .satisfiability import unsatisfiable  # function-scoped: it reads the vocabularies and `target_frames`

        impossible = [("unsatisfiable", f"{found.where}: {found.reason}") for found in unsatisfiable(nodes)]
        return self.subtype_violations() + vocabulary_violations(nodes) + frames + impossible

    def _validate_modes(self) -> None:
        """Structural check for a modal ``modes`` block (RULE 700.2).

        ``"activated"`` (MEC-43, Umezawa's Jitte's "Remove a charge
        counter: Choose one — …") is the activated-ability sibling of the
        already-supported spell/triggered kinds — `effect_binder.
        bind_ability`'s activated branch only wires the plain "choose one"
        shape (``modes_choose == 1``, no "or both"/"choose N or more"), but
        the *structural* validation here doesn't need to know that; an
        activated `AbilitySpec` asking for a wider shape than the binder
        supports fails loudly there instead of silently here.
        """
        if self.ability_kind not in ("spell_effect", "triggered", "activated"):
            raise SpecValidationError(
                "'modes' is only supported on spell_effect/triggered/activated abilities"
            )
        if not isinstance(self.modes, dict):
            raise SpecValidationError("'modes' must be a dict")
        options = self.modes.get("options")
        if not isinstance(options, list) or len(options) < 2:
            raise SpecValidationError("'modes' needs at least two options")
        for option in options:
            if not isinstance(option, list) or not option:
                raise SpecValidationError("each mode needs at least one effect")
            for effect in option:
                if not isinstance(effect, EffectSpec) or not effect.type:
                    raise SpecValidationError(f"malformed effect spec in mode: {effect!r}")
                self._clamp_params(effect.params, 0, effect.type)
        descriptions = self.modes.get("descriptions")
        if descriptions is not None and (
            not isinstance(descriptions, list) or len(descriptions) != len(options)
        ):
            raise SpecValidationError("'modes' descriptions must match its options 1:1")
        choose = self.modes.get("choose", 1)
        if isinstance(choose, bool) or not isinstance(choose, int) or not 1 <= choose <= len(options):
            raise SpecValidationError(
                f"'modes' choose count must be an int in [1, {len(options)}]"
            )
        if self.modes.get("or_both") and self.modes.get("at_least"):
            raise SpecValidationError("'modes' or_both and at_least are mutually exclusive")
        override = self.modes.get("override")
        if override is not None:
            condition = override.get("condition") if isinstance(override, dict) else None
            allowed_conditions = {
                "kicked", "additional_cost_paid", "teamwork_paid", "controls_subtype_as_cast",
                "controls_commander_as_cast", "card_types_in_graveyard_at_least",
                "life_total_exactly", "descended_this_turn", "hand_empty", "controls_card_types_as_cast",
            }
            if (
                not isinstance(override, dict)
                or not isinstance(condition, dict)
                or condition.get("kind") not in allowed_conditions
                or not isinstance(override.get("choose"), int)
                or not isinstance(override.get("at_least", False), bool)
                or not 1 <= override["choose"] <= len(options)
            ):
                raise SpecValidationError("malformed modal override")
        budget = self.modes.get("mode_budget")
        if budget is not None:
            # RULE 700.2i: a pawprint budget replaces the mode count; it needs a {P} count per mode, and the
            # same-mode-repeats instruction (RULE 700.2d) comes with the printed header.
            pawprints = self.modes.get("mode_pawprints")
            if (
                isinstance(budget, bool) or not isinstance(budget, int) or budget < 1
                or not isinstance(pawprints, list) or len(pawprints) != len(options)
                or any(isinstance(p, bool) or not isinstance(p, int) or not 1 <= p <= budget for p in pawprints)
                or self.modes.get("or_both") or self.modes.get("at_least") or choose != 1
            ):
                raise SpecValidationError("malformed 'modes' pawprint budget")
        elif self.modes.get("repeatable") and (
            self.modes.get("or_both") or self.modes.get("at_least") or choose < 2
        ):
            raise SpecValidationError(
                "'modes' repeatable requires a fixed 'choose N' block where N >= 2"
            )
        if self.modes.get("optional") and (
            self.modes.get("or_both") or self.modes.get("at_least") or choose != 1
        ):
            raise SpecValidationError(
                "'modes' optional (RULE 700.2's 'choose up to one') requires a plain choose-one block"
            )
        if self.modes.get("random") and (
            self.modes.get("or_both") or self.modes.get("at_least") or self.modes.get("optional") or choose != 1
        ):
            raise SpecValidationError("'modes' random ('choose one at random') requires a plain choose-one block")
        entwine = self.modes.get("entwine")
        if entwine is not None:
            # RULE 702.42a: Entwine is an *additional* cost that upgrades the
            # header from "choose one" to "choose all" — so it only makes
            # sense on a plain "Choose one —" block, never alongside the
            # free-of-charge `or_both` (RULE 700.2e) or a variable
            # `at_least` count.
            if not isinstance(entwine, str) or not entwine.strip():
                raise SpecValidationError("'modes' entwine must be a mana-cost string")
            if self.modes.get("or_both") or self.modes.get("at_least") or choose != 1:
                raise SpecValidationError(
                    "'modes' entwine requires a plain 'choose one' block"
                )
        mode_costs = self.modes.get("mode_costs")
        if mode_costs is not None:
            # RULE 702.172a Spree: unlike Entwine (one shared upgrade cost),
            # every mode carries its *own* additional cost — so this is only
            # meaningful on the "choose one or more" shape (`at_least`, not
            # `or_both`/a fixed `choose`), one entry per option.
            if not isinstance(mode_costs, list) or len(mode_costs) != len(options):
                raise SpecValidationError("'modes' mode_costs must match its options 1:1")
            for cost in mode_costs:
                if not isinstance(cost, str) or not cost.strip():
                    raise SpecValidationError("'modes' mode_costs entries must be mana-cost strings")
            # RULE 702.183 Tiered: the same per-mode price on a plain "choose one" block (``tiered``).
            tiered = bool(self.modes.get("tiered")) and not self.modes.get("at_least")
            if tiered:
                if choose != 1 or self.modes.get("or_both"):
                    raise SpecValidationError("'modes' tiered requires a plain 'choose one' block")
            elif not self.modes.get("at_least") or choose != 1:
                raise SpecValidationError(
                    "'modes' mode_costs (Spree) requires a 'choose one or more' block"
                )

    def _validate_additional_cost(self) -> None:
        """Structural check for an ``additional_cost`` clause (RULE 601.2b/604.3)."""
        if self.ability_kind != "spell_effect":
            raise SpecValidationError(
                "'additional_cost' is only supported on spell_effect abilities"
            )
        cost = self.additional_cost
        if not isinstance(cost, dict) or not cost:
            raise SpecValidationError("'additional_cost' must be a non-empty dict")
        if len(cost) > 1:
            # PAR-339 / RULE 601.2b: "discard a card and sacrifice a creature" -- every part is paid. Only the plain
            # single-object components combine; the either/or and alternative shapes stay single-key.
            if not set(cost) <= ADDITIONAL_COST_CONJUNCT_KEYS:
                raise SpecValidationError("'additional_cost' lists more than one cost that cannot be combined")
            for part_key, part_value in cost.items():
                self._validate_additional_cost_part(part_key, part_value)
            return
        key, value = next(iter(cost.items()))
        self._validate_additional_cost_part(key, value)

    def _validate_additional_cost_part(self, key: str, value: Any) -> None:
        """One cost component of an ``additional_cost`` (the single key of a plain dict, or one part of a combined one)."""
        if key == "discard" and isinstance(value, dict):
            # PAR-339: {"count", "filter"?, "random"?} -- "discard X creature cards", "discard a red or green card".
            if "count" not in value or not set(value) <= {"count", "random", "filter"}:
                raise SpecValidationError("invalid discard cost")
            count = value["count"]
            if count != "x" and (isinstance(count, bool) or not isinstance(count, int) or count < 1):
                raise SpecValidationError("invalid discard count")
            if "random" in value and value["random"] is not True:
                raise SpecValidationError("invalid random discard cost")
            if "filter" in value and (not isinstance(value["filter"], str) or not value["filter"]):
                raise SpecValidationError("invalid discard filter")
            return
        if key in ("exile_creature", "put_opponent_exile_to_graveyard", "choose_creature_type"):
            if value is not True:
                raise SpecValidationError(f"'additional_cost' {key} must be True")
            return
        if key == "sacrifice_all":
            if value != "permanent":
                raise SpecValidationError("'additional_cost' sacrifice_all must be 'permanent'")
            return
        if key == "sacrifice_filter":
            # PAR-339 / RULE 601.2b: "sacrifice a creature that dealt damage this turn" -- an `object_filter` of a main
            # type plus the damage-dealer state.
            if (not isinstance(value, dict) or not value or not set(value) <= {"card_type", "dealt_damage_this_turn"}
                    or value.get("card_type", "creature") not in PERMANENT_COST_TYPE_WORDS
                    or value.get("dealt_damage_this_turn", "any") != "any"):
                raise SpecValidationError("'additional_cost' sacrifice_filter must be {card_type, dealt_damage_this_turn?}")
            return
        if key == "blight_required":
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise SpecValidationError("'additional_cost' blight_required must be a positive int")
            return
        if key == "tap_others":
            if (not isinstance(value, (list, tuple)) or len(value) != 2
                    or isinstance(value[0], bool) or not isinstance(value[0], int) or (value[0] < 1 and value[0] != -2)
                    or not isinstance(value[1], str) or not value[1]):
                # -2 is `sacrifice_clause.COUNT_ANY`: "tap any number of untapped creatures you control" (PAR-339).
                raise SpecValidationError("'additional_cost' tap_others must be [positive int or -2, non-empty str]")
        elif key == "exile_from_hand":
            # PAR-339 / RULE 601.2b: "exile any number of black cards from your hand" -- {count: "any", filter?}.
            if (not isinstance(value, dict) or not set(value) <= {"count", "filter"} or value.get("count") != "any"
                    or ("filter" in value and (not isinstance(value["filter"], str) or not value["filter"]))):
                raise SpecValidationError("'additional_cost' exile_from_hand must be {count: 'any', filter?}")
        elif key == "remove_counters":
            # PAR-339 / RULE 601.2b, 122.1: "remove any number of +1/+1 counters from among creatures you control".
            if (not isinstance(value, dict) or set(value) != {"kind", "count", "from"} or value["count"] != "any"
                    or not all(isinstance(value[k], str) and value[k] for k in ("kind", "from"))
                    or not additional_cost_sacrifice_word_ok(value["from"])):
                raise SpecValidationError("'additional_cost' remove_counters must be {kind, count: 'any', from}")
        elif key == "sacrifice":
            if not additional_cost_sacrifice_word_ok(value):
                raise SpecValidationError(
                    f"unsupported additional_cost sacrifice type {value!r}"
                )
        elif key == "reveal_from_hand":
            if value not in ("creature", "colorless creature"):
                raise SpecValidationError("unsupported reveal-from-hand quality")
        elif key == "return_pick":
            # PAR-225: "return a <type> you control to its owner's hand" -- one controlled permanent of a main type.
            counted = isinstance(value, (list, tuple)) and len(value) == 2
            if counted:
                count, kind = value
                if count != "x" or kind != "swamp":
                    raise SpecValidationError("counted return_pick must be ['x', 'swamp']")
            elif value not in _ADDITIONAL_COST_RETURN_TYPES:
                raise SpecValidationError(f"unsupported additional_cost return_pick type {value!r}")
        elif key == "sacrifice_fraction":
            if (not isinstance(value, dict) or set(value) != {"divisor", "round_up", "what"}
                    or value["divisor"] != 2 or not isinstance(value["round_up"], bool) or value["what"] != "land"):
                raise SpecValidationError("invalid fractional sacrifice cost")
        elif key == "sacrifice_count":
            if (not isinstance(value, (list, tuple)) or len(value) != 2
                    or isinstance(value[0], bool) or not isinstance(value[0], int)
                    or value[0] < -2 or not additional_cost_sacrifice_word_ok(value[1], allow_subtype=True)):
                raise SpecValidationError("sacrifice_count must contain a count and supported permanent type")
        elif key == "sacrifice_mana_value_x":
            # MEC-169 (Nahiri's Sacrifice): "sacrifice <permanent> with mana value X" -- X is announced with the cast and
            # the sacrificed permanent must have exactly that mana value (RULE 601.2b / 107.3).
            if not additional_cost_sacrifice_word_ok(value):
                raise SpecValidationError(f"unsupported additional_cost sacrifice_mana_value_x type {value!r}")
        elif key == "or_mana":
            # "<cost> or pay {N}" — one single-key additional cost plus the mana alternative (RULE 601.2b).
            if not isinstance(value, dict) or set(value) != {"cost", "mana"}:
                raise SpecValidationError("'additional_cost' or_mana must name cost and mana")
            if not isinstance(value["mana"], str) or not value["mana"].startswith("{"):
                raise SpecValidationError("'additional_cost' or_mana mana must be a mana cost")
            inner = value["cost"]
            if not isinstance(inner, dict) or len(inner) != 1 or next(iter(inner)) not in _OR_MANA_COST_KEYS:
                raise SpecValidationError("'additional_cost' or_mana cost must be one of " + ", ".join(sorted(_OR_MANA_COST_KEYS)))
            if "sacrifice" in inner and not additional_cost_sacrifice_word_ok(inner["sacrifice"]):
                raise SpecValidationError("unsupported or_mana sacrifice type")
        elif key == "alternatives":
            # RULE 601.2b: a mandatory three-way nonmana cost announcement.
            if not isinstance(value, list) or len(value) < 2:
                raise SpecValidationError("additional_cost alternatives must list at least two branches")
            for branch in value:
                if not isinstance(branch, dict) or len(branch) != 1:
                    raise SpecValidationError("additional_cost alternative must be a single cost")
                branch_key, branch_value = next(iter(branch.items()))
                if branch_key == "sacrifice":
                    if branch_value not in _ADDITIONAL_COST_SACRIFICE_TYPES:
                        raise SpecValidationError("unsupported alternative sacrifice type")
                elif branch_key in {"discard", "pay_life"}:
                    if type(branch_value) is not int or branch_value <= 0:
                        raise SpecValidationError("alternative cost amount must be positive")
                else:
                    raise SpecValidationError("unsupported additional_cost alternative")
        elif key == "either":
            # "<cost A> or <cost B>" with no mana half (RULE 601.2b) — two single-key branches from the or_mana vocabulary.
            if not isinstance(value, list) or len(value) != 2:
                raise SpecValidationError("'additional_cost' either must list exactly two branches")
            for branch in value:
                if not isinstance(branch, dict) or len(branch) != 1 or next(iter(branch)) not in _OR_MANA_COST_KEYS:
                    raise SpecValidationError("'additional_cost' either branch must be one of " + ", ".join(sorted(_OR_MANA_COST_KEYS)))
                if "sacrifice" in branch and not additional_cost_sacrifice_word_ok(branch["sacrifice"]):
                    raise SpecValidationError("unsupported either sacrifice type")
        elif key == "sacrifice_or_mana":
            if not isinstance(value, dict) or set(value) != {"sacrifice", "mana"}:
                raise SpecValidationError("'additional_cost' sacrifice_or_mana must name sacrifice and mana")
            if not additional_cost_sacrifice_word_ok(value["sacrifice"]):
                raise SpecValidationError("unsupported sacrifice_or_mana sacrifice type")
            if not isinstance(value["mana"], str) or not value["mana"].startswith("{"):
                raise SpecValidationError("'additional_cost' sacrifice_or_mana mana must be a mana cost")
        elif key == "discard":
            valid_int = isinstance(value, int) and not isinstance(value, bool) and value > 0
            if value not in ("x", "hand") and not valid_int:
                raise SpecValidationError("'additional_cost' discard count must be a positive int or 'x'")
        elif key == "pay_land_drops":
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise SpecValidationError("pay_land_drops must be a positive integer")
        elif key == "pay_life":
            valid_int = isinstance(value, int) and not isinstance(value, bool) and value > 0
            if value != "x" and not valid_int:
                raise SpecValidationError(
                    "'additional_cost' pay_life must be a positive int or 'x'"
                )
        elif key == "exile_from_graveyard":
            # RULE 601.2b (PAR-41): "exile N [<type>] cards from your
            # graveyard." — value is ``{"count": <positive int>, "type":
            # <word>?}``.
            if not isinstance(value, dict):
                raise SpecValidationError(
                    "'additional_cost' exile_from_graveyard must be a {count, type?} dict"
                )
            cnt = value.get("count")
            valid_int = isinstance(cnt, int) and not isinstance(cnt, bool) and cnt > 0
            if cnt != "x" and not valid_int:
                raise SpecValidationError(
                    "'additional_cost' exile_from_graveyard count must be a positive int or 'x'"
                )
            gy_type = value.get("type")
            if gy_type is not None and (not isinstance(gy_type, str) or not gy_type.strip()):
                raise SpecValidationError(
                    "'additional_cost' exile_from_graveyard type must be a non-empty word"
                )
        elif key == "behold":
            # RULE 701.4a (PAR-29): "behold a `<type>` or pay {N}." — the
            # value is the type word to reveal. The "or pay {N}" alternative
            # is a documented simplification, not represented here (same as
            # `_ADDITIONAL_COST_PAY_LIFE_OR_MANA_RE`).
            if not isinstance(value, str) or not value.strip():
                raise SpecValidationError("'additional_cost' behold must be a non-empty type word")
        elif key == "behold_exile":
            # RULE 701.4a (PAR-30 — the Lorwyn "Champion" cycle reflavoured):
            # "behold a `<type>` and exile it." — a *mandatory* additional
            # cost (no "or pay {N}" alternative), value is the type word.
            # The exiled card is returned by the card's own
            # `LEAVES_BATTLEFIELD` `return_linked_exile` trigger.
            if not isinstance(value, str) or not value.strip():
                raise SpecValidationError(
                    "'additional_cost' behold_exile must be a non-empty type word"
                )
        elif key == "behold_two_shared_type":
            # RULE 701.4a (PAR-30 — Celestial Reunion): "you may choose a
            # creature type and behold two creatures of that type." A bool;
            # always the optional (`additional_cost_optional`) shape.
            if value is not True:
                raise SpecValidationError(
                    "'additional_cost' behold_two_shared_type must be True"
                )
        elif key == "blight":
            # RULE 701.68 (PAR-29): "blight N or pay {M}." — N -1/-1 counters
            # on a creature you control. Same "or pay {M}" documented
            # simplification as `behold`.
            valid = isinstance(value, int) and not isinstance(value, bool) and value > 0
            if not valid:
                raise SpecValidationError("'additional_cost' blight must be a positive int")
        elif key == "waterbend":
            # ENG-32 (RULE 701.67): "as an additional cost to cast this
            # spell, waterbend {N}." — a {N} generic mana cost paid inside
            # the additional cost. The Convoke-style helper ("tap your
            # artifacts and creatures to help") is a documented
            # simplification, dropped. ``"x"`` for "waterbend {X}".
            valid_int = isinstance(value, int) and not isinstance(value, bool) and value > 0
            if value != "x" and not valid_int:
                raise SpecValidationError("'additional_cost' waterbend must be a positive int or 'x'")
        elif key == "forage":
            # RULE 701.61 (PAR-29): "forage [or pay {M}]." — same "or pay
            # {M}" documented drop as `behold`/`blight`. A bare bool.
            if value is not True:
                raise SpecValidationError("'additional_cost' forage must be True")
        elif key == "collect_evidence":
            valid = isinstance(value, int) and not isinstance(value, bool) and value > 0
            if not valid:
                raise SpecValidationError("'additional_cost' collect_evidence must be a positive int")
        else:
            raise SpecValidationError(f"unknown additional_cost kind {key!r}")

    def _validate_conditional_flash(self) -> None:
        """Structural check for a ``conditional_flash`` clause."""
        cond = self.conditional_flash
        if not isinstance(cond, dict) or len(cond) != 1:
            raise SpecValidationError("'conditional_flash' must be a single-key dict")
        key, value = next(iter(cond.items()))
        if key not in ALLOWED_CAST_CONDITION_KEYS:
            raise SpecValidationError(f"unknown conditional_flash key {key!r}")
        if key == "entered_this_turn" and not isinstance(value, bool):
            raise SpecValidationError("'entered_this_turn' condition must be a bool")
        if key == "targets_a_commander" and not isinstance(value, bool):
            raise SpecValidationError("'targets_a_commander' condition must be a bool")
        if key == "targets_a_permanent_you_control" and not isinstance(value, bool):
            raise SpecValidationError("'targets_a_permanent_you_control' condition must be a bool")
        if key == "unconditional" and not isinstance(value, bool):
            raise SpecValidationError("'unconditional' condition must be a bool")
        if key == "active_if":
            if not isinstance(value, dict) or "kind" not in value:
                raise SpecValidationError("'active_if' condition must be a structured condition dict")
            AbilitySpec._validate_structured_condition(value)
        if key == "controller_beholds_subtype" and (
            not isinstance(value, str) or not value.strip()
        ):
            raise SpecValidationError(
                "'controller_beholds_subtype' condition must be a non-empty string"
            )

    def _validate_cast_timing_restriction(self) -> None:
        """Validate PAR-35's deliberately closed combat-window restriction."""
        restriction = self.cast_timing_restriction
        if not isinstance(restriction, dict):
            raise SpecValidationError("unknown cast_timing_restriction")
        if restriction == {"step": "declare_attackers", "controller_attacked": True}:
            return
        if restriction == {"before_blockers": True, "first_combat": True}:
            return
        base = dict(restriction)
        for key in ("your_turn", "opponents_turn"):
            if key in base and base.pop(key) is not True:
                raise SpecValidationError("unknown cast_timing_restriction")
        if restriction.get("your_turn") and restriction.get("opponents_turn"):
            raise SpecValidationError("contradictory cast_timing_restriction")
        # PAR-290: "Cast this spell only during your turn / an opponent's turn / your end step / an opponent's upkeep /
        # the declare attackers step." -- a bare whose-turn bound, or one named step (`game/phases.py`).
        if base == {} and (restriction.get("your_turn") or restriction.get("opponents_turn")):
            return
        if set(base) == {"step"} and base["step"] in CAST_TIMING_STEPS:
            return
        if base not in (
            {"phase": "combat"}, {"step": "declare_blockers"},
            {"phase": "combat", "before_blockers": True},
            {"phase": "combat", "after_blockers": True},
        ):
            raise SpecValidationError("unknown cast_timing_restriction")

    def _validate_strive_cost(self) -> None:
        """Structural check for a ``strive_cost`` clause: a non-empty run of
        brace-delimited mana/generic symbols (``"{2}{U}"``, ``"{1}"``) — the
        same shape `game/costs.py`/`ManaCost.parse` expect, checked here only
        for well-formedness (no `game/` import at this layer's boundary)."""
        cost = self.strive_cost
        if not isinstance(cost, str) or not _STRIVE_COST_RE.fullmatch(cost.strip()):
            raise SpecValidationError(f"'strive_cost' must be a run of mana symbols, got {cost!r}")

    def _validate_free_cast_condition(self) -> None:
        """Structural check for a ``free_cast_condition`` clause."""
        cond = self.free_cast_condition
        if not isinstance(cond, dict) or len(cond) != 1:
            raise SpecValidationError("'free_cast_condition' must be a single-key dict")
        key, value = next(iter(cond.items()))
        if key not in ALLOWED_FREE_CAST_CONDITION_KEYS:
            raise SpecValidationError(f"unknown free_cast_condition key {key!r}")
        if key == "control_commander" and not isinstance(value, bool):
            raise SpecValidationError("'control_commander' condition must be a bool")
        if key in (
            "not_your_turn", "your_turn", "opponent_controls_forest_and_you_control_island",
            "you_attacked_this_turn", "control_legendary_creature_or_planeswalker",
        ) and not isinstance(value, bool):
            raise SpecValidationError(f"{key!r} condition must be a bool")
        if key == "opponent_spells_cast_this_turn_at_least" and (
            isinstance(value, bool) or not isinstance(value, int) or value < 1
        ):
            raise SpecValidationError(
                "'opponent_spells_cast_this_turn_at_least' condition must be a positive int"
            )
        if key == "creature_attacking_you_and_control_land_types" and (
            not isinstance(value, dict) or set(value) - {"land_types", "grants_flash"}
            or not isinstance(value.get("land_types"), list) or not value["land_types"]
            or not all(isinstance(t, str) and t for t in value["land_types"])
            or not isinstance(value.get("grants_flash", False), bool)
        ):
            raise SpecValidationError(
                "'creature_attacking_you_and_control_land_types' must be {'land_types': [str, ...], 'grants_flash': bool}"
            )
        if key == "control_land_type" and (not isinstance(value, str) or not value):
            raise SpecValidationError("'control_land_type' condition must be a non-empty str")
        if key == "another_spell_cast_this_turn" and (
            not isinstance(value, dict)
            or set(value) not in ({"color"}, {"spell_type"})
            or not isinstance(next(iter(value.values())), str)
        ):
            raise SpecValidationError("'another_spell_cast_this_turn' must name one color or spell_type")

    def _validate_cast_condition(self) -> None:
        """Structural check for a mandatory spell-casting condition."""
        if isinstance(self.cast_condition, dict) and "kind" in self.cast_condition:
            # PAR-290: "Cast this spell only if you control two or more Vampires." -- a shared-vocabulary condition.
            AbilitySpec._validate_structured_condition(self.cast_condition)
            return
        original = self.free_cast_condition
        try:
            self.free_cast_condition = self.cast_condition
            self._validate_free_cast_condition()
        except SpecValidationError as exc:
            raise SpecValidationError(str(exc).replace("free_cast_condition", "cast_condition")) from exc
        finally:
            self.free_cast_condition = original

    def _validate_alt_cost(self) -> None:
        """Structural check for an ``alt_cost`` clause (RULE 118.9)."""
        cost = self.alt_cost
        if not isinstance(cost, dict) or not cost:
            raise SpecValidationError("'alt_cost' must be a non-empty dict")
        for key in cost:
            if key not in ALLOWED_ALT_COST_KEYS:
                raise SpecValidationError(f"unknown alt_cost key {key!r}")
        pay_life = cost.get("pay_life")
        if pay_life is not None and (isinstance(pay_life, bool) or not isinstance(pay_life, int) or pay_life < 1):
            raise SpecValidationError("'alt_cost' pay_life must be a positive int")
        return_to_hand = cost.get("return_to_hand")
        if return_to_hand is not None and (not isinstance(return_to_hand, str) or not return_to_hand):
            raise SpecValidationError("'alt_cost' return_to_hand must be a non-empty str")
        color = cost.get("exile_hand_card_color")
        if color is not None and color not in ("W", "U", "B", "R", "G"):
            raise SpecValidationError(f"'alt_cost' exile_hand_card_color must be a WUBRG letter, got {color!r}")
        mana = cost.get("mana")
        if mana is not None and (not isinstance(mana, str) or not mana):
            raise SpecValidationError("'alt_cost' mana must be a non-empty str")
        sacrifice = cost.get("sacrifice")
        if sacrifice is not None and (not isinstance(sacrifice, str) or not sacrifice):
            raise SpecValidationError("'alt_cost' sacrifice must be a non-empty str")
        for count_key in ("sacrifice_count", "return_to_hand_count", "tap_others"):
            pair = cost.get(count_key)
            if pair is not None:
                if (
                    not isinstance(pair, (list, tuple)) or len(pair) != 2
                    or isinstance(pair[0], bool) or not isinstance(pair[0], int) or pair[0] < 1
                    or not isinstance(pair[1], str) or not pair[1]
                ):
                    raise SpecValidationError(f"'alt_cost' {count_key} must be [positive int, non-empty str]")
        sac_filter = cost.get("sacrifice_filter")
        if sac_filter is not None and (not isinstance(sac_filter, dict) or not sac_filter):
            raise SpecValidationError("'alt_cost' sacrifice_filter must be a non-empty dict")
        exile_color_count = cost.get("exile_hand_card_color_count")
        if exile_color_count is not None:
            if (
                not isinstance(exile_color_count, (list, tuple)) or len(exile_color_count) != 2
                or isinstance(exile_color_count[0], bool) or not isinstance(exile_color_count[0], int)
                or exile_color_count[0] < 1
                or exile_color_count[1] not in ("W", "U", "B", "R", "G")
            ):
                raise SpecValidationError(
                    "'alt_cost' exile_hand_card_color_count must be [positive int, WUBRG letter]"
                )
        gain = cost.get("others_gain_life")
        if gain is not None and not (
            isinstance(gain, (list, tuple)) and len(gain) == 2 and gain[0] in ("opponent", "each_other")
            and isinstance(gain[1], int) and not isinstance(gain[1], bool) and gain[1] >= 1
        ):
            raise SpecValidationError("'alt_cost' others_gain_life must be [opponent|each_other, positive int]")
        discard_land_type = cost.get("discard_land_type")
        if discard_land_type is not None and (not isinstance(discard_land_type, str) or not discard_land_type):
            raise SpecValidationError("'alt_cost' discard_land_type must be a non-empty str")
        mana_source_kind = cost.get("mana_source_kind")
        if mana_source_kind is not None:
            if mana_source_kind not in MANA_SOURCE_KINDS:
                raise SpecValidationError(
                    f"'alt_cost' mana_source_kind must be one of {sorted(MANA_SOURCE_KINDS)}, "
                    f"got {mana_source_kind!r}"
                )
            if "mana" not in cost:
                raise SpecValidationError("'alt_cost' mana_source_kind requires a 'mana' key to scope")
        if not any(
            k in cost for k in (
                "pay_life", "return_to_hand", "exile_hand_card_color", "mana", "sacrifice",
                "sacrifice_count", "sacrifice_filter", "return_to_hand_count", "tap_others",
                "exile_hand_card_color_count", "discard_land_type", "others_gain_life",
            )
        ):
            raise SpecValidationError("'alt_cost' must carry at least one real payment component")
        condition = cost.get("condition")
        if isinstance(condition, dict) and "kind" in condition:
            # PAR-283: a shared-vocabulary condition (`game/static_conditions.py`), checked structurally here and by
            # ``kind`` at cast time; an unknown kind fails closed there. The closed single-key forms stay below.
            AbilitySpec._validate_structured_condition(condition)
            condition = None
        if condition is not None:
            if not isinstance(condition, dict) or len(condition) != 1:
                raise SpecValidationError("'alt_cost' condition must be a single-key dict")
            ckey, cvalue = next(iter(condition.items()))
            if ckey not in ALLOWED_FREE_CAST_CONDITION_KEYS:
                raise SpecValidationError(f"unknown alt_cost condition key {ckey!r}")
            if ckey == "control_land_type":
                if not isinstance(cvalue, str) or not cvalue:
                    raise SpecValidationError("'control_land_type' alt_cost condition must be a non-empty str")
            elif ckey in ("opponent_spells_cast_this_turn_at_least", "creatures_attacking_at_least"):
                # PAR-19: an int-threshold condition, same shape
                # `_validate_free_cast_condition` already accepts for these
                # two keys on the sibling `free_cast_condition` field — this
                # branch previously only special-cased ``control_land_type``,
                # so an alt_cost using either of these (a real, valid shape)
                # would have been silently rejected as "must be a bool".
                if isinstance(cvalue, bool) or not isinstance(cvalue, int) or cvalue < 1:
                    raise SpecValidationError(f"{ckey!r} alt_cost condition must be a positive int")
            elif not isinstance(cvalue, bool):
                raise SpecValidationError(f"{ckey!r} alt_cost condition must be a bool")

    @staticmethod
    def _validate_condition(condition: dict[str, Any]) -> None:
        """Structural check for an `EffectSpec.condition` (RULE 702.33b's
        kicked-gate, and the target-based ``"target_is_controller"`` gate).

        Two spellings are legal (ENG-36). The **flat** one below is what
        every shipped spec uses and is whitelisted key by key, unchanged.
        The **structured** one — ``{"kind": …, "of": …, "min": …}``, the
        vocabulary `game/effect_conditions.py` evaluates — is checked
        structurally here and gated on its ``kind`` at evaluation time, the
        same division a static's ``active_if`` has always had: the parser
        can't name the engine's condition vocabulary without importing
        `game/` across the docs/09 boundary, and an unrecognized ``kind``
        already fails closed (the gated effect simply never applies).
        `tests/test_effect_conditions.py` pins the two sides together so a
        kind this package emits can't drift out of that vocabulary
        unnoticed.
        """
        if not isinstance(condition, dict) or not condition:
            raise SpecValidationError(f"malformed effect condition: {condition!r}")
        if "kind" in condition:
            AbilitySpec._validate_structured_condition(condition)
            return
        for key, value in condition.items():
            if key not in _ALLOWED_CONDITION_KEYS:
                raise SpecValidationError(f"unknown effect condition key {key!r}")
            if key == "kicked" and not isinstance(value, bool):
                raise SpecValidationError("'kicked' condition must be a bool")
            if key == "target_is_controller" and not isinstance(value, bool):
                raise SpecValidationError("'target_is_controller' condition must be a bool")
            if key == "clash_won" and not isinstance(value, bool):
                raise SpecValidationError("'clash_won' condition must be a bool")
            if key == "additional_cost_paid" and not isinstance(value, bool):
                raise SpecValidationError("'additional_cost_paid' condition must be a bool")
            if key == "previous_target_is_suspected" and not isinstance(value, bool):
                raise SpecValidationError(
                    "'previous_target_is_suspected' condition must be a bool"
                )
            if key == "kicked_at_least":
                if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                    raise SpecValidationError("'kicked_at_least' condition must be a positive int")
            if key == "source_has_subtype" and (not isinstance(value, str) or not value.strip()):
                raise SpecValidationError("'source_has_subtype' condition must be a non-empty string")
            if key == "controls_creature_power_at_least":
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise SpecValidationError(
                        "'controls_creature_power_at_least' condition must be a non-negative int"
                    )
            if key == "count_selector_at_least":
                if (
                    not isinstance(value, dict)
                    or set(value) != {"selector", "count"}
                    or not isinstance(value["selector"], str)
                    or not value["selector"].strip()
                    or isinstance(value["count"], bool)
                    or not isinstance(value["count"], int)
                    or value["count"] < 0
                ):
                    raise SpecValidationError(
                        "'count_selector_at_least' must be {'selector': <non-empty str>, 'count': <non-negative int>}"
                    )

    @staticmethod
    def _validate_structured_condition(condition: dict[str, Any], _depth: int = 0) -> None:
        """Shape-check a ``{"kind": …}`` condition — see `_validate_condition`.

        Reuses `MAX_SPEC_DEPTH` for the combinator recursion for the same
        reason `_clamp_nested` does: a self-referential structure must not be
        able to make validation itself the denial of service.
        """
        if _depth > AbilitySpec.MAX_SPEC_DEPTH:
            raise SpecValidationError("effect condition nested too deeply")
        kind = condition.get("kind")
        if not isinstance(kind, str) or not kind.strip():
            raise SpecValidationError(f"structured condition needs a 'kind': {condition!r}")
        for key, value in condition.items():
            if key == "kind":
                continue
            if key in ("conditions", "condition"):
                nested = value if key == "conditions" else [value]
                if not isinstance(nested, list) or not nested:
                    raise SpecValidationError(f"malformed {key!r} in condition {condition!r}")
                for sub in nested:
                    if not isinstance(sub, dict):
                        raise SpecValidationError(f"malformed {key!r} in condition {condition!r}")
                    AbilitySpec._validate_structured_condition(sub, _depth + 1)
                continue
            if key == "trigger":
                # ENG-47 `event_this_turn`: a trigger-shaped dict evaluated by the
                # binder over the turn's event log. Shape and depth only — the key
                # vocabulary is `game/binding/core.py`'s, which this package cannot import.
                if not isinstance(value, dict):
                    raise SpecValidationError("'trigger' in an effect condition must be a dict")
                AbilitySpec._validate_trigger_shape(value)
                continue
            if key in ("left", "right"):
                # ENG-37 B5 `amount_compare` — an `effect_amounts` measurement
                # spec, not a condition field. Same posture as ``condition``:
                # the shape is checked here, the ``kind`` vocabulary lives in
                # `game/effect_amounts.py` (which this package must not import).
                if not isinstance(value, dict):
                    raise SpecValidationError(f"{key!r} in an effect condition must be a dict")
                AbilitySpec._validate_amount_spec(value, _depth + 1)
                continue
            expected = _STRUCTURED_CONDITION_FIELDS.get(key)
            if expected is None:
                raise SpecValidationError(f"unknown effect condition field {key!r}")
            # ``bool`` is an ``int`` subclass; a flag where a count belongs is
            # a spelling mistake, not a zero/one.
            if key in ("min", "max") and value == "x":
                continue  # the spell's announced X, bound at resolution (`effect_conditions._evaluate`)
            if expected is int and (isinstance(value, bool) or not isinstance(value, int)):
                raise SpecValidationError(f"{key!r} in an effect condition must be an int")
            if expected is not int and not isinstance(value, expected):
                raise SpecValidationError(
                    f"{key!r} in an effect condition must be a {AbilitySpec._type_label(expected)}"
                )
            if key == "selector" and isinstance(value, dict):
                AbilitySpec._validate_selector(value)
            if key == "cost" and not re.fullmatch(r"(?:\{[^}]+\})+", value):
                raise SpecValidationError(f"'cost' in an effect condition must be mana symbols, got {value!r}")

    @staticmethod
    def _type_label(expected: Any) -> str:
        if isinstance(expected, tuple):
            return " or ".join(t.__name__ for t in expected)
        return expected.__name__

    @staticmethod
    def _validate_trigger_shape(trigger: dict[str, Any], _depth: int = 0) -> None:
        """A trigger-shaped dict inside a condition: an ``event`` (a name or a list of
        names) plus plain JSON values, nested no deeper than `MAX_SPEC_DEPTH`; ints are
        clamped like any magnitude."""
        if _depth > AbilitySpec.MAX_SPEC_DEPTH:
            raise SpecValidationError("trigger dict nested too deeply")
        if _depth == 0:
            event = trigger.get("event")
            names = event if isinstance(event, list) else [event]
            if not names or not all(isinstance(n, str) and n for n in names):
                raise SpecValidationError(f"a trigger dict needs an 'event' name: {trigger!r}")

        def check(value: Any, depth: int) -> Any:
            if depth > AbilitySpec.MAX_SPEC_DEPTH:
                raise SpecValidationError("trigger dict nested too deeply")
            if isinstance(value, bool) or value is None or isinstance(value, str):
                return value
            if isinstance(value, int):
                return max(-MAX_EFFECT_MAGNITUDE, min(value, MAX_EFFECT_MAGNITUDE))
            if isinstance(value, list):
                return [check(v, depth + 1) for v in value]
            if isinstance(value, dict):
                for k in value:
                    if not isinstance(k, str):
                        raise SpecValidationError(f"trigger dict key must be a str: {k!r}")
                return {k: check(v, depth + 1) for k, v in value.items()}
            raise SpecValidationError(f"bad value in a trigger dict: {value!r}")

        for key in list(trigger):
            trigger[key] = check(trigger[key], _depth + 1)

    @staticmethod
    def _validate_player_selector(selector: dict[str, Any], _depth: int) -> None:
        """Shape-check a ``{"players", "where"}`` player-count selector and clamp its threshold (PAR-284)."""
        where = selector.get("where")
        if set(selector) != {"players", "where"} or selector["players"] not in SELECTOR_PLAYER_SCOPES \
                or not isinstance(where, dict) or where.get("kind") not in SELECTOR_PLAYER_PREDICATES:
            raise SpecValidationError("bad player-count selector")
        # ``margin`` ("at least 2 more lands than you") is the one optional key; the rest are exactly the row's.
        if set(where) - {"margin"} != {"kind"} | SELECTOR_PLAYER_PREDICATES[where["kind"]] or (
                "margin" in where and where["kind"] != "controls_compared"):
            raise SpecValidationError("bad player-count predicate")
        if "margin" in where:
            if isinstance(where["margin"], bool) or not isinstance(where["margin"], int):
                raise SpecValidationError("player-count margin must be an int")
            where["margin"] = max(1, min(where["margin"], MAX_EFFECT_MAGNITUDE))
        if "min" in where:
            if isinstance(where["min"], bool) or not isinstance(where["min"], int):
                raise SpecValidationError("player-count threshold must be an int")
            where["min"] = max(0, min(where["min"], MAX_EFFECT_MAGNITUDE))
        if "combat" in where and not isinstance(where["combat"], bool):
            raise SpecValidationError("player-count combat flag must be a bool")
        if "counter" in where and (not isinstance(where["counter"], str) or not where["counter"]):
            raise SpecValidationError("player-count counter must be a non-empty string")
        if "compare" in where:
            if where["compare"] not in SELECTOR_PLAYER_COMPARISONS or not isinstance(where["selector"], dict):
                raise SpecValidationError("bad player-count comparison")
            AbilitySpec._validate_selector(where["selector"], _depth + 1)

    @staticmethod
    def _validate_selector(selector: dict[str, Any], _depth: int = 0) -> None:
        """Shape-check a structured count selector (PAR-120) and clamp its numbers."""
        if _depth > AbilitySpec.MAX_SPEC_DEPTH:
            raise SpecValidationError("count selector nested too deeply")
        if "terms" in selector:
            if set(selector) - {"terms", "times", "plus", "combine"}:
                raise SpecValidationError("unknown count expression field")
            if selector.get("combine", "max") != "max":
                # PAR-284 milestone 23: the only other way to combine terms than adding them is the larger one.
                raise SpecValidationError("count expression 'combine' must be 'max'")
            terms = selector["terms"]
            if not isinstance(terms, list) or not terms:
                raise SpecValidationError("count expression needs terms")
            for term in terms:
                if isinstance(term, dict):
                    AbilitySpec._validate_selector(term, _depth + 1)
                elif not isinstance(term, str):
                    raise SpecValidationError("count expression term must be a selector")
            for key in ("times", "plus"):
                if key in selector:
                    value = selector[key]
                    if isinstance(value, bool) or not isinstance(value, int):
                        raise SpecValidationError(f"count expression {key!r} must be an int")
                    selector[key] = max(-MAX_EFFECT_MAGNITUDE, min(value, MAX_EFFECT_MAGNITUDE))
            return
        if "players" in selector:
            AbilitySpec._validate_player_selector(selector, _depth)
            return
        if "counters_on" in selector:
            if selector["counters_on"] != "source" or set(selector) - {"counters_on", "kind"}:
                raise SpecValidationError("bad counters-on-source selector")
            if "kind" in selector and (not isinstance(selector["kind"], str) or not selector["kind"]):
                raise SpecValidationError("counter kind must be a non-empty string")
            return
        for key, value in selector.items():
            if key == "zone":
                ok = isinstance(value, str) and value in SELECTOR_ZONES
            elif key == "linked_source_incarnation":
                ok = type(value) is int and value >= 0
            elif key == "linked_exile":
                ok = isinstance(value, bool)
            elif key == "of":
                ok = isinstance(value, str) and value in SELECTOR_SCOPES
            elif key == "distinct":
                ok = isinstance(value, str) and value in SELECTOR_DISTINCT
            elif key == "keywords":
                ok = (isinstance(value, list) and 0 < len(value) <= len(SELECTOR_COUNTABLE_KEYWORDS)
                      and all(isinstance(v, str) and v in SELECTOR_COUNTABLE_KEYWORDS for v in value))
            elif key == "with_spells_cast_this_turn":
                ok = value is True and selector.get("distinct") in SELECTOR_SPELL_UNION_DISTINCT
            elif key == "aggregate":
                ok = isinstance(value, str) and value in SELECTOR_AGGREGATES
            elif key == "share":
                ok = isinstance(value, str) and value in SELECTOR_SHARES
            elif key == "value":
                ok = isinstance(value, str) and value in SELECTOR_VALUES
            elif key == "counter_kind":
                ok = isinstance(value, str) and bool(value)
            elif key == "color":
                ok = isinstance(value, str) and value in "WUBRG" and len(value) == 1
            elif key == "filter":
                ok = isinstance(value, dict)
                if ok:
                    AbilitySpec._validate_filter(value)
            else:
                raise SpecValidationError(f"unknown count selector field {key!r}")
            if not ok:
                raise SpecValidationError(f"bad {key!r} in a count selector: {value!r}")
        if (selector.get("distinct") == "keyword") != ("keywords" in selector):
            raise SpecValidationError("a keyword distinct selector needs exactly its keywords list")
        if "aggregate" in selector and "value" not in selector:
            raise SpecValidationError("aggregate count selector needs a value")
        if (selector.get("value") == "mana_symbols") != ("color" in selector):
            raise SpecValidationError("mana-symbol selector needs exactly one color")
        if selector.get("value") == "mana_symbols" and selector.get("aggregate") != "sum":
            raise SpecValidationError("mana-symbol selector must be a sum")

    @staticmethod
    def _validate_filter(filt: dict[str, Any], _depth: int = 0) -> None:
        """A `combat.matches_object_filter` dict: scalar and list values, ``any_of``
        entries that are filters themselves; numbers are clamped like any magnitude."""
        if _depth > AbilitySpec.MAX_SPEC_DEPTH:
            raise SpecValidationError("object filter nested too deeply")
        for key, value in filt.items():
            if not isinstance(key, str):
                raise SpecValidationError(f"object filter key must be a str: {key!r}")
            if key == "any_of":
                if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
                    raise SpecValidationError("'any_of' in an object filter must be a list of filters")
                for sub in value:
                    AbilitySpec._validate_filter(sub, _depth + 1)
            elif key == "has_attachment":
                if not isinstance(value, dict):
                    raise SpecValidationError("'has_attachment' must be an object filter")
                AbilitySpec._validate_filter(value, _depth + 1)
            elif isinstance(value, bool) or isinstance(value, str):
                continue
            elif isinstance(value, int):
                filt[key] = max(-MAX_EFFECT_MAGNITUDE, min(value, MAX_EFFECT_MAGNITUDE))
            elif isinstance(value, list) and all(isinstance(v, (str, int)) for v in value):
                continue
            else:
                raise SpecValidationError(f"bad value for object filter key {key!r}: {value!r}")

    @staticmethod
    def _validate_amount_spec(spec: dict[str, Any], _depth: int = 0) -> None:
        """Shape-check an `effect_amounts` measurement spec (an `amount_compare`
        operand). Clamps its own magnitude fields the same way
        `_clamp_params` clamps an effect's — a hostile ``multiply`` must not
        reach the engine unbounded."""
        if _depth > AbilitySpec.MAX_SPEC_DEPTH:
            raise SpecValidationError("amount spec nested too deeply")
        kind = spec.get("kind")
        if not isinstance(kind, str) or not kind.strip():
            raise SpecValidationError(f"amount spec needs a 'kind': {spec!r}")
        for key, value in spec.items():
            if key == "kind":
                continue
            expected = _AMOUNT_SPEC_FIELDS.get(key)
            if expected is None:
                raise SpecValidationError(f"unknown amount spec field {key!r}")
            if key == "trigger":
                if not isinstance(value, dict):
                    raise SpecValidationError("'trigger' in an amount spec must be a dict")
                AbilitySpec._validate_trigger_shape(value)
                continue
            if key == "condition":
                if not isinstance(value, dict):
                    raise SpecValidationError("'condition' in an amount spec must be a dict")
                AbilitySpec._validate_condition(value)
                continue
            if key in ("then", "otherwise", "left", "right") or (key == "minus" and isinstance(value, dict)):
                if isinstance(value, dict):
                    AbilitySpec._validate_amount_spec(value, _depth + 1)
                elif isinstance(value, bool) or not isinstance(value, int):
                    raise SpecValidationError(f"{key!r} in an amount spec must be an int or an amount")
                else:
                    spec[key] = max(-MAX_EFFECT_MAGNITUDE, min(int(value), MAX_EFFECT_MAGNITUDE))
                continue
            if key == "selector":
                if isinstance(value, dict):
                    AbilitySpec._validate_selector(value)
                    continue
                if not isinstance(value, str):
                    raise SpecValidationError("'selector' in an amount spec must be a str or a dict")
                continue
            if expected is bool and not isinstance(value, bool):
                raise SpecValidationError(f"{key!r} in an amount spec must be a bool")
            if key == "minus" and not isinstance(value, dict):
                expected = int  # a literal subtrahend keeps the plain int clamp below
            if expected is int and isinstance(value, str) and value in X_SENTINELS:
                continue  # the announced {X} (RULE 107.3): substituted at cast
            if expected is int and isinstance(value, str) and re.fullmatch(r"\$[a-z][a-z0-9_]{0,15}", value):
                continue  # ENG-37 bind: substituted before this amount is evaluated
            if expected is int and (isinstance(value, bool) or not isinstance(value, int)):
                raise SpecValidationError(f"{key!r} in an amount spec must be an int")
            if expected is str and not isinstance(value, str):
                raise SpecValidationError(f"{key!r} in an amount spec must be a str")
            if expected is int:
                spec[key] = max(-MAX_EFFECT_MAGNITUDE, min(int(value), MAX_EFFECT_MAGNITUDE))

    @staticmethod
    def _clamp_params(
        params: dict[str, Any], _depth: int = 0, _effect_type: Optional[str] = None
    ) -> None:
        # ENG-37: a composition node carries its gate in ``params`` rather
        # than on the spec, because it *branches* on the condition instead of
        # being gated by it. Same vocabulary, so the same check — otherwise
        # `if_else` would be the one place a card-derived condition reached
        # the engine unvalidated. Scoped by effect type, because ``condition``
        # is **not** one vocabulary across all params: a `combat_restriction`
        # static carries a combat-time condition of its own
        # (`GameEngine._combat_condition_met`), which is exactly why
        # `static_conditions.py` uses ``active_if`` for its own gate rather
        # than sharing the key.
        for retired, replacement in RETIRED_EFFECT_PARAMS.items():
            if retired in params:
                raise SpecValidationError(f"{retired!r} is retired: use {replacement}")
        if _effect_type is not None:
            # ENG-72 M3b: a spec carries a requirement as a frame, whatever spelling the author wrote.
            from .target_frames import frame_slots  # function-scoped, as below: target_frames imports this module

            frame_slots(params)
        if _effect_type is not None:
            # ENG-71 (section 9 rule 2): a key outside the type's frame, or a value outside the key's domain, is a
            # key nothing reads. Fail closed here and in the coverage gate (`gate.spec_subtype_violations`).
            if frame_check.ENFORCE:
                bad = frame_check.node_violations(_effect_type, params)
                if bad:
                    raise SpecValidationError(f"param outside the {_effect_type!r} frame: {bad[:3]!r}")
                # ENG-72 M3: a kind slot that holds a mapping must hold a closed, named target frame.
                from .target_frames import slot_problems  # sits above spec in the import graph (it reads the union vocabulary from here)

                slots = slot_problems(params, _effect_type)
                if slots:
                    raise SpecValidationError(f"target frame outside the closed vocabularies in {_effect_type!r}: {slots[:3]!r}")
        if _effect_type == 'complete_turn_life_loss':
            params['threshold'] = max(0, min(int(params.get('threshold', 0)), MAX_EFFECT_MAGNITUDE))
        if _effect_type == 'free_cast_from_hand' and 'zones' in params:
            if not isinstance(params['zones'], list) or any(
                    zone not in ('hand', 'graveyard', 'exile') for zone in params['zones']):
                raise SpecValidationError('invalid free cast zone')
        if _effect_type in _COMPOSITION_EFFECT_TYPES:
            node_condition = params.get("condition")
            if isinstance(node_condition, dict) and node_condition:
                AbilitySpec._validate_condition(node_condition)
        if _effect_type == "create_turn_trigger":
            if params.get('grant_zone') is not None and params['grant_zone'] not in ('exile', 'graveyard', 'hand'):
                raise SpecValidationError('invalid granted ability zone')
            # PAR-124: the trigger a spell creates for the turn — the same trigger dict
            # a triggered ability carries; its body clamps as nested effect specs below.
            trigger = params.get("trigger")
            if not isinstance(trigger, dict):
                raise SpecValidationError("'create_turn_trigger' needs a 'trigger' dict")
            AbilitySpec._validate_trigger_shape(trigger)
        for key in ANNOUNCED_COUNT_PARAMS:
            # PAR-284 milestone 22 (RULE 601.2c): a count read as the spell / ability is announced -- a structured count
            # selector, or the firing event's payload field. Same shape checks as a bound amount's selector.
            value = params.get(key)
            if value is None or isinstance(value, str):
                continue
            if not isinstance(value, dict):
                raise SpecValidationError(f"{key!r} must be a name or a count selector")
            if value.get("kind") == "trigger_event":
                AbilitySpec._validate_amount_spec(value)
                if set(value) != {"kind", "field", "event"}:
                    raise SpecValidationError(f"bad event count in {key!r}")
            else:
                AbilitySpec._validate_selector(value)
        if _effect_type == "bind" and isinstance(params.get("amount"), dict):
            # The measurement a ``bind`` substitutes into its body — the same shape
            # an `amount_compare` operand has, so the same check (kind vocabulary
            # in `game/effect_amounts.py`, shape and magnitude clamps here).
            AbilitySpec._validate_amount_spec(params["amount"])
        for key in _CLAMPED_PARAM_KEYS:
            value = params.get(key)
            if isinstance(value, bool):  # bool is an int subclass — leave flags alone
                continue
            if isinstance(value, int):
                params[key] = max(0, min(value, MAX_EFFECT_MAGNITUDE))
        # ENG-31: parametric keyword grants carry their number one level down,
        # in ``[{"name": str, "n": int}, ...]`` — clamp each nested "n" too so
        # a synthesized ``["R"] * n`` can't be handed an unbounded amount.
        for entry in params.get("parametric_keywords") or []:
            if isinstance(entry, dict) and isinstance(entry.get("n"), int) and not isinstance(entry["n"], bool):
                entry["n"] = max(0, min(entry["n"], MAX_EFFECT_MAGNITUDE))
        # ENG-37: descend into nested effect specs. `validate()` used to walk
        # only `self.effects`, i.e. depth 0 — so `MAX_EFFECT_MAGNITUDE` and
        # the `condition` whitelist were **unenforced below the top level**,
        # even though the engine has carried nested spec lists for a long
        # time (`pay_cost_then`'s `on_pay_effect_specs`, `repeat_process`,
        # `create_delayed_trigger`, `choose_objects`' `then_specs`, a modal
        # option's own list, …). docs/09's security model says clamp params
        # and whitelist conditions; a spec is only as safe as its deepest
        # node, and "draw 10^9 cards" parked one level down inside a
        # `then_specs` wedged a session exactly as well as at depth 0.
        AbilitySpec._clamp_nested(params, _depth)

    #: How deep a spec tree may nest before validation fails closed. Nesting
    #: is structural (a "then" body, a modal option, ENG-37's composition
    #: nodes), so real cards are only a few levels deep — Doomsday and the
    #: modal-with-a-then families are the deepest shipped shapes at 3. The
    #: cap exists so a hostile or malformed spec cannot make validation
    #: itself the denial of service, the same reasoning behind
    #: `MAX_EFFECT_MAGNITUDE`.
    MAX_SPEC_DEPTH: int = 8

    @staticmethod
    def _clamp_nested(container: Any, depth: int) -> None:
        """Recursively clamp/validate every nested effect spec in ``container``.

        Structural, not name-keyed: nested spec lists are spelled a dozen
        different ways across the effect factories (``then_specs``,
        ``on_pay_effect_specs``, ``miss_effect_specs``, ``winner_specs``,
        ``else_specs``, ``lose_effects``, ``per_vote_specs``, …), so keying
        off the names would silently miss the next one — precisely the trap
        `static_conditions.py`'s own docstring describes for selector params.
        A node is recognised by *shape* instead: an `EffectSpec`, or the
        ``{"type": ..., "params": {...}}`` dict form `enqueue_reflexive_
        trigger` and the catalogue both use.
        """
        # ``depth`` counts **spell-out spec levels**, not walk steps: it only
        # advances where one spec node's params contain another spec node, so
        # the cap means what it says (a three-level card is at depth 3, not at
        # whatever the intervening dicts and lists happen to add up to).
        if depth > AbilitySpec.MAX_SPEC_DEPTH:
            raise SpecValidationError(
                f"effect spec nests deeper than {AbilitySpec.MAX_SPEC_DEPTH} "
                f"levels; refusing to validate (fail-closed)"
            )
        if isinstance(container, EffectSpec):
            AbilitySpec._clamp_params(container.params, depth + 1, container.type)
            if container.condition is not None:
                AbilitySpec._validate_condition(container.condition)
            return
        if isinstance(container, dict):
            # An `EffectSpec.to_dict()`-shaped node: clamp its own params,
            # then keep descending through them.
            if isinstance(container.get("type"), str):
                nested = container.get("params")
                if isinstance(nested, dict):
                    AbilitySpec._clamp_params(
                        nested, depth + 1, str(container.get("type"))
                    )
                condition = container.get("condition")
                if isinstance(condition, dict):
                    AbilitySpec._validate_condition(condition)
                return
            for value in container.values():
                if isinstance(value, (list, tuple, dict, EffectSpec)):
                    AbilitySpec._clamp_nested(value, depth)
            return
        if isinstance(container, (list, tuple)):
            for item in container:
                if isinstance(item, (list, tuple, dict, EffectSpec)):
                    AbilitySpec._clamp_nested(item, depth)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ability_kind": self.ability_kind,
            "effects": [e.to_dict() for e in self.effects],
            "trigger": self.trigger,
            "cost": self.cost,
            "target": self.target,
            "keyword": self.keyword,
            "modes": self._modes_to_dict(),
            "additional_cost": self.additional_cost,
            "additional_cost_optional": self.additional_cost_optional,
            "conditional_flash": self.conditional_flash,
            "cast_timing_restriction": self.cast_timing_restriction,
            "cast_condition": self.cast_condition,
            "flash_extra_cost": self.flash_extra_cost,
            "free_cast_condition": self.free_cast_condition,
            "optional": self.optional,
            "raw_text": self.raw_text,
            "parser": self.parser.to_dict(),
        }

    def _modes_to_dict(self) -> Optional[dict[str, Any]]:
        if self.modes is None:
            return None
        return {
            "or_both": bool(self.modes.get("or_both", False)),
            "at_least": bool(self.modes.get("at_least", False)),
            "repeatable": bool(self.modes.get("repeatable", False)),
            "override": self.modes.get("override"),
            "choose": int(self.modes.get("choose", 1)),
            "options": [[e.to_dict() for e in opt] for opt in self.modes.get("options", [])],
            "descriptions": list(self.modes.get("descriptions") or []),
            "mode_costs": list(self.modes.get("mode_costs") or []) or None,
            "mode_budget": self.modes.get("mode_budget"),
            "mode_pawprints": list(self.modes.get("mode_pawprints") or []) or None,
        }

    @staticmethod
    def _modes_from_dict(data: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
        if not data:
            return None
        return {
            "or_both": bool(data.get("or_both", False)),
            "at_least": bool(data.get("at_least", False)),
            "repeatable": bool(data.get("repeatable", False)),
            "override": data.get("override"),
            "choose": int(data.get("choose", 1)),
            "options": [
                [EffectSpec.from_dict(e) for e in opt] for opt in (data.get("options") or [])
            ],
            "descriptions": list(data.get("descriptions") or []),
            "mode_costs": list(data.get("mode_costs") or []) or None,
            "mode_budget": data.get("mode_budget"),
            "mode_pawprints": list(data.get("mode_pawprints") or []) or None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AbilitySpec":
        return cls(
            ability_kind=str(data["ability_kind"]),
            effects=[EffectSpec.from_dict(e) for e in (data.get("effects") or [])],
            trigger=data.get("trigger"),
            cost=data.get("cost"),
            target=data.get("target"),
            keyword=data.get("keyword"),
            modes=cls._modes_from_dict(data.get("modes")),
            additional_cost=data.get("additional_cost"),
            additional_cost_optional=bool(data.get("additional_cost_optional", False)),
            conditional_flash=data.get("conditional_flash"),
            cast_timing_restriction=data.get("cast_timing_restriction"),
            cast_condition=data.get("cast_condition"),
            flash_extra_cost=data.get("flash_extra_cost"),
            free_cast_condition=data.get("free_cast_condition"),
            optional=bool(data.get("optional", False)),
            raw_text=str(data.get("raw_text", "")),
            parser=ParserProvenance.from_dict(data.get("parser") or {}),
        )


#: The effect types whose own ``effects`` list runs **only once the optional action has been accepted** — "you
#: may …" (`optional`) and "you may pay/discard …, if you do, …" (`pay_cost_then`). An action-limit stamp placed
#: first in that list is written only when the player actually does it.
ACCEPT_GATED_EFFECTS: frozenset[str] = frozenset({"optional", "pay_cost_then"})


def fold_action_limit(
    effects: list[EffectSpec], marker: str, key: str
) -> Optional[tuple[list[EffectSpec], bool]]:
    """Fold a "Do this only once each turn." ``marker`` into its gate and stamp (PAR-135).

    Returns ``(effects, found)`` — ``effects`` unchanged when there is no marker — or ``None`` when the marker
    sits somewhere this can't place a stamp (fail closed: the caller refuses the card rather than dropping a
    limit). Two placements are understood:

    * a **top-level** marker ("…you may create a token. Do this only once each turn."): "this" is the action
      the body offers. The stamp goes first in the body — or first inside the trailing ``optional`` /
      ``pay_cost_then`` node when that is where the player decides (Legolas: "you may untap it") — so a declined
      action isn't counted;
    * a marker **inside** a ``pay_cost_then``/``optional`` node's own ``effects`` (Irreverent Gremlin: the
      sentence trails the "if you do" body and the parser nests it): the stamp replaces it at the front of
      that same list.

    Either way the whole body becomes one ``seq`` gated by ``action_unused_this_turn`` — checked once, before
    anything happens, and announcing the body's targets (RULE 601.2c) like any ``seq``.
    """
    stamp = EffectSpec("action_stamp", {"key": key}).to_dict()
    top_marker = any(e.type == marker for e in effects)
    body = [e for e in effects if e.type != marker]
    folded: list[EffectSpec] = []
    nested_found = False
    for effect in body:
        inner = effect.params.get("effects")
        if effect.type in ACCEPT_GATED_EFFECTS and isinstance(inner, list) and any(
            isinstance(x, dict) and x.get("type") == marker for x in inner
        ):
            rest = [x for x in inner if not (isinstance(x, dict) and x.get("type") == marker)]
            effect = EffectSpec(effect.type, {**effect.params, "effects": [stamp, *rest]}, effect.condition)
            nested_found = True
        folded.append(effect)
    if not top_marker and not nested_found:
        if any(contains_marker(e, marker) for e in effects):
            return None  # a marker somewhere this can't place a stamp
        return effects, False
    if top_marker:
        if nested_found:
            return None  # two markers for one body: ambiguous
        last = folded[-1] if folded else None
        if last is not None and last.type in ACCEPT_GATED_EFFECTS and isinstance(last.params.get("effects"), list):
            folded[-1] = EffectSpec(
                last.type, {**last.params, "effects": [stamp, *last.params["effects"]]}, last.condition,
            )
        else:
            folded = [EffectSpec("action_stamp", {"key": key}), *folded]
    if any(contains_marker(e, marker) for e in folded):
        return None
    gate = {"kind": "action_unused_this_turn", "key": key}
    return [EffectSpec("seq", {"effects": [e.to_dict() for e in folded]}, condition=gate)], True


def contains_marker(node: Any, marker: str) -> bool:
    if isinstance(node, EffectSpec):
        return node.type == marker or contains_marker(node.params, marker)
    if isinstance(node, dict):
        return node.get("type") == marker or any(contains_marker(v, marker) for v in node.values())
    if isinstance(node, list):
        return any(contains_marker(v, marker) for v in node)
    return False

#: RULE 105.1: the nonempty color subset selected during resolution.
CHOSEN_COLORS_SENTINEL = "$chosen_colors"
