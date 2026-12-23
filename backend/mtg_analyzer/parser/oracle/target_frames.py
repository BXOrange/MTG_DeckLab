"""ENG-72 (S0b part 3, section 9 rule 4): target frames, the structured form of a target requirement (pure data).

A *frame* says what a requirement may name instead of how the kind string spells it: **where** (zone), **what** (object
class and card types, subtypes, supertypes, state), **whose** (controller / owner scope) and **which qualifiers the
requirement honours** (colour, mana value, an object filter, ...).  A requirement is a union of *pools*, each pool one
object class in one zone::

    Frame(pools=(Pool(object="permanent", zone="battlefield", terms=(Term(types=("artifact", "enchantment")),),
                      scope="not_you"),))                       # "target artifact or enchantment you don't control"

``Pool.terms`` is a disjunction of `Term`s (an empty tuple is every object of the class); a `Term` is a conjunction of
its set fields.  Every categorical value is drawn from the shared CR vocabularies (`vocabulary`), every other field from
the closed sets below, and `frame_problems` / `Frame.from_dict` fail closed on anything else, as ENG-70/71 do for spec
values and keys.  The engine (`game/targeting.py`) interprets a frame and nothing else; the kind strings of
`TargetSpec.kind` are readable through `KIND_FRAMES` (the compatibility map) until no spec emits one (ENG-72 M3/M4).

``KIND_FRAMES`` is generated data, not a second source of truth: the 125 hand-named kinds of v1164 are listed once,
here, as rows over the named object classes of `BATTLEFIELD_CLASSES` / `CARD_CLASSES` (each a tuple of `Term`s), and the
graveyard family (a scope x a card class, plus one generated union per set of card types, RULE 205.2a) is built by
`graveyard_frame`.  No ``game/`` imports (the parser may not have any).
"""

from __future__ import annotations

import copy
import functools
import itertools
from dataclasses import dataclass, fields
from typing import Any, Iterable, Optional

from .spec import GRAVEYARD_UNION_CARD_TYPES, UNION_KIND_PREFIX
from .target_slots import KIND_SLOT_KEYS as _KIND_SLOT_KEYS, NESTED_KIND_SLOTS, REFERENTS
from .vocabulary import CARD_TYPES, SUBTYPE_VOCABULARY, SUPERTYPES, ZONES

# --- closed vocabularies -------------------------------------------------------------------------------------------------

#: The object classes a pool draws from.  ``permanent`` is a battlefield object, ``card`` a card in a hidden-or-public zone
#: (graveyard, exile), ``spell`` / ``ability`` a stack object (RULE 112 / 113), ``player`` a player (RULE 102).
OBJECT_CLASSES: frozenset[str] = frozenset({"permanent", "card", "spell", "ability", "player"})
#: The zone each object class lives in (``None``: a player is in no zone); ``card`` may be in either listed zone.
CLASS_ZONES: dict[str, frozenset[Optional[str]]] = {
    "permanent": frozenset({"battlefield"}), "card": frozenset({"graveyard", "exile"}),
    "spell": frozenset({"stack"}), "ability": frozenset({"stack"}), "player": frozenset({None}),
}
#: Controller / owner scopes (RULE 108.3, 109.5, 115.1).  For a battlefield or stack object the controller, for a card
#: in a graveyard or exile its owner, for a player pool the player (``you`` is the requirement's controller).
#: ``not_you`` and ``not_you_strict`` differ on an ownerless object: the strict form excludes a ``None`` controller.
SCOPE_ANY = "any"
SCOPE_YOU = "you"
SCOPE_NOT_YOU = "not_you"
SCOPE_NOT_YOU_STRICT = "not_you_strict"
SCOPE_NEITHER_OWN_NOR_CONTROL = "neither_own_nor_control"
SCOPE_OWNER_YOU = "owner_you"
#: Whoever the firing trigger event named: the RULE 508.1a defender, or a damage / cast / step event's player.
SCOPE_DEFENDING = "defending"
SCOPE_THAT_PLAYER = "that_player"
#: Every player but the one the firing event names ("choose another target player").
SCOPE_NOT_EVENT_PLAYER = "not_event_player"
SCOPES: frozenset[str] = frozenset({
    SCOPE_ANY, SCOPE_YOU, SCOPE_NOT_YOU, SCOPE_NOT_YOU_STRICT, SCOPE_NEITHER_OWN_NOR_CONTROL, SCOPE_OWNER_YOU,
    SCOPE_DEFENDING, SCOPE_THAT_PLAYER, SCOPE_NOT_EVENT_PLAYER,
})
#: The spec qualifiers a pool may honour (the `TargetSpec` field each reads is in `game/targeting.QUALIFIER_FIELDS`).
Q_COLOR = "color"
Q_MANA_VALUE = "mana_value"
Q_CREATURE_FILTER = "creature_filter"
#: ``creature_filter`` narrows only the creature members of a mixed pool ("artifact, enchantment or creature with flying").
Q_CREATURE_FILTER_CREATURES = "creature_filter_creatures_only"
Q_SUBTYPE = "subtype"
Q_EXCLUDE_LEGENDARY = "exclude_legendary"
Q_SPELL_FILTER = "spell_filter"
Q_STACK_SOURCE_FILTER = "stack_source_filter"
Q_ACTIVE_PLAYER = "active_player"
Q_PLAYER_RELATION = "player_relation"
QUALIFIERS: frozenset[str] = frozenset({
    Q_COLOR, Q_MANA_VALUE, Q_CREATURE_FILTER, Q_CREATURE_FILTER_CREATURES, Q_SUBTYPE, Q_EXCLUDE_LEGENDARY, Q_SPELL_FILTER,
    Q_STACK_SOURCE_FILTER, Q_ACTIVE_PLAYER, Q_PLAYER_RELATION,
})
#: Object states a term may require (each is one named game predicate).
TERM_STATES: frozenset[str] = frozenset({
    "tapped", "attacking_or_blocking", "haunted",  # RULE 702.55b
    "suspended",  # RULE 702.62b
})
#: Word families a term may match in an ability's text (RULE 702.29: any cycling ability, typecycling included).
KEYWORD_FAMILIES: frozenset[str] = frozenset({"cycling"})
#: Counter kinds a term may require at least one of (RULE 122.1; the kind is a counter-vocabulary word).
TERM_COUNTERS: frozenset[str] = frozenset({"time"})
#: Colour classes (RULE 105.2).
COLOR_CLASSES: frozenset[str] = frozenset({"monocolored"})
#: A relation of a pool's object to the requirement's own source or to the turn's history.
RELATION_BLOCKED_BY_SOURCE = "blocked_by_source"  # "target creature it's blocking" (RULE 509.1a)
RELATION_BLOCKING_SOURCE = "blocking_source"  # "target creature that's blocking it"
RELATION_DEALT_COMBAT_DAMAGE_BY_SOURCE = "dealt_combat_damage_by_source"  # RULE 120.3, a per-turn record
#: "target creature card exiled with ~" (RULE 607.2a): an exiled card linked to the requirement's own source.
RELATION_EXILED_WITH_SOURCE = "exiled_with_source"
RELATIONS: frozenset[str] = frozenset({
    "", RELATION_BLOCKED_BY_SOURCE, RELATION_BLOCKING_SOURCE, RELATION_DEALT_COMBAT_DAMAGE_BY_SOURCE,
    RELATION_EXILED_WITH_SOURCE,
})
#: Attachment narrowing (RULE 701.3): attached to anything / to the source / to a creature the controller controls.
ATTACHED: frozenset[str] = frozenset({"", "any", "to_source", "host_you_control"})
#: The abilities a stack pool may be narrowed to (RULE 602.1: activated abilities; RULE 603.1: triggered abilities).
STACK_CATEGORIES: frozenset[str] = frozenset({"", "activated_ability", "triggered_ability"})
#: What "a spell or ability that targets <X>" may name (RULE 115.1): the chooser, a creature or any permanent the chooser
#: controls. A closed vocabulary read by `targeting._item_targets_any`; the spell-filter key is ``targets_any``.
STACK_TARGET_CLASSES: tuple[str, ...] = ("you", "creature_you_control", "permanent_you_control")

#: RULE 110.4: the card types a permanent has (battle included).
PERMANENT_TYPES: tuple[str, ...] = ("artifact", "battle", "creature", "enchantment", "land", "planeswalker")
#: RULE 110.4 + 305: the permanent types other than land.
NONLAND_PERMANENT_TYPES: tuple[str, ...] = ("artifact", "battle", "creature", "enchantment", "planeswalker")

# --- the data model --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Term:
    """One conjunctive object description; every set field must hold.  All fields are optional (an empty term is any object)."""

    #: Any of these card types (RULE 205.2a).
    types: tuple[str, ...] = ()
    #: Every one of these card types ("artifact creature").
    all_types: tuple[str, ...] = ()
    #: None of these card types ("noncreature").
    not_types: tuple[str, ...] = ()
    #: Any of these subtypes, read as the object currently has them (RULE 205.3, 613.1d, Changeling RULE 702.73).
    subtypes: tuple[str, ...] = ()
    not_subtypes: tuple[str, ...] = ()
    #: Any of these words on the *printed* type line (the engine matches the word against the whole line).
    type_line_words: tuple[str, ...] = ()
    #: Any of / none of these supertypes (RULE 205.4).
    supertypes: tuple[str, ...] = ()
    not_supertypes: tuple[str, ...] = ()
    #: True: a token (RULE 111.1); False: not a token; None: either.
    token: Optional[bool] = None
    #: The object's name (a token's name: "Incubator").
    name: Optional[str] = None
    states: tuple[str, ...] = ()
    keyword_family: Optional[str] = None
    #: At least one counter of each listed kind.
    counters: tuple[str, ...] = ()
    color_class: Optional[str] = None
    #: False: an exiled card that is face up.
    face_down: Optional[bool] = None
    #: The subtype is whatever the requirement's ``creature_filter["subtype"]`` names at call time (MEC-45).
    subtype_from_filter: bool = False


@dataclass(frozen=True)
class Pool:
    """One object class in one zone, narrowed by terms, scope and the qualifiers the requirement honours."""

    object: str
    zone: Optional[str]
    #: A disjunction; empty = every object of the class.
    terms: tuple[Term, ...] = ()
    scope: str = SCOPE_ANY
    #: RULE 109.5: the requirement's own source is never offered ("another" / "other").
    exclude_source: bool = False
    #: Whether RULE 702.11b / 702.16b / 702.18 targetability applies (False: a candidate pool, not a RULE 115 target; also
    #: every card in a graveyard, exile or on the stack, which has none of those qualities).
    targetable: bool = True
    honours: tuple[str, ...] = ()
    attached: str = ""
    #: The descriptor carries ``controller_id`` (the UI's per-round exclusion reads it).
    emit_controller: bool = False
    #: Only players still in the game (RULE 800.4); False also counts an eliminated seat's zones.
    living: bool = True
    relation: str = ""
    stack_category: str = ""
    #: The pool is the host list of the source's own attach keyword (equip, fortify, reconfigure, enchant: RULE 702.6a,
    #: 702.67a, 702.151a, 303.4) when the source has one; the plain pool otherwise.
    attach_host: bool = False


@dataclass(frozen=True)
class Frame:
    """A requirement's structure: the ordered union of its pools (the order is the order the UI offers)."""

    pools: tuple[Pool, ...]

    def honours(self) -> frozenset[str]:
        return frozenset(q for pool in self.pools for q in pool.honours)

    # Structure predicates (ENG-72 M4): what a reader asks of a requirement instead of comparing its kind name.

    @property
    def objects(self) -> frozenset[str]:
        """The object classes the requirement may name (`OBJECT_CLASSES`)."""
        return frozenset(pool.object for pool in self.pools)

    @property
    def zones(self) -> frozenset[Optional[str]]:
        """The zones the requirement may name an object in (``None``: a player)."""
        return frozenset(pool.zone for pool in self.pools)

    def only(self, obj: str) -> bool:
        """Every pool is of object class ``obj`` ("player", "spell", ...)."""
        return bool(self.pools) and self.objects == {obj}

    def scopes(self, obj: str) -> frozenset[str]:
        """The controller / owner scopes of the pools of class ``obj``."""
        return frozenset(pool.scope for pool in self.pools if pool.object == obj)

    def only_scoped(self, obj: str, scope: str) -> bool:
        """Every pool is of class ``obj`` and of controller scope ``scope`` ("only spells you control")."""
        return self.only(obj) and self.scopes(obj) == {scope}

    def names_activated_abilities(self) -> bool:
        """The requirement names an activated ability on the stack (RULE 602.1)."""
        return any(pool.object == "ability" and pool.stack_category == "activated_ability" for pool in self.pools)

    def names_triggered_abilities(self) -> bool:
        """The requirement names a triggered ability on the stack (RULE 603.1)."""
        return any(pool.object == "ability" and pool.stack_category == "triggered_ability" for pool in self.pools)

    def names_creatures(self, scope: str) -> bool:
        """Some battlefield pool of ``scope`` may name a creature (RULE 205.2a): one of its terms lists the creature
        type, or it has no term and so names every permanent."""
        return any(
            pool.object == "permanent" and pool.scope == scope
            and any("creature" in term.types or "creature" in term.all_types for term in pool.terms)
            for pool in self.pools)

    def to_dict(self) -> dict[str, Any]:
        return {"pools": [_pool_dict(pool) for pool in self.pools]}

    @classmethod
    def from_dict(cls, data: Any) -> "Frame":
        """Build a frame from its JSON form; an unknown key or value raises ``ValueError`` (fail closed)."""
        if not isinstance(data, dict) or set(data) != {"pools"} or not isinstance(data["pools"], list):
            raise ValueError("a frame is {'pools': [...]}")
        frame = cls(tuple(_pool_from(item) for item in data["pools"]))
        problems = frame_problems(frame)
        if problems:
            raise ValueError("; ".join(problems))
        return frame


def _defaults(cls) -> dict[str, Any]:
    return {f.name: f.default for f in fields(cls)}


_TERM_DEFAULTS = _defaults(Term)
_POOL_DEFAULTS = _defaults(Pool)


def _as_tuple(value: Any) -> Any:
    return tuple(value) if isinstance(value, list) else value


def _pool_dict(pool: Pool) -> dict[str, Any]:
    out: dict[str, Any] = {k: list(v) if isinstance(v, tuple) else v for k, v in vars(pool).items()
                           if k != "terms" and v != _POOL_DEFAULTS[k]}
    out.setdefault("object", pool.object)
    out["zone"] = pool.zone
    if pool.terms:
        out["terms"] = [
            {k: list(v) if isinstance(v, tuple) else v for k, v in vars(term).items() if v != _TERM_DEFAULTS[k]}
            for term in pool.terms
        ]
    return out


def _pool_from(data: Any) -> Pool:
    if not isinstance(data, dict) or not {"object", "zone"} <= set(data):
        raise ValueError("a pool needs 'object' and 'zone'")
    unknown = set(data) - set(_POOL_DEFAULTS)
    if unknown:
        raise ValueError(f"unknown pool field(s) {sorted(unknown)}")
    terms = []
    for item in data.get("terms", ()):
        if not isinstance(item, dict) or set(item) - set(_TERM_DEFAULTS):
            raise ValueError(f"unknown term field(s) {sorted(set(item) - set(_TERM_DEFAULTS)) if isinstance(item, dict) else item}")
        terms.append(Term(**{k: _as_tuple(v) for k, v in item.items()}))
    values = {k: _as_tuple(v) for k, v in data.items() if k != "terms"}
    return Pool(terms=tuple(terms), **values)


def term_problems(term: Term) -> list[str]:
    """Every value of ``term`` outside its closed vocabulary."""
    found: list[str] = []

    def check(label: str, values: tuple[str, ...], allowed: frozenset[str]) -> None:
        found.extend(f"term {label} {value!r} outside its vocabulary" for value in values if value not in allowed)

    check("types", term.types, CARD_TYPES)
    check("all_types", term.all_types, CARD_TYPES)
    check("not_types", term.not_types, CARD_TYPES)
    check("subtypes", term.subtypes, SUBTYPE_VOCABULARY)
    check("not_subtypes", term.not_subtypes, SUBTYPE_VOCABULARY)
    check("type_line_words", term.type_line_words, CARD_TYPES | SUPERTYPES | SUBTYPE_VOCABULARY)
    check("supertypes", term.supertypes, SUPERTYPES)
    check("not_supertypes", term.not_supertypes, SUPERTYPES)
    check("states", term.states, TERM_STATES)
    check("counters", term.counters, TERM_COUNTERS)
    if term.keyword_family is not None and term.keyword_family not in KEYWORD_FAMILIES:
        found.append(f"term keyword_family {term.keyword_family!r} outside its vocabulary")
    if term.color_class is not None and term.color_class not in COLOR_CLASSES:
        found.append(f"term color_class {term.color_class!r} outside its vocabulary")
    return found


def pool_problems(pool: Pool) -> list[str]:
    found: list[str] = []
    if pool.object not in OBJECT_CLASSES:
        return [f"pool object {pool.object!r} outside {sorted(OBJECT_CLASSES)}"]
    if pool.zone is not None and pool.zone not in ZONES:
        found.append(f"pool zone {pool.zone!r} outside the zone vocabulary")
    if pool.zone not in CLASS_ZONES[pool.object]:
        found.append(f"pool zone {pool.zone!r} is not a zone of a {pool.object}")
    if pool.scope not in SCOPES:
        found.append(f"pool scope {pool.scope!r} outside its vocabulary")
    found.extend(f"pool qualifier {q!r} outside its vocabulary" for q in pool.honours if q not in QUALIFIERS)
    if Q_CREATURE_FILTER_CREATURES in pool.honours and Q_CREATURE_FILTER not in pool.honours:
        found.append("pool qualifier creature_filter_creatures_only narrows creature_filter, which the pool does not honour")
    if pool.relation not in RELATIONS:
        found.append(f"pool relation {pool.relation!r} outside its vocabulary")
    if pool.attached not in ATTACHED:
        found.append(f"pool attached {pool.attached!r} outside its vocabulary")
    if pool.stack_category not in STACK_CATEGORIES:
        found.append(f"pool stack_category {pool.stack_category!r} outside its vocabulary")
    for term in pool.terms:
        found.extend(term_problems(term))
    return found


def frame_problems(frame: Frame) -> list[str]:
    """Every reason ``frame`` is not a valid frame (empty when it is)."""
    if not frame.pools:
        return ["a frame needs at least one pool"]
    return [problem for pool in frame.pools for problem in pool_problems(pool)]


# --- named object classes (table construction only; the frames hold the terms) ------------------------------------------


def _t(**kwargs: Any) -> Term:
    return Term(**kwargs)


def _any_of(*types: str) -> tuple[Term, ...]:
    return (_t(types=tuple(types)),)


#: Object classes of a battlefield pool, by the name the v1164 frames used: ``name -> terms`` (a disjunction).
BATTLEFIELD_CLASSES: dict[str, tuple[Term, ...]] = {
    "permanent": (),
    "creature": _any_of("creature"),
    "attacking_or_blocking_creature": (_t(types=("creature",), states=("attacking_or_blocking",)),),
    "werewolf_creature": (_t(types=("creature",), type_line_words=("werewolf",)),),
    "land": _any_of("land"),
    "artifact": _any_of("artifact"),
    "enchantment": _any_of("enchantment"),
    # RULE 303.4 / 205.3h: an enchantment that is not an Aura (Zur, Eternal Schemer's "target non-Aura enchantment").
    "non_aura_enchantment": (_t(types=("enchantment",), not_subtypes=("aura",)),),
    "planeswalker": _any_of("planeswalker"),
    "battle": _any_of("battle"),
    "noncreature_artifact": (_t(types=("artifact",), not_types=("creature",)),),
    "nontoken_artifact": (_t(types=("artifact",), token=False),),
    "nontoken_creature": (_t(types=("creature",), token=False),),
    "nonbasic_land": (_t(types=("land",), not_supertypes=("basic",)),),
    "basic_land": (_t(types=("land",), supertypes=("basic",)),),
    "mountain": (_t(types=("land",), subtypes=("mountain",)),),
    "forest": (_t(types=("land",), type_line_words=("forest",)),),
    "room": (_t(type_line_words=("room",)),),
    "legendary_permanent": (_t(supertypes=("legendary",)),),
    # RULE 205.4g: the snow supertype, which a layer-4 effect can add or remove (MEC-195).
    "snow_permanent": (_t(supertypes=("snow",)),),
    "nonsnow_permanent": (_t(not_supertypes=("snow",)),),
    "snow_land": (_t(types=("land",), supertypes=("snow",)),),
    "nonsnow_basic_land": (_t(types=("land",), supertypes=("basic",), not_supertypes=("snow",)),),
    # RULE 700.6: historic is an artifact, a legendary or a Saga.
    "historic_permanent": (_t(types=("artifact",)), _t(supertypes=("legendary",)), _t(subtypes=("saga",))),
    # RULE 105.3: exactly one colour; a colourless permanent is not monocoloured.
    "monocolored_permanent": (_t(color_class="monocolored"),),
    "nonland_permanent": (_t(types=NONLAND_PERMANENT_TYPES, not_types=("land",)),),
    "noncreature_nonland_permanent": (
        _t(types=("planeswalker", "battle", "artifact", "enchantment"), not_types=("creature", "land")),),
    "noncreature_permanent": (_t(not_types=("creature",)),),
    "creature_or_enchantment": _any_of("creature", "enchantment"),
    "creature_or_land": _any_of("creature", "land"),
    "artifact_enchantment_or_tapped_creature": (
        _t(types=("artifact", "enchantment")), _t(types=("creature",), states=("tapped",))),
    # RULE 301.7: a Vehicle is an artifact whose printed type line is never "creature".
    "creature_or_vehicle": (_t(types=("creature",)), _t(subtypes=("vehicle",))),
    "creature_or_spacecraft": (_t(types=("creature",)), _t(subtypes=("spacecraft",))),
    "vehicle": (_t(subtypes=("vehicle",)),),
    "human_or_artifact": (_t(types=("artifact",)), _t(types=("creature",), type_line_words=("human",))),
    "artifact_creature_or_land": _any_of("artifact", "creature", "land"),
    "creature_or_planeswalker": _any_of("creature", "planeswalker"),
    "creature_planeswalker_or_battle": _any_of("creature", "planeswalker", "battle"),
    "artifact_or_creature": _any_of("artifact", "creature"),
    "artifact_or_land": _any_of("artifact", "land"),
    "artifact_or_enchantment": _any_of("artifact", "enchantment"),
    "artifact_creature_or_enchantment": _any_of("artifact", "creature", "enchantment"),
    "artifact_creature_or_planeswalker": _any_of("artifact", "creature", "planeswalker"),
    "artifact_creature_enchantment_or_planeswalker": _any_of("artifact", "creature", "enchantment", "planeswalker"),
    "artifact_enchantment_or_nonbasic_land": (
        _t(types=("artifact", "enchantment")), _t(types=("land",), not_supertypes=("basic",))),
    "equipment": (_t(type_line_words=("equipment",)),),
    "aura_or_equipment": (_t(type_line_words=("aura", "equipment")),),
    # RULE 205.3m / mutate (RULE 702.140a): a creature that currently is not a Human.
    "non_human_creature": (_t(types=("creature",), not_subtypes=("human",)),),
    # RULE 111.1: the Incubate family's own two-state token.
    "incubator_token": (_t(token=True, name="Incubator"),),
    "token": (_t(token=True),),
}

#: Object classes of a graveyard card, by the suffix of the ``<scope>_graveyard_<suffix>`` kind: ``suffix -> terms``.
#: A graveyard card has its printed characteristics (no layer pass applies), read through the same object attributes.
CARD_CLASSES: dict[str, tuple[Term, ...]] = {
    "card": (),
    "creature": _any_of("creature"),
    "noncreature": (_t(not_types=("creature",)),),
    "attacking_or_blocking_creature": (_t(types=("creature",), states=("attacking_or_blocking",)),),
    "land": _any_of("land"),
    "basic_land": (_t(types=("land",), supertypes=("basic",)),),
    "artifact": _any_of("artifact"),
    "enchantment": _any_of("enchantment"),
    "planeswalker": _any_of("planeswalker"),
    "non_aura_enchantment": (_t(types=("enchantment",), not_subtypes=("aura",)),),
    "instant_or_sorcery": _any_of("instant", "sorcery"),
    "instant": _any_of("instant"),
    "instant_sorcery_or_artifact": _any_of("instant", "sorcery", "artifact"),
    "sorcery": _any_of("sorcery"),
    "permanent": _any_of(*PERMANENT_TYPES),
    "nonland_permanent": (_t(types=NONLAND_PERMANENT_TYPES, not_types=("land",)),),
    "artifact_or_creature": _any_of("artifact", "creature"),
    "artifact_or_enchantment": _any_of("artifact", "enchantment"),
    "creature_or_planeswalker": _any_of("creature", "planeswalker"),
    "rebel_permanent": (_t(subtypes=("rebel",)),),
    "mercenary_permanent": (_t(subtypes=("mercenary",)),),
    "equipment_instant_or_sorcery": (_t(types=("instant", "sorcery")), _t(subtypes=("equipment",))),
    "noncreature_nonland": (_t(not_types=("creature", "land")),),
    "noncreature_artifact": (_t(types=("artifact",), not_types=("creature",)),),
    # RULE 702.29: cycling, typecycling and landcycling are cycling abilities.
    "card_with_cycling": (_t(keyword_family="cycling"),),
    "zombie_card": (_t(subtypes=("zombie",)),),
    "creature_or_battle": _any_of("creature", "battle"),
    "instant_sorcery_or_battle": _any_of("instant", "sorcery", "battle"),
    "creature_or_vehicle": (_t(types=("creature",)), _t(subtypes=("vehicle",))),
    "creature_or_land": _any_of("creature", "land"),
    "nonland_card": (_t(not_types=("land",)),),
    "nonlegendary_card": (_t(not_supertypes=("legendary",)),),
    "non_dragon_creature": (_t(types=("creature",), not_subtypes=("dragon",)),),
    "aura_or_equipment": (_t(type_line_words=("aura", "equipment")),),
    "equipment_or_vehicle": (_t(type_line_words=("equipment", "vehicle")),),
    "non_assassin_historic": (
        _t(types=("artifact",), not_subtypes=("assassin",)), _t(supertypes=("legendary",), not_subtypes=("assassin",)),
        _t(subtypes=("saga",), not_subtypes=("assassin",))),
    "historic_card": (_t(types=("artifact",)), _t(supertypes=("legendary",)), _t(subtypes=("saga",))),
    "legendary_creature": (_t(types=("creature",), supertypes=("legendary",)),),
    "artifact_creature": (_t(all_types=("artifact", "creature")),),
    "spacecraft_card": (_t(subtypes=("spacecraft",)),),
    "creature_or_spacecraft": (_t(types=("creature",)), _t(subtypes=("spacecraft",))),
    "non_doctor_permanent": (_t(types=PERMANENT_TYPES, not_subtypes=("doctor",)),),
}

# --- the graveyard family ----------------------------------------------------------------------------------------------------

#: PAR-295 (RULE 205.2a): a graveyard pick naming a union of card types is the kind suffix ``types_<a>_<b>...``
#: (`spec.UNION_KIND_PREFIX`, `spec.GRAVEYARD_UNION_CARD_TYPES`) over the words in alphabetical order; the frame is the
#: any-of of the listed types.
#: A union names at least two types (one type is its own kind).
GRAVEYARD_UNION_MIN_TYPES = 2
#: The ``<prefix>_<suffix>`` scope prefixes of a graveyard kind, and the pool scope each means.  ``graveyard`` is the
#: controller's own (the Regrowth / Reanimate family), ``any_graveyard`` Magic's "a graveyard" (one card from any single
#: graveyard), ``opponent_graveyard`` "an opponent's graveyard", ``defending_graveyard`` the defending player's,
#: ``that_player_graveyard`` the player a ``per_player`` round or the firing event names.
GRAVEYARD_SCOPE_PREFIXES: dict[str, str] = {
    "graveyard": SCOPE_YOU, "any_graveyard": SCOPE_ANY, "opponent_graveyard": SCOPE_NOT_YOU,
    "defending_graveyard": SCOPE_DEFENDING, "that_player_graveyard": SCOPE_THAT_PLAYER,
}
#: Qualifiers a graveyard pick honours: "creature card with power 2 or less" (the object filter), a subtype word, "nonlegendary".
GRAVEYARD_HONOURS: tuple[str, ...] = (Q_COLOR, Q_MANA_VALUE, Q_CREATURE_FILTER, Q_SUBTYPE, Q_EXCLUDE_LEGENDARY)


def named_union_class(words: Iterable[str]) -> Optional[str]:
    """The hand-named card class (``permanent``, ``creature_or_land``, ...) whose terms are exactly "a card of any of
    ``words``" (RULE 205.2a), or ``None``.  A generated union with such a name would be a second spelling of the same
    frame, so none is generated (the ENG-72 M4 synonym merge) and the parser spells the union by this name."""
    terms = _any_of(*sorted(words))
    return next((name for name, named in CARD_CLASSES.items() if named == terms), None)


def union_class_key(words: Iterable[str]) -> str:
    """The class suffix of a graveyard requirement naming a card-type union: the named class when one exists, else the
    generated ``types_<a>_<b>`` union (words sorted, deduplicated)."""
    ordered = sorted(set(words))
    return named_union_class(ordered) or UNION_KIND_PREFIX + "_".join(ordered)


def _union_classes() -> dict[str, tuple[Term, ...]]:
    out: dict[str, tuple[Term, ...]] = {}
    for size in range(GRAVEYARD_UNION_MIN_TYPES, len(GRAVEYARD_UNION_CARD_TYPES) + 1):
        for words in itertools.combinations(sorted(GRAVEYARD_UNION_CARD_TYPES), size):
            if named_union_class(words) is None:
                out[UNION_KIND_PREFIX + "_".join(words)] = _any_of(*words)
    return out


#: Every graveyard card class: the named ones and one generated union per subset of card types.
GRAVEYARD_CLASSES: dict[str, tuple[Term, ...]] = {**CARD_CLASSES, **_union_classes()}
GRAVEYARD_KINDS: frozenset[str] = frozenset(
    f"{prefix}_{suffix}" for prefix in GRAVEYARD_SCOPE_PREFIXES for suffix in GRAVEYARD_CLASSES)


def split_graveyard_kind(kind: str) -> Optional[tuple[str, str]]:
    """``(scope prefix, class suffix)`` of a graveyard-family kind, or ``None``."""
    for prefix in GRAVEYARD_SCOPE_PREFIXES:
        if kind.startswith(prefix + "_") and kind in GRAVEYARD_KINDS:
            return prefix, kind[len(prefix) + 1:]
    return None


def is_graveyard_kind(kind: str) -> bool:
    return kind in GRAVEYARD_KINDS


def graveyard_frame(kind: str) -> Optional[Frame]:
    parts = split_graveyard_kind(kind)
    if parts is None:
        return None
    prefix, suffix = parts
    return Frame((_graveyard_pool(GRAVEYARD_CLASSES[suffix], GRAVEYARD_SCOPE_PREFIXES[prefix]),))


def _graveyard_pool(terms: tuple[Term, ...], scope: str, *, living: bool = True, honours: tuple[str, ...] = GRAVEYARD_HONOURS) -> Pool:
    return Pool("card", "graveyard", terms, scope, honours=honours, targetable=False, living=living)


# --- the compatibility map: kind string -> frame ----------------------------------------------------------------------------

_ALL_BOUNDS = (Q_COLOR, Q_MANA_VALUE, Q_CREATURE_FILTER)
_MV = (Q_MANA_VALUE,)
_NONE: tuple[str, ...] = ()


def _bf(cls: str, scope: str = SCOPE_ANY, *, another: bool = False, honours: tuple[str, ...] = _NONE,
        attached: str = "", emit: bool = False, targetable: bool = True) -> Pool:
    return Pool("permanent", "battlefield", BATTLEFIELD_CLASSES[cls], scope, exclude_source=another, targetable=targetable,
                honours=honours, attached=attached, emit_controller=emit)


def _row(cls: str, scope: str = SCOPE_ANY, **kwargs: Any) -> Frame:
    return Frame((_bf(cls, scope, **kwargs),))


def _players(scope: str = SCOPE_ANY, honours: tuple[str, ...] = _NONE, **kwargs: Any) -> Pool:
    return Pool("player", None, (), scope, honours=honours, **kwargs)


def _spell(scope: str = SCOPE_ANY, honours: tuple[str, ...] = _NONE) -> Pool:
    # RULE 115.4a: the spell's controller is whoever put it on the stack; a spell is never its own source's target.
    return Pool("spell", "stack", (), scope, exclude_source=True, targetable=False, honours=honours)


def _ability(scope: str = SCOPE_ANY, category: str = "", *, spell_filter: bool = False) -> Pool:
    # ``spell_filter``: "spell or ability that targets <X>" narrows the ability half too, by what it targets only.
    honours = (Q_STACK_SOURCE_FILTER, Q_SPELL_FILTER) if spell_filter else (Q_STACK_SOURCE_FILTER,)
    return Pool("ability", "stack", (), scope, targetable=False, honours=honours, stack_category=category)


_CREATURE_BOUNDS = _ALL_BOUNDS
_Y, _N, _NS = SCOPE_YOU, SCOPE_NOT_YOU, SCOPE_NOT_YOU_STRICT
_THAT, _DEF = SCOPE_THAT_PLAYER, SCOPE_DEFENDING
_C, _M, _F, _FC = Q_COLOR, Q_MANA_VALUE, Q_CREATURE_FILTER, Q_CREATURE_FILTER_CREATURES

#: ``TargetSpec.kind`` -> frame, for every hand-named kind (the compatibility map; ENG-72 M2).  The pools that read a
#: combat assignment, the stack, a player list or another zone are the ones the v1164 frames could not express.
_HAND_NAMED: dict[str, Frame] = {
    # --- whole permanents, by controller scope -------------------------------------------------------------------------
    "permanent_you_control": _row("permanent", _Y, honours=_ALL_BOUNDS, emit=True),
    "artifact_enchantment_or_tapped_creature_you_dont_control": _row("artifact_enchantment_or_tapped_creature", _NS),
    "commander_entered_this_turn": _row("permanent", honours=(_F,)),
    "permanent_you_dont_control": _row("permanent", _NS, honours=_ALL_BOUNDS, emit=True),
    "permanent_you_neither_own_nor_control": _row(
        "permanent", SCOPE_NEITHER_OWN_NOR_CONTROL, honours=(_C,), emit=True),
    "legendary_permanent": _row("legendary_permanent", honours=(_C,)),
    "another_legendary_permanent_you_control": _row("legendary_permanent", _Y, another=True),
    "snow_permanent": _row("snow_permanent", honours=_ALL_BOUNDS),
    "nonsnow_permanent": _row("nonsnow_permanent", honours=_ALL_BOUNDS),
    "snow_land": _row("snow_land", honours=_ALL_BOUNDS),
    "nonsnow_basic_land": _row("nonsnow_basic_land", honours=_ALL_BOUNDS),
    "historic_permanent_you_control": _row("historic_permanent", _Y, honours=(_C,)),
    "monocolored_permanent": _row("monocolored_permanent"),
    "incubator_token_you_control": _row("incubator_token", _Y),
    "token": _row("token"),
    "token_you_control": _row("token", _Y),
    "artifact_you_control": _row("artifact", _Y, honours=(_F,)),
    "noncreature_artifact_you_control": _row("noncreature_artifact", _Y),
    "nontoken_artifact_you_control": _row("nontoken_artifact", _Y, honours=_MV),
    "enchantment_you_control": _row("enchantment", _Y),
    "non_aura_enchantment_you_control": _row("non_aura_enchantment", _Y),
    "artifact_or_enchantment_you_control": _row("artifact_or_enchantment", _Y),
    # --- nonland permanents ---------------------------------------------------------------------------------------------
    "nonland_permanent": _row("nonland_permanent", honours=_ALL_BOUNDS),
    "nonland_permanent_you_control": _row("nonland_permanent", _Y, honours=_ALL_BOUNDS),
    "nonland_permanent_you_dont_control": _row("nonland_permanent", _N, honours=_ALL_BOUNDS),
    "noncreature_nonland_permanent": _row("noncreature_nonland_permanent", honours=(_C, _M)),
    "noncreature_permanent": _row("noncreature_permanent", honours=(_C, _M)),
    # --- single permanent types -----------------------------------------------------------------------------------------
    "artifact": _row("artifact", honours=_ALL_BOUNDS),
    "enchantment": _row("enchantment", honours=_ALL_BOUNDS),
    "land": _row("land", honours=_ALL_BOUNDS),
    "other_land": _row("land", honours=_ALL_BOUNDS, another=True),
    "planeswalker": _row("planeswalker", honours=_ALL_BOUNDS),
    "battle": _row("battle", honours=_ALL_BOUNDS),
    "noncreature_artifact": _row("noncreature_artifact", honours=_ALL_BOUNDS),
    "nonbasic_land": _row("nonbasic_land"),
    "basic_land": _row("basic_land"),
    "mountain": _row("mountain"),
    "forest": _row("forest"),
    "forest_you_control": _row("forest", _Y),
    "room": _row("room"),
    "room_you_control": _row("room", _Y),
    # --- controller-scoped single types ---------------------------------------------------------------------------------
    "creature_you_control": _row("creature", _Y, honours=(_C, _F)),
    "other_creature_you_control": _row("creature", _Y, honours=(_C, _F), another=True),
    "other_creature": _row("creature", honours=(_C, _F), another=True),
    "land_you_control": _row("land", _Y, honours=(_C, _F)),
    "other_land_you_control": _row("land", _Y, honours=(_C, _F), another=True),
    "creature_you_dont_control": _row("creature", _N, honours=(_F, _M, _C)),
    "haunted_creature": Frame((Pool("permanent", "battlefield", (_t(types=("creature",), states=("haunted",)),)),)),
    "werewolf_creature": _row("werewolf_creature", honours=(_F,)),
    "attacking_or_blocking_creature": _row("attacking_or_blocking_creature"),
    "artifact_you_dont_control": _row("artifact", _N, honours=(_F,)),
    "enchantment_you_dont_control": _row("enchantment", _N, honours=(_C, _M)),
    "artifact_or_enchantment_you_dont_control": _row("artifact_or_enchantment", _N, honours=_MV),
    "artifact_or_creature_you_dont_control": _row("artifact_or_creature", _N, honours=_MV),
    "human_or_artifact_you_dont_control": _row("human_or_artifact", _N),
    "artifact_creature_or_enchantment_you_dont_control": _row(
        "artifact_creature_or_enchantment", _N, honours=(_M, _F, _FC)),
    "land_you_dont_control": _row("land", _N),
    "nonbasic_land_you_dont_control": _row("nonbasic_land", _N),
    "non_human_creature_you_own": _row("non_human_creature", SCOPE_OWNER_YOU),
    "permanent_you_own": _row("permanent", SCOPE_OWNER_YOU),
    # PAR-330 (Become Anonymous): "target nontoken creature you own" is owner-scoped (RULE 108.3).
    "nontoken_creature_you_own": _row("nontoken_creature", SCOPE_OWNER_YOU),
    # RULE 108.3: "another target creature you own" (Charming Prince) is owner-scoped, not controller-scoped.
    "other_creature_you_own": _row("creature", SCOPE_OWNER_YOU, another=True),
    # --- type unions ----------------------------------------------------------------------------------------------------
    "creature_or_enchantment_you_control": _row("creature_or_enchantment", _Y),
    "creature_or_land_you_control": _row("creature_or_land", _Y),
    "creature_or_vehicle_you_control": _row("creature_or_vehicle", _Y),
    "vehicle": _row("vehicle"),
    "creature_or_spacecraft": _row("creature_or_spacecraft"),
    "other_vehicle_you_control": _row("vehicle", _Y, another=True),
    "another_creature_or_land_you_control": _row("creature_or_land", _Y, another=True),
    "another_creature_or_planeswalker_you_control": _row("creature_or_planeswalker", _Y, another=True),
    "planeswalker_you_control": _row("planeswalker", _Y),
    "planeswalker_you_dont_control": _row("planeswalker", _NS),
    "targetable_creature_or_planeswalker_you_control": _row("creature_or_planeswalker", _Y),
    "artifact_creature_or_land_you_control": _row("artifact_creature_or_land", _Y),
    "artifact_or_enchantment": _row("artifact_or_enchantment", honours=_MV),
    "artifact_or_creature": _row("artifact_or_creature", honours=(_M, _F)),
    "artifact_or_land": _row("artifact_or_land"),
    "artifact_or_creature_you_control": _row("artifact_or_creature", _Y),
    "artifact_creature_or_enchantment": _row("artifact_creature_or_enchantment", honours=(_M, _F, _FC)),
    "artifact_creature_enchantment_or_planeswalker": _row("artifact_creature_enchantment_or_planeswalker"),
    "artifact_enchantment_or_nonbasic_land": _row("artifact_enchantment_or_nonbasic_land"),
    "creature_or_planeswalker": _row("creature_or_planeswalker", honours=_MV),
    "creature_or_planeswalker_you_dont_control": _row("creature_or_planeswalker", _N, honours=_MV),
    "creature_planeswalker_or_battle": _row("creature_planeswalker_or_battle"),
    # RULE 614.12 enter-as-copy candidate pool, not a RULE 115 target: no targetability filtering.
    "creature_or_planeswalker_you_control": _row("creature_or_planeswalker", _Y, targetable=False),
    # --- trigger-event-scoped -------------------------------------------------------------------------------------------
    "artifact_or_enchantment_defending_player_controls": _row("artifact_or_enchantment", _DEF),
    "creature_defending_player_controls": _row("creature", _DEF),
    "creature_that_player_controls": _row("creature", _THAT, honours=_ALL_BOUNDS),
    "creature_or_planeswalker_that_player_controls": _row("creature_or_planeswalker", _THAT, honours=_MV),
    "permanent_that_player_controls": _row("permanent", _THAT, honours=_ALL_BOUNDS),
    "nonland_permanent_that_player_controls": _row("nonland_permanent", _THAT, honours=_ALL_BOUNDS),
    "land_that_player_controls": _row("land", _THAT, honours=(_C, _M)),
    "nonbasic_land_that_player_controls": _row("nonbasic_land", _THAT),
    "artifact_that_player_controls": _row("artifact", _THAT, honours=(_C, _M)),
    "enchantment_that_player_controls": _row("enchantment", _THAT, honours=(_C, _M)),
    "artifact_or_enchantment_that_player_controls": _row("artifact_or_enchantment", _THAT),
    "artifact_or_creature_that_player_controls": _row("artifact_or_creature", _THAT),
    "equipment_that_player_controls": _row("equipment", _THAT),
    # --- attachments (RULE 701.3) ---------------------------------------------------------------------------------------
    "equipment": _row("equipment"),
    "equipment_you_control": _row("equipment", _Y),
    "aura_or_equipment_you_control": _row("aura_or_equipment", _Y),  # Codsworth's "Aura or Equipment you control"
    "equipment_you_dont_control": _row("equipment", _N),
    "attached_equipment_you_control": _row("equipment", _Y, attached="any"),
    "equipment_attached_to_source": _row("equipment", attached="to_source"),
    "attached_aura_or_equipment_you_control": _row("aura_or_equipment", _Y, attached="host_you_control"),
    # --- permanents unioned with players (RULE 115.1) -------------------------------------------------------------------
    "opponent_or_planeswalker": Frame((_players(SCOPE_NOT_YOU), _bf("planeswalker"))),
    "player_or_planeswalker": Frame((_players(), _bf("planeswalker"))),
    "permanent_or_player": Frame((_bf("permanent"), _players())),
    "creature_planeswalker_or_player": Frame((_bf("creature_or_planeswalker"), _players())),
    "battle_or_opponent": Frame((_bf("battle"), _players(SCOPE_NOT_YOU))),
    "artifact_creature_planeswalker_or_opponent": Frame((_bf("artifact_creature_or_planeswalker"), _players(SCOPE_NOT_YOU))),
    # --- the kinds the v1164 frames left to hand-written branches ------------------------------------------------------
    # RULE 115.1: a plain "target creature" may be the ability's own source (RULE 702.165a Backup says so outright).
    "creature": Frame((Pool("permanent", "battlefield", BATTLEFIELD_CLASSES["creature"], honours=_ALL_BOUNDS,
                            emit_controller=True),)),
    # An Aura / Equipment / Fortification / Reconfigure source restricts "permanent" to its own host list.
    "permanent": Frame((Pool("permanent", "battlefield", (), honours=_ALL_BOUNDS, emit_controller=True, attach_host=True),)),
    # RULE 115.4: any target is a creature, planeswalker, battle or player; a colour restriction drops the players.
    "any": Frame((
        Pool("permanent", "battlefield", BATTLEFIELD_CLASSES["creature"], honours=(_C, _F)),
        Pool("permanent", "battlefield", (_t(types=("planeswalker", "battle"), not_types=("creature",)),)),
        _players(honours=(_C,)),
    )),
    "player": Frame((_players(honours=(Q_ACTIVE_PLAYER,)),)),
    "opponent": Frame((_players(SCOPE_NOT_YOU, honours=(Q_ACTIVE_PLAYER, Q_PLAYER_RELATION)),)),
    "player_other_than_event_player": Frame((_players(SCOPE_NOT_EVENT_PLAYER),)),
    "player_dealt_combat_damage_by_source": Frame((_players(relation=RELATION_DEALT_COMBAT_DAMAGE_BY_SOURCE),)),
    # MEC-45: every player (an eliminated one too) or a planeswalker or a creature of the subtype the filter names.
    "player_or_planeswalker_or_creature_subtype": Frame((
        _players(living=False),
        Pool("permanent", "battlefield", (_t(types=("planeswalker",)), _t(types=("creature",), subtype_from_filter=True))),
    )),
    "creature_source_is_blocking": Frame((Pool("permanent", "battlefield", (), relation=RELATION_BLOCKED_BY_SOURCE),)),
    "creature_blocking_source": Frame((
        Pool("permanent", "battlefield", BATTLEFIELD_CLASSES["creature"], relation=RELATION_BLOCKING_SOURCE),)),
    "spell": Frame((_spell(honours=(Q_SPELL_FILTER,)),)),
    "spell_you_control": Frame((_spell(SCOPE_YOU, (Q_SPELL_FILTER,)),)),
    "spell_you_dont_control": Frame((_spell(SCOPE_NOT_YOU, (Q_SPELL_FILTER,)),)),
    "ability": Frame((_ability(),)),
    "ability_you_control": Frame((_ability(SCOPE_YOU),)),
    "activated_ability": Frame((_ability(category="activated_ability"),)),
    # RULE 603.1: Strionic Resonator's "target triggered ability you control".
    "triggered_ability_you_control": Frame((_ability(SCOPE_YOU, category="triggered_ability"),)),
    "spell_or_ability": Frame((_spell(honours=(Q_SPELL_FILTER,)), _ability(spell_filter=True))),
    "spell_or_creature": Frame((_spell(), _bf("creature"))),
    "spell_or_nonland_permanent": Frame((_spell(), _bf("nonland_permanent"))),
    "spell_or_nonland_permanent_you_dont_control": Frame((_spell(), _bf("nonland_permanent", SCOPE_NOT_YOU_STRICT))),
    "spell_or_permanent": Frame((_spell(), _bf("permanent"))),
    # RULE 702.62b: a battlefield permanent (with a time counter, for the put-mode kind) or a suspended card in exile.
    "permanent_or_suspended_card": Frame((
        _bf("permanent"), Pool("card", "exile", (_t(states=("suspended",)),), targetable=False, living=False))),
    "permanent_with_time_counter_or_suspended_card": Frame((
        Pool("permanent", "battlefield", (_t(counters=("time",)),)),
        Pool("card", "exile", (_t(states=("suspended",)),), targetable=False, living=False))),
    "creature_or_any_graveyard_creature": Frame((
        _bf("creature", honours=_ALL_BOUNDS, emit=True), _graveyard_pool(CARD_CLASSES["creature"], SCOPE_ANY))),
    "spell_nonland_permanent_or_graveyard_card": Frame((
        _spell(), _bf("nonland_permanent"), _graveyard_pool((), SCOPE_ANY, living=False, honours=_NONE))),
    # A face-up creature card in an exile zone (Espers to Magicite's reflexive target): never a RULE 115 hexproof question.
    "exiled_creature_card": Frame((Pool("card", "exile", (_t(types=("creature",), face_down=False),), targetable=False),)),
    # "target creature card exiled with ~" (The Darkness Crystal): only a card linked to the source by RULE 607.2a.
    # "target card with mana value X exiled with ~" (Bronzebeak Foragers): any card linked to the source by RULE 607.2a,
    # narrowed by the mana-value bound the requirement carries (``exact_mana_value``).
    "card_exiled_with_source": Frame((Pool(
        "card", "exile", (_t(face_down=False),), honours=_MV, targetable=False,
        relation=RELATION_EXILED_WITH_SOURCE),)),
    "creature_card_exiled_with_source": Frame((Pool(
        "card", "exile", (_t(types=("creature",), face_down=False),), targetable=False,
        relation=RELATION_EXILED_WITH_SOURCE),)),
}

KIND_FRAMES: dict[str, Frame] = _HAND_NAMED


@functools.lru_cache(maxsize=None)
def frame_for(kind: str) -> Optional[Frame]:
    """The frame of a target-kind string (the compatibility map), or ``None`` for a kind no frame describes."""
    frame = KIND_FRAMES.get(kind)
    return frame if frame is not None else graveyard_frame(kind)


def every_kind() -> frozenset[str]:
    """Every kind string with a frame: the hand-named kinds and the whole graveyard family."""
    return frozenset(KIND_FRAMES) | GRAVEYARD_KINDS


# --- frames in specs (ENG-72 M3) ---------------------------------------------------------------------------------------------

#: The param keys whose value is a target requirement (see `target_slots`).
KIND_SLOT_KEYS = _KIND_SLOT_KEYS


def _frame_key(frame: Frame) -> str:
    """A canonical text of a frame: equal frames give equal keys whatever their kind names."""
    return repr(frame.to_dict())


def _canonical_kinds() -> dict[str, str]:
    """Frame key -> the one kind string that names it (the shortest, then alphabetical: ``creature`` over
    ``creature_including_self``, ``graveyard_creature_or_land`` over ``graveyard_types_creature_land``).  31 frames have
    a second spelling; the frames are identical, so the choice cannot change what a requirement may name."""
    by_frame: dict[str, str] = {}
    for kind in sorted(every_kind(), key=lambda k: (len(k), k)):
        by_frame.setdefault(_frame_key(frame_for(kind)), kind)
    return by_frame


_CANONICAL: Optional[dict[str, str]] = None


def kind_synonyms() -> dict[str, str]:
    """Every kind string whose frame is also another kind's -> the canonical spelling (the 31 merges)."""
    return {kind: canonical_kind(frame_for(kind)) for kind in sorted(every_kind())
            if canonical_kind(frame_for(kind)) != kind}


def canonical_kind(frame: Frame) -> Optional[str]:
    """The kind string that names ``frame`` (the compatibility map read backwards), or ``None`` for a frame no kind names."""
    global _CANONICAL
    if _CANONICAL is None:
        _CANONICAL = _canonical_kinds()
    return _CANONICAL.get(_frame_key(frame))


def frame_of_value(value: Any) -> Frame:
    """The frame a slot value stands for: a `Frame`, a `Frame.to_dict()` mapping or a kind string.

    Raises ``ValueError`` for anything else, a kind no frame describes, or a mapping that is not a closed frame."""
    if isinstance(value, Frame):
        return value
    if isinstance(value, str):
        frame = frame_for(value)
        if frame is None:
            raise ValueError(f"no frame describes the target kind {value!r}")
        return frame
    return Frame.from_dict(value)


def frame_or_none(value: Any) -> Optional[Frame]:
    """`frame_of_value`, or ``None`` for a value that is no requirement (``None``, a referent word, an unknown name)."""
    if value is None:
        return None
    try:
        return frame_of_value(value)
    except (ValueError, TypeError):
        return None


def slot_kind(value: Any) -> Any:
    """The kind string a slot value spells.  A string passes through untouched (a kind or a referent word such as
    ``trigger_subject``; those are not requirements), ``None`` too; a frame mapping becomes the canonical kind that
    names it.  Raises ``ValueError`` for a malformed mapping or a frame no kind names (until ENG-72 M4 a requirement is
    one of the named frames)."""
    if value is None or isinstance(value, str):
        return value
    frame = frame_of_value(value)
    kind = canonical_kind(frame)
    if kind is None:
        raise ValueError("the frame matches no named target requirement")
    return kind


def _slot_cells(params: dict[str, Any]) -> list[tuple[str, dict[str, Any], str]]:
    """``(label, mapping, key)`` for every kind slot of one node's ``params``: the top-level slot keys, then the slots
    nested in a dict-valued param (`target_slots.NESTED_KIND_SLOTS`, labelled ``"outer.inner"``)."""
    cells = [(key, params, key) for key in KIND_SLOT_KEYS & params.keys()]
    for outer, inner in NESTED_KIND_SLOTS.items():
        value = params.get(outer)
        if isinstance(value, dict) and inner in value:
            cells.append((f"{outer}.{inner}", value, inner))
    return cells


def slot_problems(params: Any, effect_type: Optional[str] = None) -> list[tuple[str, str]]:
    """``(key, reason)`` for every kind-slot value in one effect node's ``params`` that is not exactly one of: a closed,
    named frame mapping, a named kind string (until M4), or a referent word (`target_slots.REFERENTS`) whose effect class
    reads it under this slot.  ``None`` is an unset slot.  The fail-closed check `slot_violations` applies to every
    effect node (and so `AbilitySpec.validate` and the coverage gate).

    ``effect_type`` is the node's type; with it a referent word must be one that type's class reads under that key (a
    word nothing reads is a false claim), without it any word of the vocabulary passes."""
    if not isinstance(params, dict):
        return []
    found: list[tuple[str, str]] = []
    for key, mapping, inner in _slot_cells(params):
        value = mapping[inner]
        if value is None:
            continue
        if isinstance(value, str):
            if frame_for(value) is not None:
                continue
            referent = REFERENTS.get(value)
            if referent is None:
                found.append((key, f"{value!r} is neither a target kind, a frame nor a referent word"))
            elif effect_type is not None and f"{effect_type}:{key}" not in referent.readers:
                found.append((key, f"no {effect_type!r} effect reads the referent word {value!r} under {key!r}"))
            continue
        if not isinstance(value, dict):
            found.append((key, f"a {type(value).__name__} is neither a target kind, a frame nor a referent word"))
            continue
        try:
            slot_kind(value)
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            found.append((key, str(error)))
    return found


def slot_violations(node: Any) -> list[tuple[str, str]]:
    """``("<type>.<key>", reason)`` for every kind slot under ``node`` that `slot_problems` rejects (shape-based, as
    `frame_check.frame_violations`: an `EffectSpec`, or the ``{"type", "params"}`` dict form, at any nesting)."""
    found: list[tuple[str, str]] = []

    def walk(item: Any) -> None:
        if isinstance(item, dict):
            kind, params = item.get("type"), item.get("params")
            if isinstance(kind, str) and isinstance(params, dict):
                found.extend((f"{kind}.{key}", reason) for key, reason in slot_problems(params, kind))
            for value in item.values():
                walk(value)
        elif isinstance(item, (list, tuple)):
            for value in item:
                walk(value)
        elif hasattr(item, "params") and hasattr(item, "type") and isinstance(item.type, str):
            if isinstance(item.params, dict):
                found.extend((f"{item.type}.{key}", reason) for key, reason in slot_problems(item.params, item.type))
            walk(item.params)
            walk(getattr(item, "condition", None))

    walk(node)
    return found


# --- the spec boundary (ENG-72 M3b) ----------------------------------------------------------------------------------------

_SLOT_FRAME_CACHE: dict[str, dict[str, Any]] = {}


def _slot_frame(kind: str) -> Optional[dict[str, Any]]:
    """A fresh ``Frame.to_dict()`` for ``kind``, or ``None`` when no frame describes it (a referent word, a sentinel)."""
    cached = _SLOT_FRAME_CACHE.get(kind)
    if cached is None:
        frame = frame_for(kind)
        if frame is None:
            return None
        cached = _SLOT_FRAME_CACHE[kind] = frame.to_dict()
    return copy.deepcopy(cached)  # specs are mutable and may be edited per card: never share one mapping between two slots


def frame_slots(params: dict[str, Any]) -> None:
    """Rewrite, in place, every kind string under a kind slot of one effect node's ``params`` into its frame mapping.

    A string no frame describes (``trigger_subject``, ``created``, ``$chosen_*``) and ``None`` stay as they are; so does a
    mapping already there.  Idempotent."""
    for _label, mapping, key in _slot_cells(params):
        value = mapping[key]
        if isinstance(value, str):
            frame = _slot_frame(value)
            if frame is not None:
                mapping[key] = frame


def frame_node(node: Any) -> None:
    """`frame_slots` over every effect node under ``node``: an `EffectSpec`, or the ``{"type", "params"}`` dict form, found by
    shape through any nesting (the same walk `AbilitySpec._clamp_nested` makes, so a body inside a modal option, a
    condition branch or a created trigger is reached too)."""
    if hasattr(node, "params") and hasattr(node, "type") and isinstance(node.params, dict):
        frame_slots(node.params)
        frame_node(node.params)
    elif isinstance(node, dict):
        if isinstance(node.get("type"), str) and isinstance(node.get("params"), dict):
            frame_slots(node["params"])
        for value in node.values():
            frame_node(value)
    elif isinstance(node, (list, tuple)):
        for item in node:
            frame_node(item)


def kind_names(node: Any) -> Any:
    """A deep copy of ``node`` with every frame under a kind slot written back as the canonical kind name that names it
    (the reading aid for code and tests that judge a spec by what it targets, not by how the frame is spelt).  A slot
    whose frame no kind names is left as the mapping."""
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in KIND_SLOT_KEYS and isinstance(value, dict):
                try:
                    out[key] = slot_kind(value)
                    continue
                except (ValueError, TypeError):
                    pass
            out[key] = kind_names(value)
            inner = NESTED_KIND_SLOTS.get(key)
            if inner is not None and isinstance(value, dict) and isinstance(value.get(inner), dict):
                try:
                    out[key][inner] = slot_kind(value[inner])
                except (ValueError, TypeError):
                    pass
        return out
    if isinstance(node, (list, tuple)):
        return type(node)(kind_names(item) for item in node)
    return copy.deepcopy(node)
