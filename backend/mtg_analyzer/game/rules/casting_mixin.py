"""The rules engine: mana, casting, stack, replacements, triggers, SBAs.

Reference: docs/requirements/02_MVP_USECASES_REVISED.md R2.2-R2.8,
docs/concepts/07_GAME_LOOP_EFFECT_SYSTEM.md (PART 2/3).

This owns the *rules primitives* — the operations whose consequences are
defined by the Comprehensive Rules — so they live in exactly one place:

* draw / deal damage / destroy / discard, each routed through replacement
  effects (RULE 614/616) and firing events that collect triggers (603).
* the stack (RULE 608, LIFO resolution).
* state-based actions (RULE 704).
* mana cost lookup and payment (RULE 601.2g / 504) via `ManaPool`.

The higher-level turn/phase/priority loop lives in `game_engine.py`; this
engine is the toolbox that loop drives.
"""

from __future__ import annotations

from contextlib import nullcontext

from .. import cost_referents, linked_exile

import copy
import dataclasses
import re
from typing import Any, Callable, Optional, Union

from ...models.cards import card_query
from ...models.cards.subtype_types import land_type_options
from ...models.cards.card import Card
from ...models.game.emblem import Emblem
from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import DelayedTrigger, GameState, StackItem
from ...models.mana.mana_cost import ManaCost
from ...models.game.player import Player
from ...parser.oracle.catalogue.keywords import parse_keywords
from ...parser.oracle.catalogue.saga import all_chapter_numbers
from .. import card_registry, combat, continuous, copy_mechanics, dungeons, face_down, kicker_costs, spell_class, static_conditions, variants
from ..combat import is_protected_from
from ..costs import DISCARD_HAND, ActivationCost, parse_activation_cost
from ..mana_abilities import restriction_predicate_for_cast
from ..effects.core import (
    _apply_effects_partitioned,
    AddCountersEffect,
    CompleteDungeonEffect,
    VentureIntoTheDungeonEffect,
    AddPlayerCountersEffect,
    BecomeMonarchEffect,
    CantBeCounteredEffect,
    ChooseBasicLandTypeReplacement,
    ChooseCardTypeReplacement,
    ChooseCardNameReplacement,
    LookAtOpponentHandReplacement,
    ChooseColorReplacement,
    ChooseCreatureTypeReplacement,
    ChooseEnterCounterReplacement,
    ChooseRiotReplacement,
    ChooseTributeReplacement,
    ChooseNamedModeReplacement,
    ChooseNumberReplacement,
    ChooseOpponentReplacement,
    DiscardEffect,
    DrawCardEffect,
    LoseLifeEffect,
    ReturnUncastExiledEffect,
    SacrificeSelfEffect,
    SacrificeSpecificEffect,
    TheRingTemptsYouEffect,
    GameContext,
    GameEffect,
    ImpulsiveDrawEffect,
    ProliferateEffect,
    PumpEffect,
    RadiationMillEffect,
    ReboundFreeCastWindowEffect,
    ReplacementEffect,
    ReturnSelfFromGraveyardEffect,
    ReturnToHandEffect,
    SiegeDefeatedEffect,
    StaticAbility,
    StaticEffect,
    TakeInitiativeEffect,
    TriggeredAbility,
    WardEffect,
    WinConditionEffect,
)
from ..targeting import (
    ENCHANT_STACK_SPELL_SUFFIX, TargetSpec, collapse_groups, enchant_non_subtype_predicate, enchant_union_predicate, expand_counts, legal_targets, target_meets_restrictions,
)
from .. import continuations

#: RULE 702.108a Converge's colors — the five WUBRG colors, never colorless
#: ``"C"`` (`ManaPool.pool`'s own key vocabulary includes colorless, which
#: Converge explicitly doesn't count).
_FIVE_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")

#: Adamant's payment fact needs the same five colours *and* colorless: one
#: printed rider (Desecrate Reality) asks whether three colorless mana paid
#: the spell.  Keep this separate from Converge's intentionally narrower
#: vocabulary above.
_ADAMANT_MANA_TYPES: tuple[str, ...] = ("C", *_FIVE_COLORS)

def _saga_final_chapter(card: Card) -> int:
    """The highest chapter number a Saga has (RULE 715.2c), 0 if unreadable.

    Read off the oracle text's roman-numeral chapter markers ("I —", "II, III —",
    "IV —"); the largest is the final chapter. Shares its numeral grammar with
    the oracle-parser front-end's chapter-ability recognition
    (`parser.oracle.catalogue.saga`, RULE 715.2d) rather than duplicating it."""
    return max(all_chapter_numbers(card.oracle_text or ""), default=0)


def _cast_history_traits(obj: "GameObject") -> dict[str, Any]:
    """The spell's colours and subtype words, stamped on its SPELL_CAST event so the
    per-turn history ("if an opponent has cast a blue or black spell this turn", "the
    first Dragon spell you cast each turn") is derivable from the event alone — the cast
    object is no longer findable once it has resolved."""
    return {
        "colors": sorted(obj.colors),
        "subtypes": obj.card.type_line.partition("—")[2].strip().lower().split(),
    }


def _targets_a_permanent(targets: Optional[list[Any]]) -> bool:
    """Whether a spell's chosen ``targets`` include at least one permanent
    (a `GameObject` currently on the battlefield) — RULE 608.2b's own
    reading of "a spell that targets one or more permanents" (Tiller of
    Flesh). Stamped onto the `SPELL_CAST` event so a "whenever you cast a
    spell that targets one or more permanents" trigger has a flag to key
    off, rather than re-deriving it from a stack item that may already be
    gone by the time the trigger resolves."""
    for t in targets or []:
        if isinstance(t, GameObject) and getattr(t, "zone", None) == Zone.BATTLEFIELD:
            return True
    return False


def _targets_permanent_or_player(targets: Optional[list[Any]]) -> bool:
    """Whether any chosen target is a battlefield permanent or a player — Shiko and Narset, Unified's "copy that
    spell if it targets a permanent or player" (a spell aimed only at a spell on the stack, or at a card in a
    graveyard, doesn't qualify)."""
    from ...models.game.player import Player

    for t in targets or []:
        if isinstance(t, Player):
            return True
        if isinstance(t, GameObject) and getattr(t, "zone", None) == Zone.BATTLEFIELD:
            return True
    return False


def _target_instance_ids(targets: Optional[list[Any]]) -> frozenset:
    """The `instance_id`s of a spell's chosen object targets — stamped onto
    the `SPELL_CAST` event so a Heroic-style "whenever you cast a spell that
    targets ~" trigger (RULE 702.34a's un-keyworded template — Akroan
    Skyguard / Battlewise Hoplite / Hero of Iroas) can tell whether the
    ability's own source was among them, without a lookup back to a stack
    item that may already have resolved."""
    return frozenset(
        t.instance_id for t in (targets or [])
        if isinstance(t, GameObject) and getattr(t, "instance_id", None) is not None
    )


def _target_player_ids(targets: Optional[list[Any]]) -> frozenset:
    """The ids of a spell's chosen *player* targets (RULE 115.1a), stamped onto the `SPELL_CAST` event beside
    ``target_instance_ids`` so "a spell that targets an opponent" (Danitha, Spear of Agony) can be read off the
    event without a lookup back to a stack item that may already be gone."""
    from ...models.game.player import Player

    return frozenset(t.id for t in (targets or []) if isinstance(t, Player))


def _matches_permanent_type(obj: GameObject, what: str) -> bool:
    """Whether ``obj`` matches a sacrifice cost/effect's type word (RULE
    701.17), e.g. ``"creature"``/``"artifact"``/``"enchantment"``/``"land"``/
    ``"permanent"``. Mirrors `GameEngine._matches_sacrifice_type` (the
    cost-payment path) for the effect-driven path (`RulesEngine.sacrifice`);
    kept as its own small copy rather than a cross-module import, since
    `game_engine.py` imports `rules_engine.py`, not the reverse."""
    if what in ("permanent", "another"):
        return True
    if what == "creature":
        return obj.is_creature
    if what == "artifact":
        return obj.is_artifact
    if what == "enchantment":
        return obj.is_enchantment
    if what == "land":
        return obj.is_land
    if what == "creature_or_planeswalker":
        # RULE 306/302: Tevesh Szat's "another creature or planeswalker" —
        # the one compound word any shipped card needs.
        return obj.is_creature or obj.is_planeswalker
    return True  # unknown type word → any permanent, so the cost is payable


def _creature_type_options(state: GameState, controller_id: Optional[str]) -> list[str]:
    """The creature-type choices to offer for a RULE 601.2b "as ~ enters,
    choose a creature type" pick.

    RAW technically lets a player name *any* creature type, including one no
    card in the game has — an unbounded, ~300-entry vocabulary this engine
    has no canonical list of (unlike a scoped tribal-lord subtype match,
    which just substring-tests against whatever's actually printed,
    `continuous._has_subtype`). Offering every official type as a button
    isn't a real UI, so this instead offers every creature subtype among
    cards ``controller_id`` actually has anywhere in the game (battlefield,
    hand, library, graveyard, exile, command) — the practically relevant
    set for boosting *their own* creatures, which is what every real card in
    this family (Adaptive Automaton/Arcane Adaptation-shaped) is for. A
    puzzle board with no creature cards anywhere offers nothing — see
    `RulesEngine._offer_enter_choices`'s empty-options handling.
    """
    player = state.player_by_id(controller_id) if controller_id else None
    if player is None:
        return []
    objects = [o for o in state.battlefield if o.owner_id == controller_id]
    objects += list(player.library) + list(player.hand) + list(player.graveyard)
    objects += list(player.exile) + list(player.command)
    types: set[str] = set()
    for obj in objects:
        type_line = (getattr(obj.card, "type_line", "") or "").lower()
        if "creature" not in type_line:
            continue
        _, _, sub = type_line.partition("—")
        for word in re.findall(r"[a-z]+", sub):
            types.add(word.capitalize())
    return sorted(types)


#: RULE 305.6's five basic land types — the fixed, always-offered option list
#: for a "choose a basic land type" pick (PAR-4), unlike `_creature_type_
#: options`'s open-ended board scan: there's no analogous "irrelevant to
#: offer" case, since any of the five is always a legal, meaningful choice
#: regardless of what's actually on the board.
#: RULE 702.98a: Unleash's as-enters choice -- with the additional +1/+1 counter, or without any.
UNLEASH_COUNTER_OPTIONS: list[dict] = [{"kind": "+1/+1", "count": 1}, {"kind": "+1/+1", "count": 0}]
_BASIC_LAND_TYPE_OPTIONS: list[str] = ["Plains", "Island", "Swamp", "Mountain", "Forest"]
#: RULE 205.2a card types a "choose a card type" pick offers, as the protection-quality word each answer is stored as
#: (`combat._CARD_TYPE_PROTECTIONS`'s vocabulary; "creatures" is `is_protected_from`'s own branch).
_CARD_TYPE_OPTIONS: list[tuple[str, str]] = [
    ("artifacts", "Artifact"), ("battles", "Battle"), ("creatures", "Creature"), ("enchantments", "Enchantment"),
    ("instants", "Instant"), ("lands", "Land"), ("planeswalkers", "Planeswalker"), ("sorceries", "Sorcery"),
    ("kindred", "Kindred"), ("conspiracy", "Conspiracy"), ("dungeon", "Dungeon"),
    ("phenomenon", "Phenomenon"), ("plane", "Plane"), ("scheme", "Scheme"), ("vanguard", "Vanguard"),
]




#: The magnitude attributes `_substitute_x` rewrites in place.
_X_MAGNITUDE_ATTRS: tuple[str, ...] = ("amount", "group_amount", "count", "exact_count", "max_count", "power", "toughness", "times", "any_amount", "select_count")
#: The mana-value bounds it rewrites inside a ``filter``/``criteria`` dict.
_X_MANA_VALUE_KEYS: tuple[str, ...] = ("max_mana_value", "min_mana_value", "exact_mana_value")
#: `CreateDelayedTriggerEffect` captures that write their own value into the
#: ``"x"`` sentinel of their nested ``inner_specs`` — `_substitute_x` must
#: leave those nested sentinels alone rather than fill them with this spell's X.
_X_OWNING_CAPTURES: frozenset[str] = frozenset({"target_mana_value"})


#: The dict-valued places a mass or search effect keeps a mana-value bound that may still read "x": its own
#: ``filter`` / ``criteria``, and (RULE 107.3c) the selector filter of a ``for_each`` loop over a mass group
#: ("destroy each artifact with mana value X", Dauntless Dismantler).
#: `_move_to_graveyard(cause=...)` labels for a spell that goes to its owner's graveyard without resolving: every target
#: illegal (RULE 608.2b) and a permanent spell whose entry was replaced away (RULE 614.12).
FIZZLED_CAUSE = "fizzled"
UNENTERED_CAUSE = "unentered"
_X_MAPPING_ATTRS = ("filter", "criteria", "over")


def _x_mapping(effect: Any, name: str) -> Optional[dict]:
    """The dict ``name`` stands for on ``effect`` (``over`` -> its selector's filter), or ``None``."""
    if name == "over":
        over = getattr(effect, "over", None)
        selector = over.get("selector") if isinstance(over, dict) else None
        found = selector.get("filter") if isinstance(selector, dict) else None
    else:
        found = getattr(effect, name, None)
    return found if isinstance(found, dict) else None


def _restore_x_sentinels(effect: Any) -> None:
    """Put back the ``"x"``-style sentinels `_substitute_x` overwrote on an
    earlier resolution, or record them the first time round.

    `_substitute_x` writes the announced number into the effect object
    itself, and an activated or triggered ability's effects are the same
    objects on every resolution: "{X}: You gain X life." activated for 3 and
    then for 5 gained 3 both times, and Zaxara's second Hydra copied the first
    one's X. Snapshotting what was printed before the first rewrite, and
    restoring it before every later one, makes each resolution see its own X
    (RULE 107.3c/601.2b) without changing how a single resolution substitutes.
    """
    saved = getattr(effect, "_x_sentinels", None)
    if saved is not None:
        for attr, value in saved["attrs"].items():
            setattr(effect, attr, value)
        for dict_attr, values in saved["maps"].items():
            mapping = _x_mapping(effect, dict_attr)
            if isinstance(mapping, dict):
                mapping.update(values)
        if saved["target_spec"] is not None:
            effect.target_spec = saved["target_spec"]
        for index, values in saved["inner"].items():
            inner = (getattr(effect, "inner_specs", None) or [])[index]
            inner["params"].update(values)
        return
    attrs = {
        attr: getattr(effect, attr) for attr in _X_MAGNITUDE_ATTRS
        if isinstance(getattr(effect, attr, None), str)
    }
    maps: dict[str, dict[str, Any]] = {}
    for dict_attr in _X_MAPPING_ATTRS:
        mapping = _x_mapping(effect, dict_attr)
        if isinstance(mapping, dict):
            strings = {k: mapping[k] for k in _X_MANA_VALUE_KEYS if isinstance(mapping.get(k), str)}
            if strings:
                maps[dict_attr] = strings
    target_spec = getattr(effect, "target_spec", None)
    keep_spec = target_spec if target_spec is not None and any(
        isinstance(getattr(target_spec, k, None), str) for k in _X_MANA_VALUE_KEYS
    ) else None
    inner_saved: dict[int, dict[str, Any]] = {}
    for index, inner in enumerate(getattr(effect, "inner_specs", None) or []):
        params = inner.get("params") if isinstance(inner, dict) else None
        if isinstance(params, dict):
            strings = {k: params[k] for k in _X_MAGNITUDE_ATTRS if isinstance(params.get(k), str)}
            if strings:
                inner_saved[index] = strings
    if attrs or maps or keep_spec is not None or inner_saved:
        try:
            effect._x_sentinels = {
                "attrs": attrs, "maps": maps, "target_spec": keep_spec, "inner": inner_saved,
            }
        except AttributeError:  # an effect with __slots__ — nothing to remember on
            pass



#: Card-type words that make a check-land phrase about permanents rather than land subtypes.
#: RULE 304 / 307: the card types of an "instant and sorcery spell" tally (`prior_instant_sorcery_casts`).
INSTANT_SORCERY_TYPE_WORDS = frozenset({"instant", "sorcery"})
_CHECK_PERMANENT_TYPE_WORDS = frozenset({"creature", "artifact", "enchantment", "planeswalker"})


def _controls_check_type(state: Any, controller_id: Optional[str], types: list[str]) -> bool:
    """Whether ``controller_id`` controls a permanent a "tapped unless you control <type>" clause names (RULE 614.1).

    A land-subtype phrase ("Plains or Island" — the check lands) is looked up among the controller's lands. A phrase
    with a card-type word ("a legendary creature" — Minas Tirith) needs every word on the type line of any permanent."""
    for t in types:
        words = t.lower().split()
        if _CHECK_PERMANENT_TYPE_WORDS & set(words):
            if any(
                o.controller_id == controller_id and all(w in o.type_words or o.has_subtype(w) for w in words)
                for o in state.battlefield
            ):
                return True
        elif any(
            o.is_land and o.controller_id == controller_id and o.has_subtype(t)
            for o in state.battlefield
        ):
            return True
    return False

class CastingResolutionMixin:
    """Casting a spell onto the stack and resolving it, incl. RULE 614.1 entry-tapped/counters and every ETB interactive choice."""

    def _has_rebound(self, obj: GameObject) -> bool:
        """RULE 702.88a: whether ``obj`` has Rebound -- printed, or granted by a standing "<class> spells you control have
        rebound" static (`spell_class.keyword_grant_instances`)."""
        return bool(obj.has_rebound or "rebound" in obj.intrinsic_keywords
                    or spell_class.keyword_grant_instances(self.state, obj, "rebound"))

    def _add_entry_counters(self, obj: GameObject, kind: str, amount: int) -> None:
        # RULE 614.12 / 101.2: an entrant's own counter prohibition also applies.
        if amount > 0 and continuous.counters_prohibited_for(self.state, obj, kind, as_enters=True):
            return
        collection = getattr(obj, '_entry_counter_collection', None)
        if collection is not None:
            collection[kind] = collection.get(kind, 0) + amount
        else:
            obj.add_counters(kind, amount)

    def _apply_entry_counters(self, obj: GameObject, x_paid: int = 0) -> None:
        # RULE 122.6 / 614.12: printed, granted and mana-spend entry counters
        # form one placement; all applicable replacements see the total.
        from ..riot import apply_entry_haste
        apply_entry_haste(self.state, obj)
        amounts = {}
        obj._entry_counter_collection = amounts
        try:
            self._collect_entry_counters(obj, x_paid)
            self._apply_granted_entry_counters(obj)
        finally:
            del obj._entry_counter_collection
        for kind, amount in amounts.items():
            if amount > 0:
                self.add_counters(obj, amount, kind, source=obj, as_enters=True)
        if obj.is_planeswalker:
            # Placement may be replaced/prevented entirely. Mark zero as an
            # actual result so add_to_battlefield's fixture/default seeding
            # cannot restore counters after the replacement (RULE 614.6).
            obj.counters.setdefault("loyalty", 0)
        if obj.is_battle:
            # RULE 310.4b / 614.6: preserve a prevented placement as zero;
            # the low-level battlefield-entry fallback must not undo it.
            obj.counters.setdefault("defense", 0)

    def _add_bloodthirst_counters(self, obj: GameObject) -> None:
        """RULE 702.54a/b Bloodthirst: "If an opponent was dealt damage this turn, this permanent enters with N +1/+1
        counters on it"; Bloodthirst X enters with X, "the total damage your opponents have been dealt this turn".
        RULE 702.54c: every instance applies separately."""
        param = (getattr(obj, "parametric_keywords", None) or {}).get("bloodthirst")
        if not param:
            return
        dealt = self.state.damage_dealt_to_players_this_turn
        total = sum(int(dealt.get(p.id, 0) or 0) for p in self.state.living_players() if p.id != obj.controller_id)
        if total <= 0:
            return
        n = total if str(param.get("n")).upper() == "X" else int(param.get("n", 0) or 0)
        instances = int(param.get("instances", 1) or 1)
        if n > 0:
            self._add_entry_counters(obj, "+1/+1", n * instances)

    def _add_printed_sunburst_counters(self, obj: GameObject) -> None:
        """RULE 702.44a Sunburst: a creature enters with a +1/+1 counter for each color of mana spent to cast it,
        anything else with a charge counter for each. RULE 702.44b: only a spell resolving off the stack has spent
        mana (`colors_spent_to_cast` is empty for a token or a card put onto the battlefield); RULE 702.44d: each
        instance works separately. A *granted* sunburst is `gains_sunburst`, handled in `_apply_entry_counters`."""
        instances = combat.keyword_instances(obj, "sunburst")
        spent = len(getattr(obj, "colors_spent_to_cast", None) or ())
        if instances and spent > 0:
            self._add_entry_counters(obj, "+1/+1" if obj.card.is_creature else "charge", spent * instances)

    def _collect_entry_counters(self, obj: GameObject, x_paid: int = 0) -> None:
        """Put ``obj``'s RULE 614.1-style "enters with N counters" starting
        counters on it, read off its printed text.

        Called at every battlefield-entry site right after the tapped-entry
        check (`card_registry.enters_tapped`) and before ``obj`` is
        actually added to the battlefield, so the counters are already
        present when ENTERS_BATTLEFIELD fires and any trigger/continuous
        pass reads them. ``x_paid`` is the object's actual paid X (RULE
        107.3c) — 0 for anything that didn't just resolve off a cast-for-X
        (a token, a card reanimated/searched onto the battlefield, …).
        """
        # RULE 306.5b / 614.12: native loyalty joins additional return
        # counters in one entry placement, including counter replacements.
        if obj.is_planeswalker and obj.card.loyalty:
            self._add_entry_counters(obj, "loyalty", int(obj.card.loyalty))
        # RULE 310.4b: native defense is an entry replacement too, so it
        # participates in the same placement as all other entry counters.
        if obj.is_battle and obj.card.defense:
            self._add_entry_counters(obj, "defense", int(obj.card.defense))
        from ..mana_spend_riders import apply_entry_riders
        apply_entry_riders(self, obj)
        # RULE 702.58a Graft N: "This permanent enters with N +1/+1 counters on it" (its trigger is `_kw_graft`).
        # RULE 702.32a Fading N / RULE 702.61a Vanishing N: "this permanent
        # enters with N <fade|time> counters on it". Read off the parsed
        # keyword rather than the reminder text — the keyword *is* the rule,
        # and the reminder sentence isn't guaranteed to be printed.
        for kind, keyword in (("fade", "fading"), ("time", "vanishing"), ("+1/+1", "modular"), ("+1/+1", "graft")):
            param = (getattr(obj, "parametric_keywords", None) or {}).get(keyword)
            if param and int(param.get("n", 0) or 0) > 0:
                self._add_entry_counters(obj, kind, int(param["n"]) * (int(param.get("instances", 1)) if keyword == "modular" else 1))

        if obj.impending_cost_paid:
            # RULE 702.176a: the discounted cast enters with time counters.
            count = int((obj.parametric_keywords.get("impending") or {}).get("n") or 0)
            if count:
                self._add_entry_counters(obj, "time", count)
        self._add_bloodthirst_counters(obj)
        self._add_printed_sunburst_counters(obj)
        # RULE 702.156a Ravenous: "enters with X +1/+1 counters on it" (X is the announced {X}).
        if "ravenous" in (getattr(obj, "intrinsic_keywords", None) or ()) and x_paid > 0:
            self._add_entry_counters(obj, "+1/+1", x_paid)
        # "…enters with a number of +1/+1 counters equal to 1 plus the number of other creatures you control." (Boss's
        # Chauffeur) — a self static counted as the permanent enters (it is not on the battlefield yet, so "other" is free).
        for ability in getattr(obj, "static_effects", None) or ():
            if getattr(ability, "layer", None) != "entry_counters_self":
                continue
            gate = ability.params.get("condition")
            if gate and not static_conditions.condition_holds(gate, self.state, obj, obj.controller_id):
                # RULE 614.1c: "...if <condition>" -- judged as it enters; unmet means it enters without them.
                continue
            removed = 0
            scope = ability.params.get("remove_counters_scope")
            if scope == "all_permanents":
                # RULE 614.1c: "As ~ enters, remove all counters from all permanents. ~ enters with a +1/+1 counter on
                # it for each counter removed this way" (Thief of Blood) -- applied without the stack, the tally is
                # what the removal took off.
                for other in list(self.state.battlefield):
                    for kind, n in list((other.counters or {}).items()):
                        if n and n > 0:
                            self.add_counters(other, -n, kind, source=obj)
                            removed += n
            elif scope == "artifacts_creatures_enchantments":
                # "As Sin enters, remove all counters from any number of artifacts, creatures, and enchantments. Sin enters with X
                # +1/+1 counters, where X is twice the number of counters removed this way." — **simplification:** every such
                # permanent loses its counters (the "any number" choice is taken as "all").
                for other in list(self.state.battlefield):
                    if other is obj or not (other.is_artifact or other.is_creature or other.is_enchantment):
                        continue
                    for kind, n in list((other.counters or {}).items()):
                        if n and n > 0:
                            self.add_counters(other, -n, kind, source=obj)
                            removed += n
            amount = int(ability.params.get("base", 0)) + int(ability.params.get("multiplier", 1)) * (removed + (
                continuous.count_selector(
                    self.state, obj.controller_id, ability.params.get("count_selector", ""), source=obj,
                ) if ability.params.get("count_selector") else 0
            ))
            if amount > 0:
                self._add_entry_counters(obj, str(ability.params.get("kind", "+1/+1")), amount)

        if obj.cast_entry_counter:
            # RULE 122.1h/614.1c: "enters with a finality counter on it" through the cast permission used.
            self._add_entry_counters(obj, obj.cast_entry_counter, 1)
            obj.cast_entry_counter = None
        if obj.entry_bonus_counters:
            for kind, amount in obj.entry_bonus_counters.items():
                if amount > 0:
                    self._add_entry_counters(obj, kind, amount)
            obj.entry_bonus_counters = {}
        if obj.gains_sunburst:
            # RULE 702.43a Sunburst *granted* to a spell (Lux Artillery): a +1/+1 counter per colour of
            # mana spent for a creature, a charge counter otherwise — the same colours count as the
            # printed keyword's `colors_spent_scale` below.
            obj.gains_sunburst = False
            spent = len(getattr(obj, "colors_spent_to_cast", None) or ())
            if spent > 0:
                self._add_entry_counters(obj, "+1/+1" if obj.is_creature else "charge", spent)

        condition = card_registry.entry_counters(obj.card)
        if condition is None:
            return
        # ENG-62: a card may print one kicked-with-its-cost entry clause per kicker cost ("Anavolver"); each
        # applies on its own, so the recognizer carries the later ones in ``also``.
        for each in (condition, *condition.get("also", ())):
            self._apply_printed_entry_condition(obj, each, x_paid)

    def _apply_printed_entry_condition(self, obj: GameObject, condition: dict[str, Any], x_paid: int) -> None:
        """One printed RULE 614.1 "enters with N counters" clause (see `_apply_entry_counters`)."""
        if condition.get("kicked_gate") or condition.get("kicked_scale"):
            # RULE 702.33b: gated/scaled on how many times Kicker was paid
            # (`GameObject.kicker_count`, stamped at cast time) — 0 for
            # anything that didn't just resolve off a kicked cast (a token,
            # a card reanimated/searched onto the battlefield, …).
            kicker_count = getattr(obj, "kicker_count", 0) or 0
            if condition.get("kicked_cost") and not kicker_costs.was_kicked_with(obj, condition["kicked_cost"]):
                # RULE 702.33f: "if it was kicked with its {A} kicker" -- the other cost alone (or a cost the
                # card does not print) does not satisfy it.
                kicker_count = 0
            if condition.get("kicked_x_scale"):
                # PAR-7: Kicker's own announced {X} (Emblazoned Golem), not a
                # fixed per-kick amount — `kicker_count` is still the gate
                # (0 unless kicked at all), but the amount comes from
                # `kicker_x_paid` instead of `condition["count"]`.
                amount = getattr(obj, "kicker_x_paid", 0) or 0 if kicker_count > 0 else 0
            elif condition.get("kicked_gate"):
                amount = condition["count"] if kicker_count > 0 else 0
            else:
                amount = condition["count"] * kicker_count
            grant_keyword = condition.get("grant_keyword")
            if grant_keyword and kicker_count > 0:
                # The same kicked gate as the counters, applied to a granted
                # keyword instead (RULE 702.33b's "...and with <keyword>."
                # tail) — a one-time additive mutation onto `intrinsic_
                # keywords`, not a continuous static: `kicker_count` never
                # changes after cast, so this is exact, not an
                # approximation, and it's read fresh every layer-engine
                # pass the same way a card's own printed flag keywords are
                # (`effect_binder.attach_to_object`'s flag-keyword handling).
                obj.intrinsic_keywords.add(grant_keyword)
            grant_line = condition.get("grant_ability_line")
            if grant_line and kicker_count > 0:
                # "...and with \"<ability>\"": the same kicked gate, binding that quoted ability onto the
                # entering permanent as one printed ability of it (`granted_line_specs` is the parser's own
                # verdict on the line; a line it cannot model grants nothing).
                from ..binding.core import attach_to_object
                from ..card_registry.core import granted_line_specs

                before = {id(a) for a in (*obj.triggered_abilities, *obj.static_effects,
                                          *obj.activated_abilities, *obj.replacement_effects)}
                attach_to_object(obj, granted_line_specs(obj.card, grant_line))
                for ability in (*obj.triggered_abilities, *obj.static_effects,
                                *obj.activated_abilities, *obj.replacement_effects):
                    if id(ability) not in before:
                        ability.description = grant_line.replace("~", obj.card.name)
        elif condition.get("cast_from_hand_gate"):
            amount = condition["count"] if getattr(obj, "was_cast_from_hand", False) else 0
        elif condition.get("revolt_gate"):
            # MEC-84 Revolt: ``count`` if a permanent left the battlefield
            # under this permanent's controller this turn, else 0. Read at
            # entry, the same "history question, gate at resolution" shape as
            # the kicked gate above.
            left = getattr(self.state, "permanents_left_battlefield_this_turn", None) or {}
            amount = condition["count"] if left.get(getattr(obj, "controller_id", None), 0) > 0 else 0
        elif condition.get("raid_gate"):
            # PAR-64 / Raid: the controller must have actually declared an
            # attacker this turn (RULE 508.1a), not merely put one attacking
            # onto the battlefield later.
            attacked = getattr(self.state, "players_attacked_this_turn", None) or set()
            amount = condition["count"] if getattr(obj, "controller_id", None) in attacked else 0
        elif condition.get("mana_color_spent_gate"):
            # Adamant reads an exact per-type payment amount, not Converge's
            # presence-only set.  Non-cast entries have an empty record.
            gate = condition["mana_color_spent_gate"]
            paid = getattr(obj, "mana_by_color_spent_to_cast", None) or {}
            amount = condition["count"] if int(paid.get(gate["color"], 0)) >= int(gate["amount"]) else 0
        elif condition.get("another_color_spell_unless"):
            color = str(condition["another_color_spell_unless"]).upper()
            counts = getattr(self.state, "spell_color_cast_counts_this_turn", None) or {}
            # This permanent's own spell was recorded at cast time, before
            # resolution.  The replacement therefore applies only if that
            # count has not reached two ("another" excludes this spell).
            amount = condition["count"] if int(
                (counts.get(getattr(obj, "controller_id", None), {}) or {}).get(color, 0)
            ) < 2 else 0
        elif condition.get("chosen_opponent_creatures_scale"):
            chosen_id = getattr(obj, "chosen_player_id", None)
            amount = condition["count"] * sum(
                1
                for permanent in self.state.battlefield
                if permanent.controller_id == chosen_id and permanent.is_creature
            )
        elif condition.get("chosen_type_creatures_scale"):
            # RULE 614.1c / 205.3m: "...for each creature you control of the chosen type" (Banner of Kinship) -- counted
            # as it enters, so the entering permanent never counts itself; nothing chosen matches nothing.
            chosen_type = getattr(obj, "chosen_type", None)
            amount = condition["count"] * sum(
                1
                for permanent in self.state.battlefield
                if chosen_type and permanent is not obj and permanent.controller_id == obj.controller_id
                and permanent.is_creature and continuous.has_subtype(permanent, str(chosen_type))
            )
        elif condition.get("escape_count") is not None:
            # RULE 614.1c / 702.138: Polukranos replaces its normal entry
            # count on an escaped cast; the two amounts are not additive.
            amount = condition["escape_count"] if getattr(obj, "cast_via_escape", False) else condition["count"]
        elif condition.get("escape_gate"):
            # RULE 702.138a: "~ escapes with N counters" — only a permanent whose spell was cast for its Escape cost
            # (`cast_via_escape`, cleared on every zone change) gets them; a hard-cast or reanimated copy gets none.
            amount = condition["count"] if getattr(obj, "cast_via_escape", False) else 0
        elif condition.get("creature_cards_in_graveyard_scale"):
            # "…for each creature card in your graveyard": counted as it enters (RULE 614.1c); the entering card
            # has already left the graveyard (cast / reanimated), so it never counts itself.
            owner = self.state.player_by_id(obj.controller_id)
            amount = condition["count"] * sum(1 for card in owner.graveyard if card.card.is_creature)
        elif condition.get("exiled_with_card_types"):
            # RULE 607.2a / 702.66: "…for each instant and sorcery card exiled with it" (Murktide Regent) counts only the
            # cards its own Delve cost exiled (the spell's linked exile, carried onto this stack visit), of those types.
            from ..linked_exile import linked_cards

            wanted = set(condition["exiled_with_card_types"])
            amount = condition["count"] * sum(
                1 for card in linked_cards(self.state, obj) if wanted & card.type_words
            )
        elif condition.get("land_cards_in_graveyards"):
            # "…equal to the number of land cards in all graveyards" (Centaur Vinecrasher): every player's graveyard.
            amount = condition["count"] * sum(
                1 for player in self.state.players for card in player.graveyard if card.card.is_land
            )
        elif condition.get("roll_x_dice_sides"):
            # "As ~ enters, roll X d6. It enters with a number of +1/+1 counters equal to the total" (Neverwinter
            # Hydra, RULE 706): X is the announced {X}; the controller rolls and the kept results are summed.
            roller = self.state.player_by_id(obj.controller_id)
            # A printed "roll a 6-sided die" (Hammer Jammer, PAR-147) fixes the count at one.
            dice = int(condition.get("roll_dice_count") or getattr(obj, "x_paid", 0) or 0)
            rolled = self.roll_die(roller, sides=int(condition["roll_x_dice_sides"]), count=dice) if dice > 0 else []
            amount = condition["count"] * sum(rolled)
        elif condition.get("mana_spent_scale"):
            # "…a number of +1/+1 counters equal to the amount of mana spent to cast it" (Kurbis): every mana
            # paid, of any kind (`GameObject.mana_spent_to_cast`; 0 for anything never cast).
            amount = condition["count"] * int(getattr(obj, "mana_spent_to_cast", 0) or 0)
        elif condition.get("colors_spent_scale"):
            # RULE 702.43a Sunburst: ``count`` per distinct colour of mana
            # actually spent to cast ``obj`` (`GameObject.colors_spent_to_
            # cast`, recorded by the mana-payment solver). 0 for a token /
            # reanimated / searched-in permanent that never paid a cost.
            colors = getattr(obj, "colors_spent_to_cast", None) or frozenset()
            amount = condition["count"] * len(colors)
        else:
            amount = x_paid if condition["is_x"] else condition["count"]
        if amount > 0:
            self._add_entry_counters(obj, condition["counter_type"], amount)
        # "~ enters with a +1/+1 counter and a flying counter on it." — the
        # compound's remaining counters, placed together with the first.
        for extra in condition.get("extra_counters", ()):
            self._add_entry_counters(obj, extra["counter_type"], extra["count"])

    def _apply_granted_entry_counters(self, obj: GameObject) -> None:
        """MEC-56: any live ``extra_etb_counter`` static's contribution
        (Master Chef) — a *granted* sibling of `_apply_entry_counters`'
        printed-condition read, called at the same site right after it so
        the extra counter(s) are present before `obj` joins the
        battlefield/ENTERS_BATTLEFIELD fires, same as a printed one.
        """
        modular = continuous.granted_modular_entry_counters(self.state, obj)
        if modular:
            self._add_entry_counters(obj, "+1/+1", modular)
        for kind, amount in continuous.extra_etb_counters_for(self.state, obj).items():
            if amount > 0:
                self._add_entry_counters(obj, kind, amount)
        # RULE 614.12: another permanent's "as it enters, it becomes ..." stamps, part of the same entry replacement.
        from ..entry_characteristics import stamp_entering_characteristics
        for changes, source in continuous.entry_characteristics_for(self.state, obj):
            stamp_entering_characteristics(self.state, obj, changes, obj.controller_id, source)

    def enter_land_tapped(self, obj: GameObject) -> None:
        """Resolve ``obj``'s RULE 614.1 tapped-entry as it's played.

        The deterministic conditional shapes — check lands ("unless you
        control a Mountain or a Forest"), fast/slow lands ("unless you
        control two or fewer/more other lands", or the basic-land-counting
        variant, "… two or more basic lands") and Commander "Battlebond"
        lands ("unless you have two or more opponents") — are decided
        immediately off the board/game state ``obj``'s controller already
        has (`land_tap_condition` is read *before* ``obj`` itself is added
        to the battlefield, so "other lands" naturally excludes it). A
        shock land's "you may pay N life" is a genuine choice: ``obj``
        defaults tapped (as if declined) and a `land_tapped` `pending_choice`
        opens; `_resume_land_tapped` flips it untapped if the
        controller pays.
        """
        if continuous.enters_untapped_from_static(self.state, obj):
            obj.tapped = False  # "Lands you control enter untapped." (Horizon Explorer) — no tapped-entry applies
            return
        if continuous.loses_abilities_on_entering(self.state, obj):
            # RULE 614.12 / 613.1f: its own "enters tapped" clause is an ability it already lost (Blood Sun); only
            # another permanent's standing effect can still make it enter tapped.
            obj.tapped = continuous.enters_tapped_from_static(self.state, obj)
            return
        if obj.enters_tapped_from_cast_grant:
            # RULE 614.12: "enter tapped as a copy of any land" (Vesuva) -- the copy replacement itself makes it enter
            # tapped, whatever the copied land's own printed entry (a copied basic would otherwise enter untapped).
            obj.tapped = True
            return
        condition = card_registry.land_tap_condition(obj.card)
        kind = condition["kind"]
        if kind == "unless_types":
            obj.tapped = not _controls_check_type(self.state, obj.controller_id, condition["types"])
        elif kind == "unless_count":
            type_word = condition.get("type")
            if type_word:
                # "Sanctuary" cycle (Mystic Sanctuary-shaped): counts only
                # lands whose subtype word matches (RULE 205.3i, after the
                # printed em dash) rather than any land or every basic.
                other_lands = sum(
                    1
                    for o in self.state.battlefield
                    if o.is_land
                    and o.controller_id == obj.controller_id
                    and o.has_subtype(type_word)
                )
            elif condition.get("basic"):
                other_lands = sum(
                    1
                    for o in self.state.battlefield
                    if o.is_land
                    and o.controller_id == obj.controller_id
                    and o.has_supertype("basic")
                )
            else:
                # RULE 614.1: "other" -- never the entering land itself, and a
                # land entering in the same batch is not yet on the battlefield.
                other_lands = sum(
                    1
                    for o in self.state.battlefield
                    if o.is_land and o.controller_id == obj.controller_id and o is not obj
                )
            if condition["cmp"] == "le":
                obj.tapped = not (other_lands <= condition["count"])
            else:
                obj.tapped = not (other_lands >= condition["count"])
        elif kind == "unless_opponents":
            # RULE 614.1 / Battlebond lands: untapped iff the game itself has
            # enough opponents — a property of the game, not the board.
            opponents = [
                p for p in self.state.living_players() if p.id != obj.controller_id
            ]
            obj.tapped = not (len(opponents) >= condition["count"])
        elif kind == "unless_opponents_count":
            # "Turbulent" land cycle: untapped iff the *total* lands across
            # all opponents (not the controller's own) compares as stated.
            opponent_lands = sum(
                1
                for o in self.state.battlefield
                if o.is_land and o.controller_id != obj.controller_id
            )
            if condition["cmp"] == "le":
                obj.tapped = not (opponent_lands <= condition["count"])
            else:
                obj.tapped = not (opponent_lands >= condition["count"])
        elif kind == "unless_life":
            # Innistrad "slow land" life cycle (Abandoned Campground &c):
            # untapped iff *any* player (RULE 614.1 — "a player", not
            # scoped to the controller) is at or below the threshold.
            obj.tapped = not any(
                p.life <= condition["count"] for p in self.state.living_players()
            )
        elif kind == "unless_your_turn":
            # RULE 614.1 + 102.1: untapped iff the entering permanent's controller is the active player.
            obj.tapped = self.state.active_player.id != obj.controller_id
        elif kind == "unless_turn_at_most":
            # Starting Town (MEC-43): untapped iff the game is still early.
            # **Documented simplification**: RULE 614.1's "your Nth turn"
            # means the controller's *own* turn count (RULE 500.1 — every
            # player's turn is a turn), which this engine tracks nowhere;
            # `GameState.turn_nr` ("how often the turn has come back
            # to whoever started", CLAUDE.md) is used as the proxy instead
            # — exact for the overwhelming common case (every seat started
            # together, nobody's mid-game player count changed), wrong only
            # if players joined/left after turn 1.
            obj.tapped = not (self.state.turn_nr <= condition["count"])
        elif kind == "pay_life":
            obj.tapped = True
            self._pending_land_choice_obj = obj
            self._pending_land_choice_amount = condition["amount"]
            self.open_choice(self._land_tapped_choice(obj, condition["amount"]))
        elif kind == "optional_bonus_rad":
            # Mariposa Military Base: the mirror image of a shock land —
            # untapped by default, with the controller able to choose
            # tapped instead for a rad-counter bonus.
            obj.tapped = False
            self._pending_land_choice_obj = obj
            self._pending_land_choice_amount = condition["amount"]
            self.open_choice(self._land_tapped_bonus_choice(obj, condition["amount"]))
        elif kind == "reveal_types":
            # "Reveal land" cycle: untapped iff the controller both *can*
            # (holds a matching card) and *chooses to* reveal one — unlike
            # `unless_types`, holding the card alone doesn't decide it, so
            # this only opens a choice when there's actually something to
            # reveal; with nothing to reveal there's no decision to make.
            obj.tapped = True
            types = condition["types"]
            player = self.state.player_by_id(obj.controller_id)
            has_match = any(
                any(t in c.card.type_line.lower() for t in types) for c in player.hand
            )
            # "…unless you revealed a Dragon card this way or you control a Dragon" (Temple of the
            # Dragon Queen): controlling one skips the question — any permanent, not only a land.
            if condition.get("or_control") and self._controls_permanent_of_types(obj, types):
                obj.tapped = False
            elif has_match:
                self._pending_land_choice_obj = obj
                self.open_choice(self._land_tapped_reveal_choice(obj))
        else:
            obj.tapped = kind == "always"
        if not obj.tapped:
            # RULE 614.1, board-wide: a *different* permanent's standing
            # effect ("Nonbasic lands your opponents control enter tapped."
            # — Archon of Emeria) can still force this land tapped even when
            # its own printed clause (if any) would have left it untapped —
            # a shock land's pending pay-life choice already defaults tapped
            # above, so this only ever adds a tap, never removes the choice.
            obj.tapped = continuous.enters_tapped_from_static(self.state, obj)
    def _controls_permanent_of_types(self, obj: GameObject, types: list[str]) -> bool:
        """Whether ``obj``'s controller controls a permanent whose type line names one of ``types``
        (derived subtypes included — a changeling counts as a Dragon)."""
        return any(
            o is not obj and o.controller_id == obj.controller_id
            and any(t in o.type_words or o.has_subtype(t) for t in types)
            for o in self.state.battlefield
        )
    def predict_land_tapped(self, obj: GameObject, card: Optional[Card] = None) -> Optional[bool]:
        """Read-only preview of `enter_land_tapped`'s RULE 614.1 outcome for
        ``obj`` as it currently sits — before it's actually played, and
        without mutating anything. Backs a `play_land` action's
        ``enters_tapped`` hint (`legal_actions_mixin._land_action`), which
        `services/bots.py`'s `GreedyBot` reads to prefer an untapped land
        when it has a choice.

        Mirrors every *deterministic* branch of `enter_land_tapped` (the
        check/fast/slow/Battlebond conditional shapes, read off the board
        exactly as playing the land would). The two genuine payment-choice
        kinds — a shock land's "you may pay N life", Mariposa Military
        Base's mirror-image "you may enter tapped for rad counters" — have
        no single answer before the choice is made, so those read as
        ``None`` rather than guessing; a client is free to treat that as
        "tied" against a known-untapped land.

        ``card`` previews a specific face (a modal DFC's back, `_face_card`)
        rather than ``obj.card`` — the same "rebind read-only" idiom
        `_cast_action`'s own ``face="back"`` preview uses.
        """
        if continuous.enters_untapped_from_static(self.state, obj):
            return False  # Horizon Explorer: the land enters untapped whatever its own clause says
        if continuous.loses_abilities_on_entering(self.state, obj):
            return continuous.enters_tapped_from_static(self.state, obj)
        card = card or obj.card
        condition = card_registry.land_tap_condition(card)
        kind = condition["kind"]
        if kind == "unless_types":
            tapped = not _controls_check_type(self.state, obj.controller_id, condition["types"])
        elif kind == "unless_count":
            if condition.get("basic"):
                other_lands = sum(
                    1 for o in self.state.battlefield
                    if o.is_land and o.controller_id == obj.controller_id
                    and o.has_supertype("basic")
                )
            else:
                other_lands = sum(
                    1 for o in self.state.battlefield
                    if o.is_land and o.controller_id == obj.controller_id and o is not obj
                )
            tapped = not (
                other_lands <= condition["count"] if condition["cmp"] == "le"
                else other_lands >= condition["count"]
            )
        elif kind == "unless_opponents":
            opponents = [p for p in self.state.living_players() if p.id != obj.controller_id]
            tapped = not (len(opponents) >= condition["count"])
        elif kind == "unless_opponents_count":
            opponent_lands = sum(
                1 for o in self.state.battlefield
                if o.is_land and o.controller_id != obj.controller_id
            )
            tapped = not (
                opponent_lands <= condition["count"] if condition["cmp"] == "le"
                else opponent_lands >= condition["count"]
            )
        elif kind == "unless_life":
            tapped = not any(
                p.life <= condition["count"] for p in self.state.living_players()
            )
        elif kind == "unless_your_turn":
            tapped = self.state.active_player.id != obj.controller_id
        elif kind == "unless_turn_at_most":
            tapped = not (self.state.turn_nr <= condition["count"])
        elif kind == "reveal_types" and condition.get("or_control") and self._controls_permanent_of_types(
            obj, condition["types"]
        ):
            tapped = False
        elif kind in ("pay_life", "optional_bonus_rad", "reveal_types"):
            return None
        else:
            tapped = kind == "always"
        if not tapped:
            tapped = continuous.enters_tapped_from_static(self.state, obj)
        return tapped
    def _land_tapped_choice(self, obj: GameObject, amount: int) -> dict[str, Any]:
        """Build the `pending_choice` for a shock land's pay-life decision."""
        return {
            "kind": "land_tapped",
            "player_id": obj.controller_id,
            "prompt": f"{obj.name}: {amount} Leben zahlen, um ungetappt ins Spiel zu kommen?",
            "options": [
                {"id": "pay", "label": f"{amount} Leben zahlen"},
                {"id": "decline", "label": "Getappt ins Spiel kommen lassen"},
            ],
        }
    @continuations.choice("land_tapped", answer=continuations.ANSWER_STR, rule="614.1")
    def _resume_land_tapped(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending shock-land `land_tapped` choice.

        ``answer`` is ``"pay"`` to pay the life and keep it untapped, or
        anything else (``None``/``"decline"``) to leave it tapped — already
        the default `enter_land_tapped` set while the choice was open.
        """
        obj = self._pending_land_choice_obj
        amount = self._pending_land_choice_amount
        self._pending_land_choice_obj = None
        self._pending_land_choice_amount = 0
        if obj is not None and answer == "pay":
            player = self.state.player_by_id(obj.controller_id)
            self.lose_life(player, amount, cause="cost")
            obj.tapped = False
    def _land_tapped_bonus_choice(self, obj: GameObject, amount: int) -> dict[str, Any]:
        """Build the `pending_choice` for Mariposa Military Base's own
        "you may have this enter tapped, for a bonus" decision — the
        mirror image of `_land_tapped_choice`'s shock-land prompt."""
        return {
            "kind": "land_tapped_bonus",
            "player_id": obj.controller_id,
            "prompt": f"{obj.name}: getappt ins Spiel kommen lassen, um {amount} "
                      "Rad-Marken zu erhalten?",
            "options": [
                {"id": "tap", "label": f"Getappt ins Spiel kommen lassen ({amount} Rad-Marken)"},
                {"id": "decline", "label": "Ungetappt ins Spiel kommen lassen"},
            ],
        }
    @continuations.choice("land_tapped_bonus", answer=continuations.ANSWER_STR, rule="614.1")
    def _resume_land_tapped_bonus(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `land_tapped_bonus` choice (Mariposa Military
        Base). ``answer`` is ``"tap"`` to enter tapped and get the rad
        counters, or anything else (``None``/``"decline"``) to stay
        untapped (already the default `enter_land_tapped` set while the
        choice was open) with no bonus.
        """
        obj = self._pending_land_choice_obj
        amount = self._pending_land_choice_amount
        self._pending_land_choice_obj = None
        self._pending_land_choice_amount = 0
        if obj is not None and answer == "tap":
            obj.tapped = True
            player = self.state.player_by_id(obj.controller_id)
            self.add_player_counters(player, amount, "rad", source=obj)
    def _land_tapped_reveal_choice(self, obj: GameObject) -> dict[str, Any]:
        """Build the `pending_choice` for a "reveal land"'s reveal-or-not
        decision (only opened when the controller actually holds a matching
        card — see `enter_land_tapped`)."""
        return {
            "kind": "land_tapped_reveal",
            "player_id": obj.controller_id,
            "prompt": f"{obj.name}: eine passende Karte aus der Hand zeigen, "
                      "um ungetappt ins Spiel zu kommen?",
            "options": [
                {"id": "reveal", "label": "Karte zeigen"},
                {"id": "decline", "label": "Getappt ins Spiel kommen lassen"},
            ],
        }
    @continuations.choice("land_tapped_reveal", answer=continuations.ANSWER_STR, rule="614.1")
    def _resume_land_tapped_reveal(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending "reveal land" `land_tapped_reveal` choice.

        ``answer`` is ``"reveal"`` to reveal a matching card and enter
        untapped, or anything else (``None``/``"decline"``) to leave it
        tapped — already the default `enter_land_tapped` set while the
        choice was open. No specific card is named (RULE 614.1 doesn't
        distinguish *which* matching card was revealed — only that one was),
        matching the read-only `has_match` check that opened the choice.
        """
        obj = self._pending_land_choice_obj
        self._pending_land_choice_obj = None
        if obj is not None and answer == "reveal":
            obj.tapped = False
    @staticmethod
    def _is_omen_card(card: Card) -> bool:
        """Whether ``card`` (the front face) is an Omen card (RULE 721): the cache stores it with the
        Adventure layout, its inset half's type line being "<Instant|Sorcery> — Omen" (RULE 205.3k)."""
        return card.is_adventure and "omen" in (card.back_type_line or "").lower().partition("—")[2]

    def is_permanent_spell(self, card: Card) -> bool:
        """A spell that becomes a permanent on resolution (RULE 608.3)."""
        # Playtest hybrid types (e.g. Instant Creature) still resolve as
        # their permanent type; the extra Instant type affects timing.
        return bool(card.is_creature or card.is_artifact or card.is_enchantment
                    or card.is_planeswalker or card.is_battle or card.is_land
                    or not (card.is_instant or card.is_sorcery))
    def cast_spell(
        self,
        player: Player,
        obj: GameObject,
        targets: Optional[list[Any]] = None,
        x: int = 0,
        cost: Optional[ManaCost] = None,
        target_groups: Optional[list[list[Any]]] = None,
        defer_cast_event: bool = False,
    ) -> StackItem:
        """Pay the cost, move the card to the stack (RULE 601).

        ``x`` is the announced value (RULE 601.2b) for a cost containing
        ``{X}``; ignored otherwise. ``cost`` lets the caller supply an already
        adjusted cost (X resolved, static reductions applied — RULE 601.2f);
        omitted, the printed cost is used. Timing/priority legality is enforced
        by the caller; this performs the mechanical cast. Raises ValueError if
        the mana cost can't be paid.

        ``target_groups``, when given, partitions ``targets`` per targeting
        effect — see `StackItem.target_groups`. Needed only when ``obj``
        carries 2+ *different* targeting effects; omitted (``None``), every
        effect reads ``targets`` directly, unchanged from before this existed.
        ``targets`` itself is derived as the flattened union when not given
        explicitly, so `check_ward` below and every other flat-``targets``
        consumer still sees every chosen target.
        """
        if player.id in self.state.epic_cast_prohibitions:
            raise ValueError("Epic prevents this player from casting spells")
        if obj.card.has_aftermath and obj.zone != Zone.GRAVEYARD:
            raise ValueError("Aftermath can only be cast from a graveyard")
        from ..physical_properties import cast_lines
        physical_lines = cast_lines(self.state, obj, player.id)
        if target_groups is not None and targets is None:
            targets = [t for group in target_groups for t in group]
        if cost is None:
            cost = self.mana_cost_of(obj.card)
            if cost.has_variable:
                cost = cost.with_x(x)
        from ..damage_division import prepare as prepare_damage_divisions
        announced_effects = prepare_damage_divisions(
            self._effects_for_spell(obj), targets, target_groups,
            getattr(obj, "_announced_damage_divisions", None), self.state,
        )
        # RULE 702.88a Rebound: cast from hand arms the "exile instead of
        # graveyard, then reopen a free-cast window next upkeep" behaviour
        # `resolve_top_of_stack` checks for below — recast later from that
        # same window (zone already EXILE here), Rebound doesn't repeat.
        obj.rebound_pending = obj.zone == Zone.HAND and self._has_rebound(obj)
        obj.was_cast_from_hand = obj.zone == Zone.HAND
        obj.was_cast_from_graveyard = obj.zone == Zone.GRAVEYARD  # RULE 601.2a (Ignite the Future's free-cast rider)
        # RULE 702.88b's own free-cast window (`ReboundFreeCastWindowEffect`)
        # — consumed the instant it's used, same "check, then discard" shape
        # `mana_wildcard_permission`'s per-card grant already uses.
        free_cast = (self.state.has_free_cast_permission(obj)
                     and self.state.resolution_play_choice is None)
        source_mana_spent = {}
        mana_payment_riders = []
        obj.colors_spent_to_cast = frozenset()
        obj.mana_spent_to_cast_treasure = 0
        obj.mana_spent_to_cast_by_source_subtype = {}
        obj.mana_spent_to_cast_creature = 0
        obj.mana_spent_to_cast_artifact = 0
        if free_cast and getattr(obj, "_splice_cost", None) is None:
            life_spent = 0
        else:
            allows_restriction = restriction_predicate_for_cast(obj, has_x=cost.has_variable)
            # RULE 605.1a "you may spend mana as though it were mana of any
            # color/type" (Mnemonic Betrayal-shaped), scoped to casting this
            # one exiled card — see `GameState.mana_wildcard_permission`.
            wildcard = (
                self.state.mana_wildcard_permission.get(obj.instance_id)
                or linked_exile.mana_wildcard(self.state, player, obj)
                or continuous.standing_mana_wildcard(self.state, player, obj)
            )
            # PAR-19: "Spend only mana produced by basic lands/creatures to
            # cast this spell." (Imperiosaur/Myr Superion) — a standing
            # restriction on the spell's own printed cost, bound onto the
            # object by `effect_binder.attach_to_object` as a plain
            # attribute (`GameObject.mana_source_kind_restriction`), same
            # "dynamic, getattr-read" convention `alt_cast_cost`/
            # `alt_cast_condition` already use.
            require_source_kind = getattr(obj, "mana_source_kind_restriction", None)
            # MEC-43: K'rrik, Son of Yawgmoth's standing "pay 2 life instead
            # of a {B} pip" permission (`continuous.life_for_mana_pip_color`).
            extra_life_color = continuous.life_for_mana_pip_color(self.state, player)
            if not player.mana_pool.can_pay(
                cost, life_available=player.life - getattr(obj, "_cast_pip_life_cost", 0),
                allows_restriction=allows_restriction, wildcard=wildcard,
                require_source_kind=require_source_kind, extra_life_color=extra_life_color,
            ):
                raise ValueError(f"{player.id} cannot pay for {obj.name}")
            # RULE 702.108a Converge: which colors actually paid for this
            # cast, including whatever colors happened to cover the generic
            # portion — `ManaPool.pay()` itself only tracks colors spent on
            # *constrained* pips (`_find_payment`'s own ``colored_spends``),
            # so this diffs the pool before/after instead of touching the
            # payment solver (`GameObject.colors_spent_to_cast`).
            pool_before = dict(player.mana_pool.pool)
            sources_before = {kind: sum(pool.values()) for kind, pool in player.mana_pool.pool_by_source.items()
                              if kind is not None}
            snow_before = sum(player.mana_pool.snow_pool.values())
            life_spent = player.mana_pool.pay(
                cost, life_available=player.life - getattr(obj, "_cast_pip_life_cost", 0),
                allows_restriction=allows_restriction, wildcard=wildcard,
                require_source_kind=require_source_kind, extra_life_color=extra_life_color,
            )
            obj.mana_spent_to_cast_by_source_subtype = dict(player.mana_pool.last_payment_by_source_subtype)
            mana_payment_riders = list(player.mana_pool.last_payment_riders)
            obj.colors_spent_to_cast = frozenset(
                color for color in _FIVE_COLORS
                if pool_before.get(color, 0) > player.mana_pool.pool.get(color, 0)
            )
            obj.mana_by_color_spent_to_cast = {
                mana_type: pool_before.get(mana_type, 0) - player.mana_pool.pool.get(mana_type, 0)
                for mana_type in _ADAMANT_MANA_TYPES
                if pool_before.get(mana_type, 0) > player.mana_pool.pool.get(mana_type, 0)
            }
            # MEC-43 round 3: the snow sibling of the Converge diff just
            # above (`GameObject.mana_spent_to_cast_snow`).
            obj.mana_spent_to_cast_snow = snow_before - sum(player.mana_pool.snow_pool.values())
            source_mana_spent = {
                kind: sources_before.get(kind, 0)
                      - sum(player.mana_pool.pool_by_source.get(kind, {}).values())
                      + player.mana_pool.last_payment_by_kind.get(kind, 0)
                for kind in sources_before.keys() | player.mana_pool.last_payment_by_kind.keys()
            }
            obj.mana_spent_to_cast_treasure = source_mana_spent.get("treasure", 0)
            obj.mana_spent_to_cast_creature = source_mana_spent.get("creature", 0) + source_mana_spent.get("artifact_creature", 0)
            # Every artifact source, Treasures included (Coin of Mastery's "for each mana from an artifact source spent to cast it").
            obj.mana_spent_to_cast_artifact = source_mana_spent.get("treasure", 0) + source_mana_spent.get("artifact", 0) + source_mana_spent.get("artifact_creature", 0)
        life_spent += getattr(obj, "_cast_pip_life_cost", 0)
        self.lose_life(player, life_spent, cause="cost")
        # The next-spell grant is consumed by casting, not by entry. Its
        # riders belong to this spell even if it changes controller later.
        for grant in self.state.next_spell_flash_grants:
            if grant.get('next_only', True) and continuous.next_spell_flash_grant_matches(self.state, grant, player.id, obj):
                for kind, amount in grant.get('entry_counters', {}).items():
                    obj.entry_bonus_counters[kind] = obj.entry_bonus_counters.get(kind, 0) + amount
                obj.cast_uncounterable |= bool(grant.get('cant_be_countered'))
        self.state.next_spell_flash_grants = [
            g for g in self.state.next_spell_flash_grants
            if not (g.get('next_only', True) and continuous.next_spell_flash_grant_matches(self.state, g, player.id, obj))
        ]
        # "The next spell you cast this turn costs {N} less" is used up by
        # this cast, whether or not the discount mattered (RULE 601.2f).
        continuous.consume_next_spell_cost_reductions(self.state, player.id, obj)
        from .. import undaunted
        undaunted.consume(self.state, player.id, obj)
        if free_cast:
            self.state.free_cast_instance_ids.discard(obj.instance_id)
            self.state.free_cast_permission_visits.pop(obj.instance_id, None)
            if obj.instance_id in self.state.free_cast_owner_loses_life_ids:
                # "…each player who owns a spell you cast this way loses life equal to its mana value." (Kefka)
                self.state.free_cast_owner_loses_life_ids.discard(obj.instance_id)
                self.lose_life(self.state.player_by_id(obj.owner_id), int(obj.mana_value or 0))
            self.state.free_cast_ignore_timing_instance_ids.discard(obj.instance_id)
            self._consume_free_cast_type_slot(obj)  # Aminatou's Augury: one cast per nonland card type
        # RULE 601.2b: remember the announced X on the object itself (not
        # just this ephemeral StackItem) — an "unless its controller pays
        # {X}" tied to *this* spell's own X (Logic Knot's Delve-adjacent
        # template) needs it after the spell has already left the stack.
        obj.x_paid = x
        # RULE 202.1/601.2h: how much mana was actually spent — 0 for a free
        # cast, otherwise the resolved value of the cost that was paid
        # (already X-resolved and reduction-adjusted by the caller).
        # `ManaCost.resolved_value`, not `converted_mana_cost` — the latter
        # deliberately keeps reporting 0 for `{X}` (RULE 202.3b's printed-
        # cost model), which would silently undercount an {X} spell's own
        # real spend (Mockingbird-shaped: "mana value <= the amount of mana
        # spent to cast this creature"). Read by the "if no mana was spent
        # to cast it" trigger family via the `SPELL_CAST` event's
        # ``mana_spent`` key below.
        obj.mana_spent_to_cast = 0 if free_cast and getattr(obj, "_splice_cost", None) is None else cost.resolved_value

        # RULE 601.2a: which zone the spell was cast *from* — snapshotted
        # before the move below, since by the time `SPELL_CAST` fires the
        # object already sits on the stack. "Whenever a player casts a spell
        # from their hand" (Possibility Storm) reads it as the event's
        # ``from_hand`` key.
        from_hand = obj.zone == Zone.HAND
        cast_from_zone = obj.zone.value if obj.zone is not None else None
        cast_from_incarnation = obj.zone_incarnation
        obj.cast_from_zone = cast_from_zone
        obj.cast_from_exile = obj.zone == Zone.EXILE
        continuous.recompute(self.state)
        obj.greatest_creature_power_as_cast = continuous.count_selector(
            self.state, player.id, "greatest_power_among_creatures_you_control", source=obj,
        )
        # RULE 702.35a: the only way to cast a madness-exiled card from exile is for its madness cost.
        obj.madness_cost_paid = bool(getattr(obj, "madness_exiled", False)) and obj.cast_from_exile
        obj.was_cast = True
        obj.cast_by_player_id = player.id
        # Zone-agnostic (not just hand/command) so an Adventure creature can
        # be cast from exile (RULE 716.3d) with no dedicated branch here.
        self._remove_from_current_zone(player, obj)
        obj.adventure_castable = False
        obj.controller_id = player.id
        if obj.prepared_source_id is not None:
            # RULE 723.3c: the source loses "prepared" the moment its
            # exiled copy becomes cast — not when the copy later resolves.
            source = self.state.find_object(obj.prepared_source_id)
            if source is not None:
                source.prepared = False
        obj.zone = Zone.STACK
        item = StackItem(
            kind="spell",
            controller_id=player.id,
            effects=announced_effects,
            obj=obj,
            description=obj.name,
            targets=targets,
            x=x,
            target_groups=target_groups,
        )
        item.mana_rider_commander_cast_count = player.commander_casts.get(obj.instance_id, 0) + int(cast_from_zone == Zone.COMMAND.value)
        item.mana_payment_riders = mana_payment_riders
        self.state.stack.append(item)
        self._note_crime(item)
        obj.cast_game_ordinal = self.state.note_spell_cast(player.id, obj.name)
        self.state.record_stat(
            player.id, "spell", cmc=obj.mana_value, name=obj.name
        )
        self._stage_cast_event(item,
            GameEvent(
                EventType.SPELL_CAST, player_id=player.id, card_id=obj.card.id, spell=obj.name,
                printed_rules_lines=physical_lines,
                instance_id=obj.instance_id, object_types=sorted(obj.type_words),
                # The face and status the spell was cast with (RULE 608.2h), for "the first <class> spell you cast each
                # turn" and cast limits (`game/spell_class.py`); the immutable `Card` is shared, not copied.
                cast_card=obj.card, cast_face_down=bool(getattr(obj, "face_down", False)),
                # "…for each other instant and sorcery spell you've cast before it this turn" (Thousand-Year Storm): the
                # tally *before* this cast, since the trigger resolves after later casts too (RULE 601.2, 707.10).
                prior_instant_sorcery_casts=sum(
                    1 for earlier in self.state.events_this_turn()
                    if earlier.type == EventType.SPELL_CAST and earlier.get("player_id") == player.id
                    and INSTANT_SORCERY_TYPE_WORDS & set(earlier.get("object_types") or ())),
                zone_incarnation=obj.zone_incarnation,
                mana_spent=obj.mana_spent_to_cast,
                colors_spent=sorted(obj.colors_spent_to_cast),
                creature_mana_spent=getattr(obj, "mana_spent_to_cast_creature", 0) or 0,
                mana_spent_by_source=source_mana_spent,
                from_hand=from_hand,
                # PAR-119: the zone the spell was cast from ("from your graveyard", "from anywhere other than your hand").
                from_zone=cast_from_zone,
                from_zone_incarnation=cast_from_incarnation,
                # RULE 723.3c: casting the exiled prepare-spell copy removes
                # its source's designation before cast triggers are checked.
                prepared_spell=obj.prepared_source_id is not None,
                # RULE 601.2a: cast from exile (Passionate Archaeologist's
                # granted "whenever you cast a spell from exile" trigger).
                from_exile=getattr(obj, "cast_from_exile", False),
                # "…where X is that spell's mana value" (Shark Typhoon-shaped
                # spell-cast payoffs) — read live off the event rather than
                # requiring a lookup back to a stack item that may have
                # already resolved and left the stack by the time a
                # triggered ability referencing it does.
                mana_value=ManaCost.from_card(obj.card).with_x(x).resolved_value,
                # "Whenever you cast a spell with {X} in its mana cost, create a
                # 0/0 Hydra token, then put X +1/+1 counters on it." (Zaxara, the
                # Exemplary) — its ruling: X is the cast spell's X. Carried on
                # the event so the trigger resolves with it (`_place_trigger`).
                x_paid=int(getattr(obj, "x_paid", 0) or 0),
                # "Whenever you cast a spell with {X} in its mana cost, …"
                # (Elementalist's Palette, the Quandrix {X}-first-spell
                # cluster, PAR-60) — read off the printed mana cost string
                # rather than whether an X was actually announced, so a
                # {0}-for-X cast still counts (RULE 107.3).
                has_x="{X}" in (getattr(obj.card, "mana_cost_string", "") or "").upper(),
                # "your first spell with {X} in its mana cost each turn"
                # (PAR-60) — true only for this player's first {X} cast this
                # turn; the tracker is bumped just below, after the event.
                first_x_spell=(
                    "{X}" in (getattr(obj.card, "mana_cost_string", "") or "").upper()
                    and player.id not in self.state.cast_x_spell_this_turn
                ),
                # "…with mana value, power, or toughness equal to the chosen
                # number…" (Talion, the Kindly Lord, MEC-43) — the spell's
                # own printed characteristics, read live off `GameObject.
                # power`/`toughness`'s existing off-battlefield fallback
                # (a stack-zoned object reports its printed P/T, `None` for
                # a noncreature spell, correctly never matching either).
                power=obj.power,
                toughness=obj.toughness,
                # "Whenever you cast a spell that targets one or more
                # permanents, incubate 2." (Tiller of Flesh) — RULE 608.2b.
                targets_a_permanent=_targets_a_permanent(targets),
                # RULE 603.2 / 608.2h: Dack's emblem remembers the cast's
                # original permanent targets, independently of later retargets.
                target_permanent_incarnations={
                    t.instance_id: t.zone_incarnation for t in (targets or [])
                    if isinstance(t, GameObject) and t.zone == Zone.BATTLEFIELD
                },
                target_instance_ids=_target_instance_ids(targets),
                target_player_ids=_target_player_ids(targets),
                # "Whenever you cast a spell with one or more targets, draw that many cards."
                # (Voracious Bibliophile) — RULE 115.1: how many targets were chosen.
                target_count=len([t for t in (targets or []) if t is not None]),
                targets_permanent_or_player=_targets_permanent_or_player(targets),
                # What `GameState`'s per-turn cast tallies (`turn_history`) read back.
                **_cast_history_traits(obj),
            ), defer_cast_event,
        )
        if not defer_cast_event:
            self._fire_expend_events(player, obj)
            self.check_ward(item, player)
            self._begin_opponent_targets(item)  # MEC-118
        return item

    def _stage_cast_event(self, item, event, deferred):
        from ..targeting import effects_target_specs, partition_targets
        if event.get("from_exile"):
            from ..durations import end_on_exile_cast
            end_on_exile_cast(self.state, event.get("instance_id"), event.get("from_zone_incarnation"))
        # RULE 611.3a: the newly cast stack object immediately receives
        # static keyword grants based on its completed mana payment.
        continuous.recompute(self.state)
        event.data["spell_stack_id"] = item.stack_id

        specs = effects_target_specs(item.effects)
        if any(spec.per_player or spec.any_number for spec in specs):
            groups = item.target_groups or partition_targets(specs, item.targets)
            if groups is None and len(specs) == 1:
                groups = [item.targets]
            if groups is not None:
                item.copy_target_roles = [
                    [dataclasses.replace(spec, per_player=None, scoped_player_id=target.controller_id)
                     if spec.per_player else spec]
                    for spec, group in zip(specs, groups) for target in group
                ]
        if deferred:
            item.pending_cast_event = event
            item.deferred_ward_triggers = self.check_ward(
                item, self.state.player_by_id(item.controller_id), defer_stack=True,
            )
        else:
            from ..mana_spend_riders import apply_cast_riders
            apply_cast_riders(self, item, event)
            self.state.fire_event(event)

    def _finish_cast_announcement(self, item):
        """RULE 601.2i: casting triggers see the battlefield after costs."""
        event = item.pending_cast_event
        if event is None:
            return
        item.pending_cast_event = None
        player = self.state.player_by_id(item.controller_id)
        obj = item.obj
        if obj.sacrificed_cost_count:
            self.state.fire_event(GameEvent(EventType.CAST_COST_PAID, player_id=player.id,
                controller_id=player.id, instance_id=obj.instance_id, stack_id=item.stack_id,
                sacrificed_count=obj.sacrificed_cost_count))
        from ..mana_spend_riders import apply_cast_riders
        apply_cast_riders(self, item, event)
        self.state.fire_event(event)
        self._fire_expend_events(player, obj)
        living = {p.id for p in self.state.living_players()}
        self.state.stack.extend(ward for ward in item.deferred_ward_triggers if ward.controller_id in living)
        item.deferred_ward_triggers = []
        self._begin_opponent_targets(item)  # MEC-118: the chosen opponent picks their targets now

    def _fire_expend_events(self, player: Player, obj: GameObject) -> None:
        """RULE 700.14: fire one `EXPEND` per N this payment crossed.

        The running total is read back off the turn's `SPELL_CAST` events (which
        already include this cast), so no separate counter can drift. A player
        expends N when the total *before* this payment was below N and is at
        least N after it, i.e. N in (before, after].
        """
        spent = int(obj.mana_spent_to_cast or 0)
        if spent <= 0:
            return
        after = int(self.state.mana_spent_on_spells_this_turn.get(player.id, 0))
        before = after - spent
        # The interval is finite (bounded by the mana actually paid).  Do not
        # cap it at today's printed thresholds: RULE 700.14 defines arbitrary
        # N, and future/custom cards must be able to listen above 8 as well.
        for amount in range(before + 1, after + 1):
            self.state.fire_event(
                GameEvent(
                    EventType.EXPEND, player_id=player.id, amount=amount,
                    spell=obj.name, instance_id=obj.instance_id,
                )
            )

    #: The nonland card types a type-slot free cast (Aminatou's Augury) hands out one cast apiece for (RULE 205.2a).
    FREE_CAST_SLOT_TYPES: tuple[str, ...] = ("artifact", "battle", "creature", "enchantment", "instant", "planeswalker", "sorcery")

    def _consume_free_cast_type_slot(self, obj: GameObject) -> None:
        """Spend a type slot for a free-cast pool card being cast now ("for each nonland card type, you may cast a
        spell of that type" — Aminatou's Augury): the spell uses one of its own types' still-open slots, and every other
        card in the pool that no longer has an open slot of any of its types loses its free cast."""
        for pool in list(self.state.free_cast_type_pools):
            if obj.instance_id not in pool["ids"]:
                continue
            own = [t for t in self.FREE_CAST_SLOT_TYPES if getattr(obj.card, f"is_{t}", False) and t in pool["slots"]]
            if own:
                pool["slots"].discard(own[0])
            pool["ids"].discard(obj.instance_id)
            for other_id in list(pool["ids"]):
                other = self.state.find_object(other_id)
                if other is None or not any(
                    getattr(other.card, f"is_{t}", False) for t in pool["slots"]
                ):
                    pool["ids"].discard(other_id)
                    self.state.free_cast_instance_ids.discard(other_id)
                    self.state.temp_play_permissions.pop(other_id, None)

    def cast_without_paying(
        self,
        player: Player,
        obj: GameObject,
        targets: Optional[list[Any]] = None,
        target_groups: Optional[list[list[Any]]] = None,
        defer_cast_event: bool = False,
    ) -> StackItem:
        """Cast a card *without paying its mana cost* (RULE 118.9 / 601.3b).

        The free-cast half of the cast/put/draw split: unlike a "put onto the
        battlefield" (a direct zone change, no stack), this is a real cast —
        the card goes on the **stack** and resolves normally (a permanent ends
        up on the battlefield firing `ENTERS_BATTLEFIELD`, an instant/sorcery
        applies its effects then hits the graveyard). It fires `SPELL_CAST`
        with ``free=True`` so a "when you cast" trigger still sees it.

        Reusable by every free-cast mechanic — cascade, discover, "you may
        cast it without paying its mana cost", suspend — from whatever zone
        the card currently sits in (hand, exile, library, graveyard).

        ``target_groups`` partitions ``targets`` per targeting effect exactly
        as in `cast_spell` — a free cast of a two-requirement spell is still
        a cast of that spell.
        """
        if player.id in self.state.epic_cast_prohibitions:
            raise ValueError("Epic prevents this player from casting spells")
        if obj.card.has_aftermath and obj.zone != Zone.GRAVEYARD:
            raise ValueError("Aftermath can only be cast from a graveyard")
        from ..physical_properties import cast_lines
        physical_lines = cast_lines(self.state, obj, player.id)
        if target_groups is not None and targets is None:
            targets = [t for group in target_groups for t in group]
        from_hand = obj.zone == Zone.HAND
        cast_from_zone = obj.zone.value if obj.zone is not None else None
        cast_from_incarnation = obj.zone_incarnation
        obj.cast_from_zone = cast_from_zone
        obj.was_cast_from_hand = obj.zone == Zone.HAND
        obj.rebound_pending = obj.was_cast_from_hand and self._has_rebound(obj)
        obj.cast_from_exile = obj.zone == Zone.EXILE
        continuous.recompute(self.state)
        obj.greatest_creature_power_as_cast = continuous.count_selector(
            self.state, player.id, "greatest_power_among_creatures_you_control", source=obj,
        )
        obj.madness_cost_paid = bool(getattr(obj, "madness_exiled", False)) and obj.cast_from_exile
        obj.was_cast = True
        obj.cast_by_player_id = player.id
        # RULE 702.174a: a cast that pays no additional costs promises no gift (and must not
        # inherit the promise of an earlier cast of the same card).
        obj.gift_promised = False
        obj.gift_recipient_id = None
        # RULE 400.7: a used free-cast window cannot follow the spell to a later visit.
        self.state.free_cast_instance_ids.discard(obj.instance_id)
        self.state.free_cast_permission_visits.pop(obj.instance_id, None)
        self._remove_from_current_zone(player, obj)
        obj.zone = Zone.STACK
        self._consume_free_cast_type_slot(obj)
        # RULE 108.4 / 601.2f: whoever casts the spell controls it (and the
        # permanent it may become). Usually a no-op — a free cast is nearly
        # always of the caster's own card — but not when casting a card out
        # of *another* player's graveyard/exile (Memory Vampire, Mnemonic
        # Betrayal), where ``owner_id`` stays that other player but control
        # passes to ``player``.
        obj.controller_id = player.id
        # RULE 202.1: a free cast spends no mana at all — the "if no mana was
        # spent to cast it" family (Lavinia/Boromir) keys off this rather
        # than ``free``, since a *paid* cast can also come to 0 (see
        # `EventType.SPELL_CAST`).
        obj.mana_spent_to_cast = 0
        obj.mana_spent_to_cast_by_source_subtype = {}
        if obj.instance_id in self.state.free_cast_owner_loses_life_ids:
            self.state.free_cast_owner_loses_life_ids.discard(obj.instance_id)
            self.lose_life(self.state.player_by_id(obj.owner_id), int(obj.mana_value or 0))
        item = StackItem(
            kind="spell",
            controller_id=player.id,
            effects=self._effects_for_spell(obj),
            obj=obj,
            description=obj.name,
            targets=targets,
            target_groups=target_groups,
        )
        self.state.stack.append(item)
        self._note_crime(item)
        obj.cast_game_ordinal = self.state.note_spell_cast(player.id, obj.name)
        self._stage_cast_event(item,
            GameEvent(
                EventType.SPELL_CAST,
                printed_rules_lines=physical_lines,
                player_id=player.id,
                card_id=obj.card.id,
                spell=obj.name,
                instance_id=obj.instance_id,
                object_types=sorted(obj.type_words),
                free=True,
                mana_spent=0,
                from_hand=from_hand,
                # PAR-119: the zone the spell was cast from ("from your graveyard", "from anywhere other than your hand").
                from_zone=cast_from_zone,
                from_zone_incarnation=cast_from_incarnation,
                # RULE 601.2a: cast from exile (Passionate Archaeologist's
                # granted "whenever you cast a spell from exile" trigger).
                from_exile=getattr(obj, "cast_from_exile", False),
                # See the matching comment on `cast_spell`'s own SPELL_CAST
                # firing — a free cast is still a cast (RULE 601.2f/118.9)
                # for Talion, the Kindly Lord's own "whenever an opponent
                # casts a spell with mana value, power, or toughness equal
                # to the chosen number" purposes.
                power=obj.power,
                toughness=obj.toughness,
                has_x="{X}" in (getattr(obj.card, "mana_cost_string", "") or "").upper(),
                first_x_spell=(
                    "{X}" in (getattr(obj.card, "mana_cost_string", "") or "").upper()
                    and player.id not in self.state.cast_x_spell_this_turn
                ),
                targets_a_permanent=_targets_a_permanent(targets),
                target_instance_ids=_target_instance_ids(targets),
                target_player_ids=_target_player_ids(targets),
                # "Whenever you cast a spell with one or more targets, draw that many cards."
                # (Voracious Bibliophile) — RULE 115.1: how many targets were chosen.
                target_count=len([t for t in (targets or []) if t is not None]),
                targets_permanent_or_player=_targets_permanent_or_player(targets),
                # What `GameState`'s per-turn cast tallies (`turn_history`) read back.
                **_cast_history_traits(obj),
            ), defer_cast_event,
        )
        if not defer_cast_event:
            self.check_ward(item, player)
            self._begin_opponent_targets(item)  # MEC-118
        return item
    def _note_graveyard_exit(self, obj: GameObject) -> None:
        """Record a card leaving its owner's graveyard before it becomes new.

        This is called from the one zone-removal choke point, covering casts,
        reanimation, exile, shuffle-in and any future route using it.
        """
        card = {
            "instance_id": obj.instance_id,
            "mana_value": int(getattr(obj, "mana_value", 0) or 0),
            "owner_id": obj.owner_id,
            "graveyard_owner_id": obj.owner_id,
            # "one or more **creature** cards leave your graveyard" (PAR-119) — the
            # card's types as it last existed there (RULE 603.10, look back in time).
            "object_types": sorted(obj.type_words),
        }
        # RULE 603.3f per-turn tracker for "if a card left your graveyard
        # this turn" intervening-ifs (reset each `begin_turn`).
        self.state.cards_left_graveyard_this_turn.add(obj.owner_id)
        self.state.note_graveyard_exit(card)

    def _remove_from_current_zone(self, player: Player, obj: GameObject) -> None:
        """Pull ``obj`` out of whichever zone currently holds it.

        Checks *every* player's zones, not just ``player``'s own — usually
        the same thing (a card sits in its owner's zone, and ``player`` is
        that owner), but not always: a Ragavan/Mnemonic Betrayal-shaped
        temp play/cast permission (`exile_with_play_permission`/
        `exile_graveyard_with_cast_permission`) can let ``player`` cast a
        card actually sitting in a *different* player's exile zone (RULE
        400.3: a card's zone is keyed by its owner, not by whoever currently
        has permission to play it).

        RULE 400.7: leaving its zone also turns a face-down exiled card
        (Beseech the Mirror) face up — nothing stays face down across a zone
        change, and this is the one point every cast path funnels through.
        """
        obj.face_down_in_exile = False
        obj.face_down_exile_viewers_explicit = False
        obj.face_down_exile_viewers.clear()
        if obj.zone == Zone.EXILE:
            obj.hideaway_incarnation += 1
        obj.hideaway_source_id = None
        left_graveyard = obj.zone == Zone.GRAVEYARD
        if left_graveyard:
            self.state.temp_graveyard_cast_permissions.pop(obj.instance_id, None)
            self.state.temp_graveyard_cast_permission_visits.pop(obj.instance_id, None)
        for candidate in self.state.players:
            if obj in candidate.sideboard:
                candidate.sideboard.remove(obj)
                return
            for cards in candidate.zones.values():
                if obj in cards:
                    cards.remove(obj)
                    if left_graveyard:
                        self._note_graveyard_exit(obj)
                    return
        if obj in self.state.battlefield:
            self.state.remove_from_battlefield(obj)
    def _attachment_kind(self, obj: GameObject) -> Optional[str]:
        """The attachment family this object uses (Aura/Equipment/etc.)."""
        if not hasattr(obj, "parametric_keywords"):
            return None
        keywords = obj.parametric_keywords or {}
        for name in ("enchant", "equip", "fortify", "reconfigure"):
            if name in keywords:
                return name
        # RULE 301.5 / 704.5n (ENG-68): an Equipment that has no printed Equip (a Clue made an Equipment by Armed with Proof)
        # still attaches only as an Equipment: while the type is there it follows the equip rules, and once it is lost
        # (a creature now, or the source left) the kind is None, so the attachment is illegal and falls off.
        if obj.has_subtype("equipment"):
            return "equip"
        return None
    def _attachment_legal(
        self, obj: GameObject, target: Any, check_control: bool = True, allow_planeswalker: bool = False,
    ) -> bool:
        """Whether ``obj`` can legally attach to ``target`` (basic MVP rules).

        ``check_control`` is the "creature you control" half of equip/reconfigure/fortify. RULE 301.5b
        says control of the creature matters *only when the ability is activated and when it resolves*,
        and 301.5d that changing control of either permanent doesn't detach anything — so the state-
        based re-check (`_revalidate_attachments`) and a spell or ability that attaches an Equipment
        (Magnetic Theft — "attach target Equipment to target creature", PAR-135) both pass ``False``;
        only the equip-style activation keeps the default. An Aura's own "enchant creature you control"
        is its restriction, not the equip family's, and is always checked."""
        kind = self._attachment_kind(obj)
        # RULE 303.4a/702.5: a Curse Aura's ``Enchant player`` target is a
        # player, not a permanent. Its attachment identity is the stable
        # player id (parallel to a permanent's instance id); unlike a normal
        # Aura host it has no protection/phase/type state to re-check.
        if isinstance(target, Player):
            quality = str(((obj.parametric_keywords or {}).get("enchant") or {}).get(
                "quality", ""
            )).strip().lower()
            # "Enchant opponent" (Tenuous Truce) narrows the same player host to someone other than the Aura's
            # controller.
            player_ok = quality == "player" or (quality == "opponent" and target.id != obj.controller_id)
            # RULE 702.16d/e (MEC-193): a player with protection from the Aura's quality (everything, one player, "each
            # of your opponents") can't be enchanted by it; re-checked as an SBA (704.5m), so an Aura already attached
            # to a player who then gains protection is put into the graveyard.
            return (kind == "enchant" and player_ok and not target.has_lost
                    and not continuous.player_protected_from_source(self.state, target, obj))
        if target not in self.state.permanents():
            return False  # RULE 702.26c: can't attach to a phased-out permanent
        if target.is_battle:
            # RULE 310.9: a battle can't be attached to, full stop. The
            # equip/reconfigure branches below already exclude it by
            # requiring a creature; this is what stops a broadly-worded Aura
            # ("enchant permanent") from landing on one.
            return False
        if kind is None:
            return False
        if is_protected_from(target, obj) and not (
            kind == "enchant" and getattr(obj, "_protection_self_exempt", False)
        ):
            # RULE 702.16c/d: protection from ``obj``'s stated quality means
            # ``target`` can't be enchanted/equipped/fortified by it — checked
            # here rather than only at target-selection time so a permanent
            # that *gains* protection after ``obj`` is already attached is
            # caught by the RULE 704.5m/n re-validation in
            # `_revalidate_attachments`. RULE 702.16n/p's own carve-out
            # ("This effect doesn't remove this Aura.") is the
            # `_protection_self_exempt` exception below it.
            return False
        if kind == "equip":
            # RULE 301.5b/702.6a: "target creature you control" — control
            # of the creature matters both when the ability is activated
            # and when it resolves, which is why this is re-checked here
            # rather than only at offer time (`targeting.legal_targets`).
            # Only the Equipment's own controller may activate its equip
            # ability (RULE 301.5d), so that's the controller who must
            # match — not necessarily the target's *owner*.
            # RULE 702.6e-style variants ("Equip planeswalker {1}"): the planeswalker is no creature until the Equipment
            # that makes it one is attached, so the ability itself widens the target (``allow_planeswalker``); a
            # permanent already attached is a creature through that Equipment's own static, which keeps it legal on
            # the RULE 704.5n re-check.
            if obj.is_creature and obj.has_subtype("equipment"):
                return False  # RULE 301.5c: an Equipment that is also a creature can't be attached (Reconfigure is its own kind)
            is_host = target.is_creature or (allow_planeswalker and target.is_planeswalker)
            return is_host and (not check_control or target.controller_id == obj.controller_id)
        if kind == "reconfigure":
            # RULE 702.151a: "another target creature you control."
            return (
                target.is_creature
                and (not check_control or target.controller_id == obj.controller_id)
                and target is not obj
            )
        if kind == "fortify":
            # RULE 702.67a: "target land you control."
            return target.is_land and (not check_control or target.controller_id == obj.controller_id)
        if kind == "enchant":
            enchant_params = (obj.parametric_keywords or {}).get(kind) or {}
            quality = str(enchant_params.get("quality", "")).strip().lower()
            # RULE 303.4c/704.5m (bug report, 2026-09-04, same gap as
            # `targeting.legal_targets`' own enchant dispatch): "Enchant
            # creature you control"/"… you don't control"/"… an opponent
            # controls" is a real attachment restriction, re-checked here
            # too so an Aura whose enchanted permanent's controller changes
            # after attachment (a control-magic effect, say) correctly
            # becomes illegally attached and falls off via SBA, not just
            # rejected at the original target-selection offer.
            enchant_controller = enchant_params.get("controller")
            if enchant_controller == "you" and target.controller_id != obj.controller_id:
                return False
            if enchant_controller == "not_you" and target.controller_id == obj.controller_id:
                return False
            if not quality or quality in {"permanent", "anything"}:
                return True
            non_subtype = enchant_non_subtype_predicate(quality) or enchant_union_predicate(quality)
            if non_subtype is not None:
                # RULE 702.5 / 704.5m (PAR-323): "Enchant non-Wall creature", "Enchant artifact or non-Aura enchantment"
                return non_subtype(target)
            if quality == "creature":
                return target.is_creature
            if quality == "artifact":
                return target.is_artifact
            if quality == "enchantment":
                return target.is_enchantment
            if quality == "land":
                return target.is_land
            if quality == "planeswalker":
                return target.is_planeswalker
            return True
        return True
    def attach_to_target(
        self, obj: GameObject, target: Any, check_control: bool = True, allow_planeswalker: bool = False,
    ) -> bool:
        """Attach an Aura/Equipment-like object to a legal target (RULE 303/301.5).

        ``check_control=False`` is an effect attaching it outside the equip ability — see
        `_attachment_legal`. ``allow_planeswalker`` is a planeswalker-equip ability's own reach ("Equip planeswalker
        {1}", Luxior)."""
        if not self._attachment_legal(obj, target, check_control, allow_planeswalker):
            return False
        attached_to = target.id if isinstance(target, Player) else target.instance_id
        changed = obj.attached_to != attached_to
        if changed:
            # RULE 613.7e / 701.3c: becoming attached gives the attachment
            # a new timestamp; attaching to its current host changes nothing.
            obj.timestamp = self.state.next_timestamp()
        obj.attached_to = attached_to
        if changed:
            obj.attachment_generation += 1
            self._attachment_event(obj, target)
        return True

    def _attach_to_stack_spell(self, aura: GameObject, item: StackItem) -> bool:
        """Attach an Aura whose quality is "Enchant <types> spell on the stack" to that spell (RULE 303.4 / 702.5a, MEC-180).

        A spell is no permanent, so `_attachment_legal` never applies; the host's identity is its card's stable
        ``instance_id`` (the same field every other host uses), and it stays legal exactly while the card is still a
        spell on the stack (`_illegal_attachment_actions`). Fires `ATTACHED_TO_SPELL`, the trigger event of "when ~
        becomes attached to an instant or sorcery"."""
        from ..targeting import _spell_matches_filter, enchant_stack_spell_filter

        spell = item.obj
        quality = str(((aura.parametric_keywords or {}).get("enchant") or {}).get("quality", ""))
        spell_filter = enchant_stack_spell_filter(quality)
        if (spell_filter is None or item not in self.state.stack or item.kind != "spell" or spell is None
                or (spell_filter and not _spell_matches_filter(spell, spell_filter, self.state))):
            return False
        changed = aura.attached_to != spell.instance_id
        if changed:
            # RULE 613.7e / 701.3c: becoming attached gives the attachment a new timestamp.
            aura.timestamp = self.state.next_timestamp()
        aura.attached_to = spell.instance_id
        if changed:
            aura.attachment_generation += 1
            self.state.fire_event(GameEvent(EventType.ATTACHED_TO_SPELL,
                instance_id=aura.instance_id, controller_id=aura.controller_id,
                attachment_incarnation=aura.zone_incarnation,
                target_id=spell.instance_id, target_incarnation=spell.zone_incarnation,
                attachment_generation=aura.attachment_generation))
        return True

    def _attachment_event(self, obj, target):
        # RULE 701.3b / 603.2: attaching to the existing host is no event.
        if isinstance(target, GameObject):
            self.state.fire_event(GameEvent(EventType.ATTACHED_TO_PERMANENT,
                instance_id=obj.instance_id, controller_id=obj.controller_id,
                attachment_incarnation=obj.zone_incarnation,
                target_id=target.instance_id, target_incarnation=target.zone_incarnation,
                attachment_generation=obj.attachment_generation))
        if getattr(target, "is_creature", False):
            self.state.fire_event(GameEvent(EventType.ATTACHED_TO_CREATURE,
                instance_id=obj.instance_id, controller_id=obj.controller_id,
                target_id=target.instance_id, target_incarnation=target.zone_incarnation,
                attachment_generation=obj.attachment_generation))

    def _begin_bestow(self, obj: GameObject) -> None:
        """RULE 702.103b: reshape ``obj`` into a bestowed Aura spell — an
        Aura enchantment that gains "enchant creature" and stops being a
        creature (`GameObject.bestowed` → `is_creature` False, RULE
        702.103d). The synthetic ``parametric_keywords["enchant"]`` entry
        is what every existing Aura code path keys off (attachment kind,
        `targeting.spell_target_specs`, the resolve-time attach), so nothing
        downstream needs a bestow special case. Undone by `_end_bestow`.
        """
        obj.bestowed = True
        obj.parametric_keywords = {
            **(obj.parametric_keywords or {}),
            "enchant": {"quality": "creature", "bestow": True},
        }

    def _end_bestow(self, obj: GameObject) -> None:
        """RULE 702.103e/f: ``obj`` ceases to be bestowed — it stops being
        an Aura and is a creature again, staying on the battlefield. Removes
        only the synthetic "enchant" entry `_begin_bestow` added (a real
        Aura card never carries Bestow, so this can't strip a printed one).
        """
        obj.bestowed = False
        enchant = (obj.parametric_keywords or {}).get("enchant")
        if isinstance(enchant, dict) and enchant.get("bestow"):
            obj.parametric_keywords.pop("enchant", None)
    def _detach_attachments_from(self, host: GameObject) -> None:
        """Unattach permanents attached to ``host`` when it leaves the battlefield.

        RULE 704.5m: an Aura not attached to a legal object goes to its
        owner's graveyard. RULE 704.5n: an Equipment or Fortification (which
        includes a Reconfigure permanent acting as one, RULE 702.151b) merely
        becomes unattached and remains on the battlefield.
        """
        for attached in list(self.state.permanents()):
            if attached.attached_to != host.instance_id:
                continue
            attached.attached_to = None
            if getattr(attached, "is_licid_aura", False):
                # MEC-47: a Licid whose host left — clear the flag so its
                # `for_as_long_as` type-change static self-sweeps and a
                # later reanimation comes back a plain creature.
                attached.is_licid_aura = False
            if getattr(attached, "bestowed", False):
                # RULE 702.103f: a bestowed Aura that becomes unattached
                # ceases to be bestowed and stays on the battlefield as a
                # creature — the exception to RULE 704.5m below.
                self._end_bestow(attached)
            elif self._attachment_kind(attached) == "enchant":
                self._move_to_graveyard(attached)
    def _illegal_attachment_actions(self) -> list:
        """RULE 704.5m/n: the SBA actions for every permanent whose attachment has become
        illegal since it was attached. The ordinary departure helper may
        already have detached it; zone moves that do not use that helper
        are still caught by this same RULE 704.5m/n scan.

        Checked against the same `_attachment_legal` an initial attach uses, so any new legality
        rule added there (protection, quality, control) is re-validated here for free. Returns
        every such action found in the current state (RULE 704.3); `_sba_apply` performs them."""
        from .sba_mixin import SbaAction

        found: list[SbaAction] = []
        for attached in self.state.permanents():
            host_id = attached.attached_to
            if host_id is None:
                continue
            player_host = next((p for p in self.state.players if p.id == host_id), None)
            if player_host is not None:
                if self._attachment_legal(attached, player_host, check_control=False):
                    continue
                found.append(SbaAction(
                    attached, lambda a=attached: self._unattach_illegal(a, player_host=True),
                    departs=self._attachment_kind(attached) == "enchant",
                ))
                continue
            host = self._object_by_instance_id(host_id)
            if host is None or host not in self.state.battlefield:
                quality = str(((attached.parametric_keywords or {}).get("enchant") or {}).get(
                    "quality", ""
                )).strip().lower()
                if (host is not None and host.zone == Zone.GRAVEYARD
                        and quality.endswith("card in a graveyard")):
                    continue  # RULE 303.4: this Aura's enchant quality names a card there.
                if quality.endswith(ENCHANT_STACK_SPELL_SUFFIX):
                    # RULE 303.4 / 702.5a: this Aura enchants a spell, legal while it is still on the stack (the
                    # reverse lookup above does not search the stack).
                    spell_host = self.state.find_object(host_id)
                    if (spell_host is not None and spell_host.zone == Zone.STACK
                            and any(i.obj is spell_host for i in self.state.stack)):
                        continue
                # RULE 704.5m/n: an attachment cannot remain on an object
                # that has left, including a direct exile zone move.
                found.append(SbaAction(
                    attached, lambda a=attached: self._unattach_illegal(a),
                    departs=not getattr(attached, "bestowed", False)
                    and self._attachment_kind(attached) == "enchant",
                ))
                continue
            if host.phased_out:
                # RULE 702.26g: phasing does not unattach the relationship.
                continue
            if self._attachment_legal(attached, host, check_control=False):
                continue
            bestowed = getattr(attached, "bestowed", False)
            found.append(SbaAction(
                attached, lambda a=attached: self._unattach_illegal(a),
                departs=not bestowed and self._attachment_kind(attached) == "enchant",
            ))
        return found

    def _unattach_illegal(self, attached, player_host: bool = False) -> None:
        """Apply one RULE 704.5m/n un-attachment found by `_illegal_attachment_actions`."""
        attached.attached_to = None
        if player_host:
            if self._attachment_kind(attached) == "enchant":
                self._move_to_graveyard(attached)
            return
        if getattr(attached, "bestowed", False):
            # RULE 702.103f: an exception to RULE 704.5m — the bestowed
            # Aura becomes unattached and stays on the battlefield as a
            # creature rather than being put into its owner's graveyard.
            self._end_bestow(attached)
            return
        if getattr(attached, "is_licid_aura", False):
            # MEC-47: a Licid whose host left is an Aura attached to
            # nothing → owner's graveyard (RULE 704.5m). Clear the flag
            # so its `for_as_long_as` type-change static self-sweeps and
            # a later reanimation comes back a plain creature.
            attached.is_licid_aura = False
        if self._attachment_kind(attached) == "enchant":
            self._move_to_graveyard(attached)  # RULE 704.5m
        # RULE 704.5n: Equipment/Fortification just unattaches
    @staticmethod
    def _effects_for_spell(obj: GameObject) -> list[Any]:
        """Effects a spell applies when it resolves.

        For a permanent spell this is empty (resolving just puts it onto
        the battlefield); instants/sorceries carry their oracle-derived
        effects here once oracle-text parsing exists (docs/07 PART 5). The
        game object's own ``static_effects`` list is used as a hook so
        tests/fixtures can attach behavior without a parser yet.
        """
        effects = [*getattr(obj, "_announced_division_effects", getattr(obj, "spell_effects", [])),
                   *getattr(obj, "_splice_effects", [])]
        if "cipher" in obj.intrinsic_keywords and not getattr(obj, "is_copy", False):
            from ..effects.cipher import EncodeCipherEffect

            effects.append(EncodeCipherEffect(source=obj))
        return effects

    @continuations.choice("harmonize_payment", answer=continuations.ANSWER_STR, rule="702.180")
    def _resume_harmonize_payment(self, choice, answer):
        from ..game_engine import GameEngine

        params = self.state.pending_harmonize_cast
        self.state.pending_harmonize_cast = None
        if params is None or answer == "decline":
            return
        selected = next((option for option in choice["options"] if option["id"] == answer), None)
        source = self.state.find_object(choice["source_id"])
        player = self.state.player_by_id(choice["player_id"])
        if selected is None or source is None or source.zone_incarnation != choice["source_visit"]:
            return
        picks = []
        if answer != "none":
            creature = self.state.find_object(int(answer))
            if creature is None or creature.zone_incarnation != selected["visit"]:
                return
            picks.append(creature.instance_id)
        params["tap_choices"] = picks
        GameEngine(self.state, rules=self).cast_spell(player, source, **params)

    @continuations.choice("craft_materials", answer=continuations.ANSWER_STR, rule="702.167")
    def _resume_craft_materials(self, choice, answer):
        from ..craft import offer_materials
        from ..game_engine import GameEngine

        if answer == "decline":
            return
        source = self.state.find_object(choice["source_id"])
        player = self.state.player_by_id(choice["player_id"])
        if source is None or source.zone_incarnation != choice["source_visit"]:
            return
        index = choice["ability_index"]
        abilities = source.activated_abilities + source.granted_activated_abilities
        if not 0 <= index < len(abilities) or abilities[index].cost.craft_materials is None:
            return
        if answer not in {option["id"] for option in choice["options"]}:
            raise ValueError("Choose a listed Craft material")
        picks = list(choice["picks"])
        if answer != "done":
            picks.append(int(answer))
        for instance_id in picks:
            obj = self.state.find_object(instance_id)
            if obj is None or obj.zone_incarnation != choice["visits"].get(str(instance_id)):
                return
        if answer == "done":
            GameEngine(self.state, rules=self).activate_ability(player, source, index, tap_choices=picks)
        else:
            offer_materials(self, player, source, index, abilities[index].cost.craft_materials, picks)

    @continuations.choice("aura_swap", answer=continuations.ANSWER_STR, rule="702.65")
    def _resume_aura_swap(self, choice, answer):
        from ..effects.aura_swap import options_for

        player = self.state.player_by_id(choice["player_id"])
        source = self.state.find_object(choice["source_id"])
        if source is None or source.zone_incarnation != choice["visit"]:
            return
        incoming = options_for(self, player, source).get(answer)
        if incoming is None:
            return
        host = self.state.find_object(source.attached_to)
        # RULE 701.12e: the incoming Aura is attached as it enters.
        with self.state.simultaneous():
            self.return_to_hand(source)
            self.return_from_graveyard(incoming, "battlefield", controller_id=player.id, attach_to=host)

    @continuations.choice("cipher_encode", answer=continuations.ANSWER_STR, rule="702.99")
    def _resume_cipher_encode(self, choice, answer):
        source = self.state.pending_cipher_source
        self.state.pending_cipher_source = None
        if source is None or source.zone != Zone.STACK or answer not in choice["visits"]:
            return
        host = self.state.find_object(int(answer))
        if (host is None or host not in self.state.permanents() or not host.is_creature
                or host.controller_id != choice["player_id"] or host.zone_incarnation != choice["visits"][answer]):
            return
        self.exile(source)
        if source.zone == Zone.EXILE:
            source.cipher_encoded_on = (host.instance_id, host.zone_incarnation)

    @staticmethod
    def _substitute_x(effects: list[Any], x: int) -> None:
        """Replace the ``"x"``/``"-x"`` sentinel amount/count/power/
        toughness on any of ``effects`` with the spell/ability's actually-
        announced {X} (RULE 107.3c/601.2b) — ``"-x"`` is its negation, for
        an X-scaled *debuff* whose X isn't itself negative (Toxic Deluge's
        "All creatures get -X/-X", where X comes from an ``additional_cost``
        life payment, not a mana ``{X}``, but is threaded through the exact
        same ``obj.x_paid``/`StackItem.x` mechanism regardless).
        ``"twice_x"`` is "twice X" (2 × the announced X).
        ``"half_x_up"``/``"half_x_down"`` are the division-of-X sentinels
        (Contaminated Drink's "you get half X rad counters, rounded up") —
        no real card needs a plain (non-X) division yet, so this only
        covers the {X}-scaled case. ``"kicker_x"`` (PAR-17) is a
        *different* X — Kicker's own announced ``{X}`` (PAR-7's
        `GameObject.kicker_x_paid`), read off the effect's own ``source``
        rather than this stack item's ``x`` param, since a triggered
        ability's "if it was kicked, put X counters on it" was never
        itself cast/activated for X — only Kicker's separate cost was.

        Mirrors `_apply_entry_counters`'s ``is_x``-flag idiom, just generic
        over every one-shot effect's magnitude field instead of one
        hand-authored counter clause — a real int param never equals the
        literal string ``"x"``/``"-x"``, so this can't misfire on an
        unrelated ``amount``/``count``/``power``/``toughness`` value.

        Also walks a ``filter``/``criteria`` dict attribute (`DestroyEffect`/
        `ExileEffect`'s mass-wipe filter, `SearchLibraryEffect`'s search
        criteria) for an ``"x"``/``"-x"``/``"source_x_paid"``/
        ``"colors_spent_to_cast"`` sentinel on its own ``max_mana_value``/
        ``min_mana_value`` key — "destroy all creatures with mana value X
        or less" (Meltdown), "search your library for a creature card with
        mana value X or less" (Green Sun's Zenith/Chord of Calling/Finale
        of Devastation), and RULE 702.108a Converge's own count (Bring to
        Light, MEC-41) all need the substitution one level deeper than a
        plain effect attribute, which the per-``attr`` loop
        below can't reach on its own.

        Unwraps a `ConditionalEffect` (RULE 702.33b's "if it was kicked, …"
        wrapper) to reach the magnitude field on its ``inner`` effect —
        the wrapper itself never carries one, so without this an
        X-scaled inner effect's sentinel would never actually get
        substituted (caught by an execute-level test, not the parse-level
        ones: PAR-17's "if it was kicked, draw X cards" left `DrawCardEffect.
        count` as the literal string ``"kicker_x"`` until this was added).
        """
        for wrapper in effects:
            effect = wrapper
            while hasattr(effect, "inner"):
                effect = effect.inner
            _restore_x_sentinels(effect)
            for dict_attr in _X_MAPPING_ATTRS:
                mapping = _x_mapping(effect, dict_attr)
                if not isinstance(mapping, dict):
                    continue
                for mv_key in ("max_mana_value", "min_mana_value", "exact_mana_value"):
                    mv_value = mapping.get(mv_key)
                    if mv_value == "x":
                        mapping[mv_key] = x
                    elif mv_value == "-x":
                        mapping[mv_key] = -x
                    elif mv_value == "source_x_paid":
                        # "search … for a creature card with mana value X or
                        # less" on a *later-firing* triggered ability (RULE
                        # 601.2b/603.1 — Invasion of Ikoria's own ETB, not
                        # part of the original casting resolution at all) —
                        # this stack item's own ``item.x`` is 0 (a trigger
                        # was never cast with an announced X), so the real
                        # value has to come from the permanent's own
                        # `GameObject.x_paid` (stamped once at cast time,
                        # `RulesEngine.cast_spell`) instead.
                        mapping[mv_key] = getattr(effect.source, "x_paid", 0) or 0
                    elif mv_value == "colors_spent_to_cast":
                        # RULE 702.108a Converge — "…mana value less than or
                        # equal to the number of colors of mana spent to
                        # cast this spell." (Bring to Light, MEC-41). A
                        # *count* of the resolving spell's own
                        # `GameObject.colors_spent_to_cast` (diffed off the
                        # payer's `ManaPool` at `RulesEngine.cast_spell`),
                        # not an X at all — reuses this same substitution
                        # choke point since it's the identical "criteria's
                        # own mana-value bound, known only at resolution"
                        # shape ``"x"``/``"source_x_paid"`` already cover.
                        mapping[mv_key] = len(
                            getattr(effect.source, "colors_spent_to_cast", None) or ()
                        )
            # "Exile target artifact, creature, or enchantment with mana
            # value X or less." (March of Otherworldly Light, MEC-43) — the
            # identical sentinel shape as ``filter``/``criteria`` just
            # above, but `ExileEffect`/`DestroyEffect`'s own ``max_mana_
            # value``/``min_mana_value`` folds straight into their
            # `TargetSpec` at construction time (a genuine RULE 115
            # target-offer cap, not a mass-selector filter), so it needs
            # its own substitution site rather than sharing the ``filter``/
            # ``criteria`` dict loop above.
            target_spec = getattr(effect, "target_spec", None)
            if target_spec is not None:
                # `TargetSpec` is a frozen dataclass — `dataclasses.replace`
                # builds the substituted copy rather than mutating in place.
                updates: dict[str, int] = {}
                for mv_key in ("max_mana_value", "min_mana_value", "exact_mana_value"):
                    mv_value = getattr(target_spec, mv_key, None)
                    if mv_value == "x":
                        updates[mv_key] = x
                    elif mv_value == "-x":
                        updates[mv_key] = -x
                if updates:
                    effect.target_spec = dataclasses.replace(target_spec, **updates)
            for attr in _X_MAGNITUDE_ATTRS:
                value = getattr(effect, attr, None)
                if value == "x":
                    setattr(effect, attr, x)
                elif value == "-x":
                    setattr(effect, attr, -x)
                elif value == "twice_x":
                    setattr(effect, attr, 2 * x)  # "twice X" (Drown in Dreams, Heliod's Intervention)
                elif value == "half_x_up":
                    setattr(effect, attr, -(-x // 2))  # ceiling division
                elif value == "half_x_down":
                    setattr(effect, attr, x // 2)
                elif value == "kicker_x":
                    # RULE 702.33b/PAR-17: "if it was kicked, <effect scaled
                    # by X>" (Kangee, Aerie Keeper/Verdeloth the Ancient-
                    # shaped) — a *different* X than the spell/ability's own
                    # ``x`` above (Emblazoned Golem's Kicker {X}, PAR-7's
                    # `GameObject.kicker_x_paid`), read off the effect's own
                    # source rather than this stack item's announced ``x``,
                    # since a triggered ability was never itself "cast for
                    # X" — only Kicker's own separate {X} was.
                    setattr(effect, attr, getattr(effect.source, "kicker_x_paid", 0) or 0)
                elif value == "cycling_x":
                    # RULE 702.28c: "when you cycle this card, create an
                    # X/X ... token" (Shark Typhoon) — the same shape as
                    # ``kicker_x`` just above: the *Cycling* cost's own
                    # announced {X} (`GameObject.cycling_x_paid`, stamped by
                    # `GameEngine._pay_activation_cost`), not this stack
                    # item's own ``x`` — a "when you cycle" trigger's own
                    # StackItem was never itself activated for X, only the
                    # separate Cycling activation was.
                    setattr(effect, attr, getattr(effect.source, "cycling_x_paid", 0) or 0)
            # "When you next cast an instant or sorcery spell this turn, copy that spell X
            # times." (Storm King's Thunder, PAR-124) — the sentinel isn't on this top-level
            # `CreateTurnTriggerEffect` itself but nested in `inner_specs`' raw `{"type",
            # "params"}` dicts, built into a real effect only once its own trigger fires
            # (`CreateTurnTriggerEffect.apply`) — long after this spell's own `x` is gone.
            # Substituted here, at this earlier point where `x` is still known, the same way
            # every other sentinel on this spell's effects is. Skipped when the
            # effect's own ``capture`` fills that sentinel with a *different*
            # number at its own resolution (Mana Drain's "that spell's mana
            # value", `CreateDelayedTriggerEffect`) — this spell's X would
            # otherwise overwrite it first (ENG-50) — and likewise when the
            # effect announces an X of its own at resolution ("you may pay
            # {X}. If you do, …", `PayCostThenEffect.owns_x_sentinel`, ENG-48).
            if (
                getattr(effect, "capture", None) in _X_OWNING_CAPTURES
                or getattr(effect, "owns_x_sentinel", False)
            ):
                continue
            for inner_spec in getattr(effect, "inner_specs", None) or []:
                params = inner_spec.get("params") if isinstance(inner_spec, dict) else None
                if not isinstance(params, dict):
                    continue
                for attr in _X_MAGNITUDE_ATTRS:
                    value = params.get(attr)
                    if value == "x":
                        params[attr] = x
                    elif value == "-x":
                        params[attr] = -x
                    elif value == "twice_x":
                        params[attr] = 2 * x
    def resolve_top_of_stack(self) -> Optional[StackItem]:
        """Resolve the topmost stack object (RULE 608). Returns it, or None."""
        if not self.state.stack:
            return None
        item = self.state.stack[-1]
        self._capture_stack_copy_departure(item)
        self.state.stack.pop()  # LIFO
        # RULE 603.1: expose the firing event for exactly this resolution, so
        # an effect that genuinely depends on *this* firing can read it
        # (`GameContext.trigger_event`). Restored rather than cleared,
        # because resolving one item can recursively resolve another.
        outer_trigger_event = self.context.trigger_event
        outer_resolving_controller_id = self.context.resolving_controller_id
        outer_resolution_count = self.context.ability_resolution_count
        # RULE 608.2: "the damage dealt this way" is scoped to the one spell or ability now resolving.
        outer_damage_dealt = self.context.damage_dealt_this_way
        self.context.damage_dealt_this_way = 0
        # MEC-145: so is "the card returned this way".
        outer_returned_cards = self.context.returned_card_objects
        self.context.returned_card_objects = []
        outer_stack_item = self.context.resolving_stack_item
        self.context.resolving_stack_item = item
        outer_source_incarnation = getattr(self.context, "resolving_source_incarnation", None)
        self.context.resolving_source_incarnation = item.source_zone_incarnation
        self.context.trigger_event = item.trigger_event
        self.context.resolving_controller_id = item.controller_id
        self.context.ability_resolution_count = self._count_ability_resolution(item)
        try:
            # RULE 608.2h: an activated ability reads what *its own* cost moved, not a later activation's.
            with cost_referents.bound_to_resolution(item.source, item.cost_stamps):
                return self._apply_stack_item(item)
        finally:
            self.context.resolving_stack_item = outer_stack_item
            self.context.resolving_source_incarnation = outer_source_incarnation
            self.context.trigger_event = outer_trigger_event
            self.context.resolving_controller_id = outer_resolving_controller_id
            self.context.ability_resolution_count = outer_resolution_count
            self.context.damage_dealt_this_way = outer_damage_dealt
            self.context.returned_card_objects = outer_returned_cards

    def _count_ability_resolution(self, item: StackItem) -> Optional[int]:
        """Record that ``item`` (an ability) is resolving and return which
        resolution of that ability of that object this turn it is — the one
        now resolving included, so the first resolution is 1 ("if this is the
        second time this ability has resolved this turn"; the rulings count
        resolutions, not activations, whoever controlled them, copies
        included). ``None`` for a spell or an unkeyed ability."""
        source = item.source
        if item.kind != "ability" or item.ability_key is None or source is None:
            return None
        resolutions = getattr(source, "ability_resolutions", None)
        if resolutions is None:
            return None
        # RULE 500.1: every player's turn (and each extra turn, RULE 500.7) is
        # its own turn; the display-only round counter `turn_nr` would merge
        # the table's turns and over-count "this turn".
        turn = self.state.internal_turn.number
        stamped_turn, count = resolutions.get(item.ability_key, (turn, 0))
        count = (count if stamped_turn == turn else 0) + 1
        resolutions[item.ability_key] = (turn, count)
        return count
    #: `GameState.deferred_effects` frame kinds (ENG-35).
    #:
    #: ``"tail"`` is the original and still the overwhelmingly common shape:
    #: the *rest of a flat effect list*, parked by
    #: `_apply_effects_partitioned` at the position a choice opened. An entry
    #: with no ``kind`` key is a tail — old snapshots and every existing
    #: caller keep working untouched.
    #:
    #: ``"iteration"`` is what `14_` S1 means by making this **structure-
    #: aware**, and it is the piece ENG-37 blocks on. A tail can only say
    #: "continue after position N of one list"; it has no way to say *resume
    #: this body for item k, then run it again for k+1*. That is exactly what
    #: a `for_each` node needs (a body that may pause inside any iteration),
    #: and what `optional` needs to re-enter a body after a yes/no answer.
    #: Nesting itself already worked — `deferred_effects` is a LIFO stack, so
    #: an inner pause parks before the outer one and pops first — the missing
    #: piece was never the stack, only the loop counter.
    DEFERRED_TAIL = "tail"
    DEFERRED_ITERATION = "iteration"
    #: A paid `pay_cost_then` whose payment opened a choice (the sacrifice pick): its "if you do" half waits here.
    DEFERRED_PAID_COST = "paid_cost"
    #: RULE 603.2c: finish the event batch after an object instruction's last suspended iteration.
    DEFERRED_BATCH_END = "batch_end"
    DEFERRED_TOKEN_CREATED = "token_created"

    def defer_iteration(
        self,
        effects: list["GameEffect"],
        items: list[Any],
        *,
        index: int = 0,
        source: Optional[GameObject] = None,
        targets: Optional[list[Any]] = None,
        specs: Optional[list[dict[str, Any]]] = None,
        item_as_target: bool = False,
        item_acts: bool = False,
        previous_targets: Optional[list[Any]] = None,
    ) -> None:
        """Park a loop body so it resumes at ``items[index]`` (ENG-35).

        The structure-aware counterpart to `_apply_effects_partitioned`'s
        tail parking. `resume_deferred_effects` runs the body once per
        remaining item, re-parking with an advanced ``index`` each time the
        body pauses on a choice — so a `for_each` whose body asks a question
        gets one prompt per item, in order, instead of losing its place.

        The current item is exposed to the body as
        `GameContext.iteration_item`, which is how a body clause names
        "that creature" / "that player" for the iteration it is running in.

        ENG-37 added the two keyword-only options a `for_each` node needs.
        ``specs`` parks the body as `EffectSpec`-shaped dicts instead of
        built effects, so **each iteration builds its own**: a `GameEffect`
        is not always reusable across passes (`SacrificeEffect` and friends
        stash per-pass remainders on themselves), and a spec list is plain
        data that survives the `state.clone()` undo takes. ``item_as_target``
        hands the current item to the body as its ``targets`` — which is what
        lets an ordinary registered effect ("draw a card", "deal 2 damage")
        serve as a loop body with no knowledge that it is in one.

        ``previous_targets`` is the referent the body reads as "that creature" (RULE 608.2): without it every
        iteration starts with none, so only a loop that opts in (`ForEachEffect` ``over.carry_previous``) sees the
        clause that came before it.
        """
        if index >= len(items):
            return
        self.state.deferred_effects.append({
            "kind": self.DEFERRED_ITERATION,
            "effects": list(effects),
            "specs": [dict(d) for d in specs] if specs is not None else None,
            "items": list(items),
            "index": index,
            "source": source,
            "targets": targets,
            "item_as_target": bool(item_as_target),
            "item_acts": bool(item_acts),
            "previous_targets": list(previous_targets) if previous_targets else None,
            # RULE 608.2h: every paused iteration retains the same firing spell.
            "trigger_event": copy.deepcopy(self.context.trigger_event),
            "source_incarnation": self.context.resolving_source_incarnation,
            "acting_player_id": self.context.acting_player_id or self.context.resolving_controller_id,
        })

    @continuations.choice(
        "composite_optional",
        answer=continuations.ANSWER_FLAG,
        yes="yes",
        rule="601.2b",
    )
    def _resume_composite_optional(self, choice: dict[str, Any], accepted: bool = False) -> None:
        """Answer an ``optional`` composition node (ENG-37, RULE 601.2b).

        Declining does nothing at all, which is what "you may" means — unless the
        node carries ``else_effects`` ("…may sacrifice it. If they don't, ~ deals
        5 damage to that player." — Star Athlete, Enchanter's Bane), which run in
        that case instead.

        The body runs through `_apply_effects_partitioned`, not a plain
        `apply` loop, so a body that itself opens a choice parks the rest of
        itself the same way it would have at the top level.
        """
        specs = (choice.get("effect_specs") if accepted else choice.get("else_specs")) or []
        if not specs:
            return
        source = self.state.find_object(choice.get("source_id"))             if choice.get("source_id") is not None else None
        # RULE 608.2h: the resolution that chose this referent is over, so it
        # is re-found by id — a target that has since left is simply dropped,
        # the same last-known-information handling every resumed branch does.
        previous = [
            obj for obj in (
                self.state.find_object(instance_id)
                for instance_id in (choice.get("previous_target_ids") or [])
            ) if obj is not None
        ]
        previous.extend(self.state.player_by_id(player_id)
                        for player_id in choice.get("previous_player_ids", []))
        created = []
        for visit in choice.get("created_object_visits", []):
            obj = self.state.find_object(visit["instance_id"])
            if obj is not None and obj.zone_incarnation == visit["zone_incarnation"]:
                created.append(obj)
        from ..binding.core import build_effects  # function-scoped: binder cycle
        from ...parser.oracle.spec import EffectSpec

        split = choice.get("if_you_do_from") if accepted else None
        spec_objs = [EffectSpec(type=d["type"], params=dict(d.get("params") or {}),
                                condition=d.get("condition"))
                     for d in specs]
        if split and 0 < split < len(spec_objs):
            # RULE 608.2c: "You may X. If you do, Y." -- Y waits behind a check that X changed the game.
            from ..effects.composition import ALWAYS_DONE_ANTECEDENTS, IfYouDoEffect, game_fingerprint

            built = build_effects(spec_objs[:split], source)
            if all(s.type in ALWAYS_DONE_ANTECEDENTS for s in spec_objs[:split]):
                built += build_effects(spec_objs[split:], source)
            else:
                # PAR-208: an accepted antecedent that changed nothing also counts as "if you don't".
                built.append(IfYouDoEffect(
                    game_fingerprint(self.context, source), [s.to_dict() for s in spec_objs[split:]], source,
                    choice.get("else_specs") or []))
        else:
            built = build_effects(spec_objs, source)
        # RULE 601.2c/608.2h: the announced targets, re-found by id across the
        # pause. One that has left a zone is dropped rather than substituted —
        # the same last-known-information handling as the referent above.
        announced = [
            obj for obj in (
                self.state.find_object(instance_id)
                for instance_id in (choice.get("target_ids") or [])
            ) if obj is not None
        ]
        announced.extend(self.state.player_by_id(player_id)
                         for player_id in choice.get("target_player_ids", []))
        announced.extend(item for stack_id in choice.get("target_stack_ids", [])
                         for item in self.state.stack if item.stack_id == stack_id)
        revealed_id = choice.get("revealed_card_id")
        revealed = self.state.find_object(revealed_id) if revealed_id is not None else None
        # PAR-117: "its controller may `<effect>`" — the same RULE 603.1
        # referent that picked *who* is asked (`OptionalEffect.apply`'s own
        # ``player`` resolution) is what the body itself acts as ("its
        # controller" both chooses and does), so a body clause reading
        # ``{"of": "entering", …}`` (`DrawCardEffect.player`/
        # `CreateTokenEffect.creators="trigger_subject_controller"`) needs
        # `context.trigger_event` live again — restored to a minimal
        # synthetic event naming just the referent object, the same
        # RULE 608.2h re-find-by-id treatment `previous`/`revealed` above
        # already get, not the full original `DAMAGE`/… payload (gone by
        # now, and unneeded — every reader of this referent only ever asks
        # "what object", never a field off the original event itself).
        outer_trigger_event = self.context.trigger_event
        referent_subject_id = choice.get("referent_subject_id")
        if referent_subject_id is not None:
            self.context.trigger_event = {"instance_id": referent_subject_id}
        if choice.get("trigger_player_id") is not None:
            self.context.trigger_event = {**(self.context.trigger_event or {}),
                                         "player_id": choice["trigger_player_id"]}
        if choice.get("copiable_stack_id") is not None:
            self.context.trigger_event = {**(self.context.trigger_event or {}),
                                         "copiable_stack_id": choice["copiable_stack_id"]}
        outer_source_incarnation = self.context.resolving_source_incarnation
        self.context.resolving_source_incarnation = choice.get("source_incarnation")
        outer_acting = self.context.acting_player_id
        self.context.acting_player_id = choice.get("acting_player_id")
        try:
            _apply_effects_partitioned(
                built, self.context, announced or None, None, source=source,
                previous_targets=previous, created_objects=created, revealed_card=revealed,
                revealed_card_incarnation=choice.get("revealed_card_incarnation"),
            )
        finally:
            self.context.resolving_source_incarnation = outer_source_incarnation
            self.context.trigger_event = outer_trigger_event
            self.context.acting_player_id = outer_acting

    def _resume_iteration(self, frame: dict[str, Any]) -> None:
        """Run one iteration of a parked loop body, then queue the next.

        The next iteration is parked *before* the body runs, so that if the
        body pauses on a choice its own tail parks on top of it and pops
        first — the same innermost-first ordering `resume_deferred_effects`
        already relies on. Running the body first and parking afterwards
        would invert that and interleave the iterations.
        """
        items = frame["items"]
        index = frame["index"]
        if index >= len(items):
            return
        if index + 1 < len(items):
            self.defer_iteration(
                frame["effects"], items, index=index + 1,
                source=frame.get("source"), targets=frame.get("targets"),
                specs=frame.get("specs"),
                item_as_target=bool(frame.get("item_as_target")),
                item_acts=bool(frame.get("item_acts")),
                previous_targets=frame.get("previous_targets"),
            )
            self.state.deferred_effects[-1]["acting_player_id"] = frame.get("acting_player_id")
        item = items[index]
        specs = frame.get("specs")
        if specs is not None:
            # Built fresh for this pass — see `defer_iteration`'s ``specs``.
            from ..binding.core import build_effects  # function-scoped: binder cycle
            from ...parser.oracle.spec import EffectSpec

            effects = build_effects(
                [EffectSpec(type=d["type"], params=dict(d.get("params") or {}),
                            condition=d.get("condition"))
                 for d in specs],
                frame.get("source"),
            )
        else:
            effects = list(frame["effects"])
        targets = [item] if frame.get("item_as_target") else frame.get("targets")
        outer_item = getattr(self.context, "iteration_item", None)
        self.context.iteration_item = item
        outer_acting = self.context.acting_player_id
        self.context.acting_player_id = frame.get("acting_player_id")
        if frame.get("item_acts") and getattr(item, "instance_id", None) is None and getattr(item, "id", None) is not None:
            # RULE 109.5 / 608.2d: "target player chooses a creature **they** control" -- the body runs as the item player.
            self.context.acting_player_id = item.id
        try:
            _apply_effects_partitioned(
                effects,
                self.context,
                targets,
                None,
                source=frame.get("source"),
                previous_targets=frame.get("previous_targets"),
                created_sink=self.context.created_objects,
            )
        finally:
            self.context.iteration_item = outer_item
            self.context.acting_player_id = outer_acting

    def resume_deferred_effects(self) -> bool:
        """Pick a suspended effect list back up (RULE 608.2), innermost first.

        `_apply_effects_partitioned` parks the remainder of a resolution
        whenever one of its effects opens a `pending_choice`, because the
        game state holds only one at a time — a second interactive effect
        running now would overwrite the first player's prompt. Called by
        `GameEngine.resolve_until_stable` once nothing is pending, it drains
        one entry (which may itself pause again and re-park what's left of
        it). Returns whether anything was resumed.

        ENG-35: an entry is now one of two **frame kinds** (`DEFERRED_TAIL`
        / `DEFERRED_ITERATION`) rather than always the tail of a flat list.
        Everything below the dispatch is the original tail path, unchanged.

        The firing event stays with a suspended tail. Effects after a damage
        replacement decision may still need a per-firing receipt (Megatron's
        excess split), and the event deep-copies with the frame for clone/undo.

        MEC-37 (Doomsday): a parked entry belonging to a top-level *spell*
        (as opposed to a triggered/activated ability) also carries that
        spell's own `StackItem`. If the drained remainder finishes with
        nothing left to pause on, `_finish_spell_routing` runs here — the
        spell was not actually done resolving (RULE 608.2m) while its own
        interactive effect was still open, so routing it to the graveyard/
        etc. had to wait for exactly this moment rather than happening
        eagerly back when `_apply_stack_item` first paused on it.
        """
        if self.state.pending_choice or not self.state.deferred_effects:
            return False
        resumed = self.state.deferred_effects.pop()
        if resumed.get("kind") == self.DEFERRED_BATCH_END:
            self.state.release_batches()
            return True
        if resumed.get("kind") == self.DEFERRED_ITERATION:
            outer_event = self.context.trigger_event
            outer_visit = self.context.resolving_source_incarnation
            self.context.trigger_event = resumed.get("trigger_event")
            self.context.resolving_source_incarnation = resumed.get("source_incarnation")
            try:
                self._resume_iteration(resumed)
            finally:
                self.context.trigger_event = outer_event
                self.context.resolving_source_incarnation = outer_visit
            return True
        if resumed.get("kind") == self.DEFERRED_AMOUNT_PAYMENT:
            self._advance_amount_payment(resumed["pending"])
            return True
        if resumed.get("kind") == self.DEFERRED_PAID_COST:
            self._finish_paid_cost_then(resumed["pending"])
            if self._pending_each_player_pay_or is not None:
                self._advance_each_player_pay_or()
            return True
        if resumed.get("kind") == self.DEFERRED_TOKEN_CREATED:
            self._notify_token_created(resumed["pending"], resumed["resolved"])
            return True
        stack_item = resumed.get("stack_item")
        # RULE 109.5: a paused body keeps the player it was acting as.
        # Restoring the outer scope also prevents that player leaking into
        # another ability's continuation after this nested body completes.
        outer_acting = self.context.acting_player_id
        self.context.acting_player_id = resumed.get("acting_player_id")
        outer_trigger_event = self.context.trigger_event
        self.context.trigger_event = resumed.get("trigger_event")
        outer_source_incarnation = self.context.resolving_source_incarnation
        self.context.resolving_source_incarnation = resumed.get("source_incarnation")
        try:
            # MEC-145 / RULE 608.2h: the resumed remainder reads *its own* activation's recorded cost referents, not
            # whatever a later activation of the same source has since written onto it.
            binding = (cost_referents.bound_to_resolution(resumed["cost_stamps_source"], resumed["cost_stamps"])
                       if resumed.get("cost_stamps") else nullcontext())
            with binding:
                deferred_again = _apply_effects_partitioned(
                    resumed["effects"],
                    self.context,
                    resumed["targets"],
                    resumed["target_groups"],
                    source=resumed.get("source"),
                    group_index=resumed.get("group_index", 0),
                    previous_targets=resumed.get("previous_targets"),
                    created_objects=resumed.get("created_objects"),
                    life_lost_this_way=resumed.get("life_lost_this_way", 0),
                    excess_damage_this_way=resumed.get("excess_damage_this_way", 0),
                    fight_results=resumed.get("fight_results"),
                    permanents_destroyed_this_way=resumed.get("permanents_destroyed_this_way", 0),
                    objects_exiled_this_way=resumed.get("objects_exiled_this_way", 0),
                    latest_exiled_visits=resumed.get("latest_exiled_visits"),
                    latest_milled_visits=resumed.get("latest_milled_visits"),
                    counters_removed_this_way=resumed.get("counters_removed_this_way", 0),
                    damaged_this_way=resumed.get("damaged_this_way"),
                    proliferated_objects=resumed.get("proliferated_objects"),
                    previous_selector=resumed.get("previous_selector"),
                    revealed_card=resumed.get("revealed_card"),
                    revealed_card_incarnation=resumed.get("revealed_card_incarnation"),
                    clash_won=resumed.get("clash_won"),
                    clashed_opponent=resumed.get("clashed_opponent"),
                    coin_outcome=resumed.get("coin_outcome"),
                    die_state=resumed.get("die_state"),
                    stack_item=stack_item,
                    
                )
        finally:
            self.context.resolving_source_incarnation = outer_source_incarnation
            self.context.trigger_event = outer_trigger_event
            self.context.acting_player_id = outer_acting
        if not deferred_again and stack_item is not None:
            # RULE 608.2m: this remainder just finished with nothing left
            # to pause on — the spell it belongs to is only *now* actually
            # done resolving, so route it to its next zone (ordinarily the
            # graveyard) here, the same tail `_apply_stack_item` runs
            # synchronously when nothing pauses at all.
            self._finish_stack_resolution(stack_item)
        return True
    def _mask_restricted_targets(self, item, groups, verdicts, targets, target_groups):
        """RULE 608.2b/400.7: blank (``None``) every slot whose target is illegal now -- left its zone (a new object),
        or no longer meets its requirement -- so no instruction can act on it.

        ``verdicts`` parallels ``zip(specs, groups)``. Slots keep their positions so later clauses and
        allocated damage still line up (as for copies, `stack_copy_targets.resolution_targets`)."""
        if groups is None:
            # Unpartitioned item (a single target requirement, `partition_targets` -> None): every spec
            # judged the whole target list, so a slot is illegal as soon as any verdict rejects it.
            groups = [list(item.targets or [])]
            verdicts = [[all(column) for column in zip(*verdicts)]] if verdicts else []
        flat = [target for group in groups for target in group]
        failed = {
            id(target)
            for group, flags in zip(groups or [], verdicts)
            for target, ok in zip(group, flags)
            if not ok and isinstance(target, (Player, GameObject, StackItem))
        }
        if not failed or len(flat) != len(item.targets) or any(a is not b for a, b in zip(flat, item.targets)):
            return targets, target_groups
        masked = [None if id(t) in failed else t for t in item.targets]
        if item.target_groups is None:
            return masked, None
        regrouped, offset = [], 0
        for group in item.target_groups:
            regrouped.append(masked[offset:offset + len(group)])
            offset += len(group)
        return masked, regrouped

    def _apply_stack_item(self, item: StackItem) -> Optional[StackItem]:
        """Apply an already-popped stack item's effects and route the card
        that produced it (RULE 608.2m/608.3) — `resolve_top_of_stack`'s body,
        split out only so that method can wrap it in the
        `GameContext.trigger_event` window."""
        # RULE 608.2b: an untargeted rider (including Empower Jace) must
        # not run when every announced target of the whole item is illegal.
        from ..targeting import effects_target_specs, partition_targets, spell_target_specs, target_group_within_budget
        body = item.effects
        if len(body) == 1 and hasattr(body[0], "effects"):
            body = body[0].effects
        specs = effects_target_specs(body, ability_source=item.kind != "spell")
        if (
            not specs and item.kind == "spell" and item.obj is not None and item.targets
            and self._attachment_kind(item.obj) == "enchant"
            and all(isinstance(t, Player) or (isinstance(t, GameObject) and t.zone == Zone.BATTLEFIELD)
                    or (isinstance(t, StackItem) and t.kind == "spell")
                    for t in item.targets)
        ):
            # RULE 303.4a / 608.3b: an Aura spell's "enchant" quality is its target requirement (it has no
            # effect clause to carry one); with an illegal target it doesn't resolve and goes to the graveyard.
            # A graveyard-card Aura (RULE 303.4f) is skipped: its target is not a permanent.
            specs = spell_target_specs(item.obj)
        groups = item.target_groups or partition_targets(specs, item.targets)
        checks = list(zip(specs, groups)) if groups is not None else [
            (spec, item.targets or []) for spec in specs
        ]

        resolution_targets, resolution_groups = item.targets, item.target_groups
        copy_legal = None
        if item.copy_target_roles:
            from ..stack_copy_targets import resolution_targets as copy_resolution_targets

            resolution_targets, resolution_groups, copy_legal = copy_resolution_targets(self, item)
            item.resolution_target_slots = resolution_targets
        # RULE 601.2c: "you" in a requirement is whoever chose the targets; for a trigger whose event
        # controller chooses (Confusion in the Ranks) that is not the stack item's controller.
        chooser_id = item.controller_id
        if len(item.effects) == 1 and getattr(item.effects[0], "controller_from_trigger_event", False):
            chooser_id = self._trigger_controller_id(item.effects[0], item.trigger_event)

        opponent_of_spec = {id(spec): item.opponent_chosen.get(index) for index, spec in enumerate(specs)}

        def meets(spec, target):
            # MEC-118: "...of an opponent's choice they control" -- still a creature the opponent who chose it controls
            # (Evangelize's ruling: otherwise the spell doesn't resolve).
            if spec.chooser_controls and getattr(target, "controller_id", None) != opponent_of_spec.get(id(spec)):
                return False
            # RULE 107.3k: an ability's X belongs to its own stack item, not to
            # whatever a later activation left on the source permanent.
            source = item.source or item.obj
            rebind_x = item.kind == "ability" and item.source is not None
            saved_x = getattr(source, "x_paid", None)
            if rebind_x:
                source.x_paid = item.x
            try:
                return target_meets_restrictions(
                    self.state, chooser_id, spec, target,
                    source=source, trigger_event=item.trigger_event,
                )
            finally:
                if rebind_x:
                    source.x_paid = saved_x

        def still_in_target_zone(spec, target):
            # Stack targets are StackItems, unlike battlefield/graveyard
            # targets. A zone move cannot leave an untargeted rider alive.
            if isinstance(target, StackItem):
                return target in self.state.stack and meets(
                    spec, target.obj if target.kind == "spell" and target.obj is not None else target,
                )
            if isinstance(target, Player):
                if target not in self.state.living_players():
                    return False
                # RULE 608.2b: player hexproof/protection gained in response (702.11b-c, 702.16b), or a
                # scope the player no longer meets, makes the player an illegal target -- same predicate as announce.
                return meets(spec, target)
            if isinstance(target, GameObject):
                indices = [i for i, t in enumerate(item.targets) if t is target]
                if indices and not any(i >= len(item.target_incarnations)
                                       or item.target_incarnations[i] in (None, target.zone_incarnation)
                                       for i in indices):
                    return False
                # ENG-72 M4: the zone the target is in must be one the requirement's frame names (RULE 608.2b).
                zones = spec.frame.zones if spec.frame is not None else frozenset()
                if target.zone == Zone.GRAVEYARD:
                    return "graveyard" in zones and any(target in player.graveyard for player in self.state.players)
                if target.zone == Zone.EXILE:
                    return "exile" in zones and any(target in player.exile for player in self.state.players)
                if target.zone == Zone.STACK:
                    return "stack" in zones and any(entry.obj is target for entry in self.state.stack) and meets(spec, target)
                if not (("battlefield" in zones and target.zone == Zone.BATTLEFIELD) and target in self.state.battlefield):
                    return False
                # RULE 608.2b / 115.1c: every restriction in the requirement ("with flying", "tapped",
                # "attacking", a power/toughness bound, controller, colour, ...) must still hold, and so must
                # targetability (hexproof/shroud/protection gained in response, RULE 702.11b/18/16b) -- all judged
                # by the same predicate that offered the target at announcement.
                return meets(spec, target)
            return True

        fallback_creature = (item.obj is not None and (item.obj.bestowed or item.obj.cast_via_mutate))
        if copy_legal is not None:
            any_legal = any(copy_legal)
        else:
            verdicts = [[still_in_target_zone(spec, target) for target in group] for spec, group in checks]
            # RULE 608.2b: aggregate restrictions still hold at resolution,
            # for fixed counts and activated abilities as well as copies.
            for (spec, group), valid in zip(checks, verdicts):
                if not target_group_within_budget(spec, [obj for obj, ok in zip(group, valid) if ok]):
                    valid[:] = [False] * len(valid)
            any_legal = any(v for group in verdicts for v in group)
            if any_legal and not fallback_creature:
                # RULE 608.2b: an illegal target (restriction failed or left its zone, RULE 400.7) is simply not
                # affected while the legal ones still are; blanked centrally, as `resolution_targets` does for copies.
                resolution_targets, resolution_groups = self._mask_restricted_targets(
                    item, groups, verdicts, resolution_targets, resolution_groups,
                )
        if item.targets and (specs or copy_legal is not None) and not any_legal and not fallback_creature:
            if item.kind == "spell" and item.obj is not None:
                obj = item.obj
                # RULE 702.34a / 702.196a: exile instead of anywhere else, so a flashbacked/beamed spell skips the graveyard.
                if not self._exile_instead_of_leaving_stack(obj):
                    if obj.adventure_snapshot is not None:
                        snapshot = obj.adventure_snapshot
                        obj.adventure_snapshot = None
                        self.restore_face(obj, snapshot)
                    # RULE 608.2b / 614.1: a spell with no legal target is put into its owner's graveyard, subject to
                    # graveyard replacements; the funnel flags a commander (RULE 903.9a).
                    self._move_to_graveyard(obj, cause=FIZZLED_CAUSE)
            self.check_state_based_actions()
            return item

        if (
            item.kind == "spell" and item.obj is not None
            and item.obj.gift_promised and not self.is_permanent_spell(item.obj.card)
        ):
            # RULE 702.174j: an instant/sorcery's gift happens before any of its
            # other abilities. Here, not at cast time, so a countered spell (which
            # never reaches this point) gives no gift.
            self.give_gift(item.obj)
        if len(item.effects) == 1 and hasattr(item.effects[0], "effects"):
            # A single `TriggeredAbility`/`ActivatedAbility` wrapper — it
            # owns its *own* sub-effects list (`self.effects`, invisible to
            # this loop), so the per-effect partitioning has to happen one
            # level down, inside its own `apply()` (`_apply_effects_
            # partitioned`). Pass `target_groups` straight through rather
            # than treating the wrapper itself as "one targeting effect".
            self._substitute_x(item.effects[0].effects, item.x)
            if (item.trigger_event or {}).get("final_chapter"):
                if _apply_effects_partitioned(
                    item.effects[0].effects, self.context, resolution_targets,
                    resolution_groups, source=item.source, stack_item=item,
                ):
                    return item
            else:
                item.effects[0].apply(self.context, resolution_targets, resolution_groups)
        else:
            self._substitute_x(item.effects, item.x)
            # RULE 115.1/601.2c: each effect gets only *its own* slice of
            # the partitioned targets, not the whole shared list — see
            # `StackItem.target_groups`. Shared with the nested (wrapper)
            # path above so both get the same partitioning *and* the same
            # RULE 608.2 suspend-on-pending-choice behaviour. ``stack_item``
            # (MEC-37) is what lets `resume_deferred_effects` find its way
            # back here once a paused remainder finally finishes.
            if _apply_effects_partitioned(
                item.effects, self.context, resolution_targets, resolution_groups, stack_item=item,
            ):
                # RULE 608.2m: one of this spell's own effects opened an
                # interactive choice — it isn't actually done resolving
                # yet, so routing it to the graveyard/etc. now would be
                # premature (and, for a search naming the caster's own
                # graveyard, visibly wrong: the still-resolving spell would
                # show up as a candidate in its own search). `resume_
                # deferred_effects` finishes the routing once the paused
                # remainder truly drains.
                return item

        self._finish_stack_resolution(item)
        return item

    def _finish_stack_resolution(self, item: StackItem) -> None:
        # RULE 608.2/715.2: a final chapter resolves after its full effect,
        # including any choices that paused it. Countered or illegal abilities
        # skip this completion path.
        if (item.trigger_event or {}).get("final_chapter"):
            self._fire_final_saga_chapter(
                EventType.SAGA_FINAL_CHAPTER_RESOLVED, item.trigger_event, item.controller_id,
            )
        if not self._finish_spell_routing(item):
            self.check_state_based_actions()

    #: RULE 702.174f/i: the fixed tokens a gift can be. Named Food/Treasure come from the
    #: token catalogue (they carry their mana/life abilities); the rest are inline.
    _GIFT_INLINE_TOKENS = {
        "tapped fish": dict(name="Fish", power=1, toughness=1, colors=["U"], tapped=True),
        "octopus": dict(name="Octopus", power=8, toughness=8, colors=["U"], tapped=False),
    }

    def give_gift(self, source: GameObject) -> bool:
        """RULE 702.174d-i: the chosen opponent receives ``source``'s promised gift.

        Returns whether a gift was actually given. Nothing happens if no gift was promised,
        or if the chosen opponent has since left the game. Fires `GIFT_GIVEN` (RULE 702.174c,
        "whenever you give a gift").
        """
        if not source.gift_promised or source.gift_recipient_id is None:
            return False
        recipient = self.state.player_by_id(source.gift_recipient_id)
        if recipient is None or recipient.has_lost:
            return False
        quality = str(((source.parametric_keywords or {}).get("gift") or {}).get("quality") or "").strip().lower()
        if quality == "card":
            self.draw(recipient, 1)                      # 702.174e
        elif quality in ("food", "treasure"):            # 702.174d / 702.174h
            from ...services.token_database import default_token_database  # avoid a services↔game cycle
            token = default_token_database().get_token(quality)
            if token is None:
                return False
            self.create_token(recipient.id, token, 1)
        elif quality in self._GIFT_INLINE_TOKENS:        # 702.174f / 702.174i
            from ...services.token_database import synthesize_token_card
            spec = dict(self._GIFT_INLINE_TOKENS[quality])
            tapped = spec.pop("tapped")
            name = spec.pop("name")
            made = self.create_token(recipient.id, synthesize_token_card(name, **spec), 1)
            if tapped:
                for token in made:
                    self.set_tapped(token, True)
        elif quality == "extra turn":                    # 702.174g
            self.state.extra_turns.insert(0, recipient.id)
        else:
            return False
        self.state.fire_event(GameEvent(
            EventType.GIFT_GIVEN, controller_id=source.controller_id,
            recipient_id=recipient.id, quality=quality, instance_id=source.instance_id,
        ))
        return True

    def _finish_spell_routing(self, item: StackItem) -> bool:
        """RULE 608.2m/608.3: send a resolved spell to its next zone
        (ordinarily the graveyard) now that every one of its effects has
        actually happened — split out of `_apply_stack_item` so `resume_
        deferred_effects` can reach the exact same tail once a deferred
        remainder it was waiting on finally finishes. Returns whether it
        already ran its own state-based-action check (the permanent-spell
        branch, self-contained since it may itself pause on an
        `enter_as_copy` choice — RULE 614.1c/614.12), so the caller knows
        not to run a second, redundant one.
        """
        if item.kind != "spell" or item.obj is None:
            return False
        obj = item.obj
        if self.is_permanent_spell(obj.card):
            self._resolve_permanent_spell(item, obj)
            return True
        if "epic" in obj.intrinsic_keywords and not item.omits_epic:
            from ..copy_event_state import freeze
            from ..effects.keyword_mechanics import EpicCopyEffect

            # RULE 702.50a: only a resolving Epic spell establishes the lock and recurring copy.
            self.state.epic_cast_prohibitions.add(item.controller_id)
            recipe = freeze(self, item)
            recipe.omits_epic = True
            self.state.delayed_triggers.append(DelayedTrigger(
                controller_id=item.controller_id, step="upkeep", repeats=True,
                effects=[EpicCopyEffect(recipe)], description=f"{obj.name}: Epic",
            ))
        if obj.adventure_snapshot is not None:
            # RULE 716.3d: the Adventure instant/sorcery resolved — exile
            # the card (as the creature, not the spell half) instead of
            # the graveyard; it may be cast as the creature from there.
            snapshot = obj.adventure_snapshot
            obj.adventure_snapshot = None
            self.restore_face(obj, snapshot)
            if self._is_omen_card(obj.card):
                # RULE 721.3d: an Omen spell is shuffled into its owner's library as it resolves,
                # instead of going to the graveyard (an Adventure is exiled and castable instead).
                self.shuffle_into_library(obj)
            else:
                self.exile(obj)
                obj.adventure_castable = True
        elif self._exile_instead_of_leaving_stack(obj):
            # RULE 702.34a / 702.196a: a spell cast via Flashback or Beam me up is exiled instead of going anywhere
            # else when it resolves, ahead of Buyback's return to hand (RULE 702.27a).
            obj.buyback_paid = False
        elif obj.buyback_paid:
            # RULE 702.27a: Buyback's additional cost was paid at cast
            # time — return the card to its owner's hand instead of the
            # graveyard, reusing the same zone-routing `return_to_hand`
            # an Unsummon-style bounce uses.
            obj.buyback_paid = False
            self.return_to_hand(obj)
        elif obj.rebound_pending and obj.zone == Zone.STACK and self._has_rebound(obj):
            # RULE 702.88a: a Rebound spell cast from hand is exiled
            # instead of going to the graveyard, then a delayed trigger
            # reopens its free-cast window at the controller's next
            # upkeep (`ReboundFreeCastWindowEffect`).
            obj.rebound_pending = False
            self.exile(obj)
            self.state.delayed_triggers.append(
                DelayedTrigger(
                    controller_id=obj.controller_id,
                    step="upkeep",
                    scope="controller",
                    effects=[ReboundFreeCastWindowEffect(source=obj)],
                    description=f"{obj.name}: ohne Bezahlen der Manakosten aus dem Exil wirken",
                )
            )
        elif obj.zone != Zone.STACK:
            # One of this instant/sorcery's own resolving effects already
            # moved it elsewhere — a trailing "Exile ~." self-exile
            # clause (Mnemonic Betrayal/Teferi's Protection-shaped,
            # `ExileEffect`'s ``target_kind=None`` self mode) is the only
            # shape that does this today. Honour it instead of also
            # routing the card to the graveyard afterward.
            pass
        else:
            self._move_to_graveyard(obj)
        self.state.fire_event(
            GameEvent(EventType.SPELL_RESOLVED, spell=obj.name, controller_id=item.controller_id)
        )
        return False
    def _resolve_permanent_spell(
        self, item: StackItem, obj: GameObject, *,
        after_enter_choices: bool = False, after_copy_choice: bool = False,
    ) -> None:
        """Finish resolving a permanent spell (RULE 608.3): summoning
        sickness, RULE 614.1 tapped-entry, the battlefield zone change,
        Aura attachment, and the ENTERS_BATTLEFIELD/SPELL_RESOLVED events.

        If ``obj`` carries an `enter_as_copy_effects` "you may have this
        enter as a copy of target X" (RULE 614.1c/614.12) and/or
        `enter_choice_effects` "as ~ enters, choose a creature type/color"
        (RULE 601.2b), those choices must be resolved *first* — before the
        object is ever added to the battlefield/fires ENTERS_BATTLEFIELD as
        itself — unlike every other resolution path here, this can pause on
        a `pending_choice` (possibly more than one, in sequence) and resume
        later from `_resume_enter_as_copy`/`_resume_choose_creature_type`.

        ``after_enter_choices`` re-enters the pipeline at its tail (Read Ahead, then the entry itself) once the last
        queued "as ~ enters" answer is in -- how `_enter_choice_exit` resumes it from the state-owned
        ``pending_permanent_entry`` after a clone/undo, with no closure of the engine that first opened the choice.
        """
        if self.state.pending_permanent_entry is None:
            if getattr(obj, 'is_copy', False):
                # RULE 707.10f/707.12: a cast card-copy resolving as a
                # permanent becomes a token, without a token-creation event.
                obj.is_token = True
            # RULE 400.7: counters from an earlier battlefield visit do not
            # survive into the new entrant, including before entry choices.
            obj.counters = {}
            obj.damage_marked = 0
            # RULE 400.7 / 614.1c: a newly resolving spell gets fresh entry
            # instructions; resuming this same suspended entry keeps its queue.
            if obj.enter_choice_template is not None:
                obj.enter_choice_effects = list(obj.enter_choice_template)
            obj.devour_entry_prepared = False
            obj.riot_entry_prepared = False
            obj.riot_entry_haste = False
        self.state.pending_permanent_entry = {"item": item, "obj": obj}

        def _finish() -> None:
            target_slots = item.resolution_target_slots if item.resolution_target_slots is not None else item.targets
            self.state.pending_permanent_entry = None
            if obj.cast_via_mutate:
                # RULE 702.140b-d: a mutate spell never enters the
                # battlefield as its own permanent — it merges onto the
                # creature it targeted, which stays the surviving object
                # (and so fires no ENTERS_BATTLEFIELD, RULE 702.140c).
                obj.cast_via_mutate = False
                host = next((t for t in target_slots if isinstance(t, GameObject)), None)
                if host is not None and host in self.state.permanents():
                    self.mutate_onto(obj, host, under=obj.mutate_under)
                else:
                    # RULE 608.2b: the mutate target is gone, so the spell
                    # resolves as an ordinary creature spell instead.
                    obj.summoning_sick = True
                    self.state.add_to_battlefield(obj)
                self.state.fire_event(
                    GameEvent(
                        EventType.SPELL_RESOLVED,
                        spell=obj.name,
                        controller_id=item.controller_id,
                    )
                )
                self.check_state_based_actions()
                return
            obj.summoning_sick = True
            # RULE 614.1: either the object's own printed tapped-entry
            # clause, or a *different* permanent's board-wide standing
            # effect ("Artifacts your opponents control enter tapped." —
            # Manglehorn/Dauntless Dismantler/Archon of Emeria-shaped).
            obj.tapped = card_registry.enters_tapped(obj.card) or continuous.enters_tapped_from_static(
                self.state, obj
            ) or bool(getattr(obj, "enters_tapped_from_cast_grant", False))
            if card_registry.land_tap_condition(obj.card)["kind"] == "unless_your_turn":
                # RULE 614.1: "enters tapped unless it's your turn" on a permanent spell (Horned Loch-Whale), read as it
                # enters: untapped only while its controller is the active player.
                obj.tapped = obj.tapped or self.state.active_player.id != obj.controller_id
            if obj.cast_via_sneak:
                obj.tapped = True  # RULE 702.190b: the permanent enters tapped.
            if obj.tapped and continuous.enters_untapped_from_static(self.state, obj):
                obj.tapped = False  # a land entering by an effect, under Horizon Explorer
            self._apply_entry_counters(obj, x_paid=getattr(obj, "x_paid", 0) or 0)
            # RULE 702.155b/715.3b: Read Ahead's chosen count (if any —
            # `_offer_read_ahead` stashes it here) replaces the ordinary
            # single lore counter `add_to_battlefield` would otherwise seed —
            # RULE 702.155a means only the chapter matching that exact count
            # fires; every lower chapter is skipped outright, not merely
            # delayed, so this must never let the default chapter-1 firing
            # happen first.
            read_ahead_count = self._pending_read_ahead_count
            self._pending_read_ahead_count = None
            from ..blitz import resolve_blitz

            previous_visit = obj.zone_incarnation
            self.state.add_to_battlefield(obj, saga_lore_override=read_ahead_count)
            if obj.cast_via_sneak and obj.sneak_defender is not None:
                self.put_onto_battlefield_attacking(obj, defender=obj.sneak_defender)
            # RULE 400.7 / 607.2q: links established by casting costs or
            # an as-enters replacement belong to the resulting permanent.
            linked = self.state.linked_exile_visits.get((obj.instance_id, previous_visit))
            if linked:
                self.state.linked_exile_visits[(obj.instance_id, obj.zone_incarnation)] = list(linked)
            resolve_blitz(self.state, obj, item.controller_id)
            if self._attachment_kind(obj) == "enchant":
                targets = [t for t in target_slots if isinstance(t, (GameObject, Player, StackItem))]
                target = targets[0] if targets else None
                # RULE 303.4f (MEC-34): "Enchant creature card in a
                # graveyard" — the target isn't a permanent at all, so it
                # can never attach the ordinary way. Leave the Aura on the
                # battlefield unattached instead of sending it straight back
                # to the graveyard for the "failed" attach: its own "when
                # this enters" ability (queued by the ENTERS_BATTLEFIELD
                # event just below) is what reanimates the stashed target
                # and attaches this Aura to the result.
                target_in_graveyard = isinstance(target, GameObject) and target.zone == Zone.GRAVEYARD
                if target_in_graveyard:
                    obj.reanimate_target_id = target.instance_id
                elif not (target is not None and (
                        self._attach_to_stack_spell(obj, target) if isinstance(target, StackItem)
                        else self.attach_to_target(obj, target))):
                    if getattr(obj, "bestowed", False):
                        # RULE 702.103e/608.3b: a bestowed Aura spell whose
                        # target is illegal as it begins resolving ceases to
                        # be bestowed and finishes resolving as a creature
                        # spell — it enters the battlefield rather than
                        # fizzling. Fall through to the ordinary ETB below.
                        self._end_bestow(obj)
                    else:
                        self._move_to_graveyard(obj)
                        self.state.fire_event(
                            GameEvent(
                                EventType.SPELL_RESOLVED,
                                spell=obj.name,
                                controller_id=item.controller_id,
                            )
                        )
                        self.check_state_based_actions()
                        return
            self.state.fire_event(
                GameEvent(
                    EventType.ENTERS_BATTLEFIELD,
                    from_zone=Zone.STACK.value,
                    cast_from_zone=obj.cast_from_zone,
                    # RULE 601.2h: "if none of them were cast or no mana was spent to cast them" (Satoru, the Infiltrator).
                    mana_spent_to_cast=obj.mana_spent_to_cast,
                    # RULE 400.7d: the resulting permanent's ETB can read this spell's convoke payment.
                    convoker_visits=tuple(obj.convoker_visits),
                    controller_id=obj.controller_id,
                    card_id=obj.card.id,
                    object=obj.name,
                    instance_id=obj.instance_id,
                    object_types=sorted(obj.type_words),
                )
            )
            from ..warp import resolve_warp
            resolve_warp(self.state, obj, item.controller_id)
            if obj.cast_via_evoke:
                # RULE 702.74a: "it's sacrificed when it enters the
                # battlefield" — a consequence of entering, not a
                # replacement, so the ENTERS_BATTLEFIELD event (and
                # whatever ETB trigger it queues) fires first, above.
                obj.cast_via_evoke = False
                if obj in self.state.permanents():
                    self.put_into_graveyard(obj)
            if obj.granted_suspend_haste:
                # RULE 702.62a: intrinsic Suspend lasts until control is
                # lost; Alaundo's quoted ability instead lasts this turn.
                haste_grant = obj.granted_suspend_haste
                obj.granted_suspend_haste = False
                if obj in self.state.permanents():
                    duration = "end_of_turn" if haste_grant["duration"] == "end_of_turn" else "for_as_long_as"
                    ability = StaticAbility("ability", affects="objects", source=obj,
                        params={"keywords": ["haste"], "object_incarnations": {obj.instance_id: obj.zone_incarnation}},
                        duration=duration,
                        duration_data={"player_id": haste_grant["player_id"], "condition": {
                            "kind": "all", "conditions": [
                                {"kind": "zone_visit", "zone": "battlefield", "incarnation": obj.zone_incarnation},
                                {"kind": "source_controlled_by_you"},
                            ],
                        }})
                    ability.object_ids = [obj.instance_id]
                    ability.timestamp = haste_grant["timestamp"]
                    self.state.floating_statics.append(ability)
            if getattr(obj, "cast_via_dash", False):
                # RULE 702.109c/d (PAR-26): a creature cast for its dash
                # cost gains haste and is returned to its owner's hand at
                # the beginning of the next end step — same "consequence of
                # entering, consumed once here" shape as `cast_via_evoke`.
                obj.cast_via_dash = False
                if obj in self.state.permanents():
                    obj.temp_keywords.add("haste")
                    self.state.delayed_triggers.append(
                        DelayedTrigger(
                            controller_id=obj.owner_id,
                            step="end",
                            scope="any",
                            effects=[ReturnToHandEffect(target_kind=None, source=obj)],
                            targets=[obj],
                            description=f"{obj.name}: Dash — im nächsten Endsegment auf die Hand",
                        )
                    )
            self.state.fire_event(
                GameEvent(EventType.SPELL_RESOLVED, spell=obj.name, controller_id=item.controller_id)
            )
            self.check_state_based_actions()

        def _after_enter_choices() -> None:
            # RULE 702.155/715.3b: Read Ahead's "choose a number" pick (if
            # any) is the last of this pipeline's entry choices, offered
            # right before the object actually joins the battlefield.
            self._offer_read_ahead(obj, _finish)

        def _after_protector_choice() -> None:
            # RULE 601.2b: a "choose a creature type/color" pick (if any)
            # also happens before the object is added to the battlefield —
            # after the enter-as-copy choice (a copy takes on the copied
            # permanent's text, so its own "as ~ enters" clauses, if any,
            # are what should be offered — no real card in the pool combines
            # both, so the ordering is for correctness-in-principle only).
            self._offer_enter_choices(obj, _after_enter_choices)

        def _after_copy_choice() -> None:
            # RULE 310.8a/310.11a: a battle's protector is chosen "as it
            # enters", the same pre-entry window as every choice around it,
            # so it joins this pipeline rather than getting a bespoke one.
            self._offer_protector_choice(obj, _after_protector_choice)

        def _after_replacement_choice() -> None:
            if obj.enter_as_copy_effects:
                self._offer_enter_as_copy(obj, _after_copy_choice)
            else:
                _after_copy_choice()

        if after_enter_choices:
            _after_enter_choices()
        elif after_copy_choice:
            _after_copy_choice()
        else:
            _after_replacement_choice()

    def _send_to_graveyard_unentered(self, obj: GameObject) -> None:
        """RULE 614.12's "don't pay" branch: ``obj`` never becomes a
        permanent at all — no `ENTERS_BATTLEFIELD`. Straight to its owner's
        graveyard, the same `_move_to_graveyard`-shaped placement a resolving
        non-permanent spell already ends with (`obj` is fresh off the stack
        here, not sitting in any per-player zone list, so there's nothing to
        remove it *from* first — `resolve_top_of_stack` already popped it).
        """
        if (self.state.pending_permanent_entry
                and self.state.pending_permanent_entry["obj"] is obj):
            self.state.pending_permanent_entry = None
        owner = self.state.player_by_id(obj.owner_id)
        obj.blitz_cost_paid = False  # RULE 400.7: this spell did not become a permanent.
        self._move_to_graveyard(obj, cause=UNENTERED_CAUSE)  # RULE 614.1: a graveyard replacement still applies
        self.state.fire_event(
            GameEvent(EventType.SPELL_RESOLVED, spell=obj.name, controller_id=obj.controller_id)
        )
        self.check_state_based_actions()
    def _offer_protector_choice(self, obj: GameObject, continuation: Callable[[], None]) -> None:
        """RULE 310.8a/310.11a: offer a battle's "choose a player to protect
        it" pick *before* it's added to the battlefield — the `_offer_enter_
        choices` sibling for battles, same continuation-passing shape.

        Calls ``continuation`` immediately when there's nothing to ask: a
        non-battle, or a battle with fewer than two eligible players. The
        one-eligible case still *sets* the protector (RULE 310.8a is
        mandatory, and a Siege with no protector would be swept up by RULE
        310.10's SBA) — it just doesn't stop to ask about a choice of one.
        With none eligible at all (a Siege in a solo goldfish, where its
        controller has no opponents) the protector stays ``None`` and that
        same SBA moves it to the graveyard, which is the rules-correct
        outcome rather than a special case worth coding around here.
        """
        if not obj.is_battle:
            continuation()
            return
        eligible = self._eligible_protectors(obj)
        if len(eligible) < 2:
            obj.protector_id = eligible[0].id if eligible else None
            continuation()
            return

        self._pending_protector_obj = obj
        self._pending_protector_continuation = continuation
        self.open_choice({
            "kind": "choose_protector",
            "player_id": obj.controller_id,
            "prompt": f"{obj.name}: Beschützer wählen (Regel 310.11a)",
            "options": [{"id": p.id, "label": p.name} for p in eligible],
        })
    @continuations.choice("choose_protector", answer=continuations.ANSWER_STR, rule="310.8")
    def _resume_choose_protector(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `choose_protector` choice (RULE 310.8a), then
        resume whatever `_offer_protector_choice` deferred.

        Mandatory, with no "decline" option offered — an unrecognized or
        missing ``answer`` falls back to the first eligible player, the same
        treatment `_resume_choose_creature_type` gives a skipped mandatory pick.
        """
        obj = self._pending_protector_obj
        continuation = self._pending_protector_continuation
        self._pending_protector_obj = None
        self._pending_protector_continuation = None
        if obj is not None:
            self.choose_protector(obj, str(answer) if answer is not None else None)
        if continuation is not None:
            continuation()
    def _offer_copy_as_turned_face_up(self, obj: GameObject) -> None:
        """RULE 708.8 / 614.1c: "as ~ is turned face up, you may choose another creature" (Vesuvan Shapeshifter). Offers
        the same choice an entering permanent gets; nothing to resume afterwards, the permanent is already in play."""
        effect = next((e for e in obj.enter_as_copy_effects if e.as_turned_face_up), None)
        if effect is None:
            return
        self.state.pending_face_up_copy = {"obj": obj, "incarnation": obj.zone_incarnation}
        self._offer_enter_as_copy(obj, lambda: None, exclude_self=True)
        if not self.state.pending_choice:  # no creature to choose: nothing pauses
            self.state.pending_face_up_copy = None

    def _offer_enter_as_copy(self, obj: GameObject, continuation: Callable[[], None], exclude_self: bool = False) -> None:
        """RULE 614.1c/614.12: offer ``obj``'s "you may have this enter as a
        copy of target X" choice *before* it's added to the battlefield.

        Calls ``continuation`` immediately if there's no legal target to
        offer (RULE 603.3c-style: nothing to choose, nothing pauses);
        otherwise opens an ``enter_as_copy`` `pending_choice` and stashes
        ``continuation`` for `_resume_enter_as_copy` to resume.
        ``obj`` is not yet on the battlefield at this point — `legal_targets`
        only needs it for exclusion/protection checks, both fine against an
        object that isn't in ``state.battlefield`` yet.
        """
        effect = obj.enter_as_copy_effects[0]
        max_mana_value = obj.mana_spent_to_cast if effect.max_mana_value_from_mana_spent else None
        spec = TargetSpec(
            kind=effect.target_kind, max_mana_value=max_mana_value, creature_filter=effect.creature_filter,
        )
        # RULE 115.1: "as a copy of any ..." makes a choice, never targets.
        # No source means hexproof/shroud/protection do not restrict this pool.
        options = legal_targets(self.state, obj.controller_id, spec, source=None)
        if exclude_self:  # "choose another creature": the permanent itself is on the battlefield already
            options = [o for o in options if o.get("instance_id") != obj.instance_id]
        if not options:
            continuation()
            return
        choice_options = [
            {"id": str(o["instance_id"]), "label": o["name"], "instance_id": o["instance_id"]}
            for o in options
            if "instance_id" in o
        ]
        if effect.optional:
            choice_options.append({"id": "decline", "label": "Nichts wählen"})
        self._pending_enter_as_copy_obj = obj
        self._pending_enter_as_copy_effect = effect
        self._pending_enter_as_copy_continuation = continuation
        self.open_choice({
            "kind": "enter_as_copy",
            "player_id": obj.controller_id,
            "prompt": effect.description or "Als Kopie ins Spiel kommen lassen?",
            "options": choice_options,
        })
    @continuations.choice("enter_as_copy", answer=continuations.ANSWER_STR, rule="614.1")
    def _resume_enter_as_copy(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `enter_as_copy` choice, then resume whatever
        battlefield-entry work `_offer_enter_as_copy` deferred.

        ``answer`` is a target's stringified ``instance_id``, or
        ``None``/``"decline"`` to enter as itself."""
        obj = self._pending_enter_as_copy_obj
        effect = self._pending_enter_as_copy_effect
        continuation = self._pending_enter_as_copy_continuation
        if obj is None and self.state.pending_permanent_entry:
            # RULE 614.12a: clone/undo retains the entering spell in state;
            # reconstruct its tail on this engine instead of a stale closure.
            entry = self.state.pending_permanent_entry
            obj = entry["obj"]
            effect = obj.enter_as_copy_effects[0]
            continuation = lambda: self._resolve_permanent_spell(entry["item"], obj, after_copy_choice=True)
        if obj is None and self.state.pending_token_entry:
            entry = self.state.pending_token_entry
            obj = entry["obj"]
            effect = obj.enter_as_copy_effects[0]
            continuation = lambda: self._offer_enter_choices(obj, self._enter_choice_exit(obj))
        if obj is None and self.state.pending_land_entry:
            entry = self.state.pending_land_entry
            obj = entry["obj"]
            effect = obj.enter_as_copy_effects[0]
            continuation = lambda: self._offer_enter_choices(obj, self._enter_choice_exit(obj))
        if obj is None and self.state.pending_face_up_copy:
            # RULE 708.8: an "as ~ is turned face up" choice; the permanent is already on the battlefield, so there
            # is no entry tail to resume.
            entry = self.state.pending_face_up_copy
            if entry["obj"].zone_incarnation == entry["incarnation"]:
                obj = entry["obj"]
                effect = next((e for e in obj.enter_as_copy_effects if e.as_turned_face_up), None)
        was_face_up_choice = self.state.pending_face_up_copy is not None
        self.state.pending_face_up_copy = None
        self._pending_enter_as_copy_obj = None
        self._pending_enter_as_copy_effect = None
        self._pending_enter_as_copy_continuation = None

        if answer is not None and answer != "decline" and obj is not None and effect is not None:
            target = self._resolve_choice_option(choice["options"], str(answer))
            if target is not None and target is not obj:
                # Snapshot ~'s own abilities *before* `become_copy` clears
                # them (RULE 707.2) — Sakashima of a Thousand Faces' own
                # "except it has Sakashima's other abilities" clause keeps
                # them. RULE 707.9a: the exception is part of the copy's
                # copiable values, so what can be re-bound from its printed
                # line is stored on the copy's `Card` (`add_ability_lines`,
                # and its keywords through `add_keywords`) and a Clone of the
                # copy gets it too; only what has no such line is re-added
                # below as a bound object (it then fails closed to this copy).
                own_name = obj.name
                if effect.copy_counters:
                    # RULE 614.12 / 122.6: copied counters are an additional
                    # entry placement, combined with printed entry counters.
                    for kind, amount in target.counters.items():
                        obj.entry_bonus_counters[kind] = obj.entry_bonus_counters.get(kind, 0) + amount
                own_leftover: list[list] = [[], [], [], []]
                own_lines: list[str] = []
                own_keywords: list[str] = []
                if effect.keep_own_abilities:
                    own_lines, own_leftover = copy_mechanics.keep_as_copiable(obj, [
                        list(obj.triggered_abilities), list(obj.static_effects),
                        list(obj.activated_abilities), list(obj.replacement_effects),
                    ])
                    own_keywords = list(getattr(obj.card, "keywords", []) or [])
                # "…except it has [keyword] if [the copied creature] doesn't
                # have [keyword]" (Flesh Duplicate) — checked against the
                # *target*'s own printed keywords before the copy overwrites
                # obj.card, since afterwards obj.card *is* target's card.
                # Compared by keyword *name* (the word before any trailing
                # number — "Vanishing" out of "Vanishing 3") since a bare
                # `Card.keywords` entry never carries the printed N.
                target_keyword_names = {
                    str(kw).split()[0].lower()
                    for kw in (getattr(target.card, "keywords", []) or [])
                    if str(kw).strip()
                }
                conditional_keywords = [
                    kw for kw in effect.add_keywords_if_target_lacks
                    if kw.split()[0].lower() not in target_keyword_names
                ]
                as_token = obj.is_token and bool(effect.token_add_subtypes or effect.token_set_colors)
                copy_mechanics.become_copy(
                    obj, target, effect.add_types,
                    effect.add_subtypes + (effect.token_add_subtypes if as_token else []),
                    only_types=effect.only_types,
                    add_keywords=effect.add_keywords + conditional_keywords + own_keywords,
                    add_ability_lines=[
                        *effect.add_ability_lines,
                        # RULE 707.9a: a line the copied object already carries as copiable is that same ability.
                        *(line for line in own_lines
                          if line not in getattr(target.card, "granted_ability_lines", ())),
                    ] or None,
                    not_legendary=getattr(effect, "not_legendary", False),
                    set_colors=effect.token_set_colors if as_token else None,
                    # RULE 707.9 / 708.2: Vesuvan Shapeshifter's copy lasts until it is turned face down.
                    duration=('end_of_turn' if effect.until_end_of_turn
                              else copy_mechanics.UNTIL_TURNED_FACE_DOWN if effect.until_turned_face_down else None),
                )
                if effect.enter_tapped:
                    # RULE 614.12: the replacement makes it enter tapped; the battlefield-entry tail below re-reads
                    # this flag (it would otherwise reset ``tapped`` from the card's own printed text).
                    obj.enters_tapped_from_cast_grant = True
                    obj.tapped = True
                if effect.set_name or effect.name_first_letter:
                    # "…except his name is ~." — after binding (which is keyed by the copied name).
                    renamed = copy.copy(obj.card)
                    # RULE 707.9b: the changed name is copiable, while the
                    # copied abilities retain their original catalogue identity.
                    renamed.copy_ability_name = obj.card.copy_ability_name or obj.card.name
                    if effect.set_name:
                        renamed.name = own_name if effect.set_name == "~" else effect.set_name
                    else:
                        first_letter = next((index for index, char in enumerate(obj.card.name)
                                             if char.isalpha()), 0)
                        renamed.name = (obj.card.name[:first_letter] + effect.name_first_letter
                                        + obj.card.name[first_letter + 1:])
                    obj.card = obj._front_card = renamed
                copy_mechanics.restore_own_abilities(obj, own_leftover)
                # "…enters with an additional +1/+1/loyalty counter…"
                # (Spark Double) — applied post-copy, once the resulting
                # permanent's real type is known.
                if obj.is_creature and effect.extra_counter_if_creature:
                    self.add_counters(obj, 1, kind=effect.extra_counter_if_creature)
                # "…except it enters with X additional +1/+1 counters on it."
                # (Altered Ego, PAR-60) — X is this copy spell's own
                # announced {X}.
                if obj.is_creature and getattr(effect, "extra_counters_from_x", False):
                    x = int(getattr(obj, "x_paid", 0) or 0)
                    if x > 0:
                        self.add_counters(obj, x, kind="+1/+1")
                if obj.is_planeswalker and effect.extra_counter_if_planeswalker:
                    self.add_counters(obj, 1, kind=effect.extra_counter_if_planeswalker)
                if effect.grant_mana_option:
                    # `GameObject.granted_mana_options` is a read-only,
                    # every-recompute-rederived property (from live static
                    # abilities on the board) — not a settable field — so
                    # the grant is a real `StaticAbility` appended onto the
                    # copy's own `static_effects`, the same "grant_mana_
                    # ability" shape a printed "X have '{T}: Add …'" static
                    # uses, just `affects="self"`.
                    obj.static_effects.append(
                        StaticAbility(
                            "ability", affects="self",
                            params={"mana": [dict(effect.grant_mana_option)]},
                            source=obj,
                        )
                    )
        if continuation is not None:
            continuation()
        if was_face_up_choice:
            self.check_state_based_actions()  # a face-up Vesuvan that copied nothing is a 0/0
    def _finish_land_entry(self, entry: dict[str, Any]) -> None:
        """RULE 305.1 / 614.12: the land play's tail once its "as ~ enters" choices are answered. ``entry`` is the
        state-owned ``pending_land_entry`` (`GameEngine.play_land`), so it also runs after a clone/undo."""
        self.state.pending_land_entry = None
        obj = entry["obj"]
        player = self.state.player_by_id(entry["player_id"])
        from_zone = entry["from_zone"]
        graveyard_grant = entry["grant"]
        obj.summoning_sick = True
        # RULE 614.1: a tap-land enters the battlefield tapped —
        # including a shock/check/fast/slow land's conditional shape
        # (payment choice or board-state check), resolved by
        # `enter_land_tapped`.
        self.enter_land_tapped(obj)
        # RULE 122.6 / 614.12: "this land enters with N <kind> counters" (Dark Depths, Gemstone Mine) is a replacement
        # on entry, so the counters are on it before ENTERS_BATTLEFIELD and before any state trigger looks at it. A
        # played land was never cast, so there is no paid X (0).
        self._apply_entry_counters(obj)
        self.state.add_to_battlefield(obj)
        player.lands_played_this_turn += 1
        if graveyard_grant is not None and graveyard_grant.source is not None:
            used = getattr(graveyard_grant.source, "graveyard_cast_types_this_turn", set())
            graveyard_grant.source.graveyard_cast_types_this_turn = used | {"land"}
            if graveyard_grant.outside_game:
                graveyard_grant.source.cross_zone_play_used_turn = self.state.internal_turn.number
        self.state.record_stat(player.id, "land", name=obj.name)
        self.state.fire_event(
            GameEvent(
                EventType.LAND_PLAYED,
                player_id=player.id,
                card_id=obj.card.id,
                land=obj.name,
                # RULE 305.1 / 601.2a: "played a card from exile" (Visions of Phyrexia) counts lands too.
                from_exile=from_zone == "exile",
                # RULE 305.1 (PAR-236): "play a land from anywhere other than your hand" (Shadow of the Goblin).
                from_hand=from_zone == Zone.HAND.value,
                from_zone=from_zone,
                # A "whenever you play another land" trigger (City of
                # Traitors) needs to exclude its own play event via
                # `effect_binder`'s "group"/"other" subject condition.
                instance_id=obj.instance_id,
            )
        )
        self.state.fire_event(
            GameEvent(
                EventType.ENTERS_BATTLEFIELD,
                from_zone=from_zone,
                controller_id=player.id,
                object=obj.name,
                instance_id=obj.instance_id,
                object_types=sorted(obj.type_words),
                # RULE 305.1: played, not put — "enter without being played" (PAR-119).
                played=True,
            )
        )
        # RULE 117.3c: taking an action reclaims priority for its taker.
        # (`GameEngine.give_priority`'s two state writes: this runs on the rules engine, also after an undo.)
        self.state.priority_player_index = self.state.players.index(player)
        self.state.priority_passed.clear()

    def _open_enter_choice_state(self, obj: GameObject) -> None:
        """RULE 614.12 / 400.7: record the permanent now awaiting an "as ~ enters" answer in `GameState`.

        Only the object and its zone visit are stored; the open effect, the remaining queue and the path the entry
        continues on are re-derived from them (`_take_enter_choice`), so clone/undo keep the pipeline intact."""
        self.state.pending_enter_choice = {"obj": obj, "incarnation": obj.zone_incarnation, "batch": False}

    def _take_enter_choice(self) -> tuple[Optional[GameObject], Optional[Any], Optional[Callable[[], None]]]:
        """Consume the pending entry choice: ``(object, open effect, continuation)``.

        The continuation drops the answered effect from the object's queue and offers the next one, ending in the
        path the entry runs on (`_enter_choice_exit`). A batch entrant (`restore_batch_runtime`) only drops the
        answered effect; the batch re-offers the rest itself. All ``None`` when nothing is pending or the object
        left the zone visit that asked (RULE 400.7: the answer would otherwise hit a new object)."""
        entry = self.state.pending_enter_choice
        self.state.pending_enter_choice = None
        if not entry:
            return None, None, None
        obj = entry["obj"]
        if obj.zone_incarnation != entry["incarnation"]:
            return None, None, None
        queue = obj.enter_choice_effects
        effect = queue[0] if queue else None
        remaining = queue[1:]
        if isinstance(effect, ChooseColorReplacement) and effect.count > 1:
            # "choose two colors": one prompt per colour, as `_offer_enter_choices` queues them.
            remaining = [ChooseColorReplacement(count=effect.count - 1), *remaining]

        def _next() -> None:
            obj.enter_choice_effects = remaining
            if not entry["batch"]:
                self._offer_enter_choices(obj, self._enter_choice_exit(obj))

        return obj, effect, _next

    def _enter_choice_exit(self, obj: GameObject) -> Callable[[], None]:
        """Where ``obj``'s entry continues once every queued "as ~ enters" choice is answered, derived from the
        state-owned entry records (a resolving permanent spell, a land being played, a token being created)."""
        spell = self.state.pending_permanent_entry
        if spell and spell["obj"] is obj:
            return lambda: self._resolve_permanent_spell(spell["item"], obj, after_enter_choices=True)
        land = self.state.pending_land_entry
        if land and land["obj"] is obj:
            return lambda: self._finish_land_entry(land)
        token = self.state.pending_token_entry
        if token and token["obj"] is obj:
            return lambda: self._finish_token_entry(token)
        return lambda: None

    def _offer_enter_choices(self, obj: GameObject, continuation: Callable[[], None]) -> None:
        """RULE 601.2b: offer ``obj``'s queued "as it enters, choose a
        creature type/color" pick(s) *before* it's added to the battlefield —
        the `enter_choice_effects` sibling of `_offer_enter_as_copy`.

        Offers one at a time (a card only ever has one in the pool this
        engine models, but the queue shape mirrors `enter_choice_effects`
        exactly in case a future card stacks two): pops the first queued
        effect, opens its `pending_choice`, and stashes a continuation that
        re-enters this method for whatever remains before finally calling
        ``continuation``. Calls ``continuation`` immediately once the queue
        is empty (or was empty to begin with — nothing to choose, nothing
        pauses), same as `_offer_enter_as_copy`'s no-legal-target case.
        """
        # RULE 614.12 / 702.82a: use the prospective entrant's own keyword
        # after copying or turning face down has settled its characteristics.
        if continuous.loses_abilities_on_entering(self.state, obj):
            # RULE 613.1f: its "as ~ enters" choices (devour, amplify, riot, a chosen type) are abilities already lost.
            obj.enter_choice_effects = []
            continuation()
            return
        devour_params = obj.parametric_keywords.get("devour", {})
        devour = devour_params.get("n")
        if not obj.enter_choice_effects and devour is not None and not obj.devour_entry_prepared:
            from ..effects.devour_entry import DevourEntryEffect

            obj.devour_entry_prepared = True
            obj.enter_choice_effects = [DevourEntryEffect(devour, source=obj, quality=devour_params.get("quality"))]
        # RULE 614.12 / 702.38a: Amplify's reveal is an as-enters choice, offered once per entry like Devour's
        # (they share the per-entry flag: no card has both).
        amplify = obj.parametric_keywords.get("amplify", {}).get("n")
        if not obj.enter_choice_effects and amplify is not None and not obj.devour_entry_prepared:
            from ..effects.amplify_entry import AmplifyEntryEffect

            obj.devour_entry_prepared = True
            obj.enter_choice_effects = [AmplifyEntryEffect(amplify, source=obj)]
        if not obj.enter_choice_effects and not obj.riot_entry_prepared:
            # RULE 614.12 / 702.136: after copy/characteristic choices, check
            # the would-be permanent, including Riot granted by existing statics.
            from ..riot import entry_instances, entry_keyword_instances
            obj.riot_entry_prepared = True
            obj.enter_choice_effects = [ChooseRiotReplacement() for _ in range(entry_instances(self.state, obj))]
            if "unleash" not in obj.intrinsic_keywords:
                # RULE 702.98a / 614.12: Unleash granted by another permanent ("Other Dogs you control have unleash",
                # Tesak) is the same as-enters "you may have it enter with an additional +1/+1 counter" choice.
                obj.enter_choice_effects += [
                    ChooseEnterCounterReplacement(options=[dict(option) for option in UNLEASH_COUNTER_OPTIONS],
                                                  description="Unleash")
                    for _ in range(entry_keyword_instances(self.state, obj, "unleash"))
                ]
        if not obj.enter_choice_effects:
            continuation()
            return
        effect = obj.enter_choice_effects[0]
        remaining = obj.enter_choice_effects[1:]
        if isinstance(effect, ChooseEnterCounterReplacement) and effect.escape_only and not obj.cast_via_escape:
            # RULE 702.138: "escapes with your choice" applies only to this escaped entry.
            obj.enter_choice_effects = remaining
            self._offer_enter_choices(obj, continuation)
            return
        if getattr(effect, "is_enter_effect", False):
            # RULE 614.12: these instructions run before any entry event.
            # Consume the instruction before asking, so snapshots retain its remainder.
            obj.enter_choice_effects = remaining
            outer_actor = self.context.acting_player_id
            self.context.acting_player_id = obj.controller_id
            entry_before = self.state.pending_permanent_entry
            try:
                effect.apply(self.context)
            finally:
                self.context.acting_player_id = outer_actor
            if self.state.pending_choice:
                self.state.pending_choice["entry_effect"] = True
            elif entry_before is not None and self.state.pending_permanent_entry is None:
                # RULE 614.12: the instruction replaced the entry itself (Mox Diamond's "if you
                # don't, put it into its owner's graveyard") -- nothing is left to enter.
                return
            else:
                self._offer_enter_choices(obj, continuation)
            return
        if isinstance(effect, ChooseColorReplacement) and effect.count > 1:
            # "choose two colors": one prompt per colour, the next one offered once this is answered.
            remaining = [ChooseColorReplacement(count=effect.count - 1), *remaining]

        def _next() -> None:
            obj.enter_choice_effects = remaining
            self._offer_enter_choices(obj, continuation)

        if isinstance(effect, ChooseTributeReplacement):
            self._offer_tribute(obj, effect, _next)
            return
        if isinstance(effect, ChooseCardNameReplacement) and effect.look_at_opponent_hand:
            # "…look at an opponent's hand, then choose any card name": the look is a pre-entry step of its own, ahead of the
            # naming (which then runs as a plain `ChooseCardNameReplacement`).
            naming = ChooseCardNameReplacement(card_filter=effect.card_filter)
            obj.enter_choice_effects = [LookAtOpponentHandReplacement(), naming, *remaining]
            self._offer_enter_choices(obj, continuation)
            return
        if isinstance(effect, LookAtOpponentHandReplacement):
            self._offer_look_at_opponent_hand(obj, effect, remaining, continuation, _next)
            return
        if isinstance(effect, ChooseRiotReplacement):
            kind = "riot"
            prompt = f"{obj.name}: Riot — +1/+1-Marke oder Haste?"
            options = [{"id": "counter", "label": "+1/+1-Marke"}, {"id": "haste", "label": "Haste"}]
        elif isinstance(effect, ChooseCreatureTypeReplacement):
            kind = "choose_creature_type"
            prompt = "Kreaturentyp wählen"
            options = [{"id": t, "label": t} for t in _creature_type_options(self.state, obj.controller_id)]
            if not options:
                from ...models.cards.creature_types import CREATURE_SUBTYPES
                options = [{"id": t, "label": t} for t in sorted(CREATURE_SUBTYPES)]
        elif isinstance(effect, ChooseCardTypeReplacement):
            kind = "choose_card_type"
            prompt = "Kartentyp wählen"
            options = [{"id": quality, "label": label} for quality, label in _CARD_TYPE_OPTIONS]
        elif isinstance(effect, ChooseBasicLandTypeReplacement) and effect.any_land_type:
            kind = "choose_land_type"  # RULE 305.6 / 205.3i: any land type that exists, not just the five basic ones
            prompt = "Landtyp wählen"
            options = [{"id": t, "label": t} for t in land_type_options()]
        elif isinstance(effect, ChooseBasicLandTypeReplacement):
            kind = "choose_basic_land_type"
            prompt = "Standard-Landtyp wählen"
            options = [{"id": t, "label": t} for t in _BASIC_LAND_TYPE_OPTIONS]
        elif isinstance(effect, ChooseNamedModeReplacement):
            kind = "choose_named_mode"
            prompt = "Modus wählen"
            options = [{"id": label.strip().lower(), "label": label} for label in effect.options]
        elif isinstance(effect, ChooseEnterCounterReplacement):
            # RULE 614.1 + 122.1b: "enters with your choice of a flying counter
            # or a first strike counter" — the option id is the index, since
            # two options may share a kind and differ only in amount.
            kind = "choose_enter_counter"
            prompt = "Marke wählen, mit der es ins Spiel kommt"
            options = [
                {"id": str(i), "label": ("keine Marke" if not o["count"] else
                                         f"{o['count']}× {o['kind']}" if o["count"] > 1 else o["kind"])}
                for i, o in enumerate(effect.options)
            ]
        elif isinstance(effect, ChooseCardNameReplacement):
            kind = "choose_card_name"
            prompt = "Kartenname wählen"
            # Unlike every other RULE 601.2b pick above, the answer space
            # isn't enumerable (any Magic card is a legal name, not just one
            # on this board) — the battlefield's own names are offered as
            # convenience suggestions only, the same idiom `_request_name_card`
            # uses; `_resume_choose_creature_type` accepts any string for this kind.
            options = [
                {"id": name, "label": name}
                for name in sorted({o.card.name for o in self.state.battlefield})
            ]
            if effect.card_filter:
                # MEC-134 (RULE 201.3): "a nonland card name" -- suggest only names the filter allows, opposing cards
                # first (every printed name lock is aimed at what the opponents play); a typed answer is validated on resume.
                options = self._named_choice_options(
                    self.state.player_by_id(obj.controller_id), "card_name", [], effect.card_filter,
                    prefer_opponents=True,
                )
        elif isinstance(effect, ChooseNumberReplacement):
            kind = "choose_number"
            prompt = "Zahl wählen"
            # Sanctum Prelate keeps its unbounded free-text choice; printed
            # ranges (Uhura, Talion) enumerate only their legal numbers.
            options = ([{"id": str(n), "label": str(n)}
                        for n in range(effect.minimum, effect.maximum + 1)]
                       if effect.maximum is not None else [])
        elif isinstance(effect, ChooseOpponentReplacement):
            kind = "choose_opponent_on_enter"
            prompt = "Spieler wählen" if effect.include_self else "Gegner wählen"
            options = [
                {"id": p.id, "label": p.name}
                for p in self.state.living_players() if effect.include_self or p.id != obj.controller_id
            ]
        else:
            kind = "choose_color"
            prompt = "Farbe wählen"
            options = [
                {"id": color, "label": label} for color, label in self._ANY_COLOR_LABELS.items()
                if color not in obj.chosen_colors  # a second pick must differ from the first
            ]

        if not options and kind not in ("choose_card_name", "choose_number"):
            # RULE 601.2b's choice still has to happen in principle, but
            # with no legal answer (e.g. a puzzle board with no creature
            # cards anywhere) there's nothing to pause on — chosen_type/
            # chosen_color stays None, and every dependent selector then
            # just matches nothing, the same safe fallback an ordinary
            # unset subtype/colour filter already gets. ``choose_card_name``/
            # ``choose_number`` are exempt: a free-text choice has a legal
            # answer (any string/integer) regardless of whether the board
            # offers any suggestions.
            _next()
            return

        self._open_enter_choice_state(obj)
        if kind == "riot":
            self.state.pending_riot_entry = obj
        self.open_choice({
            "kind": kind,
            "player_id": obj.controller_id,
            "prompt": prompt,
            "options": options,
            **({"card_filter": dict(effect.card_filter)} if kind == "choose_card_name" and effect.card_filter else {}),
            **({"free_text": True} if kind == "choose_card_name" or (kind == "choose_number" and not options) else {}),
            **({"number_min": effect.minimum, "number_max": effect.maximum} if kind == "choose_number" else {}),
            **({"entry_effect": bool(self.state.pending_permanent_entry)} if kind == "riot" else {}),
        })

    def _offer_look_at_opponent_hand(
        self, obj: GameObject, effect: LookAtOpponentHandReplacement, remaining: list[GameEffect],
        continuation: Callable[[], None], resume: Callable[[], None],
    ) -> None:
        """RULE 601.2b: "As ~ enters, look at an opponent's hand, then choose any card name." (Sorcerous Spyglass,
        Anointed Peacekeeper) -- the looking half. The controller sees the hand through the choice only its decider ever
        receives (RULE 400.2); with several opponents the pick of whose hand is a pre-entry choice of its own, asked first.
        Nothing to look at (no opponent, an empty hand) simply moves on to the naming step."""
        opponents = [p for p in self.state.living_players() if p.id != obj.controller_id]
        if len(opponents) > 1 and obj.chosen_player_id not in {p.id for p in opponents}:
            obj.enter_choice_effects = [ChooseOpponentReplacement(), effect, *remaining]
            self._offer_enter_choices(obj, continuation)
            return
        owner = next((p for p in opponents if len(opponents) == 1 or p.id == obj.chosen_player_id), None)
        if owner is None or not owner.hand:
            resume()
            return
        self._open_enter_choice_state(obj)
        self.look_at_hand(self.state.player_by_id(obj.controller_id), owner, source=obj, extra={"enter_look": True})

    def _offer_tribute(self, obj: GameObject, effect: ChooseTributeReplacement, resume: Callable[[], None]) -> None:
        """RULE 702.104a Tribute N: "an opponent of your choice may put N +1/+1 counters on it" as it enters.

        With several opponents the controller picks one first (`tribute_opponent`); the chosen opponent then
        answers `tribute`. Without a living opponent there is nobody to pay, so tribute simply isn't paid."""
        opponents = [p for p in self.state.living_players() if p.id != obj.controller_id]
        if not opponents:
            resume()
            return
        self._open_enter_choice_state(obj)
        self.state.pending_tribute_entry = obj
        entry_effect = bool(self.state.pending_permanent_entry)
        if len(opponents) == 1:
            self._open_tribute_payment(obj, effect.n, opponents[0].id, entry_effect)
            return
        self.open_choice({
            "kind": "tribute_opponent",
            "player_id": obj.controller_id,
            "prompt": f"{obj.name}: Tribute {effect.n} — Gegner wählen",
            "options": [{"id": p.id, "label": p.name} for p in opponents],
            "tribute_n": effect.n,
            "entry_effect": entry_effect,
        })

    def _open_tribute_payment(self, obj: GameObject, n: int, opponent_id: str, entry_effect: bool) -> None:
        self.open_choice({
            "kind": "tribute",
            "player_id": opponent_id,
            "prompt": f"{obj.name}: Tribute {n} — {n}× +1/+1-Marke darauf legen?",
            "options": [{"id": "pay", "label": f"{n}× +1/+1-Marke"}, {"id": "decline", "label": "Nein"}],
            "tribute_n": n,
            "entry_effect": entry_effect,
        })

    @continuations.choice("tribute_opponent", answer=continuations.ANSWER_STR, rule="702.104a")
    def _resume_tribute_opponent(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        obj = self.state.pending_tribute_entry
        if obj is None:
            raise ValueError("no pending Tribute entrant")
        valid = [str(o["id"]) for o in choice["options"]]
        picked = str(answer) if answer is not None and str(answer) in valid else valid[0]
        self._open_tribute_payment(obj, int(choice["tribute_n"]), picked, bool(choice.get("entry_effect")))

    @continuations.choice("tribute", answer=continuations.ANSWER_STR, rule="702.104a")
    def _resume_tribute(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        obj = self.state.pending_tribute_entry
        self.state.pending_tribute_entry = None
        if obj is None:
            raise ValueError("no pending Tribute entrant")
        if answer == "pay":
            # RULE 702.104b: tribute was paid once the opponent chose the counters, even if a replacement
            # later prevents them. RULE 122.6: they join the other entry counters in one placement.
            obj.tribute_paid = True
            n = int(choice["tribute_n"])
            obj.entry_bonus_counters["+1/+1"] = obj.entry_bonus_counters.get("+1/+1", 0) + n
        if choice.get("entry_effect"):
            obj.enter_choice_effects = obj.enter_choice_effects[1:]
            self.state.pending_enter_choice = None
        else:
            _, _, continuation = self._take_enter_choice()
            if continuation is not None:
                continuation()

    @continuations.choice("riot", answer=continuations.ANSWER_STR, rule="702.136")
    def _resume_riot(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        obj = self.state.pending_riot_entry
        self.state.pending_riot_entry = None
        if obj is None:
            raise ValueError("no pending Riot entrant")
        if answer == "counter":
            # RULE 122.6: collect the extra counter with all other entry counters,
            # so Doubling Season sees one combined placement before ETB triggers.
            obj.entry_bonus_counters["+1/+1"] = obj.entry_bonus_counters.get("+1/+1", 0) + 1
        else:
            # Declining Riot's optional counter grants haste, even if another
            # effect would prohibit counters (RULE 702.136a / 101.2).
            obj.riot_entry_haste = True
        if choice.get("entry_effect"):
            # The state-owned permanent entry resumes after the handler, also
            # in a cloned/undone position where the old callback is unavailable.
            obj.enter_choice_effects = obj.enter_choice_effects[1:]
            self.state.pending_enter_choice = None
        else:
            _, _, continuation = self._take_enter_choice()
            if continuation is not None:
                continuation()

    @continuations.choice(
        "choose_creature_type", "choose_color", "choose_named_mode",
        "choose_basic_land_type", "choose_land_type", "choose_card_type", "choose_card_name", "choose_number", "choose_opponent_on_enter",
        "choose_enter_counter",
        answer=continuations.ANSWER_STR,
        rule="601.2b",
    )
    def _resume_choose_creature_type(
        self, choice: dict[str, Any], answer: Optional[str]
    ) -> None:
        """Answer a pending `choose_creature_type`/`choose_color` choice
        (RULE 601.2b), then resume whatever `_offer_enter_choices` deferred —
        which may open the *next* queued choice rather than finishing entry
        outright.

        A mandatory choice (there's no "decline" option offered at all): an
        unrecognized/missing ``answer`` defaults to the first offered option,
        the same treatment `_resume_add_mana_any_color` gives a
        missing mandatory answer, so a dependent selector is never silently
        starved by a skipped pick. ``choose_card_name`` is the one exception —
        like `_resume_name_card`, its answer isn't validated against
        the offered (suggestion-only) options at all; a missing answer names
        the empty string for an unqualified name choice. A qualified name
        choice remains pending until its answer satisfies the qualifier.
        """
        if choice["kind"] == "choose_card_name" and choice.get("card_filter"):
            if not self._validated_card_name(choice["player_id"], answer, choice.get("card_filter")):
                self.open_choice(choice)
                return
        obj, effect, continuation = self._take_enter_choice()

        options = choice["options"]
        if choice["kind"] == "choose_card_name":
            # RULE 201.3: a name the game knows to fail the printed qualifier ("nonland") is no legal pick and names nothing.
            chosen = self._validated_card_name(choice["player_id"], answer, choice.get("card_filter"))
        elif choice["kind"] == "choose_number":
            # Invalid mandatory answers use the lowest legal number, as for
            # the other mandatory choices; this is not a printed default.
            minimum = choice.get("number_min", 0)
            maximum = choice.get("number_max")
            try:
                number = int(str(answer))
            except (TypeError, ValueError):
                number = minimum
            if number < minimum or (maximum is not None and number > maximum):
                number = minimum
            chosen = str(number)
        else:
            valid_ids = {str(o["id"]) for o in options}
            chosen = str(answer) if answer is not None and str(answer) in valid_ids else (
                str(options[0]["id"]) if options else None
            )
        if obj is not None and chosen is not None:
            if choice["kind"] in ("choose_creature_type", "choose_basic_land_type", "choose_card_type"):
                obj.chosen_type = chosen
            elif choice["kind"] == "choose_land_type":
                obj.chosen_land_type = chosen
            elif choice["kind"] == "choose_named_mode":
                obj.chosen_mode = chosen
            elif choice["kind"] == "choose_card_name":
                obj.chosen_card_name = chosen
            elif choice["kind"] == "choose_number":
                obj.chosen_number = int(chosen)
            elif choice["kind"] == "choose_opponent_on_enter":
                obj.chosen_player_id = chosen
            elif choice["kind"] == "choose_enter_counter":
                picked = effect.options[int(chosen)] if effect is not None else None
                if picked is not None:
                    self._add_entry_counters(obj, picked["kind"], picked["count"])
            else:
                obj.chosen_color = obj.chosen_color or chosen
                obj.chosen_colors.append(chosen)
        if continuation is not None:
            continuation()
    def _has_read_ahead_as_entering(self, obj: GameObject) -> bool:
        """RULE 702.155 / 614.12: printed Read Ahead, or one granted by a permanent already on the battlefield
        ("Sagas you control have read ahead", Barbara Wright) -- several instances behave as one (702.155b ruling)."""
        if "read_ahead" in obj.intrinsic_keywords:
            return True
        from ..riot import entry_keyword_instances
        return entry_keyword_instances(self.state, obj, "read_ahead") > 0

    def _offer_read_ahead(self, obj: GameObject, continuation: Callable[[], None]) -> None:
        """RULE 702.155/715.3b: a Saga with Read Ahead lets its controller
        choose a number from 1 to its final chapter number as it enters,
        instead of the ordinary single lore counter — offered *before*
        battlefield entry, alongside `_offer_enter_as_copy`/
        `_offer_enter_choices` (same continuation-passing shape).

        RULE 702.155a: only the chapter ability whose number *exactly*
        matches the chosen count fires — every lower chapter is skipped for
        good (not merely delayed), so a choice of N doesn't replay chapters
        1..N-1 first. `_finish` in `_resolve_permanent_spell` reads the
        stashed `_pending_read_ahead_count` and passes it straight to
        `GameState.add_to_battlefield`'s ``saga_lore_override``, which seeds
        the Saga with that many counters and fires one `SAGA_CHAPTER` event
        for that exact count — the same single-event shape an ordinary
        Saga's entry uses for chapter 1.
        """
        final = _saga_final_chapter(obj.card)
        if (
            obj.is_token
            or not obj.card.is_saga
            or final <= 1
            or not self._has_read_ahead_as_entering(obj)
        ):
            continuation()
            return
        self._pending_read_ahead_obj = obj
        self._pending_read_ahead_continuation = continuation
        self.open_choice({
            "kind": "read_ahead",
            "player_id": obj.controller_id,
            "prompt": f"{obj.name}: Voraus lesen — Kapitelmarke wählen (1-{final})",
            "options": [{"id": str(n), "label": f"Kapitel {n}"} for n in range(1, final + 1)],
        })
    @continuations.choice("read_ahead", answer=continuations.ANSWER_STR, rule="715.3")
    def _resume_read_ahead(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `read_ahead` choice (RULE 702.155), then resume
        whatever `_offer_read_ahead` deferred.

        A mandatory choice (no "decline" option is ever offered): an
        unrecognized/missing ``answer`` defaults to 1 (no read-ahead), the
        same missing-mandatory-answer treatment `_resume_choose_creature_type` gives.
        """
        obj = self._pending_read_ahead_obj
        continuation = self._pending_read_ahead_continuation
        self._pending_read_ahead_obj = None
        self._pending_read_ahead_continuation = None

        valid_ids = {str(o["id"]) for o in choice["options"]}
        chosen = str(answer) if answer is not None and str(answer) in valid_ids else "1"
        self._pending_read_ahead_count = int(chosen) if obj is not None else None
        if continuation is not None:
            continuation()
