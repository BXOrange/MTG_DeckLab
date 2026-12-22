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

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 3 merged)
- **Goal of this run:** batches from the head of `slot_inventory.py queue PAR-353`, each card through `accept_authored.py`.
- **Done:** M1 gate `backend/scripts/accept_authored.py`. Batches 1–2 (wave 2): 21 cards. Batch 3: Forge Anew, Semblance Anvil, Cosmos Elixir, Sire of Stagnation, Kefka, Court Mage, Virtue of Strength, Fatal Push, Gathering Stone, Marauding Raptor, Increasing Vengeance (10). Batch 4: The Darkness Crystal, Ruthless Technomancer, Wild Magic Surge, Murkfiend Liege, Ugin's Labyrinth, Court of Cunning, Fated Firepower, Twilight Diviner, Repulsive Mutation (9). Batch 5: Brainstealer Dragon, Gonti, Night Minister, Tinybones, Bauble Burglar, Cunning Rhetoric, Nalfeshnee, Ultima, Origin of Oblivion, Tishana's Tidebinder, Sovereign Okinec Ahau, Doppelgang, Abyssal Harvester, Athreos, God of Passage, Zellix, Sanity Flayer (12). Tests `tests/test_par353_batch_<n>.py`. All pass the gate on the merged tree. Running count: 52 authored by the track.
- **In progress:** wave 4 (2026-12-22): batch 6 = Surge of Salvation, Master of Ceremonies, Render Silent, Light-Paws, Emperor's Voice, Witch's Oven, Roxanne, Starfall Savant, Frontier Warmonger, Lunar Convocation, Master Biomancer, Clive, Ifrit's Dominant // Ifrit, Warden of Inferno, One Ring to Rule Them All, Pippin, Guard of the Citadel, Ghost Vacuum, Éowyn, Fearless Knight, Jin-Gitaxias // The Great Synthesis; batch 7 = Teferi, Temporal Pilgrim, Satoru, the Infiltrator, Command Bridge, Zirda, the Dawnwaker, Commit // Memory, Worldwalker Helm, Soul's Majesty, Stinging Study, Ojer Pakpatiq, Deepest Epoch // Temple of Cyclical Time, Transmutation Font, Lord of the Void, Inventory Management, Berserk, Selective Obliteration, Zada, Hedron Grinder.
- **Next step:** next batches from the queue head (skip cards with a GAP_NOTES `needs` hint unless the batch gets the named file); queue rebuilt each wave (`slot_inventory.py build`).
- **Decisions:** batches of 15 with explicit file grants; workers do not commit generated files; every `needs:` cites its search. Wave-3 needs clustered: shared mechanisms filed as MEC-201..204 (routed in `CARD_OWNERS`), single-card gaps stay here with a GAP_NOTES hint.
- **Baselines / artefacts:** Measured after wave 3 (`coverage_report.py --commander-legal-only --no-db`, parser 1220): 27,994 / 32,595 = 85.9 % covered, 168 never-supported, 4,481 open (top 1,000: 100 %, top 2,000: 99.0 %, top 5,000: 88.0 %). 2026-12-22 waves 2–3: −78 open (PAR-353 52, PAR-354 13, MEC 13). `needs:` share of attempted cards, waves 2–3: ≈ 39/94 > 25 % → wave 4 runs one author fewer and one MEC worker more. queue at v1219 (wave 3 start): 4,523 open, PAR-353 2,714. Rates: wave 2 21 cards / 2 workers; wave 3 31 cards / 3 workers (≈ 38 min wall each), 31/45 attempted = 69 %.
- **Known failures:** —
- **Residue (single-card needs, GAP_NOTES):** Comet Storm, Twinning Staff, Oblivion Sower, Everybody Lives!, Mimic Vat, Agitator Ant, Firebender Ascension, Deadpool, Trading Card, Ringsight, Nine-Lives Familiar, Mari, the Killing Quill, Goblin Welder, Kozilek, the Broken Reality, The Black Gate (wave 2); Dragonfire Blade, Wyll's Reversal, Library of Leng, Biomancer's Familiar, Klauth, Unrivaled Ancient, Mirri, Weatherlight Duelist, Xantcha, Sleeper Agent, Edgar Markov, Seize the Spotlight, Eclipsed Realms, Yenna, Redtooth Regent, Gluntch, the Bestower (wave 3). Wave-2 untried: Wild Magic Surge and Dragonfire Blade done/needs; The Chain Veil → MEC-203.
## PAR-354 · Compositional slot-frame fallback

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 3 merged, spike day 2)
- **Goal of this run:** spike: top two verb families by composition-candidate count.
- **Done:** day 1 (parser 1219): hook + `catalogue/slot_frames.py` frame `top_card_sort`, 7 cards. Day 2 (parser 1220): "among them" widenings in `catalogue/inspection.py` (any number of them, exile one and put the other, "any order" pile spellings onto existing top/bottom, random pick), milled-pool pick "from among those cards/them" and "onto the battlefield tapped" (`segmenter/cost_line_patterns.py`, `effect_body.py`, `effect_rows/draw_discard_cast.py`): Dimir Machinations, Ransack, Getaway Barrel, Ainok Wayfarer, Ostrich-Horse, Rick Jones, Destined Sidekick (6; `tests/test_par354_among_them.py`). Both days: full-pool diff 0 lost, no new effect type/key/target kind.
- **In progress:** —
- **Next step:** spike day 3 (wave 4) on what MEC-201 (optional rest, 12 cards) and MEC-202 (Kinship, 12 cards) unlock, once they land; then the spike verdict by the directive's rule (cards/day vs PAR-353).
- **Decisions:** 5 of day 2's 6 cards came from widening existing rows, not from a new composition; the "≈ 60 sentences" mostly sit on cards with a second unclaimed clause or one-off filter vocabulary.
- **Baselines / artefacts:** spike log (date: cards / worker-hours): 2026-12-22 day 1: 7 / ≈ 2.5 h; day 2: 6 / ≈ 2.75 h. PAR-353 same day: 52 cards / 5 author-workers (≈ 10 cards per worker-hour).
- **Known failures:** —
- **Residue:** filter vocabulary gaps ("snow permanent", "double-faced", "mana value 2 or 3", "with ~'s power", "total mana value": ≈ 12 cards); gated/alternative counts (Accumulate Wisdom, Flow State, Advice from the Fae, Consult the Star Charts); "that many" mill counts; face-down exile/cloak; opponent chooser with a target; reveal-until "put it" referent; chapter/table prefix gap (53 sentences, 40 cards).

## MEC-201 · Optional second choice for the rest of an inspected top card

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 4 started)
- **Goal of this run:** an optional rest step for `inspect_top_choose`, then the 12 routed cards.
- **Done:** —
- **In progress:** wave 4 worker.
- **Next step:** —
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —

## MEC-202 · Kinship

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 4 started)
- **Goal of this run:** a "looked-at card shares a creature type with the source" condition, then the 12 routed cards.
- **Done:** —
- **In progress:** wave 4 worker.
- **Next step:** —
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —

## MEC-204 · Cleave

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 4 started)
- **Goal of this run:** cleave as an alternative cost that drops the bracketed text, then the 11 routed cards.
- **Done:** —
- **In progress:** wave 4 worker.
- **Next step:** —
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —
