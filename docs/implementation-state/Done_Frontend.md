# Frontend — Done

**Catalogue** (organized by app area/feature, not by date): completed
frontend work and *why it was built that way*. Open work lives in
[BACKLOG.md](BACKLOG.md), under `VIS` and the other categories.

Entry headings are stable — a `Done_Frontend.md "<entry>"` reference from
the code lands here (Ctrl+F/grep the exact phrase). Entries written before
2026-07-27 cite a `ToDo_Frontend.md`/`ToDo_Backend.md` that no longer
exists; both were merged into `BACKLOG.md`, and those mentions have been
repointed there.

Delivered fixes and separate scope boundaries are distinguished below. A
backend modeled/authored verdict does not establish that an excluded UI path
or interaction redesign has been delivered.

## Singleplay with global decks

- The frontend reads the backend mode before mounting views. Singleplay uses the
  fixed Offline name, hides profile/multiplayer/sleeve controls and skips player
  assets and favorite-deck requests. Global deck creation and editing are retained;
  Goldfish and Solo use the shared deck list.
- Browser coverage checks deck creation, editing, reload persistence, both deck
  pickers and absence of player-store requests.

## Custom table emoji reactions

- The “☺️＋” chat button opens a click-only emoji palette with six categories:
  faces, gestures/people, nature, food, games/objects and symbols/flags. Each
  category offers a scrollable emoji grid; clicking sends directly and closes
  the palette on success. The five quick reactions remain available.
- No text input or OS keyboard is involved. Category controls have accessible
  labels and selected state; Escape closes the palette and restores focus.
- Unicode sequences use the existing bounded, server-validated emote channel;
  observers receive reactions but cannot send. Service/API tests cover composed
  emoji and invalid input. Chromium verifies category selection and click-send.

## Static effects inspection modal

- A button in the rail controls (the former layout-selection position) opens
  one shared static-effects/layer-trace modal,
  replacing the battlefield checkbox and repeated inline panels. Existing active
  effects, per-permanent derivations and cost adjustments remain available.
- Close with × or Escape; move aside and restore with the existing modal controls.
  Aside mode permits board interaction. Contents refresh with the game view;
  opening is session-local and resets for a new game.

## Player board layout and commander damage (VIS-18, VIS-19, VIS-20)

- Upper player boards mirror hand and battlefield row order: hand first,
  lands/noncreature permanents next, creatures nearest the table center.
  Upper side columns and banner contents also reverse so player identity faces
  the table center. Boards stretch to the table row height and upper battlefield
  columns anchor to the center-facing bottom edge, even with taller side zones.
  Names center across the full banner independently of fold
  controls. Two- and three-row configurations preserve upright card art. The upper row
  follows pod placement at wide viewports and the upper half of stacked boards
  below the pod breakpoint, independently of the local player's identity.
- Player banners occupy the library/command side column, allowing the main
  battlefield/hand area to start at the top of the board. Identity, life, mana
  and counters wrap within that column; pass and yield buttons sit directly
  below the phase display in the upper-left rail; changing sides
  moves the banner together with its zones. The layout control cycles through
  banner/inner zones, banner/outer zones, more battlefield/inner zones and more
  battlefield/outer zones. Selection lives in Settings with four small schematic
  previews; changes persist and update mounted boards immediately. Banner mode restores the
  full-width player header; more battlefield uses the side-column banner.
  Empty battlefields retain a 7.5rem minimum height. Command zones omit their
  visible heading (retaining an accessible label); empty command zones display
  a sleeve/card-back placeholder matching hidden opponent hand cards.
  Player info boxes use automatic height in banner mode and a fixed 7.5rem
  height in battlefield mode. Compact boxes read from table center outward:
  centered name, life, a shared mana/potential row, then turn/priority side by
  side, followed outward by yield status (to end step / passing the turn);
  upper boxes mirror this order. Excess stats scroll, and centered player names remain on one line with ellipsis and
  their full text in a tooltip. Player-board folding has been removed; pass/yield remain under the phase
  display in every layout.
- Each commander-damage entry visibly names its source commander and supports
  the existing card hover preview. Publicly visible source objects supply the
  owner's name; otherwise the source instance ID distinguishes entries. Partner
  sources retain independent values and the existing lethal-damage highlight.
- Chromium verified four-player upper/lower placement, two/three battlefield rows,
  four-mode cycle, mirrored zone sides, pod/stacked and narrow layouts, distinct commander
  sources and lethal damage. Existing menu, damage display and attack-line checks
  also pass, including the life-total endpoint after moving the banner.

## Combat damage division dialog (MEC-186)

- The board answers a `combat_damage_division` choice with a dialog (`gameBoard/choices.js`, `bd.combatDamage.*` de/en):
  one number field per legal recipient with its lethal amount, a running total, client-side checks for the total and
  the trample floor, and a "Default division" button that sends `auto`. Names and keys are escaped. Tests in
  `frontend/tests/test_board_smoke.py` (4 new: typed division dealt, trample refused then accepted, default sends
  `auto`, escaping), run headless against a real engine session.

## Block declarations made by a chooser (VIS-27)

- RULE 509.1 with MEC-182's block chooser (Odric, Master Tactician; Brutal Hordechief; Invasion Plans): the board's
  block panel (`gameBoardView.js` `blockOfferGroups` / `blockerSectionHtml` / `submitBlocks`) groups the
  `declare_blockers` offers by `player_id` into one section with its own confirm and reset buttons per defender, and
  sends one declaration per defender with that `player_id`. Block tax and life costs are summed per declaration. A
  section disappears once its declaration is accepted, while the other defenders' draft picks are kept.
- The heading names the defender ("Blocker für {name} festlegen") when the seat declares for someone else or for several
  defenders, with a chooser hint (`bd.block.declareHeadingFor`, `bd.block.hintChooser`, de/en). The ordinary
  single-defender panel is unchanged. The draft stays keyed by blocker instance id, which is unique across defenders.
- Verified in headless Chromium against a real engine and `GameSession` (3-player chooser for two defenders, 1v1
  attacker as chooser, defender with no panel); tests in `frontend/tests/test_board_smoke.py` (4 new). Not driven
  through a live server with the Solo bot loop. Left open: the row label "blockt" is hard-coded German.

## Card context menus and combat connections (VIS-16)

- Shared Goldfish, Solo, Multiplayer and Replay board: right-click a card to
  open its legal actions with spell/ability costs and existing payment controls.
  Attack selection is available both directly under the card and in the menu. Shift+F10 also opens the menu;
  Escape and clicking outside dismiss it. Cards without legal actions also open
  a menu: printed activated abilities and applicable cast/land options appear
  disabled with their costs; cards without such options show a disabled empty
  state. These informational entries never carry action payloads. Full mana-ability costs
  render their own tap symbol without an additional decorative tap prefix.
  Context menus size to their content instead of the card-action column; long
  labels wrap at the viewport edge.
- Red dashed lines connect stack targets to their source (or stack card);
  red dashed attack lines connect selected and declared attackers to the
  defender’s life total (or attacked permanent); blue dashed lines show draft
  and declared blocker assignments, including
  additional attackers blocked by one creature. Geometry follows scrolling,
  resizing and image loads; subscriptions are released on board stop/repaint.
- Creature badges display current power / (current toughness minus marked damage)
  in both board sizes. The Σ breakdown includes marked damage and the resulting
  display value alongside counters and continuous effects. Engine toughness is
  unchanged; the display restores when marked damage clears.
- Chromium verified: menu opening/dismissal, ability dispatch, target/block lines,
  damage subtraction and reset after a refreshed state.

## Hand order and playable highlights

- Own visible hands on the shared board can be reordered by drag-and-drop,
  including cards without legal actions. The local order survives view updates;
  new cards append and a new session resets it. Dropping outside the hand keeps
  the existing cast/play targeting flow.
- Green borders follow unlocked server `cast_spell`/`play_land` actions,
  including priority, phase, stack timing and alternative payment methods,
  instead of the mana-only `castable` annotation.
- Verified in Chromium: native hand drag, retained order after a view update,
  and no highlight for locked or absent actions.

## Game audio

- Optional synthesized Web Audio effects in the shared board: tap/untap,
  card-draw paper shuffles, actual turn handoffs, damage impacts, activated
  abilities, land plays and spell casts. Eight spell
  type gestures combine with WUBRG motifs or a neutral colourless motif.
- Organic timbres layer filtered noise, damped material resonances, subtle
  pitch/timing variation and a short stereo room tail. Tap/untap are dry
  clicks under 30 ms without reverb; land plays use a soft tabletop contact
  and low settling resonance, and damage uses a soft low impact. Stop clears room tails.
- Cast types use distinct rhythmic/material gestures (impact, air flick,
  swell, chimes, metal strike, fanfare, double hit); colour accents trail
  quietly and room level is reduced to preserve type identity.
- Sound controls live only in Settings (enabled/volume), persist in cookies
  and share one controller across game modes. No previews or lab links in
  the application; `sound-lab.html` remains a standalone development tool.
  No downloaded audio assets;
  gesture-based startup, hidden-tab suppression and bounded voice counts.
- Confirmed-view mapping suppresses initial loads, duplicate reconnect views
  and undo. Damage statistics cover combat and noncombat together. Colours
  currently fall back to mana cost when the payload has no explicit `colors`;
  colour indicators/Devoid and intermediate taps within batched updates are
  limitations. See `frontend/README.md` for the API and data contract.
- Verified by `frontend/tests/test_game_audio.py`: real Chromium board/lab,
  preferences and event mapping; audible finite offline signals for all
  eight types × 32 colour subsets and all seven action gestures; draw counts
  and actual turn changes are distinguished from hand moves/priority passes.

## Deck Import & Backend Integration

### Server messages in the UI language (VIS-24)

- **What:** `serverError.js` `serverErrorText(detail, fallback)` decides what to show for a failed server call. It uses the view's own locale key for the code (`errors.<code>`, or `dyn.queueFull` / `dyn.ownerLimit`), otherwise the server's already-localized `message`, otherwise the code. It is used by `api.js`, Goldfisch, Solo, Replay, the board, Multiplayer and the analysis panel. `accountView` and `auth.js` fall back to the server message; `lobbySocket` passes it to `onBlocked` / `onDropped`. The two German parse errors in `parser.js` became `parser.*` keys. `i18n.js` gains `hasTranslation`. The admin page keeps its German code map.
- **Verified:** Playwright on temp data dirs in de and en (deck-save 401, game 404, WS `disconnected` frame); ESLint clean, `i18n-verify` in sync.

### Optimistic local parse + server-authoritative deck submit

- **What:** `parser.js` parses a pasted decklist client-side for instant feedback (a pending badge), then `submitDeck` posts to `POST /api/decks` and the server's response **replaces** `state.deck` — the server is always the source of truth.
- **Files:** `deckImportView.js`, `api.js`, `parser.js`

### Card data resolution & legality display

- **What:** Parsed card names resolve against the card database for mana cost/type/oracle text/P-T/images (`resolveCards`/`cardImageUrl`). Commander legality from `POST /api/decks` marks specific offending cards (❗ banned/color-identity) distinct from 🛑 "not found".
- **Files:** `api.js`, `cardImages.js`, `cardTile.js`

### Archidekt import tab

- **What:** A dedicated "Import Deck" sidebar tab (separate from the editor so a failed import doesn't dump the user into a half-populated editor) takes an Archidekt link/id via `GET /api/import/archidekt/{deckId}` and hands the result to the same `loadDeck` path a saved deck uses.
- **Files:** `importDeckView.js`, `api.js`
- **Why:** Moxfield fetch was tried and reverted twice (Cloudflare-blocked) — see Moxfield paste-import entry below for the workaround.

### Moxfield paste-import

- **What:** Since a live Moxfield fetch is Cloudflare-blocked, `parser.js`'s `parseMoxfieldExport` instead splits a pasted plain-text Moxfield export on its "SIDEBOARD:" marker. Commander detection is a real oracle-text/type-line check (`isCommanderCandidate`/`canPairAsCommanders`, mirroring the backend's Partner logic), not a text heuristic.
- **Files:** `parser.js`, `deckImportView.js`
- **Why:** An earlier textual heuristic (longest sorted suffix) was replaced same-session after a real export showed a second legendary creature right after the true commander that only a real legality check correctly excludes.

## Connection Settings & Profile

### Sidebar navigation + connection status

- **What:** Collapsible left sidebar nav (replacing old top-bar tabs) plus a header connection indicator polling `GET /api/health` every 5s, shared via pub/sub between the header and the Einstellungen status line.
- **Files:** `index.html`, `app.js`, `connectionStatus.js`

### Einstellungen tab and automatic server connection

- **What:** Backend requests use the page origin, with explicit development/deployment defaults in `settings.js`. The server-address field and cookie override are removed; stale `mtg_server_url` cookies are ignored. Connection status and "Verbindung testen" remain. Player preferences still persist device-locally in cookies.
- **Files:** `connectionSettingsView.js`, `cookies.js`, `settings.js`

### Local card-pool and combo-data updates

- **What:** Settings exposes separate controls to refresh the full Scryfall card pool and the Commander Spellbook SQLite snapshot. The latter's current source version/time and added/changed/removed variant counts are surfaced inline; the combo snapshot still remains lazy-loaded during analysis unless explicitly updated here.
- **Files:** `connectionSettingsView.js`, `api.js`

### Einstellungen ↔ Profil split (everything player-facing → Profil)

- **What:** The **Einstellungen** header tab provides backend connection tests,
  data updates and MCP setup. Everything about the player moved to
  the **Profil** tab: player name (already there), multiplayer default
  settings + favorite decks (already there), and — newly relocated —
  the **Mehrspieler: Auto-Pass** / **Mehrspieler: Spielfeld** comfort
  toggles and the **Eigene Token-Bilder** / **Karten-Sleeves** upload
  sections. No behaviour change: same cookie keys (`settings.js`), same
  `player_assets.py` routes, same board hooks; only which of the two
  `render*(container)` views builds the markup and wires the listeners.
  `connectionSettingsView.js` dropped its `api.js` player-asset imports
  and its `view-shown` asset-refresh handler; `profileView.js` gained
  them and now also refreshes token art / sleeves on save and on
  `view-shown` alongside the favorites list.
- **Files:** `connectionSettingsView.js`, `profileView.js`
- **Why:** "Einstellungen" had grown into a catch-all; the mental model
  is now clean — *reaching the server* vs. *who you are / how you play*.

### Account panel in Profil (PLR-9a)

- **What:** `accountView.js` renders the account section at the top of **Profil**: sign in, create an account with an invitation token (also from a `#invite=` link fragment, which never reaches the server), password change, own active sessions (end any other one), invitations (create, token shown once with copy buttons, list, revoke) and sign-out/sign-out-everywhere; the header shows the signed-in name. The password meter (`passwordStrength.js`, mirrors the server's length/digit/special classes) is red/yellow/green with a text label naming what is missing; red disables submit, yellow does not; blocklisted or trivial passwords are rejected by the server with a clear message. `auth.js` holds the session state and the central `apiFetch`, which every `api.js` request and the bug-report upload now use: it sends the cookie and the session-bound `X-CSRF-Token` on unsafe methods. DE/EN `account.*` catalog keys, `account.css`, CORS `allow_credentials` limited to the loopback origin regex.
- **Why:** The session is an HttpOnly cookie, so only the CSRF token lives in page memory (nothing in `localStorage`); one wrapper avoids auditing dozens of direct `fetch` calls. Nothing else in the UI is gated by login yet; that arrives with PLR-9b/9c.
- **Files:** `auth.js`, `accountView.js`, `passwordStrength.js`, `api.js`, `bugReport.js`, `profileView.js`, `app.js`, `index.html`, `styles/account.css`, `locales/*/interface.js`
- **Verified:** Chromium against a `--localdev` backend (invitation, signup, meter classes, CSRF-protected password change, relogin, reload, two-browser session list and revoke); `eslint` clean, `i18n-verify` in sync.

### Saved decks by scope (PLR-9b)

- **What:** `savedDecksView.js` shows a Global/Private badge per deck and a login prompt when logged out. Global decks offer "Copy & edit", "Analyze deck" and "Copy to private deck" (`copySavedDeck` in `api.js`); rename and delete are hidden for them. `auth.js` refreshes the account state on a 401 from a data route. New DE/EN strings, badge style in `game-setup.css`.
- **Why:** Players can no longer edit shared decks; copying is the way to own one. Deck names stay escaped (checked with an HTML-looking name in Playwright against `--localdev`). The Goldfisch, Solo, Multiplayer and analyze pickers still show their generic load error when logged out; the explicit prompt there ships with the 9e client cutover.

### Multiplayer on the session account (PLR-9c)

- **What:** `playerIdentity.js` keeps `playerId` and the server-issued `tabId` in `sessionStorage` (no secret). `lobbySocket.js` sends the first `auth` frame with the CSRF token, answers `liveness` probes and does not retry on `parallel_session`, `unauthenticated`, `session_ended`, `auth_required` or `rate_limited` (`onBlocked`). `multiplayerView.js` shows the account name and "Blockiert aufgrund paralleler Session". Client-token and secret handling left `settings.js`, `api.js`, `bugReport.js` and `profileView.js`.
- **Why:** Identity now comes from the HttpOnly session; a refresh resumes the seat in the same tab, a second tab is visibly blocked instead of silently taking over. Verified in Playwright with two contexts on a temp data dir (blocked second tab without retries, first tab unaffected, refresh resumes, logout closes the socket); ESLint clean.

### Profil assets on the session account (PLR-16)

- **What:** `api.js` calls `/api/me/…` without a player name (all callers in Goldfisch, Solo, Multiplayer, Replay, deck import and analyze updated); `profileView.js` shows a login prompt when logged out, reloads on login changes and escapes image sources.
- **Why:** Ownership follows the account, not the Profil name. Verified in Playwright on a temp `--localdev` data dir (upload shows, a second account sees nothing and gets 404 on the image and on delete, the old name URL is 404, logged-out prompt).

### Admin page (PLR-9d)

- **What:** Static German `/admin` page (`frontend/admin/index.html`, `admin.js`, `admin.css`) with plain forms and tables: setup, admin login per request, invitations, players, global decks, update jobs with progress, audit log, recovery redemption, MFA enrolment and login, pending deletions, MCP-Token rotation. Strict CSP, all names and audit fields rendered as text, nothing in cookies or web storage. The player "Einstellungen" update and MCP-rotate buttons are gone; the hint points to `/admin`. The player account panel gained "Passwort vergessen" (recovery redemption) and account deletion with typed-name confirmation; `account.css` no longer lets `.mp-option-row` override `hidden`.
- **Why:** Admin is a separate surface, not a player tab. Verified in Playwright on a temp `--localdev` data dir (setup, XSS-named player and deck shown as text, disable/delete, global deck, job and progress, audit, no cookie or storage, player session denied).

### Deck management in two columns (PLR-18)

- **What:** `savedDecksView.js` shows "Globale Decks" and "Meine Decks" side by side (stacked at 720px and below, `saved-decks-hover.css`). Logged out, the global column works fully (view, analyze, play) and "Meine Decks" stays visible but disabled with a login hint; "Copy & edit" appears once logged in. The Global/Private badge was dropped, the column heading carries it. `deckImportView.js` disables save/update when logged out; `analyzeView.js` reloads its picker on login changes; Goldfisch/Solo pickers list global decks logged out.
- **Why:** User request: global decks usable by everyone, in their own column. Verified in Playwright on temp stores (anonymous play and isolation, escaped names, 1280px two columns, 375px stacked).

### Profil page in tabs, account name only (VIS-21, VIS-23)

- **What:** `profileView.js` is split into six tabs (reusing the `.account-tabs` look): Account-Login (login, signup, "Passwort vergessen"; logged in: account name, logout, account deletion), Sessions/Einladungen (sessions, logout-all, invitations), Passwort ändern (with the strength meter), Multiplayer-Einstellungen (the five defaults), Sleeves/Token-Bilder (token images, sleeves), Lieblingsdecks (VIS-23). The panel uses the full content width (`profile-view-panel` lifts the shared 480px `.connection-settings-panel` cap; inputs stay capped at 28rem, the favorites list at 70vh). Logged out only Account-Login is selectable, the others stay visible but disabled with a login hint and follow login changes live; the last tab is remembered in the cookie `mtg_profile_tab`. `renderAccountPanel({section})` (`ACCOUNT_SECTIONS`) draws one part per tab. The "Spielername" input and the `mtg_player_name` cookie are gone (expired once on load); views gate on `getAccountName()`, with `FALLBACK_PLAYER_NAME = 'Player'` and `displayPlayerName()` in `auth.js`. Backend: `Viewer.player_name` (`api/viewer.py`) is the account name or `FALLBACK_PLAYER_NAME` (`services/game_session.py`); Goldfisch, Solo and a blank Replay seat the human under it and ignore a client-sent name; loaded replay descriptors keep their names; `SOLO_DEFAULT_PLAYER_NAME` is removed.
- **Why:** User request 2026-11-04: one name per account, as the plan decided; "Player" without a login. Hidden panels stay in the DOM so element ids and upload wiring are unchanged. Verified in Playwright on a temp data dir (logged-out gating, signup unlocks tabs, sessions, invitations, password change, sleeve upload, MP defaults persist, remembered tab, Goldfisch shows "Player" logged out and the account name logged in, Profil panel fits at 375px); eslint clean, `i18n-verify` in sync. Tests: `tests/api/test_api_player_name.py`, `tests/api/test_api_solo.py`.

### Account cutover client residue (PLR-9e)

- **What:** A multiplayer tab blocked by `parallel_session` renders only the block message (no lobby, create-game or join forms). `cookies.js` `expireLegacyCookies` (called from `app.js`) expires the obsolete `mtg_client_token` on load.
- **Why:** Closes the PLR-9c client leftovers. Verified in Playwright against a temp data dir and a real keyed boot (`no-store` on private responses); ESLint clean.

### Simple confirmation for global-deck deletion (VIS-22)

- **What:** On `/admin`, deleting a global deck asks one `window.confirm` question, „Sind Sie sicher, dass Sie das Deck „<Name>“ von <Autor> löschen wollen?“ (empty name → „Unbenanntes Deck“, also in the deck list; empty author → „von unbekannt (angelegt am dd.mm.yyyy)“), with no typed name and no password re-entry. `POST /api/admin/decks/{id}/delete` takes an optional body (`DeckDeleteBody`, extra fields ignored so a cached old page still works); `delete-preview` also returns `author` and `created_at`. Admin auth, the 404 for non-global ids and the `deck.deleted` audit entry stay; player deletion keeps its typed-name confirmation.
- **Why:** User request 2026-11-04, prompted by 18 unnamed test-leak decks that the typed-name dialog could not confirm. Verified in Playwright on a temp data dir (cancel keeps, OK deletes). Tests: `tests/api/test_api_admin_deck_delete.py`, `tests/api/test_api_admin.py::TestGlobalDecks`.

### VIS-1: error/loading states for network calls

- **What:** Closed the ticket, which read as a broad gap but turned out to
  already be mostly covered — every tab-level fetch already had a loading
  placeholder and a `server-status warning` "Server nicht erreichbar."
  message (`savedDecksView.js`/`cachedCardsView.js`/`connectionSettingsView.js`/
  `implementationStatusView.js`), on top of the header's own global
  connected/disconnected indicator (`connectionStatus.js`, above). What was
  actually missing: a real **spinner** (every "Lädt …" placeholder was bare
  italic text, `main.css`'s `.spinner` — a small CSS ring, `prefers-reduced-
  motion`-aware — is now prefixed onto each one); and, closer to a genuine
  bug than a missing nicety, three call sites where a failed fetch was
  silently indistinguishable from a legitimate empty result, so there was
  nothing *to* retry because the UI never admitted anything had failed.
  `implementationStatusView.js`'s coverage-by-set table set its `loaded`
  latch **before** knowing the fetch had succeeded, so a single failure
  disabled every future `view-shown` retry for the rest of the page's life
  — fixed to latch only on success, plus its own inline "Erneut versuchen"
  button rather than relying on "switch tabs away and back" as an
  undocumented workaround. `analyzeView.js`/`goldfishView.js`/
  `multiplayerView.js`'s saved-deck pickers all did `savedDecks = decks ||
  []` on `listSavedDecks()` returning `null` (network failure) — collapsing
  "couldn't check" into "checked, zero decks" and (via a `savedDecks ===
  null` re-fetch guard that a `[]` no longer satisfies) permanently
  suppressing every future retry too; a `decksLoadError` flag now keeps the
  two states apart, the picker shows "— Server nicht erreichbar —" instead
  of "— keine gespeicherten Decks —", and the retry guards check the flag
  alongside `=== null`. `replayView.js`'s "add card" search modal had the
  same shape (`cardPool = cards || []`, so a failed load read as "0 Treffer"
  on every future search instead of retrying) — kept `cardPool` `null` on
  failure instead.
- **Files:** `main.css` (`.spinner`), `implementationStatusView.js`,
  `analyzeView.js`, `goldfishView.js`, `multiplayerView.js`, `replayView.js`,
  `savedDecksView.js`, `cachedCardsView.js`, `connectionSettingsView.js`,
  `profileView.js`
- **Why:** The three-deck-picker bug is the same shape three times because
  all three copy the same "load once, guard re-fetch on `=== null`" idiom
  from each other rather than sharing it — worth knowing before "fixing"
  any one of them again in isolation.

## Saved Decks Management

### Saved-deck save split: update vs. new

- **What:** "Aktualisieren" (overwrite the loaded deck, sends its id) and "Als neues speichern" (always creates a fresh deck) replace a single ambiguous "Speichern" that silently overwrote the loaded deck.
- **Files:** `deckImportView.js`

### Saved-decks list with legality badges

- **What:** "Decks verwalten" lists saved decks (`GET /api/decks`), each row lazily fetching a legality badge (`GET /api/decks/{id}/validation`) — 🛑+reasons or ✅.
- **Files:** `savedDecksView.js`

### Cube flag ("Als Cube behandeln")

- **What:** A checkbox flags a saved deck as a card pool (`isCube`) rather than a real Commander deck, skipping legality checks; the list shows a 🧊 badge and a matching Deck/Cube filter instead of the legality fetch.
- **Files:** `deckImportView.js`, `savedDecksView.js`

### VIS-2 · Rename / duplicate-as-new

- **What:** "Umbenennen" and "Duplizieren" buttons per saved-deck row, both reusing the existing `POST /api/decks/save` (rename keeps the id; duplicate sends `id: null` and an appended "(Kopie)" name) — no new backend route needed.
- **Files:** `savedDecksView.js`

## Card Display & Art

### Unsupported cards shown with a reason (PAR-168)

- **What:** Cards with the permanent Unsupported verdict show "Unsupported · <reason>" on tiles (`cardTile.js`), get an "Unsupported" filter in the cache browser (`cachedCardsView.js`) and the saved-deck badge (`savedDecksView.js`), and trigger the setup warning in `gameSetup.js` alongside unmodeled cards. DE/EN strings in `locales/{de,en}.js`. Browser-checked in both languages during the ticket.

### Card art, cache browser, and detail tiles

- **What:** Card art loads via the backend cache (`POST /api/cards/resolve` + `GET /api/cards/{id}/image`), never directly from Scryfall. "Karten-Cache" tab browses every cached card; a "Detailansicht" toggle switches deck-import lists to an image/mana-cost/oracle-text tile grid.
- **Files:** `cardImages.js`, `cachedCardsView.js`, `cardTile.js`

- **VIS-23:** Card-cache tiles underline the original sentence or clause when the parser can isolate it and it matches uniquely. When the parser can locate only the ability line, the tile underlines that line. A marked second face appears under its own name. The coverage badge tooltip retains the parser diagnostics, including fragments without a unique match.

### Global card hover preview

- **What:** One floating hover panel driven by a single delegated `document` listener; any view opts in via `data-hover-card="<name>"`.
- **Files:** `cardHoverDetail.js`

### Faithful hybrid/Phyrexian mana-cost rendering

- **What:** `renderManaCost` token-parses the raw `mana_cost_string` to render hybrid/Phyrexian/X pips faithfully instead of collapsing them, mirroring the backend's `ManaSymbol` kinds; falls back to the old flattened approximation only for cards cached before that field existed.
- **Files:** `cardTile.js`

### Oracle-text mana symbol rendering

- **What:** `renderOracleText` applies the same mana-token renderer to a card's rules text (activation costs, "Add {G}"), not just its cost line, in both the cache tile and the hover tooltip.
- **Files:** `cardTile.js`, `cardHoverDetail.js`
- **Bug fixed:** The first cut double-wrapped the mana-token regex in an extra capture group for `.split()`, which inserts every capture group into the result — duplicating each token's bare content next to its emoji (caught live via Playwright against a real card cache, fixed with a dedicated single-group split regex).

### DFC front/back board rendering

- **What:** The battlefield board shows correct art for a transformed permanent's current face, with a "peek other face" preview button (client-only, doesn't touch game state) distinct from the real `transform` action.
- **Files:** `gameBoardView.js`, `cardImages.js`, `cardHoverDetail.js`
- **Bug fixed:** `resolveImageUrl` unconditionally returned the front-face art for an already-transformed permanent because the image cache was only ever keyed by the deck's front-face name; fixed by branching on face before trusting the cache hit, and by caching a DFC's entry under both front and back names.

### Vanilla-token art via a Scryfall-sourced token library

- **What:** A "1/1 white Soldier"-shaped token an effect synthesizes inline (no catalogue ability) now shows its real printed art by default instead of a text tile, for the overwhelming majority of tokens that don't already carry an ability (Treasure/Clue/… already had this via the small hand-curated `data/tokens.json`). `scripts/build_token_art_library.py` builds `backend/mtg_analyzer/data/token_art.json` from Scryfall's `default_cards` bulk dump (filtered to `set_type == "token"` real companion sheets, dropping ad/checklist/boxed-game filler mixed into the same layout), keyed by the exact **(name, power, toughness, colors)** combination — 639 entries across 422 distinct names as of the 2026-09 build. `TokenArtLibrary.find` (`services/token_database.py`) is consulted from `synthesize_token_card` (and so every one of its call sites — `CreateTokenEffect`, copy/Incubator/Endure/populate paths — for free) and from `services/replay.py`'s `_token_card` (the Replay/Puzzle board-editor add-token form); a miss leaves the pre-existing imageless behaviour untouched.
- **Why a (name, power, toughness, colors) key, not just name:** Magic reprints the same token name at different stat lines across sets — several "Shapeshifter" tokens exist as a 1/1, a 2/2 (blue), and a 3/2, and "Spirit" has 14 distinct stat/colour combinations — so a name-only lookup would show one variant's art on every other variant.
- **Frontend wiring:** `gameBoardView.js`'s `resolveImageUrl` now tries an id-keyed lookup *before* the existing by-name `imageCache` lookup, since two different token variants sharing a display name can't both win a by-name key; `goldfishView.js`/`soloView.js`/`multiplayerView.js`'s token-art preloaders (`preloadDeckTokens`/`preloadDecksTokens`) now seed `imageCache` by the token's own id first (unique per variant) and by name only as a same-name fallback + `cardImages.js` tooltip-cache key. Multiplayer additionally preloads every seat's producible tokens now, not just the client's own deck's (mirroring the existing VIS-6 all-seats card-art preload).
- **Scope boundary:** Replay/Puzzle's manually-typed add-token form resolves real art server-side (`_token_card`) but the frontend never preloads/receives it for a freeform (non-decklist-driven) token, so it still shows the text/generic fallback there — `GameObject.to_dict()` carries no image fields on the wire, and there's no "producible tokens" list to preload from in that mode. Goldfisch/Solo/Multiplayer (tokens created by real gameplay effects) are unaffected.
- **Files:** `backend/scripts/build_token_art_library.py`, `mtg_analyzer/services/token_database.py`, `mtg_analyzer/services/replay.py`; `frontend/src/js/gameBoardView.js`, `goldfishView.js`, `soloView.js`, `multiplayerView.js`.

## Goldfish Board Core

### VIS-11: Created planeswalker tokens on shared boards

- **What:** Jace tokens expose `is_planeswalker`, loyalty counters and both loyalty actions through the existing shared board path used by Goldfish, Replay, Solo and Multiplayer. The board already renders the loyalty badge and action buttons for tokens; no token-specific rendering branch is required. Engine-Status lists Empower Jace in both German and English.
- **Validation:** `tests/test_empower_jace.py` verifies shared session payloads and legal actions, actual loyalty activation, and Replay export/import. Art uses the existing token-library and uploaded-token fallback in `gameBoardView.js`.

### BUG-61: Void-counter choice on the shared board

- **What:** the `graveyard_replacement` choice renders as a checkbox list in `gameBoardView.js` (`graveyardReplacementHtml`), reusing proliferate's draft state and its confirm/clear handlers through a `SELECTION_KINDS` set. The heading, hint, and "None (plain exile)" come from `bd.graveyardReplacement.*` in both locales.
- **Validation:** real Chromium via Playwright on a Replay board in play mode: Dauthi Voidwalker plus Rest in Peace, three Grizzly Bears dying, the first box ticked and confirmed. Exactly that card got the void counter, with no page errors.

### PAR-181: X-dependent copy originals and tap-X costs on the shared board

- **What:** When an ability's target requirement carries `mana_value_from_x`, `gameBoardView.js` filters the offered originals to the announced X, and a tap cost with `count: 'x'` requests exactly X tap selections and submits once they are chosen (League Guildmage, Resonance Technician).
- **Validation:** Real Chromium run against a live `GameSession` (X=2 offers only the MV2 original; Resonance asks for exactly two artifacts; the sent action carries `x` and `tap_choices`; no page errors). Engine-Status coverage line updated to v719.

### Goldfisch mode wired to the real engine

- **What:** The "Goldfisch" tab picks a saved deck (only a legal one enables Start), posts to `POST /api/game/goldfish`, and renders/drives the server's authoritative `GameState` via validated actions from `legal_actions`, plus Zurücknehmen (rewind) and Neu starten.
- **Files:** `goldfishView.js`
- **Why:** The old local rule-less "preview" board (`boardEngine.js`) was removed entirely once a real engine-backed board existed.

### Stack, phase/turn indicator, day/night badge

- Stack entries show compact action text (Cast or the current ability description) with the source name, instead of full card images and unrelated printed text. Full cards remain available on hover; live entries and resolved ghosts share the same rendering. Replacement choices continue to show their individual effect labels.

- **What:** LIFO stack display with a "Priorität abgeben" control resolving one item at a time; a topbar shows turn/phase/step plus a ☀️/🌙 day-night badge (RULE 732) that stays hidden until a designation is established.
- **Files:** `goldfishView.js`, `gameBoardView.js`
- **Bugfix (interactive board locked whenever a non-creature spell hit the stack):** `spellTypeLabel` (the stack-item badge) matched on `t` — the imported i18n *function* — instead of `tl`, the lower-cased type line, on every branch after "creature". For an instant/sorcery/artifact/enchantment/planeswalker spell that meant `t.includes(...)` → `TypeError: t.includes is not a function`, thrown out through `stackItemHtml` → `stackOverlayHtml` → `render()`. Because `withBusy` ran its first `render()` *before* its `try`, the throw escaped and left `busy` stuck true, disabling every priority/pass/cast control (`disabled = busy || …`) — reported as "as soon as spells go on the stack nothing reacts, all controls blocked". Fixed the `t`→`tl` typo (those 5 branches had *never* run, so their hard-coded German literals were dead code — now routed through new parity-matched `bd.stack.{instant,sorcery,planeswalker,artifact,enchantment,generic}Spell` keys) and moved `withBusy`'s first `render()` inside the `try` so a render exception can never wedge `busy` again. Creature spells and triggered/activated abilities were unaffected (earlier returns). This delivery fixes the render exception and busy-state recovery. Reworking the stack/priority *interaction* itself (the modal-overlay "Zur Seite schieben" flow) is a separate product change; the bugfix does not establish that it has been delivered.

### Per-card action buttons from legal_actions

- **What:** Actions render directly under the affected card (land-play/cast buttons on hand cards, one tap button per mana option on lands, a per-creature attack button) rather than as aggregate global controls.
- **Files:** `goldfishView.js`, `gameBoardView.js`

- **Sideboard casting (MEC-120):** The owner sees a collapsible sideboard using the shared cost/target casting controls. A player controlling another turn receives opaque numbered selections and generic announcements without seeing outside-card characteristics (RULE 724.4/5). Chromium verified paid targeted casting, rewind restoring the same card ID and a controlled-turn targeted cast; no JavaScript errors.

### Art preload + London mulligan screen

- **What:** A loading screen preloads every deck card's art before the board first renders (fixing turn-by-turn art pop-in); a mulligan screen (London style) gates all other actions until the opening hand is kept, including the bottom-N-cards selection after N mulligans.
- **Files:** `goldfishView.js`

## Mana System (frontend)

### Restricted mana / any-combination color split / hand-zone mana abilities

- **What:** The mana pool renders RULE 605.3a restricted-mana lots with a 🔒 badge and a German tooltip; a 5-input WUBRG split builder appears for "any combination of colors" abilities (RULE 605.1a); hand-zone mana abilities ("Exile this card from your hand: Add …") get their own action button.
- **Files:** `gameBoardView.js`

### "May choose not to untap" toggle

- **What:** A sticky per-permanent toggle button for RULE 502.1's "may choose not to untap" permission.
- **Files:** `gameBoardView.js`
- **Why:** Verified against a synthetic single-ability test token in Replay mode, since every real printed card with this clause also pairs it with a second, still-unmodeled effect that keeps the whole card fail-closed at UNMODELED.

## Choice & Targeting UI

### Generic pending_choice modal coverage

- **What:** A themed modal panel answers any `pending_choice` kind server-side offers — library search, cascade/discover, replacement-order, shock-land pay-life, trigger target/"you may", trigger ordering, enter-as-copy, counter-unless-pays — via the shared `CHOICE_ICONS`/generic one-button-per-option mechanism.
- **Files:** `gameBoardView.js`

- **Variable payments (MEC-146):** The shared prompt shows the contributions so far. The current payer can move the mana prompt aside and activate mana abilities from the existing card menus before choosing how much to pay.

### Physical measurement input (MEC-123)

- **What:** The shared choice panel displays the printing/face and image, accepts an explicit bounded nonnegative integer and submits the ordinary choose action. It starts empty, rejects fractions and scientific notation, retains the draft after errors, and supports Enter. Printing labels are escaped; internal IDs remain internal.
- **Validation:** Real browser verification against the actual backend covered Alexander's wordy cast, undo and measured reveal/pump/fight, including normal priority and target selection; no JavaScript errors.

### Free-text choice input (PAR-203)

- **What:** Any `pending_choice` flagged `free_text` (creature type, card name) gets a text field beside its suggestion buttons. The draft survives repaints and is submitted as an ordinary `choose` action with `free_text: true`; the server validates the answer. Labels come from i18n (`bd.choice.typeLabel`/`typeSubmit`, DE/EN parity).
- **Validation:** `frontend/tests/test_free_text_choice.py` (Playwright).

### Drag-and-drop replacement-order UI

- **What:** The one RULE 616.1e/f `replacement_order` choice gets a dedicated drag-and-drop reorder list — the app's only drag-and-drop UI — rather than the generic one-button-per-option modal; confirming replays the chosen order as ordinary sequential `choose` picks.
- **Files:** `gameBoardView.js`

### Generic spell/ability targeting modal

- **What:** `castTargetHtml`/`castTargetModalHtml` turn any `cast_spell`/`activate_ability` with `requires_target` into a modal that walks each target requirement in turn (multi-target support), offering "∅ Kein Ziel" when optional. One mechanism covers spell targeting, Aura-attach targeting, and Equip/Fortify/Reconfigure — no separate "equip control" was built.
- **Files:** `gameBoardView.js`

- **Mana-value X sacrifice costs (MEC-173):** The activation form offers the X values that have both a valid payment and legal targets. Changing X changes the graveyard targets and filters the subsequent sacrifice picker to the same mana value.

### Target controller tag and click-on-board picking (VIS-13, VIS-14)

- **What:** Every target candidate in the cast/activate picker and in the `trigger_target` choice popup carries a chip with the controlling player's name (banner colour, "(you)" for your own seat), so same-named permanents on different boards are distinguishable. The target picker gained the same **push aside** toggle pending choices already had; while it is pushed aside the board stays live, each legal candidate (battlefield/hand/exile card, stack entry, or a player's title bar) is outlined, and clicking it answers the popup exactly like its button (`pickablesForBoard`/`wirePickTargets`). The `trigger_target` choice reuses its existing aside toggle for the same board picking.
- **Files:** `gameBoardView.js`, `main.css`, `locales/{en,de}.js`
- **Why:** The controller is looked up from the view (`targetControllerId`: battlefield controller, stack item controller, else zone owner) because the server's target descriptors only carry `controller_id` for some target kinds. Graveyard candidates are a text list with no card element, and cost choices (tap/sacrifice/discard) are not RULE 115 targets, so both stay popup-only.

### Per-requirement target groups (MEC-10)

- **What:** Each expanded targeting round now remembers which requirement it belongs to, so a cast/activate with 2+ *different* targeting clauses ("pump target creature... it fights target creature you don't control") sends per-requirement `target_groups` instead of one flat list that could conflate them; the server derives the partition itself when unambiguous, but only the client can express a declined "up to one" slot.
- **Files:** `gameBoardView.js`
- **Why:** A flat list can't say *which* slot in a multi-round pick was left empty — that's the reason groups are sent client-side rather than re-derived.

## Card-Type & Structural UI

### Room doors and unlocking (MEC-111)

- **What:** Room permanents show a lock/unlock badge for each door and the legal-action button names the door and its unlock cost. The table feed announces unlocks. Replay imports/exports door designations and offers a toggle per door; editor toggles are free and do not fire game triggers.
- **Files:** `gameBoardView.js`, `replayView.js`, `locales/de.js`, `locales/en.js`, `styles/main.css`; the Engine-Status translations document both the door mechanic and the separate card-text coverage.
- **Validation:** Chromium/Playwright exercised Replay import, toggles, export, mana editing and the play-mode unlock button against the real HTTP API; badges/buttons updated without JavaScript errors.

### Planeswalker loyalty display

- **What:** A ◆-badge shows current loyalty; `[+N]`/`[-N]`/`[0]` ability buttons get color-coded modifier classes.
- **Files:** `gameBoardView.js`

### Play/cast from library-top visualization

- **What:** The library zone renders the top card's face with whatever play/cast buttons `legal_actions` offers for it, whenever the new `top_library_visible` view flag is set (Oracle of Mul Daya/Glarb-shaped).
- **Files:** `gameBoardView.js`

### Per-card effect summary popover ("Info-Punkt")

- **What:** A Σ-badge on each battlefield card opens a native Popover-API panel listing every effect currently reshaping it (Auras, Equipment, anthems, counters, until-EOT buffs), each with source + duration chip + resulting P/T.
- **Files:** `gameBoardView.js`

### "Castable from exile" panel

- **What:** A dedicated panel lists every exile-zone card any of the three "you may cast this from exile" mechanisms (impulsive draw, Adventure, Prepared) currently allows, each with the same live cast button Hand/Battlefield use, plus a caption naming source and duration.
- **Files:** `gameBoardView.js`

### RULE 603.7 delayed-trigger panel

- **What:** A compact "planned" panel lists armed delayed triggers (Ephemerate's Rebound, Marchesa's counter-death return, Sneak Attack's cheat-in-then-sacrifice) with a thumbnail, description, and "⏳ Zu Beginn von …" timing line.
- **Files:** `gameBoardView.js`
- **Bug fixed:** Caught and fixed two pre-existing bugs while verifying this panel end-to-end: `RulesEngine.blink` left a phantom duplicate reference in the owner's exile list after returning a blinked object to the battlefield, and `legal_actions`'s exile loop never checked temp-play-permission-exiled cards (Light Up the Stage/Ragavan-shaped), so those could never actually be offered as castable despite the engine fully supporting it.

### Face-down permanents, dungeons, Planechase on the board

- **What:** Face-down permanents render the player's chosen card-back sleeve with a 🎭 badge naming why (Morph/Disguise/Manifest/Cloak) and one "Aufdecken" button per legal turn-up route; the player-counter strip gained dungeon/room, Vanguard avatar, and Archenemy scheme facts; a Planechase strip shows the face-up plane and planar-die action, rendering nothing outside that format.
- **Files:** `gameBoardView.js`
- **Bug fixed:** A hand card with morph/disguise offers *two* `cast_spell` actions (the ordinary front-face cast for its printed cost, and the RULE 702.37a face-down cast for `{3}`). `faceHint` had no `face === 'face_down'` case, so it fell through to the generic `— <card name>` suffix and the morph button rendered as `✨ Zaubern — Birchlore Rangers` — indistinguishable from a redundant second copy of the plain cast button, so clicking it dropped a nameless face-down 2/2 onto the battlefield instead of the real creature. `faceHint` now labels that offer `(cast face down — Morph {3}, a 2/2)` (new `bd.faceHint.faceDown` locale key, en+de). Engine was always correct — front-face `cast_spell` resolves the creature normally; this was purely the button label.

### Modal spell mode selection (bug fix)

- **BUG-49:** Dragging a modal spell now opens its existing action menu instead of announcing the first compatible mode. Both server-provided modes remain available, including modes requiring targets. `frontend/tests/test_modal_drag.py` exercises Opera Love Song's two modes through Chromium and a real session, verifying the selected targets and resolved effects.
- **What:** Every RULE 700.2 modal spell (choose one/N/N-or-more, Entwine) silently cast only its first listed mode — the board never round-tripped `mode`/`mode_description` through button labels, submitted actions, or `findTargetableAction`'s target-path matching, so clicking any mode button produced the same cast.
- **Files:** `gameBoardView.js`
- **Bug fixed:** Fixed by threading `mode`/`entwine` through every cast-button variant and widening action matching to disambiguate on `mode` (compared via `JSON.stringify` since a "choose N" mode is an array). Found via a user report initially misattributed to the unrelated triggered-ability "you may" choice path before being narrowed to modal spell casting specifically.

## Casting & Costs (frontend)

### Per-cost kicker toggles (ENG-62)

- **What:** for a card with two kicker costs the cast form shows one checkbox per cost ("Kicker {1}{U}", escaped), mirroring the existing kicker control; a cost no affordable combination includes is disabled. `readKickerAnnouncement` sends the list of cost indices from `castController.js`/`dragController.js`, while `readKicker` still returns the count for existing comparisons. A drag-cast sends unkicked (the toggles live in the menu).
- **Validation:** `frontend/tests/test_kicker_cast_form.py` drives headless Chromium against the shared `gameBoardView` and a real `GameSession` with Anavolver: both toggles appear, each combination sends `[0]`/`[1]`/`[0, 1]`/`[]` and the engine records the same `kicker_costs_paid`.

### Gift recipient cast offers (RULE 702.174)

- **What:** Each server-provided Gift cast offer is rendered as a distinct button naming the
  recipient. `gift_opponent_id` is preserved through plain, `{X}`/Kicker, discard-cost and
  multi-step target-selection flows, and is part of legal-action matching so one opponent's
  target requirements cannot be confused with another cast offer.
- **Files:** `gameBoardView.js`, `locales/{de,en}.js`

### X-spell and Kicker payment UI

- **What:** A hand/command-zone card with `{X}` in its cost gets a number input (defaults to max) instead of a plain cast button; a kickable spell separately gets a Kicker number input (defaults to 0, since it's an opt-in extra cost) — both compose when a spell is kickable and X-costed.
- **Files:** `goldfishView.js`, `gameBoardView.js`
- **Bug fixed:** `legal_actions` had surfaced kicker fields since an earlier batch, but neither the board nor `game_session.py`'s `cast_spell` handler ever read/forwarded a `kicked` field — so kicker payment couldn't have worked end-to-end regardless of UI. Fixed both sides together.

### Additional-cost discard picker (RULE 601.2b / 602.1)

- **What:** A spell whose additional cast cost is "discard N cards" (Thrill of Possibility, Cathartic Reunion, Tormenting Voice, Wild Guess, Big Score, …) now opens the same one-pick-at-a-time modal the tap/sacrifice cost choices use, so the player chooses *which* cards pay it, and the picks ride the cast action as `discard_choices`. The modal heading/glyph (🗑️) mark it as a cost choice, not a RULE 115 target.
- **Files:** `gameBoardView.js` (`data-discard-choice-start` branch + handler, `isDiscardChoice` in `finishCastIfReady`/`castTargetModalHtml`/draft-restore), `game/engine/legal_actions_mixin.py` (`_cast_action` surfaces `discard_cost` = `{count, options}`), `services/game_session.py` (`_dispatch_cast_spell` now resolves and forwards `sacrifice_choice`/`discard_choices`).
- **Bug fixed:** the engine (`_resolve_discard_cost`, ENG-3) had accepted `discard_choices` on `cast_spell` since the cost-payment-choices batch, but `_dispatch_cast_spell` silently dropped the field (same shape as the earlier `kicked` bug) and the board never prompted — so a rummage spell always auto-discarded the front of the hand with no way to choose. Fixed all three layers together; covered by `test_game_session.py::test_cast_spell_forwards_discard_choices_for_an_additional_cost`.

### Any-number sacrifice picker (MEC-169, RULE 107.1c / 601.2b)

- **What:** an "any number of" sacrifice cost (Emrakul's Evangel, Sword of the Ages) lists its repeatable slot last (`sacrifice_cost.any_number`); the board offers one optional pick per candidate after the fixed slots and a "finish" button, so the player announces any count including zero, and the picks go back as `tap_choices`.
- **Files:** `gameBoard/castController.js` (`sacrificeSlotRequirements`, `finishOnSkip`); real-browser test `frontend/tests/test_any_number_sacrifice_cost.py` (picks 2 of 3, exactly those are sent, no page errors).

### Activated return-cost picker (RULE 602.2b / 601.2h)

- **What:** Wirewood Symbiote and other activated return costs open a separate “Welche Karte auf die Hand zurück?” choice after target selection. The shared board submits the selected IDs as `return_choices` and preserves the target payload through that cost round. Counted costs prevent duplicate picks; cancelling sends no activation, and UI drafts retain the return-choice round.
- **Files:** `gameBoardView.js`, `locales/{de,en}.js`.

### Opponent-exile activation-cost picker (VIS-25)

- Cryptic Cruiser, Oracle of Dust, and Void Attendant use the shared cost modal to choose which opponent-owned exiled card goes to its owner's graveyard. The board sends the choice as `opponent_exile_choices` and carries any announced target through the payment step.
- The engine blanks the names of face-down exiled cards for unauthorized players (RULE 406.3). The modal displays those cards with a generic label. Face-down exile pile grouping and random selection (RULE 406.4) remain an engine limitation.
- Chromium tests activate all three cards through the board and verify payment with the second offered card. Backend tests cover name visibility and the session payment contract.

### Shared-board picker localization (VIS-21)

- The tap-cost prompts for direct activation, mana dropdowns, and cast announcements use the selected language. Tap-cost drafts store translation keys and resolve them when rendered.
- The board also localizes the damage distribution and mana split controls, picker buttons, empty zones, card controls, and static-effect labels.
- Chromium regression tests cover both tap-cost activation routes in English and German and the cast payment route with Collective Effort.

## Multiplayer Lobby

### Player secret in the client (BUG-39)

- **What:** `playerIdentity.js` keeps the lobby id and server-issued secret in `sessionStorage` (in-memory fallback); `api.js` sends `X-Player-Secret` on every `/api/multiplayer/*` call and stores the identity from `connectToLobby`; `lobbySocket.js` restores it, sends the `auth` frame on open and saves the secret from `welcome`.
- **Why:** The secret is a credential, not a pref, so not a cookie (it would ride on every request and live for days); a refresh keeps the seat, a new tab falls back to the token/name path. Verified with Playwright: create table, bot, ready, start, keep, refresh reclaims the seat, no multiplayer request without the header.
- **Files:** `playerIdentity.js` (new), `api.js`, `lobbySocket.js`

### Setup/Board split + lobby presence

- **What:** "Setup" (lobby: players' presence, tables, seats, ready toggles, host controls) and "Board" (the shared game, disabled until seated) are two tabs under one persistent controller, matching the Goldfisch/Replay pattern.
- **Files:** `multiplayerView.js`

### Bot seats (UC5)

- **What:** The host fills a free seat with a bot from a server-driven kind picker (`GET /api/multiplayer/bots`); a bot seat renders like any other (🤖 badge, dashed border) with host-only deck-pick and remove controls before the game starts.
- **Files:** `multiplayerView.js`

- **MCP seats (PLR-16):** The Multiplayer bot picker includes MCP-Client.
  Its seat row shows waiting/connected state and readiness requires both a deck
  and the external client. The host's 🔑 button reveals/copies a launch command
  containing the seat token, interpreter, backend URL and module path; it remains
  copyable if clipboard access is denied. Commands never appear for non-hosts.
  Solo filters this lobby-only kind out of its picker. [MCP setup](../Reference/MCP.md).
- **Validation:** Chromium with isolated API fixtures verified status changes,
  deck/client start gating, host-only key/command, module paths and non-host
  secrecy, with no JavaScript errors.

### Per-seat take-backs

- **What:** A host-set "Take-backs je Spieler" field in Setup and, in-game, a "↩️ Zug zurücknehmen (N)" button showing the caller's own remaining count.
- **Files:** `multiplayerView.js`, `gameBoardView.js`
- **Why:** Its tooltip explains that undoing your own last move also undoes anything an opponent did since — there is only one shared timeline.

### Pod-sized tables (2-4 seats) + 2x2 layout

- **What:** A seat-count selector in Setup; on the board, 3-4 seat games tile in a clockwise 2x2 grid (`.gf-pod-grid`) with fold buttons per opponent section, boards ordered by real turn order (a rotation, not a sort) so your own seat is always last/nearest.
- **Files:** `multiplayerView.js`, `gameBoardView.js`
- **Why:** Seats use explicit `grid-area` per position rather than row-major auto-placement, because row-major fill would put the third seat bottom-left and run the turn ring backwards across the bottom row.

### Banner colors per seat

- **What:** A seat picks a subset of WUBRG (or none, for grey) to paint its board title bar; the picker is five toggles rather than 32 named options, since a banner color is literally a set.
- **Files:** `bannerColors.js`, `gameBoardView.js`, `multiplayerView.js`
- **Why:** All 32 combinations render through one CSS rule fed two `linear-gradient` custom properties per seat, rather than 32 enumerated classes.

## Multiplayer Board & Shared-Game UX

### Table emotes and action announcements (VIS-4)

- **BUG-51:** Optional cost outcomes now reach the shared feed through `OPTIONAL_COST_DECIDED`, including bot answers and automatic nonpayment when a player cannot pay. Entries name the payer, source and cost, with German/English translations; deferred sacrifice/discard costs announce payment only after their choice completes. Session/Bot and engine regressions cover Rhystic Study payment, decline, unaffordable payment and feed undo trimming.
- **What:** The shared board shows a table feed below the stack/trigger feed in the left rail. Players send only preset emotes (👍, 👏, GG, 🤔, ⏳), without a free-text input or a priority requirement. Public land plays, spell casts and ability activations are announced with player names; priority passes are omitted. Observers can read the feed. New messages follow the scroll position only when the reader is already near the bottom.
- **Files:** `gameBoardView.js`, `soloView.js`, `locales/en.js`, `locales/de.js`, `main.css`.
- **Public reveals (VIS-17, RULE 701.20):** Feed entries carry a face snapshot
  and thumbnail even after the card leaves its original zone. New reveals open
  a dismissible side popup for players and observers; move aside/restore and
  Escape work like other board popups. The feed's eye button reopens a reveal.
  Repeated state pushes do not reopen dismissed entries; undo removes stale
  popup entries together with their feed messages.
- **Known cards (VIS-17):** Library observations appear as numbered list items
  below the library count, top card numbered 1. Known hand cards render face up
  alongside the remaining hidden-card count or card backs. Library-to-hand moves
  retain the shown identity; shuffles, private ordering and untrackable zone
  changes clear it server-side. Ended Miracle/opening-hand permissions are
  distinct from remembered identity. Private look-at instructions stay private.
- **Validation (VIS-17):** Chromium checked popup close/restore/reopen, feed
  thumbnail, known library positions, partial hand visibility and undo/dedup.
  Multiplayer API execution checks both seats and an observer. Regular backend
  suite: 17,759 passed / 489 skipped; final related `--full-cache` tests: 196 passed.
- **Layout:** On desktop and landscape tablets the left rail fills the available viewport height, accounting for board zoom. The message feed expands into remaining space; short viewports keep controls reachable through scrolling. Narrow screens retain the horizontal layout above the board. Verified in Chromium at desktop/tablet widths and 75–150% board zoom.

### Redacted opponent hands + observer mode

- **What:** An opponent's hand renders as a count (or card backs, togglable) since the server never sends its contents (RULE 400.2); "👁️ Zuschauen" opens a no-controls, no-hands observer board.
- **Files:** `gameBoardView.js`

### Blocker declaration UI (RULE 509.1a)

- **What:** One row per potential blocker with a dropdown of legal attackers; picks accumulate in a local draft and submit as one whole-block action (needed for menace validation across the complete assignment). Shared with Replay's play mode. "Blockt nicht" is a submittable empty-assignments answer, not just an absent one.
- **Files:** `gameBoardView.js`

### Per-creature attacker selection (VIS-3)

- **What:** Each attack-eligible card has its own attack button (single click with 0-1 legal defenders, a per-defender menu with 2+ — 3+ player pods, battles, planeswalkers) rather than one aggregate "swing with everybody" control. Picks now form an editable local selection: selected cards show “Do not attack”, and “Deselect all” clears the selection. “Confirm attack” submits the remaining attackers and individual defenders as one validated batch; no tapping, taxes or attack triggers occur while editing. Forward/pass confirms a pending selection first. Unchanged view updates preserve it; phase/session changes and invalid offers discard stale picks.
- **Validation:** 72 focused session/batch tests passed; backend suite: 15,271 passed, 472 opt-in/cache skips. Chromium verified select/deselect, clear, unchanged-view retention, step reset, no early tapping or submission, remaining-attacker batch confirmation, forward confirmation and declined attack tax; no JavaScript errors.
- **Files:** `gameBoardView.js`, localized board strings/help, `services/game_session.py`, `tests/services/test_attack_selection.py`.

### Interactive priority UI (RULE 117)

- **Banner layout:** Turn and priority indicators are centered independently of names and stats. Yield/end-step precedes next-phase/pass in reserved equal-width slots; narrow banners move the center group to a separate row.
- **What:** In a shared game the primary control is "Passen" (not "advance step" — a step ends only when everyone passes); who is active / who holds priority is shown only on each player's own banner now, not as a separate toolbar badge.
- **Files:** `gameBoardView.js`

### Left rail: turn/phase, inline stack, per-priority countdown

- **What:** The board's old sticky topbar + overlaid stack popup + top toolbar were replaced by one narrow **left rail** (`.gf-rail`) shared by every mode (Goldfisch/Solo/Replay/Multiplayer): turn+phase at the top, the **stack inline** below it as a vertical column of the same mini card views the old overlay used (`stackItemHtml` — the spell's card, or an ability's source permanent with its text overlaid, plus a Zauber/ausgelöste/aktivierte-Fähigkeit badge and LIFO position), never covering the board — resolved entries linger ~2s greyed-out as `resolvedGhosts` (also rendered via `stackItemHtml` with `{ ghost: true }`) so it stays briefly visible what went on the stack, solo modes included. A bot/opponent cast is drained off the stack server-side before the client ever sees it there (`run_bots`/`_advance_solo_bots` answer to completion before returning), so `applyView` also synthesises a ghost from each new `cast_spell`/`activate_ability` `move_log` entry by another actor (`syntheticStackItemFromMoveLabel`), staggered on `botSpeedMs` (VIS-7) and de-duped against the live stack + existing ghosts. Then only the table/layout controls at the bottom (Zonen-Seite, Bot-Tempo, `extraControls` like Aufgeben/Export). **"Passen" is not in the rail** — it sits on the priority holder's own board banner (`priorityBits`), next to the cards. On game start `gameBoardView.start()` dispatches `mtg-game-started` and `app.js` folds the app's side menu away for full board width; `mtg-game-ended` brings it back. Below 1200px the rail becomes a horizontal strip.
- **Files:** `gameBoardView.js`, `app.js`, `main.css`

### Per-priority countdown (server-set, response windows only)

- **What:** A **response** clock — it always runs while this client holds priority **on another player's turn**, which is the window a phase hands round to the other players once the active player is done. On your **own** turn (`autoPassArmed`/`railTimerHtml` both gate on `reactTimerSuppressedHere()`) it's suppressed during your main phases and combat — you're the one developing the board/attacking there (RULE 117), and a half-finished turn mustn't tick away under you — but it still runs whenever there's something on the stack to respond to, or during the passive **upkeep**, **draw** and **end** steps (`OWN_TURN_TIMER_STEPS`), where you're mostly just watching for a reason to act. A genuinely absent active player is the server idle-timeout's job (`MTG_MULTIPLAYER_IDLE_TIMEOUT`), not this. When it does run, the rail shows a shrinking bar and auto-passes at zero; any board interaction (a click anywhere in `.gf-stage`) — or the rail's "⏸ Unterbrechen" button — cancels it for that window. No opt-in checkbox (the Profil auto-pass section + its `getAutoPassEnabled`/`getAutoPassScope`/`getAutoSkipEmpty` cookies are gone; `getAutoPassSeconds` became `getPassTimerSeconds`, default 20, 0–600). The length is a **server** value, `view()["priority"]["timer_seconds"]` ← `config.MULTIPLAYER_SPELL_TIMER_SECONDS` (`MTG_MULTIPLAYER_SPELL_TIMER`, default 20s, 0 = off): **Multiplayer** host-overrides it per table in Setup (`LobbyGame.spell_timer_seconds`); **Solo vs. Bots** picks it in the start panel (`SoloStartRequest.spell_timer_seconds` → `create_multiplayer`), seeded from/saved to the `getPassTimerSeconds` cookie. "Skip empty windows" is always-on and runs *before* the timer check, so a window with nothing to respond to at all (an empty upkeep/draw/end with no instant/ability available) is passed through instantly rather than shown a bar, even in the three steps above.
- **Files:** `gameBoardView.js`, `multiplayerView.js`, `soloView.js`, `settings.js`, `profileView.js`, backend `config.py`, `services/lobby.py`, `api/schemas.py`, `api/multiplayer.py`, `api/solo.py`, `services/game_session.py`

### Take-backs on the player's own banner

- **What:** When the table configured a take-back budget, the "↩ Zurücknehmen (n)" button now sits on this client's own board banner (via a `transport.takeBack` hook) instead of being one of the toolbar controls.
- **Files:** `gameBoardView.js`, `multiplayerView.js`

### Reconnect keeps your seat

- **What:** The lobby socket reclaims a seat by player name (Profil tab), so a reload/dropped connection lands back in the same game; a badge (⚡ getrennt) and drop-reason text (idle/replaced/timeout) surface connection state, which is lobby data reaching the board via a `seatStatus` hook.
- **Files:** `lobbySocket.js`, `gameBoardView.js`

### Skip empty priority windows (automatic)

- **Redacted choices (RULE 117.2e):** both `pending_choice` and `waiting_on_choice` suspend the client priority window. A bot’s hidden search no longer triggers human auto-pass retries that can starve Solo polling. Countdown, pass button and Space remain inactive until the choice completes. Real-browser regression: `frontend/tests/test_waiting_bot_choice.py`.
- **What:** Windows where `legal_actions` offers literally nothing but `pass_priority` are passed straight through, **unconditionally** (`skipEmptyArmed()`/`syncAutoPass`), chaining through consecutive empty windows one render at a time and stopping at the first window that offers anything real. There is **no manual "⏭ Nächste Aktion" button** on the shared board — it was removed once the skip went always-on (`skipToActionButtonHtml`, the `data-skip-empty` handler, the dead `skipBurstArmed` flag, the `bd.ctrl.nextAction`/`bd.ctrl.skipEmptyTitle2` keys and `.gf-banner-skip` CSS are all gone): it only ever did what the automatic skip already does, and never passed a window that had a real action. (Goldfisch's `#gf-next-decision` is unrelated — a server-side fast-forward over whole *steps*, solo only.)
- **Files:** `gameBoardView.js`, `styles/main.css`, `locales/{en,de}.js`
- **Bug fixed:** Could spam the server with redundant `pass_priority` calls fast enough to break the UI, because the multiplayer transport returns no fresh data from `act()` (it waits for the socket push) so the priority-window key could stay unchanged across renders while a pass was still in flight; fixed with a `skipAttemptedForKey` latch capping it to one attempt per window, verified via a headless JS-engine harness since there's no browser test runner.

### "Pass this turn", "Skip to end step", stops and shortcuts (VIS-12)

- **What:** The old client-only "End the turn" force-pass became a **server-side yield**: `set_yield` (`turn` / `end_step` / `clear`) arms `GameSession._yields`, and `_auto_pass_followups` — beside the RULE 724 controller auto-pass, so Solo gets it for free — passes that seat's priority until an **opponent's** turn ends (`turn`, "Pass this turn" — refused on your own turn) or, on **your own** turn, up to the end step (`end_step`, "Skip to end step" — where it disarms and the seat holds priority; refused on an opponent's turn). Interruption is the design: it never passes with another player's stack item to respond to (keeps the yield armed, resumes after resolution), never over a `pending_choice`; any real action of the seat, a take-back (`_restore`) or `clear` ends it; arming/cancelling needs no priority (`set_yield` is exempt from the RULE 117.1 guard — a yielding seat is passed for and so seldom holds it). Yields are public in the view (`priority.yields`, a "⏩" badge on the banner), so the table sees who is passing. **Stops** (`set_stops`, `priority.stops`): per step, own turn vs. opponents' turns, main phases locked on your own turn; a step without a stop is passed for that seat on an empty stack. The default (no entry) is the old behaviour, so only an opt-in changes anything. Stops panel in the rail, saved in a cookie (`mtg_priority_stops`) and re-offered once per game. Keys follow Arena/MTGO: Space = pass priority (Arena Space / MTGO F2), Enter = pass this (opponent's) turn (Arena Enter / MTGO F4 — stops for opponent actions), E = skip to end step (own turn).
- **Bots + dynamic Pass label:** a bot accepts the same yield (`Bot.wants_turn_yield` → `set_yield`, gated per policy by `can_pass_turn`; Goldfish/Greedy/Mana always, Smart unless its own Oracle trigger is up, AI only when no cast/activate/land/attack is on offer), read off its own redacted view, so the "bots use only the client surface" rule holds; its yield shows as the same banner badge and Solo needs one bot tick fewer per window. The "Pass" button names the next step with an empty stack (`priority.next_step` from `GameEngine.next_priority_step`: next scheduled step that gives priority, else `next_turn`; a still-pending skip or unqueued extra combat is not predicted), "Pass (resolve stack)" otherwise.
- **Why:** "Agreement" is by yield + visible stops rather than a consent dialog (user's choice): a dialog stalls a table and every opponent already keeps their own response windows. Stops are own-turn/opponents'-turn, not per individual opponent (UI weight at 3-4 seats). Arena's Shift+Enter (pass even if the opponent acts, MTGO F6) is not built. The button labels are literal English in both locales (carried over from "End the turn"); tooltips are translated. Solo: `_advance_solo_bots` still never passes for the human except for what the human armed.
- **Files:** `services/game_session.py`, `gameBoardView.js`, `settings.js`, `styles/main.css`, `locales/{en,de}.js`; tests `tests/services/test_priority_yield.py`, `tests/api/test_api_solo.py`.

### Board polish: player counters, round vs. turn

- **What:** poison/energy/Ring-level/Monarch/Initiative/emblems are now drawn (previously only life and mana pool were, despite already being in the payload); "Zug N" shows the round number (tooltip has the rules-correct per-player turn count). The turn/phase readout moved from a sticky topbar into the left rail (see "Left rail" above), which also retired the topbar's turn-order strip.
- **Files:** `gameBoardView.js`

### Attachment targeting bug fix

- **Cross-player display (RULE 303.4e):** attachment groups use the entire battlefield, so an Aura such as Betrayal appears beside the opposing creature it enchants. Foreign-controlled attachments name their controller and retain their own actions; nested attachments render once. Real-browser regression: `frontend/tests/test_cross_player_attachments.py`.
- **What:** Equip/Fortify/Reconfigure were legal onto *any* creature/land, including an opponent's, though RULE 702.6a/702.67a/702.151a all say "you control" — a backend-only fix (targeting.py, rules_engine.py) at both offer-time and resolution-time.
- **Files:** `game/targeting.py`, `game/rules_engine.py`
- **Bug fixed:** Nothing had ever checked the "you control" qualifier on these three attachment abilities' legal targets.

### Vancouver mulligan + post-mulligan scry

- **What:** The scry after the whole table keeps arrives as an ordinary `pending_choice` on the board (not the mulligan screen, since setup is already over by then); mulligan screens now read the real shrinking hand size and share one `mulligan.js` text module instead of being duplicated per view.
- **Files:** `gameBoardView.js`, `mulligan.js`

### Move/priority feed (VIS-5) — removed

- **What:** Originally short-lived toasts (fixed top-right) announcing other seats' moves ("Bob hat X gespielt"), plus a "Verlauf" move-log panel under the board. Both were removed on request — the toast feed (`gf-move-feed`/`pushMoveFeed`/`describeMoveLabel`) and the panel (`moveLogHtml`/`gf-movelog`) are gone, along with their `bd.move.*`/`bd.moveLog.heading` locale keys. The move-log *delta* is still computed for PLR-6 draft-invalidation and for the VIS-7 rail-stack ghosts below.
- **Files:** `gameBoardView.js`, `styles/main.css`, `locales/{en,de}.js`

### Bot move pacing with speed control (VIS-7)

- **What:** A bot's whole turn arrives as one pushed view, so `applyView` synthesises a rail-stack ghost from each new `cast_spell`/`activate_ability` `move_log` entry by another actor and staggers those ghost reveals via `setTimeout` at a user-selectable pace (Sofort/Normal/Langsam) instead of flashing a full bot turn's casts in at once — a client-side replay of already-computed move-log data, not a server-push-per-ply change. (Originally also paced the VIS-5 toast feed, now removed.)
- **Files:** `gameBoardView.js`, `settings.js`

### A finished game closes deliberately

- **What:** The end-of-game digest no longer irreversibly hijacks the board — "Spielfeld ansehen"/"Auswertung" toggle back and forth, and "Spiel schließen" is a separate explicit action that removes the dead table from every remaining viewer's lobby list.
- **Files:** `multiplayerView.js`

### Periodic lobby ping (PLR-5)

- **What:** The lobby socket sends a ping every 30s (well under the idle timeout) so a connected-but-quiet client isn't dropped as idle.
- **Files:** `lobbySocket.js`

### Preload every seat's card art (VIS-6)

- **What:** Once a table's first real view arrives, every seat's deck (not just this client's own) is preloaded so an opponent's first play never pops in unloaded art.
- **Files:** `multiplayerView.js`

### In-progress selections survive a reconnect (PLR-6)

- **What:** Block/cast-targeting drafts are mirrored to the backend as they're built and best-effort rehydrated on reconnect, instead of being wiped on every fresh view (previously any unrelated seat's socket reconnect would blow away another player's in-progress pick).
- **Files:** `gameBoardView.js`

### "Save as Replay" from Multiplayer (PLR-10)

- **What:** Ports goldfish's "Als Replay speichern" button onto the Multiplayer board's seat controls. Since BUG-38 it calls the seat-checked `GET /api/multiplayer/games/{id}/replay-export` and appears only in the game-over controls, because the descriptor holds every library. UI drafts reach the server through a `transport.saveUiDraft` hook on `gameBoardView.js` (Multiplayer: `/api/multiplayer/games/{id}/ui-draft`, Solo: `/api/solo/{id}/ui-draft`, goldfish/replay fall back to `/api/game`); Solo's export uses `/api/solo/{id}/replay-export`. Verified with Playwright (Solo export and draft 200, multiplayer board without export button mid-game).
- **Files:** `multiplayerView.js`, `soloView.js`, `gameBoardView.js`, `api.js` (`exportMultiplayerReplay`, `saveMultiplayerUiDraft`, `exportSoloReplay`, `saveSoloUiDraft`)

## Solo vs. Bots

### "Solo gegen Bots" mode (PLR-14)

- **What:** A new Singleplayer tab (`data-tab="solo"`, between Goldfisch and Puzzle/Replay) to play a saved deck against 1–3 bots on the **real Multiplayer rules engine** — genuine opponent turns, the stack, RULE 117 priority played out, hidden opponent hands — but with **no lobby, no WebSocket, no other humans**. `soloView.js` is a persistent controller shaped like `goldfishView.js`'s (`mount`/`onShown`, phases `pick → loading → mulligan → playing → summary`); the interactive board is the shared `gameBoardView.js`, driven by a Multiplayer-style transport (`allowRewind:false`, `allowFastForward:false` — interactive priority means "Passen", not "Zug weiter"; the board's own client-side auto-pass carries the bots' priority windows). The POST reply from `/api/solo/{id}/action` already carries the position *after* the bots have answered (`_advance_solo_bots` server-side), so — unlike Multiplayer, which waits for a socket push — the transport hands that view straight back to the board.
- **Start panel:** the human's deck `<select>` + legality gate (reused from goldfish), a format `<select>`, an **opponents** section (1–3 rows: bot-kind `<select>` from `GET /api/multiplayer/bots`, deck `<select>` defaulting to "wie dein Deck" = mirror match), and a "Wer beginnt? Du / Zufällig" (`startingPlayer`, maps to seat order server-side). Card art for every seat's deck + the human deck's producible tokens is preloaded on the loading screen.
- **Backend:** `api/solo.py` — `POST /api/solo/start` / `{id}/action` / `{id}/concede` / `{id}/restart`, `GET`/`DELETE /api/solo/{id}`. Reuses `sessions.create_multiplayer` (mode `MULTIPLAYER` → interactive priority + redacted views), `bots.create_bot`/`run_bots`, and `api/game.resolve_seat_deck` (extracted from `api/multiplayer.py` so both share it). The bot roster lives on the session (`session._solo_bots`, the same stash idiom `create_replay` uses); `_advance_solo_bots` is a bounded `run_bots` loop that stops the moment the human has a *real* decision (a castable card, a block, a pending choice, priority on its own turn) or the game ends — no background task.
- **Auto-passing the human through a bot's turn (backend, PLR-14 follow-up):** `_advance_solo_bots` also submits `pass_priority` *for* the human seat itself whenever `_human_only_passes(session)` — the human holds priority on an *opponent's* turn with `pass_priority` as its single legal action. Without it, every step of a bot's turn (upkeep, draw, each combat step, …) handed an empty priority window straight back to the client, and the game only crept forward one 3-second board-side auto-pass countdown at a time — which reads as the table hanging for the whole bot turn (the reported "hangs in the draw step"). This is the server-side twin of the board's own `autoSkipEmpty` (`frontend/src/js/settings.js`), always on for solo because a bot opponent gives the human nothing to respond to between turns; the human's *own* turn is still stepped by the client. `SOLO_BOT_ADVANCE_ROUNDS` was raised 20 → 120 to cover several bots' turns back to back in one response.
- **Rail exit control:** the rail shows **"🏳️ Aufgeben"** (concede → review) *only while the game is live* and **"Beenden"** (`quit` → review / deck picker) *only once it's over* — never both at once (they were doing the same thing side by side during play). `restart`/`export` stay in both states.
- **Shared with Goldfisch & Multiplayer (`gameSetup.js`, new):** `escapeHtml`/`escapeAttr`, the favorites-first deck `<option>` builder (`deckSelectOptionsHtml` — loading/error/empty states), `formatSelectOptionsHtml`, the mulligan hand tile (`mulliganTileHtml`), and the win/loss banner (`resultBannerHtml`). These were copy-pasted in both `goldfishView.js` and `multiplayerView.js`; `soloView.js` is the third caller, so they moved here once and both existing views were retrofitted to import them (behaviour-preserving — the markup output is unchanged).
- **"⚠️" deck-picker marker (`loadUnmodeledDeckIds` in `gameSetup.js`):** every deck `<select>` in all three pickers (Goldfisch, Solo — own deck + opponent rows, Multiplayer — own seat + bot seats) prefixes a deck's `<option>` with "⚠️" when it holds cards the rules engine doesn't model yet (a goldfishing-readiness hint, not a legality gate — same signal the saved-decks list already shows as "⚠️ N Karte(n) nicht modelliert"). `deckSelectOptionsHtml` gained an `unmodeledDeckIds` param; each view fills its own `Set` after the deck list loads via `loadUnmodeledDeckIds(savedDecks)` — one `GET /api/decks/{id}/coverage` per deck, all in parallel, failures tolerated (an unchecked deck is simply left unmarked). Non-blocking: the picker renders immediately and repaints once the checks land.
- **Files:** `soloView.js` (new), `gameSetup.js` (new), `api.js` (`startSolo`/`sendSoloAction`/`concedeSolo`/`restartSolo`/`endSolo`/`getSoloView`; `getDeckCoverage` already existed), `app.js` + `index.html` (tab wiring), `goldfishView.js` / `multiplayerView.js` (retrofit to `gameSetup.js` + the `unmodeledDeckIds` wiring). Backend: `api/solo.py` (new), `api/game.py` (`resolve_seat_deck` public), `api/multiplayer.py` (import it), `api/app.py` (router), `api/schemas.py` (`SoloStartRequest`/`SoloOpponent`).
- **Tests:** `backend/tests/test_api_solo.py` — start (setup view, bot seated, RULE 400.2 redaction of the bot's hand), rejects (unknown deck → 422, 0/4 opponents → 400, unknown bot kind → 400), keep-hand completes setup with the human on the play, passing through the turn lets the GoldfishBot play a land, `_advance_solo_bots` terminates on a bot-only stretch, the human is never handed an empty pass-only priority window on a bot's turn (the auto-pass follow-up), concede → game over in the bots' favour, restart → back to setup, GET/DELETE lifecycle. Frontend verified with Playwright end to end (pick → mulligan → board → 59× "Passen" → the bot has 3 lands on the board by turn 3, zero console errors).

## Replay/Puzzle Mode

### 3-4 player Replay pods

- **What:** Two more start-screen buttons for 3/4-player puzzles; the play board needed no change (it already pods via the shared `gameBoardView.js`), and the from-scratch editor grid gained matching pod CSS.
- **Files:** `replayView.js`

## Deck Analysis (frontend)

### Static deck analysis (UC2)

- **What:** Static browser-side deck metrics plus a lazy backend match against Commander Spellbook's locally stored snapshot; matched fixed-card variants display their uses, outputs, mana-value total and curve-estimated earliest turn. Unresolved card lists skip combo matching, and template requirements remain explicitly unverified.
- **Files:** `analyzeView.js`, `deckAnalysis.js`

### Advice sub-tab

- **What:** Adds an Advice sub-tab beside Bracket analysis. It compares the deck's detected spell curve, mana rocks and effective lands against Frank Karsten's TCGplayer Commander model, surfaces the article's land-count and color-source guidance, and lists missing fixed-card ingredients from related Commander Spellbook variants. Partial variants never affect the Bracket estimate; the model and source-count heuristics are labeled as guidance rather than definitive deckbuilding rules.
- **Files:** `analyzeView.js`, `api.js`, `locales/{de,en}.js`; related-variant lookup in the backend Commander Spellbook database.

### Dynamic simulation UI (ANA-4)

- **What:** The "Dynamische Analyse" sub-tab starts a background job (`POST /api/analysis/dynamic`) and polls for progress, then renders stat tiles and an SVG chart plotting simulated mana potential (mean ± stddev) against the static tab's already-computed curve, plus per-turn bar charts and an infinite-mana-guard warning count. It also tracks each matched Commander Spellbook combo independently, reports when at least one combo's required cards first appear together on the player's battlefield, and displays the mulligan mean/distribution per game; the chart shows overlapping static-curve turns even when the simulation runs longer.
- **Files:** `dynamicAnalysisPanel.js`

### Bracket-Analyse heuristic

- **What:** The unofficial heuristic now also uses Commander Spellbook matches, narrowly requiring a two-card variant with an explicit infinite output, no unverified template requirements, and known card mana values.
- **Dec 14, 2026 beta update (ANA-7):** Follows WotC's redefined brackets (1 Exhibition, 2 Battlecruiser, 3 Clash, 4 High-Power, 5 Unlimited; old 4 and 5 merged into 5). The Game Changers list was synced (+Griselbrand, Sylvan Primordial, Entomb, Demonic Consultation, Tainted Pact, Displacer Kitten, Mana Drain, Mox Opal, Mox Amber, Gemstone Caverns; −Biorhythm, Coalition Victory, Consecrated Sphinx, Panoptic Mirror) and gained the official Permanent Fast Mana subset (`isFastManaGameChanger`). `suggestBracket` applies the new limits as named constants: 1–3 Game Changers → 3, 4–6 or any fast mana → 4, more than 6 or more than 3 fast mana → 5; Mass Land Denial → 5; two or more extra-turn cards → 4 (WotC's rule of thumb for "intent to take more than one additional turn"). Because Brackets 1–3 now forbid all two-card combos, every verified combo means Bracket 4; the old turn-6 split is gone and the mana-curve turn is shown as information only. The tab names the verdict's bracket and lists the five official definitions. Still a lower bound: 1 vs. 2 vs. 3 is intent and speed, not checkable from a list.
- **Files:** `deckAnalysis.js`, `analyzeView.js`, `locales/{de,en}/analysis.js`; test `frontend/tests/test_commander_brackets.py`.
