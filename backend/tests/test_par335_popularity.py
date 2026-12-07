"""PAR-335: EDHREC-rank weights and bucket reports of the planning tools (small fixtures, no production cache)."""

import importlib.util
from pathlib import Path

import pytest

from scripts import commander_tail_report as tail
from scripts import coverage_report
from scripts import popularity
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.services.raw_card_store import RawCardStore

_SKILLS = Path(__file__).resolve().parents[2] / ".claude" / "skills"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ranks_from_raw_reads_offline_records_and_ignores_bad_ranks():
    ranks = popularity.ranks_from_raw([
        {"name": "Sol Ring", "edhrec_rank": 1},
        {"name": "Nobody", "edhrec_rank": None},
        {"name": "Odd", "edhrec_rank": "7"},
        {"name": "Zero", "edhrec_rank": 0},
        {"name": "Flag", "edhrec_rank": True},
        {"name": "Fire // Ice", "edhrec_rank": 900},
        {"name": "Twin", "edhrec_rank": 30000},
        {"name": "Twin", "edhrec_rank": 40},
    ])
    assert ranks == {"Sol Ring": 1, "Fire // Ice": 900, "Fire": 900, "Ice": 900, "Twin": 40}


def test_load_ranks_reads_a_raw_store_without_fetching():
    with RawCardStore(":memory:") as store:
        store.upsert_many([{"oracle_id": "a", "name": "A", "edhrec_rank": 12},
                           {"oracle_id": "b", "name": "B"}])
        assert popularity.load_ranks(store) == {"A": 12}


@pytest.mark.parametrize(("rank", "label"), [
    (1, "top 500"), (500, "top 500"), (501, "top 1,000"), (1000, "top 1,000"),
    (1001, "top 2,000"), (2000, "top 2,000"), (2001, "top 5,000"), (5000, "top 5,000"),
    (5001, "rest"), (35000, "rest"), (None, "unranked"),
])
def test_bucket_boundaries(rank, label):
    assert popularity.bucket_of(rank) == label


def test_weights_fall_with_rank_and_unranked_is_lowest():
    weights = [popularity.rank_weight(r) for r in (1, 501, 1001, 2001, 5001)]
    assert weights == sorted(weights, reverse=True) and len(set(weights)) == len(weights)
    assert popularity.rank_weight(None) < min(weights)
    assert popularity.rank_weight(None) > 0


def test_unranked_cards_do_not_crash_and_weigh_least():
    ranks = {"Staple": 10}
    counts = popularity.bucket_histogram(["Staple", "Mystery", "Mystery"], ranks)
    assert counts["top 500"] == 1 and counts["unranked"] == 1 and sum(counts.values()) == 2
    assert popularity.weighted(["Mystery"], {}) == popularity.UNRANKED_WEIGHT
    assert "unranked 1" in popularity.format_histogram(["Staple", "Mystery"], ranks)
    assert popularity.load_ranks(store=type("Empty", (), {"iter_raw": lambda self: iter(())})()) == {}


def test_a_few_staples_outweigh_many_unranked_cards():
    ranks = {f"S{i}": 800 for i in range(3)}
    staples = list(ranks)
    unranked = [f"U{i}" for i in range(20)]
    assert popularity.weighted(staples, ranks) > popularity.weighted(unranked, ranks)


def test_package_score_divides_by_effort_and_guards_zero():
    ranks = {"A": 1, "B": 2}
    assert popularity.package_score(["A", "B"], ranks, effort=4) == popularity.weighted(["A", "B"], ranks) / 4
    assert popularity.package_score(["A"], ranks, effort=0) == popularity.rank_weight(1)


def test_axes_package_table_ranks_by_weighted_unlock_per_effort():
    axes = _load(_SKILLS / "find-fragments" / "scripts" / "fragment_axes.py", "fragment_axes_par335")
    rows = [
        {"card": "Staple", "clause": "do thing a.", "ticket": "P-A", "also": []},
        {"card": "Tail1", "clause": "do thing b.", "ticket": "P-B", "also": []},
        {"card": "Tail2", "clause": "do thing b.", "ticket": "P-B", "also": []},
        {"card": "Tail3", "clause": "do thing b.", "ticket": "P-B", "also": []},
    ]
    table = axes.package_table(rows, [], {"Staple": 100})
    assert [r["ticket"] for r in table] == ["P-A", "P-B"]
    assert table[0]["weight"] == popularity.rank_weight(100) and table[0]["histogram"]["top 500"] == 1
    assert table[1]["histogram"]["unranked"] == 3 and table[1]["only"] == 3
    # Unranked-only input works as well.
    assert axes.package_table(rows, [], {})[0]["ticket"] == "P-B"


def _card(name, text):
    return Card(id=name, name=name, oracle_text=text, type_line="Creature")


def test_tail_report_orders_clusters_and_cards_by_popularity():
    cards = [_card(f"Pop{i}", "frobnicate the grobnitz widget.") for i in range(2)]
    cards += [_card(f"Dull{i}", "quibble the flange sprocket.") for i in range(5)]
    ranks = {"Pop0": 100, "Pop1": 700}
    payload = tail.build_report(cards, min_cluster=2, ranks=ranks)
    clusters = payload["buckets"]["B"]
    assert [row["cards"][0] for row in clusters][0] == "Pop0"
    assert clusters[0]["cards"] == ["Pop0", "Pop1"]
    assert clusters[0]["rank_buckets"]["top 500"] == 1 and clusters[0]["rank_buckets"]["top 1,000"] == 1
    assert payload["rank_buckets"]["B"]["unranked"] == 5
    # Without ranks the old order (by count) is unchanged and nothing crashes.
    plain = tail.build_report(cards, min_cluster=2)
    assert len(plain["buckets"]["B"][0]["cards"]) == 5


def test_coverage_report_measure_records_a_status_per_card():
    cards = [_card("Plain Bear", ""), _card("Gap", "frobnicate the grobnitz widget.")]
    status: dict[str, str] = {}
    total, covered, *_ = coverage_report.measure(cards, None, status=status)
    assert total == 2 and status["Gap"] == "open" and status["Plain Bear"] in {"covered", "open"}
    assert covered == sum(1 for s in status.values() if s == "covered")
