"""MEC-191 / RULE 614.12: statics of other permanents that change how an object enters.

Displaced Dinosaurs and Master Biomancer stamp characteristics on an entering object, Barbara Wright grants read ahead
and Tesak grants unleash as the object enters, and Ghost Vacuum's returned cards are 1/1 Spirits. The stamped
characteristics are part of the object from the moment it enters and last for as long as it stays.
"""
from mtg_analyzer.game import combat, continuous
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType
from mtg_analyzer.models.game.game_object import GameObject, Zone

SAGA_TEXT = "Read ahead\nI — Draw a card.\nII — Draw a card.\nIII — Draw a card."
DINOSAUR_PT = 7
BIOMANCER_POWER = 3


def engine():
    return GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_hand=0)


def put(eng, card, zone=Zone.BATTLEFIELD, owner="p1"):
    obj = GameObject(card, owner_id=owner, zone=zone)
    bind_from_catalogue(obj)
    if zone == Zone.BATTLEFIELD:
        obj.summoning_sick = False
        eng.state.add_to_battlefield(obj)
    else:
        eng.state.player_by_id(owner).add_to_zone(obj, zone)
    return obj


def creature_card(name, subtype="Bear", power=2, toughness=2, **kwargs):
    return Card(id=name, name=name, type_line=f"Creature — {subtype}", is_creature=True, power=power,
                toughness=toughness, **kwargs)


def cast(eng, obj):
    eng.state.current_phase = "precombat_main"
    eng.state.current_step = "main1"
    eng.cast_spell(eng.state.player_by_id(obj.owner_id), obj)
    eng.resolve_until_stable()


def entries(eng):
    seen = []
    eng.state.subscribe(lambda e: seen.append(e) if e.type == EventType.ENTERS_BATTLEFIELD else None)
    return seen


# ---------------------------------------------------------------- Displaced Dinosaurs

def dinosaurs(eng, owner="p1"):
    return put(eng, creature_card("Displaced Dinosaurs", "Dinosaur", DINOSAUR_PT, DINOSAUR_PT), owner=owner)


def test_historic_permanent_enters_as_a_7_7_dinosaur_creature_visible_to_its_entry_trigger():
    eng = engine()
    dinosaurs(eng)
    seen = entries(eng)
    relic = put(eng, Card(id="rel", name="Relic", type_line="Artifact"), Zone.HAND)
    cast(eng, relic)
    eng.recompute_continuous_effects()
    assert relic.zone == Zone.BATTLEFIELD
    assert relic.is_creature and "artifact" in relic.type_words
    assert (relic.power, relic.toughness) == (DINOSAUR_PT, DINOSAUR_PT)
    assert continuous.has_subtype(relic, "Dinosaur")
    # RULE 614.12 / ruling 2023-10-13: it enters as a creature, it does not enter and then become one.
    (event,) = [e for e in seen if e.data.get("instance_id") == relic.instance_id]
    assert "creature" in event.data["object_types"]


def test_historic_creature_keeps_its_types_and_abilities_but_takes_the_7_7():
    eng = engine()
    dinosaurs(eng)
    legend = put(eng, Card(id="l", name="Legend", type_line="Legendary Creature — Elf", is_creature=True,
                           power=1, toughness=1, keywords=["Flying"]), Zone.HAND)
    cast(eng, legend)
    eng.recompute_continuous_effects()
    assert (legend.power, legend.toughness) == (DINOSAUR_PT, DINOSAUR_PT)
    assert continuous.has_subtype(legend, "Elf") and continuous.has_subtype(legend, "Dinosaur")
    assert combat.has(legend, "flying")


def test_a_nonhistoric_permanent_and_an_opponents_permanent_are_unchanged():
    eng = engine()
    dinosaurs(eng)
    bear = put(eng, creature_card("Bear"), Zone.HAND)
    cast(eng, bear)
    theirs = put(eng, Card(id="o", name="Their Relic", type_line="Artifact"), Zone.HAND, "p2")
    eng.state.active_player_index = 1  # the opponent's artifact is not "a historic permanent you control"
    cast(eng, theirs)
    eng.recompute_continuous_effects()
    assert (bear.power, bear.toughness) == (2, 2) and not continuous.has_subtype(bear, "Dinosaur")
    assert theirs.zone == Zone.BATTLEFIELD and not theirs.is_creature


def test_the_stamp_belongs_to_one_visit_and_survives_recompute_after_the_source_leaves():
    eng = engine()
    source = dinosaurs(eng)
    relic = put(eng, Card(id="rel", name="Relic", type_line="Artifact"), Zone.HAND)
    cast(eng, relic)
    eng.rules.put_into_graveyard(source)
    eng.recompute_continuous_effects()
    # RULE 611.2a-style: an effect from a resolved replacement lasts as long as the object stays, whatever its source does.
    assert relic.is_creature and (relic.power, relic.toughness) == (DINOSAUR_PT, DINOSAUR_PT)
    eng.rules.put_into_graveyard(relic)
    eng.rules.return_from_graveyard(relic, "battlefield")
    eng.recompute_continuous_effects()
    # RULE 400.7: the new object is not the one the stamp was made for (and the Dinosaurs are gone).
    assert not relic.is_creature


def test_legendary_and_saga_count_as_historic_and_a_plain_creature_does_not():
    eng = engine()
    legend = put(eng, Card(id="l", name="Legend", type_line="Legendary Creature — Elf", is_creature=True,
                           power=1, toughness=1))
    saga = put(eng, Card(id="s", name="A Saga", type_line="Enchantment — Saga", oracle_text=SAGA_TEXT))
    plain = put(eng, creature_card("Plain"))
    assert combat.matches_object_filter(legend, {"historic": True})
    assert combat.matches_object_filter(saga, {"historic": True})
    assert not combat.matches_object_filter(plain, {"historic": True})


# ---------------------------------------------------------------- Master Biomancer

def biomancer(eng, owner="p1"):
    obj = put(eng, Card(id="mb", name="Master Biomancer", type_line="Creature — Elf Wizard", is_creature=True,
                        power=BIOMANCER_POWER, toughness=BIOMANCER_POWER), owner=owner)
    eng.recompute_continuous_effects()
    return obj


def test_other_creature_enters_with_power_many_counters_and_as_a_mutant():
    eng = engine()
    biomancer(eng)
    seen = entries(eng)
    bear = put(eng, creature_card("Bear"), Zone.HAND)
    cast(eng, bear)
    eng.recompute_continuous_effects()
    assert bear.counters.get("+1/+1") == BIOMANCER_POWER
    assert continuous.has_subtype(bear, "Mutant") and continuous.has_subtype(bear, "Bear")
    (event,) = [e for e in seen if e.data.get("instance_id") == bear.instance_id]
    assert event.data["object_types"] and bear.power == 2 + BIOMANCER_POWER
    # the Mutant type is a layer effect, not a field the next recompute wipes
    eng.recompute_continuous_effects()
    assert continuous.has_subtype(bear, "Mutant")


def test_master_biomancer_does_not_stamp_itself_noncreatures_or_opponents():
    eng = engine()
    mb = biomancer(eng)
    relic = put(eng, Card(id="rel", name="Relic", type_line="Artifact"), Zone.HAND)
    cast(eng, relic)
    theirs = put(eng, creature_card("Their Bear"), Zone.HAND, "p2")
    eng.state.active_player_index = 1
    cast(eng, theirs)
    eng.recompute_continuous_effects()
    assert not continuous.has_subtype(mb, "Mutant")
    assert not relic.counters and not continuous.has_subtype(relic, "Mutant")
    assert not theirs.counters and not continuous.has_subtype(theirs, "Mutant")


# ---------------------------------------------------------------- Barbara Wright

def barbara(eng):
    return put(eng, Card(id="bw", name="Barbara Wright", type_line="Legendary Creature — Human Advisor",
                         is_creature=True, power=1, toughness=3))


def saga_card(name="Test Saga"):
    return Card(id=name, name=name, type_line="Enchantment — Saga", oracle_text=SAGA_TEXT.replace("Read ahead\n", ""))


def test_a_saga_without_read_ahead_gets_the_choice_under_barbara_wright():
    eng = engine()
    barbara(eng)
    saga = put(eng, saga_card(), Zone.HAND)
    cast(eng, saga)
    assert eng.state.pending_choice["kind"] == "read_ahead"
    eng.resolve_pending_choice("2")
    assert saga.zone == Zone.BATTLEFIELD and saga.counters.get("lore") == 2


def test_without_barbara_wright_the_saga_enters_with_one_lore_counter():
    eng = engine()
    saga = put(eng, saga_card(), Zone.HAND)
    cast(eng, saga)
    assert not eng.state.pending_choice
    assert saga.counters.get("lore") == 1


def test_a_saga_that_already_has_read_ahead_asks_once_under_barbara_wright():
    eng = engine()
    barbara(eng)
    saga = put(eng, Card(id="ra", name="Read Saga", type_line="Enchantment — Saga", oracle_text=SAGA_TEXT,
                         keywords=["Read ahead"]), Zone.HAND)
    cast(eng, saga)
    assert eng.state.pending_choice["kind"] == "read_ahead"
    eng.resolve_pending_choice("3")
    assert not eng.state.pending_choice and saga.counters.get("lore") == 3


# ---------------------------------------------------------------- Tesak

def tesak(eng):
    return put(eng, Card(id="te", name="Tesak, Judith's Hellhound", type_line="Legendary Creature — Elemental Dog",
                         is_creature=True, power=3, toughness=3, keywords=["Unleash"],
                         oracle_text="Unleash\nCreatures you control with +1/+1 counters on them have haste."))


def test_another_dog_enters_with_the_unleash_choice_and_cannot_block_with_a_counter():
    eng = engine()
    tesak(eng)
    dog = put(eng, creature_card("Hound", "Dog"), Zone.HAND)
    cast(eng, dog)
    assert eng.state.pending_choice["kind"] == "choose_enter_counter"
    eng.resolve_pending_choice("0")
    eng.recompute_continuous_effects()
    assert dog.counters.get("+1/+1") == 1 and combat.has(dog, "unleash")
    assert combat.keyword_bars_blocking(dog)


def test_declining_the_granted_unleash_puts_no_counter_and_a_non_dog_gets_no_choice():
    eng = engine()
    tesak(eng)
    dog = put(eng, creature_card("Hound", "Dog"), Zone.HAND)
    cast(eng, dog)
    eng.resolve_pending_choice("1")
    assert not dog.counters.get("+1/+1")
    bear = put(eng, creature_card("Bear"), Zone.HAND)
    cast(eng, bear)
    assert not eng.state.pending_choice and not bear.counters


# ---------------------------------------------------------------- Ghost Vacuum

def test_ghost_vacuum_returns_exiled_creatures_as_1_1_flying_spirits_under_your_control():
    eng = engine()
    vacuum = put(eng, Card(id="gv", name="Ghost Vacuum", type_line="Artifact", mana_cost={"generic": 1}))
    ogre = put(eng, creature_card("Ogre", "Ogre", 4, 4), Zone.EXILE, "p2")
    relic = put(eng, Card(id="rel", name="Relic", type_line="Artifact"), Zone.EXILE)
    for card in (ogre, relic):
        eng.state.track_exiled_with(vacuum, card)
    player = eng.state.player_by_id("p1")
    eng.state.current_phase = "precombat_main"
    eng.state.current_step = "main1"
    player.mana_pool.add("C", 6)
    seen = entries(eng)
    eng.activate_ability(player, vacuum, 1)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert ogre.zone == Zone.BATTLEFIELD and ogre.controller_id == "p1"
    assert (ogre.power, ogre.toughness) == (1, 1) and continuous.has_subtype(ogre, "Spirit")
    assert continuous.has_subtype(ogre, "Ogre") and ogre.counters.get("flying") == 1
    assert relic.zone == Zone.EXILE  # only creature cards return
    (event,) = [e for e in seen if e.data.get("instance_id") == ogre.instance_id]
    assert "creature" in event.data["object_types"]


def test_tesak_keeps_its_own_printed_unleash_choice():
    eng = engine()
    card = Card(id="te", name="Tesak, Judith's Hellhound", type_line="Legendary Creature — Elemental Dog",
                is_creature=True, power=3, toughness=3, keywords=["Unleash"],
                oracle_text="Unleash\nCreatures you control with +1/+1 counters on them have haste.")
    obj = put(eng, card, Zone.HAND)
    cast(eng, obj)
    assert eng.state.pending_choice["kind"] == "choose_enter_counter"
    eng.resolve_pending_choice("0")
    assert obj.counters.get("+1/+1") == 1
