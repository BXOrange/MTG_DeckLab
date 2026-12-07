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
- **Frame shape (M1):** `Frame(pools)`; `Pool(object in permanent|card|spell|ability|player, zone, terms, scope, exclude_source, targetable, honours, attached, emit_controller, living, relation, stack_category, attach_host)`; `Term` = a conjunction of `types / all_types / not_types / subtypes / not_subtypes / type_line_words / supertypes / not_supertypes / token / name / states / keyword_family / counters / color_class / face_down / subtype_from_filter`. A pool's `terms` are a disjunction. `honours` lists the spec qualifiers the pool reads (color, mana_value, creature_filter, subtype, exclude_legendary, spell_filter, stack_source_filter, active_player, player_relation), recorded per pool exactly as the v1164 branches did. Validation: `frame_problems`, `Frame.from_dict` (unknown fields and out-of-vocabulary values raise).
- **In progress:** nothing; M1 and M2 done, uncommitted. Verified: default tier 1 failed (known config.json) / 29,357 passed / 526 skipped; `--full-cache` 1 failed (same known) / 29,869 passed / 14 skipped. Parser lock re-pinned at 1175 (docstring/comment edits only, no parser output change). Inventory (HEAD, specs pickle): 1,572 allowed = 127 hand-named + 1,445 graveyard family (5 scopes x 289 classes = 42 named + 247 type unions); decided by 101 TARGET_FRAMES rows + 26 branches + 1,445 graveyard; 184 kinds emitted by 10,072 cards; two reachable kinds were missing from ALLOWED (`equipment_attached_to_source`, `player_or_planeswalker_or_creature_subtype`), so the real hand-named vocabulary is 129. Not kinds (referent words under `target_kind`, M3 needs a referent vocabulary): attached_permanent 182 cards, source 132, previous_target 94, trigger_subject 51, created 46, equip 9, previous_target_2 8, self_enchant_target 2, first_created 1. Documented deviations: (1) graveyard `nonland_permanent` now reads `is_land`, which is wrongly true for Lander cards (card.py `"land" in btl`); 1 card (Lander Rizzi) differs, file as a BUG; (2) `legendary_permanent` frames read the layered supertype instead of the printed flag; (3) the frame path now passes `trigger_event` to `creature_filter` and fails closed on an unresolvable mana-value dict; (4) `exclude_source` applies to every pool; (5) `creature_blocking_source`/`creature_source_is_blocking` with no source return [] instead of raising.
- **Next step:** M3: specs emit frames (declare the frame key in `param_key_roles.py`, regenerate frames), including `destination`/`rest_destination`/`hit_destination`/`chosen_fate` and a referent vocabulary for the non-kind words above; keep kind strings readable via `KIND_FRAMES` until no spec emits one. Then M4 (per-slot frames, no kind-string reads, close).
- **Decisions:** Selected by the orchestrator: directive work order item 2, strictly after ENG-71 (closed at 94f54325). The directive's growth rules are exempt only for what this ticket's scope names (the frame representation and its keys); no new effect types. `game/targeting.py` is 3,529 lines: if this work needs it to grow, split it along a cohesive seam first as its own commit, keeping public imports stable.
- **Baselines / artefacts:** HEAD 94f54325, PARSER_VERSION 1175. Ticket text (v1164): 1,572 allowed kinds (125 hand-named type × scope combinations, 1,447 generated graveyard unions); `TARGET_FRAMES` (`targeting.py:1722`) decomposes 101 of the 125; 34 `kind ==` branches (at 94f54325, `grep -c "kind ==\|kind in ("` = 37, `kind ==` = 31); `creature_filter` 49 mentions in `targeting.py`. Coverage: 27,714 / 35,444 total, 27,156 / 32,595 Commander-legal. §9: 808 effect types, 1,081 handler rows, 782 distinct param keys. Full-cache at 94f54325: 30,162 passed, 14 skipped, 1 known failure.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** —

## BUG-96 · "Lander" counts as a land: `is_land` is a substring test

- **Started / last update:** 2026-12-07 / 2026-12-07
- **Goal of this run:** Close the ticket: `is_land` follows RULE 205.2a (the card-type word "Land" in the type part of the type line, before the dash, per face), on import (`services/scryfall_client.py:257`), on the back-face builders (`models/cards/card.py` 445, 500) and on load from cached blobs (`Card.from_dict`, line 959, which carries the stored flag forward); `game/effects/life_sacrifice.py:1633` uses a type-word check too.
- **Done:** Filed by the orchestrator from ENG-72 M2's finding; confirmed in the raw store: Lander Rizzi ("Legendary Artifact Creature — Lander Rogue") and the Lander token ("Token Artifact — Lander") are the only type lines with "land" as a non-type substring.
- **In progress:** implemented (helper `models/cards/type_line.py`, 4 sites + card_query), tests `tests/test_bug96_is_land.py` pass; awaiting full-cache run, then orchestrator closes.
- **Next step (superseded; kept for history):** Grep for an existing type-word helper (`card_query.py`, `Card.types` / `type_words`) and reuse it; fix the four sites; derive on load so stale cached blobs are corrected without touching the cache DB; tests for Lander Rizzi, a Lander token (synthesized and from token data), a Land Creature (Dryad Arbor), a basic land, a back-face land (MDFC) and the `life_sacrifice` effect; check ENG-72's graveyard `nonland_permanent` frame now offers Lander Rizzi.
- **Decisions:** Selected by the orchestrator: a BUG (owner: bugs first), before ENG-72 M3. Runs in parallel with PAR-335 part C (documents and measurements only; file-disjoint).
- **Baselines / artefacts:** HEAD 54cd99d2, PARSER_VERSION 1175. Full-cache at 54cd99d2: 29,889 passed, 14 skipped, 1 known failure.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** —
