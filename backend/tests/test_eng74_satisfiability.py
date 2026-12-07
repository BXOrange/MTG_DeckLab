"""ENG-74 M1 (section 9 rule 6, Evidence): a MODELED filter or target frame can match some object, and a (type, key) pair
carries only the words its consumer reads."""

from __future__ import annotations

import pytest

from mtg_analyzer.parser.oracle import placements, satisfiability as sat, target_frames as tf, vocabulary as vocab
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec, SpecValidationError
from mtg_analyzer.parser.oracle.type_key_words import TYPE_KEY_WORDS

def _modeled_halves(cards):
    """``(name, specs)`` of every MODELED front face and every parser-MODELED castable back half: the specs
    `card_registry.card_coverage` counts as claimed (BUG-86), which a front-only walk misses (Goldbug's back half)."""
    from mtg_analyzer.parser.oracle.gate import castable_back_half

    for printed in cards:
        result = parse_oracle(printed)
        if result.modeled:
            yield printed.name, result.specs
        back = castable_back_half(printed)
        if back is not None:
            back_result = parse_oracle(back)
            if back_result.modeled:
                yield f"{printed.name} (back half)", back_result.specs


# --- the satisfiability check ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("filt,object_class", [
    ({"card_type": "creature", "subtype": "elf"}, "any"),
    ({"subtype": "elf"}, "spell"),  # a Kindred spell carries a creature type (RULE 308)
    ({"card_type": "creature", "subtype": "forest"}, "any"),  # Dryad Arbor: Land Creature - Forest Dryad
    ({"card_type": "land", "basic": True, "subtype": "forest"}, "any"),
    ({"card_type": "instant", "subtype": "arcane"}, "spell"),
    ({"card_type": "planeswalker", "subtype": "jace"}, "any"),  # a subtype no table owns is not judged
    ({"subtype": "$chosen_type", "card_type": "creature"}, "any"),
    ({"color_any": ["W", "U"], "without_color": ["W"]}, "any"),
    ({"any_of": [{"card_type": "land"}, {"subtype": "elf"}], "without_card_type": "land"}, "any"),
    ({"keyword": "flying", "min_power": 3}, "any"),  # keys this module does not read constrain nothing
])
def test_satisfiable_filters_pass(filt, object_class):
    assert sat.filter_problem(filt, object_class) is None


@pytest.mark.parametrize("filt,object_class,reason", [
    ({"card_type": "instant", "subtype": "forest"}, "any", "no object"),  # a Forest is a land, an instant has no land type
    ({"subtype": "forest"}, "spell", "no object"),  # RULE 305.9: a land is never a spell
    ({"card_type": "creature", "without_card_type": "creature"}, "any", "no object"),
    ({"card_type": "instant", "card_type_any": ["land"]}, "any", "no object"),  # an instant is no land
    ({"color": "W", "without_color": "W"}, "any", "required and excluded"),
    ({"colorless": True, "color": "R"}, "any", "colourless"),
    ({"color": "W", "colorless": True}, "any", "colourless"),
    ({"token": True, "nontoken": True}, "any", "token"),
    ({"basic": True, "nonbasic": True}, "any", "supertype"),
    ({"legendary": True, "nonlegendary": True}, "any", "supertype"),
    ({"basic": True, "card_type": "instant"}, "any", "no object"),  # RULE 205.4a: basic is a land supertype
    ({"all_types": ["legendary", "legendary"], "without_card_type": "creature", "subtype": "elf", "card_type": "land",
      "without_subtype": "elf"}, "any", "excluded"),
    ({"any_of": [{"subtype": "forest"}], "card_type": "instant"}, "any", "no object"),
])
def test_unsatisfiable_filters_are_found(filt, object_class, reason):
    assert reason in (sat.filter_problem(filt, object_class) or "")


def test_a_frame_with_no_possible_target_is_found():
    nothing = tf.Frame((tf.Pool("permanent", "battlefield", (tf.Term(types=("instant",)),)),))
    assert sat.frame_problem(nothing) is not None
    spell_forest = tf.Frame((tf.Pool("spell", "stack", (tf.Term(subtypes=("forest",)),)),))
    assert sat.frame_problem(spell_forest) is not None
    # One satisfiable pool is enough, and a pool with no terms names every object of its class.
    mixed = tf.Frame((tf.Pool("permanent", "battlefield", (tf.Term(types=("instant",)),)),
                      tf.Pool("permanent", "battlefield", (tf.Term(types=("creature",)),))))
    assert sat.frame_problem(mixed) is None
    assert sat.frame_problem(tf.Frame((tf.Pool("player", None),))) is None


def test_every_named_kind_frame_has_a_possible_target():
    assert {name: sat.frame_problem(frame) for name, frame in tf.KIND_FRAMES.items() if sat.frame_problem(frame)} == {}


def test_a_spell_filter_judges_a_spell_only_where_the_event_is_about_one():
    mana = {"event": "TAPPED_FOR_MANA", "spell_filter": {"card_type": "land"}}  # Sasaya's Essence: the tapped land
    cast = {"event": "SPELL_CAST", "spell_filter": {"card_type": "land"}}
    assert sat.unsatisfiable([mana]) == []
    assert [u.where for u in sat.unsatisfiable([cast])] == ["spell_filter"]


def test_the_check_is_wired_into_validation():
    impossible = AbilitySpec("spell_effect", [EffectSpec("pump", {"filter": {"card_type": "instant", "subtype": "forest"}})])
    with pytest.raises(SpecValidationError):
        impossible.validate()
    assert any(key == "unsatisfiable" for key, _ in impossible.vocabulary_violations())
    possible = AbilitySpec("spell_effect", [EffectSpec("pump", {"filter": {"card_type": "creature", "subtype": "elf"}})])
    assert not any(key == "unsatisfiable" for key, _ in possible.vocabulary_violations())


@pytest.mark.full_cache
def test_every_modeled_filter_and_frame_can_match_something(full_cache_parse):
    offenders = {}
    for name, specs in _modeled_halves(full_cache_parse.cards):
        found = [u for spec in specs for u in sat.unsatisfiable(
            [spec.effects, spec.modes, spec.trigger, spec.cost, spec.target, spec.additional_cost, spec.keyword])]
        if found:
            offenders[name] = [(u.where, u.reason, u.body) for u in found[:2]]
    assert not offenders, offenders


def test_hand_authored_catalogue_filters_and_frames_can_match_something():
    import mtg_analyzer.game.card_catalogue  # noqa: F401  registers every authored card
    from mtg_analyzer.game.card_registry import core

    offenders = {}
    for name, factory in core._REGISTRY.items():
        for spec in factory():
            found = sat.unsatisfiable(
                [spec.effects, spec.modes, spec.trigger, spec.cost, spec.target, spec.additional_cost, spec.keyword])
            if found:
                offenders[name] = [(u.where, u.reason) for u in found[:2]]
    assert not offenders, offenders


# --- the per-(type, key) words ---------------------------------------------------------------------------------------------


def test_every_pair_row_is_inside_its_keys_own_set_and_nonempty():
    own = {**vocab.PLAYER_SCOPE_SUBSETS, **placements.PLACEMENT_KEY_WORDS}
    problems = []
    for (context, key), words in TYPE_KEY_WORDS.items():
        if not words:
            problems.append((context, key, "empty"))
        elif key in own and not words <= own[key]:
            problems.append((context, key, sorted(words - own[key])))
    assert not problems, problems


def test_the_narrowed_pairs_the_ticket_names():
    # optional reads `acting` only as "chooser" (composition.OptionalEffect); "controller" is another type's word.
    assert vocab.vocabulary_violations(EffectSpec("optional", {"acting": "controller"})) == [("acting", "controller")]
    assert vocab.vocabulary_violations(EffectSpec("optional", {"acting": "chooser"})) == []
    assert vocab.vocabulary_violations(EffectSpec("trigger_subject_referent", {"acting": "controller"})) == []
    # dig_until never reads library_top as a rest destination.
    assert vocab.vocabulary_violations(EffectSpec("dig_until", {"rest_destination": "library_top"})) == [
        ("rest_destination", "library_top")]
    assert vocab.vocabulary_violations(EffectSpec("dig_until", {"rest_destination": "library_bottom_random"})) == []
    # player_hexproof: hexproof / shroud only (registry._player_keywords_static rejects the rest at bind).
    assert vocab.vocabulary_violations(EffectSpec("player_hexproof", {"keywords": ["flying"]})) == [("keywords", "flying")]
    assert vocab.vocabulary_violations(EffectSpec("player_hexproof", {"keywords": ["Shroud"]})) == []
    # a pair with no row keeps the key's own set
    assert vocab.vocabulary_violations(EffectSpec("pump", {"scope": "you"})) == []


def test_a_dict_context_narrows_by_the_param_key_it_sits_under():
    assert vocab.vocabulary_violations({"condition": {"kind": "x", "controller": "opponents"}}) == [("controller", "opponents")]
    assert vocab.vocabulary_violations({"condition": {"kind": "x", "controller": "opponent"}}) == []
    assert vocab.vocabulary_violations(
        EffectSpec("pump", {}, condition={"kind": "x", "controller": "opponents"})) == [("controller", "opponents")]


def test_the_player_hexproof_row_matches_the_engines_keywords():
    from mtg_analyzer.game.continuous import PLAYER_KEYWORDS

    assert TYPE_KEY_WORDS[("player_hexproof", "keywords")] == frozenset(PLAYER_KEYWORDS)


@pytest.mark.full_cache
def test_every_pool_and_catalogue_pair_emission_is_inside_its_row(full_cache_parse):
    """A row is a claim about what a consumer reads; the pool and the catalogue are what the engine has been exercised on."""
    offenders = {}
    for name, specs in _modeled_halves(full_cache_parse.cards):
        bad = [violation for spec in specs for violation in spec.vocabulary_violations()]
        if bad:
            offenders[name] = bad[:3]
    assert not offenders, offenders
