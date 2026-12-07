"""ENG-71 M4 (section 9 rule 2): every param key has a hand-assigned role or modifier class, and the synonym spellings
merged in M4 are gone from the frames (one key per role and meaning)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from mtg_analyzer.game import isa
from mtg_analyzer.parser.oracle import frame_check, frames
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

#: Spellings M4 merged onto an existing key (old -> the key that now carries it).
MERGED_KEYS = {
    "selector_player": "group_player",  # `tap`'s player scope: the same words and reading as every group verb's
    "enter_tapped": "tapped",           # `enter_as_copy`
    "enters_tapped": "tapped",          # `graveyard_cast_permission`
    "exclude_source": "excludes_source",  # `sacrifice` / `sacrifice_with_riders`: "another" (ENG-71 M4: exclude_self; ENG-73 M5)
    "exclude_self": "excludes_source",    # ENG-73 M5: every "another"/"other" source exclusion is the one universal key
    "counters": "count",                # `discard_to_battlefield`: how many counters
}


def _roles():
    spec = importlib.util.spec_from_file_location("param_key_roles", SCRIPTS / "param_key_roles.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_declared_key_has_exactly_one_class_and_the_table_names_no_other_key():
    roles = _roles()
    classes = set(isa.ROLES) | set(frame_check.MODIFIER_CLASSES)
    assert set(roles.ROLE_KEYS) == classes
    assert set(roles._CLASS_BY_KEY) == set(frames.KEYS)
    assert all(roles.class_of(key) == entry[0] for key, entry in frames.KEYS.items())


def test_a_key_nobody_classified_has_no_default_class():
    assert _roles().class_of("a_key_nobody_classified") is None


def test_merged_spellings_are_not_keys_any_more():
    for old, new in MERGED_KEYS.items():
        assert old not in frames.KEYS and new in frames.KEYS, (old, new)
        assert all(old not in frame for frame in frames.FRAMES.values()), old


@pytest.mark.parametrize("effect_type, key", [
    ("tap", "group_player"), ("enter_as_copy", "tapped"), ("graveyard_cast_permission", "tapped"),
    ("sacrifice", "excludes_source"), ("sacrifice_with_riders", "excludes_source"), ("discard_to_battlefield", "count"),
])
def test_the_merged_key_is_part_of_the_types_frame(effect_type, key):
    assert key in frames.FRAMES[effect_type] or key in frames.UNIVERSAL_EFFECT_KEYS  # ENG-73 M5: `excludes_source` is universal


def test_an_old_spelling_fails_closed():
    old = AbilitySpec("spell_effect", [EffectSpec("tap", {"selector": {"zone": "battlefield", "of": "you"}, "selector_player": "opponent"})])
    with pytest.raises(Exception):
        old.validate()
    new = AbilitySpec("spell_effect", [EffectSpec("tap", {"selector": {"zone": "battlefield", "of": "you"}, "group_player": "opponent"})])
    new.validate()


def test_tap_group_player_taps_only_the_named_players_group():
    """Execution evidence for the `selector_player` -> `group_player` merge: "tap all creatures target opponent controls"."""
    from tests.support.deck_batch import filler, game

    engine = game()
    mine = filler(engine, "Mine", type_line="Creature", power=1, toughness=1)
    theirs = [filler(engine, f"Theirs {i}", type_line="Creature", power=1, toughness=1, player="p2") for i in range(2)]
    source = filler(engine, "Source", type_line="Artifact")
    spec = {"type": "tap", "params": {"selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}},
                                      "group_player": "opponent"}}
    engine.rules._apply_effect_specs([spec], source, [engine.state.player_by_id("p2")])
    assert [o.tapped for o in theirs] == [True, True] and mine.tapped is False


def test_sacrifice_with_riders_excludes_source_never_sacrifices_the_source():
    """Execution evidence for `exclude_source` -> `excludes_source`: with only the source to sacrifice the failure rider runs."""
    from tests.support.deck_batch import filler, game

    engine = game()
    source = filler(engine, "Source", type_line="Creature", power=1, toughness=1)
    spec = {"type": "sacrifice_with_riders", "params": {
        "count": 1, "what": "creature", "excludes_source": True,
        "success": [{"type": "gain_life", "params": {"amount": 1}}], "failure": [{"type": "gain_life", "params": {"amount": 5}}]}}
    life = engine.state.player_by_id("p1").life
    engine.rules._apply_effect_specs([spec], source, [])
    assert engine.state.player_by_id("p1").life == life + 5
    assert source in engine.state.battlefield
