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

## MEC-186 · Players divide combat damage themselves

- **Started / last update:** 2026-12-15 / 2026-12-15 00:00
- **Goal of this run:** The whole ticket: RULE 510.1c-d free division of combat damage (attacker among its blockers, blocker among the attackers it blocks; trample lethal-first floor, RULE 702.19), asked only when more than one legal division exists, validated server-side, bot default = today's auto-assignment, board dialog reusing the damage-division widget.
- **Done:** —
- **In progress:** —
- **Next step:** Read `combat_mixin` combat damage step (`_assign_blocked_attacker`, `_split_blocker_damage`, Banding even split, first/double strike steps), `continuations.open_choice`/`resolve_choice`, and the spell damage-division widget in `gameBoard/castController.js`; design the per-step pending choice (one prompt per player covering all their creatures, RULE 510.1 simultaneous assignment) and build engine first with real-engine tests.
- **Decisions:** Owner chose MEC-186 on 2026-12-15 (loop prompt said MEC-182, which is closed). CR 2026-11-06: no damage assignment order; division among blockers is free, only trample requires lethal to every blocker first.
- **Baselines / artefacts:** PARSER_VERSION 1192; counts 1,081 rows / 808 types / 783 parser keys.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (missing config.json, pre-existing).
- **Residue:** —

## ANA-7 · Commander Brackets beta update (2026-12-14)

- **Started / last update:** 2026-12-15 / 2026-12-15
- **Goal of this run:** The whole ticket.
- **Done:** Ticket filed; source read (magic.wizards.com, commander-brackets-beta-update-december-14-2026).
- **In progress:** `frontend/src/js/deckAnalysis.js` (GAME_CHANGERS, fast-mana set, `suggestBracket`, combo impact), `analyzeView.js`, locales.
- **Next step:** Implement the rules, verify in the browser, update docs.
- **Decisions:** The verdict stays a minimum bracket (lower bound); the combo turn estimate stays as information but no longer affects the bracket.
- **Baselines / artefacts:** none.
- **Known failures:** none.
- **Residue:** none.
