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

## PAR-300 · Counters

- **Started / last update:** 2026-12-01 / 2026-12-04.
- **Goal:** Complete the measured `P2 Marken` package and validate its gameplay.
- **Done:** PLR-9 v1128 added player-scoped and measured placements, loyalty and lore, host step triggers and threshold gates. The counter checkpoint adds exact P/T kinds, donor/recipient choices, scoped removal and movement, last-known amounts, triggered keyword counters with timestamps, simultaneous placement copies, and announced distributions for targeted spells and triggers. The merge ports the segmenter changes to its split modules and retains PLR-9's measured damage allocations and localization.
- **Distribution milestone:** v1130 chooses untargeted shares at resolution, including target-player groups, measured last-known source amounts and the correct tapped-opponent pool for Crashing Wave. Cleopatra and Katsumasa use the shared filtered, optional multi-target counter row. 123 focused tests passed.
- **Latest milestone:** v1131 adds optional any-number placements, attached and previously targeted counter doubling, Delirium at triggering and resolution, counter-threshold transforms and time counters on cards with Suspend exiled by a play-window effect. 103 focused checks passed, including real card plays and parser locks.
- **Baseline:** v1130 measured 27,571 / 35,295 overall and 26,999 / 32,604 Commander-legal. The fixed pool comparison against v1129 found nine newly parser-modeled cards and zero lost claims. The v1129 axis scan assigned 284 counter fragments across 264 cards, with 133 cards assigned only to this package. v1131 full-cache results remain pending.
- **Residue:** Remaining variable pools, delayed removal, random allocation, other counter-gated actions and suspended cards with their own triggers. Rhino's targeted distribution is covered by gameplay tests.
- **Next step:** Finish v1131 coverage and full-cache validation, then re-run the axis scan to prioritize the remaining shared counter families.
- **Validation environment:** Use the isolated card cache and refreshed raw legality store. Native Windows can time out in dynamic-analysis multiprocessing. Run HTTP serially with PLR-9's example configuration available. Focused logs, coverage ledger and the full fragment scan are in ignored `backend/data`.
