"""PAR-296: one-sided "deals damage equal to its power" (bite) shapes beyond the single-recipient form.

Parser recognition, then the real card text through parse -> bind -> cast/trigger -> resolve with in-scope and
out-of-scope cases (illegal dealer, zero power, a recipient that left).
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
    eng.state.current_step = "main1"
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


# --- "deals damage equal to its power to each of N other target creatures" ---------------------------------------------


def test_each_of_recipients_params():
    (spec,) = parse_effect_body(
        "target creature you control deals damage equal to its power to each of 2 other target creatures")
    assert spec.type == "damage_equal_to_power"
    assert spec.params["recipient_count"] == 2 and spec.params["distinct"] is True
    assert spec.params["dealer_kind"] == "creature_you_control" and spec.params["target_kind"] == "creature"
    (spec,) = parse_effect_body(
        "target creature you control deals damage equal to its power to each of x target creatures and/or planeswalkers")
    assert spec.params["recipient_count_selector"] == "source_x_paid"
    assert spec.params["target_kind"] == "creature_or_planeswalker"  # the printed pool, no players


def test_each_of_recipients_stays_closed_for_unknown_pools():
    assert parse_effect_body(
        "target creature you control deals damage equal to its power to each of 2 other target gizmos") is None
    # a source-relative "other" has no printed bite that means it
    assert parse_effect_body("~ deals damage equal to its power to each of 2 other target creatures") is None


def test_betrayal_at_the_vault_hits_both_recipients_and_survivors_when_one_leaves():
    card = _card("Betrayal at the Vault")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 3, 3), "p1")
    a = _put(eng, _creature("A", 1, 3), "p2")
    b = _put(eng, _creature("B", 1, 3), "p2")
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [mine, a, b], {"G": 2, "C": 4})
    assert a not in eng.state.battlefield and b not in eng.state.battlefield  # each takes the full 3
    assert (mine.damage_marked or 0) == 0  # one-sided


def test_betrayal_at_the_vault_dealer_must_stay_legal():
    card = _card("Betrayal at the Vault")
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 3, 3), "p1")
    a = _put(eng, _creature("A", 1, 3), "p2")
    b = _put(eng, _creature("B", 1, 3), "p2")
    obj = _hand(eng, p1, card)
    p1.mana_pool.add_many({"G": 2, "C": 4})
    eng.cast_spell(p1, obj, targets=[mine, a, b])
    eng.state.battlefield.remove(mine)  # the dealer leaves before resolution (ruling 2024-04-12)
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert a in eng.state.battlefield and b in eng.state.battlefield and not a.damage_marked


def test_betrayal_at_the_vault_other_recipient_survives_when_one_leaves():
    card = _card("Betrayal at the Vault")
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 3, 3), "p1")
    a = _put(eng, _creature("A", 1, 3), "p2")
    b = _put(eng, _creature("B", 1, 3), "p2")
    obj = _hand(eng, p1, card)
    p1.mana_pool.add_many({"G": 2, "C": 4})
    eng.cast_spell(p1, obj, targets=[mine, a, b])
    eng.state.battlefield.remove(a)
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert b not in eng.state.battlefield  # the remaining recipient is still hit (ruling 2024-04-12)


def test_betrayal_at_the_vault_zero_power_dealer_deals_nothing():
    card = _card("Betrayal at the Vault")
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Wall", 0, 3), "p1")
    a = _put(eng, _creature("A", 1, 1), "p2")
    b = _put(eng, _creature("B", 1, 1), "p2")
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [mine, a, b], {"G": 2, "C": 4})
    assert a in eng.state.battlefield and b in eng.state.battlefield


def test_betrayal_at_the_vault_never_damages_the_dealer_as_an_other_target():
    card = _card("Betrayal at the Vault")
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 3, 5), "p1")
    a = _put(eng, _creature("A", 1, 3), "p2")
    obj = _hand(eng, p1, card)
    # RULE 115.3, 601.2c: an "other" target that repeats the dealer is an illegal announcement, refused at cast time.
    p1.mana_pool.add_many({"G": 2, "C": 4})
    with pytest.raises(ValueError, match="other"):
        eng.cast_spell(p1, obj, targets=[mine, a, mine], x=0)
    assert not eng.state.stack and obj in p1.hand
    assert a in eng.state.battlefield and (mine.damage_marked or 0) == 0


def test_spinning_wheel_kick_x_recipients_take_the_dealers_power():
    card = _card("Spinning Wheel Kick")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 2, 2), "p1")
    a = _put(eng, _creature("A", 1, 2), "p2")
    walker = _put(eng, Card(id="pw", name="Walker", type_line="Legendary Planeswalker — Test", loyalty=5), "p2")
    walker.counters["loyalty"] = 5
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [mine, a, walker], {"G": 2, "C": 4}, x=2)
    assert a not in eng.state.battlefield
    assert walker.counters.get("loyalty") == 3


def test_batroc_the_leaper_kick_count_sets_the_recipient_count():
    from mtg_analyzer.game import targeting
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext, _apply_effects_partitioned

    card = _card("Batroc the Leaper")
    assert parse_oracle(card).coverage == MODELED
    (spec,) = [s for s in parse_oracle(card).specs if s.ability_kind == "triggered"]
    assert spec.effects[0].params["recipient_count_selector"] == "source_kicker_count"
    eng, p1, p2 = _engine()
    batroc = _put(eng, _creature("Batroc", 2, 2), "p1")
    pool = [_put(eng, _creature(f"T{i}", 1, 2), "p2") for i in range(3)]
    (effect,) = build_effects(spec.effects, batroc)
    for kicks in (0, 2):
        batroc.kicker_count = kicks
        assert targeting.resolved_count(effect.target_spec, eng.state, "p1", batroc) == kicks
    batroc.kicker_count = 2
    _apply_effects_partitioned([effect], GameContext(eng.state, eng.rules), pool[:2], None, source=batroc)
    eng.rules.check_state_based_actions()
    assert [t in eng.state.battlefield for t in pool] == [False, False, True]  # each of the two takes its power (2)
    assert (batroc.damage_marked or 0) == 0


# --- reciprocal back-hit ("... and that creature deals damage equal to its power to ~") -------------------------------


def _attacker_setup(eng, owner="p2", power=2, toughness=2):
    attacker = _put(eng, _creature("Attacker", power, toughness), owner)
    attacker.attacking = True
    return attacker


def test_durkwood_tracker_bites_the_attacker_and_takes_its_power_back():
    card = _card("Durkwood Tracker")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    tracker = _put(eng, card, "p1")
    bind_from_catalogue(tracker)
    tracker.summoning_sick = False
    attacker = _attacker_setup(eng, power=2, toughness=9)
    p1.mana_pool.add_many({"G": 1, "C": 1})
    eng.activate_ability(p1, tracker, 0, targets=[attacker])
    eng.rules.resolve_top_of_stack()
    assert attacker.damage_marked == tracker.power  # the tracker's power (5) in the first hit
    assert tracker.damage_marked == 2  # the attacker's power back


def test_durkwood_tracker_does_nothing_when_the_tracker_has_left():
    card = _card("Durkwood Tracker")
    eng, p1, p2 = _engine()
    tracker = _put(eng, card, "p1")
    bind_from_catalogue(tracker)
    tracker.summoning_sick = False
    attacker = _attacker_setup(eng, power=2, toughness=9)
    p1.mana_pool.add_many({"G": 1, "C": 1})
    eng.activate_ability(p1, tracker, 0, targets=[attacker])
    eng.state.battlefield.remove(tracker)  # ruling 2006-09-25: the ability does nothing
    eng.rules.resolve_top_of_stack()
    assert not attacker.damage_marked


def test_stalking_yeti_enter_trigger_bites_and_is_bitten_back():
    card = _card("Stalking Yeti")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    victim = _put(eng, _creature("Victim", 2, 5), "p2")
    yeti = GameObject(card, owner_id="p1", zone=Zone.HAND)
    bind_from_catalogue(yeti)
    p1.hand.append(yeti)
    p1.mana_pool.add_many({"R": 2, "C": 2})
    eng.cast_spell(p1, yeti)
    eng.rules.resolve_top_of_stack()  # the creature spell resolves, its enter trigger goes on the stack
    eng.rules.put_triggers_on_stack()
    assert eng.state.pending_choice["kind"] == "trigger_target"
    eng.rules.resolve_choice(str(victim.instance_id))
    eng.rules.resolve_top_of_stack()
    assert victim.damage_marked == yeti.power
    assert yeti.damage_marked == 2


def test_cyclops_gladiator_optional_bite_with_back_hit():
    card = _card("Cyclops Gladiator")
    assert parse_oracle(card).coverage == MODELED
    (spec,) = [s for s in parse_oracle(card).specs if s.ability_kind == "triggered"]
    (optional,) = spec.effects
    assert optional.type == "optional" and len(optional.params["effects"]) == 2


def _cyclops_attack(victim_power=2):
    eng, p1, p2 = _engine()
    cyclops = _put(eng, _card("Cyclops Gladiator"), "p1")
    bind_from_catalogue(cyclops)
    cyclops.summoning_sick = False
    victim = _put(eng, _creature("Victim", victim_power, 9), "p2")
    eng.state.current_step = "declare_attackers"
    eng.declare_attackers(p1, [{"attacker": cyclops, "defender": p2}])
    eng.rules.put_triggers_on_stack()
    return eng, cyclops, victim


def test_cyclops_gladiator_bites_then_is_bitten_when_the_player_says_yes():
    eng, cyclops, victim = _cyclops_attack(victim_power=2)
    choice = eng.state.pending_choice
    assert choice["kind"] == "trigger_target"
    eng.rules.resolve_choice(str(victim.instance_id))
    eng.rules.resolve_top_of_stack()
    assert eng.state.pending_choice["kind"] in ("optional", "composite_optional")
    eng.rules.resolve_choice("yes")
    assert victim.damage_marked == cyclops.power  # the optional bite
    assert cyclops.damage_marked == 2  # "if you do": the victim's power back


def test_cyclops_gladiator_declining_deals_no_damage_either_way():
    eng, cyclops, victim = _cyclops_attack(victim_power=2)
    eng.rules.resolve_choice(str(victim.instance_id))
    eng.rules.resolve_top_of_stack()
    eng.rules.resolve_choice("decline")
    assert not victim.damage_marked and not cyclops.damage_marked


def test_stalking_yeti_does_nothing_once_it_has_left_the_battlefield():
    card = _card("Stalking Yeti")
    eng, p1, p2 = _engine()
    victim = _put(eng, _creature("Victim", 2, 5), "p2")
    yeti = GameObject(card, owner_id="p1", zone=Zone.HAND)
    bind_from_catalogue(yeti)
    p1.hand.append(yeti)
    p1.mana_pool.add_many({"R": 2, "C": 2})
    eng.cast_spell(p1, yeti)
    eng.rules.resolve_top_of_stack()
    eng.rules.put_triggers_on_stack()
    eng.rules.resolve_choice(str(victim.instance_id))
    eng.state.battlefield.remove(yeti)  # ruling 2006-07-15: if either has left, the ability does nothing
    eng.rules.resolve_top_of_stack()
    assert not victim.damage_marked


# --- "destroy target land. If that land was nonbasic / a snow land, ~ deals N damage to the land's controller" ------------


def _land(name: str, type_line: str) -> Card:
    return Card(id=name, name=name, type_line=type_line, is_land=True)


@pytest.mark.parametrize("name", ["Molten Rain", "Choking Sands", "Icequake"])
def test_land_destruction_rider_family_is_modeled(name):
    assert parse_oracle(_card(name)).coverage == MODELED


@pytest.mark.parametrize("name, land_type, mana, hit", [
    ("Molten Rain", "Land", {"R": 2, "C": 1}, 2),  # nonbasic: the controller takes 2
    ("Molten Rain", "Basic Land — Mountain", {"R": 2, "C": 1}, 0),  # a basic land: destroyed, no damage
    ("Choking Sands", "Land", {"B": 2, "C": 1}, 2),
    ("Icequake", "Snow Land", {"B": 2, "C": 1}, 1),  # a snow land (even a nonbasic one) costs its controller 1
    ("Icequake", "Land", {"B": 2, "C": 1}, 0),
])
def test_land_destruction_rider_hits_the_controller_only_when_the_land_qualifies(name, land_type, mana, hit):
    eng, p1, p2 = _engine()
    land = _put(eng, _land("Target Land", land_type), "p2")
    obj = _hand(eng, p1, _card(name))
    life = p2.life
    _resolve(eng, p1, obj, [land], mana)
    assert land not in eng.state.battlefield
    assert p2.life == life - hit and p1.life == 40


# --- "... to another target creature, planeswalker, or battle" ------------------------------------------------------------


def test_another_target_recipient_is_distinct_from_the_dealer():
    (spec,) = parse_effect_body(
        "target creature you control deals damage equal to its power to another target creature, planeswalker, or battle")
    assert spec.params["target_kind"] == "creature_planeswalker_or_battle" and spec.params["distinct"] is True


def test_cosmic_hunger_hits_a_planeswalker_and_never_the_dealer():
    card = _card("Cosmic Hunger")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 3, 5), "p1")
    walker = _put(eng, Card(id="pw", name="Walker", type_line="Legendary Planeswalker — Test", loyalty=5), "p2")
    walker.counters["loyalty"] = 5
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [mine, walker], {"G": 1, "C": 1})
    assert walker.counters.get("loyalty") == 2  # RULE 120.3c: damage to a planeswalker removes loyalty
    eng2, q1, q2 = _engine()
    mine2 = _put(eng2, _creature("Mine", 3, 5), "p1")
    obj2 = _hand(eng2, q1, card)
    # RULE 115.3, 601.2c: "another" target picked as the dealer itself is refused at cast time, so it is never a recipient.
    q1.mana_pool.add_many({"G": 1, "C": 1})
    with pytest.raises(ValueError, match="other"):
        eng2.cast_spell(q1, obj2, targets=[mine2, mine2], x=0)
    assert not eng2.state.stack and obj2 in q1.hand and (mine2.damage_marked or 0) == 0


def test_tandem_takedown_pumps_then_each_dealer_hits_the_other_target():
    card = _card("Tandem Takedown")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    a = _put(eng, _creature("A", 2, 2), "p1")
    b = _put(eng, _creature("B", 1, 2), "p1")
    victim = _put(eng, _creature("Victim", 1, 6), "p2")
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [a, b, victim], {"G": 3, "C": 0})
    assert victim.damage_marked == (2 + 1) + (1 + 1)  # +1/+0 each, then each deals its own power


# --- "~ deals N damage to target opponent and N damage to up to one target creature" ---------------------------------------


def test_compound_targets_params_keep_each_requirement_separate():
    first, second = parse_effect_body(
        "~ deals 2 damage to target opponent and 2 damage to up to 1 target creature or planeswalker")
    assert first.params == {"amount": 2, "target_kind": "opponent"}
    assert second.params == {"amount": 2, "target_kind": "creature_or_planeswalker", "optional": True}


def _firewheeler_etb():
    eng, p1, p2 = _engine()
    victim = _put(eng, _creature("Victim", 2, 2), "p2")
    wheeler = GameObject(_card("Rakdos Firewheeler"), owner_id="p1", zone=Zone.HAND)
    bind_from_catalogue(wheeler)
    p1.hand.append(wheeler)
    p1.mana_pool.add_many({"B": 2, "R": 2})
    eng.cast_spell(p1, wheeler)
    eng.rules.resolve_top_of_stack()
    eng.rules.put_triggers_on_stack()
    return eng, p1, p2, victim


def test_rakdos_firewheeler_hits_the_opponent_and_the_optional_creature():
    assert parse_oracle(_card("Rakdos Firewheeler")).coverage == MODELED
    eng, p1, p2, victim = _firewheeler_etb()
    life = p2.life
    eng.rules.resolve_choice(p2.id)
    if eng.state.pending_choice is not None:
        eng.rules.resolve_choice(str(victim.instance_id))
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert p2.life == life - 2 and victim not in eng.state.battlefield


# --- "each <group> deals damage equal to its power to <recipient>" ----------------------------------------------------------


def test_group_dealer_params():
    (spec,) = parse_effect_body(
        "each other bird you control deals damage equal to its power to target creature an opponent controls")
    assert spec.params["dealer_group"]["filter"] == {"subtype": "bird", "not_reference": True}
    assert spec.params["target_kind"] == "creature_you_dont_control"
    # a group the noun-phrase grammar cannot read stays closed
    assert parse_effect_body(
        "each gizmo you control deals damage equal to its power to target creature an opponent controls") is None


def test_bartz_and_boko_every_other_bird_bites_once_with_its_own_power():
    card = _card("Bartz and Boko")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    bird_a = _put(eng, Card(id="ba", name="Bird A", type_line="Creature — Bird", is_creature=True, power=2, toughness=2), "p1")
    bird_b = _put(eng, Card(id="bb", name="Bird B", type_line="Creature — Bird", is_creature=True, power=1, toughness=2), "p1")
    bear = _put(eng, _creature("Not a bird", 5, 5), "p1")  # a creature that is not a Bird deals nothing
    victim = _put(eng, _creature("Victim", 1, 9), "p2")
    boko = GameObject(card, owner_id="p1", zone=Zone.HAND)
    bind_from_catalogue(boko)
    p1.hand.append(boko)
    p1.mana_pool.add_many({"G": 2, "C": 3})
    eng.cast_spell(p1, boko)
    eng.rules.resolve_top_of_stack()
    eng.rules.put_triggers_on_stack()
    eng.rules.resolve_choice(str(victim.instance_id))
    eng.rules.resolve_top_of_stack()
    assert victim.damage_marked == 2 + 1  # Bartz and Boko itself is the source, so "each other Bird" skips it
    assert not bear.damage_marked and not bird_a.damage_marked and not bird_b.damage_marked


def test_nissas_judgment_support_counters_arm_the_group_that_then_hits_the_chosen_creature():
    card = _card("Nissa's Judgment")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    a = _put(eng, _creature("A", 2, 2), "p1")
    b = _put(eng, _creature("B", 1, 1), "p1")
    plain = _put(eng, _creature("Plain", 4, 4), "p1")  # no counter: not part of the group
    victim = _put(eng, _creature("Victim", 1, 9), "p2")
    obj = _hand(eng, p1, card)
    p1.mana_pool.add_many({"G": 1, "C": 4})
    eng.cast_spell(p1, obj, target_groups=[[a, b], [victim]])
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert victim.damage_marked == (2 + 1) + (1 + 1)  # each countered creature deals its power (counter included)
    assert not plain.damage_marked


def test_group_dealer_with_no_chosen_creature_deals_nothing():
    card = _card("Nissa's Judgment")
    eng, p1, p2 = _engine()
    a = _put(eng, _creature("A", 2, 2), "p1")
    victim = _put(eng, _creature("Victim", 1, 9), "p2")
    obj = _hand(eng, p1, card)
    p1.mana_pool.add_many({"G": 1, "C": 4})
    eng.cast_spell(p1, obj, target_groups=[[a], []])  # "up to one": declined
    eng.rules.resolve_top_of_stack()
    assert not victim.damage_marked


def test_wisecrack_the_creature_hurts_itself_and_an_attacker_costs_its_controller_life():
    card = _card("Wisecrack")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    attacker = _put(eng, _creature("Attacker", 2, 5), "p2")
    attacker.attacking = True
    obj = _hand(eng, p1, card)
    life = p2.life
    _resolve(eng, p1, obj, [attacker], {"R": 1, "C": 2})
    assert attacker.damage_marked == 2 and p2.life == life - 2
    eng2, q1, q2 = _engine()
    idle = _put(eng2, _creature("Idle", 2, 5), "p2")
    obj2 = _hand(eng2, q1, card)
    _resolve(eng2, q1, obj2, [idle], {"R": 1, "C": 2})
    assert idle.damage_marked == 2 and q2.life == 40  # not attacking: no rider


# --- "that spell's controller" and "the player or planeswalker it's attacking" ---------------------------------------------


def test_ionize_counters_and_hurts_the_countered_spells_controller():
    card = _card("Ionize")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    bolt = _hand(eng, p2, Card(id="b", name="Bolt", type_line="Instant", mana_cost_string="{R}",
                               converted_mana_cost=1, is_instant=True))
    p2.mana_pool.add_many({"R": 1})
    eng.cast_spell(p2, bolt, targets=[p1])
    item = eng.state.stack[-1]
    ionize = _hand(eng, p1, card)
    life2, life1 = p2.life, p1.life
    p1.mana_pool.add_many({"R": 1, "U": 1, "C": 1})
    eng.cast_spell(p1, ionize, targets=[item])
    eng.rules.resolve_top_of_stack()
    assert item not in eng.state.stack
    assert p2.life == life2 - 2 and p1.life == life1  # the spell's controller, not Ionize's


def test_scorch_spitter_hits_what_it_attacks_whether_player_or_planeswalker():
    card = _card("Scorch Spitter")
    assert parse_oracle(card).coverage == MODELED
    for defender_is_walker in (False, True):
        eng, p1, p2 = _engine()
        spitter = _put(eng, card, "p1")
        bind_from_catalogue(spitter)
        spitter.summoning_sick = False
        walker = None
        if defender_is_walker:
            walker = _put(eng, Card(id="pw", name="Walker", type_line="Legendary Planeswalker — Test", loyalty=5), "p2")
            walker.counters["loyalty"] = 5
        eng.state.current_step = "declare_attackers"
        legal = eng.legal_defenders_for(p1)
        defender = next(d for d in legal if d["kind"] == ("planeswalker" if walker is not None else "player"))
        life = p2.life
        eng.declare_attackers(p1, [{"attacker": spitter, "defender": defender}])
        eng.rules.put_triggers_on_stack()
        eng.rules.resolve_top_of_stack()
        if walker is not None:
            assert walker.counters.get("loyalty") == 4 and p2.life == life
        else:
            assert p2.life == life - 1


def test_goblin_snowman_pings_only_the_creature_it_is_blocking():
    card = _card("Goblin Snowman")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    snowman = _put(eng, card, "p1")
    bind_from_catalogue(snowman)
    snowman.summoning_sick = False
    blocked = _put(eng, _creature("Blocked", 2, 3), "p2")
    other = _put(eng, _creature("Other", 2, 3), "p2")
    snowman.blocking = blocked.instance_id
    eng.activate_ability(p1, snowman, 0, targets=[blocked])
    eng.rules.resolve_top_of_stack()
    assert blocked.damage_marked == 1 and not other.damage_marked
    from mtg_analyzer.game.targeting import legal_targets
    from mtg_analyzer.game.binding.core import build_effects
    (effect,) = build_effects(parse_effect_body("~ deals 1 damage to target creature it's blocking"), snowman)
    ids = {e["instance_id"] for e in legal_targets(eng.state, "p1", effect.target_spec, snowman)}
    assert ids == {blocked.instance_id}


def test_chocobo_kick_doubles_the_bite_only_when_kicked():
    card = _card("Chocobo Kick")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 2, 2), "p1")
    victim = _put(eng, _creature("Victim", 1, 9), "p2")
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [mine, victim], {"G": 1, "C": 1})
    assert victim.damage_marked == 2  # unkicked: a single power
    # kicked: the same effect with the spell's kicker count recorded (RULE 702.33)
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext, _apply_effects_partitioned
    eng2, q1, q2 = _engine()
    mine2 = _put(eng2, _creature("Mine", 2, 2), "p1")
    victim2 = _put(eng2, _creature("Victim", 1, 9), "p2")
    spell = _put(eng2, Card(id="s", name="Spell", type_line="Sorcery"), "p1")
    spell.kicker_count = 1
    (effect,) = build_effects(parse_oracle(card).specs[-1].effects, spell)
    _apply_effects_partitioned([effect], GameContext(eng2.state, eng2.rules), [mine2, victim2], None, source=spell)
    assert victim2.damage_marked == 4


def test_warpath_hits_blockers_and_blocked_attackers_but_not_bystanders():
    card = _card("Warpath")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    attacker = _put(eng, _creature("Attacker", 2, 3), "p1")
    blocker = _put(eng, _creature("Blocker", 2, 3), "p2")
    unblocked = _put(eng, _creature("Unblocked", 2, 3), "p1")
    bystander = _put(eng, _creature("Bystander", 2, 3), "p2")
    attacker.attacking = unblocked.attacking = True
    blocker.blocking = attacker.instance_id
    attacker.blocked_by = [blocker.instance_id]
    obj = _hand(eng, p1, card)
    eng.state.current_step = "declare_blockers"
    _resolve(eng, p1, obj, [], {"R": 1, "C": 3})
    assert attacker not in eng.state.battlefield and blocker not in eng.state.battlefield  # 3 damage each
    assert not unblocked.damage_marked and not bystander.damage_marked


def test_agonizing_demise_kicked_hits_the_controller_for_the_destroyed_creatures_power():
    card = _card("Agonizing Demise")
    assert parse_oracle(card).coverage == MODELED
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext, _apply_effects_partitioned
    for kicks, expected in ((0, 40), (1, 37)):
        eng, p1, p2 = _engine()
        victim = _put(eng, _creature("Victim", 3, 3), "p2")
        spell = _put(eng, Card(id="s", name="Spell", type_line="Instant"), "p1")
        spell.kicker_count = kicks
        effects = build_effects(parse_oracle(card).specs[-1].effects, spell)
        _apply_effects_partitioned(effects, GameContext(eng.state, eng.rules), [victim], None, source=spell)
        assert p2.life == expected  # RULE 608.2h: the power it had when destroyed; unkicked deals nothing
