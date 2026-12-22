"""PAR-342 (milestone 10): the two shapes of a pump's "until end of turn" that the clause table reads only in its tail form.

1. "<A> gets +N/+N and <B> gets +M/+M until end of turn" read as two sentences.
2. "Until end of turn, <subject> gets/gains ..." (Junkyard Genius) -- the leading spelling of the same tail duration.
3. "target <X> gets +1/+0, becomes black, and gains shadow until end of turn" (Traitor's Clutch, Stegron the Dinosaur Man) -- one
   chosen creature and several coordinated predicates under one duration, read as the sentence per predicate.

RULE 608.2c: the instructions of one resolving effect are followed in order, and the closing duration of a joined pair
("... and creatures your opponents control get -1/-1 until end of turn", Zealous Persecution) belongs to both halves, so
the pair is the same two instructions as "A gets +N/+N until end of turn. B gets +M/+M until end of turn." That
two-sentence form is what the clause table, the multi-target stamping ("another target creature", RULE 115.3 -- Rookie
Mistake) and the group selectors already read; this rewrite only restores the elided first duration. Each half still has
to be claimed by the ordinary grammar, so a pair whose half is not a known subject stays unclaimed.
"""
from __future__ import annotations

import re
from typing import Optional

_DELTA = r"[+\-\u2212]\d+/[+\-\u2212]\d+"
_GAINS = r"(?: and gains? [a-z, ]+?)?"
_END_OF_TURN = "until end of turn"
PUMP_PAIR_RE = re.compile(
    rf"^(?P<a>[^.,]+?) (?P<va>gets?) (?P<pa>{_DELTA})(?P<ka>{_GAINS})(?: {_END_OF_TURN})?"
    rf" and (?P<b>[^.,]+?) (?P<vb>gets?) (?P<pb>{_DELTA})(?P<kb>{_GAINS}) {_END_OF_TURN}\.?$",
    re.IGNORECASE,
)


def split_pump_pair(body: str) -> Optional[str]:
    """``body`` as two "... until end of turn" sentences, or ``None`` when it is not a joined pump pair."""
    m = PUMP_PAIR_RE.fullmatch(body.strip())
    if m is None:
        return None
    # "Target creature you control gets +3/+3 and OTHER creatures you control get +1/+1" (Sigil Blessing): the second "other"
    # excludes the chosen creature (rulings), which a selector group cannot say; refused rather than pumping it twice.
    if re.match(r"(?:another )?target\b", m.group("a"), re.IGNORECASE) and re.match(
            r"(?:each )?other\b", m.group("b"), re.IGNORECASE):
        return None
    first = f"{m.group('a')} {m.group('va')} {m.group('pa')}{m.group('ka')} {_END_OF_TURN}."
    second = f"{m.group('b')} {m.group('vb')} {m.group('pb')}{m.group('kb')} {_END_OF_TURN}."
    return f"{first} {second}"


#: "Until end of turn, other creatures you control get +1/+0 and gain menace and haste." -- one pump sentence, no second
#: duration and no quoted ability (those keep their own rows).
LEADING_DURATION_RE = re.compile(
    rf"^{_END_OF_TURN}, (?P<body>[^.,\"]+? (?:gets?|gains?|has|have|becomes?) [^.\"]+?)\.$", re.IGNORECASE,
)


#: A second subject after "and" ("~ gets +1/+0 **and creatures you control** gain trample"): the clause table would cut the
#: sentence there and hand the moved duration to the last half only, so such a body is left unclaimed (Wargling).
_SECOND_SUBJECT_RE = re.compile(
    r" and (?:~|target\b|another\b|other\b|each\b|all\b|this\b|it\b|[a-z]+ creatures\b|creatures\b|[a-z]+s you control\b)"
)


def move_leading_duration(body: str) -> Optional[str]:
    """RULE 611.2: a duration opening the sentence applies to its whole effect, the same as one closing it; ``body`` with
    "until end of turn" moved to the end, or ``None`` when it does not open with it (or already carries another clock).
    The sentence must close with its period: a half that the connector split cut out of a longer sentence ("until end of
    turn, ~ gets +1/+0" before "and creatures ... gain trample") has none, and its duration belongs to the whole."""
    m = LEADING_DURATION_RE.fullmatch(body.strip())
    if m is None or " until " in m.group("body") or " for as long as " in m.group("body"):
        return None
    if _SECOND_SUBJECT_RE.search(m.group("body")):
        return None
    return f"{m.group('body')} {_END_OF_TURN}."


#: The verbs that open a predicate of a coordinated target sentence ("gets +1/+0", "becomes black", "gains shadow", "has base ...").
_PREDICATE_VERBS = r"(?:gets|gains|has|becomes|loses)"
_PREDICATE_BREAK_RE = re.compile(rf",? and (?={_PREDICATE_VERBS} )|, (?={_PREDICATE_VERBS} )")
_TARGET_PREDICATES_RE = re.compile(
    rf"^(?P<subject>(?:another )?target [a-z' ]+?|~|that creature) (?P<predicates>{_PREDICATE_VERBS} .+?) {_END_OF_TURN}\.?$",
    re.IGNORECASE,
)


def split_target_predicates(body: str) -> Optional[str]:
    """RULE 608.2c: a chosen creature's coordinated predicates under one closing duration are the same instructions, in order, as
    one sentence per predicate -- the first names the target, each later one is "it" (the creature the first chose), each ending
    "until end of turn". ``None`` unless there are at least two predicates and the sentence names no second subject or quote."""
    m = _TARGET_PREDICATES_RE.fullmatch(body.strip())
    if m is None or '"' in body:
        return None
    parts = [part for part in _PREDICATE_BREAK_RE.split(m.group("predicates")) if part.strip()]
    if len(parts) < 2 or any(" until " in part or not re.match(rf"{_PREDICATE_VERBS} ", part) for part in parts):
        return None
    # "gets <P/T>" and "gains <keywords>" are one pump instruction ("gets +1/+0 and gains shadow"); every other predicate
    # ("becomes black", "has base toughness 1") is its own sentence about "it", the creature the first one chose.
    pump_parts = [part for part in parts if part.startswith(("gets ", "gains "))]
    other_parts = [part for part in parts if part not in pump_parts]
    kinds = [part.split()[0] for part in pump_parts]
    if len(set(kinds)) != len(kinds):
        return None
    lead = " and ".join(sorted(pump_parts, key=lambda part: part.startswith("gains ")))
    if not pump_parts:
        lead, other_parts = other_parts[0], other_parts[1:]
    # The source names itself again ("~"); a chosen or referenced creature is "it" (the creature the first sentence named).
    pronoun = "~" if m.group("subject") == "~" else "it"
    sentences = [f"{m.group('subject')} {lead} {_END_OF_TURN}."]
    sentences += [f"{pronoun} {part} {_END_OF_TURN}." for part in other_parts]
    return " ".join(sentences)


_TARGET_OTHER_THAN_SOURCE_RE = re.compile(r"^target (?P<kind>[a-z' ]+?) other than ~ (?P<rest>(?:gets|gains|has|becomes) .+)$", re.IGNORECASE)


def target_other_than_source(body: str) -> Optional[str]:
    """RULE 109.2a: "target <X> other than ~ gets ..." (Elegant Entourage, Weed-Pruner Poplar) is "another target <X> gets ...": the
    source is the one object the choice leaves out (`excludes_source`, stamped on the rewritten clause). Only a sentence that opens
    with the target and has one subject is rewritten, so a longer sentence naming the source later keeps its own rows."""
    m = _TARGET_OTHER_THAN_SOURCE_RE.fullmatch(body.strip())
    if m is None or '"' in body or " target " in m.group("rest"):
        return None
    return f"another target {m.group('kind')} {m.group('rest')}"


_FOR_EACH_BEFORE_DURATION_RE = re.compile(r"^(?P<head>.+?) (?P<tail>for each [^.,]+?) until end of turn\.$", re.IGNORECASE)


def for_each_before_duration(body: str) -> Optional[str]:
    """RULE 611.2: "<group> gain K and get +1/+1 for each <phrase> until end of turn" (Tromp the Domains) -- the duration closes the
    whole sentence, so it is the same instruction as the spelling with the duration before the count ("... until end of turn for
    each <phrase>"), which the amount grammar already reads (Fists of Flame)."""
    m = _FOR_EACH_BEFORE_DURATION_RE.fullmatch(body.strip())
    if m is None or '"' in body or " until " in m.group("head"):
        return None
    return f"{m.group('head')} until end of turn {m.group('tail')}."


_LEADING_COUNTER_TALLY_RE = re.compile(
    rf"^for each (?P<unit>counter) removed, (?P<head>(?:~|it) gets? {_DELTA}) {_END_OF_TURN}\.?$", re.IGNORECASE,
)


def leading_counter_tally(body: str) -> Optional[str]:
    """RULE 118.8 / 608.2c: "{1}, remove X ki counters from ~: For each counter removed, ~ gets +2/+0 until end of turn" (Blademane
    Baku) -- the leading "for each" is the closing "for each counter removed this way" of the same pump, which reads the cost's tally."""
    m = _LEADING_COUNTER_TALLY_RE.fullmatch(body.strip())
    if m is None:
        return None
    return f"{m.group('head')} {_END_OF_TURN} for each {m.group('unit')} removed this way."


def duration_rewrites(body: str) -> list[str]:
    """Every alternative spelling of ``body`` this module offers, in the order the table should try them: the pair split, the
    moved leading duration, the per-predicate split, and the per-predicate split of the moved leading duration."""
    moved = move_leading_duration(body)
    candidates = [split_pump_pair(body), leading_counter_tally(body), moved, target_other_than_source(body), for_each_before_duration(body), split_target_predicates(body),
                  split_target_predicates(moved) if moved is not None else None]
    return [text for text in candidates if text is not None]
