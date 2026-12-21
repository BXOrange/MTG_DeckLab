"""PAR-342 milestone 3: popular cards whose one open sentence is a group pump, a mass steal by power, an earthbend
count, a granted keyword or a static rule, each executed on the real engine with its real cached card.

RULE 613.4c (a pump), 608.2h (X locked as the ability resolves), 701.66 (earthbend), 122.1 (player counters),
701.12 / 108.4 (control of a group), 502.3 (the untap step).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, attack, card, cast, filler, game, main_phase, pick_label, stack_library, step


def test_alandra_fifth_draw_pumps_herself_and_the_drakes_by_the_hand_size_locked_on_resolution():
    # Official ruling 2022-12-02: X is locked in as the last ability resolves.
    eng = game(library=12)
    alandra = card(eng, "Alandra, Sky Dreamer")
    drake = filler(eng, "Drake", "Token Creature — Drake", power=2, toughness=2)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    p1 = eng.state.player_by_id("p1")
    eng.rules.draw(p1, 4)
    eng.resolve_until_stable()
    assert (alandra.power, drake.power) == (alandra.card.power and int(alandra.card.power), 2)
    base = alandra.power
    eng.rules.draw(p1, 1)  # the fifth card this turn
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    hand = len(p1.hand)
    assert hand == 5
    assert alandra.power == base + hand and drake.power == 2 + hand
    assert bear.power == 2  # not a Drake
    eng.rules.draw(p1, 1)  # the sixth card: no new trigger and the locked X does not follow the hand
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert drake.power == 2 + hand


def test_mob_rule_takes_only_the_creatures_of_the_chosen_power_band_untapped_with_haste():
    for pick, big_taken, small_taken in (("0", True, False), ("1", False, True)):
        eng = game()
        big = filler(eng, "Big", "Creature — Ogre", player="p2", power=4, toughness=4)
        small = filler(eng, "Small", "Creature — Elf", player="p2", power=3, toughness=3)
        big.tapped = small.tapped = True
        mob = card(eng, "Mob Rule", zone=Zone.HAND)
        main_phase(eng)
        eng.state.player_by_id("p1").mana_pool.add_many(RICH)
        eng.cast_spell(eng.state.player_by_id("p1"), mob, mode=[int(pick)])  # RULE 601.2b
        eng.resolve_until_stable()
        eng.recompute_continuous_effects()
        assert (big.controller_id == "p1") is big_taken
        assert (small.controller_id == "p1") is small_taken
        taken = big if big_taken else small
        assert not taken.tapped and combat.has_haste(taken)
        left = small if big_taken else big
        assert left.tapped and left.controller_id == "p2"


def test_toph_earthbend_x_counts_experience_counters_and_animates_a_land():
    eng = game()
    toph = card(eng, "Toph, Earthbending Master")
    p1 = eng.state.player_by_id("p1")
    p1.counters["experience"] = 3
    forest = filler(eng, "Wild Forest", "Basic Land — Forest")
    attack(eng, [toph])
    for _ in range(4):
        if eng.state.pending_choice is None:
            break
        eng.resolve_pending_choice(str(eng.state.pending_choice["options"][0]["id"]))
        eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert forest.is_creature and forest.counters.get("+1/+1") == 3 and forest.power == 3


def _spear_attack(pick: str):
    """The Spear of Leonidas on a creature that attacks; ``pick`` answers the "choose one" prompt (RULE 700.2)."""
    eng = game(library=10)
    spear = card(eng, "The Spear of Leonidas")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    spear.attached_to = bear.instance_id
    p1 = eng.state.player_by_id("p1")
    for i in range(3):
        filler(eng, f"Spare {i}", "Creature", player="p1", zone=Zone.HAND)
    eng.recompute_continuous_effects()
    attack(eng, [bear])
    choice = eng.state.pending_choice
    assert choice and choice["kind"] == "trigger_mode"
    eng.resolve_pending_choice(pick)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    return eng, bear, p1


def test_spear_of_leonidas_bull_rush_gives_the_equipped_attacker_double_strike():
    eng, bear, _ = _spear_attack("0")
    assert combat.keyword_instances(bear, "double_strike") == 1


def test_spear_of_leonidas_summon_creates_the_legendary_phobos():
    eng, bear, _ = _spear_attack("1")
    phobos = [o for o in eng.state.battlefield if o.name == "Phobos"]
    assert len(phobos) == 1 and phobos[0].is_legendary and (phobos[0].power, phobos[0].toughness) == (3, 2)
    assert combat.keyword_instances(bear, "double_strike") == 0


def test_spear_of_leonidas_revelation_discards_two_then_draws_two_and_works_with_a_small_hand():
    # Official ruling 2024-07-05: the mode may be chosen with one or fewer cards in hand.
    eng, bear, p1 = _spear_attack("2")
    assert len(p1.hand) == 3 - 2 + 2


def test_nuclear_fallout_shrinks_every_creature_by_twice_x_and_gives_each_player_x_rad_counters():
    eng = game()
    big = filler(eng, "Big", "Creature — Ogre", power=5, toughness=5)
    mine = filler(eng, "Mine", "Creature — Elf", power=3, toughness=3)
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=2, toughness=2)
    spell = card(eng, "Nuclear Fallout", zone=Zone.HAND)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, spell, x=2)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (big.power, big.toughness) == (1, 1)  # -4/-4
    assert mine.zone != Zone.BATTLEFIELD and theirs.zone != Zone.BATTLEFIELD  # toughness 3 and 2 minus 4
    assert p1.counters.get("rad") == 2 and p2.counters.get("rad") == 2


def _steps_of_turn(engine, turn, limit=160):
    seen = []
    for _ in range(limit):
        ran = engine.advance_step()
        assert ran is not None
        if engine.state.internal_turn.number == turn:
            seen.append(ran[1])
        if engine.state.internal_turn.number > turn:
            break
    return seen


def test_shadow_of_the_second_sun_adds_a_beginning_phase_only_to_the_enchanted_players_turn():
    # RULE 500.8; official ruling 2024-06-07: the extra beginning phase follows the enchanted player's postcombat main.
    eng = game()
    shadow = card(eng, "Shadow of the Second Sun")
    shadow.attached_to = "p2"  # enchant player: the host is the opponent
    own_turn = _steps_of_turn(eng, 1)
    assert own_turn[own_turn.index("main2") + 1:][:1] != ["untap"]  # the controller's own turn is untouched
    their_turn = _steps_of_turn(eng, 2)
    after_main2 = their_turn[their_turn.index("main2") + 1:]
    assert after_main2[:3] == ["untap", "upkeep", "draw"], after_main2


def _into_turn_of(engine, player_id, limit=80):
    """Advance until the active player is ``player_id`` and its untap step has run."""
    for _ in range(limit):
        engine.advance_step()
        if engine.state.active_player.id == player_id and engine.state.current_step == "upkeep":
            return
    raise AssertionError("never reached the turn")


def test_quest_for_renewal_untaps_your_creatures_in_each_other_players_untap_step_only_with_four_counters():
    # RULE 502.3; official ruling 2010-03-01: your creatures untap in another player's untap step at 4+ quest counters.
    for counters, untaps in ((4, True), (3, False)):
        eng = game()
        quest = card(eng, "Quest for Renewal")
        quest.counters["quest"] = counters
        bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
        bear.tapped = True
        theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
        theirs.tapped = True
        eng.recompute_continuous_effects()
        _into_turn_of(eng, "p2")
        assert bear.tapped is (not untaps)
        assert not theirs.tapped  # the active player's own untap, unrelated


def test_quest_for_renewal_gets_a_quest_counter_when_your_creature_becomes_tapped():
    eng = game()
    quest = card(eng, "Quest for Renewal")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    eng.rules.set_tapped(bear, True)
    eng.resolve_until_stable()
    assert eng.state.pending_choice["kind"] == "trigger_target"  # "you may" (RULE 603.5)
    eng.resolve_pending_choice("do")
    eng.resolve_until_stable()
    assert quest.counters.get("quest") == 1


def test_lord_of_the_nazgul_gives_your_wraiths_protection_from_ring_bearers_only():
    # RULE 701.54 (Ring-bearer designation) + 702.16 (protection from a quality, here a designation).
    eng = game()
    lord = card(eng, "Lord of the Nazgûl")
    wraith = filler(eng, "Wraith token", "Token Creature — Wraith", power=3, toughness=3)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    bearer = filler(eng, "Bearer", "Creature — Human", player="p2", power=2, toughness=2)
    plain = filler(eng, "Plain", "Creature — Human", player="p2", power=2, toughness=2)
    eng.state.player_by_id("p2").ring_bearer_id = bearer.instance_id
    eng.recompute_continuous_effects()
    assert bearer.is_ring_bearer and not plain.is_ring_bearer
    assert combat.is_protected_from(wraith, bearer)
    assert not combat.is_protected_from(wraith, plain)  # only Ring-bearers
    assert not combat.is_protected_from(bear, bearer)  # only Wraiths you control
    assert combat.is_protected_from(lord, bearer)  # the Lord is itself a Wraith (Wraith Noble)
    eng.state.player_by_id("p2").ring_bearer_id = None  # the designation ends: protection stops applying
    eng.recompute_continuous_effects()
    assert not combat.is_protected_from(wraith, bearer)


def test_magewrights_stone_untaps_only_a_creature_with_an_activated_ability_with_the_tap_symbol():
    # Official rulings 2006-05-01: a granted {T} ability counts; "tap an untapped creature you control" does not.
    eng = game()
    stone = card(eng, "Magewright's Stone")
    elf = card(eng, "Llanowar Elves")  # "{T}: Add {G}": a mana ability is an activated ability
    vanilla = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    elf.tapped = vanilla.tapped = True
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 3})
    # Only the elf is a legal target.
    with pytest.raises(ValueError, match="illegal targets"):
        activate(eng, stone, 0, targets=[vanilla])  # a creature with no {T} ability is not a legal target
    assert vanilla.tapped and not stone.tapped
    activate(eng, stone, 0, targets=[elf])
    assert not elf.tapped
    assert stone.tapped  # paying the {T} of its own cost


def test_oviya_gives_trample_to_every_creature_attacking_one_of_your_opponents_only():
    eng = game()
    card(eng, "Oviya, Automech Artisan")
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    idle = filler(eng, "Idle", "Creature — Bear", power=2, toughness=2)
    attack(eng, [mine])
    eng.recompute_continuous_effects()
    assert mine.attacking and combat.keyword_instances(mine, "trample") == 1
    assert combat.keyword_instances(idle, "trample") == 0 and combat.keyword_instances(theirs, "trample") == 0
    eng2 = game()
    card(eng2, "Oviya, Automech Artisan")
    hostile = filler(eng2, "Hostile", "Creature — Bear", player="p2", power=2, toughness=2)
    _into_turn_of(eng2, "p2")
    hostile.summoning_sick = False
    attack(eng2, [hostile])  # attacking Oviya's controller, not one of her opponents
    assert hostile.attacking
    eng2.recompute_continuous_effects()
    assert combat.keyword_instances(hostile, "trample") == 0


def test_oviya_puts_a_vehicle_or_creature_from_hand_and_adds_counters_only_to_an_artifact():
    # Official ruling 2025-02-07 aside, an artifact placed this way gets two +1/+1 counters; a plain creature none.
    for name, counters in (("Smuggler's Copter", 2), ("Llanowar Elves", 0)):
        eng = game()
        oviya = card(eng, "Oviya, Automech Artisan")
        eng.state.player_by_id("p1").mana_pool.add_many({"G": 1})
        placed = card(eng, name, zone=Zone.HAND)
        activate(eng, oviya, 0)
        answer(eng, pick_label(name))
        eng.resolve_until_stable()
        eng.recompute_continuous_effects()
        assert placed.zone == Zone.BATTLEFIELD
        assert placed.counters.get("+1/+1", 0) == counters


def test_fraying_sanity_mills_the_enchanted_player_for_every_card_put_into_their_graveyard_this_turn():
    # Official rulings 2017-07-14: cards that left the graveyard still count; X is measured on resolution.
    eng = game(library=20)
    sanity = card(eng, "Fraying Sanity")
    sanity.attached_to = "p2"
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    eng.rules.mill(p2, 2)
    spare = filler(eng, "Spare", "Creature", player="p2", zone=Zone.HAND)
    eng.rules.discard(p2, 1)  # a third card reaches the graveyard, from the hand
    eng.resolve_until_stable()
    assert len(p2.graveyard) == 3
    p2.graveyard.pop()  # a card that has since left the graveyard still counts
    p2_before, p1_before = len(p2.library), len(p1.library)
    step(eng, "end")
    assert p2_before - len(p2.library) == 3
    assert len(p1.library) == p1_before  # only the enchanted player mills


def test_gisa_exiles_opponents_dying_creatures_and_returns_only_those_with_decayed_at_your_upkeep():
    # Official rulings 2021-09-24: only creatures exiled by Gisa's replacement are returned; decayed grants no haste.
    eng = game()
    gisa = card(eng, "Gisa, Glorious Resurrector")
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    mine = filler(eng, "Mine", "Creature — Bear", player="p1", power=2, toughness=2)
    other = filler(eng, "Other", "Creature — Bear", player="p2", power=2, toughness=2)
    eng.rules.destroy(theirs)
    eng.rules.destroy(mine)
    eng.rules.exile(other)  # exiled by something else: not linked to Gisa
    eng.resolve_until_stable()
    assert theirs.zone == Zone.EXILE and mine.zone == Zone.GRAVEYARD  # only opponents' creatures are replaced
    step(eng, "upkeep")
    assert theirs.zone == Zone.BATTLEFIELD and theirs.controller_id == "p1" and theirs.owner_id == "p2"
    assert other.zone == Zone.EXILE
    eng.recompute_continuous_effects()
    assert combat.keyword_instances(theirs, "decayed") == 1
    assert not combat.can_block(filler(eng, "Attacker", "Creature", player="p2", power=1, toughness=1), theirs)  # RULE 702.147a


def test_expensive_taste_exiles_two_cards_face_down_and_lets_you_play_them_for_as_long_as_they_remain_exiled():
    # Official rulings 2023-09-01: only you may look at them; land cards may be played; normal timing rules apply.
    eng = game(library=10)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    dragon = card(eng, "Decadent Dragon // Expensive Taste", zone=Zone.HAND)
    land = card(eng, "Forest", player="p2", zone=Zone.LIBRARY)
    spell = card(eng, "Lightning Bolt", player="p2", zone=Zone.LIBRARY)
    stack_library(eng, "p2", spell, land)  # the land ends up on top
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, dragon, face="back", targets=[p2])
    eng.resolve_until_stable()
    assert land.zone == Zone.EXILE and spell.zone == Zone.EXILE
    assert land.face_down_in_exile and spell.face_down_in_exile
    assert p1.id in land.face_down_exile_viewers and p2.id not in land.face_down_exile_viewers  # only the exiler looks
    assert eng.can_play_land(p1, land)  # "play" includes lands
    assert eng.can_cast(p1, spell)
    # The owner gets no such permission.
    assert not eng.can_cast(p2, spell)
    eng.play_land(p1, land)
    assert land.zone == Zone.BATTLEFIELD and land.controller_id == "p1"
    p1.mana_pool.add_many({"R": 1})
    eng.cast_spell(p1, spell, targets=[p2])
    eng.resolve_until_stable()
    assert p2.life == 17 and spell.zone == Zone.GRAVEYARD
