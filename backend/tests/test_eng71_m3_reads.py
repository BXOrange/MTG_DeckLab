"""ENG-71 M3 (section 9 rule 2): a key a spec carries is a key its effect reads.

Each case below was an emitted-but-unread key at M2 (`UNREAD_KEYS_PENDING_M3`); the allowlist is gone, so each is now
either read by the engine (tested here by running it), no longer emitted, or its clause is left unclaimed."""

from __future__ import annotations

import pytest

from mtg_analyzer.game import continuous
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.effects import EffectRegistry
from mtg_analyzer.game.effects.core import LoseAllPlayerCountersEffect
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle


def _card(name, type_line="Creature — Bear", oracle_text="", **kw):
    kw.setdefault("converted_mana_cost", 2)
    creature = "Creature" in type_line
    kw.setdefault("power", 2 if creature else None)
    kw.setdefault("toughness", 2 if creature else None)
    return Card(id=name, name=name, type_line=type_line, oracle_text=oracle_text, is_creature=creature, **kw)


def _engine():
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)
    eng.begin_turn()
    eng.state.current_step = "main1"
    return eng


def _place(eng, card, zone, controller="p1"):
    obj = GameObject(card, owner_id=controller, zone=zone)
    obj.controller_id = controller
    bind_from_catalogue(obj)
    if zone == Zone.BATTLEFIELD:
        eng.state.add_to_battlefield(obj)
    else:
        eng.state.player_by_id(controller).graveyard.append(obj)
    return obj


def _specs(name, text, type_line="Creature — Bear"):
    result = parse_oracle(_card(name, type_line, text))
    return result, [e for s in result.specs for e in s.effects]


# --- wired in the engine --------------------------------------------------------------------------------------------

def test_cant_block_takes_a_target_range():
    """RULE 601.2c: "one or two target creatures can't block this turn" (Untimely Malfunction)."""
    effect = EffectRegistry.create("cant_block_this_turn", {"count_max": 2})
    assert (effect.target_spec.count, effect.target_spec.count_max, effect.target_spec.effective_count) == (1, 2, 2)


def test_a_class_level_cost_line_is_gated_by_its_level():
    """RULE 717.2: a Class level's cost reduction applies only from that level (it was ungated)."""
    static = EffectRegistry.create("cost_reduction", {"generic": 1, "min_level": 2, "level_counter": "class_level"})
    assert static.params["active_if"] == {"kind": "source_counters", "counter": "class_level", "min": 2}


def test_pump_names_its_target_group():
    """RULE 115.1 / 608.2b: Outmuscle's indestructible rides the first target group."""
    assert EffectRegistry.create("pump", {"keywords": ["indestructible"], "target_group_index": 0}).target_group_index == 0


def _real(name):
    from mtg_analyzer.services.card_database import DEFAULT_DB_PATH, CardDatabase

    if not DEFAULT_DB_PATH.exists():
        pytest.skip("card cache not present in this environment")
    card = CardDatabase(DEFAULT_DB_PATH).get_card(name)
    if card is None:
        pytest.skip(f"{name!r} not in the local card cache")
    result = parse_oracle(card)
    return result, [e for s in result.specs for e in s.effects]


def test_outmuscle_still_parses_with_the_group_index():
    result, effects = _real("Outmuscle")
    assert result.modeled
    assert any(e.type == "pump" and e.params.get("target_group_index") == 0 for e in effects)


def test_final_act_makes_each_opponent_lose_every_kind_of_counter():
    """RULE 122.1 / 101.4: "Each opponent loses all counters" (it removed the controller's rad counters only)."""
    eng = _engine()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    p1.counters.update({"energy": 2})
    p2.counters.update({"rad": 3, "energy": 1})
    p2.poison = 2
    source = _place(eng, _card("Final Act", "Sorcery"), Zone.BATTLEFIELD)
    effect = LoseAllPlayerCountersEffect(kind="all", selector="each_opponent", source=source)
    effect.apply(eng.rules.context)
    assert not any(p2.counters.values()) and p2.poison == 0
    assert p1.counters.get("energy") == 2


def test_dearly_departed_counters_apply_only_while_it_is_in_the_graveyard():
    """RULE 112.6 / 613.6: "As long as this creature is in your graveyard, each Human you control enters with an
    additional +1/+1 counter" -- the static functions from the graveyard and the gate is read."""
    eng = _engine()
    departed = _place(eng, _card(
        "Dearly Departed", "Creature — Spirit", "Flying\nAs long as this creature is in your graveyard, each Human "
        "creature you control enters with an additional +1/+1 counter on it."), Zone.GRAVEYARD)
    human = GameObject(_card("Human", "Creature — Human"), owner_id="p1", zone=Zone.HAND)
    human.controller_id = "p1"
    assert continuous.extra_etb_counters_for(eng.state, human) == {"+1/+1": 1}
    eng.state.player_by_id("p1").graveyard.remove(departed)
    assert continuous.extra_etb_counters_for(eng.state, human) == {}


def test_vampire_socialite_counters_wait_for_an_opponent_to_lose_life():
    """RULE 613.6: "As long as an opponent lost life this turn, each other Vampire you control enters with ..."."""
    eng = _engine()
    _place(eng, _card(
        "Vampire Socialite", "Creature — Vampire", "As long as an opponent lost life this turn, each other Vampire you "
        "control enters with an additional +1/+1 counter on it."), Zone.BATTLEFIELD)
    vampire = GameObject(_card("Vampire", "Creature — Vampire"), owner_id="p1", zone=Zone.HAND)
    vampire.controller_id = "p1"
    assert continuous.extra_etb_counters_for(eng.state, vampire) == {}
    eng.rules.lose_life(eng.state.player_by_id("p2"), 1)
    assert continuous.extra_etb_counters_for(eng.state, vampire) == {"+1/+1": 1}


# --- no longer emitted -----------------------------------------------------------------------------------------------

def test_repeat_offender_adds_the_counter_to_itself_without_a_flag_nothing_reads():
    _, effects = _specs("Repeat Offender", "{2}{B}: If this creature is suspected, put a +1/+1 counter on it. Otherwise, suspect it.")
    counters = [e for e in effects if e.type == "add_counters"]
    assert counters and "self" not in counters[0].params


def test_flip_it_keeps_the_flag_the_delayed_trigger_reads():
    result, effects = _specs("Akki Lavarunner", "Haste\nWhenever this creature deals damage to an opponent, flip it.")
    assert result.modeled
    assert [e.params for e in effects if e.type == "flip"] == [{"source_only": True}]


def test_serene_sunset_carries_no_optional_flag():
    result, effects = _real("Serene Sunset")
    assert [e for e in effects if e.type == "prevent_damage_from_target"]
    assert not any("optional" in e.params for e in effects)


def test_unlucky_witness_is_unclaimed_while_no_play_window_clock_exists():
    """Withdrawn false claim: "until your next end step, you may play one of those cards" carried a ``duration`` the
    impulsive-draw effect never read, so the window was the wrong length."""
    result = parse_oracle(_card(
        "Unlucky Witness", "Creature — Human",
        "When this creature dies, exile the top two cards of your library. Until your next end step, you may play one of those cards."))
    assert not result.modeled


@pytest.mark.parametrize("name", ["Hangarback Walker", "Tevesh Szat, Doom of Fools", "Zimone, Quandrix Prodigy",
                                  "Tataru Taru", "Enduring Vitality", "Conformer Shuriken", "Final Act", "Bloatfly Swarm",
                                  "Silkguard", "Mr. Foxglove", "Matzalantli, the Great Door", "Archaeomancer's Map"])
def test_hand_authored_cards_still_validate(name):
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.card_registry import core

    for spec in core._REGISTRY[name.lower()]():
        spec.validate()


def test_zimone_draws_the_second_card_only_with_eight_lands():
    """The "if you control eight or more lands" gate is the effect's own condition, not a param nothing reads."""
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.card_registry import core

    draws = [e for s in core._REGISTRY["zimone, quandrix prodigy"]() for e in s.effects if e.type == "draw"]
    assert [bool(e.condition) for e in draws] == [False, True] and "condition" not in draws[1].params


def test_tataru_taru_asks_the_targeted_opponent_whether_to_draw():
    import mtg_analyzer.game.card_catalogue  # noqa: F401
    from mtg_analyzer.game.card_registry import core

    effects = core._REGISTRY["tataru taru"]()[0].effects
    assert effects[1].type == "for_each" and effects[1].params["target_kind"] == "opponent"
    assert effects[1].params["effects"][0]["type"] == "optional"


def _tataru_etb():
    """Cast Tataru Taru and answer the trigger's target prompt with the opponent; the optional draw is then asked."""
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.deck_batch import card, cast, game

    engine = game()
    cast(engine, card(engine, "Tataru Taru", zone=Zone.HAND))
    engine.rules.resolve_choice("p2")
    engine.resolve_until_stable()
    return engine


def _hands(engine):
    return [len(engine.state.player_by_id(pid).hand) for pid in ("p1", "p2")]


def test_tataru_taru_opponent_accepts_the_optional_draw():
    engine = _tataru_etb()
    choice = engine.state.pending_choice
    assert choice["kind"] == "composite_optional" and choice["player_id"] == "p2"  # the opponent decides, not the caster
    assert _hands(engine) == [1, 0]  # the caster's own draw is unconditional
    engine.rules.resolve_choice("yes")
    engine.resolve_until_stable()
    assert _hands(engine) == [1, 1] and engine.state.pending_choice is None


def test_tataru_taru_opponent_declines_the_optional_draw():
    engine = _tataru_etb()
    engine.rules.resolve_choice("decline")
    engine.resolve_until_stable()
    assert _hands(engine) == [1, 0] and engine.state.pending_choice is None
