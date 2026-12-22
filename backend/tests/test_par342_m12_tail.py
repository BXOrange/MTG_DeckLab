"""PAR-342 milestone 12: the shared shapes left at v1215 -- commander deck-building exceptions, "the player with the most X gains
control of ~", protection from quantified colours, player hexproof / shroud with a span, a gated step skip and a total-mana-value
cap on a control-change target. Each card is the real cached card, bound and run on the engine.

RULE 100.2a / 903.5 (deck construction, no in-game effect), 107.1 (strictly most), 702.16 (protection), 702.11b / 702.18b (player
hexproof and shroud), 611.2b (until your next turn), 604.1 / 502.1 (a skipped step), 601.2c + 611.2b (a capped multi-target steal).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.services.card_database import CardDatabase
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle import MODELED, parse_oracle
from mtg_analyzer.config import DB_PATH
from tests.support.deck_batch import answer, card, cast, filler, game, step

ME, OPP = "p1", "p2"


def _printed(name):
    return CardDatabase(DB_PATH).get_card(name)


def _upkeep(eng, player=ME):
    step(eng, "upkeep", player)
    answer(eng)


# -- (d) "a deck with this commander can have ..." ------------------------------------------------------------------------


def test_deck_building_exceptions_are_claimed_without_a_runtime_ability():
    for name in ("Grizzlegom, Hurloon Hero", "Seluma, Light of Aysen", "Valko Indorian"):
        assert parse_oracle(_printed(name)).coverage == MODELED, name


def test_valko_indorian_still_grants_menace_and_lifelink_to_phyrexians_once_its_deck_line_is_claimed():
    eng = game()
    card(eng, "Valko Indorian")
    phyrexian = filler(eng, "Phyrexian Bear", "Creature — Phyrexian Bear", power=2, toughness=2)
    human = filler(eng, "Plain Human", "Creature — Human", power=2, toughness=2)
    eng.recompute_continuous_effects()
    assert combat.has(phyrexian, "menace") and combat.has(phyrexian, "lifelink")
    assert not combat.has(human, "menace")


# -- (e) "the player with the most X gains control of ~" ----------------------------------------------------------------


def _hand(eng, player, n):
    for i in range(n):
        filler(eng, f"Card {player}{i}", "Sorcery", player=player, zone=Zone.HAND)


def test_sokenzan_renegade_goes_to_the_player_with_strictly_the_most_cards_in_hand():
    eng = game()
    renegade = card(eng, "Sokenzan Renegade")
    _hand(eng, ME, 1)
    _hand(eng, OPP, 3)
    _upkeep(eng)
    assert renegade.controller_id == OPP  # RULE 107.1: the opponent has strictly more cards in hand


def test_sokenzan_renegade_stays_put_on_a_tie_and_when_its_controller_has_the_most():
    eng = game()
    renegade = card(eng, "Sokenzan Renegade")
    _hand(eng, ME, 2)
    _hand(eng, OPP, 2)
    _upkeep(eng)
    assert renegade.controller_id == ME  # a tie for the most: nobody has more than each other player
    _hand(eng, ME, 2)
    _upkeep(eng)
    assert renegade.controller_id == ME  # the controller already has the most: control does not move


def test_wild_mammoth_goes_to_the_player_controlling_the_most_creatures():
    eng = game()
    mammoth = card(eng, "Wild Mammoth")
    for i in range(3):
        filler(eng, f"Opp Bear {i}", "Creature — Bear", player=OPP, power=1, toughness=1)
    _upkeep(eng)
    assert mammoth.controller_id == OPP


def test_thoughtbound_primoc_counts_only_wizards():
    eng = game()
    primoc = card(eng, "Thoughtbound Primoc")
    for i in range(2):
        filler(eng, f"Opp Bear {i}", "Creature — Bear", player=OPP, power=1, toughness=1)
    _upkeep(eng)
    assert primoc.controller_id == ME  # more creatures is not enough: nobody has more Wizards (0 against 0)
    filler(eng, "Opp Wizard", "Creature — Human Wizard", player=OPP, power=1, toughness=1)
    _upkeep(eng)
    assert primoc.controller_id == OPP


# -- (f) protection from quantified colours -----------------------------------------------------------------------------


def test_empty_shrine_kannushi_has_protection_from_each_colour_among_its_controllers_permanents():
    eng = game()
    kannushi = card(eng, "Empty-Shrine Kannushi")
    eng.recompute_continuous_effects()
    before = set(kannushi._granted_protections)
    filler(eng, "Red Thing", "Creature — Goblin", power=1, toughness=1, mv=1, mana_cost_string="{R}")
    eng.recompute_continuous_effects()
    assert "R" in kannushi._granted_protections and "R" not in before
    filler(eng, "Enemy Blue Thing", "Creature — Merfolk", player=OPP, power=1, toughness=1, mv=1, mana_cost_string="{U}")
    eng.recompute_continuous_effects()
    assert "U" not in kannushi._granted_protections  # only permanents its controller controls count


def test_pledge_of_loyalty_gives_the_host_protection_from_those_colours_and_does_not_fall_off():
    eng = game()
    host = filler(eng, "Host", "Creature — Bear", power=2, toughness=2)
    filler(eng, "White Thing", "Creature — Soldier", power=1, toughness=1, mv=1, mana_cost_string="{W}")
    pledge = card(eng, "Pledge of Loyalty", zone=Zone.HAND)
    cast(eng, pledge, targets=[host])
    answer(eng)
    eng.recompute_continuous_effects()
    assert pledge.zone == Zone.BATTLEFIELD and pledge.attached_to == host.instance_id
    assert "W" in host._granted_protections


def test_earnest_fellowship_protects_each_creature_from_its_own_colours_only():
    eng = game()
    card(eng, "Earnest Fellowship")
    red = filler(eng, "Red One", "Creature — Goblin", power=1, toughness=1, mv=1, mana_cost_string="{R}")
    green_white = filler(eng, "GW One", "Creature — Elf", power=1, toughness=1, mv=2, mana_cost_string="{G}{W}")
    eng.recompute_continuous_effects()
    assert red._granted_protections >= {"R"} and "G" not in red._granted_protections
    assert green_white._granted_protections >= {"G", "W"} and "R" not in green_white._granted_protections


# -- (g) one new param each on an existing type ---------------------------------------------------------------------------


def test_gilded_light_gives_the_controller_shroud_until_end_of_turn():
    eng = game()
    spell = card(eng, "Gilded Light", zone=Zone.HAND)
    cast(eng, spell)
    assert continuous.player_has_shroud(eng.state, ME) and not continuous.player_has_hexproof(eng.state, ME)
    eng._step_cleanup()
    assert not continuous.player_has_shroud(eng.state, ME)


def test_blossoming_calm_hexproof_lasts_until_the_controllers_next_turn():
    eng = game()
    spell = card(eng, "Blossoming Calm", zone=Zone.HAND)
    cast(eng, spell)
    assert continuous.player_has_hexproof(eng.state, ME)
    eng._step_cleanup()
    assert continuous.player_has_hexproof(eng.state, ME)  # RULE 611.2b: not at end of the turn it was made
    eng.begin_turn()  # the opponent's turn begins: the grant lasts through it
    assert eng.state.active_player.id == OPP and continuous.player_has_hexproof(eng.state, ME)
    eng.begin_turn()  # the controller's next turn begins
    assert eng.state.active_player.id == ME and not continuous.player_has_hexproof(eng.state, ME)


def test_gibbering_descent_skips_its_controllers_upkeep_only_with_no_cards_in_hand():
    eng = game()
    card(eng, "Gibbering Descent")
    me = eng.state.player_by_id(ME)
    me.hand.clear()
    assert eng.rules.should_skip_step(me, "upkeep")
    filler(eng, "Held", "Sorcery", zone=Zone.HAND)
    assert not eng.rules.should_skip_step(me, "upkeep")


def test_the_super_hero_civil_war_chapter_one_takes_creatures_within_the_total_mana_value_cap():
    eng = game()
    small = filler(eng, "Small", "Creature — Bear", player=OPP, mv=2, power=1, toughness=1)
    medium = filler(eng, "Medium", "Creature — Bear", player=OPP, mv=4, power=1, toughness=1)
    big = filler(eng, "Big", "Creature — Bear", player=OPP, mv=5, power=1, toughness=1)
    saga = card(eng, "The Super Hero Civil War", zone=Zone.HAND)
    cast(eng, saga, targets=[small, medium])
    answer(eng)
    assert small.controller_id == ME and medium.controller_id == ME and big.controller_id == OPP
    assert saga.zone == Zone.BATTLEFIELD
