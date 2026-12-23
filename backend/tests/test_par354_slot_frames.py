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
    # an optional "otherwise" after an optional put is read only with an optional rest (MEC-201); a forced rest is not
    "Look at the top card of your library. If it's a land card, you may reveal it and put it into your hand. "
    "Otherwise, put it on the bottom of your library.",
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


# ---------------------------------------------------------------------------
# MEC-201 (RULE 608.2d): "... you may put it into your graveyard / on the bottom" is the rest step's own may-choice
# ---------------------------------------------------------------------------

OPTIONAL_REST_CARDS = ["Territory Culler", "Sarinth Steelseeker", "Traveling Botanist", "Vivien's Grizzly",
                       "Lurking Predators", "Nylea, Keen-Eyed", "Lantern of Revealing", "Aid from the Cowl",
                       "Archghoul of Thraben", "Bucolic Ranch"]
MAY_BIN = ("Look at the top card of your library. If it's a creature card, you may reveal it and put it into your hand. "
           "If you don't put the card into your hand, you may put it into your graveyard.")
FORCED_THEN_MAY_BOTTOM = ("Reveal the top card of your library. If it's a creature card, put it into your hand. "
                          "Otherwise, you may put it on the bottom of your library.")
MUST_BOTTOM = ("Look at the top card of your library. If it's a creature card, you may reveal it and put it into your "
               "hand. If you don't put the card into your hand, put it on the bottom of your library.")


@pytest.mark.parametrize("name", OPTIONAL_REST_CARDS)
def test_optional_rest_cards_are_modeled(name):
    assert parse_oracle(_real(name)).modeled is True


def test_optional_rest_sets_rest_optional_and_a_forced_rest_does_not():
    assert _params(MAY_BIN)["rest_optional"] is True
    assert _params(MAY_BIN)["rest_destination"] == "graveyard"
    assert _params(FORCED_THEN_MAY_BOTTOM)["rest_optional"] is True
    assert "rest_optional" not in _params(MUST_BOTTOM)
    assert _params(MUST_BOTTOM)["rest_destination"] == "library_bottom_random"


def _answer_rest(eng, move):
    """Answer the pending ``rest_optional`` may-choice (``move`` True = yes)."""
    assert eng.state.pending_choice["kind"] == "rest_optional"
    eng.rules.resolve_choice("move" if move else None)
    eng.resolve_until_stable()


def test_declined_hit_may_go_to_graveyard_or_stay_on_top():
    for move in (True, False):
        eng = _engine()
        _stock(eng[1], _card(*BEAR), _card(*LAND, cost="", cmc=0))
        _cast(eng[0], eng[1], MAY_BIN)
        _answer(eng[0], set())  # decline the reveal-and-put: the Bear is "not put into your hand"
        _answer_rest(eng[0], move)
        p1 = eng[1]
        assert "Bear" not in _names(p1.hand)
        assert ("Bear" in _names(p1.graveyard)) is move and (_names(p1.library)[-1] == "Bear") is not move


def test_taken_hit_asks_nothing_and_a_miss_may_go_to_graveyard():
    eng = _engine()
    p1 = _taken_into(eng, MAY_BIN, _card(*BEAR), _card(*LAND, cost="", cmc=0), take={"Bear"})
    assert eng[0].state.pending_choice is None and "Bear" in _names(p1.hand) and "Bear" not in _names(p1.graveyard)
    eng = _engine()
    _stock(eng[1], _card(*LAND, cost="", cmc=0), _card(*BEAR))
    _cast(eng[0], eng[1], MAY_BIN)
    _answer_rest(eng[0], True)  # a miss: no pick is offered, only the may-choice for the rest
    assert "Forest" in _names(eng[1].graveyard)


def test_forced_hit_then_optional_bottom_for_a_miss():
    for move in (True, False):
        eng = _engine()
        _stock(eng[1], _card(*LAND, cost="", cmc=0), _card(*BEAR))
        _cast(eng[0], eng[1], FORCED_THEN_MAY_BOTTOM)
        _answer_rest(eng[0], move)
        assert (_names(eng[1].library)[0] == "Forest") is move and (_names(eng[1].library)[-1] == "Forest") is not move
    eng = _engine()
    p1 = _taken_into(eng, FORCED_THEN_MAY_BOTTOM, _card(*BEAR), _card(*LAND, cost="", cmc=0), take=None)
    assert eng[0].state.pending_choice is None and "Bear" in _names(p1.hand)


def test_forced_bottom_needs_no_question():
    eng = _engine()
    _stock(eng[1], _card(*BEAR), _card(*LAND, cost="", cmc=0))
    _cast(eng[0], eng[1], MUST_BOTTOM)
    _answer(eng[0], set())
    assert eng[0].state.pending_choice is None and _names(eng[1].library)[0] == "Bear"
