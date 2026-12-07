"""Record ``tests/data/eng72_target_golden.json.gz``: `legal_targets` for every allowed target kind on the ENG-72 sample board.

The golden was recorded at the commit *before* ``legal_targets`` dispatched on structure (ENG-72 M2); re-recording it
after a behaviour change defeats its purpose, so do that only for a documented, reviewed change::

    python scripts/record_target_golden.py [--out PATH]
"""

import argparse
import gzip
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

GOLDEN = BACKEND / "tests" / "data" / "eng72_target_golden.json.gz"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=GOLDEN)
    args = parser.parse_args()
    from mtg_analyzer.game.targeting import ALLOWED_TARGET_KINDS
    from tests.support import target_boards

    data = target_boards.snapshot(ALLOWED_TARGET_KINDS)
    data["kinds"] = sorted(ALLOWED_TARGET_KINDS)
    with gzip.GzipFile(args.out, "wb", 9, mtime=0) as handle:
        handle.write(json.dumps(data, separators=(",", ":")).encode("utf-8"))
    print(f"{len(data['matrix'])} scenarios, {len(data['lists'])} distinct results -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
