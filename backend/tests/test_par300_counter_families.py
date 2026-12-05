"""PAR-300 -- the remaining small counter families, played with real cached cards.

RULE 104.3d / 122.1: poison on another object's controller; RULE 201.5: a legendary naming itself by first name;
RULE 120.1: damage measured from the source's counters; RULE 603.2c: "each of them" is the creatures of the batch;
RULE 105.2: the relative colour list of a spell; RULE 502.3: groups that don't untap; RULE 608.2d: a pick between
two counter kinds.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.normalize import normalize
from tests.support.card_cache import get_cached_card
from tests.support.star_trek import (
    advance_to, attack, cast, game, on_battlefield, stock_library, vanilla,
)


@pytest.mark.parametrize("name", [
    "Pistus Strike", "Reaper of Sheoldred", "Legolas Greenleaf", "Ajani Resolute", "Torture Chamber",
    "Goblin Razerunners", "Vrestin, Menoptra Leader", "Vulture, Feathered Fiend", "Quirion Dryad",
    "Questing Druid // Seek the Beast", "Rimescale Dragon", "Choke", "Dwarven Armorer",
])
def test_family_cards_are_modeled(name):
    assert parse_oracle(get_cached_card(name)).modeled


def test_first_name_self_references_are_not_read_as_a_creature_type():
    card = get_cached_card("Legolas Greenleaf")
    text = normalize(card.oracle_text, card.name, card.keywords)
    assert "legolas" not in text
    assert "~ can't be blocked" in text
    other = normalize("Put a +1/+1 counter on Goblin creatures you control.", "Goblin Chieftain")
    assert "goblin creatures" in other


def test_pistus_strike_poisons_the_destroyed_creatures_controller():
    engine, player, opponent = game("Pistus Strike")
    flyer = on_battlefield(engine, opponent.id, "Serra Angel")

    cast(engine, player, player.hand[0], targets=[flyer])

    assert flyer not in engine.state.battlefield
    assert (opponent.poison, player.poison) == (1, 0)


def test_reaper_poisons_the_controller_of_the_damage_source():
    engine, player, opponent = game()
    reaper = on_battlefield(engine, player.id, "Reaper of Sheoldred")
    bear = vanilla(engine, opponent.id)

    engine.rules.deal_damage(reaper, 1, source=bear)
    engine.resolve_until_stable()

    assert (opponent.poison, player.poison) == (1, 0)


def test_torture_chamber_damages_its_controller_by_the_pain_counters():
    engine, player, _ = game(via_steps=True)
    chamber = on_battlefield(engine, player.id, "Torture Chamber")
    engine.rules.add_counters(chamber, 3, "pain")

    advance_to(engine, "end")
    engine.resolve_until_stable()

    assert player.life == 17


def test_razerunners_deal_damage_equal_to_their_own_counters():
    engine, player, opponent = game(via_steps=True)
    runners = on_battlefield(engine, player.id, "Goblin Razerunners")
    engine.rules.add_counters(runners, 2, "+1/+1")

    advance_to(engine, "end")
    engine.resolve_until_stable()
    choice = engine.state.pending_choice
    assert choice is not None
    while engine.state.pending_choice is not None:
        pending = engine.state.pending_choice
        options = [o["id"] for o in pending.get("options", [])]
        wanted = next((o for o in options if opponent.id in str(o)), options[0] if options else True)
        engine.resolve_pending_choice(wanted)
        engine.resolve_until_stable()

    assert opponent.life == 18


def test_vrestin_counters_only_the_attacking_insects():
    engine, player, _ = game(via_steps=True, stop_at="declare_attackers")
    on_battlefield(engine, player.id, "Vrestin, Menoptra Leader")
    insect = on_battlefield(engine, player.id, "Giant Mantis")
    resting = on_battlefield(engine, player.id, "Giant Mantis")
    bear = vanilla(engine, player.id)

    attack(engine, player, insect, bear)

    assert insect.counters.get("+1/+1", 0) == 1
    assert not resting.counters.get("+1/+1") and not bear.counters.get("+1/+1")


def test_vulture_counters_only_the_flyers_that_connected():
    engine, player, _ = game(via_steps=True, stop_at="declare_attackers")
    stock_library(engine, player.id, 3)
    vulture = on_battlefield(engine, player.id, "Vulture, Feathered Fiend")
    angel = on_battlefield(engine, player.id, "Serra Angel")
    bear = vanilla(engine, player.id)
    hand = len(player.hand)

    attack(engine, player, angel, bear)

    assert angel.counters.get("+1/+1", 0) == 1
    assert not vulture.counters.get("+1/+1") and not bear.counters.get("+1/+1")
    assert len(player.hand) == hand + 1


@pytest.mark.parametrize("spell, grows", [("Lightning Bolt", True), ("Giant Growth", False)])
def test_quirion_dryad_grows_only_for_the_listed_colours(spell, grows):
    engine, player, opponent = game(spell)
    dryad = on_battlefield(engine, player.id, "Quirion Dryad")
    target = opponent if spell == "Lightning Bolt" else dryad

    cast(engine, player, player.hand[0], targets=[target])

    assert bool(dryad.counters.get("+1/+1")) is grows


def test_rimescale_dragon_keeps_only_iced_creatures_tapped():
    engine, player, opponent = game()
    on_battlefield(engine, player.id, "Rimescale Dragon")
    iced = vanilla(engine, opponent.id, "Iced Bear")
    free = vanilla(engine, opponent.id, "Free Bear")
    engine.rules.add_counters(iced, 1, "ice")
    for creature in (iced, free):
        engine.rules.set_tapped(creature, True)

    engine.state.active_player_index = engine.state.players.index(opponent)
    engine.recompute_continuous_effects()
    engine._step_untap()

    assert iced.tapped and not free.tapped


def test_dwarven_armorer_lets_the_controller_pick_the_counter_kind():
    engine, player, _ = game("Grizzly Bears")
    armorer = on_battlefield(engine, player.id, "Dwarven Armorer")
    bear = vanilla(engine, player.id)
    player.mana_pool.add_many({"R": 1})

    engine.activate_ability(player, armorer, 0, targets=[bear])
    engine.resolve_until_stable()
    pending = engine.state.pending_choice
    assert pending is not None
    option = next(o["id"] for o in pending["options"] if "+1/+0" in str(o))
    engine.resolve_pending_choice(option)
    engine.resolve_until_stable()
    engine.recompute_continuous_effects()

    assert bear.counters.get("+1/+0") == 1 and not bear.counters.get("+0/+1")
    assert (bear.power, bear.toughness) == (3, 2)


@pytest.mark.parametrize("protector_is_opponent, expected", [(True, 3), (False, 5)])
def test_portent_tracker_adds_or_removes_defense_by_the_battles_protector(protector_is_opponent, expected):
    engine, player, opponent = game()
    tracker = on_battlefield(engine, player.id, "Portent Tracker")
    # RULE 310.11a: a Siege is protected by an opponent of its controller, so the controller decides who that is.
    controller, protector = (player, opponent) if protector_is_opponent else (opponent, player)
    battle = on_battlefield(engine, controller.id, "Invasion of Zendikar // Awakened Skyclave")
    battle.protector_id = protector.id
    battle.counters["defense"] = 4
    engine.activate_ability(player, tracker, 1, targets=[battle])
    engine.resolve_until_stable()

    assert battle.counters["defense"] == expected


@pytest.mark.parametrize("face, doubled_second", [(None, False), ("overload", True)])
def test_fangs_of_kalonia_doubles_only_the_creatures_that_received_a_counter(face, doubled_second):
    engine, player, _ = game("Fangs of Kalonia")
    first = vanilla(engine, player.id, "First Bear")
    second = vanilla(engine, player.id, "Second Bear")

    if face is None:
        cast(engine, player, player.hand[0], targets=[first])
    else:
        cast(engine, player, player.hand[0], face=face)

    assert first.counters.get("+1/+1") == 2
    assert second.counters.get("+1/+1", 0) == (2 if doubled_second else 0)


def test_spectacular_showdown_goads_the_creature_that_received_the_counter():
    engine, player, opponent = game("Spectacular Showdown")
    target = vanilla(engine, opponent.id, "Target Bear")
    other = vanilla(engine, opponent.id, "Other Bear")

    cast(engine, player, player.hand[0], targets=[target])

    assert target.counters.get("double strike") == 1
    assert player.id in target.goaded_by and not other.goaded_by


def _suspend(engine, player, name, counters):
    """The card waiting in exile with ``counters`` time counters, as Suspend leaves it (RULE 702.62b)."""
    card = on_battlefield(engine, player.id, name)
    engine.rules.exile(card)
    engine.rules.add_counters(card, counters, "time")
    return card


def _answer_yes(engine):
    pending = engine.state.pending_choice
    assert pending is not None
    engine.resolve_pending_choice(pending["options"][0]["id"])
    engine.resolve_until_stable()
    return pending


def test_pardic_dragon_asks_the_casting_opponent_for_a_time_counter():
    engine, player, opponent = game("Lightning Bolt")
    dragon = _suspend(engine, opponent, "Pardic Dragon", 2)

    cast(engine, player, player.hand[0], targets=[opponent])
    pending = _answer_yes(engine)

    assert pending["player_id"] == player.id
    assert dragon.counters["time"] == 3


def test_nihilith_loses_a_time_counter_when_an_opponents_card_hits_the_graveyard():
    engine, player, opponent = game()
    nihilith = _suspend(engine, player, "Nihilith", 3)
    bear = on_battlefield(engine, opponent.id, "Grizzly Bears")

    engine.rules.put_into_graveyard(bear)
    engine.resolve_until_stable()
    _answer_yes(engine)

    assert nihilith.counters["time"] == 2


def _next_own_upkeep(engine, player):
    for _ in range(40):  # bounded walk across the opponent's turn
        engine.advance_step()
        engine.resolve_until_stable()
        if engine.state.current_step == "upkeep" and engine.state.active_player is player:
            return
    raise AssertionError("never reached the next own upkeep")


@pytest.mark.parametrize("name", ["Wiitigo", "Shape of the Wiitigo"])
def test_wiitigo_counts_only_combat_since_the_previous_upkeep(name):
    engine, player, opponent = game(via_steps=True, stop_at="declare_attackers")
    stock_library(engine, player.id, 6)
    stock_library(engine, opponent.id, 6)
    if name == "Wiitigo":
        creature = on_battlefield(engine, player.id, name)
    else:
        creature = vanilla(engine, player.id, power=3, toughness=3)
        aura = on_battlefield(engine, player.id, name)
        aura.attached_to = creature.instance_id
    engine.rules.add_counters(creature, 3, "+1/+1")
    engine.resolve_until_stable()
    engine.state.pending_choice = None
    start = creature.counters["+1/+1"]

    if name == "Wiitigo":
        # RULE 509.1: a block by this creature, logged as the combat engine logs it.
        engine.state.fire_event(GameEvent(EventType.BLOCKS, instance_id=creature.instance_id,
                                          instance_zone_incarnation=creature.zone_incarnation))
    else:
        attack(engine, player, creature)
    _next_own_upkeep(engine, player)
    assert creature.counters["+1/+1"] == start + 1

    _next_own_upkeep(engine, player)
    assert creature.counters["+1/+1"] == start


@pytest.mark.parametrize("choice, expected", [(0, 3), (1, 1)])
def test_plague_boiler_puts_or_removes_one_counter(choice, expected):
    engine, player, _ = game()
    boiler = on_battlefield(engine, player.id, "Plague Boiler")
    boiler.counters["plague"] = 2
    player.mana_pool.add_many({"C": 1, "B": 1, "G": 1})
    index = next(i for i, a in enumerate(boiler.activated_abilities) if "{1}{b}{g}" in str(a.cost).lower()) \
        if len(boiler.activated_abilities) > 1 else 0

    engine.activate_ability(player, boiler, index)
    engine.resolve_until_stable()
    engine.resolve_pending_choice(engine.state.pending_choice["options"][choice]["id"])
    engine.resolve_until_stable()

    # three counters trigger the Boiler's own sacrifice (its state trigger), so the count is read before it leaves
    if expected >= 3:
        assert boiler not in engine.state.battlefield
    else:
        assert boiler.counters.get("plague") == expected


def test_police_captain_hands_over_only_its_plus_one_counters():
    engine, player, _ = game()
    captain = on_battlefield(engine, player.id, "Selfless Police Captain")
    bear = vanilla(engine, player.id)
    captain.counters.update({"+1/+1": 2, "shield": 1})

    engine.rules.exile(captain)
    engine.resolve_until_stable()
    if engine.state.pending_choice:
        engine.resolve_pending_choice(bear.instance_id)
        engine.resolve_until_stable()

    assert bear.counters.get("+1/+1") == 2 and not bear.counters.get("shield")


def test_joraga_peach_moves_the_counters_it_had_when_it_was_sacrificed():
    engine, player, _ = game()
    peach = on_battlefield(engine, player.id, "Joraga Peach")
    bear = vanilla(engine, player.id)
    peach.counters["+1/+1"] = 3
    player.mana_pool.add_many({"C": 2})

    engine.activate_ability(player, peach, 0, targets=[bear])
    engine.resolve_until_stable()

    assert peach not in engine.state.battlefield
    assert bear.counters.get("+1/+1") == 3
    assert player.life == 23
