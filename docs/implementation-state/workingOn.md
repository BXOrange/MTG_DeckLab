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

- **Started / last update:** 2026-12-22 / 2026-12-23 (wave 4 merged)
- **Goal of this run:** parallel suite by default with counts equal to the serial run.
- **Done:** Wave 4: `full_cache_parse` cold-parses in one spawned interpreter per CPU (`observe_card_pool(cards, workers=...)`, spawn not fork; the memo is warmed after every stripe returns; a failing stripe re-raises so both checks stay unverified); identical observed clauses (44,015), memo keys and results to the serial pass; ≈ 65 s instead of ≈ 280 s on an idle host. `test_par175_clause_linkage.py` and the bug87 sweep share it (each < 30 s past the parse). Wave 1: `run_tests.py` defaults to `-n auto --dist loadgroup --timeout 60` (`--serial` opts out, serial fallback without xdist); `pytest-xdist>=3.5` in `requirements-dev.txt`; conftest puts every `full_cache_parse` user in one `xdist_group`; `OPERATIONS.md` and agent notes. Counts match serial (`--full-cache` 32003 both). No order dependency found. `test_dynamic_analysis.py` polling deadlines raised to a named ceiling (load flake under 10 workers). The `test_request_guard.py` 5 s waits do not reproduce (file runs in < 1 s): ticket text stale, nothing to change.
- **In progress:** —
- **Next step:** split the `full_cache_parse` group so its heavy sweeps (`test_bug12_modeled_cards_bind` ≈ 72 s, `test_bug88_target_opponent_edicts` ≈ 48 s, the other group users) stop running serially on one xdist worker after the parse; shave `-q` collection (≈ 31 s per process, a third in import-time `re` compilation in parser modules); re-measure both on an idle host, then close.
- **Decisions:** 60 s per-test ceiling only under xdist (`pytest.ini` keeps 20 s serial). A fresh worktree needs `backend/cache/test` seeded and `requirements.txt` + `requirements-dev.txt` installed before a whole-suite run.
- **Baselines / artefacts:** wave 4 merged tree 4bcb9def, quiet host: `--full-cache` 4m34s parallel, 32,237 passed / 22 skipped (the one red, `test_par_card_owners`, was a mid-run state-file edit; green on rerun). Wave 4 worker, loaded host (≈ 3.5 of 10 CPUs free): `--full-cache` 8m34s. wave 1 merged tree, idle-ish host: `-q` 2m12s parallel (serial ≈ 10–13 min). `--full-cache` ≈ 6.5 min parallel under load (worker measurement).
- **Known failures:** `test_mec76_dance_packages.py::test_dance_deck_has_no_remaining_unmodeled_cards` and `test_card_color_table_full_cache.py::test_checked_in_table_is_current` failed in the worker's worktree runs (passes alone / undiagnosed); not red in the wave-1 `-q` run on the main tree.
- **Residue:** targets `-q` < 2 min and `--full-cache` < 4 min not yet met (see Next step); a fresh worktree needs the `backend/venv` link or `run_tests.py` silently runs serially.

## PAR-355 · Slot inventory, cluster work queue and parallel pool parse

- **Started / last update:** 2026-12-22 / 2026-12-23 (wave 4 merged)
- **Goal of this run:** slot inventory + cluster-first queue mode, parallel pool parse with identical results.
- **Done:** Wave 4: `coverage_report` computes evidence hashes in the parse worker while its cache is warm (user CPU 391 → 270 s); `parallel_pool.ordered_map` lifts the `re` cache (`RE_CACHE_SIZE`, the parser has ≈ 22k patterns; ≈ 15 % per card); `load_candidates` warns on a stale `# parser_version` stamp; outputs byte-identical. Earlier: `slot_inventory.py` (`build`, `queue [OWNER] --head N`), reproduces v1218 exactly (4,559 open, 1,815 candidates, filler occurrences identical); lexicon noise fixed (`FUNCTION_WORD_SUBTYPES`: of, will, control; count unchanged, 2 cards swapped each way). `backend/scripts/parallel_pool.ordered_map` (fork, order-preserving) in `parser_probe.py`, `coverage_report.py` (also the evidence-hash pass, orchestrator fix: 99 s → 49 s), `find_fragments.py`; `fragment_axes.load_candidates`. Serial and parallel outputs byte-identical. Suite parses serially by default (`MTG_PARSE_JOBS=1` in conftest: fork in a multi-threaded pytest worker can deadlock). Re-plan 2026-12-23: `fragment_axes.owner_of` routes all non-MEC open cards to `PAR-353` (no `PAR-354` split).
- **In progress:** —
- **Next step:** add **cluster-first queue mode** (Phase A ranks ≤ 5,000, Phase B by novel-filler count + shared filler/template, Phase C multi-filler/`GAP_NOTES`) and get `find_fragments` (42 s), `slot_inventory build` (43 s) and `coverage_report --commander-legal-only --no-db` (49 s) under 40 s on an idle host; optionally warn in `load_candidates` when the file's parser version is stale. Then close.
- **Decisions:** the inventory is diagnostic (for finding shared gaps and grouping Phase B batches), not an owner split; `PAR-354` retired.
- **Baselines / artefacts:** idle host, wave 1: `parser_probe snapshot` 36 s (serial 207 s). Outputs in `backend/data/exports/slot-inventory/` (Git-ignored), PARSER_VERSION 1220 (4,481 open).
- **Known failures:** —
- **Residue:** cluster-first queue mode; `find_fragments` and `slot_inventory build` ≈ 42–43 s (the parse dominates: ≈ 5–10 ms per card; a further cut needs parser work, e.g. index `_match_registered_clause` rows by clause head and avoid the `deepcopy` of cached parse results); re-time all three on an idle host.

## PAR-353 · Authoring track (single decoupled queue)

- **Started / last update:** 2026-12-22 / 2026-12-23 (wave 4 merged)
- **Goal of this run:** single decoupled queue in Phases A → B → C (no wave barrier waiting on MEC/tooling); each card through `accept_authored.py`.
- **Done:** M1 gate `backend/scripts/accept_authored.py`. Batches 1–2 (wave 2): 21 cards. Batch 3: Forge Anew, Semblance Anvil, Cosmos Elixir, Sire of Stagnation, Kefka, Court Mage, Virtue of Strength, Fatal Push, Gathering Stone, Marauding Raptor, Increasing Vengeance (10). Batch 4: The Darkness Crystal, Ruthless Technomancer, Wild Magic Surge, Murkfiend Liege, Ugin's Labyrinth, Court of Cunning, Fated Firepower, Twilight Diviner, Repulsive Mutation (9). Batch 5: Brainstealer Dragon, Gonti, Night Minister, Tinybones, Bauble Burglar, Cunning Rhetoric, Nalfeshnee, Ultima, Origin of Oblivion, Tishana's Tidebinder, Sovereign Okinec Ahau, Doppelgang, Abyssal Harvester, Athreos, God of Passage, Zellix, Sanity Flayer (12). Tests `tests/test_par353_batch_<n>.py`. All pass the gate on the merged tree. Batch 6 (wave 4): Surge of Salvation, Witch's Oven, Render Silent, Lunar Convocation, Pippin, Guard of the Citadel, Roxanne, Starfall Savant, One Ring to Rule Them All, Clive // Ifrit, Jin-Gitaxias // The Great Synthesis, Éowyn, Fearless Knight (10). Batch 7: Soul's Majesty, Stinging Study, Berserk, Teferi, Temporal Pilgrim, Satoru, the Infiltrator, Command Bridge, Zirda, the Dawnwaker, Commit // Memory, Worldwalker Helm, Lord of the Void, Inventory Management (11). Running count: 73 authored by the track.
- **In progress:** wave 5 (2026-12-23), Phase A: batch 8 = Skrelv, Defector Mite; Alexios, Deimos of Kosmos; All Will Be One; Brass's Tunnel-Grinder // Tecutlan, the Searing Rift; Norn's Annex; Multiversal Passage; There and Back Again; Daretti, Scrap Savant; Thousand Moons Smithy // Barracks of the Thousand; Koma, World-Eater; Gonti, Lord of Luxury; Primal Amulet // Primal Wellspring; Summon: Primal Odin; Final Showdown; Starfall Invocation; Emrakul, the World Anew; Thieving Skydiver; Bow of Nylea; Pantlaza, Sun-Favored; Blade of the Bloodchief.
- **Next step:** Next batches follow **Phase A** (remaining ranks ≤ 5,000, 369 cards incl. former PAR-354 candidates), then **Phase B** (ranks > 5,000 grouped by novel-filler count & shared filler/template), then **Phase C** (true 1-off rules nightmares). Scale to 30–50 card sharded declarative batches once `ENG-80` lands.
- **Decisions:** 2026-12-23 re-plan: PAR-354 closed/retired after spike day 2; parser frozen; decoupled lane (never waits on MEC/tooling); pure spec-data batches skip full-suite/frames regen. Every `needs:` cites its search; wave-3 needs clustered into MEC-201..204 (routed in `CARD_OWNERS`).
- **Baselines / artefacts:** Measured after wave 3 (`coverage_report.py --commander-legal-only --no-db`, parser 1220): 27,994 / 32,595 = 85.9 % covered, 168 never-supported, 4,481 open (ranks 1–1,000: 0 open, 1,001–2,000: 10 open, 2,001–5,000: 359 open, 5,001+: 4,112 open = 91.8 %). 2026-12-22 waves 2–3: −78 open (PAR-353 52, PAR-354 13, MEC 13). `needs:` share of attempted cards, waves 2–3: ≈ 39/94 (41.5 %). Rates: wave 2 21 cards / 2 workers; wave 3 31 cards / 3 workers (≈ 38 min wall each, 31/45 attempted = 69 %; ≈ 10.4 cards/worker-hr).
- **Known failures:** —
- **Residue (single-card needs, GAP_NOTES):** Comet Storm, Twinning Staff, Oblivion Sower, Everybody Lives!, Mimic Vat, Agitator Ant, Firebender Ascension, Deadpool, Trading Card, Ringsight, Nine-Lives Familiar, Mari, the Killing Quill, Goblin Welder, Kozilek, the Broken Reality, The Black Gate (wave 2); Dragonfire Blade, Wyll's Reversal, Library of Leng, Biomancer's Familiar, Klauth, Unrivaled Ancient, Mirri, Weatherlight Duelist, Xantcha, Sleeper Agent, Edgar Markov, Seize the Spotlight, Eclipsed Realms, Yenna, Redtooth Regent, Gluntch, the Bestower (wave 3). Wave-2 untried: Wild Magic Surge and Dragonfire Blade done/needs; The Chain Veil → MEC-203. Wave 4: Master of Ceremonies, Frontier Warmonger, Light-Paws, Emperor's Voice, Master Biomancer, Ghost Vacuum, Ojer Pakpatiq, Transmutation Font, Selective Obliteration, Zada, Hedron Grinder; from closed MEC tickets: The Biblioplex, Bison Whistle, Alchemist's Gambit, Inspired Idea, Wash Away.

## ENG-80 · Sharded declarative card-spec store

- **Started / last update:** 2026-12-23 / 2026-12-23 (wave 5 started)
- **Goal of this run:** a strict data-shard loader for declarative cards, accepted by author_card.py and accept_authored.py.
- **Done:** —
- **In progress:** wave 5 worker.
- **Next step:** —
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —

## MEC-195 · Snow and basic supertype changes in layer 4

- **Started / last update:** 2026-12-23 / 2026-12-23 (wave 5 started)
- **Goal of this run:** supertype add/remove in layer 4 (RULE 205.4, 613.1d), then the 5 routed cards.
- **Done:** —
- **In progress:** wave 5 worker.
- **Next step:** —
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —
