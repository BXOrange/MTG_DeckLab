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

## ENG-72 · Structured target frames replace `TargetSpec.kind` strings (S0b, part 3)

- **Started / last update:** 2026-12-07 / 2026-12-07
- **Goal of this run:** Work the ticket in committed milestones. (M1) Inventory and design: every target kind string emitted (parser-MODELED and hand-authored, top-level and per-slot `*_target_kind` / `*_kind` keys), how each is decided today (`TARGET_FRAMES` entries, the `kind ==` / `kind in (` branches in `game/targeting.py`, the generated graveyard unions, `creature_filter`), and the frame data shape (object class / card types, zone, controller or owner scope, qualifiers from the ENG-70/71 vocabularies and filter keys) as pure data on the parser side, validated like ENG-71 frames. (M2) `legal_targets` decides from the frame alone; every kind string maps to a frame through a compatibility map; a full-cache test shows legal-target sets are unchanged on sample boards for every kind. (M3) The parser `TARGET` grammar and hand-authored specs emit frames; the placement enumerations `destination`, `rest_destination`, `hit_destination`, `chosen_fate` become frame values. (M4) The per-slot target kinds of multi-target types become slot-qualified frames; the kind-string branches are gone; close.
- **Done:** M1 and M2 built, suites running (see Next step). **M1** `backend/scripts/target_kind_inventory.py` (kept; reads the `build_param_frames.py --specs-cache` pickle) and the frame shape `backend/mtg_analyzer/parser/oracle/target_frames.py` (pure data, no `game/` imports). **M2** `game/targeting.py` decides from the frame alone (3,529 -> about 2,600 lines; `TARGET_FRAMES`, `TargetFrame`, the type-predicate and graveyard-filter tables and all 26 `kind ==` branches are gone; `ALLOWED_TARGET_KINDS` is derived from the frames). Equality test `tests/test_eng72_target_frames.py` against `tests/data/eng72_target_golden.json.gz` (recorded from HEAD by `scripts/record_target_golden.py`; board `tests/support/target_boards.py`): 58,331 scenarios over 1,572 kinds, 0 differences.
- **M3a done (uncommitted):** the spec form of a requirement is a frame under the existing kind-slot keys (no new key: 782 distinct keys, 808 effect types unchanged). `target_frames.KIND_SLOT_KEYS` (18 keys; `attach_kind`, an equip cost kind, and `defender_kind`, an attack defender, look like slots but are not requirements) takes a kind string, a referent word or a `Frame.to_dict()` mapping; `frames.py` regenerated (`dict` added to those 18 domains only, `--check` clean); `frame_check.node_violations` fails closed on a mapping that is not a closed, named frame (`target_frames.slot_problems`); `operands.lower_target_frames`, called by `EffectRegistry.create`, hands the effect class the canonical kind of the frame (`target_frames.canonical_kind`, the compatibility map read backwards). 31 kinds are synonyms (identical frames, e.g. `graveyard_types_creature_land` / `graveyard_creature_or_land`, `creature_including_self` / `creature`); the shortest spelling is canonical. Decision, spec form: the full `Frame.to_dict()` (about 240 bytes per requirement, 120 to 320), not a compact reference, because a reference is the kind string again; `honours` rides in the dict as part of the frame. Until M4 a requirement must be one of the named frames. No emitter changed, so parser output is unchanged (no PARSER_VERSION bump; lock re-pinned). Tests: `tests/test_eng72_frames_in_specs.py` (16). The `spec -> target_frames` function-scoped import is allowlisted in `tests/parser/oracle/test_import_graph.py` with its reason.
- **Frame shape (M1):** `Frame(pools)`; `Pool(object in permanent|card|spell|ability|player, zone, terms, scope, exclude_source, targetable, honours, attached, emit_controller, living, relation, stack_category, attach_host)`; `Term` = a conjunction of `types / all_types / not_types / subtypes / not_subtypes / type_line_words / supertypes / not_supertypes / token / name / states / keyword_family / counters / color_class / face_down / subtype_from_filter`. A pool's `terms` are a disjunction. `honours` lists the spec qualifiers the pool reads (color, mana_value, creature_filter, subtype, exclude_legendary, spell_filter, stack_source_filter, active_player, player_relation), recorded per pool exactly as the v1164 branches did. Validation: `frame_problems`, `Frame.from_dict` (unknown fields and out-of-vocabulary values raise).
- **In progress:** M3a built (see Done). Verified: default tier 1 failed (known config.json) / 29,417 passed / 526 skipped; `--full-cache` 2 failed / 29,928 passed / 14 skipped, the second failure being `tests/test_eng71_frames.py::test_the_frame_module_is_in_sync_with_its_generator` hitting the 20 s default timeout in this run (it passes in 217 s for the file with `--timeout=600`, so the frame module is in sync; load-dependent, not a product failure). M1/M2 committed at 8c99cc46; BUG-96 (a5f4aa2d) fixed deviation (1). Documented M2 deviations (2)-(5) stand: (2) `legendary_permanent` reads the layered supertype; (3) `creature_filter` receives `trigger_event`, an unresolvable mana-value dict fails closed; (4) `exclude_source` applies to every pool; (5) the two blocking-relation kinds with no source return [] instead of raising.
- **Next step:** M3b. Emission seam: parser-internal composition (about 1,500 reads of kind strings in the segmenter, handlers and catalogue) keeps building names; the finished spec carries frames, written in place by `AbilitySpec._clamp_params` (the one visitor of every effect node, parser and hand-authored alike), so authored files keep their readable kind names. Then fix the readers that see raw spec params before `EffectRegistry.create` (binder tables at `binding/core.py` ~3544, `search_mixin`, `continuations`, scripts, tests asserting `params["target_kind"] == "<name>"`), bump PARSER_VERSION, zero-loss diff against a5f4aa2d. Then M3c (referent vocabulary, placement enumerations), then M4.
- **Decisions:** Selected by the orchestrator: directive work order item 2, strictly after ENG-71 (closed at 94f54325). The directive's growth rules are exempt only for what this ticket's scope names (the frame representation and its keys); no new effect types. `game/targeting.py` is 3,529 lines: if this work needs it to grow, split it along a cohesive seam first as its own commit, keeping public imports stable.
- **Baselines / artefacts:** HEAD 94f54325, PARSER_VERSION 1175. Ticket text (v1164): 1,572 allowed kinds (125 hand-named type × scope combinations, 1,447 generated graveyard unions); `TARGET_FRAMES` (`targeting.py:1722`) decomposes 101 of the 125; 34 `kind ==` branches (at 94f54325, `grep -c "kind ==\|kind in ("` = 37, `kind ==` = 31); `creature_filter` 49 mentions in `targeting.py`. Coverage: 27,714 / 35,444 total, 27,156 / 32,595 Commander-legal. §9: 808 effect types, 1,081 handler rows, 782 distinct param keys. Full-cache at 94f54325: 30,162 passed, 14 skipped, 1 known failure.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** —
