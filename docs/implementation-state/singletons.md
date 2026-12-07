# Singleton queue

**Queue re-audited against the parser and card registry on 2026-11-11: 143 rows remain (not counting the 50-row Star Trek section added 2026-11-10).** The 2026-11-02 audit at PARSER_VERSION 819 found 155 rows; completed cards are removed after runtime validation. Grouped rows and duplicate names remain historical queue entries, not a distinct-card coverage count.

Cards found, during backlog triage, to be genuinely one-of-a-kind: each
was checked with `parser_probe.py blocked` against a regex over its own
unclaimed clause and came back **SOLO on 1** with no plausible sibling
shape elsewhere in the ~35k-card cache — not merely "nobody's built it
yet," but "no other cached card would benefit from building it." That is
what earns a line here instead of a `PAR-*`/`MEC-*` ticket: this project's
own standing rule is that a ticket is for schedulable work with a real
cluster behind it, and a singleton doesn't have one — see the
`extend-parser` skill's "When to stop parsing and hand-author" and
[11_CARD_CATALOGUE_AUTHORING_GUIDE.md](../Reference/11_CARD_CATALOGUE_AUTHORING_GUIDE.md).

**This is a queue, not a ticket.** Entries stay UNMODELED until someone
runs them through `hand-author-card` (or, for the handful below that need
a wholly new interactive primitive first, through `game-engine`). Before
picking one up, re-run its `parser_probe.py blocked` check — the standing
warning applies here too: a later, unrelated batch can turn a singleton
into a two-card cluster (a shared primitive built for a different card
now reaches this one too), at which point it should be **promoted out**
into a real ticket instead of hand-authored alone. Delete a row once its
card is closed (hand-authored or, having gained a sibling, promoted) —
same "closing = deleting" discipline as `BACKLOG.md`.

### PAR-298 · isolated choice shapes (15 cards)

Left over when PAR-298 closed (PARSER_VERSION 1164): cards whose only open fragments are choice clauses no other card shares. Re-run the blocked check before authoring one.

| Card | Gap | Notes |
| --- | --- | --- |
| Amy Pond | choose a suspended card you own, remove that many time counters | combat-damage trigger |
| Barrin's Unmaking | `shares a color with the most common color among all permanents` | |
| Brago's Representative | `while voting, you get an additional vote` | vote primitive exists |
| Círdan the Shipwright | `each player secretly votes for a player`, draws per vote received | second deferral (PAR-284 → PAR-298): hand-author, do not route again |
| Erestor of the Council | `whenever players finish voting`, per-opponent agreement count | second deferral (PAR-284 → PAR-298): hand-author, do not route again |
| Chira, All In | deck-building / meta text | Commander-legal (mbc); consider DEFERRED.md |
| Day of the Moon | `choose a card name` per chapter, goad creatures with that name | Saga |
| End-Blaze Epiphany | exile N from the top by the dead creature's power, then choose one with a lasting rider | delayed trigger |
| Fortunate Few | each other player secretly chooses a nonland permanent | simultaneous secret choice |
| Goliath Hatchery | draw equal to a chosen creature's total toxic value | |
| Riftsweeper | `choose target face-up exiled card` | |
| Sundering Titan | choose a land of each basic land type, destroy them | |
| The Clone Saga | `choose a card name` chapter | Saga |
| Tolabow, Loch Rascal | commander color-identity text | Commander-legal (mbc); consider DEFERRED.md |
| Zevlor, Elturel Exile | next instant/sorcery targeting a single opponent: copy for each other opponent | |

### PAR-300 · isolated counter shapes (64 cards)

Left over when PAR-300 closed (PARSER_VERSION 1157): cards whose only open fragments were counter clauses that no other card shares. Re-run the blocked check before authoring one.

| Card | Gap | Notes |
| --- | --- | --- |
| Aether Vial | put a creature card from hand with mana value equal to this artifact's charge counters | {T} activation; popular card |
| Arwen, Mortal Queen | two counter kinds on both the target and the source in one instruction |  |
| Beta Ray Bill | first targeting each turn: counter on self and up to one target God |  |
| Bribe Taker | for each counter kind you control, a repeated optional kind choice |  |
| Celestial Regulator | chosen creature stays tapped only if you control a creature with a counter |  |
| Cheering Crowd | adds mana per counter after an optional step |  |
| Craig Boone, Novac Guard | reflexive damage by quest counters with a redirect option |  |
| Delif's Cube | delayed unblocked-attacker replacement that places a cube counter |  |
| Discordant Spirit | counters for each damage dealt to you this turn, opponents' turns only |  |
| Diseased Vermin | damage by infection counters to a previously damaged opponent |  |
| Dismantle | move a destroyed artifact's counter total onto your artifact as either kind |  |
| Drizzt Do'Urden | counters equal to the power difference of a dead creature |  |
| ED-E, Lonesome Eyebot | attack trigger comparing attacker count with quest counters |  |
| Energy Vortex | upkeep damage unless the chosen player pays {1} per vortex counter |  |
| Etched Slith | reflexive counter removal from another permanent or opponent |  |
| Experiment Kraj | has the activated abilities of each other creature with a +1/+1 counter |  |
| Faithbound Judge // Sinner's Judgment | back face: three judgment counters make the enchanted player lose |  |
| Gatewatch Beacon | move a loyalty counter onto an entering planeswalker |  |
| Giant Beaver | counter on a target creature that saddled it this turn |  |
| Haldir, Lórien Lieutenant | group pump per +1/+1 counter on the source |  |
| Infinite Authority | delayed counter if the blocked creature was destroyed this way |  |
| Invasion of Gobakhan // Lightshield Array | back face: counter on each creature that attacked this turn |  |
| Invasion of New Capenna // Holy Frazzle-Cannon | back face: counter on the attacker and each creature sharing a type |  |
| Jhoira, Ageless Innovator | counters then put an artifact with mana value up to that count |  |
| Kalain, Reclusive Painter | extra entry counters per Treasure mana spent |  |
| Lesser Werewolf | conditional shrink plus a -0/-1 counter on a blocking/blocked creature |  |
| Maelstrom Djinn | turned face up: time counters and gains vanishing |  |
| Magnetic Web | magnet-counter attack and block requirements | two clauses |
| Monk of the Open Hand | flurry-of-blows ability-word head on a second-spell trigger |  |
| Musician | grants a music-counter upkeep payment ability if absent |  |
| Mutated Cultist | cast trigger removing all counters from a permanent or opponent |  |
| Omarthis, Ghostfire Initiate | manifest as many cards as counters it had |  |
| Perrie, the Pulverizer | pump by the number of different counter kinds |  |
| Pious Kitsune | life per devotion counter if a named creature is present |  |
| Pip-Boy 3000 | perk mode line placing a counter on the equipped creature |  |
| Quest for the Nihil Stone | hellbent opponent upkeep with a quest-counter threshold |  |
| Reluctant Role Model | tapped at second main: choose a flying, lifelink or +1/+1 counter |  |
| Rimefeather Owl | permanents with ice counters are snow |  |
| Rise and Shine | counters on each artifact that became a creature this way |  |
| She-Hulk, Wallbreaker | counters on the blocked Hero per blocker |  |
| Sheltering Ancient | cumulative upkeep paid with a counter on an opponent's creature |  |
| Sigurd, Jarl of Ravensthorpe | boast: add a lore counter to a target Saga or remove one | untargeted form is built (`put_or_remove_counter`) |
| Slippery Bogbonder | move any number of counters from among your creatures |  |
| Sludge Monster | non-Horrors with slime counters lose abilities and become 2/2 |  |
| Sovereign Okinec Ahau | counters equal to power above base power, per creature |  |
| Stalwart Successor | first counter placement on each creature per turn |  |
| Strength of Will | granted damage trigger placing that many counters |  |
| Strixhaven Stadium | ten point counters: remove all and that player loses |  |
| Study the Classics | life by the +1/+1 counters on the previous creature |  |
| Talus Paladin | two independent optional instructions on an Ally entry |  |
| Tam, the Possibility | proliferate X times by planeswalker types |  |
| Temporal Distortion | remove all hourglass counters from that player's permanents | upkeep clause |
| That Which Was Taken | divinity counter on a permanent other than itself |  |
| The Triumph of Anax | chapter pump by lore counters |  |
| Toph, Hardheaded Teacher | additional counter when the spell is a Lesson |  |
| Torrent Sculptor // Flamethrower Sonata | counters equal to half a card's mana value, rounded up |  |
| Turtle Van | type-gated doubling of +1/+1 counters |  |
| Unbreakable Formation | addendum counters plus vigilance on the previous group |  |
| Valgavoth's Onslaught | manifest dread X times, then X counters on each |  |
| Veiled Ascension | face-down creatures enter with a flying counter |  |
| Vengeful Villagers | stun counter on the chosen creature after an optional step |  |
| Voodoo Doll | X defined by pin counters across both abilities |  |
| Willowdusk, Essence Seer | counters by the greater of life gained or lost |  |
| Yorvo, Lord of Garenbrig | second counter if the entering creature is bigger |  |

Not queued, outside Commander legality: Aetherflux Car, Autumn Willow and Baron Sengir, B-I-N-G-O, Goblin S.W.A.T. Team, Jumbo Imp, Moth Herb Elixir, Orcish Catapult, Phyrexian Seedling, Takesies // Backsies, Tenacious Pup, The Knight of Weeks, The Spike Cactus, Two by Four, Unclaimed Blessing.

### Commander Cube (36 cards)

Saved-deck audit on 2026-11-12. Newly found gaps are requested intake; recheck shared parser shapes before treating them as confirmed singletons.

| Card | Gap | Notes |
| --- | --- | --- |
| Anje Falkenrath | `whenever you discard a card, if it has madness, untap ~.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Barrowgoyf | `whenever ~ deals combat damage to a player, you may mill that many cards. if you do, you may put a creature card from among them into your hand.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Bow of Nylea | `{1}{g}, {t}: choose 1 —; • put a +1/+1 counter on target creature.; • ~ deals 2 damage to target creature with flying.; • you gain 3 life.; • put up to 4 target cards from your graveyard on the bottom of your library in any order.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Champions of Minas Tirith | `at the beginning of combat on each opponent's turn, if you're the monarch, that opponent may pay {x}, where x is the number of cards in their hand. if they don't, they can't attack you this combat.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Chaos Dragon | `at the beginning of combat on your turn, each player rolls a d20. if 1 or more opponents had the highest result, ~ can't attack those players or planeswalkers they control this combat.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Charming Prince | `when ~ enters, choose 1 —; • scry 2.; • you gain 3 life.; • exile another target creature you own. return it to the battlefield under your control at the beginning of the next end step.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Cone of Cold | `roll a d20.; 1 \| tap all creatures your opponents control; 10 \| tap all creatures your opponents control. those creatures don't untap during their controllers' next untap steps; 20 \| tap all creatures your opponents control. those creatures don't untap during their controllers' next untap steps. until your next turn, creatures your opponents control enter tapped` | Saved deck: Commander Cube. Shared-shape review pending. |
| Deadly Plot | `choose 1 —; • destroy target creature or planeswalker.; • return target zombie creature card from your graveyard to the battlefield tapped.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Grimgrin, Corpse-Born | `~ enters tapped and doesn't untap during your untap step.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Kaya's Guile | `choose 2 —; • each opponent sacrifices a creature of their choice.; • exile all opponents' graveyards.; • create a 1/1 white and black spirit creature token with flying.; • you gain 4 life.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Kura, the Boundless Sky | `when ~ dies, choose 1 —; • search your library for up to 3 land cards, reveal them, put them into your hand, then shuffle.; • create an x/x green spirit creature token, where x is the number of lands you control.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Lonis, Genetics Expert | `whenever 1 or more +1/+1 counters are put on ~, investigate that many times.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Master Biomancer | `each other creature you control enters with a number of additional +1/+1 counters on it equal to ~'s power and as a mutant in addition to its other types.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Pick Your Poison | `choose 1 —; • each opponent sacrifices an artifact of their choice.; • each opponent sacrifices an enchantment of their choice.; • each opponent sacrifices a creature with flying of their choice.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Reverse the Polarity | `choose 1 —; • counter all other spells.; • switch each creature's power and toughness until end of turn.; • creatures can't be blocked this turn.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Rise of the Witch-king | `each player sacrifices a creature of their choice. if you sacrificed a creature this way, you may return another permanent card from your graveyard to the battlefield.` |  |
| Season of Loss | `choose up to 5 {p} worth of modes. you may choose the same mode more than once.; {p} — each player sacrifices a creature of their choice.; {p}{p} — draw a card for each creature that died under your control this turn.; {p}{p}{p} — each opponent loses x life, where x is the number of creature cards in your graveyard.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Seasoned Dungeoneer | `whenever you attack, target attacking cleric, rogue, warrior, or wizard gains protection from creatures until end of turn. it explores.` |  |
| Seraphic Greatsword | `whenever equipped creature attacks the player with the most life or tied for most life, create a 4/4 white angel creature token with flying that's tapped and attacking that player.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Shadow in the Warp | `the first creature spell you cast each turn costs {2} less to cast.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Shadowgrange Archfiend | `when <name> enters, each opponent sacrifices a creature with the greatest power among creatures they control. you gain life equal to the greatest power among creatures sacrificed this way.` |  |
| Sheoldred // The True Scriptures | `when <name> enters, each opponent sacrifices a nontoken creature or planeswalker of their choice.` |  |
| Simic Manipulator | `<cost>, remove <n> or more +<n>/+<n> counters from <name>: gain control of target creature with power less than or equal to the number of +<n>/+<n> counters removed this way.` |  |
| Sorcerer Class | `creatures you control have "{t}: add {u} or {r}. spend this mana only to cast an instant or sorcery spell or to gain a class level."; whenever you cast an instant or sorcery spell, that spell deals damage to each opponent equal to the number of instant and sorcery spells you've cast this turn.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Spinerock Tyrant | `whenever you cast an instant or sorcery spell with a single target, you may copy it. if you do, those spells gain wither. you may choose new targets for the copy.` |  |
| Starfall Invocation | `destroy all creatures. if the gift was promised, return a creature card put into your graveyard this way to the battlefield under your control.` | Saved deck: Commander Cube. Shared-shape review pending. |
| The Eternal Wanderer | Compound gap — `+<n>: exile up to <n> target artifact or creature. return that card to the battlefield under its owner's control at the beginning of that player's next end step.`; `no more than <n> creature can attack <name> each combat.`; `−<n>: for each player, choose a creature that player controls. each player sacrifices all creatures they control not chosen this way.` |  |
| Thousand Moons Smithy // Barracks of the Thousand | `at the beginning of your first main phase, you may tap <n> untapped artifacts and/or creatures you control. if you do, transform <name>.` |  |
| Tivash, Gloom Summoner | `at the beginning of your end step, if you gained life this turn, you may pay x life, where x is the amount of life you gained this turn. if you do, create an x/x black demon creature token with flying.` |  |
| Tomb of Horrors Adventurer | `whenever you cast your second spell each turn, copy it. if you've completed a dungeon, copy that spell twice instead. you may choose new targets for the copies.` |  |
| Ugin, the Spirit Dragon | Compound gap — `−<n>: you gain <n> life, draw <n> cards, then put up to <n> permanent cards from your hand onto the battlefield.`; `−x: exile each permanent with mana value x or less that's <n> or more colors.` |  |
| Underdark Rift | `{5}, {t}, exile ~: roll a d10. put target artifact, creature, or planeswalker into its owner's library just beneath the top x cards of that library, where x is the result. activate only as a sorcery.` | Saved deck: Commander Cube. Shared-shape review pending. |
| Unexplained Absence | `for each player, exile up to <n> target nonland permanent that player controls. for each permanent exiled this way, its controller cloaks the top card of their library.` |  |
| Virtue of Strength // Garenbrig Growth | `if you tap a basic land for mana, it produces <n> times as much of that mana instead.` |  |
| Wildfire Devils | `when <name> enters and at the beginning of your upkeep, choose a player at random. that player exiles an instant or sorcery card from their graveyard. copy that card. you may cast the copy without paying its mana cost.` |  |


## Batch 7 — 2026-10-19 PAR-132 close-out (PARSER_VERSION 692)

Sized with `parser_probe.py blocked` at v691–692: each row's cards share a phrase but not a body, so none forms a cluster. Re-run the check before hand-authoring.

| Card | Gap | Notes |
| --- | --- | --- |
| Decoy Gambit; Mega Flare; Tolarian Contempt | `for each opponent, choose up to one target … that player controls` + chosen-set body | Per-round chosen-set referent; three different bodies. |
| Alpha Brawl, Deputy of Detention | prior-target group bodies | Three distinct shapes. |
| Windshaper Planetar; Portal Manipulator; Arni Metalbrow; Nick Fury, Spymaster; Shark Shredder, Killer Clone; Summoner's Grimoire; Noble Ox | `enters … attacking` / reselect the attacked player | Eight distinct bodies. |
| Nahiri's Lithoforming; Gluttonous Hellkite; Lonis, Cryptozoologist | `sacrifice x <noun>` count form + this-way tally | Builds on the `sacrificed_this_way` window. |
| Boneyard Desecrator; Thallid Omnivore; Explosive Singularity; Burn at the Stake | tallies over a sacrifice/tap paid as a cost | The `mark_event_log` window opens at resolution, after costs. |
| Warren Weirding; Reign of the Pit; Shadowgrange Archfiend; Ill-Timed Explosion; Reckless Handling | subtype condition / power or mana-value measured over the this-way pool | Reckless Handling also needs a search-clause body. |
| Parnesse, the Subtle Brush; Surrak, Elusive Hunter | `you or a permanent you control becomes the target` heads | Distinct bodies. |
| Nadu, Winged Wisdom | quoted grant of a becomes-the-target trigger | |
| Borborygmos and Fblthp; Miasma Demon; Neheb, Dreadhorde Champion | reflexive `when you discard one or more cards this way` | |
| Scarwood Bandits; Charisma | control `for as long as ~ remains on the battlefield` | Blocked on target filters, not the duration. |

## Batch 11 — 2026-10-29 status audit: flip cards, battles, Rooms and dungeons (PARSER_VERSION 809)

Explicitly queued from the open card-text coverage in `status.de.js` / `status.en.js`. Current cache data was read without modification; every actionable card below is UNMODELED and not AUTHORED. These are card-specific follow-ups, **not yet verified singletons**: no cache-wide sibling/cluster admission check was performed. Before implementation, recheck the current verdict and shared shapes; route shared work to an existing or new parser ticket. The existing Invasion of Tarkir row was moved here to avoid duplication. Counts cover this batch only, not the historical queue above.

### Quantity-threshold head residue (PAR-231 close, PARSER_VERSION 833)

| Card | Gap | Notes |
| --- | --- | --- |
| Deeproot Pilgrimage | `whenever 1 or more nontoken merfolk you control become tapped` | No batched tap event. |
| Fblthp, Impossibly Lost | `when 1 or more of your opponents are dealt combat damage during your turn` | Plus its win-on-empty-library and shuffle-into-library body. |
| Hezrou // Demonic Stench | `whenever 1 or more creatures you control become blocked` | Aggregate becomes-blocked across attackers; body names "each blocking creature". |
| Invisible Woman, Sue Storm | `whenever you put 1 or more +1/+1 counters on 1 or more other heroes you control` | Multi-recipient counter batch (the v832 head reads one recipient). |
| Ob Nixilis, Captive Kingpin | `whenever 1 or more opponents each lose exactly 1 life` | Exact-amount life-loss batch. |
| Party Dude | `whenever 1 or more of your opponents are attacked` | Defender-side attack head, any number of attacked opponents. |
| Seifer, Balamb Rival | `whenever a creature attacking 1 of your opponents becomes blocked by 2 or more creatures` | Attacker filter by defender plus the v831 `related_min`. |
| Sharae of Numbing Depths | `whenever you tap 1 or more untapped creatures your opponents control` (once each turn) | No tap-by-you event batch. |
| The Red Terror | `whenever a red source you control deals damage to 1 or more permanents and/or players` | Per-source damage batch with a color filter (the v833 batch is grouped by recipient). |
| Zone of Flame | `whenever 1 or more cards enter or leave enchanted zone` | Enchant-zone aura; check `DEFERRED.md` before work. |
| The War Doctor | `whenever 1 or more other permanents phase out and whenever 1 or more other cards are put into exile from anywhere` | Double head; phase-out batch missing, exile half exists (v833). |
| Hero of Bretagard; Ranar the Ever-Watchful | `whenever 1 or more cards are put into exile from your hand or a spell or ability you control exiles 1 or more permanents from the battlefield` | Shared pair, both blocked by other clauses as well; promote together once those land. |
| The Heron Moon | body: release counter, at 13 or more sacrifice it and cast a copy of Emrakul, the Promised End | Head parses (v833 exile batch). |
| Ketramose, the New Dawn | `~ can't attack or block unless there are 7 or more cards in exile` | Head parses (v833). |
| Breeches, Brazen Plunderer | body: `exile the top card of each of those opponents' libraries ...` | Head parses (v833 damage batch). |
| Screeching Scorchbeast | body: `you may create that many ... do this only once each turn` | Head and `nonland_count` exist (v832). |
| Sand Scout | body: the `red, green, and white` token | Head parses (v832). |
| Flummoxed Cyclops | body: `can't block this combat` | Head parses (v831). |

### Filter-slot residue (PAR-281 close, PARSER_VERSION 917)

Both rows were checked against the shared `stack_source_filter` (`targeting.stack_source_matches`) and do not fit it without new engine state; each is solo on 1 in the cache.

| Card | Gap | Notes |
| --- | --- | --- |
| The Peregrine Dynamo | `{1}, {t}: copy target activated or triggered ability you control from another legendary source that's not a commander.` | `stack_source_filter` knows only `card_types`/`colorless`. Needs "another" (compare with the copying ability's own source: `stack_source_matches` is never handed it), a `legendary` supertype key and an `is_commander` key. Small hand-authored `copy_target_ability` with its own filter, or extend the three keys when a second card appears. |
| Ayesha Tanaka | `{t}: counter target activated ability from an artifact source unless that ability's controller pays {w}.` | The source filter ("from an artifact source") is already carried (Rust); the open part is the "unless that ability's controller pays {W}" rider, which `counter_ability` has no param for (the spell-side `counter` has `unless_pays`). Hand-author with `counter_ability` + unless-pay, or add the param on a second card. |

### Defending-player residue (PAR-315 close, PARSER_VERSION 936)

Each needs its own primitive beyond the PAR-313/315 defending-player referent (`attack_scope.defending_player_id`, `core._combat_defending_player`, player scope `defending_player`).

| Card | Gap | Notes |
| --- | --- | --- |
| Coral Fighters | look at the top card of defending player's library; you may put it on the bottom | peek-and-bottom on another player's library |
| Bone Dancer | put the top creature card of defending player's graveyard onto the battlefield under your control; ~ assigns no combat damage | reanimate from another graveyard, top creature card |
| Radha's Firebrand | target creature defending player controls with power less than ~'s power can't block | dynamic power comparison in a target filter |
| Yare | target creature defending player controls ... can block additional creatures | block-count change |
| Blaze of Glory | target creature defending player controls can block any number of creatures; blocks each attacking creature if able | block-count plus forced block of all |
| False Orders | remove target creature defending player controls from combat; creatures it was blocking that had become blocked by only that creature become unblocked; you may have it block an attacking creature | remove from combat plus reassigned block |
| Cyclops Gladiator | ~ deals damage equal to its power to target creature defending player controls and that creature deals damage equal to its power to ~ | mutual fight-like damage outside fight |
| Purifying Dragon | rider "if that creature is a Zombie" on damage to a creature defending player controls | per-target subtype rider |
| Sensational Spider-Man | stun counters on a creature defending player controls | stun counter placement on a defender's creature |
| Silumgar, the Drifting Death | creatures defending player controls get -1/-1 until end of turn | mass P/T on a defender-scoped group |
| Storm the Citadel, Icingdeath, Frost Tyrant | grant a combat trigger naming defending player from an unrelated head | not examined beyond the probe line |
| Kazuul, Tyrant of the Cliffs | "unless that creature's controller pays {3}" on a creature attacking you | defender-relative tax |
| Erithizon, Cunning Giant, Midnight Crusader Shuttle, Trepanation Blade | one odd defending-player clause each | see `parser_probe blocked 'defending player'` |

### Pay-or-sacrifice residue (PAR-316 close, PARSER_VERSION 938)

| Card | Gap | Notes |
| --- | --- | --- |
| Stromgald Spy | defending player plays with their hand revealed for as long as ~ remains on the battlefield | no duration-bound hand-reveal primitive |
| Pygmy Hippo | drain the defending player's mana abilities and add the mana later as a delayed effect | one-off mana redirection |
| Dark Deal | each player discards their hand, then draws that many cards minus one | the PAR-316 wheel (`then_draw_hand_size`) has no offset |

### Defending-player chooser residue (PAR-317 close, PARSER_VERSION 939)

| Card | Gap | Notes |
| --- | --- | --- |
| The Seventh Doctor | defending player guesses a mana value; cast the card free if wrong | guess primitive plus free cast |
| Celestine Cave Witch | curse the defending player | no curse-a-player primitive |
| Witch-king of Angmar | each opponent who was dealt combat damage by it sacrifices a creature that dealt combat damage to you; the Ring tempts you | damage-history filter on the edict |
| Drana, the Last Bloodchief | defending player chooses a nonlegendary creature card in your graveyard; return it with a +1/+1 counter | opponent chooses from the controller's graveyard |
| Labyrinth Raptor | a creature defending player controls that's blocking it | blocker-relative selection |

### Defending-player count residue (PAR-318 close, PARSER_VERSION 940)

| Card | Gap | Notes |
| --- | --- | --- |
| Snowblind | enchanted creature gets -X/-Y, X = snow lands its controller (or defending player, while attacking) controls, Y = min(X, toughness - 1) | one-off clamp and role-dependent count |
| Awesome Presence | enchanted creature can't be blocked unless the blocker's controller pays {N} for each | `block_tax` is per blocker globally, not per attacker |
| Robber of the Rich | cast an exiled card during any turn you attacked with a Rogue | turn-history-gated cast-from-exile permission |
| Bursting Beebles | can't be blocked as long as defending player controls a permanent that shares an artist with it | `Card` carries no `artist` (printing metadata, not a rules characteristic) |
| Must Be Knights | counts "Enchanting Tale" cards (set code WOT) | many WOT printings share names with WOE originals; the oracle cache cannot tell them apart |

### Modal wrapper residue (PAR-310 close, PARSER_VERSION 941)

| Card | Gap | Notes |
| --- | --- | --- |
| Immard, the Stormcleaver | put a charge counter on it or remove one from it; "when you remove a counter this way, choose one —" | put-or-remove counter choice plus a reflexive trigger keyed on which was chosen |

### Normalization residue (PAR-311 close, PARSER_VERSION 943)

The names now fold correctly; what still blocks each card is a different clause.

| Card | Open clause |
| --- | --- |
| Destroy the Evidence | its controller reveals cards until a land |
| Fear Fire Foes! | damage can't be prevented this turn |
| Call Damage Control, Fruitcake Elemental, Fetching Garden, B.F.M., Water Gun Balloon Game, Segovian Sword, Yet Another Night in Vegas, "Ach! Hans, Run!" | one-off or Un-set text the scan grouped under normalization |

### Amount residue (PAR-284 milestone 16, PARSER_VERSION 961)

One-off amount phrases from the v961 `P1-B Mengen` scan, each checked with `parser_probe.py blocked`; four are 2-card pairs below the ticket threshold (Springjack Shepherd / Phosphorescent Feast, Baleful Stare / Withering Gaze, Kaima / Havoc Eater, In the Eye of Chaos / Invoke Prejudice).

| Card | Gap | Notes |
| --- | --- | --- |
| Balduvian Fallen | `whenever ~'s cumulative upkeep is paid, it gets +1/+0 until end of turn for each {b} or {r} spent this way.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Doran, Besieged by Time | `whenever a creature you control attacks or blocks, it gets +x/+x until end of turn, where x is the difference between its power and toughness.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. Also blocked: its cost-reduction static. |
| Dovescape | `that player creates x 1/1 white and blue bird creature tokens with flying, where x is the spell's mana value.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. Also blocked: third-person subject guard. |
| One with the Kami | `whenever enchanted creature or another modified creature you control dies, create x 1/1 colorless spirit creature tokens, where x is that creature's power.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. Also blocked: union head `enchanted creature or another modified creature`. |
| Heart of Bogardan | `when a player doesn't pay ~'s cumulative upkeep, ~ deals x damage to target player or planeswalker and each creature that player or that planeswalker's controller controls, where x is twice the number of age counters on ~ minus 2.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Immortal Coil | `exile a card from your graveyard for each 1 damage prevented this way.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Havoc Eater | `put x +1/+1 counters on ~, where x is the total power of creatures goaded this way.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Kaima, the Fractured Calm | `put a +1/+1 counter on ~ for each creature goaded this way.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| The Master of Lake-town | `when ~ dies, draw a card for each graveyard with 7 or more cards in it.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card and its named sibling. Sibling: Master's Councillors (same count phrase, P2 Friedhof), 2 cards. |
| Springjack Shepherd | `when ~ enters, create a 0/1 white goat creature token for each white mana symbol in the mana costs of permanents you control.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Phosphorescent Feast | `you gain 2 life for each green mana symbol in those cards' mana costs.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Baleful Stare | `you draw a card for each mountain and red card in it.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Withering Gaze | `you draw a card for each forest and green card in it.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Power Surge | `at the beginning of each player's upkeep, ~ deals x damage to that player, where x is the number of untapped lands they controlled at the beginning of this turn.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Slime Against Humanity | `put x +1/+1 counters on it, where x is 2 plus the total number of cards you own in exile and in your graveyard that are oozes or are named ~.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Staff of Eden, Vault's Key | `{t}: draw a card for each permanent you control but don't own.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. Also blocked: graveyard-to-battlefield ETB. |
| Stinging Study | `you draw x cards and you lose x life, where x is the mana value of a commander you own on the battlefield or in the command zone.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| Strength of the Tajuru | `choose target creature, then choose another target creature for each time this spell was kicked.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card and its named sibling. Sibling: Comet Storm (same multi-target-per-kick phrase), 2 cards. |
| The Celestial Toymaker | `at the beginning of each end step, each opponent loses 2 life for each spell or ability that caused 1 or more players to guess or to group cards or permanents into a pile this turn.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. Also blocked: pile-split attack trigger. |
| Volo, Itinerant Scholar | `{2}, {t}: draw a card for each creature type noted for target permanent you control named ~'s journal.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. Also blocked: the journal token's noting trigger. |
| Zenith Flare | `~ deals x damage to any target and you gain x life, where x is the number of cards with a cycling ability in your graveyard.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. |
| In the Eye of Chaos | `whenever a player casts an instant spell, counter it unless that player pays {x}, where x is its mana value.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. Pair with Invoke Prejudice (same unless-pays-its-mana-value counter). |
| Invoke Prejudice | `whenever an opponent casts a creature spell that doesn't share a color with a creature you control, counter that spell unless that player pays {x}, where x is its mana value.` | PAR-284 closure (v961): `parser_probe.py blocked` on this clause lists only this card. Pair with In the Eye of Chaos. |

### Amount residue (PAR-284 close, PARSER_VERSION 968)

Cards still open when PAR-284 closed, each re-checked against the pool; no sibling shares the missing primitive. Pairs worth taking together: Blazing Effigy / Impact Resonance, Auntie Ant / Mutated Cultist, Song of Blood / The Eagles Are Coming!.

| Card | Gap | Notes |
| --- | --- | --- |
| Sudden Salvation | `choose up to 3 target permanent cards in graveyards that were put there from the battlefield this turn. ... you draw a card for each opponent who controls 1 or more of those permanents.` | PAR-284 close (v968): the target filter (graveyard arrival from the battlefield this turn) and a count over the chosen set's controllers (referent set) are both missing. |
| Pact of the Serpent | `choose a creature type. target player draws x cards and loses x life, where x is the number of creatures they control of the chosen type.` | PAR-284 close (v968): the chosen-type tail after `they control` is not in `_RELATIVE_PLAYER_COUNT_RE`, and a "choose a creature type" producer is not a `choose_targets` referent. 19 cards print `of the chosen type`, so check the chosen-type count family before hand-authoring. |
| Vren, the Relentless | `create x 1/1 black Rat tokens with "~ gets +1/+1 for each other Rat you control", where x is the number of creatures that were exiled under your opponents' control this turn.` | PAR-284 close (v968): no history verb for exile with a controller scope (LEAVES_BATTLEFIELD to exile), plus the token's quoted anthem. |
| Reap | `return up to x target cards from your graveyard to your hand, where x is the number of black permanents target opponent controls as you cast this spell.` | PAR-284 close (v968): the count reads another target of the same cast; `targeting.resolved_count` needs the earlier picks passed in and a two-step announcement in the cast UI / legal actions. |
| Blazing Effigy | `when ~ dies, it deals x damage to target creature, where x is 3 plus the amount of damage dealt to ~ this turn by other sources named ~.` | PAR-284 close (v968): a named-source qualifier on the `DAMAGE` tally (`history_phrase.parse_damage_taken_count` groups sources by card type only). Pair with Impact Resonance. |
| Impact Resonance | `~ deals x damage divided as you choose among any number of target creatures, where x is the greatest amount of damage dealt by a source to a permanent or player this turn.` | PAR-284 close (v968): a max over per-source sums of `DAMAGE` events (an aggregate variant of `event_count`), plus an announce-time divided total (M22 machinery). Pair with Blazing Effigy. |
| Anowon, the Ruin Thief | `whenever 1 or more rogues you control deal combat damage to a player, that player mills a card for each 1 damage dealt to them. if the player mills at least 1 creature card this way, you draw a card.` | PAR-284 close (v968): the per-event damage payload under a group batch trigger, then a milled-type condition. |
| Auntie Ant, Ant Auntie | `for each creature you control, you may remove a counter from it. create a 1/1 green Insect token for each counter removed this way.` | PAR-284 close (v968): effect-side counter removal tally (`counters_removed_this_way`) in a per-creature loop; also `when ~ enters, multiblight 4`. Pair with Mutated Cultist. |
| Mutated Cultist | `when you cast this spell, remove all counters from up to 1 target permanent or opponent. the next spell you cast this turn costs {1} less to cast for each counter removed this way.` | PAR-284 close (v968): the same effect-side removal tally, plus a "next spell" cost reduction that carries it. Pair with Auntie Ant. |
| Emergent Sequence | `search your library for a basic land card, put it onto the battlefield tapped, then shuffle. that land becomes a 0/0 green and blue Fractal creature that's still a land. put a +1/+1 counter on it for each land you had enter the battlefield under your control this turn.` | PAR-284 close (v968): the count is a plain `history_phrase` row; the open part is the animation with no duration (`becomes a 0/0 ... that's still a land`). |
| Niko Aris | `+1: up to 1 target creature you control can't be blocked this turn. whenever that creature deals damage this turn, return it to its owner's hand.` and `-1: ~ deals 2 damage to target tapped creature for each card you've drawn this turn.` | PAR-284 close (v968): shard tokens, an effect-created trigger on the chosen creature and the tapped-creature damage per card drawn are all open; the draw count itself is a `history_phrase` row. |
| Razorfield Ripper | `whenever ~ or equipped creature attacks, you get {e}, then it gets +x/+x until end of turn, where x is the amount of {e} you have.` | PAR-284 close (v968): the amount parses (`energy_counters_you_have`); the pronoun host of the `~ or equipped creature` head is unresolved. |
| Sword of War and Peace | `whenever equipped creature deals combat damage to a player, ~ deals damage to that player equal to the number of cards in their hand and you gain 1 life for each card in your hand.` | PAR-284 close (v968): the amount parses with `of: event_player` but `event_player_events` carries only STEP_BEGIN, so the gate refuses. The v968 `damaged_player` + `["DAMAGE"]` marker (Hoard Hauler) is the model, but the body's recipient selector must be checked first. |
| Song of Blood | `mill 4 cards. whenever a creature attacks this turn, it gets +1/+0 until end of turn for each creature card put into your graveyard this way.` | PAR-284 close (v968): the payoff sits in an effect-created trigger, so the milled tally must be frozen into it when the spell resolves. Pair with The Eagles Are Coming!. |
| The Eagles Are Coming! | `... return each chosen creature to your hand. at the beginning of the next upkeep, create a 4/4 white Bird Soldier token with flying for each creature returned to your hand this way.` | PAR-284 close (v968): the same frozen `returned this way` tally inside a delayed trigger, plus `if kicked, instead choose any number of target creatures you own`. Pair with Song of Blood. |
| Lukka, Bound to Ruin | `-4: ~ deals x damage divided as you choose among any number of target creatures and/or planeswalkers, where x is the greatest power among creatures you control as you activate this ability.` | PAR-284 close (v968): needs the M22 announce-time total for an activated (loyalty) ability; the `+1: add {R}{G}. Spend this mana only to cast creature spells or activate abilities of creatures` line is a second blocker. |
| Chong and Lily, Nomads | `whenever 1 or more Bards you control attack, choose 1 - put a lore counter on each of any number of target Sagas you control; creatures you control get +1/+0 until end of turn for each lore counter among Sagas you control.` | PAR-284 close (v968): the amount parses; the Bard batch attack head, `any number of target Sagas` counter placement and the modal header are open. |
| Rose Tyler | `whenever ~ attacks, put a time counter on it for each suspended card you own and each other permanent you control with a time counter on it.` | PAR-284 close (v968): the engine has no suspend state to count (RULE 702.62; `grep suspend` finds unrelated suspends). 84 cached cards print Suspend / `suspended`, 29 are UNMODELED, so a Suspend mechanic ticket may be worth opening on its own merits. |
| Hurska Sweet-Tooth | `whenever hurska attacks, create a food token.` | PAR-284 close (v968): the normalizer does not fold the legendary's given name `Hurska` (no comma, no "the") to `~`; the amount (`the amount of life you gained`) already parses. |
| Monstrous Onslaught | hand-authored entry measures the damage total at resolution | PAR-284 close (v968): the parser now yields the announce-time total (M22, `announced_amount`) for the same text. Retire the hand entry and re-run its tests. |
| Phyrexian Unlife | `as long as you have 0 or less life, all damage is dealt to you as though its source had infect.` | The `you don't lose the game for having 0 or less life` line parses since v968 (`cant_lose_game`, `reason: life`); the infect-conditional damage line is open. |
| Soul Echo | `... target opponent may choose that for each 1 damage that would be dealt to you until your next upkeep, you remove an echo counter from this enchantment instead.` | The life exemption parses since v968; the enters-with-X-counters / sacrifice-if-none / opponent-chosen damage replacement is open. |
| Pact Weapon | `whenever equipped creature attacks, draw a card and reveal it. the creature gets +x/+x until end of turn and you lose x life, where x is that card's mana value.` | The gated life exemption (`as long as ~ is attached to a creature`) parses since v968; the reveal-then-pump trigger and `Equip - discard a card` are open. |
| Marina Vendrell's Grimoire | `you have no maximum hand size and don't lose the game for having 0 or less life.` then `whenever you lose life, discard that many cards. then if you have no cards in hand, you lose the game.` | The combined sentence is not split by the new row (only the bare sentence is read); the discard-that-many trigger is open. |
| Gerrard and Hanna | `whenever ~ attacks, you gain 1 life for each card in target opponent's hand. then, choose 1 —` | PAR-284 close (v968, from PAR-310): the hand-count amount parses elsewhere; the lead effect before a chosen mode (`modes["lead_effects"]` prepended in `_resume_trigger_mode`) is missing. |

### Object-filter residue (PAR-285 close, PARSER_VERSION 986)

Re-checked with `parser_probe.py blocked` during the PAR-285 closure scan; paired rows share a shape but stay under 3 cards.

| Card | Gap | Notes |
| --- | --- | --- |
| Abyssal Harvester | `{t}: exile target creature card from a graveyard that was put there this turn` | Per-turn graveyard-arrival record on the pick, then a nightmare-token copy rider. |
| Arcbound Overseer | `put a +1/+1 counter on each creature you control with modular` | Keyword-quality mass group; modular is not in the group-filter keyword set. |
| Biomantic Mastery | `draw a card for each creature target player controls, then draw a card for each creature another target player controls` | Two player targets, per-target creature count. |
| Bioshift; Simic Guildmage | `move ... +1/+1 counter(s) from target creature onto another target creature with the same controller` | Cross-target "same controller" constraint on a counter move. |
| Culling Scales; Topple | `destroy / exile target ... permanent / creature with the lowest mana value / the greatest power among creatures on the battlefield` | Superlative target filter (no live-extremum target kind). |
| Desecrate Reality; Sylvan Primordial | `for each opponent, exile up to 1 / destroy target <qualified> permanent that player controls` | Per-opponent round plus a parity (even mana value) or noncreature quality; Desecrate Reality also has an odd-mana-value graveyard return. |
| Display of Dominance | `destroy target blue or black noncreature permanent` | Colour union combined with a noncreature negation on a permanent target; second mode is a can't-be-targeted-by-colour restriction. |
| Eaten by Spiders | `destroy target creature with flying and all equipment attached to that creature` | Attached-Equipment rider on a keyword-quality target. |
| Ent-Draught Basin | `{x}, {t}: put a +1/+1 counter on target creature with power x` | Target stat equal to the announced X (the stat-bound slot has bounds, not equality to X). |
| Everythingamajig; Urza's Hot Tub | `search your library for a card that shares a complete word in its name with the discarded card` | Word-in-name referent for a library search criterion. |
| Gallia, Tragic Host; Winter Soldier, Icy Assassin | `return this card from your graveyard to the battlefield [tapped] with a +1/+1 / finality counter on her / him` | Self-return from graveyard with an entry counter; Gallia's cost exiles another creature card from the graveyard, Winter Soldier also attaches an Equipment. |
| Iron Man, Armored Avenger; Tori D'Avenant, Fury Rider | `other attacking modified creatures gain flying` / `other red attacking creatures you control gain trample` | "other" + attacking + quality group subject for a keyword grant (the v984 slot covers "attacking <quality> creatures you control", not "other"). |
| Krovikan Horror | `if this card is in your graveyard with a creature card directly above it` | Graveyard-order intervening-if. |
| Lulu, Loyal Hollyphant | `if a permanent you controlled left the battlefield this turn, put a +1/+1 counter on each tapped creature you control, then untap them` | Leave-battlefield-this-turn record plus tapped-group counter-then-untap. |
| Merfolk Assassin | `{t}: destroy target creature with islandwalk` | Landwalk keyword quality on a target. |
| Rampaging Yao Guai | `destroy any number of target artifacts and/or enchantments with total mana value x or less` | Aggregate mana-value bound across a target set. |
| Ravager Wurm | `destroy target land with an activated ability that isn't a mana ability` | Ability-quality filter; the ETB is also a choose-one with a fight mode. |
| Scavenger's Talent | `you may sacrifice 3 other nonland permanents. if you do, return a creature card from your graveyard to the battlefield with a finality counter on it` | Counted qualified sacrifice as a reflexive "if you do" antecedent plus a finality-counter reanimation. |
| Shadows' Verdict | `exile all creatures and planeswalkers with mana value 3 or less from the battlefield and all creature and planeswalker cards with mana value 3 or less from all graveyards` | Two-zone mass exile with a shared mana-value bound. |
| Sorin, Lord of Innistrad | `-6: destroy up to 3 target creatures and/or other planeswalkers` | Mixed creature / other-planeswalker multi-target plus a return-each-put-this-way rider. |
| Spelltwine | `exile target instant or sorcery card from your graveyard and target instant or sorcery card from an opponent's graveyard` | Two graveyard picks of different scope, then copy and free cast. |
| Thraben Exorcism | `exile target spirit, creature with disturb, or enchantment` | Three-way union mixing a subtype, a keyword quality and a type. |
| Trick Shot | `6 damage to target creature and 2 damage to up to 1 other target creature token` | Second target qualified as a token with "other". |
| Ugin, the Spirit Dragon | `-x: exile each permanent with mana value x or less that's 1 or more colors` | Mass group with an X mana-value bound plus a "1 or more colors" quality. |
| Whip Vine | `{t}: tap target creature with flying blocked by ~` | Blocked-by-source quality; the lock-while-tapped rider is a separate duration. |
| Éowyn, Fearless Knight | `exile target creature an opponent controls with greater power` | Target power compared with the source's power (the stat-bound slot has a numeric bound or a measured count, not the source stat); the pump rider reads the exiled creature's colours. |
| Dire Downdraft | `this spell costs {1} less to cast if it targets an attacking or tapped creature` | Cost reduction conditioned on the chosen target's state. |
| Ivorytusk Fortress | `untap each creature you control with a +1/+1 counter on it during each other player's untap step` | Extra untap in the other players' untap steps over a counter-quality group. |
| Primevals' Glorious Rebirth | `return all legendary permanent cards from your graveyard to the battlefield` | Mass graveyard return with a supertype-plus-"permanent card" filter. |
| Sol, Advocate Eternal | `legendary partner` (+ `support 4 and investigate 4 times` after attacking or blocking with its partner) | Partner variant without a name list; the paired attack/block head is separate. |
| Spy Eye | `you may draw a card from that player's library` | Draw from another player's library. |
| Stiltzkin, Moogle Merchant | `target opponent gains control of another target permanent you control. if they do, you draw a card` | Give-control-of-your-own-permanent with an if-they-do rider. |
| The Book of Vile Darkness | `exile ~ and artifacts you control named eye of vecna and hand of vecna: create vecna ... with all triggered abilities of the exiled cards` | Named-artifact cost plus a token inheriting the exiled cards' abilities. |
| Wing Puncture | `target creature you control deals damage equal to its power to target creature with flying` | One-sided bite with a keyword-quality second target. |
| Wing Storm | `deals damage to each player equal to twice the number of creatures that player controls with flying` | Per-player doubled count of a keyword-quality group. |
| Apocalypse Chime | `destroy all nontoken permanents with a name originally printed in the homelands expansion` | Printed-set filter; no other card filters by original expansion. |
| Primal Empathy | `draw a card if you control a creature with the greatest power among creatures on the battlefield` | Superlative-power condition at upkeep (sibling shape of the Culling Scales / Topple target row). |
| Fluttershy | `put a +1/+1 counter on each creature with a tail target player controls` / `stare down` | Joke qualities on a Secret Lair card (not set_type funny, so not auto-parked); likely park rather than author. |

### Trigger- and cost-head residue (PAR-286 close, PARSER_VERSION 997)

P1-D solo cards at v997 without a shared shape of 3+, plus the heads the PAR-286 line named. Missing engine primitives moved to MEC-151–155; Emrakul's Evangel moved to MEC-169 (MEC-145 close).

| Card | Gap | Notes |
| --- | --- | --- |
| Arnyn, Deathbloom Botanist | `whenever a creature you control with power or toughness 1 or less dies, target opponent loses 2 life and you gain 2 life.` | dies head with a 'power or toughness 1 or less' creature filter |
| Autarch Mammoth | `when ~ enters and whenever it attacks while saddled, create a 3/3 green elephant creature token.` | compound head 'when ~ enters and whenever it attacks while saddled' (per-event gate on one head) |
| Brotherhood Scribe | `whenever you get 1 or more {e} during your turn, creatures you control get +1/+1 until end of turn.` | 'whenever you get 1 or more {E} during your turn' (energy-gain head with turn gate) |
| Chandra's Phoenix | `whenever an opponent is dealt damage by a red instant or sorcery spell you control or by a red planeswalker you control, return this card from your graveyard to your hand.` | 'whenever an opponent is dealt damage by a red instant or sorcery spell you control or by a red planeswalker you control' (damage head with a colour-qualified source union) + return from graveyard |
| Chandra's Regulator | `{1}, {t}, discard a mountain card or a red card: draw a card.` | cost 'discard a Mountain card or a red card' (union cost filter) |
| Circle of Confinement | `whenever an opponent casts a vampire spell with the same name as a card exiled with ~, you gain 2 life.` | 'whenever an opponent casts a Vampire spell with the same name as a card exiled with ~' (linked-exile name filter on a cast head) |
| Coffin Queen | `when ~ becomes untapped or you lose control of ~, exile that creature.` | 'when ~ becomes untapped or you lose control of ~, exile that creature' (linked creature + untap/control-loss head) |
| Corruption of Towashi | `whenever a permanent you control transforms or a permanent you control enters transformed, you may draw a card.` | 'whenever a permanent you control transforms or enters transformed' (union with an enters-transformed event) |
| Devouring Tendrils | `when the permanent you don't control dies this turn, you gain 2 life.` | 'when the permanent you don't control dies this turn' (linked 2nd-target referent after a bite; no `that creature` wording) |
| Donna Noble | `whenever ~ or a creature it's paired with is dealt damage, ~ deals that much damage to target opponent.` | 'whenever ~ or a creature it's paired with is dealt damage, deals that much damage' (soulbond pair subject) |
| Edea, Possessed Sorceress | `whenever a creature you control but don't own dies, return it to the battlefield under its owner's control and you draw a card.` | 'a creature you control but don't own dies, return it under its owner's control' (owner-vs-controller subject) |
| Elektra, Femme Fatale | `when you do, it deals 4 damage to target creature.` | reflexive 'when you do, it deals 4 damage to target creature' (payoff names the cost object) |
| Flesh Reaver | `whenever ~ deals damage to a creature or opponent, ~ deals that much damage to you.` | 'whenever ~ deals damage to a creature or opponent, ~ deals that much damage to you' (damage amount echo) |
| Foul Emissary | `when you sacrifice ~ while casting a spell with emerge, create a 3/2 colorless eldrazi horror creature token.` | 'when you sacrifice ~ while casting a spell with emerge' (emerge-cost sacrifice head) |
| Hibernation's End | `whenever you pay ~'s cumulative upkeep, you may search your library for a creature card with mana value equal to the number of age counters on ~, put it onto the battlefield, then shuffle.` | 'whenever you pay ~'s cumulative upkeep' (cumulative-upkeep payment event) |
| Inferno of the Star Mounts | `when its power becomes 20 this way, it deals 20 damage to any target.` | 'when its power becomes 20 this way' (state-threshold reflexive) |
| Ivora, Insatiable Heir | `when ~ enters and whenever it deals combat damage to a player, create a blood token.` | compound head 'when ~ enters and whenever it deals combat damage to a player' (compound heads) |
| Jaws, Relentless Predator | `whenever a noncreature artifact is sacrificed or destroyed, ~ deals 1 damage to each opponent.` | 'whenever a noncreature artifact is sacrificed or destroyed' (sacrificed-or-destroyed union event) |
| Justice, Vance Astrovik | `whenever another nonland permanent you control is returned to its owner's hand, put a +1/+1 counter on ~.` | 'whenever another nonland permanent you control is returned to its owner's hand' (bounce event head) |
| Key to the Side-Door | `{1}, {t}, discard a legendary card with the same name as a legendary permanent you control: draw 2 cards.` | cost 'discard a legendary card with the same name as a legendary permanent you control' (relational cost filter) |
| Kraven the Hunter | `whenever a creature an opponent controls with the greatest power among creatures that player controls dies, draw a card and put a +1/+1 counter on ~.` | 'whenever a creature an opponent controls with the greatest power among creatures that player controls dies' (relative-greatest filter) |
| Krumar Initiate | `{x}{b}, {t}, pay x life: ~ endures x.` | cost '{X}{B}, {T}, pay X life' then '~ endures X' (X life cost feeding endure) |
| Lady Octopus, Inspired Inventor | `whenever you draw your first or second card each turn, put an ingenuity counter on ~.` | 'whenever you draw your first or second card each turn' (ordinal draw-count head) |
| Lo and Li, Royal Advisors | `whenever an opponent discards a card or mills 1 or more cards, put a +1/+1 counter on each advisor you control.` | 'whenever an opponent discards a card or mills 1 or more cards' (discard-or-mill union) |
| Loot Dispute | `whenever you attack the player who has the initiative, create a treasure token.` | 'whenever you attack the player who has the initiative' (initiative-holder defender; initiative exists in engine) |
| Market Gnome | `when ~ is exiled from the battlefield while you're activating a craft ability, you gain 1 life and draw a card.` | 'when ~ is exiled from the battlefield while you're activating a craft ability' (craft-cost exile head; craft is an engine word) |
| Master Symmetrist | `whenever a creature you control with power equal to its toughness attacks, it gains trample until end of turn.` | 'whenever a creature you control with power equal to its toughness attacks' (self-relational creature filter) |
| Mikey & Leo, Chaos & Order | `whenever you put a counter on a creature you control, draw a card.` | 'whenever you put a counter on a creature you control' (any-counter event head) |
| Mistbind Clique | `when a faerie is championed with ~, tap all lands target player controls.` | 'when a Faerie is championed with ~' (champion linkage) |
| Mob Mentality | `whenever all non-wall creatures you control attack, enchanted creature gets +x/+0 until end of turn, where x is the number of attacking creatures.` | 'whenever all non-Wall creatures you control attack' (all-attack head) + enchanted-creature pump with X = attackers |
| Ms. Marvel, Elastic Ally | `whenever a creature you control with power greater than its base power deals combat damage to a player, draw a card.` | 'a creature you control with power greater than its base power deals combat damage' (base-power comparison filter) |
| Namor the Sub-Mariner | `whenever you cast a noncreature spell with 1 or more blue mana symbols in its mana cost, create that many 1/1 blue merfolk creature tokens.` | 'whenever you cast a noncreature spell with 1 or more blue mana symbols in its mana cost, create that many tokens' (mana-symbol-count cast head; 6 pool cards share the family, 2 unclaimed) |
| Ob Nixilis, Unshackled | `whenever an opponent searches their library, that player sacrifices a creature of their choice and loses 10 life.` | 'whenever an opponent searches their library' (search event head) |
| Powerleech | `whenever an artifact an opponent controls becomes tapped or an opponent activates an artifact's ability without {t} in its activation cost, you gain 1 life.` | 'whenever an artifact an opponent controls becomes tapped or an opponent activates an artifact's ability without {T}' (compound) |
| Preacher of the Schism | `whenever ~ attacks while you have the most life or are tied for most life, you draw a card and you lose 1 life.` | 'whenever ~ attacks while you have the most life or are tied for most life' (attack head with a life-rank gate) |
| Psychic Pickpocket | `when it connives this way, return up to 1 target nonland permanent to its owner's hand.` | 'when it connives this way' (reflexive on connive; CONNIVES event exists) |
| Psychogenic Probe | `whenever a spell or ability causes a player to shuffle their library, ~ deals 2 damage to that player.` | 'whenever a spell or ability causes a player to shuffle their library' (shuffle-cause head; SHUFFLE event exists) |
| Rage Extractor | `whenever you cast a spell with {h} in its mana cost, ~ deals damage equal to that spell's mana value to any target.` | 'whenever you cast a spell with {H} in its mana cost, ~ deals damage equal to that spell's mana value' (mana-cost symbol cast head, with the spell's mana value) |
| Selfless Squire | `whenever damage that would be dealt to you is prevented, put that many +1/+1 counters on ~.` | 'whenever damage that would be dealt to you is prevented, put that many counters' (prevention event, amount carry) |
| Skyfire Phoenix | `when you cast your commander, return this card from your graveyard to the battlefield.` | 'when you cast your commander, return this card from your graveyard to the battlefield' (commander-cast head from the graveyard) |
| Spare Changeling | `whenever you pay an additional cost while casting a spell, you may return this card from your graveyard to your hand.` | 'whenever you pay an additional cost while casting a spell' (additional-cost-paid event; head absent) + return from graveyard |
| Storm Cauldron | `whenever a land is tapped for mana, return it to its owner's hand.` | 'whenever a land is tapped for mana, return it to its owner's hand' (any land tapped-for-mana head with a pronoun body) + replacement rider |
| Strict Proctor | `whenever a permanent entering causes a triggered ability to trigger, counter that ability unless its controller pays {2}.` | 'whenever a permanent entering causes a triggered ability to trigger, counter that ability unless its controller pays {2}' (trigger-caused-by-ETB head) |
| Surrak, Elusive Hunter | `whenever a creature you control or a creature spell you control becomes the target of a spell or ability an opponent controls, draw a card.` | 'whenever a creature you control or a creature spell you control becomes the target of a spell or ability an opponent controls' (target-event union) |
| The Beast, Deathless Prince | `whenever a creature deals combat damage to its owner, untap ~ and draw a card.` | 'whenever a creature deals combat damage to its owner' (owner-vs-damaged-player relation) |
| The Council of Four | `whenever a player draws their second card during their turn, you draw a card.`; `whenever a player casts their second spell during their turn, you create a 2/2 white knight creature token.` | 'whenever a player draws their second card / casts their second spell during their turn' (ordinal per-player heads; two lines) |
| The Master, Mesmerist | `whenever a creature with skulk deals combat damage to 1 of your opponents, put a +1/+1 counter on ~ and draw a card.` | 'whenever a creature with skulk deals combat damage to 1 of your opponents' (batch keyword-subject combat damage) |
| Timestream Navigator | `{2}{u}{u}, {t}, put ~ on the bottom of its owner's library: take an extra turn after this 1.` | cost 'put ~ on the bottom of its owner's library' + 'take an extra turn after this 1' (self-library cost) |
| Tornado | `{2}{g}, pay 3 life for each velocity counter on ~: destroy target permanent and put a velocity counter on ~.` | cost 'pay 3 life for each velocity counter on ~' (counter-scaled life cost) |
| Uchbenbak, the Great Mistake | `descend 8 — {4}{u}{b}: return this card from your graveyard to the battlefield with a finality counter on it.` | 'descend 8 — {4}{U}{B}: return this card from your graveyard to the battlefield with a finality counter' (descend activation gate from the graveyard) |
| Vengeful Pharaoh | `whenever combat damage is dealt to you or a planeswalker you control, if this card is in your graveyard, destroy target attacking creature, then put this card on top of your library.` | 'whenever combat damage is dealt to you or a planeswalker you control, if this card is in your graveyard, destroy target attacking creature, then put this card on top of your library' (graveyard-active trigger) |
| Voldaren Bloodcaster // Bloodbat Summoner | `whenever you create a blood token, if you control 5 or more blood tokens, transform ~.` | 'whenever you create a Blood token, if you control 5 or more Blood tokens, transform ~' (token-created head) |
| Voltaic Visionary // Volt-Charged Berserker | `when you play a card exiled with ~, transform ~.` | 'when you play a card exiled with ~, transform ~' (linked-exile play event) |
| Warped Devotion | `whenever a permanent is returned to a player's hand, that player discards a card.` | 'whenever a permanent is returned to a player's hand, that player discards a card' (bounce head, owner-as-actor) |
| Watcher of Hours | `whenever you remove a time counter from this card while it's exiled, surveil 1.` | 'whenever you remove a time counter from this card while it's exiled, surveil 1' (counter-removed head from exile) |
| Xira, the Golden Sting | `when that creature dies, if it has an egg counter on it, draw a card and create a 1/1 black insect creature token with flying.` | 'when that creature dies, if it has an egg counter on it, draw a card and create a Insect' (linked 'that creature' dies head after an attack-trigger target; counter-gated) |
| Zellix, Sanity Flayer | `whenever a player mills 1 or more creature cards, you create a 1/1 black horror creature token.` | 'whenever a player mills 1 or more creature cards' (mill batch head) |
| Zhur-Taa Druid | `whenever you tap ~ for mana, it deals 1 damage to each opponent.` | 'whenever you tap ~ for mana, it deals 1 damage to each opponent' (tapped-for-mana head with a mana-ability trigger) |
| Zidane, Tantalus Thief | `whenever an opponent gains control of a permanent from you, you create a treasure token.` | 'whenever an opponent gains control of a permanent from you' (control-change head) |
| Gempalm Incinerator | `when you cycle this card, you may have it deal X damage ... Goblins`: "you may have it deal" phrasing (head exists; Gempalm Strider is MODELED) | Named in the PAR-286 backlog line or skipped in M11. |
| Thunderous Might | `whenever enchanted creature attacks, it gets +X/+0` (even a fixed +1/+0 is unclaimed: head with pronoun body) | Named in the PAR-286 backlog line or skipped in M11. |
| Sigil of Valor | `whenever equipped creature attacks alone, it gets +1/+1 for each other creature you control` | Named in the PAR-286 backlog line or skipped in M11. |
| Sapphire Charm | mode 1 `target player draws a card at the beginning of the next turn's upkeep` (delayed upkeep, tagged P1-C) + mode 3 phases out | Named in the PAR-286 backlog line or skipped in M11. |
| Lobelia Sackville-Baggins | `exile target creature card from an opponent's graveyard that was put there from the battlefield this turn, then create X Treasure tokens` (graveyard-arrival object filter, tagged P1-C) | Named in the PAR-286 backlog line or skipped in M11. |
| HELIOS One | `pay X {E}` activation cost | Engine cost `PAY_ENERGY_X` exists; parser cost row shared with Chthonian Nightmare and Sphinx of the Revelation (3 pool cards). |
| Chthonian Nightmare | `pay X {E}` activation cost | See HELIOS One. |

### Cross-sentence referent residue (PAR-287 close, PARSER_VERSION 1002)

P1-E solo cards at v1002 without a shared shape of 3+, plus the 1-2-card missing primitives found while building. Clusters of 3+ moved to PAR-321–324; Savage Order and the search shapes of Entish Restoration and The Earth King stay with PAR-292.

| Card | Gap | Notes |
| --- | --- | --- |
| Bag of Holding | "exile that card from your graveyard" after "whenever you discard a card" | the discard event's card is the referent; needs a DISCARD event card reference |
| Consuming Ferocity | "if that creature has 3 or more +1/+0 counters on it, it deals damage equal to its power to its controller, then destroy that creature and it can't be regenerated" | counter-count condition on the target plus a damage-source swap |
| Crash Landing | "~ deals damage to that creature equal to the number of forests you control" | amount measured over lands, target is the earlier flipped-over creature |
| Creepy Doll | "if you win the flip, destroy that creature" | combat-damage trigger target plus coin_won; indestructible-on-flip is hand-authorable |
| Dovin, Architect of Law | "-9: tap all permanents target opponent controls. That player skips their next untap step." | player-scoped skip-untap after a tap group |
| Entish Restoration | "if you control a creature with power 4 or greater, instead search ... up to 3 basic land cards" | conditional-instead on a search (PAR-292 owns the search shape; the instead-condition is this gap) |
| Jaya, Fiery Negotiator | "whenever you attack this turn, ~ deals damage equal to the number of attacking creatures to that creature" | delayed attack trigger carrying the earlier target |
| Kayla's Command | "it gains double strike until end of turn" | a mode that names the creature of a previous mode |
| Kitesail Freebooter | "you choose a noncreature, nonland card from it. Exile that card until ~ leaves the battlefield" | revealed-hand choice and linked exile |
| Loki, God of Lies | "gain control of that creature until end of turn. If it's your turn, untap that creature and it gains haste" | targeted-spell trigger (only a single creature) + gain control |
| Momir Vig, Simic Visionary | "if it's a creature card, put that card into your hand" | revealed-top-card referent for each of two reveals |
| Nurgle's Conscription | "put target creature card from an opponent's graveyard onto the battlefield ... then exile that player's graveyard" | target card's owner as the player of the next sentence |
| Prowling Geistcatcher | "whenever you sacrifice another creature, exile it. If that creature was a token, put a +1/+1 counter on ~" | sacrificed-object referent with token test |
| Puresight Merrow | "you may exile that card" | the mill/reveal card referent |
| Sabotage Strategist | "whenever 1 or more creatures attack you, those creatures get -1/-0 until end of turn" | attacker batch as a group referent |
| Spider-Man Noir | "then surveil X, where X is the number of counters on it" | counters on the referenced object |
| Summons of Saruman | "you may cast an instant or sorcery spell with mana value X or less from among them without paying its mana cost" | cast from "among them" (the exiled cards) with an X bound |
| Sword of Wealth and Power | "you may choose new targets for the copy" | copy of the cast spell with new targets |
| Taunt from the Rampart | "until your next turn, those creatures can't block" | group referent with a next-turn duration |
| The Fall of Kroog | "~ deals 3 damage to that player and 1 damage to each creature they control" | target-opponent referent over a damage and a group |
| Tiller Engine | "untap that land" | the entering land, replacement-or-tap choice |
| Tui and La, Moon and Ocean | "whenever ~ becomes untapped, put a +1/+1 counter on them" | "them" for a two-object source |
| Vraska, the Cutting Glare | "they create a Treasure token" | target-opponent referent after a sacrifice/loyalty step |
| Waltz of Rage | "you may play it until the end of your next turn" | the card exiled by the previous sentence |
| Watchful Radstag | "whenever ~ evolves, create a token that's a copy of it" | evolve trigger plus a copy of the source |
| Kros, Defense Contractor | "whenever you put 1 or more counters on a creature you don't control, tap that creature and goad it. It gains trample until your next turn" | counter-put batch referent on an opponent's creature |
| Abigale, Eloquent First-Year | keyword counters put after "loses all abilities" | `continuous.py` strips keyword counters from an object that has lost all abilities and keeps no layer-6 timestamps (RULE 613.7); engine primitive, 1 card. |
| Laquatus's Champion | leaves-the-battlefield trigger names the enters trigger's target player | no linked ETB-target primitive (RULE 607.2a); shared only with Soul Scourge. |
| Soul Scourge | leaves-the-battlefield trigger names the enters trigger's target player | See Laquatus's Champion. |
| Neko-Te | "doesn't untap ... for as long as ~ remains on the battlefield" | no duration tied to the source staying on the battlefield (RULE 611.2b). |
| Forger's Foundry | spend-to-exile rider on its mana | the rider cannot create a linked exile pool (RULE 607.2a). |

### Small-modifier residue (PAR-288 close, PARSER_VERSION 1003)

P1-F solo cards at v1003 without a shared shape of 3+. Clusters moved to PAR-325, MEC-156 and ENG-65; Storm of Memories moved to PAR-325.

| Card | Gap | Notes |
| --- | --- | --- |
| Calix, Destiny's Hand | `-3: exile target creature or enchantment you don't control until target enchantment you control leaves the battlefield` | PAR-288 close (v1003): the duration is tied to a second target, not to the source (`until_source_leaves` is source-only); solo P1-F. |
| Congregation at Dawn; Insidious Dreams | `search your library for up to <n> / x <type> cards, reveal them, then shuffle and put those cards on top in any order` | PAR-288 close (v1003): search-to-top with an owner-ordered placement; pair, both solo P1-F (Insidious Dreams also needs the discard-X additional cost, which parses). |
| Dispense Justice | `Metalcraft - that player sacrifices two attacking creatures of their choice instead if you control three or more artifacts` | PAR-288 close (v1003): the override sits on its own ability-word line and replaces the previous line's sacrifice; the line segmenter never joins them. Solo. |
| Magus of the Abyss; The Abyss | `at the beginning of each player's upkeep, destroy target nonartifact creature that player controls of their choice` (+ `it can't be regenerated`) | PAR-288 close (v1003): the target is chosen by the affected player (RULE 115.1 chooser), not the controller; the regeneration rider is a second open sentence. Pair. |
| Orcish Farmer | `{T}: target land becomes a Swamp until its controller's next untap step` | PAR-288 close (v1003): a land-type change with a controller-relative expiry (RULE 611.2b); solo P1-F. |
| Soul Sculptor | `{1}{W}, {T}: target creature becomes an enchantment and loses all abilities until a player casts a creature spell` | PAR-288 close (v1003): type change plus "loses all abilities" with a spell-cast expiry event; solo P1-F. |
| Repel Intruders | `create two 1/1 ... if {W} was spent to cast this spell. Counter up to one target creature spell if {U} was spent` | PAR-288 close (v1003): two independent mana-spent gates on one spell, the second on an optional target; solo P1-F. |
| Shaile, Dean of Radiance // Embrose, Dean of Shadow | `{T}: put a +1/+1 counter on each creature that entered the battlefield under your control this turn` | PAR-288 close (v1003): an entered-this-turn group filter on a counter put; solo P1-F. |
| Urdnan, Dromoka Warrior | `target attacking creature with a +1/+1 counter on it gains first strike. If that creature has two or more +1/+1 counters on it, it gains double strike instead` | PAR-288 close (v1003): the `instead` override works (PAR-288 handles the counter gate), but the base target carries a counter qualifier that the pronoun rewrite loses; solo. |
| Veteran Ice Climber | `whenever ~ attacks, up to one target player mills cards equal to ~'s power` | PAR-288 close (v1003): an optional player target on a mill; solo P1-F. |
| Negative Zone Portal | `if you lose the flip, sacrifice ~ and return a card exiled with it at random to its owner's hand` | PAR-288 close (v1003): random pick from the linked exile pile after a coin flip; solo P1-F. Pair with the `P2 Wuerfel und Muenze` coin tallies (PAR-309). |
| Court of Locthwain | `if you're the monarch, until end of turn, you may cast a spell from among cards exiled with ~ without paying its mana cost` | PAR-288 close (v1003): a monarch-gated window leading the sentence ("until end of turn" before "you may"); the exiled-with pool exists. |
| The Ur-Dragon | `whenever 1 or more Dragons you control attack, draw that many cards, then you may put a permanent card from your hand onto the battlefield` | PAR-288 close (v1003): "that many" under the grouped-attack head then an optional hand put; plus the command-zone Dragon cost reduction (PAR-301). |
| Tishana's Tidebinder | `counter up to one target activated or triggered ability. If an ability of an artifact, creature, or planeswalker is countered this way, that permanent loses all abilities for as long as ~ remains on the battlefield` | PAR-288 close (v1003): optional ability target plus the countered-this-way rider; PAR-308 owns the ability-counter family. |
| Jon Irenicus, Shattered One | `target opponent gains control of up to one target creature you control. Untap it. It's goaded for the rest of the game and gains "can't be sacrificed"` | PAR-288 close (v1003): optional creature target for a control gift and a permanent goad; plus a second head (`whenever a creature you own but don't control attacks`). |
| Lagrella, the Magpie | `exile any number of other target creatures controlled by different players until ~ leaves the battlefield` | PAR-288 close (v1003): `any number of` targets with a distinct-controller group constraint; also the `when an exiled card enters under your control this way` head (PAR-303). |
| Intellect Devourer | `each opponent exiles a card from their hand until ~ leaves the battlefield` | PAR-288 close (v1003): each opponent picks from their own hand with a source-leaves return; plus the any-colour cast rider (PAR-299). |

### Continuous-static residue (PAR-289 close, PARSER_VERSION 1007)

| Card | Gap | Notes |
| --- | --- | --- |
| Ekthi, Contaminator Priest | "Each Equipment you control has living weapon": a granted `living_weapon` is a bare slug, the RULE 702.92a trigger is built only for a printed keyword | refused through `UNGRANTABLE_FLAG_KEYWORDS`; see ENG-66 |
| Don Andres, the Renegade | "Each creature you control but don't own gets ..." | needs a "controlled but not owned" filter (RULE 108.3) in `parse_object_phrase` |
| Planar Nexus | "This land is every nonbasic land type" | needs an every-nonbasic-land-type type change (RULE 205.3i) |
| Glittering Frost | "Enchanted land is snow" | supertype addition on the host; the mana rider is a separate clause |
| Nylea's Presence | "Enchanted land is every basic land type in addition to its other types" | host every-basic-land-type addition (RULE 305.7) |
| The Tarrasque | "has haste and ward {10} as long as it was cast" | gated self grant on a was-cast condition |
| Khod, Etlan Shiis Envoy | "Other Homarids, Camarids, Cephalids, Nautilids, and Merfolk you control" | check `CREATURE_SUBTYPES` for Cephalid / Nautilid before blaming the row |
| Spider-Ham, Peter Porker | 18-type ability-word list "Other Spiders, Boars, ... you control get +1/+1" | long coordinated type list after an ability word |
| Rakdos Riteknife | quoted grant "Put a blood counter on Rakdos Riteknife": the folded `~` must stay the Equipment, but a granted ability's self-reference binds to the host | `rows_typed_groups` refuses a quote that puts a counter on `~`; needs a quote-rebind flag |
| Hankyu | same as Rakdos Riteknife (aim counters on the Equipment) | shares the quote-rebind fix |
| Withercrown | "Enchanted creature has base power 0" (power only) plus a quoted upkeep trigger | `rows_typed_groups` has `base_toughness` but no base-power-only clause |

### Restriction residue (PAR-290 close, PARSER_VERSION 1009)

| Card | Gap | Notes |
| --- | --- | --- |
| Lovestruck Beast // Heart's Desire | "can't attack unless you control a 1/1 creature" | condition vocabulary: a creature with exact P/T; the Adventure half is claimed |
| Pipsqueak, Rebel Strongarm | "can't attack alone unless it has a +1/+1 counter on it" | "alone" combined with a counter condition |
| Elephant Grass | "nonblack creatures can't attack you unless their controller pays {2} for each creature they control that's attacking you" | `attack_tax` has an `attacker_filter` param; the row grammar has no filter slot |
| Norn's Annex | "creatures can't attack you or planeswalkers you control unless their controller pays {W/P} for each of those creatures" | Phyrexian-mana tax amount |
| Intimidation Bolt | "other creatures can't attack this turn" | group bar that exempts the damage target (the previous target as an excluded instance) |
| Ember Gale | "creatures target player controls can't block this turn. ~ deals 1 damage to each white and/or blue creature that player controls" | "that player" must name the spell's target player; the group one-shot itself parses |
| Concussive Bolt | "metalcraft: creatures controlled by that player or by that planeswalker's controller can't block this turn" | controller-of-the-target scope plus a metalcraft gate |
| Rumbling Ruin | "count the +1/+1 counters on creatures you control. creatures your opponents control with power less than or equal to that number can't block this turn" | counted threshold carried between sentences |
| Ironclaw Curse | "enchanted creature can't block creatures with power equal to or greater than the enchanted creature's toughness" | filter against the host's toughness (new relative key) |
| Hand to Hand | "during combat, players can't cast instant spells or activate abilities that aren't mana abilities" | combat-gated cast bar plus a gated all-player activation bar |
| Brand of Ill Omen | "enchanted creature's controller can't cast creature spells" | `cast_prohibition` scoped to the host's controller (`player_id` is stamped only at resolution today) |
| Curse of Exhaustion | "enchanted player can't cast more than one spell each turn" | `cast_limit` scoped to the enchanted player |
| Akron Legionnaire | "except for creatures named ~ and artifact creatures, creatures you control can't attack" | exception list in a group attack bar |
| Ensnaring Bridge | "creatures with power greater than the number of cards in your hand can't attack" | dynamic threshold against a hand count |

### Trigger-subject reference residue (ENG-64 close, PARSER_VERSION 1010)

| Card | Gap | Notes |
| --- | --- | --- |
| Dual Nature | "its controller creates a token that's a copy of that creature"; "exile all tokens created with ~" | `copy_permanent` has no creator-is-the-subject's-controller param; tokens carry no created-by-source record (new `GameState` state). Line 2 now carries the trigger-subject reference |
| Legion's End | "... and all other creatures that player controls with the same name as that creature. Then that player reveals their hand and exiles all cards with that name from their hand and graveyard" | controller-scoped name group in `target_group` (shared with Declaration in Stone, Banishment, Deputy of Detention) plus the hand-and-graveyard name exile (shared with Hour of Glory, Deicide) |

### Recorded-referent residue (MEC-145 close, PARSER_VERSION 1018)

Cards the MEC-145 cost / effect referent records reach but that still miss a different, one-card primitive. Clusters went to MEC-146 and MEC-169–172.

| Card | Gap | Notes |
| --- | --- | --- |
| Endemic Plague | `destroy all creatures that share a creature type with the sacrificed creature. they can't be regenerated.` | group filter over the sacrificed creature's creature types (sibling of Sanguine Praetor's `exact_mana_value: sacrificed_cost`) |
| Fatal Grudge | `each opponent chooses a permanent they control that shares a card type with the sacrificed permanent and sacrifices it.` | per-opponent choice filtered by the sacrificed permanent's card types |
| Essence Burn | `~ deals 5 damage to target black or green creature or planeswalker. if that permanent would die this turn, exile it instead.` | the "exile it instead" rider does not arm when the damage sits in a `for_each`; pinned unclaimed in `test_mec145_cost_referents.py` |
| Phyrexian Devourer | `when ~'s power is 7 or greater, sacrifice it.` | state trigger on own power (RULE 603.8); its exile-top-card cost referent already parses |
| Void | `choose a number. destroy all artifacts and creatures with mana value equal to that number. then target player reveals their hand and discards all nonland cards with mana value equal to the number.` | choose-a-number referent for a group filter and a hand discard |
| Public Execution | `destroy target creature an opponent controls. each other creature that player controls gets -2/-0 until end of turn.` | "that player" = the destroyed creature's controller, group pump excluding the target |
| Arcbond | `choose target creature. whenever that creature is dealt damage this turn, it deals that much damage to each other creature and each player.` | delayed trigger on a chosen creature, re-dealing the damage |
| Kogla and Yidaro | `when ~ enters, choose 1 — it gains trample and haste / it fights target creature you don't control; {2}{r}{g}, discard this card: destroy up to 1 target artifact or enchantment. shuffle this card into your library from your graveyard, then draw a card.` | ETB modal plus a hand-activated discard ability that shuffles itself back |

### Attached-host, earlier-target and random-exile residue (PAR-323 to PAR-325 close, PARSER_VERSION 1023–1025)

| Card | Gap | Notes |
| --- | --- | --- |
| Writ of Passage | `whenever enchanted creature attacks, if its power is 2 or less, it can't be blocked this turn.` | `UnblockableEffect` has only a `previous_subject` mode and is not in the binder's attached-host retarget list; pinned unclaimed in `test_par323_attached_host_referents.py`. |
| Obsessive Pursuit | `if x is three or more, ...` after a where-X count of permanents sacrificed this turn (PAR-324 close) | needs a condition on the bound where-X value; the reading must not become `x_paid`. |
| Elkin Lair | `at the beginning of each player's upkeep, that player exiles a card at random from their hand. the player may play that card this turn. at the beginning of the next end step, if the player hasn't played the card, they put it into their graveyard.` (PAR-325 close) | random hand exile by the active player (not the controller) plus a next-end-step delayed graveyard move of the uncast card. |

### Library residue (PAR-292 re-scope, PARSER_VERSION 1054)

Intake from the PAR-292 re-scope: single cards and pairs whose own clause blocks them. Not each re-checked with `parser_probe.py blocked` yet; recheck shared shapes before hand-authoring. Multi-card mechanisms stay on PAR-292; pile cards moved to PAR-298, outside-the-game cards to MEC-144.

| Card | Gap | Notes |
| --- | --- | --- |
| Demonlord Belzenlok | repeat-until loop with a put-into-hand-this-way tally | from the PAR-284 close |
| March of Burgeoning Life | "may exile any number of green cards" additional cost with cost reduction; strict "mana value less than x" on a target | from the PAR-285 close |
| Night Dealings | "put that many theft counters" trigger plus exact "mana value x" fed by a remove-counters cost |  |
| Ringsight | "shares a color with a legendary creature you control" search criterion |  |
| Wild Pair | "same total power and toughness" as the cast creature |  |
| The Earth King | "up to that many" after an attack-count trigger | from the PAR-321 close |
| Savage Order | rider "it gains indestructible until your next turn" on the found card |  |
| Pyre of Heroes | "shares a creature type with the sacrificed creature" plus a mana-value bound |  |
| Light-Paws, Emperor's Voice | "less than or equal to that aura and with a different name than each aura you control" |  |
| Curse of Misfortunes | "doesn't have the same name as a curse attached to enchanted player" |  |
| Instrument of the Bards | "if that card is legendary, create a treasure token" (conditional on the found card) |  |
| Hibernation's End | head "whenever you pay ~'s cumulative upkeep" | body parses |
| Prishe's Wanderings | rider "when you search your library this way, put a +1/+1 counter on target creature you control" |  |
| Dance of the Tumbleweeds | spree modes around the search |  |
| Canoptek Wraith | "you may pay {3} and sacrifice it. If you do, ..." (mana plus self-sacrifice optional cost) | inner choose-then-search is built |
| Arcum Dagsson | "target artifact creature's controller sacrifices it" | search sentence parses |
| Incoming! | "any number of artifact, creature, enchantment, and/or land cards" (one count, four-way type list) |  |
| Collective Voyage | X = total mana paid by each player |  |
| Rootweaver Druid | split control of the found cards |  |
| Scholarship Sponsor | count from a land-count difference |  |
| Settle the Wreckage | "that many" from exiled attackers |  |
| Hazoret's Undying Fury | "exile the top 4 cards" with no "of your library" after the shuffle, plus "lands you control don't untap during your next untap step" | PAR-292 M25; the shuffle lead and cast pool parse |
| Random Encounter | "put each creature card milled this way onto the battlefield" with a haste and end-step return of those cards | PAR-292 M25; the shuffle-then-mill lead parses |
| Unexpected Results | "reveal the top card. If it's a nonland card, you may cast it free. If it's a land card, you may put it onto the battlefield and return ~ to hand" | PAR-292 M25 |
| Metalworker | "{T}: Reveal any number of artifact cards in your hand. Add {C}{C} for each card revealed this way." is a mana ability (RULE 605.1a) whose reveal must be answered during payment; the quality and count parse, fail-closed in `gate._reveal_mana_ability_ok` | PAR-292 M25; needs an interactive choice inside mana payment |
| Sacellum Godspeaker | "reveal any number of creature cards with power 5 or greater from your hand" ("from", not "in") plus a mana ability | PAR-292 M25; the quality parses, only the preposition is open |
| Arsenal Thresher | "as ~ enters, you may reveal any number of other artifact cards from your hand. ~ enters with a +1/+1 counter for each card revealed this way" (replacement) | PAR-292 M25 |
| Kamahl's Summons | "each player may reveal any number of creature cards from their hand. Then each player creates a 2/2 Bear for each card they revealed" | PAR-292 M25; per-player reveal |
| Into the Fire | "put any number of cards from your hand on the bottom of your library, then draw that many cards plus 1" (modal) | PAR-292 M25 |
| Blightwing Bandit | "look at the top card of that player's library, then exile it face down" under "whenever you cast your first spell during each opponent's turn": "that player" is the active player (an opponent), not the caster; the rest parses (M26 face-down window) | PAR-292 M26; needs an `active_player` operand for "that player" under a spell-cast head |
| Wand of Denial | "look at the top card of target player's library. If it's a nonland card, you may pay 2 life. If you do, put it into that player's graveyard" (pay-life rider on the look) | PAR-292 M26 |
| S.N.E.A.K. Dispatcher | "if it has an agents of s.n.e.a.k. watermark, you may reveal it and put it into your hand. Otherwise, put it on your choice of the top or bottom of its owner's library" | PAR-292 M26 |
| Klaw, Master of Sound | "mana of any type can be spent to cast a spell this way" as its own sentence after the play window, plus "whenever you play a card from exile" | PAR-292 M26 |
| Elixir | "shuffle all nonland cards from your graveyard into your library. You gain life equal to the number of cards shuffled into your library this way." (a class filter on the whole graveyard plus a "shuffled this way" count) | PAR-292 M27 |
| Campfire | "put all commanders you own from the command zone and from your graveyard into your hand" (the shuffle sentence parses) | PAR-292 M27 |
| Time Spiral | "you untap up to six lands" (the hand-and-graveyard shuffle and draw parse) | PAR-292 M27 |
| Diminishing Returns | "you exile the top ten cards of your library. Then each player draws up to seven cards" (the shuffle parses) | PAR-292 M27 |
| Glimpse of Tomorrow | "shuffle all permanents you own into your library, then reveal that many cards ... put all non-Aura permanent cards revealed this way onto the battlefield, then do the same for Aura cards" (needs a count from the shuffled set and a two-pass entry) | PAR-292 M27 |
| Etrata, the Silencer | "that player loses the game if they own three or more exiled cards with hit counters on them" (the owner shuffle parses) | PAR-292 M27 |
| Fblthp, Impossibly Lost | trigger head "when one or more of your opponents are dealt combat damage during your turn" (the owner shuffle and the library-empty win parse) | PAR-292 M27 |
| Inferno Hellion | "at the beginning of each end step, if ~ attacked or blocked this turn" (the owner shuffle parses) | PAR-292 M27 |
| Mirror-Mad Phantasm | "if that player does, they reveal cards from the top of that library until a card named ~ is revealed; the player puts that card onto the battlefield and all other cards revealed this way into their graveyard" | PAR-292 M27 |
| Riftsweeper | "choose target face-up exiled card. Its owner shuffles it into their library" (a face-up exile target kind) | PAR-292 M27 |
| This Is How It Ends | "faces a villainous choice: they lose 5 life, or they shuffle another creature they own into their library" | PAR-292 M27 |
| Arachnus Spinner | "put it onto the battlefield attached to target creature" after a multi-zone search (the found card is attached to the ability's own target, which is gone once the search choice resumes) | PAR-292 M28; the zone search, the shuffle tail and the cost parse |
| Say Its Name | cost "exile this card and two other cards named ~ from your graveyard" (the source plus N other same-named cards, only Calim shares "from your graveyard") | PAR-292 M28; the multi-zone search and the sorcery-speed restriction parse |
| The Five Doctors | "if this spell was kicked, put those cards onto the battlefield instead of putting them into your hand" after an "up to five Doctor cards" search | PAR-292 M28; the library-and-graveyard search itself parses |
| The Hunger Tide Rises | chapter IV: "sacrifice any number of creatures. Search ... for a creature card with mana value less than or equal to the number of creatures sacrificed this way" (a count from an unbounded sacrifice) | PAR-292 M28; the search parses |
| Vision Quest | "put it onto the battlefield with X additional +1/+1 counters on it. If X is 4 or greater, it gains haste until end of turn" with the bound "mana value X or less" | PAR-292 M28; the search parses |
| Turtle Tracks | "any number of target players" |  |
| Oath of Lieges | "target player who controls more lands" chosen at resolution |  |
| Restorative Technique | "gains 2 life, then searches" (subject carried across a clause) |  |
| Pir's Whim | friend / foe split |  |
| Clever Combo | "a host card or a card with augment" (keyword-quality union) |  |
| Hero's Uncle | "a legendary team-up creature" has no "card" noun |  |
| The Champion | negated type "that isn't a creature" plus its reveal-put-shuffle tail |  |
| Thawing Glaciers | delayed "return at the beginning of the next cleanup step" (cleanup grants no priority, RULE 514.3a) |  |
| Ruin in Their Wake | may-gated conditional put "if you control a land named wastes" |  |
| Verdant Mastery | puts under an opponent's control; kicker-cost condition |  |
| Signal the Clans | random choice among 3 cards with different names |  |
| Mitotic Manipulation | "same name as a permanent" |  |
| Hew the Entwood | sacrifice-count X plus a chosen subset, two destinations |  |
| Zimone's Experiment | two destinations by type among the revealed cards |  |
| Expand the Sphere | "fewer than 2 ... the difference" proliferate |  |
| Preferred Selection | sacrifice-and-pay, then pick |  |
| Depala, Pilot Exemplar | pay {x}, then reveal x |  |
| Sandstalker Moloch | intervening-if "an opponent cast a blue and/or black spell this turn" |  |
| Zurgo and Ojutai | extra "you may return 1 of those dragons" tail |  |
| Inferno Hellion | intervening-if "~ attacked or blocked this turn" |  |
| Etrata, the Silencer | "loses the game if they own 3 or more exiled cards with hit counters" |  |
| Fblthp, the Lost | "if your library has no cards in it, you win the game" |  |
| Rishadan Pawnshop | target kind "nontoken permanent you control" for an owner shuffle |  |
| Riftsweeper | target kind "face-up exiled card" |  |
| Oracle of Tragedy | minimum mana value on a graveyard target pick, plus its modal head |  |
| Trenzalore Clocktower | cost "remove 12 time counters from ~ and exile it" |  |
| Time Spiral | "untap up to 6 lands" |  |
| Jace, the Mind Sculptor | -12 (exile library, shuffle hand into library) |  |
| Symbiote Spider-Man | graveyard ability "Find New Host ... It gains this card's other abilities" | dig parses |
| Choco, Seeker of Paradise | "that many" = attacking-bird count, mixed pick |  |
| Duelist's Flame | granted trigger with a quoted dig |  |
| Glimpse of Tomorrow | "reveal that many" = the shuffled permanents |  |
| Ryan Sinclair | free cast only "if it's a spell with mana value less than or equal to Ryan's power" |  |
| Bismuth Mindrender | cast by paying life equal to the mana value |  |
| Black Widow, Super Spy | counter-or-cast window with mana of any type |  |
| Sunbird's Invocation | "from among cards revealed this way" plus X = that spell's mana value under a cast trigger |  |
| Svella, Ice Shaper | Icy Manalith token ability | dig parses |
| Aetherworks Marvel | energy clauses | dig parses |
| Kamahl's Druidic Vow | announced X under the spell plus "land and/or legendary permanent" union |  |
| Kayla's Reconstruction | "up to X" pick count |  |
| Birthing Ritual | X = 1 plus the sacrificed creature's mana value |  |
| Ayesha Tanaka, Armorer | "less than or equal to ~'s power" cap | cached text: re-check |
| Coralhelm Chronicler | "a card with a kicker ability" |  |
| Overgrown Pest | "a land or double-faced card" |  |
| Radagast the Brown | "doesn't share a creature type with a creature you control" |  |
| Getaway Barrel | "a random creature card" |  |
| Kotose, the Silent Spider | "for as long as you control Kotose, you may play one of the exiled cards" over the sweep's finds |  |
| Deadly Cover-Up | non-targeted pick from an opponent's graveyard behind the evidence condition |  |
| Haunting Echoes | "exile all cards from target player's graveyard other than basic land cards" | engine side exists |
| Gifts Given | library owner chooses; chosen to their graveyard, rest to the caster's hand |  |
| Emergent Ultimatum | split with an exile pile plus a free-cast window over the other pile |  |
| Jhoira, Ageless Innovator | "lose life equal to that permanent's mana value"; historic criteria misread (all permanent types) | hand-authored |
| M'Odo, the Gnarled Oracle | announced-X hit quality plus a command-zone activation restriction |  |
| Thought Dissector | "an artifact card or X cards, whichever comes first" plus conditional sacrifice |  |
| Tasha, the Witch Queen | counted dig of three creature cards plus its +1 / -2 |  |
| Thoughtpicker Witch | exile pick from a target opponent's top cards |  |
| Kayla's Music Box | look-at-top rest action |  |
| Agency Outfitter | two named slots over graveyard, hand and library |  |
| Fang-Druid Summoner | "with no abilities" card predicate |  |
| Mishra, Artificer Prodigy | "same name as that spell" referent of a cast trigger |  |
| Say Its Name | graveyard-exile cost with "other cards named ~" |  |
| Arachnus Spinner | "attached to target creature" needs a target the search's then_specs cannot bind; "tap an untapped spider" cost |  |
| Mwonvuli Beast Tracker | "Shuffle and put that card on top" as its own sentence after a reveal |  |
| Loyal Inventor | "into hand if you control an assassin, otherwise on top" after the shuffle |  |
| Rootwater Thief | "you may pay {2}. If you do, search that player's library" wrapper |  |
| Knowledge Exploitation | casts from the library, never exiled |  |
| Naughty // Nice | hand destination from another player's library |  |
| Earwig Squad | prowl (alternative cost and a prowl-paid flag) — PAR-299 | search sentence parses |
| Thada Adel, Acquisitor / Grinning Totem | "you may play that card" after a search-exile (`cast_window_exiled_pool` not wired to a search's finds) | pair |
| Scheming Symmetry / Varragoth, Bloodsky Sire | shuffle-then-put-on-top by another player | pair |
| Pattern of Rebirth / Verdant Succession | "that creature's controller" with a dying-trigger referent | pair |
| Hide in Plain Sight / Write into Being | cloak / manifest a looked-at card | pair |
| Azami's Familiar / Aladdin's Lamp | draw-replacement head (replacement family, PAR-294) | pair |
| Stream of Thought / Tamiyo, Seasoned Scholar | untargeted "shuffle up to N cards from your graveyard" pick | pair |
| Plunge into Darkness / Karn, Living Legacy | "pay any amount, then look at that many" | pair |
| Genesis Hydra / Knickknack Ouphe | announced X read under a cast / enters trigger | pair |
| Glacial Revelation | "snow permanent cards" (a supertype word with "permanent"; the criteria vocabulary refuses an AND of a type OR-list) | PAR-292 M29 |
| Michelangelo's Technique / Smelting Vat | "up to two ... cards with total mana value 6 or less" / "less than or equal to the sacrificed artifact's mana value": a total mana value cap on a dig pick (the choose-objects budget exists, the dig has no such bound) | PAR-292 M29; a pair |
| Rip, Spawn Hunter | "any number of creature and/or Vehicle cards with different powers" (a pairwise-distinct pick) | PAR-292 M29 |
| Eivor, Wolf-Kissed / Nashi, Searcher in the Dark / Rampant Frogantua | "you mill that many cards" (a mill count from the combat damage dealt) before a "from among them" pick (Eivor's Saga card and/or land card, Nashi's legendary and/or enchantment cards plus an "if you put no cards into your hand this way" counter, Frogantua's lands); the one-card-per-slot pick itself parses (Sludge Titan) | PAR-292 M29; Frogantua also prints a life-lost pump |
| Gilgamesh, Master-at-Arms | "when you put 1 or more Equipment onto the battlefield this way, attach one of them to target creature you control" after an any-number pick | PAR-292 M29 |
| Xenagos, the Reveler | "-6: exile the top 7 cards of your library. You may put any number of creature and/or land cards from among them onto the battlefield." (an exile dig, not a look) plus its mana ability | PAR-292 M29 |
| Doubling Chant / Clarion Ultimatum / Dire-Strain Rampage / From the Ashes / Wave of Vitriol | per-permanent search loops ("for each <permanent>, search ... same name" and one search per destroyed permanent, then "each player who searched their library this way shuffles"); Krenko's Buzzcrusher is the same loop | PAR-292 close; one loop primitive, unmeasured per card, no shape with 3 solo cards in the v1080 scan |
| Stomping Slabs / Sanity Grinding / Petals of Insight | reveal-then-bottom-all with no pick (the whole revealed pile goes to the bottom) | PAR-292 close; unmeasured per card (not re-checked at v1080) |
| Jodah, Archmage Eternal / Possibility Storm / Tibalt's Trickery / Unpredictable Cyclone / Guff Rewrites History | dig hits relative to a spell (a hit measured against the spell that triggered or was cast) | PAR-292 close; unmeasured per card (not re-checked at v1080) |
| Fludge / The Gunky Runner and the other gunk cards | "shuffle N <name> cards into their library" | PAR-292 close; unmeasured per card (not re-checked at v1080) |
| Field of Dreams / Wizened Snitches / Lantern of Insight / Yet Another Aether Vortex | static "players play with the top card of their libraries revealed" (the "your library" form is `activation_clauses`; the each-player form has no row); Lantern also prints "target player shuffles" | PAR-292 M29 re-measure: 2 solo (Field, Snitches) |
| Boggart Forager / Soldier of Fortune / Lantern of Insight | "target player shuffles [their library]" as an effect (the shuffle primitive and its target exist; M25 built only the controller's own form) | PAR-292 M29 re-measure: 2 solo (Forager, Soldier); with the static above Lantern is a third |

### Mana-ability rider residue (BUG-73 close, PARSER_VERSION 1061)

Cards that lost MODELED because a sentence after their `Add` clause is one `game/mana_abilities.py` does not execute (`parser/oracle/mana_riders.py` is the gate). Shared shapes with five or more cards are tracked as tickets in `BACKLOG.md`, not here; the rows below are the one-offs and the pairs/triples. Re-run the BUG-73 verdict diff before hand-authoring: a shared rider primitive may now reach them.

| Card | Gap | Notes |
| --- | --- | --- |
| Foraging Wickermaw | "`{1}`: Add one mana of any color. ~ becomes that color until end of turn." | the produced colour feeds a recolour |
| Black Tulip | "You can't activate this ability until you've begun your sixth turn of the game." | game-turn activation gate |
| Mana Cache | "Any player may activate this ability but only during their turn before the end step." | activator is not the controller |
| Rainbow Vale / Witch Engine | "an opponent gains control of ~ at the beginning of the next end step" / "Target opponent gains control of ~" | control change inside a mana ability (the second targets, so is not a mana ability) |
| Rubble Rouser / Shaun & Rebecca, Agents | "When you do, ~ deals N damage to each opponent." / "When you do, mill N cards." | reflexive trigger after a mana payment |
| Temur Elevator | "If you don't have the city's blessing, you lose N life." | blessing-gated life loss |
| Truss, Chief Engineer | "This effect can't reduce a number below N or a number word below N." | rider of a counter-reduction ability |
| Under-Construction Skyscraper / Vexing Puzzlebox | "Scry N." / "Roll a dN." | effect after the Add clause |
| Undiscovered Paradise | "During your next untap step, as you untap your permanents, return ~ to its owner's hand." | untap-step return |
| Mishra's Toy Workshop | "Spend this mana only on spells and abilities that put tokens onto the battlefield. Use toys to represent the tokens." | token-source restriction |
| Farrelite Priest / Initiates of the Ebon Hand | "If this ability has been activated N or more times this turn, sacrifice ~ at the beginning of the next end step." | pair: per-turn activation counter |
| Grinning Ignus | "Activate only as a sorcery." | RULE 602.5d on a mana ability; the cost has no sorcery-speed flag for mana abilities |
| Ether / Magus Lucea Kane / Sunken Palace | "When you next cast ... copy that spell. You may choose new targets for the copy." | triple: next-cast copy rider (RULE 707.10) |
| Sole Performer / Mox Lotus / Mons's Goblin Waiters | the Add clause prints a symbol the mana pool cannot hold (`{T}{T}`, `{∞}`, `{HR}`) | BUG-85 close |
| Squandered Resources | "Add one mana of any type the sacrificed land could produce" | cost-linked referent |
| Codie, Vociferous Codex | "When you next cast a spell this turn, exile cards from the top ... until an instant or sorcery with lesser mana value ..." | next-cast dig rider |
| Sorcerer Class / A-Sorcerer Class | "Spend this mana only to cast an instant or sorcery spell or to gain a class level." | MEC-174: paying a Class level-up cost is a special action the restriction predicates have no hook for (pair) |
| Adarkar Unicorn / Snowfall | "Spend this mana only to pay cumulative upkeep costs." | MEC-174: cumulative upkeep payments (RULE 702.24) take no restriction predicate (pair) |
| Freya Crescent / Ronin, Shadow Stalker | "... cast an Equipment spell or activate an equip ability(ies)" | MEC-174: the ability half names a keyword ability, but the activation predicate sees only the source (pair) |
| Karfell Harbinger / Niko Defies Destiny / Unblinking Observer / Qarsi Deceiver / Tin Street Gossip | "... foretell / pay a disturb cost / pay a morph cost / turn permanents face up" | MEC-174: special-action costs with no restriction hook beyond Creeping Peeper's `allow_face_up` |
| Echoing Cavern / Eclipsed Realms / ______ | "... spells of the chosen type[s]" | MEC-174: the chosen-type resolution (`chosen_type_spell`) reads one creature spell only |
| Heartwood Crafter // Soul Tether / Karolina Dean, Runaway / Vhal, Candlekeep Researcher | "This mana can't be spent to cast spells from your hand." | MEC-174: the negative twin of `spell_from_zone` (`not_zone` is a ban, this is a ban of one zone); triple, each also blocked elsewhere |
| Altar of the Lost / Corrupted Crossroads / Meeting of the Five / Titans' Nest / Watermarket / Secret Base / Jasmine Boreal of the Seven / Second City / Volshe Tideturner / Thieving Varmint / The Mystical Archive / The Charitable Drafter / Ice Cauldron / Chandra's Embercat / Brotherhood Headquarters / Cultivator Drone / Eldrazi Temple / Quinjet Technician / Mishra's Toy Workshop | one-off spell or ability characteristics in the "Spend this mana only ..." clause (devoid, exactly three colors, watermark, no abilities, second spell this turn, kicked, not from the starting deck, not owned, last card exiled with this artifact, power-up abilities, token-making abilities, compound subtype+type) | MEC-174: no shared shape; each needs its own spell/ability predicate |

### Mana-ability rider residue (MEC-175 close, PARSER_VERSION 1068)

The shared shapes are built (`ManaAbility.instead` / `gain_life` / `draw_cards` / `delayed_draw_cards` / `sacrifice_when_no_counters`, the wider "Activate only if" reader `mana_riders.mana_condition_dict`, and the spend / next-cast payoffs life, scry, draw, haste, X draw). What is left misses one unshared piece.

| Card | Gap | Notes |
| --- | --- | --- |
| Altar of the Pantheon | "If you control a God, a Demigod, or a legendary enchantment, you gain 1 life." | `static_condition` reads "a legendary enchantment" as the creature-only `control_legendary_subtype`; a legendary-permanent-of-type count is the missing condition |
| Brood Astronomer | "If you control a Planet with twelve or more charge counters on it, add three mana of any one color instead." | a counter threshold on a permanent subtype, an Alchemy spellbook card besides |
| Undermountain Adventurer | "If you've completed a dungeon, add 6 {G} instead." | the replacement prints a count before the symbol ("6 {G}"), outside the clause grammar |
| A-Town | "If you're in a city that starts with an A, instead add one mana of any color." | Alchemy only |
| Urza's Fun House | "Activate only once and only if you control an Urza's Mine, ..." | `{∞}` mana, plus an unreadable internet-visit ability |
| Manaforge Cinder / Lavinia, Foil to Conspiracy | "Activate no more than three times each turn." / "Activate only during an opponent's turn." | activation caps the cost grammar has no flag for (pair) |
| The Secret Lair / Under-Construction Skyscraper | "Scry 1." after the Add clause | an immediate scry rider; the Lair also says a secret word |
| Cryptolith Fragment | "Each opponent gains 1 life." / "Each player loses 1 life." | a life effect aimed at other players |
| Pyromancer's Goggles / Forger's Foundry / Andrios, Roaming Explorer / Second City | spend payoffs that copy, exile, reset base P/T, make an uncounterable spell or create a token | each needs its own post-cast effect |

### Reflexive-referent residue (MEC-171, PARSER_VERSION 1065)

Cards whose "When you do" payoff reads what the earlier instruction moved, and that still miss one unshared piece. The recorded referent itself (`cost_referents`, snapshotted onto the reflexive trigger) is built; Argentum Masticore, Nihiloor and Grishnákh wait for MEC-172's target bound, not for a new record.

| Card | Gap | Notes |
| --- | --- | --- |
| Surtland Flinger | `if the sacrificed creature was a giant, ~ deals twice that much damage instead.` | "twice that much ... instead" replacement over a bound amount; no second card in the cache has the shape |
| Bolg of the North | `~ deals damage equal to that creature's power to another target creature. if excess damage was dealt this way, amass goblins x, where x is that excess damage.` | excess-damage amount of the reflexive hit feeding an amass |
| Stet, Draconic Proofreader | `~ deals 4 damage to any target whose name begins with the same letter as the exiled card.` | target filter on the first letter of the recorded card's name |
| Bullseye, Death Dealer | `you may sacrifice an artifact or discard a nonland card. when you do, ...` | an either-or antecedent (one cost of two kinds) in a `pay_cost_then`; Anthropede ("discard a card or pay {2}") and Nimble Hobbit ("sacrifice a Food or pay {2}{W}") share it, so a three-card `pay_cost_then` alternative cost is the ticket to write if it is wanted |

### Target-bound residue (MEC-172, PARSER_VERSION 1066)

The bound itself (`max_mana_value {"count_selector"}` / `stat_count_bound` over a recorded referent) is built; these cards miss a different piece.

| Card | Gap | Notes |
| --- | --- | --- |
| Mandate of Abaddon, Fell the Mighty | `destroy all creatures with power less than that creature's power.` / `...greater than target creature's power.` | a *group* filter compared with an announced target's stat (a `group` selector whose `stat_count_bound` reads that target); `GROUP_REFERENCES` only knows `trigger_subject`, and Mandate's "choose target creature you control" pre-sentence is its own shape. Two cards |
| Nihiloor | `for each opponent, tap up to one untapped creature you control. ... creature's power` | per-opponent scoping of a tap `record_referent` plus "for as long as you control ~" steal and a second attack trigger; no shared piece beyond the bound |
| Saruman of Many Colors | `when one or more cards are milled this way, exile target ... with mana value less than or equal to that spell's mana value ... copy the exiled card` | "milled this way" reflexive trigger, the cast spell as referent, and copy-and-cast of the exiled card |
| Annex Sentry | `artifact_or_creature_you_dont_control` target frame ignores `max_mana_value` | a one-line `TargetFrame(apply_max_mana_value=True)` check, found by the MEC-172 frame sweep; unrelated to referents |

### Player-scoped residue (PAR-291 M2 sizing)

Sized with `parser_probe blocked` at v1071: "each player returns / exiles / puts ... from their graveyard / hand" has 10 solo cards and no shared piece larger than two.

| Card | Gap | Notes |
| --- | --- | --- |
| Living End, Scrap Mastery | `each player exiles all <type> cards from their graveyard, then sacrifices all <type>s they control, then puts all cards they exiled this way onto the battlefield.` | per-player mass exile into a per-player pool, a mass sacrifice, then a return of that pool under owners' control; needs an "exiled this way" per-player pool (the mass-exile row has none) |
| Memory Jar, Magus of the Jar | `each player exiles all cards from their hand face down and draws 7 cards. At the beginning of the next end step, each player discards their hand and returns to their hand each card they exiled this way.` | per-player face-down hand exile pool plus a delayed return |
| Balthor the Defiled | `each player returns all black and all red creature cards from their graveyard to the battlefield.` | a colour union on the mass return (`ReturnFromGraveyardEffect` mass path ignores `colors`); the only colour-qualified mass return open |
| Bloodbond March | `each player returns all cards with the same name as that spell from their graveyard to the battlefield.` | spell-relative name filter on the mass return |
| Patriarch's Bidding | `each player returns all creature cards of a type chosen this way from their graveyard to the battlefield.` | per-player creature-type choices (union) feeding a mass return |
| Bringer of the Last Gift | `each player returns all creature cards from their graveyard that weren't put there this way to the battlefield.` | "put there this way" exclusion set after a mass sacrifice |
| All Hallow's Eve | `put it into your graveyard and each player returns all creature cards from their graveyard to the battlefield.` | the mass return itself is claimed; the open part is the self-move of the exiled source from exile |
| Sadistic Augermage | `when ~ dies, each player puts a card from their hand on top of their library.` | per-player hand-to-library pick (PAR-292's hand-to-library action, scoped to each player) |
| Overburden, Confounding Conundrum | `that player returns a land they control to its owner's hand.` | the bounce itself is claimed; the head names the player of a land / creature entering (`ENTERS_BATTLEFIELD` is not in the edict's "that player" event list) |
| Strategic Betrayal | `target opponent exiles a creature they control and their graveyard.` | an exile edict plus the same player's whole graveyard in one sentence |
| Discovery // Dispersal | `each opponent returns a nonland permanent they control with the greatest mana value among permanents they control to its owner's hand, then discards a card.` | the "greatest mana value" bounce over a nonland pool plus a chained discard |
| Umbilicus | `that player may pay 2 life. If they don't, they return a permanent they control to its owner's hand.` | the may-pay-else form of the punisher (Blood Clock's sibling) |

### Player-scoped residue (PAR-291 M3 sizing)

Sized with `parser_probe blocked` at v1072 after the M3 rows landed: player-scoped token creation, "exiles the top card of their library" with riders, "chooses ... then sacrifices the rest" and "discards all <class> cards" have no shape of three or more solo cards left; every row below is a one-off or a pair.

| Card | Gap | Notes |
| --- | --- | --- |
| Balefang the Unslayable, Hansk Slayer Zealot, Davvol's Birthdaymobile, The Sentry Golden Guardian | `target opponent creates a [tapped] <named token>` | the creator scope exists (`create_token` `creators: target`); the tokens (Baneslayer Angel, Walker, Carnival of Souls, The Void) are not curated in `data/tokens.json`, so `NAMED_TOKEN_WORDS` cannot claim them (a blank synthesized token would drop its abilities); four distinct tokens, authored or added one by one |
| Eiganjo Uprising | `each opponent creates x minus 1 2/2 white samurai creature tokens with vigilance.` | "x minus 1" token count under a player scope |
| Death by Dragons | `each player other than target player creates a 5/5 red dragon creature token with flying.` | "each player other than target player" scope |
| Inscription of Insight, Phantasmal Sphere, Dovescape, Pure Reflection | `<player> creates an x/x <token>, where x is ...` | the x/x token with a where-x power is open even for "you create" (no creator scope involved); a PAR ticket on its own, 4 cards plus the "you" form |
| Pursued Whale, Relic Robber, Kibo Uktabi Prince, Rite of the Raging Storm | `<player> creates a token with "<quoted ability>"` | the quoted-ability tail of a player-scoped token |
| Pyxis of Pandemonium, Rocco Street Chef, Timesifter, Triple Triad, Crabomination, Xander's Pact | `each player / opponent exiles the top card ... ` plus a per-player "exiled this way" play / cast rider | the exile row is claimed; each rider is different (face-down turn up, play "the card they exiled this way", greatest mana value takes a turn, cast with life payment) |
| Mind Extraction, Crosis the Purger, Persecute Artist, Tsabo's Decree, Void, Rare-B-Gone | `reveals their hand and discards all <class> cards` where the class is a referent (a sacrificed creature's colors, a chosen color / artist / type / number) or a rarity | the row takes printed classes only; each referent is a different antecedent |
| Stick Together | `each player chooses a party from among creatures they control, then sacrifices the rest.` | party slots (one each of Cleric, Rogue, Warrior, Wizard, a creature fills one slot, RULE 700.8) are not the per-type keepers of `keep_types` |
| Destined Confrontation, Balancing Act, Mythos of Snapdax | `each player chooses any number of creatures with total power 4 or less ...` / `a number of permanents ... equal to the fewest ...` / `... if {B}{R} was spent, you choose` | a total-power cap, a fewest-count measure, and a cost-conditional chooser |

### Player-scoped residue (PAR-291 M4 sizing)

Sized with `parser_probe blocked` at v1073, then rebuilt at v1074 (tempting offer, shared damage draw). No player-scoped shape of three or more solo cards is left: every row below is a one- or two-card shape, or its bodies are distinct one-offs.

| Card | Gap | Notes |
| --- | --- | --- |
| Master of Ceremonies, Seize the Spotlight | `each opponent chooses money, friends, or secrets. For each player who chose money, you and that player each create a Treasure token ...` / `each opponent chooses fame or fortune. For each player who chose fame, gain control ...` | a per-opponent named choice, then per-choice payoffs counted over the choosers (2 cards, distinct payoffs) |
| Maître Tree | `each opponent may also create a token from the menu. For each opponent who does, you create a token of the same type.` | the offer shape is claimed (`tempting_offer`); open is the menu (modal token choice) |
| Tempt with Discovery, Tempt with Mayhem | `For each opponent who searches a library this way ...` / `You copy that spell once plus an additional time for each opponent who copied the spell this way.` | Discovery is hand-authored; Mayhem counts copies of a spell (amount "plus one per acceptor") |
| Khorvath's Fury, Pir's Whim, Regna's Sanction, Virtus's Maneuver, Zndrsplt's Judgment | `for each player, choose friend or foe. Each friend <X>. Each foe <Y>.` | the friend / foe head is one shape (5 cards) but only Pir's Whim has both bodies claimed today ("each player puts a counter on each creature they control", "each player returns a creature card from their graveyard to their hand", "each player creates a token that's a copy of a creature they control", "taps the rest", "discards all then draws that many plus 1" are all open as plain `each player` rows); promote the bodies first |
| Cait Cage Brawler, The River Warlock | `you and defending player each draw a card, then discard a card. <conditional on the discarded mana values>` | the shared draw / discard is claimable, the greatest-mana-value-among-both-discards rider is not (2 cards) |
| Yume, Chronicler of Valor | `when you cast that spell, if another player spent mana to cast it, you and that player each draw a card.` | "that player" is the assisting player (no referent row) |
| Battle at the Helvault, Vault 13: Dweller's Journey | `for each player, exile up to 1 target ... that player controls until this saga leaves the battlefield.` | per-player target rounds are claimed; the saga-lifetime exile ("until this saga leaves") is not (2 cards) |
| Demonic Junker, Unexplained Absence, Krenko's Buzzcrusher, Guff Rewrites History, Vaevictis Asmadi, Ghouls' Night Out, Winnowing | `for each player, destroy / exile up to 1 ... that player controls.` plus a per-player rider | each rider is different ("if a creature you controlled was destroyed this way", "its controller cloaks the top card", "for each land destroyed this way its controller may search", ...) |
| Incite Rebellion | `for each player, ~ deals damage to that player and each creature that player controls equal to the number of creatures they control.` | per-player damage amount measured per player |
| Lim-Dul's Hex | `for each player, ~ deals 1 damage to that player unless they pay {B} or {3}.` | an OR of two costs in the mass "unless" row |
| Elminster's Simulacrum | `For each opponent, you create a token that's a copy of up to one target creature that player controls.` | per-opponent copy target round |
| Overburden, Confounding Conundrum, Discovery // Dispersal, Umbilicus | the M2 sizing rows (entering-permanent "that player", greatest-mana-value bounce, may-pay-else) | still one card each |
| Nature's Wrath | `whenever a player puts an island or blue permanent onto the battlefield, that player sacrifices an island or blue permanent of their choice.` | the only open cross-dimension "<land type> or <color> permanent" pool at v1074 (orchestrator sizing) |

### Player-scoped residue (PAR-291 M5 sizing)

The "each opponent exiles cards from the top of their library until ..." family was built at v1075 (Fevered Suspicion, Dream Harvest, Tasha's Hideous Laughter, Krang & Shredder). What is left of it is one-off riders. Friend / foe was re-sized: the head (a per-player choice by the controller, then two filtered per-player loops) would unlock Pir's Whim alone; every other friend / foe body, and even Pir's foe body ("each player sacrifices an artifact or enchantment of their choice"), is an open plain `each player` row, so the head costs engine work for one card until the nine bodies exist.

| Card | Gap | Notes |
| --- | --- | --- |
| Bismuth Mindrender | `that player exiles cards from the top of their library until they exile a nonland card. You may cast that card by paying life equal to the spell's mana value rather than paying its mana cost.` | the dig is the claimed `event_player` row; the cast rider needs a per-card life-for-mana alternative cost inside the resolution play (the existing `pay_life_equal_mv` is a standing static grant) |
| Black Widow, Super Spy | `... until they exile a nonland card. You may put a +1/+1 counter on Black Widow. If you don't, you may cast the exiled nonland card until end of turn and mana of any type can be spent to cast that spell.` | an optional counter, an "if you don't" branch and a mana-type wildcard cast window (one card) |
| Wand of Wonder | `Roll a d20. Each opponent exiles cards from the top of their library until they exile an instant or sorcery card, then shuffles the rest into their library. You may cast up to X instant and/or sorcery spells ...` | die-result table sets X (1 / 2 / 3), a "shuffles the rest" tail and the "instant and/or sorcery" cast cap; the dig itself is `dig_each_opponent` plus the predicate "an instant or sorcery" |
| Umbris, Fear Manifest | `~ gets +1/+1 for each card your opponents own in exile.` | the trigger body ("target opponent exiles ... until they exile a land card") has no row for a bare land hit; the static counts opponent-owned exile cards |
| Guff Rewrites History, Seek Bolas's Counsel | `Each player who controlled one of those permanents exiles cards ... until they exile a nonland card, then puts the rest on the bottom ... Each player may cast the nonland card they exiled.` / `For each opponent, exile cards from the top of their library until you exile a nonland card. You may cast those cards ...` | per-player casts of their own digs after a shuffle-away; a random mode among six with an emblem, a planeswalk and a mass destroy |
| Khorvath's Fury, Pir's Whim, Regna's Sanction, Virtus's Maneuver, Zndrsplt's Judgment | `for each player, choose friend or foe. Each friend <X>. Each foe <Y>.` | the nine bodies: wheel plus one / damage equal to hand size (Khorvath); land search tapped / sacrifice an artifact or enchantment (Pir); counters on each creature they control / choose one untapped creature, tap the rest (Regna); return a creature card from graveyard / sacrifice a creature (Virtus); copy a creature they control / return a creature they control to hand (Zndrsplt): all open as plain `each player` rows; promote the bodies as a PAR ticket before the head |

### Player-scoped residue (PAR-291 close)

The residue PAR-291 carried that the M2..M5 sizing sections do not list. Raging River is in PAR-298, Worldfire in
PAR-303, Dark Deal above, and the "if you would lose the game, instead" life sets in PAR-294.

| Card | Gap | Notes |
| --- | --- | --- |
| Stand or Fall, Butcher Orgg | multi-player scopes (piles per defending player, damage divided among several players' creatures) | each scope is its own choice structure |
| Cait Cage Brawler, The River Warlock | `you and defending player each draw a card, then discard a card` plus a greatest-mana-value rider | also listed in the M4 section; "defending player" has no shared-draw row |
| Master of Cruelties | `that player's life total becomes 1` on an attack trigger | needs a defending-player selector for the life-set row |
| Invincible Hymn, Touch of the Eternal | `... life total becomes that number` after a count sentence | the amount is the previous sentence's count |
| Long Rest, Elderscale Wurm | conditional life sets ("if ... ", "as long as ... life total can't be reduced below 7") | condition / floor, not the set itself |
| Sway of the Stars, Once More with Feeling, Oketra's Last Mercy | a life set after unclaimed sentences (shuffles, restarts, land skips) | the set claims; the other sentences do not |
| Awaken the Erstwhile | `each player discards all the cards in their hand, then creates that many 2/2 black Zombie tokens` | per-player "that many" from their own discard |
| Flux | `each player discards any number of cards, then draws that many cards` | "any number" chooser discard per player |
| Collision of Realms | `each player shuffles a creature they control into their library. each player who shuffled ... reveals cards until ...` | per-player dig keyed to the shuffled card |
### P/T, keyword-grant and characteristic residue (PAR-293 close, PARSER_VERSION 1101)

Each row was SOLO on the last `parser_probe.py blocked` sizing during PAR-293 (v1095–v1101); re-check before hand-authoring.

| Card | Gap | Notes |
| --- | --- | --- |
| Noggle the Mind | Aura: "enchanted creature loses all abilities and is a colorless Noggle with base P/T 1/1" | `rows_attached_transform.py` has no "colorless <Type>" type word |
| Witness Protection, Honest Work | Aura: loses all abilities and becomes a named creature with a quoted ability | needs a name-setting static |
| Retro-Mutation | "it can't attack and loses all abilities" after a type sentence | combined restriction + ability loss on the host |
| Frozen in Ice | "can't become untapped" beside ability loss | no "can't become untapped" primitive |
| Ray of Frost | conditional ability-loss Aura | condition on the Aura static |
| Day of Black Sun | "each creature with mana value X or less loses all abilities ... destroy those creatures" | mana-value group plus a "those creatures" referent |
| Crypsis, Spare from Evil, Crown of Awe, Seht's Tiger, Stasis Coffin, Dominaria's Judgment | group or player protection ("creatures your opponents control", "non-Human creatures", conditional colour lists, player protection) | each subject is its own shape |
| Cliffside Rescuer | "protection from each of your opponents" for a group | needs a player-protection quality on a group grant |
| Floating Shield, Kabira Evangel | "protection from the chosen color" from an ETB choice | chosen-colour group grant |
| Devoted Caretaker | "protection from instant spells" | spell-type protection quality |
| Samite Elder | "protection from each of that permanent's colors" | measured colours of another permanent |
| Anzrag's Rampage, Emperor of Bones, Coalstoke Gearhulk | "put a creature card exiled this way / with a finality counter onto the battlefield. It gains ..." | the antecedent clause is unclaimed |
| Orcus, Prince of Undeath | "return up to X target creature cards with total mana value X or less ... They gain haste" | total-mana-value target bound |
| Rhino, Terrible Trampler | "distribute three +1/+1 counters among up to three other target creatures. They gain trample" | distributed-counter targets as "they" |
| Frie, Displaced in Time | "put N time counters on it. It gains suspend" | suspend as a grantable keyword |
| Gisa, Glorious Resurrector | "They gain decayed" after a mass return | decayed is not a grantable keyword |
| Frenzied Fugue, Angrath, the Flame-Chained, Magus of the Unseen, Might Makes Right, Evil's Thrall | threaten variants with a rider (enchanted permanent, mana-value-gated sacrifice, lose-control trigger, leading condition, "instead") | each rider is its own shape |
| Death's Approach, Disturbing Conversion, Kinbinding, Knowledge Is Power | static "enchanted creature gets -X/-X, where X is ..." with no duration | static measured-pump row on the host |
| Greven, Predator Captain, Phyrexian Ingester, Mirkwood Channeler, Perrie, the Pulverizer | "where X is" pumps blocked by another clause (self forms with costs, subtype target, "different kinds of counters") | the pump row parses; the other clause does not |
| Inkfathom Witch | "each unblocked creature has base power and toughness 4/1" | "unblocked creature" group noun |

#### Remaining cards open only on these two packages (v1101 full-pool scan)

312 cards had every open sentence in `P2 P/T und Keyword-Vergabe` or `P2 Charakteristik` at v1101; no clause template is shared by 3 or more of them. 8 are annotated above; the other 304 follow with their open sentences.

| Card | Open sentence(s) |
| --- | --- |
| Absolute Virtue | `you have protection from each of your opponents.` |
| Across the Multiverse | `nontoken creatures you control which aren't from the mom main set get +1/+0 and gain haste.` |
| Adamaro, First to Desire | `~'s power and toughness are each equal to the number of cards in the hand of the opponent with the most cards in hand.` |
| Ageless Sentinels | `when ~ blocks, it becomes a bird giant, and it loses defender.` |
| Akroma's Will | `creatures you control gain lifelink, indestructible, and protection from each color until end of turn.` |
| Akroma, Vision of Ixidor | `at the beginning of each combat, until end of turn, each other creature you control gets +1/+1 if it has flying, +1/+1 if it has first strike, and so on for double strike, deathtouch, haste, hexproof, indestructible, lif` |
| Alandra, Sky Dreamer | `whenever you draw your fifth card each turn, ~ and drakes you control each get +x/+x until end of turn, where x is the number of cards in your hand.` |
| Amalia Benavides Aguirre | `then destroy all other creatures if its power is exactly 20.` |
| Amoeboid Changeling | `{t}: target creature gains all creature types until end of turn.; {t}: target creature loses all creature types until end of turn.` |
| Angelic Aberration | `when ~ enters, sacrifice any number of creatures each with base power or toughness 1 or less.` |
| Angelic Guardian | `whenever 1 or more creatures you control attack, they gain indestructible until end of turn.` |
| Anhelo, the Painter | `the first instant or sorcery spell you cast each turn has casualty 2.` |
| Archway of Innovation | `{u}, {t}: the next spell you cast this turn has improvise.` |
| Arcum's Weathervane | `{2}, {t}: target snow land is no longer snow.; {2}, {t}: target nonsnow basic land becomes snow.` |
| Arlinn Kord // Arlinn, Embraced by the Moon | `+1: until end of turn, up to 1 target creature gets +2/+2 and gains vigilance and haste.` |
| Arni Brokenbrow | `boast — {1}: you may have arni's base power become 1 plus the greatest power among other creatures you control until end of turn.` |
| Ashad, the Lone Cyberman | `the first nonlegendary artifact spell you cast each turn has casualty 2.` |
| Assault on Osgiliath | `amass orcs x, then goblins and orcs you control gain double strike and haste until end of turn.` |
| Assembly-Worker | `{t}: target ~ creature gets +1/+1 until end of turn.` |
| Auntie Flint | `if ~ is on the battlefield or in the command zone and your deck's color identity is mono-black, creatures you control get +1/+0.` |
| Aurelia, Exemplar of Justice | `until end of turn, that creature gets +2/+0, gains trample if it's red, and gains vigilance if it's white.` |
| Azula, Ruthless Firebender | `{2}{b}: until end of turn, ~ gets +1/+1 for each experience counter you have and gains menace.` |
| Azure Beastbinder | `if it's a creature, it also has base power and toughness 2/2 until your next turn.` |
| Balance of Power | `if target opponent has more cards in hand than you, draw cards equal to the difference.` |
| Ballroom Brawlers | `whenever ~ attacks, ~ and up to 1 other target creature you control both gain your choice of first strike or lifelink until end of turn.` |
| Belbe's Armor | `{x}, {t}: target creature gets -x/+x until end of turn.` |
| Belligerent Yearling | `whenever another dinosaur you control enters, you may have ~'s base power become equal to that creature's power until end of turn.` |
| Better Than One | `a person outside the game becomes your teammate.` |
| Black Dragon | `acid breath — when ~ enters, target creature an opponent controls gets -3/-3 until end of turn.` |
| Blademane Baku | `{1}, remove x ki counters from ~: for each counter removed, ~ gets +2/+0 until end of turn.` |
| Blades of Velis Vel | `up to 2 target creatures each get +2/+0 and gain all creature types until end of turn.` |
| Blessing of Belzenlok | `if it's legendary, it also gains lifelink until end of turn.` |
| Bloodlord of Vaasgoth | `whenever you cast a vampire creature spell, it gains bloodthirst 3.` |
| Blossoming Calm | `you gain hexproof until your next turn.` |
| Blue Dragon | `lightning breath — when ~ enters, until your next turn, target creature an opponent controls gets -3/-0, up to 1 other target creature gets -2/-0, and up to 1 other target creature gets -1/-0.` |
| Bogardan Dragonheart | `sacrifice another creature: until end of turn, ~ becomes a dragon with base power and toughness 4/4, flying, and haste.` |
| Bombur, Gentle Dreamer | `~ doesn't untap during your untap step unless you have an enduring story.` |
| Brink of Madness | `at the beginning of your upkeep, if you have no cards in hand, sacrifice ~ and target opponent discards their hand.` |
| Brutal Nightstalker | `when ~ enters, you may have target opponent discard a card.` |
| Cactusfolk Sureshot | `at the beginning of combat on your turn, other creatures you control with power 4 or greater gain trample and haste until end of turn.` |
| Canyon Vaulter | `whenever ~ saddles a mount or crews a vehicle during your main phase, that mount or vehicle gains flying until end of turn.` |
| Carnival Barker | `{t}: you have thirty seconds to laud a creature you control to any people outside the game.; until end of turn, that creature gains trample and haste and gets +x/+0, where x is the number of those people who applauded.` |
| Cast Through Time | `instant and sorcery spells you control have rebound.` |
| Cephalid Snitch | `sacrifice ~: target creature loses protection from black until end of turn.` |
| Chance for Glory | `creatures you control gain indestructible.` |
| Change of Plans | `you may have any number of them phase out.` |
| Chariot of the Sun | `{2}, {t}: until end of turn, target creature you control gains flying and has base toughness 1.` |
| Chief Engineer | `artifact spells you cast have convoke.` |
| Circle of the Moon Druid | `bear form — during your turn, ~ is a bear with base power and toughness 4/2.` |
| Control Win Condition | `~'s power and toughness are each equal to the number of turns you've taken this game.` |
| Crackling Spellslinger | `when ~ enters, if you cast it, the next instant or sorcery spell you cast this turn has storm.` |
| Crag Saurian | `whenever a source deals damage to ~, that source's controller gains control of ~.` |
| Cyclopean Titan | `when ~ dies, 2 target lands become swamps.` |
| Cylian Sunsinger | `{r}{g}{w}: ~ and each other creature with the same name as it get +3/+3 until end of turn.` |
| Damia, Sage of Stone | `at the beginning of your upkeep, if you have fewer than 7 cards in hand, draw cards equal to the difference.` |
| Dark Apostle | `{3}, {t}: the next noncreature spell you cast this turn has cascade.` |
| Dawn's Truce | `you and permanents you control gain hexproof until end of turn.; if the gift was promised, permanents you control also gain indestructible until end of turn.` |
| Deepwood Elder | `{x}{g}{g}, {t}, discard a card: x target lands become forests until end of turn.` |
| Defiling Tears | `until end of turn, target creature becomes black, gets +1/-1, and gains "{b}: regenerate ~."` |
| Devoted Paladin | `beacon of hope — when ~ enters, creatures you control get +1/+1 and gain vigilance until end of turn.` |
| Dion, Bahamut's Dominant // Bahamut, Warden of Light | `during your turn, ~ and other knights you control have flying.` |
| Dire Undercurrents | `whenever a blue creature you control enters, you may have target player draw a card.; whenever a black creature you control enters, you may have target player discard a card.` |
| Disciple of Kangee | `{u}, {t}: target creature gains flying and becomes blue until end of turn.` |
| Displaced Dinosaurs | `as a historic permanent you control enters, it becomes a 7/7 dinosaur creature in addition to its other types.` |
| Divine Intervention | `when you remove the last intervention counter from ~, the game is a draw.` |
| Doctor Octopus, Master Planner | `at the beginning of your end step, if you have fewer than 8 cards in hand, draw cards equal to the difference.` |
| Don & Raph, Hard Science | `whenever ~ attacks, the next noncreature spell you cast this turn has affinity for artifacts.` |
| Don't Move | `until your next turn, whenever a creature becomes tapped, destroy it.` |
| Doom's Time Platform | `if it doesn't have suspend, it gains suspend.` |
| Dormant Grove // Gnarled Grovestrider | `then if that creature has toughness 6 or greater, transform ~.` |
| Dragonsoul Knight | `{w}{u}{b}{r}{g}: until end of turn, ~ becomes a dragon, gets +5/+3, and gains flying and trample.` |
| Drana, Kalastria Bloodchief | `{x}{b}{b}: target creature gets -0/-x until end of turn and ~ gets +x/+0 until end of turn.` |
| Drop Bear | `~ has power and toughness each equal to the number of forests you control plus the number of bears you control.` |
| Duelist of the Mind | `~'s power is equal to the number of cards you've drawn this turn.` |
| Earthen Ally | `~ gets +1/+0 for each color among allies you control.` |
| Ebon Dragon | `when ~ enters, you may have target opponent discard a card.` |
| Echoing Echo | `target creature and all creatures that share a name with that creature gain echo {3} until the end of your next turn.` |
| Elda, Conjurer of Spectacle | `the first nonlegendary creature spell you cast each turn has demonstrate.` |
| Elder Land Wurm | `when ~ blocks, it loses defender.` |
| Eldest Dragon Highlander | `{w}{u}{b}{r}{g}: elder dragons you control get +7/+7 until end of turn.` |
| Eldrazi Mimic | `whenever another colorless creature you control enters, you may have ~'s base power and toughness become equal to that creature's power and toughness until end of turn.` |
| Elegant Entourage | `whenever another creature you control enters, target creature other than ~ gets +1/+1 and gains trample until end of turn.` |
| Elvish House Party | `~'s power and toughness are each equal to the current hour, using the 12-hour system.` |
| Embiggen | `target non-brushwagg creature gets +1/+1 for each supertype, card type, and subtype it has until end of turn.` |
| Emerin, Shivan Angel | `angels and dragons you control have flying, lifelink, ward 2, and "{r}: ~ gets +1/+0 until end of turn."` |
| Empty-Shrine Kannushi | `~ has protection from each color among permanents you control.` |
| Enemy of Enlightenment | `~ gets -1/-1 for each card in your opponents' hands.` |
| Energybending | `lands you control gain all basic land types until end of turn.` |
| Eon Frolicker | `until your next turn, you and planeswalkers you control gain protection from that player.` |
| Ersatz Gnomes | `{t}: target spell becomes colorless.` |
| Excavator | `{t}, sacrifice a basic land: target creature gains landwalk of each of the land types of the sacrificed land until end of turn.` |
| Exponential Growth | `double target creature's power x times until end of turn.` |
| Exuberant Wolfbear | `whenever ~ attacks, you may have the base power and toughness of target human you control become equal to ~'s power and toughness until end of turn.` |
| Fabled Path of Searo Point | `{w}{u}{b}{r}{g}, {t}: creatures you control gain landwalk until end of turn.` |
| Fear of Forgetting Names | `when ~ enters, target creature loses its name.` |
| Fendeep Summoner | `{t}: up to 2 target swamps each become 3/5 treefolk warrior creatures in addition to their other types until end of turn.` |
| Fists of Flame | `until end of turn, target creature gains trample and gets +1/+0 for each card you've drawn this turn.` |
| Flamekin Herald | `commander spells you cast have cascade.` |
| Flockchaser Phantom | `whenever ~ attacks, the next spell you cast this turn has convoke.` |
| Flowerfoot Swordmaster | `whenever ~ becomes the target of a spell or ability you control for the first time each turn, mice you control get +1/+0 until end of turn.` |
| Foraging Wickermaw | `~ becomes that color until end of turn.` |
| Fractured Loyalty | `whenever enchanted creature becomes the target of a spell or ability, that spell or ability's controller gains control of that creature.` |
| Full Bore | `if that creature was cast for its warp cost, it also gains trample and haste until end of turn.` |
| Furnace Oriflamme | `if you're on the mirran team, creatures you control have haste.; if you're on the phyrexian team, creatures you control have trample.` |
| Galion, Elvenking's Butler | `its base power and toughness become equal to ~'s power and toughness until end of turn.` |
| Gallant Fowlknight | `kithkin creatures you control also gain first strike until end of turn.` |
| Gargoyle Sentinel | `{3}: until end of turn, ~ loses defender and gains flying.` |
| Gearshift Ace | `whenever ~ crews a vehicle, that vehicle gains first strike until end of turn.` |
| Gen, Confider of Ages | `~ gets +1/+1 for each different year of release among other nontoken permanents you control.` |
| Geometric Weird | `at the beginning of each end step, you may have ~'s base power and toughness each become equal to the greatest number of spells and abilities from different sources that were on the stack simultaneously that turn.` |
| Getaway Glamer | `destroy target creature if no other creature has greater power.` |
| Ghazbán Ogress | `when ~ enters, if 1 player has won more magic games that day than any other player, that player gains control of ~.` |
| Gibbering Descent | `skip your upkeep step if you have no cards in hand.` |
| Gilded Light | `you gain shroud until end of turn.` |
| Gimli's Fury | `if it's legendary, it also gains trample until end of turn.` |
| Glamer Gifter | `until end of turn, that creature has base power and toughness 4/4 and gains all creature types.` |
| Glava, Five-Advents Mage | `whenever you cast a permanent spell with {x} in its mana cost or activate an ability with {x} in its activation cost that isn't a mana ability, you may have the value of x become 5.` |
| Graceful Antelope | `whenever ~ deals combat damage to a player, you may have target land become a plains until ~ leaves the battlefield.` |
| Grimlock, Dinobot Leader // Grimlock, Ferocious King | `dinosaurs, vehicles, and other transformers® creatures you control get +2/+0.; {2}, convert a transformers toy you own to its other mode: ~ becomes ~, ferocious king.` |
| Grimoire of the Dead | `they're black zombies in addition to their other colors and types.` |
| Grizzlegom, Hurloon Hero | `a deck with this commander can have any land cards.` |
| Gruul Spellbreaker | `during your turn, you and ~ have hexproof.` |
| Guardian of the Ages | `when a creature attacks you or a planeswalker you control, if ~ has defender, it loses defender and gains trample.` |
| Guidelight Matrix | `{2}, {t}: target mount you control becomes saddled until end of turn.` |
| Gustrider Exuberant | `sacrifice ~: creatures you control with power 5 or greater gain flying until end of turn.` |
| Hag Hedge-Mage | `when ~ enters, if you control 2 or more swamps, you may have target player discard a card.` |
| Halfdane | `at the beginning of your upkeep, ~'s base power and toughness become equal to the power and toughness of target creature other than ~ until the end of your next upkeep.` |
| Hammerheim | `{t}: target creature loses all landwalk abilities until end of turn.` |
| Hellcat, Undying Vigilante | `it loses all abilities and gains haste.` |
| Heroic Charge | `if this spell was kicked, those creatures also gain trample until end of turn.` |
| Heroic Reinforcements | `until end of turn, creatures you control get +1/+1 and gain haste.` |
| Hollowsage | `whenever ~ becomes untapped, you may have target player discard a card.` |
| Homarid Warrior | `{u}: ~ gains shroud until end of turn and doesn't untap during your next untap step.` |
| Huge Truck | `whenever another creature you control becomes the target of a backup ability, ~ permanently gains all of the backup abilities shared this way.` |
| Hunting Velociraptor | `dinosaur spells you cast have prowl {2}{r}.` |
| Hydra's Impenetrable Hide | `each head gains indestructible until the end of the hydra's next turn.` |
| Icatian Skirmishers | `whenever ~ attacks, all creatures banded with it gain first strike until end of turn.` |
| Invasion of Muraganda // Primordial Plasm | `at the beginning of combat on your turn, another target creature gets +2/+2 and loses all abilities until end of turn.` |
| Invasion of Segovia // Caetus, Sea Tyrant of Segovia | `noncreature spells you cast have convoke.` |
| Ironheart, Clever Champion | `noncreature spells you cast have improvise.` |
| Iymrith, Desert Doom | `then if you have fewer than 3 cards in hand, draw cards equal to the difference.` |
| Jaxis, the Troublemaker | `it gains haste and "when ~ dies, draw a card." sacrifice it at the beginning of the next end step.` |
| Jin Sakai, Ghost of Tsushima | `standoff — it gains double strike until end of turn.` |
| Jodah's Avenger | `{0}: until end of turn, ~ gets -1/-1 and gains your choice of double strike, protection from red, vigilance, or shadow.` |
| Joint Assault | `if it's paired with a creature, that creature also gets +2/+2 until end of turn.` |
| Judith, Carnage Connoisseur | `that spell gains deathtouch and lifelink.` |
| Junkyard Genius | `{1}{b}{r}, sacrifice another creature or artifact: until end of turn, other creatures you control get +1/+0 and gain menace and haste.` |
| Kellan, Planar Trailblazer | `{2}{r}: if ~ is a detective, it becomes a 3/2 human faerie rogue and gains double strike.` |
| Kinscaer Harpoonist | `whenever ~ attacks, you may have target creature lose flying until end of turn.` |
| Kitsune Ace | `that vehicle gains first strike until end of turn.` |
| Knight of the Widget | `~'s power and toughness are each equal to the number of order of the widget watermarks among permanents you control.` |
| Kodama of the Center Tree | `~ has soulshift x, where x is the number of spirits you control.` |
| Kolodin, Triumph Caster | `whenever a mount you control enters, it becomes saddled until end of turn.` |
| Krang, Master Mind | `when ~ enters, if you have fewer than 4 cards in hand, draw cards equal to the difference.` |
| Lazotep Plating | `you and permanents you control gain hexproof until end of turn.` |
| Legion Leadership // Legion Stronghold | `double target creature's power and it gains first strike until end of turn.` |
| Lena, Selfless Champion | `sacrifice ~: creatures you control with power less than ~'s power gain indestructible until end of turn.` |
| Liliana of the Dark Realms | `−3: target creature gets +x/+x or -x/-x until end of turn, where x is the number of swamps you control.` |
| Lizard, Connors's Curse | `~ formula — when ~ enters, up to 1 other target creature loses all abilities and becomes a green ~ creature with base power and toughness 4/4.` |
| Lo and Li, Twin Tutors | `noble creatures you control and lesson spells you control have lifelink.` |
| M'Baku, Jabari Chieftain | `whenever a creature attacks 1 of your opponents, if that player is the monarch, that creature gets +1/+1 and gains trample until end of turn.` |
| Maelstrom Nexus | `the first spell you cast each turn has cascade.` |
| Magewright's Stone | `{1}, {t}: untap target creature that has an activated ability with {t} in its cost.` |
| Magnigoth Treefolk | `for each basic land type among lands you control, ~ has landwalk of that type.` |
| Marvin, Murderous Mimic | `~ has all activated abilities of creatures you control that don't have the same name as ~.` |
| Mass Diminish | `until your next turn, creatures target player controls have base power and toughness 1/1.` |
| Master of Winds | `whenever you cast an instant, sorcery, or wizard spell, you may have ~'s base power and toughness become 4/1 or 1/4 until end of turn.` |
| Meatsqueak, Hoard Lord | `for every 7 foods you control, squirrels you control get +3/+3.` |
| Meddle | `if target spell has only 1 target and that target is a creature, change that spell's target to another creature.` |
| Memnarchitect | `spells you cast have affinity for artifact creatures that weren't originally artifact creatures.` |
| Mercurial Transformation | `target nonland permanent loses all abilities and becomes your choice of a blue frog creature with base power and toughness 1/1 or a blue octopus creature with base power and toughness 4/4 until end of turn.` |
| Mesa Chicken | `stand up, flap your arms, cluck like a chicken: ~ gains flying until end of turn.` |
| Minsc, Beloved Ranger | `{x}: until end of turn, target creature you control has base power and toughness x/x and becomes a giant in addition to its other types.` |
| Minthara, Merciless Soul | `~ has ward {x}, where x is the number of experience counters you have.` |
| Mirror Entity | `{x}: until end of turn, creatures you control have base power and toughness x/x and gain all creature types.` |
| Mist Dragon | `{0}: ~ gains flying.; {0}: ~ loses flying.` |
| Mizzium Tank | `whenever you cast a noncreature spell, ~ becomes an artifact creature and gets +1/+1 until end of turn.` |
| Molten Disaster | `if this spell was kicked, it has split second.` |
| Monoist Circuit-Feeder | `when ~ enters, until end of turn, target creature you control gets +x/+0 and target creature an opponent controls gets -0/-x, where x is the number of artifacts you control.` |
| Moon Girl and Devil Dinosaur | `whenever you draw your second card each turn, until end of turn, ~'s base power and toughness become 6/6 and they gain trample.` |
| Ms. Marvel, Kamala Khan | `until end of turn, ~ gains "~'s base power is equal to the number of cards in your hand."` |
| Mycosynth Golem | `artifact creature spells you cast have affinity for artifacts.` |
| Mythos of Nethroi | `destroy target nonland permanent if it's a creature or if {g}{w} was spent to cast this spell.` |
| Mzed, Mercenary Leader | `if ~ is on the battlefield or in your command zone and your deck's color identity is mono-red, creatures you control have haste.` |
| Nameless Inversion | `target creature gets +3/-3 and loses all creature types until end of turn.` |
| Nazgûl | `a deck can have up to 9 cards named ~.` |
| Neurok Transmuter | `{u}: until end of turn, target artifact creature becomes blue and isn't an artifact.` |
| Nightcreep | `all creatures become black and all lands become swamps until end of turn.` |
| Nissa, Worldwaker | `those lands become 4/4 elemental creatures with trample.; they're still lands.` |
| Oko, Lorwyn Liege // Oko, Shadowmoor Scion | `+2: up to 1 target creature gains all creature types.` |
| Otherworldly Escort | `it's a spirit detective.` |
| Paladin Danse, Steel Maverick | `exile ~: each creature you control that's an artifact or human gains indestructible until end of turn.` |
| Paragon of the Amesha | `{w}{u}{b}{r}{g}: until end of turn, ~ becomes an angel, gets +3/+3, and gains flying and lifelink.` |
| Peri Brown | `the first historic spell you cast each turn has convoke.` |
| Phantasmal Form | `up to 2 target creatures each have base power and toughness 3/3, gain flying, and become blue illusions in addition to their other colors and types until end of turn.` |
| Phyrexian Splicer | `{2}, {t}, choose flying, first strike, trample, or shadow: until end of turn, target creature with the chosen ability loses it and another target creature gains it.` |
| Prismatic Dragon | `during your upkeep, ~ becomes a random color permanently.; {2}: ~ becomes a random color permanently.` |
| PuPu UFO | `{3}: until end of turn, ~'s base power becomes equal to the number of towns you control.` |
| Quandrix, the Proof | `instant and sorcery spells you cast from your hand have cascade.` |
| Quicksilver Dragon | `{u}: if target spell has only 1 target and that target is ~, change that spell's target to another creature.` |
| Rabid Attack | `until end of turn, any number of target creatures you control each get +1/+0 and gain "when ~ dies, draw a card."` |
| Ral's Staticaster | `whenever ~ attacks, if you control a ral planeswalker, ~ gets +1/+0 for each card in your hand until end of turn.` |
| Rammas Echor, Ancient Shield | `at the beginning of combat on your turn, creatures you control with defender gain exalted until end of turn.` |
| Rapid Fire | `if it doesn't have rampage, that creature gains rampage 2 until end of turn.` |
| Razorgrass Invoker | `{8}: ~ and up to 1 other target creature each get +3/+3 until end of turn.` |
| Reckless Velocitaur | `whenever ~ saddles a mount or crews a vehicle during your main phase, that mount or vehicle gets +2/+0 and gains trample until end of turn.` |
| Riptide Mangler | `{1}{u}: ~'s base power becomes equal to target creature's power.` |
| Rise of the Hobgoblins | `{r/w}: red creatures and white creatures you control gain first strike until end of turn.` |
| Robaran Mercenaries | `~ has all activated abilities of all legendary creatures you control.` |
| Rookie Mistake | `target creature gets +0/+2 and another target creature gets -2/-0 until end of turn.` |
| Run Wild | `until end of turn, target creature gains trample and "{g}: regenerate ~."` |
| S.N.O.T. | `you may have ~ enter stuck to another creature named ~ if you do, all those creatures form a single creature.; ~'s power and toughness are each equal to the square of the number of cards named ~ stuck together to form it.` |
| Sami, Wildcat Captain | `spells you cast have affinity for artifacts.` |
| Samut, Tyrant of Naktamun | `instant and sorcery spells you control have split second.` |
| Sanctified Charge | `white creatures you control also gain first strike until end of turn.` |
| Sarah's Wings | `target creature or player gains flying until end of turn.` |
| Savage Alliance | `creatures target player controls gain trample until end of turn.` |
| Scalpelexis | `if 2 or more of those cards have the same name, repeat this process.` |
| Scuttling Sentinel | `until end of turn, that creature becomes a blue crab in addition to its other types and gains hexproof.` |
| Seluma, Light of Aysen | `a deck with this commander can have angel cards of any color identity and any basic land cards.` |
| Sensei Golden-Tail | `that creature gains bushido 1 and becomes a samurai in addition to its other creature types.` |
| Serene Sleuth | `then each creature you control is no longer goaded.` |
| Seven Dwarves | `a deck can have up to 7 cards named ~.` |
| Shadow Puppeteers | `whenever a creature you control with flying attacks, you may have it become a red dragon with base power and toughness 4/4 in addition to its other colors and types until end of turn.` |
| Shadow of the Second Sun | `at the beginning of each of enchanted player's postcombat main phases, there is an additional beginning phase after this phase.` |
| Shape Stealer | `whenever ~ blocks or becomes blocked by a creature, ~'s base power and toughness become equal to that creature's power and toughness until end of turn.` |
| Shaper Parasite | `when ~ is turned face up, target creature gets +2/-2 or -2/+2 until end of turn.` |
| Shay Cormac | `{1}: permanents your opponents control lose hexproof, indestructible, protection, shroud, and ward until end of turn.` |
| Sigarda, Heron's Grace | `you and humans you control have hexproof.` |
| Sigil Blessing | `target creature you control gets +3/+3 and other creatures you control get +1/+1 until end of turn.` |
| Silumgar Scavenger | `it gains haste until end of turn if it exploited that creature.` |
| Sita Varma, Masked Racer | `then you may have the base power and toughness of each other creature you control become equal to ~'s power until end of turn.` |
| Skittish Valesk | `if you lose the flip, turn ~ face down.` |
| Skulduggery | `target creature you control gets +1/+1 and target creature an opponent controls gets -1/-1 until end of turn.` |
| Skulking Killer | `when ~ enters, target creature an opponent controls gets -2/-2 until end of turn if that opponent controls no other creatures.` |
| Slab Hammer | `if you do, the creature gets +2/+2 until end of turn.` |
| Slavering Nulls | `whenever ~ deals combat damage to a player, if you control a swamp, you may have that player discard a card.` |
| Sloppity Bilepiper | `{2}, {t}, sacrifice a creature: the next creature spell you cast this turn has cascade.` |
| Smoldering Stagecoach | `whenever ~ attacks, the next instant spell and the next sorcery spell you cast this turn each have cascade.` |
| Sokenzan Renegade | `at the beginning of your upkeep, if a player has more cards in hand than each other player, the player who has the most cards in hand gains control of ~.` |
| Sparkspitter | `it has trample, haste, and "at the beginning of the end step, sacrifice ~."` |
| Speedway Fanatic | `whenever ~ crews a vehicle, that vehicle gains haste until end of turn.` |
| Sphinx of the Second Sun | `at the beginning of each of your postcombat main phases, there is an additional beginning phase after this phase.` |
| Starke of Rath | `that permanent's controller gains control of ~.` |
| Stegron the Dinosaur Man | `{1}{r}, discard this card: until end of turn, target creature you control gets +3/+1 and becomes a dinosaur in addition to its other types.` |
| Stone Giant | `{t}: target creature you control with toughness less than ~'s power gains flying until end of turn.` |
| Storm, Force of Nature | `whenever ~ deals combat damage to a player, the next instant or sorcery spell you cast this turn has storm.` |
| Strider, Ranger of the North | `then if that creature has power 4 or greater, it gains first strike until end of turn.` |
| Subgoyf | `~'s power and toughness are each equal to the number of different subtypes other than creature types among cards in all graveyards and its toughness is equal to that number plus 1.` |
| Supersize | `target creature gets +3½/+3½ until end of turn.` |
| Suspend | `if it doesn't have suspend, it gains suspend.` |
| Swarm Surge | `colorless creatures you control also gain first strike until end of turn.` |
| Sygg's Command | `creatures target player controls gain lifelink until end of turn.` |
| Symbiote Spider-Man | `it gains this card's other abilities.` |
| TARDIS | `whenever ~ attacks, if you control a time lord, the next spell you cast this turn has cascade and you may planeswalk.` |
| Tangletrove Kelp | `at the beginning of each combat, other clues you control become 6/6 plant creatures in addition to their other types until end of turn.` |
| Temur Battle Rage | `that creature also gains trample until end of turn if you control a creature with power 4 or greater.` |
| Teval, Arbiter of Virtue | `spells you cast have delve.` |
| The Fantasticar | `whenever you cast a noncreature spell, you may have ~ become an artifact creature until end of turn.` |
| The First Sliver | `sliver spells you cast have cascade.` |
| The Judge of Height | `~ gets +1/+0 for each creature on the battlefield that it's taller than.` |
| The Magical City, New | `{4}: ~ becomes a 1/1 white, blue, and red human artist creature until end of turn.` |
| The Sixth Seraph | `artifact spells you cast have demonstrate.` |
| The Spear of Leonidas | `bull rush — it gains double strike until end of turn.` |
| The Stasis Coffin | `{2}, {t}, exile ~: you gain protection from everything until your next turn.` |
| The Swamp Kitten | `land creatures and/or creatures you control with menace get +1/+1.; at the beginning of combat on your turn, target swamp you control becomes a 0/0 black land creature and gains menace.; it's still a land.` |
| The Ten Rings | `at the beginning of your end step, if you have fewer than 10 cards in hand, draw cards equal to the difference.` |
| Thermal Flux | `target nonsnow permanent becomes snow until end of turn.; target snow permanent isn't snow until end of turn.` |
| Thoughtbound Primoc | `at the beginning of your upkeep, if a player controls more wizards than each other player, the player who controls the most wizards gains control of ~.` |
| Thran Forge | `{2}: until end of turn, target nonartifact creature gets +1/+0 and becomes an artifact in addition to its other types.` |
| Thrumming Stone | `spells you cast have ripple 4.` |
| Tifa's Limit Break | `somersault — {0} — target creature gets +2/+2 until end of turn.; meteor strikes — {2} — double target creature's power and toughness until end of turn.; final heaven — {6}{g} — triple target creature's power and toughness until end of turn.` |
| Toolcraft Exemplar | `if you control 3 or more artifacts, it also gains first strike until end of turn.` |
| Toph, Earthbending Master | `whenever you attack, earthbend x, where x is the number of experience counters you have.` |
| Traitor's Clutch | `target creature gets +1/+0, becomes black, and gains shadow until end of turn.` |
| Tsagan, Raider Warlord | `max speed — ~ has deathtouch and other creatures you control have first strike.` |
| Tundra Kavu | `{t}: target land becomes a plains or an island until end of turn.` |
| Unclaimed Cat | `if you're on the mirran team, ~ has lifelink.; if you're on the phyrexian team, ~ has toxic 1.` |
| Unruly Krasis | `whenever ~ attacks, you may have the base power and toughness of another target creature you control become x/x until end of turn, where x is ~'s power.` |
| Untap, Upkeep, Draw | `after this phase, there is an additional untap step.; after this phase, there is an additional upkeep step.; after this phase, there is an additional draw step.` |
| Ursine Champion | `{5}{g}: ~ gets +3/+3 and becomes a bear berserker until end of turn.` |
| Valko Indorian | `a deck with this commander can have phyrexian cards of any color identity and any basic land cards.` |
| Veteran Motorist | `whenever ~ crews a vehicle, that vehicle gets +1/+1 until end of turn.` |
| Veteran's Voice | `tap enchanted creature: target creature other than the creature tapped this way gets +2/+1 until end of turn.` |
| Vhati il-Dal | `{t}: until end of turn, target creature has base power 1 or base toughness 1.` |
| Vihaan, Goldwaker | `at the beginning of combat on your turn, you may have treasures you control become 3/3 construct assassin artifact creatures in addition to their other types until end of turn.` |
| Viridescent Wisps | `target creature becomes green and gets +1/+0 until end of turn.` |
| Walker of the Wastes | `~ gets +1/+1 for each land you control named wastes.` |
| Walking Sponge | `{t}: target creature loses your choice of flying, first strike, or trample until end of turn.` |
| Wall of Fortune | `you may tap an untapped wall you control to have any player reroll a die that player rolled.` |
| Wand of Orcus | `whenever equipped creature attacks or blocks, it and zombies you control gain deathtouch until end of turn.` |
| Wand of the Worldsoul | `{t}: the next spell you cast this turn has convoke.` |
| Wargling | `whenever ~ attacks while you control a creature with power 4 or greater, until end of turn, ~ gets +1/+0 and creatures you control gain trample.` |
| We Ride at Dawn | `legendary creature spells you cast have convoke.` |
| Weed-Pruner Poplar | `at the beginning of your upkeep, target creature other than ~ gets -1/-1 until end of turn.` |
| Whispering Specter | `if you do, that player discards a card for each poison counter they have.` |
| Wild Mammoth | `at the beginning of your upkeep, if a player controls more creatures than each other player, the player who controls the most creatures gains control of ~.` |
| Wishful Merfolk | `{1}{u}: ~ loses defender and becomes a human until end of turn.` |
| Wispdrinker Vampire | `{5}{w}{b}: creatures you control with power 2 or less gain deathtouch and lifelink until end of turn.` |
| Witherbloom, the Balancer | `instant and sorcery spells you cast have affinity for creatures.` |
| Xathrid Slyblade | `{3}{b}: until end of turn, ~ loses hexproof and gains first strike and deathtouch.` |
| Xu-Ifit, Osteoharmonist | `it's a skeleton in addition to its other types and has no abilities.` |
| Yixlid Jailer | `cards in graveyards lose all abilities.` |
| Zirilan of the Claw | `that dragon gains haste until end of turn.` |

### Cast-permission and alternative-cost residue (PAR-299 close, PARSER_VERSION 1126)

Cards open on `P2 Zauber-Erlaubnis und Alternativkosten` on the v1126 full-pool scan (`find_fragments.py --all-cards --axes`); no template, body or wording family is shared by 3 or more only-cards with one shared primitive. The annotated rows are this ticket's named leftovers, some of which also have sentences in other packages. Re-check with `parser_probe.py blocked` before hand-authoring.

| Card | Gap | Notes |
| --- | --- | --- |
| Mana Cache | any-player activation of a mana ability | the mana-payment planner can't reach another player's permanents (RULE 605) |
| Omnipresence | free cast bounded by a dynamic mana value | the standing free cast only takes fixed bounds |
| Wiretapping | trigger head "first card you draw during each of your draw steps" | the payoff parses since v1126 |
| Anrakyr the Traveller, Bismuth Mindrender, Eye of Duskmantle, Gwenom, Remorseless, Primal Prayers, Valgavoth, Terror Eater | life-payment cast rider on another window | each window is different (surveilled this turn, opponent's library, ...) |
| Forge Anew, Thick-Skinned Goblin | "rather than pay <kind> cost" for echo / instant-speed equip | cost kinds outside the v1125 zero-cost reduction |
| Disrupting Shoal, Foil, Heartless Conscription, Land Grant, Null Summoner, Remodel, Shining Shoal, Spinning Darkness, Stalwart Valkyrie, Tinybones, the Pickpocket | alternative-cost and spend-mana singles | share-an-artist condition, pitch two cards, reveal no lands, creature died this turn; the Shoals' effects stay open |
| Cobra Trap, Kaervek, the Punisher, Lara Croft, Tomb Raider, Massimo, the Magician, Refraction Trap, Winged Portent | named backlog leftovers | Cobra Trap needs the destroying source's controller on DESTROY; Refraction Trap's body; Winged Portent's cleave bracket; Kaervek / Lara Croft / Massimo singletons |
| Brokkos, Apex of Forever, Demilich, Detective's Phoenix, Ebondeath, Dracolich, Eelectrocute, Glimpse the Cosmos, Risen Executioner, Scourge of Nel Toth, Sproutback Trudge, Squee, Dubious Monarch, Timeline Culler, Undead Sprinter, Worldheart Phoenix | self graveyard-cast with a distinct rider | mutate / bestow / warp use, alternative-cost permission, died-this-turn and die-roll conditions, scaled cost |
| Backstreet Bruiser, Dragon Hunter, Expedition Lookout, Novice Knight, Street Savvy, Surveillance Phantasm, The Pride of Hull Clade | "as though" combat permissions with a distinct condition | P/T compound, block Dragons as though reach, four different defender conditions |
| Counterlash, Fiend of the Shadows, Five-Finger Discount, Grolnok, the Omnivore, Haldan, Avid Arcanist, Nathan Drake, Treasure Hunter, Norin, Swift Survivalist, Oath of Nissa, Reinterpret, Silent-Blade Oni, Zask, Skittering Swarmlord | play/cast permissions over distinct pools and predicates | no two share an antecedent |

#### Remaining cards open only on this package (v1126 full-pool scan)

132 cards had every open sentence in this package at v1126; 41 of them are annotated above, the other 91 follow with their open sentences. The 335 cards that also need another package are not listed.

| Card | Open sentence(s) |
| --- | --- |
| Abstruse Appropriation | `you may cast that card for as long as it remains exiled, and you may spend colorless mana as though it were mana of any color to cast that spell.` |
| Autumn Willow | `{g}: until end of turn, ~ can be the target of spells and abilities controlled by target player as though it didn't have shroud.` |
| Bin Chicken | `you may treat food tokens as though they were junk tokens and vice versa.` |
| Biomancer's Familiar | `{t}: the next time target creature adapts this turn, it adapts as though it had no +1/+1 counters on it.` |
| Brazen Cannonade | `until end of combat on your next turn, you may play that card.` |
| Case of the Locked Hothouse | `solved — you may look at the top card of your library any time, and you may play lands and cast creature and enchantment spells from the top of your library.` |
| Caves of Chaos Adventurer | `if you've completed a dungeon, you may play that card this turn without paying its mana cost.; otherwise, you may play that card this turn.` |
| Cemetery Illuminator | `once each turn, you may cast a spell from the top of your library if it shares a card type with a card exiled with ~.` |
| Chandra, Dressed to Kill | `you may cast red spells from among them this turn.` |
| Chandra, Flame's Catalyst | `until end of turn, you may cast spells from your hand without paying their mana costs.` |
| Chandra, Hope's Beacon | `until the end of your next turn, you may cast an instant or sorcery spell from among those exiled cards.` |
| Coram, the Undertaker | `during each of your turns, you may play a land and cast a spell from among cards in graveyards that were put there from libraries this turn.` |
| Counterpoint | `you may cast a creature, instant, sorcery, or planeswalker spell from your graveyard with mana value less than or equal to that spell's mana value without paying its mana cost.` |
| Daredevil, Man Without Fear | `you may play that card this turn.` |
| Dawnhand Dissident | `during your turn, you may cast creature spells from among cards you own exiled with ~ by removing 3 counters from among creatures you control in addition to paying their other costs.` |
| Detention Vortex | `only your opponents may activate this ability and only as a sorcery.` |
| Dream Halls | `rather than pay the mana cost for a spell, its controller may discard a card that shares a color with that spell.` |
| Elkin Bottle | `until the beginning of your next upkeep, you may play that card.` |
| Elvish Refueler | `during your turn, as long as you haven't activated an exhaust ability this turn, you may activate exhaust abilities as though they haven't been activated.` |
| Falco Spara, Pactweaver | `you may cast spells from the top of your library by removing a counter from a creature you control in addition to paying their other costs.` |
| Form of the Mulldrifter | `you may cast creature cards from your hand as though they were the card mulldrifter.` |
| Founding the Third Path | `i — you may cast an instant or sorcery spell with mana value 1 or 2 from your hand without paying its mana cost.` |
| Frenzied Saddlebrute | `all creatures can attack your opponents and planeswalkers your opponents control as though those creatures had haste.` |
| Frontier Explorer | `{3}, {t}: until end of turn, you may play 1 basic plains card from outside the game.` |
| Galvanoth | `you may cast it without paying its mana cost if it's an instant or sorcery spell.` |
| Geode Golem | `whenever ~ deals combat damage to a player, you may cast your commander from the command zone without paying its mana cost.` |
| Giant Ox | `~ crews vehicles using its toughness rather than its power.` |
| Harness the Storm | `whenever you cast an instant or sorcery spell from your hand, you may cast target card with the same name as that spell from your graveyard.` |
| Heart of Kiran | `you may remove a loyalty counter from a planeswalker you control rather than pay ~'s crew cost.` |
| Htbr, Racetrack Referee | `players can't cast spells by paying alternative costs or without paying their mana costs.` |
| Indomitable Might | `enchanted creature's controller may have it assign its combat damage as though it weren't blocked.` |
| Instill Energy | `enchanted creature can attack as though it had haste.` |
| Interface Ace | `~ saddles mounts and crews vehicles using its toughness rather than its power.` |
| Ixhel, Scion of Atraxa | `you may look at and play those cards for as long as they remain exiled, and you may spend mana as though it were mana of any color to cast those spells.` |
| Jace's Machinations | `you may activate loyalty abilities of jace planeswalkers you control on any player's turn any time you could cast an instant until end of turn.` |
| Kagha, Shadow Archdruid | `once during each of your turns, you may play a land or cast a permanent spell from among cards in your graveyard that were put there from your library this turn.` |
| Kaho, Minamo Historian | `{x}, {t}: you may cast a spell with mana value x from among cards exiled with ~ without paying its mana cost.` |
| Leonin Shikari | `you may activate equip abilities any time you could cast an instant.` |
| Liesa, Shroud of Dusk | `rather than pay {2} for each previous time you've cast this spell from the command zone this game, pay 2 life that many times.` |
| Lila, Hospitality Hostess | `you may cast common spells from the top of your library.` |
| Loot, the Anomaly | `if ~'s power is negative, it assigns combat damage as though its power were positive.` |
| Malcolm, Alluring Scoundrel | `if there are 4 or more chorus counters on ~, you may cast the discarded card without paying its mana cost.` |
| Maralen, Fae Ascendant | `once each turn, you may cast a spell with mana value less than or equal to the number of elves and faeries you control from among cards exiled with ~ this turn without paying its mana cost.` |
| Marshland Bloodcaster | `{1}{b}, {t}: rather than pay the mana cost of the next spell you cast this turn, you may pay life equal to that spell's mana value.` |
| Masako the Humorless | `tapped creatures you control can block as though they were untapped.` |
| Memory Vessel | `until your next turn, players may play cards they exiled this way, and they can't play cards from their hand.` |
| Mindclaw Shaman | `you may cast an instant or sorcery spell from among those cards without paying its mana cost.` |
| Mindleech Mass | `if you do, you may cast a spell from among those cards without paying its mana cost.` |
| Monk Class | `for as long as it remains exiled, it has "you may cast this card from exile as long as you've cast another spell this turn."` |
| Narod, the Beige Flower | `each creature assigns combat damage equal to its mana value rather than its power.` |
| Nivix, Aerie of the Firemind | `until your next turn, you may cast it if it's an instant or sorcery spell.` |
| North Star | `{4}, {t}: for 1 spell this turn, you may spend mana as though it were mana of any type to pay that spell's mana cost.` |
| Oath of Teferi | `you may activate the loyalty abilities of planeswalkers you control twice each turn rather than only once.` |
| Once Upon a Time | `if this spell is the first spell you've cast this game, you may cast it without paying its mana cost.` |
| Outmaneuver | `x target blocked creatures assign their combat damage this turn as though they weren't blocked.` |
| Panglacial Wurm | `while you're searching your library, you may cast this card from your library.` |
| Phyrexian Unlife | `as long as you have 0 or less life, all damage is dealt to you as though its source had infect.` |
| Planetarium of Wan Shi Tong | `you may cast that card without paying its mana cost.` |
| Playtest Wish | `you may play a playtest card you own from outside the game this turn, and mana of any type can be spent to cast it.` |
| Possibility Technician | `for as long as that card remains exiled, you may play it if you control a kavu.` |
| Predatory Focus | `you may have creatures you control assign their combat damage this turn as though they weren't blocked.` |
| Prison Barricade | `if ~ was kicked, it enters with a +1/+1 counter on it and with "~ can attack as though it didn't have defender."` |
| Radha, Heart of Keld | `you may look at the top card of your library any time, and you may play lands from the top of your library.` |
| Raphael, Most Attitude | `whenever ~ attacks, until end of turn, you may play a card exiled with ~.` |
| Rat in the Hat | `{t}, sacrifice ~: until end of turn, you may cast target creature card that has a hat from your graveyard.` |
| Raul, Trouble Shooter | `once during each of your turns, you may cast a spell from among cards in your graveyard that were milled this turn.` |
| Release to the Wind | `for as long as that card remains exiled, its owner may cast it without paying its mana cost.` |
| Ring Out | `whenever an opponent casts a spell named sol ring, if ~ is in your library, you may search you library for ~, and cast it without paying its mana cost targeting that sol ring, then shuffle.` |
| Serpent's Soul-Jar | `{t}, pay 2 life: until end of turn, you may cast a creature spell from among cards exiled with ~.` |
| Shadow of the Enemy | `you may cast spells from among those cards for as long as they remain exiled, and mana of any type can be spent to cast them.` |
| Siege Behemoth | `as long as ~ is attacking, for each creature you control, you may have that creature assign its combat damage as though it weren't blocked.` |
| Skyclave Shade | `whenever a land you control enters, if this card is in your graveyard and it's your turn, you may cast it from your graveyard this turn.` |
| Spawnsire of Ulamog | `{20}: cast any number of eldrazi spells from among cards you own outside the game without paying their mana costs.` |
| Sunglasses of Urza | `you may spend white mana as though it were red mana.` |
| Superior Foes of Spider-Man | `if you do, you may play that card until you exile another card with ~.` |
| Tapestry Warden | `each creature you control with toughness greater than its power stations permanents using its toughness rather than its power.` |
| The Belligerent | `until end of turn, you may look at the top card of your library any time, and you may play lands and cast spells from the top of your library.` |
| The Colossal Dreadmaw | `you may cast creature cards from your hand as though they were the card colossal dreadmaw.` |
| The Face of Boe | `{t}: you may cast a spell with suspend from your hand.; if you do, pay its suspend cost rather than its mana cost.` |
| The Lunar Whale | `as long as ~ attacked this turn, you may play the top card of your library.` |
| The Multiplayer Nitpickers | `treat your effects that scale off of "players" or "opponents" as though there were 1 more.` |
| Triple Triad | `until end of turn, you may play the card you own exiled this way and each other card exiled this way with lesser mana value than it without paying their mana costs.` |
| Twinning Glass | `{1}, {t}: you may cast a spell from your hand without paying its mana cost if it has the same name as a spell that was cast this turn.` |
| Unstable Amulet | `you may play it until you exile another card with ~.` |
| Urza Assembles the Titans | `iii — you may activate the loyalty abilities of planeswalkers you control twice this turn rather than only once.` |
| Weftwalking | `the first spell each player casts during each of their turns may be cast without paying its mana cost.` |
| West Coast Expansion | `if x is 5 or more, you may cast a hero spell from your hand without paying its mana cost.` |
| Whispersteel Dagger | `whenever equipped creature deals combat damage to a player, you may cast a creature spell from that player's graveyard this turn, and you may spend mana as though it were mana of any color to cast that spell.` |
| Wish | `you may play a card you own from outside the game this turn.` |
| Xanathar, Guild Kingpin | `until end of turn, that player can't cast spells, you may look at the top card of their library any time, you may play the top card of their library, and you may spend mana as though it were mana of any color to cast spells this way.` |
| Zilortha, Strength Incarnate | `lethal damage dealt to creatures you control is determined by their power rather than their toughness.` |

### Token and copy residue (PAR-297 close, PARSER_VERSION 1122)

Cards open on `P2 Spielsteine` or `P2 Kopie` on the v1122 full-pool scan (`find_fragments.py --all-cards --axes`); no clause template, body or leading wording is shared by 3 or more only-cards with one referent (the five "create a token that's a copy of ..." only-cards name five different sources). The annotated rows are this ticket's named leftovers, some of which also have sentences in other packages. Re-check with `parser_probe.py blocked` before hand-authoring.

| Card | Gap | Notes |
| --- | --- | --- |
| Brimaz, King of Oreskos | token "that's blocking that creature" | needs a blocking-entry primitive (RULE 509) |
| Become Brutes, Twisted Sewer-Witch | Role created in a per-creature loop with a different body | Asinine Antics' loop landed in v1120; these differ in the loop body |
| Garruk's Lost Wolf // Hey, Has Anyone Seen Garruk?, Questing Cosplayer, Ratatwotwo | Questing, Huntsman and Chef Roles | not predefined in CR 111.10, so no token text |
| Chainer's Torment, Murgish Cemetery, Ooze Flux, Profane Transfusion, Quartzwood Crasher, Reign of the Pit, Rootwire Amalgam, Stitcher Geralf, Wurmquake | X/X token whose X definition is not read | half a life total, random 2-6, damage dealt, sacrificed power ... |
| Show of Confidence, Storm of Forms, Thousand-Year Storm | storm-shaped copy counts | spells cast before this one this turn |
| Arna Kennerüd, Skycaptain, Calix, Guided by Fate, Grub, Storied Matriarch // Grub, Notorious Auntie, Imperial Mask, Kylem All-Star, March of Progress, Mirror Match, Orvar, the All-Form, Shelob, Child of Ungoliant, The Dogronmaster, The Wizardly Barge, Vesuvan Duplimancy, Welcome to Mini-apolis | token copy with a distinct referent | each names its copy source differently; Welcome to Mini-apolis copies the cast spell and stays closed on purpose |
| Deepfathom Echo, Infinite Reflection, Masterful Replication, Mindlink Mech, Mirror of the Forebears, Mirrorform, Mirrorweave, Permeating Mass, Sakashima's Will, The Everflowing Well // The Myriad Pools | "becomes a copy" leftovers | modal, group-onto-target, permanent-copy or chosen-source forms |
| Jackal, Genius Geneticist, The Clone Saga | spell copy "isn't legendary" with another head | cast with mana value equal to power / delayed "when you next cast" |
| Overlord of the Hauntwoods, Replicating Ring, Smoke Spirits' Aid, Spaghetti Junction, Toggo, Goblin Weaponsmith | named-token and Vehicle-token singletons | distinct token texts (Spaghetti Junction: annihilator Eldrazi token) |
| Brackish Blunder, Deem Inferior, Fists of Flame, Inspired Fire, Proft's Eidetic Memory | cards-drawn-this-turn and other count riders | cost reducers, per-draw pumps, "if it was tapped" |

#### Remaining cards open only on these packages (v1122 full-pool scan)

153 cards had every open sentence in these two packages at v1122; 30 of them are annotated above, the other 123 follow with their open sentences. The 249 cards that also need another package are not listed.

| Card | Open sentence(s) |
| --- | --- |
| A Girl and Her Dogs | `when ~ enters the battlefield and at the beginning of your upkeep, create a 1/1 white legendary dog creature token and name it.` |
| Absorb Identity | `you may have shapeshifters you control become copies of that creature until end of turn.` |
| Acorn Catapult | `that permanent's controller or that player creates a 1/1 green squirrel creature token.` |
| Aeve, Progenitor Ooze | `~ isn't legendary if it's a token.` |
| Ajani Unrelenting | `−3: ajani deals 4 damage to each creature except for tokens you control.` |
| Amzu, Swarm's Hunger | `whenever 1 or more cards leave your graveyard, you may create a 1/1 black and green insect creature token, then put a number of +1/+1 counters on it equal to the greatest mana value among those cards.` |
| Ant-Man's Army | `when ~ enters, create a food token or a treasure token.` |
| Archmage of Echoes | `whenever you cast a faerie or wizard permanent spell, copy it.` |
| Arzakon | `−3: create a black lotus token.` |
| Basalt Golem | `if the player does, they create a 0/2 colorless wall artifact creature token with defender.` |
| Berta, Wise Extrapolator | `{x}, {t}: create a 0/0 green and blue fractal creature token and put x +1/+1 counters on it.` |
| Bestial Menace | `create a 1/1 green snake creature token, a 2/2 green wolf creature token, and a 3/3 green elephant creature token.` |
| Bitterbloom Bearer | `at the beginning of your upkeep, you lose 1 life and create a 1/1 blue and black faerie creature token with flying.` |
| CGI Fight Sequence | `at the beginning of your upkeep, sacrifice ~ unless you sacrifice a treasure token.` |
| Cadric, Soul Kindler | `the "legend rule" doesn't apply to tokens you control.` |
| Chrome Replicator | `when ~ enters, if you control 2 or more nonland, nontoken permanents with the same name as 1 another, create a 4/4 colorless construct artifact creature token.` |
| Clavileño, First of the Blessed | `it gains "when ~ dies, draw a card and create a tapped 4/3 white and black vampire demon creature token with flying."` |
| Coalborn Entity | `{2}{r}: ~ deals 1 damage to target creature token, player, or planeswalker.` |
| Commander Sofia Daguerre | `that permanent's controller creates a junk token.` |
| Cryptic Spires | `as you create your deck, circle 2 of the colors below.` |
| Death Tyrant | `negative energy cone — whenever an attacking creature you control or a blocking creature an opponent controls dies, create a 2/2 black zombie creature token.` |
| Diabolical Salvation | `create 4 4/4 red devil creature tokens with haste and "when ~ dies, create a colorless treasure artifact token with '{t}, sacrifice ~: add 1 mana of any color.'" sacrifice the devil tokens at the beginning of the next end step.` |
| Disa the Restless | `whenever 1 or more creatures you control deal combat damage to a player, create a tarmogoyf token.` |
| Doppelgang | `for each of x target permanents, create x tokens that are copies of that permanent.` |
| Edward Kenway | `at the beginning of your end step, create a treasure token for each tapped assassin, pirate, and/or vehicle you control.` |
| Elemental, My Dear | `investigate x times, then create an 0/0 blue ~ creature token.; put +1/+1 counters on that token equal to the number of clues you control.` |
| Elspeth Tirel | `−5: destroy all other permanents except for lands and tokens.` |
| Enkira, Hostile Scavenger | `when ~ enters, create 2 walker tokens.` |
| Fae Offering | `at the beginning of each end step, if you've cast both a creature spell and a noncreature spell this turn, create a clue token, a food token, and a treasure token.` |
| Falcon, Winged Wonder | `when ~ enters, create redwing, a legendary 1/1 blue bird scout creature token with flying and "whenever redwing attacks, surveil 1."` |
| Feroz, Ulgrotha's Warden | `−7: create a ~'s ban token.` |
| Finale of Glory | `if x is 10 or more, also create x 4/4 white angel creature tokens with flying and vigilance.` |
| Flash Foliage | `create a 1/1 green saproling creature token that's blocking target creature attacking you.` |
| Force of Rage | `sacrifice those tokens at the beginning of your next upkeep.` |
| Fractal Anomaly | `create a 0/0 green and blue fractal creature token and put x +1/+1 counters on it, where x is the number of cards you've drawn this turn.` |
| Fractal Tender | `at the beginning of each end step, if you put a counter on ~ this turn, create a 0/0 green and blue fractal creature token and put 3 +1/+1 counters on it.` |
| Gelatinous Genesis | `create x x/x green ooze creature tokens.` |
| Generated Horizons | `at the beginning of your upkeep, create a forest land token.` |
| Genevieve, Conniving Dragon | `at the beginning of combat on your turn, roll the party die and create a number of treasure tokens equal to the result.` |
| Gild | `create a gold token.` |
| Godsire | `{t}: create an 8/8 beast creature token that's red, green, and white.` |
| Greener Pastures | `at the beginning of each player's upkeep, if that player controls more lands than each other player, the player creates a 1/1 green saproling creature token.` |
| Greensleeves | `+2: create a giant badger token.` |
| Grip of Phyresis | `gain control of target equipment, then create a 0/0 black phyrexian germ creature token and attach that equipment to it.` |
| Hivespine Wolverine | `~ fights target creature token.` |
| Hollowhenge Overlord | `at the beginning of your upkeep, for each creature you control that's a wolf or a werewolf, create a 2/2 green wolf creature token.` |
| Howlsquad Heavy | `that token attacks this combat if able.` |
| Hydra Broodmaster | `when ~ becomes monstrous, create x x/x green hydra creature tokens.` |
| Incubation // Incongruity | `that creature's controller creates a 3/3 green frog lizard creature token.` |
| Ink-Treader Nephilim | `whenever a player casts an instant or sorcery spell, if that spell targets only ~, copy the spell for each other creature that spell could target.; each copy targets a different 1 of those creatures.` |
| Ka-Zar of the Savage Land | `when ~ enters, create zabu, a legendary 2/2 green cat creature token with "landfall — whenever a land you control enters, put a +1/+1 counter on zabu."` |
| Kav Landseeker | `at the beginning of the end step on your next turn, sacrifice that token.` |
| King Darien XLVIII | `{3}{g}{w}: put a +1/+1 counter on king darien and create a 1/1 white soldier creature token.; sacrifice king darien: creature tokens you control gain hexproof and indestructible until end of turn.` |
| King Macar, the Gold-Cursed | `if you do, create a gold token.` |
| Kozilek's Unsealing | `whenever you cast a creature spell with mana value 4, 5, or 6, create 2 0/1 colorless eldrazi spawn creature tokens with "sacrifice ~: add {c}."` |
| Launch the Fleet | `until end of turn, any number of target creatures each gain "whenever ~ attacks, create a 1/1 white soldier creature token that's tapped and attacking."` |
| Leech Medic | `when ~ enters the battlefield, create a leeches token card and put it into your hand.` |
| Lightning Coils | `at the beginning of your upkeep, if ~ has 5 or more charge counters on it, remove all of them from it and create that many 3/1 red elemental creature tokens with haste.` |
| Lithoform Engine | `{4}, {t}: copy target permanent spell you control.` |
| Madame Vastra | `whenever a creature dealt damage by ~ this turn dies, create a clue token and a food token.` |
| Malevolent Witchkite | `when ~ enters, sacrifice any number of artifacts, enchantments, and/or tokens, then draw that many cards.` |
| Mana Max, Afterburner | `whenever a player loses 1 or more unspent mana, each of that player's opponents creates a treasure token.` |
| Mascot Exhibition | `create a 2/1 white and black inkling creature token with flying, a 3/2 red and white spirit creature token, and a 4/4 blue and red elemental creature token.` |
| Mentor's Guidance | `when you cast this spell, copy it if you control a planeswalker, cleric, druid, shaman, warlock, or wizard.` |
| Mercy Killing | `target creature's controller sacrifices it, then creates x 1/1 green and white elf warrior creature tokens, where x is that creature's power.` |
| Mirror March | `for each flip you won, create a token that's a copy of that creature.; those tokens gain haste.` |
| Mishra's Toy Workshop | `spend this mana only on spells and abilities that put tokens onto the battlefield.; use toys to represent the tokens.` |
| Mogg Infestation | `for each creature that died this way, that player creates 2 1/1 red goblin creature tokens.` |
| Molten Echoes | `that token gains haste.` |
| Mutable Explorer | `when ~ enters, create a tapped mutavault token.` |
| Myojin of Cryptic Dreams | `remove an indestructible counter from ~: copy target permanent spell you control 3 times.` |
| Nivea, Beloved Battlemage | `{5}{w}{w}{w}, sacrifice ~: create an akroma, angel of wrath token.` |
| Oath of the Grey Host | `i — you and target opponent each create a food token.` |
| Ob Nixilis, the Adversary | `the copy isn't legendary and has starting loyalty x.` |
| Parasitic Implant | `at the beginning of your upkeep, enchanted creature's controller sacrifices it and you create a 1/1 colorless phyrexian myr artifact creature token.` |
| Phyrexian Cytoshaper | `incubator tokens you control have artifact evolve.` |
| Pure Reflection | `then that player creates an x/x white reflection creature token, where x is the mana value of that spell.` |
| Purphoros's Intervention | `create an x/1 red elemental creature token with trample and haste.` |
| Ral and the Implicit Maze | `iii — create a spellgorger weird token.` |
| Reckless Crew | `for each of those tokens, you may attach an equipment you control to it.` |
| Reef Worm | `when ~ dies, create a 3/3 blue fish creature token with "when ~ dies, create a 6/6 blue whale creature token with 'when ~ dies, create a 9/9 blue kraken creature token.'"` |
| Robot Chicken | `whenever you cast a spell, put a 0/1 colorless egg artifact creature token onto the battlefield.` |
| Roxanne, Starfall Savant | `whenever you tap an artifact token for mana, add 1 mana of any type that artifact token produced.` |
| Sage of the Skies | `when you cast this spell, if you've cast another spell this turn, copy this spell.` |
| Sand Scout | `whenever 1 or more land cards are put into your graveyard from anywhere, create a 1/1 red, green, and white sand warrior creature token.` |
| Somberwald Beastmaster | `when ~ enters, create a 2/2 green wolf creature token, a 3/3 green beast creature token, and a 4/4 green beast creature token.` |
| Song of Eärendil | `ii — create a treasure token and a 2/2 blue bird creature token with flying.` |
| Sorin, Grim Nemesis | `−9: create a number of 1/1 black vampire knight creature tokens with lifelink equal to the highest life total among all players.` |
| Spiny Starfish | `at the beginning of each end step, if ~ regenerated this turn, create a 0/1 blue starfish creature token for each time it regenerated this turn.` |
| Squirrel Dealer | `when ~ enters, ask a person outside the game "do you like squirrels?" if they do, create a 1/1 green squirrel creature token.` |
| Sunder the Gateway | `incubate 2, then transform an incubator token you control.` |
| Surprise Party | `when ~ enters, yell "surprise!" and put onto the battlefield any number of printed clown robot tokens that aren't touching each other, that you hid on the battlefield before you cast ~, and that weren't spotted by an opponent before you cast ~.` |
| Symbol Status | `create a 1/1 colorless expansion-symbol creature token for each different expansion symbol among permanents you control.` |
| Tatsumasa, the Dragon's Fang | `return ~ to the battlefield under its owner's control when that token dies.` |
| Tax Taker | `whenever an opponent pays a tax from a spell or permanent you control, create a number of treasure tokens equal to the amount of mana they paid.` |
| The Bear Force Pilot | `when ~ enters the battlefield, create a 0/0 colorless artifact vehicle token with flying, "~ gets +1/+1 for each bear you control," and crew 2.` |
| The Coming of Galactus | `iv — create galactus, a legendary 16/16 black elder alien creature token with flying, trample, and "whenever galactus attacks, destroy target land."` |
| The First Iroan Games | `iv — create a gold token.` |
| The Ice Dancer | `whenever ~ deals combat damage to a player, create a gold token.` |
| The Inspector Inspector | `other creatures you control enter the battlefield as a copy of thraben inspector.` |
| The Keeper of Four Scythes | `when ~ enters, create 4 scythe tokens.` |
| The Magic Bandit | `whenever you cast a spell or play a land you don't own, copy it.` |
| The Rani | `that token has enchant creature and "enchanted creature gets +2/+2 and is goaded."` |
| The Skullspore Nexus | `whenever 1 or more nontoken creatures you control die, create a green fungus dinosaur creature token with base power and toughness each equal to the total power of those creatures.` |
| The Third Doctor | `when ~ enters, create your choice of a clue token, a food token, or a treasure token.` |
| The Unbeatable Squirrel Girl | `do you like squirrels? — whenever ~ enters or attacks, create a 1/1 green squirrel creature token.` |
| There and Back Again | `iii — create smaug, a legendary 6/6 red dragon creature token with flying, haste, and "when smaug dies, create 14 treasure tokens."` |
| Thomil, the Destroyer | `−5: create a lord of the pit token.` |
| Thran Spider | `when ~ enters, you and target opponent each create a tapped powerstone token.` |
| Treasure Map // Treasure Cove | `then if there are 3 or more landmark counters on it, remove those counters, transform ~, and create 3 treasure tokens.` |
| Trostani's Summoner | `when ~ enters, create a 2/2 white knight creature token with vigilance, a 3/3 green centaur creature token, and a 4/4 green rhino creature token with trample.` |
| Urabrask's Forge | `at the beginning of combat on your turn, put an oil counter on ~, then create an x/1 red phyrexian horror creature token with trample and haste, where x is the number of oil counters on ~.` |
| Urza's Factory | `{7}, {t}: create a 2/2 colorless assembly-worker artifact creature token.` |
| Varchild's War-Riders | `cumulative upkeep—have an opponent create a 1/1 red survivor creature token.` |
| Vraska, Swarm's Eminence | `−2: create a 1/1 black assassin creature token with deathtouch and "whenever ~ deals damage to a planeswalker, destroy that planeswalker."` |
| Wanderwine Farewell | `then if you control a merfolk, create a 1/1 white and blue merfolk creature token for each permanent returned to its owner's hand this way.` |
| Waste Land | `that land's controller creates a wastes token.` |
| Wistful Puppeteer | `when ~ enters the battlefield, create an animated role attached to up to 1 target noncreature artifact you control.` |
| Wizard from Beyond | `create a character` |
| Worzel, the Protector | `0: create a 1/1 white cat creature token with "{t}: put a loyalty counter on each planeswalker you control."; −8: create 10 scryb sprites tokens.` |
| Would You Have Done the Same? | `that creature's controller may create an arrest token attached to a creature you control.` |
| Wurmcoil Broodmother | `when ~ dies, create a wurmcoil engine token and a wurmcoil larva token.` |
| Zada, Hedron Grinder | `whenever you cast an instant or sorcery spell that targets only ~, copy that spell for each other creature you control that the spell could target.; each copy targets a different 1 of those creatures.` |

### Graveyard-return and zone-move residue (PAR-295 close, PARSER_VERSION 1118)

Cards open on `P2 Friedhof` or `P2 Zonenwechsel` on the v1118 full-pool scan (`find_fragments.py --all-cards --axes`); no clause template or body is shared by 3 or more of the only-cards (a few five-word heads are, each with different bodies). The annotated rows are this ticket's named leftovers, some of which also have sentences in other packages. The 10 Un-set "gotcha" cards are parked in `DEFERRED.md`. Re-check with `parser_probe.py blocked` before hand-authoring.

| Card | Gap | Notes |
| --- | --- | --- |
| Bloodfeather Phoenix, Can't Stay Away, Carnage, Crimson Chaos, Court of Ardenvale, Dreams of the Dead, Geth, Lord of the Vault, Kheru Lich Lord, Llanowar Greenwidow, Moira and Teshar, Recommission, Return Triumphant, Scrounge for Eternity | rider sentence on the returned object (gains an ability, Role or lander token, counter, exile-instead, monarch alternative) | each rider is its own shape; the return itself parses |
| Auriok Survivors, Cass, Hand of Vengeance, Necrotic Plague, One Last Job, Reins of the Vinesteed, Retether, Storm Herald | Aura / Equipment returned attached, single forms | chosen or type-sharing host on a dies trigger, "if you do, you may attach it", mass Aura return, Spree |
| Paradoxical Outcome, Revival Experiment | PAR-284 close items: zone-move producers feeding a "this way" tally | multi-target battlefield bounce (also Wanderwine Farewell, Selective Snare) / "for each permanent type" |
| Fecund Greenshell | look at the top card, put a land onto the battlefield, otherwise into your hand | a declined hit must stay on top |
| Jailbreak | "lesser mana value" against a permanent that entered | the v1117 bound reads a dying creature |

#### Remaining cards open only on these packages (v1118 full-pool scan)

211 cards (excluding the parked Un-set ones) had every open sentence in these two packages at v1118; 4 of them are annotated above, the other 207 follow with their open sentences. The 247 cards that also need another package are not listed.

| Card | Open sentence(s) |
| --- | --- |
| "Rumors of My Death . . ." | `{3}{b}, exile a permanent you control with a league of dastardly doom watermark: return a permanent card with a league of dastardly doom watermark from your graveyard to the battlefield.` |
| Aether Rift | `if you discard a creature card this way, return it from your graveyard to the battlefield unless any player pays 5 life.` |
| Aether Tradewinds | `return target permanent you control and target permanent you don't control to their owners' hands.` |
| Agadeem Occultist | `{t}: put target creature card from an opponent's graveyard onto the battlefield under your control if its mana value is less than or equal to the number of allies you control.` |
| Aid the Fallen | `return target planeswalker card from your graveyard to your hand.` |
| Air-Cult Elemental | `whirlwind — when ~ enters, return up to 1 other target creature to its owner's hand.` |
| All Suns' Dawn | `for each color, return up to 1 target card of that color from your graveyard to your hand.` |
| All-Seeing Arbiter | `whenever you discard a card, target creature an opponent controls gets -x/-0 until your next turn, where x is the number of different mana values among cards in your graveyard.` |
| Altar of the Lost | `spend this mana only to cast spells with flashback from a graveyard.` |
| Angelic Renewal | `if you do, return that card to the battlefield.` |
| Astelli Reclaimer | `when ~ enters, return target noncreature, nonland permanent card with mana value x or less from your graveyard to the battlefield, where x is the amount of mana spent to cast ~.` |
| Back in Town | `return x target outlaw creature cards from your graveyard to the battlefield.` |
| Barrowin of Clan Undurr | `whenever ~ attacks, return up to 1 creature card with mana value 3 or less from your graveyard to the battlefield if you've completed a dungeon.` |
| Behold the Sinister Six! | `return up to 6 target creature cards with different names from your graveyard to the battlefield.` |
| Belbe's Portal | `{3}, {t}: you may put a creature card of the chosen type from your hand onto the battlefield.` |
| Blood for Bones | `return a creature card from your graveyard to the battlefield, then return another creature card from your graveyard to your hand.` |
| Blood on the Snow | `then return a creature or planeswalker card with mana value x or less from your graveyard to the battlefield, where x is the amount of {s} spent to cast this spell.` |
| Body Launderer | `when ~ dies, return another target non-rogue creature card with equal or lesser power from your graveyard to the battlefield.` |
| Bone Rattler | `when you do, create 4 reassembling skeleton token cards and put them into your graveyard.` |
| Bruna, Light of Alabaster | `whenever ~ attacks or blocks, you may attach to it any number of auras on the battlefield and you may put onto the battlefield attached to it any number of aura cards that could enchant it from your graveyard and/or hand.` |
| Brutal Expulsion | `return target spell or creature to its owner's hand.` |
| Builder's Talent | `when this class becomes level 3, return target noncreature, nonland permanent card from your graveyard to the battlefield.` |
| Chivalrous Chevalier | `when ~ enters, return a creature you control to its owner's hand unless you compliment an opponent.` |
| Churning Eddy | `return target creature and target land to their owners' hands.` |
| Cid, Timeless Artificer | `artifact creatures and heroes you control get +1/+1 for each artificer you control and each artificer card in your graveyard.` |
| Colfenor, the Last Yew | `whenever ~ or another creature you control dies, return up to 1 other target creature card with lesser toughness from your graveyard to your hand.` |
| Commit // Memory | `put target spell or nonland permanent into its owner's library second from the top.` |
| Corpse Cur | `when ~ enters, you may return target creature card with infect from your graveyard to your hand.` |
| Council of Echoes | `when ~ enters, if there are 4 or more permanent cards in your graveyard, return up to 1 target nonland permanent other than ~ to its owner's hand.` |
| Countryside Crusher | `if it's a land card, put it into your graveyard and repeat this process.` |
| Criminal Past | `commander creatures you own have menace and "~ gets +x/+0, where x is the number of creature cards in your graveyard."` |
| Cruel Ultimatum | `you return a creature card from your graveyard to your hand, draw 3 cards, then gain 5 life.` |
| Cryptic Gateway | `tap 2 untapped creatures you control: you may put a creature card from your hand that shares a creature type with each creature tapped this way onto the battlefield.` |
| Crystal Dragon // Rob the Hoard | `return target artifact, enchantment, or legendary card from your graveyard to your hand.` |
| Cyclone Summoner | `when ~ enters, if you cast it from your hand, return all permanents to their owners' hands except for giants, wizards, and lands.` |
| Damage Control Crew | `repair — return target card with mana value 4 or greater from your graveyard to your hand.` |
| Danitha, Benalia's Hope | `when ~ enters, you may put an aura or equipment card from your hand or graveyard onto the battlefield attached to ~.` |
| Dark Dabbling | `if there are 2 or more instant and/or sorcery cards in your graveyard, also regenerate each other creature you control.` |
| Dark Matter Manipulator | `~ gets +2/+0 for every 7 cards in your graveyard.` |
| Deadly Plot | `return target zombie creature card from your graveyard to the battlefield tapped.` |
| Death Spark | `at the beginning of your upkeep, if this card is in your graveyard with a creature card directly above it, you may pay {1}.; if you do, return this card to your hand.` |
| Death Wish | `you may put a card you own from outside the game into your hand.` |
| Demigod of Revenge | `when you cast this spell, return all cards named ~ from your graveyard to the battlefield.` |
| Desperate Plea | `return target creature card from your graveyard to the battlefield if its power is less than or equal to the sacrificed creature's power.` |
| Devoted Sultai | `when ~ enters, you may return target card from your graveyard with mana value x or less to your hand where x is your devotion to sultai.` |
| Diligent Farmhand | `if this card is in a graveyard, effects from spells named muscle burst count it as a card named muscle burst.` |
| Double Header | `when ~ enters, you may return target permanent with a 2-word name to its owner's hand.` |
| Drafna's Restoration | `put any number of target artifact cards from target player's graveyard on top of their library in any order.` |
| Dragon Arch | `{2}, {t}: you may put a multicolored creature card from your hand onto the battlefield.` |
| Echoing Return | `return target creature card and all other cards with the same name as that card from your graveyard to your hand.` |
| Eerie Ultimatum | `return any number of permanent cards with different names from your graveyard to the battlefield.` |
| Elbrus, the Binding Blade // Withengar Unbound | `when equipped creature deals combat damage to a player, unattach ~, then transform it.` |
| Engulf the Shore | `return to their owners' hands all creatures with toughness less than or equal to the number of islands you control.` |
| Enlightened Confidant | `if you put a card with mana value less than or equal to the amount of life you gained this turn into your graveyard this way, put that card into your hand.` |
| Enslaved Horror | `when ~ enters, each other player may return a creature card from their graveyard to the battlefield.` |
| Everquill Phoenix | `whenever ~ mutates, create a red artifact token named feather with "{1}, sacrifice ~: return target phoenix card from your graveyard to the battlefield tapped."` |
| Experimental Overload | `create an x/x blue and red weird creature token, where x is the number of instant and sorcery cards in your graveyard.; then you may return an instant or sorcery card from your graveyard to your hand.` |
| Extract from Darkness | `then you put a creature card from a graveyard onto the battlefield under your control.` |
| Failure // Comply | `return target spell to its owner's hand.` |
| Fiendish Panda | `when ~ dies, return another target non-bear creature card with mana value less than or equal to ~'s power from your graveyard to the battlefield.` |
| Fix What's Broken | `return each artifact and creature card with mana value x from your graveyard to the battlefield.` |
| Flame-Wreathed Phoenix | `when ~ enters, if tribute wasn't paid, it gains haste and "when ~ dies, return it to its owner's hand."` |
| Fraction Jackson | `{g}, {t}: return target card with a ½ on it from your graveyard to your hand.` |
| From the Rubble | `at the beginning of your end step, return target creature card of the chosen type from your graveyard to the battlefield with a finality counter on it.` |
| Gaea's Touch | `{0}: you may put a basic forest card from your hand onto the battlefield.` |
| Game Preserve | `if all cards revealed this way are creature cards, put those cards onto the battlefield under their owners' control.` |
| Garland, Knight of Cornelia // Chaos, the Endless | `{3}{b}{b}{r}{r}: return this card from your graveyard to the battlefield transformed.` |
| Ghalta, Stampede Tyrant | `when ~ enters, put any number of creature cards from your hand onto the battlefield.` |
| Ghost Ark | `whenever ~ becomes crewed, each artifact creature card in your graveyard gains unearth {3} until end of turn.` |
| Gigapede | `if you do, return this card to your hand.` |
| Grasping Tentacles | `you may put an artifact card from that player's graveyard onto the battlefield under your control.` |
| Grenzo, Dungeon Warden | `{2}: put the bottom card of your library into your graveyard.; if it's a creature card with power less than or equal to ~'s power, put it onto the battlefield.` |
| Grim Captain's Call | `return a pirate card from your graveyard to your hand, then do the same for vampire, dinosaur, and merfolk.` |
| Groffskithur | `whenever ~ becomes blocked, you may return target card named ~ from your graveyard to your hand.` |
| Halimar Tidecaller | `when ~ enters, you may return target card with awaken from your graveyard to your hand.` |
| Happily Ever After | `at the beginning of your upkeep, if there are 5 colors among permanents you control, there are 6 or more card types among permanents you control and/or cards in your graveyard, and your life total is greater than or equal to your starting life total, you win the game.` |
| Happy Hogan, Bodyguard | `when ~ enters, the owner of target creature an opponent controls puts it into their library second from the top or on the bottom.` |
| Harness Infinity | `exchange your hand and graveyard.` |
| Harvest Wurm | `when ~ enters, sacrifice it unless you return a basic land card from your graveyard to your hand.` |
| Heliod, the Radiant Dawn // Heliod, the Warped Eclipse | `when ~ enters, return target enchantment card that isn't a god from your graveyard to your hand.` |
| Herald of the Forgotten | `when ~ enters, if you cast it, return any number of target permanent cards with cycling abilities from your graveyard to the battlefield.` |
| Hourglass of the Lost | `{t}, remove x time counters from ~ and exile it: return each nonland permanent card with mana value x from your graveyard to the battlefield.` |
| Hurkyl's Recall | `return all artifacts target player owns to their hand.` |
| Immortal Servitude | `return each creature card with mana value x from your graveyard to the battlefield.` |
| Iname, Life Aspect | `if you do, return any number of target spirit cards from your graveyard to your hand.` |
| Infernal Caretaker | `when ~ is turned face up, return all zombie cards from all graveyards to their owners' hands.` |
| Invoke Justice | `return target permanent card from your graveyard to the battlefield, then distribute 4 +1/+1 counters among any number of creatures and/or vehicles target player controls.` |
| Jeskai Revelation | `return target spell or permanent to its owner's hand.` |
| Kirri, Talented Sprout | `at the beginning of each of your postcombat main phases, return target plant, treefolk, or land card from your graveyard to your hand.` |
| Kytheon's Tactics | `if there are 2 or more instant and/or sorcery cards in your graveyard, those creatures also gain vigilance until end of turn.` |
| Laboratory Drudge | `at the beginning of each end step, draw a card if you've cast a spell from a graveyard or activated an ability of a card in a graveyard this turn.` |
| Labro Bot | `when ~ enters, return target host card or card with augment from your graveyard to your hand.` |
| Leave // Chance | `return any number of target permanents you own to your hand.` |
| Leaves from the Vine | `iii — draw a card if there's a creature or lesson card in your graveyard.` |
| Leyline Dowser | `you may put an instant or sorcery card milled this way into your hand.` |
| Lively Dirge | `return up to 2 creature cards with total mana value 4 or less from your graveyard to the battlefield.` |
| March of the Drowned | `return 2 target pirate cards from your graveyard to your hand.` |
| Master's Councillors | `~ gets +2/+0 for each graveyard with 7 or more cards in it.` |
| Mastermind's Acquisition | `put a card you own from outside the game into your hand.` |
| Michelangelo, Improviser | `whenever ~ deals combat damage to a player, you may put a creature card and/or a land card from your hand onto the battlefield.` |
| Michelangelo, On the Scene | `when ~ dies, return this card to your hand.` |
| Microscope | `{t}: target permanent card in a graveyard becomes a 0/0 black germ creature in addition to its other colors and types until end of turn.` |
| Mirko, Obsessive Theorist | `at the beginning of your end step, you may return target creature card with power less than ~'s from your graveyard to the battlefield with a finality counter on it.` |
| Misinformation | `put up to 3 target cards from an opponent's graveyard on top of their library in any order.` |
| Moira, Urborg Haunt | `whenever ~ deals combat damage to a player, return to the battlefield target creature card in your graveyard that was put there from the battlefield this turn.` |
| Moment of Glory | `if this spell was cast from a graveyard, also put a +1/+1 counter on each other creature you control.` |
| Mudflat Village | `{1}{b}, {t}, sacrifice ~: return target bat, lizard, rat, or squirrel card from your graveyard to your hand.` |
| Murasa Sproutling | `when ~ enters, if it was kicked, return target card with a kicker ability from your graveyard to your hand.` |
| Myojin of Life's Web | `remove a divinity counter from ~: put any number of creature cards from your hand onto the battlefield.` |
| Nether Shadow | `at the beginning of your upkeep, if this card is in your graveyard with 3 or more creature cards above it, you may put this card onto the battlefield.` |
| Nether Spirit | `at the beginning of your upkeep, if this card is the only creature card in your graveyard, you may return this card to the battlefield.` |
| Neyam Shai Murad | `whenever ~ deals combat damage to a player, you may have that player return target permanent card from their graveyard to their hand.; if you do, that player chooses a permanent card in your graveyard, then you put it onto the battlefield under your control.` |
| Nimbus Champion | `whenever ~ attacks, you may return target creature to its owner's hand if that creature's power is less than or equal to the number of warriors your team controls.` |
| Noetic Scales | `at the beginning of each player's upkeep, return to its owner's hand each creature that player controls with power greater than the number of cards in their hand.` |
| Nomad Mythmaker | `{w}, {t}: put target aura card from a graveyard onto the battlefield under your control attached to a creature you control.` |
| North Wind Avatar | `when ~ enters, if you cast it, you may put a card you own from outside the game into your hand.` |
| Nulltread Gargantuan | `when ~ enters, put a creature you control on top of its owner's library.` |
| Obelisk of Undoing | `{6}, {t}: return target permanent you both own and control to your hand.` |
| Obscura Interceptor | `when it connives this way, return up to 1 target spell to its owner's hand.` |
| Odunos River Trawler | `when ~ enters, return target enchantment creature card from your graveyard to your hand.; {w}, sacrifice ~: return target enchantment creature card from your graveyard to your hand.` |
| Omnivorous Flytrap | `then if there are 6 or more card types among cards in your graveyard, double the number of +1/+1 counters on those creatures.` |
| Otrimi, the Ever-Playful | `whenever ~ deals combat damage to a player, return target creature card with mutate from your graveyard to your hand.` |
| Pair o' Dice Lost | `return any number of cards with total mana value x or less from your graveyard to your hand, where x is the total of those results.` |
| Paranormal Analyst | `whenever you manifest dread, put a card you put into your graveyard this way into your hand.` |
| Pardic Firecat | `if this card is in a graveyard, effects from spells named flame burst count it as a card named flame burst.` |
| Park Re-Entry | `return up to 2 target creature cards that each have a hat and/or mana value 3 or less from your graveyard to the battlefield.` |
| Pitchstone Wall | `if you do, return the discarded card from your graveyard to your hand.` |
| Plague Reaver | `return ~ to the battlefield under that player's control at the beginning of their next upkeep.` |
| Planar Birth | `return all basic land cards from all graveyards to the battlefield tapped under their owners' control.` |
| Prized Amalgam | `whenever a creature enters, if it entered from your graveyard or you cast it from your graveyard, return this card from your graveyard to the battlefield tapped at the beginning of the next end step.` |
| Profaner of the Dead | `when ~ exploits a creature, return to their owners' hands all creatures your opponents control with toughness less than the exploited creature's toughness.` |
| Pulse of the Hunter Maze | `then, if you have more poison counters than that player, return ~ to its owner's hand.` |
| Purphoros, Bronze-Blooded | `{2}{r}: you may put a red creature card or an artifact creature card from your hand onto the battlefield.` |
| Ragamuffin Raptor | `when ~ enters, return up to 1 target creature or food card from your graveyard to your hand.` |
| Rakalite | `return ~ to its owner's hand at the beginning of the next end step.` |
| Rambling Possum | `then you may return any number of creatures that saddled it this turn to their owner's hand.` |
| Rat King, Verminister | `{t}, sacrifice 3 rats: return target creature card and all other cards with the same name as that card from your graveyard to the battlefield tapped.` |
| Ratchet, Field Medic // Ratchet, Rescue Racer | `when you do, return target artifact card with mana value less than or equal to the amount of life you gained this turn from your graveyard to the battlefield tapped.` |
| Recursive Recruitment | `if this spell was cast from a graveyard, put a +1/+1 counter on each of them for every 3 cards in your graveyard.` |
| Redshift, Rocketeer Chief | `exhaust — {10}{r}{g}: put any number of permanent cards from your hand onto the battlefield.` |
| Returned Pastcaller | `when ~ enters, return target spirit, instant, or sorcery card from your graveyard to your hand.` |
| Revivify | `roll a d20 and add the number of creature cards in your graveyard that were put there from the battlefield this turn.; 1 \| return all creature cards in your graveyard that were put there from the battlefield this turn to your hand; 15 \| return those cards from your graveyard to the battlefield` |
| Rise // Fall | `return target creature card from a graveyard and target creature on the battlefield to their owners' hands.` |
| Rise from the Nether | `create a 3/1 black mindless-1 creature token for each noncreature, nonland card in your graveyard.` |
| Rise from the Wreck | `return up to 1 target creature card, up to 1 target mount card, up to 1 target vehicle card, and up to 1 target creature card with no abilities from your graveyard to your hand.` |
| Rise of the Witch-king | `if you sacrificed a creature this way, you may return another permanent card from your graveyard to the battlefield.` |
| Rite of Undoing | `return target nonland permanent you control and target nonland permanent you don't control to their owners' hands.` |
| Road of Return | `put your commander into your hand from the command zone.` |
| Rogues' Gallery | `for each color, return up to 1 target creature card of that color from your graveyard to your hand.` |
| Roiling Terrain | `destroy target land, then ~ deals damage to that land's controller equal to the number of land cards in that player's graveyard.` |
| Sacred Excavation | `return up to 2 target cards with cycling from your graveyard to your hand.` |
| Sacred Ground | `whenever a spell or ability an opponent controls causes a land to be put into your graveyard from the battlefield, return that card to the battlefield.` |
| Saffi Eriksdotter | `sacrifice ~: when target creature is put into your graveyard this turn, return that card to the battlefield.` |
| Sanctum of Eternity | `{2}, {t}: return target commander you own from the battlefield to your hand.` |
| Sandman, Shifting Scoundrel | `{3}{g}{g}: return this card and target land card from your graveyard to the battlefield tapped.` |
| Saving Grasp | `return target creature you own to your hand.` |
| Seasons Past | `return any number of cards with different mana values from your graveyard to your hand.` |
| Seed Guardian | `when ~ dies, create an x/x green elemental creature token, where x is the number of creature cards in your graveyard.` |
| Seedship Broodtender | `{3}{b}{g}, sacrifice ~: return target creature or spacecraft card from your graveyard to the battlefield.` |
| Sefris of the Hidden Ways | `create undead — whenever you complete a dungeon, return target creature card from your graveyard to the battlefield.` |
| Shadow of the Grave | `return to your hand all cards in your graveyard that you cycled or discarded this turn.` |
| Shapeshifter's Marrow | `if it's a creature card, the player puts the card into their graveyard and ~ becomes a copy of that card.` |
| Shirei, Shizo's Caretaker | `whenever a creature with power 1 or less is put into your graveyard from the battlefield, you may return that card to the battlefield at the beginning of the next end step if ~ is still on the battlefield.` |
| Silvan Reveler | `if you discard a land card this way, put it from your graveyard onto the battlefield tapped.` |
| Six | `during your turn, nonland permanent cards in your graveyard have retrace.` |
| Slinn Voda, the Rising Deep | `when ~ enters, if it was kicked, return all creatures to their owners' hands except for merfolk, krakens, leviathans, octopuses, and serpents.` |
| Soul Strings | `return 2 target creature cards from your graveyard to your hand unless any player pays {x}.` |
| Soulquake | `return all creatures on the battlefield and all creature cards in graveyards to their owners' hands.` |
| Spatula of the Ages | `{4}, {t}, sacrifice ~: you may put a silver-bordered or acorn permanent card from your hand onto the battlefield.` |
| Spellscorn Coven // Take It Back | `return target spell to its owner's hand.` |
| Split the Party | `return half the creatures they control to their owner's hand, rounded up.` |
| Spoils of Evil | `for each artifact or creature card in target opponent's graveyard, add {c} and you gain 1 life.` |
| Squirming Emergence | `return to the battlefield target nonland permanent card in your graveyard with mana value less than or equal to the number of permanent cards in your graveyard.` |
| Starfall Invocation | `if the gift was promised, return a creature card put into your graveyard this way to the battlefield under your control.` |
| Startled Awake // Persistent Nightmare | `{3}{u}{u}: put this card from your graveyard onto the battlefield transformed.` |
| Storrev, Devkarin Lich | `whenever ~ deals combat damage to a player or planeswalker, return to your hand target creature or planeswalker card in your graveyard that wasn't put there this combat.` |
| Sunflare Shaman | `{1}{r}, {t}: ~ deals x damage to any target and x damage to itself, where x is the number of elemental cards in your graveyard.` |
| Survivors' Bond | `return target non-human creature card from your graveyard to your hand.` |
| Swallowed by Leviathan | `surveil 2, then counter the chosen spell unless its controller pays {1} for each card in your graveyard.` |
| Taskmaster, Mercenary Mimic | `at the beginning of your first main phase, until your next turn, ~ becomes a copy of up to 1 target creature on the battlefield or creature card in a graveyard, except its name is ~ and it's a legendary human mercenary villain creature.` |
| Tato Farmer | `{t}: put target land card in a graveyard that was milled this turn onto the battlefield tapped under your control.` |
| Temporal Cleansing | `the owner of target nonland permanent puts it into their library second from the top or on the bottom.` |
| Thawing Glaciers | `return ~ to its owner's hand at the beginning of the next cleanup step.` |
| The Horizon Seeker | `~ gets +1/+1 for each different named keyword and ability word among permanents you control and instant or sorcery cards in your graveyard.` |
| The Mouth of Sauron | `then amass orcs x, where x is the number of instant and sorcery cards in that player's graveyard.` |
| The Necrobloom | `land cards in your graveyard have dredge 2.` |
| Thranduil, the Elvenking | `~ has all activated abilities of all elf cards in your graveyard.` |
| Thwart the Grave | `return target creature card and up to 1 target cleric, rogue, warrior, or wizard creature card from your graveyard to the battlefield.` |
| Tragic Lesson | `then discard a card unless you return a land you control to its owner's hand.` |
| Traveling Plague | `when enchanted creature leaves the battlefield, that creature's controller returns ~ from its owner's graveyard to the battlefield.` |
| Tuktuk Scrapper | `if that artifact is put into a graveyard this way, ~ deals damage to that artifact's controller equal to the number of allies you control.` |
| Twilight Diviner | `whenever 1 or more other creatures you control enter, if they entered or were cast from a graveyard, create a token that's a copy of 1 of them.` |
| Uncle's Musings | `return up to x permanent cards from your graveyard to your hand, where x is the number of colors of mana spent to cast this spell.` |
| Undiscovered Paradise | `during your next untap step, as you untap your permanents, return ~ to its owner's hand.` |
| Unseal the Necropolis | `then you return up to 2 creature cards from your graveyard to your hand.` |
| Venser's Diffusion | `return target nonland permanent or suspended card to its owner's hand.` |
| Venser, Shaper Savant | `when ~ enters, return target spell or permanent to its owner's hand.` |
| Vile Manifestation | `~ gets +1/+0 for each card with cycling in your graveyard.` |
| Vincent Valentine // Galian Beast | `when ~ dies, return it to the battlefield tapped.` |
| Vivid Revival | `return up to 3 target multicolored cards from your graveyard to your hand.` |
| Vulpine Harvester | `whenever 1 or more phyrexians you control attack, return target artifact card from your graveyard to the battlefield if its mana value is less than or equal to their total power.` |
| Wall of Tombstones | `at the beginning of your upkeep, ~'s base toughness becomes equal to 1 plus the number of creature cards in your graveyard.` |
| Whelming Wave | `return all creatures to their owners' hands except for krakens, leviathans, octopuses, and serpents.` |
| Wizard Mentor | `{t}: return ~ and target creature you control to their owner's hand.` |
| Wumpus Aberration | `when you cast this spell, if {c} wasn't spent to cast it, target opponent may put a creature card from their hand onto the battlefield.` |
| Zero Point Ballad | `if x is 6 or more, return a creature card put into a graveyard this way to the battlefield under your control.` |
| Zodiac Dragon | `when ~ is put into your graveyard from the battlefield, you may return it to your hand.` |

### Damage residue (PAR-296 close, PARSER_VERSION 1114)

Every card here had all its open sentences in `P2 Schaden` on the v1114 full-pool scan (`find_fragments.py --all-cards --axes`); no clause template or body is shared by 3 or more of them (only generic trigger and cost heads are). Re-check with `parser_probe.py blocked` before hand-authoring. The 109 cards that also need another package are not listed; their damage sentence goes with whichever work finishes the card.

| Card | Gap | Notes |
| --- | --- | --- |
| Well Done | rarity condition on the damage | no rarity predicate |
| Flame-Kin War Scout, Heated Argument | "you may exile / sacrifice ... if you do, ~ deals N damage" | the optional producer is not parsed even without the damage |
| Boros Fury-Shield | "if {R} was spent" after a prevention | spent-mana condition |
| Unforge | damage sized by the destroyed Equipment's host |  |
| Huatli, Dinosaur Knight, Markov Retribution | subtype-filtered dealers | dealer filter on `damage_equal_to_power` |
| Dead Reckoning, Fiery Encore, Hellhole Rats, Vengeful Rebirth | "that card's mana value" after a discard / return / put-on-top | pronoun amount resolved against the producing clause |
| Rhystic Lightning, Seizures, Soul Barrier | rhystic "unless they pay" damage | `each_player_pay_or` with the event player |
| Parallectric Feedback, Refuse // Cooperate | "target spell's controller" damage in a non-counter spell |  |
| Sizzling Barrage | "creature that blocked this turn" target filter |  |
| Vraska, Scheming Gorgon | granted "is dealt damage" / "that player loses the game" effects |  |
| Barbarian Bully, Pia's Revolution | other "unless ... has ~ deal N damage" forms | separate target-opponent chooser / any player may take it / reflexive "that much" |
| Bellowing Fiend, Combo Attack, Compel Brutality, Fathom Fleet Swordjack, Fire and Brimstone, Friendly Rivalry, Goblin Barrage, Graceful Takedown, Huntmaster of the Fells // Ravager of the Fells, Mage Slayer, Magma Burst, Moonlight Hunt, Soul of Shandalar, Steadfast Armasaur | single bite / dealer shapes | each needs its own dealer, recipient or kicker kind |

#### Remaining cards open only on this package (v1114 full-pool scan)

171 cards had every open sentence in `P2 Schaden` at v1114 (the scan's `only` column says 154: 17 of these also carry a `P1-D` trigger or cost-head tag on the same sentence). 34 are annotated above; the other 137 follow with their open sentences.

| Card | Open sentence(s) |
| --- | --- |
| Admiral Beckett Brass | `at the beginning of your end step, gain control of target nonland permanent controlled by a player who was dealt combat damage by 3 or more pirates this turn.` |
| Aegar, the Freezing Flame | `whenever a creature or planeswalker an opponent controls is dealt excess damage, if a giant, wizard, or spell you controlled dealt damage to it this turn, draw a card.` |
| Aggravate | `each creature dealt damage this way attacks this turn if able.` |
| Ajani Vengeant | `−2: ajani deals 3 damage to any target and you gain 3 life.` |
| All Will Be One | `whenever you put 1 or more counters on a permanent or player, ~ deals that much damage to target opponent, creature an opponent controls, or planeswalker an opponent controls.` |
| Alpha Brawl | `target creature an opponent controls deals damage equal to its power to each other creature that player controls, then each of those creatures deals damage equal to its power to that creature.` |
| Ancient Adamantoise | `damage isn't removed from ~ during cleanup steps.` |
| Angrath, Minotaur Pirate | `~ deals damage to that player equal to their total power.` |
| Antagonism | `at the beginning of each player's end step, ~ deals 2 damage to that player unless 1 of their opponents was dealt damage this turn.` |
| Artifact Possession | `whenever enchanted artifact becomes tapped or a player activates an ability of enchanted artifact without {t} in its activation cost, ~ deals 2 damage to that artifact's controller.` |
| Aura Barbs | `each enchantment deals 2 damage to its controller, then each aura attached to a creature deals 2 damage to the creature it's attached to.` |
| Ayara, Widow of the Realm // Ayara, Furnace Queen | `{t}, sacrifice another creature or artifact: ~ deals x damage to target opponent or battle and you gain x life, where x is the sacrificed permanent's mana value.` |
| Beastie Beatdown | `the creature you control deals damage equal to its power to the creature an opponent controls.` |
| Blast of Genius | `~ deals damage equal to the discarded card's mana value to that permanent or player.` |
| Blood Frenzy | `cast this spell only before the combat damage step.` |
| Bolg of the North | `when you do, ~ deals damage equal to that creature's power to another target creature.` |
| Bonecrusher Giant // Stomp | `whenever ~ becomes the target of a spell, ~ deals 2 damage to that spell's controller.` |
| Brigid, Hero of Kinsbaile | `{t}: ~ deals 2 damage to each attacking or blocking creature target player controls.` |
| Brine Hag | `when ~ dies, the base power and toughness of each creature that dealt damage to it this turn become 0/2.` |
| Call Forth the Tempest | `~ deals damage to each creature your opponents control equal to the total mana value of other spells you've cast this turn.` |
| Captain Rex Nebula | `until end of turn, it becomes a vehicle artifact with base power and toughness each equal to its mana value, and it gains crew 2 and "crash land — whenever ~ deals damage, roll a 6-sided die.; if the result is equal to ~'s mana value, sacrifice ~, then it deals that much damage to any target."` |
| Carnage, Crimson Chaos | `it gains "~ attacks each combat if able" and "when ~ deals combat damage to a player, sacrifice it."` |
| Case of the Burning Masks | `to solve — 3 or more sources you controlled dealt damage this turn.` |
| Cathedral Membrane | `when ~ dies during combat, it deals 6 damage to each creature it blocked this combat.` |
| Caught in the Crossfire | `~ deals 2 damage to each non-outlaw creature.` |
| Chandra Ablaze | `if a red card is discarded this way, chandra deals 4 damage to any target.` |
| Cone of Flame | `~ deals 1 damage to any target, 2 damage to another target, and 3 damage to a third target.` |
| Contest of Claws | `if excess damage was dealt this way, discover x, where x is that excess damage.` |
| Covert Technician | `whenever ~ deals combat damage to a player, you may put an artifact card with mana value less than or equal to that damage from your hand onto the battlefield.` |
| Cragganwick Cremator | `if you discard a creature card this way, ~ deals damage equal to that card's power to target player or planeswalker.` |
| Creature Bond | `when enchanted creature dies, ~ deals damage equal to that creature's toughness to the creature's controller.` |
| Curse Artifact | `at the beginning of the upkeep of enchanted artifact's controller, ~ deals 2 damage to that player unless they sacrifice that artifact.` |
| Curse of Thirst | `at the beginning of enchanted player's upkeep, ~ deals damage to that player equal to the number of curses attached to them.` |
| Curse of the Pierced Heart | `at the beginning of enchanted player's upkeep, ~ deals 1 damage to that player or a planeswalker that player controls.` |
| Death-Rattle Oni | `when ~ enters, destroy all other creatures that were dealt damage this turn.` |
| Dizzying Gaze | `{r}: enchanted creature deals 1 damage to target creature with flying.` |
| Dwarven Catapult | `~ deals x damage divided evenly, rounded down, among all creatures target opponent controls.` |
| Earthbind | `when ~ enters, if enchanted creature has flying, ~ deals 2 damage to that creature and ~ gains "enchanted creature loses flying."` |
| Elder Spawn | `at the beginning of your upkeep, unless you sacrifice an island, sacrifice ~ and it deals 6 damage to you.` |
| Ellie, Vengeful Hunter | `pay 2 life, sacrifice another creature: ~ deals 2 damage to target player and gains indestructible until end of turn.` |
| Enslave | `at the beginning of your upkeep, enchanted creature deals 1 damage to its owner.` |
| Erg Raiders | `at the beginning of your end step, if ~ didn't attack this turn, it deals 2 damage to you unless it came under your control this turn.` |
| Errant Minion | `prevent x of that damage, where x is the amount of mana that player paid this way.` |
| Fear, Fire, Foes! | `~ deals x damage to target creature and 1 damage to each other creature with the same controller.` |
| Fiery Bombardment | `{2}, sacrifice a creature: ~ deals damage to any target equal to the number of red mana symbols in the sacrificed creature's mana cost.` |
| Fireball | `~ deals x damage divided evenly, rounded down, among any number of targets.` |
| Flame Sweep | `~ deals 2 damage to each creature except for creatures you control with flying.` |
| Flameblade Angel | `whenever a source an opponent controls deals damage to you or a permanent you control, you may have ~ deal 1 damage to that source's controller.` |
| Floodgate | `when ~ leaves the battlefield, it deals damage to each nonblue creature without flying equal to half the number of islands you control, rounded down.` |
| Furystoke Giant | `when ~ enters, other creatures you control gain "{t}: ~ deals 2 damage to any target" until end of turn.` |
| Ghyrson Starn, Kelermorph | `whenever another source you control deals exactly 1 damage to a permanent or player, ~ deals 2 damage to that permanent or player.` |
| Goblin Lyre | `if you lose the flip, ~ deals damage to you equal to the number of creatures that opponent or that planeswalker's controller controls.` |
| Goblin Tinkerer | `that artifact deals damage equal to its mana value to ~.` |
| Green Dragon | `poison breath — when ~ enters, until end of turn, whenever a creature an opponent controls is dealt damage, destroy it.` |
| Grim Contest | `each of those creatures deals damage equal to its toughness to the other.` |
| Hail Storm | `~ deals 2 damage to each attacking creature and 1 damage to you and each creature you control.` |
| Harsh Justice | `this turn, whenever an attacking creature deals combat damage to you, it deals that much damage to its controller.` |
| Haunting Wind | `whenever an artifact becomes tapped or a player activates an artifact's ability without {t} in its activation cost, ~ deals 1 damage to that artifact's controller.` |
| Hellfire | `~ deals x plus 3 damage to you, where x is the number of creatures that died this way.` |
| Heretic's Punishment | `~ deals damage to that permanent or player equal to the greatest mana value among the milled cards.` |
| Hidetsugu Consumes All // Vessel of the All-Consuming | `whenever ~ deals damage to a player, if it has dealt 10 or more damage to that player this turn, they lose the game.` |
| Ian the Reckless | `whenever ~ attacks, if it's modified, you may have it deal damage equal to its power to you and any target.` |
| Imskir Iron-Eater | `{3}{r}, sacrifice an artifact: imskir deals damage equal to the sacrificed artifact's mana value to any target.` |
| Jagged Poppet | `whenever ~ deals combat damage to a player, if you have no cards in hand, that player discards cards equal to the damage.` |
| Jeska and Kamahl | `{t}: ~ deals 2 damage to target opponent, battle, or planeswalker.` |
| Judge Unworthy | `~ deals damage equal to that card's mana value to that creature.` |
| Just Desserts | `~ deals π damage to target creature.` |
| Justice | `whenever a red creature or spell deals damage, ~ deals that much damage to that creature's or spell's controller.` |
| Knollspine Dragon | `when ~ enters, you may discard your hand and draw cards equal to the damage dealt to target opponent this turn.` |
| Kratos, God of War | `at the beginning of each player's end step, ~ deals damage to that player equal to the number of creatures that player controls that didn't attack this turn.` |
| Lava Storm | `~ deals 2 damage to each attacking creature or ~ deals 2 damage to each blocking creature.` |
| Let the Galaxy Burn | `~ deals x plus 2 damage to each creature that didn't enter this turn.` |
| Lightmine Field | `whenever 1 or more creatures attack, ~ deals damage to each of those creatures equal to the number of attacking creatures.` |
| Maarika, Brutal Gladiator | `whenever ~ deals damage to a creature, if that creature was dealt excess damage this turn, that creature's controller sacrifices a noncreature, nonland permanent.` |
| Manticore | `tail spikes — when ~ enters, destroy target creature an opponent controls that was dealt damage this turn.` |
| Mask of the Schemer | `whenever equipped creature deals combat damage to a player, it connives x, where x is the amount of damage it dealt to that player.` |
| Mega Flare | `~ deals damage equal to the greatest power among creatures you control to each of the chosen creatures.` |
| Meglonoth | `whenever ~ blocks a creature, ~ deals damage to that creature's controller equal to ~'s power.` |
| Monsoon | `at the beginning of each player's end step, tap all untapped islands that player controls and ~ deals x damage to the player, where x is the number of islands tapped this way.` |
| Nahiri's Wrath | `~ deals damage equal to the total mana value of the discarded cards to each of up to x target creatures and/or planeswalkers.` |
| Needle Drop | `~ deals 1 damage to any target that was dealt damage this turn.` |
| Nicol Bolas, God-Pharaoh | `−4: ~ deals 7 damage to target opponent, creature an opponent controls, or planeswalker an opponent controls.` |
| Nimble Trapfinder | `at the beginning of combat on your turn, if you have a full party, creatures you control gain "whenever ~ deals combat damage to a player, draw a card" until end of turn.` |
| Omniclown Colossus // Pie-roclasm | `~ deals π damage to each non-clown creature.` |
| Onakke Javelineer | `{t}: ~ deals 2 damage to target player or battle.` |
| Orcish Mine | `when the last ore counter is removed from ~, destroy enchanted land and ~ deals 2 damage to that land's controller.` |
| Overclocked Electromancer | `whenever ~ deals combat damage to a creature, if that creature was dealt excess damage this turn, you get x {e}, where x is that excess damage.` |
| Power Leak | `prevent x of that damage, where x is the amount of mana that player paid this way.` |
| Punctuate | `~ deals damage to target creature equal to half the number of punctuation marks in that creature's text box.` |
| Quenchable Fire | `it deals an additional 3 damage to that player or planeswalker at the beginning of your next upkeep step unless that player or that planeswalker's controller pays {u} before that step.` |
| Questing Beast | `whenever ~ deals combat damage to an opponent, it deals that much damage to target planeswalker that player controls.` |
| Rage Forger | `whenever a creature you control with a +1/+1 counter on it attacks, you may have that creature deal 1 damage to target player or planeswalker.` |
| Rampaging Raptor | `whenever ~ deals combat damage to an opponent, it deals that much damage to target planeswalker that player controls or battle that player protects.` |
| Redcap Melee | `if a nonred permanent is dealt damage this way, you sacrifice a land.` |
| Requiem Monolith | `{t}: until end of turn, target creature gains "whenever ~ is dealt damage, you draw that many cards and lose that much life." that creature's controller may have ~ deal 1 damage to it.` |
| Reveka, Wizard Savant | `{t}: ~ deals 2 damage to any target and doesn't untap during your next untap step.` |
| Riddle of Lightning | `~ deals damage equal to that card's mana value to that permanent or player.` |
| Royal Decree | `whenever a swamp, mountain, black permanent, or red permanent becomes tapped, ~ deals 1 damage to that permanent's controller.` |
| Rumbling Aftershocks | `whenever you cast a kicked spell, you may have ~ deal damage to any target equal to the number of times that spell was kicked.` |
| Sarkhan the Masterless | `whenever a creature attacks you or a planeswalker you control, each dragon you control deals 1 damage to that creature.` |
| Sarkhan's Unsealing | `whenever you cast a creature spell with power 4, 5, or 6, ~ deals 4 damage to any target.` |
| Sauté | `~ deals 3½ damage to any target.` |
| Season's Beatings | `each creature target player controls deals damage equal to its power to another random creature that player controls.` |
| Self-Destruct | `target creature you control deals x damage to any other target and x damage to itself, where x is its power.` |
| Selfless Exorcist | `that card deals damage equal to its power to ~.` |
| Sentinel Tower | `whenever an instant or sorcery spell is cast during your turn, ~ deals damage to any target equal to 1 plus the number of instant and sorcery spells cast before that spell this turn.` |
| Sidequest: Play Blitzball // World Champion, Celestial Weapon | `at the end of combat on your turn, if a player was dealt 6 or more combat damage this turn, transform ~, then attach it to a creature you control.` |
| Skullcage | `at the beginning of each opponent's upkeep, ~ deals 2 damage to that player unless they have exactly 3 or exactly 4 cards in hand.` |
| Slight Malfunction | `when you do, ~ deals 1 damage to each of up to x target creatures, where x is the result.` |
| Sonic Shrieker | `if a player is dealt damage this way, they discard a card.` |
| Soul Drainer | `remove all commander damage that commander dealt to you.` |
| Sparkhunter Masticore | `{1}: ~ deals 1 damage to target planeswalker.` |
| Spiteful Sliver | `sliver creatures you control have "whenever ~ is dealt damage, it deals that much damage to target player or planeswalker."` |
| Splintering Wind | `it has flying and "cumulative upkeep {g}." when it leaves the battlefield, it deals 1 damage to you and each creature you control.` |
| Stack of Paperwork | `combat damage uses the stack.` |
| Stench of Evil | `for each land destroyed this way, ~ deals 1 damage to that land's controller unless they pay {2}.` |
| Structural Assault | `destroy all artifacts, then ~ deals damage to each creature equal to the number of artifacts that were put into graveyards from the battlefield this turn.` |
| Summon: Primal Odin | `ii — ~ gains "whenever ~ deals combat damage to a player, that player loses the game."` |
| Superior Numbers | `~ deals damage to target creature equal to the number of creatures you control in excess of the number of creatures target opponent controls.` |
| Terminal Velocity | `that permanent gains haste, "when ~ leaves the battlefield, it deals damage equal to its mana value to each creature," and "at the beginning of your end step, sacrifice ~."` |
| Tetsuko Umezawa, Pursuer | `whenever a creature an opponent controls with power or toughness 1 or less blocks, ~ deals 1 damage to that creature's controller.` |
| The Ultimate Nightmare of Wizards of the Coast® Customer Service | `~ deals x damage to each of y target creatures and z target players or planeswalkers.` |
| Thundering Djinn | `whenever ~ attacks, it deals damage to any target equal to the number of cards you've drawn this turn.` |
| Trailblazer's Torch | `whenever equipped creature becomes blocked, it deals 2 damage to each creature blocking it.` |
| Triumphant Chomp | `~ deals damage to target creature equal to 2 or the greatest power among dinosaurs you control, whichever is greater.` |
| Urborg Stalker | `at the beginning of each player's upkeep, if that player controls a nonblack, nonland permanent, ~ deals 1 damage to that player.` |
| Vigorous Charge | `whenever that creature deals combat damage this turn, if this spell was kicked, you gain life equal to that damage.` |
| Volatile Arsonist // Dire-Strain Anarchist | `whenever ~ attacks, it deals 1 damage to each of up to 1 target creature, up to 1 target player, and/or up to 1 target planeswalker.` |
| Volcanic Vision | `~ deals damage equal to that card's mana value to each creature your opponents control.` |
| Voracious Dragon | `when ~ enters, it deals damage to any target equal to twice the number of goblins it devoured.` |
| Vorpal Sword | `{5}{b}{b}{b}: until end of turn, ~ gains "whenever equipped creature deals combat damage to a player, that player loses the game."` |
| Warriors' Lesson | `until end of turn, up to 2 target creatures you control each gain "whenever ~ deals combat damage to a player, draw a card."` |
| Weight of Spires | `~ deals damage to target creature equal to the number of nonbasic lands that creature's controller controls.` |
| Wet Willie of the Damned | `~ deals 2½ damage to any target and you gain 2½ life.` |
| Whipkeeper | `{t}: ~ deals damage to target creature equal to the damage already dealt to it this turn.` |
| Widespread Brutality | `amass zombies 2, then the army you amassed deals damage equal to its power to each non-army creature.` |
| Winter Blast | `~ deals 2 damage to each of those creatures with flying.` |

### Replacement-effect residue (PAR-294 close, PARSER_VERSION 1110)

Every card here had all its open sentences in `P2 Ersatzeffekte (would/instead)` on the v1110 full-pool scan (`find_fragments.py --all-cards --axes`); no clause template is shared by 3 or more of them, and the largest shared heads are 3 to 10 cards with different bodies. Re-check with `parser_probe.py blocked` before hand-authoring. The 211 cards that also need another package are not listed; their replacement sentence goes with whichever work finishes the card.

| Card | Gap | Notes |
| --- | --- | --- |
| Aegis of Honor, Forcefield, Jade Monolith, Words of War | "{1}: the next time a source of your choice would ... this turn" one-shot replacements | activated install of a self-removing replacement plus a "source of your choice" pick; Words of War also has a targeted body |
| Eye for an Eye, Bamboozling Beeble | replacement body that depends on a per-event choice | needs a choice inside the replacement |
| Pursuit of Knowledge, Obstinate Familiar | optional "you may ... instead" draw replacement | per-event choice; the v1105 draw replacements fail closed on "you may" |
| Lich's Mirror | shuffle hand, graveyard and permanents into the library instead of losing | PAR-291 close remainder; the loss replacement exists (v1104), the body does not |
| Collective Inferno | damage doubling for sources of the chosen type | chosen-type source filter on `double_damage` |
| Crafty Cutpurse | tokens an opponent would create are created under your control this turn | this-turn controller change on token creation |
| Dockbreacher, Hullbreacher | "except the first one they ... each turn" replacements | per-turn event counter on the replaced event |
| Worldwalker Helm | additional Map token | Map is not in `NAMED_TOKEN_WORDS` |
| Flitwing, Lyev Detective, Esix, Fractal Bloom, Moonlit Meditation | optional or "the first time ... each turn" token replacements | per-event choice / first-time-each-turn gate |
| The Ancient Dingus | replacement with a random-card / other-zone body |  |
| Halving Season | second replacement sentence unclaimed | the half-rounded-down counter row exists (v1108) |
| Crumbling Sanctuary, Dralnu, Lich Lord | damage-to-X replacement bodies (exile the top N cards / sacrifice that many permanents) | one card per body |
| Living Conundrum | "skip that draw" replacement |  |
| Increasing Confusion | spell-conditional "mills twice that many" magnitude override | the cast-record conditions exist (v1107) |
| Galadriel's Dismissal, Back for Seconds | kicked / bargained target or mode swaps | spell-conditional override changes the target, not the effect |
| Essence Burn, Unnatural Aggression | single-object die-to-exile riders | Essence Burn needs the "black or green creature or planeswalker" target phrase; Unnatural Aggression names the fought creature |
| Ravenous Slime | exile-instead with a counter based on the exiled card's power | LKI power of the replaced card |
| Blood of the Martyr | redirect damage to you | redirection replacement |
| Sekki, Seasons' Guide | prevent damage and remove counters, then a rider |  |

#### Remaining cards open only on this package (v1110 full-pool scan)

210 cards had every open sentence in `P2 Ersatzeffekte` at v1110. 30 are annotated above; the other 180 follow with their open sentences.

| Card | Open sentence(s) |
| --- | --- |
| A-Town | `if you're in a city that starts with an a, instead add 1 mana of any color.` |
| Ajani's Aid | `sacrifice ~: prevent all combat damage a creature of your choice would deal this turn.` |
| Anafenza, the Foremost | `if a nontoken creature an opponent owns would die or a creature card not on the battlefield would be put into an opponent's graveyard, exile that card instead.` |
| Anax, Hardened in the Forge | `whenever ~ or another nontoken creature you control dies, create a 1/1 red satyr creature token with "~ can't block." if the creature had power 4 or greater, create 2 of those tokens instead.` |
| Anticognition | `if an opponent has 8 or more cards in their graveyard, instead counter that spell, then scry 2.` |
| Bane's Contingency | `if that spell targets a commander you control, instead counter that spell, scry 2, then draw a card.` |
| Barbed Wire | `{2}: prevent the next 1 damage that would be dealt by ~ this turn.` |
| Blade of the Bloodchief | `if equipped creature is a vampire, put 2 +1/+1 counters on it instead.` |
| Bring the Ending | `counter that spell instead if its controller has 3 or more poison counters.` |
| Bronze Horse | `as long as you control another creature, prevent all damage that would be dealt to ~ by spells that target it.` |
| Bruvac the Grandiloquent | `if an opponent would mill 1 or more cards, they mill twice that many cards instead.` |
| Caduceus, Staff of Hermes | `as long as you have 30 or more life, equipped creature gets +5/+5 and has indestructible and "prevent all damage that would be dealt to ~."` |
| Call Up Emrakul to Help | `it has "sacrifice ~: add {c}." if ~ was kicked, instead create a token that's a copy of emrakul, the promised end.` |
| Camel | `as long as ~ is attacking, prevent all damage deserts would deal to ~ and to creatures banded with ~.` |
| Can't Stay Away | `it gains "if ~ would die, exile it instead."` |
| Caravan Vigil | `you may put that card onto the battlefield instead of putting it into your hand if a creature died this turn.` |
| Careful Consideration | `if you cast this spell during your main phase, instead that player draws 4 cards, then discards 2 cards.` |
| Chameleon Blur | `prevent all damage that creatures would deal to players this turn.` |
| Chocobo Kick | `if this spell was kicked, the creature you control deals twice that much damage instead.` |
| Cleansing Meditation | `if there are 7 or more cards in your graveyard, instead destroy all enchantments, then return all cards in your graveyard destroyed this way to the battlefield.` |
| Collector Protector | `{w}, give an opponent a nonland card you own from outside the game: prevent the next 1 damage that would be dealt to you or ~ this turn.` |
| Consign to Dream | `if that permanent is red or green, put it on top of its owner's library instead.` |
| Court of Ambition | `if you're the monarch, instead each opponent loses 6 life unless they discard 2 cards.` |
| Court of Ardenvale | `if you're the monarch, return that permanent card to the battlefield instead.` |
| Crackling Emergence | `if enchanted land would be destroyed, instead sacrifice ~ and that land gains indestructible until end of turn.` |
| Crater's Claws | `~ deals x plus 2 damage instead if you control a creature with power 4 or greater.` |
| Crown of Empires | `gain control of that creature instead if you control artifacts named scepter of empires and throne of empires.` |
| Cut Propulsion | `if that creature has flying, it deals twice that much damage to itself instead.` |
| Dan, Shrewd Trader | `you can bargain any permanent instead of just artifacts, enchantments, and tokens.` |
| Dark Temper | `if you control a black permanent, destroy the creature instead.` |
| Deep Water | `{u}: until end of turn, if you tap a land you control for mana, it produces {u} instead of any other type.` |
| Demonic Counsel | `if there are 4 or more card types among cards in your graveyard, instead search your library for any card, put it into your hand, then shuffle.` |
| Desertion | `if an artifact or creature spell is countered this way, put that card onto the battlefield under your control instead of into its owner's graveyard.` |
| Desperate Futurescribe | `if you've scried or surveilled this turn, put a +1/+1 counter on that creature instead.` |
| Dispelling Exhale | `if a dragon was beheld, counter that spell unless its controller pays {4} instead.` |
| Don't Blink | `if 1 or more creatures would enter from exile or after being cast from exile, their owners shuffle them into their libraries instead until end of turn.` |
| Dreams of the Dead | `that creature gains "cumulative upkeep {2}." if the creature would leave the battlefield, exile it instead of putting it anywhere else.` |
| Dryad Militant | `if an instant or sorcery card would be put into a graveyard from anywhere, exile it instead.` |
| Educated Detective | `if all your commanders have been revealed, draw a card instead.` |
| Elemental Expressionist | `until end of turn, it gains "if ~ would leave the battlefield, exile it instead of putting it anywhere else" and "when ~ is put into exile, create a 4/4 blue and red elemental creature token."` |
| Eligeth, Crossroads Augur | `if you would scry a number of cards, draw that many cards instead.` |
| Elvish Healer | `if it's a green creature, prevent the next 2 damage instead.` |
| Epicenter | `each player sacrifices all lands they control instead if there are 7 or more cards in your graveyard.` |
| Equinox | `enchanted land has "{t}: counter target spell if it would destroy a land you control."` |
| Establishing Shot | `if this is the first spell you've cast this game, it deals 3 damage instead.` |
| Expel from Orazca | `if you have the city's blessing, you may put that permanent on top of its owner's library instead.` |
| Faith's Shield | `if you have 5 or less life, instead you and each permanent you control gain protection from the color of your choice until end of turn.` |
| Fated Firepower | `if a source you control would deal damage to an opponent or a permanent an opponent controls, it deals that much damage plus an amount of damage equal to the number of fire counters on ~ instead.` |
| Fblthp, the Lost | `if it entered from your library or was cast from your library, draw 2 cards instead.` |
| Festering Newt | `that creature gets -4/-4 instead if you control a creature named bogbrew witch.` |
| Flame Discharge | `if you controlled a modified creature as you cast this spell, it deals x plus 2 damage instead.` |
| Flaming Gambit | `that player or that planeswalker's controller may choose a creature they control and have ~ deal that damage to it instead.` |
| Forger's Foundry | `when you spend this mana to cast an instant or sorcery spell with mana value 3 or less, you may exile that spell instead of putting it into its owner's graveyard as it resolves.` |
| Freyalise's Winds | `if a permanent with a wind counter on it would untap during its controller's untap step, remove all wind counters from it instead.` |
| Fylgja | `remove a healing counter from ~: prevent the next 1 damage that would be dealt to enchanted creature this turn.` |
| Gather Specimens | `if a creature would enter the battlefield under an opponent's control this turn, it enters under your control instead.` |
| Geth, Thane of Contracts | `it gains "if ~ would leave the battlefield, exile it instead of putting it anywhere else." activate only as a sorcery.` |
| Goblin Bowling Team | `if ~ would deal damage to a permanent or player, it deals that much damage plus the result of a 6-sided die roll to that permanent or player instead.` |
| Goblin Psychopath | `if you lose the flip, the next time it would deal combat damage this turn, it deals that damage to you instead.` |
| Golden Demise | `if you have the city's blessing, instead only creatures your opponents control get -2/-2 until end of turn.` |
| Gravebane Zombie | `if ~ would die, put it on top of its owner's library instead.` |
| Gruesome Discovery | `if a creature died this turn, instead that player reveals their hand, you choose 2 cards from it, then that player discards those cards.` |
| Guul Draz Overseer | `if that land is a swamp, those creatures get +2/+0 until end of turn instead.` |
| Hallowed Moonlight | `if a creature would enter and it wasn't cast, exile it instead until end of turn.` |
| Harmonious Emergence | `if enchanted land would be destroyed, instead sacrifice ~ and that land gains indestructible until end of turn.` |
| Harsh Judgment | `if an instant or sorcery spell of the chosen color would deal damage to you, it deals that damage to its controller instead.` |
| Harvest Mage | `{g}, {t}, discard a card: until end of turn, if you tap a land for mana, it produces 1 mana of a color of your choice instead of any other type and amount.` |
| Hawkeye, Young Avenger | `if a source you control would deal noncombat damage to an opponent or a permanent an opponent controls, instead it deals that much damage plus x, where x is ~'s power.` |
| Heroism | `sacrifice a white creature: for each attacking red creature, prevent all combat damage that would be dealt by that creature this turn unless its controller pays {2}{r}.` |
| Hexgold Slash | `if that creature has toxic, ~ deals 4 damage to that creature instead.` |
| Horizon Stone | `if you would lose unspent mana, that mana becomes colorless instead.` |
| Impulsive Maneuvers | `if you win the flip, the next time that creature would deal combat damage this turn, it deals double that damage instead.; if you lose the flip, the next time that creature would deal combat damage this turn, prevent that damage.` |
| Infernal Darkness | `if a land is tapped for mana, it produces {b} instead of any other type.` |
| Inspire Awe | `prevent all combat damage that would be dealt this turn except combat damage that would be dealt by enchanted creatures and enchantment creatures.` |
| Kamahl's Sledge | `if there are 7 or more cards in your graveyard, instead ~ deals 4 damage to that creature and 4 damage to that creature's controller.` |
| Karai, Future of the Foot | `if its sneak cost was paid this turn, instead return that card to the battlefield.` |
| Kill-Suit Cultist | `{b}, sacrifice ~: the next time damage would be dealt to target creature this turn, destroy that creature instead.` |
| Kiora, the Crashing Wave | `+1: until your next turn, prevent all damage that would be dealt to and dealt by target permanent an opponent controls.` |
| Kitsune Palliator | `{t}: prevent the next 1 damage that would be dealt to each creature and each player this turn.` |
| Knight of the Hokey Pokey | `{1}{w}, do the hokey pokey: prevent all damage a source of your choice would deal to ~ this turn.` |
| Kruphix, God of Horizons | `if you would lose unspent mana, that mana becomes colorless instead.` |
| Kumena's Awakening | `if you have the city's blessing, instead only you draw a card.` |
| Kylox's Voltstrider | `if that spell would be put into a graveyard, put it on the bottom of its owner's library instead.` |
| Land Equilibrium | `if an opponent who controls at least as many lands as you do would put a land onto the battlefield, that player instead puts that land onto the battlefield then sacrifices a land of their choice.` |
| Lantern of Undersight | `you draw cards from the bottom of your library instead of the top of your library.` |
| Lava Burst | `if ~ would deal damage to a creature, that damage can't be prevented or dealt instead to another permanent or player.` |
| Leader, Super-Genius | `if a creature you control would connive, instead you draw a card, then that creature connives.` |
| Library of Leng | `if an effect causes you to discard a card, discard it, but you may put it on top of your library instead of into your graveyard.` |
| Lightning, Army of One | `whenever ~ deals combat damage to a player, until your next turn, if a source would deal damage to that player or a permanent that player controls, it deals double that damage instead.` |
| Llanowar Greenwidow | `it gains "if ~ would leave the battlefield, exile it instead of putting it anywhere else." this ability costs {1} less to activate for each basic land type among lands you control.` |
| Mana Abundance | `if a player would add mana, instead all players add that mana.` |
| Martyrdom | `until end of turn, target creature you control gains "{0}: the next 1 damage that would be dealt to target creature, planeswalker, or player this turn is dealt to ~ instead." only you may activate this ability.` |
| Meticulous Excavation | `if it has unearth, instead exile it, then return that card to its owner's hand.` |
| Mine Worker | `if you control creatures named power plant worker and tower worker, you gain 3 life instead.` |
| Mistcaller | `sacrifice ~: until end of turn, if a nontoken creature would enter and it wasn't cast, exile it instead.` |
| Mjölnir, Hammer of Thor | `double all damage equipped creature would deal.` |
| Mourner's Shield | `{2}, {t}: prevent all damage that would be dealt this turn by a source of your choice that shares a color with the exiled card.` |
| Mythos of Illuna | `if {r}{g} was spent to cast this spell, instead create a token that's a copy of that permanent, except the token has "when ~ enters, if it's a creature, it fights up to 1 target creature you don't control."` |
| Mythos of Snapdax | `if {b}{r} was spent to cast this spell, you choose the permanents for each player instead.` |
| Naked Singularity | `if tapped for mana, plains produce {r}, islands produce {g}, swamps produce {w}, mountains produce {u}, and forests produce {b} instead of any other type.` |
| Necrodominance | `if a card or token would be put into your graveyard from anywhere, exile it instead.` |
| Necromancer's Magemark | `if a creature you control that's enchanted would die, return it to its owner's hand instead.` |
| Nephalia Academy | `if a spell or ability an opponent controls causes you to discard a card, you may reveal that card and put it on top of your library instead of putting it anywhere else.` |
| Nissa's Chosen | `if ~ would die, put it on the bottom of its owner's library instead.` |
| Once and Future | `if at least 3 green mana was spent to cast this spell, instead return those cards to your hand and exile ~.` |
| Overblaze | `each time target permanent would deal damage to a permanent or player this turn, it deals double that damage to that permanent or player instead.` |
| Pale Moon | `if a player taps a nonbasic land for mana, it produces colorless mana instead of any other type until end of turn.` |
| Paragon of Modernity | `if exactly 3 colors of mana were spent to activate this ability, put a +1/+1 counter on it instead.` |
| Plagiarize | `if target player would draw a card, instead that player skips that draw and you draw a card until end of turn.` |
| Porcelain Zealot | `if that creature has toxic, instead it gets +2/+2 until end of turn.` |
| Power Plant Worker | `if you control creatures named mine worker and tower worker, put 2 +1/+1 counters on ~ instead.` |
| Prairie Dog | `{4}{w}: until end of turn, if you would put 1 or more +1/+1 counters on a creature you control, put that many plus 1 +1/+1 counters on it instead.` |
| Pride of Conquerors | `if you have the city's blessing, those creatures get +2/+2 until end of turn instead.` |
| Prismatic Strands | `prevent all damage that sources of the color of your choice would deal this turn.` |
| Pulse of Llanowar | `if a basic land you control is tapped for mana, it produces mana of a color of your choice instead of any other type.` |
| Pyromancer's Gauntlet | `if a red instant or sorcery spell you control or a red planeswalker you control would deal damage to a permanent or player, it deals that much damage plus 2 to that permanent or player instead.` |
| Pyromancer's Swath | `if an instant or sorcery source you control would deal damage to a permanent or player, it deals that much damage plus 2 to that permanent or player instead.` |
| Quantum Riddler | `as long as you have 1 or fewer cards in hand, if you would draw 1 or more cards, you draw that many cards plus 1 instead.` |
| Quarum Trench Gnomes | `{t}: if target plains is tapped for mana, it produces colorless mana instead of white mana.` |
| Quest for Pure Flame | `remove 4 quest counters from ~ and sacrifice it: if any source you control would deal damage to a permanent or player this turn, it deals double that damage to that permanent or player instead.` |
| Queue of Beetles | `the stack is now first in, first out instead of last in, first out.` |
| Rain of Gore | `if a spell or ability would cause its controller to gain life, that player loses that much life instead.` |
| Rampaging Geoderm | `if it's attacking a battle, put a +1/+1 counter on it instead.` |
| Rancid Earth | `if there are 7 or more cards in your graveyard, instead destroy that land and ~ deals 1 damage to each creature and each player.` |
| Ravenous Tyrannosaurus | `excess damage is dealt to that creature's controller instead.` |
| Reality Twist | `if tapped for mana, plains produce {r}, swamps produce {g}, mountains produce {w}, and forests produce {b} instead of any other type.` |
| Reed Richards, Smartest Man | `the first time you would draw a card each turn except the first card you draw during each of your draw steps, you draw 4 cards instead.` |
| Regent's Authority | `if it's an enchantment creature or legendary creature, instead put a +1/+1 counter on it and it gets +1/+1 until end of turn.` |
| Retriever Phoenix | `as long as this card is in your graveyard, if you would learn, you may instead return this card to the battlefield.` |
| Ring of Ma'rûf | `{5}, {t}, exile ~: the next time you would draw a card this turn, instead put a card you own from outside the game into your hand.` |
| Ritual of Subdual | `if a land is tapped for mana, it produces colorless mana instead of any other type.` |
| Rix Maadi Reveler | `if ~'s spectacle cost was paid, instead discard your hand, then draw 3 cards.` |
| Rock Hydra | `for each 1 damage that would be dealt to ~, if it has a +1/+1 counter on it, remove a +1/+1 counter from it and prevent that 1 damage.` |
| Runed Terror | `instead of taking turns as normal, players take their phases sequentially.` |
| Samurai of the Pale Curtain | `if a permanent would be put into a graveyard, exile it instead.` |
| Sandman's Quicksand | `if this spell's mayhem cost was paid, creatures your opponents control get -2/-2 until end of turn instead.` |
| Scepter of Empires | `it deals 3 damage instead if you control artifacts named crown of empires and throne of empires.` |
| See the Unwritten | `if you control a creature with power 4 or greater, you may put 2 creature cards onto the battlefield instead of 1.` |
| Serra's Hymn | `sacrifice ~: prevent the next x damage that would be dealt this turn to any number of targets, divided as you choose, where x is the number of verse counters on ~.` |
| Sex Appeal | `if there are more people in the room of a different gender than you are as you cast this spell, prevent the next 6 damage this way instead.` |
| Shaman en-Kor | `{1}{w}: the next time a source of your choice would deal damage to target creature this turn, that damage is dealt to ~ instead.` |
| Sheltered Valley | `if ~ would enter, instead sacrifice each other permanent named ~ you control, then put ~ onto the battlefield.` |
| Shield Dancer | `{2}{w}: the next time target attacking creature would deal combat damage to ~ this turn, that creature deals that damage to itself instead.` |
| Silhouette | `if a spell or ability that targets that creature would cause a source to deal damage to that creature this turn, prevent that damage.` |
| Soltari Guerrillas | `{0}: the next time ~ would deal combat damage to an opponent this turn, it deals that damage to target creature instead.` |
| Soulfire Grand Master | `{2}{u/r}{u/r}: the next time you cast an instant or sorcery spell from your hand this turn, put that card into your hand instead of into your graveyard as it resolves.` |
| Spell Crumple | `if that spell is countered this way, put it on the bottom of its owner's library instead of into that player's graveyard.` |
| Statecraft | `prevent all combat damage that would be dealt to and dealt by creatures you control.` |
| Steer Clear | `~ deals 4 damage to that creature instead if you controlled a mount as you cast this spell.` |
| Stonewise Fortifier | `{4}{w}: prevent all damage that would be dealt to ~ by target creature this turn.` |
| Stormscale Anarch | `if the discarded card was multicolored, ~ deals 4 damage instead.` |
| Stubborn Denial | `if you control a creature with power 4 or greater, counter that spell instead.` |
| Sulfuric Vapors | `if a red spell would deal damage to a permanent or player, it deals that much damage plus 1 to that permanent or player instead.` |
| Suppressor Skyguard | `whenever a player attacks you, if that player has another opponent who isn't being attacked, prevent all combat damage that would be dealt to you this combat.` |
| Surprise, Nerd! | `if a creature would get + some amount of power or toughness until end of turn, instead it gets - that amount of power or toughness.` |
| Susan Foreman | `if you would planeswalk, instead look at the top 2 cards of your planar deck, put 1 on the bottom of your planar deck and the other on top, then planeswalk.` |
| Szadek, Lord of Secrets | `if ~ would deal combat damage to a player, instead put that many +1/+1 counters on ~ and that player mills that many cards.` |
| Teachings of the Archaics | `draw 3 cards instead if an opponent has at least 4 more cards in hand than you.` |
| The Big Idea | `tap 3 untapped brainiacs you control: the next time you would roll a 6-sided die, instead roll 2 6-sided dice and use the total of those results.` |
| The Girl in the Fireplace | `i — create a 1/1 white human noble creature token with vanishing 3 and "prevent all damage that would be dealt to ~."` |
| The Mindskinner | `if a source you control would deal damage to an opponent, prevent that damage and each opponent mills that many cards.` |
| Throne of Empires | `create 5 of those tokens instead if you control artifacts named crown of empires and scepter of empires.` |
| To the Slaughter | `if there are 4 or more card types among cards in your graveyard, instead that player sacrifices a creature and a planeswalker of their choice.` |
| Torrent of Lava | `as long as ~ is on the stack, each creature has "{t}: prevent the next 1 damage that would be dealt to ~ by ~ this turn."` |
| Twinstrike | `destroy those creatures instead if you have no cards in hand.` |
| Twists and Turns // Mycoid Maze | `if a creature you control would explore, instead you scry 1, then that creature explores.` |
| Ugin's Nexus | `if ~ would be put into a graveyard from the battlefield, instead exile it and take an extra turn after this 1.` |
| Valley Flamecaller | `if a lizard, mouse, otter, or raccoon you control would deal damage to a permanent or player, it deals that much damage plus 1 instead.` |
| Virtue of Strength // Garenbrig Growth | `if you tap a basic land for mana, it produces 3 times as much of that mana instead.` |
| Visions of Beyond | `if a graveyard has 20 or more cards in it, draw 3 cards instead.` |
| Wakandan Royal Guard | `if that creature is another hero, put 2 +1/+1 counters on it instead.` |
| Well-Laid Plans | `prevent all damage that would be dealt to a creature by another creature if they share a color.` |
| Wheel of Sun and Moon | `if a card would be put into enchanted player's graveyard from anywhere, instead that card is revealed and put on the bottom of that player's library.` |
| Winds of Qal Sisma | `if you control a creature with power 4 or greater, instead prevent all combat damage that would be dealt this turn by creatures your opponents control.` |
| Witch's Oven | `if the sacrificed creature's toughness was 4 or greater, create 2 food tokens instead.` |
| Woolly Razorback | `as long as ~ has an ice counter on it, prevent all combat damage it would deal and it has defender.` |
| Worship | `if you control a creature, damage that would reduce your life total to less than 1 reduces it to 1 instead.` |
| Zabaz, the Glimmerwasp | `if a modular triggered ability would put 1 or more +1/+1 counters on a creature you control, that many plus 1 +1/+1 counters are put on it instead.` |
| Éowyn, Lady of Rohan | `if that creature is equipped, it gains first strike and vigilance until end of turn instead.` |

### Unsupported Rooms (reference only; not actionable queue entries)

These explain the remaining Room coverage denominator and must not be treated as implementation work: `Crude Abattoir // Unsavory Kitchen`, `Solitary Study // Endless Corridor`. Both return `NEVER_SUPPORTED` because their Alchemy halves are a permanent non-goal.
