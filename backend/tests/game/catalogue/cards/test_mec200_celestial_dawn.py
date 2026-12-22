"""MEC-200: Celestial Dawn and the RULE 609.4b player-wide mana-spend restriction, against the real engine."""
import pytest

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.models.mana.mana_cost import ManaCost
from tests.support.deck_batch import card, cast, activate, filler, game, main_phase


def _dawn_game():
    engine = game(players=2)
    card(engine, "Celestial Dawn")
    return engine, engine.state.player_by_id("p1"), engine.state.player_by_id("p2")


def _can(player, cost, **mana):
    player.mana_pool.pool = {t: 0 for t in player.mana_pool.pool}
    player.mana_pool.add_many(mana)
    return player.mana_pool.can_pay(ManaCost.parse(cost), life_available=player.life)


def test_type_and_colour_clauses_cover_lands_permanents_and_cards_you_own():
    engine, p1, _ = _dawn_game()
    land = card(engine, "Forest")
    bears = card(engine, "Grizzly Bears")
    in_hand = card(engine, "Grizzly Bears", zone=Zone.HAND)
    instant = card(engine, "Lightning Bolt", zone=Zone.HAND)     # nonland card: white too
    land_card = card(engine, "Forest", zone=Zone.HAND)
    theirs = card(engine, "Grizzly Bears", "p2", zone=Zone.HAND)
    engine.recompute_continuous_effects()
    assert land.has_subtype("Plains") and not land.has_subtype("Forest")
    assert bears.colors == {"W"} and in_hand.colors == {"W"}
    assert instant.colors == {"W"} and theirs.colors == {"G"}
    assert land_card.colors == set() and not land_card.has_subtype("Plains")   # rulings 3 and 8


def test_white_pays_any_colored_pip_and_other_mana_only_generic_or_colorless():
    engine, p1, p2 = _dawn_game()
    assert _can(p1, "{R}", W=1)                      # white as any color
    assert not _can(p1, "{R}", R=1)                  # red only as colorless
    assert not _can(p1, "{U}{U}", W=1, U=2)          # only one white
    assert _can(p1, "{U}{1}", W=1, U=1)              # white pays the pip, blue the generic
    assert _can(p1, "{2}", R=1, G=1)                 # other mana pays generic
    assert _can(p1, "{C}", G=1)                      # ... and {C}: spent as colorless
    assert not _can(p1, "{C}", W=1)                  # white is "any color", not colorless
    assert not _can(p1, "{W}", C=1)                  # colorless never pays a colored pip
    assert _can(p1, "{R/G}{R/G}", W=2) and not _can(p1, "{R/G}", G=1)   # hybrid
    assert _can(p1, "{U/P}", G=1) and _can(p1, "{R}{U/P}", W=1) and not _can(p1, "{R}{R}", W=1, G=1)  # Phyrexian pays 2 life
    assert _can(p1, "{X}{R}".replace("{X}", "{3}"), W=1, G=3)           # a colored pip plus the rest as generic
    assert _can(p2, "{R}", R=1)                      # the opponent is unrestricted


def test_the_restriction_ends_when_dawn_leaves():
    engine, p1, _ = _dawn_game()
    assert not _can(p1, "{R}", R=1)
    dawn = next(o for o in engine.state.battlefield if o.name == "Celestial Dawn")
    engine.state.battlefield.remove(dawn)
    engine.recompute_continuous_effects()
    assert _can(p1, "{R}", R=1)


def test_casting_honours_the_restriction_including_x_and_additional_costs():
    engine, p1, _ = _dawn_game()
    main_phase(engine)
    bolt = card(engine, "Lightning Bolt", zone=Zone.HAND)
    p1.mana_pool.add_many({"R": 3})
    assert not engine.can_cast(p1, bolt)             # red alone is colorless only
    p1.mana_pool.add_many({"W": 1})
    assert engine.can_cast(p1, bolt)
    fireball = card(engine, "Fireball", zone=Zone.HAND)
    p1.mana_pool.pool = {t: 0 for t in p1.mana_pool.pool}
    p1.mana_pool.add_many({"W": 1, "G": 3})
    assert engine.can_cast(p1, fireball, x=3)        # {R} from white, X=3 from green
    p1.mana_pool.pool = {t: 0 for t in p1.mana_pool.pool}
    p1.mana_pool.add_many({"G": 4})
    assert not engine.can_cast(p1, fireball, x=3)


def test_cast_pays_the_pip_with_white_and_keeps_the_rest():
    engine, p1, _ = _dawn_game()
    bolt = card(engine, "Lightning Bolt", zone=Zone.HAND)
    p1.mana_pool.pool = {t: 0 for t in p1.mana_pool.pool}
    main_phase(engine)
    p1.mana_pool.add_many({"W": 1, "R": 1})
    engine.cast_spell(p1, bolt, targets=[engine.state.player_by_id("p2")])
    assert bolt.zone == Zone.STACK
    assert p1.mana_pool.pool["R"] == 1 and p1.mana_pool.pool["W"] == 0


def test_activation_cost_honours_the_restriction():
    engine, p1, _ = _dawn_game()
    dragon = card(engine, "Shivan Dragon")           # {R}: +1/+0 until end of turn
    main_phase(engine)
    p1.mana_pool.pool = {t: 0 for t in p1.mana_pool.pool}
    p1.mana_pool.add_many({"R": 2})
    with pytest.raises(Exception):
        engine.activate_ability(p1, dragon, 0)
    p1.mana_pool.add_many({"W": 1})
    engine.activate_ability(p1, dragon, 0)
    assert p1.mana_pool.pool["W"] == 0 and p1.mana_pool.pool["R"] == 2


def test_auto_tap_planning_taps_the_white_source_for_a_colored_pip():
    from mtg_analyzer.game.mana_potential import find_tap_plan
    engine, p1, _ = _dawn_game()
    main_phase(engine)
    card(engine, "Forest")                           # a Plains now: taps for {W}
    card(engine, "Mountain")                         # a Plains too under Dawn
    assert find_tap_plan(engine, p1, ManaCost.parse("{R}{G}")) is not None   # two white mana pay both pips
    assert find_tap_plan(engine, p1, ManaCost.parse("{R}{G}{U}")) is None    # only two sources
    assert find_tap_plan(engine, p1, ManaCost.parse("{C}")) is None          # white is not colorless


def test_spells_you_control_are_white_by_control_not_ownership():
    engine, p1, p2 = _dawn_game()
    mine = card(engine, "Lightning Bolt", zone=Zone.HAND)
    main_phase(engine)
    p1.mana_pool.add_many({"W": 1})
    engine.cast_spell(p1, mine, targets=[p2])
    assert mine.zone == Zone.STACK and mine.colors == {"W"}
    # A spell an opponent controls (even one p1 owns) is not affected; one p1 controls but doesn't own is.
    theirs = card(engine, "Lightning Bolt", "p2", zone=Zone.HAND)
    p2.mana_pool.add_many({"R": 1})
    engine.state.active_player_index = 1
    engine.cast_spell(p2, theirs, targets=[p1])
    assert theirs.zone == Zone.STACK and theirs.colors == {"R"}
    theirs.controller_id = "p1"
    for item in engine.state.stack:
        if item.obj is theirs:
            item.controller_id = "p1"
    engine.recompute_continuous_effects()
    assert theirs.colors == {"W"}


def test_nonwhite_mana_already_in_the_pool_when_dawn_enters_pays_only_the_colorless_part():
    engine = game(players=2)
    p1 = engine.state.player_by_id("p1")
    p1.mana_pool.add_many({"R": 2, "W": 1})
    assert p1.mana_pool.can_pay(ManaCost.parse("{R}{R}"), life_available=20)
    card(engine, "Celestial Dawn")
    assert not p1.mana_pool.can_pay(ManaCost.parse("{R}{R}"), life_available=20)   # only one white
    assert p1.mana_pool.can_pay(ManaCost.parse("{R}{1}"), life_available=20)       # R from W, generic from R
