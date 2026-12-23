"""Subtype words as the Comprehensive Rules and Oracle text spell them: singular, plural, collective.

BUG-92: a captured word is never a subtype value. Every inflected form resolves through the subtype vocabulary
(`catalogue.subtype_vocabulary.SUBTYPES` plus `models.cards.creature_types.CREATURE_SUBTYPES`) by *generating* the
plural spellings of each vocabulary entry and looking the word up, never by stripping a suffix off the word: a strip
turns "mice" into "mice", "allies" into "allie", "oxen" into "oxen", "pegasi" into "pegasu". A word that resolves to
no vocabulary entry fails closed (``None``), and the same vocabulary backs `impossible_subtype_values`, the check
`AbilitySpec.validate` and the coverage gate apply to every subtype-valued param.

Pure data and string functions: no ``game/`` imports (the parser may not have any).
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional

from ...models.cards.creature_types import CREATURE_SUBTYPES
from .catalogue.subtype_vocabulary import SUBTYPES
from .target_slots import KIND_SLOT_KEYS, NESTED_KIND_SLOTS

#: Every subtype, lower case (RULE 205.3). `SUBTYPES` already holds nearly all of `CREATURE_SUBTYPES`; the union keeps
#: the two vocabularies from drifting apart.
#: Subtypes a hand-authored card names that neither the CR lists nor any cached card prints: "Penguin" (the Un-set card
#: Curse of the Fire Penguin, authored though absent from the card cache). Same standing as `vocabulary.UNSET_SUPERTYPES`.
UNSET_SUBTYPES: frozenset[str] = frozenset({"penguin"})
VOCABULARY: frozenset[str] = frozenset(SUBTYPES) | frozenset(CREATURE_SUBTYPES) | UNSET_SUBTYPES

#: RULE 205.3m collective terms: one word standing for several creature types. "Outlaw" is not itself a subtype
#: (no creature has it), so it expands to its members wherever a subtype is wanted; naming it as a subtype would
#: match nothing.
COLLECTIVE_TERMS: dict[str, tuple[str, ...]] = {
    "outlaw": ("assassin", "mercenary", "pirate", "rogue", "warlock"),
}

#: A param value that is not a literal subtype but a placeholder the binder resolves at run time ("of the chosen type").
PLACEHOLDER_PREFIX = "$"

#: Plurals that are no regular "+s/+es/ies/ves" form of the singular (RULE 205.3 spells them so in card text).
_IRREGULAR_PLURALS: dict[str, str] = {
    "mice": "mouse",
    "oxen": "ox",
    "cyclopes": "cyclops",
}
#: Vocabulary entries that are really a plural of another entry (the card cache prints an "Elves" subtype once), so
#: the plural reading wins.
_PLURAL_WINS_OVER_ENTRY: frozenset[str] = frozenset({"elves"})
_VOWELS = "aeiou"


def _regular_plurals(singular: str) -> Iterable[str]:
    """The plural spellings English (and the card pool) gives a vocabulary word, generated forward from the singular."""
    yield singular + "s"
    if singular.endswith(("s", "x", "z", "ch", "sh", "o")):
        yield singular + "es"
    if singular.endswith("y") and len(singular) > 1 and singular[-2] not in _VOWELS:
        yield singular[:-1] + "ies"
    if singular.endswith("fe"):
        yield singular[:-2] + "ves"
    elif singular.endswith("f"):
        yield singular[:-1] + "ves"
    if singular.endswith("us"):
        yield singular[:-2] + "i"


def _build_plural_map() -> dict[str, str]:
    plurals: dict[str, str] = {}
    for singular in sorted(VOCABULARY):
        for plural in _regular_plurals(singular):
            # An entry that is itself a vocabulary word ("plains") stays its own singular.
            if plural not in VOCABULARY or plural in _PLURAL_WINS_OVER_ENTRY:
                plurals.setdefault(plural, singular)
    for plural, singular in _IRREGULAR_PLURALS.items():
        if singular in VOCABULARY:
            plurals[plural] = singular
    return plurals


#: plural spelling -> singular vocabulary entry.
_PLURAL_TO_SINGULAR: dict[str, str] = _build_plural_map()


def singular_subtype(word: str) -> Optional[str]:
    """``word`` ("allies", "Mice", "oxen", "Pegasus", "fish") -> its lower-case singular subtype, or ``None``.

    A plural spelling is looked up first so "elves" is the Elf plural even though the vocabulary also lists the
    word as a printed subtype of its own; a collective term ("outlaws") is not a subtype and resolves to ``None``
    (use `subtype_set`)."""
    lowered = word.strip().lower()
    if collective_members(lowered) is not None:
        return None
    if lowered in _PLURAL_TO_SINGULAR:
        return _PLURAL_TO_SINGULAR[lowered]
    return lowered if lowered in VOCABULARY else None


def singularize_plural(word: str) -> str:
    """A plural type word -> its singular by a plain suffix strip ("goblins"->"goblin", "caves"->"cave"), with the
    "-ves" -> "-f" reading ("elves"->"elf", "wolves"->"wolf", "dwarves"->"dwarf") applied only when the "-f" word is a
    vocabulary entry (BUG-112: "caves" is Cave, RULE 205.3i, never the nonexistent "caf")."""
    if word.endswith("ves") and (word[:-3] + "f") in VOCABULARY:
        return word[:-3] + "f"
    if word.endswith("s"):
        return word[:-1]
    return word


def collective_members(word: str) -> Optional[tuple[str, ...]]:
    """RULE 205.3m: "outlaw"/"outlaws" -> its member creature types, or ``None`` for any other word."""
    lowered = word.strip().lower()
    return COLLECTIVE_TERMS.get(lowered) or COLLECTIVE_TERMS.get(lowered[:-1] if lowered.endswith("s") else lowered)


def subtype_set(word: str) -> Optional[tuple[str, ...]]:
    """The subtypes a word names: one for a (plural) subtype, its members for a collective term, ``None`` if neither."""
    members = collective_members(word)
    if members is not None:
        return members
    single = singular_subtype(word)
    return None if single is None else (single,)


#: The param keys whose value is a subtype word (or a list of them). Card types, supertypes and colours have their own keys.
SUBTYPE_PARAM_KEYS: frozenset[str] = frozenset({
    "subtype", "subtypes", "creature_type", "creature_types",
    "subtype_any", "without_subtype", "add_subtypes", "source_has_subtype",
    # ENG-70: the remaining keys the inventory found carrying only subtype words (a generic-named key such as
    # `qualifier`, `other_than` or a free phrase such as `reveal_from_hand` is left out: it is not subtype-only).
    "set_creature_types", "set_subtypes", "set_land_types", "subtypes_any",
    "excluded_subtypes", "controls_none_of_type", "behold", "behold_exile", "cycling_type",
    "previous_target_has_subtype", "only_token", "from_token",
})


#: The "is every creature type" marker `type_change.add_subtypes` carries (RULE 702.73a changeling); mirrors
#: `game.continuous.ALL_CREATURE_TYPES` (the parser may not import `game/`). It is no subtype, it stands for all of them.
ALL_CREATURE_TYPES_MARKER = "changeling"

#: RULE 205.2a card types: never a subtype value (a token's ``subtypes`` naming one is a defect). ENG-70: the conditions that
#: read a type-line word (a card type or a subtype) carry it under ``types``, not ``subtype``, so no kind is tolerated.
_CARD_TYPE_WORDS: frozenset[str] = frozenset({
    "artifact", "battle", "creature", "enchantment", "instant", "kindred", "land", "planeswalker", "sorcery",
})


#: Effect types whose ``subtypes`` DEFINE the subtypes of an object the card creates ("a 4/4 Windmill artifact creature
#: token"): the card text itself names them, so a token-only creature type outside the CR list (Windmill, Scrap,
#: Gorilla) cannot mismatch anything. Only a card-type word filed there ("Land" in "Forest Dryad Land creature token")
#: is a defect, since the token would not be that type.
_DEFINING_SUBTYPE_EFFECTS: frozenset[str] = frozenset({"create_token"})


def subtype_value_ok(value: Any, key: str = "subtype", kind: Optional[str] = None, defining: bool = False) -> bool:
    """Whether one subtype param value is a vocabulary subtype, a run-time placeholder or a documented marker."""
    if not isinstance(value, str):
        return False
    if value.startswith(PLACEHOLDER_PREFIX):
        return True
    lowered = value.strip().lower()
    if key == "add_subtypes" and lowered == ALL_CREATURE_TYPES_MARKER:
        return True
    if defining and key == "subtypes":
        # RULE 205.3: a defined token's creature type may be hyphenated ("Assembly-Worker").
        return lowered.replace("-", "").isalpha() and lowered not in _CARD_TYPE_WORDS
    return lowered in VOCABULARY


def impossible_subtype_values(node: Any) -> list[tuple[str, Any]]:
    """Every ``(key, value)`` under ``node`` whose key is a `SUBTYPE_PARAM_KEYS` entry and whose value names no subtype."""
    found: list[tuple[str, Any]] = []

    def walk(item: Any, defining: bool = False) -> None:
        if isinstance(item, dict):
            kind = item.get("kind") if isinstance(item.get("kind"), str) else None
            if isinstance(item.get("type"), str) and isinstance(item.get("params"), dict):
                walk(item["params"], item["type"] in _DEFINING_SUBTYPE_EFFECTS)
                walk(item.get("condition"))
                return
            for key, value in item.items():
                if key in KIND_SLOT_KEYS and isinstance(value, dict):
                    continue  # a target frame: closed by construction (`target_frames`), its subtype words are frame vocabulary
                if key in NESTED_KIND_SLOTS and isinstance(value, dict):
                    value = {k: v for k, v in value.items() if k != NESTED_KIND_SLOTS[key]}  # the nested frame: judged by `target_frames` alone
                if key in SUBTYPE_PARAM_KEYS:
                    for entry in value if isinstance(value, (list, tuple, set, frozenset)) else [value]:
                        if not subtype_value_ok(entry, key, kind, defining):
                            found.append((key, entry))
                else:
                    walk(value)
        elif isinstance(item, (list, tuple)):
            for entry in item:
                walk(entry)
        elif hasattr(item, "params") and hasattr(item, "type"):
            walk(item.params, item.type in _DEFINING_SUBTYPE_EFFECTS)
            walk(getattr(item, "condition", None))

    walk(node)
    return found


# --- protection qualities (RULE 702.16): a quality word is a colour, a card type, a creature type or a known form ----

#: Qualities `game.combat` judges by something other than a creature type: colour words and letters, the blanket forms,
#: the card-type plurals of `combat._CARD_TYPE_PROTECTIONS` and the type words of `combat._quality_matches_type`
#: (`tests/test_bug92_subtype_values.py` keeps both copies in step; the parser may not import `game/`).
_PROTECTION_FORM_WORDS: frozenset[str] = frozenset({
    "white", "blue", "black", "red", "green", "colorless", "all colors", "all colours", "each color", "each colour",
    "multicolored", "monocolored", "creatures", "everything", "each of your opponents", "all_colors",
    "artifacts", "enchantments", "planeswalkers", "lands", "instants", "sorceries", "battles",
    "kindred", "conspiracy", "dungeon", "phenomenon", "plane", "scheme", "vanguard",
    "w", "u", "b", "r", "g",
    "ring-bearers",  # RULE 701.54: `combat.RING_BEARER_QUALITY`, judged by the source's Ring-bearer designation
})
_PROTECTION_PREFIXES: tuple[str, ...] = (PLACEHOLDER_PREFIX, "name:", "mv:")
#: RULE 702.16a / 205.3m: "protection from non-Human creatures" (Spare from Evil) -- the creatures that lack a creature type; the quality
#: word is "non-<creature type> creatures", the type resolved through the vocabulary (`game.combat._quality_matches_type` reads it).
NEGATED_CREATURE_QUALITY_RE = re.compile(r"^non-(?P<word>[a-z]+) creatures$")


def negated_creature_quality_types(quality: str) -> Optional[tuple[str, ...]]:
    """The creature types a "non-<type> creatures" protection quality excludes, or ``None`` when it is not that form."""
    m = NEGATED_CREATURE_QUALITY_RE.fullmatch(quality.strip().lower())
    return subtype_set(m.group("word")) if m is not None else None


def protection_quality_ok(quality: Any) -> bool:
    """Whether one "protection from <quality>" word is one the engine can judge: a colour, card type, known form, or
    a creature type resolved through the vocabulary ("elves", "wolves"); anything else is a clause nothing enforces."""
    if not isinstance(quality, str):
        return False
    lowered = quality.strip().lower()
    if lowered in _PROTECTION_FORM_WORDS or lowered.startswith(_PROTECTION_PREFIXES):
        return True
    if negated_creature_quality_types(lowered) is not None:
        return True
    return subtype_set(lowered) is not None


def impossible_protection_qualities(node: Any, keyword: Optional[dict] = None) -> list[tuple[str, Any]]:
    """Every ``("protections", quality)`` under ``node`` (a ``protections`` list) and the quality of a protection
    keyword spec that `protection_quality_ok` refuses; a protection keyword naming no quality at all is refused too."""
    found: list[tuple[str, Any]] = []

    def walk(item: Any) -> None:
        if isinstance(item, dict):
            for key, value in item.items():
                if key == "protections" and isinstance(value, (list, tuple)):
                    found.extend(("protections", q) for q in value if not protection_quality_ok(q))
                else:
                    walk(value)
        elif isinstance(item, (list, tuple)):
            for entry in item:
                walk(entry)
        elif hasattr(item, "params"):
            walk(item.params)

    walk(node)
    if keyword and keyword.get("name") == "protection":
        quality = keyword.get("quality")
        parts = str(quality).lower().split(" and from ") if quality else [None]
        found.extend(("protection", q) for q in parts if not protection_quality_ok(q))
    return found
