"""BUG-105 -- RULE 601.2b, 118.8, 702.27, 702.33, 702.34: a keyword's cost is mana *and* whatever else it prints.

The parser stores the whole printed cost of a keyword ("{1}{U}, Pay 3 life", "Sacrifice a land") as text in the keyword's
``cost`` parameter (`parser/oracle/catalogue/keyword_costs.py`). Every reader of that text goes through here: the mana half
is one `ManaCost` (the symbols only, so no reader charges "Pay 3 life" as mana), the rest is an `ActivationCost` the
spell's additional cast cost carries, so the existing additional-cost payer (`_pay_additional_cast_cost`: the caster's
picks, X bound to the spell's X, one simultaneous payment) pays it and no keyword has a payment path of its own.
"""

from __future__ import annotations

import dataclasses
from typing import Any, Optional

from ..models.mana.mana_cost import ManaCost
from ..parser.oracle.catalogue.keyword_costs import KEYWORD_REVEAL_RE
from .costs import ActivationCost, parse_activation_cost

#: A keyword cost with no mana in it ("Sacrifice a land") owes no mana.
_NO_MANA = ""


def keyword_mana_cost(text: Any) -> ManaCost:
    """The mana symbols of a keyword's printed cost: "{1}{U}" of "{1}{U}, Pay 3 life"; nothing of "Sacrifice a land".

    Energy ("Pay {E}{E}{E}") is not mana (RULE 107.14), so it is left to the non-mana part."""
    return parse_activation_cost(str(text)).mana


def keyword_nonmana_cost(text: Any) -> Optional[ActivationCost]:
    """RULE 601.2b: what a keyword's printed cost asks beyond its mana, as an additional cast cost, or ``None`` when it asks
    nothing (or something the engine cannot pay: `ActivationCost.unrecognized`, which the parser never stores)."""
    text = str(text)
    reveal = KEYWORD_REVEAL_RE.search(text)
    cost = parse_activation_cost(KEYWORD_REVEAL_RE.sub("", text).strip(" ,") if reveal else text)
    if cost.unrecognized:
        return None
    if reveal is not None:
        # RULE 702.37e: "Reveal a black card in your hand" -- the caster's pick among the cards of that colour in hand.
        cost.reveal_from_hand = reveal.group("color").lower()
    cost.mana = ManaCost.parse(_NO_MANA)
    # An additional cost returns permanents through `return_pick`; an alternative cost's `return_to_hand` is the same words.
    if cost.return_to_hand and not cost.return_pick:
        cost.return_pick, cost.return_pick_count, cost.return_to_hand = cost.return_to_hand, 1, None
    if cost.return_to_hand_count:
        count, kind = cost.return_to_hand_count
        cost.return_pick, cost.return_pick_count, cost.return_to_hand_count = kind, count, None
    return None if cost.is_free else cost


def add_additional_costs(first: Optional[ActivationCost], second: Optional[ActivationCost]) -> Optional[ActivationCost]:
    """RULE 601.2b / 601.2f: two additional costs paid together as one. Counts of the same component add; two different
    pickers (a sacrifice and another sacrifice of another kind) cannot share the one slot the payer reads, so the sum is
    flagged `additional_cost_unpayable` (fail closed, like `merge_imposed_cast_cost`)."""
    if first is None or second is None:
        return first or second
    merged = dataclasses.replace(first)
    merged.additional_cost_unpayable = first.additional_cost_unpayable or second.additional_cost_unpayable
    for name in ("pay_life", "discard"):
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
    for name in ("sacrifice", "return_pick", "exile_from_graveyard", "tap_others", "sacrifice_count", "pay_energy"):
        mine, theirs = getattr(merged, name), getattr(second, name)
        if not theirs:
            continue
        if not mine:
            setattr(merged, name, theirs)
        elif name == "sacrifice_count" and mine[1] == theirs[1] and isinstance(mine[0], int) and isinstance(theirs[0], int):
            merged.sacrifice_count = (mine[0] + theirs[0], mine[1])
        elif name == "exile_from_graveyard" and isinstance(mine, int) and isinstance(theirs, int):
            merged.exile_from_graveyard = mine + theirs
        else:
            merged.additional_cost_unpayable = True
    return merged
