"""Sin, Spira's Punishment (hand-authored)."""

from mtg_analyzer.game.card_registry import specs_for
from mtg_analyzer.models.game.game_object import Zone
from tests.game.catalogue.cards.test_riveteer_rampage_deck import _card, _game

NAME = "Sin, Spira's Punishment"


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
    # The authored loop copies a random permanent card from the graveyard as a tapped token (engine behaviour pinned in
    # tests/test_par30_sin_random_gy_exile_copy_loop.py; here: the authored spec drives it).
    from mtg_analyzer.game.binding.core import build_effects
    from tests.test_par30_sin_random_gy_exile_copy_loop import _engine_with_sin

    eng, sin, p1 = _engine_with_sin([("cr", "Bear", "Creature — Bear")])
    sin.card.name = NAME
    build_effects(specs_for(sin.card)[0].effects, sin)[0].apply(eng.rules.context, None)
    assert [o.name for o in eng.state.battlefield if getattr(o, "is_token", False)] == ["Bear"]
    assert [o.name for o in p1.exile] == ["Bear"]
