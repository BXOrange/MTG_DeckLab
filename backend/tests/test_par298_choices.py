"""PAR-298 -- the "Wahl" family, played with real cached cards.

RULE 208.1: a power / toughness extreme over the battlefield's creatures; RULE 608.2d: a choice made as the spell
resolves and spelled inline ("of the creature type of your choice"); RULE 118.12: an opponent's pick between losing
life, sacrificing and discarding; RULE 701.20 / 706: a random card revealed from a hand; RULE 707.10c: a copy and
its optional new targets joined by "and".
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game import combat, static_conditions
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle import parse_oracle
from tests.support.card_cache import get_cached_card
from tests.support import star_trek
from tests.support.deck_batch import RICH, activate, main_phase, answer, card, cast, filler, game, put_on_battlefield, stack_library, step


@pytest.mark.parametrize("name", [
    "Triumph of Ferocity", "Triumph of Cruelty", "Abzan Beastmaster", "Wretched Banquet", "Extinction", "Wash Out",
    "Root Greevil", "Riptide Chronologist", "Thornplate Intimidator", "Starseer Mentor", "Perforating Artist",
    "Torment of Scarabs", "Goblin Secret Agent", "Singe-Mind Ogre", "Mica, Reader of Ruins",
    "Jeong Jeong, the Deserter", "Merfolk Spy", "Strength-Testing Hammer", "Tribal Unity", "Defensive Maneuvers",
])
def test_family_cards_are_modeled(name):
    assert parse_oracle(get_cached_card(name)).modeled


def test_odds_ends_stays_unmodeled_because_that_spell_is_its_target_not_a_trigger_event():
    # "counter target instant or sorcery spell. ... copy that spell": a trigger event cannot name the spell.
    assert not parse_oracle(get_cached_card("Odds // Ends")).modeled


@pytest.mark.parametrize("stat, extreme, holds_for", [
    ("power", "greatest", "big"), ("power", "least", "small"), ("toughness", "greatest", "tall"),
])
def test_creature_stat_extreme_holds_for_a_tied_or_sole_holder(stat, extreme, holds_for):
    eng = game()
    creatures = {
        "big": filler(eng, "Big", player="p1", power=5, toughness=1),
        "small": filler(eng, "Small", player="p1", power=1, toughness=2),
        "tall": filler(eng, "Tall", player="p2", power=2, toughness=6),
        "tied": filler(eng, "Tied", player="p2", power=5, toughness=1),
    }
    for name, creature in creatures.items():
        condition = {"kind": "creature_stat_extreme", "stat": stat, "extreme": extreme, "holder": "subject"}
        assert static_conditions.condition_holds(condition, eng.state, creature, creature.controller_id) is (
            name == holds_for or (name == "tied" and (stat, extreme) == ("power", "greatest"))
        )


def test_creature_stat_extreme_you_control_reads_only_your_creatures_for_the_holder():
    eng = game()
    filler(eng, "Mine", player="p1", power=3, toughness=3)
    filler(eng, "Theirs", player="p2", power=3, toughness=3)
    condition = {"kind": "creature_stat_extreme", "stat": "power", "extreme": "greatest", "holder": "you_control"}
    assert static_conditions.condition_holds(condition, eng.state, None, "p1")  # a tie counts
    filler(eng, "Bigger", player="p2", power=4, toughness=1)
    assert not static_conditions.condition_holds(condition, eng.state, None, "p1")
    assert static_conditions.condition_holds(condition, eng.state, None, "p2")
    bad = {**condition, "stat": "loyalty"}
    assert not static_conditions.condition_holds(bad, eng.state, None, "p2")  # an unknown stat fails closed


def test_triumph_of_ferocity_draws_only_for_the_controller_of_the_greatest_power():
    eng = game()
    card(eng, "Triumph of Ferocity")
    mine = filler(eng, "Mine", power=2, toughness=2)
    theirs = filler(eng, "Theirs", player="p2", power=4, toughness=4)
    stack_library(eng, "p1", filler(eng, "Top", type_line="Land", zone=Zone.LIBRARY))
    player = eng.state.player_by_id("p1")

    step(eng, "upkeep")
    eng.resolve_until_stable()
    assert not player.hand  # the opponent's 4/4 holds the greatest power

    theirs.zone = Zone.GRAVEYARD
    eng.state.battlefield.remove(theirs)
    eng.recompute_continuous_effects()
    step(eng, "upkeep")
    eng.resolve_until_stable()
    assert len(player.hand) == 1 and mine.zone == Zone.BATTLEFIELD


def test_wretched_banquet_destroys_only_a_creature_with_the_least_power():
    eng = game()
    small = filler(eng, "Small", player="p2", power=1, toughness=1)
    big = filler(eng, "Big", player="p2", power=3, toughness=3)
    cast(eng, card(eng, "Wretched Banquet", zone=Zone.HAND), targets=[big])
    assert big.zone == Zone.BATTLEFIELD
    cast(eng, card(eng, "Wretched Banquet", zone=Zone.HAND), targets=[small])
    assert small.zone == Zone.GRAVEYARD and big.zone == Zone.BATTLEFIELD


def _creature(eng, name, subtypes, player="p1"):
    return filler(eng, name, type_line=f"Creature — {subtypes}", player=player, power=2, toughness=2)


def test_extinction_destroys_every_creature_of_the_chosen_type():
    eng = game()
    elf = _creature(eng, "ElfA", "Elf")
    their_elf = _creature(eng, "ElfB", "Elf", player="p2")
    wurm = _creature(eng, "WurmC", "Wurm", player="p2")
    cast(eng, card(eng, "Extinction", zone=Zone.HAND))
    assert eng.state.pending_choice["kind"] == "choose_for_source"
    answer(eng, lambda choice: "Elf")
    eng.resolve_until_stable()
    assert (elf.zone, their_elf.zone, wurm.zone) == (Zone.GRAVEYARD, Zone.GRAVEYARD, Zone.BATTLEFIELD)


def test_wash_out_returns_only_permanents_of_the_chosen_color():
    eng = game()
    red = card(eng, "Goblin Guide")
    green = card(eng, "Llanowar Elves", player="p2")
    cast(eng, card(eng, "Wash Out", zone=Zone.HAND))
    answer(eng, lambda choice: next((o["id"] for o in choice["options"] if str(o["id"]).lower() in ("r", "red")), None))
    eng.resolve_until_stable()
    assert (red.zone, green.zone) == (Zone.HAND, Zone.BATTLEFIELD)


def _target_then(pick):
    """An `answer` picker: the opponent (p2) for the ETB's target prompt, ``pick`` (or the first option) after it."""
    return lambda choice: "p2" if choice["kind"] == "trigger_target" else pick


def test_thornplate_intimidator_costs_a_declining_opponent_three_life():
    eng = game()
    victim = eng.state.player_by_id("p2")
    put_on_battlefield(eng, "Thornplate Intimidator")
    eng.resolve_until_stable()
    answer(eng, _target_then("decline"))
    eng.resolve_until_stable()
    assert victim.life == 17


def test_goblin_secret_agent_reveals_a_card_from_its_controllers_own_hand():
    eng = game()
    player = eng.state.player_by_id("p1")
    card(eng, "Goblin Secret Agent")
    in_hand = filler(eng, "InHand", type_line="Land", zone=Zone.HAND)
    step(eng, "upkeep")
    eng.resolve_until_stable()
    assert eng.state.public_card_knowledge  # the random card was revealed
    assert in_hand in player.hand


def test_singe_mind_ogre_costs_the_revealed_cards_mana_value():
    eng = game()
    victim = eng.state.player_by_id("p2")
    filler(eng, "Seven", type_line="Sorcery", player="p2", mv=7, zone=Zone.HAND)
    put_on_battlefield(eng, "Singe-Mind Ogre")
    eng.resolve_until_stable()
    answer(eng, _target_then(None))
    eng.resolve_until_stable()
    assert victim.life == 13


def test_a_cast_trigger_copy_joined_by_and_keeps_its_new_target_rider():
    spec = next(s for s in parse_oracle(get_cached_card("Mica, Reader of Ruins")).specs if s.ability_kind == "triggered")
    inner = spec.effects[0].params["effects"][0]
    assert inner["type"] == "copy_spell" and inner["params"]["choose_new_targets"] is True


def test_torment_of_scarabs_asks_the_enchanted_player_in_their_own_upkeep():
    eng = game()
    torment = card(eng, "Torment of Scarabs")
    torment.attached_to = "p1"  # the Aura's host is the active player
    step(eng, "upkeep", "p1")
    eng.resolve_until_stable()
    assert eng.state.pending_choice["kind"] == "pay_cost_then" and eng.state.pending_choice["player_id"] == "p1"
    eng.resolve_pending_choice("decline")
    eng.resolve_until_stable()
    assert (eng.state.player_by_id("p1").life, eng.state.player_by_id("p2").life) == (17, 20)


def test_merfolk_spy_reveals_from_the_damaged_players_hand_without_asking_for_a_target():
    engine, player, opponent = star_trek.game(via_steps=True, stop_at="declare_attackers")
    spy = star_trek.on_battlefield(engine, player.id, "Merfolk Spy")
    in_hand = filler(engine, "HandCard", type_line="Land", player=opponent.id, zone=Zone.HAND)
    star_trek.attack(engine, player, spy)
    assert engine.state.pending_choice is None
    assert in_hand.instance_id in engine.state.public_card_knowledge.cards


@pytest.mark.parametrize("rival_power, draws", [(0, 1), (9, 0)])
def test_strength_testing_hammer_draws_only_for_the_creature_with_the_greatest_power(rival_power, draws):
    engine, player, opponent = star_trek.game(via_steps=True, stop_at="declare_attackers")
    star_trek.stock_library(engine, player.id, 3)
    hammer = star_trek.on_battlefield(engine, player.id, "Strength-Testing Hammer")
    bearer = star_trek.vanilla(engine, player.id, "Bearer", power=1, toughness=3)
    star_trek.vanilla(engine, opponent.id, "Rival", power=rival_power, toughness=9)
    hammer.attached_to = bearer.instance_id
    hand = len(player.hand)
    star_trek.attack(engine, player, bearer)
    assert len(player.hand) - hand == draws


def test_root_greevil_destroys_only_enchantments_of_the_chosen_color():
    eng = game()
    greevil = card(eng, "Root Greevil")
    green = card(eng, "Sylvan Library")
    red = card(eng, "Fervor", player="p2")
    eng.recompute_continuous_effects()
    eng.state.player_by_id("p1").mana_pool.add_many({"G": 1, "C": 2})
    activate(eng, greevil)
    assert eng.state.pending_choice["kind"] == "choose_for_source"
    answer(eng, lambda choice: next((o["id"] for o in choice["options"] if str(o["id"]).lower() in ("g", "green")), None))
    eng.resolve_until_stable()
    assert greevil.zone == Zone.GRAVEYARD  # sacrificed as a cost
    assert (green.zone, red.zone) == (Zone.GRAVEYARD, Zone.BATTLEFIELD)


def test_riptide_chronologist_untaps_only_creatures_of_the_chosen_type():
    eng = game()
    chronologist = card(eng, "Riptide Chronologist")
    elf = _creature(eng, "ElfA", "Elf")
    wurm = _creature(eng, "WurmB", "Wurm", player="p2")
    elf.tapped = wurm.tapped = True
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 1})
    activate(eng, chronologist)
    answer(eng, lambda choice: "Elf")
    eng.resolve_until_stable()
    assert (elf.tapped, wurm.tapped) == (False, True)


def test_defensive_maneuvers_pumps_the_chosen_type_only():
    eng = game()
    elf = _creature(eng, "ElfA", "Elf")
    wurm = _creature(eng, "WurmB", "Wurm")
    cast(eng, card(eng, "Defensive Maneuvers", zone=Zone.HAND))
    answer(eng, lambda choice: "Wurm")
    eng.resolve_until_stable()
    assert (elf.toughness, wurm.toughness) == (2, 6)


def _vote_for(option_by_player):
    """An `answer` picker casting each player's ballot by option label."""
    def pick(choice):
        wanted = option_by_player[choice["player_id"]]
        return next(str(o["id"]) for o in choice["options"] if o["label"] == wanted)
    return pick


@pytest.mark.parametrize("name", [
    "Emissary Green", "Truth or Consequences", "Messenger Jays", "Zaffai, Thunder Conductor", "Cinderheart Giant",
    "Goblin Test Pilot", "Nath of the Gilt-Leaf", "Predatory Nightstalker", "Mount Doom",
    "Selfless Glyphweaver // Deadly Vanity",
])
def test_milestone_two_cards_are_modeled(name):
    assert parse_oracle(get_cached_card(name)).modeled


def test_emissary_green_scales_each_option_by_its_own_votes():
    eng = game()
    emissary = card(eng, "Emissary Green")
    emissary.summoning_sick = False
    bear = filler(eng, "Bear", power=2, toughness=2)
    from tests.support.deck_batch import attack
    attack(eng, [emissary])
    answer(eng, _vote_for({"p1": "profit", "p2": "security"}))
    eng.resolve_until_stable()
    treasures = [o for o in eng.state.battlefield if o.name == "Treasure"]
    assert len(treasures) == 2  # one profit vote, "twice the number"
    assert emissary.counters.get("+1/+1") == 1 and bear.counters.get("+1/+1") == 1  # one security vote


def test_truth_or_consequences_draws_for_truth_and_burns_a_random_opponent_for_consequences():
    eng = game()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    hand = len(p1.hand)
    cast(eng, card(eng, "Truth or Consequences", zone=Zone.HAND))
    answer(eng, _vote_for({"p1": "truth", "p2": "consequences"}))
    eng.resolve_until_stable()
    assert len(p1.hand) == hand + 1 and p2.life == 17 and p1.life == 20


def test_messenger_jays_grows_draws_and_discards_once_per_card_drawn():
    eng = game()
    p1 = eng.state.player_by_id("p1")
    jays = put_on_battlefield(eng, "Messenger Jays")
    eng.resolve_until_stable()
    answer(eng, _vote_for({"p1": "feather", "p2": "quill"}))
    eng.resolve_until_stable()
    answer(eng)  # the discard
    eng.resolve_until_stable()
    assert jays.counters.get("+1/+1") == 1
    assert len(p1.graveyard) == 1 and len(p1.hand) == 0  # drew a card, then discarded one


def test_cinderheart_giant_hits_only_a_creature_an_opponent_controls():
    eng = game()
    giant = card(eng, "Cinderheart Giant")
    mine = filler(eng, "Mine", power=1, toughness=9)
    theirs = filler(eng, "Theirs", player="p2", power=1, toughness=3)
    eng.rules.put_into_graveyard(giant)
    eng.resolve_until_stable()
    assert theirs.zone == Zone.GRAVEYARD and mine.zone == Zone.BATTLEFIELD and mine.damage_marked == 0


def test_goblin_test_pilot_deals_its_damage_to_exactly_one_random_recipient_without_asking():
    eng = game()
    pilot = card(eng, "Goblin Test Pilot")
    pilot.summoning_sick = False
    activate(eng, pilot)
    assert eng.state.pending_choice is None
    eng.resolve_until_stable()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    # the pilot itself is a legal recipient: lethal damage destroys it (and clears the marked damage)
    pilot_took = 2 if pilot.zone != Zone.BATTLEFIELD else pilot.damage_marked
    assert (20 - p1.life) + (20 - p2.life) + pilot_took == 2


def test_predatory_nightstalker_makes_the_opponent_sacrifice_when_the_controller_accepts():
    eng = game()
    victim = filler(eng, "Victim", player="p2", power=1, toughness=1)
    put_on_battlefield(eng, "Predatory Nightstalker")
    eng.resolve_until_stable()
    answer(eng, lambda c: "p2" if c["kind"] == "trigger_target" else ("yes" if any(o["id"] == "yes" for o in c.get("options", [])) else None))
    eng.resolve_until_stable()
    assert victim.zone == Zone.GRAVEYARD


def test_choose_up_to_two_then_destroy_the_rest_spares_the_chosen_and_the_indestructible():
    eng = game()
    keep_a = filler(eng, "KeepA", power=1, toughness=1)
    keep_b = filler(eng, "KeepB", player="p2", power=1, toughness=1)
    doomed = filler(eng, "Doomed", power=1, toughness=1)
    spec = next(e for s in parse_oracle(get_cached_card("Mount Doom")).specs for e in (s.effects or [])
                if e.type == "choose_objects")
    source = card(eng, "Mount Doom")
    eng.rules._apply_effect_specs([spec.to_dict()], source)
    chosen = iter([str(keep_a.instance_id), str(keep_b.instance_id)])
    answer(eng, lambda c: next(chosen, "done") if c["kind"] != "choose_objects" else next(chosen, None))
    eng.resolve_until_stable()
    assert keep_a.zone == keep_b.zone == Zone.BATTLEFIELD and doomed.zone == Zone.GRAVEYARD


def test_choose_keep_destroy_rest_row_reads_the_glyphweaver_wording_and_refuses_a_mismatched_group():
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause

    specs = match_clause("choose a creature or planeswalker, then destroy all other creatures and planeswalkers")
    assert specs and specs[0].params["card_types_any"] == ["creature", "planeswalker"] and specs[0].params["count"] == 1
    assert specs[0].params["rest_destination"] == "destroy" and specs[0].params["pool_player_selector"] == "all"
    assert not match_clause("choose a creature or planeswalker, then destroy all other creatures")


# ---- milestone 3: random picks, a compound reveal, a vote that acts on a targeted spell ----

def test_milestone_3_cards_are_modeled():
    for name in ("Last One Standing", "Hired Torturer", "Split Decision"):
        assert parse_oracle(get_cached_card(name)).modeled, name


def test_last_one_standing_keeps_one_random_creature_and_destroys_the_rest():
    eng = game()
    creatures = [filler(eng, f"C{i}", player="p1" if i % 2 else "p2", power=1, toughness=1) for i in range(5)]
    spell = card(eng, "Last One Standing", zone=Zone.HAND)
    cast(eng, spell)
    answer(eng)
    survivors = [c for c in creatures if c.zone == Zone.BATTLEFIELD]
    assert len(survivors) == 1
    assert eng.state.pending_choice is None


def test_last_one_standing_is_reproducible_for_one_seed_and_varies_across_seeds():
    picked = set()
    for seed in range(12):
        eng = game()
        eng.state.rng_counter = seed
        creatures = [filler(eng, f"C{i}", power=1, toughness=1) for i in range(4)]
        cast(eng, card(eng, "Last One Standing", zone=Zone.HAND))
        picked.add(next(c.name for c in creatures if c.zone == Zone.BATTLEFIELD))
    assert len(picked) > 1  # the pick is random, not the first candidate


def test_hired_torturer_drains_two_and_reveals_a_card_from_the_targeted_opponents_hand():
    eng = game()
    torturer = card(eng, "Hired Torturer", without=True)
    torturer.summoning_sick = False
    held = filler(eng, "Held", type_line="Instant", player="p2", zone=Zone.HAND)
    eng.state.player_by_id("p1").mana_pool.add_many({"B": 1, "C": 3})
    life = eng.state.player_by_id("p2").life
    activate(eng, torturer, targets=[eng.state.player_by_id("p2")])
    assert eng.state.player_by_id("p2").life == life - 2
    assert held in eng.state.player_by_id("p2").hand  # a reveal never moves the card


def _bolt_on_the_stack(eng):
    bolt = card(eng, "Lightning Bolt", player="p1", zone=Zone.HAND)
    eng.state.player_by_id("p1").mana_pool.add_many({"R": 1})
    main_phase_ok(eng)
    eng.cast_spell(eng.state.player_by_id("p1"), bolt, targets=[eng.state.player_by_id("p2")])
    return bolt


def main_phase_ok(eng):
    eng.state.current_phase = "main"
    eng.state.current_step = "main1"


@pytest.mark.parametrize("votes, countered", [(("denial", "denial"), True), (("duplication", "duplication"), False),
                                               (("denial", "duplication"), False)])
def test_split_decision_counters_on_more_denial_votes_and_copies_otherwise(votes, countered):
    eng = game()
    bolt = _bolt_on_the_stack(eng)
    decision = card(eng, "Split Decision", player="p2", zone=Zone.HAND)
    eng.state.player_by_id("p2").mana_pool.add_many({"U": 1, "W": 1, "G": 1, "R": 1, "B": 1})
    eng.cast_spell(eng.state.player_by_id("p2"), decision, targets=[bolt])
    ballots = iter(votes)
    def ballot(choice):
        if choice.get("kind") != "vote":
            return None
        label = next(ballots)
        return next(str(o["id"]) for o in choice["options"] if o["label"] == label)

    eng.resolve_until_stable()
    answer(eng, pick=ballot)
    eng.resolve_until_stable()
    answer(eng)
    eng.resolve_until_stable()
    life = eng.state.player_by_id("p2").life
    # denial counters the bolt (no damage); otherwise the bolt resolves and the copy is made too (two hits of 3)
    assert (life == 20) if countered else (life == 20 - 3 - 3)


def test_raving_dead_must_attack_a_randomly_chosen_opponent_at_beginning_of_combat():
    seen = set()
    for seed in range(10):
        eng = game(players=3)
        eng.state.rng_counter = seed
        dead = card(eng, "Raving Dead", without=True)
        step(eng, "begin_combat")
        assert dead.must_attack_player_id in ("p2", "p3")
        seen.add(dead.must_attack_player_id)
    assert seen == {"p2", "p3"}  # both opponents are possible, the choice is random


def test_knight_rampager_deals_four_to_one_random_opponent_when_it_dies():
    eng = game(players=3)
    rampager = card(eng, "Knight Rampager", without=True)
    eng.rules.put_into_graveyard(rampager)
    eng.resolve_until_stable()
    lost = [20 - eng.state.player_by_id(p).life for p in ("p2", "p3")]
    assert sorted(lost) == [0, 4]


def test_redirect_lets_its_controller_move_a_single_target_spell_to_a_new_target():
    eng = game()
    bolt = _bolt_on_the_stack(eng)  # p1's Bolt aimed at p2
    mine = filler(eng, "Bystander", player="p1", power=1, toughness=9)
    redirect = card(eng, "Redirect", player="p2", zone=Zone.HAND)
    eng.state.player_by_id("p2").mana_pool.add_many({"U": 3, "C": 3})
    eng.cast_spell(eng.state.player_by_id("p2"), redirect, targets=[bolt])
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice is not None  # the new target is p2's choice (RULE 115.7a), not an automatic one
    new_target = next(o for o in choice["options"] if "Bystander" in str(o.get("label")))
    eng.resolve_pending_choice(str(new_target["id"]))
    eng.resolve_until_stable()
    assert eng.state.player_by_id("p2").life == 20 and mine.damage_marked == 3


# ---- milestone 4: a random TARGET is chosen among legal targets only (RULE 115.1, 115.4, 702.11, 706) ----

def test_knight_rampager_never_picks_an_opponent_with_hexproof():
    for seed in range(8):
        eng = game(players=3)
        eng.state.rng_counter = seed
        rampager = card(eng, "Knight Rampager", without=True)
        card(eng, "Leyline of Sanctity", player="p2")  # "You have hexproof."
        eng.rules.put_into_graveyard(rampager)
        eng.resolve_until_stable()
        assert eng.state.player_by_id("p2").life == 20 and eng.state.player_by_id("p3").life == 16


def test_knight_rampager_with_no_legal_opponent_deals_no_damage():
    eng = game(players=3)
    rampager = card(eng, "Knight Rampager", without=True)
    card(eng, "Leyline of Sanctity", player="p2")
    card(eng, "Leyline of Sanctity", player="p3")
    eng.rules.put_into_graveyard(rampager)
    eng.resolve_until_stable()
    assert eng.state.player_by_id("p2").life == eng.state.player_by_id("p3").life == 20


def test_goblin_test_pilot_cannot_pick_a_hexproof_creature_but_may_hit_its_own_hexproof_one():
    hit_own = False
    for seed in range(24):
        eng = game()
        eng.state.rng_counter = seed
        pilot = card(eng, "Goblin Test Pilot")
        pilot.summoning_sick = False
        theirs = filler(eng, "Veiled", player="p2", power=1, toughness=9, keywords=["Hexproof"])
        mine = filler(eng, "MineVeiled", player="p1", power=1, toughness=9, keywords=["Hexproof"])
        activate(eng, pilot)
        assert theirs.damage_marked == 0  # an opponent's hexproof creature is not a legal target
        hit_own = hit_own or mine.damage_marked == 2
    assert hit_own  # hexproof does not stop its own controller's abilities


def test_redirect_re_chooses_each_target_of_a_multi_target_spell_keeping_the_rest():
    eng = game()
    a = filler(eng, "TargetA", player="p2", power=1, toughness=9)
    b = filler(eng, "TargetB", player="p2", power=1, toughness=9)
    elsewhere = filler(eng, "Elsewhere", player="p1", power=1, toughness=9)
    fork = card(eng, "Forked Bolt", player="p1", zone=Zone.HAND)
    eng.state.player_by_id("p1").mana_pool.add_many({"R": 1})
    main_phase_ok(eng)
    eng.cast_spell(eng.state.player_by_id("p1"), fork, targets=[a, b])
    redirect = card(eng, "Redirect", player="p2", zone=Zone.HAND)
    eng.state.player_by_id("p2").mana_pool.add_many({"U": 3, "C": 3})
    eng.cast_spell(eng.state.player_by_id("p2"), redirect, targets=[fork])
    eng.resolve_until_stable()
    seen = []
    for _ in range(6):
        choice = eng.state.pending_choice
        if choice is None:
            break
        assert choice["player_id"] == "p2"  # the changer chooses, not the original spell's controller
        seen.append(choice["prompt"])
        wanted = next((o for o in choice["options"] if o.get("label") == "Elsewhere"), None)
        eng.resolve_pending_choice(wanted["id"] if wanted and len(seen) == 2 else "keep" if len(seen) == 1 else "decline")
        eng.resolve_until_stable()
    assert len(seen) >= 2
    assert a.damage_marked >= 1  # the kept target is still hit
    assert b.damage_marked == 0 and elsewhere.damage_marked >= 1  # the second target was moved


# ---- milestone 4: a payment offered to the player the event names, not the controller (RULE 118.12, 608.2d) ----

@pytest.mark.parametrize("pays", [True, False])
def test_unifying_theory_lets_the_caster_pay_two_and_draw_not_its_controller(pays):
    eng = game()
    card(eng, "Unifying Theory", player="p1")
    stack_library(eng, "p2", filler(eng, "TopCard", type_line="Land", player="p2", zone=Zone.LIBRARY))
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    p1_hand = len(p1.hand)
    bolt = card(eng, "Lightning Bolt", player="p2", zone=Zone.HAND)
    p2.mana_pool.add_many({"R": 1, "C": 2})
    main_phase_ok(eng)
    eng.cast_spell(p2, bolt, targets=[p1])
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice is not None and choice["player_id"] == "p2"  # the caster is asked, not p1
    drawn_before = len(p2.hand)
    eng.resolve_pending_choice("pay" if pays else "decline")
    eng.resolve_until_stable()
    answer(eng)
    assert len(p2.hand) - drawn_before == (1 if pays else 0)
    assert len(p1.hand) == p1_hand  # the controller draws nothing either way


def test_paralyze_untaps_the_enchanted_creature_only_when_its_controller_pays_four():
    for pays in (True, False):
        eng = game()
        victim = filler(eng, "Victim", player="p2", power=2, toughness=2)
        victim.tapped = True
        aura = card(eng, "Paralyze", player="p1")
        aura.attached_to = victim.instance_id
        victim.tapped = True
        eng.state.player_by_id("p2").mana_pool.add_many({"C": 4})
        eng.state.active_player_index = 1
        step(eng, "upkeep", player="p2")
        choice = eng.state.pending_choice
        assert choice is not None and choice["player_id"] == "p2"
        eng.resolve_pending_choice("pay" if pays else "decline")
        eng.resolve_until_stable()
        assert victim.tapped is (not pays)


# ---------------------------------------------------------------------------------------------------------------
# Milestone 5 (v1163): the named residue, each played in a real game.
# ---------------------------------------------------------------------------------------------------------------


def test_rivals_duel_needs_two_creatures_sharing_no_creature_type_and_then_they_fight():
    eng = game()
    elf = _creature(eng, "ElfA", "Elf Warrior")
    other_elf = _creature(eng, "ElfB", "Elf Druid", player="p2")
    wurm = _creature(eng, "WurmC", "Wurm", player="p2")
    spell = card(eng, "Rivals' Duel", zone=Zone.HAND)
    with pytest.raises(ValueError):  # RULE 601.2c: the two picks share the creature type Elf
        cast(eng, spell, targets=[elf, other_elf])
    assert spell.zone == Zone.HAND and elf.zone == other_elf.zone == Zone.BATTLEFIELD
    cast(eng, spell, targets=[elf, wurm])
    # both are 2/2: each deals 2 to the other (RULE 701.14a)
    assert elf.zone == Zone.GRAVEYARD and wurm.zone == Zone.GRAVEYARD and other_elf.zone == Zone.BATTLEFIELD


def test_rivals_duel_treats_a_changeling_as_sharing_every_creature_type():
    eng = game()
    shifter = filler(eng, "Shifter", type_line="Creature — Shapeshifter", power=2, toughness=2, keywords=["Changeling"])
    wurm = _creature(eng, "WurmC", "Wurm", player="p2")
    eng.recompute_continuous_effects()
    with pytest.raises(ValueError):
        cast(eng, card(eng, "Rivals' Duel", zone=Zone.HAND), targets=[shifter, wurm])


def test_vats_destroys_only_a_group_of_creatures_with_equal_toughness():
    eng = game()
    a = filler(eng, "A", power=1, toughness=3)
    b = filler(eng, "B", power=4, toughness=3, player="p2")
    c = filler(eng, "C", power=1, toughness=2, player="p2")
    spell = card(eng, "V.A.T.S.", zone=Zone.HAND)
    with pytest.raises(ValueError):  # RULE 601.2c: toughness 3 and 2 are not equal
        cast(eng, spell, targets=[a, c])
    assert a.zone == c.zone == Zone.BATTLEFIELD
    cast(eng, spell, targets=[a, b])
    assert (a.zone, b.zone, c.zone) == (Zone.GRAVEYARD, Zone.GRAVEYARD, Zone.BATTLEFIELD)


def test_vats_may_choose_no_target_at_all():
    eng = game()
    a = filler(eng, "A", power=1, toughness=3)
    cast(eng, card(eng, "V.A.T.S.", zone=Zone.HAND), targets=[])
    assert a.zone == Zone.BATTLEFIELD


def test_wild_swing_destroys_exactly_one_of_three_chosen_nonenchantment_permanents_and_varies_by_seed():
    destroyed = set()
    for seed in range(12):
        eng = game()
        eng.state.rng_counter = seed
        picks = [filler(eng, f"P{i}", power=1, toughness=1) for i in range(3)]
        spare = filler(eng, "Spare", power=1, toughness=1)
        cast(eng, card(eng, "Wild Swing", zone=Zone.HAND), targets=picks)
        gone = [p.name for p in picks if p.zone == Zone.GRAVEYARD]
        assert len(gone) == 1 and spare.zone == Zone.BATTLEFIELD  # the unchosen permanent is never at risk
        destroyed.add(gone[0])
    assert len(destroyed) > 1  # random, not the first target


def test_wild_swing_cannot_target_an_enchantment_or_fewer_than_three_permanents():
    eng = game()
    plain = [filler(eng, f"P{i}", power=1, toughness=1) for i in range(2)]
    aura = filler(eng, "Ward", type_line="Enchantment")
    spell = card(eng, "Wild Swing", zone=Zone.HAND)
    with pytest.raises(ValueError):
        cast(eng, spell, targets=[*plain, aura])
    with pytest.raises(ValueError):
        cast(eng, spell, targets=plain)
    assert aura.zone == Zone.BATTLEFIELD and all(p.zone == Zone.BATTLEFIELD for p in plain)


def _firestorm_board():
    eng = game()
    mine = [filler(eng, f"Mine{i}", power=2, toughness=2) for i in range(3)]
    theirs = filler(eng, "Theirs", player="p2", power=2, toughness=2)
    return eng, mine, theirs


def _choose_picks(*picked):
    """An `answer` picker that names ``picked`` objects in turn (anything else: finish)."""
    ids = iter(str(o.instance_id) for o in picked)
    return lambda choice: next(ids, "done")


@pytest.mark.parametrize("kicked, protected", [([], 0), ([0], 1), ([0, 1], 2)])
def test_temporal_firestorm_phases_out_up_to_one_creature_per_kick_before_the_damage(kicked, protected):
    eng, mine, theirs = _firestorm_board()
    cast(eng, card(eng, "Temporal Firestorm", zone=Zone.HAND), kicked=kicked)
    answer(eng, _choose_picks(*mine))
    eng.resolve_until_stable()
    survivors = [c for c in mine if c.zone == Zone.BATTLEFIELD]
    assert len(survivors) == protected  # the phased-out ones skipped the 5 damage (RULE 702.26b)
    assert all(c.phased_out for c in survivors)
    assert theirs.zone == Zone.GRAVEYARD  # an opponent's creature is never a legal pick


def test_temporal_firestorm_cannot_phase_out_an_opponents_creature():
    eng, mine, theirs = _firestorm_board()
    cast(eng, card(eng, "Temporal Firestorm", zone=Zone.HAND), kicked=[0])
    choice = eng.state.pending_choice
    assert choice is not None
    assert str(theirs.instance_id) not in {str(o["id"]) for o in choice["options"]}


def _roll(monkeypatch, face):
    """Force every d20 / die to land on ``face`` (RULE 706.2: the natural result)."""
    from mtg_analyzer.game.rules_engine import RulesEngine

    monkeypatch.setattr(RulesEngine, "random_int", lambda self, n: face - 1)


@pytest.mark.parametrize("face, where", [(1, "hand"), (9, "hand"), (10, "library"), (19, "library"), (20, "mine")])
def test_power_of_persuasion_acts_on_the_chosen_creature_per_the_d20_table(monkeypatch, face, where):
    _roll(monkeypatch, face)
    eng = game()
    victim = filler(eng, "Victim", player="p2", power=3, toughness=3)
    bystander = filler(eng, "Bystander", player="p2", power=1, toughness=1)
    spell = card(eng, "Power of Persuasion", zone=Zone.HAND)
    cast(eng, spell, targets=[victim])
    answer(eng)  # the owner's top / bottom pick, when asked
    owner = eng.state.player_by_id("p2")
    assert bystander.zone == Zone.BATTLEFIELD and spell.zone != Zone.BATTLEFIELD
    if where == "hand":
        assert victim in owner.hand
    elif where == "library":
        assert victim in owner.library
    else:
        assert victim.zone == Zone.BATTLEFIELD and victim.controller_id == "p1"


def test_power_of_persuasion_cannot_target_your_own_creature():
    eng = game()
    mine = filler(eng, "Mine", power=1, toughness=1)
    with pytest.raises(ValueError):
        cast(eng, card(eng, "Power of Persuasion", zone=Zone.HAND), targets=[mine])
    assert mine.zone == Zone.BATTLEFIELD


def _mv_creatures(eng):
    """Creatures of mana value 0..3 split between the players; zero is even (RULE 107 glossary)."""
    return {mv: filler(eng, f"MV{mv}", player="p1" if mv % 2 else "p2", mv=mv, power=1, toughness=1) for mv in range(4)}


@pytest.mark.parametrize("chosen, gone", [("odd", {1, 3}), ("even", {0, 2})])
def test_extinction_event_exiles_each_creature_of_the_chosen_parity_zero_being_even(chosen, gone):
    eng = game()
    creatures = _mv_creatures(eng)
    land = filler(eng, "Forest", type_line="Land")
    cast(eng, card(eng, "Extinction Event", zone=Zone.HAND))
    assert eng.state.pending_choice["kind"] == "choose_for_source"
    assert {o["id"] for o in eng.state.pending_choice["options"]} == {"odd", "even"}
    answer(eng, lambda choice: chosen)
    eng.resolve_until_stable()
    for mv, creature in creatures.items():
        assert creature.zone == (Zone.EXILE if mv in gone else Zone.BATTLEFIELD), mv
    assert land.zone == Zone.BATTLEFIELD  # only creatures


def test_mutinous_massacre_destroys_the_chosen_parity_then_takes_the_survivors_untapped_with_haste():
    eng = game()
    creatures = _mv_creatures(eng)
    survivor = creatures[1]
    survivor.controller_id = "p2"
    survivor.tapped = True
    cast(eng, card(eng, "Mutinous Massacre", zone=Zone.HAND))
    answer(eng, lambda choice: "even")
    eng.resolve_until_stable()
    assert creatures[0].zone == creatures[2].zone == Zone.GRAVEYARD
    assert survivor.zone == creatures[3].zone == Zone.BATTLEFIELD
    assert survivor.controller_id == creatures[3].controller_id == "p1"
    assert not survivor.tapped  # "Untap them."
    eng.recompute_continuous_effects()
    assert combat.has(survivor, "haste")  # "They gain haste until end of turn."


@pytest.mark.parametrize("chosen, thanos_survives_others_gone", [("odd", {0, 2}), ("even", {1, 3})])
def test_thanos_power_up_adds_counters_and_destroys_each_other_creature_of_the_chosen_parity(
    chosen, thanos_survives_others_gone,
):
    eng = game()
    creatures = _mv_creatures(eng)
    thanos = card(eng, "Thanos, the Mad Titan")  # mana value 3: odd, and "each OTHER creature" spares him either way
    eng.state.player_by_id("p1").mana_pool.add_many({"W": 2, "U": 2, "B": 2, "R": 2, "G": 2, "C": 2})
    activate(eng, thanos, index=0)
    answer(eng, lambda choice: chosen)
    eng.resolve_until_stable()
    assert thanos.zone == Zone.BATTLEFIELD and thanos.counters.get("+1/+1") == 2
    destroyed = {mv for mv, c in creatures.items() if c.zone == Zone.GRAVEYARD}
    assert destroyed == ({1, 3} if chosen == "odd" else {0, 2})


@pytest.mark.parametrize("chosen, expected", [("creature", 2), ("land", 1), ("instant", 0)])
def test_blood_oath_deals_three_damage_per_revealed_card_of_the_chosen_type(chosen, expected):
    eng = game()
    for i in range(2):
        filler(eng, f"Bear{i}", player="p2", zone=Zone.HAND, power=2, toughness=2)
    filler(eng, "Plains", player="p2", type_line="Basic Land — Plains", zone=Zone.HAND)
    opponent = eng.state.player_by_id("p2")
    hand_before = len(opponent.hand)
    cast(eng, card(eng, "Blood Oath", zone=Zone.HAND), targets=[opponent])
    answer(eng, lambda choice: chosen)
    eng.resolve_until_stable()
    assert opponent.life == 20 - 3 * expected
    assert len(opponent.hand) == hand_before  # revealed, not discarded
    assert eng.state.player_by_id("p1").life == 20


def test_fertile_imagination_makes_two_saprolings_per_revealed_card_of_the_chosen_type():
    eng = game()
    for i in range(3):
        filler(eng, f"Bear{i}", player="p2", zone=Zone.HAND, power=2, toughness=2)
    filler(eng, "Plains", player="p2", type_line="Basic Land — Plains", zone=Zone.HAND)
    opponent = eng.state.player_by_id("p2")
    cast(eng, card(eng, "Fertile Imagination", zone=Zone.HAND), targets=[opponent])
    answer(eng, lambda choice: "creature")
    eng.resolve_until_stable()
    saprolings = [o for o in eng.state.battlefield if o.name == "Saproling" and o.controller_id == "p1"]
    assert len(saprolings) == 6 and all((o.power, o.toughness) == (1, 1) for o in saprolings)


def test_fertile_imagination_makes_no_token_for_a_chosen_type_the_hand_lacks():
    eng = game()
    filler(eng, "Bear", player="p2", zone=Zone.HAND, power=2, toughness=2)
    cast(eng, card(eng, "Fertile Imagination", zone=Zone.HAND), targets=[eng.state.player_by_id("p2")])
    answer(eng, lambda choice: "planeswalker")
    eng.resolve_until_stable()
    assert not [o for o in eng.state.battlefield if o.name == "Saproling"]


@pytest.mark.parametrize("name", [
    "Extinction Event", "Mutinous Massacre", "Thanos, the Mad Titan", "Blood Oath", "Fertile Imagination",
])
def test_milestone_5_parser_cards_are_modeled(name):
    assert parse_oracle(get_cached_card(name)).modeled


def test_rivals_duel_does_nothing_when_the_pair_stops_satisfying_the_relation_before_it_resolves():
    # RULE 608.2b: the relation is part of the target legality that is checked again as the spell resolves.
    eng = game()
    elf = _creature(eng, "ElfA", "Elf")
    wurm = _creature(eng, "WurmC", "Wurm", player="p2")
    p1 = eng.state.player_by_id("p1")
    from tests.support.deck_batch import RICH, main_phase

    spell = card(eng, "Rivals' Duel", zone=Zone.HAND)
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, spell, targets=[elf, wurm])
    wurm.card.type_line = "Creature — Elf Wurm"  # now both are Elves
    eng.recompute_continuous_effects()
    eng.resolve_until_stable()
    assert elf.zone == wurm.zone == Zone.BATTLEFIELD  # two 2/2s that fought would both be dead


def _cast_action_requirements(eng, spell):
    """The `targets` the board UI (`castController.js`) reads off a cast legal action."""
    main_phase(eng)
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    actions = [a for a in eng.legal_actions(eng.state.player_by_id("p1"))
               if a.get("type") == "cast_spell" and a.get("instance_id") == spell.instance_id]
    assert actions, "the spell must be castable"
    return actions[0]["targets"]


def test_rivals_duel_cast_action_carries_group_relation_and_per_option_creature_types():
    eng = game()
    elf = _creature(eng, "ElfA", "Elf Warrior")
    shifter = filler(eng, "Shifter", type_line="Creature — Shapeshifter", power=2, toughness=2, keywords=["Changeling"],
                     player="p2")
    eng.recompute_continuous_effects()
    reqs = _cast_action_requirements(eng, card(eng, "Rivals' Duel", zone=Zone.HAND))
    req = reqs[0]
    assert req["group_relation"] == "no_shared_creature_type"
    by_id = {o["instance_id"]: o for o in req["options"]}
    assert {"elf", "warrior"} <= set(by_id[elf.instance_id]["creature_types"])
    assert by_id[shifter.instance_id]["all_creature_types"] is True  # a changeling is a flag, not the vocabulary


def test_vats_cast_action_carries_group_relation_and_per_option_toughness():
    eng = game()
    a = filler(eng, "A", power=1, toughness=3)
    c = filler(eng, "C", power=1, toughness=2, player="p2")
    req = _cast_action_requirements(eng, card(eng, "V.A.T.S.", zone=Zone.HAND))[0]
    assert req["group_relation"] == "equal_toughness"
    by_id = {o["instance_id"]: o for o in req["options"]}
    assert by_id[a.instance_id]["toughness"] == 3 and by_id[c.instance_id]["toughness"] == 2
    assert "creature_types" not in by_id[a.instance_id]  # equal toughness reads only toughness (small wire)


def test_vats_cast_draft_fits_the_ui_draft_cap_on_a_seven_creature_board_with_a_changeling():
    """The persisted cast draft repeats every option per requirement; a changeling must not list every creature type."""
    import json
    from mtg_analyzer.services.game_session import GameSession  # noqa: F401  (cap lives in set_ui_draft)

    eng = game()
    for i in range(6):
        filler(eng, f"Bear{i}", type_line="Creature — Bear", power=2, toughness=2 + i % 3)
    filler(eng, "Shifter", type_line="Creature — Shapeshifter", power=2, toughness=2, keywords=["Changeling"])
    eng.recompute_continuous_effects()
    req = _cast_action_requirements(eng, card(eng, "V.A.T.S.", zone=Zone.HAND))[0]
    assert len(req["options"]) == 7
    draft = {"kind": "cast", "castTargeting": {"requirements": [req], "targets": []}}
    assert len(json.dumps(draft)) < 20_000


def test_rivals_duel_changeling_option_is_a_flag_not_the_full_type_list():
    eng = game()
    _creature(eng, "ElfA", "Elf Warrior")
    shifter = filler(eng, "Shifter", type_line="Creature — Shapeshifter", power=2, toughness=2, keywords=["Changeling"],
                     player="p2")
    eng.recompute_continuous_effects()
    req = _cast_action_requirements(eng, card(eng, "Rivals' Duel", zone=Zone.HAND))[0]
    opt = next(o for o in req["options"] if o["instance_id"] == shifter.instance_id)
    assert opt["all_creature_types"] is True and opt["creature_types"] == []


# ---------------------------------------------------------------------------------------------------------------
# Milestone 6 (v1164): the Keeper cycle -- "choose target opponent who <compares> as you activate this ability".
# ---------------------------------------------------------------------------------------------------------------


def _keeper(eng, name):
    keeper = card(eng, name)
    keeper.summoning_sick = False
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    return keeper


def test_keeper_of_the_flame_needs_an_opponent_with_more_life_and_hits_that_player():
    eng = game()
    keeper = _keeper(eng, "Keeper of the Flame")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    p1.life = p2.life = 20
    with pytest.raises(ValueError):  # RULE 601.2c: equal life is not "more life than you do"
        activate(eng, keeper, targets=[p2])
    p2.life = 21
    activate(eng, keeper, targets=[p2])
    assert p2.life == 19 and keeper.tapped


def test_keeper_of_the_light_gains_life_only_against_an_opponent_with_more_life():
    eng = game()
    keeper = _keeper(eng, "Keeper of the Light")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    p1.life, p2.life = 20, 19
    with pytest.raises(ValueError):
        activate(eng, keeper, targets=[p2])
    p2.life = 25
    activate(eng, keeper, targets=[p2])
    assert p1.life == 23


def test_keeper_of_the_mind_needs_two_more_cards_in_hand():
    eng = game()
    keeper = _keeper(eng, "Keeper of the Mind")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    stack_library(eng, "p1", filler(eng, "Top", type_line="Land", zone=Zone.LIBRARY))
    base = len(p1.hand)
    for i in range(base + 1):
        card(eng, "Island", player="p2", zone=Zone.HAND)  # exactly one more than you: not enough
    with pytest.raises(ValueError):
        activate(eng, keeper, targets=[p2])
    card(eng, "Island", player="p2", zone=Zone.HAND)
    activate(eng, keeper, targets=[p2])
    assert len(p1.hand) == base + 1


def test_keeper_of_the_beasts_makes_a_beast_when_an_opponent_controls_more_creatures():
    eng = game()
    keeper = _keeper(eng, "Keeper of the Beasts")
    p2 = eng.state.player_by_id("p2")
    with pytest.raises(ValueError):
        activate(eng, keeper, targets=[p2])
    filler(eng, "Theirs", player="p2", power=1, toughness=1)
    filler(eng, "Theirs2", player="p2", power=1, toughness=1)
    activate(eng, keeper, targets=[p2])
    assert len([o for o in eng.state.battlefield if o.is_token and o.controller_id == "p1"]) == 1


def test_keeper_of_the_dead_destroys_a_nonblack_creature_of_an_opponent_with_two_fewer_creature_cards():
    eng = game()
    keeper = _keeper(eng, "Keeper of the Dead")
    p2 = eng.state.player_by_id("p2")
    victim = filler(eng, "Victim", player="p2", power=2, toughness=2)
    for i in range(2):
        filler(eng, f"Dead{i}", player="p1", power=1, toughness=1, zone=Zone.GRAVEYARD)
    activate(eng, keeper, targets=[p2, victim])
    assert victim.zone == Zone.GRAVEYARD


# ---------------------------------------------------------------------------------------------------------------
# Milestone 6 (v1164): "becomes the color / creature type of your choice" on the attached, grouped and compound forms.
# ---------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", [
    "Wild Mongrel", "Dream Coat", "Mistform Mask", "Sway of Illusion", "Proteus Machine", "Trickery Charm",
    "Keeper of the Beasts", "Keeper of the Dead", "Keeper of the Flame", "Keeper of the Light", "Keeper of the Mind",
    "Ursine Champion", "Memory Leak", "Never Happened", "Ignite Disorder",
])
def test_milestone_6_cards_are_modeled(name):
    assert parse_oracle(get_cached_card(name)).modeled


def _color_pick(choice):
    return next(str(o["id"]) for o in choice["options"] if "green" in str(o.get("label")).lower() or str(o["id"]) in ("G", "g", "green"))


def test_wild_mongrel_gets_the_pump_and_the_chosen_color_for_the_turn():
    eng = game()
    mongrel = card(eng, "Wild Mongrel")
    card(eng, "Island", zone=Zone.HAND)
    activate(eng, mongrel)
    assert eng.state.pending_choice is not None
    answer(eng, _color_pick)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (mongrel.power, mongrel.toughness) == (3, 3) and list(mongrel.colors) == ["G"]


def test_dream_coat_recolors_the_enchanted_creature_permanently_and_only_that_one():
    eng = game()
    victim = filler(eng, "Victim", power=2, toughness=2)
    other = filler(eng, "Other", power=2, toughness=2)
    coat = card(eng, "Dream Coat")
    coat.attached_to = victim.instance_id
    activate(eng, coat)
    answer(eng, _color_pick)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert "G" in victim.colors and "G" not in other.colors


def test_sway_of_illusion_recolors_each_chosen_creature():
    eng = game()
    a = filler(eng, "A", power=2, toughness=2)
    b = filler(eng, "B", power=2, toughness=2, player="p2")
    cast(eng, card(eng, "Sway of Illusion", zone=Zone.HAND), targets=[a, b])
    answer(eng, _color_pick)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert list(a.colors) == ["G"] and list(b.colors) == ["G"]


def test_mistform_mask_gives_the_enchanted_creature_the_chosen_creature_type():
    eng = game()
    victim = _creature(eng, "Victim", "Elf Warrior")
    mask = card(eng, "Mistform Mask")
    mask.attached_to = victim.instance_id
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    activate(eng, mask)
    answer(eng, lambda choice: "Wurm")
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    from mtg_analyzer.game.continuous import creature_types_of
    assert creature_types_of(victim) == {"wurm"}


def test_memory_leak_exiles_the_chosen_nonland_card_from_the_graveyard_or_the_hand():
    eng = game()
    p2 = eng.state.player_by_id("p2")
    in_hand = card(eng, "Lightning Bolt", player="p2", zone=Zone.HAND)
    land_in_gy = card(eng, "Island", player="p2", zone=Zone.GRAVEYARD)
    spell_in_gy = card(eng, "Divination", player="p2", zone=Zone.GRAVEYARD)
    cast(eng, card(eng, "Memory Leak", zone=Zone.HAND), targets=[p2])
    choice = eng.state.pending_choice
    offered = {str(o["id"]) for o in choice["options"]}
    assert str(in_hand.instance_id) in offered and str(spell_in_gy.instance_id) in offered
    assert str(land_in_gy.instance_id) not in offered  # the nonland bound covers the graveyard too
    answer(eng, lambda c: str(spell_in_gy.instance_id))
    eng.resolve_until_stable()
    assert spell_in_gy.zone == Zone.EXILE and in_hand.zone == Zone.HAND and land_in_gy.zone == Zone.GRAVEYARD


def test_ignite_disorder_only_offers_white_or_blue_creatures_and_splits_three_damage():
    from mtg_analyzer.game import targeting

    eng = game()
    white = filler(eng, "WhiteOne", power=1, toughness=3, mana_cost_string="{W}")
    blue = filler(eng, "BlueOne", power=1, toughness=3, mana_cost_string="{U}", player="p2")
    red = filler(eng, "RedOne", power=1, toughness=3, mana_cost_string="{R}", player="p2")
    spell = card(eng, "Ignite Disorder", zone=Zone.HAND)
    (spec,) = targeting.spell_target_specs(spell)
    offered = {o["name"] for o in targeting.legal_targets(eng.state, "p1", spec, source=spell)}
    assert offered == {"WhiteOne", "BlueOne"}  # RULE 601.2c: the red creature is not a legal pick
    assert spec.count == 1 and spec.count_max == 3
    cast(eng, spell, targets=[white, blue], damage_divisions={"0": [1, 2]})
    assert (white.damage_marked, blue.damage_marked, red.damage_marked) == (1, 2, 0)
