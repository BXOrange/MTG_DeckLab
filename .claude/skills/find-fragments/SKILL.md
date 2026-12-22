---
name: find-fragments
description: Mine the still-open Commander-legal card pool clause by clause — record which exact oracle clause the parser leaves unclaimed, group the clauses by template and trigger/body axis, rank groups by how many cards they would unlock, and turn the top groups into an implementation plan. Use when asked which parser phrases are still open, to size the remaining parser tail, to choose the next PAR/MEC/singleton work from data, or to replace guesswork plans with a measured fragment list. Ships find_fragments.py.
---

# find-fragments

Card-by-card, clause-by-clause data mining of what the parser still misses.
`commander_tail_report.py` buckets whole *cards*; this skill goes one level
down and ranks *clauses*, by cards **unlocked** (a card counts only once all
its real open clauses are covered). Read-only: it never writes `coverage.db`.

## 1. Scan

```bash
cd backend
venv/bin/python ../.claude/skills/find-fragments/scripts/find_fragments.py            # full pool, several minutes
venv/bin/python ../.claude/skills/find-fragments/scripts/find_fragments.py --limit 400  # smoke test
```

Writes to `backend/data/exports/` (Git-ignored), named with the parser version:

- `offene-fragmente-<date>-v<N>.jsonl` — one row per open **sentence**: `card`,
  `type_line`, `clause` (the sentence), `parent_clause`, `sentence_index`,
  `previous_sentence`, `claims_with_previous`, `template`, and
  `kind`/`head`/`head_template`/`body_template` (trigger/cost head split via
  `CompositionProbe`).
- `offene-fragmente-<date>-v<N>-gruppen.md` — grouped ranking: templates, body
  templates, heads, and the wrapper-only "re-measure" cards.

Clauses are split at sentence boundaries (`SENTENCE_BOUNDARY_RE`) and each
sentence is checked alone; only the unclaimable ones become fragments.
`claims_with_previous=true` means the sentence claims together with its
predecessor, i.e. the gap is a cross-sentence reference ("it", "the rest",
"the copy"), one binding mechanism rather than a missing phrase handler.
Splitting at "and" was measured and is not worth it: the missing half is a
specific phrase, and bare halves lack their subject.

Wrapper headers and modal bodies that already claim alone are not fragments
(same filter as `commander_tail_report.analyse_card`). Parser version moves
with every batch, so never reuse an old file: rescan after each batch.

## 2. Group and rank

Add `--ngrams` (with `--from-jsonl` to skip the scan) for the blocker-phrase
view: `offene-fragmente-<date>-v<N>-phrasen.md` lists word sequences that sit
mostly in open cards (`share` = open cards / all pool cards with the phrase;
`nur` = upper bound on unlocks). Co-occurrence, not proof. `--ablate` deletes
each top phrase from its sentences and re-checks the remainder (`Rest claimt`):
high = removable modifier that blocks the sentence (a cheap handler), 0 = core
construct (needs grammar; deletion just breaks the sentence, so it says nothing
about the cause). Read it as a hint and confirm with `parser_probe`.


The `-gruppen.md` ranks greedily: `marginal` = extra cards unlocked given the
templates picked above, `solo` = cards whose every open clause is that one
template, `touched` = cards containing it at all. `--from-jsonl FILE` regroups an existing scan in seconds. Then sweep the axes the
exact-template check misses (singleton-sweeper method): tight regexes over the
JSONL for phrase families, e.g. a shared trigger head or modifier.

`--slots` decomposes each open sentence into atoms (`ATOM_SEPARATOR_RE`),
drops atoms that claim with a subject prefix or with a stand-in antecedent for a
back-reference (counted as binding gaps, not missing blocks), tags the rest with
slots (action, object, scope, duration, quantity, condition, reference, zone)
and ranks slot *combinations* by open share against a 6000-card modelled
baseline: `offene-fragmente-<date>-v<N>-slots.md`. It needs the card cache.

`--axes` also prints a one-line rank-bucket histogram of all open cards and, in
`…-achsen.md`, a "Beliebtheit" table that ranks the packages by weighted whole-card
unlock per effort (PAR-335); the older `Pakete` table and its columns are unchanged.

`--axes` (module `fragment_axes.py`) assigns every open sentence to exactly one
work package and writes `…-achsen.md` plus `…-zuordnung.jsonl`. Classes: `BIND`
(claims with its predecessor), `HEAD` (only the trigger/cost head is missing),
`MOD` (deleting one modifier repairs it), `REF` (a stand-in antecedent repairs
it), `CORE` (no single-axis repair; filed under its operation family, or under
singleton review when no family pattern matches). For `MOD` a substitution probe
says whether the vocabulary is missing (`vokabel`: a known-good filler claims) or
the row does not offer the slot at all (`slot`). The run exits non-zero if an
open card is left without a package, so the packages always cover the scanned
pool. Counts are upper bounds from deletion probes, not promised unlocks.

`--all-cards` scans the whole card cache instead of the Commander-legal pool;
its outputs carry `-vollpool` in the name. An empty card cache aborts the scan
(reseed with `python scripts/import_bulk.py --reseed-only`).

`scripts/generalization_matrix.py` is a separate probe of the parser itself:
a verb × object-form grid showing which object phrases each verb row accepts.
Empty columns are object forms the shared grammar lacks; re-run it after any
object-grammar ticket.

## 3. Classify each top group

- **PAR-354** (composition): every slot filler of the group already occurs in parser-modeled text
  (slot inventory below); extend the slot-frame fallback, never add a whole-sentence shape row.
- **MEC**: grep for an existing primitive first (`game-engine`, `engine_bench.py`);
  only a verified absent primitive is MEC, and a MEC ticket includes its parser.
  Route its cards in `CARD_OWNERS`.
- **PAR-353** (authoring): everything else, hand-authored by popularity (`hand-author-card`).

### Slot inventory (PAR-355)

The slot inventory splits each open sentence into slot fillers (noun phrase, verb frame, condition,
amount, zone, duration) and checks each against the fillers of parser-modeled sentences. A card whose
fillers are all known is a **composition candidate** (PAR-354); for every other card it lists the novel
fillers by slot kind, which says which MEC primitive or authoring work it needs. The v1218 prototype and
its numbers are in `backend/data/exports/slot-inventory-prototype-v1218/README.md` (Git-ignored);
PAR-355 ports it to `scripts/slot_inventory.py` here. Until then, read candidates from the prototype's
`composition_candidates.txt` and treat its counts as ceilings (regex extraction, "known" = occurs
somewhere, not readable in every slot).

## 4. Plan

Draft the plan with the user before filing. File tickets via `ticket-management`
(terse BACKLOG entries, no narrative). Order by **popularity-weighted** whole-card
unlocks per effort
([§9 rule 7](../../../docs/concepts/14_PARSER_GRAMMAR_DESIGN.md#9-standing-metamodel-rules)),
not by raw `nur` / `solo` counts. `--axes` prints this ranking itself (see the
"Beliebtheit" section of `…-achsen.md`): per package the `Score` = weight of the `nur`
cards / `Aufwand` (distinct sentence templates), plus the bucket counts top 500 / 1,000 /
2,000 / 5,000 / rest / unranked. Ranks come offline from the raw store; the weight
formula (32 / 16 / 8 / 4 / 1 for the ranked buckets, 0.5 unranked) and its reason live
in `backend/scripts/popularity.py`. Unranked cards never crash a report and weigh least.
The priority directive at the top of `BACKLOG.md` overrides any ranking while it exists.

## Rules

- The `--axes` assignment (every open card in exactly one package) says where a
  card belongs, not when it is worked. A package's `nur` count over the whole pool
  is dominated by cards nobody plays: since v912 the median EDHREC rank of
  unlocked cards was about 16,000.
- Packages say what kind of gap a card has, not who closes it. Every open card has one closing
  ticket, `owner_of` in `fragment_axes.py` (checked by `backend/tests/test_par_card_owners.py`): its
  `CARD_OWNERS` MEC route, else PAR-354 if it is a composition candidate (slot inventory), else PAR-353
  (authoring). The "Tickets" table of `…-achsen.md` prints that split. `GAP_NOTES` keeps per-card hints
  and routes nothing.

- A MODELED verdict is not runtime proof: execute newly unlocked cards
  (`engine_bench.py`); wrong-but-MODELED keeps turning up.
- A second deferral means hand-author or promote; finish tickets, no residue.
- Never point `MTG_CACHE_DIR` at the production cache when running tests.
