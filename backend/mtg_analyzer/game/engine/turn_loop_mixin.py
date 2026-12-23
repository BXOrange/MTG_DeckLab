"""The game engine: turn/phase/step loop, actions, goldfish (docs/02 R4.*).

Reference: docs/requirements/02_MVP_USECASES_REVISED.md R4.1-R4.3 (Game Loop, Priority,
Action Validation), UC3 (Goldfisch), docs/07 PART 1/8.

`RulesEngine` is the toolbox of rules primitives; `GameEngine` is the
loop that drives it: it walks a `TurnSequence`, opens priority windows in
which the stack resolves (RULE 117/608), runs step bodies (untap, draw,
combat damage, cleanup), and exposes validated player actions (play a
land, cast a spell, attack) plus a `legal_actions` query the UI/bot can
ask instead of guessing (docs/02 R4.3 — the frontend has no such check
today). `run_goldfish_turn` wires those together into a solo auto-turn
(UC3).
"""

from __future__ import annotations

from ..control import end_control_effects

import itertools
from contextlib import contextmanager
from typing import Any, Optional

from ...models.cards.card import Card
from ...models.game.events import EventType, GameEvent
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import GameState, StackItem
from ...models.mana.mana_cost import ManaCost
from ...models.mana.mana_pool import kept_mana_expiring_at
from ...models.game.player import Player
from .. import combat, condition_query, continuous, durations, face_down, variants
from ...models.decks import formats as game_format
from ...models.decks.formats import GameFormat, get_format
from ..costs import (
    DISCARD_HAND,
    PAY_LIFE_X,
    REMOVE_COUNTERS_ANY,
    REMOVE_COUNTERS_X,
    ActivationCost,
    parse_activation_cost,
)
from ..effects.core import ActivatedAbility, GrantSkipExtraTurnsEffect, StaticEffect
from ..mana_abilities import (
    hand_mana_abilities_for,
    mana_abilities_for,
    option_label,
    restriction_predicate_for_activation,
    restriction_predicate_for_cast,
    validate_color_split,
)
from ..phases import FIRST_STRIKE_DAMAGE_STEP, GamePhase, GameStep, default_turn_sequence
from ..rules.opponent_target_mixin import OPPONENT_CHOICE_KINDS
from ..rules_engine import RulesEngine
from ..targeting import (
    TargetSpec,
    ability_target_specs,
    all_requirements_satisfiable,
    legal_targets,
    partition_targets,
    requirements_with_targets,
    resolved_count,
    spell_target_specs,
)
from ..graveyard_cast import graveyard_cast_grant_for
from ..top_library import (
    may_cast_flash_from_top_of_library,
    may_cast_spell_from_top_of_library,
    may_play_land_from_top_of_library,
    top_library_life_payment_required,
)

#: Maximum hand size enforced at cleanup (RULE 402.2 / 514.1).
MAX_HAND_SIZE = 7

#: Safety cap so a misbehaving trigger/replacement can't hang the loop.
_MAX_RESOLUTIONS = 1000

#: Choices that suspend a proposed cast (`GameState.pending_cast_payment`) and resume it once answered (RULE 601.2b).
CAST_PAYMENT_CHOICE_KINDS = frozenset({"cast_pip_life_payment", "cast_life_gain_opponent"})


class TurnLoopMixin:
    """The turn/phase/step loop and its priority-window plumbing (RULE 500/117)."""

    @classmethod
    def new_game(
        cls,
        player_libraries: list[tuple[str, str, list[Card]]],
        starting_life: int = 40,
        starting_hand: int = 7,
        game_format: Optional[str] = None,
        archenemy_id: Optional[str] = None,
        player_sideboards: Optional[dict[str, list[Card]]] = None,
    ) -> "GameEngine":
        """Build a game from ``(player_id, name, library_cards)`` tuples.

        Each player's library is built from the given cards (top of the
        library is the end of the list), and an opening hand is drawn. No
        shuffle is applied — callers wanting randomness shuffle first — so
        games are reproducible for tests and the bot.

        ``game_format`` names a `models/game_format.py` record (RULE 8/9).
        Given one, its own starting life/hand size replace the arguments
        above — a caller picks *a format*, not a combination of numbers — and
        its RULE 9 variants are set up: Planechase's shared planar deck (RULE
        901.15), the archenemy's scheme deck and 40 life (RULE 904.4/904.5),
        a Vanguard avatar per player with its hand/life modifiers (RULE
        902.3/902.4). Without one, nothing changes: the explicit numbers win
        and no variant state exists, which is every existing caller.
        """
        fmt = get_format(game_format) if game_format else None
        if fmt is not None:
            starting_life, starting_hand = fmt.starting_life, fmt.starting_hand
        players: list[Player] = []
        for player_id, name, cards in player_libraries:
            player = Player(id=player_id, name=name, life=starting_life)
            for card in cards:
                obj = GameObject(card=card, owner_id=player_id, zone=Zone.LIBRARY)
                player.library.append(obj)
            from ..sideboard import load_sideboard
            load_sideboard(player, (player_sideboards or {}).get(player_id, []), game_format=game_format)
            players.append(player)

        state = GameState(players=players)
        engine = cls(state)
        if fmt is not None:
            state.format_name = fmt.name
            engine._setup_variants(fmt, archenemy_id)
        for player in players:
            # RULE 902.3: a Vanguard avatar's hand modifier changes how many
            # cards its controller starts with, so it has to be settled
            # before the opening hand is drawn.
            player.draw(max(0, starting_hand + player.hand_size_modifier))
        # Baseline for `GameState.announce_graveyard_arrivals` (RULE 603.6c).
        state.resync_graveyard_watch()
        return engine
    def _setup_variants(self, fmt: "GameFormat", archenemy_id: Optional[str]) -> None:
        """Put the RULE 9 variants' command-zone cards in place for a new game."""
        state = self.state
        if fmt.has(game_format.PLANECHASE):
            # RULE 901.5/901.15: one shared planar deck; RULE 901.9: the game
            # starts with its top card face up as the first plane, which
            # `planeswalk`-free setup does by simply leaving it on top.
            state.planar_deck = variants.build_planar_deck(state.players[0].id)
        if fmt.has(game_format.ARCHENEMY) and state.players:
            archenemy = next(
                (p for p in state.players if p.id == archenemy_id), state.players[0]
            )
            state.archenemy_id = archenemy.id
            archenemy.scheme_deck = variants.build_scheme_deck(archenemy.id)
            archenemy.life = fmt.archenemy_life  # RULE 904.4
        if fmt.has(game_format.VANGUARD):
            for player in state.players:
                avatar = variants.build_vanguard(player.id)
                if avatar is None:
                    continue
                player.vanguard = avatar
                hand_mod, life_mod = variants.vanguard_modifiers(avatar.name)
                player.hand_size_modifier = hand_mod
                player.life += life_mod  # RULE 902.4
    def _advance_turn_nr(self) -> None:
        """Bump the display-only round counter when the table wraps around.

        RULE 500.1 counts every player's turn separately, which is what
        `internal_turn.number` is; `turn_nr` counts how often the turn has come
        back around to whoever started, which is what players mean by
        "we're on turn 4". A player leaving the game (RULE 800.4a) would
        strand a counter keyed on them alone, so the reference point moves
        to whoever the turn lands on next in that case.
        """
        state = self.state
        if state.starting_player_id is None:
            state.starting_player_id = state.active_player.id
        elif not any(p.id == state.starting_player_id for p in state.players):
            state.starting_player_id = state.active_player.id
            state.turn_nr += 1
            return
        if state.active_player.id == state.starting_player_id:
            state.turn_nr += 1
    def begin_turn(self) -> None:
        """Advance to the next player's turn and reset per-turn state."""
        # RULE 103.6b: a manually begun first turn also closes setup reveals.
        self.state.opening_hand_revealed.clear()
        # RULE 511.3: an end of combat step left without `advance_step` still owes its cleanup, settled while
        # the outgoing player is still active (its "last combat" record belongs to them, not the next player).
        self._finish_end_combat()
        self.state.end_steps_this_turn = 0
        self.state.main_phases_this_turn = 0
        self.state.pending_extra_combats.clear()  # RULE 500.8: additions belong only to the outgoing turn.
        self.state.first_turn_draw_step_skipped = False
        self.state.pending_extra_end_steps = 0
        self.state.pending_extra_upkeep_steps = 0
        self.state.upkeep_steps_this_turn = 0
        # RULE 606.3: loyalty usage expires every turn, including an
        # opponent's turn on which an emblem may permit activation.
        for permanent in self.state.battlefield:
            permanent.loyalty_activations_this_turn = 0
        for player in self.state.players:
            player.extra_loyalty_activations_this_turn = 0
        # RULE 700.2 / MEC-68: "this turn" modal history expires before a
        # new turn's triggers can be collected or placed.
        self.state.trigger_mode_history.clear()
        if self.state.internal_turn.number == 0:
            self.state.internal_turn.number = 1
            self.state.active_player_index = 0
            # The reference point for the display-only round counter: round 1
            # begins with whoever takes turn 1 (`GameState.turn_nr`).
            self.state.turn_nr = 1
            self.state.starting_player_id = self.state.active_player.id
        else:
            # Capture the outgoing player's final spell count before rotating
            # — RULE 732.2's day/night check reads *last* turn's active
            # player, from the untap step of the turn about to begin.
            outgoing = self.state.active_player
            self.state._last_turn_player_id = outgoing.id
            self.state._last_turn_spell_count = self.state.spells_cast_this_turn.get(outgoing.id, 0)
            self.state.internal_turn.number += 1
            # RULE 500.7: a queued extra turn is taken right after this one,
            # before the normal next player — pop the front of the queue and
            # hand that player the turn instead of rotating the round-robin.
            # RULE 500.7/700.4: "If an opponent would begin an extra turn,
            # that player skips that turn instead." (Stranglehold-shaped)
            # — pop past every queued taker a live grant skips, so the
            # turn falls through to the next queued extra turn (or,
            # failing that, normal rotation) rather than handing the
            # skipped player anything.
            resume_id = self.state.extra_turn_resume_player_id
            normal_index = next(
                (i for i, p in enumerate(self.state.players) if p.id == resume_id),
                self.state.next_active_index(),
            )
            if self.state.players[normal_index].has_lost:
                self.state.active_player_index = normal_index
                normal_index = self.state.next_active_index()
            while True:
                is_extra = bool(self.state.extra_turns)
                if is_extra:
                    taker_id = self.state.extra_turns.pop(0)
                    self.state.active_player_index = next(
                        (i for i, p in enumerate(self.state.players) if p.id == taker_id), normal_index,
                    )
                else:
                    self.state.active_player_index = normal_index
                candidate = self.state.active_player
                if is_extra and any(
                    isinstance(e, GrantSkipExtraTurnsEffect) and permanent.controller_id != candidate.id
                    for permanent in self.state.battlefield
                    for e in getattr(permanent, "static_effects", None) or []
                ):
                    continue
                # RULE 614.10a: one replacement skips one whole turn; the
                # other replacements wait for the next occurrence.
                skip = next((e for e in candidate.player_effects if isinstance(e, StaticEffect) and e.skips_step("turn")), None)
                if skip is None:
                    self.state.extra_turn_resume_player_id = self.state.players[normal_index].id if is_extra else None
                    if is_extra:
                        self.state.players_begun_extra_turn.add(candidate.id)
                    break
                if skip.duration == "once":
                    candidate.player_effects.remove(skip)
                if not is_extra:
                    normal_index = self.state.next_active_index()
            self._advance_turn_nr()
        active = self.state.active_player
        # RULE 302.6: control since the turn began is independent of untapping,
        # including skipped untap steps and phased-out permanents (RULE 702.26).
        for obj in self.state.battlefield:
            if obj.controller_id == active.id:
                obj.summoning_sick = False
        active.turns_taken += 1  # RULE 500.1: this begins one more of the player's own turns
        self.state.internal_turn.player_id = active.id
        active.lands_played_this_turn = 0
        active.land_drops_given_up_this_turn = 0
        active.extra_land_plays_this_turn = 0
        # ENG-47: the per-turn history counters (spells cast, life gained/lost, cards
        # drawn/discarded, creatures died, damage dealt, …) are derived from the
        # turn-stamped event log (`models/game/turn_history.py`) — a new turn is a new
        # window, so none of them is reset here.
        self.state.cards_left_graveyard_this_turn.clear()
        # MEC-57: "the first time you would draw a card each turn, instead
        # …" (Scion of Halaster) — game-wide, same reason.
        self.state.first_draw_replaced_this_turn.clear()
        # Mana-potential tracking (`game/mana_potential.py`) — game-wide,
        # not `active.id`-only: a non-active player can still tap mana at
        # instant speed under `interactive_priority` (Multiplayer), and "open
        # + used = total capacity accessed this turn" must hold for the turn
        # now beginning regardless of whose turn it is.
        for player in self.state.players:
            self.state.mana_produced_this_turn[player.id] = {}
        # "Until your next turn, …" (RULE 611.2b) — a player-scoped effect
        # granted on someone's turn lapses the moment *that* player's next
        # turn begins, which is exactly now for `active`. Swept across every
        # player's `player_effects`, since the restricted player (Hope of
        # Ghirapur's target) generally isn't the one the duration is keyed to.
        for player in self.state.players:
            player.player_effects = [
                e for e in player.player_effects
                if getattr(e, "until_next_turn_of", None) != active.id
            ]
        # …and the same duration on a *permanent*-scoped replacement effect
        # (Jeska, Thrice Reborn's damage multiplier, which lives on the
        # targeted creature's own `replacement_effects` rather than on a
        # player).
        for obj in self.state.battlefield:
            if any(
                getattr(e, "until_next_turn_of", None) == active.id
                for e in obj.replacement_effects
            ):
                obj.replacement_effects = [
                    e for e in obj.replacement_effects
                    if getattr(e, "until_next_turn_of", None) != active.id
                ]
        # RULE 701.15a: goad lasts "until the next turn of the controller of
        # that spell or ability" — so the moment a player's turn begins, every
        # goad *they* applied ends. The same "until your next turn" duration
        # as the two sweeps above, keyed per-goader on the creature rather
        # than by an effect object, since goaded is a designation and not an
        # effect (701.15b). The static half (`_goaded_by_static`) is not swept
        # here: it is re-derived every recompute and lasts as long as its
        # source does.
        for obj in self.state.battlefield:
            obj.goaded_by.discard(active.id)
            # RULE 701.35b: detain lasts "until your next turn" too — same
            # per-detainer sweep as goad just above.
            obj.detained_by.discard(active.id)
        # RULE 611.2b: "until your next turn" ends as that player's turn
        # begins — the one duration a `temp_*` field can't express, since
        # those are all cleared at the cleanup step of the turn they were
        # created in (`game/durations.py`).
        if durations.sweep(self.state, "turn_begin"):
            self.recompute_continuous_effects()
        self._clear_combat()
        # RULE 117.3a: the active player receives priority at the start of
        # their turn (harmless bookkeeping for solo play; the primitive an
        # interactive multiplayer loop drives via `pass_priority(player)`).
        self.give_priority(active)
        self.state.fire_event(
            GameEvent(EventType.TURN_BEGIN, player_id=active.id, turn=self.state.internal_turn.number)
        )
    def run_turn(self) -> None:
        """Run one full turn: walk every step, giving priority where due."""
        self._begin_turn_steps()
        while self._cursor < len(self._turn_steps):
            if self.state.game_over or self.state.pending_choice:
                return
            self.advance_step()
        self.state.fire_event(
            GameEvent(EventType.TURN_END, player_id=self.state.active_player.id)
        )
    def start(self) -> None:
        """Begin the game at turn 1, positioned before the first step.

        The next ``advance_step`` runs the untap step. Between advances a
        player can take actions (play a land, cast, attack); each action
        auto-resolves the stack (a session with no opponent has no one to
        hold priority), so a goldfish plays out one deliberate step at a
        time with full undo between them.
        """
        self._begin_turn_steps()
    def _begin_turn_steps(self) -> None:
        self.begin_turn()
        self._turn_steps = list(default_turn_sequence().iter_steps())
        self._cursor = 0
    @property
    def step_cursor(self) -> int:
        """How far through the current turn's steps we are (for snapshots)."""
        return self._cursor
    def next_priority_step(self) -> str:
        """The name of the next step in which anyone will get priority, or
        ``"next_turn"`` once this turn has none left (VIS-12: what the
        board's "Pass" button says comes next).

        Reads the scheduled steps only: untap/cleanup give nobody priority
        (RULE 502.3/514.3) and a combat phase already marked skipped is
        passed over, but a skip that is still only *pending* (a "skip your
        next combat" not yet consumed) or an extra combat not yet queued
        into the list can't be known here.
        """
        if self.state.pending_extra_end_steps and self.state.current_step == 'end':
            return 'end'
        for phase, step in self._turn_steps[self._cursor:]:
            if getattr(phase, "skipped", False) or not step.gives_priority:
                continue
            return step.name
        return "next_turn"

    def resume_at(self, cursor: int) -> None:
        """Restore the stepping position after a state was swapped in (undo).

        Snapshots retain the turn's step list, including inserted phases.
        A portable replay without a retained list uses the standard sequence.
        """
        if not self._turn_steps:
            self._turn_steps = list(default_turn_sequence().iter_steps())
        self._cursor = cursor
    def auto_play_step(self) -> None:
        """Auto-play the greedy goldfish line for the *current* step.

        Used by an interactive session's "auto-turn" so it can reuse the
        same develop-board / attack logic as ``run_goldfish_turn`` while
        still driving the step cursor (``advance_step``) rather than
        running a whole turn behind its back.
        """
        step = self.state.current_step
        if step == "main1":
            self._goldfish_develop_board()
            self.resolve_until_stable()
        elif step == "declare_attackers":
            self._goldfish_attack()
    def advance_step(self) -> Optional[tuple[str, str]]:
        """Run the next step, rolling over to the next turn when exhausted.

        Returns the ``(phase, step)`` just run, or ``None`` if the game is
        over. Turn-based actions (untap, draw, combat damage, cleanup) run
        as part of the step; the caller injects any player actions before
        the next advance.
        """
        if self.state.game_over or self.state.pending_choice:
            return None
        self._finish_end_combat()  # RULE 511.3: leaving the end of combat step removes creatures from combat
        # RULE 500.4-adjacent: drain any "additional combat phase" request an
        # effect queued since the last advance (`ExtraCombatPhaseEffect`) —
        # done here, not where it's queued, since only `GameEngine` (not the
        # effect that requested it) can see `_turn_steps`/`_cursor`.
        requests = self.state.pending_extra_combats
        self.state.pending_extra_combats = []
        for request in requests:
            if isinstance(request, dict):
                if request.get("after_second_main"):
                    # RULE 505.1b: wait for the second actual main phase,
                    # including inserted phases; a phase already over cannot
                    # receive a new addition retroactively (RULE 500.8).
                    if self.state.main_phases_this_turn < 2:
                        self.state.pending_extra_combats.append(request)
                        continue
                    current = self._turn_steps[max(0, self._cursor - 1)][0] if self._turn_steps else None
                    if getattr(current, "main_phase_number", None) != 2 or current.skipped:
                        continue
                self.insert_additional_combat_phase(**request)
            else:
                self.insert_additional_combat_phase(request)
        self._insert_pending_beginning_phases()
        self._insert_pending_end_steps()
        self._insert_pending_upkeep_steps()
        ended_combat = self.state.end_combat_requested
        if ended_combat:
            self.state.end_combat_requested = False
            # RULE 725.2d: skip this phase's remaining steps. A separately
            # scheduled additional combat is the next phase and must still run.
            phase = self._turn_steps[max(0, self._cursor - 1)][0] if self._turn_steps else None
            while self._cursor < len(self._turn_steps) and self._turn_steps[self._cursor][0] is phase:
                self._cursor += 1
        if self.state.end_turn_requested:
            # RULE 500-adjacent "end the turn" (Day's Undoing) — the
            # reminder text's own "discard down to your maximum hand size.
            # Damage wears off, and 'this turn'/'until end of turn' effects
            # end" is exactly RULE 514.1/514.2, so it's the real cleanup
            # step's own body, not a re-derived copy of it (`RulesEngine.
            # end_the_turn` can't call this directly — no GameEngine
            # back-reference, the same reason `pending_extra_combats` is
            # queued rather than actioned from an effect). Then fast-
            # forward past every remaining step of the current turn, so
            # this same call rolls straight into `_begin_turn_steps` below
            # instead of running combat/postcombat/end for a turn the
            # effect already said is over.
            self.state.end_turn_requested = False
            self.state.current_phase = "ending"
            self.state.current_step = "cleanup"
            self._step_cleanup()
            self._cursor = len(self._turn_steps)
            if self.state.pending_choice:
                self.state.priority_player_index = None
                return ("ending", "cleanup")
            self._finish_step_window("ending", "cleanup", False)
            if self.state.game_over or self.state.pending_choice or self.state.priority_player is not None:
                return ("ending", "cleanup")
        if not ended_combat and self.state.current_step == "declare_attackers":
            self._enforce_attacks_if_able()
            self._enforce_goad_requirements()
            self._enforce_must_attack_player()
            self._enforce_attack_alone_restrictions()
            self._fire_player_attacked_events()
            self._fire_attacks_alone_event()
        if not ended_combat and self.state.current_step == "declare_blockers":
            self._enforce_block_requirements()
            self._fire_unblocked_events()
        if not self._turn_steps or self._cursor >= len(self._turn_steps):
            self.state.fire_event(
                GameEvent(EventType.TURN_END, player_id=self.state.active_player.id)
            )
            self._begin_turn_steps()
        self._schedule_first_strike_step()
        phase, step = self._turn_steps[self._cursor]
        self._cursor += 1
        self._run_step(phase, step)
        return (phase.name, step.name)

    def _schedule_first_strike_step(self) -> None:
        """RULE 510.4: if at least one attacking or blocking creature has first
        strike or double strike as the combat damage step begins, the phase gets
        a second combat damage step. Splice a distinct ``first_strike_damage``
        step (its own SBA / trigger / priority window, RULE 510.3 + 117.3) in
        front of the regular ``combat_damage`` step. The list is the per-turn
        mutable one snapshots retain, so undo/clone keep the inserted step; the
        step just before the cursor tells a resumed walk it already ran."""
        if self._cursor >= len(self._turn_steps):
            return
        phase, step = self._turn_steps[self._cursor]
        if step.name != "combat_damage" or phase.skipped:
            return
        if self._cursor and self._turn_steps[self._cursor - 1][1].name == FIRST_STRIKE_DAMAGE_STEP:
            return
        if not self._combat_has_first_strikers():
            return
        self._turn_steps.insert(self._cursor, (phase, GameStep(FIRST_STRIKE_DAMAGE_STEP, rule="510")))
    def _run_step(self, phase: GamePhase, step: GameStep) -> None:
        # RULE 103.6b: session builders prepare turn one before mulligans;
        # its first actual step ends the public opening-hand reveal window.
        self.state.opening_hand_revealed.clear()
        self.state.current_phase = phase.name
        self.state.current_step = step.name
        if step.name == "draw":
            self.state.priority_player_index = None
            self.state.priority_passed.clear()

        # Rule-override skips (docs/07 PART 8): "skip your untap step", etc.
        if self.rules.should_skip_step(self.state.active_player, step.name):
            return
        # RULE 500.11: "skips their next combat phase" — consumed as the phase opens, then every step of it is
        # passed over (the one-shot skip effect is spent by its first step).
        if getattr(phase, "skipped", False):
            return
        if phase.steps and step is phase.steps[0] and self.rules.should_skip_step(self.state.active_player, phase.name):
            phase.skipped = True
            return

        if step.name == "draw" and self._skip_first_draw_step():
            # RULE 103.8a: skip the step, including other-player actions. Only this one: an additional beginning
            # phase (RULE 500.8) brings a second draw step that is not "the draw step" being skipped.
            self.state.first_turn_draw_step_skipped = True
            return
        if step.name == "end":
            self.state.end_steps_this_turn += 1
        if step.name == "upkeep":
            self.state.upkeep_steps_this_turn += 1
        if phase.name in {"precombat_main", "postcombat_main"} and step is phase.steps[0]:
            self.state.main_phases_this_turn += 1
            phase.main_phase_number = self.state.main_phases_this_turn
        if step.name == "draw":
            self.state.pending_turn_step = {"phase": phase.name, "step": step.name,
                                            "gives_priority": step.gives_priority}
            self.state.turn_draw_pending_triggers = self.rules.pending_triggers
            # MEC-32: reset right as this player's own draw step begins, so
            # `RulesEngine._single_draw` can tell "the step's own first
            # draw" apart from a later one within the same step (Notion
            # Thief/Chains of Mephistopheles's shared exemption clause).
            self.state.first_draw_done_this_step[self.state.active_player.id] = False
        # RULE 611.2: durations end as the step begins, before checking
        # beginning-of-step triggers against the resulting characteristics.
        if step.name in ("end", "upkeep") and durations.sweep(self.state, "end_step" if step.name == "end" else "upkeep"):
            self.recompute_continuous_effects()
        self.state.fire_event(GameEvent(EventType.STEP_BEGIN, step=step.name, phase=phase.name,
                                       main_phase_number=getattr(phase, 'main_phase_number', None),
                                       # "…your first upkeep each turn" (Paradox Haze): which upkeep step of the turn this is.
                                       step_number=self.state.upkeep_steps_this_turn if step.name == "upkeep" else None))
        if phase.steps and step is phase.steps[0] and getattr(phase, "untap_controller_id", None):
            # RULE 603.7: the delayed trigger belongs to this specific combat.
            from ..effects.attachments_transforms import TapEffect
            self.state.stack.append(StackItem(
                kind="ability", controller_id=phase.untap_controller_id,
                effects=[TapEffect(selector=getattr(phase, "untap_selector", None)
                                  or {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}},
                                  untap=True)],
                description="Zusätzlicher Kampf: Kreaturen enttappen", category="triggered_ability",
            ))
        self._fire_delayed_triggers(step.name)
        self._execute_step_body(step)

        if step.name == "draw":
            return  # the resumable turn-based sequence owns this window
        if self.state.combat_damage_division is not None:
            # MEC-186: players are still dividing combat damage (RULE 510.1c-d); the window opens when the last
            # division is answered and the step has been dealt (`_resume_combat_damage_division`).
            self.state.pending_turn_step = {"phase": phase.name, "step": step.name, "gives_priority": step.gives_priority}
            return
        self._finish_step_window(phase.name, step.name, step.gives_priority)

    def _finish_step_window(self, phase_name, step_name, gives_priority):
        if step_name == "cleanup":
            self.state.priority_player_index = None
            self.state.priority_passed.clear()
            if self.state.pending_choice:
                return
            # RULE 514.3a: expiring effects can leave an illegal attachment.
            # If a state-based action occurs or a trigger is waiting, give
            # priority in this cleanup and schedule another one after it.
            acted = self.rules.check_state_based_actions()
            if self.state.game_over:
                return
            gives_priority = bool(gives_priority or acted or self.rules.pending_triggers or self.state.stack)
            if self.state.pending_choice or self.state.player_loss_batch:
                self.state.pending_turn_step = {"phase": phase_name, "step": step_name,
                                                "gives_priority": gives_priority}
                return
            if gives_priority:
                phase = default_turn_sequence().phases[-1]
                cleanup = next(step for step in phase.steps if step.name == "cleanup")
                self._turn_steps.insert(self._cursor, (phase, cleanup))
        if step_name == "draw":
            # RULE 117.5: only after ALL turn-based draws, check SBAs before
            # granting priority. A loss-replacement choice can pause here too.
            self.rules.check_state_based_actions()
            if self.state.game_over:
                self.state.turn_draw_pending_triggers = None
                self.state.turn_draw_delayed_triggers.clear()
                return
            if self.state.pending_choice or self.state.player_loss_batch:
                self.state.pending_turn_step = {"phase": phase_name, "step": step_name,
                                                "gives_priority": gives_priority}
                return
        if step_name == "draw":
            living = {player.id for player in self.state.living_players()}
            self.rules.pending_triggers[:] = [
                (ability, event) for ability, event in self.rules.pending_triggers
                if self.rules._trigger_controller_id(ability, event) in living
            ]
            self.state.stack.extend(item for item in self.state.turn_draw_delayed_triggers
                                    if item.controller_id in living)
            self.state.turn_draw_delayed_triggers.clear()
        if not gives_priority:
            # RULE 117.3a: nobody receives priority during untap or cleanup.
            # Cleared rather than left pointing at whoever held it last, so
            # "is anybody able to act right now?" is answerable from the
            # state alone (`GameSession._advance_to_priority_window` runs
            # through exactly these steps on that basis).
            self.state.priority_player_index = None
            self.state.priority_passed.clear()
        else:
            # RULE 117.3a: (re-)grant priority to the active player as this
            # step's window opens.
            recipient = self.state.active_player
            if recipient.has_lost:
                # RULE 800.4j: a departed active player's turn continues;
                # the next living player receives their priority instead.
                recipient = next(iter(self.state.living_players_apnap()), recipient)
            self.give_priority(recipient)
            # Turn-based actions can create triggers; resolve everything and
            # let priority pass around until the stack is empty (RULE 117).
            # Solo/goldfish auto-drains here. With `interactive_priority` the
            # triggers still go on the stack (so everyone can *see* what's
            # waiting and respond to it) but nothing resolves on its own —
            # each object comes off only when all players have passed in
            # succession, which is the session's job to drive.
            if self.interactive_priority:
                self.rules.put_triggers_on_stack()
            else:
                self.resolve_until_stable()

        # RULE 500.4: unused mana empties as the step ends — except mana an effect lets you keep (`ManaPool.kept`).
        for player in self.state.players:
            continuous.empty_mana_pool(self.state, player, kept_mana_expiring_at(step_name))
        self.state.fire_event(GameEvent(EventType.STEP_END, step=step_name, phase=phase_name))
        if step_name == "draw":
            self.state.turn_draw_pending_triggers = None
    def _insert_pending_beginning_phases(self) -> None:
        """RULE 500.8: each queued additional beginning phase (untap, upkeep, draw) goes directly after the phase
        in progress, the most recently created first when several follow the same phase (the same slot, so a later
        splice simply lands ahead of an earlier one)."""
        count = self.state.pending_extra_beginning_phases
        self.state.pending_extra_beginning_phases = 0
        steps = self._turn_steps
        if not count or not steps:
            return
        current = steps[max(0, self._cursor - 1)][0]
        insert_at = self._cursor
        while insert_at < len(steps) and steps[insert_at][0] is current:
            insert_at += 1
        for _ in range(count):
            phase = default_turn_sequence().phases[0]  # the standard beginning phase (RULE 501-504)
            steps[insert_at:insert_at] = [(phase, step) for step in phase.steps]

    def _insert_pending_upkeep_steps(self) -> None:
        """RULE 500.8: "that player gets an additional upkeep step after this step" (Paradox Haze) -- each queued step
        goes directly after the upkeep step in progress, inside the same beginning phase, and opens its own trigger
        and priority window."""
        count = self.state.pending_extra_upkeep_steps
        self.state.pending_extra_upkeep_steps = 0
        if not count or self.state.current_step != 'upkeep' or not self._turn_steps:
            return
        phase = self._turn_steps[max(0, self._cursor - 1)][0]
        self._turn_steps[self._cursor:self._cursor] = [(phase, GameStep('upkeep', rule='503')) for _ in range(count)]

    def _insert_pending_end_steps(self) -> None:
        count = self.state.pending_extra_end_steps
        self.state.pending_extra_end_steps = 0
        if not count or self.state.current_step != 'end' or not self._turn_steps:
            return
        # RULE 500.9: insert after this step, before cleanup. Each new
        # end step opens its own trigger/priority window in the same phase.
        phase = self._turn_steps[max(0, self._cursor - 1)][0]
        self._turn_steps[self._cursor:self._cursor] = [
            (phase, GameStep('end', rule='513')) for _ in range(count)
        ]

    def insert_additional_combat_phase(self, main_phase_too: bool = False, *,
                                       after_current_phase: bool = False,
                                       untap_controller_id: Optional[str] = None,
                                       after_second_main: bool = False,
                                       untap_selector: Optional[dict] = None) -> None:
        """RULE 500.4-adjacent "after this combat phase, there is an
        additional combat phase[, followed by an additional main phase]"
        (Combat Celebrant/Godo/Aurelia/Xenagos-shaped triggered abilities;
        ``main_phase_too`` covers World at War/Aggravated Assault's own
        activated-ability wording instead). No CR number of its own — this
        is the turn genuinely growing an extra phase, not a skip/replace —
        so it splices a fresh `GamePhase("combat", …)` (and, if asked, a
        fresh `postcombat_main`) straight into `_turn_steps`, the same
        mutable per-turn step list `advance_step`'s cursor already walks;
        `phases.default_turn_sequence`'s own docstring flagged this exact
        insertion as the reason that function returns a fresh instance
        every call.

        Inserted right after the *next* upcoming ``end_combat`` in the
        list (found from the current cursor onward — the combat phase
        that's still in progress when this fires, since the trigger
        resolves mid-combat), not at the raw cursor position itself,
        which would otherwise splice the new phase's steps *before* the
        current combat's own remaining declare-blockers/damage/end-combat
        steps and reorder them.

        A no-op outside the interactive step-cursor model (`start`/
        `advance_step` never called — `_turn_steps` still empty, `run_turn`'s
        own one-shot loop): no shipped card reaches extra-combat that way in
        this codebase, so nothing currently needs it, and inventing a second
        insertion path for an unreachable case isn't worth the surface.
        """
        steps = self._turn_steps
        if not steps:
            return
        insert_at = len(steps)
        if after_current_phase or after_second_main:
            # RULE 500.8: insert directly after the selected current phase.
            current = steps[max(0, self._cursor - 1)][0]
            insert_at = self._cursor
            while insert_at < len(steps) and steps[insert_at][0] is current:
                insert_at += 1
        else:
            for i in range(max(0, self._cursor - 1), len(steps)):
                if steps[i][1].name == "end_combat":
                    insert_at = i + 1
                    break
        new_combat = GamePhase(
            "combat",
            [
                GameStep("begin_combat", rule="507"),
                GameStep("declare_attackers", rule="508"),
                GameStep("declare_blockers", rule="509"),
                GameStep("combat_damage", rule="510"),
                GameStep("end_combat", rule="511"),
            ],
        )
        new_steps = [(new_combat, s) for s in new_combat.steps]
        new_combat.untap_controller_id = untap_controller_id
        new_combat.untap_selector = untap_selector
        if main_phase_too:
            new_main = GamePhase("postcombat_main", [GameStep("main2", rule="505")])
            new_steps.append((new_main, new_main.steps[0]))
        steps[insert_at:insert_at] = new_steps
    def _execute_step_body(self, step: GameStep) -> None:
        handler = getattr(self, f"_step_{step.name}", None)
        if handler is not None:
            handler()
    def _fire_delayed_triggers(self, step_name: str) -> None:
        """Place any delayed triggered abilities (RULE 603.7) due this step on
        the stack, and drop them (they fire exactly once).

        A `DelayedTrigger` is due when its ``step`` matches this step and its
        ``scope`` is satisfied: ``"controller"`` needs the active player to be
        the trigger's controller ("your next upkeep"), ``"any"`` fires at the
        very next such step regardless of whose turn it is ("the next end
        step"). Placed as ordinary ``ability`` stack items — resolved by the
        normal stack/priority drain that follows the step's `give_priority`.
        """
        if not self.state.delayed_triggers:
            return
        active_id = self.state.active_player.id

        def _step_matches(dt_step: str) -> bool:
            # "your next main phase" (Mana Drain) fires at whichever main step
            # comes first — precombat (main1) or postcombat (main2).
            if dt_step == "main":
                return step_name in ("main1", "main2")
            return dt_step == step_name

        due, remaining = [], []
        for dt in self.state.delayed_triggers:
            # RULE 603.7b: a delayed ability limited to this turn expires.
            if getattr(dt, "max_turn", None) is not None and self.state.internal_turn.number > dt.max_turn:
                continue
            if (
                _step_matches(dt.step)
                and self.state.internal_turn.number >= getattr(dt, "min_turn", 0)
                and (dt.scope != "controller" or (getattr(dt, "step_player_id", None) or dt.controller_id) == active_id)
            ):
                due.append(dt)
                if dt.repeats:
                    remaining.append(dt)
            else:
                remaining.append(dt)
        self.state.delayed_triggers = remaining
        # RULE 603.4: a delayed ability with an "…unless <X>" rider
        # (`DelayedTrigger.condition` — Sauron, the Necromancer) only
        # triggers if its intervening-if holds when it would go on the
        # stack. Evaluated through the shared `ConditionalEffect` whitelist
        # so the semantics match the parser's `EffectSpec.condition`.
        due = [dt for dt in due if self._delayed_trigger_condition_holds(dt)]
        for dt in due:
            destination = (self.state.turn_draw_delayed_triggers
                           if step_name == "draw" and self.state.turn_draw_pending_triggers is not None
                           else self.state.stack)
            destination.append(
                StackItem(
                    kind="ability",
                    controller_id=dt.controller_id,
                    effects=dt.effects,
                    targets=dt.targets,
                    description=dt.description,
                    category="triggered_ability",
                )
            )

    def _delayed_trigger_condition_holds(self, dt: "DelayedTrigger") -> bool:
        """RULE 603.4: a `DelayedTrigger.condition` ("…unless ~ is your
        Ring-bearer") re-checked when the ability would go on the stack.
        ``None`` always fires; otherwise the check reuses `ConditionalEffect`'s
        whitelisted evaluator against the ability's own source (the first
        baked effect's ``source`` — the same one `DelayedTrigger.to_dict`
        reads) so it matches the parser's `EffectSpec.condition` semantics."""
        condition = getattr(dt, "condition", None)
        if not condition:
            return True
        from ..effects.core import ConditionalEffect

        src = getattr(dt.effects[0], "source", None) if dt.effects else None
        probe = ConditionalEffect(condition, dt.effects[0], source=src) if dt.effects else None
        if probe is None:
            return True
        return probe._condition_holds(self.rules.context, dt.targets)

    def _step_untap(self) -> None:
        active = self.state.active_player
        # RULE 502.1 / 702.26a: the untap step's first action is phasing,
        # simultaneously: every phased-in permanent with phasing the active
        # player controls phases out, and every permanent that phased out
        # under that player's control phases in. Both sets are computed
        # before either is applied, so a permanent phasing in this step is
        # not also phased out (it was phased out when the sets were taken).
        # Reads `state.battlefield` directly, not `permanents_controlled_by`,
        # since that filters phased-out objects out.
        battlefield = list(self.state.battlefield)
        phase_in_blocked = continuous.phase_in_prohibited(self.state)
        phase_in = [
            obj for obj in battlefield
            if obj.phased_out and obj.phased_out_with is None
            and obj.phase_in_source_visit is None
            and obj.controller_id == active.id
            and not phase_in_blocked
        ]
        phase_out = [
            obj for obj in battlefield
            if not obj.phased_out and obj.controller_id == active.id
            and combat.has(obj, "phasing")
        ]
        # RULE 702.26g/h: attachments phase with their host (indirectly),
        # whoever controls them; the attachment link is kept (unlike an
        # explicit phase-out effect) so the pair returns together.
        phase_in_ids = {obj.instance_id for obj in phase_in}
        phase_out_ids = {obj.instance_id for obj in phase_out}
        indirect_in = [
            obj for obj in battlefield
            if obj.phased_out and obj.phased_out_with in phase_in_ids
        ]
        indirect_out = [
            obj for obj in battlefield
            if not obj.phased_out and obj.attached_to in phase_out_ids
            and obj.instance_id not in phase_out_ids
        ]
        # RULE 702.26a / 603.10: "whenever ~ phases out" looks back to the permanent as it leaves play's sight, so the
        # event goes out before the flag flips (a phased-out permanent has no triggered abilities to find).
        for obj in phase_out + indirect_out:
            self.state.fire_event(GameEvent(
                EventType.PHASED_OUT, instance_id=obj.instance_id, controller_id=obj.controller_id,
                object_types=sorted(getattr(obj, "type_words", None) or []),
            ))
        for obj in phase_in + indirect_in:
            obj.phased_out = False
            obj.phased_out_with = None
        for obj in phase_out:
            obj.phased_out = True
        for obj in indirect_out:
            obj.phased_out = True
            obj.phased_out_with = obj.attached_to
        # RULE 702.26a: "whenever ~ phases in" -- only once everything has finished phasing, so a trigger sees
        # the board as the step left it (the sets above were taken before either direction was applied).
        for obj in phase_in + indirect_in:
            self.state.fire_event(GameEvent(
                EventType.PHASED_IN, instance_id=obj.instance_id, controller_id=obj.controller_id,
                object_types=sorted(getattr(obj, "type_words", None) or []),
            ))
        # RULE 502.3-adjacent (Winter Orb/Static Orb/Winter Moon): "players
        # can't untap more than N `<type>` during their untap steps" — a
        # flat, unscoped cap that applies to every player's untap step
        # identically, including each static's own controller. An empty
        # list means unrestricted (the overwhelmingly common case), so this
        # never changes anything for a board without one; an auto-pick
        # (first N matching permanents found) untaps up to each cap, the
        # same non-interactive MVP simplification `_sacrifice_candidate`'s
        # callers already make elsewhere. 2+ active caps are enforced
        # independently (each keeps its own running count), not merged.
        untap_caps = continuous.active_untap_caps(self.state, active)
        cap_counts = [0] * len(untap_caps)
        # RULE 502.3-adjacent (Stasis): "players skip their untap steps" is
        # unconditional and total — unlike `active_untap_caps`'s count limit,
        # nothing about the step happens at all (no bookkeeping either, the
        # same "whole step skipped" treatment `should_skip_step` gets, not
        # `has_no_untap_static`'s "just don't untap this one").
        skip_whole_step = continuous.all_untap_steps_skipped(self.state)
        from ..emblem_permissions import request_untap_selection
        if not skip_whole_step and request_untap_selection(self.rules, active, untap_caps):
            return
        selected_untaps = getattr(self.state, '_untap_cap_selected_ids', None)
        if selected_untaps is not None:
            del self.state._untap_cap_selected_ids
        # PAR-109: "Untap ~ during each other player's untap step" — permanents of the players whose untap
        # step this is *not* untap now as well (the step's own skip/no-untap gates still apply).
        if not skip_whole_step:
            for obj in list(self.state.battlefield):
                if (
                    obj.controller_id != active.id and obj.tapped
                    # Own-step restrictions do not prohibit this foreign
                    # turn-based untap (RULE 502.3); stun still replaces it.
                    and continuous.untaps_in_every_untap_step(self.state, obj)
                ):
                    self.rules.set_tapped(obj, False)
        #: How many of the active player's permanents actually untapped in this step — carried on the UNTAP event for
        #: "whenever you untap one or more permanents during your untap step" (The Millennium Calendar).
        untapped_count = 0
        # RULE 502.3: the permanents untap simultaneously, so "doesn't untap for as long as ~ remains tapped" (Kill
        # Switch) is judged on the board as the step began, before any sibling has untapped.
        held_tapped = {
            o.instance_id for o in self.state.permanents_controlled_by(active.id)
            if continuous.has_no_untap_static(self.state, o)
        }
        for obj in self.state.permanents_controlled_by(active.id):
            if skip_whole_step or self.rules.should_skip_step(
                active, "untap_permanents"
            ) or obj.instance_id in held_tapped:
                continue
            # RULE 702.19b: exert's one-time consequence — consumed and
            # cleared here, not a standing static like `has_no_untap_static`
            # above, so it only ever blocks the *next* untap step.
            capped_out = obj.skip_next_untap or (selected_untaps is not None and obj.tapped and obj.instance_id not in selected_untaps)
            obj.skip_next_untap = False
            for i, cap in enumerate(untap_caps):
                if capped_out:
                    break
                if continuous.matches_untap_cap_filter(obj, cap) and cap_counts[i] >= cap["count"]:
                    capped_out = True
            if not capped_out:
                # RULE 502.3-adjacent: "This artifact doesn't untap during
                # your untap step." (Basalt Monolith/Grim Monolith/Mana
                # Vault) — a separate "{N}: Untap this artifact." activated
                # ability (or Mana Vault's upkeep trigger) is unaffected,
                # it's a different code path (an ordinary `untap` effect).
                # `self.rules.set_tapped` (MEC-43 round 4E, Mesmeric Orb),
                # not the plain model-level `obj.untap()`, so a genuine
                # untap-step transition fires `EventType.UNTAPPED` exactly
                # like any other untap route — RULE 603.2's "whenever a
                # permanent becomes untapped" fires during the untap step
                # too (confirmed by Mesmeric Orb's own real-card ruling).
                was_tapped = obj.tapped
                self.rules.set_tapped(obj, False)
                untapped_count += int(was_tapped and not obj.tapped)
                for i, cap in enumerate(untap_caps):
                    if was_tapped and not obj.tapped and continuous.matches_untap_cap_filter(obj, cap):
                        cap_counts[i] += 1
            # RULE 606.3: a new loyalty ability may be activated this turn.
            obj.loyalty_activations_this_turn = 0
            # RULE 500.4-adjacent: a `GraveyardCastPermissionEffect`'s "once
            # during each of your turns" restriction (Lurrus-shaped) resets
            # the same way.
            obj.graveyard_casts_this_turn = 0
            obj.top_library_uses_this_turn = 0
            obj.graveyard_cast_types_this_turn = set()
            # ENG-27: "if you haven't added mana with this ability this
            # turn" (Carpet of Flowers) resets the same way too.
            obj.added_mana_with_ability_this_turn = False
            # RULE 605.1a mana ability "… and only once each turn." (Vivi
            # Ornitier) resets the same way, per ability index.
            obj.mana_abilities_activated_this_turn = set()
            # RULE 702.19a: a new turn means "hasn't been exerted this
            # turn" is true again.
            obj.exerted_this_turn = False
            # MEC-29/RULE 702.122c: "crewed by ~ this turn" resets the same
            # way — a new turn means no creature has crewed this permanent
            # yet.
            obj.crewed_by_ids = []
            obj.crewed_by_incarnations = {}
            obj.crewed_by_visits = set()
            obj.crewed_by_subtypes = set()
            obj.crewed_turn = None
        # PAR-28 / RULE 702.142a (Boast): "attacked this turn" resets for
        # every permanent, not just the active player's — attacks only ever
        # happen on the active player's turn (RULE 508), so by any untap step
        # every creature's flag is stale. Same for RULE 702.179d's
        # once-per-turn speed-increase limiter, per player.
        for obj in self.state.permanents():
            obj.encore_defender_id = None
            obj.attacked_this_turn = False
            obj.times_attacked_this_turn = 0
        for pl in self.state.players:
            pl.speed_increased_this_turn = False
        self.state.fire_event(GameEvent(EventType.UNTAP, player_id=active.id, permanents_untapped=untapped_count))
        # RULE 732.2: "as the second part of the untap step", check whether
        # day/night should flip based on last turn's spell count.
        self.rules.apply_day_night_turn_check()
    def _skip_first_draw_step(self):
        # RULE 103.8a/c: only the starting player of a two-player game skips.
        return (self.state.internal_turn.number == 1 and len(self.state.players) == 2
                and self.state.skip_first_draw and not self.state.first_turn_draw_step_skipped)

    def _step_draw(self) -> None:
        if self._skip_first_draw_step():
            return
        if self.state.turn_based_draws is None:
            if self.state.turn_draw_pending_triggers is None:
                self.state.turn_draw_pending_triggers = self.rules.pending_triggers
            self.state.priority_player_index = None
            self.state.priority_passed.clear()
            self.recompute_continuous_effects()
            self.state.turn_based_draws = {
                "players": [self.state.active_player.id] + continuous.opponent_draw_step_players(self.state),
                "index": 0,
            }
        self._resume_turn_based_draws()

    def _resume_turn_based_draws(self):
        # RULE 504.1 / Teferi MID ruling: active player first, no priority
        # between instructions. Each distinct static contributes one draw.
        if self.state.pending_choice:
            return
        self.rules._finish_pending_dredge_return()
        sequence = self.state.turn_based_draws
        if sequence is None:
            return
        while sequence["index"] < len(sequence["players"]):
            player_id = sequence["players"][sequence["index"]]
            sequence["index"] += 1
            sequence["current_player_id"] = player_id
            player = self.state.player_by_id(player_id)
            if player is None or player.has_lost:
                continue
            self.rules.draw(player, 1)
            if self.state.pending_choice:
                return
            self.rules._finish_pending_dredge_return()
        self.state.turn_based_draws = None
        pending = self.state.pending_turn_step
        self.state.pending_turn_step = None
        if pending is not None:
            self._finish_step_window(pending["phase"], pending["step"], pending["gives_priority"])
        else:
            self.state.turn_draw_pending_triggers = None

    def _step_main1(self) -> None:
        # RULE 715.3c: as a player's precombat main phase begins, they put a
        # lore counter on each Saga they control with one or more chapter
        # abilities — a turn-based action, not a trigger off the draw step
        # (which is where this lived before it was fixed to match the CR).
        self.rules.advance_sagas(self.state.active_player)
        # RULE 904.7: "at the beginning of the archenemy's precombat main
        # phase, before the active player gets priority, that player sets the
        # top card of their scheme deck in motion" — a turn-based action like
        # the Saga counter above, not a triggered ability, so it belongs here
        # rather than in the trigger machinery. Silent in every non-Archenemy
        # game: nobody has a scheme deck.
        active = self.state.active_player
        if self.state.archenemy_id == active.id and active.scheme_deck:
            self.rules.set_scheme_in_motion(active)
    def _step_combat_damage(self) -> None:
        """Assign and deal combat damage (RULE 510), honouring combat keywords.

        First/double strike split this into two damage steps (RULE 702.7e /
        702.4b): when any combatant has either, first-strike damage is dealt
        and state-based actions checked — so a first-striker can kill a blocker
        before it strikes back — then the regular step runs, where double
        strikers deal a second time and ordinary creatures deal their only
        damage. Within a step: protection prevents damage from a source of the
        named quality (RULE 702.16c), deathtouch makes any damage lethal
        (702.2b), trample spills the excess over lethal onto the defender
        (702.19), and lifelink gains its controller that much life (702.15b).
        Damage in a step is gathered first, then applied together so it is
        simultaneous (marked, then one SBA pass — RULE 704.5g).
        """
        if self.state.first_strike_step_combatants is None and self._combat_has_first_strikers():
            # Step-less callers (a direct `_step_combat_damage()` with no
            # scheduled first-strike step) still get both damage steps.
            self._step_first_strike_damage()
            if self.state.combat_damage_division is not None:
                # MEC-186: the regular step follows once the first-strike divisions are dealt.
                self.state.combat_damage_division["then_regular"] = True
                return
        if self._deal_combat_damage_step(first_strike_step=False):
            return
        self.rules.check_state_based_actions()

    def _step_first_strike_damage(self) -> None:
        """RULE 510.4: the first combat damage step, in which only creatures
        with first strike or double strike deal combat damage. SBAs follow
        (RULE 510.3a); the step window then places triggers and gives APNAP
        priority before the regular step runs."""
        # Recorded before anything is dealt, as exact (instance, zone visit)
        # pairs, so the follow-up (RULE 510.4: a creature that gains first
        # strike afterwards must not deal damage again) can tell who took part.
        self.state.first_strike_step_combatants = [
            (c.instance_id, c.zone_incarnation)
            for c in self._combat_creatures()
            if self._deals_in_step(c, first_strike_step=True)
        ]
        if self._deal_combat_damage_step(first_strike_step=True):
            return
        self.rules.check_state_based_actions()
    def _step_end_combat(self) -> None:
        # RULE 511.1: "at end of combat" triggers fire as the step begins and RULE 511.2 gives players priority
        # with combat intact: attacking/blocking status and "until end of combat" effects still apply. Removal
        # from combat (RULE 511.3) waits for the transition out of the step (`_finish_end_combat`). The flag
        # lives on `GameState` so a clone/undo snapshot taken inside the window still owes the cleanup.
        self.state.end_combat_cleanup_pending = True

    def _finish_end_combat(self) -> None:
        """RULE 511.3: as the end of combat step ends, every creature is removed from combat and RULE 611's
        combat-scoped continuous effects ("gains flying until end of combat") end with it — strictly earlier
        than the cleanup step every ``temp_*`` grant waits for (`game/durations.py`)."""
        if not self.state.end_combat_cleanup_pending:
            return
        self.state.end_combat_cleanup_pending = False
        self._record_last_combat()  # before the assignments go: "didn't attack during your last combat"
        self._clear_combat()
        if durations.sweep(self.state, "end_of_combat"):
            self.recompute_continuous_effects()

    def _step_cleanup(self) -> None:
        active = self.state.active_player
        # RULE 514.1: discard down to maximum hand size — unless a standing
        # "no maximum hand size" static (RULE 402.2, `continuous.
        # has_no_maximum_hand_size`) exempts this player. `hand_size_
        # modifier_for` (MEC-43, Jin-Gitaxias, Core Augur's own "each
        # opponent's maximum hand size is reduced by seven") is the numeric
        # sibling of that boolean exemption, applied to the flat
        # `MAX_HAND_SIZE` before the excess comparison.
        if not continuous.has_no_maximum_hand_size(self.state, active):
            # MEC-129: a winning "your maximum hand size is N" replaces the
            # seven; relative modifiers then apply on top of it.
            base_max = continuous.set_maximum_hand_size(self.state, active)
            if base_max is None:
                base_max = MAX_HAND_SIZE
            effective_max = max(0, base_max + continuous.hand_size_modifier_for(self.state, active))
            excess = len(active.hand) - effective_max
            if excess > 0:
                self.rules.discard_choice(active, excess)
                if self.state.pending_choice:
                    self.state.cleanup_discard_pending = True
                    return
        self.state.cleanup_discard_pending = False
        # RULE 514.2: remove marked damage and end "until end of turn" effects
        # (pump P/T bonuses, temporary keyword grants, and a "becomes a copy
        # of target creature until end of turn" activation — Cursed Mirror).
        from .. import copy_mechanics

        ended_effects = False
        for obj in self.state.permanents():
            obj.damage_marked = 0
            for replacement in obj.replacement_effects:
                if getattr(replacement, "suppressed", False):  # MEC-130 "loses <ability> until end of turn"
                    replacement.suppressed = False
            if (obj.temp_power or obj.temp_toughness or obj.temp_keywords
                    or obj.temp_removed_keywords
                    or obj.temp_parametric_keywords):
                obj.temp_power = 0
                obj.temp_toughness = 0
                obj.temp_keywords.clear()
                obj.temp_removed_keywords.clear()  # MEC-105, layer-6 removal
                obj.temp_parametric_keywords.clear()  # ENG-31
                obj.temp_effects.clear()
                ended_effects = True
            if obj.temp_unblockable:
                obj.temp_unblockable = False
                ended_effects = True
            if obj.temp_pt_switch_count:
                obj.temp_pt_switch_count = 0
                ended_effects = True
            if obj.temp_cant_block:
                obj.temp_cant_block = False
                ended_effects = True
            if obj.temp_cant_be_regenerated:
                obj.temp_cant_be_regenerated = False
                ended_effects = True
            if obj.temp_deny_regen_to_damaged:
                obj.temp_deny_regen_to_damaged = False
                ended_effects = True
            if obj.cant_be_sacrificed_this_turn:
                obj.cant_be_sacrificed_this_turn = False  # Call for Aid rider
                ended_effects = True
            if obj.temp_combat_restrictions:
                obj.temp_combat_restrictions.clear()
                ended_effects = True
            if obj.temp_protections:
                obj.temp_protections.clear()
                ended_effects = True
            if obj.temp_cant_be_target_of_opponents:
                obj.temp_cant_be_target_of_opponents = False  # PAR-324, RULE 514.2: "this turn" ends
                ended_effects = True
            if obj.temp_cant_be_target_of_spell_colors:
                obj.temp_cant_be_target_of_spell_colors.clear()  # BUG-77, RULE 514.2: Autumn's Veil's "this turn" ends
                ended_effects = True
            if obj.temp_granted_activated_abilities:
                obj.temp_granted_activated_abilities.clear()
                ended_effects = True
            if obj._copy_until_eot_base is not None:
                copy_mechanics.restore_face(obj, obj._copy_until_eot_base)
                obj._copy_until_eot_base = None
                ended_effects = True
            # RULE 108.4-adjacent "gain control ... until end of turn"
            # (Zealous Conscripts/Coercive Recruiter, `GainControlUntilEnd
            # OfTurnEffect`) — hand control back to the original controller
            # at the next cleanup, regardless of whose turn it is (matching
            # "until end of turn", not "until your next turn").
            original_eot = obj.control_change_until_eot
            ended_control = end_control_effects(obj, lambda record: record["duration"] == "end_of_turn"
                or (record["duration"] == "end_of_your_next_turn" and durations.owners_next_turn_has_ended(
                    self.state, record["window"]["player_id"], record["window"]["turn"])))
            if not ended_control:
                # Compatibility for manually constructed duration windows.
                if original_eot is not None:
                    obj.controller_id = original_eot
                    obj.control_change_until_eot = None
                    ended_control = True
                window = obj.control_change_until_owner_turn
                if window is not None and durations.owners_next_turn_has_ended(
                    self.state, window["player_id"], window["turn"],
                ):
                    obj.controller_id = window["revert_to"]
                    obj.control_change_until_owner_turn = None
                    ended_control = True
            if ended_control:
                ended_effects = True
                if self.state.player_by_id(obj.controller_id).has_lost:
                    self.rules.exile(obj)  # RULE 800.4c
            # RULE 514.2: turn-scoped assignment restrictions expire in cleanup.
            obj.temp_assign_no_combat_damage = False
            if getattr(obj, "temp_prevent_combat_damage_dealt", False):
                obj.temp_prevent_combat_damage_dealt = False
            # RULE 701.16a: an unused regeneration shield lasts only "that
            # turn" — sweep it here rather than only on consumption
            # (`RulesEngine.regenerate`'s own removal handles the used case).
            if any(getattr(e, "regeneration_shield", False) for e in obj.replacement_effects):
                obj.replacement_effects = [
                    e for e in obj.replacement_effects if not getattr(e, "regeneration_shield", False)
                ]
            # RULE 514.2 analogue for a permanent-targeted damage-prevention
            # shield (`RulesEngine.prevent_damage_to_target`, PAR-15) — the
            # object-scoped sibling of the `player.player_effects` sweep
            # below, since "prevent the next N damage ... to any number of
            # targets" can allot a share to a creature, not just a player.
            if any(getattr(e, "damage_prevention_shield", False) for e in obj.replacement_effects):
                obj.replacement_effects = [
                    e for e in obj.replacement_effects if not getattr(e, "damage_prevention_shield", False)
                ]
        # RULE 514.2 again, for the RULE 611 floating statics: "until end of
        # turn" ends here too, in the same window as every ``temp_*`` field
        # above — the difference is only *where* the effect was stored, not
        # when it lapses (`game/durations.py`).
        if durations.sweep(self.state, "cleanup"):
            ended_effects = True
        # "You can't attack that player this turn." (Call for Aid) — RULE
        # 514.2, a state-level "this turn" bar rather than a per-object one.
        self.state.players_cant_attack_this_turn.clear()
        self.state.no_attack_pairs_this_turn.clear()
        self.state.pile_combat_limits_this_turn.clear()
        self.state.pile_formation_resolutions_this_turn.clear()
        self.state.pile_blocks_this_turn = False
        self.state.block_choosers_this_turn.clear()
        self.state.no_attack_planeswalker_subtypes_this_turn.clear()
        if ended_effects:
            self.recompute_continuous_effects()  # re-derive P/T sans the pumps
        # RULE 514.2 analogue: an unused (or partially-spent) turn-scoped
        # damage-prevention shield (RULE 615, Riot Control/Thought Lash —
        # `RulesEngine.prevent_damage_to_player`) also lasts only "this
        # turn" — sweep it here rather than only on full consumption,
        # mirroring the regeneration-shield sweep above but on
        # `Player.player_effects` instead of a permanent's own.
        for player in self.state.players:
            player.player_effects = [effect for effect in player.player_effects
                                     if not (getattr(effect, "player_hexproof", False)
                                             and getattr(effect, "until_next_turn_of", None) is None)
                                     and not getattr(effect, "hexproof_ignored", False)
                                     # RULE 514.2: a turn-stamped life lock ("until end of turn") ends; Teferi's has none.
                                     and not (getattr(effect, "player_life_locked", False)
                                              and getattr(effect, "expires_turn", None) is not None)]
            if any(getattr(e, "damage_prevention_shield", False) for e in player.player_effects):
                player.player_effects = [
                    e for e in player.player_effects
                    if not getattr(e, "damage_prevention_shield", False)
                    or getattr(e, "until_next_turn_of", None) is not None
                ]
            # Same "this turn" expiry (RULE 119.3/611.2a), for
            # `RulesEngine.prevent_life_gain_this_turn`'s (Roiling Vortex)
            # own player-effect shield.
            if any(getattr(e, "life_gain_prevention_shield", False) for e in player.player_effects):
                player.player_effects = [
                    e for e in player.player_effects
                    if not getattr(e, "life_gain_prevention_shield", False)
                    or getattr(e, "lasts_rest_of_game", False)  # RULE 611.2c: "for the rest of the game"
                ]
            # Same "this turn" expiry again (RULE 616, MEC-30), for
            # `RulesEngine.grant_damage_multiplier_this_turn`'s (Insult //
            # Injury/Isengard Unleashed) own player-effect grant — a
            # dedicated flag rather than `damage_prevention_shield`, since
            # this isn't a prevention effect and must stay untouched by
            # `damage_prevention_disabled`'s filter below.
            if any(getattr(e, "damage_multiplier_grant", False) for e in player.player_effects):
                player.player_effects = [
                    e for e in player.player_effects
                    if not getattr(e, "damage_multiplier_grant", False)
                ]
            # RULE 104.3a (Angel's Grace, MEC-43 round 4E): a turn-scoped
            # "you can't lose" grant lapses here too — same "this turn"
            # window as every other player-effect marker above.
            if any(getattr(e, "win_condition_grant", False) for e in player.player_effects):
                player.player_effects = [
                    e for e in player.player_effects
                    if not getattr(e, "win_condition_grant", False)
                ]
            # RULE 104.3a's damage-floor half (Angel's Grace) — same
            # "this turn" expiry.
            if any(getattr(e, "damage_life_floor_grant", False) for e in player.player_effects):
                player.player_effects = [
                    e for e in player.player_effects
                    if not getattr(e, "damage_life_floor_grant", False)
                ]
        # RULE 615 (MEC-30): "Damage can't be prevented this turn." also
        # lapses here, the same window every other "this turn" flag clears.
        self.state.damage_prevention_disabled = False
        # "… you cast this turn cost {N} less" ends with the turn too.
        self.state.turn_cost_reductions = []
        self.state.tapped_to_pay_this_turn = {}  # "tapped this turn to pay for its abilities" lapses with the turn
        # MEC-46 (RULE 701.38f): "You choose how each player votes this
        # turn." (Illusion of Choice) lapses on the same RULE 514.2 window.
        self.state.forced_vote_controller_id = None
        # RULE 702.94: defensive cleanup for an interrupted cast window;
        # ordinary Miracle offers close with their resolving trigger.
        if self.state.miracle_armed_ids:
            for pl in self.state.players:
                for o in pl.hand:
                    o.miracle_armed = False
                    if getattr(o, "miracle_granted", False):
                        # A granted Miracle (Aminatou) lasts only for the draw window it was armed in.
                        o.miracle, o.miracle_granted, o.alt_cast_cost = False, False, None
            self.state.miracle_armed_ids.clear()
        self._clear_combat()
        # RULE 601.3b analogue: a temporary "play until end of your next
        # turn" permission (Light Up the Stage-shaped impulsive draw) lapses
        # at *its own holder's* next-turn cleanup — not simply the very next
        # cleanup in turn order, which (RULE 500.1: every player's turn
        # increments internal_turn.number) is usually an opponent's turn, cutting the
        # window a full turn short and to the wrong player's clock in
        # anything but a 1-player game. A same-turn-only entry (Ragavan,
        # Nimble Pilferer/Mnemonic Betrayal's own shorter printed window,
        # `temp_play_permission_same_turn_only`) has no such holder-turn
        # wait: it never survives past the very first cleanup after it was
        # granted, whoever's turn that is.
        same_turn_only = self.state.temp_play_permission_same_turn_only

        standing = self.state.temp_play_permission_standing

        def _permission_still_active(instance_id: int, granted_turn: int) -> bool:
            visit = self.state.temp_play_permission_visits.get(instance_id)
            if visit is not None:
                obj = self.state.find_object(instance_id)
                if obj is None or obj.zone_incarnation != visit:
                    return False
            if instance_id in same_turn_only:
                return False
            if instance_id in standing:
                return True  # "…until you exile another card with ~" (Furious Rise): revoked by the next exile, not by time
            holder_id = self.state.temp_play_permission_player.get(instance_id)
            # RULE 611.2: shared "end of your next turn" clock (`game/durations.py`).
            return not durations.owners_next_turn_has_ended(self.state, holder_id, granted_turn)

        lapsed = [iid for iid, turn in self.state.temp_play_permissions.items()
                  if not _permission_still_active(iid, turn)]
        for iid in lapsed:
            # RULE 614.1 / 400.7: a window's "if that spell would be put into a graveyard, exile it instead" rider
            # (PAR-325) belongs to that window; an uncast card that is still in exile carries none past it.
            lapsed_obj = self.state.find_object(iid)
            if lapsed_obj is not None and lapsed_obj.zone == Zone.EXILE:
                lapsed_obj.exile_after_free_cast = False
        self.state.temp_play_permissions = {
            iid: turn for iid, turn in self.state.temp_play_permissions.items()
            if _permission_still_active(iid, turn)
        }
        self.state.temp_play_permission_same_turn_only &= set(self.state.temp_play_permissions)
        self.state.temp_play_permission_standing &= set(self.state.temp_play_permissions)
        self.state.temp_play_adventure_only &= set(self.state.temp_play_permissions)
        self.state.temp_play_spells_only &= set(self.state.temp_play_permissions)
        self.state.temp_play_permission_filters = {
            iid: filt for iid, filt in self.state.temp_play_permission_filters.items()
            if iid in self.state.temp_play_permissions}
        self.state.temp_play_permission_visits = {
            iid: visit for iid, visit in self.state.temp_play_permission_visits.items()
            if iid in self.state.temp_play_permissions}
        self.state.temp_play_permission_source = {
            iid: name for iid, name in self.state.temp_play_permission_source.items()
            if iid in self.state.temp_play_permissions
        }
        self.state.temp_play_permission_player = {
            iid: pid for iid, pid in self.state.temp_play_permission_player.items()
            if iid in self.state.temp_play_permissions
        }
        self.state.mana_wildcard_permission = {
            iid: kind for iid, kind in self.state.mana_wildcard_permission.items()
            # A standing exile permission (Arvinox: "…spend mana as though it were mana of any color") outlives the turn.
            if iid in self.state.temp_play_permissions or iid in self.state.exile_cast_condition
        }
        self.state.life_payment_permission &= set(self.state.temp_play_permissions)
        self.state.free_cast_instance_ids = {
            iid for iid in self.state.free_cast_instance_ids
            if iid in self.state.temp_play_permissions
        }
        self.state.free_cast_type_pools = []  # Aminatou's Augury: "until end of turn"
        self.state.free_cast_ignore_timing_instance_ids = {
            iid for iid in self.state.free_cast_ignore_timing_instance_ids
            if iid in self.state.temp_play_permissions
        }
        # RULE 514.2: MEC-24's targeted "gains flashback until end of turn"
        # grant is a flat per-turn expiry (unlike `temp_play_permissions`'
        # own "until your next turn" survival above) — cleared unconditionally.
        self.state.next_spell_flash_grants.clear()
        self.state.next_spell_cascade_grants.clear()
        self.state.next_undaunted_grants.clear()
        if self.state.temp_flashback_grants:
            self.state.temp_flashback_grants = {}
        # A free-cast flag granted alongside a graveyard permission (The Ur-Sphinx) expires with it.
        self.state.free_cast_instance_ids.difference_update(self.state.temp_graveyard_cast_permissions)
        self.state.free_cast_permission_visits = {
            iid: visit for iid, visit in self.state.free_cast_permission_visits.items()
            if iid in self.state.free_cast_instance_ids
        }
        self.state.temp_graveyard_pool_permissions.clear()
        self.state.temp_graveyard_cast_permissions.clear()
        self.state.temp_graveyard_cast_permission_visits.clear()
        self.state.temp_graveyard_cast_permission_groups.clear()
        self.state.cast_lock_instance_ids.clear()
        self.state.no_more_spells_this_turn.clear()
    def resolve_until_stable(self) -> None:
        """Resolve triggers + the stack until empty, stable, or blocked.

        Models an all-players-pass priority window with no responses: put
        fired triggers on the stack, resolve the top, repeat; check SBAs
        throughout (RULE 704.3). Stops early if a resolving effect needs a
        player choice (`state.pending_choice`, e.g. a library search) — the
        session surfaces it and resumes via `resolve_pending_choice`. When
        that choice is answered, any effects the same resolution still owed
        (`state.deferred_effects`) finish before the stack moves on — see
        `RulesEngine.resume_deferred_effects`.
        """
        for _ in range(_MAX_RESOLUTIONS):
            if self.state.pending_choice:
                return  # await a player decision before resolving further
            if self.state.turn_based_draws is not None:
                self._resume_turn_based_draws()
                return
            if self.state.combat_damage_division is not None:
                self._resume_combat_damage_division()  # MEC-186: every division answered: deal the step (RULE 510.2)
                if self.state.combat_damage_division is not None or self.state.pending_choice:
                    return
            self.rules._finish_pending_dredge_return()
            if self.state.pending_turn_step is not None:
                pending = self.state.pending_turn_step
                self.state.pending_turn_step = None
                self._finish_step_window(pending["phase"], pending["step"], pending["gives_priority"])
                return
            if self.rules.resume_deferred_effects():
                # RULE 608.2: a resolution that stopped mid-list on an
                # interactive choice finishes here, *before* anything else
                # on the stack — its remaining effects are still part of
                # that same, still-resolving object.
                continue
            self.rules.check_state_based_actions()
            if self.state.game_over or self.state.pending_choice or self.state.player_loss_batch:
                return
            self.rules.put_triggers_on_stack()
            if self.state.pending_choice:
                # `put_triggers_on_stack` itself just opened one (RULE
                # 603.3c's own target/mode/"you may" choice for a trigger
                # it's still placing) — stop *now*, before falling into the
                # stack-resolution branch below. Otherwise a still-unresolved
                # spell already sitting on the stack (Nether Void-shaped:
                # "whenever a player casts a spell, counter it unless…",
                # where the counter trigger's own target is that same spell)
                # would resolve for real while the player is still supposed
                # to be choosing the trigger's target — the triggered
                # ability that's *supposed* to counter it hasn't even been
                # placed above it yet.
                return
            if self.state.stack:
                self.rules.resolve_top_of_stack()
                continue
            if not self.rules.pending_triggers:
                return
        raise RuntimeError("stack failed to stabilize (possible effect loop)")
    def pass_priority(self, player: Optional[Player] = None) -> bool:
        """Pass priority once: resolve the top of the stack (RULE 117/608).

        Called with no ``player`` (solo/goldfish): "everyone passes"
        collapses to resolving the top object immediately, as before —
        every existing caller keeps working unchanged.

        Called *with* a ``player`` (interactive multiplayer, RULE 117.3-4):
        only resolves once every living player has passed in succession.
        Raises `ValueError` if ``player`` doesn't currently hold priority;
        otherwise records the pass and, if players remain who haven't passed
        yet, hands priority to the next one (APNAP) and returns ``False``
        without resolving anything — the real mechanic that lets a
        non-active player respond (cast an instant, activate an ability)
        before the stack moves. Returns whether anything resolved.
        """
        self.rules.check_state_based_actions()
        if self.state.game_over or self.state.pending_choice:
            return False

        if player is not None:
            holder = self.state.priority_player
            if holder is not None and player is not holder:
                raise ValueError(f"{player.id} does not have priority")
            self.state.priority_passed.add(player.id)
            living_ids = {p.id for p in self.state.living_players()}
            if not living_ids <= self.state.priority_passed:
                self._advance_priority()
                return False

        self.rules.put_triggers_on_stack()
        if self.state.stack:
            self.rules.resolve_top_of_stack()
            self.rules.check_state_based_actions()
            if self.state.pending_choice or self.state.player_loss_batch:
                return True  # RULE 117.5: replacement instructions finish first.
            if self.state.game_over:
                # What just resolved ended the game outright (Vraska, Golgari
                # Queen's "that player loses the game" emblem, Door to
                # Nothingness, a lethal SBA sweep, …) — unlike every other
                # branch here, there is no "next window" to hand priority
                # into. `resolve_until_stable` already re-checks this on every
                # loop iteration for the same reason; this single-call sibling
                # needs the same guard so a caller that keeps prompting for
                # passes (e.g. `pass_for_absent_players`) sees `game_over`
                # rather than a still-live-looking priority player.
                return True
            # RULE 117.5: before any player can receive priority again,
            # state-based actions are performed and triggered abilities are
            # put on the stack. Without this second call, a trigger fired by
            # what just resolved (e.g. Sigarda's Aid's "whenever an
            # Equipment you control enters…") sits in `rules.pending_triggers`
            # with an empty `state.stack` and no `pending_choice` — nothing
            # in the view hints that anything is owed, so it's only placed
            # (and its own target choice opened) on some later, unrelated
            # `pass_priority` call, if ever. `resolve_until_stable` already
            # loops for exactly this reason; a single `pass_priority` call
            # must still finish this part of the cycle before returning.
            self.rules.put_triggers_on_stack()
            # RULE 117.3b: after anything resolves, priority resets to the
            # active player and everyone gets a fresh chance to act.
            self.give_priority(self.state.active_player)
            return True
        self.state.priority_passed.clear()
        return False
    def give_priority(self, player: Player) -> None:
        """Grant ``player`` priority and clear who has passed (RULE 117.3b).

        Called at the start of each priority window (a new step, or after
        something resolves) and whenever a player takes a real action —
        acting implicitly reclaims priority and invalidates any prior passes
        since the game state just changed (RULE 117.3c).
        """
        self.state.priority_player_index = self.state.players.index(player)
        self.state.priority_passed.clear()
    def _advance_priority(self) -> None:
        """Move priority to the next living player in turn order (APNAP)."""
        start = self.state.priority_player_index
        if start is None:
            start = self.state.active_player_index
        count = len(self.state.players)
        for step in range(1, count + 1):
            index = (start + step) % count
            if not self.state.players[index].has_lost:
                self.state.priority_player_index = index
                return
    def resolve_pending_choice(self, answer: Any) -> None:
        """Answer the registered continuation, resuming instructions or
        preserving the response window of a completed announcement."""
        choice_kind = (self.state.pending_choice or {}).get("kind", "")
        placing_trigger = choice_kind.startswith("trigger_") or choice_kind == "order_triggers"
        cast_payment = choice_kind in CAST_PAYMENT_CHOICE_KINDS
        immediate_play = self.state.resolution_play_waiting
        cleanup_discard = self.state.cleanup_discard_pending
        # MEC-118: an opponent's pick completes the announcement of a spell or ability that is already on the stack, so
        # (like a cast payment) it stays there for responses; only a solo-played trigger settles straight away.
        opponent_pick = choice_kind in OPPONENT_CHOICE_KINDS
        leaves_on_stack = (self.state.pending_choice or {}).get("category") != "triggered_ability"
        pending = self.state.pending_choice
        self.rules.resolve_choice(answer)
        if self._resume_paused_announcement(choice_kind, pending):
            return
        # MEC-186: a combat damage division deals its step once the last division is answered.
        if self.state.turn_based_draws is not None or self.state.combat_damage_division is not None:
            return self.resolve_until_stable()
        if choice_kind == 'untap_cap_selection':
            return self._resume_untap_cap_selection()
        if opponent_pick and (self.state.pending_choice or self.interactive_priority or leaves_on_stack):
            return
        if self.interactive_priority and choice_kind == "miracle_reveal":
            return self._finish_miracle_reveal_instructions()
        if self.interactive_priority and placing_trigger:
            return  # RULE 117.5 / 603.3: finish announcement, then allow responses.
        if cast_payment:
            self._resume_cast_payment(choice_kind)
            return  # Like an ordinary cast, this leaves its spell on the stack.
        if immediate_play:
            self._finish_resolution_play()
            return
        if cleanup_discard and not self.state.pending_choice and self._resume_cleanup_discard():
            return
        if self.interactive_priority and self.state.priority_player is not None:
            return self._finish_resolution_interactive()
        self.resolve_until_stable()

    def _resume_cleanup_discard(self) -> bool:
        self._step_cleanup()
        if self.state.current_step != "cleanup":
            return False
        self._finish_step_window(self.state.current_phase, "cleanup", False)
        return True

    def _resume_paused_announcement(self, kind, pending) -> bool:
        """Finish an announcement through its ordinary action entry point."""
        if kind == "assist_select" or (kind == "amount_payment" and self.state.pending_assist is not None):
            from ..assist import commit

            commit(self)
            return True
        if kind in {"craft_materials", "harmonize_payment"}:
            return True
        if kind == "combat_payment":
            from ..combat_payments import resume_declaration
            resume_declaration(self, pending)
            return True
        if kind == "physical_property_measurement" and self.state.pending_physical_cast is not None:
            from ..physical_properties import resume_cast
            resume_cast(self)
            return True
        return False

    def _finish_resolution_interactive(self) -> None:
        """Finish the object whose resolution just paused on a choice, nothing more.

        RULE 117.3b: once it has resolved, the active player receives priority
        and every pass so far is void. Objects still on the stack wait for the
        table to pass again (RULE 608.1), and a pass recorded before the choice
        must not let the step end without the active player ever acting.
        """
        while not self.state.pending_choice and self.rules.resume_deferred_effects():
            pass
        self.rules.check_state_based_actions()
        if self.state.game_over or self.state.pending_choice or self.state.player_loss_batch:
            return
        self.rules.put_triggers_on_stack()
        if self.state.pending_choice or self.state.game_over:
            return
        self.give_priority(self.state.active_player)
    def _finish_miracle_reveal_instructions(self) -> None:
        """Finish the drawing instruction, retaining Miracle's response window."""
        while not self.state.pending_choice and self.rules.resume_deferred_effects():
            pass

    def _resume_untap_cap_selection(self) -> None:
        """RULE 502.4: finish untapping without granting priority before upkeep."""
        if not self.state.pending_choice:
            self._step_untap()
    def set_skip_untap(self, player: Player, obj: GameObject, value: bool) -> None:
        """Toggle RULE 502.1's "you may choose not to untap ~ during your
        untap step" permission on ``obj`` (Rubinia Soulsinger/Hivis of the
        Scale/The Pandorica-shaped).

        The engine has no mid-untap-step pause to ask fresh every turn (the
        rest of `_step_untap` runs straight through), so this is a standing
        toggle the controller flips any time rather than a per-turn prompt —
        it stays sticky (`GameObject.skip_untap`) until changed again, and
        `continuous.has_no_untap_static` only honours it while ``obj``
        actually carries the underlying `"no_untap_optional"` grant.
        """
        if obj.controller_id != player.id:
            raise ValueError(f"{player.id} doesn't control {obj.name}")
        if not continuous.has_optional_no_untap_permission(self.state, obj):
            raise ValueError(f"{obj.name} has no 'you may choose not to untap' permission")
        obj.skip_untap = value
