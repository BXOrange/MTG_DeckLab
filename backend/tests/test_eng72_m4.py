"""ENG-72 M4: effect classes take a requirement as a frame mapping (no lowering to kind names), and decisions read structure."""

from __future__ import annotations

from mtg_analyzer.game import targeting
from mtg_analyzer.game.effects.registry import EffectRegistry
from mtg_analyzer.game.effects.assimilate import AssimilateEffect
from mtg_analyzer.game.effects import library
from mtg_analyzer.parser.oracle import target_frames as tf


def _frame(kind: str) -> dict:
    return tf.frame_for(kind).to_dict()


def test_the_registry_hands_a_class_the_frame_not_a_kind_name() -> None:
    effect = EffectRegistry.create("destroy", {"target_kind": _frame("creature_you_dont_control")})
    assert effect.target_spec.frame == tf.frame_for("creature_you_dont_control")
    assert effect.target_spec.kind == "creature_you_dont_control"  # the derived display / wire name


def test_a_player_requirement_is_recognised_by_structure() -> None:
    assert targeting.is_player_requirement(_frame("player")) and targeting.is_player_requirement("opponent")
    assert not targeting.is_player_requirement(_frame("creature")) and not targeting.is_player_requirement(None)
    assert not targeting.is_player_requirement("trigger_subject")


def test_a_skip_step_effect_targets_a_player_given_as_a_frame() -> None:
    effect = EffectRegistry.create("skip_next_step", {"step": "draw", "target_kind": _frame("player")})
    assert effect.target_spec is not None and effect.target_spec.frame == tf.frame_for("player")


def test_assimilate_polarity_reads_the_frame() -> None:
    effect = AssimilateEffect(target_kind=_frame("creature"))
    assert effect.target_polarity() == "harmful"
    assert AssimilateEffect(target_kind=_frame("graveyard_creature")).target_polarity() is None


def test_a_fight_side_is_implicit_only_for_a_referent_word_or_none() -> None:
    assert library._is_implicit_fight_subject(None) and library._is_implicit_fight_subject("trigger_subject")
    assert not library._is_implicit_fight_subject(_frame("creature"))
    assert not library._is_implicit_fight_subject("creature")


def test_a_counterspell_keeps_a_spell_frame_and_defaults_any_other_to_spell() -> None:
    mine = EffectRegistry.create("counter", {"target_kind": _frame("spell_you_dont_control")})
    assert mine.target_spec.frame == tf.frame_for("spell_you_dont_control")
    other = EffectRegistry.create("counter", {"target_kind": _frame("creature")})
    assert other.target_spec.frame == tf.frame_for("spell")


def test_a_graveyard_requirement_frame_is_resolved_once_for_untargeted_picks() -> None:
    assert targeting.graveyard_requirement_frame(_frame("graveyard_land")) == tf.frame_for("graveyard_land")
    assert targeting.graveyard_requirement_frame("creature") is None  # a battlefield requirement names no graveyard pool
    assert targeting.graveyard_requirement_frame(None) is None
