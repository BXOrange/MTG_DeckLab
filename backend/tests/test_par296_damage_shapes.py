"""PAR-296: damage-shape clauses closed from the `P2 Schaden` package.

Each shape: parser recognition (params), then the real card text through parse -> bind -> cast -> resolve, with an
in-scope and an out-of-scope case.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.mana.mana_cost import ManaCost
from mtg_analyzer.parser.oracle.gate import MODELED, parse_oracle
from mtg_analyzer.parser.oracle.segmenter import parse_effect_body
from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH


def _card(name: str):
    if not DEFAULT_DB_PATH.exists():
        pytest.skip("card cache not present in this environment")
    card = CardDatabase(DEFAULT_DB_PATH).get_card(name)
    if card is None:
        pytest.skip(f"{name!r} not present in the local card cache")
    return card


def _creature(name: str, power: int, toughness: int) -> Card:
    return Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=power, toughness=toughness)


def _filler() -> Card:
    return Card(id="f", name="f", type_line="Instant", mana_cost_string="{0}",
                converted_mana_cost=ManaCost.parse("{0}").converted_mana_cost, is_instant=True)


def _engine():
    eng = GameEngine.new_game(
        [("p1", "Alice", [_filler()] * 5), ("p2", "Bob", [_filler()] * 5)], starting_hand=0)
    eng.state.current_step = "main1"  # sorcery-speed casts need a main phase
    return eng, eng.state.player_by_id("p1"), eng.state.player_by_id("p2")


def _put(eng, card: Card, owner: str) -> GameObject:
    obj = GameObject(card, owner_id=owner, zone=Zone.BATTLEFIELD)
    eng.state.add_to_battlefield(obj)
    return obj


def _hand(eng, player, card) -> GameObject:
    obj = GameObject(card, owner_id=player.id, zone=Zone.HAND)
    bind_from_catalogue(obj)
    player.hand.append(obj)
    return obj


def _resolve(eng, player, obj, targets, mana, x=0):
    player.mana_pool.add_many(mana)
    eng.cast_spell(player, obj, targets=targets, x=x)
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()


# --- bare "each of N targets" (any target) -----------------------------------------------------------------------


def test_each_of_n_any_targets_params():
    (spec,) = parse_effect_body("~ deals 2 damage to each of 2 targets")
    assert spec.type == "damage"
    assert spec.params == {"amount": 2, "target_kind": "any", "count": 2}
    (spec,) = parse_effect_body("~ deals 6 damage to each of up to 6 targets")
    assert spec.params == {"amount": 6, "target_kind": "any", "count": 6, "optional": True}


def test_each_of_x_any_targets_params():
    (spec,) = parse_effect_body("~ deals x damage to each of x targets")
    assert spec.params["amount"] == "x"
    assert spec.params["count_selector"] == "source_x_paid"
    (spec,) = parse_effect_body("~ deals 5 times x damage to each of up to x targets")
    assert spec.params["amount"] == "x" and spec.params["x_multiplier"] == 5


def test_each_of_any_targets_stays_closed_for_degenerate_shapes():
    # "each of 1 targets" is not a printed shape; "N times 3" is not a legal multiplier.
    assert parse_effect_body("~ deals 2 damage to each of 1 targets") is None
    assert parse_effect_body("~ deals 5 times 3 damage to each of 2 targets") is None


def test_furious_reprisal_hits_a_player_and_a_creature_for_the_full_amount():
    card = _card("Furious Reprisal")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    bear = _put(eng, _creature("Bear", 2, 2), "p2")
    obj = _hand(eng, p1, card)
    life = p2.life
    _resolve(eng, p1, obj, [p2, bear], {"R": 1, "C": 3})
    assert p2.life == life - 2  # full amount to each target (RULE 601.2d), not divided
    assert bear not in eng.state.battlefield


def test_crackle_with_power_multiplies_x_for_each_target():
    card = _card("Crackle with Power")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    obj = _hand(eng, p1, card)
    life = p2.life
    _resolve(eng, p1, obj, [p2], {"R": 2, "C": 9}, x=1)
    assert p2.life == life - 5  # five times X=1


def test_fall_of_the_titans_x_to_each_of_up_to_two_targets():
    card = _card("Fall of the Titans")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    bear = _put(eng, _creature("Bear", 2, 2), "p2")
    obj = _hand(eng, p1, card)
    life = p2.life
    _resolve(eng, p1, obj, [p2, bear], {"R": 1, "C": 6}, x=3)
    assert p2.life == life - 3 and bear not in eng.state.battlefield
    # "up to two": a single chosen target is a legal cast and only that target is hit.
    eng2, q1, q2 = _engine()
    obj2 = _hand(eng2, q1, card)
    life2 = q2.life
    _resolve(eng2, q1, obj2, [q2], {"R": 1, "C": 4}, x=2)
    assert q2.life == life2 - 2


# --- "deals damage equal to twice its power" ----------------------------------------------------------------------


def test_twice_its_power_params():
    (spec,) = parse_effect_body(
        "target creature you control deals damage equal to twice its power to target creature you don't control")
    assert spec.type == "damage_equal_to_power"
    assert spec.params["amount_multiplier"] == 2 and "characteristic" not in spec.params
    (plain,) = parse_effect_body(
        "target creature you control deals damage equal to its power to target creature you don't control")
    assert "amount_multiplier" not in plain.params  # the printed single-power clause is unchanged


def test_thing_swing_deals_double_the_dealers_power_and_only_the_dealer_deals_it():
    card = _card("Thing Swing")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 2, 2), "p1")
    theirs = _put(eng, _creature("Theirs", 1, 4), "p2")
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [mine, theirs], {"G": 1, "C": 3})
    assert theirs not in eng.state.battlefield  # 2 power -> 4 damage kills a 1/4
    assert mine in eng.state.battlefield and (mine.damage_marked or 0) == 0  # one-sided, unlike a fight


def test_punishing_punch_with_a_zero_power_dealer_deals_nothing():
    card = _card("Punishing Punch")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Wall", 0, 4), "p1")
    theirs = _put(eng, _creature("Theirs", 1, 1), "p2")
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [mine, theirs], {"G": 1, "C": 2})
    assert theirs in eng.state.battlefield  # twice 0 is 0


# --- "N damage to <X> and M damage to you / its controller" ----------------------------------------------------------


def test_compound_damage_params():
    first, second = parse_effect_body("~ deals 4 damage to any target and 2 damage to you")
    assert first.params == {"amount": 4, "target_kind": "any"}
    assert second.params == {"amount": 2, "selector": "controller"}  # untargeted: only the first half announces a target
    first, second = parse_effect_body("~ deals 1 damage to target creature and 1 damage to its controller")
    assert first.params["target_kind"] == "creature"
    assert second.params == {"amount": 1, "recipient_subject": "previous_subject_controller"}


def test_compound_damage_refuses_a_second_half_with_no_creature_to_name():
    # "its controller" needs a creature the first packet hit; a player target has no such controller.
    assert parse_effect_body("~ deals 1 damage to target player and 1 damage to its controller") is None


def test_neonate_rush_hits_the_creature_and_its_controller():
    card = _card("Neonate's Rush")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    bear = _put(eng, _creature("Bear", 2, 3), "p2")
    obj = _hand(eng, p1, card)
    life = p2.life
    own_life = p1.life
    _resolve(eng, p1, obj, [bear], {"R": 1, "C": 2})
    assert (bear.damage_marked or 0) == 1 or bear not in eng.state.battlefield
    assert p2.life == life - 1  # the creature's controller, not the caster
    assert p1.life == own_life


def test_char_dog_style_self_damage_hits_the_controller_of_the_source():
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause

    eng, p1, p2 = _engine()
    dog = _put(eng, _creature("Dog", 4, 4), "p1")
    effects = build_effects(match_clause("~ deals 4 damage to any target and 2 damage to you"), source=dog)
    context = GameContext(eng.state, eng.rules)
    effects[0].apply(context, [p2])
    effects[1].apply(context, [])
    assert p2.life == 40 - 4 and p1.life == 40 - 2


# --- "each A and each B" mass damage ------------------------------------------------------------------------------


def test_mass_damage_union_params():
    (spec,) = parse_effect_body("~ deals 5 damage to each creature and each non-bolas planeswalker")
    assert spec.params["group"]["filter"] == {
        "any_of": [{"card_type": "creature"}, {"without_subtype": "bolas", "card_type": "planeswalker"}]}
    assert spec.params["amount"] == 5
    # A side the noun-phrase grammar cannot read keeps the whole clause unclaimed.
    assert parse_effect_body("~ deals 5 damage to each creature and each gizmo") is None


def test_mass_damage_union_hits_creatures_and_planeswalkers_but_nothing_else():
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause

    eng, p1, p2 = _engine()
    bear = _put(eng, _creature("Bear", 2, 9), "p2")
    walker = _put(eng, Card(id="pw", name="Walker", type_line="Legendary Planeswalker — Test", loyalty=5), "p2")
    walker.counters["loyalty"] = 5
    rock = _put(eng, Card(id="rock", name="Rock", type_line="Artifact"), "p2")
    src = _put(eng, _creature("Src", 1, 9), "p1")
    (effect,) = build_effects(match_clause("~ deals 3 damage to each creature and each planeswalker"), source=src)
    effect.apply(GameContext(eng.state, eng.rules), [])
    assert bear.damage_marked == 3 and src.damage_marked == 3
    assert walker.counters.get("loyalty") == 2
    assert not getattr(rock, "damage_marked", 0)


# --- an Aura's own damage to its host / the host's controller ---------------------------------------------------------


def _aura_damage(clause: str, host_owner: str = "p2"):
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause

    eng, p1, p2 = _engine()
    host = _put(eng, _creature("Host", 1, 5), host_owner)
    aura = _put(eng, Card(id="aura", name="Aura", type_line="Enchantment — Aura"), "p1")
    aura.attached_to = host.instance_id
    (effect,) = build_effects(match_clause(clause), source=aura)
    effect.apply(GameContext(eng.state, eng.rules), [])
    return eng, p1, p2, host, aura


def test_aura_damage_to_enchanted_creature_params():
    (spec,) = parse_effect_body("it deals 2 damage to enchanted creature")
    assert spec.params == {"amount": 2, "recipient_subject": "attached_permanent_object"}
    (spec,) = parse_effect_body("~ deals 2 damage to enchanted artifact's controller")
    assert spec.params == {"amount": 2, "recipient_subject": "attached_permanent_controller"}


def test_aura_damages_its_host_not_the_auras_controller():
    eng, p1, p2, host, aura = _aura_damage("it deals 2 damage to enchanted creature")
    assert host.damage_marked == 2 and p1.life == 40 and p2.life == 40


def test_aura_damages_the_hosts_controller_not_its_own():
    eng, p1, p2, host, aura = _aura_damage("~ deals 2 damage to enchanted creature's controller")
    assert p2.life == 38 and p1.life == 40 and not host.damage_marked


def test_unattached_aura_deals_no_damage():
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext
    from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause

    eng, p1, p2 = _engine()
    aura = _put(eng, Card(id="aura", name="Aura", type_line="Enchantment — Aura"), "p1")
    (effect,) = build_effects(match_clause("~ deals 2 damage to enchanted creature's controller"), source=aura)
    effect.apply(GameContext(eng.state, eng.rules), [])
    assert p1.life == 40 and p2.life == 40


# --- "target creature blocking it" ---------------------------------------------------------------------------------


def test_target_creature_blocking_it_params_match_the_relative_clause_form():
    (bare,) = parse_effect_body("~ deals 1 damage to target creature blocking it")
    (relative,) = parse_effect_body("~ deals 1 damage to target creature that's blocking it")
    assert bare == relative
    assert bare.params == {"amount": 1, "target_kind": "creature_blocking_source"}


def test_only_creatures_blocking_the_source_are_legal_targets():
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.targeting import legal_targets

    eng, p1, p2 = _engine()
    attacker = _put(eng, _creature("Salamander", 1, 1), "p1")
    blocker = _put(eng, _creature("Blocker", 2, 2), "p2")
    bystander = _put(eng, _creature("Bystander", 2, 2), "p2")
    blocker.blocking = attacker.instance_id
    (effect,) = build_effects(parse_effect_body("~ deals 1 damage to target creature blocking it"), attacker)
    ids = {entry["instance_id"] for entry in legal_targets(eng.state, "p1", effect.target_spec, attacker)}
    assert ids == {blocker.instance_id}  # the bystander blocks nothing; the source is not blocking itself
    assert bystander.instance_id not in ids


def test_each_of_n_targets_cannot_name_the_same_recipient_twice():
    # Furious Reprisal ruling 2016-09-20 / RULE 115.3: one "target" word never names the same object twice.
    card = _card("Furious Reprisal")
    eng, p1, p2 = _engine()
    obj = _hand(eng, p1, card)
    eng.state._physical_cast_validation = True  # the validated announcement path real sessions use
    p1.mana_pool.add_many({"R": 1, "C": 3})
    with pytest.raises(ValueError, match="illegal targets"):
        eng.cast_spell(p1, obj, targets=[p2, p2])
