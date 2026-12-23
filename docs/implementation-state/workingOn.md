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

## PAR-355 · Slot inventory, cluster work queue and parallel pool parse

- **Started / last update:** 2026-12-22 / 2026-12-23 (wave 7 merged)
- **Goal of this run:** slot inventory + cluster-first queue mode, parallel pool parse with identical results.
- **Done:** Wave 5: cluster-first queue mode `slot_inventory.py queue PAR-353 --phases [--size N] | --batch N | --json` (Phase A rank ≤ 5,000; Phase B by novel-filler count and shared-filler cluster, 0-filler composition-overlap cards last; Phase C `GAP_NOTES` or > 6 fillers; batches never span phases), phase counts in `build`, SKILL.md; wave-2 needs cards got `GAP_NOTES` hints. Wave 4: `coverage_report` computes evidence hashes in the parse worker while its cache is warm (user CPU 391 → 270 s); `parallel_pool.ordered_map` lifts the `re` cache (`RE_CACHE_SIZE`, the parser has ≈ 22k patterns; ≈ 15 % per card); `load_candidates` warns on a stale `# parser_version` stamp; outputs byte-identical. Earlier: `slot_inventory.py` (`build`, `queue [OWNER] --head N`), reproduces v1218 exactly (4,559 open, 1,815 candidates, filler occurrences identical); lexicon noise fixed (`FUNCTION_WORD_SUBTYPES`: of, will, control; count unchanged, 2 cards swapped each way). `backend/scripts/parallel_pool.ordered_map` (fork, order-preserving) in `parser_probe.py`, `coverage_report.py` (also the evidence-hash pass, orchestrator fix: 99 s → 49 s), `find_fragments.py`; `fragment_axes.load_candidates`. Serial and parallel outputs byte-identical. Suite parses serially by default (`MTG_PARSE_JOBS=1` in conftest: fork in a multi-threaded pytest worker can deadlock). Re-plan 2026-12-23: `fragment_axes.owner_of` routes all non-MEC open cards to `PAR-353` (no `PAR-354` split).
- **In progress:** —
- **Next step:** re-time `find_fragments`, `slot_inventory build` and `coverage_report --commander-legal-only --no-db` on a quiet host and close (parser-side speedups are out of scope while the parser is frozen).
- **Decisions:** the inventory is diagnostic (for finding shared gaps and grouping Phase B batches), not an owner split; `PAR-354` retired.
- **Baselines / artefacts:** idle host, wave 1: `parser_probe snapshot` 36 s (serial 207 s). Outputs in `backend/data/exports/slot-inventory/` (Git-ignored), PARSER_VERSION 1220 (4,481 open).
- **Known failures:** —
- **Residue:** the quiet-host re-timing only.

## PAR-353 · Authoring track (single decoupled queue)

- **Started / last update:** 2026-12-22 / 2026-12-23 (wave 7 merged)
- **Goal of this run:** single decoupled queue in Phases A → B → C (no wave barrier waiting on MEC/tooling); each card through `accept_authored.py`.
- **Done:** M1 gate `backend/scripts/accept_authored.py`. Batches 1–2 (wave 2): 21 cards. Batch 3: Forge Anew, Semblance Anvil, Cosmos Elixir, Sire of Stagnation, Kefka, Court Mage, Virtue of Strength, Fatal Push, Gathering Stone, Marauding Raptor, Increasing Vengeance (10). Batch 4: The Darkness Crystal, Ruthless Technomancer, Wild Magic Surge, Murkfiend Liege, Ugin's Labyrinth, Court of Cunning, Fated Firepower, Twilight Diviner, Repulsive Mutation (9). Batch 5: Brainstealer Dragon, Gonti, Night Minister, Tinybones, Bauble Burglar, Cunning Rhetoric, Nalfeshnee, Ultima, Origin of Oblivion, Tishana's Tidebinder, Sovereign Okinec Ahau, Doppelgang, Abyssal Harvester, Athreos, God of Passage, Zellix, Sanity Flayer (12). Tests `tests/test_par353_batch_<n>.py`. All pass the gate on the merged tree. Batch 6 (wave 4): Surge of Salvation, Witch's Oven, Render Silent, Lunar Convocation, Pippin, Guard of the Citadel, Roxanne, Starfall Savant, One Ring to Rule Them All, Clive // Ifrit, Jin-Gitaxias // The Great Synthesis, Éowyn, Fearless Knight (10). Batch 7: Soul's Majesty, Stinging Study, Berserk, Teferi, Temporal Pilgrim, Satoru, the Infiltrator, Command Bridge, Zirda, the Dawnwaker, Commit // Memory, Worldwalker Helm, Lord of the Void, Inventory Management (11). Batch 8 (wave 5, Phase A): Alexios, Deimos of Kosmos, There and Back Again, Daretti, Scrap Savant, Koma, World-Eater, Gonti, Lord of Luxury, Summon: Primal Odin, Final Showdown, Starfall Invocation, Thieving Skydiver, Bow of Nylea, Pantlaza, Sun-Favored, Blade of the Bloodchief (12; Brass's Tunnel-Grinder and Primal Amulet were already MODELED, stale inventory). Batch 9 (wave 6, Phase A): Mirrodin Besieged, Molten Echoes, Karn, Legacy Reforged, Yuriko, the Tiger's Shadow, Urabrask's Forge, Aclazotz, Deepest Betrayal, Gauntlet of Power, Ashiok, Dream Render, Twinferno, Anzrag, the Quake-Mole, Bloodsoaked Insight, The Queen of Dale, Lich-Knights' Conquest (13). Batch 10: Witch-king of Angmar, Sundial of the Infinite, Aetherspouts, Kozilek's Unsealing, Archetype of Aggression, Vorpal Sword, Nowhere to Run, Dance of the Manse, Paradox Haze, Finale of Glory, Stormtide Leviathan, Geode Rager, Archetype of Endurance, The Legend of Kyoshi, Howlsquad Heavy, Rampaging Yao Guai, Rivaz of the Claw, Mudflat Village (18). Batch 11: Brimaz, King of Oreskos, Hollowmurk Siege, Thraben Charm, Time Stretch, Tiamat, Reaver Titan, Thief of Sanity, Tezzeret, Master of the Bridge, Mendicant Core, Guidelight, Planetarium of Wan Shi Tong, Consult the Star Charts, Strength of Will, Jace, the Mind Sculptor, Geode Golem, Extract from Darkness, Skittering Cicada, Tiller Engine, Rite of the Raging Storm (18). All shards (ENG-80). Batch 12 (wave 7): Mutable Explorer, Heliod, the Radiant Dawn (both faces), Visions of Beyond, Spider-Punk, Titan's Presence, Sphinx's Tutelage, Frontline Medic, All-Out Assault, Summon: Leviathan, Master of Cruelties, Hooded Hydra (11). Batch 13: Krark, the Thumbless, Spellstutter Sprite, Come Back Wrong, Mardu Siegebreaker, Omnath, Locus of Mana, Screaming Nemesis, Ghyrson Starn, Kelermorph (7). Batch 14: Sanctum of Eternity, Skullwinder, Astarion's Thirst, Court of Ardenvale, Yes Man, Personal Securitron, Curse of Verbosity, Bucknard's Everfull Purse, The Necrobloom, Metalworker, Mjölnir, Hammer of Thor, Aboleth Spawn, Karazikar, the Eye Tyrant, Vohar, Vodalian Desecrator, Heirloom Blade, Hakbal of the Surging Soul (15). Running count: 167 authored by the track.
- **In progress:** wave 8 (2026-12-23), inventory rebuilt (4,309 open; Phase A 168, B 4,023, C 118): batch 15 = Rise and Shine; The Second Doctor; Calix, Guided by Fate; Sakashima's Student; Astarion, the Decadent; Mnemonic Deluge; Noble Heritage; Apex of Power; Reins of Power; Mystic Reflection; Solemnity; Molten Psyche; Neheb, Dreadhorde Champion; The Irencrag; Orochi Soul-Reaver; Vesuvan Duplimancy; Heartwood Storyteller; Karmic Justice; Stargaze; Indulgent Tormentor; batch 16 = Bronzebeak Foragers; Mana Echoes; Slippery Bogbonder; Scavenger's Talent; Bottle-Cap Blast; Jenova, Ancient Calamity; Bag of Holding; Elder Brain; Ultron, Artificial Malevolence; Chaos Dragon; Ob Nixilis, Unshackled; Unable to Scream; Alania, Divergent Storm; Invoke Calamity; Wild Ricochet; Sandstone Oracle; Flow State; Curse of Disturbance; Children of Korlis; Horizon Stone.
- **Next step:** wave 8: rebuild the inventory, then 2 authors (`queue PAR-353 --phases --size 20 --batch 1..2`) plus one MEC-205 worker (needs share above ¼). Batch 13 left 6 cards untried after the usage-limit stop (Rise and Shine, The Second Doctor, Calix, Guided by Fate, Sakashima's Student, Astarion, the Decadent, Mnemonic Deluge); they are back in the queue. Then **Phase A** (remaining ranks ≤ 5,000, 369 cards incl. former PAR-354 candidates), then **Phase B** (ranks > 5,000 grouped by novel-filler count & shared filler/template), then **Phase C** (true 1-off rules nightmares). Scale to 30–50 card sharded declarative batches once `ENG-80` lands.
- **Decisions:** 2026-12-23 re-plan: PAR-354 closed/retired after spike day 2; parser frozen; decoupled lane (never waits on MEC/tooling); pure spec-data batches skip full-suite/frames regen. Every `needs:` cites its search; wave-3 needs clustered into MEC-201..204 (routed in `CARD_OWNERS`).
- **Baselines / artefacts:** Measured after wave 3 (`coverage_report.py --commander-legal-only --no-db`, parser 1220): 27,994 / 32,595 = 85.9 % covered, 168 never-supported, 4,481 open (ranks 1–1,000: 0 open, 1,001–2,000: 10 open, 2,001–5,000: 359 open, 5,001+: 4,112 open = 91.8 %). 2026-12-22 waves 2–3: −78 open (PAR-353 52, PAR-354 13, MEC 13). `needs:` share of attempted cards, waves 2–3: ≈ 39/94 (41.5 %). Rates: wave 2 21 cards / 2 workers; wave 3 31 cards / 3 workers (≈ 38 min wall each, 31/45 attempted = 69 %; ≈ 10.4 cards/worker-hr).
- **Wave 6 measure (2026-12-23, parser 1222, slot inventory):** pool 32,643, covered 28,120 (86.1 %), never-supported 168, open 4,355 (Phase A 223, B 4,033, C 99); −126 open since the wave-3 measure, −56 in wave 6 (49 authored + 7 MEC). Wave 6 rates: 49/60 attempted authored (82 %), needs 10/60 (17 %, under the ¼ threshold: keep 3 authors); ≈ 57–71 min wall per batch, ≈ 15 cards/worker-hr. Every batch carried engine hooks, so none took the pure-spec path; 4 frames rebuilds (3–5 min each) per wave.
- **Wave 7 (2026-12-23):** 33/54 attempted authored (61 %), needs 20/54 (37 %, over ¼: wave 8 runs 2 authors + 1 MEC); 6 untried. The 5-hour usage limit stopped all three workers mid-batch (resumed after the reset); usage, not worker count, bounds throughput. One `--full-cache` run (`ab84e7ec`): 32,495 passed, 1 red (batch 14's `trigger_subject_owner` missing from `PLAYER_SCOPES`, fixed `d300d7f2`).
- **Known failures:** `tests/services/test_dynamic_analysis.py::TestDynamicAnalysisJobs::test_worker_pool_bounds_concurrent_jobs` flakes under suite load (passes alone, 2026-12-23).
- **Residue (single-card needs, GAP_NOTES):** Comet Storm, Twinning Staff, Oblivion Sower, Everybody Lives!, Mimic Vat, Agitator Ant, Firebender Ascension, Deadpool, Trading Card, Ringsight, Nine-Lives Familiar, Mari, the Killing Quill, Goblin Welder, Kozilek, the Broken Reality, The Black Gate (wave 2); Dragonfire Blade, Wyll's Reversal, Library of Leng, Biomancer's Familiar, Klauth, Unrivaled Ancient, Mirri, Weatherlight Duelist, Xantcha, Sleeper Agent, Edgar Markov, Seize the Spotlight, Eclipsed Realms, Yenna, Redtooth Regent, Gluntch, the Bestower (wave 3). Wave-2 untried: Wild Magic Surge and Dragonfire Blade done/needs; The Chain Veil → MEC-203. Wave 4: Master of Ceremonies, Frontier Warmonger, Light-Paws, Emperor's Voice, Master Biomancer, Ghost Vacuum, Ojer Pakpatiq, Transmutation Font, Selective Obliteration, Zada, Hedron Grinder; from closed MEC tickets: The Biblioplex, Bison Whistle, Alchemist's Gambit, Inspired Idea, Wash Away. Wave 5: Skrelv, Defector Mite, All Will Be One, Norn's Annex, Multiversal Passage, Emrakul, the World Anew, Thousand Moons Smithy (cache lacks the back face). Wave 6: Brass's Tunnel-Grinder, Primal Amulet, Pyromancer's Goggles, Selfless Squire, Wand of Wonder, Gwenom, Questing Beast, Spider-Sense, Silent-Blade Oni, Songbirds' Blessing; Vincent Valentine to re-check (front face MODELED). Klauth now buildable (Karn's `keep_until` mana). Wave 7: Out of the Tombs, Doubling Cube, Court of Locthwain, The Book of Exalted Deeds, Eden, Bumi, See Double, Slicer, Rona, Edgar, Sower of Discord, Prisoner's Dilemma, Nicol Bolas, Dragon-God, Vexing Puzzlebox, Victory Chimes, The Master, Multiplied, Diluvian Primordial, Desecrate Reality, Sorcerer Class; Retether and Songbirds' Blessing → MEC-205.

## MEC-205 · Aura cards put onto the battlefield attached

- **Started / last update:** 2026-12-23 / 2026-12-23 (wave 8 started)
- **Goal of this run:** one shared path that puts an Aura card onto the battlefield attached to a chosen or fixed host without targeting (RULE 303.4f), then the 13 routed cards.
- **Done:** —
- **In progress:** wave 8 worker.
- **Next step:** —
- **Decisions:** —
- **Baselines / artefacts:** —
- **Known failures:** —
- **Residue:** —
