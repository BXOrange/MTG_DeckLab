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
- **Done (built + tested, 23 new tests in test_par249_token_names_creating_card.py):** <bullets — what is finished, with file/test names>
- **In progress:** <current unfinished implementation>
- **Next step:** <concrete next action>
- **Decisions:** <choices made and why, so they aren't re-litigated>
- **Baselines / artefacts:** <snapshot paths, measured numbers, PARSER_VERSION>
- **Known failures (corrected; final full-cache recheck pending):** <red tests and whether they are ours or pre-existing>
- **Residue:** <what is still open once a run ends part-done — clusters, blockers, cards>
```

## PAR-300 · Counters

- **Goal:** Complete the open counter-family package (`P2 Marken`), validating parser claims and executable effects.
- **Delivered:** Parser v919 preserves exact P/T counter identities, supports elided placement, loyalty/lore placement, scoped groups, plural/created recipients, existing-kind choices and characteristic/X-scaled removal. Counter donors can differ from targeted or grouped recipients, retaining chosen-host exclusions and missing-kind checks. Source copies preserve each kind/quantity and last-known information; explicit source counter gates are checked at triggering and resolution without changing the later firing-object pronoun. Optional targets use the shared target-choice composition. Counter moves retain player allocations, minimums, placement prohibitions and exact zone visits across choices. Class-level designations remain distinct from counters; extracted movement/removal modules retain public imports.
- **Validation:** 1,005 targeted/full-cache checks passed, including full-pool binding, handler-shadowing invariants and parser version lock. Reference-family tests verify a real Addendum cast, source death, replacement ordering and clone/resume. Non-HTTP backend Full-Cache run: 23,494 passed / 2 skipped; its sole failure exposed missing frames for plain planeswalker/battle targets. Both frames were added; all 509 checks in the complete targeting/counter-reference/parser-target modules passed afterward. Fixed-pool comparison of 35,095 cards against v913: 46 newly modeled, no coverage regressions; four existing specs intentionally correct counter identity/recipient. Official v919 coverage: 25,332 / 35,511 (71.3%); Commander-legal 24,782 / 32,604 (76.0%). Documentation and both localized status rows agree. A complete green backend run remains required before closure.
- **Known limitation:** The full HTTP suite hits the 20s timeout in `tests/api/test_api_solo.py::test_each_request_returns_after_one_action[3]`; this also reproduces on unchanged HEAD.
- **Residue:** The v916 counter-family scan identified 356 unclaimed sentences across 331 cards; this predates the subsequent movement/reference additions. Remaining families include event counter-kind copies (Aragorn, Bold Plagiarist, Captain Marvel), distributions, threshold/transform bookkeeping, time/suspended-card operations, missing keyword-counter readers and unusual individual shapes. These are open requirements, not a completed ticket.
- **Next step:** Complete the remaining shared counter families, repeat full-pool semantic and coverage checks, synchronize delivered documentation/status, then close PAR-300 only once its residue is resolved.
