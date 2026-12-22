"""PAR-342 hand-authored batch F: the last one-off cards composed from existing primitives, each executed on the real
engine with its real cached card.

RULE 613 (layers), 611.2 (durations), 608.2d (choices on resolution), 603 (triggers), 702.61 (split second).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous, mana_abilities
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (RICH, activate, answer, attack, card, cast, filler, game, main_phase, pick_label,
                                      put_on_battlefield, step)


def _recompute(eng):
    eng.recompute_continuous_effects()


def _keywords(obj):
    return combat._obj_keywords(obj)


def _make_active(eng, player_id="p1"):
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id


# -- Robaran Mercenaries ------------------------------------------------------------------------------------------------

def test_robaran_mercenaries_borrows_and_activates_a_legendary_creatures_ability_but_not_a_plain_ones():
    eng = game()
    merc = card(eng, "Robaran Mercenaries")
    _recompute(eng)
    assert not merc._granted_activated_abilities
    legend = card(eng, "Vhati il-Dal")  # {T}: base power 1 or base toughness 1
    card(eng, "Mist Dragon")  # not legendary: lends nothing
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=3, toughness=3)
    _recompute(eng)
    assert len(merc._granted_activated_abilities) == 1
    activate(eng, merc, 0, targets=[victim])
    answer(eng, pick_label("Base toughness 1"))
    _recompute(eng)
    assert (victim.power, victim.toughness) == (3, 1)
    assert merc.tapped and not legend.tapped


# -- Noggle the Mind ----------------------------------------------------------------------------------------------------

def test_noggle_the_mind_makes_the_enchanted_creature_a_colorless_noggle_1_1_without_abilities():
    eng = game()
    target = card(eng, "Serra Angel", player="p2")
    assert "flying" in _keywords(target)
    cast(eng, card(eng, "Noggle the Mind", zone=Zone.HAND), targets=[target])
    _recompute(eng)
    assert (target.power, target.toughness) == (1, 1)
    assert not target.colors and "flying" not in _keywords(target)
    assert target.has_subtype("Noggle") and not target.has_subtype("Angel")


# -- Lizard, Connors's Curse --------------------------------------------------------------------------------------------

def test_lizard_connors_curse_turns_another_creature_into_a_green_lizard_4_4_with_no_abilities():
    eng = game()
    target = card(eng, "Serra Angel", player="p2")  # white 4/4 Angel with flying and vigilance
    lizard = put_on_battlefield(eng, "Lizard, Connors's Curse")
    answer(eng, pick_label("Serra Angel"))
    _recompute(eng)
    assert (target.power, target.toughness) == (4, 4)
    assert set(target.colors) == {"G"} and target.has_subtype("Lizard") and not target.has_subtype("Angel")
    assert not _keywords(target)
    assert "trample" in _keywords(lizard) and lizard.colors == {"G"}


def test_lizard_connors_curse_may_decline_to_target_and_never_targets_itself():
    eng = game()
    target = card(eng, "Serra Angel", player="p2")
    lizard = put_on_battlefield(eng, "Lizard, Connors's Curse")
    labels = [o["label"] for o in eng.state.pending_choice["options"]]
    assert labels == ["Serra Angel", "Nichts wählen"]  # "other": the Lizard itself is not offered
    answer(eng, lambda choice: "decline")
    _recompute(eng)
    assert set(target.colors) == {"W"} and "flying" in _keywords(target)


# -- Mercurial Transformation -------------------------------------------------------------------------------------------

def test_mercurial_transformation_chooses_frog_or_octopus_on_resolution_and_ends_at_end_of_turn():
    for label, expected, subtype in (("Frog", (1, 1), "Frog"), ("Octopus", (4, 4), "Octopus")):
        eng = game()
        relic = card(eng, "Sol Ring", player="p2")
        cast(eng, card(eng, "Mercurial Transformation", zone=Zone.HAND), targets=[relic])
        answer(eng, pick_label(label))
        _recompute(eng)
        assert relic.is_creature and (relic.power, relic.toughness) == expected
        assert set(relic.colors) == {"U"} and relic.has_subtype(subtype)
        assert not mana_abilities.mana_abilities_for(relic, eng.state)  # loses the Sol Ring's mana ability
        eng._step_cleanup()
        _recompute(eng)
        assert not relic.is_creature


# -- Hellcat, Undying Vigilante -----------------------------------------------------------------------------------------

def test_hellcat_returns_with_a_counter_loses_all_abilities_and_gains_haste():
    eng = game()
    hellcat = card(eng, "Hellcat, Undying Vigilante")
    base = (hellcat.power, hellcat.toughness)
    eng.rules.destroy(hellcat)
    eng.resolve_until_stable()
    _recompute(eng)
    assert hellcat.zone == Zone.BATTLEFIELD
    assert hellcat.counters.get("+1/+1") == 1 and (hellcat.power, hellcat.toughness) == (base[0] + 1, base[1] + 1)
    assert set(_keywords(hellcat)) == {"haste"}
    # No abilities left: it does not return a second time.
    eng.rules.destroy(hellcat)
    eng.resolve_until_stable()
    assert hellcat.zone == Zone.GRAVEYARD


# -- Mist Dragon --------------------------------------------------------------------------------------------------------

def test_mist_dragon_gains_and_loses_flying_indefinitely_the_later_activation_winning():
    eng = game()
    dragon = card(eng, "Mist Dragon")
    assert "flying" not in _keywords(dragon)
    activate(eng, dragon, 0)
    _recompute(eng)
    assert "flying" in _keywords(dragon)
    eng._step_cleanup()  # lasts indefinitely
    _recompute(eng)
    assert "flying" in _keywords(dragon)
    activate(eng, dragon, 1)
    _recompute(eng)
    assert "flying" not in _keywords(dragon)
    activate(eng, dragon, 0)
    _recompute(eng)
    assert "flying" in _keywords(dragon)


# -- Guardian of the Ages -----------------------------------------------------------------------------------------------

def test_guardian_of_the_ages_loses_defender_and_gains_trample_once_when_a_creature_attacks_you():
    eng = game()
    _make_active(eng, "p2")
    guardian = card(eng, "Guardian of the Ages")
    raider = filler(eng, "Raider", "Creature — Bear", player="p2", power=2, toughness=2)
    assert "defender" in _keywords(guardian)
    attack(eng, [raider], defender=eng.state.player_by_id("p1"))
    _recompute(eng)
    assert "defender" not in _keywords(guardian) and "trample" in _keywords(guardian)


def test_guardian_of_the_ages_does_nothing_without_defender():
    eng = game()
    _make_active(eng, "p2")
    guardian = card(eng, "Guardian of the Ages")
    guardian.temp_removed_keywords.add("defender")
    assert "defender" not in _keywords(guardian)
    raider = filler(eng, "Raider", "Creature — Bear", player="p2", power=2, toughness=2)
    attack(eng, [raider], defender=eng.state.player_by_id("p1"))
    _recompute(eng)
    assert "trample" not in _keywords(guardian)


# -- Lo and Li, Twin Tutors ---------------------------------------------------------------------------------------------

def test_lo_and_li_gives_lifelink_to_noble_creatures_and_lesson_spells_you_control():
    eng = game()
    card(eng, "Lo and Li, Twin Tutors")
    noble = filler(eng, "Noble", "Creature — Noble", power=2, toughness=2)
    other = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    opp_noble = filler(eng, "Rival", "Creature — Noble", player="p2", power=2, toughness=2)
    _recompute(eng)
    assert "lifelink" in _keywords(noble)
    assert "lifelink" not in _keywords(other) and "lifelink" not in _keywords(opp_noble)
    lesson = card(eng, "Mercurial Transformation", zone=Zone.HAND)  # a Lesson
    plain = card(eng, "Defiling Tears", zone=Zone.HAND)
    p = eng.state.player_by_id("p1")
    main_phase(eng)
    p.mana_pool.add_many(RICH)
    target = filler(eng, "Target", "Creature — Bear", player="p2", power=2, toughness=2)
    eng.cast_spell(p, lesson, targets=[target])
    assert "lifelink" in lesson._granted_spell_keywords
    eng.cast_spell(p, plain, targets=[target])
    assert "lifelink" not in plain._granted_spell_keywords


# -- Molten Disaster ----------------------------------------------------------------------------------------------------

def test_molten_disaster_has_split_second_only_when_kicked_and_still_deals_x_to_non_flyers_and_players():
    for kicked in (0, 1):
        eng = game()
        flyer = filler(eng, "Flyer", "Creature — Bird", power=1, toughness=5, keywords=["Flying"])
        walker = filler(eng, "Walker", "Creature — Bear", power=1, toughness=5)
        spell = card(eng, "Molten Disaster", zone=Zone.HAND)
        p = eng.state.player_by_id("p1")
        main_phase(eng)
        p.mana_pool.add_many(RICH)
        eng.cast_spell(p, spell, x=2, kicked=kicked)
        assert continuous.split_second_active(eng.state) is bool(kicked)
        eng.resolve_until_stable()
        assert not continuous.split_second_active(eng.state)
        assert walker.damage_marked == 2 and flyer.damage_marked == 0
        assert p.life == 18 and eng.state.player_by_id("p2").life == 18


# -- Forgotten Monument -------------------------------------------------------------------------------------------------

def test_forgotten_monument_gives_other_caves_you_control_a_pay_life_any_color_mana_ability_only():
    eng = game()
    monument = card(eng, "Forgotten Monument")
    cave = filler(eng, "Test Cave", "Land — Cave")
    theirs = filler(eng, "Their Cave", "Land — Cave", player="p2")
    plain_land = filler(eng, "Wasteland", "Land")
    not_a_land = filler(eng, "Cave Creature", "Creature — Cave", power=1, toughness=1)
    _recompute(eng)

    def options(obj):
        return mana_abilities.mana_abilities_for(obj, eng.state)

    assert len(options(monument)) == 1  # its own {T}: Add {C}; "other" Caves only
    assert len(options(cave)) == 1 and options(cave)[0].cost.pay_life == 1
    assert not options(theirs) and not options(plain_land) and not options(not_a_land)

    # Executed: tapping the Cave pays 1 life and adds one mana of the chosen colour.
    p1 = eng.state.player_by_id("p1")
    eng.tap_for_mana(p1, cave, 0)
    assert cave.tapped and p1.life == 19 and p1.mana_pool.total() == 1


# -- Vhati il-Dal -------------------------------------------------------------------------------------------------------

def test_vhati_il_dal_sets_base_power_or_base_toughness_to_1_until_end_of_turn():
    for label, expected in (("Base power 1", (1, 4)), ("Base toughness 1", (3, 1))):
        eng = game()
        vhati = card(eng, "Vhati il-Dal")
        victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=3, toughness=4)
        activate(eng, vhati, 0, targets=[victim])
        answer(eng, pick_label(label))
        _recompute(eng)
        assert (victim.power, victim.toughness) == expected
        eng._step_cleanup()
        _recompute(eng)
        assert (victim.power, victim.toughness) == (3, 4)


# -- Jodah's Avenger ----------------------------------------------------------------------------------------------------

def test_jodahs_avenger_shrinks_and_gains_the_chosen_ability_until_end_of_turn():
    RED = filler(eng0 := game(), "Red", "Creature — Imp", player="p2", mv=1, power=1, toughness=1, color_identity={"R"},
                 mana_cost_string="{R}")
    GREEN = filler(eng0, "Green", "Creature — Elf", player="p2", mv=1, power=1, toughness=1, color_identity={"G"},
                   mana_cost_string="{G}")
    for label, check in (
        ("Double strike", lambda o: "double_strike" in _keywords(o)),
        ("Vigilance", lambda o: "vigilance" in _keywords(o)),
        ("Shadow", lambda o: "shadow" in _keywords(o)),
        ("Protection from red", lambda o: combat.is_protected_from(o, RED) and not combat.is_protected_from(o, GREEN)),
    ):
        eng = game()
        avenger = card(eng, "Jodah's Avenger")
        base = (avenger.power, avenger.toughness)
        activate(eng, avenger, 0)
        answer(eng, pick_label(label))
        _recompute(eng)
        assert (avenger.power, avenger.toughness) == (base[0] - 1, base[1] - 1)
        assert check(avenger)
        eng._step_cleanup()
        _recompute(eng)
        assert (avenger.power, avenger.toughness) == base
        assert not {"double_strike", "vigilance", "shadow"} & set(_keywords(avenger))


# -- Phantasmal Form ----------------------------------------------------------------------------------------------------

def test_phantasmal_form_makes_up_to_two_creatures_blue_illusion_3_3_flyers_in_addition_and_draws():
    eng = game()
    a = filler(eng, "Ape", "Creature — Ape", power=5, toughness=5, color_identity={"R"})
    b = filler(eng, "Bear", "Creature — Bear", player="p2", power=1, toughness=1)
    c = filler(eng, "Cat", "Creature — Cat", power=2, toughness=2)
    hand = len(eng.state.player_by_id("p1").hand)
    spell = card(eng, "Phantasmal Form", zone=Zone.HAND)
    hand += 1
    cast(eng, spell, targets=[a, b])
    _recompute(eng)
    for creature in (a, b):
        assert (creature.power, creature.toughness) == (3, 3) and "flying" in _keywords(creature)
        assert creature.has_subtype("Illusion") and "U" in creature.colors and creature.is_creature
    assert a.has_subtype("Ape") and "R" in a.colors  # in addition to its other colours and types
    assert (c.power, c.toughness) == (2, 2) and "flying" not in _keywords(c)
    assert len(eng.state.player_by_id("p1").hand) == hand  # the spell left the hand, one card drawn
    eng._step_cleanup()
    _recompute(eng)
    assert (a.power, a.toughness) == (5, 5) and not a.has_subtype("Illusion") and "flying" not in _keywords(a)


# -- Defiling Tears -----------------------------------------------------------------------------------------------------

def test_defiling_tears_turns_the_target_black_with_plus_one_minus_one_and_a_regenerate_ability():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2, color_identity={"G"})
    cast(eng, card(eng, "Defiling Tears", zone=Zone.HAND), targets=[victim])
    _recompute(eng)
    assert set(victim.colors) == {"B"} and (victim.power, victim.toughness) == (3, 1)
    assert len(victim._granted_activated_abilities) == 1  # "{B}: Regenerate this creature."
    eng._step_cleanup()
    _recompute(eng)
    assert set(victim.colors) == {"G"} and (victim.power, victim.toughness) == (2, 2)
    assert not victim._granted_activated_abilities


# -- Ballroom Brawlers --------------------------------------------------------------------------------------------------

def test_ballroom_brawlers_gives_itself_and_one_other_creature_the_chosen_keyword():
    for label, slug in (("First strike", "first_strike"), ("Lifelink", "lifelink")):
        eng = game()
        brawlers = card(eng, "Ballroom Brawlers")
        buddy = filler(eng, "Buddy", "Creature — Bear", power=2, toughness=2)
        bystander = filler(eng, "Bystander", "Creature — Bear", power=2, toughness=2)
        attack(eng, [brawlers])
        answer(eng, pick_label("Buddy", label))  # the target announcement, then the instruction on resolution
        _recompute(eng)
        assert slug in _keywords(brawlers) and slug in _keywords(buddy) and slug not in _keywords(bystander)


def test_ballroom_brawlers_still_gives_itself_the_keyword_when_it_declines_the_optional_target():
    eng = game()
    brawlers = card(eng, "Ballroom Brawlers")
    buddy = filler(eng, "Buddy", "Creature — Bear", power=2, toughness=2)
    attack(eng, [brawlers])
    answer(eng, pick_label("Nichts wählen", "Lifelink"))  # decline the optional target, then choose lifelink
    _recompute(eng)
    assert "lifelink" in _keywords(brawlers) and "lifelink" not in _keywords(buddy)
