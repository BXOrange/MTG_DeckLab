"""ENG-70 (S0b, §9 rule 3): the closed value vocabularies every categorical spec param draws from.

BUG-92 built the subtype half (`subtype_forms`); this module generalizes it. One registry maps a categorical param
**key** to the vocabulary its values must resolve through: card types and supertypes (RULE 205.2, 205.4), colors
(RULE 105), RULE 702 keyword slugs, zones (RULE 400.1) and the ``$chosen_*`` sentinels. `vocabulary_violations`
walks a spec's params and returns every ``(key, value)`` outside its vocabulary; `AbilitySpec.validate` raises on
one and the coverage gate leaves the clause unclaimed, so a card is never MODELED through a filter value nothing
can judge (a captured grammar word, a duration glued onto a keyword, a misspelt type).

Values resolve through a vocabulary or fail closed; a value is never repaired by stripping a suffix. The only
morphology here is a grammar *form* the registry names (a ``non`` prefix on a type word, an ``_or_`` join of
vocabulary words, the ``<type>walk`` landwalk family) whose every part is looked up.

Not categorical (open by design, so not registered): token names, card names, free text, costs, amounts, selectors,
engine-reference words (``recipient``, ``payer``, ...), and the placement/action enumerations (``destination``,
``chosen_fate``, ...) that mix zones with verbs. The inventory is in ``docs/implementation-state/workingOn.md``
(ENG-70) while the ticket is open and in ``Done_Backend.md`` after.

Pure data and string functions: no ``game/`` imports (the parser may not have any); the engine imports from here.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable

from .catalogue.keywords import ALIAS_SLUGS, KEYWORDS, keyword_slug
from .subtype_forms import VOCABULARY as SUBTYPE_VOCABULARY, protection_quality_ok

#: RULE 205.2a: every card type.
CARD_TYPES: frozenset[str] = frozenset({
    "artifact", "battle", "conspiracy", "creature", "dungeon", "enchantment", "instant", "kindred", "land",
    "phenomenon", "plane", "planeswalker", "scheme", "sorcery", "vanguard",
})
#: RULE 205.4a: every supertype ...
CR_SUPERTYPES: frozenset[str] = frozenset({"basic", "legendary", "ongoing", "snow", "world"})
#: ... plus "host", the Unfinity supertype of an Augment's host creature: outside the Comprehensive Rules (they omit
#: the Un-sets) but printed in the card pool and modelled by `catalogue/fight_sequences` (`is_supertype` conditions).
UNSET_SUPERTYPES: frozenset[str] = frozenset({"host"})
SUPERTYPES: frozenset[str] = CR_SUPERTYPES | UNSET_SUPERTYPES
#: Class words filters name besides a printed type: RULE 110.1 "permanent" (a card or token on the battlefield) and
#: RULE 700.6 "historic" (an artifact, a legendary or a Saga).
TYPE_CLASS_WORDS: frozenset[str] = frozenset({"permanent", "historic"})
#: RULE 205.1: a type line also carries subtypes, so a *type-line word* key (the engine matches the word against the
#: whole type line) may name one as well.
TYPE_LINE_WORDS: frozenset[str] = CARD_TYPES | SUPERTYPES | TYPE_CLASS_WORDS | SUBTYPE_VOCABULARY

#: RULE 105.1: the five colors; RULE 105.2 the color-count classes; the colorless symbol.
COLOR_WORDS: frozenset[str] = frozenset({"white", "blue", "black", "red", "green"})
COLOR_LETTERS: frozenset[str] = frozenset({"w", "u", "b", "r", "g"})
COLOR_CLASS_WORDS: frozenset[str] = frozenset({"colorless", "c", "multicolored", "monocolored"})
#: "any color" as the binder reads it (a mana-colour choice, `add_colors`): a marker, not a color.
ANY_COLOR_MARKER = "any"
COLORS: frozenset[str] = COLOR_WORDS | COLOR_LETTERS | COLOR_CLASS_WORDS | {ANY_COLOR_MARKER}

#: RULE 400.1: the zones.
ZONES: frozenset[str] = frozenset({"library", "hand", "battlefield", "graveyard", "stack", "exile", "command"})

#: PAR-203 / PAR-298 (RULE 608.2d): the run-time placeholders a clause carries where a later choice names the value.
#: Each is stamped by a ``choose_for_source`` effect (`composition._build`); the value is the vocabulary family it
#: stands for, so a sentinel is only legal under a key of that family.
CHOSEN_SENTINELS: dict[str, str] = {
    "$chosen_type": "subtype",
    "$chosen_land_type": "subtype",
    "$chosen_color": "color",
    "$chosen_colors": "color",
    "$chosen_card_type": "card_type",
    "$chosen_name": "name",
    "$chosen_parity": "parity",
}
CHOSEN_PREFIX = "$chosen"

#: Engine ability flags a ``grant_keyword`` / ``pump`` ``keywords`` list may carry besides a RULE 702 slug: the
#: combat/continuous flags `combat.has` and `continuous` read by slug (`tests/test_eng70_vocabulary.py` pins each to a
#: literal in ``game/``; the parser may not import it). Not rules keywords; they stand for "can't block" style text.
ENGINE_FLAG_SLUGS: frozenset[str] = frozenset({
    "cant_block", "cant_attack", "cant_be_blocked", "attacks_if_able", "must_be_blocked", "all_must_block",
    "cant_crew", "cant_be_beamed_up", "must_be_blocked_by_exactly_one", "cant_become_suspected",
    "hexproof_from_instants", "hexproof_from_own_colors", "untargetable_by_opponent_artifact_abilities",
})
#: Keyword names outside RULE 702 that the engine still reads: "augment" (Unfinity; the CR omits the Un-sets, see
#: `UNSET_SUPERTYPES`) and "unlock", the RULE 709.5e / 116.2m special action whose cost a ``cost_reduction`` names
#: through `keyword` (`game.rules.rooms_mixin.UNLOCK`).
EXTRA_KEYWORD_NAMES: frozenset[str] = frozenset({"augment", "unlock"})
#: RULE 702.14a: landwalk is "<type>walk"; the qualifier words besides a land subtype (a supertype or card type).
LANDWALK_SUFFIX = "walk"
LANDWALK_QUALIFIERS: frozenset[str] = frozenset({"nonbasic", "artifact", "legendary", "snow", "basic"})
_NON_PREFIX = "non"
_OR_JOIN = "_or_"
_AND_JOIN = "_and_"
_PROTECTION_PREFIX = "protection from "
_PROTECTION_JOIN = " and from "


# --- value checks -------------------------------------------------------------------------------------------------------

def _is_sentinel_ok(value: str, family: str) -> bool:
    """A ``$chosen_*`` placeholder is legal under a key of the family it stands for; any other ``$name`` is an
    amount/reference placeholder (``$n``, ``$paid``) that belongs to no categorical key."""
    return value.startswith(CHOSEN_PREFIX) and CHOSEN_SENTINELS.get(value) == family


def _type_word_ok(word: str, allowed: frozenset[str]) -> bool:
    return word in allowed or (word.startswith(_NON_PREFIX) and word[len(_NON_PREFIX):] in allowed)


def type_phrase_ok(value: str, allowed: frozenset[str]) -> bool:
    """A filter type phrase: a vocabulary word, a ``non<word>``, or an ``_or_`` / ``_and_`` / ``_`` join of them
    ("instant_or_sorcery", "nonland_permanent", "artifact_creature"); every part is looked up."""
    lowered = value.strip().lower()
    if not lowered:
        return False
    for alternative in lowered.replace(_AND_JOIN, _OR_JOIN).split(_OR_JOIN):
        parts = [part for part in alternative.split("_") if part]
        if not parts or not all(_type_word_ok(part, allowed) for part in parts):
            return False
    return True


def card_type_ok(value: Any) -> bool:
    return isinstance(value, str) and (
        _is_sentinel_ok(value, "card_type") or type_phrase_ok(value, CARD_TYPES | SUPERTYPES | TYPE_CLASS_WORDS)
    )


def type_line_word_ok(value: Any) -> bool:
    return isinstance(value, str) and (
        _is_sentinel_ok(value, "card_type") or _is_sentinel_ok(value, "subtype") or type_phrase_ok(value, TYPE_LINE_WORDS)
    )


def color_ok(value: Any) -> bool:
    return isinstance(value, str) and (_is_sentinel_ok(value, "color") or value.strip().lower() in COLORS)


def zone_ok(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower() in ZONES


def keyword_slug_ok(value: Any) -> bool:
    """RULE 702: a keyword name in any spelling the specs carry ("first_strike", "First Strike", "first-strike") is a
    catalogue slug or alias, an engine flag, a ``<type>walk`` landwalk, a "protection from <quality>" the engine can
    judge, or an ``_or_`` join of these ("first_strike_or_swampwalk")."""
    if not isinstance(value, str):
        return False
    lowered = value.strip().lower()
    if lowered.startswith(_PROTECTION_PREFIX):
        return all(protection_quality_ok(q) for q in lowered[len(_PROTECTION_PREFIX):].split(_PROTECTION_JOIN))
    slug = keyword_slug(lowered)
    if slug in KEYWORDS or slug in ALIAS_SLUGS or slug in ENGINE_FLAG_SLUGS or slug in EXTRA_KEYWORD_NAMES:
        return True
    if slug.endswith(LANDWALK_SUFFIX):
        stem = slug[: -len(LANDWALK_SUFFIX)].removesuffix("_land").strip("_")
        if stem in LANDWALK_QUALIFIERS or stem in SUBTYPE_VOCABULARY:
            return True
    # A parameterised keyword spelt with its number ("Crew 3"): the stem is a catalogue slug, the tail an integer.
    stem, _, tail = slug.rpartition("_")
    if tail.isdigit() and stem in KEYWORDS:
        return True
    return _OR_JOIN in slug and all(keyword_slug_ok(part) for part in slug.split(_OR_JOIN))


# --- the key registry ---------------------------------------------------------------------------------------------------

#: param key -> the check its values (or list entries) must pass. A key is registered only when the inventory shows
#: one vocabulary under it in every context it occurs (`workingOn.md` ENG-70 table; the full-cache invariant test
#: keeps it honest). A key absent here is open, or is a subtype key (`subtype_forms.SUBTYPE_PARAM_KEYS`).
CARD_TYPE_KEYS: frozenset[str] = frozenset({
    "card_type", "card_type_any", "card_type_all", "without_card_type", "without_card_types", "add_types",
    "set_types", "remove_types", "left_graveyard_types", "this_way_type", "milled_card_type", "only_types",
    "tapped_if_types", "subject_type", "spell_card_types",
})
#: Type-line word keys: the engine matches the word against the object's whole type line (subtypes included).
TYPE_LINE_KEYS: frozenset[str] = frozenset({"types", "card_types", "keep_types", "spell_type", "spell_types", "without_type"})
COLOR_KEYS: frozenset[str] = frozenset({
    "colors", "color", "color_any", "without_color", "set_colors", "cast_of_all_colors", "resolve_if_color",
    "any_color_choices", "non_color", "exile_hand_card_color", "add_colors", "spell_color", "spell_colors",
})
KEYWORD_KEYS: frozenset[str] = frozenset({
    "keywords", "keyword", "without_keyword", "removed_keywords", "keyword_options", "has_keyword", "add_keywords",
    "ability_keyword", "ability_keyword_in", "keyword_any", "extra_temp_keywords", "hit_grant_keywords",
    "spell_has_keyword",
})
ZONE_KEYS: frozenset[str] = frozenset({
    "zone", "zones", "from_zone", "to_zone", "to_zone_not", "from_zone_not", "pool_zones", "spell_cast_from",
    "grant_zone", "previous_zone",
})

KEY_CHECKS: dict[str, Callable[[Any], bool]] = {
    **{key: card_type_ok for key in CARD_TYPE_KEYS},
    **{key: type_line_word_ok for key in TYPE_LINE_KEYS - CARD_TYPE_KEYS},
    **{key: color_ok for key in COLOR_KEYS},
    **{key: keyword_slug_ok for key in KEYWORD_KEYS},
    **{key: zone_ok for key in ZONE_KEYS},
}


def _entries(value: Any) -> Iterable[Any]:
    return value if isinstance(value, (list, tuple, set, frozenset)) else [value]


def vocabulary_violations(node: Any) -> list[tuple[str, Any]]:
    """Every ``(key, value)`` under ``node`` whose key is registered in `KEY_CHECKS` and whose value is outside its
    vocabulary, plus every ``$chosen_*`` string that is no registered sentinel."""
    found: list[tuple[str, Any]] = []

    def walk(item: Any) -> None:
        if isinstance(item, dict):
            for key, value in item.items():
                check = KEY_CHECKS.get(key) if isinstance(key, str) else None
                if check is None:
                    walk(value)
                    continue
                for entry in _entries(value):
                    if entry is None:  # an unset optional param, not a value
                        continue
                    if isinstance(entry, (dict, list, tuple)) or hasattr(entry, "params"):
                        walk(entry)
                    elif not check(entry):
                        found.append((key, entry))
        elif isinstance(item, (list, tuple)):
            for entry in item:
                walk(entry)
        elif isinstance(item, str):
            if item.startswith(CHOSEN_PREFIX) and item not in CHOSEN_SENTINELS:
                found.append((CHOSEN_PREFIX, item))
        elif hasattr(item, "params") and hasattr(item, "type"):
            walk(item.params)
            walk(getattr(item, "condition", None))

    walk(node)
    return found
