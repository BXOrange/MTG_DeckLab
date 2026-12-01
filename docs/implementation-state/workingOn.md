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

## PAR-296 · Damage

- **Started / last update:** 2026-11-30 / 2026-11-30
- **Goal of this run:** Work the measured `P2 Schaden` package cluster by cluster (largest card unlock per effort first), reusing the PAR-294 damage primitives (damage-modifier grammar, `reduce_damage`, `prevent_damage` source filters, `damage_replacement_this_turn`).
- **Done (PARSER_VERSION 1111, +26 cards, 0 regressed, 27,144 / 35,444; round 2 below):** (A) bare `each of N / up to N / X targets` any-target damage incl. `N times X` (Furious Reprisal, Pinnacle of Rage, Chandra the Firebrand, Myojin of Roaring Blades, Fall of the Titans, Firestorm, Crackle with Power); (B) `damage equal to twice its power` (`amount_multiplier`; Animist's Might, Polliwallop, Punishing Punch, Thing Swing, Duggan); (C) `N damage to <X> and M damage to you / its controller` (Char-Dog, Daredevil's Billy Club, Spicy Oatmeal Pizza, Forge Devil, Neonate's Rush, Shocker Unshakable); (D) mass `each A and each B` via `any_of` (Battle of Frost and Fire, Hour of Devastation); (E) Aura damage to `enchanted creature` / `enchanted artifact's controller` (Fatal Attraction, Tilonalli's Crown, Gremlin Infestation) and `target creature blocking it` (Flowstone Salamander, Godo's Irregulars, Goblin Javelineer). Tests `backend/tests/test_par296_damage_shapes.py` (22). Handler-row pin, lock, history entry 1111, status.{de,en}.js and PARSER_LONG_TAIL coverage lines updated. Shadowing check `--full-cache` 5 passed.
- **Round 2 (PARSER_VERSION 1112, +6, 0 regressed, 27,150 / 35,444):** `<effect> unless <player> has ~ deal N damage to them` (`catalogue/unless_damage.py`, hooked first in `_parse_effect_body_stamped`): composes the existing `optional` node (chooser = target's controller / spell's controller / target player, `acting="chooser"`, new `unless` flag announces the else body's target; accept = `damage` with new `acting_player` selector, decline = the main effect as `else_effects`); pending choice is the state-held `composite_optional` (undo/clone-safe, bots via `legal_actions`). `GameSession._dispatch` now refuses answering another seat's choice in a priority game (`choice_not_your_pick`, was only enforced for opponent-pick kinds). Closed: Dwarven Driller, Lava Blister, Molten Influence, Dwarven Scorcher, Blazing Salvo, Skullscorch. Tests `backend/tests/test_par296_unless_damage.py` (15). Rulings: Scryfall has none for 8 of the 10; Pia's Revolution (chooser is the target opponent, no card returned if the damage is chosen or the card left the graveyard; not built). Shadowing check `--full-cache` run, see report.
- **In progress:** nothing (ready for close or a further round).
- **Next step:** the multi-recipient bite / reciprocal back-hit riders (Residue (2)), then grant-keyword-and-quoted-trigger shapes; re-scan first (`parser_probe.py` scan is ~2.5 min; dump rows once, then regex offline).
- **Decisions:** Selected by the orchestrator: highest `only` count among open tickets at v1110, and the ticket the PAR-294 damage primitives narrow most.
- **Baselines / artefacts:** v1110, 27,118 / 35,444 covered. `P2 Schaden` at v1110 (`find_fragments.py --all-cards --axes`): 369 sentences / 354 touched / 223 only (backlog text: 400 / 383 / 233 from an older scan).
- **Sub-shapes (v1110, SOLO = cards whose only open clause it is; scan = scratchpad rows296.json, regex over unclaimed clauses):** (1) bite `<dealer> deals damage equal to its/their power|toughness to ...` 57 SOLO / 11 also, but long tail (twice-its-power 5: Animist's Might/Polliwallop/Punishing Punch/Thing Swing/Duggan; `another target X` / `creature, planeswalker, or battle` kind 2; multi-recipient `each of N other targets` 3; reciprocal back-hit 4; trailing riders ~15); (2) `unless <victim controller> has ~ deal N damage to them` 10 (Dwarven Driller, Lava Blister, Molten Influence, Dwarven Scorcher, Blazing Salvo, Skullscorch, Pia's Revolution, Barbarian Bully, Combustion Man, Craig Boone) needs a new wrapper; (3) bare `each of N/up to N/X targets` any-target damage 7 (Furious Reprisal, Pinnacle of Rage, Chandra the Firebrand, Myojin of Roaring Blades, Fall of the Titans, Firestorm, Crackle with Power); (4) divided-damage residue 17 (colour-qualified pools, `x plus 1`, `evenly rounded down`, `among N, M, or K`, X targets); (5) `to that <noncreature>'s controller` 14 but each blocked by a conditional/rider; (6) `unless they pay/condition` 8; (7) `deals damage ... equal to <dynamic count>` 171 SOLO, hundreds of distinct counts (no single shape).
- **Known failures:** None. The config-file test needs the ignored local config path; runs use the bundled example there temporarily.
- **Residue:** 215 of the 241 P2-only cards still open after this round. Remaining sub-shapes by SOLO: (1) `unless ... has ~ deal N damage to them` 4 left: Combustion Man (`damage equal to its power`, target's power; needs a dynamic `acting_player` amount), Craig Boone (`that much`, reflexive trigger), Pia's Revolution (separate `target opponent` chooser that is itself a target of the trigger), Barbarian Bully (`a player` may take it: any player, first taker); (2) multi-recipient bite `deals damage equal to its power to each of N other targets` (Betrayal at the Vault, Spinning Wheel Kick, Batroc the Leaper) and reciprocal back-hit riders (Cyclops Gladiator, Durkwood Tracker, Stalking Yeti, Living Inferno); (3) `gains <keyword> and "whenever ~ deals combat damage ..."` until end of turn (Driven // Despair, Duelist's Flame, Herd Heirloom, Predators' Hour, Strength of Will, Vraska Scheming Gorgon; grant machinery, not damage); (4) divided-damage residue 17 (colour-qualified pools, `x plus 1`, `evenly rounded down`, `among 1, 2, or 3`); (5) `damage equal to <dynamic count>` 80, one-off counts; (6) kicked `twice that much instead` (Chocobo Kick) and `if that land was nonbasic/snow, ~ deals N to its controller` (Choking Sands, Molten Rain, Icequake). Fire and Brimstone (`target player who attacked this turn`), Bellowing Fiend (damage-event trigger `that creature's controller` + you) stay open. Rulings checked: Furious Reprisal (distinct targets, enforced in validated cast), Polliwallop (illegal dealer/recipient deals no damage), Hour of Devastation, Fall of the Titans (surge); Thing Swing, Neonate's Rush have none.
