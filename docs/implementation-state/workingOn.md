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

## ENG-73 · ISA growth gate and alias consolidation

- **Started / last update:** 2026-12-07 / 2026-12-07
- **Goal of this run:** Work the ticket in committed milestones. (M1) The growth gate: a test fails when an effect type is registered without an `isa.py` classification (instruction, or alias with an ENG-71 frame), or when a one-card special is registered under `game/effects/` instead of behind `game/card_catalogue/`; `PARSER_VERSION_HISTORY.md` entries record handler rows, effect types and param keys from now on (a check or generator, not memory). (M2) `player_hexproof` + `player_shroud` → one type with a `keywords` param. (M3) Collapse aliases that only parameterize their instruction into params, largest first (`create_continuous_effect` 84, `move_object` 51, `exile` 39, `copy_object` 26); retired names stay accepted until no spec emits them, then leave the registry. (M4) Card-named runtime modules (`blitzwing.py`, `megatron.py`, `optimus_prime.py`, `flamewar.py`, `dragon_brothers.py`, …) move behind the catalogue. (M5) Routed param spellings: `exclude_self` → `excludes_source`, `times` through the amount lowering, `kind_if_flag["kind"]` as a kind slot, `attach_kind` closed vocabulary. Exit: effect-type and handler-row counts reported and below the baseline; zero-loss diff.
- **Done:** M1 (gate): `backend/tests/test_eng73_growth_gate.py` (classification as a kept class + alias has frame, placement allowlist of 72 specials under `game/effects/`, ceilings 808 types / 1,081 rows / 782 keys, history-count suffix check), `backend/scripts/model_counts.py` (prints the `Model counts:` suffix), `14_` section 9 rule 5 note. No parser change, no version bump.
  M2: `player_shroud` merged into `player_hexproof` with the existing `keywords` key (one `player_keywords` static, `continuous.PLAYER_KEYWORDS`); retired name removed outright (only the parser emitted it); PARSER_VERSION 1177 with the counted history entry; lock, `frames.py`, `EFFECT_TYPES.md` regenerated; zero-loss +0/-0 (27,714 covered); counts 807 types / 1,081 rows / 782 keys; ceiling lowered to 807. Test: `backend/tests/test_eng73_player_keywords.py`.
- **In progress:** final full-cache run for M1+M2, then orchestrator commits.
- **Next step:** M3 (not started): collapse aliases that only parameterize their instruction, largest first (`create_continuous_effect` 84). Lower `EFFECT_TYPE_CEILING` in `tests/test_eng73_growth_gate.py` with every merge; append `model_counts.py --keys` output to each history entry.
- **Decisions:** Selected by the orchestrator: directive work order item 3 (ENG-73 and ENG-74 "in either order"; equal standing, lower ID). Tenth and last ticket of this grind run.
- **Baselines / artefacts:** HEAD f337314a, PARSER_VERSION 1176. `isa_report.py --registry`: 808 registered effect types (366 alias, 135 continuation_pair, 128 instruction, 77 static, 72 one_card_special, 25 replacement, 5 composition per `EFFECT_TYPES.md`); 1,081 handler rows; 782 distinct param keys. Full-cache at f337314a: 29,995 passed, 14 skipped, 1 known failure.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** —
