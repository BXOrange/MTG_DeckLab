# Backlog — open work, as tickets

**The single list of open work, backend and frontend.** Put a new line in the right document:

| Kind | Lives in | Rule |
| --- | --- | --- |
| **Open points** | this file | Only open scope. No history, no residue. |
| **Worklogs** | [Done_Backend.md](Done_Backend.md), [Done_Frontend.md](Done_Frontend.md) | What shipped and *why it was built that way*. |
| **Examples** | [PARSER_LONG_TAIL.md](PARSER_LONG_TAIL.md) | Calibration samples + strategy for the parser tail. |
| **Singleton queue** | [singletons.md](singletons.md) | One-off cards (confirmed via `parser_probe.py blocked` to share no cluster) — a queue for `hand-author-card`, never batched into a ticket; promote a pair that shares a shape. |
| **Working memory** | [workingOn.md](workingOn.md) | Resumable state of the ticket in progress, incl. a partly done ticket's **residue**. Read first when resuming; delete the block on close. |

**Closing a ticket = deleting it here** and filing its narrative in the matching `Done_*.md`
section — no `[x]`, "shipped" note or "moved to Done" pointer. A partly done ticket keeps only its
terse open point (id, title, one clause) here; residue goes in its `workingOn.md` block. Ticket ids
are stable; reuse a retired id only for the same subject. Sequencing: a priority directive here, while one
exists, then [10_COMPLETION_ROADMAP.md](10_COMPLETION_ROADMAP.md). Parked tickets and permanent non-goals live in
[DEFERRED.md](DEFERRED.md) (promote by moving the block back here).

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

## PAR — Parser

**Goal: 100 % of the Commander-legal pool.** Done means zero open Commander-legal cards, except the permanent
`NEVER_SUPPORTED` verdicts ([DEFERRED.md](DEFERRED.md)). No card is parked because it is unpopular; popularity only
orders the work. Cards that are not Commander-legal (Un-sets, the Horde deck, banned and special printings) are no goal
of these tickets; they stay counted in the parked packages.

Scan at PARSER_VERSION 1193 (2026-12-16): **5,055 open Commander-legal cards**, 485 of them in the EDHREC top 5,000.

1. **One owner per package.** The scan files every open sentence in one package; `PACKAGE_OWNERS` in
   `.claude/skills/find-fragments/scripts/fragment_axes.py` names the one open ticket of each package, and
   `backend/tests/test_par_package_owners.py` fails when a package has no open ticket. The card table with ticket and
   sentences comes from `find_fragments.py --axes` (the "Tickets" section and the `-zuordnung.jsonl` file).
2. **One closing ticket per card.** A card closes in the highest-numbered ticket its sentences need, so the *closes*
   counts add up to the open pool. *touched* also counts cards that need a later ticket; *only* needs no other ticket.
3. **Order.** Next work is the group with the highest popularity-weighted unlock per effort over all tickets
   (`Score`; weights in `backend/scripts/popularity.py`): shared slots first, then per-card work by rank.
   Ticket numbers are not a work order between families.
4. **Closing a ticket.** The re-scan shows zero open Commander-legal cards that close in it. A clause shape that still
   has fewer than 3 cards after the shared slots are built is hand-authored inside the ticket, not routed on. A missing
   primitive becomes a `MEC` ticket only after a grep and `engine_bench.py` confirm it.
5. **Evidence.** Before closing: full-pool spec diff without losses, newly claimed cards executed, backend suite with
   `--full-cache`, smoke run over the changed cards. Growth of rows, types or keys pays its way
   (`tests/test_eng73_growth_gate.py`: at least 3 cards per unit, or a recorded reason).

Counts below: closes / touched / only, then how many of the closing cards are in the top 5,000.

- **PAR-339 · Cost modifiers, additional costs, optional payment, granted spell keywords.** **103 / 214 / 103, top
  8.** ENG-76 built the shared "class of spells" reader (`spell_phrase.parse_spell_class`); extend it instead of
  adding rows. Open slots: statics over a class that end ("until your next turn, ...", "this turn"); gates on the
  spell's own state ("if it's bargained", "if it targets a <card in a graveyard>"); coloured reduction per count
  (Khalni Hydra, Demilich, Eluge); "as an additional cost you may ... costs {2} less for each ... this way" (the March
  cycle, Gorex); taxes on activations that target a group (Kopala); plot, forecast and ninjutsu costs (Doc Aurlock).
  Granted spell keywords (convoke, cascade, affinity, improvise, demonstrate for a class of spells) read the same
  phrase but need one engine hook for "spells you cast have <keyword>". Payments by another player or scaled by a
  count: Mind Whip, Umbilicus, Thelon's Chant, Extravagant Spirit.
- **PAR-340 · "This way" tallies, referents and amounts.** **85 / 365 / 84, top 10.** One tally mechanism: every
  producer (discard, mill, exile, sacrifice, counter, tap, phase out, dice, coins) records what it moved, and "for
  each ... this way", "that many" and "where X is ..." read the record. Missing producers: discard your hand (Balin),
  any number of cards (Rites of Refusal), drawn this way (Read the Runes), countered this way (Swift Silence), phased
  out this way. Amount phrases per `P1-B` vocabulary.
- **PAR-341 · Replacements, conditional "instead" and conditions.** **428 / 782 / 382, top 36.** "If <condition>,
  <effect> instead" as one wrapper over any claimed effect, "would" replacements by event, "as long as / if / unless"
  vocabulary in `static_condition` (one function for statics, triggers and cost gates).
- **PAR-342 · Static and quoted grants, P/T and keywords, characteristics, text changes.** **511 / 791 / 472, top
  53.** Quoted ability grants to any group (the body goes through the normal parser), "has all activated abilities
  of", keyword sharing (Odric), base P/T plus keyword in one sentence (the Mimic cycle: the duration must not stay
  glued to the keyword), colour/type/text changes, protection from a chosen quality.
- **PAR-343 · Object filters, mass effects with exceptions, sacrifice and destroy.** **111 / 191 / 98, top 15.**
  "Except for", "other than", "that isn't ...", shared-quality filters; edicts with several types, scaling or
  alternatives (Witch-king of Angmar); protection qualities the engine cannot judge yet
  (`combat.protection_qualities_cover`: spells and permanents cast this turn, mana value bounds, counter kinds;
  Emrakul, Reaver Titan).
- **PAR-344 · Restrictions, combat, tapping, turn structure, phasing.** **387 / 555 / 326, top 33.** "Can't / must /
  only" over a group and a window, attack and block requirements, divided combat damage, extra steps and phases, end
  the turn (Sundial of the Infinite, Discontinuity), untap locks, phasing groups.
- **PAR-345 · Cast permissions, alternative costs, exile linkage.** **392 / 646 / 260, top 43.** "You may cast / play
  <class> from <zone> <window> <price>" as one permission frame, cards exiled with a source (Mimic Vat, The Darkness
  Crystal), exile all from a zone (Identity Crisis), copies of exiled cards.
- **PAR-346 · Mana and energy.** **120 / 183 / 79, top 25.** Where-X amounts on any-colour hosts (Klauth, Sanctum of
  Fruitful Harvest), mana for another player, "when that mana is spent" (Pyromancer's Goggles), mana that stays in the
  pool, spend restrictions as a spell class.
- **PAR-347 · Player actions and choices.** **547 / 881 / 319, top 47.** Another player chooses or acts; modal
  variants ("choose up to X", "a mode that hasn't been chosen", modes on activated and chapter abilities), votes,
  piles, secret choices, random picks from a group, chosen qualities, bidding in turn order.
- **PAR-348 · Library, graveyard, zone changes, draw and discard.** **729 / 835 / 377, top 57.** Look / reveal /
  put-the-rest frames, searches with a relation, mass and delayed returns, random discard with riders.
- **PAR-349 · Trigger and cost heads, as-enters, face-down and transform.** **497 / 610 / 210, top 40.** Missing
  trigger heads over the shared event vocabulary, multi-event heads, "as ~ enters, <action>" as a replacement (RULE
  614.1c), enters-with riders (kicked, per count), face-down groups and transform conditions.
- **PAR-350 · Tokens, counters, copies, attachments, control.** **590 / 612 / 296, top 71.** Token characteristics
  from referents, several counter kinds in one instruction, counter moves, copy exceptions, attach to another object,
  control exchanges and "under an opponent's control".
- **PAR-351 · Damage and life.** **339 / 347 / 201, top 22.** Divided totals ("X plus 1", power as the total), excess
  damage, damage redirection and prevention shapes, life exchanges and life set to a number.
- **PAR-352 · Stack interaction and small families.** **196 / 197 / 108, top 23.** Counter / change target variants,
  keyword actions with a rider, dice and coins, game-end and special rules, table rows, small modifiers, wrapper-only
  re-measure cards and normalisation artefacts.
- **PAR-353 · Hand-authoring queue.** **20 / 20 / 1, top 2.** The verified single-card shapes of
  [singletons.md](singletons.md) plus sentences without a family, worked by EDHREC rank as a standing track beside the
  family tickets: a batch per session, each card with its test. A shape that turns out to have siblings moves to its
  family ticket. Closes with the last open Commander-legal card.

## MEC — Game mechanic

- **MEC-144 · Sideboards as a feature for non-Commander formats.** Sideboard use (cards outside the game, RULE 400.11, 100.4) as a deliberate per-format feature; Commander games stay without one (RULE 903.5f). Scope (per-format rules, matches and sideboarding between games, UI) to be refined before starting. Base: `game/sideboard.py`, `Player.sideboard`. PAR-292 residue (cards from outside the game, Unsupported in Commander until then): the Wishes (Burning Wish, Cunning Wish, Glittering Wish, Golden Wish), Research // Development, Turtles Forever, Rock Star, The Trivia Mastermind. Companion setup belongs here as well (RULE 702.139), including designation outside the game, starting-deck validation, the one-time {3} special action, and Commander eligibility for companions.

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

- **BUG-101 · Trample floor ignores damage other attackers assign in the same step (RULE 702.19b).** `combat_damage_division`'s lethal check for a trampler counts only a blocker's already-marked damage, not damage other creatures assign to it in the same combat damage step, so a legal division (e.g. a second attacker already assigned lethal to the shared blocker) is refused. Done when the floor accounts for same-step assignments per RULE 702.19b, with a two-attackers-one-blocker test.
- **BUG-102 · Cascade crashes when the hit cannot be cast (RULE 702.85a).** `SearchMixin._request_cascade` writes the
  prompt onto `state.pending_choice` after `_request_resolution_play`, which opens no choice for an uncastable hit, so
  the game raises `TypeError` (Bloodbraid Elf into Village Rites or Goblin Grenade without a creature to sacrifice).
  Done when the exiled cards go to the bottom without a choice, with an engine test.
- **BUG-103 · Discover and other direct free casts skip mandatory additional costs (RULE 118.8, 601.2b).** Callers of
  `RulesEngine.cast_without_paying` (`_resume_discover`, the `cast_free` destinations in `search_mixin.py` and
  `chosen_object_actions_mixin.py`) neither check nor pay the cost: discover into Village Rites casts it with no creature
  sacrificed, even without one. Cascade already uses the ordinary cast (`_request_resolution_play`); route these the
  same way. Word of Command and Memory Vampire call the same method: check them too.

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
