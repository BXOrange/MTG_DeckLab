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

Scan at PARSER_VERSION 1198 (2026-12-17): **4,927 open Commander-legal cards**, 471 of them in the EDHREC top 5,000.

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

- **PAR-340 · "This way" tallies, referents and amounts.** **88 / 369 / 88, top 10.** One tally mechanism: every
  producer (discard, mill, exile, sacrifice, counter, tap, phase out, dice, coins) records what it moved, and "for
  each ... this way", "that many" and "where X is ..." read the record. Missing producers: discard your hand (Balin),
  any number of cards (Rites of Refusal), drawn this way (Read the Runes), countered this way (Swift Silence), phased
  out this way. Amount phrases per `P1-B` vocabulary.
- **PAR-341 · Replacements, conditional "instead" and conditions.** **410 / 780 / 380, top 35.** "If <condition>,
  <effect> instead" as one wrapper over any claimed effect, "would" replacements by event, "as long as / if / unless"
  vocabulary in `static_condition` (one function for statics, triggers and cost gates).
- **PAR-342 · Static and quoted grants, P/T and keywords, characteristics, text changes.** **487 / 769 / 455, top
  48.** Quoted ability grants to any group (the body goes through the normal parser), "has all activated abilities
  of", keyword sharing (Odric), base P/T plus keyword in one sentence (the Mimic cycle: the duration must not stay
  glued to the keyword), colour/type/text changes, protection from a chosen quality.
- **PAR-343 · Object filters, mass effects with exceptions, sacrifice and destroy.** **110 / 191 / 99, top 14.**
  "Except for", "other than", "that isn't ...", shared-quality filters; edicts with several types, scaling or
  alternatives (Witch-king of Angmar); protection qualities the engine cannot judge yet
  (`combat.protection_qualities_cover`: spells and permanents cast this turn, mana value bounds, counter kinds;
  Emrakul, Reaver Titan).
- **PAR-344 · Restrictions, combat, tapping, turn structure, phasing.** **382 / 555 / 326, top 32.** "Can't / must /
  only" over a group and a window, attack and block requirements, divided combat damage, extra steps and phases, end
  the turn (Sundial of the Infinite, Discontinuity), untap locks, phasing groups.
- **PAR-345 · Cast permissions, alternative costs, exile linkage.** **421 / 741 / 265, top 47.** "You may cast / play
  <class> from <zone> <window> <price>" as one permission frame, cards exiled with a source (Mimic Vat, The Darkness
  Crystal), exile all from a zone (Identity Crisis), copies of exiled cards.
  Also the cost sentences of cards that need more than a cost: casualty / conspire / replicate granted to a class of spells
  (Anhelo, Wort, Djinn Illuminatus, Hatchery Sliver: the additional cost is bound to the printed object at load, a granted
  one must be offered by the engine), "the next <class> spell you cast this turn has <keyword>" (Dark Apostle, Yidris:
  `next_spell_flash_grants` and `next_spell_cascade_grants` are separate records) and "that spell gains rebound" (Narset,
  Taigam). Base: `spell_class.keyword_grant_instances`.
- **PAR-346 · Mana and energy.** **118 / 181 / 77, top 23.** Where-X amounts on any-colour hosts (Klauth, Sanctum of
  Fruitful Harvest), mana for another player, "when that mana is spent" (Pyromancer's Goggles), mana that stays in the
  pool, spend restrictions as a spell class.
- **PAR-347 · Player actions and choices.** **543 / 877 / 315, top 47.** Another player chooses or acts; modal
  variants ("choose up to X", "a mode that hasn't been chosen", modes on activated and chapter abilities), votes,
  piles, secret choices, random picks from a group, chosen qualities, bidding in turn order.
- **PAR-348 · Library, graveyard, zone changes, draw and discard.** **729 / 835 / 380, top 57.** Look / reveal /
  put-the-rest frames, searches with a relation, mass and delayed returns, random discard with riders.
- **PAR-349 · Trigger and cost heads, as-enters, face-down and transform.** **497 / 610 / 212, top 40.** Missing
  trigger heads over the shared event vocabulary, multi-event heads, "as ~ enters, <action>" as a replacement (RULE
  614.1c), enters-with riders (kicked, per count), face-down groups and transform conditions.
- **PAR-350 · Tokens, counters, copies, attachments, control.** **590 / 612 / 296, top 71.** Token characteristics
  from referents, several counter kinds in one instruction, counter moves, copy exceptions, attach to another object,
  control exchanges and "under an opponent's control".
- **PAR-351 · Damage and life.** **336 / 344 / 199, top 22.** Divided totals ("X plus 1", power as the total), excess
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
- **MEC-188 · Fixed-count time counters and granted suspend on any exiled card (RULE 702.62a, 122.1).** `time_counters_on_exiled` adds counters equal to mana value only, `exile_hand_card` has no fixed count, `ExileEffect.exile_counters` has no `grant_suspend`, and an "exile a card from your hand" cost publishes no exiled-card referent. Cards: Suspend, Jhoira of the Ghitu, Doom's Time Platform, Sibylline Soothsayer, Taigam, Master Opportunist, The Tenth Doctor.
- **MEC-189 · Targeted text change with a word chosen on resolution (RULE 612.2).** `text_change` is a static whose replacement map is fixed at bind time; a one-shot change of one target's colour word, basic land type or creature type is missing. Cards: New Blood, Sleight of Mind, Mind Bend, Trait Doctoring, Glamerdye, Crystal Spray, Alter Reality, Magical Hack, Spectral Shift, Whim of Volrath, Artificial Evolution, Balduvian Shaman.
- **MEC-190 · Ward as a removable keyword with a dynamic cost (RULE 702.21, 613.1f).** `check_ward` reads the printed or granted ward cost and ignores `removed_keywords`; the cost is parsed once, so "ward {X}" cannot follow a count. Cards: Shay Cormac, Minthara, Merciless Soul. Verify first whether a creature with printed ward that loses all abilities still triggers ward (then it is a BUG).
- **MEC-191 · Statics of other permanents that change how an object enters (RULE 614.12).** Nothing applies a characteristic change or a granted as-enters choice to another entering permanent. Cards: Displaced Dinosaurs ("as a historic permanent you control enters, it becomes a 7/7 Dinosaur"), Barbara Wright ("Sagas you control have read ahead").
- **MEC-192 · Colour and type changes for cards outside the battlefield and for every player's objects (RULE 611.3c, 613.1d-e).** The off-battlefield layer adds only subtypes, and only to its controller's own cards. Cards: Painter's Servant; check Celestial Dawn, Mycosynth Lattice, Encroaching Mycosynth, Biotransference.
- **MEC-193 · The targeting half of player protection (RULE 702.16e).** `PlayerShieldEffect` prevents damage only; "you gain protection from everything" must also stop targeting and enchanting. Cards: The Stasis Coffin; check the existing claims of The One Ring, Teferi's Protection, Perch Protection and Absolute Virtue against it.
- **MEC-194 · Extra votes, the "players finish voting" event and repeated villainous choices (RULE 701.38d, 701.55c).** The voting mixin has `vote` and `vote_object` only: no extra-vote count, no finished-voting event, no repeated villainous choice. Cards: The Valeyard, Ballot Broker, Grudge Keeper, Brago's Representative, Erestor of the Council (promoted from `singletons.md` after its second deferral), Model of Unity, Tivit, Seller of Secrets.
- **MEC-195 · Snow and basic supertype changes in layer 4 (RULE 205.4a, 205.4g, 613.1d).** `GameObject.has_supertype` notes that no modeled effect adds or removes basic, snow or world. Cards: Glittering Frost, Thermal Flux, Arcum's Weathervane, Melting, Rimefeather Owl, Rootpath Purifier (its library land cards overlap MEC-192).
- **MEC-196 · Turn a permanent on the battlefield face down (RULE 708.2a-b).** `RulesEngine.turn_face_down` is only used before a card enters (manifest, morph, returns); no effect type turns a permanent face down in place, and 708.2b makes it a no-op on an already face-down one. Cards: Skittish Valesk, Backslide, Cyber Conversion, Ixidron, Master of the Veil, Mischievous Quanar, Wall of Deceit; check the hand-authored Vesuvan Shapeshifter for a simplification.
- **MEC-197 · Ability loss with exceptions, off the battlefield, and the "no abilities" predicate (RULE 613.1f, 613.7f, 605.1a).** `remove_all_abilities` only removes everything from battlefield objects: missing "except mana abilities", "all other abilities" (sparing the same effect's grant), loss for cards in graveyards, and a "creatures with no abilities" filter. Cards: Blood Sun, Toxicrene, Lithoform Blight, Yixlid Jailer, Muraganda Petroglyphs; check Ruxa, Patient Professor, Jasmine Boreal of the Seven, Rise from the Wreck.
- **MEC-198 · Variable landwalk grants and landwalk removal (RULE 702.14, 613.1f).** `combat._landwalk_slugs` re-reads printed keywords and oracle text, so `remove_keywords` cannot remove printed landwalk, and nothing grants landwalk of a derived or chosen land type. Cards: Hammerheim, Magnigoth Treefolk, Excavator; check Giant Slug, Illusionary Presence, Traveler's Cloak, Barbarian Guides, Scarwood Hag.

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

- **BUG-111 · Shields of Velis Vel gives "all creature types" to the spell, not the creatures.** Executed: the +0/+1 reaches the
  targeted player's creatures, but the IR is `grant_until` with `self_subject: True` and no group `affects`, so the changeling
  grant lands on the spell (RULE 205.3m, 611.2c). Fix the group subject, and check other "<group> gain all creature types" claims.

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
