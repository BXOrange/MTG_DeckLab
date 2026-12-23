"""PAR-353 batch 9: declarative shards (ENG-80) executed on the real engine with real cached cards.

RULE 509.1c (must be blocked), 603 (triggers), 608.2 (resolution).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.game import combat
from tests.support.deck_batch import RICH, activate, card, filler, game, main_phase


# -- Anzrag, the Quake-Mole ---------------------------------------------------------------------------------------------

def test_anzrag_activation_makes_it_must_be_blocked_this_turn():
    eng = game()
    anzrag = card(eng, "Anzrag, the Quake-Mole")
    eng.recompute_continuous_effects()
    assert not combat.has(anzrag, "must_be_blocked")
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    activate(eng, anzrag)
    eng.recompute_continuous_effects()
    assert combat.has(anzrag, "must_be_blocked")
    assert not combat.has(filler(eng, "Other", "Creature", power=1, toughness=1), "must_be_blocked")


def test_anzrag_blocked_untaps_your_creatures_and_adds_a_combat():
    eng = game()
    anzrag = card(eng, "Anzrag, the Quake-Mole")
    tapped = filler(eng, "Tapped", "Creature", power=1, toughness=1)
    tapped.tapped = True
    blocker = filler(eng, "Blocker", "Creature", player="p2", power=1, toughness=1)
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    eng.declare_attackers(eng.state.active_player, [{"attacker": anzrag, "defender": eng.legal_defenders_for(eng.state.active_player)[0]}])
    eng.resolve_until_stable()
    eng.state.current_step = "declare_blockers"
    eng.declare_blockers(eng.state.player_by_id("p2"), [{"blocker": blocker, "attacker": anzrag}])
    eng.resolve_until_stable()
    assert not tapped.tapped
    assert eng.state.pending_extra_combats  # RULE 500.8: the additional combat is queued after this phase


# -- Urabrask's Forge ---------------------------------------------------------------------------------------------------

def test_urabrasks_forge_makes_a_growing_x_over_1_token_and_sacrifices_it_at_end_step():
    from tests.support.deck_batch import step
    eng = game()
    forge = card(eng, "Urabrask's Forge")
    for turn in (1, 2):
        step(eng, "begin_combat")
        tokens = [o for o in eng.state.battlefield if o.is_token]
        eng.recompute_continuous_effects()
        newest = tokens[-1]
        # RULE 111.4: X is measured as the token is created, after the counter was placed.
        assert forge.counters["oil"] == turn
        assert (newest.power, newest.toughness) == (turn, 1)
        assert {"trample", "haste"} <= set(newest.granted_keywords) | set(newest.intrinsic_keywords)
        step(eng, "end")
        assert newest not in eng.state.battlefield


# -- shared helpers ------------------------------------------------------------------------------------------------------

def _cast_from_hand(eng, name, choice=None, player="p1"):
    """Cast ``name`` from hand and answer its as-enters choice (``choice`` is a label substring)."""
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import answer, cast
    obj = card(eng, name, player, zone=Zone.HAND)
    cast(eng, obj)
    answer(eng, (lambda c: next((str(o["id"]) for o in c.get("options") or []
                                 if choice in (str(o["id"]), str(o.get("label")))), None)) if choice else None)
    eng.resolve_until_stable()
    return obj


def _put_in_graveyard(eng, n, player="p1", type_line="Artifact"):
    from mtg_analyzer.models.game.game_object import Zone
    return [filler(eng, f"Gy{i}", type_line, player=player, zone=Zone.GRAVEYARD) for i in range(n)]


# -- Mirrodin Besieged --------------------------------------------------------------------------------------------------

def test_mirrodin_besieged_mirran_makes_a_myr_per_artifact_spell_and_not_the_phyrexian_loot():
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import cast, step
    eng = game()
    siege = _cast_from_hand(eng, "Mirrodin Besieged", "Mirran")
    assert siege.chosen_mode == "mirran"
    cast(eng, filler(eng, "Rock", "Artifact", mv=1, zone=Zone.HAND))
    cast(eng, filler(eng, "Bear", "Creature — Bear", mv=1, power=1, toughness=1, zone=Zone.HAND))
    myr = [o for o in eng.state.battlefield if o.is_token and o.name == "Myr"]
    assert len(myr) == 1 and (myr[0].power, myr[0].toughness) == (1, 1)
    hand = len(eng.state.player_by_id("p1").hand)
    step(eng, "end")
    assert len(eng.state.player_by_id("p1").hand) == hand  # the Phyrexian mode is not active


def test_mirrodin_besieged_phyrexian_loots_each_end_step_and_wins_at_fifteen_artifact_cards():
    from tests.support.deck_batch import answer, step
    eng = game()
    _cast_from_hand(eng, "Mirrodin Besieged", "Phyrexian")
    foe = eng.state.player_by_id("p2")
    _put_in_graveyard(eng, 13)
    step(eng, "end")
    answer(eng)
    assert foe.life > 0 and not foe.has_lost  # 13 artifact cards (+ the looted one) is below fifteen
    _put_in_graveyard(eng, 3)
    step(eng, "end")
    answer(eng)
    assert foe.has_lost


# -- Gauntlet of Power --------------------------------------------------------------------------------------------------

def _red(eng, name, player="p1"):
    return filler(eng, name, "Creature — Goblin", player=player, power=1, toughness=1, mana_cost_string="{R}", mv=1)


def test_gauntlet_of_power_doubles_basic_land_mana_of_the_chosen_color_for_every_player():
    eng = game()
    gauntlet = _cast_from_hand(eng, "Gauntlet of Power", "R")
    assert gauntlet.chosen_color == "R"
    mountain, island = card(eng, "Mountain"), card(eng, "Island")
    foe_mountain = card(eng, "Mountain", "p2")
    nonbasic = card(eng, "Stomping Ground")  # a nonbasic land that can tap for {R}
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")

    def tapped(player, land, color):
        before = player.mana_pool.pool[color]
        eng.tap_for_mana(player, land)
        eng.resolve_until_stable()
        return player.mana_pool.pool[color] - before

    assert tapped(p1, mountain, "R") == 2  # RULE 605.1b: the land's own mana plus the additional one
    before = p1.mana_pool.pool["R"]
    assert tapped(p2, foe_mountain, "R") == 2 and p1.mana_pool.pool["R"] == before  # the tapper adds it
    assert tapped(p1, island, "U") == 1
    assert tapped(p1, nonbasic, "R") == 1  # nonbasic: no additional mana


def test_gauntlet_of_power_pumps_creatures_of_the_chosen_color_of_either_player():
    eng = game()
    _cast_from_hand(eng, "Gauntlet of Power", "R")
    mine, theirs = _red(eng, "Red Mine"), _red(eng, "Red Theirs", "p2")
    plain = filler(eng, "Colorless", "Creature — Golem", power=1, toughness=1)
    eng.recompute_continuous_effects()
    assert (mine.power, theirs.power, plain.power) == (2, 2, 1)


# -- Karn, Legacy Reforged ----------------------------------------------------------------------------------------------

def test_karn_legacy_reforged_adds_artifact_only_mana_that_lasts_the_turn():
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import step
    eng = game()
    karn = card(eng, "Karn, Legacy Reforged")
    filler(eng, "Rock", "Artifact", mv=2)
    eng.recompute_continuous_effects()
    assert (karn.power, karn.toughness) == (5, 5)  # greatest mana value among artifacts you control, Karn included
    p1 = eng.state.player_by_id("p1")
    step(eng, "upkeep")
    assert p1.mana_pool.total() == 2  # one {C} per artifact: Karn and the Rock
    pool = p1.mana_pool
    # RULE 605.3a: the restriction rides the mana: a nonartifact spell cannot be paid with it, an artifact spell can.
    main_phase(eng)
    sorcery = filler(eng, "Colorless Sorcery", "Sorcery", mv=1, zone=Zone.HAND)
    with pytest.raises(Exception):
        eng.cast_spell(p1, sorcery)
    assert sorcery.zone == Zone.HAND and pool.total() == 2
    # RULE 500.4: it survives the end of a step, and is lost when the turn ends.
    pool.empty()
    assert pool.total() == 2
    rock = filler(eng, "Cheap Rock", "Artifact", mv=1, zone=Zone.HAND)
    eng.cast_spell(p1, rock)
    eng.resolve_until_stable()
    assert rock.zone == Zone.BATTLEFIELD and pool.total() == 1
    pool.empty(expire=("end_of_turn",))
    assert pool.total() == 0


# -- The Queen of Dale --------------------------------------------------------------------------------------------------

def test_queen_of_dale_recruits_only_on_each_opponents_first_noncreature_spell_of_the_turn():
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import answer, cast
    eng = game()
    card(eng, "The Queen of Dale")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    spare = filler(eng, "Spare Spell", "Sorcery", mv=2, zone=Zone.HAND)  # the nonland card to discard
    soldiers = lambda: [o for o in eng.state.battlefield if o.is_token and o.has_subtype("Soldier")]

    cast(eng, filler(eng, "Their Creature", "Creature — Bear", player="p2", power=1, toughness=1, zone=Zone.HAND,
                      keywords=["Flash"], oracle_text="Flash"))
    assert not soldiers()  # a creature spell is not a noncreature spell
    cast(eng, filler(eng, "Their Instant", "Instant", player="p2", zone=Zone.HAND))
    assert eng.state.pending_choice["kind"] == "recruit"  # RULE 701.70a: draw, then choose the discard
    answer(eng, lambda c: str(next(o["id"] for o in c["options"] if o["label"] == "Spare Spell")))
    assert len(soldiers()) == 1 and spare.zone == Zone.GRAVEYARD  # a nonland discard makes the token
    hand = len(p1.hand)
    cast(eng, filler(eng, "Their Second Instant", "Instant", player="p2", zone=Zone.HAND))
    assert eng.state.pending_choice is None and len(p1.hand) == hand and len(soldiers()) == 1  # only the first
    cast(eng, filler(eng, "Our Sorcery", "Sorcery", zone=Zone.HAND))
    assert len(soldiers()) == 1  # your own spells never trigger it


# -- Twinferno ----------------------------------------------------------------------------------------------------------

def _twinferno(eng, mode, targets=None):
    from mtg_analyzer.models.game.game_object import Zone
    obj = card(eng, "Twinferno", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, obj, mode=[mode], targets=targets)
    eng.resolve_until_stable()
    return obj


def test_twinferno_copies_only_the_next_instant_or_sorcery_you_cast_this_turn():
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import answer, cast
    eng = game()
    _twinferno(eng, 0)
    foe = eng.state.player_by_id("p2")
    cast(eng, filler(eng, "Bear Cub", "Creature — Bear", power=1, toughness=1, zone=Zone.HAND))
    bolt = card(eng, "Lightning Bolt", zone=Zone.HAND)
    cast(eng, bolt, targets=[foe])
    answer(eng)  # the copy's "you may choose new targets" prompt, if any
    eng.resolve_until_stable()
    assert foe.life == 20 - 3 - 3  # RULE 707.10: the original and the copy both resolve
    bolt2 = card(eng, "Lightning Bolt", zone=Zone.HAND)
    cast(eng, bolt2, targets=[foe])
    answer(eng)
    assert foe.life == 20 - 3 - 3 - 3  # only the next one was copied


def test_twinferno_second_mode_gives_a_creature_double_strike_until_end_of_turn():
    eng = game()
    bear = filler(eng, "Bear Cub", "Creature — Bear", power=2, toughness=2)
    _twinferno(eng, 1, targets=[bear])
    eng.recompute_continuous_effects()
    assert combat.has(bear, "double_strike")


# -- Lich-Knights' Conquest ---------------------------------------------------------------------------------------------

def test_lich_knights_conquest_returns_as_many_creature_cards_as_it_sacrificed():
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import cast
    eng = game()
    rocks = [filler(eng, f"Rock{i}", "Artifact") for i in range(2)]
    token = filler(eng, "Spirit Token", "Creature — Spirit", power=1, toughness=1)
    token.is_token = True
    keep = filler(eng, "Plain Land", "Land")  # not an artifact, enchantment or token: never offered
    dead = [filler(eng, f"Dead{i}", "Creature — Bear", power=1, toughness=1, zone=Zone.GRAVEYARD) for i in range(3)]
    cast(eng, card(eng, "Lich-Knights' Conquest", zone=Zone.HAND))
    options = {o["label"] for o in eng.state.pending_choice["options"]}
    assert {"Rock0", "Rock1", "Spirit Token"} <= options and "Plain Land" not in options
    eng.resolve_pending_choice(str(rocks[0].instance_id))
    eng.resolve_pending_choice(str(token.instance_id))
    eng.resolve_pending_choice("decline")  # stop at two: "any number of"
    assert eng.state.pending_choice["action"] == "return_from_graveyard" and eng.state.pending_choice["count"] == 2
    eng.resolve_pending_choice(str(dead[0].instance_id))
    eng.resolve_pending_choice(str(dead[2].instance_id))
    eng.resolve_until_stable()
    on_bf = {o.name for o in eng.state.battlefield}
    assert {"Dead0", "Dead2", "Rock1", "Plain Land"} <= on_bf and "Dead1" not in on_bf  # that many, no more
    assert rocks[0].zone == Zone.GRAVEYARD and keep.zone == Zone.BATTLEFIELD


# -- Yuriko, the Tiger's Shadow -----------------------------------------------------------------------------------------

def _yuriko_in_command_zone():
    from mtg_analyzer.models.game.game_object import Zone
    eng = game()
    yuriko = card(eng, "Yuriko, the Tiger's Shadow", zone=Zone.COMMAND)
    yuriko.is_commander = True
    attacker = filler(eng, "Sneak", "Creature — Human Rogue", power=1, toughness=1)
    attack(eng, [attacker])
    eng.state.current_step = "declare_blockers"
    eng.declare_blockers(eng.state.player_by_id("p2"), [])
    return eng, yuriko, attacker


def attack(eng, attackers):
    from tests.support.deck_batch import attack as _attack
    _attack(eng, attackers)


def test_yuriko_commander_ninjutsu_comes_from_the_command_zone_and_returns_the_attacker():
    from mtg_analyzer.models.game.game_object import Zone
    eng, yuriko, attacker = _yuriko_in_command_zone()
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    offers = [a for a in eng.legal_actions(p1) if a.get("type") == "ninjutsu" and a["instance_id"] == yuriko.instance_id]
    assert offers, "commander ninjutsu is offered from the command zone"
    eng.ninjutsu(p1, yuriko, attacker)
    eng.resolve_until_stable()
    assert yuriko.zone == Zone.BATTLEFIELD and yuriko.tapped and yuriko.attacking  # RULE 702.49a
    assert attacker.zone == Zone.HAND  # the unblocked attacker was the return cost
    assert yuriko not in p1.command


def test_yuriko_ninja_hit_reveals_the_top_card_into_hand_and_drains_its_mana_value():
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import stack_library
    eng, yuriko, attacker = _yuriko_in_command_zone()
    p1, foe = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    top = filler(eng, "Top Card", "Creature — Bear", mv=3, power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    p1.mana_pool.add_many(RICH)
    eng.ninjutsu(p1, yuriko, attacker)
    eng.resolve_until_stable()
    _combat_damage(eng)
    assert top in p1.hand and foe.life == 20 - yuriko.power - 3  # the damage itself, then life loss equal to MV 3


def _combat_damage(eng):
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()


# -- Aclazotz, Deepest Betrayal // Temple of the Dead -------------------------------------------------------------------

def _aclazotz_attack(opp_hand):
    from mtg_analyzer.models.game.game_object import Zone
    eng = game()
    aclazotz = card(eng, "Aclazotz, Deepest Betrayal // Temple of the Dead")
    foe = eng.state.player_by_id("p2")
    for name, type_line in opp_hand:
        filler(eng, name, type_line, player="p2", zone=Zone.HAND)
    attack(eng, [aclazotz])
    return eng, aclazotz, foe


def test_aclazotz_attack_makes_each_opponent_discard_and_a_discarded_land_makes_a_bat():
    eng, aclazotz, foe = _aclazotz_attack([("Their Land", "Land")])
    hand = len(eng.state.player_by_id("p1").hand)
    assert not foe.hand  # the one card was discarded
    bats = [o for o in eng.state.battlefield if o.is_token and o.name == "Bat"]
    assert len(bats) == 1 and len(eng.state.player_by_id("p1").hand) == hand  # they could discard: no draw for us


def test_aclazotz_attack_draws_you_a_card_for_each_opponent_who_cannot_discard():
    eng, aclazotz, foe = _aclazotz_attack([])
    # RULE 608.2c: the draw happened as the trigger resolved (the attack helper resolves it)
    p1 = eng.state.player_by_id("p1")
    assert len(p1.hand) == 1 and not [o for o in eng.state.battlefield if o.is_token]


def test_aclazotz_returns_tapped_and_transformed_when_it_dies_and_the_temple_can_transform_back():
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import activate
    eng = game()
    aclazotz = card(eng, "Aclazotz, Deepest Betrayal // Temple of the Dead")
    eng.rules.destroy(aclazotz)
    eng.resolve_until_stable()
    temple = next(o for o in eng.state.battlefield if o.owner_id == "p1" and o.transformed)
    assert temple.name == "Temple of the Dead" and temple.tapped and temple.is_land
    # {2}{B},{T}: Transform: only as a sorcery and only if a player has one or fewer cards in hand.
    temple.tapped = False
    p1, foe = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    for owner in ("p1", "p2"):
        for i in range(3):
            filler(eng, f"Card{owner}{i}", "Sorcery", player=owner, zone=Zone.HAND)
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    with pytest.raises(Exception):
        eng.activate_ability(p1, temple, 0)
    assert temple.transformed
    foe.hand.pop(); foe.hand.pop()  # now an opponent has one card
    activate(eng, temple, 0)
    assert not temple.transformed and temple.name.startswith("Aclazotz")


# -- Molten Echoes ------------------------------------------------------------------------------------------------------

def _echoes_with_type(eng, chosen="Goblin"):
    echoes = card(eng, "Molten Echoes")
    echoes.chosen_type = chosen  # the as-enters choice (`choose_creature_type_on_enter`), already made
    return echoes


def test_molten_echoes_copies_a_nontoken_creature_of_the_chosen_type_with_haste_and_exiles_it_at_end_step():
    from mtg_analyzer.models.game.game_object import Zone
    eng = game()
    _echoes_with_type(eng)
    from tests.support.deck_batch import enter
    goblin = filler(eng, "Gob", "Creature — Goblin", power=2, toughness=2)
    enter(eng, goblin)
    eng.resolve_until_stable()
    copies = [o for o in eng.state.battlefield if o.is_token and o.name == "Gob"]
    assert len(copies) == 1
    eng.recompute_continuous_effects()
    assert combat.has(copies[0], "haste")
    from tests.support.deck_batch import step
    step(eng, "end")  # RULE 603.7: the delayed exile fires at the beginning of the next end step
    assert copies[0].zone != Zone.BATTLEFIELD and goblin.zone != Zone.EXILE


def test_molten_echoes_ignores_tokens_other_types_and_opponents_creatures():
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import enter
    eng = game()
    _echoes_with_type(eng)
    for name, tl, owner in (("Elf", "Creature — Elf", "p1"), ("TheirGob", "Creature — Goblin", "p2")):
        enter(eng, filler(eng, name, tl, player=owner, power=1, toughness=1, zone=Zone.HAND))
        eng.resolve_until_stable()
    assert not [o for o in eng.state.battlefield if o.is_token]


# -- Bloodsoaked Insight // Sanguine Morass -----------------------------------------------------------------------------

def _cast_insight(eng):
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import cast, stack_library
    foe = eng.state.player_by_id("p2")
    tops = [filler(eng, f"Top{i}", "Creature", mv=2, power=1, toughness=1, player="p2", zone=Zone.LIBRARY) for i in range(3)]
    stack_library(eng, "p2", *tops)
    insight = card(eng, "Bloodsoaked Insight // Sanguine Morass", zone=Zone.HAND)
    cast(eng, insight, targets=[foe])
    return insight, tops, foe


def test_bloodsoaked_insight_exiles_the_opponents_top_three_and_lets_you_play_them_with_any_mana():
    from mtg_analyzer.models.game.game_object import Zone
    eng = game()
    _, tops, foe = _cast_insight(eng)
    assert all(t.zone == Zone.EXILE for t in tops)  # RULE 406: the opponent's top three cards, exiled
    clocks = eng.state.temp_play_permission_clocks
    assert all(t.instance_id in clocks for t in tops)  # the permission expires at the end of your next turn (RULE 611.2b)


def test_bloodsoaked_insight_costs_one_less_for_each_life_your_opponents_lost_this_turn():
    from mtg_analyzer.models.game.game_object import Zone
    eng = game()
    foe = eng.state.player_by_id("p2")
    eng.rules.lose_life(foe, 5)  # RULE 119.3: five life lost by an opponent this turn -> {7} becomes {2}
    insight = card(eng, "Bloodsoaked Insight // Sanguine Morass", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many({"B": 2})
    eng.cast_spell(p1, insight, targets=[foe])
    eng.resolve_until_stable()
    assert insight.zone == Zone.GRAVEYARD  # cast and resolved for just two mana


# -- Ashiok, Dream Render -----------------------------------------------------------------------------------------------

def test_ashiok_blocks_opponents_own_searches_but_not_effects_you_control():
    eng = game()
    card(eng, "Ashiok, Dream Render")
    p1, foe = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    eng.recompute_continuous_effects()
    # RULE 701.23: "Spells and abilities your opponents control can't cause their controller to search their library."
    eng.rules.context.resolving_controller_id = "p2"
    assert eng.rules.is_search_prohibited_for(foe)
    eng.rules.context.resolving_controller_id = "p1"  # an effect you control may still make that opponent search
    assert not eng.rules.is_search_prohibited_for(foe)
    eng.rules.context.resolving_controller_id = "p2"
    assert not eng.rules.is_search_prohibited_for(p1)


def test_ashiok_minus_one_mills_four_and_exiles_every_opponents_graveyard():
    from mtg_analyzer.models.game.game_object import Zone
    eng = game()
    ashiok = card(eng, "Ashiok, Dream Render")
    foe = eng.state.player_by_id("p2")
    old = filler(eng, "Old", "Creature", player="p2", zone=Zone.GRAVEYARD)
    mine = filler(eng, "Mine", "Creature", zone=Zone.GRAVEYARD)
    main_phase(eng)
    activate(eng, ashiok, 0, targets=[foe])
    eng.resolve_until_stable()
    assert old.zone == Zone.EXILE and mine.zone == Zone.GRAVEYARD
    assert not [o for o in foe.graveyard if o is old]
