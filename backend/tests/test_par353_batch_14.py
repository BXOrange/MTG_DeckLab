"""PAR-353 batch 14: hand-authored cards, each executed on the real engine with its real cached card.

RULE 603 (triggers), 608.2 (resolution), 702.52 (dredge), 726 (monarch).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    activate, answer, attack, card, cast, enter, filler, game, main_phase, pick_label, put_on_battlefield, stack_library, step,
)


def _hand(eng, pid="p1"):
    return eng.state.player_by_id(pid).hand


def _life(eng, pid):
    return eng.state.player_by_id(pid).life


# -- Court of Ardenvale ---------------------------------------------------------------------------------------------------

def _court_with_graveyard(monarch):
    eng = game()
    card(eng, "Court of Ardenvale")
    small = filler(eng, "Small Rock", "Artifact", mv=3, zone=Zone.GRAVEYARD)
    big = filler(eng, "Big Rock", "Artifact", mv=4, zone=Zone.GRAVEYARD)
    if monarch:
        eng.state.monarch_id = "p1"
    step(eng, "upkeep")
    answer(eng)
    return eng, small, big


def test_court_of_ardenvale_returns_a_small_permanent_card_to_hand_when_not_monarch():
    eng, small, big = _court_with_graveyard(False)
    assert small.zone == Zone.HAND and big.zone == Zone.GRAVEYARD


def test_court_of_ardenvale_returns_it_to_the_battlefield_instead_as_monarch():
    eng, small, big = _court_with_graveyard(True)
    assert small.zone == Zone.BATTLEFIELD and big.zone == Zone.GRAVEYARD


# -- Metalworker ----------------------------------------------------------------------------------------------------------

def test_metalworker_adds_two_colorless_for_each_revealed_artifact_card():
    eng = game()
    mw = card(eng, "Metalworker")
    for i in range(2):
        filler(eng, f"Gizmo {i}", "Artifact", zone=Zone.HAND)
    filler(eng, "Bear", "Creature — Bear", zone=Zone.HAND)
    activate(eng, mw, 0)
    answer(eng, lambda c: None)
    pool = eng.state.player_by_id("p1").mana_pool
    assert pool.total() == 4


# -- The Necrobloom -------------------------------------------------------------------------------------------------------

def test_necrobloom_gives_land_cards_in_your_graveyard_dredge_two():
    eng = game(library=10)
    nec = card(eng, "The Necrobloom")
    land = filler(eng, "Gy Land", "Land", zone=Zone.GRAVEYARD)
    spell = filler(eng, "Gy Spell", "Instant", zone=Zone.GRAVEYARD)
    theirs = filler(eng, "Their Land", "Land", player="p2", zone=Zone.GRAVEYARD)
    eng.recompute_continuous_effects()
    from mtg_analyzer.game.rules.draw_discard_mixin import _dredge_value
    assert _dredge_value(land) == 2 and _dredge_value(spell) is None and _dredge_value(theirs) is None
    nec.zone = Zone.GRAVEYARD
    eng.state.battlefield.remove(nec)
    eng.recompute_continuous_effects()
    assert _dredge_value(land) is None


def test_necrobloom_dredge_replaces_a_draw_milling_two():
    eng = game(library=10)
    card(eng, "The Necrobloom")
    land = filler(eng, "Gy Land", "Land", zone=Zone.GRAVEYARD)
    eng.recompute_continuous_effects()
    p1 = eng.state.player_by_id("p1")
    lib = len(p1.library)
    eng.rules.draw(p1, 1)
    answer(eng, pick_label("Dredge"))
    assert land.zone == Zone.HAND and len(p1.library) == lib - 2


# -- Sanctum of Eternity --------------------------------------------------------------------------------------------------

def test_sanctum_of_eternity_returns_only_a_commander_you_own_and_only_on_your_turn():
    eng = game()
    sanctum = card(eng, "Sanctum of Eternity")
    cmdr = filler(eng, "My Commander", "Legendary Creature — Elf", power=2, toughness=2)
    cmdr.is_commander = True
    other = filler(eng, "Not Commander", "Creature — Elf", power=2, toughness=2)
    theirs = filler(eng, "Their Commander", "Legendary Creature — Elf", player="p2", power=2, toughness=2)
    theirs.is_commander = True
    pool = eng.state.player_by_id("p1").mana_pool
    pool.add_many({"C": 2})
    main_phase(eng)
    for bad in (other, theirs):  # RULE 601.2c: not a commander you own, so not a legal target
        with pytest.raises(ValueError):
            eng.activate_ability(eng.state.player_by_id("p1"), sanctum, 0, targets=[bad])
    assert not sanctum.tapped
    eng.state.active_player_index = 1  # RULE 602.5b: "Activate only during your turn"
    with pytest.raises(ValueError):
        eng.activate_ability(eng.state.player_by_id("p1"), sanctum, 0, targets=[cmdr])
    eng.state.active_player_index = 0
    activate(eng, sanctum, 0, targets=[cmdr])
    assert cmdr.zone == Zone.HAND and other.zone == Zone.BATTLEFIELD and theirs.zone == Zone.BATTLEFIELD


# -- Hakbal of the Surging Soul -------------------------------------------------------------------------------------------

def _hakbal_attack(answer_pick):
    eng = game()
    hakbal = card(eng, "Hakbal of the Surging Soul")
    land = filler(eng, "Hand Land", "Land", zone=Zone.HAND)
    hand = len(_hand(eng))
    attack(eng, [hakbal])
    answer(eng, answer_pick)
    return eng, land, hand


def test_hakbal_attack_puts_a_land_from_hand_onto_the_battlefield_and_does_not_draw():
    eng, land, hand = _hakbal_attack(pick_label("Hand Land"))
    assert land.zone == Zone.BATTLEFIELD and len(_hand(eng)) == hand - 1


def test_hakbal_attack_draws_a_card_when_you_decline_the_land():
    eng, land, hand = _hakbal_attack(lambda c: "decline")
    assert land.zone == Zone.HAND and len(_hand(eng)) == hand + 1


def test_hakbal_attack_draws_a_card_when_there_is_no_land_in_hand():
    eng = game()
    hakbal = card(eng, "Hakbal of the Surging Soul")
    attack(eng, [hakbal])
    answer(eng)
    assert len(_hand(eng)) == 1


def test_hakbal_merfolk_explore_at_the_beginning_of_combat():
    eng = game()
    hakbal = card(eng, "Hakbal of the Surging Soul")
    stack_library(eng, "p1", filler(eng, "Top Spell", "Sorcery", zone=Zone.LIBRARY))
    step(eng, "begin_combat")
    answer(eng)
    assert hakbal.counters.get("+1/+1") == 1  # a nonland card on top: +1/+1 counter (RULE 701.44a)


# -- Skullwinder ----------------------------------------------------------------------------------------------------------

def test_skullwinder_returns_your_card_then_a_chosen_opponent_returns_a_card_from_their_graveyard():
    eng = game(players=3)
    mine = filler(eng, "My Dead", "Creature — Elf", zone=Zone.GRAVEYARD)
    other_mine = filler(eng, "My Other Dead", "Instant", zone=Zone.GRAVEYARD)
    p2_dead = filler(eng, "P2 Dead", "Sorcery", player="p2", zone=Zone.GRAVEYARD)
    p3_dead = filler(eng, "P3 Dead", "Creature — Elf", player="p3", zone=Zone.GRAVEYARD)
    skull = card(eng, "Skullwinder", zone=Zone.HAND)
    cast(eng, skull)
    answer(eng, pick_label("My Dead"), limit=1)  # the target of "return target card from your graveyard" (RULE 601.2c)
    assert mine.zone == Zone.HAND and other_mine.zone == Zone.GRAVEYARD
    answer(eng, lambda c: str(c["options"][-1]["id"]), limit=1)  # the last opponent is p3: you choose an opponent (RULE 608.2d), then that opponent picks from their own graveyard
    assert p3_dead.zone == Zone.HAND and p3_dead.controller_id == "p3"
    assert p2_dead.zone == Zone.GRAVEYARD and eng.state.player_by_id("p3").hand == [p3_dead]


def test_skullwinder_chosen_opponent_makes_the_pick_themselves():
    eng = game(players=2)
    filler(eng, "My Dead", "Creature — Elf", zone=Zone.GRAVEYARD)
    a = filler(eng, "Their A", "Sorcery", player="p2", zone=Zone.GRAVEYARD)
    b = filler(eng, "Their B", "Instant", player="p2", zone=Zone.GRAVEYARD)
    cast(eng, card(eng, "Skullwinder", zone=Zone.HAND))
    answer(eng, limit=1)  # the target; the only opponent is chosen automatically
    choice = eng.state.pending_choice
    assert choice is not None and choice["player_id"] == "p2"  # RULE 608.2d: that player chooses, not you
    answer(eng, pick_label("Their B"))
    assert b.zone == Zone.HAND and a.zone == Zone.GRAVEYARD


# -- Astarion's Thirst ----------------------------------------------------------------------------------------------------

def _commander(eng, name, power=2):
    obj = filler(eng, name, "Legendary Creature — Vampire", power=power, toughness=power)
    obj.is_commander = True
    return obj


def test_astarions_thirst_exiles_and_puts_counters_equal_to_its_power_on_the_commander():
    eng = game()
    cmdr = _commander(eng, "My Commander")
    plain = filler(eng, "Plain Bear", "Creature — Bear", power=2, toughness=2)
    victim = filler(eng, "Big Victim", "Creature — Troll", player="p2", power=5, toughness=5)
    cast(eng, card(eng, "Astarion's Thirst", zone=Zone.HAND), targets=[victim])
    answer(eng)
    assert victim.zone == Zone.EXILE
    assert cmdr.counters.get("+1/+1") == 5 and not plain.counters.get("+1/+1")


def test_astarions_thirst_with_two_commanders_lets_you_choose_and_with_none_only_exiles():
    eng = game()
    a, b = _commander(eng, "Partner A"), _commander(eng, "Partner B")
    victim = filler(eng, "Victim", "Creature — Troll", player="p2", power=3, toughness=3)
    cast(eng, card(eng, "Astarion's Thirst", zone=Zone.HAND), targets=[victim])
    answer(eng, pick_label("Partner B"))
    assert b.counters.get("+1/+1") == 3 and not a.counters.get("+1/+1")
    eng2 = game()
    plain = filler(eng2, "Plain Bear", "Creature — Bear", power=2, toughness=2)
    victim2 = filler(eng2, "Victim", "Creature — Troll", player="p2", power=3, toughness=3)
    cast(eng2, card(eng2, "Astarion's Thirst", zone=Zone.HAND), targets=[victim2])
    assert victim2.zone == Zone.EXILE and not plain.counters.get("+1/+1")


# -- Heirloom Blade -------------------------------------------------------------------------------------------------------

def _blade_fixture(types="Creature — Elf Warrior"):
    eng = game(library=0)
    blade = card(eng, "Heirloom Blade")
    wearer = filler(eng, "Wearer", types, power=1, toughness=1)
    blade.attached_to = wearer.instance_id
    eng.recompute_continuous_effects()
    return eng, blade, wearer


def _library_of(eng, *objs):
    stack_library(eng, "p1", *reversed(objs))  # the first listed ends up on top


def test_heirloom_blade_reveals_until_a_creature_sharing_a_type_and_bottoms_the_rest():
    eng, blade, wearer = _blade_fixture()
    assert (wearer.power, wearer.toughness) == (4, 2)  # equipped creature gets +3/+1
    spell = filler(eng, "Skipped Spell", "Sorcery", zone=Zone.LIBRARY)
    goblin = filler(eng, "Skipped Goblin", "Creature — Goblin", zone=Zone.LIBRARY)
    hit = filler(eng, "Hit Warrior", "Creature — Human Warrior", zone=Zone.LIBRARY)
    deeper = filler(eng, "Deeper Elf", "Creature — Elf", zone=Zone.LIBRARY)
    _library_of(eng, spell, goblin, hit, deeper)
    eng.rules.destroy(wearer)
    eng.resolve_until_stable()
    answer(eng)  # "you may": accept
    p1 = eng.state.player_by_id("p1")
    assert hit.zone == Zone.HAND  # a Warrior shares the Elf Warrior's type: the first creature that does
    assert deeper in p1.library  # never revealed: the dig stops at the hit
    assert wearer.zone == Zone.GRAVEYARD
    assert spell in p1.library[:2] and goblin in p1.library[:2]  # the revealed rest sits on the bottom (RULE 401.4)
    assert len(p1.library) == 3


def test_heirloom_blade_may_be_declined():
    eng, blade, wearer = _blade_fixture()
    hit = filler(eng, "Hit Warrior", "Creature — Human Warrior", zone=Zone.LIBRARY)
    _library_of(eng, hit)
    eng.rules.destroy(wearer)
    eng.resolve_until_stable()
    answer(eng, lambda c: "decline")
    assert hit.zone == Zone.LIBRARY


# -- Vohar, Vodalian Desecrator -------------------------------------------------------------------------------------------

def _vohar_loot(discard_label):
    eng = game()
    vohar = card(eng, "Vohar, Vodalian Desecrator")
    filler(eng, "Drawn Land", "Land", zone=Zone.LIBRARY)
    stack_library(eng, "p1", *[o for o in eng.state.player_by_id("p1").library if o.name == "Drawn Land"][:1])
    filler(eng, "Hand Spell", "Instant", zone=Zone.HAND)
    filler(eng, "Hand Bear", "Creature — Bear", zone=Zone.HAND)
    activate(eng, vohar, 0)
    answer(eng, pick_label(discard_label))
    return eng


def test_vohar_loot_drains_when_an_instant_or_sorcery_was_discarded():
    eng = _vohar_loot("Hand Spell")
    assert _life(eng, "p2") == 19 and _life(eng, "p1") == 21


def test_vohar_loot_does_not_drain_for_another_card_type():
    eng = _vohar_loot("Hand Bear")
    assert _life(eng, "p2") == 20 and _life(eng, "p1") == 20


# -- Karazikar, the Eye Tyrant --------------------------------------------------------------------------------------------

def _karazikar_attack(attacker_id, defender_id, players=3):
    eng = game(players=players, library=10)
    card(eng, "Karazikar, the Eye Tyrant")
    eng.state.active_player_index = int(attacker_id[1:]) - 1
    body = filler(eng, "Attacker", "Creature — Elf", player=attacker_id, power=1, toughness=1)
    state = eng.state
    state.current_phase, state.current_step = "combat", "declare_attackers"
    eng.declare_attackers(state.active_player, [{"attacker": body, "defender": state.player_by_id(defender_id)}])
    eng._fire_player_attacked_events()
    eng.resolve_until_stable()
    return eng


def test_karazikar_draws_and_drains_you_and_an_opponent_who_attacks_another_opponent():
    eng = _karazikar_attack("p2", "p3")
    answer(eng)
    assert len(_hand(eng, "p1")) == 1 and len(_hand(eng, "p2")) == 1 and not _hand(eng, "p3")
    assert _life(eng, "p1") == 19 and _life(eng, "p2") == 19 and _life(eng, "p3") == 20


def test_karazikar_ignores_an_opponent_attacking_you():
    eng = _karazikar_attack("p2", "p1")
    answer(eng)
    assert not _hand(eng, "p1") and not _hand(eng, "p2") and _life(eng, "p2") == 20


def test_karazikar_ignores_its_controller_attacking_an_opponent():
    # "Whenever an opponent attacks another one of your opponents": you are not an opponent (RULE 102.2), so your own
    # attack on an opponent does not draw. The group condition's ``"controller": "opponent"`` used to be ignored.
    eng = _karazikar_attack("p1", "p2")
    answer(eng)
    assert _life(eng, "p1") == 20 and _life(eng, "p2") == 20


# -- Curse of Verbosity ---------------------------------------------------------------------------------------------------

def _verbosity_attack(attacker_id, defender_id, cursed_id=None, players=3):
    eng = game(players=players, library=10)
    curse = card(eng, "Curse of Verbosity")
    curse.attached_to = cursed_id or defender_id  # enchant player (RULE 303.4)
    eng.state.active_player_index = int(attacker_id[1:]) - 1
    body = filler(eng, "Attacker", "Creature — Elf", player=attacker_id, power=1, toughness=1)
    state = eng.state
    state.current_phase, state.current_step = "combat", "declare_attackers"
    eng.declare_attackers(state.active_player, [{"attacker": body, "defender": state.player_by_id(defender_id)}])
    eng._fire_player_attacked_events()
    eng.resolve_until_stable()
    return eng


def test_curse_of_verbosity_draws_for_you_and_for_each_opponent_attacking_the_enchanted_player():
    eng = _verbosity_attack("p2", "p3")
    assert len(_hand(eng, "p1")) == 1 and len(_hand(eng, "p2")) == 1 and not _hand(eng, "p3")


def test_curse_of_verbosity_you_attacking_the_enchanted_player_draws_only_once():
    eng = _verbosity_attack("p1", "p3")
    assert len(_hand(eng, "p1")) == 1 and not _hand(eng, "p2")


def test_curse_of_verbosity_ignores_attacks_on_other_players():
    eng = _verbosity_attack("p3", "p2", cursed_id="p1")
    assert not _hand(eng, "p1") and not _hand(eng, "p3")


# -- Bucknard's Everfull Purse --------------------------------------------------------------------------------------------

def test_bucknards_purse_makes_one_to_four_treasures_and_passes_to_the_player_on_your_right():
    eng = game(players=3)
    purse = card(eng, "Bucknard's Everfull Purse")
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 1})
    activate(eng, purse, 0)
    treasures = [o for o in eng.state.battlefield if o.name == "Treasure" and o.controller_id == "p1"]
    assert 1 <= len(treasures) <= 4
    assert purse.controller_id == "p3"  # turn order p1, p2, p3 runs to the left: p3 sits on p1's right


def test_bucknards_purse_with_two_players_passes_to_the_other_player():
    eng = game(players=2)
    purse = card(eng, "Bucknard's Everfull Purse")
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 1})
    activate(eng, purse, 0)
    n = len([o for o in eng.state.battlefield if o.name == "Treasure"])
    assert 1 <= n <= 4 and purse.controller_id == "p2"


# -- Yes Man, Personal Securitron -----------------------------------------------------------------------------------------

def test_yes_man_hands_itself_to_an_opponent_you_draw_two_and_it_gets_a_quest_counter():
    eng = game(players=2)
    yes = card(eng, "Yes Man, Personal Securitron")
    activate(eng, yes, 0, targets=[eng.state.player_by_id("p2")])
    answer(eng)
    assert yes.controller_id == "p2"
    assert len(_hand(eng, "p1")) == 2 and not _hand(eng, "p2")  # you (the original controller) draw, not the new one
    assert yes.counters.get("quest") == 1


def test_yes_man_only_activates_on_your_own_turn():
    eng = game(players=2)
    yes = card(eng, "Yes Man, Personal Securitron")
    eng.state.active_player_index = 1
    with pytest.raises(ValueError):
        eng.activate_ability(eng.state.player_by_id("p1"), yes, 0, targets=[eng.state.player_by_id("p2")])


def test_yes_man_wild_card_gives_its_owner_a_tapped_soldier_for_each_quest_counter():
    eng = game(players=2)
    yes = card(eng, "Yes Man, Personal Securitron")
    yes.counters["quest"] = 2
    yes.controller_id = "p2"  # given away: the owner (p1), not the controller, creates the tokens (RULE 108.3)
    eng.rules.destroy(yes)
    eng.resolve_until_stable()
    soldiers = [o for o in eng.state.battlefield if o.name == "Soldier"]
    assert len(soldiers) == 2 and all(s.tapped and s.controller_id == "p1" for s in soldiers)


# -- Mjölnir, Hammer of Thor ----------------------------------------------------------------------------------------------

def _worthy(eng, name, types="Legendary Creature — God", colors=("R",), player="p1"):
    cost = "".join("{%s}" % c for c in colors)
    return filler(eng, name, types, player=player, power=2, toughness=4, mv=len(colors), mana_cost_string=cost)


def _mjolnir_index(eng, mjolnir):
    """The Equipment's equip ability (the other activated ability is the discard-from-hand sweep)."""
    return next(i for i, a in enumerate(mjolnir.activated_abilities) if "attach" in str(a.effects))


def test_mjolnir_enters_dealing_four_to_up_to_one_creature():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=9)
    cast(eng, card(eng, "Mjölnir, Hammer of Thor", zone=Zone.HAND))
    answer(eng, pick_label("Victim"))
    assert victim.damage_marked == 4


def test_mjolnir_equip_worthy_accepts_only_legendary_red_or_white_non_villains():
    eng = game()
    mj = card(eng, "Mjölnir, Hammer of Thor")
    idx = _mjolnir_index(eng, mj)
    thor = _worthy(eng, "Thor")
    white = _worthy(eng, "White Hero", colors=("W",))
    villain = _worthy(eng, "Villain Lord", "Legendary Creature — Villain", colors=("R",))
    plain = filler(eng, "Plain Red", "Creature — Goblin", power=1, toughness=1, mv=1, mana_cost_string="{R}")
    blue = _worthy(eng, "Blue Legend", colors=("U",))
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    for bad in (villain, plain, blue):
        p1.mana_pool.add_many({"C": 1})
        with pytest.raises(ValueError):
            eng.activate_ability(p1, mj, idx, targets=[bad])
    activate(eng, mj, idx, targets=[white])
    assert mj.attached_to == white.instance_id
    assert thor.instance_id != mj.attached_to


def test_mjolnir_doubles_all_damage_dealt_by_the_equipped_creature_only():
    eng = game()
    mj = card(eng, "Mjölnir, Hammer of Thor")
    wearer = _worthy(eng, "Wearer")
    other = _worthy(eng, "Other")
    mj.attached_to = wearer.instance_id
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=0, toughness=20)
    eng.rules.deal_damage(victim, 3, source=wearer)
    assert victim.damage_marked == 6
    eng.rules.deal_damage(victim, 3, source=other)
    assert victim.damage_marked == 9
    p2 = eng.state.player_by_id("p2")
    eng.rules.deal_damage(p2, 2, source=wearer)
    assert p2.life == 16


def test_mjolnir_can_be_discarded_from_hand_to_deal_two_to_each_creature():
    eng = game()
    mj = card(eng, "Mjölnir, Hammer of Thor", zone=Zone.HAND)
    a = filler(eng, "A", "Creature — Bear", power=1, toughness=5)
    b = filler(eng, "B", "Creature — Bear", player="p2", power=1, toughness=5)
    eng.state.player_by_id("p1").mana_pool.add_many({"R": 1, "C": 2})
    activate(eng, mj, 0)
    assert mj.zone == Zone.GRAVEYARD and a.damage_marked == 2 and b.damage_marked == 2


# -- Aboleth Spawn --------------------------------------------------------------------------------------------------------

def test_aboleth_spawn_copies_an_opponents_own_enters_trigger_but_not_yours():
    eng = game(library=10)
    card(eng, "Aboleth Spawn")
    eng.state.active_player_index = 1
    put_on_battlefield(eng, "Elvish Visionary", "p2")  # "When this creature enters, draw a card."
    answer(eng, limit=4)
    # RULE 707.10: the copy is controlled by Aboleth Spawn's controller, so p1 draws a card of their own
    assert len(_hand(eng, "p2")) == 1 and len(_hand(eng, "p1")) == 1


def test_aboleth_spawn_may_decline_and_ignores_its_controllers_own_creatures():
    eng = game(library=10)
    card(eng, "Aboleth Spawn")
    eng.state.active_player_index = 1
    put_on_battlefield(eng, "Elvish Visionary", "p2")
    answer(eng, lambda c: "decline", limit=1)
    answer(eng, limit=4)
    assert len(_hand(eng, "p2")) == 1 and not _hand(eng, "p1")
    put_on_battlefield(eng, "Elvish Visionary", "p1")
    assert eng.state.pending_choice is None or eng.state.pending_choice.get("player_id") == "p1"
    answer(eng, limit=4)
    assert len(_hand(eng, "p1")) == 1  # only its own original trigger: nothing was copied
