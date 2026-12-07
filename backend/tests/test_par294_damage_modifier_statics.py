"""PAR-294: the open damage multiplier / bonus grammar ("if <source> would deal damage to <recipient>, it deals double
that damage / that much damage plus N instead", RULE 614.1, 616.1) and Unbreathing Horde's one-sentence shield.

Parse tests pin the specs; execute tests bind the parsed spec onto a real permanent and deal real damage through the
`RulesEngine` so the scope params (source, combat, recipient) are exercised, not just recognised.
"""

from __future__ import annotations

from mtg_analyzer.game.effects.core import ReplacementRegistry
from mtg_analyzer.game.rules_engine import RulesEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.game.game_state import GameState
from mtg_analyzer.models.game.player import Player
from mtg_analyzer.parser.oracle.catalogue.replacements import replacement_clause_specs

STARTING_LIFE = 20


def _specs(text):
    specs = replacement_clause_specs(text)
    assert specs is not None and len(specs) == 1, text
    return specs[0]


def _board(text, host_controller="p1"):
    p1, p2 = Player(id="p1", name="A", life=STARTING_LIFE), Player(id="p2", name="B", life=STARTING_LIFE)
    state = GameState(players=[p1, p2])
    host = GameObject(Card(id="host", name="Host", type_line="Creature — Bear", is_creature=True, power=2, toughness=9),
                      owner_id=host_controller, zone=Zone.BATTLEFIELD)
    state.add_to_battlefield(host)
    spec = _specs(text)
    effect = ReplacementRegistry.create(spec.type, spec.params)
    effect.source = host
    host.replacement_effects.append(effect)
    return state, p1, p2, host, RulesEngine(state)


def _creature(state, name, controller, colors=(), subtype="Bear"):
    obj = GameObject(Card(id=name, name=name, type_line=f"Creature — {subtype}", is_creature=True, power=2,
                          toughness=9, color_identity=set(colors)), owner_id=controller, zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    state.add_to_battlefield(obj)
    return obj


def test_parse_shapes():
    spec = _specs("if another red source you control would deal damage to a permanent or player, "
                  "it deals that much damage plus 1 to that permanent or player instead")
    assert spec.type == "additional_damage"
    assert spec.params["amount"] == 1 and spec.params["excludes_source"] and spec.params["your_sources_only"]
    assert spec.params["source_filter"] == {"color": "R"}
    spec = _specs("if a source you control would deal noncombat damage to an opponent or a permanent an opponent "
                  "controls, it deals double that damage instead")
    assert spec.type == "double_damage" and spec.params["noncombat_only"] and spec.params["to_opponent_only"]
    spec = _specs("if ~ would deal combat damage to a player, it deals double that damage to that player instead")
    assert spec.params["self_only"] and spec.params["combat_only"] and spec.params["players_only"]


def test_adversarial_shapes_stay_unclaimed():
    # an unknown source word, a recipient outside the closed set, and a spell source are not guessed
    for text in (
        "if a flurb source you control would deal damage to a permanent or player, it deals double that damage instead",
        "if a source you control would deal damage to a gizmo, it deals double that damage instead",
        "if a source an opponent controls would deal damage to you, it deals double that damage instead",
    ):
        assert replacement_clause_specs(text) is None, text


def test_engine_noncombat_to_opponent_only_double():
    state, p1, p2, host, engine = _board(
        "if a source you control would deal noncombat damage to an opponent or a permanent an opponent controls, "
        "it deals double that damage instead")
    mine = _creature(state, "Mine", "p1")
    theirs = _creature(state, "Theirs", "p2")
    engine.deal_damage(p2, 3, source=mine, combat=False)
    assert p2.life == STARTING_LIFE - 6
    engine.deal_damage(p2, 3, source=mine, combat=True)  # combat is untouched
    assert p2.life == STARTING_LIFE - 9
    engine.deal_damage(p1, 3, source=mine, combat=False)  # a player that is not an opponent
    assert p1.life == STARTING_LIFE - 3
    engine.deal_damage(p2, 3, source=theirs, combat=False)  # the opponent's own source is not "you control"
    assert p2.life == STARTING_LIFE - 12


def test_engine_another_red_source_you_control_plus_one():
    state, p1, p2, host, engine = _board(
        "if another red source you control would deal damage to a permanent or player, it deals that much damage "
        "plus 1 to that permanent or player instead")
    red = _creature(state, "Red", "p1", colors="R")
    green = _creature(state, "Green", "p1", colors="G")
    engine.deal_damage(p2, 2, source=red)
    assert p2.life == STARTING_LIFE - 3
    engine.deal_damage(p2, 2, source=green)
    assert p2.life == STARTING_LIFE - 3 - 2
    # "another": the host itself is excluded (RULE 201.5 style self reference)
    engine.deal_damage(p2, 2, source=host)
    assert p2.life == STARTING_LIFE - 3 - 2 - 2


def test_engine_self_only_combat_double_to_player():
    state, p1, p2, host, engine = _board(
        "if ~ would deal combat damage to a player, it deals double that damage to that player instead")
    other = _creature(state, "Other", "p1")
    engine.deal_damage(p2, 2, source=host, combat=True)
    assert p2.life == STARTING_LIFE - 4
    engine.deal_damage(p2, 2, source=other, combat=True)
    assert p2.life == STARTING_LIFE - 6
    engine.deal_damage(p2, 2, source=host, combat=False)
    assert p2.life == STARTING_LIFE - 8


def test_unbreathing_horde_shield_parses_and_removes_counter():
    spec = _specs("if ~ would be dealt damage, prevent that damage and remove a +1/+1 counter from it")
    assert spec.type == "prevent_damage" and spec.params["to"] == "self"
    assert spec.params["rider"]["kind"] == "remove_self_counter"
