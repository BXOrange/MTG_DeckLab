"""Planar Nexus is every nonbasic land type (and keeps its own mana abilities)."""
from mtg_analyzer.game.continuous import has_subtype
from mtg_analyzer.game.card_catalogue.p.planar_nexus import NONBASIC_LAND_TYPES
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, game


def test_has_every_nonbasic_land_type_and_no_basic_one():
    engine = game()
    nexus = card(engine, "Planar Nexus")
    engine.recompute_continuous_effects()
    for land_type in NONBASIC_LAND_TYPES:
        assert has_subtype(nexus, land_type), land_type
    assert not has_subtype(nexus, "Forest") and not has_subtype(nexus, "Plains")


def test_mana_abilities_still_work():
    engine = game()
    nexus = card(engine, "Planar Nexus")
    player = engine.state.player_by_id("p1")
    assert engine.tap_for_mana(player, nexus, option_index=0) == {"C": 1}
    assert nexus.tapped
