"""Server-held game sessions: goldfish (with rewind/restart), replay, multiplayer.

Reference: docs/requirements/02_MVP_USECASES_REVISED.md UC3 (Goldfisch) / UC4
(Multiplayer), docs/implementation-state/Done_Backend.md "Game Engine".

A `GameSession` wraps a `GameEngine` and adds what a *test-your-deck*
session needs on top of the pure rules engine:

* **Restart** — reset to the exact opening state at any time (UC3).
* **Rewind** — undo the last move(s). Implemented as a stack of full
  `GameState.clone()` snapshots taken before each action, so undo is
  exact (it restores real game state, not a replay that could diverge)
  and works for any action including auto-played turns.

Actions arrive as plain dicts in the same shape `GameEngine.legal_actions`
reports, so the UI can round-trip "here are your options → I pick this
one" without a translation layer.

Every action carries an **actor** (``apply_action(action, actor_id=...)``):
solo modes leave it implicit (the active player), multiplayer always names
it, and the engine itself does the rules validation either way — its
timing checks are already written against an explicit ``player`` argument
(`GameEngine.can_cast`'s RULE 601.3a active-player gate, `declare_blockers`'
"the attacking player does not declare blockers"), so a non-active player
naturally gets exactly the instant-speed/blocking subset and nothing more.

`view(perspective=...)` renders the session from one player's seat: hidden
zones belonging to *other* players are redacted server-side (RULE 400.2 —
a hand is a hidden zone; the client never receives what it may not see),
and `legal_actions` is computed for that seat rather than for whoever is
active.

`GameSessionManager` holds sessions in memory keyed by id (single
process, not persisted).
"""

from __future__ import annotations

from ..game.phases import FIRST_STRIKE_DAMAGE_STEP
from ..game.physical_properties import choice_decider as _physical_choice_decider

import json
import time
import uuid
from typing import Any, Callable, Optional

from mtg_analyzer import config
from mtg_analyzer.i18n import LocalizedError
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.decks.formats import get_format
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.game.game_state import GameState
from mtg_analyzer.models.mana.mana_cost import ManaCost
from mtg_analyzer.models.game.player import Player
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.game import card_registry, continuous, mana_potential, rooms
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.continuations import SELECTION_CHOICE_KINDS
from mtg_analyzer.game.rules.opponent_target_mixin import OPPONENT_CHOICE_KINDS
from mtg_analyzer.game.top_library import may_look_at_top_of_library
from mtg_analyzer.services import replay
from mtg_analyzer.parser.oracle.normalize import display_named_literals
from mtg_analyzer.services.table_feed import TableFeed

#: How many undo snapshots to retain (older moves drop off the bottom).
MAX_HISTORY = 100

#: Safety cap on the "advance to next decision" skip loop so a board with
#: genuinely nothing to decide for many turns (e.g. mana screw) can't hang
#: the request; generous relative to ~11 steps/turn.
_MAX_DECISION_ADVANCE_STEPS = 200

#: Safety cap on `_place_pending_triggers`' SBA/place loop — generous
#: relative to how many *rounds* of cascading triggers (an SBA death
#: spawning another SBA death, etc.) a single action could realistically
#: chain in one go; `resolve_until_stable`'s own `_MAX_RESOLUTIONS` (1000)
#: bounds a much bigger loop (it also resolves each stack item), so a
#: smaller cap here is deliberate, not copied wholesale.
_MAX_PENDING_TRIGGER_ROUNDS = 100

GOLDFISH = "goldfish"
MULTIPLAYER = "multiplayer"
REPLAY = "replay"

#: Mulligan rules a table can agree on before the game starts (RULE 103.4).
#: ``london`` is the current tournament rule — redraw a full hand, then put
#: one card per mulligan taken on the bottom when you keep. ``next7`` is a
#: casual "free mulligan" variant popular for playtesting: same redraw
#: (shuffle the hand back, draw a fresh 7), but keeping it never bottoms any
#: cards, however many mulligans were taken — there is no size penalty, only
#: a fresh random 7. ``vancouver`` is the rule London replaced: each mulligan
#: redraws *one card fewer* (6, then 5, …) instead of a full 7 with bottoming,
#: and once every seat has kept, each player who mulliganed scries 1 — in turn
#: order, one at a time, since the state holds exactly one `pending_choice`
#: (`GameSession._start_vancouver_scries`). ``none`` skips the whole procedure
#: (the opening hand is the hand), which is what a quick test game between two
#: people usually wants.
MULLIGAN_STYLES = ("london", "next7", "vancouver", "none")

#: VIS-12: the one-shot priority yields a seat can arm. ``turn`` = "Pass this
#: turn", on an opponent's turn (pass every window until that turn ends);
#: ``end_step`` = "Skip to end step", on the seat's own turn (pass until the
#: end step, then hold priority there). ``clear`` disarms.
YIELD_MODES = ("turn", "end_step", "clear")

#: VIS-12: the steps a seat can ask to be stopped at (RULE 117.3 — every step
#: that gives priority except untap/cleanup, which give nobody any). A seat's
#: stops are kept separately for its own turn and for everyone else's.
STOP_STEPS = (
    "upkeep", "draw", "main1", "begin_combat", "declare_attackers",
    "declare_blockers", "combat_damage", "end_combat", "main2", "end",
)

#: Steps a seat cannot un-stop on its *own* turn: both main phases are where
#: land plays, casts and ability activations happen, so a seat that skipped
#: them could never act on its own turn at all.
ALWAYS_STOP_OWN_TURN = ("main1", "main2")


class GameActionError(Exception):
    """An action was illegal or malformed for the current game state."""


class GameRefusal(GameActionError, LocalizedError):
    """A player-facing refusal of an action: stable `code` + params, localized at the API boundary (VIS-24).

    Still a `GameActionError` (what the routes catch); `error_from` keeps its code. Engine text raised
    from `game/` stays a plain passthrough (`action_rejected`)."""

    def __init__(self, code: str, **params: Any) -> None:
        LocalizedError.__init__(self, code, **params)


class GameRuleRefusal(GameRefusal, ValueError):
    """A `GameRefusal` raised where the session used a `ValueError`: `apply_action` rolls the failed
    attempt back for these (a plain `GameRefusal` leaves the live engine untouched, as before)."""


class _BlindSideboardCastError(ValueError):
    """A private cast rejection requiring the ordinary atomic rollback path."""


class MultiplayerNotImplementedError(Exception):
    """Retained for the legacy ``POST /api/game/multiplayer`` stub route.

    Multiplayer itself is implemented now (`GameSessionManager.
    create_multiplayer`, driven by `services/lobby.py` and
    `api/multiplayer.py`); the old bare "start a multiplayer game with no
    lobby behind it" entry point stays a 501 because a session needs seats
    — decks, names, an agreed mulligan style — that only the lobby has.
    """


#: One shared filler card for the goldfish dummy's deck/hand. Its identity
#: never matters (the UI shows the dummy's hand face-down); it exists only so
#: discard/mill/forced-draw effects aimed at the goldfish have material to
#: move. A `Card` is an immutable definition safely shared across instances.
_DUMMY_FILLER = Card(id="goldfish-filler", name="Goldfisch-Karte", type_line="Card")

#: Cards in the passive opponent's library — generous so forced draws don't
#: deck it out during a normal test game (it never draws on its own turn).
_DUMMY_LIBRARY_SIZE = 60


def _build_dummy_player(starting_life: int, starting_hand: int, player_id: str = "goldfish") -> Player:
    """A passive "goldfish" opponent (UC3): a valid target for combat and for
    damage/discard/draw effects, with life and stats tracked, but one that
    never takes a turn or an action of its own."""
    name = "Goldfisch" if player_id == "goldfish" else f"Goldfisch {player_id.rsplit('-', 1)[-1]}"
    dummy = Player(id=player_id, name=name, life=starting_life, is_dummy=True)
    for _ in range(_DUMMY_LIBRARY_SIZE):
        dummy.library.append(GameObject(_DUMMY_FILLER, owner_id=player_id, zone=Zone.LIBRARY))
    dummy.draw(starting_hand)  # a hand to discard from; hidden in the UI
    return dummy


#: The name of a seat whose player is not logged in. The account name is the only player name
#: (VIS-21: no free-text display name), so an anonymous visitor needs a neutral label; the
#: literal is the user-chosen string and is also the frontend's fallback (`settings.js`).
FALLBACK_PLAYER_NAME = "Player"


def build_goldfish_engine(
    library: list[Card],
    commanders: Optional[list[Card]] = None,
    player_name: str = FALLBACK_PLAYER_NAME,
    starting_life: int = 40,
    starting_hand: int = 7,
    with_dummy: bool = False,
    game_format: Optional[str] = None,
    dummy_starting_life: Optional[int] = None,
    dummy_count: int = 1,
    sideboard: Optional[list[Card]] = None,
) -> GameEngine:
    """Build a goldfish `GameEngine` and deal an opening hand (UC3).

    The 99 non-commander cards become the library (as given — the caller
    shuffles first if they want randomness, so tests stay deterministic);
    commanders start in the command zone (RULE 903.6) and can be cast
    from there (`GameEngine.can_cast`); commander tax (RULE 903.8) isn't
    modeled yet.

    With ``with_dummy`` a passive "Goldfisch" opponent is added (see
    `_build_dummy_player`) so attacks and discard/draw/damage effects have a
    target and all players' stats are tracked; the turn loop skips dummy turns.
    ``dummy_count`` selects one to three independent passive opponents.
    Off by default so the low-level builder stays a pure solo engine for
    tests that assert single-player behavior; `GameSessionManager.create_goldfish`
    turns it on for real games.

    ``dummy_starting_life`` overrides the dummy's own life total
    independently of the real player's ``starting_life`` — defaults to
    ``starting_life`` (the historical behaviour: same life on both sides).
    `services/dynamic_analysis.py`'s ANA-4 harness is the one caller that
    sets this to something much higher: that module cares about a deck's
    turn-by-turn mana/land development, not whether it can race a 40-life
    opponent, and a `GreedyBot` attacking every turn otherwise kills the
    dummy in a handful of turns for any reasonably aggressive deck — ending
    *that* match's data collection right there. Averaged across many
    matches, that's a survivorship-bias artifact, not noise: the matches
    that keep contributing to a later turn's mean are disproportionately
    the ones that *didn't* develop quickly, systematically dragging metrics
    like "lands drawn" down turn over turn even though every single match's
    own count only ever goes up.

    ``game_format`` (PLR-13, `models/game_format.py`) picks a RULE 8/9
    format instead of the bare life/hand numbers above, and sets up its
    RULE 9 variants (`GameEngine._setup_variants`) — the human is the
    Archenemy (there's nobody else to be it) and gets the Vanguard avatar
    when one applies. Applied *before* the opening hand is drawn, since a
    Vanguard avatar's hand-size modifier has to be settled first.
    """
    fmt = get_format(game_format) if game_format else None
    if fmt is not None:
        starting_life, starting_hand = fmt.starting_life, fmt.starting_hand
    player = Player(id="p1", name=player_name, life=starting_life)
    for card in library:
        obj = GameObject(card, owner_id="p1", zone=Zone.LIBRARY)
        bind_from_catalogue(obj)  # bind-on-load: card text → live abilities
        player.library.append(obj)
    for card in commanders or []:
        obj = GameObject(card, owner_id="p1", zone=Zone.COMMAND, is_commander=True)
        bind_from_catalogue(obj)
        player.add_to_zone(obj, Zone.COMMAND)

    from ..game.sideboard import load_sideboard
    load_sideboard(player, sideboard, commanders, game_format)
    players = [player]
    if with_dummy:
        dummy_life = dummy_starting_life if dummy_starting_life is not None else starting_life
        if not 1 <= dummy_count <= 3:
            raise ValueError("dummy_count must be between 1 and 3")
        for index in range(dummy_count):
            dummy_id = "goldfish" if index == 0 else f"goldfish-{index + 1}"
            players.append(_build_dummy_player(dummy_life, starting_hand, dummy_id))

    state = GameState(players=players)
    engine = GameEngine(state)
    if fmt is not None:
        state.format_name = fmt.name
        engine._setup_variants(fmt, archenemy_id=None)
    player.draw(max(0, starting_hand + player.hand_size_modifier))
    engine.start()
    return engine


def build_multiplayer_engine(
    seats: list[dict[str, Any]],
    starting_life: int = 40,
    starting_hand: int = 7,
    game_format: Optional[str] = None,
    archenemy_id: Optional[str] = None,
) -> GameEngine:
    """Build an N-real-player `GameEngine` and deal every opening hand (UC4).

    Each seat is ``{"player_id", "name", "library": [Card], "commanders":
    [Card]}`` — the same per-player material `build_goldfish_engine` builds
    for its single human, once per seat and with no passive dummy: every
    player here takes real turns (`GameState.next_active_index` rotates
    through them) and every one of them gets an opening hand.

    Seat order is turn order; the first seat is the starting player (RULE
    103.2 — who goes first is decided in the lobby, by seat order, rather
    than by a die roll the server would have to arbitrate).

    ``game_format``/``archenemy_id`` (PLR-13) mirror `GameEngine.new_game`:
    a named format overrides the bare life/hand numbers and puts its RULE 9
    variant state in place (`GameEngine._setup_variants`) — Planechase's
    shared planar deck, the archenemy's scheme deck (``archenemy_id``
    names which seat, defaulting to the first/host seat), a Vanguard avatar
    per seat. Applied before hands are drawn, same reason as the goldfish
    builder above.
    """
    fmt = get_format(game_format) if game_format else None
    if fmt is not None:
        starting_life, starting_hand = fmt.starting_life, fmt.starting_hand
    players: list[Player] = []
    for seat in seats:
        player = Player(id=str(seat["player_id"]), name=str(seat.get("name") or seat["player_id"]),
                        life=starting_life)
        for card in seat.get("library") or []:
            obj = GameObject(card, owner_id=player.id, zone=Zone.LIBRARY)
            bind_from_catalogue(obj)  # bind-on-load: card text → live abilities
            player.library.append(obj)
        for card in seat.get("commanders") or []:
            obj = GameObject(card, owner_id=player.id, zone=Zone.COMMAND, is_commander=True)
            bind_from_catalogue(obj)
            player.add_to_zone(obj, Zone.COMMAND)
        from ..game.sideboard import load_sideboard
        load_sideboard(player, seat.get("sideboard"), seat.get("commanders"), game_format)
        players.append(player)

    state = GameState(players=players)
    engine = GameEngine(state)
    if fmt is not None:
        state.format_name = fmt.name
        engine._setup_variants(fmt, archenemy_id)
    for player in players:
        player.draw(max(0, starting_hand + player.hand_size_modifier))
    engine.start()
    return engine


#: PLR-3: the `GameObject.to_dict()` fields that reveal a face-down-in-
#: exile card's real identity/characteristics — reset to an "unknown card"
#: placeholder for every viewer but its owner. `face_down` (RULE 708.2,
#: morph/disguise/manifest/cloak) needs no such list: its `self.card` is
#: already swapped to the synthetic blank face, so `to_dict()` never had
#: the real identity to leak in the first place. A face-down-in-exile card
#: (RULE 701.20a, Beseech the Mirror-shaped) is different — the object
#: still holds its true `Card`, since its own *owner* must be able to cast
#: it later — so the wire payload has to be scrubbed here instead.
_FACE_DOWN_IN_EXILE_HIDDEN_FIELDS: dict[str, Any] = {
    "card_id": None,
    "name": "",
    "names": [],
    "mana_value": None,
    "mana_cost": "",
    "oracle_text": "",
    "type_line": "",
    "has_back_face": False,
    "is_creature": False,
    "is_land": False,
    "is_artifact": False,
    "is_enchantment": False,
    "is_planeswalker": False,
    "is_battle": False,
    "is_saga": False,
    "is_token": False,
    "power": None,
    "toughness": None,
    "base_power": None,
    "base_toughness": None,
    "room_doors": None,
    "loyalty": None,
    "defense": None,
    "saga_final_chapter": None,
    "adventure_castable": False,
    "prepared_copy": False,
}


def _redact_face_down_exile(state_dict: dict[str, Any], perspective: Optional[str]) -> None:
    """RULE 406.3: hide face-down exile identities from unauthorized seats.

    Hideaway and explicit viewer lists define permissions, including an empty
    list for Flamewar. Legacy owner-visible exile paths keep their default.
    """
    for player in state_dict.get("players", []):
        for obj in player.get("exile", []):
            if obj.get("face_down_in_exile"):
                allowed = (set(obj.get("face_down_exile_viewers") or [])
                           if (obj.get("hideaway_source_id") is not None
                               or obj.get("face_down_exile_viewers_explicit")) else {player.get("id")})
                if perspective is None or perspective not in allowed:
                    obj.update(_FACE_DOWN_IN_EXILE_HIDDEN_FIELDS)


def _resolution_visible_hand_ids(state, perspective: Optional[str]) -> set[int]:
    """RULE 701.20 / 400.7: reveal only the original hand's exact visits."""
    choice = state.pending_choice or {}
    if not choice.get("hand_visibility"):
        return set()
    if choice["hand_visibility"] != "public" and perspective != _physical_choice_decider(state, choice):
        return set()
    visits = choice.get("visible_hand_visits") or {}
    return {obj.instance_id for player in state.players for obj in player.hand
            if visits.get(str(obj.instance_id)) == obj.zone_incarnation}


def _resolution_visible_library_ids(state, perspective: Optional[str]) -> set[int]:
    """RULE 701.20e: only the looker, or everyone for a reveal, sees this pool."""
    pending = state.pending_choice or {}
    frame = pending.get("inspection") or {}
    if not frame or pending.get("mode") == "look_gate":
        # RULE 701.20: nothing has been looked at while "you may look" is still a yes/no.
        return set()
    visible = (frame.get("previous_selector", {}).get("zone_visits", [])
               if frame.get("reveal") or perspective == _physical_choice_decider(state, pending)
               else frame.get("public_visits", []))
    visits = dict(visible)
    return {obj.instance_id for player in state.players for obj in player.library
            if visits.get(obj.instance_id) == obj.zone_incarnation}


def _redact_hidden_zones(
    state_dict: dict[str, Any],
    perspective: Optional[str],
    top_library_visible: Optional[dict[str, bool]] = None,
    also_visible_hand_ids: Optional[set[str]] = None,
    choice_decider_id: Optional[str] = None,
    resolution_visible_hand_ids: Optional[set[int]] = None,
    resolution_visible_library_ids: Optional[set[int]] = None,
) -> None:
    """Strip every player's hidden zones from a serialized state, in place.

    RULE 400.2: the library and the hand are hidden zones. ``perspective``
    is the one seat exempted — its own hand stays, and so does its own
    top-of-library card when something lets it look (RULE 601.3b-adjacent,
    `game/top_library.py`). ``None`` exempts nobody, which is what a
    spectator gets.

    Redaction happens here rather than in the client because the client is
    not trustworthy: an opponent's hand must never be *sent*, not merely
    left unrendered. ``library_count``/``hand_count`` are untouched, so the
    board can still draw the right number of face-down cards.

    Also redacts a face-down card sitting in exile (RULE 701.20a) via
    `_redact_face_down_exile` — a *card's* characteristics rather than a
    whole zone, since the object itself (and the fact that something is
    exiled face down) stays visible, only its identity is hidden.
    """
    # MEC-51 (RULE 724.2): the controller of a player's turn/combat may look
    # at that player's hand for the window (needed to actually make their
    # decisions). Modelled as an extra hand-reveal here; the finer
    # 724.3-724.9 hidden-info edges are an accepted simplification.
    reveal_hands = set(also_visible_hand_ids or ())
    known_ids = {card['instance_id'] for card in state_dict.get('known_cards', [])}

    for player in state_dict.get("players", []):
        # RULE 724.4: turn control reveals in-game information only.
        if perspective != player.get("id"):
            player["sideboard"] = []
        own = perspective is not None and (
            player.get("id") == perspective or player.get("id") in reveal_hands
        )
        if not own and player.get("id") not in reveal_hands:
            opening_revealed = {obj["instance_id"] for obj in state_dict.get("opening_hand_revealed", [])}
            player["hand"] = [obj for obj in player["hand"] if obj.get("miracle_revealed")
                              or obj.get("instance_id") in opening_revealed
                              or obj.get("instance_id") in known_ids
                              or obj.get("instance_id") in (resolution_visible_hand_ids or set())]
        # A library is hidden even from its owner (they don't know their own
        # draw order); retain only explicit public knowledge or a scoped look permission.
        top_visible = own and (top_library_visible or {}).get(player.get("id"))
        visible_top = player["library"][-1:] if top_visible and player["library"] else []
        player["library"] = [obj for obj in player["library"] if obj in visible_top
                             or obj.get("instance_id") in known_ids
                             or obj.get("instance_id") in (resolution_visible_library_ids or set())]

    _redact_face_down_exile(state_dict, perspective)

    # A pending choice is answered by exactly one player; nobody else may
    # see its options (they can name cards in a hidden zone). Everyone else
    # gets a passive "waiting on X" marker instead — see `view`.
    pending = state_dict.get("pending_choice")
    # MEC-51: the choice is answered by its *decider* — normally the player
    # it names, but the controller of that player's turn/combat while a
    # window is active (`GameState.decider_for`, resolved by the caller).
    decider = choice_decider_id or (pending.get("player_id") if pending else None)
    if pending and (pending.get("group_hand_entry") is not None or
                    (pending.get("battlefield_batch") or {}).get("hand_entry") is not None):
        # RULE 101.4a: earlier players' selections are private until entry.
        pending = state_dict["pending_choice"] = {key: value for key, value in pending.items()
            if key not in {"group_hand_entry", "hand_entry_visits", "battlefield_batch"}}
    if pending and decider != perspective:
        state_dict["pending_choice"] = None
        state_dict["waiting_on_choice"] = {
            "player_id": pending.get("player_id"),
            "decider_id": decider,
            "kind": pending.get("kind"),
            "prompt": pending.get("prompt") or pending.get("description") or "",
        }


def _annotate_castable(state_dict: dict[str, Any], engine: GameEngine, player_ids: set[str]) -> None:
    """Stamp a ``castable`` flag (`game/mana_potential.py`'s
    `is_castable_via_potential`) onto every hand-card dict belonging to a
    player in ``player_ids`` — a display-only annotation for the
    frontend's castable-highlight border, computed only for seats whose
    hand this view isn't already redacting (RULE 400.2 — see `view`'s own
    call site), so a Spirit-Guide-shaped hand card never leaks another
    player's affordability through this either.

    Deliberately doesn't touch `legal_actions`' own `cast_spell` offer
    gate (`can_cast` against the *real* pool) — see `game/mana_potential.
    py`'s module docstring for why this stays a separate, additive signal.
    """
    hand_by_player_id = {p.id: p.hand for p in engine.state.players}
    for player_dict in state_dict.get("players", []):
        pid = player_dict.get("id")
        if pid not in player_ids:
            continue
        player = engine.state.player_by_id(pid)
        for obj, obj_dict in zip(hand_by_player_id.get(pid, []), player_dict.get("hand", [])):
            if obj.card.is_land:
                obj_dict["castable"] = False
                continue
            cost = engine.effective_cast_cost(player, obj)
            obj_dict["castable"] = mana_potential.is_castable_via_potential(engine, player, cost)


class GameSession:
    """A running game with undo history and restart."""

    def __init__(
        self,
        engine: GameEngine,
        mode: str = GOLDFISH,
        session_id: Optional[str] = None,
        starting_hand: int = 7,
        require_setup: bool = False,
        mulligan_style: str = "london",
        takebacks_per_player: int = 0,
        spell_timer_seconds: Optional[float] = None,
        keep_history: bool = True,
    ) -> None:
        self.id = session_id or str(uuid.uuid4())
        self.mode = mode
        self.engine = engine
        #: Whether every applied action deep-copies the whole `GameState`
        #: into `_history` for `rewind`/`take_back` (ENG-39). On for every
        #: session a human can see, because both are undo features. Off for
        #: a *simulation* that only ever plays forward and reads metrics
        #: (`services/dynamic_analysis.run_one_match`), where the snapshots
        #: are pure waste — profiling one analysis run put **88% of its
        #: total time** in `_snapshot` → `GameState.clone` → `deepcopy`,
        #: which is what pushed `tests/services/test_dynamic_analysis.py`
        #: past `pytest.ini`'s 20s per-test timeout and aborted the whole
        #: suite run. `restart` still works (it holds its own single
        #: `_initial` clone); `can_rewind` is simply always False, the same
        #: answer it already gives once history is exhausted.
        self._keep_history = keep_history
        #: RULE-free, table-agreed convenience (UC4 Setup): each seat may
        #: unilaterally undo its own last move this many times over the
        #: whole game, no matter who currently holds priority — unlike
        #: `rewind`, which undoes *the* shared history by count and is a
        #: solo-practice tool (disabled in multiplayer: one player can't
        #: unilaterally rewind a shared game). `take_back` instead only
        #: ever undoes back through the *caller's own* last action,
        #: leaving anything an opponent did since then untouched — up to
        #: the moment they did it, which is the whole point of a limited
        #: budget rather than a free undo. Zero (goldfish/replay, and any
        #: multiplayer table configured with none) means the feature is
        #: simply never offered; nothing else in `GameSession` treats it
        #: as special.
        self.takebacks_remaining: dict[str, int] = (
            {p.id: max(0, takebacks_per_player) for p in engine.state.players if not p.is_dummy}
            if takebacks_per_player
            else {}
        )
        #: The board's per-priority auto-pass countdown, in seconds — the
        #: frontend arms a shrinking progress bar with it whenever this
        #: client holds priority and could act, and passes when it hits 0.
        #: `None` from the caller means "use the server default"; 0 turns
        #: the countdown off (manual passing only). Only consulted for
        #: `interactive_priority` sessions; harmless to carry otherwise.
        #: Floored at 0 here so a stray negative from a caller that doesn't
        #: clamp (solo — the lobby path already clamps its own input) can't
        #: produce a nonsense bar.
        self.spell_timer_seconds: float = max(
            0.0,
            float(spell_timer_seconds)
            if spell_timer_seconds is not None
            else config.MULTIPLAYER_SPELL_TIMER_SECONDS,
        )
        #: A card loader for Replay-mode `edit_add_object` (resolving a card
        #: name → `Card` on the fly). Set by `create_replay`; None otherwise.
        self._loader: Any = None
        #: Pristine opening state + step position, so restart is exact.
        self._initial: tuple[GameState, int] = (engine.state.clone(), engine.step_cursor)
        #: (label, pre-action snapshot, cursor, actor_id) stack; rewind pops
        #: the end. The step cursor lives on the engine, not the state, so
        #: it must travel with each snapshot or a mid-turn undo would jump
        #: turns. ``actor_id`` is ``None`` for the handful of callers that
        #: don't have (or need) one — `_apply_advance_to_decision`'s
        #: per-step snapshots — which simply can never be the target of a
        #: `take_back` (there is no actor to match).
        self._history: list[tuple[str, GameState, int, Optional[str]]] = []
        #: Human-readable labels of applied actions, for the UI.
        self.move_log: list[str] = []
        self.table_feed = TableFeed()
        #: PLR-6: opaque, non-committing UI scratch state — a not-yet-
        #: submitted targeting/block selection, mirrored here so a genuine
        #: reconnect (new tab, same player) can rebuild the modal instead of
        #: just losing it. Keyed by player id; never touches rules,
        #: `_history`, or `move_log` — it carries no game meaning, and is
        #: dropped as soon as that player's own real action supersedes it
        #: (`apply_action`/`concede`). See `set_ui_draft`.
        self._ui_drafts: dict[str, dict[str, Any]] = {}
        #: Purely cosmetic per-player banner colour (`services.lobby.
        #: normalize_banner_color`'s WUBRG-letters/`"c"` vocabulary), keyed
        #: by player id — the lobby-free counterpart of Multiplayer's
        #: `Seat.banner_color`. Empty for every session that has a real
        #: lobby (Multiplayer sources banners from there instead, through
        #: the frontend's `seatStatus` hook); `api/solo.py` populates it
        #: at start from each seat's deck colour identity, the same
        #: "fly the deck's own colours" default `_default_banner_from_deck`
        #: gives a Multiplayer seat. Injected into each player dict by
        #: `view()`/`observer_view()` rather than living on `Player` itself,
        #: keeping the engine model cosmetic-free.
        self._banner_colors: dict[str, str] = {}

        #: True for a Solo-vs-bots session (`api/solo.py`): MULTIPLAYER-mode
        #: engine, but no lobby table and so no seat check. Together with
        #: `mode` this decides which REST surface may address the session
        #: (BUG-38): lobby tables only through `api/multiplayer.py`, solo
        #: only through `api/solo.py`.
        self.solo: bool = False
        #: PLR-9b: `player_uuid` of the account that started this private Goldfisch/Solo/Replay
        #: session. Lobby-table sessions stay `None` (their access runs through seats, PLR-9c).
        #: `GameSessionManager.get_owned` is the only way the REST routes resolve an id, so a
        #: session id alone never bypasses deck scoping.
        self.owner: Optional[str] = None

        #: Whether a mulligan/keep-hand setup phase gates play (only real
        #: goldfish sessions from `GameSessionManager.create_goldfish` set
        #: this — tests that build a `GameSession` directly to exercise the
        #: turn loop keep the old no-setup behaviour unless they opt in).
        self._require_setup = require_setup
        self._starting_hand = starting_hand
        #: Which mulligan procedure the table agreed on (`MULLIGAN_STYLES`).
        self.mulligan_style = mulligan_style if mulligan_style in MULLIGAN_STYLES else "london"
        #: How many mulligans each player has taken (London mulligan: each
        #: one redraws 7, then keeping puts that many cards on the bottom).
        #: Per-player because in multiplayer every seat mulligans for itself,
        #: independently and in parallel (RULE 103.4 resolves them in turn
        #: order, but nothing about one player's decision depends on
        #: another's, so there is no reason to serialize them).
        self._mulligan_counts: dict[str, int] = {}
        #: Seats that still have to keep a hand before play starts. Empty
        #: means setup is done; goldfish/replay start it empty or with the
        #: single human in it.
        self._setup_pending: set[str] = (
            {p.id for p in engine.state.players if not p.is_dummy} if require_setup else set()
        )
        #: RULE 117: whether priority is genuinely passed around the table
        #: rather than auto-drained. Only a shared game needs it — there is
        #: nobody to pass to in a solo one. Kept on the session as well as
        #: the engine because `_restore` (rewind/restart) builds a *fresh*
        #: engine and has to re-arm it.
        self.interactive_priority = mode == MULTIPLAYER
        engine.interactive_priority = self.interactive_priority
        engine.state.interactive_roll_picks = True  # MEC-117: pending pick answered by a human or bot
        engine.state.interactive_combat_damage = True  # MEC-186: RULE 510.1c-d division asked of a human or bot
        #: Turn-1 draw option (UC3): True → the human draws on their first
        #: turn ("on the draw"); False (default) → they skip it, the standard
        #: on-the-play rule. Chosen in the setup screen; applied at keep-hand.
        self._draw_first = False
        #: Seats still owed their ``vancouver`` scry-1, in turn order. Only
        #: ever non-empty between the last `keep_hand` and the last scry being
        #: answered: the scries are queued rather than opened at once because
        #: `GameState` holds exactly one `pending_choice` at a time.
        self._pending_scries: list[str] = []
        #: Whether the first RULE 117 priority window is still owed because a
        #: setup-time choice (a Vancouver scry) was open when setup finished.
        self._priority_window_pending = False
        #: VIS-12: per-seat one-shot yields, ``{player_id: {"mode", "turn"}}``
        #: (``turn`` is `GameState.internal_turn.number` it was armed on, so a
        #: yield can never bleed into a later turn). Session state, not game
        #: state: a restore (take-back/rewind) drops them.
        self._yields: dict[str, dict[str, Any]] = {}
        #: VIS-12: per-seat standing stops, ``{player_id: {"own": [...],
        #: "opponent": [...]}}``. A seat with no entry is stopped everywhere
        #: (the pre-VIS-12 behaviour); see `_yield_wants_pass`.
        self._stops: dict[str, dict[str, list[str]]] = {}

    # -- Snapshot / restore --------------------------------------------

    def bug_report_context(self, action_count: int) -> dict:
        """Export diagnostic positions without mutating the live game or undo history."""
        from mtg_analyzer.services.replay import serialize_replay

        history = self._history[-action_count:]
        return {
            "mode": self.mode,
            "replay": serialize_replay(self.engine.state.clone()),
            "state": self.engine.state.clone().to_dict(),
            "step_cursor": self.engine.step_cursor,
            "interactive_priority": self.interactive_priority,
            "recent_actions": [
                {
                    "label": label, "actor_id": actor_id, "step_cursor": cursor,
                    "replay_before": serialize_replay(state.clone()),
                    "state_before": state.clone().to_dict(),
                }
                for label, state, cursor, actor_id in history
            ],
            "available_history_count": len(self._history),
            "recent_move_log": self.move_log[-action_count:],
        }

    def _snapshot(self, label: str, actor_id: Optional[str] = None) -> None:
        if not self._keep_history:
            return
        self._history.append((label, self.engine.state.clone(), self.engine.step_cursor, actor_id))
        if len(self._history) > MAX_HISTORY:
            self._history.pop(0)

    def _restore(self, state: GameState, cursor: int) -> None:
        # A fresh engine re-subscribes its rules to the restored state;
        # seek it back to where the turn was.
        self.engine = GameEngine(state.clone())
        self.engine.interactive_priority = self.interactive_priority
        self.engine.resume_at(cursor)
        # Opening-hand actions and revealed visits follow the restored
        # GameState. The older Vancouver scry queue is still session state;
        # drop its deferred flags as before (undoing keep_hand itself also
        # predates complete setup-state restoration).
        self._pending_scries.clear()
        self._priority_window_pending = False
        self._yields.clear()
        # Plans and repeat guards belong to the restored timeline.
        self._smart2_memory = {}

    @property
    def can_rewind(self) -> bool:
        return bool(self._history)

    @property
    def _pending_opening_hand(self) -> list[tuple[str, int, int]]:
        """RULE 103.6: the setup queue follows the cloned game position."""
        return self.engine.state.opening_hand_queue

    @_pending_opening_hand.setter
    def _pending_opening_hand(self, value: list[tuple[str, int, int]]) -> None:
        self.engine.state.opening_hand_queue = value

    @property
    def _setup_complete(self) -> bool:
        """Whether every seat has kept a hand and play can begin."""
        return not self._setup_pending

    def restart(self) -> dict[str, Any]:
        """Reset to the opening state (UC3: 'jederzeit neu starten')."""
        state, cursor = self._initial
        self._restore(state, cursor)
        self._history.clear()
        self.move_log.clear()
        self.table_feed.clear()
        self._mulligan_counts.clear()
        for context in getattr(self, '_ai_bot_context', {}).values():
            future = context.get('future')
            if future:
                future.cancel()
        self._ai_bot_context = {}
        self._bot_failure_context = {}
        self._smart_ability_uses = {}
        self._smart_ability_positions = {}
        self._setup_pending = (
            {p.id for p in self.engine.state.players if not p.is_dummy}
            if self._require_setup
            else set()
        )
        return self.view()

    def rewind(self, steps: int = 1) -> dict[str, Any]:
        """Undo the last ``steps`` moves. Undoing more than exist restarts."""
        if steps < 1:
            raise GameActionError("rewind steps must be >= 1")
        state: Optional[GameState] = None
        cursor = 0
        for _ in range(steps):
            if not self._history:
                return self.restart()
            _label, state, cursor, _actor_id = self._history.pop()
            if self.move_log:
                self.move_log.pop()
        assert state is not None
        self._restore(state, cursor)
        self.table_feed.trim_moves(len(self.move_log))
        return self.view()

    def take_back(self, player_id: str) -> dict[str, Any]:
        """``player_id`` undoes back through their own last move (UC4 Setup).

        Unlike `rewind` (a solo-practice, whole-history-by-count undo,
        disabled in multiplayer), this only ever looks for *this player's*
        most recent entry in the shared history and restores the state from
        just before it — same one-shared-timeline history as `rewind`, so
        anything anyone else did *after* that point is undone too, not just
        the caller's own move. That's the trade-off a single linear history
        implies, not a bug: a take-back is "put the game back to right
        before my mistake", and whatever happened next necessarily didn't
        happen in a timeline where the mistake didn't.

        Budget-gated by `takebacks_remaining` (0 for every solo mode, and
        for a multiplayer table configured with none) rather than by
        `interactive_priority`/whose turn it is — a misclick doesn't wait
        for a convenient moment, and undoing it can't need priority you no
        longer hold once you've noticed it.
        """
        if self.takebacks_remaining.get(player_id, 0) <= 0:
            raise GameRefusal("takeback_none_left", player_id=player_id)
        # Found by walking back from the most recent move; ``depth`` counts
        # how many entries (this one plus everything more recent) have to
        # go. `_history` drops its *oldest* entries once it passes
        # `MAX_HISTORY` (`_snapshot`), but `move_log` never does — so the
        # two can be different lengths, and slicing both from an absolute
        # front-based index would desync them. Counting from the tail with
        # ``depth`` and slicing with ``-depth:`` stays correct regardless,
        # since neither list ever loses entries from its *tail* except
        # here and in `rewind` (which pops one at a time for the same
        # reason).
        for depth, (_label, state, cursor, actor_id) in enumerate(reversed(self._history), start=1):
            if actor_id == player_id:
                del self._history[-depth:]
                del self.move_log[-depth:]
                self.table_feed.trim_moves(len(self.move_log))
                self._restore(state, cursor)
                self.takebacks_remaining[player_id] -= 1
                return self.view()
        raise GameRefusal("takeback_nothing")

    # -- Actions -------------------------------------------------------

    def apply_action(
        self, action: dict[str, Any], actor_id: Optional[str] = None
    ) -> dict[str, Any]:
        """Validate + apply one action, snapshotting first so it can be undone.

        ``actor_id`` names the player taking it; ``None`` (every solo mode)
        means the active player. The engine does the actual rules validation
        against that player — a non-active actor therefore gets exactly the
        instant-speed subset RULE 601.3a allows, plus blocking, and nothing
        else, without this layer having to enumerate what those are.

        Raises `GameActionError` for anything illegal, leaving the game
        untouched (the pre-action snapshot is restored on failure).
        """
        if not isinstance(action, dict) or "type" not in action:
            raise GameActionError("action must be a dict with a 'type'")
        actor = self._actor(actor_id)
        if action["type"] == "emote":
            # Table conversation is independent of priority and choices,
            # and must not consume undo/history or invalidate a UI draft.
            try:
                self.table_feed.emote(actor, action.get("emote"), self.engine.state.turn_nr)
            except ValueError as exc:
                raise GameActionError(str(exc)) from exc
            return self.view()
        if action["type"] == "set_stops":
            # A standing preference, like an emote: legal at any time, from
            # any seat, and not a game action (no undo entry, no log line).
            self._set_stops(actor, action)
            self._auto_pass_followups()
            return self.view()
        # "Next decision" is a fast-forward, but it must remain a sequence of
        # ordinary steps — each a real, separately snapshotted/logged
        # `advance_step` firing its own events — so the game evolves exactly
        # as clicking "Next step" would, and undo/replay stay deterministic
        # even with the opponent present. It manages its own history entries.
        if action["type"] in ("advance_to_decision", "next_decision"):
            # MEC-51 (RULE 724): the controller of the active player's turn
            # may fast-forward it, exactly as the active player could.
            _acting = actor
            _driven = self.engine.state.driving_seat_for(actor.id)
            if _driven is not None:
                try:
                    _acting = self.engine.state.player_by_id(_driven)
                except KeyError:
                    pass
            if _acting is not self.engine.state.active_player:
                raise GameRefusal("advance_not_active")
            if self.interactive_priority:
                # RULE 117.4, same refusal `_dispatch` gives a plain
                # `advance_step` in a shared game (below) — a step doesn't
                # end because someone decided it should, so this fast-
                # forward can't be allowed to silently walk through steps
                # via `engine.advance_step()` either, bypassing every other
                # player's chance to respond. The frontend already hides
                # the "Nächste Entscheidung" button once priority is
                # interactive; this is the same not-just-client-side-hidden
                # guard `_dispatch` itself insists on for every other action.
                raise GameRefusal("advance_pass_instead")
            return self._apply_advance_to_decision()
        label = self._describe(action)
        if (action["type"] == "choose" and (self.engine.state.pending_choice or {}).get("kind") in {"look_hand", "miracle_reveal"}):
            label = "choose"  # The acknowledged card's identity is private (RULE 400.2).
        self._snapshot(label, actor.id)
        event_start = len(self.engine.state.event_log)
        try:
            self._dispatch(action, actor)
        except (ValueError, KeyError) as exc:
            # Roll back the failed attempt so state stays clean.
            _, snapshot, cursor, _actor_id = self._history.pop()
            self._restore(snapshot, cursor)
            if isinstance(exc, GameRefusal):
                raise
            raise GameActionError(str(exc)) from exc
        if self.interactive_priority:
            # RULE 117.5/603.3b (bug report, 2026-09-04: Sram, Senior
            # Edificer's own "whenever you cast an Aura, Equipment, or
            # Vehicle spell, draw a card" fired and even resolved, drawing
            # the card, but was never once visible on the stack) — a
            # trigger fired by this action has to actually reach the stack
            # before the response returns, not just eventually get swept up
            # the next time `pass_priority` happens to complete a round.
            # `pass_priority`'s own "everyone has passed" branch already
            # calls `put_triggers_on_stack` right before resolving, but the
            # much more common case — an action that fires a trigger while
            # its actor still holds priority afterward, same turn, nobody
            # having passed yet — had nothing placing it at all until then;
            # the trigger sat in `rules.pending_triggers` invisibly, then
            # got placed *and* immediately resolved together inside that
            # same later `pass_priority` call, so no response ever saw it
            # sitting on the stack. `_place_pending_triggers` only *places*
            # (RULE 117.5's other half, SBAs) — never resolves — so this
            # can never step on `pass_priority`'s own real priority-passing.
            self._place_pending_triggers()
        self.move_log.append(label)
        if self._keep_history:
            self.table_feed.announce_events(
                self.engine.state, self.engine.state.event_log[event_start:], len(self.move_log)
            )
        # A real, committed action always supersedes whatever in-progress UI
        # selection led to it (PLR-6) — drop it rather than let a stale
        # targeting/block draft resurface on a later reconnect.
        self._ui_drafts.pop(actor.id, None)
        return self.view()

    def _actor(self, actor_id: Optional[str]) -> Player:
        """The player an action is taken by — named, or the active player."""
        if actor_id is None:
            return self.engine.state.active_player
        try:
            return self.engine.state.player_by_id(str(actor_id))
        except KeyError as exc:
            raise GameActionError(f"no player with id {actor_id!r}") from exc

    def concede(self, player_id: str) -> dict[str, Any]:
        """RULE 104.3a: ``player_id`` leaves the game (the "Aufgeben" button).

        Legal at any time and from any seat — conceding doesn't use the
        stack and doesn't need priority — so unlike `apply_action` it is not
        routed through `_dispatch`'s timing gates. Snapshotted like any
        other move so a misclick is still rewindable in a friendly game —
        attributed to the conceding player themselves, so their own
        `take_back` budget (not anyone else's) is what can undo it.
        """
        player = self._actor(player_id)
        self._snapshot(f"concede: {player.name}", player.id)
        loss_in_progress = self.engine.state.player_loss_batch is not None
        pending_before = self.engine.state.pending_choice
        self.engine.rules.concede(player)
        choice_canceled = pending_before is not None and self.engine.state.pending_choice is not pending_before
        if (loss_in_progress or choice_canceled) and not self.engine.state.game_over:
            # A concession can replace answering a rescue's pending choice.
            # Finish the surviving outer resolution just as answering would.
            self.engine.resolve_until_stable()
        # RULE 104.3a leaves the game *now*, so a seat that hadn't kept its
        # opening hand yet must stop blocking the rest of the table.
        self._setup_pending.discard(player.id)
        self.move_log.append(f"concede: {player.name}")
        self._ui_drafts.pop(player.id, None)
        return self.view()

    def set_ui_draft(self, player_id: Optional[str], draft: Optional[dict[str, Any]]) -> None:
        """PLR-6: store (or, ``draft=None``, clear) ``player_id``'s in-progress,
        not-yet-submitted UI selection (a mid-cast targeting sequence, a
        half-assembled block) so a reconnect can rebuild it instead of just
        losing it. Opaque and unvalidated — this is UI scratch data, not a
        game action, so it never touches rules, `_history`, or `move_log`.
        """
        player = self._actor(player_id)
        if draft is None:
            self._ui_drafts.pop(player.id, None)
            return
        if not isinstance(draft, dict):
            raise GameActionError("draft must be a JSON object")
        # A generous but real cap — this is untrusted client data held in
        # server memory for as long as the session lives.
        if len(json.dumps(draft)) > 20_000:
            raise GameActionError("draft too large")
        self._ui_drafts[player.id] = draft

    def _dispatch(self, action: dict[str, Any], actor: Optional[Player] = None) -> None:
        state = self.engine.state
        active = actor if actor is not None else state.active_player
        kind = action["type"]

        # MEC-51 (RULE 724): a player controlling another seat's turn/combat
        # acts *through* that seat — their action arrives as if the
        # controlled player took it. `driving_seat_for` only yields a seat
        # while a control window is genuinely active and `actor` is its
        # controller, so a client can't spoof it. `concede`/`take_back` stay
        # with the real seat (724.6); `choose`/`decline` route via
        # `decider_for` in their own gate below.
        if actor is not None and kind not in (
            "concede", "take_back", "choose", "decline",
        ) and not kind.startswith("edit_"):
            driven = state.driving_seat_for(actor.id)
            if driven is not None:
                try:
                    active = state.player_by_id(driven)
                except KeyError:
                    pass

        # Replay/puzzle board editing (mode == REPLAY): direct state
        # mutations that bypass rules validation, so an arbitrary — even
        # rules-illegal — position can be constructed. Allowed at any time.
        if kind.startswith("edit_"):
            self._edit_dispatch(action)
            # A card placed by hand didn't "arrive" in a graveyard (RULE 603.6c).
            self.engine.state.resync_graveyard_watch()
            return

        # Setup phase (UC3: mulligan before the game proper starts): only
        # `mulligan`/`keep_hand` are legal until every seat's opening hand is
        # kept. In multiplayer each seat runs its own copy of this in
        # parallel, so the gate is per-actor (`_setup_pending`) rather than
        # global — a player who has already kept can't mulligan again while
        # waiting for the others.
        # A decision that opened *during* setup — a Vancouver scry — is
        # answered the ordinary way below rather than being gated on the
        # mulligan phase it belongs to.
        if not self._setup_complete and not (
            state.pending_choice and kind in ("choose", "decline")
        ):
            if active.id not in self._setup_pending:
                raise GameRuleRefusal("mulligan_already_kept")
            if kind == "mulligan":
                if self.mulligan_style == "none":
                    raise GameRuleRefusal("mulligan_disabled")
                self._mulligan(active)
                return
            if kind == "keep_hand":
                self._keep_hand(
                    active,
                    action.get("bottom_instance_ids") or [],
                    draw_first=action.get("draw_first"),
                )
                return
            if kind == "set_draw_first":
                # Toggle the turn-1 draw option during setup so the checkbox
                # stays in sync without committing the hand.
                self._draw_first = bool(action.get("value"))
                return
            raise GameRuleRefusal("mulligan_finish_first")

        # While the engine is blocked on a choice (e.g. a library search),
        # only the choice may be answered.
        resolution_play = bool(state.pending_choice and state.pending_choice.get("kind") == "play_during_resolution"
                               and kind in ("cast_spell", "play_land"))
        if state.pending_choice and state.pending_choice.get("kind") == "play_during_resolution":
            owner_id = state.pending_choice["player_id"]
            if actor is not None and actor.id != state.decider_for(owner_id):
                raise GameRefusal("choice_not_resolution_answerer")
            if actor is None:
                active = state.player_by_id(owner_id)
        if resolution_play:
            owner_id = state.pending_choice["player_id"]
            if active.id != owner_id or (actor is not None and actor.id != state.decider_for(owner_id)):
                raise GameRefusal("choice_not_resolution_answerer")
        choice = state.pending_choice or {}
        payment_mana = (choice.get("kind") == "amount_payment" and choice.get("resource") == "mana"
                        and kind in self.engine.rules.AMOUNT_PAYMENT_MANA_ACTIONS)
        if payment_mana:
            owner_id = choice["player_id"]
            if actor is not None and actor.id != _physical_choice_decider(state, choice):
                raise ValueError("only the payer can activate mana abilities during this payment")
            active = state.player_by_id(owner_id)
        if choice and kind not in ("choose", "decline") and not (resolution_play or payment_mana):
            raise GameRefusal("choice_pending")

        # MEC-51 (RULE 724): a choice addressed to a player whose turn/combat
        # is being controlled is answered by the *controller*. Only enforced
        # when a control window is actually redirecting it (`decider` differs
        # from the named player), so ordinary multiplayer is untouched.
        if (
            state.pending_choice
            and kind in ("choose", "decline")
            and actor is not None
        ):
            pc_owner = state.pending_choice.get("player_id")
            if pc_owner is not None:
                decider = _physical_choice_decider(state, state.pending_choice)
                # MEC-118 (RULE 601.2c): an opponent's pick is theirs alone -- the spell's controller, who holds
                # priority, must not be able to answer it by posting the choice themselves.
                payment_choice = choice.get("kind") in {"amount_payment", "assist_select"} or any(
                    frame.get("kind") == self.engine.rules.DEFERRED_AMOUNT_PAYMENT
                    for frame in state.deferred_effects
                )
                if (payment_choice or state.pending_choice.get("kind") in OPPONENT_CHOICE_KINDS
                        or state.pending_choice.get("kind") in {"physical_property_measurement", "physical_environment_measurement",
                                                                     "physical_card_story", "landfill_land_type", "landfill_covered_report", "ask_player"}) and actor.id != decider:
                    raise GameRefusal("choice_not_your_pick", name=actor.name)
                if decider != pc_owner and actor.id != decider:
                    raise GameRuleRefusal("choice_controlled_by_other", name=actor.name)
                # RULE 117.1 / 608.2d (PAR-296): in a shared game a choice addressed to a player (the "unless it deals
                # damage to you" punisher's victim, an opponent's optional rider) is theirs alone to answer; the choice
                # list already offers it only to them, and posting it for them is refused here.
                if self.interactive_priority and actor.id != decider:
                    raise GameRefusal("choice_not_your_pick", name=actor.name)

        # RULE 117.1: with priority genuinely being passed around, only the
        # player holding it may take an action. `legal_actions` already
        # filters on this, but that's a *hint* to the UI — the rule has to
        # be enforced where actions actually arrive, or a client could
        # simply post one it was never offered. Exempt: RULE 509.1a's
        # declare-blockers (a turn-based action, taken by the defending
        # player while the attacker holds priority) and answering a pending
        # choice (nobody holds priority while the game is blocked on one).
        if (
            self.interactive_priority
            and not (resolution_play or payment_mana)
            and kind not in ("declare_blockers", "declare_block_piles", "choose", "decline", "set_yield")
            and state.priority_player is not None
            and active is not state.priority_player
        ):
            raise GameRuleRefusal("no_priority", name=active.name)

        if kind in ("declare_blockers", "declare_block_piles"):
            # MEC-182 (RULE 509.1): the declaration is submitted by whoever `block_declaration_chooser` names -- the
            # defending player normally, the attacking player under Odric / Brutal Hordechief / Invasion Plans -- and
            # by nobody else, so a defender cannot answer for a block they do not choose.
            declarer = self._block_declaring_defender(action, active)
            chooser = self.engine.block_declaration_chooser(declarer) if declarer is not None else None
            # Only an *overridden* declaration is gated here: without one, solo/replay sessions still let the active seat
            # declare for a defender it drives (no actor is threaded through), as before.
            if chooser is not None and chooser is not declarer and chooser is not active:
                raise GameRefusal("block_declaration_not_yours", name=active.name)

        if kind in ("advance_step", "advance", "next_step", "auto_turn"):
            # Moving the turn on belongs to whoever's turn it is (RULE 500.1
            # — the active player is the one who runs out of things to do
            # first). Solo modes pass no actor and are unaffected.
            if active is not state.active_player:
                raise GameRuleRefusal("advance_not_active")
            if self.interactive_priority:
                # RULE 117.4: a step doesn't end because someone decided it
                # should — it ends when *all* players pass in succession on
                # an empty stack. Passing is the only way forward here, and
                # `_pass_priority` ends the step itself once that happens.
                raise GameRuleRefusal("advance_pass_instead")

        handler = self._ACTION_HANDLERS.get(kind)
        if handler is None:
            raise GameActionError(f"unknown action type: {kind!r}")
        if kind not in ("pass_priority", "set_yield", "declare_blockers", "declare_block_piles"):
            # VIS-12: acting for real means the seat is deciding again, not
            # fast-forwarding — the same signal the board's countdown uses.
            self._yields.pop(active.id, None)
        try:
            outside_id = int(action.get("instance_id"))
        except (TypeError, ValueError):
            outside_id = None
        outside = (kind == "cast_spell" and actor is not None and actor.id != active.id
                   and any(obj.instance_id == outside_id for obj in active.sideboard))
        # RULE 701.68: the player's pick for a "Blight N" cost lives on the state only while this action pays it.
        blight_choice = action.get("blight_choice") if kind in ("cast_spell", "activate_ability") else None
        self.engine.state.blight_cost_choice = int(blight_choice) if blight_choice is not None else None
        try:
            if payment_mana:
                self.engine.rules._begin_amount_payment_mana_action()
            handler(self, action, active)
            if payment_mana:
                # Resume this payer without granting priority or resolving another object.
                while not state.pending_choice and self.engine.rules.resume_deferred_effects():
                    pass
        except (ValueError, KeyError, TypeError, GameActionError) as exc:
            if payment_mana:
                raise ValueError(str(exc)) from exc
            if outside:
                raise _BlindSideboardCastError("Sideboard casting announcement is not legal") from None
            raise
        finally:
            self.engine.state.blight_cost_choice = None

    def _dispatch_choose(self, action: dict[str, Any], active: Player) -> None:
        # A choice is answered by an option id ("cast"/"hand"/"decline" or
        # a card's instance id). `decline` is shorthand for the decline
        # option; a legacy `instance_id`-only payload still works.
        if "option_ids" in action:
            pending = self.engine.state.pending_choice or {}
            if (pending.get("kind") not in SELECTION_CHOICE_KINDS
                    or action.get("selection_id") != pending.get("selection_id")
                    or not isinstance(action["option_ids"], list)):
                raise GameRuleRefusal("choice_stale_selection")
            answer: Any = action["option_ids"]
        elif action["type"] == "decline":
            answer = "decline"
        else:
            answer = action.get("option_id")
            if answer is None:
                iid = action.get("instance_id")
                answer = int(iid) if iid is not None else None
        self.engine.resolve_pending_choice(answer)
        self._after_choice()

    def _dispatch_advance_step(self, action: dict[str, Any], active: Player) -> None:
        # Advance exactly one step — no auto-skip, no auto-wait. The
        # player visits every step (untap, upkeep, draw, both mains, each
        # combat step, …) one click at a time.
        self.engine.advance_step()

    def _dispatch_pass_priority(self, action: dict[str, Any], active: Player) -> None:
        # Pass priority once: resolve the top of the stack (RULE 117),
        # one object at a time so instants can be cast in response.
        if self.interactive_priority:
            self._pass_priority(active)
        else:
            self.engine.pass_priority()

    def _dispatch_set_yield(self, action: dict[str, Any], active: Player) -> None:
        """VIS-12: arm or disarm this seat's one-shot yield.

        ``turn`` ("Pass this turn") is for an *opponent's* turn: every window
        this seat holds until that turn ends is passed for it. ``end_step``
        ("Skip to end step") is for the seat's *own* turn: pass up to the end
        step, then hold priority there. Only in a shared game (a solo session
        has no priority windows to pass). Takes effect immediately:
        `_auto_pass_followups` passes the window held right now, and every one
        after it, until a reason to stop turns up (see `_yield_wants_pass`).
        """
        if not self.interactive_priority:
            raise GameRuleRefusal("yield_needs_shared_game")
        mode = action.get("mode")
        if mode not in YIELD_MODES:
            raise GameRuleRefusal("yield_unknown_mode", mode=str(mode))
        if mode == "clear":
            self._yields.pop(active.id, None)
            return
        state = self.engine.state
        own_turn = active is state.active_player
        if mode == "turn" and own_turn:
            raise GameRuleRefusal("yield_only_opponent_turn")
        if mode == "end_step" and not own_turn:
            raise GameRuleRefusal("yield_only_own_end_step")
        if mode == "end_step" and state.current_step == "end":
            raise GameRuleRefusal("yield_already_end_step")
        self._yields[active.id] = {"mode": mode, "turn": state.internal_turn.number}
        self._auto_pass_followups()

    def _dispatch_auto_turn(self, action: dict[str, Any], active: Player) -> None:
        self._auto_turn()

    def _dispatch_play_land(self, action: dict[str, Any], active: Player) -> None:
        face = action.get("face", "front")
        if self.engine.state.resolution_play_choice is not None:
            self.engine.play_resolution_card(active, self._object(action), face=face)
        else:
            self.engine.play_land(active, self._object(action), face=face)

    def _dispatch_set_skip_untap(self, action: dict[str, Any], active: Player) -> None:
        # RULE 502.1 "you may choose not to untap ~ during your untap
        # step" — a standing toggle (`GameEngine.set_skip_untap`), not a
        # per-turn prompt; see its docstring for why.
        self.engine.set_skip_untap(active, self._object(action), bool(action.get("value", True)))

    def _dispatch_tap_for_mana(self, action: dict[str, Any], active: Player) -> None:
        option_index = int(action.get("option_index", 0))
        ability_index = int(action.get("ability_index", 0))
        tap_choices = self._resolve_tap_choices(action.get("tap_choices"))
        color_split = self._resolve_color_split(action.get("color_split"))
        sacrifice_choice = self._resolve_sacrifice_choice(action.get("sacrifice_choice"))
        self.engine.tap_for_mana(
            active, self._object(action), option_index, ability_index, tap_choices,
            color_split=color_split, sacrifice_choice=sacrifice_choice,
            x=int(action.get("x", 0) or 0),
            cost_land=action.get('cost_land'),
            # BUG-108: the graveyard cards / Food that pay a collect-evidence or forage mana ability (Cryptex, Thornvault Forager).
            hand_card_choices=(None if action.get("graveyard_exile_choices") is None
                               else self._resolve_hand_card_choices(action["graveyard_exile_choices"])),
        )

    def _dispatch_activate_hand_mana(self, action: dict[str, Any], active: Player) -> None:
        # RULE 605.1a "Exile this card from your hand: Add …" (Elvish/
        # Simian Spirit Guide) — `tap_for_mana`'s hand-zone counterpart.
        option_index = int(action.get("option_index", 0))
        ability_index = int(action.get("ability_index", 0))
        color_split = self._resolve_color_split(action.get("color_split"))
        self.engine.activate_hand_mana_ability(
            active, self._object(action), option_index, ability_index,
            color_split=color_split,
        )

    @staticmethod
    def _announced_kicked(action: dict[str, Any]) -> Any:
        """RULE 702.33b/d (ENG-62): the announced ``kicked`` -- an int count (Kicker 0/1,
        Multikicker N; on a card with two kicker costs, the first N costs) or a list of kicker-cost
        indices naming exactly which of two costs are paid (`game/kicker_costs.py`)."""
        raw = action.get("kicked", 0)
        if isinstance(raw, (list, tuple)):
            return tuple(int(i) for i in raw)
        return int(raw or 0)

    def _dispatch_auto_tap_for(self, action: dict[str, Any], active: Player) -> None:
        # "Mana-Potenzial" auto-tap (`game/mana_potential.py`'s
        # `find_tap_plan`, executed via `GameEngine.auto_tap_for`): either
        # an explicit target ``cost`` string (topping up the pool for an
        # activated ability), or ``instance_id`` naming a hand/command-zone
        # card whose own effective cast cost is derived and paid for.
        # MEC-13: ``x``/``kicked``/``kicker_x``, when the caller has already
        # settled on one (the board's X/Kicker input already showed the
        # potential-aware max via `legal_actions`' own `max_x`/`max_kicker`/
        # `kicker_max_x`), so a manual top-up taps for the *announced*
        # amount rather than always the base cost.
        raw_cost = action.get("cost")
        if raw_cost:
            self.engine.auto_tap_for(active, cost=ManaCost.parse(str(raw_cost)))
        else:
            self.engine.auto_tap_for(
                active, source=self._object(action),
                x=int(action.get("x", 0) or 0),
                kicked=self._announced_kicked(action),
                kicker_x=int(action.get("kicker_x", 0) or 0),
            )

    def _dispatch_cast_spell(self, action: dict[str, Any], active: Player) -> None:
        # The spell goes on the stack; it does NOT auto-resolve, so the
        # player can respond (cast an instant) or pass priority to let
        # it resolve — real stack interaction (RULE 608).
        targets = self._resolve_targets(action.get("targets"))
        target_groups = self._resolve_target_groups(action.get("target_groups"))
        x = int(action.get("x", 0))
        face = action.get("face", "front")
        # RULE 601.2b: the caster's own pick for a spell's "as an additional
        # cost to cast this spell, sacrifice/discard …" clause — round-trips
        # from `legal_actions`' `sacrifice_cost`/`discard_cost` offer, the
        # same shape `activate_ability` already threads for an activated
        # ability's cost. `None` (no clause, or a non-interactive caller)
        # falls back to the engine's auto-pick.
        sacrifice_choice = self._resolve_sacrifice_choice(action.get("sacrifice_choice"))
        discard_choices = self._resolve_discard_choices(action.get("discard_choices"))
        # RULE 700.2: a modal spell's chosen mode — an index into
        # `obj.spell_modes`, or "both" (RULE 700.2e) — round-trips from
        # the `mode` field `GameEngine._cast_action` stamped on the
        # offered action; absent for a non-modal spell.
        mode = action.get("mode")
        # RULE 702.33: how many times Kicker was paid — round-trips from
        # `legal_actions`' `has_kicker`/`kicker_multi`/`max_kicker` the
        # same way `x` round-trips from `has_x`/`max_x`.
        kicked = self._announced_kicked(action)
        # RULE 702.33b/PAR-7: Kicker's own {X} (Emblazoned Golem-shaped) —
        # round-trips from `legal_actions`' `kicker_has_x`/`kicker_max_x`
        # the same way `kicked` round-trips from `has_kicker`/`max_kicker`.
        kicker_x = int(action.get("kicker_x", 0))
        # The remaining optional cost toggles round-trip the same way,
        # each off the flag `GameEngine._cast_action` stamps when the
        # spell offers it: RULE 702.27 Buyback (``has_buyback``), RULE
        # 702.140b Mutate, RULE 701.x Bargain, and RULE 702.42a Entwine
        # (``entwine``, which is what makes ``mode="both"`` legal on an
        # otherwise "choose one" block).
        # RULE 601.2f-adjacent free cast / RULE 118.9 alternative cost
        # (MEC-15) — round-trip from the ``free``/``alt_cost`` flag
        # `GameEngine._cast_action` stamps on that specific offer (a
        # *different* action entry from the plain mana-cost one, not a
        # toggle on it — see `_offer_cast`).
        cast = (self.engine.play_resolution_card if self.engine.state.resolution_play_choice is not None
                else self.engine.cast_spell)
        cast(
            active, self._object(action), targets, x, face=face, mode=mode,
            damage_divisions=action.get("damage_divisions"),
            kicked=kicked, kicker_x=kicker_x, target_groups=target_groups,
            sacrifice_choice=sacrifice_choice,
            sacrifice_choices=(None if action.get("sacrifice_choices") is None else [int(i) for i in action["sacrifice_choices"]]),
            tap_choices=self._resolve_tap_choices(action.get("tap_choices")),
            graveyard_sacrifice_choice=self._resolve_sacrifice_choice(action.get("graveyard_sacrifice_choice")),
            graveyard_exile_choices=(None if action.get("graveyard_exile_choices") is None
                                    else [int(i) for i in action["graveyard_exile_choices"]]),
            discard_choices=discard_choices,
            hand_card_choices=self._resolve_hand_card_choices(action.get("opponent_exile_choices", action.get("hand_card_choices"))),
            counter_choices=self._resolve_hand_card_choices(action.get("counter_choices")),
            chosen_type=(str(action["chosen_type"]) if action.get("chosen_type") else None),
            buyback=bool(action.get("buyback", False)),
            mutate=bool(action.get("mutate", False)),
            mutate_under=bool(action.get("mutate_under", False)),
            bargained=bool(action.get("bargained", False)),
            entwine=bool(action.get("entwine", False)),
            free=bool(action.get("free", False)),
            alt_cost=bool(action.get("alt_cost", False)),
            blitz=action.get("blitz"),
            evoke=bool(action.get("evoke", False)),
            warp=bool(action.get("warp", False)),
            surge=bool(action.get("surge", False)),
            exile_discount=int(action.get("exile_discount", 0)),
            # PAR-23: RULE 702.51 Convoke / 702.66 Delve / 702.126 Improvise —
            # round-trips off the flag `_cast_action` stamps on the "cast
            # using …" offer, same as `evoke`.
            help_pay=bool(action.get("help_pay", False)),
            # PAR-30: RULE 601.2b — an *optional* "you may waterbend {N}."
            # additional cast cost, round-tripped off the flag `_cast_action`
            # stamps on the "cast + pay it" offer (a separate action entry
            # from the plain one), same as `evoke`/`help_pay`.
            pay_additional=bool(action.get("pay_additional", False)),
            teamwork=bool(action.get("teamwork", False)),
            teamwork_choices=[int(value) for value in (action.get("teamwork_choices") or [])]
            if action.get("teamwork_choices") is not None else None,
            # MEC-106: RULE 702.174a — the opponent a promised gift goes to,
            # round-tripped off the `gift_opponent_id` `_cast_action` stamps on
            # each per-opponent "cast + promise a gift" offer.
            gift_opponent_id=action.get("gift_opponent_id"),
            splice_ids=[int(value) for value in action["splice_ids"]] if action.get("splice_ids") else None,
            replicate=action.get("replicate"),
            # ENG-65: the permanents an alternative cost returns/sacrifices; omitted, the engine opens the choice.
            alt_cost_choices=([int(i) for i in action["alt_cost_choices"]]
                              if action.get("alt_cost_choices") is not None else None),
            # BUG-106: the opponent each "an opponent gains N life" cost gives the life to; omitted, the engine asks.
            gain_life_opponent_ids=(list(action["gain_life_opponent_ids"])
                                    if action.get("gain_life_opponent_ids") is not None else None),
        )

    def _dispatch_roll_planar_die(self, action: dict[str, Any], active: Player) -> None:
        # RULE 901.6: Planechase's own special action — pay {X}, roll,
        # and let whatever came up (chaos trigger, planeswalk, nothing)
        # happen. Silent outside a Planechase game: `can_roll_planar_die`
        # refuses without a planar deck.
        self.engine.roll_planar_die(active)

    def _dispatch_plot(self, action: dict[str, Any], active: Player) -> None:
        self.engine.plot(active, self._object(action))

    def _dispatch_foretell(self, action: dict[str, Any], active: Player) -> None:
        """RULE 702.143a's special action; it does not use the stack."""
        self.engine.foretell(active, self._object(action))

    def _dispatch_suspend(self, action: dict[str, Any], active: Player) -> None:
        """RULE 702.62a's hand-zone special action; it does not use the stack."""
        self.engine.suspend(active, self._object(action), x=int(action.get("x", 0)))

    def _dispatch_unlock_door(self, action: dict[str, Any], active: Player) -> None:
        """RULE 709.5e: pay a Room half's mana cost to unlock it; a special action, so no stack."""
        self.engine.unlock_door(active, self._object(action), str(action.get("door", "")))

    def _dispatch_turn_face_up(self, action: dict[str, Any], active: Player) -> None:
        # RULE 116.2b: the special action of turning a face-down
        # permanent face up (morph/disguise/manifest/cloak) — no stack,
        # so unlike `cast_spell` there's nothing to respond to and the
        # board shows the real card the instant this returns.
        self.engine.turn_face_up(
            active, self._object(action), int(action.get("option_index", 0)), x=int(action.get("x", 0)),
            # BUG-105 / RULE 702.37e: the picks that pay the cost's non-mana part (discard, sacrifice, return, reveal).
            sacrifice_choice=action.get("sacrifice_choice"), sacrifice_choices=action.get("sacrifice_choices"),
            discard_choices=action.get("discard_choices"), hand_card_choices=action.get("hand_card_choices"),
        )

    def _dispatch_pay_search_exemption(self, action: dict[str, Any], active: Player) -> None:
        # RULE 116.2a (MEC-35, Leonin Arbiter): pay {2} to ignore every
        # current search prohibition until end of turn — no stack, same
        # "no window to respond" shape as `turn_face_up` above.
        self.engine.pay_search_exemption(active)

    def _dispatch_activate_ability(self, action: dict[str, Any], active: Player) -> None:
        # Pay the ability's cost and put it on the stack (RULE 602); like a
        # spell it then waits for priority to resolve.
        targets = self._resolve_targets(action.get("targets"))
        target_groups = self._resolve_target_groups(action.get("target_groups"))
        x = int(action.get("x", 0))
        index = int(action.get("ability_index", 0))
        # RULE 700.2: the mode of a modal activated ability is the player's choice; absent stays None so the
        # engine rejects it rather than auto-picking.
        mode = int(action["mode"]) if action.get("mode") is not None else None
        tap_choices = self._resolve_tap_choices(action.get("tap_choices"))
        sacrifice_choice = self._resolve_sacrifice_choice(action.get("sacrifice_choice"))
        discard_choices = self._resolve_discard_choices(action.get("discard_choices"))
        hand_card_choices = self._resolve_hand_card_choices(action.get("hand_card_choices"))
        if action.get("graveyard_exile_choices") is not None:
            hand_card_choices = self._resolve_hand_card_choices(action["graveyard_exile_choices"])
        if action.get("opponent_exile_choices") is not None:
            hand_card_choices = self._resolve_hand_card_choices(action["opponent_exile_choices"])
        self.engine.activate_ability(
            active, self._object(action), index, targets, x, tap_choices,
            mode=mode,
            target_groups=target_groups, sacrifice_choice=sacrifice_choice,
            sacrifice_also_choice=self._resolve_sacrifice_choice(action.get("sacrifice_also_choice")),
            discard_choices=discard_choices, hand_card_choices=hand_card_choices,
            return_choices=self._resolve_hand_card_choices(action.get("return_choices")),
            counter_choice=self._resolve_counter_choice(action.get("counter_choice"), action.get("counter_kind")),
        )

    def _dispatch_declare_attackers(self, action: dict[str, Any], active: Player) -> None:
        if "declarations" in action:
            picks = action["declarations"]
            if not isinstance(picks, list) or any(not isinstance(p, dict) for p in picks):
                raise GameRuleRefusal("attack_invalid_declarations")
            if any(not isinstance(p.get("enlist_ids", []), list) for p in picks):
                raise ValueError("invalid enlist choices")
            ids = [int(p["instance_id"]) for p in picks]
            if len(set(ids)) != len(ids):
                raise GameRuleRefusal("attack_duplicate")
            self.engine.declare_attackers(active, [
                {"attacker": self._object_by_id(iid),
                 "defender": self._resolve_defender(pick.get("defender")),
                 "pay_attack_tax": bool(pick.get("pay_attack_tax", True)),
                 "enlist": [self._object_by_id(int(i)) for i in pick.get("enlist_ids", [])]}
                for iid, pick in zip(ids, picks)
            ])
            return
        ids = action.get("instance_ids")
        if ids is None and "instance_id" in action:
            ids = [action["instance_id"]]
        # A single declared defender applies to every attacker in this
        # legacy call. The board can submit a complete per-defender batch
        # above. None → the engine auto-assigns / bare swing.
        defender = self._resolve_defender(action.get("defender"))
        declarations = [
            {
                "attacker": self._object_by_id(i),
                "defender": defender,
                "pay_attack_tax": bool(action.get("pay_attack_tax", True)),
            }
            for i in (ids or [])
        ]
        self.engine.declare_attackers(active, declarations)

    def _block_declaring_defender(self, action: dict[str, Any], active: Player) -> Optional[Player]:
        """The defending player a declare-blockers / block-piles action is *for*: the one named by ``player_id`` (a block
        chooser declares for a seat that is not their own), else the acting seat when it is a defender, else the first
        defending player (solo/replay, where no actor is threaded through)."""
        state = self.engine.state
        defender_id = action.get("player_id")
        if defender_id:
            try:
                return state.player_by_id(defender_id)
            except KeyError:
                raise GameActionError("no such defending player") from None
        if active is not state.active_player:
            return active
        return next(iter(state.non_active_players()), None)

    def _dispatch_declare_blockers(self, action: dict[str, Any], active: Player) -> None:
        # assignments: [{"blocker": id, "attacker": id}, ...], declared by
        # a defending player (dormant in solo goldfish — the dummy never
        # blocks). The actor *is* the defender in multiplayer; an
        # explicit ``player_id`` is honoured only for the solo/replay
        # case where no actor is threaded through, and it otherwise
        # falls back to the first non-active player.
        state = self.engine.state
        blocker_player = self._block_declaring_defender(action, active)
        if blocker_player is None:
            raise GameActionError("no defending player to declare blockers")
        pairs = [
            {
                "blocker": self._object_by_id(a["blocker"]),
                "attacker": self._object_by_id(a["attacker"]),
            }
            for a in (action.get("assignments") or [])
        ]
        self.engine.declare_blockers(blocker_player, pairs, pay_block_tax=bool(action.get("pay_block_tax", True)))

    def _dispatch_declare_block_piles(self, action: dict[str, Any], active: Player) -> None:
        # PAR-330 (Camouflage): ``piles`` is a list of lists of blocker instance ids, built by the defending player.
        state = self.engine.state
        player = self._block_declaring_defender(action, active)
        if player is None:
            raise GameActionError("no defending player to declare block piles")
        self.engine.declare_block_piles(player, [[self._object_by_id(i) for i in pile] for pile in (action.get("piles") or [])])

    def _dispatch_ninjutsu(self, action: dict[str, Any], active: Player) -> None:
        # RULE 702.49a Ninjutsu: an activated ability from hand. Costs are
        # paid now and the ability waits on the stack like any other
        # (RULE 602.2, 117); the Ninja enters on resolution.
        ninja = self._object(action)
        returned = self._object_by_id(action["returned_attacker_id"])
        self.engine.ninjutsu(active, ninja, returned)

    #: `kind` (`action["type"]`) → handler, mirroring `EffectRegistry`'s own
    #: dict-over-if/elif pattern. Each handler takes ``(session, action,
    #: active)`` — plain functions here, not yet bound, so `_dispatch` calls
    #: them as ``handler(self, action, active)``. The cross-cutting guards
    #: above (setup phase, pending choice, priority, the shared
    #: advance/auto_turn precondition) already ran by the time this is
    #: consulted; a handler only implements what's specific to its own kind.
    _ACTION_HANDLERS: dict[str, Callable[["GameSession", dict[str, Any], Player], None]] = {
        "choose": _dispatch_choose,
        "decline": _dispatch_choose,
        "advance_step": _dispatch_advance_step,
        "advance": _dispatch_advance_step,
        "next_step": _dispatch_advance_step,
        "pass_priority": _dispatch_pass_priority,
        "auto_turn": _dispatch_auto_turn,
        "play_land": _dispatch_play_land,
        "set_skip_untap": _dispatch_set_skip_untap,
        "tap_for_mana": _dispatch_tap_for_mana,
        "activate_hand_mana": _dispatch_activate_hand_mana,
        "auto_tap_for": _dispatch_auto_tap_for,
        "cast_spell": _dispatch_cast_spell,
        "foretell": _dispatch_foretell,
        "plot": _dispatch_plot,
        "unlock_door": _dispatch_unlock_door,
        "suspend": _dispatch_suspend,
        "roll_planar_die": _dispatch_roll_planar_die,
        "turn_face_up": _dispatch_turn_face_up,
        "pay_search_exemption": _dispatch_pay_search_exemption,
        "activate_ability": _dispatch_activate_ability,
        "attack": _dispatch_declare_attackers,
        "declare_attackers": _dispatch_declare_attackers,
        "declare_blockers": _dispatch_declare_blockers,
        "declare_block_piles": _dispatch_declare_block_piles,
        "ninjutsu": _dispatch_ninjutsu,
        "set_yield": _dispatch_set_yield,
    }

    # -- Replay editing (mode == REPLAY) -------------------------

    def _edit_dispatch(self, action: dict[str, Any]) -> None:
        """Apply one board-editing action. Snapshotted/undoable by `apply_action`."""
        if self.mode != REPLAY:
            raise GameActionError("edit actions are only allowed in replay mode")
        kind = action["type"]
        state = self.engine.state

        if kind == "edit_add_object":
            self._edit_add_object(action)
        elif kind == "edit_remove_object":
            self._remove_object_everywhere(self._object(action))
        elif kind == "edit_move_object":
            self._edit_move_object(action)
        elif kind == "edit_reorder_object":
            self._edit_reorder_object(action)
        elif kind == "edit_set_flags":
            self._edit_set_flags(action)
        elif kind == "edit_transform":
            self.engine.rules.transform_permanent(self._object(action))
        elif kind == "edit_set_counters":
            self._set_counter_map(self._object(action).counters, action)
        elif kind == "edit_set_doors":
            # RULE 709.5c: a puzzle-setup convenience — exactly these doors of a Room are unlocked, with no cost or events.
            rooms.set_designations(self._object(action), action.get("doors") or [])
            self.engine.recompute_continuous_effects()
        elif kind == "edit_set_life":
            self._edit_player(action).life = int(action.get("value", 0))
        elif kind == "edit_set_poison":
            self._edit_player(action).poison = max(0, int(action.get("value", 0)))
        elif kind == "edit_set_mana":
            self._edit_set_mana(action)
        elif kind == "edit_set_player_counter":
            self._set_counter_map(self._edit_player(action).counters, action)
        elif kind == "edit_set_commander_damage":
            self._edit_commander_damage(action)
        elif kind == "edit_set_turn":
            self._edit_set_turn(action)
        else:
            raise GameActionError(f"unknown edit action: {kind!r}")

    def _edit_player(self, action: dict[str, Any]) -> Player:
        pid = action.get("player_id")
        if pid is None:
            raise GameActionError("edit action needs a player_id")
        try:
            return self.engine.state.player_by_id(str(pid))
        except KeyError as exc:
            raise GameActionError(f"no player with id {pid!r}") from exc

    @staticmethod
    def _set_counter_map(counters: dict[str, int], action: dict[str, Any]) -> None:
        """Set a named counter to an absolute ``amount`` (0 removes it)."""
        name = action.get("counter")
        if not name:
            raise GameActionError("counter edit needs a 'counter' name")
        amount = int(action.get("amount", 0))
        if amount > 0:
            counters[str(name)] = amount
        else:
            counters.pop(str(name), None)

    def _remove_object_everywhere(self, obj: GameObject) -> None:
        state = self.engine.state
        if obj in state.battlefield:
            state.remove_from_battlefield(obj)
            return
        for player in state.players:
            for objs in player.zones.values():
                if obj in objs:
                    objs.remove(obj)
                    return

    def _edit_add_object(self, action: dict[str, Any]) -> None:
        state = self.engine.state
        zone = Zone(action.get("zone", "battlefield"))
        owner_id = str(action.get("owner_id") or state.players[0].id)
        token = action.get("token")
        if token and zone != Zone.BATTLEFIELD:
            raise GameRefusal("edit_token_battlefield_only")
        inst: dict[str, Any] = {
            "name": action.get("name"),
            "card_id": action.get("card_id"),
            "is_token": bool(token),
            "token": token,
            "tapped": bool(action.get("tapped")),
            "summoning_sick": bool(action.get("summoning_sick", zone == Zone.BATTLEFIELD)),
            "counters": action.get("counters") or {},
            "is_commander": bool(action.get("is_commander")) or zone == Zone.COMMAND,
            "transformed": bool(action.get("transformed")),
        }
        cards_by_name: dict[str, Any] = {}
        if not inst["is_token"]:
            name = inst["name"]
            if not name:
                raise GameActionError("edit_add_object needs a card name or a token block")
            if self._loader is None:
                raise GameActionError("no card loader available for this session")
            cards_by_name = self._loader.load_cards([name]).cards
        controller = action.get("controller_id") if zone == Zone.BATTLEFIELD else None
        obj = replay.build_object(
            inst, owner_id=owner_id, cards_by_name=cards_by_name, controller_id=controller
        )
        if obj is None:
            raise GameActionError(f"could not resolve card {inst['name']!r}")
        if zone == Zone.BATTLEFIELD:
            obj.owner_id = owner_id
            obj.controller_id = str(action.get("controller_id") or owner_id)
            state.add_to_battlefield(obj)
        else:
            state.player_by_id(owner_id).add_to_zone(obj, zone)

    def _edit_move_object(self, action: dict[str, Any]) -> None:
        state = self.engine.state
        obj = self._object(action)
        target = Zone(action["zone"])
        if obj.is_token and target != Zone.BATTLEFIELD:
            raise GameRefusal("edit_token_cannot_move")
        owner_id = str(action.get("owner_id") or obj.owner_id)
        self._remove_object_everywhere(obj)
        obj.owner_id = owner_id
        if target == Zone.BATTLEFIELD:
            obj.controller_id = str(action.get("controller_id") or owner_id)
            state.add_to_battlefield(obj)
        else:
            state.player_by_id(owner_id).add_to_zone(obj, target)

    def _edit_reorder_object(self, action: dict[str, Any]) -> None:
        """Swap ``instance_id`` with its neighbor one step toward the end of
        its zone's list (``direction: "up"``) or the start (``"down"``).

        Only meaningful for a personal zone's hidden order (RULE 401.1) —
        the library editor uses it to set draw order; the list is stored
        bottom-first (the *end* is the top of the deck, see `Player.library`),
        so "up" (toward the top of the deck) moves an object later in the
        list.
        """
        obj = self._object(action)
        direction = action.get("direction")
        if direction not in ("up", "down"):
            raise GameActionError("edit_reorder_object needs a direction: 'up' or 'down'")
        objs = self._zone_list_containing(obj)
        if objs is None:
            raise GameActionError("object is not in a reorderable (personal-zone) list")
        idx = objs.index(obj)
        new_idx = idx + (1 if direction == "up" else -1)
        if 0 <= new_idx < len(objs):
            objs[idx], objs[new_idx] = objs[new_idx], objs[idx]

    def _zone_list_containing(self, obj: GameObject) -> Optional[list[GameObject]]:
        """The actual (mutable) personal-zone list holding ``obj``, or None if
        it's on the battlefield or not found (battlefield order isn't
        meaningful — RULE 403 permanents have no inherent order)."""
        for player in self.engine.state.players:
            for objs in player.zones.values():
                if obj in objs:
                    return objs
        return None

    def _edit_set_flags(self, action: dict[str, Any]) -> None:
        obj = self._object(action)
        if "tapped" in action:
            obj.tapped = bool(action["tapped"])
        if "summoning_sick" in action:
            obj.summoning_sick = bool(action["summoning_sick"])
        if "attacking" in action:
            obj.attacking = bool(action["attacking"])
        if "damage_marked" in action:
            obj.damage_marked = max(0, int(action["damage_marked"]))

    def _edit_set_mana(self, action: dict[str, Any]) -> None:
        """Set one mana type in a player's pool to an absolute amount
        (RULE 106) — a puzzle setup convenience; normal play only ever
        adds/pays/empties mana, never sets it directly."""
        player = self._edit_player(action)
        mana_type = str(action.get("mana_type") or "")
        try:
            player.mana_pool.set_amount(mana_type, max(0, int(action.get("value", 0))))
        except ValueError as exc:
            raise GameActionError(str(exc)) from exc

    def _edit_commander_damage(self, action: dict[str, Any]) -> None:
        player = self._edit_player(action)
        cid = int(action["commander_id"])
        amount = max(0, int(action.get("value", 0)))
        if amount > 0:
            player.commander_damage[cid] = {
                "name": action.get("name", ""),
                "amount": amount,
            }
        else:
            player.commander_damage.pop(cid, None)

    def _edit_set_turn(self, action: dict[str, Any]) -> None:
        state = self.engine.state
        if "internal_turn" in action:
            state.internal_turn.number = max(1, int(action["internal_turn"]))
        if action.get("active_player_id"):
            player = state.player_by_id(str(action["active_player_id"]))
            state.active_player_index = state.players.index(player)
        if "internal_turn" in action or action.get("active_player_id"):
            state.sync_turn_nr()
        step = action.get("step")
        if step:
            state.current_step = str(step)
            state.current_phase = action.get("phase") or replay.phase_for_step(str(step))
            self.engine.resume_at(replay.cursor_after(str(step)))

    def mulligan_count_for(self, player_id: str) -> int:
        """How many mulligans ``player_id`` has taken (0 if none)."""
        return self._mulligan_counts.get(str(player_id), 0)

    def _free_mulligan(self) -> bool:
        """Whether this session's format grants a penalty-free first
        mulligan (the Commander Rules Committee's 2023 change to RULE 103.4:
        each player's *first* mulligan each game costs nothing — no bottomed
        card under London, no smaller hand under Vancouver). Read off the
        live format rather than cached at construction time, since
        `GameState.format_name` defaults to ``"commander"`` and is the same
        field every other format-aware default already keys off.
        """
        return get_format(self.engine.state.format_name).free_mulligan

    def _penalized_mulligan_count(self, count: int) -> int:
        """``count`` mulligans taken/pending, minus the free one if this
        session's format grants it (RULE 103.4, Commander) — never below 0.
        """
        if self._free_mulligan() and count > 0:
            return count - 1
        return count

    def bottom_count_for(self, player_id: str) -> int:
        """How many cards ``keep_hand`` must bottom for this player right now.

        London: one per mulligan taken (RULE 103.4-103.5), minus the free
        first one a Commander-shaped format grants. ``next7`` is the "free
        mulligan" variant — a full fresh 7 every time, never any bottoming,
        however many mulligans were taken. ``vancouver`` never bottoms
        either: it pays for a mulligan by *drawing* one card fewer
        (`_mulligan`), which is what London replaced.
        """
        if self.mulligan_style in ("next7", "vancouver"):
            return 0
        return self._penalized_mulligan_count(self.mulligan_count_for(player_id))

    def hand_size_after_mulligans(self, player_id: str) -> int:
        """How big a fresh hand this seat draws on its *next* mulligan.

        London/``next7`` always redraw the full starting hand; ``vancouver``
        draws one card fewer per mulligan taken, down to none. The
        Commander free-mulligan rule (RULE 103.4) is specifically a change
        to the *London* bottoming penalty (`bottom_count_for`) — Vancouver's
        own draw-one-fewer penalty predates London and isn't what that rule
        text addresses, so it's untouched here.
        """
        if self.mulligan_style != "vancouver":
            return self._starting_hand
        return max(0, self._starting_hand - (self.mulligan_count_for(player_id) + 1))

    def _mulligan(self, player: Player) -> None:
        """Shuffle the hand back and draw a fresh one (RULE 103.4-103.5).

        London/``next7`` redraw the full starting hand; ``vancouver`` redraws
        one card fewer each time (`hand_size_after_mulligans`).
        """
        drawn = self.hand_size_after_mulligans(player.id)
        while player.hand:
            obj = player.hand.pop()
            obj.zone = Zone.LIBRARY
            player.library.append(obj)
        player.shuffle_library()
        player.draw(drawn)
        # Setup, not play: shuffling the hand back is no "put into a library" (ENG-54).
        self.engine.state.resync_graveyard_watch()
        self._mulligan_counts[player.id] = self.mulligan_count_for(player.id) + 1

    def _keep_hand(
        self,
        player: Player,
        bottom_instance_ids: list[Any],
        draw_first: Optional[bool] = None,
    ) -> None:
        """Keep the current hand, bottoming ``bottom_count_for`` cards (if any).

        London bottoms one card per mulligan taken; ``next7`` never bottoms
        any. ``draw_first`` sets who draws on turn 1 (UC3 setup option): True
        → the human draws in their first turn (they're "on the draw"); False
        → they skip it (the standard "on the play" rule, RULE 103.8a). None
        keeps the session's current setting. Multiplayer never sends it, and
        at a pod it wouldn't matter: the flag only reaches anything in a
        two-seat game, since RULE 103.8c has nobody skip the first draw with
        three or more players (`GameEngine._step_draw`).
        """
        bottom_count = self.bottom_count_for(player.id)
        if len(bottom_instance_ids) != bottom_count:
            raise GameRuleRefusal("mulligan_bottom_count", count=bottom_count)
        chosen: list[GameObject] = []
        for instance_id in bottom_instance_ids:
            obj = next((o for o in player.hand if o.instance_id == instance_id), None)
            if obj is None or obj in chosen:
                raise GameRuleRefusal("mulligan_bottom_invalid", instance_id=str(instance_id))
            chosen.append(obj)
        for obj in chosen:
            player.remove_from_zone(obj, Zone.HAND)
            obj.zone = Zone.LIBRARY
            player.library.insert(0, obj)  # bottom of library (index 0 — see Player.library)
        # Setup, not play: bottoming for a mulligan is no "put into a library" (ENG-54).
        self.engine.state.resync_graveyard_watch()
        if draw_first is not None:
            self._draw_first = bool(draw_first)
        self.engine.state.skip_first_draw = not self._draw_first
        self._setup_pending.discard(player.id)
        if self._setup_pending:
            return
        # Everyone has kept. RULE 103.6a's opening-hand "begin the game on
        # the battlefield?" choices go first (RULE 103.6 precedes the old
        # RULE 103.4 scry wording), then Vancouver's scries — both queued
        # rather than opened at once, the only timing a single shared
        # `pending_choice` allows.
        self._start_opening_hand_choices()
        if self.mulligan_style == "vancouver":
            self._start_vancouver_scries()
        if not self.interactive_priority:
            return
        if self.engine.state.pending_choice:
            # A scry is open: the first real priority window has to wait
            # until it's answered (`_after_choice`), or `_advance_to_
            # priority_window` would run steps around an open decision.
            self._priority_window_pending = True
            return
        # Run the game into its first real priority window. Nothing else can
        # do this — with RULE 117.4 driving the turn, a step only ends when
        # players pass, and nobody can pass before somebody holds priority in
        # the first place.
        self._advance_to_priority_window()

    def _start_opening_hand_choices(self) -> None:
        """Queue RULE 103.6's "begin the game somewhere other than your
        hand?" choice for every opening-hand card that offers it, in turn
        order.

        Snapshotted once, right after the last keep — a card that's moved
        this way is simply no longer in that hand for the rest of the queue
        to reconsider (`_open_next_opening_hand_choice` looks each one up
        fresh and skips anything that's moved). A permission whose own
        `PregameSetupPermission.condition` is ``"not_starting_player"``
        (Gemstone Caverns) is checked against `GameState.starting_player_id`
        here — unmet, the card is left out of the queue entirely rather
        than offered-and-expected-to-decline, since the printed condition
        gates whether the choice exists at all, not just its answer.
        `starting_player_id` is usually still unset this early (turn 1
        hasn't begun — `turn_loop_mixin` only stamps it there), so this
        falls back to `active_player_index`'s own default of the first
        seat, matching `build_goldfish_engine`/`build_multiplayer_engine`'s
        "seat order is turn order" convention.
        """
        state = self.engine.state
        starting_id = state.starting_player_id
        if starting_id is None and state.players:
            starting_id = state.players[state.active_player_index].id
        starting_index = next((i for i, player in enumerate(state.players) if player.id == starting_id), state.active_player_index)
        self._pending_opening_hand = [
            (p.id, obj.instance_id, obj.zone_incarnation)
            for p in (state.players[starting_index:] + state.players[:starting_index])
            if not p.is_dummy
            for obj in list(p.hand)
            if (permission := card_registry.pregame_setup_permission(obj.card)) is not None
            if permission.condition != "not_starting_player" or p.id != starting_id
        ]
        self._open_next_opening_hand_choice()

    def _open_next_opening_hand_choice(self) -> None:
        """Open the next queued opening-hand-battlefield choice, if any."""
        state = self.engine.state
        while self._pending_opening_hand and not state.pending_choice:
            player_id, instance_id, incarnation = self._pending_opening_hand[0]
            player = state.player_by_id(player_id)
            obj = next((o for o in player.hand if o.instance_id == instance_id and o.zone_incarnation == incarnation), None)
            if obj is None:
                self._pending_opening_hand.pop(0)
                continue  # left the hand some other way already
            # RULE 103.6: each player may take their actions in any order.
            # Keep the legacy two-option surface when only one card remains.
            cards = [candidate for pid, iid, visit in self._pending_opening_hand if pid == player_id
                     for candidate in player.hand if candidate.instance_id == iid and candidate.zone_incarnation == visit]
            self.engine.rules.offer_opening_hand_battlefield_choice(player, obj, alternatives=cards)
            if not state.pending_choice:
                self._pending_opening_hand.pop(0)

    def _start_vancouver_scries(self) -> None:
        """Queue the ``vancouver`` scry-1 for every seat that mulliganed.

        In turn order (seat order — RULE 103.4), one at a time: only the
        first is opened here, and `_after_choice` walks the queue as each
        answer comes in.
        """
        self._pending_scries = [
            p.id
            for p in self.engine.state.players
            if not p.is_dummy and self.mulligan_count_for(p.id) > 0
        ]
        self._open_next_vancouver_scry()

    def _open_next_vancouver_scry(self) -> None:
        """Open the next queued Vancouver scry, if any is still owed."""
        state = self.engine.state
        while self._pending_scries and not state.pending_choice:
            player = state.player_by_id(self._pending_scries.pop(0))
            self.engine.rules.scry(player, 1)

    def _after_choice(self) -> None:
        """Follow-up owed once a `pending_choice` has been answered.

        Only setup-time work: walk the opening-hand-battlefield queue, then
        the Vancouver scry queue, then open the first RULE 117 priority
        window once both are done. During the game proper all three are
        empty and this does nothing.
        """
        if self._pending_opening_hand:
            self._open_next_opening_hand_choice()
        if self.engine.state.pending_choice or self._pending_opening_hand:
            return
        if self._pending_scries:
            self._open_next_vancouver_scry()
        if self.engine.state.pending_choice or self._pending_scries:
            return
        if (self.interactive_priority and self.engine.state.current_step == "cleanup"
                and self.engine.state.priority_player is None):
            self._advance_to_priority_window()
            return
        if self._priority_window_pending:
            self._priority_window_pending = False
            self._advance_to_priority_window()
        elif (self.interactive_priority and self._setup_complete
              and (self.engine.state.internal_turn.number == 0 or not self.engine.state.current_step)):
            # A restored pregame choice has no session-local deferred flag;
            # the remaining queue and pending choice are restored in state.
            self._advance_to_priority_window()

    # -- Interactive priority (RULE 117, multiplayer only) --------------

    def _pass_priority(self, player: Player) -> None:
        """``player`` passes; the table moves on (RULE 117.3-4).

        `GameEngine.pass_priority(player)` already owns the round itself:
        it records the pass, hands priority to the next living player in
        APNAP order, and — once everyone has passed in succession —
        resolves the top of the stack and gives priority back to the
        active player (RULE 117.3b).

        The one thing it can't do is end the *step*, because it doesn't
        drive the turn: RULE 117.4's other half says that when all players
        pass with an **empty** stack, the phase or step ends instead. That
        is this method's job, and it's why "Nächster Schritt" isn't an
        action in a shared game — nobody decides a step is over, it simply
        runs out of players who want to do something.
        """
        state = self.engine.state
        holder = state.priority_player
        if holder is not None and player is not holder:
            raise GameRuleRefusal("no_priority", name=player.name)
        # Whether this pass completes the round has to be read *before* the
        # engine clears `priority_passed` as part of handling it.
        living = {p.id for p in state.living_players()}
        completes_round = living <= (state.priority_passed | {player.id})
        stack_was_empty = not state.stack

        resolved = self.engine.pass_priority(player)
        if resolved or not completes_round or not stack_was_empty:
            self._auto_pass_followups()
            return
        # Everyone passed on an empty stack → the step ends.
        self._advance_to_priority_window()
        self._auto_pass_followups()

    def _auto_pass_followups(self) -> None:
        """Server-side passes owed to whoever holds priority now: a RULE 724
        turn controller's own seat, then a seat that yielded (VIS-12)."""
        self._auto_pass_turn_controllers()
        self._auto_pass_yielding()

    def _auto_pass_yielding(self) -> None:
        """VIS-12: pass for the priority holder if it asked to skip this
        window (a one-shot yield, or a step it has no stop at). Recurses
        through `_pass_priority`, like `_auto_pass_turn_controllers`, so a
        pass that completes the round still ends the step — and the next
        window is examined in turn. Only ever a seat's own opt-in: with no
        yield armed and no custom stops, nothing here fires."""
        state = self.engine.state
        holder = state.priority_player
        if holder is None or not self._setup_complete or not self._yield_wants_pass(holder):
            return
        self._pass_priority(holder)

    def _yield_wants_pass(self, player: Player) -> bool:
        """Whether ``player``'s current priority window should be passed for
        them. Never while a choice is pending or the game is over, and never
        with another player's spell/ability on the stack — that is exactly the
        response window a yield must not swallow."""
        state = self.engine.state
        if state.game_over or state.pending_choice:
            return False
        if any(item.controller_id != player.id for item in state.stack):
            return False
        is_own_turn = state.active_player is player
        armed = self._yields.get(player.id)
        if armed is not None and armed["turn"] != state.internal_turn.number:
            del self._yields[player.id]  # the armed turn is over
            armed = None
        if armed is not None:
            if armed["mode"] == "end_step" and state.current_step == "end":
                del self._yields[player.id]  # arrived: hold priority here
            else:
                return True
        stops = self._stops.get(player.id)
        if stops is None:
            return False
        # RULE 510.4: the first-strike damage step is a combat damage step, so it shares that stop.
        step = "combat_damage" if state.current_step == FIRST_STRIKE_DAMAGE_STEP else state.current_step
        return step not in stops["own" if is_own_turn else "opponent"]

    def _set_stops(self, player: Player, action: dict[str, Any]) -> None:
        """VIS-12: replace ``player``'s standing stops. Unknown step names are
        refused; the main phases stay on for the seat's own turn."""
        if not self.interactive_priority:
            raise GameRefusal("stops_need_shared_game")
        normalized: dict[str, list[str]] = {}
        for side in ("own", "opponent"):
            raw = action.get(side)
            if not isinstance(raw, (list, tuple)):
                raise GameRefusal("stops_need_list", side=side)
            unknown = [step for step in raw if step not in STOP_STEPS]
            if unknown:
                raise GameRefusal("stops_unknown_steps", steps=", ".join(map(str, unknown)))
            steps = set(raw) | (set(ALWAYS_STOP_OWN_TURN) if side == "own" else set())
            normalized[side] = [step for step in STOP_STEPS if step in steps]
        self._stops[player.id] = normalized

    def _auto_pass_turn_controllers(self) -> None:
        """MEC-51 (RULE 724): while a player controls the *active* player's
        turn, they act only *as* that seat — so any priority window they
        would hold *as themselves* during it is auto-passed, letting the
        controller drive the turn with a single "Passen" per pass. Their own
        instant-speed responses during a controlled turn are the documented
        simplification. Recurses through `_pass_priority` so a pass that
        completes the round still ends the step."""
        state = self.engine.state
        for _ in range(len(state.players) + 2):
            holder = state.priority_player
            if holder is None or state.game_over:
                return
            driven = state.driving_seat_for(holder.id)
            if driven is None or driven == holder.id:
                return
            self._pass_priority(holder)
            return

    def _place_pending_triggers(self) -> None:
        """RULE 117.5: before a player next receives (or keeps) priority,
        perform state-based actions and put any fired triggered abilities
        on the stack — looped, since placing one, or an SBA (a lethal-
        damage death, say), can itself cause more to fire.

        Deliberately never resolves anything (that stays exclusively
        `GameEngine.pass_priority`'s job, via `_pass_priority`) — this only
        makes an already-fired trigger *visible*, the RULE 117.5 half
        `resolve_until_stable`'s full auto-drain conflates with actually
        resolving the stack (fine for a solo/goldfish session, wrong here:
        a shared game's whole point is that a response window opens before
        anything resolves). Stops early on `pending_choice` (a trigger's
        own RULE 603.3c target/mode/"you may" choice, or an SBA-driven one)
        or `game_over`, same as `resolve_until_stable`.
        """
        engine = self.engine
        for _ in range(_MAX_PENDING_TRIGGER_ROUNDS):
            engine.rules.check_state_based_actions()
            if engine.state.game_over or engine.state.pending_choice:
                return
            if engine.rules.put_triggers_on_stack() == 0:
                return
            if engine.state.pending_choice:
                return

    def _advance_to_priority_window(self) -> None:
        """Run steps until one opens a priority window (or the game ends).

        Untap and cleanup (RULE 502/514) give nobody priority, so stopping
        in them would leave the table with no legal action at all and no
        way out. Advancing straight through them lands on the next step
        where somebody actually gets to act.
        """
        for _ in range(_MAX_DECISION_ADVANCE_STEPS):
            if self.engine.advance_step() is None:
                return  # game over
            if (self.engine.state.game_over or self.engine.state.pending_choice
                    or self.engine.state.priority_player is not None):
                return

    def _apply_advance_to_decision(self) -> dict[str, Any]:
        """Fast-forward to the active player's next decision, one real step
        at a time (the "Nächste Entscheidung" button).

        Each iteration is a genuine `advance_step`, snapshotted and logged
        exactly like the single-step button, so every step's events fire and
        the move stays undoable step-by-step (Bug 1: deterministic, opponent
        or not). It always advances at least one step, then stops at the
        first step offering a real choice — the active player's main phases
        (always: that's where they develop their board), a castable/playable
        card, an eligible attacker, a pending choice, a non-empty stack, or
        game over. Setup/pending gates match `_dispatch`.
        """
        if not self._setup_complete:
            raise GameRefusal("mulligan_finish_first")
        if self.engine.state.pending_choice:
            raise GameRefusal("choice_pending")
        for _ in range(_MAX_DECISION_ADVANCE_STEPS):
            self._snapshot("advance_step")
            self.engine.advance_step()
            self.move_log.append("advance_step")
            if self.engine.state.game_over or self._step_has_interaction():
                break
        return self.view()

    def _step_has_interaction(self) -> bool:
        """Whether the active player has a real decision at the current step.

        A pending choice, a non-empty stack or game-over always qualify. So do
        the active player's **main phases** — that's where they develop their
        board, so "Next decision" must never skip past them to combat (Bug 2)
        — as does any step where they can play a land, cast, or attack. A lone
        untapped mana source doesn't count (the pool empties each step's end).
        """
        state = self.engine.state
        if state.game_over or state.pending_choice or state.stack:
            return True
        if state.current_step in ("main1", "main2"):
            return True
        interactive_types = {"play_land", "cast_spell", "attack"}
        return any(
            action["type"] in interactive_types
            for action in self.engine.legal_actions(state.active_player)
        )

    def _auto_turn(self) -> None:
        """Finish the current turn on autopilot, respecting the step cursor.

        Drives ``advance_step`` (not ``run_goldfish_turn``, which would
        ``begin_turn`` behind the cursor's back and desync a game the
        player has been stepping through), auto-playing the goldfish line
        at each step, and stops once the next turn begins.
        """
        start_turn = self.engine.state.internal_turn.number
        # MEC-186: autopilot has nobody to divide combat damage; it deals the engine's default division.
        asking = self.engine.state.interactive_combat_damage
        self.engine.state.interactive_combat_damage = False
        try:
            self._auto_turn_steps(start_turn)
        finally:
            self.engine.state.interactive_combat_damage = asking

    def _auto_turn_steps(self, start_turn: int) -> None:
        for _ in range(60):  # generous per-turn step cap; guards runaway loops
            if self.engine.state.game_over:
                return
            self.engine.auto_play_step()
            if self.engine.advance_step() is None:
                return
            if self.engine.state.internal_turn.number != start_turn:
                return

    def _object(self, action: dict[str, Any]) -> GameObject:
        if "instance_id" not in action:
            raise GameActionError(f"{action['type']} needs an instance_id")
        return self._object_by_id(action["instance_id"])

    def _object_by_id(self, instance_id: Any) -> GameObject:
        obj = self.engine.state.find_object(int(instance_id))
        if obj is None:
            raise GameActionError(f"no game object with instance_id {instance_id!r}")
        return obj

    def _resolve_defender(self, defender: Any) -> Optional[dict[str, Any]]:
        """Validate a declared combat defender spec from the wire (RULE 508.1a).

        Accepts the ``{"kind": "player"|"planeswalker"|"battle", ...}`` shape the UI
        sends (mirroring `GameEngine.legal_defenders_for`), or None for a
        bare swing. The engine re-validates it against the legal set; this
        only sanity-checks the payload shape and confirms the referenced
        object exists so a bad id fails as a clean action error.
        """
        if defender is None:
            return None
        if not isinstance(defender, dict):
            raise GameActionError("defender must be an object or null")
        kind = defender.get("kind")
        if kind == "player":
            player = self.engine.state.player_by_id(str(defender["id"]))
            return {"kind": "player", "id": player.id, "label": player.name}
        if kind in ("planeswalker", "battle"):  # RULE 508.1a / 310.5: both are attacked as permanents
            obj = self._object_by_id(defender["instance_id"])
            return {"kind": kind, "instance_id": obj.instance_id, "label": obj.name}
        raise GameActionError(f"unknown defender kind: {kind!r}")

    @staticmethod
    def _resolve_tap_choices(tap_choices: Optional[list[Any]]) -> Optional[list[Any]]:
        """The player's pick of *which* permanents pay a "tap N untapped
        <type>s you control" cost (RULE 602.1, Birchlore Rangers/Heritage
        Druid) — just instance ids; `GameEngine` resolves and validates them
        against the eligible pool itself. ``None`` (not an empty list) when
        absent, so the engine falls back to its own auto-pick."""
        if tap_choices is None:
            return None
        return [int(i) for i in tap_choices]

    @staticmethod
    def _resolve_counter_choice(holder_id: Optional[Any], kind: Optional[Any]) -> Optional[tuple[int, str]]:
        """The player's pick of *which* permanent and counter kind pay a "Remove a counter from a ... you control"
        cost (PAR-247, RULE 602.2b) -- a holder instance id plus the counter kind; `GameEngine` validates both
        against the eligible holders itself. ``None`` when absent, so the engine falls back to its own pick."""
        if holder_id is None:
            return None
        return int(holder_id), str(kind or "")

    @staticmethod
    def _resolve_sacrifice_choice(sacrifice_choice: Optional[Any]) -> Optional[int]:
        """The player's pick of *which* permanent pays a "Sacrifice a
        <type>" cost (RULE 602.1) — just an instance id; `GameEngine`
        resolves and validates it against the eligible pool itself. ``None``
        when absent, so the engine falls back to its own auto-pick."""
        if sacrifice_choice is None:
            return None
        return int(sacrifice_choice)

    @staticmethod
    def _resolve_discard_choices(discard_choices: Optional[list[Any]]) -> Optional[list[int]]:
        """The player's pick of *which* hand cards pay a "Discard N cards"
        cost (RULE 602.1) — just instance ids; `GameEngine` resolves and
        validates them against the hand itself. ``None`` (not an empty
        list) when absent, so the engine falls back to its own auto-pick."""
        if discard_choices is None:
            return None
        return [int(i) for i in discard_choices]

    @staticmethod
    def _resolve_hand_card_choices(hand_card_choices: Optional[list[Any]]) -> Optional[list[int]]:
        """The player's pick of *which* hand card pays a "put a card from
        your hand on top of your library" cost (RULE 602.1, Penance/
        Seasoned Tactician) — just instance ids; `GameEngine` resolves and
        validates them against the hand itself. ``None`` (not an empty
        list) when absent, so the engine falls back to its own auto-pick."""
        if hand_card_choices is None:
            return None
        return [int(i) for i in hand_card_choices]

    @staticmethod
    def _resolve_color_split(color_split: Optional[dict[str, Any]]) -> Optional[dict[str, int]]:
        """The player's chosen colour distribution for an "any combination
        of colours" mana ability (`ManaAbility.any_combination`); ``None``
        when absent, so `GameEngine.tap_for_mana` falls back to
        ``option_index``'s single-colour choice."""
        if color_split is None:
            return None
        return {str(color): int(count) for color, count in color_split.items()}

    def _resolve_targets(self, targets: Optional[list[Any]]) -> Optional[list[Any]]:
        if not targets:
            return None
        resolved: list[Any] = []
        for target in targets:
            if isinstance(target, dict) and "player_id" in target:
                resolved.append(self.engine.state.player_by_id(target["player_id"]))
            elif isinstance(target, dict) and "instance_id" in target:
                obj = self._object_by_id(target["instance_id"])
                if getattr(obj, "zone", None) is None:
                    raise GameRefusal("target_outside_game")
                resolved.append(obj)
            elif isinstance(target, dict) and "stack_id" in target:
                # RULE 115/608.2b "target activated or triggered ability"
                # (ENG-26, `targeting.py`'s ``"ability"`` kind) — the item
                # itself, not a `GameObject`: an ability `StackItem` has
                # none of its own (`.obj` is `None`), so it's named by
                # `StackItem.stack_id` instead and resolved straight to the
                # live item (`RulesEngine._stack_item_for` already accepts
                # either a `StackItem` or a `GameObject`).
                resolved.append(next(
                    (i for i in self.engine.state.stack if i.stack_id == target["stack_id"]), None
                ))
            else:
                resolved.append(target)
        return resolved

    def _resolve_target_groups(
        self, target_groups: Optional[list[list[Any]]]
    ) -> Optional[list[list[Any]]]:
        """`_resolve_targets`, per group — RULE 115.1/601.2c's per-effect
        target partitioning (`StackItem.target_groups`) for a spell/ability
        with 2+ *different* targeting effects. Only meaningful when the
        action payload explicitly groups its target picks by requirement
        (``requirements_with_targets``' order); an ordinary single-
        targeting-effect action never needs this (``target_groups`` absent,
        the plain flat ``targets`` list is all that's ever used)."""
        if not target_groups:
            return None
        return [self._resolve_targets(group) or [] for group in target_groups]

    @staticmethod
    def _describe(action: dict[str, Any]) -> str:
        name = action.get("name")
        kind = action["type"]
        return f"{kind}: {name}" if name else kind

    def _move_actors(self) -> list[Optional[str]]:
        """`move_log`-parallel actor ids, tail-aligned against `_history`."""
        n = len(self.move_log)
        tail = [entry[3] for entry in self._history[-n:]] if n else []
        return [None] * (n - len(tail)) + tail

    # -- Views ---------------------------------------------------------

    def legal_actions(self, perspective: Optional[str] = None) -> list[dict[str, Any]]:
        """`_legal_actions` with the parser's internal name literals shown as plain names (see `display_named_literals`)."""
        return display_named_literals(self._legal_actions(perspective))

    def _legal_actions(self, perspective: Optional[str] = None) -> list[dict[str, Any]]:
        """What ``perspective`` may do right now (default: the active player).

        In a multiplayer session every client asks for its own seat, so a
        non-active player is offered exactly what the engine says they may
        legally do — respond at instant speed, declare blockers — instead of
        being shown the active player's options.
        """
        state = self.engine.state
        seat = self._actor(perspective) if perspective is not None else state.active_player
        factual = state.pending_choice
        if factual and factual.get("kind") in {"physical_property_measurement", "physical_environment_measurement"}:
            if perspective is not None and perspective != _physical_choice_decider(state, factual):
                return []
            return [{"type": "choose", "free_text": True, "property": factual["property"],
                     "minimum": factual["minimum"], "maximum": factual["maximum"]}]
        # MEC-51 (RULE 724): while `perspective` controls another seat's
        # turn (or combat, during combat), they are offered *that* seat's
        # actions — priority, casting, declare-attackers, and any pending
        # choice addressed to it. Their own instant-speed responses during
        # that window are a documented simplification (not offered here).
        if perspective is not None:
            _driven = state.driving_seat_for(perspective)
            if _driven is not None:
                try:
                    seat = state.player_by_id(_driven)
                except KeyError:
                    pass
            # ...and conversely, a player whose own decisions are currently
            # routed away (their turn/combat is being controlled) is offered
            # nothing here — the controller acts for them.
            elif state.decider_for(perspective) != perspective:
                return []
        if not self._setup_complete:
            if seat.id not in self._setup_pending:
                return []  # already kept; waiting on the rest of the table
            # `bottom_count` tells the UI how many cards `keep_hand` must
            # bottom this time (0 on the very first hand, before any
            # mulligan has been taken).
            actions: list[dict[str, Any]] = []
            if self.mulligan_style != "none":
                actions.append({"type": "mulligan"})
            actions.append({"type": "keep_hand", "bottom_count": self.bottom_count_for(seat.id)})
            return actions
        pending = state.pending_choice
        if pending:
            if pending.get("kind") == "play_during_resolution":
                if perspective is None:
                    seat = state.player_by_id(pending["player_id"])
                return self.engine.resolution_play_actions(seat)
            # A choice is pending: the only legal actions are answering it —
            # one per option (a decline option maps to the `decline` action) —
            # and only for the player it's addressed to (`pending["player_id"]`).
            if perspective is not None and pending.get("player_id") not in (None, seat.id):
                return []
            actions = []
            # (falls through to the option list below)
            for opt in pending.get("options", []):
                if opt["id"] == "decline":
                    actions.append({"type": "decline"})
                else:
                    actions.append(
                        {
                            "type": "choose",
                            "option_id": opt["id"],
                            "name": opt.get("label"),
                            "instance_id": opt.get("instance_id"),
                            # RULE 701.59a: a collect-evidence pick names each card's mana value (the total is the goal).
                            **({"mana_value": opt["mana_value"]} if "mana_value" in opt else {}),
                        }
                    )
            if pending.get("kind") == "amount_payment" and pending.get("resource") == "mana":
                payer = state.player_by_id(pending["player_id"])
                if perspective is None or perspective == _physical_choice_decider(state, pending):
                    actions.extend(self.engine.mana_actions(payer))
            if pending.get('free_text'):
                # Naming a card already accepts any text through the browser
                # choice UI. Expose that parameterized action to bots too,
                # rather than restricting them to convenience suggestions.
                actions.append({'type': 'choose', 'free_text': True, 'option_id': 'Island'})
            return actions
        if self.interactive_priority and state.priority_player is not None:
            # RULE 117.1: only the player who *has* priority may act. A
            # non-holder is offered nothing at all — with one exception,
            # RULE 509.1a's declare-blockers turn-based action, which isn't
            # taken with priority (the defending player declares blocks
            # while the active player still holds it).
            if seat is not state.priority_player:
                return [
                    action
                    for action in self.engine.legal_actions(seat)
                    if action["type"] in ("declare_blockers", "declare_block_piles")
                ]
        actions = self.engine.legal_actions(seat)
        if perspective is not None and perspective != seat.id:
            # RULE 724.4/5: choose plays without learning outside-card characteristics.
            outside_ids = {obj.instance_id for obj in seat.sideboard}
            actions = [a for a in actions if a.get("instance_id") not in outside_ids]
            from ..game.sideboard import has_permission
            if has_permission(state, seat):
                actions.extend({"type": "cast_spell", "instance_id": obj.instance_id,
                                "blind_sideboard": True, "name": "Sideboard"}
                               for obj in seat.sideboard)
        return actions

    def analysis(self) -> dict[str, Any]:
        """A per-player digest of the game so far for the end-of-game review.

        Derived from `GameState.stats`: totals (cards drawn/played, mana
        produced, damage), the mana-value curve of spells cast, and mana
        produced per turn. Cheap to recompute, so it's included in every
        view and the UI surfaces it when the game ends.
        """
        state = self.engine.state
        stats = state.stats
        players = {p.id: p for p in state.players}
        per_player: dict[str, Any] = {}
        for pid, bucket in stats["players"].items():
            cmcs = bucket["spell_cmcs"]
            curve: dict[int, int] = {}
            for value in cmcs:
                curve[value] = curve.get(value, 0) + 1
            mana_per_turn: dict[int, int] = {}
            for rec in stats["timeline"]:
                if rec["player_id"] == pid and rec["kind"] == "mana":
                    mana_per_turn[rec["turn"]] = mana_per_turn.get(rec["turn"], 0) + rec["amount"]
            player = players.get(pid)
            per_player[pid] = {
                "name": player.name if player else pid,
                "is_dummy": player.is_dummy if player else False,
                "life": player.life if player else None,
                "cards_drawn": bucket["cards_drawn"],
                "lands_played": bucket["lands_played"],
                "spells_cast": bucket["spells_cast"],
                "cards_played": bucket["lands_played"] + bucket["spells_cast"],
                "mana_produced": bucket["mana_produced"],
                "damage_dealt": bucket["damage_dealt"],
                "damage_taken": bucket["damage_taken"],
                "total_cmc_played": sum(cmcs),
                "avg_cmc": round(sum(cmcs) / len(cmcs), 2) if cmcs else 0,
                "cmc_curve": curve,
                "mana_per_turn": mana_per_turn,
            }
        return {"turns": state.turn_nr, "players": per_player}

    def view(self, perspective: Optional[str] = None) -> dict[str, Any]:
        """`_view` with the parser's internal name literals shown as plain names (see `display_named_literals`)."""
        return display_named_literals(self._view(perspective))

    def _view(self, perspective: Optional[str] = None) -> dict[str, Any]:
        """Everything the UI needs to render the session after a change.

        ``perspective`` is the seat the view is *for*: its `legal_actions`
        are that player's, and every other player's hidden zones (RULE
        400.2) are redacted out of the payload rather than merely hidden by
        the client — the opponent's hand never leaves the server. ``None``
        (solo modes, and the observer view via `observer_view`) keeps the
        full, unredacted state.
        """
        # Refresh derived characteristics so the serialized board (P/T, types,
        # granted keywords, per-object trace) reflects the current layer stack
        # (RULE 613) even if nothing triggered an SBA since the last change.
        self.engine.recompute_continuous_effects()
        state_dict = self.engine.state.to_dict()
        # Lobby-free banner colours (`self._banner_colors`, Solo vs. Bots) —
        # cosmetic only, so stamped straight onto the already-built player
        # dicts rather than threaded through `Player.to_dict()`. A no-op
        # (empty dict) for every session with a real lobby.
        if self._banner_colors:
            for p in state_dict.get("players", []):
                color = self._banner_colors.get(p.get("id"))
                if color:
                    p["banner_color"] = color
        top_visible = {
            p.id: may_look_at_top_of_library(p, self.engine.state)
            for p in self.engine.state.players
        }
        # "Mana-Potenzial" (`game/mana_potential.py`): computed only for
        # seats whose hand this view isn't hiding — RULE 400.2 also covers
        # a hand-derived number (Spirit Guide's contribution to open
        # potential), not just the hand array itself. ``None`` (solo
        # modes, and `view()`'s own pre-redaction call from
        # `observer_view`) means every real player qualifies.
        visible_ids = (
            {p.id for p in self.engine.state.players if not p.is_dummy}
            if perspective is None
            else {perspective}
        )
        mana_potential_view = {
            pid: mana_potential.player_summary(self.engine, self.engine.state.player_by_id(pid))
            for pid in visible_ids
        }
        _annotate_castable(state_dict, self.engine, visible_ids)
        # MEC-51 (RULE 724): the seat `perspective` is currently entitled to
        # drive — their own, or another player's whose turn/combat they
        # control. The frontend swaps `perspective` → `acting_as` for every
        # "is it me to act" check (turn, priority, pending choice).
        acting_as = perspective
        from ..game.emblem_permissions import publicly_revealed_hand_ids
        reveal_hands: set[str] = publicly_revealed_hand_ids(self.engine.state)
        choice_decider: Optional[str] = None
        if perspective is not None:
            driven = self.engine.state.driving_seat_for(perspective)
            if driven is not None:
                acting_as = driven
                reveal_hands.add(driven)
            # MEC-51b: the Word of Command caster sees the target's hand
            # while picking a card from it (RULE 721.2).
            woc = self.engine.state.word_of_command
            if woc and woc.get("controller_id") == perspective and woc.get("target_id"):
                reveal_hands.add(woc["target_id"])
            pc = state_dict.get("pending_choice")
            if pc and pc.get("player_id"):
                choice_decider = _physical_choice_decider(self.engine.state, pc)
        if perspective is not None:
            _redact_hidden_zones(
                state_dict, perspective, top_visible,
                also_visible_hand_ids=reveal_hands,
                choice_decider_id=choice_decider,
                resolution_visible_hand_ids=_resolution_visible_hand_ids(self.engine.state, perspective),
                resolution_visible_library_ids=_resolution_visible_library_ids(self.engine.state, perspective),
            )
        actions = self.legal_actions(perspective)
        pc = state_dict.get("pending_choice")
        if pc and pc.get("kind") == "play_during_resolution":
            # The choice words its own decline ("Auf die Hand nehmen" for a discover: RULE 701.57a, not casting it
            # takes the card into the hand), so the board never shows a bare "Decline" for it.
            decline_label = next((o.get("label") for o in pc.get("options") or [] if o.get("id") == "decline"), None)
            state_dict["pending_choice"] = {**pc, "options": [
                {"id": "decline" if action["type"] == "decline" else f"play-{index}",
                 "label": action.get("mode_description") or action.get("name") or decline_label or "Decline",
                 "instance_id": action.get("instance_id"), "action": action}
                for index, action in enumerate(actions)
            ]}
        if pc and pc.get("kind") == "proliferate":
            from copy import deepcopy
            from .smart_bot2.counters import recommended_recipients
            pc = deepcopy(pc)
            state_dict["pending_choice"] = pc
            pc["recommended_ids"] = recommended_recipients(
                {"state": state_dict, "pending_choice": pc}, pc["player_id"])
        return {
            "session_id": self.id,
            "mode": self.mode,
            "perspective": perspective,
            "acting_as": acting_as,
            "state": state_dict,
            "legal_actions": actions,
            # Public actions/life changes only; no drawn-card identities.
            "turn_facts": {
                "spells_cast": dict(self.engine.state.spells_cast_this_turn),
                "life_gained": dict(self.engine.state.life_gained_this_turn),
                "life_lost": dict(self.engine.state.life_lost_this_turn),
                "lands_entered": dict(self.engine.state.lands_entered_this_turn),
            },
            "pending_choice": state_dict.get("pending_choice"),
            # Policy diagnostics contain own private choices: only this seat.
            "bot_decision": getattr(self, "_smart2_memory", {}).get(perspective, {}).get("trace") if perspective else None,
            # PLR-6: the caller's own in-progress, not-yet-submitted UI
            # selection (`set_ui_draft`) — never anyone else's, though
            # there's no RULE 400.2 secrecy concern either way, since a
            # targeting/block draft isn't hidden game information.
            "ui_draft": (
                self._ui_drafts.get(perspective)
                if perspective is not None
                else next(iter(self._ui_drafts.values()), None)
            ),
            "can_rewind": self.can_rewind,
            # Not hidden information (RULE 400.2 doesn't apply — a real
            # table can see how many take-backs everyone still has), so
            # the whole per-seat budget is shown, not just the caller's own.
            "takebacks_remaining": dict(self.takebacks_remaining),
            "move_log": list(self.move_log),
            "table_messages": self.table_feed.view(),
            # VIS-5: which player made each `move_log` entry, so a shared
            # board can build a short "Bob hat X gespielt" feed instead of
            # making everyone read the anonymous "Verlauf" list. Aligned
            # from the *tail* — `_history` and `move_log` are always
            # appended/trimmed together (`apply_action`/`concede`/`rewind`/
            # `take_back`), it's only `_history`'s *head* that `MAX_HISTORY`
            # ever drops, so the most recent entries stay lined up even once
            # the two lists' lengths diverge. `None` for an entry with no
            # actor (`_apply_advance_to_decision`'s own "advance_step" steps)
            # or one old enough to have fallen off `_history` already.
            "move_actors": self._move_actors(),
            # Every static ability in play, for the UI's optional layer panel.
            "static_effects": continuous.active_static_abilities(self.engine.state),
            # RULE 603.7 delayed triggered abilities armed but not yet fired
            # ("at the beginning of your next upkeep/the next end step, …"),
            # for the UI's "planned" panel (Ephemerate's Rebound/Marchesa's
            # counter-death return/Sneak Attack's delayed sacrifice-shaped).
            "delayed_triggers": [dt.to_dict() for dt in self.engine.state.delayed_triggers],
            # Recurring player-scoped triggers armed for a bounded duration
            # (Nuka-Nuke Launcher's "until the end of defending player's
            # next turn, ..."), same "planned" panel as delayed_triggers.
            "temporary_player_triggers": [
                t.to_dict() for t in self.engine.state.temporary_player_triggers
            ],
            # Which players currently have a "play with the top card of your
            # library revealed"-shaped permission active (Oracle of Mul
            # Daya/Glarb, Calamity's Augur-shaped, `game/top_library.py`) —
            # the board only renders a player's own top-of-library card when
            # this is true for them; whether it's actually playable/castable
            # from there is conveyed the ordinary way, through
            # ``legal_actions``' per-instance offers.
            "top_library_visible": top_visible,
            # "Mana-Potenzial": {player_id: {"open": {...}, "used": {...}}}
            # (WUBRGC each) — only for seats this view isn't hiding, see
            # above. `castable` (the per-hand-card highlight flag) is
            # embedded directly on each hand-card dict in ``state`` instead
            # (`_annotate_castable`), since it's naturally already
            # redacted-or-not by the same mechanism as the hand itself.
            "mana_potential": mana_potential_view,
            # RULE 117, shared games only: who holds priority right now, who
            # has already passed in this round, and whether priority is
            # played out at all (a solo session auto-drains and never has a
            # holder to show). The board reads this to say "du bist dran" /
            # "warte auf X" and to drive the auto-pass countdown.
            "priority": {
                "interactive": self.interactive_priority,
                "player_id": (
                    self.engine.state.priority_player.id
                    if self.engine.state.priority_player
                    else None
                ),
                "passed": sorted(self.engine.state.priority_passed),
                # The board arms its per-priority countdown/progress-bar with
                # this (seconds); 0 turns it off. Sent for every session so
                # the same client code covers solo modes too, though only an
                # `interactive` one ever actually runs it.
                "timer_seconds": self.spell_timer_seconds,
                # VIS-12: every seat's armed yield and standing stops, public
                # on purpose — the table sees who is passing the turn and
                # where each player asked to be stopped.
                "yields": {
                    pid: y["mode"]
                    for pid, y in self._yields.items()
                    if y["turn"] == self.engine.state.internal_turn.number
                },
                "stops": {pid: dict(s) for pid, s in self._stops.items()},
                # VIS-12: the next step anyone will get priority in, so the
                # "Pass" button can say where passing leads.
                "next_step": self.engine.next_priority_step(),
            },
            "setup": {
                "complete": self._setup_complete,
                "mulligan_style": self.mulligan_style,
                # This seat's own mulligan count (how many it has taken —
                # solo modes have only one seat). Not the same as
                # `bottom_count` once `next7` exists: London bottoms one
                # card per mulligan, `next7` never bottoms any.
                "mulligan_count": self.mulligan_count_for(
                    perspective if perspective is not None else self.engine.state.active_player.id
                ),
                # How many cards this seat's `keep_hand` must bottom right now.
                "bottom_count": self.bottom_count_for(
                    perspective if perspective is not None else self.engine.state.active_player.id
                ),
                # How big a hand the *next* mulligan would draw — the starting
                # hand everywhere except ``vancouver``, which pays for each
                # mulligan by drawing one card fewer instead of bottoming.
                "next_hand_size": self.hand_size_after_mulligans(
                    perspective if perspective is not None else self.engine.state.active_player.id
                ),
                "draw_first": self._draw_first,
                # Who the table is still waiting on, so a player who has
                # already kept sees "waiting for X" instead of a dead screen.
                "waiting_for": sorted(self._setup_pending),
            },
            "analysis": self.analysis(),
        }

    def observer_view(self) -> dict[str, Any]:
        """A spectator's view: the public board, nobody's hand (RULE 400.2).

        Built by redacting against a seat that doesn't exist, so *every*
        player's hidden zones are stripped — an observer is not a player and
        has no hand of their own to be shown. `legal_actions` is empty for
        the same reason: watching is not playing.
        """
        view = self.view()
        from ..game.emblem_permissions import publicly_revealed_hand_ids
        _redact_hidden_zones(view["state"], perspective=None,
                             also_visible_hand_ids=publicly_revealed_hand_ids(self.engine.state),
                             resolution_visible_hand_ids=_resolution_visible_hand_ids(self.engine.state, None),
                             resolution_visible_library_ids=_resolution_visible_library_ids(self.engine.state, None))
        view["perspective"] = None
        view["observer"] = True
        view["legal_actions"] = []
        # RULE 400.2: a spectator gets nobody's hand, so no hand-derived
        # potential numbers either (see `_annotate_castable`'s own note).
        view["mana_potential"] = {}
        view["pending_choice"] = view["state"].get("pending_choice")
        return view


#: `GameSession.owner` of an anonymous visitor's session is `anon:<digest of the server-issued
#: anonymous id>` (PLR-18, `api/viewer.py`). A player uuid never has this shape, so the two
#: owner namespaces cannot collide, and a lobby session (`owner is None`) is in neither.
ANONYMOUS_OWNER_PREFIX = "anon:"


def is_anonymous_owner(owner: Optional[str]) -> bool:
    return bool(owner) and owner.startswith(ANONYMOUS_OWNER_PREFIX)


class GameSessionManager:
    """In-memory registry of active game sessions (single process).

    BUG-43: bounded. ``get`` counts as access; `sweep` drops sessions idle
    past ``ttl_seconds`` and creating one past ``max_sessions`` evicts the
    least recently used. Sessions in ``protected`` (a lobby table's, see
    `set_protected_provider`) are never evicted: they leave with their table.
    """

    def __init__(
        self,
        *,
        ttl_seconds: Optional[float] = None,
        max_sessions: Optional[int] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._sessions: dict[str, GameSession] = {}
        self._last_access: dict[str, float] = {}
        self._ttl = config.GAME_SESSION_TTL_SECONDS if ttl_seconds is None else ttl_seconds
        self._max = config.GAME_SESSION_MAX if max_sessions is None else max_sessions
        self._clock = clock
        self._protected: Callable[[], set[str]] = set

    def set_protected_provider(self, provider: Callable[[], set[str]]) -> None:
        """Register the callable naming session ids that must not be evicted."""
        self._protected = provider

    def _register(self, session: GameSession) -> None:
        self._sessions[session.id] = session
        self._last_access[session.id] = self._clock()
        self._enforce_anonymous_caps(session)
        self._enforce_cap(keep=session.id)

    def _enforce_anonymous_caps(self, session: GameSession) -> None:
        """PLR-18: an anonymous id / all anonymous ids together may only hold so many sessions.

        The oldest anonymous session is dropped first, so a visitor who rotates the anonymous
        cookie can neither pile up memory nor push an account's session out.
        """
        if not is_anonymous_owner(session.owner):
            return
        anonymous = [sid for sid, s in self._sessions.items() if is_anonymous_owner(s.owner)]
        oldest_first = sorted(anonymous, key=self._last_access.__getitem__)
        mine = [sid for sid in oldest_first if self._sessions[sid].owner == session.owner]
        for sid in mine[: max(0, len(mine) - config.ANON_SESSION_MAX_PER_OWNER)]:
            self.remove(sid)
        anonymous = [sid for sid in oldest_first if sid in self._sessions]
        for sid in anonymous[: max(0, len(anonymous) - config.ANON_SESSION_MAX_TOTAL)]:
            self.remove(sid)

    def _enforce_cap(self, keep: str) -> None:
        """Evict least-recently-used unprotected sessions until under the cap."""
        if len(self._sessions) <= self._max:
            return
        protected = self._protected() | {keep}
        # Anonymous sessions go before any account's (PLR-18), each group oldest first.
        by_age = sorted(
            self._last_access,
            key=lambda sid: (not is_anonymous_owner(self._sessions[sid].owner), self._last_access[sid]),
        )
        for session_id in by_age:
            if len(self._sessions) <= self._max:
                break
            if session_id not in protected:
                self.remove(session_id)

    def sweep(self) -> int:
        """Drop unprotected sessions idle past the TTL; returns how many."""
        cutoff = self._clock() - self._ttl
        protected = self._protected()
        stale = [
            sid for sid, seen in self._last_access.items() if seen <= cutoff and sid not in protected
        ]
        for sid in stale:
            self.remove(sid)
        return len(stale)

    def __len__(self) -> int:
        return len(self._sessions)

    def create_goldfish(
        self,
        library: list[Card],
        commanders: Optional[list[Card]] = None,
        player_name: str = FALLBACK_PLAYER_NAME,
        starting_life: int = 40,
        starting_hand: int = 7,
        mulligan_style: str = "london",
        game_format: Optional[str] = None,
        sideboard: Optional[list[Card]] = None,
        owner: Optional[str] = None,
    ) -> GameSession:
        engine = build_goldfish_engine(
            library, commanders, player_name, starting_life, starting_hand,
            with_dummy=True, game_format=game_format, sideboard=sideboard,
        )
        session = GameSession(
            engine,
            mode=GOLDFISH,
            starting_hand=starting_hand,
            require_setup=True,
            mulligan_style=mulligan_style,
        )
        session.owner = owner
        self._register(session)
        return session

    def create_replay(
        self, descriptor: dict[str, Any], loader: Any, owner: Optional[str] = None, *, lookup_printing=None
    ) -> GameSession:
        """Build a Replay/puzzle session from a descriptor (blank or loaded).

        Unlike goldfish there is no mulligan/setup gate and no auto-started
        turn — the board is given. ``loader`` is stashed on the session so
        `edit_add_object` can resolve card names on demand.
        """
        engine = replay.build_replay_engine(descriptor, loader, lookup_printing)
        session = GameSession(engine, mode=REPLAY, require_setup=False)
        session._loader = loader
        session.owner = owner
        self._register(session)
        return session

    def create_multiplayer(
        self,
        seats: list[dict[str, Any]],
        starting_life: int = 40,
        starting_hand: int = 7,
        mulligan_style: str = "london",
        takebacks_per_player: int = 0,
        spell_timer_seconds: Optional[float] = None,
        game_format: Optional[str] = None,
        archenemy_id: Optional[str] = None,
        owner: Optional[str] = None,
        *,
        keep_history: bool = True,
    ) -> GameSession:
        """Start an N-real-player game (UC4), one seat per human.

        ``seats`` is `build_multiplayer_engine`'s shape; seat order is turn
        order. Every seat mulligans for itself before play begins, so the
        session starts in the setup phase with all of them pending.
        """
        if len(seats) < 2:
            raise MultiplayerNotImplementedError("a multiplayer game needs at least two seats")
        engine = build_multiplayer_engine(
            seats, starting_life, starting_hand, game_format=game_format, archenemy_id=archenemy_id
        )
        session = GameSession(
            engine,
            mode=MULTIPLAYER,
            starting_hand=starting_hand,
            require_setup=True,
            mulligan_style=mulligan_style,
            takebacks_per_player=takebacks_per_player,
            spell_timer_seconds=spell_timer_seconds,
            keep_history=keep_history,
        )
        session.owner = owner
        # Unordered own-deck knowledge, copied from setup inputs rather than
        # read from live libraries. Bots never receive draw order or opponents' decks.
        session._bot_decklists = {
            str(seat['player_id']): {'cards': sorted(seat['library'], key=lambda card: card.id),
                                    'commanders': sorted(seat.get('commanders') or [], key=lambda card: card.id),
                                    'archetypes': tuple(seat.get('archetypes') or ())}
            for seat in seats
        }
        self._register(session)
        return session

    def get(self, session_id: str) -> GameSession:
        session = self._sessions.get(session_id)
        if session is None:
            raise KeyError(session_id)
        self._last_access[session_id] = self._clock()
        return session

    def get_owned(self, session_id: str, owner: str) -> GameSession:
        """`get`, but only for the account that started the session (PLR-9b).

        A foreign or ownerless session raises `KeyError` exactly like an unknown id, and a
        refused lookup does not count as access (it must not keep somebody else's session alive).
        """
        session = self._sessions.get(session_id)
        if session is None or not owner or session.owner != owner:
            raise KeyError(session_id)
        self._last_access[session_id] = self._clock()
        return session

    def remove_owned_by(self, owner: str) -> int:
        """Drop the unprotected sessions ``owner`` started (account deletion, PLR-9d).

        A lobby table's session is protected and leaves with its table; the sweeper frees the seat."""
        if not owner:
            return 0
        protected = self._protected()
        mine = [sid for sid, s in self._sessions.items() if s.owner == owner and sid not in protected]
        for sid in mine:
            self.remove(sid)
        return len(mine)

    def remove(self, session_id: str) -> bool:
        self._last_access.pop(session_id, None)
        return self._sessions.pop(session_id, None) is not None
