"""PAR-298 -- the "Wahl" family, played with real cached cards.

RULE 208.1: a power / toughness extreme over the battlefield's creatures; RULE 608.2d: a choice made as the spell
resolves and spelled inline ("of the creature type of your choice"); RULE 118.12: an opponent's pick between losing
life, sacrificing and discarding; RULE 701.20 / 706: a random card revealed from a hand; RULE 707.10c: a copy and
its optional new targets joined by "and".
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game import static_conditions
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle import parse_oracle
from tests.support.card_cache import get_cached_card
from tests.support import star_trek
from tests.support.deck_batch import activate, answer, card, cast, filler, game, put_on_battlefield, stack_library, step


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
