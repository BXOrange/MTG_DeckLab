"""The keyword-ability catalogue — RULE 702, the privileged fast-path handler.

Reference: docs/concepts/09_ORACLE_EFFECT_PARSER.md ("Keyword abilities: the
privileged fast-path handler class"); the vocabulary itself is RULE 702
(``docs/Reference/rules_wiki/`` maps ``702.<n>`` → its line in the CR source).

Keyword abilities are a **closed, named vocabulary** — the cheapest,
highest-confidence, most frequent clauses in the game — so we treat them as
a first-class handler class rather than free-text regex. Every keyword here
is one row: its canonical slug, display name, the CR rule that defines it,
and its **shape**:

* ``FLAG``        — no parameter (``Flying``, ``Deathtouch``) → a bare
  ``keyword`` `AbilitySpec`.
* ``NUMBER``      — ``Keyword N`` (``Annihilator 2``, ``Toxic 1``).
* ``COST``        — ``Keyword {cost}`` (``Kicker {2}{R}``, ``Ward {2}``),
  possibly after a dash or a short qualifier (``Equip Bird {2}``,
  ``Escape—{2}{B}{B}``).
* ``NUMBER_COST`` — ``Keyword N—{cost}`` (``Suspend 4—{1}{U}``,
  ``Reinforce 2—{1}{G}``).
* ``QUALITY``     — a word/phrase parameter that is neither a number nor a
  mana cost (``Protection from red``, ``Islandwalk``, ``Enchant creature``).

Parametric shapes carry a compiled **regex** that pulls the one parameter
out of the card's oracle line; the flag shapes need none. The regex for the
regular shapes is generated from the display name; the handful of irregular
`QUALITY` keywords get a hand-written pattern (below).

Pure data + regex only — **no `game/` imports** (docs/09: the front-end is
the security boundary; it emits whitelisted `{name, param}` data, never
behaviour). Binding a keyword spec to engine behaviour is the back-end's
job and is deliberately still out of scope here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Optional

from ..spec import AbilitySpec, ParserProvenance, SpecValidationError
from .subgrammars import COLOR_LETTERS
from .subtype_vocabulary import SUBTYPES
from .cost_text import scan_cost_text
from .keyword_costs import (
    NON_MANA_COST_KEYWORDS, has_non_mana_part, keyword_cost_payable, keyword_dash_cost, ward_cost_payable, ward_dash_cost,
)
from .levels import leveler_base_text

if TYPE_CHECKING:  # pragma: no cover - typing only; keeps the front-end pure
    from ....models.cards.card import Card


class KeywordShape(Enum):
    """How a keyword carries its parameter (docs/09 "Two shapes")."""

    FLAG = "flag"
    NUMBER = "number"
    COST = "cost"
    NUMBER_COST = "number_cost"
    QUALITY = "quality"


_PARAMETRIC: frozenset[KeywordShape] = frozenset(
    {KeywordShape.NUMBER, KeywordShape.COST, KeywordShape.NUMBER_COST, KeywordShape.QUALITY}
)

#: RULE 702.47a: "Splice onto Arcane" / "Splice onto instant or sorcery": the host quality the engine can announce.
_SPLICE_ONTO_RE = re.compile(r"splice onto\s+(?P<quality>arcane|instant or sorcery)\b", re.I)

#: A run of one or more mana/cost symbols — ``{2}{R}``, ``{W/U}``, ``{X}`` —
#: allowing whitespace between pips. ``[^}]+`` keeps each pip opaque so hybrid
#: and Phyrexian symbols pass through untouched.
_COST_RUN = r"\{[^}]+\}(?:\s*\{[^}]+\})*"

#: The gap the cost extractor may skip between the keyword name and the cost:
#: a short qualifier ("Equip Bird ", "Craft with three artifacts ") or a dash,
#: but never across a sentence end or into the braces themselves.
_GAP = r"[^.\n{]*?"


#: The one equip rider the keyword line carries as a flag: a mana cost, then "Activate only once each turn." (`ActivatedAbility.once_per_turn`).
EQUIP_ONCE_EACH_TURN_RE = re.compile(rf"^equip\s+{_COST_RUN}\.\s*activate only once each turn\.?\s*$", re.I | re.M)
#: BUG-62: Crew's identical rider ("Crew 1. Activate only once each turn."), carried as `once_per_turn` on the crew ability.
CREW_ONCE_EACH_TURN_RE = re.compile(r"^crew\s+\d+\.\s*activate only once each turn\.?(?:\s*\([^)]*\))?\s*$", re.I | re.M)


#: RULE 702.6a/702.6e (BUG-94): a printed "Equip <quality> {N}" line ("Equip Knight {1}", "Equip legendary creature {1}") is its own
#: restricted equip ability, bound by the segmenter; only a line whose cost follows the keyword directly is the plain keyword.
EQUIP_QUALIFIED_LINE_RE = re.compile(
    rf"^equip\s+(?!abilities\b|costs?\b)(?P<quality>[^\n{{\u2014\u2013.-]*?[^\s{{])\s+(?P<cost>{_COST_RUN})\s*\.?(?:\s*\(.*)?$", re.I | re.M
)
#: The plain keyword line: "Equip {N}", a dash cost, or "Equip {N}. Activate only once each turn."
EQUIP_PLAIN_LINE_RE = re.compile(r"^equip\s*(?:\{|[\u2014\u2013-])", re.I | re.M)

#: RULE 702.6a: "Equip—<cost>[. Activate only once each turn.]" -- a cost with no mana symbol leading it ("Sacrifice a creature",
#: "Pay 3 life", "{2}, Pay 2 life"). The mana-only `equip` regex below would read a stray "{3}" out of "Pay {3} or discard a card".
EQUIP_DASH_COST_RE = re.compile(
    r"^(?:[^\n\u2014]+?\s\u2014\s)?equip\s*[\u2014\u2013-]\s*(?P<cost>[^.\n(]+?)\.(?P<once>\s*activate only once each turn\.)?\s*(?:\(.*)?$", re.I | re.M
)


RECONFIGURE_DASH_COST_RE = re.compile(r"^reconfigure\s*[\u2014\u2013-]\s*(?P<cost>[^.\n(]+?)\.?\s*(?:\(.*)?$", re.I | re.M)


#: RULE 702.24a: "Cumulative upkeep—<cost>" with a non-mana (or mana) dash cost. Only the cost shapes
#: `CumulativeUpkeepEffect` can pay once per age counter are recognised (BUG-64): a mana run, "Pay N life",
#: "Sacrifice a <type>", "Put a -1/-1 counter on this <type>" and "Discard a card". Any other dash cost (a joke,
#: "Flip a coin", an opponent's benefit, "Add {R}", a mixed "Pay {B} and 1 life") is not payable, so the line stays
#: unclaimed rather than becoming an upkeep that ages the permanent but asks for nothing.
CUMULATIVE_UPKEEP_DASH_RE = re.compile(r"cumulative upkeep\s*[\u2014\u2013-]\s*(?P<cost>[^.\n(]+)", re.I)
_CUMULATIVE_UPKEEP_PAYABLE_RE = re.compile(
    r"(?:\{[^}]+\})+|pay \d+ life|sacrifice an? [a-z]+|put an? -1/-1 counter on (?:this [a-z]+|~)|discard a card", re.I
)


def equip_dash_alternatives(cost_text: str, once: bool = False) -> Optional[list[str]]:
    """The costs of a dash equip cost written "Pay <cost> or <cost>" (Bloodthorn Flail), each fully represented by the cost
    grammar, or ``None`` for any other shape. "Activate only once each turn" (``once``) limits the one ability, which two
    bound abilities would each get separately (RULE 602.5b), so that form stays unclaimed."""
    if once:
        return None
    parts = re.split(r"\s+or\s+", cost_text.strip(), flags=re.I)
    if len(parts) < 2 or any(scan_cost_text(part).leftover is not None for part in parts):
        return None
    return [re.sub(r"^pay\s+(?=\{)", "", part.strip(), flags=re.I) for part in parts]


def cumulative_upkeep_dash_payable(cost_text: str) -> bool:
    """Whether a "Cumulative upkeep—<cost>" dash cost is one the engine pays per age counter (RULE 702.24b)."""
    return _CUMULATIVE_UPKEEP_PAYABLE_RE.fullmatch(cost_text.strip().rstrip(".")) is not None


#: RULE 702.24a: "Cumulative upkeep {G} or {W}" -- "each choice is made separately for each age counter", so each counter
#: is paid with either symbol. Exactly a hybrid symbol (RULE 107.4e: "{G/W}" is paid with {G} or {W}), repeated once per
#: counter, so the alternatives ride the keyword as that hybrid symbol and the ordinary hybrid payment path pays them.
_CUMULATIVE_UPKEEP_MANA_ALTERNATIVES_RE = re.compile(
    r"cumulative upkeep\s+\{(?P<a>[WUBRG])\}\s+or\s+\{(?P<b>[WUBRG])\}(?=\s*(?:\(|$|[,.]))", re.I | re.M
)


def cumulative_upkeep_mana_alternatives(text: str) -> Optional[str]:
    """The per-counter hybrid cost ("{G/W}") for a "Cumulative upkeep {G} or {W}" line, else ``None``."""
    m = _CUMULATIVE_UPKEEP_MANA_ALTERNATIVES_RE.search(text)
    if m is None or m.group("a").upper() == m.group("b").upper():
        return None
    return "{" + m.group("a").upper() + "/" + m.group("b").upper() + "}"


def _slug(name: str) -> str:
    """A display/Scryfall keyword name → its canonical catalogue slug.

    ``"First Strike"`` → ``"first_strike"``, ``"Jump-Start"`` →
    ``"jump_start"``, ``"For Mirrodin!"`` → ``"for_mirrodin"``, ``"∞"`` →
    ``"infinity"``. Matches how Scryfall's ``keywords`` array normalizes once
    lowercased, so the array can anchor the pass by slug.
    """
    s = name.strip().lower().replace("∞", "infinity")
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


# --- The irregular QUALITY keywords: one hand-written extractor each --------
# Their parameter is a word/phrase, not a number or a cost, so each needs its
# own small anchored regex (the shared cost/number builders don't apply).
# ``"equip"`` below is the one COST-shape exception, kept here rather than
# in `_auto_regex` since it's a single-keyword override, not a shape-wide rule.

_SPECIAL_REGEX: dict[str, re.Pattern[str]] = {
    # RULE 702.82a: an ability on the entrant, never one mentioned in an effect.
    # RULE 702.82a: "Devour [quality] N" sacrifices that quality instead of creatures (Famished Worldsire: "Devour land 3").
    "devour": re.compile(r"^devour[ \t]+(?:(?P<quality>[a-z]+)[ \t]+)?(?P<n>\d+)(?=[ \t]*(?:\(|[,.]|$))", re.I | re.M),
    # RULE 702.185a: the card's own Warp cost is on its keyword line.
    # A preceding grant ("cards in your hand have warp {3}") must not
    # replace that cost; a non-mana rider must not be silently discarded.
    "warp": re.compile(
        rf"^warp\s*[—–-]?\s*(?P<cost>{_COST_RUN})\s*\.?\s*(?=\(|$)",
        re.I | re.M,
    ),
    # RULE 702.16 — "protection from <quality>" up to the clause end. The
    # trailing lookahead also stops before a reminder-text parenthetical that
    # follows a space rather than punctuation ("Protection from black (This
    # creature can't be...)") — without ``\s\(`` there, the non-greedy quality
    # group swallows past the intended word looking for a stop char that
    # never comes on the same line, and the match fails outright.
    "protection": re.compile(
        r"protection from (?P<quality>[a-z][a-z ]*?)(?=[.,;\n)]|$| and |\s\()", re.I
    ),
    # RULE 702.11b — "hexproof from <quality>" (Knight of Grace's "hexproof
    # from black", Niv-Mizzet, Guildpact's "hexproof from multicolored").
    # Same reminder-text lookahead as protection, above. Bare "Hexproof" has
    # no "from" clause to match, so the quality is simply omitted for it
    # (docs/09 fail-safe — see `_extract_param`), same as any other QUALITY
    # keyword printed without its parameter.
    "hexproof": re.compile(
        r"hexproof from (?P<quality>[a-z][a-z ]*?)(?=[.,;\n)]|$| and |\s\()", re.I
    ),
    # RULE 702.5 — "Enchant <what it can be attached to>" (PAR-323: a hyphen is part of the quality, "non-Wall creature").
    # ``quality`` stops
    # before a trailing controller clause ("... you control" / "... you
    # don't control" / "... an opponent controls" — Betrayal, MEC-63 bug
    # report 2026-09-04) so it stays the bare type ("creature"), not the
    # whole clause; that clause is captured separately as ``controller``
    # (`_extract_param` normalizes it to the "you"/"not_you" vocabulary
    # `targeting.py`'s enchant dispatch already reads for every other
    # controller-scoped restriction) rather than dropped on the floor —
    # RULE 303.4c makes this a real targeting restriction, not cosmetic
    # flavor text, and a bot picking "first legal target" had nothing
    # stopping it from enchanting its own creature with a "you don't
    # control" Aura before this was captured at all.
    "enchant": re.compile(
        r"\benchant\s+(?P<quality>[a-z][a-z \-]*?)"
        r"(?:\s+(?P<controller>you control|you don'?t control|an opponent controls))?"
        r"(?=[.\n(]|$)",
        re.I,
    ),
    # RULE 702.14 — "<type>walk"; also matched by slug prefix in parse_keywords.
    "landwalk": re.compile(r"\b(?P<quality>[a-z]+)walk\b", re.I),
    # RULE 702.41 — "affinity for <type>".
    "affinity": re.compile(r"affinity for (?P<quality>[a-z][a-z ]*?)(?=[.\n(]|$)", re.I),
    # RULE 702.48 — "<type> offering".
    "offering": re.compile(r"(?P<quality>[a-z]+) offering", re.I),
    # RULE 702.72 — "Champion a/an <type>".
    "champion": re.compile(r"champion an? (?P<quality>[a-z][a-z ]*?)(?=[.\n(]|$)", re.I),
    # RULE 702.174 — "Gift a/an <something>". `GIFT_QUALITIES` below is the
    # closed set the CR defines (702.174d-i); any other word stays unclaimed.
    "gift": re.compile(r"gift an? (?P<quality>[a-z][a-z ]*?)(?=[.\n(]|$)", re.I),
    # RULE 702.6e (MEC-43): "Equip commander {N}" is a genuinely *separate*
    # ability that coexists with the plain "Equip {M}" line (not a
    # qualifier-restricted Equip variant the way "Equip Bird {2}" is one
    # single ability) — Commander's Plate prints both, and `_auto_regex`'s
    # plain COST pattern's non-greedy gap (built for exactly the "Equip
    # Bird {2}" shape) would otherwise swallow "commander" as if it were
    # such a qualifier and capture the wrong ({3}, not {5}) cost for the
    # ordinary Equip ability every registered card reads off Scryfall's
    # single "Equip" keyword slug. The negative lookahead skips straight
    # past an "Equip commander {N}" line to find the real plain-Equip cost
    # instead. "Equip commander" itself isn't separately recognized here —
    # only 2 cards cache-wide print it, and Commander's Plate's own is
    # hand-authored (`game/card_catalogue`) rather than built as a
    # second keyword shape for that small a yield.
    # PAR-109: "Equip planeswalker {1}" (Luxior, Giada's Gift) is a second Equip ability that attaches to planeswalkers only
    # (hand-authored); the plain "Equip {3}" below it is the card's creature Equip -- "creature or planeswalker" still
    # reads as the creature cost (Luxior and Shadowspear).
    # BUG-1: "Equip abilities you activate … cost {1} less" (Bladehold War-Whip) is a static, not the keyword line — without the
    # ``abilities`` exclusion the gap ran on into that line's discount and stamped {1} as the card's equip cost.
    "equip": re.compile(
        rf"\bEquip\b(?!\s+[A-Za-z]){_GAP}(?P<cost>{_COST_RUN})", re.I,
    ),
}

#: RULE 702.174d-i (MEC-106): the gifts the Comprehensive Rules define, as the lowercased
#: ``quality`` of "Gift a/an `<quality>`". A card promising anything else (an un-card's
#: "Gift a Rhystic Study") must stay unclaimed rather than parse to a gift that does nothing.
GIFT_QUALITIES: tuple[str, ...] = ("card", "food", "treasure", "tapped fish", "extra turn", "octopus")


#: RULE 702.74b's Modern Horizons Incarnation cycle uses a non-mana Evoke
#: payment.  The narrow grammar is intentional: one coloured card from hand
#: can reuse the engine's existing RULE 118.9 hand-exile cost machinery.
_EVOKE_EXILE_COLOR_RE = re.compile(
    r"evoke\s*[—-]\s*exile a (?P<color>white|blue|black|red|green) card from your hand",
    re.I,
)
#: PAR-63: the shared map.
_COLOR_LETTERS = COLOR_LETTERS

#: Ward's cost line may be a non-mana clause ("Ward—Discard a card.",
#: "Ward—Pay 3 life.", "Ward—Sacrifice a creature.") that the mana-only
#: ``_auto_regex`` COST pattern above can't see (RULE 702.21 puts no
#: constraint on the cost's shape, unlike most other COST-shaped keywords in
#: this table, which are mana-only on every real card). Captured as free
#: text — not whitespace-collapsed like a mana run — so
#: `game/costs.parse_activation_cost` (the same grammar a "<cost>: <effect>"
#: activated ability's cost already goes through, RULE 602.1) can recognize
#: it downstream. Only consulted as a fallback when the mana regex above
#: finds nothing.
_WARD_TEXT_COST_RE = re.compile(
    r"\bward\b[\s—-]*(?P<cost>[a-zA-Z][^.\n(]*?)\s*(?=[.\n(]|$)", re.I
)

#: Echo's non-mana cost line ("Echo—Discard a card."), read like Ward's: free text for `game/costs.parse_activation_cost`.
_ECHO_TEXT_COST_RE = re.compile(r"\becho\b[\s—-]*(?P<cost>[a-zA-Z][^.\n(]*?)\s*(?=[.\n(]|$)", re.I)
#: RULE 702.30a: the echo dash costs the sacrifice-unless-pay choice pays: a mana run, a discard, a land sacrifice count.
_ECHO_PAYABLE_RE = re.compile(r"(?:\{[^}]+\})+|discard a card|sacrifice (?:a|two) lands?", re.I)
ECHO_DASH_RE = re.compile(r"echo\s*[\u2014\u2013-]\s*(?P<cost>[^.\n(]+)", re.I)


def echo_dash_payable(cost_text: str) -> bool:
    """Whether an "Echo—<cost>" dash cost is one the engine pays (RULE 702.30a); any other leaves the line unclaimed."""
    return _ECHO_PAYABLE_RE.fullmatch(cost_text.strip().rstrip(".")) is not None

#: Escape's cost line is a comma-joined "{mana}, Exile N other cards from
#: your graveyard" (RULE 702.138b) — the mana-only ``_auto_regex`` COST
#: pattern above only ever sees the ``{...}`` pips, silently dropping the
#: exile-count clause. Unlike Ward's fallback (only consulted when the mana
#: regex finds nothing), this one always wins for Escape: the full clause is
#: needed downstream, not just the mana portion, so `game/costs.
#: parse_activation_cost` can recognize both components together.
_ESCAPE_TEXT_COST_RE = re.compile(
    r"\bescape\b[\s—-]*(?P<cost>[^.\n(]*?)\s*(?=[.\n(]|$)", re.I
)


#: RULE 702.33b "Kicker {1}{U} and/or {B}": the two printed kicker costs.
KICKER_AND_OR_RE = re.compile(
    rf"\bkicker\s+(?P<first>{_COST_RUN})\s+and/or\s+(?P<second>{_COST_RUN})", re.IGNORECASE
)


def _auto_regex(display: str, shape: KeywordShape) -> Optional[re.Pattern[str]]:
    """The parameter extractor for a *regular* parametric keyword.

    Built from the display name, so ``Annihilator`` → ``Annihilator (\\d+)``
    and ``Kicker`` → ``Kicker … {cost}``. Returns ``None`` for ``FLAG`` (no
    parameter) and ``QUALITY`` (which uses a hand-written ``_SPECIAL_REGEX``).
    """
    name = re.escape(display)
    if shape is KeywordShape.NUMBER:
        return re.compile(rf"{name}\s+(?P<n>\d+)", re.I)
    if shape is KeywordShape.COST:
        return re.compile(rf"{name}{_GAP}(?P<cost>{_COST_RUN})", re.I)
    if shape is KeywordShape.NUMBER_COST:
        return re.compile(rf"{name}\s+(?P<n>\d+){_GAP}(?P<cost>{_COST_RUN})", re.I)
    return None


@dataclass(frozen=True)
class KeywordDef:
    """One catalogue row: a keyword's identity, shape, and param extractor."""

    slug: str
    display: str
    shape: KeywordShape
    rule: str
    regex: Optional[re.Pattern[str]] = None

    @property
    def is_parametric(self) -> bool:
        return self.shape in _PARAMETRIC


# --- The vocabulary ---------------------------------------------------------
# (display, shape, RULE) for every keyword ability in RULE 702, in CR order.
# The slug and — for parametric shapes — the extractor regex are derived.

_F, _N, _C, _NC, _Q = (
    KeywordShape.FLAG,
    KeywordShape.NUMBER,
    KeywordShape.COST,
    KeywordShape.NUMBER_COST,
    KeywordShape.QUALITY,
)

_TABLE: list[tuple[str, KeywordShape, str]] = [
    ("Deathtouch", _F, "702.2"),
    ("Defender", _F, "702.3"),
    ("Double Strike", _F, "702.4"),
    ("Enchant", _Q, "702.5"),
    ("Equip", _C, "702.6"),
    ("First Strike", _F, "702.7"),
    ("Flash", _F, "702.8"),
    ("Flying", _F, "702.9"),
    ("Haste", _F, "702.10"),
    ("Hexproof", _Q, "702.11"),
    ("Indestructible", _F, "702.12"),
    ("Intimidate", _F, "702.13"),
    ("Landwalk", _Q, "702.14"),
    ("Lifelink", _F, "702.15"),
    ("Protection", _Q, "702.16"),
    ("Reach", _F, "702.17"),
    ("Shroud", _F, "702.18"),
    ("Trample", _F, "702.19"),
    # RULE 702.19c: a variant of trample (its own keyword ability, redundant only with itself, 702.19g) that lets the excess past
    # a planeswalker's loyalty go to that planeswalker's controller. Scryfall folds it into "Trample" in its keyword array.
    ("Trample over planeswalkers", _F, "702.19"),
    ("Vigilance", _F, "702.20"),
    ("Ward", _C, "702.21"),
    ("Banding", _F, "702.22"),
    ("Rampage", _N, "702.23"),
    ("Cumulative Upkeep", _C, "702.24"),
    ("Flanking", _F, "702.25"),
    ("Phasing", _F, "702.26"),
    ("Buyback", _C, "702.27"),
    ("Shadow", _F, "702.28"),
    ("Cycling", _C, "702.29"),
    ("Echo", _C, "702.30"),
    ("Horsemanship", _F, "702.31"),
    ("Fading", _N, "702.32"),
    ("Kicker", _C, "702.33"),
    ("Flashback", _C, "702.34"),
    ("Madness", _C, "702.35"),
    ("Fear", _F, "702.36"),
    ("Morph", _C, "702.37"),
    ("Amplify", _N, "702.38"),
    ("Provoke", _F, "702.39"),
    ("Storm", _F, "702.40"),
    ("Affinity", _Q, "702.41"),
    ("Entwine", _C, "702.42"),
    ("Modular", _N, "702.43"),
    ("Sunburst", _F, "702.44"),
    ("Bushido", _N, "702.45"),
    ("Soulshift", _N, "702.46"),
    ("Splice", _C, "702.47"),
    ("Offering", _Q, "702.48"),
    ("Ninjutsu", _C, "702.49"),
    ("Epic", _F, "702.50"),
    ("Convoke", _F, "702.51"),
    ("Dredge", _N, "702.52"),
    ("Transmute", _C, "702.53"),
    ("Bloodthirst", _N, "702.54"),
    ("Haunt", _F, "702.55"),
    ("Replicate", _C, "702.56"),
    ("Forecast", _C, "702.57"),
    ("Graft", _N, "702.58"),
    ("Recover", _C, "702.59"),
    ("Ripple", _N, "702.60"),
    ("Split Second", _F, "702.61"),
    ("Suspend", _NC, "702.62"),
    ("Vanishing", _N, "702.63"),
    ("Absorb", _N, "702.64"),
    ("Aura Swap", _C, "702.65"),
    ("Delve", _F, "702.66"),
    ("Fortify", _C, "702.67"),
    ("Frenzy", _N, "702.68"),
    ("Gravestorm", _F, "702.69"),
    ("Poisonous", _N, "702.70"),
    ("Transfigure", _C, "702.71"),
    ("Champion", _Q, "702.72"),
    ("Changeling", _F, "702.73"),
    ("Evoke", _C, "702.74"),
    ("Hideaway", _N, "702.75"),
    ("Prowl", _C, "702.76"),
    ("Reinforce", _NC, "702.77"),
    ("Conspire", _F, "702.78"),
    ("Persist", _F, "702.79"),
    ("Wither", _F, "702.80"),
    ("Retrace", _F, "702.81"),
    ("Devour", _N, "702.82"),
    ("Exalted", _F, "702.83"),
    ("Unearth", _C, "702.84"),
    ("Cascade", _F, "702.85"),
    ("Annihilator", _N, "702.86"),
    ("Level Up", _C, "702.87"),
    ("Rebound", _F, "702.88"),
    ("Umbra Armor", _F, "702.89"),
    ("Infect", _F, "702.90"),
    ("Battle Cry", _F, "702.91"),
    ("Living Weapon", _F, "702.92"),
    ("Undying", _F, "702.93"),
    ("Miracle", _C, "702.94"),
    ("Soulbond", _F, "702.95"),
    ("Overload", _C, "702.96"),
    ("Scavenge", _C, "702.97"),
    ("Unleash", _F, "702.98"),
    ("Cipher", _F, "702.99"),
    ("Evolve", _F, "702.100"),
    ("Extort", _F, "702.101"),
    ("Fuse", _F, "702.102"),
    ("Bestow", _C, "702.103"),
    ("Tribute", _N, "702.104"),
    ("Dethrone", _F, "702.105"),
    ("Hidden Agenda", _F, "702.106"),
    ("Outlast", _C, "702.107"),
    ("Prowess", _F, "702.108"),
    ("Dash", _C, "702.109"),
    ("Exploit", _F, "702.110"),
    ("Menace", _F, "702.111"),
    ("Renown", _N, "702.112"),
    ("Awaken", _NC, "702.113"),
    ("Devoid", _F, "702.114"),
    ("Ingest", _F, "702.115"),
    ("Myriad", _F, "702.116"),
    ("Surge", _C, "702.117"),
    ("Skulk", _F, "702.118"),
    ("Emerge", _C, "702.119"),
    ("Escalate", _C, "702.120"),
    ("Melee", _F, "702.121"),
    ("Crew", _N, "702.122"),
    ("Fabricate", _N, "702.123"),
    ("Partner", _F, "702.124"),
    # "Choose a Background" (Commander Legends: Battle for Baldur's Gate) —
    # the same RULE 702.124 keyword-ability family as Partner, and just as
    # inert in-game: it only ever matters at deckbuilding time (pairing a
    # commander with a Background enchantment, RULE 903.7g), which is
    # `services/commander_legality.py`'s job, not the game engine's — see
    # BACKLOG.md's DB-3 ("No Background / 'Friends forever' pairing").
    # Recognizing it here just lets a
    # card whose only ability is this reach `MODELED` instead of parking on
    # an otherwise-fully-modeled card forever, exactly like bare `Partner`.
    ("Choose a Background", _F, "702.124"),
    # PAR-69: "Doctor's companion" (Doctor Who, RULE 702.124m) — the third
    # partner-ability variant alongside Partner/Choose a Background above,
    # and just as inert in-game (RULE 702.124a: it "modifies the rules for
    # deck construction … and functions before the game begins"). Pairing a
    # Doctor's-companion card with a legendary Time Lord Doctor creature is
    # `services/commander_legality.py`'s job (BACKLOG.md's DB-3), not the
    # engine's — recognizing it here just lets a card whose only ability is
    # this reach `MODELED` instead of parking forever, same as its siblings.
    ("Doctor's Companion", _F, "702.124"),
    ("Undaunted", _F, "702.125"),
    ("Improvise", _F, "702.126"),
    ("Aftermath", _F, "702.127"),
    ("Embalm", _C, "702.128"),
    ("Eternalize", _C, "702.129"),
    ("Afflict", _N, "702.130"),
    ("Ascend", _F, "702.131"),
    ("Assist", _F, "702.132"),
    ("Jump-Start", _F, "702.133"),
    ("Mentor", _F, "702.134"),
    ("Afterlife", _N, "702.135"),
    ("Riot", _F, "702.136"),
    ("Spectacle", _C, "702.137"),
    ("Escape", _C, "702.138"),
    ("Companion", _F, "702.139"),
    ("Mutate", _C, "702.140"),
    ("Encore", _C, "702.141"),
    ("Boast", _C, "702.142"),
    ("Foretell", _C, "702.143"),
    ("Demonstrate", _F, "702.144"),
    ("Daybound", _F, "702.145"),
    ("Nightbound", _F, "702.145"),
    ("Disturb", _C, "702.146"),
    ("Decayed", _F, "702.147"),
    ("Cleave", _C, "702.148"),
    ("Training", _F, "702.149"),
    ("Compleated", _F, "702.150"),
    ("Reconfigure", _C, "702.151"),
    ("Blitz", _C, "702.152"),
    ("Casualty", _N, "702.153"),
    ("Enlist", _F, "702.154"),
    ("Read Ahead", _F, "702.155"),
    ("Ravenous", _F, "702.156"),
    ("Squad", _C, "702.157"),
    ("Space Sculptor", _F, "702.158"),
    ("Visit", _F, "702.159"),
    ("Prototype", _C, "702.160"),
    ("Living Metal", _F, "702.161"),
    ("More Than Meets the Eye", _C, "702.162"),
    ("For Mirrodin!", _F, "702.163"),
    ("Toxic", _N, "702.164"),
    ("Backup", _N, "702.165"),
    ("Bargain", _F, "702.166"),
    ("Craft", _C, "702.167"),
    ("Disguise", _C, "702.168"),
    ("Solved", _F, "702.169"),
    ("Plot", _C, "702.170"),
    ("Saddle", _N, "702.171"),
    ("Spree", _F, "702.172"),
    ("Freerunning", _C, "702.173"),
    ("Gift", _Q, "702.174"),
    ("Offspring", _C, "702.175"),
    ("Impending", _NC, "702.176"),
    ("Exhaust", _F, "702.177"),
    ("Max Speed", _F, "702.178"),
    ("Start Your Engines!", _F, "702.179"),
    ("Harmonize", _C, "702.180"),
    ("Mobilize", _N, "702.181"),
    ("Job Select", _F, "702.182"),
    ("Tiered", _F, "702.183"),
    ("Station", _F, "702.184"),
    ("Warp", _C, "702.185"),
    ("Infinity", _F, "702.186"),  # the ∞ keyword
    ("Mayhem", _C, "702.187"),
    ("Web-slinging", _C, "702.188"),
    ("Firebending", _N, "702.189"),
    ("Sneak", _C, "702.190"),
    ("Increment", _F, "702.191"),
    ("Paradigm", _F, "702.192"),
    ("Power-up", _F, "702.193"),
    ("Teamwork", _N, "702.194"),
    # PAR-51: a plain flag static ability, the same "grants a designation
    # once a board-state threshold is crossed" shape Ascend (702.131) above
    # already has — see `game/rules/sba_mixin.py`'s `_sba_check_storied`.
    ("Storied", _F, "702.195"),
    ("Beam me up", _C, "702.196"),
]


def _build_catalogue() -> dict[str, KeywordDef]:
    catalogue: dict[str, KeywordDef] = {}
    for display, shape, rule in _TABLE:
        slug = _slug(display)
        regex = _SPECIAL_REGEX.get(slug) or _auto_regex(display, shape)
        catalogue[slug] = KeywordDef(slug, display, shape, rule, regex)
    return catalogue


#: slug → `KeywordDef` for the whole RULE 702 vocabulary.
KEYWORDS: dict[str, KeywordDef] = _build_catalogue()

#: Printed/Scryfall spellings that map onto a base keyword slug. Variants
#: (Multikicker/Kicker), reworded names (Totem armor/Umbra armor), and the
#: "<base> with/from <x>" forms all resolve to the base row.
_ALIASES: dict[str, str] = {
    "multikicker": "kicker",
    "typecycling": "cycling",
    "landcycling": "cycling",
    "megamorph": "morph",
    "totem_armor": "umbra_armor",
    "partner_with": "partner",
    "hexproof_from": "hexproof",
    "double_agenda": "hidden_agenda",
    "bands_with_other": "banding",
    "friends_forever": "partner",
}

#: The alias slugs themselves (public view of `_ALIASES`, for `vocabulary.keyword_slug_ok`).
ALIAS_SLUGS: frozenset[str] = frozenset(_ALIASES)

#: The alias slugs' own display spellings (lowercase, matching how they
#: appear in real oracle text — ``"multikicker"`` -> ``"multikicker"``,
#: ``"partner_with"`` -> ``"partner with"``), longest first. Consumed by
#: `segmenter.is_keyword_line` for the coverage gate's keyword-line
#: recognition, which needs every spelling a keyword can appear under, not
#: just the canonical `_TABLE` row names `KEYWORDS` is built from.
ALIAS_DISPLAYS: tuple[str, ...] = tuple(
    sorted((alias.replace("_", " ") for alias in _ALIASES), key=len, reverse=True)
)


#: BUG-75: RULE 702 keywords the catalogue recognises (so `parse_keywords` still attaches the flag/parameter) but for which the
#: engine has **no behaviour at all** when printed: nothing in the binder's keyword builders, the casting/combat/turn paths or
#: the layer system reads the slug. A bare keyword line naming one is therefore not claimed (the card stays UNMODELED) and the
#: keyword is not grantable: claiming it would count a card as playable while its keyword silently does nothing. Each entry
#: was checked by grep across `game/`, `services/` and `models/` and, where a bind-time effect was conceivable, by diffing the
#: bound object with and without the keyword spec (`tests/test_bug75_keyword_behaviour.py` keeps the evidence executable).
#: To wire a keyword, add its consumer and delete the slug here in the same change; the guard test fails if a slug here
#: gains a binder builder, so the set cannot go stale. Permanent non-goals (`models/cards/support_policy.py`) are not listed:
#: they already return Unsupported before the gate. Pre-game-only keywords whose reader exists elsewhere stay claimed:
#: Partner / Choose a Background / Doctor's companion (deck legality, `services/commander_legality.py`; RULE 702.124).
KEYWORDS_WITHOUT_BEHAVIOUR: frozenset[str] = frozenset({
    # Triggered / static / replacement text that nothing builds from the keyword.
    "for_mirrodin",
    # Alternative / additional costs and cast permissions the casting pipeline never offers.
    "cleave",
    # Designations / pre-game actions with no engine state.
    "companion", "compleated", "space_sculptor", "infinity",
})

#: The flag-shaped subset of `KEYWORDS_WITHOUT_BEHAVIOUR`: granting one ("creatures you control gain extort", a token "with
#: decayed") would add the slug and nothing else, exactly the `UNGRANTABLE_FLAG_KEYWORDS` case.
_INERT_FLAG_KEYWORDS: frozenset[str] = frozenset(
    slug for slug in KEYWORDS_WITHOUT_BEHAVIOUR if slug in KEYWORDS and KEYWORDS[slug].shape is KeywordShape.FLAG
)


#: FLAG keywords whose rules the engine builds only for a *printed* keyword, so a grant would add the slug and nothing
#: else (ENG-66: a keyword is granted only when its trigger / static / cost really runs on the receiving object).
#: Flag triggers that run per object (`game.continuous.GRANTED_TRIGGERED_FLAG_KEYWORDS`: exalted, battle cry, prowess,
#: mentor, flanking, evolve, training, exploit) are grantable. The rest are refused: living weapon (RULE 702.92a, the
#: Germ is created by a bind-time trigger on the Equipment), soulbond (702.95, pairing state bound at load), job select
#: (702.182, a printed-only ETB that creates and attaches a Hero), haunt (702.55, the printed card's own exile-haunting
#: state), ravenous (702.156, an enters-with-X-counters replacement bound at load), living metal (702.161, a static
#: type change bound at load) and read ahead (702.155, read at the Saga's cast) unleash (702.98a, an as-enters counter choice), sunburst (702.44a, counters as it enters from the stack) and gravestorm (702.69a, read from the cast event only for the printed keyword). The flag keywords of `KEYWORDS_WITHOUT_BEHAVIOUR` are refused too.
UNGRANTABLE_FLAG_KEYWORDS: frozenset[str] = frozenset(
    {"living_weapon", "soulbond", "job_select", "haunt", "ravenous", "living_metal", "read_ahead", "unleash",
     "sunburst", "gravestorm", "rebound", "umbra_armor", "epic", "aftermath", "conspire", "cipher", "assist"}
    | _INERT_FLAG_KEYWORDS
)


def keyword_slug(name: str) -> str:
    """A Scryfall/display keyword name → its canonical catalogue slug.

    Applies `_slug` then resolves aliases, so ``"Multikicker"`` and
    ``"Totem armor"`` land on ``"kicker"`` / ``"umbra_armor"``.
    """
    slug = _slug(name)
    return _ALIASES.get(slug, slug)


# RULE 702.14a: what may precede "walk" in a landwalk keyword is a land subtype (RULE 205.3i) or "[quality] land" ("Legendary
# landwalk", "Nonbasic landwalk", "Artifact landwalk"). Anything else ending in "walk" is not landwalk: Bane's Invoker's ability
# word "Wind Walk" read as a landwalk with the quality "wind_" (BUG-105).


def _landwalk_prefix_ok(prefix: str) -> bool:
    """Whether ``<prefix>walk`` is a landwalk variant (``prefix`` is the slug before "walk", e.g. "island", "legendary_land")."""
    from ....models.cards.subtype_types import LAND_SUBTYPES  # function-scoped: the parser keeps no module-load model imports

    if prefix.endswith("_land"):
        return True  # "[quality] landwalk": legendary, nonbasic, snow, artifact ... (RULE 702.14a)
    return prefix in LAND_SUBTYPES or prefix.replace("_", "-") in LAND_SUBTYPES


def _resolve(slug: str) -> Optional[KeywordDef]:
    """Look a slug up in the catalogue, honouring the ``<type>walk`` and
    ``<type>cycling`` families.

    Scryfall names landwalk by its specific variant (``"Islandwalk"``), so a
    slug ending in ``walk`` that isn't a catalogue row resolves to the generic
    ``landwalk`` row (the land-type prefix becomes its ``quality``). Cycling's
    type-restricted variants are named the same way (``"Plainscycling"``,
    ``"Basic landcycling"``, ``"Wizardcycling"``, ``"Slivercycling"``, …) —
    Scryfall mints one keyword name per land/creature type rather than a
    single generic entry, so any such suffix resolves onto the base
    ``Cycling`` row the same way, rather than hand-listing every type.
    """
    kdef = KEYWORDS.get(slug)
    if kdef is not None:
        return kdef
    if slug.endswith("walk") and len(slug) > 4 and _landwalk_prefix_ok(slug[:-4]):
        return KEYWORDS["landwalk"]
    if slug.endswith("cycling") and slug != "cycling":
        return KEYWORDS["cycling"]
    # Scryfall names Affinity by its full quality phrase in the `keywords`
    # array ("Affinity for artifacts", "Affinity for Islands", …) rather
    # than a bare "Affinity" — resolve any such slug onto the generic
    # `affinity` row, whose `_SPECIAL_REGEX` then recovers the quality from
    # oracle text (PAR-23). Same "one Scryfall name per variant → one
    # catalogue row" shape as the walk/cycling families above.
    if slug.startswith("affinity_for_"):
        return KEYWORDS["affinity"]
    return None


def resolve_keyword(slug: str) -> Optional[KeywordDef]:
    """Public wrapper over `_resolve` for callers outside this module that
    need the generalized ``<type>walk``/``<type>cycling`` family lookup, not
    just an exact catalogue row — `keyword_slug` only normalizes spelling
    (aliases), not that family generalization. Used by
    `catalogue.static_handlers._flag_keywords` to recognise a granted
    landwalk variant ("all creatures have forestwalk") — the grant only ever
    needs the raw variant slug (RULE 702.14's land type lives in the slug
    itself), not a separately-carried quality param."""
    return _resolve(slug)


def _clause_for(text: str, display: str) -> str:
    """The oracle line the keyword appears on, for the spec's provenance.

    BUG-93: the keyword is a whole word. "equip" must not match "Equipped creature gets ..." (nor "overload" the
    word "overloaded"), or a keyword refusal lands on, and unclaims, an unrelated line."""
    pattern = re.compile(r"\b" + re.escape(display) + r"(?![A-Za-z])", re.I)
    for line in text.splitlines():
        if pattern.search(line):
            return line.strip()
    return display


def _equip_plain_line(text: str) -> str:
    """The plain "Equip {N}" line (not a qualified sibling such as "Equip Knight {1}"), for the keyword spec's provenance."""
    match = EQUIP_PLAIN_LINE_RE.search(text)
    return text[match.start():].split("\n", 1)[0].strip() if match else _clause_for(text, "Equip")


#: Reminder text inside a keyword line ("Cascade, cascade (When you cast …)").
_REMINDER_RE = re.compile(r"\([^)]*\)")


def devour_sacrifice_what(quality: str) -> Optional[str]:
    """RULE 702.82a: the sacrifice type word (`RulesEngine._sacrifice_candidates`) for a Devour quality, or ``None`` when
    the word is not a card type the engine can sacrifice or a subtype of the closed vocabulary (the line then stays
    unclaimed). "Devour land 3" sacrifices lands, "Devour food 3" Foods (a subtype), plain "Devour 2" creatures."""
    word = quality.strip().lower()
    if word in DEVOUR_SACRIFICE_TYPES:
        return word
    return f"subtype:{word}" if any(word == subtype.lower() for subtype in SUBTYPES) else None


#: The card types a Devour quality may name: the permanent types `_matches_permanent_type` can sacrifice.
DEVOUR_SACRIFICE_TYPES: frozenset[str] = frozenset({"artifact", "creature", "enchantment", "land", "planeswalker", "battle"})


#: A keyword-line part opens on a RULE 702 keyword word (any display, alias spelling or ``<type>walk``).
_OPENS_ON_KEYWORD_RE = re.compile(
    r"^(?:" + "|".join(re.escape(d.lower()) for d in sorted([k.display for k in KEYWORDS.values()] + list(ALIAS_DISPLAYS),
                                                           key=len, reverse=True)) + r"|[a-z-]*walk)(?![a-z0-9])"
)


def keyword_line_prints(text: str, display: str) -> bool:
    """Whether a keyword line of ``text`` names the keyword ``display`` as one of its comma/semicolon-separated parts.

    Every part of the line must open on a keyword word, so a grant ("creatures you control have flying, trample over
    planeswalkers") is not a printed keyword."""
    for line in text.splitlines():
        parts = [part.strip(" .") for part in re.split(r"[,;]", _REMINDER_RE.sub("", line).strip().casefold())]
        if display.casefold() in parts and all(_OPENS_ON_KEYWORD_RE.match(part) for part in parts):
            return True
    return False


def _printed_instances(text: str, display: str) -> int:
    """How many times a flag keyword is printed on its own keyword line.

    RULE 702.85c / 702.108b / 702.116b: "Cascade, cascade" (Maelstrom Wanderer) is two instances,
    each triggering separately. Scryfall's ``keywords`` array is de-duplicated, so only the
    printed line can say so; a line only counts when every comma-separated token is this keyword.
    """
    best = 1
    for line in text.splitlines():
        tokens = [t.strip().casefold() for t in _REMINDER_RE.sub("", line).split(",")]
        if len(tokens) > 1 and all(t == display.casefold() for t in tokens):
            best = max(best, len(tokens))
    return best


PROTOTYPE_RE = re.compile(
    rf"^prototype\s+(?P<cost>{_COST_RUN})\s*[—–-]\s*(?P<power>\d+)/(?P<toughness>\d+)"
    r"\s*(?=\(|$)", re.I | re.M,
)


RECOVER_LIFE_COST = "pay half your life, rounded up"
RECOVER_LIFE_RE = re.compile(r"^recover\s*[—–-]\s*" + RECOVER_LIFE_COST + r"\.?(?=\s*(?:\(|$))", re.I | re.M)


def _extract_param(kdef: KeywordDef, text: str, forced_quality: Optional[str]) -> dict:
    """Build the keyword's ``{name, param?}`` dict, extracting from oracle text.

    Fail-safe: if a parametric keyword's regex finds nothing, the parameter
    is simply omitted rather than guessed — a bare, still-valid keyword spec
    (docs/09 "fail-closed"). Ward (RULE 702.21) and Escape (RULE 702.138)
    are the two exceptions: their cost is genuinely modeled downstream
    (`game/costs.parse_activation_cost`), not merely carried, so each falls
    back to its own free-text regex instead of staying mana-only/bare.
    """
    param: dict = {"name": kdef.slug}
    if forced_quality:
        param["quality"] = forced_quality
        return param
    if kdef.slug == "suspend":
        variable = re.search(
            rf"suspend\s+X\s*[—–-]\s*(?P<cost>{_COST_RUN})(?P<nonzero>\.\s*X can(?:not|'t) be 0\.?)?",
            text, re.I,
        )
        if variable:
            return {"name": "suspend", "n": "X",
                    "cost": re.sub(r"\s+", "", variable.group("cost")),
                    "min_x": 1 if variable.group("nonzero") else 0}
    if kdef.is_parametric and kdef.regex is not None:
        match = kdef.regex.search(text)
        if match:
            groups = match.groupdict()
            if groups.get("n") is not None:
                param["n"] = int(groups["n"])
            if groups.get("cost"):
                param["cost"] = re.sub(r"\s+", "", groups["cost"])
            if groups.get("quality"):
                param["quality"] = groups["quality"].strip()
                if kdef.slug == "devour":
                    param["quality"] = param["quality"].lower()  # a vocabulary word ("Food" -> "food")
            if groups.get("controller"):
                # "Enchant creature **you control**" vs "… **you don't
                # control**"/"… **an opponent controls**" (RULE 303.4c) —
                # normalized onto the same "you"/"not_you" vocabulary
                # `effect_binder`'s trigger-condition ``controller`` field
                # already uses, so `targeting.py`'s enchant dispatch reads
                # one shared convention rather than raw clause text.
                clause = groups["controller"].strip().lower()
                param["controller"] = "you" if clause == "you control" else "not_you"
    if kdef.slug == "recover" and RECOVER_LIFE_RE.search(text):
        param["cost"] = RECOVER_LIFE_COST
    if kdef.slug == "escalate":
        # RULE 702.120: preserve the executable nonmana discard cost;
        # the ordinary COST extractor only sees mana symbols.
        fallback = re.search(r"(?:^|\n)escalate\s*[—–-]\s*(?P<cost>discard (?:a|\d+) cards?)\.?(?=\s*(?:\(|\n|$))", text, re.I)
        if fallback:
            param["cost"] = fallback.group("cost").lower()
    if kdef.slug == "bloodthirst" and "n" not in param and re.search(r"\bbloodthirst x\b", text, re.I):
        param["n"] = "X"  # RULE 702.54b: the total damage the opponents have been dealt this turn
    if kdef.slug == "echo" and "cost" not in param:
        # RULE 702.30a: the echo cost may be a non-mana cost ("Echo—Discard a card.", "Echo—Sacrifice two lands.").
        fallback = _ECHO_TEXT_COST_RE.search(text)
        if fallback and echo_dash_payable(fallback.group("cost")):
            param["cost"] = fallback.group("cost").strip()
    if kdef.slug == "ward" and (mangled := ward_dash_cost(text)) is not None:
        # BUG-105: "Ward--{2}, Pay 2 life." / "Ward--Discard a card or pay {2}." (Captain Howler, Titania): the mana regex kept
        # only the "{2}"; the whole cost is stored when it is one cost the ward payer pays, else no cost (the line stays unclaimed).
        param.pop("cost", None)
        if ward_cost_payable(mangled):
            param["cost"] = mangled
    elif kdef.slug == "ward" and "cost" not in param:
        fallback = _WARD_TEXT_COST_RE.search(text)
        if fallback:
            param["cost"] = fallback.group("cost").strip()
    if kdef.slug == "splice" and (onto := _SPLICE_ONTO_RE.search(text)) is not None:
        # RULE 702.47a: the quality the host spell must have ("Arcane", "instant or sorcery"), read by `game/splice.options`.
        param["quality"] = onto.group("quality").lower().replace(" ", "_")
    if kdef.slug == "blitz":
        match = re.search(r"(?:^|\n)blitz\s*[—-]?\s*(?P<cost>[^.\n(]+)", text, re.I)
        if match:
            param["cost"] = match.group("cost").strip()
    if kdef.slug == "escape":
        # Always prefer the full clause over the mana-only match above (if
        # any) — Escape's exile-count component only lives in this capture.
        fallback = _ESCAPE_TEXT_COST_RE.search(text)
        if fallback:
            param["cost"] = fallback.group("cost").strip()
    if kdef.slug == "evoke":
        fallback = _EVOKE_EXILE_COLOR_RE.search(text)
        if fallback:
            param["exile_hand_card_color"] = _COLOR_LETTERS[fallback.group("color").lower()]
    return param


SQUAD_DASH_RE = re.compile(
    r"^squad\s*[—–-]\s*(?:(?P<mana>(?:\{[^}]+\})+),\s*discard a card"
    r"|(?P<exile>exile (?:four|4) cards from your graveyard))\.?\s*(?=\(|$)", re.I | re.M,
)


def parse_keywords(card: "Card") -> list[AbilitySpec]:
    """Every keyword ability on ``card`` as a validated ``keyword`` `AbilitySpec`.

    Anchored on Scryfall's machine-readable ``keywords`` array (docs/09: "use
    it to anchor the keyword pass" — a lookup, not parsing), the card's oracle
    text supplies each parametric keyword's parameter. Unknown keyword names
    are skipped (fail-closed: never a wrong guess). Order and de-duplication
    follow the ``keywords`` array.
    """
    names = list(getattr(card, "keywords", None) or [])
    text = getattr(card, "oracle_text", "") or ""
    if not any(keyword_slug(str(n)) == "enchant" for n in names) and re.search(
        r"^enchant\b", text, re.I | re.M
    ):
        # Scryfall's keyword array frequently omits "Enchant" even when the card
        # has other keywords (e.g. an Aura with Flash) — oracle text is the
        # ground truth for attachment, so always cross-check it independently.
        names.append("Enchant")
    # Daybound/Nightbound (RULE 702.145) live on opposite faces of a DFC, but
    # Scryfall's top-level ``keywords`` array isn't reliably face-scoped —
    # this card's own ``oracle_text`` (already correctly isolated per face by
    # `Card.back_face`) is the ground truth for *which* of the two applies to
    # whichever face is currently bound, so cross-check it the same way as
    # "Enchant" above rather than trusting the shared array either way.
    # Beam me up (RULE 702.196) is cross-checked the same way: a cache pulled before Scryfall listed the keyword has an empty
    # ``keywords`` array, and the printed line is the ground truth for the cost.
    # RULE 702.19c: Scryfall's array folds "Trample over planeswalkers" into "Trample" (Thrasta lists Haste and Trample), so the
    # variant is read off the printed keyword line, which is the ground truth.
    if keyword_line_prints(text, "trample over planeswalkers") and not any(
        keyword_slug(str(n)) == "trample_over_planeswalkers" for n in names
    ):
        names.append("Trample over planeswalkers")
        if not keyword_line_prints(text, "trample"):
            names = [n for n in names if keyword_slug(str(n)) != "trample"]  # only the variant is printed (Kevin)
    for kw_name in ("Daybound", "Nightbound", "Beam me up", "Overload", "Prototype"):
        slug = keyword_slug(kw_name)
        if not any(keyword_slug(str(n)) == slug for n in names) and re.search(
            rf"^{re.escape(kw_name)}\b", text, re.I | re.M
        ):
            names.append(kw_name)
    # Synthetic tokens can have the printed ability without a keywords entry.
    if _SPECIAL_REGEX["devour"].search(text) and not any(keyword_slug(str(n)) == "devour" for n in names):
        names.append("Devour")
    # A Leveler's ``LEVEL`` blocks (RULE 711.4c) print keywords that only
    # apply at that tier (e.g. Kargan Dragonlord's "Flying, haste" under
    # "LEVEL 7+"), but Scryfall's ``keywords`` array is position-blind — it
    # lists any keyword word found anywhere in the text, tier or not. Trusting
    # it unconditionally here would bind Flying/Haste as *always-on*
    # intrinsic keywords, which is wrong (RULE 613.6 — they should apply only
    # while `level` is in that tier's range). Cross-check against the base
    # text instead (the same "oracle text is ground truth" pattern as Enchant/
    # Daybound above); a tier-only keyword is dropped here and re-granted,
    # correctly level-gated, by the level-block parser (`gate.py`) instead.
    if getattr(card, "is_leveler", False):

        base_text = leveler_base_text(text)

        def _in_base_text(raw_name: Any) -> bool:
            kdef = _resolve(keyword_slug(str(raw_name)))
            if kdef is None:  # unknown keyword — let the main loop skip it
                return True
            return bool(re.search(rf"\b{re.escape(kdef.display)}\b", base_text, re.I))

        names = [n for n in names if _in_base_text(n)]
    specs: list[AbilitySpec] = []
    seen: set[str] = set()
    alternative_costs: list[str] = []

    for raw_name in names:
        slug = keyword_slug(str(raw_name))
        kdef = _resolve(slug)
        if kdef is None:  # unknown keyword — skip, never guess (fail-closed)
            continue
        if kdef.slug == "equip" and EQUIP_QUALIFIED_LINE_RE.search(text) and not EQUIP_PLAIN_LINE_RE.search(text):
            # RULE 702.6e (BUG-94): every printed Equip line is qualified (Excalibur), so there is no plain equip ability to
            # bind; each qualified line is its own restricted activated ability (`segmenter.line_rows_triggers`).
            continue
        # A landwalk variant ("Islandwalk") carries its land type in the slug.
        forced_quality = (
            slug[:-4]
            if kdef.slug == "landwalk" and slug.endswith("walk") and slug != "landwalk"
            else None
        )
        # De-dupe on the resolved identity + a landwalk's type, so "Islandwalk"
        # and "Forestwalk" both survive but a repeated "Flying" does not.
        typed_cycling = kdef.slug == "cycling" and slug != "cycling"
        # Scryfall tags the generic parent "Cycling" beside a typed variant that is the only one printed
        # ("Basic landcycling {1}"); a plain cycling needs its own standalone "Cycling {cost}" in the text.
        if slug == "cycling" and not re.search(r"(?<![A-Za-z])cycling\s*(?:\{|—|-)", text, re.I):
            continue
        dedupe_key = slug if typed_cycling else kdef.slug + (forced_quality or "")
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        param = _extract_param(kdef, text, forced_quality)
        if kdef.slug == "ward" and (ward_cost := ward_dash_cost(text)) is not None and not ward_cost_payable(ward_cost):
            continue  # BUG-105: a ward cost no payer pays in full (a choice between costs): no spec, the line stays unclaimed
        if kdef.slug in NON_MANA_COST_KEYWORDS and (dash_cost := keyword_dash_cost(kdef.slug, text)) is not None \
                and has_non_mana_part(dash_cost):
            # BUG-105 / RULE 601.2b, 118.8: the mana-symbol regex above read only the ``{...}`` part (or nothing), so the
            # whole printed cost is stored when the engine pays all of it, else no cost at all (the line stays unclaimed).
            param.pop("cost", None)
            if not keyword_cost_payable(kdef.slug, dash_cost):
                continue  # no spec at all: a cost-less keyword spec would still claim the line it prints
            param["cost"] = dash_cost
        if kdef.slug == "squad" and (dash := SQUAD_DASH_RE.search(text)) is not None:
            param.update(cost=dash["mana"] or "{0}")
            if dash["exile"]:
                param["exile"] = 4
            else:
                param["discard"] = 1
        if typed_cycling:
            display = str(raw_name).strip()
            cost = re.search(rf"\b{re.escape(display)}\s*((?:\{{[^}}]+\}})+)", text, re.I)
            param["quality"] = display.lower().removesuffix("cycling").strip()
            if cost:
                param["cost"] = cost[1]
            else:
                param.pop("cost", None)
        if kdef.shape is KeywordShape.FLAG and (instances := _printed_instances(text, kdef.display)) > 1:
            param["instances"] = instances
        if kdef.slug == "equip" and (dash := EQUIP_DASH_COST_RE.search(text)) is not None:
            # A non-mana equip cost is carried as text (the Ward idiom, `costs.parse_activation_cost` reads it) only when the cost
            # grammar fully represents it; otherwise no cost is recorded and the line stays unclaimed (never a free equip).

            param.pop("cost", None)
            alternatives = equip_dash_alternatives(dash.group("cost"), once=bool(dash.group("once")))
            if alternatives is not None:
                # RULE 702.6a / 601.2b: "Equip--Pay {3} or discard a card" is one equip ability the activator pays either way;
                # it is bound as two equip abilities with one cost each (the way the "or" between two activation costs is
                # read everywhere else), so the activator picks the payment by picking the ability.
                param["cost"] = alternatives[0]
                alternative_costs = alternatives[1:]
            elif scan_cost_text(dash.group("cost").strip()).leftover is None:
                param["cost"] = dash.group("cost").strip()
            if dash.group("once"):
                param["once_per_turn"] = True
        elif kdef.slug == "reconfigure" and (dash := RECONFIGURE_DASH_COST_RE.search(text)) is not None:
            # RULE 702.151a / 601.2b: "Reconfigure--Pay {2} or {E}{E}{E}" is the equip idiom above: one attach ability per cost,
            # the activator picking the payment by picking the ability (the energy one is paid by the activation payer).
            param.pop("cost", None)
            alternatives = equip_dash_alternatives(dash.group("cost"))
            if alternatives is not None:
                param["cost"] = alternatives[0]
                alternative_costs = alternatives[1:]
            elif scan_cost_text(dash.group("cost").strip()).leftover is None:
                param["cost"] = dash.group("cost").strip()
        elif kdef.slug == "cumulative_upkeep" and (dash := CUMULATIVE_UPKEEP_DASH_RE.search(text)) is not None:
            # RULE 702.24a: the dash cost rides the keyword as text (the Ward/equip idiom) when payable; the mana-only
            # regex above must not keep a stray "{R}" from "Add {R}".
            param.pop("cost", None)
            if cumulative_upkeep_dash_payable(dash.group("cost")):
                param["cost"] = dash.group("cost").strip()
        elif kdef.slug == "cumulative_upkeep" and re.search(r"cumulative upkeep\s+\{[^}]+\}\s+or\b", text, re.I):
            # RULE 702.24a: "{G} or {W}" is a per-counter choice; keeping only the first symbol would sacrifice a permanent the
            # player could pay for. Record the hybrid, or no cost at all (the line stays unclaimed) for any other alternative.
            param.pop("cost", None)
            if (alternatives := cumulative_upkeep_mana_alternatives(text)) is not None:
                param["cost"] = alternatives
        elif kdef.slug == "crew" and CREW_ONCE_EACH_TURN_RE.search(text):
            # RULE 602.5b: "Crew N. Activate only once each turn." (Luxurious Locomotive) -- the same per-turn activation cap.
            param["once_per_turn"] = True
        elif kdef.slug == "equip" and EQUIP_ONCE_EACH_TURN_RE.search(text):
            # RULE 602.5b: "Equip {N}. Activate only once each turn." (Leather Armor) -- a per-turn activation cap on the equip ability.
            param["once_per_turn"] = True
        if kdef.slug == "kicker" and (pair := KICKER_AND_OR_RE.search(text)) is not None:
            # RULE 702.33b: "Kicker A and/or B" is two kicker costs (each payable once, in any combination);
            # ``cost`` stays the first, ``costs`` carries both in printed order for per-cost announcement (ENG-62).
            param["cost"] = pair.group("first").strip()
            param["costs"] = [pair.group("first").strip(), pair.group("second").strip()]
        if _slug(str(raw_name)) == "multikicker":
            # RULE 702.34a: Multikicker is Kicker's repeatable variant — both
            # alias onto the same "kicker" slug/behaviour, but the "may pay
            # this cost any number of times" identity must survive the alias
            # collapse or a Multikicker card is indistinguishable from plain
            # Kicker post-parse.
            param["multi"] = True
        spec = AbilitySpec(
            ability_kind="keyword",
            keyword=param,
            raw_text=_equip_plain_line(text) if kdef.slug == "equip" else _clause_for(text, kdef.display),
            parser=ParserProvenance(version="1", source=f"rule:{kdef.rule}"),
        )
        try:
            specs.append(spec.validate())
        except SpecValidationError:
            if not spec.vocabulary_violations():
                raise
            # BUG-92: "protection from <a quality nothing judges>" is kept so the coverage gate can leave the line
            # unclaimed (`gate.spec_subtype_violations`) instead of crashing the parse.
            specs.append(spec)
        for extra_cost in alternative_costs:
            specs.append(AbilitySpec(
                ability_kind="keyword", keyword={**param, "cost": extra_cost}, raw_text=spec.raw_text,
                parser=ParserProvenance(version="1", source=f"rule:{kdef.rule}"),
            ).validate())
        alternative_costs = []

    return specs
