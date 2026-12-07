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
- **In progress:** M4 (card-named runtime modules behind the catalogue) dispatched by the orchestrator to a fresh worker, sizing first. Committed: M1+M2 67049af3, M3 212b1a73 (v1178; orchestrator full-cache: 30,030 passed, 14 skipped, 1 known failure). M3 is recorded as measured, per family (P = pure parameterization, X = own class/logic, N = not an alias in `isa.py`; emitter triples are parser/catalogue/engine literals from a quoted-name grep):
  - `create_continuous_effect` 84 (not a registered type): P=0, X=82, N=2 (`color`, `grant_keyword`). No collapse; classification stands (14_ section 9 rule 1: a type that performs a named instruction is an alias of it, but these do not meet the ticket's "only parameterize" criterion). Biggest: `pump` 98/140/6, `grant_keyword` 73/166/9, `grant_until` 70/119/3, `type_change` 54/90/8, `color` 178/61/114.
  - `move_object` 51 (not registered): P=2, X=49. Collapsed: `put_hand_cards_on_top` into `put_hand_cards_on_library` (default `position: "top"`; 2 catalogue files Brainstorm/Brainstone), `return_self_from_graveyard_to_library_top` into `return_self_from_graveyard_to_hand` with `destination: "library_top"` (existing key, the survivor factory now reads it; parser row `_put_self_graveyard_top`). Biggest X: `return_from_graveyard` 30/110/11, `return_to_hand` 35/53/18, `return_self_to_battlefield` 15/3/1.
  - `exile` 39 (registered; 4 already instruction): P=0, X=35 aliases, N=4. Each alias has its own class (`ExileHandCardEffect`, `ExileTargetGraveyardEffect`, `ExileTopOfLibraryEffect`, `ImpulsiveDrawEffect` ...).
  - `copy_object` 26 (not registered): P=1, X=25. Collapsed: `become_copy_of_target_until_eot` into `become_copy_of_target`; the survivor gains the existing key `group_word` (read, passed to the same class; no new logic), the two catalogue emitters (Saheeli, Gwyndala) pass the former defaults explicitly (`target_kind`, `copy_target_kind`, `duration: "end_of_turn"`, `distinct: true`).
  - 12-type `StaticAbility("ability")` family (`grant_keyword`, `remove_keyword`, `remove_all_abilities`, `grant_mana_ability`, `grant_borrowed_activated_ability`, `grant_triggered_ability`, `grant_activated_ability`, `grant_equip_ability`, `grant_crew_ability`, `grant_static_ability`, `grant_cycling_to_hand`, `grant_zone_keyword`): NOT mergeable, do not retry. One reader (`continuous._apply_layer_6_ability`) but the factories rename keys by type: `cost` means an activation-cost dict (`activated_cost`), a mana-ability cost dict (`mana_ability_cost`), a cycling cost string (`grant_cycling_cost`) and a zone-keyword cost string; `keywords` is a grant in `grant_keyword` and a removal (`remove_keywords`) in `remove_keyword`; `entries` is `grant_equip` or `grant_crew`; `card_types` is a spell filter vs a card-type list; `affects` defaults differ per type (you-group, any-group, `attached_permanent`, none); several factories compute (whitelisted subsets, `parametric_keywords` dicts, `isinstance` gates). A merge needs a discriminator key (a new key).
  - Clusters sized and left: player-attack prohibitions (5 types: each writes a different `GameState` field) and cant-be-countered (3 types: three lifetimes/storage), P=0 both.
- **M4 sizing (worker, stopped per stop-condition c; no code changed):** 72 specials: 65 registered as lambdas in `effects/registry.py`, 7 in effect modules (`compound_permanents` 2, `exile_top_pool` 2, `counter_delayed_mana`, `graveyard_cast_borrow`, `life_sacrifice` snort). Their classes live in 14 shared modules (`returns_graveyards` 17, `life_sacrifice` 12, `exile_control` 10, `attachments_transforms` 7, `library` 6, `counters_tokens` 5, `choices_actions` 5, others 1-2), mixed with generic classes. 17 specials have no catalogue file (engine- or parser-emitted: `action_stamp`, `become_aura`, `dies_return_as_enchantment`, `exile_self_collect_evidence_return`, `random_graveyard_exile_copy_loop`, `time_counters` by the parser; `connived_event`, `crewed_event`, `trained_event`, `brudiclad_become_copies`, `cultural_exchange_round2`, `draw_lose_life_counter_removed_delta`, `draw_mill_if_discarded`, `expressive_iteration_exile_step/_finish`, `expropriate_gain_control`, `ojer_kaslem_land_pick`, `copy_exiled_creature_as_artifact`, `exile_opponent_graveyards_copy_creature` have no card file or only engine readers). The five card-named modules (`blitzwing`, `flamewar`, `megatron`, `optimus_prime`, `dragon_brothers`; 367 lines) are NOT specials: their 16 types are aliases (isa.py 712-727), imported only by `registry.py` (lines 30-33) and registered there. No persisted pickle of classes (snapshots deepcopy). Catalogue is imported eagerly via `card_registry` (rules mixins), no catalogue module owns a runtime class today.
- **M4a done (uncommitted, orchestrator decision: M4 split into batches):** 21 card-named modules moved from `game/effects/` to `game/card_catalogue/<letter>/<module>_runtime.py` (classes plus their `EffectRegistry.register` calls; Guile also its `ReplacementRegistry` entry; Concerted Effort registers itself), each imported by its card module with `from . import X_runtime`; `registry.py`/`effects/__init__.py`/`replacements.py` dropped their imports. Guard: `EffectRegistry.is_registered` and `ReplacementRegistry.is_registered` load `card_registry` once when a name is unknown. Gate: `test_no_effects_module_is_named_after_a_card` plus a fresh-interpreter probe. No PARSER_VERSION change. Counts unchanged (804 / 1,081 / 782); allowlist stays 72. M4b (the 55 single-card specials in batches) not started.
- **M4b batch 1 done (uncommitted):** 28 specials moved (27 hosts) by an extraction script (class + private helpers + register call into `<card>_runtime.py`, or `_shared/<type>_runtime.py` for the multi-card ones, `_shared/licid_runtime.py` for the Licid pair); allowlist 72 -> 44. Stay set decided: 18 (15 with no catalogue file + `become_aura`, `dies_return_as_enchantment` parser-emitted generics + `crewed_event` with its siblings). Batch 2 = the remaining 26 (waiting for the orchestrator's go).
- **M4b batch 2 done (uncommitted):** 26 more specials plus 6 follow-up types only one moved runtime emits (`brudiclad_become_copies`, `cultural_exchange_round2`, `copy_exiled_creature_as_artifact`, `expressive_iteration_exile_step/_finish`, `ojer_kaslem_land_pick`) moved; `effects/graveyard_cast_borrow.py` and `effects/counter_delayed_mana.py` emptied and deleted. Allowlist now `SPECIALS_WITHOUT_CARD` (dict with a reason per entry): 12 stay. Residue (misclassified, `isa.py` untouched): `connived_event`/`crewed_event`/`trained_event` (event hooks), `become_aura`/`dies_return_as_enchantment` (parser generics), `time_counters`/`action_stamp`/`random_graveyard_exile_copy_loop` (parser-emitted), `expropriate_gain_control` (mixin-referenced), `draw_lose_life_counter_removed_delta`/`draw_mill_if_discarded` (follow-ups of generic classes), `exile_self_collect_evidence_return` (parser).
- **Next step:** orchestrator commits M4a; then M4b (batches of single-card specials) or M5 (routed param spellings).
- **Decisions:** Selected by the orchestrator: directive work order item 3 (ENG-73 and ENG-74 "in either order"; equal standing, lower ID). Tenth and last ticket of this grind run.
- **Baselines / artefacts:** HEAD f337314a, PARSER_VERSION 1176. `isa_report.py --registry`: 808 registered effect types (366 alias, 135 continuation_pair, 128 instruction, 77 static, 72 one_card_special, 25 replacement, 5 composition per `EFFECT_TYPES.md`); 1,081 handler rows; 782 distinct param keys. Full-cache at f337314a: 29,995 passed, 14 skipped, 1 known failure.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** —
