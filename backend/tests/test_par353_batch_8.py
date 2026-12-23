"""PAR-353 batch 8: hand-authored cards, each executed on the real engine with its real cached card.

RULE 603 (triggers), 608.2 (resolution), 510.2 (combat damage), 700.4 (dies), 301.5 (equipment).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    RICH, activate, answer, attack, card, cast, enter, filler, game, pick_label, put_on_battlefield, stack_library, step,
)


def _life(eng, pid):
    return eng.state.player_by_id(pid).life


def _hand(eng, pid="p1"):
    return len(eng.state.player_by_id(pid).hand)


def _combat_damage(eng):
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()


# -- Koma, World-Eater ----------------------------------------------------------------------------------------------------

def test_koma_makes_four_named_serpents_on_combat_damage_to_a_player():
    eng = game()
    koma = card(eng, "Koma, World-Eater")
    attack(eng, [koma])
    _combat_damage(eng)
    coils = [o for o in eng.state.battlefield if o.name == "Koma's Coil"]
    eng.recompute_continuous_effects()
    assert len(coils) == 4 and all((o.power, o.toughness) == (3, 3) for o in coils)


# -- Blade of the Bloodchief ----------------------------------------------------------------------------------------------

def _blade_board(host_type):
    eng = game()
    blade = card(eng, "Blade of the Bloodchief")
    host = filler(eng, "Host", host_type, power=2, toughness=2)
    blade.attached_to = host.instance_id
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=1, toughness=1)
    return eng, host, victim


def test_blade_of_the_bloodchief_puts_one_counter_on_a_plain_host_when_a_creature_dies():
    eng, host, victim = _blade_board("Creature — Bear")
    eng.rules.destroy(victim)
    eng.resolve_until_stable()
    assert host.counters.get("+1/+1") == 1


def test_blade_of_the_bloodchief_puts_two_counters_on_a_vampire_host():
    eng, host, victim = _blade_board("Creature — Vampire")
    eng.rules.destroy(victim)
    eng.resolve_until_stable()
    assert host.counters.get("+1/+1") == 2


# -- Pantlaza, Sun-Favored ------------------------------------------------------------------------------------------------

def _pantlaza_board():
    eng = game()
    pantlaza = card(eng, "Pantlaza, Sun-Favored")
    hit = filler(eng, "Cheap Hit", "Creature — Bear", mv=1, power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", hit)
    return eng, pantlaza, hit


def _decline_the_cast(choice):
    return "decline" if choice.get("kind") == "play_during_resolution" else None


def test_pantlaza_discovers_x_equal_to_the_entering_dinosaurs_toughness_and_takes_the_hit_to_hand():
    eng, pantlaza, hit = _pantlaza_board()
    rex = filler(eng, "Rex", "Creature — Dinosaur", power=1, toughness=2)
    big_hit = filler(eng, "Two Drop", "Creature — Bear", mv=2, power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", hit, big_hit)  # Two Drop on top: only a toughness-2 discover reaches it
    enter(eng, rex)
    answer(eng, pick=_decline_the_cast)
    assert big_hit in eng.state.player_by_id("p1").hand  # X = 2 (Rex's toughness), mana value 2 is a hit


def test_pantlaza_ignores_a_nondinosaur_entering():
    eng, pantlaza, hit = _pantlaza_board()
    bear = filler(eng, "Bear", "Creature — Bear", power=1, toughness=9)
    enter(eng, bear)
    assert eng.state.pending_choice is None and hit.zone == Zone.LIBRARY


def test_pantlaza_discovers_only_once_each_turn():
    eng, pantlaza, hit = _pantlaza_board()
    first = filler(eng, "Rex", "Creature — Dinosaur", power=1, toughness=2)
    enter(eng, first)
    answer(eng, pick=_decline_the_cast)
    assert hit in eng.state.player_by_id("p1").hand
    other = filler(eng, "Cheap Hit 2", "Creature — Bear", mv=1, power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", other)
    second = filler(eng, "Raptor", "Creature — Dinosaur", power=1, toughness=2)
    enter(eng, second)
    answer(eng)
    assert other.zone == Zone.LIBRARY  # the action was spent for this turn


# -- Starfall Invocation --------------------------------------------------------------------------------------------------

def _wrath_board():
    eng = game()
    mine = filler(eng, "My Bear", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Their Ogre", "Creature — Ogre", player="p2", power=3, toughness=3)
    return eng, mine, theirs


def test_starfall_invocation_with_the_gift_returns_one_of_your_creatures_and_the_opponent_draws():
    eng, mine, theirs = _wrath_board()
    spell = card(eng, "Starfall Invocation", zone=Zone.HAND)
    cast(eng, spell, gift_opponent_id="p2")
    answer(eng)
    assert mine.zone == Zone.BATTLEFIELD and mine.controller_id == "p1"
    assert theirs.zone == Zone.GRAVEYARD  # an opponent's creature is never in the returnable pool
    assert _hand(eng, "p2") == 1  # the gift: a card for the chosen opponent


def test_starfall_invocation_without_the_gift_just_destroys_every_creature():
    eng, mine, theirs = _wrath_board()
    spell = card(eng, "Starfall Invocation", zone=Zone.HAND)
    cast(eng, spell)
    answer(eng)
    assert mine.zone == Zone.GRAVEYARD and theirs.zone == Zone.GRAVEYARD and _hand(eng, "p2") == 0


# -- Final Showdown -------------------------------------------------------------------------------------------------------

_MODE_STRIP, _MODE_PROTECT, _MODE_WRATH = 0, 1, 2


def _showdown_board():
    eng = game()
    flier = filler(eng, "Flier", "Creature — Bird", power=2, toughness=2, keywords=["Flying"])
    theirs = filler(eng, "Their Ogre", "Creature — Ogre", player="p2", power=3, toughness=3)
    return eng, flier, theirs


def test_final_showdown_strips_abilities_only_from_creatures_present_when_it_resolves():
    from mtg_analyzer.game import combat
    eng, flier, theirs = _showdown_board()
    spell = card(eng, "Final Showdown", zone=Zone.HAND)
    cast(eng, spell, mode=[_MODE_STRIP])
    eng.recompute_continuous_effects()
    assert "flying" not in combat._obj_keywords(flier)
    late = filler(eng, "Late Flier", "Creature — Bird", power=1, toughness=1, keywords=["Flying"])
    eng.recompute_continuous_effects()
    assert "flying" in combat._obj_keywords(late)  # entered after resolution: not locked in (RULE 611.2c)


def test_final_showdown_protect_and_wrath_modes_resolve_in_printed_order_so_the_chosen_creature_survives():
    eng, flier, theirs = _showdown_board()
    spell = card(eng, "Final Showdown", zone=Zone.HAND)
    cast(eng, spell, mode=[_MODE_PROTECT, _MODE_WRATH])
    answer(eng, pick=pick_label("Flier"))
    assert flier.zone == Zone.BATTLEFIELD and theirs.zone == Zone.GRAVEYARD


def test_final_showdown_wrath_mode_costs_five_more_than_the_printed_w():
    eng, flier, theirs = _showdown_board()
    spell = card(eng, "Final Showdown", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    from tests.support.deck_batch import main_phase
    main_phase(eng)
    p1.mana_pool.add_many({"W": 3, "C": 2})  # {W} + {3}{W}{W} needs six mana: five is not enough
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell, mode=[_MODE_WRATH])
    assert spell.zone == Zone.HAND
    p1.mana_pool.add_many({"W": 1})
    eng.cast_spell(p1, spell, mode=[_MODE_WRATH])
    eng.resolve_until_stable()
    assert flier.zone == Zone.GRAVEYARD and theirs.zone == Zone.GRAVEYARD


# -- Gonti, Lord of Luxury ------------------------------------------------------------------------------------------------

def _gonti_board():
    eng = game()
    gonti = card(eng, "Gonti, Lord of Luxury", zone=Zone.HAND, without=True)
    top = [filler(eng, f"Top{i}", "Sorcery", player="p2", mv=2, zone=Zone.LIBRARY) for i in range(4)]
    deeper = filler(eng, "Deeper", "Sorcery", player="p2", mv=1, zone=Zone.LIBRARY)
    stack_library(eng, "p2", deeper, *reversed(top))  # Top0 is on top, Deeper is the fifth card
    return eng, gonti, top, deeper


def test_gonti_lord_of_luxury_exiles_one_of_the_top_four_face_down_and_bottoms_the_rest():
    eng, gonti, top, deeper = _gonti_board()
    cast(eng, gonti)
    answer(eng, pick=pick_label("Top2"))
    p2 = eng.state.player_by_id("p2")
    picked = top[2]
    assert picked.zone == Zone.EXILE and picked.face_down_in_exile and "p1" in picked.face_down_exile_viewers
    bottom = {o.name for o in p2.library[:3]}
    assert bottom == {"Top0", "Top1", "Top3"}  # index 0 is the bottom of the library
    assert p2.library[-1] is deeper  # the fifth card is now the top card of that library


def test_gonti_lord_of_luxury_lets_you_cast_the_exiled_card_with_mana_of_any_type():
    eng, gonti, top, deeper = _gonti_board()
    bolt = card(eng, "Lightning Bolt", player="p2", zone=Zone.LIBRARY)
    stack_library(eng, "p2", bolt)  # on top of the four fillers: now within the top four
    cast(eng, gonti)
    answer(eng, pick=pick_label("Lightning Bolt"))
    assert bolt.zone == Zone.EXILE
    p1 = eng.state.player_by_id("p1")
    from tests.support.deck_batch import main_phase
    main_phase(eng)
    p1.mana_pool.add_many({"G": 1})  # {R} paid with green: "mana of any type can be spent"
    eng.cast_spell(p1, bolt, targets=[eng.state.player_by_id("p2")])
    eng.resolve_until_stable()
    assert _life(eng, "p2") == 17 and bolt.zone == Zone.GRAVEYARD
    assert bolt.owner_id == "p2"


# -- Daretti, Scrap Savant ------------------------------------------------------------------------------------------------

_DARETTI_PLUS, _DARETTI_MINUS, _DARETTI_ULT = 0, 1, 2


def test_daretti_scrap_savant_plus_two_discards_up_to_two_then_draws_that_many():
    eng = game()
    daretti = card(eng, "Daretti, Scrap Savant")
    a = filler(eng, "A", "Sorcery", zone=Zone.HAND)
    b = filler(eng, "B", "Sorcery", zone=Zone.HAND)
    activate(eng, daretti, _DARETTI_PLUS)
    answer(eng)
    assert daretti.counters["loyalty"] == 5  # printed 3 + 2
    assert a.zone == Zone.GRAVEYARD and b.zone == Zone.GRAVEYARD  # discarded both ...
    assert _hand(eng) == 2  # ... and drew that many


def test_daretti_scrap_savant_minus_two_sacrifices_an_artifact_then_returns_the_targeted_one():
    eng = game()
    daretti = card(eng, "Daretti, Scrap Savant")
    rock = filler(eng, "Rock", "Artifact")
    dead = filler(eng, "Dead Gem", "Artifact", zone=Zone.GRAVEYARD)
    activate(eng, daretti, _DARETTI_MINUS, targets=[dead])
    answer(eng)
    assert rock.zone == Zone.GRAVEYARD and dead.zone == Zone.BATTLEFIELD


def test_daretti_scrap_savant_minus_two_returns_nothing_without_an_artifact_to_sacrifice():
    eng = game()
    daretti = card(eng, "Daretti, Scrap Savant")
    dead = filler(eng, "Dead Gem", "Artifact", zone=Zone.GRAVEYARD)
    activate(eng, daretti, _DARETTI_MINUS, targets=[dead])
    answer(eng)
    assert dead.zone == Zone.GRAVEYARD  # "if you do": no sacrifice, no return


def test_daretti_scrap_savant_emblem_returns_each_artifact_that_hits_the_graveyard_at_the_next_end_step():
    eng = game()
    daretti = card(eng, "Daretti, Scrap Savant")
    daretti.counters["loyalty"] = 10
    activate(eng, daretti, _DARETTI_ULT)
    rock = filler(eng, "Rock", "Artifact")
    eng.rules.destroy(rock)
    eng.resolve_until_stable()
    assert rock.zone == Zone.GRAVEYARD
    step(eng, "end")
    assert rock.zone == Zone.BATTLEFIELD


# -- Bow of Nylea ---------------------------------------------------------------------------------------------------------

_BOW_COUNTER, _BOW_DAMAGE, _BOW_LIFE, _BOW_BOTTOM = 0, 1, 2, 3


def _bow_activate(eng, bow, mode, targets=None):
    eng.state.player_by_id("p1").mana_pool.add_many({"G": 1, "C": 1})
    activate(eng, bow, 0, targets=targets, mode=mode)


def test_bow_of_nylea_gives_attacking_creatures_you_control_deathtouch():
    from mtg_analyzer.game import combat
    eng = game()
    card(eng, "Bow of Nylea")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    eng.recompute_continuous_effects()
    assert "deathtouch" not in combat._obj_keywords(bear)
    attack(eng, [bear])
    eng.recompute_continuous_effects()
    assert "deathtouch" in combat._obj_keywords(bear)


def test_bow_of_nylea_counter_mode_puts_a_plus_one_counter_on_the_target():
    eng = game()
    bow = card(eng, "Bow of Nylea")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    _bow_activate(eng, bow, _BOW_COUNTER, targets=[bear])
    assert bear.counters.get("+1/+1") == 1 and bow.tapped


def test_bow_of_nylea_damage_mode_only_targets_a_creature_with_flying():
    eng = game()
    bow = card(eng, "Bow of Nylea")
    flier = filler(eng, "Flier", "Creature — Bird", player="p2", power=1, toughness=2, keywords=["Flying"])
    ground = filler(eng, "Ground", "Creature — Bear", player="p2", power=1, toughness=2)
    with pytest.raises(Exception):
        _bow_activate(eng, bow, _BOW_DAMAGE, targets=[ground])
    assert ground.zone == Zone.BATTLEFIELD and not bow.tapped
    _bow_activate(eng, bow, _BOW_DAMAGE, targets=[flier])
    assert flier.zone == Zone.GRAVEYARD


def test_bow_of_nylea_life_mode_gains_three():
    eng = game()
    bow = card(eng, "Bow of Nylea")
    _bow_activate(eng, bow, _BOW_LIFE)
    assert _life(eng, "p1") == 23


def test_bow_of_nylea_bottom_mode_puts_cards_on_the_bottom_in_the_order_you_choose():
    eng = game()
    bow = card(eng, "Bow of Nylea")
    cards = [filler(eng, f"G{i}", "Sorcery", zone=Zone.GRAVEYARD) for i in range(3)]
    p1 = eng.state.player_by_id("p1")
    _bow_activate(eng, bow, _BOW_BOTTOM, targets=cards)
    assert all(c.zone == Zone.LIBRARY for c in cards)
    assert eng.state.pending_choice is not None  # RULE 401.4: the order is the player's to choose
    answer(eng, pick=pick_label("G2"))
    answer(eng, pick=pick_label("G0"))
    answer(eng)
    # chosen order G2, G0, G1 = topmost of the bottom pile first; library[0] is the very bottom card
    assert [o.name for o in p1.library[:3]] == ["G1", "G0", "G2"]


# -- Thieving Skydiver ----------------------------------------------------------------------------------------------------

def _skydiver_board():
    eng = game()
    sky = card(eng, "Thieving Skydiver", zone=Zone.HAND, without=True)
    return eng, sky


def test_thieving_skydiver_kicked_steals_an_artifact_with_mana_value_x_or_less_and_attaches_an_equipment():
    eng, sky = _skydiver_board()
    sword = filler(eng, "Their Sword", "Artifact — Equipment", player="p2", mv=2)
    big = filler(eng, "Their Big Rock", "Artifact", player="p2", mv=4)
    cast(eng, sky, kicked=1, kicker_x=2)
    answer(eng, pick=pick_label("Their Sword"))
    assert sword.controller_id == "p1" and sword.zone == Zone.BATTLEFIELD
    assert sky.zone == Zone.BATTLEFIELD and sword.attached_to == sky.instance_id
    assert big.controller_id == "p2"


def test_thieving_skydiver_cannot_target_an_artifact_above_the_kicker_x():
    eng, sky = _skydiver_board()
    big = filler(eng, "Their Big Rock", "Artifact", player="p2", mv=4)
    cast(eng, sky, kicked=1, kicker_x=2)
    assert eng.state.pending_choice is None  # no legal target (mana value 4 > X 2): the trigger is removed (RULE 603.3d)
    assert big.controller_id == "p2"


def test_thieving_skydiver_kicked_with_a_plain_artifact_just_takes_it():
    eng, sky = _skydiver_board()
    rock = filler(eng, "Their Rock", "Artifact", player="p2", mv=1)
    cast(eng, sky, kicked=1, kicker_x=1)
    answer(eng)
    assert rock.controller_id == "p1" and rock.attached_to is None


def test_thieving_skydiver_unkicked_has_no_trigger_and_no_target():
    eng, sky = _skydiver_board()
    rock = filler(eng, "Their Rock", "Artifact", player="p2", mv=1)
    cast(eng, sky)
    assert sky.zone == Zone.BATTLEFIELD and rock.controller_id == "p2" and eng.state.pending_choice is None


def test_thieving_skydiver_kicker_x_cannot_be_zero():
    eng, sky = _skydiver_board()
    p1 = eng.state.player_by_id("p1")
    from tests.support.deck_batch import main_phase
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    assert not eng.can_cast(p1, sky, kicked=1, kicker_x=0)
    assert eng.can_cast(p1, sky, kicked=1, kicker_x=1)


# -- Alexios, Deimos of Kosmos --------------------------------------------------------------------------------------------

def _upkeep_of(eng, player_id):
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id
    step(eng, "upkeep", player=player_id)


def test_alexios_goes_to_each_players_upkeep_untapped_hasty_and_one_counter_bigger():
    eng = game()
    alexios = card(eng, "Alexios, Deimos of Kosmos")
    alexios.tapped = True
    before = alexios.counters.get("+1/+1", 0)
    _upkeep_of(eng, "p2")
    assert alexios.controller_id == "p2" and not alexios.tapped
    assert alexios.counters.get("+1/+1", 0) == before + 1
    from mtg_analyzer.game import combat
    assert "haste" in combat._obj_keywords(alexios)
    _upkeep_of(eng, "p1")  # and back again at the owner's own upkeep
    assert alexios.controller_id == "p1" and alexios.counters.get("+1/+1", 0) == before + 2


def test_alexios_cannot_be_sacrificed_and_cannot_attack_its_owner():
    eng = game()
    alexios = card(eng, "Alexios, Deimos of Kosmos")
    _upkeep_of(eng, "p2")  # p2 now controls it; p1 owns it
    p2 = eng.state.player_by_id("p2")
    assert alexios not in eng.rules._sacrifice_candidates(p2, "creature")
    alexios.summoning_sick = False
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    with pytest.raises(ValueError):
        eng.declare_attackers(p2, [{"attacker": alexios, "defender": {"kind": "player", "player_id": "p1"}}])


# -- There and Back Again -------------------------------------------------------------------------------------------------

def test_there_and_back_again_chapters_and_smaugs_fourteen_treasures():
    eng = game()
    stack_library(eng, "p1", card(eng, "Mountain", zone=Zone.LIBRARY))
    card(eng, "Grizzly Bears", player="p2")
    saga = card(eng, "There and Back Again", zone=Zone.HAND)
    cast(eng, saga)
    answer(eng)
    eng.resolve_until_stable()
    assert saga.counters.get("lore") == 1
    eng.rules.add_counters(saga, 1, "lore", source=saga)  # chapter II: a Mountain from the library
    eng.resolve_until_stable()
    answer(eng)
    eng.resolve_until_stable()
    eng.rules.add_counters(saga, 1, "lore", source=saga)  # chapter III
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    smaug = next(o for o in eng.state.battlefield if o.name == "Smaug")
    assert (smaug.power, smaug.toughness) == (6, 6)
    from mtg_analyzer.game import combat
    assert {"flying", "haste"} <= set(combat._obj_keywords(smaug))
    assert any(o.name == "Mountain" for o in eng.state.battlefield)  # chapter II
    eng.rules.destroy(smaug)
    eng.resolve_until_stable()
    assert len([o for o in eng.state.battlefield if o.name == "Treasure"]) == 14


# -- Summon: Primal Odin --------------------------------------------------------------------------------------------------

def test_primal_odin_destroys_then_lends_a_lose_the_game_trigger_then_drains():
    eng = game()
    victim = card(eng, "Grizzly Bears", player="p2")
    odin = card(eng, "Summon: Primal Odin", zone=Zone.HAND)
    cast(eng, odin)
    answer(eng)
    eng.resolve_until_stable()
    assert victim.zone != Zone.BATTLEFIELD  # chapter I
    eng.rules.add_counters(odin, 1, "lore", source=odin)  # chapter II
    eng.resolve_until_stable()
    odin.summoning_sick = False
    odin.tapped = False
    attack(eng, [odin])
    _combat_damage(eng)
    assert eng.state.player_by_id("p2").has_lost and not eng.state.player_by_id("p1").has_lost
