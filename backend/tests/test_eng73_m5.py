"""ENG-73 M5: the four routed param spellings.

1. ``exclude_self`` ("another") is the universal ``excludes_source`` on every effect node (RULE 109.5).
2. proliferate's repetition count is ``count`` (``times`` stays only where it is a second magnitude beside ``count``).
3. ``kind_if_flag["kind"]`` is a kind slot: a frame in a spec, judged by `target_frames`, rewritten by `validate()`.
4. ``attach_kind`` has a closed vocabulary (RULE 702.6, 702.67, 702.151).
"""
import pytest

from mtg_analyzer.game.effects import EffectRegistry
from mtg_analyzer.parser.oracle import frames, target_frames, vocabulary
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec, SpecValidationError
from tests.support.deck_batch import filler, game


# -- 1. excludes_source ------------------------------------------------------------------------------------------------

def test_exclude_self_is_no_key_of_any_effect_frame():
    assert "exclude_self" not in frames.KEYS and all("exclude_self" not in f for f in frames.FRAMES.values())


@pytest.mark.parametrize("clause, effect_type", [
    ("sacrifice another creature", "sacrifice"),
    ("return another creature you control to its owner's hand", "choose_objects"),
    ("tap another untapped creature you control", "choose_objects"),
])
def test_the_parser_spells_another_as_excludes_source(clause, effect_type):
    (spec,) = match_clause(clause)
    assert spec.type == effect_type and spec.params["excludes_source"] is True and "exclude_self" not in spec.params


def test_the_old_spelling_fails_closed():
    spec = AbilitySpec("spell_effect", [EffectSpec("sacrifice", {"selector": "controller", "what": "creature", "exclude_self": True})])
    with pytest.raises(SpecValidationError):
        spec.validate()


@pytest.mark.parametrize("effect_type", ["sacrifice", "sacrifice_with_riders", "sacrifice_chosen_then", "choose_objects"])
def test_every_sacrifice_choice_never_offers_the_source(effect_type):
    """Execution evidence: with only the source to choose, nothing is sacrificed (RULE 701.21a: "another")."""
    engine = game()
    source = filler(engine, "Source", type_line="Creature", power=1, toughness=1)
    params = {"what": "creature", "count": 1, "excludes_source": True}
    if effect_type == "sacrifice":
        params["selector"] = "controller"
    if effect_type == "choose_objects":
        params["action"] = "sacrifice"
    engine.rules._apply_effect_specs([{"type": effect_type, "params": params}], source, [])
    assert source in engine.state.battlefield


def test_a_plain_sacrifice_may_still_take_the_source():
    engine = game()
    source = filler(engine, "Source", type_line="Creature", power=1, toughness=1)
    engine.rules._apply_effect_specs([{"type": "sacrifice", "params": {"what": "creature", "count": 1, "selector": "controller"}}], source, [])
    assert source not in engine.state.battlefield


def test_a_damage_modifier_excludes_its_own_source_through_the_same_key():
    from mtg_analyzer.parser.oracle.catalogue.damage_modifier_statics import _source_params

    assert _source_params("another red source you control")["excludes_source"] is True


# -- 2. times / count --------------------------------------------------------------------------------------------------

def test_proliferate_carries_count_and_the_parser_emits_it():
    assert frames.FRAMES["proliferate"] == ("count",)
    assert match_clause("proliferate twice") == [EffectSpec("proliferate", {"count": 2})]
    assert EffectRegistry.create("proliferate", {"count": 3}).times == 3
    assert EffectRegistry.create("proliferate", {}).times == 1


def test_times_stays_only_beside_count():
    """`times` is no proliferate or connive spelling; the types that keep it carry a second magnitude next to `count`."""
    holders = {t for t, f in frames.FRAMES.items() if "times" in f}
    assert "proliferate" not in holders
    assert all("count" in frames.FRAMES[t] for t in holders)


# -- 3. kind_if_flag ---------------------------------------------------------------------------------------------------

def _tear_asunder():
    import importlib

    from mtg_analyzer.game.card_registry import core

    importlib.import_module("mtg_analyzer.game.card_catalogue")  # registers the catalogue

    return core._REGISTRY["tear asunder"]()


def test_validate_rewrites_the_nested_kind_into_a_frame():
    (ability,) = _tear_asunder()
    ability.validate()
    node = ability.effects[0].params["kind_if_flag"]
    assert node["flag"] == "kicked" and isinstance(node["kind"], dict)
    assert target_frames.slot_kind(node["kind"]) == "nonland_permanent"
    assert target_frames.kind_names(ability.effects[0].params)["kind_if_flag"]["kind"] == "nonland_permanent"


def test_a_nested_kind_that_names_nothing_fails_closed():
    params = {"target_kind": "creature", "kind_if_flag": {"flag": "kicked", "kind": "no_such_kind"}}
    assert target_frames.slot_problems(params, "exile")
    with pytest.raises(SpecValidationError):
        AbilitySpec("spell_effect", [EffectSpec("exile", params)]).validate()


def test_the_effect_reads_the_nested_frame():
    """The behaviour (kicked Tear Asunder offers any nonland permanent) is `test_world_shaper_deck`; here the factory
    receives the frame and `TargetSpec` swaps it in as the kind of the requirement."""
    (ability,) = _tear_asunder()
    ability.validate()
    effect = EffectRegistry.create("exile", ability.effects[0].params)
    swapped = effect.target_spec.kind_if_flag["kind"]
    assert isinstance(swapped, dict) and target_frames.slot_kind(swapped) == "nonland_permanent"


# -- 4. attach_kind ----------------------------------------------------------------------------------------------------

def test_attach_kind_has_a_closed_vocabulary():
    assert vocabulary.ATTACH_KINDS == {"equip", "fortify", "reconfigure"}
    assert "attach_kind" in vocabulary.KEY_CHECKS
    node = {"type": "activation_cost_reduction", "params": {"attach_kind": "crew"}}
    assert vocabulary.vocabulary_violations(node) == [("attach_kind", "crew")]
    assert vocabulary.vocabulary_violations({"type": "x", "params": {"attach_kind": "equip"}}) == []


def test_an_unknown_attach_kind_is_refused_by_the_cost_parser_too():
    from mtg_analyzer.game.costs import parse_activation_cost

    with pytest.raises(ValueError):
        parse_activation_cost({"text": "{1}", "attach_kind": "crew"})
