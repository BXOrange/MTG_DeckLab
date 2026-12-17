"""The spell phrase of a cast trigger → `SPELL_CAST` trigger keys (PAR-119).

``whenever you cast <phrase>, …`` where the phrase composes a characteristic
head (`characteristic_phrase`), ``spell``, and any number of context tails::

    "a multicolored spell"
    "an instant or sorcery spell that targets a creature you control"
    "a creature spell with mana value 4 or greater"
    "a spell from anywhere other than your hand"
    "a legendary spell you don't own"

The head and its ``with`` qualifiers describe the *object* and become one
``spell_filter`` (a `combat.matches_object_filter` dict, read off the cast
object); where it was cast from, whose card it is and what it targets are cast
*context*, not object properties, so each is its own trigger key. Unknown words
anywhere fail the whole phrase closed. Pure — no `game/` imports.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from .characteristic_phrase import (
    CARD_TYPES,
    COLOR_LETTERS,
    KEYWORD_WORDS,
    parse_characteristic_phrase,
    parse_qualifier,
)
from .trigger_context import PHASE_TAILS, consume

_SPELL_PHRASE = re.compile(
    r"^(?:an?|another)\s+(?P<head>.*?)\s*\bspell\b\s*(?P<tail>.*)$", re.IGNORECASE | re.S
)
#: RULE 601.2: "other than your first spell" is the second or any later spell the player casts this turn.
SECOND_SPELL = 2
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
_ORDINAL_SPELL = re.compile(
    rf"^(?:your|their) (?P<n>{'|'.join(_ORDINALS)}) spell (?P<tail>.+)$"
)
#: PAR-207: "your first **instant or sorcery** spell each turn" -- the ordinal counts only the spells that match the
#: rest of the phrase (RULE 601: each spell cast is a separate event), so the same filter that scopes the trigger also
#: scopes the count (`is_nth_matching_spell_cast_this_turn`, read over the turn's `SPELL_CAST` events).
#: PAR-236: "your first instant or sorcery spell **from your graveyard** each turn" -- the origin is part of what is
#: counted (only casts from that zone are "such spells"), so it rides through to the trigger's ``spell_cast_from``.
_ORDINAL_TYPED_SPELL = re.compile(
    rf"^(?:your|their) (?P<n>{'|'.join(_ORDINALS)}) (?P<head>(?:[a-z'-]+ )+?)spell "
    r"(?P<origin>from your graveyard )?(?:each turn|in a turn)$"
)
#: PAR-236 / RULE 601.2: "a spell **other than your first spell** each turn" -- every cast after the first by that player
#: this turn. The typed form ("an instant spell other than the first instant spell that player casts each turn")
#: counts only the spells of that type, so the same ``spell_filter`` scopes the count.
_OTHER_THAN_FIRST = re.compile(
    r"^(?P<article>an?) (?P<head>(?:[a-z'-]+ )*?)spell other than (?:your|the|their) first "
    r"(?P<again>(?:[a-z'-]+ )*?)spell(?: (?:that player|they|you) casts?)? (?:each turn|in a turn)$"
)
_FIRST_X_SPELL = re.compile(
    r"^(?:your|their) first spell with \{x\} in its mana cost each turn$"
)

#: Everything a card can target that is a permanent (RULE 110.1).
_PERMANENT_TYPES = sorted(CARD_TYPES - {"instant", "sorcery"})

_QUALIFIER = re.compile(
    r"^with (?P<q>mana value \d+ or (?:greater|less)|(?:power|toughness) \d+ or (?:greater|less)|"
    r"\d+ or more card types|[a-z ]+?)(?=$| from | that | you )"
)
#: RULE 702: "another spell **that has flash**" -- a keyword the spell object itself has (`combat.has` reads the cast
#: object's keywords), the relative-clause spelling of the "with <keyword>" qualifier.
_THAT_HAS_KEYWORD = re.compile(rf"^that has (?P<kw>{'|'.join(re.escape(k) for k in KEYWORD_WORDS)})(?=$| from | you )")
#: RULE 105.2: "a spell that's one or more colors" (Ancient Cornucopia) -- not colorless, the ``not_color_count`` of 0
#: (`combat.matches_object_filter`).
_THATS_COLORED = re.compile(r"^that's (?:1|one) or more colors(?=$| from | you )")
#: PAR-236: the wider "that targets ..." clause -- "only", players, "~", "an opponent controls", "A or B" alternatives.
_TARGETS_CLAUSE = re.compile(r"^that targets (?P<only>only )?(?P<body>.+)$")
_TARGET_CONTROL = re.compile(r"^(?P<noun>.+?)(?: (?P<ctrl>you control|an opponent controls|you don't control))?$")
_TARGET_ARTICLE = re.compile(r"^(?:a single |an |a |another |1 or more |one or more )")
_TARGET_CONTROLLERS = {"you control": "you", "an opponent controls": "opponent", "you don't control": "not_you"}
#: The trigger key the binder reads (`game/binding/spell_target_predicates.py`); value `{alternatives, only}`.
SPELL_TARGET_CLAUSE_KEY = "spell_target_clause"

#: Cast-*context* tails (no captures): text → the trigger keys it sets. Zones are
#: `Zone` values — the `from_zone` `SPELL_CAST` stamps (RULE 601.2a).
_CONTEXT_TAILS: list[tuple[str, dict[str, Any]]] = [
    ("from your graveyard or from exile", {"spell_cast_from": ["graveyard", "exile"]}),
    ("from graveyards or from exile", {"spell_cast_from": ["graveyard", "exile"]}),
    ("from your graveyard", {"spell_cast_from": ["graveyard"]}),
    ("from a graveyard", {"spell_cast_from": ["graveyard"]}),
    ("from exile", {"spell_cast_from": ["exile"]}),
    ("from your hand", {"spell_cast_from": ["hand"]}),
    ("from anywhere other than your hand", {"spell_not_cast_from_hand": True}),
    ("from anywhere other than their hand", {"spell_not_cast_from_hand": True}),
    ("you don't own", {"spell_not_owned": True}),
    # RULE 205.3m (Volo, Guide to Monsters): the cast spell has no creature type in common with any creature the caster
    # controls or any creature card in the caster's graveyard (`binding.core` `spell_shares_no_creature_type_with_yours`).
    ("that doesn't share a creature type with a creature you control or a creature card in your graveyard",
     {"spell_shares_no_creature_type_with_yours": True}),
    *PHASE_TAILS,
]

#: Object-property tails with no captures → the filter keys they add. "Of the
#: chosen …" reads the *ability source's* ETB choice (RULE 601.2b), resolved by
#: `matches_object_filter`'s ``*_from_source`` keys.
_FILTER_TAILS: list[tuple[str, dict[str, Any]]] = [
    ("of the chosen color", {"color_from_source": True}),
    ("of the chosen type", {"subtype_from_source": True}),
    ("that has an adventure", {"has_adventure": True}),
    # RULE 205.3m: a creature type the spell shares with the static's own source (Mistform Warchief); the filter reads the
    # source as its ``reference``, as the spell-class evaluator passes it.
    ("that shares a creature type with ~", {"shares_creature_type_with_reference": True}),
]


def _target_alternative(part: str) -> Optional[dict[str, Any]]:
    """One "A" of "that targets A or B": a player, the ability's own object, or a permanent noun with its controller."""
    part = part.strip()
    if part == "~":
        return {"kind": "source"}
    if part == "you":
        return {"kind": "player", "relation": "you"}
    if part == "an opponent":
        return {"kind": "player", "relation": "opponent"}
    m = _TARGET_CONTROL.match(_TARGET_ARTICLE.sub("", part, count=1))
    if m is None or not _TARGET_ARTICLE.match(part):
        return None
    noun = m.group("noun").strip()
    if part.startswith(("1 or more ", "one or more ")) and noun.endswith("s"):
        noun = noun[:-1]  # "one or more creatures"
    if noun == "permanent":
        filt: dict[str, Any] = {"card_type_any": list(_PERMANENT_TYPES)}
    else:
        parsed = parse_characteristic_phrase(noun)
        if not parsed:
            return None
        filt = parsed
    return {"kind": "object", "filter": filt, "controller": _TARGET_CONTROLLERS.get(m.group("ctrl") or "")}


def _parse_targets_clause(tail: str) -> Optional[dict[str, Any]]:
    """``that targets ...`` → the trigger keys it sets (RULE 601.2c), or ``None``. The classic single "creature you
    control" shape keeps its long-standing keys; players, "opponent controls", "only" and "or" use the clause key."""
    m = _TARGETS_CLAUSE.match(tail)
    if m is None:
        return None
    only = bool(m.group("only"))
    body = m.group("body").strip()
    alternatives: list[dict[str, Any]] = []
    whole = _target_alternative(body)
    if whole is not None:
        alternatives = [whole]
    else:
        parts = re.split(r" or (?=an? |you\b|~)", body)
        if len(parts) < 2:
            return None
        for part in parts:
            alt = _target_alternative(part)
            if alt is None:
                return None
            alternatives.append(alt)
    if len(alternatives) == 1 and not only:
        alt = alternatives[0]
        if alt["kind"] == "source":
            return {"requires_spell_targets_source": True}
        if alt["kind"] == "object" and alt["controller"] in (None, "you"):
            return {"spell_targets": {**alt["filter"], **({"you_control": True} if alt["controller"] else {})}}
    return {SPELL_TARGET_CLAUSE_KEY: {"alternatives": alternatives, "only": only}}


#: PAR-286: "a noncreature spell **or a Dragon spell**" -- each side is a whole spell phrase with its own article.
_SPELL_UNION = re.compile(r"^(?P<a>an? [a-z' -]*?\bspell) or (?P<b>an? [a-z' -]*?\bspell)$")


def _parse_spell_union(phrase: str) -> Optional[dict[str, Any]]:
    """RULE 601.2: "a <phrase> spell or a <phrase> spell" -> one ``spell_filter`` that is either side's filter (RULE
    700.5-style union on the cast object). Only plain object filters combine: a side that sets a cast-context key (origin,
    ordinal, targets ...) has no single-event reading as a union, so the whole phrase fails closed."""
    m = _SPELL_UNION.match(phrase)
    if m is None:
        return None
    sides = [parse_spell_phrase(m.group("a")), parse_spell_phrase(m.group("b"))]
    if any(side is None or set(side) != {"spell_filter"} for side in sides):
        return None
    return {"spell_filter": {"any_of": [side["spell_filter"] for side in sides]}}


def parse_spell_phrase(phrase: str) -> Optional[dict[str, Any]]:
    """``phrase`` (the words between "cast" and the comma) → trigger keys, or ``None``."""
    phrase = phrase.strip().lower()
    union = _parse_spell_union(phrase)
    if union is not None:
        return union
    if _FIRST_X_SPELL.fullmatch(phrase):
        return {"first_x_spell": True, "spell_has_x": True}
    typed = _ORDINAL_TYPED_SPELL.fullmatch(phrase)
    ordinal = _ORDINAL_SPELL.fullmatch(phrase)
    other_than_first = _OTHER_THAN_FIRST.fullmatch(phrase)
    ordinal_keys: dict[str, Any] = {}
    if other_than_first:
        head_words = other_than_first.group("head")
        if head_words != other_than_first.group("again"):
            return None  # "an instant spell other than the first creature spell" counts something else
        if head_words:
            ordinal_keys["matching_spells_cast_this_turn_at_least"] = SECOND_SPELL
        else:
            ordinal_keys["spells_cast_this_turn_at_least"] = SECOND_SPELL
        phrase = f"{other_than_first.group('article')} {head_words}spell"
    elif typed:
        ordinal_keys["is_nth_matching_spell_cast_this_turn"] = _ORDINALS[typed.group("n")]
        phrase = f"a {typed.group('head')}spell"
        if typed.group("origin"):
            phrase += " from your graveyard"
    elif ordinal:
        tail = ordinal.group("tail")
        if tail in ("each turn", "in a turn"):
            tail = ""
        elif not any(tail == text for text, _ in PHASE_TAILS):
            return None
        ordinal_keys["is_nth_spell_cast_this_turn"] = _ORDINALS[ordinal.group("n")]
        phrase = "a spell " + tail
    m = _SPELL_PHRASE.match(phrase)
    if m is None:
        return None
    head = m.group("head").strip()
    # "a white **permanent** spell" (the Defilers): a permanent spell is a spell of any permanent type (RULE 110.1),
    # so — unlike the empty noun "permanent" on the battlefield — it excludes instants and sorceries.
    permanent_spell = head == "permanent" or head.endswith(" permanent")
    if permanent_spell:
        head = head[: -len("permanent")].strip()
    obj_filter = parse_characteristic_phrase(head)
    if obj_filter is None:
        return None
    if permanent_spell:
        if any(k in obj_filter for k in ("card_type", "card_type_all", "card_type_any", "any_of")):
            return None
        obj_filter["card_type_any"] = list(_PERMANENT_TYPES)
    keys: dict[str, Any] = dict(ordinal_keys)
    tail = m.group("tail").strip()
    # PAR-286: "an instant or sorcery spell that has the same name as a card in your graveyard" (Pyromancer Ascension)
    # is the "with the same name as ..." qualifier in relative-clause spelling.
    tail = re.sub(r"^that has (?=the same name as )", "with ", tail)
    while tail:
        if tail.startswith("with {x} in its mana cost"):
            if "spell_has_x" in keys:
                return None
            keys["spell_has_x"] = True
            tail = tail[len("with {x} in its mana cost"):].strip()
            continue
        q = _QUALIFIER.match(tail)
        if q is not None:
            extra = parse_qualifier(q.group("q"))
            if extra is None or any(k in obj_filter for k in extra):
                return None
            obj_filter.update(extra)
            tail = tail[q.end():].strip()
            continue
        has_kw = _THAT_HAS_KEYWORD.match(tail)
        if has_kw is not None:
            if "keyword" in obj_filter:
                return None
            obj_filter["keyword"] = KEYWORD_WORDS[has_kw.group("kw")]
            tail = tail[has_kw.end():].strip()
            continue
        if _THATS_COLORED.match(tail):
            if "not_color_count" in obj_filter:
                return None
            obj_filter["not_color_count"] = 0
            tail = tail[_THATS_COLORED.match(tail).end():].strip()
            continue
        if tail.startswith("that targets "):
            target_keys = _parse_targets_clause(tail)
            if target_keys is None or any(k in keys for k in target_keys):
                return None
            keys.update(target_keys)
            tail = ""
            continue
        frag, rest = consume(tail, _FILTER_TAILS)
        if frag is not None:
            if any(k in obj_filter for k in frag):
                return None
            obj_filter.update(frag)
            tail = rest
            continue
        ctx, rest = consume(tail, _CONTEXT_TAILS)
        if ctx is None or any(k in keys for k in ctx):
            return None
        keys.update(ctx)
        tail = rest
    if obj_filter:
        keys["spell_filter"] = obj_filter
    return keys


@dataclass(frozen=True)
class SpellClass:
    """The class of spells a *static* ability names (ENG-76): who casts them, what they are, and how they are cast."""

    caster: str  # "you", "opponents" or "all"
    spell_filter: dict[str, Any] = field(default_factory=dict)
    cast_from: tuple[str, ...] = ()
    not_from_hand: bool = False
    not_owned: bool = False
    ordinal: Optional[int] = None  # "the first / second <class> spell you cast each turn"
    your_turns_only: bool = False

    @property
    def narrowed(self) -> bool:
        return bool(self.spell_filter or self.cast_from or self.not_from_hand or self.not_owned)

    @property
    def has_cast_context(self) -> bool:
        """Whether the class depends on how or when the spell is cast, not only on the spell itself."""
        return bool(self.cast_from or self.not_from_hand or self.not_owned or self.ordinal is not None)


#: Who casts (or controls) the spells. A spell's controller is its caster unless an effect changed that (RULE 112.2).
_CLASS_CASTER = re.compile(r" (?:(?P<you>you (?:cast|control))|(?P<opponents>your opponents (?:cast|control)))\b")
_CLASS_ORDINAL = re.compile(
    r"^the (?P<n>first|second) (?P<rest>.+?)(?: each turn|(?P<your> during each of your turns))$")
#: "<a> spells and <b> spells": each side is a whole spell phrase ("red creature spells and green creature spells").
_CLASS_SIDES = re.compile(r" spells(?:, and |, | and/or | and | or )(?=[a-z' -]+ spells\b)")
#: A plural "and" names every spell that is either ("instant and sorcery spells"), the triggers' singular "or".
_CLASS_AND = re.compile(r"(?:, and/or |, and | and/or | and )")
#: Relative clauses in the plural a static prints, and the singular wording the cast-trigger grammar reads.
_CLASS_REWORDINGS = (
    (" that have an adventure", " that has an adventure"), (" that have ", " that has "),
    (" that share a creature type with ", " that shares a creature type with "),
    (" from anywhere other than their hands", " from anywhere other than their hand"),
    (" but don't own", " you don't own"),
)
#: Filter keys that read the spell as an object on the stack; a cost or a limit is judged before it is there.
_STACK_ONLY_KEYS = frozenset({"kicked"})
_THATS_COLOR = re.compile(r"^(?P<head>.*spell) that(?:'s|s| is| are) (?P<colors>[a-z]+(?: or [a-z]+)*)$")


def _class_member(text: str) -> Optional[dict[str, Any]]:
    """One "<words> spell(s) <tails>" → the cast-trigger keys of "a <words> spell <tails>"."""
    head, found, tail = re.sub(r"\bspells\b", "spell", text, count=1).partition("spell")
    if not found:
        return None
    phrase = f"a {_CLASS_AND.sub(', or ' if ',' in head else ' or ', head)}spell{tail}"
    color = _THATS_COLOR.match(phrase)
    if color is not None and all(word in COLOR_LETTERS for word in color.group("colors").split(" or ")):
        # "each spell you cast that's red or green" (RULE 105.2): the colours as a relative clause.
        phrase = color.group("head").replace("a ", f"a {color.group('colors')} ", 1)
    return parse_spell_phrase(phrase)


def parse_spell_class(text: str, *, cost_modifier: bool = False) -> Optional[SpellClass]:
    """The spells a static ability covers, read with the cast triggers' own phrase grammar, or ``None``.

    ``cost_modifier``: the class is the target of a cost change, so a spell "kicked" is judged at RULE 601.2b (the kicker
    is announced before the cost is determined, 601.2f); every other consumer judges the spell before that choice.

    Accepts the plural and the "each" / "the first ... each turn" forms, with "you cast" / "your opponents cast" /
    neither (every player's spells) anywhere in the phrase. Any unknown word fails the whole phrase."""
    text = text.strip().lower()
    ordinal, your_turns = None, False
    numbered = _CLASS_ORDINAL.match(text)
    if numbered is not None:
        ordinal, your_turns, text = _ORDINALS[numbered.group("n")], bool(numbered.group("your")), numbered.group("rest")
    text = re.sub(r"^each ", "", text)
    casters = list(_CLASS_CASTER.finditer(text))
    if len(casters) > 1:
        return None
    caster = "all"
    if casters:
        caster = "you" if casters[0].group("you") else "opponents"
        text = text[:casters[0].start()] + text[casters[0].end():]
    for old, new in _CLASS_REWORDINGS:
        text = text.replace(old, new)
    sides = _CLASS_SIDES.split(text)
    members = [_class_member(side if re.search(r"\bspells?\b", side) else f"{side} spells") for side in sides]
    if any(member is None for member in members):
        return None
    if len(members) > 1:
        if any(set(member) != {"spell_filter"} for member in members):
            return None
        filters = [member["spell_filter"] for member in members]
        keys: dict[str, Any] = {"spell_filter": _merge_alternatives(filters)}
    else:
        keys = dict(members[0])
    spell_filter = keys.pop("spell_filter", {})
    cast_from = tuple(keys.pop("spell_cast_from", ()))
    not_from_hand, not_owned = keys.pop("spell_not_cast_from_hand", False), keys.pop("spell_not_owned", False)
    if keys or (not cost_modifier and _STACK_ONLY_KEYS & set(spell_filter)):
        return None  # an ordinal, target or {X} key only a SPELL_CAST event can answer
    return SpellClass(caster, spell_filter, cast_from, not_from_hand, not_owned, ordinal, your_turns)


#: A filter of one word in one dimension, and the list key that ORs several of them.
_ALTERNATIVE_KEYS = {"subtype": "subtype_any", "color": "color_any", "card_type": "card_type_any"}


def _merge_alternatives(filters: list[dict[str, Any]]) -> dict[str, Any]:
    """The union of several filters: the flat "any" key of one shared dimension, else ``any_of``."""
    for key, merged in _ALTERNATIVE_KEYS.items():
        if all(set(filt) == {key} for filt in filters):
            return {merged: [filt[key] for filt in filters]}
    return {"any_of": filters}
