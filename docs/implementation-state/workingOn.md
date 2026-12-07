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

## ENG-71 · Typed parameter frames per effect type (S0b, part 2)

- **Started / last update:** 2026-12-07 / 2026-12-07
- **Goal of this run:** Work the ticket in committed milestones: (M1) usage inventory per effect type: keys emitted (MODELED parser specs + hand-authored catalogue specs) vs keys each factory reads, flagging emitted-but-unread keys (bugs per §9 rule 2) and synonym groups; (M2) a generated, pure-data frame module on the parser side (per type: allowed keys, each with an `isa.ROLES` role or a modifier class and a value domain, ENG-70 vocabularies where categorical), `validate()` and the gate fail closed on an unknown key or a domain violation, full-cache test; (M3) the read-coverage test (every factory reads only declared keys, every declared key is read), fixing or withdrawing emitted-but-unread keys; (M4+) merge synonyms onto roles, largest group first (the ~112 "which player / which object" keys), until the distinct key count is below the 788 baseline; ENG-70 residue (per-key player-scope subsets, counter `kind` under ambiguous parents) becomes frame domains.
- **Done:** **M1 (inventory)** and **M2 (frames + fail-closed validate/gate)**, committed 51e95262 (v1173); **M3** verified by the orchestrator (`--full-cache`: 30,141 passed, 14 skipped, 1 known failure) and committed with this block.
  - **M1 method:** harvested every parser-MODELED spec (26,486 cards, parse under `frame_check.ENFORCE = False`) and every hand-authored catalogue spec (2,160 cards, `core._REGISTRY` factories); walked effect nodes shape-based (`EffectSpec`, or `{type, params}` dict naming a registered type, so composition-nested nodes count); 19,370 distinct `(type, params)` nodes were run through the real factory with a recording mapping (`Recording` dict in `scripts/build_param_frames.py`; `operands.lower` runs first, keys it consumes count as read). A bulk read (`dict(p)`, `**p`, iteration) or a retained params dict flags the type as opaque (8 types: all emitted keys treated as read). Closure-captured reads (replacement factories read `params` lazily) are caught by a static AST read of `p.get/["k"]/in p` on the factory and the `mtg_analyzer.game` functions it calls (depth 3); the binder's universal keys and marker reads are listed by hand from `binding/core.py` / `EffectRegistry.create`. Static scan of `EffectSpec("t", {...})` literals in the source tree adds engine-built keys. Full table: `/private/tmp/claude-501/s/158496884676/scratchpad/inventory_table.md`.
  - **M1 numbers:** distinct param keys in parser-MODELED specs **788 (unchanged, equals the v1164 baseline)**; 1,053 including hand-authored specs; 1,143 declared in frames (read-never-emitted keys included). Emitted types: 343 parser, 507 parser+authored (474 effect, 28 replacement, 5 marker); the 416 in the baseline is not reproduced by this walk (the 788 is). Emitted-but-unread: 28 (type, key) pairs on 23 types, listed in `frames.UNREAD_KEYS_PENDING_M3`. Read-but-never-emitted: about 1,190 pairs on 217 types (factory options no card uses; declared in frames).
  - **M2:** `parser/oracle/frames.py` (generated: `KEYS` key -> (class, value types, vocabulary family), `FRAMES` 859 types, universal keys, `UNREAD_KEYS_PENDING_M3`), `parser/oracle/frame_check.py` (`ENFORCE`, `node_violations`, `frame_violations`), hook in `AbilitySpec._clamp_params` (validate raises) and `AbilitySpec.vocabulary_violations` (gate leaves the clause unclaimed), `scripts/build_param_frames.py` (+ `--check`, `--table`), `tests/test_eng71_frames.py` (incl. full-cache: modeled and authored specs inside frames, key count <= 788, frames.py in sync with generator). `frames.OPEN_FRAME_TYPES` (9 types whose params dict is retained and read later by a consumer outside the factory: `linked_exile_permission`, `grant_blitz`, `blitz_cost_reduction`, `blitz_graveyard_permission`, `damage_life_floor_static`, `inspect_cards`, `timed_player_prohibition`, `additional_creature_tokens`, `redirect_damage`) have the key check OFF until M3 declares each consumer's reads (vocabulary check still applies). Fixed one emitted-but-unread key at its source: the gain-control haunted emblem body no longer emits `amount: 0` (`catalogue/emblem_bodies.py`). Two tests used spellings no factory reads: `tests/parser/oracle/test_spec_nested_validation.py` now uses the real keys (`effects`, `then`); `tests/test_eng70_vocabulary.py` turns the frame check off (it probes vocabulary values under a stand-in type). PARSER_VERSION 1173. Zero-loss against 1172: 0 withdrawn, 0 gained, 0 specs changed; all 2,160 authored cards validate.
  - **M3 (read coverage), PARSER_VERSION 1174:** `UNREAD_KEYS_PENDING_M3` and `OPEN_FRAME_TYPES` are deleted; the generator fails the build on any emitted-but-unread key (no allowlist) and on a type that keeps its params without a `CONSUMER_READS` entry (9 former open types plus `grant_protection_static` declared there from the consumer code). Generic reads: `operands.rule(...)` lambdas scanned, `PRIVATE_PARSER_KEYS`. Per pair: wired `cant_block_this_turn.count_max`, cost-line `active_if` (class levels were ungated), `extra_etb_counter.active_if`/`from_graveyard` (Dearly Departed's graveyard static could never apply; Vampire Socialite's gate was ignored), pump `target_group_index` (Outmuscle), `lose_all_player_counters.selector` and kind all (Final Act removed only the controller's rad counters; poison now included); stopped emitting `add_counters.self`, `create_token.name`, `draw.optional`, `prevent_damage_from_target.optional`, `put_from_hand_onto_battlefield.optional`, `goad.previous_subject`, `linked` on static linked-exile permissions, and others; 12 authored cards had keys in the wrong place and were corrected (Zimone, Hangarback Walker, Enduring Vitality, Tataru Taru, Budoka Gardener, ...). Withdrawn false claim: Unlucky Witness (its `duration` play window was never read). Zero-loss against 51e95262 (version stamp ignored): 1 withdrawn (Unlucky Witness), 0 gained, 22 specs changed (the dropped keys above), all authored cards validate. Distinct param keys 785 parser-MODELED (M3 did not raise it; 788 at M2), 1,139 declared; 808 types, 1,081 rows unchanged. Test `tests/test_eng71_m3_reads.py` plus read-coverage in `tests/test_eng71_frames.py`.
  - **416 vs 343:** 343 (now 341) is the count of distinct effect `type`s in parser-MODELED specs from the shape-based node walk; the baseline 416 came from an earlier walk not reproducible here (the 788 key count is). 507 is parser plus authored.
- **In progress:** nothing (M1–M3 committed). BUG-95 (Silkguard, found in M3) runs before M4 (owner: bugs first).
- **Next step:** M4: merge synonyms onto roles, largest group first (the ~112 which-player / which-object keys), until the emitted key count is below 788; audit the key-level `classify()` table in `scripts/build_param_frames.py` (default class `rider`). Regenerate frames with the generator after each merge.
- **Decisions:** Selected by the orchestrator: directive work order item 2 (strictly after ENG-70, closed at 2ecc9ecc). The directive's no-new-key rule is exempt only for what this ticket's scope names (frames; merging synonyms reduces keys).
- **Baselines / artefacts:** PARSER_VERSION 1174 after M3 (1173 after M2, 1172 before). Coverage at 1174: 27,714 / 35,444 total, 27,156 / 32,595 Commander-legal (Unlucky Witness withdrawn in M3). §9: 808 registered effect types (isa_report), 788 distinct param keys (v1164 baseline; re-measure in M1 with the same walk), 1,081 handler rows. Full-cache tier at 2ecc9ecc: 30,096 passed, 14 skipped, 1 known failure.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** Silkguard's "up to X targets" and hexproof group are filed as BUG-95; Tataru Taru's new `for_each`/`optional` composition has only a structural test (the orchestrator checked with `engine_bench play` that its trigger targets the opponent): add an execution test (opponent accepts / declines the draw) in M4's first step.
