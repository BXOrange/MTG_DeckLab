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

## PAR-293 · P/T, keyword grants and characteristics

- **Started / last update:** 2026-11-29 / 2026-11-30
- **Goal of this run:** Close the remaining characteristic-change cards (Cosmium Confluence, Optimus Prime, Animate Spell).
- **Done:** Fixed protection grants, single-stat and P/T-plus-keyword effects, group and pronoun binding, exact P/T target qualifiers, counter-driven effects (Gideon, Possessed Goat), temporary Equipment with Equip. v1094: an untargeted counter recipient is "it" for the following sentences, also across the recipient choice and repeated modes (Cosmium Confluence); "Turn target permanent you control to its other face" transforms the chosen permanent; a source characteristic change plus a group keyword grant under one end-of-turn duration (Optimus Prime, Inspiring Leader). Gameplay regressions in `test_par217_becomes.py`.
- **In progress:** nothing.
- **Next step:** User decision on Animate Spell (see Residue). Once decided, close PAR-293.
- **Decisions:** Read protection against opponents through the current controller and take spell colors from the exact stack item. Record only verified card gains.
- **Baselines / artefacts:** v1094 has 26,949 covered of 35,444 (76.0%), +7 vs v1093 (26,942); no lost-card diff run. `--full-cache` 28,852 passed / 14 skipped.
- **Known failures:** None. The config-file test needs the ignored local config path; runs use the bundled example there temporarily.
- **Residue:** Animate Spell only. Its "Enchant instant or sorcery spell on the stack" is unclaimed; it needs an Aura attached to a stack object, a "becomes attached" trigger, putting that spell card onto the battlefield as a creature with P/T = its mana value, and "owner sacrifices it unless they cast it" on leaving. No primitive exists. **User decision:** promote to its own MEC ticket (and close PAR-293), or hand-author with a new "Aura on a stack object" primitive.
