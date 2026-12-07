#!/usr/bin/env python3
"""The three model counts every `PARSER_VERSION_HISTORY.md` entry records (ENG-73, section 9 rules 5 and 8).

    python scripts/model_counts.py          # handler rows, registered effect types, and the suffix to paste
    python scripts/model_counts.py --keys   # also measure the distinct param keys (full card cache, about 200 s)

An entry ends with the suffix this prints, e.g. ``Model counts: handler rows 1,081, effect types 808,
param keys 782.``; `tests/test_eng73_growth_gate.py` reads the newest entry back, compares rows and types
with the live registries, and holds all three under their recorded ceilings.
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
    r"Model counts: handler rows (?P<rows>[\d,]+), effect types (?P<types>[\d,]+), param keys (?P<keys>[\d,]+)\.\s*$"
)


def handler_row_count() -> int:
    from mtg_analyzer.parser.oracle.catalogue import effect_rows  # noqa: F401  assembles HANDLERS
    from mtg_analyzer.parser.oracle.catalogue.handlers import HANDLERS

    return len(HANDLERS)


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


def suffix(rows: int, types: int, keys: int) -> str:
    return f"Model counts: handler rows {rows:,}, effect types {types:,}, param keys {keys:,}."


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keys", action="store_true", help="measure the distinct param keys over the card cache")
    args = ap.parse_args()
    rows, types = handler_row_count(), effect_type_count()
    if not args.keys:
        print(f"handler rows {rows:,}, effect types {types:,}; add --keys for the param-key count")
        return 0
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.services.card_database import CardDatabase

    with CardDatabase(DB_PATH) as db:
        cards = db.list_cards()
    print(suffix(rows, types, distinct_param_keys(cards)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
