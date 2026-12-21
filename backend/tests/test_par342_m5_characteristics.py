"""PAR-342 milestone 5: popular cards whose open sentence is a static or quoted grant, a characteristic or type change,
a keyword-sharing group or a measured draw, each executed on the real engine with its real cached card.

RULE 205.1b / 205.3m (type changes), 613 (layers), 611.2c (a group fixed on resolution), 702.73 (changeling),
509.3 (blockers), 506.2 / 508.1b (the defending player), 107.1b (a negative draw is zero).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, attack, card, cast, filler, game, main_phase, step


def _recompute(eng):
    eng.recompute_continuous_effects()


def test_spider_ham_buffs_the_other_listed_animal_types_including_the_irregular_plural_mice():
    eng = game()
    ham = card(eng, "Spider-Ham, Peter Porker")
    mouse = filler(eng, "Mouse", "Creature — Mouse", power=1, toughness=1)
    wolf = filler(eng, "Wolf", "Creature — Wolf", power=2, toughness=2)
    bear = filler(eng, "Cub", "Creature — Bear", power=2, toughness=2)
    elf = filler(eng, "Elf", "Creature — Elf", power=2, toughness=2)
    theirs = filler(eng, "Their Mouse", "Creature — Mouse", player="p2", power=1, toughness=1)
    _recompute(eng)
    assert (mouse.power, wolf.power, bear.power) == (2, 3, 3)
    assert elf.power == 2 and theirs.power == 1  # not listed / not yours
    assert ham.power == ham.card.power and int(ham.power) == int(ham.card.power)  # "other": not itself


def test_radiant_destiny_buffs_the_chosen_type_and_adds_vigilance_only_with_the_citys_blessing():
    eng = game()
    destiny = card(eng, "Radiant Destiny")
    destiny.chosen_type = "Elf"
    elf = filler(eng, "Elf", "Creature — Elf", power=2, toughness=2)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    p1 = eng.state.player_by_id("p1")
    _recompute(eng)
    assert elf.power == 3 and bear.power == 2
    assert not combat.has(elf, "vigilance")
    p1.has_city_blessing = True
    _recompute(eng)
    assert combat.has(elf, "vigilance") and not combat.has(bear, "vigilance")


def test_lifecraft_engine_buffs_the_chosen_type_other_than_itself_and_every_vehicle_is_that_type():
    eng = game()
    engine_card = card(eng, "Lifecraft Engine")
    engine_card.chosen_type = "Goblin"
    goblin = filler(eng, "Goblin", "Creature — Goblin", power=1, toughness=1)
    other = filler(eng, "Cat", "Creature — Cat", power=1, toughness=1)
    vehicle = filler(eng, "Cart", "Artifact Creature — Vehicle", power=2, toughness=2)
    _recompute(eng)
    assert goblin.power == 2 and other.power == 1
    assert continuous.has_subtype(vehicle, "Goblin")  # "Vehicle creatures you control are the chosen type"


def test_don_andres_buffs_only_creatures_you_control_but_do_not_own_and_makes_them_pirates():
    eng = game()
    card(eng, "Don Andres, the Renegade")
    stolen = filler(eng, "Stolen", "Creature — Elf", player="p2", power=2, toughness=2)
    stolen.controller_id = "p1"
    mine = filler(eng, "Mine", "Creature — Elf", power=2, toughness=2)
    _recompute(eng)
    assert (stolen.power, stolen.toughness) == (4, 4)
    assert combat.has(stolen, "menace") and combat.has(stolen, "deathtouch")
    assert continuous.has_subtype(stolen, "Pirate") and continuous.has_subtype(stolen, "Elf")  # "in addition"
    assert mine.power == 2 and not combat.has(mine, "menace")


def test_tangletrove_kelp_makes_the_other_clues_6_6_plants_at_combat_and_keeps_their_abilities():
    eng = game()
    turn = eng.state.internal_turn.number
    kelp = card(eng, "Tangletrove Kelp")
    clue = filler(eng, "Clue", "Token Artifact — Clue")
    printed = (kelp.power, kelp.toughness)
    _recompute(eng)
    assert not clue.is_creature
    step(eng, "begin_combat")
    answer(eng)
    eng.resolve_until_stable()
    _recompute(eng)
    assert clue.is_creature and (clue.power, clue.toughness) == (6, 6)
    assert continuous.has_subtype(clue, "Plant") and continuous.has_subtype(clue, "Clue")
    assert (kelp.power, kelp.toughness) == printed  # "other clues": the Kelp is not buffed by its own ability
    for _ in range(40):  # RULE 514.2: "until end of turn" ends in the cleanup step
        if eng.state.internal_turn.number > turn:
            break
        eng.advance_step()
    _recompute(eng)
    assert not clue.is_creature and not continuous.has_subtype(clue, "Plant")


def test_xu_ifit_returns_a_creature_as_a_skeleton_with_no_abilities_so_its_enter_trigger_never_fires():
    # Official ruling 2025-07-25: the returned permanent loses its abilities before an enters trigger can trigger.
    eng = game(library=10)
    xu = card(eng, "Xu-Ifit, Osteoharmonist")
    visionary = card(eng, "Elvish Visionary", zone=Zone.GRAVEYARD)  # "When this creature enters, draw a card."
    p1 = eng.state.player_by_id("p1")
    hand_before = len(p1.hand)
    activate(eng, xu, 0, targets=[visionary])
    answer(eng)
    _recompute(eng)
    assert visionary.zone == Zone.BATTLEFIELD
    assert continuous.has_subtype(visionary, "Skeleton") and continuous.has_subtype(visionary, "Elf")
    assert getattr(visionary, "loses_all_abilities", False)
    assert len(p1.hand) == hand_before


def test_amoeboid_changeling_gives_every_creature_type_then_takes_them_all_away():
    eng = game()
    shifter = card(eng, "Amoeboid Changeling")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    activate(eng, shifter, 0, targets=[bear])
    _recompute(eng)
    assert continuous.has_subtype(bear, "Goblin") and continuous.has_subtype(bear, "Bear")
    shifter.tapped = False
    activate(eng, shifter, 1, targets=[bear])
    _recompute(eng)
    assert not continuous.has_subtype(bear, "Bear") and bear.is_creature  # still a creature, with no creature types


def test_idol_of_false_gods_is_a_0_0_creature_with_annihilator_only_with_eight_counters():
    eng = game()
    idol = card(eng, "Idol of False Gods")
    _recompute(eng)
    assert not idol.is_creature and not combat.has(idol, "annihilator")
    idol.counters["+1/+1"] = 8
    _recompute(eng)
    assert idol.is_creature and (idol.power, idol.toughness) == (8, 8) and combat.has(idol, "annihilator")
    idol.counters["+1/+1"] = 7
    _recompute(eng)
    assert not idol.is_creature


def test_iymrith_draws_the_shortfall_to_three_cards_and_nothing_when_the_hand_is_full():
    for hand_size, expected_draw in ((0, 1 + 2), (1, 1 + 1), (2, 1 + 0), (5, 1)):
        eng = game(library=20)
        iym = card(eng, "Iymrith, Desert Doom")
        p1 = eng.state.player_by_id("p1")
        for i in range(hand_size):
            filler(eng, f"Card {i}", "Creature", zone=Zone.HAND)
        before = len(p1.hand)
        attack(eng, [iym])
        eng.state.current_step = "combat_damage"
        eng._step_combat_damage()
        eng.rules.put_triggers_on_stack()
        eng.resolve_until_stable()
        answer(eng)
        assert len(p1.hand) - before == expected_draw, (hand_size, len(p1.hand) - before)


def test_silumgar_shrinks_only_the_defending_players_creatures_when_a_dragon_attacks():
    eng = game(players=3)
    silumgar = card(eng, "Silumgar, the Drifting Death")
    defender_a = filler(eng, "Defender", "Creature — Elf", player="p2", power=3, toughness=3)
    bystander = filler(eng, "Bystander", "Creature — Elf", player="p3", power=3, toughness=3)
    mine = filler(eng, "Mine", "Creature — Elf", power=3, toughness=3)
    attack(eng, [silumgar])
    _recompute(eng)
    shrunk = [o for o in (defender_a, bystander) if o.power == 2]
    assert len(shrunk) == 1 and mine.power == 3  # RULE 506.2: only the player it attacked; never "you"
    assert shrunk[0].controller_id == eng.legal_defenders_for(eng.state.active_player)[0]["id"]


def test_wand_of_the_worldsoul_gives_convoke_to_the_next_spell_only():
    eng = game()
    wand = card(eng, "Wand of the Worldsoul")
    first = card(eng, "Divination", zone=Zone.HAND)
    second = card(eng, "Divination", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    activate(eng, wand, 0)  # the {T} help-pay ability (the mana ability is not counted)
    assert [g.get("help_pay_keyword") for g in eng.state.next_spell_flash_grants] == ["convoke"]
    assert eng._help_pay_keyword(first) == "convoke"  # RULE 702.51a
    cast(eng, first, pool={"U": 1, "C": 2})
    assert not eng.state.next_spell_flash_grants or eng._help_pay_keyword(second) is None  # RULE 608.2: next spell only


def test_grimoire_of_the_dead_returns_every_creature_card_as_a_black_zombie():
    eng = game()
    grimoire = card(eng, "Grimoire of the Dead")
    grimoire.counters["study"] = 3
    mine = filler(eng, "Mine", "Creature — Elf", power=2, toughness=2, zone=Zone.GRAVEYARD)
    theirs = filler(eng, "Theirs", "Creature — Goblin", player="p2", power=1, toughness=1, zone=Zone.GRAVEYARD)
    land = filler(eng, "Plains", "Basic Land — Plains", zone=Zone.GRAVEYARD)
    activate(eng, grimoire, 1)
    answer(eng)
    _recompute(eng)
    assert grimoire.zone == Zone.GRAVEYARD  # sacrificed as a cost
    assert mine.zone == Zone.BATTLEFIELD and theirs.zone == Zone.BATTLEFIELD and land.zone == Zone.GRAVEYARD
    assert theirs.controller_id == "p1"
    for creature in (mine, theirs):
        assert continuous.has_subtype(creature, "Zombie") and "B" in creature.colors
    assert continuous.has_subtype(theirs, "Goblin")  # "in addition to its other types"


def test_grave_betrayal_returns_an_opponents_dead_creature_as_a_black_zombie_with_a_counter():
    eng = game()
    card(eng, "Grave Betrayal")
    victim = filler(eng, "Victim", "Creature — Elf", player="p2", power=2, toughness=2)
    eng.rules.destroy(victim) if hasattr(eng.rules, "destroy") else None
    eng.resolve_until_stable()
    assert victim.zone == Zone.GRAVEYARD
    step(eng, "end")
    answer(eng)
    _recompute(eng)
    assert victim.zone == Zone.BATTLEFIELD and victim.controller_id == "p1"
    assert victim.counters.get("+1/+1") == 1 and (victim.power, victim.toughness) == (3, 3)
    assert continuous.has_subtype(victim, "Zombie") and continuous.has_subtype(victim, "Elf") and "B" in victim.colors


def test_tinybones_draws_at_the_end_step_only_after_an_opponent_discarded_and_drains_empty_handed_opponents():
    eng = game(library=10)
    bones = card(eng, "Tinybones, Trinket Thief")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    step(eng, "end")
    assert not p1.hand  # no discard yet this turn
    filler(eng, "Spare", "Creature", player="p2", zone=Zone.HAND)
    eng.rules.discard(p2, 1)
    step(eng, "end")
    assert len(p1.hand) == 1 and p1.life == 19
    assert not p2.hand
    p1.mana_pool.add_many(RICH)
    activate(eng, bones, 0)
    assert p2.life == 10  # no cards in hand: loses 10


def test_an_unrelated_loss_of_all_abilities_does_not_cancel_an_enters_trigger_that_already_triggered():
    # RULE 113.7a / 603.3: a triggered ability exists independently of its source; only Xu-Ifit's own "has no abilities",
    # part of how the creature enters, stops the enters trigger from triggering at all.
    from mtg_analyzer.game.effects import EffectRegistry
    from mtg_analyzer.models.game.events import EventType, GameEvent

    eng = game(library=10)
    p1 = eng.state.player_by_id("p1")
    visionary = card(eng, "Elvish Visionary")  # "When this creature enters, draw a card."
    eng.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, controller_id="p1", instance_id=visionary.instance_id,
                                   object=visionary.name, object_types=sorted(visionary.type_words)))
    assert eng.rules.pending_triggers  # it has triggered
    loss = EffectRegistry.create("remove_all_abilities", {})
    loss.source, loss.affects, loss.object_ids = visionary, "objects", [visionary.instance_id]
    loss.timestamp = eng.state.next_timestamp()
    eng.state.floating_statics.append(loss)  # some other effect, applied before the trigger is put on the stack
    hand_before = len(p1.hand)
    eng.resolve_until_stable()
    answer(eng)
    _recompute(eng)
    assert visionary.loses_all_abilities
    assert len(p1.hand) == hand_before + 1
