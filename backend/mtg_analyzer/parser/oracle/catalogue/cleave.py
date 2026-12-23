"""RULE 702.148: the two rules texts of a card with cleave.

A cleave card prints bracketed words. Cast normally, the brackets are only punctuation and the words stay
(RULE 702.148a); cast for its cleave cost, the bracketed words are removed (RULE 702.148b). `base_view` is the
card as cast normally, `variant` the card as cast with cleave: the same shape as `catalogue/overload.py`.
"""
from copy import copy
import re

from ..normalize import strip_reminder_text


CLEAVE_LINE_RE = re.compile(r"^cleave\s+(?P<cost>(?:\{[^}]+\})+)\.?$", re.I)
#: A bracketed sentence defining X ("... X damage. [X is the number of creatures you control.]"): cast normally, it
#: reads as the "where X is ..." clause the effect parsers already understand.
_BRACKETED_X_DEFINITION = re.compile(r"\.\s*\[(X is [^\]]*?)\.?\]")
_BRACKETED = re.compile(r"\s*\[[^\]]*\]")
_SPACE_BEFORE_PUNCTUATION = re.compile(r"\s+([.,;:])")
_RUN_OF_SPACES = re.compile(r"[ \t]{2,}")


def _lines(card) -> list[str]:
    return strip_reminder_text(getattr(card, "oracle_text", "") or "").splitlines()


def has_cleave_line(card) -> bool:
    return any(CLEAVE_LINE_RE.fullmatch(line.strip()) for line in _lines(card))


def _drop_word(card, word: str) -> list[str]:
    return [name for name in (getattr(card, "keywords", None) or []) if name.lower() != word]


def base_view(card):
    """The card as cast for its mana cost (RULE 702.148a): the square brackets are removed, their words stay."""
    if not has_cleave_line(card):
        return card
    plain = copy(card)
    plain.oracle_text = "\n".join(
        _BRACKETED_X_DEFINITION.sub(lambda m: ", where " + m[1] + ".", line).replace("[", "").replace("]", "")
        for line in _lines(card)
    )
    return plain


def variant(card):
    """The card as cast for its cleave cost (RULE 702.148b): the bracketed words are removed, with the cleave
    line itself, and ``cleave_payment`` holds the cost."""
    lines = _lines(card)
    for i, line in enumerate(lines):
        match = CLEAVE_LINE_RE.fullmatch(line.strip())
        if match:
            cleaved = copy(card)
            cleaved.cleave_payment = match["cost"]
            kept = []
            for index, text in enumerate(lines):
                if index == i:
                    continue
                text = _SPACE_BEFORE_PUNCTUATION.sub(r"\1", _BRACKETED.sub("", text))
                kept.append(_RUN_OF_SPACES.sub(" ", text).strip())
            cleaved.oracle_text = "\n".join(kept)
            cleaved.keywords = _drop_word(card, "cleave")
            return cleaved
    return None
