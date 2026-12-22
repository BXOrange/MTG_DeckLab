# Oracle parser: long-tail strategy

Goal: every Commander-legal card executable, except the permanent exclusions; banned and non-Commander-legal
cards are no goal. Open work: **PAR-353**, **PAR-355**, **ENG-79**, **ENG-80**, and the **MEC** tickets of
[BACKLOG.md](BACKLOG.md), one closing ticket per open card (`owner_of`). **PAR-354 was closed/retired on 2026-12-23**
(`Done_Backend.md`); the regex parser is frozen for general coverage. Parser recognition alone is not proof of gameplay
support.

## Sources of truth

- Open work: [BACKLOG.md](BACKLOG.md), [singletons.md](singletons.md).
- Delivered capabilities: [Done_Backend.md](Done_Backend.md).
- Version history: [PARSER_VERSION_HISTORY.md](../../backend/mtg_analyzer/parser/oracle/PARSER_VERSION_HISTORY.md).
- Permanent exclusions: [DEFERRED.md](DEFERRED.md).
- Implementation workflow: [extend-parser](../../.agents/skills/extend-parser/SKILL.md).
- Architecture: [atom/composition design](../concepts/14_PARSER_GRAMMAR_DESIGN.md).

## Where coverage stands

Measured on 2026-12-22 at PARSER_VERSION 1220 (`coverage_report.py --commander-legal-only --no-db` and
`backend/data/exports/slot-inventory/`; counts include hand-authored cards and exclude 48 sticker sheets from the
denominator):

- Commander-legal coverage **27,994 / 32,595 (85.9%)**, 168 permanently unsupported, **4,481 open**.
- By EDHREC rank (open cards from `novel_fillers.jsonl` at v1220): ranks 1–1,000 **0 open** (100.0%), ranks
  1,001–2,000 **10 open**, ranks 2,001–5,000 **359 open**, ranks 5,001–10,000 **928 open**, ranks 10,001–20,000
  **1,713 open**, ranks 20,001+ **1,470 open**, unranked **1 open**. **4,112 open cards (91.8%) rank below 5,000.**
- Open text: 7,022 unclaimed sentences on 4,481 cards (`report_slots.md`). Each card has one closing ticket in
  [BACKLOG.md](BACKLOG.md) (`CARD_OWNERS` MEC route, else `PAR-353`). Un-sets, the Horde deck and other cards outside
  Commander are parked ([DEFERRED.md](DEFERRED.md)).

How the number moved since the first measurement (2026-09-15, v393, 45.0%), the per-ticket coverage gains and the
older scans: [Done_Backend.md](Done_Backend.md) ("Coverage history before PAR-335").

Measurements use the ledger-backed `scripts/coverage_report.py` and its
`--commander-legal-only` scope; tests use isolated card/raw databases.

## What the open tail is made of (data mining, v1218)

The open sentences were compared with the 61,020 sentences of parser-MODELED cards (hand-authored cards excluded).
Prototype scripts and outputs: `backend/data/exports/slot-inventory-prototype-v1218/` (Git-ignored); PAR-355 makes
them a maintained tool.

| Level | Finding |
| --- | --- |
| Exact sentence | 6,419 distinct shapes among 7,150 sentences: looks unique |
| Attributes abstracted (types, subtypes, colours, players, zones, quantities, durations) | still 6,196 distinct: attributes are not what makes sentences unique |
| Words | 5 % of open sentences contain a word unseen in modeled text (281 such words): the vocabulary is finite |
| Verbs | every unknown action part uses one of 82 verbs, all implemented |
| Slot fillers | noun phrases 84 % known, verb × argument frames 88 %, conditions 44 %, amounts 45 % |
| Cards made only of known fillers | **1,815 (40 %)**, 167 in the top 5,000: the composition candidates |
| What the parser composes today | 205 cards (4 %) are pure composition gaps when each part is tested inside a known-good sentence |
| The other ≈ 2,700 cards | mostly miss one slot kind: noun phrase (606), frame (555), condition (409), amount (123); ≥ 90 % of novel fillers occur on one card |
| Context | 62 % of open sentences contain a back-reference ("that card", "the rest", "this way"); 34 % depend on the previous sentence |

**Reading.** The tail is a sparse cross-product of finite parts. It looks unique because the parser matches whole
sentence shapes (about 1,090 handler rows) and the IR welds attributes onto action types (1,140 param keys, 800 used
by one effect type, e.g. `damage.amount_if_kicked`). "Known" means the phrase occurs in some modeled sentence, not
that the parser reads it in every slot, so 40 % is a ceiling and 4 % today's floor.

## Strategy: frozen parser, single decoupled authoring queue (2026-12-23)

Spike data at v1219–1220 ended the broad slot-frame fallback track (`PAR-354`):

- **PAR-354** yielded 7 cards on day 1 (~2.8/worker-hr) and 6 new cards on day 2 (~2.2/worker-hr), with 5 of day 2's 6
  coming from widening existing regex rows rather than a new composition frame.
- The **1,800 "composition candidates" (40 %)** number is a loose substring-overlap ceiling (real carrier-test pure
  composition gaps: **205 / 4 %**). Spot-checks of top EDHREC candidates (`Skrelv, Defector Mite`, `Alexios, Deimos of
  Kosmos`, `All Will Be One`, `Norn's Annex`, `Daretti, Scrap Savant`, `Gonti, Lord of Luxury`, `Final Showdown`) were
  statics, Spree layouts, emblems, dynamic triggers, or face-down exile + any-mana casts — not verb-frame gaps.
- Over the same period, **PAR-353** authored 52 cards across 5 worker-waves (**~10.4 cards/worker-hr**), though
  39 / 94 attempted (**41.5 %**) hit `needs:`.

The plan going forward:

1. **Freeze the regex parser** (1,087 handler rows, 187 static rows, 81 line rows, 812 effect types, 783 param keys).
   No new whole-sentence rows or broad fallback tracks. Narrow parser changes happen only for correctness bugs or
   verified high-fan-out shared gaps (≥ 10–15 open cards).
2. **Prerequisites in parallel (`ENG-79`, `ENG-80`, `PAR-355`).** Speed up `--full-cache` and collection (`ENG-79`),
   move pure declarative specs out of eager-imported `.py` modules into validated data shards (`ENG-80`, stopping
   `card_catalogue/` from growing from 2,502 files to ~7,000), and add cluster-first queue mode (`PAR-355`).
3. **Lane 1 — High-fan-out `MEC` clusters** (worktrees + full suite / `--full-cache`). Cluster `needs:` notes and
   recurring skeletons (prefer ≥ 5–10 cards) into MEC tickets before brute-forcing cards that touch them. Check existing
   primitives via grep and `engine_bench.py primitives` first.
4. **Lane 2 — Decoupled `PAR-353` authoring** (runs continuously; never waits on Lane 1):
   - **Phase A:** remaining ranks ≤ 5,000 (**369 cards**, high player value) alongside Lane 1. (After Phase A, the
     owner may optionally switch long-tail work to `ANA-5` demand-driven gaps.)
   - **Phase B:** ranks > 5,000 **ordered by cluster & complexity** — 1-novel-filler cards (1,479 at v1220) grouped by
     shared filler/template first, then 2-filler (738), etc. — in batches of 30–50 once `ENG-80` lands.
   - **Phase C:** true 1-off rules nightmares last.
   - **Fast verification:** pure spec-data batches verify rulings, proportional behavioral tests, and
     `accept_authored.py` + the batch test only — no `frames.py` regen, no full 32k-test run, no synchronous wave
     barrier. Changes to shared engine, parser, or registry code still run `parser_probe.py diff` (if parser), full
     suite, and `--full-cache` at ticket close.

## Existing building blocks

These families exist; individual wording, scope and combinations may still fail.
Check their emitted specs and runtime before proposing another primitive.

| Family | Existing examples | Source |
| --- | --- | --- |
| Effects | Draw/discard, damage/life, tokens, destroy/exile/return, search/shuffle | [effect rows](../../backend/mtg_analyzer/parser/oracle/catalogue/effect_rows/) |
| Keywords | Flying, vigilance, trample, deathtouch, lifelink; cost-bearing keywords such as cycling | [keyword grammar](../../backend/mtg_analyzer/parser/oracle/catalogue/keywords.py), [binding](../../backend/mtg_analyzer/game/binding/core.py) |
| Composition | Sequences, optional payment, conditional bodies, delayed and granted abilities | [segmenter](../../backend/mtg_analyzer/parser/oracle/segmenter.py), [composition effects](../../backend/mtg_analyzer/game/effects/composition.py) |
| References | Previous targets, trigger subjects, objects affected “this way” | [binding](../../backend/mtg_analyzer/game/binding/core.py), [targeting](../../backend/mtg_analyzer/game/targeting.py) |
| Conditions/amounts | Conditions, counts, X and “for each” operands | [conditions](../../backend/mtg_analyzer/game/effect_conditions.py), [amounts](../../backend/mtg_analyzer/game/effect_amounts.py) |
| Static abilities | Filters, characteristic changes, hand-size modifiers | [static grammar](../../backend/mtg_analyzer/parser/oracle/catalogue/static_handlers.py), [continuous effects](../../backend/mtg_analyzer/game/continuous.py) |

## Acceptance

- Diagnostic combinations are candidates, not promised gameplay gains.
- Count each physical card once across phrases, packages and faces.
- Keep current-gate coverage, face completeness, binding and behavior evidence
  separate. Keyword recognition and registry membership alone are insufficient.
- Explain every loss; correctness fixes may remove false MODELED claims.
- Zero immediate gain does not exhaust discovery: inspect prerequisites,
  larger packages and opaque contexts.
- Complete supported-pool modeling requires no unresolved supported cards or
  relevant faces, successful binding and passing behavior-family tests.
  Coverage percentages alone do not prove all rules interactions correct.
