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

## PAR-330 · Face-down piles and separation

- **Started / last update:** 2026-12-07 / 2026-12-07
- **Status:** **Paused** by the 2026-12-07 priority directive in `BACKLOG.md` (no milestone was in progress). Not eligible until ENG-71 is closed and PAR-335 has re-ranked the family tickets; then resume from *Next step*.
- **Goal of this run:** Build the pile shapes (face-down piles, shuffled piles, choose-a-pile, N-pile separation, attacker / blocker piles) for the cards named in the backlog text; the ticket was promoted after its second deferral (PAR-292 → PAR-298), so every card ends built or hand-authored, never routed on.
- **Done:** nothing yet.
- **In progress:** nothing.
- **Next step:** (once eligible again) Read the PAR-292 pile entry in `Done_Backend.md` ("Two-pile splits", `reveal_split_piles` / `separate_piles`) and size each named card with `parser_probe.py blocked` and `understand-card`; group by shared shape (face-down exile pile + later search / manifest; opponent picks a pile; each player separates N piles; combat piles), build the largest shared shape first, hand-author true one-offs.
- **Decisions:** Selected by the orchestrator: anti-rollover priority (deferred twice).
- **Baselines / artefacts:** PARSER_VERSION 1164. v1164 full-pool scan `backend/data/exports/offene-fragmente-2026-12-07-v1164-vollpool*`. Coverage (`coverage_report.py --no-db`): 27,733 / 35,444 total, 27,167 / 32,595 Commander-legal.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** —

## ENG-74 · Behaviour evidence for MODELED claims

- **Started / last update:** 2026-12-07 / 2026-12-08 (M4 built, uncommitted)
- **Goal of this run:** Work the ticket in committed milestones, sizing first. Proposed split (the M1 worker confirms or revises it): (M1) full-cache satisfiability check (every static/anthem/grant filter can match some object under the ENG-70 vocabularies; every target frame has a possible legal target class) plus the routed per-(type, key) value subsets (`PLAYER_SCOPE_SUBSETS` consumer-traced, ENG-72 placement words, `player_hexproof` `keywords`); (M2) evidence level per card (`parsed` / `bound` / `executed`) in the coverage ledger and `coverage_report.py`, with a non-destructive ledger migration; (M3) opt-in `engine_bench`-based smoke tier that boards each MODELED card, casts/activates/triggers it in a standard scenario, flags exceptions and no-op resolutions, and records `executed`; (M4) Engine-Status tab shows `executed` separately from `bound` (browser-verified).
- **Done:** M1 (uncommitted): `parser/oracle/satisfiability.py` (filter dicts and target frames lowered to a `Shape`, judged against the types/subtypes/supertypes/colours an object of its class can have; no `game/` imports; wired into `AbilitySpec.vocabulary_violations`, so validate raises and the gate leaves the clause unclaimed); `parser/oracle/type_key_words.py` (`TYPE_KEY_WORDS`, 119 (effect type | `@parent key`, key) rows, applied by `vocabulary.vocabulary_violations` after the per-key check; incl. `player_hexproof.keywords` and the `optional.acting` / `dig_until.rest_destination` cases); `tests/test_eng74_satisfiability.py`; §9 rule 6 note in `14_PARSER_GRAMMAR_DESIGN.md`. Result: 0 MODELED cards fail the satisfiability check (front faces, castable back halves, hand-authored catalogue), 0 dropped by the narrowing except Goldbug's back half until its `subtype_spells_you_control` row was added (the baseline must include `castable_back_half` specs, `card_coverage`).
- **In progress:** M1 close (uncommitted). Plain suite: 29,591 passed, 531 skipped, 3 failed (fixed since: import-graph allowlist entry `spec -> satisfiability`, parser lock re-pinned without a PARSER_VERSION bump because the pool output is unchanged: `parser_probe diff` +0 newly covered / -0 regressed; the third is the known config.json failure). `--full-cache` (after the fixes): 30,110 passed, 14 skipped, 1 failed (the known config.json one). `build_param_frames.py --check` clean; counts unchanged (780 param keys, 343 parser types). M1 is ready to commit; the orchestrator decides whether the stricter gate warrants a PARSER_VERSION bump (none made).
- **Done (M2, uncommitted):** `card_evidence` table (additive, `CREATE TABLE IF NOT EXISTS`) plus `EVIDENCE_LEVELS`/`evidence_rank`/`set_evidence`/`get_evidence` in `services/coverage_db.py`; `scripts/behaviour_evidence.py` (`bind_probe`, `failure_category`, `measure_evidence`); `scripts/coverage_report.py` `--evidence` flag, histogram per EDHREC bucket, bind failures by category, `--json` `evidence`; `tests/test_eng74_evidence_levels.py` (6). Evidence row valid only for the card's current `content_hash` (embeds PARSER_VERSION); a valid `executed` row survives a successful re-bind, a bind failure drops to `parsed` with the error. Real ledger: 27,714 covered cards all `bound`, 0 bind failures; written by attaching a copy-run's `card_evidence` so `card_coverage`/`snapshots` stayed byte-identical (backup in scratchpad `coverage.db.bak`).
- **Done (M3, uncommitted):** `scripts/smoke_modeled.py` (real `GameSession` dispatch over a standard two-player board; per-kind drivers: cast/play with offered targets and divisions, activations re-offered each time, first mana ability, static via the other permanents' derived characteristics, a bounded two-turn walk for triggers; generic first-option choice answering; outcomes `ok/no_op/unreached/pending_choice/not_castable/skipped_kind/exception`; only `ok` writes `executed` via `record`); `--smoke` option and `smoke` marker in `tests/conftest.py`; `tests/test_eng74_smoke.py` (12 default + 7 `--smoke` real cards); OPERATIONS.md tier note. Full pool (27,714 covered cards, 36-40 min, one process): ok 17,268, no_op 4,394, unreached 2,989, not_castable 1,146, skipped_kind 1,863, pending_choice 39, exception 15. Real ledger: the `ok` rows merged as `executed` (17,268; 10,446 stay `bound`) by attaching a scratch copy's `card_evidence`; `card_coverage`/`snapshots` untouched (backup `coverage.db.bak2` in the scratchpad).
- **Done (M4, uncommitted):** `GET /api/cards/coverage-by-set` rows gain `executed` and `bound` (covered cards whose ledger evidence row is valid, i.e. its hash equals `content_hash(card)`, at that level; `null` when the ledger file or `card_evidence` table is absent); read via new `coverage_db.read_evidence_levels` (one query, sqlite `mode=ro` URI: never creates the file, directory or tables; `CoverageDatabase.__init__` would) behind a `get_coverage_ledger_path` dependency; `implementationStatusView.js` adds Ausgefuehrt/Gebunden columns, a total line and a legend (dash for null), de/en `status.col.executed|bound`, `status.evidenceSummary|evidenceLegend`, table width in `game-loading-status.css`, one paragraph each in `user-docs/{de,en}/08_engine_status.md`; `tests/api/test_api_coverage_by_set_evidence.py` (4). Browser check: totals 27,714 covered / 17,268 executed / 10,446 bound; ledger unchanged (row counts 35,493 / 1,240 / 27,714 and sha1 identical before/after; backup `coverage.db.bak3`).
- **Next step:** close ENG-74. Routing candidates from the smoke findings from the smoke findings: the 15 `exception` cards (e.g. `all_requirements_satisfiable` raising TypeError on `count: "x"`, a `$die` placeholder reaching `int()` at bind time, GameObject passed where a player is expected in `exile_control`, offered targets refused by `activate_ability`/`cast_spell`).
- **Sizing (M2-M4, measured):** M2 about 250 lines (coverage_db.py, coverage_report.py, a test on an in-memory ledger incl. migration of an old-schema file); bound cost trivial. M3: prototype of board + cast + `resolve_until_stable` with engine_bench helpers measured 4.9 ms/card (100 random MODELED cards: 82 ok, 9 pending choice, 5 not castable, 4 cast raised ValueError, 0 unexpected exceptions), so 26k cards is about 2-3 min single process: no worker pool or sharding needed; opt-in as `scripts/smoke_modeled.py` (writes `executed` rows) plus a `smoke` pytest marker skipped by default like `full_cache`. Risk is the oracle for no-op detection and per-kind drivers (activated / triggered / static / modal / needs-target), not runtime. M4: new field on an Engine-Status API row plus `implementationStatusView.js` + i18n + browser check; needs M2 data to exist.
- **Decisions:** Selected by the orchestrator under the owner's 2026-12-07 instruction "complete all ENG tickets" (last open ENG ticket, after ENG-69 and ENG-75).
- **Baselines / artefacts:** HEAD 700f35f7, PARSER_VERSION 1180. Counts: 803 effect types, 1,069 handler rows, 780 param keys. Full-cache at 700f35f7's tree: 30,076 passed, 14 skipped, 1 known failure.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue (after M1):** (1) `TYPE_KEY_WORDS` is observation-closed (pool + catalogue emissions per pair, consumer literals checked only for the three named cases): a future handler emitting a consumer-read but unobserved word fails closed until it adds the word; documented in the module docstring. (2) Trigger-dict contexts (`caster_relation`, `recipient_relation`, trigger `chooser`) and the `as` / `per_player` / `keywords` keys keep their per-key sets (one binder consumer or a catalogue vocabulary). (3) Satisfiability reads only filter dicts under `*filter`/criteria-style keys and `{pools}` frames, not effect-param-level `subtype` values (those are values like amass types, judged by BUG-92) and not named-kind strings (`KIND_FRAMES` is checked in a test). (4) The existing `test_every_modeled_spec_uses_vocabulary_values` walks front faces only; the new full-cache tests include castable back halves.
