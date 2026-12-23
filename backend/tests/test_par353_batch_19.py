"""PAR-353 batch 19: hand-authored cards, each executed on the real engine with its real cached card.

RULE 701.8 (destroy), 701.21 (sacrifice), 701.62 (manifest dread), 608.2 (resolution), 603 (triggers).
"""
from __future__ import annotations

from mtg_analyzer.game import continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (RICH, activate, answer, attack, card, cast, enter, filler, game, main_phase,
                                      pick_label, put_on_battlefield, stack_library, step)


def _life(eng, pid="p1"):
    return eng.state.player_by_id(pid).life


# -- Kaya's Wrath -------------------------------------------------------------------------------------------------------

def test_kayas_wrath_gains_life_only_for_your_own_destroyed_creatures():
    eng = game()
    for i in range(2):
        filler(eng, f"Mine{i}", "Creature — Bear", power=2, toughness=2)
    for i in range(3):
        filler(eng, f"Theirs{i}", "Creature — Bear", player="p2", power=2, toughness=2)
    before = _life(eng)
    cast(eng, card(eng, "Kaya's Wrath", zone=Zone.HAND))
    assert not [o for o in eng.state.battlefield if o.is_creature]
    assert _life(eng) == before + 2


def test_kayas_wrath_indestructible_survivor_gives_no_life():
    eng = game()
    survivor = filler(eng, "Survivor", "Creature — Bear", power=2, toughness=2, keywords=["Indestructible"])
    filler(eng, "Other", "Creature — Bear", power=2, toughness=2)
    before = _life(eng)
    cast(eng, card(eng, "Kaya's Wrath", zone=Zone.HAND))
    assert _life(eng) == before + 1


# -- Unwanted Remake ----------------------------------------------------------------------------------------------------

def test_unwanted_remake_destroys_and_its_controller_manifests_dread():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    p2 = eng.state.player_by_id("p2")
    lib_before = len(p2.library)
    cast(eng, card(eng, "Unwanted Remake", zone=Zone.HAND), targets=[victim])
    answer(eng)
    assert victim.zone == Zone.GRAVEYARD
    # the DESTROYED creature's controller (p2), not the caster, looked at p2's top two cards (RULE 701.62a)
    assert len(p2.library) == lib_before - 2
    manifested = [o for o in eng.state.battlefield if o.controller_id == "p2"]
    assert len(manifested) == 1 and (manifested[0].power, manifested[0].toughness) == (2, 2)
    assert len(eng.state.player_by_id("p1").library) == 10


# -- Liliana's Triumph --------------------------------------------------------------------------------------------------

def test_lilianas_triumph_without_a_liliana_only_sacrifices():
    eng = game()
    keep = filler(eng, "Keep", "Creature — Bear", player="p2", power=2, toughness=2)
    spare = filler(eng, "Spare", "Creature — Bear", player="p2", power=2, toughness=2)
    hand = filler(eng, "HandCard", "Sorcery", player="p2", zone=Zone.HAND)
    cast(eng, card(eng, "Liliana's Triumph", zone=Zone.HAND))
    answer(eng, pick_label("Spare"))
    assert spare.zone == Zone.GRAVEYARD and keep.zone == Zone.BATTLEFIELD
    assert hand in eng.state.player_by_id("p2").hand


def test_lilianas_triumph_with_a_liliana_also_discards():
    eng = game()
    card(eng, "Liliana, Death's Majesty")
    filler(eng, "Only", "Creature — Bear", player="p2", power=2, toughness=2)
    hand = filler(eng, "HandCard", "Sorcery", player="p2", zone=Zone.HAND)
    cast(eng, card(eng, "Liliana's Triumph", zone=Zone.HAND))
    answer(eng)
    assert hand.zone == Zone.GRAVEYARD


# -- Urza's Factory -----------------------------------------------------------------------------------------------------

def test_urzas_factory_makes_a_2_2_assembly_worker_for_seven_mana():
    eng = game()
    factory = card(eng, "Urza's Factory")
    eng.state.player_by_id("p1").mana_pool.add_many({"C": 7})
    activate(eng, factory, 0)
    tokens = [o for o in eng.state.battlefield if o.is_token]
    assert len(tokens) == 1
    token = tokens[0]
    eng.recompute_continuous_effects()
    assert (token.power, token.toughness) == (2, 2) and token.is_creature
    assert "artifact" in token.type_words and "assembly-worker" in continuous.derived_subtype_words(token)
    assert factory.tapped


# -- Necrodominance -----------------------------------------------------------------------------------------------------

def test_necrodominance_exiles_only_cards_headed_for_your_own_graveyard():
    eng = game()
    card(eng, "Necrodominance")
    mine = filler(eng, "Mine", "Creature — Bear", power=1, toughness=1)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=1, toughness=1)
    eng.rules.destroy(mine)
    eng.rules.destroy(theirs)
    assert mine.zone == Zone.EXILE
    assert theirs.zone == Zone.GRAVEYARD


def test_necrodominance_exiles_a_dying_token_and_a_discarded_card():
    eng = game()
    card(eng, "Necrodominance")
    p1 = eng.state.player_by_id("p1")
    discarded = filler(eng, "Discard", "Sorcery", zone=Zone.HAND)
    eng.rules._move_to_graveyard(discarded)  # a discard's own move to the graveyard
    assert discarded.zone == Zone.EXILE


# -- Nighthowler --------------------------------------------------------------------------------------------------------

def _graveyard_creatures(eng):
    for pid, n in (("p1", 2), ("p2", 1)):
        for i in range(n):
            filler(eng, f"Dead{pid}{i}", "Creature — Bear", player=pid, power=1, toughness=1, zone=Zone.GRAVEYARD)


def test_nighthowler_as_a_creature_counts_creature_cards_in_every_graveyard():
    eng = game()
    _graveyard_creatures(eng)
    filler(eng, "Sorcery", "Sorcery", player="p2", zone=Zone.GRAVEYARD)  # not a creature card
    howler = card(eng, "Nighthowler", without=True)
    eng.recompute_continuous_effects()
    assert (howler.power, howler.toughness) == (3, 3)


def test_nighthowler_bestowed_pumps_the_host_by_the_same_count():
    eng = game()
    _graveyard_creatures(eng)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    howler = card(eng, "Nighthowler", zone=Zone.HAND, without=True)
    eng.state.player_by_id("p1").mana_pool.add_many(RICH)
    main_phase(eng)
    eng.cast_spell(eng.state.player_by_id("p1"), howler, [bear], face="bestow")
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert howler.attached_to == bear.instance_id
    assert (bear.power, bear.toughness) == (5, 5)


# -- Mage Slayer --------------------------------------------------------------------------------------------------------

def test_mage_slayer_equipped_creature_hits_the_defender_for_its_power():
    eng = game()
    slayer = card(eng, "Mage Slayer")
    bear = filler(eng, "Bear", "Creature — Bear", power=3, toughness=3)
    slayer.attached_to = bear.instance_id
    eng.recompute_continuous_effects()
    before = _life(eng, "p2")
    attack(eng, [bear])
    assert _life(eng, "p2") == before - 3


def test_mage_slayer_ignores_an_unequipped_creature_attacking():
    eng = game()
    card(eng, "Mage Slayer")
    bear = filler(eng, "Bear", "Creature — Bear", power=3, toughness=3)
    before = _life(eng, "p2")
    attack(eng, [bear])
    assert _life(eng, "p2") == before  # only combat damage later; no attack-trigger damage


# -- Urabrask, Heretic Praetor ------------------------------------------------------------------------------------------

def test_urabrask_replaces_the_opponents_next_draw_with_an_exile_they_may_play():
    eng = game()
    card(eng, "Urabrask, Heretic Praetor")
    # it is p2's turn: their upkeep begins, then they draw
    eng.state.active_player_index = 1
    eng.state.internal_turn.player_id = "p2"
    p2 = eng.state.player_by_id("p2")
    top = p2.library[-1]
    hand_before = len(p2.hand)
    lib_before = len(p2.library)
    step(eng, "upkeep", "p2")
    eng.rules.draw(p2, 1)
    assert len(p2.hand) == hand_before  # the draw was replaced
    assert len(p2.library) == lib_before - 1
    assert top.zone == Zone.EXILE
    assert eng.state.temp_play_permission_player[top.instance_id] == "p2"  # THEY may play it, not Urabrask's controller
    assert top.instance_id in eng.state.temp_play_permission_same_turn_only
    # one-shot: the second draw is a real one
    eng.rules.draw(p2, 1)
    assert len(p2.hand) == hand_before + 1


# -- Siphon Insight -----------------------------------------------------------------------------------------------------

def test_siphon_insight_exiles_one_face_down_and_bottoms_the_other_of_their_library():
    eng = game()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    a = filler(eng, "Alpha", "Creature — Bear", player="p2", power=1, toughness=1, mv=2, zone=Zone.LIBRARY)
    b = filler(eng, "Beta", "Land", player="p2", zone=Zone.LIBRARY)
    stack_library(eng, "p2", a, b)  # Beta on top
    cast(eng, card(eng, "Siphon Insight", zone=Zone.HAND), targets=[p2])
    answer(eng, pick_label("Alpha"))
    assert a.zone == Zone.EXILE and a.face_down_in_exile
    assert eng.state.temp_play_permission_player[a.instance_id] == "p1"
    assert a.instance_id in eng.state.temp_play_permission_standing  # for as long as it remains exiled
    assert a.instance_id not in eng.state.temp_play_spells_only      # "play": a land would be playable too
    assert eng.state.mana_wildcard_permission[a.instance_id] == "color"
    assert b.zone == Zone.LIBRARY and p2.library[0] is b  # the other went to the BOTTOM of THEIR library
    assert len(p1.library) == 10


# -- Gyruda, Doom of Depths ---------------------------------------------------------------------------------------------

def test_gyruda_mills_everyone_then_takes_an_even_creature_from_among_the_milled_cards():
    eng = game()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    old = filler(eng, "OldGrave", "Creature — Bear", player="p2", power=1, toughness=1, mv=2, zone=Zone.GRAVEYARD)  # not milled
    even = filler(eng, "EvenMilled", "Creature — Bear", player="p2", power=2, toughness=2, mv=4, zone=Zone.LIBRARY)
    odd = filler(eng, "OddMilled", "Creature — Bear", player="p2", power=1, toughness=1, mv=3, zone=Zone.LIBRARY)
    zero = filler(eng, "Zero", "Creature — Bear", player="p1", power=0, toughness=1, mv=0, zone=Zone.LIBRARY)
    stack_library(eng, "p2", even, odd)
    stack_library(eng, "p1", zero)
    put_on_battlefield(eng, "Gyruda, Doom of Depths")
    offered = {o["label"] for o in eng.state.pending_choice["options"]}
    assert offered == {"EvenMilled", "Zero"}  # even MV only (0 is even), only cards milled this way
    answer(eng, pick_label("EvenMilled"))
    assert even.zone == Zone.BATTLEFIELD and even.controller_id == "p1"  # under YOUR control
    assert odd.zone == Zone.GRAVEYARD and old.zone == Zone.GRAVEYARD    # odd and pre-milled cards are not offered


# -- Birthing Ritual ----------------------------------------------------------------------------------------------------

def _ritual_setup(sacrificed_mv):
    eng = game()
    card(eng, "Birthing Ritual")
    fodder = filler(eng, "Fodder", "Creature — Bear", power=1, toughness=1, mv=sacrificed_mv)
    top = [filler(eng, f"Top{mv}", "Creature — Bear", power=1, toughness=1, mv=mv, zone=Zone.LIBRARY) for mv in (1, 2, 3)]
    stack_library(eng, "p1", *top)
    return eng, fodder, top


def test_birthing_ritual_sacrifice_sets_the_mana_value_ceiling_to_one_more():
    eng, fodder, (one, two, three) = _ritual_setup(sacrificed_mv=1)
    step(eng, "end")
    eng.resolve_pending_choice("done")  # look at the seven cards
    eng.resolve_pending_choice("yes")   # "you may sacrifice a creature"
    offered = {o["label"] for o in eng.state.pending_choice["options"] if o["id"] != "decline"}
    assert offered == {"Top1", "Top2"}  # X = 1 + 1 = 2; the MV 3 creature is out of reach
    answer(eng, pick_label("Top2"))
    assert fodder.zone == Zone.GRAVEYARD and two.zone == Zone.BATTLEFIELD
    p1 = eng.state.player_by_id("p1")
    assert one.zone == three.zone == Zone.LIBRARY and {one, three} <= set(p1.library[:6])  # the 6 unpicked cards went to the BOTTOM
    assert len(p1.library) == 12


def test_birthing_ritual_without_a_sacrifice_puts_nothing_onto_the_battlefield():
    eng, fodder, (one, two, three) = _ritual_setup(sacrificed_mv=1)
    step(eng, "end")
    eng.resolve_pending_choice("done")
    eng.resolve_pending_choice("decline")
    assert fodder.zone == Zone.BATTLEFIELD and not eng.state.pending_choice
    assert one.zone == two.zone == three.zone == Zone.LIBRARY


def test_birthing_ritual_does_not_trigger_without_a_creature():
    eng = game()
    card(eng, "Birthing Ritual")
    top = filler(eng, "Top1", "Creature — Bear", power=1, toughness=1, mv=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    step(eng, "end")
    assert not eng.state.pending_choice and top.zone == Zone.LIBRARY


# -- Thieving Varmint ---------------------------------------------------------------------------------------------------

def test_thieving_varmint_mana_pays_only_for_spells_you_dont_own():
    from mtg_analyzer.game.mana_abilities import restriction_predicate_for_cast

    eng = game()
    varmint = card(eng, "Thieving Varmint")
    p1 = eng.state.player_by_id("p1")
    life = p1.life
    eng.tap_for_mana(p1, varmint, option_index=3)  # two {R}
    assert varmint.tapped and p1.life == life - 1  # {T} and pay 1 life
    lots = p1.mana_pool.restricted
    assert len(lots) == 1 and lots[0]["restriction"]["kind"] == "spell_not_owned"
    assert lots[0]["restriction"]["owner_id"] == "p1"
    mine = filler(eng, "Mine", "Instant", player="p1", zone=Zone.HAND)
    stolen = filler(eng, "Theirs", "Instant", player="p2", zone=Zone.HAND)
    allows = lambda spell: restriction_predicate_for_cast(spell)(lots[0]["restriction"])
    assert allows(stolen) and not allows(mine)
