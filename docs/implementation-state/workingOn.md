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

## BUG-111 · Shields of Velis Vel grants all creature types to the spell

- **Started / last update:** 2026-12-22 / 2026-12-22
- **Goal of this run:** close the ticket (group subject for the changeling grant + sweep of other claims)
- **Done:** –
- **In progress:** delegated to ticket-worker
- **Next step:** reproduce with engine_bench.py, fix the group subject in the parser handler
- **Decisions:** –
- **Baselines / artefacts:** HEAD e045f81e, PARSER_VERSION 1217
- **Known failures:** baseline reds: `test_config_and_workers.py::...test_shipped_config_json_parses_and_is_the_source_of_truth` (local config.json missing), `test_dynamic_analysis.py::...test_worker_pool_bounds_concurrent_jobs` (timing-flaky)
- **Residue:** –

## BUG-112 · "Caves you control have ..." binds a creature group

- **Started / last update:** 2026-12-22 / 2026-12-22
- **Goal of this run:** close the ticket (singularize caves → cave)
- **Done:** –
- **In progress:** delegated to ticket-worker
- **Next step:** fix singularize/object_scope, add parser test
- **Decisions:** –
- **Baselines / artefacts:** HEAD e045f81e, PARSER_VERSION 1217
- **Known failures:** baseline reds: `test_config_and_workers.py::...test_shipped_config_json_parses_and_is_the_source_of_truth` (local config.json missing), `test_dynamic_analysis.py::...test_worker_pool_bounds_concurrent_jobs` (timing-flaky)
- **Residue:** –

## MEC-194 · Extra votes, finished voting, repeated villainous choices

- **Started / last update:** 2026-12-22 / 2026-12-22
- **Goal of this run:** engine primitive + hand-authored cards (worktree track, no parser edits)
- **Done:** –
- **In progress:** delegated to ticket-worker
- **Next step:** grep voting mixin, build primitive, author the ticket's cards
- **Decisions:** –
- **Baselines / artefacts:** HEAD e045f81e, PARSER_VERSION 1217
- **Known failures:** baseline reds: `test_config_and_workers.py::...test_shipped_config_json_parses_and_is_the_source_of_truth` (local config.json missing), `test_dynamic_analysis.py::...test_worker_pool_bounds_concurrent_jobs` (timing-flaky)
- **Residue:** –

## MEC-196 · Turn a permanent face down in place

- **Started / last update:** 2026-12-22 / 2026-12-22
- **Goal of this run:** engine primitive + hand-authored cards (worktree track, no parser edits)
- **Done:** –
- **In progress:** delegated to ticket-worker
- **Next step:** build turn_face_down effect for battlefield permanents, author the ticket's cards
- **Decisions:** –
- **Baselines / artefacts:** HEAD e045f81e, PARSER_VERSION 1217
- **Known failures:** baseline reds: `test_config_and_workers.py::...test_shipped_config_json_parses_and_is_the_source_of_truth` (local config.json missing), `test_dynamic_analysis.py::...test_worker_pool_bounds_concurrent_jobs` (timing-flaky)
- **Residue:** –

## MEC-188 · Fixed-count time counters and granted suspend

- **Started / last update:** 2026-12-22 / 2026-12-22
- **Goal of this run:** engine primitive + hand-authored cards (worktree track, no parser edits)
- **Done:** –
- **In progress:** delegated to ticket-worker
- **Next step:** extend exile/time-counter primitives, author the ticket's cards
- **Decisions:** –
- **Baselines / artefacts:** HEAD e045f81e, PARSER_VERSION 1217
- **Known failures:** baseline reds: `test_config_and_workers.py::...test_shipped_config_json_parses_and_is_the_source_of_truth` (local config.json missing), `test_dynamic_analysis.py::...test_worker_pool_bounds_concurrent_jobs` (timing-flaky)
- **Residue:** –
