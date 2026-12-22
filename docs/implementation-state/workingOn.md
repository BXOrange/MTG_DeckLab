# Working on — resumable state of the ticket in progress

**The working memory for a ticket that is being built right now.** It exists so that a
new session — after the prompt cache expired, a crash, an update, a context compaction —
continues exactly where the last one stopped instead of re-deriving the state from the
code, the git log and the backlog.

Rules:

- **Read this file first** when you start or resume work on any ticket. If your ticket has
  a block below, continue from its *Next step*; do not re-evaluate what it records as done.
- **One block per ticket in progress**, headed `## <TICKET-ID> · <title>`. Several sessions
  may share this working tree, so never edit another ticket's block.
- **A partly done ticket's residue lives here, not in `BACKLOG.md`.** When a run ends with
  part of the ticket still open, keep its block and record under *Residue* exactly what is
  left (card clusters, blockers, which cards each needs) plus the *Next step*; `BACKLOG.md`
  keeps only the ticket's terse open point (id, title, one-clause scope).
- **Update the block at every milestone**, not only at the end: after a sub-step is built
  and tested, after a decision, before a long-running command (full test tier, coverage
  run), before a commit. Write it so a reader with *no* conversation context can act on it.
- Keep it terse and current — replace stale lines instead of appending. Keep only
  the current resumable state; session logs belong in unversioned temporary files.
- **Commit every iteration** (each green milestone: sub-step built + tested), not only at
  ticket close; update the block first so the commit carries the current state. Stage only
  your own files (see the shared-tree note in memory), never `git stash`.
- **On closing the ticket, delete its whole block.** Durable results for shared
  engine/parser features belong in `Done_Backend.md` / `Done_Frontend.md`;
  individually modeled cards stay documented in their implementations and tests,
  not in `Done_Backend.md`. A ticket is closed only once its residue is done too.
  With no ticket in progress this file is just this header and the empty template
  — no ticket id, no log.

Block template (do not change this, copy below the line, fill in there):

```markdown
## <TICKET-ID> · <title>

- **Started / last update:** <YYYY-MM-DD> / <YYYY-MM-DD HH:MM>
- **Goal of this run:** <which part of the ticket this run closes>
- **Done:** <bullets — what is finished, with file/test names>
- **In progress:** <current unfinished implementation>
- **Next step:** <the exact next action a fresh session takes>
- **Decisions:** <choices made and why, so they aren't re-litigated>
- **Baselines / artefacts:** <snapshot paths, measured numbers, PARSER_VERSION>
- **Known failures:** <red tests and whether they are ours or pre-existing>
- **Residue:** <what is still open once a run ends part-done — clusters, blockers, cards>
```

## ENG-79 · Parallel test loop

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 1 merged)
- **Goal of this run:** parallel suite by default with counts equal to the serial run.
- **Done:** `run_tests.py` defaults to `-n auto --dist loadgroup --timeout 60` (`--serial` opts out, serial fallback without xdist); `pytest-xdist>=3.5` in `requirements-dev.txt`; conftest puts every `full_cache_parse` user in one `xdist_group`; `OPERATIONS.md` and agent notes. Counts match serial (`--full-cache` 32003 both). No order dependency found. `test_dynamic_analysis.py` polling deadlines raised to a named ceiling (load flake under 10 workers). The `test_request_guard.py` 5 s waits do not reproduce (file runs in < 1 s): ticket text stale, nothing to change.
- **In progress:** —
- **Next step:** split or share the parses behind the long `--full-cache` tests (`test_par175_clause_linkage.py` ≈ 250 s each, `test_bug105_nonmana_keyword_costs.py::test_every_modeled_card_stores_a_keyword_cost_whole` ≈ 290 s setup, `test_bug87_frame_bounds.py::test_no_covered_card_binds_a_target_bound_its_frame_ignores` ≈ 150 s; e.g. move them onto `full_cache_parse`), shave `-q` collection (≈ 30 s per worker), re-measure on an idle host, then close.
- **Decisions:** 60 s per-test ceiling only under xdist (`pytest.ini` keeps 20 s serial). A fresh worktree needs `backend/cache/test` seeded and `requirements.txt` + `requirements-dev.txt` installed before a whole-suite run.
- **Baselines / artefacts:** wave 1 merged tree, idle-ish host: `-q` 2m12s parallel (serial ≈ 10–13 min). `--full-cache` ≈ 6.5 min parallel under load (worker measurement).
- **Known failures:** `test_mec76_dance_packages.py::test_dance_deck_has_no_remaining_unmodeled_cards` and `test_card_color_table_full_cache.py::test_checked_in_table_is_current` failed in the worker's worktree runs (passes alone / undiagnosed); not red in the wave-1 `-q` run on the main tree.
- **Residue:** targets `-q` < 2 min and `--full-cache` < 4 min not yet met (see Next step).

## PAR-355 · Slot inventory, work queue and parallel pool parse

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 1 merged)
- **Goal of this run:** slot inventory + queues, parallel pool parse with identical results.
- **Done:** `slot_inventory.py` (`build`, `queue [OWNER] --head N`), reproduces v1218 exactly (4,559 open, 1,815 candidates, filler occurrences identical); lexicon noise fixed (`FUNCTION_WORD_SUBTYPES`: of, will, control; count unchanged, 2 cards swapped each way). `backend/scripts/parallel_pool.ordered_map` (fork, order-preserving) in `parser_probe.py`, `coverage_report.py` (also the evidence-hash pass, orchestrator fix: 99 s → 49 s), `find_fragments.py`; `fragment_axes.load_candidates`. Serial and parallel outputs byte-identical. Suite parses serially by default (`MTG_PARSE_JOBS=1` in conftest: fork in a multi-threaded pytest worker can deadlock). Owner split: PAR-353 2,739, PAR-354 1,807, MEC 13.
- **In progress:** —
- **Next step:** get `find_fragments` (42 s), `slot_inventory build` (43 s) and `coverage_report --commander-legal-only --no-db` (49 s) under 40 s on an idle host (share the per-process parse between the scans, or a cheaper `card_coverage`); optionally warn in `load_candidates` when the file's parser version is stale. Then close.
- **Decisions:** the queues are usable now; the remaining work is speed only, so the directive's step 2 tracks start without waiting for it.
- **Baselines / artefacts:** idle host, wave 1: `parser_probe snapshot` 36 s (serial 207 s). Outputs in `backend/data/exports/slot-inventory/` (Git-ignored), PARSER_VERSION 1218.
- **Known failures:** —
- **Residue:** the three tool timings above.

## PAR-353 · Authoring track

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 2 merged)
- **Goal of this run:** acceptance gate, then batches from the head of `slot_inventory.py queue PAR-353`.
- **Done:** M1 gate `backend/scripts/accept_authored.py` (authored, frames, bind, execute via smoke, test; `--strict`, `--test`, `--no-tests`); first run caught two real defects in wave 2. Batch 1 merged (14 authored: Whelming Wave, Scourge of Fleets, Pact of the Serpent, Chain of Vapor, Bruvac the Grandiloquent, The Mindskinner, Kogla and Yidaro, The Last Agni Kai, Overpowering Attack, Tinybones, the Pickpocket, Malcolm, Alluring Scoundrel, Call Forth the Tempest, Rise of the Witch-king, Lightning, Army of One; `tests/test_par353_batch_1.py`). Batch 2 merged (7 authored: Court of Ambition, Odric, Lunarch Marshal, Invert Polarity, The Earth King, Quartzwood Crasher, The Eternal Wanderer, Descendants' Path; `tests/test_par353_batch_2.py`). All 21 pass the gate. Running count: 21 authored by the track.
- **In progress:** wave 3 (2026-12-22): batch 3 (owns continuous.py): Forge Anew, Semblance Anvil, Seize the Spotlight, Klauth, Unrivaled Ancient, Mirri, Weatherlight Duelist, Cosmos Elixir, Sire of Stagnation, Kefka, Court Mage // Kefka, Ruler of Ruin, Virtue of Strength // Garenbrig Growth, Fatal Push, Gathering Stone, Xantcha, Sleeper Agent, Marauding Raptor, Increasing Vengeance, Edgar Markov. Batch 4 (may add to parser/oracle/target_frames.py and spec.py cost keys): The Darkness Crystal, Ruthless Technomancer, Wild Magic Surge, Dragonfire Blade, The Chain Veil, Twilight Diviner, Murkfiend Liege, Ugin's Labyrinth, Court of Cunning, Fated Firepower, Repulsive Mutation, Wyll's Reversal, Wash Away, Library of Leng, Biomancer's Familiar. Batch 5: Brainstealer Dragon, Gonti, Night Minister, Tinybones, Bauble Burglar, Cunning Rhetoric, Nalfeshnee, Ultima, Origin of Oblivion, Tishana's Tidebinder, Sovereign Okinec Ahau, Doppelgang, Eclipsed Realms, Yenna, Redtooth Regent, Abyssal Harvester, Athreos, God of Passage, Zellix, Sanity Flayer, Gluntch, the Bestower.
- **Next step:** (1) cluster the `needs:` residue below (grep + `engine_bench.py primitives`; one MEC ticket per mechanism, a single-card rules gap goes back to the queue with a GAP_NOTES hint); (2) next batches from the queue head (wave-2 returns first: the four durable-exile cards, Forge Anew, Semblance Anvil, The Black Gate, The Darkness Crystal, Ruthless Technomancer have GAP_NOTES hints), then rank > 2691. Every card-author runs `accept_authored.py` on its cards before reporting.
- **Decisions:** batches interleave the queue head. Workers were barred from `continuous.py`/`combat.py`/parser files while MEC workers held them; five `needs:` came only from that bar (GAP_NOTES). Batch 2's "durable exile-play missing" was wrong (Valakut Exploration, Vulcan Mind Meld pattern exists).
- **Baselines / artefacts:** --full-cache pass: 79c4dc43 + lock re-pin (32,062 passed, 22 skipped, 6m43s parallel). queue at PARSER_VERSION 1218: PAR-353 2,739 open. Wave 2 rate: 21 cards / 2 author-workers / ≈ 30 min wall.
- **Known failures:** —
- **Residue:** `needs:` to cluster: Comet Storm (target count scales with multikicker), Twinning Staff (copy +1 replacement), Oblivion Sower (exile top N of target player's library, then their lands from exile under your control), Everybody Lives! (all-player hexproof / can't lose life / can't win or lose), Oath of Teferi (loyalty activation count raised by a static), Mimic Vat (token copy of linked-exile card + delayed exile), Agitator Ant (APNAP each-player choice then counters + goad), Firebender Ascension (copy an attack-caused trigger), Deadpool, Trading Card (exchange text boxes), Ringsight (search: shares a colour with a legendary creature you control), Nine-Lives Familiar (return with counters minus one from LKI), Mari, the Killing Quill (grant to creature types + hit-counter removal in exile), Goblin Welder (two-target swap, both checked on resolution), Kozilek, the Broken Reality (up to two target players manifest from hand). Not attempted (back to queue): Seize the Spotlight, Wild Magic Surge, Dragonfire Blade, Klauth, Unrivaled Ancient, The Chain Veil.
## PAR-354 · Compositional slot-frame fallback

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 2 merged, spike day 1)
- **Goal of this run:** spike: top two verb families by composition-candidate count.
- **Done:** hook in `segmenter/effect_body._parse_effect_body_unstamped` (runs last), `parser/oracle/catalogue/slot_frames.py` (`FRAMES`, `slot_frame_specs`), frame 1 `top_card_sort` (look at / reveal the top card, conditional put, optional rest; emits only `inspect_top_choose`). PARSER_VERSION 1219. +7 cards (Parcelbeast, Wickerfolk Thresher, N'Yami-Class Mother Ship, Dryad Greenseeker, Domri Rade, Frost Augur, Momir Vig, Simic Visionary), 0 lost, 0 changed; `tests/test_par354_slot_frames.py` (20, engine-executed). Specs checked against oracle text by the orchestrator.
- **In progress:** wave 3 ticket-worker: spike day 2 (multi-card reveal-and-sort chain).
- **Next step:** spike day 2: the multi-card reveal-and-sort chain within "put" (≈ 60 sentences: "put the rest on the bottom in a random order", "put one of them into your hand", "from among them onto the battlefield"; extend the inspection lead and carry the "among them" referent; check each against `inspect_cards` first). Fallback: "put N counters on <referent>" (≈ 45 sentences, referent-blocked).
- **Decisions:** verb ranking over the 1,805 owned cards: put 196, return 145, gain 128, cast 120, choose 119, exile 118, deal 107, create 102. "return" blockers are one-off sub-grammar gaps, not a shared frame. Splitting "return it and the Auras attached to it" is unsound (Auras fall off once it leaves).
- **Baselines / artefacts:** --full-cache pass: 79c4dc43 + lock re-pin (32,062 passed, 22 skipped, 6m43s parallel). PAR-354 owns 1,807 cards at v1218. Spike log (date: cards claimed / worker-hours): 2026-12-22: 7 / ≈ 2.5 h. Comparison (same day, PAR-353): 21 cards / 2 workers / ≈ 0.5 h wall each.
- **Known failures:** —
- **Residue:** top-card cluster: Skyclave Aerialist, Jadzi (trigger head); Archghoul of Thraben, Sarinth Steelseeker, Territory Culler, Traveling Botanist, Bucolic Ranch, Lantern of Revealing, Lurking Predators, Nylea, Keen-Eyed, Aid from the Cowl, Bison Whistle (optional second choice for the rest: engine change or chained-choice node). Chapter/table prefix gap (53 sentences, 40 cards) untouched.
## MEC-198 · Landwalk of a chosen land type

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 2 merged)
- **Goal of this run:** the variable-landwalk ticket; rescoped after wave 2 to the chosen-land-type residue.
- **Done:** `combat._landwalk_slugs` reads `removed_keywords`/`temp_removed_keywords` (`LANDWALK_FAMILY` removal, RULE 613.7); `combat_restriction` kind `landwalk_of_controlled_types` (basic types among the controller's lands, live); `pump.landwalk_of_cost_referent` (sacrificed land's last-known basic types). Hammerheim, Magnigoth Treefolk, Excavator authored; `tests/test_mec198_landwalk_variable.py`. Scarwood Hag already MODELED.
- **In progress:** wave 3 ticket-worker: chosen land type landwalk.
- **Next step:** stored chosen land type (any land type) plus a combat reader that turns it into `<type>walk`; cards Giant Slug, Illusionary Presence (upkeep choice), Traveler's Cloak (as-enters choice), Barbarian Guides (activation choice, snow landwalk, delayed return). Also the display line for `landwalk_of_controlled_types` in `continuous.py` (≈ line 8365).
- **Decisions:** permanent family removal keeps `granted_keywords` (layer 6 already dropped earlier grants). Known limit: an until-end-of-turn family removal also removes landwalk granted after it (same as the existing temp-removal handling).
- **Baselines / artefacts:** --full-cache pass: 79c4dc43 + lock re-pin (32,062 passed, 22 skipped, 6m43s parallel). —
- **Known failures:** —
- **Residue:** the four routed cards and the display line (Next step).

## MEC-200 · Player-wide mana-spend restriction

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 3)
- **Goal of this run:** whole ticket (Celestial Dawn).
- **Done:** —
- **In progress:** wave 3 ticket-worker.
- **Next step:** merge the wave-3 result.
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —
