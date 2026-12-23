"""Regenerate ``parser/oracle/frames.py`` (ENG-71, S0b part 2, section 9 rule 2): one frame per effect type.

A *frame* is the set of param keys an effect type may carry, each key with a role (an ``isa.ROLES`` role) or a
modifier class (filter, condition, selector, rider, presentation) and a value domain.  The baseline is measured, not
hand-written: this script

1. parses the whole card cache and evaluates every hand-authored catalogue card, collecting every effect node (a
   top-level ``EffectSpec`` or a nested ``{"type", "params"}`` node inside a composition) with the keys it emits;
2. runs every distinct emitted ``(type, params)`` through the real factory with a *recording* mapping, so the keys a
   factory reads are observed, not guessed (``EffectRegistry`` factories, ``ReplacementRegistry`` factories, and the
   binder-read marker types);
3. adds the keys the factory source reads on a path the cache does not reach (static AST read of ``p.get("k")``,
   ``p["k"]``, ``"k" in p`` on the factory and the module functions it calls), so a type nothing emits still gets a
   frame;
4. keeps a key *emitted but never read* out of the frame (section 9 rule 2: a key the effect does not read is a bug)
   and the build fails until the key is wired, dropped from the emitter, or its clause left unclaimed.

Run it after the parser or an effect factory changes::

    python scripts/build_param_frames.py                    # rewrite the module (about three minutes: a full parse)
    python scripts/build_param_frames.py --check            # exit 1 if frames.py is stale
    python scripts/build_param_frames.py --table PATH       # also write the per-type inventory table (markdown)
    python scripts/build_param_frames.py --specs-cache P    # reuse / write a pickle of the harvested specs (dev only)

Reads the card cache only (offline).  Never point ``MTG_CACHE_DIR`` at the production cache for a test run.
"""

from __future__ import annotations

import argparse
import ast
import collections
import inspect
import json
import pickle
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # param_key_roles

TARGET = BACKEND / "mtg_analyzer" / "parser" / "oracle" / "frames.py"
PACKAGE = BACKEND / "mtg_analyzer"

#: Keys the binder / registry reads for every effect type outside the factory (`EffectRegistry.create`,
#: `binding.core.build_effects`): stamped onto the built effect's target requirement, so no factory names them.
UNIVERSAL_EFFECT_KEYS = frozenset({
    "excludes_source", "target_chooser", "target_chooser_controls", "target_chooser_slots", "per_player",
    "excluding_trigger_subject", "excluding_trigger_subject_key", "distinct_from_others", "choose_new_targets",
})
#: `binding.core.build_replacements` pops ``active_if`` off every replacement before the factory runs.
UNIVERSAL_REPLACEMENT_KEYS = frozenset({"active_if"})
#: Keys read off a marker `EffectSpec` by `binding.core` (markers have no factory; the binder strips and folds them).
MARKER_READS: dict[str, frozenset[str]] = {
    "x_spend_color_marker": frozenset({"color"}),
    "x_cap_marker": frozenset({"selector"}),
    "once_per_turn_marker": frozenset({"count", "keyword"}),
    "activate_only_once_marker": frozenset({"keyword"}),
    "activation_condition_marker": frozenset({"condition"}),
    # The private `event_player_events` marker (PAR-132): the gate strips it at the top level but a nested ability body
    # (an emblem's) keeps it, so it is part of these two types' frames; the gate's antecedent check is its reader.
    "bind": frozenset({"event_player_events"}),
    "trigger_subject_referent": frozenset({"event_player_events"}),
}
#: Keys `game/effects/operands.pump_counted` reads off a pump's params (a plain dict after lowering, so unrecorded).
LOWERING_READS: dict[str, frozenset[str]] = {"pump": frozenset({"amount_from_count_selector_negative"})}

#: Keys read by a CONSUMER outside the factory, for a type whose params dict is kept or copied and read later (ENG-71 M3;
#: each list was read off the named code).  A type whose factory keeps or bulk-copies its params and is not listed here
#: fails the build, so no type is silently exempt from the key check.
CONSUMER_READS: dict[str, frozenset[str]] = {
    # `CreateTurnTriggerEffect` (effects/choices_actions.py) reads it off the inner spec to stamp the source's zone stay.
    "flip": frozenset({"source_only"}),
    # game/linked_exile.py `play_grant` (`feature=` "free" / "flash" / "mana_wildcard" / "life_payment" from continuous.py and lands_mixin).
    "linked_exile_permission": frozenset({"active_if", "card_filter", "flash", "free", "life_payment", "mana_wildcard",
                                          "only_lands", "only_spells", "own_only", "unlinked"}),
    # game/blitz.py `costs_for` / `_statics_for` (RULE 702.152) and `reduction_for`.
    "grant_blitz": frozenset({"active_if", "cost", "from_hand", "min_mana_value"}),
    "blitz_cost_reduction": frozenset({"active_if", "amount"}),
    "blitz_graveyard_permission": frozenset(),  # `blitz.graveyard_permission` tests the layer only
    # game/emblem_permissions.py `standing_damage_life_floor`.
    "damage_life_floor_static": frozenset({"floor"}),
    # game/effects/inspection.py `InspectCardsEffect` (`self.params[...]`).
    "inspect_cards": frozenset({"count", "optional_look", "reveal", "scope", "steps", "target_kind", "zone"}),
    # game/effects/player_windows.py `TimedPlayerProhibitionEffect` (`self.params`).
    "timed_player_prohibition": frozenset({"bounce_owner", "choose_name", "controller_id", "during_next_turn", "hand_only",
                                          "land_plays", "nonland", "restricted_name", "scope", "spell_types"}),
    # The factory splits three flags off and `rules/tokens_sagas_mixin` reads the rest as a token definition.
    "additional_creature_tokens": frozenset({"colors", "description", "fixed_amount", "is_artifact", "keywords", "only_artifact",
                                             "only_creature", "power", "subtypes", "token_name", "toughness"}),
    # The factory copies its params into `_prevent_damage_replacement`, which `static_reads` follows.
    "redirect_damage": frozenset(),
    # effects/counters_tokens.py `_grant_static` pops it off the nested static spec before building the static.
    "grant_protection_static": frozenset({"protection_from_trigger_spell_colors"}),
}

#: Receiver names a factory binds its params to; an AST read on one of these is a param-key read.
PARAM_NAMES = frozenset({"p", "params"})
STATIC_DEPTH = 3

RECORDED_CLASSES = ("agent", "patient", "source_zone", "dest_zone", "amount", "duration",
                    "filter", "condition", "selector", "rider", "presentation")


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


# --- harvesting ------------------------------------------------------------------------------------------------------

def harvest(specs_cache: Path | None):
    """``(parser_specs_by_card, authored_specs_by_card)``: every MODELED parser spec and every catalogue spec."""
    if specs_cache is not None and specs_cache.exists():
        return pickle.loads(specs_cache.read_bytes())
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.parser.oracle import frame_check
    from mtg_analyzer.parser.oracle.gate import parse_oracle
    from mtg_analyzer.services.card_database import CardDatabase

    frame_check.ENFORCE = False  # the baseline must not be filtered by the frames it is about to replace
    with CardDatabase(DB_PATH) as db:
        cards = db.list_cards()
    parsed: dict[str, list] = {}
    for index, card in enumerate(cards):
        result = parse_oracle(card)
        if result.modeled:
            parsed[card.name] = result.specs
        if index % 5000 == 0:
            log(f"  parsed {index}/{len(cards)}")
    import mtg_analyzer.game.card_catalogue  # noqa: F401  registers every authored card
    from mtg_analyzer.game.card_registry import core

    authored = {name: factory() for name, factory in core._REGISTRY.items()}
    if specs_cache is not None:
        specs_cache.write_bytes(pickle.dumps((parsed, authored)))
    return parsed, authored


def families():
    """``(effect factories, replacement factories, marker names)``."""
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.effects import EffectRegistry
    from mtg_analyzer.game.effects.replacements import ReplacementRegistry
    from mtg_analyzer.parser.oracle.catalogue import clause_primitives as cp

    markers = {value for name, value in vars(cp).items() if name.endswith("_MARKER") and isinstance(value, str)}
    return dict(EffectRegistry._factories), dict(ReplacementRegistry._factories), markers


def effect_nodes(obj, known: set[str], out: list) -> None:
    """Every effect node under ``obj`` (shape-based, as `AbilitySpec._clamp_nested`): ``(type, params)`` pairs."""
    from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec

    if isinstance(obj, EffectSpec):
        out.append((obj.type, obj.params))
        effect_nodes(obj.params, known, out)
        effect_nodes(obj.condition, known, out)
    elif isinstance(obj, AbilitySpec):
        for name in ("effects", "modes", "trigger", "cost", "target", "additional_cost", "keyword", "alt_cost"):
            effect_nodes(getattr(obj, name, None), known, out)
    elif isinstance(obj, dict):
        node_type, node_params = obj.get("type"), obj.get("params")
        if isinstance(node_type, str) and isinstance(node_params, dict) and node_type in known:
            out.append((node_type, node_params))
            effect_nodes(node_params, known, out)
            effect_nodes(obj.get("condition"), known, out)
            return
        for value in obj.values():
            effect_nodes(value, known, out)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            effect_nodes(value, known, out)


def static_emissions(known: set[str]) -> dict[str, set[str]]:
    """Keys written as literals into ``EffectSpec("type", {...})`` / ``{"type": ..., "params": {...}}`` in the source tree
    (engine-built and rarely-reached parser specs the cache walk cannot see)."""
    found: dict[str, set[str]] = collections.defaultdict(set)

    def literal_keys(node) -> set[str]:
        if isinstance(node, ast.Dict):
            return {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict":
            return {kw.arg for kw in node.keywords if kw.arg}
        return set()

    for path in PACKAGE.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", None)
                if name == "EffectSpec" and node.args and isinstance(node.args[0], ast.Constant) \
                        and isinstance(node.args[0].value, str) and node.args[0].value in known:
                    params = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "params"), None)
                    if params is not None:
                        found[node.args[0].value] |= literal_keys(params)
            elif isinstance(node, ast.Dict):
                items = {k.value: v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and isinstance(k.value, str)}
                kind, params = items.get("type"), items.get("params")
                if isinstance(kind, ast.Constant) and isinstance(kind.value, str) and kind.value in known and params is not None:
                    found[kind.value] |= literal_keys(params)
    return found


# --- reads ---------------------------------------------------------------------------------------------------------------

class Recording(dict):
    """A params mapping that records every key a factory looks at; a bulk read (iteration, ``**p``, ``dict(p)``) flags
    the type, because the keys are then read later by whatever received the copy."""

    def __init__(self, data, record):
        super().__init__(data)
        self.record = record

    def get(self, key, *default):
        self.record["read"].add(key)
        return dict.get(self, key, *default)

    def __getitem__(self, key):
        self.record["read"].add(key)
        return dict.__getitem__(self, key)

    def __contains__(self, key):
        self.record["read"].add(key)
        return dict.__contains__(self, key)

    def pop(self, key, *default):
        self.record["read"].add(key)
        return dict.pop(self, key, *default)

    def setdefault(self, key, *default):
        self.record["read"].add(key)
        return dict.setdefault(self, key, *default)

    def _bulk(self):
        self.record["bulk"] = True

    def __iter__(self):
        self._bulk()
        return dict.__iter__(self)

    def keys(self):
        self._bulk()
        return dict.keys(self)

    def items(self):
        self._bulk()
        return dict.items(self)

    def values(self):
        self._bulk()
        return dict.values(self)

    def copy(self):
        self._bulk()
        return dict.copy(self)


def _holds(obj, target, depth=0, seen=None) -> bool:
    """Whether ``obj`` (an effect) keeps a reference to ``target`` (its recording params) for a later read."""
    seen = seen if seen is not None else set()
    if id(obj) in seen or depth > 3:
        return False
    seen.add(id(obj))
    if obj is target:
        return True
    if isinstance(obj, dict):
        values = list(obj.values())
    elif isinstance(obj, (list, tuple, set)):
        values = list(obj)
    elif hasattr(obj, "__dict__") and not isinstance(obj, type):
        values = list(vars(obj).values())
    else:
        return False
    return any(_holds(value, target, depth + 1, seen) for value in values)


_AST_CACHE: dict[str, ast.AST] = {}


def _function_nodes(fn):
    """The AST node(s) of ``fn``: its ``def``, or every lambda that starts on its first line."""
    try:
        path = inspect.getsourcefile(fn)
    except TypeError:
        return []
    if not path:
        return []
    tree = _AST_CACHE.get(path)
    if tree is None:
        tree = _AST_CACHE[path] = ast.parse(Path(path).read_text(encoding="utf-8"))
    first = fn.__code__.co_firstlineno
    nodes = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and first in (
                node.lineno, *(d.lineno for d in node.decorator_list)) and node.name == fn.__name__:
            nodes.append(node)
        elif isinstance(node, ast.Lambda) and node.lineno == first and fn.__name__ == "<lambda>":
            nodes.append(node)
    return nodes


def static_reads(fn, depth=STATIC_DEPTH, seen=None) -> set[str]:
    """Keys read by ``p.get("k")`` / ``p["k"]`` / ``"k" in p`` (receiver ``p`` or ``params``) in ``fn`` and in the
    module-level functions of ``mtg_analyzer.game`` it calls."""
    seen = seen if seen is not None else set()
    if fn in seen or depth < 0 or not hasattr(fn, "__code__"):
        return set()
    seen.add(fn)
    reads: set[str] = set()
    for root in _function_nodes(fn):
        receivers = set(PARAM_NAMES) | {a.arg for a in root.args.args[:1]}
        for node in ast.walk(root):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "pop", "setdefault") \
                    and isinstance(node.func.value, ast.Name) and node.func.value.id in receivers \
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                reads.add(node.args[0].value)
            elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in receivers \
                    and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                reads.add(node.slice.value)
            elif isinstance(node, ast.Compare) and isinstance(node.left, ast.Constant) and isinstance(node.left.value, str) \
                    and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops) \
                    and any(isinstance(c, ast.Name) and c.id in receivers for c in node.comparators):
                reads.add(node.left.value)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                callee = fn.__globals__.get(node.func.id)
                if inspect.isfunction(callee) and callee.__module__.startswith("mtg_analyzer.game"):
                    reads |= static_reads(callee, depth - 1, seen)
    return reads


_LOWERING_READS_CACHE: dict[str, set[str]] = {}


def lowering_param_reads() -> dict[str, set[str]]:
    """Param keys the ``operands.rule(...)`` lambdas read off the (plain, unrecorded) params dict, per effect type."""
    if not _LOWERING_READS_CACHE:
        from mtg_analyzer.game.effects import operands

        tree = ast.parse(Path(inspect.getsourcefile(operands)).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "rule" and node.args \
                    and isinstance(node.args[0], ast.Constant):
                keys = _LOWERING_READS_CACHE.setdefault(node.args[0].value, set())
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name) and sub.value.id == "p" \
                            and isinstance(sub.slice, ast.Constant) and isinstance(sub.slice.value, str):
                        keys.add(sub.slice.value)
                    elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "get" \
                            and isinstance(sub.func.value, ast.Name) and sub.func.value.id == "p" and sub.args \
                            and isinstance(sub.args[0], ast.Constant) and isinstance(sub.args[0].value, str):
                        keys.add(sub.args[0].value)
    return _LOWERING_READS_CACHE


# --- classification ------------------------------------------------------------------------------------------------------

def classify(key: str) -> str:
    """The role or modifier class of one param key, from the hand-maintained table `param_key_roles.ROLE_KEYS`.  There is
    no default: a key nobody classified fails the build (ENG-71 M4), so a new key gets a real role or modifier class
    (`rider` only for a genuine rider) when it is introduced."""
    import param_key_roles

    klass = param_key_roles.class_of(key)
    if klass is None:
        raise KeyError(key)
    return klass


def vocabulary_class_of(key: str) -> str | None:
    from mtg_analyzer.parser.oracle import vocabulary as V
    from mtg_analyzer.parser.oracle.subtype_forms import SUBTYPE_PARAM_KEYS
    from mtg_analyzer.parser.oracle.target_slots import KIND_SLOT_KEYS

    for name, keys in (("counter", V.COUNTER_KEYS), ("player_scope", V.PLAYER_SCOPE_KEYS), ("card_type", V.CARD_TYPE_KEYS),
                       ("type_line", V.TYPE_LINE_KEYS), ("color", V.COLOR_KEYS), ("keyword", V.KEYWORD_KEYS),
                       ("zone", V.ZONE_KEYS), ("subtype", SUBTYPE_PARAM_KEYS), ("placement", V.PLACEMENT_KEYS),
                       ("target_slot", KIND_SLOT_KEYS)):
        if key in keys:
            return name
    return None


def value_token(value) -> str | None:
    from mtg_analyzer.parser.oracle.spec import EffectSpec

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
    if isinstance(value, EffectSpec):
        return "spec"
    return "other"


# --- the build -----------------------------------------------------------------------------------------------------------

def build(specs_cache: Path | None, specs=None):
    """``(rows, key_table, stats)``; ``specs`` is an already harvested ``(parsed, authored)`` pair (the full-cache test's)."""
    from mtg_analyzer.parser.oracle import frame_check

    # ENG-80: `families()` imports the catalogue, which loads the JSON shards and validates them against the frames this
    # run is about to replace; a shard using a key the old frames lack would fail the import. Off for that import only,
    # so a test process that calls `build` keeps enforcing afterwards (`harvest` switches it off for its own parse).
    enforce, frame_check.ENFORCE = frame_check.ENFORCE, False
    try:
        effect_factories, replacement_factories, markers = families()
    finally:
        frame_check.ENFORCE = enforce
    factories = {**replacement_factories, **effect_factories}
    assert not set(effect_factories) & set(replacement_factories)
    known = set(factories) | markers
    parsed, authored = specs if specs is not None else harvest(specs_cache)

    emit = {"parser": collections.defaultdict(collections.Counter), "authored": collections.defaultdict(collections.Counter)}
    cards: dict[str, dict[str, set]] = collections.defaultdict(lambda: collections.defaultdict(set))
    tokens: dict[str, set[str]] = collections.defaultdict(set)  # key -> python value tokens, over every type
    samples: dict[tuple[str, str], dict] = {}
    for source, data in (("parser", parsed), ("authored", authored)):
        for name, specs in data.items():
            for spec in specs:
                nodes: list = []
                effect_nodes(spec, known, nodes)
                for node_type, params in nodes:
                    for key, value in params.items():
                        emit[source][node_type][key] += 1
                        cards[node_type][key].add(name)
                        token = value_token(value)
                        if token:
                            tokens[key].add(token)
                    samples.setdefault((node_type, repr(sorted(params.items(), key=lambda kv: kv[0]))), params)
    log(f"distinct emitted nodes: {len(samples)}")
    code_emitted = static_emissions(known)

    from mtg_analyzer.game.effects import operands

    records: dict[str, dict] = collections.defaultdict(lambda: {"read": set(), "bulk": False, "retained": False,
                                                                "errors": 0, "runs": 0})
    for (node_type, _), params in samples.items():
        if node_type in markers or node_type not in factories:
            continue
        record = records[node_type]
        record["runs"] += 1
        try:
            lowered = operands.lower(node_type, dict(params)) if node_type in effect_factories else dict(params)
        except Exception:
            record["errors"] += 1
            continue
        record["read"] |= {key for key in params if key not in lowered}  # a legacy spelling the lowering consumed
        recording = Recording(lowered, record)
        try:
            effect = factories[node_type](recording)
        except Exception:
            record["errors"] += 1
            continue
        if _holds(effect, recording):
            record["retained"] = True

    rows: dict[str, dict] = {}
    for node_type in sorted(known):
        family = "effect" if node_type in effect_factories else "replacement" if node_type in replacement_factories else "marker"
        emitted_parser = dict(emit["parser"].get(node_type, {}))
        emitted_authored = dict(emit["authored"].get(node_type, {}))
        emitted_code = set(code_emitted.get(node_type, set()))
        emitted = set(emitted_parser) | set(emitted_authored) | emitted_code
        record = records.get(node_type)
        # A bulk copy (`dict(p)`) reads every key through the recording; a type with declared consumer reads is judged by
        # the declaration instead, or an emitted key nothing reads would count as read.
        runtime = set(record["read"]) if record and not (node_type in CONSUMER_READS and (record["bulk"] or record["retained"])) else set()
        static = static_reads(factories[node_type]) if node_type in factories else set()
        universal = set(UNIVERSAL_EFFECT_KEYS if family == "effect" else UNIVERSAL_REPLACEMENT_KEYS if family == "replacement" else ())
        specific = set(MARKER_READS.get(node_type, ())) | set(LOWERING_READS.get(node_type, ()))
        specific |= {legacy for legacy, _, _ in operands._RULES.get(node_type, ())}  # spellings `operands.lower` consumes
        specific |= lowering_param_reads().get(node_type, set())
        specific |= set(CONSUMER_READS.get(node_type, ()))
        opaque = bool(record and (record["bulk"] or record["retained"]))
        if opaque and node_type not in CONSUMER_READS:
            raise SystemExit(f"{node_type}: params are kept or bulk-copied; declare its consumer's reads in CONSUMER_READS")
        read = (runtime | static | specific) - universal
        unread = sorted(emitted - read - universal)
        frame = sorted(read)
        rows[node_type] = {
            "family": family, "opaque": opaque and node_type in CONSUMER_READS, "emitted_parser": emitted_parser, "emitted_authored": emitted_authored,
            "emitted_code": sorted(emitted_code - set(emitted_parser) - set(emitted_authored)),
            "runtime_read": sorted(runtime), "static_read": sorted(static | specific), "universal": sorted(universal & emitted),
            "unread": unread, "frame": frame,
            "read_never_emitted": sorted(read - emitted), "errors": record["errors"] if record else 0,
            "runs": record["runs"] if record else 0, "cards": {key: len(cards[node_type][key]) for key in emitted if key in cards[node_type]},
        }

    all_keys = sorted({key for row in rows.values() for key in (*row["frame"], *row["unread"], *row["universal"])})
    import param_key_roles
    from mtg_analyzer.parser.oracle import target_frames

    unclassified = [key for key in all_keys if param_key_roles.class_of(key) is None]
    if unclassified:
        raise SystemExit(f"keys with no class in scripts/param_key_roles.py (classify each by hand): {unclassified}")
    stale = sorted(set(param_key_roles._CLASS_BY_KEY) - set(all_keys))
    if stale:
        raise SystemExit(f"scripts/param_key_roles.py classifies keys no frame carries (delete them): {stale}")
    key_table = {}
    for key in all_keys:
        vocab = vocabulary_class_of(key)
        domain = set(tokens.get(key, set()))
        if key in target_frames.KIND_SLOT_KEYS:
            # ENG-72 M3: a kind slot holds a target frame (a mapping, what the spec boundary writes), and still accepts a
            # kind string or a referent word (`trigger_subject`, `created`, ...), so both stay declared however the pool spells it
            domain.update({"dict", "str"})
        domain = sorted(domain)
        key_table[key] = (classify(key), tuple(domain), vocab)
    return rows, key_table, {"parsed_cards": len(parsed), "authored_cards": len(authored), "emitted_nodes": len(samples),
                             "parser_keys": len({k for t in emit["parser"].values() for k in t}),
                             "authored_keys": len({k for t in emit["authored"].values() for k in t}),
                             "parser_types": len(emit["parser"])}


# --- output --------------------------------------------------------------------------------------------------------------

def _wrapped_tuple(items, indent: str) -> str:
    if not items:
        return "()"
    one = "(" + ", ".join(repr(i) for i in items) + ("," if len(items) == 1 else "") + ")"
    if len(indent) + len(one) + 4 <= 118:
        return one
    lines, current = [], indent + "    "
    for item in items:
        piece = repr(item) + ", "
        if len(current) + len(piece) > 118:
            lines.append(current.rstrip())
            current = indent + "    "
        current += piece
    lines.append(current.rstrip())
    return "(\n" + "\n".join(lines) + "\n" + indent + ")"


def render(rows, key_table) -> str:
    out = ['"""Typed parameter frames: the param keys each effect type may carry (generated).',
           "",
           "Regenerate with ``python scripts/build_param_frames.py`` -- do not edit by hand.  ENG-71 (S0b, section 9 rule 2):",
           "every effect type (`EffectRegistry`, `ReplacementRegistry`, and the binder-read marker types) has a frame of",
           "allowed keys; every key has a role (an `isa.ROLES` role) or a modifier class and a value domain.  The baseline",
           "is measured from the card pool, the hand-authored catalogue and the factories' own reads; `frame_check`",
           "rejects a key outside the frame and a value outside the key's domain.  Pure data, no ``game/`` imports.",
           '"""',
           "", "from __future__ import annotations", "",
           "#: key -> (class, python value types observed, vocabulary family or None).  A class is an `isa.ROLES` role",
           "#: (agent, patient, source_zone, dest_zone, amount, duration) or a modifier class (filter, condition, selector,",
           "#: rider, presentation).  The value types are the baseline observed across the pool and the catalogue (None is",
           "#: always allowed: an unset optional param); the vocabulary family is checked through `vocabulary.KEY_CHECKS`.",
           "KEYS: dict[str, tuple[str, tuple[str, ...], str | None]] = {"]
    for key, (klass, domain, vocab) in key_table.items():
        out.append(f"    {key!r}: ({klass!r}, {domain!r}, {vocab!r}),")
    out += ["}", "",
            "#: Keys the binder reads for every effect type of a family (`EffectRegistry.create`, `build_effects`,",
            "#: `build_replacements`) and stamps onto what it built: allowed on every type of that family, so no frame lists them.",
            f"UNIVERSAL_EFFECT_KEYS: frozenset[str] = frozenset({sorted(UNIVERSAL_EFFECT_KEYS)!r})",
            f"UNIVERSAL_REPLACEMENT_KEYS: frozenset[str] = frozenset({sorted(UNIVERSAL_REPLACEMENT_KEYS)!r})",
            "#: Types the replacement registry builds (their universal keys differ from an effect type's).",
            f"REPLACEMENT_TYPES: frozenset[str] = frozenset({_wrapped_tuple(sorted(t for t, r in rows.items() if r['family'] == 'replacement'), '')})",
            "",
            "#: effect type -> the keys its frame allows (every key is read by the type's factory, by the binder for every",
            "#: type, or retained and read later by the effect it builds).",
            "FRAMES: dict[str, tuple[str, ...]] = {"]
    for node_type, row in rows.items():
        out.append(f"    {node_type!r}: {_wrapped_tuple(row['frame'], '    ')},")
    out += ["}", ""]
    return "\n".join(out)


def table(rows, key_table, stats) -> str:
    out = ["# ENG-71 inventory: per effect type, keys emitted (parser,authored) vs keys read", "",
           f"stats: {json.dumps(stats)}", ""]
    for node_type, row in rows.items():
        emitted = sorted(set(row["emitted_parser"]) | set(row["emitted_authored"]) | set(row["emitted_code"]))
        if not emitted and not row["frame"]:
            continue
        out.append(f"## {node_type} [{row['family']}]{' RETAINED/BULK' if row['opaque'] else ''}")
        out.append("emitted: " + ", ".join(
            f"{k}={row['emitted_parser'].get(k, 0)}/{row['emitted_authored'].get(k, 0)}" + ("/code" if k in row["emitted_code"] else "")
            for k in emitted))
        out.append("read: " + ", ".join(sorted(set(row["runtime_read"]) | set(row["static_read"]) | set(row["universal"]))))
        out.append("emitted-not-read: " + (", ".join(row["unread"]) or "-"))
        out.append("read-never-emitted: " + (", ".join(row["read_never_emitted"]) or "-"))
        out.append("")
    return "\n".join(out)


def synonym_table(rows, key_table) -> str:
    """The per-role synonym table (ENG-71 M4, section 9 rule 2): keys grouped by role (class) and value domain, largest
    group first, each key with the effect types that frame it and the cards that emit it.  A group is a *candidate*
    synonym set (same role, same value domain); whether its members mean the same thing is a reading of the consumers,
    recorded in the ticket's block."""
    types_of: dict[str, list[str]] = collections.defaultdict(list)
    cards_of: dict[str, int] = collections.defaultdict(int)
    for node_type, row in rows.items():
        for key in row["frame"]:
            types_of[key].append(node_type)
        for key, count in row["cards"].items():
            cards_of[key] += count
    groups: dict[tuple, list[str]] = collections.defaultdict(list)
    for key, (klass, domain, vocab) in key_table.items():
        groups[(klass, domain, vocab)].append(key)
    out = ["# ENG-71 synonym table: candidate groups per role and value domain, largest first", ""]
    for (klass, domain, vocab), keys in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0][0], kv[0][1])):
        out.append(f"## {klass} / {'|'.join(domain) or 'untyped'} / {vocab or '-'}: {len(keys)} keys")
        for key in sorted(keys):
            out.append(f"- `{key}` ({len(types_of[key])} types, {cards_of[key]} card-nodes): {', '.join(sorted(types_of[key])[:6])}"
                       + (" ..." if len(types_of[key]) > 6 else ""))
        out.append("")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="exit 1 if frames.py differs from a fresh build")
    parser.add_argument("--table", type=Path, help="also write the per-type inventory table here")
    parser.add_argument("--synonyms", type=Path, help="also write the per-role synonym table (markdown) here")
    parser.add_argument("--specs-cache", type=Path, help="pickle of the harvested specs (dev: skips the 2.5 minute parse)")
    args = parser.parse_args()
    rows, key_table, stats = build(args.specs_cache)
    text = render(rows, key_table)
    if args.table:
        args.table.write_text(table(rows, key_table, stats), encoding="utf-8")
    if args.synonyms:
        args.synonyms.write_text(synonym_table(rows, key_table), encoding="utf-8")
    log(json.dumps(stats))
    unread = {t: r["unread"] for t, r in rows.items() if r["unread"]}
    log(f"types framed {len(rows)}; keys declared {len(key_table)}; emitted but unread {sum(map(len, unread.values()))}")
    if unread:
        # Section 9 rule 2: a key the effect does not read is a bug, not a frame entry. Wire it, stop emitting it, or
        # leave the clause unclaimed; there is no allowlist.
        log(f"emitted-but-unread keys (fix the emitter or the factory): {unread}")
        return 1
    if args.check:
        if TARGET.read_text(encoding="utf-8") != text:
            log("frames.py is stale: run python scripts/build_param_frames.py")
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
