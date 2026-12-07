"""ENG-70 (§9 rule 3): categorical spec params resolve through closed vocabularies or fail closed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from mtg_analyzer.parser.oracle import vocabulary as vocab
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec, SpecValidationError

GAME_DIR = Path(vocab.__file__).resolve().parents[2] / "game"


def _spec(**params) -> AbilitySpec:
    return AbilitySpec("spell_effect", [EffectSpec("pump", params)])


@pytest.mark.parametrize("key,value", [
    ("card_type", "creature"), ("card_type", "Legendary"), ("card_type", "nonland_permanent"),
    ("card_type_any", ["instant", "sorcery"]), ("without_card_type", "noncreature"), ("add_types", "Artifact"),
    ("spell_type", "instant_or_sorcery"), ("types", "dragon"), ("keep_types", ["plains", "creature"]),
    ("colors", ["W", "any", "$chosen_color"]), ("color", "colorless"), ("spell_colors", ["B", "R"]),
    ("keywords", ["flying", "first_strike", "First Strike", "forestwalk", "cant_block", "protection from instants"]),
    ("keyword", "unlock"), ("add_keywords", "Crew 3"), ("removed_keywords", ["first_strike_or_swampwalk"]),
    ("zone", "graveyard"), ("from_zone", "battlefield"), ("zones", ["hand", "library"]),
    ("card_type", "$chosen_card_type"), ("card_type", "host"),
])
def test_vocabulary_values_pass(key, value):
    assert vocab.vocabulary_violations({key: value}) == []
    _spec(**{key: value}).validate()


@pytest.mark.parametrize("key,value", [
    ("card_type", "both"), ("card_type", "creatures"), ("card_type", "elf"), ("without_card_type", "nonwidget"),
    ("colors", ["purple"]), ("color", "$chosen_type"), ("color", "chosen_color"),
    ("keywords", ["first strike until end of turn"]), ("keyword", "frobnicate"), ("keywords", ["flyingg"]),
    ("zone", "graveyards"), ("zone", "battlefield_tapped"), ("from_zone", "you"),
    ("card_type", "$chosen_nonsense"), ("keywords", ["protection from dwarves and from nonsense"]),
])
def test_values_outside_the_vocabulary_are_violations_and_fail_validation(key, value):
    assert vocab.vocabulary_violations({key: value}), (key, value)
    with pytest.raises(SpecValidationError):
        _spec(**{key: value}).validate()


def test_unset_optional_params_are_not_values():
    assert vocab.vocabulary_violations({"keyword": None, "zone": [None]}) == []


def test_sentinels_are_legal_only_under_their_own_family():
    assert vocab.vocabulary_violations({"colors": ["$chosen_colors"]}) == []
    assert vocab.vocabulary_violations({"zone": "$chosen_color"})
    assert vocab.vocabulary_violations({"description": "$chosen_wat"}) == [("$chosen", "$chosen_wat")]


def test_a_card_type_phrase_resolves_every_part():
    assert vocab.type_phrase_ok("artifact_or_creature", vocab.CARD_TYPES)
    assert not vocab.type_phrase_ok("artifact_or_wizard", vocab.CARD_TYPES)
    assert vocab.type_phrase_ok("nonland_permanent", vocab.CARD_TYPES | vocab.TYPE_CLASS_WORDS)
    assert not vocab.type_phrase_ok("", vocab.CARD_TYPES)


def test_card_types_and_supertypes_match_the_comprehensive_rules():
    text = next((Path(__file__).resolve().parents[2] / "docs" / "Reference").glob("MagicCompRules*.txt")).read_text(
        encoding="utf-8", errors="replace")
    types_rule = re.search(r"^205\.2a .*$", text, re.M).group(0).lower()
    assert all(word in types_rule for word in ("artifact", "creature", "enchantment", "instant", "land", "planeswalker", "sorcery", "battle"))
    supertypes = re.search(r"^205\.4a .*$", text, re.M).group(0).lower()
    assert all(word in supertypes for word in vocab.CR_SUPERTYPES)
    assert not vocab.UNSET_SUPERTYPES & vocab.CR_SUPERTYPES


def test_every_engine_flag_slug_is_a_literal_the_engine_reads():
    sources = "\n".join(path.read_text(encoding="utf-8") for path in GAME_DIR.rglob("*.py") if "card_catalogue" not in path.parts)
    missing = [flag for flag in sorted(vocab.ENGINE_FLAG_SLUGS) if f'"{flag}"' not in sources and flag.upper() not in sources]
    assert not missing, missing


def test_keyword_catalogue_slugs_and_aliases_are_keyword_names():
    from mtg_analyzer.parser.oracle.catalogue.keywords import KEYWORDS

    assert all(vocab.keyword_slug_ok(slug) for slug in KEYWORDS)
    assert vocab.keyword_slug_ok("Multikicker") and vocab.keyword_slug_ok("Plainswalk")


@pytest.mark.full_cache
def test_four_mimics_with_a_duration_glued_to_the_keyword_are_withdrawn(full_cache_parse):
    by_name = {card.name: card for card in full_cache_parse.cards}
    for name in ("Battlegate Mimic", "Nightsky Mimic", "Shorecrasher Mimic", "Woodlurker Mimic"):
        assert not parse_oracle(by_name[name]).modeled, name


def test_hand_authored_catalogue_specs_use_vocabulary_values():
    import mtg_analyzer.game.card_catalogue  # noqa: F401  registers every authored card
    from mtg_analyzer.game.card_registry import core

    offenders = {}
    for name, factory in core._REGISTRY.items():
        for spec in factory():
            nodes = [spec.effects, spec.modes, spec.trigger, spec.cost, spec.target, spec.additional_cost, spec.keyword]
            bad = vocab.vocabulary_violations(nodes)
            if bad:
                offenders[name] = bad[:3]
    assert not offenders, offenders


@pytest.mark.full_cache
def test_every_modeled_spec_uses_vocabulary_values(full_cache_parse):
    offenders = {}
    for printed in full_cache_parse.cards:
        result = parse_oracle(printed)
        if not result.modeled:
            continue
        nodes_bad = [violation for spec in result.specs for violation in spec.vocabulary_violations()]
        if nodes_bad:
            offenders[printed.name] = nodes_bad[:3]
    assert not offenders, offenders
