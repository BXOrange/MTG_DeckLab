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

RULE 510.1e / 702.19b: "lethal" under trample counts damage other creatures assign to the same blocker in the
same step, and the player's *total* assignment is what gets checked. Each prompt therefore only enforces what
holds whatever the others assign (``minimum``: lethal less everything the others could assign, so the result never
depends on the order the creatures are asked in); the exact check runs once every division is in (``_settle``) and
sends an illegal total back to its player.

RULE 702.19c-e: trample over planeswalkers adds a third rung to the same ladder. A recipient has a ``tier``: a blocker
(0), what the creature attacks (1: the player, the planeswalker or the battle) and, only for a creature attacking a
planeswalker, that planeswalker's controller (2). A recipient of a higher tier may be assigned damage only once every
lower tier has its ``minimum``: lethal damage for a blocker, the planeswalker's loyalty for the attacked planeswalker
(both less what other creatures assign it this step). Plain trample never has tier 2 (RULE 702.19f), and a planeswalker
that has left combat is replaced by the defending player at tier 1 (RULE 702.19e).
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

#: RULE 702.19b/c: the rungs of a trampling creature's damage. A higher rung receives only after every lower one is satisfied.
TIER_BLOCKER = 0
TIER_ATTACKED = 1
TIER_CONTROLLER = 2

#: Damage another creature assigns to the same recipient this step, as ``(amount, source has deathtouch)``.
SharedDamage = list[tuple[int, bool]]


def uncovered_lethal(lethal: int, others: SharedDamage) -> int:
    """RULE 702.19b / 702.2c: how much of ``lethal`` still has to come from the creature itself once ``others``
    (damage other creatures assign to the same recipient this step) are counted. Any nonzero amount from a
    deathtouch source is lethal (RULE 702.2c)."""
    if lethal <= 0 or any(dt and amount > 0 for amount, dt in others):
        return 0
    return max(0, lethal - sum(amount for amount, _ in others))


def uncovered_loyalty(loyalty: int, others: SharedDamage) -> int:
    """RULE 702.19c: how much of a planeswalker's ``loyalty`` still has to come from the creature itself once ``others``
    (damage other creatures assign the planeswalker this step) are counted. Unlike a creature's lethal damage, deathtouch
    changes nothing here (RULE 702.2c is about creatures)."""
    return max(0, loyalty - sum(amount for amount, _ in others))


def excess_recipients(engine: Any, attacker: "GameObject") -> list[tuple[Any, int]]:
    """RULE 702.19b/c/e/f: ``(recipient, tier)`` pairs that may take the damage ``attacker`` has left once its blockers
    have lethal damage, lowest tier first; empty when it cannot send damage past its blockers at all.

    Trample sends it to whatever the creature attacks. Trample over planeswalkers, attacking a planeswalker, adds that
    planeswalker's controller (tier 2); if the planeswalker has left combat the defending player takes its place
    (RULE 702.19e, which "does not cause the creature to be attacking that player"). A creature without the variant that
    attacks a planeswalker never reaches the player, even after the planeswalker is gone (RULE 702.19f). A battle is not
    covered by the variant (RULE 702.19c names only planeswalkers)."""
    if not combat.tramples(attacker):
        return []
    spec = attacker.combat_defender or {}
    attacked = engine._resolve_combat_defender(spec)
    variant = combat.has_trample_over_planeswalkers(attacker)
    if spec.get("kind") != "planeswalker":
        return [] if attacked is None else [(attacked, TIER_ATTACKED)]
    if attacked is not None and getattr(attacked, "is_planeswalker", False):
        controller = engine._defending_player(spec) if variant else None
        return [(attacked, TIER_ATTACKED)] + ([(controller, TIER_CONTROLLER)] if controller is not None else [])
    if not variant:
        return [] if attacked is None else [(attacked, TIER_ATTACKED)]
    defending = engine._defending_player(spec)
    return [] if defending is None else [(defending, TIER_ATTACKED)]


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


def _recipient(target: Any, lethal: int, *, tier: int = TIER_BLOCKER, minimum: Optional[int] = None,
               loyalty: bool = False) -> dict[str, Any]:
    """One legal recipient. ``defender`` marks every recipient past the blockers (tier 1 and 2: what the client labels
    "the attacked player or permanent"); ``loyalty`` marks a planeswalker whose floor is its loyalty, not a lethal damage."""
    ref = _ref(target)
    return {"key": _key(ref), "ref": ref, "name": target.name, "lethal": lethal, "defender": tier > TIER_BLOCKER,
            "tier": tier, "controller": tier == TIER_CONTROLLER, "loyalty": loyalty,
            "minimum": lethal if minimum is None else minimum}


def _tier(recipient: dict[str, Any]) -> int:
    """A recipient's tier; a division stored before tiers existed has only the ``defender`` flag."""
    return recipient.get("tier", TIER_ATTACKED if recipient.get("defender") else TIER_BLOCKER)


def _excess_recipient(target: Any, tier: int, floor_applies: bool, possible: dict[int, SharedDamage]) -> dict[str, Any]:
    """The recipient for one ``excess_recipients`` pair. An attacked planeswalker with its controller above it owes its
    loyalty first (RULE 702.19c), less the most other creatures could assign it; every other excess recipient owes nothing."""
    if tier == TIER_ATTACKED and floor_applies:
        loyalty = max(0, target.counters.get("loyalty", 0))
        return _recipient(target, loyalty, tier=tier, loyalty=True,
                          minimum=uncovered_loyalty(loyalty, possible.get(target.instance_id, [])))
    return _recipient(target, 0, tier=tier)


def attacker_decision(engine: Any, attacker: "GameObject", power: int, blockers: list["GameObject"],
                      auto: list[tuple[Any, int, Any]],
                      possible: Optional[dict[int, SharedDamage]] = None,
                      as_unblocked: bool = False) -> Optional[dict[str, Any]]:
    """The RULE 510.1c division of an attacker's ``power`` among its blockers and, if it tramples, what it attacks (RULE
    702.19b) and a planeswalker's controller (RULE 702.19c), or None when only one division is legal. ``possible`` maps a
    recipient's instance id to the most the other creatures could assign it this step (RULE 702.19b counts that toward a
    blocker's lethal damage, RULE 702.19c toward a planeswalker's loyalty).

    ``as_unblocked`` (BUG-109): "You may have this creature assign its combat damage as though it weren't blocked."
    The attacking player may assign all of it to what the creature attacks instead of dividing it among its blockers
    (RULE 510.1c; the effect is optional, RULE 609.3 / 101.3), so the defender is a recipient that takes the whole of
    ``power`` or nothing, with no lethal floor on the blockers."""
    excess = excess_recipients(engine, attacker)
    unblocked_target = engine._resolve_combat_defender(attacker.combat_defender) if as_unblocked else None
    if as_unblocked and (unblocked_target is None or not blockers):
        return None  # nothing to choose between: no blocker left to divide among, or nothing to hit
    if not blockers and len(excess) < 2:
        return None  # nothing to divide: a lone recipient takes all of it
    banded = len(blockers) > 1 and (
        combat.has_banding(attacker) or any(combat.has_banding(b) for b in blockers)
    )
    possible = possible or {}
    recipients = [_recipient(b, combat.lethal_damage(b, attacker),
                             minimum=uncovered_lethal(combat.lethal_damage(b, attacker),
                                                      possible.get(b.instance_id, [])))
                  for b in blockers]
    # RULE 702.22j: the defending player's division among banding blockers is among "creatures blocking it" only.
    if not banded:
        recipients += [_excess_recipient(target, tier, len(excess) > 1, possible) for target, tier in excess]
    unblocked_key = None
    if unblocked_target is not None:
        if all(r["ref"] != _ref(unblocked_target) for r in recipients):
            recipients.append(_recipient(unblocked_target, 0, tier=TIER_ATTACKED))
        unblocked_key = _key(_ref(unblocked_target))
    elif len(blockers) < 2:
        # The recipient that has to be satisfied before the rest may receive anything (the lone blocker, else the planeswalker).
        gate = recipients[0]["minimum"] if recipients else power
        if len(recipients) < 2 or power <= gate:
            return None  # exactly one legal division
    chooser = attacker.controller_id
    if banded:
        # RULE 702.22j: the defending player (not the active player) divides it.
        defending = engine._defending_player(attacker.combat_defender)
        chooser = defending.id if defending is not None else blockers[0].controller_id
    decision = _decision(attacker, "attacker", power, chooser, recipients, auto)
    if unblocked_key is not None:
        decision["unblocked_key"] = unblocked_key
        # Without trample the defender is no ordinary recipient: it takes all of the damage or none of it.
        decision["unblocked_only"] = not any(r["defender"] and r["key"] != unblocked_key for r in recipients) \
            and not combat.tramples(attacker)
    return decision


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
        "trample": any(r["defender"] for r in recipients), "chooser_id": chooser_id, "recipients": recipients, "default": default,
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
    any goes to the defender. Only the part of that floor which holds whatever the other creatures assign is
    enforced here (``minimum``); ``shortfalls`` checks the whole assignment. Raises ValueError; nothing has been dealt."""
    by_key = {r["key"]: r for r in decision["recipients"]}
    unblocked_key = decision.get("unblocked_key")
    if unblocked_key is not None and shares.get(unblocked_key, 0) == decision["power"] and len(
            [k for k, v in shares.items() if v > 0]) == 1:
        return  # "as though it weren't blocked": all of it to what it attacks, no lethal floor (BUG-109)
    if decision.get("unblocked_only") and shares.get(unblocked_key, 0) > 0:
        raise ValueError("assigning as though unblocked sends all of the damage to what it attacks, or none of it")
    for key, amount in shares.items():
        if key not in by_key:
            raise ValueError(f"{key} is not a legal recipient of {decision['source_name']}'s combat damage")
        if amount < 0:
            raise ValueError("combat damage shares cannot be negative")
    if sum(shares.values()) != decision["power"]:
        raise ValueError(f"{decision['source_name']} assigns exactly {decision['power']} combat damage")
    for recipient in decision["recipients"]:
        if _tier(recipient) == TIER_BLOCKER or shares.get(recipient["key"], 0) <= 0:
            continue
        short = [r["name"] for r in decision["recipients"]
                 if _tier(r) < _tier(recipient) and shares.get(r["key"], 0) < r.get("minimum", r["lethal"])]
        if short:
            raise ValueError("trample needs lethal damage assigned to every blocker, and a planeswalker's loyalty before "
                             "its controller, first: " + ", ".join(short))


def shortfalls(state: Any, division: dict[str, Any]) -> dict[str, list[str]]:
    """RULE 510.1e / 702.19b-c: the whole assignment checked. Maps the chooser of every trampling creature that sends
    damage to a recipient before a lower tier is satisfied -- past a blocker not yet assigned lethal damage, or to a
    planeswalker's controller before the planeswalker has its loyalty -- to the names of those lower recipients. What other
    creatures assign the same recipient this step counts, and deathtouch makes any damage lethal to a creature (RULE 702.2c)
    but not to a planeswalker."""
    rows = division["fixed"] + division["answered"]
    out: dict[str, list[str]] = {}
    for decision in division["all"]:
        source = _deref(state, decision["source"])
        if source is None:
            continue
        mine: dict[str, int] = {}
        for row in rows:
            if row["source"] == decision["source"]:
                mine[_key(row["target"])] = mine.get(_key(row["target"]), 0) + row["amount"]
        unblocked_key = decision.get("unblocked_key")
        if unblocked_key is not None and mine.get(unblocked_key, 0) == decision["power"]:
            continue  # everything went to what it attacks "as though it weren't blocked": no blocker floor (BUG-109)
        for recipient in decision["recipients"]:
            if _tier(recipient) == TIER_BLOCKER or mine.get(recipient["key"], 0) <= 0:
                continue
            for lower in decision["recipients"]:
                target = _deref(state, lower["ref"])
                if _tier(lower) >= _tier(recipient) or target is None:
                    continue
                others = [(row["amount"], combat.has_deathtouch(_deref(state, row["source"]) or source))
                          for row in rows if row["source"] != decision["source"] and row["target"] == lower["ref"]]
                need = (uncovered_loyalty(max(0, target.counters.get("loyalty", 0)), others) if lower.get("loyalty")
                        else uncovered_lethal(combat.lethal_damage(target, source), others))
                names = out.setdefault(decision["chooser_id"], [])
                if mine.get(lower["key"], 0) < need and lower["name"] not in names:
                    names.append(lower["name"])
    return {chooser: names for chooser, names in out.items() if names}


# -- Suspension ------------------------------------------------------------------------------


def _apnap_rank(state: Any) -> dict[str, int]:
    return {p.id: i for i, p in enumerate(state.living_players_apnap())}


def open_division(engine: Any, *, first_strike_step: bool, fixed: list[tuple[Any, int, Any]],
                  decisions: list[dict[str, Any]]) -> None:
    """Suspend the combat damage step on the first of ``decisions`` (active player's creatures first)."""
    state = engine.state
    rank = _apnap_rank(state)
    # Stable: board order within a player. A trampling creature is asked after the creatures whose damage it may
    # lean on, so its prompt shows the most (RULE 702.19b); the answer never depends on that order (``_settle``).
    queue = sorted(decisions, key=lambda d: (rank.get(d["chooser_id"], len(rank)), d["trample"]))
    state.combat_damage_division = {
        "first_strike_step": first_strike_step, "then_regular": False,
        "fixed": serialize_assignments(fixed), "queue": queue, "answered": [], "ready": False,
        "all": list(queue),
    }
    _ask(engine.rules, queue[0])


def _ask(rules: Any, decision: dict[str, Any], error: Optional[str] = None) -> None:
    source_name, power = decision["source_name"], decision["power"]
    rules.open_choice({
        "kind": CHOICE_KIND, "player_id": decision["chooser_id"], "selection_id": uuid4().hex,
        "prompt": f"{source_name}: {power} Kampfschaden verteilen",
        "source_id": decision["source"]["id"], "creature_name": source_name, "role": decision["role"],
        "power": power, "default": decision["default"],
        # BUG-109: the recipient that may take all of the damage "as though it weren't blocked" (None otherwise).
        "unblocked_key": decision.get("unblocked_key"),
        "recipients": [{"key": r["key"], "name": r["name"], "lethal": r["lethal"], "defender": r["defender"],
                        "controller": r.get("controller", False), "loyalty": r.get("loyalty", False),
                        "minimum": r.get("minimum", r["lethal"])}
                       for r in decision["recipients"]],
        "options": [{"id": AUTO_OPTION_ID, "label": "Standardverteilung"}],
        **({"error": error} if error else {}),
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
        return
    refused = _settle(rules, division)
    if decision["chooser_id"] in refused:
        raise ValueError(refused[decision["chooser_id"]])  # the choice is already open again (RULE 510.1e)


def _settle(rules: Any, division: dict[str, Any]) -> dict[str, str]:
    """Every division is in: check the total (RULE 510.1e). Legal: the step is ready to deal. Otherwise the first
    offending player (APNAP order) is returned to the moment before they began assigning -- their answers are
    dropped and their creatures asked again, with the reason -- and ``{chooser_id: reason}`` is returned. Their
    default division is always legal on its own, so this cannot loop without that player choosing it."""
    short = shortfalls(rules.state, division)
    if not short:
        division["ready"] = True
        return {}
    rank = _apnap_rank(rules.state)
    chooser = min(short, key=lambda c: rank.get(c, len(rank)))
    reason = ("trample needs lethal damage assigned to every blocker, and a planeswalker's loyalty before its controller, "
              "first (counting damage other creatures assign it): " + ", ".join(short[chooser]))
    redo = [d for d in division["all"] if d["chooser_id"] == chooser]
    redo_sources = [d["source"] for d in redo]
    division["answered"] = [row for row in division["answered"] if row["source"] not in redo_sources]
    division["queue"] = redo
    _ask(rules, redo[0], error=reason)
    return {chooser: reason}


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
        rules.state.pending_choice = None
        _settle(rules, division)
    elif (rules.state.pending_choice or {}).get("kind") != CHOICE_KIND:
        _ask(rules, division["queue"][0])
