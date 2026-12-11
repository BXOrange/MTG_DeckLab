"""BUG-98: "put a permanent card from your hand onto the battlefield" offers every permanent card.

RULE 110.4: "permanent" is not a card type, so the filter is the six permanent types, never a type-line word
"permanent" (which no card has).
"""

from __future__ import annotations

import dataclasses

import pytest

from mtg_analyzer.game.binding.core import build_effects
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.cards.card_query import PERMANENT_CARD_TYPES
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.parser.oracle.spec import EffectSpec


_ORACLE = {
    "Ugin, the Spirit Dragon": "+2: Ugin deals 3 damage to any target.\n\u2212X: Exile each permanent with mana value X or less that's one or more colors.\n\u221210: You gain 7 life, draw seven cards, then put up to seven permanent cards from your hand onto the battlefield.",
    "Kona, Rescue Beastie": "At the beginning of your second main phase, if Kona is tapped, you may put a permanent card from your hand onto the battlefield.",
    "Redshift, Rocketeer Chief": "Exhaust \u2014 {10}{R}{G}: Put any number of permanent cards from your hand onto the battlefield. (Activate each exhaust ability only once.)",
    "Emergency Powers": "Each player shuffles their hand and graveyard into their library, then draws seven cards. Exile Emergency Powers.\nAddendum \u2014 If you cast this spell during your main phase, you may put a permanent card with mana value 7 or less from your hand onto the battlefield.",
}


_TYPE_LINE = {
    "Ugin, the Spirit Dragon": "Legendary Planeswalker \u2014 Ugin",
    "Kona, Rescue Beastie": "Legendary Creature \u2014 Beast Survivor",
    "Redshift, Rocketeer Chief": "Legendary Creature \u2014 Human Pilot",
    "Emergency Powers": "Instant",
}


def _put_effects(name):
    res = parse_oracle(Card(id=name, name=name, type_line=_TYPE_LINE[name], oracle_text=_ORACLE[name],
                            is_instant=name == "Emergency Powers", is_creature=name != "Emergency Powers"))
    found = []

    def walk(x):
        if isinstance(x, EffectSpec):
            if x.type == "put_from_hand_onto_battlefield":
                found.append(x)
            walk(x.params)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
        elif hasattr(x, "effects"):
            walk(x.effects)

    for spec in res.specs:
        walk(spec)
    return res, found


def _hand_card(eng, cid, type_line, mv=0):
    o = GameObject(Card(id=cid, name=cid, type_line=type_line, converted_mana_cost=mv), owner_id="p1", zone=Zone.HAND)
    o.controller_id = "p1"
    eng.state.player_by_id("p1").hand.append(o)
    return o


def _run(name, hand):
    _, found = _put_effects(name)
    # The gate ("if Kona is tapped", "cast during your main phase") is not under test; the pick is.
    eff = dataclasses.replace(found[0], condition=None)
    eng = GameEngine.new_game([("p1", "A", []), ("p2", "B", [])], starting_life=20, starting_hand=0)
    src = GameObject(Card(id="src", name="Src", type_line="Legendary Planeswalker"), owner_id="p1", zone=Zone.BATTLEFIELD)
    src.controller_id = "p1"
    eng.state.add_to_battlefield(src)
    cards = [_hand_card(eng, *h) for h in hand]
    build_effects([eff], src)[0].apply(eng.rules.context, None)
    return eng.state.pending_choice, cards


@pytest.mark.parametrize("name", sorted(_ORACLE))
def test_parser_emits_the_permanent_types_not_the_word(name):
    _, found = _put_effects(name)
    assert len(found) == 1
    assert found[0].params["criteria"]["type"] == sorted(PERMANENT_CARD_TYPES)


def _offered_ids(choice):
    return {c["instance_id"] for c in choice["eligible"]}


@pytest.mark.parametrize("name", ["Ugin, the Spirit Dragon", "Kona, Rescue Beastie", "Redshift, Rocketeer Chief"])
def test_permanent_cards_are_offered_but_not_instants(name):
    choice, (creature, land, instant) = _run(
        name, [("c", "Creature \u2014 Bear"), ("l", "Land"), ("i", "Instant")])
    assert choice is not None, "nothing offered"
    assert _offered_ids(choice) == {creature.instance_id, land.instance_id}


def test_emergency_powers_cap_still_applies():
    choice, (small, _big, _instant) = _run(
        "Emergency Powers", [("s", "Creature \u2014 Bear", 7), ("b", "Creature \u2014 Giant", 8), ("i", "Instant", 1)])
    assert choice is not None, "nothing offered"
    assert _offered_ids(choice) == {small.instance_id}
