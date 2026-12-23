"""Combat- and evasion-keyword recognition + the rules they impose.

Reference: RULE 509 (declaring blockers), RULE 510 (combat damage), and the
keyword-ability rules — flying 702.9, first strike 702.7, double strike
702.4, deathtouch 702.2, trample 702.19, vigilance 702.21, lifelink 702.15,
menace 702.111, reach 702.17, defender 702.3, haste 702.10, protection
702.16, indestructible 702.12.

Two jobs, kept in one pure place:

1. **Recognition** — turn a `Card`'s printed characteristics into normalized
   combat keywords. Scryfall already hands us a machine-readable ``keywords``
   list, so that is the primary source; we additionally scan ``oracle_text``
   for keyword-ability clauses (to catch tokens/cards with no ``keywords``
   field) and, crucially, to read the *parameter* of "protection from …"
   which the flat keyword list drops.

2. **Rules helpers** — the small predicates the combat engine consults:
   whether an attacker can be blocked by a given blocker (flying/reach,
   protection, and — as a group check — menace), and how a keyword shapes
   damage (first/double strike ordering, deathtouch lethality, trample
   overflow, lifelink gain, protection prevention).

Pure by design: it reads models only and holds no game state, so both the
engine (`game_engine.py`) and the wire layer (`GameObject.to_dict`) can use
it without a dependency cycle.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Callable, Iterable, Optional

from .counter_kinds import COUNTER_DESIGNATIONS
from ..models.cards.card_query import name_matches
from .attack_scope import attacks_opponent_of
from ..parser.oracle.spec import ARRIVAL_ANYWHERE
from ..parser.oracle.catalogue.levels import leveler_base_text
from ..parser.oracle.catalogue.station import station_base_text
from ..parser.oracle.catalogue.static_rows.keyword_flags import flag_keywords_and_ward

if TYPE_CHECKING:  # pragma: no cover - typing only, avoids a model→game cycle
    from ..models.cards.card import Card
    from ..models.game.game_object import GameObject
    from ..models.game.game_state import GameState

#: The combat-relevant keyword abilities we model, as canonical slugs. Other
#: keywords (e.g. flash, ward, hexproof) are recognized elsewhere or not yet;
#: this set is exactly what the combat engine reacts to.
COMBAT_KEYWORDS: frozenset[str] = frozenset(
    {
        "flying",
        "reach",
        "first_strike",
        "double_strike",
        "deathtouch",
        "trample",
        "trample_over_planeswalkers",
        "vigilance",
        "lifelink",
        "menace",
        "defender",
        "haste",
        "indestructible",
        "protection",
        "dethrone", "melee", "myriad",
        "infect",
        "wither",
        # RULE 702.19: no bare reminder-text keyword line to match on real
        # cards (it's always spelled out in full sentences), so this is
        # reached only via the Scryfall `keywords` list, never
        # `_ORACLE_PATTERNS` — see `game/engine/combat_mixin.py`'s
        # `declare_attackers`.
        "exert",
        # RULE 702.26: phasing is read by the untap step, not combat; it
        # lives in this set because this is the one derived-keyword reader
        # (printed + intrinsic + granted - removed).
        "phasing",
        "decayed", "exalted",
    }
)

#: Colour word → single-letter identity, for "protection from <colour>".
_COLOUR_WORDS: dict[str, str] = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}

#: The basic land types a ``<type>walk`` keyword can name (RULE 702.14 / 305.6).
#: A slug like ``"islandwalk"`` (from Scryfall's keyword list, the card's
#: oracle text, or a bound landwalk keyword spec) maps to its subtype prefix.
LAND_SUBTYPES: frozenset[str] = frozenset(
    {"plains", "island", "swamp", "mountain", "forest"}
)

#: RULE 702.14: the bare ``landwalk`` slug names the whole family. As a *removal* ("loses all landwalk abilities",
#: Hammerheim) it covers every ``<quality>walk`` ability; as a grant it carries no quality and does nothing.
LANDWALK_FAMILY = "landwalk"
#: RULE 702.14c: the suffix every landwalk keyword slug ends with (``island`` + ``walk``).
LANDWALK_SUFFIX = "walk"


def _normalize(keyword: str) -> str:
    """A Scryfall keyword string → our slug ("First strike" → "first_strike")."""
    return keyword.strip().lower().replace(" ", "_").replace("-", "_")


#: Keyword slug → a regex matching that ability as its *own* clause in oracle
#: text (start of text/line, or after a comma/semicolon), so "gains flying"
#: or "target creature gains trample" — an effect that *grants* a keyword,
#: not the card having it — does not register a false positive.
_ORACLE_PATTERNS: dict[str, re.Pattern[str]] = {
    # RULE 604.1 / 613.6: "<keyword> as long as <condition>" in a list of conditional grants (Tribal Golem: "..., haste as
    # long as you control a Goblin, ...") is a gated grant of the static (`grant_keyword` with `active_if`), not a printed keyword.
    slug: re.compile(rf"(?:^|[\n;,]|\.\s)\s*{phrase}\b(?!\s+as long as\b)")
    for slug, phrase in {
        "flying": "flying",
        "reach": "reach",
        "first_strike": "first strike",
        "double_strike": "double strike",
        "deathtouch": "deathtouch",
        # RULE 702.19c: "trample over planeswalkers" is its own keyword ability, not a plain trample with a tail, so the plain
        # pattern refuses it ("loses trample" or a plain-trample check must not see the variant, and the other way round).
        "trample": "trample(?! over planeswalkers)",
        "trample_over_planeswalkers": "trample over planeswalkers",
        "vigilance": "vigilance",
        "lifelink": "lifelink",
        "menace": "menace",
        "defender": "defender",
        "haste": "haste",
        "indestructible": "indestructible",
        "infect": "infect",
        "wither": "wither",
        "phasing": "phasing",
    }.items()
}

#: An instruction word earlier on the same line: a comma-separated keyword after it ("gains your choice of double strike,
#: protection from red, vigilance, or shadow", Jodah's Avenger) is the list being granted, not a printed keyword line.
_GRANT_PREFIX_RE = re.compile(r"\b(?:gains?|loses?|choice of)\b")

#: "protection from <quality>" up to the clause end (a period/comma/semicolon/
#: newline or end of text). Official templating repeats "from" for each
#: quality on a multi-protection permanent ("Protection from red and from
#: blue" — the Sword-of-X-and-Y cycle), so the *clause* is captured whole and
#: `protections_of` splits it on " and from " to recover each quality.
_PROTECTION_RE = re.compile(r"protection from ([a-z][a-z0-9 -]*?)(?=[.,;\n(]|$)")

#: RULE 702.16a / 202.3: "protection from mana value N or less" (Reaver Titan) -- a quality matched against the source's
#: current mana value, with the bound and its direction.
_PROTECTION_MV_RE = re.compile(r"mana value (\d+) or (less|greater)$")

#: A leading ability word ("Void Shields — Protection from ...") is flavour: the keyword line is what follows it (RULE 207.2c).
_ABILITY_WORD_PREFIX_RE = re.compile(r"^[a-z' -]+ — (?=protection from )")

#: "protection from <quality>" qualities that name a card type rather than a
#: colour/"creatures"/blanket form, mapped to the `Card` attribute that
#: answers whether a source has that type (RULE 702.16, e.g. "protection from
#: artifacts").
_CARD_TYPE_PROTECTIONS: dict[str, str] = {
    "artifacts": "is_artifact",
    "enchantments": "is_enchantment",
    "planeswalkers": "is_planeswalker",
    "lands": "is_land",
    "instants": "is_instant",
    "sorceries": "is_sorcery",
    "battles": "is_battle",
}


def keywords_of(card: "Card") -> frozenset[str]:
    """The combat keywords `card` has, from its ``keywords`` list + oracle text.

    The Scryfall ``keywords`` list is authoritative when present; the oracle
    scan is a clause-anchored fallback that also covers tokens built without a
    keyword list. "Protection" is included here as a bare flag; *what* it is
    from lives in `protections_of`.

    A Leveler's (RULE 711.4c) ``keywords`` array and oracle text both cover
    its *whole* printed text, tier or not — so a keyword printed only under a
    ``LEVEL`` block (e.g. Kargan Dragonlord's "Flying, haste" under
    "LEVEL 7+") would otherwise register here as always-on. Restrict both to
    the pre-``LEVEL`` base text instead — the same cross-check
    `catalogue.keywords.parse_keywords` applies to the intrinsic-keyword bind
    — so a tier-only keyword only shows up via its level-gated
    `granted_keywords` grant (`continuous.recompute`), not unconditionally.

    A Station permanent's (RULE 722) own ``"N+ | <ability>"`` brackets are
    the same shape — confirmed live on Entropic Battlecruiser, whose "8+ |
    Flying, deathtouch" bracket leaked a permanent, unconditional
    `deathtouch` (comma-anchored, so it matched `_ORACLE_PATTERNS` even at 0
    charge counters) despite Scryfall's own ``keywords`` array for every
    cached Station card never listing a bracket-only keyword in the first
    place (so only the oracle-text fallback needs the fix, not the printed-
    keywords loop below). `station_base_text` filters the bracket lines out
    rather than truncating (RULE 722.4 allows a real, unconditional
    bracket-less line *after* the brackets too, unlike Leveler's strict
    preamble-then-blocks shape).
    """
    is_leveler = bool(getattr(card, "is_leveler", False))
    is_station = bool(getattr(card, "is_station", False))
    raw_text = getattr(card, "oracle_text", "") or ""
    if is_leveler:
        scan_text = leveler_base_text(raw_text)
    elif is_station:
        scan_text = station_base_text(raw_text)
    else:
        scan_text = raw_text

    found: set[str] = set()
    text = scan_text.lower()
    # RULE 702.19c: Scryfall lists a card printing only "Trample over planeswalkers" under "Trample"; it has the variant only.
    only_variant_printed = (_ORACLE_PATTERNS["trample_over_planeswalkers"].search(text) is not None
                            and _ORACLE_PATTERNS["trample"].search(text) is None)
    for kw in getattr(card, "keywords", None) or []:
        slug = _normalize(str(kw))
        if slug not in COMBAT_KEYWORDS:
            continue
        if slug == "trample" and only_variant_printed:
            continue
        if is_leveler and not re.search(rf"\b{re.escape(str(kw))}\b", scan_text, re.I):
            continue
        found.add(slug)
    if text:
        for slug, pattern in _ORACLE_PATTERNS.items():
            if any(not _GRANT_PREFIX_RE.search(text[text.rfind("\n", 0, m.start()) + 1:m.start()])
                   for m in pattern.finditer(text)):
                found.add(slug)
        if protections_of_text(text):
            found.add("protection")
    return frozenset(found)


def protections_of_text(text: str) -> frozenset[str]:
    """The qualities a raw oracle-text string grants protection from, as
    normalized tokens.

    Colours collapse to identity letters (``"red"`` → ``"R"``); the blanket
    forms map to sentinels (``"everything"``, ``"all_colors"``); object-type
    qualities are kept as words (``"creatures"``, ``"artifacts"``). Combat
    only consults colour, ``"creatures"``, ``"all_colors"`` and
    ``"everything"``; the rest are recognized so nothing is silently dropped.
    Takes a plain string (rather than a `Card`) so a layer-3 "text_change"
    static ability's rewritten text (`GameObject.effective_oracle_text`) can
    be checked the same way as a card's printed text (`protections_of`).
    """
    quals: set[str] = set()
    for line in (text or "").lower().splitlines():
        if "protection from " not in line:
            continue
        # RULE 702.16a: only the printed keyword list supplies intrinsic protection.
        # Protection inside an instruction is installed by that ability's effect.
        listing = False
        line = _ABILITY_WORD_PREFIX_RE.sub("", line)
        for item in line.split(","):
            item = item.strip().removeprefix("and ")
            if listing and item.startswith("from "):
                # BUG-105 / RULE 702.16: "Protection from Vampires, from Werewolves, and from Zombies" is one list; every
                # "from <quality>" after a comma is another quality of the same keyword.
                item = f"protection {item}"
            match = _PROTECTION_RE.match(item)
            listing = bool(match)
            if not match:
                if flag_keywords_and_ward(item) is None:
                    break
                continue
            for quality in re.split(r"\s+and\s+from\s+", match[1].strip()):
                if quality in ("all colors", "all colours"):
                    quals.add("all_colors")
                else:
                    quals.add(_COLOUR_WORDS.get(quality, quality))
    return frozenset(quals)


def protections_of(card: "Card") -> frozenset[str]:
    """The qualities `card` has protection from — `protections_of_text`
    over its printed ``oracle_text``. See `is_protected_from` for the
    per-object variant that also honours a layer-3 text-changing effect."""
    return protections_of_text(getattr(card, "oracle_text", "") or "")


# --- Per-object predicates ---------------------------------------------------
# Thin readers over an object's printed card so the engine reads intent, not
# string sets. Each recomputes from the card (cheap; no per-object cache to
# invalidate on a copy/rewind).


#: The granted flag keywords that are restrictions placed *on* a permanent rather than abilities it has.
_EFFECT_RESTRICTION_FLAGS: frozenset[str] = frozenset({"cant_attack", "cant_block"})


def _obj_keywords(obj: "GameObject") -> frozenset[str]:
    # Three sources, unioned: the card's recognized keywords, the flag keywords
    # the parser catalogue bound onto the object (`intrinsic_keywords`, RULE
    # 702), and any granted by a layer-6 static ability (RULE 613.7f) — so both
    # a card's own flying and an anthem that hands out flying flow into combat.
    # Layer-6 removals suppress printed instances and remove earlier grants
    # during recompute. Later grants remain (Rune of Flight on Colossus
    # Hammer, RULE 613.7a), so they must not be vetoed by that suppression.
    # RULE 613.7f / 613.7: a "loses all abilities" static ability (Humility, Dress
    # Down) strips the printed keywords and every grant with an *earlier*
    # timestamp; `continuous._apply_layer_6_ability` applies it in timestamp
    # order and clears `_granted_keywords` at that point, so what remains in
    # `granted_keywords` is exactly the later grants (Humility, then a newer
    # flying grant, keeps flying). The object's own keywords are the only
    # thing left to veto here.
    # BUG-70: every source is folded to the slug here, once, because grants (pump `keywords`) and printed names
    # arrive in either spelling; every `in _obj_keywords(...)` check then compares slugs.
    def slugs(items) -> frozenset[str]:
        return frozenset(_normalize(str(kw)) for kw in (items or ()))

    granted = slugs(getattr(obj, "granted_keywords", None))
    temp_removed = slugs(getattr(obj, "temp_removed_keywords", None))
    if getattr(obj, "loses_all_abilities", False):
        return granted - temp_removed
    printed = slugs(keywords_of(obj.card)) if getattr(obj, "card", None) is not None else frozenset()
    own = (
        (printed - slugs(getattr(obj, "suppressed_keywords", None)))
        | slugs(getattr(obj, "intrinsic_keywords", None))
        | (frozenset({"haste"}) if getattr(obj, "granted_haste_sacrifice", False)
           and getattr(getattr(obj, "zone", None), "value", None) in {"battlefield", "stack"} else frozenset())
    )
    return ((own - slugs(getattr(obj, "removed_keywords", None))) | granted) - temp_removed


def _creature_subtypes(obj: "GameObject") -> set[str]:
    """The creature subtypes on ``obj``'s type line (the words after the dash), lowercased."""
    _, _, subtypes = str(getattr(getattr(obj, "card", None), "type_line", "") or "").partition("—")
    return {word.lower() for word in subtypes.split()}


#: Keywords whose bound parameter is a ``{"cost": ...}`` dict rather than a number (`has` reads the cost's presence).
#: RULE 702.24: Cumulative upkeep is one too, so "that doesn't have cumulative upkeep" (Balduvian Shaman) reads it.
COST_BEARING_KEYWORDS: frozenset[str] = frozenset({"level_up", "morph", "disguise", "cumulative_upkeep"})


def has(obj: "GameObject", keyword: str) -> bool:
    # BUG-70: filters name a keyword by its printed spelling ("first strike"), the engine compares slugs.
    slug = _normalize(keyword)
    if slug in _obj_keywords(obj):
        return True
    if (getattr(obj, "loses_all_abilities", False)
            or any(_normalize(str(k)) == slug for k in getattr(obj, "removed_keywords", ()))
            or any(_normalize(str(k)) == slug for k in getattr(obj, "temp_removed_keywords", ()))):
        return False
    # RULE 702.87: Level Up is a cost-bearing keyword rather than a numeric one -- and so are Morph (RULE 702.37) and
    # Disguise (RULE 702.168), which "target creature with a morph ability" (Backslide, Master of the Veil) asks for.
    if slug in COST_BEARING_KEYWORDS:
        params = (getattr(obj, "parametric_keywords", None) or {}).get(slug)
        if isinstance(params, dict) and params.get("cost") is not None:
            return True
        if slug == "cumulative_upkeep":
            # RULE 702.24 / 613.1f: a layer-6 grant ("gains cumulative upkeep {1}") is only a granted upkeep trigger.
            from .effects.library import CumulativeUpkeepEffect  # function-scoped: effects import combat

            return any(isinstance(effect, CumulativeUpkeepEffect)
                       for trigger in getattr(obj, "granted_triggered_abilities", ()) for effect in trigger.effects)
        return False
    # RULE 702: number-bearing abilities (e.g. toxic) are still keywords,
    # even though they are stored separately from combat's flag keywords.
    getter = getattr(obj, "parametric_keyword_value", None)
    return callable(getter) and getter(keyword) is not None


def keyword_instances(obj: "GameObject", keyword: str) -> int:
    """RULE 113.2c / 702.116b: how many separate instances of a *flag* keyword ``obj`` has.

    ``_obj_keywords`` is a set, so it can only say "has it"; a triggered keyword (Myriad, Exalted, Battle cry, ...) needs
    the count because each instance triggers separately. Printed (the card's own list or a parser-bound
    ``intrinsic_keywords`` entry) counts once; every layer-6 grant, ``temp_keywords`` grant and keyword counter adds one
    (`GameObject._granted_keyword_instances`, re-derived each `continuous.recompute`). Redundant keywords (flying, haste,
    ...) must keep using `has`; only a trigger site wants this count. 0 when ``obj`` does not have the keyword at all."""
    if not has(obj, keyword):
        return 0
    if keyword in (getattr(obj, "intrinsic_keywords", None) or ()):
        # "Cascade, cascade": the parser-bound instance count (`GameObject.intrinsic_keyword_instances`).
        printed = int((getattr(obj, "intrinsic_keyword_instances", None) or {}).get(keyword, 1))
    else:
        printed = int(keyword in keywords_of(obj.card))
    if (getattr(obj, "loses_all_abilities", False)
            or keyword in getattr(obj, "removed_keywords", ())):
        printed = 0
    granted = int((getattr(obj, "_granted_keyword_instances", None) or {}).get(keyword, 0))
    return max(1, printed + granted)


def has_flying(obj: "GameObject") -> bool:
    return "flying" in _obj_keywords(obj)


def has_reach(obj: "GameObject") -> bool:
    return "reach" in _obj_keywords(obj)


def has_first_strike(obj: "GameObject") -> bool:
    return "first_strike" in _obj_keywords(obj)


def has_double_strike(obj: "GameObject") -> bool:
    return "double_strike" in _obj_keywords(obj)


def has_deathtouch(obj: "GameObject") -> bool:
    return "deathtouch" in _obj_keywords(obj)


def has_trample(obj: "GameObject") -> bool:
    return "trample" in _obj_keywords(obj)


def has_trample_over_planeswalkers(obj: "GameObject") -> bool:
    return "trample_over_planeswalkers" in _obj_keywords(obj)


def tramples(obj: "GameObject") -> bool:
    """RULE 702.19b/c: whether ``obj``'s combat damage may go past its blockers to what it attacks. Trample over planeswalkers
    "is a variant of trample" whose damage is assigned "as described in rule 702.19b", so it needs no plain trample beside it;
    only its planeswalker exception (RULE 702.19c) is extra. `has_trample` stays the plain ability ("has trample")."""
    return has_trample(obj) or has_trample_over_planeswalkers(obj)


def has_vigilance(obj: "GameObject") -> bool:
    return "vigilance" in _obj_keywords(obj)


def has_lifelink(obj: "GameObject") -> bool:
    return "lifelink" in _obj_keywords(obj)


def has_menace(obj: "GameObject") -> bool:
    # RULE 701.60b: a suspected creature has menace (in addition to any
    # printed/granted keyword), so `min_blockers` requires 2+ blockers for it.
    return "menace" in _obj_keywords(obj) or bool(getattr(obj, "is_suspected", False))


def has_defender(obj: "GameObject") -> bool:
    return "defender" in _obj_keywords(obj)


def has_haste(obj: "GameObject") -> bool:
    return "haste" in _obj_keywords(obj)


def has_indestructible(obj: "GameObject") -> bool:
    return "indestructible" in _obj_keywords(obj)


def has_infect(obj: "GameObject") -> bool:
    return "infect" in _obj_keywords(obj)


def has_wither(obj: "GameObject") -> bool:
    return "wither" in _obj_keywords(obj)


def has_toxic(obj: "GameObject") -> bool:
    """RULE 702.164a: whether ``obj`` has Toxic N (any N). Toxic is a
    ``NUMBER``-shaped parametric keyword (`docs/09` — like Annihilator/
    Afflict/Kicker), so unlike the flag keywords above it never joins
    `_obj_keywords`; `effect_binder.attach_keyword` docks it onto
    `GameObject.parametric_keywords["toxic"] = {"n": N}` instead, which
    `toxic_value` reads back live at damage-application time."""
    return toxic_value(obj) is not None


def toxic_value(obj: "GameObject") -> Optional[int]:
    """The N in ``obj``'s Toxic N (RULE 702.164a), or ``None`` if it doesn't
    have the keyword.

    RULE 702.164b's "total toxic value" sums every toxic ability an object
    has: the printed Toxic N (`parametric_keywords`, bound once by
    `attach_keyword`) plus a *granted* "toxic N" (`_granted_parametric_keywords`,
    from a layer-6 or until-EOT grant) -- Plague Nurse's "each other creature you
    control with toxic gains toxic 1" makes toxic 2 on a Toxic 1 creature (PAR-233).
    Consulted by `RulesEngine.deal_damage` (RULE 702.164c), never by this
    module's own combat predicates.
    """
    if getattr(obj, "loses_all_abilities", False):
        return None
    printed = ((getattr(obj, "parametric_keywords", None) or {}).get("toxic") or {}).get("n")
    granted = (getattr(obj, "_granted_parametric_keywords", None) or {}).get("toxic")
    try:
        value = sum(int(n) for n in (printed, granted) if n is not None)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def has_hexproof(obj: "GameObject") -> bool:
    """RULE 702.11b: can't be the target of a spell/ability an opponent
    controls (an opponent's own permanents/self-targets are unaffected —
    unlike protection, hexproof never stops its own controller). Not a
    "combat" keyword in the RULE 702 evasion sense (it doesn't shape
    blocking/damage), but lives here so it reads off the same
    `_obj_keywords` union (card + `intrinsic_keywords` the parser catalogue
    docks a flag keyword onto + `granted_keywords`) every other keyword
    predicate in this module already does, instead of a second recognition
    path. `targeting.py` is the sole consumer (`_targetable_by`)."""
    if "hexproof" in _obj_keywords(obj):
        return True
    # RULE 702.11d/e: a quality-specific instance is hexproof too; unlike
    # bare keywords, its binder stores the parameter without a flag keyword.
    if getattr(obj, "loses_all_abilities", False):
        return False
    removed = set(getattr(obj, "removed_keywords", ())) | set(getattr(obj, "temp_removed_keywords", ())) | set(getattr(obj, "suppressed_keywords", ()))
    return "hexproof" not in removed and "hexproof" in getattr(obj, "parametric_keywords", {})


def has_shroud(obj: "GameObject") -> bool:
    """RULE 702.18b: can't be the target of spells or abilities at all —
    unlike hexproof, shroud stops the permanent's *own* controller too. Like
    hexproof it isn't an evasion keyword (it doesn't shape blocking/damage);
    `targeting._targetable_by` is the sole consumer. (PAR-22)"""
    return "shroud" in _obj_keywords(obj)


def has_fear(obj: "GameObject") -> bool:
    """RULE 702.36b: an attacker with fear can be blocked only by artifact
    and/or black creatures. Consumed by `can_block` below. (PAR-22)"""
    return "fear" in _obj_keywords(obj)


def has_intimidate(obj: "GameObject") -> bool:
    """RULE 702.13b: an attacker with intimidate can be blocked only by
    artifact creatures and/or creatures that share a colour with it. (PAR-22)"""
    return "intimidate" in _obj_keywords(obj)


def has_skulk(obj: "GameObject") -> bool:
    """RULE 702.118b: a creature with skulk can't be blocked by creatures
    with greater power. (PAR-22)"""
    return "skulk" in _obj_keywords(obj)


def has_shadow(obj: "GameObject") -> bool:
    """RULE 702.28b/c: a creature with shadow can block or be blocked by only
    creatures with shadow, and a creature without shadow can't block a
    creature with shadow — the restriction runs both ways. (PAR-22)"""
    return "shadow" in _obj_keywords(obj)


def has_horsemanship(obj: "GameObject") -> bool:
    """RULE 702.31b: a creature with horsemanship can't be blocked by
    creatures without horsemanship — one-directional, unlike shadow: a
    horsemanship creature can itself block anything. (MEC-87)"""
    return "horsemanship" in _obj_keywords(obj)


def has_banding(obj: "GameObject") -> bool:
    """RULE 702.22: whether ``obj`` has Banding (or "bands with other
    `<quality>`", which `static_handlers._quoted_ability_grant_effects_
    list` and `card_registry.special_mechanics._master_of_the_hunt`
    both grant as plain Banding — the quality restriction only matters
    for RULE 702.22c's interactive attacking-band *declaration*, which
    this engine doesn't model; every card that reaches here just needs
    the ability to *exist* and to reroute RULE 702.22j/k's damage-
    assignment choice, both of which read this single flag). Consumed by
    `game/engine/combat_mixin.py`'s damage-assignment step. (MEC-88)"""
    return "banding" in _obj_keywords(obj)


def _obj_colours(obj: "GameObject") -> set[str]:
    """``obj``'s effective colours as upper-case WUBRG letters (RULE 105 /
    layer 5), the same read every colour check in this module already does
    inline off ``getattr(obj, "colors", ...)``."""
    return {str(c).upper() for c in (getattr(obj, "colors", None) or set())}


def _is_artifact(obj: "GameObject") -> bool:
    """Whether ``obj`` is currently an artifact (RULE 613 layer 4 aware —
    reads the derived ``type_words`` set, falling back to the printed card
    for a bare object with no layer pass run)."""
    words = getattr(obj, "type_words", None)
    if words is not None:
        return "artifact" in words
    return bool(getattr(getattr(obj, "card", None), "is_artifact", False))


# -- Parameterized combat restrictions (RULE 508.1a / 509.1b) ---------------
#
# The plain "~ can't attack."/"can't block."/"can't be blocked." statics are
# synthetic flag keywords (`cant_attack`/`cant_block`/`cant_be_blocked`),
# because a flag is all they need. Their *qualified* siblings — "can't be
# blocked by creatures with power 2 or less", "can't be blocked except by
# Walls", "can't attack unless defending player controls an Island", "can't
# attack alone" — carry a parameter no flag can hold, so they ride a small
# clamped param dict instead (`GameObject.combat_restrictions`, stamped every
# `continuous.recompute` pass from a ``combat_restriction`` `StaticAbility`).
#
# Evaluated at *combat time* rather than recompute time: the two things these
# depend on — who's defending, and who else is attacking — don't exist yet
# when the layer engine runs. The predicates below are the pure half (the
# ones answerable from the two creatures alone); the board/turn-scoped
# ``unless`` conditions need `GameState`, so they live in `GameEngine`
# (`_combat_condition_met`) rather than here.

#: The restriction ``kind`` vocabulary — a whitelist, like every other spec
#: string that crosses the parser→engine boundary (docs/09). Unknown kinds
#: are ignored on sight rather than guessed at.
COMBAT_RESTRICTIONS: frozenset[str] = frozenset(
    {
        # Attacker-side blocking restrictions (RULE 509.1b evasion):
        "cant_be_blocked_by",  # "…by creatures with power 2 or less" (+ ``filter``)
        "only_blocked_by",  # "…except by Walls" (+ ``filter``) — the inverse
        "max_blockers",  # "…by more than one creature" (+ ``count``)
        "min_blockers",  # "…except by two or more creatures" (+ ``count``)
        "cant_be_blocked_if_attacking_alone",  # "…as long as it's attacking alone"
        # PAR-318 / RULE 509.1b + 506.2: "can't be blocked unless <C>" (+ ``condition``); "…as long as / if <C>" is the
        # same restriction around ``{"kind": "not", "condition": C}``. C is read per blocking (= defending) player.
        "cant_be_blocked_unless",
        # Blocker-side restrictions — the same two set shapes, but printed on
        # the creature doing the blocking (RULE 509.1a):
        "can_block_only",  # "~ can block only creatures with flying." (+ ``filter``)
        "cant_block_filtered",  # "~ can't block creatures with power 3 or greater."
        # A blocking restriction checked against the *blocker's own*
        # characteristics rather than the attacker's — "Your opponents
        # can't block with creatures with even mana values." (Void
        # Winnower). Every other blocker-side kind above filters the
        # attacker being (dis)qualified; this one has no attacker-shaped
        # test at all, so it's kept as its own kind rather than overloading
        # ``cant_block_filtered``'s existing attacker-filter meaning.
        "cant_block_self_filtered",
        # Attack/block *permission* restrictions (RULE 508.1a/509.1a):
        "cant_attack_unless",  # + ``condition``
        "attacks_other_player_if_able",  # RULE 508.1d/611.2c: Kardur's game-rule modifier
        "cant_block_unless",  # + ``condition``
        # PAR-290 / RULE 508.1g + 509.1c: "can't attack/block unless its controller pays {N}" -- the declaring
        # player's own optional cost for this creature (+ ``amount`` / ``amount_per_counter`` / ``amount_count_selector``;
        # ``block_cost`` also takes an attacker ``filter``: "can't block creatures with power 3 or greater unless you pay").
        "attack_cost",
        "block_cost",
        "companion_attack",
        "companion_block",
        "cant_attack_alone",  # needs a fellow attacker
        "only_attack_alone",  # RULE 508.1a: "~ can only attack alone" -- no other creature may be declared with it
        "cant_block_alone",  # needs a fellow blocker
        # MEC-181 -- per-combat count caps and defender bars, read off the *source* permanent by `GameEngine`'s
        # declaration checks (the restriction rides its source via ``affects="self"``, whoever the attackers are):
        # RULE 508.1c "no more than N creatures can attack each combat" (+ ``count``; ``defender_kind`` "player" =
        # only attackers aimed at the source's controller, "planeswalker" = only those aimed at the source itself,
        # absent = every attacker), RULE 509.1b the blocker mirror (``max_blockers_total``).
        "max_attackers",
        "max_blockers_total",
        # MEC-182 / RULE 509.1: "The attacking player chooses how each creature blocks each combat." (Invasion Plans) --
        # a standing, global "who declares" modifier read off the source permanent by `GameEngine.block_declaration_chooser`;
        # it narrows nothing about *which* blocks are legal (509.1a-c still apply to the chosen declaration).
        "attacking_player_chooses_blocks",
        "cant_be_attacked",  # RULE 508.1c / 506.2: "~ can't be attacked" (The Aetherspark; gated by the static's ``active_if``)
        "cant_attack_owner",  # RULE 508.1c: "~ can't attack its owner" (Alexios) -- the player only, not their planeswalkers
        "cant_attack_attacked_player",  # RULE 508.1c: "~ can't attack a player it has already attacked this turn" (Port Razer)
        # RULE 509.1b multi-block *permissions* — the mirror image of a
        # restriction (they widen what's legal rather than narrow it), but
        # ride the same param-dict/`combat_restriction` static plumbing since
        # neither changes a characteristic (`game_engine.max_blocks_for`):
        "extra_blocks",  # "~ can block an additional creature each combat." (+ ``count``)
        "unlimited_blocks",  # "~ can block any number of creatures."
        # RULE 702.122a / 702.171a: what the creature contributes to a Crew / Saddle cost on top of its power
        # (the Pilot token) — consulted by `GameEngine._crew_power_of`; never changes its real power (RULE 208.1).
        "crew_station_power_multiplier",  # multiply current power for Crew and Station only
        "crew_power_bonus",  # "~ crews Vehicles as though its power were N greater" (+ ``count``)
        "saddle_power_bonus",  # "~ saddles Mounts … as though its power were N greater" (+ ``count``)
        # RULE 508.1a's *attack* permission — "~ can attack as though it
        # didn't have defender" (Colossus of Akros, Tower Defense, ~15 real
        # cards). Not the removal of the Defender keyword (RULE 702.3b): the
        # creature keeps it — it still can't be declared as an attacker by
        # anything else that reads the keyword, and losing it would also lift
        # any other "creatures with defender…" clause. `GameEngine._can_attack`
        # consults this alongside `has_defender` instead.
        "attacks_as_though_no_defender",
        # RULE 509.1b + 702.28b: "~ can block creatures with shadow as though it had shadow" / "...as though they didn't
        # have shadow" (Heartwood Dryad, Aetherflame Wall) -- the creature may also block shadow attackers while still
        # blocking creatures without shadow; `can_block` reads it.
        "blocks_shadow_as_though_shadow",
        # RULE 509.1b + 702.14b: "creatures with <type>walk can be blocked as though they didn't have <type>walk" (Deadfall,
        # Great Wall, Staff of the Ages) -- a global permission; ``landwalk`` names the keyword slug, absent for every
        # landwalk ability. Stamped on the permanent that carries the text, read by `landwalk_ignored`.
        "landwalk_ignored",
        # RULE 702.14 + 305.6: "for each basic land type among lands you control, ~ has landwalk of that type"
        # (Magnigoth Treefolk). Stamped on the permanent; `_landwalk_slugs` reads the controller's lands at block time.
        "landwalk_of_controlled_types",
        # RULE 702.14 + 613.1f: "~ gains landwalk of the chosen type" / "enchanted creature has landwalk of the chosen type" /
        # "target creature gains snow landwalk of the chosen type" (Giant Slug, Illusionary Presence, Traveler's Cloak,
        # Barbarian Guides). ``landwalk`` is the land type (any land type, RULE 305.6 is only the basic subset), already
        # resolved from the ``$chosen_land_type`` placeholder; ``filter.supertype`` names a supertype the land must also
        # have ("snow"). Read by `_landwalk_slugs`, standing or until end of turn alike.
        "landwalk_granted",
        # RULE 509.1a's resolve-time pairwise requirement — "target creature
        # blocks ~ this turn if able" (`GrantCombatRestrictionEffect`'s
        # ``restrict_to_source``, `filter={"instance_id": <the attacker>}`) —
        # checked by `GameEngine._enforce_block_requirements`, not by anything
        # in this module (it needs the whole board, not just two creatures).
        "must_block_target",
        # RULE 509.1c's unqualified requirement — "target creature blocks this turn if able" (Peema Aether-Seer): the
        # creature blocks *some* attacker whenever it can (the defending player picks which one).
        "must_block_if_able",
        # PAR-50 / RULE 510.1c: these alter damage *assignment*, after the
        # combatants and their blockers are known, rather than declaration.
        "damage_as_unblocked",
        "damage_uses_toughness",
    }
)

#: The ``filter`` key vocabulary a blocking restriction narrows by — a
#: superset of `targeting.TargetSpec.creature_filter`'s own keys (which
#: delegates here, so the two can't drift). All AND-combined; the ``*_any``
#: keys are an OR *within* themselves ("creatures with flying or reach").
#: ``power_vs_reference`` is the one relative key ("creatures with greater
#: power" — greater than the *attacker*, supplied as ``reference``).
#: Keywords a "with <keyword>" filter reads off the printed card rather than
#: `has` (they are cast permissions, not combat keywords).
_PRINTED_ONLY_KEYWORDS: frozenset[str] = frozenset({"flashback", "disturb"})

#: ``stat_count_bound``'s comparators: strictly/inclusively less or greater than the measured amount.
STAT_COUNT_COMPARATORS: dict[str, Callable[[int, int], bool]] = {
    "lt": lambda stat, amount: stat < amount,
    "le": lambda stat, amount: stat <= amount,
    "gt": lambda stat, amount: stat > amount,
    "ge": lambda stat, amount: stat >= amount,
}
#: The joint stat bounds of "power or toughness N or ..." (either stat) and "total power and toughness N or ..." (sum).
JOINT_STAT_BOUNDS: dict[str, Callable[[tuple[int, int], int], bool]] = {
    "min_power_or_toughness": lambda stats, n: any(v >= n for v in stats),
    "max_power_or_toughness": lambda stats, n: any(v <= n for v in stats),
    "min_total_power_toughness": lambda stats, n: sum(stats) >= n,
    "max_total_power_toughness": lambda stats, n: sum(stats) <= n,
}

#: ``attached_to_creature`` value naming the host's controller ("attached to a creature you control").
ATTACHED_TO_CREATURE_YOU_CONTROL = "you_control"

#: RULE 700.6: a historic permanent or spell is legendary, an artifact (both among `type_words`), or a Saga (a subtype).
HISTORIC_TYPE_WORDS: frozenset[str] = frozenset({"legendary", "artifact"})
HISTORIC_SUBTYPE = "Saga"

_FILTER_KEYS: frozenset[str] = frozenset(
    {
        "all_of", "not_basic_land", "stat_relation",
        "crewed_reference_this_turn",
        "min_power", "max_power", "min_toughness", "max_toughness",
        "keyword", "keyword_any", "without_keyword",
        "subtype", "subtype_any", "without_subtype", "color", "without_color",
        "card_type", "without_card_type", "power_vs_reference", "toughness_vs_reference", "attacking",
        "color_count", "not_color_count", "transformed",
        # "target creature that attacked this turn" (Hexhaven Dueling Arena) -- RULE 508.1: the per-object declaration
        # flag Boast reads, which (unlike ``attacking``) survives until the next untap step.
        "attacked_this_turn",
        # RULE 108.3 / 110.2: "permanents they control but don't own" (Blim) -- the controller is not the owner.
        "controlled_not_owned", "attached_to_creature",
        # "…that's blocking" / "…that's attacking or blocking" (Surge of
        # Righteousness) — RULE 509.1 blocker status and the either-of pair,
        # the siblings of the ``attacking`` boolean above.
        "blocking", "attacking_or_blocking", "attacking_reference_opponent",
        # "target blocked creature" / "target unblocked creature" (Benalish Missionary, Gossamer Chains) -- RULE 506.4
        # and 509.1h: an attacking creature that has / has no creature blocking it.
        "blocked", "unblocked",
        # "each creature blocking it" / "…blocking ~" (PAR-128) — RULE 509.1a: a
        # creature declared as a blocker *of the reference object* (the attacker whose
        # `blocked_by` names it), unlike ``blocking``, which is any attacker.
        "blocking_source", "no_counters", "without_counter_kind",
        # RULE 509.3d (PAR-234): "equipped creature becomes blocked by a creature" -- a blocker of the permanent the
        # reference Equipment/Aura is attached to (the reference's host, not the reference itself).
        "blocking_attached_host",
        # RULE 506.3 / 509.1a combat-relation groups read at the end of combat step (RULE 511.1), where the
        # blocks are still on the board: "creatures blocked by ~" (Wall of Nets), "…blocking or blocked by ~"
        # (Greater Werewolf, Kjeldoran Frostbeast) and, over the turn's history, "each creature that blocked
        # or was blocked this turn" (Heat Stroke).
        "blocked_by_source", "blocking_or_blocked_by_source", "blocked_or_was_blocked_this_turn",
        "blocked_source_this_turn",
        # "…if it targets a tapped creature" (RULE 601.2f cost reduction).
        "tapped",
        # RULE 726.1: "creatures the monarch controls" (Azure Fleet Admiral) -- the blocker's controller holds the monarch.
        "controlled_by_monarch",
        # "each creature dealt damage this turn" (Inflame) — RULE 514.2: marked damage persists to cleanup.
        "damaged_this_turn", "dealt_damage_this_turn", "died_this_turn", "attacking_you",
        # PAR-295 (RULE 400.7 / 603.6c): "cards ... that were put there from the battlefield this turn" -- a card now in a
        # graveyard whose arrival this turn came from the battlefield (``"battlefield"``) or from anywhere (``"any"``).
        "arrived_in_graveyard_this_turn",
        "even_mana_value",
        # RULE 700.6: "a historic permanent" (Displaced Dinosaurs) -- legendary, an artifact, or a Saga.
        "historic",
        # RULE 608.2d: "mana value of the chosen quality" (Extinction Event, Mutinous Massacre, Thanos) -- "odd" / "even"
        # after the ``$chosen_parity`` placeholder resolved; an unresolved placeholder matches nothing.
        "mana_value_parity",
        # RULE 700.9 "modified creatures you control" (PAR-134).
        "modified",
        # RULE 605 "creatures … with a mana ability" (Raggadragga, Goreguts Boss).
        "has_mana_ability", "could_produce_mana",
        # RULE 602.5a / 107.5: "creature that has an activated ability with {T} in its cost" (Magewright's Stone).
        "has_tap_cost_ability",
        # "a black or red source"/"a source of the chosen colour"/"a creature
        # of the chosen type" (MEC-30 — Greater Realm of Preservation/Story
        # Circle/Prismatic Circle/Circle of Solace).
        "color_any", "shares_color_with_reference", "color_from_source", "color_from_source_chosen_colors", "subtype_from_source",
        # MEC-134: "a spell with the chosen name" — RULE 201.2 name match against the source's `chosen_card_name`.
        "name", "name_from_source",
        # RULE 111.9 — "a **nontoken** blue creature" (Flare of Denial-
        # shaped RULE 118.9 alternative cost).
        "nontoken",
        # RULE 701.15b goaded / RULE 708.2 face-down (PAR-119).
        "goaded", "face_down",
        # "face-up nontoken creatures you control" (Whisperwood Elemental) — the complement of ``face_down``.
        "face_up",
        # Engine-internal only — never produced by the oracle-text parser
        # (which can't know a specific game object's id), only computed at
        # resolve time by `GrantCombatRestrictionEffect`'s ``restrict_to_source``
        # ("target creature can't block ~ this turn" / "…blocks ~ … if able").
        "instance_id",
        # A dynamic threshold instead of a literal int ("Creatures with power
        # less than the number of Islands you control can't block ~." —
        # Kraken of the Straits-shaped): the `continuous.count_selector`
        # vocabulary, evaluated fresh at combat time against the *reference*
        # object's controller (the ability's own source — Kraken, not the
        # blocker being checked — RULE 613.7c "you" always means the source's
        # controller), rather than a fixed int baked in at parse time.
        "power_lt_count_selector", "power_le_count_selector",
        # RULE 208.1 (PAR-285): either stat against a measured amount, "target creature with power greater than or
        # equal to your life total" / "...less than or equal to the number of treasure counters on ~" --
        # ``{"stat", "cmp", "selector"}``, read like ``power_le_count_selector`` against the reference's controller.
        "stat_count_bound",
        # RULE 208.1 (PAR-285): "power **or** toughness N or less/greater" (either stat meets the bound) and "**total**
        # power and toughness N or less/greater" (their sum).
        "min_power_or_toughness", "max_power_or_toughness", "min_total_power_toughness", "max_total_power_toughness",
        # "**another** Dinosaur you control" (Temple Altisaur's own
        # damage-prevention recipient scoping) — the negated sibling of
        # ``instance_id`` above, excluding one specific object (always the
        # filtering ability's own source) rather than requiring one.
        "without_instance_id",
        "without_object_visit",
        # RULE 602.2b: "Merfolk tapped this turn to pay for its abilities" (Vodalian War Machine) -- the permanents
        # `GameState.tapped_to_pay_this_turn` records for the reference's visit (``tapped_to_pay_for_visit`` pins it).
        "tapped_to_pay_for_reference", "tapped_to_pay_for_visit",
        # "Equip commander {N}" (RULE 702.6e, Commander's Plate, MEC-43) —
        # RULE 903.4's designation, not a subtype/colour word, so it needs
        # its own key rather than reusing ``subtype``.
        "is_commander",
        "has_adventure",
        # "…each green creature that **entered this turn**." (Oran-Rief, the
        # Vastwood, PAR-60) — `GameObject.turn_entered` vs the current turn
        # number; needs ``state`` (like ``power_lt_count_selector``), so
        # callers without one in hand can't use this key.
        "entered_this_turn",
        # PAR-119 (spell-filter axis): characteristics a cast trigger names
        # ("multicolored"/"colorless"/"kicked"/"mana value N or greater"/"an
        # instant or sorcery") that no permanent filter needed until now —
        # kept here, on the one shared filter, so a static or a target phrase
        # can use them too.
        "multicolored", "colorless", "all_types", "min_mana_value", "max_mana_value", "mana_value_below",
        # RULE 202.3: "each permanent with mana value equal to the number of charge counters on ~" (Ratchet Bomb).
        "exact_mana_value",
        # RULE 205.2: "a spell with two or more card types" (Visitor from Planet Q) -- how many card types the object has.
        "min_card_types",
        "card_type_any", "kicked",
        # "an **artifact creature**" — every listed type at once (the AND
        # sibling of ``card_type_any``); ``card_type`` names exactly one.
        "card_type_all",
        # "a permanent you control **but don't own**" (RULE 108.3) — the owner
        # is not the *reference* object's controller ("you" in the ability text).
        "not_owned_by_you", "owned_by_you",
        # RULE 702.94b: "each of those creatures" -- the reference (a soulbond source) and its paired partner.
        "paired_with_reference",
        # "**another** creature you control" as a count/condition operand — the
        # object is not the *reference* (the ability's own source).
        "not_reference",
        # "…attack with **this creature** and/or your commander" — the object *is* the reference (the
        # ability's own source); the positive sibling of ``not_reference``, meant for ``any_of`` unions.
        "is_reference",
        # RULE 205.4a supertype: "basic lands you control" / "nonbasic land".
        "basic", "nonbasic",
        # RULE 205.4g supertype: "the number of **snow** permanents you control"
        # (Abominable Treefolk, PAR-120).
        "snow",
        # "target **nonsnow** creature" (Chill to the Bone, PAR-141) — the negation of ``snow``.
        "without_snow",
        # RULE 201.2: "the number of creatures **named ~** on the battlefield"
        # (Plague Rats) — the same English name as the *reference* object.
        "named_as_reference", "name_reference",
        "counter_placed_by_you_this_turn", "shares_color_with_library_top",
        # PAR-123: "…that shares a creature type with it" — the object and the reference object have a
        # creature subtype in common (RULE 205.3m; Shared Animosity).
        "shares_creature_type_with_reference",
        # MEC-171 / RULE 608.2h: "...that shares a creature type with the exiled card" -- a creature type in common with
        # the object the reference's (the ability source's) instruction just moved (`cost_referents`, by kind).
        "shares_creature_type_with_referent",
        # RULE 702.51c + 205.3m (PAR-353, Everything Comes to Dust): "...except those that share a creature type with a creature
        # that convoked this spell" -- true when the object shares NO creature type with the reference spell's convokers.
        "without_creature_type_shared_with_convokers",
        # ENG-64 / RULE 205.2a: "...a permanent that shares a card type with it" (Martyr's Bond) -- a card type in
        # common with the reference object (`continuous.card_types_of`, so a subtype never counts).
        "shares_card_type_with_reference",
        # ENG-64 / RULE 201.2: "destroy each permanent with the same name as another permanent" (Eye of Singularity) --
        # some other permanent on the battlefield has a name in common with this one; needs ``state``.
        "same_name_as_another_permanent",
        # RULE 201.2 / 607.2a: "a land with the same name as the exiled card" (Extraplanar Lens) -- a name in common with
        # a card the reference (the ability source) exiled and remembers; needs ``state``.
        "same_name_as_imprinted",
        # RULE 201.2: "creatures you control that don't have the same name as ~" (Marvin, Murderous Mimic) -- no name in
        # common with the reference object (the ability source).
        "without_same_name_as_reference",
        # RULE 707.2 base power: "with base power 0" (Primo) and "with power
        # greater than its base power" (Kutzil).
        "base_power", "base_toughness", "power_gt_base",
        # PAR-109: "creatures you control that are enchanted/equipped" — a permanent is enchanted/equipped
        # while an Aura/Equipment is attached to it; needs ``state`` (a scan of the battlefield).
        "enchanted", "equipped", "has_attachment",
        # PAR-284 (RULE 301.5, 303.4): "for each Equipment attached to ~ / it" -- the object is attached to the reference.
        "attached_to_reference",
        # "target creature whose controller controls an Island" (Dwarven Sea Clan, MEC-131): the object's
        # *controller* controls a land with this subtype (RULE 305.6 basic land types are land subtypes).
        "controller_controls_land_subtype", "controller_where",
    }
)


def matches_stat_relation(obj: Any, relation: str) -> bool:
    """RULE 208/613: compare the same object's current derived P/T."""
    match = re.fullmatch(r"(power|toughness)([<>])(power|toughness)", str(relation))
    if match is None or obj is None:
        return False
    left = getattr(obj, match[1], 0) or 0
    right = getattr(obj, match[3], 0) or 0
    return left > right if match[2] == '>' else left < right


#: The filter keys a static group scope ("Other black Elf creature tokens you control", "Attacking creatures ...")
#: is built from. A filter using only these takes `_matches_group_filter`, which answers each key exactly as the
#: general chain in `matches_object_filter` does but skips its ~80 absent-key probes: layer recompute (RULE 613.8
#: dependency probing re-runs every group selector per candidate pair) calls this thousands of times per pass.
_GROUP_FAST_KEYS: frozenset[str] = frozenset(
    {"card_type", "subtype", "color", "color_any", "token", "nontoken", "not_reference", "attacking"}
)


def _matches_group_filter(obj: "GameObject", filt: "dict[str, Any]", reference: "Optional[GameObject]") -> bool:
    """`matches_object_filter` restricted to `_GROUP_FAST_KEYS` (same semantics per key, same AND)."""
    if filt.get("attacking") is not None and bool(getattr(obj, "attacking", False)) != bool(filt["attacking"]):
        return False
    if filt.get("nontoken") and getattr(obj, "is_token", False):
        return False
    if filt.get("token") and not getattr(obj, "is_token", False):
        return False
    subtype = filt.get("subtype")
    if subtype is not None and not _has_subtype(obj, str(subtype)):
        return False
    color = filt.get("color")
    color_any = filt.get("color_any")
    if color is not None or color_any:
        obj_colors = {str(c).upper() for c in (getattr(obj, "colors", None) or set())}
        if color is not None and str(color).upper() not in obj_colors:
            return False
        if color_any and not any(str(c).upper() in obj_colors for c in color_any):
            return False
    all_types = filt.get("all_types")
    if all_types and not set(all_types).issubset({str(w).lower() for w in obj.type_words}):
        return False
    card_type = filt.get("card_type")
    if card_type is not None and str(card_type).lower() not in {
        str(w).lower() for w in (getattr(obj, "type_words", None) or set())
    }:
        return False
    if filt.get("not_reference") and reference is not None and obj is reference:
        return False
    return True


#: The two answers of "Choose odd or even." (the ``mana_value_parity`` filter key and `GameObject.chosen_parity`).
MANA_VALUE_PARITIES: frozenset[str] = frozenset({"odd", "even"})

#: `exact_mana_value` sentinel: the mana value of the creature the resolving ability's cost sacrificed.
SACRIFICED_COST_MANA_VALUE = "sacrificed_cost"



def matches_object_filter(
    obj: "GameObject",
    filt: "Optional[dict[str, Any]]",
    reference: "Optional[GameObject]" = None,
    state: "Optional[GameState]" = None,
    controller_id: Optional[str] = None,
) -> bool:
    """Whether ``obj`` satisfies a characteristic ``filt`` (see `_FILTER_KEYS`).

    An empty/``None`` filter matches everything. Reads *derived* power/
    toughness and the `_obj_keywords` union, so a layer-engine pass (anthems,
    counters, keyword grants) is honoured — "can't be blocked by creatures
    with power 2 or less" has to see the anthem that just pushed a blocker to
    3 power. ``reference`` is the other creature in the comparison, needed
    only by ``power_vs_reference`` and ``power_lt_count_selector``.
    ``state`` is only needed by ``power_lt_count_selector`` (has to walk the
    whole battlefield); every other key answers from ``obj``/``reference``
    alone, so callers without a state in hand can keep omitting it.
    """
    if not filt:
        return True
    if filt.keys() <= _GROUP_FAST_KEYS:
        return _matches_group_filter(obj, filt, reference)
    if "transformed" in filt and bool(getattr(obj, "transformed", False)) != bool(filt["transformed"]):
        return False
    if "stat_relation" in filt and not matches_stat_relation(obj, filt["stat_relation"]):
        return False
    if counter := filt.get("counter_placed_by_you_this_turn"):
        from .condition_query import counter_placement_this_turn

        if state is None or not counter_placement_this_turn(state, controller_id, counter, recipient=obj):
            return False
    if filt.get("shares_color_with_library_top"):
        player = state.player_by_id(controller_id) if state is not None and controller_id else None
        if not (player and player.library and obj.colors & player.library[-1].colors):
            return False
    if filt.get('crewed_reference_this_turn'):
        # RULE 702.122b-c / 400.7: only the very creature visit that paid crew.
        if (reference is None or getattr(reference, 'crewed_turn', None) is None
                or (state is not None and reference.crewed_turn != state.internal_turn.number)
                or reference.crewed_by_incarnations.get(obj.instance_id) != obj.zone_incarnation):
            return False
    # "except by artifact creatures and/or red creatures" (PAR-79, Firefright
    # Mage) — a union across two *different* filter dimensions (card type vs
    # colour), which every other key here (a flat AND) can't express;
    # `color_any`/`subtype_any`/`keyword_any` are each single-dimension ORs.
    # A general combinator instead of a bespoke "type_or_color" key: each
    # entry is itself a full filter dict, matched recursively, so any future
    # dimension pairing composes for free.
    any_of = filt.get("any_of")
    if any_of is not None:
        if not any(
            matches_object_filter(obj, sub, reference=reference, state=state, controller_id=controller_id)
            for sub in any_of
        ):
            return False
    # RULE 115.1: stacked adjective restrictions are an intersection, including
    # repeated dimensions such as "red green creature" or "Elf Warrior".
    if "all_of" in filt and not all(
        matches_object_filter(obj, sub, reference=reference, state=state, controller_id=controller_id)
        for sub in filt["all_of"]
    ):
        return False
    if filt.get("not_basic_land") and obj.is_land and obj.has_supertype("basic"):
        return False
    min_power = filt.get("min_power")
    if min_power is not None and (obj.power or 0) < min_power:
        return False
    max_power = filt.get("max_power")
    if max_power is not None and (obj.power or 0) > max_power:
        return False
    # "…with **base power 0**" (Primo, the Unbounded) / "…each with power
    # **greater than its base power**" (Kutzil, Malamet Exemplar): base power
    # is the printed/copied value (`Card.power`, RULE 707.2), not the derived
    # `obj.power` (counters and static boosts).
    base_power = filt.get("base_power")
    actual_base_power = getattr(obj, "_base_power", None)
    if actual_base_power is None:
        actual_base_power = int(getattr(obj.card, "power", 0) or 0)
    if base_power is not None and actual_base_power != base_power:
        return False
    base_toughness = filt.get("base_toughness")
    actual_base_toughness = getattr(obj, "_base_toughness", None)
    if actual_base_toughness is None:
        actual_base_toughness = int(getattr(obj.card, "toughness", 0) or 0)
    if base_toughness is not None and actual_base_toughness != base_toughness:
        return False
    if filt.get("power_gt_base") and not (
        (obj.power or 0) > int(getattr(obj.card, "power", 0) or 0)
    ):
        return False
    min_toughness = filt.get("min_toughness")
    if min_toughness is not None and (obj.toughness or 0) < min_toughness:
        return False
    max_toughness = filt.get("max_toughness")
    if max_toughness is not None and (obj.toughness or 0) > max_toughness:
        return False
    keyword = filt.get("keyword")
    if keyword is not None and not has(obj, str(keyword)):
        # Flashback and disturb are cast-permission abilities, so they are
        # deliberately absent from combat's keyword set. Filters still need to
        # see them printed on cards in graveyards or exile (Seize the Storm;
        # Shipwreck Sifters' "a card with disturb").
        word = str(keyword)
        if word not in _PRINTED_ONLY_KEYWORDS or not (
            word.title() in (getattr(obj.card, "keywords", None) or [])
            or re.search(rf"(?im)^{re.escape(word)}(?:\s|$)", obj.card.oracle_text or "")
        ):
            return False
    # "destroy target creature **with a -1/-1 counter on it**" (Liliana,
    # Death Wielder's -3) / "…with a counter on it" (the kindless form) —
    # RULE 122: reads `GameObject.counters` directly, so a layer pass isn't
    # needed (counters aren't a continuous effect).
    has_counter_kind = filt.get("has_counter_kind")
    if has_counter_kind is not None and (getattr(obj, "counters", {}) or {}).get(
        str(has_counter_kind), 0
    ) <= 0:
        return False
    # "…with three or more +1/+1 counters on them" (Runadi): ``counter_min`` raises ``has_counter_kind``'s
    # "at least one" to a threshold.
    counter_min = filt.get("counter_min")
    if has_counter_kind is not None and counter_min is not None and (getattr(obj, "counters", {}) or {}).get(
        str(has_counter_kind), 0
    ) < int(counter_min):
        return False
    if filt.get("has_counter") and not any(
        amount > 0 and kind not in COUNTER_DESIGNATIONS
        for kind, amount in (getattr(obj, "counters", {}) or {}).items()
    ):
        return False
    # "…without a +1/+1 counter on it" / "…that doesn't have a flying counter on it" (PAR-140) — the
    # negation of ``has_counter_kind``.
    without_counter_kind = filt.get("without_counter_kind")
    if without_counter_kind is not None and (getattr(obj, "counters", {}) or {}).get(
        str(without_counter_kind), 0
    ) > 0:
        return False
    # "…with no counters on them" (Damning Verdict, PAR-128) — the negation of ``has_counter``.
    if filt.get("no_counters") and any(
        amount > 0 and kind not in COUNTER_DESIGNATIONS
        for kind, amount in (getattr(obj, "counters", {}) or {}).items()
    ):
        return False
    keyword_any = filt.get("keyword_any")
    if keyword_any and not any(has(obj, str(k)) for k in keyword_any):
        return False
    without = filt.get("without_keyword")
    if isinstance(without, (list, tuple)):
        # "creatures … without flying or reach" (Sidar Kondo of Jamuraa) — none of the listed keywords.
        if any(has(obj, str(k)) for k in without):
            return False
    elif without is not None and has(obj, str(without)):
        return False
    subtype = filt.get("subtype")
    if subtype is not None and not _has_subtype(obj, str(subtype)):
        return False
    if filt.get("attached_to_creature"):
        host = state.find_object(getattr(obj, "attached_to", None)) if state is not None else None
        if host is None or host not in state.permanents() or not host.is_creature:
            return False
        # RULE 301.5 / 303.4: "attached to a creature you control" names the host's controller, not the attachment's
        # (the Equipment may be controlled by someone else); ``True`` keeps the plain "attached to a creature" reading.
        if filt["attached_to_creature"] == ATTACHED_TO_CREATURE_YOU_CONTROL and host.controller_id != controller_id:
            return False
    subtype_any = filt.get("subtype_any")
    if subtype_any and not any(_has_subtype(obj, str(s)) for s in subtype_any):
        return False
    # "target non-Angel creature" (Restoration Angel-shaped) — the negated
    # sibling of ``subtype`` above, same ``without_card_type`` idiom.
    without_subtype = filt.get("without_subtype")
    if without_subtype is not None:
        excluded_subs = without_subtype if isinstance(without_subtype, list) else [without_subtype]
        if any(_has_subtype(obj, str(s)) for s in excluded_subs):
            return False
    # "target attacking Elf you control gains deathtouch until end of
    # turn." (Gnarlroot Trapper-shaped) — RULE 506.4's own attacker status,
    # composing with the subtype/"you control" filters above rather than
    # a bespoke target kind.
    # ``False`` is "nonattacking" (Ruthless Instincts), the `tapped` idiom.
    if filt.get("attacking") is not None and bool(getattr(obj, "attacking", False)) != bool(filt["attacking"]):
        return False
    if filt.get("attacked_this_turn") and not getattr(obj, "attacked_this_turn", False):
        return False
    if filt.get("controlled_not_owned") and obj.controller_id == obj.owner_id:
        return False
    # RULE 506.4 / 509.1h: an attacker is "blocked" once a creature blocks it, "unblocked" until then.
    if filt.get("blocked") and not (getattr(obj, "attacking", False) and getattr(obj, "blocked_by", None)):
        return False
    if filt.get("unblocked") and not (getattr(obj, "attacking", False) and not getattr(obj, "blocked_by", None)):
        return False
    # "…that's blocking" / "…that's attacking or blocking" (Surge of
    # Righteousness) — RULE 509.1: a creature is blocking once it has been
    # assigned to an attacker (`blocking`/`additional_blocking`).
    _is_blocking = bool(blocking_attacker_ids(obj))
    # ``False`` is "nonblocking" (PAR-285), the ``attacking`` idiom above.
    if filt.get("blocking") is not None and bool(filt["blocking"]) != _is_blocking:
        return False
    if filt.get("attacking_you") and not (
        obj.attacking and reference is not None
        and (obj.combat_defender or {}).get("kind") == "player"
        and (obj.combat_defender or {}).get("id") == reference.controller_id
    ):
        return False
    if filt.get("attacking_reference_opponent") and not attacks_opponent_of(obj, reference, state):
        return False  # "creatures attacking your opponents" (Blast-Furnace Hellkite), RULE 506.2
    if filt.get("attacking_or_blocking") and not (
        getattr(obj, "attacking", False) or _is_blocking
    ):
        return False
    if filt.get("blocking_source") and not (
        reference is not None and obj.instance_id in (getattr(reference, "blocked_by", None) or ())
    ):
        return False
    if filt.get("blocking_attached_host"):
        host = (
            state.find_object(getattr(reference, "attached_to", None))
            if state is not None and reference is not None else None
        )
        if host is None or obj.instance_id not in (getattr(host, "blocked_by", None) or ()):
            return False
    if filt.get("blocked_by_source") or filt.get("blocking_or_blocked_by_source"):
        # RULE 509.1a: ``reference`` is the blocker, ``obj`` an attacker it blocks.
        blocked_by_reference = reference is not None and obj.instance_id in blocking_attacker_ids(reference)
        if filt.get("blocked_by_source") and not blocked_by_reference:
            return False
        if filt.get("blocking_or_blocked_by_source") and not (
            blocked_by_reference
            or (reference is not None and obj.instance_id in (getattr(reference, "blocked_by", None) or ()))
        ):
            return False
    if filt.get("blocked_or_was_blocked_this_turn") is not None:
        was_in_a_block = state is not None and _was_in_a_block_this_turn(state, obj)
        if bool(was_in_a_block) != bool(filt["blocked_or_was_blocked_this_turn"]):
            return False
    # "creatures that blocked ~ this turn" (Joven's Ferrets): ``reference`` is the attacker they blocked.
    if filt.get("blocked_source_this_turn") is not None:
        blocked_it = (
            state is not None and reference is not None
            and _blocked_attacker_this_turn(state, obj, reference)
        )
        if bool(blocked_it) != bool(filt["blocked_source_this_turn"]):
            return False
    # "…if it targets a **tapped** creature" (Ajani's Response / the
    # cost-less-if-it-targets cycle) — RULE 601.2f cost reduction gated on
    # the chosen target's tap state, a boolean flag like `attacking` above.
    if filt.get("tapped") is not None and bool(getattr(obj, "tapped", False)) != bool(filt["tapped"]):
        return False
    if filt.get("controlled_by_monarch") and (
        state is None or state.monarch_id is None or obj.controller_id != state.monarch_id
    ):
        return False
    if filt.get("died_this_turn") is not None:
        died = state is not None and any(
            e.type == "DIES" and e.get("instance_id") == obj.instance_id
            and e.get("graveyard_incarnation") == obj.zone_incarnation
            for e in state.events_this_turn()
        )
        if bool(died) != bool(filt["died_this_turn"]):
            return False
    if "arrived_in_graveyard_this_turn" in filt:
        # RULE 400.7: the arrival is tied to this visit of the card (`zone_incarnation`), so an earlier copy of the
        # same object that left the graveyard and came back is judged by its newest arrival.
        origin = filt["arrived_in_graveyard_this_turn"]
        if state is None or not any(
            e.type == "PUT_INTO_GRAVEYARD" and e.get("instance_id") == obj.instance_id
            and e.get("zone_incarnation") == obj.zone_incarnation
            and (origin == ARRIVAL_ANYWHERE or e.get("from_zone") == origin)
            for e in state.events_this_turn()
        ):
            return False
    if "dealt_damage_this_turn" in filt:
        # RULE 400.7 / 109.5: changing zones forgets prior damage; changing
        # controllers does not. "You" remains the resolving ability's player.
        recipient = filt["dealt_damage_this_turn"]
        you = controller_id if controller_id is not None else getattr(reference, "controller_id", None)
        # ``"you_combat"``: "…that dealt **combat** damage to you this turn" (Witch-king of Angmar, RULE 510.2).
        if recipient not in ("any", "you", "you_combat") or (recipient != "any" and you is None):
            return False
        if state is None or not any(
            event.type == "DAMAGE" and event.get("source_id") == obj.instance_id
            and event.get("source_zone_incarnation") == obj.zone_incarnation
            and int(event.get("amount") or 0) > 0
            and (recipient == "any" or (event.get("is_player") and event.get("target_id") == you
                                        and (recipient == "you" or event.get("combat"))))
            for event in state.events_this_turn()
        ):
            return False
    if filt.get("damaged_this_turn") is not None:
        damaged = state is not None and any(
            e.type == "DAMAGE" and e.get("target_id") == obj.instance_id
            and not e.get("is_player") and int(e.get("amount", 0) or 0) > 0
            and e.get("target_zone_incarnation", obj.zone_incarnation) == obj.zone_incarnation
            for e in state.events_this_turn()
        )
        if (bool(damaged) if state is not None else int(obj.damage_marked or 0) > 0) != bool(filt["damaged_this_turn"]):
            return False
    # "Equip commander {N}" (RULE 702.6e, Commander's Plate, MEC-43) — the
    # target of this Equip cost must be a commander (RULE 903.4).
    # ``False`` is the negation — "any target that isn't a commander" (PAR-135, Lozhan).
    if filt.get("is_commander") is not None and bool(filt["is_commander"]) != bool(getattr(obj, "is_commander", False)):
        return False
    # "**modified** creatures you control" (RULE 700.9, Envoy of the Ancestors)
    # — a counter, an Equipment, or an Aura its controller controls; needs
    # ``state`` to see the attachments, so a state-less caller never matches.
    if filt.get("modified") is not None:
        from .continuous import is_modified  # function-scoped: see `_has_subtype`

        if state is None or is_modified(state, obj) != bool(filt["modified"]):
            return False
    # "each creature you control **with a mana ability**" (Raggadragga, Goreguts
    # Boss, RULE 605) — printed or granted (Rishkar-style) alike; reads
    # `mana_abilities_for`, so a state-less caller sees only the printed ones.
    if filt.get("has_mana_ability") is not None:
        from .mana_abilities import mana_abilities_for  # function-scoped: see `_has_subtype`

        if bool(mana_abilities_for(obj, state)) != bool(filt["has_mana_ability"]):
            return False
    # "target creature that has an **activated ability with {T} in its cost**" (Magewright's Stone) -- RULE 602.1: an
    # activated ability is any "cost: effect", so a mana ability counts (RULE 605.1a); printed and granted abilities
    # alike (official ruling 2006-05-01), and none at all once the object has lost its abilities (RULE 613.1f).
    if filt.get("has_tap_cost_ability") is not None:
        from .mana_abilities import mana_abilities_for  # function-scoped: see `_has_subtype`

        has_tap_ability = not obj.loses_all_abilities and any(
            ability.cost.taps_self
            for ability in (*obj.activated_abilities, *obj.granted_activated_abilities, *mana_abilities_for(obj, state))
        )
        if has_tap_ability != bool(filt["has_tap_cost_ability"]):
            return False
    if filt.get("has_adventure") and not getattr(obj.card, "is_adventure", False):
        return False
    # "land your opponents control that could produce {C}" (Obsidian Charmaw): RULE 106.7 hypothetical production, which
    # ignores costs and includes replacements; needs ``state`` to read what the permanent's abilities could make.
    could_produce = filt.get("could_produce_mana")
    if could_produce is not None:
        from .mana_abilities import mana_types_a_land_could_produce  # function-scoped: see `_has_subtype`

        if state is None or could_produce not in mana_types_a_land_could_produce(obj, state):
            return False
    # "sacrifice a **nontoken** blue creature" (Flare of Denial's own RULE
    # 118.9 alternative cost) — RULE 111.9's token/nontoken distinction,
    # composing with every other filter key here rather than a bespoke
    # sacrifice-only check.
    if filt.get("nontoken") and getattr(obj, "is_token", False):
        return False
    if filt.get("token") and not getattr(obj, "is_token", False):
        return False
    # RULE 701.15b / 708.2: "**goaded** creatures", "**face-down** creatures you control"
    # (PAR-119) — a designation and a status, read off the live object.
    if filt.get("goaded") and not is_goaded(obj):
        return False
    if filt.get("face_down") and not getattr(obj, "face_down", False):
        return False
    if "no_abilities" in filt:
        from .ability_presence import has_no_abilities  # function-scoped: ability_presence reads this module's flags

        if has_no_abilities(obj) != bool(filt["no_abilities"]):
            return False
    if filt.get("face_up") and getattr(obj, "face_down", False):
        return False
    # "exchange control of two target **nonlegendary** creatures" (RULE
    # 205.4a, PAR-30 — Djinn of Infinite Deceits) — reads `Card.is_legendary`
    # the same boolean-flag way `nontoken` reads `is_token` above.
    # RULE 205.4: the object's *current* supertype (a layer-4 grant or removal counts), read from the
    # `GameObject` when it is one, else from the printed card.
    if filt.get("nonlegendary") and getattr(obj, "is_legendary", getattr(obj.card, "is_legendary", False)):
        return False
    # "target **legendary** creature" (PAR-78, Kitsune Healer) — the
    # positive sibling of ``nonlegendary`` just above.
    if filt.get("legendary") and not getattr(obj, "is_legendary", getattr(obj.card, "is_legendary", False)):
        return False
    # "target suspected creature you control" (RULE 701.60, PAR-29 — Deadly
    # Complication) — reads `GameObject.is_suspected` the same boolean-flag
    # way `attacking`/`is_commander` do above.
    if filt.get("is_suspected") and not is_suspected(obj):
        return False
    color = filt.get("color")
    if color is not None and str(color).upper() not in {
        str(c).upper() for c in (getattr(obj, "colors", None) or set())
    }:
        return False
    # "a black **or red** source of your choice" (Greater Realm of
    # Preservation/Penance-shaped, MEC-30) — the multi-colour sibling of
    # ``color`` above, same "any of" idiom as ``keyword_any``/``subtype_any``.
    color_any = filt.get("color_any")
    if color_any:
        obj_colors = {str(c).upper() for c in (getattr(obj, "colors", None) or set())}
        if not any(str(c).upper() in obj_colors for c in color_any):
            return False
    # "a source of your choice **of the chosen colour**" (Story Circle/
    # Prismatic Circle's RULE 601.2b ETB colour choice, MEC-30) — reads
    # ``reference.chosen_color`` (the filtering ability's own source, not the
    # candidate) instead of a literal colour baked in at parse time, the same
    # dynamic-vs-literal split ``power_lt_count_selector`` already uses.
    if filt.get("color_from_source_chosen_colors"):
        # "…if it's at least one of the chosen colors" (Tablet of the Guilds) — any of the source's chosen colours.
        picked = {str(c).upper() for c in (getattr(reference, "chosen_colors", None) or [])}
        if not picked & {str(c).upper() for c in (getattr(obj, "colors", None) or set())}:
            return False
    # RULE 105.2: "each other creature that **shares a color with it**" (Cleansing Beam) — the candidate and
    # the reference object have at least one colour in common. Both read their *current* colours; a colourless
    # reference shares nothing, so the filter then matches no one (RULE 105.2c: colourless is not a colour).
    if filt.get("shares_color_with_reference"):
        if reference is None:
            return False
        if not _obj_colours(obj) & _obj_colours(reference):
            return False
    if filt.get("color_from_source"):
        chosen = getattr(reference, "chosen_color", None) if reference is not None else None
        if not chosen or str(chosen).upper() not in {
            str(c).upper() for c in (getattr(obj, "colors", None) or set())
        }:
            return False
    # "a source of your choice **that shares a color with the mana spent on
    # this activation cost**" (Protective Sphere, PAR-78) — ``color_from_
    # source``'s noted-mana sibling: reads ``reference.noted_mana_color``
    # (`ActivationCost.note_spent_color`/Jeweled Amulet's own primitive,
    # MEC-43) instead of a RULE 601.2b ETB colour pick.
    if filt.get("color_from_noted_mana"):
        noted = getattr(reference, "noted_mana_color", None) if reference is not None else None
        if not noted or str(noted).upper() not in {
            str(c).upper() for c in (getattr(obj, "colors", None) or set())
        }:
            return False
    # "a creature **of the chosen type**" (Circle of Solace's RULE 601.2b
    # ETB creature-type choice, MEC-30) — ``subtype``'s dynamic sibling,
    # mirroring ``color_from_source`` immediately above.
    if filt.get("subtype_from_source"):
        chosen = getattr(reference, "chosen_type", None) if reference is not None else None
        if not chosen or not _has_subtype(obj, str(chosen)):
            return False
    # MEC-134 (Silverquill Silencer, Declaration of Naught): "a spell **with the chosen name**" -- the card-name sibling of
    # ``subtype_from_source`` above (RULE 201.2: a name is the object's own, copies of a spell share it); nothing chosen
    # matches nothing.
    # RULE 201.2: a literal name filter uses the same face-aware matcher as named-card choices.
    if "name" in filt and not name_matches(getattr(obj, "name", ""), filt["name"]):
        return False
    if filt.get("name_from_source"):
        chosen_name = getattr(reference, "chosen_card_name", None) if reference is not None else None
        if not name_matches(getattr(obj, "name", ""), chosen_name):
            return False
    # "creatures with even mana values" (Void Winnower — "Zero is even.").
    # Reads the printed card's own mana value, matching how a spell's mana
    # value is looked up before layer-engine effects (see `_spell_type_
    # matches`'s sibling ``cast_prohibition`` check for the spell-side twin
    # of this same filter).
    even_mana_value = filt.get("even_mana_value")
    if even_mana_value is not None and (obj.mana_value % 2 == 0) != bool(even_mana_value):
        return False
    if "mana_value_parity" in filt:
        # RULE 107 glossary: zero is even. A value that is neither word (a placeholder nobody resolved) fails closed.
        wanted = filt["mana_value_parity"]
        if wanted not in MANA_VALUE_PARITIES or (obj.mana_value % 2 == 0) != (wanted == "even"):
            return False
    # "destroy target **nonblack** creature" (Doom Blade-shaped, RULE 105's
    # colour-hoser adjective negated) — the negated sibling of ``color``
    # above, same ``without_card_type`` idiom.
    without_color = filt.get("without_color")
    if without_color is not None:
        excluded_cols = without_color if isinstance(without_color, (list, set, tuple)) else [without_color]
        obj_colors = {str(c).upper() for c in (getattr(obj, "colors", None) or set())}
        if any(str(c).upper() in obj_colors for c in excluded_cols):
            return False
    card_type = filt.get("card_type")
    if card_type is not None and str(card_type).lower() not in {
        str(w).lower() for w in (getattr(obj, "type_words", None) or set())
    }:
        return False
    if filt.get("historic") and not (
        HISTORIC_TYPE_WORDS & {str(w).lower() for w in (getattr(obj, "type_words", None) or set())}
        or _has_subtype(obj, HISTORIC_SUBTYPE)
    ):
        return False
    # "destroy target **nonartifact** creature" (Go for the Throat-shaped) —
    # the negated sibling of ``card_type`` above, same ``without_keyword``
    # idiom. A list excludes every named type ("a noncreature, nonland card").
    # PAR-285: "target noncreature artifact with mana value 3 or less" (Rhino's Rampage) carries the `card_query`
    # spelling ``without_type`` of the same negated type list; it must exclude, not be silently ignored.
    without_card_type = filt.get("without_card_type", filt.get("without_type"))
    if without_card_type is not None:
        excluded = without_card_type if isinstance(without_card_type, list) else [without_card_type]
        words = {str(w).lower() for w in (getattr(obj, "type_words", None) or set())}
        if any(str(t).lower() in words for t in excluded):
            return False
    relation = filt.get("power_vs_reference")
    if relation is not None:
        if reference is None:
            return False
        if relation == "greater" and (obj.power or 0) <= (reference.power or 0):
            return False
        if relation == "less" and (obj.power or 0) >= (reference.power or 0):
            return False
    if relation == "less_equal" and (obj.power or 0) > (reference.power or 0):
        return False
    # "…with toughness less than ~'s toughness" (Thunderkin Awakener) — the toughness sibling of the key above.
    toughness_relation = filt.get("toughness_vs_reference")
    if toughness_relation is not None:
        if reference is None:
            return False
        if toughness_relation == "greater" and (obj.toughness or 0) <= (reference.toughness or 0):
            return False
        if toughness_relation == "less" and (obj.toughness or 0) >= (reference.toughness or 0):
            return False
    instance_id = filt.get("instance_id")
    if instance_id is not None and obj.instance_id != instance_id:
        return False
    without_instance_id = filt.get("without_instance_id")
    if without_instance_id is not None and obj.instance_id == without_instance_id:
        return False
    excluded_visit = filt.get("without_object_visit")
    if excluded_visit is not None:
        if not isinstance(excluded_visit, (list, tuple)) or len(excluded_visit) != 2:
            return False
        if [obj.instance_id, obj.zone_incarnation] == list(excluded_visit):
            return False
    if filt.get("tapped_to_pay_for_reference"):
        visit = filt.get("tapped_to_pay_for_visit") or (
            None if reference is None else [reference.instance_id, reference.zone_incarnation])
        if state is None or visit is None or (obj.instance_id, obj.zone_incarnation) not in state.tapped_to_pay_for(visit):
            return False
    lt_selector = filt.get("power_lt_count_selector")
    if lt_selector is not None:
        if state is None or reference is None:
            return False
        from .continuous import count_selector  # function-scoped: see `_has_subtype` above

        threshold = count_selector(state, reference.controller_id, lt_selector)
        if (obj.power or 0) >= threshold:
            return False
    le_selector = filt.get("power_le_count_selector")
    if le_selector is not None:
        if state is None or reference is None:
            return False
        from .continuous import count_selector

        if (obj.power or 0) > count_selector(state, reference.controller_id, le_selector):
            return False
    # RULE 208.1 (PAR-285): the measured-amount stat bound ("power greater than or equal to your life total").
    count_bound = filt.get("stat_count_bound")
    if count_bound is not None:
        if state is None or reference is None:
            return False
        from .continuous import count_selector

        measured = count_selector(state, reference.controller_id, count_bound["selector"], reference)
        stat_value = (obj.power if count_bound["stat"] == "power" else obj.toughness) or 0
        if not STAT_COUNT_COMPARATORS[count_bound["cmp"]](stat_value, measured):
            return False
    # RULE 208.1 (PAR-285): "power or toughness N or greater/less" -- either stat meets the bound; "total power and
    # toughness N or less/greater" -- the sum does.
    pt_values = (obj.power or 0, obj.toughness or 0)
    for key, test in JOINT_STAT_BOUNDS.items():
        bound = filt.get(key)
        if bound is not None and not test(pt_values, bound):
            return False
    # "…each green creature that **entered this turn**." (Oran-Rief, the
    # Vastwood) — RULE 603.6e-adjacent history read: `GameObject.turn_entered`
    # (stamped by `GameState.add_to_battlefield`) against the current turn.
    entered_this_turn = filt.get("entered_this_turn")
    if entered_this_turn is not None:
        if state is None:
            return False
        entered = getattr(obj, "turn_entered", None) == state.internal_turn.number
        if entered != bool(entered_this_turn):
            return False
    # "…whose controller controls an Island" (Dwarven Sea Clan) — RULE 305.6: a land with the Island subtype. Read at
    # check time (target legality on announcement and again on resolution, RULE 608.2b); needs ``state``.
    controller_land = filt.get("controller_controls_land_subtype")
    if controller_land is not None:
        if state is None:
            return False
        if not any(
            land.controller_id == obj.controller_id and land.is_land and _has_subtype(land, str(controller_land))
            for land in state.permanents()
        ):
            return False
    # "…whose controller has 8 or more cards in their graveyard" (RULE 601.2f cost gate on a target, Lullmage's Domination):
    # a state condition judged for the object's controller, right now.
    controller_where = filt.get("controller_where")
    if controller_where is not None:
        from .static_conditions import condition_holds  # function-scoped: static_conditions imports this module

        if state is None or not condition_holds(controller_where, state, obj, obj.controller_id):
            return False
    # RULE 301.5 / 303.4: count the host once, regardless of how many
    # matching attachments it has or who controls those attachments.
    attachment_filter = filt.get("has_attachment")
    if attachment_filter is not None:
        if not isinstance(attachment_filter, dict) or state is None:
            return False
        if not any(getattr(attachment, "attached_to", None) == obj.instance_id
                   and matches_object_filter(attachment, attachment_filter, reference=reference,
                                             state=state, controller_id=controller_id)
                   for attachment in state.permanents()):
            return False
    # PAR-109: "…that are **enchanted**/**equipped**" (Fencer's Magemark, Hexgold Hoverwings) — an Aura (RULE
    # 303.4) / Equipment (RULE 301.5) on the battlefield is attached to this permanent.
    for attach_key, attach_word in (("enchanted", "aura"), ("equipped", "equipment")):
        wanted = filt.get(attach_key)
        if wanted is None:
            continue
        if state is None:
            return False
        attached = any(
            getattr(o, "attached_to", None) == obj.instance_id
            and o.has_subtype(attach_word)
            for o in state.battlefield
        )
        if attached != bool(wanted):
            return False
    # "a **multicolored** spell" / "a **colorless** spell" (RULE 105.2a/
    # 105.2c) — a count of colours, not a colour word, so neither fits
    # ``color``/``color_any``.
    obj_color_count = len(getattr(obj, "colors", None) or ())
    if "color_count" in filt and obj_color_count != int(filt["color_count"]):
        return False
    if "not_color_count" in filt and obj_color_count == int(filt["not_color_count"]):
        return False
    if filt.get("multicolored") and obj_color_count < 2:
        return False
    if filt.get("colorless") and obj_color_count != 0:
        return False
    # "…with mana value 3 or greater" — the printed mana value, like
    # ``even_mana_value`` above (a spell on the stack keeps it, RULE 202.3).
    mana_value_below = filt.get("mana_value_below")
    if mana_value_below is not None and obj.mana_value >= mana_value_below:
        return False
    min_mana_value = filt.get("min_mana_value")
    if min_mana_value is not None and obj.mana_value < min_mana_value:
        return False
    max_mana_value = filt.get("max_mana_value")
    if max_mana_value is not None and obj.mana_value > max_mana_value:
        return False
    exact_mana_value = filt.get("exact_mana_value")
    if exact_mana_value == SACRIFICED_COST_MANA_VALUE:
        # RULE 608.2h (MEC-145): "the same mana value as the sacrificed creature" -- the value the ability's cost
        # recorded (`GameObject.sacrificed_cost_mana_value`, bound per activation); no reference object matches nothing.
        if reference is None:
            return False
        exact_mana_value = int(getattr(reference, "sacrificed_cost_mana_value", 0) or 0)
    if exact_mana_value is not None and obj.mana_value != exact_mana_value:
        return False
    min_card_types = filt.get("min_card_types")
    if min_card_types is not None:
        from .continuous import card_types_of  # function-scoped: see `_has_subtype` (continuous imports combat)
        if len(card_types_of(obj)) < min_card_types:
            return False
    # "an **instant or sorcery** spell" — the OR-of-types form of
    # ``card_type``, same idiom as ``subtype_any``/``keyword_any``.
    card_type_any = filt.get("card_type_any")
    if card_type_any:
        obj_types = {str(w).lower() for w in (getattr(obj, "type_words", None) or set())}
        if not any(str(t).lower() in obj_types for t in card_type_any):
            return False
    card_type_all = filt.get("card_type_all")
    if card_type_all:
        obj_types = {str(w).lower() for w in (getattr(obj, "type_words", None) or set())}
        if not all(str(t).lower() in obj_types for t in card_type_all):
            return False
    if filt.get("basic") or filt.get("nonbasic"):
        is_basic = obj.has_supertype("basic")
        if filt.get("basic") and not is_basic:
            return False
        if filt.get("nonbasic") and is_basic:
            return False
    if filt.get("is_reference") and (reference is None or obj is not reference):
        return False
    if filt.get("not_reference") and reference is not None and obj is reference:
        return False
    if filt.get("snow") and not obj.has_supertype("snow"):
        return False
    if filt.get("without_snow") and obj.has_supertype("snow"):
        return False
    if filt.get("name_reference"):
        from .name_reference import matches_name_reference
        if state is None or not matches_name_reference(obj, filt["name_reference"], state, reference):
            return False
    if filt.get("named_as_reference") and (reference is None or not set(obj.names) & set(reference.names)):
        return False
    if filt.get("attached_to_reference") and (
            reference is None or getattr(obj, "attached_to", None) != reference.instance_id
    ):
        return False
    if filt.get("shares_creature_type_with_reference"):
        if reference is None or not (_creature_subtypes(obj) & _creature_subtypes(reference)):
            return False
    referent_kind = filt.get("shares_creature_type_with_referent")
    if referent_kind:
        from .continuous import CREATURE_SUBTYPES, has_subtype  # function-scoped: continuous imports this module lazily

        recorded = (getattr(reference, "cost_referents", None) or {}).get(str(referent_kind), ())
        words = {str(word) for record in recorded for word in record.get("subtypes") or ()} & CREATURE_SUBTYPES
        if not any(has_subtype(obj, word) for word in words):
            return False  # no recorded object (or a creature-type-less one) shares nothing with this one
    if filt.get("without_creature_type_shared_with_convokers"):
        from .continuous import CREATURE_SUBTYPES, has_subtype  # function-scoped: continuous imports this module lazily

        convoked_types = set(getattr(reference, "convoker_creature_types", None) or ()) & CREATURE_SUBTYPES
        if any(has_subtype(obj, word) for word in convoked_types):
            return False
    if filt.get("shares_card_type_with_reference"):
        from .continuous import card_types_of  # function-scoped: continuous imports this module lazily

        if reference is None or not (set(card_types_of(obj)) & set(card_types_of(reference))):
            return False
    if filt.get("same_name_as_another_permanent"):
        if state is None or not any(
            other is not obj and set(other.names) & set(obj.names) for other in state.permanents()
        ):
            return False
    if filt.get("without_same_name_as_reference"):
        if reference is not None and set(reference.names) & set(obj.names):
            return False
    if filt.get("same_name_as_imprinted"):
        from .linked_exile import remembered_cards  # function-scoped: linked_exile imports this module lazily

        if state is None or not any(set(card.names) & set(obj.names) for card in remembered_cards(state, reference)):
            return False
    if filt.get("paired_with_reference"):
        # The pair only exists while the reference is on the battlefield and still paired
        # (`RulesEngine.break_illegal_soulbond_pairs` clears an illegal pair as an SBA).
        partner_id = getattr(reference, "paired_with", None)
        if (reference is None or partner_id is None or state is None or reference not in state.permanents()
                or obj.instance_id not in (reference.instance_id, partner_id)):
            return False
    if filt.get("not_owned_by_you"):
        if reference is None or getattr(obj, "owner_id", None) == reference.controller_id:
            return False
    if filt.get("owned_by_you"):
        # RULE 108.3: ownership is independent of control; resolving
        # abilities use their frozen controller even if their source moves.
        owner = controller_id if controller_id is not None else getattr(reference, "controller_id", None)
        if owner is None or getattr(obj, "owner_id", None) != owner:
            return False
    # "a **kicked** spell" (RULE 702.33b) — `GameObject.kicker_count`, set at
    # cast time and left on the object.
    if filt.get("kicked") and not getattr(obj, "kicker_count", 0):
        return False
    return True


def _has_subtype(obj: "GameObject", subtype: str) -> bool:
    # RULE 205.3/613.4a/613.5 + changeling — one authority for the whole
    # engine, so "can't be blocked by Walls" sees exactly the same subtypes a
    # Wall-scoped anthem does. Function-scoped import: `continuous` reaches
    # back into `effects`, which reads this module, so a top-level import
    # here would close a cycle.
    from .continuous import has_subtype

    return has_subtype(obj, subtype)


def combat_restrictions(obj: "GameObject", kind: str) -> list["dict[str, Any]"]:
    """The ``kind`` entries of ``obj``'s combat restrictions — the standing
    ones re-derived every `continuous.recompute` pass *and* any granted
    "until end of turn" by a resolving effect (`GameObject.
    temp_combat_restrictions`), which read identically here."""
    entries = list(getattr(obj, "combat_restrictions", None) or [])
    entries += list(getattr(obj, "temp_combat_restrictions", None) or [])
    return [
        entry for entry in entries
        if entry.get("kind") == kind and kind in COMBAT_RESTRICTIONS
    ]


def goaders(obj: "GameObject") -> set[str]:
    """RULE 701.15b: every player who currently has ``obj`` goaded.

    Three sources, read as one set the same way `combat_restrictions` above
    unions its standing and until-end-of-turn halves: `GameObject.goaded_by`
    (the resolve-time designation from "Goad target creature", expiring at
    the goader's next turn per 701.15a), `goaded_permanently` (the same
    designation from a "…goaded for the rest of the game" clause, which the
    turn-begin sweep never touches) and `_goaded_by_static` (re-derived
    every `continuous.recompute` from a standing "…is goaded" static, so it
    vanishes with its Aura). RULE 701.15c/d fall out of it being a set:
    several goaders each add a requirement, the same one twice adds nothing.
    """
    return (
        set(getattr(obj, "goaded_by", None) or set())
        | set(getattr(obj, "goaded_permanently", None) or set())
        | set(getattr(obj, "_goaded_by_static", None) or set())
    )


def is_goaded(obj: "GameObject") -> bool:
    """Whether ``obj`` is goaded by anyone (RULE 701.15b)."""
    return bool(goaders(obj))


def is_suspected(obj: "GameObject") -> bool:
    """RULE 701.60a: whether ``obj`` carries the **suspected** designation.

    A plain `GameObject.is_suspected` flag (`RulesEngine.suspect` sets it,
    `RemoveSuspectedEffect` clears it), not a keyword and not read from the
    layer engine — its two rules consequences (RULE 701.60b: menace, and
    can't block) are applied by `has_menace` and `combat_mixin._can_block`
    consulting this directly, mirroring how `is_goaded` feeds the
    combat-requirement checks.
    """
    return bool(getattr(obj, "is_suspected", False))


def is_detained(obj: "GameObject") -> bool:
    """RULE 701.35b: whether ``obj`` is currently **detained** by anyone.

    Reads `GameObject.detained_by` (a set of detaining players, expiring at
    each detainer's next turn — `GameEngine.begin_turn`). Its three
    consequences — can't attack, can't block, activated abilities can't be
    activated — are applied by `_can_attack` / `can_block` / `can_activate`
    consulting this, the same way `is_goaded` feeds the combat-requirement
    checks and `is_suspected` feeds the menace/can't-block ones.
    """
    return bool(getattr(obj, "detained_by", None))


def blocker_allowed(
    attacker: "GameObject", blocker: "GameObject", state: "Optional[GameState]" = None
) -> bool:
    """RULE 509.1b: whether a *qualified* blocking restriction on ``attacker``
    rules ``blocker`` out — "can't be blocked by creatures with power 3 or
    greater" (a forbidden set) or "can't be blocked except by Walls" (a
    permitted set). The parameterized sibling of `can_block` above, kept
    separate because it reads `GameObject.combat_restrictions` rather than
    the keyword union. ``state`` is only needed by a
    ``power_lt_count_selector`` filter (Kraken of the Straits-shaped); every
    other filter kind ignores it.
    """
    for entry in combat_restrictions(attacker, "cant_be_blocked_by"):
        if entry.get("blocker_controller_not") == blocker.controller_id:
            continue
        if matches_object_filter(blocker, entry.get("filter"), reference=attacker, state=state):
            return False
    for entry in combat_restrictions(attacker, "only_blocked_by"):
        if not matches_object_filter(blocker, entry.get("filter"), reference=attacker, state=state):
            return False
    return True


def blocker_may_block(blocker: "GameObject", attacker: "GameObject") -> bool:
    """RULE 509.1a: whether a qualified restriction printed on ``blocker``
    itself rules out blocking ``attacker`` — "~ can block only creatures with
    flying" (a permitted set) or "~ can't block creatures with power 3 or
    greater" (a forbidden one).

    The mirror image of `blocker_allowed` above, which reads the restrictions
    on the *attacker*; both are consulted by `GameEngine.can_block`.
    """
    for entry in combat_restrictions(blocker, "can_block_only"):
        if not matches_object_filter(attacker, entry.get("filter"), reference=blocker):
            return False
    for entry in combat_restrictions(blocker, "cant_block_filtered"):
        # PAR-290: "enchanted creature can't block creatures you control" -- the bar covers only attackers controlled
        # by the static's own controller, stamped at recompute (RULE 509.1a).
        scoped_to = entry.get("attacker_controller_id")
        if scoped_to is not None and attacker.controller_id != scoped_to:
            continue
        if matches_object_filter(attacker, entry.get("filter"), reference=blocker):
            return False
    for entry in combat_restrictions(blocker, "cant_block_self_filtered"):
        if matches_object_filter(blocker, entry.get("filter")):
            return False
    return True


def _restriction_cost(state: "GameState", obj: "GameObject", entry: dict[str, Any]) -> int:
    """The generic mana an ``attack_cost``/``block_cost`` entry charges for ``obj``: a flat ``amount``, or ``amount``
    times the counters of ``amount_per_counter`` on it ("{1} for each +1/+1 counter on it"), or times a count selector
    read for the static's own controller ("{1} for each card in your hand", RULE 508.1g)."""
    from .continuous import count_selector  # function-scoped: continuous imports this module

    base = int(entry.get("amount", 0))
    kind = entry.get("amount_per_counter")
    if kind:
        return base * int((getattr(obj, "counters", None) or {}).get(str(kind), 0))
    selector = entry.get("amount_count_selector")
    if selector:
        return base * count_selector(state, entry.get("selector_controller_id"), str(selector), obj)
    return base


def has_combat_companions(obj: "GameObject", group: list["GameObject"], verb: str) -> bool:
    if len(group) < 2 and combat_restrictions(obj, f"cant_{verb}_alone"):
        return False
    return all(
        sum(other is not obj and matches_object_filter(other, entry["filter"], reference=obj)
            for other in group) >= entry["count"]
        for entry in combat_restrictions(obj, f"companion_{verb}")
    )


def validate_combat_companions(declared: list["GameObject"], verb: str) -> None:
    # RULE 508.1c / 509.1b: the other creatures must be in this declaration.
    for obj in declared:
        if combat_restrictions(obj, f"companion_{verb}") and not has_combat_companions(obj, declared, verb):
            raise ValueError(f"{obj.name} needs more eligible creatures to {verb}")


def can_join_combat_group(obj: "GameObject", candidates: list["GameObject"], verb: str) -> bool:
    # RULE 508.1d / 509.1c: a creature can satisfy a requirement only alongside
    # companions that themselves can be declared in the same group.
    while obj in candidates:
        qualified = [candidate for candidate in candidates if has_combat_companions(candidate, candidates, verb)]
        if len(qualified) == len(candidates):
            return True
        candidates = qualified
    return False


def block_cost_applies(state, blocker, attacker, entry) -> bool:
    return (
        ("attacker_controller_id" not in entry or attacker.controller_id == entry["attacker_controller_id"])
        and matches_object_filter(attacker, entry.get("filter"), reference=blocker, state=state)
    )


def attack_cost_for(state: "GameState", attacker: "GameObject") -> int:
    """RULE 508.1g: the generic mana its own controller must pay for ``attacker`` to be declared (0 for none)."""
    return sum(_restriction_cost(state, attacker, e) for e in combat_restrictions(attacker, "attack_cost"))


def block_cost_for(state: "GameState", blocker: "GameObject", attacker: "GameObject") -> int:
    """RULE 509.1c: the generic mana ``blocker``'s controller must pay for it to be declared blocking ``attacker``."""
    return sum(
        _restriction_cost(state, blocker, e)
        for e in combat_restrictions(blocker, "block_cost")
        if block_cost_applies(state, blocker, attacker, e)
    )


def block_life_cost_for(state: "GameState", blocker: "GameObject", attacker: "GameObject") -> int:
    return sum(entry["count"] for entry in combat_restrictions(blocker, "block_cost")
               if entry.get("payment") == "life" and block_cost_applies(state, blocker, attacker, entry))


def min_blockers(obj: "GameObject") -> int:
    """How many creatures must block ``obj`` for the block to be legal.

    2 for a menacing attacker (RULE 702.111b: "can't be blocked except by two
    or more creatures"), otherwise 1 — and the same clause printed in full on
    a card without the keyword ("~ can't be blocked except by three or more
    creatures", Kraken of the Straits-shaped) raises it further via a
    ``min_blockers`` combat restriction. The largest requirement wins.
    """
    floor = 2 if has_menace(obj) else 1
    for entry in combat_restrictions(obj, "min_blockers"):
        floor = max(floor, int(entry.get("count", 2)))
    return floor


def max_blockers(obj: "GameObject") -> "Optional[int]":
    """How many creatures may block ``obj`` at most (RULE 509.1b, "~ can't be
    blocked by more than one creature" — Bristling Boar-shaped), or ``None``
    for no cap. The smallest cap in play wins.
    """
    caps = [int(e.get("count", 1)) for e in combat_restrictions(obj, "max_blockers")]
    return min(caps) if caps else None


# -- Multi-block permissions (RULE 509.1b) -----------------------------------
#
# "~ can block an additional creature each combat."/"~ can block any number of
# creatures." widen a blocker's own capacity rather than narrow anything, but
# ride the same ``combat_restriction`` param-dict plumbing above since neither
# is a RULE 613 characteristic either. `blocking`/`additional_blocking` on
# `GameObject` hold, respectively, the first and every *subsequent* attacker a
# blocker is assigned to — a plain blocker only ever populates the first.


def _was_in_a_block_this_turn(state: "GameState", obj: "GameObject") -> bool:
    """RULE 509.1a/506.3: whether ``obj`` blocked a creature, or was blocked, at any point this turn.

    Read off the turn's event log (`BLOCKS` names the blocker, `BECOMES_BLOCKED` the attacker), keyed by
    zone incarnation so a permanent that left and re-entered is a new object (RULE 400.7).
    """
    for event in state.events_this_turn():
        if event.get("instance_id") != obj.instance_id:
            continue
        if event.type == "BLOCKS" and event.get("instance_zone_incarnation") == obj.zone_incarnation:
            return True
        if event.type == "BECOMES_BLOCKED" and event.get("instance_zone_incarnation") == obj.zone_incarnation:
            return True
    return False


def _blocked_attacker_this_turn(state: "GameState", blocker: "GameObject", attacker: "GameObject") -> bool:
    """RULE 509.1a: whether ``blocker`` was declared as a blocker of ``attacker`` at any point this turn."""
    for event in state.events_this_turn():
        if (
            event.type == "BLOCKS"
            and event.get("instance_id") == blocker.instance_id
            and event.get("instance_zone_incarnation") == blocker.zone_incarnation
            and attacker.instance_id in (event.get("related_ids") or ())
            and (event.get("related_incarnations") or {}).get(attacker.instance_id) == attacker.zone_incarnation
        ):
            return True
    return False


def blocking_attacker_ids(blocker: "GameObject") -> list[int]:
    """Every attacker ``blocker`` is currently blocking, in assignment order."""
    ids: list[int] = []
    if blocker.blocking is not None:
        ids.append(blocker.blocking)
    ids.extend(getattr(blocker, "additional_blocking", None) or [])
    return ids


def blocks_used(blocker: "GameObject") -> int:
    return len(blocking_attacker_ids(blocker))


def max_blocks_for(blocker: "GameObject") -> "Optional[int]":
    """How many attackers ``blocker`` may be assigned to block at once — 1 for
    an ordinary creature, higher (or unbounded) under a multi-block grant.
    ``None`` means no cap at all ("~ can block any number of creatures.",
    which wins outright over any stacked "additional creature" count).
    """
    if combat_restrictions(blocker, "unlimited_blocks"):
        return None
    extra = sum(int(e.get("count", 1)) for e in combat_restrictions(blocker, "extra_blocks"))
    return 1 + extra


def has_block_capacity(blocker: "GameObject") -> bool:
    """Whether ``blocker`` has room to be assigned to block one more attacker —
    the generalized sibling of the old bare ``blocker.blocking is None`` check,
    now that a multi-block grant can raise (or remove) the cap."""
    cap = max_blocks_for(blocker)
    return cap is None or blocks_used(blocker) < cap


#: The protection quality `continuous._protection_qualities` writes for "protection from the chosen card name".
_NAME_QUALITY_PREFIX = "name:"


def _quality_matches_type(quality: str, card: "Card") -> bool:
    """Whether a non-colour protection ``quality`` describes ``card``'s type.

    Handles the named-card-type qualities (`_CARD_TYPE_PROTECTIONS`, e.g.
    "protection from artifacts") and creature-type qualities ("protection
    from Dragons"/"Zombies"), matched against the subtypes after the type
    line's em dash with the quality's trailing plural "s" stripped.
    """
    attr = _CARD_TYPE_PROTECTIONS.get(quality)
    if attr is not None:
        return bool(getattr(card, attr, False))
    if quality in {"kindred", "conspiracy", "dungeon", "phenomenon", "plane", "scheme", "vanguard"}:
        return quality in card.type_line.lower().partition("—")[0].split()
    if quality.startswith(_NAME_QUALITY_PREFIX):
        # "protection from the chosen card name" (Runed Halo, MEC-134): the source answers to that name (RULE 201.2).
        return name_matches(card.name, quality[len(_NAME_QUALITY_PREFIX):])
    if quality.startswith("mv:"):
        # "protection from each mana value among artifacts you control" (Rebbec) — the source's printed mana value.
        return quality[3:].isdigit() and int(getattr(card, "converted_mana_cost", 0) or 0) == int(quality[3:])
    # §9 rule 3: a creature-type quality resolves through the subtype vocabulary ("elves" -> Elf, "wolves" -> Wolf),
    # never by stripping a trailing "s" off the word.
    from ..parser.oracle.subtype_forms import negated_creature_quality_types, subtype_set  # function-scoped: the parser vocabulary is a leaf

    excluded = negated_creature_quality_types(quality)
    if excluded is not None:
        # RULE 702.16a: "protection from non-Human creatures" -- a creature source that has none of the named types.
        if not getattr(card, "is_creature", False):
            return False
        _, _, own_types = card.type_line.lower().partition("—")
        return not any(sub in own_types.split() for sub in excluded)

    wanted = subtype_set(quality)
    if not wanted:
        return False
    _, _, subtype_text = card.type_line.lower().partition("—")
    return any(sub in subtype_text.split() for sub in wanted)


def is_protected_from(
    obj: "GameObject", source: "GameObject", *, source_controller_id: str | None = None,
) -> bool:
    """Whether ``obj`` has protection that applies to ``source`` (RULE 702.16).

    Protection means ``source`` can't damage, enchant/equip/fortify, block
    (as a blocker of an attacker with this protection), or target ``obj`` —
    the "DEBT" rule; callers apply this predicate at each of those points.
    Covers a colour ``source`` shares, "creatures", named card types
    ("artifacts", "planeswalkers", …), creature types ("Dragons"), "all
    colors" (any coloured source), and "everything". Colour is read from the
    source's colour identity — the model's available proxy for a permanent's
    colour (RULE 105); good enough for the common mono/gold creatures, and it
    fails safe (no protection) when unknown. Reads ``obj.effective_oracle_
    text`` rather than ``obj.card.oracle_text`` directly, so a layer-3
    "text_change" static ability (RULE 612, e.g. Artificial Evolution's
    "protection from red" → "protection from blue") is honoured.
    """
    # Printed (+ layer-3-substituted) protections, plus any granted "until end
    # of turn" (Mother/Giver of Runes — `temp_protections`, RULE 702.16 as a
    # resolve-time grant rather than printed text), plus any *standing*
    # layer-6 grant (`granted_protections` — Hungry Lynx's "Cats you control
    # have protection from Rats", Flickering Ward's "Enchanted creature has
    # protection from the chosen color"; re-derived every `continuous.
    # recompute` pass, so it stops applying on its own when its source goes).
    # RULE 613.1f / 702.16: a permanent that lost all abilities has no printed protection (a grant that came after the loss
    # is `granted_protections`, which `continuous.recompute` keeps); one that lost "protection" (Shay Cormac) has none at all.
    if "protection" in {_normalize(str(k)) for k in
                        (*getattr(obj, "removed_keywords", ()), *getattr(obj, "temp_removed_keywords", ()))}:
        return False
    printed_quals = (frozenset() if getattr(obj, "loses_all_abilities", False)
                     else protections_of_text(obj.effective_oracle_text))
    quals = (
        printed_quals
        | frozenset(getattr(obj, "temp_protections", None) or set())
        | frozenset(getattr(obj, "granted_protections", None) or set())
    )
    if "each of your opponents" in quals:
        # RULE 702.16k: targeting uses the controller of the spell/ability.
        # For other sources, consult their controller or owner if uncontrolled.
        player_id = source_controller_id
        if player_id is None:
            zone = getattr(source, "zone", None)
            player_id = (getattr(source, "controller_id", None)
                         if zone is None or zone in ("battlefield", "stack")
                         else getattr(source, "owner_id", None))
        if player_id is not None and player_id != obj.controller_id:
            return True
    return protection_qualities_cover(quals, source)


#: The protection quality `protections_of_text` yields for "protection from Ring-bearers" (RULE 701.54).
RING_BEARER_QUALITY = "ring-bearers"


def protection_qualities_cover(quals: "frozenset[str] | set[str]", source: "GameObject") -> bool:
    """Whether any protection quality in ``quals`` (RULE 702.16) describes ``source`` — `is_protected_from`'s matching,
    split out so a *player's* protection (Serra's Emissary's "You … have protection from the chosen card type"), which
    lives on a standing static rather than on the player's own text, is judged by the very same rules."""
    if not quals:
        return False
    if "everything" in quals:
        return True
    # Effective colour (a layer-5 colour-changing effect if any, else the
    # printed identity) — the model's colour proxy (RULE 105).
    source_colors = set(getattr(source, "colors", None) or set())
    if "creatures" in quals and getattr(source, "is_creature", False):
        return True
    if "all_colors" in quals and source_colors:
        return True
    # RULE 105.2c / 702.16: "protection from multicolored" / "monocolored" is judged by how many colours the source has.
    if "multicolored" in quals and len(source_colors) >= 2:
        return True
    if "monocolored" in quals and len(source_colors) == 1:
        return True
    # "Protection from colorless" (Giver of Runes) — a source with no colours.
    if "colorless" in quals and not source_colors:
        return True
    # RULE 701.54 / 702.16: "protection from Ring-bearers" -- the source is a player's current Ring-bearer.
    if RING_BEARER_QUALITY in quals and getattr(source, "is_ring_bearer", False):
        return True
    if quals & source_colors:
        return True
    source_card = getattr(source, "card", None)
    if source_card is not None:
        other_quals = quals - set(_COLOUR_WORDS.values()) - {"creatures", "all_colors", "everything", RING_BEARER_QUALITY}
        # RULE 202.3/702.16: current mana value includes X on the stack and DFC/Room rules.
        if any(q.startswith("mv:") and q[3:].isdigit() and source.mana_value == int(q[3:])
               for q in other_quals):
            return True
        for quality in other_quals:
            bound = _PROTECTION_MV_RE.match(quality)
            if bound is not None:
                value = int(bound[1])
                if source.mana_value <= value if bound[2] == "less" else source.mana_value >= value:
                    return True
        if any(_quality_matches_type(q, source_card) for q in other_quals if not q.startswith("mv:")):
            return True
    return False


def _landwalk_slugs(obj: "GameObject", own_lands: "Iterable[GameObject]" = ()) -> set[str]:
    """Every ``<type>walk`` keyword slug on ``obj``, from all its sources.

    Unions the card's Scryfall ``keywords`` list, a ``<type>walk`` clause in
    its oracle text, and any landwalk docked onto the object by the parser
    (`intrinsic_keywords`) or granted by a layer-6 static ability
    (`granted_keywords`). Landwalk is parametric (the land type is the
    parameter), so — unlike the flat combat keywords — it is tracked by the
    specific variant slug (``"islandwalk"``) rather than a bare flag.

    The oracle-text scan reads ``obj.effective_oracle_text`` rather than
    ``obj.card.oracle_text`` directly — the same RULE 612/layer-3 treatment
    `is_protected_from`'s `protections_of_text` call already gets, so a
    layer-3 "text_change" static ability (Artificial Evolution's "Islandwalk"
    → "Swampwalk"-shaped word substitution) is honoured here too, not just
    for protection.
    """
    slugs = {kw for kw in _obj_keywords(obj) if kw.endswith("walk")}
    if not obj.loses_all_abilities:
        for kw in getattr(obj.card, "keywords", None) or []:
            slug = _normalize(str(kw))
            if slug.endswith("walk"):
                slugs.add(slug)
        text = (getattr(obj, "effective_oracle_text", "") or "").lower()
        text_slugs = {_normalize(match.group(0)) for match in re.finditer(
            r"\b(?:(?:nonbasic|legendary|snow|basic)\s+)?[a-z]+walk\b", text)}
        if getattr(obj, "_derived_oracle_text", None) is not None:
            # RULE 612.2: a layer-3 text change rewrote the printed text, so a printed landwalk keyword (the card's
            # keyword list, the parser's flag) that the new text no longer says is gone; a layer-6 grant is not text
            # and stays (Mind Bend's ruling: it only changes what is printed).
            granted = {_normalize(str(kw)) for kw in getattr(obj, "granted_keywords", None) or ()}
            slugs = {slug for slug in slugs if slug in granted or slug in text_slugs}
        slugs |= text_slugs
        # RULE 702.14 / 305.6: "for each basic land type among lands you control, ~ has landwalk of that type"
        # (Magnigoth Treefolk) -- a standing grant whose qualities are read off the controller's lands right now.
        if combat_restrictions(obj, "landwalk_of_controlled_types"):
            for land in own_lands:
                slugs |= {subtype + LANDWALK_SUFFIX for subtype in LAND_SUBTYPES if land.has_subtype(subtype)}
        # RULE 702.14 + 613.1f: landwalk of a type a player chose (the type is stored on the choosing object, see
        # `source_relative_filter.resolve_source_relative_entry`); the optional supertype makes it "snow landwalk".
        for entry in combat_restrictions(obj, "landwalk_granted"):
            land_type = str(entry.get("landwalk") or "").strip().lower()
            if not land_type or land_type.startswith("$"):
                continue  # nothing was chosen (yet): no ability, never "every land"
            supertype = str((entry.get("filter") or {}).get("supertype") or "").lower()
            slugs.add(_normalize(supertype + land_type + LANDWALK_SUFFIX))
    # RULE 613.7 / 702.14: "loses all landwalk abilities" (Hammerheim) or the loss of one named landwalk. A keyword
    # removal names slugs, so it is read here for the parametric family too (the printed text and keyword list are
    # re-read above and would otherwise resurrect what layer 6 removed). Layer 6 already dropped the grants that
    # preceded a permanent removal, so `granted_keywords` is exactly the grants that survive it (RULE 613.7).
    def folded(items) -> set[str]:
        return {_normalize(str(kw)).replace("_", "") for kw in items or ()}

    removed = folded(getattr(obj, "removed_keywords", None))
    temp_removed = folded(getattr(obj, "temp_removed_keywords", None))
    slugs = {slug.replace("_", "") for slug in slugs}
    if LANDWALK_FAMILY in temp_removed:
        return set()  # an until-end-of-turn loss takes every landwalk ability, whatever its source
    survivors = {slug for slug in folded(getattr(obj, "granted_keywords", None)) if slug.endswith(LANDWALK_SUFFIX)}
    if LANDWALK_FAMILY in removed:
        removed = removed | slugs
    return ((slugs - removed) | survivors) - temp_removed


def landwalk_subtypes(obj: "GameObject", own_lands: "Iterable[GameObject]" = ()) -> frozenset[str]:
    """The basic land types ``obj`` has landwalk of (RULE 702.14), e.g. ``{"island"}``."""
    subs = {
        slug[:-4]
        for slug in _landwalk_slugs(obj, own_lands)
        if len(slug) > 4 and slug[:-4] in LAND_SUBTYPES
    }
    return frozenset(subs)


def unblockable_by_landwalk(
    attacker: "GameObject", defending_lands: "list[GameObject]", ignored: Optional[frozenset[str]] = frozenset(),
    attacker_lands: "Iterable[GameObject]" = (),
) -> bool:
    """Whether ``attacker``'s landwalk makes it unblockable this combat (RULE 702.14b).

    True when the attacker has ``<type>walk`` and the defending player controls
    at least one land of that type — then no creature that player controls may
    block it (checked by the engine, which supplies the defender's lands).
    """
    if ignored is None:
        return False  # every landwalk ability is ignored (Staff of the Ages)
    slugs = _landwalk_slugs(attacker, attacker_lands)
    for slug in slugs - {LANDWALK_FAMILY} - ignored:
        quality = slug[:-len("walk")]
        for land in defending_lands:
            remaining = quality
            permitted = True
            for qualifier in ("nonbasic", "legendary", "snow", "basic"):
                if remaining.startswith(qualifier):
                    permitted = not land.has_supertype("basic") if qualifier == "nonbasic" else land.has_supertype(qualifier)
                    remaining = remaining[len(qualifier):]
                    break
            if permitted and (remaining == "land" or land.has_subtype(remaining)):
                return True
    return False


def ignored_landwalk_slugs(battlefield: "list[GameObject]") -> Optional[frozenset[str]]:
    """RULE 702.14b / 509.1b: the landwalk keyword slugs a permanent in ``battlefield`` says its bearers "can be blocked as
    though they didn't have" (Deadfall's ``forestwalk``); ``None`` when one covers every landwalk ability (Staff of the Ages)."""
    slugs: set[str] = set()
    for perm in battlefield:
        for entry in combat_restrictions(perm, "landwalk_ignored"):
            if not entry.get("landwalk"):
                return None
            slugs.add(str(entry["landwalk"]))
    return frozenset(slugs)


def keyword_bars_blocking(blocker: "GameObject") -> bool:
    """Whether a printed or granted keyword stops ``blocker`` from blocking at all: RULE 702.147a Decayed ("This creature
    can't block") and RULE 702.98a Unleash ("can't block as long as it has a +1/+1 counter on it")."""
    return has(blocker, "decayed") or (has(blocker, "unleash") and blocker.counters.get("+1/+1", 0) > 0)


def can_block(attacker: "GameObject", blocker: "GameObject") -> bool:
    """Whether ``blocker`` is *able* to block ``attacker`` on evasion grounds.

    The keyword half of RULE 509.1b, on top of the engine's tap/control
    checks:

    * flying (702.9b): a creature with flying can be blocked only by a
      creature with flying or reach;
    * protection (702.16e): an attacker with protection from the blocker's
      quality can't be blocked by it;
    * shadow (702.28b/c), fear (702.36b), intimidate (702.13b), skulk
      (702.118b), horsemanship (702.31b): the RULE 509.1b evasion family
      that reads the blocker's own characteristics (PAR-22, MEC-87).

    Menace is a *group* requirement (needs 2+ blockers) and so is enforced
    where the whole block is known, not here — see `min_blockers`.
    """
    # RULE 702.147a: Decayed prohibits blocking, regardless of evasion.
    if has(blocker, "decayed"):
        return False
    if has_flying(attacker) and not (has_flying(blocker) or has_reach(blocker)):
        return False
    if is_protected_from(attacker, blocker):
        return False
    # RULE 702.28b/c Shadow — runs both ways: a shadow creature is blocked
    # only by shadow, and a non-shadow creature can't block one with shadow.
    if has_shadow(attacker) != has_shadow(blocker) and not (
        has_shadow(attacker) and combat_restrictions(blocker, "blocks_shadow_as_though_shadow")
    ):
        return False
    # RULE 702.36b Fear — blocked only by artifact and/or black creatures.
    if has_fear(attacker) and not (
        _is_artifact(blocker) or "B" in _obj_colours(blocker)
    ):
        return False
    # RULE 702.13b Intimidate — blocked only by artifact creatures and/or
    # creatures that share a colour with the attacker.
    if has_intimidate(attacker) and not (
        _is_artifact(blocker) or (_obj_colours(blocker) & _obj_colours(attacker))
    ):
        return False
    # RULE 702.118b Skulk — can't be blocked by creatures with greater power.
    if has_skulk(attacker) and (blocker.power or 0) > (attacker.power or 0):
        return False
    # RULE 702.31b Horsemanship — one-directional: blocked only by
    # creatures that themselves have horsemanship.
    if has_horsemanship(attacker) and not has_horsemanship(blocker):
        return False
    return True


def lethal_damage(target: "GameObject", source: Optional["GameObject"]) -> int:
    """Damage from ``source`` that is lethal to ``target`` right now.

    Its remaining toughness normally; but any nonzero amount from a deathtouch
    source is lethal (RULE 702.2b / 510.1c-d "lethal damage" accounts for
    deathtouch), so trample only has to assign 1 past a deathtouch block.
    """
    remaining = max(0, (target.toughness or 0) - target.damage_marked)
    if source is not None and has_deathtouch(source):
        return min(1, remaining) if remaining > 0 else 0
    return remaining


def display_keywords(
    card: "Card",
    granted: "Optional[set[str]]" = None,
    removed: "Optional[set[str]]" = None,
    granted_protections: "Optional[set[str]]" = None,
) -> list[str]:
    """Human-facing keyword labels for the UI, e.g. ``["Flying", "Trample"]``.

    Ordered for a stable badge row; ``granted`` adds keyword slugs handed to
    the object by a layer-6 static ability (RULE 613.7f); ``removed``
    subtracts any a "loses <keyword>" static ability stripped (same layer,
    Colossus Hammer-shaped), mirroring `_obj_keywords`' precedence. "protection"
    is expanded to what it is from ("Protection: red") — printed qualities
    plus ``granted_protections``, a layer-6 *standing* protection grant
    (Hungry Lynx-shaped), which also puts the badge on a permanent whose
    printed text says nothing about protection at all. Reads the same
    recognition the engine uses so the board shows exactly what combat honours.
    """
    labels = {
        "flying": "Flying",
        "reach": "Reach",
        "first_strike": "First Strike",
        "double_strike": "Double Strike",
        "deathtouch": "Deathtouch",
        "trample": "Trample",
        "trample_over_planeswalkers": "Trample over planeswalkers",
        "vigilance": "Vigilance",
        "lifelink": "Lifelink",
        "menace": "Menace",
        "defender": "Defender",
        "haste": "Haste",
        "indestructible": "Indestructible",
        # RULE 509.1b / 702.11b evasion & targeting keywords the engine now
        # enforces (PAR-22) — worth a badge so the board shows what combat
        # and targeting will honour.
        "shroud": "Shroud",
        "hexproof": "Hexproof",
        "fear": "Fear",
        "intimidate": "Intimidate",
        "skulk": "Skulk",
        "shadow": "Shadow",
        "horsemanship": "Horsemanship",
        "banding": "Banding",
    }
    kws = (keywords_of(card) | frozenset(granted or set())) - frozenset(removed or set())
    out = [label for slug, label in labels.items() if slug in kws]
    standing = frozenset(granted_protections or set())
    if "protection" in kws or standing:
        quals = sorted(protections_of(card) | standing)
        out.append("Protection: " + ", ".join(quals) if quals else "Protection")
    return out
