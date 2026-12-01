"""PAR-296: "<effect> unless <player> has ~ deal N damage to them" (RULE 608.2d / 118.12 punisher).

Real card text through parse -> bind -> cast -> resolve. The named player chooses on resolution: taking the damage
skips the main effect (even when the damage is then prevented), declining lets it happen.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.effects.core import ReplacementRegistry
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.mana.mana_cost import ManaCost
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH
from mtg_analyzer.services.game_session import GameRefusal, GameSession, MULTIPLAYER

#: Cards of the family and their expected verdict (Combustion Man / Craig Boone / Pia's / Barbarian Bully need a
#: dynamic amount, a separate target or "a player" and stay open).
SHAPED = ["Dwarven Driller", "Lava Blister", "Molten Influence", "Dwarven Scorcher", "Blazing Salvo", "Skullscorch"]


def _card(name: str):
    if not DEFAULT_DB_PATH.exists():
        pytest.skip("card cache not present in this environment")
    card = CardDatabase(DEFAULT_DB_PATH).get_card(name)
    if card is None:
        pytest.skip(f"{name!r} not present in the local card cache")
    return card


def _filler() -> Card:
    return Card(id="f", name="f", type_line="Instant", mana_cost_string="{0}",
                converted_mana_cost=ManaCost.parse("{0}").converted_mana_cost, is_instant=True)


def _bear(name="Bear") -> Card:
    return Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=2, toughness=2)


def _engine():
    eng = GameEngine.new_game(
        [("p1", "Alice", [_filler()] * 5), ("p2", "Bob", [_filler()] * 5)], starting_hand=0)
    eng.state.current_step = "main1"
    return eng, eng.state.player_by_id("p1"), eng.state.player_by_id("p2")


def _put(eng, card, owner) -> GameObject:
    obj = GameObject(card, owner_id=owner, zone=Zone.BATTLEFIELD)
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _cast(eng, player, name, targets, mana):
    obj = GameObject(_card(name), owner_id=player.id, zone=Zone.HAND)
    bind_from_catalogue(obj)
    player.hand.append(obj)
    player.mana_pool.add_many(mana)
    eng.cast_spell(player, obj, targets=targets)
    eng.rules.resolve_top_of_stack()
    return obj


@pytest.mark.parametrize("name", SHAPED)
def test_family_is_modeled(name):
    assert parse_oracle(_card(name)).modeled


def test_victim_takes_damage_so_the_main_effect_is_skipped():
    eng, p1, p2 = _engine()
    bear = _put(eng, _bear(), "p2")
    _cast(eng, p1, "Blazing Salvo", [bear], {"R": 1})
    choice = eng.state.pending_choice
    assert choice["kind"] == "composite_optional" and choice["player_id"] == "p2"  # the target's controller chooses
    life = p2.life
    eng.rules.resolve_choice("yes")
    eng.rules.check_state_based_actions()
    assert p2.life == life - 5 and bear in eng.state.battlefield and bear.damage_marked == 0


def test_victim_declines_so_the_main_effect_happens():
    eng, p1, p2 = _engine()
    bear = _put(eng, _bear(), "p2")
    _cast(eng, p1, "Blazing Salvo", [bear], {"R": 1})
    life = p2.life
    eng.rules.resolve_choice("decline")
    eng.rules.check_state_based_actions()
    assert p2.life == life and bear not in eng.state.battlefield


def test_prevented_damage_still_counts_as_chosen_and_skips_the_main_effect():
    eng, p1, p2 = _engine()
    bear = _put(eng, _bear(), "p2")
    host = _put(eng, _bear("Fog Host"), "p1")
    shield = ReplacementRegistry.create("prevent_damage", {"to": "any_player"})  # RULE 615: all damage to players
    shield.source = host
    host.replacement_effects.append(shield)
    _cast(eng, p1, "Blazing Salvo", [bear], {"R": 1})
    life = p2.life
    eng.rules.resolve_choice("yes")
    eng.rules.check_state_based_actions()
    assert p2.life == life and bear in eng.state.battlefield


def test_player_target_chooser_is_that_player_skullscorch():
    eng, p1, p2 = _engine()
    for i in range(3):
        p2.hand.append(GameObject(_bear(f"H{i}"), owner_id="p2", zone=Zone.HAND))
    _cast(eng, p1, "Skullscorch", [p2], {"R": 2})
    assert eng.state.pending_choice["player_id"] == "p2"
    eng.rules.resolve_choice("decline")
    assert len(p2.hand) == 1  # discarded 2 at random


def test_counter_spell_chooser_is_the_spells_controller_molten_influence():
    eng, p1, p2 = _engine()
    land = _put(eng, Card(id="l", name="Plains2", type_line="Land", is_land=True), "p2")
    blister = GameObject(_card("Lava Blister"), owner_id="p1", zone=Zone.HAND)
    bind_from_catalogue(blister)
    p1.hand.append(blister)
    p1.mana_pool.add_many({"R": 2})
    eng.cast_spell(p1, blister, targets=[land])
    item = eng.state.stack[-1]
    mi = GameObject(_card("Molten Influence"), owner_id="p2", zone=Zone.HAND)
    bind_from_catalogue(mi)
    p2.hand.append(mi)
    p2.mana_pool.add_many({"R": 2})
    eng.cast_spell(p2, mi, targets=[item])
    eng.rules.resolve_top_of_stack()
    assert eng.state.pending_choice["player_id"] == "p1"  # the countered spell's controller
    eng.rules.resolve_choice("yes")  # takes 4 damage: Molten Influence does not counter
    assert p1.life == 40 - 4 and item in eng.state.stack
    eng.rules.resolve_top_of_stack()  # Lava Blister now resolves and asks the land's controller in turn
    assert eng.state.pending_choice["player_id"] == "p2"


def test_driller_activated_ability_destroys_unless_damage():
    eng, p1, p2 = _engine()
    driller = _put(eng, _card("Dwarven Driller"), "p1")
    driller.summoning_sick = False
    land = _put(eng, Card(id="l", name="Wasteland X", type_line="Land", is_land=True), "p2")
    eng.activate_ability(p1, driller, 0, targets=[land])
    eng.rules.resolve_top_of_stack()
    assert eng.state.pending_choice["player_id"] == "p2"
    eng.rules.resolve_choice("decline")
    assert land not in eng.state.battlefield


def test_choice_survives_session_undo_and_only_the_victim_may_answer():
    eng, p1, p2 = _engine()
    bear = _put(eng, _bear(), "p2")
    session = GameSession(eng, mode=MULTIPLAYER)
    _cast(eng, p1, "Blazing Salvo", [bear], {"R": 1})
    assert eng.state.pending_choice["player_id"] == "p2"
    with pytest.raises(GameRefusal):
        session.apply_action({"type": "choose", "option_id": "yes"}, "p1")  # the caster cannot answer for them
    session.apply_action({"type": "choose", "option_id": "yes"}, "p2")
    assert session.engine.state.player_by_id("p2").life == p2.life
    session.rewind(1)
    state = session.engine.state
    assert state.pending_choice is not None and state.pending_choice["player_id"] == "p2"
    session.apply_action({"type": "choose", "option_id": "decline"}, "p2")
    assert not any(o.name == "Bear" for o in session.engine.state.battlefield)


def test_bots_see_the_choice_only_through_legal_actions_of_the_victim():
    eng, p1, p2 = _engine()
    bear = _put(eng, _bear(), "p2")
    session = GameSession(eng, mode=MULTIPLAYER)
    _cast(eng, p1, "Blazing Salvo", [bear], {"R": 1})
    assert {a["option_id"] if a["type"] == "choose" else a["type"] for a in session.legal_actions("p2")} == {"yes", "decline"}
    assert session.legal_actions("p1") == []


def test_parser_shape():
    from mtg_analyzer.parser.oracle.segmenter import parse_effect_body

    (spec,) = parse_effect_body("~ deals 3 damage to target creature unless that creature's controller has ~ deal 5 damage to them")
    assert spec.type == "optional" and spec.params["unless"] and spec.params["acting"] == "chooser"
    assert spec.params["player"] == {"of": "target", "as": "controller"}
    assert spec.params["effects"][0]["params"] == {"amount": 5, "selector": "acting_player"}
    assert spec.params["else_effects"][0]["type"] == "damage"
    # A main effect with no target for the named player to own stays unclaimed (fail closed).
    assert parse_effect_body("draw a card unless its controller has ~ deal 2 damage to them") is None


# --- the dynamic amount: "... unless its controller has ~ deal damage to them equal to its power" (Combustion Man) --------


def _combustion_man_attack():
    eng, p1, p2 = _engine()
    man = _put(eng, _card("Combustion Man"), "p1")
    man.summoning_sick = False
    victim = _put(eng, Card(id="rock", name="Rock", type_line="Artifact"), "p2")
    eng.state.current_step = "declare_attackers"
    eng.declare_attackers(p1, [{"attacker": man, "defender": p2}])
    eng.rules.put_triggers_on_stack()
    eng.rules.resolve_choice(str(victim.instance_id))
    eng.rules.resolve_top_of_stack()
    return eng, man, victim, p2


def test_combustion_man_victim_takes_damage_equal_to_the_attackers_power_and_keeps_the_permanent():
    assert parse_oracle(_card("Combustion Man")).modeled
    eng, man, victim, p2 = _combustion_man_attack()
    assert eng.state.pending_choice["player_id"] == "p2"  # the permanent's controller chooses
    life = p2.life
    eng.rules.resolve_choice("yes")
    assert p2.life == life - man.power and victim in eng.state.battlefield


def test_combustion_man_victim_declines_and_loses_the_permanent():
    eng, man, victim, p2 = _combustion_man_attack()
    life = p2.life
    eng.rules.resolve_choice("decline")
    assert p2.life == life and victim not in eng.state.battlefield
