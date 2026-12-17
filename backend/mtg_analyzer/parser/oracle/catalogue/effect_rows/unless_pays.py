"""``<effect> unless <player> pays <cost>`` as one composition (PAR-339 batch 5; RULE 118.12, 608.2b, 601.2c).

An effect body plus an "unless" payment slot: the payer is asked on resolution, and the effect happens only when the
payer declines or cannot pay (RULE 118.12: a player who cannot pay cannot choose to). The payer words map to the
engine's existing payment nodes -- no new effect type:

* ``you`` / ``its controller`` / ``that player`` -> ``pay_cost_then`` with the body as ``else_effects`` and the payer read
  from the controller of the object the body acts on (an announced target, the object a trigger or an iteration names,
  or the object an earlier clause chose);
* ``any player`` -> ``all_players_decline_or`` (every player in turn order is asked, and one payment ends the sweep).

A body that announces a target carries ``unless`` so the node announces it with the ability (RULE 601.2c) and, on
resolution, asks nobody once that target is illegal (RULE 608.2b).
"""

from __future__ import annotations

import re
from typing import Any, Optional

from ..clause_hooks import parse_effect_body
from ..clause_primitives import TARGET_PARAM_KEYS
from ..clause_reading import ClauseReading
from ...spec import EffectSpec
from .shared import compile_clause, EffectHandler

#: The payment grammar: printed mana only ({X} needs an announcement and stays unclaimed).
_UNLESS_MANA = r"(?:\{[^{}x]+\})+"
_PAYER_YOU = "you"
_PAYER_ANY = "any player"
#: Payer phrases that name the controller of the object the body acts on.
_PAYER_OBJECT_CONTROLLER = frozenset({"its controller", "that player", "their controller"})

#: The inverse sweep, the same payment slot read the other way round: "if any player pays <cost>, <effect>" (Rhystic Scrying).
#: The body is the payoff that runs once for the controller when the first player pays (`paid_effects`, "if a player does",
#: RULE 608.2c), so it shares this row (and its payer vocabulary) instead of a row of its own.
_UNLESS_PAYS_RE = compile_clause(
    rf"(?:(?P<body>[^.]+?) unless (?:(?P<you>you) pay|(?P<other>any player|its controller|that player|their controller) pays) "
    rf"(?P<cost>{_UNLESS_MANA})"
    rf"|(?:then )?if any player pays (?P<paid_cost>{_UNLESS_MANA}), (?P<payoff>[^.]+))"
)

#: The `trigger_subject_referent` referents that hand the body one object the ability did not target.
_REFERENT_NODES = frozenset({"trigger_subject_referent"})
#: Effect types that carry a body of their own which the payment must wrap (a per-object iteration).
_ITERATION_NODES = frozenset({"for_each"})

PAYER_PREVIOUS_CONTROLLER = "previous_target_controller"
PAYER_PREVIOUS_OWNER = "previous_target_owner"
PAYER_TARGET_CONTROLLER = "target_controller"


def _announces_target(spec: EffectSpec) -> bool:
    """Whether ``spec`` names a RULE 115 requirement of its own (a real kind, not the source or a referent)."""
    return any(spec.params.get(key) not in (None, "source", "previous_target") for key in TARGET_PARAM_KEYS)


def _object_kind(spec: EffectSpec) -> bool:
    """A single announced *object* target (a player target is paid for by that player directly, a different node)."""
    kind = spec.params.get("target_kind")
    if kind is None or any(spec.params.get(key) not in (None, "source") for key in TARGET_PARAM_KEYS if key != "target_kind"):
        return False
    return isinstance(kind, dict) or (isinstance(kind, str) and not kind.startswith(("player", "opponent", "any_target")))


def _is_seed(spec: EffectSpec) -> bool:
    """A referent node with no body: it only names the object a later clause's "it"/"that creature" means."""
    return spec.type in _REFERENT_NODES and not spec.params.get("effects")


def _payment(cost: str, else_specs: list[EffectSpec], *, payer: str, unless: bool, capture: bool) -> EffectSpec:
    params: dict[str, Any] = {"cost": cost, "effects": [], "else_effects": [s.to_dict() for s in else_specs]}
    if payer != "controller":
        params["payer"] = payer
    if unless:
        params["unless"] = True
    if capture:
        params["capture_previous"] = True
    return EffectSpec("pay_cost_then", params)


def _wrap_object_payer(specs: list[EffectSpec], cost: str, *, referent: bool, owner: bool = False) -> Optional[list[EffectSpec]]:
    """``specs`` with the payment around the effect(s) they end in, the payer being the controller of the object those
    act on. ``referent`` says the object is already the body's referent (an iteration step, a trigger's object)."""
    prefix = 0
    while prefix < len(specs) and _is_seed(specs[prefix]):
        prefix += 1
    seeded, rest = prefix > 0, specs[prefix:]
    if not rest:
        return None
    if len(rest) == 1 and rest[0].type in _ITERATION_NODES | _REFERENT_NODES and rest[0].params.get("effects"):
        node = rest[0]
        inner = [EffectSpec(e["type"], e.get("params", {}), e.get("condition")) for e in node.params["effects"]]
        wrapped = _wrap_object_payer(inner, cost, referent=referent or node.type in _REFERENT_NODES, owner=owner)
        if wrapped is None:
            return None
        return [*specs[:prefix], EffectSpec(node.type, {**node.params, "effects": [w.to_dict() for w in wrapped]}, node.condition)]
    if referent or seeded or any(spec.params.get("previous_subject") for spec in rest):
        return [*specs[:prefix], _payment(cost, rest, payer=PAYER_PREVIOUS_OWNER if owner else PAYER_PREVIOUS_CONTROLLER, unless=False, capture=True)]
    # No payer value reads the owner of an announced target: fail closed rather than ask the controller.
    if len(rest) == 1 and _object_kind(rest[0]) and not owner:
        return [*specs[:prefix], _payment(cost, rest, payer=PAYER_TARGET_CONTROLLER, unless=True, capture=False)]
    return None


#: "they get an additional +0/+2 until end of turn unless ..." (Rhystic Shield, Wild Might): the word only says the pump
#: stacks on the unconditional one before it (RULE 613.4c adds every modification), so the plain pump grammar reads the rest.
_ADDITIONAL_PUMP_RE = re.compile(r"\b(gets?) an additional (?=[+\-−]\d+/[+\-−]\d+)")


#: Counter bodies keep their own "unless pays" rows (`counter_unless_pay`; an ability on the stack is not an announced
#: permanent or player), so this row never wraps them.
_COUNTER_TYPES = frozenset({"counter", "counter_ability"})


def _names_owner(payer: str, body_text: str) -> bool:
    """"that player" is the player the body named last: "return it to its owner's hand unless that player pays" is the
    owner (Cut the Tethers), "deals 3 damage to that creature's controller unless that player pays" the controller.
    "its controller" / "their controller" always name the controller themselves."""
    if payer != "that player":
        return False
    last = None
    for word in re.finditer(r"\b(owner|controller)\b", body_text):
        last = word.group(1)
    return last == "owner"


def _if_any_player_pays(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    body = parse_effect_body(m.group("payoff").strip(), reading=reading)
    if not body or any(spec.condition is not None or _announces_target(spec) for spec in body):
        return None  # a payoff that announces a target would need it chosen with the spell (RULE 601.2c): fail closed
    return [EffectSpec("all_players_decline_or", {
        "cost": m.group("paid_cost"), "effects": [], "paid_effects": [s.to_dict() for s in body]})]


def _unless_pays(m: re.Match[str], reading: ClauseReading) -> Optional[list[EffectSpec]]:
    if m.group("payoff") is not None:
        return _if_any_player_pays(m, reading)
    body = parse_effect_body(_ADDITIONAL_PUMP_RE.sub(r"\1 ", m.group("body").strip()), reading=reading)
    if not body or any(spec.condition is not None or spec.type in _COUNTER_TYPES for spec in body):
        return None
    cost = m.group("cost")
    payer = m.group("you") or m.group("other")
    if payer == _PAYER_YOU:
        announces = any(_announces_target(spec) for spec in body)
        return [_payment(cost, body, payer="controller", unless=announces, capture=False)]
    if payer == _PAYER_ANY:
        announces = any(_announces_target(spec) for spec in body)
        params: dict[str, Any] = {"cost": cost, "effects": [s.to_dict() for s in body]}
        if announces:
            params["unless"] = True
        return [EffectSpec("all_players_decline_or", params)]
    return _wrap_object_payer(body, cost, referent=False, owner=_names_owner(payer, m.group("body")))


ROWS: list[EffectHandler] = [
    # After the self / counter / damage "unless you pay" rows: those keep their older IR for the clauses they claim.
    EffectHandler(
        "unless_pays", _UNLESS_PAYS_RE, _unless_pays, reading_aware=True,
        fallback_for=("counter", "self_unless_pay", "damage_to_you_unless_pay"),
    ),
]
