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

---

## PAR-298 · Choices

- **Started / last update:** 2026-12-06 / 2026-12-06
- **Goal of this run:** Work the measured `P2 Wahl` package cluster by cluster (largest card unlock per effort first), including the named residue in the backlog text (vote tallies, chosen-card-type reveals, piles, Temporal Firestorm); route isolated shapes to their owning ticket or `singletons.md`.
- **Done:** nothing yet.
- **In progress:** nothing.
- **Next step:** Sub-cluster the package's only-cards in the v1158 scan (`P2 Wahl (choose/vote/random/benennen)` rows of the zuordnung JSONL below) by head and body, rank by solo count, confirm the top shapes with `parser_probe.py blocked`, record them under Baselines, then build the largest.
- **Decisions:** Selected by the orchestrator: passed over twice in the run (PAR-297 → 299 → 300), and highest `only` count among open backlog tickets.
- **Baselines / artefacts:** PARSER_VERSION 1158. v1158 full-pool scan (`find_fragments.py --all-cards --axes`, `backend/data/exports/offene-fragmente-2026-12-06-v1158-vollpool{,-achsen.md,-zuordnung.jsonl,-gruppen.md}`): pool 35,493, covered 27,651, open 6,496; `P2 Wahl` 857 / 740 / 159 (backlog text: 998 / 854 / 203 from the v912 scan).
- **Known failures:** Baseline 2026-12-06 (`run_tests.py -q`): 29,275 passed, 518 skipped, 1 failed: `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing, not ours).
- **Residue:** —
