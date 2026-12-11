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

- **Started / last update:** 2026-12-07 / 2026-12-11
- **Status:** In progress; M1-M3 landed (this run), PARSER_VERSION 1188 (history entry written; fast suite 29,781 passed / 1 known environmental failure; full-pool diff +6 / 0 regressed).
- **Goal of this run:** Build the pile shapes (face-down piles, shuffled piles, choose-a-pile, N-pile separation, attacker / blocker piles) for the cards named in the backlog text; the ticket was promoted after its second deferral (PAR-292 -> PAR-298), so every card ends built or hand-authored, never routed on.
- **Done:** M1 `face_down_pile` effect (`game/effects/face_down_piles.py`, alias of `exile`; rows `catalogue/effect_rows/face_down_piles.py`): Ghastly Conscription, Jeskai Infiltrator, Triumph of Saint Katherine MODELED and executed. M2 combat piles on `separate_piles` (fates `only_attack` / `only_block`, owners `active_player`, `GameState.pile_combat_limits_this_turn`, checked in `_can_attack` / `can_block`): Stand or Fall, Fight or Flight. M3 `separate_piles` `piles: 3` + `at_random`: Whims of the Fates. Tests `tests/test_par330_face_down_piles.py`.
- **In progress:** nothing.
- **M4 (done, uncommitted):** Mangara's Tome, Parallel Thoughts, Phyrexian Portal hand-authored in `card_catalogue/{m,p}/` (composing existing types). Engine: `linked_exile_move` `position: random` (top of a shuffled pile = random pile card), `draw_instead` `optional` (via the optional-draw replacement flow, `categories: body`), `search` `track_exiled_with` also links `exile_face_down`, `reveal_split_piles` fate `exile_chosen_search_other` + `all_or_nothing`. Tests `tests/test_par330_linked_piles.py`. No parser row, no version bump.
- **M5 (done, uncommitted):** Hostile Negotiations, Abstract Performance, Intrude on the Mind, The Celestial Toymaker hand-authored on `reveal_split_piles` (params: `divider: none` prebuilt pile pair, `opponent: defending`, `then_specs`; fates `face_up_pick`, `graveyard_cast_other_rest_hand`, `hand_other_exile`). Retired the `abstract_performance` special (type ceiling 807 -> 806). New: `GameState.pile_formations_this_turn` + count selector `pile_formations_this_turn` (Toymaker tally), `GameContext.cards_put_into_graveyard_this_way`, `_request_resolution_play(hand_remaining=)`. Tests `tests/test_par330_prebuilt_piles.py` (11). No parser row; PARSER_VERSION stays 1188 (lock re-pinned for vocabulary only). Fast suite 29,783 passed / 1 known environmental failure.
- **M5 review fixes (done):** (1) no `divider: none`: prebuilt piles are `reveal_split_piles` `piles: 2` with no divider (existing key; 782 keys). (2) Toymaker tally is `GameState.pile_formation_resolutions_this_turn` (set of stack ids, one per spell/ability), bumped by `reveal_split_piles`, `separate_piles`, `face_down_pile`, face-down-pile `search` (Tome, Thoughts) and `ask_player` guesses. (3) `reveal_split_piles.fate` closed in `type_key_words.py`. Toymaker's unchosen face-down pile now stays `face_down_in_exile`. Fast suite 29,789 passed / 1 known environmental failure.
- **Next step:** M6 = group (c): Raging River, Camouflage (attacker-side left/right piles and blocker-assignment piles; need a declare-blockers hook).
- **Decisions:** Selected by the orchestrator: anti-rollover priority (deferred twice). New `face_down_pile` is an `exile` alias because the pile is one object set (source + library top + graveyard cards) the `exile` params and composition nodes cannot carry; combat piles reuse `separate_piles` (no new type). Become Anonymous (same shape as Jeskai, cloak + a target) is a sibling not named in the ticket, left unclaimed.
- **Baselines / artefacts:** PARSER_VERSION 1187 at the start of this run (block said 1164). Base full-pool snapshot in the scratchpad (`base.json`, worktree of HEAD). Model counts at 1187: handler rows 1,075, effect types 806, param keys 780; now 1,081 / 807 / 782 (`piles` and `from_zone` new to MODELED specs; ceilings raised in `tests/test_eng73_growth_gate.py`).
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** Raging River, Camouflage; Become Anonymous (sibling). Frames regenerated at M3 (`scripts/build_param_frames.py`); regenerate again if more params are added.
