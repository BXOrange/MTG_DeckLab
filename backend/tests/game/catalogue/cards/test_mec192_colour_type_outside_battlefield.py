"""MEC-192: colour and type changes that reach spells and cards outside the battlefield, and every player's objects.

RULE 611.3c / 613.1d-e. Painter's Servant, Mycosynth Lattice, Encroaching Mycosynth, Biotransference and Ersatz Gnomes
run against the real engine and cached cards.
"""
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, card, cast, filler, game, main_phase


def _hand(engine, name, player="p1"):
    return card(engine, name, player, zone=Zone.HAND)


def _recompute(engine):
    engine.recompute_continuous_effects()


# -- Painter's Servant -------------------------------------------------------------------------------------------------


def _servant(engine, colour="U"):
    """The ``choose_color_on_enter`` pick is stamped directly (the tests care about what the static does with it)."""
    servant = card(engine, "Painter's Servant")
    servant.chosen_color = colour
    _recompute(engine)
    return servant


def test_painters_servant_adds_the_colour_to_every_object_in_every_zone():
    engine = game(players=2)
    bears = card(engine, "Grizzly Bears")                      # battlefield, green
    their_hand = _hand(engine, "Lightning Bolt", "p2")          # another player's card in hand, red
    my_grave = card(engine, "Grizzly Bears", zone=Zone.GRAVEYARD)
    their_library = engine.state.player_by_id("p2").library[0]  # a Forest
    _servant(engine)
    assert bears.colors == {"G", "U"}
    assert their_hand.colors == {"R", "U"}
    assert my_grave.colors == {"G", "U"}
    assert their_library.colors == {"U"}                        # colorless land: just the new colour (ruling 6)


def test_painters_servant_reaches_spells_and_the_colourless_permanents_stay_one_colour():
    engine = game(players=2)
    _servant(engine)
    golem = card(engine, "Sol Ring")
    assert golem.colors == {"U"}
    bolt = _hand(engine, "Lightning Bolt", "p2")
    main_phase(engine)
    p2 = engine.state.player_by_id("p2")
    engine.state.active_player_index = 1
    p2.mana_pool.add_many(RICH)
    engine.cast_spell(p2, bolt, targets=[engine.state.player_by_id("p1")])
    assert bolt.zone == Zone.STACK and bolt.colors == {"R", "U"}


def test_painters_servant_effect_ends_when_it_leaves_and_servants_are_cumulative():
    engine = game(players=2)
    bears = card(engine, "Grizzly Bears")
    hand_card = _hand(engine, "Lightning Bolt")
    servant = _servant(engine, "U")
    assert hand_card.colors == {"R", "U"}
    servant.zone = Zone.GRAVEYARD
    engine.state.battlefield.remove(servant)
    _recompute(engine)
    assert bears.colors == {"G"} and hand_card.colors == {"R"}      # RULE 613.6: nothing un-stamps itself
    two = _servant(engine, "U")
    other = _servant(engine, "B")
    assert bears.colors == {"G", "U", "B"} and two in engine.state.battlefield and other in engine.state.battlefield


# -- Mycosynth Lattice -------------------------------------------------------------------------------------------------


def test_mycosynth_lattice_colourless_everywhere_but_only_permanents_become_artifacts():
    engine = game(players=2)
    bears = card(engine, "Grizzly Bears")
    their_hand = _hand(engine, "Lightning Bolt", "p2")
    my_creature_card = _hand(engine, "Grizzly Bears")
    land = card(engine, "Forest")
    card(engine, "Mycosynth Lattice")
    assert bears.colors == set() and their_hand.colors == set() and my_creature_card.colors == set()
    assert land.is_artifact and bears.is_artifact                  # every permanent (ruling 2)
    assert not my_creature_card.is_artifact and not their_hand.is_artifact


def test_mycosynth_lattice_colourless_mana_pays_coloured_costs_for_every_player():
    engine = game(players=2)
    card(engine, "Mycosynth Lattice")
    for pid in ("p1", "p2"):
        bears = _hand(engine, "Grizzly Bears", pid)
        player = engine.state.player_by_id(pid)
        engine.state.active_player_index = 0 if pid == "p1" else 1
        main_phase(engine)
        player.mana_pool.add_many({"C": 2})
        engine.cast_spell(player, bears)
        assert bears.zone == Zone.STACK, pid                          # {1}{G} paid with colourless mana only
        engine.resolve_until_stable()
        assert bears.zone == Zone.BATTLEFIELD


# -- Encroaching Mycosynth ---------------------------------------------------------------------------------------------


def test_encroaching_mycosynth_marks_only_my_nonland_permanents_and_permanent_cards():
    engine = game(players=2)
    mine = card(engine, "Grizzly Bears")
    theirs = card(engine, "Grizzly Bears", "p2")
    land = card(engine, "Forest")
    hand_creature = _hand(engine, "Grizzly Bears")
    hand_land = _hand(engine, "Forest")
    hand_instant = _hand(engine, "Lightning Bolt")
    their_hand = _hand(engine, "Grizzly Bears", "p2")
    card(engine, "Encroaching Mycosynth")
    assert mine.is_artifact and not theirs.is_artifact and not land.is_artifact
    assert hand_creature.is_artifact and "artifact" in hand_creature.type_words
    assert not hand_land.is_artifact and not hand_instant.is_artifact and not their_hand.is_artifact


def test_encroaching_mycosynth_applies_to_my_permanent_spells_on_the_stack_and_ends_with_it():
    engine = game(players=2)
    gate = card(engine, "Encroaching Mycosynth")
    bears = _hand(engine, "Grizzly Bears")
    main_phase(engine)
    player = engine.state.player_by_id("p1")
    player.mana_pool.add_many(RICH)
    engine.cast_spell(player, bears)
    assert bears.zone == Zone.STACK and bears.is_artifact
    gate.zone = Zone.GRAVEYARD
    engine.state.battlefield.remove(gate)
    _recompute(engine)
    assert not bears.is_artifact


# -- Biotransference ---------------------------------------------------------------------------------------------------


def test_biotransference_artifacts_creatures_and_creature_cards_you_own():
    engine = game(players=2)
    mine = card(engine, "Grizzly Bears")
    theirs = card(engine, "Grizzly Bears", "p2")
    ring = card(engine, "Sol Ring")
    enchant = filler(engine, "Aura Rock", "Enchantment")
    hand_creature = _hand(engine, "Grizzly Bears")
    hand_instant = _hand(engine, "Lightning Bolt")
    card(engine, "Biotransference")
    assert mine.is_artifact and not theirs.is_artifact and ring.is_artifact and not enchant.is_artifact
    assert hand_creature.is_artifact and not hand_instant.is_artifact


def test_biotransference_trigger_fires_for_a_creature_spell_that_is_an_artifact():
    engine = game(players=2)
    card(engine, "Biotransference")
    bears = _hand(engine, "Grizzly Bears")
    cast(engine, bears)
    tokens = [o for o in engine.state.battlefield if o.name == "Necron Warrior"]
    assert len(tokens) == 1 and engine.state.player_by_id("p1").life == 19


# -- Ersatz Gnomes -----------------------------------------------------------------------------------------------------


def test_ersatz_gnomes_recolours_a_spell_and_the_permanent_it_becomes():
    engine = game(players=2)
    gnomes = card(engine, "Ersatz Gnomes")
    bears = _hand(engine, "Grizzly Bears", "p2")
    engine.state.active_player_index = 1
    main_phase(engine)
    p2 = engine.state.player_by_id("p2")
    p2.mana_pool.add_many(RICH)
    engine.cast_spell(p2, bears)
    assert bears.zone == Zone.STACK and bears.colors == {"G"}
    gnomes.summoning_sick = False
    engine.activate_ability(engine.state.player_by_id("p1"), gnomes, 0, targets=[bears])
    engine.rules.resolve_top_of_stack()                                # the Gnomes' ability
    assert bears.zone == Zone.STACK and bears.colors == set()
    engine.resolve_until_stable()
    assert bears.zone == Zone.BATTLEFIELD and bears.colors == set()   # ruling: stays colourless on the battlefield


def test_mycosynth_lattice_colourless_mana_pays_a_coloured_activation_for_every_player():
    engine = game(players=2)
    card(engine, "Mycosynth Lattice")
    dragon = card(engine, "Shivan Dragon", "p2")                    # "{R}: ~ gets +1/+0 until end of turn."
    before = dragon.power
    p2 = engine.state.player_by_id("p2")
    p2.mana_pool.add_many({"C": 1})
    main_phase(engine)
    engine.activate_ability(p2, dragon, 0)
    engine.resolve_until_stable()
    assert dragon.power == before + 1
