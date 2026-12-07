"""ENG-73 (section 9 rules 1, 5 and 8): the ISA growth gate.

Four checks keep the model from growing unexamined:

* every registered effect type is classified in `game/isa.py` as a class the design keeps, and an alias
  has an ENG-71 frame;
* a one-card special is not registered under `game/effects/` (it belongs behind `game/card_catalogue/`); the
  existing ones are pinned in a shrinking allowlist that ENG-73 M4 empties;
* handler rows, effect types and parameter keys stay at or under a recorded ceiling (lower the ceiling when
  the count falls; raising it needs a reason in the same change);
* every `PARSER_VERSION_HISTORY.md` entry after the gate landed ends with `scripts/model_counts.py`'s suffix,
  and the newest one matches the live registries.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

from mtg_analyzer.game import isa
from mtg_analyzer.game.effects import EffectRegistry
from mtg_analyzer.parser.oracle import frames
from mtg_analyzer.parser.oracle.gate import PARSER_VERSION

BACKEND = Path(__file__).resolve().parents[1]
HISTORY = BACKEND / "mtg_analyzer" / "parser" / "oracle" / "PARSER_VERSION_HISTORY.md"

#: Ceilings (ENG-73 baseline 808 types at 1176, lowered to 807 by M2 at 1177). They may only fall; a rise needs a reason in the same
#: change and an edit here.
EFFECT_TYPE_CEILING = 804
HANDLER_ROW_CEILING = 1081
PARAM_KEY_CEILING = 782
#: The full-cache param-key sweep runs every MODELED spec node (about 200 s idle).
FULL_CACHE_SWEEP_TIMEOUT_SECONDS = 900
#: History entries up to and including this version predate the count suffix and are not rewritten.
LAST_UNCOUNTED_VERSION = 1176
#: Package root of the runtime effect modules; a one-card special registered here is a placement violation.
EFFECTS_PACKAGE = "mtg_analyzer.game.effects"
#: Classes the design keeps. FUSION is retired (ENG-37) and no new fusion may appear.
KEPT_CLASSES = frozenset(isa.Classification) - {isa.Classification.FUSION}

#: One-card specials still registered under `game/effects/`, pinned until ENG-73 M4 moves each behind the
#: catalogue. The set may only shrink: a new violator fails, and a name removed from the code must be removed here.
SPECIALS_UNDER_EFFECTS: frozenset[str] = frozenset({
    "abstract_performance",
    "action_stamp",
    "advanced_reconstruction_l1",
    "animists_awakening",
    "back_from_the_brink",
    "base0_combat_damage_fractal",
    "become_aura",
    "brudiclad_become_copies",
    "brudiclad_combat",
    "budget_dig_onto_battlefield",
    "celestial_reunion_search",
    "collect_evidence_x_then_board_damage",
    "connived_event",
    "copy_exiled_creature_as_artifact",
    "counter_then_delayed_spent_mana",
    "crewed_event",
    "cultural_exchange",
    "cultural_exchange_round2",
    "damage_then_investigate_if_excess",
    "descendants_fury_sacrifice",
    "destroy_exile_then_controller_reveal_creature",
    "dies_return_as_enchantment",
    "double_cast_x",
    "draw_lose_life_counter_removed_delta",
    "draw_mill_if_discarded",
    "each_player_counter_then_protection",
    "each_player_exile_from_graveyard_then_counters",
    "exchange_control_then_copy_token",
    "exile_cast_spell_into_imprint_pool",
    "exile_graveyard_card_counter_if_permanent",
    "exile_opponent_graveyards_copy_creature",
    "exile_pool_from_created",
    "exile_self_and_grantor_until_attack",
    "exile_self_collect_evidence_return",
    "exile_self_with_counters",
    "expressive_iteration",
    "expressive_iteration_exile_step",
    "expressive_iteration_finish",
    "expropriate_gain_control",
    "gift_of_immortality_dies",
    "glimpse_arm_cleanup",
    "graveyard_cast_borrow_activated",
    "hofri_ghostforge_dies",
    "intermediate_chirography_l3",
    "juxtapose",
    "kindred_summons",
    "legendary_spell_free_dig",
    "licid_become_aura",
    "licid_revert",
    "living_death",
    "memory_vampire_combat",
    "mirrorwing_copy",
    "mutual_reveal_compare_mana_value",
    "nils_end_step_counters",
    "ojer_kaslem_land_pick",
    "oversimplify",
    "owner_draw_others_lose_per_dying_counter",
    "plargg_and_nassari",
    "random_graveyard_exile_copy_loop",
    "redoubled_stormsinger_copies",
    "return_dies_as_new_permanent",
    "return_to_library_then_dig_shared_type",
    "reveal_top_then_creature_and_or_land_battlefield",
    "scramble_spell",
    "snort",
    "surge_to_victory",
    "time_counters",
    "tragic_arrogance",
    "trained_event",
    "transfer_exiled_with_to_created",
    "triple_exchange",
    "zimone_all_questioning_end_step",
})
#: The pinned size, so a silent edit of the set above is visible in review.
SPECIALS_UNDER_EFFECTS_COUNT = 72


def _scripts_model_counts():
    spec = importlib.util.spec_from_file_location("model_counts", BACKEND / "scripts" / "model_counts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _history_entries() -> dict[int, str]:
    entries: dict[int, str] = {}
    for line in HISTORY.read_text(encoding="utf-8").splitlines():
        match = re.match(r'"(\d+)": ', line)
        if match:
            entries[int(match.group(1))] = line
    return entries


def _number(text: str) -> int:
    return int(text.replace(",", ""))


# --- classification ---------------------------------------------------------------------------------------


def test_every_registered_type_is_classified_as_a_kept_class():
    unclassified = sorted(set(EffectRegistry._factories) - set(isa.EFFECT_TYPES))
    assert not unclassified, f"effect types registered without an isa.py classification: {unclassified}"
    dropped = sorted(t for t in EffectRegistry._factories if isa.EFFECT_TYPES[t].classification not in KEPT_CLASSES)
    assert not dropped, f"effect types in a retired class: {dropped}"


def test_an_alias_has_its_frame_and_names_a_real_instruction():
    for name in isa.types_classified(isa.Classification.ALIAS):
        assert name in frames.FRAMES, f"alias {name} has no ENG-71 frame"
        assert isa.EFFECT_TYPES[name].instruction in isa.INSTRUCTIONS, name


# --- placement --------------------------------------------------------------------------------------------


def _specials_registered_under_effects() -> set[str]:
    import mtg_analyzer.game.card_catalogue  # noqa: F401  registers every authored card's types too

    return {
        name for name in isa.types_classified(isa.Classification.SPECIAL)
        if EffectRegistry._factories[name].__module__.startswith(EFFECTS_PACKAGE)
    }


def test_no_new_one_card_special_is_registered_under_game_effects():
    new = sorted(_specials_registered_under_effects() - SPECIALS_UNDER_EFFECTS)
    assert not new, f"one-card specials belong behind game/card_catalogue/, not game/effects/: {new}"


def test_the_placement_allowlist_only_shrinks():
    gone = sorted(SPECIALS_UNDER_EFFECTS - _specials_registered_under_effects())
    assert not gone, f"remove these from SPECIALS_UNDER_EFFECTS (moved or reclassified): {gone}"
    assert len(SPECIALS_UNDER_EFFECTS) == SPECIALS_UNDER_EFFECTS_COUNT, len(SPECIALS_UNDER_EFFECTS)


#: Effect-module file names that equal a card name's slug but hold generic behaviour (none today; add with a reason).
CARD_NAMED_MODULE_EXEMPT: frozenset[str] = frozenset()
#: Standalone check: a fresh interpreter that imports only the registries must resolve catalogue-owned types.
STANDALONE_PROBE = (
    "from mtg_analyzer.game.effects.core import EffectRegistry\n"
    "from mtg_analyzer.game.effects.replacements import ReplacementRegistry\n"
    "assert EffectRegistry.create('megatron_sacrifice') is not None\n"
    "assert ReplacementRegistry.create('guile_counter') is not None\n"
)


def _card_name_slugs() -> set[str]:
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.card_registry import core

    def slug(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")

    slugs: set[str] = set()
    for name in core._REGISTRY:
        for face in name.split(" // "):
            slugs.update({slug(face), slug(face.split(",")[0])})
    return slugs


def test_no_effects_module_is_named_after_a_card():
    modules = {p.stem for p in (BACKEND / "mtg_analyzer" / "game" / "effects").glob("*.py")}
    offenders = sorted((modules & _card_name_slugs()) - CARD_NAMED_MODULE_EXEMPT)
    assert not offenders, f"card-specific runtime code belongs in game/card_catalogue/<letter>/<card>_runtime.py: {offenders}"


def test_catalogue_owned_types_resolve_from_a_fresh_interpreter():
    result = subprocess.run([sys.executable, "-c", STANDALONE_PROBE], cwd=BACKEND, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# --- ceilings ---------------------------------------------------------------------------------------------


def test_effect_types_stay_under_their_ceiling():
    assert len(EffectRegistry._factories) <= EFFECT_TYPE_CEILING, len(EffectRegistry._factories)


def test_handler_rows_stay_under_their_ceiling():
    assert _scripts_model_counts().handler_row_count() <= HANDLER_ROW_CEILING


@pytest.mark.full_cache
@pytest.mark.timeout(FULL_CACHE_SWEEP_TIMEOUT_SECONDS)
def test_distinct_param_keys_stay_under_their_ceiling_and_match_the_newest_entry(full_cache_parse):
    keys = _scripts_model_counts().distinct_param_keys(full_cache_parse.cards)
    assert keys <= PARAM_KEY_CEILING, keys
    newest = max(_history_entries())
    if newest > LAST_UNCOUNTED_VERSION:
        recorded = _recorded_counts(newest)
        assert _number(recorded["keys"]) == keys, (recorded, keys)


# --- history counts ---------------------------------------------------------------------------------------


def _recorded_counts(version: int) -> dict[str, str]:
    match = _scripts_model_counts().SUFFIX_PATTERN.search(_history_entries()[version])
    assert match, (
        f"PARSER_VERSION_HISTORY entry {version} must end with the counts suffix; run "
        f"`python backend/scripts/model_counts.py --keys` and append its line"
    )
    return match.groupdict()


def test_the_newest_history_entry_is_for_the_current_parser_version():
    assert max(_history_entries()) == int(PARSER_VERSION)


def test_every_history_entry_after_the_gate_records_the_counts():
    newest = max(_history_entries())
    for version in sorted(v for v in _history_entries() if v > LAST_UNCOUNTED_VERSION):
        recorded = _recorded_counts(version)
        if version != newest:
            continue  # an older entry recorded what was true then; the ceilings ratchet down below it
        assert _number(recorded["rows"]) <= HANDLER_ROW_CEILING, version
        assert _number(recorded["types"]) <= EFFECT_TYPE_CEILING, version
        assert _number(recorded["keys"]) <= PARAM_KEY_CEILING, version


def test_the_newest_history_entry_matches_the_live_registries():
    newest = max(_history_entries())
    if newest <= LAST_UNCOUNTED_VERSION:
        pytest.skip("no counted entry yet")
    recorded = _recorded_counts(newest)
    counts = _scripts_model_counts()
    assert _number(recorded["rows"]) == counts.handler_row_count()
    assert _number(recorded["types"]) == counts.effect_type_count()


def test_the_suffix_generator_round_trips_through_the_checker():
    counts = _scripts_model_counts()
    match = counts.SUFFIX_PATTERN.search("An entry. " + counts.suffix(1081, 808, 782))
    assert match and match.groupdict() == {"rows": "1,081", "types": "808", "keys": "782"}
