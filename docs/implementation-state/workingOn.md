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
- **Next step:** Remaining measured solo shapes (v1098 `blocked`): "each unblocked creature has base P/T" (Inkfathom Witch needs a group noun) and "loses all abilities and has base P/T N/N until end of turn" (Sudden Spoiling, Vedalken Humiliator, Polymorphist's Jest: needs ability-loss + pt_set on a player's group); group/player fixed protection (Crypsis "creatures your opponents control", Spare from Evil "non-Human creatures", Cliffside Rescuer "each of your opponents" = player protection quality, Floating Shield/Kabira "the chosen color" from an ETB choice, Devoted Caretaker "instant spells", Samite Elder "each of that permanent's colors", Dominaria's Judgment conditional list); then the "you may have <~/target> get/become" prefix (Cultivator of Blades, Junkyo Bell, Mirkwood Meditator, Master of Winds). Static "enchanted creature gets -x/-x, where x" is a separate static row.
- **Decisions:** <choices made and why, so they aren't re-litigated>
- **Baselines / artefacts:** <snapshot paths, measured numbers, PARSER_VERSION>
- **Known failures:** <red tests and whether they are ours or pre-existing>
- **Residue:** <what is still open once a run ends part-done — clusters, blockers, cards>
```

---

## PAR-294 · Replacement effects

- **Started / last update:** 2026-11-30 / 2026-11-30
- **Goal of this run:** Work the measured `P2 Ersatzeffekte (would/instead)` package cluster by cluster (largest card unlock per effort first), including the named PAR-284/PAR-291 close items.
- **Done:** v1107 (+12, 0 regressed, 27,084 / 35,444): spell-conditional "instead" is the spell's own alternative text (RULE 608.2c), reusing the `if_else` override IR; new cast-record conditions (`static_rows/static_conditions.py`: cast from a graveyard, wasn't cast from your hand, bargained, foretold, additional cost paid), token "with <keywords>" kept for "X of those tokens", "attacking or blocking creature" target phrase: Plunder the Trollshaws, Twinned Vision, Increasing Savagery, Secrets of the Key, Tidings of War, The Final Days, Starnheim Unleashed, Kellan's Lightblades, Cinder Strike (+ additive riders Nibelheim Aflame, Retrieve the Esper, Ruthless Negotiation). Tests `tests/test_par294_spell_conditional_instead.py` (cast from hand vs flashback graveyard, bargained). Shadowing 5 passed. Earlier: v1106 (+9, 0 regressed, 27,072 / 35,444): token "create / be created" replacements (`catalogue/replacements.py`; engine `substitute_token` gained `from_artifact_tokens`/`scope` opponents/`named_token`): twice-that-many doubler wording (Mondrak, Bard, Adrix and Nev, Elspeth Storm Slayer, Exalted Sunborn), Bilbo (Food -> + Treasure), Quina (+ 1/1 Frog per creation), Draconic Visitor, Bloodspatter Vampire (opponent Clue -> Blood, keeps Blood's ability). Tests `tests/test_par294_token_replacements.py`. Shadowing 5 passed. Earlier: v1105 (+16, 0 regressed, 27,063 / 35,444): (A) turn-long "if a creature [an opponent controls|you control] would die this turn, exile it instead" -> `die_to_exile_this_turn` effect (`effect_rows/die_exile_turn.py`, `game/effects/die_replacements.py`; parks the shared die-to-exile replacement on the controller with an end_of_turn duration): Flaying Tendrils, Malicious Malfunction, Malicious Eclipse. (B) standing die-to-exile with reflexive tail "... When you do, <body>" (`catalogue/die_exile_statics.py`, `then_trigger`/`nontoken_only` params): Head of the Hunt, Nemata, Valentin. (C) draw replacements: standing `draw_instead` and one-shot `next_draw_replacement` (`catalogue/draw_replacement_statics.py`, `effect_rows/draw_instead.py`, `game/effects/draw_replacements.py`): Eruth, Tomorrow, Sages of the Anima, Underrealm Lich, Words of Waste/Wilding/Wind/Worship; optional/skip/targeted/draw bodies fail closed. (D) `LOOK_TOP_SELECT_RE` takes "put N into your hand" without "of them" (Codecracker Hound, Faerie Snoop). Tests `tests/test_par294_die_to_exile.py`, `tests/test_par294_draw_replacements.py`. Shadowing 5 passed. Earlier: v1104 (+4, 0 regressed, 27,047 / 35,444): "if you would lose the game, instead <body>" -> `lose_game_instead` replacement and "the next time you would lose the game this turn, instead <body>" -> `next_loss_replacement` (installs a self-removing, end-of-turn `LoseGameInsteadReplacement` in `player_effects`); `catalogue/loss_replacement_statics.py`, `effect_rows/loss_instead.py`, `game/effects/loss_replacements.py`. Exquisite Archangel, The Golden Throne, Stunning Reversal, Nira. Tests `tests/test_par294_loss_replacements.py`. Shadowing 5 passed. Earlier: v1103 (+20, 0 regressed, 27,043 / 35,444): open damage multiplier/bonus grammar `parser/oracle/catalogue/damage_modifier_statics.py` ("if <a|another> [colour/type] source [you control]|~|enchanted creature would deal [non]combat damage [to ...], it deals double|twice|that much plus N instead"; also behind "as long as"/"max speed" prefixes) -> `double_damage`/`additional_damage`; engine scope params in `game/effects/replacements.py` (`_damage_source_scope_ok`: self_only, attached_only, exclude_self, source_filter, combat_only, noncombat_only, players_only). Unbreathing Horde (PAR-284) joined the Phantom shield. Tests `tests/test_par294_damage_modifier_statics.py`. Shadowing check 5 passed.
- **In progress:** nothing.
- **Next step:** Remaining shapes from the v1101 assignment: other spell-conditional "instead" bodies (Increasing Confusion "twice that many", Increasing Ambition/Vengeance, From Father to Son, Waste Management/Expel the Unworthy/Eagles Are Coming/Inscription of Insight kicked target/mode swaps, Prohibit/Overload nested-if, Galadriel's Dismissal, Farsight Ritual/Back for Seconds bargained, Monastery Raid freerunning), token leftovers (Crafty Cutpurse: this-turn controller change of opponents' tokens; Dockbreacher: "beyond the first 1 they create each turn" per-turn counter; Worldwalker Helm: Map is not in NAMED_TOKEN_WORDS; Flitwing/Esix/Moonlit Meditation: optional "you may"/first-time; Halving Season; The Ancient Dingus), remaining "next time" forms (Aegis of Honor, Eye for an Eye, Bamboozling Beeble, Forcefield; "source of your choice"), single-object die->exile riders (Essence Burn needs the "black or green creature or planeswalker" target phrase; Fiery Annihilation has an equipment-exile sentence in between; Unnatural Aggression names "the creature an opponent controls" of a fight; Serpentine Spike multi-target damage), exile-with-counter/LKI-power forms (Rayami, Draugr Necromancer, Ravenous Slime, Darkness Crystal; each also blocked by a second clause), Words of War (targeted body). The "spell cast this way would be put into a graveyard, exile it instead" family (~20 cards) is NOT solo: each card's cast-permission head is unclaimed too. Lich's Mirror and Liliana's Other Contract DFC return still open.
- **Decisions:** Selected by the orchestrator: highest `only` count among open tickets at v1101. Left out of the damage grammar: instant/sorcery/spell sources (Pyromancer's Swath/Gauntlet, Fire Servant, Sulfuric Vapors), multi-subtype sources (Valley Flamecaller), "this turn" durations/chapters (Flame of Keld, Overblaze), "plus x"/die-roll amounts (Hawkeye, Goblin Bowling Team, Fated Firepower).
- **Baselines / artefacts:** v1107, 27,084 / 35,444 covered. v1101 full-pool scan: `P2 Ersatzeffekte` 523 sentences / 515 touched / 292 only.
- **Known failures:** None. The config-file test needs the ignored local config path; runs use the bundled example there temporarily.
- **Residue:** The rest of the package (see Next step). Cry of the Carnarium's "exile all creature cards in all graveyards that were put there from the battlefield this turn" needs a per-card graveyard-entry history. Pursuit of Knowledge / Obstinate Familiar ("you may ... instead" optional draw replacements) need a per-event choice and stay unclaimed.
