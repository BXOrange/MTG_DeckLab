"""Chthonian Nightmare: pay X energy, sacrifice a creature, bounce itself; reanimate an exact-MV-X creature."""
import pytest
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, filler, game, main_phase


def board(target_mv=2):
    engine = game()
    nightmare = card(engine, "Chthonian Nightmare")
    engine.resolve_until_stable()
    fodder = filler(engine, "Fodder", power=1, toughness=1)
    target = filler(engine, "Reanimation target", mv=target_mv, power=2, toughness=2, zone=Zone.GRAVEYARD)
    player = engine.state.players[0]
    player.counters["energy"] = 3
    main_phase(engine)
    return engine, nightmare, fodder, target


def activate(engine, nightmare, target, x, **kw):
    engine.activate_ability(engine.state.players[0], nightmare, 0, x=x, targets=[target], **kw)


def test_pays_energy_sacrifices_bounces_and_returns_exact_mv():
    engine, nightmare, fodder, target = board(2)
    activate(engine, nightmare, target, 2)
    assert nightmare.zone == Zone.HAND and fodder.zone == Zone.GRAVEYARD
    assert engine.state.players[0].counters["energy"] == 1
    engine.resolve_until_stable()
    assert target.zone == Zone.BATTLEFIELD


def test_mana_value_must_equal_x_exactly():
    engine, nightmare, fodder, target = board(2)
    with pytest.raises(ValueError):
        activate(engine, nightmare, target, 1)
    assert nightmare.zone == Zone.BATTLEFIELD and fodder.zone == Zone.BATTLEFIELD
    assert engine.state.players[0].counters["energy"] == 3


def test_cannot_pay_more_energy_than_owned():
    engine, nightmare, fodder, target = board(5)
    with pytest.raises(ValueError):
        activate(engine, nightmare, target, 5)
    assert nightmare.zone == Zone.BATTLEFIELD


def test_sorcery_speed_only():
    engine, nightmare, fodder, target = board(2)
    engine.state.current_phase = "combat"
    engine.state.current_step = "declare_attackers"
    with pytest.raises(ValueError):
        activate(engine, nightmare, target, 2)
    assert nightmare.zone == Zone.BATTLEFIELD
