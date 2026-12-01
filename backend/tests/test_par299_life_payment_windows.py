"""PAR-299 shape G: "If you cast a spell this way, pay life equal to its mana value rather than pay its mana cost"
on a temporary play window over exiled cards (RULE 118.9, the Bolas's Citadel payment generalised).

Inside Information, Xander's Pact, Nashi, Moon Sage's Scion.

Official rulings checked (understand-card ``rulings``): Inside Information (X is 0 when cast without paying its mana
cost; no other alternative cost may be combined, additional costs still paid; normal timing applies to the land and
spell plays), Xander's Pact (same, casualty is an additional cost still paid), Nashi (only the life payment is allowed,
mandatory additional costs still paid, X is 0, normal timing, a land is a normal land play).
Not modeled: optional additional costs on such a cast (kicker) and "can't lose life" (RULE 119.8, no static exists)."""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from tests.support.deck_batch import card, filler, game, main_phase
from tests.test_par137_impulse_draw import _card

RIDER = "if you cast a spell this way, pay life equal to its mana value rather than pay its mana cost"


@pytest.mark.parametrize("clause, types, tail", [
    (f"exile the top x cards of target opponent's library. you may play those cards this turn. {RIDER}",
     ["exile_top_of_library", "cast_window_exiled_pool"], {"same_turn_only": True, "life_payment": True}),
    (f"each opponent exiles the top card of their library. you may cast spells from among those cards this turn. "
     f"if you cast a spell this way, pay life equal to that spell's mana value rather than pay its mana cost",
     ["exile_top_of_library", "cast_window_exiled_pool"],
     {"only_spells": True, "same_turn_only": True, "life_payment": True}),
])
def test_window_parse(clause, types, tail):
    specs = match_clause(clause)
    assert [s.type for s in specs] == types and specs[1].params == tail


def test_nashi_pick_parse():
    [spec] = match_clause("exile the top card of each player's library. until end of turn, you may play 1 of those "
                          f"cards. {RIDER.replace('rather than pay', 'rather than paying')}")
    assert spec.type == "impulsive_draw"
    assert spec.params == {"count": 1, "same_turn_only": True, "choose_one": True, "each_player": True,
                           "life_payment": True}


@pytest.mark.parametrize("clause", [
    # a resolution-local offer has no per-card permission to carry the alternative cost
    f"exile the top card of target opponent's library. you may cast it. {RIDER}",
    # a different alternative cost / an unknown rider
    "exile the top card of target opponent's library. you may play it this turn. if you cast a spell this way, "
    "pay twice its mana value rather than pay its mana cost",
])
def test_outside_the_vocabulary_stays_unclaimed(clause):
    specs = match_clause(clause)
    assert not specs or all(s.params.get("life_payment") is None for s in specs)


def _inside_information(opponent_cards):
    engine = game()
    player = engine.state.player_by_id("p1")
    opponent = engine.state.player_by_id("p2")
    main_phase(engine)
    for name, type_line, mv in reversed(opponent_cards):
        filler(engine, name, type_line, player="p2", mv=mv, zone=Zone.LIBRARY,
               **({"power": 2, "toughness": 2} if "Creature" in type_line else {}))
    spell = card(engine, "Inside Information", zone=Zone.HAND)
    player.mana_pool.add_many({"B": 2, "C": len(opponent_cards)})
    engine.cast_spell(player, spell, x=len(opponent_cards), targets=[opponent])
    engine.resolve_until_stable()
    return engine, player, opponent


def test_exiled_spell_is_cast_for_life_equal_to_its_mana_value():
    engine, player, opponent = _inside_information([("Big Bear", "Creature — Bear", 3), ("Stray Wolf", "Creature — Wolf", 2)])
    bear = next(o for o in opponent.exile if o.name == "Big Bear")
    life = player.life
    assert engine.can_cast(player, bear)                  # no mana in the pool, life 20 covers the mana value
    engine.cast_spell(player, bear)
    engine.resolve_until_stable()
    assert bear.zone == Zone.BATTLEFIELD and player.life == life - 3 and player.mana_pool.total() == 0


def test_life_cannot_be_paid_beyond_the_life_total():
    engine, player, opponent = _inside_information([("Big Bear", "Creature — Bear", 3)])
    bear = next(o for o in opponent.exile if o.name == "Big Bear")
    player.life = 2                                       # RULE 119.4: a player can pay life only up to their total
    assert not engine.can_cast(player, bear)
    player.life = 3
    assert engine.can_cast(player, bear)


def test_the_window_lapses_with_the_turn_and_the_payment_with_it():
    engine, player, opponent = _inside_information([("Big Bear", "Creature — Bear", 3)])
    bear = next(o for o in opponent.exile if o.name == "Big Bear")
    assert bear.instance_id in engine.state.life_payment_permission
    engine._step_cleanup()
    assert bear.instance_id not in engine.state.life_payment_permission
    assert bear.instance_id not in engine.state.temp_play_permissions
    assert not engine.can_cast(player, bear)


def test_a_land_is_a_normal_land_play():
    engine, player, opponent = _inside_information([("Far Isle", "Land", 0)])
    isle = next(o for o in opponent.exile if o.name == "Far Isle")
    life = player.life
    engine.play_land(player, isle)
    assert isle.zone == Zone.BATTLEFIELD and player.life == life


def test_a_card_without_the_rider_still_costs_mana():
    engine, player, opponent = _inside_information([("Big Bear", "Creature — Bear", 3)])
    other = filler(engine, "Plain Bear", "Creature — Bear", mv=3, power=2, toughness=2, zone=Zone.EXILE)
    engine.rules._grant_temp_play_permission(other, player, "Elsewhere", True, None)
    assert not engine.can_cast(player, other)             # no mana, and no life payment on this permission
    player.mana_pool.add_many({"C": 3})
    assert engine.can_cast(player, other)


def test_an_x_spell_is_cast_with_x_zero_for_its_mana_value():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    fireball = card(engine, "Fireball", player="p2", zone=Zone.LIBRARY)   # {X}{R}: mana value 1 with X = 0
    spell = card(engine, "Inside Information", zone=Zone.HAND)
    player.mana_pool.add_many({"B": 2, "C": 1})
    engine.cast_spell(player, spell, x=1, targets=[engine.state.player_by_id("p2")])
    engine.resolve_until_stable()
    assert fireball.zone == Zone.EXILE
    life = player.life
    assert not engine.can_cast(player, fireball, x=1)
    engine.cast_spell(player, fireball, targets=[engine.state.player_by_id("p2")])
    engine.resolve_until_stable()
    assert player.life == life - 1


def test_xanders_pact_exiles_from_each_opponent_and_casts_spells_only():
    engine = game()
    player = engine.state.player_by_id("p1")
    opponent = engine.state.player_by_id("p2")
    main_phase(engine)
    filler(engine, "Big Bear", "Creature — Bear", player="p2", mv=3, power=2, toughness=2, zone=Zone.LIBRARY)
    pact = card(engine, "Xander's Pact", zone=Zone.HAND)
    player.mana_pool.add_many({"B": 2, "C": 4})
    engine.cast_spell(player, pact)
    engine.resolve_until_stable()
    bear = next(o for o in opponent.exile if o.name == "Big Bear")
    life = player.life
    engine.cast_spell(player, bear)
    engine.resolve_until_stable()
    assert bear.zone == Zone.BATTLEFIELD and player.life == life - 3


def test_nashi_pick_carries_the_life_payment_and_the_other_card_stays_exiled():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    mine = filler(engine, "My Bear", "Creature — Bear", mv=2, power=2, toughness=2, zone=Zone.LIBRARY)
    theirs = filler(engine, "Their Elk", "Creature — Elk", player="p2", mv=3, power=2, toughness=2, zone=Zone.LIBRARY)
    obj = GameObject(_card("Nashi Stand-in", cost="", cmc=0, oracle_text=(
        "exile the top card of each player's library. until end of turn, you may play 1 of those cards. "
        "if you cast a spell this way, pay life equal to its mana value rather than paying its mana cost.")),
        owner_id="p1", zone=Zone.HAND)
    bind_from_catalogue(obj)
    player.add_to_zone(obj, Zone.HAND)
    engine.rules.cast_spell(player, obj)
    engine.resolve_until_stable()
    pending = engine.state.pending_choice
    assert pending is not None
    engine.resolve_pending_choice(str(next(o["id"] for o in pending["options"] if "Their Elk" in str(o.get("label")))))
    assert theirs.instance_id in engine.state.temp_play_permissions
    assert mine.instance_id not in engine.state.temp_play_permissions
    life = player.life
    engine.cast_spell(player, theirs)
    engine.resolve_until_stable()
    assert theirs.zone == Zone.BATTLEFIELD and player.life == life - 3
    assert not engine.can_cast(player, mine)


# --- "You may pay {0} rather than pay the <kind> cost of the first <kind> ability you activate each turn" -------------
# Official rulings: Gavi, Nest Warden (cycling triggers still happen, only the first card cycled each turn is free);
# Kili / Bruenor Battlehammer (the equip cost is replaced, other costs and timing stay); New Perspectives (an
# alternative cost, only while seven or more cards are in hand). Not modeled: echo (Thick-Skinned Goblin), Forge Anew's
# instant-speed equip clause, Bruenor's anthem.

def test_gavi_makes_only_the_first_cycling_each_turn_free():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    card(engine, "Gavi, Nest Warden")
    first = card(engine, "Akroma's Vengeance", zone=Zone.HAND)         # cycling {3}
    second = card(engine, "Akroma's Vengeance", zone=Zone.HAND)
    engine.activate_ability(player, first, 0)
    engine.resolve_until_stable()
    assert first.zone == Zone.GRAVEYARD and player.mana_pool.total() == 0
    assert not any(a["type"] == "activate_ability" and a.get("instance_id") == second.instance_id
                   for a in engine.legal_actions(player))              # no mana for the printed {3}
    player.mana_pool.add("C", 3)
    engine.activate_ability(player, second, 0)
    engine.resolve_until_stable()
    assert second.zone == Zone.GRAVEYARD and player.mana_pool.total() == 0   # paid the printed cost


def test_gavi_does_not_make_an_opponents_cycling_free():
    engine = game()
    main_phase(engine)
    card(engine, "Gavi, Nest Warden", player="p2")
    mine = card(engine, "Akroma's Vengeance", zone=Zone.HAND)
    player = engine.state.player_by_id("p1")
    assert not any(a["type"] == "activate_ability" and a.get("instance_id") == mine.instance_id
                   for a in engine.legal_actions(player))


def test_new_perspectives_needs_seven_cards_in_hand():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    card(engine, "New Perspectives")
    spell = card(engine, "Akroma's Vengeance", zone=Zone.HAND)
    for i in range(5):
        filler(engine, f"Pad {i}", "Sorcery", zone=Zone.HAND)
    assert len(player.hand) == 6

    def offered():
        return any(a["type"] == "activate_ability" and a.get("instance_id") == spell.instance_id
                   for a in engine.legal_actions(player))

    assert not offered()                                  # six cards: the printed {3}
    filler(engine, "Pad 5", "Sorcery", zone=Zone.HAND)
    assert offered()                                      # seven cards: cycling costs {0}


def test_equip_discount_is_the_first_equip_each_turn_for_a_storied_player():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    card(engine, "Kíli the Resourceful")
    sword = card(engine, "Bonesplitter")                  # equip {1}
    body = filler(engine, "Body", power=1, toughness=1)
    equip_index = next(i for i, a in enumerate(sword.activated_abilities) if a.cost.attach_kind == "equip")

    def affordable():
        return engine.can_activate(player, sword, sword.activated_abilities[equip_index], 0, targets=[body])

    assert not affordable()                               # no enduring story yet: the printed {1}
    player.has_enduring_story = True
    assert affordable()                                   # {0}, and mana pool is empty
    engine.activate_ability(player, sword, equip_index, targets=[body])
    engine.resolve_until_stable()
    assert sword.attached_to == body.instance_id and player.mana_pool.total() == 0
    other = filler(engine, "Other", power=1, toughness=1)
    assert not engine.can_activate(player, sword, sword.activated_abilities[equip_index], 0, targets=[other])  # second equip: {1}


# --- Trap tallies (RULE 118.9 alternative costs gated on this turn's events) --------------------------------------------
# Rulings: Ravenous Trap counts cards (not tokens) put into one opponent's graveyard from anywhere, library included;
# Summoning Trap needs your creature spell countered by a spell or ability an opponent controlled (a "can't pay" tax
# or your own counterspell does not count). Cobra Trap (noncreature permanent destroyed) stays unclaimed: the DESTROY event
# carries no source controller.
from mtg_analyzer.models.game.events import EventType, GameEvent
from tests.test_par283_condition_vocabulary import _can_alt, _engine, _trap


def test_ravenous_trap_needs_three_cards_in_one_opponents_graveyard():
    eng, p1 = _engine()
    obj = _trap(eng, p1, "Ravenous Trap")
    for _ in range(6):
        filler(eng, "Pad", "Sorcery", player="p2", zone=Zone.LIBRARY)
    assert _can_alt(eng, p1, obj) is False
    eng.rules.mill(eng.state.player_by_id("p2"), 2)
    assert _can_alt(eng, p1, obj) is False
    eng.rules.mill(eng.state.player_by_id("p2"), 1)
    assert _can_alt(eng, p1, obj) is True


def test_ravenous_trap_ignores_cards_in_your_own_graveyard():
    eng, p1 = _engine()
    obj = _trap(eng, p1, "Ravenous Trap")
    for _ in range(4):
        filler(eng, "Pad", "Sorcery", zone=Zone.LIBRARY)
    eng.rules.mill(p1, 3)
    assert _can_alt(eng, p1, obj) is False


def test_summoning_trap_needs_your_creature_spell_countered_by_an_opponent():
    eng, p1 = _engine()
    obj = _trap(eng, p1, "Summoning Trap")
    kinds = {"spell_controller_id": "p1", "spell_types": ["creature"]}
    eng.state.fire_event(GameEvent(EventType.SPELL_COUNTERED, player_id="p1", **kinds))  # your own counterspell
    assert _can_alt(eng, p1, obj) is False
    eng.state.fire_event(GameEvent(EventType.SPELL_COUNTERED, player_id="p2", spell_controller_id="p1",
                                   spell_types=["instant"]))
    assert _can_alt(eng, p1, obj) is False                # not a creature spell
    eng.state.fire_event(GameEvent(EventType.SPELL_COUNTERED, player_id="p2", **kinds))
    assert _can_alt(eng, p1, obj) is True


# --- the Legate cycle: "If an opponent controls a <land type> and you control a <land type>, you may cast this spell
# without paying its mana cost." (RULE 118.9, 107.3b). Rulings: it is an alternative cost, so additional costs and
# cost increases still apply; the gate is checked as the spell is cast; "an opponent" is any one opponent.

@pytest.mark.parametrize("name, theirs, mine", [
    ("Massacre", "Plains", "Swamp"), ("Mogg Salvage", "Island", "Mountain"), ("Cho-Arrim Legate", "Swamp", "Plains"),
])
def test_legate_free_cast_needs_both_land_types(name, theirs, mine):
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    spell = card(engine, name, zone=Zone.HAND)
    assert not engine.can_cast(player, spell, alt_cost=True)
    card(engine, theirs, player="p2")
    assert not engine.can_cast(player, spell, alt_cost=True)           # only their half of the gate
    card(engine, mine)
    assert engine.can_cast(player, spell, alt_cost=True)
    assert player.mana_pool.total() == 0


def test_legate_gate_is_not_met_by_your_own_land_of_their_type():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    spell = card(engine, "Massacre", zone=Zone.HAND)
    card(engine, "Plains")                                # mine, not an opponent's
    card(engine, "Swamp")
    assert not engine.can_cast(player, spell, alt_cost=True)


def test_legate_with_its_gate_open_costs_no_mana_and_resolves():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    card(engine, "Plains", player="p2")
    card(engine, "Swamp")
    spell = card(engine, "Massacre", zone=Zone.HAND)
    engine.cast_spell(player, spell, alt_cost=True)
    engine.resolve_until_stable()
    assert spell.zone == Zone.GRAVEYARD and player.mana_pool.total() == 0


# --- "Exile the top X cards of <library>" fills the "exiled this way" pool (RULE 608.2c) -------------------------------
# Rulings: Culmination of Studies exiles all X cards before any listed action; a blue-and-red card counts for both lines;
# Oona's colour is chosen on resolution and its tokens enter under your control.

def _stock_library(engine, names, player="p1"):
    for name in names:
        card(engine, name, player=player, zone=Zone.LIBRARY)


def test_culmination_of_studies_counts_what_it_exiled_by_land_and_colour():
    engine = game()
    player, opponent = engine.state.player_by_id("p1"), engine.state.player_by_id("p2")
    main_phase(engine)
    _stock_library(engine, ["Forest", "Counterspell", "Lightning Bolt", "Island", "Opt", "Izzet Charm"])
    spell = card(engine, "Culmination of Studies", zone=Zone.HAND)
    player.mana_pool.add_many({"C": 6, "U": 1, "R": 1})
    hand, life = len(player.hand), opponent.life
    engine.cast_spell(player, spell, x=6)
    engine.resolve_until_stable()
    assert len(player.exile) == 6
    assert sum(1 for o in engine.state.battlefield if o.name == "Treasure") == 2          # Forest, Island
    assert len(player.hand) - hand == -1 + 3                                              # Counterspell, Opt, Izzet Charm
    assert life - opponent.life == 2                                                       # Lightning Bolt, Izzet Charm


def test_culmination_of_studies_with_x_zero_exiles_nothing_and_counts_nothing():
    engine = game()
    player, opponent = engine.state.player_by_id("p1"), engine.state.player_by_id("p2")
    main_phase(engine)
    _stock_library(engine, ["Forest", "Lightning Bolt"])
    spell = card(engine, "Culmination of Studies", zone=Zone.HAND)
    player.mana_pool.add_many({"U": 1, "R": 1})
    engine.cast_spell(player, spell, x=0)
    engine.resolve_until_stable()
    assert not player.exile and opponent.life == 20
    assert not any(o.name == "Treasure" for o in engine.state.battlefield)


def test_oona_makes_a_token_per_exiled_card_of_the_chosen_colour():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    oona = card(engine, "Oona, Queen of the Fae")
    _stock_library(engine, ["Forest", "Lightning Bolt", "Counterspell", "Opt"], player="p2")
    player.mana_pool.add_many({"B": 1, "C": 3})
    index = next(i for i, a in enumerate(oona.activated_abilities) if a.cost.mana.has_variable)
    engine.activate_ability(player, oona, index, x=3, targets=[engine.state.player_by_id("p2")])
    engine.resolve_until_stable()
    engine.resolve_pending_choice("U")                    # the colour is chosen on resolution
    engine.resolve_until_stable()
    assert len(engine.state.player_by_id("p2").exile) == 3
    tokens = [o for o in engine.state.battlefield if o.name == "Faerie Rogue" and o.controller_id == "p1"]
    assert len(tokens) == 2                                                                # Counterspell, Opt
