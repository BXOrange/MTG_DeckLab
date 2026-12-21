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

## PAR-342 · Static and quoted grants, P/T and keywords, characteristics, text changes

- **Started / last update:** 2026-12-21 / 2026-12-21 (milestone 5)
- **Goal of this run:** milestone 1 (popularity order, scan v1204 `backend/data/exports/offene-fragmente-2026-12-21-v1204-zuordnung.jsonl`): Akroma's Will (EDHREC 185, only open sentence "creatures you control gain lifelink, indestructible, and protection from each color until end of turn.") plus every open card sharing that grant shape (keyword lists with "protection from each color" / "protection from <quality>" in a mass "gain" grant).
- **Done:** milestone 1 at PARSER_VERSION 1205: `grant_fixed_protection` (`effect_rows/pump_keywords.py`) now takes a group subject (`SUBJECT`, attached refused) and the "until your next turn" clocks, and strips the Oxford-comma "and ". Gained 1 card: Akroma's Will (both modes, "choose both" with a commander executed in `tests/test_par342_group_protection_grant.py`). Full-pool spec diff: exactly 1 card changed, 0 losses. No new effect type, param key or target kind. Milestone 2 at PARSER_VERSION 1206 (`tests/test_par342_static_grants_and_copies.py`, 14 executed tests): parser rows widened for Auton Soldier and Sakashima the Impostor (copy exceptions: myriad, article-less legendary, delayed `return ~` tail), Liliana of the Dark Realms (one ability, one announced target, the +X/-X half chosen on resolution via `choose_effect_on_resolution` now carrying targets; Pemmin's Aura, Brightling, Endling, Greater Morphling, Multiform Wonder, Shorecrasher Elemental get the same corrected reading, tests for Liliana, Pemmin's Aura and Brightling), Toxrill (counters "on them"), PuPu UFO (base power = live count), Thrumming Stone (granted ripple N via `grant_spell_keyword.amount`), Ichormoon Gauntlet (two quoted loyalty grants), Debt to the Deathless ("2 times X" = `twice_x`); hand-authored Gond Gate (`lands_enter_untapped` + `affects`) and Sphinx of the Second Sun (`additional_beginning_phase` at `main2`). Side gains of the same rows: Lazav Dimir Mastermind, Lazav the Multifarious, Muddle the Ever-Changing (parse-level only), Rakalite (executed). Spec diff vs 1205: 0 lost, 7 changed (Sarkhan, Soul Aflame: Legendary inside the copy; the six modal cards: one ability instead of two). No new effect type, param key, target kind, handler/static/line row. Milestone 3 at PARSER_VERSION 1207 (`tests/test_par342_m3_grants.py`, 17 executed tests): parser gains Mob Rule (rider antecedent "power N or greater"), Toph (earthbend X = experience counters), The Spear of Leonidas (modal-trigger bodies read their subject: "it"), Lord of the Nazgul (hyphenated protection quality `ring-bearers` + `GameObject.is_ring_bearer`), Decadent Dragon // Expensive Taste ("look at and play" + multi-card face-down exile; side gains Mindleecher, Pip-Boy 3000, Predators' Hour); hand-authored Alandra, Sky Dreamer, Gisa (`die_to_exile.track_exiled_with`, `linked_exile_move.keywords`), Fraying Sanity (`mill` selector `enchanted_player`), Magewright's Stone (`has_tap_cost_ability` filter key), Nuclear Fallout, Oviya, Quest for Renewal, Shadow of the Second Sun. Rewritten existing test: `test_bug92_subtype_values.py` protection vocabulary loop also covers `RING_BEARER_QUALITY`. Milestone 4 at PARSER_VERSION 1208 (`tests/test_par342_m4_grants.py`, 16 executed tests): parser gains Phyrexian Censor (negated-subtype `enters_tapped_static`), Laughing Jasper Flint ("but don't own" type addition, `singular_subtype` plurals), Dion, Bahamut's Dominant ("~ and other X you control have" split), Unctus, Grand Metatect (granted `TAPPED` trigger; side gain Dionus), Rammas Echor ("creatures you control with <keyword>" pump subject; side gains Rally of Wings, Mu Yanling, Serra the Benevolent), Scion of Draco (per-colour keyword grants in the `each creature that's` row), Absolute Virtue (group-protection row; player protection from "each of your opponents" via `continuous.player_static_protection_covers`, used by targeting and `deal_damage`), Wand of Orcus (normalize fold "it and <group> gain"), Amalia Benavides Aguirre ("its power is exactly N" referent condition), Mind Flayer ("dominate monster" ability word), Collective Voyage (variable-payment payoff: search for the total paid); hand-authored The Ten Rings. Full-pool spec diff vs 1207: 16 newly modeled, +1 hand-authored, 0 lost, 3 spec changes (Labyrinth Raptor, Nog, Rinoa; still unmodeled). Model counts unchanged (1,082 / 187 / 81 / 807 / 782); no new effect type, param key or target kind. Milestone 5 at 1209 (`tests/test_par342_m5_characteristics.py`, 14 executed tests): gained Xu-Ifit (returned creature loses abilities before its own enters trigger, dropped by the same grant instruction in `GrantUntilEffect._suppress_own_enters_triggers`, not by a generic check at stack placement; test: an unrelated loss of abilities does not cancel an already triggered enters trigger), Grave Betrayal (`return_effects` rider), Amoeboid Changeling (empty `set_creature_types` no longer dropped; every-type marker removed), Tinybones, Idol of False Gods, Spider-Ham, Don Andres, Grimoire of the Dead, Iymrith, Silumgar (`pump.group_player: event_player`), Radiant Destiny, Lifecraft Engine, Tangletrove Kelp, Wand of the Worldsoul; side gains Archway of Innovation, Damia, Doctor Octopus, Krang, Flockchaser Phantom, Oko Lorwyn Liege, The Raven Man, The Ten Rings. Spec diff: 22 newly modeled, 0 lost, 5 changed (still unmodeled). Handler rows +3 (1,085), others unchanged.
- **In progress:** milestone 6 next. Milestone 5 committed (whole suite `-q` green apart from config.json; parser guards `--full-cache` 413 passed). Last whole `--full-cache` pass: bdb29c35 (milestone 2).
- **Next step:** commit milestone 5, then milestone 6 (re-measure the scan at v1209, EDHREC order).
- **Decisions:** —
- **Baselines / artefacts:** scan v1204: 4,936 open Commander-legal cards; PAR-342 closes 488 (v1205: 487). v1206 full-pool dump diff vs 1205: 35,493 cards, 12 parser gains, 2 hand-authored, 0 lost, 7 changed. Model counts unchanged: handler rows 1,082, static rows 187, line rows 81, effect types 807, param keys 782. v1207 full-pool diff vs 1206: 15 newly modeled (7 parser, 8 hand-authored), Decadent Dragon // Expensive Taste newly MODELED, 0 lost, 2 spec changes (Headliner Scarlett, Kogla and Yidaro). Model counts unchanged (1,082 / 187 / 81 / 807 / 782).
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (missing gitignored local config.json); `test_dynamic_analysis.py::...::test_worker_pool_bounds_concurrent_jobs` is timing-flaky under load.
- **Residue:** the rest of PAR-342 (re-measure at v1208). Skipped, with reason: Nazgul ("a deck can have up to 9 cards named ~": the deck validator works on names only); Ozai, the Phoenix King (needs the unspent-mana count condition plus a replacement of the mana-pool emptying that turns the lost mana red: no mana-loss hook); Deadly Tempest (the destroy tally `permanents_destroyed_this_way` is one integer, "each player ... they controlled" needs a per-controller tally); Hunting Velociraptor (prowl has no engine mechanic: a conditional alternative cost granted to spells); Nazgul Battle-Mace (quoted trigger on a sacrifice event with a graveyard return and an unless-pays-life rider); Shay Cormac ("lose protection and ward until end of turn": protection and ward are not removable keywords, only hexproof/indestructible are); Azure Beastbinder (the base-P/T half is conditional on "if it's a creature" checked once on resolution, a continuous `active_if` would also animate a Vehicle crewed later); New Blood (resolve-time chosen creature-type text change); Displaced Dinosaurs ("as a historic permanent enters, it becomes a 7/7 Dinosaur creature": a persistent per-object characteristic set at entry, no such primitive). Headliner Scarlett and Kogla and Yidaro are still unmodeled elsewhere. Milestone 5 skipped: Mirror Shield (a granted "blocks or becomes blocked by" trigger: BECOMES_BLOCKED is not in `GRANTABLE_TRIGGER_EVENTS`); Kaito, Bane of Nightmares (conditional "it is a 3/4 Ninja creature" on a planeswalker that stops being one); Judith (grant deathtouch and lifelink to the spell on the stack); Akroma, Vision of Ixidor (+1/+1 per listed keyword); Minthara (ward {X} from experience counters); Suspend (grant suspend to the exiled card); Welcome to . . . // Jurassic Park (per-opponent targeted artifact becomes 0/4 Wall for as long as you control the Saga).
