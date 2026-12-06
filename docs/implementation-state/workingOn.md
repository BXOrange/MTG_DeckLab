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

- **Started / last update:** 2026-12-06 / 2026-12-06 (milestone 4)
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
- **Done (milestone 3, v1161, +8 newly MODELED, 0 lost vs v1160):** tests extended in `test_par298_choices.py` (68 tests), `test_cube_batch_a1.py` (Deflecting Swat pin rewritten: the parser now claims it too).
  - `choose_objects.random_pick` (`ChooseObjectsEffect`, engine RNG, `rest_destination` keeps the whole pool; row `choose_keep_destroy_rest` accepts "a creature at random"): Last One Standing, played (one survivor, varies by seed).
  - Hired Torturer: "target opponent loses N life, then reveals a card at random from their hand" (reveal carries the target, the loss reads `previous_player`; played).
  - Vote on a targeted spell: `vote` takes `target_kind`/`card_types`, `_request_vote(target_ids=)` applies the outcome to the spell, new row `vote_on_spell` (closed outcome table counter / copy-with-new-targets): Split Decision, played for all three tallies (countered, resolved plus copy, tie -> copy).
  - `attack_random_opponent` row over `force_attack_unattacked_opponent{avoid_last_attacked:false}` (Ruhan of the Fomori, Raving Dead, Knight Rampager) and "target opponent chosen at random" damage as `random_opponent`: Knight Rampager; played (Raving Dead picks both opponents across seeds, Rampager hits exactly one).
  - `choose_new_targets_for_spell` row: optional `change_target` ("you may choose new targets for target spell [or ability]"): Redirect (played: the new target is the caster's choice), Insidious Will.
  - Fixed a flaky M2 test (`test_goblin_test_pilot...`: the pilot is itself a legal random recipient and dies).
- **Done (milestone 4, v1162, +2 newly MODELED, 0 lost vs v1161; m3 committed as e0c317f4):**
  - Random TARGET legality (RULE 115.1, 115.4, 702.11, 706): `random_target_opponent` (Knight Rampager) and `random_any_target` (Goblin Test Pilot) draw from `targeting.legal_targets` (no hexproof / shroud / protection, player hexproof such as Leyline of Sanctity respected); the untargeted "an opponent / a creature an opponent controls chosen at random" are unchanged; the "documented simplification" comment is gone.
  - Parser fix found on the way: the static "You have hexproof" (Leyline of Sanctity) was MODELED but read as a creature-subtype "You" grant and did nothing; now `player_hexproof` (`static_rows/rows_grants.py`).
  - Multi-target `change_target` (RULE 115.7d), built, not failed closed: `StackInteractionMixin.change_target` runs the copy-target rounds on the item itself (`stack_copy_targets.stage_in_place`, frames carry `chooser_id` and `in_place`); the changer re-chooses each target and may keep any. Redirect / Insidious Will / Deflecting Swat. It was a small change because the copy-target machinery already owns the per-slot legality, constraints and wire choice. Mandatory "change the target" keeps the single-target scope (Misdirection filters on it); `redirect_to_source` (Spellskite) is unchanged.
  - Non-controller payer: `payer_may_pay` row ("that player may pay {cost} | N life. If they / the player do(es|n't), <they-effect>") over the existing `pay_cost_then` payers (`event_player`) plus new `effects_as_payer` (the branch runs as the payer via `acting_player_id`): Paralyze, Unifying Theory.
  - Tests (`test_par298_choices.py`, 75): Rampager skips a hexproof opponent in every seed and deals nothing when none is legal; Pilot never hits an opponent's hexproof creature but may hit its own; Redirect on Forked Bolt (two targets: keep one, move one, the changer is asked); Unifying Theory (caster asked and draws, decline draws nothing, controller never draws); Paralyze (untaps only when the enchanted creature's controller pays).
- **In progress:** nothing.
- **Next step:** Milestone 5 (orchestrator, after m4 = v1162 commit): the backlog-named cards still UNMODELED and missing from the Residue, all second deferrals (PAR-284 / PAR-285 / ENG-62 residue), so build or hand-author them, never route them on: "choose odd or even" (Extinction Event, Mutinous Massacre, Thanos the Mad Titan), chosen-card-type reveal tally (Blood Oath, Fertile Imagination), Temporal Firestorm, Rivals' Duel, V.A.T.S., Power of Persuasion, Saga of Krark Losing His Thumb, Wild Swing. Then close by routing the Residue.
- **Decisions:** Selected by the orchestrator: passed over twice in the run (PAR-297 -> 299 -> 300), and highest `only` count among open backlog tickets. The "it has the least power ..." row keeps `of: chosen` (target, else the earlier clause's pick): under a group trigger ("whenever equipped creature attacks ... it") `chosen` resolves through the trigger-subject referent; verified by Strength-Testing Hammer both ways (draw / no draw). Inline "of your choice" is refused when the body names a "target" (RULE 601.2c announces that choice at cast time, the resolution-time `choose_for_source` would be wrong): Selective Snare, Aphetto Dredging stay unclaimed.
- **Baselines / artefacts:** PARSER_VERSION 1162 (lock updated; +`payer_may_pay` in `handler_row_order.txt`; v1161:  `handler_row_order.txt` +`attack_random_opponent`, +`choose_new_targets_for_spell`, +`vote_on_spell`). v1161 scan `backend/data/exports/offene-fragmente-2026-12-06-v1161-vollpool*`: covered 27,705 (v1160: 27,697), open 6,442, `P2 Wahl` 802 / 694 / 128 (v1160: 816 / 703 / 133). Tests v1161 (after the last change): `--full-cache` 29,848 passed / 14 skipped / 1 failed (the known config.json one); test_par298_choices.py 68 passed. v1160 baseline: PARSER_VERSION 1160 (lock updated; `handler_row_order.txt` +`loses_life_unless_sac_or_discard` (v1159), +`choose_keep_destroy_rest` (v1160)). v1160 scan `...-v1160-vollpool*`: covered 27,697, open 6,450, `P2 Wahl` 816 / 703 / 133 (v1159: 830 / 714 / 142). Tests v1160: normal 29,332 passed / 518 skipped / 2 failed (config.json plus the stale Dire Undercurrents pin, since rewritten); `--full-cache` 29,836 passed / 14 skipped / same 2 failed. v1159 baseline below. v1159 full-pool scan `backend/data/exports/offene-fragmente-2026-12-06-v1159-vollpool{,-achsen.md,-zuordnung.jsonl,-gruppen.md}`: pool 35,493, covered 27,675 (v1158: 27,651), open 6,472; `P2 Wahl` 830 / 714 / 142 (v1158: 857 / 740 / 159; backlog text 998 / 854 / 203 from v912). Tests: `run_tests.py -q` 29,315 passed / 518 skipped / 1 failed (the known config.json one), `--full-cache` 29,819 passed / 14 skipped / 1 failed (the known config.json one).
- **Tests v1162 (after the last change):** `--full-cache` 29,855 passed / 14 skipped / 1 failed (the known config.json one); `test_par298_choices.py` 75 passed. Scan `offene-fragmente-2026-12-06-v1162-vollpool*`: covered 27,707, open 6,440, `P2 Wahl` 802 / 694 / 128 (unchanged: the cards moved are classified under other packages).
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing, not ours).
- **Residue (v1162; paste-ready for `singletons.md` unless marked TICKET). Format: group | cards | blocking clause.**
  1. TICKET (about 14 cards) "payer may pay / may do, if they don't ..." part 2 | Mind Whip, Umbilicus, Horn of Plenty, Emberwilde Djinn, Fraying Line, Pillar Tombs of Aku, Cheering Crowd, Web of Inertia, Gravestorm, Tidal Flats, Arcum's Whistle, Charismatic Conqueror, Miss Highwater, Overencumbered, Apathy | the payoff is not a plain "they <verb>": an effect as the controller mixed with the payer ("~ deals 2 damage to that player and you tap that creature"), a delayed draw, "pay {R}{R} or 2 life", a non-mana cost (exile a card from a graveyard, sacrifice a creature, put a counter), per-creature payments, "gain control of ~", "for each attacking creature ... its controller".
  2. TICKET (7) copy-and-retarget riders | Chain Stasis, Chain of Silence, Chain of Plasma, Chain of Acid, String of Disappearances, Malicious Affliction, Trial and Error | "<payer> may pay / discard / sacrifice <cost>. If the player does, they may copy this spell and may choose a new target for that copy" (needs the payer plus `copy_self_spell`).
  3. TICKET (9) compound reveal / discard at random with a rider | Rag Man, Flay, Friendly Fire, Wand of Ith, Planeswalker's Mischief, Wild Evocation, Skullknocker Ogre, Urgoros the Empty One, Apathy | "reveals a card at random from their hand. If it's a land / instant or sorcery card, <effect>"; "discards a card at random. If the player does / can't, <effect>"; "target player discards a card at random. Then ... another unless they pay {1}".
  4. TICKET (5) random graveyard return with riders | Kheru Lich Lord, Tomb Tyrant, Reap the Past, Fossil Find, Tariel Reckoner of Souls | "return a (creature | zombie) card at random from your graveyard to the battlefield. It gains ... / exile that card at end"; "return X cards at random ... Exile ~"; "then reorder your graveyard as you choose"; "choose a creature card at random from target opponent's graveyard. Put it onto the battlefield under your control".
  5. TICKET (4) "destroy one of them at random" after a chosen group | Capricious Efreet (two target groups), Wild Swing (choose 3 targets), Chaos Defiler (one pick per opponent), Haphazard Bombardment (4 chosen permanents with aim counters, then random among them) | "destroy 1 of them [chosen] at random".
  6. TICKET (3) random token copy / cast from a list | The Ash Lizard, The Crab Queen, Tibalt the Chaotic | "create a token that's a copy of 1 of the following cards at random: <names>"; "cast a copy of 1 of the following cards chosen at random".
  7. Pairs and singletons: Random mode | Cult of Skaro, A Chaotic Night in Vegas | "choose 1 at random -" / "choose a mode at random among ...". Retarget many | Speedball New Warrior, Boltbender | "choose new targets for any number of other spells and/or abilities" (disguise turn-up). Player votes | Cirdan the Shipwright ("each player secretly votes for a player", draws per vote received), Erestor of the Council ("whenever players finish voting"), Yeah Nah // Nah Yeah ("each player copies target spell", two faces). Scab-Clan Giant | "it fights target creature an opponent controls chosen at random". Explosion of Riches | "deals 5 damage to target opponent chosen at random from among your opponents" after "whenever a card is drawn this way". Witch Hunt | "target opponent chosen at random gains control of ~".
  8. TICKET (about 13, existing PAR-292 residue) piles and face-down piles | Whims of the Fates, Phyrexian Portal, Hostile Negotiations, Triumph of Saint Katherine, Ghastly Conscription, Jeskai Infiltrator, Mangara's Tome, Parallel Thoughts, Abstract Performance, The Celestial Toymaker, Stand or Fall // Fight or Flight, Raging River, Camouflage, Intrude on the Mind.
  9. TICKET (about 9) edict variants | Structural Collapse, Perilous Predicament, Catch // Release, Rite of Ruin, Undercity Plague ("sacrifices an artifact and a land of their choice"), Demanding Dragon, Indulgent Tormentor (edict "unless" with a life alternative), Witch-king of Angmar, Phyrexian Obliterator, Tomb Blade, Legate Lanius, Tectonic Hellion, Nature's Wrath, Din of the Fireherd.
  10. Bidding | Illicit Auction, Mages' Contest, Pain's Reward | one shared turn-order bidding primitive (3 cards; TICKET if wanted). Choose-then-keep | Fortunate Few, Malik Grim Manipulator (secret simultaneous choice). Walking Desecration. Targeted inline choice | Selective Snare, Aphetto Dredging (cast-time choice slot). Pyromancer's Goggles, Primal Amulet | "when that mana is spent" head on a mana ability.
  11. Un-set / meta singletons: Brushstroke Paintermage, Fascist Art Director, Greater Morphling, Jester's Sombrero, Tolabow, Unknown Event Shores, Gleemax, Infernal Spawn of Infernal Spawn of Evil, Day of the Moon, The Clone Saga, A Container of Booster Packs, Chira All In, Duelists' Convocation International.
- **Wrong-but-MODELED risks (v1162):** none known open. Fixed this milestone: random-target legality and the multi-target retarget (both v1161 risks), plus Leyline of Sanctity's mis-read "You have hexproof". Hired Torturer reveals before the life loss (not observable). `effects_as_payer` reads "they ..." pieces only for the verbs lose / discard / draw / gain (`_cant_rider_effects`); anything else fails closed.
