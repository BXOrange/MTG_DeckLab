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

- **Started / last update:** 2026-12-16 / 2026-12-17 01:30
- **Goal of this run:** close the ticket in batches, one commit per batch.
- **Done:** "this spell costs ... <gate>" (`static_self_cost_gated`), its conditions and per-counts (PARSER_VERSION 1193).
- **Next step:** batch 2, granted spell keywords: one engine hook "spells you cast of <class> have <keyword>", judged by
  `game/spell_class.py`. Then batch 3 onwards from the list under *Residue*.
- **Decisions:** a class of spells is always `spell_phrase.parse_spell_class` → `spell_filter`; no new `spell_*` key.
- **Baselines / artefacts:** scan of 2026-12-17 at v1193: 103 cards close here. Reproduce with `find_fragments.py --axes`.
- **Known failures:** baseline at v1193 (30,044 passed): only
  `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth`
  (the Git-ignored `config.json` is missing on this machine); not ours.
- **Residue:** (clusters of the 103 closing cards)
  - Mandatory additional cast costs: discard / sacrifice / tap / exile / -1/-1 counter (Bankrupt in Blood, Goblin
    Grenade, Magmatic Insight, Necrotic Fumes, Shared Discovery, Scarscale Ritual, Treacherous Greed, Scorched Earth).
  - "Unless <player> pays": Erratic Portal, Rhystic Deluge, Plague Fiend, Nakaya Shade, Wild Might, Vaporous Djinn.
  - Activated ability cost changes: Belt of Giant Strength, Ghostfire Blade, Hylda's Crown of Winter, Oppressive Rays.
  - Remaining self-cost gates and counts: Bitter Downfall, Hollow One, Avenge, Thrasta, Shadow of Mortality.
  - Coloured reduction per count: Khalni Hydra, Demilich, Eluge.
  - "If it's bargained" and other gates on the spell's own cast state.
  - Optional additional cost that discounts per object: the March cycle, Gorex.
  - Taxes on activations that target a group: Kopala.
  - Plot, forecast and ninjutsu costs: Doc Aurlock.
  - Payments by another player or scaled by a count: Mind Whip, Umbilicus, Thelon's Chant, Extravagant Spirit.
