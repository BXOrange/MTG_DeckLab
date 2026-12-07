# Backlog — open work, as tickets

**The single list of open work, backend and frontend.** Put a new line in the right document:

| Kind | Lives in | Rule |
| --- | --- | --- |
| **Open points** | this file | Only open scope. No history, no residue. |
| **Worklogs** | [Done_Backend.md](Done_Backend.md), [Done_Frontend.md](Done_Frontend.md) | What shipped and *why it was built that way*. |
| **Examples** | [PARSER_LONG_TAIL.md](PARSER_LONG_TAIL.md) | Calibration samples + strategy for the parser tail. |
| **Singleton queue** | [singletons.md](singletons.md) | One-off cards (confirmed via `parser_probe.py blocked` to share no cluster) — a queue for `hand-author-card`, never batched into a ticket; promote a pair that shares a shape. |
| **Working memory** | [workingOn.md](workingOn.md) | Resumable state of the ticket in progress, incl. a partly done ticket's **residue**. Read first when resuming; delete the block on close. |

**Closing a ticket = deleting it here** and filing its narrative in the matching `Done_*.md`
section — no `[x]`, "shipped" note or "moved to Done" pointer. A partly done ticket keeps only its
terse open point (id, title, one clause) here; residue goes in its `workingOn.md` block. Ticket ids
are stable; reuse a retired id only for the same subject. Sequencing: the priority directive below, while it
exists, then [10_COMPLETION_ROADMAP.md](10_COMPLETION_ROADMAP.md). Parked tickets and permanent non-goals live in
[DEFERRED.md](DEFERRED.md) (promote by moving the block back here).

| Prefix | Category |
| --- | --- |
| `ENG` | Game engine — turn/stack/priority loop, layers, targeting, combat plumbing |
| `PAR` | Parser — oracle-text → `AbilitySpec` recognition (`parser/oracle/`) |
| `MEC` | Game mechanics — a named MTG mechanic with no engine primitive yet |
| `PLR` | Player management — seats, multiplayer, bots, accounts, sessions |
| `VIS` | Visuals — frontend UI/UX |
| `DB` | Database — card cache, saved decks, persistence, data freshness |
| `ANA` | Deck analysis — UC2 |
| `BUG` | Bugs — a shipped behaviour that is wrong (a wrong-but-`MODELED` claim, a silently dropped clause); not missing coverage |
| `REL` | Release & deployment — steps done when cutting a release (version pins, locks, packaging), not during development |

---

## Priority directive (2026-12-07, owner)

**Correctness and the IR metamodel come before coverage.** The 2026-12-07 re-evaluation at PARSER_VERSION
1164 found Commander staples covered (EDHREC top 500: 99.4 %, top 2,000: 93.6 %; all 62 saved decks fully
covered), while parser work since v912 unlocked cards with a median EDHREC rank of about 16,000. Meanwhile
stage S0b of the [atom/composition design](../concepts/14_PARSER_GRAMMAR_DESIGN.md) never landed for effect
parameters: a spec is a `type` plus an untyped `params` bag (788 distinct keys, about 112 of them spelling
"which player / which object"), and about 35 MODELED cards carry subtype values that do not exist and
silently do nothing. This directive overrides cards-per-effort ranking for every selector, including the
`ticket-grinder` and `ticket-discover-and-grind` agents.

### Work order

1. **BUG-92**, then **BUG-93** (wrong and lost claims).
2. **ENG-70 → ENG-71 → ENG-72** (S0b: vocabularies, parameter frames, target frames), strictly in this order.
3. **ENG-73** and **ENG-74** (growth gate and alias consolidation; behaviour evidence), after ENG-71, in either order.
4. **PAR-335** (popularity-weighted planning, ledger and planning-document refresh). It touches tooling and
   documents only and may run in parallel with 1–3.
5. **PAR-336** (open EDHREC top-2,000 cards), after BUG-92 and PAR-335.

### Pushed back

- **PAR-301 – PAR-309 and PAR-327 – PAR-334** (family tickets and PAR-298's routed residue; the cards named in
  PAR-327 – PAR-334 have median EDHREC ranks between about 12,000 and 21,000): paused and not eligible for
  selection until ENG-71 is closed. Afterwards they are re-ranked with PAR-335's popularity weighting;
  clusters containing EDHREC top-5,000 cards come first.
- **PAR-330** was started before this directive: stop at its next green milestone, keep its `workingOn.md`
  block as resumable state, and do not start further milestones until it is eligible again.
- **`singletons.md` hand-authoring**: only cards in the EDHREC top 5,000 until PAR-335 has re-sorted the queue.
- **ANA-5**: after PAR-335; its developer-side singleton sync must use the new admission and ranking rules.
- Not affected: ENG-69, MEC-144, VIS, REL (independent tracks, normal order).

### Rules while the directive is active

The standing metamodel rules in
[14_PARSER_GRAMMAR_DESIGN.md §9](../concepts/14_PARSER_GRAMMAR_DESIGN.md#9-standing-metamodel-rules) apply
to all parser, engine and catalogue work. In addition, until ENG-71 is closed, parser changes may add neither
an effect type nor a new param key: reuse existing ones or wait. The directive's own tickets (BUG-92, BUG-93,
ENG-70 – ENG-74) are exempt only for what their scope names. Remove this directive once ENG-71, ENG-73 and
PAR-335 are closed; the §9 rules stay.

---

## ENG — Game engine

- **ENG-72 · Structured target frames replace `TargetSpec.kind` strings (S0b, part 3).** v1164 has 1,572
  allowed kinds:
  - 125 hand-named type × scope combinations (`artifact_creature_or_land_you_control`);
  - 1,447 generated graveyard unions whose structure lives only in the name
    (`opponent_graveyard_types_battle_enchantment_land`);
  - `TARGET_FRAMES` decomposes 101 of the 125, 34 `kind ==` branches remain in `targeting.py`, and
    `creature_filter` is a second, overlapping qualifier channel.

  Make the frame (object class / card types, zone, controller or owner scope, qualifiers from the
  ENG-70/71 filter vocabulary) the spec-level representation. `legal_targets` dispatches on structure only,
  and the parser's `TARGET` grammar emits frames. The placement enumerations `destination`, `rest_destination`, `hit_destination` and
  `chosen_fate` (zones mixed with verbs, left open by ENG-70) become frame values.
  The per-slot target kinds of multi-target types left by ENG-71 (`source_target_kind`/`dest_target_kind`,
  `fighter_kind`/`other_kind`, `first_target_kind`, `recipient_target_kind`, `dealer_kind`, `mover_kind`,
  `what_kind`/`to_kind`, `attach_target_kind`, `copy_target_kind`, `protected_target_kind`, …) become
  slot-qualified frames. Old kind strings stay readable through a compatibility map
  until no spec emits them. Exit: no kind-string branches; the design's S0b exit criterion is met; legal-target
  sets are unchanged on sample boards for every changed spec.
- **ENG-73 · ISA growth gate and alias consolidation.** Registered effect types grew from 457 (2026-09) to
  807 (366 aliases, 72 one-card specials, 128 instructions on 116 declared ISA operations). Handler rows grew
  from 783 (2026-10-27) to 1,081. The design's "do not grow the enumerated row count" gate is not enforced.
  - **Gate:** a test fails when an effect type is registered without an `isa.py` classification as
    instruction or alias with a frame (ENG-71), or when a one-card special is registered under
    `game/effects/` instead of behind `game/card_catalogue/`. Every `PARSER_VERSION_HISTORY.md` entry records
    the handler-row, effect-type and param-key counts.
  - **Consolidation:** collapse aliases that only parameterize their instruction into params, largest first:
    `create_continuous_effect` 84, `move_object` 51, `exile` 39, `copy_object` 26; the player-keyword statics
    `player_hexproof` and `player_shroud` (BUG-92) into one type with a `keywords` param. Move card-named runtime
    modules (`blitzwing.py`, `megatron.py`, `optimus_prime.py`, `flamewar.py`, `dragon_brothers.py`, …)
    behind the catalogue. Retired type names stay accepted as aliases until no spec emits them.
  - **Param spellings left by ENG-71:** fold `exclude_self` (sacrifice's "another") into the universal
    `excludes_source` the binder stamps, and lower the repetition count `times` through the shared amount
    lowering so it merges with the amount keys.
  - **Exit:** type and row counts are reported and below the baseline; zero-loss diff.
- **ENG-74 · Behaviour evidence for MODELED claims.** MODELED means "every clause claimed and the card binds"
  (BUG-12 invariant), not "does what is printed". Leyline of Sanctity (fixed in v1162) and the BUG-92 cards
  bound and did nothing.
  - Record an evidence level per card (`parsed`, `bound`, `executed`) in the coverage ledger and reports.
  - Add a full-cache satisfiability check: every static, anthem or grant filter can match some object under
    the ENG-70 vocabularies, and every target frame has a possible legal target class.
  - Add an opt-in `engine_bench`-based smoke tier: board each MODELED card, then cast, activate or trigger it
    in a standard scenario, and flag exceptions and no-op resolutions for triage.
  - `coverage_report.py` and the Engine-Status tab show `executed` separately from `bound`.
  - ENG-71 residue for the satisfiability check: `vocabulary.PLAYER_SCOPE_SUBSETS` holds the emitted words, not
    consumer-traced ones, for the generic `controller`/`owner`/`scope`/`players` filter- and trigger-dict
    contexts, and it is per key, not per (type, key) (`acting: controller` passes on `optional`, whose consumer
    reads only `chooser`). Trace those consumers and narrow per type where they differ.
- **ENG-69 · Replacement order choice during a life payment.** Paying life is losing life (RULE 119.4), so it passes the replaceable `LIFE_LOSS` pre-event (`lose_life`). With two applicable life-loss replacements (two Bloodletter of Aclazotz, an opponent paying Phyrexian mana on your turn) RULE 616.1 asks the affected player to order them, which a synchronous cost payment cannot resume; `LIFE_GAIN` has the same shape. Not reproduced yet: write the failing test first.


## PAR — Parser

Fragment-axis tickets carry `touched` / `only` counts from a `find-fragments`
discovery: cards containing the family / cards whose every open sentence belongs to
it; overlapping upper bounds, not guaranteed unlocks. Before implementation,
re-scan and verify subfamilies and remaining blockers with `parser_probe blocked`;
before closure, diff full-pool specs for zero losses, execute newly claimed cards,
run the backend suite including full-cache, and re-scan with `find-fragments`.

**Completeness rule.** The PAR family tickets together cover the whole open card cache, not only
Commander. `find_fragments.py --all-cards --axes` writes the card → sentence → package table and fails if
any open card is unassigned; re-run it after every closed ticket and after pool updates, and move newly open
cards into a package at once. Current counts (open cards, sentences, per package) are those of the latest
`offene-fragmente-*-vollpool-achsen.md` report, not numbers in this file. The rule has four parts:

1. **Assignment.** Every open card stays assigned to exactly one package (the quoted package name is the key
   in the assignment table). This is bookkeeping: it does not order the work. Packages parked in
   `DEFERRED.md` are listed by the scan as `GEPARKT …`; `NEVER_SUPPORTED` cards are not open.
2. **Priority follows the weighted rank.** Within the priority directive's order, a package is ranked by the
   popularity-weighted whole-card unlock per effort that the `--axes` report prints (`Score`; weights and
   buckets in `backend/scripts/popularity.py`: EDHREC top 500 / 1,000 / 2,000 / 5,000 / rest / unranked).
   A package that unlocks three top-1,000 staples comes before one that unlocks twenty unranked cards.
   Raw `touched` / `only` counts are upper bounds, not the ranking.
3. **Closing a family ticket.** A family ticket closes once its EDHREC top-5,000 cards are done (MODELED,
   AUTHORED, or parked with a reason) and the rest is routed: cards ranked below 5,000 or unranked stay
   assigned to their package for a later family ticket or `DEFERRED.md`; they do not hold the ticket open.
   Before closing, the bucket report of the re-scan shows zero open cards of the ticket's package in the
   top 5,000.
4. **Residue.** A group under 3 cards after two passes is checked once with `parser_probe.py blocked`; only a
   card that comes back solo with no sibling shape enters `singletons.md` (verified single-card shapes only,
   sorted by rank). Package residue of a closed ticket goes back to a family ticket and its package in the
   assignment table, never into the queue. A family ticket files its own MEC ticket when a grep and
   `engine_bench.py` confirm a missing primitive.

Done means zero open cards in the EDHREC top 5,000 except `NEVER_SUPPORTED` and parked packages; below
that, every open card is still assigned and counted.

- **PAR-335 · Popularity-weighted planning and current planning documents.** The ranking tools weight every
  card of the 35k pool equally (`find_fragments.py --axes` `only` counts, `parser_probe.py rank`,
  `commander_tail_report.py`), so work drifts to cards nobody plays: unlocks since v912 have a median EDHREC
  rank of about 16,000, while 128 cards of the EDHREC top 2,000 are open (v1164).
  - **Tooling:** read `edhrec_rank` from `RawCardStore` (offline, no fetch). Add a popularity weight and a
    rank-bucket report (top 500 / 1,000 / 2,000 / 5,000 / rest / unranked) to `find_fragments.py --axes`,
    `parser_probe.py rank` and `blocked`, `coverage_report.py` and `commander_tail_report.py`. Rank packages
    by weighted whole-card unlock per effort.
  - **Rules:** rewrite the completeness rule above. Every open card stays assigned to a package, but priority
    follows the weighted rank, and a family ticket closes once its EDHREC top-5,000 cards are done and the rest
    is routed. `singletons.md` holds verified single-card shapes only, sorted by rank; package residue of a
    closed ticket goes back to a family ticket, not into the queue. Fix the queue's stale header.
  - **Refresh:** re-measure the coverage ledger (still at v1122). Update the stale counts in this section
    (v912), `10_COMPLETION_ROADMAP.md` (2026-09-15, v393), `PARSER_LONG_TAIL.md` "Where coverage stands"
    (current state only; history goes to `Done_Backend.md`), and the `EffectSpec` table in the authoring
    guide's §5 (it lists about 20 of 807 types).
  - Parking low-ranked cards in `DEFERRED.md` is an owner decision outside this ticket.
- **PAR-336 · Open cards in the EDHREC top 2,000.** 128 cards at v1164 (3 in the top 500, 19 more in the
  top 1,000), e.g.:
  - Akroma's Will (protection from each color);
  - Urza's Incubator, Goblin Anarchomancer, Oketra's Monument, Jhoira's Familiar, Nightscape Familiar
    (cost reductions filtered by type, color or chosen type);
  - Silent Arbiter, Crawlspace (attack and block count limits);
  - Strionic Resonator (copy target triggered ability);
  - Torment of Hailfire, Imp's Mischief, Ghalta, Stampede Tyrant, Mirror Entity, Painful Quandary,
    Siren Stormtamer.

  Sizing: the v1164 full-pool scan joined with `edhrec_rank` (PAR-335's bucket report once it exists). Cluster
  with `parser_probe.py blocked`, build shared axes first, hand-author verified singletons, and re-measure the
  bucket after each milestone. No new effect types or param keys before ENG-71 is closed.
- **PAR-337 · Protection from qualities the engine cannot judge.** BUG-92 (v1166) made a protection quality
  outside the judged vocabulary (`subtype_forms.protection_quality_ok`) fail closed and withdrew 14 cards
  whose protection matched nothing. Build each quality as a predicate in `combat.protection_qualities_cover`
  plus its vocabulary entry, by EDHREC rank: spells / colored spells / instant spells and permanents cast
  this turn (Emrakul, the World Anew 2,417; Emrakul, the Aeons Torn; Devoted Caretaker), mana value N or
  less / greater (Reaver Titan 3,117; Mistmeadow Skulk), permanents with a counter kind (Geyadrone Dihada),
  a supertype or type-qualified creature quality (Sigrid, God-Favored: God creatures; Tsabo Tavoc: legendary
  creatures; Harbinger of Spring: non-Spirit creatures; Ronom Hulk: snow), Frenemy of the Guildpact
  (enemy-colored multicolored). Un-set qualities (Frazzled Editor, Knight of the Kitchen Sink, Louvaq, the
  Aberrant, Proper Laboratory Attire) only if they fall out of a shared predicate. Qualities are values of the
  existing `protections` key; no new key.
- **PAR-338 · Base P/T and a keyword until end of turn in one trigger.** "~ has base power and toughness N/M
  until end of turn and gains <keyword> until end of turn" files the keyword with its duration glued on
  (`pump{keywords: ["first strike until end of turn"]}`), which ENG-70 (v1170) rejects. Battlegate,
  Nightsky, Shorecrasher and Woodlurker Mimic (EDHREC 26,645–31,043) were withdrawn. Find the claiming row
  and split the duration off the keyword list with existing keys; Riverfall Mimic is the working sibling to
  compare against.

Single-axis packages (one missing building block; the rest of the sentence already claims):


Operation families (no single-axis repair; sub-cluster by slot before building):

- **PAR-327 · Edict variants.** `<player> sacrifices <quality> of their choice` beyond the plain edict (23 cards only blocked here at v1164; the measured regex has 49 solo-blocked): several types at once (Catch // Release, Perilous Predicament, Structural Collapse, Undercity Plague, Rite of Ruin), per-count scaling (Din of the Fireherd, Legate Lanius, Phyrexian Obliterator, Nicol Bolas Planeswalker, Tectonic Hellion), `unless` / `or` alternatives (Demanding Dragon, Indulgent Tormentor, Tomb Blade, Unnatural Hunger), event-scoped pools (Witch-king of Angmar, Keldon Twilight), the trigger's type as pool (Nature's Wrath, World Queller, Feast of Worms, Sporogenic Infection), pick one of two chosen (Incriminate), secret simultaneous choice (Malik, Grim Manipulator), opponent picks from a graveyard (Visions of Dread).
- **PAR-328 · Modal variants.** `choose up to X` / `choose any number` / `the same mode more than once` / `choose 1 that hasn't been chosen this turn` / activated and chapter `choose 1 -` without a spell's modal header: Doomsday Confluence, Moment of Reckoning, Riku of Many Paths, Rankle Master of Pranks, The Ruinous Wrecking Crew, The Fantastic Four, Life of Toshiro Umezawa // Memory of Toshiro, Skinshifter, Triassic Egg.
- **PAR-329 · Random picks from a group.** `destroy 1 of them at random` after a chosen or per-opponent group (Capricious Efreet, Chaos Defiler, Haphazard Bombardment; `destroy{at_random}` exists), random graveyard returns with riders (Fossil Find, Reap the Past, Tomb Tyrant, Sinister Waltz), `chosen at random` as a pool for fight / control (Scab-Clan Giant, Witch Hunt), `choose 1 at random` modes (Cult of Skaro). Also blocked elsewhere: Kheru Lich Lord, Tariel Reckoner of Souls.
- **PAR-330 · Face-down piles and separation.** Promoted (second deferral: PAR-292 → PAR-298). `exile / separate ... in a face-down pile`, shuffle that pile, choose a pile, each player separates into N piles; `reveal_split_piles` / `separate_piles` exist: Whims of the Fates, Phyrexian Portal, Hostile Negotiations, Triumph of Saint Katherine, Ghastly Conscription, Jeskai Infiltrator. Also blocked elsewhere, still piles: Stand or Fall // Fight or Flight, Raging River, Camouflage, Intrude on the Mind, Mangara's Tome, Parallel Thoughts, Abstract Performance, The Celestial Toymaker.
- **PAR-331 · Bidding.** One turn-order bidding primitive (`each player may top the high bid`): Illicit Auction, Mages' Contest, Pain's Reward.
- **PAR-332 · Chosen-quality grants.** `protection from the card type / color of your choice` for a player or creature (Seht's Tiger, Pippin Guard of the Citadel), `hexproof from that color` (Mondo Gecko), `basic land type of your choice in addition` (Navigator's Compass), `creatures of the creature type of your choice attack` (Walking Desecration), cast-time targeted inline type choice (Aphetto Dredging, Selective Snare), `you may have ~ become the color or colors of your choice` (Shyft: the `becomes` row's `may` form reads `$chosen_colors` before any choice; fix the order first).
- **PAR-333 · Divided-damage amounts and counts.** Divided damage exists; open are `x plus 1` (Meteor Shower), `x target creatures and/or planeswalkers` (Meteor Swarm), `damage equal to its power` as the total (Orca, Siege Demon), an unattached Equipment's mana value (Captain America, First Avenger), the power-up activation (Iron Fist, Hero for Hire).
- **PAR-334 · Another player chooses.** `that player / that creature's controller may <act on> target X of their choice`, the chooser being the event player: Curse of Inertia, Death Match, Pandemonium, Ley Line.
- **PAR-301 · Cost modifiers and payments.** `P2 Kostenmodifikatoren und Zusatzkosten` 324 / 306 / 172; `P2 Optionale Zahlung` 99 / 98 / 15. PAR-284 residue: scaled payments: `sacrifice ~ unless you pay {1} for each <count>` (Extravagant Spirit, Megatherium, Phantasmal Sphere, Cyclone), `equip - pay 1 life for each card in your hand` (Hand of Vecna); reflexive `when you do` after an optional payment feeding a count (Invisible Woman). PAR-300 close: `<source> deals N damage to that player unless they put a -1/-1 counter on a creature they control`, with the head `whenever a player puts a <land type> onto the battlefield` (Thelon's Chant, Tourach's Chant). PAR-298 close (non-controller payer, part 2): Mind Whip, Umbilicus, Horn of Plenty, Emberwilde Djinn, Fraying Line, Pillar Tombs of Aku, Cheering Crowd, Web of Inertia, Gravestorm, Tidal Flats, Arcum's Whistle, Charismatic Conqueror, Miss Highwater, Overencumbered, Apathy (the payoff mixes controller and payer effects, a delayed draw, a non-mana cost, per-creature payments; `payer_may_pay` covers only lose / discard / draw / gain).
- **PAR-302 · As-enters and enters-with.** `P2 As-enters und Enters-with` 333 / 307 / 144. PAR-314 residue: "As ~ enters, <action>" (119 cards, 32 solo at v937, e.g. Urborg Lhurgoyf's "mill 3 cards for each time it was kicked", Heightened Awareness's "discard your hand") needs an as-enters action form that applies as a replacement (RULE 614.1c), never via the stack; amounts like `source_kicker_count` already bind. PAR-324 close: "if it was kicked, it enters with ..." riders (Dralnu's Pet, Duskwalker, Myriad Construct, Prison Barricade, Ravaging Riftwurm, Voidpouncer).
- **PAR-303 · Exile linkage.** `P2 Exil und Bezug auf exilierte Karten` 382 / 352 / 113. "Exile all [quality] cards from <hand/graveyard>" needs a new zone-exile effect (17 cards, e.g. Identity Crisis, Serum Powder, Hex Magic). PAR-285 close: Ashiok Nightmare Weaver, Bottled Cloister, Duplicity, Epochrasite, Evelyn the Covetous, Haunting Echoes, Ice Cauldron, Identity Crisis, Idol of Endurance, Ignorant Bliss, Leonardo da Vinci, Moonring Mirror, Power Pack, Saprazzan Bailiff, Semblance Anvil, The Animus ("becomes a copy of a card in exile"), Thought Distortion, Tinybones Bauble Burglar, Ultimate Nullification, Wizard's Spellbook, Worldfire, Wormfang Behemoth. PAR-324 close: Waste Management (kicked "exile target player's graveyard" must feed "for each creature card exiled this way").
- **PAR-304 · Attachment and control.** `P2 Anlegen` 190 / 176 / 111; `P2 Kontrolle und Tausch` 102 / 101 / 31. PAR-284 residue: Coveted Falcon: `for each 1 they gained control of this way` tally after the control-exchange clause. PAR-298 close: Captive Audience (`enters under the control of an opponent of your choice`), Kudzu (`attach ~ to a land of their choice`), Stardew Valley (`another player of your choice may gain control`).
- **PAR-305 · Combat.** `P2 Kampf` 200 / 190 / 100. PAR-298 close: `you choose how those creatures block` (Brutal Hordechief, Odric, Master Tactician); combat damage `divided as you choose among defending player and/or creatures` (Butcher Orgg).
- **PAR-306 · Life, draw and discard.** `P2 Leben` 189 / 179 / 78; `P2 Ziehen/Abwerfen` 149 / 146 / 56. PAR-284 residue: discard producers that feed a `this way` tally: `discard your hand` (Balin, Loremaster) and `discard any number of cards` (Rites of Refusal `{3} for each card discarded this way`). PAR-284 close: windowed `drawn this way` pool for a draw producer (Ancient Excavation, Read the Runes; 5 more wait on other clauses). PAR-298 close: random discard with riders and `choose X cards, discard the rest`: Rag Man (`discards a creature card at random`), Flay (`another at random unless they pay {1}`), Rush of Inspiration // Crackling Falls (`unless you pay {E}{E}`), Skull Rend (`those players each discard 2 at random`), Breakthrough, Decoy Gambit (`unless its controller has you draw`). Compound random reveal / discard, also blocked elsewhere: Wand of Ith, Friendly Fire, Planeswalker's Mischief, Wild Evocation, Skullknocker Ogre, Urgoros the Empty One (`if it's a <type> card, <effect>`, `if the player does / can't`).
- **PAR-307 · Mana and energy.** `P2 Mana und Energie` 232 / 210 / 70. PAR-284 residue: `add X mana of any 1 color / any combination of colors / {R} and/or {G}, where X is <count>` host (Klauth, Sanctum of Fruitful Harvest, Xenagos the Reveler, Plasm Capture delayed, Metamorphosis): the amount phrases parse, the `add_mana` any-colour host does not bind a where-X. PAR-298 close: `choose a player. that player adds <mana>` (Spectral Searchlight, Stadium Vendors, Victory Chimes): mana for another player's pool. PAR-298 close: Pyromancer's Goggles, Primal Amulet (copy row parses; the `when that mana is spent` head on a mana ability blocks).
- **PAR-308 · Stack interaction and text changes.** `P2 Stapel` 93 / 93 / 65; `P2 Textänderung` 14 / 13 / 10. PAR-284 residue: `counter all spells` producers that feed `for each spell (and ability) countered this way` (Glen Elendra's Answer, Swift Silence). PAR-285 close: Ayesha Tanaka, Frontline Medic, Louisoix's Sacrifice, Mindreaver, Nimble Obstructionist, Ouphe Vandals, The Peregrine Dynamo (counter target ability / spell variants). PAR-298 close: payer-then-copy riders (Chain of Acid, Chain of Silence, Malicious Affliction), `you may choose a new target for the copy` (Ancestral Communion), `choose new targets for any number of other spells and/or abilities` (Boltbender), random target reselection (Grip of Chaos), coin-flip counter-or-copy whose `that spell` is its own target (Odds // Ends). Also: Speedball (disguise `choose new targets for any number of other spells and/or abilities`), Chain Stasis, Chain of Plasma, String of Disappearances (payer-then-copy).
- **PAR-309 · Small families.** `P2 Opfern/Zerstören` 170 / 165 / 70; `P2 Zug und Phase` 56 / 56 / 31; `P2 Keyword-Aktionen` 45 / 43 / 18; `P2 Face-down/Transform` 34 / 32 / 14; `P2 Spielausgang und Sonderregeln` 59 / 59 / 13; `P2 Tappen/Enttappen` 51 / 48 / 11; `P2 Phasing` 11 / 11 / 4; `P2 Würfel und Münze` 21 / 17 / 4; `P2 Zähl- und Prozessanweisungen` 22 / 22 / 4; `P2 Bedingte Anweisungen` 28 / 28 / 3; `P2 Tabellen- und Variantenzeilen` 31 / 13 / 3. PAR-284 residue: dice / coin tallies: `roll a d20 for each player being attacked, ignore all but the highest` (Iron Mastiff), `take an extra turn for each coin that comes up heads` (Ral Zarek). PAR-284 close: Out of Time (phased-out-this-way pool; check the phasing event first), Reign of Terror (destroy-all-X-or-all-Y producer, then died this way). PAR-300 close: `put a +1/+1 counter on X or X gains <keyword list>` with a lasting keyword grant (Flowstone Sculpture, Nature's Blessing); granting quoted untap-lock and counter-removal abilities to the previous creature (Mindbender Spores, Glyph of Delusion).

## MEC — Game mechanic

- **MEC-144 · Sideboards as a feature for non-Commander formats.** Sideboard use (cards outside the game, RULE 400.11, 100.4) as a deliberate per-format feature; Commander games stay without one (RULE 903.5f). Scope (per-format rules, matches and sideboarding between games, UI) to be refined before starting. Base: `game/sideboard.py`, `Player.sideboard`. PAR-292 residue (cards from outside the game, Unsupported in Commander until then): the Wishes (Burning Wish, Cunning Wish, Glittering Wish, Golden Wish), Research // Development, Turtles Forever, Rock Star, The Trivia Mastermind. Companion setup belongs here as well (RULE 702.139), including designation outside the game, starting-deck validation, the one-time {3} special action, and Commander eligibility for companions.

## PLR — Player management

-No Tickets-

## VIS — Visuals

- **VIS-15 · Deck building tool.** Add a dedicated navigation section for creating and editing
  Commander decks with card search/filtering, commander selection, card quantities, live deck
  metrics, server-authoritative legality feedback and saved drafts/decks for analysis and play;
  scope and acceptance criteria: [project goal](../requirements/02_MVP_USECASES_REVISED.md#deck-building-tool).
- **VIS-8 · Keyboard shortcuts.** docs/05 PART 9 (Space/Enter/E for pass and yield already exist).
- **VIS-9 · Accessibility** — alt-text on cards, tab navigation,
  high-contrast mode. docs/05 PART 10.
- **VIS-10 · Responsive/mobile layout** — only checked at desktop width; at 375px the app header (`.app-header-right`) overflows the page and the sidebar must be collapsed by hand.

## DB — Database

> **Gotcha:** adding a field to `Card` changes the schema hash, and
> `CardDatabase` wipes the whole app cache on mismatch. Recover offline with
> `python scripts/import_bulk.py --reseed-only` (rebuilds ~34k rows from
> `RawCardStore`). A targeted per-field backfill is never the right answer —
> the wipe is all-or-nothing.

## ANA — Deck analysis

- **ANA-5 · Automatic missing-card discovery from saved decks.** After a permitted successful create/import
  or card-list-changing save (metadata-only edits reuse results), enqueue a durable, retryable, coalesced
  job that evaluates every distinct card with the authoritative coverage verdict (`api/saved_decks.py`
  parser version + catalogue signature). Persist deduplicated gap candidates by canonical card identity with
  versioned evidence in a server-data queue under `MTG_DATA_DIR`; keep UNMODELED, permanent Unsupported and
  unresolved card/cache/network errors apart; no source deck id, name, owner or count in the shared queue.
  Runtime stores gap evidence only; classification (singleton vs shared cluster) runs in a developer-side sync
  command that reuses `singleton-sweeper`/`find-fragments` admission rules and merges confirmed singletons
  into `singletons.md` idempotently. Re-evaluate on parser/catalogue/card-pool updates; jobs bind to deck
  version so stale results cannot overwrite newer ones. Show missing cards and status in the UI after saving.
  Build on the ANA-6 job runner (`services/job_runner.py`, in-memory; add a durable `JobStore` and handler registry). Works before PLR-9; under
  accounts it applies to player and admin saves alike. Tests: dedup, restart-survival, stale-job, no provenance
  leak via API/logs, idempotent Markdown sync.

## BUG — Bugs

- **BUG-96 · "Lander" counts as a land: `is_land` is a substring test.** RULE 205.2a: "land" is a card-type word,
  but `services/scryfall_client.py:257` sets `is_land="Land" in type_line`, and the back-face builders in
  `models/cards/card.py` (lines 445, 500) use `"land" in btl.lower()`. Lander Rizzi ("Legendary Artifact
  Creature — Lander Rogue") is a land in the cache, and so is any card or token whose subtype contains "land"
  (the Lander token is "Token Artifact — Lander"; 21 cards create one). `game/effects/life_sacrifice.py:1633`
  repeats the substring test on `type_line`. The cached blob stores `is_land`, so `Card.from_dict` (line 959)
  carries the wrong flag forward: derive it from the type-line words (the type part before the dash) on import
  and on load, fix the effect check, and test Lander Rizzi, a Lander token, a Land Creature and a back-face land.
  Found by ENG-72 M2 (its graveyard `nonland_permanent` frame reads `is_land`).

## REL — Release & deployment

- **REL-1 · Hash-pinned dependency lock.** `requirements.txt` has only `>=` bounds;
  during the release/deployment process, generate a hash-pinned lock that installs on every supported
  platform and the offline wheelhouse (`setup/wheels/`). Open: lock tool (`pip-compile --generate-hashes`
  per platform vs. `uv pip compile --universal`) and whether `setup/install.py` installs from it. Do not
  pin from a dev machine's `pip freeze` (platform-only packages such as `uvloop` would break Windows installs).

- **REL-2 · Docker image and Synology NAS deployment.** No container setup exists; the architecture doc
  lists "no Docker deployment" as a non-goal (`docs/concepts/04_SERVER_CLIENT_ARCHITECTURE.md`), to be
  revised. Scope: `Dockerfile` + `compose.yml` (x86_64; check arm64 wheels incl. SQLCipher), runnable in
  Synology Container Manager. Findings to resolve:
  - **LAN allowlist:** `network_gate.build_allowlist` admits only the container's interface subnets, so
    LAN clients are refused behind Docker bridge NAT. Options: `network_mode: host`, or set
    `MTG_ALLOWED_NETWORKS` to the home CIDR. `X-Forwarded-For` is never trusted for the LAN allowlist.
  - **Bind:** run `--lan --no-browser` (default bind is loopback only; `MTG_BIND_HOST`); only the
    frontend port (8765) is published, `start.py` stays PID 1.
  - **Volumes:** `MTG_DATA_DIR` and `MTG_CACHE_DIR` as volumes; the accounts key (`MTG_ACCOUNTS_DB_KEY_FILE`
    mode 600, or `MTG_ACCOUNTS_DB_KEY` as secret) in a separate mount **outside** the data dir and not in
    the image or the same backup as `accounts.db`.
  - **Config:** `config.json` is Git-ignored, so configure via `MTG_*` env vars (or mount a file and set
    `MTG_CONFIG_FILE`).
  - **Admin:** `/admin` is loopback-only; define how to administer (`docker exec` / `manage_accounts.py`,
    or `--online --behind-tls-proxy` with the loopback admin listener, PLR-19) and document it.
  - **External access:** DSM reverse proxy with `--online --behind-tls-proxy` and the trusted proxy CIDRs
    (`config.py`, near `X-Forwarded-Proto` handling).
  - Document in `docs/Reference/OPERATIONS.md` / `SERVER_GUIDE.md`; update the non-goal line.
