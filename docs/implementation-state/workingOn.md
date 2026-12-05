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

- **Started / last update:** 2026-12-01 / 2026-12-05.
- **Goal:** Complete the measured `P2 Marken` package and validate its gameplay.
- **Done:** Player-scoped and measured placement, exact P/T kinds, loyalty/lore, keyword timestamps, counter kind and recipient choices, placement copies, announced and resolving distributions, delayed removal, and counter-gated actions. Placement and movement preserve original zone visits and account for replacements.
- **Done:** Individual last-counter and batch removal events, exact and optional group payments, counter transfers, paid reanimation (Magnanimous Magistrate), and removal tallies feeding follow-up effects. Confront the Past and Aid the Fallen reuse planeswalker target filters.
- **Done:** Kicked Jace copies with one starting loyalty, Roalesk's independent proliferations, non-hand cast riders, exact-visit Convoke receipts, and live Fading/Level Up recipient filters. Parser changes are tracked in `PARSER_VERSION_HISTORY.md`.
- **Verification:** v1154: full backend run with `--full-cache` passed (29,714 passed, 14 skipped). Overall 27,605 / 35,444, Commander-legal 27,041 / 32,595, 40 additional supported cards with zero losses against v1131 on the same pool.
- **Residue:** The v1154 full-pool scan assigned 231 fragments on 215 cards to `P2 Marken`, with 101 cards assigned only to this package. In-scope clusters include poison counters for previous-object and damage-source controllers. Orcish Catapult is Astral-only and outside Commander, but its random target count, target selection and divisional assignment are still in the full-pool package. Face-up counter replacements are assigned to PAR-302.
- **Next step:** Continue the controller-scoped poison cluster with Pistus Strike and Reaper of Sheoldred. Keep controller and zone-visit semantics when the source or recipient changes zones.
- **Validation environment:** Use the isolated card cache and a refreshed raw legality store. The configuration regression requires the example at the default local path in an isolated test checkout. Keep HTTP tests serial. Native Windows can time out in dynamic-analysis multiprocessing.
