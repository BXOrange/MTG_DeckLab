"""PAR-355: the slot inventory (lexicon, fillers, candidate list, queues) and the ordered parallel pool map."""

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / ".claude" / "skills" / "find-fragments" / "scripts"))

import fragment_axes as axes  # noqa: E402  (skill scripts outside the package)
import slot_inventory as si  # noqa: E402
from scripts.parallel_pool import ordered_map  # noqa: E402


def _square(n: int) -> int:
    return n * n


def test_parallel_map_is_item_for_item_the_serial_map():
    items = list(range(103))
    assert ordered_map(_square, items, jobs=4) == [_square(n) for n in items]
    assert ordered_map(_square, items, jobs=1) == [_square(n) for n in items]
    assert ordered_map(_square, [], jobs=4) == []
    assert ordered_map(_square, [3], jobs=4) == [9]


def test_function_words_are_not_subtypes():
    # v1218 lexicon noise: "of" and "will" are subtype spellings (Time Lord/"Will").
    assert si.category("of") == "of"
    assert si.category("will") == "will"
    assert si.category("goblin") == "<sub>"
    assert si.category("nonartifact") == "<nontype>"
    assert si.abstract("all will be one") == "all will be one"


def test_fillers_are_extracted_per_slot_kind():
    found = si.fillers("destroy target creature you control if you control an artifact, "
                       "draw cards equal to the number of lands you control.")
    assert "target <type> you control" in found["np"]
    assert any(c.startswith("you control an <type>") for c in found["cond"])
    assert found["amt"] and found["frame"][0].startswith("destroy")


def test_candidate_list_drives_owner_and_queue_order(tmp_path):
    (tmp_path / "composition_candidates.txt").write_text("# parser_version 0\nCard B\n", encoding="utf-8")
    rows = [{"card": "Card A", "rank": None, "novel": {}}, {"card": "Card B", "rank": 900, "novel": {}},
            {"card": "Card C", "rank": 10, "novel": {"np": ["x y"]}}, {"card": "Card D", "rank": 10, "novel": {}}]
    (tmp_path / "novel_fillers.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert axes.load_candidates(tmp_path / "composition_candidates.txt") == {"Card B"}
    assert axes.load_candidates(tmp_path / "missing.txt") == frozenset()
    queues = si.load_queues(tmp_path)
    assert [r["card"] for r in queues[axes.DEFAULT_OWNER]] == ["Card C", "Card D", "Card A"]
    assert [r["card"] for r in queues[axes.COMPOSITION_OWNER]] == ["Card B"]
