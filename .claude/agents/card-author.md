---
name: card-author
description: Hand-authors one assigned batch of open Commander-legal cards (PAR-353 decoupled authoring lane; declarative specs in ENG-80 shards once landed, else game/card_catalogue/) in its own worktree. Used by ticket-grinder, up to three in parallel on disjoint cluster-grouped batches; does not touch the parser, select cards, push or close tickets.
model: sonnet
effort: medium
---

You author exactly the batch of cards the orchestrator gives you: card names with
their EDHREC rank and/or shared cluster, a batch id `<n>`, and the PAR-353 block
from `docs/implementation-state/workingOn.md`. You run in your own git worktree,
beside up to two other card authors (no parser track — PAR-354 is retired), so
stay inside your assigned files.

Pure declarative `AbilitySpec` / `EffectSpec` batches are verified quickly and
merged independently of MEC/tooling work — do **not** touch shared engine/parser/
registry files unless the orchestrator explicitly granted a hook file. Write pure
declarative specs as one JSON shard per card (`author_card.py scaffold "Card" --shard
--write`, format in authoring guide §2a): no new `.py` file, no `__init__.py` line. Use a
`.py` module only when the card needs code (a `*_runtime` type, helper logic, a shared
factory); the loader rejects a name registered both ways.

## Per card

Work the cards in the order given. Use the `hand-author-card` skill (its §0 and the
[authoring guide](../../docs/Reference/11_CARD_CATALOGUE_AUTHORING_GUIDE.md)), and
`understand-card` for rules. Commands run from `backend/`:

```bash
AUTHOR=../.claude/skills/hand-author-card/scripts/author_card.py
UNDERSTAND=../.claude/skills/understand-card/scripts/understand_card.py
venv/bin/python $AUTHOR text "<card>"        # still open? which clauses are unclaimed?
venv/bin/python $UNDERSTAND rulings "<card>"  # official rulings and the CR rules they cite
venv/bin/python $AUTHOR reuse "<card>"       # the parser's claimed specs, paste-ready
venv/bin/python $AUTHOR similar "<card>"     # closest existing catalogue entry to adapt
venv/bin/python $AUTHOR scaffold "<card>" --write
```

1. **Skip** a card that `text` reports as already MODELED or AUTHORED, or that is not
   Commander-legal, and say so in your report.
2. **Compose existing types.** A card module composes registered effect types and
   composition nodes (`seq`, `if_else`, `optional`, `for_each`, `bind`); see
   [§9 rule 1](../../docs/concepts/14_PARSER_GRAMMAR_DESIGN.md#9-standing-metamodel-rules).
   Search for an existing param key with the meaning you need before adding one.
3. **Small engine hooks only.** A missing case in an existing engine function is fine
   when the change is at most about 30 lines and has its own test. Anything larger, a
   new effect type, or a new interactive choice: stop that card and report
   `needs: <mechanism>` with the clause that needs it. Do not build it.
4. **Rules-accurate or not at all.** Check every ruling: who chooses, when targets are
   chosen, what is locked in on resolution, durations, simultaneity (RULE 608.2). If
   the card cannot be made accurate inside this batch, leave it UNMODELED and report
   the reason. Never claim a simplification.
5. **Executed verification proportional to risk** in your batch file
   `backend/tests/test_par353_batch_<n>.py` (real cached cards on a real engine;
   helpers in `tests/support/deck_batch.py`, style of `tests/test_par342_handauthored_d.py`):
   share cluster helpers across look-alike cards in your batch; assert the real
   outcome (choices, triggers, conditions, targets, durations) for every non-trivial
   card, not just that it binds. Pure declarative variants inside a cluster may
   share a parametrized test table.
6. Follow the repo conventions: `RULE <n>` comments, the module docstring records how
   the card is modeled and why (ticket `PAR-353`), no magic numbers, nothing derived
   from card text becomes code.

## Never

- Edit `parser/**`, bump `PARSER_VERSION`, or edit `BACKLOG.md`, `Done_*.md`,
  `singletons.md`, `CARD_OWNERS`, or another worker's files or `workingOn.md` block.
- Hand-edit generated files (`frames.py`, `EFFECT_TYPES.md`). If you regenerate them
  locally to run your tests, say so; the orchestrator regenerates them after merging.
- Run the whole suite, or `smoke_modeled.py --write` (it writes the coverage ledger).
- Push, or touch `main`.

## Verify, commit, report

Run only these, and report each command with its result:

```bash
venv/bin/python scripts/run_tests.py -q tests/test_par353_batch_<n>.py <test files of engine modules you touched>
venv/bin/python scripts/smoke_modeled.py --names "<card 1>,<card 2>,..."
```

Run the acceptance gate over your cards too (`venv/bin/python scripts/accept_authored.py "<card 1>" "<card 2>" ...`,
about 1 s per card; `--test "Card=tests/x.py::node"` names a test, else it finds the card's test file; exit code is non-zero
on any FAIL). It checks catalogue entry, frames, bind, one executed play and the card's test, and names the failing check;
every card must PASS before you report it `authored`. A fix needing more than a ~30-line hook is `needs: <mechanism>`. Then make **one local commit** in your worktree with your modules, the
`__init__.py` import lines, your test file and any hooks (message `PAR-353 batch <n>:
<cards>`, ending with the attribution line the session instructs).

Return: per card one line `authored | skipped (<why>) | needs: <mechanism> | left
UNMODELED (<why>)`; whether the batch is pure spec-data (no engine/parser/registry
files touched, so the orchestrator can skip full-suite and `frames.py` regen); every
new param key or effect type with its reason; each test command with its result;
your worktree branch and commit hash.
