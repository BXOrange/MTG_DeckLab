"""Toph, Hardheaded Teacher: cast trigger earthbends 1; a Lesson spell adds a second +1/+1 counter."""
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import answer, card, cast, filler, game


def board():
    engine = game()
    card(engine, "Toph, Hardheaded Teacher")
    land = card(engine, "Forest")
    return engine, land


def counters(land):
    return land.counters.get("+1/+1", 0)


def test_any_spell_earthbends_one():
    engine, land = board()
    spell = filler(engine, "Plain Sorcery", type_line="Sorcery", zone=Zone.HAND)
    cast(engine, spell)
    answer(engine)
    assert land.is_creature and counters(land) == 1


def test_lesson_spell_adds_an_additional_counter():
    engine, land = board()
    lesson = filler(engine, "A Lesson", type_line="Sorcery — Lesson", zone=Zone.HAND)
    cast(engine, lesson)
    answer(engine)
    assert land.is_creature and counters(land) == 2
