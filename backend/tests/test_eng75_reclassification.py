"""ENG-75: the effect types ENG-73 left pinned under `game/effects/`, and the `exclude_self` word inside filter dicts.

* M1: eleven of the twelve pinned types are an alias of a named instruction, live behind the catalogue, or are retired;
  the one that stays is engine bookkeeping with a recorded reason.
* M2: a recipient filter spells "another" with the same `excludes_source` word every effect node uses (RULE 109.5);
  the retired `exclude_self` spelling matches nothing instead of a wider group.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game import isa
from mtg_analyzer.game.card_registry import specs_for
from mtg_analyzer.game.effects import EffectRegistry
from mtg_analyzer.game.effects.replacements import _resolve_source_exclusion
from mtg_analyzer.parser.oracle import frames
from mtg_analyzer.parser.oracle.catalogue.clause_primitives import EXCLUDES_SOURCE_PARAM
from mtg_analyzer.parser.oracle.catalogue.prevention_statics import _object_filter_entry

ALIASES = {
    "connived_event": "connive",
    "become_aura": "create_continuous_effect",
    "dies_return_as_enchantment": "move_object",
    "time_counters": "put_counter",
    "expropriate_gain_control": "gain_control",
    "draw_lose_life_counter_removed_delta": "draw",
    "draw_mill_if_discarded": "draw",
}
CATALOGUE_OWNED = ("crewed_event", "random_graveyard_exile_copy_loop", "exile_self_collect_evidence_return")


@pytest.mark.parametrize("name, instruction", sorted(ALIASES.items()))
def test_a_reclassified_type_is_an_alias_with_a_frame(name, instruction):
    entry = isa.EFFECT_TYPES[name]
    assert entry.classification is isa.Classification.ALIAS and entry.instruction == instruction
    assert name in frames.FRAMES


@pytest.mark.parametrize("name", CATALOGUE_OWNED)
def test_a_one_card_special_registers_from_the_catalogue(name):
    assert isa.EFFECT_TYPES[name].classification is isa.Classification.SPECIAL
    assert EffectRegistry._factories[name].__module__.startswith("mtg_analyzer.game.card_catalogue.")


def test_trained_event_is_retired():
    assert "trained_event" not in isa.EFFECT_TYPES and not EffectRegistry.is_registered("trained_event")


@pytest.mark.parametrize("name", ("Sin, Spira's Punishment", "Lamplight Phoenix"))
def test_the_two_parser_phrases_are_authored_cards(name):
    from mtg_analyzer.game.card_registry import is_registered

    assert is_registered(name) and specs_for(type("C", (), {"name": name, "oracle_text": ""})())


# --- M2 ----------------------------------------------------------------------------------------------------


class _Source:
    instance_id = "src-1"


def test_a_prevention_phrase_emits_excludes_source():
    entry = _object_filter_entry("other attacking soldiers you control")
    assert entry[EXCLUDES_SOURCE_PARAM] is True and "exclude_self" not in entry


def test_excludes_source_resolves_against_the_shield_source():
    resolved = _resolve_source_exclusion({"subtype": "dinosaur", EXCLUDES_SOURCE_PARAM: True}, _Source())
    assert resolved == {"subtype": "dinosaur", "without_instance_id": "src-1"}


def test_the_retired_spelling_matches_nothing():
    assert _resolve_source_exclusion({"subtype": "dinosaur", "exclude_self": True}, _Source()) is None
