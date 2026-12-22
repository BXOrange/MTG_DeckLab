"""MEC-198: landwalk removal (RULE 613.7 / 702.14) and landwalk of a derived land type (RULE 702.14, 305.6, 608.2h).

Rulings checked (understand-card `rulings`): Hammerheim / Magnigoth Treefolk / Excavator carry no special rulings beyond
CR 702.14: landwalk is evaluated when blockers are declared, against the defending player's lands."""

from __future__ import annotations

from mtg_analyzer.game import combat
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone


def _card(name, text="", type_line="Creature — Bear", keywords=None):
    creature = "Creature" in type_line
    return Card(id=name, name=name, type_line=type_line, oracle_text=text, is_creature=creature,
                is_land="Land" in type_line, power=2 if creature else None, toughness=2 if creature else None,
                converted_mana_cost=2, keywords=keywords or [])


def _board():
    eng = GameEngine.new_game([("p1", "A", []), ("p2", "B", [])], starting_life=20, starting_hand=0)
    eng.begin_turn()
    eng.state.current_step = "main1"
    return eng


def _put(eng, card, controller="p1"):
    obj = GameObject(card, owner_id=controller, controller_id=controller, zone=Zone.BATTLEFIELD)
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    obj.summoning_sick = False
    return obj


def _blockable(eng, attacker, blocker):
    attacker.attacking = True
    attacker.combat_defender = {"kind": "player", "id": "p2"}
    eng.recompute_continuous_effects()
    return eng.can_block(eng.state.player_by_id("p2"), blocker, attacker)


def _activate(eng, source, target=None):
    eng.activate_ability(eng.state.player_by_id("p1"), source, 0, targets=[target] if target else None)
    eng.resolve_until_stable()


def test_hammerheim_removes_printed_landwalk_until_end_of_turn():
    eng = _board()
    walker = _put(eng, _card("Walker", "Forestwalk", keywords=["Forestwalk"]))
    _put(eng, _card("Forest", type_line="Basic Land — Forest"), "p2")
    blocker = _put(eng, _card("Wall"), "p2")
    assert not _blockable(eng, walker, blocker)
    _activate(eng, _put(eng, _card("Hammerheim", type_line="Legendary Land")), walker)
    eng.recompute_continuous_effects()
    assert combat.landwalk_subtypes(walker) == frozenset()
    assert eng.can_block(eng.state.player_by_id("p2"), blocker, walker)


def test_hammerheim_removes_granted_landwalk_too():
    eng = _board()
    walker = _put(eng, _card("Plain"))
    walker.temp_keywords.add("islandwalk")
    _put(eng, _card("Island", type_line="Basic Land — Island"), "p2")
    blocker = _put(eng, _card("Wall"), "p2")
    assert not _blockable(eng, walker, blocker)
    _activate(eng, _put(eng, _card("Hammerheim", type_line="Legendary Land")), walker)
    assert combat.landwalk_subtypes(walker) == frozenset()


def test_magnigoth_has_landwalk_of_each_basic_type_among_its_controllers_lands():
    eng = _board()
    treefolk = _put(eng, _card("Magnigoth Treefolk"))
    _put(eng, _card("Island", type_line="Basic Land — Island"))
    _put(eng, _card("Swamp", type_line="Basic Land — Swamp"))
    eng.recompute_continuous_effects()
    own = [o for o in eng.state.battlefield if o.is_land and o.controller_id == "p1"]
    assert combat.landwalk_subtypes(treefolk, own) == {"island", "swamp"}
    # a land of a type the Treefolk's controller lacks does not matter; the defender's matching land blocks nothing
    _put(eng, _card("Mountain", type_line="Basic Land — Mountain"), "p2")
    blocker = _put(eng, _card("Wall"), "p2")
    treefolk.attacking = True
    treefolk.combat_defender = {"kind": "player", "id": "p2"}
    assert eng.can_block(eng.state.player_by_id("p2"), blocker, treefolk)
    _put(eng, _card("Island2", type_line="Basic Land — Island"), "p2")
    assert not eng.can_block(eng.state.player_by_id("p2"), blocker, treefolk)


def test_excavator_grants_landwalk_of_the_sacrificed_lands_types():
    eng = _board()
    excavator = _put(eng, _card("Excavator", type_line="Artifact"))
    _put(eng, _card("Swamp", type_line="Basic Land — Swamp"))
    target = _put(eng, _card("Ogre"))
    _put(eng, _card("Swamp2", type_line="Basic Land — Swamp"), "p2")
    blocker = _put(eng, _card("Wall"), "p2")
    assert _blockable(eng, target, blocker)
    _activate(eng, excavator, target)
    eng.recompute_continuous_effects()
    assert combat.landwalk_subtypes(target) == {"swamp"}
    assert not eng.can_block(eng.state.player_by_id("p2"), blocker, target)
    assert not [o for o in eng.state.battlefield if o.name == "Swamp"]  # the cost sacrificed it
