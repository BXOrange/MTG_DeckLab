# Backlog — open work, as tickets

**The single list of open work, backend and frontend.** Put a new line in the right document:

| Kind | Lives in | Rule |
| --- | --- | --- |
| **Open points** | this file | Only open scope. No history, no residue. |
| **Worklogs** | [Done_Backend.md](Done_Backend.md), [Done_Frontend.md](Done_Frontend.md) | What shipped and *why it was built that way*. |
| **Examples** | [PARSER_LONG_TAIL.md](PARSER_LONG_TAIL.md) | Calibration samples + strategy for the parser tail. |
| **Singleton queue** | [singletons.md](singletons.md) | Optional gap notes for one-off cards (confirmed via `parser_probe.py blocked` to share no cluster), part of PAR-353's authoring queue; verified high-fan-out missing mechanisms go to a MEC ticket instead. |
| **Working memory** | [workingOn.md](workingOn.md) | Resumable state of the ticket in progress, incl. a partly done ticket's **residue**. Read first when resuming; delete the block on close. |

**Closing a ticket = deleting it here** and filing its narrative in the matching `Done_*.md`
section — no `[x]`, "shipped" note or "moved to Done" pointer. A partly done ticket keeps only its
terse open point (id, title, one clause) here; residue goes in its `workingOn.md` block. Ticket ids
are stable; reuse a retired id only for the same subject. Sequencing: a priority directive here, while one
exists, then [10_COMPLETION_ROADMAP.md](10_COMPLETION_ROADMAP.md). Parked tickets and permanent non-goals live in
[DEFERRED.md](DEFERRED.md) (promote by moving the block back here).

> **Priority directive (owner, 2026-12-23): fastest route to every Commander-legal card (replaces 2026-12-22 two-track spike).**
> Data at v1220 ended the PAR-354 spike: the fallback yielded ~2.2–2.8 cards/worker-hr (5/6 day-2 cards were existing-row widenings) vs. ~10.4 cards/worker-hr for authoring, and the 1,800-card "candidate" bucket was a loose substring-overlap ceiling (real carrier composition gaps: 205 / 4 %). The regex parser is **frozen** for general coverage; all non-MEC open cards return to one queue (**PAR-353**).
>
> Work order:
> 1. **Prerequisites (parallel, disjoint files):** finish **ENG-79** (fast `--full-cache` + collection), build **ENG-80** (sharded declarative card-spec store so pure data cards stop adding `.py` modules + `__init__.py` lines), and finish **PAR-355** (cluster-first queue mode over `novel_fillers.jsonl` + tool timings).
> 2. **Two decoupled lanes (no synchronous wave barrier):**
>    - **Lane 1 — High-fan-out `MEC` clusters** (worktrees + full suite / `--full-cache`): finish in-flight **MEC-201, MEC-202, MEC-204**, then **MEC-191, MEC-195, MEC-203**, plus verified shared mechanisms / recurring skeletons (≥ 5–10 cards for MEC; ≥ 10–15 cards for any narrow parser exception).
>    - **Lane 2 — `PAR-353` authoring** (runs continuously, never waits on Lane 1): **Phase A** remaining ranks ≤ 5,000 (**369 cards**); **Phase B** ranks > 5,000 **ordered by cluster & complexity** (1-novel-filler cards grouped by shared filler/template first, then 2-filler, etc.); **Phase C** true 1-off rules nightmares last. Pure spec-data batches verify via `accept_authored.py` + the batch test only (no `frames.py` regen, no full 32k-test run).
>
> Not paused: everything else keeps its normal eligibility. Exit: zero open Commander-legal cards except the `NEVER_SUPPORTED` verdicts and `DEFERRED.md` items. (After Phase A finishes, ranks 1–5,000 hit 100 % and the owner may optionally switch long-tail work to `ANA-5` demand-driven gaps.)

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
- **ENG-80 · Sharded declarative card-spec store.** `game/card_catalogue/` already holds 2,502 eager-imported `.py`
  modules (87k LOC, median 33 lines), most of them pure declarative `AbilitySpec` / `EffectSpec` data with zero custom
  code. Add a strict data-shard loader (JSON/JSONL shards by letter or batch under `game/card_catalogue_data/` or
  similar) registered through `game/card_registry/`, validated against `AbilitySpec.validate`, `frame_check`,
  `vocabulary`, `satisfiability`, and `bind_from_catalogue`; update `author_card.py` and `accept_authored.py` to
  accept sharded entries alongside `.py` modules (keep `.py` only for entries that genuinely need helper logic).
  Done when a batch of declarative cards registers, binds, passes `accept_authored.py`, and does not touch any
  `__init__.py` import list or add per-card `.py` files.

## PAR — Parser

**Goal: 100 % of the Commander-legal pool.** Done means zero open Commander-legal cards, except the permanent
`NEVER_SUPPORTED` verdicts and `DEFERRED.md` items. Banned and non-legal cards are no goal. No card is parked because
it is unpopular; popularity only orders the work.

Scan at PARSER_VERSION 1220 (2026-12-22): **27,994 / 32,595 covered (85.9 %)**, 168 `NEVER_SUPPORTED`, **4,481 open
Commander-legal cards** (0 in ranks 1–1,000, 10 in 1,001–2,000, 359 in 2,001–5,000; **4,112 / 91.8 %** below rank
5,000). **PAR-354 was closed/retired after spike day 2** (`Done_Backend.md`): the regex parser is **frozen** for
general coverage.

1. **One owner per card.** `owner_of` in `.claude/skills/find-fragments/scripts/fragment_axes.py`: a card routed in
   `CARD_OWNERS` (a confirmed missing mechanism) belongs to that MEC ticket; every other open card belongs to
   **PAR-353**. `backend/tests/test_par_card_owners.py` fails when an owner is not an open ticket. The scan's packages
   (`find_fragments.py --axes`) and `slot_inventory.py`'s novel-filler list are diagnostics for clustering, not owners.
2. **Order.** Phase A: remaining ranks ≤ 5,000 (EDHREC order, `backend/scripts/popularity.py`) alongside high-fan-out
   MEC clusters. Phase B: ranks > 5,000 ordered by **shared cluster & complexity** (1-novel-filler cards grouped by
   shared filler/template first, then 2-filler, etc.). Phase C: true 1-off rules nightmares last.
3. **Parser is frozen.** No new whole-sentence handler rows and no broad slot-frame fallback track. Narrow parser
   changes are allowed only for correctness bugs or verified shared gaps unlocking ≥ 10–15 open cards without new
   one-off rows. The growth gate (`tests/test_eng73_growth_gate.py`) still applies.
4. **Missing primitive.** Grep and `engine_bench.py primitives` first; then cluster `needs:` notes into a MEC ticket
   (prefer ≥ 5–10 cards) and add a `CARD_OWNERS` route for its cards (drop the route once the card is covered).
5. **Evidence & decoupled verification.** Pure spec-data authoring batches verify rulings, one executed check/test per
   card (proportional depth), and `accept_authored.py` — **no `frames.py` regen, no full 32k-test run, no waiting on
   MEC/parser work**. Changes to shared engine, parser, or registry code still run the full-pool spec diff (if parser),
   `frames.py`/`EFFECT_TYPES.md` regen, the whole suite, and `--full-cache` at ticket close.

- **PAR-353 · Authoring track (single decoupled queue).** Every open Commander-legal card `owner_of` gives to PAR-353
  (all non-MEC open cards, including the former PAR-354 candidates and the rows of [singletons.md](singletons.md)),
  worked in **Phases A → B → C** above. Batches of 15–20 cards while authoring `.py` modules, scaling to 30–50
  cluster-grouped cards once **ENG-80** lands; up to 3 parallel `card-author` workers (`.claude/agents/card-author.md`)
  on disjoint batches, running **continuously** (no wave barrier waiting on MEC/tooling). Acceptance gate:
  `backend/scripts/accept_authored.py` (entry present, frames valid via `parser/oracle/frame_check.py`, binds through
  `bind_from_catalogue`, executes once via `smoke_modeled.py`, batch test passes). A card that needs more than a small
  engine hook (≲ 30 lines with test) is logged as `needs: <mechanism>` and routed per rule 4. Closes with the last card
  it owns.
- **PAR-355 · Slot inventory, cluster work queue and parallel pool parse.** Ported prototype in
  `.claude/skills/find-fragments/scripts/slot_inventory.py` (read-only) plus parallel pool parse
  (`backend/scripts/parallel_pool.py`). Remaining: get `find_fragments`, `slot_inventory build` and `coverage_report
  --commander-legal-only --no-db` under 40 s on an idle host; warn when inventory parser version is stale; add a
  **cluster-first queue mode** (group PAR-353 cards by Phase A rank ≤ 5,000, Phase B novel-filler count + shared
  novel filler/template, Phase C multi-filler/`GAP_NOTES`) so authoring stops grabbing unrelated mythics.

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
  second choose overwrites `not_chosen`). Then author or claim the 12 routed cards. Cards: Territory Culler,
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
