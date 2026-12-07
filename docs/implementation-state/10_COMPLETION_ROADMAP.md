# Completion Roadmap

The single, dependency-ordered plan for finishing the implementation. It
**sequences**; it deliberately does not restate scope. Every open item named
here is a ticket id in [`BACKLOG.md`](BACKLOG.md) — read that file for what
the work actually is.

Last re-evaluated against the code: **2026-12-07** (PARSER_VERSION 1175, PAR-335).

> **Ordering.** The 2026-12-07 priority directive put correctness and the IR
> metamodel (S0b) before coverage. It was removed when its tickets closed (ENG-73,
> see `Done_Backend.md`); its rules stay as the
> [standing metamodel rules](../concepts/14_PARSER_GRAMMAR_DESIGN.md#9-standing-metamodel-rules).
> Coverage is ordered by popularity (EDHREC rank buckets, weights in
> `backend/scripts/popularity.py`). This file sequences the long-lived tracks; it
> does not order tickets inside the parser program.

## Live sources this reconciles

- Granular open items: [`BACKLOG.md`](BACKLOG.md) (backend + frontend, as
  categorized tickets)
- Examples / parser-tail strategy: [`PARSER_LONG_TAIL.md`](PARSER_LONG_TAIL.md)
- Shipped: [`Done_Backend.md`](Done_Backend.md),
  [`Done_Frontend.md`](Done_Frontend.md)
- User-facing coverage: in-app **Engine-Status** tab
  (`../../frontend/src/js/implementationStatusView.js`)
- Oracle parser design: [`09_ORACLE_EFFECT_PARSER.md`](../concepts/09_ORACLE_EFFECT_PARSER.md)
- Rule lookups: [`Reference/rules_wiki/`](../Reference/rules_wiki/) (`RULE <n>` → CR line)

---

## Where we are

The **rules engine is built and green** (29,889 backend tests passed, 14 skipped, in the
`--full-cache` run at PARSER_VERSION 1175):
the full turn/stack/priority/SBA loop, London mulligan, targeting, the whole
mana model (including RULE 605.3a spend restrictions and triggered mana
abilities), the RULE 613 layer system, the complete RULE 508/509 combat
restriction/requirement/multi-block family, the RULE 702 keyword catalogue
bound to real behaviour, RULE 616 replacement effects, commander damage +
tax, and every card-type structure except two (below) — Adventure, Split/
Fuse, Saga, DFC/MDFC, Class/Leveler, and **Battles (RULE 310)**, plus the
designation subsystems (Emblems 114, Monarch 726, Initiative 727, The Ring
701.51, Rad counters 729) and energy (122).

Three product surfaces sit on that one engine: **Goldfisch** (solo),
**Replay/Puzzle** (build an arbitrary board and play from it), and
**Multiplayer** — a real two-seat table with RULE 117 priority played out
for real, hidden-zone redaction per perspective (RULE 400.2), concede
(104.3a), take-backs, reconnect-by-name with disconnect/idle timers, and
seat-filling bots that act only through the client surface.

**The dominant remaining gap is unchanged and singular: card text does not
yet fully become behaviour.** A spell or ability does something only if its
card is hand-authored in `game/card_catalogue/` **or** the oracle-text
parser recognizes every one of its clauses as `MODELED` (fail-closed —
never half-resolved). That is **78.2% of the Oracle universe: 27,714 of 35,444
cards, PARSER_VERSION 1175** (Commander-legal: 27,156 / 32,595 = 83.3%), and by
popularity **99.4%** of the EDHREC top 500, 96.4% of the top 1,000, 89.4% of the top
2,000 and 83.3% of the top 5,000 (`scripts/coverage_report.py`; current state and
open-card scan in [`PARSER_LONG_TAIL.md`](PARSER_LONG_TAIL.md)). Re-measure before
trusting the figure.

Everything else open is narrow, additive, and independent of that: two card
types, a set of named mechanics with no primitive yet, engine rough edges,
scaling the table past two seats, and the product track (LLM analysis,
accounts).

---

## Comprehensive-Rules coverage at a glance

| CR area | State | Notes |
| --- | --- | --- |
| 100–123 Game concepts | ✅ | mana, life, damage, counters, targets, costs, timing, tokens, Emblems (114), energy/experience (122). Stickers (123) are a **permanent non-goal, never to be implemented** — the parser classifies any mentioning card `NEVER_SUPPORTED`, kept out of both the coverage count and the backlog ranking. |
| 200–213 Parts of a card | ✅ | Card model complete; loyalty and defense (210) both tracked and playable. |
| 300–315 Card types | ✅ | Every type modeled — Aura/Equip/Fortify/Reconfigure attachment, Adventure, Split/Fuse, Saga, DFC/MDFC, Class/Leveler, Battles (310), **Dungeons (309)** and face-down permanent states (morph/megamorph/disguise/manifest/cloak, RULE 708). What's left is card *text*, not card types: some dungeon rooms' effects, [PAR-13]. |
| 400–408 Zones | ✅ | all seven zones, incl. RULE 400.2 per-perspective redaction and RULE 400.7 new-object identity on zone change. |
| 500–514 Turn structure | ✅ | complete, walked from a sequence with skip effects. |
| 600–616 Spells/abilities/effects | ✅ | casting/activated/triggered/static/mana/replacement/loyalty/layers (613) all complete; the former `ENG-3`–`ENG-14` residue is closed. |
| 700–734 Additional | ◐ | SBAs (704) complete; the RULE 702 keyword catalogue is recognized *and* bound; keyword *actions* (701) partial — the named gaps are the `MEC` tickets. Copying (707) is now a true layer-1 continuous effect. Monarch (726)/Initiative (727)/The Ring (701.51)/Rad counters (729) done, including all three of RULE 727.2's inherent abilities now that venturing (701.49) exists. Face-down objects (708) and manifest/cloak (701.40/701.58) done. |
| 800–811 Multiplayer | ◐ | A table of **two to four** plays for real: APNAP priority all the way round, per-opponent attack declaration (508.1a), concede (104.3a), the RULE 800.4a deferred board cleanup. Range-of-influence and attack-multiple-players variants are unmodeled, and the **team** variants (809/810/811 — shared turns and life totals) are a turn-loop project, [PLR-14]. Bots in a pod pick their opponent by list order rather than judgement, [PLR-8]. |
| 900–905 Casual variants | ✅ | Commander (903) — damage, command zone, tax (903.8); **Planechase (901)** — planar deck, planar die, chaos, planeswalking, phenomena; **Vanguard (902)** — avatar plus hand/life modifiers; **Archenemy (904)** — scheme deck, set in motion, ongoing schemes. Formats are a record now (`models/game_format.py`), not scattered ints. Their *card texts* are long-tail parser work, [PAR-13] — and no UI ever passes a `game_format`, so they are reachable only from Python, [PLR-13]. |

---

## Milestones

Milestone ids are **stable**: M2/M3/M4/M5 stay numbered after closing so the
code comments citing them keep resolving. Frontend work is called out per
milestone and can proceed in parallel once the backend seam exists.

### Closed

- **M2 — parametric keyword binding.** Every parametric keyword this engine
  models binds onto `GameObject.parametric_keywords` *and* consumes it. No
  open residue (hexproof-*from*'s lost quality closed, `Done_Backend.md`).
- **M3 — layer system (RULE 613).** All layers implemented, no open residue
  (the former `ENG-8`/`ENG-9`/`ENG-10` deliberate scopings are all closed).
- **M4 — permanent subsystems.** All four shipped, engine-side and UI.
- **M5 — interactive priority & multiplayer** (shipped 2026-07-22, bots
  2026-07-27). Note the legacy `POST /api/game/multiplayer` is *still* a 501
  and that is **correct, not a gap** — it is the superseded seat-less entry
  point; the live surface is `/api/multiplayer/*` plus `/ws/lobby`. Residue,
  all narrow: [PLR-8] (bots in a pod), [PLR-3], [PLR-5],
  [PLR-6], [PLR-7]. Subset attacker
  declaration (ENG-15/VIS-3) turned out to already be shipped — closed,
  `Done_Backend.md`/`Done_Frontend.md`.

### M1 — Oracle-effect parser (keystone; a standing program, not a finite batch)

**Goal:** arbitrary `oracle_text` → `AbilitySpec` IR → `GameEffect`, so a
spell resolves without a hand-authored catalogue entry. Design:
[`09_ORACLE_EFFECT_PARSER.md`](../concepts/09_ORACLE_EFFECT_PARSER.md).

This is the critical path and the only open item with no end state. Work it
two ways, in this order of preference:

1. **Named parser gaps** — the open `PAR` tickets, each a concrete
   recognition shape blocking an identified cluster.
2. **Mechanics with no engine primitive at all** — the `MEC` tickets.
   Only a primitive verified absent (grep first) is a `MEC` ticket; the rest is parser work.
   Size a candidate against the real cache before trusting its ticket's
   own estimate — MEC-2's "~63 cards", MEC-3's "one blocked real card" and
   MEC-12(a)'s "one card" were all wrong, in both directions
   (`engine_bench.py cards '<mechanic>'`).
3. **The indefinite tail** — the family tickets of the completeness rule in `BACKLOG.md`, whose method, recurring lessons and
   worked samples live in [`PARSER_LONG_TAIL.md`](PARSER_LONG_TAIL.md).

Rank candidates by popularity-weighted whole-card unlock per effort
(`find_fragments.py --axes`, `parser_probe.py rank --weighted`) rather than by
intuition or raw card counts, and bump `PARSER_VERSION` in the same session you add a handler.

**Unblocks:** everything meant by "most decks are playable".

### M6 — Card-type structures (done)

- **Done:** Adventure (716), Split/Fuse (709), Saga (715), DFC transform/
  MDFC, Class (717)/Leveler (711), **Battles (310)**, Emblems (114),
  Monarch (726)/Initiative (727), Rad counters (729), **Dungeons (309)** +
  venturing (701.49) + RULE 727.2's full trigger set, **face-down
  permanents (708)** — morph/megamorph/disguise/manifest/cloak — a widened
  RULE 603.1/500.7 **trigger-condition vocabulary**, and the RULE 9 casual
  variants **Planechase (901)/Vanguard (902)/Archenemy (904)** behind a
  `GameFormat` record.
- **Open:** nothing structural — no card type is left to model, and the
  `TYP` category is retired. The residue moved to the sections it actually
  belongs to: card *text* on the new pools is parser work ([PAR-13] dungeon
  rooms + plane/scheme bodies, an enumerable corner of the parser tail),
  and *reaching* the RULE 9 variants at all is a lobby gap ([PLR-13] — the
  engine takes a `game_format`, no UI passes one). The RULE 809/810/811
  **team** variants are likewise a seats-and-turn-loop project, [PLR-14],
  wanting [PLR-13] first.
- **Permanent non-goals, not gaps:** Stickers (123) and Attractions (718) —
  neither will be implemented; stickers are enforced at the parser level as
  a `NEVER_SUPPORTED` verdict distinct from `UNMODELED`. Vanguard (902)
  beyond its already-shipped hand-size/life-total modifiers — no per-seat
  avatar picker, no parser handlers for individual avatars' rules text;
  its ~107 avatars are already excluded from the card cache entirely
  (`scripts/import_bulk.py`'s `_SKIP_LAYOUTS`), so they can't reach the
  parser's coverage ranking regardless. See BACKLOG.md's MEC callout.

### M7 — Product features (parallel track, no rules-engine dependency)

- **Deck analysis (UC2):** the static/heuristic half ships client-side
  (mana curve, types, land archetypes, Command Zone categories, a
  Commander-Brackets heuristic).
- **Auth & persistence:** [PLR-9] accounts (saved decks are unscoped until
  this exists) → [PLR-10] game history.
- **Bot AI (UC5):** seats are filled and playing; what's open is judgment —
  [PLR-7] a bot that weighs lines rather than taking the first legal offer.

---

## Suggested sequencing

```code
M1 (parser gaps → mechanics → tail)  ── standing; the ONLY path to "most decks playable"
M6 residue ([PAR-13] card text → folds into M1's tail; [PLR-13] format switch → [PLR-14] teams)
M5 residue ([PLR-8] bots in a pod)                              ── independent
M7 ([PLR-9] → [PLR-10])                           ── independent
M2 / M3 / M4 ── closed, no open residue
```

**Critical path to "most decks are playable":** M1, alone. Two-player play
already works at two seats. Everything in M6/M7 is additive and can be taken
in any order, by anyone, at any time.
