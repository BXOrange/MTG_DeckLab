"""BUG-91: the mana abilities that left global decks unplayable, executed on a real engine."""

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.card_registry import is_card_covered
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.game.mana_abilities import (
    mana_abilities_for,
    restriction_predicate_for_activation,
    restriction_predicate_for_cast,
    restriction_predicate_for_turn_face_up,
)
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.mana.mana_cost import ManaCost
from tests.support.card_cache import get_cached_card

CARDS = [
    "Delighted Halfling", "Cavern of Souls", "Boseiju, Who Shelters All", "Lion's Eye Diamond", "Incubation Druid",
    "Grove of the Burnwillows", "Jegantha, the Wellspring", "Axebane Guardian", "Overgrown Zealot", "Diamond Lion",
]


def _game():
    engine = GameEngine.new_game([("p1", "A", []), ("p2", "B", [])], starting_hand=0, starting_life=20)
    return engine, engine.state.player_by_id("p1")


def _put(engine, name_or_card, player="p1", zone=Zone.BATTLEFIELD):
    card = get_cached_card(name_or_card) if isinstance(name_or_card, str) else name_or_card
    obj = GameObject(card, owner_id=player, zone=zone)
    obj.controller_id = player
    bind_from_catalogue(obj)
    if zone == Zone.BATTLEFIELD:
        engine.state.add_to_battlefield(obj)
        obj.summoning_sick = False
    else:
        engine.state.player_by_id(player).add_to_zone(obj, zone)
    return obj


def _spell(name, type_line, cost, **flags):
    return Card(id=name, name=name, type_line=type_line, mana_cost_string=cost, **flags)


@pytest.mark.parametrize("name", CARDS)
def test_card_is_covered(name):
    assert is_card_covered(get_cached_card(name))


@pytest.mark.parametrize("source_name, type_line, flags, uncounterable", [
    ("Delighted Halfling", "Legendary Creature — Elf", {"is_creature": True, "is_legendary": True}, True),
    ("Boseiju, Who Shelters All", "Instant", {"is_instant": True}, True),
    ("Boseiju, Who Shelters All", "Creature — Elf", {"is_creature": True}, False),
])
def test_spend_makes_matching_spell_uncounterable(source_name, type_line, flags, uncounterable):
    engine, player = _game()
    engine.advance_step()
    while engine.state.current_step != "main1":
        engine.advance_step()
    source = _put(engine, source_name)
    source.tapped = False
    abilities = mana_abilities_for(source, state=engine.state)
    index = len(abilities) - 1  # the ability that carries the rider is printed last
    cost = "{1}" if source_name.startswith("Boseiju") else "{W}"
    spell = _put(engine, _spell("Probe", type_line, cost, converted_mana_cost=1, **flags), zone=Zone.HAND)
    engine.tap_for_mana(player, source, ability_index=index)
    engine.cast_spell(player, spell)
    assert engine.rules._is_cant_be_countered(spell) is uncounterable


def test_cavern_uncounterable_only_for_chosen_type():
    engine, player = _game()
    while engine.state.current_step != "main1":
        engine.advance_step()
    cavern = _put(engine, "Cavern of Souls")
    cavern.chosen_type = "elf"
    elf = _put(engine, _spell("Elf", "Creature — Elf", "{G}", is_creature=True, converted_mana_cost=1), zone=Zone.HAND)
    engine.tap_for_mana(player, cavern, ability_index=1, option_index=4)
    engine.cast_spell(player, elf)
    assert engine.rules._is_cant_be_countered(elf)


def test_lions_eye_diamond_discards_and_is_never_offered_during_a_choice():
    engine, player = _game()
    diamond = _put(engine, "Lion's Eye Diamond")
    _put(engine, _spell("Held", "Instant", "{U}", is_instant=True), zone=Zone.HAND)
    offers = [a for a in engine.legal_actions(player) if a["type"] == "tap_for_mana"]
    assert offers and offers[0]["discards_hand"]
    engine.state.pending_choice = {"kind": "any"}
    with pytest.raises(ValueError):
        engine.tap_for_mana(player, diamond)
    engine.state.pending_choice = None
    engine.tap_for_mana(player, diamond, option_index=1)
    assert player.mana_pool.pool["U"] == 3 and not player.hand
    assert diamond.zone == Zone.GRAVEYARD


def test_diamond_lion_shares_the_instant_only_ability():
    engine, player = _game()
    lion = _put(engine, "Diamond Lion")
    _put(engine, _spell("Held", "Instant", "{U}", is_instant=True), zone=Zone.HAND)
    engine.tap_for_mana(player, lion, option_index=4)
    assert player.mana_pool.pool["G"] == 3 and not player.hand
    assert lion.zone == Zone.GRAVEYARD


def test_incubation_druid_triples_with_a_counter():
    engine, player = _game()
    _put(engine, "Forest")
    druid = _put(engine, "Incubation Druid")
    assert mana_abilities_for(druid, state=engine.state)[0].options == [{"G": 1}]
    engine.rules.add_counters(druid, 1, "+1/+1")
    engine.tap_for_mana(player, druid)
    assert player.mana_pool.pool["G"] == 3


def test_grove_gives_each_opponent_life_only_for_coloured_mana():
    engine, player = _game()
    grove = _put(engine, "Grove of the Burnwillows")
    engine.tap_for_mana(player, grove, ability_index=1)
    assert [p.life for p in engine.state.players] == [20, 21]
    grove.tapped = False
    engine.tap_for_mana(player, grove, ability_index=0)
    assert [p.life for p in engine.state.players] == [20, 21]


def test_jegantha_mana_pays_pips_but_never_generic():
    engine, player = _game()
    jegantha = _put(engine, "Jegantha, the Wellspring")
    engine.tap_for_mana(player, jegantha)
    pool = player.mana_pool
    allows = restriction_predicate_for_cast(_put(engine, _spell("S", "Instant", "{W}", is_instant=True), zone=Zone.HAND))
    assert pool.can_pay(ManaCost.parse("{W}{U}{B}{R}{G}"), allows_restriction=allows)
    assert not pool.can_pay(ManaCost.parse("{1}"), allows_restriction=allows)
    assert not pool.can_pay(ManaCost.parse("{W}{1}"), allows_restriction=allows)
    pool.add("C", 1)
    assert pool.can_pay(ManaCost.parse("{W}{1}"), allows_restriction=allows)
    pool.pay(ManaCost.parse("{W}{1}"), allows_restriction=allows)
    assert pool.pool["C"] == 0
    assert pool.total() == 4
    assert pool.can_pay(ManaCost.parse("{U}{B}{R}{G}"), allows_restriction=allows)


def test_axebane_counts_defenders():
    engine, player = _game()
    guardian = _put(engine, "Axebane Guardian")
    _put(engine, Card(id="wall", name="Wall", type_line="Creature — Wall", is_creature=True, power=0, toughness=3,
                      keywords=["Defender"]))
    _put(engine, Card(id="bear", name="Bear", type_line="Creature — Bear", is_creature=True, power=2, toughness=2))
    engine.recompute_continuous_effects()
    produced = engine.tap_for_mana(player, guardian, color_split={"W": 1, "U": 1})
    assert produced == {"W": 1, "U": 1}


def test_overgrown_zealot_mana_only_turns_permanents_face_up():
    engine, player = _game()
    zealot = _put(engine, "Overgrown Zealot")
    engine.tap_for_mana(player, zealot, ability_index=1, option_index=4)
    cost, pool = ManaCost.parse("{G}{G}"), player.mana_pool
    assert pool.can_pay(cost, allows_restriction=restriction_predicate_for_turn_face_up())
    spell = _put(engine, _spell("S", "Instant", "{G}", is_instant=True), zone=Zone.HAND)
    assert not pool.can_pay(cost, allows_restriction=restriction_predicate_for_cast(spell))
    assert not pool.can_pay(cost, allows_restriction=restriction_predicate_for_activation(zealot))
