"""PAR-342 hand-authored batch E: one-off cards composed from existing primitives, each executed on the real engine
with its real cached card.

RULE 613 (layers), 611.2 (durations), 603 (triggers), 701.20 (reveal), 121.4 (put into hand is not a draw).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, enter, activate, answer, attack, card, cast, filler, game, main_phase, pick_label, put_on_battlefield, stack_library, step


def _recompute(eng):
    eng.recompute_continuous_effects()


def _make_active(eng, player_id):
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id


# -- Duskmantle Seer ----------------------------------------------------------------------------------------------------

def test_duskmantle_seer_each_player_loses_life_for_their_revealed_card_and_takes_it():
    eng = game()
    _make_active(eng, "p1")
    seer = card(eng, "Duskmantle Seer")
    a = filler(eng, "A", "Creature", mv=3, zone=Zone.LIBRARY)
    b = filler(eng, "B", "Creature", player="p2", mv=5, zone=Zone.LIBRARY)
    stack_library(eng, "p1", a)
    stack_library(eng, "p2", b)
    step(eng, "upkeep")
    answer(eng)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    assert (p1.life, p2.life) == (17, 15)
    assert a in p1.hand and b in p2.hand
    assert "flying" in combat._obj_keywords(seer)


# -- Rapid Fire ---------------------------------------------------------------------------------------------------------

def test_rapid_fire_grants_first_strike_and_rampage_two_until_end_of_turn():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    cast(eng, card(eng, "Rapid Fire", zone=Zone.HAND), targets=[bear])
    _recompute(eng)
    assert "first_strike" in combat._obj_keywords(bear)
    assert combat.has(bear, "rampage") and bear.parametric_keyword_value("rampage") == 2


def test_rapid_fire_does_not_stack_rampage_on_a_creature_that_has_it():
    eng = game()
    beast = filler(eng, "Beast", "Creature — Beast", power=2, toughness=2)
    beast.parametric_keywords = {"rampage": {"n": 1}}
    cast(eng, card(eng, "Rapid Fire", zone=Zone.HAND), targets=[beast])
    _recompute(eng)
    assert "first_strike" in combat._obj_keywords(beast)
    assert beast._granted_parametric_keywords.get("rampage") is None and not beast.temp_parametric_keywords


def test_rapid_fire_carries_the_before_blockers_cast_window():
    eng = game()
    spell = card(eng, "Rapid Fire", zone=Zone.HAND)
    assert spell.cast_timing_restriction == {"before_blockers": True, "first_combat": True}


# -- Shaper Parasite ----------------------------------------------------------------------------------------------------

def _turn_up_parasite(eng):
    parasite = card(eng, "Shaper Parasite")
    eng.rules.turn_face_down(parasite, "morph")
    eng.rules.turn_face_up(parasite)
    eng.resolve_until_stable()
    return parasite


def test_shaper_parasite_chooses_the_pump_direction_on_resolution():
    for answer_id, expected in (("yes", (4, 0)), ("decline", (0, 4))):
        eng = game()
        victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
        _turn_up_parasite(eng)
        eng.resolve_pending_choice(str(victim.instance_id))  # the target, announced when the trigger is put on the stack
        eng.resolve_until_stable()
        assert eng.state.pending_choice["kind"] == "composite_optional"  # the direction, chosen as it resolves
        eng.resolve_pending_choice(answer_id)
        eng.resolve_until_stable()
        _recompute(eng)
        assert (victim.power, victim.toughness) == expected, answer_id


# -- Sparkspitter -------------------------------------------------------------------------------------------------------

def test_sparkspitter_makes_a_spark_elemental_that_is_sacrificed_at_the_end_step():
    eng = game()
    spitter = card(eng, "Sparkspitter")
    filler(eng, "Pitch", "Creature", zone=Zone.HAND)
    eng.state.player_by_id("p1").mana_pool.add_many({"R": 1})
    activate(eng, spitter, 0)
    answer(eng)  # the discarded card
    _recompute(eng)
    token = next(o for o in eng.state.battlefield if o.name == "Spark Elemental")
    assert (token.power, token.toughness) == (3, 1) and spitter.tapped
    assert {"trample", "haste"} <= combat._obj_keywords(token)
    step(eng, "end")
    assert token not in eng.state.battlefield


# -- Venarian Gold ------------------------------------------------------------------------------------------------------

def test_venarian_gold_locks_the_creature_until_the_sleep_counters_are_removed():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    aura = card(eng, "Venarian Gold", zone=Zone.HAND)
    cast(eng, aura, targets=[victim], x=1)
    assert victim.tapped and victim.counters.get("sleep") == 1
    _make_active(eng, "p2")
    eng._step_untap()
    assert victim.tapped  # sleeping: doesn't untap while it has a sleep counter
    step(eng, "upkeep", "p2")
    assert not victim.counters.get("sleep")
    eng._step_untap()
    assert not victim.tapped


# -- Exuberant Wolfbear -------------------------------------------------------------------------------------------------

def test_exuberant_wolfbear_sets_a_humans_base_power_and_toughness_to_its_own():
    eng = game()
    _make_active(eng, "p1")
    bear = card(eng, "Exuberant Wolfbear")
    human = filler(eng, "Human", "Creature — Human", power=1, toughness=1)
    attack(eng, [bear])
    answer(eng)  # target, then the "you may" (accepted)
    _recompute(eng)
    assert (bear.power, bear.toughness) == (4, 4) and (human.power, human.toughness) == (4, 4)


# -- Shape Stealer ------------------------------------------------------------------------------------------------------

def test_shape_stealer_copies_the_power_and_toughness_of_the_creature_it_blocks():
    eng = game()
    _make_active(eng, "p2")
    stealer = card(eng, "Shape Stealer", player="p1")
    big = filler(eng, "Big", "Creature — Ogre", player="p2", power=5, toughness=4)
    state = eng.state
    state.current_phase, state.current_step = "combat", "declare_attackers"
    eng.declare_attackers(state.active_player, [{"attacker": big, "defender": eng.legal_defenders_for(state.active_player)[0]}])
    eng.resolve_until_stable()
    state.current_step = "declare_blockers"
    eng.declare_blockers(state.player_by_id("p1"), [{"blocker": stealer, "attacker": big}])
    eng.resolve_until_stable()
    answer(eng)
    _recompute(eng)
    assert (stealer.power, stealer.toughness) == (5, 4)


# -- Riptide Mangler ----------------------------------------------------------------------------------------------------

def test_riptide_mangler_takes_the_targets_power_for_good():
    eng = game()
    mangler = card(eng, "Riptide Mangler")
    brute = filler(eng, "Brute", "Creature — Ogre", player="p2", power=6, toughness=6)
    base_toughness = mangler.toughness
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 2})
    activate(eng, mangler, 0, targets=[brute])
    _recompute(eng)
    assert (mangler.power, mangler.toughness) == (6, base_toughness)
    brute.counters["+1/+1"] = 2  # a later change to the target does not follow (RULE 611.2c)
    _recompute(eng)
    assert mangler.power == 6


# -- Inkfathom Witch ----------------------------------------------------------------------------------------------------

def test_inkfathom_witch_makes_only_unblocked_creatures_four_one():
    eng = game()
    _make_active(eng, "p1")
    witch = card(eng, "Inkfathom Witch")
    open_attacker = filler(eng, "Open", "Creature — Ogre", power=2, toughness=2)
    blocked = filler(eng, "Blocked", "Creature — Ogre", power=2, toughness=2)
    blocker = filler(eng, "Blocker", "Creature — Wall", player="p2", power=0, toughness=4)
    state = eng.state
    state.current_phase, state.current_step = "combat", "declare_attackers"
    d = eng.legal_defenders_for(state.active_player)[0]
    eng.declare_attackers(state.active_player, [{"attacker": open_attacker, "defender": d}, {"attacker": blocked, "defender": d}])
    eng.resolve_until_stable()
    state.current_step = "declare_blockers"
    eng.declare_blockers(state.player_by_id("p2"), [{"blocker": blocker, "attacker": blocked}])
    eng.resolve_until_stable()
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 1, "B": 1, "C": 2})
    activate(eng, witch, 0)
    _recompute(eng)
    assert (open_attacker.power, open_attacker.toughness) == (4, 1)
    assert (blocked.power, blocked.toughness) == (2, 2) and (witch.power, witch.toughness) == (1, 1)


# -- Moon Girl and Devil Dinosaur ---------------------------------------------------------------------------------------

def test_moon_girl_becomes_six_six_trampler_on_the_second_draw_and_draws_off_an_artifact():
    eng = game()
    moon = card(eng, "Moon Girl and Devil Dinosaur")
    p1 = eng.state.player_by_id("p1")
    eng.rules.draw(p1, 1)
    eng.resolve_until_stable()
    _recompute(eng)
    assert moon.power != 6
    eng.rules.draw(p1, 1)
    eng.resolve_until_stable()
    _recompute(eng)
    assert (moon.power, moon.toughness) == (6, 6) and "trample" in combat._obj_keywords(moon)
    hand = len(p1.hand)
    put_art = card(eng, "Sol Ring", zone=Zone.HAND)
    p1.hand[:] = [o for o in p1.hand if o is not put_art]
    put_art.zone = Zone.BATTLEFIELD
    eng.state.add_to_battlefield(put_art)
    enter(eng, put_art)
    assert len(p1.hand) == hand + 1


# -- Rampaging Growth ---------------------------------------------------------------------------------------------------

def test_rampaging_growth_fetches_a_basic_land_that_is_a_four_three_insect_until_end_of_turn():
    eng = game()
    forest = filler(eng, "Forest", "Basic Land — Forest", zone=Zone.LIBRARY)
    stack_library(eng, "p1", forest)
    cast(eng, card(eng, "Rampaging Growth", zone=Zone.HAND))
    answer(eng, pick=lambda choice: str(forest.instance_id))
    _recompute(eng)
    assert forest.zone == Zone.BATTLEFIELD and forest.is_land and forest.is_creature
    assert (forest.power, forest.toughness) == (4, 3) and forest.has_subtype("Insect")
    assert {"reach", "haste"} <= combat._obj_keywords(forest)


# -- Workshop Elders ----------------------------------------------------------------------------------------------------

def test_workshop_elders_animates_a_noncreature_artifact_with_four_counters_and_gives_artifact_creatures_flying():
    eng = game()
    _make_active(eng, "p1")
    elders = card(eng, "Workshop Elders")
    ring = filler(eng, "Rock", "Artifact", power=None, toughness=None)
    step(eng, "begin_combat")
    answer(eng)  # the target, then the "you may" (accepted)
    _recompute(eng)
    assert ring.is_creature and ring.is_artifact and (ring.power, ring.toughness) == (4, 4)
    assert "flying" in combat._obj_keywords(ring)
    assert "flying" not in combat._obj_keywords(elders)  # a plain creature, not an artifact


# -- Sita Varma, Masked Racer -------------------------------------------------------------------------------------------

def test_sita_varma_grows_by_x_and_sets_the_other_creatures_to_her_power():
    eng = game()
    sita = card(eng, "Sita Varma, Masked Racer")
    other = filler(eng, "Other", "Creature — Bear", power=1, toughness=1)
    foe = filler(eng, "Foe", "Creature — Bear", player="p2", power=1, toughness=1)
    eng.state.player_by_id("p1").mana_pool.add_many({"G": 2, "U": 1, "C": 3})
    activate(eng, sita, 0, x=3)
    answer(eng)
    _recompute(eng)
    assert (sita.power, sita.toughness) == (5, 6)  # printed 2/3 plus three counters
    assert (other.power, other.toughness) == (5, 5)
    assert (foe.power, foe.toughness) == (1, 1)
