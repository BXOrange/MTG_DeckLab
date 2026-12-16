#!/usr/bin/env python3
"""The model counts every `PARSER_VERSION_HISTORY.md` entry records (ENG-73, ENG-77; section 9 rules 5 and 8).

    python scripts/model_counts.py          # the three grammar tables and the registered effect types
    python scripts/model_counts.py --keys   # also measure the distinct param keys (full card cache, about 200 s)
                                            # and print the suffix to paste

An entry ends with the suffix this prints, e.g. ``Model counts: handler rows 1,081, static rows 200, line rows 81,
effect types 808, param keys 783.``; `tests/test_eng73_growth_gate.py` reads the newest entry back, compares it with the
live registries, holds every count under its recorded ceiling, and refuses growth that no card gain pays for.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

FRAMES_GENERATOR = BACKEND / "scripts" / "build_param_frames.py"
#: The suffix grammar, shared with the test that enforces it.
SUFFIX_PATTERN = re.compile(
    r"Model counts: handler rows (?P<rows>[\d,]+), (?:static rows (?P<static>[\d,]+), line rows (?P<line>[\d,]+), )?"
    r"effect types (?P<types>[\d,]+), param keys (?P<keys>[\d,]+)\.\s*$"
)
#: The justification a growing count needs right before the suffix: how much it grew, for how many newly covered cards.
#: ``Growth: static rows +1 for 4 cards (why no existing row widens).``
GROWTH_PATTERN = re.compile(
    r"Growth: (?P<measure>handler rows|static rows|line rows|effect types|param keys) \+(?P<by>\d+) "
    r"for (?P<cards>[\d,]+) cards \((?P<reason>[^)]+)\)\."
)


def handler_row_count() -> int:
    from mtg_analyzer.parser.oracle.catalogue import effect_rows  # noqa: F401  assembles HANDLERS
    from mtg_analyzer.parser.oracle.catalogue.handlers import HANDLERS

    return len(HANDLERS)


def static_row_count() -> int:
    """Rows of the static-ability table. Uncounted until ENG-77, so static grammar could grow past the gate."""
    from mtg_analyzer.parser.oracle.catalogue.static_handlers import STATIC_MATCHERS

    return len(STATIC_MATCHERS)


def line_row_count() -> int:
    """Rows of the segmenter's whole-line table (uncounted until ENG-77)."""
    from mtg_analyzer.parser.oracle.segmenter import LINE_MATCHERS

    return len(LINE_MATCHERS)


def effect_type_count() -> int:
    from mtg_analyzer.game.effects import EffectRegistry

    return len(EffectRegistry._factories)


def distinct_param_keys(cards) -> int:
    """Distinct param keys over the MODELED parser specs of ``cards`` (the ENG-71 walk)."""
    from mtg_analyzer.parser.oracle import frames
    from mtg_analyzer.parser.oracle.gate import parse_oracle

    module_spec = importlib.util.spec_from_file_location("build_param_frames", FRAMES_GENERATOR)
    generator = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(generator)
    known = set(frames.FRAMES)
    nodes: list = []
    for printed in cards:
        result = parse_oracle(printed)
        if result.modeled:
            for spec in result.specs:
                generator.effect_nodes(spec, known, nodes)
    return len({key for _, params in nodes for key in params})


def suffix(rows: int, static: int, line: int, types: int, keys: int) -> str:
    return (f"Model counts: handler rows {rows:,}, static rows {static:,}, line rows {line:,}, "
            f"effect types {types:,}, param keys {keys:,}.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keys", action="store_true", help="measure the distinct param keys over the card cache")
    args = ap.parse_args()
    rows, static, line, types = handler_row_count(), static_row_count(), line_row_count(), effect_type_count()
    if not args.keys:
        print(f"handler rows {rows:,}, static rows {static:,}, line rows {line:,}, effect types {types:,}; add --keys for the param-key count")
        return 0
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.services.card_database import CardDatabase

    with CardDatabase(DB_PATH) as db:
        cards = db.list_cards()
    print(suffix(rows, static, line, types, distinct_param_keys(cards)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
