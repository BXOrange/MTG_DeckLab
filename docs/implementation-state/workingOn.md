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

## BUG-108 · Other automatic picks in effects

- **Started / last update:** 2026-12-17 / 2026-12-17 19:45
- **Goal of this run:** every real automatic pick becomes the player's choice; this run closed all families but the ones under *Residue*.
- **Done:** amass with several Armies, High Perfect Morcant, attach the found Equipment, "you may behold", Volcanic Spite, Highcliff Felidar,
  Scion of Halaster, Chains of Mephistopheles, a Battle's new protector, the creature for a "Blight N" cost. Details: `Done_Backend.md`,
  "Automatic picks". Tests: `backend/tests/test_bug108_player_picks.py`.
- **In progress:** nothing.
- **Next step:** add a "total mana value at least N" pick to `RulesEngine._request_choose_objects` (it has only a maximum budget), use it for
  the effect form of collect evidence, then offer Food or three graveyard cards for forage; after that the cost forms.
- **Decisions:** one existing choice mechanism per kind of pick; nothing is asked where one option exists or all are identical (Ezuri's
  Predation's token pairing stays automatic).
- **Baselines / artefacts:** PARSER_VERSION 1202 (no parser source changed); full-cache run 31,239 passed, frontend 72 passed.
- **Known failures:** only `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth`
  (the Git-ignored `config.json` is missing on this machine); not ours.
- **Residue (EDHREC rank):**
  - Collect evidence takes the highest mana values first. Effect: Incinerator of the Guilty 7680, Lamplight Phoenix 19100, Memory Vampire 22027,
    Evidence Examiner 25614, Surveillance Monitor 28613. Cost: Analyze the Pollen 7331, Extract a Confession 10615, Behind the Mask 19034,
    Tenth District Hero 19318, Crimestopper Sprite 25123, Bite Down on Crime 26077, Vitu-Ghazi Inspector 26391.
  - Forage always prefers a Food. Effect: Corpseberry Cultivator 12610. Cost: Feed the Cycle 7634.
  - Both cost forms need a pick field on the cast / activate offer, a check before payment, `castController.js` with a Playwright test, and
    the bots' `fill_costs`. Sites: `keyword_actions_mixin.py`, `player_costs_mixin.py`, `casting_mixin.py`, `activation_mixin.py`.
  - Kotis, Sibsig Champion 7349: "exile three other cards from your graveyard" takes the oldest; same pick field.
  - Dance with Calamity 4147: the stop-or-continue gamble is resolved greedily; needs an interactive loop.
  - The Master, Gallifrey's End 12421: a tie for "the opponent with the most life" takes the first; the villainous-choice request cannot carry
    a chosen opponent yet.
