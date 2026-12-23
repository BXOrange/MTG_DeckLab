"""PAR-353 batch 11: hand-authored cards, each executed on the real engine with its real cached card.

RULE 603 (triggers), 608.2 (resolution), 702.16 (protection), 509 (blocking), 510.2 (combat damage).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    RICH, activate, answer, attack, card, cast, enter, filler, game, pick_label, main_phase, put_on_battlefield, stack_library, step,
)


def _life(eng, pid):
    return eng.state.player_by_id(pid).life


def _hand(eng, pid="p1"):
    return len(eng.state.player_by_id(pid).hand)


# -- Reaver Titan ---------------------------------------------------------------------------------------------------------

def test_reaver_titan_has_protection_from_mana_value_three_or_less_and_hits_each_opponent_for_five():
    eng = game()
    titan = card(eng, "Reaver Titan")
    small = filler(eng, "Small", "Creature — Bear", player="p2", mv=3)
    big = filler(eng, "Big", "Creature — Bear", player="p2", mv=4)
    assert combat.is_protected_from(titan, small) and not combat.is_protected_from(titan, big)
    filler(eng, "Crew Member", "Creature — Human", power=4, toughness=4)
    activate(eng, titan, 0)  # Crew 4 (RULE 702.122): the Vehicle becomes an artifact creature until end of turn
    attack(eng, [titan])
    assert _life(eng, "p2") == 15


# -- Hollowmurk Siege -----------------------------------------------------------------------------------------------------

def _siege(mode):
    eng = game(library=12)
    siege = card(eng, "Hollowmurk Siege", zone=Zone.HAND)
    cast(eng, siege)
    answer(eng, pick_label(mode))
    assert siege.chosen_mode == mode.lower()
    return eng


def test_hollowmurk_siege_sultai_draws_once_per_turn_for_counters_on_your_creatures():
    eng = _siege("Sultai")
    mine = filler(eng, "Mine", "Creature — Elf", power=1, toughness=1)
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=1, toughness=1)
    hand = _hand(eng)
    eng.rules.add_counters(theirs, 1, "+1/+1")
    eng.resolve_until_stable()
    assert _hand(eng) == hand
    eng.rules.add_counters(mine, 1, "+1/+1")
    eng.resolve_until_stable()
    assert _hand(eng) == hand + 1
    eng.rules.add_counters(mine, 1, "charge")  # any counter kind, but "only once each turn"
    eng.resolve_until_stable()
    assert _hand(eng) == hand + 1


def test_hollowmurk_siege_abzan_counters_and_menaces_an_attacker():
    eng = _siege("Abzan")
    mine = filler(eng, "Mine", "Creature — Elf", power=1, toughness=1)
    eng.rules.add_counters(mine, 1, "+1/+1")  # the Sultai mode is not chosen: no draw
    eng.resolve_until_stable()
    attack(eng, [mine])
    answer(eng)
    eng.recompute_continuous_effects()
    assert mine.counters.get("+1/+1") == 2 and "menace" in mine.granted_keywords


# -- Thraben Charm --------------------------------------------------------------------------------------------------------

_CHARM_DAMAGE, _CHARM_DESTROY, _CHARM_EXILE = 0, 1, 2


def test_thraben_charm_deals_twice_the_number_of_your_creatures():
    eng = game()
    for i in range(3):
        filler(eng, f"Mine {i}", "Creature — Elf", power=1, toughness=1)
    victim = filler(eng, "Victim", "Creature — Troll", player="p2", power=9, toughness=9)
    cast(eng, card(eng, "Thraben Charm", zone=Zone.HAND), mode=[_CHARM_DAMAGE], targets=[victim])
    assert victim.damage_marked == 6


def test_thraben_charm_destroys_an_enchantment():
    eng = game()
    ench = filler(eng, "Pacifism", "Enchantment", player="p2")
    cast(eng, card(eng, "Thraben Charm", zone=Zone.HAND), mode=[_CHARM_DESTROY], targets=[ench])
    assert ench.zone == Zone.GRAVEYARD


def test_thraben_charm_exiles_any_number_of_graveyards_including_two():
    eng = game()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    for pid in ("p1", "p2"):
        filler(eng, f"Dead {pid}", "Creature — Elf", player=pid, zone=Zone.GRAVEYARD)
    cast(eng, card(eng, "Thraben Charm", zone=Zone.HAND), mode=[_CHARM_EXILE], targets=[p1, p2], groups=[[p1, p2]])
    assert all(o.name == "Thraben Charm" for o in p1.graveyard)
    assert len(p2.graveyard) == 0


# -- Time Stretch ---------------------------------------------------------------------------------------------------------

def test_time_stretch_queues_two_extra_turns_for_the_target_player():
    eng = game()
    p2 = eng.state.player_by_id("p2")
    cast(eng, card(eng, "Time Stretch", zone=Zone.HAND), targets=[p2])
    assert list(eng.state.extra_turns) == ["p2", "p2"]


# -- Tiamat ---------------------------------------------------------------------------------------------------------------

def _tiamat_library(eng):
    names = ["Shivan Dragon", "Shivan Dragon", "Dragonlord Ojutai", "Thundermaw Hellkite", "Glorybringer", "Bogardan Hellkite",
             "Goblin Guide"]
    return [card(eng, n, zone=Zone.LIBRARY) for n in names]


def test_tiamat_cast_fetches_up_to_five_dragons_with_different_names():
    eng = game(library=0)
    lib = _tiamat_library(eng)
    cast(eng, card(eng, "Tiamat", zone=Zone.HAND))
    for _ in range(8):
        if eng.state.pending_choice is None:
            break
        taken = {o.name for o in eng.state.player_by_id("p1").hand}
        answer(eng, lambda c: next((str(o["id"]) for o in c.get("options") or []
                                    if not any(n in str(o.get("label")) for n in taken)), None), limit=1)
    hand = [o.name for o in eng.state.player_by_id("p1").hand]
    assert len(hand) == 5 and len(set(hand)) == 5 and "Goblin Guide" not in hand and "Tiamat" not in hand


def test_tiamat_put_onto_the_battlefield_without_casting_searches_nothing():
    eng = game(library=0)
    _tiamat_library(eng)
    put_on_battlefield(eng, "Tiamat")
    answer(eng)
    assert _hand(eng) == 0


# -- Thief of Sanity ------------------------------------------------------------------------------------------------------

def _combat_damage(eng):
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()


def _thief_board():
    eng = game()
    thief = card(eng, "Thief of Sanity")
    top = [filler(eng, f"Top{i}", "Sorcery", player="p2", mv=2, zone=Zone.LIBRARY) for i in range(3)]
    deeper = filler(eng, "Deeper", "Sorcery", player="p2", mv=1, zone=Zone.LIBRARY)
    stack_library(eng, "p2", deeper, *reversed(top))  # Top0 is on top
    return eng, thief, top, deeper


def test_thief_of_sanity_exiles_one_of_three_face_down_and_mills_the_rest_into_their_graveyard():
    eng, thief, top, deeper = _thief_board()
    attack(eng, [thief])
    _combat_damage(eng)
    answer(eng, pick=pick_label("Top1"))
    p2 = eng.state.player_by_id("p2")
    assert top[1].zone == Zone.EXILE and top[1].face_down_in_exile and "p1" in top[1].face_down_exile_viewers
    assert top[0].zone == Zone.GRAVEYARD and top[2].zone == Zone.GRAVEYARD and top[0] in p2.graveyard
    assert deeper.zone == Zone.LIBRARY  # only three cards were looked at


def test_thief_of_sanity_lets_you_cast_the_exiled_card_with_mana_of_any_type():
    eng, thief, top, deeper = _thief_board()
    bolt = card(eng, "Lightning Bolt", player="p2", zone=Zone.LIBRARY)
    stack_library(eng, "p2", bolt)
    attack(eng, [thief])
    _combat_damage(eng)
    answer(eng, pick=pick_label("Lightning Bolt"))
    assert bolt.zone == Zone.EXILE
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    main_phase(eng)
    p1.mana_pool.add_many({"G": 1})  # {R} paid with green: "mana of any type can be spent"
    eng.cast_spell(p1, bolt, targets=[p2])
    eng.resolve_until_stable()
    assert p2.life == 15 and bolt.zone == Zone.GRAVEYARD


# -- Tezzeret, Master of the Bridge ---------------------------------------------------------------------------------------

_TEZZERET_ULT = 2


def test_tezzeret_ultimate_exiles_ten_and_puts_only_the_artifact_cards_onto_the_battlefield():
    eng = game(library=20)
    tez = card(eng, "Tezzeret, Master of the Bridge")
    tez.counters["loyalty"] = 8
    arts = [card(eng, n, zone=Zone.LIBRARY) for n in ("Sol Ring", "Mind Stone", "Arcane Signet")]
    lands = [filler(eng, f"Land{i}", "Land", zone=Zone.LIBRARY) for i in range(7)]
    deeper = filler(eng, "Eleventh", "Artifact", zone=Zone.LIBRARY)
    stack_library(eng, "p1", deeper, *lands, *arts)  # the ten cards on top: 3 artifacts + 7 lands
    activate(eng, tez, _TEZZERET_ULT)
    answer(eng)
    assert all(o.zone == Zone.BATTLEFIELD for o in arts)
    assert all(o.zone == Zone.EXILE for o in lands)
    assert deeper.zone == Zone.LIBRARY  # exactly ten were exiled


def test_tezzeret_plus_two_damages_each_opponent_and_gains_life_for_each_artifact_you_control():
    eng = game()
    tez = card(eng, "Tezzeret, Master of the Bridge")
    filler(eng, "Rock", "Artifact")
    filler(eng, "Rock 2", "Artifact")
    activate(eng, tez, 0)
    assert _life(eng, "p2") == 18 and _life(eng, "p1") == 22


# -- Mendicant Core, Guidelight -------------------------------------------------------------------------------------------

def _mendicant_cast_artifact(speed, pay):
    eng = game()
    card(eng, "Mendicant Core, Guidelight")
    eng.state.player_by_id("p1").speed = speed
    ring = card(eng, "Sol Ring", zone=Zone.HAND)
    p = eng.state.player_by_id("p1")
    main_phase(eng)
    p.mana_pool.add_many({"C": 2})  # {1} for Sol Ring and {1} for the copy
    eng.cast_spell(p, ring)
    eng.resolve_until_stable()
    answer(eng, lambda choice: "pay" if pay else "decline")
    eng.resolve_until_stable()
    return [o for o in eng.state.battlefield if o.name == "Sol Ring"]


def test_mendicant_core_copies_an_artifact_spell_at_max_speed_for_one():
    rings = _mendicant_cast_artifact(speed=4, pay=True)
    assert len(rings) == 2 and sum(1 for o in rings if o.is_token) == 1


def test_mendicant_core_does_not_copy_below_max_speed():
    assert len(_mendicant_cast_artifact(speed=3, pay=True)) == 1


def test_mendicant_core_declining_the_payment_makes_no_copy():
    assert len(_mendicant_cast_artifact(speed=4, pay=False)) == 1


# -- Planetarium of Wan Shi Tong ------------------------------------------------------------------------------------------

def _planetarium_scry(eng, planetarium):
    """Scry 2 for {1}, keeping everything on top, then answer nothing else: the cast offer is the open choice."""
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"C": 1})
    activate(eng, planetarium, 0)
    for _ in range(4):
        choice = eng.state.pending_choice
        if choice is None or choice.get("kind") != "scry":
            break
        answer(eng, pick_label("oben", "behalten"), limit=1)
    eng.resolve_until_stable()


def test_planetarium_scry_offers_a_free_cast_of_the_top_card_only_once_each_turn():
    eng = game(library=8)
    planetarium = card(eng, "Planetarium of Wan Shi Tong")
    p1 = eng.state.player_by_id("p1")
    bears = card(eng, "Grizzly Bears", zone=Zone.LIBRARY)
    stack_library(eng, "p1", bears)
    _planetarium_scry(eng, planetarium)
    assert eng.state.pending_choice["kind"] == "play_during_resolution"
    eng.play_resolution_card(p1, bears)
    eng.resolve_until_stable()
    assert bears.zone == Zone.BATTLEFIELD and p1.mana_pool.total() == 0  # cast without paying {1}{G}
    # a second scry the same turn does nothing more
    planetarium.tapped = False
    second = card(eng, "Grizzly Bears", zone=Zone.LIBRARY)
    stack_library(eng, "p1", second)
    _planetarium_scry(eng, planetarium)
    assert second.zone == Zone.LIBRARY and eng.state.pending_choice is None


# -- Consult the Star Charts ----------------------------------------------------------------------------------------------

def _star_charts(kicked):
    eng = game()
    for i in range(3):
        filler(eng, f"Land{i}", "Land")
    top = [filler(eng, f"Top{i}", "Sorcery", mv=2, zone=Zone.LIBRARY) for i in range(5)]
    stack_library(eng, "p1", *reversed(top))  # Top0 is on top; three lands: look at the top three
    cast(eng, card(eng, "Consult the Star Charts", zone=Zone.HAND), kicked=kicked)
    return eng, top


def test_consult_the_star_charts_takes_one_of_the_top_x_and_bottoms_the_rest():
    eng, top = _star_charts(kicked=False)
    answer(eng, pick_label("Top1"), limit=3)
    p1 = eng.state.player_by_id("p1")
    assert top[1] in p1.hand and len(p1.hand) == 1
    assert {o.name for o in p1.library[:2]} == {"Top0", "Top2"}  # the other two looked-at cards went to the bottom
    assert top[3].zone == Zone.LIBRARY and top[3] not in p1.library[:2]  # deeper cards untouched


def test_consult_the_star_charts_kicked_takes_two():
    eng, top = _star_charts(kicked=True)
    answer(eng, pick_label("Top0", "Top2"), limit=4)
    hand = {o.name for o in eng.state.player_by_id("p1").hand}
    assert len(hand) == 2 and hand <= {"Top0", "Top1", "Top2"}


# -- Strength of Will -----------------------------------------------------------------------------------------------------

def test_strength_of_will_makes_the_creature_indestructible_and_grows_it_by_the_damage_dealt():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    other = filler(eng, "Other", "Creature — Bear", power=2, toughness=2)
    source = filler(eng, "Pinger", "Creature — Elemental", player="p2", power=0, toughness=5)
    cast(eng, card(eng, "Strength of Will", zone=Zone.HAND), targets=[bear])
    eng.rules.deal_damage(bear, 5, source)  # lethal, but indestructible
    eng.resolve_until_stable()
    assert bear.zone == Zone.BATTLEFIELD and bear.plus_one_counters == 5
    eng.rules.deal_damage(other, 1, source)  # the other creature gained nothing
    eng.resolve_until_stable()
    assert other.plus_one_counters == 0


def test_strength_of_will_grant_ends_with_the_turn():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    source = filler(eng, "Pinger", "Creature — Elemental", player="p2", power=0, toughness=5)
    cast(eng, card(eng, "Strength of Will", zone=Zone.HAND), targets=[bear])
    eng._step_cleanup()  # RULE 514.2: "until end of turn" effects end
    eng.rules.deal_damage(bear, 1, source)
    eng.resolve_until_stable()
    assert bear.plus_one_counters == 0


# -- Geode Golem ----------------------------------------------------------------------------------------------------------

def _geode_board(casts=0, mana=0):
    eng = game()
    golem = card(eng, "Geode Golem")
    commander = card(eng, "Grizzly Bears", zone=Zone.COMMAND)
    commander.is_commander = True
    eng.state.player_by_id("p1").commander_casts[commander.instance_id] = casts
    attack(eng, [golem])
    if mana:
        eng.state.player_by_id("p1").mana_pool.add_many({"C": mana})
    _combat_damage(eng)
    return eng, commander


def test_geode_golem_casts_your_commander_for_free_while_the_trigger_resolves():
    eng, commander = _geode_board()
    assert eng.state.pending_choice["kind"] == "play_during_resolution"
    eng.play_resolution_card(eng.state.player_by_id("p1"), commander)
    eng.resolve_until_stable()
    assert commander.zone == Zone.BATTLEFIELD


def test_geode_golem_still_charges_the_commander_tax_and_can_be_declined():
    eng, commander = _geode_board(casts=1, mana=2)  # {2} commander tax, no mana cost
    p1 = eng.state.player_by_id("p1")
    assert eng.state.pending_choice["kind"] == "play_during_resolution"
    eng.play_resolution_card(p1, commander)
    eng.resolve_until_stable()
    assert commander.zone == Zone.BATTLEFIELD and p1.mana_pool.total() == 0

    eng2, commander2 = _geode_board()
    eng2.resolve_pending_choice("decline")
    eng2.resolve_until_stable()
    assert commander2.zone == Zone.COMMAND


def test_geode_golem_offers_nothing_when_the_tax_cannot_be_paid():
    eng, commander = _geode_board(casts=1)
    assert eng.state.pending_choice is None and commander.zone == Zone.COMMAND


# -- Extract from Darkness ------------------------------------------------------------------------------------------------

def test_extract_from_darkness_mills_each_player_then_reanimates_from_any_graveyard_including_just_milled():
    eng = game()
    milled = filler(eng, "Milled Giant", "Creature — Giant", player="p2", power=5, toughness=5, zone=Zone.LIBRARY)
    chaff = filler(eng, "Chaff", "Sorcery", player="p2", zone=Zone.LIBRARY)
    old = filler(eng, "Old Bones", "Creature — Skeleton", player="p1", power=1, toughness=1, zone=Zone.GRAVEYARD)
    mine = [filler(eng, f"Mine{i}", "Sorcery", player="p1", zone=Zone.LIBRARY) for i in range(2)]
    stack_library(eng, "p1", *mine)
    stack_library(eng, "p2", milled, chaff)  # chaff on top
    cast(eng, card(eng, "Extract from Darkness", zone=Zone.HAND))
    choice = eng.state.pending_choice
    labels = [str(o.get("label")) for o in choice["options"]]
    assert any("Milled Giant" in l for l in labels) and any("Old Bones" in l for l in labels)
    answer(eng, pick_label("Milled Giant"))
    assert milled.zone == Zone.BATTLEFIELD and milled.controller_id == "p1"
    assert chaff.zone == Zone.GRAVEYARD and all(o.zone == Zone.GRAVEYARD for o in mine)


# -- Skittering Cicada ----------------------------------------------------------------------------------------------------

def test_skittering_cicada_gets_the_colorless_spells_mana_value_and_trample():
    eng = game()
    cicada = card(eng, "Skittering Cicada")
    cast(eng, card(eng, "Sol Ring", zone=Zone.HAND))  # colorless, mana value 1
    eng.recompute_continuous_effects()
    assert (cicada.power, cicada.toughness) == (cicada.card.power + 1, cicada.card.toughness + 1)
    assert "trample" in cicada.granted_keywords or "trample" in getattr(cicada, "temp_keywords", set())
    big = card(eng, "Sundering Titan", zone=Zone.HAND)  # colorless, mana value 8
    cast(eng, big)
    eng.recompute_continuous_effects()
    assert cicada.power == cicada.card.power + 1 + 8


def test_skittering_cicada_ignores_colored_spells():
    eng = game()
    cicada = card(eng, "Skittering Cicada")
    cast(eng, card(eng, "Grizzly Bears", zone=Zone.HAND))
    eng.recompute_continuous_effects()
    assert cicada.power == cicada.card.power


# -- Tiller Engine --------------------------------------------------------------------------------------------------------

def _land_enters(eng, tapped, player="p1"):
    land = card(eng, "Forest", player, zone=Zone.HAND)
    eng.state.player_by_id(player).hand[:] = []
    land.zone = Zone.BATTLEFIELD
    eng.state.add_to_battlefield(land)
    land.tapped = tapped
    enter(eng, land)
    return land


def test_tiller_engine_untaps_the_land_that_entered_tapped():
    eng = game()
    card(eng, "Tiller Engine")
    land = _land_enters(eng, tapped=True)
    answer(eng, pick_label("Untap"))
    assert not land.tapped


def test_tiller_engine_can_instead_tap_a_nonland_permanent_an_opponent_controls():
    eng = game()
    card(eng, "Tiller Engine")
    victim = filler(eng, "Victim", "Creature — Elf", player="p2", power=1, toughness=1)
    their_land = filler(eng, "Their Land", "Land", player="p2")
    land = _land_enters(eng, tapped=True)
    answer(eng, lambda c: pick_label("Tap target")(c) if c["kind"] != "trigger_target" else str(victim.instance_id))
    assert victim.tapped and land.tapped and not their_land.tapped


def test_tiller_engine_does_nothing_for_an_untapped_land_or_an_opponents_land():
    eng = game()
    card(eng, "Tiller Engine")
    _land_enters(eng, tapped=False)
    assert eng.state.pending_choice is None
    _land_enters(eng, tapped=True, player="p2")
    assert eng.state.pending_choice is None


# -- Rite of the Raging Storm ---------------------------------------------------------------------------------------------

def _rite_upkeep(active_index):
    eng = game()
    card(eng, "Rite of the Raging Storm")
    eng.state.active_player_index = active_index
    pid = eng.state.active_player.id
    step(eng, "upkeep", pid)
    return eng, pid


def test_rite_of_the_raging_storm_gives_each_players_upkeep_a_lightning_rager_to_that_player():
    for index, pid in ((0, "p1"), (1, "p2")):
        eng, _ = _rite_upkeep(index)
        ragers = [o for o in eng.state.battlefield if o.name == "Lightning Rager"]
        assert len(ragers) == 1 and ragers[0].controller_id == pid
        eng.recompute_continuous_effects()
        rager = ragers[0]
        assert (rager.power, rager.toughness) == (5, 1)
        assert {"trample", "haste"} <= set(rager.granted_keywords) | set(rager.intrinsic_keywords)


def test_rite_of_the_raging_storm_lightning_rager_is_sacrificed_at_end_step():
    eng, _ = _rite_upkeep(0)
    rager = next(o for o in eng.state.battlefield if o.name == "Lightning Rager")
    step(eng, "end", "p1")
    assert rager.zone != Zone.BATTLEFIELD


def test_rite_of_the_raging_storm_lightning_ragers_cannot_attack_its_controller_or_their_planeswalkers():
    eng, _ = _rite_upkeep(1)  # p2's upkeep: p2 gets a Lightning Rager (haste); p1 controls the Rite
    rager = next(o for o in eng.state.battlefield if o.name == "Lightning Rager")
    other = card(eng, "Grizzly Bears", "p2")
    p2 = eng.state.player_by_id("p2")
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    defender = eng.legal_defenders_for(p2)[0]
    assert not eng._can_attack(p2, rager, eng.state.player_by_id("p1"))
    assert eng._can_attack(p2, other, eng.state.player_by_id("p1"))
    with pytest.raises(ValueError):
        eng.declare_attackers(p2, [{"attacker": rager, "defender": defender}])
    eng.declare_attackers(p2, [{"attacker": other, "defender": defender}])
    assert other.attacking


# -- Jace, the Mind Sculptor (-12) ------------------------------------------------------------------------------------------

_JACE_ULTIMATE = 3  # +2, 0, -1, -12 in printed order


def test_jace_minus_twelve_exiles_target_players_library_then_shuffles_their_hand_into_it():
    eng = game(library=6)
    jace = card(eng, "Jace, the Mind Sculptor")
    jace.counters["loyalty"] = 12
    p2 = eng.state.player_by_id("p2")
    in_hand = filler(eng, "Held Card", "Creature — Elf", player="p2", zone=Zone.HAND)
    in_graveyard = filler(eng, "Dead Card", "Creature — Elf", player="p2", zone=Zone.GRAVEYARD)
    own_library = len(eng.state.player_by_id("p1").library)
    activate(eng, jace, _JACE_ULTIMATE, targets=[p2])
    answer(eng)
    # RULE 701.13 + 701.24: the 6 library cards were exiled first; only the hand (now 1 card) is shuffled into the library.
    assert len(eng.state.player_by_id("p1").library) == own_library
    assert in_hand.zone == Zone.LIBRARY and len(p2.library) == 1 and not p2.hand
    assert in_graveyard.zone == Zone.GRAVEYARD
    assert len(p2.exile) == 6


# -- Brimaz, King of Oreskos ----------------------------------------------------------------------------------------------

def _cat_tokens(eng, player):
    return [o for o in eng.state.battlefield if o.name == "Cat Soldier" and o.controller_id == player]


def test_brimaz_attacking_makes_a_vigilant_cat_soldier_that_is_attacking():
    eng = game()
    brimaz = put_on_battlefield(eng, "Brimaz, King of Oreskos")
    attack(eng, [brimaz])
    (cat,) = _cat_tokens(eng, "p1")
    assert cat.attacking and not cat.tapped  # vigilance token put in attacking, not declared (RULE 508.4)
    assert (cat.power, cat.toughness) == (1, 1)


def test_brimaz_blocking_makes_a_cat_soldier_blocking_that_creature():
    eng = game()
    eng.state.active_player_index = 1
    attacker = put_on_battlefield(eng, "Grizzly Bears", "p2")
    brimaz = put_on_battlefield(eng, "Brimaz, King of Oreskos")
    attack(eng, [attacker])
    eng.state.current_step = "declare_blockers"
    eng.declare_blockers(eng.state.player_by_id("p1"), [{"blocker": brimaz, "attacker": attacker}])
    eng.resolve_until_stable()
    (cat,) = _cat_tokens(eng, "p1")
    assert cat.blocking == attacker.instance_id  # RULE 509.1g-style: blocking that creature without having been declared
    assert cat.instance_id in attacker.blocked_by
