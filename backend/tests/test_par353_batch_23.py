"""PAR-353 batch 23: hand-authored cards, each executed on the real engine with its real cached card.

RULE 701.8 (destroy), 606 (loyalty abilities), 608.2 (resolution), 603 (triggers), 508.1 (attackers).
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


def _loyalty_index(obj, loyalty_cost):
    return next(i for i, a in enumerate(obj.activated_abilities) if getattr(a.cost, "loyalty", None) == loyalty_cost)


# -- Elspeth Tirel ---------------------------------------------------------------------------------------------------

def test_elspeth_tirel_minus_five_destroys_everything_but_lands_tokens_and_herself():
    eng = game()
    elspeth = card(eng, "Elspeth Tirel")
    elspeth.counters["loyalty"] = 7
    land = filler(eng, "Home", "Land")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    rock = filler(eng, "Rock", "Artifact")
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    token = filler(eng, "Token", "Creature — Bear", power=1, toughness=1)
    token.is_token = True
    activate(eng, elspeth, _loyalty_index(elspeth, -5))
    assert bear.zone == Zone.GRAVEYARD and rock.zone == Zone.GRAVEYARD and theirs.zone == Zone.GRAVEYARD
    assert land.zone == Zone.BATTLEFIELD and token.zone == Zone.BATTLEFIELD
    assert elspeth.zone == Zone.BATTLEFIELD


# -- Contest of Claws ------------------------------------------------------------------------------------------------

def _claws_board(victim_toughness, power=5):
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=power, toughness=5)
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=1, toughness=victim_toughness)
    hit = filler(eng, "Hit", "Creature — Bear", mv=2, power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", hit)
    spell = card(eng, "Contest of Claws", zone=Zone.HAND)
    return eng, mine, victim, hit, spell


def test_contest_of_claws_discovers_for_the_excess_damage():
    eng, mine, victim, hit, spell = _claws_board(victim_toughness=2)
    cast(eng, spell, targets=[mine, victim])
    answer(eng)
    assert victim.zone == Zone.GRAVEYARD and mine.damage_marked == 0
    # excess = 5 - 2 = 3: discover 3 found the mana value 2 Bear (cast for free or into hand)
    assert hit.zone in (Zone.HAND, Zone.BATTLEFIELD, Zone.STACK)


def test_contest_of_claws_without_excess_does_not_discover():
    eng, mine, victim, hit, spell = _claws_board(victim_toughness=5)
    cast(eng, spell, targets=[mine, victim])
    answer(eng)
    assert victim.zone == Zone.GRAVEYARD
    assert hit.zone == Zone.LIBRARY


# -- Mandate of Abaddon ----------------------------------------------------------------------------------------------

def test_mandate_of_abaddon_destroys_every_creature_with_power_below_the_targets():
    eng = game()
    big = filler(eng, "Big", "Creature — Giant", power=4, toughness=4)
    small = filler(eng, "Small", "Creature — Bear", power=3, toughness=3)
    equal = filler(eng, "Equal", "Creature — Giant", player="p2", power=4, toughness=4)
    bigger = filler(eng, "Bigger", "Creature — Giant", player="p2", power=5, toughness=5)
    tiny = filler(eng, "Tiny", "Creature — Bear", player="p2", power=1, toughness=1)
    spell = card(eng, "Mandate of Abaddon", zone=Zone.HAND)
    cast(eng, spell, targets=[big])
    assert small.zone == Zone.GRAVEYARD and tiny.zone == Zone.GRAVEYARD
    assert big.zone == Zone.BATTLEFIELD and equal.zone == Zone.BATTLEFIELD and bigger.zone == Zone.BATTLEFIELD


def test_mandate_of_abaddon_only_targets_a_creature_you_control():
    eng = game()
    theirs = filler(eng, "Theirs", "Creature — Giant", player="p2", power=4, toughness=4)
    spell = card(eng, "Mandate of Abaddon", zone=Zone.HAND)
    with pytest.raises(Exception):
        cast(eng, spell, targets=[theirs])


# -- Ensnaring Bridge ------------------------------------------------------------------------------------------------

def test_ensnaring_bridge_limits_attackers_to_power_at_most_the_bridge_controllers_hand():
    eng = game()
    card(eng, "Ensnaring Bridge")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    ogre = filler(eng, "Ogre", "Creature — Ogre", power=3, toughness=3)
    for i in range(2):
        filler(eng, f"Card{i}", "Instant", zone=Zone.HAND)
    eng.recompute_continuous_effects()
    me = _p(eng)
    assert eng._can_attack(me, bear) and not eng._can_attack(me, ogre)
    filler(eng, "Third", "Instant", zone=Zone.HAND)
    assert eng._can_attack(me, ogre)


def test_ensnaring_bridge_reads_its_controllers_hand_not_the_attackers():
    eng = game()
    card(eng, "Ensnaring Bridge", player="p2")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)  # p1's creature, p1's empty hand
    for i in range(2):
        filler(eng, f"Their{i}", "Instant", player="p2", zone=Zone.HAND)
    eng.recompute_continuous_effects()
    assert eng._can_attack(_p(eng), bear)
    filler(eng, "Big", "Creature — Ogre", power=3, toughness=3)
    eng.recompute_continuous_effects()
    assert not eng._can_attack(_p(eng), eng.state.battlefield[-1])


# -- Izzet Generatorium ----------------------------------------------------------------------------------------------

def test_izzet_generatorium_adds_one_to_every_energy_you_get_but_not_an_opponents():
    eng = game()
    card(eng, "Izzet Generatorium")
    eng.rules.add_player_counters(_p(eng), 2, "energy")
    eng.rules.add_player_counters(_p(eng, "p2"), 2, "energy")
    eng.rules.add_player_counters(_p(eng), 1, "poison")
    assert _p(eng).counters["energy"] == 3  # 2 plus 1
    assert _p(eng, "p2").counters["energy"] == 2
    assert _p(eng).poison == 1  # only {E}, not other counters


def test_izzet_generatorium_draws_only_after_four_or_more_energy_paid_or_lost_this_turn():
    eng = game()
    gen = card(eng, "Izzet Generatorium")
    _p(eng).counters["energy"] = 10
    main_phase(eng)
    hand = len(_p(eng).hand)
    with pytest.raises(Exception):
        eng.activate_ability(_p(eng), gen, 0)
    eng.rules.add_player_counters(_p(eng), -3, "energy")
    with pytest.raises(Exception):
        eng.activate_ability(_p(eng), gen, 0)
    eng.rules.add_player_counters(_p(eng), -1, "energy")  # 3 + 1 = 4 this turn
    activate(eng, gen, 0)
    assert len(_p(eng).hand) == hand + 1 and gen.tapped


# -- Cryptolith Fragment // Aurora of Emrakul ---------------------------------------------------------------------------

def test_cryptolith_fragment_mana_ability_makes_every_player_lose_a_life():
    eng = game()
    frag = card(eng, "Cryptolith Fragment // Aurora of Emrakul")
    frag.tapped = False
    life = (_p(eng).life, _p(eng, "p2").life)
    eng.tap_for_mana(_p(eng), frag)
    assert (_p(eng).life, _p(eng, "p2").life) == (life[0] - 1, life[1] - 1)


def _upkeep(eng):
    step(eng, "upkeep")
    answer(eng)


def test_cryptolith_fragment_transforms_only_when_each_player_has_ten_or_less_life():
    eng = game()
    frag = card(eng, "Cryptolith Fragment // Aurora of Emrakul")
    _p(eng).life, _p(eng, "p2").life = 10, 11
    _upkeep(eng)
    assert not frag.transformed
    _p(eng, "p2").life = 10
    _upkeep(eng)
    assert frag.transformed and frag.name == "Aurora of Emrakul"


def test_aurora_of_emrakul_drains_each_opponent_for_three_when_it_attacks():
    eng = game()
    frag = card(eng, "Cryptolith Fragment // Aurora of Emrakul")
    _p(eng).life = _p(eng, "p2").life = 10
    _upkeep(eng)
    assert frag.transformed
    frag.summoning_sick = False
    life = _p(eng, "p2").life
    attack(eng, [frag])
    assert _p(eng, "p2").life == life - 3


# -- Kruphix, God of Horizons ----------------------------------------------------------------------------------------

def test_kruphix_turns_unspent_mana_colorless_instead_of_losing_it_only_for_its_controller():
    eng = game()
    kruphix = card(eng, "Kruphix, God of Horizons")
    mine, theirs = _p(eng).mana_pool, _p(eng, "p2").mana_pool
    mine.add_many({"U": 2, "G": 1})
    theirs.add_many({"R": 2})
    eng.state.current_step = "main1"
    eng.advance_step()
    assert mine.total() == 3 and mine.to_dict().get("C") == 3 and not mine.to_dict().get("U")
    assert theirs.total() == 0
    assert kruphix.zone == Zone.BATTLEFIELD


# -- Brought Back ----------------------------------------------------------------------------------------------------

def _die(eng, obj):
    eng.state.announce_graveyard_arrivals()  # the watch must have seen the card on the battlefield first
    eng.rules.destroy(obj)
    eng.resolve_until_stable()
    eng.state.announce_graveyard_arrivals()  # the graveyard watch records where each arrival came from (RULE 603.2)


def test_brought_back_returns_only_permanent_cards_that_came_from_the_battlefield_this_turn_tapped():
    eng = game()
    eng.state.announce_graveyard_arrivals()  # baseline
    died = filler(eng, "Died", "Creature — Bear", power=2, toughness=2)
    rock = filler(eng, "Rock", "Artifact")
    _die(eng, died)
    _die(eng, rock)
    discarded = filler(eng, "Discarded", "Creature — Bear", power=2, toughness=2, zone=Zone.HAND)
    eng.rules.put_into_graveyard(discarded)  # arrives from the hand, not the battlefield
    eng.state.announce_graveyard_arrivals()
    spell = card(eng, "Brought Back", zone=Zone.HAND)
    spec = spell.spell_effects[0].target_spec
    from mtg_analyzer.game import targeting
    legal = {o["instance_id"] for o in targeting.legal_targets(eng.state, "p1", spec, spell)}
    assert legal == {died.instance_id, rock.instance_id}  # not the card that came from the hand
    cast(eng, spell, targets=[died, rock])
    assert died.zone == Zone.BATTLEFIELD and rock.zone == Zone.BATTLEFIELD
    assert died.tapped and rock.tapped
    assert discarded.zone == Zone.GRAVEYARD


def test_brought_back_cannot_target_a_card_that_reached_the_graveyard_from_hand():
    from mtg_analyzer.game import targeting
    eng = game()
    eng.state.announce_graveyard_arrivals()  # baseline
    came_from_hand = filler(eng, "FromHand", "Creature — Bear", power=2, toughness=2, zone=Zone.HAND)
    died = filler(eng, "Died", "Creature — Bear", power=2, toughness=2)
    eng.state.announce_graveyard_arrivals()
    eng.rules.put_into_graveyard(came_from_hand)
    eng.state.announce_graveyard_arrivals()
    _die(eng, died)
    spell = card(eng, "Brought Back", zone=Zone.HAND)
    spec = spell.spell_effects[0].target_spec
    legal = {o["instance_id"] for o in targeting.legal_targets(eng.state, "p1", spec, spell)}
    assert legal == {died.instance_id}
