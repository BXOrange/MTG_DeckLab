"""PAR-330 M5: prebuilt exiled piles, a face-up pick, a free cast from a pile, a defending-player chooser, a pile tally
(RULE 700.3, 406.3, 101.4, 608.2g).

Hostile Negotiations, Abstract Performance, Intrude on the Mind and The Celestial Toymaker on a real engine."""

from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone

from tests.support.deck_batch import answer, attack, card, cast, filler, game, stack_library, step
from tests.test_par292_dynamic_search_qualities import _modeled


def _top(p, n):
    """The top ``n`` library cards, top first."""
    return list(reversed(p.library[-n:]))


def test_cards_are_hand_authored():
    from mtg_analyzer.game.card_registry import is_registered
    for name in ("Hostile Negotiations", "Abstract Performance", "Intrude on the Mind", "The Celestial Toymaker"):
        assert is_registered(name), name


# --- Hostile Negotiations ---------------------------------------------------------------------------------------------

def test_hostile_negotiations_controller_turns_a_pile_up_opponent_chooses_hand_and_graveyard():
    eng = game(library=10)
    p1 = eng.state.player_by_id("p1")
    top = _top(p1, 6)
    cast(eng, card(eng, "Hostile Negotiations", zone=Zone.HAND))
    choice = eng.state.pending_choice
    assert choice["kind"] == "turn_pile_face_up" and choice["player_id"] == "p1"
    eng.resolve_pending_choice("second")  # turn the lower pile face up
    choice = eng.state.pending_choice
    assert choice["kind"] == "take_revealed_pile" and choice["player_id"] == "p2"
    labels = {o["id"]: o["label"] for o in choice["options"]}
    assert labels["first"] == "Verdeckter Stapel (3)"  # still face down
    assert all(c.name in labels["second"] for c in top[3:])  # the face-up pile is named
    eng.resolve_pending_choice("second")
    eng.resolve_until_stable()
    assert {o.instance_id for o in p1.hand} == {o.instance_id for o in top[3:]}
    assert {o.instance_id for o in p1.graveyard} >= {o.instance_id for o in top[:3]}
    assert eng.state.player_by_id("p1").life == 17


def test_hostile_negotiations_short_library_leaves_the_second_pile_smaller_or_empty():
    eng = game(library=2)
    p1 = eng.state.player_by_id("p1")
    top = _top(p1, 2)
    cast(eng, card(eng, "Hostile Negotiations", zone=Zone.HAND))
    eng.resolve_pending_choice("second")  # the empty pile may be turned face up
    choice = eng.state.pending_choice
    assert {o["id"]: o["label"] for o in choice["options"]}["second"] == "Leerer Stapel"
    eng.resolve_pending_choice("second")  # the opponent gives the empty pile
    eng.resolve_until_stable()
    assert not p1.hand or all(o not in top for o in p1.hand)
    assert {o.instance_id for o in top} <= {o.instance_id for o in p1.graveyard}


# --- Abstract Performance ---------------------------------------------------------------------------------------------

def test_abstract_performance_chosen_pile_to_graveyard_free_cast_from_the_other_rest_to_hand():
    eng = game(library=8)
    p1 = eng.state.player_by_id("p1")
    spell = filler(eng, "Free Spell", type_line="Sorcery", zone=Zone.LIBRARY)
    stack_library(eng, "p1", spell)
    top = _top(p1, 8)  # the first four are face down, the next four face up
    cast(eng, card(eng, "Abstract Performance", zone=Zone.HAND))
    choice = eng.state.pending_choice
    assert choice["kind"] == "take_revealed_pile" and choice["player_id"] == "p2"
    labels = {o["id"]: o["label"] for o in choice["options"]}
    assert labels["second"] == "Verdeckter Stapel (4)" and labels["first"] != "Verdeckter Stapel (4)"
    eng.resolve_pending_choice("first")  # the face-up pile into the graveyard
    face_up_ids = {o.instance_id for o in top[4:]}
    assert face_up_ids <= {o.instance_id for o in p1.graveyard}
    play = eng.state.pending_choice
    assert play["kind"] == "play_during_resolution" and play["free"]
    assert set(play["instance_ids"]) == {o.instance_id for o in top[:4]}
    eng.resolve_pending_choice("decline")
    eng.resolve_until_stable()
    assert {o.instance_id for o in top[:4]} <= {o.instance_id for o in p1.hand}  # the rest goes to the hand


def test_abstract_performance_casts_one_free_spell_and_puts_the_other_cards_into_the_hand():
    eng = game(library=8)
    p1 = eng.state.player_by_id("p1")
    pick = filler(eng, "Free Spell", type_line="Sorcery", zone=Zone.LIBRARY)
    stack_library(eng, "p1", pick)
    top = _top(p1, 8)
    cast(eng, card(eng, "Abstract Performance", zone=Zone.HAND))
    eng.resolve_pending_choice("first")  # the face-up pile into the graveyard
    eng.play_resolution_card(p1, pick)
    eng.resolve_until_stable()
    assert eng.state.resolution_play_choice is None  # one cast only
    assert {o.instance_id for o in top[1:4]} <= {o.instance_id for o in p1.hand}  # the rest went to the hand
    assert pick not in p1.hand and pick.zone != Zone.LIBRARY  # the cast card left the library for the stack / graveyard


def test_abstract_performance_with_a_short_library_has_an_empty_face_up_pile():
    eng = game(library=3)
    p1 = eng.state.player_by_id("p1")
    top = _top(p1, 3)
    cast(eng, card(eng, "Abstract Performance", zone=Zone.HAND))
    choice = eng.state.pending_choice
    labels = {o["id"]: o["label"] for o in choice["options"]}
    assert labels["first"] == "Leerer Stapel" and labels["second"] == "Verdeckter Stapel (3)"
    eng.resolve_pending_choice("second")  # the opponent puts the full pile into the graveyard
    eng.resolve_until_stable()
    assert {o.instance_id for o in top} <= {o.instance_id for o in p1.graveyard}


# --- Intrude on the Mind ----------------------------------------------------------------------------------------------

def test_intrude_makes_a_thopter_with_a_counter_per_card_put_into_the_graveyard():
    eng = game(library=8)
    p1 = eng.state.player_by_id("p1")
    top = _top(p1, 5)
    cast(eng, card(eng, "Intrude on the Mind", zone=Zone.HAND))
    for o in top[:2]:  # the controller builds a 2-card pile
        eng.resolve_pending_choice(str(o.instance_id))
    eng.resolve_pending_choice("decline")
    choice = eng.state.pending_choice
    assert choice["kind"] == "take_revealed_pile" and choice["player_id"] == "p2"
    eng.resolve_pending_choice("first")  # the opponent gives the 2-card pile to the hand; 3 cards are binned
    eng.resolve_until_stable()
    assert {o.instance_id for o in p1.hand} >= {o.instance_id for o in top[:2]}
    assert {o.instance_id for o in top[2:]} <= {o.instance_id for o in p1.graveyard}
    thopter = [o for o in eng.state.battlefield if o.name == "Thopter" and o.controller_id == "p1"]
    assert len(thopter) == 1 and thopter[0].counters.get("+1/+1") == 3
    assert thopter[0].power == 3 and thopter[0].toughness == 3


def test_intrude_with_one_empty_pile_the_opponent_decides_where_all_five_cards_go():
    eng = game(library=8)
    p1 = eng.state.player_by_id("p1")
    cast(eng, card(eng, "Intrude on the Mind", zone=Zone.HAND))
    eng.resolve_pending_choice("decline")  # an empty first pile: the other holds all five cards
    eng.resolve_pending_choice("first")  # the opponent hands over the empty pile, so all five are binned
    eng.resolve_until_stable()
    thopter = [o for o in eng.state.battlefield if o.name == "Thopter"]
    assert len(thopter) == 1 and thopter[0].counters.get("+1/+1") == 5 and len(p1.graveyard) >= 5


def test_intrude_with_every_card_to_the_hand_makes_a_zero_counter_thopter_that_dies():
    eng = game(library=8)
    p1 = eng.state.player_by_id("p1")
    cast(eng, card(eng, "Intrude on the Mind", zone=Zone.HAND))
    eng.resolve_pending_choice("decline")
    eng.resolve_pending_choice("second")  # the opponent takes the five-card pile for the hand
    eng.resolve_until_stable()
    assert len(p1.hand) >= 5 and not [o for o in eng.state.battlefield if o.name == "Thopter"]  # a 0/0 dies (RULE 704.5f)


# --- The Celestial Toymaker -------------------------------------------------------------------------------------------

def test_toymaker_attack_defending_player_chooses_a_pile_for_the_hand_other_stays_exiled():
    eng = game(library=6)
    p1 = eng.state.player_by_id("p1")
    toymaker = card(eng, "The Celestial Toymaker")
    top = _top(p1, 3)
    attack(eng, [toymaker], defender=eng.state.player_by_id("p2"))
    choice = eng.state.pending_choice
    assert choice["kind"] == "split_revealed_piles" and choice["player_id"] == "p1"  # the controller separates
    eng.resolve_pending_choice(str(top[0].instance_id))  # the face-up pile holds one card
    eng.resolve_pending_choice("decline")
    choice = eng.state.pending_choice
    assert choice["kind"] == "take_revealed_pile" and choice["player_id"] == "p2"  # the defending player chooses
    eng.resolve_pending_choice("second")  # the face-down two-card pile to the hand
    eng.resolve_until_stable()
    assert {o.instance_id for o in p1.hand} == {o.instance_id for o in top[1:]}
    assert [o.instance_id for o in p1.exile] == [top[0].instance_id]
    assert not top[0].face_down_in_exile  # the unchosen face-up pile stays face up in exile


def test_toymaker_unchosen_face_down_pile_stays_exiled_face_down():
    eng = game(library=6)
    p1 = eng.state.player_by_id("p1")
    toymaker = card(eng, "The Celestial Toymaker")
    top = _top(p1, 3)
    attack(eng, [toymaker], defender=eng.state.player_by_id("p2"))
    eng.resolve_pending_choice(str(top[0].instance_id))
    eng.resolve_pending_choice("decline")
    eng.resolve_pending_choice("first")  # the defending player takes the face-up card
    eng.resolve_until_stable()
    assert p1.hand == [top[0]]
    assert {o.instance_id for o in p1.exile} == {top[1].instance_id, top[2].instance_id}
    assert all(o.face_down_in_exile for o in p1.exile)


def test_toymaker_end_step_drains_two_life_per_pile_forming_resolution_this_turn():
    eng = game(library=14)
    card(eng, "The Celestial Toymaker")
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    cast(eng, card(eng, "Intrude on the Mind", zone=Zone.HAND))
    eng.resolve_pending_choice("decline")
    eng.resolve_pending_choice("first")
    eng.resolve_until_stable()
    assert len(eng.state.pile_formation_resolutions_this_turn) == 1
    before = p2.life
    step(eng, "end")
    answer(eng)
    eng.resolve_until_stable()
    assert p2.life == before - 2 and p1.life == 20


def _whims(eng):
    """Whims of the Fates: two players each separate their creatures into three piles in ONE resolution."""
    mine = [filler(eng, n, player="p1", power=1, toughness=1) for n in ("A", "B", "C", "D")]
    theirs = [filler(eng, n, player="p2", power=1, toughness=1) for n in ("W", "X", "Y")]
    cast(eng, card(eng, "Whims of the Fates", zone=Zone.HAND))
    for owner, group in (("p1", mine), ("p2", theirs)):
        eng.resolve_pending_choice(str(group[0].instance_id))
        eng.resolve_pending_choice("decline")
        eng.resolve_pending_choice(str(group[1].instance_id))
        eng.resolve_pending_choice("decline")
    eng.resolve_until_stable()


def test_one_ability_forming_several_piles_for_several_players_counts_once():
    eng = game(library=4)
    _whims(eng)
    assert len(eng.state.pile_formation_resolutions_this_turn) == 1


def test_three_different_pile_or_guess_sources_in_one_turn_tally_three():
    from tests.support.deck_batch import put_on_battlefield
    eng = game(library=20)
    state = eng.state
    assert not state.pile_formation_resolutions_this_turn
    cast(eng, card(eng, "Intrude on the Mind", zone=Zone.HAND))  # source one: a reveal-and-separate spell
    eng.resolve_pending_choice("decline")
    eng.resolve_pending_choice("first")
    eng.resolve_until_stable()
    assert len(state.pile_formation_resolutions_this_turn) == 1
    put_on_battlefield(eng, "Mangara's Tome")  # source two: a face-down pile search
    answer(eng)
    assert len(state.pile_formation_resolutions_this_turn) == 2
    _whims(eng)  # source three: a separate-piles spell
    assert len(state.pile_formation_resolutions_this_turn) == 3
    from mtg_analyzer.game.effects.guessing import AskPlayerEffect  # a guess from a fourth source
    src = filler(eng, "Guesser", zone=Zone.BATTLEFIELD)
    AskPlayerEffect("n", options=[{"id": "a"}], source=src).apply(eng.rules.context)
    answer(eng)
    assert len(state.pile_formation_resolutions_this_turn) == 4
    state.note_pile_or_guess(None, src)  # the same ability again is still one
    assert len(state.pile_formation_resolutions_this_turn) == 4
