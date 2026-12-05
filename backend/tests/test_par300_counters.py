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
             for name in ("Rift Bolt", "Dinosaurs on a Spaceship", "Forest")]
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

    # Putting time counters on the card through this spell still enables its
    # own exile trigger when a counter is removed (RULE 603.2 / 702.62b).
    dinosaurs = cards[1]
    engine.rules.add_counters(dinosaurs, -1, "time")
    engine.resolve_until_stable()
    assert dinosaurs.zone == Zone.EXILE and dinosaurs.counters == {"time": 3}
    [token] = [obj for obj in engine.state.permanents() if obj.is_token and obj.has_subtype("Dinosaur")]
    assert token.controller_id == player.id


def test_protean_hydra_schedules_a_delayed_placement_for_each_counter_removed():
    from tests.support.star_trek import advance_to, cast, game

    engine, player, _ = game("Protean Hydra", via_steps=True)
    [hydra] = player.hand
    assert parse_oracle(hydra.card).modeled
    cast(engine, player, hydra, x=4)
    assert hydra.plus_one_counters == 4

    engine.rules.deal_damage(hydra, 2)
    engine.resolve_until_stable()
    assert hydra.damage_marked == 0
    assert hydra.plus_one_counters == 2

    advance_to(engine, "end")
    engine.resolve_until_stable()
    assert hydra.plus_one_counters == 6


def test_each_of_any_number_of_targets_keeps_the_unbounded_pick():
    [effect] = match_clause("put a +1/+1 counter on each of any number of target creatures")
    assert effect.params["any_number"] is True
    assert effect.params["optional"] is True
    assert effect.params["target_kind"] == "creature"


@pytest.mark.parametrize("spacecraft", [True, False])
def test_systems_override_removes_printed_count_from_the_chosen_spacecraft(spacecraft):
    from mtg_analyzer.models.game.game_object import GameObject, Zone
    from tests.support.star_trek import advance_to, cast, game, on_battlefield

    engine, player, opponent = game("Systems Override", via_steps=True)
    type_line = "Artifact — Spacecraft" if spacecraft else "Artifact"
    target = GameObject(Card(id="ship", name="Test artifact", type_line=type_line),
                        opponent.id, Zone.BATTLEFIELD)
    engine.state.add_to_battlefield(target)
    target.tapped = True
    on_battlefield(engine, player.id, "Doubling Season")
    [spell] = player.hand
    assert parse_oracle(spell.card).modeled
    cast(engine, player, spell, targets=[target])

    assert target.controller_id == player.id and not target.tapped
    assert target.counters.get("charge", 0) == (20 if spacecraft else 0)
    assert len(engine.state.delayed_triggers) == int(spacecraft)
    assert not spell.counters

    advance_to(engine, "end")
    engine.resolve_until_stable()
    assert target.counters.get("charge", 0) == (10 if spacecraft else 0)


def test_crystalline_giant_draws_only_missing_kinds_and_replays_its_choice():
    from mtg_analyzer.game.game_engine import GameEngine
    from tests.support.star_trek import advance_to, game, on_battlefield

    engine, player, _ = game(via_steps=True)
    giant = on_battlefield(engine, player.id, "Crystalline Giant")
    assert parse_oracle(giant.card).modeled
    kinds = {"flying", "first strike", "deathtouch", "hexproof", "lifelink", "menace",
             "reach", "trample", "vigilance", "+1/+1"}
    for kind in sorted(kinds - {"trample", "vigilance"}):
        engine.rules.add_counters(giant, 1, kind)
    engine.state.rng_seed = 72
    clone = GameEngine(engine.state.clone())

    for branch in (engine, clone):
        advance_to(branch, "begin_combat")
        branch.resolve_until_stable()
    assert giant.counters == clone.state.find_object(giant.instance_id).counters
    assert len(giant.counters) == 9
    assert set(giant.counters) <= kinds and set(giant.counters.values()) == {1}


def test_wicked_slumber_preserves_both_choices_across_clone():
    from mtg_analyzer.game.game_engine import GameEngine
    from tests.support.star_trek import cast, game, vanilla

    engine, player, opponent = game("Wicked Slumber")
    first = vanilla(engine, opponent.id, "First")
    second = vanilla(engine, opponent.id, "Second")
    unrelated = vanilla(engine, opponent.id, "Unrelated")
    [spell] = player.hand
    assert parse_oracle(spell.card).modeled
    cast(engine, player, spell, targets=[first, second])
    clone = GameEngine(engine.state.clone())

    for branch in (engine, clone):
        for chosen in (first, second):
            pending = branch.state.pending_choice
            assert pending["kind"] == "counter_recipient"
            assert {option["label"] for option in pending["options"]} == {"First", "Second"}
            branch.resolve_pending_choice(str(chosen.instance_id))
        assert not branch.state.pending_choice
        for obj in (first, second):
            resolved = branch.state.find_object(obj.instance_id)
            assert resolved.tapped and resolved.counters == {"stun": 1}
        assert not branch.state.find_object(unrelated.instance_id).counters


@pytest.mark.parametrize("both_return", [True, False])
def test_call_of_the_death_dweller_chooses_from_returned_creatures(both_return):
    from mtg_analyzer.models.game.game_object import GameObject, Zone
    from tests.support.star_trek import cast, game, vanilla

    engine, player, _ = game("Call of the Death-Dweller")
    first, second = [GameObject(
        Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=1, toughness=1),
        player.id, Zone.GRAVEYARD,
    ) for name in ("First", "Second")]
    player.graveyard.extend([first, second])
    unrelated = vanilla(engine, player.id, "Unrelated")
    [spell] = player.hand
    assert parse_oracle(spell.card).modeled
    if both_return:
        cast(engine, player, spell, targets=[first, second])
        for chosen in (first, second):
            assert engine.state.pending_choice["kind"] == "counter_recipient"
            assert {option["label"] for option in engine.state.pending_choice["options"]} == {"First", "Second"}
            engine.resolve_pending_choice(str(chosen.instance_id))
        assert first.counters == {"deathtouch": 1}
        assert second.counters == {"menace": 1}
    else:
        player.mana_pool.add_many({"C": 2, "B": 1})
        engine.cast_spell(player, spell, targets=[first, second])
        engine.rules.exile(second)
        engine.resolve_until_stable()
        assert not engine.state.pending_choice
        assert first.counters == {"deathtouch": 1, "menace": 1}
        assert second in player.exile and not second.counters
    assert not unrelated.counters


@pytest.mark.parametrize("name", ["Bulwark Ox", "Tyrant Guard"])
def test_counter_gated_grant_uses_actual_counters_and_current_controller(name):
    from mtg_analyzer.game.combat import has
    from tests.support.star_trek import game, on_battlefield, vanilla

    engine, player, opponent = game()
    source = on_battlefield(engine, player.id, name)
    marked = vanilla(engine, player.id, "Marked")
    unmarked = vanilla(engine, player.id, "Unmarked")
    designation_only = vanilla(engine, player.id, "Leveled")
    opposing = vanilla(engine, opponent.id, "Opposing")
    engine.rules.add_counters(marked, 1, "stun")
    engine.rules.add_counters(opposing, 1, "+1/+1")
    designation_only.counters["class_level"] = 2
    assert parse_oracle(source.card).modeled

    index = next(i for i, ability in enumerate(source.activated_abilities) if ability.cost.sacrifice)
    engine.activate_ability(player, source, ability_index=index)
    engine.resolve_until_stable()
    assert source in player.graveyard
    assert has(marked, "hexproof") and has(marked, "indestructible")
    assert all(not has(obj, "hexproof") and not has(obj, "indestructible")
               for obj in (unmarked, designation_only, opposing))


@pytest.mark.parametrize("remove_in_response", [False, True])
def test_banewhip_punisher_rechecks_the_named_counter_on_its_target(remove_in_response):
    from tests.support.star_trek import game, on_battlefield, vanilla

    engine, player, opponent = game()
    source = on_battlefield(engine, player.id, "Banewhip Punisher")
    target = vanilla(engine, opponent.id, "Marked", toughness=4)
    engine.rules.add_counters(target, 1, "-1/-1")
    assert parse_oracle(source.card).modeled
    player.mana_pool.add("B", 1)
    engine.activate_ability(player, source, targets=[target])
    if remove_in_response:
        engine.rules.add_counters(target, -1, "-1/-1")
    engine.resolve_until_stable()
    assert source in player.graveyard
    assert (target in opponent.graveyard) is not remove_in_response


@pytest.mark.parametrize("remove_in_response", [False, True])
def test_mutants_prey_counter_qualification_belongs_to_the_first_fighter(remove_in_response):
    from tests.support.star_trek import game, vanilla

    engine, player, opponent = game("Mutant's Prey")
    fighter = vanilla(engine, player.id, "Fighter", power=2, toughness=4)
    adversary = vanilla(engine, opponent.id, "Adversary", power=1, toughness=5)
    engine.rules.add_counters(fighter, 1)
    [spell] = player.hand
    assert parse_oracle(spell.card).modeled
    first, second = spell.spell_effects[0].target_specs
    assert first.creature_filter["has_counter_kind"] == "+1/+1"
    assert not second.creature_filter
    player.mana_pool.add("G", 1)
    engine.cast_spell(player, spell, targets=[fighter, adversary])
    if remove_in_response:
        engine.rules.add_counters(fighter, -1)
    engine.resolve_until_stable()
    assert adversary.damage_marked == (0 if remove_in_response else 3)
    assert fighter.damage_marked == (0 if remove_in_response else 1)


@pytest.mark.parametrize("pay", [True, False])
def test_chisei_can_pay_with_a_counter_from_another_permanent(pay):
    from mtg_analyzer.models.game.events import GameEvent
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.star_trek import game, on_battlefield

    engine, player, opponent = game()
    chisei = on_battlefield(engine, player.id, "Chisei, Heart of Oceans")
    donor = on_battlefield(engine, player.id, "Sol Ring")
    opposing_donor = on_battlefield(engine, opponent.id, "Sol Ring")
    engine.rules.add_counters(donor, 2, "charge")
    engine.rules.add_counters(opposing_donor, 1, "charge")
    assert parse_oracle(chisei.card).modeled

    engine.state.fire_event(GameEvent(EventType.STEP_BEGIN, player_id=player.id, step="upkeep"))
    engine.resolve_until_stable()
    assert engine.state.pending_choice
    options = engine.state.pending_choice["options"]
    donor_id = str(donor.instance_id)
    assert str(opposing_donor.instance_id) not in {option["id"] for option in options}
    answer = donor_id if pay else next(option["id"] for option in options if option["id"] != donor_id)
    engine.resolve_pending_choice(answer)
    assert donor.counters["charge"] == (1 if pay else 2)
    assert chisei.zone == (Zone.BATTLEFIELD if pay else Zone.GRAVEYARD)


@pytest.mark.parametrize(("oil", "answer"), [(2, "pay"), (2, "decline"), (1, None)])
def test_magmatic_sprinter_requires_two_oil_counters(oil, answer):
    from mtg_analyzer.models.game.events import GameEvent
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.star_trek import game, on_battlefield

    engine, player, _ = game()
    sprinter = on_battlefield(engine, player.id, "Magmatic Sprinter")
    engine.rules.add_counters(sprinter, oil, "oil")
    assert parse_oracle(sprinter.card).modeled

    engine.state.fire_event(GameEvent(EventType.STEP_BEGIN, player_id=player.id, step="end"))
    engine.resolve_until_stable()
    if answer is not None:
        assert engine.state.pending_choice
        engine.resolve_pending_choice(answer)
    assert not engine.state.pending_choice
    assert sprinter.zone == (Zone.BATTLEFIELD if answer == "pay" else Zone.HAND)
    assert sprinter.counters.get("oil", 0) == 0


@pytest.mark.parametrize("removed_in_response", [None, "mine", "land"])
def test_orcish_mine_destroys_its_host_and_damages_the_hosts_controller(removed_in_response):
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.star_trek import cast, game, on_battlefield

    engine, player, opponent = game("Orcish Mine")
    land = on_battlefield(engine, opponent.id, "Forest")
    [mine] = player.hand
    assert parse_oracle(mine.card).modeled
    cast(engine, player, mine, targets=[land])
    assert mine.attached_to == land.instance_id
    assert mine.counters["ore"] == 3
    life_before = opponent.life

    engine.rules.add_counters(mine, -2, "ore")
    engine.resolve_until_stable()
    assert land.zone == Zone.BATTLEFIELD
    assert opponent.life == life_before

    engine.rules.add_counters(mine, -1, "ore")
    engine.rules.put_triggers_on_stack()
    if removed_in_response:
        engine.rules.destroy(mine if removed_in_response == "mine" else land)
    engine.resolve_until_stable()
    assert land.zone == Zone.GRAVEYARD
    assert mine.zone == Zone.GRAVEYARD
    assert opponent.life == life_before - 2


def test_hex_parasite_pumps_for_actual_removals_across_kind_choices():
    from tests.support.star_trek import game, on_battlefield

    engine, player, opponent = game()
    parasite = on_battlefield(engine, player.id, "Hex Parasite")
    donor = on_battlefield(engine, opponent.id, "Sol Ring")
    engine.rules.add_counters(donor, 2, "charge")
    engine.rules.add_counters(donor, 1, "stun")
    assert parse_oracle(parasite.card).modeled

    player.mana_pool.add_many({"C": 3, "B": 1})
    engine.activate_ability(player, parasite, 0, targets=[donor], x=3)
    engine.resolve_until_stable()
    assert engine.state.pending_choice["max"] == 3
    engine.resolve_pending_choice("2")
    engine.resolve_pending_choice("stun")
    engine.resolve_until_stable()

    assert donor.counters == {"charge": 1}
    assert (parasite.power, parasite.toughness) == (3, 1)


def test_rhys_chooses_any_number_from_its_targets_current_counters():
    from tests.support.star_trek import game, on_battlefield

    engine, player, _ = game()
    rhys = on_battlefield(engine, player.id, "Rhys, the Evermore")
    engine.rules.add_counters(rhys, 2, "+1/+1")
    assert parse_oracle(rhys.card).modeled

    player.mana_pool.add_many({"W": 1})
    engine.activate_ability(player, rhys, 0, targets=[rhys])
    engine.rules.add_counters(rhys, 1, "charge")
    engine.resolve_until_stable()
    assert engine.state.pending_choice["max"] == 3
    engine.resolve_pending_choice("1")
    engine.resolve_pending_choice("charge")
    engine.resolve_until_stable()

    assert rhys.counters == {"+1/+1": 2}


@pytest.mark.parametrize("pay", [True, False])
def test_sanctuary_warden_removes_from_a_controlled_creature_or_planeswalker(pay):
    from mtg_analyzer.models.game.events import GameEvent
    from tests.support.star_trek import game, on_battlefield, stock_library

    engine, player, opponent = game()
    stock_library(engine, player.id, 3)
    warden = on_battlefield(engine, player.id, "Sanctuary Warden")
    walker = on_battlefield(engine, player.id, "Jace, Mirror Mage")
    enemy_walker = on_battlefield(engine, opponent.id, "Jace, Mirror Mage")
    engine.rules.add_counters(walker, 2, "loyalty")
    engine.rules.add_counters(walker, 1, "charge")
    engine.rules.add_counters(enemy_walker, 2, "loyalty")
    assert parse_oracle(warden.card).modeled

    engine.state.fire_event(GameEvent(EventType.ATTACKS, instance_id=warden.instance_id, player_id=player.id))
    engine.resolve_until_stable()
    assert engine.state.pending_choice["kind"] == "choose_objects"
    assert str(enemy_walker.instance_id) not in {option["id"] for option in engine.state.pending_choice["options"]}
    engine.resolve_pending_choice(str(walker.instance_id) if pay else "decline")
    if pay:
        assert engine.state.pending_choice["kind"] == "remove_counters_kind"
        engine.resolve_pending_choice("charge")
    engine.resolve_until_stable()

    assert walker.counters.get("charge", 0) == int(not pay)
    assert len(player.hand) == int(pay)
    assert sum(obj.is_token and "citizen" in obj.card.type_line.lower() for obj in engine.state.battlefield) == int(pay)


@pytest.mark.parametrize("eligible", [1, 2])
def test_dyadrine_removes_from_two_distinct_creatures_or_neither(eligible):
    from tests.support.star_trek import attack, game, on_battlefield

    engine, player, _ = game(via_steps=True)
    dyadrine = on_battlefield(engine, player.id, "Dyadrine, Synthesis Amalgam")
    first = on_battlefield(engine, player.id, "Grizzly Bears")
    second = on_battlefield(engine, player.id, "Grizzly Bears")
    engine.rules.add_counters(first, 2, "+1/+1")
    if eligible == 2:
        engine.rules.add_counters(second, 1, "+1/+1")
    assert parse_oracle(dyadrine.card).modeled

    attack(engine, player, first)
    engine.resolve_until_stable()
    if eligible == 2:
        engine.resolve_pending_choice(str(first.instance_id))
        assert first.counters["+1/+1"] == 2
        options = {option["id"] for option in engine.state.pending_choice["options"]}
        assert options == {str(second.instance_id)}
        engine.resolve_pending_choice(str(second.instance_id))
        engine.resolve_until_stable()

    assert not engine.state.pending_choice
    assert first.counters["+1/+1"] == (1 if eligible == 2 else 2)
    assert not second.counters
    assert len(player.hand) == int(eligible == 2)
    assert sum(obj.is_token and obj.name == "Robot" for obj in engine.state.battlefield) == int(eligible == 2)


@pytest.mark.parametrize("chosen_count", [0, 2, 3])
def test_chandra_exiles_one_card_per_selected_loyalty_donor(chosen_count):
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.star_trek import game, on_battlefield, stock_library

    engine, player, opponent = game()
    stock_library(engine, player.id, 4)
    library_before = list(player.library)
    chandra = on_battlefield(engine, player.id, "Chandra, Legacy of Fire")
    donors = [chandra, on_battlefield(engine, player.id, "Sol Ring"),
              on_battlefield(engine, player.id, "Forest")]
    opponent_donor = on_battlefield(engine, opponent.id, "Sol Ring")
    for donor in [*donors, opponent_donor]:
        engine.rules.add_counters(donor, 2, "loyalty")
    before = [donor.counters["loyalty"] for donor in donors]
    assert parse_oracle(chandra.card).modeled

    engine.activate_ability(player, chandra, 1)
    engine.resolve_until_stable()
    assert str(opponent_donor.instance_id) not in {option["id"] for option in engine.state.pending_choice["options"]}
    for donor in donors[:chosen_count]:
        engine.resolve_pending_choice(str(donor.instance_id))
    if chosen_count < len(donors):
        engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()

    assert [donor.counters["loyalty"] for donor in donors] == [
        amount - int(index < chosen_count) for index, amount in enumerate(before)
    ]
    assert player.library == library_before[:len(library_before) - chosen_count]
    exiled = library_before[len(library_before) - chosen_count:]
    assert all(card.zone == Zone.EXILE for card in exiled)
    assert set(engine.state.temp_play_permissions) == {card.instance_id for card in exiled}


def test_lizrog_collects_removal_quantities_before_applying_the_batch():
    from tests.support.star_trek import cast, game, on_battlefield

    engine, player, opponent = game("Galloping Lizrog")
    first = on_battlefield(engine, player.id, "Grizzly Bears")
    second = on_battlefield(engine, player.id, "Grizzly Bears")
    enemy = on_battlefield(engine, opponent.id, "Grizzly Bears")
    for bear in (first, second, enemy):
        engine.rules.add_counters(bear, 3, "+1/+1")
    [lizrog] = player.hand
    assert parse_oracle(lizrog.card).modeled
    cast(engine, player, lizrog)
    frame = engine.state.pending_choice
    indices = {pair["from"][0]: str(i) for i, pair in enumerate(frame["pairs"])}
    assert set(indices) == {first.instance_id, second.instance_id}
    for bear in (first, first, second):
        engine.resolve_pending_choice(indices[bear.instance_id])
    assert first.counters["+1/+1"] == second.counters["+1/+1"] == 3
    engine.resolve_pending_choice("done")
    engine.resolve_until_stable()

    assert first.counters["+1/+1"] == 1
    assert second.counters["+1/+1"] == 2
    assert lizrog.counters["+1/+1"] == 6


def test_sensational_spider_man_caps_removal_across_both_players_permanents():
    from mtg_analyzer.models.game.events import GameEvent
    from tests.support.star_trek import game, on_battlefield, stock_library

    engine, player, opponent = game()
    stock_library(engine, player.id, 4)
    spider = on_battlefield(engine, player.id, "Sensational Spider-Man")
    victim = on_battlefield(engine, opponent.id, "Grizzly Bears")
    donor = on_battlefield(engine, player.id, "Sol Ring")
    engine.rules.add_counters(donor, 4, "stun")
    assert parse_oracle(spider.card).modeled

    engine.state.fire_event(GameEvent(EventType.ATTACKS, instance_id=spider.instance_id,
                                      player_id=player.id, defending_player_id=opponent.id))
    engine.resolve_until_stable()
    if engine.state.pending_choice["kind"] == "trigger_target":
        engine.resolve_pending_choice(str(victim.instance_id))
    frame = engine.state.pending_choice
    indices = {pair["from"][0]: str(i) for i, pair in enumerate(frame["pairs"])}
    assert victim.tapped and victim.counters["stun"] == 1
    for obj in (victim, donor, donor):
        engine.resolve_pending_choice(indices[obj.instance_id])

    assert not engine.state.pending_choice
    assert "stun" not in victim.counters
    assert donor.counters["stun"] == 2
    assert len(player.hand) == 3


@pytest.mark.parametrize("paid", [False, True])
def test_overseer_requires_full_payment_to_create_a_reflexive_trigger(paid):
    from mtg_analyzer.models.game.events import GameEvent
    from tests.support.star_trek import game, on_battlefield

    engine, player, _ = game()
    overseer = on_battlefield(engine, player.id, "Overseer of Vault 76")
    donor = on_battlefield(engine, player.id, "Forest")
    engine.rules.add_counters(overseer, 2, "quest")
    engine.rules.add_counters(donor, 1, "quest")
    assert parse_oracle(overseer.card).modeled

    engine.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="begin_combat", player_id=player.id))
    engine.resolve_until_stable()
    frame = engine.state.pending_choice
    indices = {pair["from"][0]: str(i) for i, pair in enumerate(frame["pairs"])}
    engine.resolve_pending_choice(indices[overseer.instance_id])
    assert overseer.counters["quest"] == 2
    if paid:
        engine.resolve_pending_choice(indices[overseer.instance_id])
    engine.resolve_pending_choice(indices[donor.instance_id] if paid else "done")
    engine.resolve_until_stable()

    assert overseer.counters.get("quest", 0) == (0 if paid else 2)
    assert donor.counters.get("quest", 0) == (0 if paid else 1)
    assert overseer.counters.get("+1/+1", 0) == int(paid)


@pytest.mark.parametrize("dredge", [False, True])
def test_jace_reveals_only_the_card_actually_drawn(dredge):
    from mtg_analyzer.models.game.game_object import GameObject, Zone
    from tests.support.star_trek import game, on_battlefield, stock_library

    engine, player, _ = game()
    stock_library(engine, player.id, 4)
    jace = on_battlefield(engine, player.id, "Jace, Mirror Mage")
    assert parse_oracle(jace.card).modeled
    drawn = GameObject(Card(id="two-mana-draw", name="Two Mana Draw", type_line="Artifact",
                            converted_mana_cost=2, mana_cost_string="{2}"), player.id, Zone.LIBRARY)
    player.library.append(drawn)
    loam = on_battlefield(engine, player.id, "Life from the Loam")
    engine.rules.put_into_graveyard(loam)
    before = jace.counters["loyalty"]
    engine.activate_ability(player, jace, 1)
    engine.resolve_until_stable()
    assert engine.state.pending_choice["kind"] == "dredge"
    engine.resolve_pending_choice(str(loam.instance_id) if dredge else "draw")
    engine.resolve_until_stable()

    assert jace.counters["loyalty"] == before - (0 if dredge else 2)
    assert (loam if dredge else drawn) in player.hand


def test_kicked_jace_creates_a_nonlegendary_copy_with_one_starting_loyalty():
    from tests.support.star_trek import cast, game

    engine, player, _ = game("Jace, Mirror Mage")
    [jace] = player.hand
    assert parse_oracle(jace.card).modeled
    cast(engine, player, jace, kicked=1)

    [token] = [obj for obj in engine.state.battlefield if obj.is_token and obj.name == jace.name]
    assert token.card.loyalty == token.counters["loyalty"] == 1
    assert not token.is_legendary
    assert jace.counters["loyalty"] == 4
    assert len(token.activated_abilities) == 2


@pytest.mark.parametrize("answer", ["pay", "decline", None])
def test_magistrate_offers_the_full_death_mana_value_in_reprieve_counters(answer):
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.star_trek import cast, game, on_battlefield

    engine, player, opponent = game("Magnanimous Magistrate")
    [magistrate] = player.hand
    assert parse_oracle(magistrate.card).modeled
    cast(engine, player, magistrate)
    assert magistrate.counters["reprieve"] == 5

    creature = on_battlefield(engine, opponent.id, "Grizzly Bears")
    creature.controller_id = player.id
    if answer is None:
        engine.rules.add_counters(magistrate, -4, "reprieve")
    before = magistrate.counters["reprieve"]
    engine.rules.put_into_graveyard(creature)
    engine.resolve_until_stable()

    if answer is None:
        assert engine.state.pending_choice is None
    else:
        assert engine.state.pending_choice["kind"] == "pay_cost_then"
        engine.resolve_pending_choice(answer)
        engine.resolve_until_stable()

    assert magistrate.counters["reprieve"] == before - (2 if answer == "pay" else 0)
    assert creature.zone == (Zone.BATTLEFIELD if answer == "pay" else Zone.GRAVEYARD)
    if answer == "pay":
        assert creature.controller_id == opponent.id


@pytest.mark.parametrize("moved", ["source", "creature"])
def test_magistrate_keeps_the_original_battlefield_and_graveyard_visits(moved):
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.star_trek import cast, game, on_battlefield

    engine, player, _ = game("Magnanimous Magistrate")
    [magistrate] = player.hand
    cast(engine, player, magistrate)
    creature = on_battlefield(engine, player.id, "Grizzly Bears")
    engine.rules.put_into_graveyard(creature)
    if moved == "source":
        engine.rules.exile(magistrate)
        engine.rules.return_from_exile(magistrate, magistrate.zone_incarnation)
    else:
        engine.rules.exile(creature)
        engine.rules.put_into_graveyard(creature)

    engine.resolve_until_stable()
    if moved == "source":
        assert engine.state.pending_choice is None
        assert magistrate.counters["reprieve"] == 5
    else:
        assert engine.state.pending_choice["kind"] == "pay_cost_then"
        engine.resolve_pending_choice("pay")
        engine.resolve_until_stable()
        assert magistrate.counters["reprieve"] == 3
    assert creature.zone == Zone.GRAVEYARD


@pytest.mark.parametrize("x", [0, 1, 3])
def test_confront_the_past_removes_only_twice_x_loyalty_from_an_opponents_planeswalker(x):
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.star_trek import cast, game

    engine, player, opponent = game("Confront the Past")
    engine.state._physical_cast_validation = True
    [spell] = player.hand
    assert parse_oracle(spell.card).modeled
    own_walker = _planeswalker(engine.state, player.id, loyalty=5, name="Own walker")
    enemy_walker = _planeswalker(engine.state, opponent.id, loyalty=5, name="Enemy walker")
    engine.rules.add_counters(enemy_walker, 1, "charge")

    with pytest.raises(ValueError, match="(?:illegal targets|no legal target)"):
        cast(engine, player, spell, mode=[1], x=x, targets=[own_walker])
    cast(engine, player, spell, mode=[1], x=x, targets=[enemy_walker])

    assert own_walker.counters["loyalty"] == 5
    if 2 * x >= 5:
        assert enemy_walker.zone == Zone.GRAVEYARD
    else:
        assert enemy_walker.counters == {"loyalty": 5 - 2 * x, "charge": 1}


def test_confront_the_past_returns_a_planeswalker_at_the_announced_mana_value_ceiling():
    from mtg_analyzer.models.game.game_object import Zone
    from tests.support.star_trek import cast, game, on_battlefield

    engine, player, _ = game("Confront the Past")
    engine.state._physical_cast_validation = True
    [spell] = player.hand
    jace = on_battlefield(engine, player.id, "Jace, Mirror Mage")
    bear = on_battlefield(engine, player.id, "Grizzly Bears")
    engine.rules.put_into_graveyard(jace)
    engine.rules.put_into_graveyard(bear)

    with pytest.raises(ValueError, match="(?:illegal targets|no legal target)"):
        cast(engine, player, spell, mode=[0], x=2, targets=[jace])
    with pytest.raises(ValueError, match="(?:illegal targets|no legal target)"):
        cast(engine, player, spell, mode=[0], x=3, targets=[bear])
    cast(engine, player, spell, mode=[0], x=3, targets=[jace])

    assert jace.zone == Zone.BATTLEFIELD and jace.counters["loyalty"] == 4
    assert bear.zone == Zone.GRAVEYARD


def test_roalesk_proliferates_twice_with_independent_recipient_choices():
    from tests.support.star_trek import game, on_battlefield

    assert match_clause("proliferate, then proliferate again and draw a card") is None
    engine, player, opponent = game()
    roalesk = on_battlefield(engine, player.id, "Roalesk, Apex Hybrid")
    own_land = on_battlefield(engine, player.id, "Forest")
    enemy_land = on_battlefield(engine, opponent.id, "Island")
    assert parse_oracle(roalesk.card).modeled
    for land in (own_land, enemy_land):
        engine.rules.add_counters(land, 1, "charge")

    engine.rules.put_into_graveyard(roalesk)
    engine.resolve_until_stable()

    assert engine.state.pending_choice["kind"] == "proliferate"
    engine.resolve_pending_choice([f"object:{own_land.instance_id}"])
    assert engine.state.pending_choice["kind"] == "proliferate"
    assert own_land.counters["charge"] == 2 and enemy_land.counters["charge"] == 1
    engine.resolve_pending_choice([f"object:{enemy_land.instance_id}"])
    engine.resolve_until_stable()

    assert not engine.state.pending_choice
    assert own_land.counters["charge"] == enemy_land.counters["charge"] == 2


@pytest.mark.parametrize(
    ("name", "subtype", "tokens_per_cast", "expected_counters"),
    [
        ("Otterball Antics", "Otter", 1, [0, 0, 1]),
        ("Antiquities on the Loose", "Spirit", 2, [1, 1, 1, 1, 1, 1]),
    ],
)
def test_non_hand_cast_counter_riders_check_the_original_spell(name, subtype, tokens_per_cast, expected_counters):
    from tests.support.star_trek import cast, game

    engine, player, _ = game(name)
    [spell] = player.hand
    assert parse_oracle(spell.card).modeled

    def tokens():
        return [obj for obj in engine.state.battlefield if obj.is_token and obj.has_subtype(subtype)]

    cast(engine, player, spell)
    assert len(tokens()) == tokens_per_cast
    assert all(not obj.counters for obj in tokens())

    player.mana_pool.add_many({"C": 4, "U": 1, "W": 2})
    engine.cast_spell(player, spell)
    assert engine.rules.copy_spell(spell, player.id)
    engine.rules.resolve_top_of_stack()
    assert len(tokens()) == 2 * tokens_per_cast
    assert all(not obj.counters for obj in tokens())

    engine.resolve_until_stable()
    assert [obj.counters.get("+1/+1", 0) for obj in tokens()] == expected_counters


def test_aid_the_fallen_returns_both_distinct_card_types_to_hand():
    from tests.support.star_trek import cast, game, on_battlefield

    engine, player, _ = game("Aid the Fallen")
    [spell] = player.hand
    assert parse_oracle(spell.card).modeled
    jace = on_battlefield(engine, player.id, "Jace, Mirror Mage")
    bear = on_battlefield(engine, player.id, "Grizzly Bears")
    engine.rules.put_into_graveyard(jace)
    engine.rules.put_into_graveyard(bear)

    cast(engine, player, spell, mode="both", targets=[bear, jace])

    assert bear in player.hand and jace in player.hand


@pytest.mark.parametrize(
    ("name", "kind", "mana"),
    [
        ("Venerated Loxodon", "+1/+1", {"W": 1, "C": 2}),
        ("Zephyr Singer", "flying", {"U": 2}),
    ],
)
def test_convoke_entry_counters_follow_only_the_creatures_that_paid(name, kind, mana):
    from tests.support.star_trek import game, on_battlefield

    engine, player, opponent = game(name)
    [spell] = player.hand
    helpers = [on_battlefield(engine, player.id, "Grizzly Bears") for _ in range(2)]
    outsider = on_battlefield(engine, opponent.id, "Grizzly Bears")
    assert parse_oracle(spell.card).modeled

    player.mana_pool.add_many(mana)
    engine.cast_spell(player, spell, help_pay=True)
    assert spell.convoked_by_ids == [obj.instance_id for obj in helpers]
    assert all(obj.tapped for obj in helpers) and not outsider.tapped
    engine.rules.resolve_top_of_stack()

    original, returned = helpers
    engine.rules.blink(returned)
    engine.resolve_until_stable()

    assert original.counters[kind] == 1
    assert not returned.counters and not outsider.counters
    assert not spell.counters


def test_a_noncast_convoke_entrant_has_no_contributors():
    from tests.support.star_trek import game, on_battlefield

    engine, player, _ = game("Venerated Loxodon")
    [spell] = player.hand
    helper = on_battlefield(engine, player.id, "Grizzly Bears")
    player.mana_pool.add_many({"W": 1, "C": 3})
    engine.cast_spell(player, spell, help_pay=True)
    engine.resolve_until_stable()
    assert helper.counters["+1/+1"] == 1

    engine.rules.blink(spell)
    engine.resolve_until_stable()
    assert helper.counters["+1/+1"] == 1


@pytest.mark.parametrize('abilities_removed', [False, True])
def test_venerated_teacher_gives_level_counters_to_its_controllers_levelers(abilities_removed):
    from tests.support.star_trek import cast, game, on_battlefield

    engine, player, opponent = game("Venerated Teacher")
    [teacher] = player.hand
    student = on_battlefield(engine, player.id, "Student of Warfare")
    enemy = on_battlefield(engine, opponent.id, "Student of Warfare")
    bear = on_battlefield(engine, player.id, "Grizzly Bears")
    engine.rules.add_counters(bear, 1, "level")

    assert parse_oracle(teacher.card).modeled
    if abilities_removed:
        player.mana_pool.add_many({"C": 2, "U": 1})
        engine.cast_spell(player, teacher)
        engine.rules.resolve_top_of_stack()
        on_battlefield(engine, opponent.id, "Dress Down")
        engine.resolve_until_stable()
    else:
        cast(engine, player, teacher)

    assert student.counters.get("level", 0) == (0 if abilities_removed else 2)
    assert "level" not in enemy.counters
    assert bear.counters["level"] == 1


def test_parallax_inhibitor_gives_fade_counters_to_its_controllers_fading_permanents():
    from tests.support.star_trek import cast, game, on_battlefield

    engine, player, opponent = game("Parallax Inhibitor")
    [inhibitor] = player.hand
    own = on_battlefield(engine, player.id, "Tangle Wire")
    enemy = on_battlefield(engine, opponent.id, "Tangle Wire")
    bear = on_battlefield(engine, player.id, "Grizzly Bears")

    assert parse_oracle(inhibitor.card).modeled
    cast(engine, player, inhibitor)
    engine.activate_ability(player, inhibitor, 0)
    engine.resolve_until_stable()

    assert own.counters["fade"] == 1
    assert "fade" not in enemy.counters and "fade" not in bear.counters
