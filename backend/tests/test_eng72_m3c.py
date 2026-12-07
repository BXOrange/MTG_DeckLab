"""ENG-72 M3c: the referent vocabulary under the kind slots, and the placement frame.

* A kind slot takes exactly a frame mapping, a named kind, or a word of `target_slots.REFERENTS`; every word declares the
  ``"<effect type>:<slot key>"`` pairs whose effect class reads it, and a pair nothing reads fails closed.
* ``destination``, ``rest_destination``, ``hit_destination``, ``chosen_fate`` (and their siblings) are words of the closed
  table `placements.PLACEMENTS`; each word decomposes into zone / position / order / modifiers / verb / timing, and each
  key accepts only its own subset (`placements.PLACEMENT_KEY_WORDS`).
"""

from __future__ import annotations

import inspect
import pathlib
import re

import pytest

import mtg_analyzer
from mtg_analyzer.game.effects.core import EffectRegistry
from mtg_analyzer.parser.oracle import frames as F
from mtg_analyzer.parser.oracle import placements as P
from mtg_analyzer.parser.oracle import target_frames as tf
from mtg_analyzer.parser.oracle import vocabulary as V
from mtg_analyzer.parser.oracle.gate import spec_subtype_violations
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec, SpecValidationError
from mtg_analyzer.parser.oracle.target_slots import KIND_SLOT_KEYS, REFERENTS

GAME_DIR = pathlib.Path(mtg_analyzer.__file__).parent / "game"

#: The referent words measured at PARSER_VERSION 1176 (parser-MODELED plus hand-authored).
MEASURED_REFERENTS = {
    "attached_permanent", "source", "previous_target", "trigger_subject", "created", "previous_target_2",
    "self_enchant_target", "first_created",
}
#: Effect types whose classes resolve a fight-family referent through the shared helper, not a literal of their own.
FIGHT_FAMILY = {"fight", "damage_equal_to_power"}


def _spec(effect_type: str, params: dict) -> AbilitySpec:
    return AbilitySpec("spell_effect", [EffectSpec(effect_type, params)])


# --- the referent vocabulary ---------------------------------------------------------------------------------------------------

class TestTheReferentVocabulary:
    def test_the_words_are_the_measured_ones(self) -> None:
        assert set(REFERENTS) == MEASURED_REFERENTS

    def test_a_referent_is_not_a_kind(self) -> None:
        # equip is no word of it: it lives under `attach_kind` (an equip cost kind), which is not a kind slot
        assert all(tf.frame_for(word) is None for word in REFERENTS)
        assert "equip" not in REFERENTS and "attach_kind" not in KIND_SLOT_KEYS

    def test_every_reader_names_a_slot_key_of_a_registered_effect_type(self) -> None:
        for word, referent in REFERENTS.items():
            assert referent.readers and referent.meaning, word
            for pair in referent.readers:
                effect_type, key = pair.split(":")
                assert key in KIND_SLOT_KEYS, (word, pair)
                assert effect_type in EffectRegistry._factories, (word, pair)
                assert key in F.FRAMES[effect_type], (word, pair)

    def test_every_reader_is_a_literal_in_the_effect_class_that_reads_it(self) -> None:
        import mtg_analyzer.game.card_catalogue  # noqa: F401  (registers the factories' effect modules)
        from mtg_analyzer.game.effects import library

        for word, referent in REFERENTS.items():
            for pair in sorted(referent.readers):
                effect_type, key = pair.split(":")
                built = EffectRegistry._factories[effect_type]({key: word})
                source = "".join(
                    inspect.getsource(cls) for cls in type(built).__mro__
                    if cls.__module__.startswith("mtg_analyzer.game.effects"))
                literal = re.search(rf"[\"']{word}[\"']", source) is not None
                if effect_type in FIGHT_FAMILY:
                    # one shared subject vocabulary for both sides of a fight and the one-sided dealer
                    literal = word in library._IMPLICIT_FIGHT_SUBJECTS
                assert literal, f"no {type(built).__name__} code reads {word!r} under {key!r}"


class TestTheSlotFailsClosed:
    @pytest.mark.parametrize("effect_type, key, word", [
        ("tap", "target_kind", "attached_permanent"), ("tap", "target_kind", "source"),
        ("exile", "target_kind", "previous_target"), ("fight", "other_kind", "previous_target_2"),
        ("attach", "target_kind", "created"), ("return_from_graveyard", "target_kind", "self_enchant_target"),
    ])
    def test_a_word_its_effect_reads_validates(self, effect_type, key, word) -> None:
        _spec(effect_type, {key: word}).validate()

    @pytest.mark.parametrize("word", ["banana", "attached", "$chosen_type", "", "equip"])
    def test_a_word_outside_the_vocabulary_is_refused_by_validate_and_the_gate(self, word) -> None:
        spec = _spec("tap", {"target_kind": word})
        with pytest.raises(SpecValidationError):
            spec.validate()
        assert spec_subtype_violations(spec)

    def test_a_word_no_effect_class_reads_under_the_slot_is_refused(self) -> None:
        # Tamiyo, Upriser Crowned's "tap it" and Fractal Harness's "double the counters on it" were such claims
        for effect_type, word in (("tap", "previous_target"), ("double_counters_on_target", "attached_permanent")):
            spec = _spec(effect_type, {"target_kind": word})
            with pytest.raises(SpecValidationError):
                spec.validate()
            assert spec_subtype_violations(spec)

    @pytest.mark.parametrize("bad", [True, 3, ["creature"]])
    def test_anything_but_a_string_a_mapping_or_none_is_refused(self, bad) -> None:
        with pytest.raises(SpecValidationError):
            _spec("tap", {"target_kind": bad}).validate()

    def test_none_and_a_named_kind_and_a_frame_still_validate(self) -> None:
        _spec("tap", {"target_kind": None}).validate()
        _spec("tap", {"target_kind": "creature"}).validate()
        _spec("tap", {"target_kind": tf.frame_for("creature").to_dict()}).validate()

    def test_a_nested_body_is_judged_too(self) -> None:
        spec = _spec("for_each", {"over": {"batch_members": True}, "effects": [
            {"type": "tap", "params": {"target_kind": "previous_target"}}]})
        assert spec_subtype_violations(spec)


def _board():
    """A two-player engine with one creature on p1's battlefield."""
    from mtg_analyzer.game.game_engine import GameEngine
    from mtg_analyzer.models.cards.card import Card
    from mtg_analyzer.models.game.game_object import GameObject, Zone

    engine = GameEngine.new_game([("p1", "A", []), ("p2", "B", [])], starting_hand=0, starting_life=20)
    owner = engine.state.active_player

    def put(name: str, type_line: str) -> GameObject:
        creature = "Creature" in type_line
        obj = GameObject(Card(id=name, name=name, type_line=type_line, is_creature=creature,
                              power=1 if creature else None, toughness=1 if creature else None),
                         owner_id=owner.id, zone=Zone.BATTLEFIELD)
        obj.controller_id = owner.id
        engine.state.add_to_battlefield(obj)
        return obj

    return engine, put


def _authored(name: str) -> list[AbilitySpec]:
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.card_registry import core

    return core._REGISTRY[name.lower()]()


class TestTheTwoFalseClaimsAreFixed:
    def test_fractal_harness_doubles_the_counters_on_the_equipped_creature(self) -> None:
        spec = _authored("Fractal Harness")[1]
        assert not spec_subtype_violations(spec)
        engine, put = _board()
        host, equipment = put("Host", "Creature - Fractal"), put("Harness", "Artifact - Equipment")
        host.counters["+1/+1"] = 3
        equipment.attached_to = host.instance_id
        effect = EffectRegistry.create(spec.effects[0].type, spec.effects[0].params)
        effect.source = equipment
        effect.apply(engine.rules.context)
        assert host.counters["+1/+1"] == 6

    def test_tamiyo_names_no_referent_word_no_class_reads(self) -> None:
        # "tap it" inside the batch loop was `tap {target_kind: previous_target}`: no tap class reads that word (the loop
        # handed the member to the slot by accident of the unknown kind); a named creature requirement is the slot it
        # fills. The behaviour is pinned by test_multiverse_reforged_deck's Tamiyo tests.
        spec = _authored("Tamiyo, Upriser Crowned")[1]
        assert not spec_subtype_violations(spec)
        assert spec.effects[0].params["effects"][0]["params"]["target_kind"] == tf.frame_for("creature").to_dict() or \
            spec.effects[0].params["effects"][0]["params"]["target_kind"] == "creature"


# --- the placement frame -------------------------------------------------------------------------------------------------------

class TestThePlacementTable:
    def test_the_table_is_self_consistent(self) -> None:
        assert P.table_problems() == []

    def test_every_zone_is_in_the_zone_vocabulary(self) -> None:
        zones = {p.zone for p in P.PLACEMENTS.values() if p.zone}
        assert zones <= V.ZONES

    def test_every_word_decomposes_and_is_used_by_some_key(self) -> None:
        used = frozenset().union(*P.PLACEMENT_KEY_WORDS.values())
        assert used == set(P.PLACEMENTS)

    def test_every_word_is_a_literal_the_engine_reads(self) -> None:
        text = "\n".join(path.read_text() for path in GAME_DIR.rglob("*.py") if "card_catalogue" not in path.parts)
        missing = [word for word in P.PLACEMENTS if re.search(rf"[\"']{word}[\"']", text) is None]
        assert missing == []

    @pytest.mark.parametrize("word, zone, position, order, modifiers, verb", [
        ("battlefield_tapped", "battlefield", None, None, {"tapped"}, None),
        ("library_bottom_random", "library", "bottom", "random", set(), None),
        ("library_bottom_order", "library", "bottom", "chosen", set(), None),
        ("library_third", "library", "third_from_top", None, set(), None),
        ("library_shuffled", "library", None, "shuffled", set(), None),
        ("exile_face_down_standing_cast", "exile", None, None, {"face_down", "permission"}, None),
        ("graveyard_with_treasures", "graveyard", None, None, {"treasure_each"}, None),
        ("cast_free_window", None, None, None, {"free"}, "cast"),
        ("destroy", None, None, None, set(), "destroy"),
    ])
    def test_the_decomposition_of_a_word(self, word, zone, position, order, modifiers, verb) -> None:
        p = P.placement_of(word)
        assert (p.zone, p.position, p.order, set(p.modifiers), p.verb) == (zone, position, order, modifiers, verb)

    def test_a_word_outside_the_table_has_no_placement(self) -> None:
        assert P.placement_of("library_middle") is None


class TestThePlacementKeysFailClosed:
    def test_every_placement_key_is_registered(self) -> None:
        assert P.PLACEMENT_KEYS <= set(V.KEY_CHECKS)
        assert {key for key, entry in F.KEYS.items() if entry[2] == "placement"} == set(P.PLACEMENT_KEYS)

    def test_a_word_of_the_keys_own_set_validates(self) -> None:
        _spec("return_from_graveyard", {"destination": "library_top"}).validate()
        _spec("reveal_until", {"hit_destination": "battlefield", "rest_destination": "library_bottom_random"}).validate()
        _spec("separate_piles", {"chosen_fate": "destroy", "other_fate": "tap"}).validate()

    @pytest.mark.parametrize("effect_type, key, word", [
        ("return_from_graveyard", "destination", "moon"),
        ("return_from_graveyard", "destination", "library"),
        ("reveal_until", "rest_destination", "cast_free_window"),
        ("reveal_until", "hit_destination", "library_unchanged"),
        ("separate_piles", "chosen_fate", "library_top"),
        ("separate_piles", "other_fate", "play_free_window"),
    ])
    def test_a_word_outside_the_table_or_the_keys_set_is_refused(self, effect_type, key, word) -> None:
        spec = _spec(effect_type, {key: word})
        with pytest.raises(SpecValidationError):
            spec.validate()
        assert spec_subtype_violations(spec)

    def test_a_nested_destination_is_judged_too(self) -> None:
        spec = _spec("inspect_cards", {"steps": [{"op": "move", "pool": "rest", "destination": "nowhere"}]})
        assert spec_subtype_violations(spec)


# --- the full cache -------------------------------------------------------------------------------------------------------------

@pytest.mark.full_cache
def test_every_modeled_spec_uses_only_closed_slot_and_placement_values(full_cache_parse):
    from mtg_analyzer.parser.oracle.gate import parse_oracle

    offenders = {}
    for printed in full_cache_parse.cards:
        result = parse_oracle(printed)
        if not result.modeled:
            continue
        bad = [v for spec in result.specs for v in spec.vocabulary_violations()]
        if bad:
            offenders[printed.name] = bad[:3]
    assert not offenders, offenders


@pytest.mark.full_cache
def test_every_hand_authored_spec_uses_only_closed_slot_and_placement_values():
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.card_registry import core

    offenders = {}
    for name, factory in core._REGISTRY.items():
        bad = [v for spec in factory() for v in spec.vocabulary_violations()]
        if bad:
            offenders[name] = bad[:3]
    assert not offenders, offenders
