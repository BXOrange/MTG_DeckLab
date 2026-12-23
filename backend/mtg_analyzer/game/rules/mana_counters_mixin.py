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

import copy
import re
from typing import Any, Callable, Optional, Sequence, Union

from ...models.cards import card_query
from ...models.cards.card import Card
from ...models.game.emblem import Emblem
from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import DelayedTrigger, GameState, StackItem
from ...models.mana.mana_cost import ManaCost
from ...models.game.player import Player
from ...parser.oracle.catalogue.keywords import parse_keywords
from ...parser.oracle.catalogue.saga import all_chapter_numbers
from .. import card_registry, combat, continuous, copy_mechanics, dungeons, face_down, variants
from ..combat import is_protected_from
from ..costs import DISCARD_HAND, ActivationCost, parse_activation_cost
from ..mana_abilities import restriction_predicate_for_cast
from ..counter_kinds import counter_totals
from ..effects.core import (
    _apply_effects_partitioned,
    AddCountersEffect,
    CompleteDungeonEffect,
    VentureIntoTheDungeonEffect,
    AddPlayerCountersEffect,
    BecomeMonarchEffect,
    CantBeCounteredEffect,
    ChooseColorReplacement,
    ChooseCreatureTypeReplacement,
    ChooseNamedModeReplacement,
    DiscardEffect,
    DrawCardEffect,
    LoseLifeEffect,
    ReturnUncastExiledEffect,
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
    SiegeDefeatedEffect,
    StaticAbility,
    StaticEffect,
    TakeInitiativeEffect,
    TriggeredAbility,
    WardEffect,
    WinConditionEffect,
)
from ..targeting import TargetSpec, collapse_groups, expand_counts, legal_targets
from .. import continuations

def _saga_final_chapter(card: Card) -> int:
    """The highest chapter number a Saga has (RULE 715.2c), 0 if unreadable.

    Read off the oracle text's roman-numeral chapter markers ("I —", "II, III —",
    "IV —"); the largest is the final chapter. Shares its numeral grammar with
    the oracle-parser front-end's chapter-ability recognition
    (`parser.oracle.catalogue.saga`, RULE 715.2d) rather than duplicating it."""
    return max(all_chapter_numbers(card.oracle_text or ""), default=0)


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


def _counter_totals(target: Union[GameObject, Player]) -> dict[str, int]:
    """The ``{kind: amount}`` counters ``target`` currently carries.

    A `GameObject`'s own `counters` dict, or (PAR-2 — Price of Betrayal's
    "target artifact, creature, planeswalker, or **opponent**") a `Player`'s
    poison folded in alongside their generic `counters` dict: RULE 122.5
    lets "remove counters" name a player's poison/energy/experience just as
    freely as a permanent's +1/+1s, but `Player.poison` is its own attribute
    (`Player.add_counters`), not part of `Player.counters`.
    """
    return counter_totals(target)



#: The `Player.counters` key of {E} (RULE 107.14); its removal is logged for `energy_paid_or_lost_this_turn_at_least`.
ENERGY_COUNTER = "energy"

class ManaCountersMixin:
    """Resolve-time mana production, +1/+1-family counters, randomness (RULE 106.4/122/613)."""

    def add_mana(
        self, player: Player, color: str, amount: int = 1, keep_until: Optional[str] = None,
        restriction: Optional[dict] = None,
    ) -> None:
        """Add ``amount`` mana of ``color`` straight to ``player``'s pool
        (RULE 106.4) — a spell's own bare "Add {B}." resolve-time body
        (Dark Ritual-shaped), as opposed to a permanent's mana ability
        (`game/mana_abilities.py`, tapped for mana outside the stack
        entirely, never routed through this engine at all). ``keep_until`` is "until end of turn, you don't lose this
        mana as steps and phases end" (`ManaPool.kept`).
        """
        player.mana_pool.add(color, amount, restriction=restriction, keep_until=keep_until)
    #: German labels for the interactive "add one mana of any color" choice.
    _ANY_COLOR_LABELS: dict[str, str] = {
        "W": "Weiß", "U": "Blau", "B": "Schwarz", "R": "Rot", "G": "Grün",
    }
    #: Labels for a narrowed mana-*type* offer. RULE 106.1b: colorless isn't
    #: a colour, so a plain "add one mana of any color" never offers {C} —
    #: but "any type that permanent produced" (Kinnan) can, since a Basalt
    #: Monolith produces exactly that.
    _MANA_TYPE_LABELS: dict[str, str] = {**_ANY_COLOR_LABELS, "C": "Farblos"}
    #: Labels for the fixed non-colour alternatives a "protection from X or from the color of your choice" pick offers.
    _PROTECTION_QUALITY_LABELS: dict[str, str] = {"artifacts": "Artefakte", "creatures": "Kreaturen"}
    #: The card-type protection qualities offered by a "card type of your choice" pick.
    _CARD_TYPE_QUALITIES: tuple[str, ...] = ("creatures", *combat._CARD_TYPE_PROTECTIONS)
    @continuations.choice('copied_mana_option', answer=continuations.ANSWER_STR, rule='707.10')
    def _resume_copied_mana_option(self, choice, answer):
        from ..effects.copied_mana_ability import choose_option

        choose_option(self, answer)

    def add_mana_any_color(
        self, player: Player, colors: Optional[list[str]] = None, amount: int = 1,
        keep_until: Optional[str] = None, restriction: Optional[dict] = None,
    ) -> None:
        """Open the interactive colour choice for a resolve-time "add one
        mana of any color" effect (RULE 106.4) — e.g. Deathrite Shaman's
        graveyard-exile ability, which targets and so can never be a
        `mana_abilities.py` mana ability at all (RULE 605.1a excludes any
        ability that requires a target), unlike an ordinary dual land's
        pre-declared tap-for-mana choice.

        ``colors`` narrows the offer to a specific set — Kinnan's "one mana
        of any type **that permanent produced**", where the menu is whatever
        the land or rock actually just made rather than all five colours.
        With a single option there is nothing to decide, so the mana is
        added outright; with none, nothing happens at all.

        ``amount`` (ENG-27, Carpet of Flowers' "add **X** mana of any one
        color") is how many of the *one* chosen colour to add — still a
        single colour decision, just not always a single mana of it.
        ``amount <= 0`` adds nothing and never opens a choice (an "any one
        color" ability whose count comes off the board, like Carpet of
        Flowers' target-dependent X, can resolve to zero real targets/count).

        Opens an `add_mana_any_color` `pending_choice`;
        `_resume_add_mana_any_color` finishes it by adding
        ``amount`` mana of the chosen colour to ``player``'s pool.
        """
        offered = list(colors) if colors is not None else list(self._ANY_COLOR_LABELS)
        if not offered or amount <= 0:
            return
        if len(offered) == 1:
            self.add_mana(player, offered[0], amount, keep_until=keep_until, restriction=restriction)
            return
        self.open_choice({
            "kind": "add_mana_any_color",
            "player_id": player.id,
            "amount": amount,
            "prompt": "Farbe für die Manaerzeugung wählen",
            "options": [
                {"id": color, "label": self._MANA_TYPE_LABELS.get(color, color)}
                for color in offered
            ],
            **({"keep_until": keep_until} if keep_until else {}),
            # RULE 106.6 / 605.3a: "Spend this mana only to cast Dragon spells." rides the pick to the pool.
            **({"restriction": dict(restriction)} if restriction else {}),
        })
    @continuations.choice("add_mana_any_color", answer=continuations.ANSWER_STR, rule="106.4")
    def _resume_add_mana_any_color(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `add_mana_any_color` choice.

        A mandatory choice (RULE 106.4 mana must have a colour) — an
        unrecognized or missing ``answer`` defaults to the first colour
        ("W") rather than adding nothing, the same "defaults instead of
        dropping the effect" treatment `_resume_trigger_mode` gives
        a missing mode answer.
        """
        player = self.state.player_by_id(choice["player_id"])
        offered = [o["id"] for o in choice.get("options") or []]
        color = answer if answer in offered else (offered[0] if offered else "W")
        self.add_mana(
            player, color, int(choice.get("amount", 1) or 1), keep_until=choice.get("keep_until"),
            restriction=choice.get("restriction"),
        )
    def grant_protection_choice(
        self, target: GameObject, player: Player, allow_colorless: bool = False,
        also: Optional[list[GameObject]] = None, extra_qualities: Sequence[str] = (), card_types: bool = False,
    ) -> None:
        """Open the interactive "protection from the colour of your choice"
        pick (RULE 702.16, Mother/Giver of Runes) for ``target``.

        Opens a `grant_protection_color` `pending_choice` carrying the target's
        instance id; `_resume_grant_protection_color` finishes it by adding
        the chosen quality to ``target.temp_protections`` (cleared at cleanup).
        ``allow_colorless`` adds Giver of Runes' extra "colorless" option;
        ``extra_qualities`` adds further fixed alternatives ("protection from artifacts or from the color of your choice",
        Apostle's Blessing), each a RULE 702.16a quality word the protection readers already know.
        """
        options = [{"id": color, "label": label} for color, label in self._ANY_COLOR_LABELS.items()]
        if allow_colorless:
            options.append({"id": "colorless", "label": "Farblos"})
        if card_types:
            # RULE 702.16a / 205.2a: "protection from the card type of your choice" (Pippin) -- the pick is a card type,
            # not a colour, from the types a protection quality can name (`combat._CARD_TYPE_PROTECTIONS` plus creatures).
            options = [{"id": quality, "label": self._PROTECTION_QUALITY_LABELS.get(quality, quality)}
                       for quality in self._CARD_TYPE_QUALITIES]
        for quality in extra_qualities:
            options.append({"id": quality, "label": self._PROTECTION_QUALITY_LABELS.get(quality, quality)})
        self.open_choice({
            "kind": "grant_protection_color",
            "player_id": player.id,
            "target_id": target.instance_id,
            # One pick, several recipients ("target creature and each other creature that shares a color
            # with it", MEC-126) — `target_id` stays the first so a single-target reader is unchanged.
            "target_ids": [target.instance_id, *(o.instance_id for o in (also or []))],
            "target_visits": [(obj.instance_id, obj.zone_incarnation) for obj in [target, *(also or [])]],
            "prompt": "Farbe für den Schutz wählen",
            "options": options,
        })
    @continuations.choice(
        "grant_protection_color",
        answer=continuations.ANSWER_STR,
        rule="702.16",
    )
    def _resume_grant_protection_color(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `grant_protection_color` choice — a mandatory pick
        (an unrecognized/missing answer defaults to the first colour "W",
        the same treatment `_resume_add_mana_any_color` gives)."""
        valid_ids = {option["id"] for option in choice["options"]}
        quality = answer if answer in valid_ids else choice["options"][0]["id"]
        visits = dict(choice.get("target_visits") or [])
        for instance_id in choice.get("target_ids") or [choice["target_id"]]:
            target = self.state.find_object(instance_id)
            if (target is None or target.zone != Zone.BATTLEFIELD
                    or target.zone_incarnation != visits.get(instance_id, target.zone_incarnation)):
                continue  # RULE 608.2b: target left — the grant simply does nothing
            target.temp_protections.add(quality)
    def random_int(self, n: int) -> int:
        """A uniform random integer in ``[0, n)`` (RULE 706 randomization —
        "choose … at random", coin flips), reproducible from the game state.

        Derives the value from ``(rng_seed, rng_counter)`` and advances the
        counter, so a given seed produces a fixed sequence that survives a
        `GameState.clone()`/undo unchanged (a live `random.Random` on the
        engine wouldn't travel with the cloned state). ``n <= 0`` returns 0.
        """
        import random  # stdlib, function-scoped: only the rare random effect needs it

        if n <= 0:
            return 0
        # Combine seed + counter into a single int seed (a tuple isn't a valid
        # `random.Random` seed) — a large odd multiplier keeps successive
        # counters well-separated in the sequence.
        combined = self.state.rng_seed * 6364136223846793005 + self.state.rng_counter
        value = random.Random(combined).randrange(n)
        self.state.rng_counter += 1
        return value
    def random_choice(self, options: list[Any]) -> Any:
        """One uniformly-random element of ``options`` (RULE 706), reproducibly
        — the list form of `random_int`. Returns ``None`` for an empty list."""
        if not options:
            return None
        return options[self.random_int(len(options))]
    #: RULE 705 sanity ceiling on how many physical coins one flip instruction
    #: may stack up to (each "ignore one" replacement doubles it); not a rule —
    #: it only keeps a hostile pile of replacements from wedging the loop.
    _MAX_COINS_PER_FLIP = 64

    def coin_flip(self, player: Optional[Player] = None) -> bool:
        """A reproducible coin flip (RULE 705) — ``True`` for "heads" (a win).

        Fires the pre-flip `EventType.FLIP_COIN` (replaceable) first: a Krark's
        Thumb replacement ("flip two coins and ignore one", RULE 705.3) raises
        ``flips``. Per the Krark's Thumb ruling each such replacement replaces
        *every* flip of the event, so two Thumbs turn one flip into four. Only
        one result counts (the rest are ignored and "never happened", so only
        the kept result fires `COIN_FLIP`). **Documented simplification**: the
        flipper's choice of which result to keep is not interactive —
        `coin_flip` returns a plain bool mid-resolution and cannot pause — the
        engine keeps a win whenever one was flipped, the choice every cached
        card rewards.
        """
        if player is None:
            player = self.state.player_by_id(
                self.context.acting_player_id or self.context.resolving_controller_id
                or self.state.active_player.id,
            )
        flips = 1
        replaced = self.apply_replacements(GameEvent(
            EventType.FLIP_COIN, player_id=player.id, controller_id=player.id, flips=flips,
        ))
        if replaced is not None:
            flips = max(1, min(int(replaced.get("flips", flips)), self._MAX_COINS_PER_FLIP))
        results = [self.random_int(2) == 0 for _ in range(flips)]
        won = any(results)  # RULE 705.3: the kept result — a win when there is one
        self.state.fire_event(GameEvent(EventType.COIN_FLIP, player_id=player.id, won=won))
        return won

    #: RULE 706.1a: a die must have at least two equally-likely faces; the
    #: upper bound is a sanity ceiling on a hostile/garbled ``sides`` (no
    #: printed die is bigger than a d20, `roll_die`'s own default), well
    #: below `spec.MAX_EFFECT_MAGNITUDE` so a results-table row can't be made
    #: unreachable either. ``count`` shares the ceiling — no card rolls more
    #: than a handful, and a runaway count is the same denial-of-service risk
    #: a runaway loop count is.
    _MIN_DIE_SIDES = 2
    _MAX_DIE_SIDES = 1000
    _MAX_DICE_COUNT = 100
    def roll_die(
        self,
        player: Optional[Player],
        sides: int = 20,
        count: int = 1,
        ignore_lowest: int = 0,
        ignore_highest: int = 0,
        modifier: int = 0,
    ) -> list[int]:
        """RULE 706: ``player`` rolls ``count`` dice of ``sides`` faces each
        and returns the **kept** natural results (RULE 706.2 — the number on
        the top face, before any modifier), reproducibly off `random_int`'s
        game-state RNG exactly like `coin_flip`.

        Fires `EventType.ROLL_DICE` first (pre-roll, replaceable — RULE
        706.3-adjacent advantage/disadvantage: "if you would roll one or
        more dice, instead roll that many dice plus one and ignore the
        lowest roll", Pixie Guide / Barbarian Class), so a replacement may
        bump ``count`` and/or set ``ignore_lowest``/``ignore_highest`` before
        anything is rolled. After the roll, the ``ignore_lowest`` smallest
        and ``ignore_highest`` largest natural results are dropped (RULE
        706.3's ignore rider), then `EventType.DICE_ROLLED` fires once for
        the whole instruction (RULE 706.3b) carrying the kept results, every
        rolled result, their total, and RULE 706.5's ``doubles`` flag.

        ``modifier`` is the roll instruction's own "roll a d20 **and add N**"
        (RULE 706.4): it changes the *result*, never the natural roll. The
        returned list and the events' ``natural_results``/``highest`` stay
        natural; ``total`` / ``die_result`` (what "the result" reads) include
        it. A modifier on a multi-die roll modifies the total only.

        **Documented simplifications**: RULE 706.2's *other* modifier sources
        (a flat "+N to the result" from a separate effect, the RULE 706.2b
        player-ordered stacking of several) and RULE 706.3c's "Roll again."
        are not modeled here — no in-scope card needs a standing result
        modifier, and "roll again" is a results-table recursion the parser
        does not yet claim. The engine has no interactive reroll pause
        either; a reroll effect would re-call this method.
        """
        roll = self._begin_die_roll(player, sides, count, ignore_lowest, ignore_highest)
        if roll is None:
            return []
        # The automatic pick (bots, bare-engine callers): each group's highest die.
        picks = [max(group) for group in roll["groups"]]
        return self._finish_die_roll(player, roll, picks, modifier)

    def _begin_die_roll(
        self,
        player: Optional[Player],
        sides: int = 20,
        count: int = 1,
        ignore_lowest: int = 0,
        ignore_highest: int = 0,
    ) -> Optional[dict[str, Any]]:
        """First half of `roll_die` (RULE 706): fire the pre-roll `ROLL_DICE`
        replacement event and roll every physical die. Returns the roll --
        ``groups`` holds one list of natural results per die the instruction
        rolled (RULE 706.3 + Krark's Other Thumb: more than one when an
        "ignore one" replacement doubled it, of which only one counts) -- for
        `_finish_die_roll`, or ``None`` with no roller. The split exists so a
        roller who gets a choice (MEC-117) can pick each group's kept die
        between the two halves; nothing is announced until the second half.
        """
        if player is None:
            return None
        sides = max(self._MIN_DIE_SIDES, min(int(sides), self._MAX_DIE_SIDES))
        count = max(1, min(int(count), self._MAX_DICE_COUNT))
        ignore_lowest = max(0, int(ignore_lowest))
        ignore_highest = max(0, int(ignore_highest))
        doublings = 0
        pre = GameEvent(
            EventType.ROLL_DICE,
            player_id=player.id,
            controller_id=player.id,
            sides=sides,
            count=count,
            ignore_lowest=ignore_lowest,
            ignore_highest=ignore_highest,
            ignore_one_doublings=0,
        )
        replaced = self.apply_replacements(pre)
        if replaced is not None:
            sides = max(self._MIN_DIE_SIDES, min(int(replaced.get("sides", sides)), self._MAX_DIE_SIDES))
            count = max(1, min(int(replaced.get("count", count)), self._MAX_DICE_COUNT))
            ignore_lowest = max(0, int(replaced.get("ignore_lowest", ignore_lowest)))
            ignore_highest = max(0, int(replaced.get("ignore_highest", ignore_highest)))
            doublings = max(0, int(replaced.get("ignore_one_doublings", 0)))
        # RULE 706.3 + Krark's Other Thumb: every die becomes a group of
        # 2**doublings dice (each Thumb replaces each roll of the event) of
        # which only one counts.
        group = min(2 ** doublings, self._MAX_DICE_COUNT)
        natural = [self.random_int(sides) + 1 for _ in range(count * group)]
        return {
            "sides": sides,
            "ignore_lowest": ignore_lowest,
            "ignore_highest": ignore_highest,
            "groups": [natural[i:i + group] for i in range(0, len(natural), group)],
        }

    def _finish_die_roll(
        self, player: Player, roll: dict[str, Any], picks: list[int], modifier: int = 0,
    ) -> list[int]:
        """Second half of `roll_die`: ``picks`` is the kept natural result of
        each group of ``roll`` (RULE 706.3, the roller's choice among an
        "ignore one" group's dice); apply the ignore-lowest/highest rider,
        then fire the roll's events for the kept results only (RULE 706.6)."""
        sides = roll["sides"]
        ignore_lowest = roll["ignore_lowest"]
        ignore_highest = roll["ignore_highest"]
        natural = [value for group in roll["groups"] for value in group]
        grouped = list(picks)
        # RULE 706.3's "ignore the lowest/highest roll" rider: drop that many
        # of each extreme from the *natural* results, keeping the rest in the
        # order they were rolled (order only matters for a "first result"/
        # "second result" reader, none of which combine with an ignore rider
        # on any real card — but preserving it costs nothing).
        kept = list(grouped)
        for _ in range(min(ignore_lowest, max(0, len(kept) - 1))):
            kept.remove(min(kept))
        for _ in range(min(ignore_highest, max(0, len(kept) - 1))):
            kept.remove(max(kept))
        modifier = int(modifier)
        total = sum(kept) + modifier  # RULE 706.4: the modified result
        doubles = len(kept) > 1 and len(set(kept)) == 1  # RULE 706.5
        self._last_die_roll_results = list(kept)
        self._last_die_roll_total = total
        self.state.fire_event(GameEvent(
            EventType.DICE_ROLLED,
            player_id=player.id,
            controller_id=player.id,
            results=list(kept),
            natural_results=list(natural),
            modifier=modifier,
            total=total,
            die_result=total,  # "the result" for a "whenever you roll one or more dice" effect (Vexing Puzzlebox)
            sides=sides,
            doubles=doubles,
        ))
        # RULE 706.6: only the dice that were not ignored count as rolled.
        for result in kept:
            self.state.fire_event(GameEvent(
                EventType.DIE_RESULT,
                player_id=player.id,
                controller_id=player.id,
                # A single die carries the roll's modifier in its result (RULE 706.4); "highest" and the
                # natural face stay natural ("highest natural result").
                die_result=result + (modifier if len(kept) == 1 else 0),
                natural_result=result,
                amount=result + (modifier if len(kept) == 1 else 0),  # "put that many counters" (Atomwheel Acrobats)
                sides=sides,
                highest=result == sides,
            ))
        return kept
    def set_tapped(
        self, obj: GameObject, tapped: bool = True, reason: Optional[str] = None,
        tapper_id: Optional[str] = None,
    ) -> None:
        """Tap or untap a permanent (RULE 701.26a/b) — the choke point
        for a genuine tap/untap transition (attacking, a tap cost, a mana
        ability), so it's also where a "becomes tapped" trigger (RULE 603.2,
        e.g. Dionus, Elvish Archdruid's granted ability) fires from. Not used
        by a permanent entering the battlefield already tapped (RULE 614.1) —
        that never transitions from untapped, so it correctly never fires
        this event either.

        The untap direction mirrors this exactly (`EventType.UNTAPPED`, MEC-
        43 round 4E, Mesmeric Orb): every genuine untap route — the untap
        step's own per-permanent loop, an ability's own ``{Q}``/"Untap ~"
        cost or effect, `TapEffect`'s ``untap=True`` mode — was widened to
        call this method instead of setting `GameObject.tapped` directly,
        precisely so this is the one place both transitions are observable.
        A zone-change reset (a fresh battlefield arrival, `reset_as_new_
        object`) still sets `tapped` directly and correctly fires neither
        event — RULE 400.7's new object was never tapped/untapped "before".

        ``reason`` (PAR-68, RULE 702.194a) tags *why* this tap happened —
        currently only ``"teamwork"`` (Teamwork's own tap-to-pay cost
        component, `casting_mixin._pay_teamwork_cost`-adjacent call site) —
        so a "whenever ~ becomes tapped **to pay a teamwork cost**" trigger
        (Agent Maria Hill) can tell that apart from an ordinary attack/tap-
        ability transition, which fires this same event with no reason at
        all. Carried on the `TAPPED` event only; every other tap source
        passes ``None`` and behaves exactly as before.

        ``tapper_id`` (ENG-63, RULE 701.26a) is the player who *performed* the tap:
        the controller of the resolving spell or ability that tapped it, or the
        player paying a cost that taps it. It is not the permanent's controller
        ("you tap an untapped creature an opponent controls" needs both). ``None``
        means no tapper is known (a combat tap, a replacement, a tap by a rule),
        and a trigger that asks "who tapped it" fails closed on ``None``.
        """
        was_tapped = obj.tapped
        # RULE 122.1c: "If a permanent with a stun counter on it would become
        # untapped, instead remove a stun counter from it." A replacement on
        # every genuine untap route (this is the choke point) — the untap
        # step's per-permanent loop, a {Q}/"Untap ~" cost or effect,
        # `TapEffect(untap=True)`. The permanent stays tapped and no
        # `UNTAPPED` event fires, exactly as if the untap never happened.
        if (
            not tapped
            and was_tapped
            and obj.counters.get("stun", 0) > 0
        ):
            if not continuous.stun_counters_locked(self.state, obj):  # Fear of Sleep Paralysis
                self.add_counters(obj, -1, "stun")
            return
        obj.tapped = tapped
        if tapped and not was_tapped:
            self.state.fire_event(
                GameEvent(
                    EventType.TAPPED,
                    object=obj.name,
                    controller_id=obj.controller_id,
                    instance_id=obj.instance_id,
                    instance_zone_incarnation=obj.zone_incarnation,
                    reason=reason,
                    tapper_id=tapper_id,
                )
            )
        elif not tapped and was_tapped:
            from .. import durations
            durations.sweep(self.state, "recompute")
            self.state.fire_event(
                GameEvent(
                    EventType.UNTAPPED,
                    object=obj.name,
                    controller_id=obj.controller_id,
                    instance_id=obj.instance_id,
                )
            )
    def add_counters(
        self, obj: GameObject, amount: int, kind: str = "+1/+1", source: Optional[GameObject] = None,
        *, as_enters: bool = False, placer_id: Optional[str] = None,
        placement_log: Optional[list[tuple[int, int, str, int]]] = None,
    ) -> None:
        """Put ``amount`` counters of ``kind`` on ``obj`` (RULE 122).

        Works on any permanent, not just creatures (RULE 122.1a) — a land can
        enter with +1/+1 counters and use them once it later becomes a creature.
        The layer engine (`continuous.recompute`) reads the net of +1/+1 and
        -1/-1 counters into derived P/T on the next SBA pass, which the caller's
        resolution already triggers; a later SBA also annihilates coexisting
        +1/+1 and -1/-1 counters (RULE 704.5q).

        ``kind`` defaults to +1/+1 (a negative ``amount`` then removes them via
        the net-counter setter, preserving old callers). A ``kind`` of "-1/-1"
        places actual -1/-1 counters, kept as their own type so annihilation
        and "remove a -1/-1 counter" effects stay correct.

        A positive ``amount`` (counters being *placed*, RULE 122.1) is routed
        through `apply_replacements` first, so a "put twice that many
        instead" replacement (RULE 616.1, e.g. Doubling Season) can rewrite
        it — a non-positive ``amount`` (removal, or the +1/-1 annihilation
        SBA's own direct calls) bypasses that entirely, since replacement
        effects only ever apply to counters being added, never removed.

        ``source``, when given, is the permanent/spell/ability *whose effect*
        is putting these counters — carried on the event as
        ``source_controller_id`` (mirroring `deal_damage`'s own
        ``source_controller_id``) so a "if **you** would put counters…"
        replacement (Innkeeper's Talent-shaped, scoped by who's causing the
        placement — a different axis from Doubling Season's "on a permanent
        **you control**", which reads the *target*'s controller instead and
        needs no ``source`` at all) can tell whose effect this is. Omitted by
        most callers, same as `deal_damage`'s optional ``source``.
        ``placer_id`` identifies an explicitly instructed player (Bold
        Plagiarist); it preserves that player's counter triggers and replacements.
        """

        def _place(final_amount: int) -> None:
            if kind == "+1/+1":
                obj.plus_one_counters += final_amount
            else:
                obj.add_counters(kind, final_amount)

        if amount <= 0:
            before = obj.counters.get(kind, 0)
            _place(amount)
            removed = before - obj.counters.get(kind, 0)
            if obj.counters.get(kind, 0) <= 0:
                obj.counter_timestamps.pop(kind, None)
            # Counter disappearance on a zone change never uses this API.
            snapshot = dict(instance_id=obj.instance_id, kind=kind,
                            zone=obj.zone.value, zone_incarnation=obj.zone_incarnation,
                            controller_id=obj.owner_id if obj.zone == Zone.EXILE else obj.controller_id)
            emptied = removed > 0 and before == removed
            for index in range(removed):
                self.state.fire_event(GameEvent(
                    EventType.COUNTER_REMOVED, last_of_kind=emptied and index == removed - 1, **snapshot,
                ))
            if removed:
                # RULE 122.6 / 603.2c: "N or more counters are removed" reads the whole removal, once.
                self.state.fire_event(GameEvent(EventType.COUNTERS_REMOVED, amount=removed, **snapshot))
            if emptied and kind == "time" and obj.zone in (Zone.BATTLEFIELD, Zone.EXILE):
                self.state.fire_event(GameEvent(EventType.LAST_TIME_COUNTER_REMOVED, **snapshot))
            return

        # RULE 101.2: prohibited counters are never placed or announced.
        if continuous.counters_prohibited_for(self.state, obj, kind):
            return

        event = GameEvent(
            EventType.COUNTER,
            target_id=obj.instance_id,
            kind=kind,
            amount=amount,
            source_controller_id=placer_id if placer_id is not None else (
                source.controller_id if source is not None else None),
            # Recipient scoping for a "on a creature/permanent **you control**"
            # replacement (Hardened Scales/Branching Evolution/Kami of
            # Whispered Hopes) — the counters' *recipient*'s controller and
            # whether it's a creature, a different axis from the causer-scoped
            # ``source_controller_id`` above (Innkeeper's Talent).
            recipient_controller_id=obj.controller_id,
            recipient_is_creature=bool(getattr(obj, "is_creature", False)),
            # PAR-109: "…put on an artifact or creature you control" (Winding Constrictor).
            recipient_is_artifact=bool(getattr(getattr(obj, "card", None), "is_artifact", False)),
            recipient_is_planeswalker=bool(getattr(getattr(obj, "card", None), "is_planeswalker", False)),
        )

        self.apply_replacements(event, on_resolved={
            "kind": "permanent_counters", "instance_id": obj.instance_id,
            "visit": obj.zone_incarnation, "counter_kind": kind, "amount": amount,
            "object": obj,  # prospective entrants may not be in a zone yet
            "placement_log": placement_log,
            # Entry counters belong to the upcoming battlefield visit (RULE
            # 122.6), not the stack/graveyard visit used to prepare entry.
            "history_incarnation": obj.zone_incarnation + int(as_enters and obj.zone != Zone.BATTLEFIELD),
        })

    def _finish_permanent_counters(self, receipt: dict, resolved: Optional[GameEvent]) -> None:
        if resolved is None:
            return
        obj = self.state.find_object(receipt["instance_id"]) or receipt.get("object")
        if obj is None or obj.zone_incarnation != receipt["visit"]:
            return  # RULE 400.7: never place counters on a later visit.
        kind = resolved.get("kind", receipt["counter_kind"])
        if continuous.counters_prohibited_for(self.state, obj, kind):
            return
        amount = resolved.get("amount", receipt["amount"])
        before = obj.counters.get(kind, 0)
        if kind == "+1/+1":
            obj.plus_one_counters += amount
        else:
            obj.add_counters(kind, amount)
        placed = obj.counters.get(kind, 0) - before
        if placed > 0:
            placement_log = receipt.get("placement_log")
            if placement_log is not None:
                placement_log.append((obj.instance_id, obj.zone_incarnation, kind, placed))
            # RULE 613.7c: placing another counter refreshes the timestamp
            # of every counter of that kind, including counters already here.
            obj.counter_timestamps[kind] = self.state.next_timestamp()
        # RULE 400.7 / 122.6: history belongs to this recipient's zone visit,
        # including counters put on a prospective permanent as it enters.
        resolved["target_zone_incarnation"] = receipt["history_incarnation"]
        self.state.fire_event(resolved)
        if kind == "lore" and obj.card.is_saga and obj in self.state.permanents():
            # RULE 715.2b: putting lore counters on a Saga by an effect
            # triggers every chapter whose threshold this placement crosses.
            for chapter in range(before + 1, obj.counters.get("lore", 0) + 1):
                self.state.fire_event(GameEvent(EventType.SAGA_CHAPTER,
                    object=obj.name, instance_id=obj.instance_id,
                    controller_id=obj.controller_id, chapter=chapter))

    def add_player_counters(
        self, player: Player, amount: int, kind: str = "poison", source: Optional[GameObject] = None
    ) -> None:
        """Put ``amount`` counters of ``kind`` on ``player`` (RULE 122.1) —
        poison/energy/experience/etc., the player-level sibling of
        `add_counters`. ``kind`` defaults to "poison" (`Player.poison`);
        anything else lands in `Player.counters` (`Player.add_counters`).

        Mirrors `add_counters` exactly: a positive ``amount`` is routed
        through `apply_replacements` first (RULE 616.1) via the same
        `EventType.COUNTER` shape, ``is_player=True`` and ``target_id`` the
        player's id (mirroring `deal_damage`'s own player/permanent split) so
        a doubling replacement (Innkeeper's Talent's "…on a permanent or
        player") applies here too, without that replacement needing to know
        or care whether the recipient is an object or a player; a
        non-positive ``amount`` (removal) bypasses replacements entirely,
        same as `add_counters`.
        """

        def _place(final_amount: int) -> None:
            player.add_counters(kind, final_amount)

        if amount <= 0:
            held = player.counters.get(kind, 0)
            _place(amount)
            if amount < 0 and kind == ENERGY_COUNTER and held:
                # RULE 122.1 / 107.14: energy paid or lost is logged (once per removal, as many as were really held) so
                # "if you've paid or lost four or more {E} this turn" (Izzet Generatorium) reads the turn's event log.
                self.state.fire_event(GameEvent(
                    EventType.COUNTERS_REMOVED, target_id=player.id, is_player=True, kind=kind, amount=min(-amount, held)))
            return

        event = GameEvent(
            EventType.COUNTER,
            target_id=player.id,
            kind=kind,
            amount=amount,
            is_player=True,
            source_controller_id=source.controller_id if source is not None else None,
            # A player recipient is never a creature; scoped-"you control"
            # counter replacements (Hardened Scales et al.) never apply to a
            # player anyway, but carry the fields for shape-consistency with
            # `add_counters`'s own COUNTER event.
            recipient_controller_id=player.id,
            recipient_is_creature=False,
        )

        self.apply_replacements(event, on_resolved={
            "kind": "player_counters", "player_id": player.id,
            "counter_kind": kind, "amount": amount,
        })

    def _finish_player_counters(self, receipt: dict, resolved: Optional[GameEvent]) -> None:
        if resolved is not None:
            player = self.state.player_by_id(receipt["player_id"])
            player.add_counters(resolved.get("kind", receipt["counter_kind"]),
                                resolved.get("amount", receipt["amount"]))
            self.state.fire_event(resolved)

    def _request_counter_kind_choice(
        self, effect: AddCountersEffect, context: GameContext, targets: Optional[list[Any]]
    ) -> None:
        """"Put your choice of a flying counter or a lifelink counter on …"
        (RULE 122.1b/122.1 — MEC-108): open a `counter_kind` `pending_choice`
        for the effect's controller and park what `_resume_counter_kind` needs
        to finish — the effect, the targets its own RULE 115 spec already
        gathered, and the RULE 608.2 referent a "put … on it" reads
        (`previous_targets`), the same parking `pay_cost_then` does."""
        from ..effects.core import _controller_of
        controller = _controller_of(effect.source, context)
        controller_id = controller.id if controller is not None else None
        if controller_id is None or not effect.kind_options:
            return
        self.state.pending_counter_kind = {
            "effect": effect,
            "targets": list(targets or []),
            "previous_targets": list(context.previous_targets),
            "target_visits": {obj.instance_id: obj.zone_incarnation for obj in (targets or [])
                              if hasattr(obj, "instance_id")},
        }
        self.open_choice({
            "kind": "counter_kind",
            "player_id": controller_id,
            "prompt": "Welche Marke soll gelegt werden?",
            "options": [
                {"id": str(i), "label": f"{o['count']}× {o['kind']}" if o["count"] > 1 else o["kind"]}
                for i, o in enumerate(effect.kind_options)
            ],
        })
    @continuations.choice("counter_kind", answer=continuations.ANSWER_STR, rule="122.1")
    def _resume_counter_kind(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `counter_kind` choice: place the picked counters
        by running a copy of the parked `AddCountersEffect` with that option's
        kind/amount. Mandatory (no "decline" option), so a missing or unknown
        answer takes the first option, as every other mandatory pick here does."""
        pending, self.state.pending_counter_kind = self.state.pending_counter_kind, None
        if pending is None:
            return
        effect: AddCountersEffect = pending["effect"]
        valid = {str(i) for i in range(len(effect.kind_options or []))}
        picked = effect.kind_options[int(answer) if answer in valid else 0]
        chosen = copy.copy(effect)
        chosen.kind_options = None
        chosen.kind = picked["kind"]
        chosen.amount = picked["count"]
        targets = [obj for obj in pending["targets"]
                   if getattr(obj, "zone_incarnation", None) == pending.get("target_visits", {}).get(
                       getattr(obj, "instance_id", None), getattr(obj, "zone_incarnation", None))]
        if pending["targets"] and not targets:
            return
        saved = self.context.previous_targets
        self.context.previous_targets = list(pending["previous_targets"])
        try:
            chosen.apply(self.context, targets or None)
        finally:
            self.context.previous_targets = saved
        self.check_state_based_actions()
    def _request_keyword_choice(
        self, effect: PumpEffect, context: GameContext, targets: Optional[list[Any]]
    ) -> None:
        """"…gains your choice of flying, vigilance, or haste until end of turn" (RULE 608.2d — PAR-102):
        open a `keyword_choice` `pending_choice` for the effect's controller and park what
        `_resume_keyword_choice` needs — the effect, the targets its own RULE 115 spec gathered and the
        RULE 608.2 referent a "gains … " pronoun reads (`previous_targets`)."""
        controller_id = getattr(effect.source, "controller_id", None)
        if controller_id is None or not effect.keyword_options:
            return
        self._pending_keyword_choice = {
            "effect": effect,
            "targets": list(targets or []),
            "previous_targets": list(context.previous_targets),
        }
        self.open_choice({
            "kind": "keyword_choice",
            "player_id": controller_id,
            "prompt": "Welche Fähigkeit soll gewährt werden?",
            "options": [{"id": str(i), "label": k.replace("_", " ")} for i, k in enumerate(effect.keyword_options)],
        })

    @continuations.choice("keyword_choice", answer=continuations.ANSWER_STR, rule="608.2d")
    def _resume_keyword_choice(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending `keyword_choice`: run a copy of the parked `PumpEffect` granting only the
        picked keyword. Mandatory (no decline), so a missing or unknown answer takes the first option."""
        pending, self._pending_keyword_choice = self._pending_keyword_choice, None
        if pending is None:
            return
        effect: PumpEffect = pending["effect"]
        valid = {str(i) for i in range(len(effect.keyword_options))}
        picked = effect.keyword_options[int(answer) if answer in valid else 0]
        chosen = copy.copy(effect)
        chosen.keyword_options = []
        if effect.keyword_options_removed:  # "loses your choice of ..." (Walking Sponge): the pick is taken away
            chosen.removed_keywords = [*effect.removed_keywords, picked]
        else:
            chosen.keywords = [*effect.keywords, picked]
        saved = self.context.previous_targets
        self.context.previous_targets = list(pending["previous_targets"])
        try:
            chosen.apply(self.context, pending["targets"] or None)
        finally:
            self.context.previous_targets = saved
        self.check_state_based_actions()

    def _request_counter_recipient_choice(
        self, effect: AddCountersEffect, amount: int, candidates: list[GameObject], *, keep_pool: bool = False,
    ) -> None:
        """Choose a recipient at resolution without targeting (RULE 608.2d)."""
        from ..effects.core import _controller_of

        controller = _controller_of(effect.source, self.context)
        if controller is None or amount <= 0 or not candidates:
            return
        if len(candidates) == 1:
            self.add_counters(candidates[0], amount, effect.kind, source=effect.source)
            return
        self.open_choice({
            "kind": "counter_recipient",
            "player_id": controller.id,
            "prompt": f"Auf welches Permanent {amount}× {effect.kind}-Marke(n)?",
            "options": [
                {"id": str(o.instance_id), "label": o.name, "instance_id": o.instance_id}
                for o in candidates
            ],
            "recipient_frame": {
                "kind": effect.kind, "amount": amount,
                "source_id": getattr(effect.source, "instance_id", None),
                "candidate_visits": [(obj.instance_id, obj.zone_incarnation) for obj in candidates],
                "deferred_depth": len(self.state.deferred_effects),
                "keep_pool": keep_pool,
            },
        })

    @continuations.choice("counter_recipient", answer=continuations.ANSWER_INT, rule="122.1")
    def _resume_counter_recipient(self, choice: dict[str, Any], instance_id: Optional[int]) -> None:
        """Resolve the mandatory choice on the original battlefield visit."""
        pending = choice.get("recipient_frame")
        if pending is None:
            return
        candidates = [
            obj for iid, visit in pending["candidate_visits"]
            if (obj := self.state.find_object(iid)) is not None
            and obj in self.state.battlefield and obj.zone_incarnation == visit
        ]
        if not candidates:
            return
        chosen = next((obj for obj in candidates if obj.instance_id == instance_id), candidates[0])
        source = self.state.find_object(pending["source_id"])
        self.add_counters(chosen, pending["amount"], pending["kind"], source=source)
        if not pending["keep_pool"]:
            # An ordinary singular pick becomes the referent of a later "it".
            depth = pending["deferred_depth"]
            if len(self.state.deferred_effects) > depth:
                frame = self.state.deferred_effects[depth]
                if frame.get("kind", self.DEFERRED_TAIL) == self.DEFERRED_TAIL:
                    frame["previous_targets"] = [chosen]
            self.check_state_based_actions()

    def bolster(
        self, player: Player, amount: int, source: Optional[GameObject] = None
    ) -> None:
        """"Bolster N" (RULE 701.39a): choose a creature with the least
        toughness among creatures ``player`` controls, then put N +1/+1
        counters on it. RULE 701.39a's tie clause — if two or more creatures
        tie for least toughness, ``player`` chooses one; if they control no
        creatures, bolster does nothing.

        Degenerate cases resolve without asking (the `RulesEngine.populate`
        idiom): no creatures, or a single least-toughness creature → place
        the counters straight away; a genuine tie → a `bolster`
        `pending_choice` (`_resume_bolster`). The counters go on
        through `add_counters`, so RULE 616.1 doublers (Doubling Season) and
        RULE 122.5 "whenever a +1/+1 counter is put on ~" triggers apply.
        """
        if amount <= 0:
            return
        creatures = [
            obj
            for obj in self.state.battlefield
            if obj.controller_id == player.id and getattr(obj, "is_creature", False)
        ]
        if not creatures:
            return
        least = min(obj.toughness for obj in creatures)
        tied = [obj for obj in creatures if obj.toughness == least]
        if len(tied) == 1:
            self.add_counters(tied[0], amount, "+1/+1", source=source)
            return
        self.open_choice({
            "kind": "bolster",
            "player_id": player.id,
            "amount": amount,
            "source_id": source.instance_id if source is not None else None,
            "prompt": f"Verstärken {amount}: welche Kreatur mit der geringsten Widerstandskraft?",
            "options": [
                {"id": str(o.instance_id), "label": o.name, "instance_id": o.instance_id}
                for o in tied
            ],
        })
    @continuations.choice("bolster", answer=continuations.ANSWER_INT, rule="701.39")
    def _resume_bolster(self, choice: dict[str, Any], instance_id: Optional[int]) -> None:
        """Answer a pending `bolster` tie-break: put the parked +1/+1
        counters on the chosen least-toughness creature. A missing/unknown
        answer defaults to the first tied creature — RULE 701.39a is
        mandatory once you control a creature (no "you may")."""
        offered = [opt["instance_id"] for opt in choice["options"]]
        chosen_id = instance_id if instance_id in offered else (offered[0] if offered else None)
        chosen = self._object_by_instance_id(chosen_id) if chosen_id is not None else None
        source_id = choice.get("source_id")
        source = self._object_by_instance_id(source_id) if source_id is not None else None
        if chosen is not None:
            self.add_counters(chosen, int(choice["amount"]), "+1/+1", source=source)
        self.check_state_based_actions()
    def blight(
        self, player: Player, amount: int, source: Optional[GameObject] = None,
        interactive: bool = True,
    ) -> None:
        """"Blight N" (Bloomburrow's reminder text: "put N -1/-1 counters on
        a creature you control"). The negative sibling of `bolster` — but the
        creature is ``player``'s free choice (not least-toughness), so it
        opens a `blight` `pending_choice` whenever they control 2+ creatures.

        Degenerate cases resolve without asking (the `bolster`/`populate`
        idiom): no creatures → nothing (like a cost that can't be paid);
        exactly one → the counters go straight on it. Placed through
        `add_counters` (kind ``"-1/-1"``), so RULE 122.5 "whenever a -1/-1
        counter is put on ~" triggers and the RULE 704.5q +1/-1 annihilation
        SBA all apply.

        ``interactive=False`` (PAR-29 — "Blight N" paid as a *cost*, where
        payment is synchronous and can't pause for a chooser): the creature
        the player offered up front (`GameState.blight_cost_choice`, from the
        action's ``blight_cost`` pool, checked before payment by
        `_blight_choice_valid`), else -- only for a caller with nobody to ask --
        the creature with the highest toughness, then highest power.
        """
        if amount <= 0:
            return
        creatures = [
            obj
            for obj in self.state.battlefield
            if obj.controller_id == player.id and getattr(obj, "is_creature", False)
        ]
        if not creatures:
            return
        if len(creatures) == 1:
            self.add_counters(creatures[0], amount, "-1/-1", source=source)
            return
        if not interactive:
            # RULE 601.2b / 602.2b: the player's own pick pays the cost; auto-pick only when none was made.
            victim = next((o for o in creatures if o.instance_id == self.state.blight_cost_choice), None) or max(
                creatures,
                key=lambda o: (getattr(o, "toughness", 0) or 0, getattr(o, "power", 0) or 0),
            )
            self.add_counters(victim, amount, "-1/-1", source=source)
            return
        self.open_choice({
            "kind": "blight",
            "player_id": player.id,
            "amount": amount,
            "source_id": source.instance_id if source is not None else None,
            "prompt": f"Verkümmern {amount}: auf welche Kreatur (−1/−1-Marken)?",
            "options": [
                {"id": str(o.instance_id), "label": o.name, "instance_id": o.instance_id}
                for o in creatures
            ],
        })
    @continuations.choice("blight", answer=continuations.ANSWER_INT, rule="701.68")
    def _resume_blight(self, choice: dict[str, Any], instance_id: Optional[int]) -> None:
        """Answer a pending `blight` choice: put the parked -1/-1 counters on
        the chosen creature you control. Only a listed creature is accepted (the question stays open otherwise):
        the player picks it (RULE 701.68a), blight has no "you may" once you control one -- its optionality lives
        in the "you may blight N" wrapper, not here."""
        offered = [opt["instance_id"] for opt in choice["options"]]
        if instance_id not in offered:
            self.open_choice(choice)
            raise ValueError("Choose one of the offered creatures")
        chosen_id = instance_id
        chosen = self._object_by_instance_id(chosen_id) if chosen_id is not None else None
        source_id = choice.get("source_id")
        source = self._object_by_instance_id(source_id) if source_id is not None else None
        if chosen is not None:
            self.add_counters(chosen, int(choice["amount"]), "-1/-1", source=source)
        self.check_state_based_actions()
    def blight_possible(self, player: Player) -> bool:
        """Whether ``player`` could pay a "Blight N" cost right now (PAR-29) —
        i.e. controls at least one creature to put the -1/-1 counters on."""
        return any(
            obj.controller_id == player.id and getattr(obj, "is_creature", False)
            for obj in self.state.battlefield
        )

    def _blight_choice_valid(self, player: Player) -> bool:
        """RULE 601.2b / 602.2b: the creature the player announced for a "Blight N" cost (`GameState.blight_cost_choice`)
        must be one they control; no announced pick (a non-interactive caller) is always fine. Checked before any part
        of the cost is paid."""
        chosen = self.state.blight_cost_choice
        return chosen is None or any(
            obj.instance_id == chosen and obj.controller_id == player.id and getattr(obj, "is_creature", False)
            for obj in self.state.battlefield
        )
    def earthbend(
        self, land: Optional[GameObject], amount: int, source: Optional[GameObject] = None,
        controller_id: Optional[str] = None,
    ) -> None:
        """"Earthbend N" (RULE 701.66 — Avatar: The Last Airbender): the
        target land ``land`` you control **becomes a 0/0 creature with haste
        that's still a land**, then gets N +1/+1 counters.

        The animation is two `rest_of_game` floating statics scoped to this
        one object (`type_change` add-Creature-0/0 in layer 4/7b, plus a
        layer-6 `grant_keyword` haste) — a genuine RULE 611 continuous
        effect, so RULE 611.2c ends it automatically if the land leaves (the
        layer engine only visits battlefield permanents, and a land that
        returns is a new object the `object_ids` list no longer names).
        The +1/+1 counters go on through `add_counters` (RULE 122.5 triggers,
        RULE 704.5f/q SBAs apply).

        The one-shot return trigger persists across turns and refers only
        to this battlefield incarnation (RULE 603.7 / 400.7).
        """
        from ..effects.core import EffectRegistry  # function-scoped: effects↔rules cycle

        if land is None or land not in self.state.battlefield:
            return
        from ...models.game.game_state import TurnScopedTrigger
        from ..effects.core import ReturnSelfToBattlefieldEffect, TriggeredAbility

        bender_id = controller_id or getattr(source, "controller_id", None) or land.controller_id
        incarnation = land.zone_incarnation
        # RULE 701.66 / 603.7b: a one-shot delayed trigger without a turn expiry.
        # LEAVES_BATTLEFIELD supplies the exact pre-move object and destination.
        def returns_after_leave(event, context, iid=land.instance_id, epoch=incarnation):
            return (event.get("instance_id") == iid and event.get("zone_incarnation") == epoch
                    and (event.get("to_zone") == "exile"
                         or (event.get("to_zone") == "graveyard"
                             and "creature" in (event.get("object_types") or []))))

        returning = TriggeredAbility(
            EventType.LEAVES_BATTLEFIELD,
            [ReturnSelfToBattlefieldEffect(tapped=True, under_your_control=True,
                                           source=source, target_kind="trigger_subject")],
            condition=returns_after_leave, source=source, controller_id=bender_id,
            description="Earthbend: Land getappt zurückbringen",
        )
        for spec_type, params in (
            # `_added_types`/keyword sets are lowercase (`GameObject.
            # is_creature`, `combat.keywords_of`).
            ("type_change", {"add_types": ["creature"], "power": 0, "toughness": 0}),
            ("grant_keyword", {"keywords": ["haste"]}),
        ):
            ability = EffectRegistry.create(spec_type, dict(params))
            if not isinstance(ability, StaticAbility):
                continue
            ability.source = source
            ability.timestamp = self.state.next_timestamp()
            ability.duration = "rest_of_game"
            ability.duration_data = {"player_id": bender_id}
            ability.affects = "objects"
            ability.object_ids = [land.instance_id]
            ability.params["object_incarnations"] = {land.instance_id: incarnation}
            self.state.floating_statics.append(ability)
        if amount > 0:
            self.add_counters(land, amount, "+1/+1", source=source)
        self.state.turn_scoped_triggers.append(TurnScopedTrigger(
            returning, None, once=True, bound_object_id=land.instance_id, bound_incarnation=incarnation,
        ))
        # RULE 701.6x: the earthbend is complete — fire EventType.BENT so a
        # "whenever you earthbend" trigger (Avatar Aang) sees it.
        bender = self.state.player_by_id(bender_id) if bender_id else None
        if bender is not None:
            self.record_bend(bender, "earthbend", amount, source=source)
        self.check_state_based_actions()
    def _request_remove_counters_choice(
        self, target: Union[GameObject, Player], max_count: int, chooser: Player,
        counter_kind: Optional[str] = None,
    ) -> None:
        """Open the "how many counters to remove" choice for ``target``.

        A no-op if ``target`` carries no counters at all — nothing to
        choose, same as an empty-eligible `_request_search`. ``target`` may
        be a `Player` (PAR-2's "…or opponent" compound target) as freely as
        a permanent — see `_counter_totals`.
        """
        total = sum(v for k, v in _counter_totals(target).items() if v > 0 and (counter_kind is None or k == counter_kind))
        if total <= 0:
            return
        upper = min(max_count, total)
        self._pending_remove_counters_target = target
        self.open_choice({
            "kind": "remove_counters_amount",
            "player_id": chooser.id,
            "prompt": f"Wie viele Marker entfernen (bis zu {upper})?",
            "max": upper,
            "counter_kind": counter_kind,
            "target_visit": getattr(target, "zone_incarnation", None),
            "options": [{"id": str(n), "label": str(n)} for n in range(upper, -1, -1)],
        })
    @continuations.choice(
        "remove_counters_amount",
        answer=continuations.ANSWER_STR,
        rule="122.2",
    )
    def _resume_remove_counters_amount(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer the "how many" choice, then either finish (0 chosen, or
        only one counter kind present — no further choice needed) or open
        the "which kind" choice for the first of the chosen counters.

        An unrecognized/missing answer defaults to 0 (remove nothing) —
        unlike a mandatory pick (`_resume_choose_creature_type`'s default-to-first),
        0 is always itself a legal answer here (RULE 115.1a's "up to N"),
        so the safe default is the no-op rather than a guessed nonzero
        amount.
        """
        target = self._pending_remove_counters_target
        self._pending_remove_counters_target = None

        upper = choice["max"]
        try:
            amount = int(answer) if answer is not None else 0
        except (TypeError, ValueError):
            amount = 0
        amount = max(0, min(amount, upper))
        if amount <= 0 or target is None:
            return
        if getattr(target, "zone_incarnation", None) != choice.get("target_visit"):
            return
        if choice.get("counter_kind"):
            kind = choice["counter_kind"]
            take = min(amount, _counter_totals(target).get(kind, 0))
            self._remove_target_counters(target, -take, kind, resuming=True)
            return
        self._continue_remove_counters(
            target, amount, self.state.player_by_id(choice["player_id"]), resuming=True,
        )
    def _remove_target_counters(
        self, target: Union[GameObject, Player], amount: int, kind: str, *, resuming: bool = False,
    ) -> None:
        """Remove ``-amount`` counters of ``kind`` from ``target`` — routes a
        `Player` target (PAR-2) through `add_player_counters` instead of the
        permanent-only `add_counters`."""
        before = _counter_totals(target).get(kind, 0)
        if isinstance(target, Player):
            self.add_player_counters(target, amount, kind)
        else:
            self.add_counters(target, amount, kind)
        removed = max(0, before - _counter_totals(target).get(kind, 0))
        if resuming and self.state.deferred_effects:
            frame = self.state.deferred_effects[-1]
            frame["counters_removed_this_way"] = frame.get("counters_removed_this_way", 0) + removed
        else:
            self.context.counters_removed_this_way += removed

    def _continue_remove_counters(
        self, target: Union[GameObject, Player], remaining: int, chooser: Optional[Player] = None,
        *, resuming: bool = False,
    ) -> None:
        totals = _counter_totals(target)
        kinds = sorted(k for k, v in totals.items() if v > 0)
        if not kinds or remaining <= 0:
            return
        if len(kinds) == 1:
            take = min(remaining, totals.get(kinds[0], 0))
            self._remove_target_counters(target, -take, kinds[0], resuming=resuming)
            return
        self._pending_remove_counters_target = target
        self._pending_remove_counters_remaining = remaining
        self.open_choice({
            "kind": "remove_counters_kind",
            "target_visit": getattr(target, "zone_incarnation", None),
            # RULE 608.2d: retain the resolving effect's chooser across picks.
            "player_id": chooser.id if chooser else (
                target.controller_id if isinstance(target, GameObject) else target.id
            ),
            "prompt": f"Von welcher Markerart einen entfernen? (noch {remaining})",
            "options": [{"id": kind, "label": kind} for kind in kinds],
        })
    @continuations.choice("remove_counters_kind", answer=continuations.ANSWER_STR, rule="122.2")
    def _resume_remove_counters_kind(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a pending "which kind" choice: remove one counter of the
        chosen kind, then re-open the choice for the next one if any remain
        (a mandatory pick — an unrecognized/missing answer defaults to the
        first offered kind, same treatment `_resume_choose_creature_type` gives)."""
        target = self._pending_remove_counters_target
        remaining = self._pending_remove_counters_remaining
        self._pending_remove_counters_target = None
        self._pending_remove_counters_remaining = None

        options = choice["options"]
        valid_ids = {str(o["id"]) for o in options}
        kind = str(answer) if answer is not None and str(answer) in valid_ids else (
            str(options[0]["id"]) if options else None
        )
        if target is None or kind is None:
            return
        if getattr(target, "zone_incarnation", None) != choice.get("target_visit"):
            return
        self._remove_target_counters(target, -1, kind, resuming=True)
        if remaining > 1:
            self._continue_remove_counters(
                target, remaining - 1, self.state.player_by_id(choice["player_id"]), resuming=True,
            )
