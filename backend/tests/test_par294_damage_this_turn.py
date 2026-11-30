"""PAR-294: turn-long damage replacements and the open standing forms (RULE 614.1a, 616.1, 611.2b).

Equal Treatment ("1 or more ... deals 2 instead"), Goblin Goliath (double to an opponent), Blind Fury (double combat
damage to creatures), Fire Servant (red spell dealer), Plated Pegasus ("prevent 1 damage that spell would deal") and
Absorbing Man and Titania ("double all damage that creature sources you control would deal"). Real damage through the
rules engine, with in-scope and out-of-scope sources/recipients.
"""
from mtg_analyzer.game import durations
from mtg_analyzer.game.binding.core import build_effects
from mtg_analyzer.game.effects.core import GameContext, ReplacementRegistry
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from mtg_analyzer.parser.oracle.catalogue.damage_modifier_statics import damage_modifier_specs

TOUGH = 30  # no test damage kills a creature
LIFE = 40  # `GameEngine.new_game` starting life (Commander)

EQUAL = "if any source would deal 1 or more damage to a permanent or player this turn, it deals 2 damage to that permanent or player instead"
GOLIATH = "if a source you control would deal damage to an opponent this turn, it deals double that damage to that player instead"
FURY = "if a creature would deal combat damage to a creature this turn, it deals double that damage to that creature instead"


def _engine():
    eng = GameEngine.new_game([("p1", "P1", []), ("p2", "P2", [])], starting_hand=0)
    eng.state.current_step = "main1"
    return eng


def _creature(eng, name, pid, colors=None):
    obj = GameObject(Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=2, toughness=TOUGH,
                          color_identity=set(colors or [])), owner_id=pid, zone=Zone.BATTLEFIELD)
    obj.controller_id = pid
    eng.state.add_to_battlefield(obj)
    return obj


def _cast(eng, clause, pid="p1"):
    spell = GameObject(Card(id="spell", name="Spell", type_line="Sorcery"), owner_id=pid, zone=Zone.STACK)
    spell.controller_id = pid
    for effect in build_effects(match_clause(clause), source=spell):
        effect.apply(GameContext(eng.state, eng.rules))


def _p(eng, pid):
    return eng.state.player_by_id(pid)


def test_parse_shapes():
    assert match_clause(EQUAL)[0].params["params"] == {"at_least": 1, "cap_to": 2}
    assert match_clause(GOLIATH)[0].params["replacement"] == "double_damage"
    # a standing line never carries "this turn", and a "this turn" line is never a static
    assert damage_modifier_specs(EQUAL) is None
    assert damage_modifier_specs(EQUAL.replace(" this turn", ""), this_turn=True) is None


def test_equal_treatment_sets_any_damage_to_two_this_turn():
    eng = _engine()
    src, bear = _creature(eng, "Src", "p1"), _creature(eng, "Bear", "p2")
    _cast(eng, EQUAL)
    eng.rules.deal_damage(_p(eng, "p2"), 1, source=src)
    assert _p(eng, "p2").life == LIFE - 2
    eng.rules.deal_damage(bear, 7, source=src)  # "1 or more" becomes exactly 2, up or down
    assert bear.damage_marked == 2
    durations.sweep(eng.state, "cleanup")
    eng.rules.deal_damage(_p(eng, "p2"), 1, source=src)
    assert _p(eng, "p2").life == LIFE - 3


def test_goblin_goliath_doubles_only_your_sources_to_an_opponent():
    eng = _engine()
    mine, theirs = _creature(eng, "Mine", "p1"), _creature(eng, "Theirs", "p2")
    _cast(eng, GOLIATH)
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=mine)
    assert _p(eng, "p2").life == LIFE - 6
    eng.rules.deal_damage(_p(eng, "p1"), 3, source=theirs)  # their source, and to you: untouched
    assert _p(eng, "p1").life == LIFE - 3
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=theirs)  # not your source
    assert _p(eng, "p2").life == LIFE - 9
    eng.rules.deal_damage(theirs, 3, source=mine)  # a creature, not an opponent player
    assert theirs.damage_marked == 3


def test_blind_fury_doubles_combat_damage_to_creatures_only():
    eng = _engine()
    a, b = _creature(eng, "A", "p1"), _creature(eng, "B", "p2")
    _cast(eng, FURY)
    eng.rules.deal_damage(b, 2, source=a, combat=True)
    assert b.damage_marked == 4
    eng.rules.deal_damage(a, 2, source=b)  # noncombat
    assert a.damage_marked == 2
    eng.rules.deal_damage(_p(eng, "p2"), 2, source=a, combat=True)  # to a player
    assert _p(eng, "p2").life == LIFE - 2


def _host(eng, text, pid="p1"):
    specs = damage_modifier_specs(text) or []
    assert len(specs) == 1, text
    host = _creature(eng, "Host", pid)
    effect = ReplacementRegistry.create(specs[0].type, specs[0].params)
    effect.source = host
    host.replacement_effects.append(effect)
    return host


def _spell_source(eng, pid, colors):
    obj = GameObject(Card(id="bolt", name="Bolt", type_line="Instant", is_instant=True, color_identity=set(colors)), owner_id=pid,
                     zone=Zone.BATTLEFIELD)
    obj.controller_id = pid
    eng.state.add_to_battlefield(obj)
    return obj


def test_fire_servant_doubles_only_your_red_spells():
    eng = _engine()
    _host(eng, "if a red instant or sorcery spell you control would deal damage, it deals double that damage instead")
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_spell_source(eng, "p1", ["R"]))
    assert _p(eng, "p2").life == LIFE - 6
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_spell_source(eng, "p1", ["U"]))  # not red
    assert _p(eng, "p2").life == LIFE - 9
    eng.rules.deal_damage(_p(eng, "p1"), 3, source=_spell_source(eng, "p2", ["R"]))  # not yours
    assert _p(eng, "p1").life == LIFE - 3
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_creature(eng, "Red", "p1", ["R"]))  # a creature, not a spell
    assert _p(eng, "p2").life == LIFE - 12


def test_plated_pegasus_prevents_one_spell_damage():
    eng = _engine()
    _host(eng, "if a spell would deal damage to a permanent or player, prevent 1 damage that spell would deal to that permanent or player")
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_spell_source(eng, "p1", ["R"]))
    assert _p(eng, "p2").life == LIFE - 2
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_creature(eng, "Bear", "p1"))  # creature damage: untouched
    assert _p(eng, "p2").life == LIFE - 5
    # RULE 615.12: it is a prevention effect, so "damage can't be prevented" switches it off.
    eng.state.damage_prevention_disabled = True
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_spell_source(eng, "p1", ["R"]))
    assert _p(eng, "p2").life == LIFE - 8


def test_absorbing_man_doubles_your_creature_sources():
    eng = _engine()
    _host(eng, "double all damage that creature sources you control would deal")
    mine, theirs = _creature(eng, "Mine", "p1"), _creature(eng, "Theirs", "p2")
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=mine)
    assert _p(eng, "p2").life == LIFE - 6
    eng.rules.deal_damage(_p(eng, "p1"), 3, source=theirs)
    assert _p(eng, "p1").life == LIFE - 3
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_spell_source(eng, "p1", ["R"]))  # not a creature source
    assert _p(eng, "p2").life == LIFE - 9


def test_flame_of_keld_adds_two_to_your_red_sources_this_turn():
    eng = _engine()
    _cast(eng, "if a red source you control would deal damage to a permanent or player this turn, it deals that much damage plus 2 to that permanent or player instead")
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_creature(eng, "Red", "p1", ["R"]))
    assert _p(eng, "p2").life == LIFE - 5
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_creature(eng, "Blue", "p1", ["U"]))  # not red
    eng.rules.deal_damage(_p(eng, "p2"), 3, source=_creature(eng, "TheirRed", "p2", ["R"]))  # not yours
    assert _p(eng, "p2").life == LIFE - 11
