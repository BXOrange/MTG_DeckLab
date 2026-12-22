# Completion Roadmap

The single, dependency-ordered plan for finishing the implementation. It
**sequences**; it deliberately does not restate scope. Every open item named
here is a ticket id in [`BACKLOG.md`](BACKLOG.md) — read that file for what
the work actually is.

Last re-evaluated against the code: **2026-12-22** (PARSER_VERSION 1218, two tracks over one queue).

> **Ordering.** The 2026-12-07 priority directive put correctness and the IR
> metamodel (S0b) before coverage. It was removed when its tickets closed (ENG-73,
> see `Done_Backend.md`); its rules stay as the
> [standing metamodel rules](../concepts/14_PARSER_GRAMMAR_DESIGN.md#9-standing-metamodel-rules).
> The 2026-12-22 priority directive at the top of `BACKLOG.md` orders the M1 work
> (fast test loop first, then the two tracks below). Inside a track, coverage is
> ordered by popularity (EDHREC rank buckets, weights in `backend/scripts/popularity.py`).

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

The **rules engine is built and green** (30,556 backend tests passed, 21 skipped, in the
`--full-cache` run at PARSER_VERSION 1193):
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
never half-resolved). That is **85.6% of the Commander-legal pool: 27,916 of 32,595
cards, PARSER_VERSION 1218**, with 4,559 Commander-legal cards open and 168 permanently
unsupported. By popularity band: **100%** of ranks 1–500, 99.8% of 501–1,000, 98.3%
of 1,001–2,000 and 86.5% of 2,001–5,000; 4,134 of the open cards rank below 5,000
(`scripts/coverage_report.py --commander-legal-only --no-db`; current state and
open-card analysis in [`PARSER_LONG_TAIL.md`](PARSER_LONG_TAIL.md)). Banned and
non-Commander-legal cards are no goal. Re-measure before trusting the figure.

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
| 300–315 Card types | ✅ | Every type modeled — Aura/Equip/Fortify/Reconfigure attachment, Adventure, Split/Fuse, Saga, DFC/MDFC, Class/Leveler, Battles (310), **Dungeons (309)** and face-down permanent states (morph/megamorph/disguise/manifest/cloak, RULE 708). What's left is card *text*, not card types: some dungeon rooms' effects, part of the M1 tail. |
| 400–408 Zones | ✅ | all seven zones, incl. RULE 400.2 per-perspective redaction and RULE 400.7 new-object identity on zone change. |
| 500–514 Turn structure | ✅ | complete, walked from a sequence with skip effects. |
| 600–616 Spells/abilities/effects | ✅ | casting/activated/triggered/static/mana/replacement/loyalty/layers (613) all complete; the former `ENG-3`–`ENG-14` residue is closed. |
| 700–734 Additional | ◐ | SBAs (704) complete; the RULE 702 keyword catalogue is recognized *and* bound; keyword *actions* (701) partial — the named gaps are the `MEC` tickets. Copying (707) is now a true layer-1 continuous effect. Monarch (726)/Initiative (727)/The Ring (701.51)/Rad counters (729) done, including all three of RULE 727.2's inherent abilities now that venturing (701.49) exists. Face-down objects (708) and manifest/cloak (701.40/701.58) done. |
| 800–811 Multiplayer | ◐ | A table of **two to four** plays for real: APNAP priority all the way round, per-opponent attack declaration (508.1a), concede (104.3a), the RULE 800.4a deferred board cleanup. Range-of-influence and attack-multiple-players variants are unmodeled, and the **team** variants (809/810/811 — shared turns and life totals) are a turn-loop project, parked as PLR-14 in [DEFERRED.md](DEFERRED.md). |
| 900–905 Casual variants | ✅ | Commander (903) — damage, command zone, tax (903.8); **Planechase (901)** — planar deck, planar die, chaos, planeswalking, phenomena; **Vanguard (902)** — avatar plus hand/life modifiers; **Archenemy (904)** — scheme deck, set in motion, ongoing schemes. Formats are a record now (`models/game_format.py`), not scattered ints. Their *card texts* are not Commander-legal and lie outside the M1 goal. |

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
  point; the live surface is `/api/multiplayer/*` plus `/ws/lobby`. No open residue
  (bots in a pod, timers and the smart bot are closed). Subset attacker
  declaration (ENG-15/VIS-3) turned out to already be shipped — closed,
  `Done_Backend.md`/`Done_Frontend.md`.

### M1 — Oracle-effect parser and card authoring (keystone)

**Goal:** every Commander-legal card is executable (`MODELED` or `AUTHORED`), except the permanent
`NEVER_SUPPORTED` verdicts. Design: [`09_ORACLE_EFFECT_PARSER.md`](../concepts/09_ORACLE_EFFECT_PARSER.md),
[`14_PARSER_GRAMMAR_DESIGN.md`](../concepts/14_PARSER_GRAMMAR_DESIGN.md).

The re-plan of 2026-12-22 (data-mined at v1218; evidence in `Done_Backend.md`, "Two tracks over one queue",
and [`PARSER_LONG_TAIL.md`](PARSER_LONG_TAIL.md)) found that the open tail is a sparse cross-product of finite
parts, not unique sentences: up to about 40 % of the open cards are made only of slot fillers the parser already
reads elsewhere. Every open card has exactly one closing ticket (`owner_of`; rules in the PAR section of
`BACKLOG.md`). The order of work:

0. **Fast loop** (ENG-79, PAR-355) — parallel tests and pool parse, and the slot inventory that produces the work
   queue. Both tracks depend on it.
1. **Composition** (PAR-354, one worker, serial) — a fail-closed slot-frame fallback for sentences that stay
   unclaimed, emitting only existing instructions and composition nodes. A three-day spike decides whether it
   keeps its candidates or hands them to authoring.
2. **Authoring** (PAR-353, up to three card-author workers in parallel) — every card with a novel slot filler, by
   EDHREC rank. Shapes with fewer than 3 open cards are always authored, never parsed.
3. **Missing primitives** (MEC, one worker per engine area) — clustered from authoring `needs:` notes and fallback
   refusals, only after a grep and `engine_bench.py` confirm the gap.

Measure with `coverage_report.py --commander-legal-only --no-db`, `find_fragments.py --axes` and the slot
inventory; bump `PARSER_VERSION` in the same session you change the parser.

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
- **Open:** nothing structural. Dungeon rooms that Commander-legal cards reach belong to the M1 tail; plane and
  scheme texts do not. The RULE 809/810/811 **team** variants are parked as PLR-14 in
  [DEFERRED.md](DEFERRED.md).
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
- **Auth & persistence:** accounts with per-player decks and assets are shipped.
- **Bot AI (UC5):** the smart bot is shipped ([SMART_BOT.md](../Reference/SMART_BOT.md)).
- **Open:** the product tickets in [`BACKLOG.md`](BACKLOG.md) (`VIS`, `ANA`, `REL`).

---

## Suggested sequencing

```code
M1 (fast loop → composition ∥ authoring ∥ primitives)      ── the path to 100 % Commander-legal
Product tickets (VIS / ANA / REL)                         ── independent
M2 – M6 ── closed, no open residue
```

**Critical path:** M1, alone. Everything else is additive and can be taken in any order.
