"""Tamiyo, Seasoned Scholar (hand-authored back face)."""

from mtg_analyzer.game.card_registry import is_card_covered, specs_for
from mtg_analyzer.game.continuous import has_no_maximum_hand_size
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from tests.support.card_cache import get_cached_card

FULL_NAME = "Tamiyo, Inquisitive Student // Tamiyo, Seasoned Scholar"
BACK_NAME = "Tamiyo, Seasoned Scholar"
FILLER = [Card(id=f"f{i}", name=f"Filler {i}", type_line="Land", is_land=True) for i in range(31)]


def _game():
    return GameEngine.new_game([("p1", "A", list(FILLER)), ("p2", "B", list(FILLER))], starting_hand=0, starting_life=20)


def advance_to(engine, step, player_id=None):
    for _ in range(80):
        if engine.state.current_step == step and (player_id is None or engine.state.active_player.id == player_id):
            return
        engine.advance_step()
    raise AssertionError(step)


def _tamiyo(engine, loyalty=2):
    from mtg_analyzer.game.binding.core import bind_from_catalogue
    from mtg_analyzer.game.card_registry.core import castable_back_half

    obj = GameObject(castable_back_half(get_cached_card(FULL_NAME)), owner_id="p1", zone=Zone.BATTLEFIELD)
    obj.controller_id = "p1"
    bind_from_catalogue(obj)
    engine.state.add_to_battlefield(obj)
    obj.counters["loyalty"] = loyalty
    return obj


def _in_graveyard(player, name, colors, type_line="Instant"):
    card = Card(id=name, name=name, type_line=type_line, is_instant=type_line == "Instant",
                is_creature=type_line == "Creature", color_identity=set(colors), mana_cost_string="{%s}" % colors)
    obj = GameObject(card, owner_id=player.id, zone=Zone.GRAVEYARD)
    player.add_to_zone(obj, Zone.GRAVEYARD)
    return obj


def test_covered_and_fresh_specs():
    assert is_card_covered(get_cached_card(FULL_NAME))
    card = Card(id="t", name=BACK_NAME, type_line="Legendary Planeswalker — Tamiyo")
    first, second = specs_for(card), specs_for(card)
    assert [s.ability_kind for s in first] == ["activated"] * 3
    assert first[0] is not second[0]


def test_plus_two_shrinks_attackers_until_your_next_turn():
    engine = _game()
    player, opponent = engine.state.player_by_id("p1"), engine.state.player_by_id("p2")
    advance_to(engine, "main1")
    tamiyo = _tamiyo(engine)
    attacker = GameObject(Card(id="a", name="Bear", type_line="Creature", is_creature=True, power=2, toughness=2),
                          owner_id="p2", zone=Zone.BATTLEFIELD)
    attacker.controller_id = "p2"
    engine.state.add_to_battlefield(attacker)

    engine.activate_ability(player, tamiyo, 0)
    engine.resolve_until_stable()
    assert tamiyo.counters["loyalty"] == 4

    advance_to(engine, "declare_attackers", player_id="p2")
    attacker.summoning_sick = False
    engine.declare_attackers(opponent, [{"attacker": attacker, "defender": player}])
    engine.resolve_until_stable()
    engine.recompute_continuous_effects()
    assert attacker.power == 1

    advance_to(engine, "main1", player_id="p1")
    advance_to(engine, "declare_attackers", player_id="p2")
    attacker.tapped = False
    engine.declare_attackers(opponent, [{"attacker": attacker, "defender": player}])
    engine.resolve_until_stable()
    engine.recompute_continuous_effects()
    assert attacker.power == 2
    assert not engine.state.turn_scoped_triggers


def test_minus_three_adds_mana_only_for_a_green_card():
    for colors, expected_mana in (("G", 1), ("U", 0)):
        engine = _game()
        player = engine.state.player_by_id("p1")
        advance_to(engine, "main1")
        tamiyo = _tamiyo(engine, loyalty=3)
        spell = _in_graveyard(player, f"{colors} Spell", colors)
        engine.activate_ability(player, tamiyo, 1, targets=[spell])
        engine.resolve_until_stable()
        if engine.state.pending_choice is not None:
            engine.rules.resolve_choice("G")
            engine.resolve_until_stable()
        assert spell in player.hand
        assert player.mana_pool.total() == expected_mana


def test_minus_seven_draws_half_rounded_up_and_removes_hand_limit():
    engine = _game()
    player = engine.state.player_by_id("p1")
    advance_to(engine, "main1")
    tamiyo = _tamiyo(engine, loyalty=7)
    library, hand = len(player.library), len(player.hand)
    assert library % 2 == 1  # the rounding is only visible on an odd library
    engine.activate_ability(player, tamiyo, 2)
    engine.resolve_until_stable()
    assert len(player.hand) - hand == (library + 1) // 2
    assert has_no_maximum_hand_size(engine.state, player)
