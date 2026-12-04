"""PAR-300 -- counters: a target player's creature group, loyalty/lore counters, and measured amounts.

RULE 122.1: counters are placed by effects and kept per kind; RULE 122.6 / 614.1: a counter *placement* is what
Hardened Scales / Doubling Season rewrite; RULE 704.5q: +1/+1 and -1/-1 counters on one permanent annihilate;
RULE 608.2h: an amount measured on resolution; RULE 715.2b: a Saga placement fires the chapters it crosses.
Rulings read (understand-card ``rulings``): Hardened Scales (an additional counter only where the counters are put on a
creature you control), Doubling Season (counters put on a permanent you control, loyalty included), Contagion Engine
(the -1/-1 counters are placed simultaneously and annihilate against +1/+1 counters), Pestilent Haze (a planeswalker
that loses its last counter dies to the loyalty state-based action).
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue, build_effects
from mtg_analyzer.game.effects.core import _apply_effects_partitioned
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.catalogue.clause_reading import ClauseReading
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from mtg_analyzer.parser.oracle.segmenter import parse_effect_body
from tests.test_modal_creature_filter_family import _bf, _card, _creature, _rules


def _walker(name="Test Walker", loyalty=3):
    return Card(id=name, name=name, type_line="Legendary Planeswalker — Test", loyalty=loyalty,
                oracle_text="")


def _planeswalker(state, controller="p1", loyalty=3, name="Test Walker"):
    obj = _bf(state, _walker(name, loyalty), controller)
    obj.counters["loyalty"] = loyalty
    return obj


def _resolve(rules, body, source, targets=None, reading=None):
    specs = parse_effect_body(body, reading=reading) if reading is not None else parse_effect_body(body)
    assert specs is not None, body
    _apply_effects_partitioned(build_effects(specs, source), rules.context, targets or [], None, source=source)
    rules.context.recompute()


# -- parse ----------------------------------------------------------------------------------------------------------


def test_each_creature_target_player_controls_is_a_scoped_group():
    [spec] = match_clause("put a +1/+1 counter on each creature target player controls")
    assert spec.type == "add_counters"
    assert spec.params["group_player"] == "player" and spec.params["group"]["of"] == "you"
    [opp] = match_clause("put a -1/-1 counter on each creature target opponent controls")
    assert opp.params["group_player"] == "opponent" and opp.params["kind"] == "-1/-1"


def test_an_other_exclusion_on_a_target_players_group_stays_unclaimed():
    assert match_clause("put a +1/+1 counter on each other creature target player controls") is None


def test_loyalty_and_lore_counters_are_ordinary_kinds_on_planeswalker_and_saga_groups():
    [spec] = match_clause("put a loyalty counter on each planeswalker you control")
    assert spec.params["kind"] == "loyalty" and spec.params["group"]["filter"] == {"card_type": "planeswalker"}
    [red] = match_clause("put a loyalty counter on each red planeswalker you control")
    assert red.params["group"]["filter"] == {"color": "R", "card_type": "planeswalker"}
    [lore] = match_clause("put a lore counter on each saga you control")
    assert lore.params["kind"] == "lore" and lore.params["group"]["filter"] == {"subtype": "saga"}
    [pick] = match_clause("put 2 loyalty counters on a planeswalker you control")
    assert pick.params["choose_one"] is True and pick.params["count"] == 2


def test_measured_amount_spellings_are_paired():
    [equal] = match_clause("put a number of +1/+1 counters on ~ equal to your devotion to green")
    assert equal.params == {"amount_from_count_selector": "devotion_to_green", "kind": "+1/+1"}
    [where] = match_clause("put x charge counters on ~, where x is the number of creatures you control")
    assert where.params["kind"] == "charge" and where.params["amount_from_count_selector"]["of"] == "you"
    # An amount the vocabulary cannot read, and the unprinted mixed spellings, claim nothing.
    assert match_clause("put a number of +1/+1 counters on ~ equal to the weather") is None
    assert match_clause("put x +1/+1 counters on ~ equal to your devotion to green") is None
    assert match_clause("put a number of +1/+1 counters on ~, where x is your devotion to green") is None


def test_counters_on_it_with_a_type_gate_follow_the_chosen_permanent():
    # Teyo: "it" is the targeted permanent, so the counters must not land on the source (they used to).
    specs = parse_effect_body(
        "target permanent you control gains hexproof until end of turn. put a +1/+1 counter on it if it's a creature. "
        "put a loyalty counter on it if it's a planeswalker.")
    adds = [s for s in specs if s.type == "add_counters"]
    assert [s.params["kind"] for s in adds] == ["+1/+1", "loyalty"]
    assert all(s.params.get("previous_subject") for s in adds)
    assert all(s.condition["of"] == "previous_target" for s in adds)


@pytest.mark.parametrize("name, type_line, text", [
    ("Meadowboon", "Creature — Elemental", "When Meadowboon leaves the battlefield, put a +1/+1 counter on each creature target player controls."),
    ("Contagion Engine", "Artifact", "When Contagion Engine enters, put a -1/-1 counter on each creature target player controls."),
    ("Way of the Mentor", "Enchantment", "Whenever you gain life, put a loyalty counter on each planeswalker you control."),
    ("Keldon Warcaller", "Creature — Human Shaman", "Whenever Keldon Warcaller attacks, put a lore counter on target saga you control."),
    ("Reverent Hunter", "Creature — Human Archer", "When Reverent Hunter enters, put a number of +1/+1 counters on it equal to your devotion to green."),
])
def test_real_cards_are_modeled(name, type_line, text):
    result = parse_oracle(Card(id=name, name=name, type_line=type_line, oracle_text=text,
                               is_creature="Creature" in type_line))
    assert result.modeled, result.unclaimed


# -- engine ---------------------------------------------------------------------------------------------------------


def test_target_players_creatures_get_the_counter_and_nobody_elses():
    rules, state, me, foe = _rules()
    source = _bf(state, _creature("Source"))
    mine, theirs_a, theirs_b = (_bf(state, _creature("Mine")), _bf(state, _creature("A"), "p2"),
                                _bf(state, _creature("B"), "p2"))
    _resolve(rules, "put a +1/+1 counter on each creature target player controls", source, [foe])
    assert theirs_a.counters["+1/+1"] == theirs_b.counters["+1/+1"] == 1
    assert not mine.counters.get("+1/+1") and not source.counters.get("+1/+1")


def test_a_target_that_is_gone_places_nothing():
    rules, state, me, foe = _rules()
    source = _bf(state, _creature("Source"))
    bear = _bf(state, _creature("Bear"), "p2")
    _resolve(rules, "put a +1/+1 counter on each creature target player controls", source, [])
    assert not bear.counters.get("+1/+1")


def test_hardened_scales_adds_one_to_each_creature_of_the_chosen_player():
    rules, state, me, foe = _rules()
    bind_from_catalogue(_bf(state, _card(
        "Hardened Scales",
        "If one or more +1/+1 counters would be put on a creature you control, that many plus one +1/+1 counters are put on it instead.",
        "Enchantment"), "p2"))
    source = _bf(state, _creature("Source"))
    bear = _bf(state, _creature("Bear"), "p2")
    _resolve(rules, "put a +1/+1 counter on each creature target player controls", source, [foe])
    assert bear.counters["+1/+1"] == 2


def test_minus_counters_on_a_target_players_creatures_annihilate_against_plus_counters():
    rules, state, me, foe = _rules()
    source = _bf(state, _creature("Source"))
    bear = _bf(state, _creature("Bear", 2, 2), "p2")
    bear.counters["+1/+1"] = 1
    _resolve(rules, "put a -1/-1 counter on each creature target player controls", source, [foe])
    rules.check_state_based_actions()  # RULE 704.5q
    assert not bear.counters.get("+1/+1") and not bear.counters.get("-1/-1")
    assert bear.power == 2 and bear.toughness == 2


def test_loyalty_counters_go_on_your_planeswalkers_only_and_doubling_season_doubles_them():
    rules, state, me, foe = _rules()
    source = _bf(state, _creature("Source"))
    mine, other = _planeswalker(state, "p1", 3, "Mine"), _planeswalker(state, "p1", 2, "Other")
    theirs = _planeswalker(state, "p2", 4, "Theirs")
    _resolve(rules, "put a loyalty counter on each planeswalker you control", source)
    assert (mine.counters["loyalty"], other.counters["loyalty"], theirs.counters["loyalty"]) == (4, 3, 4)
    bind_from_catalogue(_bf(state, _card("Doubling Season", "", "Enchantment")))
    _resolve(rules, "put a loyalty counter on each planeswalker you control", source)
    assert (mine.counters["loyalty"], other.counters["loyalty"], theirs.counters["loyalty"]) == (6, 5, 4)


def test_a_lore_counter_on_each_saga_fires_the_chapters_it_crosses():
    rules, state, me, foe = _rules()
    source = _bf(state, _creature("Source"))
    saga_card = Card(id="Saga", name="Saga", type_line="Enchantment — Saga", oracle_text="")
    saga = _bf(state, saga_card)
    saga.counters["lore"] = 1
    chapters = []
    state.subscribe(lambda e: chapters.append(e.get("chapter")) if e.type == EventType.SAGA_CHAPTER else None)
    _resolve(rules, "put a lore counter on each saga you control", source)
    assert saga.counters["lore"] == 2 and chapters == [2]


def test_measured_amount_reads_the_board_when_the_effect_resolves():
    rules, state, me, foe = _rules()
    hydra = _bf(state, _creature("Hydra", 0, 0))
    for index in range(3):
        _bf(state, _creature(f"Elf{index}", oracle_text=""))
    _resolve(rules, "put x +1/+1 counters on ~, where x is the number of creatures you control", hydra)
    assert hydra.counters["+1/+1"] == 4  # RULE 608.2h: Hydra counts itself and the three others
    _bf(state, _creature("Late"))
    assert hydra.counters["+1/+1"] == 4  # the placed number does not track later changes


def test_teyo_style_counters_follow_the_targeted_permanent_by_type():
    rules, state, me, foe = _rules()
    teyo = _bf(state, _creature("Teyo"))
    walker = _planeswalker(state, "p1", 3)
    body = ("target permanent you control gains hexproof until end of turn. put a +1/+1 counter on it if it's a creature. "
            "put a loyalty counter on it if it's a planeswalker.")
    _resolve(rules, body, teyo, [walker])
    assert walker.counters["loyalty"] == 4 and not walker.counters.get("+1/+1") and not teyo.counters.get("+1/+1")
    bear = _bf(state, _creature("Bear"))
    _resolve(rules, body, teyo, [bear])
    assert bear.counters["+1/+1"] == 1 and not bear.counters.get("loyalty") and not teyo.counters.get("+1/+1")


def test_removing_loyalty_from_each_planeswalker_kills_the_ones_that_reach_zero():
    # Pestilent Haze's second mode: RULE 704.5i puts a planeswalker with no loyalty into its owner's graveyard.
    rules, state, me, foe = _rules()
    source = _bf(state, _creature("Source"))
    low, high = _planeswalker(state, "p1", 2, "Low"), _planeswalker(state, "p2", 4, "High")
    _resolve(rules, "remove 2 loyalty counters from each planeswalker", source)
    rules.check_state_based_actions()
    assert low not in state.battlefield and high.counters["loyalty"] == 2


def test_measured_amount_reads_the_sacrificed_cost_statistic():
    # Scourge of Skola Vale: the cost's stamp (`sacrificed_cost_toughness`) is what the amount reads on resolution.
    rules, state, me, foe = _rules()
    scourge = _bf(state, _creature("Scourge", 1, 1))
    scourge.sacrificed_cost_toughness = 4
    _resolve(rules, "put a number of +1/+1 counters on ~ equal to the sacrificed creature's toughness", scourge)
    assert scourge.counters["+1/+1"] == 4


# -- "then if there are N or more K counters on it, remove them [and ...]" ------------------------------------------

COUNT_GATE_BODY = ("put a time counter on ~. then if there are 2 or more time counters on it, "
                   "remove those counters and it deals 20 damage to you")


def test_counter_gate_removal_is_named_and_moved_after_the_instructions_that_test_the_count():
    from mtg_analyzer.parser.oracle.segmenter.effect_body import name_counted_counters_referent

    assert name_counted_counters_referent(
        "then if there are 4 or more tide counters on ~, remove them") == (
        "then if there are 4 or more tide counters on ~, remove all tide counters from ~")
    assert name_counted_counters_referent(
        "then if there are 3 or more soul counters on it, remove those counters, transform it, then untap it") == (
        "then if there are 3 or more soul counters on it, transform it, then untap it, then remove all soul counters from ~")
    # An optional removal, or a count on a different object, is left alone (the clause stays unclaimed).
    optional = "then if there are 4 or more charge counters on it, you may remove those counters and transform it"
    assert name_counted_counters_referent(optional) == optional
    other = "then if there are 4 or more charge counters on target creature, remove them"
    assert name_counted_counters_referent(other) == other


def test_counter_gate_fires_every_gated_instruction_then_clears_the_counters():
    rules, state, me, foe = _rules()
    recording = _bf(state, _creature("Recording"))
    _resolve(rules, COUNT_GATE_BODY, recording)
    assert recording.counters["time"] == 1 and me.life == 20  # below the threshold: nothing is removed or dealt
    _resolve(rules, COUNT_GATE_BODY, recording)
    assert not recording.counters.get("time") and me.life == 0  # RULE 608.2c: both gated instructions ran


def test_counter_gate_removal_alone_models_rikala():
    rules, state, me, foe = _rules()
    rikala = _bf(state, _creature("Rikala"))
    body = "put a tide counter on ~. then if there are 2 or more tide counters on ~, remove them"
    _resolve(rules, body, rikala)
    assert rikala.counters["tide"] == 1
    _resolve(rules, body, rikala)
    assert not rikala.counters.get("tide")


# -- an Equipment's step trigger gated on its host ------------------------------------------------------------------


def test_ring_cycle_counters_only_when_the_equipped_creature_has_the_colour():
    # Ring of Kalonia: "At the beginning of your upkeep, put a +1/+1 counter on equipped creature if it's green."
    ring_text = ("Equipped creature has trample.\nAt the beginning of your upkeep, put a +1/+1 counter on equipped "
                 "creature if it's green.\nEquip {2}")
    assert parse_oracle(Card(id="Ring", name="Ring of Kalonia", type_line="Artifact — Equipment",
                             oracle_text=ring_text)).modeled
    rules, state, me, foe = _rules()
    ring = _bf(state, _card("Ring of Kalonia", "", "Artifact — Equipment"))
    green = _bf(state, Card(id="G", name="G", type_line="Creature — Elf", is_creature=True, power=1, toughness=1,
                            mana_cost_string="{G}"))
    red = _bf(state, Card(id="R", name="R", type_line="Creature — Elf", is_creature=True, power=1, toughness=1,
                          mana_cost_string="{R}"))
    for host, expected in ((green, 1), (red, 0)):
        ring.attached_to = host.instance_id
        _resolve(rules, "put a +1/+1 counter on equipped creature if it's green", ring,
                 reading=ClauseReading(attached_subject=True))
        assert host.counters.get("+1/+1", 0) == expected


# -- distribute X counters ------------------------------------------------------------------------------------------


def test_distribute_x_among_any_number_of_other_targets_uses_announced_shares():
    from mtg_analyzer.game.rules_engine import RulesEngine

    [spec] = match_clause("distribute x +1/+1 counters among any number of other target creatures you control")
    assert spec.params["count"] == "x" and spec.params["target_kind"] == "other_creature_you_control"
    assert spec.params["divided"] is True and spec.params["excludes_source"] is True
    [unrestricted] = match_clause("distribute x +1/+1 counters among any number of other target creatures")
    assert unrestricted.params["excludes_source"] is True
    assert match_clause("distribute 3 +1/+1 counters among any number of target creatures")

    rules, state, me, foe = _rules()
    broodlord = _bf(state, _creature("Broodlord"))
    first, second = _bf(state, _creature("A")), _bf(state, _creature("B"))
    effects = build_effects([spec], broodlord)
    RulesEngine._substitute_x(effects, 5)  # the announced {X} (RULE 107.3c), as the stack item does on resolution
    effects[0].division = [4, 1]
    _apply_effects_partitioned(effects, rules.context, [first, second], None, source=broodlord)
    assert (first.counters["+1/+1"], second.counters["+1/+1"]) == (4, 1)
    assert not broodlord.counters.get("+1/+1")


@pytest.mark.parametrize("accept", [False, True])
def test_primal_amulet_chooses_removal_and_transform_together(accept):
    from tests.support.star_trek import cast, game, on_battlefield

    engine, player, opponent = game("Lightning Bolt")
    amulet = on_battlefield(engine, player.id, "Primal Amulet")
    engine.rules.add_counters(amulet, 3, "charge")
    spell, = player.hand
    assert parse_oracle(amulet.card).modeled
    cast(engine, player, spell, targets=[opponent])
    pending = engine.state.pending_choice
    assert pending["kind"] == "composite_optional"
    assert amulet.counters == {"charge": 4}
    answer = pending["options"][0 if accept else -1]["id"]
    engine.resolve_pending_choice(answer)
    assert amulet.transformed is accept
    if accept:
        assert amulet.name == "Primal Wellspring"
    assert amulet.counters == ({} if accept else {"charge": 4})


@pytest.mark.parametrize("attacked", [False, True])
def test_wedding_announcement_checks_attack_history_before_transforming(attacked):
    from tests.support.star_trek import attack, game, on_battlefield, vanilla

    engine, player, _ = game(via_steps=True)
    wedding = on_battlefield(engine, player.id, "Wedding Announcement")
    engine.rules.add_counters(wedding, 2, "invitation")
    assert parse_oracle(wedding.card).modeled
    if attacked:
        attack(engine, player, vanilla(engine, player.id, "A"), vanilla(engine, player.id, "B"))
    hand_size = len(player.hand)
    while engine.state.current_step != "end":
        engine.advance_step()
    engine.resolve_until_stable()
    assert wedding.name == "Wedding Festivity"
    assert wedding.counters == {"invitation": 3}
    assert len(player.hand) == hand_size + int(attacked)
    assert any(obj.is_token and obj.has_subtype("Human") for obj in engine.state.permanents()) is not attacked


def test_ecstatic_beauty_puts_time_counters_on_its_exiled_cards_with_suspend():
    from mtg_analyzer.game.suspended_cards import is_suspended
    from mtg_analyzer.models.game.game_object import GameObject, Zone
    from tests.support.card_cache import get_cached_card
    from tests.support.star_trek import cast, game

    engine, player, _ = game("Ecstatic Beauty")
    cards = [GameObject(get_cached_card(name), player.id, Zone.LIBRARY)
             for name in ("Rift Bolt", "Ancestral Vision", "Forest")]
    for obj in cards:
        bind_from_catalogue(obj)
        player.library.append(obj)
    previous = GameObject(get_cached_card("Lotus Bloom"), player.id, Zone.EXILE)
    bind_from_catalogue(previous)
    player.exile.append(previous)

    spell, = player.hand
    assert parse_oracle(spell.card).modeled
    cast(engine, player, spell)
    assert all(obj in player.exile for obj in cards)
    assert all(is_suspended(obj) and obj.counters == {"time": 4} for obj in cards[:2])
    assert not cards[-1].counters and not previous.counters
