"""ENG-70 (S0b, §9 rule 3): the closed value vocabularies every categorical spec param draws from.

BUG-92 built the subtype half (`subtype_forms`); this module generalizes it. One registry maps a categorical param
**key** to the vocabulary its values must resolve through: card types and supertypes (RULE 205.2, 205.4), colors
(RULE 105), RULE 702 keyword slugs, zones (RULE 400.1), counter kinds (RULE 122.1; pool-generated), player scopes
and the ``$chosen_*`` sentinels. `vocabulary_violations`
walks a spec's params and returns every ``(key, value)`` outside its vocabulary; `AbilitySpec.validate` raises on
one and the coverage gate leaves the clause unclaimed, so a card is never MODELED through a filter value nothing
can judge (a captured grammar word, a duration glued onto a keyword, a misspelt type).

Values resolve through a vocabulary or fail closed; a value is never repaired by stripping a suffix. The only
morphology here is a grammar *form* the registry names (a ``non`` prefix on a type word, an ``_or_`` join of
vocabulary words, the ``<type>walk`` landwalk family) whose every part is looked up.

Not categorical (open by design, so not registered): token names, card names, free text, costs, amounts, selectors and
engine-reference words (``recipient``, ``payer``, ...).  The placement enumerations (``destination``, ``chosen_fate``, ...)
that mix zones with verbs were left open here and closed by ENG-72 M3c (`placements`, registered below).  The inventory is
in ``Done_Backend.md`` (ENG-70).

Pure data and string functions: no ``game/`` imports (the parser may not have any); the engine imports from here.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Iterable, Optional

from .catalogue.counter_vocabulary import COUNTER_KINDS
from .catalogue.counters import KEYWORD_COUNTER_KINDS
from .catalogue.keywords import ALIAS_SLUGS, KEYWORDS, keyword_slug
from .placements import PLACEMENT_KEY_WORDS, PLACEMENT_KEYS
from .subtype_forms import VOCABULARY as SUBTYPE_VOCABULARY, protection_quality_ok
from .target_slots import KIND_SLOT_KEYS, NESTED_KIND_SLOTS
from .type_key_words import TYPE_KEY_WORDS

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
#: RULE 122.1: a power/toughness counter is written "+N/+N" (any signed pair; the pool prints +1/+2, -2/-1, ...).
_PT_COUNTER_RE = re.compile(r"[+-]\d+/[+-]\d+")
#: "Any kind of counter" as the engine reads it: ``"*"`` (`effect_amounts.ANY_COUNTER_KIND`, `costs.REMOVE_COUNTERS_ANY_KIND`)
#: and ``"all"`` (the `continuous` counter-replacement scan, "if one or more counters of any kind would be put").
ANY_COUNTER_KIND_MARKERS: frozenset[str] = frozenset({"*", "all"})
#: RULE 717.2b: a Class level is a designation stored beside the counters (`game.counter_kinds.COUNTER_DESIGNATIONS`);
#: `level_counter` names it for "level up" style amounts.
COUNTER_DESIGNATION_NAMES: frozenset[str] = frozenset({"class_level"})
#: Bookkeeping counters a hand-authored card keeps on itself that no card prints as a counter (so the pool-derived
#: list cannot hold them): Frodo, Sauron's Bane's three-stage ability gate (its module documents it as a stage marker).
ENGINE_BOOKKEEPING_COUNTERS: frozenset[str] = frozenset({"frodo_stage"})

#: Player-scope words (ENG-70, decision c): the one closed union every player/scope-valued param key draws from. Each
#: key accepts its own subset of these (ENG-71 frames carry the per-key domains); `tests/test_eng70_vocabulary.py`
#: pins every word to a literal the engine's resolvers read. The union also holds the few non-player words the
#: shared ``scope`` / ``relation`` keys carry (a spell class, "combat", "more"/"fewer"), since those keys are one
#: spelling in the specs.
PLAYER_SCOPES: frozenset[str] = frozenset({
    # RULE 102: you / your opponents / each player, spelt every way the resolvers read them.
    "you", "not_you", "opponent", "opponents", "any_opponents", "each_opponent", "each_other_player", "each_player",
    "players", "player", "target", "target_player", "target_opponent", "target_controller", "any", "all", "self",
    "controller", "owner", "chooser", "subject", "you_control", "starting_with_you", "active_player",
    # Event / iteration references.
    "event_player", "defending", "defending_player", "defending_players", "player_or_planeswalker", "facing", "source_controller",
    "previous_controller", "previous_target_controller", "iteration_item_controller", "trigger_subject_controller",
    "enchanted", "host", "chosen", "chosen_player", "attached_permanent", "event_controller",
    "attacked_by_source_this_turn",
    # Non-player words of the shared `scope` / `relation` keys.
    "activation", "keyword_cost", "combat", "turn", "token", "creature", "permanent", "source", "creature_spells",
    "creature_spells_you_control", "subtype_spells", "subtype_spells_you_control", "instant_sorcery_spells_you_control", "more", "fewer",
    "all_spells", "artifacts_and_creatures_you_control", "color_spells_you_control",
    "creature_or_enchantment_spells_you_control", "noncreature_spells_you_control",
    # PAR-336 M3: `graveyard_redirect` scope, a card of another owner that the redirecting permanent's controller did not control.
    "opponent_uncontrolled",
})

#: Effect types whose ``kind`` param names a counter kind.  ``kind`` also names a condition kind or an amount kind in
#: other nodes, so it is checked by parent path only (the inventory showed 0 non-counter values under these).
COUNTER_KIND_EFFECT_TYPES: frozenset[str] = frozenset({
    "add_counters", "add_counters_up_to_capped", "add_player_counters", "remove_counters", "double_counters",
    "double_counters_on_target", "enters_with_counters_count", "extra_etb_counter", "move_counters",
    "move_group_counters", "counter_recipients_action", "damage_to_counters", "destroy_remove_counters",
    "lose_all_player_counters", "transfer_event_counters",
})
#: Param keys whose dict (or list of dicts) entries carry a counter ``kind``.
COUNTER_KIND_PARENT_KEYS: frozenset[str] = frozenset({
    "extra_counters", "kind_options", "counter_choices_on_return", "typed_entry_counters", "event_counter_gate",
    "source_counter_reaches",
})
#: ENG-71 M4 (ENG-70 residue): ``kind`` is ambiguous under the keys ``filter``, ``selector``, ``power_count``,
#: ``toughness_count``, ``terms``, ``options`` and ``amount_from_count_selector`` (a condition kind, an amount kind, a
#: filter kind elsewhere), so the context is read off the node instead of the parent key:
#:  * a dict carrying ``counters_on`` ("the number of <kind> counters on <what>", `continuous._counters_on_source`) is a
#:    counter amount, whatever key holds it (``selector``, ``power_count``, ``toughness_count``, ``terms``,
#:    ``amount_from_count_selector``);
#:  * the ``filter`` of a trigger whose ``event`` is a counter event names the counter kind that event is about;
#:  * the ``options`` entries of a ``choose_enter_counter`` effect are counter choices.
COUNTER_AMOUNT_MARKER = "counters_on"
COUNTER_TRIGGER_EVENTS: frozenset[str] = frozenset({"COUNTER", "COUNTER_REMOVED", "COUNTERS_REMOVED", "COUNTERS_PLACED"})
COUNTER_KIND_ENTRY_PARAMS: dict[str, tuple[str, ...]] = {"choose_enter_counter": ("options",)}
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


def counter_kind_ok(value: Any) -> bool:
    """RULE 122.1: a counter kind is a pool/CR word, a signed P/T pair, a keyword counter (RULE 122.1b), an any-kind
    marker or a Class designation; never repaired (no plural stripping, no case folding beyond lower-casing)."""
    if isinstance(value, (bool, int, float)):  # a flag or a count riding the same key (``mana_per_source_counter: 1``)
        return True
    if not isinstance(value, str):
        return False
    lowered = value.strip().lower()
    return (
        lowered in COUNTER_KINDS or lowered in KEYWORD_COUNTER_KINDS or lowered in ANY_COUNTER_KIND_MARKERS
        or lowered in COUNTER_DESIGNATION_NAMES or lowered in ENGINE_BOOKKEEPING_COUNTERS or _PT_COUNTER_RE.fullmatch(lowered) is not None
    )


def player_scope_ok(value: Any) -> bool:
    """A scope word from the union; a bare bool is the key used as a flag (``players: True``), not a scope value."""
    return isinstance(value, bool) or (isinstance(value, str) and value in PLAYER_SCOPES)


def _scope_check(words: frozenset[str]) -> Callable[[Any], bool]:
    """The check of one player-scope key: a bool flag, or a word from that key's own subset (`PLAYER_SCOPE_SUBSETS`)."""
    return lambda value: isinstance(value, bool) or (isinstance(value, str) and value in words)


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

#: Keys whose string values are counter kinds in every context (inventory: 0 values outside the vocabulary).
COUNTER_KEYS: frozenset[str] = frozenset({
    "counter", "counter_kind", "has_counter_kind", "without_counter_kind", "level_counter", "max_mana_value_counter",
    "enters_with_counter", "requires_counter", "amount_per_counter", "counter_for_phased", "counter_on_regeneration",
    "remove_counter_kind_for_x", "mana_per_source_counter", "counter_placed_by_you_this_turn",
    "per_recipient_controller_counter",
})
#: Player-scope keys and the words each accepts (ENG-71 M4, ENG-70 residue): a subset of `PLAYER_SCOPES` per key, the words its
#: consumers handle (read off the consumer code, listed per key) united with the words the MODELED pool and the hand-authored
#: catalogue emit under it, so no card is narrowed out.  A word outside the key's subset fails closed (the clause stays
#: unclaimed); `tests/test_eng70_vocabulary.py` pins every subset to `PLAYER_SCOPES` and every word to a key.
PLAYER_SCOPE_SUBSETS: dict[str, frozenset[str]] = {
    # acting: optional (`acting="chooser"`, composition.OptionalEffect) and trigger_subject_referent (`controller`/`event_player`/`active_player`)
    "acting": frozenset({"active_player", "chooser", "controller", "event_player"}),
    # as: `effect_operands.REFERENT_DERIVATIONS`
    "as": frozenset({"controller", "host", "owner", "self"}),
    "caster_relation": frozenset({"opponent", "you"}),
    # chooser: return_from_graveyard, sacrifice, owner_puts_on_top_or_bottom, separate_piles, the search `opponent_split` (target) and a trigger `chooser`
    "chooser": frozenset({
        "chosen_player", "controller", "opponent", "owner", "target", "trigger_subject_controller", "you"
    }),
    "controller": frozenset({
        "any", "enchanted", "not_you", "opponent", "opponents", "source_controller", "target", "you"
    }),
    # creators: `CreateTokenEffect._CREATORS` (the engine-only `trigger_attacking_player` is not a parser value)
    "creators": frozenset({
        "chosen_player", "each_opponent", "each_player", "iteration_item_controller",
        "previous_target_controller", "source_controller", "target", "trigger_subject_controller", "you"
    }),
    # defender_scope: `continuous` attack-tax / attack-ban scans
    "defender_scope": frozenset({"player", "player_or_planeswalker"}),
    # digger: `DigUntilEffect.apply`
    "digger": frozenset({
        "controller", "each_opponent", "event_player", "facing", "iteration_item_controller",
        "previous_target_controller"
    }),
    "divider": frozenset({"opponent", "you"}),
    # group_player: `GROUP_SCOPE_PLAYERS`, `DealDamageEffect`'s `previous_controller` / `player_or_planeswalker` and
    # `TapEffect`'s `chosen` (the former `selector_player`, merged in ENG-71 M4: same role, same words, same reading)
    "group_player": frozenset({
        "chosen", "defending", "event_player", "opponent", "player", "player_or_planeswalker", "previous_controller"
    }),
    "holder": frozenset({"subject", "you_control"}),
    "owner": frozenset({"not_you", "you"}),
    "owners": frozenset({"active_player", "defending_players", "each_opponent", "each_player", "target_player", "you"}),
    # payer: `PayCostThenEffect` and the keyword-cost reduction scan (`you` / `opponents` / `any`)
    "payer": frozenset({
        "any", "attached_permanent", "controller", "defending_player", "event_controller", "event_player",
        "opponents", "previous_target_controller", "target", "target_controller",
        "trigger_subject_controller", "you"
    }),
    # per_player: `targeting.PER_PLAYER_SCOPES`
    "per_player": frozenset({"any_opponents", "opponents", "players"}),
    "player_role": frozenset({"controller", "owner"}),
    # player_selector: `ChooseObjectsEffect` / `ExileTopOfLibraryEffect` / `LandOrFreeCastEffect`
    "player_selector": frozenset({
        "active_player", "controller", "defending_player", "each_opponent", "each_player", "target"
    }),
    # players: `for_each` over, `return_from_graveyard`, `lose_game`, the count/selector `players`
    "players": frozenset({
        "attacked_by_source_this_turn", "defending_player", "each_opponent", "each_other_player",
        "each_player", "opponents", "players", "you"
    }),
    # pool_player_selector: `ChooseObjectsEffect`
    "pool_player_selector": frozenset({"all", "chooser", "defending_player"}),
    "recipient_relation": frozenset({"opponent", "you"}),
    "relation": frozenset({"fewer", "more", "opponent", "you"}),
    # scope: the many per-type consumers; `grant_cant_be_countered` reads the spell scopes (`stack_interaction_mixin._is_cant_be_countered`)
    "scope": frozenset({
        "activation", "active_player", "all", "all_spells", "any", "artifacts_and_creatures_you_control",
        "color_spells_you_control", "combat", "controller", "creature",
        "creature_or_enchantment_spells_you_control", "creature_spells", "creature_spells_you_control",
        "each_opponent", "each_player", "enchanted", "event_player", "instant_sorcery_spells_you_control",
        "keyword_cost", "noncreature_spells_you_control", "not_you", "opponent", "opponent_uncontrolled", "opponents",
        "permanent",
        "self", "source", "starting_with_you", "subtype_spells", "subtype_spells_you_control", "target",
        "target_opponent", "token", "turn", "you"
    }),
    "separator": frozenset({"opponent", "owner", "you"}),
    # whose: `_reveal_whose_player` and `RevealTopEffect` (`each_player`)
    "whose": frozenset({"defending_player", "each_player", "target", "you"}),
}
PLAYER_SCOPE_KEYS: frozenset[str] = frozenset(PLAYER_SCOPE_SUBSETS)

def _placement_check(words: frozenset[str]) -> Callable[[Any], bool]:
    """The check of one placement key (ENG-72 M3c): a word of that key's own set in `placements.PLACEMENT_KEY_WORDS`."""
    return lambda value: isinstance(value, str) and value in words


#: ENG-73 M5: the closed set of ``attach_kind`` (a cost's attach-ability kind, `ActivatedAbility.attach_kind`, the
#: `activation_cost_reduction` scope).  RULE 702.6 (equip), 702.67 (fortify), 702.151 (reconfigure): the three attach
#: keywords whose printed cost is a sorcery-speed activated ability.  Any other word fails closed.
ATTACH_KINDS: frozenset[str] = frozenset({"equip", "fortify", "reconfigure"})


def attach_kind_ok(value: Any) -> bool:
    return isinstance(value, str) and value in ATTACH_KINDS


KEY_CHECKS: dict[str, Callable[[Any], bool]] = {
    "attach_kind": attach_kind_ok,
    **{key: _placement_check(PLACEMENT_KEY_WORDS[key]) for key in PLACEMENT_KEYS},
    **{key: counter_kind_ok for key in COUNTER_KEYS},
    **{key: _scope_check(words) for key, words in PLAYER_SCOPE_SUBSETS.items()},
    **{key: card_type_ok for key in CARD_TYPE_KEYS},
    **{key: type_line_word_ok for key in TYPE_LINE_KEYS - CARD_TYPE_KEYS},
    **{key: color_ok for key in COLOR_KEYS},
    **{key: keyword_slug_ok for key in KEYWORD_KEYS},
    **{key: zone_ok for key in ZONE_KEYS},
}


def _entries(value: Any) -> Iterable[Any]:
    return value if isinstance(value, (list, tuple, set, frozenset)) else [value]


def _counter_kind_violations(kind: Any) -> list[tuple[str, Any]]:
    return [("kind", entry) for entry in _entries(kind) if isinstance(entry, str) and not counter_kind_ok(entry)]


def _entry_kind_violations(effect_type: str, params: dict[str, Any]) -> list[tuple[str, Any]]:
    """The counter ``kind`` of every dict entry under the params `COUNTER_KIND_ENTRY_PARAMS` names for ``effect_type``."""
    return [
        violation
        for param in COUNTER_KIND_ENTRY_PARAMS[effect_type]
        for entry in _entries(params.get(param)) if isinstance(entry, dict)
        for violation in _counter_kind_violations(entry.get("kind"))
    ]


def _pair_violation(context: Optional[str], key: str, entry: Any) -> bool:
    """ENG-74 M1: whether ``entry`` is outside the words the ``(context, key)`` pair carries (`type_key_words`); a pair
    with no row is judged by the key's own check alone."""
    words = TYPE_KEY_WORDS.get((context, key)) if context is not None else None
    if words is None or not isinstance(entry, str):
        return False
    return (keyword_slug(entry.strip().lower()) if key in KEYWORD_KEYS else entry) not in words


def vocabulary_violations(node: Any) -> list[tuple[str, Any]]:
    """Every ``(key, value)`` under ``node`` whose key is registered in `KEY_CHECKS` and whose value is outside its
    vocabulary, plus every ``$chosen_*`` string that is no registered sentinel, plus (ENG-74 M1) every value outside the
    narrower words its ``(effect type or parent param, key)`` pair carries (`type_key_words.TYPE_KEY_WORDS`)."""
    found: list[tuple[str, Any]] = []

    def walk(item: Any, context: Optional[str] = None) -> None:
        if isinstance(item, dict):
            if COUNTER_AMOUNT_MARKER in item:
                found.extend(_counter_kind_violations(item.get("kind")))
            node_type = item.get("type") if isinstance(item.get("params"), dict) else None
            for key, value in item.items():
                if key in KIND_SLOT_KEYS and isinstance(value, dict):
                    continue  # a target frame: judged by `target_frames` alone, its scope / zone words are frame vocabulary
                if key in NESTED_KIND_SLOTS and isinstance(value, dict):
                    value = {k: v for k, v in value.items() if k != NESTED_KIND_SLOTS[key]}  # the nested frame: judged by `target_frames` alone
                # The context of the dict that `key` holds: an effect node's params belong to its type, any other nested dict
                # to the param key it sits under.
                child_context = node_type if key == "params" and isinstance(node_type, str) else f"@{key}"
                if key in COUNTER_KIND_PARENT_KEYS:
                    for entry in _entries(value):
                        if isinstance(entry, dict):
                            found.extend(_counter_kind_violations(entry.get("kind")))
                elif key == "filter" and isinstance(value, dict) and isinstance(item.get("event"), str) and item["event"] in COUNTER_TRIGGER_EVENTS:
                    found.extend(_counter_kind_violations(value.get("kind")))
                elif key == "type" and isinstance(value, str) and value in COUNTER_KIND_ENTRY_PARAMS and isinstance(item.get("params"), dict):
                    found.extend(_entry_kind_violations(value, item["params"]))
                elif key == "type" and isinstance(value, str) and value in COUNTER_KIND_EFFECT_TYPES and isinstance(item.get("params"), dict):
                    found.extend(_counter_kind_violations(item["params"].get("kind")))
                check = KEY_CHECKS.get(key) if isinstance(key, str) else None
                if check is None:
                    walk(value, child_context)
                    continue
                for entry in _entries(value):
                    if entry is None:  # an unset optional param, not a value
                        continue
                    if isinstance(entry, (dict, list, tuple)) or hasattr(entry, "params"):
                        walk(entry, child_context)
                    elif not check(entry) or _pair_violation(context, key, entry):
                        found.append((key, entry))
        elif isinstance(item, (list, tuple)):
            for entry in item:
                walk(entry, context)
        elif isinstance(item, str):
            if item.startswith(CHOSEN_PREFIX) and item not in CHOSEN_SENTINELS:
                found.append((CHOSEN_PREFIX, item))
        elif hasattr(item, "params") and hasattr(item, "type"):
            if isinstance(item.type, str) and item.type in COUNTER_KIND_EFFECT_TYPES:
                found.extend(_counter_kind_violations(item.params.get("kind")))
            if isinstance(item.type, str) and item.type in COUNTER_KIND_ENTRY_PARAMS:
                found.extend(_entry_kind_violations(item.type, item.params))
            walk(item.params, item.type if isinstance(item.type, str) else None)
            walk(getattr(item, "condition", None), "@condition")

    walk(node)
    return found
