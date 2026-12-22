---
name: extend-parser
description: Extend the oracle-text parser in backend/mtg_analyzer/parser/oracle/ — add or widen an effect/static/trigger handler so more cards become MODELED. Use when asked to raise parser coverage, close a PAR-* backlog ticket, make specific cards playable/parse, add a handler for an oracle template, or work the parser long tail. Ships parser_probe.py, which answers "which real cards would this actually unlock" and "did my regex break anything" in ~5s each against the full 34k-card cache.
---

# Extending the oracle parser

The pipeline is `normalize` → `segmenter` → `catalogue/handlers` →
`gate.parse_oracle`, fail-closed: a card is `MODELED` only when **every** one
of its clauses is claimed. That gate is what makes naive parser work expensive
— a handler that looks like it unlocks 200 cards routinely unlocks 5, and a
widened regex silently breaks cards nobody was looking at.

`scripts/parser_probe.py` (in this skill) exists to make both of those facts
visible in seconds instead of at review time. A full re-parse of the cache is
~4s, so **never reason about which cards a change affects — measure it.**

```bash
cd backend && source venv/bin/activate     # or use venv/bin/python directly
PROBE=../.claude/skills/extend-parser/scripts/parser_probe.py
```

## Binding rules before anything else

- **The metamodel rules in
  [14_PARSER_GRAMMAR_DESIGN.md §9](../../../docs/concepts/14_PARSER_GRAMMAR_DESIGN.md#9-standing-metamodel-rules)
  are binding.** In short: no new effect type without an `isa.py` classification and
  a reason; no new param key without searching the existing synonyms; categorical
  values (subtypes, types, colors, keywords, counter kinds) come from the CR
  vocabularies, never from a captured word or suffix stripping; card-specific
  behaviour goes to `game/card_catalogue/`.
- **Read the priority directive at the top of
  [BACKLOG.md](../../../docs/implementation-state/BACKLOG.md) first.** It decides which
  tickets are eligible and may forbid new effect types or param keys for the time
  being. It overrides the cards-per-effort ranking below.
- **Rank by popularity, not raw card count (§9 rule 7).** The probe reads
  `edhrec_rank` offline from the raw store: `rank` prints the rank-bucket histogram of
  the open cards and, with `--weighted`, ranks templates by weighted SOLO unlock;
  `blocked` prints the buckets of its SOLO and also-blocked cards and lists the most
  popular cards first. Weights: `backend/scripts/popularity.py`. Popularity orders the work;
  the goal is every Commander-legal card, so nothing is dropped for a low rank.

## The loop

### 1. Pick the target, then check what it's really worth

```bash
python $PROBE rank --top 40                  # live processing list
python $PROBE rank --grep 'monstrous'        # ranked, filtered to a family
python $PROBE rank --by line                 # group by whole unclaimed line (default: --by span)
python $PROBE rank --joint --top 40          # conjunctive repair packages, unique-card gains
python $PROBE rank --weighted --top 40       # same templates ranked by EDHREC-weighted SOLO unlock
```

`rank --by span` builds a full-pool occurrence graph, retaining card, face,
block and parsing context. Known modal headers and successful sibling modes
remain in unresolved-line accounting but do not become repair capabilities;
unrecognized wrappers and unexplained failures remain explicit blockers.
Opaque blockers are never offered as hypothetical repairs. `--by line` keeps
the whole authoritative gate-unclaimed line instead.

`--joint` ranks shared capabilities against **all** each card's requirements,
retaining zero-SOLO groups. Requirements are conjunctive prerequisites of a
card; a trigger head and its body do not imply a global dependency on one
another. Complete card packages are retained regardless of size; connected
unions are explored up to `--max-package` (default 4), with explicit reporting
if the candidate budget truncates exploration. Counts are unique card names,
not occurrence sums. These are hypothetical grammar repair estimates, never
proof of modeled gameplay. The graph does not alter gate verdicts or the ledger.

Then — **always, before writing any regex** — find out how many of those cards
a handler would genuinely finish:

```bash
python $PROBE blocked '<regex over unclaimed clauses>'
```

It splits the matching cards into **SOLO** (this is their only unclaimed
clause → the handler makes them `MODELED`) and **ALSO BLOCKED** (they stay
`UNMODELED` regardless; EDHREC bucket counts for both groups, most popular
cards first), prints the other clauses holding the second group
back, and ranks that residue. Typical result: a template ranked at 27 cards is
a solo blocker on 5. Two lessons fall out of one command — the ranking is an
upper bound, and the residue ranking usually names the *next* handler, so
taking two adjacent ones together is often worth several times either alone.

**Before adding a row for one phrase, ask which half is missing.** `blocked`
counts a clause as one unit, so a trigger head that fronts fifty bodies the
parser already handles looks like fifty different gaps:

```bash
python $PROBE composition summary            # H-B+ = trigger head is the ONLY gap
python $PROBE composition families           # ...by event family (cast / attack / enter…)
python $PROBE composition heads --family cast --top 40
python $PROBE composition mods               # which modifier axis ("if", "for each"…) repairs how many
python $PROBE composition mods --axis other   # every failing sentence one axis would repair, with cards
python $PROBE composition conds              # the leading-"if" conditions, by shape
```

A head that recurs with different bodies, or a modifier that repairs hundreds
of sentences, is an *axis* — widen the shared primitive (see handler-recipe.md's
"decompose into atomic grammar units"), don't add a row. Recorded 2026-09-21
at PARSER_VERSION 447: 849 cards were blocked only by their trigger head, 0 by
an activated-cost head, and connectives were not a lever (1 clause).

If the ranked template is a **block wrapper** (`choose <n> —`, a Saga chapter,
a Class level), it is usually a red herring: `gate.py` fail-closes the whole
block when one mode body fails and appends *every* body to `unclaimed`. Run
`blocked` on it and read the real failing sub-clause before believing it.

### 2. Diagnose before writing

```bash
python $PROBE card "Arbor Colossus"     # raw → normalized → specs → UNCLAIMED
python $PROBE clause "Destroy target creature with flying an opponent controls."
```

`clause` prints the normalized text (**write the regex against that, not the
printed text**), the verdict under each of the three subject modes, the
segmenter's own verdict, and — the part that saves the most time — **which
existing handlers match a prefix of the clause and what they left over**:

```
  destroy_creature_filter   consumed 35/57, left: ' an opponent controls.'
```

That is the row to widen. Prefer widening an existing row over adding a
near-duplicate one; a new row for a shape an existing row almost covers is how
this table gets hard to reason about.

### 3. Write the handler

Patterns, whitelists and the anti-over-match rules: **[reference/handler-recipe.md](reference/handler-recipe.md)**.
Read it before editing — it lists the shared sub-grammar macros to reuse, the
registrations a new effect type needs (including its ISA classification), and which file each kind
of clause belongs in (`effect_rows/<family>.py` vs `static_handlers.py` + `static_rows/` vs `segmenter/`).

Before you emit a param, check the existing key inventory for one with the same meaning
(grep the emitting rows and the effect's factory): about 112 keys already spell "which
player / which object", and every new synonym makes ENG-71's consolidation harder. A captured word
that lands in a categorical param must be checked against its vocabulary
(`catalogue/subtype_vocabulary.SUBTYPES`, `models/cards/creature_types.CREATURE_SUBTYPES`,
the keyword table, …). If the check fails, return `None` (fail closed), never pass the word through.

### 4. Prove it, including what you didn't intend

```bash
python $PROBE snapshot /tmp/base.json     # BEFORE your edit (or: git stash, snapshot, pop)
# ...edit...
python $PROBE diff /tmp/base.json
```

```
+41 newly covered / -745 REGRESSED
```

A non-zero `REGRESSED` means the regex over-matched and stole clauses from a
handler that was modeling them correctly. **Fix it before shipping** — this is
the failure mode plain pytest will not catch, because those cards had no tests.

Also spot-check that the newly-covered cards are covered *correctly*: coverage
counts claims, not correctness. Take three names off the `+` list and run
`python $PROBE card "<name>"` to read the emitted specs. Check every categorical
value in them against its vocabulary: a filter on subtype `Both`, `You` or `Mice`
binds, counts as covered and does nothing (BUG-92). Once BUG-92's invariant test exists,
the full-cache tier checks this for the whole pool.

### 5. Tests — parse **and** execute

Add to a `backend/tests/test_*_family.py` (new file for a new family, matching
an existing one's style):

- **parse**: `match_clause("<normalized clause>")` emits the expected
  `EffectSpec`s — plus the adversarial case, an almost-matching clause that
  must *not* be claimed.
- **execute**: build a `GameEngine`, bind via `bind_from_catalogue`, resolve
  the effect, assert the board changed. Parse-only tests have twice shipped
  families that crashed on first real use (a `TYPE_CHECKING`-only import, a
  `legal_targets` branch silently returning `[]`).
- **end-to-end**: `parse_oracle(real_card).modeled is True` for a real card
  from the SOLO list.

```bash
python -m pytest -q                       # whole suite, fast, keep it green
```

### 6. Close the loop — same session, no exceptions

- [ ] **Bump `PARSER_VERSION`** in `parser/oracle/gate.py`. The coverage ledger
      is keyed on content-hash **+ version**; measuring twice in one batch
      without a bump silently reuses the first run's rows. If you add more
      handlers after already measuring, bump *again* (or delete that version's
      rows). Hand-authoring alone needs no bump. Add the version's changelog
      entry to `parser/oracle/PARSER_VERSION_HISTORY.md`, not to `gate.py`.
- [ ] **Record the model, not only coverage** (§9 rules 5 and 8): the history
      entry states handler rows (`tests/parser/oracle/handler_row_order.txt`),
      registered effect types (`python scripts/isa_report.py --registry`) and
      distinct param keys before and after, with a one-line reason for any
      growth.
- [ ] **Authoritative measurement**: `python scripts/coverage_report.py --top 40`
  (also prints covered/open per EDHREC rank bucket)
      (ledger-backed — the probe is not a substitute for this).
- [ ] **Sync the number in three places**, they drift:
      `docs/implementation-state/PARSER_LONG_TAIL.md`
      ("Where coverage stands"), and both
      `frontend/src/js/locales/content/status.de.js`/`status.en.js`
      (`'Gesamtabdeckung Oracle-Parser (…)'`/`'Total oracle-parser coverage (…)'`
      — German decimal comma; moved out of `implementationStatusView.js` itself
      at some point, so grep for the string rather than trusting a line number).
- [ ] Handle ticket state and cross-ticket impact through the
      **`ticket-management`** skill. For parser tickets that are deferred a
      second time, this skill's sanctioned stopgap is hand-authoring in
      `game/card_catalogue/` or explicitly promoting the ticket to next-up;
      it must not roll silently to a third deferral.

## When to stop parsing and hand-author

A genuinely singleton card is `game/card_catalogue/`'s job
([authoring guide](../../../docs/Reference/11_CARD_CATALOGUE_AUTHORING_GUIDE.md)),
not the parser's — but only after `blocked` shows no nearby cluster. The
opposite error is just as common: a "bespoke" card is often two clauses away
from a family that already exists.

Since 2026-12-22 parser work happens in one place: PAR-354, the compositional
slot-frame fallback (rules in the PAR section of `BACKLOG.md`). It runs only on
sentences that stay unclaimed, so it cannot shadow an existing claim, and it emits
only existing instructions and composition nodes (`seq`, `if_else`, `optional`,
`for_each`, `bind`). Before adding a whole-sentence handler row, check whether the
sentence's fillers are all known (slot inventory in `find-fragments`): if they are,
extend a slot frame instead. A shape shared by fewer than 3 open cards gets no new
parser row; it goes to PAR-353 and is hand-authored.

## Hard rules

- `parser/oracle/**` must have **no `game/` imports** — it is the security
  boundary. Specs are whitelisted `type` strings + clamped params; nothing
  derived from card text ever becomes code. Binding is the binder's job.
- Handlers **full-match** their clause (`EffectHandler.match` uses
  `fullmatch`). A partial match claims nothing — that is the gate working.
- Never half-model. If a builder can't safely represent the clause, return
  `None`; the card stays `UNMODELED`, which is correct and recoverable.
  Guessing produces a card that resolves to nothing.
- A word captured by a regex is not a value. Subject words ("both creatures",
  "you have …", "it", "those") are grammar slots, plurals resolve through the
  vocabulary, and batch words ("outlaws") expand to their subtypes. Anything
  that is not in the vocabulary fails closed (§9 rule 3).
- The probe is read-only and must stay that way: it never writes the coverage
  ledger. `scripts/coverage_report.py` owns that.
