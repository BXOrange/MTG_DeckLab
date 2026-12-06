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
- **Next step:** Take Residue rank 1 (vote outcomes that act on the targeted spell: Split Decision, Yeah Nah // Nah Yeah, then the player-vote cards Cirdan / Erestor) or rank 2 (retarget primitive); size with `parser_probe.py blocked '<regex>'` in the background, build, add tests to `test_par298_choices.py`, bump to v1161 (history, lock, row-order txt), run both tiers, diff vs v1160, rescan.
- **Decisions:** <choices made and why, so they aren't re-litigated>
- **Baselines / artefacts:** <snapshot paths, measured numbers, PARSER_VERSION>
- **Known failures:** <red tests and whether they are ours or pre-existing>
- **Residue:** <what is still open once a run ends part-done — clusters, blockers, cards>
```

---

## PAR-298 · Choices

- **Started / last update:** 2026-12-06 / 2026-12-06 (milestone 2)
- **Goal of this run:** Work the measured `P2 Wahl` package cluster by cluster (largest card unlock per effort first), including the named residue in the backlog text (vote tallies, chosen-card-type reveals, piles, Temporal Firestorm); route isolated shapes to their owning ticket or `singletons.md`.
- **Done (milestone 1, v1159, +24 newly MODELED, 0 lost):** tests `backend/tests/test_par298_choices.py` (40 tests, real cards on a real engine).
  - `creature_stat_extreme` condition (`game/static_conditions.py`, spec fields `stat`/`extreme`/`holder`, parser rows in `static_rows/static_conditions.py`): "you control the creature with the greatest/least power|toughness or tied for ..." (Triumph of Ferocity, Triumph of Cruelty, Abzan Beastmaster) and "it has the least|greatest power or is tied ... among creatures on the battlefield" with `of: chosen` (Wretched Banquet, Strength-Testing Hammer).
  - Inline "of the creature type / color of your choice" (no "target") read as the `named_choice` lead-in (`_inline_choice_lead_in`; `_NOUN` now also enchantments/artifacts/lands): Extinction, Wash Out, Root Greevil, Riptide Chronologist, Defensive Maneuvers, Tribal Unity, Tribal Forcemage, Witch's Vengeance.
  - "`<target opponent|each opponent|that player>` loses N life unless they sacrifice a nonland permanent of their choice or discard a card" (`life_loss.py` row `loses_life_unless_sac_or_discard`, over `pay_cost_then` / `each_player_pay_or` with `sacrifice_or_discard`): Thornplate Intimidator, Starseer Mentor, Perforating Artist, Torment of Scarabs, Nicol Bolas the Deceiver.
  - `reveal_random_hand_card` takes "target player" and a controller `selector` ("reveal a card from your hand at random"), plus the "then loses life equal to that card's mana value" rider: Goblin Secret Agent, Singe-Mind Ogre, Merfolk Spy, Ignite Memories.
  - "copy that spell **and** you may choose new targets for the copy" (`_COPY_THAT_SPELL_RE`): Mica, Jeong Jeong. New gate `_trigger_event_spell_ok`: a top-level `copy_spell` reading the trigger event inside a spell/activated ability is refused (Odds // Ends stays UNMODELED; its "that spell" is its own target).
  - Zero-loss check: `parser_probe.py diff` vs v1158: +24 newly covered / -0 regressed. (Probe diff compares the MODELED set, not spec JSON; every change only adds claims except the new gate, which lost nothing.)
- **Done (milestone 2, v1160, +22 newly MODELED, 0 lost vs v1159):** tests extended in `test_par298_choices.py` (58 tests) and `test_par117_group_subject_color.py` (Dire Undercurrents now modeled).
  - Vote amounts (`keyword_actions.py`, `_vote_amount_rewrite`): "a number of X [on ...] equal to [twice] the number of A votes", "draw cards equal to the number of A votes", "choose an opponent at random. ~ deals N damage to that player for each A vote", "for each card drawn this way, discard a card" become per-vote entries (`scale` 2 for "twice"); header accepts "secretly ... then those votes are revealed" without "starting with you": Emissary Green, Truth or Consequences, Messenger Jays (secrecy of ballots is not modelled, the tally is identical).
  - Random damage recipients: "an opponent chosen at random" (Zaffai), new `DealDamageEffect` selectors `random_opponent_creature` (Cinderheart Giant) and `random_any_target` (Goblin Test Pilot), all over `engine.random_choice`.
  - "you may have target <player> discard|sacrifice|lose|draw|mill ..." reads as the optional clause (`optional_peel.MAY_HAVE_TARGET_GET_RE`): Nath of the Gilt-Leaf, Predatory Nightstalker, Brutal Nightstalker, Ebon Dragon, Dire Undercurrents, Disciple of the Vault, Extractor Demon, Hag Hedge-Mage, Hagra Diabolist, Hollowsage, Iceberg Cancrix, Jace's Erasure, Quill-Slinger Boggart, Kinscaer Harpoonist (lose flying).
  - "choose up to N creatures / a creature or planeswalker, then destroy the rest / all other ..." (`edicts.py` row `choose_keep_destroy_rest`, `ChooseObjectsEffect.rest_destination`, new `"destroy"` rest in `search_mixin._handle_rest_inspected`): Mount Doom executed (chosen survive, unchosen destroyed); Selfless Glyphweaver front face now claims, its Deadly Vanity back face is not parsed by the pipeline (the row is covered by `match_clause` only).
  - Sizing note: cluster 1 (retarget a spell on the stack) was not cheaper per card (new stack-item target re-announcement, 4-5 cards), so it stays open.
- **In progress:** nothing.
- **Next step:** Pick the next cluster from Residue below (rank 1: retargeting an original spell, then vote tallies / piles). Rescan is already done at v1159; re-run `parser_probe.py blocked '<regex>'` on the chosen shape (it takes ~2 min per call, run it in the background), build, add tests to `test_par298_choices.py`, bump to v1160.
- **Decisions:** Selected by the orchestrator: passed over twice in the run (PAR-297 -> 299 -> 300), and highest `only` count among open backlog tickets. The "it has the least power ..." row keeps `of: chosen` (target, else the earlier clause's pick): under a group trigger ("whenever equipped creature attacks ... it") `chosen` resolves through the trigger-subject referent; verified by Strength-Testing Hammer both ways (draw / no draw). Inline "of your choice" is refused when the body names a "target" (RULE 601.2c announces that choice at cast time, the resolution-time `choose_for_source` would be wrong): Selective Snare, Aphetto Dredging stay unclaimed.
- **Baselines / artefacts:** PARSER_VERSION 1160 (lock updated; `handler_row_order.txt` +`loses_life_unless_sac_or_discard` (v1159), +`choose_keep_destroy_rest` (v1160)). v1160 scan `...-v1160-vollpool*`: covered 27,697, open 6,450, `P2 Wahl` 816 / 703 / 133 (v1159: 830 / 714 / 142). Tests v1160: normal 29,332 passed / 518 skipped / 2 failed (config.json plus the stale Dire Undercurrents pin, since rewritten); `--full-cache` 29,836 passed / 14 skipped / same 2 failed. v1159 baseline below. v1159 full-pool scan `backend/data/exports/offene-fragmente-2026-12-06-v1159-vollpool{,-achsen.md,-zuordnung.jsonl,-gruppen.md}`: pool 35,493, covered 27,675 (v1158: 27,651), open 6,472; `P2 Wahl` 830 / 714 / 142 (v1158: 857 / 740 / 159; backlog text 998 / 854 / 203 from v912). Tests: `run_tests.py -q` 29,315 passed / 518 skipped / 1 failed (the known config.json one), `--full-cache` 29,819 passed / 14 skipped / 1 failed (the known config.json one).
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing, not ours).
- **Residue (ranked by cards, v1160):**
  1. Vote outcomes acting on a targeted spell or on players (the vote effect applies outcomes with the controller as target and cannot carry a spell target): Split Decision, Yeah Nah // Nah Yeah; player votes: Cirdan the Shipwright, Erestor of the Council.
  2. Retarget a spell on the stack (new engine primitive, RULE 115.7): Redirect, Insidious Will, Speedball New Warrior, Boltbender; copy-and-retarget riders on `copy_self_spell` (Chain of Acid, Chain of Silence, Malicious Affliction, Trial and Error).
  3. Random picks still open: "destroy 1 of them at random" after a choose clause (Capricious Efreet, Chaos Defiler, Haphazard Bombardment), "choose a creature at random, then destroy the rest" (Last One Standing; needs a random pick in `choose_objects`), fight a random creature (Scab-Clan Giant), random damage to an opponent of "from among your opponents" (Explosion of Riches), random mode (Cult of Skaro, A Chaotic Night in Vegas), compound reveal/discard at random (Hired Torturer, Rag Man, Flay), random token copy from a list (The Ash Lizard, The Crab Queen, Tibalt the Chaotic).
  4. Piles and face-down piles (PAR-292 residue): Whims of the Fates, Phyrexian Portal, Hostile Negotiations, Triumph of Saint Katherine, Ghastly Conscription, Jeskai Infiltrator, Mangara's Tome, Parallel Thoughts, Abstract Performance, The Celestial Toymaker, Stand or Fall / Fight or Flight, Raging River / Camouflage, Intrude on the Mind.
  5. Bidding: Illicit Auction, Mages' Contest, Pain's Reward (one shared turn-order bidding primitive).
  6. Choose-then-keep variants: Fortunate Few, Malik Grim Manipulator (secret simultaneous choice), Selfless Glyphweaver's Deadly Vanity face (back faces are not parsed).
  7. Walking Desecration; targeted inline-choice cards (Selective Snare, Aphetto Dredging: cast-time choice slot).
  8. Edict variants: multi-type "sacrifices an artifact and a land of their choice" (Structural Collapse, Perilous Predicament, Catch // Release, Rite of Ruin, Undercity Plague), edict "unless" with a life alternative (Demanding Dragon, Indulgent Tormentor), Witch-king of Angmar, Phyrexian Obliterator, Tomb Blade, Legate Lanius, Tectonic Hellion, Nature's Wrath, Din of the Fireherd.
  9. Pyromancer's Goggles / Primal Amulet: the copy row parses; the "when that mana is spent" head on a mana ability blocks them.
  10. Singletons: Un-set and meta cards (Brushstroke Paintermage, Fascist Art Director, Greater Morphling, Jester's Sombrero, Tolabow, Unknown Event Shores, Gleemax, Infernal Spawn of Infernal Spawn of Evil, Day of the Moon, The Clone Saga).
