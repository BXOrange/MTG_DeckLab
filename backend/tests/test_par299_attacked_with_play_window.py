"""PAR-299: "During any turn you attacked with <3 or more creatures | a token | ~>, you may play that card" on the
card exiled by the same ability (Boros Strike-Captain, Neyali, Goblin Researcher).

RULE 508.1a (attacked = declared as an attacker), RULE 400.7 (the exiled card keeps the permission after the attacker
leaves; "~" names the one object).  The permission has no clock: it works on every later turn on which the history
holds, and a land is still a normal land play and a spell keeps normal timing.

Official rulings checked (understand-card ``rulings``): Boros Strike-Captain (the three attackers need not attack the
same player; the card stays playable that turn whatever happens to the attackers; the permission continues on later
turns if you again attack with three or more creatures, even if the Captain left; costs and timing are normal),
Goblin Researcher (still playable once it left combat or the battlefield; two Researchers are independent; normal
timing, a land needs a land drop; casting it removes it from exile), Neyali (continues even if Neyali left or changed
controller; later turns need a token attack again; normal timing; cast once)."""

from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, filler, game, main_phase


def _next_turn(engine):
    engine.state.internal_turn.number += 1
    for obj in engine.state.battlefield:                      # combat is over and everything untapped
        obj.attacking, obj.tapped = False, False
    main_phase(engine)


def _exiled_top(engine, owner="p1", top="Grizzly Bears"):
    engine.state.player_by_id(owner).library.clear()
    obj = filler(engine, top, "Creature — Bear", player=owner, mv=0, power=2, toughness=2, zone=Zone.LIBRARY)
    return obj


def _attack(engine, attackers, player="p1"):
    engine.state.current_phase, engine.state.current_step = "combat", "declare_attackers"
    engine.declare_attackers(engine.state.player_by_id(player),
                             [{"attacker": a, "defender": engine.state.player_by_id("p2")} for a in attackers])
    engine._fire_player_attacked_events()                     # the batch heads (Battalion, "tokens you control attack")
    engine.resolve_until_stable()


def _bears(engine, n):
    return [filler(engine, f"Bear {i}", "Creature — Bear", power=2, toughness=2) for i in range(n)]


def test_strike_captain_needs_three_attackers_in_a_turn_and_keeps_the_card_across_turns():
    engine = game()
    captain = card(engine, "Boros Strike-Captain")
    bears = _bears(engine, 2)
    top = _exiled_top(engine)
    p1 = engine.state.player_by_id("p1")
    _attack(engine, [captain, *bears])
    assert top.zone == Zone.EXILE                              # the battalion trigger exiled it
    main_phase(engine)
    assert engine.can_cast(p1, top)                           # attacked with 3 creatures this turn
    _next_turn(engine)
    assert not engine.can_cast(p1, top)                       # a turn without the qualifying attack
    engine.state.current_phase, engine.state.current_step = "combat", "declare_attackers"
    engine.declare_attackers(p1, [{"attacker": bears[0], "defender": engine.state.player_by_id("p2")},
                                  {"attacker": bears[1], "defender": engine.state.player_by_id("p2")}])
    main_phase(engine)
    assert not engine.can_cast(p1, top)                       # two attackers are not enough
    engine.rules.destroy(captain)
    engine.resolve_until_stable()
    _next_turn(engine)
    more = _bears(engine, 1)
    _attack(engine, [*bears, *more])
    main_phase(engine)
    assert engine.can_cast(p1, top)                           # later turn, three attackers, the Captain is gone
    engine.cast_spell(p1, top)
    engine.resolve_until_stable()
    assert top.zone == Zone.BATTLEFIELD


def test_strike_captain_does_not_open_the_permission_for_the_opponent():
    engine = game()
    captain = card(engine, "Boros Strike-Captain")
    bears = _bears(engine, 2)
    top = _exiled_top(engine)
    _attack(engine, [captain, *bears])
    main_phase(engine)
    assert not engine.can_cast(engine.state.player_by_id("p2"), top)


def test_neyali_a_token_attack_opens_the_window_but_a_nontoken_does_not():
    engine = game()
    neyali = card(engine, "Neyali, Suns' Vanguard")
    top = _exiled_top(engine)
    p1 = engine.state.player_by_id("p1")
    token = filler(engine, "Soldier", "Token Creature — Soldier", power=1, toughness=1)
    token.is_token = True
    _attack(engine, [token])                                  # Neyali's trigger exiles the top card
    assert top.zone == Zone.EXILE
    main_phase(engine)
    assert engine.can_cast(p1, top)
    _next_turn(engine)
    assert not engine.can_cast(p1, top)
    _attack(engine, [neyali])                                 # a nontoken attacker does not count
    main_phase(engine)
    assert not engine.can_cast(p1, top)


def test_goblin_researcher_only_the_same_object_counts_and_a_land_is_a_land_play():
    engine = game()
    researcher = card(engine, "Goblin Researcher", zone=Zone.HAND)
    other = card(engine, "Goblin Researcher")
    p1 = engine.state.player_by_id("p1")
    p1.library.clear()
    land = filler(engine, "Far Isle", "Land", mv=0, zone=Zone.LIBRARY)
    main_phase(engine)
    p1.mana_pool.add_many({"R": 1, "C": 3})
    engine.cast_spell(p1, researcher)
    engine.resolve_until_stable()
    assert land.zone == Zone.EXILE
    main_phase(engine)
    assert not engine.can_play_land(p1, land)                 # it has not attacked
    _attack(engine, [other])                                  # a different Goblin Researcher attacking
    main_phase(engine)
    assert not engine.can_play_land(p1, land)                 # independent per object (ruling)
    researcher.summoning_sick = False
    _attack(engine, [researcher])
    main_phase(engine)
    assert engine.can_play_land(p1, land)
    engine.rules.destroy(researcher)                          # leaving the battlefield changes nothing this turn
    engine.resolve_until_stable()
    assert engine.can_play_land(p1, land)
    engine.play_land(p1, land)
    assert land.zone == Zone.BATTLEFIELD
