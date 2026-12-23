"""Targeting: what an effect may target and which targets are legal *now*.

Reference: RULE 115 (targets), RULE 601.2c (a spell can't be cast unless the
required number of legal targets is available), RULE 608.2b (on resolution a
spell/ability with no legal targets doesn't resolve).

An effect either **targets** ("deal 3 damage to *target* creature") or acts
**globally / on a fixed set** ("each player draws", "destroy all creatures",
"you gain 3 life"). This module is the one place that (a) names *what kind*
of target a targeting effect wants (`TargetSpec`) and (b) computes the
*currently legal* targets from a `GameState` (`legal_targets`). The engine
uses it to gate an action: if a spell needs a target and the board offers
none, the action is offered **locked** rather than castable — the offer-time
half of RULE 601.2c.

Kept dependency-light: it reads models and duck-types an effect's
``target_spec`` attribute, so `game/effects/core.py` can import `TargetSpec` from
here without a cycle.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, replace
from typing import Any, Callable, Optional, Union

from ..models.game.game_object import GameObject, Zone
from ..models.game.game_state import GameState
from ..models.game.player import Player
from ..models.cards import card_query
from ..parser.oracle import target_frames as tf
from ..parser.oracle.spec import TARGET_CHOOSER_OPPONENT
from . import combat
from .hexproof_from_quality import blocked_by_scoped_hexproof

#: The German stem a graveyard-union kind's label is built from, per card type (the union frames themselves are
#: `target_frames.GRAVEYARD_CLASSES`).
_GRAVEYARD_UNION_STEMS: dict[str, str] = {
    "artifact": "Artefakt", "battle": "Schlacht", "creature": "Kreaturen", "enchantment": "Verzauberungs",
    "instant": "Spontanzauber", "land": "Land", "planeswalker": "Planeswalker", "sorcery": "Hexerei",
}
assert tuple(_GRAVEYARD_UNION_STEMS) == tf.GRAVEYARD_UNION_CARD_TYPES  # the labels cover the frames' vocabulary


def _union_label(words: tuple[str, ...]) -> str:
    stems = [_GRAVEYARD_UNION_STEMS[w] for w in words]
    return f"{'-, '.join(stems[:-1])}- oder {stems[-1]}karte"


_GRAVEYARD_UNION_LABELS: dict[str, str] = {}
for _size in range(tf.GRAVEYARD_UNION_MIN_TYPES, len(_GRAVEYARD_UNION_STEMS) + 1):
    for _words in itertools.combinations(sorted(_GRAVEYARD_UNION_STEMS), _size):
        _GRAVEYARD_UNION_LABELS.setdefault(tf.union_class_key(_words), _union_label(_words))


#: RULE 702.5's "Enchant `<X>` or `<Y>`" compound quality (Swift
#: Reconfiguration, MEC-43 round 4E) — one predicate per word an Aura's
#: printed "Enchant" line can name, unioned by ``" or "`` in
#: `legal_targets`'s own ``attachment_kind == "enchant"`` branch above.
#: "vehicle" is a subtype word, not one of `Card`'s own main-type flags
#: (a Vehicle's *main* type is Artifact, already covered by "artifact"
#: here), so it's matched off the printed type line directly — the same
#: idiom `legal_targets`'s ``attached_aura_or_equipment_you_control``
#: branch already uses for "equipment"/"aura".
_ENCHANT_QUALITY_PREDICATES: dict[str, Any] = {
    "creature": lambda o: o.is_creature,
    "artifact": lambda o: bool(o.is_artifact),
    "enchantment": lambda o: bool(o.is_enchantment),
    "land": lambda o: o.is_land,
    "planeswalker": lambda o: o.is_planeswalker,
    "vehicle": lambda o: o.has_subtype("vehicle"),
    # PAR-323: "Enchant artifact or non-Aura enchantment" (Puppet Crafting).
    "non-aura enchantment": lambda o: bool(o.is_enchantment) and not o.has_subtype("aura"),
}


#: RULE 702.5 (PAR-323): "Enchant non-Wall creature" (Aggression, Consuming Ferocity, Krovikan Plague) -- a creature whose
#: subtypes lack the named one.
_ENCHANT_NON_SUBTYPE_RE = re.compile(r"^non-(?P<subtype>[a-z]+) creature$")


def enchant_union_predicate(quality: str) -> Optional[Callable[[Any], bool]]:
    """The host predicate of an "Enchant `<X>` or `<Y>`" quality (the union of each word's predicate), ``None`` when the
    quality is not such a union or names a word this table lacks (the caller then keeps its own reading)."""
    words = [w.strip() for w in quality.lower().split(" or ") if w.strip()]
    if len(words) < 2 or any(w not in _ENCHANT_QUALITY_PREDICATES for w in words):
        return None
    predicates = [_ENCHANT_QUALITY_PREDICATES[w] for w in words]
    return lambda o: any(p(o) for p in predicates)


def enchant_non_subtype_predicate(quality: str) -> Optional[Callable[[Any], bool]]:
    """The host predicate of an "Enchant non-<subtype> creature" quality, ``None`` for any other quality."""
    m = _ENCHANT_NON_SUBTYPE_RE.match(quality.strip().lower())
    if m is None:
        return None
    subtype = m.group("subtype")
    return lambda o: bool(o.is_creature) and not o.has_subtype(subtype)


#: `TargetSpec.max_mana_value` sentinels read off the ability's source power: "mana value less than or equal to ~'s
#: power" (Guardian Scalelord) and the strict "mana value less than ~'s power" (Narset, Enlightened Exile).
#: MEC-173: `max_mana_value` / `exact_mana_value` sentinels measured off the announced X when targets are offered.
X_LESS_THAN_BOUND = "x_less_than"
X_PLUS_ONE_BOUND = "x_plus_one"
#: PAR-353 (Thieving Skydiver): "target artifact with mana value X or less" where X is Kicker's own announced {X}
#: (`GameObject.kicker_x_paid`, RULE 702.33), a different X from the {X} of the spell's own mana cost.
KICKER_X_BOUND = "kicker_x"
SOURCE_POWER_BOUND = "source_power"
SOURCE_POWER_LESS_THAN_BOUND = "source_power_less_than"
#: PAR-295: "with lesser mana value" (Havi, Scrap Trawler) -- strictly below the mana value the creature that died / was
#: sacrificed had (RULE 608.2h / 113.7a last known information, the firing DIES/SACRIFICE event's ``mana_value``).
TRIGGER_MANA_VALUE_LESS_THAN_BOUND = "trigger_mana_value_less_than"

#: RULE 115.1/601.2c: the value of `TargetSpec.chooser` for "of an opponent's choice".
CHOOSER_OPPONENT = TARGET_CHOOSER_OPPONENT

#: Every target-kind string that has a frame (`target_frames.every_kind`): the hand-named kinds and the generated graveyard
#: family. A documentation set; `legal_targets` itself dispatches on the frame, and a string without one offers nothing.
ALLOWED_TARGET_KINDS: frozenset[str] = tf.every_kind()


#: German noun phrase per graveyard card class (`target_frames.CARD_CLASSES`) suffix, for `_graveyard_label`.
_GRAVEYARD_TYPE_LABELS: dict[str, str] = {
    **_GRAVEYARD_UNION_LABELS,  # the generated union labels; a hand label below wins for a named union
    "card": "Karte",
    "creature": "Kreaturenkarte",
    "land": "Landkarte",
    "artifact": "Artefaktkarte",
    "artifact_or_enchantment": "Artefakt- oder Verzauberungskarte",
    "artifact_or_creature": "Artefakt- oder Kreaturenkarte",
    "enchantment": "Verzauberungskarte",
    "planeswalker": "Planeswalkerkarte",
    "non_aura_enchantment": "Nicht-Aura-Verzauberungskarte",
    "instant_or_sorcery": "Spontanzauber- oder Hexereikarte",
    "instant": "Spontanzauberkarte",
    "permanent": "Karte eines bleibenden Kartentyps",
    "nonland_permanent": "Karte eines nichtländlichen bleibenden Kartentyps",
    "rebel_permanent": "Rebellenkarte",
    "mercenary_permanent": "Söldnerkarte",
    "zombie_card": "Zombiekarte",
    "creature_or_land": "Kreaturen- oder Landkarte",
    "nonland_card": "Nichtlandkarte",
    "nonlegendary_card": "nicht legendäre Karte",
    "non_dragon_creature": "Nicht-Drache-Kreaturenkarte",
    "aura_or_equipment": "Aura- oder Ausrüstungskarte",
    "equipment_or_vehicle": "Ausrüstungs- oder Fahrzeugkarte",
    "creature_or_vehicle": "Kreaturen- oder Fahrzeugkarte",
    "non_assassin_historic": "historische Nicht-Assassinen-Karte",
    "historic_card": "historische Karte",
    "legendary_creature": "legendäre Kreaturenkarte",
    "artifact_creature": "Artefaktkreaturenkarte",
    "spacecraft_card": "Raumschiffkarte",
    "creature_or_spacecraft": "Kreaturen- oder Raumschiffkarte",
    "non_doctor_permanent": "Karte eines bleibenden Kartentyps ohne Doktor-Untertyp",
    "equipment_instant_or_sorcery": "Ausrüstungs-, Spontanzauber- oder Hexereikarte",
    "noncreature_nonland": "Nichtkreatur-Nichtlandkarte",
    "noncreature_artifact": "Nichtkreatur-Artefaktkarte",
    "card_with_cycling": "Karte mit Cycling",
}
#: German "whose graveyard" phrase per graveyard pool scope (`target_frames.GRAVEYARD_SCOPE_PREFIXES`).
_GRAVEYARD_SCOPE_LABELS: dict[str, str] = {
    tf.SCOPE_YOU: "in deinem Friedhof",
    tf.SCOPE_ANY: "in einem Friedhof",
    tf.SCOPE_NOT_YOU: "im Friedhof eines Gegners",
    tf.SCOPE_DEFENDING: "im Friedhof des verteidigenden Spielers",
    tf.SCOPE_THAT_PLAYER: "im Friedhof dieses Spielers",
}


def _graveyard_label(kind: str) -> Optional[str]:
    """A `TargetSpec.label()` for a graveyard-family kind, or ``None`` for any other kind."""
    parts = tf.split_graveyard_kind(kind)
    if parts is None:
        return None
    prefix, suffix = parts
    type_label = _GRAVEYARD_TYPE_LABELS.get(suffix)
    if type_label is None:
        return None
    return f"{type_label} {_GRAVEYARD_SCOPE_LABELS[tf.GRAVEYARD_SCOPE_PREFIXES[prefix]]}"


@dataclass(frozen=True)
class TargetSpec:
    """One required target of a targeting effect (RULE 115.1).

    ``kind`` is one of `ALLOWED_TARGET_KINDS`; ``optional`` marks "up to
    ``count``" (RULE 115.1a's "up to one" generalized to "up to N"), which
    never locks a spell (fewer than ``count`` targets, including zero, is a
    legal choice). ``count`` is how many targets this one targeting effect
    wants — ``1`` for an ordinary single target, ``N`` for "N target
    creatures"/"choose N target X" (mandatory, ``optional=False``) or "up to
    N target X" (``optional=True``, 0..N).

    A single targeting effect consuming a flat resolved-targets list this
    way is the common case; when a spell/ability carries 2+ *different*
    targeting effects, each needing its own target, `StackItem.target_groups`
    partitions the list per effect instead (`game/rules_engine.py`'s
    `resolve_top_of_stack`/`_apply_effects_partitioned`) — a triggered
    ability's own target choice gathers one per effect automatically
    (`_continue_trigger_multi_target`), a spell/activated ability's caller
    may supply ``target_groups`` explicitly (the board UI does, since only
    it can say which *optional* requirement was declined), and otherwise
    `partition_targets` derives them from the flat, in-printed-order list.
    ``description`` is a short UI label.
    """

    kind: str = "any"
    optional: bool = False
    count: int = 1
    description: str = ""
    #: For ``kind="spell"`` only — a structured filter on *which* spells are
    #: legal targets (RULE 601.2c/115), e.g. ``{"noncreature": True}``,
    #: ``{"card_types": ["instant", "sorcery"]}``, ``{"mana_value": 2}``, or
    #: any combination — narrows "counter target noncreature spell" /
    #: "target instant or sorcery spell" / "target spell with mana value N"
    #: beyond the bare "target spell". ``single_target: True`` (Misdirection's
    #: "target spell **with a single target**") is checked against the stack
    #: item's own current ``targets`` count instead of the spell's printed
    #: characteristics, since it's a fact about the stack, not the card;
    #: ``targets_any`` (Rebuff the Wicked / Siren Stormtamer, "that targets you / a creature you control / a
    #: permanent you control") is the same kind of stack fact, a list from `target_frames.STACK_TARGET_CLASSES`
    #: read from the chooser's side (`_item_targets_any`, also applied to the ability half of a spell-or-ability
    #: pool); ``multicolored: True`` (RULE 105.2a) reads the spell's colours.
    #: ``None``/``{}`` means unfiltered.
    spell_filter: Optional[dict[str, Any]] = None
    #: A WUBRG colour letter (``"W"``/``"U"``/``"B"``/``"R"``/``"G"``)
    #: narrowing a ``"creature"``/``"permanent"``/``"any"`` target to that
    #: colour (RULE 105) — the old-templating "target blue permanent"/
    #: "target permanent if it's blue" color-hoser shape (Red Elemental
    #: Blast/Pyroblast), a battlefield-object sibling of ``spell_filter``'s
    #: own ``"color"`` key (the ``"spell"`` kind's equivalent — kept as a
    #: separate field since spells and permanents resolve through different
    #: `legal_targets` branches). ``None`` means unfiltered.
    color: Optional[str] = None
    #: An OR of 2+ WUBRG letters (RULE 105) — "target white **or** blue
    #: creature" (Rending Volley-shaped) — ``color``'s multi-letter
    #: sibling; the two are mutually exclusive per spec (the segmenter only
    #: ever emits one or the other), checked together by `_color_ok` below
    #: so every `color`-narrowed `legal_targets` branch gets this for free.
    #: ``None`` means unfiltered.
    colors: Optional[tuple[str, ...]] = None
    #: A mana-value cap on a ``"creature"``/``"permanent"`` target (RULE
    #: 115/601.2c, Abrupt Decay-shaped "target nonland permanent with mana
    #: value 3 or less") — checked at *offer* time (an over-cost permanent
    #: is never a legal target to begin with, not merely a no-op if chosen),
    #: mirroring ``color``'s narrowing. ``None`` means unfiltered.
    max_mana_value: Optional[int] = None
    #: The floor sibling of ``max_mana_value`` ("exile target permanent with mana value 4 or greater" —
    #: Despark, Kin-Tree Severance), gated by the same ``apply_max_mana_value`` frame flag.
    min_mana_value: Optional[int] = None
    #: The exact-match sibling of ``max_mana_value`` (PAR-74, Skyfire Kirin
    #: — "gain control of target creature with **that spell's** mana
    #: value") — a fixed mana value the target must equal, not a ceiling.
    #: Resolved the same "sentinel string → real int off `trigger_event`"
    #: way `max_mana_value`'s own ``"trigger_damage_amount"``/``"source_
    #: power"`` sentinels are (`legal_targets`'s dispatch, not this field's
    #: own concern) — a bare int is accepted too, for symmetry, though no
    #: real card has needed a literal-int "exactly N" target bound yet.
    #: ``None`` means unfiltered. Gated by the same ``apply_max_mana_value``
    #: frame flag as ``max_mana_value`` — any frame that cares about a
    #: target's mana value at all cares about both comparisons.
    exact_mana_value: Optional[Union[int, str]] = None
    #: A power/toughness/keyword quality filter on a ``"creature"``/
    #: ``"permanent"`` target (RULE 115/601.2c, "destroy target creature
    #: with power 4 or greater"/"…with flying"-shaped) — checked at offer
    #: time, mirroring ``color``/``max_mana_value``. Keys (all optional,
    #: AND-combined): ``min_power``/``max_power``/``min_toughness``/
    #: ``max_toughness`` (int) and ``keyword`` (a single `combat.has`
    #: keyword string). ``None`` means unfiltered.
    creature_filter: Optional[dict[str, Any]] = None
    #: RULE 115.1a's fixed/"up to N" ``count`` generalizes to N independent
    #: targets, but says nothing about how those N targets relate to each
    #: other — this is the one such cross-target constraint modeled so far
    #: (Run Away Together/Protector of the Wastes-shaped "N target
    #: creatures/permanents controlled by **different players**"): every
    #: chosen target must have a different controller from every other one
    #: chosen for this same requirement. Unlike every other field above
    #: (checked per-candidate, independent of what else was picked), this is
    #: enforced at *offer* time across rounds, not per-candidate — see
    #: `legal_targets`'s docstring and `gameBoardView.js`'s
    #: `expandMultiTargetRequirements`, which excludes an already-picked
    #: round's controller from later rounds' options the same way it
    #: already excludes an already-picked *object* (`excludePicked`).
    #: ``False`` means unrestricted (independent picks, the overwhelming
    #: common case). Only meaningful with ``count >= 2``.
    distinct_controllers: bool = False
    #: RULE 109.5 / 115.1: this requirement's own phrase says "another"/"other"/"any other" (or "other than ~"), so the
    #: ability's own source is not a legal choice. Everything else offers its source: a plain "target creature" on a
    #: creature's own ability can name that creature (RULE 603.3d even needs it to when it is the only legal target).
    #: Set from the parser's ``excludes_source`` marker by `mark_source_exclusion`, per requirement.
    exclude_source: bool = False
    #: RULE 109.5's "**another** target creature" when "another" is relative
    #: to a *different requirement's* pick rather than to the ability's own
    #: source — "target creature you control fights **another** target
    #: creature" (Pit Fight, Ulvenwald Tracker, Domri Rade). The source-
    #: relative reading is `exclude_source` above; this one can't be
    #: answered per-candidate, because what it excludes is whatever the
    #: *other* requirement of the same cast ends up choosing. Like
    #: ``distinct_controllers`` it is therefore an **offer-time, across-
    #: rounds** constraint (`gameBoardView.js` drops every already-picked
    #: object from a flagged requirement's pool), with a resolve-time
    #: backstop in the effect itself (`effects.FightEffect` won't let one
    #: creature fight itself when the clause said "another"), since nothing
    #: server-side re-validates a submitted target list.
    distinct_from_others: bool = False
    #: ``count`` read off the board at *announce* time instead of being fixed
    #: at parse time (RULE 601.2c — the number of targets is chosen as the
    #: spell/ability is put on the stack, so it may depend on state that
    #: didn't exist when the card was bound). Two real shapes, both in the
    #: goad pool: "goad up to **X** target creatures your opponents control"
    #: where X is the monstrosity that just happened (Death Kiss), and "**for
    #: each opponent**, goad up to one target creature that player controls"
    #: (4 cards), which is one requirement of "as many as there are
    #: opponents" with `distinct_controllers` doing the "that player" half.
    #: See `TARGET_COUNT_SELECTORS`. ``None`` (the common case) keeps
    #: ``count`` exactly as printed.
    #: PAR-284 milestone 22: may also be a structured count selector dict (`continuous.count_selector`'s
    #: ``{"zone", "of", "filter"}`` / ``{"terms", "plus"}`` forms) -- "return up to X target creatures ..., where X is 1
    #: plus the number of cards named ~ in all graveyards as you cast this spell" (Aether Burst) -- or a
    #: ``{"kind": "trigger_event", "field", "event"}`` payload read off the event that fired the trigger (Elrond, Master
    #: of Healing: "up to X target creatures, where X is the number of cards looked at while scrying this way").
    #: `resolved_count` reads both as the spell / ability is announced (RULE 601.2c), never later.
    count_selector: Optional[Union[str, dict[str, Any]]] = None
    #: A creature-subtype filter on a `_GRAVEYARD_TARGET_KINDS` target
    #: (Morcant's Loyalist's "return **another target Elf** card from your
    #: graveyard to your hand") — narrows the kind's own card-type filter
    #: (e.g. ``graveyard_creature``) by a tribal subtype, lower-cased to
    #: match `_has_subtype`'s own convention. ``None`` means unfiltered.
    #: Only meaningful for a graveyard kind; ignored elsewhere.
    subtype: Optional[str] = None
    #: RULE 205.4a supertype exclusion — "target **nonlegendary** creature
    #: card from your graveyard" (Persist). Like ``subtype``, only wired for
    #: the `_GRAVEYARD_TARGET_KINDS` branch today (the only printed shape
    #: that needs it); ignored elsewhere.
    exclude_legendary: bool = False
    # A player target restricted to the player whose turn is in progress.
    active_player_only: bool = False
    #: Best-effort "is this target on the receiving end of something good or
    #: bad" hint — ``"harmful"``/``"beneficial"``/``None`` (no opinion).
    #: Not rules data and never read by the engine itself: stamped by
    #: `spell_target_specs`/`ability_target_specs` from the owning
    #: `GameEffect.target_polarity()` (see `game/effects/core.py`) purely so
    #: `services/bots.py`'s `GreedyBot` can point a removal spell at an
    #: opponent's permanent and a pump spell at its own — see that method's
    #: docstring for the classification and its documented blind spots.
    polarity: Optional[str] = None
    #: ENG-30: RULE 601.2c's third target-count shape — a genuine *range*,
    #: "N or M target X" (at least ``count``, at most ``count_max`` — unlike
    #: ``optional``'s "up to N" the minimum here is never 0, so declining
    #: below ``count`` isn't legal and the requirement still locks a cast
    #: when fewer than ``count`` legal targets exist). ``None`` (the default)
    #: means the ordinary fixed/``optional`` shapes above apply unchanged;
    #: only meaningful when it's a genuine value greater than ``count``.
    #: Read by `effective_count` (the resolve-time slicing cap every
    #: `game/effects/core.py` consumer uses instead of ``count`` directly),
    #: `expand_counts` (which rounds are mandatory vs. declinable) and
    #: `requirements_with_targets`/`gameBoardView.js` (how many rounds to
    #: offer, and where the "stop early" boundary sits).
    count_max: Optional[int] = None
    # Ability identity is independent of the source object's zone (e.g. a stack/graveyard ability).
    ability_source: bool = False
    #: RULE 113.7a / 601.2c: "target activated ability from an artifact source" (Rust) -- which *source* the
    #: targeted stack ability may have: ``{"card_types": [...]}`` (an OR over current type words of the source) or
    #: ``{"colorless": True}`` (RULE 105.2c). Only the ``ability``-family kinds read it. ``None`` = unfiltered.
    stack_source_filter: Optional[dict[str, Any]] = None
    any_number: bool = False
    #: RULE 601.2c: all cards chosen for this occurrence share one graveyard.
    same_graveyard: bool = False
    #: RULE 205.3m / 601.2c: "N target creatures that share a creature type" (Secret Tunnel) — a cross-target
    #: relation, see `shared_type_targets.targets_share_creature_type`.
    shared_creature_type: bool = False
    #: RULE 601.2c / 115: a cross-target relation the picks of one occurrence must satisfy together, one of
    #: `shared_type_targets.GROUP_RELATIONS` ("share no creature types" -- Rivals' Duel; "equal toughness" -- V.A.T.S.).
    #: Enforced like `shared_creature_type`, through `target_group_within_budget`.
    group_relation: Optional[str] = None
    #: RULE 601.2c / 115: "target opponent who has more life than you do as you activate this ability" (the Keeper
    #: cycle) -- ``{"measure": <PLAYER_MEASURES key>, "relation": "more" | "fewer", "margin": N}``. It narrows the
    #: opponents offered when the target is announced and is *not* re-judged as the ability resolves
    #: (`_announce_relative`): "as you activate" fixes the comparison to that moment.
    player_relation: Optional[dict[str, Any]] = None
    total_power_max: Optional[int] = None
    total_mana_value_max: Optional[int] = None
    #: RULE 601.2c: "target creature cards that each have a different mana value" (Agadeem's Awakening) -- no two picks
    #: for this occurrence share a mana value.
    distinct_mana_values: bool = False
    #: RULE 601.2b/c (MEC-85): the name of a cast-time-conditional flag
    #: (see `_cast_time_flag` just below) that, when true for this
    #: requirement's own spell/ability ``source``, drops every narrowing
    #: filter above (`max_mana_value`, `creature_filter`, `color`,
    #: `colors`) back to unfiltered for this one requirement — "Exile
    #: target creature **with mana value 3 or less**. If this spell was
    #: cast using teamwork, instead exile target creature[.]" (Cruel
    #: Alliance) / "Choose target creature card in your graveyard **with
    #: mana value 4 or less**. If this spell was cast using teamwork,
    #: instead choose target creature card in your graveyard[.]" (Too Evil
    #: to Stay Dead). An additional cost like Teamwork is chosen and paid
    #: (RULE 601.2b) before targets are chosen (RULE 601.2c), so *which*
    #: filter applies is already decided by the time targets are offered —
    #: answerable here at offer time, unlike a flat-magnitude "instead"
    #: override (`DealDamageEffect.amount_if_teamwork`), which has no
    #: target-legality question to resolve and stays a resolve-time trick.
    #: ``None`` (the default) means the filters above always apply.
    unless_flag: Optional[str] = None
    #: "Exile target artifact or enchantment. If this spell was kicked, exile target nonland permanent instead."
    #: (Tear Asunder) — ``{"flag": <a `_cast_time_flag` name>, "kind": <the replacement target kind>}``: when the flag
    #: is set for this spell the *kind* of target changes (kicker is paid, RULE 601.2b, before targets are chosen,
    #: RULE 601.2c). The sibling of `unless_flag`, which only drops narrowing filters, never changes the kind.
    kind_if_flag: Optional[dict[str, str]] = None
    #: PAR-123: "…target creature you control **other than that creature**" — the object that fired
    #: the group trigger this ability is on is not a legal choice (`legal_targets` drops it).
    excluding_trigger_subject: bool = False
    #: PAR-243: the firing event's field that names the excluded object. ``None`` keeps `legal_targets`' historic
    #: ``instance_id`` / ``source_id`` guess; a recipient-side DAMAGE head names it ``target_id`` (the damaged
    #: permanent, while ``source_id`` is the damage source).
    excluding_trigger_subject_key: Optional[str] = None
    #: PAR-130: "**for each opponent**/**for each player**, `<verb>` [up to 1]
    #: target `<X>` **that player** controls" — one requirement per player
    #: (`PER_PLAYER_SCOPES`), each scoped to that player's permanents.
    #: `expand_counts` splits it into one round per player with
    #: ``scoped_player_id`` set; a round whose player controls nothing legal
    #: is skipped rather than dropping the whole ability (RULE 601.2c: no
    #: target is chosen for that player). ``None`` = an ordinary requirement.
    per_player: Optional[str] = None
    #: The player one expanded `per_player` round is scoped to — read by the
    #: ``SCOPE_THAT_PLAYER`` frames ahead of the trigger event's antecedent.
    scoped_player_id: Optional[str] = None
    #: Runtime pools for "target card exiled this way"; identity includes its zone stay (RULE 400.7).
    object_ids: Optional[tuple[int, ...]] = None
    zone_incarnations: Optional[dict[int, int]] = None
    #: A preceding target requirement supplies this spec's "that player"
    #: antecedent.  This is stamped only after the full ordered requirement
    #: list is known; a standalone spec therefore remains fail-closed.
    prior_target_antecedent: bool = False
    #: MEC-118, RULE 115.1/601.2c: "target `<X>` **of an opponent's choice**" -- a player other than the spell's
    #: controller picks this requirement's target as the spell or ability is put on the stack.  ``CHOOSER_OPPONENT``
    #: is the only chooser printed so far.  The controller never sees the requirement in the offer
    #: (`requirements_with_targets`); the engine opens the choice for the chosen opponent after announcement
    #: (`RulesEngine._begin_opponent_targets`).  ``None`` is an ordinary requirement the controller answers.
    chooser: Optional[str] = None
    #: "...of an opponent's choice **they control**" (Evangelize, Preacher, Arena): the target must also be controlled
    #: by the opponent who chose it, which only the chosen opponent's own offer can express.
    chooser_controls: bool = False

    def __post_init__(self) -> None:
        # ENG-72 M3b: a spec states a requirement as a frame mapping; ``kind`` stays the kind string that names the same
        # frame (until M4 moves the readers of ``kind`` onto frames), so a raw spec param may be passed straight in.
        if isinstance(self.kind, dict):
            object.__setattr__(self, "kind", tf.slot_kind(self.kind))
        if self.count == X_TARGET_COUNT or self.count_max == X_TARGET_COUNT:
            # RULE 601.2b / 107.3: a variable "X target" count is announced with the spell, so it is the cast {X}
            # (`TARGET_COUNT_SELECTORS`), never a number to compare or slice before that. Normalised here so every
            # reader of ``count`` / ``count_max`` sees an int and `resolved_count` supplies the announced value.
            object.__setattr__(self, "count", X_TARGET_RESOLVE_CAP)
            object.__setattr__(self, "count_max", None)
            if self.count_selector is None:
                object.__setattr__(self, "count_selector", "source_x_paid")

    @property
    def frame(self) -> Optional[tf.Frame]:
        """The requirement's structure (ENG-72 M4): every decision reads this, never the ``kind`` name.  ``kind`` is the
        display / wire name of the same frame (the compatibility map); ``None`` for a kind no frame describes."""
        return tf.frame_for(self.kind)

    @property
    def effective_count(self) -> int:
        """The largest number of targets this spec could ever resolve to —
        ``count_max`` when set (a genuine range), else the plain ``count``.
        This, not ``count``, is the right cap for slicing a shared
        ``targets`` list at resolution time (`effects._chosen_targets` and
        its callers): for a range spec ``count`` is the RULE 601.2c
        *minimum*, and a shorter cap would silently drop a legally chosen
        target above the minimum."""
        if self.per_player in PER_PLAYER_SCOPES:
            return PER_PLAYER_TARGET_CAP
        return self.count_max if self.count_max is not None else self.count

    def label(self) -> str:
        return self.description or _graveyard_label(self.kind) or {
            "any": "beliebiges Ziel",
            "creature": "Kreatur",
            "permanent": "bleibende Karte",
            "artifact": "Artefakt",
            "enchantment": "Verzauberung",
            "land": "Land",
            "player": "Spieler",
            "player_dealt_combat_damage_by_source":
                "Spieler, dem diese Karte in diesem Zug Kampfschaden zugefügt hat",
            "spell": "Zauberspruch",
            "ability": "aktivierte oder ausgelöste Fähigkeit",
            "activated_ability": "aktivierte Fähigkeit",
            "ability_you_control": "aktivierte oder ausgelöste Fähigkeit, die du kontrollierst",
            "triggered_ability_you_control": "ausgelöste Fähigkeit, die du kontrollierst",
            "spell_or_ability": "Zauberspruch oder Fähigkeit",
            "creature_you_control": "Kreatur unter deiner Kontrolle",
            "other_creature_you_control": "andere Kreatur unter deiner Kontrolle",
            "other_creature": "andere Kreatur",
            "creature_or_enchantment_you_control": "Kreatur oder Verzauberung unter deiner Kontrolle",
            "creature_or_land_you_control": "Kreatur oder Land unter deiner Kontrolle",
            "creature_or_vehicle_you_control": "Kreatur oder Fahrzeug unter deiner Kontrolle",
            "vehicle": "Fahrzeug",
            "player_other_than_event_player": "anderer Spieler",
            "other_vehicle_you_control": "anderes Fahrzeug unter deiner Kontrolle",
            "another_creature_or_land_you_control": "andere Kreatur oder Land unter deiner Kontrolle",
            "another_creature_or_planeswalker_you_control":
                "andere Kreatur oder Planeswalker unter deiner Kontrolle",
            "planeswalker_you_control": "Planeswalker unter deiner Kontrolle",
            "planeswalker_you_dont_control": "Planeswalker unter der Kontrolle eines Gegners",
            "targetable_creature_or_planeswalker_you_control":
                "Kreatur oder Planeswalker unter deiner Kontrolle",
            "artifact_creature_or_land_you_control": "Artefakt, Kreatur oder Land unter deiner Kontrolle",
            "permanent_you_own": "Permanent, das du besitzt",
            "nontoken_creature_you_own": "Kreatur (kein Spielstein), die du besitzt",
            "other_creature_you_own": "Andere Kreatur, die du besitzt",
            "non_human_creature_you_own": "Nicht-Mensch-Kreatur, die du besitzt",
            "creature_you_dont_control": "Kreatur, die du nicht kontrollierst",
            "artifact_you_dont_control": "Artefakt, das du nicht kontrollierst",
            "token": "Spielstein",
            "token_you_control": "Spielstein unter deiner Kontrolle",
            "artifact_you_control": "Artefakt unter deiner Kontrolle",
            "noncreature_artifact_you_control": "Nichtkreatur-Artefakt unter deiner Kontrolle",
            "nontoken_artifact_you_control": "Artefakt (kein Spielstein) unter deiner Kontrolle",
            "enchantment_you_control": "Verzauberung unter deiner Kontrolle",
            "non_aura_enchantment_you_control": "Nicht-Aura-Verzauberung unter deiner Kontrolle",
            "artifact_or_enchantment_you_control": "Artefakt oder Verzauberung unter deiner Kontrolle",
            "enchantment_you_dont_control": "Verzauberung, die du nicht kontrollierst",
            "artifact_or_enchantment_you_dont_control":
                "Artefakt oder Verzauberung, das du nicht kontrollierst",
            "artifact_or_creature_you_dont_control":
                "Artefakt oder Kreatur, das du nicht kontrollierst",
            "human_or_artifact_you_dont_control":
                "Mensch oder Artefakt, das du nicht kontrollierst",
            "artifact_creature_or_enchantment_you_dont_control":
                "Artefakt, Kreatur oder Verzauberung, das du nicht kontrollierst",
            "artifact_or_enchantment": "Artefakt oder Verzauberung",
            "artifact_or_creature": "Artefakt oder Kreatur",
            "artifact_or_creature_you_control": "Artefakt oder Kreatur unter deiner Kontrolle",
            "spell_or_creature": "Zauberspruch oder Kreatur",
            "spell_or_permanent": "Zauberspruch oder bleibende Karte",
            "spell_or_nonland_permanent": "Zauberspruch oder nichtländliche bleibende Karte",
            "creature_or_spacecraft": "Kreatur oder Raumschiff",
            "commander_entered_this_turn": "Commander, der in diesem Zug ins Spiel kam",
            "artifact_enchantment_or_tapped_creature_you_dont_control":
                "Artefakt, Verzauberung oder getappte Kreatur eines Gegners",
            "spell_nonland_permanent_or_graveyard_card":
                "Zauberspruch, nichtländliche bleibende Karte oder Karte in einem Friedhof",
            "creature_or_any_graveyard_creature": "Kreatur im Spiel oder Kreaturenkarte in einem Friedhof",
            "permanent_or_suspended_card": "bleibende Karte oder ausgesetzte Karte",
            "permanent_with_time_counter_or_suspended_card": "bleibende Karte mit Zeitmarke oder ausgesetzte Karte",
            "artifact_creature_or_enchantment": "Artefakt, Kreatur oder Verzauberung",
            "artifact_enchantment_or_nonbasic_land":
                "Artefakt, Verzauberung oder nichtgrundlegendes Land",
            "opponent": "Gegner",
            "opponent_or_planeswalker": "Gegner oder Planeswalker",
            "player_or_planeswalker": "Spieler oder Planeswalker",
            "permanent_or_player": "Bleibende Karte oder Spieler",
            "creature_planeswalker_or_player": "Kreatur, Planeswalker oder Spieler",
            "artifact_creature_planeswalker_or_opponent":
                "Artefakt, Kreatur, Planeswalker oder Gegner",
            "artifact_creature_enchantment_or_planeswalker":
                "Artefakt, Kreatur, Verzauberung oder Planeswalker",
            "creature_or_planeswalker": "Kreatur oder Planeswalker",
            "creature_or_planeswalker_you_dont_control":
                "Kreatur oder Planeswalker, die du nicht kontrollierst",
            "creature_or_planeswalker_you_control":
                "Kreatur oder Planeswalker unter deiner Kontrolle",
            "creature_or_planeswalker_that_player_controls":
                "Kreatur oder Planeswalker unter der Kontrolle dieses Spielers",
            "creature_that_player_controls":
                "Kreatur unter der Kontrolle dieses Spielers",
            "permanent_that_player_controls":
                "bleibende Karte unter der Kontrolle dieses Spielers",
            "nonland_permanent_that_player_controls":
                "bleibende Nichtland-Karte unter der Kontrolle dieses Spielers",
            "land_that_player_controls": "Land unter der Kontrolle dieses Spielers",
            "nonbasic_land_that_player_controls":
                "nichtgrundlegendes Land unter der Kontrolle dieses Spielers",
            "artifact_that_player_controls": "Artefakt unter der Kontrolle dieses Spielers",
            "enchantment_that_player_controls":
                "Verzauberung unter der Kontrolle dieses Spielers",
            "artifact_or_enchantment_that_player_controls":
                "Artefakt oder Verzauberung unter der Kontrolle dieses Spielers",
            "artifact_or_creature_that_player_controls":
                "Artefakt oder Kreatur unter der Kontrolle dieses Spielers",
            "equipment_that_player_controls":
                "Ausrüstung unter der Kontrolle dieses Spielers",
            "battle_or_opponent": "Schlacht oder Gegner",
            "creature_planeswalker_or_battle": "Kreatur, Planeswalker oder Schlacht",
            "attached_aura_or_equipment_you_control":
                "Aura oder Ausrüstung an einer Kreatur unter deiner Kontrolle",
            "land_you_control": "Land unter deiner Kontrolle",
            "other_land": "anderes Land",
            "other_land_you_control": "anderes Land unter deiner Kontrolle",
            "land_you_dont_control": "Land, das du nicht kontrollierst",
            "attached_equipment_you_control": "befestigte Ausrüstung unter deiner Kontrolle",
            "equipment_you_control": "Ausrüstung unter deiner Kontrolle",
            "aura_or_equipment_you_control": "Aura oder Ausrüstung unter deiner Kontrolle",
            "equipment": "Ausrüstung",
            "equipment_you_dont_control": "Ausrüstung, die du nicht kontrollierst",
            "nonbasic_land": "nichtgrundlegendes Land",
            "nonbasic_land_you_dont_control": "nichtgrundlegendes Land, das du nicht kontrollierst",
            "legendary_permanent": "legendäre bleibende Karte",
            "another_legendary_permanent_you_control": "andere legendäre bleibende Karte unter deiner Kontrolle",
            "snow_permanent": "Schnee-Permanent",
            "nonsnow_permanent": "Nicht-Schnee-Permanent",
            "snow_land": "Schneeland",
            "nonsnow_basic_land": "grundlegendes Nicht-Schnee-Land",
            "forest_you_control": "Wald unter deiner Kontrolle",
            "room": "Raum",
            "room_you_control": "Raum unter deiner Kontrolle",
            "creature_source_is_blocking": "Kreatur, die dies blockiert",
            "noncreature_nonland_permanent":
                "bleibende Karte, die weder Kreatur noch Land ist",
            "noncreature_permanent": "bleibende Karte, die keine Kreatur ist",
        }.get(self.kind, self.kind)


#: RULE 303.4 / 702.5a: the tail of an "Enchant <types> spell on the stack" quality (Animate Spell) -- the host is a
#: spell, not a permanent.
ENCHANT_STACK_SPELL_SUFFIX = " spell on the stack"


def enchant_stack_spell_filter(quality: str) -> Optional[dict[str, Any]]:
    """The `TargetSpec.spell_filter` of an "Enchant <type> [or <type>] spell on the stack" quality, else ``None``.

    RULE 303.4a / 702.5a: such an Aura's target is a spell on the stack, so it announces a "spell" target narrowed to
    the printed card types ("instant or sorcery") instead of a permanent."""
    quality = str(quality or "").strip().lower()
    if not quality.endswith(ENCHANT_STACK_SPELL_SUFFIX):
        return None
    words = [w.strip() for w in quality[: -len(ENCHANT_STACK_SPELL_SUFFIX)].split(" or ") if w.strip()]
    return {"card_types": words} if words else {}


def spell_target_specs(obj: GameObject) -> list[TargetSpec]:
    """The target requirements a spell announces, gathered from its effects.

    Most permanent spells (creature/artifact/…) have no `spell_effects` and so
    no requirements; an instant/sorcery contributes one `TargetSpec` per
    targeting effect it carries (``DealDamageEffect`` → "any", ``DestroyEffect``
    → "permanent", ``CounterSpellEffect`` → "spell"). Non-targeting effects
    (draw/gain-life/search/…) carry ``target_spec = None`` and add nothing.

    An Aura is the other permanent-spell exception (RULE 303.4a): it must
    target what it will enchant *as it's cast*. Most enchant qualities name
    permanents, while ``Enchant player`` names a player (Curse Auras), so the
    synthesized requirement follows the printed quality rather than assuming
    every Aura has a battlefield-object host.
    """
    specs: list[TargetSpec] = []
    # RULE 702.47c: a spliced card's text follows the host's own, so its requirements are announced after the host's (an
    # announced Splice is stamped on the spell by `game/splice.announced`).
    for effect in [*(getattr(obj, "spell_effects", []) or []), *(getattr(obj, "_splice_effects", None) or [])]:
        # `target_specs` (not ``target_spec``) so an effect that genuinely
        # needs two differently-typed targets in one clause announces both
        # — see `game/effects/core.py`'s `GameEffect.extra_target_specs`.
        specs.extend(stamped_specs(effect))
    if not specs and "enchant" in (getattr(obj, "parametric_keywords", None) or {}):
        enchant = (getattr(obj, "parametric_keywords", None) or {}).get("enchant") or {}
        quality = str(enchant.get("quality", "")).strip().lower()
        stack_filter = enchant_stack_spell_filter(quality)
        if stack_filter is not None:
            # RULE 303.4a: an Aura that enchants a spell on the stack targets that spell as it is cast.
            return _mark_prior_target_antecedents(
                [TargetSpec(kind="spell", description="zu verzaubernder Zauberspruch", spell_filter=stack_filter or None)]
            )
        specs.append(
            TargetSpec(
                kind="player" if quality == "player" else "opponent" if quality == "opponent" else "permanent",
                description="zu verzauberndes Ziel",
                polarity=_aura_enchant_polarity(obj),
            )
        )
    return _mark_prior_target_antecedents(specs)


def _with_polarity(spec: TargetSpec, polarity: Optional[str]) -> TargetSpec:
    """``spec``, tagged with ``polarity`` unless it already carries its own
    (none currently do — every `TargetSpec` is built without one and picks
    it up here from its owning effect — but a future one that sets it
    explicitly should win)."""
    if polarity is None or spec.polarity is not None:
        return spec
    return replace(spec, polarity=polarity)


def _excludes_source(spec: "TargetSpec", obj: Any, source: Optional[GameObject]) -> bool:
    """Whether ``obj`` is the ability's own source and ``spec`` is an "another"/"other" requirement (RULE 109.5)."""
    return spec.exclude_source and obj is source


def mark_source_exclusion(effect: Any) -> None:
    """Apply the parser's ``excludes_source`` marker (BUG-57) to the requirement(s) of ``effect`` that carry the phrase.

    RULE 109.5 / 115.1: a requirement whose own phrase says "another"/"other" never offers the ability's source;
    a plain one in the same effect does. One requirement: that one. Several: the ones the structure marks as
    "another" (`TargetSpec.distinct_from_others`, a fight's second target); a multi-requirement effect whose
    structure does not say keeps the conservative reading and excludes the source from every requirement."""
    if effect.target_spec is None:
        return  # a wrapper (seq/optional/...) announces its body's requirements; the body was marked when it was built
    specs = [effect.target_spec, *effect.extra_target_specs]
    marked_by_structure = [i for i, spec in enumerate(specs) if spec.distinct_from_others]
    if len(specs) > 1 and marked_by_structure:
        chosen = set(marked_by_structure)
    else:
        chosen = set(range(len(specs)))
    effect.target_spec = replace(effect.target_spec, exclude_source=effect.target_spec.exclude_source or 0 in chosen)
    effect.extra_target_specs = tuple(
        replace(spec, exclude_source=spec.exclude_source or (index + 1) in chosen)
        for index, spec in enumerate(effect.extra_target_specs)
    )


def stamped_specs(effect: Any, *, polarity: bool = True, ability_source: bool = False) -> list[TargetSpec]:
    """``effect``'s requirements in printed order, tagged with its polarity and, for an effect carrying
    ``target_chooser`` ("of an opponent's choice", MEC-118), its chooser.

    ``target_chooser_slots`` narrows the chooser to some of the effect's own requirements ("tap target creature you
    control and target creature of an opponent's choice they control": only the second is the opponent's)."""
    hint = effect.target_polarity() if polarity else None
    chooser = getattr(effect, "target_chooser", None)
    slots = getattr(effect, "target_chooser_slots", None)
    stamped: list[TargetSpec] = []
    for index, spec in enumerate(getattr(effect, "target_specs", None) or []):
        spec = replace(_with_polarity(spec, hint), ability_source=ability_source)
        if spec.total_mana_value_max == "x":
            # "…with total mana value X or less" (Rampaging Yao Guai): the aggregate bound (RULE 601.2c) is the {X} the
            # source was cast with (RULE 107.3), fixed here so every budget check below compares plain integers.
            spec = replace(spec, total_mana_value_max=int(getattr(getattr(effect, "source", None), "x_paid", 0) or 0))
        if chooser and (slots is None or index in slots):
            spec = replace(spec, chooser=chooser, chooser_controls=bool(getattr(effect, "target_chooser_controls", False)))
        stamped.append(spec)
    return stamped


def _aura_enchant_polarity(obj: GameObject) -> Optional[str]:
    """Best-effort polarity for an Aura's synthesized "enchant" target (the
    branch above this fires for an Aura whose whole ability is a static —
    Rancor, Pacifism — so there's no `EffectSpec`/`GameEffect` clause to ask
    `target_polarity()`). Reads the Aura's own bound layer-7 P/T static on
    ``attached_permanent`` (bound at load time regardless of zone, so this
    works before the Aura is even cast): a positive P/T grant is a buff
    (beneficial to whatever it's attached to), a negative one a curse
    (harmful). An Aura with no P/T clause at all (Pacifism-shaped
    keyword-only curses) reads ``None`` — which leaves `GreedyBot`'s
    existing "prefer an opponent's permanent" default in place, and that
    default happens to be right for exactly this case.
    """
    for effect in getattr(obj, "static_effects", None) or []:
        if getattr(effect, "affects", None) != "attached_permanent":
            continue
        if effect.layer not in ("pt_set", "pt_mod", "pt_cda"):
            continue
        power = effect.params.get("power", 0) or 0
        toughness = effect.params.get("toughness", 0) or 0
        if power < 0 or toughness < 0:
            return "harmful"
        if power > 0 or toughness > 0:
            return "beneficial"
    return None


def _is_human(obj: "GameObject") -> bool:
    """RULE 205.3m: whether ``obj`` currently has the Human creature type —
    layer-4 aware, via a function-scoped import of `game/continuous.py`
    (which imports `game/effects/core.py`, which imports this module, so a
    module-level import would cycle)."""
    from . import continuous

    return continuous.has_subtype(obj, "Human")


def _color_ok(spec: "TargetSpec", obj_colors: Any) -> bool:
    """``TargetSpec.color``/``colors`` narrowing, combined — unfiltered if
    neither is set, single-letter membership if ``color`` is, OR-membership
    if ``colors`` is (the two are mutually exclusive per spec)."""
    if spec.color and spec.color not in obj_colors:
        return False
    if spec.colors and not (set(spec.colors) & set(obj_colors)):
        return False
    return True


def _targetable_by(
    obj: GameObject, source: Optional[GameObject], controller_id: Optional[str] = None,
    state: Optional[GameState] = None,
) -> bool:
    """Whether ``obj`` is a legal target/attachment host for ``source`` under
    protection and hexproof (RULE 702.16b/e: protection prevents being
    targeted by, or enchanted/equipped/fortified by, a source of the stated
    quality; RULE 702.11b: hexproof prevents being targeted by a spell/
    ability an *opponent* controls — unlike protection, a controller's own
    spells/abilities can still target their own hexproof permanent)."""
    if source is None:
        return True
    if combat.is_protected_from(obj, source, source_controller_id=controller_id):
        return False
    # RULE 609.4 (Glaring Spotlight, Kaya, Detection Tower): this controller's spells and abilities may target the
    # permanent "as though it didn't have hexproof" -- every hexproof form below, shroud and protection stay.
    from . import continuous  # function-scoped: continuous imports this module

    ignore_hexproof = state is not None and continuous.hexproof_ignored_for(state, source.controller_id, obj)
    if not ignore_hexproof and combat.has_hexproof(obj) and obj.controller_id != source.controller_id:
        # RULE 702.11d: printed "hexproof from <quality>" only excludes that
        # quality. A separate blanket grant still protects against every source.
        quality = str((getattr(obj, "parametric_keywords", {}).get("hexproof") or {}).get("quality") or "").lower()
        blanket_grant = "hexproof" in (set(getattr(obj, "granted_keywords", ())) | set(getattr(obj, "temp_keywords", ())))
        if not quality or blanket_grant:
            return False
        qualities = {combat._COLOUR_WORDS.get(quality, quality)}
        if (combat.protection_qualities_cover(qualities, source)
                or quality == "multicolored" and len(source.colors) > 1
                or quality == "monocolored" and len(source.colors) == 1):
            return False
    # "…has hexproof from each of its colors." (Tam, Mindful First-Year) — hexproof only against an
    # opponent's source that shares a color with ``obj`` (RULE 702.11d, "hexproof from <quality>"),
    # carried as the synthetic keyword ``hexproof_from_own_colors`` the grant stamps on the object.
    if (
        not ignore_hexproof
        and "hexproof_from_own_colors" in combat._obj_keywords(obj)
        and obj.controller_id != source.controller_id
        and (set(getattr(source, "colors", None) or set()) & set(getattr(obj, "colors", None) or set()))
    ):
        return False
    if not ignore_hexproof and blocked_by_scoped_hexproof(obj, source):  # RULE 702.11d: "hexproof from instants" (Elenda)
        return False
    # RULE 702.18b: shroud can't be targeted by *any* spell or ability,
    # its own controller's included — no opponent-scoping, unlike hexproof
    # just above (PAR-22).
    if combat.has_shroud(obj):
        return False
    # "Creatures you control can't be the targets of blue or black spells
    # this turn." (Autumn's Veil, MEC-41) — narrower than hexproof (spells
    # only, never abilities) and unlike protection/hexproof above, not
    # scoped to an *opponent's* source (the printed text has no "your
    # opponents control" qualifier). No activated/triggered ability in this
    # engine has its own source's ``zone`` be anything but the permanent it
    # lives on (almost always the battlefield), so "not a battlefield
    # permanent" is this engine's proxy for "is a spell being cast" — the
    # same simplification every X-cost-target gap in this file already
    # accepts rather than threading a genuine ``is_spell`` flag through
    # every one of `legal_targets`' many call sites.
    # RULE 115.4 (not RULE 702.11b): "can't be the target of spells or abilities your opponents control this turn"
    # (Vines of Vastwood) restricts targeting exactly as hexproof does, but is no keyword, so `combat.has_hexproof`
    # and lose-hexproof effects never see it. Opponent-scoped: its controller's own sources can still target it.
    if getattr(obj, "temp_cant_be_target_of_opponents", False) and obj.controller_id != source.controller_id:
        return False
    restricted_colors = getattr(obj, "temp_cant_be_target_of_spell_colors", None)
    if restricted_colors and source.zone != Zone.BATTLEFIELD:
        if set(getattr(source, "colors", None) or set()) & restricted_colors:
            return False
    return True


def _creature_matches_filter(
    obj: GameObject,
    filt: dict[str, Any],
    reference: Optional[GameObject] = None,
    state: Optional[GameState] = None,
    trigger_event: Optional[Any] = None,
    controller_id: Optional[str] = None,
) -> bool:
    """Whether ``obj`` satisfies a `TargetSpec.creature_filter` (see its
    docstring for the key vocabulary).

    Delegates to `combat.matches_object_filter`, which owns the same key
    vocabulary for RULE 509.1b's qualified blocking restrictions ("can't be
    blocked by creatures with power 2 or less") — one predicate rather than
    two that can drift. That superset also understands subtype/colour/
    card-type/relative-power keys this field's own docstring doesn't
    advertise. ``reference``/``state`` are the comparison anchors the
    relative keys need (``power_vs_reference`` — Mentor's "with lesser
    power", PAR-24 — and ``power_lt_count_selector``); passed through from
    the ``creature`` branch, ``None`` elsewhere (no `TargetSpec` outside
    that branch sets a relative key).
    """
    # A current-combat role is orthogonal to `combat.matches_object_filter`'s
    # printed-characteristic vocabulary. Keep it structural so callers can
    # use the ordinary ``creature`` target frame (Iconic Shield's "another
    # target attacking creature") rather than adding a name branch.
    # "target **nonattacking** creature" (Alarum) is ``attacking: False`` — enforced here too, since this
    # key is handled structurally rather than by `combat.matches_object_filter`.
    if "attacking" in filt and bool(filt["attacking"]) != bool(obj.attacking):
        return False
    # "…that's attacking you" (PAR-141, Snow Fortress) — RULE 506.2: it attacks the ability's controller.
    if filt.get("attacking_you"):
        defender = getattr(obj, "combat_defender", None) or {}
        if (
            reference is None or not obj.attacking
            or defender.get("kind") != "player" or defender.get("id") != reference.controller_id
        ):
            return False
    # "…choose target nontoken creature that's attacking that player." (Echoing Assault) — attacking the player the
    # firing `PLAYER_ATTACKED`/attack event names (`defending_player_id`).
    if filt.get("attacking_trigger_defender"):
        defender = getattr(obj, "combat_defender", None) or {}
        wanted = (trigger_event or {}).get("defending_player_id") if trigger_event else None
        if wanted is None or not obj.attacking or defender.get("kind") != "player" or defender.get("id") != wanted:
            return False
    # RULE 107.3: "with power/toughness X or less" -- X is the source's announced {X}.
    for stat_key, read_stat in SOURCE_X_STAT_BOUND_KEYS.items():
        if filt.get(stat_key):
            if reference is None or (read_stat(obj) or 0) > int(getattr(reference, "x_paid", 0) or 0):
                return False
    combat_filter = {
        key: value for key, value in filt.items()
        if key not in {"attacking", "attacking_you", "attacking_trigger_defender", *SOURCE_X_STAT_BOUND_KEYS}
    }
    return combat.matches_object_filter(obj, combat_filter, reference=reference, state=state, controller_id=controller_id)


#: Creature-filter keys bounding a stat by the source's announced {X} ("target creature with power X or
#: less", Gang Up; "...with toughness X or less", Finale of Eternity), mapped to the stat they read.
SOURCE_X_STAT_BOUND_KEYS: dict[str, Callable[[GameObject], Optional[int]]] = {
    "max_power_from_source_x": lambda obj: obj.power,
    "max_toughness_from_source_x": lambda obj: obj.toughness,
}


#: The only keys `stack_source_matches` reads; anything else is an unknown filter, so the item never matches.
STACK_SOURCE_FILTER_KEYS: frozenset[str] = frozenset({"card_types", "colorless"})


def stack_source_matches(source: Optional[GameObject], source_filter: Optional[dict[str, Any]]) -> bool:
    """Whether the source of a stack ability satisfies a `TargetSpec.stack_source_filter` (RULE 113.7a).

    The source's characteristics are read as the object stands (last known information when it has left the
    battlefield, RULE 113.7a); an ability with no bound source, or an unknown filter key, never matches
    (fail closed)."""
    if not source_filter:
        return True
    if source is None or set(source_filter) - STACK_SOURCE_FILTER_KEYS:
        return False
    card_types = source_filter.get("card_types")
    if card_types and not (set(card_types) & source.type_words):
        return False
    # RULE 105.2c: a colorless object has no colors.
    if source_filter.get("colorless") and source.colors:
        return False
    return True


#: PAR-285: the negation / union keys of a spell filter, carried by the "counter" parser row through the registry and
#: `CounterSpellEffect` into `TargetSpec.spell_filter` (one list so the three hops cannot drift apart).
#: RULE 105.2a: a multicolored object is of two or more colours.
MULTICOLORED_MIN_COLORS = 2
#: RULE 107.3: ``mana_cost_has_x`` is "target spell with {X} in its mana cost" (Frontline Medic), read off the printed cost.
SPELL_FILTER_EXTRA_KEYS: tuple[str, ...] = ("color_any", "non_color", "without_card_types", "without_subtype", "mana_cost_has_x")


def _spell_has_card_type(obj: GameObject, type_word: str) -> bool:
    """RULE 205.2a: whether the spell ``obj`` has the card type ``type_word`` (the `without_card_types` vocabulary)."""
    return bool({
        "artifact": obj.is_artifact, "enchantment": obj.is_enchantment, "instant": obj.is_instant,
        "sorcery": obj.is_sorcery, "planeswalker": obj.is_planeswalker, "battle": obj.is_battle,
    }.get(type_word, False))


def _spell_matches_filter(
    obj: GameObject, spell_filter: dict[str, Any], state: Optional[GameState] = None,
) -> bool:
    """Whether a stack spell's underlying ``obj`` satisfies a "spell" target's
    ``spell_filter`` (RULE 601.2c/115) — see `TargetSpec.spell_filter`.

    ``card_types`` is an *or* over the listed words ("instant or sorcery"
    matches either); ``noncreature``/``card_types``/``mana_value`` compose
    with each other (all present conditions must hold). Reads the object's
    *printed* card, mirroring how a spell's other characteristics are looked
    up before it resolves (no layer-engine pass runs on the stack).
    """
    if spell_filter.get("noncreature") and obj.is_creature:
        return False
    color = spell_filter.get("color")
    if color and color not in obj.colors:
        return False
    # RULE 105.2: "counter target red or green spell" -- a spell of at least one listed colour; "nonblue" -- none of it.
    color_any = spell_filter.get("color_any")
    if color_any and not any(c in obj.colors for c in color_any):
        return False
    non_color = spell_filter.get("non_color")
    if non_color and non_color in obj.colors:
        return False
    # RULE 107.3: the {X} is in the spell's mana cost (an alternative cost or an X-less copy of a card does not count).
    if spell_filter.get("mana_cost_has_x") and "{x}" not in (obj.card.mana_cost_string or "").lower():
        return False
    # RULE 205.4a: "counter target legendary spell" -- a spell with the legendary supertype.
    if spell_filter.get("legendary") and not obj.card.is_legendary:
        return False
    # RULE 105.2a: "counter target multicolored spell" -- a spell of two or more colours.
    if spell_filter.get("multicolored") and len(obj.colors) < MULTICOLORED_MIN_COLORS:
        return False
    # RULE 205.2a / 205.3: "nonartifact spell", "non-Faerie spell".
    for type_word in spell_filter.get("without_card_types") or ():
        if _spell_has_card_type(obj, type_word):
            return False
    without_subtype = spell_filter.get("without_subtype")
    if without_subtype and obj.has_subtype(str(without_subtype)):
        return False
    card_types = spell_filter.get("card_types")
    if card_types:
        type_checks = {
            "creature": obj.is_creature,
            "instant": bool(obj.is_instant),
            "sorcery": bool(obj.is_sorcery),
            "artifact": bool(obj.is_artifact),
            "enchantment": bool(obj.is_enchantment),
            "planeswalker": obj.is_planeswalker,
            # "counter target creature or battle spell" (Assimilate Essence)
            "battle": bool(obj.is_battle),
            # "counter target creature or Aura spell" (Nullify): an Aura spell carries the Aura subtype (RULE 303.4).
            "aura": obj.has_subtype("aura"),
            # RULE 110.1: a "permanent spell" (Lithoform Engine) is any spell that is not an instant or a sorcery.
            "permanent": not (obj.is_instant or obj.is_sorcery),
        }
        if not any(type_checks.get(t, False) for t in card_types):
            return False
    # "counter target **spirit or arcane** spell." (PAR-74, Hisoka's
    # Defiance) — a creature-subtype-or-"Arcane" OR filter, unlike
    # ``card_types``' fixed main-type lookup above: substring-matched
    # against the spell's own printed type line, the same reading
    # `card_query.matches`' ``type`` key gives a library search.
    subtype_any = spell_filter.get("subtype_any")
    if subtype_any:
        type_line = (obj.card.type_line or "").lower()
        if not any(str(s).lower() in type_line for s in subtype_any):
            return False
    mana_value = spell_filter.get("mana_value")
    if mana_value is not None and obj.mana_value != mana_value:
        return False
    # "…spell with the chosen name" (MEC-134): RULE 201.2, the name of the spell on the stack.
    if "name" in spell_filter and not card_query.name_matches(obj.name, spell_filter["name"]):
        return False
    # "…spell with mana value 4 or less" (Expansion // Explosion).
    max_mana_value = spell_filter.get("max_mana_value")
    if isinstance(max_mana_value, dict):
        max_mana_value = _candidate_mana_value_bound(state, max_mana_value, obj)
    if max_mana_value is not None and obj.mana_value > max_mana_value:
        return False
    # PAR-281: "…spell with power or toughness 2 or less" -- a spell with neither stat (no printed P/T) never matches.
    max_pt = spell_filter.get("max_power_or_toughness")
    if max_pt is not None and not any(
        stat is not None and stat <= max_pt for stat in (obj.power, obj.toughness)
    ):
        return False
    # "…spell with mana value 4 or greater" (PAR-215): the floor sibling of the ceiling above.
    min_mana_value = spell_filter.get("min_mana_value")
    if min_mana_value is not None and obj.mana_value < min_mana_value:
        return False
    return True


def _candidate_mana_value_bound(state: Optional[GameState], bound: dict[str, Any], candidate: GameObject) -> int:
    """PAR-215: a mana-value ceiling measured *per candidate*, as the candidate's own controller -- "target spell with
    mana value less than or equal to the number of cards in **its controller's** graveyard" (Drown in the Loch). It
    cannot be fixed once for the whole offer (RULE 601.2c): every candidate answers to a different player. Without a
    state or a recognised bound nothing qualifies (-1), the fail-closed answer."""
    selector = bound.get("candidate_controller_count")
    if state is None or selector is None:
        return -1
    from .continuous import count_selector  # function-scoped: continuous imports this module

    return count_selector(state, candidate.controller_id, selector, None)


def _within_mana_value_ceiling(state: Optional[GameState], ceiling: Any, obj: GameObject) -> bool:
    """RULE 202.3: ``obj``'s mana value is within ``ceiling`` -- no ceiling, an int, or a per-candidate bound dict."""
    if ceiling is None:
        return True
    if isinstance(ceiling, dict):
        ceiling = _candidate_mana_value_bound(state, ceiling, obj)
    return obj.mana_value <= ceiling


# --- ENG-72 S0b: the target frame interpreter -------------------------------
#
# A target requirement is a *frame*: an ordered union of pools, each pool one object class in one zone narrowed by
# terms (card types, subtypes, supertypes, state), a controller/owner scope and the spec qualifiers it honours
# (`parser/oracle/target_frames`, pure data). `_legal_from_frame` is the one place that reads a frame and the board:
# it holds no kind string. The kind strings of `TargetSpec.kind` stay readable through the compatibility map
# `target_frames.KIND_FRAMES` (and the generated graveyard family) until no spec emits one.
#
# Frames record which qualifiers a pool honours *per pool*, exactly as the v1164 branches did (several silently ignored
# `color`, `max_mana_value` or `creature_filter`): ENG-72 is a no-behaviour-change ticket, and normalising them is a
# separate change. `unhonoured_qualifiers` names a qualifier a spec sets and no pool of its frame reads (BUG-87).

SCOPE_ANY = tf.SCOPE_ANY
SCOPE_YOU = tf.SCOPE_YOU
SCOPE_NOT_YOU = tf.SCOPE_NOT_YOU
SCOPE_NOT_YOU_STRICT = tf.SCOPE_NOT_YOU_STRICT
SCOPE_NEITHER_OWN_NOR_CONTROL = tf.SCOPE_NEITHER_OWN_NOR_CONTROL
SCOPE_OWNER_YOU = tf.SCOPE_OWNER_YOU
SCOPE_DEFENDING = tf.SCOPE_DEFENDING
SCOPE_THAT_PLAYER = tf.SCOPE_THAT_PLAYER

#: `TargetSpec.per_player` vocabulary (PAR-130): whose permanents each round
#: of a "for each opponent/player, … target `<X>` that player controls"
#: requirement is scoped to. ``any_opponents`` is "for **any number of**
#: opponents, …" (Windgrace's Judgment): the opponent rounds, each declinable.
PER_PLAYER_SCOPES: frozenset[str] = frozenset({"opponents", "players", "any_opponents"})
#: The resolve-time slicing cap for a `per_player` requirement
#: (`TargetSpec.effective_count`): one pick per round, and the number of
#: rounds is the number of players, known only at announce time. Any value at
#: least the largest table works; this is comfortably above the four seats the
#: board UI supports (`services/lobby.MAX_SEATS`) without being unbounded.
PER_PLAYER_TARGET_CAP = 16
#: The literal a hand-authored or parsed target ``count`` / ``count_max`` uses for "X target ...".
X_TARGET_COUNT = "x"
#: The resolve-time slicing cap for an announced-X target count (`TargetSpec.effective_count`): X is only known once
#: announced (RULE 601.2b), so the cap must never be the true bottleneck. Equal to the parser's "any number of"
#: sentinel (`effect_rows.shared.ANY_NUMBER_TARGET_CAP`), which the same count shapes already use.
X_TARGET_RESOLVE_CAP = 10

#: The `TargetSpec` field(s) each pool qualifier reads (`target_frames.QUALIFIERS`).
QUALIFIER_FIELDS: dict[str, tuple[str, ...]] = {
    tf.Q_COLOR: ("color", "colors"),
    tf.Q_MANA_VALUE: ("max_mana_value", "min_mana_value", "exact_mana_value"),
    tf.Q_CREATURE_FILTER: ("creature_filter",),
    tf.Q_CREATURE_FILTER_CREATURES: (),  # narrows `creature_filter` to the creature members; reads no field of its own
    tf.Q_SUBTYPE: ("subtype",),
    tf.Q_EXCLUDE_LEGENDARY: ("exclude_legendary",),
    tf.Q_SPELL_FILTER: ("spell_filter",),
    tf.Q_STACK_SOURCE_FILTER: ("stack_source_filter",),
    tf.Q_ACTIVE_PLAYER: ("active_player_only",),
    tf.Q_PLAYER_RELATION: ("player_relation",),
}
assert set(QUALIFIER_FIELDS) == tf.QUALIFIERS  # every qualifier a frame can name has a reader here

#: The qualifiers a battlefield-object requirement's parser may attach; a frame that honours none of a set one offers an
#: unbounded pool (BUG-87). Only these are swept: a spell or ability filter is its own pool's business.
BOUND_QUALIFIERS: tuple[str, ...] = (tf.Q_COLOR, tf.Q_MANA_VALUE, tf.Q_CREATURE_FILTER)


def unhonoured_qualifiers(spec: TargetSpec) -> tuple[str, ...]:
    """The bounds set on ``spec`` that its frame would silently ignore (BUG-87).

    A bound is honoured when any pool of the frame honours it. Empty for a kind with no frame and for a spec whose every
    bound the frame applies. A non-empty result means an unbounded target is offered, so a parsed bound must never reach it."""
    frame = spec.frame
    if frame is None:
        return ()
    honoured = frame.honours()
    return tuple(
        field for qualifier in BOUND_QUALIFIERS for field in QUALIFIER_FIELDS[qualifier]
        if getattr(spec, field) not in (None, False) and qualifier not in honoured
    )


def _scope_ok(
    obj: "GameObject", scope: str, controller_id: str, scoped_player_id: Optional[str],
) -> bool:
    """Whether ``obj`` satisfies a pool's controller/ownership scope."""
    if scope == SCOPE_ANY:
        return True
    if scope == SCOPE_YOU:
        return obj.controller_id == controller_id
    if scope == SCOPE_NOT_YOU:
        return obj.controller_id != controller_id
    if scope == SCOPE_NOT_YOU_STRICT:
        return obj.controller_id not in (None, controller_id)
    if scope == SCOPE_NEITHER_OWN_NOR_CONTROL:
        # RULE 108.3/701.12: excludes both a permanent this controller owns
        # but has lost control of and one they control but do not own, so an
        # exchange cannot simply hand a card straight back.
        return obj.owner_id != controller_id and obj.controller_id != controller_id
    if scope == SCOPE_OWNER_YOU:
        return obj.owner_id == controller_id
    # The two event-scoped forms; `scoped_player_id` is None when the
    # firing event named nobody, which `_event_scoped_player` fails closed on
    # before reaching here.
    return obj.controller_id == scoped_player_id



def trigger_player_antecedent(state: "GameState", event: Any) -> Optional[str]:
    """The player a trigger's "that player" names (PAR-130), or ``None``.

    Read off the firing event, per event family: a damage event's player
    recipient (`DAMAGE` / the RULE 510.2 `CREATURES_DEALT_COMBAT_DAMAGE_TO_
    PLAYER` batch — ``target_id`` with ``is_player``), the RULE 508.1a
    defender of an attack event, the controller of the spell or ability
    that targeted something (`BECOMES_TARGET`), and the active player of a
    "at the beginning of each [opponent's|player's] `<step>`" trigger (RULE
    102.1). The parser only emits a ``…_that_player_controls`` kind under one
    of these heads (`gate._that_player_antecedent_ok`); anything else answers
    ``None`` and the requirement fails closed.
    """
    if not event:
        return None
    event_type = getattr(event, "type", None) or event.get("type")
    if event.get("is_player") and event.get("target_id") is not None:
        return event.get("target_id")
    if event.get("defending_player_id") is not None:
        return event.get("defending_player_id")
    if event_type == "BECOMES_TARGET":
        return event.get("controller_id")
    if event_type in ("SPELL_CAST", "LAND_PLAYED", "LIFE_LOST", "LIBRARY_SEARCHED"):
        # RULE 603.2c / 305.1 / 119.3 / 701.23: the player who cast, played the land, lost the life, or searched
        # their library ("whenever an opponent searches their library, that player ...", Ob Nixilis, Unshackled).
        return event.get("player_id")
    if event_type == "ENTERS_BATTLEFIELD":
        # RULE 603.2c / 608.2h: "Whenever a land an opponent controls enters, that player ..." (Sire of Stagnation) is
        # the entering permanent's controller.
        return event.get("controller_id")
    if event_type == "STEP_BEGIN":
        active = getattr(state, "active_player", None)
        return getattr(active, "id", None)
    return None


def _attach_host_options(state: GameState, controller_id: str, source: Optional[GameObject]) -> Optional[list[dict[str, Any]]]:
    """The host list of the source's own attach keyword (RULE 702.6a equip, 702.67a fortify, 702.151a reconfigure, 303.4 enchant),
    or ``None`` when the source has none or its quality is one no table here names (the plain pool then applies)."""
    if source is None:
        return None
    attachment_kind = None
    if hasattr(source, "parametric_keywords"):
        keywords = source.parametric_keywords or {}
        for name in ("equip", "fortify", "reconfigure", "enchant"):
            if name in keywords:
                attachment_kind = name
                break
    if attachment_kind == "equip":
        # RULE 702.6a: "Attach this permanent to target creature you
        # control." Control is the *activating player's* — this is an
        # ability of the Equipment, whose own controller need not be the
        # equipped creature's controller (RULE 301.5d) — not the
        # Equipment's own, so this checks `controller_id`, not `source`.
        return [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if o.is_creature
            and o.controller_id == controller_id
            and o is not source
            and _targetable_by(o, source, controller_id, state)
        ]
    if attachment_kind == "reconfigure":
        # RULE 702.151a: "Attach this permanent to another target
        # creature you control."
        return [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if o.is_creature
            and o.controller_id == controller_id
            and o is not source
            and _targetable_by(o, source, controller_id, state)
        ]
    if attachment_kind == "fortify":
        # RULE 702.67a: "Attach this Fortification to target land you
        # control."
        return [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if o.is_land
            and o.controller_id == controller_id
            and o is not source
            and _targetable_by(o, source, controller_id, state)
        ]
    if attachment_kind == "enchant":
        enchant_params = (source.parametric_keywords or {}).get("enchant") or {}
        quality = str(enchant_params.get("quality", "")).strip().lower()
        # RULE 303.4c: "Enchant creature **you control**" / "… **you
        # don't control**" / "Enchant creature **an opponent
        # controls**" (Betrayal, MEC-63 bug report 2026-09-04) — a real
        # targeting restriction the parser used to discard entirely
        # (`keywords.py`'s own regex only ever captured the bare type),
        # so nothing here ever filtered by it: a bot's "first legal
        # target" default (or a human clicking without reading closely)
        # could enchant a creature this Aura can't legally attach to at
        # all. ``None`` (no qualifier printed, e.g. plain "Enchant
        # creature") means unrestricted, same as before this existed.
        enchant_controller = enchant_params.get("controller")

        def controller_ok(o: Any, want=enchant_controller) -> bool:
            if want == "you":
                return o.controller_id == controller_id
            if want == "not_you":
                return o.controller_id != controller_id
            return True
        if quality.endswith("card in a graveyard"):
            # RULE 303.4f (MEC-34): "Enchant creature card in a
            # graveyard" (Animate Dead-shaped reanimator Auras) — the
            # target is a graveyard *card*, not a battlefield permanent,
            # so it's drawn from every player's graveyard instead and
            # skips `_targetable_by`'s protection/hexproof checks
            # entirely (those are battlefield-only qualities a
            # graveyard card never has). ``type_word`` is whatever
            # precedes "card in a graveyard" ("creature" for every
            # printed card today; bare "card in a graveyard" — no type
            # word — matches anything).
            type_word = quality[: -len("card in a graveyard")].strip()
            results = []
            for player in state.players:
                for o in player.graveyard:
                    if type_word == "creature" and not o.is_creature:
                        continue
                    results.append({"instance_id": o.instance_id, "name": o.name})
            return results
        if not quality or quality in {"permanent", "anything"}:
            return [
                {"instance_id": o.instance_id, "name": o.name}
                for o in state.permanents()
                if o is not source and controller_ok(o) and _targetable_by(o, source, controller_id, state)
            ]
        if " or " in quality:
            # "Enchant creature or Vehicle" (Swift Reconfiguration,
            # MEC-43 round 4E) — RULE 702.5's compound quality: the
            # union of each word's own predicate. Every real printed
            # card pairs two simple type/subtype words this way, so a
            # plain split is safe; an unrecognized word is just
            # dropped (fails closed toward fewer legal targets, never
            # a crash) rather than widened to "anything".
            words = [w.strip() for w in quality.split(" or ") if w.strip()]
            predicates = [
                _ENCHANT_QUALITY_PREDICATES[w] for w in words
                if w in _ENCHANT_QUALITY_PREDICATES
            ]
            if predicates:
                return [
                    {"instance_id": o.instance_id, "name": o.name}
                    for o in state.permanents()
                    if any(p(o) for p in predicates)
                    and o is not source and controller_ok(o) and _targetable_by(o, source, controller_id, state)
                ]
        non_subtype = enchant_non_subtype_predicate(quality)
        if non_subtype is not None:
            return [
                {"instance_id": o.instance_id, "name": o.name}
                for o in state.permanents()
                if non_subtype(o) and o is not source and controller_ok(o) and _targetable_by(o, source, controller_id, state)
            ]
        if quality == "creature":
            return [
                {"instance_id": o.instance_id, "name": o.name}
                for o in state.permanents()
                if o.is_creature and o is not source
                and controller_ok(o) and _targetable_by(o, source, controller_id, state)
            ]
        if quality == "artifact":
            return [
                {"instance_id": o.instance_id, "name": o.name}
                for o in state.permanents()
                if o.is_artifact and o is not source
                and controller_ok(o) and _targetable_by(o, source, controller_id, state)
            ]
        if quality == "enchantment":
            return [
                {"instance_id": o.instance_id, "name": o.name}
                for o in state.permanents()
                if o.is_enchantment and o is not source
                and controller_ok(o) and _targetable_by(o, source, controller_id, state)
            ]
        if quality == "land":
            return [
                {"instance_id": o.instance_id, "name": o.name}
                for o in state.permanents()
                if o.is_land and o is not source
                and controller_ok(o) and _targetable_by(o, source, controller_id, state)
            ]
        if quality == "planeswalker":
            return [
                {"instance_id": o.instance_id, "name": o.name}
                for o in state.permanents()
                if o.is_planeswalker and o is not source
                and controller_ok(o) and _targetable_by(o, source, controller_id, state)
            ]
    return None


#: Object states a term may require, each one named game predicate (`target_frames.TERM_STATES`).
def _is_haunted(state: Optional[GameState], obj: GameObject) -> bool:
    from .effects.haunted import is_haunted  # function-scoped: the effects layer imports this module

    return state is not None and is_haunted(state, obj)


def _is_suspended(state: Optional[GameState], obj: GameObject) -> bool:
    from .suspended_cards import is_suspended  # function-scoped: the rules package imports the effects layer

    return is_suspended(obj)


_TERM_STATES: dict[str, Callable[[Optional[GameState], GameObject], bool]] = {
    "tapped": lambda state, o: bool(o.tapped),
    # RULE 506.4 / 509.1: a creature in combat, as an attacker or a blocker.
    "attacking_or_blocking": lambda state, o: bool(o.attacking or o.blocking is not None),
    "haunted": _is_haunted,
    "suspended": _is_suspended,
}
assert set(_TERM_STATES) == tf.TERM_STATES  # every state a frame can name has a predicate here

#: The `GameObject` flag that answers "currently has card type X" (layer-aware on the battlefield, printed elsewhere).
_CARD_TYPE_FLAGS: dict[str, str] = {
    "artifact": "is_artifact", "battle": "is_battle", "creature": "is_creature", "enchantment": "is_enchantment",
    "instant": "is_instant", "land": "is_land", "planeswalker": "is_planeswalker", "sorcery": "is_sorcery",
}


def _has_card_type(obj: GameObject, word: str) -> bool:
    flag = _CARD_TYPE_FLAGS.get(word)
    if flag is not None:
        return bool(getattr(obj, flag))
    return word in obj.card.type_line.lower()  # a type no engine flag models: the printed type line


def _term_matches(term: tf.Term, obj: GameObject, state: Optional[GameState], creature_filter: Optional[dict[str, Any]]) -> bool:
    """Whether ``obj`` satisfies every set field of one frame term."""
    if term.types and not any(_has_card_type(obj, word) for word in term.types):
        return False
    if term.all_types and not all(_has_card_type(obj, word) for word in term.all_types):
        return False
    if any(_has_card_type(obj, word) for word in term.not_types):
        return False
    # RULE 205.3: a whole subtype word of the object (a Changeling has every creature type), layer-aware on the battlefield.
    if term.subtypes and not any(obj.has_subtype(word) for word in term.subtypes):
        return False
    if any(obj.has_subtype(word) for word in term.not_subtypes):
        return False
    if term.type_line_words:
        type_line = obj.card.type_line.lower()
        if not any(word in type_line for word in term.type_line_words):
            return False
    if term.supertypes and not any(obj.has_supertype(word) for word in term.supertypes):
        return False
    if any(obj.has_supertype(word) for word in term.not_supertypes):
        return False
    if term.token is not None and bool(getattr(obj, "is_token", False)) != term.token:
        return False
    if term.name is not None and (obj.name or "") != term.name:
        return False
    if not all(_TERM_STATES[word](state, obj) for word in term.states):
        return False
    if term.keyword_family is not None and not (
        term.keyword_family in (obj.card.oracle_text or "").lower()
        or any(term.keyword_family in str(keyword).lower() for keyword in obj.card.keywords)
    ):
        return False
    if not all((obj.counters or {}).get(kind, 0) > 0 for kind in term.counters):
        return False
    if term.color_class == "monocolored" and len(obj.colors or ()) != 1:  # RULE 105.3: colourless is not monocoloured
        return False
    if term.face_down is not None and bool(obj.face_down_in_exile) != term.face_down:
        return False
    if term.subtype_from_filter and not obj.has_subtype(str((creature_filter or {}).get("subtype", ""))):
        return False
    return True


def _pool_terms_match(pool: tf.Pool, obj: GameObject, state: Optional[GameState], spec: Optional[TargetSpec]) -> bool:
    """Whether ``obj`` satisfies one of the pool's terms (an empty pool names every object of its class)."""
    creature_filter = spec.creature_filter if spec is not None else None
    return not pool.terms or any(_term_matches(term, obj, state, creature_filter) for term in pool.terms)


def _mana_value_ok(state: GameState, spec: TargetSpec, obj: GameObject) -> bool:
    """RULE 202.3: ``obj`` meets the requirement's mana-value ceiling, floor and exact value (each only when set)."""
    if isinstance(spec.max_mana_value, (dict, int, float)) and not _within_mana_value_ceiling(state, spec.max_mana_value, obj):
        return False
    if spec.min_mana_value is not None and obj.mana_value < spec.min_mana_value:
        return False
    return spec.exact_mana_value is None or obj.mana_value == spec.exact_mana_value


def _honours_ok(
    state: GameState, controller_id: str, spec: TargetSpec, pool: tf.Pool, obj: GameObject,
    source: Optional[GameObject], trigger_event: Optional[dict[str, Any]],
) -> bool:
    """Whether ``obj`` meets every spec qualifier the pool honours (an ignored qualifier is simply not read)."""
    honours = pool.honours
    if tf.Q_COLOR in honours and not _color_ok(spec, obj.colors):
        return False
    if tf.Q_MANA_VALUE in honours and not _mana_value_ok(state, spec, obj):
        return False
    if tf.Q_CREATURE_FILTER in honours and spec.creature_filter and not (
        tf.Q_CREATURE_FILTER_CREATURES in honours and not obj.is_creature
    ) and not _creature_matches_filter(obj, spec.creature_filter, source, state, trigger_event, controller_id):
        return False
    # RULE 205.3 / 702.73: a whole subtype word of the card, never a substring of another type word.
    if tf.Q_SUBTYPE in honours and spec.subtype and not obj.has_subtype(spec.subtype):
        return False
    return not (tf.Q_EXCLUDE_LEGENDARY in honours and spec.exclude_legendary and obj.card.is_legendary)


def _event_scoped_player(state: GameState, spec: TargetSpec, scope: str, trigger_event: Optional[dict[str, Any]]) -> Optional[str]:
    """The player a ``defending`` / ``that_player`` scope names (PAR-130), or ``None`` (the pool then offers nothing)."""
    event = trigger_event or {}
    if scope == SCOPE_DEFENDING:
        return event.get("defending_player_id")
    # A `per_player` round names its player outright; else the one the firing event names.
    return spec.scoped_player_id or trigger_player_antecedent(state, event)


def _option(obj: GameObject, pool: tf.Pool) -> dict[str, Any]:
    descriptor = {"instance_id": obj.instance_id, "name": obj.name}
    if pool.emit_controller:
        # Only ever consumed client-side when `spec.distinct_controllers` is set (`gameBoardView.js`'s per-round exclusion).
        descriptor["controller_id"] = obj.controller_id
    return descriptor


def _player_options(
    state: GameState, controller_id: str, spec: TargetSpec, pool: tf.Pool, source: Optional[GameObject],
    trigger_event: Optional[dict[str, Any]],
) -> list[dict[str, Any]]:
    if tf.Q_COLOR in pool.honours and (spec.color or spec.colors):
        return []  # "any target" restricted to a colour names permanents only
    players = state.living_players() if pool.living else list(state.players)
    scoped = (
        _event_scoped_player(state, spec, pool.scope, trigger_event) if pool.scope in (SCOPE_DEFENDING, SCOPE_THAT_PLAYER) else None
    )
    excluded = (trigger_event or {}).get("player_id") if trigger_event else None
    dealt: set[str] = set()
    if pool.relation == tf.RELATION_DEALT_COMBAT_DAMAGE_BY_SOURCE:
        # RULE 120.3: answered from the turn's damage record, not the board; no connection this turn offers nothing.
        dealt = state.combat_damage_to_players_this_turn.get(getattr(source, "instance_id", None), set())
    found = []
    for player in players:
        if pool.scope == SCOPE_YOU and player.id != controller_id:
            continue
        if pool.scope == SCOPE_NOT_YOU and player.id == controller_id:
            continue
        if pool.scope == tf.SCOPE_NOT_EVENT_PLAYER and player.id == excluded:
            continue
        if pool.scope in (SCOPE_DEFENDING, SCOPE_THAT_PLAYER) and player.id != scoped:
            continue
        if pool.relation == tf.RELATION_DEALT_COMBAT_DAMAGE_BY_SOURCE and player.id not in dealt:
            continue
        if tf.Q_ACTIVE_PLAYER in pool.honours and spec.active_player_only and player is not state.active_player:
            continue
        if tf.Q_PLAYER_RELATION in pool.honours and spec.player_relation is not None and not player_relation_holds(
                state, controller_id, player, spec.player_relation):
            continue
        found.append({"player_id": player.id, "name": player.name})
    return found


def _permanent_options(
    state: GameState, controller_id: str, spec: TargetSpec, pool: tf.Pool, source: Optional[GameObject],
    trigger_event: Optional[dict[str, Any]],
) -> list[dict[str, Any]]:
    scoped_player_id: Optional[str] = None
    deferred_that_player_scope = False
    if pool.scope in (SCOPE_DEFENDING, SCOPE_THAT_PLAYER):
        scoped_player_id = _event_scoped_player(state, spec, pool.scope, trigger_event)
        if scoped_player_id is None:
            if pool.scope == SCOPE_THAT_PLAYER and spec.prior_target_antecedent:
                # A spell/activation may establish "that player" with an earlier player target. Offer the union here; the
                # finalized target groups are cross-validated by ``validate_that_player_groups``. Parser gating means a
                # context-free standalone phrase never reaches the engine.
                deferred_that_player_scope = True
            else:
                return []
    if pool.attach_host:
        hosts_of_source = _attach_host_options(state, controller_id, source)
        if hosts_of_source is not None:
            return hosts_of_source
    blocked_ids: set[Any] = set()
    if pool.relation == tf.RELATION_BLOCKED_BY_SOURCE:
        # "target creature it's blocking" (Tinder Wall, MEC-40): the attacker(s) the source is assigned to (RULE 509.1b's
        # multi-block permission's own ids); still a RULE 115 target, so `_targetable_by` below still runs.
        if source is None:
            return []
        blocked_ids = {source.blocking} if source.blocking else set()
        blocked_ids |= set(getattr(source, "additional_blocking", []) or [])
    if pool.relation == tf.RELATION_BLOCKING_SOURCE and source is None:
        return []
    hosts: set[int] = set()
    if pool.attached == "host_you_control":
        hosts = {o.instance_id for o in state.permanents() if o.is_creature and o.controller_id == controller_id}
    source_id = getattr(source, "instance_id", None)

    found: list[dict[str, Any]] = []
    for obj in state.permanents():
        if not _pool_terms_match(pool, obj, state, spec):
            continue
        if pool.relation == tf.RELATION_BLOCKED_BY_SOURCE and obj.instance_id not in blocked_ids:
            continue
        if pool.relation == tf.RELATION_BLOCKING_SOURCE and obj.blocking != source_id:
            continue  # "target creature that's blocking it" (Arc Spitter): the source is the attacker
        if deferred_that_player_scope:
            if obj.controller_id is None:
                continue
        elif not _scope_ok(obj, pool.scope, controller_id, scoped_player_id):
            continue
        if (pool.exclude_source or spec.exclude_source) and obj is source:
            continue  # RULE 109.5: an "another"/"other" pool (named kind or marked requirement)
        if pool.attached == "any" and obj.attached_to is None:
            continue
        if pool.attached == "to_source" and (source_id is None or obj.attached_to != source_id):
            continue
        if pool.attached == "host_you_control" and obj.attached_to not in hosts:
            continue
        if pool.targetable and not _targetable_by(obj, source, controller_id, state):
            continue
        if not _honours_ok(state, controller_id, spec, pool, obj, source, trigger_event):
            continue
        found.append(_option(obj, pool))
    return found


def _card_options(
    state: GameState, controller_id: str, spec: TargetSpec, pool: tf.Pool, source: Optional[GameObject],
    trigger_event: Optional[dict[str, Any]],
) -> list[dict[str, Any]]:
    """A card in a graveyard or exile zone (RULE 115): never a permanent or spell, so no protection / hexproof applies."""
    if pool.scope == SCOPE_YOU:
        try:
            owners = [state.player_by_id(controller_id)]
        except KeyError:
            owners = []
    else:
        everyone = state.living_players() if pool.living else list(state.players)
        if pool.scope == SCOPE_NOT_YOU:
            owners = [p for p in everyone if p.id != controller_id]
        elif pool.scope in (SCOPE_DEFENDING, SCOPE_THAT_PLAYER):
            scoped = _event_scoped_player(state, spec, pool.scope, trigger_event)
            owners = [p for p in everyone if p.id == scoped]
        else:
            owners = everyone
    found = []
    linked: Optional[set[int]] = None
    if pool.relation == tf.RELATION_EXILED_WITH_SOURCE:
        # RULE 607.2a: only the exact exile visits linked to this source (a source that left has no linked cards).
        from .linked_exile import linked_cards
        linked = {obj.instance_id for obj in linked_cards(state, source)}
    for owner in owners:
        for obj in getattr(owner, pool.zone):
            if pool.zone == "exile" and obj.zone != Zone.EXILE:
                continue
            if linked is not None and obj.instance_id not in linked:
                continue
            if not _pool_terms_match(pool, obj, state, spec):
                continue
            if not _honours_ok(state, controller_id, spec, pool, obj, source, trigger_event):
                continue
            if (pool.exclude_source or spec.exclude_source) and obj is source:
                continue
            found.append(_option(obj, pool))
    return found


def _spell_options(
    state: GameState, controller_id: str, spec: TargetSpec, pool: tf.Pool, source: Optional[GameObject],
) -> list[dict[str, Any]]:
    # RULE 115.4a: a spell's controller is whoever put it on the stack (`StackItem.controller_id`), not the object's.
    items = [
        item for item in state.stack
        if item.kind == "spell" and item.obj is not None and not (pool.exclude_source and item.obj is source)
        and (pool.scope != SCOPE_YOU or item.controller_id == controller_id)
        and (pool.scope != SCOPE_NOT_YOU or item.controller_id != controller_id)
    ]
    if tf.Q_SPELL_FILTER in pool.honours and spec.spell_filter:
        card_filter = dict(spec.spell_filter)
        if card_filter.get("mana_value") == "x":
            # "counter target spell with mana value X" — the announced {X}, as for `exact_mana_value`.
            card_filter["mana_value"] = int(getattr(source, "x_paid", 0) or 0)
        if card_filter.pop("name_from_source", False):
            # "target spell with the chosen name" (Declaration of Naught): nothing chosen offers nothing.
            card_filter["name"] = getattr(source, "chosen_card_name", None) or ""
        if card_filter.pop("single_target", False):
            items = [item for item in items if len(item.targets) == 1]
        targets_any = card_filter.pop("targets_any", None)
        if targets_any:
            items = [item for item in items if _item_targets_any(state, controller_id, item, targets_any)]
        if card_filter:
            items = [item for item in items if _spell_matches_filter(item.obj, card_filter, state)]
    return [{"instance_id": item.obj.instance_id, "name": item.description or item.obj.name} for item in items]


def _item_targets_any(state: GameState, controller_id: str, item: Any, classes: Any) -> bool:
    """RULE 115.1 / 608.2b: whether a stack item (spell or ability) has a chosen target of one of ``classes`` -- "a spell
    or ability that targets you or a creature you control", read from the chooser's side
    (`target_frames.STACK_TARGET_CLASSES`). A class outside the vocabulary names nothing."""
    permanents = state.permanents()
    for target in item.targets or []:
        if isinstance(target, Player):
            if "you" in classes and target.id == controller_id:
                return True
        elif isinstance(target, GameObject) and target in permanents and target.controller_id == controller_id:
            if "permanent_you_control" in classes or ("creature_you_control" in classes and target.is_creature):
                return True
    return False


def _ability_options(
    state: GameState, controller_id: str, spec: TargetSpec, pool: tf.Pool,
) -> list[dict[str, Any]]:
    # `.obj` is `None` for an ability item, so it is keyed by `StackItem.stack_id` instead (ENG-26). ``item.source is None``
    # is the rare hand-built ability with no bound permanent; fail closed on it like a spell with no object.
    # "spell or ability that targets <X>" (Siren Stormtamer): the ability half honours only that one spell-filter key.
    targets_any = (spec.spell_filter or {}).get("targets_any") if tf.Q_SPELL_FILTER in pool.honours else None
    return [
        {"stack_id": item.stack_id, "name": item.description or item.source.name}
        for item in state.stack
        if item.kind == "ability" and item.source is not None
        and (pool.scope != SCOPE_YOU or item.controller_id == controller_id)
        and (not pool.stack_category or item.category == pool.stack_category)  # RULE 602.1 / 603.1: one ability kind
        and (not targets_any or _item_targets_any(state, controller_id, item, targets_any))
        and stack_source_matches(item.source, spec.stack_source_filter)
    ]


def _legal_from_frame(
    state: "GameState",
    controller_id: str,
    spec: "TargetSpec",
    frame: tf.Frame,
    source: Optional["GameObject"],
    trigger_event: Optional[dict[str, Any]],
) -> list[dict[str, Any]]:
    """The offered targets of every pool of ``frame``, in pool order (ENG-72): the one reader of a frame and the board."""
    options: list[dict[str, Any]] = []
    for pool in frame.pools:
        if pool.object == "player":
            options.extend(_player_options(state, controller_id, spec, pool, source, trigger_event))
        elif pool.object == "permanent":
            options.extend(_permanent_options(state, controller_id, spec, pool, source, trigger_event))
        elif pool.object == "card":
            options.extend(_card_options(state, controller_id, spec, pool, source, trigger_event))
        elif pool.object == "spell":
            options.extend(_spell_options(state, controller_id, spec, pool, source))
        elif pool.object == "ability":
            options.extend(_ability_options(state, controller_id, spec, pool))
    return options



def _cast_time_flag(source: Optional[GameObject], flag: str) -> bool:
    """Resolve a `TargetSpec.unless_flag` name against ``source`` (MEC-85).

    Mirrors the two-phase reading `GameEngine._modal_override_active` (game/
    engine/casting_mixin.py) already does for its own conditional-modal
    vocabulary: while a cast's targets are still being offered (`_cast_
    action`'s preview) or checked (`_cast_current_face`'s real window), only
    the *announced* value is known yet (`GameObject._modal_announced_
    teamwork`/``_modal_announced_kicked``); once casting is complete, the
    flag actually stamped for real (``teamwork_paid``/``kicker_count``)
    takes over. Falls back to a plain attribute read for any other flag
    name, so this isn't wired to Teamwork specifically.
    """
    if source is None:
        return False
    if flag == "teamwork_paid":
        return bool(getattr(source, "_modal_announced_teamwork", getattr(source, "teamwork_paid", False)))
    if flag == "kicked":
        return bool(getattr(source, "_modal_announced_kicked", getattr(source, "kicker_count", 0)))
    return bool(getattr(source, flag, False))


def graveyard_requirement_frame(requirement: Any) -> Optional[tf.Frame]:
    """The frame of a graveyard requirement (a frame, its mapping, or a kind name), or ``None`` when it names no single
    graveyard pool.  Resolve once per effect, then test each card with `graveyard_card_matches`."""
    frame = tf.frame_or_none(requirement)
    return frame if frame is not None and len(frame.pools) == 1 and frame.pools[0].zone == "graveyard" else None


def graveyard_card_matches(requirement: Any, obj: GameObject) -> bool:
    """Whether ``obj`` is a card of the type a graveyard requirement names — the type half of the graveyard pool, for an
    untargeted mass/pick (PAR-143).  ``requirement`` is a graveyard `Frame` from `graveyard_requirement_frame` (or anything
    it accepts)."""
    frame = requirement if isinstance(requirement, tf.Frame) else graveyard_requirement_frame(requirement)
    return frame is not None and _pool_terms_match(frame.pools[0], obj, None, None)


def _blocked_by_artifact_ability(target: Any, source: Optional[GameObject],
                                 controller_id: str, spec: TargetSpec) -> bool:
    return bool(spec.ability_source and source is not None and "artifact" in getattr(source, "type_words", ())
                and isinstance(target, GameObject) and target.controller_id != controller_id
                and "untargetable_by_opponent_artifact_abilities" in combat._obj_keywords(target))


def legal_targets(
    state: GameState,
    controller_id: str,
    spec: TargetSpec,
    source: Optional[GameObject] = None,
    trigger_event: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """The currently legal targets for ``spec`` — see `_legal_targets_for`, less the object a
    group trigger fired for when the spec says "other than that creature" (PAR-123)."""
    found = _legal_targets_for(state, controller_id, spec, source, trigger_event)
    if spec.ability_source:
        found = [option for option in found
                 if not _blocked_by_artifact_ability(state.find_object(option.get("instance_id")),
                                                     source, controller_id, spec)]
    if spec.object_ids is not None:
        found = [option for option in found if option.get("instance_id") in spec.object_ids]
    if spec.zone_incarnations is not None:
        found = [option for option in found
                 if (obj := state.find_object(option.get("instance_id"))) is not None
                 and obj.zone_incarnation == spec.zone_incarnations.get(obj.instance_id)]
    # RULE 702.11b: a player with hexproof can't be targeted by an opponent's spell or ability
    # (their own can; see `continuous.player_has_hexproof`).
    from . import continuous  # function-scoped: continuous imports this module

    found = [
        t for t in found
        if "player_id" not in t or (
            not continuous.player_has_shroud(state, t["player_id"])  # RULE 702.18b: stops its own controller too
            and (t["player_id"] == controller_id or not continuous.player_has_hexproof(state, t["player_id"])
             # RULE 609.4: Kaya / Detection Tower let this controller's spells and abilities ignore it
             or continuous.hexproof_ignored_for(state, controller_id, state.player_by_id(t["player_id"])))
            and not continuous.player_protected_from_source(state, state.player_by_id(t["player_id"]), source)
        )
    ]
    if not spec.excluding_trigger_subject:
        return found
    event = trigger_event or {}
    firing = (event.get(spec.excluding_trigger_subject_key) if spec.excluding_trigger_subject_key
              else event.get("instance_id", event.get("source_id")))
    return [option for option in found if option.get("instance_id") != firing]


#: The quantities a `TargetSpec.player_relation` compares between an opponent and the ability's controller.
PLAYER_MEASURES: dict[str, Callable[[GameState, Any], int]] = {
    "life": lambda state, player: int(player.life),
    "creatures": lambda state, player: sum(
        1 for o in state.permanents() if o.is_creature and o.controller_id == player.id),
    "creature_cards_in_graveyard": lambda state, player: sum(1 for c in player.graveyard if c.is_creature),
    "cards_in_hand": lambda state, player: len(player.hand),
}


def player_relation_holds(state: GameState, controller_id: str, player: Any, relation: dict[str, Any]) -> bool:
    """RULE 601.2c: whether ``player`` has ``margin`` or more ("more") / fewer ("fewer") of the measured quantity than
    the ability's controller. An unknown measure or relation fails closed."""
    measure = PLAYER_MEASURES.get(str(relation.get("measure")))
    if measure is None or relation.get("relation") not in ("more", "fewer"):
        return False
    me = state.player_by_id(controller_id)
    difference = measure(state, player) - measure(state, me)
    margin = int(relation.get("margin", 1))
    return difference >= margin if relation["relation"] == "more" else -difference >= margin


def _announce_relative(spec: TargetSpec) -> bool:
    """Whether ``spec`` is measured against something that existed only while the target was announced.

    Such a requirement can't be re-evaluated from the board at resolution, so `target_meets_restrictions`
    leaves it to the announce-time check (RULE 601.2c): a "that player" or defending-player scope and a
    per-opponent round come from the firing event or the round being expanded, an antecedent target is
    another slot's pick, and a string-valued mana-value bound is a sentinel resolved from the trigger
    event, X or a count read when the spell or ability was put on the stack."""
    frame = spec.frame
    if frame is not None and any(
            pool.object == "permanent" and pool.scope in (SCOPE_DEFENDING, SCOPE_THAT_PLAYER) for pool in frame.pools):
        return True
    return bool(
        spec.per_player or spec.prior_target_antecedent or spec.excluding_trigger_subject or spec.player_relation
        or isinstance(spec.max_mana_value, str) or isinstance(spec.exact_mana_value, str)
        or isinstance(spec.min_mana_value, str)
    )


def target_meets_restrictions(
    state: GameState,
    controller_id: str,
    spec: TargetSpec,
    target: "GameObject | Player",
    source: Optional[GameObject] = None,
    trigger_event: Optional[dict[str, Any]] = None,
) -> bool:
    """RULE 608.2b: whether a battlefield permanent or a player chosen for ``spec`` is still a legal target as the spell
    or ability resolves: the type, controller, colour, mana-value and ``creature_filter`` (keyword,
    tapped/attacking, power/toughness, ...) restrictions, *and* targetability (hexproof RULE 702.11b judged
    against the resolving source's controller, shroud 702.18, protection 702.16b judged against the source's
    qualities, read as last known information if it has left its zone, RULE 113.7a). All of it is evaluated
    by the very predicate that offered the target (`legal_targets`), not a second list of keys. Requirements
    measured against announce-time state (`_announce_relative`) are not re-evaluated. A player target is judged
    the same way: opponent/"you" scope, player hexproof (RULE 702.11b-c) and protection (RULE 702.16b)."""
    if _blocked_by_artifact_ability(target, source, controller_id, spec):
        return False
    if _announce_relative(spec):
        return (getattr(target, "zone", None) != Zone.BATTLEFIELD
                or _targetable_by(target, source, controller_id, state))
    offered = legal_targets(state, controller_id, spec, source, trigger_event)
    if getattr(target, "stack_id", None) is not None:
        return any(option.get("stack_id") == target.stack_id for option in offered)
    if isinstance(target, Player):
        return any(option.get("player_id") == target.id for option in offered)
    return any(option.get("instance_id") == target.instance_id for option in offered)


def _legal_targets_for(
    state: GameState,
    controller_id: str,
    spec: TargetSpec,
    source: Optional[GameObject] = None,
    trigger_event: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """The currently legal targets for ``spec`` as JSON-able descriptors.

    Players are returned as ``{"player_id", "name"}``; objects as
    ``{"instance_id", "name"}``. Excludes ``source`` itself so a spell can't
    target itself where that's illegal (RULE 115.6 for the common cases here),
    and excludes any object protected from ``source`` (RULE 702.16b: can't be
    the target of, or be enchanted/equipped/fortified by, a source of the
    protected quality) or hexproof against it (RULE 702.11b: can't be
    targeted by an opponent's spell/ability) — the offer-time half, matching
    how a locked action
    already keeps a spell with no legal targets from being cast (601.2c).
    Determinism/serializability matters: these descriptors flow to the UI and
    back through `game_session._resolve_targets`.

    ``trigger_event`` is the `GameEvent` payload that fired the *triggered
    ability* being targeted, when there is one — needed only by
    ``kind="creature_or_planeswalker_that_player_controls"`` (MEC-45), which
    reads whichever player the event names as its recipient rather than a
    fixed "you"/"opponent" role; every other kind ignores it, so a caller
    with no event in hand (an ordinary spell/activated-ability cast) simply
    omits it.
    """
    if spec.kind_if_flag and _cast_time_flag(source, spec.kind_if_flag.get("flag", "")):
        spec = replace(spec, kind=spec.kind_if_flag["kind"], kind_if_flag=None)
    if spec.unless_flag and _cast_time_flag(source, spec.unless_flag):
        # MEC-85: `spec.unless_flag` names a cast-time-conditional flag
        # (Teamwork's `teamwork_paid`) that already decided, before targets
        # are chosen (RULE 601.2b precedes 601.2c), that this requirement's
        # own narrowing filters don't apply this cast — see `TargetSpec.
        # unless_flag`'s own docstring for the exact card shapes.
        spec = replace(
            spec, max_mana_value=None, creature_filter=None, color=None,
            colors=None, unless_flag=None,
        )
    # "…with mana value X or less." as a genuine RULE 115 target bound
    # (March of Otherworldly Light, MEC-43) — unlike `_substitute_x`'s
    # resolve-time-only substitution (a search/mass-effect criteria dict,
    # never a `TargetSpec`), a real target has to be gathered/offered
    # *before* the spell resolves, so the sentinel must resolve here, off
    # `GameObject.x_paid` — which `GameEngine._cast_current_face` stamps
    # early (before this target-offer step runs) precisely so this can
    # read it, not just at the usual post-resolution point `cast_spell`
    # stamps it for real.
    if spec.exact_mana_value == "x":
        spec = replace(spec, exact_mana_value=int(getattr(source, "x_paid", 0) or 0))
    if spec.exact_mana_value == X_PLUS_ONE_BOUND:
        # MEC-173 (Sidisi, Regent of the Mire): "a creature card with mana value X plus 1" -- one above the announced X.
        spec = replace(spec, exact_mana_value=int(getattr(source, "x_paid", 0) or 0) + 1)
    if spec.max_mana_value == X_LESS_THAN_BOUND:
        # MEC-173 (Scrap Welder): "mana value less than X" is strict, one under the announced X (a card of mana value
        # X is not a legal target).
        spec = replace(spec, max_mana_value=int(getattr(source, "x_paid", 0) or 0) - 1)
    if spec.max_mana_value == KICKER_X_BOUND:
        spec = replace(spec, max_mana_value=int(getattr(source, "kicker_x_paid", 0) or 0))
    if spec.max_mana_value in ("x", "-x"):
        x_paid = int(getattr(source, "x_paid", 0) or 0)
        spec = replace(spec, max_mana_value=x_paid if spec.max_mana_value == "x" else -x_paid)
    if spec.max_mana_value == "trigger_dying_counters":
        # "…with mana value less than or equal to the number of counters on
        # that creature…" (Puca's Covenant) — "that creature" is the one
        # whose death fired this triggered ability; its counter total is on
        # the DIES event's RULE 400.7 snapshot (the object is gone).
        _snap = (trigger_event or {}).get("counters") or {}
        _total = sum(v for v in _snap.values() if isinstance(v, int) and v > 0)
        spec = replace(spec, max_mana_value=_total)
    if spec.max_mana_value in (SOURCE_POWER_BOUND, SOURCE_POWER_LESS_THAN_BOUND):
        # "…with mana value X or less, where X is ~'s power." (Guardian
        # Scalelord, PAR-60) — the ability's own source, read live.
        # RULE 608.2h / 113.7a: a source that left the battlefield (a dies trigger's reflexive payoff, Sandbender
        # Scavengers) is read as it last existed there -- the DIES/LEAVES event snapshots ``power`` with its counters.
        _event = trigger_event or {}
        if (getattr(source, "zone", None) is not Zone.BATTLEFIELD and _event.get("power") is not None
                and _event.get("instance_id") == getattr(source, "instance_id", None)):
            _source_power = int(_event.get("power") or 0)
        else:
            _source_power = int(getattr(source, "power", 0) or 0)
        # RULE 107.1b-adjacent: "less than ~'s power" (Narset, Enlightened Exile) is strict, one under the ceiling form.
        spec = replace(spec, max_mana_value=_source_power - (spec.max_mana_value == SOURCE_POWER_LESS_THAN_BOUND))
    # PAR-215: "…with mana value less than or equal to the number of Plains you control" (Lay Down Arms) -- a
    # `continuous.count_selector` measured for the ability's controller while the target is offered (RULE 601.2c).
    for bound_attr in ("max_mana_value", "exact_mana_value"):
        bound = getattr(spec, bound_attr)
        if isinstance(bound, dict) and "count_selector" in bound:
            from .continuous import count_selector as _bound_count

            spec = replace(spec, **{bound_attr: _bound_count(state, controller_id, bound["count_selector"], source)})
    # PAR-353 (Spellstutter Sprite): "counter target spell with mana value X or less, where X is the number of Faeries you
    # control" -- the same count selector, measured for the controller on each offer (RULE 601.2c) and again when the
    # target's legality is rechecked on resolution (RULE 608.2b), as the 2007 ruling requires.
    _spell_bound = (spec.spell_filter or {}).get("max_mana_value")
    if isinstance(_spell_bound, dict) and "count_selector" in _spell_bound:
        from .continuous import count_selector as _spell_bound_count

        spec = replace(spec, spell_filter={**spec.spell_filter, "max_mana_value": _spell_bound_count(
            state, controller_id, _spell_bound["count_selector"], source)})
    if spec.max_mana_value == "counters_on_permanents_you_control":
        from .continuous import count_selector
        spec = replace(spec, max_mana_value=count_selector(state, controller_id, spec.max_mana_value))
    if spec.max_mana_value == "life_lost_this_turn":
        # "…with mana value less than or equal to the amount of life you lost this turn" (Betor, Ancestor's Voice).
        from .continuous import count_selector as _count_selector  # function-scoped: continuous imports this module

        spec = replace(spec, max_mana_value=_count_selector(state, controller_id, "life_lost_this_turn"))
    if spec.max_mana_value == "trigger_damage_amount":
        # "…with mana value X or less, where X is the amount of damage ~
        # dealt to that player." (Venerable Warsinger, PAR-60) — the firing
        # DAMAGE event's own ``amount``.
        spec = replace(spec, max_mana_value=int((trigger_event or {}).get("amount", 0) or 0))
    if spec.max_mana_value == TRIGGER_MANA_VALUE_LESS_THAN_BOUND:
        # Without a firing creature (a stale or foreign event) nothing is "lesser" than anything: no legal pick.
        _fired_mv = (trigger_event or {}).get("mana_value")
        spec = replace(spec, max_mana_value=(int(_fired_mv) - 1) if _fired_mv is not None else -1)
    if spec.max_mana_value == "trigger_spell_mana_value":
        # "…with mana value less than or equal to that spell's mana value." (Hammerhead Tyrant) — the
        # firing SPELL_CAST event's own ``mana_value``, as a ceiling (`exact_mana_value`'s sibling).
        spec = replace(spec, max_mana_value=int((trigger_event or {}).get("mana_value", 0) or 0))
    if spec.exact_mana_value == "trigger_subject_mana_value":
        # "…up to one target creature you don't control with the same mana value." (PAR-123, Boxing
        # Ring) — "the same" as the object that fired this group trigger: the event's own subject,
        # read live. With no such object nothing has "the same" mana value, so nothing is legal.
        event = trigger_event or {}
        firing = state.find_object(event.get("instance_id", event.get("source_id")))
        spec = replace(spec, exact_mana_value=(
            int(getattr(firing, "mana_value", 0) or 0)
            if firing is not None else -1
        ))
    if spec.exact_mana_value == "trigger_spell_mana_value":
        # "…with that spell's mana value." (PAR-74, Skyfire Kirin) — the
        # firing SPELL_CAST event's own ``mana_value`` (PAR-71's established
        # "that spell's mana value" referent, applied to a RULE 115 target
        # bound instead of a resolve-time amount).
        spec = replace(spec, exact_mana_value=int((trigger_event or {}).get("mana_value", 0) or 0))

    # ENG-72: every requirement is dispatched on its frame (`TargetSpec.frame`), never on its name; a kind no frame
    # describes offers nothing.
    frame = spec.frame
    if frame is None:
        return []
    return _legal_from_frame(state, controller_id, spec, frame, source, trigger_event)


#: The vocabulary `TargetSpec.count_selector` may name. Whitelisted like
#: every other card-text-derived name in this package; an unknown one falls
#: back to the printed ``count``.
TARGET_COUNT_SELECTORS: frozenset[str] = frozenset({
    "opponents", "players", "source_monstrosity_x", "source_x_paid", "source_twice_x_paid",
    # PAR-150: "up to X target creatures ..., where X is the number of times ~ was kicked" (Voyager Drake).
    "source_kicker_count",
    # Battlefront: "goad up to X target creatures, where X is the number of opponents you attacked this turn"
    # (Galvanizing Tenor) -- a history count, read through `continuous.count_selector` below.
    "opponents_attacked_this_turn",
    # Archipelagore announces targets using the source's mutate count (RULE 702.140c).
    "times_mutated",
})
#: PAR-150: "up to X target creatures ..., where X is your devotion to black" (Mogis's Marauder) -- RULE 202.2f;
#: any ``devotion_to_<colour>`` name `continuous.count_selector` knows is a valid target-count selector.
DEVOTION_COUNT_SELECTOR_PREFIX = "devotion_to_"
#: "Destroy up to X target lands, where X is the number of verse counters on ~" (Rumbling Crescendo): the source's own
#: counters of one kind, ``source_<kind>_counters`` (`continuous.count_selector`). RULE 602.2b/601.2c: an activated
#: ability announces its targets before paying costs, so the sacrificed source still carries its counters then.
SOURCE_COUNTERS_SELECTOR_PREFIX = "source_"
#: The ``kind`` of a dict `TargetSpec.count_selector` that reads a payload field of the firing trigger event (the
#: same spelling an amount uses, so `gate._event_amount_antecedent_ok` checks it against the ability's own trigger).
TRIGGER_EVENT_COUNT_KIND = "trigger_event"
SOURCE_COUNTERS_SELECTOR_SUFFIX = "_counters"


def resolved_count(
    spec: TargetSpec,
    state: Optional[GameState] = None,
    controller_id: Optional[str] = None,
    source: Optional[GameObject] = None,
    event: Optional[Any] = None,
) -> int:
    """How many targets ``spec`` wants *right now* (RULE 601.2c).

    ``spec.count`` unless it carries a `TARGET_COUNT_SELECTORS` name, in
    which case the number is read off the board as the spell/ability is
    announced. Never below 0 and never below the printed ``count`` when the
    board can't answer, so a caller can always treat the result as the number
    of picks to offer.
    """
    selector = spec.count_selector
    if isinstance(selector, dict):
        # PAR-284 milestone 22 / RULE 601.2c: a structured count (or the firing event's payload) read as announced.
        if state is None:
            return spec.count
        if selector.get("kind") == TRIGGER_EVENT_COUNT_KIND:
            # RULE 603.3d: the event that fired the ability is known when its targets are chosen. Only the event the
            # selector names counts (`gate._event_amount_antecedent_ok` already tied it to the ability's own trigger).
            payload = event.get(selector["field"]) if event is not None and event.type == selector.get("event") else None
            return max(0, int(payload or 0))
        from .continuous import count_selector as _count_selector  # function-scoped: continuous imports this module

        return max(0, _count_selector(state, controller_id, selector, source=source))
    if selector and selector.startswith(DEVOTION_COUNT_SELECTOR_PREFIX) and state is not None:
        from .continuous import count_selector as _count_selector  # function-scoped: continuous imports this module

        return max(0, _count_selector(state, controller_id, selector, source=source))
    if (selector and selector.startswith(SOURCE_COUNTERS_SELECTOR_PREFIX)
            and selector.endswith(SOURCE_COUNTERS_SELECTOR_SUFFIX) and state is not None):
        from .continuous import count_selector as _count_selector  # function-scoped: continuous imports this module

        return max(0, _count_selector(state, controller_id, selector, source=source))
    if not selector or selector not in TARGET_COUNT_SELECTORS or state is None:
        return spec.count
    if selector in ("opponents_attacked_this_turn", "times_mutated"):
        if selector == "times_mutated" and event is not None and source is not None:
            # RULE 603.3d / 608.2h: the source may leave before targets are chosen.
            visit = event.get("source_zone_incarnation")
            if visit is not None and visit != source.zone_incarnation:
                source = state.zone_visit_sources.get((source.instance_id, visit))
        from .continuous import count_selector as _count_selector  # function-scoped: continuous imports this module

        return max(0, _count_selector(state, controller_id, selector, source=source))
    if selector == "opponents":
        return sum(1 for p in state.living_players() if p.id != controller_id)
    if selector == "players":
        return len(state.living_players())
    if selector == "source_x_paid":
        # "Up to X target creatures phase out." (March of Swirling Mist,
        # MEC-42) — the spell's own announced {X} (`GameObject.x_paid`,
        # stamped by `RulesEngine.cast_spell`), read fresh at target-
        # gathering time rather than a fixed printed count.
        return max(0, int(getattr(source, "x_paid", 0) or 0))
    if selector == "source_kicker_count":
        # RULE 702.33: times the source was kicked as it was cast (`GameObject.kicker_count`, kept on the permanent
        # so its enters-the-battlefield trigger can read it).
        return max(0, int(getattr(source, "kicker_count", 0) or 0))
    if selector == "source_twice_x_paid":
        # "Exile up to twice X target cards from graveyards." (Erebos's Intervention) — 2 × the
        # announced {X}, read the same way as ``source_x_paid``.
        return max(0, 2 * int(getattr(source, "x_paid", 0) or 0))
    # "goad up to X target creatures" where X is the monstrosity just
    # announced — `GameObject.monstrosity_x` is stamped by
    # `RulesEngine.monstrosity` precisely so a *later* ability of the same
    # permanent can read the value that was paid rather than a fresh one.
    return max(0, int(getattr(source, "monstrosity_x", 0) or 0))


def add_target_budget_metadata(state, spec, entry):
    """The same target-count and aggregate axes for spell and ability UIs."""
    if spec.same_graveyard:
        entry['same_graveyard'] = True
        for option in entry['options']:
            target = state.find_object(option.get('instance_id'))
            option['graveyard_owner_id'] = target.owner_id if target else None
    if spec.any_number:
        entry.update(any_number=True, count=0, count_max=len(entry['options']))
    if spec.group_relation:
        entry['group_relation'] = spec.group_relation
        from .shared_type_targets import relation_option_fields
        for option in entry['options']:
            option.update(relation_option_fields(state.find_object(option.get('instance_id')), spec.group_relation))
    if spec.distinct_mana_values:
        entry['distinct_mana_values'] = True
        for option in entry['options']:
            target = state.find_object(option.get('instance_id'))
            option['mana_value'] = getattr(target, 'mana_value', 0) or 0
    for field, limit in [('power', spec.total_power_max), ('mana_value', spec.total_mana_value_max)]:
        if limit is None:
            continue
        entry[f'total_{field}_max'] = limit
        for option in entry['options']:
            target = state.find_object(option.get('instance_id'))
            option[field] = getattr(target, field, 0) or 0


def target_group_within_budget(spec: TargetSpec, targets: list[Any]) -> bool:
    """RULE 601.2c: all picks for one occurrence of target share its limit."""
    # RULE 601.2c: a single graveyard is a relation among this group's targets.
    if spec.same_graveyard and len({
        getattr(getattr(target, 'obj', target), 'owner_id', None) for target in targets
    }) > 1:
        return False
    if spec.shared_creature_type:
        from .shared_type_targets import targets_share_creature_type
        if not targets_share_creature_type(targets):
            return False
    if spec.group_relation:
        from .shared_type_targets import targets_satisfy_relation
        if not targets_satisfy_relation(spec.group_relation, targets):
            return False
    if spec.distinct_mana_values:
        values = [getattr(getattr(target, 'obj', target), 'mana_value', 0) or 0 for target in targets]
        if len(set(values)) != len(values):
            return False
    for field, limit in [('power', spec.total_power_max), ('mana_value', spec.total_mana_value_max)]:
        if limit is not None and sum(
            getattr(getattr(target, 'obj', target), field, 0) or 0 for target in targets
        ) > limit:
            return False
    return True


def budgeted_target_options(state, spec, options, picked=()):
    """Keep choices that fit the remaining aggregate budget of this group."""
    if (not spec.same_graveyard and not spec.shared_creature_type and not spec.group_relation
            and spec.total_power_max is None and spec.total_mana_value_max is None
            and not spec.distinct_mana_values):
        return options
    return [option for option in options if target_group_within_budget(spec,
        [*picked, state.find_object(option.get('instance_id'))])]


def expand_counts(
    specs: list[TargetSpec],
    state: Optional[GameState] = None,
    controller_id: Optional[str] = None,
    source: Optional[GameObject] = None,
    event: Optional[Any] = None,
) -> tuple[list[TargetSpec], list[int]]:
    """Split every multi-target requirement into one single-target spec each.

    The trigger-targeting path gathers **one pick per spec** (`RulesEngine.
    _continue_trigger_multi_target`), so an "up to N target creatures"
    requirement is offered as N consecutive rounds of the same spec rather
    than needing its own multi-select prompt. Returns the expanded list plus
    a parallel "span" list saying how many expanded specs each original one
    became, so the gathered groups can be collapsed back to one group per
    *original* spec before resolution — which is what `_apply_effects_
    partitioned` maps onto `GameEffect.target_specs`.

    A ``count`` of 1 (the overwhelming common case) expands to itself with a
    span of 1, so an unexpanded list is returned unchanged.

    ENG-30's ``count_max`` range ("N or M target X") expands to
    ``count_max`` rounds instead of ``count`` — the first ``count`` (the
    RULE 601.2c minimum) stay mandatory, the rest are marked ``optional``
    so `_continue_trigger_multi_target`'s existing "stop early" idiom (built
    for "up to N") is what lets the player decline once the minimum is met,
    without ever letting them decline below it.
    """
    expanded: list[TargetSpec] = []
    spans: list[int] = []
    for spec in specs:
        if spec.per_player in PER_PLAYER_SCOPES and state is not None:
            # PAR-130: one round per player, in turn order from the
            # controller, each scoped to that player (`scoped_player_id`).
            players = list(state.living_players())
            start = next((i for i, p in enumerate(players) if p.id == controller_id), 0)
            rounds = [
                replace(spec, per_player=None, scoped_player_id=p.id, count=1,
                        count_max=None, count_selector=None,
                        optional=spec.optional or spec.per_player == "any_opponents")
                for p in players[start:] + players[:start]
                if spec.per_player == "players" or p.id != controller_id
            ]
            expanded.extend(rounds)
            spans.append(len(rounds))
            continue
        minimum = max(0, resolved_count(spec, state, controller_id, source, event))
        if spec.count_selector and minimum == 0 and spec.count_max is None:
            # PAR-150: a dynamic count that resolved to 0 ("up to X target creatures ..., where X is the number of
            # times ~ was kicked", unkicked) asks for no target at all -- not one optional round, which would let the
            # player pick a creature the ability never named.
            spans.append(0)
            continue
        n = spec.count_max if spec.count_max is not None else minimum
        if spec.any_number and state is not None:
            n = len(legal_targets(state, controller_id, spec, source=source))
            spec = replace(spec, optional=True, count=1, any_number=False)
            if n == 0:
                spans.append(0)
                continue
        if n <= 1:
            expanded.append(spec)
            spans.append(1)
            continue
        # Each round asks for one target; "up to N" stays declinable per
        # round (RULE 115.1a lets the player stop early), a mandatory "N
        # target X" stays mandatory. A range spec mixes both: the first
        # ``minimum`` rounds mandatory, the rest declinable.
        for i in range(n):
            round_optional = spec.optional if spec.count_max is None else i >= minimum
            expanded.append(replace(spec, count=1, count_selector=None, optional=round_optional, count_max=None))
        spans.append(n)
    return expanded, spans


def collapse_groups(groups: list[list[Any]], spans: list[int]) -> list[list[Any]]:
    """The inverse of `expand_counts`: N gathered groups → one per original
    spec, so each effect still receives a single flat list of its own picks."""
    out: list[list[Any]] = []
    index = 0
    for span in spans:
        merged: list[Any] = []
        for _ in range(span):
            if index < len(groups):
                merged.extend(groups[index])
            index += 1
        out.append(merged)
    return out


def effects_target_specs(effects: Any, *, ability_source: bool = False) -> list[TargetSpec]:
    """Every RULE 115.1 requirement a raw effects list announces, in printed
    order — the shared body `ability_target_specs` wraps. Takes a bare
    effects list (not an ability) so a **modal** activated ability's own
    *chosen mode* (RULE 700.2, `ActivatedAbility.modes` — MEC-43's Umezawa's
    Jitte) can compute its own target requirements the same way
    `RulesEngine._trigger_target_specs` already lets a modal *triggered*
    ability's chosen mode do, without needing a throwaway ability-like
    wrapper object."""
    specs: list[TargetSpec] = []
    for effect in effects or []:
        specs.extend(stamped_specs(effect, ability_source=ability_source))
    return _mark_prior_target_antecedents(specs)


#: The frames of a plain "target player" / "target opponent" requirement (RULE 115.1): the antecedent of a following
#: "that player" requirement (`_mark_prior_target_antecedents`).  Compared structurally, not by name.
_PLAYER_REQUIREMENT_FRAMES = (tf.frame_for("player"), tf.frame_for("opponent"))


def is_player_requirement(requirement: Any) -> bool:
    """Whether ``requirement`` (a kind name, a frame, or its mapping) is a plain "target player" / "target opponent"."""
    frame = tf.frame_or_none(requirement)
    return frame is not None and frame in _PLAYER_REQUIREMENT_FRAMES


def _sole_permanent_scope(spec: TargetSpec) -> Optional[str]:
    """The controller scope of a requirement whose frame is one battlefield pool; ``None`` for any other frame."""
    frame = spec.frame
    if frame is None or len(frame.pools) != 1 or frame.pools[0].object != "permanent":
        return None
    return frame.pools[0].scope


def _mark_prior_target_antecedents(specs: list[TargetSpec]) -> list[TargetSpec]:
    """Mark dependent requirements backed by the immediately prior target.

    The parser gate admits only printed shapes where the preceding target is
    a player/opponent or an opponent-controlled permanent.  Keeping the same
    structural check here makes a bare ``TargetSpec`` unable to broaden its
    own scope merely because its kind contains ``that_player``.
    """
    marked: list[TargetSpec] = []
    for index, spec in enumerate(specs):
        scope = _sole_permanent_scope(spec)
        previous = specs[index - 1] if index else None
        previous_scope = _sole_permanent_scope(previous) if previous else None
        has_antecedent = bool(
            scope == SCOPE_THAT_PLAYER
            and previous is not None
            and (
                previous.frame in _PLAYER_REQUIREMENT_FRAMES
                or previous_scope in {SCOPE_NOT_YOU, SCOPE_NOT_YOU_STRICT}
            )
        )
        marked.append(replace(spec, prior_target_antecedent=True) if has_antecedent else spec)
    return marked


def ability_target_specs(ability: Any) -> list[TargetSpec]:
    """Every RULE 115.1 requirement an activated/triggered ability announces,
    in printed order — the ability-side sibling of `spell_target_specs`, and
    the same `GameEffect.target_specs` read `RulesEngine._trigger_target_specs`
    does (so a *single* effect wanting two differently-typed targets announces
    both)."""
    return effects_target_specs(getattr(ability, "effects", None) or [], ability_source=True)


def target_rounds(
    state: GameState, controller_id: str, source: GameObject, specs: list[TargetSpec]
) -> tuple[list[TargetSpec], list[int]]:
    """Requirements as offered to a player, plus a span per original spec.

    PAR-130: a `per_player` requirement ("for each opponent, gain control of
    target permanent that player controls") is announced as one round per
    player, each scoped to that player — shared by casts and activated
    abilities, and sibling to the trigger path's
    `_continue_trigger_multi_target` rounds. A round whose player
    controls nothing legal is left out (RULE 601.2c: no target is chosen for
    that player), so it never locks the spell. Every other requirement is
    offered as-is; its "up to N" rounds stay the client's own expansion.
    """
    rounds: list[TargetSpec] = []
    spans: list[int] = []
    for spec in specs:
        if spec.per_player not in PER_PLAYER_SCOPES:
            rounds.append(spec)
            spans.append(1)
            continue
        expanded, _ = expand_counts([spec], state, controller_id, source)
        live = []
        for round_spec in expanded:
            if not legal_targets(state, controller_id, round_spec, source=source):
                continue
            player = state.player_by_id(round_spec.scoped_player_id)
            name = getattr(player, "name", None) or round_spec.scoped_player_id
            live.append(replace(round_spec, description=f"{round_spec.label()} ({name})"))
        rounds.extend(live)
        spans.append(len(live))
    return rounds, spans


def spell_target_rounds(
    state: GameState, controller_id: str, obj: GameObject
) -> tuple[list[TargetSpec], list[int]]:
    """``obj``'s cast requirements expanded by :func:`target_rounds`."""
    return target_rounds(state, controller_id, obj, spell_target_specs(obj))


def per_player_groups(
    state: GameState,
    controller_id: str,
    obj: GameObject,
    targets: Optional[list[Any]],
    target_groups: Optional[list[list[Any]]],
) -> Optional[list[list[Any]]]:
    """The cast path's picks for a spell with a `per_player` requirement,
    validated round by round and merged back to one group per
    `spell_target_specs` entry (PAR-130).

    The caster answers the requirements `requirements_with_targets` offered —
    one per *round* — either as ``target_groups`` (one group per round) or,
    when only one round was offered or an "up to 1" round was declined, as the
    flat ``targets`` list. Each `per_player` round takes at most one pick,
    legal for that round (so controlled by that round's player); the rounds
    are then collapsed so the effect receives one flat list of its picks.
    Returns ``target_groups`` untouched for a spell with no `per_player`
    requirement.
    """
    return per_player_target_groups(
        state, controller_id, obj, spell_target_specs(obj), targets, target_groups,
    )


def per_player_target_groups(
    state: GameState,
    controller_id: str,
    source: GameObject,
    specs: list[TargetSpec],
    targets: Optional[list[Any]],
    target_groups: Optional[list[list[Any]]],
) -> Optional[list[list[Any]]]:
    """General cast/activation implementation behind ``per_player_groups``."""
    if not any(spec.per_player in PER_PLAYER_SCOPES for spec in specs):
        return target_groups
    rounds, spans = target_rounds(state, controller_id, source, specs)
    name = source.name
    if target_groups is None and len(specs) == 1:
        # The only requirement: the flat list is its picks, from any rounds.
        picks = list(targets or [])
        owners = [
            next((r for r in rounds if getattr(p, "instance_id", None) in _round_ids(state, controller_id, source, r)), None)
            for p in picks
        ]
        if any(owner is None for owner in owners) or len({id(o) for o in owners}) != len(owners):
            raise ValueError(f"{name}: one legal target per player")
        missing = [r for r in rounds if not r.optional and not any(o is r for o in owners)]
        if missing:
            raise ValueError(f"{name}: a target is required for {missing[0].label()}")
        return [picks]
    if target_groups is None and len(rounds) <= 1:
        target_groups = [list(targets or [])] if rounds else []
    elif target_groups is None:
        target_groups = partition_targets(rounds, targets)
    if target_groups is None or len(target_groups) != len(rounds):
        raise ValueError(f"{name}: send one target group per offered requirement")
    for round_spec, group in zip(rounds, target_groups):
        if round_spec.scoped_player_id is None:
            continue
        if len(group) > 1:
            raise ValueError(f"{name}: one target per player")
        legal = _round_ids(state, controller_id, source, round_spec)
        if any(getattr(pick, "instance_id", None) not in legal for pick in group):
            raise ValueError(f"{name}: illegal target for {round_spec.label()}")
        if not group and not round_spec.optional:
            raise ValueError(f"{name}: a target is required for {round_spec.label()}")
    return collapse_groups(target_groups, spans)


def _round_ids(state: GameState, controller_id: str, obj: GameObject, spec: TargetSpec) -> set[Any]:
    """The instance ids one requirement round may legally pick."""
    return {o.get("instance_id") for o in legal_targets(state, controller_id, spec, source=obj)}


def requirements_with_targets(
    state: GameState, controller_id: str, obj: GameObject
) -> list[dict[str, Any]]:
    """Each of ``obj``'s target requirements paired with its legal options
    (a `per_player` requirement as one entry per round — `spell_target_rounds`)."""
    out: list[dict[str, Any]] = []
    for spec in spell_target_rounds(state, controller_id, obj)[0]:
        if spec.chooser:
            blocked = chooser_requirement_entry(state, controller_id, spec, obj)
            if blocked is not None:
                out.append(blocked)
            continue
        entry = {
            "kind": spec.kind,
            "optional": spec.optional,
            # RULE 601.2c: resolved now, since a `count_selector` reads
            # the board as the spell is announced. For a `count_max` range
            # this is the *minimum* — the number of rounds that stay
            # mandatory; `count_max` below is how many rounds to offer in
            # total (ENG-30).
            "count": resolved_count(spec, state, controller_id, obj),
            "label": spec.label(),
            "options": legal_targets(state, controller_id, spec, source=obj),
            "distinct_controllers": spec.distinct_controllers,
            "distinct_from_others": spec.distinct_from_others,
            "polarity": spec.polarity,
        }
        add_target_budget_metadata(state, spec, entry)
        if isinstance(spec.count_selector, str) and spec.count_selector in {"source_x_paid", "source_twice_x_paid"}:
            entry["count_from_x"] = 2 if spec.count_selector == "source_twice_x_paid" else 1
        bounds = [read_stat for key, read_stat in SOURCE_X_STAT_BOUND_KEYS.items()
                  if (spec.creature_filter or {}).get(key)]
        if bounds:
            for option in entry["options"]:
                target = state.find_object(option.get("instance_id"))
                if target is not None:
                    option["minimum_x"] = max(read_stat(target) or 0 for read_stat in bounds)
        if spec.count_max is not None:
            entry["count_max"] = spec.count_max
        out.append(entry)
    return out


def chooser_opponents(state: GameState, controller_id: str) -> list[Player]:
    """The players who could be "an opponent" of ``controller_id`` for an "of an opponent's choice" requirement
    (RULE 102.2 / 800.4a: living opponents)."""
    return [p for p in state.living_players() if p.id != controller_id]


def chooser_options(
    state: GameState,
    controller_id: str,
    chooser_id: str,
    spec: TargetSpec,
    source: Optional[GameObject] = None,
    trigger_event: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """What opponent ``chooser_id`` may pick for the "of an opponent's choice" requirement ``spec`` (MEC-118).

    The legality is the spell controller's -- "you" and "you don't control" in the requirement still mean the player
    who controls the spell or ability (RULE 115.1, Cuombajj Witches ruling: the opponent chooses, the controller
    controls) -- except ``chooser_controls`` ("they control"), which narrows the pool to the chooser's own
    permanents (Evangelize's ruling: the target is a creature the chosen opponent controls)."""
    options = legal_targets(state, controller_id, spec, source=source, trigger_event=trigger_event)
    if not spec.chooser_controls:
        return options
    kept = []
    for option in options:
        if "instance_id" in option:
            obj = state.find_object(option["instance_id"])
            if obj is None or obj.controller_id != chooser_id:
                continue
        elif option.get("player_id") != chooser_id:
            continue
        kept.append(option)
    return kept


def chooser_requirement_satisfiable(
    state: GameState,
    controller_id: str,
    spec: TargetSpec,
    source: Optional[GameObject] = None,
    trigger_event: Optional[dict[str, Any]] = None,
) -> bool:
    """RULE 601.2c / 603.3c for an "of an opponent's choice" requirement: the spell can be cast (the trigger put on
    the stack) only if some opponent has a legal target to pick; an "up to" requirement is never blocked."""
    if spec.optional:
        return True
    return any(
        chooser_options(state, controller_id, opponent.id, spec, source, trigger_event)
        for opponent in chooser_opponents(state, controller_id)
    )


def chooser_requirement_entry(
    state: GameState, controller_id: str, spec: TargetSpec, source: Optional[GameObject]
) -> Optional[dict[str, Any]]:
    """The offer entry for an "of an opponent's choice" requirement: ``None`` (the controller is never asked, so
    nothing is offered) while some opponent can answer, else an empty mandatory entry that locks the action
    (`all_requirements_satisfiable`, RULE 601.2c)."""
    if chooser_requirement_satisfiable(state, controller_id, spec, source):
        return None
    return {
        "kind": spec.kind, "optional": False, "count": 1, "label": spec.label(), "options": [],
        "distinct_controllers": False, "distinct_from_others": False, "polarity": spec.polarity,
    }


def with_chooser_slots(
    specs: list[TargetSpec], targets: Optional[list[Any]], target_groups: Optional[list[list[Any]]],
) -> Optional[list[list[Any]]]:
    """The caster's picks widened to one group per requirement, with an empty group where an opponent chooses
    (MEC-118, RULE 601.2c).

    The controller answers only the requirements `requirements_with_targets` offered, so ``targets`` /
    ``target_groups`` cover the non-chooser specs; the chooser slots stay ``[]`` until the engine fills them from
    the opponent's answer (`RulesEngine._begin_opponent_targets`).  A spell with no chooser requirement gets
    ``target_groups`` back untouched."""
    if not any(spec.chooser for spec in specs):
        return target_groups
    own = [spec for spec in specs if not spec.chooser]
    if target_groups is not None and len(target_groups) == len(specs):
        return target_groups
    if target_groups is None:
        if len(own) <= 1:
            groups = [list(targets or [])] if own else []
        else:
            groups = partition_targets(own, targets)
            if groups is None:
                raise ValueError("send one target group per offered requirement")
    else:
        groups = [list(group) for group in target_groups]
    if len(groups) != len(own):
        raise ValueError("send one target group per offered requirement")
    answers = iter(groups)
    return [[] if spec.chooser else next(answers) for spec in specs]


def partition_targets(
    specs: list[TargetSpec], targets: Optional[list[Any]]
) -> Optional[list[list[Any]]]:
    """A flat, in-printed-order ``targets`` list → one group per spec.

    RULE 115.1: a caster picks targets requirement by requirement in printed
    order (`requirements_with_targets`, and the board UI walks exactly that
    list), so a flat list of the expected length is unambiguously the
    concatenation of the groups — which is what `StackItem.target_groups`
    wants when 2+ *different* effects each need their own target ("target
    creature you control gets +1/+2 …. It fights target creature you don't
    control.").

    Returns ``None`` — meaning "keep the old shared-list behaviour" — for
    anything ambiguous: fewer than two requirements (nothing to partition),
    or a length that doesn't match the requirements' total ``count``, which
    is exactly what an *optional* requirement declined mid-list produces
    (the picks shift and no server-side rule can tell which slot was
    skipped). A client that can decline has to send explicit
    ``target_groups`` instead; `gameBoardView.js` does.
    """
    if targets is None or len(specs) < 2:
        return None
    sizes = [max(1, spec.count) for spec in specs]
    if len(targets) != sum(sizes):
        # RULE 601.2c: exactly one requirement whose size is the announced X / kicker count ("... to each of X
        # target creatures", Spinning Wheel Kick) takes whatever the fixed requirements leave over, so the flat
        # list still has one unambiguous reading. Any other count mismatch (a declined optional slot) stays unknown.
        variable = [i for i, spec in enumerate(specs) if spec.count_selector]
        if len(variable) != 1 or any(spec.optional and not spec.count_selector for spec in specs):
            return None
        fixed = sum(size for i, size in enumerate(sizes) if i != variable[0])
        sizes[variable[0]] = len(targets) - fixed
        if not 0 <= sizes[variable[0]] <= specs[variable[0]].count:
            return None
    groups: list[list[Any]] = []
    index = 0
    for spec, take in zip(specs, sizes):
        groups.append(list(targets[index:index + take]))
        index += take
    return groups


def validate_that_player_groups(
    specs: list[TargetSpec], target_groups: Optional[list[list[Any]]], source_name: str,
) -> None:
    """Validate a prior player target as a later ``that player`` scope.

    The offer for the dependent requirement is necessarily the union of all
    players' matching permanents. RULE 601.2c finalization is the point at
    which both choices are known, so reject a permanent not controlled by
    the immediately preceding target's player/controller.
    """
    if target_groups is None:
        return
    for index, (spec, group) in enumerate(zip(specs, target_groups)):
        if not spec.prior_target_antecedent:
            continue
        if not group:
            # An "up to one" dependent requirement may be declined; there
            # is then no controller relation to validate.
            continue
        previous = target_groups[index - 1] if index else []
        antecedent_id: Optional[str] = None
        if len(previous) == 1:
            antecedent_id = getattr(previous[0], "id", None)
            if antecedent_id is None:
                antecedent_id = getattr(previous[0], "controller_id", None)
        if antecedent_id is None or any(
            getattr(target, "controller_id", None) != antecedent_id for target in group
        ):
            raise ValueError(f"{source_name}: target is not controlled by that player")


def all_requirements_satisfiable(requirements: list[dict[str, Any]], state: Optional[GameState] = None) -> bool:
    """Whether every requirement has enough legal targets to be castable.

    RULE 601.2c: a mandatory "N target X" needs at least ``N`` legal
    options to be castable at all; an "up to N" requirement is never
    locked (0 is always a legal choice, same as the existing "up to one").

    With ``state``, a requirement carrying a cross-target ``group_relation`` ("two target creatures that share no
    creature types") also needs *some* group of ``N`` options that satisfies it (RULE 601.2c: the targets are chosen
    together), so a board with no such group does not offer a cast that could never be announced.
    """
    return all(req["optional"] or _requirement_satisfiable(req, state) for req in requirements)


def _requirement_satisfiable(requirement: dict[str, Any], state: Optional[GameState]) -> bool:
    """One mandatory requirement: enough options, and (given ``state``) a group of them meeting its relation."""
    options = requirement["options"]
    count = requirement.get("count", 1)
    if not isinstance(count, int):
        # RULE 601.2b / 107.3: a still-variable count ("X target ...") is announced with the spell; until then it is
        # "any number up to what is legal", which never makes the cast impossible.
        return True
    if len(options) < count:
        return False
    relation = requirement.get("group_relation")
    if not relation or state is None or count < 2:
        return True
    from .shared_type_targets import targets_satisfy_relation

    objects = [state.find_object(option.get("instance_id")) for option in options]
    return any(targets_satisfy_relation(relation, group) for group in itertools.combinations(objects, count))
