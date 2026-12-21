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

## PAR-342 · Static and quoted grants, P/T and keywords, characteristics, text changes

- **Started / last update:** 2026-12-21 / 2026-12-21
- **Goal of this run:** milestone 1 (popularity order, scan v1204 `backend/data/exports/offene-fragmente-2026-12-21-v1204-zuordnung.jsonl`): Akroma's Will (EDHREC 185, only open sentence "creatures you control gain lifelink, indestructible, and protection from each color until end of turn.") plus every open card sharing that grant shape (keyword lists with "protection from each color" / "protection from <quality>" in a mass "gain" grant).
- **Done:** milestone 1 at PARSER_VERSION 1205: `grant_fixed_protection` (`effect_rows/pump_keywords.py`) now takes a group subject (`SUBJECT`, attached refused) and the "until your next turn" clocks, and strips the Oxford-comma "and ". Gained 1 card: Akroma's Will (both modes, "choose both" with a commander executed in `tests/test_par342_group_protection_grant.py`). Full-pool spec diff: exactly 1 card changed, 0 losses. No new effect type, param key or target kind.
- **In progress:** nothing; milestone 1 committed (full suite with `--full-cache` green apart from the config.json test).
- **Next step:** the remaining protection-grant cousins each need a new quality source: "the chosen color / color of your choice" (Kabira Evangel, Floating Shield, Seht's Tiger, Faith's Shield), "each of that permanent's/creature's colors" (Samite Elder, Eowyn), "non-human creatures" (Spare from Evil), player protection (Absolute Virtue, Cliffside Rescuer, Courageous Resolve, Stasis Coffin), "your choice of" lists (Jodah's Avenger), shared-type group (Crown of Awe), per-land-type conditional (Dominaria's Judgment). Sygg is blocked by its "transforms into ~" trigger head, not the grant. Then continue down the rest of PAR-342 by popularity.
- **Decisions:** —
- **Baselines / artefacts:** scan v1204: 4,936 open Commander-legal cards; PAR-342 closes 488.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (missing gitignored local config.json); `test_dynamic_analysis.py::...::test_worker_pool_bounds_concurrent_jobs` is timing-flaky under load.
- **Residue:** the rest of PAR-342 (487 closing cards at v1205; see Next step for the protection cousins).
