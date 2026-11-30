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
- **Done:** v1104 (+4, 0 regressed, 27,047 / 35,444): "if you would lose the game, instead <body>" -> `lose_game_instead` replacement and "the next time you would lose the game this turn, instead <body>" -> `next_loss_replacement` (installs a self-removing, end-of-turn `LoseGameInsteadReplacement` in `player_effects`); `catalogue/loss_replacement_statics.py`, `effect_rows/loss_instead.py`, `game/effects/loss_replacements.py`. Exquisite Archangel, The Golden Throne, Stunning Reversal, Nira. Tests `tests/test_par294_loss_replacements.py`. Shadowing 5 passed. Earlier: v1103 (+20, 0 regressed, 27,043 / 35,444): open damage multiplier/bonus grammar `parser/oracle/catalogue/damage_modifier_statics.py` ("if <a|another> [colour/type] source [you control]|~|enchanted creature would deal [non]combat damage [to ...], it deals double|twice|that much plus N instead"; also behind "as long as"/"max speed" prefixes) -> `double_damage`/`additional_damage`; engine scope params in `game/effects/replacements.py` (`_damage_source_scope_ok`: self_only, attached_only, exclude_self, source_filter, combat_only, noncombat_only, players_only). Unbreathing Horde (PAR-284) joined the Phantom shield. Tests `tests/test_par294_damage_modifier_statics.py`. Shadowing check 5 passed.
- **In progress:** nothing.
- **Next step:** Liliana's Other Contract parses (blink transformed body) but its DFC return is not engine-tested; Lich's Mirror needs a "shuffle hand, graveyard and all permanents you own into your library" instruction (unclaimed, fail-closed); Enduring Angel has a different head. Then the next shapes from the v1101 assignment: "the next time you would ... this turn" for other events (21 solo), spell-conditional "if this spell was kicked/cast from a graveyard ... instead" (12 solo), die/leave -> exile (20 solo), draw replacements (15 solo), create (16 solo).
- **Decisions:** Selected by the orchestrator: highest `only` count among open tickets at v1101. Left out of the damage grammar: instant/sorcery/spell sources (Pyromancer's Swath/Gauntlet, Fire Servant, Sulfuric Vapors), multi-subtype sources (Valley Flamecaller), "this turn" durations/chapters (Flame of Keld, Overblaze), "plus x"/die-roll amounts (Hawkeye, Goblin Bowling Team, Fated Firepower).
- **Baselines / artefacts:** v1104, 27,047 / 35,444 covered. v1101 full-pool scan: `P2 Ersatzeffekte` 523 sentences / 515 touched / 292 only.
- **Known failures:** None. The config-file test needs the ignored local config path; runs use the bundled example there temporarily.
- **Residue:** The rest of the package (see Next step).
