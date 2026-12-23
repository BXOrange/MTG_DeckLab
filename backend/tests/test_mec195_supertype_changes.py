"""MEC-195: snow and basic supertype changes in layer 4 (RULE 205.4a, 205.4g, 613.1d) -- Glittering Frost, Thermal Flux,
Arcum's Weathervane, Melting and Rootpath Purifier, each played on a real engine with the real cached card."""
from __future__ import annotations

from mtg_analyzer.game import continuous
from mtg_analyzer.game import mana_abilities as ma
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import activate, card, cast, filler, game, main_phase

BASIC_FOREST = "Basic Land — Forest"
SNOW_FOREST = "Basic Snow Land — Forest"


def _recompute(eng):
    eng.recompute_continuous_effects()


def _land(eng, type_line=BASIC_FOREST, player="p1", name="Forest"):
    return filler(eng, name, type_line, player=player)


def test_glittering_frost_makes_the_enchanted_land_snow_and_snow_mana_keeps_basic_and_types():
    eng = game()
    forest = _land(eng)
    assert not forest.has_supertype("snow") and not ma.is_snow_source_for(forest)
    frost = card(eng, "Glittering Frost", zone=Zone.HAND)
    cast(eng, frost, targets=[forest])
    _recompute(eng)
    assert frost.attached_to == forest.instance_id
    assert forest.has_supertype("snow") and ma.is_snow_source_for(forest)
    assert forest.has_supertype("basic") and forest.has_subtype("Forest")  # ruling 2021-02-05
    eng.state.battlefield.remove(frost)
    _recompute(eng)
    assert not forest.has_supertype("snow")  # RULE 613.6: the effect ends with its source


def test_melting_removes_snow_from_every_land_but_not_from_other_permanents():
    eng = game()
    mine, theirs = _land(eng, SNOW_FOREST), _land(eng, SNOW_FOREST, player="p2")
    snow_bear = filler(eng, "Snow Bear", "Snow Creature — Bear", power=1, toughness=1)
    assert mine.has_supertype("snow")
    melting = card(eng, "Melting")
    assert not mine.has_supertype("snow") and not theirs.has_supertype("snow")
    assert not ma.is_snow_source_for(mine)
    assert mine.has_supertype("basic") and mine.has_subtype("Forest")
    assert snow_bear.has_supertype("snow")  # lands only
    eng.state.battlefield.remove(melting)
    _recompute(eng)
    assert mine.has_supertype("snow")


def test_rootpath_purifier_makes_my_lands_and_library_lands_basic_and_they_stop_being_nonbasic():
    eng = game()
    nonbasic = _land(eng, "Land — Desert", name="Dust Bowl")
    theirs = _land(eng, "Land — Desert", player="p2", name="Their Desert")
    me = eng.state.player_by_id("p1")
    library_land = filler(eng, "Library Land", "Land", zone=Zone.LIBRARY)
    library_creature = filler(eng, "Library Bear", "Creature — Bear", zone=Zone.LIBRARY, power=1, toughness=1)
    opp_library_land = filler(eng, "Opp Library Land", "Land", player="p2", zone=Zone.LIBRARY)
    assert not nonbasic.has_supertype("basic")
    purifier = card(eng, "Rootpath Purifier")
    assert nonbasic.has_supertype("basic") and not theirs.has_supertype("basic")
    assert library_land in me.library and library_land.has_supertype("basic")
    assert not library_creature.has_supertype("basic") and not opp_library_land.has_supertype("basic")
    assert not nonbasic.has_subtype("Forest")  # ruling 2022-10-14: no basic land types are granted
    # Blood Moon-style "nonbasic" filters no longer reach it (ruling 3).
    assert not continuous._is_nonbasic(nonbasic)
    eng.state.battlefield.remove(purifier)
    _recompute(eng)
    assert not nonbasic.has_supertype("basic") and not library_land.has_supertype("basic")


def test_thermal_flux_toggles_snow_until_end_of_turn_and_draws_at_the_next_upkeep():
    eng = game()
    plain, snowy = _land(eng), _land(eng, SNOW_FOREST, name="Snow Forest")
    flux = card(eng, "Thermal Flux", zone=Zone.HAND)
    cast(eng, flux, targets=[plain], mode=0)
    _recompute(eng)
    assert plain.has_supertype("snow") and plain.has_supertype("basic")
    flux2 = card(eng, "Thermal Flux", zone=Zone.HAND)
    cast(eng, flux2, targets=[snowy], mode=1)
    _recompute(eng)
    assert not snowy.has_supertype("snow") and snowy.has_supertype("basic")
    from mtg_analyzer.game import durations
    durations.sweep(eng.state, "cleanup")
    _recompute(eng)
    assert not plain.has_supertype("snow") and snowy.has_supertype("snow")  # both effects end together


def test_arcum_s_weathervane_changes_snow_status_of_lands_for_good():
    eng = game()
    vane = card(eng, "Arcum's Weathervane")
    plain, snowy = _land(eng), _land(eng, SNOW_FOREST, name="Snow Forest")
    me = eng.state.player_by_id("p1")
    me.mana_pool.add_many({"C": 4})
    activate(eng, vane, 1, targets=[plain])  # "target nonsnow basic land becomes snow"
    _recompute(eng)
    assert plain.has_supertype("snow") and plain.has_supertype("basic")
    vane.tapped = False
    activate(eng, vane, 0, targets=[snowy])  # "target snow land is no longer snow"
    _recompute(eng)
    assert not snowy.has_supertype("snow")
    from mtg_analyzer.game import durations
    durations.sweep(eng.state, "cleanup")  # the end of the turn does not end a change that names no duration
    _recompute(eng)
    assert plain.has_supertype("snow") and not snowy.has_supertype("snow")  # no "until end of turn"


def test_rimefeather_owl_makes_every_permanent_with_an_ice_counter_snow_and_counts_them():
    eng = game()
    plain = _land(eng)
    owl = card(eng, "Rimefeather Owl")
    assert not plain.has_supertype("snow") and owl.has_supertype("snow")  # the Owl is printed snow
    plain.counters["ice"] = 1  # not put there by the Owl (ruling 2006-07-15)
    _recompute(eng)
    assert plain.has_supertype("snow") and ma.is_snow_source_for(plain)
    assert (owl.power, owl.toughness) == (2, 2)  # the Owl and the iced Forest
    plain.counters.pop("ice")
    _recompute(eng)
    assert not plain.has_supertype("snow") and (owl.power, owl.toughness) == (1, 1)


def test_the_snow_and_basic_target_kinds_offer_by_derived_supertype():
    """The four MEC-195 target kinds (ENG-72 golden predates them) offer by the derived supertype, not the type line."""
    from mtg_analyzer.game.targeting import TargetSpec, legal_targets

    eng = game()
    main_phase(eng)
    plain = _land(eng)
    snowy = _land(eng, SNOW_FOREST, name="Snow-Covered Forest")
    nonbasic = _land(eng, "Land", name="Nonbasic Land")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    snow_bear = filler(eng, "Snow Bear", "Snow Creature — Bear", power=2, toughness=2)

    def offers(kind):
        return {o["instance_id"] for o in legal_targets(eng.state, "p1", TargetSpec(kind=kind))}

    assert offers("snow_land") == {snowy.instance_id}
    assert offers("nonsnow_basic_land") == {plain.instance_id}
    assert offers("snow_permanent") == {snowy.instance_id, snow_bear.instance_id}
    assert offers("nonsnow_permanent") == {plain.instance_id, nonbasic.instance_id, bear.instance_id}
    # Melting removes snow from lands only: the snow land joins the nonsnow sides, the snow creature stays snow.
    card(eng, "Melting")
    _recompute(eng)
    assert offers("snow_land") == set()
    assert offers("nonsnow_basic_land") == {plain.instance_id, snowy.instance_id}
    assert offers("snow_permanent") == {snow_bear.instance_id}
