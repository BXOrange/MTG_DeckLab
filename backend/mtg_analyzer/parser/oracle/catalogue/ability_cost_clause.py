"""One reader for "this ability costs <amount> less/more to activate <gate>" (RULE 601.2f / 602.2b, PAR-339).

An activated ability, or an equip line, may carry its own cost change as a trailing sentence. The sentence is the
activation-side sibling of "this spell costs <amount> less to cast <gate>" (`static_rows.rows_cost_tax`): the same
amounts (``{N}``, a coloured symbol, ``{X}``), the same per-counts (`self_cost_per` / `parse_count_phrase`), the same
conditions (`static_condition`) and the same windows (`COST_GATE_WINDOWS`). The one addition is the object the ability
targets, judged after the targets are chosen (RULE 601.2c precedes 601.2f), and the value of a target ("where X is the
power of the creature it targets").

The result is the ``dynamic_reduction`` dict of an `ActivationCost` (`GameEngine._reduced_activation_mana` reads it):

    generic_per          generic mana per unit (the amount, or 1 for ``{X}``)
    increase             True for "more"
    count_selector       the unit count ("for each ...", "where X is the number of ...")
    active_if            a `static_condition` the ability's controller must meet
    colored              {colour: n} coloured symbols the amount carries (a discount only)
    if_targets           OR-list of the objects a chosen target must be (`continuous._spell_targets_hit`)
    min_matching_targets how many chosen targets must match ``if_targets`` ("if it targets 2 creatures you control")
    per_target_value     measure of the chosen target that scales the amount (`continuous._TARGET_VALUES`)

Pure: no ``game/`` imports (parser security boundary).
"""

from __future__ import annotations

import re
from typing import Any, Optional

from .characteristic_phrase import parse_object_phrase
from .count_phrase import parse_amount_phrase, parse_count_phrase
from .static_rows.cost_patterns import COST_GATE_WINDOWS
from .static_rows.static_conditions import static_condition

#: The mana of the amount: ``{3}``, ``{2}{w}``, ``{w}{w}`` or ``{x}``.
_AMOUNT_RE = re.compile(r"(?P<generic>\{\d+\})?(?P<symbols>(?:\{[wubrg]\})*)|(?P<x>\{x\})", re.IGNORECASE)
_MANA_VALUES_RE = re.compile(r"there are (?P<min>\d+) or more mana values among cards in your graveyard")
_TARGETS_N_RE = re.compile(r"it targets (?P<n>\d+) (?P<what>.+)")
_TARGETS_ONE_RE = re.compile(r"it targets an? (?P<what>.+)")
_TARGET_POWER_RE = re.compile(r"the power of the creature it targets")
#: The unit the engine measures on a chosen target, by the phrase "for each <value> on the creature it targets".
_PER_TARGET_COUNTER_RE = re.compile(r"\+1/\+1 counter on the creature it targets")


#: PAR-120 (PARSER_VERSION 470): PAR-94's original 14-entry table shrunk to
#: the six shapes the shared `count_phrase` grammar genuinely doesn't reach
#: — a distinct-land-*type* count (not an object count), the "and" union
#: idiom (RULE 400.1, same reasoning as `static_handlers._SELF_COST_PER_PHRASES`), a
#: two-card-type union, and the "other `<X>`"/"modified `<X>`" qualifiers
#: (`not_reference`/a modified flag aren't reachable through this entry
#: point — confirmed via direct `parse_count_phrase` checks, not assumed).
#: A `+1/+1 counter` *count* is a different measurement axis entirely (how
#: many counters, not how many objects), so it was never going to be a
#: `count_phrase` selector regardless. `activation_cost_reduction_selector`
#: below tries the grammar first for everything else — six of the original
#: fourteen entries retired that way, plus the old `island`-only land
#: fallback (the same subtype match the grammar already makes generically).
_ACTIVATION_COST_REDUCTION_SELECTORS: dict[str, str] = {
    "basic land type among lands you control": "basic_land_types_among_lands_you_control",
    "instant and sorcery card in your graveyard": "instant_or_sorcery_cards_in_your_graveyard",
    "legendary creature and planeswalker you control": "legendary_creatures_and_planeswalkers_you_control",
    "other artifact you control": "other_artifacts_you_control",
    "other equipment you control": "other_permanents_you_control_of_subtype_equipment",
    "other town you control": "other_permanents_you_control_of_subtype_town",
    "modified creature you control": "modified_creatures_you_control",
    "+1/+1 counter on creatures you control": "plus_one_counters_on_creatures_you_control",
}


def activation_cost_reduction_selector(what: str) -> "Optional[str | dict]":
    """Map PAR-94's per-unit discount vocabulary to live readers."""
    normalized = " ".join(what.lower().split())
    if normalized == "creature in your party":
        return "creatures_in_your_party"  # RULE 700.8, the named selector (Seafloor Stalker)

    structured = parse_count_phrase(normalized)
    if structured is not None:
        return structured
    selector = _ACTIVATION_COST_REDUCTION_SELECTORS.get(normalized)
    if selector is not None:
        return selector
    counter = re.fullmatch(
        r"(?P<kind>[a-z][a-z-]*) counters? on (?:~|this (?:artifact|creature|enchantment))",
        normalized,
    )
    if counter is not None:
        return f"source_{counter.group('kind')}_counters"
    power = re.fullmatch(
        r"creature with power (?P<n>\d+) or greater your opponents control", normalized
    )
    if power is not None:
        return f"creatures_opponents_control_with_power_ge_{power.group('n')}"
    return None


#: RULE 120.1 / 514.2: "creature that was dealt damage this turn" -- the `damaged_this_turn` object filter.
_DEALT_DAMAGE_TAIL = " that was dealt damage this turn"
#: "creature whose controller has 8 or more cards in their graveyard": a state predicate of the target's controller.
_WHOSE_CONTROLLER_RE = re.compile(r"^(?P<head>.+?) whose controller (?P<predicate>.+)$")
#: "attacking or tapped creature": two adjectives of one head noun, an OR of two whole phrases.
_ADJECTIVE_UNION_RE = re.compile(r"^(?P<a>[a-z]+) or (?P<b>[a-z]+) (?P<noun>[a-z ]+)$")


def _controller_predicate(predicate: str) -> "Optional[dict[str, Any]]":
    """"has 8 or more cards in their graveyard" -> the static condition of "you have 8 or more cards in your graveyard",
    read for the target's controller (`combat.matches_object_filter`'s ``controller_where``)."""
    first, _, rest = predicate.partition(" ")
    subject = {"has": "you have", "controls": "you control"}.get(first)
    if subject is None:
        return None
    return static_condition(f"{subject} {rest}".replace(" their ", " your ").replace(" they ", " you "))


#: "a spell or ability that targets <X>" (Not of This World): the chosen target is a stack object, judged by what it targets.
_STACK_OBJECT_TARGETS_RE = re.compile(r"(?:spell|ability|spell or ability) that targets an? (?P<inner>.+)")


def _target_alternative(phrase: str, plural: bool) -> "Optional[dict[str, Any]]":
    """"creature with power 3 or less", "colorless creature", "creatures you control", "creature that was dealt damage this
    turn", "attacking or tapped creature", "creature whose controller has 8 or more cards in their graveyard", "instant or
    sorcery spell" -> one `_obj_matches_target_criteria` alternative, or ``None`` outside the closed vocabulary (fail
    closed). "you control" reads from the ability source's controller (``source_controller``), the only one a printed
    ability names."""
    phrase = phrase.strip().lower()
    stack_object = _STACK_OBJECT_TARGETS_RE.fullmatch(phrase)
    if stack_object is not None:
        # RULE 115.1 / 601.2c: the target is a spell or ability on the stack; the gate asks what *it* targets.
        inner = _target_alternative(stack_object.group("inner"), plural=False)
        return None if inner is None else {"stack_object_targets": inner}
    extra: dict[str, Any] = {}
    if phrase.endswith(_DEALT_DAMAGE_TAIL):
        phrase = phrase[: -len(_DEALT_DAMAGE_TAIL)]
        extra["damaged_this_turn"] = True
    whose = _WHOSE_CONTROLLER_RE.fullmatch(phrase)
    if whose is not None:
        condition = _controller_predicate(whose.group("predicate"))
        if condition is None:
            return None
        phrase = whose.group("head")
        extra["controller_where"] = condition
    if phrase.endswith(" spell"):
        phrase = phrase[: -len(" spell")] + " card"  # RULE 601.2c: a spell on the stack keeps its card's characteristics
    union = _ADJECTIVE_UNION_RE.fullmatch(phrase)
    if union is not None and parse_object_phrase(phrase, plural=plural) is None:
        halves = [_target_alternative(f"{adjective} {union.group('noun')}", plural)
                  for adjective in (union.group("a"), union.group("b"))]
        return None if None in halves else {"any_of": halves, **extra}
    parsed = parse_object_phrase(phrase, plural=plural)
    if parsed is None:
        return None
    filt, controller = parsed
    if controller == "not_you":
        return None
    if set(filt) & set(extra):
        return None
    return {**filt, **extra, **({"controller": "source_controller"} if controller else {})}


def parse_target_gate(condition: str) -> "Optional[dict[str, Any]]":
    """"it targets a creature with power 3 or less" / "it targets 2 creatures you control" -> ``if_targets`` (and
    ``min_matching_targets``), or ``None``."""
    counted = _TARGETS_N_RE.fullmatch(condition)
    if counted is not None:
        alternative = _target_alternative(counted.group("what"), plural=True)
        count = int(counted.group("n"))
        if alternative is None or count < 2:
            return None
        return {"if_targets": [alternative], "min_matching_targets": count}
    single = _TARGETS_ONE_RE.fullmatch(condition)
    if single is not None:
        alternative = _target_alternative(single.group("what"), plural=False)
        return None if alternative is None else {"if_targets": [alternative]}
    return None


def parse_ability_cost_clause(
    amount: str, direction: str, tail: str, selector_for_each: "Any" = None,
) -> "Optional[dict[str, Any]]":
    """The ``dynamic_reduction`` dict of "costs <amount> <direction> to activate <tail>", or ``None`` (fail closed).

    ``selector_for_each`` maps the noun phrase of "for each <phrase>" (and of "where X is the number of <phrase>") to a
    `continuous.count_selector` argument; by default `activation_cost_reduction_selector`, the closed table of the shapes
    the engine evaluates."""
    selector_for_each = selector_for_each or activation_cost_reduction_selector
    m = _AMOUNT_RE.fullmatch(amount.strip())
    if m is None or not amount.strip():
        return None
    increase = direction.lower() == "more"
    out: dict[str, Any] = {}
    symbols = re.findall(r"\{([wubrg])\}", m.group("symbols") or "", re.IGNORECASE)
    tail = tail.strip().rstrip(".").lstrip(",").strip()
    if m.group("x"):
        generic = 1
    else:
        generic = int((m.group("generic") or "{0}")[1:-1])
    if symbols:
        colours = {symbol.upper() for symbol in symbols}
        if increase or len(colours) != 1 or not tail.startswith("if "):
            return None  # a coloured discount is one colour and gated (Diabolic... "{u}{u} less if ...")
        out["colored"] = {colours.pop(): len(symbols)}
    out["generic_per"] = generic
    if increase:
        out["increase"] = True

    if m.group("x"):
        if not tail.startswith("where x is "):
            return None
        phrase = tail[len("where x is "):].strip()
        if _TARGET_POWER_RE.fullmatch(phrase):
            out["per_target_value"] = "power"  # Belt of Giant Strength: RULE 601.2c before 601.2f
            return out
        counted = re.fullmatch(r"the number of (?P<what>.+)", phrase)
        selector = selector_for_each(counted.group("what")) if counted is not None else None
        selector = selector if selector is not None else parse_amount_phrase(phrase)
        if selector is None:
            return None
        out["count_selector"] = selector
        return out
    if tail.startswith("for each "):
        phrase = tail[len("for each "):].strip()
        if _PER_TARGET_COUNTER_RE.fullmatch(phrase):
            out["per_target_value"] = "plus_one_counters"
            return out
        selector = selector_for_each(phrase)
        if selector is None:
            return None
        out["count_selector"] = selector
        return out
    if tail.startswith("during "):
        window = COST_GATE_WINDOWS.get(tail[len("during "):].strip())
        if window is None:
            return None
        out["active_if"] = window
        return out
    if tail.startswith("if "):
        condition = tail[len("if "):].strip()
        mana_values = _MANA_VALUES_RE.fullmatch(condition)
        if mana_values is not None:
            out["active_if"] = {"kind": "distinct_mana_values_in_graveyard_at_least", "min": int(mana_values.group("min"))}
            return out
        gate = parse_target_gate(condition)
        if gate is not None:
            if symbols:
                return None
            out.update(gate)
            return out
        active_if = static_condition(condition)
        if active_if is None:
            return None
        out["active_if"] = active_if
        return out
    return None
