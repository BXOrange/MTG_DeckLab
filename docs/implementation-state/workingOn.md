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

- **Started / last update:** 2026-12-01 / 2026-12-01
- **Goal of this run:** Work the measured `P2 Marken` package cluster by cluster (largest card unlock per effort first), including the named residue in the backlog text (Cleopatra, Katsumasa, Master's Guidance, Rhino).
- **Done:** (uncommitted) parser: `effect_rows/counters_blocking.py` (target-player group counters via `group_player`; new row `add_counters_measured` over `parse_amount_phrase`), `effect_rows/shared.py` (`loyalty`/`lore` un-reserved), `segmenter/effect_body.py` (`name_counted_counters_referent`: "if N or more K counters on it, remove them [and X]" respelled, removal moved last), `segmenter/line_rows_abilities.py` (step trigger naming `equipped/enchanted creature` reads the host: Ring cycle), `catalogue/clause_primitives.py` (`counters on it if it's a <type>` stamped on the chosen referent: Teyo x2). Tests: `tests/test_par300_counters.py` (24 pass), `tests/test_par135_named_counters.py` updated (loyalty/lore no longer reserved; pinned `test_reserved_kinds_stay_unclaimed` loyalty branch replaced). First diff vs HEAD: +26 / -0 regressed (before the counter-gate and Ring edits).
- **In progress:** nothing; ready for review/close.
- **Next step:** Round 1 (v1128, +41) is committed. Before building more: (1) check the official rulings with understand-card `rulings` for every family round 1 claimed (round 1 read Hardened Scales, Doubling Season, Contagion Engine and Pestilent Haze from memory only; also the Rings, Rikala, Cursed Recording, Hostile Hostel, Broodlord, Way of the Mentor, Teyo) and fix any mismatch with an engine test; (2) verify Broodlord's real ETB X through the cast path (RULE 107.3m); (3) re-check the backlog-named leftovers (Katsumasa, Master's Guidance, Rhino Terrible Trampler, Cleopatra) with `parser_probe.py`. Then the next shape: the "for each kind of counter" family (5) or double-the-number.
- **Decisions:** Selected by the orchestrator: highest `only` count among open tickets at v1126 (192).
- **Baselines / artefacts:** v1127, 27,475 / 35,444 covered (fresh parse). v1126 scan (`find_fragments.py --all-cards --axes`, /private/tmp/claude-501/-Users-berndzacharias-Repositories-MTG-DeckLab/ec3b3e01-b7c8-4199-8268-bfea01cb0667/scratchpad/ff11/): `P2 Marken` 369 / 343 / 192 (backlog text: 403 / 374 / 190 from an older scan).
- **Known failures:** None. The config-file test needs the ignored local config path; runs use the bundled example there temporarily.
- **Residue:** Unclaimed after this run (single-card or needs new primitives): Strixhaven Stadium (that player loses the game under a damage trigger), Primal Amulet (may remove-and-transform as one optional step), Jace's Projection / Gideon's Company (target `<planeswalker subtype>` planeswalker), Ajani Resolute (lowercase name `ajani`), Faithbound Judge (enchanted player loses), `for each kind of counter` family (Maulfist, Skyship Plunderer, Powerful Broker, Dramatist's Puppet, Quarry Hauler), move-counters family, double-the-number family, `distribute` with where-x/that-many; divided counters use the engine's existing even auto-split, not a player-chosen division (RULE 601.2d simplification). Known limit: "distribute N counters among any number of targets" splits evenly (PAR-15 simplification, shared with divided damage) instead of the division announced at cast (RULE 601.2d).
