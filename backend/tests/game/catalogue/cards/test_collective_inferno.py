"""Collective Inferno: sources you control of the chosen creature type deal double damage."""
from tests.support.deck_batch import answer, card, filler, game


def board(chosen="Goblin"):
    engine = game()
    inferno = card(engine, "Collective Inferno")
    inferno.chosen_type = chosen
    return engine, inferno


def hit(engine, source, amount=2):
    victim = engine.state.players[1]
    before = victim.life
    engine.rules.deal_damage(victim, amount, source=source)
    return before - victim.life


def test_doubles_damage_from_my_source_of_the_chosen_type():
    engine, _ = board()
    goblin = filler(engine, "Goblin Guy", type_line="Creature — Goblin", power=2, toughness=2)
    assert hit(engine, goblin) == 4


def test_other_types_and_opponents_sources_are_not_doubled():
    engine, _ = board()
    elf = filler(engine, "Elf Guy", type_line="Creature — Elf", power=2, toughness=2)
    theirs = filler(engine, "Their Goblin", type_line="Creature — Goblin", power=2, toughness=2, player="p2")
    assert hit(engine, elf) == 2
    assert hit(engine, theirs) == 2


def test_no_chosen_type_doubles_nothing():
    engine, inferno = board(chosen=None)
    goblin = filler(engine, "Goblin Guy", type_line="Creature — Goblin", power=2, toughness=2)
    assert hit(engine, goblin) == 2


def test_two_inferno_copies_quadruple():
    engine, _ = board()
    other = card(engine, "Collective Inferno")
    other.chosen_type = "Goblin"
    goblin = filler(engine, "Goblin Guy", type_line="Creature — Goblin", power=2, toughness=2)
    victim = engine.state.players[1]
    before = victim.life
    engine.rules.deal_damage(victim, 2, source=goblin)
    answer(engine)  # RULE 616.1: the affected player orders the two doublings
    assert before - victim.life == 8
