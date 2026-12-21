"""Characteristic phrases → `combat.matches_object_filter` dicts (PAR-119/120).

One composable grammar for "what kind of object" — the adjectives, card types,
subtypes, colours and `with <qualifier>` tails that every trigger head, target
phrase and count phrase re-spelled on its own::

    phrase  := head [" with " qualifier]
    head    := WORD+                       "legendary creature", "goblin warrior"
             | WORD (("," | " or ") WORD)+ "instant or sorcery", "goblin or wizard"
    qualifier := "mana value N or greater|less"
               | "power|toughness N or greater|less"
               | "a [<kind>] counter on it"
               | "<keyword>"

A phrase either parses completely into a filter dict or returns ``None``
(fail-closed) — an unknown word is never guessed at (`static_handlers.
object_filter`'s subtype fallback turns "multicolored" into a *subtype*, which
is why this grammar carries its own closed vocabulary instead). Adding a word to
a table below is the whole cost of a new adjective; a card recombining known
words needs no code at all. Subtypes come from `subtype_vocabulary` (generated
from the card cache). Pure — no `game/` imports (parser security boundary).
"""

from __future__ import annotations

import re
from typing import Any, Optional

from .subtype_vocabulary import SUBTYPES
from ..subtype_forms import COLLECTIVE_TERMS, singular_subtype
from .name_atoms import name_reference
from .trigger_context import CONTROLLER_TAILS

#: Main card types a phrase may name (RULE 300.1).
CARD_TYPES: frozenset[str] = frozenset(
    {"creature", "artifact", "enchantment", "instant", "sorcery", "planeswalker", "land", "battle"}
)

#: "permanent" names no restriction of its own (RULE 110.1): every object on the
#: battlefield is one. Accepted as a noun so "a permanent you control" parses.
#: "source" (RULE 609.7) is likewise any object — a permanent, or a spell that is
#: dealing damage — so "a source you control" restricts only by controller.
NOUN_ONLY_WORDS: frozenset[str] = frozenset({"permanent", "source"})

#: The card types a permanent can have — what "a permanent **card**" means for a
#: card that is not on the battlefield (a discarded one), RULE 110.1.
PERMANENT_CARD_TYPES: tuple[str, ...] = (
    "creature", "artifact", "enchantment", "land", "planeswalker", "battle",
)

#: Colour word → `matches_object_filter`'s colour letter (RULE 105.1).
COLOR_LETTERS: dict[str, str] = {
    "white": "W", "blue": "U", "black": "B", "red": "R", "green": "G",
}

#: Boolean adjectives → the filter key they set. Each key exists on
#: `combat.matches_object_filter` (the new ones were added with this module).
FLAG_WORDS: dict[str, dict[str, Any]] = {
    "multicolored": {"multicolored": True},
    # PAR-319 (Defiler of Souls): RULE 105.2b a monocolored object is exactly one colour (colorless is not).
    "monocolored": {"color_count": 1},
    "colorless": {"colorless": True},
    "legendary": {"legendary": True},
    "nonlegendary": {"nonlegendary": True},
    "kicked": {"kicked": True},
    "token": {"token": True},
    "nontoken": {"nontoken": True},
    "tapped": {"tapped": True},
    "untapped": {"tapped": False},
    "basic": {"basic": True},
    "nonbasic": {"nonbasic": True},
    "snow": {"snow": True},
    # RULE 205.4g: snow is a supertype, so "nonsnow" negates it (`without_snow`); never a subtype named "snow".
    "nonsnow": {"without_snow": True},
    "attacking": {"attacking": True},
    "blocking": {"blocking": True},
    # RULE 506.4 / 509.1h (PAR-296, Warpath): an attacking creature a blocker has been declared for (`blocked` filter).
    "blocked": {"blocked": True},
    # RULE 701.15b / 708.2: a designation and a status (PAR-119).
    "goaded": {"goaded": True},
    # PAR-207: attachment-derived adjectives -- RULE 700.9 "modified" (a counter, an Equipment or an Aura its
    # controller controls) and RULE 301.5 / 303.4 "equipped" / "enchanted" (an Equipment / Aura is attached).
    # `combat.matches_object_filter` reads all three keys off the live board.
    "modified": {"modified": True},
    "equipped": {"equipped": True},
    "enchanted": {"enchanted": True},
    "suspected": {"is_suspected": True},
    # RULE 701.27h: a double-faced permanent on the battlefield with its back face up (Oculus Whelp's "transformed permanent");
    # `combat.matches_object_filter` reads the live `GameObject.transformed` flag.
    "transformed": {"transformed": True},
    "face-down": {"face_down": True},
    # RULE 903.3: a commander is a designation, not a type or subtype.
    "commander": {"is_commander": True},
    # RULE 903.3: "noncommander" is the negated designation, not a subtype called "Commander".
    "noncommander": {"is_commander": False},
    # RULE 205.3m's collective terms: one word standing for several creature types
    # ("outlaw" = Assassin, Mercenary, Pirate, Rogue or Warlock), and RULE 700.6's
    # "historic" (an artifact, a legendary permanent or a Saga).
    "outlaw": {"subtype_any": list(COLLECTIVE_TERMS["outlaw"])},
    "historic": {"any_of": [{"card_type": "artifact"}, {"legendary": True}, {"subtype": "saga"}]},
}

#: Keywords a "with <keyword>" tail may name, → the printed keyword string
#: `combat.has` compares against. Deliberately the ones cards actually print in
#: trigger text; extend when a real card needs one.
KEYWORD_WORDS: dict[str, str] = {
    "flying": "flying", "haste": "haste", "reach": "reach", "menace": "menace",
    "defender": "defender", "shadow": "shadow", "first strike": "first strike",
    "cascade": "cascade", "flash": "flash", "convoke": "convoke", "delve": "delve",
    "deathtouch": "deathtouch", "lifelink": "lifelink", "trample": "trample",
    "vigilance": "vigilance", "double strike": "double strike", "infect": "infect",
    "persist": "persist", "undying": "undying", "changeling": "changeling",
    "flashback": "flashback", "disturb": "disturb",
    "fading": "fading", "level up": "level up",
    # RULE 702.164: Toxic N is a keyword ability; `combat.has` reads its parametric value, so the bare word matches any N.
    "toxic": "toxic",
    # PAR-282: the evasion/combat keywords the static blocker filters used to keep in a private table.
    "flanking": "flanking", "horsemanship": "horsemanship", "indestructible": "indestructible", "hexproof": "hexproof",
}

_ALTERNATION = re.compile(r"\s*,\s*(?:(?:and/)?or\s+|and\s+)?|\s+(?:(?:and/)?or|and)\s+")
#: What makes a word list an OR rather than stacked adjectives: an explicit
#: "or"/"and/or" connective, or — for a *plural* count noun only — "and"
#: ("instant and sorcery cards", "Soldiers and Warriors you control" name every
#: card that is either). A comma list with no connective at all ("noncreature,
#: nonland card") is stacked adjectives, i.e. AND.
_OR_CONNECTIVE = re.compile(r"\s(?:and/)?or\s")
#: "<phrase> or a/an <phrase>": the article repeats, so each side is a whole noun
#: phrase with its own tails, not one head's word list.
_ARTICLE_UNION = re.compile(r"(?P<a>.+?)\s+or\s+an?\s+(?P<b>.+)")
_PLURAL_AND_CONNECTIVE = re.compile(r"\sand\s")
_WITH_MANA_VALUE = re.compile(r"^mana value (?P<n>\d+) or (?P<dir>greater|less)$")
#: RULE 202.3: "creature with mana value 1" -- the exact value (`exact_mana_value`), the unbounded sibling of the line above.
_WITH_EXACT_MANA_VALUE = re.compile(r"^mana value (?P<n>\d+)$")
#: RULE 608.2h (MEC-145): "creature with the same mana value as the sacrificed creature" -- refused at the gate unless the
#: ability's own cost sacrifices (`gate._sacrificed_mv_filter_ok`).
_WITH_SACRIFICED_MANA_VALUE = re.compile(r"^the same mana value as the sacrificed (?:creature|permanent|artifact)$")
#: RULE 205.2: "a spell with 2 or more card types" -- how many of the main card types the object has.
_WITH_CARD_TYPE_COUNT = re.compile(r"^(?P<n>\d+) or more card types$")
#: RULE 201.2: "a creature you control named ~" -- only the source's own name is a supported operand.
_NAMED_TAIL = re.compile(r"^named (?P<name>~)(?=\s|$)")
_WITH_STAT = re.compile(r"^(?P<stat>power|toughness) (?P<n>\d+) or (?P<dir>greater|less)$")
_WITH_COUNTER = re.compile(
    r"^(?:an? )?(?:(?P<kind>\+1/\+1|-1/-1|first strike|double strike|[a-z]+) )?counters? on (?:it|them)$"
)
#: PAR-342 (Champion's Drake): "a creature with 3 or more level counters on it" -- the threshold form of `_WITH_COUNTER`
#: (`has_counter_kind` + `counter_min`, RULE 122.1: a counter kind is a name).
_WITH_COUNTER_MIN = re.compile(
    r"^(?P<n>\d+) or more (?P<kind>\+1/\+1|-1/-1|first strike|double strike|[a-z]+) counters on (?:it|them)$")
#: PAR-216: "creatures with no +1/+1 counters on them" (Hindervines) -- the plural spelling of the "without a +1/+1 counter"
#: negation the tail grammar already reads (RULE 122.1: a counter kind is a name, `without_counter_kind`).
_WITH_NO_COUNTER_KIND = re.compile(r"^no (?P<kind>\+1/\+1|-1/-1|first strike|double strike|[a-z]+) counters on (?:it|them)$")
_NON_SUBTYPE = re.compile(r"^non-?(?P<sub>[a-z]+)$")
#: The negation keys whose filter value may be a list of excluded values (all of them excluded at once).
STACKABLE_EXCLUSIONS: tuple[str, ...] = ("without_card_type", "without_color", "without_subtype")


def _bound(key_stem: str, n: int, direction: str) -> dict[str, Any]:
    """"N or greater" → ``min_<stem>``; "N or less" → ``max_<stem>``."""
    return {("min_" if direction == "greater" else "max_") + key_stem: n}


def _singulars(word: str) -> list[str]:
    """The singular forms a plural noun could be ("elves" → elf, "wolves" → wolf,
    "lands" → land), most specific first."""
    out: list[str] = []
    if word.endswith("i"):
        out.append(word[:-1] + "us")  # "fungi" → fungus
    if word.endswith("ies"):
        out.append(word[:-3] + "y")
    if word.endswith("ves"):
        out += [word[:-3] + "f", word[:-3] + "fe"]
    if word.endswith("es"):
        out.append(word[:-2])
    if word.endswith("s"):
        out.append(word[:-1])
    return out


#: PAR-342 (Pendelhaven Elder): the printed "1/1" adjective of "each 1/1 creature you control" -- RULE 208.1: the creature's
#: *current* power and toughness both equal the named numbers, read through the four bound keys the filter already has.
_EXACT_PT_WORD = re.compile(r"^(?P<p>\d+)/(?P<t>\d+)$")


def _word_fragment(word: str, plural: bool = False) -> Optional[dict[str, Any]]:
    """One head word → its filter fragment (``{}`` for a bare noun), or ``None``."""
    if word in NOUN_ONLY_WORDS:
        return {}
    exact_pt = _EXACT_PT_WORD.match(word)
    if exact_pt is not None:
        power, toughness = int(exact_pt.group("p")), int(exact_pt.group("t"))
        return {"min_power": power, "max_power": power, "min_toughness": toughness, "max_toughness": toughness}
    if word in CARD_TYPES:
        return {"card_type": word}
    if word in COLOR_LETTERS:
        return {"color": COLOR_LETTERS[word]}
    if word in FLAG_WORDS:
        return dict(FLAG_WORDS[word])
    if word.startswith("non"):
        stem = _NON_SUBTYPE.match(word)
        if stem is not None:
            if stem.group("sub") in CARD_TYPES:
                return {"without_card_type": stem.group("sub")}
            if stem.group("sub") in COLOR_LETTERS:
                return {"without_color": COLOR_LETTERS[stem.group("sub")]}
            if stem.group("sub") in SUBTYPES:
                return {"without_subtype": stem.group("sub")}
    if plural:
        # A plural noun names its singular type ("elves" → Elf, even though one odd
        # card prints an "Elves" subtype of its own).
        known = singular_subtype(word)  # BUG-92: inflected forms resolve through the vocabulary ("mice", "oxen", "allies")
        for singular in ([known] if known is not None and known != word else []) + _singulars(word):
            fragment = _word_fragment(singular)
            if fragment is not None:
                return fragment
    if word in SUBTYPES:
        return {"subtype": word}
    return None


def _conjunction(
    words: list[str], card_noun: bool = False, plural: bool = False
) -> Optional[dict[str, Any]]:
    """Adjacent head words → one AND-ed filter. With ``card_noun`` the phrase is
    about cards outside the battlefield ("a permanent card"), where "permanent"
    is a restriction (not an instant or sorcery) rather than an empty noun."""
    filt: dict[str, Any] = {}
    card_types: list[str] = []
    for index, word in enumerate(words):
        is_noun = index == len(words) - 1  # only the head noun may be plural
        if card_noun and word in ("permanent", "permanents"):
            fragment: Optional[dict[str, Any]] = {"card_type_any": list(PERMANENT_CARD_TYPES)}
        else:
            fragment = _word_fragment(word, plural=plural and is_noun)
        if fragment is None:
            return None
        if fragment.get("card_type"):
            card_types.append(fragment["card_type"])
            continue
        stacked = next((k for k in STACKABLE_EXCLUSIONS if k in fragment and k in filt), None)
        if stacked is not None:
            # "noncreature, nonland" / "nonwhite, nonblack" — stacked exclusions, every one applies (RULE 105.2,
            # 205.2a): `combat.matches_object_filter` reads each of these keys as a list of excluded values.
            previous = filt[stacked]
            previous = previous if isinstance(previous, list) else [previous]
            if fragment[stacked] in previous:
                return None
            filt[stacked] = previous + [fragment[stacked]]
            continue
        if any(k in filt for k in fragment):
            return None  # two subtypes / two colours / a repeated word: not one object's phrase
        filt.update(fragment)
    if len(card_types) == 1:
        filt["card_type"] = card_types[0]
    elif card_types:
        # "artifact creature" — every named type at once.
        if len(set(card_types)) != len(card_types):
            return None
        filt["card_type_all"] = card_types
    return filt


def _alternation(parts: list[str], plural: bool = False) -> Optional[dict[str, Any]]:
    """The OR of several single-word parts: "instant or sorcery", "goblin or wizard"."""
    if any(len(p.split()) != 1 for p in parts):
        # A leading tap-state word applies to every type in an enumerated list
        # ("untapped artifacts, creatures, and lands", Maraxus of Keld).
        # Keep this narrow: a general adjective's distribution is ambiguous.
        first = parts[0].split()
        # RULE 105.2: a colour before a list of card types qualifies the
        # complete list ("a red instant or sorcery spell", Jaya).
        if len(first) == 2 and all(len(p.split()) == 1 for p in parts[1:]):
            adjective = _word_fragment(first[0], plural=plural)
            types = _alternation([first[1], *parts[1:]], plural=plural)
            if adjective and set(adjective) == {"color"} and types and set(types) == {"card_type_any"}:
                return {**types, **adjective}
        if (len(first) == 2 and first[0] in ("tapped", "untapped")
                and all(len(p.split()) == 1 for p in parts[1:])):
            base = _alternation([first[1], *parts[1:]], plural=plural)
            if base is not None and "tapped" not in base:
                return {**base, "tapped": first[0] == "tapped"}
        # "another **nontoken** Elf or Berserker" (PAR-119) — RULE 111.9's token status
        # applies to the whole list, like a leading tap state.
        if (len(first) == 2 and first[0] == "nontoken"
                and all(len(p.split()) == 1 for p in parts[1:])):
            base = _alternation([first[1], *parts[1:]], plural=plural)
            if base is not None and "nontoken" not in base:
                return {**base, "nontoken": True}
        # PAR-235: combat status distributes the same way -- "an **attacking** Kithkin or Elf" (Kithkin Mourncaller)
        # is an attacking creature that is either (RULE 506.4: attacking is a status of the one object).
        if (len(first) == 2 and first[0] in ("attacking", "blocking")
                and all(len(p.split()) == 1 for p in parts[1:])):
            base = _alternation([first[1], *parts[1:]], plural=plural)
            if base is not None and first[0] not in base:
                return {**base, first[0]: True}
        # A trailing card-type noun is shared by every subtype before it
        # ("ninja or rogue creatures", Prosperous Thief) or colour before it ("a green or white creature",
        # Abomination; RULE 105.2) — narrow to those alone, since a shared noun after other adjectives is
        # ambiguous.
        last = parts[-1].split()
        if len(last) == 2 and all(len(p.split()) == 1 for p in parts[:-1]):
            noun = _word_fragment(last[1], plural=plural)
            subs = _alternation([*parts[:-1], last[0]], plural=plural)
            if noun and set(noun) == {"card_type"} and subs and set(subs) in ({"subtype_any"}, {"color_any"}):
                return {**subs, **noun}
            # RULE 110.1 (PAR-226, "a green or blue permanent"): "permanent" names no card-type narrowing, so the
            # colour alternation stands alone.
            if noun == {} and last[1] in ("permanent", "permanents") and subs and set(subs) == {"color_any"}:
                return subs
        # PAR-286: "a Phyrexian creature or artifact creature" -- every alternative is a whole multi-word phrase with its
        # own noun (RULE 700.5-style union), so each is read as its own stacked-adjective conjunction.
        if len(parts) >= 2 and all(len(p.split()) >= 2 for p in parts):
            whole = [_conjunction(p.split(), card_noun=False, plural=plural) for p in parts]
            if all(f for f in whole) and all("card_type" in f or "card_type_all" in f for f in whole):
                return {"any_of": whole}
        return None
    fragments = [_word_fragment(p, plural=plural) for p in parts]
    if any(f is None or not f for f in fragments):
        return None
    # "X or X" names one alternative once (RULE 105.2: colours are a set), so repeats collapse.
    if all(set(f) == {"card_type"} for f in fragments):
        return {"card_type_any": list(dict.fromkeys(f["card_type"] for f in fragments))}
    if all(set(f) == {"color"} for f in fragments):
        return {"color_any": list(dict.fromkeys(f["color"] for f in fragments))}
    if all(set(f) == {"subtype"} for f in fragments):
        return {"subtype_any": list(dict.fromkeys(f["subtype"] for f in fragments))}
    if all(all(k.startswith("without_") for k in f) for f in fragments):
        merged: dict[str, Any] = {}
        for f in fragments:
            for k, v in f.items():
                if k in merged:
                    prev = merged[k]
                    prev = prev if isinstance(prev, list) else [prev]
                    merged[k] = prev + [v]
                else:
                    merged[k] = v
        return merged
    return {"any_of": fragments}


_COLORS_THEN_TYPES = re.compile(r"(?P<colors>[a-z]+(?: or [a-z]+)+) (?P<types>[a-z]+(?: or [a-z]+)+)")


def parse_head(head: str, plural: bool = False) -> Optional[dict[str, Any]]:
    """The adjective/type words before a noun — "" is the unfiltered phrase.

    A trailing "card"/"cards" noun ("a land card", "a nonland card") is not part
    of the filter; it only marks the phrase as being about cards in a zone other
    than the battlefield."""
    head = head.strip().lower()
    card_noun = False
    for noun in (" cards", " card"):  # ("cards" is only a noun here, never an adjective)
        if head.endswith(noun):
            head, card_noun = head[: -len(noun)].strip(), True
            break
    if head in ("card", "cards"):
        head, card_noun = "", True
    if not head:
        return {}
    colors_then_types = _COLORS_THEN_TYPES.fullmatch(head)
    if colors_then_types is not None:
        # RULE 105.2 / 205.2: "white or blue instant or sorcery" -- a colour list followed by a card-type list is the
        # colour alternative AND the type alternative (a white-or-blue object that is an instant or a sorcery).
        colors = _alternation(colors_then_types.group("colors").split(" or "), plural=plural)
        types = _alternation(colors_then_types.group("types").split(" or "), plural=plural)
        if colors and types and set(colors) == {"color_any"} and set(types) == {"card_type_any"}:
            return {**types, **colors}
        return None
    if _OR_CONNECTIVE.search(head) or (plural and _PLURAL_AND_CONNECTIVE.search(head)):
        parts = [p for p in _ALTERNATION.split(head) if p]
        return _alternation(parts, plural=plural)
    return _conjunction(head.replace(",", " ").split(), card_noun=card_noun, plural=plural)


def parse_absent_quality(text: str) -> Optional[dict[str, Any]]:
    """The object of "without" / "doesn't have" / "has no" → the negated filter keys.

    ``"flying"`` → ``{"without_keyword": "flying"}``; ``"a +1/+1 counter on it"`` →
    ``{"without_counter_kind": "+1/+1"}``; ``"counters on it"`` (kindless) → ``{"no_counters": True}``.
    Anything else is ``None`` (fail closed). The shared reader behind `parse_object_phrase`'s
    "without …" tail and `subgrammars`' target quality slot (PAR-141).
    """
    text = text.strip().lower()
    counter = _WITH_COUNTER.match(text)
    if counter is not None and counter.group("kind") != "no":
        if counter.group("kind"):
            return {"without_counter_kind": counter.group("kind")}
        return {"no_counters": True}
    keyword = KEYWORD_WORDS.get(text)
    return {"without_keyword": keyword} if keyword else None


def parse_stat_relation(text: str) -> Optional[str]:
    """RULE 208: compare two derived characteristics of the same object."""
    m = re.fullmatch(r"(power|toughness) (?:is )?(greater|less) than (?:its|their) (power|toughness)", text)
    return m[1] + ('>' if m[2] == 'greater' else '<') + m[3] if m else None


def parse_qualifier(qualifier: str) -> Optional[dict[str, Any]]:
    """The text after "with " → filter keys, or ``None``."""
    qualifier = qualifier.strip().lower()
    if qualifier.startswith("the same name as "):
        reference = name_reference(qualifier.removeprefix("the same name as "))
        return {"name_reference": reference} if reference else None
    attachment = re.fullmatch(r"an? (?P<kind>.+) attached to (?:it|them)", qualifier)
    if attachment:
        parsed = parse_object_phrase(attachment.group("kind"))
        if parsed is None or parsed[1] is not None:
            return None
        return {"has_attachment": parsed[0]}
    relation = parse_stat_relation(qualifier)
    if relation:
        return {"stat_relation": relation}
    m = _WITH_MANA_VALUE.match(qualifier)
    if m:
        return _bound("mana_value", int(m.group("n")), m.group("dir"))
    m = _WITH_STAT.match(qualifier)
    if m:
        return _bound(m.group("stat"), int(m.group("n")), m.group("dir"))
    m = _WITH_EXACT_MANA_VALUE.match(qualifier)
    if m:
        return {"exact_mana_value": int(m.group("n"))}
    if _WITH_SACRIFICED_MANA_VALUE.match(qualifier):
        return {"exact_mana_value": "sacrificed_cost"}  # `combat.SACRIFICED_COST_MANA_VALUE` (parser has no game/ imports)
    m = _WITH_CARD_TYPE_COUNT.match(qualifier)
    if m:
        return {"min_card_types": int(m.group("n"))}
    no_kind = _WITH_NO_COUNTER_KIND.match(qualifier)
    if no_kind is not None:
        return {"without_counter_kind": no_kind.group("kind")}
    at_least = _WITH_COUNTER_MIN.match(qualifier)
    if at_least is not None:
        return {"has_counter_kind": at_least.group("kind"), "counter_min": int(at_least.group("n"))}
    m = _WITH_COUNTER.match(qualifier)
    if m:
        # The kindless "a counter on it" is any counter (RULE 122.1); "no counters on them"
        # (Damning Verdict) is its negation, not a counter kind called "no".
        if m.group("kind") == "no":
            return {"no_counters": True}
        return {"has_counter_kind": m.group("kind")} if m.group("kind") else {"has_counter": True}
    if qualifier in KEYWORD_WORDS:
        return {"keyword": KEYWORD_WORDS[qualifier]}
    keywords = [part for part in re.split(r",\s*or\s+|\s+or\s+|,\s*", qualifier)]
    if len(keywords) > 1 and all(part in KEYWORD_WORDS for part in keywords):
        # "creature you control with flash or haste": either keyword suffices (RULE 702).
        return {"keyword_any": [KEYWORD_WORDS[part] for part in keywords]}
    if qualifier == "the chosen name":
        # RULE 201.2 (MEC-134): the name a permanent stamped as it entered -- `combat.matches_object_filter`'s ``name_from_source``.
        return {"name_from_source": True}
    return None


def parse_characteristic_phrase(text: str) -> Optional[dict[str, Any]]:
    """``head [with qualifier]`` → one merged filter dict, or ``None`` if any part is unknown."""
    head, sep, qualifier = text.strip().lower().partition(" with ")
    filt = parse_head(head)
    if filt is None:
        return None
    if sep:
        extra = parse_qualifier(qualifier)
        if extra is None or any(k in filt for k in extra):
            return None
        filt.update(extra)
    return filt


#: Where a noun phrase's head ends and its tails begin: a controller phrase, a
#: "with <qualifier>", or an "of the chosen <color|type>".
_TAIL_MARKER = re.compile(
    r"\s(?=(?:" + "|".join(re.escape(t) for t, _ in CONTROLLER_TAILS)
    + r"|with|without|named|owned by another player|of the chosen|that entered|that crewed|that dealt|that could|that's|that are)\b)"
)
#: "creatures **without flying**" (Deluge, PAR-128) — the negated sibling of the
#: "with `<keyword>`" tail: ``combat.matches_object_filter``'s ``without_keyword``.
_WITHOUT_TAIL = re.compile(
    r"^without (?P<q>.+?)(?=\s+(?:" + "|".join(re.escape(t) for t, _ in CONTROLLER_TAILS)
    + r"|of the chosen|that entered|that dealt)\b|$)"
)
_TAIL_QUALIFIER = re.compile(
    r"^with (?P<q>.+?)(?=\s+(?:" + "|".join(re.escape(t) for t, _ in CONTROLLER_TAILS)
    + r"|of the chosen|that entered|that dealt)\b|$)"
)
_CHOSEN_TAILS = {
    # RULE 400.7 / 109.5: dealer history for this exact visit; "you" is the effect's controller.
    "that dealt damage to you this turn": {"dealt_damage_this_turn": "you"},
    "that dealt damage this turn": {"dealt_damage_this_turn": "any"},
    "that crewed it this turn": {"crewed_reference_this_turn": True},
    "that crewed ~ this turn": {"crewed_reference_this_turn": True},
    # RULE 303.4 / 301.5 (PAR-234): the trailing spelling of the "enchanted"/"equipped" adjectives above -- a permanent
    # is enchanted/equipped while an Aura/Equipment is attached; `combat.matches_object_filter` scans the board.
    "that's enchanted or equipped": {"any_of": [{"enchanted": True}, {"equipped": True}]},
    "that are enchanted or equipped": {"any_of": [{"enchanted": True}, {"equipped": True}]},
    "that's enchanted": {"enchanted": True},
    "that are enchanted": {"enchanted": True},
    "that's equipped": {"equipped": True},
    "that are equipped": {"equipped": True},
    "of the chosen color": {"color_from_source": True},
    "of the chosen type": {"subtype_from_source": True},
    # RULE 108.3 / 400.3: a permanent's owner is fixed by who owned the card; "owned by another player" is "its owner is
    # not the ability's controller" (`combat.matches_object_filter`'s ``not_owned_by_you``).
    "owned by another player": {"not_owned_by_you": True},
    # "creatures you control **that entered this turn**" (Goro-Goro and Satoru, PAR-119)
    # — `combat.matches_object_filter`'s ``entered_this_turn``.
    "that entered the battlefield this turn": {"entered_this_turn": True},
    "that entered this turn": {"entered_this_turn": True},
    # RULE 106.1 / 106.7: "lands ... that could produce {C}" -- the mana types a permanent could produce, ignoring costs
    # (`combat.matches_object_filter`'s ``could_produce_mana``); the six types are the closed vocabulary of mana.
    **{f"that could produce {{{mana.lower()}}}": {"could_produce_mana": mana} for mana in "WUBRGC"},
}


#: The filter keys a head noun produces (a card type or a subtype), as opposed to an adjective's flag.
_NOUN_KEYS = frozenset({"card_type", "card_type_all", "card_type_any", "subtype", "subtype_any"})


def _multiword_union(head: str, plural: bool) -> Optional[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """``"nontoken artifact creature or vehicle"`` -> ``(shared keys, alternatives)``, or ``None``.

    A head whose "or" joins whole multi-word phrases ("legendary creature or creature") is a union of
    conjunctions, which `_alternation`'s single-word lists cannot express. RULE 111.9's token status distributes over
    the whole list (the same reading `_alternation` gives a leading "nontoken"); every other adjective stays on its
    own alternative."""
    if _OR_CONNECTIVE.search(head) is None:
        return None
    parts = [p for p in _ALTERNATION.split(head) if p]
    if len(parts) < 2 or all(len(p.split()) == 1 for p in parts):
        return None
    if plural and parts[-1].endswith("s"):
        return None  # "artifact or rogue creatures": a plural noun may be shared by every part, which this union cannot tell
    shared: dict[str, Any] = {}
    first = parts[0].split()
    if len(first) > 1 and first[0] == "nontoken":
        shared["nontoken"], parts[0] = True, " ".join(first[1:])
    alternatives = [parse_head(p, plural=plural) for p in parts]
    # Every side must name its own noun: "attacking or blocking creature" is one noun with two adjectives (not a union of
    # "attacking" and "blocking creature"), and a bare adjective list is a different shape this union must not guess at.
    if any(not alt or not _NOUN_KEYS & set(alt) for alt in alternatives):
        return None
    return shared, alternatives  # type: ignore[return-value]


def parse_object_phrase(
    text: str, plural: bool = False
) -> Optional[tuple[dict[str, Any], Optional[str]]]:
    """A noun phrase with its tails → ``(filter, controller)``, or ``None``.

    ``"nontoken creature you control with power 4 or greater"`` →
    ``({"nontoken": True, "card_type": "creature", "min_power": 4}, "you")``.
    ``controller`` is ``"you"``/``"not_you"``, or ``None`` when the phrase names
    none. Tails may come in either order ("with flying you control" and "you
    control with flying" both occur); a repeated tail, or any unknown word,
    fails the whole phrase.
    """
    text = text.strip().lower()
    union = _ARTICLE_UNION.fullmatch(text)
    if union is not None:
        # "a Spirit card **or a** card with disturb" (Shipwreck Sifters): two whole
        # noun phrases, each with its own tails — an OR of two filters.
        first = parse_object_phrase(union.group("a"), plural=plural)
        second = parse_object_phrase(union.group("b"), plural=plural)
        if first is None or second is None or first[1] != second[1]:
            return None
        return {"any_of": [first[0], second[0]]}, first[1]
    marker = _TAIL_MARKER.search(text)
    head, rest = (text[: marker.start()], text[marker.start():].strip()) if marker else (text, "")
    filt = parse_head(head, plural=plural)
    #: The alternatives of a multi-word union; a trailing "with <qualifier>" binds to the last one (RULE 202.3: "legendary
    #: creature or creature with mana value 1" restricts only the second), the controller tail to the whole union.
    alternatives: Optional[list[dict[str, Any]]] = None
    if filt is None:
        union = _multiword_union(head, plural)
        if union is None:
            return None
        filt, alternatives = dict(union[0]), union[1]
    controller: Optional[str] = None
    while rest:
        matched = False
        for phrase, scope in CONTROLLER_TAILS:
            if rest.startswith(phrase):
                if controller is not None:
                    return None
                controller, rest, matched = scope, rest[len(phrase):].strip(), True
                break
        if matched:
            continue
        for phrase, keys in _CHOSEN_TAILS.items():
            if rest.startswith(phrase):
                if any(k in filt for k in keys):
                    return None
                filt.update(keys)
                rest, matched = rest[len(phrase):].strip(), True
                break
        if matched:
            continue
        neg = _WITHOUT_TAIL.match(rest)
        if neg is not None:
            counter = _WITH_COUNTER.match(neg.group("q").strip())
            if counter is not None and counter.group("kind") != "no":
                # PAR-140: "creatures without a +1/+1 counter on them" (kindless: "without
                # counters") — the negation of the "with a counter" qualifier.
                key = "without_counter_kind" if counter.group("kind") else "no_counters"
                if key in filt or "has_counter" in filt or "has_counter_kind" in filt:
                    return None
                filt[key] = counter.group("kind") if counter.group("kind") else True
                rest = rest[neg.end():].strip()
                continue
            keyword = KEYWORD_WORDS.get(neg.group("q").strip())
            if keyword is None or "without_keyword" in filt:
                return None
            filt["without_keyword"] = keyword
            rest = rest[neg.end():].strip()
            continue
        named = _NAMED_TAIL.match(rest)
        if named is not None:
            reference = name_reference(named.group("name"))
            if reference is None or "name_reference" in filt:
                return None
            filt["name_reference"] = reference
            rest = rest[named.end():].strip()
            continue
        q = _TAIL_QUALIFIER.match(rest)
        if q is None:
            return None
        extra = parse_qualifier(q.group("q"))
        scope = alternatives[-1] if alternatives is not None else filt
        if extra is None or any(k in scope for k in extra):
            return None
        scope.update(extra)
        rest = rest[q.end():].strip()
    if alternatives is not None:
        if "any_of" in filt:
            return None
        filt["any_of"] = alternatives
    return filt, controller
