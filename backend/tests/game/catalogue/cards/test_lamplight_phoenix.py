"""Lamplight Phoenix (hand-authored)."""

from mtg_analyzer.game.card_registry import specs_for
from mtg_analyzer.models.game.game_object import Zone
from tests.game.catalogue.cards.test_riveteer_rampage_deck import _card, _game

NAME = 'Lamplight Phoenix'


def test_registered_and_fresh_each_call():
    obj = _card(_game(), NAME, zone=Zone.HAND)
    first, second = specs_for(obj.card), specs_for(obj.card)
    assert first and first is not second and first[0] is not second[0]
    # Prefix compare: the engine auto-adds keyword abilities (Equip, Forecast, ...) after the hand-written ones.
    assert [s.ability_kind for s in first][:1] == ['triggered']


def test_binds_onto_the_object():
    obj = _card(_game(), NAME, zone=Zone.BATTLEFIELD)
    assert obj.triggered_abilities


def test_end_to_end():
    # Engine behaviour: tests/test_par91_collect_evidence_conditions.py::test_lamplight_phoenix_returns_only_after_evidence_is_collected
    obj = _card(_game(), NAME, zone=Zone.GRAVEYARD)
    effect = specs_for(obj.card)[0].effects[0]
    assert effect.type == "exile_self_collect_evidence_return" and effect.params == {"amount": 4, "tapped": True}
