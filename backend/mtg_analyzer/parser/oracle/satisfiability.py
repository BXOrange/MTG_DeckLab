"""ENG-74 M1 (section 9 rule 6, Evidence): can a filter or a target frame match any object at all?

MODELED is a claim; a bound effect whose filter cannot match anything is a bug, not coverage (BUG-92's Leyline of
Sanctity bound and did nothing, because its subtype value named no object).  `vocabulary` / `subtype_forms` answer "is each
word a word of the vocabulary"; this module answers the next question, "can one object satisfy the words *together*":

* a **filter dict** (``{"card_type": "land", "subtype": "elf", "color": "W", ...}``, the ANDed keys
  `combat.matches_object_filter` reads, with ``any_of`` / ``all_of`` as disjunction / conjunction of sub-filters);
* a **target-frame term** (`target_frames.Term`) inside a pool of one object class.

Both are lowered to a `Shape` (a conjunction over one object's characteristics) and judged against the types an object
of that class may have (RULE 205.2, 205.3, 205.4, 105.2, 110.4, 111.1):

* **types**: an object's card types are a nonempty set drawn from its class (a permanent has a permanent type, a spell
  is no land, a card may be anything); an instant or a sorcery shares no type with another card type but Kindred
  (RULE 205.2a, 308, 309); a required type must be in the set and an excluded one out of it;
* **subtypes**: a subtype is only ever on a card of the types that own it (`SUBTYPES_BY_CARD_TYPE`: an Elf on a creature
  or a Kindred card, a Forest on a land), so a required subtype needs one of its owners in the set; a subtype no table
  owns (a planeswalker type, a placeholder) is not judged;
* **supertypes**: `basic` is a land supertype and `world` an enchantment one (RULE 205.4a-b); a supertype both required
  and excluded is a contradiction;
* **colours**: a required colour is no excluded colour and no colourless / multicoloured contradiction (RULE 105.2);
* **flags**: token / not token, legendary / not, snow / not.

A filter is judged only when every one of its words is understood; a key this module does not know (a keyword, a counter,
a relation to another object) constrains nothing here, so the verdict is "unsatisfiable only when the *understood* words
already contradict": it never claims a bug on a word it cannot read.  Pure data and functions; no ``game/`` imports.
"""

from __future__ import annotations

import functools
import itertools
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from ...models.cards.subtype_types import SUBTYPES_BY_CARD_TYPE
from .target_frames import Frame
from .vocabulary import CARD_TYPES, SUBTYPE_VOCABULARY, SUPERTYPES

# --- object classes ------------------------------------------------------------------------------------------------------

#: RULE 110.4: the card types a permanent has.
PERMANENT_TYPES: frozenset[str] = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
#: RULE 112.1 / 305.9: a spell is never a land (a land is played, not cast), so it has any other type.
SPELL_TYPES: frozenset[str] = CARD_TYPES - {"land"}
#: A type only a card of its own kind has (RULE 205.2a: scheme, plane, vanguard ... are never permanents or spells in a
#: deck); the shapes in the pool never name them, so they join the card class only.
#: Where a class names no restriction (a card in a graveyard or exile, an unknown context) any card type is possible.
CLASS_TYPES: dict[str, frozenset[str]] = {
    "permanent": PERMANENT_TYPES | {"kindred"},
    "spell": SPELL_TYPES,
    "card": CARD_TYPES,
    "any": CARD_TYPES,
}
#: RULE 308 / 309: Kindred (formerly Tribal) is an additional type riding on any other card type, so it never makes an
#: object on its own; the "primary" types an object needs at least one of.
KINDRED_TYPES: frozenset[str] = frozenset({"kindred", "tribal"})
#: RULE 205.2a: an instant or a sorcery is never also a permanent type (Kindred aside), and never both.
SPELL_ONLY_TYPES: frozenset[str] = frozenset({"instant", "sorcery"})
#: Supertype -> the card types that may carry it (RULE 205.4a, 205.4b); a supertype not listed rides any type.
SUPERTYPE_OWNERS: dict[str, frozenset[str]] = {
    "basic": frozenset({"land"}),
    "world": frozenset({"enchantment"}),
    "ongoing": frozenset({"scheme"}),
}
#: The owners of creature subtypes, which Kindred cards also carry (RULE 308.1); the other lists are `SUBTYPES_BY_CARD_TYPE`'s.
_COLOR_LETTERS: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})


# --- the shape ------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Shape:
    """A conjunction over one object's characteristics; every group of a ``*_any`` tuple needs one member satisfied."""

    object: str = "any"
    types_all: frozenset[str] = frozenset()
    types_any: tuple[frozenset[str], ...] = ()
    types_not: frozenset[str] = frozenset()
    subtypes_any: tuple[frozenset[str], ...] = ()
    subtypes_not: frozenset[str] = frozenset()
    supertypes_all: frozenset[str] = frozenset()
    supertypes_any: tuple[frozenset[str], ...] = ()
    supertypes_not: frozenset[str] = frozenset()
    colors_all: frozenset[str] = frozenset()
    colors_any: tuple[frozenset[str], ...] = ()
    colors_not: frozenset[str] = frozenset()
    #: "colorless" / "monocolored" / "multicolored" (RULE 105.2) the object must be.
    color_classes: frozenset[str] = frozenset()
    token: Optional[bool] = None
    legendary: Optional[bool] = None
    snow: Optional[bool] = None

    def merged(self, other: "Shape") -> "Shape":
        """The conjunction of two shapes (the class is the narrower of the two)."""
        return Shape(
            object=self.object if self.object != "any" else other.object,
            types_all=self.types_all | other.types_all, types_any=self.types_any + other.types_any,
            types_not=self.types_not | other.types_not,
            subtypes_any=self.subtypes_any + other.subtypes_any, subtypes_not=self.subtypes_not | other.subtypes_not,
            supertypes_all=self.supertypes_all | other.supertypes_all,
            supertypes_any=self.supertypes_any + other.supertypes_any,
            supertypes_not=self.supertypes_not | other.supertypes_not,
            colors_all=self.colors_all | other.colors_all, colors_any=self.colors_any + other.colors_any,
            colors_not=self.colors_not | other.colors_not, color_classes=self.color_classes | other.color_classes,
            token=_both(self.token, other.token), legendary=_both(self.legendary, other.legendary),
            snow=_both(self.snow, other.snow),
        )


#: A flag asked both ways: the sentinel the satisfiability walk reads as a contradiction.
_CONTRADICTION = "contradiction"


def _both(left: Any, right: Any) -> Any:
    """The conjunction of two tri-state flags (``None``: unasked)."""
    if left is None:
        return right
    if right is None or left == right:
        return left
    return _CONTRADICTION


# --- the verdict ----------------------------------------------------------------------------------------------------------


def _owners(subtype: str) -> Optional[frozenset[str]]:
    """The card types that carry ``subtype`` (``None``: no table owns it, so it is not judged)."""
    owners = frozenset(t for t, subtypes in SUBTYPES_BY_CARD_TYPE.items() if subtype in subtypes)
    if "creature" in owners:  # RULE 308.1: a Kindred card carries creature types without being a creature
        owners |= KINDRED_TYPES
    return owners or None


def _type_sets(object_class: str) -> Iterable[frozenset[str]]:
    """Every card-type set an object of ``object_class`` may have: nonempty, instants and sorceries alone (Kindred
    aside)."""
    universe = sorted(CLASS_TYPES.get(object_class, CLASS_TYPES["any"]))
    primaries = [t for t in universe if t not in KINDRED_TYPES]
    extras = [t for t in universe if t in KINDRED_TYPES]
    for size in range(1, 4):  # no card carries more than three of its own types (Artifact Land Creature)
        for combo in itertools.combinations(primaries, size):
            chosen = frozenset(combo)
            if chosen & SPELL_ONLY_TYPES and (len(chosen & SPELL_ONLY_TYPES) > 1 or chosen - SPELL_ONLY_TYPES):
                continue
            yield chosen
            for extra in extras:
                yield chosen | {extra}


@functools.lru_cache(maxsize=None)
def _shape_problem(shape: Shape) -> Optional[str]:
    """Why ``shape`` can match no object (``None``: some object may satisfy it)."""
    for label, value in (("token", shape.token), ("legendary", shape.legendary), ("snow", shape.snow)):
        if value == _CONTRADICTION:
            return f"asks for and against {label}"
    if shape.supertypes_all & shape.supertypes_not:
        return f"supertype {sorted(shape.supertypes_all & shape.supertypes_not)[0]!r} required and excluded"
    if shape.colors_all & shape.colors_not:
        return f"colour {sorted(shape.colors_all & shape.colors_not)[0]!r} required and excluded"
    for group in shape.colors_any:
        if group <= shape.colors_not:
            return f"every colour of {sorted(group)} is excluded"
    required_colors = shape.colors_all
    if "colorless" in shape.color_classes and (required_colors or shape.colors_any
                                                 or "multicolored" in shape.color_classes
                                                 or "monocolored" in shape.color_classes):
        return "colourless with a colour"
    if "monocolored" in shape.color_classes and ("multicolored" in shape.color_classes or len(required_colors) > 1):
        return "monocoloured with several colours"
    if "multicolored" in shape.color_classes and len(_COLOR_LETTERS - shape.colors_not) < 2:
        return "multicoloured with fewer than two colours possible"
    for group in shape.subtypes_any:
        if not (group - shape.subtypes_not):
            return "every subtype of a required group is excluded"
    # The type sets: some set of the class's types must satisfy every constraint at once.
    for types in _type_sets(shape.object):
        if shape.types_all - types or shape.types_not & types:
            continue
        if any(not group & types for group in shape.types_any):
            continue
        if any(owners is not None and not owners & types
               for owners in (_supertype_owner(s) for s in shape.supertypes_all)):
            continue
        if any(not any(_supertype_fits(s, types) for s in group) for group in shape.supertypes_any):
            continue
        if any(not any(_subtype_fits(s, types) for s in group - shape.subtypes_not) for group in shape.subtypes_any):
            continue
        return None
    return "no object of the class has the required types, subtypes and supertypes together"


def _supertype_owner(supertype: str) -> Optional[frozenset[str]]:
    return SUPERTYPE_OWNERS.get(supertype)


def _supertype_fits(supertype: str, types: frozenset[str]) -> bool:
    owners = SUPERTYPE_OWNERS.get(supertype)
    return owners is None or bool(owners & types)


def _subtype_fits(subtype: str, types: frozenset[str]) -> bool:
    owners = _owners(subtype)
    return owners is None or bool(owners & types)


def shape_problem(shape: Shape) -> Optional[str]:
    return _shape_problem(shape)


# --- lowering a filter dict -----------------------------------------------------------------------------------------------

#: Filter keys that name the shape's characteristics; every other key constrains nothing this module judges.
_PLACEHOLDER = "$"


def _words(value: Any) -> list[str]:
    """The lower-cased string words of a scalar or list value (placeholders and non-strings are dropped)."""
    items = value if isinstance(value, (list, tuple, set, frozenset)) else [value]
    return [item.strip().lower() for item in items if isinstance(item, str) and not item.startswith(_PLACEHOLDER)]


def _has_placeholder(value: Any) -> bool:
    items = value if isinstance(value, (list, tuple, set, frozenset)) else [value]
    return any(isinstance(item, str) and item.startswith(_PLACEHOLDER) for item in items)


def _color_letters(value: Any) -> frozenset[str]:
    return frozenset(w.upper() for w in _words(value) if w.upper() in _COLOR_LETTERS)


def _classify_words(words: Iterable[str]) -> tuple[set[str], set[str], set[str]]:
    """Split type-line words into (card types, supertypes, subtypes); a word of no vocabulary is ignored."""
    types, supers, subs = set(), set(), set()
    for word in words:
        if word in CARD_TYPES:
            types.add(word)
        elif word in SUPERTYPES:
            supers.add(word)
        elif word in SUBTYPE_VOCABULARY:
            subs.add(word)
    return types, supers, subs


def _flag(filt: dict[str, Any], yes: str, no: str) -> Optional[bool]:
    wants, unwants = bool(filt.get(yes)), bool(filt.get(no))
    if wants and unwants:
        return _CONTRADICTION  # type: ignore[return-value]
    return True if wants else False if unwants else None


def filter_shapes(filt: dict[str, Any], object_class: str = "any", depth: int = 0) -> list[Shape]:
    """The disjunction of `Shape`s a filter dict means (``any_of`` branches; ``all_of`` entries conjoined)."""
    types_all: set[str] = set()
    types_any: list[frozenset[str]] = []
    types_not: set[str] = set()
    supers_all: set[str] = set()
    supers_not: set[str] = set()
    subs_any: list[frozenset[str]] = []
    subs_not: set[str] = set()
    colors_all: set[str] = set()
    colors_any: list[frozenset[str]] = []
    colors_not: set[str] = set()
    classes: set[str] = set()

    if (word := filt.get("card_type")) is not None and not _has_placeholder(word):
        group = frozenset(w for w in _words(word) if w in CARD_TYPES)
        if group:
            types_any.append(group)
    if (word := filt.get("card_type_any")) is not None and not _has_placeholder(word):
        group = frozenset(w for w in _words(word) if w in CARD_TYPES)
        if group:
            types_any.append(group)
    if (word := filt.get("without_card_type")) is not None:
        types_not |= {w for w in _words(word) if w in CARD_TYPES}
    if (word := filt.get("all_types")) is not None and not _has_placeholder(word):
        t, sup, sub = _classify_words(_words(word))
        types_all |= t
        supers_all |= sup
        subs_any.extend(frozenset({s}) for s in sub)
    if (word := filt.get("subtype")) is not None and not _has_placeholder(word):
        group = frozenset(w for w in _words(word) if w in SUBTYPE_VOCABULARY)
        if group:
            subs_any.append(group)
    if (word := filt.get("subtype_any")) is not None and not _has_placeholder(word):
        group = frozenset(w for w in _words(word) if w in SUBTYPE_VOCABULARY)
        if group:
            subs_any.append(group)
    if (word := filt.get("without_subtype")) is not None:
        subs_not |= {w for w in _words(word) if w in SUBTYPE_VOCABULARY}
    if filt.get("basic"):
        supers_all.add("basic")
    if filt.get("nonbasic") or filt.get("not_basic_land"):
        supers_not.add("basic")
    if (word := filt.get("color")) is not None and not _has_placeholder(word):
        if "colorless" in _words(word):
            classes.add("colorless")
        colors_all |= _color_letters(word)
    if (word := filt.get("color_any")) is not None and not _has_placeholder(word):
        group = _color_letters(word)
        if group:
            colors_any.append(group)
    if (word := filt.get("without_color")) is not None:
        colors_not |= _color_letters(word)
    if filt.get("colorless"):
        classes.add("colorless")
    if filt.get("multicolored"):
        classes.add("multicolored")
    if filt.get("monocolored"):
        classes.add("monocolored")
    base = Shape(
        object=object_class, types_all=frozenset(types_all), types_any=tuple(types_any), types_not=frozenset(types_not),
        subtypes_any=tuple(subs_any), subtypes_not=frozenset(subs_not),
        supertypes_all=frozenset(supers_all | ({"legendary"} if filt.get("legendary") else set())
                                 | ({"snow"} if filt.get("snow") else set())),
        supertypes_not=frozenset(supers_not | ({"legendary"} if filt.get("nonlegendary") else set())
                                 | ({"snow"} if filt.get("without_snow") else set())),
        colors_all=frozenset(colors_all), colors_any=tuple(colors_any), colors_not=frozenset(colors_not),
        color_classes=frozenset(classes),
        token=_flag(filt, "token", "nontoken"),
    )
    shapes = [base]
    if depth > 4:  # a filter nested this deep is not in the pool; do not recurse without bound
        return shapes
    for alt_key, conjunctive in (("all_of", True), ("any_of", False)):
        alts = filt.get(alt_key)
        if not isinstance(alts, list) or not alts or not all(isinstance(a, dict) for a in alts):
            continue
        branches = [filter_shapes(a, object_class, depth + 1) for a in alts]
        if conjunctive:
            for branch in branches:
                shapes = [s.merged(b) for s, b in itertools.product(shapes, branch)]
        else:
            shapes = [s.merged(b) for s, b in itertools.product(shapes, [b for branch in branches for b in branch])]
    return shapes


def filter_problem(filt: dict[str, Any], object_class: str = "any") -> Optional[str]:
    """Why no object can satisfy ``filt`` (``None``: some object may, or the filter says nothing this module judges)."""
    if not isinstance(filt, dict) or not filt:
        return None
    problems = []
    for shape in filter_shapes(filt, object_class):
        problem = shape_problem(shape)
        if problem is None:
            return None
        problems.append(problem)
    return problems[0] if problems else None


# --- lowering a target-frame term -----------------------------------------------------------------------------------------

#: The `target_frames.Pool.object` classes -> this module's object classes.
_POOL_CLASSES: dict[str, str] = {"permanent": "permanent", "card": "card", "spell": "spell"}


def term_shape(term: Any, object_class: str) -> Shape:
    """The `Shape` of one `target_frames.Term` (duck-typed: read through its attributes) in an object class."""
    type_words, supertype_words, subtype_words = _classify_words(w.lower() for w in term.type_line_words)
    # A type-line word may be a type, a supertype or a subtype; the engine matches it against the whole line, so each
    # class of word is a requirement of its own.
    subtypes_any = [frozenset(term.subtypes)] if term.subtypes else []
    subtypes_any += [frozenset({s}) for s in subtype_words]
    classes = {"monocolored"} if term.color_class == "monocolored" else set()
    supertypes_any = [frozenset(term.supertypes)] if term.supertypes else []
    return Shape(
        object=object_class, types_all=frozenset(term.all_types) | frozenset(type_words),
        types_any=(frozenset(term.types),) if term.types else (), types_not=frozenset(term.not_types),
        subtypes_any=tuple(subtypes_any), subtypes_not=frozenset(term.not_subtypes),
        supertypes_all=frozenset(supertype_words), supertypes_any=tuple(supertypes_any),
        supertypes_not=frozenset(term.not_supertypes), color_classes=frozenset(classes),
        token=term.token,
    )


def pool_problem(pool: Any) -> Optional[str]:
    """Why no object a pool (`target_frames.Pool`) offers can exist (``None``: some can, or the pool is not a card pool)."""
    object_class = _POOL_CLASSES.get(pool.object)
    if object_class is None:  # a player or an ability: there is no card to type-check
        return None
    if not pool.terms:
        return None
    problems = []
    for term in pool.terms:
        problem = shape_problem(term_shape(term, object_class))
        if problem is None:
            return None
        problems.append(problem)
    return problems[0]


def frame_problem(frame: Any) -> Optional[str]:
    """Why a `target_frames.Frame` has no possible legal target (every pool is empty)."""
    problems = []
    for pool in frame.pools:
        problem = pool_problem(pool)
        if problem is None:
            return None
        problems.append(problem)
    return problems[0] if problems else None


# --- walking a spec -------------------------------------------------------------------------------------------------------

#: A param key whose dict value is a filter on a spell (RULE 112 stack object); every other filter key is an object filter
#: whose class is left open.  The sets name the contexts, not the effect types.
SPELL_FILTER_KEYS: frozenset[str] = frozenset({
    "spell_filter", "spell_criteria", "targeting_spell_filter", "spell_targets",
})
PERMANENT_FILTER_KEYS: frozenset[str] = frozenset()
#: Filter-valued keys that are not spelt "...filter" (the inventory of the MODELED pool).
FILTER_KEY_NAMES: frozenset[str] = frozenset({
    "criteria", "criteria_each", "hand_criteria", "restriction", "source_group", "recipient_union", "any_of", "all_of",
    "reduce_if_targets", "if_targets", "or",
})


def _is_spell_event(event: Any) -> bool:
    """Whether a trigger event names a spell on the stack (a cast, a copy, a counter), RULE 601 / 603.2."""
    name = str(getattr(event, "value", event)).upper()
    return "SPELL" in name or "CAST" in name


def is_filter_key(key: Any) -> bool:
    return isinstance(key, str) and (key.endswith("filter") or key in FILTER_KEY_NAMES or key in SPELL_FILTER_KEYS)


@dataclass(frozen=True)
class Unsatisfiable:
    """One filter or frame that can match nothing: the context key it sat under, the reason, and a printable form."""

    where: str
    reason: str
    body: str = field(default="")


def unsatisfiable(node: Any) -> list[Unsatisfiable]:
    """Every filter dict and target frame under ``node`` (a spec's effects, modes, trigger, ...) that no object can match."""
    found: list[Unsatisfiable] = []

    def object_class_of(key: Any, parent: Optional[dict[str, Any]]) -> str:
        # A spell filter judges a spell only where the event is about one: a trigger's ``spell_filter`` on
        # TAPPED_FOR_MANA describes the tapped permanent (Sasaya's Essence).
        if key in SPELL_FILTER_KEYS and (parent is None or "event" not in parent or _is_spell_event(parent["event"])):
            return "spell"
        if key in PERMANENT_FILTER_KEYS:
            return "permanent"
        return "any"

    def walk(item: Any, key: Any = None, parent: Optional[dict[str, Any]] = None) -> None:
        if isinstance(item, dict):
            if set(item) == {"pools"} and isinstance(item["pools"], list):
                try:
                    frame = Frame.from_dict(item)
                except ValueError:
                    return  # an invalid frame is the vocabulary check's finding, not this one's
                reason = frame_problem(frame)
                if reason:
                    found.append(Unsatisfiable(f"frame under {key}", reason, repr(item)[:160]))
                return
            if is_filter_key(key) and key not in ("any_of", "all_of") and not isinstance(item.get("type"), str):
                reason = filter_problem(item, object_class_of(key, parent))
                if reason:
                    found.append(Unsatisfiable(str(key), reason, repr(item)[:160]))
            for child_key, value in item.items():
                walk(value, child_key, item)
        elif isinstance(item, (list, tuple)):
            for entry in item:
                walk(entry, key, parent)
        elif hasattr(item, "params") and hasattr(item, "type"):
            walk(item.params, key)
            walk(getattr(item, "condition", None), "condition")

    walk(node)
    return found
