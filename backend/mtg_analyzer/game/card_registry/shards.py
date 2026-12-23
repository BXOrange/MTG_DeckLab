"""Declarative card-spec shards (ENG-80): pure-data catalogue entries, no Python module per card.

A *shard* is a JSON (``.json``: one entry, or ``.jsonl``: one entry per line) file under
``game/card_catalogue_data/``. It holds the same thing a ``game/card_catalogue/<letter>/<slug>.py`` module's
``register(name, factory)`` call holds, as data: the names it registers under and the card's `AbilitySpec`s.
`load_shards` globs the directory once at import (the last step of `card_registry/__init__`, after the ``.py`` catalogue),
validates every entry, and registers a `ShardFactory` through the ordinary `core.register`, so `specs_for`,
`is_registered`, `authored_source_files`, the binder and the acceptance gate need no special case.

Security boundary (CLAUDE.md): nothing derived from card text becomes code. The loader only ever builds
`AbilitySpec`/`EffectSpec` dataclasses out of JSON values: it never imports, evals or calls anything a shard names.
It fails closed on

- an unknown top-level key, `AbilitySpec` field, `EffectSpec` key or ``$`` marker (the one marker, ``$effect``, wraps
  an `EffectSpec` nested inside params/modes);
- an effect type the `EffectRegistry` does not know (the whitelist), an unknown ``ability_kind`` or a spec that fails
  `AbilitySpec.validate` (which also clamps magnitudes);
- a name already registered by a ``.py`` module or by another shard (never a silent override), a malformed file, a
  non-finite number or nesting deeper than `MAX_NESTING`.

The deeper gates (`frame_check`, `vocabulary`, `satisfiability`, `bind_from_catalogue`) read the registered specs
exactly as they read a ``.py`` card's, via ``tests/`` sweeps over the registry and ``scripts/accept_authored.py``.

File layout: one file per card (``<letter>/<slug>.json``) so parallel authors never edit the same file and git merges are
conflict-free; ``.jsonl`` is the per-batch alternative for a bulk conversion. Face names: ``names`` lists *every* name
the card registers under, exactly like several ``register(...)`` calls in a ``.py`` module (a split card's two halves, a
DFC/MDFC front, a combined ``Front // Back``); `specs_for`/`is_registered` already fall back from the combined name to
the front face.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from ...parser.oracle.catalogue import clause_primitives as _primitives
from ...parser.oracle.spec import ALLOWED_ABILITY_KINDS, AbilitySpec, EffectSpec, ParserProvenance, SpecValidationError
from . import core

#: Where shards live (sibling of `card_catalogue/`, the ``.py`` content package).
SHARD_DIR = Path(__file__).resolve().parent.parent / "card_catalogue_data"
SHARD_SUFFIXES = (".json", ".jsonl")
#: Marker key wrapping an `EffectSpec` that sits inside params/modes (everywhere else the position says it is one).
EFFECT_MARKER = "$effect"
#: Recursion guard: real specs nest a handful of levels (modes -> options -> effect -> params -> effects).
MAX_NESTING = 24

#: Marker effect types (``once_per_turn_marker`` ...): not registry effects, the binder folds them into the ability's
#: own flags before building effects, so they are whitelisted by being the parser's declared markers.
MARKER_TYPES = frozenset(v for k, v in vars(_primitives).items() if k.endswith("_MARKER") and isinstance(v, str))

_ENTRY_KEYS = frozenset({"names", "specs", "suppress_keywords", "entry_counters", "doc"})
_REQUIRED_ENTRY_KEYS = frozenset({"names", "specs"})
_EFFECT_KEYS = frozenset({"type", "params", "condition"})
_PROVENANCE_KEYS = frozenset({"version", "source", "confidence"})
_ABILITY_FIELDS = {f.name: f for f in dataclasses.fields(AbilitySpec)}


class ShardError(ValueError):
    """A shard entry is malformed, unsafe or collides with an existing registration (fail-closed, at import)."""


# --- decoding (data -> specs) -------------------------------------------------------------------------------------


def _decode_value(value: Any, depth: int = 0) -> Any:
    """A JSON value as spec data: containers are copied (a fresh object per call), ``{"$effect": ...}`` -> `EffectSpec`."""
    if depth > MAX_NESTING:
        raise ShardError(f"nesting deeper than {MAX_NESTING}")
    if isinstance(value, dict):
        if any(isinstance(k, str) and k.startswith("$") for k in value):
            if set(value) != {EFFECT_MARKER}:
                raise ShardError(f"unknown '$' marker in {sorted(value)}; only a lone {EFFECT_MARKER!r} is allowed")
            return _decode_effect(value[EFFECT_MARKER], depth + 1)
        return {k: _decode_value(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode_value(v, depth + 1) for v in value]
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ShardError("non-finite number")
        return value
    raise ShardError(f"unsupported value {type(value).__name__}")


def _decode_effect(data: Any, depth: int = 0) -> EffectSpec:
    if not isinstance(data, dict) or "type" not in data or not set(data) <= _EFFECT_KEYS:
        raise ShardError(f"an effect is an object with keys {sorted(_EFFECT_KEYS)} (type required): {data!r}"[:200])
    if not isinstance(data["type"], str):
        raise ShardError(f"effect type must be a string: {data['type']!r}")
    params = data.get("params") or {}
    condition = data.get("condition")
    if not isinstance(params, dict) or (condition is not None and not isinstance(condition, dict)):
        raise ShardError(f"effect params/condition must be objects: {data!r}"[:200])
    return EffectSpec(data["type"], _decode_value(params, depth + 1),
                      _decode_value(condition, depth + 1) if condition is not None else None)


def decode_spec(data: Any) -> AbilitySpec:
    """Fresh `AbilitySpec` from one shard spec object (strict keys; validated by the caller)."""
    if not isinstance(data, dict):
        raise ShardError(f"a spec must be an object: {data!r}"[:200])
    unknown = set(data) - set(_ABILITY_FIELDS)
    if unknown:
        raise ShardError(f"unknown AbilitySpec key(s) {sorted(unknown)}")
    if "ability_kind" not in data:
        raise ShardError("a spec needs 'ability_kind'")
    kwargs: dict[str, Any] = {}
    for key, value in data.items():
        if key == "effects":
            if not isinstance(value, list):
                raise ShardError("'effects' must be a list")
            kwargs[key] = [_decode_effect(e) for e in value]
        elif key == "parser":
            if not isinstance(value, dict) or not set(value) <= _PROVENANCE_KEYS:
                raise ShardError(f"'parser' takes only {sorted(_PROVENANCE_KEYS)}")
            kwargs[key] = ParserProvenance.from_dict(value)
        else:
            kwargs[key] = _decode_value(value)
    return AbilitySpec(**kwargs)


# --- encoding (specs -> data), the round-trip helper -----------------------------------------------------------------


def _encode_value(value: Any) -> Any:
    if isinstance(value, EffectSpec):
        return {EFFECT_MARKER: _encode_effect(value)}
    if isinstance(value, dict):
        return {k: _encode_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode_value(v) for v in value]
    return value


def _encode_effect(effect: EffectSpec) -> dict[str, Any]:
    data: dict[str, Any] = {"type": effect.type}
    if effect.params:
        data["params"] = _encode_value(effect.params)
    if effect.condition is not None:
        data["condition"] = _encode_value(effect.condition)
    return data


def encode_spec(spec: AbilitySpec) -> dict[str, Any]:
    """One `AbilitySpec` as shard data: every field that differs from its default, in declaration order."""
    data: dict[str, Any] = {}
    for f in dataclasses.fields(spec):
        value = getattr(spec, f.name)
        if f.name == "effects":
            if value:
                data[f.name] = [_encode_effect(e) for e in value]
        elif f.name == "parser":
            if value != ParserProvenance():
                data[f.name] = value.to_dict()
        elif f.default is not dataclasses.MISSING and value == f.default:
            continue
        elif f.name == "ability_kind" or value is not None:
            data[f.name] = _encode_value(value)
    return data


def _tuples_to_lists(value: Any) -> Any:
    if isinstance(value, EffectSpec):
        return EffectSpec(value.type, _tuples_to_lists(value.params), _tuples_to_lists(value.condition))
    if isinstance(value, dict):
        return {k: _tuples_to_lists(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_tuples_to_lists(v) for v in value]
    return value


def _has_tuple(value: Any) -> bool:
    if isinstance(value, tuple):
        return True
    if isinstance(value, EffectSpec):
        return _has_tuple(value.params) or _has_tuple(value.condition)
    if isinstance(value, dict):
        return any(_has_tuple(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_tuple(v) for v in value)
    return False


def entry_from_specs(names: Iterable[str], specs: list[AbilitySpec], *, suppress_keywords: Iterable[str] = (),
                     entry_counters: Optional[dict[str, Any]] = None, doc: str = "") -> dict[str, Any]:
    """A shard entry for ``specs`` (what `register` would receive), proven lossless.

    Raises `ShardError` if decoding the produced data does not give back equal specs (JSON has no tuples, so a tuple in
    a param is read back as a list; that is accepted only when it is the sole difference) -- a card whose specs do not
    survive the round trip needs a ``.py`` module."""
    entry: dict[str, Any] = {"names": list(names)}
    if doc:
        entry["doc"] = doc
    if suppress_keywords:
        entry["suppress_keywords"] = sorted(suppress_keywords)
    if entry_counters is not None:
        entry["entry_counters"] = entry_counters
    entry["specs"] = [encode_spec(s) for s in specs]
    back = [decode_spec(json.loads(json.dumps(d))) for d in entry["specs"]]
    if back != [_tuples_to_lists_spec(s) for s in specs]:
        raise ShardError("specs do not round-trip through JSON; keep this card as a .py module")
    return entry


def _tuples_to_lists_spec(spec: AbilitySpec) -> AbilitySpec:
    return dataclasses.replace(spec, **{
        f.name: _tuples_to_lists(getattr(spec, f.name))
        for f in dataclasses.fields(spec) if f.name not in ("ability_kind", "parser", "raw_text")
    })


def spec_has_tuples(specs: list[AbilitySpec]) -> bool:
    """Whether the JSON form changes a tuple into a list (informational for the conversion helper)."""
    return any(_has_tuple(getattr(s, f.name)) for s in specs for f in dataclasses.fields(s))


# --- the loader ---------------------------------------------------------------------------------------------------------


class ShardFactory:
    """The `register` factory of one shard entry: fresh specs on every call, decoded from the validated raw data."""

    def __init__(self, specs_data: list[dict[str, Any]], path: Path) -> None:
        self._specs_data = specs_data
        self.shard_path = path

    def __call__(self) -> list[AbilitySpec]:
        return [decode_spec(d) for d in self._specs_data]


def _check_entry(entry: Any, source: str) -> tuple[list[str], ShardFactory]:
    # function-scoped: effects/ must not depend on registry load order
    from ..effects.core import EffectRegistry
    from ..effects.replacements import ReplacementRegistry
    if not isinstance(entry, dict):
        raise ShardError(f"{source}: an entry must be an object")
    unknown = set(entry) - _ENTRY_KEYS
    missing = _REQUIRED_ENTRY_KEYS - set(entry)
    if unknown or missing:
        raise ShardError(f"{source}: unknown key(s) {sorted(unknown)}, missing key(s) {sorted(missing)}")
    names = entry["names"]
    if not (isinstance(names, list) and names and all(isinstance(n, str) and n.strip() for n in names)):
        raise ShardError(f"{source}: 'names' must be a non-empty list of card names")
    raw_specs = entry["specs"]
    if not isinstance(raw_specs, list):  # [] is legal: a .py card may register no abilities of its own (keyword-only text)
        raise ShardError(f"{source}: 'specs' must be a list")
    for key in ("suppress_keywords", "entry_counters"):
        if key in entry and entry[key] is not None and not isinstance(entry[key], list if key == "suppress_keywords" else dict):
            raise ShardError(f"{source}: bad {key!r}")
    try:
        specs = [decode_spec(d) for d in raw_specs]
        for spec in specs:
            if spec.ability_kind not in ALLOWED_ABILITY_KINDS:
                raise ShardError(f"unknown ability_kind {spec.ability_kind!r}")
            registry = ReplacementRegistry if spec.ability_kind == "replacement" else EffectRegistry
            for effect in _all_effects(spec):
                if effect.type not in MARKER_TYPES and not registry.is_registered(effect.type):
                    raise ShardError(f"effect type {effect.type!r} is not registered for a {spec.ability_kind!r} ability")
            spec.validate()
    except (ShardError, SpecValidationError, TypeError) as exc:
        raise ShardError(f"{source}: {exc}") from exc
    return names, ShardFactory(raw_specs, Path(source.split("#", 1)[0]))


def _all_effects(node: Any) -> Iterable[EffectSpec]:
    """Every `EffectSpec` anywhere inside a decoded spec (effects, modes options, nested params)."""
    if isinstance(node, EffectSpec):
        yield node
        yield from _all_effects(node.params)
        yield from _all_effects(node.condition)
    elif isinstance(node, AbilitySpec):
        for f in dataclasses.fields(node):
            yield from _all_effects(getattr(node, f.name))
    elif isinstance(node, dict):
        for v in node.values():
            yield from _all_effects(v)
    elif isinstance(node, (list, tuple)):
        for v in node:
            yield from _all_effects(v)


def _reject_constant(token: str) -> Any:
    raise ShardError(f"non-finite number {token}")


def _entries_of(path: Path) -> list[tuple[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".jsonl":
            return [(f"{path}#{i}", json.loads(line, parse_constant=_reject_constant))
                    for i, line in enumerate(text.splitlines(), 1) if line.strip()]
        return [(str(path), json.loads(text, parse_constant=_reject_constant))]
    except (OSError, ValueError) as exc:
        raise ShardError(f"{path}: unreadable shard ({exc})") from exc


def shard_paths(root: Path = SHARD_DIR) -> list[Path]:
    """Every shard file under ``root``, sorted (deterministic registration order)."""
    if not root.is_dir():
        return []
    return sorted(p for p in root.rglob("*") if p.suffix in SHARD_SUFFIXES and p.is_file())


def load_shards(root: Path = SHARD_DIR, *, register: Callable[..., None] = core.register,
                taken: Optional[Callable[[str], Optional[str]]] = None) -> int:
    """Register every shard under ``root``; returns the entry count. Raises `ShardError` on the first bad entry.

    ``register``/``taken`` are injectable so tests can load into an isolated registry: ``taken(key)`` returns a
    description of whoever owns ``key`` already (default: the live `core._REGISTRY`, covering every ``.py`` module and
    earlier shards)."""
    if taken is None:
        def taken(key: str) -> Optional[str]:
            factory = core._REGISTRY.get(key)  # noqa: SLF001
            if factory is None:
                return None
            return str(getattr(factory, "shard_path", None) or "a .py catalogue module")
    count = 0
    for path in shard_paths(root):
        for source, entry in _entries_of(path):
            names, factory = _check_entry(entry, source)
            for name in names:
                owner = taken(name.strip().lower())
                if owner is not None:
                    raise ShardError(f"{source}: {name!r} is already registered by {owner}; a card has exactly one source")
            kwargs: dict[str, Any] = {}
            if entry.get("suppress_keywords"):
                kwargs["suppress_keywords"] = tuple(entry["suppress_keywords"])
            if entry.get("entry_counters") is not None:
                kwargs["entry_counters"] = entry["entry_counters"]
            for name in names:
                register(name, factory, **kwargs)
            count += 1
    return count
