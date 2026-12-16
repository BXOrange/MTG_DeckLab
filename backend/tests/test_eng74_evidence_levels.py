"""ENG-74 M2: behaviour-evidence levels (`parsed` < `bound` < `executed`) in the coverage ledger.

Reference: services/coverage_db.py (`card_evidence`), scripts/behaviour_evidence.py, scripts/coverage_report.py.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace

import pytest

from mtg_analyzer.game.card_registry import specs_for
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.services import coverage_db as cov
from scripts import behaviour_evidence as ev


def _bolt(text="Lightning Bolt deals 3 damage to any target."):
    return Card(id="bolt", name="Lightning Bolt", type_line="Instant", is_instant=True, oracle_text=text)


def _candidates(card, db):
    return [(card.name, cov.evidence_hash(card), card)]


def test_level_ordering_is_closed_and_weakest_first():
    assert cov.EVIDENCE_LEVELS == ("parsed", "bound", "executed")
    assert cov.evidence_rank("parsed") < cov.evidence_rank("bound") < cov.evidence_rank("executed")
    with pytest.raises(ValueError):
        cov.evidence_rank("proven")
    with pytest.raises(ValueError), cov.CoverageDatabase(":memory:") as db:
        db.set_evidence("X", "h", "proven")


def test_evidence_row_is_valid_only_for_its_evidence_hash():
    with cov.CoverageDatabase(":memory:") as db:
        db.set_evidence("Lightning Bolt", "h1", cov.EVIDENCE_BOUND)
        assert db.get_evidence("lightning bolt", "h1") == ("bound", "")
        assert db.get_evidence("Lightning Bolt", "h2") is None  # the card's bound behaviour changed


def test_evidence_survives_a_parser_bump_but_not_a_behaviour_change(monkeypatch):
    """ENG-78: the key is what the card binds, so an unrelated PARSER_VERSION bump expires nothing."""
    card, before = _bolt(), cov.evidence_hash(_bolt())
    old_specs = specs_for(card)
    for spec in old_specs:
        spec.parser = replace(spec.parser, version="0")  # an older parser's stamp on the same specs
        spec.raw_text = "other wording"
    with monkeypatch.context() as patched:
        patched.setattr("mtg_analyzer.game.card_registry.specs_for", lambda _card: old_specs)
        assert cov.evidence_hash(card) == before
        old_specs[-1].effects[0].params["amount"] = 4
        assert cov.evidence_hash(card) != before
    assert cov.evidence_hash(_bolt("Lightning Bolt deals 4 damage to any target.")) != before
    assert cov.content_hash(card, "1") != cov.content_hash(card, "2")  # a coverage row still expires with the parser
    monkeypatch.setattr(cov, "EVIDENCE_EPOCH", cov.EVIDENCE_EPOCH + 1)
    assert cov.evidence_hash(card) != before  # an engine-wide change expires everything on purpose


def test_evidence_covers_the_authored_module_and_the_back_half(tmp_path, monkeypatch):
    module = tmp_path / "card.py"
    module.write_text("one")
    monkeypatch.setattr("mtg_analyzer.game.card_registry.core.authored_source_files", lambda _name: [module])
    cov._catalogue_source.cache_clear()
    before = cov.evidence_hash(_bolt())
    module.write_text("two")
    cov._catalogue_source.cache_clear()
    assert cov.evidence_hash(_bolt()) != before
    cov._catalogue_source.cache_clear()


def test_authored_source_files_names_the_card_module_and_its_runtime():
    from mtg_analyzer.game.card_registry import core

    with_runtime = [files for name in core._REGISTRY if len(files := core.authored_source_files(name)) == 2]
    assert with_runtime and all(files[1].name == f"{files[0].stem}_runtime.py" for files in with_runtime)
    assert core.authored_source_files("No Such Card") == []


def test_bound_is_recorded_for_a_real_card():
    card = _bolt()
    with cov.CoverageDatabase(":memory:") as db:
        levels, failures = ev.measure_evidence(_candidates(card, db), db, run_bound=True)
        assert levels == {card.name: (cov.EVIDENCE_BOUND, "")} and not failures
        assert db.get_evidence(card.name, cov.evidence_hash(card)) == (cov.EVIDENCE_BOUND, "")
        # Without --evidence the report only reads what is recorded; a parser bump makes it fall back to parsed.
        again, _ = ev.measure_evidence(_candidates(card, db), db, run_bound=False)
        assert again[card.name][0] == cov.EVIDENCE_BOUND
        stale = [(card.name, "another-hash", card)]
        assert ev.measure_evidence(stale, db, run_bound=False)[0][card.name] == (cov.EVIDENCE_PARSED, "")


def test_bind_failure_stays_parsed_with_its_detail(monkeypatch):
    def boom(obj):
        raise RuntimeError("cannot attach 'x' 12")

    monkeypatch.setattr(ev, "bind_from_catalogue", boom)
    card = _bolt()
    with cov.CoverageDatabase(":memory:") as db:
        db.set_evidence(card.name, cov.evidence_hash(card), cov.EVIDENCE_EXECUTED)
        levels, failures = ev.measure_evidence(_candidates(card, db), db, run_bound=True)
        level, detail = levels[card.name]
        assert level == cov.EVIDENCE_PARSED and "front: RuntimeError" in detail  # executed is withdrawn
        assert db.get_evidence(card.name, cov.evidence_hash(card)) == (level, detail)
        assert failures == {"front: RuntimeError: cannot attach <x> N": 1}


def test_a_still_valid_executed_row_survives_a_successful_bind():
    card = _bolt()
    with cov.CoverageDatabase(":memory:") as db:
        db.set_evidence(card.name, cov.evidence_hash(card), cov.EVIDENCE_EXECUTED)
        levels, _ = ev.measure_evidence(_candidates(card, db), db, run_bound=True)
        assert levels[card.name][0] == cov.EVIDENCE_EXECUTED


def test_opening_an_old_schema_file_adds_the_table_and_keeps_every_row(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE card_coverage (name TEXT PRIMARY KEY COLLATE NOCASE, content_hash TEXT NOT NULL,
            parser_version TEXT NOT NULL, coverage TEXT NOT NULL, source TEXT NOT NULL, covered INTEGER NOT NULL,
            unclaimed TEXT NOT NULL, updated_at TEXT NOT NULL);
        INSERT INTO card_coverage VALUES ('Old Card', 'h', '1', 'modeled', 'parser', 1, '[]', 't');
        CREATE TABLE snapshots (id INTEGER PRIMARY KEY AUTOINCREMENT, taken_at TEXT NOT NULL,
            parser_version TEXT NOT NULL, total INTEGER NOT NULL, covered INTEGER NOT NULL,
            fraction REAL NOT NULL, top_templates TEXT NOT NULL);
        INSERT INTO snapshots (taken_at, parser_version, total, covered, fraction, top_templates)
            VALUES ('t', '1', 2, 1, 0.5, '[]');
    """)
    old.commit()
    old.close()
    for _ in range(2):  # idempotent
        with cov.CoverageDatabase(path) as db:
            assert db.get_by_name("Old Card").content_hash == "h"
            assert db.counts() == (1, 1)
            assert len(db.latest_snapshots()) == 1
            assert db.get_evidence("Old Card", "h") is None
    check = sqlite3.connect(path)
    assert check.execute("SELECT COUNT(*) FROM card_evidence").fetchone()[0] == 0
    check.close()
