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

## PAR-299 · Cast permissions and alternative costs

- **Started / last update:** 2026-12-01 / 2026-12-01
- **Goal of this run:** Work the measured `P2 Zauber-Erlaubnis und Alternativkosten` package cluster by cluster (largest card unlock per effort first), including the named residue in the backlog text (Trap tallies, prowl paid flag, graveyard casts with extra costs, cast-from-exile permissions).
- **Done:** Shape A engine+parser: `self_graveyard_or_exile_cast_permission` gained `additional_cost` (closed gerund vocabulary: pay N life, discard, sacrifice, exile another X card from graveyard, remove N counters among creatures) and `exclusive` ("but not from anywhere else"); `GameObject.additional_cast_cost` is now a property (permission cost only in graveyard/exile/stack-after-cast, never from hand; `cast_permission_cost` stash); spell cards (sorcery/instant) may carry the permission line (`line_spell_cost_static`). Tests: `tests/test_par299_self_graveyard_cast_costs.py` (16 pass). Shape D: `combat_restriction` kinds `landwalk_ignored` (global, `landwalk` param, `combat.ignored_landwalk_slugs`) and `blocks_shadow_as_though_shadow` (`combat.can_block`): Deadfall, Lord Magnus, Gosta Dirk, Great Wall, Undertow, Quagmire, Ur-Drago, Crevasse, Staff of the Ages, Aetherflame Wall, Heartwood Dryad, Wall of Diffusion; `tests/test_par299_landwalk_shadow_permissions.py`.
- **In progress:** nothing running. v1123 landed (history, lock, matcher-order pin, status.{de,en}.js, PARSER_LONG_TAIL synced). Probe diff +22 / -0 regressed; coverage_report --no-db 27,414 / 35,444; plain suite 28,765 passed / 518 skipped; full-cache shadowing + bind 6 passed.
- **Next step:** Build shape B (player-level "you may pay X rather than pay the mana cost for <spells> you cast" alternative-cost grant, ~12 cards) or shape F's Shoal cycle (exile a <color> card with mana value X from hand), then the A residue listed below.
- **Decisions:** Selected by the orchestrator: highest `only` count among open tickets at v1122 (206, ahead of PAR-300's 192).
- **Baselines / artefacts:** v1122, 27,392 / 35,444 covered (fresh parse). v1122 scan (`find_fragments.py --all-cards --axes`, /private/tmp/claude-501/-Users-berndzacharias-Repositories-MTG-DeckLab/ec3b3e01-b7c8-4199-8268-bfea01cb0667/scratchpad/ff9/): `P2 Zauber-Erlaubnis und Alternativkosten` 577 / 557 / 206 (backlog text: 618 / 595 / 193 from an older scan).
- **Sub-shapes (v1122, 207 only-cards, by head/body, SOLO ~ cards):** A) self-recursion "you may cast this card from your graveyard [by discarding/paying life/exiling/sacrificing in addition to paying its other costs | using its mutate/bestow/warp ability | if <cond>]" ~16 (Alien Symbiosis, Demonic Embrace, Dragon Man, Helbrute, Quilled Greatwurm, Rona, Wickerfolk Indomitable, Brokkos, Detective's Phoenix, Timeline Culler, Their Number Is Legion, Haakon, Ebondeath); B) "you may pay X rather than pay the mana cost for <spells> you cast" (Fist of Suns, Jodah, Leyline of Mutation, Rooftop Storm, Runeforge Champion, Kentaro) ~6 + "rather than pay <cost-kind> cost" (Forge Anew, Gavi, Advancing the Spirit, Kili, New Perspectives, Thick-Skinned Goblin) ~6; C) "once during each of your turns / once each turn, you may cast <filter> from <zone> [without paying]" ~10 (Arcade Gannon, Dragon's Smile, Vision, Zaffai, Maralen, Cemetery Illuminator, Raul, Kagha, As Foretold, Darksteel Monolith, Tlincalli Hunter); D) "<X> as though" evasion family ~25 (landwalk "can be blocked as though they didn't have Xwalk" x12, "can block creatures with shadow as though", hexproof-targeting, "can attack as though it didn't have defender" x7); E) "you may spend mana as though it were mana of any color" ~8; F) alt-cost "exile/discard X rather than pay this spell's mana cost" (Blazing/Nourishing/Sickening Shoal, Foil, Spinning Darkness, Hand of Emrakul, Zahid, Stalwart Valkyrie, Land Grant, Invigorate, Reverent Silence, Skyshroud Cutter) ~12; G) Eye of Duskmantle/Gwenom/Nashi "if you cast a spell this way, pay life equal to its MV rather than mana cost" 3.
- **Known failures:** None. The config-file test needs the ignored local config path; runs use the bundled example there temporarily.
- **Residue:** shape A rest: Ebondeath/Undead Sprinter ("creature not named ~ / non-zombie creature died this turn" condition), Eelectrocute ("rolled a 6"), Sproutback Trudge (end-step trigger cast), Risen Executioner (+{1} per creature), Squee Dubious Monarch/Scourge of Nel Toth/Worldheart Phoenix/Glimpse the Cosmos (self permission as an alternative cost), Brokkos/Detective's Phoenix/Timeline Culler ("using its mutate/bestow/warp ability"), Demilich (exile 4 instant and/or sorcery). Shape B ("you may pay X rather than pay the mana cost for <spells> you cast" ~12: Fist of Suns, Jodah, Leyline of Mutation, Rooftop Storm, Runeforge Champion, Kentaro, As Foretold, Dragon's Smile, Darksteel Monolith, Tlincalli Hunter, Forge Anew, Gavi...) needs a player-level alternative-cost grant: not started. Shape C ("once each turn, you may cast <filter> from <zone> [without paying]" ~10) not started. Shape E ("spend mana as though any color" ~8) not started. Shape F alt-cost singles (Shoal cycle: exile a <color> card with mana value X; Foil; Hand of Emrakul; Zahid; Stalwart Valkyrie; Land Grant; Spinning Darkness; Invigorate/Reverent Silence/Skyshroud Cutter life-gain alt) not started. Landwalk/shadow leftovers: Street Savvy and Aether Web (compound with a P/T grant), Dragon Hunter ("block dragons as though it had reach"), conditional "can attack as though it didn't have defender" (Backstreet Bruiser, Novice Knight, Expedition Lookout, Surveillance Phantasm, Pride of Hull Clade: need conditions/compound clauses). Named backlog residue (Trap tallies, Winged Portent, Kaervek/Lara/Massimo, Earwig Squad prowl flag, Notorious Throng) untouched.
