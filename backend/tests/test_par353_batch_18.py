"""PAR-353 batch 18: hand-authored cards, each executed on the real engine with its real cached card.

RULE 601.3a (cast prohibitions), 603.2 (triggers), 605.1b (mana-triggered abilities), 508.1f (attack taps), 608.2 (resolution).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    activate, answer, attack, card, cast, enter, filler, game, main_phase, pick_label, put_on_battlefield, stack_library, step,
)


def _p(eng, pid="p1"):
    return eng.state.player_by_id(pid)


# -- Spectral Deluge ------------------------------------------------------------------------------------------------------

def test_spectral_deluge_bounces_opposing_creatures_up_to_island_count():
    eng = game()
    for _ in range(3):
        card(eng, "Island")
    small = filler(eng, "Small", player="p2", power=1, toughness=3)
    big = filler(eng, "Big", player="p2", power=1, toughness=4)
    mine = filler(eng, "Mine", power=1, toughness=1)
    cast(eng, card(eng, "Spectral Deluge", zone=Zone.HAND))
    assert small.zone == Zone.HAND and big.zone == Zone.BATTLEFIELD and mine.zone == Zone.BATTLEFIELD


# -- Permission Denied ----------------------------------------------------------------------------------------------------

def test_permission_denied_counters_noncreature_and_locks_noncreature_casts():
    eng = game()
    spell = card(eng, "Shock", player="p2", zone=Zone.HAND)
    p2 = _p(eng, "p2")
    p2.mana_pool.add_many({"R": 1})
    main_phase(eng)
    eng.cast_spell(p2, spell, targets=[_p(eng)])
    denied = card(eng, "Permission Denied", zone=Zone.HAND)
    p1 = _p(eng)
    p1.mana_pool.add_many({"W": 1, "U": 1})
    eng.cast_spell(p1, denied, targets=[spell])
    eng.resolve_until_stable()
    assert spell.zone == Zone.GRAVEYARD
    other = card(eng, "Shock", player="p2", zone=Zone.HAND)
    flash_creature = card(eng, "Spectral Sailor", player="p2", zone=Zone.HAND)  # flash: castable on p1's turn
    p2.mana_pool.add_many({"R": 2, "U": 2})
    p1.mana_pool.add_many({"R": 2})
    assert not eng.can_cast(p2, other)
    assert eng.can_cast(p2, flash_creature)  # only noncreature spells are barred
    assert eng.can_cast(p1, card(eng, "Shock", zone=Zone.HAND))  # the caster is not restricted


# -- Zhur-Taa Druid -------------------------------------------------------------------------------------------------------

def test_zhur_taa_druid_pings_each_opponent_when_tapped_for_mana():
    eng = game(players=3)
    druid = card(eng, "Zhur-Taa Druid")
    main_phase(eng)
    before = [_p(eng, pid).life for pid in ("p1", "p2", "p3")]
    eng.tap_for_mana(_p(eng), druid) if hasattr(eng, "tap_for_mana") else None
    eng.resolve_until_stable()
    after = [_p(eng, pid).life for pid in ("p1", "p2", "p3")]
    assert after == [before[0], before[1] - 1, before[2] - 1]


# -- Verity Circle --------------------------------------------------------------------------------------------------------

def test_verity_circle_draws_for_opposing_tap_but_not_for_declared_attackers():
    eng = game()
    card(eng, "Verity Circle")
    stack_library(eng, "p1", *[filler(eng, f"L{i}", zone=Zone.LIBRARY) for i in range(3)])
    victim = filler(eng, "Victim", player="p2", power=1, toughness=1)
    hand = len(_p(eng).hand)
    eng.rules.set_tapped(victim, True)
    eng.resolve_until_stable()
    answer(eng, pick_label("Yes", "yes", "Draw"))
    assert len(_p(eng).hand) == hand + 1


def test_verity_circle_ignores_attack_declaration_and_own_creatures():
    eng = game()
    card(eng, "Verity Circle")
    attacker = filler(eng, "Raider", player="p1", power=1, toughness=1)
    mine = filler(eng, "Mine", power=1, toughness=1)
    hand = len(_p(eng).hand)
    eng.rules.set_tapped(mine, True)  # my own creature: not "a creature an opponent controls"
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None and len(_p(eng).hand) == hand
    other = filler(eng, "Their Raider", player="p2", power=1, toughness=1)
    eng.state.active_player_index = 1
    attack(eng, [other])
    assert other.tapped
    answer(eng)
    assert len(_p(eng).hand) == hand  # the declaration tap is exempt (RULE 508.1f)


# -- Hydra Broodmaster ----------------------------------------------------------------------------------------------------

def test_hydra_broodmaster_makes_x_hydras_of_x_x_when_it_becomes_monstrous():
    eng = game()
    hydra = card(eng, "Hydra Broodmaster")
    p = _p(eng)
    p.mana_pool.add_many({"G": 7})
    main_phase(eng)
    eng.activate_ability(p, hydra, 0, x=3)
    eng.resolve_until_stable()
    assert hydra.is_monstrous and hydra.counters.get("+1/+1") == 3
    hydras = [o for o in eng.state.battlefield if o.name == "Hydra"]
    assert len(hydras) == 3 and all((o.power, o.toughness) == (3, 3) for o in hydras)


# -- Canopy Cover ---------------------------------------------------------------------------------------------------------

def test_canopy_cover_gives_hexproof_and_evasion_to_the_enchanted_creature_only():
    from mtg_analyzer.game import combat
    eng = game()
    host = filler(eng, "Host", "Creature — Bear", power=2, toughness=2)
    other = filler(eng, "Other", "Creature — Bear", power=2, toughness=2)
    ground = filler(eng, "Ground", "Creature — Bear", player="p2", power=1, toughness=1)
    flyer = filler(eng, "Flyer", "Creature — Bird", player="p2", power=1, toughness=1, keywords=["Flying"])
    aura = card(eng, "Canopy Cover")
    aura.attached_to = host.instance_id
    eng.recompute_continuous_effects()
    assert combat.has_hexproof(host) and not combat.has_hexproof(other)
    assert not combat.blocker_allowed(host, ground, eng.state) and combat.blocker_allowed(host, flyer, eng.state)
    assert combat.blocker_allowed(other, ground, eng.state)


# -- Braid of Fire --------------------------------------------------------------------------------------------------------

def _braid_upkeep(eng, pick=None):
    step(eng, "upkeep")
    answer(eng, pick)


def test_braid_of_fire_adds_red_per_age_counter_each_upkeep_and_is_sacrificed_when_declined():
    eng = game()
    braid = card(eng, "Braid of Fire")
    pool = _p(eng).mana_pool
    _braid_upkeep(eng, lambda c: "yes")
    assert braid.counters.get("age") == 1 and pool.to_dict().get("R") == 1
    _braid_upkeep(eng, lambda c: "yes")
    assert braid.counters.get("age") == 2 and braid.zone == Zone.BATTLEFIELD
    assert pool.to_dict().get("R", 0) >= 2
    _braid_upkeep(eng, lambda c: "decline")
    assert braid.zone == Zone.GRAVEYARD


# -- Screeching Scorchbeast -----------------------------------------------------------------------------------------------

def _zombies(eng):
    return [o for o in eng.state.battlefield if o.name == "Zombie Mutant"]


def test_scorchbeast_makes_one_zombie_per_nonland_card_milled_once_each_turn():
    eng = game(players=3)
    card(eng, "Screeching Scorchbeast")
    spells = [card(eng, "Goblin Piker", player="p2", zone=Zone.LIBRARY) for _ in range(3)]
    stack_library(eng, "p2", *spells)
    eng.rules.mill(eng.state.player_by_id("p2"), 3)  # three nonland cards milled at once: one trigger, three tokens
    eng.resolve_until_stable()
    answer(eng, lambda c: "do")
    zs = _zombies(eng)
    assert len(zs) == 3 and all((o.power, o.toughness) == (2, 2) and o.controller_id == "p1" for o in zs)
    more = [card(eng, "Goblin Piker", player="p3", zone=Zone.LIBRARY) for _ in range(2)]
    stack_library(eng, "p3", *more)
    eng.rules.mill(eng.state.player_by_id("p3"), 2)  # "do this only once each turn": nothing more this turn
    eng.resolve_until_stable()
    answer(eng, lambda c: "do")
    assert len(_zombies(eng)) == 3


def test_scorchbeast_declining_leaves_the_ability_available_and_lands_do_not_count():
    eng = game()
    card(eng, "Screeching Scorchbeast")
    stack_library(eng, "p2", card(eng, "Goblin Piker", player="p2", zone=Zone.LIBRARY))
    eng.rules.mill(eng.state.player_by_id("p2"), 1)
    eng.resolve_until_stable()
    answer(eng, lambda c: "decline")
    assert not _zombies(eng)
    stack_library(eng, "p2", card(eng, "Goblin Piker", player="p2", zone=Zone.LIBRARY))
    eng.rules.mill(eng.state.player_by_id("p2"), 1)
    eng.resolve_until_stable()
    answer(eng, lambda c: "do")
    assert len(_zombies(eng)) == 1
    eng.rules.mill(eng.state.player_by_id("p2"), 1)  # a Forest: no nonland card, no trigger
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None and len(_zombies(eng)) == 1


def test_scorchbeast_attack_gives_every_player_two_rad_counters():
    eng = game()
    beast = card(eng, "Screeching Scorchbeast")
    attack(eng, [beast])
    assert all(_p(eng, pid).counters.get("rad", 0) == 2 for pid in ("p1", "p2"))


# -- Archmage of Echoes ---------------------------------------------------------------------------------------------------

def test_archmage_of_echoes_copies_only_faerie_or_wizard_permanent_spells():
    eng = game()
    card(eng, "Archmage of Echoes")
    cast(eng, card(eng, "Goblin Piker", zone=Zone.HAND))  # neither Faerie nor Wizard
    assert len([o for o in eng.state.battlefield if o.name == "Goblin Piker"]) == 1
    cast(eng, card(eng, "Faerie Miscreant", zone=Zone.HAND))
    eng.resolve_until_stable()
    answer(eng)
    miscreants = [o for o in eng.state.battlefield if o.name == "Faerie Miscreant"]
    assert len(miscreants) == 2 and sum(1 for o in miscreants if o.is_token) == 1  # the copy is a token (RULE 707.10)


def test_archmage_of_echoes_ignores_a_faerie_instant():
    eng = game()
    card(eng, "Archmage of Echoes")
    spell = filler(eng, "Faerie Trick", "Instant — Faerie", mv=0, zone=Zone.HAND)
    cast(eng, spell)
    assert not [o for o in eng.state.stack] and spell.zone != Zone.BATTLEFIELD


# -- Chandra, Hope's Beacon -----------------------------------------------------------------------------------------------

def _loyalty_index(obj, loyalty_cost):
    return next(i for i, a in enumerate(obj.activated_abilities)
                if getattr(a.cost, "loyalty", None) == loyalty_cost)


def test_chandra_plus_one_exiles_five_and_lets_you_cast_only_instants_and_sorceries_from_them():
    eng = game()
    chandra = card(eng, "Chandra, Hope's Beacon")
    chandra.counters["loyalty"] = 5
    bolt = card(eng, "Lightning Bolt", zone=Zone.LIBRARY)
    piker = card(eng, "Goblin Piker", zone=Zone.LIBRARY)
    stack_library(eng, "p1", *[card(eng, "Forest", zone=Zone.LIBRARY) for _ in range(3)], piker, bolt)
    activate(eng, chandra, _loyalty_index(chandra, 1))
    assert bolt.zone == Zone.EXILE and piker.zone == Zone.EXILE
    p1 = _p(eng)
    p1.mana_pool.add_many({"R": 5, "G": 5})
    assert eng.can_cast(p1, bolt)  # an instant from among the exiled cards
    assert not eng.can_cast(p1, piker)  # a creature is not an instant or sorcery


# -- Minn, Wily Illusionist -----------------------------------------------------------------------------------------------

def test_minn_puts_a_permanent_up_to_the_dead_illusions_power_from_hand():
    eng = game()
    card(eng, "Minn, Wily Illusionist")
    illusion = filler(eng, "Phantom", "Creature — Illusion", power=3, toughness=1)
    cheap = filler(eng, "Cheap Bear", "Creature — Bear", mv=3, power=1, toughness=1, zone=Zone.HAND)
    pricey = filler(eng, "Pricey Bear", "Creature — Bear", mv=4, power=1, toughness=1, zone=Zone.HAND)
    eng.rules.destroy(illusion)
    eng.resolve_until_stable()
    answer(eng)
    assert cheap.zone == Zone.BATTLEFIELD and pricey.zone == Zone.HAND  # mana value 4 > power 3


def test_minn_ignores_a_dying_non_illusion():
    eng = game()
    card(eng, "Minn, Wily Illusionist")
    bear = filler(eng, "Bear", "Creature — Bear", power=3, toughness=1)
    spare = filler(eng, "Spare", "Creature — Bear", mv=1, power=1, toughness=1, zone=Zone.HAND)
    eng.rules.destroy(bear)
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None and spare.zone == Zone.HAND


# -- The Gitrog, Ravenous Ride --------------------------------------------------------------------------------------------

def test_gitrog_sacrifices_a_saddler_then_draws_and_puts_lands_by_its_power():
    eng = game()
    gitrog = card(eng, "The Gitrog, Ravenous Ride")
    rider = filler(eng, "Rider", "Creature — Bear", power=3, toughness=3)
    bystander = filler(eng, "Bystander", "Creature — Bear", power=5, toughness=5)
    gitrog.saddled_by = (eng.state.internal_turn.number, [rider.instance_id])
    gitrog.saddled_by_incarnations = {rider.instance_id: rider.zone_incarnation}
    lands = [card(eng, "Mountain", zone=Zone.HAND) for _ in range(4)]
    stack_library(eng, "p1", *[card(eng, "Forest", zone=Zone.LIBRARY) for _ in range(3)])
    attack(eng, [gitrog])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    seen = []

    def pick(choice):
        seen.append((choice["kind"], [o.get("label") for o in choice.get("options") or []]))
        if choice["kind"] in ("trigger_target", "composite_optional"):
            return "do" if choice["kind"] == "trigger_target" else "yes"
        return None

    answer(eng, pick)
    assert rider.zone == Zone.GRAVEYARD and bystander.zone == Zone.BATTLEFIELD, seen
    library_before = 13  # ten Forests plus the three stacked on top
    assert len(_p(eng).library) == library_before - 3  # X = the sacrificed creature's power: drew three
    lands_on_battlefield = [o for o in eng.state.battlefield if o.controller_id == "p1" and o.is_land and o.tapped]
    assert len(lands_on_battlefield) == 3, seen  # up to X = 3 lands, put onto the battlefield tapped (RULE 614.1c)
