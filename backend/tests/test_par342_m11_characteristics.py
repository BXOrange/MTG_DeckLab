"""PAR-342 milestone 11: characteristic-setting and scaled P/T ("becomes a <type> ...", base power and toughness "equal to",
"+N/+N for each"), each executed on the real engine with its real cached card.

RULE 205.1b / 205.3 (types added or replaced), 105.3 / 613.1e (a stated colour replaces colours), 611.2a / 514.2 (a duration
and its end), 611.2c (a resolving effect measures its value once), 613.4b / 613.4c (layer 7b set, layer 7c modification),
305.6 (basic land types), 707.9b (the "except" part of a copy), 105.4 (the chosen color).
"""
from __future__ import annotations

from mtg_analyzer.game import combat
from mtg_analyzer.game.continuous import has_subtype
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, answer, attack, card, cast, enter, filler, game, main_phase

ME, OPP = "p1", "p2"


def _recompute(eng):
    eng.recompute_continuous_effects()


def _pt(obj):
    return obj.power, obj.toughness


def _bear(eng, name="Bear", player=ME, types="Creature — Bear", power=2, toughness=2, **kw):
    return filler(eng, name, types, player=player, power=power, toughness=toughness, **kw)


def _activate(eng, source, index=0, pool=None, **kw):
    main_phase(eng)
    player = eng.state.player_by_id(source.controller_id)
    player.mana_pool.add_many(pool if pool is not None else RICH)
    eng.activate_ability(player, source, index, **kw)
    eng.resolve_until_stable()


def _end_turn_effects(eng):
    eng._step_cleanup()  # RULE 514.2: "until end of turn" effects end
    _recompute(eng)


def _cast_noncreature(eng, controller=ME):
    spell = filler(eng, "Opt", "Sorcery", player=controller, zone=Zone.HAND)
    cast(eng, spell)


def _enter_from_hand(eng, name, player=ME):
    obj = card(eng, name, player, zone=Zone.HAND)
    eng.state.player_by_id(player).hand[:] = [o for o in eng.state.player_by_id(player).hand if o is not obj]
    obj.zone = Zone.BATTLEFIELD
    eng.state.add_to_battlefield(obj)
    obj.summoning_sick = False
    enter(eng, obj)
    return obj


# -- "~ becomes <type>, gets +N/+N, and gains <keywords> until end of turn" --------------------------------------------


def test_dragonsoul_knight_becomes_a_dragon_with_plus_five_plus_three_flying_and_trample_until_end_of_turn():
    eng = game()
    knight = card(eng, "Dragonsoul Knight")
    _recompute(eng)
    base = _pt(knight)
    assert has_subtype(knight, "human") and not combat.has(knight, "flying")
    _activate(eng, knight)
    assert _pt(knight) == (base[0] + 5, base[1] + 3)
    assert has_subtype(knight, "dragon") and not has_subtype(knight, "human")  # RULE 205.3m: the creature types are replaced
    assert combat.has(knight, "flying") and combat.has(knight, "trample") and combat.has(knight, "first strike")
    _end_turn_effects(eng)
    assert _pt(knight) == base and has_subtype(knight, "human") and not combat.has(knight, "flying")


def test_paragon_of_the_amesha_becomes_an_angel_with_plus_three_plus_three_flying_and_lifelink():
    eng = game()
    paragon = card(eng, "Paragon of the Amesha")
    _recompute(eng)
    base = _pt(paragon)
    _activate(eng, paragon)
    assert _pt(paragon) == (base[0] + 3, base[1] + 3)
    assert has_subtype(paragon, "angel")
    assert combat.has(paragon, "flying") and combat.has(paragon, "lifelink")
    _end_turn_effects(eng)
    assert _pt(paragon) == base and not combat.has(paragon, "lifelink")


def test_bogardan_dragonheart_pays_a_sacrifice_then_is_a_four_four_dragon_with_flying_and_haste():
    eng = game()
    heart = card(eng, "Bogardan Dragonheart")
    fodder = _bear(eng, "Fodder")
    _recompute(eng)
    _activate(eng, heart, sacrifice_choice=fodder.instance_id)
    assert fodder.zone == Zone.GRAVEYARD
    assert _pt(heart) == (4, 4)
    assert has_subtype(heart, "dragon") and not has_subtype(heart, "human")
    # (`combat.has` also reads the ability text, which names flying; the derived grants are the layer-6 result.)
    assert {"flying", "haste"} <= {k.lower() for k in heart.granted_keywords}
    _end_turn_effects(eng)
    assert _pt(heart) != (4, 4) and not heart.granted_keywords and has_subtype(heart, "human")


def test_wishful_merfolk_loses_defender_and_becomes_a_human_for_the_turn():
    eng = game()
    merfolk = card(eng, "Wishful Merfolk")
    _recompute(eng)
    assert combat.has(merfolk, "defender") and has_subtype(merfolk, "merfolk")
    _activate(eng, merfolk)
    assert not combat.has(merfolk, "defender")
    assert has_subtype(merfolk, "human") and not has_subtype(merfolk, "merfolk")
    _end_turn_effects(eng)
    assert combat.has(merfolk, "defender") and has_subtype(merfolk, "merfolk")


def test_mizzium_tank_becomes_an_artifact_creature_with_plus_one_plus_one_on_a_noncreature_cast():
    eng = game()
    tank = card(eng, "Mizzium Tank")
    _recompute(eng)
    assert not tank.is_creature
    _cast_noncreature(eng)
    _recompute(eng)
    assert tank.is_creature and _pt(tank) == (4, 3)  # RULE 301.7: the printed 3/2 of the Vehicle, plus +1/+1
    _end_turn_effects(eng)
    assert not tank.is_creature


def test_the_fantasticar_becomes_an_artifact_creature_when_its_controller_accepts():
    eng = game()
    car = card(eng, "The Fantasticar")
    _recompute(eng)
    assert not car.is_creature
    _cast_noncreature(eng)
    answer(eng, lambda choice: next((str(o["id"]) for o in choice.get("options") or [] if str(o.get("id")) in ("yes", "accept")), None))
    _recompute(eng)
    assert car.is_creature
    _end_turn_effects(eng)
    assert not car.is_creature


def test_the_fantasticar_stays_a_vehicle_when_its_controller_declines():
    eng = game()
    car = card(eng, "The Fantasticar")
    _cast_noncreature(eng)
    answer(eng, lambda choice: next((str(o["id"]) for o in choice.get("options") or [] if str(o.get("id")) in ("no", "decline")), None))
    _recompute(eng)
    assert not car.is_creature


# -- "until end of turn, that creature becomes a <colour> <type> in addition to its other types and gains <keyword>" ----


def test_scuttling_sentinel_makes_the_countered_creature_a_blue_crab_with_hexproof_until_end_of_turn():
    eng = game()
    bear = _bear(eng)
    foe = _bear(eng, "Foe", OPP)
    _enter_from_hand(eng, "Scuttling Sentinel")
    answer(eng)
    eng.resolve_until_stable()
    _recompute(eng)
    assert _pt(bear) == (3, 3) and _pt(foe) == (2, 2)  # the +1/+1 counter went on another creature you control
    assert has_subtype(bear, "crab") and has_subtype(bear, "bear")  # added, not replaced
    assert combat.has(bear, "hexproof")
    assert bear.colors == {"U"}  # RULE 105.3: a stated colour is the creature's only colour
    _end_turn_effects(eng)
    assert not has_subtype(bear, "crab") and not combat.has(bear, "hexproof") and bear.colors != {"U"}


# -- base power and toughness equal to another object's, measured once ------------------------------------------------


def test_galion_sets_another_creatures_base_power_and_toughness_to_its_own_until_end_of_turn():
    eng = game()
    galion = card(eng, "Galion, Elvenking's Butler")
    small = _bear(eng, "Small", power=1, toughness=1)
    _recompute(eng)
    expected = _pt(galion)
    attack(eng, [galion])
    answer(eng)
    eng.resolve_until_stable()
    _recompute(eng)
    assert _pt(small) == expected
    _end_turn_effects(eng)
    assert _pt(small) == (1, 1)


def test_galion_measures_its_power_once_when_the_trigger_resolves():
    # RULE 611.2c: the set value is fixed as the effect begins; a later change to Galion's power does not move it.
    eng = game()
    galion = card(eng, "Galion, Elvenking's Butler")
    small = _bear(eng, "Small", power=1, toughness=1)
    _recompute(eng)
    expected = _pt(galion)
    attack(eng, [galion])
    answer(eng)
    eng.resolve_until_stable()
    galion.counters["+1/+1"] = galion.counters.get("+1/+1", 0) + 3
    _recompute(eng)
    assert _pt(small) == expected and _pt(galion) == (expected[0] + 3, expected[1] + 3)


def test_unruly_krasis_sets_another_creature_to_x_x_where_x_is_its_power():
    eng = game()
    krasis = card(eng, "Unruly Krasis")
    small = _bear(eng, "Small", power=1, toughness=1)
    _recompute(eng)
    x = krasis.power
    attack(eng, [krasis])
    answer(eng)
    eng.resolve_until_stable()
    _recompute(eng)
    assert _pt(small) == (x, x)
    _end_turn_effects(eng)
    assert _pt(small) == (1, 1)


def test_unruly_krasis_never_picks_itself_as_the_other_creature():
    eng = game()
    krasis = card(eng, "Unruly Krasis")
    _recompute(eng)
    before = _pt(krasis)
    attack(eng, [krasis])
    answer(eng)
    eng.resolve_until_stable()
    _recompute(eng)
    assert _pt(krasis) == before  # "another target creature": with no other creature the trigger has no target


def test_eldrazi_mimic_copies_the_power_and_toughness_of_an_entering_colorless_creature():
    eng = game()
    mimic = card(eng, "Eldrazi Mimic")
    _recompute(eng)
    big = filler(eng, "Big", "Creature — Eldrazi", power=5, toughness=6)
    _recompute(eng)
    enter(eng, big)
    answer(eng)
    eng.resolve_until_stable()
    _recompute(eng)
    assert _pt(mimic) == (5, 6)
    _end_turn_effects(eng)
    assert _pt(mimic) != (5, 6)


def test_eldrazi_mimic_ignores_a_colored_creature_entering():
    eng = game()
    mimic = card(eng, "Eldrazi Mimic")
    _recompute(eng)
    before = _pt(mimic)
    green = filler(eng, "Green", "Creature — Elf", power=5, toughness=6, mana_cost_string="{G}", mv=1)
    _recompute(eng)
    enter(eng, green)
    answer(eng)
    eng.resolve_until_stable()
    _recompute(eng)
    assert _pt(mimic) == before


# -- "+N/+N for each" counts ------------------------------------------------------------------------------------------------


def test_earthen_ally_gets_plus_one_power_for_each_color_among_allies_you_control():
    eng = game()
    ally = card(eng, "Earthen Ally")
    _recompute(eng)
    base = ally.power
    filler(eng, "Red Ally", "Creature — Ally", power=1, toughness=1, mana_cost_string="{R}", mv=1)
    filler(eng, "Blue Ally", "Creature — Ally", power=1, toughness=1, mana_cost_string="{U}", mv=1)
    filler(eng, "Blue Ally 2", "Creature — Ally", power=1, toughness=1, mana_cost_string="{U}", mv=1)
    filler(eng, "Red Bear", "Creature — Bear", power=1, toughness=1, mana_cost_string="{R}{G}", mv=2)  # not an Ally
    _recompute(eng)
    assert ally.power == base + 2  # red and blue Allies: two colors; the two-color Bear is no Ally


def test_enemy_of_enlightenment_shrinks_by_one_for_each_card_in_your_opponents_hands():
    eng = game()
    enemy = card(eng, "Enemy of Enlightenment")
    _recompute(eng)
    base = _pt(enemy)
    for index in range(3):
        filler(eng, f"Held{index}", "Creature", player=OPP, power=1, toughness=1, zone=Zone.HAND)
    filler(eng, "Mine", "Creature", player=ME, power=1, toughness=1, zone=Zone.HAND)  # your own hand does not count
    _recompute(eng)
    assert _pt(enemy) == (base[0] - 3, base[1] - 3)


def test_blademane_baku_gets_plus_two_power_for_each_ki_counter_removed_as_its_cost():
    eng = game()
    baku = card(eng, "Blademane Baku")
    baku.counters["ki"] = 3
    _recompute(eng)
    base = baku.power
    _activate(eng, baku, x=2)
    assert baku.counters.get("ki", 0) == 1
    _recompute(eng)
    assert baku.power == base + 4
    _end_turn_effects(eng)
    assert baku.power == base


# -- statics and copies ------------------------------------------------------------------------------------------------------


def test_deep_freeze_makes_the_host_a_zero_four_blue_wall_that_keeps_only_defender():
    eng = game()
    bear = _bear(eng, "Bear", power=4, toughness=4, mana_cost_string="{R}", mv=1, keywords=["Trample"], oracle_text="Trample")
    aura = card(eng, "Deep Freeze")
    aura.attached_to = bear.instance_id
    _recompute(eng)
    assert _pt(bear) == (0, 4)
    assert combat.has(bear, "defender") and not combat.has(bear, "trample")
    assert has_subtype(bear, "wall") and has_subtype(bear, "bear")  # the Wall type is added to the other types
    assert "U" in bear.colors and "R" in bear.colors  # in addition to its other colors


def test_nylea_s_presence_makes_the_enchanted_land_every_basic_land_type():
    eng = game()
    land = filler(eng, "Wasteland Plot", "Land", power=None, toughness=None)
    aura = card(eng, "Nylea's Presence")
    aura.attached_to = land.instance_id
    _recompute(eng)
    for land_type in ("plains", "island", "swamp", "mountain", "forest"):
        assert has_subtype(land, land_type)


def test_alloy_golem_is_the_color_chosen_as_it_enters():
    eng = game()
    golem = card(eng, "Alloy Golem", zone=Zone.HAND)
    cast(eng, golem)
    assert eng.state.pending_choice["kind"] == "choose_color"
    eng.resolve_pending_choice("R")
    eng.resolve_until_stable()
    _recompute(eng)
    assert golem.zone == Zone.BATTLEFIELD and golem.colors == {"R"}
    assert golem.is_artifact  # "It's still an artifact."


def test_rebuild_the_city_makes_three_creature_copies_of_the_land_with_vigilance_and_menace():
    eng = game()
    land = filler(eng, "Elven Grove", "Land", power=None, toughness=None)
    cast(eng, card(eng, "Rebuild the City", zone=Zone.HAND), targets=[land])
    _recompute(eng)
    copies = [o for o in eng.state.battlefield if o.name == "Elven Grove" and o is not land]
    assert len(copies) == 3
    for copy in copies:
        assert copy.is_creature and copy.is_land and _pt(copy) == (3, 3)  # still lands: the creature type is in addition
        assert combat.has(copy, "vigilance") and combat.has(copy, "menace")
    assert not land.is_creature


def test_graceful_antelope_turns_a_land_into_a_plains_while_it_stays_on_the_battlefield():
    eng = game()
    antelope = card(eng, "Graceful Antelope")
    land = filler(eng, "Wasteland Plot", "Land", player=OPP)
    attack(eng, [antelope])
    eng.state.current_step = "combat_damage"
    eng._step_combat_damage()
    eng.rules.put_triggers_on_stack()
    eng.resolve_until_stable()
    answer(eng, lambda choice: next((str(o["id"]) for o in choice.get("options") or [] if str(o.get("id")) in ("yes", "accept")), None))
    eng.resolve_until_stable()
    _recompute(eng)
    assert has_subtype(land, "plains")  # RULE 305.7: it is a Plains, and loses other land types
    eng.state.battlefield.remove(antelope)  # "until ~ leaves the battlefield"
    antelope.zone = Zone.GRAVEYARD
    eng.state.player_by_id(ME).graveyard.append(antelope)
    eng.state.fire_event(GameEvent(EventType.LEAVES_BATTLEFIELD, controller_id=ME, instance_id=antelope.instance_id))
    eng.resolve_until_stable()
    _recompute(eng)
    assert not has_subtype(land, "plains")


# -- side gains of the same widenings -----------------------------------------------------------------------------------


def test_traitorous_instinct_steals_untaps_and_pumps_with_a_leading_until_end_of_turn_clause():
    eng = game()
    victim = _bear(eng, "Victim", OPP)
    victim.tapped = True
    cast(eng, card(eng, "Traitorous Instinct", zone=Zone.HAND), targets=[victim])
    _recompute(eng)
    assert victim.controller_id == ME and not victim.tapped
    assert _pt(victim) == (4, 2) and "haste" in {k.lower() for k in victim.granted_keywords}
    _end_turn_effects(eng)
    assert _pt(victim) == (2, 2)


def test_oko_the_tricksters_ultimate_makes_each_creature_you_control_a_ten_ten_trampler_for_the_turn():
    eng = game()
    oko = card(eng, "Oko, the Trickster")
    oko.counters["loyalty"] = 8
    mine, other = _bear(eng, "Mine"), _bear(eng, "Mine2")
    foe = _bear(eng, "Foe", OPP)
    _recompute(eng)
    _activate(eng, oko, 2)
    answer(eng)
    _recompute(eng)
    assert _pt(mine) == (10, 10) and _pt(other) == (10, 10) and _pt(foe) == (2, 2)
    assert "trample" in {k.lower() for k in mine.granted_keywords}
    late = _bear(eng, "Late")
    _recompute(eng)
    assert _pt(late) == (2, 2)  # RULE 611.2c: only the creatures there as the ability resolved
    _end_turn_effects(eng)
    assert _pt(mine) == (2, 2)


# -- fail-closed pins -------------------------------------------------------------------------------------------------------


def test_a_base_power_and_toughness_set_with_no_stated_duration_stays_unclaimed():
    # RULE 611.2a: with no duration it would last for the rest of the game, which no printed shape of this row means.
    from mtg_analyzer.parser.oracle.catalogue.clause_reading import ClauseReading
    from mtg_analyzer.parser.oracle.segmenter.effect_body import parse_effect_body

    assert parse_effect_body("its base power and toughness become equal to ~'s power and toughness.",
                             reading=ClauseReading(previous_subject=True)) is None
    assert parse_effect_body("its base power and toughness become equal to ~'s power and toughness until end of turn.",
                             reading=ClauseReading(previous_subject=True)) is not None


def test_a_base_power_and_toughness_copied_from_a_creature_that_is_not_in_context_stays_unclaimed():
    from mtg_analyzer.parser.oracle.catalogue.clause_reading import STANDALONE
    from mtg_analyzer.parser.oracle.segmenter.effect_body import parse_effect_body

    assert parse_effect_body("~'s base power and toughness become equal to that creature's power and toughness until end of turn.",
                             reading=STANDALONE) is None


def test_a_copy_exception_keeps_a_keyword_list_whole_but_still_splits_at_a_new_subject():
    from mtg_analyzer.parser.oracle.catalogue.effect_rows.damage_copy import parse_copy_except_tail

    assert parse_copy_except_tail("they have vigilance and menace")["add_keywords"] == ["vigilance", "menace"]
    both = parse_copy_except_tail("it isn't legendary and it's an artifact in addition to its other types")
    assert both["not_legendary"] and both["add_types"] == ["Artifact"]
    assert parse_copy_except_tail("they have vigilance and bogus") is None  # an unknown keyword fails the whole tail
