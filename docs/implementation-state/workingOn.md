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

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 2)
- **Goal of this run:** first milestone `backend/scripts/accept_authored.py` (acceptance gate); batches 1–2 from the head of `slot_inventory.py queue PAR-353`.
- **Done:** —
- **In progress:** wave 2: gate (ticket-worker); batch 1 (card-author): Chain of Vapor, The Black Gate, Comet Storm, Malcolm, Alluring Scoundrel, Twinning Staff, Call Forth the Tempest, The Last Agni Kai, Rise of the Witch-king, Overpowering Attack, Everybody Lives!, Semblance Anvil, Bruvac the Grandiloquent, The Mindskinner, Scourge of Fleets, Pact of the Serpent, Lightning, Army of One, Oblivion Sower, Whelming Wave, Mimic Vat, Agitator Ant, Firebender Ascension, Oath of Teferi, Tinybones, the Pickpocket, Kogla and Yidaro, Deadpool, Trading Card. Batch 2 (card-author): The Darkness Crystal, Forge Anew, Odric, Lunarch Marshal, Goblin Welder, Seize the Spotlight, The Eternal Wanderer, Wild Magic Surge, Quartzwood Crasher, Ruthless Technomancer, Dragonfire Blade, Klauth, Unrivaled Ancient, Descendants' Path, Brainstealer Dragon, Invert Polarity, Nine-Lives Familiar, Gonti, Night Minister, Ringsight, Kozilek, the Broken Reality, The Earth King, The Chain Veil, Tinybones, Bauble Burglar, Court of Ambition, Mari, the Killing Quill, Cunning Rhetoric.
- **Next step:** merge wave-2 gate and batches 1–2; next batches from queue rank > 2691 (Mycosynth Lattice held for MEC-192).
- **Decisions:** batches interleave the queue head so both get a similar rank mix.
- **Baselines / artefacts:** queue at PARSER_VERSION 1218: PAR-353 2,739 open cards.
- **Known failures:** —
- **Residue:** —

## PAR-354 · Compositional slot-frame fallback

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 2, spike day 1)
- **Goal of this run:** spike: the top verb family by composition-candidate count (`slot_inventory.py queue PAR-354`).
- **Done:** —
- **In progress:** wave 2 ticket-worker.
- **Next step:** merge the wave-2 milestone; record cards claimed.
- **Decisions:** spike = 3 working days on the top two verb families; verdict compares cards/day with PAR-353 over the same period.
- **Baselines / artefacts:** PAR-354 owns 1,807 cards at v1218. Spike log (date: cards claimed): —
- **Known failures:** —
- **Residue:** —

## MEC-192 · Colour and type changes off the battlefield and for every player's objects

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 2)
- **Goal of this run:** whole ticket (routed: Painter's Servant, Ersatz Gnomes; check Celestial Dawn, Mycosynth Lattice, Encroaching Mycosynth, Biotransference).
- **Done:** —
- **In progress:** wave 2 ticket-worker.
- **Next step:** merge the wave-2 result.
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —

## MEC-198 · Variable landwalk grants and landwalk removal

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 2)
- **Goal of this run:** whole ticket (routed: Hammerheim, Magnigoth Treefolk, Excavator).
- **Done:** —
- **In progress:** wave 2 ticket-worker.
- **Next step:** merge the wave-2 result.
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —
