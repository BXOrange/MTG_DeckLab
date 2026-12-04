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
- **Last update:** 2026-12-04; parser v923 checkpoint on `feature/par-300-counters`.
- **Delivered:** Exact P/T counter identities; scoped/created recipients; donor/recipient separation; existing-kind choices; characteristic/X-scaled removal; source copies with last-known counters; source gates without losing later pronouns; optional target composition; counter movement with allocations, prohibitions and exact zone visits. Class levels remain designations. Exalted/Decayed counters grant real triggers with layer-6 timestamp ordering. Placement-event copies (Aragorn, Bold Plagiarist, Captain Marvel) retain simultaneous kinds/amounts, placing-player attribution, optional/excluded recipients and subtype rechecks with last-known visits. Compound counter instructions use simultaneous sequence composition. Placement-trigger matching refreshes continuous characteristics, including counter-enabled type changes. Real casts, replacement ordering and clone/resume are covered by `test_par300_placement_counter_copy.py`.
- **Validation:** Broad non-HTTP/full-cache baseline: 23,556 passed / 2 skipped; its two inventory failures were corrected by classifying the new effect as `put_counter` (108 inventory/runtime/version-lock checks green). After the final layer-refresh fix, all 997 counter-family/adjacent checks pass with `--full-cache` (`backend/data/par300-all-counter-runtime922.txt`). Serial HTTP tier: 305 passed / 2 skipped (`backend/data/par300-api922-serial.txt`). Full-pool binding and handler-shadowing passed in the broad run. A complete green backend run remains required before ticket closure.
- **Coverage / artefacts:** Official v922: 25,337 / 35,511 (71.3%); Commander-legal 24,787 / 32,604 (76.0%). The 35,095-card v920→922 comparison gains Aragorn, Bold Plagiarist and Captain Marvel, with zero losses. All eight changed existing cards only gain simultaneous compound grouping (`backend/data/par300-delta920-922.json`, `par300-reviewed-delta922.txt`). Reports use `backend/cache/test/db/cards.db`, the refreshed raw store in `backend/data/par300-test-seed`, and `backend/data/par300-coverage922.db`.
- **Residue:** Distributions, threshold/transform bookkeeping, time/suspended-card operations and unusual individual shapes remain open. The historical 331-card counter cohort still has 321 unmodeled cards at v922, including other clauses (`backend/data/par300-remaining-cohort922.json`); this is not a fresh package assignment scan. Re-run the full fragment-axis assignment before closure.
- **In progress:** v923 targeted counter distributions use shared spell allocations and trigger continuations, retaining X, optional/filter/excluded recipients, illegal slots and copied shares. Broodlord, Cloudspire Skycycle and Rhino execute correctly. Nested composition now preserves separate target groups. Broad regressions: 3,030 passed / 1 skipped (`backend/data/par300-distribution-broad923-second.txt`); 49 focused checks pass after replacement/clone additions (`par300-distribution-replacement923.txt`); real Chromium allocation form passes (`par300-distribution-browser-first.txt`). Unique zero/one-recipient allocations remain inferable; multiple recipients require explicit shares. Version history/lock updated. Coverage/spec measurement running via `backend/data/par300_measure923.py`; full non-HTTP backend verification uses `par300-full923.txt`. New files: `game/effects/counter_distribution.py`, `game/trigger_division.py`, `tests/test_par300_counter_distribution.py`, `frontend/tests/test_counter_distribution.py`.
- **Next step:** Review the v923 spec delta (five gains, zero losses, 20 changed cards) and sync measured coverage (25,342 / 35,511 overall, 24,792 / 32,604 Commander-legal). The broad v923 run hit a Windows dynamic-analysis process timeout. Then implement the remaining distribution families (untargeted choice, variable/bound quantities, delayed removal, random allocation) and continue threshold/time shapes. Measured distribution scope: 19 cards, 17 SOLO upper bounds (`backend/data/par300-distribution-blocked922.txt`). Existing untargeted `previous_subject` distributions still auto-even and need real resolution choices. Re-run the full fragment-axis assignment before closure.
- **Validation environment:** Use `backend/venv_win/Scripts/python.exe` outside the sandbox (Store Python cannot launch inside it). Pass pytest an explicit `tests` path to avoid collecting `backend/data/par300-baseline-tree`. The existing `backend/data/par300_pytest_selector.py` launcher avoids native Windows Solo timeouts; run HTTP serially. Temporary drivers need a `__main__` guard for multiprocessing. Select the refreshed raw legality store explicitly with `MTG_DATA_DIR=backend/data/par300-test-seed` for comparable Commander reports; never point tests at the production cache.
