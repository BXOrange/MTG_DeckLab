"""ENG-70 (§9 rule 3): categorical spec params resolve through closed vocabularies or fail closed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from mtg_analyzer.parser.oracle import vocabulary as vocab
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec, SpecValidationError

GAME_DIR = Path(vocab.__file__).resolve().parents[2] / "game"


@pytest.fixture(autouse=True)
def _vocabulary_values_only(monkeypatch):
    """These tests probe one categorical key at a time under a stand-in type; the per-type frame check (ENG-71,
    `tests/test_eng71_frames.py`) is a separate axis, so it is off here."""
    from mtg_analyzer.parser.oracle import frame_check

    monkeypatch.setattr(frame_check, "ENFORCE", False)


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


# --- milestone 3b: counter kinds and player scopes -----------------------------------------------------------------------

@pytest.mark.parametrize("key,value", [
    ("counter", "charge"), ("counter", "+1/+1"), ("counter", "*"), ("counter_kind", "all"), ("counter_kind", "loyalty"),
    ("counter", "first strike"), ("counter", "-2/-1"), ("has_counter_kind", "lore"), ("level_counter", "class_level"),
    ("without_counter_kind", "stun"), ("counter", "Flying"),
])
def test_counter_kind_values_pass(key, value):
    assert vocab.vocabulary_violations({key: value}) == []


@pytest.mark.parametrize("key,value", [
    ("counter", "that"), ("counter", "each"), ("counter_kind", "target"), ("counter", "+1/+1s"), ("counter", "chargee"),
    ("has_counter_kind", "counters"),
])
def test_counter_kind_values_outside_the_vocabulary_are_violations(key, value):
    assert vocab.vocabulary_violations({key: value}) == [(key, value)]


def test_kind_is_a_counter_kind_only_under_a_counter_parent():
    from mtg_analyzer.parser.oracle.spec import EffectSpec

    assert vocab.vocabulary_violations(EffectSpec("add_counters", {"kind": "charge", "amount": 1})) == []
    assert vocab.vocabulary_violations(EffectSpec("add_counters", {"kind": "that"})) == [("kind", "that")]
    assert vocab.vocabulary_violations({"type": "remove_counters", "params": {"kind": "each"}}) == [("kind", "each")]
    # A condition or amount `kind` is not a counter and is not judged here.
    assert vocab.vocabulary_violations({"kind": "control_count"}) == []
    assert vocab.vocabulary_violations(EffectSpec("pump", {"kind": "control_count"})) == []
    assert vocab.vocabulary_violations({"extra_counters": [{"kind": "finality"}, {"kind": "zzz"}]}) == [("kind", "zzz")]
    assert vocab.vocabulary_violations({"kind_options": [{"kind": "trample"}]}) == []


def test_counter_vocabulary_is_regenerated_from_the_pool():
    from mtg_analyzer.parser.oracle.catalogue.counter_vocabulary import COUNTER_KINDS

    assert {"+1/+1", "-1/-1", "loyalty", "lore", "charge", "stun", "shield", "finality", "poison"} <= COUNTER_KINDS
    assert not COUNTER_KINDS & {"that", "each", "target", "a", "as", "get", "control"}
    assert all(kind == kind.lower() for kind in COUNTER_KINDS)


def test_counter_kind_special_values_are_literals_the_engine_reads():
    sources = "\n".join(path.read_text(encoding="utf-8") for path in GAME_DIR.rglob("*.py") if "card_catalogue" not in path.parts)
    models = "\n".join(path.read_text(encoding="utf-8") for path in (GAME_DIR.parent / "models").rglob("*.py"))
    assert 'ANY_COUNTER_KIND = "*"' in sources and 'REMOVE_COUNTERS_ANY_KIND = "*"' in sources
    assert '(kind, "all")' in sources  # continuous.py: the counter-replacement scan
    assert "COUNTER_DESIGNATIONS = frozenset({'class_level'})" in sources
    assert "class_level" in models


def test_every_player_scope_word_is_a_literal_the_engine_resolvers_read():
    sources = [path.read_text(encoding="utf-8") for path in GAME_DIR.rglob("*.py") if "card_catalogue" not in path.parts]
    dead = [
        word for word in sorted(vocab.PLAYER_SCOPES)
        if not any(f'"{word}"' in text or f"'{word}'" in text for text in sources)
    ]
    assert not dead, dead


def test_player_scope_values_outside_the_union_are_violations():
    assert vocab.vocabulary_violations({"scope": "each_opponent", "controller": "you", "players": ["opponents"]}) == []
    assert vocab.vocabulary_violations({"controller": "they"}) == [("controller", "they")]
    assert vocab.vocabulary_violations({"scope": "that player"})


def test_every_player_scope_key_declares_a_subset_of_the_union_and_every_word_belongs_to_a_key():
    """ENG-71 M4: each key accepts only the words its consumers handle; no word of the union is orphaned."""
    assert set(vocab.PLAYER_SCOPE_KEYS) == set(vocab.PLAYER_SCOPE_SUBSETS)
    assert all(words and words <= vocab.PLAYER_SCOPES for words in vocab.PLAYER_SCOPE_SUBSETS.values())
    assert frozenset().union(*vocab.PLAYER_SCOPE_SUBSETS.values()) == vocab.PLAYER_SCOPES


def test_a_scope_word_outside_the_keys_own_subset_is_a_violation():
    # `each_player` is a valid scope word, but no consumer of `acting` / `digger` / `divider` reads it.
    assert vocab.vocabulary_violations({"acting": "each_player"}) == [("acting", "each_player")]
    assert vocab.vocabulary_violations({"divider": "each_opponent"}) == [("divider", "each_opponent")]
    assert vocab.vocabulary_violations({"acting": "chooser", "digger": "each_opponent", "divider": "you"}) == []


def test_counter_kind_is_checked_under_the_ambiguous_parents_where_the_context_names_a_counter():
    """ENG-71 M4: ``kind`` under selector / power_count / toughness_count / terms / amount_from_count_selector is a
    counter kind when the node says ``counters_on``; a trigger filter's when the event is a counter event; a
    ``choose_enter_counter`` option's always."""
    bad = "not_a_counter_word"
    for parent in ("selector", "power_count", "toughness_count", "terms", "amount_from_count_selector"):
        assert vocab.vocabulary_violations({parent: {"counters_on": "source", "kind": "charge"}}) == []
        assert vocab.vocabulary_violations({parent: {"counters_on": "source", "kind": bad}}) == [("kind", bad)]
    # without ``counters_on`` the same key is not a counter amount (a condition / amount kind), so it is left alone
    assert vocab.vocabulary_violations({"selector": {"kind": bad}}) == []
    assert vocab.vocabulary_violations({"event": "COUNTER", "filter": {"kind": bad}}) == [("kind", bad)]
    assert vocab.vocabulary_violations({"event": "COUNTER", "filter": {"kind": "+1/+1", "by_you": True}}) == []
    assert vocab.vocabulary_violations({"event": "STEP_BEGIN", "filter": {"kind": bad}}) == []
    node = {"type": "choose_enter_counter", "params": {"options": [{"kind": "flying", "count": 1}, {"kind": bad, "count": 1}]}}
    assert vocab.vocabulary_violations(node) == [("kind", bad)]


def test_a_flag_or_count_riding_a_scope_or_counter_key_is_not_a_value():
    assert vocab.vocabulary_violations({"players": True, "owners": False, "mana_per_source_counter": 1}) == []


@pytest.mark.full_cache
def test_counter_vocabulary_module_is_in_sync_with_its_generator(full_cache_parse):
    import importlib.util

    script = Path(__file__).resolve().parents[1] / "scripts" / "build_counter_vocabulary.py"
    spec = importlib.util.spec_from_file_location("build_counter_vocabulary", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from mtg_analyzer.parser.oracle.catalogue.counter_vocabulary import COUNTER_KINDS

    kinds = {
        kind for card in full_cache_parse.cards
        for kind in module._COUNTER_RE.findall(str(card.oracle_text or "").lower())
        if kind not in module.GRAMMAR_STOPLIST and not module._VARIABLE_PT_RE.fullmatch(kind)
    }
    assert kinds <= COUNTER_KINDS, sorted(kinds - COUNTER_KINDS)
