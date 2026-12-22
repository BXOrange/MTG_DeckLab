"""PAR-342 milestone 7: static and quoted grants, group statements and one-shot rider sentences, each executed on the real
engine with its real cached card.

RULE 611.2c (a group fixed on resolution), 611.2a (no stated duration), 613 (layers), 205.3m (creature types), 603.2 /
603.7a (turn-long triggers), 701.50 (connive), 508.4 (enters attacking), 107.3 (announced X).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    RICH, activate, answer, attack, card, cast, filler, game, main_phase, put_on_battlefield,
)


def _recompute(eng):
    eng.recompute_continuous_effects()


def test_heroic_reinforcements_pumps_and_hastens_the_tokens_it_just_made():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Elf", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=2, toughness=2)
    spell = card(eng, "Heroic Reinforcements", zone=Zone.HAND)
    cast(eng, spell)
    _recompute(eng)
    soldiers = [o for o in eng.state.battlefield if o.name == "Soldier"]
    assert len(soldiers) == 2
    assert all((s.power, s.toughness) == (2, 2) and combat.has(s, "haste") for s in soldiers)  # 1/1 +1/+1
    assert (mine.power, mine.toughness) == (3, 3) and combat.has(mine, "haste")
    assert (theirs.power, theirs.toughness) == (2, 2) and not combat.has(theirs, "haste")  # "creatures you control"


def test_chance_for_glory_gives_indestructible_for_good_to_the_creatures_there_as_it_resolves():
    # Official rulings 2018-10-05: only creatures you control as it resolves; they stay indestructible indefinitely.
    eng = game()
    before = filler(eng, "Before", "Creature — Elf", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=2, toughness=2)
    cast(eng, card(eng, "Chance for Glory", zone=Zone.HAND))
    after = filler(eng, "After", "Creature — Elf", power=2, toughness=2)
    _recompute(eng)
    assert combat.has(before, "indestructible")
    assert not combat.has(after, "indestructible") and not combat.has(theirs, "indestructible")
    eng._step_cleanup()  # RULE 514.2: no "until end of turn" here, so nothing ends
    eng.begin_turn()
    _recompute(eng)
    assert combat.has(before, "indestructible")


def test_assault_on_osgiliath_amasses_the_announced_x_then_hastens_goblins_and_orcs():
    eng = game()
    goblin = filler(eng, "Gob", "Creature — Goblin", power=1, toughness=1)
    elf = filler(eng, "Elf", "Creature — Elf", power=1, toughness=1)
    spell = card(eng, "Assault on Osgiliath", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, spell, x=3)
    eng.resolve_until_stable()
    _recompute(eng)
    army = [o for o in eng.state.battlefield if "Army" in o.card.type_line]
    assert len(army) == 1 and army[0].counters.get("+1/+1") == 3  # amass Orcs 3 (RULE 701.47a)
    assert combat.has(army[0], "double_strike") and combat.has(army[0], "haste")  # the Army is an Orc now
    assert combat.has(goblin, "double_strike") and combat.has(goblin, "haste")
    assert not combat.has(elf, "double_strike")


def test_assault_on_osgiliath_with_x_zero_still_makes_a_non_orc_army_an_orc_without_counters():
    # Official rulings 2023-06-16: with X = 0 and a non-Orc Army you put no counters, but it becomes an Orc.
    eng = game()
    zombie_army = filler(eng, "Army", "Creature — Zombie Army", power=0, toughness=1)
    spell = card(eng, "Assault on Osgiliath", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, spell, x=0)
    eng.resolve_until_stable()
    _recompute(eng)
    assert not zombie_army.counters.get("+1/+1")
    assert continuous.has_subtype(zombie_army, "Orc") and continuous.has_subtype(zombie_army, "Zombie")
    assert combat.has(zombie_army, "double_strike") and combat.has(zombie_army, "haste")


def test_paladin_danse_exiles_itself_to_protect_your_artifacts_and_humans():
    eng = game()
    danse = card(eng, "Paladin Danse, Steel Maverick")
    human = filler(eng, "Human", "Creature — Human Soldier", power=2, toughness=2)
    golem = filler(eng, "Golem", "Artifact Creature — Golem", power=2, toughness=2)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "TheirHuman", "Creature — Human", player="p2", power=2, toughness=2)
    activate(eng, danse, 0)
    _recompute(eng)
    assert danse.zone == Zone.EXILE  # the cost
    assert combat.has(human, "indestructible") and combat.has(golem, "indestructible")
    assert not combat.has(bear, "indestructible") and not combat.has(theirs, "indestructible")


def test_steel_plume_marshal_pumps_only_the_other_attacking_fliers():
    eng = game()
    marshal = card(eng, "Steel-Plume Marshal")
    flier = filler(eng, "Flier", "Creature — Bird", power=1, toughness=1, keywords=["Flying"])
    walker = filler(eng, "Walker", "Creature — Elf", power=1, toughness=1)
    idle = filler(eng, "Idle", "Creature — Bird", power=1, toughness=1, keywords=["Flying"])
    attack(eng, [marshal, flier, walker])
    _recompute(eng)
    assert (flier.power, flier.toughness) == (3, 3)
    assert (walker.power, walker.toughness) == (1, 1)
    assert (marshal.power, marshal.toughness) == (marshal.card.power, marshal.card.toughness)  # "other"
    assert (idle.power, idle.toughness) == (1, 1)  # not attacking


def test_nameless_inversion_shrinks_and_strips_the_creature_types_until_end_of_turn():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Elf Druid", player="p2", power=2, toughness=5)
    spell = card(eng, "Nameless Inversion", zone=Zone.HAND)
    cast(eng, spell, targets=[victim])
    _recompute(eng)
    assert (victim.power, victim.toughness) == (5, 2)  # +3/-3
    assert not continuous.has_subtype(victim, "Elf") and not continuous.has_subtype(victim, "Druid")
    assert victim.is_creature  # only the creature types go (RULE 205.3m)


def test_hunters_blowgun_has_deathtouch_on_your_turn_and_reach_otherwise():
    eng = game()
    blowgun = card(eng, "Hunter's Blowgun")
    host = filler(eng, "Host", "Creature — Elf", power=1, toughness=1)
    blowgun.attached_to = host.instance_id
    eng.state.active_player_index = 0
    _recompute(eng)
    assert combat.has(host, "deathtouch") and not combat.has(host, "reach")
    eng.state.active_player_index = 1
    _recompute(eng)
    assert combat.has(host, "reach") and not combat.has(host, "deathtouch")


def test_multiclass_baldric_grants_each_keyword_only_while_its_class_is_controlled():
    eng = game()
    baldric = card(eng, "Multiclass Baldric")
    host = filler(eng, "Host", "Creature — Elf", power=1, toughness=1)
    baldric.attached_to = host.instance_id
    _recompute(eng)
    assert not any(combat.has(host, k) for k in ("lifelink", "deathtouch", "haste", "flying"))
    rogue = filler(eng, "Rogue", "Creature — Human Rogue", power=1, toughness=1)
    wizard = filler(eng, "Wizard", "Creature — Human Wizard", power=1, toughness=1)
    _recompute(eng)
    assert combat.has(host, "deathtouch") and combat.has(host, "flying")
    assert not combat.has(host, "lifelink") and not combat.has(host, "haste")
    eng.state.battlefield.remove(wizard)
    _recompute(eng)
    assert not combat.has(host, "flying") and combat.has(host, "deathtouch")
    assert rogue.zone == Zone.BATTLEFIELD


def test_spider_man_no_more_makes_the_creature_a_1_1_citizen_with_only_defender():
    eng = game()
    aura = card(eng, "Spider-Man No More")
    dragon = filler(eng, "Dragon", "Creature — Dragon", player="p2", power=4, toughness=4, keywords=["Flying"])
    aura.attached_to = dragon.instance_id
    _recompute(eng)
    assert (dragon.power, dragon.toughness) == (1, 1)
    assert continuous.has_subtype(dragon, "Citizen") and not continuous.has_subtype(dragon, "Dragon")
    assert combat.has(dragon, "defender") and not combat.has(dragon, "flying")  # the grant outlives the removal


def test_curious_colossus_shrinks_the_opponents_creatures_there_as_it_enters():
    eng = game()
    flier = filler(eng, "Flier", "Creature — Bird", player="p2", power=3, toughness=3, keywords=["Flying"])
    mine = filler(eng, "Mine", "Creature — Elf", power=3, toughness=3, keywords=["Flying"])
    put_on_battlefield(eng, "Curious Colossus")
    answer(eng)
    _recompute(eng)
    assert (flier.power, flier.toughness) == (1, 1) and not combat.has(flier, "flying")
    assert continuous.has_subtype(flier, "Coward") and continuous.has_subtype(flier, "Bird")  # in addition
    assert (mine.power, mine.toughness) == (3, 3) and combat.has(mine, "flying")
    late = filler(eng, "Late", "Creature — Bird", player="p2", power=3, toughness=3)
    _recompute(eng)
    assert (late.power, late.toughness) == (3, 3)  # RULE 611.2c: only the creatures there as it resolved


def test_doorkeeper_thrull_silences_enters_triggers_of_artifacts_and_creatures():
    eng = game(library=10)
    p1 = eng.state.player_by_id("p1")
    drawn_before = len(p1.hand)
    put_on_battlefield(eng, "Elvish Visionary")  # "When ~ enters, draw a card."
    answer(eng)
    assert len(p1.hand) == drawn_before + 1
    card(eng, "Doorkeeper Thrull")
    before = len(p1.hand)
    put_on_battlefield(eng, "Elvish Visionary")
    answer(eng)
    assert len(p1.hand) == before  # no trigger


def test_baron_strucker_may_connive_another_villain_as_it_enters():
    eng = game(library=10)
    card(eng, "Baron Strucker, HYDRA Overlord")
    p1 = eng.state.player_by_id("p1")
    filler(eng, "Spare", "Creature", zone=Zone.HAND)
    library_before = len(p1.library)
    villain = filler(eng, "Goon", "Creature — Human Villain", power=1, toughness=1)
    from tests.support.deck_batch import enter
    enter(eng, villain)
    answer(eng)
    assert len(p1.library) == library_before - 1  # connived: drew one (then discarded one)


def test_shark_shredder_returns_a_creature_from_the_damaged_players_graveyard_tapped_and_attacking():
    eng = game()
    shredder = card(eng, "Shark Shredder, Killer Clone")
    dead = filler(eng, "Dead Bear", "Creature — Bear", player="p2", power=2, toughness=2, zone=Zone.GRAVEYARD)
    attack(eng, [shredder])
    eng.state.current_step = "combat_damage"
    eng._step_combat_damage()
    eng.rules.put_triggers_on_stack()
    eng.resolve_until_stable()
    answer(eng)
    assert dead.zone == Zone.BATTLEFIELD and dead.controller_id == "p1"
    assert dead.tapped and dead.attacking


def test_dont_move_destroys_tapped_creatures_and_then_every_creature_that_becomes_tapped_until_your_next_turn():
    eng = game()
    tapped = filler(eng, "Tapped", "Creature — Elf", power=2, toughness=2)
    untapped = filler(eng, "Untapped", "Creature — Elf", player="p2", power=2, toughness=2)
    eng.rules.set_tapped(tapped, True)
    cast(eng, card(eng, "Don't Move", zone=Zone.HAND))
    assert tapped.zone != Zone.BATTLEFIELD and untapped.zone == Zone.BATTLEFIELD
    eng.rules.set_tapped(untapped, True)
    eng.resolve_until_stable()
    assert untapped.zone != Zone.BATTLEFIELD  # destroyed as it became tapped
    # RULE 611.2b: the trigger lasts until the caster's next turn, which has not begun yet.
    eng.state.internal_turn.number = 1  # p1 is active; their next turn is two begin_turns away
    eng.begin_turn()
    later = filler(eng, "Later", "Creature — Elf", power=2, toughness=2)
    eng.rules.set_tapped(later, True)
    eng.resolve_until_stable()
    assert later.zone != Zone.BATTLEFIELD  # the opponent's turn: still active
    eng.begin_turn()
    after = filler(eng, "After", "Creature — Elf", power=2, toughness=2)
    eng.rules.set_tapped(after, True)
    eng.resolve_until_stable()
    assert after.zone == Zone.BATTLEFIELD  # the caster's next turn began: the trigger is gone


# -- side gains of the shared phrases ("that's a <type> or <type>" groups, "lose all creature types", amass X) -----------

def test_ego_erasure_is_modeled_now_the_type_loss_follows_the_targeted_player():
    # BUG-111: the grant carries the chosen player (`group_controller`), executed in test_bug111_112_type_group_scope.py.
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.parser.oracle.gate import parse_oracle
    from mtg_analyzer.services.card_database import CardDatabase as Db
    assert str(parse_oracle(Db(DB_PATH).get_card("Ego Erasure")).coverage) == "MODELED"


def test_finneas_puts_counters_on_each_other_token_or_rabbit_when_it_attacks():
    eng = game(library=10)
    finneas = card(eng, "Finneas, Ace Archer")
    rabbit = filler(eng, "Hare", "Creature — Rabbit", power=1, toughness=1)
    token = filler(eng, "Spirit", "Token Creature — Spirit", power=1, toughness=1)
    token.is_token = True
    bear = filler(eng, "Bear", "Creature — Bear", power=1, toughness=1)
    attack(eng, [finneas])
    answer(eng)
    assert rabbit.counters.get("+1/+1") == 1 and token.counters.get("+1/+1") == 1
    assert not bear.counters.get("+1/+1") and not finneas.counters.get("+1/+1")  # "each other"


def test_gray_harbor_merfolk_gets_plus_two_only_with_a_commander_that_is_a_creature_or_planeswalker():
    eng = game()
    merfolk = card(eng, "Gray Harbor Merfolk")
    base = merfolk.power
    _recompute(eng)
    assert merfolk.power == base
    commander = filler(eng, "Commander", "Legendary Creature — Elf", power=2, toughness=2)
    _recompute(eng)
    assert merfolk.power == base  # it is not the commander
    commander.is_commander = True
    _recompute(eng)
    assert merfolk.power == base + 2


def test_hollowhenge_overlord_makes_a_wolf_for_each_wolf_or_werewolf_at_upkeep():
    eng = game()
    card(eng, "Hollowhenge Overlord")
    filler(eng, "Wolf", "Creature — Wolf", power=2, toughness=2)
    filler(eng, "Were", "Creature — Human Werewolf", power=2, toughness=2)
    filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    from tests.support.deck_batch import step
    step(eng, "upkeep")
    answer(eng)
    wolves = [o for o in eng.state.battlefield if o.name == "Wolf" and o.is_token]
    assert len(wolves) == 3  # the Overlord is a Wolf itself, plus the Wolf and the Werewolf


def test_moonlight_hunt_has_each_wolf_and_werewolf_deal_damage_equal_to_its_power():
    eng = game()
    filler(eng, "Wolf", "Creature — Wolf", power=2, toughness=2)
    filler(eng, "Were", "Creature — Human Werewolf", power=3, toughness=3)
    filler(eng, "Bear", "Creature — Bear", power=4, toughness=4)
    victim = filler(eng, "Victim", "Creature — Giant", player="p2", power=1, toughness=9)
    cast(eng, card(eng, "Moonlight Hunt", zone=Zone.HAND), targets=[victim])
    assert victim.damage_marked == 5  # 2 + 3, the Bear is no Wolf


def test_pallid_mycoderm_pumps_each_fungus_and_saproling_after_a_saproling_is_sacrificed():
    eng = game()
    myco = card(eng, "Pallid Mycoderm")
    sap = filler(eng, "Sap", "Creature — Saproling", power=1, toughness=1)
    sap2 = filler(eng, "Sap2", "Creature — Saproling", power=1, toughness=1)
    bear = filler(eng, "Bear", "Creature — Bear", power=1, toughness=1)
    activate(eng, myco, 1)
    answer(eng)
    _recompute(eng)
    survivors = [o for o in (sap, sap2) if o.zone == Zone.BATTLEFIELD]
    assert len(survivors) == 1
    assert (survivors[0].power, survivors[0].toughness) == (2, 2)
    assert (bear.power, bear.toughness) == (1, 1)


def test_spirit_of_the_hunt_pumps_each_other_wolf_and_werewolf_as_it_enters():
    eng = game()
    wolf = filler(eng, "Wolf", "Creature — Wolf", power=2, toughness=2)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    put_on_battlefield(eng, "Spirit of the Hunt")
    answer(eng)
    _recompute(eng)
    assert (wolf.power, wolf.toughness) == (2, 5) and (bear.power, bear.toughness) == (2, 2)


def test_summons_of_saruman_amasses_orcs_x_and_mills_x_cards():
    eng = game(library=10)
    spell = card(eng, "Summons of Saruman", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    library_before = len(p1.library)
    eng.cast_spell(p1, spell, x=2)
    eng.resolve_until_stable()
    answer(eng)
    army = [o for o in eng.state.battlefield if "Army" in o.card.type_line]
    assert len(army) == 1 and army[0].counters.get("+1/+1") == 2
    assert len(p1.library) == library_before - 2
