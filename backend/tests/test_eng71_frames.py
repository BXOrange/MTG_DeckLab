"""ENG-71 (S0b part 2, section 9 rule 2): every effect type has a frame; a key outside it fails closed."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

from mtg_analyzer.game import isa
from mtg_analyzer.parser.oracle import frame_check, frames
from mtg_analyzer.parser.oracle.gate import parse_oracle, spec_subtype_violations
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec, SpecValidationError

#: Distinct param keys in MODELED parser specs at PARSER_VERSION 1164 (section 9 baseline); it may only fall.
V1164_DISTINCT_PARAM_KEYS = 788
#: The generator sync test runs every distinct spec node of the whole cache through its real factory (about 200 s on
#: an idle machine; the 20 s pytest.ini default timed it out under load), like the other full-cache sweeps.
FULL_CACHE_SWEEP_TIMEOUT_SECONDS = 900
SCRIPT =Path(__file__).resolve().parents[1] / "scripts" / "build_param_frames.py"


def _generator():
    spec = importlib.util.spec_from_file_location("build_param_frames", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _spec(effect_type: str, **params) -> AbilitySpec:
    return AbilitySpec("spell_effect", [EffectSpec(effect_type, params)])


def test_every_registered_type_has_a_frame():
    import mtg_analyzer.game.card_catalogue  # noqa: F401  registers every authored card's types too
    from mtg_analyzer.game.effects import EffectRegistry
    from mtg_analyzer.game.effects.replacements import ReplacementRegistry
    from mtg_analyzer.parser.oracle.catalogue import clause_primitives

    markers = {v for name, v in vars(clause_primitives).items() if name.endswith("_MARKER") and isinstance(v, str)}
    missing = (set(EffectRegistry._factories) | set(ReplacementRegistry._factories) | markers) - set(frames.FRAMES)
    assert not missing, sorted(missing)
    assert set(frames.REPLACEMENT_TYPES) == set(ReplacementRegistry._factories) & set(frames.FRAMES)


def test_frames_name_declared_keys_roles_and_modifier_classes_only():
    classes = set(isa.ROLES) | set(frame_check.MODIFIER_CLASSES)
    assert {klass for klass, _, _ in frames.KEYS.values()} <= classes
    declared = {key for keys in frames.FRAMES.values() for key in keys}
    assert declared <= set(frames.KEYS)


def test_there_is_no_unread_key_allowlist_and_no_open_frame():
    """M3 closed both escape hatches: every emitted key is read, and every type's key check is on."""
    assert not hasattr(frames, "UNREAD_KEYS_PENDING_M3") and not hasattr(frames, "OPEN_FRAME_TYPES")


def test_a_factory_reads_only_declared_keys():
    """The static half of the read-coverage test: every ``p.get("k")`` / ``p["k"]`` / ``"k" in p`` in a factory (and the
    game functions it calls) names a key of the type's frame or a binder-universal key."""
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.effects import EffectRegistry
    from mtg_analyzer.game.effects.replacements import ReplacementRegistry

    generator = _generator()
    offenders = {}
    for effect_type, factory in {**ReplacementRegistry._factories, **EffectRegistry._factories}.items():
        universal = frames.UNIVERSAL_REPLACEMENT_KEYS if effect_type in frames.REPLACEMENT_TYPES else frames.UNIVERSAL_EFFECT_KEYS
        undeclared = generator.static_reads(factory) - set(frames.FRAMES[effect_type]) - set(universal)
        if undeclared:
            offenders[effect_type] = sorted(undeclared)
    assert not offenders, offenders


def test_a_type_that_keeps_its_params_declares_its_consumers_reads():
    generator = _generator()
    for effect_type, keys in generator.CONSUMER_READS.items():
        assert effect_type in frames.FRAMES
        assert set(keys) <= set(frames.FRAMES[effect_type]) | set(frames.UNIVERSAL_EFFECT_KEYS), effect_type


def test_the_frame_module_is_pure_data():
    tree = ast.parse(Path(frames.__file__).read_text(encoding="utf-8"))
    imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert all(isinstance(n, ast.ImportFrom) and n.module == "__future__" for n in imports)


def test_a_declared_key_passes_and_an_undeclared_key_fails_validation():
    _spec("damage", amount=3).validate()
    with pytest.raises(SpecValidationError, match="frame"):
        _spec("damage", amount=3, banana=1).validate()


def test_a_nested_effect_node_is_framed_too():
    nested = EffectSpec("damage", {"amount": 1, "banana": 1})
    assert any("banana" in str(v) for v in frame_check.frame_violations([{"type": "seq", "params": {"effects": [nested]}}]))


def test_a_value_outside_the_key_domain_fails_validation():
    assert frames.KEYS["amount"][1]  # the baseline observed value types for the amount role
    with pytest.raises(SpecValidationError, match="frame"):
        _spec("damage", amount=object()).validate()


def test_an_unset_optional_param_is_not_a_domain_violation():
    _spec("damage", amount=None).validate()


def test_binder_universal_keys_are_allowed_on_every_type_of_their_family():
    _spec("destroy", excludes_source=True, target_chooser="opponent").validate()
    _spec("prevent_damage", active_if={"kind": "your_turn"}).validate()
    with pytest.raises(SpecValidationError):
        _spec("destroy", active_if={"kind": "your_turn"}).validate()


def test_a_retained_params_type_is_framed_by_its_consumers_reads():
    assert frame_check.frame_violations([EffectSpec("linked_exile_permission", {"free": True})]) == []
    assert frame_check.frame_violations([EffectSpec("linked_exile_permission", {"never_declared": 1})])


def test_the_gain_control_emblem_body_carries_no_unread_amount():
    from mtg_analyzer.parser.oracle.catalogue.emblem_bodies import emblem_body_spec

    text = "at the beginning of your upkeep, gain control of target haunted creature for as long as it remains haunted"
    assert emblem_body_spec(text).effects[0].params == {}
    assert emblem_body_spec("at the beginning of your upkeep, ~ deals 3 damage to the owner of target haunted creature") \
        .effects[0].params == {"amount": 3}


def test_an_unframed_type_is_left_to_the_binder():
    assert frame_check.frame_violations([EffectSpec("not_a_registered_type", {"anything": 1})]) == []


def test_the_gate_leaves_a_clause_unclaimed_for_a_frame_violation():
    assert spec_subtype_violations(_spec("damage", amount=3, banana=1))


def test_the_enforce_switch_turns_the_check_off_for_the_generator():
    frame_check.ENFORCE = False
    try:
        _spec("damage", amount=3, banana=1).validate()
    finally:
        frame_check.ENFORCE = True


@pytest.mark.full_cache
def test_every_modeled_spec_stays_inside_its_frame(full_cache_parse):
    offenders = {}
    for printed in full_cache_parse.cards:
        result = parse_oracle(printed)
        if not result.modeled:
            continue
        bad = [v for spec in result.specs for v in frame_check.frame_violations([spec.effects, spec.modes, spec.trigger])]
        if bad:
            offenders[printed.name] = bad[:3]
    assert not offenders, offenders


@pytest.mark.full_cache
def test_every_hand_authored_spec_validates_against_its_frame():
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.card_registry import core

    offenders = {}
    for name, factory in core._REGISTRY.items():
        bad = [v for spec in factory() for v in frame_check.frame_violations([spec.effects, spec.modes, spec.trigger])]
        if bad:
            offenders[name] = bad[:3]
    assert not offenders, offenders


@pytest.mark.full_cache
def test_the_distinct_param_key_count_stays_below_the_v1164_baseline(full_cache_parse):
    generator = _generator()
    known = set(frames.FRAMES)
    nodes: list = []
    for printed in full_cache_parse.cards:
        result = parse_oracle(printed)
        if result.modeled:
            for spec in result.specs:
                generator.effect_nodes(spec, known, nodes)
    keys = {key for _, params in nodes for key in params}
    assert len(keys) <= V1164_DISTINCT_PARAM_KEYS, len(keys)


@pytest.mark.full_cache
@pytest.mark.timeout(FULL_CACHE_SWEEP_TIMEOUT_SECONDS)
def test_the_frame_module_is_in_sync_with_its_generator(full_cache_parse):
    generator = _generator()
    parsed = {}
    for printed in full_cache_parse.cards:
        result = parse_oracle(printed)
        if result.modeled:
            parsed[printed.name] = result.specs
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.card_registry import core

    authored = {name: factory() for name, factory in core._REGISTRY.items()}
    rows, key_table, _ = generator.build(None, specs=(parsed, authored))
    # The read-coverage test: no emitted key goes unread, and every declared key was observed read (recorded at run time
    # through the real factories, by static AST read, or declared by a documented consumer).
    assert {t: r["unread"] for t, r in rows.items() if r["unread"]} == {}
    unobserved = {t: sorted(set(r["frame"]) - set(r["runtime_read"]) - set(r["static_read"]))
                  for t, r in rows.items() if set(r["frame"]) - set(r["runtime_read"]) - set(r["static_read"])}
    assert not unobserved, unobserved
    assert generator.render(rows, key_table) == Path(frames.__file__).read_text(encoding="utf-8")
