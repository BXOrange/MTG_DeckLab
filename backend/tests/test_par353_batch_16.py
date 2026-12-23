"""PAR-353 batch 16: hand-authored cards, each executed on the real engine with its real cached card.

RULE 119.3 (life lost), 120.4a (excess damage), 106.4 (mana pool emptying), 608.2d (choosing on resolution).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    activate, answer, attack, card, cast, enter, filler, game, main_phase, pick_label, put_on_battlefield, stack_library, step,
)


def _p(eng, pid="p1"):
    return eng.state.player_by_id(pid)


# -- Children of Korlis ---------------------------------------------------------------------------------------------------

def test_children_of_korlis_gains_life_equal_to_life_lost_this_turn():
    eng = game()
    kid = card(eng, "Children of Korlis")
    eng.rules.lose_life(_p(eng), 4)
    before = _p(eng).life
    assert eng.state.life_lost_this_turn.get("p1", 0) == 4
    activate(eng, kid, 0)
    assert kid.zone == Zone.GRAVEYARD
    assert _p(eng).life == before + 4


# -- Horizon Stone --------------------------------------------------------------------------------------------------------

def test_horizon_stone_keeps_unspent_mana_as_colorless():
    eng = game()
    card(eng, "Horizon Stone")
    pool = _p(eng).mana_pool
    pool.add_many({"R": 2, "G": 1})
    eng.state.current_step = "main1"
    eng.advance_step()
    assert pool.total() == 3
    assert pool.to_dict().get("C") == 3 and not pool.to_dict().get("R")


# -- Bottle-Cap Blast -----------------------------------------------------------------------------------------------------

def _treasures(eng):
    return [o for o in eng.state.battlefield if o.name == "Treasure" and o.controller_id == "p1"]


def test_bottle_cap_blast_makes_tapped_treasures_for_excess_on_a_creature():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    bear.damage_marked = 1  # lethal is 1 more, so 5 damage is 4 excess (RULE 120.4a)
    blast = card(eng, "Bottle-Cap Blast", zone=Zone.HAND)
    cast(eng, blast, targets=[bear])
    ts = _treasures(eng)
    assert len(ts) == 4 and all(t.tapped for t in ts)


def test_bottle_cap_blast_counts_planeswalker_loyalty_and_ignores_players():
    eng = game()
    pw = filler(eng, "Walker", "Planeswalker", player="p2")
    pw.counters["loyalty"] = 3
    cast(eng, card(eng, "Bottle-Cap Blast", zone=Zone.HAND), targets=[pw])
    assert len(_treasures(eng)) == 2
    cast(eng, card(eng, "Bottle-Cap Blast", zone=Zone.HAND), targets=[_p(eng, "p2")])
    assert len(_treasures(eng)) == 2


# -- Sandstone Oracle -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("opp_hand, expected_draw", [(5, 3), (2, 0), (0, 0)])
def test_sandstone_oracle_draws_the_hand_size_difference(opp_hand, expected_draw):
    eng = game()
    for i in range(2):
        filler(eng, f"Mine {i}", zone=Zone.HAND)
    for i in range(opp_hand):
        filler(eng, f"Theirs {i}", player="p2", zone=Zone.HAND)
    put_on_battlefield(eng, "Sandstone Oracle")
    answer(eng)
    assert len(_p(eng).hand) == 2 + expected_draw


# -- Bag of Holding -------------------------------------------------------------------------------------------------------

def test_bag_of_holding_exiles_every_discard_and_returns_them_when_sacrificed():
    eng = game()
    bag = card(eng, "Bag of Holding")
    stack_library(eng, "p1", filler(eng, "Drawn", zone=Zone.LIBRARY))
    mine = filler(eng, "Mine", zone=Zone.HAND)
    eng.rules.discard_specific(mine)
    eng.resolve_until_stable()
    assert mine.zone == Zone.EXILE
    _p(eng).mana_pool.add_many({"C": 4})
    activate(eng, bag, 1)
    assert mine.zone == Zone.HAND and bag.zone == Zone.GRAVEYARD


# -- Flow State -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("graveyard, taken", [((), 1), (("Instant",), 1), (("Instant", "Sorcery"), 2)])
def test_flow_state_takes_two_only_with_an_instant_and_a_sorcery_in_the_graveyard(graveyard, taken):
    eng = game()
    for t in graveyard:
        filler(eng, f"Spell {t}", t, zone=Zone.GRAVEYARD)
    top = [filler(eng, f"Top {i}", zone=Zone.LIBRARY) for i in range(3)]
    stack_library(eng, "p1", *top)
    hand_before = len(_p(eng).hand)
    cast(eng, card(eng, "Flow State", zone=Zone.HAND))
    answer(eng)
    assert len(_p(eng).hand) - hand_before == taken
    # the rest went to the bottom of the library (all three were on top, so every unchosen one now sits at the bottom)
    lib = _p(eng).library
    unchosen = [o for o in top if o.zone == Zone.LIBRARY]
    assert len(unchosen) == 3 - taken and all(lib.index(o) < len(unchosen) for o in unchosen)  # index 0 is the bottom


# -- Mana Echoes ----------------------------------------------------------------------------------------------------------

def test_mana_echoes_adds_colorless_for_each_creature_sharing_a_type_with_the_entering_one():
    eng = game()
    card(eng, "Mana Echoes")
    filler(eng, "Goblin A", "Creature — Goblin Warrior", power=1, toughness=1)
    filler(eng, "Goblin B", "Creature — Goblin", power=1, toughness=1)
    filler(eng, "Elf", "Creature — Elf", power=1, toughness=1)
    filler(eng, "Their Goblin", "Creature — Goblin", power=1, toughness=1, player="p2")
    newcomer = filler(eng, "Goblin C", "Creature — Goblin Shaman", power=1, toughness=1)
    enter(eng, newcomer)
    answer(eng, lambda c: "do")
    assert _p(eng).mana_pool.to_dict().get("C") == 3  # A, B and the newcomer itself; not the Elf, not their Goblin


# -- Jenova, Ancient Calamity ---------------------------------------------------------------------------------------------

def _jenova_at_combat(target_name="Pal"):
    eng = game()
    jen = card(eng, "Jenova, Ancient Calamity")
    pal = filler(eng, target_name, "Creature — Bear", power=1, toughness=1)
    step(eng, "begin_combat")
    answer(eng, pick_label(target_name) if target_name else None)
    return eng, jen, pal


def test_jenova_puts_counters_equal_to_its_power_and_makes_the_creature_a_mutant():
    eng, jen, pal = _jenova_at_combat()
    assert pal.counters.get("+1/+1") == jen.power
    from mtg_analyzer.game.continuous import has_subtype
    assert has_subtype(pal, "mutant") and has_subtype(pal, "bear")  # in addition to its other types (RULE 205.1b)


def test_jenova_draws_when_a_mutant_you_control_dies_on_your_turn():
    eng, jen, pal = _jenova_at_combat()
    eng.recompute_continuous_effects()
    before = len(_p(eng).hand)
    power = pal.power
    assert power == 1 + jen.power
    eng.rules.destroy(pal)
    eng.resolve_until_stable()
    assert len(_p(eng).hand) - before == power


# -- Ob Nixilis, Unshackled -----------------------------------------------------------------------------------------------

def _search(eng, pid):
    from mtg_analyzer.models.game.events import EventType, GameEvent
    eng.state.fire_event(GameEvent(EventType.LIBRARY_SEARCHED, player_id=pid))
    eng.resolve_until_stable()


def test_ob_nixilis_makes_the_searching_opponent_sacrifice_and_lose_ten_life():
    eng = game()
    ob = card(eng, "Ob Nixilis, Unshackled", without=True)
    mine = filler(eng, "Mine", "Creature", power=1, toughness=1)
    theirs = [filler(eng, f"Theirs {i}", "Creature", player="p2", power=1, toughness=1) for i in range(2)]
    _search(eng, "p2")
    answer(eng, lambda c: str(c["options"][1]["id"]) if c.get("kind") != "trigger_target" and len(c.get("options") or []) > 1 else None)
    assert _p(eng, "p2").life == 10
    assert sum(1 for o in theirs if o.zone == Zone.BATTLEFIELD) == 1  # their sacrifice, their choice
    assert mine.zone == Zone.BATTLEFIELD and ob.zone == Zone.BATTLEFIELD


def test_ob_nixilis_ignores_its_controllers_own_searches():
    eng = game()
    card(eng, "Ob Nixilis, Unshackled", without=True)
    own = filler(eng, "Own", "Creature", power=1, toughness=1)
    _search(eng, "p1")
    assert _p(eng).life == 20 and own.zone == Zone.BATTLEFIELD


# -- Slippery Bogbonder ---------------------------------------------------------------------------------------------------

def test_slippery_bogbonder_gives_a_hexproof_counter_then_moves_chosen_counters_onto_it():
    eng = game()
    donor = filler(eng, "Donor", "Creature — Bear", power=1, toughness=1)
    donor.counters["+1/+1"] = 2
    donor.counters["shield"] = 1
    recipient = filler(eng, "Recipient", "Creature — Bear", power=1, toughness=1)
    foe = filler(eng, "Foe", "Creature — Bear", player="p2", power=1, toughness=1)
    foe.counters["+1/+1"] = 3  # not among creatures you control: never movable
    put_on_battlefield(eng, "Slippery Bogbonder")
    state = {"moved": False}

    def pick(c):
        if c.get("kind") == "trigger_target":
            return pick_label("Recipient")(c)
        if c.get("kind") == "group_counter_move":
            wanted = None if state["moved"] else next(
                (str(o["id"]) for o in c["options"] if "+1/+1: Donor" in str(o["label"])), None)
            state["moved"] = True
            return wanted or "done"
        return None

    answer(eng, pick)
    assert recipient.counters.get("hexproof") == 1
    assert recipient.counters.get("+1/+1") == 1  # the single counter the player moved before saying "done"
    assert donor.counters.get("+1/+1") == 1 and foe.counters.get("+1/+1") == 3


# -- Wild Ricochet --------------------------------------------------------------------------------------------------------

def test_wild_ricochet_retargets_the_spell_then_copies_it():
    eng = game()
    a = filler(eng, "Victim A", "Creature — Bear", player="p2", power=9, toughness=9)
    b = filler(eng, "Victim B", "Creature — Bear", player="p2", power=9, toughness=9)
    bolt = card(eng, "Lightning Bolt", zone=Zone.HAND)
    main_phase(eng)
    _p(eng).mana_pool.add_many({"R": 8, "C": 8})
    eng.cast_spell(_p(eng), bolt, targets=[a])  # left on the stack
    ricochet = card(eng, "Wild Ricochet", zone=Zone.HAND)
    eng.cast_spell(_p(eng), ricochet, targets=[bolt])
    eng.resolve_until_stable()
    asked = []

    def pick(c):
        labels = [str(o.get("label")) for o in c.get("options") or []]
        asked.append(labels)
        # first the original's new target (Victim B), then the copy's (back to Victim A)
        want = "Victim B" if len(asked) == 1 else "Victim A"
        return next((str(o["id"]) for o in c["options"] if want in str(o.get("label"))), None)

    answer(eng, pick, limit=20)
    eng.resolve_until_stable()
    assert (a.damage_marked, b.damage_marked) == (3, 3)  # the retargeted original hit B, its copy hit A


# -- Bronzebeak Foragers --------------------------------------------------------------------------------------------------

def test_bronzebeak_foragers_exiles_then_graveyards_the_card_with_mana_value_x_and_gains_x_life():
    eng = game()
    big = filler(eng, "Big Rock", "Artifact", player="p2", mv=3)
    small = filler(eng, "Small Rock", "Artifact", player="p2", mv=1)
    foragers = put_on_battlefield(eng, "Bronzebeak Foragers")
    answer(eng, pick_label("Big Rock"))
    assert big.zone == Zone.EXILE and small.zone == Zone.BATTLEFIELD
    life = _p(eng).life
    main_phase(eng)
    _p(eng).mana_pool.add_many({"W": 1, "C": 3})
    with pytest.raises(ValueError):  # X=1 does not match the exiled card's mana value 3 (RULE 115.1/601.2c)
        eng.activate_ability(_p(eng), foragers, 0, targets=[big], x=1)
    eng.activate_ability(_p(eng), foragers, 0, targets=[big], x=3)
    eng.resolve_until_stable()
    assert big.zone == Zone.GRAVEYARD and _p(eng).life == life + 3


# -- Curse of Disturbance -------------------------------------------------------------------------------------------------

def _zombies(eng, pid):
    return [o for o in eng.state.battlefield if o.name == "Zombie" and o.controller_id == pid]


def _curse_attack(curse_owner):
    eng = game()
    curse = card(eng, "Curse of Disturbance", player=curse_owner)
    curse.attached_to = "p2"  # enchanted player: p2, attacked by the active player p1
    raider = filler(eng, "Raider", "Creature", power=1, toughness=1)
    raider.summoning_sick = False
    attack(eng, [raider])
    return eng


def test_curse_of_disturbance_gives_zombies_to_its_controller_and_the_attacking_opponent():
    eng = _curse_attack("p2")
    z1, z2 = _zombies(eng, "p1"), _zombies(eng, "p2")
    assert len(z1) == 1 and len(z2) == 1
    assert all(z.power == 2 and z.toughness == 2 and "Zombie" in z.card.type_line for z in z1 + z2)


def test_curse_of_disturbance_controller_attacking_the_cursed_player_gets_one_zombie_only():
    eng = _curse_attack("p1")
    assert len(_zombies(eng, "p1")) == 1 and not _zombies(eng, "p2")
