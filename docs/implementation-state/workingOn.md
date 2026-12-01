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

## PAR-295 · Graveyard returns and zone moves

- **Started / last update:** 2026-12-01 / 2026-12-01
- **Goal of this run:** Work the measured `P2 Friedhof` and `P2 Zonenwechsel` packages cluster by cluster (largest card unlock per effort first), starting with the named mana-value graveyard target shape and the PAR-284 close items.
- **Done (uncommitted, probe diff vs 1115: +32 MODELED, 0 regressed):** (1) card-type union graveyard kinds `types_<a>_<b>` (generated in `targeting.py`, vocabulary `spec.GRAVEYARD_UNION_CARD_TYPES`, parser `shared.GRAVEYARD_TYPE_UNION`/`_union_type_key`); (2) mass 'return to <dest> all <type> cards in your graveyard that were put there from the battlefield/anywhere this turn' (`combat` filter `arrived_in_graveyard_this_turn`, mass branch of `returns_graveyards` now applies `creature_filter`); (3) 'return [up to one] target A card and [up to one] target B card from your graveyard' pair row; (4) `with power N or less` on the multi and mass return rows.
- **In progress:** nothing. Run 2 (uncommitted, v1117, probe diff +6, 0 regressed, coverage 27,243 -> 27,249): 'with lesser mana value [than the creature that died]' for Havi, Jackdaw Savior, Orah, Riveteers Ascendancy, Scrap Trawler, Death's Oasis (sentinel `TRIGGER_MANA_VALUE_LESS_THAN_BOUND`; rows need a firing-creature referent; Oasis via `mana_value_less_than_trigger`). History, lock, row-order pin, coverage lines done; shadowing 5 passed, bind check 1 passed, plain suite 28638 passed / 518 skipped. Ready to close or continue with residue.
- **Next step (current, superseded: ticket is ready to close or continue with residue shapes):** write tests/test_par295_graveyard_returns.py, then close-out steps above. The named mana-value shape already parsed; its 8 cards are blocked by riders (it gains <quoted>, create token attached, monarch instead), not the MV slot. Older step: Re-measure "return target <type> card with mana value N or less from your graveyard" (backlog: 10 cards, e.g. Can't Stay Away, Orzhov Charm; needs a mana-value key on graveyard target kinds plus one `filter_slots` row) with `parser_probe.py blocked`, then sub-cluster both packages of the v1114 scan by head/body and SOLO count.
- **Decisions:** Selected by the orchestrator: highest combined `only` count among open tickets at v1114 (190 + 69 = 259, ahead of PAR-297's 254) and lower ID.
- **Baselines / artefacts:** v1115, 27,211 / 35,444 covered. v1114 scan (`find_fragments.py --all-cards --axes`, /private/tmp/claude-501/-Users-berndzacharias-Repositories-MTG-DeckLab/ec3b3e01-b7c8-4199-8268-bfea01cb0667/scratchpad/ff5/): `P2 Friedhof` 341 / 334 / 190, `P2 Zonenwechsel` 219 / 205 / 69 (backlog text: 425 / 415 / 239 and 236 / 221 / 76 from an older scan).
- **Known failures:** None. The config-file test needs the ignored local config path; runs use the bundled example there temporarily.
- **Residue:** Rider sentences after a return measured at 8 solo cards (it gains <quoted>/haste + exile-instead: Can't Stay Away, Carnage, Bloodfeather Phoenix, Dreams of the Dead, Geth, Kheru Lich Lord, Llanowar Greenwidow, Moira and Teshar; each needs a grant on the returned object). Remaining sub-shapes (solo): 'share a creature type' pairs (3), 'lesser mana value than the creature that died' (6), return attached Aura/Equipment (7), rider sentences after a return (Can't Stay Away, Carnage, Return Triumphant, Scrounge, Recommission).
