"""BUG-106 -- RULE 601.2b / 118.9: "an opponent gains N life" as a cost (Invigorate's alternative cost, Roar of Jukai's
splice cost) names the opponent the *caster* chooses while announcing the cast, never the first one in turn order.

Real cards on a three-player (and four-player) engine: the pick is honoured, an illegal pick is refused before anything is
paid, one eligible opponent is never asked, an opponent who can't gain life (or is out of the game) is not offered, a bot
and the board answer the choice, two spliced Roars name two opponents, and an undone cast asks again.
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.bot_policies.smart import SmartBot
from mtg_analyzer.services.bots import Bot, GreedyBot
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import card, game, main_phase

CHOICE = "cast_life_gain_opponent"
INVIGORATE_GAIN, ROAR_GAIN = 3, 5


def _invigorate(players=3):
    engine = game(players=players)
    main_phase(engine)
    card(engine, "Forest")  # "If you control a Forest, ..."
    creature = card(engine, "Grizzly Bears")
    spell = card(engine, "Invigorate", zone=Zone.HAND)
    return engine, engine.state.player_by_id("p1"), spell, creature


def _arcane(players=3, roars=1):
    engine = game(players=players)
    main_phase(engine)
    host = card(engine, "Glacial Ray", zone=Zone.HAND)
    spliced = [card(engine, "Roar of Jukai", zone=Zone.HAND) for _ in range(roars)]
    p1 = engine.state.player_by_id("p1")
    p1.mana_pool.add_many({"R": 2})
    return engine, p1, host, spliced


def _lives(engine):
    return {p.id: p.life for p in engine.state.players}


def _nothing_paid(engine, spell, before):
    assert spell.zone == Zone.HAND and not engine.state.stack and _lives(engine) == before


def _ids(engine):
    return [o["id"] for o in engine.state.pending_choice["options"]]


def test_the_caster_names_the_opponent_for_invigorate():
    engine, p1, spell, creature = _invigorate()
    engine.cast_spell(p1, spell, alt_cost=True, targets=[creature], gain_life_opponent_ids=["p3"])
    assert _lives(engine) == {"p1": 20, "p2": 20, "p3": 23}
    assert spell.zone == Zone.STACK and p1.mana_pool.total() == 0


def test_the_first_opponent_is_not_assumed_when_the_caster_names_the_other():
    engine, p1, spell, creature = _invigorate()
    engine.cast_spell(p1, spell, alt_cost=True, targets=[creature], gain_life_opponent_ids=["p2"])
    assert _lives(engine) == {"p1": 20, "p2": 23, "p3": 20}


@pytest.mark.parametrize("picked", [["p1"], ["nobody"], [], ["p2", "p3"], [None], "p2"])
def test_an_illegal_pick_is_refused_before_anything_is_paid(picked):
    engine, p1, spell, creature = _invigorate()
    before = _lives(engine)
    with pytest.raises(ValueError):
        engine.cast_spell(p1, spell, alt_cost=True, targets=[creature], gain_life_opponent_ids=picked)
    _nothing_paid(engine, spell, before)


def test_a_missing_pick_asks_the_caster_and_pays_nothing_until_answered():
    engine, p1, spell, creature = _invigorate()
    before = _lives(engine)
    engine.cast_spell(p1, spell, alt_cost=True, targets=[creature])
    assert engine.state.pending_choice["kind"] == CHOICE and _ids(engine) == ["p2", "p3"]
    assert engine.state.pending_choice["player_id"] == "p1"
    _nothing_paid(engine, spell, before)
    engine.resolve_pending_choice("p3")
    assert spell.zone == Zone.STACK and _lives(engine) == {"p1": 20, "p2": 20, "p3": 23}
    assert engine.state.pending_cast_payment is None


def test_an_answer_outside_the_offer_is_refused():
    engine, p1, spell, creature = _invigorate()
    engine.cast_spell(p1, spell, alt_cost=True, targets=[creature])
    with pytest.raises(ValueError):
        engine.resolve_pending_choice("p1")
    assert spell.zone == Zone.HAND


def test_a_single_eligible_opponent_asks_nothing():
    engine, p1, spell, creature = _invigorate(players=2)
    engine.cast_spell(p1, spell, alt_cost=True, targets=[creature])
    assert engine.state.pending_choice is None
    assert _lives(engine) == {"p1": 20, "p2": 23}


def test_an_opponent_who_cannot_gain_life_is_neither_offered_nor_acceptable():
    engine, p1, spell, creature = _invigorate()
    engine.rules.prevent_life_gain_this_turn([engine.state.player_by_id("p2")])
    before = _lives(engine)
    with pytest.raises(ValueError):
        engine.cast_spell(p1, spell, alt_cost=True, targets=[creature], gain_life_opponent_ids=["p2"])
    _nothing_paid(engine, spell, before)
    engine.cast_spell(p1, spell, alt_cost=True, targets=[creature])  # p3 is the only one left: nothing to ask
    assert engine.state.pending_choice is None and _lives(engine)["p3"] == 23 and _lives(engine)["p2"] == 20


def test_an_opponent_who_has_left_the_game_is_not_offered():
    engine, p1, spell, creature = _invigorate(players=4)
    engine.state.player_by_id("p4").has_lost = True
    engine.cast_spell(p1, spell, alt_cost=True, targets=[creature])
    assert _ids(engine) == ["p2", "p3"]


def test_when_no_opponent_can_gain_life_the_alternative_cost_is_unavailable():
    engine, p1, spell, creature = _invigorate()
    engine.rules.prevent_life_gain_this_turn([engine.state.player_by_id("p2"), engine.state.player_by_id("p3")])
    assert not engine.can_cast(p1, spell, alt_cost=True)


def test_roar_of_jukai_gives_the_named_opponent_five_life():
    engine, p1, host, (roar,) = _arcane()
    engine.cast_spell(p1, host, targets=[engine.state.player_by_id("p2")], splice_ids=[roar.instance_id],
                      gain_life_opponent_ids=["p3"])
    assert _lives(engine) == {"p1": 20, "p2": 20, "p3": 25}
    assert roar.zone == Zone.HAND  # RULE 702.47: the spliced card stays in hand


def test_roar_of_jukai_refuses_an_illegal_pick_without_paying():
    engine, p1, host, (roar,) = _arcane()
    before = _lives(engine)
    for picked in (["p1"], ["p2", "p3"], []):
        with pytest.raises(ValueError):
            engine.cast_spell(p1, host, targets=[engine.state.player_by_id("p2")], splice_ids=[roar.instance_id],
                              gain_life_opponent_ids=picked)
    _nothing_paid(engine, host, before)
    assert p1.mana_pool.total() == 2


def test_roar_of_jukai_asks_when_the_caster_did_not_say():
    engine, p1, host, (roar,) = _arcane()
    engine.cast_spell(p1, host, targets=[engine.state.player_by_id("p2")], splice_ids=[roar.instance_id])
    assert engine.state.pending_choice["kind"] == CHOICE and _ids(engine) == ["p2", "p3"]
    assert host.zone == Zone.HAND and _lives(engine) == {"p1": 20, "p2": 20, "p3": 20}
    engine.resolve_pending_choice("p2")
    assert host.zone == Zone.STACK and _lives(engine)["p2"] == 25 and _lives(engine)["p3"] == 20


def test_two_spliced_roars_may_name_two_different_opponents():
    engine, p1, host, roars = _arcane(roars=2)
    engine.cast_spell(p1, host, targets=[engine.state.player_by_id("p2")],
                      splice_ids=[r.instance_id for r in roars], gain_life_opponent_ids=["p2", "p3"])
    assert _lives(engine) == {"p1": 20, "p2": 25, "p3": 25}


def test_two_spliced_roars_ask_once_per_cost():
    engine, p1, host, roars = _arcane(roars=2)
    engine.cast_spell(p1, host, targets=[engine.state.player_by_id("p2")], splice_ids=[r.instance_id for r in roars])
    engine.resolve_pending_choice("p3")
    assert engine.state.pending_choice["kind"] == CHOICE and host.zone == Zone.HAND
    engine.resolve_pending_choice("p3")
    assert host.zone == Zone.STACK and _lives(engine) == {"p1": 20, "p2": 20, "p3": 30}


def test_two_spliced_roars_with_the_wrong_number_of_picks_are_refused():
    engine, p1, host, roars = _arcane(roars=2)
    before = _lives(engine)
    with pytest.raises(ValueError):
        engine.cast_spell(p1, host, targets=[engine.state.player_by_id("p2")],
                          splice_ids=[r.instance_id for r in roars], gain_life_opponent_ids=["p2"])
    _nothing_paid(engine, host, before)


def test_a_pick_for_a_cast_that_owes_no_such_cost_is_refused():
    engine = game(players=3)
    main_phase(engine)
    bolt = card(engine, "Lightning Bolt", zone=Zone.HAND)
    p1 = engine.state.player_by_id("p1")
    p1.mana_pool.add_many({"R": 1})
    with pytest.raises(ValueError):
        engine.cast_spell(p1, bolt, targets=[engine.state.player_by_id("p2")], gain_life_opponent_ids=["p2"])
    assert bolt.zone == Zone.HAND


def test_an_effect_driven_free_cast_still_owes_the_splice_cost_and_asks():
    engine, p1, host, (roar,) = _arcane()
    p1.mana_pool.empty()  # a free cast: no mana to pay with, the splice cost is still owed (RULE 118.9)
    engine.rules.exile(host)
    engine.rules._request_resolution_play(p1, [host], only_spells=True, free=True)
    engine.play_resolution_card(p1, host, targets=[engine.state.player_by_id("p2")], splice_ids=[roar.instance_id])
    assert engine.state.pending_choice["kind"] == CHOICE
    engine.resolve_pending_choice("p3")
    assert host.zone == Zone.STACK and _lives(engine) == {"p1": 20, "p2": 20, "p3": 25}
    assert engine.state.pending_choice is None


def _session(players=3):
    engine, p1, spell, creature = _invigorate(players)
    return GameSession(engine, require_setup=False), engine, p1, spell, creature


def _alt_cast_offer(session):
    return next(a for a in session.legal_actions("p1") if a["type"] == "cast_spell" and a.get("alt_cost"))


def test_the_session_dispatches_an_explicit_pick_and_a_choice_answer():
    session, engine, p1, spell, creature = _session()
    offer = {**_alt_cast_offer(session), "targets": [creature.instance_id]}
    session.apply_action({**offer, "gain_life_opponent_ids": ["p3"]}, "p1")
    assert _lives(engine)["p3"] == 23

    session2, engine2, p1b, spell2, creature2 = _session()
    offer2 = {**_alt_cast_offer(session2), "targets": [creature2.instance_id]}
    session2.apply_action(offer2, "p1")
    answers = [a for a in session2.legal_actions("p1") if a["type"] == "choose"]
    assert sorted(a["option_id"] for a in answers) == ["p2", "p3"]
    session2.apply_action(next(a for a in answers if a["option_id"] == "p2"), "p1")
    assert _lives(engine2)["p2"] == 23 and spell2.zone == Zone.STACK


def test_undoing_the_cast_restores_the_question():
    session, engine, p1, spell, creature = _session()
    offer = {**_alt_cast_offer(session), "targets": [creature.instance_id]}
    session.apply_action(offer, "p1")
    assert session.engine.state.pending_choice["kind"] == CHOICE
    session.apply_action({"type": "choose", "option_id": "p3"}, "p1")
    assert _lives(session.engine)["p3"] == 23

    session.rewind(1)  # back onto the open question
    state = session.engine.state
    assert state.pending_choice["kind"] == CHOICE and state.pending_cast_payment is not None
    assert _lives(session.engine) == {"p1": 20, "p2": 20, "p3": 20}
    session.apply_action({"type": "choose", "option_id": "p2"}, "p1")
    assert _lives(session.engine) == {"p1": 20, "p2": 23, "p3": 20}

    session.rewind(2)  # before the cast: the spell is back in hand, nobody gained anything
    state = session.engine.state
    assert state.pending_choice is None and state.pending_cast_payment is None
    hand_spell = next(o for o in state.player_by_id("p1").hand if o.card.name == "Invigorate")
    assert hand_spell.zone == Zone.HAND and _lives(session.engine) == {"p1": 20, "p2": 20, "p3": 20}


def test_a_cloned_state_keeps_the_open_question():
    engine, p1, spell, creature = _invigorate()
    engine.cast_spell(p1, spell, alt_cost=True, targets=[creature])
    clone = engine.state.clone()
    assert clone.pending_choice["kind"] == CHOICE and clone.pending_cast_payment["amounts"] == [INVIGORATE_GAIN]
    assert [o["id"] for o in clone.pending_choice["options"]] == ["p2", "p3"]


@pytest.mark.parametrize("bot_class", [Bot, GreedyBot, SmartBot])
def test_bots_answer_the_question(bot_class):
    session, engine, p1, spell, creature = _session()
    engine.state.player_by_id("p3").life = 30
    offer = {**_alt_cast_offer(session), "targets": [creature.instance_id]}
    session.apply_action(offer, "p1")
    answer = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
    session.apply_action(answer, "p1")
    assert engine.state.pending_choice is None and spell.zone == Zone.STACK
    assert sum(p.life for p in engine.state.players) == 20 + 20 + 30 + INVIGORATE_GAIN
