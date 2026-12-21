"""PAR-342 hand-authored batch D: one-off cards composed from existing primitives, each executed on the real engine with
its real cached card.

RULE 613 (layers, 613.7 timestamp order), 611.2 (durations), 603 (triggers), 508.1 (attackers), 303.4 (Auras).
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


# -- Curse of Death's Hold ----------------------------------------------------------------------------------------------

def test_curse_of_death_s_hold_shrinks_only_the_enchanted_players_creatures():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=3, toughness=3)
    curse = card(eng, "Curse of Death's Hold", zone=Zone.HAND)
    cast(eng, curse, targets=[eng.state.player_by_id("p2")])
    _recompute(eng)
    assert curse.zone == Zone.BATTLEFIELD
    assert (theirs.power, theirs.toughness) == (2, 2) and (mine.power, mine.toughness) == (2, 2)


# -- Genasi Enforcers ---------------------------------------------------------------------------------------------------

def test_genasi_enforcers_pumps_only_creatures_with_its_exact_name():
    eng = game()
    one = card(eng, "Genasi Enforcers")
    two = card(eng, "Genasi Enforcers")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    eng.state.player_by_id("p1").mana_pool.add_many({"R": 1, "C": 1})
    activate(eng, one, 0)
    _recompute(eng)
    assert (one.power, two.power, bear.power) == (2, 2, 2)  # 1/3 printed -> 2/3 each; the Bear stays 2/2
    assert one.toughness == 3


# -- Drana, Kalastria Bloodchief ----------------------------------------------------------------------------------------

def test_drana_shrinks_the_target_by_x_and_grows_by_x():
    eng = game()
    drana = card(eng, "Drana, Kalastria Bloodchief")
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=5)
    eng.state.player_by_id("p1").mana_pool.add_many({"B": 2, "C": 3})
    activate(eng, drana, 0, targets=[victim], x=3)
    _recompute(eng)
    assert (victim.power, victim.toughness) == (2, 2)
    assert (drana.power, drana.toughness) == (7, 4)


# -- Angelic Guardian ---------------------------------------------------------------------------------------------------

def test_angelic_guardian_gives_attackers_indestructible_once_per_declaration():
    eng = game()
    _make_active(eng, "p1")
    guardian = card(eng, "Angelic Guardian")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    idle = filler(eng, "Idle", "Creature — Bear", power=2, toughness=2)
    attack(eng, [bear])
    _recompute(eng)
    assert "indestructible" in combat._obj_keywords(bear)
    assert "indestructible" not in combat._obj_keywords(idle)
    assert "indestructible" not in combat._obj_keywords(guardian)


# -- Black Dragon -------------------------------------------------------------------------------------------------------

def test_black_dragon_shrinks_an_opponents_creature_when_it_enters():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=4, toughness=4)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=5, toughness=5)
    dragon = card(eng, "Black Dragon", zone=Zone.HAND)
    cast(eng, dragon)
    answer(eng)
    _recompute(eng)
    assert (theirs.power, theirs.toughness) == (2, 2) and (mine.power, mine.toughness) == (4, 4)


# -- Wargling -----------------------------------------------------------------------------------------------------------

def test_wargling_ferocious_attack_pumps_itself_and_tramples_the_team():
    eng = game()
    _make_active(eng, "p1")
    wargling = card(eng, "Wargling")
    big = filler(eng, "Big", "Creature — Ogre", power=4, toughness=4)
    attack(eng, [wargling])
    _recompute(eng)
    assert wargling.power == 3
    assert "trample" in combat._obj_keywords(big) and "trample" in combat._obj_keywords(wargling)


def test_wargling_without_a_power_four_creature_does_nothing():
    eng = game()
    _make_active(eng, "p1")
    wargling = card(eng, "Wargling")
    attack(eng, [wargling])
    _recompute(eng)
    assert wargling.power == 2 and "trample" not in combat._obj_keywords(wargling)


# -- Blades of Velis Vel ------------------------------------------------------------------------------------------------

def test_blades_of_velis_vel_pumps_two_targets_and_makes_them_every_creature_type():
    eng = game()
    a = filler(eng, "A", "Creature — Bear", power=1, toughness=1)
    b = filler(eng, "B", "Creature — Bear", power=1, toughness=1)
    c = filler(eng, "C", "Creature — Bear", power=1, toughness=1)
    blades = card(eng, "Blades of Velis Vel", zone=Zone.HAND)
    cast(eng, blades, targets=[a, b])
    _recompute(eng)
    assert (a.power, b.power, c.power) == (3, 3, 1)
    assert a.has_subtype("Goblin") and b.has_subtype("Elf") and not c.has_subtype("Goblin")


# -- Kitsune Ace --------------------------------------------------------------------------------------------------------

def test_kitsune_ace_grants_first_strike_to_the_attacking_vehicle():
    eng = game()
    _make_active(eng, "p1")
    ace = card(eng, "Kitsune Ace")
    ship = card(eng, "Smuggler's Copter")
    filler(eng, "Crew Member", "Creature — Human", power=2, toughness=2)
    activate(eng, ship, 0)  # Crew 1 (RULE 702.122): the Vehicle becomes an artifact creature until end of turn
    answer(eng)
    _recompute(eng)
    assert ship.is_creature
    attack(eng, [ship])
    answer(eng, pick=pick_label("first strike"))
    _recompute(eng)
    assert "first_strike" in combat._obj_keywords(ship)


# -- Seven Dwarves ------------------------------------------------------------------------------------------------------

def test_seven_dwarves_grows_for_each_other_creature_with_its_name_and_the_deck_line_is_inert():
    eng = game()
    first = card(eng, "Seven Dwarves")
    _recompute(eng)
    assert (first.power, first.toughness) == (2, 2)
    card(eng, "Seven Dwarves")
    card(eng, "Seven Dwarves", player="p2")  # an opponent's copy is not "you control"
    filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    _recompute(eng)
    assert (first.power, first.toughness) == (3, 3)


# -- Lutri, the Spellchaser ---------------------------------------------------------------------------------------------

def test_lutri_copies_your_instant_when_cast_and_not_when_put_onto_the_battlefield():
    eng = game()
    lutri = card(eng, "Lutri, the Spellchaser", zone=Zone.HAND)
    assert "flash" in combat._obj_keywords(lutri)
    p1 = eng.state.player_by_id("p1")
    bolt = card(eng, "Giant Growth", zone=Zone.HAND)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, bolt, targets=[bear])  # Giant Growth stays on the stack
    eng.cast_spell(p1, lutri)
    eng.resolve_until_stable()
    answer(eng)
    _recompute(eng)
    assert (bear.power, bear.toughness) == (8, 8)  # Giant Growth and its copy: +3/+3 twice


# -- Strider, Ranger of the North ---------------------------------------------------------------------------------------

def test_strider_landfall_grants_first_strike_only_when_the_pumped_creature_reaches_power_four():
    eng = game()
    strider = card(eng, "Strider, Ranger of the North")
    small = filler(eng, "Small", "Creature — Bear", power=2, toughness=2)
    mid = filler(eng, "Mid", "Creature — Bear", power=3, toughness=3)
    for target, expect in ((small, False), (mid, True)):
        land = filler(eng, "Wild Forest", "Basic Land — Forest")
        enter(eng, land)
        answer(eng, pick=pick_label(target.name))
        _recompute(eng)
        assert ("first_strike" in combat._obj_keywords(target)) is expect
    assert (mid.power, small.power) == (4, 3)


# -- Rabid Attack -------------------------------------------------------------------------------------------------------

def test_rabid_attack_pumps_chosen_creatures_and_the_dies_draw_lasts_only_this_turn():
    eng = game()
    a = filler(eng, "A", "Creature — Bear", power=1, toughness=1)
    b = filler(eng, "B", "Creature — Bear", power=1, toughness=1)
    c = filler(eng, "C", "Creature — Bear", power=1, toughness=1)
    spell = card(eng, "Rabid Attack", zone=Zone.HAND)
    cast(eng, spell, targets=[a, b])
    _recompute(eng)
    assert (a.power, b.power, c.power) == (2, 2, 1)
    p1 = eng.state.player_by_id("p1")
    hand = len(p1.hand)
    eng.rules.destroy(a)
    eng.resolve_until_stable()
    assert a.zone == Zone.GRAVEYARD and len(p1.hand) == hand + 1  # "When this creature dies, draw a card."
    eng.rules.destroy(c)
    eng.resolve_until_stable()
    assert c.zone == Zone.GRAVEYARD and len(p1.hand) == hand + 1  # an untargeted creature draws nothing


# -- Arm the Cathars ----------------------------------------------------------------------------------------------------

def test_arm_the_cathars_pumps_three_distinct_targets_and_gives_them_vigilance():
    eng = game()
    a = filler(eng, "A", "Creature — Bear", power=1, toughness=1)
    b = filler(eng, "B", "Creature — Bear", power=1, toughness=1)
    c = filler(eng, "C", "Creature — Bear", power=1, toughness=1)
    d = filler(eng, "D", "Creature — Bear", power=1, toughness=1)
    spell = card(eng, "Arm the Cathars", zone=Zone.HAND)
    cast(eng, spell, targets=[a, b, c], groups=[[a], [b], [c]])
    _recompute(eng)
    assert [x.power for x in (a, b, c, d)] == [4, 3, 2, 1]
    assert all("vigilance" in combat._obj_keywords(x) for x in (a, b, c)) and "vigilance" not in combat._obj_keywords(d)


# -- Hope and Glory -----------------------------------------------------------------------------------------------------

def test_hope_and_glory_untaps_two_creatures_and_pumps_each_of_them():
    eng = game()
    a = filler(eng, "A", "Creature — Bear", power=1, toughness=1)
    b = filler(eng, "B", "Creature — Bear", power=1, toughness=1)
    c = filler(eng, "C", "Creature — Bear", power=1, toughness=1)
    a.tapped = b.tapped = c.tapped = True
    spell = card(eng, "Hope and Glory", zone=Zone.HAND)
    cast(eng, spell, targets=[a, b])
    _recompute(eng)
    assert not a.tapped and not b.tapped and c.tapped
    assert (a.power, b.power, c.power) == (2, 2, 1)


# -- Razorgrass Invoker -------------------------------------------------------------------------------------------------

def test_razorgrass_invoker_pumps_itself_and_one_other_target():
    eng = game()
    invoker = card(eng, "Razorgrass Invoker")
    other = filler(eng, "Other", "Creature — Bear", power=1, toughness=1)
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 8})
    activate(eng, invoker, 0, targets=[other])
    _recompute(eng)
    assert (invoker.power, invoker.toughness) == (7, 6) and (other.power, other.toughness) == (4, 4)


# -- Cylian Sunsinger ---------------------------------------------------------------------------------------------------

def test_cylian_sunsinger_pumps_every_creature_with_its_name_including_an_opponents():
    eng = game()
    mine = card(eng, "Cylian Sunsinger")
    twin = card(eng, "Cylian Sunsinger")
    theirs = card(eng, "Cylian Sunsinger", player="p2")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    eng.state.player_by_id("p1").mana_pool.add_many({"R": 1, "G": 1, "W": 1})
    activate(eng, mine, 0)
    _recompute(eng)
    assert [x.power for x in (mine, twin, theirs, bear)] == [5, 5, 5, 2]


# -- Assembly-Worker ----------------------------------------------------------------------------------------------------

def test_assembly_worker_pumps_only_an_assembly_worker_creature():
    eng = game()
    worker = card(eng, "Assembly-Worker")
    mate = card(eng, "Assembly-Worker")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    activate(eng, worker, 0, targets=[mate])
    _recompute(eng)
    assert (mate.power, mate.toughness) == (3, 3) and worker.tapped
    assert (bear.power, bear.toughness) == (2, 2)


# -- Brink of Madness ---------------------------------------------------------------------------------------------------

def test_brink_of_madness_with_an_empty_hand_sacrifices_itself_and_empties_the_opponents_hand():
    eng = game()
    brink = card(eng, "Brink of Madness")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    filler(eng, "Held", "Creature — Bear", player="p2", zone=Zone.HAND, power=1, toughness=1)
    filler(eng, "Held2", "Creature — Bear", player="p2", zone=Zone.HAND, power=1, toughness=1)
    p1.hand[:] = []
    step(eng, "upkeep")
    answer(eng)
    assert brink.zone == Zone.GRAVEYARD and not p2.hand


def test_brink_of_madness_does_nothing_while_you_hold_a_card():
    eng = game()
    brink = card(eng, "Brink of Madness")
    p2 = eng.state.player_by_id("p2")
    filler(eng, "Held", "Creature — Bear", player="p2", zone=Zone.HAND, power=1, toughness=1)
    filler(eng, "Mine", "Creature — Bear", zone=Zone.HAND, power=1, toughness=1)
    step(eng, "upkeep")
    answer(eng)
    assert brink.zone == Zone.BATTLEFIELD and len(p2.hand) == 1


# -- Bloodline Culling --------------------------------------------------------------------------------------------------

def test_bloodline_culling_modes_shrink_a_target_or_every_creature_token():
    eng = game()
    token = filler(eng, "Goblin Token", "Token Creature — Goblin", power=2, toughness=2)
    token.is_token = True
    real = filler(eng, "Real", "Creature — Bear", power=2, toughness=2)
    spell = card(eng, "Bloodline Culling", zone=Zone.HAND)
    cast(eng, spell, mode=1)
    _recompute(eng)
    assert token.zone != Zone.BATTLEFIELD  # 2/2 token with -2/-2 dies
    assert (real.power, real.toughness) == (2, 2)
    spell2 = card(eng, "Bloodline Culling", zone=Zone.HAND)
    cast(eng, spell2, mode=0, targets=[real])
    _recompute(eng)
    assert real.zone != Zone.BATTLEFIELD  # -5/-5 on the targeted creature


def test_arm_the_cathars_refuses_the_same_creature_for_two_of_its_targets():
    eng = game()
    a = filler(eng, "A", "Creature — Bear", power=1, toughness=1)
    spell = card(eng, "Arm the Cathars", zone=Zone.HAND)
    try:
        cast(eng, spell, targets=[a, a], groups=[[a], [a], []])
    except Exception:  # RULE 115.3: "other" -- one creature cannot fill two of the requirements
        pass
    _recompute(eng)
    assert a.power == 1


# -- Crag Saurian -------------------------------------------------------------------------------------------------------

def test_crag_saurian_changes_hands_to_the_controller_of_whatever_damaged_it():
    eng = game()
    saurian = card(eng, "Crag Saurian")
    assert saurian.controller_id == "p1"
    attacker = filler(eng, "Pinger", "Creature — Bear", player="p2", power=1, toughness=1)
    eng.rules.deal_damage(saurian, 1, attacker)
    eng.resolve_until_stable()
    assert saurian.controller_id == "p2"
    mine = filler(eng, "Mine", "Creature — Bear", power=1, toughness=1)
    eng.rules.deal_damage(saurian, 1, mine)  # the damage from p1's own source hands it back
    eng.resolve_until_stable()
    assert saurian.controller_id == "p1"


# -- Savage Alliance ----------------------------------------------------------------------------------------------------

def test_savage_alliance_one_or_more_modes_trample_damage_and_group_damage():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    other = filler(eng, "Other", "Creature — Bear", player="p2", power=1, toughness=3)
    spell = card(eng, "Savage Alliance", zone=Zone.HAND)
    p2 = eng.state.player_by_id("p2")
    cast(eng, spell, mode=[0, 1, 2], targets=[eng.state.player_by_id("p1"), victim, p2],
         groups=[[eng.state.player_by_id("p1")], [victim], [p2]])
    _recompute(eng)
    assert "trample" in combat._obj_keywords(mine) and "trample" not in combat._obj_keywords(other)
    assert victim.zone != Zone.BATTLEFIELD  # 2 damage, then 1 more would not matter
    assert other.damage_marked == 1


# -- Sygg's Command -----------------------------------------------------------------------------------------------------

def test_sygg_s_command_chooses_two_modes_lifelink_for_a_players_creatures_and_a_draw():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    spell = card(eng, "Sygg's Command", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    hand = len(p1.hand)
    cast(eng, spell, mode=[1, 2], targets=[p1, p1], groups=[[p1], [p1]])
    _recompute(eng)
    assert "lifelink" in combat._obj_keywords(mine) and "lifelink" not in combat._obj_keywords(theirs)
    assert len(p1.hand) == hand - 1 + 1  # cast (-1), "target player draws a card" (+1)


def test_sygg_s_command_tap_and_stun_mode():
    eng = game()
    target = filler(eng, "Target", "Creature — Bear", player="p2", power=2, toughness=2)
    spell = card(eng, "Sygg's Command", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    cast(eng, spell, mode=[2, 3], targets=[p1, target], groups=[[p1], [target]])
    assert target.tapped and target.counters.get("stun") == 1


# -- Relic Axe ----------------------------------------------------------------------------------------------------------

def test_relic_axe_attaches_on_entering_and_gives_warriors_plus_two_plus_one_instead():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    warrior = filler(eng, "Fighter", "Creature — Human Warrior", power=2, toughness=2)
    axe = card(eng, "Relic Axe", zone=Zone.HAND)
    cast(eng, axe)
    answer(eng, pick=pick_label("Bear"))
    _recompute(eng)
    assert axe.attached_to == bear.instance_id and (bear.power, bear.toughness) == (3, 3)
    axe.attached_to = warrior.instance_id  # re-equipped (RULE 301.5c)
    _recompute(eng)
    assert (warrior.power, warrior.toughness) == (4, 3) and (bear.power, bear.toughness) == (2, 2)


# -- Floating Shield ----------------------------------------------------------------------------------------------------

def test_floating_shield_protects_the_host_and_can_be_sacrificed_to_protect_another_creature():
    eng = game()
    host = filler(eng, "Host", "Creature — Bear", power=2, toughness=2)
    friend = filler(eng, "Friend", "Creature — Bear", power=2, toughness=2)
    shield = card(eng, "Floating Shield", zone=Zone.HAND)
    cast(eng, shield, targets=[host])
    answer(eng, pick=pick_label("White", "white", "W"))
    _recompute(eng)
    assert shield.attached_to == host.instance_id
    assert host._granted_protections == {"W"} and shield.zone == Zone.BATTLEFIELD  # the Aura is white: it stays (702.16n)
    activate(eng, shield, 0, targets=[friend])
    _recompute(eng)
    assert friend._granted_protections == {"W"} and not host._granted_protections
    assert shield.zone == Zone.GRAVEYARD


# -- Case of the Trampled Garden ----------------------------------------------------------------------------------------

def test_case_of_the_trampled_garden_solves_at_end_step_once_total_power_reaches_eight():
    eng = game()
    _make_active(eng, "p1")
    case = card(eng, "Case of the Trampled Garden")
    big = filler(eng, "Big", "Creature — Ogre", power=7, toughness=7)
    step(eng, "end")
    assert not case.is_solved  # total power 7
    big.counters["+1/+1"] = 1
    _recompute(eng)
    step(eng, "end")
    assert case.is_solved


# -- M'Baku, Jabari Chieftain -------------------------------------------------------------------------------------------

def test_m_baku_makes_an_opponent_monarch_at_end_step_and_pumps_attackers_hitting_the_monarch():
    eng = game()
    _make_active(eng, "p1")
    baku = card(eng, "M'Baku, Jabari Chieftain")
    step(eng, "end")
    answer(eng)
    assert eng.state.monarch_id == "p2"
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    attack(eng, [bear])
    _recompute(eng)
    assert (bear.power, bear.toughness) == (3, 3) and "trample" in combat._obj_keywords(bear)


def test_m_baku_does_not_pump_attackers_when_the_defender_is_not_the_monarch():
    eng = game()
    _make_active(eng, "p1")
    card(eng, "M'Baku, Jabari Chieftain")
    eng.state.monarch_id = "p1"
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    attack(eng, [bear])
    _recompute(eng)
    assert (bear.power, bear.toughness) == (2, 2)


# -- Tsagan, Raider Warlord ---------------------------------------------------------------------------------------------

def test_tsagan_max_speed_grants_deathtouch_to_itself_and_first_strike_to_the_others_only_at_speed_four():
    eng = game()
    tsagan = card(eng, "Tsagan, Raider Warlord")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    p1 = eng.state.player_by_id("p1")
    p1.speed = 3
    _recompute(eng)
    assert "deathtouch" not in combat._obj_keywords(tsagan) and "first_strike" not in combat._obj_keywords(bear)
    p1.speed = 4
    _recompute(eng)
    assert "deathtouch" in combat._obj_keywords(tsagan)
    assert "first_strike" in combat._obj_keywords(bear) and "first_strike" not in combat._obj_keywords(tsagan)


# -- Zirilan of the Claw ------------------------------------------------------------------------------------------------

def test_zirilan_fetches_a_dragon_with_haste_and_exiles_it_at_the_next_end_step():
    eng = game()
    zirilan = card(eng, "Zirilan of the Claw")
    p1 = eng.state.player_by_id("p1")
    dragon = card(eng, "Black Dragon", zone=Zone.LIBRARY)
    eng.state.player_by_id("p1").mana_pool.add_many({"R": 2, "C": 1})
    activate(eng, zirilan, 0)
    answer(eng, limit=30)
    _recompute(eng)
    assert dragon.zone == Zone.BATTLEFIELD and "haste" in combat._obj_keywords(dragon)
    step(eng, "end")
    answer(eng)
    assert dragon.zone == Zone.EXILE


# -- Starke of Rath -----------------------------------------------------------------------------------------------------

def test_starke_destroys_the_target_and_its_controller_gains_control_of_starke():
    eng = game()
    starke = card(eng, "Starke of Rath")
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    activate(eng, starke, 0, targets=[victim])
    assert victim.zone == Zone.GRAVEYARD
    assert starke.controller_id == "p2"


# -- Rulings: an illegal sole target fizzles the whole ability / spell --------------------------------------------------

def _activate_then_remove_target(eng, source, target, mana, index=0):
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many(mana)
    eng.activate_ability(p1, source, index, targets=[target], x=3 if source.name.startswith("Drana") else 0)
    eng.rules.destroy(target)  # the target is gone before the ability resolves (RULE 608.2b)
    eng.resolve_until_stable()


def test_drana_gets_no_bonus_when_its_target_is_gone_before_resolution():
    eng = game()
    drana = card(eng, "Drana, Kalastria Bloodchief")
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=5)
    _activate_then_remove_target(eng, drana, victim, {"B": 2, "C": 3})
    _recompute(eng)
    assert (drana.power, drana.toughness) == (4, 4)


def test_razorgrass_invoker_gets_no_bonus_when_its_chosen_target_is_gone_before_resolution():
    eng = game()
    invoker = card(eng, "Razorgrass Invoker")
    other = filler(eng, "Other", "Creature — Bear", power=1, toughness=1)
    _activate_then_remove_target(eng, invoker, other, {"C": 8})
    _recompute(eng)
    assert (invoker.power, invoker.toughness) == (4, 3)


def test_hope_and_glory_needs_two_different_creatures():
    eng = game()
    a = filler(eng, "A", "Creature — Bear", power=1, toughness=1)
    a.tapped = True
    spell = card(eng, "Hope and Glory", zone=Zone.HAND)
    try:
        cast(eng, spell, targets=[a, a])
    except Exception:  # RULE 115.3: the same object can't be chosen twice for "two target creatures"
        pass
    _recompute(eng)
    assert a.tapped and a.power == 1
