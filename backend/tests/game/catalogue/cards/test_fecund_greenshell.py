"""Fecund Greenshell: creatures with toughness > power entering look at the top card (land or hand)."""
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import answer, card, filler, game, enter


def board():
    engine = game(library=10)
    shell = card(engine, "Fecund Greenshell")
    return engine, shell


def test_entering_wall_puts_nonland_top_card_into_hand():
    engine, _ = board()
    me = engine.state.players[0]
    top = filler(engine, "Top Spell", type_line="Sorcery", zone=Zone.LIBRARY)
    me.library.remove(top); me.library.append(top)
    wall = filler(engine, "Wall", power=0, toughness=4)
    enter(engine, wall)
    answer(engine)
    assert top.zone == Zone.HAND


def test_land_top_card_may_enter_tapped():
    engine, _ = board()
    me = engine.state.players[0]
    top = filler(engine, "Top Land", type_line="Land", zone=Zone.LIBRARY)
    me.library.remove(top); me.library.append(top)
    wall = filler(engine, "Wall", power=0, toughness=4)
    enter(engine, wall)
    answer(engine, pick=lambda c: next((str(o["id"]) for o in c["options"] if "decline" not in str(o["id"]).lower()), None))
    assert top.zone == Zone.BATTLEFIELD and top.tapped


def test_declined_land_stays_on_top():
    engine, _ = board()
    me = engine.state.players[0]
    top = filler(engine, "Top Land", type_line="Land", zone=Zone.LIBRARY)
    me.library.remove(top); me.library.append(top)
    wall = filler(engine, "Wall", power=0, toughness=4)
    enter(engine, wall)
    answer(engine, pick=lambda c: next((str(o["id"]) for o in c["options"] if "decline" in str(o["id"]).lower()), "decline"))
    assert top.zone == Zone.LIBRARY and me.library[-1] is top


def test_creature_whose_power_is_not_below_toughness_does_not_trigger():
    engine, _ = board()
    me = engine.state.players[0]
    top = filler(engine, "Top Spell", type_line="Sorcery", zone=Zone.LIBRARY)
    me.library.remove(top); me.library.append(top)
    bear = filler(engine, "Bear", power=2, toughness=2)
    enter(engine, bear)
    assert engine.state.pending_choice is None and top.zone == Zone.LIBRARY


def test_opponents_creature_does_not_trigger():
    engine, _ = board()
    me = engine.state.players[0]
    top = filler(engine, "Top Spell", type_line="Sorcery", zone=Zone.LIBRARY)
    me.library.remove(top); me.library.append(top)
    wall = filler(engine, "Their Wall", power=0, toughness=4, player="p2")
    enter(engine, wall)
    assert top.zone == Zone.LIBRARY
