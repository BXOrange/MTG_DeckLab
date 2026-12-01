"""PAR-299: combat "as though" permissions (RULE 509.1b with 702.14b landwalk and 702.28b shadow).

Rulings checked (understand-card `rulings`): Aetherflame Wall (2006-09-25): it blocks creatures with and without shadow,
and gaining shadow means it can block no creature without shadow. Heartwood Dryad, Deadfall: none."""

from __future__ import annotations

import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle


def _card(name, text, type_line="Creature — Wall", keywords=None, mv=2):
    return Card(id=name, name=name, type_line=type_line, oracle_text=text, is_creature="Creature" in type_line,
                is_land="Land" in type_line, power=1 if "Creature" in type_line else None,
                toughness=1 if "Creature" in type_line else None,
                converted_mana_cost=mv, keywords=keywords or [])


def _engine():
    eng = GameEngine.new_game([("p1", "A", []), ("p2", "B", [])], starting_life=20, starting_hand=0)
    eng.begin_turn()
    return eng


def _put(eng, card, controller):
    obj = GameObject(card, owner_id=controller, controller_id=controller, zone=Zone.BATTLEFIELD)
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    obj.summoning_sick = False
    return obj


@pytest.mark.parametrize("name, text", [
    ("Deadfall", "Creatures with forestwalk can be blocked as though they didn't have forestwalk."),
    ("Staff", "Creatures with landwalk abilities can be blocked as though they didn't have those abilities."),
    ("Aetherflame Wall", "~ can block creatures with shadow as though they didn't have shadow."),
    ("Heartwood Dryad", "~ can block creatures with shadow as though it had shadow."),
])
def test_clause_is_modeled(name, text):
    assert parse_oracle(_card(name, text.replace("~", name), "Enchantment" if name in ("Deadfall", "Staff") else "Creature — Wall")).modeled


def test_unknown_landwalk_variant_stays_unclaimed():
    assert not parse_oracle(_card("X", "Creatures with forestwalk can be blocked as though they didn't have islandwalk.", "Enchantment")).modeled


def _landwalk_board(text):
    eng = _engine()
    eng.state.current_step = "declare_blockers"
    attacker = _put(eng, _card("Walker", "Forestwalk", keywords=["Forestwalk"]), "p1")
    attacker.attacking = True
    attacker.combat_defender = {"kind": "player", "id": "p2"}
    _put(eng, _card("Forest", "", "Basic Land — Forest"), "p2")
    blocker = _put(eng, _card("Bear", ""), "p2")
    if text:
        _put(eng, _card("Source", text, "Enchantment"), "p2")
    return eng, attacker, blocker


def test_landwalk_makes_the_attacker_unblockable_without_the_permission():
    eng, attacker, blocker = _landwalk_board(None)
    _, other_attacker, _ = _landwalk_board(None)
    assert not eng.can_block(eng.state.player_by_id("p2"), blocker, attacker)


def test_the_permission_lets_the_landwalker_be_blocked():
    eng, attacker, blocker = _landwalk_board("Creatures with forestwalk can be blocked as though they didn't have forestwalk.")
    eng.recompute_continuous_effects()
    assert eng.can_block(eng.state.player_by_id("p2"), blocker, attacker)


def test_a_permission_for_another_landwalk_does_not_apply():
    eng, attacker, blocker = _landwalk_board("Creatures with islandwalk can be blocked as though they didn't have islandwalk.")
    eng.recompute_continuous_effects()
    assert not eng.can_block(eng.state.player_by_id("p2"), blocker, attacker)


def test_the_permission_ends_when_its_source_leaves():
    eng, attacker, blocker = _landwalk_board("Creatures with landwalk abilities can be blocked as though they didn't have those abilities.")
    eng.recompute_continuous_effects()
    assert eng.can_block(eng.state.player_by_id("p2"), blocker, attacker)
    source = next(o for o in eng.state.battlefield if o.name == "Source")
    eng.rules.destroy(source) if hasattr(eng.rules, "destroy") else eng.state.battlefield.remove(source)
    eng.recompute_continuous_effects()
    assert not eng.can_block(eng.state.player_by_id("p2"), blocker, attacker)


def test_shadow_blocker_permission():
    eng = _engine()
    shadow = _put(eng, _card("Shade", "Shadow", keywords=["Shadow"]), "p1")
    plain = _put(eng, _card("Plain", "Vanilla"), "p2")
    wall = _put(eng, _card("Aetherflame Wall", "Aetherflame Wall can block creatures with shadow as though they didn't have shadow."), "p2")
    eng.recompute_continuous_effects()
    assert not combat.can_block(shadow, plain)
    assert combat.can_block(shadow, wall)
    normal = _put(eng, _card("Normal", "Vanilla"), "p1")
    assert combat.can_block(normal, wall)          # it still blocks creatures without shadow
