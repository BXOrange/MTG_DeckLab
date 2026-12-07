"""Type-line word helpers (leaf module: importable from ``card.py`` and the importers alike)."""
from __future__ import annotations

#: RULE 205.1 / 205.3: the type line is "supertypes and card types", then an em dash, then subtypes.
TYPE_LINE_SUBTYPE_SEPARATOR = "—"
#: RULE 712.1 / 715: a multi-face card's cached type line joins the faces' lines with this.
TYPE_LINE_FACE_SEPARATOR = "//"


def type_line_type_words(type_line: str | None) -> frozenset[str]:
    """Lowercase supertype/card-type words of ``type_line``, every face, before each em dash (RULE 205.2a).

    A subtype ("Lander", "Forest") is never included, so "Lander" is not "Land"."""
    words: set[str] = set()
    for face in (type_line or "").lower().split(TYPE_LINE_FACE_SEPARATOR):
        words.update(face.partition(TYPE_LINE_SUBTYPE_SEPARATOR)[0].split())
    return frozenset(words)


def type_line_has_type(type_line: str | None, card_type: str) -> bool:
    """Whether ``card_type`` (e.g. ``"land"``) is a card-type word of ``type_line`` (RULE 205.2a)."""
    return card_type.lower() in type_line_type_words(type_line)
