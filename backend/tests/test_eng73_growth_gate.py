"""ENG-73 / ENG-77 (section 9 rules 1, 5 and 8): the ISA growth gate.

Five checks keep the model from growing unexamined:

* every registered effect type is classified in `game/isa.py` as a class the design keeps, and an alias
  has an ENG-71 frame;
* a one-card special is not registered under `game/effects/` (it belongs behind `game/card_catalogue/`); the
  existing ones are pinned in a shrinking allowlist that ENG-73 M4 empties;
* the rows of all three grammar tables (effect handlers, static rows, whole-line rows), effect types and parameter
  keys stay at or under a recorded ceiling (lower the ceiling when the count falls);
* a count that rises between two history entries carries a ``Growth:`` line whose card gain pays for it
  (`MIN_CARDS_PER_GROWTH_UNIT`); otherwise the change must retire as much as it adds;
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
#: change and an edit here. PAR-336 M2 raised the effect-type ceiling 803 -> 804: `lock_player_life_until_eot` (Flare of Fortitude's
#: "your life total can't change ... until end of turn", RULE 119.6) is the one-turn sibling of Teferi's Protection's
#: until-next-turn life lock; no existing type carries a turn-stamped player life lock, and it is an alias of
#: `create_continuous_effect` like `grant_player_hexproof_until_eot`.
#: PAR-336 M3 raised it 804 -> 806: `each_player_chooses_type_return_all` (Patriarch's Bidding: each player names a creature type, then
#: every player returns all creature cards of any type named this way -- a two-phase APNAP choice no existing return type carries) and
#: `chandra_exile_cast_or_burn` (Chandra, Torch of Defiance's +1: exile, offer the cast, burn if uncast; a hand-authored runtime effect).
#: PAR-330 raised it 806 -> 807: `face_down_pile` (an alias of `exile`: a pile exiled face down, shuffled, then manifested / cloaked / put on top of the
#: library -- the pile is one object set across a source, a library top and a graveyard that no `exile` param or composition node carries).
#: PAR-330 M5 lowered it 807 -> 806: the one-card `abstract_performance` special was retired for `reveal_split_piles` params (a prebuilt
#: pile pair and two fates), so the card now composes an existing type.
#: PAR-330 M6 raised it 806 -> 807: `block_by_piles_this_turn` (Camouflage, an alias of `create_continuous_effect` like `player_cant_attack_this_turn`: a
#: turn-scoped flag that replaces the declare-blockers declaration with block piles; no existing continuous type switches a combat step's procedure).
#: MEC-182 raised it 807 -> 808: `choose_blocks_this_turn` (Odric, Brutal Hordechief; an alias of `create_continuous_effect` like
#: `block_by_piles_this_turn`: a turn-scoped who-declares modifier naming the player that makes every opponent's block declaration).
#: MEC-196 and MEC-194 raised it 807 live -> 810: `turn_face_down` (RULE 708.2a in place, 7 cards; the existing face-down
#: path only runs before entry), `extra_vote` (RULE 701.38d, 4 cards) and `extra_villainous_choice` (RULE 701.55c, The
#: Valeyard; a static on the opposing controller that no vote or choice type can express).
#: MEC-193 and MEC-189 raised it 810 -> 812: `grant_player_protection_from_everything` (RULE 702.16e for a player, until
#: your next turn; The Stasis Coffin, a sibling of `grant_player_hexproof_until_eot`) and `text_change_chosen` (RULE 612.2,
#: one type for 12 cards whose words are chosen on resolution; `text_change` is a bind-time static).
EFFECT_TYPE_CEILING = 812
#: PAR-336 M2 raised the handler-row ceiling 1069 -> 1072: three rows with no existing shape to widen -- `you_and_group_hexproof`
#: (a player half beside a group grant), `life_lock_and_group_keywords` (two effects in one printed clause) and
#: `counter_spell_or_ability_targeting` (a stack union narrowed by what the item targets).
#: PAR-336 M6 raised it 1072 -> 1075: `pump_gains_then_gets` (keyword-first pump order; the `pump` row cannot repeat its group names),
#: `each_opponent_loses_life_they_lost` (a per-opponent measured loss) and `draw_half_x` (half of the announced X, rounded down).
#: PAR-330 raised it 1075 -> 1081: three `face_down_pile` rows (graveyard / source-and-top manifest, source-and-top put back) and three
#: `separate_piles` rows (Whims of the Fates' three random piles, Stand or Fall's blockers, Fight or Flight's attackers).
#: PAR-339 batch 5 raised it 1081 -> 1082: `unless_pays`, the one row for "<effect> unless <player> pays <cost>" (16 cards).
#: PAR-342 M5 raised it 1082 -> 1085: `draw_hand_shortfall` ("draw cards equal to the difference" below a hand size), `grant_help_pay_next_spell`
#: (the next spell has convoke / improvise / delve) and `creature_types_target` (a target creature gains or loses all creature types).
#: PAR-342 M11 raised it 1085 -> 1086: `becomes_base_pt_equal` ("its base power and toughness become equal to <that creature>'s power and toughness" with the donor measured once at resolution; the measured-P/T row has no donor-creature reading).
#: PAR-342 M12 raised it 1086 -> 1087: `gain_control_by_most` ("the player who has / controls the most <X> gains control of ~", Sokenzan Renegade, Wild Mammoth, Thoughtbound Primoc).
HANDLER_ROW_CEILING = 1087
#: ENG-77: the two grammar tables the gate did not see (193 static rows at v1177 had become 200 at v1192).
STATIC_ROW_CEILING = 188
LINE_ROW_CEILING = 81
#: PAR-330 raised it 780 -> 782: `piles` (the number of piles a `separate_piles` builds) and `from_zone` (an existing declared `source_zone` key that no MODELED effect emitted before; the three `face_down_pile` cards).
#: MEC-181 raised it 782 -> 783: `defender_kind` (a declared `combat_restriction` frame key that no MODELED spec emitted before; the "attack you" / "attack ~" count caps).
#: ENG-76 lowered it 783 -> 780: the `spell_*` keys of the cost statics became one `spell_filter`.
#: PAR-339 batch 4 raised it 780 -> 781: `any_turn` ("foretelling cards from your hand ... can be done on any player's turn", a timing gate on the
#: foretell special action no existing key carries); `per_target_value` replaced `per_target_plus_one_counter`.
#: PAR-339 batch 6 raised it 781 -> 782: `colored_only` ("This effect reduces only the amount of colored mana you pay": the exception to the
#: RULE 118.7b/c spill every coloured reduction has by default); it replaced a spill flag that never shipped.
#: PAR-342 M12 raised it 782 -> 783: `protection_from_colors_among` (whose colours a standing protection grant reads: "each color among permanents you control", "each of its colors"; three cards).
#: MEC-201 raised it 783 -> 784: `rest_optional` (the "you may put it into your graveyard / on the bottom" second choice for an inspected top card; eleven cards).
PARAM_KEY_CEILING = 784
#: The full-cache param-key sweep runs every MODELED spec node (about 200 s idle).
FULL_CACHE_SWEEP_TIMEOUT_SECONDS = 900
#: History entries up to and including this version predate the count suffix and are not rewritten.
LAST_UNCOUNTED_VERSION = 1176
#: Entries up to and including this version record only handler rows, types and keys (ENG-77 added the other tables).
LAST_PARTLY_COUNTED_VERSION = 1192
#: Newly covered cards each added row, type or key must bring. Three is the backlog's own line between a shared shape
#: and a single-card one; below it the card belongs in `game/card_catalogue/`.
MIN_CARDS_PER_GROWTH_UNIT = 3
#: Count group of the history suffix -> its name in a ``Growth:`` line.
MEASURES = {"rows": "handler rows", "static": "static rows", "line": "line rows", "types": "effect types",
            "keys": "param keys"}
#: Package root of the runtime effect modules; a one-card special registered here is a placement violation.
EFFECTS_PACKAGE = "mtg_analyzer.game.effects"
#: Classes the design keeps. FUSION is retired (ENG-37) and no new fusion may appear.
KEPT_CLASSES = frozenset(isa.Classification) - {isa.Classification.FUSION}

#: Specials that stay registered under `game/effects/`, each with the reason it has no card module to live behind. The
#: set may only shrink: a new violator fails, and a name removed from the code must be removed here. ENG-75 emptied
#: it down to the one type that is engine bookkeeping rather than a card: the other eleven became aliases of a named
#: instruction (`isa._ALIAS_TYPES`), moved behind the catalogue (Kotori's `crewed_event`, Sin's loop, Lamplight
#: Phoenix's sequence), or were retired (`trained_event`: nothing emitted it).
SPECIALS_WITHOUT_CARD: dict[str, str] = {
    "action_stamp": (
        "the record half of a folded \"Do this only once each turn.\" gate (`parser/oracle/spec.py::fold_action_limit`): "
        "bookkeeping on the source's `action_turns`, not a rules action, shared by every limited ability, no card"
    ),
}
SPECIALS_UNDER_EFFECTS: frozenset[str] = frozenset(SPECIALS_WITHOUT_CARD)
#: The pinned size, so a silent edit of the set above is visible in review.
SPECIALS_UNDER_EFFECTS_COUNT = 1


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


def test_static_and_line_rows_stay_under_their_ceilings():
    counts = _scripts_model_counts()
    assert counts.static_row_count() <= STATIC_ROW_CEILING, counts.static_row_count()
    assert counts.line_row_count() <= LINE_ROW_CEILING, counts.line_row_count()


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


def _unpaid_growth(entry: str, previous: str) -> list[str]:
    """Every count that rises from ``previous`` to ``entry`` without a ``Growth:`` line that pays for it."""
    counts = _scripts_model_counts()
    old, new = (counts.SUFFIX_PATTERN.search(text).groupdict() for text in (previous, entry))
    paid = {m["measure"]: (int(m["by"]), _number(m["cards"])) for m in counts.GROWTH_PATTERN.finditer(entry)}
    problems = []
    for group, name in MEASURES.items():
        if old[group] is None or new[group] is None:
            continue
        rise = _number(new[group]) - _number(old[group])
        if rise <= 0:
            continue
        by, cards = paid.get(name, (0, 0))
        if by != rise:
            problems.append(f"{name} +{rise} needs `Growth: {name} +{rise} for <cards> cards (<reason>).`")
        elif cards < rise * MIN_CARDS_PER_GROWTH_UNIT:
            problems.append(f"{name} +{rise} covers only {cards} cards; hand-author them or widen an existing row")
    return problems


def test_growth_between_history_entries_is_paid_for():
    entries = _history_entries()
    versions = sorted(v for v in entries if v >= LAST_PARTLY_COUNTED_VERSION)
    for previous, version in zip(versions, versions[1:]):
        assert not _unpaid_growth(entries[version], entries[previous]), version


def test_the_growth_rule_refuses_unpaid_and_underpaid_growth():
    counts = _scripts_model_counts()
    before = "Old. " + counts.suffix(10, 5, 5, 5, 5)
    after = counts.suffix(10, 7, 4, 5, 5)  # two static rows more; the dropped line row does not offset another table
    assert _unpaid_growth("New. " + after, before)
    assert _unpaid_growth(f"New. Growth: static rows +2 for 5 cards (x). {after}", before)
    assert not _unpaid_growth(f"New. Growth: static rows +2 for 6 cards (x). {after}", before)
    assert not _unpaid_growth("New. " + counts.suffix(10, 5, 4, 5, 5), before)


def test_the_newest_history_entry_matches_the_live_registries():
    newest = max(_history_entries())
    if newest <= LAST_UNCOUNTED_VERSION:
        pytest.skip("no counted entry yet")
    recorded = _recorded_counts(newest)
    counts = _scripts_model_counts()
    assert _number(recorded["rows"]) == counts.handler_row_count()
    assert _number(recorded["types"]) == counts.effect_type_count()
    if newest > LAST_PARTLY_COUNTED_VERSION:
        assert recorded["static"] and recorded["line"], "use the suffix scripts/model_counts.py prints"
        assert _number(recorded["static"]) == counts.static_row_count()
        assert _number(recorded["line"]) == counts.line_row_count()


def test_the_suffix_generator_round_trips_through_the_checker():
    counts = _scripts_model_counts()
    match = counts.SUFFIX_PATTERN.search("An entry. " + counts.suffix(1081, 200, 81, 808, 782))
    assert match and match.groupdict() == {
        "rows": "1,081", "static": "200", "line": "81", "types": "808", "keys": "782"}
