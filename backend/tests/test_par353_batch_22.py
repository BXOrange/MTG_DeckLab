"""PAR-353 batch 22: hand-authored cards, each executed on the real engine with its real cached card.

RULE 714 (Sagas), 603 (triggers), 406/404 (exile, graveyards).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    activate, answer, attack, card, cast, enter, filler, game, main_phase, named, pick_label, put_on_battlefield,
    stack_library, step,
)


def _p(eng, pid="p1"):
    return eng.state.player_by_id(pid)


def _lore(eng, saga):
    eng.rules.add_counters(saga, 1, "lore")
    eng.resolve_until_stable()


# -- Phyrexian Scriptures ---------------------------------------------------------------------------------------------

def test_phyrexian_scriptures_chapter_three_exiles_only_opponents_graveyards():
    eng = game()
    mine = filler(eng, "Mine", "Creature", zone=Zone.GRAVEYARD)
    theirs = filler(eng, "Theirs", "Creature", player="p2", zone=Zone.GRAVEYARD)
    saga = card(eng, "Phyrexian Scriptures", zone=Zone.HAND)
    cast(eng, saga)
    answer(eng)
    for _ in range(2):
        _lore(eng, saga)
        answer(eng)
    assert theirs.zone == Zone.EXILE and mine.zone == Zone.GRAVEYARD


def _hit_player(eng, creature):
    attack(eng, [creature])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()


# -- Cartographer's Hawk ----------------------------------------------------------------------------------------------

def _hawk_board(their_lands, my_lands):
    eng = game()
    hawk = card(eng, "Cartographer's Hawk")
    for i in range(their_lands):
        filler(eng, f"TheirLand{i}", "Land", player="p2")
    for i in range(my_lands):
        filler(eng, f"MyLand{i}", "Land")
    plains = card(eng, "Plains", zone=Zone.LIBRARY)
    return eng, hawk, plains


def test_cartographer_s_hawk_bounces_and_fetches_a_tapped_plains_when_the_victim_has_more_lands():
    eng, hawk, plains = _hawk_board(2, 1)
    _hit_player(eng, hawk)
    answer(eng)
    assert hawk.zone == Zone.HAND
    assert plains.zone == Zone.BATTLEFIELD and plains.tapped


def test_cartographer_s_hawk_may_decline_the_search_but_still_returns():
    eng, hawk, plains = _hawk_board(2, 1)
    _hit_player(eng, hawk)
    answer(eng, lambda c: "decline")
    assert hawk.zone == Zone.HAND and plains.zone == Zone.LIBRARY


def test_cartographer_s_hawk_does_nothing_when_the_victim_has_no_more_lands():
    eng, hawk, plains = _hawk_board(1, 1)
    _hit_player(eng, hawk)
    answer(eng)
    assert hawk.zone == Zone.BATTLEFIELD and plains.zone == Zone.LIBRARY


# -- Maximum Carnage --------------------------------------------------------------------------------------------------

def test_maximum_carnage_chapter_one_goads_every_creature_including_mine():
    from mtg_analyzer.game import combat
    eng = game()
    mine = filler(eng, "Mine", "Creature", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature", player="p2", power=2, toughness=2)
    saga = card(eng, "Maximum Carnage", zone=Zone.HAND)
    cast(eng, saga)
    answer(eng)
    assert combat.is_goaded(mine) and combat.is_goaded(theirs)
    assert "p1" in combat.goaders(theirs)


def test_maximum_carnage_chapters_two_and_three_add_mana_and_burn_each_opponent():
    eng = game()
    saga = card(eng, "Maximum Carnage", zone=Zone.HAND)
    cast(eng, saga)
    answer(eng)
    before = _p(eng).mana_pool.total()
    _lore(eng, saga)
    assert _p(eng).mana_pool.total() == before + 3
    _lore(eng, saga)
    assert _p(eng, "p2").life == 15


# -- Volcanic Vision --------------------------------------------------------------------------------------------------

def test_volcanic_vision_returns_the_card_burns_opponents_creatures_by_its_mana_value_and_exiles_itself():
    eng = game()
    spell = filler(eng, "Big Spell", "Sorcery", mv=3, zone=Zone.GRAVEYARD)
    small = filler(eng, "Theirs Small", "Creature", player="p2", power=1, toughness=3)
    big = filler(eng, "Theirs Big", "Creature", player="p2", power=2, toughness=4)
    mine = filler(eng, "Mine", "Creature", power=1, toughness=1)
    vision = card(eng, "Volcanic Vision", zone=Zone.HAND)
    cast(eng, vision, targets=[spell])
    answer(eng)
    eng.recompute_continuous_effects()
    assert spell.zone == Zone.HAND
    assert small.zone == Zone.GRAVEYARD and big.zone == Zone.BATTLEFIELD and big.damage_marked == 3
    assert mine.zone == Zone.BATTLEFIELD and not mine.damage_marked
    assert vision.zone == Zone.EXILE


# -- Indomitable Might ------------------------------------------------------------------------------------------------

def test_indomitable_might_gives_only_its_host_the_blocked_damage_assignment_and_pump():
    eng = game()
    host = filler(eng, "Host", "Creature", power=1, toughness=1)
    other = filler(eng, "Other", "Creature", power=1, toughness=1)
    blocker = filler(eng, "Wall", "Creature", player="p2", power=0, toughness=9)
    aura = card(eng, "Indomitable Might", zone=Zone.HAND)
    cast(eng, aura, targets=[host])
    eng.recompute_continuous_effects()
    assert (host.power, host.toughness) == (4, 4) and (other.power, other.toughness) == (1, 1)
    host.attacking = True
    host.combat_defender = {"kind": "player", "id": "p2"}
    host.blocked_by = [blocker.instance_id]
    eng._deal_combat_damage_step(first_strike_step=False)
    assert _p(eng, "p2").life == 16 and blocker.damage_marked == 0


# -- Slinn Voda, the Rising Deep --------------------------------------------------------------------------------------

def _slinn_board():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Their Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    kraken = filler(eng, "Kraken", "Creature — Kraken", player="p2", power=2, toughness=2)
    fish = filler(eng, "Fish", "Creature — Merfolk", power=1, toughness=1)
    return eng, bear, theirs, kraken, fish


def test_slinn_voda_kicked_bounces_every_creature_except_the_five_types():
    eng, bear, theirs, kraken, fish = _slinn_board()
    slinn = card(eng, "Slinn Voda, the Rising Deep", zone=Zone.HAND)
    cast(eng, slinn, kicked=1)
    assert bear.zone == Zone.HAND and theirs.zone == Zone.HAND  # to their owners' hands
    assert kraken.zone == Zone.BATTLEFIELD and fish.zone == Zone.BATTLEFIELD
    assert slinn.zone == Zone.BATTLEFIELD  # a Leviathan itself


def test_slinn_voda_unkicked_does_nothing():
    eng, bear, theirs, kraken, fish = _slinn_board()
    slinn = card(eng, "Slinn Voda, the Rising Deep", zone=Zone.HAND)
    cast(eng, slinn, kicked=0)
    assert bear.zone == Zone.BATTLEFIELD and theirs.zone == Zone.BATTLEFIELD


# -- Breeches, Brazen Plunderer ---------------------------------------------------------------------------------------


def test_breeches_noncombat_pirate_damage_exiles_each_damaged_opponents_top_card_once():
    eng = game(players=3)
    breeches = card(eng, "Breeches, Brazen Plunderer")
    pirate = filler(eng, "Pirate", "Creature — Pirate", power=1, toughness=1)
    tops = {pid: _p(eng, pid).library[-1] for pid in ("p2", "p3")}
    untouched = _p(eng, "p1").library[-1]
    with eng.state.simultaneous():  # two Pirates, one batch: one trigger, one exile per opponent (RULE 603.2c)
        eng.rules.deal_damage(_p(eng, "p2"), 1, source=breeches)
        eng.rules.deal_damage(_p(eng, "p2"), 1, source=pirate)
        eng.rules.deal_damage(_p(eng, "p3"), 1, source=pirate)
    eng.resolve_until_stable()
    for top in tops.values():
        assert top.zone == Zone.EXILE and top.instance_id in eng.state.temp_play_permissions
    assert untouched.zone == Zone.LIBRARY
    assert len(_p(eng, "p2").library) == 9 and len(_p(eng, "p3").library) == 9
    assert all(t.instance_id in eng.state.mana_wildcard_permission for t in tops.values())


def test_breeches_ignores_damage_from_non_pirates_and_to_its_controller():
    eng = game()
    breeches = card(eng, "Breeches, Brazen Plunderer")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    top = _p(eng, "p2").library[-1]
    eng.rules.deal_damage(_p(eng, "p2"), 1, source=bear)
    eng.rules.deal_damage(_p(eng, "p1"), 1, source=breeches)
    eng.resolve_until_stable()
    assert top.zone == Zone.LIBRARY


def test_breeches_combat_damage_exiles_the_damaged_opponents_top_card():
    eng = game()
    breeches = card(eng, "Breeches, Brazen Plunderer")
    top = _p(eng, "p2").library[-1]
    _hit_player(eng, breeches)
    assert top.zone == Zone.EXILE and top.instance_id in eng.state.temp_play_permissions


# -- Trenzalore Clocktower --------------------------------------------------------------------------------------------

def _clocktower(time_counters=12, lord=True):
    eng = game()
    tower = card(eng, "Trenzalore Clocktower")
    tower.counters["time"] = time_counters
    if lord:
        filler(eng, "The Doctor", "Legendary Creature — Time Lord Doctor", power=2, toughness=2)
    return eng, tower


def test_trenzalore_clocktower_taps_for_blue_and_gains_a_time_counter():
    eng, tower = _clocktower(time_counters=0, lord=False)
    eng.tap_for_mana(_p(eng), tower)
    assert tower.counters.get("time") == 1 and tower.tapped
    assert _p(eng).mana_pool.total() == 1


def test_trenzalore_clocktower_wheels_hand_and_graveyard_and_exiles_itself():
    eng, tower = _clocktower()
    hand = [filler(eng, f"H{i}", "Instant", zone=Zone.HAND) for i in range(2)]
    grave = filler(eng, "G", "Instant", zone=Zone.GRAVEYARD)
    _p(eng).mana_pool.add_many({"U": 1, "C": 1})
    activate(eng, tower, 0)
    assert tower.zone == Zone.EXILE
    assert len(_p(eng).hand) == 7 and not _p(eng).graveyard  # seven fresh cards; the old hand and graveyard were shuffled in
    assert len(_p(eng).library) == 10 + len(hand) + 1 - 7


def test_trenzalore_clocktower_is_unavailable_without_a_time_lord_or_twelve_counters():
    for counters, lord in ((12, False), (11, True)):
        eng, tower = _clocktower(counters, lord)
        _p(eng).mana_pool.add_many({"U": 1, "C": 1})
        before = len(_p(eng).hand)
        try:
            activate(eng, tower, 0)
        except Exception:
            pass
        assert tower.zone == Zone.BATTLEFIELD and len(_p(eng).hand) == before


# -- Mm'menon, the Right Hand -----------------------------------------------------------------------------------------

def _menon_board():
    eng = game()
    card(eng, "Mm'menon, the Right Hand")
    rock = filler(eng, "Rock", "Artifact")
    eng.recompute_continuous_effects()
    return eng, rock


def test_mm_menon_artifacts_tap_for_blue_that_only_pays_for_spells_cast_from_outside_the_hand():
    eng, rock = _menon_board()
    top = filler(eng, "Top Gadget", "Artifact", mv=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    in_hand = filler(eng, "Hand Gadget", "Artifact", mv=1, zone=Zone.HAND)
    main_phase(eng)
    eng.tap_for_mana(_p(eng), rock)
    assert _p(eng).mana_pool.total() == 1
    with pytest.raises(Exception):
        eng.cast_spell(_p(eng), in_hand)  # the restricted mana cannot pay for a spell cast from hand
    assert in_hand.zone == Zone.HAND
    eng.cast_spell(_p(eng), top)
    eng.resolve_until_stable()
    assert top.zone == Zone.BATTLEFIELD  # cast from the top of the library with that mana (RULE 601.2a)


# -- Sylvan Offering --------------------------------------------------------------------------------------------------

def test_sylvan_offering_gives_you_and_the_chosen_opponent_an_x_x_treefolk_and_x_elf_warriors():
    eng = game(players=3)
    offering = card(eng, "Sylvan Offering", zone=Zone.HAND)
    main_phase(eng)
    _p(eng).mana_pool.add_many({"G": 1, "C": 3})
    eng.cast_spell(_p(eng), offering, x=3)
    eng.resolve_until_stable()
    answer(eng, lambda c: "p2", limit=1)  # first clause: the opponent is p2
    answer(eng, lambda c: "p3", limit=1)  # second clause: a different one, p3
    eng.recompute_continuous_effects()
    trees = [o for o in eng.state.battlefield if "Treefolk" in o.name]
    assert sorted((o.controller_id, o.power, o.toughness) for o in trees) == [("p1", 3, 3), ("p2", 3, 3)]
    elves = [o for o in eng.state.battlefield if "Elf" in o.name]
    assert sorted(o.controller_id for o in elves) == ["p1"] * 3 + ["p3"] * 3
    assert all((o.power, o.toughness) == (1, 1) for o in elves)


# -- Outrageous Robbery -----------------------------------------------------------------------------------------------

def test_outrageous_robbery_exiles_x_cards_face_down_and_lets_you_play_them_with_any_type_of_mana():
    eng = game()
    gadget = filler(eng, "Gadget", "Artifact", player="p2", mv=2, zone=Zone.LIBRARY)
    land = filler(eng, "Their Land", "Land", player="p2", zone=Zone.LIBRARY)
    stack_library(eng, "p2", gadget, land)  # the land ends up on top
    below = _p(eng, "p2").library[-3]
    robbery = card(eng, "Outrageous Robbery", zone=Zone.HAND)
    main_phase(eng)
    _p(eng).mana_pool.add_many({"B": 2, "C": 2})
    eng.cast_spell(_p(eng), robbery, targets=[_p(eng, "p2")], x=2)
    eng.resolve_until_stable()
    answer(eng)
    assert land.zone == Zone.EXILE and gadget.zone == Zone.EXILE and land.face_down_in_exile and gadget.face_down_in_exile
    assert below.zone == Zone.LIBRARY and len(_p(eng, "p2").library) == 10
    # for as long as they remain exiled (a standing window), they are playable by the caster
    assert land.instance_id in eng.state.temp_play_permissions and gadget.instance_id in eng.state.temp_play_permissions
    assert gadget.instance_id in eng.state.mana_wildcard_permission


# -- Back in Town -----------------------------------------------------------------------------------------------------

def test_back_in_town_returns_exactly_x_target_outlaw_creature_cards():
    eng = game()
    pirate = filler(eng, "Pirate", "Creature — Human Pirate", power=1, toughness=1, zone=Zone.GRAVEYARD)
    rogue = filler(eng, "Rogue", "Creature — Elf Rogue", power=1, toughness=1, zone=Zone.GRAVEYARD)
    third = filler(eng, "Warlock", "Creature — Human Warlock", power=1, toughness=1, zone=Zone.GRAVEYARD)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2, zone=Zone.GRAVEYARD)
    back = card(eng, "Back in Town", zone=Zone.HAND)
    cast(eng, back, targets=[pirate, rogue], x=2)
    answer(eng)
    assert pirate.zone == Zone.BATTLEFIELD and rogue.zone == Zone.BATTLEFIELD
    assert third.zone == Zone.GRAVEYARD and bear.zone == Zone.GRAVEYARD


def test_back_in_town_cannot_target_a_non_outlaw():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2, zone=Zone.GRAVEYARD)
    back = card(eng, "Back in Town", zone=Zone.HAND)
    with pytest.raises(Exception):
        cast(eng, back, targets=[bear], x=1)
    assert bear.zone == Zone.GRAVEYARD


# -- Spiteful Sliver --------------------------------------------------------------------------------------------------

def test_spiteful_sliver_slivers_pay_back_damage_to_a_chosen_player_but_other_creatures_do_not():
    eng = game()
    spite = card(eng, "Spiteful Sliver")
    other_sliver = filler(eng, "Other Sliver", "Creature — Sliver", power=1, toughness=9)
    bear = filler(eng, "Bear", "Creature — Bear", power=1, toughness=9)
    eng.recompute_continuous_effects()
    eng.rules.deal_damage(other_sliver, 3, source=bear)
    eng.resolve_until_stable()
    answer(eng, lambda c: "p2" if any(str(o["id"]) == "p2" for o in c.get("options") or []) else None)
    assert _p(eng, "p2").life == 17
    eng.rules.deal_damage(bear, 2, source=spite)
    eng.resolve_until_stable()
    assert _p(eng, "p2").life == 17
    eng.rules.deal_damage(spite, 2, source=bear)  # it grants itself the ability too
    eng.resolve_until_stable()
    answer(eng, lambda c: "p2" if any(str(o["id"]) == "p2" for o in c.get("options") or []) else None)
    assert _p(eng, "p2").life == 15


# -- Tale's End -------------------------------------------------------------------------------------------------------

def _on_stack(eng, name, type_line, player="p2"):
    extra = {"power": 1, "toughness": 1} if "Creature" in type_line else {}
    obj = filler(eng, name, type_line, player=player, mv=1, zone=Zone.HAND, **extra)
    main_phase(eng)
    _p(eng, player).mana_pool.add_many({"C": 3})
    eng.cast_spell(_p(eng, player), obj)
    return obj


def test_tales_end_counters_a_legendary_spell():
    eng = game()
    legend = _on_stack(eng, "Legend", "Legendary Creature — Bear", player="p1")
    tale = card(eng, "Tale's End", zone=Zone.HAND)
    cast(eng, tale, targets=[legend])
    assert legend.zone == Zone.GRAVEYARD  # countered (RULE 701.5), never resolved


def test_tales_end_cannot_target_a_nonlegendary_spell():
    eng = game()
    plain = _on_stack(eng, "Plain Trick", "Instant")
    tale = card(eng, "Tale's End", zone=Zone.HAND)
    with pytest.raises(Exception):
        cast(eng, tale, targets=[plain])
    assert tale.zone == Zone.HAND and plain in [i.obj for i in eng.state.stack]


def test_tales_end_counters_a_triggered_ability_on_the_stack():
    eng = game()
    land = filler(eng, "Land", type_line="Land", player="p2")
    bender = filler(eng, "Bender", power=1, toughness=1, player="p2")
    eng.rules.earthbend(land, 4, source=bender)
    eng.rules.destroy(land)  # the earthbend delayed return trigger goes on the stack
    eng.rules.put_triggers_on_stack()
    returning = eng.state.stack[-1]
    tale = card(eng, "Tale's End", zone=Zone.HAND)
    cast(eng, tale, targets=[returning])
    assert land.zone != Zone.BATTLEFIELD  # the return trigger was countered
