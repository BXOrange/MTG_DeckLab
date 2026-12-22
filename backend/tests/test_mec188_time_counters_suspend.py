"""MEC-188 - fixed-count time counters and granted suspend on any exiled card (RULE 702.62a, 122.1).

Suspend, Jhoira of the Ghitu, Doom's Time Platform, Sibylline Soothsayer and Taigam, Master Opportunist, executed
against the real engine with the real cached cards. Each test ends with the suspended card's last time counter coming
off and the card being cast from exile without paying its mana cost (RULE 702.62a).
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.services.card_database import DEFAULT_DB_PATH, CardDatabase

CARDS = ("Suspend", "Jhoira of the Ghitu", "Doom's Time Platform", "Sibylline Soothsayer",
         "Taigam, Master Opportunist")


def _db_card(name):
    return CardDatabase(DEFAULT_DB_PATH).get_card(name)


def _engine():
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)
    eng.state.current_step = "main1"
    for pid in ("p1", "p2"):
        for i in range(10):
            eng.state.player_by_id(pid).library.append(GameObject(
                Card(id=f"{pid}L{i}", name=f"Lib{i}", type_line="Instant", is_instant=True, converted_mana_cost=1),
                owner_id=pid, zone=Zone.LIBRARY))
    return eng


def _put(eng, card, owner, zone):
    obj = GameObject(card, owner_id=owner, zone=zone)
    obj.controller_id = owner
    bind_from_catalogue(obj)
    player = eng.state.player_by_id(owner)
    if zone == Zone.BATTLEFIELD:
        obj.summoning_sick = False
        eng.state.add_to_battlefield(obj)
    elif zone == Zone.HAND:
        player.hand.append(obj)
    elif zone == Zone.EXILE:
        player.exile.append(obj)
    elif zone == Zone.GRAVEYARD:
        player.graveyard.append(obj)
    elif zone == Zone.LIBRARY:
        player.library.append(obj)
    return obj


def _spell(name, cmc, land=False):
    return Card(id=name, name=name, type_line="Land" if land else "Sorcery", is_land=land, is_sorcery=not land,
                converted_mana_cost=cmc, mana_cost_string="" if land else "{%d}" % cmc)


def _creature(name, cmc):
    return Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=2, toughness=2,
                converted_mana_cost=cmc, mana_cost_string="{%d}" % cmc)


def _upkeep(eng):
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep"))
    eng.resolve_until_stable()


def _run_to_free_cast(eng, card, counters):
    """Each owner's upkeep removes one time counter; the last removal opens the free cast, which is then taken."""
    owner = eng.state.player_by_id(card.owner_id)
    eng.state.active_player_index = eng.state.players.index(owner)
    for expected in range(counters - 1, -1, -1):
        assert card.counters.get("time", 0) == expected + 1
        assert card.instance_id not in eng.state.free_cast_instance_ids
        _upkeep(eng)
        assert card.counters.get("time", 0) == expected
    assert card.instance_id in eng.state.free_cast_instance_ids
    assert eng.state.pending_choice["kind"] == "play_during_resolution"
    eng.play_resolution_card(owner, card)
    eng.resolve_until_stable()
    assert not owner.mana_pool.total()  # cast without paying its mana cost


def test_all_five_cards_are_hand_authored():
    from mtg_analyzer.game import card_registry

    for name in CARDS:
        assert card_registry.specs_for(_db_card(name)), name


def test_suspend_exiles_target_creature_with_two_time_counters_and_it_is_cast_free():
    eng = _engine()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    bear = _put(eng, _creature("Bear", 3), "p2", Zone.BATTLEFIELD)
    spell = _put(eng, _db_card("Suspend"), "p1", Zone.HAND)
    p1.mana_pool.add("U", 1)
    eng.cast_spell(p1, spell, targets=[bear])
    eng.resolve_until_stable()
    assert bear.zone == Zone.EXILE and bear.counters.get("time") == 2 and bear.granted_suspend
    # The owner (not the caster) pays the upkeep, and the free cast is theirs.
    _run_to_free_cast(eng, bear, 2)
    assert bear in eng.state.battlefield and bear.controller_id == "p2" and combat.has(bear, "haste")
    assert p2.life == 20


def test_suspend_does_not_regrant_to_a_card_that_already_has_suspend():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    card = _creature("Rift", 2)
    card.keywords = ["Suspend"]
    card.oracle_text = "Suspend 3-{1}{R}"
    bear = _put(eng, card, "p1", Zone.BATTLEFIELD)
    spell = _put(eng, _db_card("Suspend"), "p1", Zone.HAND)
    p1.mana_pool.add("U", 1)
    eng.cast_spell(p1, spell, targets=[bear])
    eng.resolve_until_stable()
    assert bear.zone == Zone.EXILE and bear.counters.get("time") == 2
    assert not bear.granted_suspend  # "if it doesn't have suspend": a printed suspend is left alone


def test_jhoira_exiles_a_nonland_card_from_hand_as_a_cost_and_suspends_it():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    jhoira = _put(eng, _db_card("Jhoira of the Ghitu"), "p1", Zone.BATTLEFIELD)
    land = _put(eng, _spell("Island", 0, land=True), "p1", Zone.HAND)
    big = _put(eng, _creature("Big", 5), "p1", Zone.HAND)
    p1.mana_pool.add("C", 2)
    eng.activate_ability(p1, jhoira, 0)
    # Cost paid: the nonland card (never the land) is exiled before the ability resolves.
    assert big.zone == Zone.EXILE and land.zone == Zone.HAND
    eng.resolve_until_stable()
    assert big.counters.get("time") == 4 and big.granted_suspend
    _run_to_free_cast(eng, big, 4)
    assert big in eng.state.battlefield and combat.has(big, "haste")


def test_jhoira_cannot_be_activated_with_only_lands_in_hand():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    jhoira = _put(eng, _db_card("Jhoira of the Ghitu"), "p1", Zone.BATTLEFIELD)
    land = _put(eng, _spell("Island", 0, land=True), "p1", Zone.HAND)
    p1.mana_pool.add("C", 2)
    with pytest.raises(ValueError):
        eng.activate_ability(p1, jhoira, 0)
    assert land.zone == Zone.HAND and p1.mana_pool.total() == 2


def test_doom_s_time_platform_exiles_a_nonland_graveyard_card_on_attack():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    _put(eng, _db_card("Doom's Time Platform"), "p1", Zone.BATTLEFIELD)
    attacker = _put(eng, _creature("Attacker", 2), "p1", Zone.BATTLEFIELD)
    land = _put(eng, _spell("Island", 0, land=True), "p1", Zone.GRAVEYARD)
    dead = _put(eng, _creature("Dead", 4), "p1", Zone.GRAVEYARD)
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    eng.declare_attackers(p1, [{"attacker": attacker, "defender": eng.state.player_by_id("p2")}])
    eng._fire_player_attacked_events()  # combat locks in: one ATTACKERS_DECLARED for the declaration
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice["kind"] == "trigger_target"
    assert [o["instance_id"] for o in choice["options"]] == [dead.instance_id]  # the land is no legal target
    eng.resolve_pending_choice(str(dead.instance_id))
    eng.resolve_until_stable()
    assert land.zone == Zone.GRAVEYARD
    assert dead.zone == Zone.EXILE and dead.counters.get("time") == 2 and dead.granted_suspend
    _run_to_free_cast(eng, dead, 2)
    assert dead in eng.state.battlefield


def test_sibylline_soothsayer_exiles_first_nonland_card_of_mana_value_three_or_more():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    p1.library.clear()
    keep_bottom = [_put(eng, _creature("Deep", 6), "p1", Zone.LIBRARY)]
    target = _put(eng, _creature("Target", 3), "p1", Zone.LIBRARY)  # later pushed = nearer the top
    skipped = [_put(eng, _spell("Cheap", 2), "p1", Zone.LIBRARY), _put(eng, _spell("Forest", 0, land=True), "p1", Zone.LIBRARY)]
    soothsayer = _put(eng, _db_card("Sibylline Soothsayer"), "p1", Zone.HAND)
    p1.mana_pool.add("R", 1)
    p1.mana_pool.add("C", 2)
    eng.cast_spell(p1, soothsayer)
    eng.resolve_until_stable()
    assert target.zone == Zone.EXILE and target.counters.get("time") == 3 and target.granted_suspend
    # The revealed rest went to the bottom of the library; the deeper card was never revealed.
    assert all(o.zone == Zone.LIBRARY for o in skipped)
    assert set(o.instance_id for o in p1.library[:2]) == {o.instance_id for o in skipped}
    assert p1.library[-1] is keep_bottom[0]
    _run_to_free_cast(eng, target, 3)
    assert target in eng.state.battlefield


def test_sibylline_soothsayer_with_no_qualifying_card_exiles_nothing():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    p1.library.clear()
    cheap = _put(eng, _spell("Cheap", 2), "p1", Zone.LIBRARY)
    soothsayer = _put(eng, _db_card("Sibylline Soothsayer"), "p1", Zone.HAND)
    p1.mana_pool.add("R", 1)
    p1.mana_pool.add("C", 2)
    eng.cast_spell(p1, soothsayer)
    eng.resolve_until_stable()
    assert cheap.zone == Zone.LIBRARY and not p1.exile


def test_taigam_copies_the_second_spell_then_exiles_the_original_with_four_time_counters():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    _put(eng, _db_card("Taigam, Master Opportunist"), "p1", Zone.BATTLEFIELD)
    first = _put(eng, _spell("First", 0), "p1", Zone.HAND)
    second = _put(eng, _creature("Second", 2), "p1", Zone.HAND)
    p1.mana_pool.add("C", 2)
    eng.cast_spell(p1, first)
    eng.resolve_until_stable()
    assert not p1.exile  # the first spell is not the second one cast this turn
    eng.cast_spell(p1, second)
    eng.resolve_until_stable()
    # The copy (a token) resolved; the original left the stack unresolved and is suspended in exile.
    assert second.zone == Zone.EXILE and second.counters.get("time") == 4 and second.granted_suspend
    assert [o for o in eng.state.battlefield if o.name == "Second" and o.is_token]
    assert second not in eng.state.battlefield
    _run_to_free_cast(eng, second, 4)
    assert second in eng.state.battlefield and not second.is_token
