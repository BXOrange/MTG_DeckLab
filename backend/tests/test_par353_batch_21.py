"""PAR-353 batch 21: hand-authored cards, each executed on the real engine with its real cached card.

RULE 603 (triggers), 608.2 (resolution), 104.3a (losing the game), 122 (counters).
"""
from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (RICH, activate, answer, attack, card, cast, enter, filler, game, main_phase,
                                      pick_label, put_on_battlefield, stack_library, step)

STADIUM_LOSS_THRESHOLD = 10  # printed "ten or more point counters"


def _combat_damage(eng):
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()


def _life(eng, pid="p1"):
    return eng.state.player_by_id(pid).life


# -- Strixhaven Stadium ---------------------------------------------------------------------------------------------------

def _stadium_hit(start):
    eng = game()
    stadium = card(eng, "Strixhaven Stadium")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    if start:
        stadium.counters["point"] = start
    attack(eng, [bear])
    _combat_damage(eng)
    return eng, stadium


def test_strixhaven_stadium_adds_a_point_counter_per_hit():
    eng, stadium = _stadium_hit(STADIUM_LOSS_THRESHOLD - 2)
    assert stadium.counters.get("point") == STADIUM_LOSS_THRESHOLD - 1
    assert not eng.state.player_by_id("p2").has_lost


def test_strixhaven_stadium_tenth_counter_resets_and_the_damaged_player_loses():
    eng, stadium = _stadium_hit(STADIUM_LOSS_THRESHOLD - 1)
    assert eng.state.player_by_id("p2").has_lost
    assert not stadium.counters.get("point")
    assert not eng.state.player_by_id("p1").has_lost


# -- Serum Snare ----------------------------------------------------------------------------------------------------------

SNARE_PROLIFERATE_MAX_MV = 3  # printed "mana value 3 or less"


def _snare(target_mv):
    eng = game()
    marker = filler(eng, "Marker", "Artifact", mv=1)
    marker.counters["charge"] = 1
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", mv=target_mv, power=2, toughness=2)
    cast(eng, card(eng, "Serum Snare", zone=Zone.HAND), targets=[victim])
    answer(eng)  # proliferate: choose everything offered
    return eng, marker, victim


def test_serum_snare_cheap_target_is_bounced_and_proliferates():
    eng, marker, victim = _snare(SNARE_PROLIFERATE_MAX_MV)
    assert victim.zone == Zone.HAND
    assert marker.counters.get("charge") == 2


def test_serum_snare_expensive_target_is_bounced_without_proliferating():
    eng, marker, victim = _snare(SNARE_PROLIFERATE_MAX_MV + 1)
    assert victim.zone == Zone.HAND
    assert marker.counters.get("charge") == 1


# -- Angelic Skirmisher ---------------------------------------------------------------------------------------------------

def test_angelic_skirmisher_grants_the_chosen_keyword_to_your_creatures_each_combat():
    eng = game()
    card(eng, "Angelic Skirmisher")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    foe = filler(eng, "Foe", "Creature — Bear", player="p2", power=2, toughness=2)
    step(eng, "begin_combat")
    choice = eng.state.pending_choice
    assert [o["label"] for o in choice["options"]] == ["first strike", "vigilance", "lifelink"]
    answer(eng, pick_label("lifelink"))
    eng.recompute_continuous_effects()
    assert "lifelink" in bear.granted_keywords and "lifelink" not in foe.granted_keywords
    assert "vigilance" not in bear.granted_keywords and "first_strike" not in bear.granted_keywords


def test_angelic_skirmisher_also_triggers_on_an_opponents_combat():
    eng = game()
    card(eng, "Angelic Skirmisher")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    eng.state.active_player_index = 1
    eng.state.internal_turn.player_id = "p2"
    step(eng, "begin_combat", "p2")
    answer(eng, pick_label("first strike"))
    eng.recompute_continuous_effects()
    assert "first_strike" in bear.granted_keywords


# -- Preacher of the Schism -----------------------------------------------------------------------------------------------

def _preacher(my_life, their_life):
    eng = game()
    preacher = card(eng, "Preacher of the Schism")
    stack_library(eng, "p1", filler(eng, "Top", "Sorcery", zone=Zone.LIBRARY))
    eng.state.player_by_id("p1").life = my_life
    eng.state.player_by_id("p2").life = their_life
    hand = len(eng.state.player_by_id("p1").hand)
    attack(eng, [preacher])
    return eng, hand


def test_preacher_of_the_schism_draws_and_loses_life_when_you_have_the_most_life():
    eng, hand = _preacher(20, 10)
    assert len(eng.state.player_by_id("p1").hand) == hand + 1
    assert _life(eng) == 19


def test_preacher_of_the_schism_draws_when_tied_for_most_life():
    eng, hand = _preacher(15, 15)
    assert len(eng.state.player_by_id("p1").hand) == hand + 1
    assert _life(eng) == 14


def test_preacher_of_the_schism_does_nothing_extra_when_an_opponent_has_more_life():
    eng, hand = _preacher(10, 15)
    assert len(eng.state.player_by_id("p1").hand) == hand
    assert _life(eng) == 10


# -- Reluctant Role Model -------------------------------------------------------------------------------------------------

def _model_second_main(tapped, pick):
    eng = game()
    model = card(eng, "Reluctant Role Model")
    model.tapped = tapped
    step(eng, "main2")
    if eng.state.pending_choice is not None:
        assert [o["label"] for o in eng.state.pending_choice["options"]] == ["flying", "lifelink", "+1/+1"]
        answer(eng, pick_label(pick))
    return model


def test_reluctant_role_model_tapped_puts_the_chosen_counter_on_itself():
    model = _model_second_main(True, "flying")
    assert model.counters.get("flying") == 1 and not model.counters.get("+1/+1")


def test_reluctant_role_model_tapped_can_choose_a_plus_one_counter():
    model = _model_second_main(True, "+1/+1")
    assert model.counters.get("+1/+1") == 1 and not model.counters.get("flying")


def test_reluctant_role_model_untapped_gets_no_counter():
    model = _model_second_main(False, "flying")
    assert not model.counters


# -- Song of Freyalise ----------------------------------------------------------------------------------------------------

def _mana_options(eng, obj):
    from mtg_analyzer.game import mana_abilities
    return mana_abilities.mana_abilities_for(obj, eng.state)


def test_song_of_freyalise_chapter_one_gives_only_the_creatures_you_had_a_mana_ability():
    eng = game()
    early = filler(eng, "Early", "Creature — Bear", power=1, toughness=1)
    foe = filler(eng, "Foe", "Creature — Bear", player="p2", power=1, toughness=1)
    put_on_battlefield(eng, "Song of Freyalise")
    answer(eng)
    eng.recompute_continuous_effects()
    late = filler(eng, "Late", "Creature — Bear", power=1, toughness=1)
    eng.recompute_continuous_effects()
    assert _mana_options(eng, early)
    assert not _mana_options(eng, late)  # RULE 611.2c: not in the group when the chapter resolved
    assert not _mana_options(eng, foe)


# -- Grim Reaper's Sprint -------------------------------------------------------------------------------------------------

def test_grim_reapers_sprint_untaps_your_creatures_and_adds_a_combat_in_your_main_phase():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    mine.tapped = theirs.tapped = True
    main_phase(eng)
    put_on_battlefield(eng, "Grim Reaper's Sprint")
    assert not mine.tapped and theirs.tapped
    assert len(eng.state.pending_extra_combats) == 1


def test_grim_reapers_sprint_outside_a_main_phase_only_untaps():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    mine.tapped = True
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    put_on_battlefield(eng, "Grim Reaper's Sprint")
    assert not mine.tapped
    assert not eng.state.pending_extra_combats


# -- Serpent of Yawning Depths --------------------------------------------------------------------------------------------

def _can_block(eng, blocker, attacker):
    from mtg_analyzer.game import combat
    return combat.blocker_allowed(attacker, blocker, eng.state)  # RULE 509.1b


def test_serpent_of_yawning_depths_limits_blockers_for_the_listed_types_you_control():
    eng = game()
    card(eng, "Serpent of Yawning Depths")
    kraken = filler(eng, "Kraken Pal", "Creature — Kraken", power=2, toughness=2)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    octopus = filler(eng, "Octopus Blocker", "Creature — Octopus", player="p2", power=1, toughness=1)
    bear_blocker = filler(eng, "Bear Blocker", "Creature — Bear", player="p2", power=1, toughness=1)
    eng.recompute_continuous_effects()
    assert _can_block(eng, octopus, kraken) and not _can_block(eng, bear_blocker, kraken)
    assert _can_block(eng, bear_blocker, bear)  # a Bear is not one of the listed types


def test_serpent_of_yawning_depths_itself_is_covered_and_opponents_creatures_are_not():
    eng = game()
    serpent = card(eng, "Serpent of Yawning Depths")
    foe_kraken = filler(eng, "Foe Kraken", "Creature — Kraken", player="p2", power=2, toughness=2)
    mine_bear = filler(eng, "Bear Blocker", "Creature — Bear", power=1, toughness=1)
    leviathan = filler(eng, "Leviathan Blocker", "Creature — Leviathan", power=1, toughness=1)
    eng.recompute_continuous_effects()
    assert _can_block(eng, mine_bear, foe_kraken)  # the restriction only covers creatures its controller controls
    assert _can_block(eng, leviathan, serpent) and not _can_block(eng, mine_bear, serpent)


# -- Bramble Sovereign ----------------------------------------------------------------------------------------------------

def _sovereign_board():
    eng = game()
    card(eng, "Bramble Sovereign")
    return eng


def _bears(eng, player):
    return [o for o in eng.state.battlefield if o.name == "Grizzly Bears" and o.controller_id == player]


def test_bramble_sovereign_paid_copy_goes_to_the_entering_creatures_controller():
    eng = _sovereign_board()
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    put_on_battlefield(eng, "Grizzly Bears", "p2")
    answer(eng, pick_label("Yes", "Ja", "pay", "Pay"))
    answer(eng)
    assert len(_bears(eng, "p2")) == 2 and not _bears(eng, "p1")
    assert sum(1 for o in _bears(eng, "p2") if o.is_token) == 1


def test_bramble_sovereign_declined_payment_makes_no_copy():
    eng = _sovereign_board()
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    put_on_battlefield(eng, "Grizzly Bears")
    answer(eng, lambda c: "decline")
    assert len(_bears(eng, "p1")) == 1


def test_bramble_sovereign_ignores_a_token_entering():
    eng = _sovereign_board()
    bear = card(eng, "Grizzly Bears")
    bear.is_token = True
    enter(eng, bear)
    assert eng.state.pending_choice is None


# -- Prishe's Wanderings --------------------------------------------------------------------------------------------------

def test_prishes_wanderings_fetches_a_tapped_land_then_counters_a_creature_you_control():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    cast(eng, card(eng, "Prishe's Wanderings", zone=Zone.HAND))
    answer(eng)
    lands = [o for o in eng.state.battlefield if o.name == "Forest"]
    assert len(lands) == 1 and lands[0].tapped
    assert bear.counters.get("+1/+1") == 1


def test_prishes_wanderings_counter_trigger_still_happens_when_the_search_finds_nothing():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    eng.state.player_by_id("p1").library[:] = []
    cast(eng, card(eng, "Prishe's Wanderings", zone=Zone.HAND))
    answer(eng)
    assert bear.counters.get("+1/+1") == 1


# -- Flood of Tears -------------------------------------------------------------------------------------------------------

FLOOD_THRESHOLD = 4  # printed "four or more nontoken permanents you control"


def _flood(own_nontoken, own_tokens=0, theirs=1):
    eng = game()
    mine = [filler(eng, f"Mine{i}", "Artifact") for i in range(own_nontoken)]
    for i in range(own_tokens):
        filler(eng, f"Token{i}", "Token Creature — Spirit", power=1, toughness=1).is_token = True
    foes = [filler(eng, f"Foe{i}", "Creature — Bear", player="p2", power=1, toughness=1) for i in range(theirs)]
    land = card(eng, "Forest")
    prize = filler(eng, "Prize", "Artifact", zone=Zone.HAND)
    cast(eng, card(eng, "Flood of Tears", zone=Zone.HAND))
    return eng, mine, foes, land, prize


def test_flood_of_tears_bounces_every_nonland_permanent_and_leaves_lands():
    eng, mine, foes, land, prize = _flood(FLOOD_THRESHOLD - 1)
    answer(eng)
    assert all(o.zone == Zone.HAND for o in mine + foes)
    assert land.zone == Zone.BATTLEFIELD
    assert prize.zone == Zone.HAND  # three nontoken permanents of yours: no free permanent


def test_flood_of_tears_four_nontoken_permanents_lets_you_put_a_permanent_from_hand():
    eng, mine, foes, land, prize = _flood(FLOOD_THRESHOLD)
    answer(eng, pick_label("Prize"))
    assert prize.zone == Zone.BATTLEFIELD


def test_flood_of_tears_tokens_do_not_count_toward_the_four():
    eng, mine, foes, land, prize = _flood(FLOOD_THRESHOLD - 1, own_tokens=2)
    answer(eng)
    assert prize.zone == Zone.HAND


def test_flood_of_tears_opponents_permanents_do_not_count_toward_the_four():
    eng, mine, foes, land, prize = _flood(FLOOD_THRESHOLD - 1, theirs=3)
    answer(eng)
    assert prize.zone == Zone.HAND


# -- Pyre of Heroes -------------------------------------------------------------------------------------------------------

def _pyre(sacrificed_type="Creature — Elf Warrior", sacrificed_mv=2, library_cards=()):
    eng = game()
    pyre = card(eng, "Pyre of Heroes")
    victim = filler(eng, "Victim", sacrificed_type, mv=sacrificed_mv, power=1, toughness=1)
    top = []
    for name, type_line, mv in library_cards:
        body = {"power": 1, "toughness": 1} if "Creature" in type_line else {}
        top.append(filler(eng, name, type_line, mv=mv, zone=Zone.LIBRARY, **body))
    stack_library(eng, "p1", *top)
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 2})
    activate(eng, pyre)
    return eng, victim, {o.name: o for o in top}


def test_pyre_of_heroes_finds_a_card_sharing_a_type_with_one_more_mana_value():
    eng, victim, cards = _pyre(library_cards=[
        ("Right", "Creature — Elf Druid", 3), ("SameMv", "Creature — Elf Druid", 2),
        ("WrongType", "Creature — Goblin", 3), ("TooBig", "Creature — Warrior", 4)])
    answer(eng, pick_label("Right"))
    assert victim.zone == Zone.GRAVEYARD
    assert cards["Right"].zone == Zone.BATTLEFIELD
    assert all(cards[n].zone == Zone.LIBRARY for n in ("SameMv", "WrongType", "TooBig"))


def test_pyre_of_heroes_offers_only_the_matching_cards():
    eng, victim, cards = _pyre(library_cards=[
        ("Right", "Creature — Elf Druid", 3), ("WrongType", "Creature — Goblin", 3), ("Sorcery", "Sorcery", 3)])
    labels = [o["label"] for o in eng.state.pending_choice["options"]]
    assert any("Right" in l for l in labels)
    assert not any("WrongType" in l or "Sorcery" in l for l in labels)


def test_pyre_of_heroes_is_sorcery_speed():
    eng = game()
    pyre = card(eng, "Pyre of Heroes")
    victim = filler(eng, "Victim", "Creature — Elf", mv=1, power=1, toughness=1)
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 2})
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    try:
        eng.activate_ability(eng.state.player_by_id("p1"), pyre, 0)
    except ValueError:
        pass
    assert victim.zone == Zone.BATTLEFIELD and not pyre.tapped


# -- Everything Comes to Dust ---------------------------------------------------------------------------------------------

def test_everything_comes_to_dust_spares_creatures_sharing_a_type_with_a_convoker():
    eng = game()
    helpers = [filler(eng, "Elf Helper", "Creature — Elf Warrior", power=1, toughness=1),
               filler(eng, "Cleric Helper", "Creature — Human Cleric", power=1, toughness=1),
               filler(eng, "Wizard Helper", "Creature — Merfolk Wizard", power=1, toughness=1)]
    foe_human = filler(eng, "Foe Human", "Creature — Human Soldier", player="p2", power=1, toughness=1)
    foe_wizard = filler(eng, "Foe Wizard", "Creature — Dwarf Wizard", player="p2", power=1, toughness=1)
    foe_bear = filler(eng, "Foe Bear", "Creature — Bear", player="p2", power=1, toughness=1)
    foe_goblin = filler(eng, "Foe Goblin", "Creature — Goblin", player="p2", power=1, toughness=1)
    rock = filler(eng, "Rock", "Artifact")
    aura = filler(eng, "Aura", "Enchantment")
    land = card(eng, "Forest")
    spell = card(eng, "Everything Comes to Dust", zone=Zone.HAND)
    cast(eng, spell, pool={"W": 3, "C": 4}, help_pay=True)  # three generic short: the three creatures convoke
    assert all(h.tapped for h in helpers)
    assert spell.convoker_creature_types >= {"elf", "warrior", "human", "cleric", "merfolk", "wizard"}
    assert all(h.zone == Zone.BATTLEFIELD for h in helpers)
    assert foe_human.zone == Zone.BATTLEFIELD and foe_wizard.zone == Zone.BATTLEFIELD
    assert foe_bear.zone == Zone.EXILE and foe_goblin.zone == Zone.EXILE
    assert rock.zone == Zone.EXILE and aura.zone == Zone.EXILE
    assert land.zone == Zone.BATTLEFIELD


def test_everything_comes_to_dust_without_convokers_exiles_every_creature():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=1, toughness=1)
    cast(eng, card(eng, "Everything Comes to Dust", zone=Zone.HAND))
    assert bear.zone == Zone.EXILE


# -- Endless Evil ---------------------------------------------------------------------------------------------------------

def _endless_evil(host_type):
    eng = game()
    host = filler(eng, "Host", host_type, power=3, toughness=3)
    aura = card(eng, "Endless Evil")
    aura.attached_to = host.instance_id
    eng.recompute_continuous_effects()
    eng.rules.destroy(host)
    eng.resolve_until_stable()
    return eng, host, aura


def test_endless_evil_returns_to_hand_when_a_horror_host_dies():
    eng, host, aura = _endless_evil("Creature — Horror")
    assert host.zone == Zone.GRAVEYARD and aura.zone == Zone.HAND


def test_endless_evil_stays_in_the_graveyard_when_a_non_horror_dies():
    eng, host, aura = _endless_evil("Creature — Bear")
    assert host.zone == Zone.GRAVEYARD and aura.zone == Zone.GRAVEYARD


def test_endless_evil_upkeep_token_is_a_one_one_copy_of_the_host():
    eng = game()
    host = filler(eng, "Host", "Creature — Horror", power=3, toughness=3)
    aura = card(eng, "Endless Evil")
    aura.attached_to = host.instance_id
    eng.recompute_continuous_effects()
    step(eng, "upkeep")
    answer(eng)
    copies = [o for o in eng.state.battlefield if o.name == "Host" and o is not host]
    assert len(copies) == 1 and copies[0].is_token
    assert (copies[0].power, copies[0].toughness) == (1, 1)
