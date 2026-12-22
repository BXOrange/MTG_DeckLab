"""PAR-353 M1: the per-card acceptance gate `scripts/accept_authored.py` passes a sound card and names the failing check
of a broken one. Cards are synthetic registrations (monkeypatched into the registry), so the default suite needs no cache."""

from __future__ import annotations

import pytest

from mtg_analyzer.game.card_registry import core
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec
from scripts import accept_authored as gate

BOLT = "Gate Bolt"


def _bolt_card(name: str = BOLT) -> Card:
    return Card(id=name, name=name, type_line="Instant", is_instant=True, mana_cost_string="{R}",
                oracle_text=f"{name} deals 3 damage to any target.")


def _bolt_specs(**extra) -> list[AbilitySpec]:
    return [AbilitySpec("spell_effect", [EffectSpec("damage", {"amount": 3, "target_kind": "any", **extra})])]


def _status(report: gate.CardReport, check: str) -> str:
    return next(c.status for c in report.checks if c.name == check)


def test_a_sound_authored_card_passes_every_check_but_the_test(monkeypatch):
    monkeypatch.setitem(core._REGISTRY, BOLT.lower(), _bolt_specs)
    [report] = gate.accept({BOLT: _bolt_card()}, run_tests=False)
    assert report.passed, [(c.name, c.detail) for c in report.checks]
    assert [c.name for c in report.checks] == ["authored", "frames", "bind", "execute"]
    assert _status(report, "execute") == gate.PASS


def test_a_param_key_outside_the_frame_fails_the_frames_check(monkeypatch):
    monkeypatch.setitem(core._REGISTRY, BOLT.lower(), lambda: _bolt_specs(banana=1))
    [report] = gate.accept({BOLT: _bolt_card()}, run_tests=False)
    assert not report.passed
    assert _status(report, "frames") == gate.FAIL
    assert "banana" in report.failures[0].detail


def test_an_unregistered_card_fails_authored_and_skips_the_rest():
    [report] = gate.accept({"Never Authored": _bolt_card("Never Authored")}, run_tests=False)
    assert [c.name for c in report.failures] == ["authored"]
    assert [c.name for c in report.checks] == ["authored"]


def test_a_card_missing_from_the_cache_fails():
    [report] = gate.accept({"Not A Card": None}, run_tests=False)
    assert not report.passed


def test_an_effect_that_crashes_when_played_fails_execute(monkeypatch):
    monkeypatch.setitem(core._REGISTRY, BOLT.lower(), _bolt_specs)
    monkeypatch.setattr(gate.sm, "smoke_with_timeout", lambda card: gate.sm.SmokeResult(gate.sm.EXCEPTION, "boom"))
    [report] = gate.accept({BOLT: _bolt_card()}, run_tests=False)
    assert _status(report, "execute") == gate.FAIL


def test_a_no_op_is_a_warning_unless_strict(monkeypatch):
    monkeypatch.setitem(core._REGISTRY, BOLT.lower(), _bolt_specs)
    monkeypatch.setattr(gate.sm, "smoke_with_timeout", lambda card: gate.sm.SmokeResult(gate.sm.NO_OP, "nothing"))
    assert gate.accept({BOLT: _bolt_card()}, run_tests=False)[0].passed
    assert not gate.accept({BOLT: _bolt_card()}, run_tests=False, strict=True)[0].passed


def test_test_check_runs_the_named_target_and_reports_a_failing_node(monkeypatch, tmp_path):
    monkeypatch.setitem(core._REGISTRY, BOLT.lower(), _bolt_specs)
    verdicts = {"ok.py": (True, "1 passed"), "bad.py::test_x": (False, "1 failing: bad.py::test_x")}
    monkeypatch.setattr(gate, "run_pytest", lambda targets: {t: verdicts[t] for t in targets})
    [ok] = gate.accept({BOLT: _bolt_card()}, {BOLT: ["ok.py"]})
    assert _status(ok, "test") == gate.PASS
    [bad] = gate.accept({BOLT: _bolt_card()}, {BOLT: ["bad.py::test_x"]})
    assert _status(bad, "test") == gate.FAIL and "bad.py::test_x" in bad.failures[0].detail


def test_run_pytest_really_runs_a_failing_and_a_passing_file(tmp_path):
    good = tmp_path / "test_good_gate.py"
    good.write_text("def test_a():\n    assert True\n")
    bad = tmp_path / "test_bad_gate.py"
    bad.write_text("def test_b():\n    assert False\n")
    verdict = gate.run_pytest([str(good), str(bad)])
    assert verdict[str(good)][0] is True
    assert verdict[str(bad)][0] is False


def test_format_report_names_the_failing_check_and_counts():
    ok, bad = gate.CardReport("A"), gate.CardReport("B")
    ok.add("authored", gate.PASS)
    bad.add("frames", gate.FAIL, "damage.banana: key outside the type's frame")
    text = gate.format_report([ok, bad])
    assert "PASS  A" in text and "FAIL  B  [frames]" in text and "1/2 passed" in text


@pytest.mark.parametrize("name", ["Boulder Jockey", "Brudiclad, Telchor Engineer", "Benthic Explorers"])
def test_real_authored_cards_pass(name):
    from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH
    with CardDatabase(DEFAULT_DB_PATH) as db:
        card = db.get_card(name)
    if card is None:
        pytest.skip("card cache lacks the card")
    [report] = gate.accept({name: card}, run_tests=False)
    assert report.passed, [(c.name, c.detail) for c in report.failures]
