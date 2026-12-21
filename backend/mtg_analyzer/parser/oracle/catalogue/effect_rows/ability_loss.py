"""`<object> loses all abilities` (PAR-214): the one-shot RULE 613.7f ability removal over the shared object phrase.

Only the singular operation lives here. A plural, group, pronoun or ``~`` operand reaches it through
`catalogue.object_phrase.object_phrase_specs`, which rewrites the operand to "target `<noun>`", asks the handler table for
this one-target row and composes the iteration/reference around its IR (PAR-210). The row parks the existing
`remove_all_abilities` static with `grant_until`, so the layer engine (RULE 613.1f, 613.7f) -- not the parser -- does the
removal; a "has base power and toughness N/M" rider on the same subject is a second static on the same chosen object.
"""

from __future__ import annotations

import re
from typing import Optional

from ..duration_phrase import FIXED_DURATION_PATTERN, FIXED_DURATIONS
from .....models.cards.creature_types import CREATURE_SUBTYPES
from ..subtype_vocabulary import SUBTYPES
from ..subgrammars import (
    COLOR_LETTERS,
    resolve_target_creature_state_filter,
    resolve_target_kind,
    target_is_optional,
    target_kind_allowed,
    target_quality_filter,
    TARGET,
)
from ...spec import EffectSpec
from ..named_groups import battlefield_group, OF_OPPONENTS, OF_YOU
from .shared import compile_clause, EffectHandler

#: Kinds the layer-6 removal can address: permanents on the battlefield, never a player or a spell.
_LOSING_KINDS = (
    "creature", "permanent", "nonland_permanent", "artifact", "artifact_or_creature", "land", "enchantment",
    "creature_or_planeswalker", "planeswalker", "artifact_creature_or_planeswalker", "artifact_or_enchantment",
)
#: RULE 611.2c: an effect with no stated duration lasts for the rest of the game (what `game/durations.py` calls it).
_NO_DURATION = "rest_of_game"
#: RULE 611.2b: "for as long as ~ remains on the battlefield" is the `source_on_battlefield` condition of a
#: `for_as_long_as` duration (`game/static_conditions.py`).
_WHILE_SOURCE_ON_BATTLEFIELD = "for as long as ~ remains on the battlefield"

_COLOR_WORD = "|".join(sorted(COLOR_LETTERS, key=len, reverse=True))
#: "... and becomes a green Elk creature with base power and toughness 3/3": the colour(s), the creature type(s) and the
#: layer-7b base power/toughness all replace what the object had (RULE 205.1a, 613.1d-f). "creature" is optional
#: because the object already is one; the clause is only claimed for a creature subject (see `_loses_target`).
_BECOMES = (
    rf" and becomes an? (?P<colors>(?:colorless|(?:{_COLOR_WORD})(?: and (?:{_COLOR_WORD}))*) )?"
    r"(?P<kinds>[a-z]+(?: [a-z]+)?) with base power and toughness (?P<bp>\d+)/(?P<bt>\d+)"
)
#: PAR-342 (Curious Colossus): ", becomes a Coward in addition to its other types, and has base power and toughness 1/1" --
#: the creature type is *added* (RULE 205.3m, layer 4), the base P/T is layer 7b, the ability removal layer 6.
_BECOMES_IN_ADDITION = (
    r"(?P<inadd>, becomes an? (?P<addtype>[a-z]+) in addition to its other types, "
    r"and has base power and toughness (?P<p3>\d+)/(?P<t3>\d+))"
)
_TAIL = (
    r"loses all abilities"
    rf"(?:(?P<pt> and has base power and toughness (?P<p>\d+)/(?P<t>\d+))|(?P<becomes>{_BECOMES})|{_BECOMES_IN_ADDITION})?"
    rf"(?: (?P<dur>{FIXED_DURATION_PATTERN}|{_WHILE_SOURCE_ON_BATTLEFIELD}))?"
)
_LOSES_TARGET_RE = compile_clause(rf"{TARGET} {_TAIL}")
_LOSES_SELF_RE = compile_clause(rf"(?:~|this (?:creature|permanent|artifact|land|enchantment)) {_TAIL}")


def _statics(m: re.Match[str]) -> Optional[list[dict]]:
    statics = [{"type": "remove_all_abilities", "params": {}}]
    if m.group("pt"):
        # `pt_set` is the layer-7b base-power/toughness static the existing "has base power and toughness" row parks.
        statics.append({"type": "pt_set", "params": {
            "power": int(m.group("p")), "toughness": int(m.group("t")), "affects": "self"}})
    if m.group("inadd"):
        addtype = m.group("addtype").capitalize()
        if m.group("addtype") not in CREATURE_SUBTYPES:
            return None  # an unknown word is never guessed to be a creature type
        statics.append({"type": "type_change", "params": {"add_subtypes": [addtype], "affects": "self"}})
        statics.append({"type": "pt_set", "params": {
            "power": int(m.group("p3")), "toughness": int(m.group("t3")), "affects": "self"}})
    if m.group("becomes"):
        extra = _becomes_statics(m)
        if not extra:
            return None
        statics.extend(extra)
    return statics


def _becomes_statics(m: re.Match[str]) -> list[dict]:
    """The creature-type, colour and base-P/T statics of a "becomes a <colour> <Type> creature ..." tail."""
    words = m.group("kinds").lower().split()
    if words[-1] == "creature":
        words.pop()
    if not words or any(word not in SUBTYPES for word in words):
        return []  # an unknown word is never guessed to be a type
    colors = (m.group("colors") or "").lower().replace(" and ", " ").split()
    statics = [{"type": "type_change", "params": {
        "add_types": ["creature"], "set_subtypes": [word.capitalize() for word in words],
        "power": int(m.group("bp")), "toughness": int(m.group("bt")), "affects": "self"}}]
    if colors:
        statics.append({"type": "color_change", "params": {
            "colors": [] if colors == ["colorless"] else [COLOR_LETTERS[c] for c in colors], "set": True,
            "affects": "self"}})
    return statics


def _duration(m: re.Match[str]) -> tuple[str, Optional[dict]]:
    word = (m.group("dur") or "").lower()
    if word == _WHILE_SOURCE_ON_BATTLEFIELD:
        return "for_as_long_as", {"kind": "source_on_battlefield"}
    return (FIXED_DURATIONS[word] if word else _NO_DURATION), None


def _grant(m: re.Match[str], subject: dict) -> Optional[list[EffectSpec]]:
    statics = _statics(m)
    if statics is None:
        return None
    duration, condition = _duration(m)
    params = {"static": statics[0], "duration": duration, **subject}
    if len(statics) > 1:
        params["extra_statics"] = statics[1:]
    if condition:
        params["condition"] = condition
    return [EffectSpec("grant_until", params)]


def _loses_target(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = resolve_target_kind(m.group("target"))
    if not target_kind_allowed(kind, _LOSING_KINDS):
        return None
    if m.group("becomes") and not target_kind_allowed(kind, ("creature",)):
        return None  # a non-creature would also lose its other card types (RULE 205.1a): not modeled, so refused
    # A union of three card types ("artifact, creature, or planeswalker") has no kind of its own and falls back to
    # the all-permanent pool, which would let enchantments and lands be chosen: refuse rather than widen.
    if "permanent" in (kind or "") and "permanent" not in m.group("target").lower():
        return None
    subject: dict = {"target_kind": kind}
    if target_is_optional(m):
        subject["optional"] = True
    narrowing = {**(resolve_target_creature_state_filter(m.group("target")) or {}),
                 **target_quality_filter(m.group("target"))}
    if narrowing:
        subject["creature_filter"] = narrowing
    return _grant(m, subject)


def _loses_group(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    """"[each] creature(s) <you control | your opponents control | target player controls> lose(s) all abilities ...".

    RULE 611.2c: the group is fixed when the effect resolves (``lock_group``), so a creature that enters later is
    unaffected. A "target player controls" group is scoped to the chosen player (`group_controller`, as the land
    animation rows do), written for "you" and evaluated for that player."""
    controller = m.group("controller")
    scoped = controller in ("target player controls", "target opponent controls")
    group = battlefield_group(OF_OPPONENTS if controller == "your opponents control" else OF_YOU, "creature")
    specs = _grant(m, {"target_kind": (("opponent" if controller == "target opponent controls" else "player") if scoped else None), "lock_group": True,
                       **({"group_controller": "target_player"} if scoped else {})})
    if specs is None:
        return None
    params = specs[0].params
    for static in [params["static"], *params.get("extra_statics", [])]:
        static["params"]["affects"] = group
    return specs


def _loses_self(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    if m.group("becomes"):
        return None  # the source may be a noncreature permanent, which would lose its other card types as well
    return _grant(m, {"self_subject": True, "target_kind": None})


_GROUP_TAIL = (_TAIL.replace("loses all", "loses? all").replace(" and has base", " and (?:has|have) base")
               .replace(" and becomes an?", " and becomes? an?")
               .replace(", becomes an?", ", becomes? an?").replace("and has base power and toughness (?P<p3>", "and (?:has|have) base power and toughness (?P<p3>"))
_LOSES_GROUP_RE = compile_clause(
    rf"(?:each )?creatures? (?P<controller>you control|your opponents control|target player controls|target opponent controls) {_GROUP_TAIL}")

#: PAR-342 (Amoeboid Changeling), RULE 205.3m / 702.73: "target creature gains all creature types until end of turn" (it is
#: every creature type, the Changeling reading `static_rows` gives "is every creature type") and "loses all creature types"
#: (its creature types are replaced by none). Layer 4 (RULE 613.1d); a later "gains a creature type" still adds to the set.
_CREATURE_TYPES_RE = compile_clause(
    rf"{TARGET} (?P<verb>gains|loses) all creature types(?: (?P<dur>{FIXED_DURATION_PATTERN}))?"
)


def _creature_types(m: re.Match[str]) -> Optional[list[EffectSpec]]:
    kind = resolve_target_kind(m.group("target"))
    if kind != "creature" or "permanent" in (kind or ""):
        return None
    params = ({"add_subtypes": ["Changeling"]} if m.group("verb") == "gains" else {"set_creature_types": []})
    duration = FIXED_DURATIONS[m.group("dur").lower()] if m.group("dur") else _NO_DURATION
    subject: dict = {"target_kind": kind}
    if target_is_optional(m):
        subject["optional"] = True
    return [EffectSpec("grant_until", {
        "static": {"type": "type_change", "params": params}, "duration": duration, **subject})]


ROWS: list[EffectHandler] = [
    EffectHandler("creature_types_target", _CREATURE_TYPES_RE, _creature_types),
    EffectHandler("loses_all_abilities_self", _LOSES_SELF_RE, _loses_self),
    EffectHandler("loses_all_abilities_group", _LOSES_GROUP_RE, _loses_group),
    EffectHandler("loses_all_abilities_target", _LOSES_TARGET_RE, _loses_target),
]
