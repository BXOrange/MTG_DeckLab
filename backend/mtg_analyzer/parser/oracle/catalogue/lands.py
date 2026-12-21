"""RULE 614.1 "enters tapped" land-clause recognition (docs/09).

A tapped-entry clause isn't resolved through the generic effect-handler
table (step 3, `catalogue/handlers.py`) — the engine has its own dedicated
machinery for it (`game/card_registry.land_tap_condition`, consumed by
`RulesEngine.enter_land_tapped`), the same way a mana ability's "add {g}" is
covered without an effect spec (`segmenter.py`'s `_MANA_EFFECT_RE`). This
module is the **single source of truth** for recognising those clauses in
oracle text; both the coverage gate (`gate.py`, claims the line without
emitting a spec) and the engine-facing card-level API
(`game/card_registry.land_tap_condition`, which the engine actually
resolves off of) call into it, so the shapes the gate claims and the shapes
the engine resolves can never drift apart.

Pure — **no `game/` imports** (front-end security boundary, docs/09).
"""

from __future__ import annotations

import re
from typing import Any, Optional

from ..normalize import normalize

#: A tapped-entry clause's subject: either the card's own name (already
#: folded to "~" by `normalize`) or one of the post-2022-templating literal
#: subjects real cards now print ("This land enters tapped unless …").
_SUBJECT = r"(?:this land|this artifact|this creature|this permanent|~)"
#: "enters" or "enters the battlefield" — both appear on real cards.
_ENTERS = r"enters(?: the battlefield)?"

#: Plain tap-land: "~ enters tapped." / "this land enters the battlefield
#: tapped." (35+ cards — the single biggest unclaimed cluster).
_ALWAYS_THEN_NO_UNTAP_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped and (?P<restriction>doesn'?t untap during your untap step)\.?$", re.I
)
_ALWAYS_RE = re.compile(rf"^{_SUBJECT} {_ENTERS} tapped\.?$", re.IGNORECASE)
_TAPPED_WITH_COUNTERS_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped with (?:a|an|\d+) [a-z]+ counters? on it\.?$", re.IGNORECASE
)
#: Thriving lands: "~ enters tapped. As it enters, choose a color other
#: than red."  The first sentence is still an unconditional RULE 614.1
#: tapped-entry replacement; ``tapped_entry_choice_tail`` exposes the second
#: sentence to the ordinary RULE 601.2b enter-choice parser in ``gate.py``.
#: Keep this deliberately limited to the three existing choice families so a
#: compound entry line cannot be claimed while silently dropping new text.
_ALWAYS_THEN_ENTER_CHOICE_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped\.\s*(?P<choice>as it enters, choose a "
    r"(?:creature type|color|basic land type)(?: other than [a-z]+)?)\.?$",
    re.IGNORECASE,
)
#: Shock lands: "As ~ enters the battlefield, you may pay N life. If you
#: don't, it enters tapped." — a genuine choice, RULE 614.1 optional cost.
_PAY_LIFE_RE = re.compile(
    rf"^as {_SUBJECT} {_ENTERS}, you may pay (\d+) life\. "
    r"if you don'?t, it enters tapped\.?$",
    re.IGNORECASE,
)
#: Commander "Battlebond" lands: "~ enters tapped unless you have N or more
#: opponents." — deterministic on the game's player count, not the board.
_UNLESS_OPPONENTS_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped unless you have (\d+) or more opponents\.?$",
    re.IGNORECASE,
)
#: Fast/slow lands: "unless you control N or fewer/more other lands" —
#: deterministic on the board the controller already has (excluding this
#: land itself, since the clause is read before it's added).
_UNLESS_COUNT_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped unless you control (\d+) or (more|fewer) other lands\.?$",
    re.IGNORECASE,
)
#: Positive form of the same board check (Cave of the Frost Dragon cycle):
#: "If you control N or more other lands, this land enters tapped." Same
#: counting rule as `_UNLESS_COUNT_RE`; the engine has one primitive for it, so
#: `tap_clause_condition` folds this into the complementary ``unless_count``
#: (see `_complement_count`).
_IF_COUNT_RE = re.compile(
    rf"^if you control (\d+) or (more|fewer) other lands, {_SUBJECT} {_ENTERS} tapped\.?$",
    re.IGNORECASE,
)
#: A variant counting only *basic* lands rather than any other land.
_UNLESS_BASIC_COUNT_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped unless you control (\d+) or (more|fewer) basic lands\.?$",
    re.IGNORECASE,
)
#: The "Sanctuary" cycle (Mystic Sanctuary/Hall of Storm Giants &c): counts
#: only lands of one named *type* ("other Islands") rather than any other
#: land or every basic — a third `unless_count` sibling alongside the plain
#: and basic-only forms above.
_UNLESS_TYPE_COUNT_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped unless you control (\d+) or (more|fewer) other ([a-z]+?)s?\.?$",
    re.IGNORECASE,
)
#: Check lands: "unless you control a/an <Type> [or a/an <Type> …]" —
#: deterministic on the land *types* the controller already has.
_UNLESS_TYPES_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped unless you control an? (.+?)\.?$",
    re.IGNORECASE,
)
#: A fourth "unless" variant counting the *opponents'* lands rather than the
#: controller's own (distinct from `_UNLESS_COUNT_RE`, "you control", and
#: `_UNLESS_OPPONENTS_RE`, which counts opponent *players*, not lands) — the
#: "Turbulent" land cycle: "~ enters tapped unless your opponents control N
#: or more lands."
#: MEC-43: "~ enters tapped unless it's your first, second, or third turn
#: of the game." (Starting Town-shaped) — deterministic on the game's own
#: turn count, not the board; matched by counting the listed ordinals
#: (a real card always lists a leading 1..N run, "first[, second[, ...]]").
_ORDINALS = ("first", "second", "third", "fourth", "fifth")
_UNLESS_TURN_AT_MOST_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped unless it'?s your ((?:{'|'.join(_ORDINALS)})"
    rf"(?:,? (?:or )?(?:{'|'.join(_ORDINALS)}))*) turns? of the game\.?$",
    re.IGNORECASE,
)
#: PAR-342 (Horned Loch-Whale): "~ enters tapped unless it's your turn." -- deterministic on whose turn it is.
_UNLESS_YOUR_TURN_RE = re.compile(rf"^{_SUBJECT} {_ENTERS} tapped unless it'?s your turn\.?$", re.IGNORECASE)
_UNLESS_OPPONENTS_COUNT_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped unless your opponents control (\d+) or (more|fewer) lands\.?$",
    re.IGNORECASE,
)
#: The Innistrad-block "slow land" life cycle (Abandoned Campground /
#: Bleeding Woods / Lakeside Shack / Peculiar Lighthouse / …, 10 cards):
#: "~ enters tapped unless a player has N or less life." — deterministic on
#: the current life totals of *any* player (the controller or an opponent),
#: read off the game state exactly as `unless_opponents_count` reads the
#: board. Only the "N or less" form is printed; "N or more" would flip
#: `cmp`, kept out until a real card needs it.
_UNLESS_LIFE_RE = re.compile(
    rf"^{_SUBJECT} {_ENTERS} tapped unless a player has (\d+) or less life\.?$",
    re.IGNORECASE,
)
#: The mirror image of a shock land (Mariposa Military Base): untapped by
#: default, with a *bonus* for choosing tapped instead of a cost to avoid
#: it — "You may have this land enter tapped. If you do, you get two rad
#: counters." Narrowly scoped to this exact real-card shape (rad counters)
#: rather than a generic bonus-effect grammar, matching this module's own
#: "one regex per real templating" style.
_OPTIONAL_BONUS_RAD_RE = re.compile(
    rf"^you may have {_SUBJECT} enter tapped\. if you do, you get (\d+|a|an) rad counters?\.?$",
    re.IGNORECASE,
)
#: "Reveal land" cycle (Battle for Zendikar's original cycle, reprinted
#: verbatim as Duskmourn's "Snarl" lands): "As ~ enters, you may reveal a
#: Forest or Plains card from your hand. If you don't, ~ enters tapped." —
#: genuinely optional like a shock land's pay-life choice, *not*
#: deterministic like `_UNLESS_TYPES_RE`'s check lands: the controller can
#: hold a matching card and still choose not to reveal it (hidden
#: information), so this needs its own interactive `pending_choice` rather
#: than being decided off the board.
_REVEAL_TYPES_RE = re.compile(
    rf"^as {_SUBJECT} {_ENTERS}, you may reveal an? (.+?) card from your hand\. "
    rf"if you don'?t, {_SUBJECT} enters tapped\.?$",
    re.IGNORECASE,
)
#: Tarkir/Brothers' War's "reveal or control" lands (Temple of the Dragon Queen,
#: Fortified Beachhead): the reveal land's interactive choice *plus* a board
#: check that skips it — "As ~ enters, you may reveal a Dragon card from your
#: hand. ~ enters tapped unless you revealed a Dragon card this way or you
#: control a Dragon." The one type repeats across all three mentions.
_REVEAL_OR_CONTROL_RE = re.compile(
    rf"^as {_SUBJECT} {_ENTERS}, you may reveal an? (.+?) card from your hand\. "
    rf"{_SUBJECT} enters tapped unless you revealed an? \1 card this way or you control an? \1\.?$",
    re.IGNORECASE,
)


def _split_types_clause(clause: str) -> list[str]:
    """"a mountain or a forest" → ``["mountain", "forest"]`` (each subsequent
    item repeats its own "a"/"an" per official templating)."""
    types: list[str] = []
    for part in re.split(r"\s+or\s+", clause):
        part = re.sub(r"^an?\s+", "", part.strip(), flags=re.IGNORECASE).strip()
        if part:
            types.append(part.lower())
    return types


def _complement_count(cmp_word: str, count: int) -> tuple[str, int]:
    """Negate "N or more/fewer" over a whole-number land count.

    "Tapped if others >= N" is "untapped iff others <= N - 1" and "tapped if
    others <= N" is "untapped iff others >= N + 1": exact, because the count is
    an integer. That lets the positive "if you control ..." template reuse the
    engine's ``unless_count`` evaluation instead of a parallel condition kind.
    """
    if cmp_word.lower() == "fewer":
        return "ge", count + 1
    return "le", count - 1


def tap_clause_condition(line: str) -> Optional[dict[str, Any]]:
    """Classify one **already-normalized** oracle line as a RULE 614.1
    tapped-entry clause, or ``None`` if it isn't one.

    Every pattern here **full-matches** the line — never claims a line that
    has extra, unrecognized text tacked onto a recognized shape, which is
    what keeps the coverage gate fail-closed (docs/09). Returns one of:

    - ``{"kind": "always"}`` — a plain tap-land, unconditionally tapped.
    - ``{"kind": "pay_life", "amount": N}`` — a shock land: the controller
      may pay ``N`` life to keep it untapped, a genuine interactive choice.
    - ``{"kind": "optional_bonus_rad", "amount": N}`` — the mirror image
      (Mariposa Military Base): untapped by default, with the controller
      able to choose tapped instead for ``N`` rad counters.
    - ``{"kind": "unless_types", "types": [...]}`` — a check land: untapped
      iff the controller already controls a land of one of these types.
    - ``{"kind": "unless_count", "cmp": "le" | "ge", "count": N}`` — a fast
      land (``"le"``) or slow land (``"ge"``): untapped iff the count of
      *other* lands the controller controls compares as stated. The
      basic-land-counting variant additionally sets ``"basic": True``.
    - ``{"kind": "unless_opponents", "count": N}`` — a Commander
      "Battlebond" land: untapped iff the game has at least ``N`` opponents
      of the controller.
    - ``{"kind": "unless_turn_at_most", "count": N}`` — MEC-43, Starting
      Town-shaped: untapped iff it's still (any player's, not just the
      controller's — see the engine-side simplification note)
      ``count``-or-earlier turn of the game.
    - ``{"kind": "unless_your_turn"}`` — untapped iff it is the entering permanent's controller's turn.
    - ``{"kind": "unless_opponents_count", "cmp": "le" | "ge", "count": N}``
      — the "Turbulent" land cycle: untapped iff the *total* count of lands
      across all opponents compares as stated (unlike ``unless_count``,
      which counts the controller's own other lands).
    - ``{"kind": "unless_life", "cmp": "le", "count": N}`` — the Innistrad
      "slow land" life cycle: untapped iff *any* player's life total is
      ``N`` or less.
    - ``{"kind": "reveal_types", "types": [...]}`` — the "reveal land" cycle:
      the controller may reveal a card of one of these types from hand to
      keep it untapped, a genuine interactive choice (like ``pay_life``),
      not a deterministic board check (like ``unless_types``). With
      ``"or_control": True`` (Temple of the Dragon Queen) controlling a
      permanent of one of the types also keeps it untapped, with no choice.
    """
    if _ALWAYS_THEN_ENTER_CHOICE_RE.match(line) or _ALWAYS_THEN_NO_UNTAP_RE.match(line):
        return {"kind": "always"}
    match = _PAY_LIFE_RE.match(line)
    if match:
        return {"kind": "pay_life", "amount": int(match.group(1))}
    match = _OPTIONAL_BONUS_RAD_RE.match(line)
    if match:
        amount = 1 if match.group(1).lower() in ("a", "an") else int(match.group(1))
        return {"kind": "optional_bonus_rad", "amount": amount}
    match = _UNLESS_OPPONENTS_COUNT_RE.match(line)
    if match:
        cmp_op = "le" if match.group(2).lower() == "fewer" else "ge"
        return {"kind": "unless_opponents_count", "cmp": cmp_op, "count": int(match.group(1))}
    match = _UNLESS_LIFE_RE.match(line)
    if match:
        return {"kind": "unless_life", "cmp": "le", "count": int(match.group(1))}
    match = _UNLESS_TURN_AT_MOST_RE.match(line)
    if match:
        listed = re.findall("|".join(_ORDINALS), match.group(1), re.IGNORECASE)
        return {"kind": "unless_turn_at_most", "count": len(listed) or 1}
    if _UNLESS_YOUR_TURN_RE.match(line):
        return {"kind": "unless_your_turn"}
    match = _UNLESS_OPPONENTS_RE.match(line)
    if match:
        return {"kind": "unless_opponents", "count": int(match.group(1))}
    match = _IF_COUNT_RE.match(line)
    if match:
        cmp_op, count = _complement_count(match.group(2), int(match.group(1)))
        return {"kind": "unless_count", "cmp": cmp_op, "count": count}
    match = _UNLESS_BASIC_COUNT_RE.match(line)
    if match:
        cmp_op = "le" if match.group(2).lower() == "fewer" else "ge"
        return {
            "kind": "unless_count",
            "cmp": cmp_op,
            "count": int(match.group(1)),
            "basic": True,
        }
    match = _UNLESS_COUNT_RE.match(line)
    if match:
        cmp_op = "le" if match.group(2).lower() == "fewer" else "ge"
        return {"kind": "unless_count", "cmp": cmp_op, "count": int(match.group(1))}
    match = _UNLESS_TYPE_COUNT_RE.match(line)
    if match:
        cmp_op = "le" if match.group(2).lower() == "fewer" else "ge"
        return {
            "kind": "unless_count", "cmp": cmp_op, "count": int(match.group(1)),
            "type": match.group(3).lower(),
        }
    match = _UNLESS_TYPES_RE.match(line)
    if match:
        types = _split_types_clause(match.group(1))
        if types:
            return {"kind": "unless_types", "types": types}
    match = _REVEAL_TYPES_RE.match(line)
    if match:
        types = _split_types_clause(match.group(1))
        if types:
            return {"kind": "reveal_types", "types": types}
    match = _REVEAL_OR_CONTROL_RE.match(line)
    if match:
        types = _split_types_clause(match.group(1))
        if types:
            return {"kind": "reveal_types", "types": types, "or_control": True}
    if _ALWAYS_RE.match(line) or _TAPPED_WITH_COUNTERS_RE.match(line):
        return {"kind": "always"}
    return None


def tapped_entry_choice_tail(line: str) -> Optional[str]:
    """Return the RULE 601.2b choice part of a recognized compound tap land.

    ``tap_clause_condition`` owns the RULE 614.1 part and the coverage gate
    must still feed the remaining "as it enters" sentence to the enter-choice
    parser; otherwise a Thriving land would be marked covered but never retain
    its chosen colour.  ``None`` means this isn't that tightly-scoped compound
    shape.
    """
    match = _ALWAYS_THEN_ENTER_CHOICE_RE.match(line)
    return match.group("choice") if match else None


def tapped_entry_untap_tail(line: str) -> Optional[str]:
    match = _ALWAYS_THEN_NO_UNTAP_RE.fullmatch(line)
    return f"~ {match['restriction']}" if match else None


def land_tap_condition(card: Any) -> dict[str, Any]:
    """How ``card``'s RULE 614.1 tapped-entry resolves, read off its text.

    Normalizes the card's oracle text the same way the front-end pipeline
    does (self-name folded to "~", reminder text stripped, number words
    folded to digits — docs/09 step 1) and classifies each line with
    `tap_clause_condition`, so the shapes recognised here can never drift
    from the shapes the coverage gate (`gate.py`) claims.

    Returns ``{"kind": "never"}`` when no line matches a recognized
    tapped-entry clause — a normal land, or a conditional shape not (yet)
    recognized (fails safe: untapped rather than wrongly forcing it down).
    """
    text = getattr(card, "oracle_text", "") or ""
    normalized = normalize(text, getattr(card, "name", None))
    for line in normalized.split("\n"):
        line = line.strip()
        if not line:
            continue
        condition = tap_clause_condition(line)
        if condition is not None:
            return condition
    return {"kind": "never"}
