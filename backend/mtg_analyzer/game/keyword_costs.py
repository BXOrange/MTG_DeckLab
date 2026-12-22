"""BUG-105 -- RULE 601.2b, 118.8, 702.27, 702.33, 702.34: a keyword's cost is mana *and* whatever else it prints.

The parser stores the whole printed cost of a keyword ("{1}{U}, Pay 3 life", "Sacrifice a land") as text in the keyword's
``cost`` parameter (`parser/oracle/catalogue/keyword_costs.py`). Every reader of that text goes through here: the mana half
is one `ManaCost` (the symbols only, so no reader charges "Pay 3 life" as mana), the rest is an `ActivationCost` the
spell's additional cast cost carries, so the existing additional-cost payer (`_pay_additional_cast_cost`: the caster's
picks, X bound to the spell's X, one simultaneous payment) pays it and no keyword has a payment path of its own.
"""

from __future__ import annotations

import dataclasses
import re
from typing import Any, Optional

from ..models.mana.mana_cost import ManaCost
from ..parser.oracle.catalogue.keyword_costs import (
    KEYWORD_BEHOLD_RE, KEYWORD_OPPONENT_LIFE_RE, KEYWORD_REVEAL_RE, cost_choice_alternatives, keyword_behold,
)
from .costs import ActivationCost, parse_activation_cost

#: A keyword cost with no mana in it ("Sacrifice a land") owes no mana.
_NO_MANA = ""
#: `ActivationCost.others_gain_life`'s scope word for "an opponent gains N life" (`GameEngine._others_gain_life_recipients`).
OPPONENT_SCOPE = "opponent"


def keyword_mana_cost(text: Any) -> ManaCost:
    """The mana symbols of a keyword's printed cost: "{1}{U}" of "{1}{U}, Pay 3 life"; nothing of "Sacrifice a land".

    Energy ("Pay {E}{E}{E}") is not mana (RULE 107.14), so it is left to the non-mana part."""
    return parse_activation_cost(str(text)).mana


def keyword_nonmana_cost(text: Any) -> Optional[ActivationCost]:
    """RULE 601.2b: what a keyword's printed cost asks beyond its mana, as an additional cast cost, or ``None`` when it asks
    nothing (or something the engine cannot pay: `ActivationCost.unrecognized`, which the parser never stores)."""
    text = str(text)
    reveal = KEYWORD_REVEAL_RE.search(text)
    behold = keyword_behold(text)
    opponent_life = KEYWORD_OPPONENT_LIFE_RE.search(text)
    # The keyword-only shapes are not words of the shared activation grammar (its payer pays none of them): read here,
    # leave the rest to it.
    rest = KEYWORD_OPPONENT_LIFE_RE.sub("", KEYWORD_BEHOLD_RE.sub("", KEYWORD_REVEAL_RE.sub("", text))).strip(" ,")
    cost = parse_activation_cost(rest) if rest else ActivationCost()
    if cost.unrecognized:
        return None
    if reveal is not None:
        # RULE 702.37e: "Reveal a black card in your hand" -- the caster's pick among the cards of that colour in hand.
        cost.reveal_from_hand = reveal.group("color").lower()
    if behold is not None:
        cost.behold_count = behold  # RULE 701.4a: "Behold three Elementals"
    if opponent_life is not None:
        cost.others_gain_life = (OPPONENT_SCOPE, int(opponent_life.group("n")))  # RULE 118.3: "An opponent gains 5 life"
    cost.mana = ManaCost.parse(_NO_MANA)
    # An additional cost returns permanents through `return_pick`; an alternative cost's `return_to_hand` is the same words.
    if cost.return_to_hand and not cost.return_pick:
        cost.return_pick, cost.return_pick_count, cost.return_to_hand = cost.return_to_hand, 1, None
    if cost.return_to_hand_count:
        count, kind = cost.return_to_hand_count
        cost.return_pick, cost.return_pick_count, cost.return_to_hand_count = kind, count, None
    return None if cost.is_free else cost


#: The cost components that are a counted pick of one permanent word: ``(count, word)``. Two of the same word add their
#: counts (Replicate paid twice taps twice as many Daleks); two words cannot share the one pick the payer reads.
_COUNTED_PICKS = ("tap_others", "sacrifice_count", "behold_count")
#: The integer-valued components a second cost simply adds to ("Pay {E}{E}{E}" twice is six energy).
_SUMMED_COUNTS = ("pay_life", "discard", "pay_energy")


def _add_counted(name: str, mine: Any, theirs: Any) -> Any:
    """The sum of two ``(count, word)`` picks of the same word, else ``None`` (they cannot share a slot)."""
    # A negative count is an announced-X or any-number sentinel (`costs.SACRIFICE_COUNT_X`, ...), not a number to add to.
    if mine[1] == theirs[1] and isinstance(mine[0], int) and isinstance(theirs[0], int) and min(mine[0], theirs[0]) >= 0:
        return (mine[0] + theirs[0], mine[1])
    return None


#: RULE 702.21b: player-counter counts a ward's "where X is the number of ..." may name (Minthara's experience counters), keyed
#: by the phrase after "the number of" and valued with the `continuous.count_selector` name that reads them. The creature/land
#: counts the parser also recognises live in its own `WARD_X_SELECTOR_PHRASES`; these are the game-side additions.
_WARD_PLAYER_COUNTER_SELECTORS: dict[str, str] = {
    "experience counters you have": "experience_counters_you_have",
}
_WARD_X_CLAUSE_RE = re.compile(r"where x is the number of (?P<phrase>[a-z ]+?)\s*(?=[.\n]|$)", re.IGNORECASE)


def _with_player_counter_selector(cost: ActivationCost, text: str) -> ActivationCost:
    """RULE 702.21b: read the X of a ward whose "where X is ..." names a player's counters (the shared cost scanner leaves
    ``x_selector`` unset for it, so X would stay 0)."""
    if cost.mana.has_variable and cost.x_selector is None and (clause := _WARD_X_CLAUSE_RE.search(text)):
        cost.x_selector = _WARD_PLAYER_COUNTER_SELECTORS.get(clause.group("phrase").strip().lower())
    return cost


def ward_cost(text: Any) -> ActivationCost:
    """RULE 702.21a: a ward's printed cost. "Discard a card or pay {2}" is a choice the paying player makes when the ward
    ability resolves, so each alternative is one entry of `ActivationCost.cast_alternatives` (the same "choose one of these
    costs" container an additional cast cost uses) and the cost itself is the first of them only for reading its label."""
    parts = cost_choice_alternatives(str(text))
    if len(parts) < 2:
        return _with_player_counter_selector(parse_activation_cost(str(text)), str(text))
    return ActivationCost(cast_alternatives=[parse_activation_cost(part) for part in parts], raw=str(text))


def add_additional_costs(first: Optional[ActivationCost], second: Optional[ActivationCost]) -> Optional[ActivationCost]:
    """RULE 601.2b / 601.2f: two additional costs paid together as one. Counts of the same component add; two different
    pickers (a sacrifice and another sacrifice of another kind) cannot share the one slot the payer reads, so the sum is
    flagged `additional_cost_unpayable` (fail closed, like `merge_imposed_cast_cost`)."""
    if first is None or second is None:
        return first or second
    merged = dataclasses.replace(first)
    merged.additional_cost_unpayable = first.additional_cost_unpayable or second.additional_cost_unpayable
    for name in _SUMMED_COUNTS:
        mine, theirs = getattr(merged, name) or 0, getattr(second, name) or 0
        if not theirs:
            continue
        if mine < 0 or theirs < 0:
            # "Discard X" / "discard your hand" / "pay X life" are not counts a second cost can add to (their signs name a rule).
            merged.additional_cost_unpayable = True if mine else merged.additional_cost_unpayable
            if not mine:
                setattr(merged, name, theirs)
        else:
            setattr(merged, name, mine + theirs)
    for name in _COUNTED_PICKS:
        mine, theirs = getattr(merged, name), getattr(second, name)
        if not theirs:
            continue
        summed = _add_counted(name, mine, theirs) if mine else theirs
        if summed is None:
            merged.additional_cost_unpayable = True
        else:
            setattr(merged, name, summed)
    for name in ("sacrifice", "return_pick", "exile_from_graveyard"):
        mine, theirs = getattr(merged, name), getattr(second, name)
        if not theirs:
            continue
        if not mine:
            setattr(merged, name, theirs)
        elif name == "exile_from_graveyard" and isinstance(mine, int) and isinstance(theirs, int) and min(mine, theirs) > 0 and (
                merged.exile_from_graveyard_filter == second.exile_from_graveyard_filter):
            merged.exile_from_graveyard = mine + theirs
        elif name == "return_pick" and mine == theirs and merged.return_pick_count and second.return_pick_count:
            merged.return_pick_count += second.return_pick_count
        else:
            merged.additional_cost_unpayable = True
    if second.others_gain_life:
        if not merged.others_gain_life:
            merged.others_gain_life = second.others_gain_life
        elif merged.others_gain_life[0] == second.others_gain_life[0]:
            merged.others_gain_life = (merged.others_gain_life[0], merged.others_gain_life[1] + second.others_gain_life[1])
        else:
            merged.additional_cost_unpayable = True
    if second.exile_from_graveyard and not first.exile_from_graveyard:
        merged.exile_from_graveyard_filter = second.exile_from_graveyard_filter
    return merged
