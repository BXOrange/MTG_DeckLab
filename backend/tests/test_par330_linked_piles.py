"""PAR-330 M4: a searched face-down pile kept as a linked pile, drawn from by a draw replacement (RULE 614.1a, 406.3, 701.19).

Mangara's Tome and Parallel Thoughts on a real engine."""

from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone

from tests.support.deck_batch import activate, answer, card, game, main_phase, put_on_battlefield


def _exiled(eng, player="p1"):
    return list(eng.state.player_by_id(player).exile)


def test_tome_exiles_five_cards_face_down_then_replaces_one_draw_with_a_pile_card():
    eng = game(library=12)
    p1 = eng.state.player_by_id("p1")
    tome = put_on_battlefield(eng, "Mangara's Tome")
    answer(eng)  # the search takes the first five offered cards
    pile = _exiled(eng)
    assert len(pile) == 5 and all(o.face_down_in_exile for o in pile)
    assert len(p1.library) == 7
    p1.mana_pool.add_many({"C": 2})
    activate(eng, tome)  # {2}: the next draw is replaced
    hand_before, library_before = len(p1.hand), len(p1.library)
    eng.rules.draw(p1, 1)
    eng.resolve_until_stable()
    assert len(p1.hand) == hand_before + 1 and len(p1.library) == library_before  # a pile card, not a library draw
    assert len(_exiled(eng)) == 4 and p1.hand[-1] in pile
    eng.rules.draw(p1, 1)  # the replacement was one-shot
    assert len(p1.library) == library_before - 1


def test_tome_with_an_empty_pile_still_turns_the_draw_into_nothing():
    eng = game(library=12)
    p1 = eng.state.player_by_id("p1")
    tome = put_on_battlefield(eng, "Mangara's Tome")
    answer(eng)
    for o in list(_exiled(eng)):
        eng.rules.return_to_hand(o)
    p1.mana_pool.add_many({"C": 2})
    activate(eng, tome)
    hand_before, library_before = len(p1.hand), len(p1.library)
    eng.rules.draw(p1, 1)
    eng.resolve_until_stable()
    assert len(p1.hand) == hand_before and len(p1.library) == library_before


def test_parallel_thoughts_may_take_a_pile_card_instead_of_drawing():
    eng = game(library=12)
    p1 = eng.state.player_by_id("p1")
    put_on_battlefield(eng, "Parallel Thoughts")
    answer(eng)
    pile = _exiled(eng)
    assert len(pile) == 7 and len(p1.library) == 5
    hand_before = len(p1.hand)
    eng.rules.draw(p1, 1)
    choice = eng.state.pending_choice
    assert choice is not None and [o["id"] for o in choice["options"]] == ["decline", "instead"]
    eng.resolve_pending_choice("instead")
    eng.resolve_until_stable()
    assert len(p1.hand) == hand_before + 1 and p1.hand[-1] in pile and len(p1.library) == 5
    eng.rules.draw(p1, 1)  # declining draws normally
    eng.resolve_pending_choice("decline")
    eng.resolve_until_stable()
    assert len(p1.library) == 4 and len(_exiled(eng)) == 6


def test_parallel_thoughts_with_a_small_library_exiles_it_whole():
    eng = game(library=3)
    put_on_battlefield(eng, "Parallel Thoughts")
    answer(eng)
    assert len(_exiled(eng)) == 3 and not eng.state.player_by_id("p1").library


# --- Phyrexian Portal (RULE 700.3, 406.3, 701.19) ---------------------------------------------------------------------


def _portal_game(library):
    eng = game(library=library)
    portal = card(eng, "Phyrexian Portal")
    p1 = eng.state.player_by_id("p1")
    return eng, portal, p1


def test_portal_exiles_the_chosen_pile_and_searches_the_other():
    eng, portal, p1 = _portal_game(14)
    top10 = list(reversed(p1.library[-10:]))
    p1.mana_pool.add_many({"C": 3})
    activate(eng, portal, targets=[eng.state.player_by_id("p2")])
    choice = eng.state.pending_choice
    assert choice["player_id"] == "p2" and choice["kind"] == "split_revealed_piles"  # the opponent separates
    eng.resolve_pending_choice(str(top10[0].instance_id))
    eng.resolve_pending_choice(str(top10[1].instance_id))
    eng.resolve_pending_choice("decline")  # pile one = 2 cards, pile two = the other 8
    choice = eng.state.pending_choice
    assert choice["player_id"] == "p1" and all(o["label"].startswith("Verdeckter Stapel") for o in choice["options"])
    eng.resolve_pending_choice("first")  # exile the 2-card pile
    assert sorted(o.instance_id for o in p1.exile) == sorted(o.instance_id for o in top10[:2])
    assert not any(o.face_down_in_exile for o in p1.exile)  # exiled face up: the card does not say face down
    assert eng.state.pending_choice["player_id"] == "p1"  # search the other pile
    with pytest.raises(ValueError):
        eng.resolve_pending_choice("decline")  # the search names no quality: a card must be taken
    assert eng.state.pending_choice is not None
    pick = top10[5]
    eng.resolve_pending_choice(str(pick.instance_id))
    eng.resolve_until_stable()
    assert p1.hand == [pick] and len(p1.library) == 14 - 2 - 1


def test_portal_does_nothing_with_fewer_than_ten_cards():
    eng, portal, p1 = _portal_game(9)
    p1.mana_pool.add_many({"C": 3})
    activate(eng, portal, targets=[eng.state.player_by_id("p2")])
    assert eng.state.pending_choice is None and len(p1.library) == 9 and not p1.exile and not p1.hand
