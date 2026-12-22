"""PAR-354: the compositional slot-frame fallback (`parser/oracle/catalogue/slot_frames.py`), frame 1 -- the top card of
the library sorted by a conditional put (RULE 701.20, 401.5).

Parse tests pin the slots each sentence fills and what must stay unclaimed (an unclear chooser or timing); execute tests
resolve the same text against a real engine, since a parse-only test would not catch a slot that binds and does nothing.
"""
from __future__ import annotations

import pytest

from mtg_analyzer.parser.oracle.catalogue.slot_frames import slot_frame_specs
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.parser.oracle.segmenter.effect_body import parse_effect_body
from tests.test_par144_dig_family import _answer, _card, _cast, _engine, _names, _stock
from tests.test_par285_union_negation_filters import _real

LAND = ("Forest", "Basic Land — Forest")
BEAR = ("Bear", "Creature — Bear")

SORT_AND_ROUTE = ("Look at the top card of your library. If it's a land card, you may put it onto the battlefield. "
                  "If you don't put the card onto the battlefield, put it into your hand.")
REVEAL_TO_HAND = "Look at the top card of your library. If it's a land card, you may reveal it and put it into your hand."
FORCED_TO_HAND = "Reveal the top card of your library. If it's a creature card, put that card into your hand."

CARDS = ["Parcelbeast", "Wickerfolk Thresher", "N'Yami-Class Mother Ship", "Dryad Greenseeker", "Domri Rade",
         "Frost Augur", "Momir Vig, Simic Visionary"]


@pytest.mark.parametrize("name", CARDS)
def test_cards_are_modeled(name):
    assert parse_oracle(_real(name)).modeled is True


def _params(text):
    specs = parse_effect_body(text.lower())
    assert specs is not None and [s.type for s in specs] == ["inspect_top_choose"]
    return specs[0].params


def test_optional_hit_with_routed_rest_fills_the_rest_slot():
    params = _params(SORT_AND_ROUTE)
    assert params["action"] == "library_to_battlefield" and params["optional"] is True
    assert params["rest_destination"] == "hand" and "decline_leaves_untouched" not in params
    assert params["reveal"] is False  # "look at" reveals nothing (RULE 701.20)


def test_reveal_it_and_put_it_reveals_only_the_pick():
    params = _params(REVEAL_TO_HAND)
    assert params["action"] == "reveal_library_to_hand" and params["decline_leaves_untouched"] is True
    assert params["reveal"] is False


def test_forced_hit_without_rest_leaves_a_miss_on_top():
    params = _params(FORCED_TO_HAND)
    assert params["optional"] is False and params["reveal"] is True and params["decline_leaves_untouched"] is True


@pytest.mark.parametrize("text", [
    # a second, optional choice for the rest: the node has no place for it
    "Look at the top card of your library. If it's a land card, you may reveal it and put it into your hand. "
    "If you don't put the card into your hand, you may put it into your graveyard.",
    "Reveal the top card of your library. If it's a creature card, put it onto the battlefield. "
    "Otherwise, you may put that card on the bottom of your library.",
    # "otherwise" after an optional put routes a miss while a declined hit stays on top
    "Look at the top card of your library. If it's a land card, you may put it onto the battlefield. "
    "Otherwise, put it into your hand.",
    # the negation names a different move than the branch made
    "Look at the top card of your library. If it's a land card, you may put it onto the battlefield. "
    "If you don't put the card into your hand, put it into your graveyard.",
    # an unreadable kind would make the condition "always"
    "Look at the top card of your library. If it's a frobnicated card, you may put it onto the battlefield.",
])
def test_unclear_chooser_or_timing_stays_unclaimed(text):
    assert slot_frame_specs(text.lower()) is None


def _taken_into(eng, text, top, second, take):
    _eng, p1 = eng
    _stock(p1, top, second)
    _cast(_eng, p1, text)
    if take is not None:
        _answer(_eng, take)
    return p1


def test_declined_land_goes_to_hand_not_the_top_of_the_library():
    eng = _engine()
    p1 = _taken_into(eng, SORT_AND_ROUTE, _card(*LAND, cost="", cmc=0), _card(*BEAR), take=set())
    assert "Forest" in _names(p1.hand) and not any(o.name == "Forest" for o in eng[0].state.battlefield)
    assert _names(p1.library)[-1] == "Bear"


def test_taken_land_enters_and_nonland_goes_to_hand():
    eng = _engine()
    _taken_into(eng, SORT_AND_ROUTE, _card(*LAND, cost="", cmc=0), _card(*BEAR), take={"Forest"})
    assert any(o.name == "Forest" for o in eng[0].state.battlefield)
    eng = _engine()
    p1 = _taken_into(eng, SORT_AND_ROUTE, _card(*BEAR), _card(*LAND, cost="", cmc=0), take=None)
    assert eng[0].state.pending_choice is None and "Bear" in _names(p1.hand)


def test_reveal_and_put_into_hand_takes_a_hit_and_leaves_a_miss():
    eng = _engine()
    p1 = _taken_into(eng, REVEAL_TO_HAND, _card(*LAND, cost="", cmc=0), _card(*BEAR), take={"Forest"})
    assert "Forest" in _names(p1.hand)
    eng = _engine()
    p1 = _taken_into(eng, REVEAL_TO_HAND, _card(*BEAR), _card(*LAND, cost="", cmc=0), take=None)
    assert _names(p1.library)[-1] == "Bear" and not p1.hand


def test_forced_hit_goes_to_hand_and_a_miss_stays_on_top():
    eng = _engine()
    p1 = _taken_into(eng, FORCED_TO_HAND, _card(*BEAR), _card(*LAND, cost="", cmc=0), take=None)
    assert "Bear" in _names(p1.hand)
    eng = _engine()
    p1 = _taken_into(eng, FORCED_TO_HAND, _card(*LAND, cost="", cmc=0), _card(*BEAR), take=None)
    assert _names(p1.library)[-1] == "Forest" and not p1.hand


def test_snow_kind_matches_a_snow_land_by_its_type_line():
    eng = _engine()
    text = ("Look at the top card of your library. If it's a snow card, you may reveal it and put it into your hand.")
    p1 = _taken_into(eng, text, _card("Snow-Covered Forest", "Basic Snow Land — Forest", cost="", cmc=0),
                     _card(*BEAR), take={"Snow-Covered Forest"})
    assert "Snow-Covered Forest" in _names(p1.hand)
