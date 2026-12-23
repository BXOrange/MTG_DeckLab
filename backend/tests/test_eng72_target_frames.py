"""ENG-72 (S0b part 3): a target requirement is a structured frame, and `legal_targets` decides from the frame alone.

The kind strings of `TargetSpec.kind` stay readable through the compatibility map `target_frames.KIND_FRAMES` (plus the
generated graveyard family) until no spec emits one.  What these tests pin:

* the frame data is closed and fails closed (unknown fields, values outside the CR vocabularies);
* every kind string has a frame, and the engine's dispatch names no kind;
* **equality**: for every kind (1,574, the whole graveyard family included) the offered targets are unchanged from the
  commit before the dispatch moved to structure, on a board with every object class on both sides, graveyards, exile,
  a suspended card, spells and abilities on the stack and four seats (one eliminated), across the qualifier variants and
  the source / trigger-event contexts of `tests/support/target_boards.py`.  The golden is
  ``tests/data/eng72_target_golden.json.gz``, recorded by ``scripts/record_target_golden.py`` at that commit.
"""

from __future__ import annotations

import ast
import dataclasses
import gzip
import inspect
import json
from pathlib import Path

import pytest

from mtg_analyzer.game import targeting
from mtg_analyzer.parser.oracle import target_frames as tf
from tests.support import target_boards

GOLDEN = Path(__file__).parent / "data" / "eng72_target_golden.json.gz"
#: How many differing scenarios a failure message lists before it stops.
REPORT_LIMIT = 12
#: Replaying the 58,000 scenarios takes about ten seconds; the suite's 20s default would be cut close on a slow host.
SNAPSHOT_TIMEOUT_SECONDS = 300


@pytest.fixture(scope="module")
def golden() -> dict:
    with gzip.open(GOLDEN, "rt", encoding="utf-8") as handle:
        return json.load(handle)


class TestFramesAreClosedData:
    def test_every_kind_has_a_valid_frame(self) -> None:
        problems = {kind: tf.frame_problems(tf.frame_for(kind)) for kind in tf.every_kind()}
        assert {k: v for k, v in problems.items() if v} == {}

    def test_the_allowed_kinds_are_exactly_the_kinds_with_a_frame(self) -> None:
        assert targeting.ALLOWED_TARGET_KINDS == tf.every_kind()

    def test_an_unknown_kind_has_no_frame_and_offers_nothing(self) -> None:
        assert tf.frame_for("no_such_kind") is None
        board = target_boards.Board()
        spec = targeting.TargetSpec(kind="no_such_kind")
        assert targeting.legal_targets(board.state, target_boards.CONTROLLER, spec) == []

    def test_a_frame_survives_its_json_form(self) -> None:
        for kind in tf.every_kind():
            frame = tf.frame_for(kind)
            assert tf.Frame.from_dict(json.loads(json.dumps(frame.to_dict()))) == frame, kind

    @pytest.mark.parametrize("data", [
        {"pools": [{"object": "permanent", "zone": "battlefield", "colour": "red"}]},  # unknown pool field
        {"pools": [{"object": "permanent", "zone": "battlefield", "terms": [{"suptypes": ["basic"]}]}]},  # unknown term field
        {"pools": [{"object": "permanent", "zone": "battlefield", "terms": [{"types": ["creatur"]}]}]},  # not a card type
        {"pools": [{"object": "permanent", "zone": "battlefield", "terms": [{"subtypes": ["Elf"]}]}]},  # not a vocabulary form
        {"pools": [{"object": "permanent", "zone": "graveyard"}]},  # a permanent is not in a graveyard
        {"pools": [{"object": "permanent", "zone": "battlefield", "scope": "somebody"}]},
        {"pools": [{"object": "permanent", "zone": "battlefield", "honours": ["luck"]}]},
        {"pools": [{"object": "permanent", "zone": "battlefield", "honours": ["creature_filter_creatures_only"]}]},
        {"pools": [{"object": "ghost", "zone": "battlefield"}]},
        {"pools": [{"object": "card", "zone": "attic"}]},
        {"pools": []},
        {"pool": []},
    ])
    def test_a_frame_outside_the_closed_vocabularies_is_rejected(self, data) -> None:
        with pytest.raises(ValueError):
            tf.Frame.from_dict(data)

    def test_every_vocabulary_a_frame_may_name_has_an_engine_reader(self) -> None:
        # The module-level asserts in `targeting` tie these together; this keeps them from being deleted quietly.
        assert set(targeting._TERM_STATES) == tf.TERM_STATES
        assert set(targeting.QUALIFIER_FIELDS) == tf.QUALIFIERS
        assert {word for term in _all_terms() for word in term.counters} <= tf.TERM_COUNTERS

    def test_the_named_object_classes_are_the_v1164_kinds_decomposed(self) -> None:
        # Spot checks of the decomposition: a union is a disjunction of terms, not a new word.
        [pool] = tf.KIND_FRAMES["artifact_creature_or_enchantment_you_dont_control"].pools
        assert pool.scope == tf.SCOPE_NOT_YOU and pool.terms == (tf.Term(types=("artifact", "creature", "enchantment")),)
        [pool] = tf.frame_for("opponent_graveyard_types_creature_enchantment").pools
        assert (pool.object, pool.zone, pool.scope) == ("card", "graveyard", tf.SCOPE_NOT_YOU)
        assert pool.terms == (tf.Term(types=("creature", "enchantment")),)
        players, planeswalkers = tf.KIND_FRAMES["opponent_or_planeswalker"].pools
        assert (players.object, players.scope) == ("player", tf.SCOPE_NOT_YOU)
        assert planeswalkers.terms == (tf.Term(types=("planeswalker",)),)
        spells, ability = tf.KIND_FRAMES["spell_or_ability"].pools
        assert (spells.object, spells.zone, ability.object, ability.zone) == ("spell", "stack", "ability", "stack")


def _all_terms():
    for kind in tf.every_kind():
        for pool in tf.frame_for(kind).pools:
            yield from pool.terms


class TestDispatchIsStructural:
    def test_no_function_of_the_module_branches_on_a_kind_string(self) -> None:
        source = inspect.getsource(targeting)
        offenders = []
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Compare):
                continue
            left = node.left
            names_kind = (isinstance(left, ast.Name) and left.id == "kind") or (
                isinstance(left, ast.Attribute) and left.attr == "kind" and isinstance(left.value, ast.Name)
                and left.value.id in {"spec", "target_spec"})
            constants = [c for c in node.comparators if isinstance(c, (ast.Constant, ast.Tuple, ast.Set, ast.List))]
            if names_kind and constants:
                offenders.append(node.lineno)
        assert offenders == [], f"kind-string branches at lines {offenders}"

    def test_the_module_defines_no_kind_name_tables(self) -> None:
        for gone in ("TARGET_FRAMES", "TargetFrame", "_FRAME_TYPE_PREDICATES", "_GRAVEYARD_TYPE_FILTERS", "_GRAVEYARD_TARGET_KINDS"):
            assert not hasattr(targeting, gone), gone

    def test_legal_targets_reads_the_frame_not_the_kind(self) -> None:
        """Swap a kind's frame for another kind's and the offered targets follow the frame, not the name."""
        board = target_boards.Board()
        spec = targeting.TargetSpec(kind="land_you_control")
        before = {o["name"] for o in targeting.legal_targets(board.state, target_boards.CONTROLLER, spec)}
        assert before == {"Mine Plains", "Mine Forest", "Mine Mountain", "Mine Cavern"}
        original = tf.KIND_FRAMES["land_you_control"]
        try:
            tf.KIND_FRAMES["land_you_control"] = tf.KIND_FRAMES["planeswalker_you_dont_control"]
            tf.frame_for.cache_clear()  # `frame_for` is memoised
            after = {o["name"] for o in targeting.legal_targets(board.state, target_boards.CONTROLLER, spec)}
        finally:
            tf.KIND_FRAMES["land_you_control"] = original
            tf.frame_for.cache_clear()
        assert after == {"Opp Walker", "Third Walker"}


class TestQualifierBounds:
    def test_a_frame_that_ignores_a_set_bound_is_named(self) -> None:
        spec = targeting.TargetSpec(kind="artifact_enchantment_or_tapped_creature_you_dont_control", max_mana_value=3)
        assert targeting.unhonoured_qualifiers(spec) == ("max_mana_value",)

    def test_a_frame_that_reads_the_bound_is_not(self) -> None:
        assert targeting.unhonoured_qualifiers(targeting.TargetSpec(kind="graveyard_creature", max_mana_value=3)) == ()
        assert targeting.unhonoured_qualifiers(targeting.TargetSpec(kind="creature", color="R")) == ()


def _current_kind(recorded: str) -> str:
    """The kind that names a recorded kind's frame today: ENG-72 M4 merged the 31 second spellings the golden was recorded
    with (``creature_including_self`` and the generated graveyard unions a named class also spells)."""
    if recorded == "creature_including_self":
        return "creature"
    for prefix in tf.GRAVEYARD_SCOPE_PREFIXES:
        stem = prefix + "_" + tf.UNION_KIND_PREFIX
        if recorded.startswith(stem):
            return f"{prefix}_{tf.union_class_key(recorded[len(stem):].split('_'))}"
    return recorded


@pytest.fixture(scope="module")
def recorded_results(golden) -> dict:
    """``{(current kind, variant, context, attach): offered list}``; a merged spelling must have recorded what its
    surviving spelling did."""
    out: dict = {}
    for (kind, variant, context, attach), list_id in zip(target_boards.scenarios(golden["kinds"]), golden["matrix"]):
        key = (_current_kind(kind), variant, context, attach)
        assert out.setdefault(key, golden["lists"][list_id]) == golden["lists"][list_id], key
    return out


@pytest.mark.timeout(SNAPSHOT_TIMEOUT_SECONDS)
class TestLegalTargetsAreUnchanged:
    """The equality test: every kind, on the sample board, against the pre-ENG-72 results."""

    def test_the_golden_covers_exactly_the_kinds_the_golden_was_recorded_for(self, golden) -> None:
        # Two kinds were reachable before but missing from the old `ALLOWED_TARGET_KINDS`; they are decided by frames now.
        # `triggered_ability_you_control` (PAR-336, Strionic Resonator) was added after the golden was recorded; its
        # offers are checked in `test_par336_stack_copy_counter_grants.py`. `nontoken_creature_you_own` (PAR-330, Become
        # Anonymous) likewise: its offers are checked in `test_par330_block_piles.py`. `other_creature_you_own` and
        # `aura_or_equipment_you_control` (PAR-336 M7) likewise; the kinds are exercised by the Arwen, Phyrexian Obliterator-era cards' bindings in `test_par336_m7.py`.
        # `creature_card_exiled_with_source` (PAR-353, The Darkness Crystal): its offers are checked in `test_par353_batch_4.py`.
        # The four snow/basic kinds (MEC-195: Thermal Flux, Arcum's Weathervane) are checked in
        # `test_mec195_supertype_changes.py`.
        assert {_current_kind(kind) for kind in golden["kinds"]} | {
            "equipment_attached_to_source", "player_or_planeswalker_or_creature_subtype",
            "triggered_ability_you_control", "other_creature_you_own", "aura_or_equipment_you_control",
            "nontoken_creature_you_own", "creature_card_exiled_with_source",
            "snow_permanent", "nonsnow_permanent", "snow_land", "nonsnow_basic_land",
            # PAR-353 batch 16 (Bronzebeak Foragers): any card linked to the source, RULE 607.2a.
            "card_exiled_with_source",
            # PAR-353 batch 17 (Zur, Eternal Schemer): offers checked in `test_par353_batch_17.py`.
            "non_aura_enchantment_you_control",
            # PAR-353 batch 24 (Territory Forge): "target artifact or land", offers checked in `test_par353_batch_24.py`.
            "artifact_or_land"} == set(tf.every_kind())

    def test_every_kind_offers_something_somewhere_on_the_board(self, recorded_results) -> None:
        """Guards the board against going vacuous: a kind that never offers anything proves nothing."""
        offers: dict[str, bool] = {}
        for (kind, *_), offered in recorded_results.items():
            offers[kind] = offers.get(kind, False) or bool(offered)
        assert [kind for kind, offered in offers.items() if not offered] == []

    def test_offered_targets_are_unchanged_for_every_kind(self, golden, recorded_results) -> None:
        kinds = {_current_kind(kind) for kind in golden["kinds"]}
        now = target_boards.snapshot(kinds)
        assert len(now["matrix"]) == len(recorded_results)
        differing = []
        for scenario, new_id in zip(target_boards.scenarios(kinds), now["matrix"]):
            old, new = recorded_results[scenario], now["lists"][new_id]
            if old != new:
                differing.append((scenario, old, new))
        assert not differing, f"{len(differing)} scenario(s) changed; first: " + "; ".join(
            f"{scenario}: old={old[:6]} new={new[:6]}" for scenario, old, new in differing[:REPORT_LIMIT])

    def test_graveyard_card_matches_reads_the_graveyard_frame(self) -> None:
        board = target_boards.Board()
        card = board.by_name["GY1 Zombie"]
        assert targeting.graveyard_card_matches("graveyard_creature", card)
        assert targeting.graveyard_card_matches("any_graveyard_zombie_card", card)
        assert not targeting.graveyard_card_matches("graveyard_land", card)
        assert not targeting.graveyard_card_matches("creature", card)  # not a graveyard-family kind


def test_target_frame_dataclasses_are_frozen() -> None:
    term = tf.Term(types=("creature",))
    with pytest.raises(dataclasses.FrozenInstanceError):
        term.types = ("land",)  # type: ignore[misc]
