"""PAR-353 batch 2: hand-authored cards, each executed on the real engine with its real cached card.

RULE 603 (triggers), 608.2 (resolution), 726 (monarch), 701.8 (discard).
"""
from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, attack, card, cast, filler, game, main_phase, pick_label, put_on_battlefield, stack_library, step


# -- Court of Ambition --------------------------------------------------------------------------------------------------

def test_court_of_ambition_costs_each_opponent_six_life_or_two_cards_while_monarch():
    eng = game()
    court = card(eng, "Court of Ambition")
    foe = eng.state.player_by_id("p2")
    for i in range(2):
        filler(eng, f"Spare{i}", "Creature", player="p2", zone=Zone.HAND)
    eng.state.monarch_id = "p1"
    step(eng, "upkeep")
    answer(eng, pick_label("Discard", "discard", "Yes"))
    assert foe.life == 20 and len(foe.hand) == 0  # discarded two cards instead of losing 6


def test_court_of_ambition_without_monarchy_is_three_life_or_one_card():
    eng = game()
    card(eng, "Court of Ambition")
    foe = eng.state.player_by_id("p2")
    eng.state.monarch_id = "p2"
    step(eng, "upkeep")
    answer(eng, pick_label("Lose", "lose", "No", "Decline"))
    assert foe.life == 17


# -- Odric, Lunarch Marshal ---------------------------------------------------------------------------------------------

def test_odric_shares_each_listed_keyword_a_creature_you_control_has_with_all_of_them():
    from mtg_analyzer.game import combat
    eng = game()
    odric = card(eng, "Odric, Lunarch Marshal")
    flyer = filler(eng, "Flyer", "Creature — Bird", power=1, toughness=1, keywords=["Flying"])
    plain = filler(eng, "Plain", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    step(eng, "begin_combat")
    eng.recompute_continuous_effects()
    assert "flying" in combat._obj_keywords(plain) and "flying" in combat._obj_keywords(odric)
    assert "flying" not in combat._obj_keywords(theirs)  # only creatures you control
    assert "trample" not in combat._obj_keywords(plain)  # nobody had trample


# -- Invert Polarity ----------------------------------------------------------------------------------------------------

def _invert_polarity_vs_opponent_spell(win, new_target=None):
    eng = game()
    eng.rules.coin_flip = lambda player=None: win  # RULE 705.1: pin the flip
    bolt = card(eng, "Lightning Bolt", player="p2", zone=Zone.HAND)
    victim = filler(eng, "Victim", "Creature", player="p1", power=1, toughness=5)
    main_phase(eng)
    p2 = eng.state.player_by_id("p2")
    p2.mana_pool.add_many(RICH)
    eng.cast_spell(p2, bolt, targets=[victim])
    polarity = card(eng, "Invert Polarity", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, polarity, targets=[bolt])
    eng.resolve_until_stable()
    return eng, bolt, p2


def test_invert_polarity_losing_the_flip_counters_the_spell():
    eng, bolt, p2 = _invert_polarity_vs_opponent_spell(win=False)
    assert eng.state.pending_choice is None
    assert bolt in p2.graveyard and p2.life == 20


def test_invert_polarity_winning_the_flip_takes_the_spell_and_lets_you_retarget_it():
    eng, bolt, p2 = _invert_polarity_vs_opponent_spell(win=True)
    # RULE 608.2m: the stolen spell is still on the stack, now under p1's control, with a retarget offered after the win.
    assert eng.state.pending_choice["kind"] == "change_target" and bolt.controller_id == "p1"
    answer(eng, pick_label("p2", "1"))
    answer(eng)
    eng.resolve_until_stable()
    assert p2.life == 17 and bolt in p2.graveyard  # the Bolt hit its old caster and went to its owner's graveyard


# -- The Earth King -----------------------------------------------------------------------------------------------------

def test_the_earth_king_fetches_one_tapped_basic_per_power_four_attacker_counted_when_it_triggered():
    from mtg_analyzer.services.card_database import CardDatabase
    from mtg_analyzer.config import DB_PATH
    eng = game(library=0)
    p1 = eng.state.player_by_id("p1")
    forest = CardDatabase(DB_PATH).get_card("Forest")
    for _ in range(4):
        obj = card(eng, "Forest", zone=Zone.LIBRARY)
    eng.state.active_player_index = 0
    card(eng, "The Earth King")
    big_a = filler(eng, "BigA", "Creature — Bear", power=4, toughness=4)
    big_b = filler(eng, "BigB", "Creature — Bear", power=5, toughness=5)
    small = filler(eng, "Small", "Creature — Bear", power=3, toughness=3)
    lands_before = len([o for o in eng.state.battlefield if o.is_land])
    attack(eng, [big_a, big_b, small])
    answer(eng)
    gained = [o for o in eng.state.battlefield if o.is_land][lands_before:]
    assert len(gained) == 2 and all(o.tapped for o in gained)  # two power-4+ attackers, the 3-power one doesn't count


# -- Quartzwood Crasher -------------------------------------------------------------------------------------------------

def test_quartzwood_crasher_makes_a_token_as_big_as_the_damage_its_trampling_creatures_dealt():
    eng = game()
    eng.state.active_player_index = 0
    crasher = card(eng, "Quartzwood Crasher")
    plain = filler(eng, "Plain", "Creature — Bear", power=3, toughness=3)  # damage by a non-trampler is not counted
    attack(eng, [crasher, plain])
    eng.state.current_step = "combat_damage"
    eng._deal_combat_damage_step(first_strike_step=False)  # unblocked: the full damage goes to the player
    eng.resolve_until_stable()
    tokens = [o for o in eng.state.battlefield if o.name == "Dinosaur Beast"]
    assert len(tokens) == 1
    eng.recompute_continuous_effects()
    assert (tokens[0].power, tokens[0].toughness) == (crasher.power, crasher.power)


# -- The Eternal Wanderer -----------------------------------------------------------------------------------------------

def _make_active(eng, player_id):
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id


def test_eternal_wanderer_plus_one_returns_the_card_at_its_owners_next_end_step():
    eng = game()
    wanderer = card(eng, "The Eternal Wanderer")
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    activate(eng, wanderer, 1, targets=[theirs])
    assert theirs.zone == Zone.EXILE
    step(eng, "end", player="p1")  # my end step: it is not the exiled card owner's step
    assert theirs.zone == Zone.EXILE
    _make_active(eng, "p2")
    step(eng, "end", player="p2")
    returned = [o for o in eng.state.battlefield if o.name == "Theirs"]
    assert len(returned) == 1 and returned[0].controller_id == "p2"


def test_eternal_wanderer_minus_four_keeps_one_creature_per_player():
    eng = game()
    wanderer = card(eng, "The Eternal Wanderer")
    wanderer.counters["loyalty"] = 5
    mine = [filler(eng, f"Mine{i}", "Creature — Bear", power=1, toughness=1) for i in range(2)]
    theirs = [filler(eng, f"Theirs{i}", "Creature — Bear", player="p2", power=1, toughness=1) for i in range(3)]
    activate(eng, wanderer, 2)
    answer(eng)
    answer(eng)
    left = {p: [o for o in eng.state.battlefield if o.is_creature and o.controller_id == p] for p in ("p1", "p2")}
    assert len(left["p1"]) == 1 and len(left["p2"]) == 1


# -- Descendants' Path --------------------------------------------------------------------------------------------------

def _path_board():
    eng = game()
    card(eng, "Descendants' Path")
    filler(eng, "Elf", "Creature — Elf Warrior", power=1, toughness=1)
    return eng


def test_descendants_path_casts_a_creature_sharing_a_type_for_free():
    eng = _path_board()
    top = filler(eng, "Cousin", "Creature — Elf Druid", power=2, toughness=2, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    eng.play_resolution_card(eng.state.player_by_id("p1"), top)  # RULE 118.9: no mana in the pool, still cast
    eng.resolve_until_stable()
    assert top.zone == Zone.BATTLEFIELD and not eng.state.player_by_id("p1").mana_pool.total()


def test_descendants_path_bottoms_the_card_when_you_decline_to_cast_it():
    eng = _path_board()
    top = filler(eng, "Cousin", "Creature — Elf Druid", power=2, toughness=2, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    answer(eng, pick_label("Decline"))
    library = eng.state.player_by_id("p1").library
    assert top.zone == Zone.LIBRARY and library[0] is top  # index 0 is the bottom


def test_descendants_path_leaves_a_card_sharing_no_type_on_top():
    eng = _path_board()
    top = filler(eng, "Stranger", "Creature — Goblin", power=2, toughness=2, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    assert eng.state.pending_choice is None and eng.state.player_by_id("p1").library[-1] is top
