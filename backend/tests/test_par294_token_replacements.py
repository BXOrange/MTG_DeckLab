"""PAR-294: the "create / be created" replacement shapes (RULE 111.1, 614.1a, 614.5, 616.1).

Cards are bound through the parser fallback onto a real engine; tokens come from the real `create_token` path.
"""
import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.replacements import replacement_clause_specs
from mtg_analyzer.services.token_database import default_token_database

TWICE = "If 1 or more tokens would be created under your control, twice that many of those tokens are created instead."
BILBO = "If you would create a Food token, instead create a Food token and a Treasure token."
QUINA = "If 1 or more tokens would be created under your control, those tokens plus a 1/1 green Frog creature token are created instead."
VISITOR = "If 1 or more artifact tokens would be created under your control, that many 5/5 red Dragon creature tokens with flying are created instead."
VAMPIRE = "If an opponent would create a Clue, they create a Blood instead."


def _engine():
    eng = GameEngine.new_game([("p1", "P1", []), ("p2", "P2", [])], starting_hand=0)
    eng.state.current_step = "main1"
    return eng


def _permanent(eng, name, oracle, type_line="Creature — Human"):
    card = Card(id=name, name=name, type_line=type_line, oracle_text=oracle)
    obj = GameObject(card, owner_id="p1", zone=Zone.BATTLEFIELD)
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _make(eng, player, name, count=1):
    eng.rules.create_token(player, default_token_database().get_token(name), count)


def _names(eng, player):
    return sorted(o.name for o in eng.state.battlefield if o.controller_id == player and o.is_token)


def test_parse_shapes():
    assert replacement_clause_specs(TWICE)[0].type == "double_tokens"
    assert replacement_clause_specs(BILBO)[0].params == {"token_name": "Treasure", "only_token": "Food"}
    assert replacement_clause_specs(QUINA)[0].params["fixed_amount"] == 1
    assert replacement_clause_specs(VISITOR)[0].params["from_artifact_tokens"] is True
    assert replacement_clause_specs(VAMPIRE)[0].params["scope"] == "opponents"
    # fail closed: a same-kind "swap" and an unclaimed extra clause claim nothing
    assert replacement_clause_specs("If an opponent would create a Clue, they create a Clue instead.") is None
    assert replacement_clause_specs(TWICE[:-1] + " and each enters with a +1/+1 counter on it") is None


def test_twice_doubles_only_your_tokens():
    eng = _engine()
    _permanent(eng, "Mondrak", TWICE)
    _make(eng, "p1", "Treasure", 2)
    _make(eng, "p2", "Treasure", 2)
    assert _names(eng, "p1") == ["Treasure"] * 4
    assert _names(eng, "p2") == ["Treasure"] * 2


def test_bilbo_adds_treasure_to_food_only():
    eng = _engine()
    _permanent(eng, "Bilbo", BILBO)
    _make(eng, "p1", "Food")
    _make(eng, "p1", "Clue")
    _make(eng, "p2", "Food")
    assert _names(eng, "p1") == ["Clue", "Food", "Treasure"]
    assert _names(eng, "p2") == ["Food"]


@pytest.mark.parametrize("pick", ["0", "1"])
def test_bilbo_with_doubler_asks_for_the_order(pick):
    # RULE 616.1: the affected player orders a doubler and an added token; the extra Treasure is made per creation,
    # (the extra token is a side-effect creation, like Peregrin Took's, so it is a creation event the doubler sees)
    eng = _engine()
    _permanent(eng, "Bilbo", BILBO)
    _permanent(eng, "Mondrak", TWICE)
    _make(eng, "p1", "Food")
    assert eng.state.pending_choice["kind"] == "replacement_order"
    eng.resolve_pending_choice(pick)
    names = _names(eng, "p1")
    assert names.count("Food") == 2 and names.count("Treasure") >= 1


def test_quina_adds_one_frog_per_creation():
    eng = _engine()
    _permanent(eng, "Quina", QUINA)
    _make(eng, "p1", "Treasure", 3)
    assert _names(eng, "p1") == ["Frog"] + ["Treasure"] * 3
    frog = next(o for o in eng.state.battlefield if o.name == "Frog")
    assert (frog.card.power, frog.card.toughness) == (1, 1)


def test_draconic_visitor_turns_artifact_tokens_into_dragons():
    eng = _engine()
    _permanent(eng, "Visitor", VISITOR)
    _make(eng, "p1", "Treasure", 2)
    _make(eng, "p2", "Treasure")
    assert _names(eng, "p1") == ["Dragon", "Dragon"]
    assert _names(eng, "p2") == ["Treasure"]


def test_bloodspatter_swaps_opponent_clues_for_blood():
    eng = _engine()
    _permanent(eng, "Vampire", VAMPIRE)
    _make(eng, "p2", "Clue", 2)
    _make(eng, "p2", "Treasure")
    _make(eng, "p1", "Clue")
    assert _names(eng, "p2") == ["Blood", "Blood", "Treasure"]
    assert _names(eng, "p1") == ["Clue"]
    blood = next(o for o in eng.state.battlefield if o.name == "Blood")
    assert "Artifact" in blood.card.type_line
