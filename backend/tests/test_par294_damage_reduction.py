"""PAR-294: damage multipliers/reductions over an open recipient (RULE 614.1, 616.1, 120.8).

"If a source would deal damage to you / ~ / enchanted player, it deals double that damage ... instead" (Goldnight
Castigator, Curse of Bloodletting), "... half that damage, rounded down" (Ghosts of the Innocent), "... that much
damage minus 1" (Lashknife Barrier, Benevolent Unicorn) and "... 4 or more damage ..., that source deals 3 damage
instead" (Divine Presence, Forethought Amulet), plus Inquisitor's Flail's equipped-creature pair. Real damage through
the `RulesEngine` with in-scope and out-of-scope recipients.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.effects.core import ReplacementRegistry
from mtg_analyzer.game.rules_engine import RulesEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.game.game_state import GameState
from mtg_analyzer.models.game.player import Player
from mtg_analyzer.parser.oracle.catalogue.replacements import replacement_clause_specs

LIFE = 20
TOUGH = 30  # large enough that no test damage kills a creature


def _board(text, host_type="Creature — Bear"):
    specs = replacement_clause_specs(text)
    assert specs is not None and len(specs) == 1, text
    p1, p2 = Player(id="p1", name="A", life=LIFE), Player(id="p2", name="B", life=LIFE)
    state = GameState(players=[p1, p2])
    is_creature = "Creature" in host_type
    host = GameObject(Card(id="host", name="Host", type_line=host_type, is_creature=is_creature,
                           power=1 if is_creature else None, toughness=TOUGH if is_creature else None),
                      owner_id="p1", zone=Zone.BATTLEFIELD)
    state.add_to_battlefield(host)
    effect = ReplacementRegistry.create(specs[0].type, specs[0].params)
    effect.source = host
    host.replacement_effects.append(effect)
    return state, p1, p2, host, RulesEngine(state)


def _creature(state, name, controller):
    obj = GameObject(Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=2, toughness=TOUGH),
                     owner_id=controller, zone=Zone.BATTLEFIELD)
    state.add_to_battlefield(obj)
    return obj


def _spell_source(state, controller):
    obj = GameObject(Card(id="bolt", name="Bolt", type_line="Instant", is_instant=True), owner_id=controller,
                     zone=Zone.BATTLEFIELD)
    state.add_to_battlefield(obj)
    return obj


def test_double_to_you_only():
    state, p1, p2, host, engine = _board("if a source would deal damage to you, it deals double that damage to you instead")
    src = _creature(state, "Src", "p2")
    engine.deal_damage(p1, 3, source=src)
    assert p1.life == LIFE - 6
    engine.deal_damage(p2, 3, source=_creature(state, "Mine", "p1"))  # the other player is not "you"
    assert p2.life == LIFE - 3
    engine.deal_damage(host, 3, source=src)  # a creature of yours is not "you"
    assert host.damage_marked == 3


def test_double_to_self_only():
    state, p1, p2, host, engine = _board("if a source would deal damage to ~, it deals double that damage to ~ instead")
    other = _creature(state, "Other", "p1")
    engine.deal_damage(host, 2, source=_creature(state, "Src", "p2"))
    assert host.damage_marked == 4
    engine.deal_damage(other, 2, source=_creature(state, "Src2", "p2"))
    assert other.damage_marked == 2
    engine.deal_damage(p1, 2, source=_creature(state, "Src3", "p2"))
    assert p1.life == LIFE - 2


def test_curse_doubles_damage_to_the_enchanted_player_only():
    state, p1, p2, host, engine = _board(
        "if a source would deal damage to enchanted player, it deals double that damage to that player instead",
        host_type="Enchantment — Aura Curse")
    host.attached_to = p2.id
    src = _creature(state, "Src", "p1")
    engine.deal_damage(p2, 3, source=src)
    assert p2.life == LIFE - 6
    engine.deal_damage(p1, 3, source=src)
    assert p1.life == LIFE - 3
    engine.deal_damage(_creature(state, "Theirs", "p2"), 3, source=src)  # their creature is not the enchanted player


def test_half_rounds_down():
    state, p1, p2, host, engine = _board(
        "if a source would deal damage to a permanent or player, it deals half that damage, rounded down, to that "
        "permanent or player instead")
    src = _creature(state, "Src", "p2")
    engine.deal_damage(p1, 5, source=src)
    assert p1.life == LIFE - 2
    engine.deal_damage(p1, 1, source=src)  # half of 1, rounded down, is no damage
    assert p1.life == LIFE - 2
    engine.deal_damage(host, 7, source=src)
    assert host.damage_marked == 3


def test_minus_one_to_your_creatures_only():
    state, p1, p2, host, engine = _board(
        "if a source would deal damage to a creature you control, it deals that much damage minus 1 to that creature instead")
    mine, theirs = _creature(state, "Mine", "p1"), _creature(state, "Theirs", "p2")
    src = _creature(state, "Src", "p2")
    engine.deal_damage(mine, 3, source=src)
    assert mine.damage_marked == 2
    engine.deal_damage(mine, 1, source=src)  # 1 - 1: no damage is dealt
    assert mine.damage_marked == 2
    engine.deal_damage(theirs, 3, source=src)
    assert theirs.damage_marked == 3
    engine.deal_damage(p1, 3, source=src)  # a player is not a creature you control
    assert p1.life == LIFE - 3


def test_cap_four_or_more_to_three():
    state, p1, p2, host, engine = _board(
        "if a source would deal 4 or more damage to a permanent or player, that source deals 3 damage to that "
        "permanent or player instead")
    src = _creature(state, "Src", "p2")
    engine.deal_damage(p1, 9, source=src)
    assert p1.life == LIFE - 3
    engine.deal_damage(p1, 4, source=src)
    assert p1.life == LIFE - 6
    engine.deal_damage(p1, 3, source=src)  # under the threshold: untouched
    assert p1.life == LIFE - 9
    engine.deal_damage(p1, 2, source=src)
    assert p1.life == LIFE - 11


def test_spell_sources_only():
    state, p1, p2, host, engine = _board(
        "if a spell would deal damage to a permanent or player, it deals that much damage minus 1 to that permanent or player instead")
    engine.deal_damage(p1, 3, source=_spell_source(state, "p2"))
    assert p1.life == LIFE - 2
    engine.deal_damage(p1, 3, source=_creature(state, "Src", "p2"))  # a creature is not a spell
    assert p1.life == LIFE - 5


def test_instant_or_sorcery_cap_to_you():
    state, p1, p2, host, engine = _board(
        "if an instant or sorcery source would deal 3 or more damage to you, it deals 2 damage to you instead")
    engine.deal_damage(p1, 6, source=_spell_source(state, "p2"))
    assert p1.life == LIFE - 2
    engine.deal_damage(p1, 6, source=_creature(state, "Src", "p2"))
    assert p1.life == LIFE - 8
    engine.deal_damage(p2, 6, source=_spell_source(state, "p1"))  # not "you"
    assert p2.life == LIFE - 6


def test_equipped_creature_pair():
    state, p1, p2, host, engine = _board(
        "if equipped creature would deal combat damage, it deals double that damage instead", host_type="Artifact — Equipment")
    wearer, other = _creature(state, "Wearer", "p1"), _creature(state, "Other", "p1")
    host.attached_to = wearer.instance_id
    engine.deal_damage(p2, 2, source=wearer, combat=True)
    assert p2.life == LIFE - 4
    engine.deal_damage(p2, 2, source=other, combat=True)
    assert p2.life == LIFE - 6
    engine.deal_damage(p2, 2, source=wearer, combat=False)
    assert p2.life == LIFE - 8
    state2, q1, q2, host2, engine2 = _board(
        "if another creature would deal combat damage to equipped creature, it deals double that damage to equipped "
        "creature instead", host_type="Artifact — Equipment")
    w2, o2 = _creature(state2, "W2", "p1"), _creature(state2, "O2", "p2")
    host2.attached_to = w2.instance_id
    engine2.deal_damage(w2, 2, source=o2, combat=True)
    assert w2.damage_marked == 4
    engine2.deal_damage(o2, 2, source=w2, combat=True)  # damage to a creature that is not equipped
    assert o2.damage_marked == 2


@pytest.mark.parametrize("text", [
    "if a source would deal damage to you, it deals double that damage to that creature instead",
    "if a source an opponent controls would deal damage to you, it deals double that damage to you instead",
    "if a source would deal 4 or more damage to you, it deals double that damage instead",
    "if a source would deal damage to you, it deals half that damage, rounded up, to you instead",
    "if a source would deal damage to a gizmo, it deals that much damage minus 1 to that gizmo instead",
])
def test_adversarial_shapes_stay_unclaimed(text):
    assert replacement_clause_specs(text) is None, text
