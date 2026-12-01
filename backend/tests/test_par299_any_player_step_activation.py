"""PAR-299: "Any player may activate this ability but only during <window>" (RULE 602.2, 602.5b/d).

Armageddon Clock, Infinite Hourglass (any upkeep step), Well of Knowledge (their own draw step).  The activating
player pays the cost and controls the ability (RULE 602.2a: the player who activates it), the window is judged
against the activator ("their" = the activating player), and the ability is offered to non-controllers in
`legal_actions` so bots and the priority gate see it.

Official rulings checked (understand-card ``rulings``): Armageddon Clock (players can remove as many counters as
they can pay for each turn), Well of Knowledge (each player may use it as many times as they choose during their
own turn's draw step), Infinite Hourglass and Mana Cache (none listed).
Not built: Mana Cache -- a mana ability (RULE 605) usable by a non-controller needs the mana-payment planner to
reach other players' permanents."""

from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, game


def _step(engine, step_name, active_index):
    engine.state.active_player_index = active_index
    engine.state.current_step = step_name
    engine.state.current_phase = "beginning" if step_name in ("upkeep", "draw") else "main"


def _activate_actions(engine, player, source):
    return [a for a in engine.legal_actions(player) if a.get("type") == "activate_ability"
            and a.get("source_id", a.get("instance_id")) in (source.instance_id, None)]


def test_parse_carries_both_the_any_player_flag_and_the_window():
    from mtg_analyzer.parser.oracle.gate import parse_oracle
    from tests.support.deck_batch import CardDatabase, DB_PATH
    for name in ("Well of Knowledge", "Armageddon Clock", "Infinite Hourglass"):
        result = parse_oracle(CardDatabase(DB_PATH).get_card(name))
        assert result.coverage == "MODELED", name
        act = next(s for s in result.specs if s.ability_kind == "activated")
        assert act.cost["any_player_may_activate"] is True


def test_well_of_knowledge_opponent_draws_in_their_own_draw_step_only():
    engine = game()
    well = card(engine, "Well of Knowledge", player="p1")
    p1, p2 = engine.state.player_by_id("p1"), engine.state.player_by_id("p2")
    p2.mana_pool.add_many({"C": 2})
    _step(engine, "draw", 0)                                  # p1's draw step: p2 may not (their window is theirs)
    assert not engine.can_activate(p2, well, well.activated_abilities[0])
    _step(engine, "upkeep", 1)                                # right player, wrong step
    assert not engine.can_activate(p2, well, well.activated_abilities[0])
    _step(engine, "draw", 1)
    assert engine.can_activate(p2, well, well.activated_abilities[0])
    assert _activate_actions(engine, p2, well)                # offered to the non-controller
    hand, p1_hand, life = len(p2.hand), len(p1.hand), p1.life
    engine.activate_ability(p2, well, 0)
    engine.resolve_until_stable()
    assert len(p2.hand) == hand + 1 and len(p1.hand) == p1_hand   # the activator draws, the controller does not
    assert p2.mana_pool.total() == 0                              # the activator paid the {2}
    assert not engine.can_activate(p2, well, well.activated_abilities[0])  # no mana left; and p1 not offered below
    p1.mana_pool.add_many({"C": 2})
    assert engine.can_activate(p1, well, well.activated_abilities[0]) is False   # p1 in p2's draw step


def test_well_of_knowledge_controller_draws_in_their_own_draw_step():
    engine = game()
    well = card(engine, "Well of Knowledge", player="p1")
    p1 = engine.state.player_by_id("p1")
    p1.mana_pool.add_many({"C": 4})
    _step(engine, "draw", 0)
    before = len(p1.hand)
    engine.activate_ability(p1, well, 0)
    engine.activate_ability(p1, well, 0)                          # "as many times as they choose"
    engine.resolve_until_stable()
    assert len(p1.hand) == before + 2


def test_armageddon_clock_any_upkeep_by_any_player_removes_a_counter():
    engine = game()
    clock = card(engine, "Armageddon Clock", player="p1")
    p2 = engine.state.player_by_id("p2")
    clock.counters["doom"] = 3
    p2.mana_pool.add_many({"C": 8})
    ability = clock.activated_abilities[0]
    _step(engine, "draw", 0)
    assert not engine.can_activate(p2, clock, ability)
    for active in (0, 1):                                          # any player's upkeep
        _step(engine, "upkeep", active)
        assert engine.can_activate(p2, clock, ability)
    engine.activate_ability(p2, clock, 0)
    engine.resolve_until_stable()
    assert clock.counters["doom"] == 2 and p2.mana_pool.total() == 4


def test_infinite_hourglass_opponent_removes_a_time_counter_in_upkeep():
    engine = game()
    glass = card(engine, "Infinite Hourglass", player="p1")
    p2 = engine.state.player_by_id("p2")
    glass.counters["time"] = 2
    p2.mana_pool.add_many({"C": 3})
    _step(engine, "main1", 0)
    assert not engine.can_activate(p2, glass, glass.activated_abilities[0])
    _step(engine, "upkeep", 0)
    engine.activate_ability(p2, glass, 0)
    engine.resolve_until_stable()
    assert glass.counters["time"] == 1 and p2.mana_pool.total() == 0
