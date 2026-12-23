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

import functools
import random
import re
from typing import Any, Callable, Optional, Union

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
    MadnessToGraveyardEffect,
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


def _main_type_words(card: Card) -> list[str]:
    """A card's printed main (pre-em-dash) type words, lowercase — unlike
    `GameObject.type_words` (which always adds "permanent", correctly for
    a *battlefield* object, RULE 110.1) this is meaningful for a card in
    any zone, including a hand card mid-discard that may not be a
    permanent card at all (an instant/sorcery). Used to stamp `EventType.
    DISCARD_CARD`'s own ``object_types`` so a "discards a **permanent**
    card" RULE 603.1 group condition (Tergrid, God of Fright, MEC-43
    round 4E) can tell the two apart.
    """
    main = card.type_line.partition("—")[0]
    return sorted(w for w in main.strip().lower().split() if w)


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




def _dredge_value(obj: Any) -> Optional[int]:
    """The N in ``obj``'s Dredge N (RULE 702.52a), or ``None`` if it has no
    dredge ability. Dredge is a ``NUMBER``-shaped parametric keyword — like
    Toxic/Annihilator it never joins `combat._obj_keywords`; `effect_binder.
    attach_keyword` docks it onto ``parametric_keywords["dredge"] = {"n":
    N}`` instead (PAR-25)."""
    if getattr(obj, "loses_all_abilities", False):
        return None
    n = ((getattr(obj, "parametric_keywords", None) or {}).get("dredge") or {}).get("n")
    granted = (getattr(obj, "_granted_parametric_keywords", None) or {}).get("dredge")  # "have dredge N" (The Necrobloom)
    if granted and not n:  # no printed land has dredge; a granted number only matters where there is none printed
        n = granted
    try:
        n = int(n)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _one_event(method):
    """RULE 603.2c: every card one call discards is discarded at once (one
    `EVENT_BATCH`) — a cost, a "discard your hand", the cleanup-step discard."""

    @functools.wraps(method)
    def wrapped(self, *args, **kwargs):
        with self.state.simultaneous():
            return method(self, *args, **kwargs)

    return wrapped


#: `_move_to_graveyard(cause=...)` label for a library card put into a graveyard by milling (RULE 701.17a).
MILL_CAUSE = "mill"

class DrawDiscardMixin:
    """Draw, mill, discard."""

    def draw(self, player: Player, count: int = 1, *, receipt: Optional[list] = None) -> None:
        if count <= 0:
            return
        if count == 1:
            # RULE 614.17: an impossible draw cannot be replaced by Dredge.
            draw_limit = continuous.max_draws_per_turn(self.state, player)
            if draw_limit is not None and self.state.cards_drawn_this_turn.get(player.id, 0) >= draw_limit:
                return
            # The overwhelmingly common case (every turn-based draw-step
            # draw, most card-draw spells) — skip straight to the per-card
            # path below with no instruction-level replacement pass at all.
            # No shipped `DRAW_INSTRUCTION` replacement ever applies to a
            # single-card instruction (Alms Collector's own `min_count` is
            # 2), so this is a pure performance fast path, not a behaviour
            # change — `draw()` is the single most heavily-exercised
            # primitive in the engine, and doubling its replacement-scan
            # cost for every ordinary one-card draw measurably slowed down
            # long games (a bot test's own many-hundred-turn line went from
            # comfortably under the per-test timeout to tripping it).
            #
            # RULE 702.52a: Dredge replaces a *would-draw*, and is "you
            # may" — offered here for each card of an instruction as an interactive
            # `dredge` `pending_choice`. If it opens, the draw is deferred:
            # `GameEngine._resume_dredge` either mills+returns the
            # dredged card or falls back to `_single_draw`.
            if self._maybe_offer_dredge(player, receipt=receipt):
                return
            self._single_draw(player, receipt=receipt)
            return
        # MEC-32: fire one event for the whole "draw `count` cards"
        # instruction *before* splitting it into individual card moves
        # below — see `EventType.DRAW_INSTRUCTION`'s own docstring for why
        # this is a separate event type from the per-card `DRAW` each
        # `_single_draw` call fires (so an ordinary per-card replacement
        # can't double-apply against both). Only a replacement that
        # specifically registers against `DRAW_INSTRUCTION` (Alms
        # Collector's "if an opponent would draw two or more cards") ever
        # sees this one; nothing else changes for every other draw
        # replacement already shipped.
        event = GameEvent(EventType.DRAW_INSTRUCTION, player_id=player.id, count=count)

        self.apply_replacements(event, on_resolved={
            'kind': 'draw_instruction', 'player_id': player.id, 'count': count,
        })

    def _finish_draw_instruction(self, player_id, count, resolved):
        if resolved is None:
            return
        player = self.state.player_by_id(player_id)
        if player is None or player.has_lost:
            return
        # RULE 121.2/702.52a: instruction-level replacements apply once,
        # then each individual draw may be replaced. Choice-owned remainder
        # frames survive Dredge, Miracle, replacement ordering and clone/undo.
        self._continue_draw_instruction(player_id, max(0, resolved.get('count', count)))

    def _continue_draw_instruction(self, player_id, count):
        player = self.state.player_by_id(player_id)
        if player is None or player.has_lost:
            return
        for index in range(count):
            self.draw(player, 1)
            if self.state.pending_choice:
                self.state.pending_choice.setdefault('draw_instruction_tails', []).append({
                    'player_id': player_id, 'count': count - index - 1,
                })
                return

    def _resume_draw_instruction_tails(self, tails):
        self._finish_pending_dredge_return()
        for index, frame in enumerate(tails):
            self._continue_draw_instruction(frame['player_id'], frame['count'])
            if self.state.pending_choice:
                self.state.pending_choice.setdefault('draw_instruction_tails', []).extend(tails[index + 1:])
                return
    def _single_draw(self, player: Player, *, receipt: Optional[list] = None) -> None:
        # RULE 121.5-adjacent "each player can't draw more than N cards each
        # turn." (Spirit of the Labyrinth) — a cap checked *before* this draw
        # even starts (the extra draw simply doesn't happen, no replacement
        # rewrite involved), the draw-side mirror of `GameEngine.can_cast`'s
        # `cast_limit` gate. `draw(player, count>1)` calls this once per
        # card, so the cap is naturally enforced cumulatively across a
        # single "draw two cards" effect too.
        draw_limit = continuous.max_draws_per_turn(self.state, player)
        if draw_limit is not None and self.state.cards_drawn_this_turn.get(player.id, 0) >= draw_limit:
            return
        # MEC-32: "the first one they draw in each of their draw steps" only
        # ever means the step's own built-in draw — a card drawn from a
        # spell/ability at any other time (including elsewhere in the same
        # turn) is never exempt, so this stays `False` unless we're
        # literally inside `player`'s own draw step right now.
        first_in_draw_step = False
        if self.state.current_step == "draw" and self.state.active_player.id == player.id:
            first_in_draw_step = not self.state.first_draw_done_this_step.get(player.id, False)
            self.state.first_draw_done_this_step[player.id] = True
        event = GameEvent(
            EventType.DRAW, player_id=player.id, count=1, first_in_draw_step=first_in_draw_step,
        )

        self.apply_replacements(event, on_resolved={
            "kind": "single_draw", "player_id": player.id, "first_in_draw_step": first_in_draw_step,
            "receipt": receipt,
        })

    def _offer_optional_draw_dig(self, event, effect, applied, callback):
        # RULE 614.5: declining spends this effect's opportunity too. Keep
        # effect references (not process-local id values) for clone/undo.
        prior = [e for e in self._all_replacement_effects() if id(e) in applied and e is not effect]
        callback = {
            "kind": "optional_draw_batch", "event": event,
            "remaining": max(0, int(event.get("count", 1)) - 1),
            "applied": prior, "callback": callback,
            "receipt": callback.get("receipt") if isinstance(callback, dict) else None,
        }
        categories = effect.optional_draw_dig.get("categories", "land_nonland")
        if categories == "body":
            # "If you would draw a card, you may <body> instead" (RULE 614.1a; Parallel Thoughts): draw or take the body.
            self.open_choice({
                "kind": "optional_draw_dig", "player_id": event.get("player_id"),
                "prompt": "Karte ziehen oder stattdessen ersetzen?",
                "options": [{"id": "decline", "label": "Karte ziehen"}, {"id": "instead", "label": "Stattdessen ersetzen"}],
                "categories": categories, "event": event.copy_with(count=1), "applied": prior + [effect],
                "callback": callback, "random_order": False, "body": [dict(spec) for spec in effect.optional_draw_dig["body"]],
                "body_source_id": getattr(effect.source, "instance_id", None),
            })
            return
        kinds = ([{"id": "mana_base", "label": "Mana base"}, {"id": "removal", "label": "Removal"},
                  {"id": "win_condition", "label": "Win condition"}] if categories == "salubrious" else
                 [{"id": "land", "label": "Land"}, {"id": "nonland", "label": "Nichtland"}])
        self.open_choice({
            "kind": "optional_draw_dig", "player_id": event.get("player_id"),
            "prompt": "Karte ziehen oder stattdessen eine Kategorie aufdecken?" if categories == "salubrious"
                      else "Karte ziehen oder stattdessen Land/Nichtland aufdecken?",
            "options": [{"id": "decline", "label": "Karte ziehen"}, *kinds], "categories": categories,
            "event": event.copy_with(count=1), "applied": prior + [effect],
            "callback": callback, "random_order": effect.optional_draw_dig["random_order"],
        })

    @continuations.choice("optional_draw_dig", answer=continuations.ANSWER_STR, rule="614.1a")
    def _resume_optional_draw_dig(self, choice, answer):
        if choice.get("categories") == "body" and answer == "instead":
            from ..effects.composition import _build
            from ..effects.core import _apply_effects_partitioned
            source = self.state.find_object(choice.get("body_source_id"))
            _apply_effects_partitioned(_build(choice["body"], source), self.context, None, None, source=source)
            if self.state.pending_choice:
                self.state.pending_choice.setdefault("replacement_tails", []).append(choice["callback"])
            else:
                self._finish_replacement_continuation(choice["callback"], None)  # RULE 614.1a: the draw never happens
            return
        salubrious = choice.get("categories") == "salubrious"
        if salubrious and answer is not None and answer not in {option["id"] for option in choice["options"]}:
            self.open_choice(choice)
            raise ValueError("Choose a listed category or draw normally")
        if answer is None or answer == "decline" or (not salubrious and answer not in ("land", "nonland")):
            self._run_replacement_loop(choice["event"], {id(e) for e in choice["applied"]}, choice["callback"])
            return
        player = self.state.player_by_id(choice["player_id"])
        # RULE 614.6: putting a revealed card in hand is not drawing it.
        criteria = {} if salubrious else {"type": "land"} if answer == "land" else {"without_type": "land"}
        predicate = None
        if salubrious:
            from ..salubrious import matches
            predicate = lambda card: matches(card, answer)
        self.reveal_until_matching(
            player, criteria, hit_destination="hand",
            rest_destination="library_bottom_random" if choice["random_order"] else "library_bottom_order",
            card_predicate=predicate,
        )
        if self.state.pending_choice:
            self.state.pending_choice.setdefault("replacement_tails", []).append(choice["callback"])
        else:
            self._finish_replacement_continuation(choice["callback"], None)

    def _finish_single_draw(self, player_id, first_in_draw_step, resolved, receipt=None):
        player = self.state.player_by_id(player_id)
        if player is None or player.has_lost or resolved is None:
            return
        if resolved.type == EventType.MILL:
            self.mill(player, resolved.get("count", 1))
        else:
            self._finish_draw_batch(player, resolved.get("count", 1), first_in_draw_step, receipt=receipt)

    def _finish_draw_batch(self, player, count, first_in_draw_step=False, *, receipt=None):
        # A DRAW event (possibly with a bumped count).
        n = count
        if len(player.library) < n:
            # Trying to draw from an empty library is a loss (RULE
            # 704.5c), flagged for the SBA check rather than raising.
            player.attempted_draw_from_empty = True  # type: ignore[attr-defined]
        for draw_index in range(n):
            drawn = player.draw(1)
            if drawn:
                # RULE 702.94a: offer the first-draw reveal before the
                # completed draw increments this turn's count.
                if self.state.cards_drawn_this_turn.get(player.id, 0) == 0:
                    self._arm_miracle(player, drawn[0])
                self.state.record_stat(player.id, "draw", amount=len(drawn))
                # RULE 121.2: drawing several cards is several individual draws.
                # Snapshot the ordinal within this player's own draw step; an
                # extra draw step starts a fresh range at its STEP_BEGIN event.
                ordinal = None
                if self.state.current_step == "draw" and self.state.active_player.id == player.id:
                    ordinal = 0
                    for prior in self.state.events_this_turn():
                        if prior.type == EventType.STEP_BEGIN:
                            break
                        if (prior.type == EventType.DRAW and prior.get("player_id") == player.id
                                and prior.get("draw_step_ordinal") is not None):
                            ordinal += int(prior.get("count", 1))
                for index, card in enumerate(drawn):
                    if receipt is not None:
                        receipt.append((card.instance_id, card.zone_incarnation))
                    self.state.fire_event(GameEvent(
                        EventType.DRAW, player_id=player.id, count=1,
                        instance_ids=[card.instance_id],
                        zone_incarnations={str(card.instance_id): card.zone_incarnation},
                        first_in_draw_step=first_in_draw_step and index == 0,
                        draw_step_ordinal=None if ordinal is None else ordinal + index + 1,
                    ))

            if (self.state.pending_choice or {}).get("kind") == "miracle_reveal":
                self.state.pending_choice["remaining_batch"] = n - draw_index - 1
                return
            first_in_draw_step = False

    def _maybe_offer_dredge(self, player: Player, *, receipt: Optional[list] = None) -> bool:
        """RULE 702.52a-c — if ``player`` would draw a card and has one or
        more Dredge cards in their graveyard with at least that card's N in
        their library, open a `dredge` `pending_choice` and return ``True``
        (the caller then defers the draw). "You may", so "draw a card" is
        always an option too. Returns ``False`` when there is nothing to
        offer, leaving the ordinary draw to proceed.
        """
        if self.state.pending_choice is not None:
            return False
        candidates = [
            o for o in player.graveyard
            if (_dredge_value(o) or 0) > 0 and _dredge_value(o) <= len(player.library)
        ]
        if not candidates:
            return False
        options = [
            {
                "id": str(o.instance_id),
                "instance_id": o.instance_id,
                "label": f"{o.name} (Dredge {_dredge_value(o)})",
            }
            for o in candidates
        ]
        options.append({"id": "draw", "label": "Eine Karte ziehen"})
        self.open_choice({
            "kind": "dredge",
            "player_id": player.id,
            "prompt": "Statt zu ziehen aufmahlen (Dredge)?",
            "options": options,
            "draw_receipt": receipt,
        })
        return True
    @continuations.choice("dredge", answer=continuations.ANSWER_STR, rule="702.52")
    def _resume_dredge(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Answer a `dredge` `pending_choice` (RULE 702.52b): ``"draw"`` /
        ``None`` draws the deferred card normally; a card's instance id
        mills that card's N and, if it milled anything or not, returns the
        card from the graveyard to its owner's hand."""
        player = self.state.player_by_id(choice["player_id"])
        if answer in (None, "draw", "decline"):
            self._single_draw(player, receipt=choice.get("draw_receipt"))
            return
        try:
            card = self.state.find_object(int(answer))
        except (TypeError, ValueError):
            card = None
        n = _dredge_value(card) if card is not None else None
        if card is None or n is None or card.zone != Zone.GRAVEYARD:
            self._single_draw(player, receipt=choice.get("draw_receipt"))
            return
        self.state.pending_dredge_return = {"player_id": player.id, "instance_id": card.instance_id,
                                            "incarnation": card.zone_incarnation}
        self.mill(player, n)
        if not self.state.pending_choice:
            self._finish_pending_dredge_return()

    def _finish_pending_dredge_return(self):
        pending = self.state.pending_dredge_return
        if pending is None or self.state.pending_choice:
            return
        self.state.pending_dredge_return = None
        player = self.state.player_by_id(pending["player_id"])
        card = self.state.find_object(pending["instance_id"])
        if (player is not None and not player.has_lost and card is not None
                and card.zone == Zone.GRAVEYARD and card.zone_incarnation == pending["incarnation"]):
            self.return_from_graveyard(card, "hand")
    def mill(self, player: Player, count: int) -> None:
        if count <= 0:
            return self._mill(player, count)
        # RULE 614.1/701.13: "if a player would mill N cards, they mill N plus 4 instead" (The Water Crystal) — routed
        # through `apply_replacements` like `gain_life`; with no such replacement active `_mill` runs synchronously.
        event = GameEvent(EventType.WOULD_MILL, player_id=player.id, count=count)
        self.apply_replacements(event, on_resolved={"kind": "mill", "player_id": player.id, "count": count})

    def _request_shared_mill(self, count):
        """RULE 608.2f: settle each player's mill replacements before moving any cards."""
        if count > 0:
            self._advance_shared_mill({
                "count": count, "players": [p.id for p in self.state.living_players_apnap()],
                "resolved": [],
            })

    def _advance_shared_mill(self, frame):
        if frame["players"]:
            player_id = frame["players"].pop(0)
            event = GameEvent(EventType.WOULD_MILL, player_id=player_id, count=frame["count"])
            self.apply_replacements(event, on_resolved={
                "kind": "shared_mill", "frame": frame, "player_id": player_id,
            })
            return
        with self.state.simultaneous():
            for player_id, count in frame["resolved"]:
                player = self.state.player_by_id(player_id)
                if not player.has_lost:
                    self._mill(player, count)

    def _finish_shared_mill(self, callback, resolved):
        frame = callback["frame"]
        if resolved is not None:
            frame["resolved"].append((callback["player_id"], int(resolved.get("count", frame["count"]))))
        self._advance_shared_mill(frame)

    def _finish_mill(self, player_id, count, resolved):
        player = self.state.player_by_id(player_id)
        if player is not None and not player.has_lost and resolved is not None:
            self._mill(player, int(resolved.get("count", count) or 0))

    def _mill(self, player: Player, count: int) -> None:
        milled: list[GameObject] = []
        for _ in range(count):
            if not player.library:
                break
            obj = player.library.pop()
            # RULE 701.17a / 614.1: a milled card is put into the graveyard, so every graveyard replacement
            # (Rest in Peace, Leyline of the Void, Dauthi Voidwalker, ...) applies through the same funnel as a
            # discard or a death; RULE 616.1 order is that funnel's fixed redirect chain (see `_move_to_graveyard`).
            self._move_to_graveyard(obj, cause=MILL_CAUSE)
            if obj.zone == Zone.EXILE:
                # RULE 701.17c: the card is still a milled card in the zone it moved to (a public one).
                obj.milled_exile_incarnation = obj.zone_incarnation
            milled.append(obj)
        # RULE 400.7 / 701.17: record these visits before mill triggers can move a card.
        self.context.latest_milled_visits = [(obj, obj.zone_incarnation) for obj in milled]
        self.state.fire_event(GameEvent(EventType.MILL, player_id=player.id, count=count))
        if milled:
            # RULE 701.17 moves all cards from one mill instruction together.
            # Preserve the moved-card snapshot before any triggered ability
            # can return/exile one of them; batch triggers must see one event.
            self.state.fire_event(GameEvent(
                EventType.CARDS_MILLED,
                player_id=player.id,
                cards=[{
                    "instance_id": obj.instance_id,
                    "zone_incarnation": obj.zone_incarnation,
                    "owner_id": obj.owner_id,
                    "object_types": sorted(obj.type_words),
                    "subtypes": obj.card.type_line.partition("—")[2].strip().lower().split(),
                    # RULE 701.17c / 614.1: where the card ended up. A "put into your graveyard from your library"
                    # trigger needs `graveyard` here; a "milled" trigger does not care.
                    "to_zone": obj.zone.value,
                } for obj in milled],
                # RULE 701.17 / 603.2c: "whenever 1 or more nonland cards are milled ... that many" counts the
                # nonland cards of this one milling instruction (Screeching Scorchbeast).
                nonland_count=sum(1 for obj in milled if "land" not in obj.type_words),
            ))
        for obj in milled:
            if obj.zone == Zone.GRAVEYARD:
                # RULE 603.6c: this per-card event is the "put into a graveyard from the library" occurrence (and
                # the turn history's graveyard arrivals), so a card a replacement exiled instead raises none.
                self.state.fire_event(GameEvent(
                    EventType.MILLED_CARD,
                    player_id=player.id,
                    instance_id=obj.instance_id,
                    owner_id=obj.owner_id,
                    object_types=sorted(obj.type_words),
                    subtypes=obj.card.type_line.partition("—")[2].strip().lower().split(),
                ))
            if not obj.is_land:
                self.state.fire_event(
                    GameEvent(EventType.MILL_CARD, player_id=player.id, instance_id=obj.instance_id)
                )
    def _maybe_madness(self, player: Player, obj: GameObject) -> bool:
        """RULE 702.35a: a discarded Madness card is exiled instead of going
        to the graveyard, becomes castable from exile for its madness cost
        (`obj.alt_cast_cost`, bound alongside `obj.madness`) this turn, and
        — RULE 702.35b — is put into the graveyard if it hasn't been cast by
        the next end step (`MadnessToGraveyardEffect`, a delayed trigger).
        Returns ``True`` when it intercepted the move (the caller then skips
        the graveyard step but still fires the DISCARD_CARD event). PAR-26.
        """
        if not getattr(obj, "madness", False):
            return False
        if obj in player.hand:  # `discard` has already popped it; `discard_specific` hasn't
            player.remove_from_zone(obj, Zone.HAND)
        player.add_to_zone(obj, Zone.EXILE)
        obj.madness_exiled = True  # `_offer_cast` reads this to suppress the printed-cost offer
        self.state.temp_play_permissions[obj.instance_id] = self.state.internal_turn.number
        self.state.temp_play_permission_player[obj.instance_id] = player.id
        self.state.temp_play_permission_source[obj.instance_id] = obj.name
        self.state.temp_play_permission_same_turn_only.add(obj.instance_id)
        self.state.delayed_triggers.append(
            DelayedTrigger(
                controller_id=player.id,
                step="end",
                scope="any",
                effects=[MadnessToGraveyardEffect(source=obj)],
                targets=[obj],
                description=f"{obj.name}: Madness — in den Friedhof, falls nicht gewirkt",
            )
        )
        return True

    def _maybe_discard_to_battlefield(
        self, player: Player, obj: GameObject, cause_controller_id: Optional[str],
    ) -> bool:
        """RULE 614.1 (MEC-102): "if a spell or ability an opponent controls
        causes you to discard this card, put it onto the battlefield [with N
        +1/+1 counters] instead of putting it into your graveyard." (Loxodon
        Smiter/Obstinate Baloth/Nullhide Ferox/Dodecapod) — checked directly
        against ``obj``'s own `GameObject.replacement_effects` rather than
        through `RulesEngine._all_replacement_effects()` (battlefield-only),
        since the card carrying this ability is, by definition, still in
        hand right now — the same reason `_maybe_madness` above is its own
        self-contained check rather than going through the general
        replacement pipeline. See `effects/replacements.py`'s
        `_discard_to_battlefield_replacement` for the actual zone move.

        Returns ``True`` when it intercepted the move (the caller then skips
        its own graveyard step, mirroring `_maybe_madness`'s own return
        convention) — `DISCARD_CARD` still fires either way (RULE 614.1
        changes *how* the discard happens, not *whether* it happened).
        """
        for effect in obj.replacement_effects:
            if getattr(effect, "event_type", None) != EventType.WOULD_DISCARD:
                continue
            would_discard = GameEvent(
                EventType.WOULD_DISCARD,
                instance_id=obj.instance_id,
                player_id=player.id,
                cause_controller_id=cause_controller_id,
            )
            if effect.can_replace(would_discard, self.context):
                effect.apply_replacement(would_discard, self.context)
                return True
        return False

    def _arm_miracle(self, player: Player, obj: GameObject) -> None:
        """RULE 702.94a: reveal the first drawn card before committing its trigger."""
        granted = None if obj.miracle else continuous.granted_miracle_cost_for(self.state, player, obj)
        cost = obj.alt_cast_cost.mana if obj.miracle and obj.alt_cast_cost else granted
        if cost is None:
            return
        self.open_choice({
            "kind": "miracle_reveal", "player_id": player.id, "instance_id": obj.instance_id,
            "incarnation": obj.zone_incarnation, "cost": cost.render(), "granted": granted is not None,
            "prompt": "Erste gezogene Karte für Miracle vorzeigen?",
            "options": [{"id": "reveal", "label": obj.name, "card_id": obj.card.id},
                        {"id": "decline", "label": "Nicht vorzeigen"}],
        })

    @continuations.choice("miracle_reveal", answer=continuations.ANSWER_STR, rule="702.94a")
    def _resume_miracle_reveal(self, choice, answer):
        player = self.state.player_by_id(choice["player_id"])
        obj = self.state.find_object(choice["instance_id"])
        if (answer == "reveal" and obj is not None and obj in player.hand
                and obj.zone_incarnation == choice["incarnation"]):
            from ..binding.core import build_effects
            from ...parser.oracle.spec import EffectSpec
            from ..effects.core import TriggeredAbility

            self.state.reveal_card(obj, player.id)
            obj.miracle_revealed_incarnation = obj.zone_incarnation
            effect = EffectSpec("miracle_cast", {"cost": choice["cost"], "incarnation": choice["incarnation"],
                                                 "granted": choice["granted"]})
            ability = TriggeredAbility(EventType.DRAW, build_effects([effect], obj), source=obj,
                                       controller_id=player.id, description=f"Miracle — {obj.name}")
            event = GameEvent(EventType.DRAW, player_id=player.id, miracle_instance_id=obj.instance_id)
            self.pending_triggers.append((ability, event))
        if choice.get("remaining_batch"):
            self._finish_draw_batch(player, choice["remaining_batch"], False)
        for _ in range(choice.get("remaining_instruction", 0)):
            self._single_draw(player)

    @_one_event
    def discard(self, player: Player, count: int = 1, cause: Optional[GameObject] = None) -> None:
        """Non-interactive discard: cost payment (`GameEngine._pay_activation_
        cost`/`_pay_additional_cast_cost`, ward, RULE 514.3 cleanup) pays a
        cost or resolves an SBA in one synchronous call, so it can't pause
        for a chooser — see `discard_choice` for the interactive, effect-
        resolution version looting-shaped effects use instead.

        ``cause`` (MEC-101) is the spell/ability *responsible* for this
        discard — an effect's own `GameEffect.source`, or an activation/cast
        cost's own source object — stamped onto `DISCARD_CARD` as
        ``cause_controller_id`` so "a spell or ability **an opponent
        controls** causes you to discard `<X>`" (Pure Intentions, Guerrilla
        Tactics, the whole "caused discard" cycle) can tell a hostile
        discard apart from RULE 514.2's own hand-size cleanup or a card's
        own cost paid by its own controller, neither of which passes one.
        """
        discarded = 0
        cause_controller_id = getattr(cause, "controller_id", None)
        for _ in range(count):
            if not player.hand:
                break
            obj = player.hand.pop()  # auto-choose (no chooser in MVP)
            madness = self._maybe_madness(player, obj)  # RULE 702.35a
            if not madness and not self._maybe_discard_to_battlefield(  # RULE 614.1 (MEC-102)
                player, obj, cause_controller_id,
            ):
                self._move_to_graveyard(obj, cause="discard")
            discarded += 1
            self.state.fire_event(
                GameEvent(
                    EventType.DISCARD_CARD, player_id=player.id, instance_id=obj.instance_id,
                    zone_incarnation=obj.zone_incarnation,
                    # "…discards a permanent card." (Tergrid, God of
                    # Fright's own front face, MEC-43 round 4E) — the main
                    # printed type words *without* `GameObject.type_words`'
                    # always-on "permanent" (that property assumes a
                    # battlefield object; a hand card obviously isn't one),
                    # so a "permanent card" RULE 603.1 group condition can
                    # tell an instant/sorcery discard apart from the rest.
                    object_types=_main_type_words(obj.card),
                    cause_controller_id=cause_controller_id,
                    **self._lki_characteristics(obj),  # RULE 608.2h
                )
            )
        if discarded:
            self.state.fire_event(
                GameEvent(EventType.DISCARD, player_id=player.id, count=discarded)
            )

    @_one_event
    def discard_random(
        self, player: Player, count: int = 1, cause: Optional[GameObject] = None,
    ) -> None:
        """"…discards a card at random." (RULE 701.8d — Black Cat / Bottomless
        Pit / Hypnotic Specter family). Non-interactive like `discard`, but
        the card is chosen uniformly at random from ``player``'s hand rather
        than auto-picking the last one (which, for a random discard, would
        be a real rules difference — a chosen random card can be a bomb the
        player would never have pitched). Fires the same per-card
        `DISCARD_CARD` + aggregate `DISCARD` events and honours Madness
        (RULE 702.35a) exactly as `discard` does. ``cause`` — see `discard`'s
        own docstring (MEC-101).
        """
        discarded = 0
        cause_controller_id = getattr(cause, "controller_id", None)
        for _ in range(count):
            if not player.hand:
                break
            obj = random.choice(player.hand)
            player.hand.remove(obj)
            madness = self._maybe_madness(player, obj)  # RULE 702.35a
            if not madness and not self._maybe_discard_to_battlefield(  # RULE 614.1 (MEC-102)
                player, obj, cause_controller_id,
            ):
                self._move_to_graveyard(obj, cause="discard")  # RULE 614.1; also flags a commander (903.9a)
            discarded += 1
            self.state.fire_event(
                GameEvent(
                    EventType.DISCARD_CARD, player_id=player.id, instance_id=obj.instance_id,
                    zone_incarnation=obj.zone_incarnation,
                    object_types=_main_type_words(obj.card),
                    cause_controller_id=cause_controller_id,
                    **self._lki_characteristics(obj),  # RULE 608.2h
                )
            )
        if discarded:
            self.state.fire_event(
                GameEvent(EventType.DISCARD, player_id=player.id, count=discarded)
            )
    def discard_choice(
        self,
        player: Player,
        count: int,
        source: Optional[GameObject] = None,
        then_specs: Optional[list[dict]] = None,
        optional: bool = False,
    ) -> None:
        """Interactive discard (RULE 701.8): ``player`` — the one discarding,
        not necessarily an effect's controller (Mind Rot targets an
        opponent) — picks which ``count`` cards leave their own hand,
        through the same `_request_choose_objects` chooser that replaced
        "auto-pick the first candidate" for sacrifice/tap/bounce effects.
        Forced with no prompt when the hand has at most ``count`` cards left
        (a "discard your hand" effect, or `count` >= hand size) — nothing to
        choose between. Used by looting-shaped effects (`DiscardEffect`);
        cost payment still uses the plain, non-interactive `discard` (see
        its own docstring) since a cost is paid in one synchronous call.

        ``optional`` makes ``count`` a ceiling rather than a quota — "discard
        **up to** N cards" (Cathartic Pyre / Kinetic Augur / Daretti +2),
        the RULE 601.2b "you may" over each pick.

        ``then_specs`` (MEC-43 round 4C, Syphon Mind's "You draw a card for
        each card discarded this way") are serialized `EffectSpec` dicts
        applied once ``player`` actually discards — `request_choose_
        objects`'s own "if you do" tail runs in both the forced and the
        interactive branch, so this fires exactly once per real discard
        (never for a would-be discard against an empty hand), the same
        count `DiscardEffect`'s own ``count`` already asks for.
        """
        self._request_choose_objects(
            player, list(player.hand), "discard", count=count, optional=optional,
            prompt="Wähle eine Karte zum Abwerfen", source=source, then_specs=then_specs,
        )

    @_one_event
    def discard_matching(
        self, player: Player, mana_value: Optional[int] = None,
        cause: Optional[GameObject] = None, criteria: Optional[dict[str, Any]] = None,
    ) -> None:
        """Non-interactive "discards all cards with `<X>` mana value" (PAR-74
        — Infernal Kirin: "target player reveals their hand and discards all
        cards with that spell's mana value."). RULE 601.2c's "all" leaves
        nothing to choose between, unlike `discard_choice`'s RULE 701.8 pick
        — every matching card leaves, via the same non-interactive
        `discard_specific` Channel/Cycling costs use, rather than opening a
        chooser over a foregone conclusion. ``cause`` — see `discard`'s own
        docstring (MEC-101).
        """
        if mana_value is None and criteria is None:
            return
        from ...models.cards import card_query  # function-scoped: rules mixin <-> models import boundary

        for obj in list(player.hand):
            # PAR-291 M3, RULE 701.8 / 400.2: "discards all <class> cards" -- the class is a `card_query` criteria
            # over the card as it is in hand; an empty class (or hand) discards nothing.
            if mana_value is not None and obj.mana_value != mana_value:
                continue
            if criteria is not None and not card_query.matches(obj.card, criteria):
                continue
            self.discard_specific(obj, cause=cause)

    def look_at_hand(
        self, player: Player, owner: Player, source: Optional[GameObject] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> None:
        """"Look at target player's hand." (Clairvoyance, Peek, Glasses of Urza.) Nothing moves: the
        looking player is shown ``owner``'s hand — every card as an option, any click or "done"
        acknowledges — through a pending choice, the one thing only its decider ever sees
        (`game_session._redact`), so an opponent's hand stays hidden from everyone else (RULE 400.2).
        An empty hand has nothing to look at, so nothing opens."""
        if not owner.hand:
            return
        options = [
            {"id": "ok", "label": obj.name, "instance_id": obj.instance_id, "card_id": obj.card.id}
            for obj in owner.hand
        ]
        options.append({"id": "decline", "label": "Fertig"})
        self.open_choice({
            "kind": "look_hand",
            "player_id": player.id,
            "owner_id": owner.id,
            "prompt": f"Hand von {owner.name}",
            "source_name": source.name if source is not None else None,
            "options": options,
            **(extra or {}),
        })

    @continuations.choice("look_hand", answer=continuations.ANSWER_STR, rule="400.2")
    def _resume_look_hand(self, choice: dict[str, Any], answer: Optional[str]) -> None:
        """Close a look window before its impossible-selection follow-up."""
        if choice.get("enter_look"):
            # MEC-134 (RULE 601.2b): an "as ~ enters, look at an opponent's hand" step -- hand the pre-entry queue on to
            # whatever follows (the card-name pick), exactly as `_resume_choose_creature_type` does.
            _, _, continuation = self._take_enter_choice()
            if continuation is not None:
                continuation()
            return
        if choice.get("hand_else_specs"):
            outer = self.context.resolving_controller_id
            self.context.resolving_controller_id = choice.get("effect_controller_id")
            try:
                self._apply_effect_specs(choice["hand_else_specs"], self._object_by_instance_id(choice.get("source_id")))
            finally:
                self.context.resolving_controller_id = outer

    def exile_hand_choice(
        self,
        player: Player,
        count: int = 1,
        source: Optional[GameObject] = None,
        then_specs: Optional[list[dict]] = None,
        optional: bool = False,
        zone: str = "hand",
        nonland: bool = False,
        else_specs: Optional[list[dict]] = None,
        track_exiled_with: bool = False,
    ) -> None:
        """Interactive exile-from-hand (PAR-74 — Kyoki, Sanity's Eclipse:
        "target opponent exiles a card from their hand."). The exile sibling
        of `discard_choice` just above: ``player`` — not necessarily an
        effect's controller — picks which ``count`` cards leave their own
        hand, through the same `_request_choose_objects` chooser, whose
        ``"exile"`` action already exists for the Gemstone Caverns opening-
        hand pick (`offer_opening_hand_battlefield_choice`) and simply calls
        `RulesEngine.exile` on whatever object is chosen, hand card or not.
        ``zone="graveyard"`` is the same pick over the player's own graveyard
        ("target player exiles a card from their graveyard" — Merrow
        Bonegnawer, Scrabbling Claws).

        PAR-118: ``nonland`` offers only nonland cards ("exile a nonland card
        from your hand", The Wedding of River Song); ``else_specs`` run when
        nothing ends up exiled (declined or no eligible card), the mirror of
        ``then_specs``.
        """
        graveyard = zone == "graveyard"
        pool = list(player.graveyard if graveyard else player.hand)
        if nonland:
            pool = [obj for obj in pool if not obj.is_land]
        self._request_choose_objects(
            player, pool, "exile", count=count,
            optional=optional, else_specs=else_specs,
            prompt=(
                "Wähle eine Karte aus deinem Friedhof zum Exilieren" if graveyard
                else "Wähle eine Karte aus deiner Hand zum Exilieren"
            ),
            source=source, then_specs=then_specs,
            track_exiled_with=track_exiled_with,
        )

    def put_hand_cards_on_top(self, player: Player, count: int, position: str = "top") -> None:
        """Choose hand cards and put them on the top or bottom of their owner's library.

        RULE 401.4: cards put into a library at the same time are arranged in any order by their
        owner, so the pick order is the order even when every hand card moves (the chooser step is
        kept for a pool of two or more). ``position`` is ``"top"`` (the last pick ends on top) or
        ``"bottom"`` (the last pick ends lowest).
        """
        action = "hand_to_library_bottom" if position == "bottom" else "hand_to_library_top"
        self._request_choose_objects(
            player, list(player.hand), action, count=count,
            prompt=(
                "Lege Handkarten unter die Bibliothek (die zuletzt gewählte Karte liegt ganz unten)"
                if position == "bottom"
                else "Lege Handkarten auf die Bibliothek (die zuletzt gewählte Karte liegt ganz oben)"
            ),
        )

    def put_hand_card_on_bottom_then_draw(self, player: Player) -> None:
        """"You may put a card from your hand on the bottom of your library.
        If you do, draw a card." (Volcanic Spite) -- RULE 608.2d: "may" is the player's answer and so is which card
        goes; the draw waits for the pick and happens only when a card was put. An empty hand asks nothing.
        """
        if not player.hand:
            return
        self._request_choose_objects(
            player, list(player.hand), "hand_to_library_bottom", count=1, optional=True,
            prompt="Wähle eine Handkarte, die unter die Bibliothek kommt (dann ziehst du eine Karte)",
            then_specs=[{"type": "draw", "params": {"count": 1}}],
        )
    def put_hand_card_on_top_of_library(self, obj: GameObject) -> None:
        """Put a specific card from its owner's hand on top of their
        library — MEC-30's Penance ("Put a card from your hand on top of
        your library: …"), the chosen-card cost-payment counterpart to
        `put_hand_cards_on_top`'s chooser (a cost
        is a genuine RULE 602.1 choice, resolved by `ActivationMixin.
        _resolve_put_hand_card_cost` the same way `discard_specific` backs
        a plain discard-N cost's own chosen card)."""
        player = self.state.player_by_id(obj.owner_id)
        player.remove_from_zone(obj, Zone.HAND)
        player.add_to_zone(obj, Zone.LIBRARY)  # top of deck is the list end
    def discard_specific(self, obj: GameObject, cause: Optional[GameObject] = None) -> None:
        """Discard ``obj`` itself out of its owner's hand — Channel (RULE
        702.29)/Cycling (RULE 702.28)'s own "Discard this card" cost, unlike
        `discard` (a player-scoped count with no chooser, RULE 701.8's
        general form). ``cause`` — see `discard`'s own docstring (MEC-101);
        Channel/Cycling's own cost payment passes none (the card's own
        controller pays their own cost, never "an opponent's spell or
        ability"), but `discard_choice`'s interactive path threads its own
        ``source`` through here so a *forced* interactive discard still
        carries the causing ability."""
        player = self.state.player_by_id(obj.owner_id)
        cause_controller_id = getattr(cause, "controller_id", None)
        if not self._maybe_madness(player, obj) and not self._maybe_discard_to_battlefield(
            player, obj, cause_controller_id,  # RULE 614.1 (MEC-102)
        ):
            player.remove_from_zone(obj, Zone.HAND)
            self._move_to_graveyard(obj, cause="discard")
        self.state.fire_event(
            GameEvent(
                EventType.DISCARD_CARD, player_id=player.id, instance_id=obj.instance_id,
                zone_incarnation=obj.zone_incarnation,
                object_types=_main_type_words(obj.card),  # see `discard`'s own comment
                cause_controller_id=cause_controller_id,
                **self._lki_characteristics(obj),  # RULE 608.2h
            )
        )
        self.state.fire_event(
            GameEvent(EventType.DISCARD, player_id=player.id, count=1)
        )
