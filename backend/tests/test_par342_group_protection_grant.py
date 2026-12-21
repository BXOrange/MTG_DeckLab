"""PAR-342: a mass "gain <keywords>, and protection from <quality> until end of turn" grant (Akroma's Will).

RULE 702.16a (protection carries a quality), RULE 611.2c (a group grant from a resolving spell affects the creatures
that match at resolution), RULE 700.2 (modal spell; "choose both" while you control a commander).
"""
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.combat import is_protected_from
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from mtg_analyzer.parser.oracle.gate import parse_oracle

WILL = (
    "Choose one. If you control a commander as you cast this spell, you may choose both instead.\n"
    "• Creatures you control gain flying, vigilance, and double strike until end of turn.\n"
    "• Creatures you control gain lifelink, indestructible, and protection from each color until end of turn."
)
GRANT = "creatures you control gain lifelink, indestructible, and protection from each color until end of turn"


def _card(name, type_line="Creature — Bear", cost="", oracle=""):
    creature = "Creature" in type_line
    return Card(id=name, name=name, type_line=type_line, oracle_text=oracle, is_creature=creature,
                power=2 if creature else None, toughness=2 if creature else None,
                mana_cost_string=cost, converted_mana_cost=0)


def _will():
    return Card(id="Will", name="Akroma's Will", type_line="Instant", is_instant=True, mana_cost_string="{3}{W}",
                converted_mana_cost=4, oracle_text=WILL)


def _put(eng, card, controller="p1"):
    obj = GameObject(card, owner_id=controller, zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    eng.state.add_to_battlefield(obj)
    return obj


def _cast(mode, commander=False):
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)
    mine = _put(eng, _card("Mine"))
    mine.is_commander = commander
    theirs = _put(eng, _card("Theirs"), controller="p2")
    red = _put(eng, _card("Red Source", cost="{R}"), controller="p2")
    p1 = eng.state.player_by_id("p1")
    eng.begin_turn()
    eng.state.current_step = "main1"
    obj = GameObject(_will(), owner_id="p1")
    p1.add_to_zone(obj, Zone.HAND)
    bind_from_catalogue(obj)
    p1.mana_pool.add_many({"W": 1, "R": 3})
    eng.cast_spell(p1, obj, mode=mode)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    return eng, mine, theirs, red


def test_the_grant_clause_is_claimed_as_one_group_grant():
    specs = match_clause(GRANT)
    assert specs is not None and [s.type for s in specs] == ["grant_until"]
    params = specs[0].params
    assert params["target_kind"] is None and params["duration"] == "end_of_turn"
    assert params["static"]["params"]["protections"] == ["all_colors"]
    assert params["extra_statics"][0]["params"]["keywords"] == ["lifelink", "indestructible"]


def test_akromas_will_is_modeled_and_an_unknown_quality_stays_open():
    assert parse_oracle(_will()).modeled
    assert match_clause("creatures you control gain protection from the moon until end of turn") is None


def test_protection_mode_gives_the_group_colour_protection_only_to_mine():
    eng, mine, theirs, red = _cast(1)
    assert {"lifelink", "indestructible"} <= set(mine.granted_keywords)
    assert is_protected_from(mine, red)
    assert not is_protected_from(theirs, red)
    assert "lifelink" not in set(theirs.granted_keywords)


def test_the_grant_wears_off_at_end_of_turn():
    eng, mine, _theirs, red = _cast(1)
    eng._step_cleanup()  # RULE 514.2: "until end of turn" effects end
    eng.recompute_continuous_effects()
    assert not is_protected_from(mine, red)


def test_choose_both_with_a_commander_gives_all_six_keywords():
    eng, mine, _theirs, red = _cast([0, 1], commander=True)  # RULE 700.2: both modes, offered by the commander
    assert {"flying", "vigilance", "double_strike", "lifelink", "indestructible"} <= set(mine.granted_keywords)
    assert is_protected_from(mine, red)


def test_both_modes_without_a_commander_are_refused():
    import pytest

    with pytest.raises(ValueError):
        _cast([0, 1], commander=False)


def test_a_fixed_protection_grant_accepts_the_next_turn_clock():
    specs = match_clause("target creature you control gains protection from each color until your next turn")
    assert specs is not None and specs[0].params["duration"] != "end_of_turn"


def test_a_bare_single_colour_group_grant_stays_with_its_own_row():
    # PAR-169: `group_fixed_protection` owns this exact shape; the widened row must not also claim it.
    specs = match_clause("creatures you control gain protection from red until end of turn")
    assert [s.type for s in specs] == ["grant_fixed_protection_group"]
