"""Settle the Wreckage: exile the targeted player's attackers, they may fetch that many tapped basics."""
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import answer, card, cast, filler, game, attack, main_phase


def _setup(attackers=2, basics=5):
    engine = game(library=0)
    p2 = engine.state.player_by_id("p2")
    for i in range(basics):
        filler(engine, f"Forest{i}", "Basic Land — Forest", player="p2", zone=Zone.LIBRARY)
    for i in range(attackers):
        filler(engine, f"Attacker{i}", "Creature", power=2, toughness=2, player="p2")
    return engine, p2


def _declare(engine, names):
    state = engine.state
    state.current_phase, state.current_step = "combat", "declare_attackers"
    for obj in state.battlefield:
        if obj.name in names:
            obj.attacking = True
    return None


def test_exiles_only_attackers_of_target_player_and_fetches_that_many():
    engine, p2 = _setup(attackers=3, basics=5)
    safe = filler(engine, "Home", "Creature", power=1, toughness=1, player="p2")
    mine = filler(engine, "Mine", "Creature", power=1, toughness=1, player="p1")
    _declare(engine, {"Attacker0", "Attacker1", "Attacker2"})
    spell = card(engine, "Settle the Wreckage", zone=Zone.HAND)
    cast(engine, spell, targets=[p2])
    answer(engine, limit=20)
    assert safe.zone == Zone.BATTLEFIELD and mine.zone == Zone.BATTLEFIELD
    assert sum(1 for o in engine.state.battlefield if o.name.startswith("Attacker")) == 0
    forests = [o for o in engine.state.battlefield if o.name.startswith("Forest")]
    assert len(forests) == 3 and all(o.tapped and o.controller_id == "p2" for o in forests)


def test_fewer_basics_than_attackers_and_other_players_attackers_stay():
    engine, p2 = _setup(attackers=2, basics=1)
    other = filler(engine, "OtherAttacker", "Creature", power=1, toughness=1, player="p1")
    _declare(engine, {"Attacker0", "Attacker1", "OtherAttacker"})
    spell = card(engine, "Settle the Wreckage", zone=Zone.HAND)
    cast(engine, spell, targets=[p2])
    answer(engine, limit=20)
    assert other.zone == Zone.BATTLEFIELD
    assert [o.name for o in engine.state.battlefield if o.name.startswith("Forest")] == ["Forest0"]
