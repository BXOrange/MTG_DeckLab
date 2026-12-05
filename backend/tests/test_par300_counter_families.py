"""PAR-300 -- the remaining small counter families, played with real cached cards.

RULE 104.3d / 122.1: poison on another object's controller; RULE 201.5: a legendary naming itself by first name;
RULE 120.1: damage measured from the source's counters; RULE 603.2c: "each of them" is the creatures of the batch;
RULE 105.2: the relative colour list of a spell; RULE 502.3: groups that don't untap; RULE 608.2d: a pick between
two counter kinds.
"""

from __future__ import annotations

import pytest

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
