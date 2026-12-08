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

## PAR-330 · Face-down piles and separation

- **Started / last update:** 2026-12-07 / 2026-12-07
- **Status:** **Paused** by the 2026-12-07 priority directive in `BACKLOG.md` (no milestone was in progress). Not eligible until ENG-71 is closed and PAR-335 has re-ranked the family tickets; then resume from *Next step*.
- **Goal of this run:** Build the pile shapes (face-down piles, shuffled piles, choose-a-pile, N-pile separation, attacker / blocker piles) for the cards named in the backlog text; the ticket was promoted after its second deferral (PAR-292 → PAR-298), so every card ends built or hand-authored, never routed on.
- **Done:** nothing yet.
- **In progress:** nothing.
- **Next step:** (once eligible again) Read the PAR-292 pile entry in `Done_Backend.md` ("Two-pile splits", `reveal_split_piles` / `separate_piles`) and size each named card with `parser_probe.py blocked` and `understand-card`; group by shared shape (face-down exile pile + later search / manifest; opponent picks a pile; each player separates N piles; combat piles), build the largest shared shape first, hand-author true one-offs.
- **Decisions:** Selected by the orchestrator: anti-rollover priority (deferred twice).
- **Baselines / artefacts:** PARSER_VERSION 1164. v1164 full-pool scan `backend/data/exports/offene-fragmente-2026-12-07-v1164-vollpool*`. Coverage (`coverage_report.py --no-db`): 27,733 / 35,444 total, 27,167 / 32,595 Commander-legal.
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** —

## PAR-336 · Open cards in the EDHREC top 2,000

- **Started / last update:** 2026-12-08 / 2026-12-08 (M4 done, uncommitted; M1 f93c4f7c, M2 ede312a3, M3 b44b5162 committed)
- **Goal of this run:** Size and cluster the 127 open top-2,000 cards, then close them cluster by cluster in committed milestones (shared axes first, hand-authored verified singletons after), re-measuring the bucket table after each milestone.
- **Done:** M1. Sizing (below). Implemented clusters 1 and 2: spell-cost discounts by colour pair / colour + type / historic (Goblin Anarchomancer 564, Oketra's Monument 1056, Jhoira's Familiar 1067, Nightscape Familiar 1164; Urza's Incubator 311 hand-authored) and the `retain_mana` static (Electro 1239, Ashling 1584). PARSER_VERSION 1181. 7 open top-2,000 cards closed; no regressions; no new type, key or kind (`spell_color` now also takes a list, frame domain regenerated). Tests `tests/test_par336_spell_cost_filters.py`.
  M2 (v1182): cluster 3 Strionic Resonator 609 (`triggered_ability_you_control` kind, `triggered_ability` stack category), Lithoform Engine 1767 ("permanent spell" type word), Thousand-Year Storm 1397 (`count_from_trigger_event: prior_instant_sorcery_casts`, stamped on SPELL_CAST), Illusionist's Bracers 1654 (hand-authored); cluster 4 Siren Stormtamer 1218, Rebuff the Wicked 1521, Null Elemental Blast 1540 through the existing `spell_filter` param with the filter keys `multicolored` / `targets_any` (no param key added); cluster 5 Dawn's Truce 358, Flare of Fortitude 739 (new alias type `lock_player_life_until_eot`), plus "also gain" for the group pump. +29 MODELED, 0 lost. Counts 1,072 rows / 804 types / 780 keys (gate ceilings raised for rows and types with reasons). Tests `tests/test_par336_stack_copy_counter_grants.py`. Cluster 6 sized (no code): filed as MEC-181.
  M3 (v1183): cluster 7 Urza 796 (shuffle lead on the cast window), Bonehoard Dracosaur 1400 (`you exiled a land card this way` on `exile_top_of_library`), Case of the Locked Hothouse 1565 (solved top-of-library lead) parsed; Valgavoth 1302 (graveyard_redirect scope `opponent_uncontrolled` + `track_exiled_with`, `life_payment` on `linked_exile_permission`, turn gate), Wild-Magic Sorcerer 1651 (`grant_keyword` `from_zone`), Ugin 1649, Chandra 1421 (`if_not_cast_specs` on the resolution play offer, runtime type `chandra_exile_cast_or_burn`) hand-authored; cluster 8 Banner of Kinship 613 (entry counters per chosen-type creature) parsed, Patriarch's Bidding 1538 hand-authored (`each_player_chooses_type_return_all`); cluster 9 Lively Dirge 1683, Eerie Ultimatum 1569 (`return_from_graveyard` pick count / total-MV budget / `distinct_names`), Ghalta 1083 (`any number` from hand) parsed. +15 MODELED (incl. Myojin of Life's Web, Radha, Redshift), 0 lost. Counts 1,072 rows / 806 types / 780 keys (ceiling raised 804 -> 806 with reasons). Tests `tests/test_par336_cast_exiled_chosen_reanimate.py`.
  M4 (v1184): coloured channel on `continuous.cost_reduction_for` (`colored` on a contributor, applied by `_adjust_cost` and surfaced by `legal_actions`) -> Morophon 1605 hand-authored; `aggregate: max_per_player` on the structured count selector ("the greatest number of artifacts an opponent controls") -> Cavern-Hoard Dragon 1370 parsed; Six 596 parsed (`during your turn` gate on the retrace grant + "nonland permanent" expands to the permanent types, no `nonland_only`); Torment of Hailfire 628 parsed (repeat X times over the existing counter pay-or-lose row). Hand-authored: Hammer of Nazahn 721, Trouble in Pairs 617, Unbreakable Formation 574, Caged Sun 962 (`mana_produced_includes: chosen_color`), Descent into Avernus 902, Spelunking 752. +10 MODELED, 0 lost; counts 1,072 / 806 / 780 (unchanged). Tests `tests/test_par336_singletons_m4.py`.
- **In progress:** nothing.
- **Next step:** M5, the remaining 89 open top-2,000 cards (scratchpad `open2000_v1184.txt`; top 500: 1, top 1,000: 5, rest of the top 2,000: 83), ranked order: Akroma's Will 185 (blocked by PAR-337), Imp's Mischief 644, Reconnaissance 881 (needs a targeted `remove_from_combat` + untap), Archway of Innovation 926 (improvise for the next spell), Approach of the Second Sun 956, Mechanized Production 983, Mirror Entity 1010, Charismatic Conqueror 1063, then 1,063+ ascending. Re-derive the list first (`find_fragments.py --out-dir`, filter to rank <= 2,000), `understand-card` each, parser row when the shape recurs, else hand-author. Leftovers from M2: Twinning Staff 1693, Mutational Advantage 1972, Akroma's Will 185 (see *Residue*).
- **Decisions:** Selected by the orchestrator under the owner's 2026-12-08 instruction "PAR-336 is the last thing to do for now, stop the loop afterwards". ENG-71 (the ticket's "no new effect types or param keys before ENG-71" gate) is closed; new types and keys follow 14_PARSER_GRAMMAR_DESIGN.md §9 and the ENG-73 growth gate.
- **Baselines / artefacts:** HEAD 280b99c8, PARSER_VERSION 1180 baseline (`par336_base.json`): 27,714 / 35,444 covered; open top 500 3, top 1,000 18, top 2,000 106 (127 in the top 2,000), top 5,000 501. After M1 (v1181, `par336_m1.json`, `coverage_report.py --no-db`): 27,725 covered; open top 500 2, top 1,000 17, top 2,000 101 (120 in the top 2,000), top 5,000 501, rest 4,773. Counts 803 effect types, 1,069 handler rows, 780 param keys (unchanged). After M2 (v1182, `par336_m2.json`, `coverage_report.py --no-db`): 27,754 covered; open top 500 1, top 1,000 15, top 2,000 95 (111 in the top 2,000), top 5,000 499, rest 4,755. Counts 804 effect types, 1,072 handler rows, 780 param keys. After M3 (v1183, `coverage_report.py --no-db`): 27,769 covered; open top 500 1, top 1,000 13, top 2,000 85, top 5,000 499. Counts 806 effect types, 1,072 handler rows, 780 param keys. After M4 (v1184, `coverage_report.py --no-db`): 27,779 covered; open top 500 1, top 1,000 5, top 2,000 83 (89 in the top 2,000), top 5,000 499, rest 4,752. Counts 806 effect types, 1,072 handler rows, 780 param keys. Long list with every open clause: scratchpad `open2000.txt` (find_fragments v1180 run in `frag/`). Cards: Goblin Anarchomancer, Jhoira's Familiar, Nightscape Familiar, Oketra's Monument, Ashling, Electro + Urza's Incubator (authored); the Monuments / Familiars below the top 2,000 came along (Kefnet's Monument, Sunscape / Thornscape / Thunderscape Familiar).
  Cluster table (popularity weight 32 / 16 / 8 per rank bucket, per effort):

  | # | Cluster | Cards (rank) | Existing primitive / missing piece | Route |
  | --- | --- | --- | --- | --- |
  | 1 | Spell-cost filters | Incubator 311, Anarchomancer 564, Oketra 1056, Jhoira 1067, Nightscape 1164 (done); Cavern-Hoard Dragon 1370, Morophon 1605 | `cost_reduction` filters exist; Dragon = "this spell costs {X} less, X = greatest number of artifacts an opponent controls" (the `where X` self row reads power only); Morophon reduces only colored mana (no colored-reduction axis) | done / Dragon: parser row; Morophon: MEC |
  | 2 | Retain mana | Electro 1239, Ashling 1584 (done); The Last Agni Kai 1937 (also needs excess-damage mana) | `retain_mana` static | done |
  | 3 | Copy a stack object | Strionic Resonator 609, Thousand-Year Storm 1397, Illusionist's Bracers 1654, Lithoform Engine 1767, Twinning Staff 1693 | `copy_target_ability` / `copy_spell` exist; missing: triggered-only ability pool, permanent-spell copy, replacement "copy it that many times plus one" | done in M2 except Twinning Staff (residue) |
  | 4 | Counter with a qualifier | Siren Stormtamer 1218, Rebuff the Wicked 1521 ("that targets ..."), Null Elemental Blast 1540 (multicolored) | `resolve_spell_filter` has colour / type / mana value; no "targets X" and no "multicolored" key (a new spell-filter key travels as a `counter` param key: growth gate) | done in M2 (spell-filter keys `multicolored`, `targets_any`; no param key) |
  | 5 | Group keyword grants until EOT | Akroma's Will 185 (protection from each color), Dawn's Truce 358, Flare of Fortitude 739, Mutational Advantage 1972 (permanents with counters) | group `grant_keyword` exists; "protection from each color" = PAR-337 vocabulary; "you and permanents you control" player+group; life total can't change | Dawn's Truce, Flare done in M2; Mutational Advantage + Akroma's Will in residue |
  | 6 | Attack / block count limits | Silent Arbiter 1174, Crawlspace 1407, The Eternal Wanderer 1802 (+3 more clauses) | none (grep `max_attackers`/`attack_limit`: absent; `max_blockers` is per-creature) | filed as MEC-181 (M2) |
  | 7 | Cast / play the exiled card | Urza, Lord High Artificer 796, Valgavoth 1302, Bonehoard Dracosaur 1400, Chandra, Torch of Defiance 1421, Ugin, Eye of the Storms 1649, Wild-Magic Sorcerer 1651, Case of the Locked Hothouse 1565 | `grant_graveyard_cast_permission_this_turn`, linked-exile play permissions exist | parser per shape; verify with `blocked` before sizing |
  | 8 | Choose a type / `of the chosen type` | Banner of Kinship 613, Patriarch's Bidding 1538, Morophon 1605 | `choose_creature_type_on_enter`, `chosen_type` | parser / hand-author |
  | 9 | Reanimate with a bound | Lively Dirge 1683, Eerie Ultimatum 1569, Ghalta, Stampede Tyrant 1083 | `return_from_graveyard`; bounds "total mana value N or less", "different names" missing | parser |
  | 10 | Remaining 89 cards | one clause each (Dark Deal, Painful Quandary, Imp's Mischief, Mirror Entity, Marvin, ...); Torment, Six, Hammer, Trouble in Pairs, Unbreakable Formation, Caged Sun, Descent, Spelunking done in M4 | see `open2000_v1184.txt` | singletons: hand-author after `understand-card` |
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Residue:** Urza's Incubator is authored, not parsed: a parser row would make `spell_subtype_from_source` a parser-emitted key (780 -> 781, ENG-73 ceiling) for one card; Herald's Horn and the Incubator are the only users. Morophon 1605 is closed in M4 (coloured channel on `cost_reduction_for`). Observed in M4: in `GameEngine._apply_effect_specs` a `pump` with `selector: previous_selector` after an `add_counters` `group` did not grant the keyword (Unbreakable Formation names the group explicitly instead). Orchestrator check: the plain parsed shape works (engine_bench, "Put a +1/+1 counter on each creature you control. They gain vigilance until end of turn." grants vigilance; 10 MODELED cards emit it, e.g. Ajani Goldmane, Sandstorm Salvager), so this is limited to the conditional "each of those creatures" form inside `_apply_effect_specs`; unconfirmed, no BUG ticket. Open after M2: (a) Twinning Staff 1693: "if you would copy a spell one or more times, instead copy it that many times plus an additional time" needs a copy-count replacement static read by `RulesEngine.copy_spell` / `copy_self_spell` / storm, and the retarget option applies to the additional copy only (`stack_copy_targets.stage` takes one `may_choose` flag for all copies); the Staff's own `{7},{T}` ability already parses. (b) Mutational Advantage 1972: "prevent all damage that would be dealt to those permanents this turn" names the frozen group the first sentence selected (permanents with counters, not only creatures: `_prevent_damage_to_creatures` is creature-only and live), plus "proliferate" in the same card; needs a group-referent prevention. (c) Akroma's Will 185: blocked by PAR-337 ("protection from each color" is the existing quality `all_colors`, not yet in `protection_quality_ok`'s vocabulary) and by a group pump that mixes flag keywords with a protection grant (`_pump_keywords` carries parametric keywords only for ENG-31's firebending); its other mode and the "choose both" header already parse. The clause-level rows used for Rebuff / Stormtamer (`counter_spell_or_ability_targeting`) and the "that targets" tail apply to copy targets too (Mirror Sheen).
