"""MEC-203 (RULE 606.3): Oath of Teferi and The Chain Veil raise the once-per-turn loyalty limit."""

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.loyalty_activations import loyalty_activation_limit
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from tests.game.catalogue.cards.test_riveteer_rampage_deck import _card, _game, _end_step

TEXT = "[+1]: Draw a card.\n[-2]: Draw a card."


def _main(engine):
    engine.state.current_phase = "main1"
    engine.state.current_step = "main1"


def _walker(engine, name="Chandra", player="p1"):
    card = Card(id=name, name=name, type_line="Legendary Planeswalker — Chandra", loyalty=5, oracle_text=TEXT)
    obj = GameObject(card, owner_id=player, is_commander=False)
    bind_from_catalogue(obj)
    obj.summoning_sick = False
    engine.state.add_to_battlefield(obj)
    return obj


def _activate(engine, walker, index=0):
    p1 = engine.state.player_by_id("p1")
    assert engine.can_activate(p1, walker, walker.activated_abilities[index])
    engine.activate_ability(p1, walker, index)
    engine.resolve_until_stable()


def _can(engine, walker, index=0):
    return engine.can_activate(engine.state.player_by_id("p1"), walker, walker.activated_abilities[index])


def test_the_limit_is_one_without_either_card():
    engine = _game()
    _main(engine)
    pw = _walker(engine)
    _activate(engine, pw)
    assert pw.loyalty_activations_this_turn == 1 and pw.activated_loyalty_this_turn
    assert not _can(engine, pw, 1)


def test_oath_allows_two_activations_the_same_or_different_ability():
    engine = _game()
    _main(engine)
    _card(engine, "Oath of Teferi")
    pw = _walker(engine)
    _activate(engine, pw, 0)
    assert _can(engine, pw, 0) and _can(engine, pw, 1)
    _activate(engine, pw, 1)
    assert pw.loyalty_activations_this_turn == 2
    assert not _can(engine, pw, 0) and not _can(engine, pw, 1)


def test_oath_applies_to_a_planeswalker_that_arrives_later_and_only_to_its_controller():
    engine = _game()
    _main(engine)
    _card(engine, "Oath of Teferi")
    late = _walker(engine, "Late")
    _activate(engine, late)
    assert _can(engine, late)
    p1, p2 = engine.state.player_by_id("p1"), engine.state.player_by_id("p2")
    assert loyalty_activation_limit(engine.state, p1) == 2
    assert loyalty_activation_limit(engine.state, p2) == 1


def test_two_oaths_still_allow_only_two():
    # The legend rule would remove one of them in a state-based pass, so read the limit before any runs.
    engine = _game()
    _card(engine, "Oath of Teferi")
    _card(engine, "Oath of Teferi")
    assert loyalty_activation_limit(engine.state, engine.state.player_by_id("p1")) == 2  # the 2018-04-27 ruling


def test_the_limit_returns_to_one_when_oath_leaves():
    engine = _game()
    _main(engine)
    oath = _card(engine, "Oath of Teferi")
    pw = _walker(engine)
    _activate(engine, pw)
    engine.rules._move_to_graveyard(oath)
    assert not _can(engine, pw)


def _veil(engine):
    veil = _card(engine, "The Chain Veil")
    p1 = engine.state.player_by_id("p1")
    p1.mana_pool.add_many({"C": 4})
    return veil, p1


def test_chain_veil_gives_each_planeswalker_a_second_activation_including_later_ones():
    engine = _game()
    _main(engine)
    early = _walker(engine, "Early")
    _activate(engine, early)
    assert not _can(engine, early)
    veil, p1 = _veil(engine)
    engine.activate_ability(p1, veil, 0)
    engine.resolve_until_stable()
    assert p1.extra_loyalty_activations_this_turn == 1
    assert _can(engine, early)
    late = _walker(engine, "Late")  # RULE 606.3 ruling 2014-07-18: a rules change, so later arrivals count
    _activate(engine, late)
    _activate(engine, late)
    assert not _can(engine, late)
    _activate(engine, early)
    assert not _can(engine, early)


def test_chain_veil_resolved_twice_stacks_to_three():
    engine = _game()
    _main(engine)
    pw = _walker(engine)
    veil, p1 = _veil(engine)
    for _ in range(2):
        engine.activate_ability(p1, veil, 0)
        engine.resolve_until_stable()
        veil.tapped = False
        p1.mana_pool.add_many({"C": 4})
    for _ in range(3):
        _activate(engine, pw)
    assert not _can(engine, pw)


def test_chain_veil_and_oath_add_up_to_three():
    engine = _game()
    _main(engine)
    _card(engine, "Oath of Teferi")
    pw = _walker(engine)
    veil, p1 = _veil(engine)
    engine.activate_ability(p1, veil, 0)
    engine.resolve_until_stable()
    for _ in range(3):
        _activate(engine, pw)
    assert not _can(engine, pw)


def test_extra_allowance_expires_with_the_turn():
    engine = _game()
    _main(engine)
    pw = _walker(engine)
    veil, p1 = _veil(engine)
    engine.activate_ability(p1, veil, 0)
    engine.resolve_until_stable()
    engine.begin_turn()
    assert p1.extra_loyalty_activations_this_turn == 0
    assert pw.loyalty_activations_this_turn == 0


def test_chain_veil_end_step_costs_two_life_without_a_loyalty_activation():
    engine = _game()
    _card(engine, "The Chain Veil")
    life = engine.state.player_by_id("p1").life
    _end_step(engine)
    engine.resolve_until_stable()
    assert engine.state.player_by_id("p1").life == life - 2


def test_chain_veil_end_step_is_silent_after_a_loyalty_activation():
    engine = _game()
    _card(engine, "The Chain Veil")
    _main(engine)
    pw = _walker(engine)
    _activate(engine, pw)
    life = engine.state.player_by_id("p1").life
    _end_step(engine)
    engine.resolve_until_stable()
    assert engine.state.player_by_id("p1").life == life


def test_oath_grants_no_extra_land_play():
    from mtg_analyzer.game.continuous import extra_land_plays_for

    engine = _game()
    _card(engine, "Oath of Teferi")
    assert extra_land_plays_for(engine.state, engine.state.player_by_id("p1")) == 0
