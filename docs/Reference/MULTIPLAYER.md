# Multiplayer and Solo

Architecture and invariants for two- to four-player tables (`MIN_SEATS`/`MAX_SEATS`
in `services/lobby.py`; four is a UI-readability limit, the engine is N-player) and
Solo vs. bots. Files: `services/lobby.py`, `api/multiplayer.py`,
`api/multiplayer_ws.py`, `api/solo.py`, `services/game_session.py`,
`frontend/src/js/multiplayerView.js`, `lobbySocket.js`, `soloView.js`,
`gameBoardView.js` (driven through an injected transport).

## Layers

- `services/lobby.py` is **rules-free** (people and tables: presence state,
  seats, deck picks, mulligan style, per-seat accept). `services/game_session.py`
  is the game (one `GameEngine`). `api/multiplayer.py` is the only bridge: it
  resolves each seat's deck like `api/game.py` (same `expand_entries`, same
  legality gate) and hands `Lobby.start()` a session id. A deck pick is checked against the
  picking account's read access (PLR-9b) and snapshotted into the seat (`Seat.deck_snapshot`,
  never serialized); `start` and the MCP `/api/mcp-seat/deck` read that snapshot, never the deck
  store, so opponents and the MCP client gain no access to a private deck.
- A session is *shared* because: actions carry an actor
  (`apply_action(action, actor_id=...)`); `view(perspective=...)` redacts hidden
  zones server-side (RULE 400.2; `observer_view()` hides everyone's); `/ws/lobby`
  is presence and push channel and sends each participant their own view; and
  priority is played out for real. The `/ws/lobby` handshake is vetted by the
  request guard (foreign `Origin` or `Host` closes 1008; absent `Origin` =
  non-browser, accepted; see OPERATIONS.md).
- External MCP-controlled bot seats use a host-issued seat token, redacted views
  and the same action/priority checks as other seats. A silent client falls back
  to Smart Bot and can reclaim the seat by reconnecting. Setup, token API and
  the optional stdio adapter are documented in [MCP.md](MCP.md).
- `Seat.banner_color` is cosmetic, lives in the lobby (Setup shows it before a
  game), reaches the board via `seatStatus`; palette derived in `bannerColors.js`.
- Table feed (`services/table_feed.py`): quick/custom emoji reactions plus
  engine-event announcements, no priority passes; `view()` carries the latest
  200 entries. Emotes never advance gameplay or drive bots. Public reveals
  include a face snapshot captured before the card can leave its zone, for
  feed thumbnails and the shared board's dismissible side popup (VIS-17).
- `models/game/public_knowledge.py` stores public observations in `GameState`,
  independently of rules permissions to look at hidden zones. Views expose
  `state.known_cards` with exact library positions; redaction keeps these cards
  in otherwise hidden hands/libraries for seats and observers. Exact zone visits
  and order-preserving removals let a revealed library card remain known in
  hand. Shuffles (including unchanged permutations), private ordering choices,
  unknown library insertions/reorders and later zone visits discard stale
  associations. Clones/undo retain knowledge without shared mutable state;
  private look-at choices never create public observations.
- Concession and committed player losses apply RULE 800.4a immediately: owned
  objects leave, control effects end, departed-controller abilities/copies
  cease, and remaining controlled objects are exiled. Priority passes to the
  next living seat. Resolved control effects retain their original controller
  and duration separately from ownership; Aura control is recomputed after
  removal. Session history holds independent pre-concession snapshots for
  review/rewind, including terminal games; the live board is cleaned immediately.
  `GameState.pending_leave_ids` remains empty for snapshot compatibility.

## Priority (RULE 117)

- Opt-in per session (`GameSession.interactive_priority`, on only for
  `MULTIPLAYER`; engine flag `GameEngine.interactive_priority`). Off, `_run_step`
  auto-drains the stack and every solo path is untouched.
- On, a step only puts triggers on the stack and the active player holds priority.
  `GameSession._pass_priority` drives `GameEngine.pass_priority(player)` (APNAP
  round, resolve the top once everyone passed); the session itself ends the step
  when all pass on an empty stack (RULE 117.4, `_advance_to_priority_window`).
- **No "advance the turn" action in a shared game**: `advance_step` is refused,
  the primary button is "Passen".
- Only the priority holder may act, enforced in `_dispatch` (not just filtered from
  `legal_actions`) — except RULE 509.1a declare-blockers, which the defender takes
  while the attacker holds priority; "no blocks" is an empty `assignments` list.
- A pending choice is answered only by its decider (the named player, or the player
  controlling them, RULE 724): `_dispatch` refuses `choose`/`decline` from any other
  seat with `choice_not_your_pick`, so a spell's controller cannot answer an
  "unless ... has ~ deal N damage to them" punisher for its victim (RULE 608.2d).

- The shared board stages editable attacker picks locally. Confirmation sends
  `declare_attackers` with `declarations: [{instance_id, defender,
  pay_attack_tax}]` as one batch, preserving each creature's defender.
  Legacy `instance_ids` plus a common `defender` remain accepted. Invalid or
  duplicate batch entries fail before declaration; the session rollback
  preserves the previous position.

## Solo bot updates

One action per response: human POSTs return before bots answer; each following GET
applies at most one bot action. The board polls once per second while
`bot_action_pending`. Human priority is never passed server-side.

## Take-backs

`GameSession.take_back`: table-configured (`LobbyGame.takebacks_per_player`),
RULE-free undo, legal regardless of priority, scoped to the caller's own last
`_history` entry (which also discards later opponent actions). Not `rewind`
(solo-only). Slice `_history` and `move_log` by tail-relative depth, never an
absolute index: `_history` drops old entries past `MAX_HISTORY`, `move_log` does
not.

## Presence, reconnects, timers

- **Identity is the signed-in account (PLR-9c).** `LobbyPlayer.player_uuid` is the verified
  account id (never serialized); the lobby name is the account name. `Lobby.connect(player_uuid, name)`
  is the only reconnect path: no name, client token or per-seat secret finds a seat. Lobby/seat ids
  stay public handles, so every multiplayer REST route (incl. `game_view`, `ui-draft`,
  `replay-export`, bug reports for a table) requires the session account to own the named
  `player_id` (`api/multiplayer._authenticate`, 403 otherwise; never reassigned). MCP seats keep
  their own seat token, bots act server-side.
- **`/ws/lobby` handshake.** Session cookie checked at upgrade (`api/auth.websocket_context`) and
  exact `Origin` by the request guard; then a mandatory first frame `{"type":"auth","tab_id"?,
  "csrf_token"?}` within `AUTH_FRAME_TIMEOUT_SECONDS`, before any lobby/game data is sent. Failures
  send `{"type":"disconnected","reason":…}` and close 1008 (`unauthenticated`, `auth_required`,
  `parallel_session`, `lobby_full`). Limits: `MAX_PENDING_SOCKETS` pre-handshake sockets,
  `WS_MAX_MESSAGE_CHARS`, `WS_RATE_LIMIT_MESSAGES` per `WS_RATE_WINDOW_SECONDS` (`rate_limited`),
  no compression. The session is re-checked per frame and by `sweep_once`
  (`AccountStore.session_valid`, non-sliding): logout/expiry/disablement/deletion close the socket
  with `session_ended` and the usual disconnect grace applies; re-login within it resumes the seat.
- **Single-session lock** (`LobbyConnectionManager.admit`). One live socket per account. The
  server issues `tab_id` (bound to account + session digest; the client keeps it in
  `sessionStorage`, `playerIdentity.js`). A live socket is replaced only when silent past
  `SOCKET_STALE_SECONDS`, or when the same server-bound `tab_id` reconnects and the old socket fails
  a liveness probe (`liveness` → `alive`, `LIVENESS_PROBE_TIMEOUT_SECONDS`) = a refresh before the
  server saw the close. Any other second socket (other tab, copied `sessionStorage` while the
  original answers, guessed/missing id, another session) gets `parallel_session` (frontend: "Blockiert
  aufgrund paralleler Session", no retry; revisiting the tab tries once). A blocked tab
  (`blockedReason` in `multiplayerView.js`) renders only that message: no lobby lists, create-game or
  join forms (PLR-9e). The stale pre-account `mtg_client_token` cookie is expired on every page load
  (`cookies.js` `expireLegacyCookies`). After a browser restart the
  own stale socket blocks for up to the stale window. REST and Solo are not blocked.
- A lost socket does not forfeit: a grace period
  (`MTG_MULTIPLAYER_DISCONNECT_GRACE`, 90s) with `pass_for_absent_players`, then
  concede. A priority holder silent past `MTG_MULTIPLAYER_IDLE_TIMEOUT` (120s) has
  the socket closed. Both swept once a second by `api/multiplayer_ws.sweep_once`.
- A resolving choice suspends client priority even when its details are redacted
  to `waiting_on_choice`. Auto-skip, countdown and manual passing must all wait
  for the choosing player; the retained priority marker is not an action offer.
- Client countdown (`gameBoardView.js` `autoPassArmed`/`railTimerHtml`,
  `reactTimerSuppressedHere()`) runs when this client holds priority on another
  player's turn, or with something on the stack, or in passive upkeep/draw/end
  steps; suppressed in your own main phases and combat. Auto-passes at zero; any
  board interaction cancels it. Length is a server setting:
  `config.MULTIPLAYER_SPELL_TIMER_SECONDS` (20s, 0 = off), per-table override
  `LobbyGame.spell_timer_seconds` (`view()["priority"]["timer_seconds"]`).
- **Yields (VIS-12)** live on the server: `set_yield` arms a one-shot yield
  (`GameSession._yields`, `view()["priority"]["yields"]`); `_auto_pass_followups`
  passes the seat's windows for the rest of an opponent's turn (`turn`) or, on
  your turn, up to the end step (`end_step`). Never passes with another player's
  item on the stack or a `pending_choice`; cancelled by any real action or
  take-back. `set_stops` keeps standing stops per step. Both opt-in per seat.
  Keys: Space = pass, Enter = pass this turn, E = skip to end step.
