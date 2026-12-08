"""ENG-74 M3: the smoke tier (scripts/smoke_modeled.py) -- real engine, standard board, closed outcome set.

The synthetic-card tests run in the default suite; `smoke`-marked tests play real cache cards (opt in with `--smoke`).
"""

from __future__ import annotations

import pytest

from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.services import coverage_db as cov
from scripts import smoke_modeled as sm


def _bolt() -> Card:
    return Card(id="bolt", name="Smoke Bolt", type_line="Instant", is_instant=True, mana_cost_string="{R}",
                oracle_text="Smoke Bolt deals 3 damage to any target.")


def test_outcome_set_is_closed_and_every_precedence_entry_is_an_outcome():
    assert set(sm._PRECEDENCE) == set(sm.OUTCOMES)


def test_a_damage_spell_is_ok_and_changes_the_opponents_board():
    result = sm.smoke_card(_bolt())
    assert result.outcome == sm.OK, result


def test_a_card_with_nothing_to_drive_is_skipped_kind():
    bear = Card(id="v", name="Smoke Vanilla", type_line="Creature — Bear", is_creature=True, power=2, toughness=2,
                mana_cost_string="{G}")
    assert sm.smoke_card(bear).outcome == sm.SKIPPED_KIND


def test_an_unchanged_digest_is_a_no_op(monkeypatch):
    monkeypatch.setattr(sm, "changed", lambda before, after: [])
    assert sm.smoke_card(_bolt()).outcome == sm.NO_OP


def test_an_offered_action_the_engine_refuses_is_an_exception_finding(monkeypatch):
    def refuse(session, payload):
        raise sm._Refused("cast_spell: ValueError: boom")

    monkeypatch.setattr(sm, "_apply", refuse)
    result = sm.smoke_card(_bolt())
    assert result.outcome == sm.EXCEPTION and "boom" in result.detail


def test_exception_wins_then_ok_when_exercises_disagree():
    pick = sm.combine([sm.SmokeResult(sm.NO_OP), sm.SmokeResult(sm.OK), sm.SmokeResult(sm.EXCEPTION, "x")])
    assert pick.outcome == sm.EXCEPTION
    assert sm.combine([sm.SmokeResult(sm.NO_OP), sm.SmokeResult(sm.OK)]).outcome == sm.OK


@pytest.mark.parametrize("outcome", [o for o in sm.OUTCOMES if o != sm.OK])
def test_only_ok_writes_executed(outcome):
    card = _bolt()
    with cov.CoverageDatabase(":memory:") as db:
        db.set_evidence(card.name, cov.content_hash(card), cov.EVIDENCE_BOUND)
        assert sm.record(db, card, sm.SmokeResult(outcome)) is False
        assert db.get_evidence(card.name, cov.content_hash(card)) == (cov.EVIDENCE_BOUND, "")
        assert sm.record(db, card, sm.SmokeResult(sm.OK)) is True
        assert db.get_evidence(card.name, cov.content_hash(card))[0] == cov.EVIDENCE_EXECUTED


#: One real card per driven kind and the outcome the standard board must give it.
_REAL_CARDS = {
    "Lightning Bolt": sm.OK,            # targeted spell
    "Sakura-Tribe Elder": sm.OK,        # activated (sacrifice) plus an ETB choice answered
    "Llanowar Elves": sm.OK,            # mana ability
    "Glorious Anthem": sm.OK,           # static, seen on the other permanents
    "Bitterblossom": sm.OK,             # upkeep trigger reached by the two-turn walk
    "Control Magic": sm.OK,             # aura with a target
    "Grizzly Bears": sm.SKIPPED_KIND,   # nothing bound to drive
}


@pytest.mark.smoke
@pytest.mark.parametrize("name,expected", sorted(_REAL_CARDS.items()))
def test_real_card_by_kind(name, expected):
    from mtg_analyzer.services.card_database import DEFAULT_DB_PATH, CardDatabase

    card = CardDatabase(DEFAULT_DB_PATH).get_card(name)
    if card is None:
        pytest.skip(f"{name} not in the local card cache")
    assert sm.smoke_card(card).outcome == expected
