"""Statics about a *class of spells* (ENG-76): cost modifiers, "can't be countered" and per-turn cast limits.

All three name the spells they cover the same way a cast trigger does ("creature spells with flying you cast",
"spells your opponents cast", "the first face-down creature spell you cast each turn"), so they read that phrase with
the cast triggers' own grammar (`spell_phrase.parse_spell_class`) and emit its one ``spell_filter`` (a
`combat.matches_object_filter` dict). A new combination of known words needs no row and no param key.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from ...spec import EffectSpec
from ..count_phrase import parse_amount_phrase
from ..spell_phrase import SpellClass, parse_spell_class
from .cost_patterns import self_cost_per, tax_target_alternatives
from .matcher_types import DECLINE, StaticContext, StaticResult

#: "<spells> cost[s] <magnitude> less|more to cast <tail>" (RULE 601.2f). The magnitude is {N}, {X} or coloured symbols.
_SPELL_COST_RE = re.compile(
    r"(?P<spells>(?!.*\bthis spell costs?\b).*?\bspells?\b.*?) costs? "
    r"(?:(?P<mana>(?:\{[^}]+\})+) (?P<dir>less|more)|an additional (?P<life>\d+) life) to cast"
    r"(?: for each (?P<per>[^.]+?)|, where x is (?P<amount>[^.]+?))?"
    r"(?P<uncounterable> and can'?t be countered)?"
    r"(?P<colored_only>\. this effect reduces only the amount of colored mana you pay)?",
    re.IGNORECASE,
)
_COLOR_SYMBOLS_RE = re.compile(r"(?:\{[wubrg]\})+", re.IGNORECASE)
#: "that target <X>" narrows by the chosen targets (RULE 601.2c precedes 601.2f), not by the spell's characteristics.
_THAT_TARGET_RE = re.compile(r"(?P<spells>.+?) that targets? (?P<target>.+)")
#: The scaling phrase "for each target" counts the spell's own chosen targets, which no board selector reads.
_PER_TARGET = "target"
#: "where X is ~'s power" / "equipped creature's power": `continuous.count_selector` names read off the static's source.
_SOURCE_AMOUNTS = {"~'s power": "source_power", "equipped creature's power": "equipped_creature_power"}
#: "<spells> cost {N} more for each artifact its controller controls" (Hum of the Radix): the per-count is the caster's, and
#: the cost is computed once per caster (`continuous.cost_reduction_for` passes the caster to the selector).
_CASTER_RELATIVE_PER = "artifact its controller controls"
#: `cost_reduction`'s ``affects`` per caster scope; the controller's own spells are the effect's default.
_AFFECTS = {"you": {}, "opponents": {"affects": "opponents_spells"}, "all": {"affects": "all_spells"}}
#: Printed ordinals a per-turn discount names -> its gate. The first spell of a class counts only that class, so the
#: runtime compares it with the matching spells already cast; "the second spell" counts every spell (RULE 601.2).
_SECOND_SPELL_GATE = {"kind": "spells_cast_this_turn", "min": 1, "max": 1}


def _class_params(spells: SpellClass) -> Optional[dict[str, Any]]:
    """The `cost_reduction` params of a spell class, or ``None`` for an ordinal the engine cannot count."""
    params: dict[str, Any] = dict(_AFFECTS[spells.caster])
    if spells.spell_filter:
        params["spell_filter"] = spells.spell_filter
    if spells.cast_from:
        params["spell_cast_from"] = list(spells.cast_from)
    if spells.not_from_hand:
        params["not_from_hand"] = True
    if spells.not_owned:
        params["spell_not_owned"] = True
    if spells.ordinal is not None:
        if spells.caster != "you":
            return None
        if spells.ordinal == 1:
            params["first_each_turn"] = True
        elif spells.ordinal == 2 and not spells.narrowed:
            params["active_if"] = dict(_SECOND_SPELL_GATE)
        else:
            return None
        if spells.your_turns_only:
            if "active_if" in params:
                return None
            params["active_if"] = {"kind": "your_turn"}
    return params


def _target_params(target: str, per: Optional[str]) -> Optional[dict[str, Any]]:
    if target == "~":
        return {"targets_source": True}
    if target in ("enchanted creature", "equipped creature"):
        return {"if_targets": [{"attached": True}]}  # Strong Back: the permanent the source is attached to
    alternatives = tax_target_alternatives(target)
    return None if alternatives is None else {"if_targets": alternatives}


def _magnitude(m: "re.Match[str]", spells: SpellClass) -> Optional[dict[str, Any]]:
    """The amount half of a spell-cost modifier, or ``None`` when any part is unread (fail closed)."""
    if m.group("life"):
        return None if m.group("per") or m.group("amount") else {
            "generic": 0, "life": int(m.group("life")), "increase": True}
    increase = m.group("dir").lower() == "more"
    params: dict[str, Any] = {"increase": increase}
    mana = m.group("mana").lower()
    if _COLOR_SYMBOLS_RE.fullmatch(mana):
        # RULE 118.7b/c: a coloured reduction takes that colour's pips and spills the rest into the generic part (the
        # default, `ManaCost.reduce_mana_of_type`); "This effect reduces only the amount of colored mana you pay" keeps
        # the colour-only reading (``colored_only``); an increase simply adds the symbols.
        if m.group("amount") or (increase and m.group("colored_only")):
            return None
        symbols = re.findall(r"[wubrg]", mana)
        colored = {c.upper(): symbols.count(c) for c in dict.fromkeys(symbols)}
        out: dict[str, Any] = {**params, "generic": 0, "colored": colored}
        if m.group("colored_only"):
            out["colored_only"] = True
        per = (m.group("per") or "").strip().lower()
        if per:
            selector = self_cost_per(per) or parse_amount_phrase(per)
            if increase or selector is None or spells.caster != "you":
                return None
            out["per"] = selector
        return out
    if m.group("colored_only"):
        return None
    if mana == "{x}":
        if not m.group("amount"):
            return None
        amount = m.group("amount").strip().lower()
        selector = _SOURCE_AMOUNTS.get(amount) or parse_amount_phrase(amount)
        # The selector is counted for the caster; on another player's spell it would read the wrong board.
        return {**params, "generic": 1, "per": selector} if selector is not None and spells.caster == "you" else None
    if not re.fullmatch(r"\{\d+\}", mana) or m.group("amount"):
        return None
    params["generic"] = int(mana[1:-1])
    per = (m.group("per") or "").strip().lower()
    if per == _PER_TARGET:
        params["per_target"] = True
    elif per:
        selector = self_cost_per(per)
        if per == _CASTER_RELATIVE_PER:
            selector = "artifacts_you_control"  # counted for the caster the cost is computed for, whoever that is
        elif selector is None or spells.caster != "you":
            return None
        params["per"] = selector
    return params


def static_spell_cost_modifier(ctx: StaticContext) -> StaticResult:
    """RULE 601.2f: every "<class of spells> cost {N} less / more to cast" static printed on a permanent."""
    m = _SPELL_COST_RE.fullmatch(ctx.text)
    if m is None:
        return None
    phrase, params = m.group("spells").lower(), {}
    targeted = _THAT_TARGET_RE.fullmatch(phrase)
    if targeted is not None:
        target = _target_params(targeted.group("target").strip(), m.group("per"))
        if target is None:
            return DECLINE
        phrase, params = targeted.group("spells"), target
    elif m.group("life"):
        return DECLINE  # the life tax is only charged against chosen targets (`continuous.cast_life_tax_for`)
    spells = parse_spell_class(phrase, cost_modifier=True)
    if spells is None:
        return DECLINE
    class_params, magnitude = _class_params(spells), _magnitude(m, spells)
    if class_params is None or magnitude is None:
        return DECLINE
    if m.group("life") and (set(class_params) - {"affects"}):
        return DECLINE  # `cast_life_tax_for` reads the caster and the targets, not the spell's characteristics
    specs = [EffectSpec("cost_reduction", {**class_params, **params, **magnitude})]
    if m.group("uncounterable"):
        grant = _uncounterable_params(spells)
        if grant is None or targeted is not None:
            return DECLINE
        specs.append(EffectSpec("grant_cant_be_countered", grant))
    return specs


def _uncounterable_params(spells: SpellClass) -> Optional[dict[str, Any]]:
    if spells.caster == "opponents" or spells.has_cast_context:
        return None  # the counter check sees the spell on the stack, not where or in which order it was cast
    return {"scope": spells.caster, **({"spell_filter": spells.spell_filter} if spells.spell_filter else {})}


_UNCOUNTERABLE_RE = re.compile(r"(?P<spells>(?!this spell\b)[^.\"]*?\bspells\b[^.\"]*?) can'?t be countered", re.IGNORECASE)


def static_spell_class_cant_be_countered(ctx: StaticContext) -> StaticResult:
    """RULE 101.2: "[<class>] spells [you control] can't be countered" -- the controller's spells or every player's."""
    m = _UNCOUNTERABLE_RE.fullmatch(ctx.text)
    if m is None:
        return None
    spells = parse_spell_class(m.group("spells").lower())
    params = _uncounterable_params(spells) if spells is not None else None
    return None if params is None else [EffectSpec("grant_cant_be_countered", params)]


_CAST_LIMIT_RE = re.compile(
    r"(?P<who>each player|you|each opponent|your opponents) can'?t cast more than (?P<n>\d+) (?P<spells>[^.\"]*?\bspells?) "
    r"each turn", re.IGNORECASE,
)
_LIMIT_SCOPE = {"each player": "all", "you": "you", "each opponent": "opponents", "your opponents": "opponents"}


def static_spell_class_cast_limit(ctx: StaticContext) -> StaticResult:
    """RULE 601.3a: "<who> can't cast more than N [<class>] spells each turn"."""
    m = _CAST_LIMIT_RE.fullmatch(ctx.text)
    if m is None:
        return None
    spells = parse_spell_class(m.group("spells").lower())
    if spells is None or spells.caster != "all" or spells.has_cast_context:
        return DECLINE
    params: dict[str, Any] = {"max_per_turn": int(m.group("n")), "scope": _LIMIT_SCOPE[m.group("who").lower()]}
    if spells.spell_filter:
        params["spell_filter"] = spells.spell_filter
    return [EffectSpec("cast_limit", params)]


#: Keyword words a granted-keyword static may name -> the slug `spell_class.SPELL_KEYWORD_GRANTS` reads. Only keywords
#: the engine runs for a printed spell; any other word leaves the clause unclaimed (fail closed).
_GRANTED_KEYWORD_SLUGS = {"split second": "split_second", **{word: word for word in (
    "convoke", "improvise", "delve", "cascade", "storm", "demonstrate", "rebound", "lifelink", "deathtouch", "ripple")}}
_KEYWORD_ALTERNATIVES = "|".join(sorted(_GRANTED_KEYWORD_SLUGS, key=len, reverse=True))
#: "<class> spells you cast / control have <keyword>" (RULE 702, 611.3a): the class is `parse_spell_class`'s phrase, the
#: keyword may repeat inside quotes ("cascade, cascade", RULE 702.85c).
_SPELL_KEYWORD_GRANT_RE = re.compile(
    rf"(?P<spells>(?!this spell\b)[^.\"]*?\bspells?\b[^.\"]*?) (?:have|has) \"?(?P<kw>{_KEYWORD_ALTERNATIVES})"
    rf"(?P<repeat>(?:, (?P=kw))*)(?: (?P<amount>\d+))?\.?\"?", re.IGNORECASE)
_AFFINITY_GRANT_RE = re.compile(
    r"(?P<spells>(?!this spell\b)[^.\"]*?\bspells?\b[^.\"]*?) (?:have|has) affinity for (?P<quality>artifacts|creatures)",
    re.IGNORECASE)


def _grant_class_params(phrase: str) -> Optional[dict[str, Any]]:
    """The class keys of a granted-keyword static, or ``None`` when its caster, ordinal or window cannot be judged."""
    spells = parse_spell_class(phrase.lower())
    if spells is None or spells.caster != "you":
        return None
    params = _class_params(spells)
    return None if params is None or "active_if" in params else params


def static_spell_class_keyword_grant(ctx: StaticContext) -> StaticResult:
    """RULE 702: "<class> spells you cast have <keyword>" / "the first <class> spell you cast each turn has <keyword>"
    is one `grant_spell_keyword` (`spell_class.keyword_grant_instances`); "affinity for <quality>" is RULE 702.41a's own
    "costs {1} less for each <quality> you control", so it is a `cost_reduction` over the same class."""
    affinity = _AFFINITY_GRANT_RE.fullmatch(ctx.text)
    if affinity is not None:
        params = _grant_class_params(affinity.group("spells"))
        per = self_cost_per(f"{affinity.group('quality')[:-1]} you control")
        if params is None or per is None:
            return DECLINE
        return [EffectSpec("cost_reduction", {**params, "increase": False, "generic": 1, "per": per})]
    m = _SPELL_KEYWORD_GRANT_RE.fullmatch(ctx.text)
    if m is None:
        return None
    params = _grant_class_params(m.group("spells"))
    if params is None:
        return DECLINE
    slug = _GRANTED_KEYWORD_SLUGS[m.group("kw").lower()]
    amount = m.group("amount")
    if (slug == "ripple") != (amount is not None):
        return DECLINE  # RULE 702.60a: ripple always carries its number, and no other granted keyword does
    return [EffectSpec("grant_spell_keyword", {
        "keywords": [slug] * (1 + m.group("repeat").count(",")), **params, **({"amount": int(amount)} if amount else {})})]
