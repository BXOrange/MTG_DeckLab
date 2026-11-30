"""PAR-294: "damage that would reduce your life total to less than 1 reduces it to 1 instead" (RULE 614.1a).

Standing form (Ali from Cairo, Fortune Thief, Sustaining Spirit) and the resolving "until end of turn" form (Angel of
Grace). The floor changes the life lost, not the damage dealt, so lifelink and damage triggers see the full amount.
"""
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.life_replacement_statics import damage_life_floor_specs

LINE = "damage that would reduce your life total to less than 1 reduces it to 1 instead"


def _engine():
    eng = GameEngine.new_game([("p1", "P1", []), ("p2", "P2", [])], starting_hand=0)
    eng.state.current_step = "main1"
    return eng


def _host(eng, owner, oracle=f"{LINE[0].upper()}{LINE[1:]}."):
    card = Card(id="thief", name="Fortune Thief", type_line="Creature — Human", oracle_text=oracle, is_creature=True, power=0, toughness=1)
    obj = GameObject(card, owner_id=owner, zone=Zone.BATTLEFIELD)
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _source(eng, owner, lifelink=False):
    card = Card(id="src", name="Src", type_line="Creature — Bear", is_creature=True, power=5, toughness=5,
                keywords=["lifelink"] if lifelink else [])
    obj = GameObject(card, owner_id=owner, zone=Zone.BATTLEFIELD)
    eng.state.add_to_battlefield(obj)
    return obj


def test_parse_shapes():
    assert damage_life_floor_specs(LINE)[0].type == "damage_life_floor_static"
    assert damage_life_floor_specs(f"until end of turn, {LINE}", until_end_of_turn=True)[0].type == "damage_life_floor"
    assert damage_life_floor_specs(f"until end of turn, {LINE}") is None
    assert damage_life_floor_specs(f"until end of turn, {LINE}", until_end_of_turn=True)[0].params == {"floor": 1}
    assert damage_life_floor_specs(LINE, until_end_of_turn=True) is None
    assert damage_life_floor_specs("damage that would reduce your life total to less than 1 reduces it to 2 instead") is None


def test_standing_floor_stops_lethal_damage_at_one_and_only_for_the_controller():
    eng = _engine()
    p1, p2 = eng.state.players
    _host(eng, "p1")
    src = _source(eng, "p2")
    p1.life = 3
    eng.rules.deal_damage(p1, 10, source=src)
    assert p1.life == 1
    eng.rules.deal_damage(p1, 1, source=src)  # already at 1: the damage would reduce it below 1 again
    assert p1.life == 1
    p2.life = 3
    eng.rules.deal_damage(p2, 10, source=_source(eng, "p1"))
    assert p2.life == -7  # the opponent has no floor


def test_floor_is_not_prevention_and_leaves_other_life_loss_alone():
    eng = _engine()
    p1, _p2 = eng.state.players
    _host(eng, "p1")
    src = _source(eng, "p2", lifelink=True)
    p1.life = 2
    p2_before = eng.state.players[1].life
    eng.rules.deal_damage(p1, 6, source=src)
    assert p1.life == 1
    assert eng.state.players[1].life == p2_before + 6  # lifelink sees all 6 damage
    eng.rules.lose_life(p1, 5)  # a direct life loss is not damage
    assert p1.life == -4


def test_life_total_already_below_floor_is_untouched_by_damage():
    eng = _engine()
    p1, _p2 = eng.state.players
    _host(eng, "p1")
    p1.life = 0
    eng.rules.deal_damage(p1, 3, source=_source(eng, "p2"))
    assert p1.life == 0


def test_floor_goes_when_the_host_leaves():
    eng = _engine()
    p1, _p2 = eng.state.players
    host = _host(eng, "p1")
    eng.rules._move_to_graveyard(host)
    p1.life = 3
    eng.rules.deal_damage(p1, 5, source=_source(eng, "p2"))
    assert p1.life == -2


def test_angel_of_grace_enters_trigger_floors_until_end_of_turn():
    eng = _engine()
    p1, _p2 = eng.state.players
    oracle = f"Flash\nFlying\nWhen this creature enters, until end of turn, {LINE}."
    card = Card(id="aog", name="Angel of Grace", type_line="Creature — Angel", oracle_text=oracle, is_creature=True, power=3, toughness=4)
    angel = GameObject(card, owner_id="p1", zone=Zone.BATTLEFIELD)
    bind_from_catalogue(angel)
    eng.state.add_to_battlefield(angel)
    eng.state.fire_event(GameEvent(
        EventType.ENTERS_BATTLEFIELD, instance_id=angel.instance_id, controller_id="p1",
        object_types=sorted(angel.type_words)))
    eng.resolve_until_stable()
    p1.life = 3
    foe = _source(eng, "p2")
    eng.rules.deal_damage(p1, 9, source=foe)
    assert p1.life == 1
    eng.rules.lose_life(p1, 1)  # a direct life loss is not floored
    assert p1.life == 0
    eng.state.current_step = "cleanup"
    eng.step_cleanup() if hasattr(eng, "step_cleanup") else eng._step_cleanup()
    p1.life = 3
    eng.rules.deal_damage(p1, 9, source=foe)
    assert p1.life == -6  # the floor ended with the turn
