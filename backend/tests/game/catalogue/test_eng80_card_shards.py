"""ENG-80: declarative card-spec shards (`game/card_registry/shards.py`, data under `game/card_catalogue_data/`).

The loader is strict (unknown keys, non-whitelisted effect types and ``.py``/shard collisions fail loudly), shards register
through the ordinary `register`, and a converted card behaves exactly as its former ``.py`` module did.
"""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path

import pytest

from mtg_analyzer.game import card_registry
from mtg_analyzer.game.card_registry import core, shards
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.parser.oracle import frame_check
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec
from scripts import accept_authored as gate

#: Cards converted from `card_catalogue/<letter>/<slug>.py` to a shard when ENG-80 landed (their tests are unchanged).
CONVERTED = {
    "Banshee": "b/banshee.json",
    "Crooked Scales": "c/crooked_scales.json",
    "Astral Drift": "a/astral_drift.json",
    "Collective Inferno": "c/collective_inferno.json",
}
CATALOGUE = Path(core.__file__).resolve().parent.parent / "card_catalogue"

BOLT = {"names": ["Shard Bolt"], "specs": [
    {"ability_kind": "spell_effect", "effects": [{"type": "damage", "params": {"amount": 3, "target_kind": "any"}}]}]}


@pytest.fixture
def registry(monkeypatch):
    """A scratch copy of the live registry, so a test registers shards without touching the real one."""
    scratch = dict(core._REGISTRY)
    monkeypatch.setattr(core, "_REGISTRY", scratch)
    monkeypatch.setattr(core, "_SUPPRESSED_KEYWORDS", dict(core._SUPPRESSED_KEYWORDS))
    return scratch


def _load(tmp_path: Path, entry, name: str = "card.json") -> int:
    path = tmp_path / name
    path.write_text(entry if isinstance(entry, str) else json.dumps(entry), encoding="utf-8")
    return shards.load_shards(tmp_path)


def test_a_valid_shard_registers_and_returns_fresh_specs_each_call(tmp_path, registry):
    assert _load(tmp_path, BOLT) == 1
    assert card_registry.is_registered("shard bolt")
    first, second = registry["shard bolt"](), registry["shard bolt"]()
    assert first == second == [AbilitySpec("spell_effect", [EffectSpec("damage", {"amount": 3, "target_kind": "any"})])]
    assert first[0] is not second[0] and first[0].effects[0].params is not second[0].effects[0].params
    first[0].effects[0].params["amount"] = 99  # binding mutates specs; the next call must be unaffected
    assert registry["shard bolt"]()[0].effects[0].params["amount"] == 3


def test_a_jsonl_batch_registers_every_line(tmp_path, registry):
    other = {**BOLT, "names": ["Shard Bolt Two"]}
    assert _load(tmp_path, json.dumps(BOLT) + "\n\n" + json.dumps(other) + "\n", "batch.jsonl") == 2
    assert {"shard bolt", "shard bolt two"} <= set(registry)


def test_nested_effects_and_modes_round_trip(tmp_path, registry):
    nested = AbilitySpec("spell_effect", modes={
        "choose": 1, "options": [[EffectSpec("damage", {"amount": 1, "target_kind": "any"})], [EffectSpec("damage", {"amount": 2, "target_kind": "any"})]],
        "descriptions": ["a", "b"]})
    entry = shards.entry_from_specs(["Shard Modal"], [nested])
    assert "$effect" not in json.dumps(entry["specs"][0].get("effects", []))
    _load(tmp_path, entry)
    assert registry["shard modal"]() == [nested]


@pytest.mark.parametrize("mutate, why", [
    (lambda e: e.update(bogus=1), "unknown key"),
    (lambda e: e["specs"][0].update(bogus=1), "unknown AbilitySpec key"),
    (lambda e: e["specs"][0]["effects"][0].update(bogus=1), "an effect is an object"),
    (lambda e: e["specs"][0]["effects"][0].update(type="__import__('os').system"), "not registered"),
    (lambda e: e["specs"][0]["effects"][0].update(type="definitely_not_an_effect"), "not registered"),
    (lambda e: e["specs"][0].update(ability_kind="exec"), "ability_kind"),
    (lambda e: e["specs"][0]["effects"][0]["params"].update(x={"$import": "os"}), "unknown '\\$' marker"),
    (lambda e: e.update(names=[]), "'names'"),
    (lambda e: e.pop("specs"), "missing key"),
])
def test_a_malformed_or_unsafe_shard_is_rejected(tmp_path, registry, mutate, why):
    entry = copy.deepcopy(BOLT)
    mutate(entry)
    with pytest.raises(shards.ShardError, match=why):
        _load(tmp_path, entry)


@pytest.mark.parametrize("text", ["{not json", '{"names": ["X"], "specs": [{"ability_kind": "keyword", "keyword": {"n": NaN}}]}'])
def test_unreadable_and_non_finite_shards_are_rejected(tmp_path, registry, text):
    with pytest.raises(shards.ShardError):
        _load(tmp_path, text)


def test_a_replacement_effect_is_checked_against_the_replacement_whitelist(tmp_path, registry):
    entry = {"names": ["Shard Doubler"], "specs": [{"ability_kind": "replacement", "effects": [{"type": "double_damage"}]}]}
    assert _load(tmp_path, entry) == 1
    entry = {"names": ["Shard Doubler Two"], "specs": [{"ability_kind": "replacement", "effects": [{"type": "damage"}]}]}
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(shards.ShardError, match="not registered"):
        _load(other, entry)


def test_a_card_in_both_a_py_module_and_a_shard_fails_loudly(tmp_path, registry):
    assert "circle of solace" in registry  # a hand-authored .py card
    with pytest.raises(shards.ShardError, match="already registered by a .py catalogue module"):
        _load(tmp_path, {**BOLT, "names": ["Circle of Solace"]})


def test_the_collision_is_case_insensitive_and_covers_any_listed_face_name(tmp_path, registry):
    with pytest.raises(shards.ShardError, match="already registered"):
        _load(tmp_path, {**BOLT, "names": ["Shard Bolt", "CIRCLE OF SOLACE"]})


def test_two_shards_for_one_card_fail_loudly(tmp_path, registry):
    (tmp_path / "a.json").write_text(json.dumps(BOLT), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(BOLT), encoding="utf-8")
    with pytest.raises(shards.ShardError, match="already registered by .*a.json"):
        shards.load_shards(tmp_path)


def test_every_listed_face_name_registers_the_same_entry(tmp_path, registry):
    """A split / MDFC card registers under each castable face (and may add the combined name), like several register()s."""
    entry = {**BOLT, "names": ["Shard Front", "Shard Back", "Shard Front // Shard Back"]}
    _load(tmp_path, entry)
    assert registry["shard front"] is registry["shard back"] is registry["shard front // shard back"]
    assert card_registry.is_registered("Shard Back")


def test_a_combined_name_falls_back_to_the_front_face_like_a_py_registration(tmp_path, registry):
    _load(tmp_path, {**BOLT, "names": ["Shard Front"]})
    assert card_registry.is_registered("Shard Front // Shard Back")
    combined = Card(id="c", name="Shard Front // Shard Back", type_line="Instant // Instant")
    assert [s.ability_kind for s in card_registry.specs_for(combined)] == ["spell_effect"]


def test_suppress_keywords_and_entry_counters_pass_through(tmp_path, registry):
    entry = {**BOLT, "suppress_keywords": ["flying"], "entry_counters": {"is_x": False, "count": 2, "counter_type": "ice"}}
    _load(tmp_path, entry)
    assert core._SUPPRESSED_KEYWORDS["shard bolt"] == frozenset({"flying"})


def test_the_loader_never_executes_anything():
    tree = ast.parse(Path(shards.__file__).read_text(encoding="utf-8"))
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    called |= {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & {"eval", "exec", "compile", "__import__", "import_module", "getattr_static", "loads_code"}
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not imported & {"importlib", "pickle", "subprocess", "os"}


# --- the converted cards -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name, rel", sorted(CONVERTED.items()))
def test_a_converted_card_is_a_shard_with_no_py_module_left(name, rel):
    key = name.lower()
    assert key in core._REGISTRY and hasattr(core._REGISTRY[key], "shard_path")
    assert core.authored_source_files(name) == [shards.SHARD_DIR / rel]
    slug = Path(rel).stem
    assert not (CATALOGUE / Path(rel).parent / f"{slug}.py").exists()
    init = (CATALOGUE / Path(rel).parent / "__init__.py").read_text(encoding="utf-8")
    assert f"import {slug} " not in init and f"import {slug}\n" not in init


@pytest.mark.parametrize("name", sorted(CONVERTED))
def test_a_converted_cards_specs_validate_and_stay_in_frame(name):
    for spec in core._REGISTRY[name.lower()]():
        spec.validate()
        assert not frame_check.frame_violations([spec.effects, spec.modes, spec.trigger])


def test_the_shard_directory_holds_only_data_and_every_file_loads_cleanly():
    files = shards.shard_paths()
    assert files and all(p.suffix in shards.SHARD_SUFFIXES for p in shards.SHARD_DIR.rglob("*") if p.is_file())
    # Re-loading into an isolated registry proves each file validates on its own (the live load already did once).
    loaded: dict[str, object] = {}
    shards.load_shards(register=lambda n, f, **kw: loaded.__setitem__(n, f), taken=lambda k: None)
    assert len(loaded) >= len(CONVERTED)


def test_py_cards_survive_the_json_round_trip_losslessly():
    """The conversion helper's guarantee, on a spread of real hand-authored entries (including nested modes/params)."""
    sample = [f for k, f in sorted(core._REGISTRY.items()) if not hasattr(f, "shard_path")][::37]
    assert len(sample) > 30
    for factory in sample:
        specs = factory()
        entry = shards.entry_from_specs(["Sample"], specs)
        back = [shards.decode_spec(json.loads(json.dumps(d))) for d in entry["specs"]]
        assert back == [shards._tuples_to_lists_spec(s) for s in specs]


def test_a_shard_card_passes_the_acceptance_gate(tmp_path, registry):
    _load(tmp_path, BOLT)
    card = Card(id="b", name="Shard Bolt", type_line="Instant", is_instant=True, mana_cost_string="{R}",
                oracle_text="Shard Bolt deals 3 damage to any target.")
    [report] = gate.accept({"Shard Bolt": card}, run_tests=False)
    assert report.passed, [(c.name, c.detail) for c in report.checks]
    assert [c.name for c in report.checks] == ["authored", "frames", "bind", "execute"]
