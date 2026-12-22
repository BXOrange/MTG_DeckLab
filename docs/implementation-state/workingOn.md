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

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 1)
- **Goal of this run:** pytest-xdist in run_tests.py by default, one xdist_group for full_cache_parse users, order dependencies fixed, request-guard waits shortened; counts match serial run.
- **Done:** —
- **In progress:** wave 1 ticket-worker (worktree).
- **Next step:** merge wave-1 worker result, verify counts serial vs parallel.
- **Decisions:** —
- **Baselines / artefacts:** serial `-q` ≈ 13 min, `--full-cache` ≈ 11 min (ticket text).
- **Known failures:** BUG-114's config test fails on a fresh checkout (pre-existing, own ticket).
- **Residue:** —

## PAR-355 · Slot inventory, work queue and parallel pool parse

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 1)
- **Goal of this run:** port the v1218 prototype to `slot_inventory.py`, reproduce its numbers; parallel pool parse with identical results.
- **Done:** —
- **In progress:** wave 1 ticket-worker (worktree).
- **Next step:** merge wave-1 worker result, check reproduction of v1218 numbers (1,815 candidates of 4,559 open).
- **Decisions:** —
- **Baselines / artefacts:** prototype `backend/data/exports/slot-inventory-prototype-v1218/`, PARSER_VERSION 1218.
- **Known failures:** —
- **Residue:** —

## BUG-114 · Config test expects an untracked file

- **Started / last update:** 2026-12-22 / 2026-12-22 (wave 1)
- **Goal of this run:** whole ticket.
- **Done:** —
- **In progress:** wave 1 ticket-worker (worktree).
- **Next step:** merge wave-1 worker result.
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —
