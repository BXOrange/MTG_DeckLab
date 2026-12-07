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
from ..models.cards.card_query import is_nonland_permanent_card, is_permanent_card
from ..parser.oracle.spec import GRAVEYARD_UNION_CARD_TYPES, TARGET_CHOOSER_OPPONENT, UNION_KIND_PREFIX
from . import combat
from .hexproof_from_quality import blocked_by_scoped_hexproof

#: A graveyard-card target's *scope* — whose graveyard(s) are searched — by
#: its `graveyard_*`/`any_graveyard_*`/`opponent_graveyard_*` kind prefix.
#: ``"own"`` is the controller's own graveyard (RULE 115, the recursion/
#: reanimation family — Regrowth/Reanimate-shaped, always says "your
#: graveyard"); ``"any"`` is Magic's "a graveyard" — one card from any single
#: graveyard, whosever it is (Deathrite Shaman, Virtue of Persistence);
#: ``"opponent"`` is "an opponent's graveyard" specifically (Puppeteer
#: Clique). Each maps to a `_GRAVEYARD_TYPE_FILTERS` suffix appended after
#: the prefix, e.g. ``graveyard_creature``/``any_graveyard_land``/
#: ``opponent_graveyard_card``.
_GRAVEYARD_SCOPE_PREFIXES: dict[str, str] = {
    "graveyard": "own",
    "any_graveyard": "any",
    "opponent_graveyard": "opponent",
    "defending_graveyard": "defending",
    # "choose up to one target creature card in **that player's** graveyard" (Afterlife from the Loam) — the player
    # a `per_player` round is scoped to (`TargetSpec.scoped_player_id`).
    "that_player_graveyard": "that_player",
}
#: A graveyard-card target's card-*type* filter, by kind suffix — the same
#: characteristics `_spell_matches_filter` checks for a "spell" target, just
#: read off the graveyard card's printed characteristics instead (no
#: layer-engine pass applies to a card that isn't on the battlefield).
_GRAVEYARD_TYPE_FILTERS: dict[str, Any] = {
    "card": lambda o: True,
    "creature": lambda o: o.is_creature,
    "noncreature": lambda o: not o.is_creature,
    "attacking_or_blocking_creature": lambda o: (
        o.is_creature and (o.attacking or o.blocking is not None)
    ),
    "land": lambda o: o.is_land,
    # "target basic land card in your graveyard" (Groundskeeper).
    "basic_land": lambda o: bool(o.is_land) and o.has_supertype("basic"),
    "artifact": lambda o: bool(o.is_artifact),
    "enchantment": lambda o: bool(o.is_enchantment),
    "planeswalker": lambda o: bool(o.is_planeswalker),
    # "exile up to one target non-Aura enchantment card from your graveyard"
    # (Anikthea, Hand of Erebos — PAR-30 reanimator-token residue): an
    # enchantment whose printed type line carries no "Aura" subtype.
    "non_aura_enchantment": lambda o: bool(o.is_enchantment)
    and not o.has_subtype("aura"),
    "instant_or_sorcery": lambda o: bool(o.is_instant or o.is_sorcery),
    # "target instant card from your graveyard" (Torrential Gearhulk).
    "instant": lambda o: bool(o.is_instant),
    # "target instant, sorcery, or artifact card from your graveyard" (Scholar of the Lost Trove).
    "instant_sorcery_or_artifact": lambda o: bool(o.is_instant or o.is_sorcery or o.is_artifact),
    # "target **sorcery** card in your graveyard gains flashback…" (MEC-24,
    # Recoup) — the sorcery-only narrowing of the combined filter above.
    "sorcery": lambda o: bool(o.is_sorcery),
    # RULE 110.4: a permanent card has any permanent type -- battle included (`card_query.is_permanent_card`).
    "permanent": lambda o: is_permanent_card(o.card),
    "nonland_permanent": lambda o: is_nonland_permanent_card(o.card),
    # "Put target artifact or creature card from a graveyard onto the
    # battlefield…" (MEC-43 round 2, Beacon of Unrest) — the artifact
    # sibling of `creature_or_planeswalker` below.
    "artifact_or_creature": lambda o: o.is_creature or bool(o.is_artifact),
    # "return all artifact and enchantment cards from your graveyard to the battlefield" (Brilliant
    # Restoration, Redress Fate) — the artifact/enchantment union, same idiom as above.
    "artifact_or_enchantment": lambda o: bool(o.is_artifact or o.is_enchantment),
    # "return a creature or planeswalker card from your graveyard to your
    # hand" (Takenuma, Abandoned Mire's Channel ability) — the union of the
    # two single-type filters, same idiom as `instant_or_sorcery` above.
    "creature_or_planeswalker": lambda o: o.is_creature or o.is_planeswalker,
    # "return target rebel/mercenary permanent card … from your graveyard
    # to the battlefield." (PAR-77, Ramosian Revivalist) — Rebel/Mercenary
    # are exclusively creature subtypes in paper Magic, so a type-line
    # substring check alone already narrows correctly (mirrors PAR-70's
    # identical reasoning for the search-criteria sibling of this filter).
    "rebel_permanent": lambda o: o.has_subtype("rebel"),
    "mercenary_permanent": lambda o: o.has_subtype("mercenary"),
    # "exile target equipment, instant, or sorcery card from your graveyard" (Thor, God of Thunder).
    "equipment_instant_or_sorcery": lambda o: bool(o.is_instant or o.is_sorcery)
    or o.has_subtype("equipment"),
    # "exile target noncreature, nonland card from your graveyard" (Practiced Scrollsmith).
    "noncreature_nonland": lambda o: not o.is_creature and not o.is_land,
    # "return target noncreature artifact card with mana value 1 or less from your graveyard to the battlefield"
    # (Salvaging Station): an artifact card that is not also a creature card (RULE 205.4b).
    "noncreature_artifact": lambda o: bool(o.is_artifact) and not o.is_creature,
    # "exile target card with a cycling ability from your graveyard" (Rooting Moloch) -- RULE 702.29: cycling, and
    # typecycling/landcycling, are cycling abilities; the word marks them all in the printed rules text.
    "card_with_cycling": lambda o: "cycling" in (o.card.oracle_text or "").lower()
    or any("cycling" in str(k).lower() for k in o.card.keywords),
    # "target Zombie card from your graveyard" (Unholy Grotto, Rot Hulk) — a creature subtype on the printed type line.
    "zombie_card": lambda o: o.has_subtype("zombie"),
    # "put target creature or battle card from your graveyard on top of your library" (Flitting Guerrilla, PAR-162).
    "creature_or_battle": lambda o: o.is_creature or bool(o.is_battle),
    # "put an instant, sorcery, or battle card from your graveyard on top of your library" (Halo-Charged Skaab).
    "instant_sorcery_or_battle": lambda o: bool(o.is_instant or o.is_sorcery or o.is_battle),
    # "return target creature or Vehicle card from your graveyard to the battlefield" (Back on Track). RULE 301.7: a Vehicle
    # is an artifact whose printed type line is never "creature", so a graveyard card must match either word.
    "creature_or_vehicle": lambda o: o.is_creature or o.has_subtype("vehicle"),
    # "return a creature or land card from your graveyard to your hand" (Grapple with the Past).
    "creature_or_land": lambda o: o.is_creature or o.is_land,
    # "return a nonland card of an opponent's choice from your graveyard to your hand" (Tasigur, the Golden Fang).
    "nonland_card": lambda o: not o.is_land,
    # "return X target nonlegendary cards from your graveyard to your hand" (Shigeki, Jukai Visionary).
    "nonlegendary_card": lambda o: not o.is_legendary,
    # "put target non-Dragon creature card from a graveyard onto the battlefield" (Junji, the Midnight Sky).
    "non_dragon_creature": lambda o: o.is_creature and not o.has_subtype("dragon"),
    # "return target Aura or Equipment card from your graveyard to your hand" (Red XIII, Proud Warrior).
    "aura_or_equipment": lambda o: any(w in o.card.type_line.lower() for w in ("aura", "equipment")),
    # "return target Equipment or Vehicle card from your graveyard to your hand" (Cid, Freeflier Pilot).
    "equipment_or_vehicle": lambda o: any(w in o.card.type_line.lower() for w in ("equipment", "vehicle")),
    # "return target non-Assassin historic card from your graveyard to your hand" (Elena, Turk Recruit) — historic is artifact,
    # legendary or Saga (RULE 700.6).
    "non_assassin_historic": lambda o: (
        (bool(o.is_artifact) or o.is_legendary or o.has_subtype("saga"))
        and not o.has_subtype("assassin")
    ),
    # "exile target historic card from your graveyard" (Rona, Disciple of Gix): RULE 700.6 -- artifact, legendary or Saga.
    "historic_card": lambda o: bool(o.is_artifact) or o.is_legendary or o.has_subtype("saga"),
    # "exile up to 2 target legendary creature cards from your graveyard" (The Kenriths' Royal Funeral).
    "legendary_creature": lambda o: o.is_creature and o.is_legendary,
    # "return target artifact creature card with mana value 3 or less from your graveyard to the battlefield" (Resistance Is
    # Futile): both card types at once (an intersection, unlike the unions above).
    "artifact_creature": lambda o: o.is_creature and bool(o.is_artifact),
    # "return target Spacecraft card from your graveyard to your hand" (Emergency Holographic Crew): a Spacecraft is an
    # artifact subtype (RULE 301.7-adjacent), so the printed type line is the test.
    "spacecraft_card": lambda o: o.has_subtype("spacecraft"),
    # "return one or two target creature and/or Spacecraft cards ..." (Stray from History): "and/or" is a card of either type.
    "creature_or_spacecraft": lambda o: o.is_creature or o.has_subtype("spacecraft"),
    # "return target non-Doctor permanent card from your graveyard to your hand" (Dr. Leonard "Bones" McCoy).
    "non_doctor_permanent": lambda o: is_permanent_card(o.card) and not o.has_subtype("doctor"),
}
#: PAR-295 (RULE 205.2a): a graveyard pick naming any union of card types ("creature or enchantment card", "artifact,
#: enchantment, or planeswalker card", "instant and/or sorcery cards") is one generated kind per subset of the card types,
#: ``types_<a>_<b>...`` in alphabetical order; a card matches when it has any listed type. The parser builds the suffix
#: with `spec.UNION_KIND_PREFIX` + the sorted type words.
#: Card types a graveyard union may list, with the German stem the pick's label is built from.
_GRAVEYARD_UNION_TYPES: dict[str, tuple[str, Any]] = {
    "artifact": ("Artefakt", lambda o: bool(o.is_artifact)),
    "battle": ("Schlacht", lambda o: bool(o.is_battle)),
    "creature": ("Kreaturen", lambda o: o.is_creature),
    "enchantment": ("Verzauberungs", lambda o: bool(o.is_enchantment)),
    "instant": ("Spontanzauber", lambda o: bool(o.is_instant)),
    "land": ("Land", lambda o: o.is_land),
    "planeswalker": ("Planeswalker", lambda o: o.is_planeswalker),
    "sorcery": ("Hexerei", lambda o: bool(o.is_sorcery)),
}
assert tuple(_GRAVEYARD_UNION_TYPES) == GRAVEYARD_UNION_CARD_TYPES  # the parser's vocabulary is this table's keys
#: A union names at least two types (one type is its own kind).
_GRAVEYARD_UNION_MIN_TYPES = 2


def _union_filter(words: tuple[str, ...]) -> Any:
    predicates = [_GRAVEYARD_UNION_TYPES[w][1] for w in words]
    return lambda o: any(p(o) for p in predicates)


def _union_label(words: tuple[str, ...]) -> str:
    stems = [_GRAVEYARD_UNION_TYPES[w][0] for w in words]
    return f"{'-, '.join(stems[:-1])}- oder {stems[-1]}karte"


_GRAVEYARD_UNION_LABELS: dict[str, str] = {}
for _size in range(_GRAVEYARD_UNION_MIN_TYPES, len(_GRAVEYARD_UNION_TYPES) + 1):
    for _words in itertools.combinations(sorted(_GRAVEYARD_UNION_TYPES), _size):
        _GRAVEYARD_TYPE_FILTERS[UNION_KIND_PREFIX + "_".join(_words)] = _union_filter(_words)
        _GRAVEYARD_UNION_LABELS[UNION_KIND_PREFIX + "_".join(_words)] = _union_label(_words)
#: Every ``{prefix}_{suffix}`` combination — the full graveyard-target kind
#: vocabulary (docs/09's Regrowth/Reanimate/Deathrite Shaman/Virtue of
#: Persistence family). ``graveyard_creature`` keeps its pre-existing bare
#: name (no redundant "_card"), matching the one kind this module already
#: had before generalizing.
_GRAVEYARD_TARGET_KINDS: frozenset[str] = frozenset(
    f"{prefix}_{suffix}" for prefix in _GRAVEYARD_SCOPE_PREFIXES for suffix in _GRAVEYARD_TYPE_FILTERS
)

#: The target categories the engine can resolve to concrete board objects.
#: "any" is Magic's "any target" (RULE 115.4): a creature, player,
#: planeswalker, or battle (MEC-43 widened `legal_targets`'s own "any"
#: branch to the last two — previously creature/player only, a stale
#: simplification from before either card type was modeled). Extend as new
#: restrictions land.
#: ``creature_you_control``/``land_you_control`` narrow a battlefield pick to
#: the controller's own permanents (RULE 115/603.3c, or a non-"target"
#: resolve-time choice among one's own permanents modeled the same way, e.g.
#: a bounce-land's "return a land you control…"); the `graveyard_*`/
#: `any_graveyard_*`/`opponent_graveyard_*` family (see
#: `_GRAVEYARD_TARGET_KINDS`) is a card of some type in some graveyard.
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
SOURCE_POWER_BOUND = "source_power"
SOURCE_POWER_LESS_THAN_BOUND = "source_power_less_than"
#: PAR-295: "with lesser mana value" (Havi, Scrap Trawler) -- strictly below the mana value the creature that died / was
#: sacrificed had (RULE 608.2h / 113.7a last known information, the firing DIES/SACRIFICE event's ``mana_value``).
TRIGGER_MANA_VALUE_LESS_THAN_BOUND = "trigger_mana_value_less_than"

#: RULE 115.1/601.2c: the value of `TargetSpec.chooser` for "of an opponent's choice".
CHOOSER_OPPONENT = TARGET_CHOOSER_OPPONENT

ALLOWED_TARGET_KINDS: frozenset[str] = frozenset(
    {
        "any", "creature", "haunted_creature", "attacking_or_blocking_creature", "creature_blocking_source", "permanent", "permanent_or_player", "player", "spell",
        # RULE 702.165a Backup — "target creature" that explicitly includes
        # the source itself (PAR-26). Since BUG-57 the plain `creature` branch offers the source too, so this kind
        # differs from it only by name.
        "creature_including_self",
        # Single-type permanent targets (RULE 115.1c — "target artifact"/
        # "target enchantment"/"target land"), any controller's.
        "artifact", "enchantment", "land", "planeswalker", "battle", "noncreature_artifact",
        # "target activated or triggered ability" (RULE 115/608.2b — Stifle/
        # Trickbind-shaped, ENG-26) — the stack-item-identity sibling of
        # ``"spell"``: an ability `StackItem` has no `.obj` a target
        # descriptor could key off (see `StackItem.stack_id`'s own
        # docstring), so these kinds are keyed by that instead. RULE 602.1
        # activated-only counters narrow the stack item's category.
        "ability", "ability_you_control", "activated_ability",
        # "target spell or ability" (Deflecting Swat's real printed
        # wording) — the union of ``"spell"`` and ``"ability"`` above, both
        # option shapes side by side in one list.
        "spell_or_ability",
        # "target player who was dealt combat damage by ~ this turn" (Hope of
        # Ghirapur) — `player` narrowed by a per-turn damage *history*, the
        # one target kind here answered from a record rather than the board.
        "player_dealt_combat_damage_by_source",
        # "target opponent" (MEC-11's Indoraptor-shaped, simplified from "an
        # opponent **at random**" — see the catalogue entry) — `player`
        # narrowed to exclude the ability's own controller.
        "opponent",
        "creature_you_control", "land_you_control", "other_land", "other_land_you_control",
        # "target land an opponent controls" (Political Trickery/Vedalken
        # Plotter's own exchange-control targets, PAR-29) — the
        # `land_you_control` mirror, same "you control"/"you don't
        # control" pairing `nonland_permanent_you_control`/`_dont_control`
        # already has.
        "land_you_dont_control",
        # RULE 109.5's "*another* target creature you control" (Giver of
        # Runes) — `creature_you_control` minus the ability's own source.
        "other_creature_you_control",
        "other_creature",
        # "target creature or enchantment you control" (MEC-43 round 4D,
        # Heliod, Sun-Crowned) — the two-type-union sibling of
        # `creature_you_control`, same "you control" scoping.
        "creature_or_enchantment_you_control",
        # "target creature or land you control" (PAR-124, Vengeant Earth) —
        # the land sibling of `creature_or_enchantment_you_control` above.
        "creature_or_land_you_control",
        # "target creature or Vehicle you control" (Roaring Earth).
        "creature_or_vehicle_you_control",
        # "target Vehicle" / "another target Vehicle you control" (Mech Hangar, Peacewalker Colossus, Mobilizer Mech).
        "vehicle",
        "other_vehicle_you_control",
        # "choose another target player" under a spell-cast trigger (The Lord of Pain): any living player except the one
        # who cast the spell (the firing event's ``player_id``).
        "player_other_than_event_player",
        # "another target creature or land you control" (Saryth, the Viper's
        # Fang) — the source-excluding sibling of the entry above.
        "another_creature_or_land_you_control",
        # "another target planeswalker or creature you control" (Jace, Multiverse Architect's −3) — the planeswalker
        # sibling of the entry above.
        "another_creature_or_planeswalker_you_control",
        # "Equip planeswalker {1}" / "Equip creature or planeswalker {3}" (Luxior, Giada's Gift; Luxior and Shadowspear)
        # -- the equip ability's own RULE 115 target (hexproof and protection apply), unlike the enter-as-copy pool
        # `creature_or_planeswalker_you_control`.
        "planeswalker_you_control",
        "targetable_creature_or_planeswalker_you_control",
        # "two target artifacts, creatures, and/or lands you control" (Ghostly
        # Flicker) — the three-type union sibling of the entries above.
        "artifact_creature_or_land_you_control",
        # "target permanent you own" (Venser, the Sojourner) — owner-scoped, unlike
        # `permanent_you_control`: a permanent an opponent controls but you own counts.
        "permanent_you_own",
        # "target creature you **don't** control" (Archdruid's Charm's second
        # mode) — the mirror image of `creature_you_control`.
        "creature_you_dont_control",
        "werewolf_creature",
        "creature_defending_player_controls",
        # "target artifact you don't control" (Vandalblast) — the same
        # mirror-image shape as `creature_you_dont_control`, for artifacts.
        "artifact_you_dont_control",
        # PAR-128: the rest of the "an opponent controls / you don't control"
        # scope over a permanent-type pool, composed by the parser's target
        # grammar (`subgrammars.NOT_YOU_TARGET_KINDS`) rather than per phrase.
        "enchantment_you_dont_control",
        "artifact_or_enchantment_you_dont_control",
        "artifact_or_creature_you_dont_control",
        # "choose target Human or artifact an opponent controls" (Opportunistic Dragon) — a creature-subtype
        # word unioned with the artifact type, scoped to an opponent's permanents.
        "human_or_artifact_you_dont_control",
        # PAR-104: the three-type union scoped to an opponent ("exile target artifact, creature, or enchantment an
        # opponent controls" — Trapped in the Screen, Banishment-shaped), composed by the same target grammar.
        "artifact_creature_or_enchantment_you_dont_control",
        # "target permanent an opponent controls" (Assassin's Trophy/
        # Geomancer's Gambit) — the same mirror-image shape, unscoped by
        # permanent type (unlike the narrower `nonland_permanent_you_dont_
        # control` a couple of names).
        "permanent_you_dont_control",
        # "target permanent you own/control." (Reality Scramble) — the
        # controller-scoped mirror of `permanent_you_dont_control` above.
        "permanent_you_control",
        # "target permanent you neither own nor control" (PAR-30 — Conjured
        # Currency) — the double-negative sibling excluding both ownership
        # and control, unlike either single-negative kind above.
        "permanent_you_neither_own_nor_control",
        # "{T}: Transform target Incubator token you control." (Progenitor
        # Exarch) — a name-keyed token target, the Incubate family's own
        # two-state token (`card_registry` "Incubator").
        "incubator_token_you_control",
        # Batch 4 ("create a token that's a copy of target token/artifact you control" — Esika's Chariot,
        # Donatello, Adagia): the controller-scoped pools the parser's "you control" slot composes
        # (`subgrammars.YOU_TARGET_KINDS`) plus the bare token pool.
        "token", "token_you_control", "artifact_you_control", "enchantment_you_control",
        # "target noncreature artifact you control" (Depthshaker Titan) /
        # "target nontoken artifact you control" (The Mycosynth Gardens).
        "noncreature_artifact_you_control", "nontoken_artifact_you_control",
        "artifact_or_enchantment_you_control",
        # "target nonland permanent" (Retraction Helix-shaped) — any
        # controller's, unlike the `_you_control`/`_you_dont_control`
        # suffixed forms (which have their own `legal_targets` branch); the
        # bare unscoped form's own `legal_targets` branch already existed
        # but was never whitelisted.
        "nonland_permanent",
        # "Exile target monocolored permanent." (Vanishing Verse, PAR-60) —
        # RULE 105.3: exactly one colour.
        "monocolored_permanent",
        # "destroy target noncreature, nonland permanent with mana value 2
        # or less" (Witherbloom Command mode 2) — `nonland_permanent`
        # further excluding creatures (an artifact creature is still a
        # creature and stays out).
        "noncreature_nonland_permanent",
        # "destroy target noncreature permanent" (Bramblecrush, PAR-128) — any
        # permanent that is not a creature; unlike the nonland sibling above,
        # lands are legal (RULE 205.4a — a land is a noncreature permanent).
        "noncreature_permanent",
        # "target nonland permanent an opponent controls" / "… you don't
        # control" (Lyev Skyknight/New Prahv Guildmage's detain, PAR-29) and
        # its "you control" mirror — the `legal_targets` branch has always
        # handled both (see the ``nonland_permanent_you_control`` case), just
        # never whitelisted here until a real card's TARGET row needed it.
        "nonland_permanent_you_control", "nonland_permanent_you_dont_control",
        # PAR-98: "another target historic permanent you control" (Guardians
        # of Koilos) — artifact, legendary or Saga (RULE 700.6), your own.
        "historic_permanent_you_control",
        # "target spell or nonland permanent an opponent controls" (Sink
        # into Stupor) — the ``"spell"``/``nonland_permanent_you_dont_
        # control`` union.
        "spell_or_nonland_permanent_you_dont_control",
        # "target spell, nonland permanent, or card in a graveyard" (Endless Detour) — the unscoped three-way union.
        "spell_nonland_permanent_or_graveyard_card",
        # "other target creatures from the battlefield and/or creature cards from graveyards" (Angel of Serenity,
        # Aurelia's Vindicator, Savior of Ollenbock): one pool of battlefield creatures plus creature cards in any graveyard.
        "creature_or_any_graveyard_creature",
        # "target permanent or suspended card" / "target permanent with a time counter on it or suspended card" (Shivan
        # Sand-Mage, Timebender, Timecrafting): a battlefield permanent or an exiled card with suspend and a time counter.
        "permanent_or_suspended_card", "permanent_with_time_counter_or_suspended_card",
        # "target commander that entered this turn" (Forge of Heroes) — a commander on the battlefield that arrived this turn.
        "commander_entered_this_turn",
        # "target artifact, enchantment, or tapped creature an opponent controls" (Summon: Yojimbo)
        "artifact_enchantment_or_tapped_creature_you_dont_control",
        # "target spell or creature" (Unsubstantiate, MEC-43).
        "spell_or_creature",
        # PAR-161: "target spell or nonland permanent" (Sudden Setback) / "target creature or spacecraft" (Guidance Failure).
        "spell_or_nonland_permanent", "spell_or_permanent", "creature_or_spacecraft",
        # "target spell you don't control" (Hullbreaker Horror) — the
        # controller-scoped mirror of the plain ``"spell"`` kind.
        "spell_you_control", "spell_you_dont_control",
        # RULE 702.140a's "target **non-Human** creature you own" — mutate's
        # own target line. Note *own*, not control (RULE 108.3): a creature
        # you own but an opponent controls is still a legal mutate host, and
        # the Human exclusion is the reason Humans dodge the mechanic.
        "non_human_creature_you_own",
        # "target artifact or enchantment" (Archdruid's Charm) — the union of
        # the two single-type kinds, a common printed phrasing.
        "artifact_or_enchantment",
        "artifact_or_enchantment_defending_player_controls",
        # "target artifact or creature" (Touch the Spirit Realm, MEC-42).
        "artifact_or_creature",
        # "target artifact or creature **you control**" (Oko, Thief of
        # Crowns' -5, MEC-43 round 4E) — the controller-scoped sibling of
        # the bare union above, same shape `creature_or_planeswalker_you_
        # control` already is for its own pair of types.
        "artifact_or_creature_you_control",
        # "target artifact, creature, or enchantment" (March of
        # Otherworldly Light, MEC-43) — the three-kind union, no
        # planeswalker (unlike `artifact_creature_enchantment_or_
        # planeswalker`, a different printed template).
        "artifact_creature_or_enchantment",
        # "target artifact, enchantment, or nonbasic land" (Boseiju, Who
        # Endures's Channel ability) — `artifact_or_enchantment` widened
        # with `nonbasic_land`, the same three-kind-union idiom
        # `artifact_creature_planeswalker_or_opponent` already uses.
        "artifact_enchantment_or_nonbasic_land",
        # "target opponent or planeswalker" (MEC-11's Enrage cluster —
        # Frilled Deathspitter/Sun-Crowned Hunters-shaped, but a common
        # printed phrasing well beyond just those two) — a player who isn't
        # this ability's own controller, unioned with any planeswalker.
        "opponent_or_planeswalker",
        # "target player or planeswalker" (ENG-52, RULE 115.1) — `opponent_or_planeswalker` with the
        # controller's own seat a legal player too, as printed (Hungry Flames, Punish the Enemy).
        "player_or_planeswalker",
        # "target creature, planeswalker, or player" (PAR-216, Captain's Maneuver): "any target" without battles
        # (RULE 115.4), as printed before battles existed.
        "creature_planeswalker_or_player",
        # "target Aura or Equipment attached to a creature you control"
        # (Halvar, God of Battle) — `attached_equipment_you_control` widened
        # to Auras, and narrowed to hosts you control.
        "attached_aura_or_equipment_you_control",
        # An Equipment you control that's *currently attached* to something
        # (Akiri, Fearless Voyager's "unattach an Equipment from a creature
        # you control") — narrower than a bare "Equipment you control", since
        # an unattached one has nothing to unattach *from*.
        "attached_equipment_you_control",
        # An Equipment you control, attached or not (Nahiri, Heir of the
        # Ancients' +1: "you may attach an Equipment you control to it") —
        # broader than `attached_equipment_you_control` above.
        "equipment_you_control",
        # PAR-135: "target Equipment" (any player's) and "target Equipment an opponent controls"
        # (Ogre Geargrabber) — the unscoped and not-you siblings of `equipment_you_control`.
        "equipment", "equipment_you_dont_control",
        # "Target nonbasic land" (Encroaching Wastes) — any player's, unlike
        # the controller-restricted kinds above. ``nonbasic_land_you_dont_
        # control`` is the "an opponent controls" narrowing (Field of Ruin).
        "nonbasic_land", "basic_land", "nonbasic_land_you_dont_control",
        "mountain", "forest",
        # "Target legendary permanent" (Minamo, School at Water's Edge,
        # RULE 205.4a) — any player's, supertype-filtered.
        "legendary_permanent",
        # "another target legendary permanent you control" (Thancred Waters) — the controller-scoped, source-excluding sibling.
        "another_legendary_permanent_you_control",
        # "Target Forest" (Arbor Elf) — any player's, subtype-filtered to
        # one specific basic land type. Only Forest exists so far (the one
        # real card in this codebase needing it); add its WUBRG siblings
        # here the same way once a card needs "target Island"/etc.
        "forest",
        # "target artifact, creature, planeswalker, or opponent" (PAR-2,
        # Price of Betrayal's "Remove up to five counters from target
        # artifact, creature, planeswalker, or opponent.") — RULE 122.5 lets
        # "remove counters" name a player (their poison/energy/experience)
        # right alongside the three permanent types; wider than `any` (which
        # deliberately excludes non-creature artifacts, RULE 115.9c) and
        # wider than `opponent_or_planeswalker` (which excludes artifacts).
        "artifact_creature_planeswalker_or_opponent",
        # "target artifact, creature, enchantment, or planeswalker" (Otawara,
        # Soaring City's Channel ability) — the same four-permanent-type
        # union idiom, no player half, enchantment instead of opponent.
        "artifact_creature_enchantment_or_planeswalker",
        # "target creature or planeswalker that player controls" (Chandra's
        # Incinerator, MEC-45 — "that player" is whichever opponent the
        # firing DAMAGE trigger event named as its recipient, not a fixed
        # "opponent" role) — the trigger-event-scoped sibling of
        # `creature_or_planeswalker_you_control`; only resolvable when
        # `legal_targets` is given the firing ``trigger_event``.
        "creature_or_planeswalker_that_player_controls",
        # PAR-32: the creature-only sibling (Popular Entertainer's granted
        # "goad target creature that player controls" — the damaged player
        # off `CREATURES_DEALT_COMBAT_DAMAGE_TO_PLAYER`).
        "creature_that_player_controls",
        # PAR-130: the same "that player" scope over every other base pool
        # the parser's target grammar names (`THAT_PLAYER_KINDS`, below).
        *(f"{base}_that_player_controls" for base in (
            "permanent", "nonland_permanent", "land", "nonbasic_land", "artifact",
            "enchantment", "artifact_or_enchantment", "artifact_or_creature", "equipment",
        )),
        # "target creature or planeswalker" (Imodane deck batch —
        # Stonesplitter Bolt/Lithomantic Barrage/Torch Breath/Torch the
        # Tower, a hugely common modern removal-spell template) — the
        # two-kind union idiom `artifact_or_enchantment` already uses.
        "creature_or_planeswalker",
        # "target creature or planeswalker you don't control" / "… an opponent
        # controls" (Bite Down, Dreadbore's scoped siblings — PAR-127) — the
        # opponent-scoped sibling of the bare union just above.
        "creature_or_planeswalker_you_dont_control",
        "planeswalker_you_dont_control",
        # "a creature or planeswalker you control" (Spark Double's own
        # enter-as-copy candidate pool) — the controller-scoped sibling of
        # the bare union kind just above.
        "creature_or_planeswalker_you_control",
        # "another target battle or opponent" (Invasion of Regatha) — the
        # `opponent_or_planeswalker`-shaped union, just with a battle
        # (RULE 310) instead of a planeswalker.
        "battle_or_opponent",
        # "target creature, planeswalker, or battle" (Volcanic Spite) —
        # the same three-permanent-type union idiom, no player half.
        "creature_planeswalker_or_battle",
        # "enchant Forest you control" (Harold and Bob, First Numens) —
        # `forest` narrowed to the controller's own, the same split
        # `land_you_control` is to a bare "land".
        "forest_you_control",
        # "target Room" / "target Room you control" (RULE 709.5, MEC-111: Anthropede, Marina Vendrell, Keys to the House).
        "room", "room_you_control",
        # "target creature it's blocking" (Tinder Wall, MEC-40) — narrowed
        # to whichever attacker(s) this ability's own source currently has
        # assigned via `GameObject.blocking`/`additional_blocking`.
        "creature_source_is_blocking",
    }
) | _GRAVEYARD_TARGET_KINDS | {"exiled_creature_card"}

#: German noun phrase per `_GRAVEYARD_TYPE_FILTERS` suffix, for `_graveyard_label`.
_GRAVEYARD_TYPE_LABELS: dict[str, str] = {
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
    **_GRAVEYARD_UNION_LABELS,
}
#: German "whose graveyard" phrase per `_GRAVEYARD_SCOPE_PREFIXES` scope.
_GRAVEYARD_SCOPE_LABELS: dict[str, str] = {
    "own": "in deinem Friedhof",
    "any": "in einem Friedhof",
    "opponent": "im Friedhof eines Gegners",
    "defending": "im Friedhof des verteidigenden Spielers",
    "that_player": "im Friedhof dieses Spielers",
}


def _graveyard_label(kind: str) -> Optional[str]:
    """A `TargetSpec.label()` for a `_GRAVEYARD_TARGET_KINDS` member, or
    ``None`` for any other kind."""
    for prefix, scope in _GRAVEYARD_SCOPE_PREFIXES.items():
        if kind.startswith(prefix + "_"):
            suffix = kind[len(prefix) + 1:]
            type_label = _GRAVEYARD_TYPE_LABELS.get(suffix)
            if type_label is None:
                return None
            return f"{type_label} {_GRAVEYARD_SCOPE_LABELS[scope]}"
    return None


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
    #: characteristics, since it's a fact about the stack, not the card.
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
            "non_human_creature_you_own": "Nicht-Mensch-Kreatur, die du besitzt",
            "creature_you_dont_control": "Kreatur, die du nicht kontrollierst",
            "artifact_you_dont_control": "Artefakt, das du nicht kontrollierst",
            "token": "Spielstein",
            "token_you_control": "Spielstein unter deiner Kontrolle",
            "artifact_you_control": "Artefakt unter deiner Kontrolle",
            "noncreature_artifact_you_control": "Nichtkreatur-Artefakt unter deiner Kontrolle",
            "nontoken_artifact_you_control": "Artefakt (kein Spielstein) unter deiner Kontrolle",
            "enchantment_you_control": "Verzauberung unter deiner Kontrolle",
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
            "equipment": "Ausrüstung",
            "equipment_you_dont_control": "Ausrüstung, die du nicht kontrollierst",
            "nonbasic_land": "nichtgrundlegendes Land",
            "nonbasic_land_you_dont_control": "nichtgrundlegendes Land, das du nicht kontrollierst",
            "legendary_permanent": "legendäre bleibende Karte",
            "another_legendary_permanent_you_control": "andere legendäre bleibende Karte unter deiner Kontrolle",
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
    for effect in getattr(obj, "spell_effects", []) or []:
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
SPELL_FILTER_EXTRA_KEYS: tuple[str, ...] = ("color_any", "non_color", "without_card_types", "without_subtype")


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


# --- ENG-34 S0b: the battlefield target frame ------------------------------
#
# `14_` §4 names `TargetSpec.kind` as the place axis 2 (operands) is spelled
# out instead of declared: 59 explicit opaque strings dispatched by as many
# hand-written `kind == …` branches, with union types written as single
# strings (`artifact_creature_planeswalker_or_opponent`) rather than
# composed. Reading those branches shows they are one shape:
#
#     [descriptor(o) for o in state.permanents()
#      if <type predicate> and <controller scope>
#      and <source exclusion> and _targetable_by(o, source, controller_id, state)
#      and <optional colour / mana-value / creature filters>]
#     (+ optionally the opponent players, on one side or the other)
#
# So the frame below is that shape's parameters, and `_legal_from_frame` is
# the single branch. The **graveyard family already worked this way** — 36
# kinds composed as scope × type-filter through one branch
# (`_GRAVEYARD_SCOPE_PREFIXES` × `_GRAVEYARD_TYPE_FILTERS`), which `14_` §4
# calls out as "the one place the codebase already demonstrates the
# alternative". This extends that demonstration to the battlefield.
#
# The kind *strings* are deliberately unchanged: they are `AbilitySpec` IR
# and part of the security whitelist, so renaming them would be a schema
# break for no gain. What changes is that they now decompose — a parser
# handler or a `PAR-63` slot grammar can ask "what types, whose, excluding
# what" instead of matching a name.
#
# Kinds NOT here read from somewhere other than the battlefield (the stack,
# a player list, a per-turn damage record, `source.blocking`) or carry
# attachment-legality logic of their own, and keep their branches: `any`,
# `creature`, `creature_including_self`, `permanent`, `player`, `opponent`,
# `player_dealt_combat_damage_by_source`, `spell`, `ability`, the
# `spell_or_*` unions, `creature_source_is_blocking`, and the graveyard
# family.

#: Controller/ownership scopes a frame can restrict to (RULE 108.3/109.5).
#: ``not_you`` and ``not_you_strict`` differ on an ownerless permanent:
#: the strict form (`permanent_you_dont_control`) excludes a `None`
#: controller, the plain one does not. That difference is real in the
#: branches this replaces, so it is preserved rather than smoothed over.
SCOPE_ANY = "any"
SCOPE_YOU = "you"
SCOPE_NOT_YOU = "not_you"
SCOPE_NOT_YOU_STRICT = "not_you_strict"
SCOPE_NEITHER_OWN_NOR_CONTROL = "neither_own_nor_control"
SCOPE_OWNER_YOU = "owner_you"
#: Whoever the firing trigger event named — the RULE 508.1a defender
#: (`defending_player_id`) or a damage event's player recipient
#: (`target_id` + `is_player`). Both fail closed to an empty list with no
#: event in hand rather than guessing a fixed role.
SCOPE_DEFENDING = "defending"
SCOPE_THAT_PLAYER = "that_player"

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


@dataclass(frozen=True)
class TargetFrame:
    """The decomposition of one `TargetSpec.kind` into structured operands.

    This is axis 2 of `14_` §2 for battlefield targets: an operand shape,
    not a name. ``types`` is a key into `_FRAME_TYPE_PREDICATES` (itself
    composed from single-type predicates, so a union is spelled as a tuple
    rather than as a new word).

    The remaining fields exist because the branches being replaced are not
    uniform, and ENG-34 is a no-behaviour-change ticket: several kinds
    silently ignore `spec.color` / `spec.max_mana_value` / `spec.
    creature_filter`, one skips `_targetable_by` entirely, and only three
    emit ``controller_id`` in their descriptors. Those are recorded here
    per kind rather than normalized, so this refactor cannot change what
    any card does. **Normalizing them is a real follow-up** — a spec that
    sets `color` on a kind that ignores it is a latent bug — but it is a
    behaviour change and belongs in its own ticket.
    """

    types: str
    scope: str = SCOPE_ANY
    #: The frame itself is an "another"/"other" pool (RULE 109.5): the ability's own source is never offered. Only the
    #: ``other_*`` / ``another_*`` kinds set it. A plain frame offers its source (RULE 115.1: any object that fits the
    #: description is a legal choice, and RULE 603.3d needs the source to be offered when it is the only one); a
    #: requirement whose printed phrase says "another" says so on `TargetSpec.exclude_source` instead.
    exclude_source: bool = False
    #: Whether RULE 702.11b/702.16b targetability filtering applies.
    #: ``False`` only for `creature_or_planeswalker_you_control`, which is
    #: an enter-as-copy candidate pool (RULE 614.12 "any"), not a target.
    targetable: bool = True
    apply_color: bool = False
    apply_max_mana_value: bool = False
    apply_creature_filter: bool = False
    #: ``creature_filter`` narrows only the *creatures* of a mixed pool ("target artifact, enchantment, or creature
    #: **with flying**" — the quality belongs to the creature alternative, never to the artifact or the enchantment).
    creature_filter_creatures_only: bool = False
    #: Descriptors carry ``controller_id`` only where the branch being
    #: replaced did — it flows to the UI and back through
    #: `game_session._resolve_targets`, so the shape is not free to change.
    emit_controller: bool = False
    #: Union this frame's permanents with the opponent players (RULE 115.1's
    #: "target … or opponent"). ``players_first`` preserves each branch's
    #: printed order, which is the order the UI offers.
    with_opponents: bool = False
    #: ENG-52: as ``with_opponents`` but every living player, the controller included ("target player or
    #: planeswalker" — RULE 115.1 names no controller restriction).
    with_all_players: bool = False
    players_first: bool = False
    #: Attachment narrowing (RULE 701.3): ``"any"`` = attached to anything,
    #: ``"to_source"`` = attached to this ability's own source,
    #: ``"host_you_control"`` = attached to a creature this controller
    #: controls (both the attachment and its host must be theirs).
    attached: str = ""


#: Per-qualifier frame flag that makes `_legal_from_frame` honour it (a `TargetSpec` field -> `TargetFrame` attribute).
#: The mana-value trio shares one flag: a frame that cares about a target's mana value at all cares about all three.
FRAME_QUALIFIER_FLAGS: dict[str, str] = {
    "color": "apply_color", "colors": "apply_color",
    "max_mana_value": "apply_max_mana_value", "min_mana_value": "apply_max_mana_value",
    "exact_mana_value": "apply_max_mana_value", "creature_filter": "apply_creature_filter",
}


def unhonoured_qualifiers(spec: TargetSpec) -> tuple[str, ...]:
    """The qualifiers set on ``spec`` that its battlefield frame would silently ignore (BUG-87).

    Empty for a kind with no frame (those branches read their own fields) and for a spec whose every bound the frame
    applies. A non-empty result means an unbounded target is offered, so a parsed bound must never reach it."""
    frame = TARGET_FRAMES.get(spec.kind)
    if frame is None:
        return ()
    return tuple(
        field for field, flag in FRAME_QUALIFIER_FLAGS.items()
        if getattr(spec, field) not in (None, False) and not getattr(frame, flag)
    )


def _fp_nonbasic(o: "GameObject") -> bool:
    return bool(o.is_land) and not o.has_supertype("basic")


def _fp_subtype(o: "GameObject", word: str) -> bool:
    return word in o.card.type_line.lower()


#: Type predicates a frame's ``types`` names. Unions are composed from the
#: single-type rows rather than written as new words — the thing `14_` §4
#: says `artifact_creature_planeswalker_or_opponent` fails to do.
_FRAME_TYPE_PREDICATES: dict[str, Any] = {
    "permanent": lambda o: True,
    "creature": lambda o: o.is_creature,
    "attacking_or_blocking_creature": lambda o: (
        o.is_creature and (o.attacking or o.blocking is not None)
    ),
    "werewolf_creature": lambda o: o.is_creature and _fp_subtype(o, "werewolf"),
    "land": lambda o: o.is_land,
    "artifact": lambda o: bool(o.is_artifact),
    "enchantment": lambda o: bool(o.is_enchantment),
    "planeswalker": lambda o: o.is_planeswalker,
    "battle": lambda o: o.is_battle,
    "noncreature_artifact": lambda o: bool(o.is_artifact) and not o.is_creature,
    "nontoken_artifact": lambda o: bool(o.is_artifact) and not getattr(o, "is_token", False),
    "nonbasic_land": _fp_nonbasic,
    "basic_land": lambda o: bool(o.is_land) and o.has_supertype("basic"),
    "mountain": lambda o: bool(o.is_land) and o.has_subtype("mountain"),
    "forest": lambda o: bool(o.is_land) and o.has_subtype("forest"),
    "forest": lambda o: bool(o.is_land) and _fp_subtype(o, "forest"),
    "room": lambda o: _fp_subtype(o, "room"),
    "legendary_permanent": lambda o: bool(o.card.is_legendary),
    "historic_permanent": lambda o: (
        bool(o.is_artifact) or bool(o.card.is_legendary)
        or o.has_subtype("saga")
    ),
    # RULE 105.3: exactly one colour — a colourless permanent is not
    # monocolored.
    "monocolored_permanent": lambda o: len(o.colors or ()) == 1,
    "nonland_permanent": lambda o: (
        not o.is_land and (o.is_creature or o.is_planeswalker or o.is_battle
        or bool(o.is_artifact) or bool(o.is_enchantment))
    ),
    "noncreature_nonland_permanent": lambda o: (
        (o.is_planeswalker or o.is_battle or bool(o.is_artifact) or bool(o.is_enchantment))
        and not o.is_creature and not o.is_land
    ),
    "noncreature_permanent": lambda o: not o.is_creature,
    "creature_or_enchantment": lambda o: o.is_creature or bool(o.is_enchantment),
    # "target creature or land you control" (PAR-124, Vengeant Earth) — the
    # land sibling of `creature_or_enchantment` just above.
    "creature_or_land": lambda o: o.is_creature or o.is_land,
    # "target artifact, enchantment, or tapped creature an opponent controls" (Summon: Yojimbo).
    "artifact_enchantment_or_tapped_creature": lambda o: (
        bool(o.is_artifact) or bool(o.is_enchantment) or (o.is_creature and bool(o.tapped))
    ),
    "creature_or_vehicle": lambda o: o.is_creature or o.has_subtype("vehicle"),
    "creature_or_spacecraft": lambda o: o.is_creature or o.has_subtype("spacecraft"),
    "vehicle": lambda o: o.has_subtype("vehicle"),
    "human_or_artifact": lambda o: bool(o.is_artifact) or (o.is_creature and _fp_subtype(o, "human")),
    "artifact_creature_or_land": lambda o: o.is_creature or o.is_land or o.is_artifact,
    "creature_or_planeswalker": lambda o: o.is_creature or o.is_planeswalker,
    "creature_planeswalker_or_battle": lambda o: (
        o.is_creature or o.is_planeswalker or o.is_battle
    ),
    "artifact_or_creature": lambda o: bool(o.is_artifact) or o.is_creature,
    "artifact_or_enchantment": lambda o: (
        bool(o.is_artifact) or bool(o.is_enchantment)
    ),
    "artifact_creature_or_enchantment": lambda o: (
        bool(o.is_artifact) or o.is_creature or bool(o.is_enchantment)
    ),
    "artifact_creature_or_planeswalker": lambda o: (
        bool(o.is_artifact) or o.is_creature or o.is_planeswalker
    ),
    "artifact_creature_enchantment_or_planeswalker": lambda o: (
        bool(o.is_artifact) or o.is_creature
        or bool(o.is_enchantment) or o.is_planeswalker
    ),
    "artifact_enchantment_or_nonbasic_land": lambda o: (
        bool(o.is_artifact) or bool(o.is_enchantment) or _fp_nonbasic(o)
    ),
    "equipment": lambda o: _fp_subtype(o, "equipment"),
    "aura_or_equipment": lambda o: (
        _fp_subtype(o, "aura") or _fp_subtype(o, "equipment")
    ),
    # RULE 702.140a mutate's own target, keyed to ownership and excluding
    # Humans by subtype (RULE 205.3m).
    "non_human_creature": lambda o: o.is_creature and not _is_human(o),
    # "{T}: Transform target Incubator token you control." (Progenitor
    # Exarch) — the Incubate family's own two-state token (RULE 111.1).
    "incubator_token": lambda o: (
        bool(getattr(o, "is_token", False)) and (o.name or "") == "Incubator"
    ),
    # "target token [you control]" (RULE 111.1) — any token, whatever its type.
    "token": lambda o: bool(getattr(o, "is_token", False)),
}


#: `TargetSpec.kind` -> its decomposition. **This table is ENG-34's S0b
#: deliverable**: the shared operand vocabulary, in one place, machine-
#: readable by both the engine (`_legal_from_frame` below) and the parser
#: (PAR-63's slot grammars). `tests/test_target_frames.py` asserts every
#: kind here is a real `ALLOWED_TARGET_KINDS` entry and that the ones left
#: out are exactly the irreducible list documented above.
TARGET_FRAMES: dict[str, TargetFrame] = {
    # --- whole-permanent, by controller scope ---------------------------
    # PAR-233: the quality filter the parser already attaches ("target tapped permanent you control") is now enforced.
    "permanent_you_control": TargetFrame(
        "permanent", SCOPE_YOU, apply_color=True, apply_max_mana_value=True,
        apply_creature_filter=True, emit_controller=True),
    # Summon: Yojimbo's chapter I; the tapped-creature half is the predicate's.
    "artifact_enchantment_or_tapped_creature_you_dont_control": TargetFrame(
        "artifact_enchantment_or_tapped_creature", SCOPE_NOT_YOU_STRICT),
    # "target commander that entered this turn" (Forge of Heroes) — any permanent; the effect narrows it with a
    # ``creature_filter`` of ``{"is_commander": True, "entered_this_turn": True}`` (`combat.matches_object_filter`).
    "commander_entered_this_turn": TargetFrame("permanent", exclude_source=False, apply_creature_filter=True),
    "permanent_you_dont_control": TargetFrame(
        "permanent", SCOPE_NOT_YOU_STRICT, apply_color=True,
        apply_max_mana_value=True, apply_creature_filter=True, emit_controller=True),
    "permanent_you_neither_own_nor_control": TargetFrame(
        "permanent", SCOPE_NEITHER_OWN_NOR_CONTROL, apply_color=True,
        emit_controller=True),
    "legendary_permanent": TargetFrame("legendary_permanent", apply_color=True),
    "another_legendary_permanent_you_control": TargetFrame("legendary_permanent", SCOPE_YOU, exclude_source=True),
    "historic_permanent_you_control": TargetFrame("historic_permanent", SCOPE_YOU, apply_color=True),
    "monocolored_permanent": TargetFrame("monocolored_permanent"),
    "incubator_token_you_control": TargetFrame("incubator_token", SCOPE_YOU),
    "token": TargetFrame("token"),
    "token_you_control": TargetFrame("token", SCOPE_YOU, exclude_source=False),
    "artifact_you_control": TargetFrame("artifact", SCOPE_YOU, exclude_source=False, apply_creature_filter=True),
    "noncreature_artifact_you_control": TargetFrame("noncreature_artifact", SCOPE_YOU, exclude_source=False),
    "nontoken_artifact_you_control": TargetFrame("nontoken_artifact", SCOPE_YOU, apply_max_mana_value=True),
    "enchantment_you_control": TargetFrame("enchantment", SCOPE_YOU, exclude_source=False),
    "artifact_or_enchantment_you_control": TargetFrame(
        "artifact_or_enchantment", SCOPE_YOU, exclude_source=False),

    # --- nonland permanents ---------------------------------------------
    "nonland_permanent": TargetFrame(
        "nonland_permanent", apply_color=True, apply_max_mana_value=True, apply_creature_filter=True),
    "nonland_permanent_you_control": TargetFrame(
        "nonland_permanent", SCOPE_YOU, apply_color=True,
        apply_max_mana_value=True, apply_creature_filter=True),
    "nonland_permanent_you_dont_control": TargetFrame(
        "nonland_permanent", SCOPE_NOT_YOU, apply_color=True,
        apply_max_mana_value=True, apply_creature_filter=True),
    "noncreature_nonland_permanent": TargetFrame(
        "noncreature_nonland_permanent", apply_color=True,
        apply_max_mana_value=True),
    "noncreature_permanent": TargetFrame(
        "noncreature_permanent", apply_color=True, apply_max_mana_value=True),

    # --- single permanent types ---------------------------------------
    # PAR-285 (RULE 115.1 / 205): the parsed quality of "X target noncreature artifacts" / "target snow land" rides
    # `creature_filter` (`combat.matches_object_filter` reads any object, not only creatures), so these pools apply it
    # as the creature-shaped pools do; before, "noncreature artifact" offered artifact creatures and "snow land" any land.
    "artifact": TargetFrame("artifact", apply_color=True, apply_max_mana_value=True, apply_creature_filter=True),
    "enchantment": TargetFrame("enchantment", apply_color=True, apply_max_mana_value=True, apply_creature_filter=True),
    "land": TargetFrame(
        "land", exclude_source=False, apply_color=True, apply_max_mana_value=True, apply_creature_filter=True),
    "other_land": TargetFrame(
        "land", apply_color=True, apply_max_mana_value=True, apply_creature_filter=True, exclude_source=True),
    "planeswalker": TargetFrame(
        "planeswalker", apply_color=True, apply_max_mana_value=True, apply_creature_filter=True),
    "battle": TargetFrame(
        "battle", apply_color=True, apply_max_mana_value=True, apply_creature_filter=True),
    "noncreature_artifact": TargetFrame(
        "noncreature_artifact", apply_color=True, apply_max_mana_value=True, apply_creature_filter=True),
    "nonbasic_land": TargetFrame("nonbasic_land"),
    "basic_land": TargetFrame("basic_land"),
    "mountain": TargetFrame("mountain"),
    "forest": TargetFrame("forest"),
    "forest": TargetFrame("forest"),
    "forest_you_control": TargetFrame("forest", SCOPE_YOU),
    "room": TargetFrame("room", exclude_source=False),
    "room_you_control": TargetFrame("room", SCOPE_YOU, exclude_source=False),

    # --- controller-scoped single types ---------------------------------
    # RULE 115: "target creature you control" includes the source itself,
    # which is why `other_creature_you_control` (RULE 109.5's "another")
    # is its own kind rather than a flag.
    "creature_you_control": TargetFrame(
        "creature", SCOPE_YOU, exclude_source=False,
        apply_color=True, apply_creature_filter=True),
    "other_creature_you_control": TargetFrame(
        "creature", SCOPE_YOU, apply_color=True, apply_creature_filter=True, exclude_source=True),
    "other_creature": TargetFrame("creature", apply_color=True, apply_creature_filter=True, exclude_source=True),
    "land_you_control": TargetFrame(
        "land", SCOPE_YOU, exclude_source=False,
        apply_color=True, apply_creature_filter=True),
    "other_land_you_control": TargetFrame(
        "land", SCOPE_YOU, apply_color=True, apply_creature_filter=True, exclude_source=True),
    "creature_you_dont_control": TargetFrame(
        "creature", SCOPE_NOT_YOU, exclude_source=False,
        apply_creature_filter=True, apply_max_mana_value=True, apply_color=True),
    "haunted_creature": TargetFrame("creature"),
    "werewolf_creature": TargetFrame("werewolf_creature", apply_creature_filter=True),
    "attacking_or_blocking_creature": TargetFrame("attacking_or_blocking_creature"),
    "artifact_you_dont_control": TargetFrame(
        "artifact", SCOPE_NOT_YOU, exclude_source=False, apply_creature_filter=True),
    "enchantment_you_dont_control": TargetFrame(
        "enchantment", SCOPE_NOT_YOU, exclude_source=False,
        apply_color=True, apply_max_mana_value=True),
    "artifact_or_enchantment_you_dont_control": TargetFrame(
        "artifact_or_enchantment", SCOPE_NOT_YOU, exclude_source=False, apply_max_mana_value=True),
    "artifact_or_creature_you_dont_control": TargetFrame(
        "artifact_or_creature", SCOPE_NOT_YOU, exclude_source=False, apply_max_mana_value=True),
    "human_or_artifact_you_dont_control": TargetFrame(
        "human_or_artifact", SCOPE_NOT_YOU, exclude_source=False),
    "artifact_creature_or_enchantment_you_dont_control": TargetFrame(
        "artifact_creature_or_enchantment", SCOPE_NOT_YOU, exclude_source=False,
        apply_max_mana_value=True, apply_creature_filter=True, creature_filter_creatures_only=True),
    "land_you_dont_control": TargetFrame(
        "land", SCOPE_NOT_YOU, exclude_source=False),
    "nonbasic_land_you_dont_control": TargetFrame(
        "nonbasic_land", SCOPE_NOT_YOU, exclude_source=False),
    "non_human_creature_you_own": TargetFrame(
        "non_human_creature", SCOPE_OWNER_YOU, exclude_source=False),
    "permanent_you_own": TargetFrame("permanent", SCOPE_OWNER_YOU, exclude_source=False),

    # --- type unions -----------------------------------------------------
    "creature_or_enchantment_you_control": TargetFrame(
        "creature_or_enchantment", SCOPE_YOU, exclude_source=False),
    "creature_or_land_you_control": TargetFrame(
        "creature_or_land", SCOPE_YOU, exclude_source=False),
    "creature_or_vehicle_you_control": TargetFrame(
        "creature_or_vehicle", SCOPE_YOU, exclude_source=False),
    "vehicle": TargetFrame("vehicle", exclude_source=False),
    "creature_or_spacecraft": TargetFrame("creature_or_spacecraft"),
    "other_vehicle_you_control": TargetFrame("vehicle", SCOPE_YOU, exclude_source=True),
    "another_creature_or_land_you_control": TargetFrame("creature_or_land", SCOPE_YOU, exclude_source=True),
    "another_creature_or_planeswalker_you_control": TargetFrame("creature_or_planeswalker", SCOPE_YOU, exclude_source=True),
    "planeswalker_you_control": TargetFrame("planeswalker", SCOPE_YOU, exclude_source=False),
    "planeswalker_you_dont_control": TargetFrame("planeswalker", SCOPE_NOT_YOU_STRICT, exclude_source=False),
    "targetable_creature_or_planeswalker_you_control": TargetFrame(
        "creature_or_planeswalker", SCOPE_YOU, exclude_source=False),
    "artifact_creature_or_land_you_control": TargetFrame(
        "artifact_creature_or_land", SCOPE_YOU, exclude_source=False),
    "artifact_or_enchantment": TargetFrame("artifact_or_enchantment", apply_max_mana_value=True),
    "artifact_or_creature": TargetFrame("artifact_or_creature", apply_max_mana_value=True, apply_creature_filter=True),
    "artifact_or_creature_you_control": TargetFrame(
        "artifact_or_creature", SCOPE_YOU),
    "artifact_creature_or_enchantment": TargetFrame(
        "artifact_creature_or_enchantment", apply_max_mana_value=True,
        apply_creature_filter=True, creature_filter_creatures_only=True),
    "artifact_creature_enchantment_or_planeswalker": TargetFrame(
        "artifact_creature_enchantment_or_planeswalker"),
    "artifact_enchantment_or_nonbasic_land": TargetFrame(
        "artifact_enchantment_or_nonbasic_land"),
    # PAR-127: the mana-value bound applies ("destroy target creature or
    # planeswalker with mana value 3 or less" — Bloodchief's Thirst-shaped),
    # as it does on the plain `creature` branch these kinds replaced.
    "creature_or_planeswalker": TargetFrame(
        "creature_or_planeswalker", apply_max_mana_value=True),
    "creature_or_planeswalker_you_dont_control": TargetFrame(
        "creature_or_planeswalker", SCOPE_NOT_YOU, exclude_source=False,
        apply_max_mana_value=True),
    "creature_planeswalker_or_battle": TargetFrame("creature_planeswalker_or_battle"),
    # RULE 614.12 enter-as-copy candidate pool, not a RULE 115 target —
    # which is why targetability filtering is off.
    "creature_or_planeswalker_you_control": TargetFrame(
        "creature_or_planeswalker", SCOPE_YOU, targetable=False),

    # --- trigger-event-scoped -------------------------------------------
    "artifact_or_enchantment_defending_player_controls": TargetFrame(
        "artifact_or_enchantment", SCOPE_DEFENDING),
    "creature_defending_player_controls": TargetFrame("creature", SCOPE_DEFENDING),
    # PAR-130: "target `<X>` that player controls" over every base pool the
    # parser composes the slot onto; the per-kind filter flags mirror the
    # unscoped kind's, so "that player" narrows the pool and nothing else.
    "creature_that_player_controls": TargetFrame(
        "creature", SCOPE_THAT_PLAYER, exclude_source=False, apply_color=True,
        apply_max_mana_value=True, apply_creature_filter=True),
    "creature_or_planeswalker_that_player_controls": TargetFrame(
        "creature_or_planeswalker", SCOPE_THAT_PLAYER, exclude_source=False,
        apply_max_mana_value=True),
    # PAR-286: "target tapped nonland permanent that player controls" (The Spear of Bashenga) -- the quality filter
    # applies like it does for the creature and "you don't control" pools.
    "permanent_that_player_controls": TargetFrame(
        "permanent", SCOPE_THAT_PLAYER, exclude_source=False, apply_color=True,
        apply_max_mana_value=True, apply_creature_filter=True),
    "nonland_permanent_that_player_controls": TargetFrame(
        "nonland_permanent", SCOPE_THAT_PLAYER, exclude_source=False,
        apply_color=True, apply_max_mana_value=True, apply_creature_filter=True),
    "land_that_player_controls": TargetFrame(
        "land", SCOPE_THAT_PLAYER, exclude_source=False, apply_color=True,
        apply_max_mana_value=True),
    "nonbasic_land_that_player_controls": TargetFrame(
        "nonbasic_land", SCOPE_THAT_PLAYER, exclude_source=False),
    "artifact_that_player_controls": TargetFrame(
        "artifact", SCOPE_THAT_PLAYER, exclude_source=False, apply_color=True,
        apply_max_mana_value=True),
    "enchantment_that_player_controls": TargetFrame(
        "enchantment", SCOPE_THAT_PLAYER, exclude_source=False, apply_color=True,
        apply_max_mana_value=True),
    "artifact_or_enchantment_that_player_controls": TargetFrame(
        "artifact_or_enchantment", SCOPE_THAT_PLAYER, exclude_source=False),
    "artifact_or_creature_that_player_controls": TargetFrame(
        "artifact_or_creature", SCOPE_THAT_PLAYER, exclude_source=False),
    "equipment_that_player_controls": TargetFrame(
        "equipment", SCOPE_THAT_PLAYER, exclude_source=False),

    # --- attachments (RULE 701.3) ---------------------------------------
    "equipment": TargetFrame("equipment", exclude_source=False),
    "equipment_you_control": TargetFrame(
        "equipment", SCOPE_YOU, exclude_source=False),
    "equipment_you_dont_control": TargetFrame(
        "equipment", SCOPE_NOT_YOU, exclude_source=False),
    "attached_equipment_you_control": TargetFrame(
        "equipment", SCOPE_YOU, exclude_source=False, attached="any"),
    "equipment_attached_to_source": TargetFrame(
        "equipment", exclude_source=False, attached="to_source"),
    "attached_aura_or_equipment_you_control": TargetFrame(
        "aura_or_equipment", SCOPE_YOU, exclude_source=False,
        attached="host_you_control"),

    # --- permanents unioned with the opponent players --------------------
    "opponent_or_planeswalker": TargetFrame(
        "planeswalker", with_opponents=True, players_first=True),
    "player_or_planeswalker": TargetFrame(
        "planeswalker", with_all_players=True, players_first=True),
    "permanent_or_player": TargetFrame("permanent", with_all_players=True),
    "creature_planeswalker_or_player": TargetFrame("creature_or_planeswalker", with_all_players=True),
    "battle_or_opponent": TargetFrame("battle", with_opponents=True),
    "artifact_creature_planeswalker_or_opponent": TargetFrame(
        "artifact_creature_or_planeswalker", with_opponents=True),
}


def _frame_scope_ok(
    obj: "GameObject", frame: TargetFrame, controller_id: str,
    scoped_player_id: Optional[str],
) -> bool:
    """Whether ``obj`` satisfies ``frame``'s controller/ownership scope."""
    scope = frame.scope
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
    # firing event named nobody, which `_legal_from_frame` fails closed on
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
    if event_type in ("SPELL_CAST", "LAND_PLAYED", "LIFE_LOST"):
        # RULE 603.2c / 305.1 / 119.3: the player who cast, played the land, or lost the life.
        return event.get("player_id")
    if event_type == "STEP_BEGIN":
        active = getattr(state, "active_player", None)
        return getattr(active, "id", None)
    return None


def _legal_from_frame(
    state: "GameState",
    controller_id: str,
    spec: "TargetSpec",
    frame: TargetFrame,
    source: Optional["GameObject"],
    trigger_event: Optional[dict[str, Any]],
) -> list[dict[str, Any]]:
    """One branch for every kind in `TARGET_FRAMES` (ENG-34 S0b).

    Replaces ~40 hand-written `kind == …` bodies that differed only in the
    operands now carried by ``frame``.
    """
    scoped_player_id: Optional[str] = None
    deferred_that_player_scope = False
    if frame.scope in (SCOPE_DEFENDING, SCOPE_THAT_PLAYER):
        event = trigger_event or {}
        if frame.scope == SCOPE_DEFENDING:
            scoped_player_id = event.get("defending_player_id")
        else:
            # A `per_player` round names its player outright (PAR-130).
            scoped_player_id = spec.scoped_player_id or trigger_player_antecedent(state, event)
        if scoped_player_id is None:
            if frame.scope == SCOPE_THAT_PLAYER and spec.prior_target_antecedent:
                # A spell/activation may establish "that player" with an
                # earlier player target. Offer the union here; the finalized
                # target groups are cross-validated by
                # ``validate_that_player_groups`` below. Parser gating means
                # a context-free standalone phrase never reaches the engine.
                deferred_that_player_scope = True
            else:
                return []

    type_ok = _FRAME_TYPE_PREDICATES[frame.types]
    hosts: set[int] = set()
    if frame.attached == "host_you_control":
        hosts = {
            o.instance_id for o in state.permanents()
            if o.is_creature and o.controller_id == controller_id
        }
    source_id = getattr(source, "instance_id", None)

    objects: list[dict[str, Any]] = []
    for obj in state.permanents():
        if not type_ok(obj):
            continue
        if spec.kind == "haunted_creature":
            from .effects.haunted import is_haunted
            if not is_haunted(state, obj):
                continue
        if deferred_that_player_scope:
            if obj.controller_id is None:
                continue
        elif not _frame_scope_ok(obj, frame, controller_id, scoped_player_id):
            continue
        if (frame.exclude_source or spec.exclude_source) and obj is source:
            continue  # RULE 109.5: an "another"/"other" pool (named kind or marked requirement)
        if frame.attached == "any" and obj.attached_to is None:
            continue
        if frame.attached == "to_source" and (
            source_id is None or obj.attached_to != source_id
        ):
            continue
        if frame.attached == "host_you_control" and obj.attached_to not in hosts:
            continue
        if frame.targetable and not _targetable_by(obj, source, controller_id, state):
            continue
        if frame.apply_color and not _color_ok(spec, obj.colors):
            continue
        if frame.apply_max_mana_value and isinstance(spec.max_mana_value, dict) \
                and "candidate_controller_count" in spec.max_mana_value \
                and obj.mana_value > _candidate_mana_value_bound(state, spec.max_mana_value, obj):
            continue
        if frame.apply_max_mana_value and isinstance(spec.max_mana_value, (int, float)) and (
            obj.mana_value > spec.max_mana_value
        ):
            continue
        if frame.apply_max_mana_value and spec.min_mana_value is not None and (
            obj.mana_value < spec.min_mana_value
        ):
            continue
        if frame.apply_max_mana_value and spec.exact_mana_value is not None and (
            obj.mana_value != spec.exact_mana_value
        ):
            continue
        if frame.apply_creature_filter and spec.creature_filter and not (
            frame.creature_filter_creatures_only and not obj.is_creature
        ) and not _creature_matches_filter(obj, spec.creature_filter, reference=source, state=state, controller_id=controller_id):
            continue
        descriptor = {"instance_id": obj.instance_id, "name": obj.name}
        if frame.emit_controller:
            descriptor["controller_id"] = obj.controller_id
        objects.append(descriptor)

    if not (frame.with_opponents or frame.with_all_players):
        return objects
    players = [
        {"player_id": p.id, "name": p.name}
        for p in state.living_players()
        if frame.with_all_players or p.id != controller_id
    ]
    return players + objects if frame.players_first else objects + players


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


def graveyard_card_matches(kind: str, obj: GameObject) -> bool:
    """Whether ``obj`` is a card of the type a `_GRAVEYARD_TARGET_KINDS` ``kind`` names — the
    type half of `legal_targets`' graveyard branch, for an untargeted mass/pick (PAR-143)."""
    prefix = next((p for p in _GRAVEYARD_SCOPE_PREFIXES if kind.startswith(p + "_")), None)
    if prefix is None:
        return False
    type_filter = _GRAVEYARD_TYPE_FILTERS.get(kind[len(prefix) + 1:])
    return bool(type_filter and type_filter(obj))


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
    frame = TARGET_FRAMES.get(spec.kind)
    if frame is not None and frame.scope in (SCOPE_DEFENDING, SCOPE_THAT_PLAYER):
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
    kind = spec.kind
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

    # ENG-34 S0b: every battlefield kind that decomposes into a structured
    # frame is dispatched here, on structure, instead of by one hand-written
    # `kind == …` branch apiece. What is left below reads from somewhere
    # other than the battlefield (the stack, a player list, a per-turn
    # damage record, `source.blocking`) or carries attachment-legality logic
    # of its own — see `TARGET_FRAMES`' own docstring for the list.
    frame = TARGET_FRAMES.get(kind)
    if frame is not None:
        return _legal_from_frame(state, controller_id, spec, frame, source, trigger_event)

    if kind == "player_or_planeswalker_or_creature_subtype":
        # MEC-45's own sibling family: unlike `with_opponents`' opponents-only
        # union, this wants *every* player (RULE 115.1's plain "target player or
        # planeswalker"), and its type predicate depends on `spec.creature_
        # filter`'s subtype at call time rather than being fixed — neither fits
        # `TargetFrame`'s existing shape, so it stays its own branch.
        from . import continuous
        subtype = str((spec.creature_filter or {}).get("subtype", ""))
        players = [{"player_id": p.id, "name": p.name} for p in state.players]
        objects = [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if not _excludes_source(spec, o, source) and _targetable_by(o, source, controller_id, state)
            and (o.is_planeswalker or (o.is_creature and continuous.has_subtype(o, subtype)))
        ]
        return players + objects

    if kind == "permanent" and source is not None:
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
    if kind == "player":
        return [
            {"player_id": p.id, "name": p.name}
            for p in state.living_players()
            if not spec.active_player_only or p is state.active_player
        ]
    if kind == "player_dealt_combat_damage_by_source":
        # "target player who was dealt combat damage by ~ this turn" (Hope of
        # Ghirapur) — a *history*-filtered player target (RULE 115/120.3),
        # answered from `GameState.combat_damage_to_players_this_turn` rather
        # than any live board state: by the time this ability is activated
        # the damage step is long over. Fails closed to no legal targets when
        # the source hasn't connected this turn, which is exactly right —
        # RULE 601.2c then makes the ability unactivatable.
        hit = state.combat_damage_to_players_this_turn.get(
            getattr(source, "instance_id", None), set()
        )
        return [
            {"player_id": p.id, "name": p.name}
            for p in state.living_players()
            if p.id in hit
        ]
    if kind == "any":
        # RULE 115.4: "any target" is a creature, player, planeswalker, or
        # battle — not just creature/player (MEC-43, Drain Life's own
        # "or the planeswalker's loyalty" rider text has no legal
        # planeswalker target to actually apply to without this). Battles
        # and planeswalkers carry no printed colour identity worth gating
        # on the same ``_color_ok`` a coloured-source restriction checks
        # for creatures (no real card restricts "any target" by colour
        # *and* wants a planeswalker/battle to still qualify), so they skip
        # that filter rather than being excluded by it.
        objs = [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if o.is_creature and not _excludes_source(spec, o, source) and _targetable_by(o, source, controller_id, state)
            and _color_ok(spec, o.colors)
            # PAR-135: "any target that isn't a Dinosaur" — the identity filter reads the creature; a
            # player/planeswalker/battle is none of those things and stays legal.
            and (not spec.creature_filter or _creature_matches_filter(o, spec.creature_filter, source, state, trigger_event, controller_id))
        ]
        other_permanents = [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if (o.is_planeswalker or o.is_battle) and not o.is_creature
            and not _excludes_source(spec, o, source) and _targetable_by(o, source, controller_id, state)
        ]
        players = [{"player_id": p.id, "name": p.name} for p in state.living_players()]
        return objs + other_permanents + (players if not (spec.color or spec.colors) else [])
    if kind in ("creature", "permanent", "creature_including_self", "attacking_or_blocking_creature"):
        # RULE 115.1 / 603.3d: a plain "target creature" may be the ability's own source (RULE 702.165a Backup
        # says so outright: it enters alone); only a requirement marked "another"/"other" (RULE 109.5) leaves it out.
        want_creature = kind != "permanent"
        return [
            # ``controller_id`` is only ever consumed client-side when
            # `spec.distinct_controllers` is set (`gameBoardView.js`'s
            # per-round exclusion) — harmless to always include otherwise.
            {"instance_id": o.instance_id, "name": o.name, "controller_id": o.controller_id}
            for o in state.permanents()
            if (not want_creature or o.is_creature)
            and (kind != "attacking_or_blocking_creature" or o.attacking or o.blocking is not None)
            and not _excludes_source(spec, o, source)
            and _targetable_by(o, source, controller_id, state)
            and _color_ok(spec, o.colors)
            and _within_mana_value_ceiling(state, spec.max_mana_value, o)
            and (spec.min_mana_value is None or o.mana_value >= spec.min_mana_value)
            and (spec.exact_mana_value is None or o.mana_value == spec.exact_mana_value)
            and (
                not spec.creature_filter
                or _creature_matches_filter(o, spec.creature_filter, source, state, trigger_event, controller_id)
            )
        ]
    if kind == "creature_source_is_blocking":
        # "{R}, Sacrifice ~: It deals 2 damage to target creature it's
        # blocking." (Tinder Wall, MEC-40) — a genuine RULE 115 target (RULE
        # 115.1a still applies, so a hexproof/protected attacker can't be
        # named even though it's the only creature this Wall is currently
        # blocking), narrowed to `source.blocking`/`source.additional_
        # blocking` (RULE 509.1b's multi-block permission's own ids) instead
        # of the whole battlefield. `_targetable_by` still runs — this is a
        # target restriction, not a bypass of one.
        attacker_ids = {i for i in ([source.blocking] if source.blocking else [])}
        attacker_ids |= set(getattr(source, "additional_blocking", []) or [])
        return [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if o.instance_id in attacker_ids
            and _targetable_by(o, source, controller_id, state)
        ]
    if kind == "creature_blocking_source":
        # "target creature that's blocking it" (Arc Spitter): the granted
        # ability's source is the attacker, so select only creatures whose
        # combat assignment names that attacker.
        return [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if o.is_creature and o.blocking == source.instance_id
            and _targetable_by(o, source, controller_id, state)
        ]
    if kind in ("spell_or_nonland_permanent_you_dont_control", "spell_or_nonland_permanent", "spell_or_permanent"):
        # PAR-161 (Sudden Setback): ``spell_or_nonland_permanent`` is the same union with no controller restriction.
        unscoped = kind in ("spell_or_nonland_permanent", "spell_or_permanent")
        # "Return target spell or nonland permanent an opponent controls to
        # its owner's hand." (Sink into Stupor) — the union of the plain
        # ``"spell"`` branch's own options (any spell on the stack; nothing
        # printed here restricts by spell type/colour/etc, unlike
        # Misdirection's own ``single_target`` narrowing) and
        # ``nonland_permanent_you_dont_control``'s options, side by side —
        # the same two-branches-concatenated idiom ``spell_or_ability``
        # uses for its own spell+ability union.
        spells = [
            {"instance_id": item.obj.instance_id, "name": item.description or item.obj.name}
            for item in state.stack
            if item.kind == "spell" and item.obj is not None and item.obj is not source
        ]
        permanents = [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            # RULE 110.4: every nonland permanent qualifies, battles included -- not a re-enumeration of types.
            if (kind == "spell_or_permanent" or not o.is_land)
            and (unscoped or o.controller_id not in (None, controller_id))
            and not _excludes_source(spec, o, source)
            and _targetable_by(o, source, controller_id, state)
        ]
        return spells + permanents
    if kind in ("permanent_or_suspended_card", "permanent_with_time_counter_or_suspended_card"):
        # RULE 702.62b: a suspended card is exiled with suspend and a time counter; a battlefield permanent is a normal
        # RULE 115 target (hexproof / protection apply, an exiled card has none). Only the put-mode kind asks the
        # permanent for a time counter already.
        from .suspended_cards import time_counter_pool  # function-scoped: keeps this module's import list unchanged

        return [
            {"instance_id": o.instance_id, "name": o.name}
            for o in time_counter_pool(
                state, permanents_need_counter=kind == "permanent_with_time_counter_or_suspended_card")
            if (o.zone != Zone.BATTLEFIELD or _targetable_by(o, source, controller_id, state)) and not _excludes_source(spec, o, source)
        ]
    if kind == "creature_or_any_graveyard_creature":
        # RULE 115.1 / 115.4: a battlefield creature (hexproof/protection apply) or a creature card in any graveyard
        # (never targetable by anything, so no such filtering); each half reads its own existing branch.
        return [
            *_legal_targets_for(state, controller_id, replace(spec, kind="creature"), source, trigger_event),
            *_legal_targets_for(state, controller_id, replace(spec, kind="any_graveyard_creature"), source, trigger_event),
        ]
    if kind == "spell_nonland_permanent_or_graveyard_card":
        spells = [
            {"instance_id": item.obj.instance_id, "name": item.description or item.obj.name}
            for item in state.stack
            if item.kind == "spell" and item.obj is not None and item.obj is not source
        ]
        permanents = [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if not o.is_land and not _excludes_source(spec, o, source) and _targetable_by(o, source, controller_id, state)
        ]
        graveyard = [
            {"instance_id": o.instance_id, "name": o.name}
            for p in state.players for o in p.graveyard
        ]
        return spells + permanents + graveyard
    if kind == "spell_or_creature":
        # "Return target spell or creature to its owner's hand."
        # (Unsubstantiate, MEC-43) — the same two-branches-concatenated
        # idiom as ``spell_or_nonland_permanent_you_dont_control`` just
        # above, narrowed to creatures and with no controller restriction.
        spells = [
            {"instance_id": item.obj.instance_id, "name": item.description or item.obj.name}
            for item in state.stack
            if item.kind == "spell" and item.obj is not None and item.obj is not source
        ]
        creatures = [
            {"instance_id": o.instance_id, "name": o.name}
            for o in state.permanents()
            if o.is_creature and not _excludes_source(spec, o, source) and _targetable_by(o, source, controller_id, state)
        ]
        return spells + creatures
    if kind == "player_other_than_event_player":
        # The Lord of Pain: "choose another target player" — a living player other than the one the firing event names.
        excluded = (trigger_event or {}).get("player_id") if trigger_event else None
        return [
            {"player_id": p.id, "name": p.name}
            for p in state.living_players()
            if p.id != excluded
        ]
    if kind == "opponent":
        # "target opponent" — a living player besides this ability's own
        # controller. Purely a player list, so it stays a branch; its
        # ``opponent_or_planeswalker`` sibling, which unions this with a
        # permanent filter, is a `TARGET_FRAMES` row (``with_opponents``).
        return [
            {"player_id": p.id, "name": p.name}
            for p in state.living_players()
            if p.id != controller_id
            and (not spec.active_player_only or p is state.active_player)
            and (spec.player_relation is None or player_relation_holds(state, controller_id, p, spec.player_relation))
        ]
    if kind == "exiled_creature_card":
        return [{"instance_id": obj.instance_id, "name": obj.name}
                for player in state.living_players() for obj in player.exile
                if obj.zone == Zone.EXILE and obj.is_creature and not obj.face_down_in_exile]
    if kind in _GRAVEYARD_TARGET_KINDS:
        # RULE 115: a card of some type in some graveyard — the Regrowth/
        # Reanimate ("your graveyard"), Deathrite Shaman/Virtue of
        # Persistence ("a graveyard" — any single graveyard, whosever it
        # is), and Puppeteer Clique ("an opponent's graveyard") families.
        # A graveyard card is never targetable *by* anything (it isn't a
        # permanent/spell), so no protection/hexproof filtering applies —
        # unlike every battlefield-object branch above.
        prefix, suffix = next(
            (p, kind[len(p) + 1:]) for p in _GRAVEYARD_SCOPE_PREFIXES if kind.startswith(p + "_")
        )
        scope = _GRAVEYARD_SCOPE_PREFIXES[prefix]
        type_filter = _GRAVEYARD_TYPE_FILTERS[suffix]
        if scope == "own":
            try:
                graveyards = [state.player_by_id(controller_id).graveyard]
            except KeyError:
                graveyards = []
        elif scope == "opponent":
            graveyards = [p.graveyard for p in state.living_players() if p.id != controller_id]
        elif scope == "defending":
            defending = (trigger_event or {}).get("defending_player_id")
            graveyards = [p.graveyard for p in state.living_players() if p.id == defending]
        elif scope == "that_player":
            # "…from **that player's** graveyard" (Zareth San): a `per_player` round's player, else the player the
            # firing event names (the one just dealt combat damage).
            that_player = spec.scoped_player_id or trigger_player_antecedent(state, trigger_event)
            graveyards = [p.graveyard for p in state.living_players() if p.id == that_player]
        else:  # "any": every player's graveyard, including the controller's own
            graveyards = [p.graveyard for p in state.living_players()]
        return [
            {"instance_id": o.instance_id, "name": o.name}
            for gy in graveyards
            for o in gy
            if type_filter(o)
            # RULE 205.3 / 702.73: a whole subtype word of the card (a Changeling card in a graveyard has every creature
            # type), never a substring of another type word.
            and (not spec.subtype or o.has_subtype(spec.subtype))
            and not (spec.exclude_legendary and o.card.is_legendary)
            and _within_mana_value_ceiling(state, spec.max_mana_value, o)
            and (spec.min_mana_value is None or o.mana_value >= spec.min_mana_value)
            # "…creature card with mana value X from your graveyard" (Isareth the Awakener, PAR-139).
            and (spec.exact_mana_value is None or o.mana_value == spec.exact_mana_value)
            # "return target creature card with power 2 or less from your graveyard" (Alesha,
            # PAR-143) — the same filter vocabulary a battlefield creature target reads.
            and (not spec.creature_filter or _creature_matches_filter(o, spec.creature_filter, source, state, trigger_event, controller_id))
            # "exile target red, white, or black creature card from your
            # graveyard" (Offspring's Revenge) — the same `_color_ok` colour
            # narrowing the battlefield-object branches apply (RULE 105).
            and _color_ok(spec, o.colors)
            and not _excludes_source(spec, o, source)
        ]
    if kind in ("spell", "spell_you_control", "spell_you_dont_control"):
        items = [
            item
            for item in state.stack
            if item.kind == "spell" and item.obj is not None and item.obj is not source
        ]
        # "Copy target instant or sorcery spell you control" (Dual Casting)
        # and "Return target spell you don't control" (Hullbreaker Horror)
        # are keyed by `StackItem.controller_id` (RULE 115.4a: whoever put
        # it on the stack), not the underlying object's controller.  Keep
        # the two controller-scoped spell kinds in this one structural stack
        # branch rather than growing a name-dispatch branch for each.
        items = [
            item for item in items
            if (kind != "spell_you_control" or item.controller_id == controller_id)
            and (kind != "spell_you_dont_control" or item.controller_id != controller_id)
        ]
        if spec.spell_filter:
            card_filter = dict(spec.spell_filter)
            if card_filter.get("mana_value") == "x":
                # "counter target spell with mana value X" — the announced {X}, as for `exact_mana_value`.
                card_filter["mana_value"] = int(getattr(source, "x_paid", 0) or 0)
            if card_filter.pop("name_from_source", False):
                # "target spell with the chosen name" (Declaration of Naught): nothing chosen offers nothing.
                card_filter["name"] = getattr(source, "chosen_card_name", None) or ""
            if card_filter.pop("single_target", False):
                items = [item for item in items if len(item.targets) == 1]
            if card_filter:
                items = [item for item in items if _spell_matches_filter(item.obj, card_filter, state)]
        return [
            {"instance_id": item.obj.instance_id, "name": item.description or item.obj.name}
            for item in items
        ]
    if kind in ("ability", "ability_you_control", "activated_ability", "spell_or_ability"):
        # `.obj` is `None` for an ability item, so this is keyed by
        # `StackItem.stack_id` instead — see that field's own docstring
        # (ENG-26). ``item.source is None`` is the rare hand-built ability
        # with no bound permanent (`StackItem`'s own docstring); fail closed
        # on it the same way a spell target fails closed on `item.obj is
        # None` above, rather than offering an untargetable option.
        options = [
            {"stack_id": item.stack_id, "name": item.description or item.source.name}
            for item in state.stack
            if item.kind == "ability" and item.source is not None
            and (kind != "ability_you_control" or item.controller_id == controller_id)
            and (kind != "activated_ability" or item.category == "activated_ability")
            and stack_source_matches(item.source, spec.stack_source_filter)
        ]
        if kind == "spell_or_ability":
            # "target spell or ability" (Deflecting Swat) — the plain
            # ``"spell"`` branch's own options, unfiltered by
            # ``spell_filter`` since neither real card restricts by spell
            # type, alongside the ability ones just built.
            # A `spell_filter` narrows the spell half only ("counter target instant spell, sorcery spell, activated
            # ability, or triggered ability" — Sister of Silence); the abilities stay offered.
            options = [
                {"instance_id": item.obj.instance_id, "name": item.description or item.obj.name}
                for item in state.stack
                if item.kind == "spell" and item.obj is not None and item.obj is not source
                and (not spec.spell_filter or _spell_matches_filter(item.obj, dict(spec.spell_filter), state))
            ] + options
        return options
    return []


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


def _mark_prior_target_antecedents(specs: list[TargetSpec]) -> list[TargetSpec]:
    """Mark dependent requirements backed by the immediately prior target.

    The parser gate admits only printed shapes where the preceding target is
    a player/opponent or an opponent-controlled permanent.  Keeping the same
    structural check here makes a bare ``TargetSpec`` unable to broaden its
    own scope merely because its kind contains ``that_player``.
    """
    marked: list[TargetSpec] = []
    for index, spec in enumerate(specs):
        frame = TARGET_FRAMES.get(spec.kind)
        previous = specs[index - 1] if index else None
        previous_frame = TARGET_FRAMES.get(previous.kind) if previous else None
        has_antecedent = bool(
            frame is not None
            and frame.scope == SCOPE_THAT_PLAYER
            and previous is not None
            and (
                previous.kind in {"player", "opponent"}
                or (
                    previous_frame is not None
                    and previous_frame.scope in {SCOPE_NOT_YOU, SCOPE_NOT_YOU_STRICT}
                )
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


def all_requirements_satisfiable(requirements: list[dict[str, Any]]) -> bool:
    """Whether every requirement has enough legal targets to be castable.

    RULE 601.2c: a mandatory "N target X" needs at least ``N`` legal
    options to be castable at all; an "up to N" requirement is never
    locked (0 is always a legal choice, same as the existing "up to one").
    """
    return all(
        req["optional"] or len(req["options"]) >= req.get("count", 1) for req in requirements
    )
