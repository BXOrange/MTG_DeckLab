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

## PAR-298 · Choices

- **Started / last update:** 2026-12-06 / 2026-12-06 (milestone 1)
- **Goal of this run:** Work the measured `P2 Wahl` package cluster by cluster (largest card unlock per effort first), including the named residue in the backlog text (vote tallies, chosen-card-type reveals, piles, Temporal Firestorm); route isolated shapes to their owning ticket or `singletons.md`.
- **Done (milestone 1, v1159, +24 newly MODELED, 0 lost):** tests `backend/tests/test_par298_choices.py` (40 tests, real cards on a real engine).
  - `creature_stat_extreme` condition (`game/static_conditions.py`, spec fields `stat`/`extreme`/`holder`, parser rows in `static_rows/static_conditions.py`): "you control the creature with the greatest/least power|toughness or tied for ..." (Triumph of Ferocity, Triumph of Cruelty, Abzan Beastmaster) and "it has the least|greatest power or is tied ... among creatures on the battlefield" with `of: chosen` (Wretched Banquet, Strength-Testing Hammer).
  - Inline "of the creature type / color of your choice" (no "target") read as the `named_choice` lead-in (`_inline_choice_lead_in`; `_NOUN` now also enchantments/artifacts/lands): Extinction, Wash Out, Root Greevil, Riptide Chronologist, Defensive Maneuvers, Tribal Unity, Tribal Forcemage, Witch's Vengeance.
  - "`<target opponent|each opponent|that player>` loses N life unless they sacrifice a nonland permanent of their choice or discard a card" (`life_loss.py` row `loses_life_unless_sac_or_discard`, over `pay_cost_then` / `each_player_pay_or` with `sacrifice_or_discard`): Thornplate Intimidator, Starseer Mentor, Perforating Artist, Torment of Scarabs, Nicol Bolas the Deceiver.
  - `reveal_random_hand_card` takes "target player" and a controller `selector` ("reveal a card from your hand at random"), plus the "then loses life equal to that card's mana value" rider: Goblin Secret Agent, Singe-Mind Ogre, Merfolk Spy, Ignite Memories.
  - "copy that spell **and** you may choose new targets for the copy" (`_COPY_THAT_SPELL_RE`): Mica, Jeong Jeong. New gate `_trigger_event_spell_ok`: a top-level `copy_spell` reading the trigger event inside a spell/activated ability is refused (Odds // Ends stays UNMODELED; its "that spell" is its own target).
  - Zero-loss check: `parser_probe.py diff` vs v1158: +24 newly covered / -0 regressed. (Probe diff compares the MODELED set, not spec JSON; every change only adds claims except the new gate, which lost nothing.)
- **In progress:** nothing.
- **Next step:** Pick the next cluster from Residue below (rank 1: retargeting an original spell, then vote tallies / piles). Rescan is already done at v1159; re-run `parser_probe.py blocked '<regex>'` on the chosen shape (it takes ~2 min per call, run it in the background), build, add tests to `test_par298_choices.py`, bump to v1160.
- **Decisions:** Selected by the orchestrator: passed over twice in the run (PAR-297 -> 299 -> 300), and highest `only` count among open backlog tickets. The "it has the least power ..." row keeps `of: chosen` (target, else the earlier clause's pick): under a group trigger ("whenever equipped creature attacks ... it") `chosen` resolves through the trigger-subject referent; verified by Strength-Testing Hammer both ways (draw / no draw). Inline "of your choice" is refused when the body names a "target" (RULE 601.2c announces that choice at cast time, the resolution-time `choose_for_source` would be wrong): Selective Snare, Aphetto Dredging stay unclaimed.
- **Baselines / artefacts:** PARSER_VERSION 1159 (lock updated; `handler_row_order.txt` +`loses_life_unless_sac_or_discard`). v1159 full-pool scan `backend/data/exports/offene-fragmente-2026-12-06-v1159-vollpool{,-achsen.md,-zuordnung.jsonl,-gruppen.md}`: pool 35,493, covered 27,675 (v1158: 27,651), open 6,472; `P2 Wahl` 830 / 714 / 142 (v1158: 857 / 740 / 159; backlog text 998 / 854 / 203 from v912). Tests: `run_tests.py -q` 29,315 passed / 518 skipped / 1 failed (the known config.json one), `--full-cache` 29,819 passed / 14 skipped / 1 failed (the known config.json one).
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing, not ours).
- **Residue (ranked by cards, from the v1159 solo list):**
  1. Retarget a spell on the stack (new engine primitive, RULE 115.7 / 707.10c for the original): Redirect, Insidious Will, Speedball New Warrior, Boltbender (any number of other spells and/or abilities), Ancestral Communion-style "may choose a new target for that copy" riders (Chain of Acid, Chain of Silence, Malicious Affliction, Trial and Error: copy-and-retarget on `copy_self_spell`).
  2. Vote tallies and outcomes (PAR-284 residue): Emissary Green (`equal to twice the number of profit votes`), Split Decision, Yeah Nah // Nah Yeah (vote about a targeted spell), Círdan the Shipwright, Truth or Consequences, Messenger Jays, Erestor of the Council. The `vote` effect has `per_vote_specs` (`scale`) and `majority_specs`; missing: "a number of X equal to (twice) the number of A votes" spelled amount, and a vote whose branches act on the targeted spell.
  3. Random picks: damage to a creature/player "chosen at random" (Cinderheart Giant, Scab-Clan Giant, Zaffai Thunder Conductor, Goblin Test Pilot, Explosion of Riches), "destroy 1 of them at random" (Capricious Efreet, Chaos Defiler, Haphazard Bombardment), "choose a creature at random, then destroy the rest" (Last One Standing), random mode ("choose 1 at random", Cult of Skaro, A Chaotic Night in Vegas), reveal/discard at random from a target's hand with a compound lead-in (Hired Torturer, Rag Man, Flay, Nath of the Gilt-Leaf), random token copy from a list (The Ash Lizard, The Crab Queen, Tibalt the Chaotic).
  4. Piles and face-down piles (PAR-292 residue): Whims of the Fates, Phyrexian Portal, Hostile Negotiations, Triumph of Saint Katherine, Ghastly Conscription, Jeskai Infiltrator, Mangara's Tome, Parallel Thoughts, Abstract Performance, The Celestial Toymaker, Stand or Fall / Fight or Flight, Raging River / Camouflage, Intrude on the Mind.
  5. Bidding (RULE 701.x "bid life"): Illicit Auction, Mages' Contest, Pain's Reward (three cards, one shared turn-order bidding primitive).
  6. "Choose N, then destroy/sacrifice the rest" (global choose, not per player): Mount Doom, Selfless Glyphweaver // Deadly Vanity, Planetary Annihilation-style per-player variants exist hand-authored; Fortunate Few, Malik Grim Manipulator (secret simultaneous choice).
  7. "creatures of the creature type of your choice attack this turn if able" (Walking Desecration), and the targeted inline-choice cards (Selective Snare, Aphetto Dredging: choice at cast time, needs a cast-time choice slot).
  8. Edict variants not yet claimed: multi-type "sacrifices an artifact and a land of their choice" (Structural Collapse, Perilous Predicament, Catch // Release, Rite of Ruin, Undercity Plague), "you may have target opponent sacrifice ..." (Predatory Nightstalker), edict "unless" with a pay-life alternative (Demanding Dragon, Indulgent Tormentor), Witch-king of Angmar, Phyrexian Obliterator, Tomb Blade, Legate Lanius, Tectonic Hellion, Nature's Wrath, Din of the Fireherd.
  9. Mana-source "that mana is spent to cast ..., copy that spell and you may choose new targets" (Pyromancer's Goggles, Primal Amulet // Primal Wellspring): the copy row now parses; the head "when that mana is spent to cast an instant or sorcery spell" attached to a mana ability is the blocker.
  10. Unmodelable / singletons: Un-set and meta cards (Brushstroke Paintermage, Fascist Art Director, Greater Morphling, Jester's Sombrero, Tolabow, Unknown Event Shores, Gleemax, Infernal Spawn of Infernal Spawn of Evil, Day of the Moon / The Clone Saga card-name goad).
