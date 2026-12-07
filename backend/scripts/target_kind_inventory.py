"""Inventory of every target-kind string the specs emit and how the engine decides it (ENG-72 M1, S0b part 3).

For every parser-MODELED spec over the card cache and every hand-authored catalogue spec this records, per target-kind
string: the number of distinct cards, the emitters (the param key it travels under and the effect type that carries
it), and the mechanism that decides it today.  Reconciles the ticket's headline counts (allowed kinds, hand-named,
generated graveyard unions, frame-decomposed, hand-written branches) against the live source.

A *target-kind slot* is a param key whose value is a ``TargetSpec.kind``: ``target_kind``, every ``*_target_kind`` and
the per-slot ``*_kind`` patient keys of the multi-target types (``fighter_kind``, ``mover_kind``, ``what_kind``, ...),
plus the ``kind`` of an ``AbilitySpec.target`` dict.  The slot keys are read from ``parser/oracle/frames.KEYS`` (patient
role, ``*_kind``), not typed here.  Every string under such a key is recorded; a value no frame describes (a trigger-subject word, a sentinel) is reported
apart as ``not_a_kind``.

Decision mechanisms (``decided_by``):

* ``frame``           the kind has a structured frame in ``parser/oracle/target_frames`` (ENG-72 M2 onward: all of them);
* ``legacy:frame``    (before M2) a ``targeting.TARGET_FRAMES`` row;
* ``legacy:graveyard`` (before M2) the generated graveyard scope x type family;
* ``legacy:branch``   (before M2) a ``kind ==`` / ``kind in (...)`` branch of ``_legal_targets_for``;
* ``none``            allowed but not decided anywhere.

Run::

    python scripts/target_kind_inventory.py                       # parse the cache (about three minutes), print the summary
    python scripts/target_kind_inventory.py --specs-cache P       # reuse / write the pickle ``build_param_frames`` also reads
    python scripts/target_kind_inventory.py --json PATH --table PATH

Reads the card cache only (offline).  Never point ``MTG_CACHE_DIR`` at the production cache for a test run.
"""

from __future__ import annotations

import argparse
import ast
import collections
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

TARGETING = BACKEND / "mtg_analyzer" / "game" / "targeting.py"
#: The key of an ``AbilitySpec.target`` dict that holds the kind.
TARGET_DICT_KEY = "kind"
#: The one top-level slot key; the per-slot keys are found from the frames.
TOP_LEVEL_SLOT = "target_kind"
#: Ranking: how many example emitters the table lists per kind.
EXAMPLE_LIMIT = 3


def slot_keys() -> frozenset[str]:
    """Every param key that carries a target kind: the closed `target_frames.KIND_SLOT_KEYS` (ENG-72 M3)."""
    from mtg_analyzer.parser.oracle import target_frames

    return target_frames.KIND_SLOT_KEYS


def slot_key_candidates() -> frozenset[str]:
    """The keys of the ENG-71 frames that *look* like kind slots (``target_kind`` and the patient-role ``*_kind`` string
    keys): `slot_keys` must be this set less the two keys that are not requirements (``attach_kind``, ``defender_kind``)."""
    from mtg_analyzer.parser.oracle import frames as F

    keys = {TOP_LEVEL_SLOT}
    for key, (role, domain, _family) in F.KEYS.items():
        if key.endswith("_kind") and role == "patient" and "str" in domain:
            keys.add(key)
    return frozenset(keys)


def branch_kinds() -> dict[str, int]:
    """Kind string -> line of the ``kind ==`` / ``kind in (...)`` test that names it in ``targeting.py`` (legacy)."""
    found: dict[str, int] = {}
    tree = ast.parse(TARGETING.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "kind"):
            continue
        for op, comparator in zip(node.ops, node.comparators):
            if isinstance(op, ast.Eq) and isinstance(comparator, ast.Constant) and isinstance(comparator.value, str):
                found.setdefault(comparator.value, node.lineno)
            elif isinstance(op, ast.In) and isinstance(comparator, (ast.Tuple, ast.List, ast.Set)):
                for element in comparator.elts:
                    if isinstance(element, ast.Constant) and isinstance(element.value, str):
                        found.setdefault(element.value, node.lineno)
    return found


def _target_frames():
    """``parser/oracle/target_frames`` once ENG-72 M1 has landed it, else ``None`` (the script also runs on older trees)."""
    try:
        from mtg_analyzer.parser.oracle import target_frames
    except ImportError:
        return None
    return target_frames


def decided_by(kind: str, targeting, frame_kinds: frozenset[str], branches: dict[str, int]) -> str:
    if kind in frame_kinds:
        return "frame"
    legacy_frames = getattr(targeting, "TARGET_FRAMES", None)
    if legacy_frames is not None and kind in legacy_frames:
        return "legacy:frame"
    graveyard = getattr(targeting, "_GRAVEYARD_TARGET_KINDS", frozenset())
    if kind in graveyard:
        return "legacy:graveyard"
    if kind in branches:
        return "legacy:branch"
    return "none"


def walk(node, slots: frozenset[str], allowed: frozenset[str], on_hit):
    """Visit every ``(slot key, kind, effect type, has creature_filter)`` under ``node`` (shape-based walk)."""
    from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec

    if isinstance(node, EffectSpec):
        _walk_params(node.params, node.type, slots, allowed, on_hit)
        walk(node.condition, slots, allowed, on_hit)
    elif isinstance(node, AbilitySpec):
        target = getattr(node, "target", None)
        if isinstance(target, dict) and isinstance(target.get(TARGET_DICT_KEY), str):
            on_hit("target.kind", target[TARGET_DICT_KEY], f"ability:{node.kind}", "creature_filter" in target)
        for name in ("effects", "modes", "trigger", "cost", "additional_cost", "keyword", "alt_cost"):
            walk(getattr(node, name, None), slots, allowed, on_hit)
    elif isinstance(node, dict):
        node_type, node_params = node.get("type"), node.get("params")
        if isinstance(node_type, str) and isinstance(node_params, dict):
            _walk_params(node_params, node_type, slots, allowed, on_hit)
            walk(node.get("condition"), slots, allowed, on_hit)
            return
        for value in node.values():
            walk(value, slots, allowed, on_hit)
    elif isinstance(node, (list, tuple)):
        for value in node:
            walk(value, slots, allowed, on_hit)


def _walk_params(params, effect_type, slots, allowed, on_hit) -> None:
    if not isinstance(params, dict):
        return
    for key, value in params.items():
        if key in slots and isinstance(value, dict):
            # ENG-72 M3b: a spec states the requirement as a frame; the inventory counts it under the canonical kind name.
            from mtg_analyzer.parser.oracle import target_frames

            try:
                value = target_frames.slot_kind(value)
            except (ValueError, TypeError):
                value = None
        if key in slots and isinstance(value, str):
            on_hit(key, value, effect_type, bool(params.get("creature_filter")))
        else:
            walk(value, slots, allowed, on_hit)


def inventory(parsed, authored, slots, allowed) -> dict[str, dict]:
    """Kind -> ``{"cards": set, "parser": set, "authored": set, "emitters": Counter, "with_creature_filter": set}``."""
    table: dict[str, dict] = collections.defaultdict(lambda: {
        "parser": set(), "authored": set(), "emitters": collections.Counter(), "with_creature_filter": set()})
    for origin, source in (("parser", parsed), ("authored", authored)):
        for card, specs in source.items():
            def hit(key, kind, effect_type, has_filter, card=card, origin=origin):
                row = table[kind]
                row[origin].add(card)
                row["emitters"][f"{effect_type}.{key}"] += 1
                if has_filter:
                    row["with_creature_filter"].add(card)
            walk(specs, slots, allowed, hit)
    return table


def engine_literals(allowed: frozenset[str]) -> dict[str, int]:
    """Kind strings the *engine* builds as ``TargetSpec(kind="...")`` literals (not reached by a spec walk)."""
    found: collections.Counter = collections.Counter()
    for path in (BACKEND / "mtg_analyzer").rglob("*.py"):
        if "__pycache__" in path.parts or "card_catalogue" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None)) == "TargetSpec":
                for keyword in node.keywords:
                    if keyword.arg == "kind" and isinstance(keyword.value, ast.Constant) and keyword.value.value in allowed:
                        found[keyword.value.value] += 1
    return dict(found)


def reconcile(targeting, allowed, branches) -> dict[str, int]:
    union_marker = "_types_"
    legacy_frames = getattr(targeting, "TARGET_FRAMES", {})
    graveyard = getattr(targeting, "_GRAVEYARD_TARGET_KINDS", None)
    frames = _target_frames()
    if graveyard is None and frames is not None:
        graveyard = frames.GRAVEYARD_KINDS
    graveyard = graveyard or frozenset()
    summary = {
        "allowed_kinds": len(allowed),
        "graveyard_family": len(graveyard & allowed),
        "graveyard_generated_unions": len([k for k in allowed if union_marker in k]),
        "hand_named": len(allowed - graveyard),
        "legacy_frame_rows": len(legacy_frames),
        "legacy_kind_branches": len([k for k in branches if k not in legacy_frames and k not in graveyard]),
    }
    if frames is not None:
        summary["frame_rows_hand_named"] = len(frames.KIND_FRAMES)
        summary["frame_kinds_total"] = len(frames.every_kind())
        summary["frame_kinds_not_in_allowed"] = sorted(frames.every_kind() - allowed)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--specs-cache", type=Path, default=None, help="pickle of (parsed, authored); written if absent")
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--table", type=Path, default=None)
    args = parser.parse_args()

    import build_param_frames as bpf
    from mtg_analyzer.game import targeting

    parsed, authored = bpf.harvest(args.specs_cache)
    frames = _target_frames()
    declared = frozenset(targeting.ALLOWED_TARGET_KINDS)
    frame_kinds = frames.every_kind() if frames is not None else frozenset()
    known = declared | frame_kinds
    slots = slot_keys()
    branches = branch_kinds()
    table = inventory(parsed, authored, slots, known)
    literals = engine_literals(known)

    def cards_of(kind: str) -> set[str]:
        return (table[kind]["parser"] | table[kind]["authored"]) if kind in table else set()

    rows = []
    for kind in sorted(known):
        row = table.get(kind)
        rows.append({
            "kind": kind,
            "cards": len(cards_of(kind)),
            "parser_cards": len(row["parser"]) if row else 0,
            "authored_cards": len(row["authored"]) if row else 0,
            "emitters": dict(row["emitters"].most_common()) if row else {},
            "with_creature_filter": len(row["with_creature_filter"]) if row else 0,
            "engine_literals": literals.get(kind, 0),
            "declared": kind in declared,
            "decided_by": decided_by(kind, targeting, frame_kinds, branches),
        })
    summary = reconcile(targeting, declared, branches)
    summary["not_a_kind_values"] = {k: len(cards_of(k)) for k in sorted(table) if k not in known}
    summary["emitted_but_not_declared"] = sorted(r["kind"] for r in rows if r["cards"] and not r["declared"])
    summary["kinds_emitted"] = sum(1 for r in rows if r["cards"])
    summary["kinds_never_emitted"] = sum(1 for r in rows if not r["cards"])
    summary["decided_by"] = dict(collections.Counter(r["decided_by"] for r in rows))
    summary["slot_keys"] = len(slots)
    summary["cards_with_any_kind"] = len({c for r in rows for c in cards_of(r["kind"])})
    summary["emitted_kinds_by_family"] = {
        "hand_named": sum(1 for r in rows if r["cards"] and "_graveyard_" not in r["kind"] and not r["kind"].startswith("graveyard_")),
        "graveyard_family": sum(1 for r in rows if r["cards"] and ("_graveyard_" in r["kind"] or r["kind"].startswith("graveyard_"))),
    }
    summary["slot_emitters_by_key"] = dict(collections.Counter(
        key.split(".", 1)[1] for r in rows for key in r["emitters"]).most_common())

    print(json.dumps(summary, indent=2))
    if args.json:
        args.json.write_text(json.dumps({"summary": summary, "kinds": rows}, indent=1), encoding="utf-8")
    if args.table:
        lines = ["| kind | cards | parser | authored | engine literals | with creature_filter | decided by | emitters |",
                 "| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |"]
        for r in sorted(rows, key=lambda r: (-r["cards"], r["kind"])):
            if "_types_" in r["kind"] and not r["cards"]:
                continue  # the unused generated unions are summarised, not listed
            top = ", ".join(f"{k} x{v}" for k, v in list(r["emitters"].items())[:EXAMPLE_LIMIT])
            lines.append(f"| `{r['kind']}` | {r['cards']} | {r['parser_cards']} | {r['authored_cards']} | "
                         f"{r['engine_literals']} | {r['with_creature_filter']} | {r['decided_by']} | {top} |")
        args.table.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
