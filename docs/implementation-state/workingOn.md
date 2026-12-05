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

## PAR-300 · Counters

- **Started / last update:** 2026-12-01 / 2026-12-05.
- **Goal:** Complete the measured `P2 Marken` package and validate its gameplay.
- **Done:** PLR-9 v1128 added player-scoped and measured placements, loyalty and lore, host step triggers and threshold gates. The counter checkpoint adds exact P/T kinds, donor/recipient choices, scoped removal and movement, last-known amounts, triggered keyword counters with timestamps, simultaneous placement copies, and announced distributions for targeted spells and triggers. The merge ports the segmenter changes to its split modules and retains PLR-9's measured damage allocations and localization.
- **Distribution milestone:** v1130 chooses untargeted shares at resolution, including target-player groups, measured last-known source amounts and the correct tapped-opponent pool for Crashing Wave. Cleopatra and Katsumasa use the shared filtered, optional multi-target counter row. 123 focused tests passed.
- **Latest milestone:** v1131 adds optional any-number placements, attached and previously targeted counter doubling, Delirium at triggering and resolution, counter-threshold transforms and time counters on cards with Suspend exiled by a play-window effect. 103 focused checks passed, including real card plays and parser locks.
- **Baseline:** v1130 measured 27,571 / 35,295 overall and 26,999 / 32,604 Commander-legal. The fixed pool comparison against v1129 found nine newly parser-modeled cards and zero lost claims. The v1129 axis scan assigned 284 counter fragments across 264 cards, with 133 cards assigned only to this package. The local isolated pool differs in size from the previous pool. On it, v1131 measured 27,565 / 35,444 overall. On the same pool, v1135 measured 27,568 / 35,444 overall. The ledger delta against v1131 lists Protean Hydra, Shambling Swarm and Bounty of the Hunt as newly supported, with zero losses. The v1135 Commander-legal tally was 27,004 / 32,595, and the fresh binding/shadowing run passed with 221 tests.
- **Latest milestone (v1134):** A battlefield self counter-removal trigger can schedule counter changes on the same permanent at the next end step. The self reading is limited to that trigger so Systems Override remains fail-closed until its prior-target capture is implemented. Protean Hydra is covered from cast and damage prevention through one delayed placement per removed counter. The full-cache v1131 scan exposed a capped target row shadowing the unbounded each-of counter row; v1133 routes that form to the unbounded row. Focused run: 285 passed and one full-cache check skipped by the tier guard. The v1134 full-cache binding and shadowing run passed (217 tests together with the counter suite).
- **Suspend validation:** 93 focused checks passed. The Ecstatic Beauty regression verifies that a card exiled by its play window fires its own counter-removal ability (Dinosaurs on a Spaceship), in addition to the existing Suspend action and last-counter tests.
- **Residue:** Remaining variable pools, delayed removal, random allocation and other counter-gated actions. Rhino's targeted distribution is covered by gameplay tests.
- **Delayed allocation milestone (v1135):** Shambling Swarm and Bounty of the Hunt use one delayed ability for the quantities actually placed on the original battlefield visits, after replacements. All 37 counter distribution tests passed, including cleanup priority, replacement ordering and clone, a blinked recipient, and prohibited placement.
- **Axis scan:** The independent v1131 all-card scan assigned 270 counter fragments across 251 cards, with 125 cards assigned only to this package. The counter-only rows also include linked recipients (Call of the Death-Dweller and Wicked Slumber), payment and arbitrary removal, and counter-gated actions.
- **Prior-target and random kind milestone (v1136):** Systems Override binds its Spacecraft gate and fixed delayed removal to the same target visit even after a placement doubler changes the amount. Crystalline Giant selects a missing counter kind using the replayable game RNG. Both real cards passed gameplay checks. The expanded focused suite passed 291 tests and the v1136 full-cache binding/shadowing run passed 224 tests. The v1136 all-card tally was 27,570 / 35,444.
- **Linked recipients milestone (v1137):** Each counter in Wicked Slumber and Call of the Death-Dweller chooses independently from the same eligible pool. Return riders receive the batch's successful entry visits. Counter recipient choices are state-owned and preserve the original pool across clones. Focused run: 294 passed, one full-cache check skipped by the tier guard. Fixed-pool v1137 coverage was 27,572 / 35,444 overall and 27,008 / 32,595 Commander-legal, up seven cards with no losses from v1131.
- **Variable resolution pools (v1138):** Feast of the Victorious Dead reuses the gate's death-history count once at resolution. Stumpsquall Hydra uses the cast X of the original battlefield visit and includes that visit in the allocation when present. Its recipient pool includes opponents' noncreature battlefield commanders and still works after the Hydra leaves. The expanded parser and gameplay run passed 623 tests. v1138 full-cache binding and shadowing passed (230 tests), and the fixed pool measured 27,574 / 35,444 overall and 27,010 / 32,595 Commander-legal.
- **Announcement-time pools (v1139):** Lathiel freezes a maximum budget from life gained and can assign positive shares that total less than that maximum. Undercity Upheaval freezes its graveyard count before casting costs. Conditional wrappers propagate the frozen division and keep their resolution predicates. The expanded focused suite passed 646 tests, including the one- and two-recipient Lathiel checks and Undercity's change-in-response check. The separate full-cache binding and shadowing run passed 233 tests. The fixed pool measured 27,576 / 35,444 overall and 27,012 / 32,595 Commander-legal, up 11 cards with zero losses from v1131.
- **Reflexive and counter-gated milestone (v1140):** Yannik uses a mandatory untargeted choice, the original source visit's exile duration, and a distinct allocation trigger measuring the chosen creature's last battlefield power. Bulwark Ox and Tyrant Guard grant protection only to controlled creatures with actual counters. Focused run: 650 passed, one full-cache check skipped by the tier guard. All four cards named in the backlog line currently parse as modeled.
- **v1140 verification:** Full-cache binding and shadowing passed (237 tests). The fixed pool measured 27,579 / 35,444 overall and 27,015 / 32,595 Commander-legal.
- **Counter-qualified targets and payments (v1141):** Banewhip Punisher and Mutant's Prey recheck the required counter on resolution. Chisei offers a counter from a controlled permanent; Magmatic Sprinter offers the exact oil payment from its original battlefield visit. The focused run passed 659 tests, with one full-cache check skipped by the tier guard.
- **Last-counter event:** Individual removal events identify the single removal that empties a counter kind, including when a batch removes several counters. The existing last-time-counter event still drives Suspend. The counter and Suspend suites passed 98 tests.
- **v1141 verification:** Full-cache binding and shadowing passed (246 tests). The fixed pool measured 27,584 / 35,444 overall and 27,020 / 32,595 Commander-legal.
- **Last-counter trigger (v1142):** Orcish Mine destroys its enchanted land and deals damage to that land's controller. The stack records the attachment visit when the Aura or host leaves so a later visit cannot be destroyed by the old trigger. The focused run passed 629 tests with one full-cache check skipped by the tier guard. All 85 attachment regressions passed, and all three Orcish Mine cases also passed with the Aura cast normally.
- **v1142 verification:** Full-cache binding and shadowing passed (249 tests). The fixed pool measured 27,585 / 35,444 overall and 27,021 / 32,595 Commander-legal.
- **Variable removal (v1143):** Rhys chooses from all counters on the target at resolution. Hex Parasite measures the counters actually removed, including removals after a kind choice. The expanded focused suite passed 649 tests, with one full-cache check skipped by the tier guard.
- **v1143 coverage:** 27,587 / 35,444 overall and 27,023 / 32,595 Commander-legal.
- **Residue measurement (v1142):** The full-pool scan assigned 252 counter fragments across 235 cards, with 118 cards assigned only to P2 Marken.
- **Controlled donor and payoff (v1144):** Sanctuary Warden chooses an eligible controlled creature or planeswalker while resolving. The payoff survives a separate counter-kind choice and applies only after a counter is removed. The mandatory shape is also used in modal effects. The focused run passed 651 tests, with one full-cache check skipped by the tier guard.
- **v1143 verification:** Full-cache binding and shadowing passed (251 tests).
- **Fixed group removal (v1145):** Dyadrine collects the full set of eligible creatures before removing any counters. The payment and resulting draw and token are covered with two eligible creatures and with too few creatures.
- **v1144 verification:** Full-cache binding and shadowing passed (253 tests). Coverage was 27,589 / 35,444 overall and 27,025 / 32,595 Commander-legal.
- **v1145 verification:** Full-cache binding and shadowing passed (255 tests). The fixed pool measured 27,590 / 35,444 overall and 27,026 / 32,595 Commander-legal.
- **v1146 verification:** Full-cache binding and shadowing passed (258 tests). The fixed pool measured 27,591 / 35,444 overall and 27,027 / 32,595 Commander-legal.
- **Variable group removal (v1146):** Chandra, Legacy of Fire supports zero, a partial group, and every eligible controlled permanent. Its same-turn permission applies to the cards exiled by the actual removal tally.
- **Distributed removal (v1147):** Galloping Lizrog chooses untargeted per-donor amounts before any counters move. Three removals split over two creatures produce six counters, and opponent creatures are ineligible. The focused run passed 657 tests with one full-cache check skipped by the tier guard.
- **Bounded and exact removal (v1148):** Sensational Spider-Man draws for the actual stun removals across both players’ permanents. Overseer of Vault 76 opens its reflexive trigger only after the full quest payment. Declining a partially allocated payment removes nothing. The focused run passed 660 tests with one full-cache check skipped by the tier guard.
- **v1147 verification:** Full-cache binding and shadowing passed (259 tests). The fixed pool measured 27,592 / 35,444 overall and 27,028 / 32,595 Commander-legal.
- **v1148 verification:** Full-cache binding and shadowing passed (262 tests). The fixed pool measured 27,594 / 35,444 overall and 27,030 / 32,595 Commander-legal.
- **Counter removal during activation:** Self-paid counter costs and negative loyalty costs use the ordinary removal primitive. Their last-counter triggers fire even if the source leaves during the subsequent state-based actions. The focused counter and payment suites passed 335 tests.
- **Draw and measured self-removal (v1149):** Jace’s zero-loyalty ability reveals the actual draw and measures the removal from its mana value. Normal draw and Dredge replacement are covered. The focused run passed 646 tests with one full-cache check skipped by the tier guard. The separate kicked-copy ability still needs a starting-loyalty copy exception, so the complete card remains unmodeled.
- **Starting loyalty (v1150):** Jace, Mirror Mage now binds as a complete card. Its kicked copy is nonlegendary and starts with one loyalty, a copiable value of the token. The original keeps its printed loyalty. The zero-loyalty tests now activate through the normal full-card binding. The focused run passed 732 tests with one full-cache check skipped by the tier guard.
- **Next step:** Verify the outstanding full-cache gates and coverage measurements. Continue with measured payment on Magnanimous Magistrate. The raw-pool scan found random target allocation only on Astral-only Orcish Catapult, which has no Commander legality; keep its disposition explicit alongside the counter scope audit.
- **Validation environment:** Use the isolated card cache and refreshed raw legality store. Native Windows can time out in dynamic-analysis multiprocessing. Run HTTP serially with PLR-9's example configuration available. Focused logs, coverage ledger and the full fragment scan are in ignored `backend/data`.
