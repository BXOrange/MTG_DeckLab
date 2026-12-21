"""PAR-342 milestone 9: conditional grants ("<subject> has/gets <keyword or P/T> as long as <condition>"), each executed on
the real engine with its real cached card, the condition true and false.

RULE 613.6 / 604.1 (a static whose gate is re-read on every recompute), 303.4 / 301.5 (an Aura's or Equipment's host),
508.1a (declared attackers), 706.6 (kept dice), 120.2 (noncombat damage), 122.1 (counter kinds), 701.27h (transformed
permanent), 702.11b (player hexproof), 601.2h (mana spent), 108.3 / 102.2 (ownership, one player's graveyard).
"""
from __future__ import annotations

from mtg_analyzer.game import combat
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, attack, card, cast, filler, game, main_phase

P2 = 1  # index of the second seat in `GameState.players`


def _recompute(eng):
    eng.recompute_continuous_effects()


def _attach(eng, source, host):
    source.attached_to = host.instance_id
    _recompute(eng)


def _pt(obj):
    return obj.power, obj.toughness


def _fill_graveyard(eng, player, count):
    for index in range(count):
        filler(eng, f"Dead{player}{index}", "Creature — Elf", player=player, power=1, toughness=1, zone=Zone.GRAVEYARD)


# -- Mythos of Nethroi: "if it's a creature or if {G}{W} was spent to cast this spell" ---------------------------------


def test_mythos_of_nethroi_destroys_a_creature_with_any_mana():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    cast(eng, card(eng, "Mythos of Nethroi", zone=Zone.HAND), pool={"B": 1, "C": 2}, targets=[bear])
    assert bear.zone == Zone.GRAVEYARD


def test_mythos_of_nethroi_destroys_a_noncreature_only_when_green_and_white_mana_was_spent():
    # Official ruling 2020-04-17: the check is made as the spell resolves, on the colors of mana actually spent.
    for pool, destroyed in (({"B": 1, "C": 2}, False), ({"B": 1, "W": 1, "C": 1}, False), ({"B": 1, "G": 1, "W": 1}, True)):
        eng = game()
        rock = filler(eng, "Rock", "Artifact", player="p2")
        cast(eng, card(eng, "Mythos of Nethroi", zone=Zone.HAND), pool=pool, targets=[rock])
        assert (rock.zone == Zone.GRAVEYARD) is destroyed, pool


# -- Auras and Equipment gated on their host or its controller -----------------------------------------------------------


def test_face_of_divinity_grants_first_strike_and_lifelink_only_while_another_aura_is_attached():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    face = card(eng, "Face of Divinity")
    _attach(eng, face, bear)
    assert _pt(bear) == (4, 4) and not combat.has(bear, "first strike") and not combat.has(bear, "lifelink")
    other = card(eng, "Favorable Destiny")
    _attach(eng, other, bear)
    assert combat.has(bear, "first strike") and combat.has(bear, "lifelink")  # RULE 303.4: "another" Aura, this one excluded
    other.attached_to = None
    _recompute(eng)
    assert not combat.has(bear, "first strike")


def test_favorable_destiny_gives_shroud_only_while_the_hosts_controller_controls_another_creature():
    eng = game()
    # The host belongs to the opponent, so "its controller" is p2, not the Aura's controller p1.
    host = filler(eng, "Host", "Creature — Bear", player="p2", power=2, toughness=2)
    aura = card(eng, "Favorable Destiny")
    _attach(eng, aura, host)
    assert not combat.has(host, "shroud")  # alone
    filler(eng, "MineBear", "Creature — Bear", power=1, toughness=1)  # p1's creature does not count
    _recompute(eng)
    assert not combat.has(host, "shroud")
    filler(eng, "TheirBear", "Creature — Bear", player="p2", power=1, toughness=1)
    _recompute(eng)
    assert combat.has(host, "shroud")


def test_predator_s_gambit_gives_intimidate_only_while_the_hosts_controller_controls_no_other_creature():
    eng = game()
    host = filler(eng, "Host", "Creature — Bear", player="p2", power=2, toughness=2)
    aura = card(eng, "Predator's Gambit")
    _attach(eng, aura, host)
    assert _pt(host) == (4, 3) and combat.has(host, "intimidate")
    filler(eng, "TheirBear", "Creature — Bear", player="p2", power=1, toughness=1)
    _recompute(eng)
    assert not combat.has(host, "intimidate") and _pt(host) == (4, 3)  # the pump stays, the keyword goes


def test_so_tiny_shrinks_by_two_until_the_hosts_controller_has_seven_cards_in_their_graveyard():
    # Official ruling 2019-10-04: it continuously checks the enchanted creature's controller's graveyard.
    eng = game()
    host = filler(eng, "Host", "Creature — Bear", player="p2", power=8, toughness=8)
    aura = card(eng, "So Tiny")
    _attach(eng, aura, host)
    assert _pt(host) == (6, 8)
    _fill_graveyard(eng, "p1", 7)  # the Aura's controller's graveyard does not count
    _recompute(eng)
    assert _pt(host) == (6, 8)
    _fill_graveyard(eng, "p2", 7)
    _recompute(eng)
    assert _pt(host) == (2, 8)  # -6/-0 instead of -2/-0, not -8/-0


def test_precipitous_drop_is_minus_two_until_its_controller_has_completed_a_dungeon():
    eng = game()
    host = filler(eng, "Host", "Creature — Bear", player="p2", power=8, toughness=8)
    aura = card(eng, "Precipitous Drop")
    _attach(eng, aura, host)
    assert _pt(host) == (6, 6)
    eng.state.player_by_id("p2").completed_dungeons.append("Tomb of Annihilation")  # the host's controller: does not count
    _recompute(eng)
    assert _pt(host) == (6, 6)
    eng.state.player_by_id("p1").completed_dungeons.append("Lost Mine of Phandelver")  # RULE 309.7: the Aura's controller
    _recompute(eng)
    assert _pt(host) == (3, 3)  # -5/-5 instead of -2/-2


def test_mind_carver_is_plus_one_until_an_opponent_has_eight_cards_in_their_graveyard():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    carver = card(eng, "Mind Carver")
    _attach(eng, carver, bear)
    assert _pt(bear) == (3, 2)
    _fill_graveyard(eng, "p1", 8)  # not an opponent's
    _recompute(eng)
    assert _pt(bear) == (3, 2)
    _fill_graveyard(eng, "p2", 8)
    _recompute(eng)
    assert _pt(bear) == (5, 3)  # +3/+1 instead of +1/+0


def test_bride_s_gown_adds_toughness_and_first_strike_only_with_groom_s_finery_attached_to_a_creature_you_control():
    # Official ruling 2021-11-19: "you" is the controller of the Equipment; the named Equipment must sit on a creature it controls.
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    other = filler(eng, "Other", "Creature — Bear", power=1, toughness=1)
    gown = card(eng, "Bride's Gown")
    _attach(eng, gown, bear)
    assert _pt(bear) == (4, 2) and not combat.has(bear, "first strike")
    finery = card(eng, "Groom's Finery")
    _attach(eng, finery, other)
    assert _pt(bear) == (4, 4) and combat.has(bear, "first strike")
    assert _pt(other) == (3, 3) and combat.has(other, "deathtouch")  # the sibling reads the Gown back
    # An opponent's creature carrying the Finery is not "a creature you control".
    their = filler(eng, "Their", "Creature — Bear", player="p2", power=1, toughness=1)
    finery.attached_to = their.instance_id
    _recompute(eng)
    assert _pt(bear) == (4, 2) and not combat.has(bear, "first strike")


def test_goblin_caves_pumps_goblins_only_while_the_enchanted_land_is_a_basic_mountain():
    eng = game()
    goblin = filler(eng, "Goblin", "Creature — Goblin", power=1, toughness=1)
    theirs = filler(eng, "TheirGoblin", "Creature — Goblin", player="p2", power=1, toughness=1)
    mountain = card(eng, "Mountain")
    forest = card(eng, "Forest")
    caves = card(eng, "Goblin Caves")
    _attach(eng, caves, forest)
    assert _pt(goblin) == (1, 1)
    _attach(eng, caves, mountain)
    assert _pt(goblin) == (1, 3) and _pt(theirs) == (1, 3)  # "Goblin creatures", every player's
    snow = filler(eng, "Snow-Covered Mountain", "Basic Snow Land — Mountain")
    _attach(eng, caves, snow)  # official ruling: works on a Snow-Covered Mountain
    assert _pt(goblin) == (1, 3)
    nonbasic = filler(eng, "Cave", "Land — Mountain")
    _attach(eng, caves, nonbasic)
    assert _pt(goblin) == (1, 1)


def test_goblin_shrine_gives_plus_one_power_with_a_basic_mountain():
    eng = game()
    goblin = filler(eng, "Goblin", "Creature — Goblin", power=1, toughness=1)
    mountain = card(eng, "Mountain")
    plains = card(eng, "Plains")
    shrine = card(eng, "Goblin Shrine")
    _attach(eng, shrine, plains)
    assert _pt(goblin) == (1, 1)
    _attach(eng, shrine, mountain)
    assert _pt(goblin) == (2, 1)


# -- Self statics gated on the board, the turn's history or its own state --------------------------------------------------


def test_pristine_angel_has_protection_from_artifacts_and_every_color_only_while_untapped():
    eng = game()
    angel = card(eng, "Pristine Angel")
    red = filler(eng, "RedBear", "Creature — Bear", player="p2", power=2, toughness=2, mana_cost_string="{R}")
    rock = filler(eng, "Rock", "Artifact", player="p2")
    _recompute(eng)
    assert combat.is_protected_from(angel, red) and combat.is_protected_from(angel, rock)
    angel.tapped = True
    _recompute(eng)
    assert not combat.is_protected_from(angel, red) and not combat.is_protected_from(angel, rock)


def test_tek_gets_one_bonus_per_basic_land_type_you_control():
    eng = game()
    tek = card(eng, "Tek")
    assert _pt(tek) == (2, 2) and not combat.has(tek, "flying")
    lands = ("Plains", "Island", "Swamp", "Mountain", "Forest")
    for land in lands:
        card(eng, land)
    _recompute(eng)
    assert _pt(tek) == (4, 4)  # Plains +0/+2, Swamp +2/+0
    assert all(combat.has(tek, kw) for kw in ("flying", "first strike", "trample"))
    # Only the opponent's lands: nothing applies.
    eng2 = game()
    tek2 = card(eng2, "Tek")
    for land in lands:
        card(eng2, land, player="p2")
    _recompute(eng2)
    assert _pt(tek2) == (2, 2) and not combat.has(tek2, "flying") and not combat.has(tek2, "trample")


def test_tribal_golem_gets_each_keyword_from_its_own_creature_type_and_regenerate_from_a_zombie():
    eng = game()
    golem = card(eng, "Tribal Golem")
    assert not any(combat.has(golem, kw) for kw in ("trample", "haste", "first strike", "flying"))
    filler(eng, "Beast", "Creature — Beast", power=1, toughness=1)
    filler(eng, "Wizard", "Creature — Wizard", power=1, toughness=1)
    filler(eng, "TheirGoblin", "Creature — Goblin", player="p2", power=1, toughness=1)  # not yours
    _recompute(eng)
    assert combat.has(golem, "trample") and combat.has(golem, "flying")
    assert not combat.has(golem, "haste") and not combat.has(golem, "first strike")
    assert not golem.granted_activated_abilities
    filler(eng, "Zombie", "Creature — Zombie", power=1, toughness=1)
    _recompute(eng)
    assert len(golem.granted_activated_abilities) == 1


def test_manor_gargoyle_is_indestructible_only_while_it_has_defender_and_can_lose_it():
    # Official ruling 2013-07-01: lethal damage stays marked; losing indestructible afterwards destroys it.
    eng = game()
    gargoyle = card(eng, "Manor Gargoyle")
    _recompute(eng)
    assert combat.has(gargoyle, "indestructible")
    from tests.support.deck_batch import activate
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 1})
    activate(eng, gargoyle, 0)
    _recompute(eng)
    assert combat.has(gargoyle, "flying") and not combat.has(gargoyle, "defender") and not combat.has(gargoyle, "indestructible")


def test_liu_bei_gets_plus_two_with_either_named_permanent_you_control():
    eng = game()
    liu = card(eng, "Liu Bei, Lord of Shu")
    assert _pt(liu) == (2, 4)
    filler(eng, "Guan Yu, Sainted Warrior", "Legendary Creature — Human Soldier", player="p2", power=1, toughness=1)
    _recompute(eng)
    assert _pt(liu) == (2, 4)  # an opponent's copy does not count
    filler(eng, "Zhang Fei, Fierce Warrior", "Legendary Creature — Human Soldier", power=1, toughness=1)
    _recompute(eng)
    assert _pt(liu) == (4, 6)


def test_tenacious_hunter_reads_a_minus_one_counter_on_any_players_creature():
    # Official ruling 2017-07-14: a creature with a -1/-1 counter controlled by any player satisfies the ability.
    eng = game()
    hunter = card(eng, "Tenacious Hunter")
    bear = filler(eng, "Bear", "Creature — Bear", player="p2", power=3, toughness=3)
    assert not combat.has(hunter, "deathtouch")
    bear.counters["-1/-1"] = 1
    _recompute(eng)
    assert combat.has(hunter, "vigilance") and combat.has(hunter, "deathtouch")
    bear.counters.clear()
    bear.counters["+1/+1"] = 1  # a different counter kind does not satisfy it
    _recompute(eng)
    assert not combat.has(hunter, "deathtouch")


def test_swimmer_in_nightmares_needs_ten_cards_in_one_graveyard_not_ten_in_total():
    # Official ruling 2020-01-24: +3/+0 once, however many graveyards qualify.
    eng = game()
    swimmer = card(eng, "Swimmer in Nightmares")
    _fill_graveyard(eng, "p1", 6)
    _fill_graveyard(eng, "p2", 6)
    _recompute(eng)
    assert _pt(swimmer) == (1, 4)  # twelve cards in all, but no single graveyard has ten
    _fill_graveyard(eng, "p2", 4)
    _recompute(eng)
    assert _pt(swimmer) == (4, 4)
    _fill_graveyard(eng, "p1", 4)
    _recompute(eng)
    assert _pt(swimmer) == (4, 4)


def test_warden_of_the_beyond_needs_a_card_an_opponent_owns_in_exile():
    # Official ruling 2014-07-18: never more than +2/+2.
    eng = game()
    warden = card(eng, "Warden of the Beyond")
    mine = filler(eng, "MyExiled", "Creature — Elf", power=1, toughness=1, zone=Zone.EXILE)
    _recompute(eng)
    assert _pt(warden) == (2, 2)  # your own exiled card does not count
    theirs = filler(eng, "TheirExiled", "Creature — Elf", player="p2", power=1, toughness=1, zone=Zone.EXILE)
    filler(eng, "TheirExiled2", "Creature — Elf", player="p2", power=1, toughness=1, zone=Zone.EXILE)
    _recompute(eng)
    assert _pt(warden) == (4, 4) and mine.zone == Zone.EXILE and theirs.zone == Zone.EXILE


def test_hundred_battle_veteran_counts_kinds_of_counters_among_your_creatures():
    eng = game()
    veteran = card(eng, "Hundred-Battle Veteran")
    other = filler(eng, "Other", "Creature — Elf", power=1, toughness=1)
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=1, toughness=1)
    veteran.counters["+1/+1"] = 1
    other.counters["+1/+1"] = 2  # the same kind twice is one kind
    theirs.counters["flying"] = 1  # an opponent's creature does not count
    _recompute(eng)
    assert _pt(veteran) == (4 + 1 + 0, 2 + 1)  # +1/+1 counter only; two kinds at most
    other.counters["shield"] = 1
    veteran.counters["stun"] = 1
    _recompute(eng)
    assert _pt(veteran) == (4 + 1 + 2, 2 + 1 + 4)  # three kinds: +2/+4 on top of the counter


def test_champion_s_drake_needs_a_creature_with_three_or_more_level_counters():
    eng = game()
    drake = card(eng, "Champion's Drake")
    leveler = filler(eng, "Leveler", "Creature — Elf", power=1, toughness=1)
    leveler.counters["level"] = 2
    _recompute(eng)
    assert _pt(drake) == (1, 1)
    leveler.counters["level"] = 3
    _recompute(eng)
    assert _pt(drake) == (4, 4)
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=1, toughness=1)
    leveler.counters["level"] = 0
    theirs.counters["level"] = 5  # "you control" -- an opponent's leveler does not count
    _recompute(eng)
    assert _pt(drake) == (1, 1)


def test_rampaging_cyclops_loses_two_power_only_with_two_or_more_blockers():
    # Official ruling 2018-04-27: it stops as soon as only one blocker remains.
    eng = game()
    cyclops = card(eng, "Rampaging Cyclops")
    one = filler(eng, "BlockerA", "Creature — Elf", player="p2", power=1, toughness=1)
    two = filler(eng, "BlockerB", "Creature — Elf", player="p2", power=1, toughness=1)
    cyclops.blocked_by = [one.instance_id]
    _recompute(eng)
    assert _pt(cyclops) == (4, 4)
    cyclops.blocked_by = [one.instance_id, two.instance_id]
    _recompute(eng)
    assert _pt(cyclops) == (2, 4)
    cyclops.blocked_by = [two.instance_id]
    _recompute(eng)
    assert _pt(cyclops) == (4, 4)


def test_oculus_whelp_grants_its_death_draw_only_while_you_control_a_transformed_permanent():
    # Official ruling 2023-04-14: a transformed permanent is a double-faced permanent with its back face up.
    eng = game()
    whelp = card(eng, "Oculus Whelp")
    plain = filler(eng, "Plain", "Creature — Elf", power=1, toughness=1)
    _recompute(eng)
    assert not whelp.granted_triggered_abilities
    plain.transformed = True
    _recompute(eng)
    assert len(whelp.granted_triggered_abilities) == 1
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=1, toughness=1)
    plain.transformed = False
    theirs.transformed = True  # "you control"
    _recompute(eng)
    assert not whelp.granted_triggered_abilities


def test_darkblade_agent_gets_deathtouch_and_the_draw_trigger_after_you_surveil():
    eng = game()
    agent = card(eng, "Darkblade Agent")
    _recompute(eng)
    assert not combat.has(agent, "deathtouch") and not agent.granted_triggered_abilities
    eng.state.fire_event(GameEvent(EventType.SURVEIL, player_id="p2", controller_id="p2"))
    _recompute(eng)
    assert not combat.has(agent, "deathtouch")  # an opponent's surveil does not count
    eng.state.fire_event(GameEvent(EventType.SURVEIL, player_id="p1", controller_id="p1"))
    _recompute(eng)
    assert combat.has(agent, "deathtouch") and len(agent.granted_triggered_abilities) == 1


def test_the_space_family_goblinson_has_trample_after_the_third_die_rolled_this_turn():
    # Official rulings 2022-10-07: a reroll or an ignored die is not an extra roll; each die of a multi-die roll counts.
    eng = game()
    goblinson = card(eng, "The Space Family Goblinson")
    for _ in range(2):
        eng.rules.roll_die(eng.state.player_by_id("p1"), 6)
    _recompute(eng)
    assert not combat.has(goblinson, "trample")
    eng.rules.roll_die(eng.state.player_by_id("p1"), 6)
    _recompute(eng)
    assert combat.has(goblinson, "trample")
    eng2 = game()
    other = card(eng2, "The Space Family Goblinson")
    for _ in range(3):
        eng2.rules.roll_die(eng2.state.player_by_id("p2"), 6)  # an opponent's rolls are not "you've rolled"
    _recompute(eng2)
    assert not combat.has(other, "trample")


def test_whiplash_wordsmith_flies_and_hastens_after_an_opponent_takes_noncombat_damage():
    eng = game()
    wordsmith = card(eng, "Whiplash Wordsmith // Vicious Verse")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    _recompute(eng)
    assert not combat.has(wordsmith, "flying")
    eng.rules.deal_damage(p1, 1, source=wordsmith)  # to yourself: not an opponent
    _recompute(eng)
    assert not combat.has(wordsmith, "flying")
    eng.rules.deal_damage(p2, 1, source=wordsmith, combat=True)  # combat damage is not noncombat
    _recompute(eng)
    assert not combat.has(wordsmith, "flying")
    eng.rules.deal_damage(p2, 1, source=wordsmith)
    _recompute(eng)
    assert combat.has(wordsmith, "flying") and combat.has(wordsmith, "haste")


def test_deepway_navigator_pumps_merfolk_after_three_merfolk_attacked():
    eng = game()
    navigator = card(eng, "Deepway Navigator")
    merfolk = [filler(eng, f"Merfolk{i}", "Creature — Merfolk", power=1, toughness=1) for i in range(3)]
    bear = filler(eng, "Bear", "Creature — Bear", power=1, toughness=1)
    _recompute(eng)
    assert _pt(merfolk[0]) == (1, 1)
    attack(eng, merfolk[:2] + [bear])  # two Merfolk and a Bear
    _recompute(eng)
    assert _pt(merfolk[0]) == (1, 1)
    attack(eng, [merfolk[2]])  # a third Merfolk, in a later declaration the same turn: three in all
    _recompute(eng)
    assert _pt(merfolk[0]) == (2, 1) and _pt(navigator) == (3, 2) and _pt(bear) == (1, 1)


def test_gruul_spellbreaker_and_its_controller_have_hexproof_during_your_turn_only():
    from mtg_analyzer.game.continuous import player_has_hexproof

    eng = game()
    spellbreaker = card(eng, "Gruul Spellbreaker")
    _recompute(eng)
    assert combat.has(spellbreaker, "hexproof") and player_has_hexproof(eng.state, "p1")
    assert not player_has_hexproof(eng.state, "p2")
    eng.state.active_player_index = P2
    _recompute(eng)
    assert not combat.has(spellbreaker, "hexproof") and not player_has_hexproof(eng.state, "p1")


def test_captain_america_gives_you_and_other_heroes_hexproof_only_with_a_shield_counter():
    from mtg_analyzer.game.continuous import player_has_hexproof

    eng = game()
    captain = card(eng, "Captain America, Super-Soldier")
    hero = filler(eng, "Hero", "Creature — Human Hero", power=1, toughness=1)
    bear = filler(eng, "Bear", "Creature — Bear", power=1, toughness=1)
    captain.counters["shield"] = 1
    _recompute(eng)
    assert player_has_hexproof(eng.state, "p1") and combat.has(hero, "hexproof")
    assert not combat.has(bear, "hexproof") and not combat.has(captain, "hexproof")  # "other Heroes"
    captain.counters.pop("shield")
    _recompute(eng)
    assert not player_has_hexproof(eng.state, "p1") and not combat.has(hero, "hexproof")
