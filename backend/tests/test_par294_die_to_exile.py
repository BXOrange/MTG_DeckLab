"""PAR-294: turn-long "if a creature would die this turn, exile it instead" and the standing "... exile it instead.
When you do, <body>" (RULE 614.1a, 603.12).

Cards are bound through the parser onto a real engine; deaths come from real state-based actions.
"""
from mtg_analyzer.game import durations
from mtg_analyzer.game.binding.core import bind_from_catalogue, build_effects
from mtg_analyzer.game.effects.core import GameContext
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from mtg_analyzer.parser.oracle.catalogue.die_exile_statics import die_to_exile_then_specs

ANY = "if a creature would die this turn, exile it instead"
OPP = "if a creature an opponent controls would die this turn, exile it instead"
HEAD = ("if a creature an opponent controls would die, exile it instead. "
        "when you do, create a 2/2 green wolf creature token")


def _engine():
    eng = GameEngine.new_game([("p1", "P1", []), ("p2", "P2", [])], starting_hand=0)
    eng.state.current_step = "main1"
    return eng


def _creature(eng, name, pid, token=False):
    obj = GameObject(Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=2, toughness=2),
                     owner_id=pid, zone=Zone.BATTLEFIELD)
    obj.controller_id = pid
    obj.is_token = token
    eng.state.add_to_battlefield(obj)
    return obj


def _cast_rider(eng, clause):
    """Resolve the rider sentence as an effect of a spell p1 controls."""
    spell = GameObject(Card(id="spell", name="Spell", type_line="Sorcery"), owner_id="p1", zone=Zone.STACK)
    for effect in build_effects(match_clause(clause), source=spell):
        effect.apply(GameContext(eng.state, eng.rules))


def _kill(eng, creature):
    creature.damage_marked = 5
    eng.rules.check_state_based_actions()


def test_parse_shapes():
    assert match_clause(ANY)[0].params == {"subject": "any"}
    assert match_clause(OPP)[0].params == {"subject": "opponents_control"}
    spec = die_to_exile_then_specs(HEAD)[0]
    assert spec.type == "die_to_exile" and spec.params["subject"] == "opponents_control"
    assert spec.params["then_trigger"][0]["type"] == "create_token"
    # fail closed: a targeted or unclaimed body claims nothing
    assert die_to_exile_then_specs(HEAD.replace("create a 2/2 green wolf creature token", "destroy target creature")) is None


def test_any_scope_exiles_every_dying_creature_this_turn():
    eng = _engine()
    mine, theirs = _creature(eng, "Mine", "p1"), _creature(eng, "Theirs", "p2")
    _cast_rider(eng, ANY)
    mine.damage_marked = theirs.damage_marked = 5
    eng.rules.check_state_based_actions()
    assert mine.zone == Zone.EXILE and theirs.zone == Zone.EXILE


def test_opponent_scope_leaves_own_creature_dying_normally():
    eng = _engine()
    mine, theirs = _creature(eng, "Mine", "p1"), _creature(eng, "Theirs", "p2")
    _cast_rider(eng, OPP)
    mine.damage_marked = theirs.damage_marked = 5
    eng.rules.check_state_based_actions()
    assert theirs.zone == Zone.EXILE
    assert mine.zone == Zone.GRAVEYARD  # outside the scope: the replacement does not fire


def test_replacement_lapses_at_end_of_turn():
    eng = _engine()
    late = _creature(eng, "Late", "p2")
    _cast_rider(eng, ANY)
    durations.sweep(eng.state, "cleanup")
    _kill(eng, late)
    assert late.zone == Zone.GRAVEYARD


def _head(eng):
    card = Card(id="head", name="Head of the Hunt", type_line="Creature — Elf", is_creature=True, power=2, toughness=2,
                oracle_text="If a creature an opponent controls would die, exile it instead. When you do, create a 2/2 green Wolf creature token.")
    obj = GameObject(card, owner_id="p1", zone=Zone.BATTLEFIELD)
    obj.controller_id = "p1"
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def test_head_of_the_hunt_exiles_opponent_creature_and_makes_a_wolf():
    eng = _engine()
    _head(eng)
    theirs = _creature(eng, "Theirs", "p2")
    _kill(eng, theirs)
    assert theirs.zone == Zone.EXILE
    eng.resolve_until_stable()
    wolves = [o for o in eng.state.battlefield if o.card.name == "Wolf"]
    assert len(wolves) == 1 and wolves[0].controller_id == "p1"


def test_head_of_the_hunt_ignores_own_creatures():
    eng = _engine()
    _head(eng)
    mine = _creature(eng, "Mine", "p1")
    _kill(eng, mine)
    eng.resolve_until_stable()
    assert mine.zone == Zone.GRAVEYARD
    assert not [o for o in eng.state.battlefield if o.card.name == "Wolf"]


def test_nontoken_scope_does_not_fire_for_a_token():
    # Valentin: a token is never "that card", so the replacement (and its reflexive trigger) is outside its scope.
    eng = _engine()
    card = Card(id="val", name="Valentin", type_line="Creature — Elf", is_creature=True, power=1, toughness=1,
                oracle_text="If a nontoken creature an opponent controls would die, exile it instead. "
                            "When you do, create a 1/1 green Saproling creature token.")
    valentin = GameObject(card, owner_id="p1", zone=Zone.BATTLEFIELD)
    valentin.controller_id = "p1"
    bind_from_catalogue(valentin)
    eng.state.add_to_battlefield(valentin)
    token = _creature(eng, "Token", "p2", token=True)
    real = _creature(eng, "Real", "p2")
    _kill(eng, token)
    eng.resolve_until_stable()
    assert not [o for o in eng.state.battlefield if o.card.name == "Saproling"]
    _kill(eng, real)
    eng.resolve_until_stable()
    assert real.zone == Zone.EXILE
    assert [o for o in eng.state.battlefield if o.card.name == "Saproling"]
