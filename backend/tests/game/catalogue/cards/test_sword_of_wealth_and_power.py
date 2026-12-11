"""Sword of Wealth and Power: Treasure on combat damage, then the next instant or sorcery this turn is copied."""
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import answer, card, cast, filler, game, main_phase

DAMAGE = 2
BOLT_DAMAGE = 3


def _board():
    engine = game(players=2)
    host = filler(engine, "Carrier", power=DAMAGE, toughness=DAMAGE)
    sword = card(engine, "Sword of Wealth and Power")
    sword.attached_to = host.instance_id
    engine.recompute_continuous_effects()
    return engine, host, sword


def _hit(engine, host):
    engine.rules.deal_damage(engine.state.player_by_id("p2"), DAMAGE, source=host, combat=True)
    engine.resolve_until_stable()
    answer(engine)


def _treasures(engine):
    return [o for o in engine.state.battlefield if o.name == "Treasure"]


def test_combat_damage_makes_treasure_and_next_spell_is_copied_once():
    engine, host, sword = _board()
    p2 = engine.state.player_by_id("p2")
    _hit(engine, host)
    assert len(_treasures(engine)) == 1
    life = p2.life
    bolt = card(engine, "Lightning Bolt", zone=Zone.HAND)
    cast(engine, bolt, targets=[p2])
    answer(engine)
    assert p2.life == life - 2 * BOLT_DAMAGE            # the original and its copy
    second = card(engine, "Lightning Bolt", zone=Zone.HAND)
    life = p2.life
    cast(engine, second, targets=[p2])
    answer(engine)
    assert p2.life == life - BOLT_DAMAGE                # the delayed trigger was used up


def test_noncombat_damage_does_nothing():
    engine, host, sword = _board()
    engine.rules.deal_damage(engine.state.player_by_id("p2"), DAMAGE, source=host, combat=False)
    engine.resolve_until_stable()
    assert not _treasures(engine)
    p2 = engine.state.player_by_id("p2")
    life = p2.life
    cast(engine, card(engine, "Lightning Bolt", zone=Zone.HAND), targets=[p2])
    answer(engine)
    assert p2.life == life - BOLT_DAMAGE
