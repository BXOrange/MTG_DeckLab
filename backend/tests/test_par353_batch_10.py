"""PAR-353 batch 10: hand-authored cards (declarative shards unless noted), each executed on the real engine with its real
cached card.

RULE 603 (triggers), 608.2 (resolution), 613 (layers), 508.1 (attackers), 107.3 (X), 202.3 (mana value).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    RICH, activate, answer, attack, card, cast, enter, filler, game, main_phase, pick_label, put_on_battlefield,
    stack_library, step,
)


def _recompute(eng):
    eng.recompute_continuous_effects()


def _tokens(eng, name, player="p1"):
    return [o for o in eng.state.battlefield if o.name == name and o.controller_id == player]


def _hand(eng, pid="p1"):
    return len(eng.state.player_by_id(pid).hand)


# -- Archetype of Aggression / Archetype of Endurance (one cluster: lose-and-can't-have a keyword) ------------------------

def test_archetype_of_aggression_grants_trample_to_yours_and_strips_it_from_opponents():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2, keywords=["Trample"])
    from mtg_analyzer.game import combat
    assert combat.has(theirs, "trample") and not combat.has(mine, "trample")  # the fixture really has it to lose
    card(eng, "Archetype of Aggression")
    _recompute(eng)
    assert combat.has(mine, "trample") and not combat.has(theirs, "trample")


def test_archetype_of_endurance_gives_hexproof_to_yours_and_strips_it_from_opponents():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2, keywords=["Hexproof"])
    from mtg_analyzer.game import combat
    assert combat.has_hexproof(theirs) and not combat.has_hexproof(mine)
    card(eng, "Archetype of Endurance")
    _recompute(eng)
    assert combat.has_hexproof(mine) and not combat.has_hexproof(theirs)


# -- Kozilek's Unsealing ----------------------------------------------------------------------------------------------------

def test_kozileks_unsealing_makes_two_spawn_for_mv_four_to_six_and_draws_for_seven():
    eng = game()
    card(eng, "Kozilek's Unsealing")
    for mv, spawn, drew in ((3, 0, 0), (4, 2, 0), (6, 2, 0), (7, 0, 3)):
        before_spawn, before_hand = len(_tokens(eng, "Eldrazi Spawn")), _hand(eng)
        bear = filler(eng, f"Bear{mv}", "Creature — Bear", mv=mv, power=1, toughness=1, zone=Zone.HAND)
        cast(eng, bear)
        assert len(_tokens(eng, "Eldrazi Spawn")) - before_spawn == spawn, mv
        # the cast creature itself left the hand; the draw is on top of that
        assert _hand(eng) - before_hand == drew, mv


# -- Finale of Glory --------------------------------------------------------------------------------------------------------

def test_finale_of_glory_makes_x_soldiers_and_adds_x_angels_only_from_ten():
    eng = game()
    cast(eng, card(eng, "Finale of Glory", zone=Zone.HAND), x=3)
    assert len(_tokens(eng, "Soldier")) == 3 and not _tokens(eng, "Angel")
    cast(eng, card(eng, "Finale of Glory", zone=Zone.HAND), x=10)
    _recompute(eng)
    soldiers, angels = _tokens(eng, "Soldier"), _tokens(eng, "Angel")
    assert len(soldiers) == 13 and len(angels) == 10
    assert all((o.power, o.toughness) == (4, 4) for o in angels)
    from mtg_analyzer.game import combat
    assert all(combat.has(o, "flying") and combat.has(o, "vigilance") for o in angels)
    assert all(combat.has(o, "vigilance") for o in soldiers)


# -- Stormtide Leviathan ----------------------------------------------------------------------------------------------------

def test_stormtide_leviathan_makes_lands_islands_and_stops_ground_creatures_attacking():
    eng = game()
    card(eng, "Stormtide Leviathan")
    land = filler(eng, "Wasteland", "Land")
    walker = filler(eng, "Walker", "Creature — Bear", power=2, toughness=2)
    flyer = filler(eng, "Flyer", "Creature — Bird", power=2, toughness=2, keywords=["Flying"])
    enemy = filler(eng, "Enemy", "Creature — Bear", player="p2", power=2, toughness=2)
    _recompute(eng)
    assert land.has_subtype("Island")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    assert not eng._can_attack(p1, walker) and eng._can_attack(p1, flyer)
    assert not eng._can_attack(p2, enemy)  # any controller's ground creature (the ruling)


# -- Mudflat Village --------------------------------------------------------------------------------------------------------

def test_mudflat_village_returns_only_its_four_creature_types_and_sacrifices_itself():
    eng = game()
    village = card(eng, "Mudflat Village")
    p1 = eng.state.player_by_id("p1")
    rat = filler(eng, "Rat", "Creature — Rat", power=1, toughness=1, zone=Zone.GRAVEYARD)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2, zone=Zone.GRAVEYARD)
    p1.mana_pool.add_many({"B": 1, "C": 1})
    assert [o for o in eng.state.player_by_id("p1").graveyard if o is bear]
    activate(eng, village, 0, targets=[rat])
    assert rat in p1.hand and village.zone == Zone.GRAVEYARD
    assert bear in p1.graveyard  # a Bear is no legal target; it stays


# -- Sundial of the Infinite ------------------------------------------------------------------------------------------------

def test_sundial_ends_the_turn_only_on_your_own_turn():
    eng = game()
    sundial = card(eng, "Sundial of the Infinite")
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many({"C": 2})
    eng.state.active_player_index = 1  # an opponent's turn: the restriction refuses it
    with pytest.raises(ValueError):
        eng.activate_ability(p1, sundial, 0)
    assert not eng.state.end_turn_requested
    eng.state.active_player_index = 0
    activate(eng, sundial, 0)
    assert eng.state.end_turn_requested


# -- Howlsquad Heavy --------------------------------------------------------------------------------------------------------

def test_howlsquad_heavy_makes_a_hasty_goblin_that_must_attack_each_combat_start():
    from mtg_analyzer.game import combat
    eng = game()
    heavy = card(eng, "Howlsquad Heavy", without=True)
    step(eng, "begin_combat")
    eng.recompute_continuous_effects()
    goblins = _tokens(eng, "Goblin")
    assert len(goblins) == 1 and (goblins[0].power, goblins[0].toughness) == (1, 1)
    assert combat.has(goblins[0], "haste") and "attacks_if_able" in combat._obj_keywords(goblins[0])
    assert "attacks_if_able" not in combat._obj_keywords(heavy)  # "that token" only
    # Not on an opponent's turn.
    eng2 = game()
    card(eng2, "Howlsquad Heavy", without=True)
    eng2.state.active_player_index = 1  # RULE 500.1: it is the opponent's turn
    eng2.state.internal_turn.player_id = "p2"
    step(eng2, "begin_combat", player="p2")
    assert not _tokens(eng2, "Goblin")


# -- Geode Rager ------------------------------------------------------------------------------------------------------------

def test_geode_rager_goads_each_creature_the_target_player_controls_on_landfall():
    eng = game()
    rager = card(eng, "Geode Rager")
    theirs = [filler(eng, f"Theirs{i}", "Creature — Bear", player="p2", power=2, toughness=2) for i in range(2)]
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    land = card(eng, "Forest", zone=Zone.HAND)
    land.zone = Zone.BATTLEFIELD
    eng.state.add_to_battlefield(land)
    enter(eng, land)
    answer(eng, lambda choice: next((str(o["id"]) for o in choice["options"] if "p2" in str(o)), None))
    assert all(o.goaded_by == {"p1"} for o in theirs)  # RULE 701.15a: goaded by the Rager's controller
    assert not mine.goaded_by and not rager.goaded_by
    late = filler(eng, "Late", "Creature — Bear", player="p2", power=1, toughness=1)
    assert not late.goaded_by  # the ruling: creatures arriving afterwards are not goaded


# -- Rampaging Yao Guai -----------------------------------------------------------------------------------------------------

def test_yao_guai_enters_with_x_counters_and_destroys_permanents_within_total_mana_value_x():
    eng = game()
    cheap = filler(eng, "Cheap", "Artifact", mv=1)
    mid = filler(eng, "Mid", "Enchantment", player="p2", mv=2)
    dear = filler(eng, "Dear", "Artifact", player="p2", mv=3)
    creature = filler(eng, "Creature", "Creature — Bear", power=1, toughness=1, player="p2")
    guai = card(eng, "Rampaging Yao Guai", zone=Zone.HAND)
    cast(eng, guai, x=3)
    # The announcement is a RULE 601.2c group: 1 + 2 fits X=3, adding 3 more does not.
    assert guai.counters.get("+1/+1") == 3  # enters with X counters (RULE 614.1c)

    def labels():
        return {o["label"]: str(o["id"]) for o in eng.state.pending_choice["options"]}

    assert eng.state.pending_choice["kind"] == "trigger_target_multi"
    assert {"Cheap", "Mid", "Dear"} <= set(labels())
    eng.resolve_pending_choice(labels()["Cheap"])
    assert "Dear" not in labels() and "Mid" in labels()  # 1 + 3 > X, but 1 + 2 fits
    eng.resolve_pending_choice(labels()["Mid"])
    answer(eng)
    eng.resolve_until_stable()
    assert cheap.zone == Zone.GRAVEYARD and mid.zone == Zone.GRAVEYARD
    assert dear.zone == Zone.BATTLEFIELD and creature.zone == Zone.BATTLEFIELD


# -- Nowhere to Run ---------------------------------------------------------------------------------------------------------

def test_nowhere_to_run_lets_anyone_target_opposing_hexproof_creatures_and_stops_their_ward():
    from mtg_analyzer.game import targeting
    eng = game(players=3)
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2, keywords=["Hexproof"])
    victim.parametric_keywords = {"ward": {"cost": "{2}"}}
    ally = filler(eng, "Ally", "Creature — Bear", player="p1", power=2, toughness=2, keywords=["Hexproof"])
    third = eng.state.player_by_id("p3")
    bolt = card(eng, "Lightning Bolt", player="p3", zone=Zone.HAND)
    p3_spec = targeting.TargetSpec(kind="creature")
    from mtg_analyzer.game.targeting import legal_targets

    def offered(who, source):
        return {o["instance_id"] for o in legal_targets(eng.state, who, p3_spec, source=source)}

    assert victim.instance_id not in offered("p3", bolt)  # hexproof stops the third player
    nowhere = card(eng, "Nowhere to Run")  # p1 controls it: p2's creatures are "your opponents'"
    eng.recompute_continuous_effects()
    assert victim.instance_id in offered("p3", bolt)  # every caster, not just the controller
    assert ally.instance_id not in offered("p3", bolt)  # the controller's own creature is not an opponent's
    from mtg_analyzer.game import combat
    assert combat.has_hexproof(victim)  # hexproof itself is untouched (Detection Tower's ruling)
    # Ward: p1 casts Bolt at the warded creature; no ward ability goes on the stack while Nowhere to Run is out.
    p1 = eng.state.player_by_id("p1")
    strike = card(eng, "Lightning Bolt", zone=Zone.HAND)
    cast(eng, strike, targets=[victim])
    assert victim.zone == Zone.GRAVEYARD  # no ward payment was demanded of p1


def _cast_bolt_at(eng, victim):
    bolt = card(eng, "Lightning Bolt", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, bolt, targets=[victim])
    from mtg_analyzer.game.effects.core import WardEffect
    return [i for i in eng.state.stack if i.effects and isinstance(i.effects[0], WardEffect)]


def test_nowhere_to_run_ward_control_the_ward_trigger_exists_without_it():
    eng = game()
    victim = filler(eng, "Warded", "Creature — Bear", player="p2", power=2, toughness=2)
    victim.parametric_keywords = {"ward": {"cost": "{2}"}}
    assert _cast_bolt_at(eng, victim)  # control: ward triggers normally

    eng = game()
    victim = filler(eng, "Warded", "Creature — Bear", player="p2", power=2, toughness=2)
    victim.parametric_keywords = {"ward": {"cost": "{2}"}}
    card(eng, "Nowhere to Run")
    eng.recompute_continuous_effects()
    assert not _cast_bolt_at(eng, victim)  # the ward ability never triggers


# -- Witch-king of Angmar ---------------------------------------------------------------------------------------------------

def test_witch_king_makes_each_opponent_sacrifice_only_a_creature_that_hit_its_controller_this_turn():
    eng = game(players=3)
    card(eng, "Witch-king of Angmar", without=True)
    hitter = filler(eng, "Hitter", "Creature — Bear", player="p2", power=2, toughness=2)
    idle = filler(eng, "Idle", "Creature — Bear", player="p2", power=2, toughness=2)
    other = filler(eng, "Other", "Creature — Bear", player="p3", power=2, toughness=2)
    eng.state.active_player_index = 1  # p2's turn: only its creature attacks
    eng.state.internal_turn.player_id = "p2"
    attack(eng, [hitter], defender={"kind": "player", "id": "p1", "label": "0"})
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    answer(eng)
    assert hitter.zone == Zone.GRAVEYARD
    assert idle.zone == Zone.BATTLEFIELD and other.zone == Zone.BATTLEFIELD
    assert eng.state.player_by_id("p1").life == 18
    assert eng.state.player_by_id("p1").ring_level == 1  # the Ring tempted its controller


# -- Vorpal Sword -----------------------------------------------------------------------------------------------------------

def _vorpal_board(activate_it):
    eng = game()
    sword = card(eng, "Vorpal Sword", without=True)
    wielder = filler(eng, "Wielder", "Creature — Bear", power=1, toughness=1)
    spare = filler(eng, "Spare", "Creature — Bear", power=1, toughness=1)
    sword.attached_to = wielder.instance_id
    eng.recompute_continuous_effects()
    if activate_it:
        eng.state.player_by_id("p1").mana_pool.add_many({"B": 3, "C": 5})
        activate(eng, sword, 0)
    return eng, sword, wielder, spare


def _hit(eng, creature):
    attack(eng, [creature])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()


def test_vorpal_sword_makes_the_defender_lose_only_after_activation_and_only_this_turn():
    eng, sword, wielder, _spare = _vorpal_board(activate_it=False)
    assert (wielder.power, wielder.toughness) == (3, 1)  # +2/+0 from the first line
    _hit(eng, wielder)
    assert not eng.state.player_by_id("p2").has_lost  # not activated: a plain hit
    eng, sword, wielder, _spare = _vorpal_board(activate_it=True)
    _hit(eng, wielder)
    assert eng.state.player_by_id("p2").has_lost  # RULE 104.3a


def test_vorpal_sword_trigger_follows_the_creature_equipped_at_damage_time():
    eng, sword, wielder, spare = _vorpal_board(activate_it=True)
    sword.attached_to = spare.instance_id  # re-equipped before combat (the grant is on the Equipment)
    eng.recompute_continuous_effects()
    _hit(eng, spare)
    assert eng.state.player_by_id("p2").has_lost
    eng, sword, wielder, spare = _vorpal_board(activate_it=True)
    _hit(eng, spare)  # an unequipped creature hitting does nothing
    assert not eng.state.player_by_id("p2").has_lost


# -- Dance of the Manse -----------------------------------------------------------------------------------------------------

def _dance_board():
    eng = game()
    rock = filler(eng, "Rock", "Artifact", mv=2, zone=Zone.GRAVEYARD)
    wall = filler(eng, "Ward", "Enchantment", mv=3, zone=Zone.GRAVEYARD)
    aura = filler(eng, "Aura", "Enchantment — Aura", mv=1, zone=Zone.GRAVEYARD)
    big = filler(eng, "Big", "Artifact", mv=7, zone=Zone.GRAVEYARD)
    bear = filler(eng, "Bear", "Creature — Bear", mv=1, power=1, toughness=1, zone=Zone.GRAVEYARD)
    return eng, rock, wall, aura, big, bear


def test_dance_of_the_manse_returns_up_to_x_cheap_artifacts_and_non_aura_enchantments():
    eng, rock, wall, aura, big, bear = _dance_board()
    dance = card(eng, "Dance of the Manse", zone=Zone.HAND)
    cast(eng, dance, targets=[rock, wall], x=3)
    assert rock.zone == Zone.BATTLEFIELD and wall.zone == Zone.BATTLEFIELD
    assert aura.zone == Zone.GRAVEYARD and big.zone == Zone.GRAVEYARD and bear.zone == Zone.GRAVEYARD
    eng.recompute_continuous_effects()
    assert not rock.is_creature and not wall.is_creature  # X < 6: no animation


def test_dance_of_the_manse_with_x_six_makes_each_returned_permanent_a_4_4_creature():
    eng, rock, wall, aura, big, bear = _dance_board()
    dance = card(eng, "Dance of the Manse", zone=Zone.HAND)
    cast(eng, dance, targets=[rock, wall], x=6)
    eng.recompute_continuous_effects()
    for returned in (rock, wall):
        assert returned.zone == Zone.BATTLEFIELD and returned.is_creature
        assert (returned.power, returned.toughness) == (4, 4)
    assert big.zone == Zone.GRAVEYARD  # mana value 7 is above X = 6


def test_dance_of_the_manse_offers_only_artifacts_and_non_aura_enchantments_within_x():
    from mtg_analyzer.game.targeting import requirements_with_targets
    eng, rock, wall, aura, big, bear = _dance_board()
    dance = card(eng, "Dance of the Manse", zone=Zone.HAND)

    def offered(x):
        dance.x_paid = x  # RULE 107.3: the announced X, stamped before targets are offered
        [req] = requirements_with_targets(eng.state, "p1", dance)
        return {o["name"] for o in req["options"]}, req

    names, req = offered(2)
    assert names == {"Rock"} and req["optional"]  # Ward costs 3; Aura, Bear (not an artifact/enchantment) never
    names, req = offered(3)
    assert names == {"Rock", "Ward"} and req["count"] == 3 and req["count_from_x"]  # "up to X" targets (RULE 601.2b)
    assert offered(7)[0] == {"Rock", "Ward", "Big"}


# -- Rivaz of the Claw ------------------------------------------------------------------------------------------------------

def test_rivaz_exiles_a_dragon_cast_from_the_graveyard_when_it_dies_but_not_one_cast_from_hand():
    eng = game()
    card(eng, "Rivaz of the Claw", without=True)
    grave_dragon = filler(eng, "Grave Dragon", "Creature — Dragon", mv=3, power=3, toughness=3, zone=Zone.GRAVEYARD)
    hand_dragon = filler(eng, "Hand Dragon", "Creature — Dragon", mv=3, power=3, toughness=3, zone=Zone.HAND)
    cast(eng, grave_dragon)
    assert grave_dragon.zone == Zone.BATTLEFIELD
    cast(eng, hand_dragon)
    assert hand_dragon.zone == Zone.BATTLEFIELD
    for dragon in (grave_dragon, hand_dragon):
        eng.rules.destroy(dragon)
    eng.resolve_until_stable()
    assert grave_dragon.zone == Zone.EXILE  # "When this creature dies, exile it."
    assert hand_dragon.zone == Zone.GRAVEYARD


# -- Paradox Haze -----------------------------------------------------------------------------------------------------------

def _upkeeps_per_turn(eng, steps=40):
    """{player id: upkeep steps taken}, for whole turns walked from the engine's step cursor (RULE 500.8)."""
    counts = {}
    for _ in range(steps):
        result = eng.advance_step()
        if result is None:
            break
        answer(eng)
        if result[1] == "upkeep":
            pid = eng.state.active_player.id
            counts[pid] = counts.get(pid, 0) + 1
    return counts


def test_paradox_haze_gives_only_the_enchanted_player_one_extra_upkeep_each_turn():
    eng = game()
    cast(eng, card(eng, "Paradox Haze", zone=Zone.HAND), targets=[eng.state.player_by_id("p2")])
    counts = _upkeeps_per_turn(eng)
    # Two full turns of p2 were walked: exactly two upkeeps each (the first, then the additional one that does not
    # retrigger the Aura, "first upkeep each turn"); p1 keeps its single upkeep.
    assert counts["p2"] == 4 and counts["p1"] == 2
    control = _upkeeps_per_turn(game())
    assert control["p2"] == control["p1"]  # without the Aura nobody gets an extra upkeep


# -- The Legend of Kyoshi // Avatar Kyoshi ----------------------------------------------------------------------------------

def _lore(eng, saga):
    eng.rules.add_counters(saga, 1, "lore")
    eng.resolve_until_stable()


def test_legend_of_kyoshi_draws_earthbends_for_hand_size_and_flips():
    eng = game(library=20)
    filler(eng, "Big", "Creature — Giant", power=3, toughness=3)
    land = card(eng, "Forest")
    p1 = eng.state.player_by_id("p1")
    for _ in range(2):
        card(eng, "Forest", zone=Zone.HAND)
    saga = card(eng, "The Legend of Kyoshi // Avatar Kyoshi")  # entering adds the first lore counter: chapter I
    eng.resolve_until_stable()
    assert saga.counters.get("lore") == 1 and len(p1.hand) == 2 + 3  # drew the greatest power among your creatures (3)
    _lore(eng, saga)  # II: earthbend X where X = the cards in your hand (5), the land also becomes an Island
    answer(eng, limit=3)
    eng.recompute_continuous_effects()
    assert land.is_creature and land.counters.get("+1/+1") == 5 and (land.power, land.toughness) == (5, 5)
    assert land.has_subtype("Island") and land.has_subtype("Forest")  # "in addition to its other types"
    _lore(eng, saga)  # III: exile, return transformed
    back = [o for o in eng.state.battlefield if o.name == "Avatar Kyoshi"]
    assert len(back) == 1 and back[0].controller_id == "p1"


# -- Aetherspouts -----------------------------------------------------------------------------------------------------------

def test_aetherspouts_lets_each_attackers_owner_pick_top_or_bottom_and_leaves_other_creatures():
    eng = game(players=3, library=3)
    a = filler(eng, "Attacker A", "Creature — Bear", power=2, toughness=2)
    b = filler(eng, "Attacker B", "Creature — Bear", power=2, toughness=2)
    idle = filler(eng, "Idle", "Creature — Bear", power=2, toughness=2)
    stolen = filler(eng, "Stolen", "Creature — Bear", power=2, toughness=2)
    stolen.owner_id = "p3"  # controlled by p1, owned by p3: p3 chooses (RULE 108.3)
    attack(eng, [a, b, stolen])
    cast(eng, card(eng, "Aetherspouts", zone=Zone.HAND), pool={"U": 5, "C": 5})
    asked = []
    picks = {"Attacker A": "top", "Attacker B": "bottom", "Stolen": "bottom"}

    def pick(choice):
        name = eng.state.find_object(choice["pending"][0]["instance_id"]).name
        asked.append((name, choice["player_id"]))
        return picks[name]

    answer(eng, pick=pick)
    assert sorted(asked) == [("Attacker A", "p1"), ("Attacker B", "p1"), ("Stolen", "p3")]
    p1, p3 = eng.state.player_by_id("p1"), eng.state.player_by_id("p3")
    assert a.zone == Zone.LIBRARY and p1.library[-1] is a  # top (the end of the list)
    assert b.zone == Zone.LIBRARY and p1.library[0] is b  # bottom
    assert stolen.zone == Zone.LIBRARY and p3.library[0] is stolen  # its owner's library, not its controller's
    assert idle.zone == Zone.BATTLEFIELD
