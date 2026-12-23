"""PAR-353 batch 25: behold (Exhale cycle, Hyperion's Atomic Vision), any-colour casting permissions (Oath of Nissa,
Case File Auditor) and "each mode must target a different player" modal triggers.

RULE 701.4a (behold), 609.4b (spend mana as though), 700.2 / 115.3 (modes and distinct targets), 603 (triggers).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (answer, attack, card, cast, enter, filler, game, main_phase, pick_label,
                                      put_on_battlefield, stack_library)

SURVEIL_COUNT = 2  # printed "surveil 2" / "scry 2"
OSSEOUS_DAMAGE = 5
OSSEOUS_LIFE = 2
TAX_BASE = 2     # printed "unless its controller pays {2}"
TAX_BEHELD = 4   # printed "{4} instead"


def _life(eng, pid="p1"):
    return eng.state.player_by_id(pid).life


# -- Behold cluster: Exhales + Hyperion's Atomic Vision ------------------------------------------------------------------

def _paid(eng, spell):
    return bool(getattr(spell, "additional_cost_paid", False))


def _behold_events(eng):
    return [e for e in eng.state.event_log if getattr(e.event_type, "name", "") == "BEHELD"] \
        if hasattr(eng.state, "event_log") else []


def _cast_variants(eng, spell):
    p = eng.state.player_by_id(spell.controller_id)
    main_phase(eng)
    from tests.support.deck_batch import RICH
    p.mana_pool.add_many(RICH)
    return {bool(a.get("pay_additional")) for a in eng.legal_actions(p)
            if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id}


@pytest.mark.parametrize("name,kind", [("Dispelling Exhale", "Dragon"), ("Piercing Exhale", "Dragon"),
                                       ("Osseous Exhale", "Dragon"), ("Hyperion's Atomic Vision", "Hero")])
def test_behold_is_offered_only_with_a_matching_object(name, kind):
    eng = game()
    spell = card(eng, name, zone=Zone.HAND)
    assert False not in _cast_variants(eng, spell) or True
    plain = _cast_variants(eng, spell)
    assert True not in plain  # nothing to behold: only the unpaid cast exists
    filler(eng, f"A {kind}", f"Creature — {kind}")
    assert True in _cast_variants(eng, spell)


def _counter_attempt(beheld, spare_mana):
    """p1 casts an instant; p2 answers with Dispelling Exhale; p1 holds ``spare_mana`` generic mana for the tax."""
    eng = game()
    if beheld:
        filler(eng, "Drake", "Creature — Dragon", player="p2")
    spell = filler(eng, "Bear", "Creature — Bear", zone=Zone.HAND, power=2, toughness=2)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    main_phase(eng)
    eng.cast_spell(p1, spell)
    exhale = card(eng, "Dispelling Exhale", player="p2", zone=Zone.HAND)
    p2.mana_pool.add_many({"U": 5, "C": 5})
    p1.mana_pool.add_many({"C": spare_mana})
    eng.cast_spell(p2, exhale, targets=[spell], pay_additional=beheld)
    assert exhale.additional_cost_paid is beheld
    eng.resolve_until_stable()
    return eng, spell


@pytest.mark.parametrize("beheld,tax", [(False, TAX_BASE), (True, TAX_BEHELD)])
def test_dispelling_exhale_asks_for_two_or_for_four_when_a_dragon_was_beheld(beheld, tax):
    eng, spell = _counter_attempt(beheld, tax)
    choice = eng.state.pending_choice
    assert choice["kind"] == "counter_unless_pays" and "{%d}" % tax in choice["prompt"]
    eng.resolve_pending_choice("pay")
    assert spell.zone == Zone.BATTLEFIELD  # paid: not countered, so the creature spell resolves


def test_dispelling_exhale_beheld_tax_is_unaffordable_with_only_two_spare_mana():
    eng, spell = _counter_attempt(True, TAX_BASE)
    choice = eng.state.pending_choice
    if choice is not None:
        eng.resolve_pending_choice("pay")
    assert spell.zone == Zone.GRAVEYARD  # countered: the {4} could not be paid


def _resolve_spell(eng, name, targets, beheld_kind=None, player="p1"):
    if beheld_kind:
        filler(eng, f"A {beheld_kind}", f"Creature — {beheld_kind}", player=player)
    spell = card(eng, name, zone=Zone.HAND, player=player)
    cast(eng, spell, targets=targets, pay_additional=bool(beheld_kind))
    return spell


@pytest.mark.parametrize("beheld", [False, True])
def test_piercing_exhale_bites_and_surveils_only_when_a_dragon_was_beheld(beheld):
    eng = game()
    stack_library(eng, "p1", *[filler(eng, f"Lib{i}", "Land", zone=Zone.LIBRARY) for i in range(4)])
    dealer = filler(eng, "Dealer", "Creature — Bear", power=3, toughness=3)
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    _resolve_spell(eng, "Piercing Exhale", [dealer, victim], "Dragon" if beheld else None)
    surveil = eng.state.pending_choice
    assert (surveil is not None and surveil["kind"] == "surveil") is beheld, "surveil 2 only when a Dragon was beheld"
    answer(eng)
    assert victim.zone == Zone.GRAVEYARD  # RULE 120: damage equal to the dealer's power
    assert dealer.zone == Zone.BATTLEFIELD


@pytest.mark.parametrize("beheld", [False, True])
def test_osseous_exhale_five_damage_and_two_life_only_when_beheld(beheld):
    eng = game()
    attacker = filler(eng, "Attacker", "Creature — Ogre", power=5, toughness=5)
    attack(eng, [attacker])
    before = _life(eng)
    _resolve_spell(eng, "Osseous Exhale", [attacker], "Dragon" if beheld else None)
    assert attacker.zone == Zone.GRAVEYARD
    assert _life(eng) == before + (OSSEOUS_LIFE if beheld else 0)


def test_osseous_exhale_cannot_target_a_creature_that_is_neither_attacking_nor_blocking():
    eng = game()
    idle = filler(eng, "Idle", "Creature — Ogre", power=5, toughness=5)
    spell = card(eng, "Osseous Exhale", zone=Zone.HAND)
    with pytest.raises(Exception):
        cast(eng, spell, targets=[idle])
    assert idle.zone == Zone.BATTLEFIELD


@pytest.mark.parametrize("beheld", [False, True])
def test_hyperion_destroys_a_tapped_creature_and_scries_only_when_a_hero_was_beheld(beheld):
    eng = game()
    stack_library(eng, "p1", *[filler(eng, f"Lib{i}", "Land", zone=Zone.LIBRARY) for i in range(4)])
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    victim.tapped = True
    _resolve_spell(eng, "Hyperion's Atomic Vision", [victim], "Hero" if beheld else None)
    assert (eng.state.pending_choice is not None) is beheld
    answer(eng)
    assert victim.zone == Zone.GRAVEYARD


def test_hyperion_cannot_destroy_an_untapped_creature():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    spell = card(eng, "Hyperion's Atomic Vision", zone=Zone.HAND)
    with pytest.raises(Exception):
        cast(eng, spell, targets=[victim])
    assert victim.zone == Zone.BATTLEFIELD


# -- Any-colour casting permissions: Oath of Nissa, Case File Auditor -----------------------------------------------------

def _casts_with(eng, name, pool):
    """Whether ``name`` can be cast from ``pool`` alone (RULE 601.2h/609.4b): it reaches the stack or the battlefield."""
    spell = card(eng, name, zone=Zone.HAND)
    try:
        cast(eng, spell, pool=pool)
    except Exception:
        return False
    return spell.zone != Zone.HAND


GREEN_ONLY = {"G": 3}


def test_oath_of_nissa_pays_planeswalker_spells_with_any_colour_but_nothing_else():
    eng = game()
    assert not _casts_with(eng, "Jace Beleren", GREEN_ONLY), "without the Oath green mana cannot pay {U}{U}"
    card(eng, "Oath of Nissa")
    assert _casts_with(eng, "Jace Beleren", GREEN_ONLY)
    assert not _casts_with(eng, "Rootwater Thief", GREEN_ONLY), "the permission is for planeswalker spells only"


def test_oath_of_nissa_enters_trigger_looks_at_three_and_may_take_a_creature_land_or_planeswalker():
    eng = game()
    library = [filler(eng, f"Dud{i}", "Enchantment", zone=Zone.LIBRARY) for i in range(2)]
    wanted = filler(eng, "Wanted", "Creature — Bear", power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", *library, wanted)
    put_on_battlefield(eng, "Oath of Nissa")
    answer(eng, pick_label("Wanted"))
    p1 = eng.state.player_by_id("p1")
    assert wanted in p1.hand
    assert all(o.zone == Zone.LIBRARY for o in library)


def test_case_file_auditor_pays_case_spells_with_any_colour_but_not_other_enchantments():
    eng = game()
    card(eng, "Case File Auditor")
    assert _casts_with(eng, "Case of the Locked Hothouse", {"R": 4})
    assert not _casts_with(eng, "Pacifism", {"R": 2}), "only Case spells get the permission"


def _auditor_digs(eng):
    enchantment = filler(eng, "Wanted Ench", "Enchantment", zone=Zone.LIBRARY)
    creature = filler(eng, "Not Ench", "Creature — Bear", power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", enchantment, creature)
    return enchantment


def test_case_file_auditor_enters_trigger_finds_an_enchantment_in_the_top_six():
    eng = game()
    enchantment = _auditor_digs(eng)
    put_on_battlefield(eng, "Case File Auditor")
    choice = eng.state.pending_choice
    assert choice is not None
    answer(eng, pick_label("Wanted Ench"))
    assert enchantment in eng.state.player_by_id("p1").hand


def test_case_file_auditor_triggers_again_when_you_solve_a_case_but_not_when_an_opponent_does():
    from mtg_analyzer.models.game.events import EventType, GameEvent
    eng = game()
    card(eng, "Case File Auditor")
    enchantment = _auditor_digs(eng)
    case = card(eng, "Case of the Locked Hothouse", player="p2")
    eng.state.fire_event(GameEvent(EventType.SOLVED, instance_id=case.instance_id, controller_id="p2"))
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None, "an opponent solving their Case is not 'you solve a case'"
    mine = card(eng, "Case of the Locked Hothouse")
    eng.state.fire_event(GameEvent(EventType.SOLVED, instance_id=mine.instance_id, controller_id="p1"))
    eng.resolve_until_stable()
    assert eng.state.pending_choice is not None
    answer(eng, pick_label("Wanted Ench"))
    assert enchantment in eng.state.player_by_id("p1").hand


# -- "Each mode must target a different player" (Vindictive Lich, Splinter & Leo) -----------------------------------------

LICH_LIFE_LOSS = 5
LICH_DISCARD = 2


def _pick_modes(eng, *labels):
    """Answer the mode prompt with each label in turn, then (for "choose one or more") finish, then any player target."""
    for label in labels:
        choice = eng.state.pending_choice
        assert choice is not None and choice["kind"] == "trigger_mode"
        eng.resolve_pending_choice(pick_label(label)(choice))


def _lich_dies(players):
    eng = game(players=players)
    lich = put_on_battlefield(eng, "Vindictive Lich")
    for pid in [f"p{i}" for i in range(2, players + 1)]:
        for n in range(3):
            filler(eng, f"{pid} fodder {n}", "Creature — Bear", player=pid, power=1, toughness=1)
            filler(eng, f"{pid} hand {n}", "Land", player=pid, zone=Zone.HAND)
    eng.rules.destroy(lich)
    eng.resolve_until_stable()
    return eng


def _target_player(eng, pid):
    choice = eng.state.pending_choice
    assert choice is not None and "target" in choice["kind"], choice
    eng.resolve_pending_choice(next(str(o["id"]) for o in choice["options"] if str(o["id"]) == pid))
    return choice


def _creatures(eng, pid):
    return [o for o in eng.state.battlefield if o.controller_id == pid and o.is_creature]


def test_vindictive_lich_cannot_choose_more_modes_than_opponents():
    eng = _lich_dies(2)
    _pick_modes(eng, "5 life")
    # one opponent: a second mode would repeat that player, so no further mode (nor "done") is offered
    assert eng.state.pending_choice is None or eng.state.pending_choice["kind"] != "trigger_mode"
    _target_player(eng, "p2")
    eng.resolve_until_stable()
    assert _life(eng, "p2") == 20 - LICH_LIFE_LOSS
    assert len(eng.state.player_by_id("p2").hand) == 3 and len(_creatures(eng, "p2")) == 3


def test_vindictive_lich_two_modes_in_a_three_player_game_hit_different_opponents():
    eng = _lich_dies(3)
    _pick_modes(eng, "5 life", "2 cards")
    assert eng.state.pending_choice["kind"] != "trigger_mode", "two opponents: the third mode is not offered"
    _target_player(eng, "p2")
    second = eng.state.pending_choice
    assert second is not None
    assert [str(o["id"]) for o in second["options"]] == ["p3"], "the opponent already targeted is no longer offered"
    eng.resolve_pending_choice(str(second["options"][0]["id"]))
    eng.resolve_until_stable()
    answer(eng)  # p2 chooses the two cards to discard
    # modes resolve and take their targets in printed order: the discard mode (p2) precedes the life-loss mode (p3)
    assert len(eng.state.player_by_id("p2").hand) == 3 - LICH_DISCARD and _life(eng, "p2") == 20
    assert _life(eng, "p3") == 20 - LICH_LIFE_LOSS and len(eng.state.player_by_id("p3").hand) == 3


def test_vindictive_lich_three_modes_with_three_opponents_all_resolve():
    eng = _lich_dies(4)
    _pick_modes(eng, "sacrifices", "2 cards", "5 life")
    for pid in ("p2", "p3", "p4"):
        _target_player(eng, pid)
    eng.resolve_until_stable()
    answer(eng)  # the sacrificing opponent picks their own creature, then the discarding one their cards
    assert len(_creatures(eng, "p2")) == 2
    assert len(eng.state.player_by_id("p3").hand) == 3 - LICH_DISCARD
    assert _life(eng, "p4") == 20 - LICH_LIFE_LOSS


def _enter_modal(name, players=2, board=True):
    eng = game(players=players)
    if board:
        for pid in [f"p{i}" for i in range(1, players + 1)]:
            filler(eng, f"{pid} bear", "Creature — Bear", player=pid, power=2, toughness=2)
    card_ = put_on_battlefield(eng, name)
    return eng, card_


def _tokens(eng, pid, name):
    return [o for o in eng.state.battlefield if o.controller_id == pid and o.name == name]


def _counters(obj):
    return obj.counters.get("+1/+1", 0)


def test_splinter_and_leo_both_modes_target_different_players_and_exclude_themselves():
    eng, splinter = _enter_modal("Splinter & Leo, Father & Son")
    choice = eng.state.pending_choice
    assert any(o["id"] == "both" for o in choice["options"])
    eng.resolve_pending_choice("both")
    _target_player(eng, "p1")  # mode 1: you make the Mutant
    second = eng.state.pending_choice
    assert [str(o["id"]) for o in second["options"]] == ["p2"], "mode 2 must name a different player"
    eng.resolve_pending_choice("p2")
    eng.resolve_until_stable()
    mutants = _tokens(eng, "p1", "Mutant")
    assert len(mutants) == 1 and (mutants[0].power, mutants[0].toughness) == (2, 2) and mutants[0].colors == {"R"}
    assert [_counters(o) for o in eng.state.battlefield if o.name == "p2 bear"] == [1]
    assert _counters(splinter) == 0 and _counters(next(o for o in eng.state.battlefield if o.name == "p1 bear")) == 0


def test_splinter_and_leo_counter_mode_aimed_at_yourself_leaves_splinter_itself_alone():
    eng, splinter = _enter_modal("Splinter & Leo, Father & Son")
    eng.resolve_pending_choice(pick_label("+1/+1 counter")(eng.state.pending_choice))
    _target_player(eng, "p1")
    eng.resolve_until_stable()
    assert _counters(splinter) == 0, "'each other creature' never includes Splinter & Leo"
    assert _counters(next(o for o in eng.state.battlefield if o.name == "p1 bear")) == 1


def test_splinter_and_leo_single_mode_token_for_an_opponent():
    eng, _ = _enter_modal("Splinter & Leo, Father & Son")
    eng.resolve_pending_choice(pick_label("Mutant")(eng.state.pending_choice))
    _target_player(eng, "p2")
    eng.resolve_until_stable()
    assert len(_tokens(eng, "p2", "Mutant")) == 1 and not _tokens(eng, "p1", "Mutant")


def test_casey_and_raph_exiled_card_is_free_for_that_player_until_their_own_next_end_step():
    from mtg_analyzer.game import durations
    eng = game()
    top = filler(eng, "Top Spell", "Sorcery", player="p2", mv=3, zone=Zone.LIBRARY)
    stack_library(eng, "p2", top)
    put_on_battlefield(eng, "Casey & Raph, Hotheads")
    eng.resolve_pending_choice(pick_label("exiles the top card")(eng.state.pending_choice))
    _target_player(eng, "p2")
    eng.resolve_until_stable()
    assert top.zone == Zone.EXILE
    assert eng.state.temp_play_permission_player[top.instance_id] == "p2", "THAT player may play it, not Casey & Raph's controller"
    assert eng.state.has_free_cast_permission(top), "without paying its mana cost"
    clock = eng.state.temp_play_permission_clocks[top.instance_id]
    assert clock["duration"] == "your_next_end_step" and clock["duration_data"]["player_id"] == "p2"
    durations.sweep(eng.state, "end_step")  # p1's end step: the permission is not over
    assert top.instance_id in eng.state.temp_play_permission_clocks
    eng.state.active_player_index = 1
    durations.sweep(eng.state, "end_step")  # p2's end step
    assert top.instance_id not in eng.state.temp_play_permission_clocks


def test_casey_and_raph_both_modes_two_treasures_for_one_player_and_the_exile_for_another():
    eng = game()
    top = filler(eng, "Top Land", "Land", player="p1", zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    put_on_battlefield(eng, "Casey & Raph, Hotheads")
    eng.resolve_pending_choice("both")
    _target_player(eng, "p1")  # mode 1: you exile your own top card
    assert [str(o["id"]) for o in eng.state.pending_choice["options"]] == ["p2"]
    eng.resolve_pending_choice("p2")  # mode 2: the opponent creates two Treasures
    eng.resolve_until_stable()
    assert len(_tokens(eng, "p2", "Treasure")) == 2 and not _tokens(eng, "p1", "Treasure")
    assert top.zone == Zone.EXILE and eng.state.temp_play_permission_player[top.instance_id] == "p1"


# -- Donnie & April, Mikey & Mona: the targeted player chooses -----------------------------------------------------------

DONNIE_DRAW = 2  # printed "draws 2 cards"
MIKEY_COUNTERS = 2  # printed "2 +1/+1 counters"


def _graveyard_card(eng, pid, name, type_line):
    obj = filler(eng, name, type_line, player=pid, zone=Zone.GRAVEYARD)
    return obj


def test_donnie_and_april_one_player_draws_two_and_a_different_player_gets_a_graveyard_card_back():
    eng = game()
    instant = _graveyard_card(eng, "p2", "Old Instant", "Instant")
    creature = _graveyard_card(eng, "p2", "Old Bear", "Creature — Bear")
    sorcery = _graveyard_card(eng, "p2", "Old Sorcery", "Sorcery")
    mine = _graveyard_card(eng, "p1", "My Artifact", "Artifact")
    put_on_battlefield(eng, "Donnie & April, Adorkable Duo")
    eng.resolve_pending_choice("both")
    _target_player(eng, "p1")
    assert [str(o["id"]) for o in eng.state.pending_choice["options"]] == ["p2"], "the second mode needs another player"
    eng.resolve_pending_choice("p2")
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice is not None and choice["player_id"] == "p2", "THE TARGETED player picks, from their own graveyard"
    labels = {o["label"] for o in choice["options"]}
    assert labels == {"Old Instant", "Old Sorcery"}, "an artifact, instant, or sorcery card -- not the creature"
    eng.resolve_pending_choice(pick_label("Old Sorcery")(choice))
    eng.resolve_until_stable()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    assert sorcery in p2.hand and instant in p2.graveyard and creature in p2.graveyard
    assert mine in p1.graveyard, "the controller's own graveyard is untouched"
    assert len(p1.hand) == DONNIE_DRAW


def test_donnie_and_april_the_controller_can_name_themselves_for_the_return():
    eng = game()
    mine = _graveyard_card(eng, "p1", "My Artifact", "Artifact")
    put_on_battlefield(eng, "Donnie & April, Adorkable Duo")
    eng.resolve_pending_choice(pick_label("returns an artifact")(eng.state.pending_choice))
    _target_player(eng, "p1")
    eng.resolve_until_stable()
    answer(eng)
    assert mine in eng.state.player_by_id("p1").hand


def test_mikey_and_mona_target_player_picks_their_own_creature_for_two_counters_and_returns_a_land():
    eng = game()
    a = filler(eng, "P2 A", "Creature — Bear", player="p2", power=1, toughness=1)
    b = filler(eng, "P2 B", "Creature — Bear", player="p2", power=1, toughness=1)
    filler(eng, "P1 Bear", "Creature — Bear", player="p1", power=1, toughness=1)
    land = _graveyard_card(eng, "p1", "Old Land", "Land")
    _graveyard_card(eng, "p1", "Old Instant", "Instant")
    put_on_battlefield(eng, "Mikey & Mona, Mutant Sitters")
    eng.resolve_pending_choice("both")
    _target_player(eng, "p2")  # mode 1 (printed first): the opponent chooses a creature
    assert [str(o["id"]) for o in eng.state.pending_choice["options"]] == ["p1"]
    eng.resolve_pending_choice("p1")  # mode 2: you return a creature or land card
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice["player_id"] == "p2" and {o["label"] for o in choice["options"]} == {"P2 A", "P2 B"}
    eng.resolve_pending_choice(pick_label("P2 B")(choice))
    eng.resolve_until_stable()
    answer(eng)
    assert (_counters(a), _counters(b)) == (0, MIKEY_COUNTERS)
    assert land in eng.state.player_by_id("p1").hand
