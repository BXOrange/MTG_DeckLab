"""Sword of War and Peace: damage to the hit player equals their hand; lifegain equals the equipper's hand."""
from mtg_analyzer.game import combat
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, filler, game

DAMAGE = 2
THEIR_HAND = 3
MY_HAND = 4


def _board():
    engine = game(players=3)
    host = filler(engine, "Carrier", power=DAMAGE, toughness=DAMAGE)
    sword = card(engine, "Sword of War and Peace")
    sword.attached_to = host.instance_id
    engine.recompute_continuous_effects()
    for pid, count in (("p1", MY_HAND), ("p2", THEIR_HAND), ("p3", 1)):
        for i in range(count):
            filler(engine, f"Card {pid}{i}", player=pid, zone=Zone.HAND, power=1, toughness=1)
    return engine, host, sword


def _hit(engine, recipient, host, combat_damage=True):
    engine.rules.deal_damage(recipient, DAMAGE, source=host, combat=combat_damage)
    engine.resolve_until_stable()


def test_static_bonuses():
    engine, host, sword = _board()
    assert (host.power, host.toughness) == (DAMAGE + 2, DAMAGE + 2)
    red = filler(engine, "Red", "Creature", player="p2", power=1, toughness=1, mana_cost_string="{R}")
    green = filler(engine, "Green", "Creature", player="p2", power=1, toughness=1, mana_cost_string="{G}")
    assert combat.is_protected_from(host, red) and not combat.is_protected_from(host, green)


def test_hits_the_damaged_player_for_their_hand_and_gains_for_mine():
    engine, host, sword = _board()
    p1, p2, p3 = (engine.state.player_by_id(p) for p in ("p1", "p2", "p3"))
    life1, life2, life3 = p1.life, p2.life, p3.life
    _hit(engine, p2, host)
    assert p2.life == life2 - DAMAGE - THEIR_HAND
    assert p1.life == life1 + MY_HAND
    assert p3.life == life3


def test_noncombat_damage_does_not_trigger():
    engine, host, sword = _board()
    p2 = engine.state.player_by_id("p2")
    life = p2.life
    _hit(engine, p2, host, combat_damage=False)
    assert p2.life == life - DAMAGE
