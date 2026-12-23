"""PAR-353 batch 12: hand-authored cards, each executed on the real engine with its real cached card.

RULE 603 (triggers), 608.2 (resolution), 614 (replacement effects), 702.73 (changeling), 110.5a (tapped tokens).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    RICH, activate, answer, attack, card, cast, enter, filler, game, pick_label, main_phase, put_on_battlefield, stack_library, step,
)


def _life(eng, pid):
    return eng.state.player_by_id(pid).life


def _hand(eng, pid="p1"):
    return len(eng.state.player_by_id(pid).hand)


# -- Mutable Explorer ----------------------------------------------------------------------------------------------------

def test_mutable_explorer_creates_a_tapped_mutavault():
    eng = game()
    explorer = card(eng, "Mutable Explorer", zone=Zone.HAND)
    cast(eng, explorer)
    vaults = [o for o in eng.state.battlefield if o.name == "Mutavault"]
    assert len(vaults) == 1 and vaults[0].tapped and vaults[0].controller_id == "p1"
    assert vaults[0].card.is_land
    vaults[0].tapped = False
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 1})
    activate(eng, vaults[0], 0)  # {1}: becomes a 2/2 creature with all creature types
    eng.recompute_continuous_effects()
    assert vaults[0].is_creature and (vaults[0].power, vaults[0].toughness) == (2, 2)


# -- Heliod, the Radiant Dawn // Heliod, the Warped Eclipse ---------------------------------------------------------------

def test_heliod_returns_a_non_god_enchantment_card_from_your_graveyard():
    eng = game()
    p1 = eng.state.player_by_id("p1")
    plain = filler(eng, "Plain Ench", "Enchantment", zone=Zone.GRAVEYARD)
    god = filler(eng, "Some God", "Legendary Enchantment Creature — God", power=2, toughness=2, zone=Zone.GRAVEYARD)
    creature = filler(eng, "Bear Card", "Creature — Bear", power=2, toughness=2, zone=Zone.GRAVEYARD)
    heliod = card(eng, "Heliod, the Radiant Dawn // Heliod, the Warped Eclipse", zone=Zone.HAND)
    cast(eng, heliod)
    answer(eng)
    assert plain in p1.hand and god in p1.graveyard and creature in p1.graveyard


def test_heliod_warped_eclipse_discounts_generic_by_the_cards_opponents_drew_this_turn():
    eng = game()
    heliod = card(eng, "Heliod, the Radiant Dawn // Heliod, the Warped Eclipse")
    assert eng.rules.transform_permanent(heliod) and heliod.name == "Heliod, the Warped Eclipse"
    eng.recompute_continuous_effects()
    state = eng.state
    from mtg_analyzer.game import continuous
    assert continuous.count_selector(state, "p1", "opponents_cards_drawn_this_turn") == 0
    eng.rules.draw(state.player_by_id("p2"), 2)
    eng.rules.draw(state.player_by_id("p1"), 1)  # your own draws don't count
    assert continuous.count_selector(state, "p1", "opponents_cards_drawn_this_turn") == 2
    spell = card(eng, "Divination", zone=Zone.HAND)  # {2}{U}: two generic reduced, never the coloured pip (RULE 118.7)
    p1 = state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many({"U": 1})
    eng.cast_spell(p1, spell)
    eng.resolve_until_stable()
    assert spell.zone == Zone.GRAVEYARD


# -- Visions of Beyond ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("owner,cards,drawn", [("p2", 19, 1), ("p2", 20, 3), ("p1", 20, 3), ("p1", 10, 1)])
def test_visions_of_beyond_draws_three_only_when_a_single_graveyard_has_twenty_cards(owner, cards, drawn):
    eng = game(library=10)
    if owner == "p1" and cards == 10:  # ten in each graveyard: the sum is 20 but no graveyard has twenty
        for pid in ("p1", "p2"):
            for i in range(10):
                filler(eng, f"G{pid}{i}", "Creature", player=pid, zone=Zone.GRAVEYARD)
    else:
        for i in range(cards):
            filler(eng, f"G{i}", "Creature", player=owner, zone=Zone.GRAVEYARD)
    spell = card(eng, "Visions of Beyond", zone=Zone.HAND)
    before = _hand(eng) - 1  # the spell itself leaves the hand
    cast(eng, spell)
    assert _hand(eng) - before == drawn


# -- Spider-Punk ---------------------------------------------------------------------------------------------------------

def _spell_on_stack(eng, player="p2"):
    """``player`` casts Divination and leaves it on the stack (no resolution)."""
    p = eng.state.player_by_id(player)
    spell = card(eng, "Divination", player=player, zone=Zone.HAND)
    main_phase(eng)
    p.mana_pool.add_many(RICH)
    eng.cast_spell(p, spell)
    return spell, eng.state.stack[-1]


@pytest.mark.parametrize("punk", [False, True])
def test_spider_punk_makes_spells_uncounterable(punk):
    eng = game()
    if punk:
        card(eng, "Spider-Punk", player="p2")  # every player's spells, not only its controller's
    spell, item = _spell_on_stack(eng, "p1")
    counter = card(eng, "Counterspell", player="p2", zone=Zone.HAND)
    p2 = eng.state.player_by_id("p2")
    p2.mana_pool.add_many(RICH)
    eng.cast_spell(p2, counter, targets=[item])
    eng.resolve_until_stable()
    assert (spell.zone == Zone.GRAVEYARD) is True  # it resolved or was countered; both end in the graveyard
    assert (_hand(eng, "p1") == 2) is punk  # Divination's two cards drawn only when it was not countered


@pytest.mark.parametrize("punk", [False, True])
def test_spider_punk_makes_abilities_uncounterable(punk):
    eng = game()
    if punk:
        card(eng, "Spider-Punk", player="p2")
    land = filler(eng, "Land", type_line="Land")
    bender = filler(eng, "Bender", power=1, toughness=1)
    eng.rules.earthbend(land, 4, source=bender)
    eng.rules.destroy(land)  # the earthbend delayed return trigger goes on the stack
    eng.rules.put_triggers_on_stack()
    returning = eng.state.stack[-1]
    stifle = card(eng, "Stifle", player="p2", zone=Zone.HAND)
    cast(eng, stifle, targets=[returning])
    assert (land.zone == Zone.BATTLEFIELD) is punk  # Stifle removed the return only without Spider-Punk


# -- Titan's Presence ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("target_power,exiled", [(3, True), (4, True), (5, False)])
def test_titans_presence_exiles_only_a_creature_no_more_powerful_than_the_revealed_card(target_power, exiled):
    eng = game()
    revealed = filler(eng, "Colorless Four", "Creature — Golem", power=4, toughness=4, zone=Zone.HAND)
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=target_power, toughness=9)
    spell = card(eng, "Titan's Presence", zone=Zone.HAND)
    cast(eng, spell, targets=[victim], hand_card_choices=[revealed.instance_id])
    assert spell.zone == Zone.GRAVEYARD
    assert (victim.zone == Zone.EXILE) is exiled
    assert revealed in eng.state.player_by_id("p1").hand  # revealing is not discarding


def test_titans_presence_cannot_be_cast_without_a_colorless_creature_card_to_reveal():
    eng = game()
    filler(eng, "Green Bear", "Creature — Bear", mv=1, power=9, toughness=9, zone=Zone.HAND, mana_cost_string="{G}")
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=1, toughness=1)
    spell = card(eng, "Titan's Presence", zone=Zone.HAND)
    with pytest.raises(ValueError):
        cast(eng, spell, targets=[victim])
    assert victim.zone == Zone.BATTLEFIELD


# -- Sphinx's Tutelage ---------------------------------------------------------------------------------------------------

def _stack_opponent_library(eng, *bodies):
    """``bodies`` are (type_line, mana_cost_string) pairs; the first listed ends up deepest, the last on top."""
    cards = [filler(eng, f"M{i}", t, player="p2", mv=1, mana_cost_string=c, zone=Zone.LIBRARY, **({"power": 1, "toughness": 1} if "Creature" in t else {}))
             for i, (t, c) in enumerate(bodies)]
    stack_library(eng, "p2", *cards)
    return cards


def _graveyard_names(eng, pid="p2"):
    return [o.name for o in eng.state.player_by_id(pid).graveyard]


def test_sphinx_s_tutelage_repeats_while_two_milled_nonland_cards_share_a_color():
    eng = game(library=4)
    card(eng, "Sphinx's Tutelage")
    _stack_opponent_library(
        eng, ("Land", ""), ("Creature — Elf", "{G}"),          # third round: a land and a lone green card -> stops
        ("Creature — Bear", "{R}"), ("Creature — Elf", "{G}"),  # second round: red + green share nothing -> stops here
        ("Creature — Bear", "{1}{R}"), ("Creature — Imp", "{R}"),  # first round: two red cards share red -> repeat
    )
    eng.rules.draw(eng.state.player_by_id("p1"), 1)
    eng.resolve_until_stable()
    answer(eng)  # target opponent
    assert _graveyard_names(eng) == ["M5", "M4", "M3", "M2"]  # two rounds of two; the third never happens


def test_sphinx_s_tutelage_does_not_repeat_for_colorless_or_land_pairs():
    eng = game(library=4)
    card(eng, "Sphinx's Tutelage")
    _stack_opponent_library(eng, ("Creature — Elf", "{G}"), ("Creature — Elf", "{G}"),
                            ("Artifact", "{1}"), ("Artifact", "{1}"))  # colorless share no color
    eng.rules.draw(eng.state.player_by_id("p1"), 1)
    eng.resolve_until_stable()
    answer(eng)
    assert len(eng.state.player_by_id("p2").graveyard) == 2


def test_sphinx_s_tutelage_repeats_per_card_drawn_and_not_for_the_opponents_draws():
    eng = game(library=6)
    card(eng, "Sphinx's Tutelage")
    _stack_opponent_library(eng, *[("Land", "")] * 6)
    eng.rules.draw(eng.state.player_by_id("p2"), 1)
    eng.resolve_until_stable()
    assert len(eng.state.player_by_id("p2").graveyard) == 0
    eng.rules.draw(eng.state.player_by_id("p1"), 2)
    eng.resolve_until_stable()
    answer(eng)
    answer(eng)
    assert len(eng.state.player_by_id("p2").graveyard) == 4


# -- Frontline Medic -----------------------------------------------------------------------------------------------------

def _cast_and_hold(eng, name, player="p1", pool=None, **kw):
    p = eng.state.player_by_id(player)
    spell = card(eng, name, player=player, zone=Zone.HAND)
    main_phase(eng)
    p.mana_pool.add_many(pool if pool is not None else RICH)
    eng.cast_spell(p, spell, **kw)
    return spell, eng.state.stack[-1]


def test_frontline_medic_counters_an_x_spell_unless_its_controller_pays_three():
    eng = game()
    medic = card(eng, "Frontline Medic")
    spell, item = _cast_and_hold(eng, "Hooded Hydra", pool={"G": 2, "C": 1}, x=1)  # {X}{G}{G}, X=1; one mana left, cannot pay {3}
    eng.activate_ability(eng.state.player_by_id("p1"), medic, len(medic.activated_abilities) - 1, targets=[spell])
    eng.resolve_until_stable()
    answer(eng)
    assert medic.zone == Zone.GRAVEYARD  # sacrificed as a cost
    assert spell.zone == Zone.GRAVEYARD  # countered


def test_frontline_medic_lets_the_spell_resolve_when_its_controller_pays_three():
    eng = game()
    medic = card(eng, "Frontline Medic")
    spell, item = _cast_and_hold(eng, "Hooded Hydra", pool={"G": 2, "C": 4}, x=1)
    eng.activate_ability(eng.state.player_by_id("p1"), medic, len(medic.activated_abilities) - 1, targets=[spell])
    eng.resolve_until_stable()
    answer(eng, pick_label("Pay", "Bezahl", "Yes", "Ja"))
    assert spell.zone == Zone.BATTLEFIELD


def test_frontline_medic_cannot_target_a_spell_without_x_in_its_mana_cost():
    eng = game()
    medic = card(eng, "Frontline Medic")
    spell, item = _cast_and_hold(eng, "Divination")
    with pytest.raises(ValueError):
        eng.activate_ability(eng.state.player_by_id("p1"), medic, len(medic.activated_abilities) - 1, targets=[spell])
    assert medic.zone == Zone.BATTLEFIELD


# -- All-Out Assault -----------------------------------------------------------------------------------------------------

def test_all_out_assault_queues_an_additional_combat_and_main_phase_in_a_main_phase_and_untaps_on_the_next_attack():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    assault = card(eng, "All-Out Assault", zone=Zone.HAND)
    cast(eng, assault, pool={"R": 1, "W": 1, "B": 1, "C": 2})
    assert eng.state.pending_extra_combats and eng.state.pending_extra_combats[-1].get("main_phase_too")
    eng.recompute_continuous_effects()
    assert (bear.power, bear.toughness) == (3, 3)
    attack(eng, [bear])  # attacking taps it; the trigger untaps it again
    assert not bear.tapped  # "when you next attack this turn, untap each creature you control"


def test_all_out_assault_does_nothing_extra_outside_a_main_phase():
    eng = game()
    assault = card(eng, "All-Out Assault", zone=Zone.HAND)
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    enter(eng, assault)
    assert not eng.state.pending_extra_combats


# -- Summon: Leviathan ---------------------------------------------------------------------------------------------------

def _leviathan(eng):
    saga = card(eng, "Summon: Leviathan", zone=Zone.HAND)
    cast(eng, saga)
    answer(eng)
    return saga


def test_summon_leviathan_chapter_one_returns_only_creatures_outside_the_five_sea_types():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    foe = filler(eng, "Foe", "Creature — Wizard", player="p2", power=2, toughness=2)
    merfolk = filler(eng, "Fish", "Creature — Merfolk Wizard", power=1, toughness=1)
    serpent = filler(eng, "Snake", "Creature — Serpent", player="p2", power=1, toughness=1)
    _leviathan(eng)
    assert bear.zone == Zone.HAND and foe.zone == Zone.HAND
    assert merfolk.zone == Zone.BATTLEFIELD and serpent.zone == Zone.BATTLEFIELD


def test_summon_leviathan_chapter_two_draws_when_a_sea_creature_attacks_this_turn():
    eng = game()
    saga = _leviathan(eng)
    eng.rules.add_counters(saga, 1, "lore")  # chapter II
    eng.resolve_until_stable()
    answer(eng)
    merfolk = filler(eng, "Fish", "Creature — Merfolk Wizard", power=1, toughness=1)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    hand = _hand(eng)
    attack(eng, [bear])
    assert _hand(eng) == hand  # a Bear attacking does not draw
    eng.state.current_step = "declare_attackers"
    attack(eng, [merfolk])
    assert _hand(eng) == hand + 1


# -- Master of Cruelties -------------------------------------------------------------------------------------------------

def test_master_of_cruelties_sets_an_unblocked_attacked_players_life_to_one_and_deals_no_damage():
    eng = game()
    master = card(eng, "Master of Cruelties")
    attack(eng, [master])
    eng.state.current_step = "declare_blockers"
    eng._fire_unblocked_events()  # RULE 509.1h: no creature blocked it
    eng.resolve_until_stable()
    assert _life(eng, "p2") == 1
    assert master.temp_assign_no_combat_damage


def test_master_of_cruelties_cannot_attack_with_another_creature():
    eng = game()
    master = card(eng, "Master of Cruelties")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    with pytest.raises(ValueError, match="only attack alone"):
        attack(eng, [master, bear])
    assert not master.attacking and not bear.attacking
    attack(eng, [master])  # alone is fine
    assert master.attacking
    with pytest.raises(ValueError, match="only attack alone"):
        eng.state.current_step = "declare_attackers"
        eng.declare_attackers(eng.state.active_player, [{"attacker": bear, "defender": eng.legal_defenders_for(eng.state.active_player)[0]}])


# -- Hooded Hydra --------------------------------------------------------------------------------------------------------

def test_hooded_hydra_gets_five_counters_as_it_turns_face_up_and_survives():
    eng = game()
    hydra = card(eng, "Hooded Hydra")
    eng.rules.turn_face_down(hydra, "morph")
    assert hydra.face_down
    assert eng.rules.turn_face_up(hydra)
    eng.recompute_continuous_effects()
    assert hydra.zone == Zone.BATTLEFIELD  # never a 0/0 for a state-based action (RULE 708.8)
    assert hydra.counters.get("+1/+1") == 5 and (hydra.power, hydra.toughness) == (5, 5)


def test_hooded_hydra_hard_cast_gets_only_x_counters_and_leaves_snakes_when_it_dies():
    eng = game()
    hydra = card(eng, "Hooded Hydra", zone=Zone.HAND)
    cast(eng, hydra, pool={"G": 2, "C": 3}, x=3)
    assert hydra.counters.get("+1/+1") == 3
    eng.rules.destroy(hydra)
    eng.resolve_until_stable()
    snakes = [o for o in eng.state.battlefield if o.name == "Snake"]
    assert len(snakes) == 3 and all((o.power, o.toughness) == (1, 1) for o in snakes)
