"""PAR-353 batch 7: hand-authored cards, each executed on the real engine with its real cached card.

RULE 115 / 601.2c (targets), 608.2 (resolution), 107.3 (X), 903.3 (commanders), 603 (triggers).
"""
from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    RICH, activate, answer, attack, card, cast, filler, game, pick_label, put_on_battlefield, stack_library, step,
)


def _life(eng, pid):
    return eng.state.player_by_id(pid).life


def _hand(eng, pid="p1"):
    return len(eng.state.player_by_id(pid).hand)


# -- Soul's Majesty -------------------------------------------------------------------------------------------------------

def test_soul_s_majesty_draws_cards_equal_to_the_targets_power():
    eng = game()
    big = filler(eng, "Big", "Creature — Ogre", power=4, toughness=4)
    spell = card(eng, "Soul's Majesty", zone=Zone.HAND)
    cast(eng, spell, targets=[big])
    assert _hand(eng) == 4


# -- Stinging Study -------------------------------------------------------------------------------------------------------

def test_stinging_study_uses_the_commander_in_the_command_zone():
    eng = game()
    cmdr = filler(eng, "Cmdr", "Legendary Creature — Bear", mv=3, power=2, toughness=2, zone=Zone.COMMAND)
    cmdr.is_commander = True
    spell = card(eng, "Stinging Study", zone=Zone.HAND)
    cast(eng, spell)
    answer(eng)
    assert _hand(eng) == 3 and _life(eng, "p1") == 17


def test_stinging_study_counts_an_owned_commander_another_player_controls_and_lets_you_choose_between_two():
    eng = game()
    small = filler(eng, "Small", "Legendary Creature — Bear", mv=2, power=2, toughness=2)
    small.is_commander = True
    big = filler(eng, "BigC", "Legendary Creature — Bear", mv=5, power=2, toughness=2, zone=Zone.COMMAND)
    big.is_commander = True
    small.controller_id = "p2"  # stolen: it still sits on the battlefield and is still owned by p1
    spell = card(eng, "Stinging Study", zone=Zone.HAND)
    cast(eng, spell)
    answer(eng, pick=pick_label("BigC"))
    assert _hand(eng) == 5 and _life(eng, "p1") == 15


# -- Berserk --------------------------------------------------------------------------------------------------------------

def _make_active(eng, player_id):
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id


def test_berserk_doubles_power_grants_trample_and_destroys_an_attacker_at_end_step():
    eng = game()
    _make_active(eng, "p1")
    bear = filler(eng, "Bear", "Creature — Bear", power=3, toughness=3)
    spell = card(eng, "Berserk", zone=Zone.HAND)
    cast(eng, spell, targets=[bear])
    eng.recompute_continuous_effects()
    assert bear.power == 6
    from mtg_analyzer.game import combat
    assert "trample" in combat._obj_keywords(bear)
    attack(eng, [bear])
    step(eng, "end")
    assert bear.zone == Zone.GRAVEYARD


def test_berserk_leaves_a_creature_that_did_not_attack_alone():
    eng = game()
    _make_active(eng, "p1")
    bear = filler(eng, "Bear", "Creature — Bear", power=3, toughness=3)
    spell = card(eng, "Berserk", zone=Zone.HAND)
    cast(eng, spell, targets=[bear])
    step(eng, "end")
    assert bear.zone == Zone.BATTLEFIELD


def test_berserk_cannot_be_cast_during_the_combat_damage_step():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=3, toughness=3)
    spell = card(eng, "Berserk", zone=Zone.HAND)
    eng.state.current_phase, eng.state.current_step = "combat", "combat_damage"
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    assert not eng.can_cast(p1, spell)
    eng.state.current_step = "declare_blockers"  # still before the combat damage step
    assert eng.can_cast(p1, spell)


# -- Teferi, Temporal Pilgrim ---------------------------------------------------------------------------------------------

def test_teferi_temporal_pilgrim_minus_twelve_bounces_a_chosen_permanent_then_shuffles_the_rest_away():
    eng = game()
    teferi = card(eng, "Teferi, Temporal Pilgrim")
    teferi.counters["loyalty"] = 12
    land = filler(eng, "Their Land", "Land", player="p2")
    bear = filler(eng, "Their Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    rock = filler(eng, "Their Rock", "Artifact", player="p2")
    mine = filler(eng, "My Bear", "Creature — Bear", power=2, toughness=2)
    activate(eng, teferi, 2, targets=[eng.state.player_by_id("p2")])
    answer(eng, pick=pick_label("Their Bear"))
    p2 = eng.state.player_by_id("p2")
    assert bear in p2.hand  # the chosen permanent went to hand first ...
    assert rock.zone == Zone.LIBRARY  # ... and the remaining nonland permanent was shuffled into the library
    assert land.zone == Zone.BATTLEFIELD and mine.zone == Zone.BATTLEFIELD
    assert teferi.counters.get("loyalty", 0) == 0


def test_teferi_temporal_pilgrim_gains_loyalty_whenever_you_draw():
    eng = game()
    teferi = card(eng, "Teferi, Temporal Pilgrim")
    teferi.counters["loyalty"] = 3
    activate(eng, teferi, 0)  # 0: draw a card
    assert teferi.counters["loyalty"] == 4


# -- Satoru, the Infiltrator ----------------------------------------------------------------------------------------------

def _satoru_board():
    eng = game()
    card(eng, "Satoru, the Infiltrator", without=True)
    stack_library(eng, "p1", *[filler(eng, f"Lib{i}", "Creature", zone=Zone.LIBRARY) for i in range(3)])
    return eng


def test_satoru_draws_for_a_creature_put_onto_the_battlefield_without_being_cast():
    eng = _satoru_board()
    dead = card(eng, "Goblin Piker", zone=Zone.GRAVEYARD)
    spell = card(eng, "Zombify", zone=Zone.HAND)
    cast(eng, spell, targets=[dead])
    answer(eng)
    assert dead.zone == Zone.BATTLEFIELD and _hand(eng) == 1


def test_satoru_does_not_draw_for_a_creature_cast_with_mana():
    eng = _satoru_board()
    piker = card(eng, "Goblin Piker", zone=Zone.HAND)
    cast(eng, piker)
    assert piker.zone == Zone.BATTLEFIELD and _hand(eng) == 0


def test_satoru_draws_when_a_creature_is_cast_without_spending_mana():
    eng = _satoru_board()
    memnite = card(eng, "Memnite", zone=Zone.HAND)
    cast(eng, memnite, pool={})
    assert memnite.zone == Zone.BATTLEFIELD and _hand(eng) == 1


# -- Command Bridge -------------------------------------------------------------------------------------------------------

def _play_bridge(eng):
    from tests.support.deck_batch import main_phase
    bridge = card(eng, "Command Bridge", zone=Zone.HAND)
    main_phase(eng)
    eng.play_land(eng.state.player_by_id("p1"), bridge)
    eng.resolve_until_stable()
    return bridge


def test_command_bridge_is_sacrificed_without_an_untapped_permanent_to_tap():
    eng = game()
    bridge = _play_bridge(eng)
    answer(eng)
    assert bridge.zone == Zone.GRAVEYARD


def test_command_bridge_stays_when_you_tap_an_untapped_permanent():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    bridge = _play_bridge(eng)
    answer(eng)
    assert bridge.zone == Zone.BATTLEFIELD and bridge.tapped and bear.tapped


def test_command_bridge_is_sacrificed_when_you_decline_to_tap():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    bridge = _play_bridge(eng)
    answer(eng, pick=lambda choice: "decline")
    assert bridge.zone == Zone.GRAVEYARD and not bear.tapped


# -- Zirda, the Dawnwaker -------------------------------------------------------------------------------------------------

def test_zirda_discounts_other_abilities_by_two_but_never_below_one_mana_and_stops_a_blocker():
    eng = game()
    zirda = card(eng, "Zirda, the Dawnwaker")
    ability = zirda.activated_abilities[0]
    # {1}, {T}: a one-mana cost is unaffected by the floor (ruling 2020-04-17).
    assert eng._reduced_activation_mana(
        zirda, ability.cost.mana, ability.cost, activating_player_id="p1").converted_mana_cost == 1
    # Expedition Map's {2},{T}, Sacrifice: becomes {1}
    stack_library(eng, "p1", filler(eng, "L", "Land", zone=Zone.LIBRARY))
    gear = card(eng, "Expedition Map")
    gear_ability = gear.activated_abilities[0]
    reduced = eng._reduced_activation_mana(gear, gear_ability.cost.mana, gear_ability.cost, activating_player_id="p1")
    assert reduced.converted_mana_cost == 1
    # the printed {1} ability makes the creature unable to block this turn
    bear = filler(eng, "Wall", "Creature — Wall", player="p2", power=0, toughness=4)
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 1})
    activate(eng, zirda, 0, targets=[bear])
    assert zirda.tapped
    attacker = filler(eng, "Atk", "Creature", power=1, toughness=1)
    attack(eng, [attacker])
    assert not eng.can_block(eng.state.player_by_id("p2"), bear, attacker)
    other = filler(eng, "Other", "Creature", player="p2", power=0, toughness=4)
    assert eng.can_block(eng.state.player_by_id("p2"), other, attacker)


# -- Commit // Memory -----------------------------------------------------------------------------------------------------

def test_commit_puts_a_nonland_permanent_second_from_the_top_of_its_owners_library():
    eng = game()
    bear = filler(eng, "Their Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    spell = card(eng, "Commit // Memory", zone=Zone.HAND)
    cast(eng, spell, targets=[bear])
    library = eng.state.player_by_id("p2").library
    assert bear.zone == Zone.LIBRARY and library.index(bear) == len(library) - 2


def test_commit_pulls_a_spell_off_the_stack_into_the_library_without_resolving_it():
    eng = game()
    from tests.support.deck_batch import main_phase
    main_phase(eng)
    victim = filler(eng, "Victim", "Creature — Bear", power=2, toughness=2)
    piker = card(eng, "Lightning Bolt", player="p2", zone=Zone.HAND)
    p2 = eng.state.player_by_id("p2")
    p2.mana_pool.add_many(RICH)
    eng.cast_spell(p2, piker, targets=[victim])
    assert piker.zone == Zone.STACK
    commit = card(eng, "Commit // Memory", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, commit, targets=[piker])
    eng.resolve_until_stable()
    assert piker.zone == Zone.LIBRARY and victim.zone == Zone.BATTLEFIELD and victim.damage_marked == 0
    assert p2.library.index(piker) == len(p2.library) - 2


# -- Worldwalker Helm -----------------------------------------------------------------------------------------------------

def _named_artifact_tokens(eng, name="Treasure"):
    return [o for o in eng.state.battlefield if o.is_token and o.name == name and o.controller_id == "p1"]


def test_worldwalker_helm_adds_a_map_token_to_every_artifact_token_creation_but_not_creature_tokens():
    from mtg_analyzer.services.token_database import default_token_database
    eng = game()
    card(eng, "Worldwalker Helm")
    tokens = default_token_database()
    eng.rules.create_token("p1", tokens.get_token("Treasure"), 1)
    eng.resolve_until_stable()
    assert len(_named_artifact_tokens(eng, "Treasure")) == 1 and len(_named_artifact_tokens(eng, "Map")) == 1
    eng.rules.create_token("p1", tokens.get_token("Treasure"), 2)
    eng.resolve_until_stable()
    assert len(_named_artifact_tokens(eng, "Treasure")) == 3 and len(_named_artifact_tokens(eng, "Map")) == 2
    eng.rules.create_token("p1", tokens.get_token("Soldier"), 1)  # a non-artifact token: no Map
    eng.resolve_until_stable()
    assert len(_named_artifact_tokens(eng, "Map")) == 2


def test_worldwalker_helm_copies_an_artifact_token_and_the_copy_also_brings_a_map():
    from mtg_analyzer.services.token_database import default_token_database
    eng = game()
    helm = card(eng, "Worldwalker Helm")
    eng.rules.create_token("p1", default_token_database().get_token("Treasure"), 1)
    eng.resolve_until_stable()
    original = _named_artifact_tokens(eng)[0]
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 1, "C": 1})
    activate(eng, helm, 0, targets=[original])
    answer(eng)
    assert len(_named_artifact_tokens(eng, "Treasure")) == 2
    assert len(_named_artifact_tokens(eng, "Map")) == 2


# -- Lord of the Void -----------------------------------------------------------------------------------------------------

def test_lord_of_the_void_exiles_seven_and_puts_a_creature_from_among_them_under_your_control():
    eng = game()
    lord = card(eng, "Lord of the Void", without=True)
    lord.summoning_sick = False
    piker = filler(eng, "Piker", "Creature — Goblin", player="p2", power=2, toughness=1, zone=Zone.LIBRARY)
    spells = [filler(eng, f"Spell{i}", "Sorcery", player="p2", zone=Zone.LIBRARY) for i in range(6)]
    stack_library(eng, "p2", piker, *spells)
    before = len(eng.state.player_by_id("p2").library)
    attack(eng, [lord])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    answer(eng)
    assert piker.zone == Zone.BATTLEFIELD and piker.controller_id == "p1"
    assert len(eng.state.player_by_id("p2").library) == before - 7
    assert all(o.zone == Zone.EXILE for o in spells)


# -- Inventory Management -------------------------------------------------------------------------------------------------

def test_inventory_management_attaches_each_item_to_a_chosen_creature_or_skips_it():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    sword = filler(eng, "Sword", "Artifact — Equipment")
    aura = filler(eng, "Pacifism-ish", "Enchantment — Aura")
    aura.attached_to = None
    spell = card(eng, "Inventory Management", zone=Zone.HAND)
    cast(eng, spell)
    answer(eng)
    assert sword.attached_to == bear.instance_id
