"""PAR-342 hand-authored batch A: one-off cards whose wording no other open card shares, each executed on the real engine
with its real cached card.

RULE 402.2 (maximum hand size), 614.1c (enters tapped), 105.4 / 613.1e (color), 611.2b (floating effects).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, attack, card, cast, filler, game, main_phase, pick_label, stack_library, step


def _recompute(eng):
    eng.recompute_continuous_effects()


def _make_active(eng, player_id):
    """Hand the turn to ``player_id``: the active-player index and the turn record the casting checks read."""
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id


def _hand_max(eng, player_id):
    return continuous.set_maximum_hand_size(eng.state, eng.state.player_by_id(player_id))


def test_midnight_oil_hand_size_tracks_its_live_hour_counters():
    eng = game()
    oil = card(eng, "Midnight Oil")
    oil.counters["hour"] = 7
    assert _hand_max(eng, "p1") == 7 and _hand_max(eng, "p2") is None
    oil.counters["hour"] = 5
    assert _hand_max(eng, "p1") == 5
    oil.counters["hour"] = 0
    assert _hand_max(eng, "p1") == 0


def test_midnight_oil_draws_an_extra_card_and_removes_two_counters_at_your_draw_step():
    eng = game(library=10)
    oil = card(eng, "Midnight Oil")
    oil.counters["hour"] = 7
    p1 = eng.state.player_by_id("p1")
    before = len(p1.hand)
    step(eng, "draw")
    assert len(p1.hand) == before + 1 and oil.counters["hour"] == 5


def test_midnight_oil_makes_you_lose_one_life_per_discard():
    eng = game(library=10)
    card(eng, "Midnight Oil")
    p1 = eng.state.player_by_id("p1")
    fodder = filler(eng, "Fodder", "Creature", zone=Zone.HAND)
    life = p1.life
    eng.rules.discard(p1, 1)
    eng.resolve_until_stable()
    assert p1.life == life - 1


def test_cursed_rack_sets_only_the_chosen_opponents_hand_size_to_four():
    eng = game()
    rack = card(eng, "Cursed Rack")
    rack.chosen_player_id = "p2"
    assert _hand_max(eng, "p2") == 4 and _hand_max(eng, "p1") is None
    rack.controller_id = "p2"  # the choice is not changed when the Rack changes controllers
    assert _hand_max(eng, "p2") == 4
    assert _hand_max(eng, "p1") is None


def test_cursed_rack_chooses_an_opponent_as_it_enters():
    eng = game()
    rack = card(eng, "Cursed Rack", zone=Zone.HAND)
    cast(eng, rack)
    answer(eng)
    assert rack.zone == Zone.BATTLEFIELD and rack.chosen_player_id == "p2"
    assert _hand_max(eng, "p2") == 4


def test_shifting_sky_recolors_every_nonland_permanent_but_not_lands():
    eng = game()
    sky = card(eng, "Shifting Sky")
    sky.chosen_color = "R"
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    ring = filler(eng, "Ring", "Artifact")
    forest = filler(eng, "Wasteland", "Land")
    theirs = filler(eng, "Their Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    _recompute(eng)
    for obj in (bear, ring, theirs, sky):
        assert set(obj.colors) == {"R"}, obj.name
    assert not set(forest.colors)  # "nonland": a land stays colorless


def test_shifting_sky_does_nothing_until_a_color_is_chosen():
    eng = game()
    card(eng, "Shifting Sky")
    elves = card(eng, "Llanowar Elves")
    _recompute(eng)
    assert set(elves.colors) == {"G"}


def test_uphill_battle_taps_creatures_cast_by_opponents_but_not_yours_or_tokens():
    eng = game()
    card(eng, "Uphill Battle")
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2, zone=Zone.HAND)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2, zone=Zone.HAND)
    noncreature = filler(eng, "Their Ring", "Artifact", player="p2", zone=Zone.HAND)
    cast(eng, mine)
    assert mine.zone == Zone.BATTLEFIELD and not mine.tapped
    _make_active(eng, "p2")
    cast(eng, theirs)
    assert theirs.zone == Zone.BATTLEFIELD and theirs.tapped
    cast(eng, noncreature)
    assert noncreature.zone == Zone.BATTLEFIELD and not noncreature.tapped
    token_card = Card(id="goblin", name="Goblin", type_line="Token Creature — Goblin", power=1, toughness=1,
                      is_creature=True)
    (token,) = eng.rules.create_token("p2", token_card)
    assert token.zone == Zone.BATTLEFIELD and not token.tapped  # created, not played


def test_due_respect_taps_permanents_entering_this_turn_only_and_draws_a_card():
    eng = game(library=10)
    before_ring = filler(eng, "Early Ring", "Artifact")
    respect = card(eng, "Due Respect", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    hand_before = len(p1.hand)
    cast(eng, respect)
    assert len(p1.hand) == hand_before  # cast: -1 Due Respect, +1 drawn
    assert not before_ring.tapped  # entered before it resolved
    later = filler(eng, "Later Ring", "Artifact", zone=Zone.HAND)
    theirs = filler(eng, "Their Bear", "Creature — Bear", player="p2", power=1, toughness=1, zone=Zone.HAND)
    cast(eng, later)
    _make_active(eng, "p2")
    cast(eng, theirs)
    assert later.tapped and theirs.tapped


def test_eddymurk_crab_enters_tapped_only_when_it_is_not_your_turn():
    for owners_turn in (True, False):
        eng = game()
        if not owners_turn:
            _make_active(eng, "p2")
        crab = card(eng, "Eddymurk Crab", zone=Zone.HAND)
        cast(eng, crab)
        answer(eng, pick=lambda choice: "decline")  # tap up to two target creatures: none
        assert crab.zone == Zone.BATTLEFIELD
        assert crab.tapped is (not owners_turn)


def _declare_block(eng, attacker, blocker):
    state = eng.state
    state.current_phase, state.current_step = "combat", "declare_attackers"
    eng.declare_attackers(state.active_player, [{"attacker": attacker, "defender": eng.legal_defenders_for(state.active_player)[0]}])
    state.current_step = "declare_blockers"
    eng.declare_blockers(eng.state.player_by_id(blocker.controller_id), [{"blocker": blocker, "attacker": attacker}])
    eng.resolve_until_stable()


def test_elder_land_wurm_loses_defender_when_it_blocks_and_not_before():
    eng = game()
    wurm = card(eng, "Elder Land Wurm", player="p2", without=True)
    attacker = filler(eng, "Attacker", "Creature — Bear", power=1, toughness=1)
    _recompute(eng)
    assert combat.has(wurm, "defender") and combat.has(wurm, "trample")
    _declare_block(eng, attacker, wurm)
    _recompute(eng)
    assert not combat.has(wurm, "defender") and combat.has(wurm, "trample")


def test_ageless_sentinels_becomes_a_bird_giant_and_loses_defender_when_it_blocks_and_stays_so():
    eng = game()
    sentinels = card(eng, "Ageless Sentinels", player="p2", without=True)
    attacker = filler(eng, "Attacker", "Creature — Bear", power=1, toughness=1)
    _recompute(eng)
    assert continuous.has_subtype(sentinels, "Wall") and combat.has(sentinels, "defender")
    _declare_block(eng, attacker, sentinels)
    _recompute(eng)
    assert continuous.has_subtype(sentinels, "Bird") and continuous.has_subtype(sentinels, "Giant")
    assert not continuous.has_subtype(sentinels, "Wall") and not combat.has(sentinels, "defender")
    assert combat.has(sentinels, "flying")
    for _ in range(40):  # RULE 611.2a: no stated duration, so it outlasts the turn
        if eng.state.internal_turn.number > 1:
            break
        eng.advance_step()
    _recompute(eng)
    assert continuous.has_subtype(sentinels, "Bird") and not combat.has(sentinels, "defender")


def test_glistening_deluge_gives_minus_one_to_all_and_three_to_green_and_white_creatures():
    eng = game()
    green = card(eng, "Craw Wurm", without=True)  # 6/4 green
    white = card(eng, "Serra Angel", without=True)  # 4/4 white
    red = card(eng, "Hill Giant")  # 3/3 red
    both = card(eng, "Armada Wurm", without=True)  # 5/5 green and white
    deluge = card(eng, "Glistening Deluge", zone=Zone.HAND)
    _recompute(eng)
    cast(eng, deluge)
    _recompute(eng)
    assert (red.power, red.toughness) == (2, 2)
    assert (green.power, green.toughness) == (3, 1) and (white.power, white.toughness) == (1, 1)
    assert (both.power, both.toughness) == (2, 2)  # "and/or": a green-white creature gets the -2/-2 once, not twice


def test_nightcreep_makes_creatures_black_and_lands_swamps_until_end_of_turn():
    eng = game()
    elves = card(eng, "Llanowar Elves")
    forest = card(eng, "Forest")
    theirs = card(eng, "Mountain", player="p2")
    nightcreep = card(eng, "Nightcreep", zone=Zone.HAND)
    _recompute(eng)
    cast(eng, nightcreep)
    _recompute(eng)
    assert set(elves.colors) == {"B"}
    for land in (forest, theirs):
        assert continuous.has_subtype(land, "Swamp") and not continuous.has_subtype(land, "Forest")
    p1 = eng.state.player_by_id("p1")
    before = dict(p1.mana_pool.pool)
    eng.tap_for_mana(p1, forest)
    assert p1.mana_pool.pool["B"] == before["B"] + 1 and p1.mana_pool.pool["G"] == before["G"]  # a Swamp now: "{T}: Add {B}" only
    late = filler(eng, "Late Bear", "Creature — Bear", power=1, toughness=1)
    _recompute(eng)
    assert "B" not in set(late.colors)  # RULE 611.2c: only what was there as it resolved
    for _ in range(40):
        if eng.state.internal_turn.number > 1:
            break
        eng.advance_step()
    _recompute(eng)
    assert set(elves.colors) == {"G"} and continuous.has_subtype(forest, "Forest") and not continuous.has_subtype(forest, "Swamp")


def test_walking_sponge_removes_only_the_keyword_its_controller_picks_when_it_resolves():
    eng = game()
    sponge = card(eng, "Walking Sponge")
    dragon = card(eng, "Serra Angel", player="p2", without=True)
    _recompute(eng)
    assert combat.has(dragon, "flying") and combat.has(dragon, "vigilance")
    activate(eng, sponge, 0, targets=[dragon])
    answer(eng, pick=pick_label("flying"))
    _recompute(eng)
    assert not combat.has(dragon, "flying") and combat.has(dragon, "vigilance")


def test_neurok_transmuter_second_ability_needs_an_artifact_creature_and_makes_it_a_blue_nonartifact():
    eng = game()
    transmuter = card(eng, "Neurok Transmuter")
    golem = filler(eng, "Golem", "Artifact Creature — Golem", power=3, toughness=3)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    p1 = eng.state.player_by_id("p1")
    _recompute(eng)
    assert golem.is_artifact
    p1.mana_pool.add_many(RICH)
    try:
        main_phase(eng)
        eng.activate_ability(p1, transmuter, 1, targets=[bear])
        eng.resolve_until_stable()
        bear_targetable = True
    except ValueError:
        bear_targetable = False
    assert not bear_targetable  # RULE 115.2: a non-artifact creature is not a legal target
    activate(eng, transmuter, 1, targets=[golem])
    _recompute(eng)
    assert not golem.is_artifact and golem.is_creature and set(golem.colors) == {"U"}
    assert not set(bear.colors) == {"U"}


def test_bloodspore_thrinax_gives_each_other_creature_extra_counters_equal_to_its_own():
    eng = game()
    thrinax = card(eng, "Bloodspore Thrinax", without=True)
    thrinax.counters["+1/+1"] = 3
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2, zone=Zone.HAND)
    cast(eng, bear)
    assert bear.counters.get("+1/+1") == 3
    own = filler(eng, "Their Bear", "Creature — Bear", player="p2", power=2, toughness=2, zone=Zone.HAND)
    _make_active(eng, "p2")
    cast(eng, own)
    assert not own.counters.get("+1/+1")  # "you control": an opponent's creature is untouched
    assert thrinax.counters["+1/+1"] == 3  # "other": no counters on itself from its own clause


def test_karn_argent_defender_silences_enters_triggers_of_creatures_and_artifacts_only():
    eng = game(library=10)
    p1 = eng.state.player_by_id("p1")
    visionary = card(eng, "Elvish Visionary", zone=Zone.HAND)
    hand_before = len(p1.hand)
    cast(eng, visionary)
    assert len(p1.hand) == hand_before - 1 + 1  # drew: no Karn yet
    card(eng, "Karn, Argent Defender", without=True)
    second = card(eng, "Elvish Visionary", zone=Zone.HAND)
    hand_before = len(p1.hand)
    cast(eng, second)
    assert second.zone == Zone.BATTLEFIELD and len(p1.hand) == hand_before - 1  # its "when it enters" never triggered


def test_kill_switch_taps_all_other_artifacts_and_keeps_them_tapped_for_as_long_as_it_stays_tapped():
    eng = game()
    switch = card(eng, "Kill Switch")
    mine = filler(eng, "Ring", "Artifact")
    theirs = filler(eng, "Their Ring", "Artifact", player="p2")
    bear = filler(eng, "Bear", "Creature — Bear", power=1, toughness=1)
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    activate(eng, switch, 0)
    assert mine.tapped and theirs.tapped and switch.tapped and not bear.tapped
    bear.tapped = True
    _make_active(eng, "p2")
    eng._step_untap()  # RULE 502.3: their artifact does not untap while the Switch stays tapped
    assert theirs.tapped and switch.tapped
    _make_active(eng, "p1")
    eng._step_untap()  # the Switch itself untaps; the other artifact it locked stays tapped this once
    assert not switch.tapped and mine.tapped and not bear.tapped
    _make_active(eng, "p2")
    eng._step_untap()  # RULE 611.2b: the Switch untapped, so the lock ended for good
    assert not theirs.tapped
    _make_active(eng, "p1")
    eng._step_untap()
    assert not mine.tapped


def test_fendeep_summoner_turns_up_to_two_swamps_into_3_5_treefolk_warrior_lands_until_end_of_turn():
    eng = game()
    summoner = card(eng, "Fendeep Summoner")
    swamp_a = card(eng, "Swamp")
    swamp_b = card(eng, "Swamp", player="p2")
    forest = card(eng, "Forest")
    try:
        activate(eng, summoner, 0, targets=[forest])
        forest_legal = True
    except ValueError:
        forest_legal = False
    assert not forest_legal  # RULE 115.2: only Swamps can be targeted
    activate(eng, summoner, 0, targets=[swamp_a, swamp_b])
    _recompute(eng)
    for swamp in (swamp_a, swamp_b):
        assert swamp.is_creature and swamp.is_land and (swamp.power, swamp.toughness) == (3, 5)
        assert continuous.has_subtype(swamp, "Treefolk") and continuous.has_subtype(swamp, "Warrior")
        assert continuous.has_subtype(swamp, "Swamp")  # "in addition to their other types"
    for _ in range(40):
        if eng.state.internal_turn.number > 1:
            break
        eng.advance_step()
    _recompute(eng)
    assert not swamp_a.is_creature and not swamp_b.is_creature


def test_nissa_worldwaker_ultimate_fetches_any_number_of_basics_as_permanent_4_4_trample_elemental_lands():
    eng = game(library=6)
    nissa = card(eng, "Nissa, Worldwaker")
    nissa.counters["loyalty"] = 7
    p1 = eng.state.player_by_id("p1")
    lands_before = len([o for o in eng.state.battlefield if o.controller_id == "p1" and o.is_land])
    activate(eng, nissa, 2)
    answer(eng, limit=30)  # take every basic the search offers
    _recompute(eng)
    fetched = [o for o in eng.state.battlefield if o.controller_id == "p1" and o.is_land]
    assert len(fetched) > lands_before  # "any number": the search put basics onto the battlefield
    for land in fetched:
        assert land.is_creature and (land.power, land.toughness) == (4, 4)
        assert combat.has(land, "trample") and continuous.has_subtype(land, "Elemental")
    assert len(fetched) == 6 and not p1.library  # the whole deck of basics came out
    assert nissa.counters.get("loyalty", 0) == 0


def test_kolodin_saddles_only_the_mount_that_entered_until_end_of_turn():
    eng = game()
    card(eng, "Kolodin, Triumph Caster")
    other = filler(eng, "Rider", "Creature — Human", power=1, toughness=1)
    mount = filler(eng, "Pony", "Creature — Mount", power=2, toughness=2, zone=Zone.HAND)
    cast(eng, mount)
    turn = eng.state.internal_turn.number
    assert mount.zone == Zone.BATTLEFIELD and mount.saddled_until_turn == turn
    assert other.saddled_until_turn != turn  # "it": the entering Mount, not every creature
    assert combat.has(mount, "haste")  # "Mounts and Vehicles you control have haste"


def test_quick_draw_pumps_my_creature_and_strips_first_and_double_strike_from_the_target_opponents_creatures():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    first = card(eng, "Youthful Knight", player="p2", without=True)  # first strike
    double = card(eng, "Fencing Ace", player="p2", without=True)  # double strike
    plain = filler(eng, "Plain", "Creature — Bear", player="p2", power=2, toughness=2)
    draw = card(eng, "Quick Draw", zone=Zone.HAND)
    _recompute(eng)
    assert combat.has(first, "first_strike") and combat.has(double, "double_strike")
    cast(eng, draw, targets=[mine, eng.state.player_by_id("p2")])
    _recompute(eng)
    assert (mine.power, mine.toughness) == (3, 3) and combat.has(mine, "first_strike")
    assert not combat.has(first, "first_strike") and not combat.has(double, "double_strike")
    assert plain.power == 2


def _triskaidekaphobia_upkeep(eng, mode_label):
    step(eng, "upkeep")
    answer(eng, pick=pick_label(mode_label))
    eng.resolve_until_stable()


def test_triskaidekaphobia_makes_exactly_thirteen_lose_then_everyone_gains_one():
    eng = game()
    card(eng, "Triskaidekaphobia")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    p1.life, p2.life = 13, 14
    _triskaidekaphobia_upkeep(eng, "erhält jeder")
    assert p1.has_lost and not p2.has_lost  # 13 exactly loses; the 14-life player survives
    assert p2.life == 15  # "then each player gains 1 life"


def test_triskaidekaphobia_second_mode_makes_everyone_lose_one_after_the_check():
    eng = game()
    card(eng, "Triskaidekaphobia")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    p1.life, p2.life = 14, 13
    _triskaidekaphobia_upkeep(eng, "verliert jeder")
    assert p2.has_lost and not p1.has_lost
    assert p1.life == 13  # the check came first, so the player dropping to 13 is not eliminated this time

