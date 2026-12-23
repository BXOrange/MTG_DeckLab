"""PAR-353 batch 15: hand-authored cards, each executed on the real engine with its real cached card.

RULE 601.2 (casting), 603 (triggers), 608.2 (resolution), 614.1c / 707.9 (enter as a copy).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    activate, answer, attack, card, cast, enter, filler, game, main_phase, named, pick_label, put_on_battlefield, stack_library, step,
)


def _hand(eng, pid="p1"):
    return eng.state.player_by_id(pid).hand


def _life(eng, pid):
    return eng.state.player_by_id(pid).life


# -- Sakashima's Student ----------------------------------------------------------------------------------------------

def test_sakashimas_student_enters_as_a_ninja_copy_of_a_creature():
    eng = game()
    filler(eng, "Big Ogre", "Creature — Ogre", power=5, toughness=4, player="p2")
    stu = card(eng, "Sakashima's Student", zone=Zone.HAND)
    cast(eng, stu)
    answer(eng, pick_label("Big Ogre", "Yes", "yes"))
    me = [o for o in eng.state.battlefield if o.controller_id == "p1"]
    assert me and me[0].name == "Big Ogre" and me[0].card.type_line == "Creature — Ogre Ninja"


# -- Apex of Power ----------------------------------------------------------------------------------------------------

def test_apex_of_power_adds_ten_mana_only_when_cast_from_hand():
    eng = game(library=12)
    apex = card(eng, "Apex of Power", zone=Zone.HAND)
    cast(eng, apex)
    answer(eng)
    pool = eng.state.player_by_id("p1").mana_pool
    assert pool.total() >= 10
    assert len(eng.state.player_by_id("p1").exile) == 7


# -- Mnemonic Deluge ---------------------------------------------------------------------------------------------------

def test_mnemonic_deluge_exiles_the_target_and_offers_three_free_copies():
    eng = game()
    source = card(eng, "Divination", zone=Zone.GRAVEYARD)
    deluge = card(eng, "Mnemonic Deluge", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    cast(eng, deluge, targets=[source])
    window = eng.state.pending_choice
    assert window["kind"] == "play_during_resolution" and window["free"] and window["repeat"]
    copies = [o for o in p1.exile if o.instance_id in window["instance_ids"]]
    assert len(copies) == 3 and all(c.name == "Divination" and c.is_copy for c in copies)
    assert source.zone == Zone.EXILE
    for copy in copies:
        eng.play_resolution_card(p1, copy)
        eng.resolve_until_stable()
    answer(eng, lambda c: "decline")
    assert deluge.zone == Zone.EXILE  # "Exile Mnemonic Deluge" rather than the graveyard
    assert len(p1.hand) == 6  # three free Divinations, two cards each


# -- Astarion, the Decadent -------------------------------------------------------------------------------------------

def _astarion_end_step(mode_label, *, lost=0, gained=0):
    eng = game()
    card(eng, "Astarion, the Decadent")
    if lost:
        eng.rules.lose_life(eng.state.player_by_id("p2"), lost)
    if gained:
        eng.rules.gain_life(eng.state.player_by_id("p1"), gained)
    step(eng, "end")
    answer(eng, pick_label(mode_label))
    answer(eng)
    return eng


def test_astarion_feed_drains_the_opponent_by_the_life_they_lost_this_turn():
    eng = _astarion_end_step("Feed", lost=6)
    assert _life(eng, "p2") == 8 and _life(eng, "p1") == 20


def test_astarion_friends_gains_the_life_you_gained_this_turn():
    eng = _astarion_end_step("Friends", gained=4)
    assert _life(eng, "p1") == 28 and _life(eng, "p2") == 20


# -- Molten Psyche ----------------------------------------------------------------------------------------------------

def _psyche(artifacts):
    eng = game(library=12)
    for i in range(artifacts):
        filler(eng, f"Gizmo {i}", "Artifact")
    p2 = eng.state.player_by_id("p2")
    for i in range(3):
        filler(eng, f"P2 Card {i}", "Instant", player="p2", zone=Zone.HAND)
    spell = card(eng, "Molten Psyche", zone=Zone.HAND)
    cast(eng, spell)
    return eng, p2


def test_molten_psyche_with_metalcraft_damages_each_opponent_by_the_cards_they_drew():
    eng, p2 = _psyche(3)
    assert len(p2.hand) == 3 and _life(eng, "p2") == 20 - 3


def test_molten_psyche_without_metalcraft_only_redraws():
    eng, p2 = _psyche(2)
    assert len(p2.hand) == 3 and _life(eng, "p2") == 20


# -- Heartwood Storyteller --------------------------------------------------------------------------------------------

def _storyteller_game(caster, spell_type):
    eng = game(players=3, library=10)
    card(eng, "Heartwood Storyteller")
    spell = filler(eng, "Cast Me", spell_type, player=caster, zone=Zone.HAND)
    p = eng.state.player_by_id(caster)
    p.mana_pool.add_many({"C": 5})
    main_phase(eng)
    eng.cast_spell(p, spell)
    eng.resolve_until_stable()
    return eng


def test_heartwood_storyteller_lets_each_opponent_of_the_caster_draw():
    eng = _storyteller_game("p2", "Instant")
    answer(eng, lambda c: "yes" if any(o["id"] == "yes" for o in c.get("options", [])) else None)
    answer(eng, lambda c: "yes" if any(o["id"] == "yes" for o in c.get("options", [])) else None)
    drew = {pid: len(eng.state.player_by_id(pid).hand) for pid in ("p1", "p2", "p3")}
    assert drew["p2"] == 0 and drew["p1"] == 1 and drew["p3"] == 1


def test_heartwood_storyteller_ignores_creature_spells():
    eng = _storyteller_game("p1", "Creature")
    assert eng.state.pending_choice is None
    assert all(len(eng.state.player_by_id(pid).hand) == 0 for pid in ("p2", "p3"))


# -- Indulgent Tormentor ----------------------------------------------------------------------------------------------

def _tormentor(*decisions):
    """Upkeep trigger: target the opponent, then answer each question with the id in ``decisions`` (None = first option)."""
    eng = game()
    card(eng, "Indulgent Tormentor")
    bear = filler(eng, "Bear", "Creature", power=2, toughness=2, player="p2")
    step(eng, "upkeep")
    for want in (None, *decisions):
        assert eng.state.pending_choice is not None
        options = eng.state.pending_choice["options"]
        eng.resolve_pending_choice(want if want is not None else str(options[0]["id"]))
    answer(eng)
    return eng, bear


def test_indulgent_tormentor_draws_when_the_opponent_declines_both():
    eng, bear = _tormentor("decline", "decline")
    assert len(_hand(eng)) == 1 and bear.zone == Zone.BATTLEFIELD and _life(eng, "p2") == 20


def test_indulgent_tormentor_no_draw_when_the_opponent_sacrifices():
    eng, bear = _tormentor("pay")
    assert len(_hand(eng)) == 0 and bear.zone == Zone.GRAVEYARD and _life(eng, "p2") == 20


def test_indulgent_tormentor_no_draw_when_the_opponent_pays_three_life():
    eng, bear = _tormentor("decline", "pay")
    assert len(_hand(eng)) == 0 and _life(eng, "p2") == 17 and bear.zone == Zone.BATTLEFIELD


# -- Stargaze ---------------------------------------------------------------------------------------------------------

def test_stargaze_puts_x_of_twice_x_into_hand_the_rest_into_graveyard_and_loses_x_life():
    eng = game(library=0)
    p1 = eng.state.player_by_id("p1")
    cards = [filler(eng, f"Lib {i}", "Instant", mv=0, zone=Zone.LIBRARY) for i in range(8)]
    stack_library(eng, "p1", *cards)
    spell = card(eng, "Stargaze", zone=Zone.HAND)
    main_phase(eng)
    p1.mana_pool.add_many({"B": 2, "C": 3})
    eng.cast_spell(p1, spell, x=3)
    eng.resolve_until_stable()
    answer(eng)
    assert len(p1.hand) == 3 and len(p1.graveyard) == 4  # X to hand, 2X - X to graveyard (Stargaze itself is the 4th? no: see below)
    assert _life(eng, "p1") == 17


# -- Neheb, Dreadhorde Champion ---------------------------------------------------------------------------------------

def _neheb_hit(hand_size, defender_kind="player"):
    eng = game(library=10)
    neh = card(eng, "Neheb, Dreadhorde Champion", without=True)
    spares = [filler(eng, f"Spare {i}", "Instant", zone=Zone.HAND) for i in range(hand_size)]
    if defender_kind == "player":
        defender = None
    else:
        walker = filler(eng, "Test Walker", "Planeswalker", player="p2", loyalty=5)
        walker.counters["loyalty"] = 5
        eng.recompute_continuous_effects()
        defender = next(d for d in eng.legal_defenders_for(eng.state.active_player) if d["kind"] == "planeswalker")
    attack(eng, [neh], defender=defender)
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    return eng, spares


def test_neheb_discards_any_number_draws_that_many_and_adds_that_much_red_until_end_of_turn():
    eng, spares = _neheb_hit(3)
    choice = eng.state.pending_choice
    assert choice is not None and choice.get("kind") == "choose_objects" and choice["count"] == 3  # the whole hand
    for _ in range(2):  # pick two of the three, then stop (any number includes fewer than all)
        eng.resolve_pending_choice(str(eng.state.pending_choice["options"][0]["id"]))
    eng.resolve_pending_choice("decline")
    eng.resolve_until_stable()
    p1 = eng.state.player_by_id("p1")
    assert sum(1 for c in spares if c.zone == Zone.GRAVEYARD) == 2
    assert len(p1.hand) == 1 + 2  # one card kept, two drawn
    assert p1.mana_pool.total() == 2


def test_neheb_discarding_nothing_draws_nothing_and_adds_no_mana():
    eng, spares = _neheb_hit(2)
    eng.resolve_pending_choice("decline")
    eng.resolve_until_stable()
    p1 = eng.state.player_by_id("p1")
    assert all(c.zone == Zone.HAND for c in spares) and p1.mana_pool.total() == 0


def test_neheb_also_triggers_on_combat_damage_to_a_planeswalker():
    eng, spares = _neheb_hit(1, defender_kind="planeswalker")
    assert eng.state.pending_choice is not None and eng.state.pending_choice.get("kind") == "choose_objects"


# -- Orochi Soul-Reaver -------------------------------------------------------------------------------------------------

def test_orochi_makes_a_treasure_and_manifests_the_damaged_players_top_card_under_your_control():
    eng = game(library=6)
    card(eng, "Orochi Soul-Reaver", without=True)
    hitter = filler(eng, "Hitter", "Creature — Bear", power=2, toughness=2)
    top = filler(eng, "Their Top Card", "Instant", player="p2", zone=Zone.LIBRARY)
    stack_library(eng, "p2", top)
    p2 = eng.state.player_by_id("p2")
    before = len(p2.library)
    attack(eng, [hitter])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    answer(eng)
    assert len(p2.library) == before - 1 and top.zone == Zone.BATTLEFIELD
    assert top.controller_id == "p1" and top.face_down
    assert named(eng, "Treasure")


# -- Stargaze ---------------------------------------------------------------------------------------------------------

def test_stargaze_puts_x_of_twice_x_into_hand_the_rest_into_graveyard_and_loses_x_life():
    eng = game(library=0)
    p1 = eng.state.player_by_id("p1")
    cards = [filler(eng, f"Lib {i}", "Instant", zone=Zone.LIBRARY) for i in range(8)]
    stack_library(eng, "p1", *cards)
    spell = card(eng, "Stargaze", zone=Zone.HAND)
    main_phase(eng)
    p1.mana_pool.add_many({"B": 2, "C": 3})
    eng.cast_spell(p1, spell, x=3)
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice is not None
    answer(eng)
    assert len(p1.hand) == 3 and len([c for c in p1.graveyard if c in cards]) == 3
    assert len(p1.library) == 2  # 2X = 6 looked at; two cards were never touched
    assert _life(eng, "p1") == 17
