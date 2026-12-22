"""PAR-353 batch 4: hand-authored cards, each executed on the real engine with its real cached card.

RULE 614 (replacement effects), 607.2a (linked exile), 608.2 (resolution), 602 (activation).
"""
from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, attack, card, cast, filler, game, main_phase, pick_label, put_on_battlefield, stack_library, step


# -- The Darkness Crystal -----------------------------------------------------------------------------------------------

def test_darkness_crystal_exiles_an_opponents_dying_creature_gains_life_and_returns_it_with_counters():
    eng = game()
    crystal = card(eng, "The Darkness Crystal")
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    p1 = eng.state.player_by_id("p1")
    eng.rules.destroy(victim)
    eng.resolve_until_stable()
    assert victim.zone == Zone.EXILE and p1.life == 22  # RULE 614.1a: exiled instead, with the life gain
    eng.rules.destroy(mine)
    assert mine.zone == Zone.GRAVEYARD and p1.life == 22  # only opponents' creatures
    p1.mana_pool.add_many(RICH)
    activate(eng, crystal, 0, targets=[victim])
    assert victim.zone == Zone.BATTLEFIELD and victim.controller_id == "p1" and victim.tapped
    assert victim.counters.get("+1/+1") == 2


def test_darkness_crystal_only_targets_cards_it_exiled_and_a_token_just_dies():
    from mtg_analyzer.game.targeting import TargetSpec, legal_targets
    eng = game()
    crystal = card(eng, "The Darkness Crystal")
    p1 = eng.state.player_by_id("p1")
    stranger = filler(eng, "Stranger", "Creature — Bear", player="p2", power=2, toughness=2)
    eng.rules.exile(stranger)  # exiled by something else: not "exiled with The Darkness Crystal" (RULE 607.2a)
    token = filler(eng, "Token", "Creature — Bear", player="p2", power=1, toughness=1)
    token.is_token = True
    eng.rules.destroy(token)
    assert p1.life == 20  # a token is not exiled by the replacement, so no life is gained
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    eng.rules.destroy(victim)
    legal = {o["instance_id"] for o in legal_targets(
        eng.state, "p1", TargetSpec(kind="creature_card_exiled_with_source"), source=crystal)}
    assert legal == {victim.instance_id}


# -- Ruthless Technomancer ----------------------------------------------------------------------------------------------

def test_ruthless_technomancer_sacrifices_a_creature_for_treasures_equal_to_its_power():
    eng = game()
    big = filler(eng, "Big", "Creature — Bear", power=3, toughness=3)
    put_on_battlefield(eng, "Ruthless Technomancer")
    answer(eng, pick_label("Yes", "Big"))
    answer(eng)
    treasures = [o for o in eng.state.battlefield if o.name == "Treasure"]
    assert big.zone == Zone.GRAVEYARD and len(treasures) == 3


def test_ruthless_technomancer_reanimates_power_x_or_less_for_x_artifacts_and_x_cant_be_zero():
    import pytest
    eng = game()
    tech = card(eng, "Ruthless Technomancer")
    small = filler(eng, "Small", "Creature — Bear", power=2, toughness=2, zone=Zone.GRAVEYARD)
    large = filler(eng, "Large", "Creature — Bear", power=4, toughness=4, zone=Zone.GRAVEYARD)
    arts = [filler(eng, f"Rock{i}", "Artifact") for i in range(2)]
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    main_phase(eng)
    with pytest.raises(ValueError):  # RULE 602.2b: X can't be 0
        eng.activate_ability(p1, tech, 0, targets=[small], x=0)
    assert small.zone == Zone.GRAVEYARD and all(a.zone == Zone.BATTLEFIELD for a in arts)
    with pytest.raises(ValueError):  # power 4 is above X = 2: not a legal target
        eng.activate_ability(p1, tech, 0, targets=[large], x=2)
    eng.activate_ability(p1, tech, 0, targets=[small], x=2)
    eng.resolve_until_stable()
    assert small.zone == Zone.BATTLEFIELD and large.zone == Zone.GRAVEYARD
    assert all(a.zone == Zone.GRAVEYARD for a in arts)


# -- Wild Magic Surge --------------------------------------------------------------------------------------------------

def test_wild_magic_surge_replaces_a_destroyed_permanent_with_one_sharing_a_type_rest_to_the_bottom():
    eng = game(library=0)
    foe = eng.state.player_by_id("p2")
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    land = card(eng, "Forest", player="p2", zone=Zone.LIBRARY)  # revealed first, not a creature: goes to the bottom
    spell = filler(eng, "Bolt", "Instant", player="p2", zone=Zone.LIBRARY)  # not a permanent card
    bear = filler(eng, "NewBear", "Creature — Bear", player="p2", power=3, toughness=3, zone=Zone.LIBRARY)
    stack_library(eng, "p2", bear, spell, land)  # the last listed is on top
    surge = card(eng, "Wild Magic Surge", zone=Zone.HAND)
    cast(eng, surge, targets=[victim])
    assert victim.zone == Zone.GRAVEYARD and bear.zone == Zone.BATTLEFIELD and bear.controller_id == "p2"
    assert land.zone == Zone.LIBRARY and spell.zone == Zone.LIBRARY and land in foe.library[:2] and spell in foe.library[:2]


# -- Murkfiend Liege ---------------------------------------------------------------------------------------------------

def _into_turn_of(eng, player_id, limit=80):
    """Advance until the active player is ``player_id`` and its untap step has run."""
    for _ in range(limit):
        eng.advance_step()
        if eng.state.active_player.id == player_id and eng.state.current_step == "upkeep":
            return
    raise AssertionError("never reached the turn")


def test_murkfiend_liege_untaps_only_your_green_and_blue_creatures_in_an_opponents_untap_step():
    eng = game()
    card(eng, "Murkfiend Liege")
    green = filler(eng, "Green", "Creature — Bear", mv=1, power=2, toughness=2, mana_cost_string="{G}")
    blue = filler(eng, "Blue", "Creature — Bear", mv=1, power=2, toughness=2, mana_cost_string="{U}")
    red = filler(eng, "Red", "Creature — Bear", mv=1, power=2, toughness=2, mana_cost_string="{R}")
    for o in (green, blue, red):
        o.tapped = True
    eng.recompute_continuous_effects()
    assert (green.power, red.power) == (3, 2)  # the anthems: other green / blue creatures get +1/+1
    _into_turn_of(eng, "p2")
    assert not green.tapped and not blue.tapped and red.tapped  # RULE 502.3: a red creature stays tapped


# -- Ugin's Labyrinth --------------------------------------------------------------------------------------------------

def test_ugins_labyrinth_imprints_a_big_colorless_card_taps_for_two_and_returns_it():
    eng = game()
    p1 = eng.state.player_by_id("p1")
    titan = filler(eng, "Titan", "Creature — Eldrazi", mv=8, power=10, toughness=10, zone=Zone.HAND)
    small = filler(eng, "Small", "Creature — Eldrazi", mv=3, power=3, toughness=3, zone=Zone.HAND)
    colored = filler(eng, "Colored", "Creature — Bear", mv=8, power=3, toughness=3, zone=Zone.HAND, mana_cost_string="{6}{G}{G}")
    land = put_on_battlefield(eng, "Ugin's Labyrinth")
    pending = eng.state.pending_choice
    offered = {str(o.get("label")) for o in pending["options"]}
    assert not any("Small" in label or "Colored" in label for label in offered)  # only a colorless card of MV 7+
    answer(eng, pick_label("Titan"))
    assert titan.zone == Zone.EXILE
    eng.tap_for_mana(p1, land)
    assert p1.mana_pool.total() == 2  # a card is exiled with it: {C}{C} instead of {C}
    land.tapped = False
    activate(eng, land, 0)
    assert titan.zone == Zone.HAND


# -- Court of Cunning --------------------------------------------------------------------------------------------------

def test_court_of_cunning_mills_two_each_or_ten_each_while_you_are_the_monarch():
    for monarch, milled in (("p2", 2), ("p1", 10)):
        eng = game(library=15)
        card(eng, "Court of Cunning")
        eng.state.monarch_id = monarch
        step(eng, "upkeep")
        eng.resolve_pending_choice("p1")  # "any number of target players": both of us ...
        eng.resolve_pending_choice("p2")  # ... and the opponent
        eng.resolve_until_stable()
        for pid in ("p1", "p2"):
            assert len(eng.state.player_by_id(pid).graveyard) == milled  # RULE 726.1: ten while monarch, else two


# -- Fated Firepower ---------------------------------------------------------------------------------------------------

def test_fated_firepower_adds_its_fire_counters_to_your_damage_against_opponents_only():
    eng = game()
    firepower = card(eng, "Fated Firepower")
    firepower.counters["fire"] = 3
    foe = eng.state.player_by_id("p2")
    me = eng.state.player_by_id("p1")
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=9)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=9)
    bolt = card(eng, "Lightning Bolt", zone=Zone.HAND)
    cast(eng, bolt, targets=[foe])
    assert foe.life == 20 - (3 + 3)  # Bolt's 3 plus three fire counters
    bolt2 = card(eng, "Lightning Bolt", zone=Zone.HAND)
    cast(eng, bolt2, targets=[theirs])
    assert theirs.damage_marked == 6  # a permanent an opponent controls is covered too
    bolt3 = card(eng, "Lightning Bolt", zone=Zone.HAND)
    cast(eng, bolt3, targets=[mine])
    assert mine.damage_marked == 3  # your own permanent: no bonus
    opp_bolt = card(eng, "Lightning Bolt", player="p2", zone=Zone.HAND)
    cast(eng, opp_bolt, targets=[me])
    assert me.life == 17  # an opponent's source is not "a source you control"


def test_fated_firepower_enters_with_x_fire_counters():
    eng = game()
    firepower = card(eng, "Fated Firepower", zone=Zone.HAND)
    cast(eng, firepower, x=2)
    assert firepower.zone == Zone.BATTLEFIELD and firepower.counters.get("fire") == 2


# -- Twilight Diviner --------------------------------------------------------------------------------------------------

def test_twilight_diviner_copies_a_creature_that_entered_from_a_graveyard_once_each_turn():
    eng = game()
    card(eng, "Twilight Diviner")
    zombie = filler(eng, "Zombie", "Creature — Zombie", power=2, toughness=2, zone=Zone.GRAVEYARD)
    ogre = filler(eng, "Ogre", "Creature — Ogre", power=3, toughness=3, zone=Zone.GRAVEYARD)
    cast(eng, card(eng, "Reanimate", zone=Zone.HAND), targets=[zombie])
    answer(eng)
    copies = [o for o in eng.state.battlefield if o.name == "Zombie"]
    assert len(copies) == 2 and any(o.is_token for o in copies)  # a token copy of the creature that came back
    cast(eng, card(eng, "Reanimate", zone=Zone.HAND), targets=[ogre])
    answer(eng)
    assert len([o for o in eng.state.battlefield if o.name == "Ogre"]) == 1  # RULE 603.2i: once each turn


# -- Repulsive Mutation ------------------------------------------------------------------------------------------------

def test_repulsive_mutation_counts_its_own_counters_in_the_payment_the_spells_controller_must_make():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    p2 = eng.state.player_by_id("p2")
    bolt = card(eng, "Lightning Bolt", player="p2", zone=Zone.HAND)
    main_phase(eng)
    p2.mana_pool.add_many({"R": 1})
    eng.cast_spell(p2, bolt, targets=[bear])
    mutation = card(eng, "Repulsive Mutation", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, mutation, targets=[bear, bolt], target_groups=[[bear], [bolt]], x=2)
    p2.mana_pool.add_many({"C": 3})  # one short of {4}: the 2/2 bear became a 4/4 before the payment is measured
    eng.resolve_until_stable()
    assert bear.counters.get("+1/+1") == 2
    answer(eng, pick_label("Pay", "Bezahlen", "pay"))
    eng.resolve_until_stable()
    assert bolt.zone == Zone.GRAVEYARD  # {4} could not be paid with 3 mana, so the Bolt is countered
