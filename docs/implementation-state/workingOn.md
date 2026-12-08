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

- **Started / last update:** 2026-12-08 / 2026-12-08 (M8 committed as defcc0e2; M9 done, uncommitted; M7 0f9eadbd; M6 55e0912a, M1 f93c4f7c, M2 ede312a3, M3 b44b5162, M4 038c8a80, M5 aa04a520).
- **Goal of this run:** Size and cluster the 127 open top-2,000 cards, then close them cluster by cluster in committed milestones (shared axes first, hand-authored verified singletons after), re-measuring the bucket table after each milestone.
- **Done:** M1. Sizing (below). Implemented clusters 1 and 2: spell-cost discounts by colour pair / colour + type / historic (Goblin Anarchomancer 564, Oketra's Monument 1056, Jhoira's Familiar 1067, Nightscape Familiar 1164; Urza's Incubator 311 hand-authored) and the `retain_mana` static (Electro 1239, Ashling 1584). PARSER_VERSION 1181. 7 open top-2,000 cards closed; no regressions; no new type, key or kind (`spell_color` now also takes a list, frame domain regenerated). Tests `tests/test_par336_spell_cost_filters.py`.
  M2 (v1182): cluster 3 Strionic Resonator 609 (`triggered_ability_you_control` kind, `triggered_ability` stack category), Lithoform Engine 1767 ("permanent spell" type word), Thousand-Year Storm 1397 (`count_from_trigger_event: prior_instant_sorcery_casts`, stamped on SPELL_CAST), Illusionist's Bracers 1654 (hand-authored); cluster 4 Siren Stormtamer 1218, Rebuff the Wicked 1521, Null Elemental Blast 1540 through the existing `spell_filter` param with the filter keys `multicolored` / `targets_any` (no param key added); cluster 5 Dawn's Truce 358, Flare of Fortitude 739 (new alias type `lock_player_life_until_eot`), plus "also gain" for the group pump. +29 MODELED, 0 lost. Counts 1,072 rows / 804 types / 780 keys (gate ceilings raised for rows and types with reasons). Tests `tests/test_par336_stack_copy_counter_grants.py`. Cluster 6 sized (no code): filed as MEC-181.
  M3 (v1183): cluster 7 Urza 796 (shuffle lead on the cast window), Bonehoard Dracosaur 1400 (`you exiled a land card this way` on `exile_top_of_library`), Case of the Locked Hothouse 1565 (solved top-of-library lead) parsed; Valgavoth 1302 (graveyard_redirect scope `opponent_uncontrolled` + `track_exiled_with`, `life_payment` on `linked_exile_permission`, turn gate), Wild-Magic Sorcerer 1651 (`grant_keyword` `from_zone`), Ugin 1649, Chandra 1421 (`if_not_cast_specs` on the resolution play offer, runtime type `chandra_exile_cast_or_burn`) hand-authored; cluster 8 Banner of Kinship 613 (entry counters per chosen-type creature) parsed, Patriarch's Bidding 1538 hand-authored (`each_player_chooses_type_return_all`); cluster 9 Lively Dirge 1683, Eerie Ultimatum 1569 (`return_from_graveyard` pick count / total-MV budget / `distinct_names`), Ghalta 1083 (`any number` from hand) parsed. +15 MODELED (incl. Myojin of Life's Web, Radha, Redshift), 0 lost. Counts 1,072 rows / 806 types / 780 keys (ceiling raised 804 -> 806 with reasons). Tests `tests/test_par336_cast_exiled_chosen_reanimate.py`.
  M4 (v1184): coloured channel on `continuous.cost_reduction_for` (`colored` on a contributor, applied by `_adjust_cost` and surfaced by `legal_actions`) -> Morophon 1605 hand-authored; `aggregate: max_per_player` on the structured count selector ("the greatest number of artifacts an opponent controls") -> Cavern-Hoard Dragon 1370 parsed; Six 596 parsed (`during your turn` gate on the retrace grant + "nonland permanent" expands to the permanent types, no `nonland_only`); Torment of Hailfire 628 parsed (repeat X times over the existing counter pay-or-lose row). Hand-authored: Hammer of Nazahn 721, Trouble in Pairs 617, Unbreakable Formation 574, Caged Sun 962 (`mana_produced_includes: chosen_color`), Descent into Avernus 902, Spelunking 752. +10 MODELED, 0 lost; counts 1,072 / 806 / 780 (unchanged). Tests `tests/test_par336_singletons_m4.py`.
- **In progress:** nothing.
- **M6 (v1186, uncommitted):** parsed Legion Leadership 1235 ("double power ... and it gains first strike"), Fists of Flame 1882 (keyword-first pump row + existing `cards_drawn_this_turn` for-each), Proft's Eidetic Memory 1737 ("drawn more than N cards" condition), Wound Reflection (new `resource` value `life_lost_this_turn`, per-opponent `lose_life` `measure_per_player`), Bitterbloom Bearer 1760 (colour-pair "and" no longer splits), Wan Shi Tong 1201 (half-X draw + "searches their library" trigger verb), In Garruk's Wake 1509 (repeated owner scope), Ugin the Spirit Dragon 1575 (announced-X ceiling + "one or more colors" group), Ugin the Ineffable 1100 -3 half only, Jin-Gitaxias 1744 (cast-counter + once-per-turn limit), Uro 1593 / Kroxa ("unless it escaped"), Brass's Tunnel-Grinder 1619 front face (`amount_payment` "plus 1"). Hand-authored: Temur Battle Rage 1496 (ferocious rider on `previous_subject`; the second line is a separate ability so the parser cannot chain it). Counts 1,075 / 806 / 780 (rows ceiling 1072 -> 1075 with reasons). Tests `tests/test_par336_m6.py`.
- **M7 (hand-authored, no PARSER_VERSION change, uncommitted):** 20 cards authored, 0 regressed: Liberator 1261, Overlord of the Hauntwoods 1761, Charming Prince 1763, Venser 1989, Demonic Counsel 1835, Taunt from the Rampart 1941, Witness Protection 1962, Arwen 1876, Phyrexian Obliterator 1893, Kazuul 1898, Anticausal Vestige 1860, Cultivator Colossus 1607, Terastodon 1457, Scheming Symmetry 1841, Rankle 1428, Jaxis 1736, Feldon of the Third Path 1581, Codsworth 1556, Ghalta and Mavren 1784, Koma 1471. No new effect type, param key or target kind in the parser MODELED set (806 types, 780 keys, 1,075 rows unchanged). Engine pieces: `put_from_hand_onto_battlefield` `repeat` (frame regenerated, role-classified), target kinds `other_creature_you_own` and `aura_or_equipment_you_control` (with German labels), `cast_mana_exceeds_source_stat` `stat: power`. Tests `tests/test_par336_m7.py` (22). Kozilek 1571 and Monster Manual were verified as not simply claimable (see below).
- **M8 (hand-authored, PARSER_VERSION stays 1186, uncommitted):** 15 cards authored, 0 regressed (probe diff): Varragoth 1991 (boast `search` to library top), Monster Manual 1939 (back half "Zoological Study", mill 5 + return a creature), Arid Archway 1500 (`this_way_pool` Desert gate on surveil), Baleful Mastery 1446 (new `alternative_cost_paid` flag, chosen-opponent draw), Stubborn Denial 1537 (`if_else` on ferocious over two `counter` variants), Battle Angels of Tyr 1794 (new context condition `player_has_most`), Kozilek 1571 (draw to seven; `counter` with `mana_value: x` over `discard_mana_value_x`, announced X bounded by the discard pool), Full Throttle 1298, Great Train Heist 1123 (Spree; new `your_combat_phase` static condition kind; `create_turn_trigger` over a player target via `recipient_player_id_override`), Sephiroth back half 1212 (emblem, "sacrifice any number"), Ulamog the Defiler 1567, Extraplanar Lens 1695 (`same_name_as_imprinted` object-filter key + `mirror_produced_mana`), Wedding Ring 1843 (`copy_permanent` `creators: target`; new context conditions `player_controls_named`, `player_is_active`), Summon: Fenrir 1931 (`grant_flash_until_eot` `grants_flash: false`, a riders-only next-spell record). No new effect type or handler row (806 / 1,075); new param keys only inside existing frames (`copy_permanent.creators`, `grant_flash_until_eot.grants_flash`, frames regenerated; `model_counts` still 780). Tests `tests/test_par336_m8.py` (21).
- **M9 (v1187, uncommitted):** authored Caduceus 1459, Dark Depths 1490 (engine: played lands now receive printed entry counters), Galadriel's Dismissal 1633 (`phase_out` `group_player`), Sting 1642 (static kind `source_in_combat_with`), The Skullspore Nexus 1668 (`matching_power` in the batch capture), Marvin 1094 (filter key `without_same_name_as_reference`, reuses `grant_borrowed_activated_ability` `source_mode: group`), Valakut Exploration 1594 (Skrelv's Hive 1127 was already authored; its open-list entry was stale); Eldrazi Temple 1686 parsed (`mana_riders` creature-type list). No new effect type, handler row or param key (1,075 / 806 / 780). Tests `tests/test_par336_m9.py` (16). Ugin the Ineffable 1100 (+1) and the Tunnel-Grinder back face are routed below.
- **Open top-2,000 after M9 (route per card):** 24 listed (coverage: 973 covered / 24 open / 0 never)
  - MEC-181 (widened): Silent Arbiter 1174, Crawlspace 1407, The Eternal Wanderer 1806, The Aetherspark 1802, Port Razer 1980; Alexios 1305 ("can't attack its owner") also here and in MEC-183.
  - MEC-182 (new): Odric 1497.  MEC-183 (new): Alexios 1305 ("can't be sacrificed").  MEC-184 (new): Ugin the Ineffable 1100 (+1), with Mechtitan Core.  MEC-185 (new): Season of Gathering 1781 (+5 siblings).
  - PAR-337: Akroma's Will 185.
  - singletons.md ("Top-2,000 mechanic residue", sweeper 0 exact siblings): Goblin Welder 1612, Seize the Spotlight 1766, The Last Agni Kai 1937, Malcolm 1585, Call Forth the Tempest 1799, The Darkness Crystal 1119, The Black Gate 1187, Forge Anew 1215, All Will Be One 1382, Comet Storm 1454, Norn's Annex 1921, Twinning Staff 1693, Mutational Advantage 1972.
  - singletons.md, same group: Brass's Tunnel-Grinder back face 1619 (Tecutlan's discover trigger needs per-source mana provenance on the paid cost).
- **Next step:** close PAR-336.
- **Decisions:** Selected by the orchestrator: anti-rollover priority (deferred twice).
- **Baselines / artefacts:** PARSER_VERSION 1164. v1164 full-pool scan `backend/data/exports/offene-fragmente-2026-12-07-v1164-vollpool*`. Coverage (`coverage_report.py --no-db`): 27,733 / 35,444 total, 27,167 / 32,595 Commander-legal. After M8 (v1186, `coverage_report.py --no-db`): 27,846/35,444 = 78.6% covered; top 500 494/1/0, top 1,000 497/0/0, top 2,000 965 covered / 32 open / 0 never; top 5,000 2,502/498; rest 22,823/4,742; probe diff 0 regressed. After M9 (v1187, `coverage_report.py --no-db`): 27,854/35,444 = 78.6% covered; top 500 494/1/0, top 1,000 497/0/0, top 2,000 973 covered / 24 open / 0 never; top 5,000 2,502/498; rest 22,823/4,742; probe diff 0 regressed (diff file empty).
- **Known failures:** `tests/services/test_config_and_workers.py::TestConfigFile::test_shipped_config_json_parses_and_is_the_source_of_truth` (needs the Git-ignored `backend/mtg_analyzer/config.json`; environmental, pre-existing).
- **Orchestrator review of the M5 triage (2026-12-08):** the two MEC drafts are not filed. (1) Skrelv 1127 / The Black Gate 1187: the temporary `cant_be_blocked_by` restriction with a blocker `filter` exists (`attachments_transforms._mark`, `combat.blocker_allowed`), and scoped "hexproof from" is a synthetic keyword (`hexproof_from_quality.py`); route `author`, and file a ticket only for a piece that is really missing (chosen-colour binding into the filter, "a player with the most life or tied"). (2) Ugin, the Ineffable 1100 / Ugin, the Spirit Dragon 1575: "one or more colors" is the `colors: [W, U, B, R, G]` target filter Ugin, Eye of the Storms already uses (M3); route `author`/`parse`. The Aetherspark and Port Razer 1980 are attack restrictions in the same declaration check, so MEC-181 is widened to carry them (BACKLOG).
- **Engine observation (M4, unconfirmed):** in `GameEngine._apply_effect_specs` a `pump` with `selector: previous_selector` after an `add_counters` `group` did not grant the keyword (Unbreakable Formation names the group explicitly instead). Orchestrator check: the plain parsed shape works (engine_bench, "Put a +1/+1 counter on each creature you control. They gain vigilance until end of turn." grants vigilance; 10 MODELED cards emit it, e.g. Ajani Goldmane, Sandstorm Salvager), so this is limited to the conditional "each of those creatures" form inside `_apply_effect_specs`; unconfirmed, no BUG ticket.
- **Residue:** —
