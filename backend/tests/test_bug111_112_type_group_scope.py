"""BUG-111 / BUG-112: "creatures target player controls ... gain all creature types" reaches the creatures, not the spell
(RULE 205.3m, 611.2c), and "caves" singularizes to the land type Cave, not the nonexistent "caf" (RULE 205.3i)."""
from __future__ import annotations

import pytest

from mtg_analyzer.game.continuous import has_subtype
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, cast, filler, game

ME, OPP = "p1", "p2"


def _bear(eng, name, player):
    return filler(eng, name, "Creature — Bear", player=player, power=2, toughness=2)


def _cast_at(eng, name, player):
    spell = card(eng, name, zone=Zone.HAND)
    cast(eng, spell, targets=[eng.state.player_by_id(player)])
    return spell


def test_shields_of_velis_vel_gives_the_targeted_players_creatures_every_creature_type():
    eng = game()
    theirs, mine = _bear(eng, "Theirs", OPP), _bear(eng, "Mine", ME)
    _cast_at(eng, "Shields of Velis Vel", OPP)
    eng.recompute_continuous_effects()
    assert (theirs.power, theirs.toughness) == (2, 3)
    assert has_subtype(theirs, "Elf") and has_subtype(theirs, "Goblin")
    assert not has_subtype(mine, "Elf") and (mine.power, mine.toughness) == (2, 2)


def test_shields_of_velis_vel_leaves_a_creature_that_enters_afterwards_alone():
    eng = game()
    _bear(eng, "Theirs", OPP)
    _cast_at(eng, "Shields of Velis Vel", OPP)
    late = _bear(eng, "Late", OPP)
    eng.recompute_continuous_effects()
    assert not has_subtype(late, "Elf")  # RULE 611.2c


def test_ego_erasure_strips_the_targeted_players_creature_types_not_yours():
    eng = game()
    theirs, mine = _bear(eng, "Theirs", OPP), _bear(eng, "Mine", ME)
    _cast_at(eng, "Ego Erasure", OPP)
    eng.recompute_continuous_effects()
    assert (theirs.power, theirs.toughness) == (0, 2)
    assert not has_subtype(theirs, "Bear") and has_subtype(mine, "Bear")


@pytest.mark.parametrize("plural, singular", [
    ("elves", "elf"), ("wolves", "wolf"), ("dwarves", "dwarf"), ("werewolves", "werewolf"),
    ("caves", "cave"), ("goblins", "goblin"), ("zombies", "zombie"),
])
def test_singularize_reads_ves_plurals_through_the_subtype_vocabulary(plural, singular):
    from mtg_analyzer.parser.oracle.catalogue.cost_text import singularize as cost_singularize
    from mtg_analyzer.parser.oracle.catalogue.static_rows.object_scope import singularize
    assert singularize(plural) == singular and cost_singularize(plural) == singular


def test_caves_you_control_is_a_land_group_not_a_creature_group():
    from mtg_analyzer.parser.oracle.catalogue.static_rows.object_scope import _list_part_alternative
    from mtg_analyzer.parser.oracle.subtype_forms import singular_subtype
    assert _list_part_alternative("caves") == {"card_type": "land", "subtype": "Cave"}
    assert singular_subtype("caves") == "cave"
