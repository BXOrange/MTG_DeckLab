"""PAR-330 M6: attacker-side labelled piles (Raging River), block piles replacing the declaration (Camouflage) and a
cloaked pile with a target (Become Anonymous) on a real engine (RULE 509.1, 700.3, 701.58)."""

from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone

from tests.support.deck_batch import attack, card, cast, filler, game, stack_library
from tests.test_par292_dynamic_search_qualities import _modeled


def _creature(eng, name, player, **kw):
    obj = filler(eng, name, player=player, power=kw.pop("power", 2), toughness=2, **kw)
    obj.summoning_sick = False
    return obj


def test_cards_are_hand_authored():
    from mtg_analyzer.game.card_registry import is_registered
    for name in ("Raging River", "Camouflage", "Become Anonymous"):
        assert is_registered(name), name


# --- Become Anonymous -------------------------------------------------------------------------------------------------

def test_become_anonymous_cloaks_the_target_and_the_top_two_cards_tapped():
    eng = game(library=6)
    p1 = eng.state.player_by_id("p1")
    mine = _creature(eng, "Mine", "p1")
    top = list(reversed(p1.library[-2:]))
    cast(eng, card(eng, "Become Anonymous", zone=Zone.HAND), targets=[mine])
    cloaked = [o for o in eng.state.battlefield if o.face_down]
    assert {o.instance_id for o in cloaked} == {mine.instance_id, *(o.instance_id for o in top)}
    assert all(o.tapped and o.controller_id == "p1" for o in cloaked)
    assert all(o.power == 2 and o.toughness == 2 for o in cloaked)


def test_become_anonymous_refuses_a_token_or_an_opponents_creature():
    eng = game(library=6)
    theirs = _creature(eng, "Theirs", "p2")
    with pytest.raises(ValueError):
        cast(eng, card(eng, "Become Anonymous", zone=Zone.HAND), targets=[theirs])


# --- Raging River -----------------------------------------------------------------------------------------------------

def _river_board():
    eng = game()
    card(eng, "Raging River")
    a1, a2 = (_creature(eng, n, "p1") for n in ("A1", "A2"))
    x, y = (_creature(eng, n, "p2") for n in ("X", "Y"))
    return eng, a1, a2, x, y


def test_raging_river_attackers_can_be_blocked_only_by_flyers_and_their_labelled_pile():
    eng, a1, a2, x, y = _river_board()
    p2 = eng.state.player_by_id("p2")
    attack(eng, [a1, a2], defender=p2)
    choice = eng.state.pending_choice
    assert choice["kind"] == "split_revealed_piles" and choice["player_id"] == "p2"  # each defending player divides
    eng.resolve_pending_choice(str(x.instance_id))  # left = {X}, right = {Y}
    eng.resolve_pending_choice("decline")
    choice = eng.state.pending_choice
    assert choice["kind"] == "label_attacker_pile" and choice["player_id"] == "p1"
    eng.resolve_pending_choice("first")   # A1 -> left
    eng.resolve_pending_choice("second")  # A2 -> right
    eng.resolve_until_stable()
    eng.state.current_step = "declare_blockers"
    assert eng.can_block(p2, x, a1) and not eng.can_block(p2, y, a1)
    assert eng.can_block(p2, y, a2) and not eng.can_block(p2, x, a2)
    late = _creature(eng, "Late", "p2")
    assert not eng.can_block(p2, late, a1) and not eng.can_block(p2, late, a2)  # in no pile (RULING 2008-05-01)
    offered = {(o["instance_id"], tuple(a["instance_id"] for a in o["legal_attackers"]))
               for o in eng.legal_actions(p2) if o["type"] == "declare_blockers"}
    assert (y.instance_id, (a2.instance_id,)) in offered and (x.instance_id, (a1.instance_id,)) in offered
    with pytest.raises(ValueError):
        eng.declare_blockers(p2, [(y, a1)])  # Y is in the other pile
    eng.declare_blockers(p2, [(x, a1), (y, a2)])
    assert a1.is_blocked and a2.is_blocked


def test_raging_river_flyers_are_never_restricted_and_not_in_a_pile():
    eng = game()
    card(eng, "Raging River")
    a1 = _creature(eng, "A1", "p1")
    x = _creature(eng, "X", "p2")
    flyer = _creature(eng, "Flyer", "p2", keywords=["Flying"])
    eng.recompute_continuous_effects()
    p2 = eng.state.player_by_id("p2")
    attack(eng, [a1], defender=p2)
    eng.resolve_pending_choice(str(x.instance_id))  # only the non-flying creature is separated (left)
    eng.resolve_pending_choice("second")  # A1 -> right, the empty pile
    eng.resolve_until_stable()
    eng.state.current_step = "declare_blockers"
    assert not eng.can_block(p2, x, a1)
    assert eng.can_block(p2, flyer, a1)  # "except by creatures with flying"


def test_raging_river_limits_are_cleared_when_combat_ends():
    eng, a1, a2, x, y = _river_board()
    attack(eng, [a1, a2], defender=eng.state.player_by_id("p2"))
    eng.resolve_pending_choice(str(x.instance_id))
    eng.resolve_pending_choice("decline")
    eng.resolve_pending_choice("first")
    eng.resolve_pending_choice("first")
    assert eng.state.attacker_block_limits_this_combat
    eng._clear_combat()
    assert not eng.state.attacker_block_limits_this_combat  # "this combat" (RULE 511.3)


# --- Camouflage -------------------------------------------------------------------------------------------------------

def _camouflage_after_attack():
    eng = game()
    a1, a2 = (_creature(eng, n, "p1") for n in ("A1", "A2"))
    x, y, z = (_creature(eng, n, "p2") for n in ("X", "Y", "Z"))
    p2 = eng.state.player_by_id("p2")
    attack(eng, [a1, a2], defender=p2)
    spell = card(eng, "Camouflage", zone=Zone.HAND)
    eng.state.player_by_id("p1").mana_pool.add_many({"G": 1})
    eng.cast_spell(eng.state.player_by_id("p1"), spell)
    eng.resolve_until_stable()
    eng.state.current_step = "declare_blockers"
    return eng, a1, a2, x, y, z, p2


def test_camouflage_can_only_be_cast_during_your_declare_attackers_step():
    eng = game()
    spell = card(eng, "Camouflage", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"G": 1})
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell)


def test_camouflage_replaces_the_declaration_with_piles_assigned_at_random():
    eng, a1, a2, x, y, z, p2 = _camouflage_after_attack()
    assert eng.state.pile_blocks_this_turn
    actions = eng.legal_actions(p2)
    assert [a["legal_attackers"] for a in actions if a["type"] == "declare_blockers"] == [[]]  # only the UI's empty path
    offer = next(a for a in actions if a["type"] == "declare_block_piles")
    assert offer["pile_count"] == 2
    with pytest.raises(ValueError):
        eng.declare_blockers(p2, [(x, a1)])  # the ordinary declaration is replaced
    with pytest.raises(ValueError):
        eng.declare_block_piles(p2, [[x], [y], [z]])  # at most one pile per attacker
    with pytest.raises(ValueError):
        eng.declare_block_piles(p2, [[a1]])  # only the defending player's own creatures
    eng.declare_block_piles(p2, [[x, y], [z]])
    blockers_of = {a1.instance_id: set(a1.blocked_by), a2.instance_id: set(a2.blocked_by)}
    sizes = sorted(len(v) for v in blockers_of.values())
    assert sizes == [1, 2]  # the two piles went to the two attackers, which pile where is random
    assert {b for v in blockers_of.values() for b in v} == {x.instance_id, y.instance_id, z.instance_id}
    assert p2.id in eng.state.declared_blockers_this_combat
    assert not any(a["type"] == "declare_block_piles" for a in eng.legal_actions(p2))  # once


def test_camouflage_with_empty_piles_blocks_nothing_and_a_bot_answers_with_them():
    eng, a1, a2, x, y, z, p2 = _camouflage_after_attack()
    from mtg_analyzer.services.bot_policies.greedy import GreedyBot
    bot = GreedyBot(player_id="p2")
    answer = bot.decide({"setup": {"complete": True}, "state": {"players": []}}, eng.legal_actions(p2))
    assert answer == {"type": "declare_block_piles", "piles": []}  # only a legal declaration: every pile empty
    eng.declare_block_piles(p2, [])
    assert not a1.is_blocked and not a2.is_blocked


def test_camouflage_counts_for_the_toymaker_tally():
    eng, *_ = _camouflage_after_attack()
    assert len(eng.state.pile_formation_resolutions_this_turn) == 1


# --- the board UI knows only `declare_blockers`: a human defender must not get stuck under Camouflage -------------------

def _session_under_camouflage():
    from mtg_analyzer.services.game_session import GameSession
    eng = game()
    a1 = _creature(eng, "A1", "p1")
    x = _creature(eng, "X", "p2")
    session = GameSession(eng, mode="multiplayer")
    eng = session.engine
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    attack(eng, [a1], defender=p2)
    spell = card(eng, "Camouflage", zone=Zone.HAND)
    p1.mana_pool.add_many({"G": 1})
    eng.cast_spell(p1, spell)
    eng.resolve_until_stable()
    eng.state.current_step = "declare_blockers"
    return session, eng, a1, x, p2


def test_camouflage_offers_a_human_defender_the_empty_declaration_and_the_game_moves_on():
    session, eng, a1, x, p2 = _session_under_camouflage()
    offers = [a for a in eng.legal_actions(p2) if a["type"] == "declare_blockers"]
    assert len(offers) == 1 and offers[0]["legal_attackers"] == []  # only the UI's "no block" path
    assert any(a["type"] == "declare_block_piles" for a in eng.legal_actions(p2))  # the API / bots keep the piles
    session.apply_action({"type": "declare_blockers", "assignments": []}, actor_id=p2.id)
    assert p2.id in eng.state.declared_blockers_this_combat and not a1.is_blocked
    from mtg_analyzer.game.cast_timing import all_blockers_declared
    assert all_blockers_declared(eng)  # nothing waits on this seat: the step can move on
    life = p2.life
    eng._step_combat_damage()
    assert p2.life == life - 2  # the unblocked attacker connects


def test_camouflage_refuses_a_non_empty_declare_blockers_through_the_session():
    from mtg_analyzer.services.game_session import GameActionError
    session, eng, a1, x, p2 = _session_under_camouflage()
    with pytest.raises((GameActionError, ValueError)):
        session.apply_action({"type": "declare_blockers", "assignments": [{"blocker": x.instance_id, "attacker": a1.instance_id}]},
                             actor_id=p2.id)
    assert not a1.is_blocked and p2.id not in eng.state.declared_blockers_this_combat
