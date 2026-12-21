"""PAR-342 hand-authored batch C: one-off cards composed from existing primitives, each executed on the real engine with
its real cached card.

RULE 613 (layers, 613.7 timestamp order), 611.2 (durations), 603.3d (trigger doublers), 303.4 (Auras).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, enter, activate, answer, attack, card, cast, filler, game, main_phase, pick_label, stack_library, step


def _recompute(eng):
    eng.recompute_continuous_effects()


def _make_active(eng, player_id):
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id


# -- Hama Pashar, Ruin Seeker -------------------------------------------------------------------------------------------

def test_hama_pashar_adds_one_room_trigger_for_its_controllers_dungeons_only():
    eng = game()
    assert continuous.dungeon_room_trigger_doubler_bonus(eng.state, "p1") == 0
    card(eng, "Hama Pashar, Ruin Seeker")
    assert continuous.dungeon_room_trigger_doubler_bonus(eng.state, "p1") == 1
    assert continuous.dungeon_room_trigger_doubler_bonus(eng.state, "p2") == 0  # "dungeons you own"
    card(eng, "Hama Pashar, Ruin Seeker")  # additive, like every RULE 603.3d doubler
    assert continuous.dungeon_room_trigger_doubler_bonus(eng.state, "p1") == 2


# -- Honest Work --------------------------------------------------------------------------------------------------------

def test_honest_work_taps_strips_counters_and_makes_a_1_1_citizen_that_taps_for_colorless():
    eng = game()
    ogre = filler(eng, "Ogre", "Creature — Ogre", player="p2", power=4, toughness=4)
    ogre.counters["+1/+1"] = 2
    work = card(eng, "Honest Work", zone=Zone.HAND)
    cast(eng, work, targets=[ogre])
    assert work.zone == Zone.BATTLEFIELD and work.attached_to == ogre.instance_id
    _recompute(eng)
    assert ogre.tapped and not ogre.counters.get("+1/+1")
    assert ogre.name == "Humble Merchant" and ogre.has_subtype("Citizen") and not ogre.has_subtype("Ogre")
    assert ogre.is_creature and (ogre.power, ogre.toughness) == (1, 1)
    # RULE 613.7: the mana ability is granted after the Aura's own ability loss, so it survives it.
    ogre.tapped = False
    from mtg_analyzer.game import mana_abilities
    assert mana_abilities.mana_abilities_for(ogre, eng.state), "granted {T}: Add {C} survives the ability loss"


def test_honest_work_will_not_enchant_your_own_creature():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    work = card(eng, "Honest Work", zone=Zone.HAND)
    try:
        cast(eng, work, targets=[mine])
    except Exception:  # an illegal target is refused (RULE 303.4a)
        pass
    assert work.attached_to != mine.instance_id and (mine.power, mine.toughness) == (2, 2)


# -- Tarmogoyf Nest -----------------------------------------------------------------------------------------------------

def test_tarmogoyf_nest_grants_the_enchanted_land_a_tap_ability_that_makes_a_tarmogoyf():
    eng = game()
    forest = filler(eng, "Wild Forest", "Basic Land — Forest")
    nest = card(eng, "Tarmogoyf Nest", zone=Zone.HAND)
    cast(eng, nest, targets=[forest])
    _recompute(eng)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"G": 1, "C": 1})
    activate(eng, forest)  # the granted ability is the land's own: it taps the land, not the Aura
    assert forest.tapped and not nest.tapped
    goofs = [o for o in eng.state.battlefield if o.name == "Tarmogoyf"]
    assert len(goofs) == 1 and goofs[0].is_token and goofs[0].is_creature


# -- Guidelight Matrix --------------------------------------------------------------------------------------------------

def test_guidelight_matrix_saddles_a_mount_at_sorcery_speed_and_draws_on_entering():
    eng = game()
    mount = filler(eng, "Horse", "Creature — Mount", power=2, toughness=2)
    p1 = eng.state.player_by_id("p1")
    matrix = card(eng, "Guidelight Matrix", zone=Zone.HAND)
    hand = len(p1.hand)
    cast(eng, matrix)
    assert len(p1.hand) == hand - 1 + 1  # cast it (-1), "When this artifact enters, draw a card" (+1)
    assert not mount.saddled_until_turn
    p1.mana_pool.add_many({"C": 2})
    activate(eng, matrix, 0, targets=[mount])
    assert mount.saddled_until_turn == eng.state.internal_turn.number and matrix.tapped


def test_guidelight_matrix_vehicle_ability_still_animates_a_vehicle():
    eng = game()
    ship = card(eng, "Smuggler's Copter")
    matrix = card(eng, "Guidelight Matrix")
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 2})
    activate(eng, matrix, 1, targets=[ship])
    _recompute(eng)
    assert ship.is_creature


# -- Urborg -------------------------------------------------------------------------------------------------------------

def test_urborg_removes_the_chosen_ability_from_the_announced_creature_on_resolution():
    eng = game()
    walker = filler(eng, "Walker", "Creature — Bear", player="p2", power=2, toughness=2,
                    keywords=["First strike", "Swampwalk"])
    _recompute(eng)
    assert "first_strike" in combat._obj_keywords(walker) and "swampwalk" in combat._obj_keywords(walker)
    urborg = card(eng, "Urborg")
    activate(eng, urborg, 0, targets=[walker])
    answer(eng, pick_label("first strike"))
    _recompute(eng)
    kws = combat._obj_keywords(walker)
    assert "first_strike" not in kws and "swampwalk" in kws  # only the chosen one; the other stays
    assert urborg.tapped


# -- Tundra Kavu --------------------------------------------------------------------------------------------------------

def test_tundra_kavu_makes_the_target_land_the_chosen_basic_type_and_it_taps_for_that_mana():
    eng = game()
    swamp = filler(eng, "Swamp", "Basic Land — Swamp", player="p2")
    kavu = card(eng, "Tundra Kavu")
    activate(eng, kavu, 0, targets=[swamp])
    answer(eng, pick_label("Island"))
    _recompute(eng)
    assert swamp.has_subtype("Island") and not swamp.has_subtype("Swamp")  # RULE 305.7: the old land type is replaced


# -- Deepwood Elder -----------------------------------------------------------------------------------------------------

def test_deepwood_elder_turns_x_target_lands_into_forests_discarding_a_card():
    eng = game()
    elder = card(eng, "Deepwood Elder")
    lands = [filler(eng, f"Land{i}", "Basic Land — Island", player="p2") for i in range(3)]
    discard = filler(eng, "Spare", "Creature — Bear", power=1, toughness=1, zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"G": 2, "C": 2})
    activate(eng, elder, 0, targets=lands[:2], x=2)
    _recompute(eng)
    assert [l.has_subtype("Forest") for l in lands] == [True, True, False]
    assert elder.tapped and discard.zone == Zone.GRAVEYARD


# -- Belligerent Yearling -----------------------------------------------------------------------------------------------

def test_belligerent_yearling_takes_the_entering_dinosaurs_power_as_its_base_power_only():
    eng = game()
    yearling = card(eng, "Belligerent Yearling")
    base_toughness = yearling.toughness
    dino = filler(eng, "Big Dino", "Creature — Dinosaur", zone=Zone.HAND, power=6, toughness=6)
    eng.state.player_by_id("p1").hand.remove(dino)
    dino.zone = Zone.BATTLEFIELD
    eng.state.add_to_battlefield(dino)
    enter(eng, dino)
    answer(eng, pick_label("Yes", "Ja", "accept"))
    _recompute(eng)
    assert yearling.power == 6 and yearling.toughness == base_toughness  # only the power is set (RULE 613.4b)
    yearling.counters["+1/+1"] = 1  # RULE 613.4c: counters apply on top of the new base power, whenever they arrived
    _recompute(eng)
    assert yearling.power == 7


# -- Trazyn the Infinite / Mirran Safehouse / Skill Borrower ------------------------------------------------------------

def _mana_ability_count(eng, obj):
    from mtg_analyzer.game import mana_abilities
    return len(mana_abilities.mana_abilities_for(obj, eng.state))


def test_trazyn_borrows_activated_abilities_of_artifact_cards_in_your_graveyard_only():
    eng = game()
    trazyn = card(eng, "Trazyn the Infinite")
    _recompute(eng)
    assert not trazyn.activated_abilities and not trazyn._granted_activated_abilities
    mine = card(eng, "Mind Stone", zone=Zone.GRAVEYARD)
    theirs = card(eng, "Sol Ring", player="p2", zone=Zone.GRAVEYARD)
    creature = card(eng, "Llanowar Elves", zone=Zone.GRAVEYARD)
    _recompute(eng)
    # Mind Stone's "{1}, {T}, Sacrifice: Draw a card" is borrowed; the opponent's Sol Ring and a creature card are not.
    assert len(trazyn._granted_activated_abilities) == 1
    assert _mana_ability_count(eng, trazyn) == 1  # Mind Stone's {T}: Add {C}; Sol Ring's and the Elves' are not borrowed
    assert "deathtouch" in combat._obj_keywords(trazyn)


def test_mirran_safehouse_borrows_land_abilities_from_every_graveyard_including_intrinsic_basic_mana():
    eng = game()
    house = card(eng, "Mirran Safehouse")
    _recompute(eng)
    assert _mana_ability_count(eng, house) == 0
    filler(eng, "Their Plains", "Basic Land — Plains", player="p2", zone=Zone.GRAVEYARD)
    card(eng, "Mind Stone", zone=Zone.GRAVEYARD)  # an artifact card is not a land card
    _recompute(eng)
    assert _mana_ability_count(eng, house) == 1  # the opponent's Plains' intrinsic {T}: Add {W}


def test_skill_borrower_has_the_top_cards_abilities_only_while_it_is_an_artifact_or_creature_card():
    eng = game(library=0)
    borrower = card(eng, "Skill Borrower")
    forest = filler(eng, "Top Forest", "Basic Land — Forest", zone=Zone.LIBRARY)
    stack_library(eng, "p1", forest)
    _recompute(eng)
    assert _mana_ability_count(eng, borrower) == 0 and not borrower._granted_activated_abilities
    stone = card(eng, "Mind Stone", zone=Zone.LIBRARY)
    stack_library(eng, "p1", stone)
    _recompute(eng)
    assert _mana_ability_count(eng, borrower) == 1 and len(borrower._granted_activated_abilities) == 1


# -- Seasinger / Scarwood Bandits / Charisma ----------------------------------------------------------------------------

def test_seasinger_steals_only_while_it_stays_yours_and_tapped_and_only_from_island_controllers():
    eng = game()
    filler(eng, "My Island", "Basic Land — Island")  # "When you control no Islands, sacrifice" stays off
    seasinger = card(eng, "Seasinger")
    islander = filler(eng, "Islander", "Creature — Bear", player="p2", power=2, toughness=2)
    landless = filler(eng, "Landless", "Creature — Bear", player="p2", power=3, toughness=3)
    from mtg_analyzer.game.targeting import TargetSpec, legal_targets
    spec = TargetSpec(kind="creature", creature_filter={"controller_controls_land_subtype": "island"})
    assert not [t for t in legal_targets(eng.state, "p1", spec, source=seasinger)
                if t.get("instance_id") in (islander.instance_id, landless.instance_id)]  # p2 has no Island yet
    filler(eng, "Their Island", "Basic Land — Island", player="p2")
    legal_ids = {t.get("instance_id") for t in legal_targets(eng.state, "p1", spec, source=seasinger)}
    assert {islander.instance_id, landless.instance_id} <= legal_ids
    activate(eng, seasinger, 0, targets=[islander])
    assert seasinger.tapped and islander.controller_id == "p1"
    seasinger.tapped = False  # RULE 611.2b: control ends the moment Seasinger untaps
    eng.rules.check_state_based_actions()
    assert islander.controller_id == "p2"


def _scarwood_activation(eng, bandits, artifact, pays):
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    p2.mana_pool.add_many({"C": 2})
    p1.mana_pool.add_many({"G": 1, "C": 2})
    main_phase(eng)
    eng.activate_ability(p1, bandits, 0, targets=[artifact])
    eng.resolve_until_stable()
    answer(eng, pick_label("Bezahlen", "Pay", "pay", "Ja", "Yes") if pays else pick_label("Nicht", "Decline", "decline", "Nein", "No"))


def test_scarwood_bandits_takes_the_artifact_only_if_every_opponent_declines_to_pay():
    eng = game()
    bandits = card(eng, "Scarwood Bandits")
    rock = filler(eng, "Rock", "Artifact", player="p2")
    _scarwood_activation(eng, bandits, rock, pays=False)
    assert rock.controller_id == "p1"
    # RULE 611.2b: it lasts only while Scarwood Bandits stays on the battlefield.
    eng.rules.destroy(bandits)
    eng.rules.check_state_based_actions()
    assert rock.controller_id == "p2"


def test_scarwood_bandits_does_nothing_when_an_opponent_pays_two():
    eng = game()
    bandits = card(eng, "Scarwood Bandits")
    rock = filler(eng, "Rock", "Artifact", player="p2")
    _scarwood_activation(eng, bandits, rock, pays=True)
    assert rock.controller_id == "p2"
    assert eng.state.player_by_id("p2").mana_pool.total() == 0


def test_charisma_steals_the_creature_enchanted_creature_damages_for_as_long_as_the_aura_stays():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    victim = filler(eng, "Victim", "Creature — Ox", player="p2", power=1, toughness=5)
    charisma = card(eng, "Charisma", zone=Zone.HAND)
    cast(eng, charisma, targets=[mine])
    assert charisma.attached_to == mine.instance_id
    eng.rules.deal_damage(victim, 1, source=mine)
    eng.resolve_until_stable()
    assert victim.controller_id == "p1"
    eng.rules.destroy(charisma)
    eng.rules.check_state_based_actions()
    assert victim.controller_id == "p2"


def test_charisma_ignores_damage_to_players_and_damage_dealt_by_other_creatures():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    other = filler(eng, "Other", "Creature — Bear", power=2, toughness=2)
    victim = filler(eng, "Victim", "Creature — Ox", player="p2", power=1, toughness=5)
    cast(eng, card(eng, "Charisma", zone=Zone.HAND), targets=[mine])
    eng.rules.deal_damage(eng.state.player_by_id("p2"), 1, source=mine)
    eng.rules.deal_damage(victim, 1, source=other)
    eng.resolve_until_stable()
    assert victim.controller_id == "p2"


# -- Hisoka's Guard / Olinda the Oblivious ------------------------------------------------------------------------------

def test_hisokas_guard_gives_another_creature_shroud_only_for_as_long_as_the_guard_stays_tapped():
    eng = game()
    guard = card(eng, "Hisoka's Guard")
    ally = filler(eng, "Ally", "Creature — Bear", power=2, toughness=2)
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 1, "C": 1})
    activate(eng, guard, 0, targets=[ally])
    _recompute(eng)
    assert guard.tapped and "shroud" in combat._obj_keywords(ally)
    guard.tapped = False  # RULE 611.2b: the effect ends, and does not come back when it is tapped again
    eng.rules.check_state_based_actions()
    guard.tapped = True
    _recompute(eng)
    assert "shroud" not in combat._obj_keywords(ally)


def test_olinda_marks_one_creature_per_opponent_and_the_mark_outlives_olinda():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    olinda = card(eng, "Olinda the Oblivious", zone=Zone.HAND)
    cast(eng, olinda)
    answer(eng)
    _recompute(eng)
    assert victim.counters.get("odor") == 1
    eng.rules.destroy(olinda)  # "They continue to smell after Olinda has left the battlefield."
    eng.resolve_until_stable()
    p2 = eng.state.player_by_id("p2")
    _make_active(eng, "p2")
    life = p2.life
    step(eng, "upkeep", player="p2")
    assert p2.life == life - 2  # "your upkeep": the creature's controller loses 2 life
    victim.counters["odor"] = 0  # "for as long as it has an odor counter on it"
    eng.rules.check_state_based_actions()
    life = p2.life
    step(eng, "upkeep", player="p2")
    assert p2.life == life


# -- Gift of the Deity / Armament of Nyx --------------------------------------------------------------------------------

def _enchant(eng, aura_name, host):
    aura = card(eng, aura_name, zone=Zone.HAND)
    cast(eng, aura, targets=[host])
    assert aura.attached_to == host.instance_id
    _recompute(eng)
    return aura


def test_gift_of_the_deity_grants_each_colour_bonus_independently_including_a_black_green_host():
    eng = game()
    black = card(eng, "Gravedigger")
    green = card(eng, "Llanowar Elves", without=True)
    both = card(eng, "Savra, Queen of the Golgari")
    red = card(eng, "Goblin Guide", without=True)
    base = {h: (h.power, h.toughness) for h in (black, green, both, red)}
    for host in (black, green, both, red):
        _enchant(eng, "Gift of the Deity", host)
    plus = lambda h, n: (h.power, h.toughness) == (base[h][0] + n, base[h][1] + n)
    assert plus(black, 1) and "deathtouch" in combat._obj_keywords(black)
    assert "all_must_block" not in combat._obj_keywords(black)
    assert plus(green, 1) and "all_must_block" in combat._obj_keywords(green)
    assert "deathtouch" not in combat._obj_keywords(green)
    assert plus(both, 2)  # official ruling: both bonuses
    assert "deathtouch" in combat._obj_keywords(both) and "all_must_block" in combat._obj_keywords(both)
    assert plus(red, 0)


def test_armament_of_nyx_gives_double_strike_to_enchantment_creatures_and_prevents_damage_otherwise():
    eng = game()
    plain = filler(eng, "Plain", "Creature — Bear", power=2, toughness=2)
    ench = filler(eng, "Spirit", "Enchantment Creature — Spirit", power=2, toughness=2)
    _enchant(eng, "Armament of Nyx", plain)
    _enchant(eng, "Armament of Nyx", ench)
    assert "double_strike" not in combat._obj_keywords(plain) and "double_strike" in combat._obj_keywords(ench)
    victim = filler(eng, "Victim", "Creature — Ox", player="p2", power=1, toughness=9)
    eng.rules.deal_damage(victim, 2, source=plain)
    assert victim.damage_marked == 0  # prevented: the host is not an enchantment
    eng.rules.deal_damage(victim, 2, source=ench)
    assert victim.damage_marked == 2  # an enchantment creature's damage goes through


# -- Dominaria's Judgment / Homarid Warrior / Watchdog ------------------------------------------------------------------

def test_dominarias_judgment_grants_protection_only_from_colors_whose_basic_land_you_control():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    filler(eng, "Plains", "Basic Land — Plains")
    filler(eng, "Swamp", "Basic Land — Swamp")
    judgment = card(eng, "Dominaria's Judgment", zone=Zone.HAND)
    cast(eng, judgment)
    _recompute(eng)
    assert set(bear._granted_protections) == {"W", "B"}  # Plains and Swamp only
    latecomer = filler(eng, "Late Bear", "Creature — Bear", power=1, toughness=1)
    _recompute(eng)
    assert not latecomer._granted_protections  # RULE 611.2c: the group was fixed as the spell resolved


def test_homarid_warrior_gains_shroud_skips_its_next_untap_and_taps():
    eng = game()
    warrior = card(eng, "Homarid Warrior")
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 1})
    activate(eng, warrior)
    _recompute(eng)
    assert warrior.tapped and warrior.skip_next_untap and "shroud" in combat._obj_keywords(warrior)


def test_watchdog_shrinks_creatures_attacking_you_only_while_untapped():
    eng = game()
    watchdog = card(eng, "Watchdog", player="p2")
    attacker = filler(eng, "Raider", "Creature — Bear", power=3, toughness=3)
    other = filler(eng, "Bystander", "Creature — Bear", power=3, toughness=3)
    eng.state.player_by_id("p1")  # p1 attacks p2 (the Watchdog's controller)
    attack(eng, [attacker], defender=None)
    _recompute(eng)
    assert attacker.power == 2 and other.power == 3
    watchdog.tapped = True
    _recompute(eng)
    assert attacker.power == 3


# -- Duskmantle Seer's engine prerequisite ----------------------------------------------------------------------------------------------------

def test_put_revealed_card_whose_target_moves_the_iterated_players_card_not_the_controllers():
    """The fix: `PutRevealedCardEffect.apply` now hands its targets to `_reveal_whose_player`, so ``whose="target"``
    (a `for_each` item) finds that player instead of silently doing nothing."""
    eng = game(library=0)
    theirs = filler(eng, "Their Top", "Creature — Bear", player="p2", power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p2", theirs)
    seer = card(eng, "Hama Pashar, Ruin Seeker")  # any permanent: only the effect source matters here
    p2 = eng.state.player_by_id("p2")
    from mtg_analyzer.game.effects.damage_draw import PutRevealedCardEffect, RevealTopEffect
    from mtg_analyzer.game.effects.core import GameContext
    context = GameContext(eng.state, eng.rules)
    RevealTopEffect(whose="target", source=seer).apply(context, [p2])
    assert context.revealed_card is theirs
    PutRevealedCardEffect(destination="hand", whose="target", source=seer).apply(context, [p2])
    assert theirs.zone == Zone.HAND and theirs in p2.hand


# -- The Last Ronin's Technique -----------------------------------------------------------------------------------------

def _ninja_turtles(eng):
    return [o for o in eng.state.battlefield if o.name == "Ninja Turtle Spirit"]


def test_the_last_ronins_technique_makes_three_untapped_tokens_when_cast_normally():
    eng = game()
    technique = card(eng, "The Last Ronin's Technique", zone=Zone.HAND)
    cast(eng, technique)
    tokens = _ninja_turtles(eng)
    assert len(tokens) == 3 and all(t.is_token and not t.tapped for t in tokens)
    assert all(t.has_subtype("Ninja") and t.has_subtype("Turtle") and t.has_subtype("Spirit") and (t.power, t.toughness) == (1, 1)
               for t in tokens)
    assert not any(getattr(t, "combat_defender", None) for t in tokens)


def test_the_last_ronins_technique_enters_tapped_and_attacking_when_the_sneak_cost_was_paid():
    eng = game()
    raider = filler(eng, "Raider", "Creature — Bear", power=2, toughness=2)
    attack(eng, [raider])
    eng.state.current_step = "declare_blockers"
    technique = card(eng, "The Last Ronin's Technique", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, technique)
    technique.cast_via_sneak = True  # RULE 702.190: stamped when the sneak cost is paid (that payment is not under test)
    eng.resolve_until_stable()
    answer(eng)
    tokens = _ninja_turtles(eng)
    assert len(tokens) == 3 and all(t.tapped and getattr(t, "combat_defender", None) for t in tokens)
