"""The Council of Four: a player's second draw / second spell during their own turn pays off the controller."""
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, cast, filler, game


def board():
    engine = game(library=20)
    card(engine, "The Council of Four")
    return engine


def knights(engine):
    return [o for o in engine.state.battlefield if o.name == "Knight"]


def test_second_draw_on_own_turn_draws_a_card_for_controller():
    engine = board()
    me = engine.state.players[0]
    engine.rules.draw(me, 1)
    before = len(me.hand)
    engine.rules.draw(me, 1)
    engine.resolve_until_stable()
    assert len(me.hand) == before + 2  # the second draw plus the Council's card


def test_opponents_second_draw_on_my_turn_does_not_trigger():
    engine = board()
    opp = engine.state.players[1]
    engine.rules.draw(opp, 2)
    engine.resolve_until_stable()
    assert len(engine.state.players[0].hand) == 0


def test_second_spell_on_own_turn_makes_a_knight():
    engine = board()
    for i in range(2):
        cast(engine, filler(engine, f"Spell {i}", type_line="Sorcery", zone=Zone.HAND))
    assert len(knights(engine)) == 1


def test_first_spell_makes_no_knight():
    engine = board()
    cast(engine, filler(engine, "Spell", type_line="Sorcery", zone=Zone.HAND))
    assert not knights(engine)
