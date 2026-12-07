"""ENG-72 M3: a spec states a target requirement as a frame, and the binder reads it.

A kind slot (``target_kind`` and the per-slot patient keys, `target_frames.KIND_SLOT_KEYS`) holds either a kind string
(the compatibility spelling, and the referent words) or a `Frame.to_dict()` mapping.  A mapping is validated closed and
named (`frame_check`), and the registry lowers it to the canonical kind of the same frame before the effect class sees
it, so the requirement it builds offers exactly the targets the kind string does.
"""

from __future__ import annotations

import json

import pytest

from mtg_analyzer.game import targeting
from mtg_analyzer.game.effects.core import EffectRegistry
from mtg_analyzer.parser.oracle import frames as F
from mtg_analyzer.parser.oracle import target_frames as tf
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec, SpecValidationError
from tests.support import target_boards

#: The two ``*_kind`` patient keys that look like slots but are not target requirements (an equip-cost kind and an attack
#: defender's kind).
NOT_REQUIREMENTS = {"attach_kind", "defender_kind"}
#: ENG-72 M4 merged the 31 second spellings the v1175 audit found (`creature_including_self`, the graveyard unions that a
#: named class also spells); no frame has two kind names any more.
SYNONYM_COUNT = 0
#: An effect type whose only requirement is its ``target_kind``.
SLOT_EFFECT = "destroy"


def _spec(params: dict) -> AbilitySpec:
    return AbilitySpec("spell_effect", [EffectSpec(SLOT_EFFECT, params)])


class TestTheSlotVocabulary:
    def test_the_slots_are_the_frame_keys_that_look_like_slots_less_the_two_that_are_not(self) -> None:
        candidates = {"target_kind"} | {
            key for key, (role, domain, _family) in F.KEYS.items()
            if key.endswith("_kind") and role == "patient" and "str" in domain}
        assert tf.KIND_SLOT_KEYS == candidates - NOT_REQUIREMENTS

    def test_every_slot_key_takes_a_mapping_as_well_as_a_string(self) -> None:
        assert {key for key in tf.KIND_SLOT_KEYS if "dict" not in F.KEYS[key][1] or "str" not in F.KEYS[key][1]} == set()


class TestEveryKindRoundTripsThroughItsFrame:
    def test_a_frame_maps_back_to_a_kind_with_the_same_frame(self) -> None:
        for kind in sorted(tf.every_kind()):
            frame = tf.frame_for(kind)
            back = tf.canonical_kind(tf.Frame.from_dict(json.loads(json.dumps(frame.to_dict()))))
            assert back is not None and tf.frame_for(back) == frame, kind

    def test_no_frame_has_a_second_kind_name(self) -> None:
        assert len(tf.kind_synonyms()) == SYNONYM_COUNT
        assert len({tf.frame_for(kind).to_dict().__repr__() for kind in tf.every_kind()}) == len(tf.every_kind())

    def test_a_union_of_types_a_named_class_spells_is_spelt_by_the_name(self) -> None:
        assert tf.union_class_key(["land", "creature"]) == "creature_or_land"
        assert tf.union_class_key(["creature", "enchantment"]) == "types_creature_enchantment"
        assert "graveyard_types_creature_land" not in tf.every_kind() and "creature_including_self" not in tf.every_kind()

    def test_a_kind_that_is_not_a_synonym_is_its_own_canonical_spelling(self) -> None:
        for kind in tf.every_kind() - set(tf.kind_synonyms()):
            assert tf.canonical_kind(tf.frame_for(kind)) == kind


class TestTheSpecAcceptsAFrameOnlyIfItIsClosedAndNamed:
    def test_a_named_frame_validates(self) -> None:
        _spec({"target_kind": tf.frame_for("creature_you_control").to_dict()}).validate()

    def test_a_kind_string_and_a_referent_word_still_validate(self) -> None:
        _spec({"target_kind": "creature_you_control"}).validate()
        _spec({"target_kind": "attached_permanent"}).validate()  # a referent word `destroy` reads (ENG-72 M3c)

    @pytest.mark.parametrize("bad", [
        {"pools": [{"object": "dragon", "zone": "battlefield"}]},
        {"pools": [{"object": "permanent", "zone": "battlefield", "terms": [{"types": ["not_a_type"]}]}]},
        {"pools": [{"object": "permanent", "zone": "battlefield", "unknown_field": 1}]},
        {"pools": "creature"},
        {"kind": "creature"},
        # closed and valid, but no named requirement: until M4 a requirement is one of the named frames.
        {"pools": [{"object": "permanent", "zone": "battlefield", "scope": "defending", "terms": [{"types": ["land", "creature"]}]}]},
    ])
    def test_anything_else_is_refused(self, bad) -> None:
        with pytest.raises(SpecValidationError):
            _spec({"target_kind": bad}).validate()


class TestTheBinderReadsTheFrame:
    def test_the_built_requirement_names_the_frames_kind(self) -> None:
        for kind in ("creature", "artifact_or_enchantment_you_dont_control", "graveyard_creature", "player", "any", "spell"):
            built = EffectRegistry.create(SLOT_EFFECT, {"target_kind": tf.frame_for(kind).to_dict()})
            assert tf.frame_for(built.target_spec.kind) == tf.frame_for(kind), kind

    def test_a_malformed_frame_does_not_build(self) -> None:
        with pytest.raises(ValueError):
            EffectRegistry.create(SLOT_EFFECT, {"target_kind": {"pools": [{"object": "x", "zone": None}]}})

    def test_a_requirement_built_from_a_frame_offers_the_targets_of_the_kind_string(self) -> None:
        board = target_boards.Board()
        for kind in sorted(tf.KIND_FRAMES):
            if kind in target_boards.NEEDS_SOURCE:
                continue  # a relation to the source needs a source: the golden test covers those
            from_string = EffectRegistry.create(SLOT_EFFECT, {"target_kind": kind}).target_spec
            from_frame = EffectRegistry.create(SLOT_EFFECT, {"target_kind": tf.frame_for(kind).to_dict()}).target_spec
            assert (targeting.legal_targets(board.state, target_boards.CONTROLLER, from_frame)
                    == targeting.legal_targets(board.state, target_boards.CONTROLLER, from_string)), kind


# --- M3b: the finished spec carries frames ---------------------------------------------------------------------------------


def _murder():
    from mtg_analyzer.models.cards.card import Card

    return Card(id="m3b", name="Doom Blade Test", type_line="Instant", is_instant=True,
                oracle_text="Destroy target nonblack creature.")


class TestTheSpecBoundaryCarriesFrames:
    def test_a_parsed_spell_carries_its_target_as_a_frame(self) -> None:
        from mtg_analyzer.parser.oracle.gate import MODELED, parse_oracle

        result = parse_oracle(_murder())
        assert result.coverage == MODELED
        slot = result.specs[0].effects[0].params["target_kind"]
        assert isinstance(slot, dict) and tf.Frame.from_dict(slot) == tf.frame_for(tf.slot_kind(slot))

    def test_a_referent_word_and_none_stay_as_written(self) -> None:
        params = {"target_kind": "trigger_subject", "what_kind": None, "to_kind": "creature"}
        tf.frame_slots(params)
        assert params["target_kind"] == "trigger_subject" and params["what_kind"] is None
        assert isinstance(params["to_kind"], dict)

    def test_the_rewrite_is_idempotent_and_never_shares_a_mapping(self) -> None:
        first = {"target_kind": "creature"}
        second = {"target_kind": "creature"}
        tf.frame_slots(first)
        tf.frame_slots(second)
        before = json.dumps(first)
        tf.frame_slots(first)
        assert json.dumps(first) == before and first["target_kind"] is not second["target_kind"]
        first["target_kind"]["pools"][0]["scope"] = "you"
        assert second["target_kind"] != first["target_kind"]

    def test_validation_rewrites_a_hand_written_kind_name_in_place(self) -> None:
        spec = _spec({"target_kind": "creature_you_control"}).validate()
        assert spec.effects[0].params["target_kind"] == tf.frame_for("creature_you_control").to_dict()

    def test_a_nested_body_is_reached(self) -> None:
        node = [{"type": SLOT_EFFECT, "params": {"then_specs": [{"type": SLOT_EFFECT, "params": {"target_kind": "creature"}}]}}]
        tf.frame_node(node)
        assert isinstance(node[0]["params"]["then_specs"][0]["params"]["target_kind"], dict)

    def test_a_validated_spec_with_a_frame_still_binds_to_the_same_requirement(self) -> None:
        spec = _spec({"target_kind": "graveyard_creature"}).validate()
        built = EffectRegistry.create(SLOT_EFFECT, spec.effects[0].params)
        assert built.target_spec.kind == "graveyard_creature"


class TestStructurePredicatesReplaceKindNameChecks:
    """ENG-72 M4: readers ask the frame, never the kind name."""

    def test_the_zones_of_a_requirement(self) -> None:
        assert tf.frame_for("graveyard_creature").zones == {"graveyard"}
        assert tf.frame_for("creature_or_any_graveyard_creature").zones == {"battlefield", "graveyard"}
        assert tf.frame_for("player").zones == {None}

    def test_stack_object_predicates(self) -> None:
        assert tf.frame_for("spell_you_control").only_scoped("spell", "you")
        assert not tf.frame_for("spell_you_dont_control").only_scoped("spell", "you")
        assert {"spell", "ability"} <= tf.frame_for("spell_or_ability").objects
        assert tf.frame_for("activated_ability").names_activated_abilities()
        assert not tf.frame_for("ability_you_control").names_activated_abilities()

    def test_names_creatures_is_structural_not_a_substring(self) -> None:
        assert tf.frame_for("creature_you_control").names_creatures("you")
        assert tf.frame_for("creature_or_vehicle_you_control").names_creatures("you")
        assert not tf.frame_for("noncreature_artifact_you_control").names_creatures("you")  # the name contains "creature"
        assert not tf.frame_for("creature").names_creatures("you")

    def test_a_spec_hands_out_its_frame(self) -> None:
        from mtg_analyzer.game.targeting import TargetSpec

        assert TargetSpec(kind="land").frame == tf.frame_for("land")
        assert TargetSpec(kind=tf.frame_for("land").to_dict()).frame == tf.frame_for("land")
