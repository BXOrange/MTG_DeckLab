"""PAR-299: "If you control a Forest, rather than pay this spell's mana cost, you may have <an opponent | each other
player> gain N life." (Invigorate, Reverent Silence, Skyshroud Cutter) -- RULE 118.9 alternative cost whose payment is
another player's life gain (RULE 118.3).

Official rulings checked (understand-card ``rulings``): Invigorate (the total cost starts from the alternative cost, so
cost increases still apply; if an effect says the opponent can't gain life you can't pay, but a replaced gain such as
Sulfuric Vortex's can still be chosen), Reverent Silence and Skyshroud Cutter (none listed).
Which opponent gains the life is the caster's announced choice (BUG-106, `test_bug106_opponent_life_cost.py`)."""

from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, game, main_phase


def _board(spell_name, players=2, forest=True):
    engine = game(players=players)
    main_phase(engine)
    spell = card(engine, spell_name, zone=Zone.HAND)
    if forest:
        card(engine, "Forest")
    return engine, spell, engine.state.player_by_id("p1")


def test_invigorate_gives_an_opponent_three_life_instead_of_mana():
    engine, spell, p1 = _board("Invigorate")
    creature = card(engine, "Grizzly Bears")
    opp = engine.state.player_by_id("p2")
    assert engine.can_cast(p1, spell, alt_cost=True)
    engine.cast_spell(p1, spell, alt_cost=True, targets=[creature])
    engine.resolve_until_stable()
    assert opp.life == 23 and p1.life == 20 and p1.mana_pool.total() == 0
    assert (creature.power, creature.toughness) == (6, 6)


def test_without_a_forest_the_alternative_cost_is_unavailable():
    engine, spell, p1 = _board("Invigorate", forest=False)
    assert not engine.can_cast(p1, spell, alt_cost=True)


def test_reverent_silence_gives_each_other_player_six_life():
    engine, spell, p1 = _board("Reverent Silence", players=3)
    engine.cast_spell(p1, spell, alt_cost=True)
    engine.resolve_until_stable()
    assert [engine.state.player_by_id(i).life for i in ("p2", "p3")] == [26, 26] and p1.life == 20


def test_skyshroud_cutter_creature_cast_for_life():
    engine, spell, p1 = _board("Skyshroud Cutter")
    engine.cast_spell(p1, spell, alt_cost=True)
    engine.resolve_until_stable()
    assert spell.zone == Zone.BATTLEFIELD and engine.state.player_by_id("p2").life == 25


def test_a_player_who_cannot_gain_life_makes_the_cost_unpayable():
    engine, spell, p1 = _board("Invigorate")
    opp = engine.state.player_by_id("p2")
    engine.rules.prevent_life_gain_this_turn([opp])           # "can't gain life this turn"
    assert not engine.can_cast(p1, spell, alt_cost=True)
    p1.mana_pool.add_many({"G": 1, "C": 2})
    assert engine.can_cast(p1, spell)                          # the printed mana cost stays available


def test_one_unable_player_blocks_each_other_player():
    engine, spell, p1 = _board("Reverent Silence", players=3)
    engine.rules.prevent_life_gain_this_turn([engine.state.player_by_id("p3")])
    assert not engine.can_cast(p1, spell, alt_cost=True)
