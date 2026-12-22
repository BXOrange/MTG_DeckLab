"""PAR-353 batch 5: hand-authored cards, each executed on the real engine with its real cached card.

RULE 603 (triggers), 406/607 (exile), 601.2 / 609.4 (casting with any-colour mana), 119 (life).
"""
from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    RICH, activate, answer, card, cast, filler, game, pick_label, put_on_battlefield, stack_library, step,
)


def _life(eng, pid):
    return eng.state.player_by_id(pid).life


# -- Brainstealer Dragon --------------------------------------------------------------------------------------------------

def test_brainstealer_dragon_exiles_each_opponents_top_card_and_drains_for_stolen_permanents():
    eng = game(players=3)
    dragon = card(eng, "Brainstealer Dragon")
    spell = card(eng, "Goblin Piker", player="p2", zone=Zone.LIBRARY)  # {1}{R}: blue mana pays only "as any colour"
    stack_library(eng, "p2", spell)
    step(eng, "end")
    answer(eng)
    assert spell.zone == Zone.EXILE
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"U": 2})
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    eng.cast_spell(p1, spell)  # any-colour mana pays {3} regardless
    eng.resolve_until_stable()
    assert spell.zone == Zone.BATTLEFIELD and spell.controller_id == "p1"
    assert _life(eng, "p2") == 20 - 2
    assert dragon.zone == Zone.BATTLEFIELD


# -- Tinybones, Bauble Burglar ---------------------------------------------------------------------------------------------

def test_tinybones_bauble_burglar_exiles_discards_with_stash_and_lets_you_play_them_on_your_turn():
    eng = game()
    tinybones = card(eng, "Tinybones, Bauble Burglar")
    piker = card(eng, "Goblin Piker", player="p2", zone=Zone.HAND)
    eng.rules.discard_specific(piker)
    eng.resolve_until_stable()
    assert piker.zone == Zone.EXILE and piker.counters.get("stash") == 1
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"U": 2})
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    eng.cast_spell(p1, piker)  # your turn, mana of any type pays {1}{R}
    eng.resolve_until_stable()
    assert piker.zone == Zone.BATTLEFIELD and piker.controller_id == "p1" and tinybones.zone == Zone.BATTLEFIELD


# -- Gonti, Night Minister --------------------------------------------------------------------------------------------------

def test_gonti_gives_the_damaging_creatures_controller_the_face_down_card_not_gontis_controller():
    eng = game(players=3)
    card(eng, "Gonti, Night Minister")  # p1's; p3's creature hits p2, who is one of p1's opponents
    attacker = filler(eng, "Bear", "Creature — Bear", player="p3", power=2, toughness=2)
    piker = card(eng, "Goblin Piker", player="p2", zone=Zone.LIBRARY)
    stack_library(eng, "p2", piker)
    eng.rules.deal_damage(eng.state.player_by_id("p2"), 2, source=attacker, combat=True)
    eng.resolve_until_stable()
    assert piker.zone == Zone.EXILE and piker.face_down_in_exile
    assert piker.face_down_exile_viewers == {"p3"}
    p1, p3 = eng.state.player_by_id("p1"), eng.state.player_by_id("p3")
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    assert not eng.can_cast(p1, piker)  # Gonti's own controller has no permission to a card p3's creature exiled
    eng.state.active_player_index = 2
    eng.state.internal_turn.player_id = "p3"
    p3.mana_pool.add_many({"U": 2})
    eng.cast_spell(p3, piker)  # mana of any type pays {1}{R}
    eng.resolve_until_stable()
    assert piker.zone == Zone.BATTLEFIELD and piker.controller_id == "p3"
    # Casting p2's card (a spell p3 doesn't own) made p3, the caster, create the Treasure: not Gonti's controller.
    treasures = [o for o in eng.state.battlefield if o.name == "Treasure"]
    assert [t.controller_id for t in treasures] == ["p3"]


# -- Cunning Rhetoric ---------------------------------------------------------------------------------------------------------

def test_cunning_rhetoric_triggers_once_when_an_opponent_attacks_you_and_your_planeswalker():
    eng = game()
    card(eng, "Cunning Rhetoric")
    walker = card(eng, "Jace Beleren")
    eng.state.active_player_index = 1
    eng.state.internal_turn.player_id = "p2"
    one = filler(eng, "One", "Creature — Bear", player="p2", power=2, toughness=2)
    two = filler(eng, "Two", "Creature — Bear", player="p2", power=2, toughness=2)
    piker = card(eng, "Goblin Piker", player="p2", zone=Zone.LIBRARY)
    stack_library(eng, "p2", piker)
    defenders = eng.legal_defenders_for(eng.state.active_player)
    at_player = next(d for d in defenders if d["kind"] == "player" and d["id"] == "p1")
    at_walker = next(d for d in defenders if d["kind"] == "planeswalker" and d["instance_id"] == walker.instance_id)
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    eng.declare_attackers(eng.state.active_player, [{"attacker": one, "defender": at_player},
                                                    {"attacker": two, "defender": at_walker}])
    eng._fire_player_attacked_events()  # combat "locks in": the aggregate attack events (RULE 508.1)
    eng.resolve_until_stable()
    exiled = [o for o in eng.state.player_by_id("p2").exile]
    assert exiled == [piker]  # one trigger for the whole declaration: one card, not two
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"U": 2})
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    eng.state.active_player_index = 0
    eng.state.internal_turn.player_id = "p1"
    eng.cast_spell(p1, piker)  # "as though it were mana of any color"
    eng.resolve_until_stable()
    assert piker.zone == Zone.BATTLEFIELD and piker.controller_id == "p1"


# -- Nalfeshnee ---------------------------------------------------------------------------------------------------------------

def test_nalfeshnee_copies_a_permanent_spell_cast_from_exile_as_a_hasty_end_step_sacrificed_token():
    eng = game()
    card(eng, "Nalfeshnee")
    piker = card(eng, "Goblin Piker", player="p1", zone=Zone.EXILE)  # castable from exile by an outside permission
    eng.state.temp_play_permissions[piker.instance_id] = eng.state.internal_turn.number
    eng.state.temp_play_permission_visits[piker.instance_id] = piker.zone_incarnation
    eng.state.temp_play_permission_player[piker.instance_id] = "p1"
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"R": 2})
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    eng.cast_spell(p1, piker)
    eng.resolve_until_stable()
    answer(eng)
    eng.resolve_until_stable()
    pikers = [o for o in eng.state.battlefield if o.name == "Goblin Piker"]
    assert len(pikers) == 2 and sum(o.is_token for o in pikers) == 1
    token = next(o for o in pikers if o.is_token)
    eng.recompute_continuous_effects()
    assert "haste" in token.intrinsic_keywords
    step(eng, "end")
    assert token.zone != Zone.BATTLEFIELD  # sacrificed at the beginning of the end step
    assert piker.zone == Zone.BATTLEFIELD  # the original stays


# -- Tishana's Tidebinder -----------------------------------------------------------------------------------------------------

def test_tishanas_tidebinder_counters_an_ability_and_strips_its_creature_while_it_stays():
    eng = game()
    sorcerer = card(eng, "Prodigal Sorcerer", player="p2")  # {T}: 1 damage to any target
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    eng.activate_ability(p2, sorcerer, 0, targets=[p1])
    assert len(eng.state.stack) == 1
    tidebinder = card(eng, "Tishana's Tidebinder", zone=Zone.HAND)
    p1.mana_pool.add_many({"U": 3})
    eng.cast_spell(p1, tidebinder)
    eng.resolve_until_stable()
    answer(eng)
    eng.resolve_until_stable()
    assert p1.life == 20  # the Sorcerer's ability was countered
    assert sorcerer.loses_all_abilities
    eng.rules.put_into_graveyard(tidebinder)
    eng.recompute_continuous_effects()
    assert not sorcerer.loses_all_abilities  # "for as long as ~ remains on the battlefield"


# -- Sovereign Okinec Ahau ----------------------------------------------------------------------------------------------------

def test_sovereign_okinec_ahau_puts_counters_equal_to_each_creatures_power_over_its_base_power():
    eng = game()
    okinec = card(eng, "Sovereign Okinec Ahau")
    pumped = filler(eng, "Pumped", "Creature — Bear", power=2, toughness=2)
    pumped.temp_power = 3  # until-end-of-turn pump: power 5 against base 2
    plain = filler(eng, "Plain", "Creature — Bear", power=2, toughness=2)
    eng.recompute_continuous_effects()
    assert pumped.power == 5 and plain.power == 2
    from tests.support.deck_batch import attack
    eng.state.active_player_index = 0
    attack(eng, [okinec])
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert pumped.counters.get("+1/+1", 0) == 3  # 5 - 2
    assert plain.counters.get("+1/+1", 0) == 0
    assert okinec.counters.get("+1/+1", 0) == 0


# -- Doppelgang ---------------------------------------------------------------------------------------------------------------

def test_doppelgang_makes_x_copies_of_each_of_x_target_permanents():
    eng = game()
    spell = card(eng, "Doppelgang", zone=Zone.HAND)
    bear = card(eng, "Goblin Piker")
    other = card(eng, "Prodigal Sorcerer")
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"G": 1, "U": 1, "C": 6})  # X=2: {X}{X}{X} = 6 generic, plus {G}{U}
    eng.state.current_phase, eng.state.current_step = "main", "main1"
    eng.cast_spell(p1, spell, targets=[bear, other], x=2)
    eng.resolve_until_stable()
    answer(eng)
    eng.resolve_until_stable()
    copies = [o for o in eng.state.battlefield if o.is_token]
    assert sorted(o.name for o in copies) == ["Goblin Piker"] * 2 + ["Prodigal Sorcerer"] * 2


# -- Ultima, Origin of Oblivion -----------------------------------------------------------------------------------------------

def test_ultima_blights_a_land_into_a_colorless_land_and_doubles_colorless_mana():
    from tests.support.deck_batch import attack
    eng = game()
    ultima = card(eng, "Ultima, Origin of Oblivion")
    forest = card(eng, "Forest")
    p1 = eng.state.player_by_id("p1")
    attack(eng, [ultima])
    answer(eng, pick_label("Forest"))
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert forest.counters.get("blight") == 1
    p1.mana_pool.empty()
    eng.tap_for_mana(p1, forest)
    eng.resolve_until_stable()
    assert p1.mana_pool.total() == 2 and p1.mana_pool.pool.get("C") == 2  # {C} from the land, plus Ultima's additional {C}
    # Once the blight counter is gone the land is a Forest again (RULE 611.2b: the duration ended).
    forest.counters.pop("blight")
    eng.recompute_continuous_effects()
    assert "Forest" in forest.card.type_line and forest.loses_all_abilities is False


# -- Abyssal Harvester --------------------------------------------------------------------------------------------------------

def test_abyssal_harvester_copies_a_creature_put_in_a_graveyard_this_turn_and_exiles_older_nightmares():
    eng = game()
    harvester = card(eng, "Abyssal Harvester")
    first = card(eng, "Goblin Piker", player="p2")
    second = card(eng, "Prodigal Sorcerer", player="p2")
    old = card(eng, "Forest", player="p2", zone=Zone.GRAVEYARD)  # not a creature, put there before: not a legal target
    eng.rules.destroy(first)
    eng.resolve_until_stable()
    eng.state.announce_graveyard_arrivals()
    activate(eng, harvester, 0, targets=[first])
    answer(eng)
    nightmares = [o for o in eng.state.battlefield if o.is_token and "Nightmare" in o.card.type_line]
    assert [o.name for o in nightmares] == ["Goblin Piker"] and first.zone == Zone.EXILE
    # Untap and do it again: the new token stays, the earlier Nightmare token is exiled ("all other Nightmare tokens").
    harvester.tapped = False
    eng.rules.destroy(second)
    eng.resolve_until_stable()
    eng.state.announce_graveyard_arrivals()
    activate(eng, harvester, 0, targets=[second])
    answer(eng)
    nightmares = [o for o in eng.state.battlefield if o.is_token and "Nightmare" in o.card.type_line]
    assert [o.name for o in nightmares] == ["Prodigal Sorcerer"]
    assert old.zone == Zone.GRAVEYARD


# -- Zellix, Sanity Flayer ----------------------------------------------------------------------------------------------------

def test_zellix_makes_one_horror_per_mill_of_creature_cards_by_any_player():
    eng = game(players=3)
    zellix = card(eng, "Zellix, Sanity Flayer")
    bears = [card(eng, "Goblin Piker", player="p2", zone=Zone.LIBRARY) for _ in range(2)]
    stack_library(eng, "p2", *bears)
    eng.rules.mill(eng.state.player_by_id("p2"), 2)  # two creature cards in one mill: one trigger
    eng.resolve_until_stable()
    horrors = [o for o in eng.state.battlefield if o.name == "Horror"]
    assert len(horrors) == 1 and horrors[0].controller_id == "p1" and (horrors[0].power, horrors[0].toughness) == (1, 1)
    eng.rules.mill(eng.state.player_by_id("p3"), 2)  # two lands: no trigger
    eng.resolve_until_stable()
    assert len([o for o in eng.state.battlefield if o.name == "Horror"]) == 1
    assert zellix.zone == Zone.BATTLEFIELD


# -- Athreos, God of Passage --------------------------------------------------------------------------------------------------

def test_athreos_returns_a_dead_creature_you_own_unless_the_opponent_pays_three_life():
    for pays, expected_zone, expected_life in ((False, Zone.HAND, 20), (True, Zone.GRAVEYARD, 17)):
        eng = game()
        card(eng, "Athreos, God of Passage")
        bear = card(eng, "Goblin Piker")
        eng.rules.destroy(bear)
        eng.resolve_until_stable()
        answer(eng, lambda choice: "p2" if choice["kind"] == "trigger_target" else ("pay" if pays else "decline"))
        eng.resolve_until_stable()
        assert bear.zone == expected_zone, pays
        assert eng.state.player_by_id("p2").life == expected_life
