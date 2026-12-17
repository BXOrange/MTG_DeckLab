"""BUG-105 -- RULE 601.2b / 118.8: a keyword whose cost is not only mana keeps the whole cost.

"Flashback--{1}{U}, Pay 3 life." is one cost: mana *and* a life payment. The keyword extractor in `keywords.py` reads
only the ``{...}`` symbols (`_COST_RUN`), so such a cost lost its non-mana part (Deep Analysis charged {1}{U} only) and a
cost with no mana at all ("Buyback--Sacrifice a land.") stored no cost, so the option was never offered.

This module reads the printed dash cost of the keywords that can have one and says whether the engine pays every part of
it. Pure (no ``game/`` imports): the words are recognised by the one cost grammar the engine charges from
(`cost_text.scan_cost_text`), so what the gate claims and what is paid cannot drift apart (the `lands.py` idiom).
"""

from __future__ import annotations

import re
from typing import Optional

from .cost_text import count_word_value, scan_cost_text, singularize
from .subtype_vocabulary import SUBTYPES

#: The cost components (`CostScan.hits` names) the engine charges for a keyword's own cost, per keyword slug. A dash cost
#: with an unread word, or a component not listed for its keyword, is not paid by anything: the keyword then carries no
#: cost and its line stays unclaimed (the card is UNMODELED) instead of becoming cheaper than printed.
_HAND_AND_BOARD_COMPONENTS: frozenset[str] = frozenset({
    "pay_life", "sacrifice", "sacrifice_count", "discard", "tap_others", "return_to_hand", "return_count_to_hand",
    "exile_from_graveyard", "pay_energy_word",
})
#: The alternative-cost payer (`GameEngine._pay_alt_cast_cost`) pays no discard.
_ALTERNATIVE_COST_COMPONENTS: frozenset[str] = _HAND_AND_BOARD_COMPONENTS - {"discard"}
#: A cost paid as an additional cost of a cast or of a special action goes through `_pay_additional_cast_cost`, which pays
#: no energy unless the keyword's payer says so (`_REPLICATE_COMPONENTS`); the activated-ability keywords above pay it through
#: the activation payer.
_ADDITIONAL_COST_COMPONENTS: frozenset[str] = _HAND_AND_BOARD_COMPONENTS - {"pay_energy_word"}
#: MEC-187 / RULE 702.56a: a replicate cost is paid once per copy as an additional cost, and the additional-cost payer of a
#: cast pays energy (RULE 107.14) for it (`ActivationCost.pay_energy`, summed over the copies by `add_additional_costs`).
_REPLICATE_COMPONENTS: frozenset[str] = _ADDITIONAL_COST_COMPONENTS | {"pay_energy_word"}
_NO_EXTRA_COMPONENTS: frozenset[str] = frozenset()

#: slug -> (display words as printed on a keyword line, components the engine pays beyond the mana).
NON_MANA_COST_KEYWORDS: dict[str, tuple[tuple[str, ...], frozenset[str]]] = {
    # RULE 702.34a: flashback's non-mana cost is the cast's additional cost; it also reads "Behold three Elementals" and
    # "Exile X blue cards from your graveyard" (the graveyard filter takes a colour word, `cost_text`).
    "flashback": (("flashback",), _ADDITIONAL_COST_COMPONENTS),
    "kicker": (("kicker", "multikicker"), _ADDITIONAL_COST_COMPONENTS),
    "buyback": (("buyback",), _ADDITIONAL_COST_COMPONENTS),
    "cycling": (("cycling",), _HAND_AND_BOARD_COMPONENTS),
    "eternalize": (("eternalize",), _HAND_AND_BOARD_COMPONENTS),
    "embalm": (("embalm",), _HAND_AND_BOARD_COMPONENTS),
    "unearth": (("unearth",), _HAND_AND_BOARD_COMPONENTS),
    "madness": (("madness",), _ALTERNATIVE_COST_COMPONENTS),
    "freerunning": (("freerunning",), _ALTERNATIVE_COST_COMPONENTS),
    "morph": (("morph", "megamorph"), _ADDITIONAL_COST_COMPONENTS),
    # RULE 702.42a / 702.56a / 702.47a: each is an additional cost of the cast, paid by the one additional-cost payer.
    "entwine": (("entwine",), _ADDITIONAL_COST_COMPONENTS),
    "replicate": (("replicate",), _REPLICATE_COMPONENTS),
    "splice": (("splice onto [a-z]+(?: or [a-z]+)?",), _ADDITIONAL_COST_COMPONENTS),
    # Alternative costs the casting pipeline reads only as mana: a dash cost with anything else is never claimed.
    "bestow": (("bestow",), _NO_EXTRA_COMPONENTS),
    "warp": (("warp",), _NO_EXTRA_COMPONENTS),
}

#: RULE 107.14: an energy symbol in a cost is paid with energy counters, not mana.
ENERGY_SYMBOL_RE = re.compile(r"\{E\}", re.I)
#: MEC-187 / RULE 701.4a: "Behold three Elementals" -- choose that many Elementals you control or reveal Elemental cards from
#: your hand, each object once. Keyword-only (like the morph reveal): an activated ability's cost payer pays no behold.
KEYWORD_BEHOLD_RE = re.compile(r"behold\s+(?P<n>\d+|[a-z]+)\s+(?P<type>[a-z]+)\b", re.I)
#: MEC-187 / RULE 118.3: "An opponent gains 5 life" -- a splice cost (Roar of Jukai) paid by giving life to an opponent.
KEYWORD_OPPONENT_LIFE_RE = re.compile(r"an\s+opponent\s+gains\s+(?P<n>\d+)\s+life", re.I)
BEHOLD_COST_KEYWORDS: frozenset[str] = frozenset({"flashback"})
OPPONENT_LIFE_COST_KEYWORDS: frozenset[str] = frozenset({"splice"})


def keyword_behold(text: str) -> Optional[tuple[int, str]]:
    """``(count, creature type)`` of a keyword cost's "Behold N <types>" (RULE 701.4a), or ``None``: also ``None`` for a
    type word that is no card subtype (fail closed: nothing is guessed)."""
    match = KEYWORD_BEHOLD_RE.search(text)
    if match is None:
        return None
    word = singularize(match.group("type").lower())
    return (count_word_value(match.group("n")), word) if word in SUBTYPES else None


#: RULE 702.37e / 118.8: "Morph--Reveal a black card in your hand." -- revealing a card of a colour is a cost of turning the
#: permanent face up. Read here (not in the shared cost grammar, whose activation payer pays no reveal) for the keywords
#: whose payer is the additional-cost payer.
KEYWORD_REVEAL_RE = re.compile(r"reveal\s+an?\s+(?P<color>white|blue|black|red|green)\s+card\s+(?:in|from)\s+your\s+hand", re.I)
REVEAL_COST_KEYWORDS: frozenset[str] = frozenset({"morph"})

_DASH = r"\s*[—–-]\s*"
_DASH_LINE_RES: dict[str, re.Pattern[str]] = {
    slug: re.compile(rf"^(?:{'|'.join(names)}){_DASH}(?P<cost>[^.\n(]+)", re.I | re.M)
    for slug, (names, _components) in NON_MANA_COST_KEYWORDS.items()
}
#: A dash line's cost as printed on a keyword line that names one of the keywords above (the gate reads it too).
_ANY_DASH_LINE_RE = re.compile(
    r"^(?P<keyword>" + "|".join(name for names, _ in NON_MANA_COST_KEYWORDS.values() for name in names) + r")"
    + _DASH + r"(?P<cost>[^.\n(]+)", re.I
)
_HAS_NON_MANA_WORD_RE = re.compile(r"[a-z]", re.I)

#: RULE 702.21a: Ward's cost is paid by the opponent when the ward ability resolves, through the same cost grammar. The
#: pre-existing non-mana ward costs ("Pay 2 life", "Sacrifice a creature") already reach it whole; only the three shapes the
#: mana-symbol regex mangled are read here: a mana-led mixed cost ("{2}, Pay 2 life"), a choice between costs ("Discard a card
#: or pay {2}": no payer asks which one). "Waterbend {4}" keeps its documented simplification (a plain {4} ward).
WARD_DASH_LINE_RE = re.compile(rf"^ward{_DASH}(?P<cost>[^.\n(]+)", re.I | re.M)
#: "or" between two *costs* ("Discard a card or pay {2}"), not inside a list of card types ("an enchantment, instant, or sorcery card").
_COST_CHOICE_RE = re.compile(r"\s+or\s+(?:pay|discard|sacrifice|return|exile|tap|\{)", re.I)
_COST_CHOICE_SPLIT_RE = re.compile(r"\s+or\s+(?=(?:pay|discard|sacrifice|return|exile|tap|\{))", re.I)
_WARD_MANGLED_RE = re.compile(rf"^\{{|{_COST_CHOICE_RE.pattern}", re.I)


def ward_dash_cost(text: str) -> Optional[str]:
    """The whole ward dash cost when it is one of the shapes above, else ``None``."""
    match = WARD_DASH_LINE_RE.search(text)
    if match is None:
        return None
    cost = match.group("cost").strip()
    return cost if _WARD_MANGLED_RE.search(cost) and has_non_mana_part(cost) else None


def cost_choice_alternatives(cost_text: str) -> list[str]:
    """RULE 702.21a: the costs a "<cost> or <cost>" ward text lets the paying player choose between ("Discard a card or pay
    {2}" -> ["Discard a card", "pay {2}"]); one entry for a plain cost. The split is at an "or" that opens another cost
    verb, never inside a list of card types."""
    return [part.strip(" ,") for part in _COST_CHOICE_SPLIT_RE.split(cost_text)]


def ward_cost_payable(cost_text: str) -> bool:
    """Whether the ward payer pays every part of a `ward_dash_cost`: each alternative of a choice between costs is a fully
    read cost (the paying player picks which one, `RulesEngine.resolve_ward_effect`)."""
    for alternative in cost_choice_alternatives(cost_text):
        scan = scan_cost_text(alternative)
        if scan.leftover is not None or not set(scan.hits) <= _HAND_AND_BOARD_COMPONENTS:
            return False
    return True


def has_non_mana_part(cost_text: str) -> bool:
    """Whether ``cost_text`` says anything beyond ``{...}`` symbols."""
    return _HAS_NON_MANA_WORD_RE.search(re.sub(r"\{[^}]*\}", "", cost_text)) is not None


def keyword_dash_cost(slug: str, text: str) -> Optional[str]:
    """The whole printed dash cost of keyword ``slug`` in ``text`` ("{1}{U}, Pay 3 life"), or ``None`` when no line of
    the card prints one for it."""
    pattern = _DASH_LINE_RES.get(slug)
    match = pattern.search(text) if pattern is not None else None
    return match.group("cost").strip() if match is not None else None


def keyword_cost_payable(slug: str, cost_text: str) -> bool:
    """Whether the engine pays every part of ``cost_text`` as keyword ``slug``'s cost (see the module docstring)."""
    entry = NON_MANA_COST_KEYWORDS.get(slug)
    if entry is None:
        return False
    if slug in REVEAL_COST_KEYWORDS:
        cost_text = KEYWORD_REVEAL_RE.sub("", cost_text).strip(" ,")
    if slug in BEHOLD_COST_KEYWORDS and KEYWORD_BEHOLD_RE.search(cost_text):
        if keyword_behold(cost_text) is None:
            return False
        cost_text = KEYWORD_BEHOLD_RE.sub("", cost_text).strip(" ,")
    if slug in OPPONENT_LIFE_COST_KEYWORDS:
        cost_text = KEYWORD_OPPONENT_LIFE_RE.sub("", cost_text).strip(" ,")
        if not cost_text:
            return True
    if "pay_energy_word" not in entry[1] and ENERGY_SYMBOL_RE.search(cost_text):
        return False  # RULE 107.14: the payer of this keyword's cost pays no energy
    scan = scan_cost_text(cost_text)
    return scan.leftover is None and set(scan.hits) <= entry[1]


def keyword_line_cost_unpaid(stripped: str) -> bool:
    """Whether a keyword line prints a dash cost for one of the keywords above that the engine does not pay in full.

    Such a line is not a keyword line: claiming it would count the card as playable while the cost it prints is dropped.
    A pure-mana dash cost ("Flashback--{2}{R}") is the ordinary keyword and always passes."""
    ward = ward_dash_cost(stripped.strip())
    if ward is not None:
        return not ward_cost_payable(ward)
    match = _ANY_DASH_LINE_RE.match(stripped.strip())
    if match is None or not has_non_mana_part(match.group("cost")):
        return False
    keyword = match.group("keyword").lower()
    slug = next(s for s, (names, _c) in NON_MANA_COST_KEYWORDS.items()
                if any(re.fullmatch(name, keyword, re.I) for name in names))
    return not keyword_cost_payable(slug, match.group("cost"))
