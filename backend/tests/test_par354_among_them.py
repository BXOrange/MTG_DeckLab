"""PAR-354 spike day 2: the reveal-and-sort chain over several cards (RULE 701.20, 701.17, 401.4).

The widenings reuse the existing `inspect_cards` steps and the milled-pool `choose_objects`: "any number of them / of those
cards", "put the other", the "back in any order" / "that library" pile spellings, "a random <kind> card from among them" and
"from among those cards" after a mill. Parse tests pin the slots and what must stay unclaimed; execute tests resolve the same
text against a real engine.
"""
from __future__ import annotations

import pytest

from mtg_analyzer.parser.oracle.catalogue.inspection import parse_inspection
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.parser.oracle.segmenter.effect_body import parse_effect_body
from tests.test_par144_dig_family import _card, _cast, _engine, _names, _stock
from tests.test_par285_union_negation_filters import _real

CARDS = ["Dimir Machinations", "Ransack", "Getaway Barrel", "Ainok Wayfarer", "Ostrich-Horse",
         "Rick Jones, Destined Sidekick"]


@pytest.mark.parametrize("name", CARDS)
def test_cards_are_modeled(name):
    assert parse_oracle(_real(name)).modeled is True


def _steps(text):
    specs = parse_inspection(text.lower(), lambda t: None)
    assert specs is not None and specs[0].type == "inspect_cards"
    return specs[0].params["steps"]


def test_any_number_of_those_cards_then_the_rest_back_in_any_order():
    steps = _steps("Look at the top 3 cards of your library. Exile any number of those cards, then put the rest back in any order.")
    assert [(s["op"], s.get("pool"), s.get("destination"), s.get("count")) for s in steps] == [
        ("choose", None, None, "all"), ("move", "chosen", "exile", None), ("move", "rest", "top", None)]
    assert steps[0]["optional"] is True and steps[0]["chooser"] == "you"


def test_two_piles_split_by_the_player():
    steps = _steps("Look at the top 5 cards of target player's library. Put any number of them on the bottom of that library "
                   "in any order and the rest on top of the library in any order.")
    assert [(s["op"], s.get("pool"), s.get("destination")) for s in steps] == [
        ("choose", None, None), ("move", "chosen", "bottom"), ("move", "rest", "top")]


def test_random_pick_is_drawn_not_chosen():
    steps = _steps("Reveal the top 4 cards of your library. Put a random creature card from among them onto the battlefield. "
                   "Put the rest on the bottom of your library in a random order.")
    assert steps[0]["random"] is True and steps[0]["criteria"] == {"type": "creature"}
    assert steps[-1] == {"op": "move", "pool": "rest", "destination": "bottom_random"}


@pytest.mark.parametrize("text", [
    # a face-down exile hides the card from its owner: no node spells it
    "Look at the top 2 cards of your library. Exile 1 of them face down and put the other on the bottom of that library.",
    # an unreadable kind would turn the pick into "any card"
    "Look at the top 4 cards of your library. You may put a playtest card from among them into your hand.",
])
def test_unclear_steps_stay_unclaimed(text):
    assert parse_inspection(text.lower(), lambda t: None) is None


def test_mill_pick_reads_from_among_those_cards():
    specs = parse_effect_body("mill 4 cards. you may put a hero or enchantment card from among those cards into your hand.")
    assert [s.type for s in specs] == ["mill", "choose_objects"] and specs[1].params["pool_zone"] == "milled"


def test_mill_pick_with_a_miss_branch_keeps_the_branch_on_the_choice():
    specs = parse_effect_body("mill 3 cards. you may put a land card from among them into your hand. "
                              "if you don't, put a +1/+1 counter on ~.")
    assert specs[1].params["else_effects"][0]["type"] == "add_counters"


def test_tapped_battlefield_destination_enters_tapped():
    specs = parse_effect_body("mill 4 cards. you may put any number of land cards from among them onto the battlefield tapped.")
    then = specs[1].params["then"][0]["params"]
    assert then["destination"] == "battlefield" and then["tapped"] is True


# --- execution ------------------------------------------------------------------------------------------------------

LAND = ("Forest", "Basic Land — Forest")


def _land(name):
    return _card(name, LAND[1], cost="", cmc=0)


def _bear(name):
    return _card(name)


def _play(text, cards, take):
    """Resolve ``text`` over a library stocked top-down with ``cards``; answer each pick with the first offered card named in
    ``take`` (acknowledging looks, taking the first offered ordering)."""
    eng, p1 = _engine()
    _stock(p1, *cards)
    _cast(eng, p1, text)
    take = list(take)
    for _ in range(20):
        choice = eng.state.pending_choice
        if choice is None:
            break
        offered = [o for o in choice["options"] if "instance_id" in o]
        wanted = [o for o in offered if o["label"] in take]
        if choice.get("mode") == "ack":
            eng.rules.resolve_choice("done")
        elif choice.get("mode") == "order":
            eng.rules.resolve_choice(offered[0]["instance_id"])
        elif wanted:
            take.remove(wanted[0]["label"])
            eng.rules.resolve_choice(wanted[0]["instance_id"])
        else:
            eng.rules.resolve_choice(None)
        eng.resolve_until_stable()
    return eng, p1


def test_exile_some_then_the_rest_back_on_top():
    eng, p1 = _play("Look at the top 3 cards of your library. Exile any number of those cards, then put the rest back in any order.",
                    [_bear("A"), _bear("B"), _bear("C")], ["A"])
    assert _names(p1.exile) == ["A"]
    assert sorted(_names(p1.library)) == ["B", "C"]


def test_two_piles_bottom_and_top():
    eng, p1 = _play("Look at the top 4 cards of your library. Put any number of them on the bottom of that library in any order "
                    "and the rest on top of the library in any order.",
                    [_bear("A"), _bear("B"), _bear("C"), _bear("D")], ["A", "B"])
    top_first = _names(reversed(p1.library))
    assert sorted(top_first[:2]) == ["C", "D"] and sorted(top_first[2:]) == ["A", "B"]


def test_random_creature_enters_and_the_rest_goes_to_the_bottom():
    eng, p1 = _play("Reveal the top 4 cards of your library. Put a random creature card from among them onto the battlefield. "
                    "Put the rest on the bottom of your library in a random order.",
                    [_land("F1"), _bear("A"), _land("F2"), _bear("C")], [])
    entered = [o.name for o in eng.state.battlefield]
    assert len(entered) == 1 and entered[0] in {"A", "C"}
    assert sorted(_names(p1.library)) == sorted(["F1", "F2", "C" if entered == ["A"] else "A"])


def test_mill_pick_from_those_cards_moves_the_pick_to_hand():
    eng, p1 = _play("Mill 3 cards. You may put a creature card from among those cards into your hand.",
                    [_bear("A"), _land("F1"), _bear("C"), _bear("D")], ["C"])
    assert _names(p1.hand) == ["C"] and "A" in _names(p1.graveyard) and "F1" in _names(p1.graveyard)


def test_declined_mill_pick_stays_in_the_graveyard():
    eng, p1 = _play("Mill 3 cards. You may put a land card from among them into your hand.",
                    [_bear("A"), _land("F1"), _bear("C"), _bear("D")], [])
    assert not p1.hand and "F1" in _names(p1.graveyard)
