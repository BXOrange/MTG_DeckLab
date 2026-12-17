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

## PAR-339 · Cost modifiers, additional costs, optional payment, granted spell keywords

- **Started / last update:** 2026-12-16 / 2026-12-17 (batch 5)
- **Goal of this run:** close the ticket in batches, one commit per batch.
- **Done:** batch 1: "this spell costs ... <gate>" (`static_self_cost_gated`), its conditions and per-counts (PARSER_VERSION 1193).
  Batch 2 (PARSER_VERSION 1194): granted spell keywords. One hook `spell_class.keyword_grant_instances`
  behind `grant_spell_keyword` (class keys = `cost_reduction`'s, plus `active_if`, `mana_source_kind`); row
  `static_spell_class_keyword_grant`. Keywords: convoke, improvise, delve, cascade, storm, demonstrate, rebound, split
  second, lifelink, deathtouch; "affinity for X" = class `cost_reduction`. Retired `grant_help_pay_to_spells` and the
  `grant_keyword` `spells_you_cast` path. +21 cards modeled, 0 lost. Tests: `tests/test_par339_granted_spell_keywords.py`.
  Batch 3 (PARSER_VERSION 1195): additional costs to cast. The line reads `scan_cost_text` into structured
  `additional_cost` keys, "any number of" costs announce a count the discount reads. All 26 cards done (22 parsed, 4
  hand-authored). Tests: `tests/test_par339_additional_cast_costs.py`.
  Batch 3 frontend (uncommitted): pickers for `hand_exile_cost`, `counter_removal_cost`, `chosen_type_cost`, `tap_cost.count_max`
  (`gameBoard/castExtraCosts.js` + `castController.js`; predicate in `castForm.actionHasCostPick`, `cardActions.js`, drop path
  in `dragController.js`; strings `bd.cast.*` in `locales/{de,en}/board.js`). Tests: `frontend/tests/test_par339_cast_cost_pickers.py`
  (real Chromium + real session, 11 cases incl. two refused casts), `backend/tests/test_par339_session_cast_choices.py`.
  Board pickers for batch 3 (`gameBoard/castExtraCosts.js`), browser tests `frontend/tests/test_par339_cast_cost_pickers.py`.
- **Done, batch 4** (PARSER_VERSION 1196, 23 cards). Part A: `ManaCost.reduce_generic` reaches `VARIABLE`
  (X), floors compare `resolved_value`, `max_affordable_x` / `_max_x_for_mana` account for the discount, a pure floor
  (Trinisphere) no longer carries a hidden "{1} less", `_pool` clears the pool. Part B: one reader
  `catalogue/ability_cost_clause.py` for "this ability costs ... to activate <gate | if it targets | for each | where X is>"
  (activated abilities, equip lines), static rows for colour groups, enchanted creature, opponents' targeting, first
  ability each turn, equip slots, keyword costs (morph, plot, foretell, disguise), Glamdring, Thaumaton, Draco, Carth.
  Cards left: Drought, Not of This World, Bloodthorn Flail, Vodalian War Machine (see Residue). Tests:
  `tests/test_par339_x_cost_reduction.py`, `tests/test_par339_ability_cost_changes.py`.
- **Done, batch 5** (PARSER_VERSION 1197, 16 cards). One row `catalogue/effect_rows/unless_pays.py` composes "<effect> unless
  <player> pays <cost>" from `pay_cost_then` / `all_players_decline_or` (key `unless` announces the body's target); payer value
  `previous_target_owner` (Cut the Tethers); a departed trigger subject still asks its last-known controller when the body
  only concerns a player (`GameContext.last_known_controller_id`); Goblin Flotilla hand-authored. Counter bodies keep their own
  rows. Tests: `tests/test_par339_unless_player_pays.py`, `frontend/tests/test_par339_unless_player_pays.py`.
  `crystal_shard.py` is now redundant: the parser reads the card.
- **Done, batch 6** (PARSER_VERSION 1198, uncommitted, all 43 cards + 3 side effects; full-pool diff vs 1197: 44 UNMODELED ->
  MODELED, 0 lost; the four `colored_only` cards gained the flag). Gates on the chosen targets (`ability_cost_clause.parse_target_gate` ->
  `if_targets` on a self `cost_reduction`, read by `continuous._self_if_targets_ok`), "if it's bargained" (601.2b,
  `effective_cast_cost(bargained=)`), "kicked" for cost changes (`_adjust_cost(kicked=)`, cast event `kicker_count`),
  counts (`{"events_this_turn": ...}`, named selectors, spell-relative `graveyard_cards_named_like_spell` /
  `card_types_shared_with_linked_exile`), timed taxes (`duration_composition.timed_cost_modifier`), life tax per target,
  "if any player pays" (same row as unless-pays), two equip abilities for "Pay {A} or <B>", Kaervek's Torch
  hand-authored (key `from_stack`), Repercussion fix (`LAST_KNOWN_CONTROLLER_KEYS`),
  `crystal_shard.py` removed, Frantic Firebolt's Adventure count fixed. Tests: `tests/test_par339_cost_gates.py` (64), `tests/test_bug1_equip_line.py`. "Activate only once each turn" on a two-cost equip stays unclaimed.
- **Batch 6 review round (uncommitted):** (1) RULE 118.7b/c: a coloured reduction spills into generic by default
  (`ManaCost.reduce_mana_of_type`, used by `_adjust_cost` and the activation path); `colored_only` (replaces
  `colored_or_generic`, net zero) carries "This effect reduces only the amount of colored mana you pay" (Morophon hand-authored,
  Edgewalker, Ragemonger, Bard Class parsed; the Defilers keep their own pip path). Eluge is parsed, hand-authored file removed.
  (2) RULE 601.2f: `effective_cast_cost` adds tax, kicker, buyback, entwine, modal, strive, flash/additional mana
  (`_added_cast_costs`) before the one `_adjust_cost` (Henzie, exile discount, Harmonize via `extra_reduction`); the
  bestow/mutate/surge/evoke paths and granted alternative costs and free casts take the same order. Tests: `TestColouredReductionsSpill`,
  `TestReductionsReachTheTotalCost`. (3) The last three cards, all closed: Drought (parser: `cost_reduction` `scope: cast_additional`
  / `activation` with `additional_cost {sacrifice, per_symbol}`; `continuous.imposed_additional_cast_cost` stamped on the spell by
  `_stamps_imposed_cast_cost` and merged in `GameObject.additional_cast_cost`; activation side `additional_activation_costs(cost=)`),
  Not of This World (parser: `stack_object_targets` alternative; `_stack_item_of`), Vodalian War Machine (hand-authored;
  `GameState.tapped_to_pay_this_turn`, filter key `tapped_to_pay_for_reference`). Tests `TestDrought`, `TestNotOfThisWorld`,
  `TestVodalianWarMachine`, browser tests `drought` in `frontend/tests/test_par339_cast_cost_pickers.py`.
  Limits: Drought plus a spell whose own additional cost is a counted sacrifice of another word is refused (fail closed,
  `merge_imposed_cast_cost`); a spell that two different imposed sacrifices apply to likewise.
- **Next step:** orchestrator closes batch 6 (commit, `--full-cache`); then the batch 2 residue (its cards close in later tickets).
- **Decisions:** a class of spells is always `spell_phrase.parse_spell_class` → `spell_filter`; no new `spell_*` key.
- **Baselines / artefacts:** scan of 2026-12-17 at v1193: 103 cards close here. Reproduce with `find_fragments.py --axes`.
- **Known failures:** baseline at v1193 (30,044 passed): only
  `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth`
  (the Git-ignored `config.json` is missing on this machine); not ours.
- **Residue:** (clusters of the 103 closing cards)
  - Batch 3 residue: the free-cast gap is BUG-103, the cascade crash BUG-102.
  - Batch 5 residue: Mind Whip and Umbilicus ("may pay X. If they don't, Y": the else bodies need grammar), Thelon's Chant
    (the cost is putting a counter), Extravagant Spirit (cost scaled by a count). The v1197 scan assigns them elsewhere, not
    to PAR-339: Mind Whip and Umbilicus to "P2 Spielerbezogene Aktionen" (plus "P2 Schaden" / "P2 Zonenwechsel"), Thelon's
    Chant to "P2 Marken", Extravagant Spirit to "P1-B Mengen".
  - Batch 2 residue: casualty / conspire / replicate grants (Anhelo, Ashad, Raiding Schemes, Rassilon, Wort,
    Silverquill the Disputant, Djinn Illuminatus, Hatchery Sliver, Ian Chesterton, Threefold Signal): the additional
    cost is bound at load onto the printed object, so a granted one needs `additional_cast_cost` offered by the engine.
    "The next <class> spell you cast this turn has <keyword>" (Dark Apostle, Sloppity Bilepiper, Wand of the Worldsoul,
    Flockchaser Phantom, Saheeli, Don & Raph, Storm Force of Nature, Crackling Spellslinger, Smoldering Stagecoach,
    TARDIS, Yidris): the next-spell records (`next_spell_flash_grants`, `next_spell_cascade_grants`) are separate.
    One-shot "that spell gains rebound" triggers (Narset, Ojer, Taigam, Judith), Abaddon (amount), Bloodbraid Marauder
    and Molten Disaster (self gates), Lo and Li (two subjects), Threefold Signal (replicate cost), Durnan (undaunted).
    Cards whose granted clause now parses but whose other clauses stay open: Fallaji Wayfarer, Firesong and
    Sunspeaker, Tezzeret, The Fifteenth Doctor, The Twelfth Doctor. `_help_pay_keyword` answers one help keyword per
    spell. Rain of Riches / Hoarding Broodlord etc. stay hand-authored (other text).
