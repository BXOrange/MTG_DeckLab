"""Parse a permanent's mana abilities (RULE 605), incl. dual-land choice.

Reference: docs/requirements/02_MVP_USECASES_REVISED.md R2.6 (Mana System).

A basic Forest taps for exactly `{G}`. A dual land ("{T}: Add {W} or
{U}.") taps for `{W}` *or* `{U}` — the player chooses one, they do NOT
get both (the bug this fixes: the old `_land_mana` added every colour a
land could make). So a card's tap-for-mana ability is modeled as a list
of mutually-exclusive *production options*, each a `{colour: count}`
dict; tapping picks one (index 0 when there's only one, so basics need no
prompt).

Beyond the printed options, a mana ability carries its own **cost**
(RULE 602.1) — almost always just `{T}`, but not always: Selvala, Heart of
the Wilds also charges `{G}`; Gnarlroot Trapper charges a life payment;
Birchlore Rangers/Heritage Druid tap *other* Elves instead of tapping
themselves at all. `parse_mana_abilities`/`mana_abilities_for` expose that
cost (an `ActivationCost`, `game/costs.py`) alongside the production
options so the engine actually charges it (`GameEngine.tap_for_mana`),
rather than assuming every mana ability's only cost is tapping its source.

Some mana abilities produce a *variable* amount — "Add {G} for each Elf you
control" (Elvish Archdruid), "equal to this creature's power" (Viridian
Joiner) — resolved against the battlefield at activation time
(`resolve_options`, given an optional `state`); with no `state` (a bare
`Card`/`GameObject` query, or a test not wired to a live game) the variable
count conservatively resolves to 1, same as the pre-existing (unscaled)
behaviour.

Parsing is intentionally simple — it covers basics, guildgates/duals,
tri-lands, "add one mana of any colour", "any combination of colours",
multi-pip lands (`{C}{C}`), the "for each"/"equal to ... power"
variable-amount family, and per-line activation costs, so a **filter
land**'s ``{B/G}, {T}: Add {B}{B}, {B}{G}, or {G}{G}.`` parses fully (a
`{B/G}` cost + three production options) — it approximates only the
genuinely bespoke long tail rather than modeling every printed ability.
The auto-tap planner treats a filter as a net-positive converter
(`game/mana_potential.py`). RULE 605.1a excludes any
ability that requires a target from being a mana ability at all (Deathrite Shaman's
graveyard-exile abilities produce mana but target, so they're deliberately
never offered here — they belong on the stack like any other activated
ability, not through this fast no-stack path) — see `docs/implementation-state/BACKLOG.md`
for what's still open.

A "Exile this card from your hand: Add …" mana ability (Elvish/Simian
Spirit Guide) is never a *battlefield* one — `parse_mana_abilities`
excludes it, and its hand-zone counterpart `hand_mana_abilities`/
`hand_mana_abilities_for` picks it up instead
(`GameEngine.activate_hand_mana_ability`).

RULE 605.3a **mana spend restrictions** ("Spend this mana only to cast a
creature spell.") tag a `ManaAbility` with a ``restriction`` dict (see
`_parse_restriction`) recognizing the observed real-card shapes: casting a
creature/legendary/instant-or-sorcery/named-creature-type spell, casting
your commander, or paying a cost that itself contains ``{X}`` — several of
these also cover "... or activate an ability of a <same-type> source"
(Castle Garenbrig, Primal Beyond). A "spend this mana only" clause outside
that vocabulary (a land's own "of the chosen type"/"of that color", or a
mana-value-threshold clause) is left unrestricted — fail-soft like every
other unrecognized shape in this file, not a regression since the mana
still wasn't restriction-checked before this existed either. `ManaPool`
(`models/mana_pool.py`) itself stays ignorant of what a restriction
*means* — `restriction_predicate_for_cast`/`restriction_predicate_for_
activation` below build the actual predicate `ManaPool.can_pay`/`pay`
evaluate it with, from a spell/ability-source's printed characteristics.

"Add N mana **in any combination of colours**" (Flamebraider/Gwenna/
Smokebraider's fixed N=2, Selvala's variable N = the greatest power among
creatures you control) is a genuinely different shape from "any one
colour" above — the payer *splits* the total across colours instead of
picking a single colour repeated N times (`ManaAbility.any_combination`,
`validate_color_split`, `GameEngine.tap_for_mana`'s ``color_split``
parameter).
"""

from __future__ import annotations

import re
from itertools import combinations
from dataclasses import dataclass, field, replace as dataclass_replace
from typing import Any, Callable, Iterable, Optional

from ..parser.oracle.catalogue.count_phrase import parse_amount_phrase
from ..parser.oracle.catalogue.levels import LEVEL_TIER_RE
from ..parser.oracle.mana_riders import (
    COUNT_WORDS,
    SELF_COUNTER_X_COST_RE,
    TWO_DISTINCT_MANA_RE,
    X_COUNTER_MANA_RE,
    NONARTIFACT_CAST_BAN_KIND,
    NO_GENERIC_PIPS_KIND,
    INSTEAD_SAME_TYPE_RE,
    each_player_loses_life_rider,
    opponents_life_rider,
    PLAYER_COUNTER_RIDER_RE,
    SOURCE_COUNTER_RIDER_RE,
    _MANA_ACTIVATION_LIMIT_RE,
    _SELF_DAMAGE_RE,
    _SELF_DAMAGE_UNLESS_SUBTYPE_RE,
    _SELF_RAD_COUNTERS_RE,
    SKIP_NEXT_UNTAP_RIDER_RE,
    delayed_draw_rider,
    draw_rider,
    exhaustion_sacrifice_rider,
    instead_production_clause,
    instead_rider,
    life_rider,
    mana_condition_dict,
    split_sentences,
    counter_mana_riders as _counter_mana_riders,
    count_token_value as _rad_count_of,
    parse_restriction as _parse_oracle_restriction,
    ABILITY_ONLY_KIND,
    ANY_SPELL_KIND,
    COLORLESS_WORD,
    SPELL_FROM_ZONE_KIND,
    TYPE_LIST_SPELL_KIND,
    X_SPELL_KIND,
    normalized_condition,
)
from ..parser.oracle.normalize import strip_reminder_text
from . import continuous, static_conditions
from ..models.cards.card_colors import effective_colors
from .costs import REMOVE_COUNTERS_X, ActivationCost, parse_activation_cost

#: A granted mana ability's ``color_selector`` for "any of this creature's colors" (Katilda, Dawnhart Prime): the grantee's own colours.
OWN_COLORS_SELECTOR = "own_colors"

#: Colours the five basic lands produce, by their basic land *type*.
BASIC_LAND_MANA = {
    "Plains": "W",
    "Island": "U",
    "Swamp": "B",
    "Mountain": "R",
    "Forest": "G",
}

#: The text inside an "Add …." clause (up to the sentence's period).
#: A clause printed without its closing period ("{T}: Add {C}" on Artist Alley, a line whose next line is a sentence of
#: its own) ends at the end of the line instead.
_ADD_CLAUSE_RE = re.compile(r"Add ([^.]*)(?:\.|$)")
#: "For each color among permanents you control, add one mana of that
#: color." (ENG-27, Bloom Tender) — a deterministic *aggregate* production,
#: not a player choice at all: tapping always makes one mana of *every*
#: colour currently present among the controller's permanents, together,
#: whatever that set happens to be right now. Genuinely different from
#: every other row here (a fixed menu to pick *one* option from) — see
#: `ManaAbility.color_selector`'s ``"colors_among_permanents_you_control"``.
_COLORS_AMONG_PERMANENTS_RE = re.compile(
    r"for each colou?r among permanents you control, add (?:one|1) mana of that colou?r\.?",
    re.IGNORECASE,
)
#: "Add X mana of any one color, where X is 1 plus the exiled creature's
#: mana value." (Food Chain, MEC-40) — dispatched standalone, ahead of the
#: generic `_ADD_CLAUSE_RE`/`_parse_clause` path, the same reason
#: `_COLORS_AMONG_PERMANENTS_RE` is: the amount here isn't a literal/board
#: count but the *cost's own paid object*, resolved by `GameEngine.
#: tap_for_mana` right after `ActivationCost.exile_creature` is paid.
_EXILED_CREATURE_MV_ADD_RE = re.compile(
    r"add x mana of any one colou?r, where x is 1 plus the exiled creature'?s mana value\.?",
    re.IGNORECASE,
)
#: "Add one mana of any color among legendary creatures and planeswalkers
#: you control." (Mox Amber) / "...among legendary permanents you control."
#: (Plaza of Heroes' second ability) — a genuine *menu* (the payer still
#: picks one colour, unlike `_COLORS_AMONG_PERMANENTS_RE`'s aggregate), but
#: a board-dependent one: without this, the bare substring "any color" below
#: would swallow the qualifying clause entirely and offer all five
#: unconditionally, ignoring whether the controller has any qualifying
#: legendary permanent at all. See `ManaAbility.color_selector`'s
#: ``"colors_of_legendary_creatures_planeswalkers_you_control"``/
#: ``"colors_of_legendary_permanents_you_control"``.
_LEGENDARY_AMONG_RE = re.compile(
    r"any colou?r among legendary (?P<scope>permanents|creatures and planeswalkers) you control",
    re.IGNORECASE,
)
#: "Add one mana of any color that a land <you control|an opponent
#: controls> could produce." (Exotic Orchard/Fellwar Stone/Quirion
#: Explorer/Sylvok Explorer — opponent-scoped; Harvester Druid —
#: self-scoped) — same bug/fix shape as `_LEGENDARY_AMONG_RE` above: a
#: board-dependent menu, not an unconditional five-colour one. Deliberately
#: doesn't match Reflecting Pool/Naga Vitalist's "any **type**" wording
#: (which can include colourless {C}) — a different, wider shape left for a
#: future pass. See `ManaAbility.color_selector`'s
#: ``"colors_lands_you_control_could_produce"``/``"colors_lands_opponents_
#: control_could_produce"``.
_LAND_COULD_PRODUCE_RE = re.compile(
    r"any colou?r that a land (?P<scope>you control|an opponent controls) could produce",
    re.IGNORECASE,
)
#: BUG-85 (RULE 106.7): "Add one mana of any type that a land you control could produce." (Reflecting Pool, Naga
#: Vitalist, Cactus Preserve) and "... that a Gate you control could produce" (Plaza of Harmony). Unlike the colour
#: wording above, a *type* includes colourless, so the menu is every mana type (WUBRGC) the qualifying lands could
#: produce (`mana_types_a_land_could_produce`). The qualifier is a land subtype; "the sacrificed land" (Squandered
#: Resources) is a cost-linked referent the builder does not read and stays out of this shape.
_LAND_TYPE_COULD_PRODUCE_RE = re.compile(
    r"(?:one )?mana of any type that an? (?P<qualifier>land|gate) you control could produce",
    re.IGNORECASE,
)
#: "Add one mana of any color in your commander's color identity." (Arcane
#: Signet, Command Tower, Commander's Sphere, Path of Ancestry, Opal Palace,
#: Hidden Hideout, …) — same bug/fix shape as `_LAND_COULD_PRODUCE_RE`
#: above: the bare "any color" substring in `_parse_clause` would otherwise
#: swallow this and offer all five unconditionally, ignoring the RULE 903.4
#: colour-identity filter. A board-dependent menu resolved against
#: `continuous.commander_color_identity`. See `ManaAbility.color_selector`'s
#: ``"colors_in_commanders_color_identity"``.
_COMMANDER_IDENTITY_ADD_RE = re.compile(
    r"any(?: one)? colou?r in your commander'?s colou?r identity",
    re.IGNORECASE,
)
_PIP_RE = re.compile(r"\{([WUBRGC])\}")
_ALTERNATIVE_SPLIT_RE = re.compile(r",| or ")
_ALL_COLORS = ("W", "U", "B", "R", "G")
#: Letter → the colour word `continuous.count_selector`'s ``devotion_to_
#: <colour>`` vocabulary keys on (Nykthos's own ``"devotion_to_chosen_
#: color"`` menu).
_WUBRG_WORDS: dict[str, str] = {
    "W": "white", "U": "blue", "B": "black", "R": "red", "G": "green",
}
#: Phrases meaning "the payer picks one colour" — either a fixed amount of it
#: ("one mana of any color", Elvish Harbinger) or a variable amount peeled off
#: by `_WHERE_X_RE` first ("X mana of any one color", Wirewood Channeler).
_ANY_COLOR_PHRASES = ("any color", "any colour", "any one color", "any one colour")

#: A fixed leading count on an "any colour" clause ("three mana of any one
#: color", Harold and Bob's granted ability) — this module works on *raw*
#: oracle text (no `normalize()` number-word folding), so a spelled-out
#: count needs its own small word map here. Absent/unrecognized → 1 (Elvish
#: Harbinger's bare "one mana of any color", and the "X mana of any one
#: color" variable-amount shape `_WHERE_X_RE` peels off *before* this ever
#: runs — its own base clause never has a real number to find here either).
_ANY_COLOR_COUNT_WORDS = COUNT_WORDS
_ANY_COLOR_COUNT_RE = re.compile(
    r"^(?P<n>\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten)\s+mana\s+of\s+any",
    re.IGNORECASE,
)


#: RULE 605.1a: an ability that requires a target is never a mana ability,
#: however "mana-shaped" its effect looks (Deathrite Shaman's "Exile target
#: land card from a graveyard. Add one mana of any color." is a normal,
#: stack-using, responds-to-able activated ability, not a mana ability).
_TARGET_RE = re.compile(r"\btarget\b", re.IGNORECASE)



def self_damage_amount(ability, state, controller_id):
    """RULE 605.3b: evaluate a conditional damage rider during mana resolution."""
    if ability.self_damage_unless_subtype and any(
        continuous.has_subtype(obj, ability.self_damage_unless_subtype)
        for obj in state.permanents_controlled_by(controller_id)
    ):
        return 0
    return ability.self_damage



#: "<base> for each <subject>" (Elvish Archdruid, Circle of Dreams Druid,
#: Priest of Titania, Gyre Sage).
_FOR_EACH_RE = re.compile(r"^(?P<base>.*?)\s+for each\s+(?P<subject>.+?)$", re.IGNORECASE)
#: "an amount of <base> equal to <who>'s power" (Marwyn, Viridian Joiner).
_EQUAL_TO_POWER_RE = re.compile(
    r"^an amount of\s+(?P<base>.*?)\s+equal to\s+(?P<who>.+?)'s power$", re.IGNORECASE
)
#: PAR-232 (Soldevi Adnate): "an amount of {B} equal to the sacrificed creature's mana value" -- the amount is the
#: *cost's* paid object, known only once `GameEngine.tap_for_mana` has sacrificed it (RULE 608.2h: its last-known mana
#: value; RULE 202.3: a token's is 0), so the option stays a single pip until then and `tap_for_mana` rewrites it.
_EQUAL_TO_SACRIFICED_MV_RE = re.compile(
    r"^an amount of\s+(?P<base>.*?)\s+equal to the sacrificed creature'?s mana value$", re.IGNORECASE
)
#: `ManaAbility.amount_selector["kind"]` for the shape above.
COST_SACRIFICED_MV_KIND = "cost_sacrificed_creature_mv"
#: "an amount of {G} equal to the greatest power among creatures you control" (Bighorner Rancher) —
#: `_resolve_amount`'s ``greatest_power_control`` (Selvala's quantity) scaling a fixed base clause.
_EQUAL_TO_GREATEST_POWER_RE = re.compile(
    r"^an amount of\s+(?P<base>.*?)\s+equal to the greatest power among creatures you control$", re.IGNORECASE
)
#: "X mana of any one color, where X is the number of <subject>" (Wirewood
#: Channeler) — captures the (still-variable) base clause and the subject
#: separately, since the base itself needs `_parse_clause`'s any-colour path.
_WHERE_X_RE = re.compile(
    r"^(?P<base>x mana of any one colou?r),\s*where x is the number of\s+(?P<subject>.+?)$",
    re.IGNORECASE,
)
#: "X mana of any one color, where X is <name>'s power" (Helga, Skittish
#: Seer) — `_WHERE_X_RE`'s own sibling for a *power* reference rather than
#: a "the number of ..." count subject; resolved through the same
#: `_power_selector` helper `_EQUAL_TO_POWER_RE` below already uses for its
#: differently-worded "an amount of ... equal to X's power" shape.
_WHERE_X_POWER_RE = re.compile(
    r"^(?P<base>x mana of any one colou?r),\s*where x is\s+(?P<who>.+?)'s power$",
    re.IGNORECASE,
)
_SUBJECT_CONTROL_RE = re.compile(r"^(?P<noun>.+?)\s+you control$", re.IGNORECASE)
_SUBJECT_BATTLEFIELD_RE = re.compile(r"^(?P<noun>.+?)\s+on the battlefield$", re.IGNORECASE)
_SUBJECT_GRAVEYARD_RE = re.compile(r"^(?:(?P<type>[a-z]+) )?cards in your graveyard$", re.IGNORECASE)
#: "<kind> counters on this creature/artifact/…" — a P/T counter ("+1/+1") or (PAR-135) a named tracker kind
#: ("art counter on ~", Famous Museum; "petal counters on this artifact", Lotus Blossom).
_SUBJECT_COUNTER_RE = re.compile(
    r"^(?P<kind>[+\-]?\d+/[+\-]?\d+|[a-z]+) counters? on "
    r"(?:this (?:creature|artifact|enchantment|land|permanent)|~)$",
    re.IGNORECASE,
)
#: "Add {C}**, plus an additional {C} for each** art counter on ~." (Famous Museum) — the base amount *plus* a
#: per-subject count, where `_FOR_EACH_RE` alone would scale the base by the count (zero counters → nothing).
_PLUS_ADDITIONAL_FOR_EACH_RE = re.compile(
    r"^(?P<base>.+?),\s*plus an additional\s+(?P<extra>.+?)\s+for each\s+(?P<subject>.+)$", re.IGNORECASE
)

#: "Add N mana of the chosen color" (Throne of Eldraine) — the colour is the
#: object's own ETB choice, produced by a per-instance recolour (see
#: `ManaAbility.color_selector`). ``N`` is a spelled-out word or digit.
_CHOSEN_COLOR_ADD_RE = re.compile(
    r"^(?P<n>\d+|[a-z]+) mana of the chosen colou?r$", re.IGNORECASE
)
#: "Add one mana of any of the exiled card's colors." (RULE 702.45-
#: adjacent Imprint, MEC-17, Chrome Mox) — a menu built fresh from
#: whatever card `ImprintEffect` remembered onto this permanent
#: (`GameObject.linked_exile_id`), the same "not printed at parse time"
#: shape `_CHOSEN_COLOR_ADD_RE` is for an ETB colour choice — see
#: `ManaAbility.color_selector`'s ``"imprinted_card_colors"`` kind.
#: "…of any of the exiled **cards'** colors" (Pit of Offerings — several cards exiled by one
#: ETB, `GameObject.linked_exile_ids`) is the same menu over every remembered card.
_IMPRINTED_COLOR_ADD_RE = re.compile(
    r"^(?:\d+|[a-z]+) mana of any of the exiled cards?'?s? colou?rs$", re.IGNORECASE
)
#: "Choose a color. Add an amount of mana of that color equal to your
#: devotion to that color." (Nykthos, Shrine to Nyx) — the choice and the
#: amount are coupled: unlike every ``color_selector`` above (a fixed
#: amount, or a per-colour amount read straight off board state with no
#: player choice involved), this is a genuine "any one color" menu whose
#: *per-option* amount is that same option's own devotion — see
#: `ManaAbility.color_selector`'s ``"devotion_to_chosen_color"`` kind.
_DEVOTION_CHOSEN_COLOR_ADD_RE = re.compile(
    r"^an amount of mana of that colou?r equal to your devotion to that colou?r$",
    re.IGNORECASE,
)
#: The Federation ability-word label ahead of a mana ability line.
_FEDERATION_LABEL_RE = re.compile(r"^federation\s*—\s*", re.IGNORECASE)
#: "Choose a color. Add an amount of mana of that color equal to the number of `<phrase>`." (Starfleet Academy's
#: creature types among non-Borg creatures) -- the same any-one-colour menu a dual land has, every option scaled by
#: one board count (`amount_selector`, resolved by `resolve_options`); the count is the shared
#: `count_phrase.parse_amount_phrase` grammar, so a phrase it cannot read is simply not claimed.
_COUNTED_CHOSEN_COLOR_ADD_RE = re.compile(
    r"^an amount of mana of that colou?r equal to (?P<amount>the number of .+)$", re.IGNORECASE,
)
#: Sentinel colour key an unresolved chosen-colour amount is parked under
#: until `mana_abilities_for` recolours it to the real `chosen_color`.
_CHOSEN_COLOR_KEY = "_CHOSEN_COLOR_"

# --- "any combination of colours" (a *split*, not a single-colour choice) --

#: Spelled-out amount words, as printed on the "any combination" cards
#: (Flamebraider/Gwenna/Smokebraider's fixed "two"; Selvala's "X").
_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
#: "<amount> mana in any combination of colours[, where X is <subject>]" —
#: a genuinely different shape from "any one colour"/`_ANY_COLOR_PHRASES`
#: above: the payer splits the total across colours instead of picking one
#: colour repeated (see `ManaAbility.any_combination`). The colour-set half
#: is either the generic "colours" (every WUBRG colour, Flamebraider/Gwenna/
#: Selvala) or a printed, *restricted* symbol list — "any combination of
#: {U} and/or {R}" (Vivi Ornitier), or three symbols with an Oxford comma,
#: "{U}, {B}, and/or {R}" (a handful of tri-lands/storage lands) — captured
#: whole in ``colors`` and split apart by `_PIP_RE.findall` in
#: `_parse_combination_selector` rather than enumerated as its own
#: alternation (MTG only ever prints 2 or 3 symbols this way, but nothing
#: here assumes a fixed count). ``colors`` is matched non-greedily up to its
#: own trailing symbol so it stops before an optional ", where X is ..."
#: tail rather than swallowing it.
_COMBINATION_CLAUSE_RE = re.compile(
    r"^(?P<amount>[a-z]+) mana in any combination of "
    r"(?P<colors>colou?rs|.+?\{[wubrg]\})"
    r"(?:,\s*where\s+x\s+is\s+(?P<subject>.+))?$",
    re.IGNORECASE,
)
#: Selvala, Heart of the Wilds' variable-amount subject.
_GREATEST_POWER_CONTROL_RE = re.compile(
    r"^the greatest power among creatures you control$", re.IGNORECASE
)


def _parse_combination_selector(
    raw_clause: str, card_name: Optional[str] = None, *, announced_x: bool = False,
) -> Optional[tuple[Optional[dict[str, Any]], Optional[tuple[str, ...]]]]:
    """"<amount> mana in any combination of <colours>[, where X is
    <subject>]" (Flamebraider/Gwenna/Smokebraider's fixed "two"; Selvala's
    variable "X"; Vivi Ornitier's own-power "X" over a *restricted*
    two-colour set) → an ``(amount_selector, combination_colors)`` pair —
    the selector consumed by `_resolve_amount`'s ``"literal"``/
    ``"greatest_power_control"``/``"power_of_self"``/count-subject kinds,
    ``combination_colors`` the printed symbol subset (``None`` for the
    generic "any combination of colours" — every WUBRG colour, the
    pre-existing behaviour). Returns ``None`` when ``raw_clause`` isn't this
    shape at all, or is but names an unrecognised ``X`` subject (fail-soft,
    same convention as the rest of this module — the caller then falls
    through to the ordinary non-combination parse path, same as before this
    shape existed)."""
    m = _COMBINATION_CLAUSE_RE.match(raw_clause.strip())
    if m is None:
        return None
    colors_word = m.group("colors").strip()
    combination_colors: Optional[tuple[str, ...]] = None
    if colors_word.lower() not in ("colors", "colours"):
        pips = _PIP_RE.findall(colors_word)
        if not pips:
            return None
        combination_colors = tuple(dict.fromkeys(pips))  # dedupe, printed order
    amount_word = m.group("amount").lower()
    if amount_word == "x":
        subject = m.group("subject")
        if subject is None:
            return (None, combination_colors) if announced_x else None
        subject = subject.strip()
        if _GREATEST_POWER_CONTROL_RE.match(subject):
            return {"kind": "greatest_power_control"}, combination_colors
        # `_power_selector` expects a bare reference ("this creature"/"~"/the
        # card's own name) with no "'s power" tail — `_WHERE_X_POWER_RE`'s own
        # regex bakes that literal suffix in outside its ``who`` group, but
        # this clause's trailing ``subject`` is unstructured (it also has to
        # cover the count-subject case below), so it's peeled here instead.
        power_who = re.match(r"^(?P<who>.+?)'s power$", subject, re.IGNORECASE)
        if power_who is not None:
            power_selector = _power_selector(power_who.group("who"), card_name)
            if power_selector is not None:
                return power_selector, combination_colors
        # `_selector_from_subject` (shared with `_WHERE_X_RE`/`_FOR_EACH_RE`)
        # expects its subject with any leading "the number of" already
        # stripped — `_WHERE_X_RE`'s own regex bakes that literal in rather
        # than passing it through, so this mirrors that here instead of
        # widening the shared helper itself.
        count_subject = re.sub(r"^the number of\s+", "", subject, flags=re.IGNORECASE)
        count_selector = _selector_from_subject(count_subject)
        if count_selector is not None:
            return count_selector, combination_colors
        # A filtered subject ("creatures you control with defender") is the shared count grammar's.
        counted = parse_amount_phrase(subject)
        if counted is not None:
            return {"kind": "count_selector", "selector": counted}, combination_colors
        return None
    n = _NUMBER_WORDS.get(amount_word)
    return ({"kind": "literal", "n": n}, combination_colors) if n is not None else None


def _singularize(word: str) -> str:
    """A plural creature type → singular ("elves"→"elf", "goblins"→"goblin")."""
    if word.endswith("ves"):
        return word[:-3] + "f"
    if word.endswith("s"):
        return word[:-1]
    return word


@dataclass
class ManaAbility:
    """One parsed "<cost>: Add …" line (or a granted/basic-land equivalent).

    ``options`` are the *base* (unscaled) mutually-exclusive production
    choices — already resolved for a fixed-amount ability, or the per-colour
    ``{c: 1}`` base a variable one scales from `amount_selector`.
    ``self_damage`` is a mana ability's own "deals N damage to you" rider
    (Elves of Deep Shadow), applied when the ability is activated.

    ``min_level``/``max_level`` gate a Leveler's (RULE 711) own mana
    ability to whichever ``LEVEL n-m``/``n+`` tier printed it — ``None``/
    ``None`` (the default, and the only case for a non-Leveler card) means
    unconditional. Mirrors `game/continuous.py`'s static-effect Leveler
    gate (same field names, same "as long as this object's own level
    counter is in range" condition, RULE 613.6), just applied to a mana
    ability instead of a `StaticAbility` — see `mana_abilities_for`.

    ``restriction`` (RULE 605.3a, ``None`` — no restriction — by default)
    is the parsed "Spend this mana only ..." clause, tagged onto the mana
    this ability produces (`GameEngine.tap_for_mana`) so `ManaPool` only
    lets it pay a cost `restriction_predicate_for_cast`/`_for_activation`
    says it may.

    ``any_combination`` (``False`` by default) marks an "add N mana in any
    combination of colours" ability (Flamebraider/Gwenna/Smokebraider's
    fixed N=2, Selvala's variable N) — a genuinely different shape from
    "any one colour" above: the payer *splits* the resolved total across
    colours instead of picking a single colour repeated N times.
    ``options`` still holds the same per-colour "N of that one colour"
    menu as an any-one-colour ability (so a caller ignoring the split
    still gets a legal, if inflexible, single-colour default via
    ``option_index``) — `GameEngine.tap_for_mana`'s ``color_split``
    parameter is what actually lets a caller distribute the total instead.
    """

    cost: ActivationCost = field(default_factory=ActivationCost)
    options: list[dict[str, int]] = field(default_factory=list)
    amount_selector: Optional[dict[str, Any]] = None
    self_damage: int = 0
    self_damage_unless_subtype: Optional[str] = None
    #: A mana ability's own "You get N rad counters" rider (RULE 729,
    #: Harold and Bob's granted quoted ability — "{T}: Add three mana of
    #: any one color. You get two rad counters.") — the same "applied right
    #: alongside mana production, no stack" shape as ``self_damage``, just
    #: a different rider effect. Hand-authored only (`game/ability_
    #: catalogue.py`); no oracle-text grammar recognizes this compound
    #: mana-ability-plus-rider shape yet.
    self_rad_counters: int = 0
    #: RULE 605.3b: counters placed on the source resolve with mana production.
    source_counters: dict[str, int] = field(default_factory=dict)
    #: RULE 608.2c: counter placement printed before Add precedes the amount lookup.
    source_counters_before_mana: bool = False
    unscaled_options: list[dict[str, int]] = field(default_factory=list)
    player_counters: dict[str, int] = field(default_factory=dict)
    spend_rider: Optional[dict[str, Any]] = None
    next_cast_rider: Optional[dict[str, Any]] = None
    min_level: Optional[int] = None
    max_level: Optional[int] = None
    #: RULE 702.184 Station: a "N+ | {T}: Add …" tier ability works only while
    #: its source has N or more charge counters (Evendo, Waking Haven). ENG-51
    #: — until then the "12+ |" prefix was an unread cost fragment, and the
    #: ability was usable at any charge.
    min_charge: Optional[int] = None
    restriction: Optional[dict[str, Any]] = None
    any_combination: bool = False
    #: ENG-51 (Springjack Pasture): "Add X mana of any one color" — each
    #: option is scaled by the X announced when the ability is activated
    #: (`GameEngine.tap_for_mana`'s ``x``); ``gain_life_x`` is its "You gain
    #: X life." rider.
    x_scaled: bool = False
    gain_life_x: bool = False
    #: RULE 702.19b / 611.2a: "~ doesn't untap during your next untap step." printed after the Add clause (the
    #: karoo-style bouncing-free lands) -- `GameEngine.tap_for_mana` sets the source's one-shot `skip_next_untap`.
    skips_next_untap: bool = False
    #: PAR-232 (Soldevi Adnate): the amount is the sacrificed creature's mana value (`COST_SACRIFICED_MV_KIND`) -- a flag,
    #: because `mana_abilities_for` clears `amount_selector` once it has resolved the offer-time amount.
    amount_from_sacrificed_creature: bool = False
    #: "Add N mana of the chosen color" (Throne of Eldraine, RULE 601.2b) —
    #: the colour isn't printed, it's the object's own "as ~ enters, choose a
    #: color" ETB pick (`GameObject.chosen_color`). ``"chosen_color"`` marks
    #: the one real shape; ``options`` carries the amount under the sentinel
    #: key `_CHOSEN_COLOR_KEY`, recoloured per-instance in `mana_abilities_
    #: for`/`resolve_options` off ``obj.chosen_color`` (dropped entirely if
    #: the choice hasn't been made yet — no colour to produce).
    #:
    #: ``"colors_of_legendary_creatures_planeswalkers_you_control"``/
    #: ``"colors_of_legendary_permanents_you_control"`` (Mox Amber/Plaza of
    #: Heroes), ``"colors_lands_you_control_could_produce"``/
    #: ``"colors_lands_opponents_control_could_produce"`` (Exotic Orchard/
    #: Fellwar Stone/Harvester Druid) and
    #: ``"colors_in_commanders_color_identity"`` (Arcane Signet/Command
    #: Tower/Commander's Sphere/Path of Ancestry — RULE 903.4) are genuine
    #: menus like ``"imprinted_card_colors"`` — one option per colour, the
    #: payer still picks one — just with a board-dependent menu instead of a
    #: fixed one; see `resolve_options`.
    #:
    #: ``"devotion_to_chosen_color"`` (Nykthos, Shrine to Nyx) is the one
    #: kind here where the choice and the amount are coupled: a plain "any
    #: one color" menu (like a dual land's own `options`, not board-
    #: dependent), except each option's amount is *that same option's*
    #: devotion rather than a shared 1 — see `resolve_options`.
    color_selector: Optional[str] = None
    #: RULE 602.2b/106.7: a production option identifies the land untapped as its cost.
    cost_land_options: list[dict[str, Any]] = field(default_factory=list)
    #: MEC-175 (RULE 608.2c): "If <condition>, add <mana> instead." -- while ``instead_when`` holds as the ability
    #: resolves, ``instead`` (a ManaAbility carrying only the replacement production) supplies the mana in place of
    #: this ability's own options (`resolve_options`).
    instead: Optional["ManaAbility"] = None
    instead_when: Optional[dict[str, Any]] = None
    #: MEC-175 (RULE 605.1a): "You gain N life." (optionally "If <condition>,") as the ability resolves (Pristine
    #: Talisman, Black Tom Cassidy); no stack.
    gain_life: int = 0
    gain_life_when: Optional[dict[str, Any]] = None
    #: Grove of the Burnwillows: life each opponent gains as the ability resolves (RULE 605.1a).
    opponents_gain_life: int = 0
    #: Cryptolith Fragment: life every player (the controller included) loses as the ability resolves (RULE 605.1a).
    each_player_loses_life: int = 0
    #: MEC-175: "Draw a card." as part of the ability (Chromatic Sphere, the Eggs) and "Draw a card at the beginning of
    #: the next turn's upkeep." (Astrolabe, Barbed Sextant), a delayed triggered ability (RULE 603.7) on the stack.
    draw_cards: int = 0
    delayed_draw_cards: int = 0
    #: MEC-175: "If there are no <kind> counters on this land, sacrifice it." (Peat Bog) -- the counter kind checked as
    #: the ability resolves, after its cost removed one.
    sacrifice_when_no_counters: Optional[str] = None


def _fold_self_name(text: str, card_name: Optional[str]) -> str:
    """``text`` with the card's own printed name (or its short form) as "~" — the mana grammar reads raw oracle
    text, where a card names itself instead of saying "this artifact"."""
    for form in sorted(_self_name_forms(card_name), key=len, reverse=True):
        if form:
            text = re.sub(re.escape(form), "~", text, flags=re.IGNORECASE)
    return text


def _selector_from_subject(subject: str, card_name: Optional[str] = None) -> Optional[dict[str, Any]]:
    """RULE 605.1a-adjacent "for each <subject>" → a count selector dict, or
    ``None`` for a subject shape outside the small recognised vocabulary
    (fail-soft: the caller then leaves the amount unscaled, same as before
    this grammar existed)."""
    subject = _fold_self_name(subject.strip().rstrip("."), card_name)
    m = _SUBJECT_GRAVEYARD_RE.match(subject)
    if m is not None:
        card_type = (m.group("type") or "").lower()
        if not card_type or card_type in continuous.CARD_TYPE_WORDS | {"permanent"}:
            selector = {"zone": "graveyard", "of": "you"}
            if card_type == "permanent":
                selector["filter"] = {"any_of": [
                    {"card_type": word} for word in sorted(continuous.PERMANENT_CARD_TYPES)
                ]}
            elif card_type:
                selector["filter"] = {"card_type": card_type}
            return {"kind": "count_selector", "selector": selector}
    m = _SUBJECT_COUNTER_RE.match(subject)
    if m is not None:
        return {"kind": "counters_on_self", "counter": m.group("kind").lower()}
    m = _SUBJECT_CONTROL_RE.match(subject)
    if m is not None:
        noun = _singularize(m.group("noun").strip().lower())
        return {"kind": "count", "scope": "control", "subtype": None if noun == "creature" else noun}
    m = _SUBJECT_BATTLEFIELD_RE.match(subject)
    if m is not None:
        noun = _singularize(m.group("noun").strip().lower())
        return {"kind": "count", "scope": "battlefield", "subtype": None if noun == "creature" else noun}
    return None


#: "Add X mana of any one color[. You gain X life.]" — ENG-51's announced-X
#: mana ability shape (Springjack Pasture). Mirrored by the segmenter's
#: `_MANA_ABILITY_X_SUPPORTED_RE` (the parser can't import `game/`).
_ADD_X_ANY_ONE_COLOR_RE = re.compile(
    r"add x mana (?:of any (?:one|1) colou?r|in any combination of colou?rs)\.?(?:\s*you gain x life\.?)?", re.IGNORECASE
)
#: A Station tier line, "12+ | {G}, {T}: Add {G}{G}." (RULE 702.184).
_STATION_TIER_RE = re.compile(r"^(?P<n>\d+)\+\s*\|\s*(?P<body>.+)$")
#: A planeswalker loyalty cost as printed ("+1", "−2", "0", "-X").
_LOYALTY_COST_RE = re.compile(r"\s*[+\-−]?\s*(?:\d+|x)\s*", re.IGNORECASE)


def _self_named_as_tilde(cost_text: str, card_name: Optional[str]) -> str:
    """``cost_text`` with the card's own name (or its short form) as "~"."""
    for form in sorted(_self_name_forms(card_name), key=len, reverse=True):
        if form:
            cost_text = re.sub(re.escape(form), "~", cost_text, flags=re.IGNORECASE)
    return cost_text


def _self_name_forms(card_name: Optional[str]) -> set:
    name = (card_name or "").strip()
    if name.startswith("A-"):
        name = name[len("A-"):]  # an Alchemy rebalance prints the original name
    forms = {name.lower()} if name else set()
    if "," in name:
        forms.add(name.split(",")[0].strip().lower())
    if "//" in name:
        forms.add(name.split("//")[0].strip().lower())
    return forms


def _power_selector(who: str, card_name: Optional[str]) -> Optional[dict[str, Any]]:
    who = who.strip().lower()
    if who in ("this creature", "~") or who in _self_name_forms(card_name):
        return {"kind": "power_of_self"}
    return None


def _peel_amount_selector(clause: str, card_name: Optional[str]) -> tuple[str, Optional[dict[str, Any]]]:
    """Split a variable "Add …" clause into its base (still-parseable)
    production clause and an `amount_selector`, or return ``clause``
    unchanged with no selector when it isn't one of the recognised variable
    shapes (including a "for each"/"equal to" subject this grammar doesn't
    recognise — fail-soft, not fail-closed: the base clause still parses to
    whatever fixed amount it names, exactly the pre-existing behaviour)."""
    m = _PLUS_ADDITIONAL_FOR_EACH_RE.match(clause)
    if m is not None:
        # The extra mana must be the same single pip as the base ("{C}, plus an additional {C}"): the amount
        # is then 1 + the count, which `resolve_options` reads off the selector's ``plus``.
        base_options, extra_options = _dedupe(_parse_clause(m.group("base"))), _dedupe(_parse_clause(m.group("extra")))
        selector = _selector_from_subject(m.group("subject"), card_name)
        if selector is not None and base_options == extra_options and len(base_options) == 1 and (
            sum(base_options[0].values()) == 1
        ):
            return m.group("base"), {**selector, "plus": 1}
    m = _WHERE_X_RE.match(clause)
    if m is not None:
        selector = _selector_from_subject(m.group("subject"), card_name)
        if selector is not None:
            return m.group("base"), selector
    m = _WHERE_X_POWER_RE.match(clause)
    if m is not None:
        selector = _power_selector(m.group("who"), card_name)
        if selector is not None:
            return m.group("base"), selector
    m = _EQUAL_TO_POWER_RE.match(clause)
    if m is not None:
        selector = _power_selector(m.group("who"), card_name)
        if selector is not None:
            return m.group("base"), selector
    m = _EQUAL_TO_GREATEST_POWER_RE.match(clause)
    if m is not None:
        return m.group("base"), {"kind": "greatest_power_control"}
    m = _EQUAL_TO_SACRIFICED_MV_RE.match(clause)
    if m is not None:
        return m.group("base"), {"kind": COST_SACRIFICED_MV_KIND}
    m = _FOR_EACH_RE.match(clause)
    if m is not None:
        selector = _selector_from_subject(m.group("subject"), card_name)
        if selector is not None:
            return m.group("base"), selector
    return clause, None




def _apply_mana_activation_limit(cost: ActivationCost, effect_text: str) -> None:
    """Read timing/frequency limits and board conditions from a mana rider.

    Uses the ordinary activated-ability condition vocabulary. Unknown board
    conditions fail closed instead of granting an unconditional ability.
    Mutates the freshly parsed cost in place.
    """
    condition_match = re.search(
        r"activate (?:this ability )?only if ([^.]+)\.", effect_text, re.IGNORECASE,
    )
    if condition_match:
        condition_text = normalized_condition(condition_match.group(1).lower())
        cost.activation_condition = mana_condition_dict(condition_text)
        if cost.activation_condition is None:
            # Never silently offer an unconditional version of a gated ability.
            cost.unrecognized = condition_match.group(0)
    m = _MANA_ACTIVATION_LIMIT_RE.search(effect_text)
    if m is None:
        return
    matched = m.group(0).lower()
    if "during your turn" in matched:
        cost.only_during_your_turn = True
    if "before attackers are declared" in matched:
        cost.only_before_attackers = True
    if "once each turn" in matched:
        cost.once_per_turn = True
    if "as an instant" in matched:
        cost.only_as_instant = True




#: RULE 605.3a (Thieving Varmint): "Spend this mana only to cast spells you don't own." The one restriction shape that
#: compares the spell's owner with the player the mana was produced for, which the parser's restriction vocabulary lacks.
SPELL_NOT_OWNED_KIND = "spell_not_owned"
_SPELL_NOT_OWNED_RE = re.compile(r"spend this mana only to cast spells you don't own", re.IGNORECASE)


#: RULE 605.3a (Freya Crescent): "Spend this mana only to cast an Equipment spell or activate an equip ability." The
#: ability half is narrower than any ability of an Equipment: only the equip keyword's own ability (RULE 702.6a) -- the
#: restriction carries ``ability_attach_kind`` and `_restriction_allows_activation` compares it with the cost's `attach_kind`.
EQUIP_ABILITY_ATTACH_KIND = "equip"
_EQUIPMENT_SPELL_OR_EQUIP_RE = re.compile(
    r"spend this mana only to cast an equipment spell or activate an equip ability", re.IGNORECASE)


def _parse_restriction(effect_text: str) -> Optional[dict[str, Any]]:
    """`parse_restriction` plus the owner-relative "spells you don't own" shape (stamped with the producing player at tap
    time, `resolve_restriction_owner`)."""
    if _SPELL_NOT_OWNED_RE.search(effect_text):
        return {"kind": SPELL_NOT_OWNED_KIND, "not_owned_by_you": True}
    if _EQUIPMENT_SPELL_OR_EQUIP_RE.search(effect_text):
        return {"kind": "type_spell", "types": ["equipment"], "allow_ability": True,
                "ability_attach_kind": EQUIP_ABILITY_ATTACH_KIND}
    return _parse_oracle_restriction(effect_text)


def _matches_type_word(obj: Any, word: "str | list[str]") -> bool:
    """RULE 205.2/205.3 (MEC-174): whether ``obj`` is ``word`` — a card type, a subtype, or "colorless" (RULE 105.2c).
    A list is a conjunction ("colorless Eldrazi": every word must hold)."""
    if isinstance(word, (list, tuple)):
        return all(_matches_type_word(obj, part) for part in word)
    if word == COLORLESS_WORD:
        return not effective_colors(getattr(obj, "card", obj))
    return continuous._has_card_type(obj, word) or continuous.has_subtype(obj, word)


def _matches_any_type_word(obj: Any, words: Any) -> bool:
    return any(_matches_type_word(obj, word) for word in words)


def _spell_zone_allowed(restriction: dict[str, Any], obj: Any) -> bool:
    """RULE 601.2a: "cast a spell from <zone>" reads the zone the card is in while it is being cast (it moves to the
    stack only after the mana is paid). ``owned_by_you`` ("from your graveyard") compares the card's owner to the
    player the mana was produced for (stamped at tap time, `resolve_restriction_owner`)."""
    zone = getattr(getattr(obj, "zone", None), "value", None)
    if "not_zone" in restriction:
        return zone is not None and zone != restriction["not_zone"]
    if zone != restriction.get("zone"):
        return False
    owner = restriction.get("owner_id")
    return owner is None or getattr(obj, "owner_id", None) == owner


def resolve_restriction_owner(restriction: Optional[dict[str, Any]], player_id: str) -> Optional[dict[str, Any]]:
    """A restriction naming "your commander" / "your graveyard" bound to the player the mana was produced for."""
    if restriction is not None and (
            restriction.get("your_commander") or restriction.get("owned_by_you") or restriction.get("not_owned_by_you")):
        return {**restriction, "owner_id": player_id}
    return restriction


def _restriction_allows_cast(restriction: dict[str, Any], obj: Any, has_x: bool) -> bool:
    kind = restriction.get("kind")
    if kind in (ANY_SPELL_KIND, NO_GENERIC_PIPS_KIND):
        return True
    if kind == X_SPELL_KIND:
        return has_x  # RULE 107.3: a spell whose cost has {X}; unlike contains_x, no ability qualifies
    if kind == TYPE_LIST_SPELL_KIND:
        return _matches_any_type_word(obj, restriction.get("types", ()))
    if kind == SPELL_NOT_OWNED_KIND:
        # RULE 108.3: the owner of a card is the player who started the game with it in their deck (or put it in the
        # game); a stamped producer of None never matches (fail closed).
        owner = restriction.get("owner_id")
        return owner is not None and getattr(obj, "owner_id", None) != owner
    if kind == SPELL_FROM_ZONE_KIND:
        return _spell_zone_allowed(restriction, obj)
    if kind == ABILITY_ONLY_KIND:
        return False  # "activate abilities" names no spell at all
    if kind == "contains_x":
        return has_x
    card = getattr(obj, "card", obj)
    if kind == NONARTIFACT_CAST_BAN_KIND:
        # RULE 605.3a (Powerstone): only an artifact spell may be paid with this mana.
        types = getattr(obj, "type_words", None)
        return "artifact" in types if types is not None else bool(getattr(card, "is_artifact", False))
    if kind == "creature_spell":
        return bool(getattr(card, "is_creature", False))
    if kind == "card_type_spell":
        return any(continuous._has_card_type(obj, t) for t in restriction.get("types", ()))
    if kind == "type_spell":
        return any(continuous.has_subtype(obj, t) for t in restriction.get("types", ()))
    if kind == "legendary_spell":
        return bool(getattr(card, "is_legendary", False))
    if kind == "commander_spell":
        return bool(getattr(obj, "is_commander", False)) and (
            restriction.get("owner_id") is None or getattr(obj, "owner_id", None) == restriction["owner_id"])
    if kind == "instant_or_sorcery_spell":
        return bool(getattr(card, "is_instant", False) or getattr(card, "is_sorcery", False))
    if kind == "mana_value_or_x_spell":
        if restriction.get("creature_only") and not getattr(card, "is_creature", False):
            return False
        return has_x or getattr(card, "converted_mana_cost", 0) >= restriction.get("min_mana_value", 0)
    if kind == "monocolored_spell":
        # Throne of Eldraine's "cast monocolored spells of that color" —
        # resolved to a concrete ``color`` at tap time (`GameEngine.
        # tap_for_mana`). Monocolored = exactly one colour in the spell's
        # identity (the repo's `color_identity` stand-in, same as the
        # `additional_damage` colour filter), and that colour is the chosen
        # one. ``color`` is ``None`` only if the land's ETB choice hasn't
        # happened — then nothing qualifies (fail-closed).
        colors = set(effective_colors(card))
        return len(colors) == 1 and restriction.get("color") in colors
    return False  # unrecognised restriction kind — fail closed, never usable


def restriction_predicate_for_cast(obj: Any, has_x: bool = False) -> Callable[[dict], bool]:
    """An ``allows_restriction`` predicate (`ManaPool.can_pay`/`pay`) for
    casting ``obj`` — whether a restricted mana lot (RULE 605.3a) may pay
    for *this* spell. ``has_x`` is whether the cost actually being paid
    contains an unresolved ``{X}`` (`ManaCost.has_variable` stays ``True``
    post-`with_x`, see `models/mana_cost.py`) — only the ``contains_x``
    restriction kind consults it.
    """
    return lambda restriction: _restriction_allows_cast(restriction, obj, has_x)


def _restriction_allows_activation(restriction: dict[str, Any], source: Any, has_x: bool,
                                   attach_kind: Optional[str] = None) -> bool:
    kind = restriction.get("kind")
    required_attach = restriction.get("ability_attach_kind")
    if required_attach is not None and attach_kind != required_attach:
        return False  # RULE 702.6a: "activate an equip ability" is not "activate any ability of an Equipment"
    if kind == "contains_x":
        return has_x
    # legendary_spell/commander_spell/instant_or_sorcery_spell only ever
    # gate *casting a spell* (RULE 605.3a's printed text never pairs them
    # with "or activate an ability of ...") — no observed card needs them
    # here, so they simply never authorize paying an ability's cost.
    if not restriction.get("allow_ability"):
        return False
    if kind in (TYPE_LIST_SPELL_KIND, ABILITY_ONLY_KIND, ANY_SPELL_KIND, X_SPELL_KIND, SPELL_FROM_ZONE_KIND):
        # MEC-174: "...or activate an ability [of <source>]" -- any ability, or only one of a source of the named types.
        types = restriction.get("ability_types")
        return True if types is None else _matches_any_type_word(source, types)
    if kind in (NONARTIFACT_CAST_BAN_KIND, NO_GENERIC_PIPS_KIND):
        return True  # not a cast: any ability may be paid with Powerstone mana
    if kind == "creature_spell":
        return bool(getattr(source, "is_creature", False))
    if kind == "card_type_spell":
        return any(continuous._has_card_type(source, t) for t in restriction.get("types", ()))
    if kind == "type_spell":
        return any(continuous.has_subtype(source, t) for t in restriction.get("types", ()))
    return False


def restriction_predicate_for_unlock() -> Callable[[dict], bool]:
    """``restriction_predicate_for_cast``'s counterpart for paying an unlock cost (RULE 709.5e, "Spend this mana
    only to cast Room spells and unlock doors"): only a restriction that names unlocking (``allow_unlock``)
    covers it — ``contains_x`` can't apply (a door's cost has no {X})."""
    return lambda restriction: bool(restriction.get("allow_unlock"))


def restriction_predicate_for_turn_face_up() -> Callable[[dict], bool]:
    """Paying to turn a permanent face up (RULE 116.2b) — only a restriction that names it (``allow_face_up``, Creeping
    Peeper's "…or turn a permanent face up") covers that special action."""
    return lambda restriction: bool(restriction.get("allow_face_up"))


def restriction_predicate_for_activation(source: Any, has_x: bool = False,
                                         attach_kind: Optional[str] = None) -> Callable[[dict], bool]:
    """``restriction_predicate_for_cast``'s counterpart for activating an
    ability on ``source`` (RULE 605.3a's "... or activate an ability of a
    creature") — only a restriction explicitly recognised as covering
    ability activation (``allow_ability``) or ``contains_x`` ever applies."""
    return lambda restriction: _restriction_allows_activation(restriction, source, has_x, attach_kind)


#: PAR-19: "spend only mana produced by Treasures/basic lands/creatures to
#: cast `<spell>`." (Security Rhox/Imperiosaur/Myr Superion) — the closed
#: vocabulary `mana_source_kind_for` classifies a tapped permanent into,
#: matching `ManaPool.pool_by_source`'s own bucket keys 1:1. The relevant
#: kinds and the artifact/creature intersection; an unrecognised source stays untagged
#: (``None``, the "no known/relevant origin" bucket) rather than guessed.
MANA_SOURCE_KINDS: frozenset[str] = frozenset({"treasure", "basic_land", "creature", "artifact", "artifact_creature"})


def mana_source_kind_for(source: Any) -> Optional[str]:
    """Which `MANA_SOURCE_KINDS` bucket ``source`` (a tapped permanent)
    belongs to, or ``None`` if it's none of them — `tap_for_mana`/
    `mana_potential.py`'s tag for `ManaPool.add`'s own ``source_kind``."""
    card = getattr(source, "card", source)
    if continuous.has_subtype(source, "treasure"):
        return "treasure"
    if getattr(card, "is_land", False) and _has_supertype(source, "basic"):
        return "basic_land"
    types = getattr(source, "type_words", None)
    if ("artifact" in types if types is not None else getattr(card, "is_artifact", False)):
        if getattr(source, "is_creature", getattr(card, "is_creature", False)):
            return "artifact_creature"
        # "mana from an artifact source" (Coin of Mastery) — a non-Treasure artifact (a Treasure is "treasure" above; both are artifacts).
        return "artifact"
    if getattr(card, "is_creature", False):
        return "creature"
    return None


def mana_source_land_subtypes(source: Any) -> tuple[str, ...]:
    """Snapshot the land types the source has when it produces mana (RULE 613.1d)."""
    if not source.is_land:
        return ()
    current = continuous.derived_subtype_words(source)
    return tuple(sorted(current & continuous._LAND_TYPES))


def is_snow_source_for(source: Any) -> bool:
    """Whether ``source`` (a tapped permanent) has the snow supertype (RULE
    205.4g) — `tap_for_mana`'s tag for `ManaPool.add`'s own ``is_snow``
    (MEC-43 round 3, "{S} spent" tracking). A plain type-line word check,
    same fidelity as `mana_source_kind_for`'s own ``"basic"`` check just
    above — this engine has no dedicated ``Card.is_snow`` field."""
    return _has_supertype(source, "snow")


def _has_supertype(source: Any, supertype: str) -> bool:
    """RULE 613.1d: the derived supertype of a permanent (`GameObject.has_supertype`), else the bare card's type line."""
    if hasattr(source, "has_supertype"):
        return source.has_supertype(supertype)
    card = getattr(source, "card", source)
    return supertype in (getattr(card, "type_line", "") or "").partition("—")[0].lower().split()


def mana_options(card: Any) -> list[dict[str, int]]:
    """Mutually-exclusive ways a card taps for mana (empty if it can't).

    Returns e.g. ``[{"G": 1}]`` for a Forest, ``[{"W": 1}, {"U": 1}]`` for
    a WU dual, ``[{"C": 2}]`` for an Eldrazi land, or one option per colour
    for "add one mana of any colour". The first option is the default the
    goldfish auto-player / a single-option tap uses. A thin flattening view
    over `parse_mana_abilities` — see that for cost/variable-amount detail.
    """
    options: list[dict[str, int]] = []
    for ability in parse_mana_abilities(card):
        options.extend(ability.options)
    return _dedupe(options)


#: RULE 702.177a / Power-up: "Exhaust — " / "Power-up — " label fronting a mana
#: ability (Activate only once).
_ONCE_PER_GAME_LABEL_RE = re.compile(r"(?:exhaust|power-up)\s*[—-]\s*", re.IGNORECASE)




def _literal_amount(effect_text: str) -> Optional[dict[str, Any]]:
    """The leading count of the first Add clause ("two mana of any color ...") as a literal amount, ``None`` for one."""
    clause = _ADD_CLAUSE_RE.search(effect_text)
    count = _ANY_COLOR_COUNT_RE.match(clause.group(1).strip()) if clause is not None else None
    amount = _rad_count_of(count) if count is not None else 1
    return {"kind": "literal", "n": amount} if amount > 1 else None


def _line_riders(folded_effect: str, name: Optional[str]) -> dict[str, Any]:
    """MEC-175: the `ManaAbility` fields the sentences after a line's Add clause set (`parser/oracle/mana_riders` is the
    reader the segmenter claims them through, so the two cannot disagree). ``folded_effect`` has the card's own name as
    "~"; the replacement production of "if ..., add ... instead" is built by the line grammar below."""
    fields: dict[str, Any] = {}
    for sentence in split_sentences(folded_effect)[1:]:
        replacement = instead_rider(sentence, name)
        same_type = INSTEAD_SAME_TYPE_RE.match(replacement.clause) if replacement is not None else None
        if same_type is not None:
            fields["instead_same_type"], fields["instead_when"] = int(same_type.group("n")), replacement.condition
        elif replacement is not None:
            built = _parse_mana_ability_lines(f"{{T}}: Add {instead_production_clause(replacement.clause)}.", name)
            if built:
                fields["instead"], fields["instead_when"] = built[0], replacement.condition
        shared = opponents_life_rider(sentence, name)
        if shared is not None:
            fields["opponents_gain_life"] = shared
        each_loses = each_player_loses_life_rider(sentence, name)
        if each_loses is not None:
            fields["each_player_loses_life"] = each_loses
        life = life_rider(sentence, name)
        if life is not None:
            fields["gain_life"], fields["gain_life_when"] = life.amount, life.condition
        cards = draw_rider(sentence, name)
        if cards is not None:
            fields["draw_cards"] = cards
        if delayed_draw_rider(sentence, name):
            fields["delayed_draw_cards"] = 1
        counter_kind = exhaustion_sacrifice_rider(sentence, name)
        if counter_kind is not None:
            fields["sacrifice_when_no_counters"] = counter_kind
    return fields


def _tag_line_abilities(produced: list["ManaAbility"], skips_untap: bool, extras: dict[str, Any]) -> None:
    """Apply the line-wide riders (`skips_next_untap`, `_line_riders`) to every ability the line produced."""
    for ability in produced:
        if skips_untap:
            ability.skips_next_untap = True
        for key, value in extras.items():
            if key == "instead_same_type":
                # "... add N mana of that type instead": this very ability, N times over (RULE 608.2c).
                ability.instead = dataclass_replace(
                    ability, amount_selector={"kind": "literal", "n": value}, instead=None, instead_when=None,
                )
            else:
                setattr(ability, key, value)


def _parse_mana_ability_lines(
    text: str, name: Optional[str], want_hand_exile: bool = False
) -> list[ManaAbility]:
    """`ManaAbility`s from each ``<cost>: Add …`` line in ``text`` — the
    line-based core `parse_mana_abilities`/`hand_mana_abilities` and
    `parse_mana_abilities`' Leveler block-splitting both funnel through, so
    a card with more than one line doesn't have one line's cost bleed into
    another's production. RULE 605.1a's "no target" requirement is enforced
    per line — a line whose effect mentions "target" is skipped entirely
    (never a mana ability, whatever it produces).

    ``want_hand_exile`` selects *which* lines: ``False`` (the default,
    `parse_mana_abilities`' battlefield tap-for-mana path) keeps only lines
    whose cost is *not* "Exile this card from your hand" (Elvish/Simian
    Spirit Guide — never activatable from the battlefield, since it's a
    hand-zone-only cost, not a target of `GameEngine.tap_for_mana` at all);
    ``True`` (`hand_mana_abilities`) inverts that, keeping only the
    hand-exile lines.
    """
    abilities: list[ManaAbility] = []
    # The abilities the previous line produced and whether it carried the untap-skip rider (every `continue` below
    # leaves the line's abilities in `abilities`, so the tag is applied when the next line starts and after the loop).
    line_start, line_skips_untap, line_extras = 0, False, {}
    # RULE 207.2: reminder text cannot introduce a target or a quoted grant.
    for line in strip_reminder_text(text).split("\n"):
        _tag_line_abilities(abilities[line_start:], line_skips_untap, line_extras)
        line_start, line_skips_untap, line_extras = len(abilities), False, {}
        # RULE 207.2c: an ability word ("Federation — {5}, {T}: Add …", Starfleet Academy) has no rules meaning.
        line = _FEDERATION_LABEL_RE.sub("", line.strip(), count=1)
        station = _STATION_TIER_RE.match(line)
        if station is not None:
            for ability in _parse_mana_ability_lines(station.group("body"), name, want_hand_exile):
                ability.min_charge = int(station.group("n"))
                abilities.append(ability)
            continue
        once = _ONCE_PER_GAME_LABEL_RE.match(line)
        if once is not None:
            # RULE 702.177a "Exhaust — <cost>: Add …" (Loot, the Pathfinder):
            # the label is a once-per-game activation cap on the ability it
            # fronts, not part of its cost.
            for ability in _parse_mana_ability_lines(line[once.end():], name, want_hand_exile):
                ability.cost.once_per_game = True
                abilities.append(ability)
            continue
        if '"' in line:
            # A granted-ability description quoted inside another line
            # ("Each creature you control with a counter on it has '{T}:
            # Add {G}.'", Rishkar) — that ability belongs to whatever it's
            # granted to, not this card itself (RULE 613.7f grants are
            # hand-authored in `game/card_catalogue`, not auto-parsed
            # here); skip so it doesn't get mis-attributed as this card's
            # own mana ability.
            continue
        cost_text, sep, effect_text = line.partition(":")
        if not sep:
            continue
        # ENG-51: the cost grammar reads the source as "~" ("{T}, Exile Black
        # Tulip" → "Exile ~"), the way the oracle normalizer spells it.
        cost_text = _self_named_as_tilde(cost_text, name)
        effect_text = effect_text.strip()
        spend_rider, next_cast_rider = _counter_mana_riders(effect_text)
        folded_effect = _fold_self_name(effect_text, name)
        line_skips_untap = SKIP_NEXT_UNTAP_RIDER_RE.search(folded_effect) is not None
        line_extras = _line_riders(folded_effect, name)
        # RULE 605.3b / 608.2c: only complete, unconditional rider sentences.
        # A spend-trigger's "When ... , put ..." is not an immediate placement.
        counter_match = SOURCE_COUNTER_RIDER_RE.search(folded_effect)
        player_match = PLAYER_COUNTER_RIDER_RE.search(effect_text)
        counter_before = bool(counter_match and counter_match.start() < folded_effect.lower().find("add "))
        if _TARGET_RE.search(effect_text) or _TARGET_RE.search(cost_text):
            continue  # RULE 605.1a — a targeted ability is never a mana ability
        if _EXILED_CREATURE_MV_ADD_RE.search(effect_text):
            cost = parse_activation_cost(cost_text)
            _apply_mana_activation_limit(cost, folded_effect)
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                options=[{color: 1} for color in _ALL_COLORS],
                amount_selector={"kind": "cost_exiled_creature_mv_plus_one"},
                restriction=_parse_restriction(effect_text),
            ))
            continue
        if _COLORS_AMONG_PERMANENTS_RE.search(effect_text):
            # Its own "add one mana of **that** color" clause is a pronoun,
            # not an `_ADD_CLAUSE_RE`-shaped literal colour/count — and
            # mid-sentence lowercase "add" wouldn't match that regex's
            # capital-A anyway — so this is checked (and dispatched)
            # standalone, ahead of the generic ``add_match`` gate below.
            cost = parse_activation_cost(cost_text)
            _apply_mana_activation_limit(cost, folded_effect)
            if cost.exile_self_from_hand != want_hand_exile:
                continue
            rad_match = _SELF_RAD_COUNTERS_RE.search(effect_text)
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                color_selector="colors_among_permanents_you_control",
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        type_produce_match = _LAND_TYPE_COULD_PRODUCE_RE.search(effect_text)
        if type_produce_match is not None:
            cost = parse_activation_cost(cost_text)
            _apply_mana_activation_limit(cost, folded_effect)
            if cost.exile_self_from_hand != want_hand_exile:
                continue
            rad_match = _SELF_RAD_COUNTERS_RE.search(effect_text)
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                color_selector=f"types_{type_produce_match.group('qualifier').lower()}s_you_control_could_produce",
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        legendary_match = _LEGENDARY_AMONG_RE.search(effect_text)
        if legendary_match is not None:
            # Same reason as `_COLORS_AMONG_PERMANENTS_RE` above: dispatched
            # standalone, ahead of the generic `_ADD_CLAUSE_RE`/`_parse_clause`
            # path, so its qualifying clause isn't swallowed by the bare
            # "any color" substring check in `_parse_clause`.
            cost = parse_activation_cost(cost_text)
            _apply_mana_activation_limit(cost, folded_effect)
            if cost.exile_self_from_hand != want_hand_exile:
                continue
            rad_match = _SELF_RAD_COUNTERS_RE.search(effect_text)
            kind = (
                "colors_of_legendary_permanents_you_control"
                if legendary_match.group("scope") == "permanents"
                else "colors_of_legendary_creatures_planeswalkers_you_control"
            )
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                color_selector=kind,
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        land_produce_match = _LAND_COULD_PRODUCE_RE.search(effect_text)
        if land_produce_match is not None:
            cost = parse_activation_cost(cost_text)
            _apply_mana_activation_limit(cost, folded_effect)
            if cost.exile_self_from_hand != want_hand_exile:
                continue
            rad_match = _SELF_RAD_COUNTERS_RE.search(effect_text)
            scope = "opponents" if "opponent" in land_produce_match.group("scope") else "you"
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                color_selector=f"colors_lands_{scope}_control_could_produce",
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        if _COMMANDER_IDENTITY_ADD_RE.search(effect_text):
            # Dispatched standalone, ahead of the generic `_ADD_CLAUSE_RE`/
            # `_parse_clause` path, so its "any color" substring isn't
            # swallowed into an unconditional five-colour menu — same reason
            # as `_LEGENDARY_AMONG_RE`/`_LAND_COULD_PRODUCE_RE` above. The
            # amount is always 1 for every real printing of this phrase
            # (Command Mine's "add two … instead" is a conditional override
            # we don't model — its leading "add one" clause is what matches
            # here); `resolve_options` builds the colour menu off
            # `continuous.commander_color_identity`.
            cost = parse_activation_cost(cost_text)
            _apply_mana_activation_limit(cost, folded_effect)
            if cost.exile_self_from_hand != want_hand_exile:
                continue
            rad_match = _SELF_RAD_COUNTERS_RE.search(effect_text)
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                color_selector="colors_in_commanders_color_identity",
                # MEC-175: "two mana of any color in your commander's color identity" (Command Mine's replacement).
                amount_selector=_literal_amount(effect_text),
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        if _ADD_X_ANY_ONE_COLOR_RE.fullmatch(effect_text.strip()):
            # ENG-51: "{T}, Sacrifice X Goats: Add X mana of any one color.
            # You gain X life." (Springjack Pasture) — X is announced on
            # activation, sizing both the sacrifice and the mana.
            cost = parse_activation_cost(cost_text)
            if cost.exile_self_from_hand != want_hand_exile:
                continue
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                options=[{color: 1} for color in _ALL_COLORS],
                x_scaled=True,
                gain_life_x="gain x life" in effect_text.lower(),
                any_combination="any combination" in effect_text.lower(),
            ))
            continue
        add_match = _ADD_CLAUSE_RE.search(effect_text)
        if add_match is None:
            continue
        cost = parse_activation_cost(cost_text)
        _apply_mana_activation_limit(cost, folded_effect)
        if cost.exile_self_from_hand != want_hand_exile:
            continue
        rad_match = _SELF_RAD_COUNTERS_RE.search(effect_text)
        add_clause = add_match.group(1).strip()
        # RULE 602.2b: the same announced X pays the storage counters and sets production.
        counter_x = bool(
            cost.remove_counters and cost.remove_counters[1] == REMOVE_COUNTERS_X
            and SELF_COUNTER_X_COST_RE.search(cost_text) and X_COUNTER_MANA_RE.fullmatch(add_clause)
        )
        combination_match = _parse_combination_selector(add_clause, name, announced_x=counter_x)
        if combination_match is not None:
            combination_selector, combination_colors = combination_match
            damage_match = _SELF_DAMAGE_RE.search(folded_effect)
            damage_unless_match = _SELF_DAMAGE_UNLESS_SUBTYPE_RE.search(effect_text)
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                options=[{color: 1} for color in (combination_colors or _ALL_COLORS)],
                amount_selector=combination_selector,
                x_scaled=counter_x,
                any_combination=True,
                self_damage=int(damage_match.group(1)) if damage_match else 0,
                self_damage_unless_subtype=damage_unless_match.group("subtype") if damage_unless_match else None,
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        chosen = _CHOSEN_COLOR_ADD_RE.match(add_match.group(1).strip())
        if chosen is not None:
            token = chosen.group("n").lower()
            amount = int(token) if token.isdigit() else _ANY_COLOR_COUNT_WORDS.get(token, 1)
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                options=[{_CHOSEN_COLOR_KEY: amount}],
                color_selector="chosen_color",
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        if _IMPRINTED_COLOR_ADD_RE.match(add_match.group(1).strip()):
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                color_selector="imprinted_card_colors",
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        if _DEVOTION_CHOSEN_COLOR_ADD_RE.match(add_match.group(1).strip()):
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                color_selector="devotion_to_chosen_color",
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        counted = _COUNTED_CHOSEN_COLOR_ADD_RE.match(add_match.group(1).strip())
        counted_selector = parse_amount_phrase(counted.group("amount")) if counted is not None else None
        if counted_selector is not None:
            abilities.append(ManaAbility(
                spend_rider=spend_rider, next_cast_rider=next_cast_rider,
                source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
                source_counters_before_mana=counter_before,
                player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
                cost=cost,
                options=[{color: 1} for color in _ALL_COLORS],
                amount_selector={"kind": "count_selector", "selector": counted_selector},
                self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
                restriction=_parse_restriction(effect_text),
            ))
            continue
        base_clause, selector = _peel_amount_selector(add_match.group(1), name)
        options = _dedupe(_parse_clause(base_clause))
        if not options:
            continue
        damage_match = _SELF_DAMAGE_RE.search(folded_effect)
        damage_unless_match = _SELF_DAMAGE_UNLESS_SUBTYPE_RE.search(effect_text)
        abilities.append(ManaAbility(
            spend_rider=spend_rider, next_cast_rider=next_cast_rider,
            source_counters={counter_match.group("kind").lower(): _rad_count_of(counter_match)} if counter_match else {},
            source_counters_before_mana=counter_before,
            player_counters={player_match.group("kind").lower(): _rad_count_of(player_match)} if player_match else {},
            cost=cost,
            options=options,
            amount_selector=selector,
            amount_from_sacrificed_creature=bool(selector and selector["kind"] == COST_SACRIFICED_MV_KIND),
            self_damage=int(damage_match.group(1)) if damage_match else 0,
            self_damage_unless_subtype=damage_unless_match.group("subtype") if damage_unless_match else None,
            self_rad_counters=_rad_count_of(rad_match) if rad_match else 0,
            restriction=_parse_restriction(effect_text),
        ))
    _tag_line_abilities(abilities[line_start:], line_skips_untap, line_extras)
    for ability in abilities:
        if ability.source_counters_before_mana:
            ability.unscaled_options = [dict(opt) for opt in ability.options]
    # ENG-51: a cost part the grammar can't read would never be charged, so
    # the mana ability would be cheaper than printed — refuse it instead. A
    # planeswalker's "+1: Add {R}{R}" line is a loyalty ability, read elsewhere.
    return [
        ability for ability in abilities
        if not ability.cost.unrecognized or _LOYALTY_COST_RE.fullmatch(ability.cost.raw or "")
    ]


#: A Leveler tier header ("LEVEL 1-4"/"LEVEL 5+"), matched case-insensitively
#: against *raw* (non-normalized) oracle text — `_parse_mana_ability_lines`
#: needs the original casing (``_ADD_CLAUSE_RE`` etc. are case-sensitive),
#: unlike `parser/oracle/catalogue/levels.split_leveler_blocks`, which only
#: ever sees already-lowercased `normalize()` output.
_LEVEL_TIER_RAW_RE = re.compile(LEVEL_TIER_RE.pattern, re.IGNORECASE)


def _split_leveler_blocks_raw(text: str) -> tuple[list[str], list[tuple[int, Optional[int], list[str]]]]:
    """`levels.split_leveler_blocks`, but on raw (mixed-case) oracle text."""
    preamble: list[str] = []
    blocks: list[tuple[int, Optional[int], list[str]]] = []
    current: Optional[tuple[int, Optional[int], list[str]]] = None
    # RULE 207.2: reminder text cannot introduce a target or a quoted grant.
    for line in strip_reminder_text(text).split("\n"):
        match = _LEVEL_TIER_RAW_RE.match(line.strip())
        if match is not None:
            if current is not None:
                blocks.append(current)
            lo = int(match.group("lo"))
            hi = None if match.group("plus") else int(match.group("hi"))
            current = (lo, hi, [])
        elif current is not None:
            current[2].append(line)
        else:
            preamble.append(line)
    if current is not None:
        blocks.append(current)
    return preamble, blocks


def parse_mana_abilities(card: Any) -> list[ManaAbility]:
    """Every mana ability (RULE 605) `card` prints, cost and production both.

    Line-based: each ``<cost>: Add …`` line becomes its own `ManaAbility`.
    A basic land's colour comes from its type line, not oracle text, so it
    gets a synthetic ``{T}``-only ability instead.

    A Leveler (RULE 711.4c, ``card.is_leveler``) has its own mana ability
    (if any) nested inside a specific ``LEVEL n-m``/``n+`` tier — e.g.
    Joraga Treespeaker's "{T}: Add {G}{G}." only while ``LEVEL 1-4``'s
    counter range holds; at level 0 (before levelling up at all) or level 5+
    it has none of its own printed there (level 5+ instead *grants* the
    ability to Elves, an unrelated layer-6 static effect, already gated).
    Each block is parsed on its own body text and tagged with that tier's
    ``min_level``/``max_level`` (`mana_abilities_for` filters by them); any
    preamble text before the first tier (rare, but not disallowed) stays
    unconditional, same as a non-Leveler card.
    """
    basic = _basic_options(card)
    name = getattr(card, "name", None)
    raw_text = getattr(card, "oracle_text", "") or ""
    if basic:
        # RULE 305.6: the basic land type's own mana ability comes from the type line. BUG-85: a land of that type may
        # print mana lines of its own (Murmuring Bosk, a Forest with "{T}: Add {W} or {B}"); its reminder-text line is
        # stripped, so a plain basic or a typed dual parses to nothing extra.
        return [ManaAbility(cost=ActivationCost(taps_self=True), options=basic),
                *_parse_mana_ability_lines(raw_text, name)]

    if getattr(card, "is_leveler", False):
        preamble_lines, blocks = _split_leveler_blocks_raw(raw_text)
        abilities = _parse_mana_ability_lines("\n".join(preamble_lines), name)
        for lo, hi, body_lines in blocks:
            for ability in _parse_mana_ability_lines("\n".join(body_lines), name):
                ability.min_level = lo
                ability.max_level = hi
                abilities.append(ability)
        return abilities

    return _parse_mana_ability_lines(raw_text, name)


def _leveler_tier_active(obj: Any, ability: ManaAbility) -> bool:
    """Whether ``obj``'s own ``level`` counter is within ``ability``'s
    Leveler tier (RULE 711.4c) — unconditionally ``True`` for a non-Leveler
    ability (``min_level``/``max_level`` both ``None``). Mirrors
    `game/continuous.py`'s identical static-effect gate."""
    if ability.min_charge is not None:
        charge = obj.counters.get("charge", 0) if hasattr(obj, "counters") else 0
        if charge < ability.min_charge:
            return False
    if ability.min_level is None and ability.max_level is None:
        return True
    n = obj.counters.get("level", 0) if hasattr(obj, "counters") else 0
    if ability.min_level is not None and n < ability.min_level:
        return False
    if ability.max_level is not None and n > ability.max_level:
        return False
    return True


def _derived_basic_mana_options(obj: Any) -> list[dict[str, int]]:
    """RULE 305.6: a land with a basic land type has that type's intrinsic
    mana ability, even when the type came from another effect rather than
    being printed — Urborg, Tomb of Yawgmoth/Yavimaya, Cradle of Growth's
    "is a Swamp/Forest in addition to its other land types", or the single
    basic type a RULE 613.5 full overwrite (Blood Moon) leaves a land with.

    Read off `continuous.has_subtype`, i.e. the object's *final*,
    already timestamp-resolved subtype set (`continuous.py`'s layer-4 loop),
    rather than a hand-paired ``grant_mana_ability`` spec tied to one
    particular card's clause — so this stays correct however an additive
    grant (Urborg/Yavimaya) and a full overwrite (Blood Moon) stack, in
    either order, without the two mechanisms needing to be kept in sync by
    hand. Skips any basic type already on the card's own printed type line —
    `parse_mana_abilities`/`_basic_options` already cover that.
    """
    if not getattr(obj, "is_land", False) or getattr(obj, "_intrinsic_mana_lost", False):
        return []
    printed_type_line = (getattr(obj.card, "type_line", "") or "").lower()
    produced: list[dict[str, int]] = []
    for basic_name, color in BASIC_LAND_MANA.items():
        # RULE 612.3: a text-changed type line no longer carries its printed basic types, so none is "already covered".
        if basic_name.lower() in printed_type_line and not getattr(obj, "_text_changed_types", False):
            continue
        if continuous.has_subtype(obj, basic_name):
            produced.append({color: 1})
    return produced


def mana_abilities_for(obj: Any, state: Optional[Any] = None, *, resolve_amounts: bool = True) -> list[ManaAbility]:
    """`parse_mana_abilities` for a `GameObject`, folding in layer-6 grants
    (RULE 613.7f — "Elves you control have '{T}: Add {B}.'") as plain
    ``{T}``-only abilities, and resolving each one's `amount_selector`
    against ``state`` (``None`` leaves a variable amount at its
    conservative 1x default). A Leveler's own tier-gated mana ability
    (`_leveler_tier_active`) is included only while ``obj``'s current
    ``level`` counter is in that tier's range — e.g. Joraga Treespeaker's
    "{T}: Add {G}{G}." offers nothing at level 0 (before levelling up) or
    level 5+ (that tier grants the ability to Elves instead, a separate
    layer-6 static effect, not this card's own — already gated correctly)."""
    derived_basic = [
        ManaAbility(cost=ActivationCost(taps_self=True), options=[opt])
        for opt in _derived_basic_mana_options(obj)
    ]
    printed = [
        ManaAbility(
            cost=ability.cost,
            options=resolve_options(ability, obj, state) if resolve_amounts else ability.options,
            amount_selector=ability.amount_selector if ability.source_counters_before_mana or not resolve_amounts else None,
            self_damage=ability.self_damage,
            self_damage_unless_subtype=ability.self_damage_unless_subtype,
            self_rad_counters=ability.self_rad_counters,
            source_counters=dict(ability.source_counters),
            source_counters_before_mana=ability.source_counters_before_mana,
            unscaled_options=[dict(opt) for opt in ability.unscaled_options],
            player_counters=dict(ability.player_counters),
            spend_rider=ability.spend_rider, next_cast_rider=ability.next_cast_rider,
            restriction=ability.restriction,
            any_combination=ability.any_combination,
            color_selector=ability.color_selector,
            x_scaled=ability.x_scaled,
            gain_life_x=ability.gain_life_x,
            skips_next_untap=ability.skips_next_untap,
            amount_from_sacrificed_creature=ability.amount_from_sacrificed_creature,
            instead=ability.instead, instead_when=ability.instead_when,
            gain_life=ability.gain_life, gain_life_when=ability.gain_life_when,
            opponents_gain_life=ability.opponents_gain_life, each_player_loses_life=ability.each_player_loses_life,
            draw_cards=ability.draw_cards, delayed_draw_cards=ability.delayed_draw_cards,
            sacrifice_when_no_counters=ability.sacrifice_when_no_counters,
        )
        for ability in parse_mana_abilities(obj.card)
        # RULE 613.1f / 605.1a: "lose all abilities except mana abilities" leaves every printed mana ability.
        if (not getattr(obj, "loses_all_abilities", False) or getattr(obj, "keeps_mana_abilities", False))
        and _leveler_tier_active(obj, ability)
    ]
    if getattr(obj, "_text_changed_types", False) and printed and printed[0].options == _basic_options(obj.card):
        # RULE 305.6 / 612.3: the printed basic type's intrinsic ability (parsed first) went with the rewritten type.
        printed = printed[1:]
    # RULE 702.177a: a spent "Exhaust — …: Add …" offers nothing again. Its
    # options are blanked rather than the entry dropped, so every later
    # ability keeps the index `tap_for_mana` addresses it by.
    used_once = getattr(obj, "mana_abilities_used_this_game", None)
    if used_once:
        for index, ability in enumerate(printed):
            if ability.cost.once_per_game and index in used_once:
                ability.options = []
    granted = [
        ManaAbility(cost=ActivationCost(taps_self=True), options=[dict(opt)])
        for opt in getattr(obj, "granted_mana_options", [])
    ]
    granted.extend(
        ManaAbility(
            cost=parse_activation_cost(entry["cost"]) if entry.get("cost") else ActivationCost(taps_self=True),
            options=[dict(option) for option in entry.get("options", [])],
            restriction=entry.get("restriction"),
            amount_selector=entry.get("amount_selector"),
            any_combination=bool(entry.get("any_combination", False)),
        )
        for entry in getattr(obj, "_granted_mana_abilities", [])
    )
    for entry, ability in zip(getattr(obj, "_granted_mana_abilities", []), granted[len(granted) - len(getattr(obj, "_granted_mana_abilities", [])):]):
        if entry.get("color_selector") == OWN_COLORS_SELECTOR:
            # RULE 105.2 / 605.1a: "Add one mana of any of this creature's colors" -- the grantee's own colours, read
            # now (a colourless creature has no option, so the ability adds nothing).
            ability.options = [{color: 1} for color in sorted(getattr(obj, "colors", None) or [])]
    for ability in granted:
        if ability.amount_selector is not None and resolve_amounts:
            ability.options = resolve_options(ability, obj, state)
            ability.amount_selector = None
    upgrades = getattr(obj, "granted_mana_ability_upgrades", [])
    if upgrades:
        # MEC-25: an upgraded grant *replaces* a printed ability of the same
        # cost shape rather than adding an independent one alongside it
        # (Goldspan Dragon's Treasures keep exactly one "sacrifice for mana"
        # ability, at the upgraded amount — not two competing ones).
        # ``raw`` (the cost's own source text, e.g. "Sacrifice this token" vs
        # "Sacrifice this artifact") is excluded from the comparison since
        # it differs by wording alone, not by cost shape.
        upgrade_shapes = [_cost_shape(u["cost"]) for u in upgrades]
        printed = [p for p in printed if _cost_shape(p.cost) not in upgrade_shapes]
        granted = granted + [
            ManaAbility(cost=u["cost"], options=[dict(opt) for opt in u["options"]],
                        color_selector=u.get('color_selector'))
            for u in upgrades
        ]
    borrowed = [
        dataclass_replace(ability, options=resolve_options(ability, obj, state) if resolve_amounts else ability.options,
                          amount_selector=ability.amount_selector if ability.source_counters_before_mana or not resolve_amounts else None)
        for ability in getattr(obj, "_borrowed_mana_abilities", [])
    ]
    abilities = printed + granted + borrowed + derived_basic
    if resolve_amounts and state is not None:
        for ability in abilities:
            if ability.color_selector != 'untapped_cost_land_types':
                continue
            choices = []
            for land in state.permanents():
                if not land.is_land or not land.tapped or land.controller_id == obj.controller_id:
                    continue
                # RULE 106.7/602.2: the mana instruction follows both tap
                # and untap costs. Project their characteristic changes
                # without firing events or modifying the live game.
                projected = state.clone()
                projected_land = projected.find_object(land.instance_id)
                projected_source = projected.find_object(obj.instance_id)
                projected_land.tapped = False
                projected_source.tapped = True
                continuous.recompute(projected)
                types = mana_types_a_land_could_produce(projected_land, projected)
                for mana in ([{color: 1} for color in sorted(types)] if types else [{}]):
                    choices.append({'instance_id': land.instance_id, 'zone_incarnation': land.zone_incarnation,
                                    'name': land.name, 'mana': mana})
            ability.cost_land_options = choices
            ability.options = [dict(choice['mana']) for choice in choices]
    if state is not None:
        # MEC-138 (RULE 601.2f): "mana abilities of ~ cost an additional 1 life to activate" -- every mana ability the
        # object has, intrinsic land-type ones included, pays the addition as part of its cost, so tapping, the
        # legal-action offer and auto-tap's planning all see one honest cost.
        for ability in abilities:
            additions = continuous.additional_activation_costs(state, obj, is_mana_ability=True, cost=ability.cost)
            if additions:
                ability.cost = ability.cost.with_additional_costs(additions)
    return abilities


def _cost_shape(cost: ActivationCost) -> ActivationCost:
    """``cost`` with its ``raw`` source text blanked, for a "same cost
    shape, different wording" equality check (MEC-25) — ``ActivationCost``
    is a plain dataclass, so `==` already compares every other field
    structurally."""
    return dataclass_replace(cost, raw="")


def hand_mana_abilities(card: Any) -> list[ManaAbility]:
    """RULE 605.1a "Exile this card from your hand: Add …" mana abilities
    (Elvish Spirit Guide, Simian Spirit Guide) — `parse_mana_abilities`'
    hand-zone counterpart, since a card printing only this line is never a
    *battlefield* tap-for-mana source at all (`parse_mana_abilities`
    deliberately excludes it). Not Leveler-block-aware (no observed real
    card pairs the two shapes) and never granted by a layer-6 static
    effect (that grant machinery only ever targets battlefield
    permanents) — both simplifications, same fail-soft convention as the
    rest of this module."""
    name = getattr(card, "name", None)
    raw_text = getattr(card, "oracle_text", "") or ""
    return _parse_mana_ability_lines(raw_text, name, want_hand_exile=True)


def hand_mana_abilities_for(obj: Any, state: Optional[Any] = None) -> list[ManaAbility]:
    """`hand_mana_abilities` for a `GameObject` sitting in a player's hand,
    resolving each one's `amount_selector` against ``state`` the same way
    `mana_abilities_for` does for a battlefield permanent (no observed real
    card needs it — every hand-exile ability prints a fixed amount — kept
    for shape parity rather than special-cased away)."""
    return [
        ManaAbility(
            cost=ability.cost,
            options=resolve_options(ability, obj, state),
            amount_selector=ability.amount_selector if ability.source_counters_before_mana else None,
            self_damage=ability.self_damage,
            self_damage_unless_subtype=ability.self_damage_unless_subtype,
            self_rad_counters=ability.self_rad_counters,
            source_counters=dict(ability.source_counters),
            source_counters_before_mana=ability.source_counters_before_mana,
            unscaled_options=[dict(opt) for opt in ability.unscaled_options],
            player_counters=dict(ability.player_counters),
            spend_rider=ability.spend_rider, next_cast_rider=ability.next_cast_rider,
            restriction=ability.restriction,
            any_combination=ability.any_combination,
        )
        for ability in hand_mana_abilities(obj.card)
    ]


def mana_types_a_land_could_produce(land: Any, state: Any, seen: frozenset = frozenset()) -> set[str]:
    """RULE 106.7: hypothetical production ignores costs and includes replacements.

    A visited path breaks reflection cycles without discarding paths to a
    real producer elsewhere in the land graph.
    """
    key = (land.instance_id, land.zone_incarnation)
    if key in seen:
        return set()
    seen = seen | {key}
    types = set()
    for ability in mana_abilities_for(land, state, resolve_amounts=False):
        hypothetical = dataclass_replace(ability, cost=dataclass_replace(ability.cost, activation_condition=None))
        for option in resolve_options(hypothetical, land, state, _seen_lands=seen):
            total = sum(option.values())
            if ability.cost.taps_self:
                player = state.player_by_id(land.controller_id)
                total *= continuous.mana_production_multiplier_for(state, player)
                override = continuous.mana_type_override_for(state, land, total)
            else:
                override = None
            types.update({override} if override and total > 0 else
                         {color for color, amount in option.items() if amount > 0 and color in 'WUBRGC'})
    return types


def _colors_a_land_could_produce(land: Any, state: Any, seen: frozenset = frozenset()) -> set[str]:
    return mana_types_a_land_could_produce(land, state, seen) & set(_ALL_COLORS)


def resolve_options(ability: ManaAbility, obj: Any, state: Optional[Any] = None, *,
                    _seen_lands: frozenset = frozenset()) -> list[dict[str, int]]:
    """``ability.options`` scaled by its `amount_selector` (if any) against
    ``obj``/``state`` — e.g. Elvish Archdruid's ``{"G": 1}`` base becomes
    ``{"G": 4}`` with four Elves on the battlefield.

    A ``color_selector="chosen_color"`` ability (Throne of Eldraine) instead
    recolours its `_CHOSEN_COLOR_KEY`-parked amount to ``obj.chosen_color``,
    the object's own RULE 601.2b ETB pick — dropping the option entirely
    while no colour has been chosen yet (nothing legal to produce).

    ``"colors_among_permanents_you_control"`` (ENG-27, Bloom Tender) ignores
    ``ability.options`` entirely and builds a single option fresh every call:
    one mana of *each* WUBRG colour currently present among the controller's
    permanents, all at once — not a menu (there is nothing to choose between,
    the outcome is whatever colour set the board happens to have right now),
    so this always returns exactly one option (or none, with no coloured
    permanent in play — the same "produces nothing" shape an empty
    ``options`` list gives `GameEngine.tap_for_mana` everywhere else). With
    no ``state`` (a bare `Card`/`GameObject` query, no battlefield to read)
    this conservatively answers nothing rather than guessing.
    """
    if ability.cost.activation_condition and (
        state is None or not static_conditions.condition_holds(
            ability.cost.activation_condition, state, source=obj,
            controller_id=getattr(obj, "controller_id", None),
        )
    ):
        return []
    if ability.instead is not None and state is not None and static_conditions.condition_holds(
        ability.instead_when, state, source=obj, controller_id=getattr(obj, "controller_id", None),
    ):
        # MEC-175 / RULE 608.2c: "If <condition>, add <mana> instead." -- the replacement production alone resolves.
        replacement = ability.instead
        produced = resolve_options(
            dataclass_replace(replacement, amount_selector=None), obj, state, _seen_lands=_seen_lands,
        )
        if replacement.amount_selector is not None and replacement.color_selector is not None:
            n = _resolve_amount(replacement.amount_selector, obj, state)
            produced = [{color: count * n for color, count in option.items()} for option in produced]
        return produced
    if ability.color_selector == 'untapped_cost_land_types':
        if state is None:
            return []
        # RULE 106.7: hypothetical resolution may choose any opposing land
        # as the cost's referent, even when that cost cannot currently be paid.
        types = set()
        for land in state.permanents():
            if land.is_land and land.controller_id != obj.controller_id:
                types.update(mana_types_a_land_could_produce(land, state, _seen_lands))
        return [{color: 1} for color in sorted(types)]
    if ability.color_selector == "chosen_color":
        chosen = getattr(obj, "chosen_color", None)
        if not chosen:
            return []
        return [
            {chosen: amount for _key, amount in opt.items()}
            for opt in ability.options
        ]
    if ability.color_selector == "colors_among_permanents_you_control":
        if state is None:
            return []
        controller_id = getattr(obj, "controller_id", None)
        colors_present: set[str] = set()
        for permanent in state.permanents():
            if permanent.controller_id != controller_id:
                continue
            colors_present |= (permanent.colors & set(_ALL_COLORS))
        if not colors_present:
            return []
        return [{color: 1 for color in colors_present}]
    if ability.color_selector == "devotion_to_chosen_color":
        # Nykthos, Shrine to Nyx: a menu of every colour the controller has
        # *any* devotion to right now (`continuous.count_selector`'s
        # ``devotion_to_<colour>``), each option's own amount being that
        # same colour's devotion — unlike every other menu in this
        # function, the five options here aren't equal (a plain "any one
        # colour" ability would use ``options`` directly, not this branch).
        # A colour with 0 devotion is a legal but pointless pick (produces
        # nothing), so it's left off the menu, same as every other
        # board-dependent selector above producing nothing correctly.
        if state is None:
            return []
        controller_id = getattr(obj, "controller_id", None)
        result = []
        for letter, word in _WUBRG_WORDS.items():
            amount = continuous.count_selector(state, controller_id, f"devotion_to_{word}")
            if amount > 0:
                result.append({letter: amount})
        return result
    if ability.color_selector == "imprinted_card_colors":
        # RULE 702.45-adjacent Imprint (MEC-17, Chrome Mox): "Add one mana
        # of any color in the exiled card's color identity" — a genuine
        # *menu*, unlike ``colors_among_permanents_you_control``'s
        # aggregate: one option per colour, mutually exclusive, the same
        # shape a plain dual land's ``options`` already is. Reads
        # `GameObject.linked_exile_id` (stamped by `ImprintEffect`) fresh
        # every call, so a future un-imprint/re-imprint stays correct with
        # no extra bookkeeping; no card imprinted at all, or a colourless
        # one, both correctly produce nothing (RULE 105.2a colourless is
        # not a colour to choose from).
        if state is None:
            return []
        from .linked_exile import remembered_cards
        colors: set[str] = set()
        for imprinted in remembered_cards(state, obj):
            colors |= set(effective_colors(imprinted)) & set(_ALL_COLORS)
        return [{color: 1} for color in sorted(colors)]
    if ability.color_selector in (
        "colors_of_legendary_permanents_you_control",
        "colors_of_legendary_creatures_planeswalkers_you_control",
    ):
        # Mox Amber/Plaza of Heroes: a menu built fresh off the controller's
        # own legendary permanents' *printed colours* (not colour identity —
        # RULE 105.2a, the same field `colors_among_permanents_you_control`
        # reads), restricted to creatures/planeswalkers for Mox Amber, any
        # legendary permanent for Plaza of Heroes. Correctly produces
        # nothing with no qualifying permanent in play, same shape as every
        # other board-dependent selector here.
        if state is None:
            return []
        controller_id = getattr(obj, "controller_id", None)
        creatures_planeswalkers_only = ability.color_selector.endswith(
            "creatures_planeswalkers_you_control"
        )
        colors_present: set[str] = set()
        for permanent in state.permanents():
            if permanent.controller_id != controller_id or not permanent.is_legendary:
                continue
            if creatures_planeswalkers_only and not (
                permanent.is_creature or permanent.is_planeswalker
            ):
                continue
            colors_present |= (permanent.colors & set(_ALL_COLORS))
        if not colors_present:
            return []
        return [{color: 1} for color in colors_present]
    if ability.color_selector in (
        "colors_lands_you_control_could_produce",
        "colors_lands_opponents_control_could_produce",
    ):
        # Exotic Orchard/Fellwar Stone/Harvester Druid: a menu built from
        # whatever colours the qualifying lands could *actually* tap for
        # right now (`_colors_a_land_could_produce`), not their printed
        # colour identity — a land's own mana ability is what "could
        # produce" means here (RULE 605.1a).
        if state is None:
            return []
        controller_id = getattr(obj, "controller_id", None)
        opponents_scope = ability.color_selector.startswith("colors_lands_opponents")
        colors_present = set()
        for permanent in state.permanents():
            if not permanent.is_land:
                continue
            same_controller = permanent.controller_id == controller_id
            if same_controller == opponents_scope:
                continue
            colors_present |= _colors_a_land_could_produce(permanent, state, _seen_lands)
        if not colors_present:
            return []
        return [{color: 1} for color in colors_present]
    if ability.color_selector in ("types_lands_you_control_could_produce", "types_gates_you_control_could_produce"):
        # BUG-85 (RULE 106.7): Reflecting Pool/Naga Vitalist/Plaza of Harmony. The menu is every mana type, colourless
        # included, that a qualifying land of the controller could produce. The source itself is among the lands but
        # contributes only through the cycle guard, so a lone Reflecting Pool produces nothing.
        if state is None:
            return []
        controller_id = getattr(obj, "controller_id", None)
        gates_only = ability.color_selector == "types_gates_you_control_could_produce"
        types_present: set[str] = set()
        for permanent in state.permanents():
            if not permanent.is_land or permanent.controller_id != controller_id:
                continue
            if gates_only and "gate" not in continuous.derived_subtype_words(permanent):
                continue
            types_present |= mana_types_a_land_could_produce(permanent, state, _seen_lands)
        return [{mana_type: 1} for mana_type in sorted(types_present)]
    if ability.color_selector == "colors_in_commanders_color_identity":
        # Arcane Signet/Command Tower/Commander's Sphere/Path of Ancestry/…:
        # a menu of exactly the WUBRG colours in this controller's
        # commander(s)' RULE 903.4 colour identity
        # (`continuous.commander_color_identity`), not all five. A
        # colourless-identity commander, a non-Commander game with no
        # commander at all, or a bare `Card`/`GameObject` query with no
        # ``state`` → produces nothing, the same shape every other
        # board-dependent selector here uses.
        if state is None:
            return []
        controller_id = getattr(obj, "controller_id", None)
        if controller_id is None:
            return []
        identity = continuous.commander_color_identity(state, controller_id) & set(_ALL_COLORS)
        if not identity:
            return []
        return [{color: 1} for color in sorted(identity)]
    if ability.amount_selector is None:
        return [dict(opt) for opt in ability.options]
    n = _resolve_amount(ability.amount_selector, obj, state) + ability.amount_selector.get("plus", 0)
    return [{color: count * n for color, count in opt.items()} for opt in ability.options]


def _resolve_amount(selector: dict[str, Any], obj: Any, state: Optional[Any]) -> int:
    kind = selector["kind"]
    if kind == "literal":
        return selector["n"]
    if kind == "count_selector":
        if state is None:
            return 1
        return continuous.count_selector(state, getattr(obj, "controller_id", None), selector["selector"], source=obj)
    if kind == "greatest_power_control":
        if state is None:
            return 1  # no battlefield to check power against — conservative default
        battlefield = getattr(state, "battlefield", None) or []
        controller = getattr(obj, "controller_id", None)
        powers = [
            getattr(o, "power", 0) or 0
            for o in battlefield
            if getattr(o, "controller_id", None) == controller and getattr(o, "is_creature", False)
        ]
        return max(powers) if powers else 0
    if kind == "power_of_self":
        return max(0, getattr(obj, "power", 0) or 0)
    if kind == "counters_on_self":
        counters = getattr(obj, "counters", None) or {}
        return counters.get(selector["counter"], 0)
    if kind == "count":
        if state is None:
            return 1  # no battlefield to count against — conservative default
        battlefield = getattr(state, "battlefield", None) or []
        subtype = selector.get("subtype")
        if selector["scope"] == "control":
            controller = getattr(obj, "controller_id", None)
            pool = [o for o in battlefield if getattr(o, "controller_id", None) == controller]
        else:
            pool = list(battlefield)
        if subtype is None:
            return sum(1 for o in pool if getattr(o, "is_creature", False))
        return sum(1 for o in pool if continuous.has_subtype(o, subtype))
    return 1


def mana_options_for(obj: Any, state: Optional[Any] = None) -> list[dict[str, int]]:
    """``mana_options`` for a `GameObject`, folding in layer-6 grants and
    resolving variable amounts against ``state`` when given. Duck-typed: any
    object with ``.card``, ``.controller_id`` and ``.granted_mana_options``
    works, so tests can pass a bare stub.
    """
    options: list[dict[str, int]] = []
    for ability in mana_abilities_for(obj, state):
        options.extend(ability.options)
    return _dedupe(options)


def _basic_options(card: Any) -> list[dict[str, int]]:
    type_line = getattr(card, "type_line", "") or ""
    name = getattr(card, "name", "") or ""
    produced: list[dict[str, int]] = []
    for basic_name, color in BASIC_LAND_MANA.items():
        # A basic land *type* (or the exact basic name) grants that colour.
        if basic_name in type_line or name == basic_name:
            produced.append({color: 1})
    return produced


def _parse_clause(clause: str) -> list[dict[str, int]]:
    if TWO_DISTINCT_MANA_RE.fullmatch(clause.strip()):
        # RULE 106.1a / 605.3b: choose two distinct colors as the ability resolves.
        return [{first: 1, second: 1} for first, second in combinations(_ALL_COLORS, 2)]
    lowered = clause.lower()
    if any(phrase in lowered for phrase in _ANY_COLOR_PHRASES):
        # "one mana of any colour" / "three mana of any one colour" / "X
        # mana of any one colour" — one single-colour option each (the
        # payer picks the colour), scaled by any *fixed* leading count
        # (the "X"/variable case has already been peeled off by
        # `_peel_amount_selector` before this runs, so its own base clause
        # never matches `_ANY_COLOR_COUNT_RE` and safely falls back to 1).
        count_match = _ANY_COLOR_COUNT_RE.match(clause.strip())
        amount = 1
        if count_match:
            token = count_match.group("n").lower()
            amount = int(token) if token.isdigit() else _ANY_COLOR_COUNT_WORDS.get(token, 1)
        return [{color: amount} for color in _ALL_COLORS]

    options: list[dict[str, int]] = []
    for alternative in _ALTERNATIVE_SPLIT_RE.split(clause):
        pips = _PIP_RE.findall(alternative)
        if not pips:
            continue
        counts: dict[str, int] = {}
        for pip in pips:
            counts[pip] = counts.get(pip, 0) + 1
        options.append(counts)
    return options


def _dedupe(options: list[dict[str, int]]) -> list[dict[str, int]]:
    seen: set[tuple] = set()
    unique: list[dict[str, int]] = []
    for option in options:
        key = tuple(sorted(option.items()))
        if key not in seen:
            seen.add(key)
            unique.append(option)
    return unique


def validate_color_split(
    split: dict[str, int], total: int, allowed_colors: Optional[Iterable[str]] = None
) -> dict[str, int]:
    """A player's chosen colour distribution for an "any combination of
    colours" mana ability (`ManaAbility.any_combination`) — every key must
    be a real WUBRG colour (no printed "any combination" ability produces
    colourless), every value a non-negative int, and the values must sum to
    exactly ``total`` (the ability's resolved amount, e.g. Selvala's X).
    ``allowed_colors`` narrows the legal key set further, for a *restricted*
    combination ability that only prints a subset of WUBRG (Vivi Ornitier's
    "any combination of {U} and/or {R}" — `ManaMixin.tap_for_mana` passes
    the colours already keying `ability.options`, one per allowed colour);
    ``None`` (the default) keeps the pre-existing full-WUBRG check, for the
    generic "any combination of colours" shape. Raises ``ValueError``
    otherwise; `GameEngine.tap_for_mana` surfaces that as an illegal action,
    same as any other invalid choice. Zero-count colours are dropped from
    the returned dict (so it composes cleanly with `ManaPool.add_many`)."""
    legal_colors = set(allowed_colors) if allowed_colors is not None else set(_ALL_COLORS)
    cleaned: dict[str, int] = {}
    for color, count in split.items():
        if color not in legal_colors:
            raise ValueError(f"invalid mana colour in combination split: {color!r}")
        count = int(count)
        if count < 0:
            raise ValueError(f"invalid mana amount in combination split: {count!r}")
        if count:
            cleaned[color] = count
    if sum(cleaned.values()) != total:
        raise ValueError(f"combination split must total {total}, got {sum(cleaned.values())}")
    return cleaned


def option_label(option: dict[str, int]) -> str:
    """A short glyph label for a production option, e.g. "🟢" or "⟡⟡"."""
    glyph = {"W": "⚪", "U": "🔵", "B": "⚫", "R": "🔴", "G": "🟢", "C": "⟡"}
    parts: list[str] = []
    for color in ("C", "W", "U", "B", "R", "G"):
        parts.append(glyph[color] * option.get(color, 0))
    return "".join(parts) or "—"
