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

## ENG — Game engine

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
cards into a package at once. The full-cache scan of 2026-12-07 at PARSER_VERSION 1175 has 6,433 open cards
and 10,342 open sentences of 35,493 (27,714 covered, 1,346 permanently unsupported), each card assigned to
a package; the ticket counts below are `sentences / touched / only` from that scan, followed by how many of
the `only` cards are in the EDHREC top 5,000. Counts and the package scores are those of the latest
`offene-fragmente-*-vollpool-achsen.md` report. The rule has four parts:

1. **Assignment.** Every open card stays assigned to exactly one package (the quoted package name is the key
   in the assignment table). This is bookkeeping: it does not order the work. Packages parked in
   `DEFERRED.md` are listed by the scan as `GEPARKT …`; `NEVER_SUPPORTED` cards are not open.
2. **Priority follows the weighted rank.** A package is ranked by the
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

**Packages without a family ticket.** PAR-293 – PAR-299 closed under the earlier rule and left 1,019 open cards (115 in the EDHREC top 5,000) in 14 packages that no open ticket carries; the largest are `P2 P/T und Keyword-Vergabe` (240, 27 in the top 5,000), `P2 Ersatzeffekte (would/instead)` (177, 17), `P2 Friedhof (zurückbringen/reanimieren)` (134, 13), `P2 Schaden` (132, 11) and `P2 Spielsteine` (109, 15). They stay assigned in the scan and are listed per card under "Package residue awaiting routing" in [singletons.md](singletons.md). Opening family tickets for them is an owner decision; the top-2,000 cards among them are already PAR-336's.

- **PAR-336 · Open cards in the EDHREC top 2,000.** 127 cards at v1175 (3 in the top 500, 18 more in the
  top 1,000; `coverage_report.py` bucket table), e.g.:
  - Akroma's Will (protection from each color);
  - Urza's Incubator, Goblin Anarchomancer, Oketra's Monument, Jhoira's Familiar, Nightscape Familiar
    (cost reductions filtered by type, color or chosen type);
  - Silent Arbiter, Crawlspace (attack and block count limits, MEC-181);
  - Strionic Resonator (copy target triggered ability);
  - Torment of Hailfire, Imp's Mischief, Ghalta, Stampede Tyrant, Mirror Entity, Painful Quandary,
    Siren Stormtamer.

  Sizing: the bucket reports of `coverage_report.py`, `parser_probe.py rank` and `find_fragments.py --axes`. Cluster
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
- **PAR-301 · Cost modifiers and payments.** `P2 Kostenmodifikatoren und Zusatzkosten` 299 / 284 / 179 (top 5,000: 27); `P2 Optionale Zahlung` 85 / 84 / 16 (top 5,000: 0). PAR-284 residue: scaled payments: `sacrifice ~ unless you pay {1} for each <count>` (Extravagant Spirit, Megatherium, Phantasmal Sphere, Cyclone), `equip - pay 1 life for each card in your hand` (Hand of Vecna); reflexive `when you do` after an optional payment feeding a count (Invisible Woman). PAR-300 close: `<source> deals N damage to that player unless they put a -1/-1 counter on a creature they control`, with the head `whenever a player puts a <land type> onto the battlefield` (Thelon's Chant, Tourach's Chant). PAR-298 close (non-controller payer, part 2): Mind Whip, Umbilicus, Horn of Plenty, Emberwilde Djinn, Fraying Line, Pillar Tombs of Aku, Cheering Crowd, Web of Inertia, Gravestorm, Tidal Flats, Arcum's Whistle, Charismatic Conqueror, Miss Highwater, Overencumbered, Apathy (the payoff mixes controller and payer effects, a delayed draw, a non-mana cost, per-creature payments; `payer_may_pay` covers only lose / discard / draw / gain).
- **PAR-302 · As-enters and enters-with.** `P2 As-enters und Enters-with` 282 / 262 / 111 (top 5,000: 8). PAR-314 residue: "As ~ enters, <action>" (119 cards, 32 solo at v937, e.g. Urborg Lhurgoyf's "mill 3 cards for each time it was kicked", Heightened Awareness's "discard your hand") needs an as-enters action form that applies as a replacement (RULE 614.1c), never via the stack; amounts like `source_kicker_count` already bind. PAR-324 close: "if it was kicked, it enters with ..." riders (Dralnu's Pet, Duskwalker, Myriad Construct, Prison Barricade, Ravaging Riftwurm, Voidpouncer).
- **PAR-303 · Exile linkage.** `P2 Exil und Bezug auf exilierte Karten` 364 / 339 / 124 (top 5,000: 11). "Exile all [quality] cards from <hand/graveyard>" needs a new zone-exile effect (17 cards, e.g. Identity Crisis, Serum Powder, Hex Magic). PAR-285 close: Ashiok Nightmare Weaver, Bottled Cloister, Duplicity, Epochrasite, Evelyn the Covetous, Haunting Echoes, Ice Cauldron, Identity Crisis, Idol of Endurance, Ignorant Bliss, Leonardo da Vinci, Moonring Mirror, Power Pack, Saprazzan Bailiff, Semblance Anvil, The Animus ("becomes a copy of a card in exile"), Thought Distortion, Tinybones Bauble Burglar, Ultimate Nullification, Wizard's Spellbook, Worldfire, Wormfang Behemoth. PAR-324 close: Waste Management (kicked "exile target player's graveyard" must feed "for each creature card exiled this way").
- **PAR-304 · Attachment and control.** `P2 Anlegen` 178 / 166 / 113 (top 5,000: 8); `P2 Kontrolle und Tausch` 88 / 87 / 26 (top 5,000: 1). Package residue routed here: Mjölnir, Hammer of Thor (top 5,000). PAR-284 residue: Coveted Falcon: `for each 1 they gained control of this way` tally after the control-exchange clause. PAR-298 close: Captive Audience (`enters under the control of an opponent of your choice`), Kudzu (`attach ~ to a land of their choice`), Stardew Valley (`another player of your choice may gain control`).
- **PAR-305 · Combat.** `P2 Kampf` 185 / 175 / 97 (top 5,000: 4). PAR-298 close: `you choose how those creatures block` (Brutal Hordechief, Odric, Master Tactician); combat damage `divided as you choose among defending player and/or creatures` (Butcher Orgg).
- **PAR-306 · Life, draw and discard.** `P2 Leben` 153 / 144 / 66 (top 5,000: 4); `P2 Ziehen/Abwerfen` 120 / 118 / 42 (top 5,000: 7). PAR-284 residue: discard producers that feed a `this way` tally: `discard your hand` (Balin, Loremaster) and `discard any number of cards` (Rites of Refusal `{3} for each card discarded this way`). PAR-284 close: windowed `drawn this way` pool for a draw producer (Ancient Excavation, Read the Runes; 5 more wait on other clauses). PAR-298 close: random discard with riders and `choose X cards, discard the rest`: Rag Man (`discards a creature card at random`), Flay (`another at random unless they pay {1}`), Rush of Inspiration // Crackling Falls (`unless you pay {E}{E}`), Skull Rend (`those players each discard 2 at random`), Breakthrough, Decoy Gambit (`unless its controller has you draw`). Compound random reveal / discard, also blocked elsewhere: Wand of Ith, Friendly Fire, Planeswalker's Mischief, Wild Evocation, Skullknocker Ogre, Urgoros the Empty One (`if it's a <type> card, <effect>`, `if the player does / can't`).
- **PAR-307 · Mana and energy.** `P2 Mana und Energie` 253 / 232 / 96 (top 5,000: 20). PAR-284 residue: `add X mana of any 1 color / any combination of colors / {R} and/or {G}, where X is <count>` host (Klauth, Sanctum of Fruitful Harvest, Xenagos the Reveler, Plasm Capture delayed, Metamorphosis): the amount phrases parse, the `add_mana` any-colour host does not bind a where-X. PAR-298 close: `choose a player. that player adds <mana>` (Spectral Searchlight, Stadium Vendors, Victory Chimes): mana for another player's pool. PAR-298 close: Pyromancer's Goggles, Primal Amulet (copy row parses; the `when that mana is spent` head on a mana ability blocks).
- **PAR-308 · Stack interaction and text changes.** `P2 Stapel` 85 / 85 / 61 (top 5,000: 8); `P2 Textänderung` 14 / 13 / 10 (top 5,000: 0). PAR-284 residue: `counter all spells` producers that feed `for each spell (and ability) countered this way` (Glen Elendra's Answer, Swift Silence). PAR-285 close: Ayesha Tanaka, Frontline Medic, Louisoix's Sacrifice, Mindreaver, Nimble Obstructionist, Ouphe Vandals, The Peregrine Dynamo (counter target ability / spell variants). PAR-298 close: payer-then-copy riders (Chain of Acid, Chain of Silence, Malicious Affliction), `you may choose a new target for the copy` (Ancestral Communion), `choose new targets for any number of other spells and/or abilities` (Boltbender), random target reselection (Grip of Chaos), coin-flip counter-or-copy whose `that spell` is its own target (Odds // Ends). Also: Speedball (disguise `choose new targets for any number of other spells and/or abilities`), Chain Stasis, Chain of Plasma, String of Disappearances (payer-then-copy).
- **PAR-309 · Small families.** `P2 Opfern/Zerstören` 123 / 118 / 55 (top 5,000: 4); `P2 Zug und Phase` 36 / 36 / 23 (top 5,000: 2); `P2 Keyword-Aktionen` 52 / 50 / 26 (top 5,000: 5); `P2 Face-down/Transform` 33 / 31 / 16 (top 5,000: 1); `P2 Spielausgang und Sonderregeln` 55 / 55 / 15 (top 5,000: 2); `P2 Tappen/Enttappen` 45 / 42 / 11 (top 5,000: 0); `P2 Phasing` 9 / 9 / 4 (top 5,000: 0); `P2 Würfel und Münze` 21 / 17 / 4 (top 5,000: 0); `P2 Zähl- und Prozessanweisungen` 21 / 21 / 5 (top 5,000: 1); `P2 Bedingte Anweisungen` 27 / 27 / 3 (top 5,000: 0); `P2 Tabellen- und Variantenzeilen` 31 / 13 / 3 (top 5,000: 0). PAR-284 residue: dice / coin tallies: `roll a d20 for each player being attacked, ignore all but the highest` (Iron Mastiff), `take an extra turn for each coin that comes up heads` (Ral Zarek). PAR-284 close: Out of Time (phased-out-this-way pool; check the phasing event first), Reign of Terror (destroy-all-X-or-all-Y producer, then died this way). PAR-300 close: `put a +1/+1 counter on X or X gains <keyword list>` with a lasting keyword grant (Flowstone Sculpture, Nature's Blessing); granting quoted untap-lock and counter-removal abilities to the previous creature (Mindbender Spores, Glyph of Delusion).

## MEC — Game mechanic

- **MEC-144 · Sideboards as a feature for non-Commander formats.** Sideboard use (cards outside the game, RULE 400.11, 100.4) as a deliberate per-format feature; Commander games stay without one (RULE 903.5f). Scope (per-format rules, matches and sideboarding between games, UI) to be refined before starting. Base: `game/sideboard.py`, `Player.sideboard`. PAR-292 residue (cards from outside the game, Unsupported in Commander until then): the Wishes (Burning Wish, Cunning Wish, Glittering Wish, Golden Wish), Research // Development, Turtles Forever, Rock Star, The Trivia Mastermind. Companion setup belongs here as well (RULE 702.139), including designation outside the game, starting-deck validation, the one-time {3} special action, and Commander eligibility for companions.
- **MEC-181 · Attack and block restrictions the declaration check lacks (RULE 508.1c, 508.1d, 509.1b).** Per-combat count caps: Silent Arbiter 1174 ("No more than one creature can attack each combat. No more than one creature can block each combat."), Crawlspace 1407 ("No more than two creatures can attack you each combat."), The Eternal Wanderer 1802 ("No more than one creature can attack The Eternal Wanderer each combat."; her −4 is separate). Nothing counts attackers or blockers per combat: `max_attackers` / `attack_limit` are absent, `combat.max_blockers` caps blockers per attacker, and `cant_attack_alone` / "can't block alone" are the only whole-declaration restrictions. Seam: a restriction kind in `combat.py` beside `cant_attack_alone`, emitted by a static row, scoped globally, per defending player or per planeswalker (RULE 506.2, 508.1b); checked in `GameEngine.declare_attackers` next to `_enforce_attack_alone_restrictions` (counting attackers already declared, keyed by defender) and in the declare-blockers projection beside "can't block alone". Two defender restrictions share the seam: The Aetherspark ("As long as ~ is attached to a creature, ~ can't be attacked", a conditional static that `legal_defenders_for` must honour beside Jace, Multiverse Architect's `no_attack_planeswalker_subtypes_this_turn` bar) and Port Razer 1980 ("can't attack a player it has already attacked this turn", a per-creature memory of the players it attacked this turn, cleared at cleanup). Two per-creature defender bars share it too (RULE 508.1c): Alexios, Deimos of Kosmos 1305 ("can't attack its owner") and Assault Suit (equipped creature "can't attack you or planeswalkers you control"); their "can't be sacrificed" halves are MEC-183. Done when these cards parse or bind, `legal_actions` offers only legal declarations, an illegal one raises `ValueError`, and the planeswalker cap counts only attackers aimed at it.
- **MEC-182 · The attacking player chooses how creatures block (RULE 509.1, 509.1c).** Odric, Master Tactician 2502 ("... and the player chooses how creatures block"), Brutal Hordechief ("you choose how those creatures block"), Invasion Plans ("The attacking player chooses how each creature blocks each combat"). Blockers are declared by the defending player in `declare_blockers`; nothing lets another player pick each blocker's assignment while keeping RULE 509.1a-c legality. Seam: a declaration-chooser override on the blocking step (a static or turn-long effect naming the chooser), a choice that asks the attacking player per blocker for a legal block, and a bot/legal-actions projection so the defender is not asked. Done when the three cards bind, the chooser's block is validated like a normal declaration, and the defender sees the result.
- **MEC-183 · "Can't be sacrificed" (RULE 701.21a).** Alexios, Deimos of Kosmos 1305 (also "can't attack its owner", the MEC-181 declaration seam), Assault Suit (equipped creature; also "can't attack you or planeswalkers you control"), Garland, Royal Kidnapper (creatures you control but don't own), Hithlain Rope (itself), Zurgo, Thunder's Decree (Warrior tokens, during your end step). The `sacrifice_prohibition` static layer exists in `continuous.py`; the gaps are the parser rows and per-creature scoping (self, equipped, control-but-not-own, token subtype, turn gate) on that static, and the sacrifice cost/effect check consulting it. Done when these cards parse or bind and a sacrifice of a protected permanent is refused (cost unpayable, effect skips it). Alexios's "can't attack its owner" and Assault Suit's "can't attack you" are widened into MEC-181's declaration check.
- **MEC-184 · A lasting watch on a token the ability created (RULE 603.7, 607.2).** Ugin, the Ineffable 1100 (+1: "Exile the top card of your library face down and look at it. Create a 2/2 colorless Spirit creature token. When that token leaves the battlefield, put the exiled card into your hand.") and Mechtitan Core ("When that token leaves the battlefield, ..." over the exiled artifacts). Needed: a delayed trigger created at resolution whose watched object is a token made by the same instruction, whose body reads the cards linked to the same resolution (face-down exile, `track_exiled_with`). Seam: `create_delayed_trigger` with `watch: created_token` and the leaves-the-battlefield event, body `put_in_hand` / `return_from_exile` over the recorded group. Done when both cards bind and the body fires once, with the exiled card, after the token is gone.
- **MEC-185 · Pawprint-budget modal spells (RULE 700.2d, 700.2i).** Season of Gathering 1781, Season of Loss, Season of Weaving, Season of the Bold, Season of the Burrow, Hela's Arcanum ("Choose up to five {P} worth of modes. You may choose the same mode more than once."; each mode line carries a {P} cost of one to three). The parser has no pawprint-cost mode vocabulary and the modal chooser takes a count, not a budget. Seam: a `mode_budget` on the modal spec (sum of the chosen modes' {P} costs at most the budget, repeats allowed), the mode-choice step in `casting_mixin` / `continuations` summing costs, and the Confluence family's existing "same mode more than once" repeat path. Done when the six cards bind, an over-budget selection is refused, and each chosen mode resolves once per pick in the order printed (RULE 700.2a).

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

- **BUG-97 · Engine exceptions found by the smoke tier.** Found by ENG-74's full-pool run. Each crash reproduces
  every time with `python backend/scripts/smoke_modeled.py --names "<card>"` (no `--write`), on a standard board, PARSER_VERSION 1180.
  - **Variable target count `"x"` compared or sliced as a number.**
    - Curse of the Swine: just holding it makes `legal_actions` raise, and so `GameSession.view` for its holder.
      The cause is `targeting.all_requirements_satisfiable` (`len(options) >= count`, where count is `"x"`), called from `legal_actions_mixin._cast_action`.
      This breaks the board for any deck holding the card.
    - Pest Infestation: TypeError "slice indices must be integers" in `damage_draw._chosen_targets`, via `life_sacrifice.apply`.
  - **Graveyard card target treated as a player.** AttributeError `'GameObject' object has no attribute 'graveyard'`.
    - Feral Appetite: `exile_control._exile_graveyard`.
    - Mistveil Plains: `exile_control.py` around line 2792.
  - **Reflexive trigger built before its die roll.**
    - Ancient Brass Dragon: on combat damage, `trigger_division.has_divisions` walks the reflexive "When you do" inner specs.
      It builds `ReturnCreatureCardsWithTotalMVEffect` with the unsubstituted `$die` placeholder (`int("$die")`, `returns_graveyards.py`).
  - **Spend-only cast offered though the pool cannot pay it.** Imperiosaur ("only mana produced by basic lands") and
    Myr Superion ("only mana produced by creatures") are offered by `legal_actions`, then `cast_spell` refuses with
    "cannot cast now". The offer should be locked when the restricted mana is not available (RULE 106.6).
  - **Cast offered without a legal target set.** Rivals' Duel ("two target creatures that share no creature types") is
    offered on a board whose six creatures are all Bears. Its requirement carries `group_relation:
    no_shared_creature_type`, but `legal_actions` does not check that some pair satisfies the relation (RULE 601.2c).
    The smoke now picks only relation-satisfying pairs and reports `not_castable`, so it no longer surfaces this:
    test the offer directly.
  - Done when each card above smokes without `exception`, with a regression test per root cause.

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
