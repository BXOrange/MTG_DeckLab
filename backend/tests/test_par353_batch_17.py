"""PAR-353 batch 17: hand-authored cards, each executed on the real engine with its real cached card.

RULE 603.5 (optional triggers), 701.17 (mill), 608.2c/d (resolution choices), 120.3 (damage events), 106.4 (mana pool).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    activate, answer, attack, card, cast, enter, filler, game, main_phase, named, pick_label, put_on_battlefield,
    stack_library, step,
)


def _p(eng, pid="p1"):
    return eng.state.player_by_id(pid)


def _hit_player(eng, creature, defender_player="p2"):
    attack(eng, [creature])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()


# -- Barrowgoyf -----------------------------------------------------------------------------------------------------------

def test_barrowgoyf_mills_that_many_and_takes_a_creature_from_among_them():
    eng = game()
    goyf = card(eng, "Barrowgoyf")
    goyf.summoning_sick = False
    eng.recompute_continuous_effects()
    power = goyf.power
    assert power >= 0
    # graveyard type count drives P/T (RULE 604.3): put a creature and an instant there
    filler(eng, "Dead", "Creature", zone=Zone.GRAVEYARD)
    filler(eng, "Bolt", "Instant", player="p2", zone=Zone.GRAVEYARD)
    eng.recompute_continuous_effects()
    assert (goyf.power, goyf.toughness) == (2, 3)
    top = [filler(eng, f"Land{i}", "Land", zone=Zone.LIBRARY) for i in range(1)]
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2, zone=Zone.LIBRARY)
    stack_library(eng, "p1", *top, bear)
    hand = len(_p(eng).hand)
    life = _p(eng, "p2").life
    _hit_player(eng, goyf)
    answer(eng)
    assert _p(eng, "p2").life == life - 2
    assert bear in _p(eng).hand and len(_p(eng).hand) == hand + 1
    assert top[0].zone == Zone.GRAVEYARD  # the second milled card stays


def test_barrowgoyf_may_decline_to_mill():
    eng = game()
    goyf = card(eng, "Barrowgoyf")
    goyf.summoning_sick = False
    filler(eng, "Dead", "Creature", zone=Zone.GRAVEYARD)
    eng.recompute_continuous_effects()
    lib = len(_p(eng).library)
    _hit_player(eng, goyf)
    answer(eng, pick=lambda choice: "decline")
    assert len(_p(eng).library) == lib


# -- Omnath, Locus of Creation --------------------------------------------------------------------------------------------

def test_omnath_landfall_escalates_per_resolution_this_turn():
    eng = game()
    omnath = card(eng, "Omnath, Locus of Creation")
    walker = filler(eng, "Walker", "Planeswalker", player="p2")
    walker.counters["loyalty"] = 6
    mine = filler(eng, "MyWalker", "Planeswalker")
    mine.counters["loyalty"] = 6
    life, opp = _p(eng).life, _p(eng, "p2").life
    pool = _p(eng).mana_pool
    for n in range(1, 4):
        land = filler(eng, f"Land{n}", "Land", zone=Zone.HAND)
        land.zone = Zone.BATTLEFIELD
        eng.state.add_to_battlefield(land)
        enter(eng, land)
        if n == 1:
            assert _p(eng).life == life + 4 and pool.total() == 0
        if n == 2:
            assert pool.total() == 4 and _p(eng).life == life + 4
    assert _p(eng, "p2").life == opp - 4
    assert walker.counters["loyalty"] == 2
    assert mine.counters["loyalty"] == 6
    assert _p(eng).life == life + 4
    assert omnath.zone == Zone.BATTLEFIELD


# -- Zur, Eternal Schemer -------------------------------------------------------------------------------------------------

def test_zur_animates_a_non_aura_enchantment_with_pt_equal_to_its_mana_value_for_good():
    eng = game()
    zur = card(eng, "Zur, Eternal Schemer")
    ench = filler(eng, "Shrine", "Enchantment", mv=4)
    aura = filler(eng, "Cloak", "Enchantment — Aura", mv=2)
    theirs = filler(eng, "TheirsE", "Enchantment", player="p2", mv=3)
    from mtg_analyzer.game import targeting
    from mtg_analyzer.game.targeting import TargetSpec
    offered = {o["name"] for o in targeting.legal_targets(eng.state, "p1", TargetSpec(kind="non_aura_enchantment_you_control"))}
    assert offered == {"Shrine"}
    main_phase(eng)
    _p(eng).mana_pool.add_many({"W": 1, "C": 1})
    eng.activate_ability(_p(eng), zur, 0, targets=[ench])
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert ench.is_creature and (ench.power, ench.toughness) == (4, 4)
    # indefinite (RULE 611.2a): still a creature after the turn's cleanup
    eng.state.current_step = "cleanup"
    eng.recompute_continuous_effects()
    assert ench.is_creature
    # keyword grant covers enchantment creatures (and only those)
    assert "deathtouch" in ench.granted_keywords and "hexproof" in ench.granted_keywords
    assert aura.is_creature is False and not theirs.is_creature


# -- Turnabout ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("pick_text, untap, expect_tapped", [
    ("ungetappten Kreaturen", False, True),
    ("getappten Kreaturen", True, False),
])
def test_turnabout_taps_or_untaps_only_the_chosen_type_of_the_target_player(pick_text, untap, expect_tapped):
    eng = game()
    bears = [filler(eng, f"Bear{i}", "Creature — Bear", player="p2", power=1, toughness=1) for i in range(2)]
    land = filler(eng, "Isle", "Land", player="p2")
    mine = filler(eng, "Mine", "Creature — Bear", power=1, toughness=1)
    for obj in bears:
        obj.tapped = untap
    land.tapped = untap
    mine.tapped = untap
    spell = card(eng, "Turnabout", zone=Zone.HAND)
    cast(eng, spell, targets=[_p(eng, "p2")])

    def pick(choice):
        for o in choice["options"]:
            if o["label"].startswith("Alle " + pick_text):
                return str(o["id"])
    answer(eng, pick=pick)
    assert all(b.tapped is expect_tapped for b in bears)
    assert land.tapped is untap and mine.tapped is untap  # other types and other players untouched


# -- Sword of Sinew and Steel ---------------------------------------------------------------------------------------------

def _sword_board():
    eng = game()
    sword = card(eng, "Sword of Sinew and Steel", without=True)
    wielder = filler(eng, "Wielder", "Creature — Bear", power=1, toughness=1)
    sword.attached_to = wielder.instance_id
    eng.recompute_continuous_effects()
    walker = filler(eng, "Walker", "Planeswalker", player="p2")
    walker.counters["loyalty"] = 4
    rock = filler(eng, "Rock", "Artifact", player="p2")
    return eng, wielder, walker, rock


def test_sword_of_sinew_and_steel_destroys_a_planeswalker_and_an_artifact_on_a_combat_hit():
    eng, wielder, walker, rock = _sword_board()
    assert (wielder.power, wielder.toughness) == (3, 3)
    attack(eng, [wielder])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    answer(eng, pick=pick_label("Walker", "Rock"))
    assert walker.zone == Zone.GRAVEYARD and rock.zone == Zone.GRAVEYARD
    assert named(eng, "Sword of Sinew and Steel")  # the Sword is an artifact too, but was not chosen


def test_sword_of_sinew_and_steel_targets_are_independent_and_optional():
    eng, wielder, walker, rock = _sword_board()
    attack(eng, [wielder])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    answer(eng, pick=pick_label("Rock", "Kein Ziel"))  # no planeswalker, the artifact only
    assert walker.zone == Zone.BATTLEFIELD and rock.zone == Zone.GRAVEYARD


def test_sword_of_sinew_and_steel_does_nothing_without_combat_damage_to_a_player():
    eng, wielder, walker, rock = _sword_board()
    eng.state.current_phase = "main"
    eng.resolve_until_stable()
    assert walker.zone == Zone.BATTLEFIELD and rock.zone == Zone.BATTLEFIELD


# -- Norn's Decree --------------------------------------------------------------------------------------------------------

def test_norns_decree_gives_the_opponent_a_poison_counter_when_their_creatures_hit_you():
    eng = game()
    card(eng, "Norn's Decree")
    hitter = filler(eng, "Hitter", "Creature — Bear", player="p2", power=2, toughness=2)
    eng.state.active_player_index = 1  # p2's turn
    attack(eng, [hitter], defender={"kind": "player", "id": "p1", "label": "0"})
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    assert _p(eng, "p2").poison == 1 and _p(eng).poison == 0  # the creatures' controller, not the damaged player


def test_norns_decree_draws_for_the_attacker_only_when_a_defending_player_is_poisoned():
    eng = game()
    card(eng, "Norn's Decree")
    mine = filler(eng, "Mine", "Creature — Bear", power=1, toughness=1)
    hand = len(_p(eng).hand)
    attack(eng, [mine])
    assert len(_p(eng).hand) == hand  # the defender is not poisoned
    eng2 = game()
    card(eng2, "Norn's Decree")
    mine2 = filler(eng2, "Mine", "Creature — Bear", power=1, toughness=1)
    _p(eng2, "p2").poison = 2
    hand2 = len(_p(eng2).hand)
    attack(eng2, [mine2])
    assert len(_p(eng2).hand) == hand2 + 1  # the attacking player draws (RULE 508.1)
    assert len(_p(eng2, "p2").hand) == 0


# -- Vizier of the Menagerie ----------------------------------------------------------------------------------------------

def test_vizier_of_the_menagerie_lets_any_mana_pay_for_creature_spells_only():
    eng = game()
    card(eng, "Vizier of the Menagerie")
    elves = card(eng, "Llanowar Elves", zone=Zone.HAND)  # {G}
    growth = card(eng, "Rampant Growth", zone=Zone.HAND)  # {1}{G}, a sorcery
    main_phase(eng)
    _p(eng).mana_pool.add_many({"R": 2})  # no green mana at all
    assert eng.can_cast(_p(eng), elves)  # RULE 609.4: red mana pays the {G} of a creature spell
    assert not eng.can_cast(_p(eng), growth)  # a noncreature spell is paid normally
    eng.cast_spell(_p(eng), elves)
    eng.resolve_until_stable()
    assert elves.zone == Zone.BATTLEFIELD


def test_vizier_of_the_menagerie_does_not_lend_the_permission_to_an_opponent():
    eng = game()
    card(eng, "Vizier of the Menagerie")
    theirs = card(eng, "Llanowar Elves", player="p2", zone=Zone.HAND)
    eng.state.active_player_index = 1
    main_phase(eng)
    _p(eng, "p2").mana_pool.add_many({"R": 1})
    assert not eng.can_cast(_p(eng, "p2"), theirs)


# -- Subtlety -------------------------------------------------------------------------------------------------------------

def _stack_spell(eng, name, type_line, player="p2", **kw):
    spell = filler(eng, name, type_line, player=player, zone=Zone.HAND, **kw)
    p = _p(eng, player)
    eng.state.active_player_index = int(player[1:]) - 1  # a creature spell is cast at sorcery speed on its owner's turn
    main_phase(eng)
    p.mana_pool.add_many({"C": 5})
    eng.cast_spell(p, spell)
    assert spell.zone == Zone.STACK
    return spell


@pytest.mark.parametrize("answer_id, expect_top", [("top", True), ("bottom", False)])
def test_subtlety_owner_chooses_top_or_bottom_for_a_creature_spell(answer_id, expect_top):
    eng = game()
    spell = _stack_spell(eng, "Their Bear", "Creature — Bear", power=2, toughness=2, mv=2)
    put_on_battlefield(eng, "Subtlety")
    choice = eng.state.pending_choice
    while choice is not None and choice.get("kind") != "library_position":
        eng.resolve_pending_choice(str(choice["options"][0]["id"]))
        choice = eng.state.pending_choice
    assert choice["player_id"] == "p2"  # the spell's owner decides (RULE 401.4)
    eng.resolve_pending_choice(answer_id)
    eng.resolve_until_stable()
    library = _p(eng, "p2").library
    assert spell.zone == Zone.LIBRARY
    assert (library[-1] is spell) if expect_top else (library[0] is spell)


def test_subtlety_cannot_target_a_noncreature_nonplaneswalker_spell():
    eng = game()
    spell = _stack_spell(eng, "Their Charm", "Instant", mv=1)
    put_on_battlefield(eng, "Subtlety")
    answer(eng)
    eng.resolve_until_stable()
    assert spell.zone != Zone.LIBRARY


# -- Assault Suit ---------------------------------------------------------------------------------------------------------

def _suit_board():
    eng = game()
    suit = card(eng, "Assault Suit", without=True)
    wearer = filler(eng, "Wearer", "Creature — Bear", power=1, toughness=1)
    wearer.tapped = True
    suit.attached_to = wearer.instance_id
    eng.recompute_continuous_effects()
    return eng, suit, wearer


def test_assault_suit_gives_the_bonus_and_cannot_be_sacrificed():
    eng, suit, wearer = _suit_board()
    assert (wearer.power, wearer.toughness) == (3, 3) and "haste" in wearer.granted_keywords
    assert wearer.cant_be_sacrificed_this_turn  # rulings 2014-11-07: the equipped creature can't be sacrificed


@pytest.mark.parametrize("accept", [True, False])
def test_assault_suit_hands_the_equipped_creature_to_the_upkeep_player_until_end_of_turn(accept):
    eng, suit, wearer = _suit_board()
    eng.state.active_player_index = 1  # p2's upkeep: "each opponent's upkeep" for p1
    step(eng, "upkeep", player="p2")
    answer(eng, pick=lambda choice: "do" if accept else "decline")
    if accept:
        assert wearer.controller_id == "p2" and not wearer.tapped  # "if you do, untap it"
        assert suit.attached_to == wearer.instance_id and suit.controller_id == "p1"
        eng._step_cleanup()  # RULE 514.2 / 611.2: until end of turn
        assert wearer.controller_id == "p1"
    else:
        assert wearer.controller_id == "p1" and wearer.tapped


def test_assault_suit_does_not_trigger_on_its_controllers_own_upkeep():
    eng, suit, wearer = _suit_board()
    step(eng, "upkeep", player="p1")
    answer(eng, pick=lambda choice: "do")
    assert wearer.controller_id == "p1" and wearer.tapped


# -- Nahiri's Lithoforming ------------------------------------------------------------------------------------------------

def test_nahiris_lithoforming_sacrifices_x_lands_draws_that_many_and_grants_tapped_extra_land_drops():
    eng = game()
    lands = [filler(eng, f"Plains{i}", "Basic Land — Plains") for i in range(4)]
    for i in range(4):
        filler(eng, f"Top{i}", "Creature — Bear", power=1, toughness=1, zone=Zone.LIBRARY)
    spell = card(eng, "Nahiri's Lithoforming", zone=Zone.HAND)
    hand = len(_p(eng).hand) - 1  # the spell itself leaves the hand
    main_phase(eng)
    _p(eng).mana_pool.add_many({"R": 5})
    eng.cast_spell(_p(eng), spell, x=3)
    eng.resolve_until_stable()
    answer(eng)
    assert sum(1 for land in lands if land.zone == Zone.GRAVEYARD) == 3
    assert len(_p(eng).hand) == hand + 3  # one card per land sacrificed this way
    assert _p(eng).extra_land_plays_this_turn == 3  # X additional land plays (RULE 305.2)
    new_land = filler(eng, "Fresh Forest", "Basic Land — Forest", zone=Zone.HAND)
    new_land.zone = Zone.HAND
    from mtg_analyzer.game import continuous
    assert continuous.enters_tapped_from_static(eng.state, new_land)  # lands you control enter tapped this turn
    their_land = filler(eng, "Their Island", "Basic Land — Island", player="p2", zone=Zone.HAND)
    assert not continuous.enters_tapped_from_static(eng.state, their_land)


def test_nahiris_lithoforming_with_fewer_lands_than_x_draws_only_what_was_sacrificed():
    eng = game()
    filler(eng, "Plains", "Basic Land — Plains")
    for i in range(3):
        filler(eng, f"Top{i}", "Creature — Bear", power=1, toughness=1, zone=Zone.LIBRARY)
    spell = card(eng, "Nahiri's Lithoforming", zone=Zone.HAND)
    hand = len(_p(eng).hand) - 1  # the spell itself leaves the hand
    main_phase(eng)
    _p(eng).mana_pool.add_many({"R": 6})
    eng.cast_spell(_p(eng), spell, x=4)
    eng.resolve_until_stable()
    answer(eng)
    assert len(_p(eng).hand) == hand + 1


# -- Demonic Junker -------------------------------------------------------------------------------------------------------

def _junker_board():
    eng = game()
    mine = filler(eng, "My Bear", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Their Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    other = filler(eng, "Their Ogre", "Creature — Ogre", player="p2", power=3, toughness=3)
    return eng, mine, theirs, other


def test_demonic_junker_destroys_one_creature_per_player_and_grows_when_one_of_yours_died():
    eng, mine, theirs, other = _junker_board()
    junker = put_on_battlefield(eng, "Demonic Junker")
    answer(eng, pick=pick_label("My Bear", "Their Bear"))  # one round per player: mine, then the opponent's
    assert mine.zone == Zone.GRAVEYARD and theirs.zone == Zone.GRAVEYARD and other.zone == Zone.BATTLEFIELD
    assert junker.counters.get("+1/+1") == 2


def test_demonic_junker_gets_no_counters_when_none_of_your_creatures_died():
    eng, mine, theirs, other = _junker_board()
    junker = put_on_battlefield(eng, "Demonic Junker")
    # "up to one" per player: decline in my own round (RULE 115.1a), take the opponent's Bear in theirs
    answer(eng, pick=lambda choice: "stop" if any(o["label"] == "My Bear" for o in choice["options"]) else str(
        next(o["id"] for o in choice["options"] if o["label"] == "Their Bear")))
    assert theirs.zone == Zone.GRAVEYARD and mine.zone == Zone.BATTLEFIELD and other.zone == Zone.BATTLEFIELD
    assert not junker.counters.get("+1/+1")


# -- The Legend of Yangchen // Avatar Yangchen ----------------------------------------------------------------------------

def _lore(eng, saga):
    eng.rules.add_counters(saga, 1, "lore")
    eng.resolve_until_stable()


def test_legend_of_yangchen_chapter_one_each_player_picks_an_opponents_permanent_with_mana_value_three_plus():
    eng = game(players=3)
    mine = filler(eng, "Mine Big", "Artifact", mv=5)  # never in the pool: not controlled by the saga's opponents
    big = filler(eng, "P2 Big", "Artifact", player="p2", mv=4)
    small = filler(eng, "P2 Small", "Artifact", player="p2", mv=2)  # mana value under 3
    huge = filler(eng, "P3 Huge", "Creature — Giant", player="p3", mv=6, power=6, toughness=6)
    saga = card(eng, "The Legend of Yangchen // Avatar Yangchen")
    eng.resolve_until_stable()  # entering adds the first lore counter: chapter I
    offered = []

    def pick(choice):
        offered.append({o["label"] for o in choice["options"]})
        return pick_label("P2 Big")(choice)
    answer(eng, pick=pick)
    assert all("Mine Big" not in labels and "P2 Small" not in labels for labels in offered)
    assert big.zone == Zone.EXILE  # every player chose it: exiled once, simultaneously (ruling 2025-10-02)
    assert huge.zone == Zone.BATTLEFIELD and small.zone == Zone.BATTLEFIELD and mine.zone == Zone.BATTLEFIELD


def test_legend_of_yangchen_chapter_one_lets_each_player_choose_nothing():
    eng = game(players=3)
    big = filler(eng, "P2 Big", "Artifact", player="p2", mv=4)
    card(eng, "The Legend of Yangchen // Avatar Yangchen")
    eng.resolve_until_stable()
    answer(eng, pick=lambda choice: "decline")  # "up to one"
    assert big.zone == Zone.BATTLEFIELD


@pytest.mark.parametrize("accept, drawn", [(True, 3), (False, 0)])
def test_legend_of_yangchen_chapter_two_may_have_the_target_opponent_draw_three_then_you_draw_three(accept, drawn):
    eng = game(library=12)
    saga = card(eng, "The Legend of Yangchen // Avatar Yangchen")
    eng.resolve_until_stable()
    answer(eng, pick=lambda choice: "decline")
    h1, h2 = len(_p(eng).hand), len(_p(eng, "p2").hand)
    _lore(eng, saga)
    answer(eng, pick=lambda choice: "yes" if choice["kind"] == "composite_optional" and accept else (
        "decline" if choice["kind"] == "composite_optional" else str(choice["options"][0]["id"])))  # target, then the 'may'
    assert len(_p(eng).hand) == h1 + drawn and len(_p(eng, "p2").hand) == h2 + drawn


def test_legend_of_yangchen_chapter_three_returns_it_transformed_as_avatar_yangchen():
    eng = game(library=12)
    saga = card(eng, "The Legend of Yangchen // Avatar Yangchen")
    eng.resolve_until_stable()
    answer(eng, pick=lambda choice: "decline")
    _lore(eng, saga)
    answer(eng, pick=lambda choice: "decline")
    _lore(eng, saga)
    back = [o for o in eng.state.battlefield if o.name == "Avatar Yangchen"]
    assert len(back) == 1 and back[0].controller_id == "p1" and "Flying" in back[0].card.keywords
