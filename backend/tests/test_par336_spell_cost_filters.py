"""PAR-336: spell cost discounts filtered by colour pair, colour + type, historic and the chosen type (RULE 601.2f).

Oketra's Monument ("white creature spells you cast"), Goblin Anarchomancer / Nightscape Familiar (a colour union),
Jhoira's Familiar ("historic" = RULE 700.6); Urza's Incubator (hand-authored, every player's chosen type) is checked on the engine.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game import continuous
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle

GENERIC_DISCOUNT = 1
INCUBATOR_DISCOUNT = 2


def _spec(text: str) -> dict:
    parsed = parse_oracle(Card(id="src", name="Test Source", type_line="Artifact", oracle_text=text))
    assert parsed.modeled, text
    (effect,) = [e for spec in parsed.specs for e in spec.effects if e.type == "cost_reduction"]
    return effect.params


@pytest.mark.parametrize("text,expected", [
    ("White creature spells you cast cost {1} less to cast.",
     {"generic": 1, "increase": False, "spell_filter": {"color": "W", "card_type": "creature"}}),
    ("Each spell you cast that's red or green costs {1} less to cast.",
     {"generic": 1, "increase": False, "spell_filter": {"color_any": ["R", "G"]}}),
    ("Blue spells and red spells you cast cost {1} less to cast.",
     {"generic": 1, "increase": False, "spell_filter": {"color_any": ["U", "R"]}}),
    ("Historic spells you cast cost {1} less to cast.",
     {"generic": 1, "increase": False, "spell_filter": {"any_of": [{"card_type": "artifact"}, {"legendary": True}, {"subtype": "saga"}]}}),
])
def test_filtered_spell_discounts_parse_to_the_cast_triggers_filters(text, expected):
    assert _spec(text) == expected


def _engine():
    return GameEngine.new_game([("p1", "A", []), ("p2", "B", [])], starting_life=20, starting_hand=0)


def _source(eng, oracle, controller="p1"):
    card = Card(id="src", name="Test Source", type_line="Artifact", oracle_text=oracle)
    obj = GameObject(card, owner_id=controller, zone=Zone.BATTLEFIELD)
    obj.controller_id = controller
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    eng.recompute_continuous_effects()
    return obj


def _spell(type_line, mana_cost, *, is_creature=False, is_legendary=False):
    return GameObject(
        Card(id="sp", name="Spell", type_line=type_line, mana_cost_string=mana_cost, is_creature=is_creature,
             is_legendary=is_legendary, power=1 if is_creature else None,
             toughness=1 if is_creature else None),
        owner_id="p1", zone=Zone.STACK)


def _net(eng, spell, caster="p1"):
    return continuous.cost_reduction_for(eng.state, eng.state.player_by_id(caster), spell)[0]


def test_white_creature_discount_needs_both_the_colour_and_the_type():
    eng = _engine()
    _source(eng, "White creature spells you cast cost {1} less to cast.")
    assert _net(eng, _spell("Creature — Human", "{1}{W}", is_creature=True)) == GENERIC_DISCOUNT
    assert _net(eng, _spell("Creature — Human", "{1}{R}", is_creature=True)) == 0
    assert _net(eng, _spell("Sorcery", "{1}{W}")) == 0


def test_colour_union_discounts_either_colour_only():
    eng = _engine()
    _source(eng, "Each spell you cast that's red or green costs {1} less to cast.")
    assert _net(eng, _spell("Sorcery", "{1}{R}")) == GENERIC_DISCOUNT
    assert _net(eng, _spell("Sorcery", "{1}{G}")) == GENERIC_DISCOUNT
    assert _net(eng, _spell("Sorcery", "{1}{U}")) == 0
    assert _net(eng, _spell("Sorcery", "{1}{R}"), caster="p2") == 0  # "you cast": the opponent gets nothing


def test_historic_is_an_artifact_a_legendary_or_a_saga():
    eng = _engine()
    _source(eng, "Historic spells you cast cost {1} less to cast.")
    assert _net(eng, _spell("Artifact", "{2}")) == GENERIC_DISCOUNT
    assert _net(eng, _spell("Legendary Creature — Elf", "{1}{G}", is_creature=True, is_legendary=True)) == GENERIC_DISCOUNT
    assert _net(eng, _spell("Enchantment — Saga", "{1}{W}")) == GENERIC_DISCOUNT
    assert _net(eng, _spell("Creature — Elf", "{1}{G}", is_creature=True)) == 0


def test_urzas_incubator_chosen_type_discount_reads_the_choice_and_covers_every_player():
    # Hand-authored (`card_catalogue/u/urza_s_incubator.py`): the only unscoped "of the chosen type" discount.
    eng = _engine()
    card = Card(id="inc", name="Urza's Incubator", type_line="Artifact",
                oracle_text="As this artifact enters, choose a creature type.\n"
                            "Creature spells of the chosen type cost {2} less to cast.")
    src = GameObject(card, owner_id="p1", zone=Zone.BATTLEFIELD)
    src.controller_id = "p1"
    bind_from_catalogue(src)
    eng.state.add_to_battlefield(src)
    eng.recompute_continuous_effects()
    src.chosen_type = "Elf"
    elf = _spell("Creature — Elf", "{3}{G}", is_creature=True)
    assert _net(eng, elf) == INCUBATOR_DISCOUNT
    assert _net(eng, elf, caster="p2") == INCUBATOR_DISCOUNT  # unscoped: all spells
    assert _net(eng, _spell("Creature — Goblin", "{3}{R}", is_creature=True)) == 0


# -- RULE 500.4 / 106.4: "You don't lose unspent <color> mana as steps and phases end." -------------------------------


def test_retain_mana_static_keeps_the_named_colour_across_a_step_end():
    parsed = parse_oracle(Card(id="src", name="Test Source", type_line="Creature — Elemental", is_creature=True,
                               power=1, toughness=1,
                               oracle_text="You don't lose unspent red mana as steps and phases end."))
    assert parsed.modeled
    (effect,) = [e for spec in parsed.specs for e in spec.effects]
    assert (effect.type, effect.params) == ("retain_mana", {"colors": ["R"]})
    eng = _engine()
    _source(eng, "You don't lose unspent red mana as steps and phases end.")
    pool = eng.state.player_by_id("p1").mana_pool
    pool.add("R", 2)
    pool.add("G", 1)
    continuous.empty_mana_pool(eng.state, eng.state.player_by_id("p1"))
    assert pool.pool.get("R", 0) == 2 and pool.pool.get("G", 0) == 0
