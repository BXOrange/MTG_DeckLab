"""PAR-353 batch 3: hand-authored cards, each executed on the real engine with its real cached card."""
from __future__ import annotations

from mtg_analyzer.game import continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, attack, card, cast, enter, put_on_battlefield, stack_library, filler, game, main_phase, pick_label, step


def _recompute(eng):
    eng.recompute_continuous_effects()


def _make_active(eng, player_id):
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id


# -- Forge Anew ---------------------------------------------------------------------------------------------------------

def test_forge_anew_returns_equipment_and_equips_at_instant_speed_for_free_once():
    eng = game()
    bonesplitter = card(eng, "Bonesplitter", zone=Zone.GRAVEYARD)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    forge = card(eng, "Forge Anew", zone=Zone.HAND)
    cast(eng, forge)
    answer(eng)
    assert bonesplitter.zone == Zone.BATTLEFIELD
    # RULE 602.5d: outside a main phase, with an empty pool, the first equip activates on its controller's turn for {0}.
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    p1 = eng.state.player_by_id("p1")
    assert eng.can_activate(p1, bonesplitter, bonesplitter.activated_abilities[0], targets=[bear])
    eng.activate_ability(p1, bonesplitter, 0, targets=[bear])
    eng.resolve_until_stable()
    assert bonesplitter.attached_to == bear.instance_id
    _recompute(eng)
    assert bear.power == 4


def test_equip_stays_sorcery_speed_without_forge_anew():
    eng = game()
    bonesplitter = card(eng, "Bonesplitter")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    eng.state.current_phase, eng.state.current_step = "combat", "declare_attackers"
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"C": 5})
    assert not eng.can_activate(p1, bonesplitter, bonesplitter.activated_abilities[0], targets=[bear])


# -- Semblance Anvil ----------------------------------------------------------------------------------------------------

def test_semblance_anvil_discounts_only_spells_sharing_a_type_with_the_imprinted_card():
    eng = game()
    p1 = eng.state.player_by_id("p1")
    imprinted = card(eng, "Lightning Bolt", zone=Zone.HAND)  # an instant
    anvil = card(eng, "Semblance Anvil", zone=Zone.HAND)
    cast(eng, anvil)
    answer(eng)  # the Imprint prompt: exile the Bolt
    assert imprinted.zone == Zone.EXILE
    instant = card(eng, "Counterspell", zone=Zone.HAND)
    creature = card(eng, "Grizzly Bears", zone=Zone.HAND)
    # {U}{U} Counterspell has no generic part to cut; use the engine's own reduction query (RULE 601.2f).
    assert continuous.cost_reduction_for(eng.state, p1, instant)[0] == 2
    assert continuous.cost_reduction_for(eng.state, p1, creature)[0] == 0


# -- Cosmos Elixir ------------------------------------------------------------------------------------------------------

def test_cosmos_elixir_draws_above_starting_life_and_gains_2_otherwise():
    eng = game()
    p1 = eng.state.player_by_id("p1")
    card(eng, "Cosmos Elixir")
    p1.life = p1.starting_life
    hand = len(p1.hand)
    step(eng, "end")
    assert p1.life == p1.starting_life + 2 and len(p1.hand) == hand  # not greater: gain 2, no draw
    step(eng, "end")
    assert len(p1.hand) == hand + 1 and p1.life == p1.starting_life + 2  # now greater: draw, no gain


# -- Sire of Stagnation -------------------------------------------------------------------------------------------------

def test_sire_of_stagnation_exiles_the_opponents_cards_and_draws_for_its_controller():
    eng = game()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    card(eng, "Sire of Stagnation", without=True)
    land = card(eng, "Forest", player="p2", zone=Zone.HAND)
    p2.hand[:] = [o for o in p2.hand if o is not land]
    land.zone = Zone.BATTLEFIELD
    eng.state.add_to_battlefield(land)
    library_before, hand_before, exile_before = len(p2.library), len(p1.hand), len(p2.exile)
    enter(eng, land)
    assert len(p2.library) == library_before - 2 and len(p2.exile) == exile_before + 2
    assert len(p1.hand) == hand_before + 2


# -- Fatal Push ---------------------------------------------------------------------------------------------------------

def test_fatal_push_threshold_is_two_and_four_with_revolt():
    eng = game()
    cheap = filler(eng, "Cheap", "Creature — Bear", player="p2", mv=2, power=2, toughness=2)
    mid = filler(eng, "Mid", "Creature — Bear", player="p2", mv=4, power=4, toughness=4)
    big = filler(eng, "Big", "Creature — Bear", player="p2", mv=5, power=5, toughness=5)
    cast(eng, card(eng, "Fatal Push", zone=Zone.HAND), pool={"B": 1}, targets=[cheap])
    assert cheap.zone == Zone.GRAVEYARD
    cast(eng, card(eng, "Fatal Push", zone=Zone.HAND), pool={"B": 1}, targets=[mid])
    assert mid.zone == Zone.BATTLEFIELD  # mana value 4 needs revolt
    eng.rules.destroy(filler(eng, "Fodder", "Creature — Bear", power=1, toughness=1))  # revolt: it left the battlefield under your control
    cast(eng, card(eng, "Fatal Push", zone=Zone.HAND), pool={"B": 1}, targets=[mid])
    assert mid.zone == Zone.GRAVEYARD
    cast(eng, card(eng, "Fatal Push", zone=Zone.HAND), pool={"B": 1}, targets=[big])
    assert big.zone == Zone.BATTLEFIELD  # even revolt stops at mana value 4


# -- Kefka, Court Mage // Kefka, Ruler of Ruin --------------------------------------------------------------------------

def test_kefka_court_mage_draws_one_card_per_card_type_among_all_discards():
    eng = game()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    filler(eng, "Gadget", "Artifact Creature — Construct", power=1, toughness=1, zone=Zone.HAND)  # two types
    filler(eng, "Meadow", "Land", player="p2", zone=Zone.HAND)  # a third type
    put_on_battlefield(eng, "Kefka, Court Mage")
    answer(eng)
    assert [o.name for o in p1.graveyard] == ["Gadget"] and [o.name for o in p2.graveyard] == ["Meadow"]
    assert len(p1.hand) == 3  # artifact, creature and land: three card types among the cards discarded this way


def test_kefka_ruler_of_ruin_draws_when_an_opponent_loses_life_on_your_turn():
    eng = game()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    kefka = card(eng, "Kefka, Court Mage")
    assert eng.rules.transform_permanent(kefka)
    _recompute(eng)
    assert kefka.name == "Kefka, Ruler of Ruin"
    hand = len(p1.hand)
    eng.rules.lose_life(p2, 3)
    eng.resolve_until_stable()
    assert len(p1.hand) == hand + 3
    eng.rules.lose_life(p1, 2)  # your own life loss draws nothing
    eng.resolve_until_stable()
    assert len(p1.hand) == hand + 3


# -- Virtue of Strength // Garenbrig Growth -----------------------------------------------------------------------------

def test_virtue_of_strength_triples_a_basic_land_but_not_other_mana():
    eng = game()
    p1 = eng.state.player_by_id("p1")
    card(eng, "Virtue of Strength")
    basic = card(eng, "Forest")
    nonbasic = card(eng, "Temple Garden")
    assert eng.tap_for_mana(p1, basic) == {"G": 3}  # RULE 605.1: three times as much of that mana instead
    produced = eng.tap_for_mana(p1, nonbasic)
    assert sum(produced.values()) == 1  # a nonbasic land is untouched


# -- Marauding Raptor ---------------------------------------------------------------------------------------------------

def test_marauding_raptor_damages_entering_creatures_and_grows_only_for_a_dinosaur():
    eng = game()
    raptor = card(eng, "Marauding Raptor")
    _recompute(eng)
    base = raptor.power
    bear = filler(eng, "Bear", "Creature — Bear", power=3, toughness=3, zone=Zone.HAND)
    bear.zone = Zone.BATTLEFIELD
    eng.state.player_by_id("p1").hand[:] = [o for o in eng.state.player_by_id("p1").hand if o is not bear]
    eng.state.add_to_battlefield(bear)
    enter(eng, bear)
    _recompute(eng)
    assert bear.damage_marked == 2 and raptor.power == base  # not a Dinosaur: no bonus
    dino = filler(eng, "Dino", "Creature — Dinosaur", power=3, toughness=3, zone=Zone.HAND)
    eng.state.player_by_id("p1").hand[:] = [o for o in eng.state.player_by_id("p1").hand if o is not dino]
    dino.zone = Zone.BATTLEFIELD
    eng.state.add_to_battlefield(dino)
    enter(eng, dino)
    _recompute(eng)
    assert dino.damage_marked == 2 and raptor.power == base + 2


# -- Gathering Stone ----------------------------------------------------------------------------------------------------

def test_gathering_stone_takes_a_chosen_type_card_else_may_bin_the_top_card():
    eng = game()
    p1 = eng.state.player_by_id("p1")
    elf = filler(eng, "Llanowar Elf", "Creature — Elf Druid", power=1, toughness=1, zone=Zone.LIBRARY)
    stack_library(eng, "p1", elf)
    cast(eng, card(eng, "Gathering Stone", zone=Zone.HAND))
    answer(eng, pick_label("Elf"))  # "As this enters, choose a creature type"
    answer(eng)  # the optional pick of the matching top card
    assert elf.zone == Zone.HAND
    other = filler(eng, "Wall", "Creature — Wall", power=0, toughness=4, zone=Zone.LIBRARY)
    stack_library(eng, "p1", other)
    step(eng, "upkeep")  # not a card of the chosen type: no hand pick, only the optional graveyard one
    answer(eng)
    assert other.zone == Zone.GRAVEYARD


# -- Increasing Vengeance -----------------------------------------------------------------------------------------------

def _bolt_and_vengeance(eng, vengeance_zone):
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    bolt = card(eng, "Lightning Bolt", zone=Zone.HAND)
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, bolt, targets=[p2])  # stays on the stack: priority is not passed yet
    vengeance = card(eng, "Increasing Vengeance", zone=vengeance_zone)
    return p2, bolt, vengeance


def test_increasing_vengeance_copies_once_from_hand():
    eng = game()
    p2, bolt, vengeance = _bolt_and_vengeance(eng, Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, vengeance, targets=[bolt])
    eng.resolve_until_stable()
    answer(eng)
    assert p2.life == 20 - 3 - 3  # the Bolt and one copy


def test_increasing_vengeance_copies_twice_when_cast_from_a_graveyard():
    eng = game()
    p2, bolt, vengeance = _bolt_and_vengeance(eng, Zone.GRAVEYARD)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, vengeance, targets=[bolt])  # flashback from the graveyard (RULE 702.34)
    eng.resolve_until_stable()
    answer(eng)
    answer(eng)
    assert p2.life == 20 - 3 - 3 - 3  # the Bolt and two copies
