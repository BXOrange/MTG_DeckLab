"""PAR-299 shape B: "You may pay <cost> rather than pay the mana cost for <spells> you cast." (RULE 118.9)

Fist of Suns / Jodah / Leyline of Mutation, Rooftop Storm, Runeforge Champion, Kentaro, As Foretold, Darksteel Monolith,
Dragon's Smile, Tlincalli Hunter.

Official rulings checked (understand-card ``rulings``): Fist of Suns / Jodah / Leyline of Mutation (an alternative cost:
cannot combine with another one such as flashback, additional costs still paid, X is 0, "any color" mana permission
survives); Rooftop Storm (mandatory additional costs still paid, mana cost / value unchanged); Runeforge Champion
(alternative cost, timing unchanged); Kentaro (only while on the battlefield); As Foretold (X of the spell is 0, mana value
of the half being cast, one use per As Foretold); Darksteel Monolith (timing rules still apply, additional costs paid);
Tlincalli Hunter (grants no permission to cast from exile). Dragon's Smile has no rulings."""

from __future__ import annotations

import pytest

from mtg_analyzer.config import DB_PATH
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.catalogue.alt_cost_grant import parse_granted_alt_cast_cost, parse_granted_free_cast
from mtg_analyzer.services.card_database import CardDatabase
from tests.support.deck_batch import card, filler, game, main_phase

ALL_FIVE = {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}


@pytest.mark.parametrize("text, params", [
    ("you may pay {w}{u}{b}{r}{g} rather than pay the mana cost for spells you cast.", {"mana_cost": "{W}{U}{B}{R}{G}"}),
    ("you may pay {0} rather than pay the mana cost for zombie creature spells you cast.",
     {"zero_mana": True, "spell_criteria": {"all_types": ["zombie", "creature"]}}),
    ("you may pay {1} rather than pay the mana cost for rune spells you cast.",
     {"mana_cost": "{1}", "spell_criteria": {"type": "rune"}}),
    ("you may pay {x} rather than pay the mana cost for samurai spells you cast, where x is that spell's mana value.",
     {"mana_cost_is_mv": True, "spell_criteria": {"type": "samurai"}}),
    ("once each turn, you may pay {0} rather than pay the mana cost for a spell you cast with mana value x or less, "
     "where x is the number of time counters on ~.",
     {"zero_mana": True, "max_mana_value_counter": "time", "once_per_turn": True}),
    ("once during each of your turns, you may pay {0} rather than pay the mana cost for a spell you cast from exile.",
     {"zero_mana": True, "from_exile": True, "once_per_turn": True, "only_your_turn": True}),
])
def test_parse(text, params):
    [spec] = parse_granted_alt_cast_cost(text)
    assert spec.type == "granted_alt_cast_cost" and spec.params == params


@pytest.mark.parametrize("text", [
    "you may pay {x} rather than pay the mana cost for spells you cast.",
    "you may pay {2} rather than pay the mana cost for spells you cast from your graveyard.",
    "you may pay {1} rather than pay the mana cost for common spells you cast.",
])
def test_outside_the_vocabulary_stays_unclaimed(text):
    assert parse_granted_alt_cast_cost(text) is None


def _board(source="Fist of Suns"):
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    card(engine, source)
    return engine, player


def _hand(engine, name="Grizzly Bears"):
    return card(engine, name, zone=Zone.HAND)


def test_five_color_alternative_cost_is_paid_instead_of_the_mana_cost():
    engine, player = _board()
    spell = _hand(engine, "Serra Angel")                 # {3}{W}{W}
    assert not engine.can_cast(player, spell, alt_cost=True)
    player.mana_pool.add_many(ALL_FIVE)
    assert not engine.can_cast(player, spell)            # the printed cost is out of reach
    assert engine.can_cast(player, spell, alt_cost=True)
    engine.cast_spell(player, spell, alt_cost=True)
    engine.resolve_until_stable()
    assert spell.zone == Zone.BATTLEFIELD and player.mana_pool.total() == 0


def test_x_is_zero_under_an_alternative_cost_without_x():
    engine, player = _board()
    fireball = _hand(engine, "Fireball")                 # {X}{R}
    player.mana_pool.add_many(ALL_FIVE)
    assert not engine.can_cast(player, fireball, x=2, alt_cost=True)    # RULE 107.3b
    assert engine.can_cast(player, fireball, x=0, alt_cost=True)


def test_the_alternative_cost_cannot_combine_with_flashback():
    engine, player = _board()
    spell = card(engine, "Faithless Looting", zone=Zone.GRAVEYARD)      # flashback {2}{R}
    player.mana_pool.add_many(ALL_FIVE)
    assert engine.can_cast(player, spell)                # flashback itself is fine
    assert not engine.can_cast(player, spell, alt_cost=True)   # RULE 118.9a: one alternative cost per spell


def test_timing_restrictions_still_apply():
    engine, player = _board()
    spell = _hand(engine, "Serra Angel")
    player.mana_pool.add_many(ALL_FIVE)
    engine.state.current_step = "end"                    # a creature spell stays sorcery speed
    assert not engine.can_cast(player, spell, alt_cost=True)


def test_without_the_source_there_is_no_alternative():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    spell = _hand(engine)
    player.mana_pool.add_many(ALL_FIVE)
    assert not engine.can_cast(player, spell, alt_cost=True)


def test_cost_increases_still_apply_to_the_alternative_cost():
    engine, player = _board()                            # Fist of Suns
    card(engine, "Thalia, Guardian of Thraben")          # noncreature spells cost {1} more (RULE 601.2f)
    bolt = card(engine, "Lightning Bolt", zone=Zone.HAND)
    player.mana_pool.add_many(ALL_FIVE)
    assert not engine.can_cast(player, bolt, alt_cost=True)             # five-color cost plus the {1} tax
    player.mana_pool.add_many({"C": 1})
    assert engine.can_cast(player, bolt, alt_cost=True)
    engine.cast_spell(player, bolt, targets=[engine.state.player_by_id("p2")], alt_cost=True)
    assert player.mana_pool.total() == 0


def test_rooftop_storm_covers_only_zombie_creature_spells():
    engine, player = _board("Rooftop Storm")
    zombie = filler(engine, "Grave Zombie", "Creature — Zombie", mv=3, power=2, toughness=2, zone=Zone.HAND)
    human = filler(engine, "Plain Human", "Creature — Human", mv=3, power=2, toughness=2, zone=Zone.HAND)
    assert engine.can_cast(player, zombie, alt_cost=True)
    assert not engine.can_cast(player, human, alt_cost=True)
    engine.cast_spell(player, zombie, alt_cost=True)
    engine.resolve_until_stable()
    assert zombie.zone == Zone.BATTLEFIELD and player.mana_pool.total() == 0


def test_kentaro_pays_generic_mana_equal_to_the_mana_value():
    engine, player = _board("Kentaro, the Smiling Cat")
    samurai = filler(engine, "Test Samurai", "Creature — Human Samurai", mv=3, power=2, toughness=2, zone=Zone.HAND)
    player.mana_pool.add_many({"R": 2})
    assert not engine.can_cast(player, samurai, alt_cost=True)          # {3} generic, only two mana
    player.mana_pool.add_many({"G": 1})
    engine.cast_spell(player, samurai, alt_cost=True)
    engine.resolve_until_stable()
    assert samurai.zone == Zone.BATTLEFIELD and player.mana_pool.total() == 0


def test_darksteel_monolith_is_colorless_from_hand_once_per_turn_and_resets():
    engine, player = _board("Darksteel Monolith")
    first = filler(engine, "Colorless One", "Artifact Creature — Construct", mv=3, power=1, toughness=1, zone=Zone.HAND)
    second = filler(engine, "Colorless Two", "Artifact Creature — Construct", mv=3, power=1, toughness=1, zone=Zone.HAND)
    colored = card(engine, "Grizzly Bears", zone=Zone.HAND)
    assert not engine.can_cast(player, colored, alt_cost=True)          # not colorless
    engine.cast_spell(player, first, alt_cost=True)
    engine.resolve_until_stable()
    assert first.zone == Zone.BATTLEFIELD
    assert not engine.can_cast(player, second, alt_cost=True)           # once each turn
    engine.state.internal_turn.number += 1
    assert engine.can_cast(player, second, alt_cost=True)               # next turn
    exiled = filler(engine, "Exiled Colorless", "Artifact Creature — Construct", mv=3, zone=Zone.EXILE)
    assert not engine.can_cast(player, exiled, alt_cost=True)           # only spells cast from the hand


def test_two_sources_each_have_their_own_allowance():
    engine, player = _board("Darksteel Monolith")
    card(engine, "Darksteel Monolith")
    cards = [filler(engine, f"C{i}", "Artifact Creature — Construct", mv=2, power=1, toughness=1, zone=Zone.HAND)
             for i in range(3)]
    for spell in cards[:2]:
        assert engine.can_cast(player, spell, alt_cost=True)
        engine.cast_spell(player, spell, alt_cost=True)
        engine.resolve_until_stable()
    assert not engine.can_cast(player, cards[2], alt_cost=True)


def test_as_foretold_is_limited_by_its_time_counters():
    engine, player = _board("As Foretold")
    source = next(o for o in engine.state.battlefield if o.card.name == "As Foretold")
    cheap = filler(engine, "Cheap", "Instant", mv=1, zone=Zone.HAND)
    dear = filler(engine, "Dear", "Instant", mv=3, zone=Zone.HAND)
    assert not engine.can_cast(player, cheap, alt_cost=True)            # no time counters: mana value 1 > 0
    source.counters["time"] = 2
    assert engine.can_cast(player, cheap, alt_cost=True)
    assert not engine.can_cast(player, dear, alt_cost=True)             # 3 > 2


def test_dragons_smile_only_covers_exile_on_your_own_turn_and_a_new_object_is_fresh():
    engine, player = _board("Dragon's Smile")
    first = filler(engine, "Exiled A", "Instant", mv=2, zone=Zone.EXILE)
    second = filler(engine, "Exiled B", "Instant", mv=2, zone=Zone.EXILE)
    hand = filler(engine, "Handed", "Instant", mv=2, zone=Zone.HAND)
    engine.rules._grant_temp_play_permission(first, player, "test", False, None)
    engine.rules._grant_temp_play_permission(second, player, "test", False, None)
    assert not engine.can_cast(player, hand, alt_cost=True)             # not from exile
    engine.cast_spell(player, first, alt_cost=True)
    engine.resolve_until_stable()
    assert not engine.can_cast(player, second, alt_cost=True)
    source = next(o for o in engine.state.battlefield if o.card.name == "Dragon's Smile")
    engine.rules.exile(source)                                          # RULE 400.7: a new object, a new allowance
    engine.rules.return_from_graveyard(source, "battlefield")
    assert engine.can_cast(player, second, alt_cost=True)
    engine.state.active_player_index = 1        # "during each of YOUR turns"
    assert not engine.can_cast(player, second, alt_cost=True)


def test_additional_costs_are_still_paid():
    engine, player = _board()                            # Fist of Suns
    rites = card(engine, "Village Rites", zone=Zone.HAND)               # "as an additional cost, sacrifice a creature"
    player.mana_pool.add_many(ALL_FIVE)
    assert not engine.can_cast(player, rites, alt_cost=True)            # nothing to sacrifice
    victim = filler(engine, "Victim", power=2, toughness=2)
    engine.cast_spell(player, rites, alt_cost=True, sacrifice_choice=victim.instance_id)
    engine.resolve_until_stable()
    assert victim.zone == Zone.GRAVEYARD and player.mana_pool.total() == 0


# --- once during each of your turns: free casts from hand and graveyard casts (shape C) ---------------------------------
#
# Official rulings checked (understand-card ``rulings``): Vision (none listed); Zaffai (X is 0 under a free cast; no
# alternative cost on top of "without paying"; mandatory additional costs still paid); Maestros Ascendancy (an Adventure
# cast this way is exiled with the Adventure replacement -- not modelled here, see residue); Arcade Gannon (normal timing,
# costs paid; a cast through another permission does not use Gannon's turn allowance; a new Gannon has its own).

def test_free_cast_parse():
    [spec] = parse_granted_free_cast(
        "once during each of your turns, you may cast an instant or sorcery spell from your hand without paying its mana cost.")
    assert spec.type == "free_cast_permission"
    assert spec.params == {"once_per_turn": True, "from_hand": True, "only_your_turn": True,
                           "spell_criteria": {"type": ["instant", "sorcery"]}}


def test_zaffai_frees_one_instant_or_sorcery_from_hand_per_turn():
    engine, player = _board("Zaffai and the Tempests")
    bolt = card(engine, "Lightning Bolt", zone=Zone.HAND)
    again = card(engine, "Lightning Bolt", zone=Zone.HAND)
    bear = card(engine, "Grizzly Bears", zone=Zone.HAND)
    assert not engine.can_cast(player, bear, free=True)                 # a creature spell is outside the permission
    assert engine.can_cast(player, bolt, free=True)
    engine.cast_spell(player, bolt, free=True, targets=[engine.state.player_by_id("p2")])
    engine.resolve_until_stable()
    assert engine.state.player_by_id("p2").life == 17 and player.mana_pool.total() == 0
    assert not engine.can_cast(player, again, free=True)                # once each of your turns
    engine.state.internal_turn.number += 1
    assert engine.can_cast(player, again, free=True)                    # next turn
    engine.state.active_player_index = 1
    assert not engine.can_cast(player, again, free=True)                # never on an opponent's turn


def test_vision_covers_noncreature_or_robot_spells():
    engine, player = _board("Vision, Spectral Synthezoid")
    robot = filler(engine, "Robot Body", "Artifact Creature — Robot", mv=3, power=1, toughness=1, zone=Zone.HAND)
    bear = card(engine, "Grizzly Bears", zone=Zone.HAND)
    bolt = card(engine, "Lightning Bolt", zone=Zone.HAND)
    assert engine.can_cast(player, robot, free=True) and engine.can_cast(player, bolt, free=True)
    assert not engine.can_cast(player, bear, free=True)


def test_maestros_ascendancy_sacrifices_a_creature_and_exiles_the_spell():
    engine, player = _board("Maestros Ascendancy")
    bolt = card(engine, "Lightning Bolt", zone=Zone.GRAVEYARD)
    player.mana_pool.add_many({"R": 1})
    assert not engine.can_cast(player, bolt)                            # no creature to sacrifice (601.2b)
    victim = filler(engine, "Victim", power=1, toughness=1)
    assert engine.can_cast(player, bolt)
    engine.cast_spell(player, bolt, targets=[engine.state.player_by_id("p2")], graveyard_sacrifice_choice=victim.instance_id)
    engine.resolve_until_stable()
    assert victim.zone == Zone.GRAVEYARD and bolt.zone == Zone.EXILE    # exiled instead of the graveyard
    engine.state.active_player_index = 1
    other = card(engine, "Lightning Bolt", zone=Zone.GRAVEYARD)
    assert not engine.can_cast(player, other)                           # "during each of YOUR turns"


def test_arcade_gannon_caps_the_mana_value_at_its_quest_counters():
    engine, player = _board("Arcade Gannon")
    gannon = next(o for o in engine.state.battlefield if o.card.name == "Arcade Gannon")
    artifact = filler(engine, "Test Rod", "Artifact", mv=2, zone=Zone.GRAVEYARD)
    player.mana_pool.add_many({"C": 2})
    gannon.counters["quest"] = 1
    assert not engine.can_cast(player, artifact)
    gannon.counters["quest"] = 2
    assert engine.can_cast(player, artifact)
    land_free = filler(engine, "Test Bear", "Creature — Bear", mv=1, power=1, toughness=1, zone=Zone.GRAVEYARD)
    assert not engine.can_cast(player, land_free)                       # a plain creature is neither artifact nor Human


# --- shape F: the Shoal cycle ("exile a <color> card with mana value X from your hand rather than pay this spell's mana
# cost"). Official rulings checked: Nourishing Shoal (a hand card with {X} counts X as 0; the chosen X counts toward the
# spell's mana value even under an alternative cost); Blazing and Sickening Shoal list none.

def _shoal_board(shoal_name="Blazing Shoal", pitched_name="Hill Giant"):
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    shoal = card(engine, shoal_name, zone=Zone.HAND)
    pitched = card(engine, pitched_name, zone=Zone.HAND)         # Hill Giant: a red card with mana value 4
    return engine, player, shoal, pitched


def test_blazing_shoal_x_is_the_exiled_cards_mana_value():
    engine, player, shoal, pitched = _shoal_board()
    target = card(engine, "Grizzly Bears")
    assert engine.can_cast(player, shoal, alt_cost=True)
    engine.cast_spell(player, shoal, alt_cost=True, targets=[target])
    engine.resolve_until_stable()
    assert pitched.zone == Zone.EXILE and player.mana_pool.total() == 0
    assert target.power == 2 + 4                        # RULE 107.3: X = 4, the pitched card's mana value


def test_shoal_needs_a_card_of_its_color_to_pitch():
    engine, player, shoal, pitched = _shoal_board("Sickening Shoal")   # black Shoal, only a red card to pitch
    assert not engine.can_cast(player, shoal, alt_cost=True)
    card(engine, "Gray Merchant of Asphodel", zone=Zone.HAND)
    assert engine.can_cast(player, shoal, alt_cost=True)


# --- shape F singles: Hand of Emrakul (sacrifice four Eldrazi Spawn), Zahid (pay {3}{U} and tap an untapped artifact).
# Official rulings checked: see the module docstring's alternative-cost rulings (RULE 118.9a: one alternative cost, all
# additional costs and increases still apply); neither card lists a narrower ruling beyond that.

def test_hand_of_emrakul_sacrifices_four_eldrazi_spawn():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    hand = card(engine, "Hand of Emrakul", zone=Zone.HAND)
    spawn = [filler(engine, f"Spawn{i}", "Creature — Eldrazi Spawn", power=0, toughness=1) for i in range(3)]
    assert not engine.can_cast(player, hand, alt_cost=True)             # only three Spawn
    spawn.append(filler(engine, "Spawn3", "Creature — Eldrazi Spawn", power=0, toughness=1))
    assert engine.can_cast(player, hand, alt_cost=True)
    engine.cast_spell(player, hand, alt_cost=True)
    engine.resolve_until_stable()
    assert hand.zone == Zone.BATTLEFIELD and all(s.zone == Zone.GRAVEYARD for s in spawn)


def test_zahid_pays_mana_and_taps_an_artifact():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    zahid = card(engine, "Zahid, Djinn of the Lamp", zone=Zone.HAND)
    player.mana_pool.add_many({"U": 1, "C": 3})
    assert not engine.can_cast(player, zahid, alt_cost=True)            # no untapped artifact
    rod = filler(engine, "Rod", "Artifact", mv=1)
    assert engine.can_cast(player, zahid, alt_cost=True)
    engine.cast_spell(player, zahid, alt_cost=True)
    engine.resolve_until_stable()
    assert zahid.zone == Zone.BATTLEFIELD and rod.tapped and player.mana_pool.total() == 0
