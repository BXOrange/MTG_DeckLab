"""PAR-342 milestone 2: ten popular cards whose one open sentence is a static grant, a copy exception, a base-P/T
count or a quoted ability, each executed on the real engine with its real cached card.

RULE 707.9a (a copy's exceptions), 500.8 (additional beginning phase), 702.60a (ripple), 614.1 (replacing the tapped
entry), 613.4b (a base-P/T set), 607.2 / 113.6 (a granted ability), 118.4 / 119.3 (lose life, gain what was lost).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, card, cast, filler, game, main_phase, named


def _enter_as_copy_of(engine, spell, target):
    """Cast ``spell`` and answer its enter-as-copy choice with ``target`` (RULE 614.1c)."""
    cast(engine, spell)
    choice = engine.state.pending_choice
    assert choice and choice["kind"] == "enter_as_copy"
    option = next(o for o in choice["options"] if o.get("instance_id") == target.instance_id)
    engine.resolve_pending_choice(option["id"])
    engine.resolve_until_stable()
    engine.recompute_continuous_effects()
    assert spell.zone == Zone.BATTLEFIELD


def test_auton_soldier_copies_a_creature_without_legendary_as_an_artifact_with_myriad():
    eng = game()
    isamaru = card(eng, "Isamaru, Hound of Konda")  # legendary, white, not an artifact
    assert isamaru.card.is_legendary
    soldier = card(eng, "Auton Soldier", zone=Zone.HAND)
    _enter_as_copy_of(eng, soldier, isamaru)
    assert soldier.is_artifact and soldier.is_creature
    assert "Isamaru" in soldier.name
    assert not soldier.is_legendary
    assert combat.keyword_instances(soldier, "myriad") == 1  # RULE 702.116a: granted by the exception


def test_sakashima_the_impostor_enters_as_a_renamed_legendary_copy_with_the_bounce_ability():
    eng = game(players=2)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    sakashima = card(eng, "Sakashima the Impostor", zone=Zone.HAND)
    _enter_as_copy_of(eng, sakashima, bear)
    assert sakashima.name == "Sakashima the Impostor"
    assert sakashima.is_legendary and sakashima.power == 2 and "Bear" in sakashima.card.type_line
    assert sakashima.activated_abilities, "the granted '{2}{U}{U}: return ~ to its hand at the next end step'"
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 2, "C": 2})
    activate(eng, sakashima, len(sakashima.activated_abilities) - 1)
    assert sakashima.zone == Zone.BATTLEFIELD  # only the delayed trigger bounces it
    eng.state.current_step = "end"
    eng._fire_delayed_triggers("end")
    eng.resolve_until_stable()
    assert sakashima.zone == Zone.HAND


def _pending_effect_option(eng):
    choice = eng.state.pending_choice
    assert choice and choice["kind"] == "effect_option"
    return choice


def test_liliana_of_the_dark_realms_announces_one_target_and_chooses_plus_or_minus_on_resolution():
    # Official ruling 2012-07-01: "you choose only the target creature. You choose whether that creature gets +X/+X
    # or -X/-X when the ability resolves." (RULE 608.2d)
    for pick, expected in (("0", (5, 5)), ("1", None)):
        eng = game()
        for _ in range(3):
            filler(eng, "Swamp", "Basic Land — Swamp")
        liliana = card(eng, "Liliana of the Dark Realms")
        liliana.counters["loyalty"] = 5
        bear = filler(eng, "Bear", "Creature — Bear", player="p2", power=2, toughness=2)
        minus = [i for i, a in enumerate(liliana.activated_abilities) if a.cost.loyalty == -3]
        assert len(minus) == 1  # one ability, not one per half
        main_phase(eng)
        eng.activate_ability(eng.state.player_by_id("p1"), liliana, minus[0], targets=[bear])
        # Announced: the target is on the stack item and nothing has been chosen yet.
        assert eng.state.pending_choice is None
        assert eng.state.stack and bear.power == 2
        eng.resolve_until_stable()
        _pending_effect_option(eng)  # the +/- question is asked only now, at resolution
        eng.resolve_pending_choice(pick)
        eng.resolve_until_stable()
        eng.recompute_continuous_effects()
        if expected:
            assert (bear.power, bear.toughness) == expected  # X = three Swamps you control
        else:
            assert bear.zone != Zone.BATTLEFIELD  # 2/2 with -3/-3 dies (RULE 704.5f)


def test_liliana_modal_ability_does_nothing_when_its_target_is_gone_before_resolution():
    eng = game()
    liliana = card(eng, "Liliana of the Dark Realms")
    liliana.counters["loyalty"] = 5
    bear = filler(eng, "Bear", "Creature — Bear", player="p2", power=2, toughness=2)
    minus = next(i for i, a in enumerate(liliana.activated_abilities) if a.cost.loyalty == -3)
    main_phase(eng)
    eng.activate_ability(eng.state.player_by_id("p1"), liliana, minus, targets=[bear])
    eng.state.battlefield.remove(bear)  # removed in response (RULE 608.2b: it fizzles, nothing is asked)
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None


def test_pemmins_aura_chooses_plus_or_minus_on_resolution_not_at_activation():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    aura = card(eng, "Pemmin's Aura")
    aura.attached_to = bear.instance_id
    bear.attachments = getattr(bear, "attachments", [])
    eng.recompute_continuous_effects()
    modal = [i for i, a in enumerate(aura.activated_abilities) if "{1}" in str(a.cost.mana)]
    assert len(modal) == 1
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 1})
    main_phase(eng)
    eng.activate_ability(eng.state.player_by_id("p1"), aura, modal[0])
    assert eng.state.pending_choice is None and (bear.power, bear.toughness) == (2, 2)
    eng.resolve_until_stable()
    _pending_effect_option(eng)
    eng.resolve_pending_choice("1")
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (bear.power, bear.toughness) == (1, 3)


def test_brightling_pumps_itself_with_the_choice_made_at_resolution():
    eng = game()
    bright = card(eng, "Brightling")
    bright.card.power, bright.card.toughness = 3, 3
    modal = [i for i, a in enumerate(bright.activated_abilities)
             if any(type(e).__name__ == "ChooseEffectOnResolutionEffect" for e in a.effects)]
    assert len(modal) == 1
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 1})
    main_phase(eng)
    eng.activate_ability(eng.state.player_by_id("p1"), bright, modal[0])
    eng.resolve_until_stable()
    _pending_effect_option(eng)
    eng.resolve_pending_choice("0")
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (bright.power, bright.toughness) == (4, 2)


def test_toxrill_shrinks_each_creature_you_dont_control_by_its_own_slime_counters():
    eng = game()
    card(eng, "Toxrill, the Corrosive")
    marked = filler(eng, "Marked", "Creature — Bear", player="p2", power=5, toughness=5)
    marked.counters["slime"] = 2
    clean = filler(eng, "Clean", "Creature — Bear", player="p2", power=5, toughness=5)
    mine = filler(eng, "Mine", "Creature — Bear", player="p1", power=5, toughness=5)
    mine.counters["slime"] = 3
    eng.recompute_continuous_effects()
    assert (marked.power, marked.toughness) == (3, 3)
    assert (clean.power, clean.toughness) == (5, 5)
    assert (mine.power, mine.toughness) == (5, 5)  # "creatures you don't control"


def _steps_of_turn(engine, turn, limit=120):
    seen = []
    for _ in range(limit):
        ran = engine.advance_step()
        assert ran is not None
        if engine.state.internal_turn.number == turn:
            seen.append(ran[1])
        if engine.state.internal_turn.number > turn:
            break
    return seen


def test_sphinx_of_the_second_sun_adds_a_beginning_phase_after_each_of_your_postcombat_mains():
    eng = game()
    card(eng, "Sphinx of the Second Sun")
    steps = _steps_of_turn(eng, 1)
    assert "main2" in steps
    after_main2 = steps[steps.index("main2") + 1:]
    assert after_main2[:3] == ["untap", "upkeep", "draw"], after_main2  # RULE 500.8: directly after the phase


def test_pupu_ufo_sets_only_its_base_power_to_the_number_of_towns_until_end_of_turn():
    eng = game()
    ufo = card(eng, "PuPu UFO")
    assert (ufo.power, ufo.toughness) == (0, 4)
    for name in ("Town A", "Town B", "Town C"):
        filler(eng, name, "Land — Town")
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 3})
    activate(eng, ufo, 1)
    eng.recompute_continuous_effects()
    assert (ufo.power, ufo.toughness) == (3, 4)
    filler(eng, "Town D", "Land — Town")
    eng.recompute_continuous_effects()
    assert ufo.power == 4  # RULE 613.4b: the count is read live, not frozen at resolution
    _steps_of_turn(eng, 1)  # RULE 514.2: "until end of turn" ends in the cleanup step
    eng.recompute_continuous_effects()
    assert ufo.power == 0


def test_thrumming_stone_gives_every_spell_you_cast_ripple_4():
    eng = game()
    card(eng, "Thrumming Stone")
    spell = card(eng, "Lightning Bolt", zone=Zone.HAND)  # no printed ripple: only the Stone gives it
    match = card(eng, "Lightning Bolt", zone=Zone.LIBRARY)
    opponent = eng.state.player_by_id("p2")
    main_phase(eng)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("R", 1)
    eng.cast_spell(p1, spell, targets=[opponent])
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice["kind"] == "ripple_reveal" and choice["count"] == 4  # RULE 702.60a
    eng.resolve_pending_choice("reveal")
    assert eng.state.pending_choice["kind"] == "play_during_resolution"
    eng.play_resolution_card(p1, match, targets=[opponent])
    # The rippled copy is itself cast, so the Stone's ripple triggers again (RULE 702.60a); decline that one.
    for _ in range(3):
        answer(eng, pick=lambda c: "decline" if c["kind"] == "ripple_reveal" else None, limit=8)
        eng.resolve_until_stable()
    assert match.zone == Zone.GRAVEYARD and spell.zone == Zone.GRAVEYARD
    assert opponent.life == 20 - 6  # both bolts, cast once and rippled once


def test_thrumming_stone_does_not_help_opponents_spells():
    eng = game()
    card(eng, "Thrumming Stone", player="p1")
    spell = card(eng, "Lightning Bolt", player="p2", zone=Zone.HAND)
    main_phase(eng)
    eng.state.active_player_index = 1
    p2 = eng.state.player_by_id("p2")
    p2.mana_pool.add("R", 1)
    eng.cast_spell(p2, spell, targets=[eng.state.player_by_id("p1")])
    eng.resolve_until_stable()
    assert not (eng.state.pending_choice and eng.state.pending_choice["kind"] == "ripple_reveal")


def test_ichormoon_gauntlet_gives_your_planeswalkers_proliferate_and_the_extra_turn_ultimate():
    eng = game()
    card(eng, "Ichormoon Gauntlet")
    walker = card(eng, "Liliana of the Dark Realms")
    walker.counters["loyalty"] = 12
    theirs = card(eng, "Liliana of the Dark Realms", player="p2")
    eng.recompute_continuous_effects()
    granted = {a.cost.loyalty: i for i, a in enumerate(walker.granted_activated_abilities)}
    assert sorted(granted) == [-12, 0]
    assert not theirs.granted_activated_abilities
    base = len(walker.activated_abilities)
    marker = filler(eng, "Marked", "Creature — Bear", power=1, toughness=1)
    marker.counters["+1/+1"] = 1
    activate(eng, walker, base + granted[0])
    answer(eng, limit=6)
    eng.resolve_until_stable()
    assert marker.counters.get("+1/+1") == 2  # proliferate
    walker.activated_loyalty_this_turn = False
    before = len(eng.state.extra_turns)
    activate(eng, walker, base + granted[-12])
    assert len(eng.state.extra_turns) == before + 1  # RULE 500.7
    assert walker.counters["loyalty"] == 1  # 12, proliferated to 13, minus 12


@pytest.mark.parametrize("x", [3])
def test_debt_to_the_deathless_drains_two_times_x_from_each_opponent_and_gains_what_was_lost(x):
    eng = game(players=3)
    debt = card(eng, "Debt to the Deathless", zone=Zone.HAND)
    main_phase(eng)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, debt, x=x)
    eng.resolve_until_stable()
    assert eng.state.player_by_id("p2").life == 20 - 2 * x
    assert eng.state.player_by_id("p3").life == 20 - 2 * x
    assert p1.life == 20 + 4 * x  # "you gain life equal to the life lost this way": both opponents' losses


def _tapped_lands(with_gond_gate):
    eng = game()
    main_phase(eng)
    if with_gond_gate:
        card(eng, "Gond Gate")
    lands = {
        "gate": filler(eng, "Tapped Gate", "Land — Gate", zone=Zone.HAND, oracle_text="Tapped Gate enters tapped."),
        "cave": filler(eng, "Tapped Cave", "Land", zone=Zone.HAND, oracle_text="Tapped Cave enters tapped."),
        "theirs": filler(eng, "Their Gate", "Land — Gate", player="p2", zone=Zone.HAND,
                         oracle_text="Their Gate enters tapped."),
    }
    result = {}
    for key, owner in (("gate", "p1"), ("cave", "p1"), ("theirs", "p2")):
        player = eng.state.player_by_id(owner)
        player.lands_played_this_turn = 0
        eng.state.active_player_index = 0 if owner == "p1" else 1
        result[key] = eng.play_land(player, lands[key]).tapped
    return result


def test_gate_that_enters_tapped_is_tapped_without_gond_gate():
    assert _tapped_lands(False) == {"gate": True, "cave": True, "theirs": True}


def test_gond_gate_makes_only_your_gates_enter_untapped():
    # RULE 614.1: "Gates you control enter untapped" overrides the Gate's own tapped entry; a non-Gate land and the
    # opponent's Gate are untouched.
    assert _tapped_lands(True) == {"gate": False, "cave": True, "theirs": True}


def test_gond_gate_itself_enters_untapped():
    eng = game()
    main_phase(eng)
    gate = card(eng, "Gond Gate", zone=Zone.HAND)
    played = eng.play_land(eng.state.player_by_id("p1"), gate)
    assert played.tapped is False


def test_rakalite_returns_itself_to_hand_at_the_next_end_step():
    # The delayed "return ~ to its owner's hand at the beginning of the next end step" row also serves a printed ability.
    eng = game()
    rakalite = card(eng, "Rakalite")
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 2})
    activate(eng, rakalite, 0, targets=[eng.state.player_by_id("p1")])
    assert rakalite.zone == Zone.BATTLEFIELD
    eng.state.current_step = "end"
    eng._fire_delayed_triggers("end")
    eng.resolve_until_stable()
    assert rakalite.zone == Zone.HAND
