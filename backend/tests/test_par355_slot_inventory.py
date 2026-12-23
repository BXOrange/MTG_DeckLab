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
    assert [r["card"] for r in queues[axes.DEFAULT_OWNER]] == ["Card C", "Card D", "Card B", "Card A"]


def _rec(card, rank, **novel):
    return {"card": card, "rank": rank, "novel": {k: v if isinstance(v, list) else [v] for k, v in novel.items()}}


def test_phase_queue_orders_phases_counts_and_clusters():
    cards = [
        _rec("A2", 4000, np="x"), _rec("A1", 100, np="x"),             # Phase A: rank order, ignores clusters
        _rec("Noted", 200, np="x"),                                    # GAP_NOTES: Phase C even at rank 200
        _rec("B-solo", 6000, np="solo"),                               # 1 filler, shared with nobody
        _rec("B-s1", 9000, np="shared"), _rec("B-s2", 7000, np="shared"), _rec("B-s3", 8000, np="shared"),
        _rec("B-t1", 5001, np="pair"), _rec("B-t2", 20000, np="pair"),
        _rec("B-two", 5500, np=["shared", "q"]),                       # 2 fillers: after every 1-filler card
        _rec("B-none", 30000),                                         # overlap candidate: before the 1-filler ones
        _rec("B-unranked", None, np="shared"),
        _rec("Many", 6500, np=[f"f{i}" for i in range(si.MANY_FILLERS + 1)]),  # too many fillers: Phase C
    ]
    ordered = si.phase_queue(cards, {"Noted": "tried"})
    names = [e["card"] for e in ordered]
    assert names[:2] == ["A1", "A2"] and {e["phase"] for e in ordered[:2]} == {"A"}
    b = [e for e in ordered if e["phase"] == "B"]
    assert [e["card"] for e in b] == ["B-s2", "B-s3", "B-s1", "B-unranked", "B-t1", "B-t2", "B-solo", "B-two",
                                       "B-none"]
    assert {e["cluster"] for e in b[:4]} == {"1-filler: np: shared"}   # 4 cards beat the pair
    assert b[4]["cluster"] == b[5]["cluster"] == "1-filler: np: pair"
    assert b[6]["cluster"] == f"1-filler: {si.UNIQUE_CLUSTER}"
    assert b[8]["cluster"] == si.OVERLAP_CLUSTER   # the 0-filler overlap ceiling closes Phase B
    assert [e["card"] for e in ordered if e["phase"] == "C"] == ["Noted", "Many"]
    assert si.phase_counts(ordered) == {"A": 2, "B": 9, "C": 2}


def test_batches_are_disjoint_and_never_span_phases():
    cards = [_rec(f"a{i}", 10 + i, np="x") for i in range(5)] + [_rec(f"b{i}", 6000 + i, np="y") for i in range(5)]
    cards += [_rec(f"c{i}", 7000 + i, np="z") for i in range(3)]
    batches = si.make_batches(si.phase_queue(cards, {}), size=4)
    flat = [c for b in batches for c in b["cards"]]
    assert sorted(flat) == sorted(c["card"] for c in cards) and len(flat) == len(set(flat))
    assert all(len(b["cards"]) <= 4 for b in batches)
    assert [b["phase"] for b in batches] == ["A", "A", "B", "B"]
    assert batches[2]["cards"][0] == "b0"            # larger cluster (5) first, then split at the size
    assert batches[3]["cards"] == ["b4", "c0", "c1", "c2"]  # a nearly empty batch is filled across the boundary
    assert si.make_batches(si.phase_queue(cards, {}), size=2)[3]["cards"] == ["b0", "b1"]
