"""BUG-108 -- picks the engine made for a player although the rules (RULE 608.2d, 601.2b, 701.x) leave them to a player.

Real cards on a real engine, one section per fixed family: the pick is honoured, an illegal pick is refused and the
question stays open, a single option asks nothing, the right player is asked, undo and clone keep the question, and the
bots answer it from their own view.
"""
from __future__ import annotations

import pytest

from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.bot_policies.smart import SmartBot
from mtg_analyzer.services.bots import Bot, GreedyBot
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import (
    RICH, activate, answer, card, cast, filler, game, main_phase, put_on_battlefield, stack_library,
)


def _kind(engine):
    return engine.state.pending_choice and engine.state.pending_choice["kind"]


def _option_ids(engine):
    return [str(o["id"]) for o in engine.state.pending_choice["options"]]


def _body(engine, name, player, power=2):
    return filler(engine, name, "Creature", player, power=power, toughness=power)


# --- High Perfect Morcant: "each opponent blights 1" ---------------------------------------------------------------

def _morcant_board(players=3):
    engine = game(players=players)
    bodies = {pid: [_body(engine, f"{pid}-small", pid, 2), _body(engine, f"{pid}-big", pid, 3)]
              for pid in [f"p{i}" for i in range(2, players + 1)]}
    return engine, bodies


def _counters(obj):
    return obj.counters.get("-1/-1", 0)


def test_morcant_each_opponent_names_their_own_creature_in_turn_order():
    engine, bodies = _morcant_board()
    put_on_battlefield(engine, "High Perfect Morcant")
    assert _kind(engine) == "blight" and engine.state.pending_choice["player_id"] == "p2"
    engine.resolve_pending_choice(str(bodies["p2"][1].instance_id))
    assert engine.state.pending_choice["player_id"] == "p3"  # the next opponent waits for the first answer
    engine.resolve_pending_choice(str(bodies["p3"][1].instance_id))
    engine.resolve_until_stable()
    assert engine.state.pending_choice is None
    assert [_counters(o) for o in bodies["p2"] + bodies["p3"]] == [0, 1, 0, 1]


def test_morcant_an_unlisted_pick_is_refused_and_the_question_stays_open():
    engine, bodies = _morcant_board()
    put_on_battlefield(engine, "High Perfect Morcant")
    for bad in (str(bodies["p3"][0].instance_id), None, "decline"):
        with pytest.raises(ValueError):
            engine.resolve_pending_choice(bad)
        assert _kind(engine) == "blight" and engine.state.pending_choice["player_id"] == "p2"
    assert all(_counters(o) == 0 for o in bodies["p2"] + bodies["p3"])


def test_morcant_an_opponent_with_one_creature_is_not_asked_and_one_without_is_skipped():
    engine, bodies = _morcant_board()
    engine.state.find_object(bodies["p2"][1].instance_id).zone = Zone.GRAVEYARD
    engine.state.battlefield[:] = [o for o in engine.state.battlefield if o is not bodies["p2"][1]]
    for o in bodies["p3"]:
        engine.state.battlefield.remove(o)
    put_on_battlefield(engine, "High Perfect Morcant")
    assert engine.state.pending_choice is None
    assert _counters(bodies["p2"][0]) == 1  # their only creature, taken without a question


def _session_at_the_first_question():
    engine, bodies = _morcant_board()
    put_on_battlefield(engine, "High Perfect Morcant")
    session = GameSession(engine, require_setup=False)
    assert session.engine.state.pending_choice["kind"] == "blight"
    return session, bodies


def test_morcant_the_board_answers_for_the_asked_opponent_only():
    session, bodies = _session_at_the_first_question()
    assert not [a for a in session.legal_actions("p1") if a["type"] == "choose"]
    offered = [a for a in session.legal_actions("p2") if a["type"] == "choose"]
    assert len(offered) == 2
    session.apply_action(next(a for a in offered if a["option_id"] == str(bodies["p2"][0].instance_id)), "p2")
    assert session.engine.state.pending_choice["player_id"] == "p3"


def test_morcant_undo_keeps_the_pending_question():
    session, bodies = _session_at_the_first_question()
    session.apply_action({"type": "choose", "option_id": str(bodies["p2"][0].instance_id)}, "p2")
    session.rewind(1)
    state = session.engine.state
    assert state.pending_choice["kind"] == "blight" and state.pending_choice["player_id"] == "p2"
    assert all(_counters(o) == 0 for o in state.battlefield if o.name.endswith(("small", "big")))


@pytest.mark.parametrize("bot_class", [Bot, GreedyBot, SmartBot])
def test_morcant_bots_answer_the_question(bot_class):
    session, _ = _session_at_the_first_question()
    reply = bot_class("p2").answer_choice(session.view("p2"), session.legal_actions("p2"))
    session.apply_action(reply, "p2")
    assert session.engine.state.pending_choice["player_id"] == "p3"


# --- Amass with several Armies (RULE 701.47 / 608.2d) -----------------------------------------------------------------

def _armies(engine, player="p1"):
    return (filler(engine, "Army One", "Creature — Zombie Army", player, power=1, toughness=1),
            filler(engine, "Army Two", "Creature — Zombie Army", player, power=2, toughness=2))


def _plus(obj):
    return obj.counters.get("+1/+1", 0)


def test_amass_with_two_armies_asks_which_one_and_the_rest_waits():
    engine = game()
    one, two = _armies(engine)
    cast(engine, card(engine, "Lazotep Plating", zone=Zone.HAND))  # "Amass Zombies 1. You and permanents you control gain hexproof"
    assert _kind(engine) == "choose_objects" and _option_ids(engine) == [str(one.instance_id), str(two.instance_id)]
    assert _plus(one) == _plus(two) == 0
    assert not any("hexproof" in str(o.granted_keywords).lower() for o in (one, two))  # the second clause waits
    engine.resolve_pending_choice(str(two.instance_id))
    engine.resolve_until_stable()
    assert (_plus(one), _plus(two)) == (0, 1)
    assert "hexproof" in str(two.granted_keywords).lower()


def test_amass_an_unlisted_pick_is_refused_and_the_question_stays_open():
    engine = game()
    one, two = _armies(engine)
    stranger = _body(engine, "Elsewhere", "p2")
    cast(engine, card(engine, "Lazotep Plating", zone=Zone.HAND))
    for bad in (str(stranger.instance_id), None):
        with pytest.raises(ValueError):
            engine.resolve_pending_choice(bad)
        assert _kind(engine) == "choose_objects"
    assert _plus(one) == _plus(two) == 0


def test_amass_one_army_asks_nothing_and_an_opponents_army_is_not_offered():
    engine = game()
    mine = filler(engine, "Mine", "Creature — Zombie Army", "p1", power=1, toughness=1)
    filler(engine, "Theirs", "Creature — Zombie Army", "p2", power=1, toughness=1)
    cast(engine, card(engine, "Lazotep Plating", zone=Zone.HAND))
    assert engine.state.pending_choice is None and _plus(mine) == 1


def test_amass_with_no_army_still_makes_one():
    engine = game()
    cast(engine, card(engine, "Lazotep Plating", zone=Zone.HAND))
    (army,) = [o for o in engine.state.battlefield if o.is_token and "Army" in o.card.type_line]
    assert engine.state.pending_choice is None and _plus(army) == 1


def test_amass_the_amassed_army_is_the_one_the_payoff_reads():
    # Foray of Orcs: "Amass Orcs 2. When you do, ~ deals X damage ..., where X is the amassed Army's power."
    engine = game()
    one, two = _armies(engine)
    victim = filler(engine, "Victim", "Creature", "p2", power=1, toughness=9)
    cast(engine, card(engine, "Foray of Orcs", zone=Zone.HAND))
    assert _kind(engine) == "choose_objects"
    engine.resolve_pending_choice(str(two.instance_id))
    answer(engine, lambda c: str(victim.instance_id) if c["kind"] != "choose_objects" else None)
    engine.resolve_until_stable()
    assert _plus(two) == 2 and _plus(one) == 0
    assert victim.damage_marked == 4  # the amassed Army's power: 2 base + 2 counters


def test_amass_undo_and_clone_keep_the_pending_question():
    engine = game()
    one, two = _armies(engine)
    cast(engine, card(engine, "Lazotep Plating", zone=Zone.HAND))
    clone = engine.state.clone()
    assert clone.pending_choice["kind"] == "choose_objects"
    twin = GameEngine(clone)
    twin.resolve_pending_choice(str(one.instance_id))
    assert _plus(clone.find_object(one.instance_id)) == 1 and _plus(one) == 0


@pytest.mark.parametrize("bot_class", [Bot, GreedyBot, SmartBot])
def test_amass_bots_answer_the_question(bot_class):
    engine = game()
    _armies(engine)
    cast(engine, card(engine, "Lazotep Plating", zone=Zone.HAND))
    session = GameSession(engine, require_setup=False)
    reply = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
    session.apply_action(reply, "p1")
    assert session.engine.state.pending_choice is None


# --- "Search ... put it onto the battlefield, attach it to a creature you control" ---------------------------------

def _giant_board(extra=("A", "B")):
    engine = game()
    giant = card(engine, "Stonehewer Giant")
    bodies = [_body(engine, name, "p1", 2 + i) for i, name in enumerate(extra)]
    equipment = card(engine, "Bonesplitter", zone=Zone.LIBRARY)
    engine.state.player_by_id("p1").mana_pool.add_many({"W": 1, "C": 1})
    activate(engine, giant)
    engine.resolve_pending_choice(str(equipment.instance_id))
    return engine, giant, bodies, equipment


def test_stonehewer_giant_the_searcher_names_the_creature_it_is_attached_to():
    engine, giant, (a, b), equipment = _giant_board()
    assert _kind(engine) == "choose_objects" and engine.state.pending_choice["action"] == "attach_source"
    assert engine.state.pending_choice["player_id"] == "p1"
    assert set(_option_ids(engine)) == {str(o.instance_id) for o in (giant, a, b)}
    assert equipment.zone == Zone.BATTLEFIELD and equipment.attached_to is None
    engine.resolve_pending_choice(str(b.instance_id))
    assert equipment.attached_to == b.instance_id and engine.state.pending_choice is None


def test_stonehewer_giant_an_unlisted_pick_is_refused_and_the_question_stays_open():
    engine, giant, (a, b), equipment = _giant_board()
    stranger = _body(engine, "Elsewhere", "p2")
    for bad in (str(stranger.instance_id), None):
        with pytest.raises(ValueError):
            engine.resolve_pending_choice(bad)
        assert _kind(engine) == "choose_objects"
    assert equipment.attached_to is None


def test_stonehewer_giant_one_creature_is_not_asked_and_an_opponents_creature_is_not_offered():
    engine, giant, _, equipment = _giant_board(extra=())
    assert engine.state.pending_choice is None and equipment.attached_to == giant.instance_id
    engine, giant, bodies, equipment = _giant_board(extra=("A",))
    assert engine.state.pending_choice["action"] == "attach_source"
    engine, giant, (a, b), equipment = _giant_board()
    foe = _body(engine, "Foe", "p2")
    assert str(foe.instance_id) not in _option_ids(engine)


def test_quest_for_the_holy_relic_asks_the_same_question_and_stays_unattached_without_a_creature():
    engine = game()
    quest = card(engine, "Quest for the Holy Relic")
    quest.counters["quest"] = 5
    _body(engine, "A", "p1")
    _body(engine, "B", "p1")
    equipment = card(engine, "Bonesplitter", zone=Zone.LIBRARY)
    activate(engine, quest)
    engine.resolve_pending_choice(str(equipment.instance_id))
    assert _kind(engine) == "choose_objects" and len(_option_ids(engine)) == 2

    engine = game()
    quest = card(engine, "Quest for the Holy Relic")
    quest.counters["quest"] = 5
    equipment = card(engine, "Bonesplitter", zone=Zone.LIBRARY)
    activate(engine, quest)
    engine.resolve_pending_choice(str(equipment.instance_id))
    assert engine.state.pending_choice is None and equipment.zone == Zone.BATTLEFIELD and equipment.attached_to is None


def test_stonehewer_giant_undo_and_clone_keep_the_pending_question():
    engine, giant, (a, b), equipment = _giant_board()
    clone = engine.state.clone()
    assert clone.pending_choice["action"] == "attach_source"
    GameEngine(clone).resolve_pending_choice(str(a.instance_id))
    assert clone.find_object(equipment.instance_id).attached_to == a.instance_id and equipment.attached_to is None


@pytest.mark.parametrize("bot_class", [Bot, GreedyBot, SmartBot])
def test_stonehewer_giant_bots_answer_the_question(bot_class):
    engine, *_ = _giant_board()
    session = GameSession(engine, require_setup=False)
    reply = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
    session.apply_action(reply, "p1")
    assert session.engine.state.pending_choice is None


# --- "You may behold ..." (RULE 701.4a): Elven Passage, Sarkhan, Dragon Ascendant ------------------------------------

def _passage(hand_elf=True, board_elf=True):
    engine = game()
    passage = card(engine, "Elven Passage")
    board = filler(engine, "Board Elf", "Creature — Elf", "p1", power=1, toughness=1) if board_elf else None
    held = filler(engine, "SecretElf", "Creature — Elf", "p1", zone=Zone.HAND, power=1, toughness=1) if hand_elf else None
    forest = card(engine, "Forest", zone=Zone.LIBRARY)
    activate(engine, passage)
    engine.resolve_pending_choice(str(forest.instance_id))
    return engine, forest, board, held


def test_elven_passage_asks_whether_and_which_elf_and_the_land_waits_for_it():
    engine, forest, board, held = _passage()
    assert _kind(engine) == "choose_objects" and engine.state.pending_choice["action"] == "behold"
    assert engine.state.pending_choice["optional"] and engine.state.pending_choice["player_id"] == "p1"
    assert set(_option_ids(engine)) == {str(board.instance_id), str(held.instance_id), "decline"}
    assert forest.tapped
    engine.resolve_pending_choice(str(board.instance_id))
    assert not forest.tapped


def test_elven_passage_declining_the_may_leaves_the_land_tapped():
    engine, forest, board, held = _passage()
    engine.resolve_pending_choice("decline")
    assert forest.tapped and engine.state.pending_choice is None


def test_elven_passage_an_unlisted_pick_is_refused_and_the_question_stays_open():
    engine, forest, board, held = _passage()
    stranger = filler(engine, "Foe Elf", "Creature — Elf", "p2", power=1, toughness=1)
    with pytest.raises(ValueError):
        engine.resolve_pending_choice(str(stranger.instance_id))
    assert _kind(engine) == "choose_objects" and forest.tapped


def test_elven_passage_without_an_elf_asks_nothing():
    engine, forest, board, held = _passage(hand_elf=False, board_elf=False)
    assert engine.state.pending_choice is None and forest.tapped


def test_a_beheld_hand_card_is_shown_to_everyone_only_after_the_pick():
    import json
    engine, forest, board, held = _passage(board_elf=False)
    session = GameSession(engine, require_setup=False)
    assert "SecretElf" not in json.dumps(session.view("p2"), default=str)  # the question is p1's alone
    session.apply_action({"type": "choose", "option_id": str(held.instance_id)}, "p1")
    assert "SecretElf" in json.dumps(session.view("p2"), default=str)  # revealed (RULE 701.4a)


def test_elven_passage_undo_and_clone_keep_the_pending_question():
    engine, forest, board, held = _passage()
    clone = engine.state.clone()
    assert clone.pending_choice["action"] == "behold"
    GameEngine(clone).resolve_pending_choice(str(board.instance_id))
    assert clone.find_object(forest.instance_id).tapped is False and forest.tapped


@pytest.mark.parametrize("bot_class", [Bot, GreedyBot, SmartBot])
def test_elven_passage_bots_answer_the_question(bot_class):
    engine, forest, board, held = _passage()
    session = GameSession(engine, require_setup=False)
    reply = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
    session.apply_action(reply, "p1")
    assert session.engine.state.pending_choice is None


def test_sarkhan_the_treasure_waits_for_the_behold_and_a_decline_gives_none():
    for pick, treasures in (("dragon", 1), ("decline", 0)):
        engine = game()
        dragon = filler(engine, "Dragon", "Creature — Dragon", "p1", power=1, toughness=1)
        put_on_battlefield(engine, "Sarkhan, Dragon Ascendant")
        assert _kind(engine) == "choose_objects" and engine.state.pending_choice["action"] == "behold"
        assert not [o for o in engine.state.battlefield if o.name == "Treasure"]
        engine.resolve_pending_choice(str(dragon.instance_id) if pick == "dragon" else "decline")
        engine.resolve_until_stable()
        assert len([o for o in engine.state.battlefield if o.name == "Treasure"]) == treasures


# --- Volcanic Spite: "You may put a card from your hand on the bottom of your library. If you do, draw a card." -----

def _spite(player="p1", victim_owner="p2", hand=("Keep", "Bottom")):
    engine = game()
    victim = filler(engine, "Victim", "Creature", victim_owner, power=1, toughness=1)
    cards = [filler(engine, name, "Creature", player, zone=Zone.HAND, power=1, toughness=1) for name in hand]
    top = filler(engine, "TopCard", "Creature", player, zone=Zone.LIBRARY, power=1, toughness=1)
    stack_library(engine, player, top)
    cast(engine, card(engine, "Volcanic Spite", player, zone=Zone.HAND), targets=[victim])
    return engine, cards, top


def test_volcanic_spite_the_caster_names_the_card_and_draws_after_it_left():
    engine, (keep, bottom), top = _spite()
    assert _kind(engine) == "choose_objects" and engine.state.pending_choice["optional"]
    assert engine.state.pending_choice["player_id"] == "p1"
    assert top.zone == Zone.LIBRARY  # the draw waits for the answer
    engine.resolve_pending_choice(str(bottom.instance_id))
    engine.resolve_until_stable()
    p1 = engine.state.player_by_id("p1")
    assert bottom.zone == Zone.LIBRARY and p1.library[0] is bottom  # the bottom of the library
    assert top in p1.hand and keep in p1.hand


def test_volcanic_spite_declining_draws_nothing_and_an_unlisted_pick_is_refused():
    engine, (keep, bottom), top = _spite()
    stranger = filler(engine, "Elsewhere", "Creature", "p2", zone=Zone.HAND, power=1, toughness=1)
    with pytest.raises(ValueError):
        engine.resolve_pending_choice(str(stranger.instance_id))
    assert _kind(engine) == "choose_objects"
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    p1 = engine.state.player_by_id("p1")
    assert top.zone == Zone.LIBRARY and keep in p1.hand and bottom in p1.hand


def test_volcanic_spite_one_card_in_hand_is_still_a_may_and_an_empty_hand_asks_nothing():
    engine, (only,), top = _spite(hand=("Only",))
    assert _kind(engine) == "choose_objects" and _option_ids(engine) == [str(only.instance_id), "decline"]
    engine, _, top = _spite(hand=())
    assert engine.state.pending_choice is None and top.zone == Zone.LIBRARY


def test_volcanic_spite_on_the_opponents_turn_asks_the_caster_not_the_active_player():
    engine = game()
    engine.state.active_player_index = 1  # p2's turn: p1 casts the instant
    victim = filler(engine, "Victim", "Creature", "p2", power=1, toughness=1)
    filler(engine, "A", "Creature", "p1", zone=Zone.HAND, power=1, toughness=1)
    filler(engine, "B", "Creature", "p1", zone=Zone.HAND, power=1, toughness=1)
    cast(engine, card(engine, "Volcanic Spite", "p1", zone=Zone.HAND), targets=[victim])
    assert engine.state.pending_choice["player_id"] == "p1"


def test_volcanic_spite_undo_clone_and_bots():
    engine, (keep, bottom), top = _spite()
    clone = engine.state.clone()
    assert clone.pending_choice["action"] == "hand_to_library_bottom"
    for bot_class in (Bot, GreedyBot, SmartBot):
        engine, _, _ = _spite()
        session = GameSession(engine, require_setup=False)
        reply = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
        session.apply_action(reply, "p1")
        assert session.engine.state.pending_choice is None


# --- Highcliff Felidar: "for each opponent, choose a creature with the greatest power ... Destroy those creatures" ---

def _felidar_board():
    engine = game(players=3)
    two = [_body(engine, "A2", "p2", 3), _body(engine, "B2", "p2", 3), _body(engine, "C2", "p2", 1)]
    three = [_body(engine, "D3", "p3", 2), _body(engine, "E3", "p3", 2)]
    felidar = put_on_battlefield(engine, "Highcliff Felidar")
    return engine, two, three, felidar


def test_highcliff_felidar_the_controller_breaks_each_tie_and_everything_dies_together():
    engine, (a2, b2, c2), (d3, e3), felidar = _felidar_board()
    assert _kind(engine) == "choose_objects" and engine.state.pending_choice["player_id"] == "p1"
    assert set(_option_ids(engine)) == {str(a2.instance_id), str(b2.instance_id)}  # only the tied leaders
    engine.resolve_pending_choice(str(b2.instance_id))
    assert set(_option_ids(engine)) == {str(d3.instance_id), str(e3.instance_id)}
    engine.resolve_pending_choice(str(d3.instance_id))
    engine.resolve_until_stable()
    assert {o.name for o in engine.state.battlefield if o.is_creature} == {"A2", "C2", "E3", "Highcliff Felidar"}


def test_highcliff_felidar_an_unlisted_pick_is_refused_and_the_question_stays_open():
    engine, (a2, b2, c2), (d3, e3), felidar = _felidar_board()
    for bad in (str(c2.instance_id), str(d3.instance_id), None):
        with pytest.raises(ValueError):
            engine.resolve_pending_choice(bad)
        assert _kind(engine) == "choose_objects" and set(_option_ids(engine)) == {str(a2.instance_id), str(b2.instance_id)}


def test_highcliff_felidar_a_single_leader_asks_nothing():
    engine = game(players=3)
    top = _body(engine, "Top", "p2", 4)
    _body(engine, "Low", "p2", 1)
    lone = _body(engine, "Lone", "p3", 2)
    put_on_battlefield(engine, "Highcliff Felidar")
    assert engine.state.pending_choice is None
    assert top.zone == Zone.GRAVEYARD and lone.zone == Zone.GRAVEYARD


def test_highcliff_felidar_undo_clone_and_bots():
    engine, (a2, b2, c2), (d3, e3), felidar = _felidar_board()
    clone = engine.state.clone()
    assert clone.pending_choice["action"] == "destroy"
    GameEngine(clone).resolve_pending_choice(str(a2.instance_id))
    assert clone.pending_choice["kind"] == "choose_objects" and a2.zone == Zone.BATTLEFIELD
    for bot_class in (Bot, GreedyBot, SmartBot):
        engine, *_ = _felidar_board()
        session = GameSession(engine, require_setup=False)
        reply = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
        session.apply_action(reply, "p1")
        assert session.engine.state.pending_choice is None or session.engine.state.pending_choice["kind"] == "choose_objects"


# --- Draw replacements: Scion of Halaster (bins one of two) and Chains of Mephistopheles (discards instead) -----------

def _scion_board():
    engine = game()
    card(engine, "Scion of Halaster")
    commander = filler(engine, "Cmdr", "Legendary Creature", "p1", power=2, toughness=2)
    commander.is_commander = True
    engine.recompute_continuous_effects()
    cards = [filler(engine, n, "Creature", "p1", zone=Zone.LIBRARY, power=1, toughness=1) for n in ("Low", "Second", "Top")]
    stack_library(engine, "p1", *cards)
    return engine, cards


def test_scion_of_halaster_the_controller_bins_the_card_they_choose_and_draws_the_other():
    engine, (low, second, top) = _scion_board()
    p1 = engine.state.player_by_id("p1")
    engine.rules.draw(p1, 1)
    assert _kind(engine) == "choose_objects" and engine.state.pending_choice["player_id"] == "p1"
    assert set(_option_ids(engine)) == {str(second.instance_id), str(top.instance_id)}  # exactly the top two
    assert top.zone == Zone.LIBRARY  # nothing is drawn before the answer
    engine.resolve_pending_choice(str(top.instance_id))
    assert top.zone == Zone.GRAVEYARD and second in p1.hand and low.zone == Zone.LIBRARY  # the other one was drawn


def test_scion_of_halaster_an_unlisted_pick_is_refused_and_a_library_of_one_asks_nothing():
    engine, (low, second, top) = _scion_board()
    p1 = engine.state.player_by_id("p1")
    engine.rules.draw(p1, 1)
    for bad in (str(low.instance_id), None):
        with pytest.raises(ValueError):
            engine.resolve_pending_choice(bad)
        assert _kind(engine) == "choose_objects"

    engine, (low, second, top) = _scion_board()
    p1 = engine.state.player_by_id("p1")
    p1.library[:] = [top]
    engine.rules.draw(p1, 1)
    assert engine.state.pending_choice is None and top in p1.hand


def test_scion_of_halaster_the_cards_looked_at_stay_hidden_and_undo_keeps_the_question():
    import json
    engine, (low, second, top) = _scion_board()
    engine.rules.draw(engine.state.player_by_id("p1"), 1)
    session = GameSession(engine, require_setup=False)
    assert "Second" not in json.dumps(session.view("p2"), default=str)
    clone = engine.state.clone()
    assert clone.pending_choice["action"] == "library_to_graveyard"
    for bot_class in (Bot, GreedyBot, SmartBot):
        engine, _ = _scion_board()
        engine.rules.draw(engine.state.player_by_id("p1"), 1)
        session = GameSession(engine, require_setup=False)
        session.apply_action(bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1")), "p1")
        assert session.engine.state.pending_choice is None


def _chains_board(hand=3):
    engine = game()
    card(engine, "Chains of Mephistopheles", "p1")
    held = [filler(engine, f"H{i}", "Creature", "p2", zone=Zone.HAND, power=1, toughness=1) for i in range(hand)]
    top = filler(engine, "Top", "Creature", "p2", zone=Zone.LIBRARY, power=1, toughness=1)
    stack_library(engine, "p2", top)
    main_phase(engine)
    return engine, held, top


def test_chains_the_drawing_player_not_chains_controller_picks_the_discard_and_draws_after_it():
    engine, (h0, h1, h2), top = _chains_board()
    p2 = engine.state.player_by_id("p2")
    engine.rules.draw(p2, 1)
    assert _kind(engine) == "choose_objects" and engine.state.pending_choice["player_id"] == "p2"
    assert set(_option_ids(engine)) == {str(o.instance_id) for o in (h0, h1, h2)}
    assert top.zone == Zone.LIBRARY
    engine.resolve_pending_choice(str(h1.instance_id))
    assert h1.zone == Zone.GRAVEYARD and h0 in p2.hand and h2 in p2.hand


def test_chains_an_unlisted_pick_is_refused_and_a_hand_of_one_is_not_asked():
    engine, (h0, h1, h2), top = _chains_board()
    stranger = filler(engine, "Elsewhere", "Creature", "p1", zone=Zone.HAND, power=1, toughness=1)
    engine.rules.draw(engine.state.player_by_id("p2"), 1)
    for bad in (str(stranger.instance_id), None):
        with pytest.raises(ValueError):
            engine.resolve_pending_choice(bad)
        assert _kind(engine) == "choose_objects"

    engine, (only,), top = _chains_board(hand=1)
    engine.rules.draw(engine.state.player_by_id("p2"), 1)
    assert engine.state.pending_choice is None and only.zone == Zone.GRAVEYARD


def test_chains_undo_clone_and_bots():
    engine, held, top = _chains_board()
    engine.rules.draw(engine.state.player_by_id("p2"), 1)
    assert engine.state.clone().pending_choice["player_id"] == "p2"
    for bot_class in (Bot, GreedyBot, SmartBot):
        engine, held, top = _chains_board()
        engine.rules.draw(engine.state.player_by_id("p2"), 1)
        session = GameSession(engine, require_setup=False)
        session.apply_action(bot_class("p2").answer_choice(session.view("p2"), session.legal_actions("p2")), "p2")
        assert session.engine.state.pending_choice is None or session.engine.state.pending_choice["player_id"] == "p2"


# --- "Blight N" as a cost (RULE 701.68, 601.2b): Cinder Strike's additional cost ------------------------------------

def _cinder_strike_session():
    engine = game()
    big = _body(engine, "Big", "p1", 4)
    small = _body(engine, "Small", "p1", 3)
    victim = _body(engine, "Victim", "p2", 2)
    strike = card(engine, "Cinder Strike", zone=Zone.HAND)
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many({"R": 3})
    session = GameSession(engine, require_setup=False)
    offer = next(a for a in session.legal_actions("p1")
                 if a["type"] == "cast_spell" and a["instance_id"] == strike.instance_id and a.get("pay_additional"))
    return session, offer, big, small, victim


def test_blight_cost_the_announced_creature_gets_the_counter_and_a_foreign_one_is_refused_unpaid():
    session, offer, big, small, victim = _cinder_strike_session()
    assert {o["instance_id"] for o in offer["blight_cost"]["options"]} == {big.instance_id, small.instance_id}
    pool_before = dict(session.engine.state.player_by_id("p1").mana_pool.pool)
    for bad in (victim.instance_id, 99999):
        with pytest.raises(Exception):
            session.apply_action({**offer, "blight_choice": bad, "targets": [victim.instance_id]}, "p1")
        assert not session.engine.state.stack
        assert dict(session.engine.state.player_by_id("p1").mana_pool.pool) == pool_before  # nothing was paid
    session.apply_action({**offer, "blight_choice": small.instance_id, "targets": [victim.instance_id]}, "p1")
    live = session.engine.state.find_object  # a refused action restores the session's state: look the objects up again
    assert live(small.instance_id).counters.get("-1/-1", 0) == 1 and live(big.instance_id).counters.get("-1/-1", 0) == 0


def test_blight_cost_the_smart_bot_announces_the_creature_it_can_least_miss():
    from mtg_analyzer.services.bot_policies.smart2 import SmartBot2
    from mtg_analyzer.services.smart_bot2.choices import fill_costs

    session, offer, big, small, victim = _cinder_strike_session()
    view = session.view("p1")
    built = fill_costs(SmartBot2("p1")._context(view), offer)
    assert built["blight_choice"] in (small.instance_id, big.instance_id)  # only creatures it controls are on offer
    assert built["blight_choice"] == small.instance_id  # the 3/3, not the 4/4 that matters more


# --- A Siege whose protector left the game (RULE 310.10 + 704.5): the controller picks the next one -----------------

def _siege_board(players):
    engine = game(players=players)
    siege = put_on_battlefield(engine, "Invasion of Ikoria", "p1")
    answer(engine, pick=lambda choice: "p2")  # entering, it asked for its first protector
    assert siege.protector_id in (None, "p2")
    siege.protector_id = "p2"
    engine.state.player_by_id("p2").has_lost = True
    return engine, siege


def test_siege_with_two_opponents_left_asks_its_controller_for_the_new_protector():
    engine, siege = _siege_board(3 + 1)
    engine.rules.check_state_based_actions()
    assert _kind(engine) == "battle_protector" and engine.state.pending_choice["player_id"] == "p1"
    assert sorted(_option_ids(engine)) == ["p3", "p4"]
    with pytest.raises(ValueError):
        engine.resolve_pending_choice("p1")  # the controller is not an opponent of itself
    assert _kind(engine) == "battle_protector"
    engine.resolve_pending_choice("p4")
    assert siege.protector_id == "p4" and _kind(engine) is None


def test_siege_with_one_opponent_left_asks_nothing():
    engine, siege = _siege_board(3)
    engine.rules.check_state_based_actions()
    assert _kind(engine) is None and siege.protector_id == "p3"


def test_siege_protector_question_survives_a_clone():
    engine, siege = _siege_board(4)
    engine.rules.check_state_based_actions()
    twin = GameEngine(engine.state.clone())
    assert _kind(twin) == "battle_protector"
    twin.resolve_pending_choice("p3")
    assert twin.state.find_object(siege.instance_id).protector_id == "p3"
