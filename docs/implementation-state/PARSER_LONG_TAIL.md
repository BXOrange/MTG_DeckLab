# Oracle parser: long-tail strategy

Goal: every Commander-legal card executable, except the permanent exclusions; banned and non-Commander-legal
cards are no goal. Open work: PAR-353, PAR-354, PAR-355 and the MEC tickets of [BACKLOG.md](BACKLOG.md), one closing
ticket per open card (`owner_of`). Parser recognition alone is not proof of gameplay support.

## Sources of truth

- Open work: [BACKLOG.md](BACKLOG.md), [singletons.md](singletons.md).
- Delivered capabilities: [Done_Backend.md](Done_Backend.md).
- Version history: [PARSER_VERSION_HISTORY.md](../../backend/mtg_analyzer/parser/oracle/PARSER_VERSION_HISTORY.md).
- Permanent exclusions: [DEFERRED.md](DEFERRED.md).
- Implementation workflow: [extend-parser](../../.agents/skills/extend-parser/SKILL.md).
- Architecture: [atom/composition design](../concepts/14_PARSER_GRAMMAR_DESIGN.md).

## Where coverage stands

Measured on 2026-12-22 at PARSER_VERSION 1218 (`coverage_report.py --commander-legal-only --no-db`; counts include
hand-authored cards and exclude sticker sheets from the denominator):

- Commander-legal coverage **27,916 / 32,595 (85.6%)**, 168 permanently unsupported, **4,559 open**.
- By EDHREC rank (covered / open, share covered): top 500 495 / 0 (100.0%), top 1,000 496 / 1 (99.8%), top 2,000
  980 / 17 (98.3%), top 5,000 2,594 / 406 (86.5%), rest 23,333 / 4,134 (84.9%), unranked 18 / 1 (94.7%).
  Popularity orders the work; weights live in `backend/scripts/popularity.py`.
- Open text: 7,150 unclaimed sentences on 4,557 cards (the slot-inventory corpus below). Each card has one closing
  ticket in [BACKLOG.md](BACKLOG.md). Un-sets, the Horde deck and other cards outside Commander are parked
  ([DEFERRED.md](DEFERRED.md)).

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

## Strategy: two tracks over one queue

1. **Composition (PAR-354).** A fail-closed slot-frame fallback that runs only on sentences left unclaimed (so it
   cannot shadow an existing claim): one frame per verb with role slots (agent, patient, zones, amount, condition,
   duration, rider), fillers from the existing sub-grammars, output only existing instructions and the composition
   nodes `seq`, `if_else`, `optional`, `for_each`, `bind`. It refuses where RULE 608.2 simultaneity, choice timing
   or the choosing player is unclear. A three-day spike on the top two verb families decides whether it keeps its
   candidates; the measure is cards/day against the authoring track.
2. **Authoring (PAR-353).** Every card with a novel filler is hand-authored by EDHREC rank, up to three workers in
   parallel, each with one executed test per card. Engine changes beyond a small hook become `needs:` notes.
3. **Primitives (MEC).** `needs:` notes and fallback refusals are clustered into MEC tickets (grep and
   `engine_bench.py primitives` first), one worker per engine area.
4. **Fast loop first (ENG-79, PAR-355).** Parallel tests and pool parse keep each milestone's verification in
   minutes, and the slot inventory regenerates the queue after every batch.

Each newly covered card is verified whole: parse → bind → execute, including nested effects and relevant faces,
near misses, optional choices, changed or illegal targets, reference lifetimes and clone/undo. A ticket milestone
runs the backend suite; a parser change also runs `parser_probe.py diff` (0 lost or changed modeled specs) and
`--full-cache` at ticket close.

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
