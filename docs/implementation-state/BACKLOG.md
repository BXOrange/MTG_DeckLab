# Backlog — open work, as tickets

**The single list of open work, backend and frontend.** Put a new line in the right document:

| Kind | Lives in | Rule |
| --- | --- | --- |
| **Open points** | this file | Only open scope. No history, no residue. |
| **Worklogs** | [Done_Backend.md](Done_Backend.md), [Done_Frontend.md](Done_Frontend.md) | What shipped and *why it was built that way*. |
| **Examples** | [PARSER_LONG_TAIL.md](PARSER_LONG_TAIL.md) | Calibration samples + strategy for the parser tail. |
| **Singleton queue** | [singletons.md](singletons.md) | One-off cards (confirmed via `parser_probe.py blocked` to share no cluster), part of PAR-353's authoring queue; a filler shared by ≥ 3 open cards goes to PAR-354 instead. |
| **Working memory** | [workingOn.md](workingOn.md) | Resumable state of the ticket in progress, incl. a partly done ticket's **residue**. Read first when resuming; delete the block on close. |

**Closing a ticket = deleting it here** and filing its narrative in the matching `Done_*.md`
section — no `[x]`, "shipped" note or "moved to Done" pointer. A partly done ticket keeps only its
terse open point (id, title, one clause) here; residue goes in its `workingOn.md` block. Ticket ids
are stable; reuse a retired id only for the same subject. Sequencing: a priority directive here, while one
exists, then [10_COMPLETION_ROADMAP.md](10_COMPLETION_ROADMAP.md). Parked tickets and permanent non-goals live in
[DEFERRED.md](DEFERRED.md) (promote by moving the block back here).

> **Priority directive (owner, 2026-12-22): fastest route to every Commander-legal card.** Data-mined re-plan
> (`Done_Backend.md`, "Two tracks over one queue"): the open tail is a sparse cross-product of finite parts, so
> composable cards go to a slot-frame fallback and cards with a new filler are authored in parallel.
> Work order:
> 1. **ENG-79** (parallel test loop) and **PAR-355** (slot inventory, work queue, parallel pool parse): prerequisites,
>    disjoint files, may run in parallel. **BUG-114** whenever a worker is free.
> 2. Then three tracks at once: **PAR-354** (parser track, one worker, spike first), **PAR-353** (authoring track, up
>    to 3 `card-author` workers on disjoint batches), and the **MEC** tickets the tracks route cards to (one worker
>    per engine area).
>
> Not paused: everything else keeps its normal eligibility. Exit: zero open Commander-legal cards except the
> `NEVER_SUPPORTED` verdicts and `DEFERRED.md` items.

| Prefix | Category |
| --- | --- |
| `ENG` | Game engine — turn/stack/priority loop, layers, targeting, combat plumbing |
| `PAR` | Parser — oracle-text → `AbilitySpec` recognition (`parser/oracle/`) |
| `MEC` | Game mechanics — a named MTG mechanic with no engine primitive yet |
| `PLR` | Player management — seats, multiplayer, bots, accounts, sessions |
| `VIS` | Visuals — frontend UI/UX |
| `DB` | Database — card cache, saved decks, persistence, data freshness |
| `ANA` | Deck analysis — UC2 |
| `BUG` | Bugs — a shipped behaviour that is wrong (a wrong-but-`MODELED` claim, a silently dropped clause); not missing coverage |
| `REL` | Release & deployment — steps done when cutting a release (version pins, locks, packaging), not during development |

---

## ENG — Game engine

- **ENG-79 · Parallel test loop.** The 30.5k-test suite runs in one process on a 10-core host (≈ 13 min `-q`, ≈ 11 min
  `--full-cache`). Add `pytest-xdist` to the backend dev requirements; `scripts/run_tests.py` runs `-n auto --dist
  loadgroup` by default with an opt-out flag; every `full_cache_parse` user goes into one `xdist_group` so the session
  pool parse runs once; fix (never skip) the order dependencies the parallel run exposes; replace the idle 5 s
  websocket waits in `tests/api/test_request_guard.py` with a test-only timeout. Done when pass/skip/xfail counts match
  the serial run and `-q` < 2 min, `--full-cache` < 4 min; update the ticket agents' and `OPERATIONS.md` test notes.

## PAR — Parser

**Goal: 100 % of the Commander-legal pool.** Done means zero open Commander-legal cards, except the permanent
`NEVER_SUPPORTED` verdicts and `DEFERRED.md` items. Banned and non-legal cards are no goal. No card is parked because
it is unpopular; popularity only orders the work.

Scan at PARSER_VERSION 1218 (2026-12-22): **4,559 open Commander-legal cards** (406 in the EDHREC top 5,000). Slot
inventory (prototype, `backend/data/exports/slot-inventory-prototype-v1218/`): **1,815** open cards consist only of
noun phrases, conditions, amounts and verb frames that parser-modeled cards already use (composition candidates); the
other ≈ 2,700 need at least one new filler, ≥ 90 % of those fillers single-card.

1. **One owner per card.** `owner_of` in `.claude/skills/find-fragments/scripts/fragment_axes.py`: a card routed in
   `CARD_OWNERS` (a confirmed missing mechanism) belongs to that MEC ticket; a composition candidate belongs to
   PAR-354; every other open card belongs to PAR-353. `backend/tests/test_par_card_owners.py` fails when an owner is
   not an open ticket. The scan's packages (`find_fragments.py --axes`) are diagnostics, not owners.
2. **Order.** Within a track by popularity-weighted whole-card unlock (`backend/scripts/popularity.py`).
3. **Parser changes** go through the PAR-354 fallback. A new shape row for one or two cards is not added; the card is
   authored. The growth gate (`tests/test_eng73_growth_gate.py`) still applies.
4. **Missing primitive.** Grep and `engine_bench.py primitives` first; then a MEC ticket and a `CARD_OWNERS` route for
   its cards (drop the route once the card is covered).
5. **Evidence.** Parser: full-pool spec diff without losses, newly claimed cards executed. Authoring: rulings checked,
   one executed engine test per card. Both: whole suite once per merge wave, `--full-cache` at each run's end when
   parser or engine code changed since the last pass.

- **PAR-353 · Authoring track.** Every open Commander-legal card `owner_of` gives to PAR-353 (non-candidates and the
  rows of [singletons.md](singletons.md)), by EDHREC rank, in batches of 20–25 cards, up to 3 parallel `card-author`
  workers (`.claude/agents/card-author.md`) on disjoint batches. First milestone: `backend/scripts/accept_authored.py`,
  the per-card acceptance gate (frames valid via `parser/oracle/frame_check.py`, binds through `bind_from_catalogue`,
  every ability executes once via the `scripts/smoke_modeled.py` executor, the card's test passes). A card that needs
  more than a small engine hook (≲ 30 lines with test) is logged as `needs: <mechanism>` and routed per rule 4.
  Composition candidates join the queue only if PAR-354's spike fails. Closes with the last card it owns.
- **PAR-354 · Compositional slot-frame fallback.** A fallback stage that runs only on sentences that stay unclaimed
  (the `pump_duration_rewrites` pattern; hook in `parser/oracle/segmenter/effect_body.py`, grammar in a new
  `parser/oracle/catalogue/slot_frames.py`): one verb frame per verb with role slots (agent, patient NP, source and
  destination zone, amount, condition, duration, rider), fillers from the existing sub-grammars (object filters and
  `_GROUP` shapes, `count_phrase.py`, `characteristic_phrase.py`, the `static_condition` vocabulary, durations);
  emits only existing nodes (`for_each`, `bind`/`effect_amounts.amount_of`, `if_else`, `optional`, `seq`) and
  existing instruction types, cross-sentence referents through `previous_subject`/`previous_group`/this-way tallies.
  Also the chapter/table prefix gap (53 sentences on 40 cards claim without their "i —"/"2 —" prefix). Fail-closed
  where simultaneity (RULE 608.2), choice timing or the chooser is unclear. **Spike first:** 3 working days on the top
  two verb families by candidate count; continue only if its cards/day is at least the authoring track's in the same
  period, else hand its candidates to PAR-353. After the spike: slot fillers shared by ≥ 3 open cards. Scope: the
  composition-candidate list of PAR-355 (prototype list until then). Closes at zero open cards it owns.
- **PAR-355 · Slot inventory, work queue and parallel pool parse.** Port the prototype
  (`backend/data/exports/slot-inventory-prototype-v1218/`, README there) into
  `.claude/skills/find-fragments/scripts/slot_inventory.py` (read-only; corpus of open vs. parser-modeled sentences,
  context-aware carrier test, slot-filler inventory, fix the lexicon noise named in the README); outputs the
  composition-candidate list, per remaining card its novel fillers by slot kind, and the rank-ordered queues per owner
  (`owner_of` reads the candidate list). Parallelize the full-pool parse (multiprocessing, deterministic merge) in
  `parser_probe.py` (`snapshot`/`diff`), `scripts/coverage_report.py` and `find_fragments.py`: serial and parallel
  results identical, < 40 s. Document in the find-fragments SKILL.md. Done when it reproduces the v1218 numbers.

## MEC — Game mechanic

- **MEC-144 · Sideboards as a feature for non-Commander formats.** Sideboard use (cards outside the game, RULE 400.11, 100.4) as a deliberate per-format feature; Commander games stay without one (RULE 903.5f). Scope (per-format rules, matches and sideboarding between games, UI) to be refined before starting. Base: `game/sideboard.py`, `Player.sideboard`. PAR-292 residue (cards from outside the game, Unsupported in Commander until then): the Wishes (Burning Wish, Cunning Wish, Glittering Wish, Golden Wish), Research // Development, Turtles Forever, Rock Star, The Trivia Mastermind. Companion setup belongs here as well (RULE 702.139), including designation outside the game, starting-deck validation, the one-time {3} special action, and Commander eligibility for companions.
- **MEC-191 · Statics of other permanents that change how an object enters (RULE 614.12).** Nothing applies a characteristic change or a granted as-enters choice to another entering permanent. Cards: Displaced Dinosaurs ("as a historic permanent you control enters, it becomes a 7/7 Dinosaur"), Barbara Wright ("Sagas you control have read ahead").
- **MEC-195 · Snow and basic supertype changes in layer 4 (RULE 205.4a, 205.4g, 613.1d).** `GameObject.has_supertype` notes that no modeled effect adds or removes basic, snow or world. Cards: Glittering Frost, Thermal Flux, Arcum's Weathervane, Melting, Rimefeather Owl, Rootpath Purifier (its library land cards overlap MEC-192).
- **MEC-199 · Rules-accurate time travel (RULE 701.56a).** `RulesEngine.time_travel` always removes a time counter from
  your suspended cards and adds one to your permanents; the rule is a per-object choice (add, remove or neither) for
  each permanent you control and suspended card you own that has a time counter, applied at once. Cards: The Tenth Doctor
  (its first ability is buildable with `dig_until` plus MEC-188's `time_counters_on_exiled.count`); re-check every
  claimed time-travel card against the choice.

- **MEC-201 · Optional second choice for the rest of an inspected top card (RULE 608.2d).** `inspect_top_choose`
  has a forced `rest_destination`; "if you don't put it into your hand, you may put it into your graveyard" / "otherwise,
  you may put it on the bottom" needs an optional rest step (the `inspect_cards` conditional steps cannot say it: the
  second choose overwrites `not_chosen`). Then claim through PAR-354's `top_card_sort` frame. Cards: Territory Culler,
  Sarinth Steelseeker, Traveling Botanist, Vivien's Grizzly, The Biblioplex, Lurking Predators, Nylea, Keen-Eyed,
  Lantern of Revealing, Bison Whistle, Aid from the Cowl, Archghoul of Thraben, Bucolic Ranch.
- **MEC-202 · Kinship (ability word, RULE 207.2c).** "Look at the top card of your library. If it shares a creature type
  with this creature, you may reveal it. If you do, <effect>": needs a condition on the looked-at card sharing a
  creature type with the source (`revealed_shares_creature_type_with_yours` compares with your creatures, not the
  source; changeling counts). Cards: Ink Dissolver, Kithkin Zephyrnaut, Leaf-Crowned Elder, Mudbutton Clanger,
  Nightshade Schemers, Pyroclast Consul, Sensation Gorger, Squeaking Pie Grubfellows, Wandering Graybeard, Waterspout
  Weavers, Winnower Patrol, Wolf-Skull Shaman.
- **MEC-203 · Extra loyalty activations per turn (RULE 606.3).** `GameObject.activated_loyalty_this_turn` is a bool
  checked in `activation_mixin`; a static that raises the per-turn limit (also for planeswalkers that arrive later,
  The Chain Veil ruling 2014-07-18) and the "didn't activate a loyalty ability this turn" player condition are
  missing. Cards: The Chain Veil, Oath of Teferi.
- **MEC-204 · Cleave (RULE 702.148).** Recognition only (`parser/oracle/catalogue/keywords.py`): the alternative cost
  that casts the spell without its bracketed text. Cards: Alchemist's Gambit, Dig Up, Dread Fugue, Fierce Retribution,
  Inspired Idea, Lantern Flare, Lunar Rejection, Parasitic Grasp, Path of Peril, Wash Away, Winged Portent; re-check
  the authored Alchemist's Retrieval (its module records the cleave drop).

## PLR — Player management

-No Tickets-

## VIS — Visuals

- **VIS-15 · Deck building tool.** Add a dedicated navigation section for creating and editing
  Commander decks with card search/filtering, commander selection, card quantities, live deck
  metrics, server-authoritative legality feedback and saved drafts/decks for analysis and play;
  scope and acceptance criteria: [project goal](../requirements/02_MVP_USECASES_REVISED.md#deck-building-tool).
- **VIS-26 · Block-pile declaration panel (Camouflage).** While Camouflage is in effect a defending seat declares
  block piles (`declare_block_piles`: `pile_count`, each creature's `max_piles`; `GameEngine.declare_block_piles`)
  instead of blockers; the board UI offers only the empty `declare_blockers` fallback ("no blocks"). Add a panel that
  builds up to `pile_count` piles from the seat's creatures (a creature in at most `max_piles` piles) and sends
  `declare_block_piles`; verify in a real browser.
- **VIS-8 · Keyboard shortcuts.** docs/05 PART 9 (Space/Enter/E for pass and yield already exist).
- **VIS-9 · Accessibility** — alt-text on cards, tab navigation,
  high-contrast mode. docs/05 PART 10.
- **VIS-10 · Responsive/mobile layout** — only checked at desktop width; at 375px the app header (`.app-header-right`) overflows the page and the sidebar must be collapsed by hand.

## DB — Database

> **Gotcha:** adding a field to `Card` changes the schema hash, and
> `CardDatabase` wipes the whole app cache on mismatch. Recover offline with
> `python scripts/import_bulk.py --reseed-only` (rebuilds ~34k rows from
> `RawCardStore`). A targeted per-field backfill is never the right answer —
> the wipe is all-or-nothing.

## ANA — Deck analysis

- **ANA-5 · Automatic missing-card discovery from saved decks.** After a permitted successful create/import
  or card-list-changing save (metadata-only edits reuse results), enqueue a durable, retryable, coalesced
  job that evaluates every distinct card with the authoritative coverage verdict (`api/saved_decks.py`
  parser version + catalogue signature). Persist deduplicated gap candidates by canonical card identity with
  versioned evidence in a server-data queue under `MTG_DATA_DIR`; keep UNMODELED, permanent Unsupported and
  unresolved card/cache/network errors apart; no source deck id, name, owner or count in the shared queue.
  Runtime stores gap evidence only; classification (singleton vs shared cluster) runs in a developer-side sync
  command that reuses `singleton-sweeper`/`find-fragments` admission rules and merges confirmed singletons
  into `singletons.md` idempotently. Re-evaluate on parser/catalogue/card-pool updates; jobs bind to deck
  version so stale results cannot overwrite newer ones. Show missing cards and status in the UI after saving.
  Build on the ANA-6 job runner (`services/job_runner.py`, in-memory; add a durable `JobStore` and handler registry). Works before PLR-9; under
  accounts it applies to player and admin saves alike. Tests: dedup, restart-survival, stale-job, no provenance
  leak via API/logs, idempotent Markdown sync.

## BUG — Bugs

-No Tickets-

## REL — Release & deployment

- **REL-1 · Hash-pinned dependency lock.** `requirements.txt` has only `>=` bounds;
  during the release/deployment process, generate a hash-pinned lock that installs on every supported
  platform and the offline wheelhouse (`setup/wheels/`). Open: lock tool (`pip-compile --generate-hashes`
  per platform vs. `uv pip compile --universal`) and whether `setup/install.py` installs from it. Do not
  pin from a dev machine's `pip freeze` (platform-only packages such as `uvloop` would break Windows installs).

- **REL-2 · Docker image and Synology NAS deployment.** No container setup exists; the architecture doc
  lists "no Docker deployment" as a non-goal (`docs/concepts/04_SERVER_CLIENT_ARCHITECTURE.md`), to be
  revised. Scope: `Dockerfile` + `compose.yml` (x86_64; check arm64 wheels incl. SQLCipher), runnable in
  Synology Container Manager. Findings to resolve:
  - **LAN allowlist:** `network_gate.build_allowlist` admits only the container's interface subnets, so
    LAN clients are refused behind Docker bridge NAT. Options: `network_mode: host`, or set
    `MTG_ALLOWED_NETWORKS` to the home CIDR. `X-Forwarded-For` is never trusted for the LAN allowlist.
  - **Bind:** run `--lan --no-browser` (default bind is loopback only; `MTG_BIND_HOST`); only the
    frontend port (8765) is published, `start.py` stays PID 1.
  - **Volumes:** `MTG_DATA_DIR` and `MTG_CACHE_DIR` as volumes; the accounts key (`MTG_ACCOUNTS_DB_KEY_FILE`
    mode 600, or `MTG_ACCOUNTS_DB_KEY` as secret) in a separate mount **outside** the data dir and not in
    the image or the same backup as `accounts.db`.
  - **Config:** `config.json` is Git-ignored, so configure via `MTG_*` env vars (or mount a file and set
    `MTG_CONFIG_FILE`).
  - **Admin:** `/admin` is loopback-only; define how to administer (`docker exec` / `manage_accounts.py`,
    or `--online --behind-tls-proxy` with the loopback admin listener, PLR-19) and document it.
  - **External access:** DSM reverse proxy with `--online --behind-tls-proxy` and the trusted proxy CIDRs
    (`config.py`, near `X-Forwarded-Proto` handling).
  - Document in `docs/Reference/OPERATIONS.md` / `SERVER_GUIDE.md`; update the non-goal line.
