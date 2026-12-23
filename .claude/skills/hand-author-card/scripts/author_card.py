#!/usr/bin/env python3
"""Speed up hand-authoring a card into `game/card_catalogue/`.

The slow parts of hand-authoring aren't the rules — they're mechanical:
finding the card's real oracle text with real line breaks, checking whether
it's already registered, discovering that the parser already claims half the
card's clauses (so that half needs no hand-authoring at all, just copying),
and finding an existing catalogue entry with the same shape to adapt instead
of starting from a blank function (searched across every one-file-per-card
module under `card_catalogue/`, not just one file). This script does all
four in one command each, then a `scaffold` that assembles the result into a
paste-ready, standalone module — imports + factory function + register()
call + test skeleton — at the exact `card_catalogue/<letter>/<slug>.py` path
the new card belongs at.

It does NOT decide what a card's abilities mean, and it does not touch
card_catalogue/ or card_registry/ — every command only reads and prints.
You still write (or fix) the EffectSpec for whatever the parser didn't
already claim; see docs/Reference/11_CARD_CATALOGUE_AUTHORING_GUIDE.md for
the field reference. `game/card_registry/` (this script's own
`catalogue` import) is the registration *mechanism* (`register`/
`register_family`/`specs_for`); `game/card_catalogue/` is the *content* —
one module per card, in a folder named after the lowercased first letter of
its registered name.

For "does this EffectSpec/replacement/static type already exist" and "does
the bound ability actually behave", use the game-engine skill's
engine_bench.py (`primitives`, `inspect`, `play`) instead of reinventing that
here — this script is scoped to the catalogue-entry workflow only.

Subcommands
  text        real oracle text (line breaks preserved) + parse verdict +
              unclaimed clauses + already-registered check
  reuse       print the parser's already-claimed specs as paste-ready
              AbilitySpec(...) Python source — copy instead of re-deriving
  scaffold    text + reuse + TODOs for unclaimed clauses + register() call +
              a matching pytest skeleton, all in one paste-ready block
  check       is this card already registered? print its existing source
              and every alias name it's registered under
  similar     find existing catalogue entries with the closest shape to a
              card or a raw text snippet, to adapt instead of write fresh
  shard       emit a registered card's specs as a declarative JSON shard
              (`game/card_catalogue_data/`, ENG-80); `--write` saves it,
              `--delete-module` also removes its pure-declarative .py module
              and its `__init__` import. `scaffold --shard` writes a new
              card straight to a shard instead of a .py module.

Usage (from backend/, venv active):
  AUTHOR=../.claude/skills/hand-author-card/scripts/author_card.py
  python $AUTHOR text "Fog"
  python $AUTHOR reuse "Bruna, the Fading Light"
  python $AUTHOR scaffold "Bruna, the Fading Light"
  python $AUTHOR check "Evolving Wilds"
  python $AUTHOR similar "Prevent all damage that would be dealt to ~ this turn."
  python $AUTHOR shard "Banshee" --write --delete-module
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import dataclasses
import difflib
import io
import inspect
import json
import os
import re
import sys
from pathlib import Path


def _find_backend() -> Path:
    env = os.environ.get("MTG_BACKEND_DIR")
    if env:
        return Path(env).resolve()
    here = Path(__file__).resolve()
    for parent in [Path.cwd().resolve(), *Path.cwd().resolve().parents, *here.parents]:
        if (parent / "mtg_analyzer").is_dir():
            return parent
        if (parent / "backend" / "mtg_analyzer").is_dir():
            return parent / "backend"
    sys.exit("could not locate backend/ — run from the repo, or set MTG_BACKEND_DIR")


BACKEND = _find_backend()
sys.path.insert(0, str(BACKEND))

from mtg_analyzer.game import card_registry as catalogue  # noqa: E402
from mtg_analyzer.models import Card, EventType  # noqa: E402
from mtg_analyzer.parser.oracle.gate import parse_oracle  # noqa: E402
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec, ParserProvenance  # noqa: E402
from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH  # noqa: E402


# --- card lookup -------------------------------------------------------


def load_card(db: CardDatabase, name: str) -> Card:
    card = db.get_card(name)
    if card is not None:
        return card
    matches = db.search_cards(name, limit=10)
    print(f"no exact cache hit for {name!r}.", file=sys.stderr)
    if matches:
        print("did you mean:", file=sys.stderr)
        for c in matches:
            print(f"  {c.name}", file=sys.stderr)
    sys.exit(1)


def is_registered(name: str) -> bool:
    return catalogue.is_registered(name)


def _existing_factory(name: str):
    lowered = name.strip().lower()
    factory = catalogue._REGISTRY.get(lowered)  # noqa: SLF001 — dev tool, read-only
    if factory is None and "//" in lowered:
        factory = catalogue._REGISTRY.get(lowered.split("//")[0].strip())
    return factory


# --- Python-source rendering of AbilitySpec/EffectSpec ------------------

#: value -> symbolic name, so a trigger's "event" renders as EventType.X
#: (matching every hand-authored entry's own style) instead of a bare string.
_EVENT_NAMES = {
    value: attr
    for attr, value in vars(EventType).items()
    if not attr.startswith("_") and isinstance(value, str)
}


def _render_scalar(value, *, event_aware: bool = False) -> str:
    if event_aware and isinstance(value, str) and value in _EVENT_NAMES:
        return f"EventType.{_EVENT_NAMES[value]}"
    if event_aware and isinstance(value, list):
        return "[" + ", ".join(_render_scalar(v, event_aware=True) for v in value) + "]"
    return repr(value)


def _render_dict(d: dict | None, *, event_key: str | None = None) -> str:
    if not d:
        return "{}"
    parts = []
    for k, v in d.items():
        rendered_v = _render_scalar(v, event_aware=(event_key is not None and k == event_key))
        parts.append(f'"{k}": {rendered_v}')
    return "{" + ", ".join(parts) + "}"


def _render_effect(effect: EffectSpec) -> str:
    src = f"EffectSpec({effect.type!r}, {_render_dict(effect.params)}"
    if effect.condition:
        src += f", condition={_render_dict(effect.condition)}"
    return src + ")"


def _render_modes(modes: dict) -> str:
    options_src = ", ".join(
        "[" + ", ".join(_render_effect(e) for e in opt) + "]" for opt in modes.get("options", [])
    )
    parts = [
        f'"or_both": {bool(modes.get("or_both", False))!r}',
        f'"at_least": {bool(modes.get("at_least", False))!r}',
        f'"choose": {int(modes.get("choose", 1))!r}',
        f'"options": [{options_src}]',
    ]
    if modes.get("descriptions"):
        parts.append(f'"descriptions": {list(modes["descriptions"])!r}')
    if modes.get("entwine"):
        parts.append(f'"entwine": {modes["entwine"]!r}')
    return "{" + ", ".join(parts) + "}"


def render_ability(spec: AbilitySpec, indent: str = "    ") -> str:
    """Reconstruct `spec` as paste-ready Python source (an `AbilitySpec(...)` call).

    Only fields the parser front-end actually ever populates need rendering
    here (see spec.py — alt_cost/strive_cost/rebound/etc. are hand-authored-
    only and never come from `parse_oracle`), but every field is covered so
    this also works on a spec a previous scaffold run already hand-edited.
    """
    lines = ["AbilitySpec("]
    lines.append(f"{indent}{spec.ability_kind!r},")
    if spec.effects:
        lines.append(f"{indent}[{', '.join(_render_effect(e) for e in spec.effects)}],")
    else:
        lines.append(f"{indent}[],")
    if spec.trigger:
        lines.append(f"{indent}trigger={_render_dict(spec.trigger, event_key='event')},")
    if spec.cost:
        lines.append(f"{indent}cost={_render_dict(spec.cost)},")
    if spec.keyword:
        lines.append(f"{indent}keyword={_render_dict(spec.keyword)},")
    if spec.modes:
        lines.append(f"{indent}modes={_render_modes(spec.modes)},")
    if spec.additional_cost:
        lines.append(f"{indent}additional_cost={_render_dict(spec.additional_cost)},")
    if spec.conditional_flash:
        lines.append(f"{indent}conditional_flash={_render_dict(spec.conditional_flash)},")
    if spec.free_cast_condition:
        lines.append(f"{indent}free_cast_condition={_render_dict(spec.free_cast_condition)},")
    if spec.alt_cost:
        lines.append(f"{indent}alt_cost={_render_dict(spec.alt_cost)},")
    if spec.strive_cost:
        lines.append(f"{indent}strive_cost={spec.strive_cost!r},")
    if spec.optional:
        lines.append(f"{indent}optional=True,")
    lines.append(f"{indent}raw_text={spec.raw_text!r},")
    lines.append(")")
    return "\n".join(lines)


def _reindent(src: str, indent: str) -> str:
    body = src.split("\n")
    return "\n".join([indent + body[0]] + [indent + line for line in body[1:]])


def _card_slug(card_name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", card_name.lower()).strip("_")
    return re.sub(r"_+", "_", slug) or "card"


def _factory_name(card_name: str) -> str:
    return f"_{_card_slug(card_name)}"


def _card_letter(card_name: str) -> str:
    """The `card_catalogue/<letter>/` folder a card's own file belongs in —
    the lowercased first letter of its registered name (`0-9` if it starts
    with a digit, `misc` for anything else — neither has been needed yet)."""
    for ch in card_name.lower():
        if ch.isalpha():
            return ch
        if ch.isdigit():
            return "0-9"
    return "misc"


def _card_target_path(card_name: str) -> Path:
    return (
        Path(catalogue.__file__).parent.parent
        / "card_catalogue" / _card_letter(card_name) / f"{_card_slug(card_name)}.py"
    )


# --- commands -------------------------------------------------------


def cmd_text(args) -> None:
    db = CardDatabase(args.card_db)
    card = load_card(db, args.name)
    result = parse_oracle(card)
    print(f"{card.name}")
    print(f"  type_line: {card.type_line}")
    print(f"  mana_cost: {card.mana_cost_string!r}  cmc={card.converted_mana_cost}")
    print(f"  registered in card_catalogue: {is_registered(card.name)}")
    if not is_registered(card.name):
        print(f"  would-be target file: {_card_target_path(card.name)}")
    print(f"  parser coverage: {result.coverage}")
    print()
    print("oracle_text, as a Python literal (paste this into raw_text=/the docstring —")
    print("preserves Scryfall's line breaks, CLAUDE.md/the authoring guide §3 requires this):")
    print(f"  {card.oracle_text!r}")
    print()
    print(card.oracle_text or "(no oracle text — vanilla)")
    if result.unclaimed:
        print()
        print(f"unclaimed clauses ({len(result.unclaimed)}) — parser can't claim these, hand-author them:")
        for line in result.unclaimed:
            print(f"  - {line}")


def cmd_reuse(args) -> None:
    db = CardDatabase(args.card_db)
    card = load_card(db, args.name)
    result = parse_oracle(card)
    specs = result.effect_specs
    if not specs:
        print(f"# parser claimed no effect-bearing specs for {card.name!r} (coverage={result.coverage})")
    else:
        print(f"# parser-claimed specs for {card.name!r} (coverage={result.coverage}) — paste as-is")
        for spec in specs:
            print(render_ability(spec))
            print()
    if result.unclaimed:
        print(f"# still unclaimed ({len(result.unclaimed)}) — these need a hand-written AbilitySpec:")
        for line in result.unclaimed:
            print(f"#   - {line}")


#: Catalogue entries `scaffold` suggests per unclaimed clause (enough to find a template, few enough to skim).
SCAFFOLD_HINTS_PER_CLAUSE = 2


def cmd_scaffold(args) -> None:
    db = CardDatabase(args.card_db)
    card = load_card(db, args.name)
    if is_registered(card.name):
        print(f"# {card.name!r} is already registered — not scaffolding over it. Use `check` instead.")
        _print_existing(card.name)
        return

    result = parse_oracle(card)
    fname = _factory_name(card.name)
    body_lines: list[str] = []
    for spec in result.effect_specs:
        body_lines.append(_reindent(render_ability(spec, indent="    "), "        ") + ",")
    for i, line in enumerate(result.unclaimed, 1):
        body_lines.append(f"        # TODO {i}/{len(result.unclaimed)} — parser did not claim this clause:")
        body_lines.append(f"        # {line!r}")
        body_lines.append(
            f'        # AbilitySpec("???", [EffectSpec("???", {{}})], raw_text={line!r}),'
        )
    if not body_lines:
        body_lines.append("        # TODO: no clauses at all reached here — check `text` output.")

    if getattr(args, "shard", False):
        _scaffold_shard(card, result, args)
        return

    target = _card_target_path(card.name)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _print_scaffold(card, result, fname, body_lines, target)
    out = buf.getvalue()
    if not getattr(args, "write", False):
        print(out, end="")
        return
    # --write: save the module and its __init__ import; show only the test skeleton.
    module, _, tests = out.partition("# --- test skeleton")
    # The "save as"/"ALSO add" header is guidance for the paste workflow; the file is already saved.
    module = "\n".join(
        ln for ln in module.split("\n")
        if not ln.startswith(("# save as:", "# (one file", "#  see game/", "# ALSO add", "#     from . import"))
    )
    target.write_text(module.rstrip("\n") + "\n", encoding="utf-8")
    init = target.parent / "__init__.py"
    with init.open("a", encoding="utf-8") as fh:
        fh.write(f"from . import {target.stem}  # noqa: F401\n")
    test_path = _write_test_file(card, result, target)
    print(f"wrote {target}\nappended import to {init}\nwrote {test_path}")
    print("The standalone test file replaces the paste-in skeleton; fill in test_end_to_end.")


def _shard_path(card_name: str) -> Path:
    from mtg_analyzer.game.card_registry import shards
    return shards.SHARD_DIR / _card_letter(card_name) / f"{_card_slug(card_name)}.json"


def _scaffold_shard(card, result, args) -> None:
    """ENG-80: a brand-new declarative card as one JSON shard (parser-claimed specs; unclaimed clauses are listed, not guessed)."""
    from mtg_analyzer.game.card_registry import shards
    # Hand-authored specs leave raw_text blank and carry no parser provenance (display text comes from the bound card).
    clean = [dataclasses.replace(s, raw_text="", parser=ParserProvenance()) for s in result.effect_specs]
    entry = shards.entry_from_specs([card.name], clean) if clean else {"names": [card.name], "specs": []}
    for line in result.unclaimed:
        print(f"# TODO unclaimed clause (add a spec for it to the shard's 'specs'): {line!r}", file=sys.stderr)
    text = json.dumps(entry, indent=2, ensure_ascii=False) + "\n"
    target = _shard_path(card.name)
    if not getattr(args, "write", False):
        print(f"# save as {target}  (no __init__ edit: the loader globs the directory)")
        print(text, end="")
        return
    if not entry["specs"]:
        sys.exit("nothing parser-claimed to write; author the specs by hand, then save the JSON above")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    test_path = _write_test_file(card, result, target)
    print(f"wrote {target}\nwrote {test_path}\nno __init__ edit needed: the loader globs the directory")


def cmd_shard(args) -> None:
    """Round-trip helper: a registered .py card's specs as a shard JSON, proven lossless (optionally replacing the module)."""
    from mtg_analyzer.game.card_registry import shards
    factory = _existing_factory(args.name)
    if factory is None:
        sys.exit(f"{args.name!r} is not registered.")
    if getattr(factory, "shard_path", None) is not None:
        sys.exit(f"{args.name!r} already lives in {factory.shard_path}")
    names = sorted(n for n, f in catalogue._REGISTRY.items() if f is factory)  # noqa: SLF001
    key = args.name.strip().lower()
    names = [n for n in names if n == key] + [n for n in names if n != key]
    if hasattr(factory, "func"):
        sys.exit("a register_family closure is not a one-card module; keep it as it is")
    source = Path(inspect.getsourcefile(factory))
    problems = _module_problems(source)
    if problems:
        sys.exit(f"{source.name} needs helper logic ({problems}); keep it as a .py module")
    suppress = [kw for n in names for kw in sorted(catalogue.core._SUPPRESSED_KEYWORDS.get(n, ()))]  # noqa: SLF001
    counters = catalogue.core._ENTRY_COUNTER_OVERRIDES.get(names[0])  # noqa: SLF001
    specs = factory()
    # Registered keys are lowercased; the shard keeps the printed names the module's register() calls spell out.
    printed = [c.value.args[0].value for c in ast.parse(source.read_text(encoding="utf-8")).body
               if isinstance(c, ast.Expr) and isinstance(c.value, ast.Call) and getattr(c.value.func, "id", "") == "register"
               and isinstance(c.value.args[0], ast.Constant)]
    display = printed or [args.name.strip()]
    if sorted(n.lower() for n in display) != sorted(names):
        sys.exit(f"register() names {display} do not match the registry's {names}; keep it as a .py module")
    entry = shards.entry_from_specs(display, specs, suppress_keywords=suppress, entry_counters=counters,
                                    doc=inspect.getdoc(factory) or "")
    if shards.spec_has_tuples(specs):
        print("# note: tuples in params are stored as JSON lists", file=sys.stderr)
    text = json.dumps(entry, indent=2, ensure_ascii=False) + "\n"
    target = _shard_path(args.name)
    if not args.write:
        print(f"# would save as {target}")
        print(text, end="")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target}")
    if args.delete_module:
        init = source.parent / "__init__.py"
        line = f"from . import {source.stem}  # noqa: F401\n"
        lines = init.read_text(encoding="utf-8").splitlines(keepends=True)
        if line not in lines:
            sys.exit(f"wrote the shard, but {init} has no line {line!r}; remove {source} by hand")
        init.write_text("".join(ln for ln in lines if ln != line), encoding="utf-8")
        source.unlink()
        print(f"removed {source} and its import in {init}")


def _module_problems(path: Path) -> str:
    """Why a card module is not pure data: anything but imports, one factory and register() calls."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    calls = [n for n in tree.body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
             and getattr(n.value.func, "id", "") == "register"]
    extra = [n for n in tree.body if not isinstance(n, (ast.ImportFrom, ast.FunctionDef, ast.Expr))]
    if len(fns) != 1:
        return f"{len(fns)} functions"
    if not calls or any(len(c.value.args) != 2 for c in calls):
        return "a register() call with extra arguments"
    stray = [n for n in tree.body if isinstance(n, ast.Expr) and n not in calls
             and not (isinstance(n.value, ast.Constant) and isinstance(n.value.value, str))]
    if extra or stray:
        return "module-level code besides the factory"
    # A sibling runtime module or `_shared` helper registers behaviour a shard cannot carry; plain constants (EventType) are data.
    if any("runtime" in (n.module or "") or "_shared" in (n.module or "") or any("runtime" in a.name for a in n.names)
           for n in tree.body if isinstance(n, ast.ImportFrom)):
        return "imports a runtime/_shared helper"
    return ""


def _write_test_file(card, result, target: Path) -> Path:
    """Standalone test module (needs the card DB via the shared fixtures; no edits to the shared catalogue test file)."""
    kinds = [s.ability_kind for s in result.effect_specs]
    attrs = sorted({_KIND_TO_ATTR[k] for k in kinds if k in _KIND_TO_ATTR})
    path = Path(catalogue.__file__).parents[3] / "tests" / "game" / "catalogue" / "cards" / f"test_{target.stem}.py"
    bind = "\n".join(f"    assert obj.{a}" for a in attrs) or "    # TODO: assert what was bound"
    path.write_text(f'''"""{card.name} (hand-authored)."""

import pytest

from mtg_analyzer.game.card_registry import specs_for
from mtg_analyzer.models.game.game_object import Zone
from tests.game.catalogue.cards.test_riveteer_rampage_deck import _card, _game

NAME = {card.name!r}


def test_registered_and_fresh_each_call():
    obj = _card(_game(), NAME, zone=Zone.HAND)
    first, second = specs_for(obj.card), specs_for(obj.card)
    assert first and first is not second and first[0] is not second[0]
    # Prefix compare: the engine auto-adds keyword abilities (Equip, Forecast, ...) after the hand-written ones.
    assert [s.ability_kind for s in first][:{len(kinds)}] == {kinds!r}


def test_binds_onto_the_object():
    obj = _card(_game(), NAME, zone=Zone.BATTLEFIELD)
{bind}


def test_end_to_end():
    # Drive the real engine and assert the board changed (see tests/support/catalogue.py helpers).
    pytest.fail("TODO: end-to-end test")
''', encoding="utf-8")
    return path


def _print_scaffold(card, result, fname, body_lines, target) -> None:
    body_text = "\n".join(body_lines)
    needs_event_type = "EventType." in body_text

    print(f"# save as: {target}")
    print( "# (one file per card, in the folder named after its lowercased first letter —")
    print( "#  see game/card_catalogue/__init__.py and docs/Reference/11_CARD_CATALOGUE_AUTHORING_GUIDE.md)")
    # Without this import the module never loads, so the card silently stays unregistered.
    print(f"# ALSO add to {target.parent / '__init__.py'}:")
    print(f"#     from . import {target.stem}  # noqa: F401")
    print()
    print("from __future__ import annotations")
    print()
    if needs_event_type:
        print("from ....models.game.events import EventType")
    print("from ....parser.oracle.spec import AbilitySpec, EffectSpec")
    print("from ...card_registry.core import register")
    print()
    print()
    print(f"def {fname}() -> list[AbilitySpec]:")
    print(f"    {card.oracle_text!r}")
    print("    return [")
    for line in body_lines:
        print(line)
    print("    ]")
    print()
    print()
    print(f"register({card.name!r}, {fname})")
    print()
    print("# --- test skeleton (paste into backend/tests/game/catalogue/test_catalogue.py,")
    print("#     match its existing _card()/_object() fixture helpers) ---")
    kinds = [s.ability_kind for s in result.effect_specs]
    print(_test_skeleton(card.name, fname, kinds))
    for line in result.unclaimed:
        print(f"# closest existing entries for {line[:70]!r}:")
        for row in _similar_lines(line, SCAFFOLD_HINTS_PER_CLAUSE):
            print("#" + row[1:])
    if result.unclaimed:
        print("# existing effect types for a clause: engine_bench.py primitives '<shape>' (cost check, SKILL.md step 0)")
        print(
            f"# {len(result.unclaimed)} clause(s) still need EffectSpecs written by hand — "
            "see docs/Reference/11_CARD_CATALOGUE_AUTHORING_GUIDE.md §5-§9 for the whitelist."
        )


#: ability_kind -> the GameObject list bind_from_catalogue/attach_to_object
#: files it onto (authoring guide §4's table).
_KIND_TO_ATTR = {
    "spell_effect": "spell_effects",
    "triggered": "triggered_abilities",
    "activated": "activated_abilities",
    "static": "static_effects",
    "replacement": "replacement_effects",
}


def _test_skeleton(card_name: str, fname: str, kinds: list[str]) -> str:
    var = re.sub(r"[^a-z0-9]+", "_", card_name.lower()).strip("_")
    attrs = sorted({_KIND_TO_ATTR[k] for k in kinds if k in _KIND_TO_ATTR})
    if attrs:
        bind_asserts = "\n    ".join(f"assert obj.{attr}  # TODO: assert the real expected content" for attr in attrs)
    else:
        bind_asserts = "assert obj.???  # TODO: no auto-detected kind — pick the right list yourself"
    kinds_literal = repr(kinds) if kinds else "[...]  # TODO: expected ability_kind(s), plus whatever you hand-add"
    return f'''
def test_{var}_specs():
    card = _card({card_name!r})  # TODO: match this file's fixture signature
    specs = card_registry.specs_for(card)
    assert [s.ability_kind for s in specs] == {kinds_literal}

    other = card_registry.specs_for(card)
    assert specs is not other and specs[0] is not other[0]  # fresh specs per call

    obj = _object(card)  # TODO: match this file's fixture signature
    bind_from_catalogue(obj)
    {bind_asserts}


def test_{var}_end_to_end():
    # TODO: build a real GameEngine (see engine_bench.py's `play`/`inspect` for
    # a quick look first), resolve the ability, assert the board actually
    # changed — not just "an object of the right class was constructed".
    # Inline Card(...) objects need no card cache. Timing gotchas:
    #  - "whenever you attack" fires from _fire_player_attacked_events;
    #    ATTACKERS_DECLARED only when the declare-attackers step ends (advance_step()).
    #  - trigger_event is gone after a mid-resolution choice; use a referent that survives.
    #  - library top is library[-1]; spell abilities have kind "spell_effect".
    #  - a new choice kind needs a `_resume_*` handler and a real RULE citation.
    ...
'''.strip("\n")


def cmd_check(args) -> None:
    _print_existing(args.name, must_exist=True)


def _print_existing(name: str, *, must_exist: bool = False) -> None:
    factory = _existing_factory(name)
    if factory is None:
        msg = f"{name!r} is not registered in card_catalogue."
        if must_exist:
            sys.exit(msg)
        print(msg)
        return
    aliases = sorted(n for n, f in catalogue._REGISTRY.items() if f is factory)  # noqa: SLF001
    print(f"registered under: {', '.join(aliases)}")
    shard_path = getattr(factory, "shard_path", None)
    if shard_path is not None:  # ENG-80: a declarative shard has no Python source, its JSON is the source
        print(f"shard file: {shard_path}")
        print()
        print(Path(shard_path).read_text(encoding="utf-8"))
        return
    try:
        print(f"source file: {inspect.getsourcefile(factory)}")
    except TypeError:
        pass  # e.g. a register_family-built closure defined in families.py
    print()
    print(inspect.getsource(factory))


def cmd_similar(args) -> None:
    db = CardDatabase(args.card_db)
    query_text = args.query
    card = db.get_card(args.query)
    if card is not None and card.oracle_text:
        query_text = card.oracle_text
        print(f"# matching against {card.name}'s real oracle text")

    print(f"closest existing catalogue entries to: {query_text[:90]!r}")
    for line in _similar_lines(query_text, args.top):
        print(line)
    print()
    print("run `check \"<one of the names above>\"` to see the full source and adapt it.")


def _similar_lines(query_text: str, top: int) -> list[str]:
    """Rendered ``similar`` rows (two lines per entry) for the ``top`` closest catalogue entries."""
    # Card factories live in `game/card_catalogue/<letter>/<slug>.py` — one
    # file per card, plus `_shared/` for the handful of genuinely-reused
    # helpers (e.g. the Licid cycle) — not in `card_registry` itself any
    # more (that package is just the registration mechanism now). Scan every
    # module under card_catalogue recursively, or almost every real factory
    # function is invisible here.
    pkg_dir = Path(catalogue.__file__).parent.parent / "card_catalogue"

    docstrings: dict[str, str] = {}
    file_by_fn: dict[str, str] = {}
    names_by_fn: dict[str, list[str]] = {}
    for src_path in sorted(pkg_dir.rglob("*.py")):
        tree = ast.parse(src_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("_"):
                doc = ast.get_docstring(node)
                if doc:
                    docstrings[node.name] = doc
                    file_by_fn[node.name] = str(src_path.relative_to(pkg_dir))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "register"
                and len(node.args) >= 2
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[1], ast.Name)
            ):
                names_by_fn.setdefault(node.args[1].id, []).append(node.args[0].value)

    # Docstring convention here is "<quoted oracle text>\n\n— Card Name. <design
    # commentary>" (see any entry `check` prints) — score against the oracle-text
    # preview only, or a long commentary tail swamps the ratio for every card
    # whose comment happens to be verbose.
    scored = []
    for fn, doc in docstrings.items():
        preview = doc.split("\n\n", 1)[0]
        ratio = difflib.SequenceMatcher(None, query_text.lower(), preview.lower()).ratio()
        scored.append((ratio, fn, preview))
    scored.sort(key=lambda t: t[0], reverse=True)

    lines: list[str] = []
    for ratio, fn, preview in scored[:top]:
        names = names_by_fn.get(fn, [])
        label = ", ".join(names) if names else "(unregistered helper)"
        snippet = " ".join(preview.split())[:100]
        lines.append(f"  {ratio:.2f}  {fn}  [{label}]  {file_by_fn.get(fn, '?')}")
        lines.append(f"        {snippet}")
    return lines


#: Two unclaimed clauses at least this textually close are treated as one probable shared
#: primitive by `batch` (empirical: below this, clauses share a verb but not a mechanic).
BATCH_SIMILARITY_THRESHOLD = 0.5


def cmd_batch(args) -> None:
    """Triage several cards at once: list each one's unclaimed clauses and flag look-alike pairs."""
    db = CardDatabase(args.card_db)
    clauses: list[tuple[str, str]] = []
    for name in args.names:
        try:
            card = load_card(db, name)
        except SystemExit:
            print(f"{name}: NOT FOUND in the cache (see suggestions above); skipped")
            continue
        unclaimed = parse_oracle(card).unclaimed
        print(f"{card.name}: {len(unclaimed)} unclaimed clause(s)")
        for line in unclaimed:
            print(f"    {line!r}")
            clauses.append((card.name, line))
    pairs = [
        (difflib.SequenceMatcher(None, a[1].lower(), b[1].lower()).ratio(), a, b)
        for i, a in enumerate(clauses) for b in clauses[i + 1:] if a[0] != b[0]
    ]
    pairs = sorted((p for p in pairs if p[0] >= BATCH_SIMILARITY_THRESHOLD), key=lambda t: -t[0])
    print()
    if not pairs:
        print("no textually look-alike clauses (also scan for a shared keyword family, e.g. all \"can't be blocked\"): author independently unless one is found.")
        return
    print("look-alike clauses (build the primitive once, then author both):")
    for ratio, a, b in pairs:
        print(f"  {ratio:.2f}  {a[0]} <-> {b[0]}")


# --- CLI -------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def add_name_cmd(name: str, help_text: str):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("name", help="cached card name (exact or close — near-misses are suggested)")
        p.add_argument("--card-db", type=Path, default=DEFAULT_DB_PATH)
        return p

    add_name_cmd("text", "real oracle text + parse verdict + unclaimed clauses")
    add_name_cmd("reuse", "parser-claimed specs as paste-ready AbilitySpec source")
    p_scaffold = add_name_cmd("scaffold", "full factory + register() + test skeleton")
    p_scaffold.add_argument("--write", action="store_true",
                            help="save the module and append its __init__ import; print only the test skeleton")
    p_scaffold.add_argument("--shard", action="store_true",
                            help="ENG-80: emit a declarative JSON shard (no .py, no __init__ edit); with --write, save it")

    p_shard = sub.add_parser("shard", help="a registered .py card as a declarative JSON shard (round-trip helper)")
    p_shard.add_argument("name")
    p_shard.add_argument("--write", action="store_true", help="save the shard under game/card_catalogue_data/")
    p_shard.add_argument("--delete-module", action="store_true",
                         help="with --write: remove the pure-declarative .py module and its __init__ import")

    p_batch = sub.add_parser("batch", help="unclaimed clauses of several cards + look-alike pairs (shared-primitive triage)")
    p_batch.add_argument("names", nargs="+")
    p_batch.add_argument("--card-db", type=Path, default=DEFAULT_DB_PATH)

    p_check = sub.add_parser("check", help="is this card already registered? show its source")
    p_check.add_argument("name")

    p_similar = sub.add_parser("similar", help="closest existing catalogue entries to a card or text snippet")
    p_similar.add_argument("query", help="a cached card name, or a raw oracle-text snippet")
    p_similar.add_argument("--top", type=int, default=8)
    p_similar.add_argument("--card-db", type=Path, default=DEFAULT_DB_PATH)

    args = parser.parse_args()
    {
        "text": cmd_text,
        "reuse": cmd_reuse,
        "scaffold": cmd_scaffold,
        "check": cmd_check,
        "shard": cmd_shard,
        "similar": cmd_similar,
        "batch": cmd_batch,
    }[args.command](args)


if __name__ == "__main__":
    main()
