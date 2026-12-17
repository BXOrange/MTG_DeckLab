  Batch 3 (PARSER_VERSION 1195): mandatory additional cast costs. The additional-cost line reads the shared cost
  grammar (`scan_cost_text`) into structured `additional_cost` keys (multi-key conjunct dicts); engine pays in
  `casting_mixin` (`_can_pay`/`_pay`/pre-validation), pickers in `legal_actions_mixin`. 22 cards parsed + 4 hand-authored
  (Treacherous Greed, Caller of the Hunt, Kaervek's Spite, Swallow Whole); per-object discount selector is
  `announced_cost_object_count`. 47 newly covered, 0 lost. Tests: `tests/test_par339_additional_cast_costs.py`.
- **Next step:** batch 5 "unless <player> pays", then the remaining self-cost gates and the batch 4 leftovers;
  the batch 2 residue after that. `--full-cache` only when the ticket closes (user instruction).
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

- **Started / last update:** 2026-12-16 / 2026-12-17 (batch 4)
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
- **In progress:** batch 5 "unless <player> pays".
- **Next step:** finish batch 5; then batch 6 the remaining self-cost gates and the four batch 4 leftovers; the batch 2
  residue last (its cards close in later tickets). `--full-cache` only when the ticket closes (user instruction).
- **Decisions:** a class of spells is always `spell_phrase.parse_spell_class` → `spell_filter`; no new `spell_*` key.
- **Baselines / artefacts:** scan of 2026-12-17 at v1193: 103 cards close here. Reproduce with `find_fragments.py --axes`.
- **Known failures:** baseline at v1193 (30,044 passed): only
  `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth`
  (the Git-ignored `config.json` is missing on this machine); not ours.
- **Residue:** (clusters of the 103 closing cards)
  - Batch 3 residue: the free-cast gap is BUG-103, the cascade crash BUG-102.
  - Batch 4 left UNMODELED: Drought (a static "additional sacrifice a Swamp per {B}" on every spell and ability: no
    static additional cast cost exists, `ActivationCost.with_additional_costs` holds one extra slot), Not of This World
    ("if it targets a spell or ability that targets a creature you control with power 7 or greater": the
    `targets_any` stack classes have no power bound), Bloodthorn Flail ("Equip--Pay {3} or discard a card": an
    alternative equip cost), Vodalian War Machine (a per-turn record of the creatures tapped to pay for its abilities).
  - "Unless <player> pays": Erratic Portal, Rhystic Deluge, Plague Fiend, Nakaya Shade, Wild Might, Vaporous Djinn.
  - Remaining self-cost gates and counts: Bitter Downfall, Hollow One, Avenge, Thrasta, Shadow of Mortality.
  - Coloured reduction per count: Khalni Hydra, Demilich, Eluge.
  - "If it's bargained" and other gates on the spell's own cast state.
  - March cycle siblings and Gorex: check which still open after batch 3.
  - Forecast and ninjutsu costs.
  - Payments by another player or scaled by a count: Mind Whip, Umbilicus, Thelon's Chant, Extravagant Spirit.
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
