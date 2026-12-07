"""ENG-71 (S0b, section 9 rule 2): fail-closed check of an effect node's params against its type's frame.

`frames` (generated, pure data) says which keys an effect type may carry and the value types each key takes.
`frame_violations` walks a spec's effect nodes (shape-based, as `AbilitySpec._clamp_nested`: an `EffectSpec`, or a
``{"type", "params"}`` dict) and reports every key outside the frame and every value outside the key's domain.
`AbilitySpec.validate` raises on one and the coverage gate leaves the clause unclaimed, so a card is never MODELED
through a key the effect does not read.  A type with no frame is not judged here (the binder rejects an unregistered
type).  The vocabulary of a categorical value is `vocabulary.KEY_CHECKS`'s job, not this module's.

No ``game/`` imports (the parser may not have any).
"""

from __future__ import annotations

from typing import Any

from . import frames as F

#: Generator switch: `scripts/build_param_frames.py` measures the baseline with the check off, so the frames it is
#: replacing cannot filter what it samples.  Always True at run time.
ENFORCE = True

#: The modifier classes a frame key may carry besides an `isa.ROLES` role (section 9 rule 2).
MODIFIER_CLASSES: tuple[str, ...] = ("filter", "condition", "selector", "rider", "presentation")

#: A flag spelt 0/1 and a count spelt as a float are the same domain as their sibling: the baseline observed both
#: spellings across the pool and the hand-authored catalogue, and the factories read them through ``int()`` / ``bool()``.
_COMPATIBLE = {"int": {"bool", "float"}, "bool": {"int"}, "float": {"int"}}


def _token(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, (list, tuple, set, frozenset)):
        return "list"
    if hasattr(value, "params") and hasattr(value, "type"):
        return "spec"
    return "other"


def allowed_keys(effect_type: str) -> frozenset[str] | None:
    """Every key ``effect_type`` may carry (its frame, the pending-unread allowlist and the binder-universal keys),
    or ``None`` when the type has no frame or is an open-frame type (its params are read by a consumer outside the
    factory; `frames.OPEN_FRAME_TYPES`)."""
    frame = F.FRAMES.get(effect_type)
    if frame is None or effect_type in F.OPEN_FRAME_TYPES:
        return None
    universal = F.UNIVERSAL_REPLACEMENT_KEYS if effect_type in F.REPLACEMENT_TYPES else F.UNIVERSAL_EFFECT_KEYS
    return frozenset(frame) | frozenset(F.UNREAD_KEYS_PENDING_M3.get(effect_type, ())) | universal


def node_violations(effect_type: str, params: dict[str, Any]) -> list[tuple[str, str, str]]:
    """``(type, key, reason)`` for every key of one effect node outside its frame or domain."""
    allowed = allowed_keys(effect_type)
    if allowed is None or not isinstance(params, dict):
        return []
    found: list[tuple[str, str, str]] = []
    for key, value in params.items():
        if key not in allowed:
            found.append((effect_type, key, "key outside the type's frame"))
            continue
        entry = F.KEYS.get(key)
        token = _token(value)
        if entry is None or token is None or not entry[1]:
            continue
        domain = set(entry[1])
        if token not in domain and not (_COMPATIBLE.get(token, set()) & domain):
            found.append((effect_type, key, f"value type {token} outside {sorted(domain)}"))
    return found


def frame_violations(node: Any) -> list[tuple[str, str, str]]:
    """Every frame violation under ``node`` (a spec's effects, modes, trigger, ... as `AbilitySpec` lists them)."""
    if not ENFORCE:
        return []
    found: list[tuple[str, str, str]] = []

    def walk(item: Any) -> None:
        if isinstance(item, dict):
            kind, params = item.get("type"), item.get("params")
            if isinstance(kind, str) and isinstance(params, dict) and kind in F.FRAMES:
                found.extend(node_violations(kind, params))
                walk(params)
                walk(item.get("condition"))
                return
            for value in item.values():
                walk(value)
        elif isinstance(item, (list, tuple)):
            for value in item:
                walk(value)
        elif hasattr(item, "params") and hasattr(item, "type") and isinstance(item.type, str):
            if item.type in F.FRAMES:
                found.extend(node_violations(item.type, item.params))
            walk(item.params)
            walk(getattr(item, "condition", None))

    walk(node)
    return found
