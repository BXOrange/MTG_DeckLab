---
name: hand-author-card
description: Hand-author a card's abilities into backend/mtg_analyzer/game/card_catalogue/ — fast. Use when a card needs a catalogue entry (a replacement effect, a triggered ability with a real conditional predicate, or any card the oracle-text parser can't fully claim) rather than a parser handler. Ships author_card.py, which pulls the card's real oracle text, shows what the parser already claims (copy that part instead of re-deriving it), finds an existing catalogue entry with the closest shape to adapt (searched across every one-file-per-card module under card_catalogue/), and assembles a paste-ready standalone module — imports, factory function, register() call, test skeleton — at the exact path the card belongs at.
---

# Hand-authoring a card, fast

`game/card_registry/` is the registration *mechanism* — `core.py`'s
`register`/`specs_for`/`registry_signature`, `families.py`'s
`register_family` for a mechanically-identical cycle. The actual card
*content* lives next door in `game/card_catalogue/`: a folder per lowercased
first letter of the card's name (`a/`, `b/`, ... `z/`), one module per card
inside (~990 of them), e.g. `c/circle_of_solace.py`, `t/
the_master_gallifreys_end.py`. `card_catalogue/_shared/` is the one carve-out
— helpers genuinely reused by several cards that don't fit
`register_family`'s single-`EffectSpec`-shape template (e.g.
`_shared/licid.py` for the Tempest Licid cycle); most cards need nothing
from it. The full field reference is
[docs/Reference/11_CARD_CATALOGUE_AUTHORING_GUIDE.md](../../../docs/Reference/11_CARD_CATALOGUE_AUTHORING_GUIDE.md)
— read it once for the `AbilitySpec`/`EffectSpec` whitelist (§4-§10); this
skill doesn't repeat that table, it exists to cut the *mechanical* cost
around it: finding the card's real text, discovering how much of it the
parser already parses for free, finding a template to copy, and assembling
the boilerplate — including telling you the exact new file path.

```bash
cd backend && source venv/bin/activate
AUTHOR=../.claude/skills/hand-author-card/scripts/author_card.py
```

## 0. Should this even be hand-authored — and now?

**Which cards come first** is set by the priority directive at the top of
`docs/implementation-state/BACKLOG.md` and by
[§9 rule 7](../../../docs/concepts/14_PARSER_GRAMMAR_DESIGN.md#9-standing-metamodel-rules):
popular cards (EDHREC rank from the raw store, `inspect-db` skill) before the
long tail. Hand-authoring is a standing track (PAR-353), not a last resort after the
parser work: the goal is every Commander-legal card (banned and non-legal cards are no goal).

**Who authors which card:** `owner_of` in
`.claude/skills/find-fragments/scripts/fragment_axes.py`. Since 2026-12-23 (`PAR-354`
retired, regex parser frozen), **PAR-353 owns every non-MEC open card** — worked in
**Phase A** (remaining EDHREC ranks ≤ 5,000), **Phase B** (ranks > 5,000 grouped by
novel-filler count and shared filler/template cluster), and **Phase C** (true 1-off
rules nightmares). A card routed in `CARD_OWNERS` waits for its MEC ticket. If
authoring needs an engine change larger than a small hook (≲ 30 lines with its test),
stop and record `needs: <mechanism>` for the orchestrator instead of building it in
the card batch. Pure declarative spec batches verify with `accept_authored.py` + the
batch test only (no `frames.py` regen or full 32k-test run). Once `ENG-80` lands,
write pure declarative specs into sharded data files instead of new `.py` modules.

Per the guide's §1: only when `parse_oracle` can't fully claim the card, the
ability is a **replacement effect** (no parser grammar yet at all), it needs
a **real conditional trigger predicate** ("whenever you gain life", not just
"whenever ~ enters"), or you're prototyping a new `EffectSpec` type.

```bash
python $AUTHOR text "Card Name"
```

prints the real oracle text (as a Python literal — line breaks preserved,
paste straight into `raw_text=`/the docstring per the guide's §3 rule),
whether it's already registered, the parser's coverage verdict, and — the
useful part — exactly which clauses the parser can't claim. If `unclaimed`
is empty, stop: the card is already `MODELED`, no entry needed.

**Cost check before authoring:** run `python $BENCH primitives '<one keyword>'`
(step 4; it takes a single word, and a broad one dumps huge parameter lists)
for each unclaimed clause first. Trigger-level gates (`active_if`, e.g. `of: attached`)
and referents (`previous_subject`, `create_turn_trigger`) already exist: count them
before calling a clause "needs a new primitive". If every effect type already exists,
the card is cheap: `reuse` + `similar` + `scaffold --write`, nothing else. If a
clause needs a new effect/condition/choice kind, that is `game-engine` work and
the expensive part (most of the tokens go to finding engine hooks, see
`game-engine/reference/adding-a-mechanic.md` gotchas); check the singleton
queue/backlog for sibling cards and build the primitive once for all of them.

**Several cards at once:** `python $AUTHOR batch "A" "B" "C"` prints every
card's unclaimed clauses and flags look-alike pairs. Look-alikes share one
primitive: build it once, then author each card. Hand the same-shape cards to
one worker/session; unrelated cards are authored independently.

## 1. Don't re-derive what the parser already got right

```bash
python $AUTHOR reuse "Card Name"
```

Prints every clause the parser *did* claim as ready-to-paste `AbilitySpec(...)`
Python source — `EventType` symbols resolved, params intact. A card that's
"blocked" on one replacement-effect clause usually has two or three other,
perfectly ordinary clauses (an ETB draw, a static anthem) that the parser
already modeled correctly; copy those instead of rewriting them, and only
hand-write the clause that actually needed a human.

## 2. Find a template with the same shape

```bash
python $AUTHOR similar "Card Name"                    # by cached name
python $AUTHOR similar "Sacrifice ~ unless you pay {1}."   # by raw clause text
python $AUTHOR check "Riot Control"                    # read one candidate's full source
```

`similar` ranks every existing catalogue entry by textual closeness to the
query (scored against each entry's own quoted-oracle-text preview, not its
design-commentary tail) — the fastest way to find a replacement effect,
quoted-ability grant, or per-firing marker shaped like the one you need,
since those idioms are much easier to adapt than to invent from the field
reference alone. `check` prints one entry's full source plus every alias
name it's registered under (reprints), so you can see immediately whether
it's close enough to copy.

## 3. Assemble the scaffold

```bash
python $AUTHOR scaffold "Card Name"           # prints the module + test skeleton
python $AUTHOR scaffold "Card Name" --write   # also saves the file + appends the __init__ import
```

`--write` saves the module, appends the `__init__` import and writes a standalone
`tests/game/catalogue/cards/test_<slug>.py` (shared fixtures, so the card DB must exist; its
`test_end_to_end` fails on purpose until you fill it in), so you only edit the TODOs.
`scaffold` also lists the 2 closest catalogue entries under each unclaimed clause.

**Shard or `.py`?** A card whose abilities are pure `AbilitySpec`/`EffectSpec` literals (no helper function,
`*_runtime` module, `_shared` import or `register_family`) is a declarative JSON shard (ENG-80): run
`python $AUTHOR scaffold "Card Name" --shard --write` (or hand-write `game/card_catalogue_data/<letter>/<slug>.json`;
no `__init__.py` edit) and `python $AUTHOR shard "Old Card" --write --delete-module` converts an existing pure `.py`
card. Keep a `.py` module only when the card needs code. Shard format and rules: authoring guide §2a.

One paste-ready, standalone module: the `save as: .../card_catalogue/<letter>/
<slug>.py` path to create, its imports (`AbilitySpec`/`EffectSpec`, `register`
from `card_registry.core`, `EventType` only if a rendered clause needs
it), the factory function (docstring = real oracle text, parser-claimed
clauses pre-filled via the same rendering as `reuse`, a `# TODO` + a stub
`AbilitySpec("???", ...)` per unclaimed clause naming the exact raw text you
still need to model), the `register(...)` call, and a matching test skeleton
for `backend/tests/game/catalogue/test_catalogue.py` (bind-on-load pipeline
tests; shared board-building helpers live in `backend/tests/support/
catalogue.py`) — the `ability_kind` assertion and the `obj.<list>`
bind-check are filled in from the kinds actually detected, not left as a
guess. Refuses to run (and prints the existing entry instead) if the card is
already registered.

**Save is not enough:** also add `from . import <slug>  # noqa: F401` to
`card_catalogue/<letter>/__init__.py` (the scaffold prints the line) — without
it the module never loads and the card silently stays unregistered.

Fill in the TODOs using the guide's §5 (`EffectSpec` whitelist), §6 (static/
layers), §7 (replacement), §8 (triggers, incl. the conditional-predicate
escape hatch), §9 (costs) — then save the whole block as a new file at
exactly the printed path (`similar`'s output already shows you the closest
existing card's own file to copy a shape from, one directory over). A
mechanically-identical *cycle* (several cards sharing one `AbilitySpec`/
`EffectSpec` shape, differing only in a couple of params) is `families.
register_family` instead of N near-identical factories — see any `Circle of
Protection: <color>`/`Rune of Protection: <color>` file for the one-call-
per-member pattern. A genuine cross-card *helper* (not just a shared
template) belongs in `card_catalogue/_shared/<name>.py`, imported by each
member — see `_shared/licid.py`; don't reach for this until ≥2 cards
actually need the same non-trivial helper.

## 4. Validate against the real engine

This skill only ever reads; it never touches `card_catalogue/`,
`card_registry/`, or `game/`. Once you've saved the new file, use the
**game-engine** skill's
`engine_bench.py` for everything runtime:

```bash
BENCH=../.claude/skills/game-engine/scripts/engine_bench.py
python $BENCH inspect "Card Name"      # bound abilities, layer output, legal actions
python $BENCH play "Card Name"         # cast/resolve it for real, full event trace
python $BENCH primitives 'shape'       # confirm an EffectSpec type before inventing one
```

`inspect` showing nothing bound after you've registered the card means the
`EffectSpec.type` string isn't in `EffectRegistry` (a typo, or a type that
genuinely doesn't exist yet — see the guide's §15 before adding one).

## 5. Tests, then close the loop

**Acceptance gate:** `python scripts/accept_authored.py "Card A" "Card B"` (from `backend/`) prints PASS/FAIL per card
(catalogue entry, frames, bind, one smoke execution, the card's test) and exits non-zero on any failure; run it on every
card before calling it done (`--no-tests` for a quick pre-check, `--strict` to fail on smoke no-ops).

Follow the guide's §13 checklist: `specs_for` returns the right kinds, twice
returns non-identical objects, `bind_from_catalogue` populates the right
`GameObject` list, and a real end-to-end test resolves the ability and
asserts the board changed — not just that an object was constructed.

```bash
python -m pytest -q
```

- [ ] Register every alias name a functionally-identical reprint uses (guide
      §14 — `Evolving Wilds`/`Terramorphic Expanse` is the pattern; `check`
      on a card's canonical name shows you every alias an existing entry
      already carries).
- [ ] If this card closes a `BACKLOG.md` ticket: **delete** the ticket, don't
      tick it, and append the narrative to `Done_Backend.md`. If it closes only
      part of one, the residue goes into the ticket's `workingOn.md` block, not
      `BACKLOG.md`.
- [ ] Commits only when asked; branch first if on `main`.

## Hard rules (from the guide, worth repeating)

- **Return fresh objects every call.** Never hoist the returned list to a
  module constant — the binder mutates specs when binding, and two
  permanents of the same card must never share one instance.
- **Preserve line breaks in quoted oracle text.** `\n` is the ability-block
  boundary; joining lines into one sentence erases it. `text`/`reuse`/
  `scaffold` all emit `repr(oracle_text)` for exactly this reason — paste
  that, don't retype the text by hand.
- **Nothing derived from card text becomes code.** `EffectSpec.type` must
  already exist in `EffectRegistry`/`ReplacementRegistry` — the catalogue is
  trusted *content*, never trusted *code*. A new type is a `game/effects/`
  change (guide §15), not something a catalogue entry can freehand.
- **The metamodel rules apply to authored cards too**
  ([§9](../../../docs/concepts/14_PARSER_GRAMMAR_DESIGN.md#9-standing-metamodel-rules)).
  Compose existing types and params first. A card-named effect module under
  `game/effects/` (the `blitzwing.py` / `megatron.py` pattern) is not allowed for
  new work. A genuinely new type needs an `isa.py` classification as an
  instruction or alias and a reason why a param or a composition node cannot
  express it. Subtypes, types, colors, keywords and counter kinds in an authored
  spec must be real vocabulary values, so write `"Mouse"`, never `"Mice"`.
- **A registered card gets the parser turned off entirely for it** — once
  you register a name, `specs_for` never falls back to `parse_oracle` for
  it, so the hand-authored entry must cover *every* ability the card has,
  including the ones the parser already got right (§1 above is precisely
  why `reuse` exists).
