"""Benevolent Geist (hand-authored back face of Malevolent Hermit)."""

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.card_registry import is_card_covered
from mtg_analyzer.game.card_registry.core import castable_back_half
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from tests.support.card_cache import get_cached_card
from tests.support.catalogue import two_player_game

FULL_NAME = "Malevolent Hermit // Benevolent Geist"


def _geist(engine):
    obj = GameObject(castable_back_half(get_cached_card(FULL_NAME)), owner_id="p1", zone=Zone.BATTLEFIELD)
    obj.controller_id = "p1"
    bind_from_catalogue(obj)
    engine.state.add_to_battlefield(obj)
    return obj


def _spell(controller_id, type_line):
    card = Card(id=type_line + controller_id, name=type_line, type_line=type_line,
                is_creature=type_line == "Creature", is_instant=type_line == "Instant")
    obj = GameObject(card, owner_id=controller_id, zone=Zone.STACK)
    obj.controller_id = controller_id
    return obj


def test_covered():
    assert is_card_covered(get_cached_card(FULL_NAME))


def test_only_your_noncreature_spells_cant_be_countered():
    engine, _ = two_player_game()
    _geist(engine)
    assert engine.rules._is_cant_be_countered(_spell("p1", "Instant"))
    assert not engine.rules._is_cant_be_countered(_spell("p1", "Creature"))
    assert not engine.rules._is_cant_be_countered(_spell("p2", "Instant"))


def test_dying_geist_is_exiled_instead():
    engine, player = two_player_game()
    geist = _geist(engine)
    engine.rules.destroy(geist)
    engine.resolve_until_stable()
    assert geist.zone == Zone.EXILE
