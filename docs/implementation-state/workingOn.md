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

## PAR-297 · Tokens and copies

- **Started / last update:** 2026-12-01 / 2026-12-01
- **Goal of this run:** Work the measured `P2 Spielsteine` and `P2 Kopie` packages cluster by cluster (largest card unlock per effort first), starting with the measured "create an x/x <token>, where x is ..." shape and the PAR-285 close items, reusing the PAR-294 token replacements.
- **Done:** (v1119, +60 MODELED / 0 lost vs 1118, probe) x/x token sizes with where-X (`create_token_xx_size`), untapped "that's attacking" suffix, two different tokens in one create, predefined Role tokens + SBA 704.5z / unattached Aura token + pronoun forms; tests `backend/tests/test_par297_tokens_and_copies.py` (24).
- **In progress:** nothing running. Review fix done (host-first Role creation); plain suite 28,687 passed / 518 skipped; shadowing + bind 6 passed; coverage 27,320 / 35,444 (77.1%).
- **Next step:** Orchestrator commits; then keep PAR-297 open for the residue or close it.
- **Decisions:** Selected by the orchestrator: highest combined `only` count among open tickets at v1118 (199 + 55 = 254, ahead of PAR-299's 206).
- **Baselines / artefacts:** Sub-shapes of only-cards (v1118, 204 Spielsteine / 61 Kopie only-cards): Role tokens (wicked 5, royal 5, monster 5, cursed 2, young hero 2, sorcerer 2 = ~21), `create an x/x ..., where x is` ~15 solo-clause cards, `whenever ~ enters or attacks, create a` 7, map token 3, heartwood 2; Kopie: `when you cast this spell, copy it` 4, `each other creature becomes a copy` 2-4, long tail of singletons. v1118, 27,260 / 35,444 covered. v1118 scan (`find_fragments.py --all-cards --axes`, /private/tmp/claude-501/-Users-berndzacharias-Repositories-MTG-DeckLab/ec3b3e01-b7c8-4199-8268-bfea01cb0667/scratchpad/ff6/): `P2 Spielsteine` 383 / 353 / 199, `P2 Kopie` 214 / 203 / 55 (backlog text: 409 / 379 / 206 and 215 / 204 / 53 from an older scan).
- **Known failures:** None. The config-file test needs the ignored local config path; runs use the bundled example there temporarily.
- **Residue:** Official Role ruling #3 (Roles attached at the same moment, e.g. via a doubler: the controller chooses which stays) is not implemented; SBA 704.5z keeps the newest timestamp (documented in `_sba_collect_role_uniqueness`). Brimaz "that's blocking that creature" (needs a blocking-entry primitive); Role forms with a per-creature loop (Asinine Antics, Become Brutes, Twisted Sewer-Witch) and non-predefined Roles (Questing, Huntsman, Chef); Kopie package untouched (singleton long tail; top shape "when you cast this spell, copy it for each time ..." 3 cards, "each other creature becomes a copy of ..." 4 cards); remaining X-size cards (Chainer's Torment half life total, Murgish random 2-6, Wurmquake, Reign of the Pit, Profane Transfusion, Quartzwood Crasher, Stitcher Geralf, Ooze Flux, Rootwire Amalgam).
