"""MEC-182: the attacking player chooses how creatures block (RULE 509.1, 509.1a-c) -- Odric, Master Tactician, Brutal
Hordechief, Invasion Plans -- on a real engine and a real multiplayer/priority session."""
from __future__ import annotations

import pytest

from mtg_analyzer.models.mana.mana_cost import ManaCost
from mtg_analyzer.models.game.events import EventType
from mtg_analyzer.services.bots import create_bot
from mtg_analyzer.services.game_session import GameActionError, GameSession
from tests.support.deck_batch import activate, attack, card, filler, game


def _creature(eng, name, player, **kw):
    obj = filler(eng, name, player=player, power=kw.pop("power", 2), toughness=kw.pop("toughness", 2), **kw)
    obj.summoning_sick = False
    return obj


def _to_blockers(eng):
    eng.state.current_phase, eng.state.current_step = "combat", "declare_blockers"
    eng.recompute_continuous_effects()


def _session(eng):
    session = GameSession(eng, mode="multiplayer")
    session._setup_pending = set()
    return session


def _live(session, obj):
    """A refused action restores the pre-action snapshot, so earlier object references go stale."""
    return session.engine.state.find_object(obj.instance_id)


def _offers(session, seat):
    return [a for a in session.legal_actions(seat) if a["type"] == "declare_blockers"]


def test_cards_are_hand_authored():
    from mtg_analyzer.game.card_registry import is_registered
    for name in ("Odric, Master Tactician", "Brutal Hordechief", "Invasion Plans"):
        assert is_registered(name), name


# --- Invasion Plans (a static) ----------------------------------------------------------------------------------------

def _plans_board(players=2):
    eng = game(players=players)
    card(eng, "Invasion Plans", "p1")
    attacker = _creature(eng, "Raider", "p1")
    walls = [_creature(eng, f"Wall {n}", f"p{2 + n % (players - 1)}") for n in range(2)]
    attack(eng, [attacker], defender=eng.state.player_by_id("p2"))
    _to_blockers(eng)
    return eng, attacker, walls


def test_invasion_plans_hands_the_declaration_to_the_attacking_player():
    eng, attacker, walls = _plans_board()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    assert eng.block_declaration_chooser(p2) is p1
    assert not [a for a in eng.legal_actions(p2) if a["type"] == "declare_blockers"]  # the defender is not asked
    offers = [a for a in eng.legal_actions(p1) if a["type"] == "declare_blockers"]
    assert {o["instance_id"] for o in offers} == {w.instance_id for w in walls}
    assert all(o["player_id"] == "p2" for o in offers)  # whose declaration this is


def test_the_static_ends_with_the_permanent():
    eng, attacker, _ = _plans_board()
    plans = next(o for o in eng.state.battlefield if o.name == "Invasion Plans")
    eng.state.battlefield.remove(plans)
    p2 = eng.state.player_by_id("p2")
    assert eng.block_declaration_chooser(p2) is p2


def test_session_routes_the_declaration_to_the_chooser_and_refuses_the_defender():
    eng, attacker, (wall, _) = _plans_board()
    session = _session(eng)
    assert not _offers(session, "p2")
    assert _offers(session, "p1")
    block = {"type": "declare_blockers", "player_id": "p2",
             "assignments": [{"blocker": wall.instance_id, "attacker": attacker.instance_id}]}
    with pytest.raises(GameActionError, match="does not choose"):
        session.apply_action(block, actor_id="p2")
    assert not _live(session, wall).blocking
    # The attacker is not priority-gated either: a declaration is a turn-based action.
    session.apply_action(block, actor_id="p1")
    assert _live(session, wall).blocking == attacker.instance_id and _live(session, attacker).is_blocked
    assert "p2" in session.engine.state.declared_blockers_this_combat
    assert not _offers(session, "p1")  # declared: no second offer


def test_the_defender_sees_the_result_in_their_view():
    eng, attacker, (wall, _) = _plans_board()
    session = _session(eng)
    session.apply_action({"type": "declare_blockers", "player_id": "p2", "assignments": [
        {"blocker": wall.instance_id, "attacker": attacker.instance_id}]}, actor_id="p1")
    seen = {o["instance_id"]: o for o in session.view(perspective="p2")["state"]["battlefield"]}
    assert seen[wall.instance_id]["blocking"] == attacker.instance_id
    assert seen[attacker.instance_id]["is_blocked"]


@pytest.mark.parametrize("keywords,blocker_keywords,why", [
    (["Flying"], [], "flying"),
    (["Menace"], [], "menace"),
])
def test_an_illegal_choice_is_refused_like_any_declaration(keywords, blocker_keywords, why):
    eng = game()
    card(eng, "Invasion Plans", "p1")
    attacker = _creature(eng, "Raider", "p1", keywords=keywords)
    wall = _creature(eng, "Wall", "p2", keywords=blocker_keywords)
    attack(eng, [attacker], defender=eng.state.player_by_id("p2"))
    _to_blockers(eng)
    session = _session(eng)
    with pytest.raises(GameActionError):
        session.apply_action({"type": "declare_blockers", "player_id": "p2", "assignments": [
            {"blocker": wall.instance_id, "attacker": attacker.instance_id}]}, actor_id="p1")
    assert not _live(session, wall).blocking and not _live(session, attacker).is_blocked, why
    with pytest.raises(ValueError):
        eng.declare_blockers(eng.state.player_by_id("p2"), [(wall, attacker)])


def test_a_creature_that_cant_block_is_not_offered_and_not_accepted():
    eng = game()
    card(eng, "Invasion Plans", "p1")
    attacker = _creature(eng, "Raider", "p1")
    wall = _creature(eng, "Wall", "p2")
    wall.tapped = True  # RULE 509.1a: only untapped creatures block
    attack(eng, [attacker], defender=eng.state.player_by_id("p2"))
    _to_blockers(eng)
    session = _session(eng)
    assert not _offers(session, "p1")
    with pytest.raises(GameActionError):
        session.apply_action({"type": "declare_blockers", "player_id": "p2", "assignments": [
            {"blocker": wall.instance_id, "attacker": attacker.instance_id}]}, actor_id="p1")


def test_blocks_are_still_required_if_able():
    eng, attacker, (wall, _) = _plans_board()
    with pytest.raises(ValueError, match="must block"):
        eng._enforce_block_requirements()  # RULE 509.1c: the first line's requirement binds the chosen declaration


def test_multiplayer_the_chooser_declares_each_defenders_blocks():
    eng = game(players=3)
    card(eng, "Invasion Plans", "p1")
    a2, a3 = _creature(eng, "A2", "p1"), _creature(eng, "A3", "p1")
    w2, w3 = _creature(eng, "W2", "p2"), _creature(eng, "W3", "p3")
    p2, p3 = (eng.state.player_by_id(i) for i in ("p2", "p3"))
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    eng.declare_attackers(eng.state.active_player, [{"attacker": a2, "defender": {"kind": "player", "id": "p2", "label": "p2"}},
                                                   {"attacker": a3, "defender": {"kind": "player", "id": "p3", "label": "p3"}}])
    _to_blockers(eng)
    session = _session(eng)
    assert {o["player_id"] for o in _offers(session, "p1")} == {"p2", "p3"}
    assert not _offers(session, "p2") and not _offers(session, "p3")
    # p3's creature cannot block p2's attacker: the chooser's block is validated against p3's own declaration.
    with pytest.raises(GameActionError):
        session.apply_action({"type": "declare_blockers", "player_id": "p3", "assignments": [
            {"blocker": w3.instance_id, "attacker": a2.instance_id}]}, actor_id="p1")
    session.apply_action({"type": "declare_blockers", "player_id": "p2", "assignments": [
        {"blocker": w2.instance_id, "attacker": a2.instance_id}]}, actor_id="p1")
    assert _live(session, w2).blocking == a2.instance_id
    assert {o["player_id"] for o in _offers(session, "p1")} == {"p3"}
    session.apply_action({"type": "declare_blockers", "player_id": "p3", "assignments": [
        {"blocker": w3.instance_id, "attacker": a3.instance_id}]}, actor_id="p1")
    blocked = {e.get("blocker") for e in session.engine.state.event_log if e.type == EventType.BLOCKS}
    assert blocked == {"W2", "W3"}  # the step moved on once both declarations were in


def test_block_tax_is_paid_by_the_blockers_controller():
    eng = game()
    card(eng, "Invasion Plans", "p1")
    angel = card(eng, "Archangel of Tithes", "p1")  # "as long as ~ is attacking, creatures can't block unless ... pays {1}"
    angel.summoning_sick = False
    blocker = _creature(eng, "Skywatcher", "p2", keywords=["Flying"])
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    attack(eng, [angel], defender=p2)
    _to_blockers(eng)
    session = _session(eng)
    p1.mana_pool.add_many({"W": 1})
    p2.mana_pool.add_many({"W": 1})
    offer = next(o for o in _offers(session, "p1") if o["instance_id"] == blocker.instance_id)
    assert offer["block_tax_amount"] == 1
    session.apply_action({"type": "declare_blockers", "player_id": "p2", "assignments": [
        {"blocker": blocker.instance_id, "attacker": angel.instance_id}]}, actor_id="p1")
    assert blocker.blocking == angel.instance_id
    assert p1.mana_pool.can_pay(ManaCost.parse("{W}"))
    assert not p2.mana_pool.can_pay(ManaCost.parse("{W}"))


# --- Odric, Master Tactician (a trigger, this combat) ------------------------------------------------------------------

def _odric_board(extra):
    eng = game()
    odric = card(eng, "Odric, Master Tactician", "p1")
    odric.summoning_sick = False
    others = [_creature(eng, f"Pawn {n}", "p1") for n in range(extra)]
    wall = _creature(eng, "Wall", "p2")
    return eng, odric, others, wall


def test_odric_with_three_other_attackers_names_the_chooser_for_the_turn():
    eng, odric, others, wall = _odric_board(3)
    attack(eng, [odric, *others], defender=eng.state.player_by_id("p2"))
    _to_blockers(eng)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    assert eng.block_declaration_chooser(p2) is p1
    assert not [a for a in eng.legal_actions(p2) if a["type"] == "declare_blockers"]
    assert [a for a in eng.legal_actions(p1) if a["type"] == "declare_blockers"]


def test_odric_needs_three_other_attackers():
    eng, odric, others, wall = _odric_board(2)
    attack(eng, [odric, *others], defender=eng.state.player_by_id("p2"))
    _to_blockers(eng)
    p2 = eng.state.player_by_id("p2")
    assert eng.block_declaration_chooser(p2) is p2
    assert [a for a in eng.legal_actions(p2) if a["type"] == "declare_blockers"]


def test_odric_must_attack_too():
    eng, odric, others, wall = _odric_board(4)
    attack(eng, others, defender=eng.state.player_by_id("p2"))
    _to_blockers(eng)
    p2 = eng.state.player_by_id("p2")
    assert eng.block_declaration_chooser(p2) is p2


def test_the_chooser_lapses_at_end_of_turn():
    eng, odric, others, wall = _odric_board(3)
    attack(eng, [odric, *others], defender=eng.state.player_by_id("p2"))
    assert eng.state.block_choosers_this_turn == {"p2": "p1"}
    eng._step_cleanup()  # RULE 514.2: "this turn" effects end
    assert eng.state.block_choosers_this_turn == {}
    assert eng.block_declaration_chooser(eng.state.player_by_id("p2")) is eng.state.player_by_id("p2")


# --- Brutal Hordechief (an activation, this turn) ----------------------------------------------------------------------

def test_hordechief_activation_requires_blocks_and_moves_the_declaration():
    eng = game()
    chief = card(eng, "Brutal Hordechief", "p1")
    attacker = _creature(eng, "Raider", "p1")
    wall = _creature(eng, "Wall", "p2")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    assert eng.block_declaration_chooser(p2) is p2  # before the ability resolves
    p1.mana_pool.add_many({"R": 5})
    activate(eng, chief, index=0)
    assert eng.block_declaration_chooser(p2) is p1
    attack(eng, [attacker], defender=p2)
    _to_blockers(eng)
    with pytest.raises(ValueError, match="must block"):
        eng._enforce_block_requirements()
    session = _session(eng)
    with pytest.raises(GameActionError, match="does not choose"):
        session.apply_action({"type": "declare_blockers", "assignments": [
            {"blocker": wall.instance_id, "attacker": attacker.instance_id}]}, actor_id="p2")
    session.apply_action({"type": "declare_blockers", "player_id": "p2", "assignments": [
        {"blocker": wall.instance_id, "attacker": attacker.instance_id}]}, actor_id="p1")
    eng._enforce_block_requirements()  # satisfied
    assert wall.blocking == attacker.instance_id


# --- bots -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["greedy", "smart"])
def test_a_bot_chooser_produces_a_legal_declaration(kind):
    eng, attacker, (wall, _) = _plans_board()
    session = _session(eng)
    bot = create_bot(kind, "p1")
    view = session.view(perspective="p1")
    action = bot.decide(view, session.legal_actions("p1"))
    assert action["type"] == "declare_blockers" and action["player_id"] == "p2"
    session.apply_action(action, actor_id="p1")
    assert wall.blocking == attacker.instance_id


def test_a_bot_defender_is_not_asked_when_someone_else_chooses():
    eng, attacker, _ = _plans_board()
    session = _session(eng)
    bot = create_bot("greedy", "p2")
    action = bot.decide(session.view(perspective="p2"), session.legal_actions("p2"))
    assert action is None or action["type"] != "declare_blockers"


def test_a_bot_chooser_skips_a_menacing_attacker():
    eng = game()
    card(eng, "Invasion Plans", "p1")
    attacker = _creature(eng, "Raider", "p1", keywords=["Menace"])
    _creature(eng, "Wall", "p2")
    attack(eng, [attacker], defender=eng.state.player_by_id("p2"))
    _to_blockers(eng)
    session = _session(eng)
    action = create_bot("greedy", "p1").decide(session.view(perspective="p1"), session.legal_actions("p1"))
    assert action["assignments"] == []  # a lone blocker on a menace attacker would be illegal
