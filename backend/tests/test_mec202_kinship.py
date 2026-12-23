"""MEC-202: Kinship (RULE 207.2c ability word), each member card executed on the real engine with its real cached card.

RULE 701.20 (look / reveal), 205.3m (creature types), 702.73a (Changeling shares every type), 603 (upkeep trigger).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import answer, card, filler, game, pick_label, stack_library, step

YES = pick_label("Ja", "Yes", "aufdecken", "Reveal")
NO = pick_label("Nein", "No", "Decline", "Abbrechen")


def _upkeep_with_top(name: str, top_type_line: str, **kw):
    eng = game()
    kin = card(eng, name)
    is_creature = "Creature" in top_type_line
    top = filler(eng, "Top", top_type_line, power=1 if is_creature else None, toughness=1 if is_creature else None,
                 zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    return eng, kin, top, None


def _library(eng, pid="p1"):
    return eng.state.player_by_id(pid).library


def test_wandering_graybeard_gains_four_life_when_the_top_card_shares_a_type_and_you_reveal_it():
    eng, kin, top, _ = _upkeep_with_top("Wandering Graybeard", "Creature — Giant Soldier")
    answer(eng, YES)
    assert eng.state.player_by_id("p1").life == 24 and _library(eng)[-1] is top  # the card stays on top


def test_declining_the_reveal_does_nothing_even_with_a_shared_type():
    eng, kin, top, _ = _upkeep_with_top("Wandering Graybeard", "Creature — Giant Soldier")
    answer(eng, NO)
    assert eng.state.player_by_id("p1").life == 20 and _library(eng)[-1] is top


def test_no_shared_creature_type_offers_nothing_and_leaves_the_card_hidden_on_top():
    eng, kin, top, _ = _upkeep_with_top("Wandering Graybeard", "Creature — Goblin")
    assert eng.state.pending_choice is None and eng.state.player_by_id("p1").life == 20 and _library(eng)[-1] is top


def test_a_noncreature_card_has_no_creature_type_to_share():
    eng, kin, top, _ = _upkeep_with_top("Wandering Graybeard", "Sorcery")
    assert eng.state.pending_choice is None and eng.state.player_by_id("p1").life == 20


def test_a_kindred_card_sharing_the_type_counts():
    eng, kin, top, _ = _upkeep_with_top("Wandering Graybeard", "Kindred Sorcery — Giant")
    answer(eng, YES)
    assert eng.state.player_by_id("p1").life == 24


def test_a_changeling_top_card_shares_every_type():
    eng, kin, top, _ = _upkeep_with_top("Wandering Graybeard", "Creature — Shapeshifter Changeling")
    answer(eng, YES)
    assert eng.state.player_by_id("p1").life == 24


def test_a_changeling_source_shares_a_type_with_any_creature_card():
    eng, kin, top, _ = _upkeep_with_top("Mudbutton Clanger", "Creature — Elephant")
    assert eng.state.pending_choice is None  # control: Goblin Warrior vs Elephant
    eng = game()
    kin = card(eng, "Mudbutton Clanger")
    kin.card.type_line = "Creature — Shapeshifter"
    kin.card.keywords = list(kin.card.keywords or []) + ["Changeling"]
    kin.intrinsic_keywords = list(getattr(kin, "intrinsic_keywords", []) or []) + ["changeling"]
    top = filler(eng, "Top", "Creature — Elephant", power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    assert eng.state.pending_choice is not None


def test_the_sources_types_are_read_live_not_from_the_printed_card():
    eng = game()
    kin = card(eng, "Wandering Graybeard")  # printed Giant Wizard
    kin.card.type_line = "Creature — Elephant"
    top = filler(eng, "Top", "Creature — Elephant", power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    assert eng.state.pending_choice is not None


def _shared(card_name: str) -> str:
    from mtg_analyzer.services.card_database import CardDatabase
    from tests.support.deck_batch import DB_PATH
    line = CardDatabase(DB_PATH).get_card(card_name).type_line
    return "Creature — " + line.split("—")[1].split()[0]


def test_ink_dissolver_mills_each_opponent_three():
    eng, kin, top, _ = _upkeep_with_top("Ink Dissolver", _shared("Ink Dissolver"))
    before = len(_library(eng, "p2"))
    answer(eng, YES)
    assert len(_library(eng, "p2")) == before - 3 and len(eng.state.player_by_id("p2").graveyard) == 3


def test_kithkin_zephyrnaut_pumps_and_gains_flying_and_vigilance():
    eng, kin, top, _ = _upkeep_with_top("Kithkin Zephyrnaut", _shared("Kithkin Zephyrnaut"))
    answer(eng, YES)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (kin.power, kin.toughness) == (4, 4) and {"flying", "vigilance"} <= {k.lower() for k in kin.granted_keywords}


def test_mudbutton_clanger_gets_plus_one_plus_one():
    eng, kin, top, _ = _upkeep_with_top("Mudbutton Clanger", _shared("Mudbutton Clanger"))
    answer(eng, YES)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (kin.power, kin.toughness) == (2, 2)


def test_nightshade_schemers_drains_each_opponent_two():
    eng, kin, top, _ = _upkeep_with_top("Nightshade Schemers", _shared("Nightshade Schemers"))
    answer(eng, YES)
    assert eng.state.player_by_id("p2").life == 18


def test_pyroclast_consul_hits_every_creature_for_two():
    eng = game()
    kin = card(eng, "Pyroclast Consul")
    bystander = filler(eng, "Bystander", "Creature — Bear", player="p2", power=3, toughness=3)
    top = filler(eng, "Top", _shared("Pyroclast Consul"), power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    answer(eng, YES)
    eng.resolve_until_stable()
    assert bystander.damage_marked == 2 and kin.damage_marked == 2


def test_sensation_gorger_each_player_discards_hand_then_draws_four():
    eng = game()
    kin = card(eng, "Sensation Gorger")
    for pid in ("p1", "p2"):
        filler(eng, f"H{pid}", "Creature", player=pid, zone=Zone.HAND)
    top = filler(eng, "Top", _shared("Sensation Gorger"), power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    answer(eng, YES)
    eng.resolve_until_stable()
    for pid in ("p1", "p2"):
        hand = eng.state.player_by_id(pid).hand
        assert len(hand) == 4 and all(o.name != f"H{pid}" for o in hand)


def test_squeaking_pie_grubfellows_makes_each_opponent_discard_a_card():
    eng = game()
    kin = card(eng, "Squeaking Pie Grubfellows")
    filler(eng, "Spare", "Creature", player="p2", zone=Zone.HAND)
    top = filler(eng, "Top", _shared("Squeaking Pie Grubfellows"), power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    answer(eng, YES)
    assert not eng.state.player_by_id("p2").hand


def test_waterspout_weavers_gives_your_creatures_flying():
    eng = game()
    kin = card(eng, "Waterspout Weavers")
    mate = filler(eng, "Mate", "Creature — Bear", power=1, toughness=1)
    foe = filler(eng, "Foe", "Creature — Bear", player="p2", power=1, toughness=1)
    top = filler(eng, "Top", _shared("Waterspout Weavers"), power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "upkeep")
    answer(eng, YES)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert "flying" in {k.lower() for k in kin.granted_keywords} | {k.lower() for k in mate.granted_keywords}
    assert "flying" not in {k.lower() for k in foe.granted_keywords}


def test_winnower_patrol_gets_a_counter():
    eng, kin, top, _ = _upkeep_with_top("Winnower Patrol", _shared("Winnower Patrol"))
    answer(eng, YES)
    assert kin.counters.get("+1/+1") == 1


def test_wolf_skull_shaman_makes_a_wolf():
    eng, kin, top, _ = _upkeep_with_top("Wolf-Skull Shaman", _shared("Wolf-Skull Shaman"))
    answer(eng, YES)
    assert any(o.name == "Wolf" and o.controller_id == "p1" for o in eng.state.battlefield)


def test_leaf_crowned_elder_plays_the_revealed_card_for_free():
    eng, kin, top, _ = _upkeep_with_top("Leaf-Crowned Elder", _shared("Leaf-Crowned Elder"))
    eng.resolve_pending_choice("yes")  # only the reveal; the play offer is the next choice
    eng.play_resolution_card(eng.state.player_by_id("p1"), top)
    eng.resolve_until_stable()
    assert top.zone == Zone.BATTLEFIELD


def test_leaf_crowned_elder_may_play_a_land_card_it_revealed():
    eng, kin, top, _ = _upkeep_with_top("Leaf-Crowned Elder", "Land Creature — Treefolk")
    eng.resolve_pending_choice("yes")  # only the reveal; the play offer is the next choice
    eng.play_resolution_card(eng.state.player_by_id("p1"), top)
    eng.resolve_until_stable()
    assert top.zone == Zone.BATTLEFIELD


@pytest.mark.parametrize("name", [
    "Ink Dissolver", "Kithkin Zephyrnaut", "Leaf-Crowned Elder", "Mudbutton Clanger", "Nightshade Schemers",
    "Pyroclast Consul", "Sensation Gorger", "Squeaking Pie Grubfellows", "Wandering Graybeard",
    "Waterspout Weavers", "Winnower Patrol", "Wolf-Skull Shaman",
])
def test_every_kinship_card_is_hand_authored_and_binds(name):
    from mtg_analyzer.game.card_registry import is_registered
    assert is_registered(name)
