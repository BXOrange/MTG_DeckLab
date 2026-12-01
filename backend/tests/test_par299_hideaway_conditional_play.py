"""PAR-299: the parsed Hideaway payoff "[Then if <condition>,] you may play the exiled card without paying its mana
cost [if <condition>]" (Clive's Hideaway, Collector's Cage, Howltooth Hollow, Rabble Rousing, Shelldock Isle) on the
existing `play_hideaway_card` effect (RULE 607.2a linked exile, RULE 608.2g), with the two new shared conditions
"each player has no cards in hand" and "a library has N or fewer cards in it".

Official rulings checked (understand-card ``rulings``): see the Hideaway land tests; the payoff checks its condition on
resolution only, and playing the card follows normal timing / land-drop rules."""

from __future__ import annotations

import pytest

from mtg_analyzer.config import DB_PATH
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.card_registry import is_registered
from mtg_analyzer.game.static_conditions import condition_holds
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import MODELED, parse_oracle
from mtg_analyzer.services.card_database import CardDatabase
from tests.test_hideaway_keyword import _game

NAMES = ["Clive's Hideaway", "Collector's Cage", "Howltooth Hollow", "Rabble Rousing", "Shelldock Isle"]


@pytest.mark.parametrize("name", NAMES)
def test_the_cards_are_parsed_not_hand_authored(name):
    assert not is_registered(name)
    assert parse_oracle(CardDatabase(DB_PATH).get_card(name)).coverage == MODELED


def test_the_two_new_conditions_answer_per_player():
    engine, player, _land, _cards = _game(available=6)
    state = engine.state
    for p in state.players:
        p.hand.clear()
    each = {"kind": "each_player_cards_in_hand_at_most", "amount": 0}
    assert condition_holds(each, state, None, player.id)
    other = state.player_by_id("p2")
    other.add_to_zone(GameObject(Card(id="c", name="C", type_line="Sorcery", is_sorcery=True), owner_id="p2",
                                 zone=Zone.HAND), Zone.HAND)
    assert not condition_holds(each, state, None, player.id)           # one player's card is enough to fail
    small = {"kind": "any_library_cards_at_most", "amount": 3}
    assert not condition_holds(small, state, None, player.id)          # every library still holds 8 or so
    del other.library[3:]
    assert condition_holds(small, state, None, "p3")                   # any player's library, not only the holder's


def _land(name, hidden_count=4):
    engine, player, old_land, cards = _game(available=hidden_count + 2)
    player.hand.remove(old_land)
    land = GameObject(CardDatabase(DB_PATH).get_card(name), owner_id=player.id, zone=Zone.HAND)
    bind_from_catalogue(land)
    player.add_to_zone(land, Zone.HAND)
    hidden = cards[-1]
    hidden.card = CardDatabase(DB_PATH).get_card("Lightning Bolt")
    bind_from_catalogue(hidden)
    engine.play_land(player, land)
    engine.resolve_until_stable()
    engine.resolve_pending_choice(str(hidden.instance_id))
    assert hidden in player.exile and hidden.face_down_in_exile
    land.tapped = False
    return engine, player, land, hidden


def _activate(engine, player, land, color_mana):
    player.mana_pool.add_many(color_mana)
    engine.activate_ability(player, land, 0)
    engine.rules.resolve_top_of_stack()


def test_howltooth_hollow_plays_the_card_only_when_every_hand_is_empty():
    engine, player, land, hidden = _land("Howltooth Hollow")
    for p in engine.state.players:
        p.hand.clear()
    # a hand card (any player's) fails the condition: the activation resolves without offering the card
    engine.state.player_by_id("p2").add_to_zone(GameObject(Card(id="c", name="C", type_line="Sorcery", is_sorcery=True),
                                                           owner_id="p2", zone=Zone.HAND), Zone.HAND)
    _activate(engine, player, land, {"B": 1})
    assert engine.state.pending_choice is None and hidden.zone == Zone.EXILE
    engine.state.player_by_id("p2").hand.clear()
    land.tapped = False
    _activate(engine, player, land, {"B": 1})
    assert engine.state.pending_choice["kind"] == "play_during_resolution"
    engine.play_resolution_card(player, hidden, targets=[engine.state.player_by_id("p3")])
    assert hidden.zone == Zone.STACK
    assert player.mana_pool.total() == 0                              # free: only the {B} activation was paid


def test_shelldock_isle_needs_a_library_of_twenty_or_fewer():
    forest = CardDatabase(DB_PATH).get_card("Forest")
    engine, player, land, hidden = _land("Shelldock Isle")
    for p in engine.state.players:                                    # every library holds more than 20 cards
        while len(p.library) <= 20:
            p.add_to_zone(GameObject(forest, owner_id=p.id, zone=Zone.LIBRARY), Zone.LIBRARY)
    _activate(engine, player, land, {"U": 1})
    assert engine.state.pending_choice is None and hidden.zone == Zone.EXILE
    del engine.state.player_by_id("p3").library[20:]                  # one library at exactly 20
    land.tapped = False
    _activate(engine, player, land, {"U": 1})
    assert engine.state.pending_choice["kind"] == "play_during_resolution"
    engine.play_resolution_card(player, hidden, targets=[engine.state.player_by_id("p3")])
    assert hidden.zone == Zone.STACK and player.mana_pool.total() == 0
