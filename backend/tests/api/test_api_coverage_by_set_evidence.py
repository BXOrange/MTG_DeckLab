"""ENG-74 M4: GET /api/cards/coverage-by-set splits covered cards by valid behaviour evidence.

A ledger row counts only while its content_hash equals the card's current `evidence_hash`; the endpoint reads the
ledger read-only and reports null (unknown) when the ledger is absent.
"""

from fastapi.testclient import TestClient

from mtg_analyzer.api.app import app
from mtg_analyzer.api.cards import coverage_for, get_coverage_ledger_path
from mtg_analyzer.api.dependencies import get_card_database
from mtg_analyzer.services.scryfall_client import card_from_scryfall_data
from mtg_analyzer.services.card_database import CardDatabase
from mtg_analyzer.services.coverage_db import (
    EVIDENCE_BOUND,
    EVIDENCE_EXECUTED,
    CoverageDatabase,
    evidence_hash,
)


def _spell(name: str, text: str, set_code: str = "tst"):
    return card_from_scryfall_data({
        "id": f"00000000-0000-4000-8000-{abs(hash(name)) % 10**12:012d}",
        "name": name, "mana_cost": "{R}", "cmc": 1.0, "type_line": "Instant",
        "oracle_text": text, "colors": ["R"], "color_identity": ["R"], "keywords": [],
        "set": set_code, "rarity": "common",
        "image_uris": {"small": "", "normal": "", "large": "", "png": ""},
    })


EXECUTED_CARD = _spell("Evidence Executed", "Evidence Executed deals 3 damage to any target.")
BOUND_CARD = _spell("Evidence Bound", "Evidence Bound deals 2 damage to any target.")
STALE_CARD = _spell("Evidence Stale", "Evidence Stale deals 4 damage to any target.")
NO_ROW_CARD = _spell("Evidence Absent", "Evidence Absent deals 1 damage to any target.")
UNCOVERED_CARD = _spell("Evidence Uncovered", "Frobnicate the quux sideways.")


class TestCoverageBySetEvidence:
    def setup_method(self):
        database = CardDatabase()
        database.save_cards([EXECUTED_CARD, BOUND_CARD, STALE_CARD, NO_ROW_CARD, UNCOVERED_CARD])
        app.dependency_overrides[get_card_database] = lambda: database
        self.client = TestClient(app)

    def teardown_method(self):
        app.dependency_overrides.pop(get_card_database, None)
        app.dependency_overrides.pop(get_coverage_ledger_path, None)

    def test_cards_under_test_are_covered_as_intended(self):
        assert all(coverage_for(c)["modeled"] for c in (EXECUTED_CARD, BOUND_CARD, STALE_CARD, NO_ROW_CARD))
        assert not coverage_for(UNCOVERED_CARD)["modeled"]

    def test_valid_executed_and_bound_count_stale_and_missing_do_not(self, tmp_path):
        ledger = tmp_path / "coverage.db"
        with CoverageDatabase(ledger) as db:
            db.set_evidence(EXECUTED_CARD.name, evidence_hash(EXECUTED_CARD), EVIDENCE_EXECUTED)
            db.set_evidence(BOUND_CARD.name, evidence_hash(BOUND_CARD), EVIDENCE_BOUND)
            db.set_evidence(STALE_CARD.name, "stale-hash-from-an-older-parser", EVIDENCE_EXECUTED)
            db.set_evidence(UNCOVERED_CARD.name, evidence_hash(UNCOVERED_CARD), EVIDENCE_EXECUTED)
        app.dependency_overrides[get_coverage_ledger_path] = lambda: ledger

        rows = self.client.get("/api/cards/coverage-by-set").json()

        assert len(rows) == 1
        row = rows[0]
        assert (row["total"], row["covered"]) == (5, 4)
        assert (row["executed"], row["bound"]) == (1, 1)

    def test_missing_ledger_reports_null_and_creates_nothing(self, tmp_path):
        ledger = tmp_path / "data" / "coverage.db"
        app.dependency_overrides[get_coverage_ledger_path] = lambda: ledger

        rows = self.client.get("/api/cards/coverage-by-set").json()

        assert rows[0]["covered"] == 4
        assert rows[0]["executed"] is None and rows[0]["bound"] is None
        assert not ledger.exists() and not ledger.parent.exists()

    def test_ledger_without_evidence_table_reports_null_and_is_not_migrated(self, tmp_path):
        import sqlite3

        ledger = tmp_path / "old.db"
        connection = sqlite3.connect(ledger)
        connection.execute("CREATE TABLE card_coverage (name TEXT)")
        connection.commit()
        connection.close()
        app.dependency_overrides[get_coverage_ledger_path] = lambda: ledger

        rows = self.client.get("/api/cards/coverage-by-set").json()

        assert rows[0]["executed"] is None and rows[0]["bound"] is None
        connection = sqlite3.connect(ledger)
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        connection.close()
        assert tables == {"card_coverage"}
