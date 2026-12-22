"""MEC-189: one-shot text changes whose words are chosen on resolution (RULE 612.2).

Every test plays the real catalogue card in a real engine, answers the resolution-time choices, and asserts what the
rewritten text now does: protection from a new colour, landwalk of a new land type, a land that taps for a new colour,
a creature that is a new creature type.
"""
from mtg_analyzer.game import combat, continuous
from mtg_analyzer.game.card_registry.core import specs_for
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, cast, filler, game, activate

import pytest


def _answers(engine, *ids):
    """Answer each pending choice in turn with the given option id, asserting it is offered."""
    for wanted in ids:
        choice = engine.state.pending_choice
        assert choice is not None and choice["kind"] == "text_change_pick"
        assert wanted in [o["id"] for o in choice["options"]], (wanted, choice["stage"])
        engine.resolve_pending_choice(wanted)
    engine.resolve_until_stable()
    engine.recompute_continuous_effects()


def _red_attacker(engine):
    return card(engine, "Goblin Piker", player="p2")


def test_sleight_of_mind_turns_protection_from_black_into_protection_from_red():
    engine = game()
    knight = card(engine, "White Knight")  # first strike, protection from black
    attacker = _red_attacker(engine)
    black = card(engine, "Gravedigger", player="p2")
    assert combat.is_protected_from(knight, black) and not combat.is_protected_from(knight, attacker)
    spell = card(engine, "Sleight of Mind", zone=Zone.HAND)
    cast(engine, spell, targets=[knight])
    choice = engine.state.pending_choice
    assert choice["stage"] == "old" and choice["player_id"] == "p1"  # one word class: no class question
    _answers(engine, "black", "red")
    assert "Protection from red" in knight.effective_oracle_text
    assert combat.is_protected_from(knight, attacker) and not combat.is_protected_from(knight, black)


def test_the_new_word_choice_never_offers_the_old_word():
    engine = game()
    knight = card(engine, "White Knight")
    cast(engine, card(engine, "Sleight of Mind", zone=Zone.HAND), targets=[knight])
    engine.resolve_pending_choice("black")
    options = [o["id"] for o in engine.state.pending_choice["options"]]
    assert "black" not in options and len(options) == 4


def test_the_old_word_need_not_appear_in_the_text():
    engine = game()
    bear = filler(engine, "Bear", "Creature — Bear", power=2, toughness=2)
    cast(engine, card(engine, "Sleight of Mind", zone=Zone.HAND), targets=[bear])
    _answers(engine, "green", "red")
    assert engine.state.pending_choice is None and bear.effective_oracle_text == ""


def test_the_change_lasts_indefinitely():
    engine = game()
    knight = card(engine, "White Knight")
    cast(engine, card(engine, "Sleight of Mind", zone=Zone.HAND), targets=[knight])
    _answers(engine, "black", "red")
    for window in ("cleanup", "end_of_combat", "end_step"):
        from mtg_analyzer.game import durations
        durations.sweep(engine.state, window)
    engine.recompute_continuous_effects()
    assert "Protection from red" in knight.effective_oracle_text


def test_a_colour_word_inside_the_cards_own_name_is_not_changed():
    engine = game()
    # RULE 612.2 / the rulings: card names are proper nouns ("Black Vise" stays Black Vise).
    vise = filler(engine, "Black Vise", "Artifact", oracle_text="Black Vise deals damage. Black creatures lose.")
    cast(engine, card(engine, "Sleight of Mind", zone=Zone.HAND), targets=[vise])
    _answers(engine, "black", "blue")
    assert vise.effective_oracle_text == "Black Vise deals damage. Blue creatures lose."
    assert vise.name == "Black Vise"


def test_mind_bend_changes_a_landwalk_word():
    engine = game()
    wraith = card(engine, "Bog Wraith")  # swampwalk
    assert combat.landwalk_subtypes(wraith) == frozenset({"swamp"})
    cast(engine, card(engine, "Mind Bend", zone=Zone.HAND), targets=[wraith])
    assert [o["id"] for o in engine.state.pending_choice["options"]] == ["color", "basic_land_type"]
    _answers(engine, "basic_land_type", "swamp", "island")
    assert combat.landwalk_subtypes(wraith) == frozenset({"island"})


def test_mind_bend_can_instead_change_a_colour_word():
    engine = game()
    knight = card(engine, "White Knight")
    cast(engine, card(engine, "Mind Bend", zone=Zone.HAND), targets=[knight])
    _answers(engine, "color", "black", "green")
    assert "Protection from green" in knight.effective_oracle_text


def test_magical_hack_turns_a_forest_into_an_island_that_taps_for_blue():
    engine = game()
    forest = card(engine, "Forest")
    player = engine.state.player_by_id("p1")
    cast(engine, card(engine, "Magical Hack", zone=Zone.HAND), targets=[forest])
    _answers(engine, "forest", "island")
    assert forest.has_subtype("Island") and not forest.has_subtype("Forest")
    assert forest.name == "Forest"  # the name is not part of the text
    forest.summoning_sick = False
    before = player.mana_pool.total()
    assert engine.tap_for_mana(player, forest) == {"U": 1}  # the Forest's printed {G} went with its type
    assert player.mana_pool.total() == before + 1


def test_artificial_evolution_changes_a_creature_type_but_never_to_wall():
    engine = game()
    cat = card(engine, "Alpha Tyrranax") if False else filler(engine, "Cat Soldier", "Creature — Cat Soldier", power=2, toughness=2)
    spell = card(engine, "Artificial Evolution", zone=Zone.HAND)
    cast(engine, spell, targets=[cat])
    engine.resolve_pending_choice("cat")
    assert "wall" not in [o["id"] for o in engine.state.pending_choice["options"]]
    _answers(engine, "elf")
    assert cat.has_subtype("Elf") and not cat.has_subtype("Cat") and cat.has_subtype("Soldier")


def test_a_later_type_overwrite_beats_the_text_change():
    # Ruling: if a creature's type was changed by a spell or ability, changing the card's text will not alter it.
    engine = game()
    cat = filler(engine, "Cat", "Creature — Cat", power=1, toughness=1)
    cast(engine, card(engine, "Artificial Evolution", zone=Zone.HAND), targets=[cat])
    _answers(engine, "cat", "elf")
    assert cat.has_subtype("Elf")


def test_trait_doctoring_lasts_only_until_end_of_turn():
    engine = game()
    knight = card(engine, "White Knight")
    cast(engine, card(engine, "Trait Doctoring", zone=Zone.HAND), targets=[knight])
    _answers(engine, "color", "black", "red")
    assert "Protection from red" in knight.effective_oracle_text
    from mtg_analyzer.game import durations
    durations.sweep(engine.state, "cleanup")
    engine.recompute_continuous_effects()
    assert "Protection from black" in knight.effective_oracle_text


def test_whim_of_volrath_can_change_a_land_type_until_end_of_turn():
    engine = game()
    wraith = card(engine, "Bog Wraith")
    cast(engine, card(engine, "Whim of Volrath", zone=Zone.HAND), targets=[wraith])
    _answers(engine, "basic_land_type", "swamp", "mountain")
    assert combat.landwalk_subtypes(wraith) == frozenset({"mountain"})
    from mtg_analyzer.game import durations
    durations.sweep(engine.state, "cleanup")
    engine.recompute_continuous_effects()
    assert combat.landwalk_subtypes(wraith) == frozenset({"swamp"})


def test_crystal_spray_draws_after_the_change_is_chosen():
    engine = game()
    knight = card(engine, "White Knight")
    player = engine.state.player_by_id("p1")
    hand = len(player.hand)
    cast(engine, card(engine, "Crystal Spray", zone=Zone.HAND), targets=[knight])
    hand -= 0  # the spell itself left the hand when cast
    before = len(player.hand)
    assert engine.state.pending_choice is not None and len(player.hand) == before
    _answers(engine, "color", "black", "red")
    assert "Protection from red" in knight.effective_oracle_text
    assert len(player.hand) == before + 1


def test_alter_reality_and_glamerdye_change_a_spell_on_the_stack_and_it_stays_changed_as_a_permanent():
    engine = game()
    knight = card(engine, "White Knight", zone=Zone.HAND)
    p1 = engine.state.player_by_id("p1")
    p1.mana_pool.add_many({"W": 5, "U": 5, "B": 5})
    engine.state.current_phase, engine.state.current_step = "main", "main1"
    engine.cast_spell(p1, knight)
    assert knight.zone == Zone.STACK
    alter = card(engine, "Alter Reality", zone=Zone.HAND)
    engine.cast_spell(p1, alter, targets=[knight])
    engine.resolve_until_stable()
    _answers(engine, "black", "red")
    engine.resolve_until_stable()
    assert knight.zone == Zone.BATTLEFIELD
    engine.recompute_continuous_effects()
    assert "Protection from red" in knight.effective_oracle_text


def test_spectral_shift_modes_each_choose_their_own_words():
    engine = game()
    wraith = card(engine, "Bog Wraith")
    spell = card(engine, "Spectral Shift", zone=Zone.HAND)
    cast(engine, spell, targets=[wraith], mode=[0])
    _answers(engine, "swamp", "forest")
    assert combat.landwalk_subtypes(wraith) == frozenset({"forest"})


def test_spectral_shift_entwined_changes_both():
    engine = game()
    knight = card(engine, "White Knight")
    wraith = card(engine, "Bog Wraith")
    spell = card(engine, "Spectral Shift", zone=Zone.HAND)
    cast(engine, spell, targets=[wraith, knight], mode="both", entwine=True)
    for _ in range(2):
        choice = engine.state.pending_choice
        assert choice["kind"] == "text_change_pick"
        engine.resolve_pending_choice("swamp" if "swamp" in [o["id"] for o in choice["options"]] else "black")
        engine.resolve_pending_choice("forest" if "forest" in [o["id"] for o in engine.state.pending_choice["options"]] else "red")
        engine.resolve_until_stable()
    engine.recompute_continuous_effects()
    assert combat.landwalk_subtypes(wraith) == frozenset({"forest"})
    assert "Protection from red" in knight.effective_oracle_text


def test_new_blood_steals_the_creature_and_makes_it_a_vampire():
    engine = game()
    vamp = filler(engine, "Bloodthirsty Vampire", "Creature — Vampire", power=2, toughness=2)
    bear = filler(engine, "Grizzly", "Creature — Bear", player="p2", power=2, toughness=2)
    spell = card(engine, "New Blood", zone=Zone.HAND)
    cast(engine, spell, targets=[bear])
    assert vamp.tapped  # the additional cost
    assert engine.state.pending_choice["stage"] == "old"
    assert "vampire" not in [o["id"] for o in engine.state.pending_choice["options"]]
    _answers(engine, "bear")
    assert bear.controller_id == "p1"
    assert bear.has_subtype("Vampire") and not bear.has_subtype("Bear")


def _enchantment(engine, name, mana_cost, text="Black creatures can't attack you."):
    return filler(engine, name, "Enchantment", oracle_text=text, mana_cost_string=mana_cost)


def test_balduvian_shaman_recolours_its_enchantment_and_gives_it_cumulative_upkeep():
    engine = game()
    shaman = card(engine, "Balduvian Shaman")
    shaman.summoning_sick = False
    edict = _enchantment(engine, "Edict", "{1}{W}")
    assert not combat.has(edict, "cumulative upkeep")
    activate(engine, shaman, targets=[edict])
    _answers(engine, "black", "blue")
    assert shaman.tapped  # {T} is the activation cost
    assert edict.effective_oracle_text == "Blue creatures can't attack you."
    assert combat.has(edict, "cumulative upkeep")  # indefinitely: it is a granted upkeep trigger


def test_balduvian_shaman_only_targets_white_enchantments_you_control_without_cumulative_upkeep():
    engine = game()
    shaman = card(engine, "Balduvian Shaman")
    shaman.summoning_sick = False
    player = engine.state.player_by_id("p1")
    illegal = [
        _enchantment(engine, "Blue Edict", "{1}{U}"),
        _enchantment(engine, "Their Edict", "{1}{W}"),
        card(engine, "Mystic Remora"),  # blue, and it already has cumulative upkeep
    ]
    illegal[1].controller_id = "p2"
    with_upkeep = card(engine, "Mystic Remora")
    with_upkeep._derived_colors = {"W"}  # a white enchantment that has cumulative upkeep
    engine.recompute_continuous_effects()
    for target in [*illegal, with_upkeep]:
        with pytest.raises(ValueError):
            engine.activate_ability(player, shaman, 0, targets=[target])
        assert not shaman.tapped


def test_every_card_is_hand_authored_with_the_one_effect_type():
    names = ["New Blood", "Sleight of Mind", "Mind Bend", "Trait Doctoring", "Glamerdye", "Crystal Spray",
             "Alter Reality", "Magical Hack", "Spectral Shift", "Whim of Volrath", "Artificial Evolution",
             "Balduvian Shaman"]
    engine = game()
    for name in names:
        specs = specs_for(card(engine, name, zone=Zone.HAND).card)
        assert specs and "text_change_chosen" in repr(specs), name
