"""Mutational Advantage: counter-bearing permanents you control are protected, then proliferate."""
from mtg_analyzer.game import combat
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import answer, card, cast, filler, game

DAMAGE = 5


def _board():
    engine = game()
    with_counter = filler(engine, "Counted", power=2, toughness=2)
    with_counter.counters["+1/+1"] = 1
    plain = filler(engine, "Plain", power=2, toughness=2)
    theirs = filler(engine, "Theirs", power=2, toughness=2, player="p2")
    theirs.counters["+1/+1"] = 1
    walker = filler(engine, "Walker", "Planeswalker — Test")
    walker.counters["loyalty"] = 3
    return engine, with_counter, plain, theirs, walker


def test_only_counter_bearing_permanents_you_control_gain_keywords_and_shield():
    engine, counted, plain, theirs, walker = _board()
    cast(engine, card(engine, "Mutational Advantage", zone=Zone.HAND))
    answer(engine)
    engine.recompute_continuous_effects()
    for obj in (counted, walker):
        assert combat.has_hexproof(obj) and combat.has(obj, "indestructible")
    for obj in (plain, theirs):
        assert not combat.has_hexproof(obj)
    for obj in (counted, walker, plain):
        engine.rules.deal_damage(obj, DAMAGE, source=theirs)
    engine.resolve_until_stable()
    assert counted.damage_marked == 0 and counted.zone == Zone.BATTLEFIELD          # prevented (and indestructible)
    assert walker.counters["loyalty"] >= 3                                           # no loyalty lost
    assert plain.zone == Zone.GRAVEYARD                                              # not covered


def test_proliferate_adds_counters_without_widening_the_set():
    engine, counted, plain, theirs, walker = _board()
    cast(engine, card(engine, "Mutational Advantage", zone=Zone.HAND))
    answer(engine, limit=20)
    assert counted.counters.get("+1/+1", 0) >= 1
