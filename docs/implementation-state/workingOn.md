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

## ENG-70 · Closed value vocabularies for categorical spec params (S0b, part 1)

- **Started / last update:** 2026-12-07 / 2026-12-07
- **Goal of this run:** Close the ticket in milestones: (1) inventory every categorical param key and its values over all MODELED specs (nested filters included); (2) one parser-side vocabulary module generalizing `parser/oracle/subtype_forms.py` to card types, supertypes, colors, keyword slugs, counter kinds, zones, player scopes and `$chosen_*` sentinels, with `AbilitySpec.validate()` and the gate failing closed on a value outside its vocabulary; (3) rename the condition kinds' card-type-valued `subtype` key; (4) full-cache invariant test and zero-loss diff, withdrawn false claims listed.
- **Done:** Milestone 3a (PARSER_VERSION 1171): condition-kind key rename `subtype` -> `types` (the existing type-line-word key, a list; not `card_type`, whose family is card types only while these kinds carry subtypes too: Assassin, Lesson), readers/rows/tests updated, `_TYPE_WORD_CONDITION_KINDS` removed, no alias (ledger stores verdicts only); `SUBTYPE_PARAM_KEYS` +14 keys (zero parser loss; `penguin` added as Un-set subtype for hand-authored Curse of the Fire Penguin). Mimic grammar fix not small (the claiming row was not found quickly): stays withdrawn. Milestone 2 (2026-12-07, PARSER_VERSION 1170): `parser/oracle/vocabulary.py` (card types CR 205.2a, supertypes CR 205.4a + `host`, colors, RULE 702 keyword slugs + engine flags + landwalk + protection + `Crew 3`, zones, `$chosen_*` sentinels) with a key registry `KEY_CHECKS`; `AbilitySpec.vocabulary_violations()` in `validate()` and in the gate (`spec_subtype_violations`), `keywords.ALIAS_SLUGS`; Dragon's Prey `reduce_if_targets` uses `subtype`; Battlegate/Nightsky/Shorecrasher/Woodlurker Mimic withdrawn (duration glued into the keyword); `tests/test_eng70_vocabulary.py`. Milestone 1 (inventory, scratchpad script walks every MODELED spec of the full cache: 395 string-valued keys; classification below). Earlier: nothing. Precursor: BUG-92 (v1165–1167) built the subtype half (`subtype_forms.py`, `AbilitySpec.subtype_violations`, gate `spec_subtype_violations`, protection qualities, full-cache test `test_every_modeled_spec_names_only_real_subtypes`).
- **In progress:** nothing (milestones 1–2 committed by the orchestrator).
- **Inventory / classification (M1).** Value-space size from the inventory (distinct values / occurrences).
  - *Card types + supertypes (CR 205.2a/205.4a)*: `card_type`, `card_type_any/_all`, `without_card_type(s)`, `without_type`, `card_types`, `types`, `add_types`, `set_types`, `remove_types`, `keep_types`, `spell_type(s)`, `spell_card_types`, `left_graveyard_types`, `this_way_type`, `milled_card_type`, `only_types`, `tapped_if_types`, `subject_type`. OOV today: `permanent`, `nonland_permanent`, `historic` (CR 700.6 class words), `aura`, `noncreature`, `instant_or_sorcery` (composite forms), `dragon` (`types` of kind `type_spell` = type-line words), basic land types in `keep_types` (type-line words).
  - *Colors (CR 105.1)*: `colors`, `color`, `color_any`, `without_color`, `set_colors`, `cast_of_all_colors`, `resolve_if_color`, `any_color_choices`, `non_color`, `exile_hand_card_color`, `add_colors`, `spell_color(s)`: 0 OOV (letters, words, `any`, `$chosen_color(s)`).
  - *Keywords (RULE 702)*: `keywords`, `keyword`, `without_keyword`, `removed_keywords`, `keyword_options`, `has_keyword`, `add_keywords`, `ability_keyword(_in)`, `keyword_any`, `extra_temp_keywords`, `hit_grant_keywords`, `spell_has_keyword`, plus the keyword spec `name`. Spellings vary (`first_strike`, `first strike`, `Flying`). OOV: engine grant flags (`cant_block`, `cant_attack`, `cant_be_blocked`, `attacks_if_able`, `must_be_blocked`, `all_must_block`, `cant_crew`, ...), `<land>walk` family, `protection from X`, `Doctor's Companion`, and real false claims (`first strike until end of turn`, `flying until end of turn`, ...: duration glued into the keyword).
  - *Zones (CR 400.1)*: `zone`, `zones`, `from_zone`, `to_zone`, `to_zone_not`, `from_zone_not`, `pool_zones`, `spell_cast_from`, `grant_zone`, `previous_zone`: 0 OOV. `pool_zone` (`milled` is a pool name), `destination`/`rest_destination`/`hit_destination`/`chosen_fate`/`other_fate`/`chosen_destination`/`outcome` are placement-or-action enumerations (zone + position/tapped, plus verbs `destroy`/`sacrifice`/`discard`), not zones: not zone-categorical, left to the frames work (ENG-72).
  - *Counter kinds (RULE 122.1)*: `counter`, `counter_kind`, `has_counter_kind`, `without_counter_kind`, `level_counter`, `max_mana_value_counter`, `enters_with_counter`, `requires_counter`, `amount_per_counter`, `counter_for_phased`, `counter_on_regeneration`, `remove_counter_kind_for_x`, `mana_per_source_counter`, `counter_placed_by_you_this_turn`, `per_recipient_controller_counter`, and the polymorphic `kind` under `add_counters`/`remove_counters`/`add_player_counters`/`double_counters*`/`enters_with_counters_count`/`extra_counters`/`kind_options`/`filter` (kind also names condition kinds elsewhere: needs the parent path). 134 distinct kinds under `add_counters`: open axis by RULE 122.1a (PAR-135); needs a generated pool vocabulary.
  - *Player scopes*: `controller`, `scope`, `owner`, `players`, `player_selector`, `chooser`, `payer`, `acting`, `player_role`, `caster_relation`, `recipient_relation`, `whose`, `owners`, `per_player`, `defender_scope`, `group_player`, `selector_player`, `pool_player_selector`, `separator`, `divider`, `creators`, `digger`, `relation`, `holder`, `as`: 49 distinct words, each key takes its own subset (engine resolvers in `game/`); a union vocabulary only catches typos.
  - *`$chosen_*` sentinels*: seen on `colors`, `color`, `protections`, `subtype`, `without_subtype`, `all_types`, `set_land_types`, `mana_value_parity`, `name`, filter `type`: `$chosen_type|color|colors|name|land_type|parity|card_type`.
  - *Subtypes (BUG-92)*: done: `subtype(s)`, `subtype_any`, `without_subtype`, `add_subtypes`, `set_creature_types`, ...: note the BUG-92 key set `SUBTYPE_PARAM_KEYS` omits `set_creature_types`, `set_subtypes`, `set_land_types`, `subtypes_any`, `spell_subtype(_any)`, `excluded_subtypes`, `controls_none_of_type`, `behold(_exile)`, `reveal_from_hand`, `cycling_type`, `previous_target_has_subtype`, `other_than`, `qualifier`, `only_token`, `from_token`.
  - *Not categorical (open by design)*: `type`, `event`, `target_kind` (frames, ENG-72), `name`, `token_name`, `card_name`, `text`/`raw_text`/`oracle_text`/`description(s)`/`prompt`, costs (`cost`, `mana`, `unless_pays`, `ward_cost`), amounts/selectors (`amount`, `count`, `power`, `toughness`, `*_count_selector`, `per`, `field`, `tally`, `terms`), `duration`, `step`, `phase`, `flag`, `op`, `cmp`, `ability_kind`, `action`, `referent`, `capture`, `pool`, plus the many engine-reference words (`recipient`, `payer`, ...) that name resolver roles, not CR vocabularies.
- **Next step:** Milestone 3b: (1) counter kinds: generated pool vocabulary (`backend/scripts/build_counter_vocabulary.py` + generated `catalogue/counter_vocabulary.py`, grammar stoplist beside the generator), registry entries for the counter keys and the polymorphic `kind` by parent path (`add_counters`/`remove_counters`/`add_player_counters`/`double_counters*`/`enters_with_counters_count` params, `extra_counters`, `kind_options`); (2) player scopes: one closed union `PLAYER_SCOPES` in `vocabulary.py` pinned by a test to the words the engine resolvers accept (per-key subsets are ENG-71); (3) milestone 4: full-cache invariant + zero-loss diff vs HEAD.
- **Decisions:** Selected by the orchestrator: directive work order item 2 (ENG-70 → ENG-71 → ENG-72), after the BUG section emptied (owner: bugs, then ENG, then PAR). Exempt from the directive's no-new-key rule only for what the scope names (the key rename). Orchestrator calls after milestone 2 (2026-12-07): (a) `host` / `augment` / `unlock` stay accepted (engine-modelled printed words; withdrawing them would lose working claims, not false ones). (b) Counter kinds: a pool-derived generated vocabulary, built by a script in the style of `build_subtype_vocabulary.py`, with its stoplist of grammar words kept beside the generator; the polymorphic `kind` is checked by parent path. (c) Player scopes: one closed union vocabulary in ENG-70 (pinned by a test against the engine resolvers' words, like `ENGINE_FLAG_SLUGS`); per-key subsets are value domains and belong to ENG-71's frames. (d) Fix the Mimics' "gains <keyword> until end of turn" tail in the shared grammar within milestone 3 if it is a small, existing-key fix; otherwise route it.
- **Baselines / artefacts:** PARSER_VERSION 1170 (milestone 2). Coverage at 1170: 27,715 / 35,444 total, 27,157 / 32,595 Commander-legal (baseline 1169: 27,719 / 27,161). §9: 808 registered effect types, 788 distinct param keys, 1,081 handler rows. Full-cache tier at 45b53137: 30,027 passed, 14 skipped, 1 known failure.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** counter kinds and player scopes (3b); Mimic "gains <keyword> until end of turn" tail after a base-P/T clause (the 4 withdrawn Mimics); `destination`-family enumerations belong to ENG-72 frames.
