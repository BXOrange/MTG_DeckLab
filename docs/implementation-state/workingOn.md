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

- **Started / last update:** 2026-12-21 / 2026-12-21 (milestone 2)
- **Goal of this run:** milestone 1 (popularity order, scan v1204 `backend/data/exports/offene-fragmente-2026-12-21-v1204-zuordnung.jsonl`): Akroma's Will (EDHREC 185, only open sentence "creatures you control gain lifelink, indestructible, and protection from each color until end of turn.") plus every open card sharing that grant shape (keyword lists with "protection from each color" / "protection from <quality>" in a mass "gain" grant).
- **Done:** milestone 1 at PARSER_VERSION 1205: `grant_fixed_protection` (`effect_rows/pump_keywords.py`) now takes a group subject (`SUBJECT`, attached refused) and the "until your next turn" clocks, and strips the Oxford-comma "and ". Gained 1 card: Akroma's Will (both modes, "choose both" with a commander executed in `tests/test_par342_group_protection_grant.py`). Full-pool spec diff: exactly 1 card changed, 0 losses. No new effect type, param key or target kind. Milestone 2 at PARSER_VERSION 1206 (`tests/test_par342_static_grants_and_copies.py`, 14 executed tests): parser rows widened for Auton Soldier and Sakashima the Impostor (copy exceptions: myriad, article-less legendary, delayed `return ~` tail), Liliana of the Dark Realms (one ability, one announced target, the +X/-X half chosen on resolution via `choose_effect_on_resolution` now carrying targets; Pemmin's Aura, Brightling, Endling, Greater Morphling, Multiform Wonder, Shorecrasher Elemental get the same corrected reading, tests for Liliana, Pemmin's Aura and Brightling), Toxrill (counters "on them"), PuPu UFO (base power = live count), Thrumming Stone (granted ripple N via `grant_spell_keyword.amount`), Ichormoon Gauntlet (two quoted loyalty grants), Debt to the Deathless ("2 times X" = `twice_x`); hand-authored Gond Gate (`lands_enter_untapped` + `affects`) and Sphinx of the Second Sun (`additional_beginning_phase` at `main2`). Side gains of the same rows: Lazav Dimir Mastermind, Lazav the Multifarious, Muddle the Ever-Changing (parse-level only), Rakalite (executed). Spec diff vs 1205: 0 lost, 7 changed (Sarkhan, Soul Aflame: Legendary inside the copy; the six modal cards: one ability instead of two). No new effect type, param key, target kind, handler/static/line row.
- **In progress:** nothing; milestone 2 committed (full suite with `--full-cache` green apart from the config.json test).
- **Next step:** milestone 3: the next most popular PAR-342 closers from scan v1204 (re-run `find_fragments.py` against v1206 first; EDHREC order), then the protection cousins ("the chosen color / color of your choice": Kabira Evangel, Floating Shield, Seht's Tiger, Faith's Shield; "each of that permanent's/creature's colors": Samite Elder, Eowyn; "non-human creatures": Spare from Evil; player protection: Absolute Virtue, Cliffside Rescuer, Courageous Resolve, Stasis Coffin; "your choice of" lists: Jodah's Avenger; shared-type group: Crown of Awe; per-land-type conditional: Dominaria's Judgment); Sygg needs the "transforms into ~" head. Wandering Minstrel's "lands you control enter untapped" is now a one-card parser row away (engine takes `affects`); sibling count is 2, below the growth gate's 3, so author it by hand when its other clause (the Minstrel's Ballad chapter trigger) lands.
- **Decisions:** —
- **Baselines / artefacts:** scan v1204: 4,936 open Commander-legal cards; PAR-342 closes 488 (v1205: 487). v1206 full-pool dump diff vs 1205: 35,493 cards, 12 parser gains, 2 hand-authored, 0 lost, 7 changed. Model counts unchanged: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (missing gitignored local config.json); `test_dynamic_analysis.py::...::test_worker_pool_bounds_concurrent_jobs` is timing-flaky under load.
- **Residue:** the rest of PAR-342 (re-measure at v1206; see Next step). Not done from the milestone list: none.
