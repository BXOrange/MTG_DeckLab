"""MEC-186: a player divides combat damage themselves (RULE 510.1c-d, 702.19b, 702.22j/k).

The CR has no damage assignment order: a blocked creature's controller divides its damage
among the creatures blocking it as they choose (510.1c), a creature blocking several attackers
divides its damage among them the same way (510.1d), and only trample constrains the split --
lethal damage to every blocker before anything goes to the player, planeswalker or battle
(702.19b; deathtouch makes 1 lethal, 702.2c). Banding hands the choice to the other player
(702.22j/k).

The engine's older lethal-first / even-split assignments stay as the *default*: every
non-interactive path (goldfish auto-turn, tests, a bot answering ``auto``) deals exactly them.
When ``GameState.interactive_combat_damage`` is on and a source has more than one legal
division, the step suspends in one pending ``combat_damage_division`` choice per such source
(active player's creatures first, RULE 510.1 / 101.4 APNAP order) and deals everything at once
(RULE 510.2) when the last one is answered. All partial state lives on
``GameState.combat_damage_division`` as ids and plain data, so clone/undo retain it.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional
from uuid import uuid4

from . import combat
from .continuations import ANSWER_SELECTION, choice

if TYPE_CHECKING:  # pragma: no cover
    from ..models.game.game_object import GameObject

CHOICE_KIND = "combat_damage_division"
#: The one offered option: "deal the engine's own default division" (what a bot or any automation answers).
AUTO_OPTION_ID = "auto"
#: Wire form of one share in an atomic answer: ``"<recipient key>:<amount>"`` (the amount follows the last colon).
SHARE_SEPARATOR = ":"
#: Recipient keys: ``o<instance_id>`` for a permanent, ``p<player_id>`` for a player.
_OBJECT_KEY_PREFIX = "o"
_PLAYER_KEY_PREFIX = "p"


# -- Serialisable references ----------------------------------------------------------------


def _ref(target: Any) -> dict[str, Any]:
    """Id-only reference to a damage recipient or source, so the pending state survives clone/undo."""
    if hasattr(target, "instance_id"):
        return {"kind": "object", "id": target.instance_id}
    return {"kind": "player", "id": target.id}


def _key(ref: dict[str, Any]) -> str:
    prefix = _OBJECT_KEY_PREFIX if ref["kind"] == "object" else _PLAYER_KEY_PREFIX
    return f"{prefix}{ref['id']}"


def _deref(state: Any, ref: dict[str, Any]) -> Any:
    if ref["kind"] == "player":
        return state.player_by_id(ref["id"])
    return state.find_object(ref["id"])


def serialize_assignments(assignments: list[tuple[Any, int, Any]]) -> list[dict[str, Any]]:
    return [{"target": _ref(t), "amount": amount, "source": _ref(s)} for t, amount, s in assignments]


def deserialize_assignments(state: Any, rows: list[dict[str, Any]]) -> list[tuple[Any, int, Any]]:
    out = []
    for row in rows:
        target, source = _deref(state, row["target"]), _deref(state, row["source"])
        if target is not None and source is not None:
            out.append((target, row["amount"], source))
    return out


# -- Planning: is there a real choice, and what is the default? -------------------------------


def _recipient(target: Any, lethal: int, *, defender: bool = False) -> dict[str, Any]:
    ref = _ref(target)
    return {"key": _key(ref), "ref": ref, "name": target.name, "lethal": lethal, "defender": defender}


def attacker_decision(engine: Any, attacker: "GameObject", power: int, blockers: list["GameObject"],
                      auto: list[tuple[Any, int, Any]]) -> Optional[dict[str, Any]]:
    """The RULE 510.1c division of a blocked attacker's ``power``, or None when only one division is legal
    (one blocker and no trample spare, or no blocker left)."""
    if not blockers:
        return None
    banded = len(blockers) > 1 and (
        combat.has_banding(attacker) or any(combat.has_banding(b) for b in blockers)
    )
    recipients = [_recipient(b, combat.lethal_damage(b, attacker)) for b in blockers]
    # RULE 702.19b: trample sends the excess past lethal-to-every-blocker on to the defender. RULE 702.22j: the
    # defending player's division among banding blockers is among "creatures blocking it" only.
    defender = None if banded or not combat.has_trample(attacker) else engine._resolve_combat_defender(
        attacker.combat_defender)
    if defender is not None:
        recipients.append(_recipient(defender, 0, defender=True))
    if len(blockers) < 2 and not (defender is not None and power > recipients[0]["lethal"]):
        return None  # a single blocker without spare trample damage: exactly one legal division
    chooser = attacker.controller_id
    if banded:
        # RULE 702.22j: the defending player (not the active player) divides it.
        defending = engine._defending_player(attacker.combat_defender)
        chooser = defending.id if defending is not None else blockers[0].controller_id
    return _decision(attacker, "attacker", power, chooser, recipients, auto)


def blocker_decision(engine: Any, blocker: "GameObject", power: int, attackers: list["GameObject"],
                     auto: list[tuple[Any, int, Any]]) -> Optional[dict[str, Any]]:
    """The RULE 510.1d division of a multi-blocking creature's ``power``, or None for a single attacker."""
    if len(attackers) < 2:
        return None
    chooser = blocker.controller_id
    if any(combat.has_banding(a) for a in attackers):
        # RULE 702.22k: the active player (not the blocker's controller) divides it.
        chooser = engine.state.active_player.id
    recipients = [_recipient(a, combat.lethal_damage(a, blocker)) for a in attackers]
    return _decision(blocker, "blocker", power, chooser, recipients, auto)


def _decision(source: "GameObject", role: str, power: int, chooser_id: str,
              recipients: list[dict[str, Any]], auto: list[tuple[Any, int, Any]]) -> dict[str, Any]:
    default = {_key(_ref(target)): amount for target, amount, _ in auto}
    return {
        "source": _ref(source), "source_name": source.name, "role": role, "power": power,
        "chooser_id": chooser_id, "recipients": recipients, "default": default,
        "auto": serialize_assignments(auto),
    }


# -- Validation ------------------------------------------------------------------------------


def parse_shares(raw: Any) -> dict[str, int]:
    """``["o12:3", "p1:1"]`` to ``{"o12": 3, "p1": 1}``; anything malformed or repeated is refused."""
    if not isinstance(raw, list):
        raise ValueError("combat damage must be divided as a list of recipient shares")
    shares: dict[str, int] = {}
    for item in raw:
        key, sep, text = str(item).rpartition(SHARE_SEPARATOR)
        if not sep or not key or key in shares:
            raise ValueError(f"bad combat damage share {item!r}")
        try:
            shares[key] = int(text)
        except ValueError:
            raise ValueError(f"bad combat damage share {item!r}") from None
    return shares


def validate_shares(decision: dict[str, Any], shares: dict[str, int]) -> None:
    """RULE 510.1c-e: the division must total the creature's damage, name only its blockers/attackers (plus
    the defender under trample), and under trample (RULE 702.19b) assign lethal damage to every blocker before
    any goes to the defender. Raises ValueError; nothing has been dealt."""
    by_key = {r["key"]: r for r in decision["recipients"]}
    for key, amount in shares.items():
        if key not in by_key:
            raise ValueError(f"{key} is not a legal recipient of {decision['source_name']}'s combat damage")
        if amount < 0:
            raise ValueError("combat damage shares cannot be negative")
    if sum(shares.values()) != decision["power"]:
        raise ValueError(f"{decision['source_name']} assigns exactly {decision['power']} combat damage")
    defender = next((r for r in decision["recipients"] if r["defender"]), None)
    if defender is not None and shares.get(defender["key"], 0) > 0:
        short = [r["name"] for r in decision["recipients"]
                 if not r["defender"] and shares.get(r["key"], 0) < r["lethal"]]
        if short:
            raise ValueError("trample needs lethal damage assigned to every blocker first: " + ", ".join(short))


# -- Suspension ------------------------------------------------------------------------------


def _apnap_rank(state: Any) -> dict[str, int]:
    return {p.id: i for i, p in enumerate(state.living_players_apnap())}


def open_division(engine: Any, *, first_strike_step: bool, fixed: list[tuple[Any, int, Any]],
                  decisions: list[dict[str, Any]]) -> None:
    """Suspend the combat damage step on the first of ``decisions`` (active player's creatures first)."""
    state = engine.state
    rank = _apnap_rank(state)
    queue = sorted(decisions, key=lambda d: rank.get(d["chooser_id"], len(rank)))  # stable: board order within a player
    state.combat_damage_division = {
        "first_strike_step": first_strike_step, "then_regular": False,
        "fixed": serialize_assignments(fixed), "queue": queue, "answered": [], "ready": False,
    }
    _ask(engine.rules, queue[0])


def _ask(rules: Any, decision: dict[str, Any]) -> None:
    source_name, power = decision["source_name"], decision["power"]
    rules.open_choice({
        "kind": CHOICE_KIND, "player_id": decision["chooser_id"], "selection_id": uuid4().hex,
        "prompt": f"{source_name}: {power} Kampfschaden verteilen",
        "source_id": decision["source"]["id"], "creature_name": source_name, "role": decision["role"],
        "power": power, "default": decision["default"],
        "recipients": [{"key": r["key"], "name": r["name"], "lethal": r["lethal"], "defender": r["defender"]}
                       for r in decision["recipients"]],
        "options": [{"id": AUTO_OPTION_ID, "label": "Standardverteilung"}],
    })


@choice(CHOICE_KIND, answer=ANSWER_SELECTION, rule="510.1")
def _resume_combat_damage_division(rules: Any, frame: dict[str, Any], answer: Any) -> None:
    """Record one source's division (RULE 510.1c-d) and ask the next, or mark the step ready to deal."""
    division = rules.state.combat_damage_division
    if division is None or not division["queue"]:
        raise ValueError("no combat damage division is pending")
    decision = division["queue"][0]
    if answer is None or answer == AUTO_OPTION_ID:
        shares = dict(decision["default"])
        rows = decision["auto"]
    else:
        try:
            shares = parse_shares(answer)
            validate_shares(decision, shares)
        except ValueError:
            rules.open_choice(frame)  # RULE 510.1e: an illegal assignment is rejected; the choice stays open
            raise
        source = _deref(rules.state, decision["source"])
        rows = [{"target": r["ref"], "amount": shares[r["key"]], "source": _ref(source)}
                for r in decision["recipients"] if shares.get(r["key"], 0) > 0]
    division["answered"].extend(rows)
    division["queue"].pop(0)
    if division["queue"]:
        _ask(rules, division["queue"][0])
    else:
        division["ready"] = True


def concede_chooser(rules: Any, player_id: str) -> None:
    """RULE 800.4a: ``player_id`` left the game with divisions still owed: each takes the default division, and
    the next remaining chooser (if any) is asked in place of the pending choice that left with the player."""
    division = rules.state.combat_damage_division
    mine = [d for d in division["queue"] if d["chooser_id"] == player_id]
    if not mine:
        return
    for decision in mine:
        division["answered"].extend(decision["auto"])
    division["queue"] = [d for d in division["queue"] if d["chooser_id"] != player_id]
    if not division["queue"]:
        division["ready"] = True
        rules.state.pending_choice = None
    elif (rules.state.pending_choice or {}).get("kind") != CHOICE_KIND:
        _ask(rules, division["queue"][0])
