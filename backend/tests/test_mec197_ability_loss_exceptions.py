"""MEC-197: ability loss with exceptions, off the battlefield, and the "no abilities" predicate (RULE 613.1f, 613.7f,
605.1a, 113) -- Blood Sun, Toxicrene, Lithoform Blight, Yixlid Jailer, Muraganda Petroglyphs, Ruxa Patient Professor
and Rise from the Wreck, each played in a real engine."""
from __future__ import annotations

import pytest

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.game import mana_abilities as ma
from mtg_analyzer.game.ability_presence import has_no_abilities
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from tests.test_par290_restrictions import _bear, _engine, _named, _put, _real


def _setup():
    eng = _engine()
    eng.state.current_step = "main1"
    eng.state.current_phase = "main1"
    return eng


def _options(obj, eng):
    return [ability.options for ability in ma.mana_abilities_for(obj, eng.state)]


def _activations(eng, obj):
    return [a for a in eng.legal_actions(eng.state.player_by_id("p1"))
            if a.get("type") == "activate_ability" and a.get("instance_id") == obj.instance_id]


def _graveyard(eng, card, owner="p1"):
    obj = GameObject(card, owner_id=owner, zone=Zone.GRAVEYARD)
    bind_from_catalogue(obj)
    eng.state.player_by_id(owner).graveyard.append(obj)
    return obj


def _hand(eng, card, owner="p1"):
    obj = GameObject(card, owner_id=owner, zone=Zone.HAND)
    bind_from_catalogue(obj)
    eng.state.player_by_id(owner).hand.append(obj)
    return obj


def _grant_all_lands_hexproof(eng):
    """A static ability on a later-timestamp permanent: "Lands you control have hexproof"."""
    card = Card(id="fountain", name="Fountain", type_line="Enchantment", oracle_text="Lands you control have hexproof.")
    return _put(eng, card)


# --- Blood Sun ---------------------------------------------------------------------------------------------------

def test_blood_sun_strips_a_fetchland_s_sacrifice_ability_but_keeps_mana_abilities():
    eng = _setup()
    strand = _real(eng, "Flooded Strand")
    forest = _real(eng, "Forest")
    wastes = _real(eng, "Llanowar Wastes")
    assert _activations(eng, strand)
    _real(eng, "Blood Sun")
    assert strand.loses_all_abilities and _activations(eng, strand) == []
    # RULE 605.1a: a basic's intrinsic ability and a painland's two printed ones are mana abilities.
    assert _options(forest, eng) == [[{"G": 1}]]
    assert _options(wastes, eng) == [[{"C": 1}], [{"B": 1}, {"G": 1}]]


def test_blood_sun_removes_urza_s_saga_non_mana_abilities():
    eng = _setup()
    saga = _real(eng, "Urza's Saga")
    _real(eng, "Blood Sun")
    assert saga.loses_all_abilities and _activations(eng, saga) == []
    assert _options(saga, eng) == []


def test_a_land_that_gains_an_ability_after_blood_sun_keeps_it():
    eng = _setup()
    forest = _real(eng, "Forest")
    _real(eng, "Blood Sun")
    _grant_all_lands_hexproof(eng)
    eng.recompute_continuous_effects()
    assert combat.has(forest, "hexproof")  # ruling: a later-timestamp grant is not removed


def test_an_ability_granted_before_blood_sun_is_removed():
    eng = _setup()
    forest = _real(eng, "Forest")
    _grant_all_lands_hexproof(eng)
    _real(eng, "Blood Sun")
    assert not combat.has(forest, "hexproof")  # RULE 613.7: the older grant is an ability Blood Sun removes


def test_blood_sun_draws_a_card_when_it_enters():
    eng = _setup()
    player = eng.state.player_by_id("p1")
    player.library.extend(GameObject(_bear(f"Lib{i}"), owner_id="p1", zone=Zone.LIBRARY) for i in range(3))
    sun = _hand(eng, _named("Blood Sun"))
    player.mana_pool.add("R", 1)
    player.mana_pool.add("C", 2)
    eng.cast_spell(player, sun)
    eng.resolve_until_stable()
    assert len(player.hand) == 1 and sun.zone == Zone.BATTLEFIELD


def test_blood_sun_strips_a_lands_enters_tapped_replacement():
    eng = _setup()
    _real(eng, "Blood Sun")
    player = eng.state.player_by_id("p1")
    cove = _hand(eng, _named("Tranquil Cove"))
    eng.state.turn_land_plays = 0
    eng.play_land(player, cove)
    eng.recompute_continuous_effects()
    assert cove.loses_all_abilities and not cove.tapped  # ruling: the "enters tapped" ability is lost before it applies


def test_blood_moon_then_blood_sun_leaves_only_the_mountain_ability():
    eng = _setup()
    wastes = _real(eng, "Llanowar Wastes")
    _real(eng, "Blood Moon")
    _real(eng, "Blood Sun")
    assert _options(wastes, eng) == [[{"R": 1}]]


# --- Toxicrene ---------------------------------------------------------------------------------------------------

def test_toxicrene_leaves_every_land_one_any_color_mana_ability():
    eng = _setup()
    strand = _real(eng, "Flooded Strand")
    forest = _real(eng, "Forest")
    wastes = _real(eng, "Llanowar Wastes")
    toxicrene = _real(eng, "Toxicrene")
    any_color = [[{"W": 1}], [{"U": 1}], [{"B": 1}], [{"R": 1}], [{"G": 1}]]  # the grant: one option per colour
    assert toxicrene.loses_all_abilities is False and combat.has(toxicrene, "reach")
    for land in (strand, forest, wastes):
        assert land.loses_all_abilities
        assert _options(land, eng) == any_color  # the grant survives its own removal; every other ability is gone
    assert _activations(eng, strand) == []


def test_toxicrene_keeps_an_ability_granted_after_its_removal():
    eng = _setup()
    forest = _real(eng, "Forest")
    _real(eng, "Toxicrene")
    _grant_all_lands_hexproof(eng)
    eng.recompute_continuous_effects()
    assert combat.has(forest, "hexproof")


# --- Lithoform Blight --------------------------------------------------------------------------------------------

def test_lithoform_blight_makes_the_land_a_typeless_two_ability_mana_land():
    eng = _setup()
    player = eng.state.player_by_id("p1")
    forest = _real(eng, "Forest")
    other = _real(eng, "Plains")
    blight = _hand(eng, _named("Lithoform Blight"))
    player.library.extend(GameObject(_bear(f"Lib{i}"), owner_id="p1", zone=Zone.LIBRARY) for i in range(2))
    player.mana_pool.add("B", 1)
    player.mana_pool.add("C", 1)
    eng.cast_spell(player, blight, targets=[forest])
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert blight.attached_to == forest.instance_id and len(player.hand) == 1  # drew a card on entering
    assert not continuous.has_subtype(forest, "Forest") and forest.is_land
    colorless, any_color = _options(forest, eng)
    assert colorless == [{"C": 1}] and {next(iter(o)) for o in any_color} == set("WUBRG")
    paid = [a for a in ma.mana_abilities_for(forest, eng.state) if a.cost.pay_life]
    assert [a.cost.pay_life for a in paid] == [1]
    assert _options(other, eng) == [[{"W": 1}]]  # only the enchanted land changes


# --- Yixlid Jailer -----------------------------------------------------------------------------------------------

def _flashback_card():
    return _named("Faithless Looting")


def test_yixlid_jailer_stops_flashback_and_returns_it_when_it_leaves():
    eng = _setup()
    looting = _graveyard(eng, _flashback_card())
    eng.recompute_continuous_effects()
    assert eng._graveyard_cast_keyword(looting) == "flashback"
    jailer = _real(eng, "Yixlid Jailer")
    assert looting.loses_all_abilities and eng._graveyard_cast_keyword(looting) is None
    eng.state.battlefield.remove(jailer)
    eng.recompute_continuous_effects()
    assert not looting.loses_all_abilities and eng._graveyard_cast_keyword(looting) == "flashback"


def test_yixlid_jailer_covers_every_graveyard_and_not_the_hand_or_battlefield():
    eng = _setup()
    mine = _graveyard(eng, _named("Faithless Looting"))
    theirs = _graveyard(eng, _named("Faithless Looting"), owner="p2")
    in_hand = _hand(eng, _named("Faithless Looting"))
    bear = _put(eng, _bear())
    _real(eng, "Yixlid Jailer")
    assert mine.loses_all_abilities and theirs.loses_all_abilities
    assert not in_hand.loses_all_abilities and not bear.loses_all_abilities


def test_yixlid_jailer_stops_dredge():
    from mtg_analyzer.game.rules import draw_discard_mixin as ddm

    eng = _setup()
    stinkweed = _graveyard(eng, _named("Stinkweed Imp"))
    assert ddm._dredge_value(stinkweed) == 5
    _real(eng, "Yixlid Jailer")
    assert ddm._dredge_value(stinkweed) is None


def test_a_card_in_a_graveyard_regains_its_abilities_on_the_battlefield():
    eng = _setup()
    imp = _graveyard(eng, _named("Stinkweed Imp"))
    _real(eng, "Yixlid Jailer")
    assert imp.loses_all_abilities
    eng.state.player_by_id("p1").graveyard.remove(imp)
    imp.zone = Zone.BATTLEFIELD  # Zombify: it enters with its abilities (ruling 4)
    assert not imp.loses_all_abilities


def _eidolon():
    return Card(id="Test Eidolon", name="Test Eidolon", type_line="Enchantment Creature — Spirit", is_creature=True,
                power=1, toughness=1,
                oracle_text="Whenever a Demon you control enters, return this card from your graveyard to your hand.")


def _cast_demon(eng):
    player = eng.state.player_by_id("p1")
    demon = _hand(eng, Card(id="A Demon", name="A Demon", type_line="Creature — Demon", mana_cost_string="{B}",
                            converted_mana_cost=1, is_creature=True, power=5, toughness=5))
    player.mana_pool.add("B", 1)
    eng.cast_spell(player, demon)
    eng.resolve_until_stable()


def test_yixlid_jailer_stops_a_graveyard_returning_trigger_but_not_without_it():
    free = _setup()
    free_eidolon = _graveyard(free, _eidolon())
    _cast_demon(free)
    assert free_eidolon in free.state.player_by_id("p1").hand  # control: the trigger functions from the graveyard
    eng = _setup()
    eidolon = _graveyard(eng, _eidolon())
    _real(eng, "Yixlid Jailer")
    _cast_demon(eng)
    assert eidolon in eng.state.player_by_id("p1").graveyard  # ruling: Yixlid Jailer stops it from triggering at all


def test_yixlid_jailer_stops_unearth():
    eng = _setup()
    player = eng.state.player_by_id("p1")
    elemental = _graveyard(eng, _named("Hellspark Elemental"))
    eng.state.current_step = "main1"
    eng.recompute_continuous_effects()
    player.mana_pool.add("R", 3)
    unearth = lambda: [a for a in eng.legal_actions(player)  # noqa: E731
                       if a.get("type") == "activate_ability" and a.get("instance_id") == elemental.instance_id]
    assert unearth()
    _real(eng, "Yixlid Jailer")
    assert unearth() == []


# --- the "no abilities" predicate: Muraganda Petroglyphs ---------------------------------------------------------

def _vanilla(name="Plain Bear"):
    return _bear(name)


def test_the_no_abilities_predicate_reads_text_keywords_grants_and_face_down():
    eng = _setup()
    vanilla = _put(eng, _vanilla())
    flier = _put(eng, Card(id="f", name="Flier", type_line="Creature — Bird", oracle_text="Flying", is_creature=True,
                           power=1, toughness=1, keywords=["Flying"]))
    cycler = _put(eng, Card(id="c", name="Cycler", type_line="Creature — Bear",
                            oracle_text="Cycling {2}", is_creature=True, power=1, toughness=1))
    assert has_no_abilities(vanilla)
    assert not has_no_abilities(flier)
    assert not has_no_abilities(cycler)  # ruling: text that cannot apply on the battlefield is still an ability
    flier._loses_all_abilities = True
    assert has_no_abilities(flier)  # lost all abilities and gained none
    vanilla._granted_keywords.add("flying")
    assert not has_no_abilities(vanilla)
    vanilla._granted_keywords = {"cant_attack"}
    assert has_no_abilities(vanilla)  # a can't-attack rider is a rules effect, not an ability


def test_a_basic_land_creature_has_its_intrinsic_mana_ability():
    eng = _setup()
    forest = _real(eng, "Forest")
    assert not has_no_abilities(forest)  # RULE 305.6 (Petroglyphs' ruling on an animated land)


def test_muraganda_petroglyphs_pumps_only_creatures_with_no_abilities_of_any_controller():
    eng = _setup()
    mine = _put(eng, _vanilla("Mine"))
    theirs = _put(eng, _vanilla("Theirs"), controller="p2")
    flier = _put(eng, Card(id="f", name="Flier", type_line="Creature — Bird", oracle_text="Flying", is_creature=True,
                           power=1, toughness=1, keywords=["Flying"]))
    _real(eng, "Muraganda Petroglyphs")
    assert (mine.power, mine.toughness) == (4, 4) and (theirs.power, theirs.toughness) == (4, 4)
    assert (flier.power, flier.toughness) == (1, 1)


def test_petroglyphs_stops_applying_once_the_creature_gains_an_ability():
    eng = _setup()
    bear = _put(eng, _vanilla())
    flier = _put(eng, Card(id="f", name="Flier", type_line="Creature — Bird", oracle_text="Flying", is_creature=True,
                           power=1, toughness=1, keywords=["Flying"]))
    _real(eng, "Muraganda Petroglyphs")
    giver = Card(id="x", name="Mana Giver", type_line="Enchantment",
                 oracle_text='Creatures you control have "{T}: Add {C}."')
    _put(eng, giver)
    eng.recompute_continuous_effects()
    assert (bear.power, bear.toughness) == (2, 2)  # it gained an ability, so no +2/+2
    assert (flier.power, flier.toughness) == (1, 1)


# --- Ruxa, Patient Professor -------------------------------------------------------------------------------------

def test_ruxa_pumps_only_its_controller_s_creatures_with_no_abilities():
    eng = _setup()
    mine = _put(eng, _vanilla("Mine"))
    theirs = _put(eng, _vanilla("Theirs"), controller="p2")
    ruxa = _real(eng, "Ruxa, Patient Professor")
    assert (mine.power, mine.toughness) == (3, 3)
    assert (theirs.power, theirs.toughness) == (2, 2)
    assert (ruxa.power, ruxa.toughness) == (ruxa.card.power, ruxa.card.toughness)  # Ruxa has abilities
    assert [e["kind"] for e in mine.combat_restrictions] == ["damage_as_unblocked"]
    assert theirs.combat_restrictions == [] and ruxa.combat_restrictions == []


def test_ruxa_returns_only_a_creature_card_with_no_abilities_when_it_enters():
    eng = _setup()
    player = eng.state.player_by_id("p1")
    vanilla = _graveyard(eng, _vanilla("Gone Bear"))
    flier = _graveyard(eng, Card(id="f", name="Gone Flier", type_line="Creature — Bird", oracle_text="Flying",
                                 is_creature=True, power=1, toughness=1, keywords=["Flying"]))
    ruxa = _hand(eng, _named("Ruxa, Patient Professor"))
    for color, n in (("G", 2), ("C", 2)):
        player.mana_pool.add(color, n)
    eng.cast_spell(player, ruxa)
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice["kind"] == "trigger_target"
    assert [o["instance_id"] for o in choice["options"]] == [vanilla.instance_id]  # the Flier has an ability
    eng.resolve_pending_choice(str(vanilla.instance_id))
    eng.resolve_until_stable()
    assert vanilla in player.hand and flier in player.graveyard


def test_a_graveyard_creature_with_all_abilities_lost_counts_as_having_none():
    eng = _setup()
    flier = _graveyard(eng, Card(id="f", name="Gone Flier", type_line="Creature — Bird", oracle_text="Flying",
                                 is_creature=True, power=1, toughness=1, keywords=["Flying"]))
    assert not has_no_abilities(flier)
    _real(eng, "Yixlid Jailer")
    assert has_no_abilities(flier)


# --- Rise from the Wreck -----------------------------------------------------------------------------------------

def test_rise_from_the_wreck_returns_one_card_for_each_of_its_four_targets():
    eng = _setup()
    player = eng.state.player_by_id("p1")
    creature = _graveyard(eng, Card(id="c", name="Gone Flier", type_line="Creature — Bird", oracle_text="Flying",
                                    is_creature=True, power=1, toughness=1, keywords=["Flying"]))
    mount = _graveyard(eng, Card(id="m", name="Gone Mount", type_line="Creature — Horse Mount", oracle_text="Saddle 1",
                                 is_creature=True, power=1, toughness=1))
    vehicle = _graveyard(eng, Card(id="v", name="Gone Vehicle", type_line="Artifact — Vehicle", oracle_text="Crew 1"))
    blank = _graveyard(eng, _vanilla("Blank Bear"))
    rise = _hand(eng, _named("Rise from the Wreck"))
    player.mana_pool.add("G", 1)
    player.mana_pool.add("C", 2)
    picks = [creature, mount, vehicle, blank]
    eng.cast_spell(player, rise, targets=picks, target_groups=[[o] for o in picks])
    eng.resolve_until_stable()
    assert {o.name for o in player.hand} == {"Gone Flier", "Gone Mount", "Gone Vehicle", "Blank Bear"}


def test_rise_from_the_wreck_offers_the_no_abilities_slot_only_creature_cards_with_no_abilities():
    from mtg_analyzer.game import targeting

    eng = _setup()
    flier = _graveyard(eng, Card(id="c", name="Gone Flier", type_line="Creature — Bird", oracle_text="Flying",
                                 is_creature=True, power=1, toughness=1, keywords=["Flying"]))
    blank = _graveyard(eng, _vanilla("Blank Bear"))
    rise = _hand(eng, _named("Rise from the Wreck"))
    specs = targeting.spell_target_specs(rise)
    offered = [{o["instance_id"] for o in targeting.legal_targets(eng.state, "p1", spec, rise)} for spec in specs]
    assert len(specs) == 4
    assert offered[0] == {flier.instance_id, blank.instance_id}  # any creature card
    assert offered[1] == set()  # no Mount in the graveyard
    assert offered[3] == {blank.instance_id}  # RULE 113: the Flier has an ability, the Bear has none


def test_a_creature_that_lost_all_abilities_gets_the_petroglyphs_bonus():
    eng = _setup()
    flier = _put(eng, Card(id="f", name="Flier", type_line="Creature — Bird", oracle_text="Flying", is_creature=True,
                           power=1, toughness=1, keywords=["Flying"]))
    _real(eng, "Muraganda Petroglyphs")
    assert (flier.power, flier.toughness) == (1, 1)
    _real(eng, "Dress Down")
    assert flier.loses_all_abilities and (flier.power, flier.toughness) == (3, 3)  # RULE 613.1f, read after layer 6


def test_the_no_abilities_filter_selects_by_either_polarity():
    """Jasmine Boreal's "can't be blocked by creatures with abilities" reads the blocker with ``no_abilities: False``."""
    eng = _setup()
    vanilla = _put(eng, _vanilla())
    flier = _put(eng, Card(id="f", name="Flier", type_line="Creature — Bird", oracle_text="Flying", is_creature=True,
                           power=1, toughness=1, keywords=["Flying"]))
    assert combat.matches_object_filter(vanilla, {"no_abilities": True}) and not combat.matches_object_filter(
        flier, {"no_abilities": True})
    assert combat.matches_object_filter(flier, {"no_abilities": False}) and not combat.matches_object_filter(
        vanilla, {"no_abilities": False})
