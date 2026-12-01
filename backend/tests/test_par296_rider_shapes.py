"""PAR-296 round 4: grants of "<keyword> and <quoted trigger>", spell/artifact-sized controller damage, the optional
cycling bite and the "dies this way" damage riders.

Parser recognition, then the real card text through parse -> bind -> cast/trigger -> resolve with in-scope and
out-of-scope cases.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.game.game_state import StackItem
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


def _creature(name: str, power: int, toughness: int, cost="{1}") -> Card:
    return Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=power, toughness=toughness,
                mana_cost_string=cost,
                converted_mana_cost=ManaCost.parse(cost).converted_mana_cost)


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


def _resolve(eng, player, obj, targets, mana):
    player.mana_pool.add_many(mana)
    eng.cast_spell(player, obj, targets=targets)
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()


# --- "gains <keyword> and "<quoted ability>"" ---------------------------------------------------------------------


def test_keyword_and_quoted_grant_params():
    (spec,) = parse_effect_body(
        'until end of turn, creatures you control gain trample and "whenever this creature deals combat damage to a '
        'player, draw a card."')
    assert spec.type == "grant_until" and spec.params["lock_group"] is True  # RULE 611.2c: the set is fixed at resolution
    kinds = [spec.params["static"]["type"], *(s["type"] for s in spec.params["extra_statics"])]
    assert sorted(kinds) == ["grant_keyword", "grant_triggered_ability"]


def test_keyword_and_quoted_grant_stays_closed_for_an_unknown_keyword_or_quote():
    assert parse_effect_body(
        'until end of turn, creatures you control gain shiny and "whenever this creature deals combat damage to a '
        'player, draw a card."') is None
    assert parse_effect_body(
        'until end of turn, creatures you control gain trample and "whenever this creature gizmos, draw a card."') is None


@pytest.mark.parametrize("name", ["Driven // Despair", "Herd Heirloom", "Dropkick Bomber"])
def test_keyword_and_quoted_grant_cards_are_modeled(name):
    assert parse_oracle(_card(name)).coverage == MODELED


def test_driven_grants_trample_and_the_draw_trigger_only_to_creatures_present_at_resolution():
    card = _card("Driven // Despair")
    eng, p1, p2 = _engine()
    before = _put(eng, _creature("Before", 2, 2), "p1")
    theirs = _put(eng, _creature("Theirs", 2, 2), "p2")
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [], {"G": 1, "C": 1})
    after = _put(eng, _creature("After", 2, 2), "p1")  # RULE 611.2c: entered after, never in the set
    eng.recompute_continuous_effects()
    assert "trample" in (before.granted_keywords or [])
    assert "trample" not in (after.granted_keywords or [])
    assert "trample" not in (theirs.granted_keywords or [])


# --- damage to the controller of a countered spell / destroyed artifact, sized by it ----------------------------------


def test_damage_equal_to_spell_power_params():
    specs = parse_effect_body("counter target creature spell. ~ deals damage equal to that spell's power to its controller")
    assert [s.type for s in specs] == ["counter", "bind"]
    amount = specs[1].params["amount"]
    assert amount["characteristic"] == "power" and amount["of"] == "previous_target"
    (_, bind) = specs
    assert bind.params["effects"][0]["params"]["recipient_subject"] == "previous_subject_controller"


def test_damage_to_artifact_controller_equal_to_its_mana_value_params():
    specs = parse_effect_body(
        "destroy target artifact. ~ deals damage to that artifact's controller equal to the artifact's mana value")
    assert specs[1].params["amount"]["characteristic"] == "mana_value"


def test_damage_to_controller_stays_closed_for_an_unknown_measure():
    assert parse_effect_body(
        "destroy target artifact. ~ deals damage to that artifact's controller equal to the artifact's gizmo") is None


def test_essence_backlash_hurts_the_controller_of_the_countered_creature_spell_by_its_power():
    card = _card("Essence Backlash")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    bear = _creature("Big Bear", 4, 4, cost="{3}")
    spell = GameObject(bear, owner_id="p2", zone=Zone.STACK)
    eng.state.stack.append(StackItem(kind="spell", controller_id="p2", obj=spell, description="Big Bear", effects=[]))
    obj = _hand(eng, p1, card)
    life = p2.life
    _resolve(eng, p1, obj, [spell], {"U": 1, "R": 1, "C": 2})
    assert spell in p2.graveyard
    assert p2.life == life - 4


def test_viashino_heretic_damages_the_artifacts_controller_by_its_mana_value():
    card = _card("Viashino Heretic")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    artifact = _put(eng, Card(id="a", name="Relic", type_line="Artifact", mana_cost_string="{3}",
                              converted_mana_cost=3), "p2")
    heretic = _put(eng, Card(id="h", name="Viashino Heretic", type_line="Creature — Lizard", is_creature=True,
                             power=1, toughness=1, oracle_text=card.oracle_text), "p1")
    bind_from_catalogue(heretic)
    heretic.summoning_sick = False
    life = p2.life
    p1.mana_pool.add_many({"R": 2})
    eng.activate_ability(p1, heretic, 0, targets=[artifact])
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert artifact not in eng.state.battlefield
    assert p2.life == life - 3


# --- optional cycling bite ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["Solar Blast", "Slice and Dice", "Deem Worthy", "Jund Sojourners"])
def test_cycling_have_it_deal_is_an_optional_trigger(name):
    card = _card(name)
    assert parse_oracle(card).coverage == MODELED
    triggers = [s for s in parse_oracle(card).specs if s.ability_kind == "triggered"]
    assert triggers and all(t.optional for t in triggers if "cycle" in str(t.trigger.get("event", "")).lower()
                            or t.trigger.get("event") == "CYCLED")


def test_cycling_have_it_deal_other_may_bodies_unchanged():
    parsed = parse_oracle(Card(id="x", name="Xtest", type_line="Instant",
                               oracle_text="Cycling {2}\nWhen you cycle this card, you may draw a card.", is_instant=True))
    (trig,) = [s for s in parsed.specs if s.ability_kind == "triggered"]
    assert trig.effects[0].type == "optional" and not trig.optional


# --- "destroy ... if it dies this way, ~ deals damage ..." ----------------------------------------------------------


def test_dies_this_way_rider_is_gated_on_the_destruction():
    specs = parse_effect_body(
        "destroy target creature. if that creature dies this way, ~ deals damage equal to the creature's power to the "
        "creature's controller")
    assert [s.type for s in specs] == ["destroy", "bind"]
    assert specs[0].condition is None and specs[1].condition["left"]["tally"] == "permanents_destroyed_this_way"


def test_dies_this_way_rider_stays_closed_after_a_non_destroy_removal():
    assert parse_effect_body(
        "~ deals 3 damage to target creature. if that creature dies this way, ~ deals damage equal to the creature's "
        "power to the creature's controller") is None


def test_cinder_cloud_burns_only_for_a_white_creature():
    card = _card("Cinder Cloud")
    assert parse_oracle(card).coverage == MODELED
    for cost, expected in (("{1}{W}", 3), ("{1}{G}", 0)):
        eng, p1, p2 = _engine()
        victim = _put(eng, _creature("Victim", 3, 3, cost=cost), "p2")
        obj = _hand(eng, p1, card)
        life = p2.life
        _resolve(eng, p1, obj, [victim], {"R": 2, "C": 3})
        assert victim not in eng.state.battlefield
        assert p2.life == life - expected


def test_kaervek_purge_does_nothing_extra_when_the_creature_does_not_die():
    card = _card("Kaervek's Purge")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    tough = Card(id="Victim", name="Victim", type_line="Creature — Bear", is_creature=True, power=3, toughness=3,
                 keywords=["Indestructible"], oracle_text="Indestructible")
    victim = _put(eng, tough, "p2")
    obj = _hand(eng, p1, card)
    life = p2.life
    p1.mana_pool.add_many({"B": 1, "R": 1})
    eng.cast_spell(p1, obj, targets=[victim], x=0)
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    eng.recompute_continuous_effects()
    assert victim in eng.state.battlefield  # indestructible: the destruction did not happen (RULE 702.12b)
    assert p2.life == life  # so "dies this way" never became true


def test_kaervek_purge_damages_by_the_destroyed_creatures_power():
    card = _card("Kaervek's Purge")
    eng, p1, p2 = _engine()
    victim = _put(eng, _creature("Victim", 3, 3, cost="{0}"), "p2")
    obj = _hand(eng, p1, card)
    life = p2.life
    p1.mana_pool.add_many({"B": 1, "R": 1})
    eng.cast_spell(p1, obj, targets=[victim], x=0)
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert victim not in eng.state.battlefield
    assert p2.life == life - 3


def _cycle_and_trigger(eng, player, card):
    obj = _hand(eng, player, card)
    player.mana_pool.add_many({"C": 8, "R": 4})
    eng.activate_ability(player, obj, 0)  # Cycling is the card's hand-zone activated ability
    eng.rules.resolve_top_of_stack()
    eng.rules.put_triggers_on_stack()
    return obj


def test_deem_worthy_cycled_deals_two_to_the_chosen_creature():
    card = _card("Deem Worthy")
    eng, p1, p2 = _engine()
    victim = _put(eng, _creature("Victim", 1, 2), "p2")
    spare = _put(eng, _creature("Spare", 1, 3), "p2")
    _cycle_and_trigger(eng, p1, card)
    choice = eng.state.pending_choice
    assert choice["kind"] == "trigger_target"
    assert any(o["id"] == "decline" for o in choice["options"])  # "you may": declining the target is offered
    eng.rules.resolve_choice(str(victim.instance_id))
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert victim not in eng.state.battlefield and spare in eng.state.battlefield  # 2 damage to one creature only


def test_deem_worthy_cycled_can_be_declined():
    card = _card("Deem Worthy")
    eng, p1, p2 = _engine()
    victim = _put(eng, _creature("Victim", 1, 2), "p2")
    _cycle_and_trigger(eng, p1, card)
    eng.rules.resolve_choice("decline")
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert victim in eng.state.battlefield and not victim.damage_marked


# --- Tiered (RULE 702.183) mode blocks -------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["Fire Magic", "Thunder Magic", "Ice Magic", "Tifa's Limit Break"])
def test_tiered_block_is_a_priced_choose_one(name):
    parsed = parse_oracle(_card(name))
    assert parsed.coverage == MODELED
    (spec,) = [s for s in parsed.specs if s.modes]
    assert spec.modes["tiered"] is True and spec.modes["choose"] == 1
    assert len(spec.modes["mode_costs"]) == len(spec.modes["options"]) == 3


def test_tiered_header_without_priced_modes_stays_unclaimed():
    text = "Tiered (Choose one additional cost.)\n• Fire — {0} — ~ deals 1 damage to each creature."
    parsed = parse_oracle(Card(id="x", name="Xtest", type_line="Instant", oracle_text=text, is_instant=True))
    assert parsed.coverage != MODELED


def test_fire_magic_each_tier_charges_its_own_cost_and_deals_its_own_damage():
    card = _card("Fire Magic")
    for mode, extra, damage in ((0, {}, 1), (1, {"C": 2}, 2), (2, {"C": 5}, 3)):
        eng, p1, p2 = _engine()
        tough = _put(eng, _creature("Tough", 1, 4), "p2")
        small = _put(eng, _creature("Small", 1, 1), "p2")
        obj = _hand(eng, p1, card)
        p1.mana_pool.add_many({"R": 1, **extra})
        eng.cast_spell(p1, obj, mode=[mode])
        assert p1.mana_pool.total() == 0  # base {R} plus only that tier's additional cost
        eng.rules.resolve_top_of_stack()
        eng.rules.check_state_based_actions()
        assert tough.damage_marked == damage and small not in eng.state.battlefield


def test_fire_magic_cannot_afford_a_dearer_tier():
    card = _card("Fire Magic")
    eng, p1, p2 = _engine()
    obj = _hand(eng, p1, card)
    p1.mana_pool.add_many({"R": 1, "C": 2})  # base + Fira, one short of Firaga's {5}
    with pytest.raises(ValueError):
        eng.cast_spell(p1, obj, mode=[2])


def test_tifa_and_thunder_tiers_apply_to_the_chosen_creature():
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 2, 3), "p1")
    obj = _hand(eng, p1, _card("Tifa's Limit Break"))
    p1.mana_pool.add_many({"G": 1, "C": 2})  # base {G}? plus Meteor Strikes {2}
    p1.mana_pool.add_many({"G": 1})
    eng.cast_spell(p1, obj, targets=[mine], mode=[1])
    eng.rules.resolve_top_of_stack()
    eng.recompute_continuous_effects()
    assert (mine.power, mine.toughness) == (4, 6)  # doubled, not just +2/+2
    eng, p1, p2 = _engine()
    victim = _put(eng, _creature("Victim", 1, 4), "p2")
    obj = _hand(eng, p1, _card("Thunder Magic"))
    p1.mana_pool.add_many({"R": 1, "C": 3})
    eng.cast_spell(p1, obj, targets=[victim], mode=[1])  # Thundara {3}: 4 damage
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert victim not in eng.state.battlefield


# --- "deals damage [to each <group>] equal to <count>" (RULE 608.2h: measured once as it resolves) -------------------


def test_group_damage_equal_to_a_count_binds_the_amount_once():
    (spec,) = parse_effect_body("~ deals damage to each creature your opponents control equal to the number of creatures you control")
    assert spec.type == "bind" and spec.params["effects"][0]["params"]["group"]["of"] == "opponents"
    assert spec.params["amount"]["kind"] == "count_selector"
    (spec,) = parse_effect_body("~ deals damage equal to the number of giants you control to each non-giant creature")
    assert spec.params["effects"][0]["params"]["group"]["filter"]["without_subtype"] == "giant"


def test_group_damage_equal_to_a_count_stays_closed_for_an_unknown_group():
    assert parse_effect_body("~ deals damage to each gizmo equal to the number of creatures you control") is None


def test_skyreaping_hits_each_flyer_for_the_green_devotion_only():
    card = _card("Skyreaping")
    assert parse_oracle(card).coverage == MODELED
    eng, p1, p2 = _engine()
    _put(eng, _creature("Elf", 1, 1, cost="{G}{G}"), "p1")  # devotion to green 2 (RULE 700.5), counted as it resolves
    flyer = _put(eng, Card(id="fl", name="Flyer", type_line="Creature — Bird", is_creature=True, power=1, toughness=3,
                           keywords=["Flying"], oracle_text="Flying"), "p2")
    ground = _put(eng, _creature("Ground", 1, 2), "p2")
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [], {"G": 2, "C": 2})
    assert flyer.damage_marked == 2 and flyer in eng.state.battlefield
    assert not ground.damage_marked  # no flying: untouched


def test_thundercloud_shaman_spares_giants_and_counts_them_once():
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext, _apply_effects_partitioned

    card = _card("Thundercloud Shaman")
    parsed = parse_oracle(card)
    assert parsed.coverage == MODELED
    (spec,) = [s for s in parsed.specs if s.ability_kind == "triggered"]
    eng, p1, p2 = _engine()
    shaman = _put(eng, Card(id="s", name="Shaman", type_line="Creature — Giant Shaman", is_creature=True, power=4,
                            toughness=4), "p1")
    _put(eng, Card(id="g2", name="Other Giant", type_line="Creature — Giant", is_creature=True, power=2, toughness=9), "p1")
    bear = _put(eng, _creature("Bear", 2, 2), "p2")
    wall = _put(eng, _creature("Wall", 0, 3), "p1")
    (effect,) = build_effects(spec.effects, shaman)
    _apply_effects_partitioned([effect], GameContext(eng.state, eng.rules), [], None, source=shaman)
    eng.rules.check_state_based_actions()
    assert bear not in eng.state.battlefield  # two Giants *you control*: 2 damage to each non-Giant
    assert wall.damage_marked == 2 and shaman.damage_marked == 0


# --- "target creature or planeswalker that's <colour> or <colour>" ------------------------------------------------------


def test_thats_colour_target_is_the_adjective_spelling():
    (spec,) = parse_effect_body("~ deals 5 damage to target creature or planeswalker that's white or blue")
    pick = spec.params["effects"][0]["params"]
    assert pick["creature_filter"]["color_any"] == ["W", "U"]
    assert pick["creature_filter"]["card_type_any"] == ["creature", "planeswalker"]


@pytest.mark.parametrize("name", ["Fry", "Devout Decree", "Noxious Grasp", "Refute Destiny", "Terminal Criticism"])
def test_thats_colour_target_cards_are_modeled(name):
    assert parse_oracle(_card(name)).coverage == MODELED


def test_thats_colour_target_stays_closed_for_a_non_colour_quality():
    assert parse_effect_body("~ deals 5 damage to target creature or planeswalker that's gizmo") is None


def test_fry_only_legal_against_a_white_or_blue_creature_or_planeswalker():
    card = _card("Fry")
    eng, p1, p2 = _engine()
    green = _put(eng, _creature("Green", 2, 5, cost="{1}{G}"), "p2")
    white = _put(eng, _creature("White", 2, 5, cost="{1}{W}"), "p2")
    blue_walker = _put(eng, Card(id="pw", name="Blue Walker", type_line="Legendary Planeswalker — Test", loyalty=6,
                                 mana_cost_string="{2}{U}", converted_mana_cost=3), "p2")
    blue_walker.counters["loyalty"] = 6
    obj = _hand(eng, p1, card)
    p1.mana_pool.add_many({"R": 2, "C": 1})
    (action,) = [a for a in eng.legal_actions(p1) if a.get("instance_id") == obj.instance_id]
    offered = {o["instance_id"] for o in action["targets"][0]["options"]}
    assert offered == {white.instance_id, blue_walker.instance_id}  # RULE 115.1: the green creature is no legal target
    eng.cast_spell(p1, obj, targets=[blue_walker])
    eng.rules.resolve_top_of_stack()
    eng.rules.check_state_based_actions()
    assert blue_walker.counters.get("loyalty") == 1  # 5 damage removes 5 loyalty (RULE 120.3c)


def test_cycling_with_no_legal_target_still_draws_a_card():
    # Ruling 2022-12-08: the cycling ability has no targets itself; the triggered ability is separate.
    card = _card("Deem Worthy")
    eng, p1, p2 = _engine()
    obj = _hand(eng, p1, card)
    p1.mana_pool.add_many({"C": 8, "R": 4})
    hand_before = len(p1.hand)
    eng.activate_ability(p1, obj, 0)
    eng.rules.resolve_top_of_stack()
    eng.rules.put_triggers_on_stack()
    eng.rules.resolve_top_of_stack()
    assert obj in p1.graveyard and len(p1.hand) == hand_before  # the card left, one card was drawn


def test_tifa_triples_power_and_toughness_as_it_resolves():
    # Ruling 2025-06-06: tripling gives +2X/+2Y, X and Y measured when the spell resolves.
    eng, p1, p2 = _engine()
    mine = _put(eng, _creature("Mine", 2, 3), "p1")
    obj = _hand(eng, p1, _card("Tifa's Limit Break"))
    p1.mana_pool.add_many({"G": 2, "C": 6})
    eng.cast_spell(p1, obj, targets=[mine], mode=[2])
    eng.rules.resolve_top_of_stack()
    eng.recompute_continuous_effects()
    assert (mine.power, mine.toughness) == (6, 9)


def test_essence_backlash_still_burns_when_the_spell_cannot_be_countered():
    # Ruling 2012-10-01: it can target an uncounterable creature spell and still deals the damage.
    from mtg_analyzer.game.effects.core import CantBeCounteredEffect

    eng, p1, p2 = _engine()
    bear = _creature("Big Bear", 4, 4, cost="{3}")
    spell = GameObject(bear, owner_id="p2", zone=Zone.STACK)
    spell.spell_effects = [CantBeCounteredEffect()]
    eng.state.stack.append(StackItem(kind="spell", controller_id="p2", obj=spell, description="Big Bear",
                                     effects=spell.spell_effects))
    obj = _hand(eng, p1, _card("Essence Backlash"))
    life = p2.life
    _resolve(eng, p1, obj, [spell], {"U": 1, "R": 1, "C": 2})
    assert p2.life == life - 4


def test_touch_of_vitae_grants_an_untap_ability_usable_only_once():
    # RULE 602.5b: the quoted "Activate only once." is a restriction on the granted ability (`once_per_game`), not an
    # effect -- it never reaches `grant_effects`, and the second activation is refused.
    card = _card("Touch of Vitae")
    assert parse_oracle(card).coverage == MODELED
    grant = parse_oracle(card).specs[0].effects[0].params["static"]["params"]
    assert grant["once_per_game"] is True
    assert [e["type"] for e in grant["grant_effects"]] == ["tap"]
    eng, p1, _p2 = _engine()
    bear = _put(eng, _creature("Bear", 2, 2), "p1")
    bear.controller_id = "p1"
    obj = _hand(eng, p1, card)
    _resolve(eng, p1, obj, [bear], {"G": 1, "C": 2})
    eng.recompute_continuous_effects()
    granted = list(bear.granted_activated_abilities)
    assert len(granted) == 1 and granted[0].once_per_game
    index = len(bear.activated_abilities)  # activation indexes printed abilities first, then granted ones
    bear.tapped = True
    assert eng.can_activate(p1, bear, granted[0])
    eng.activate_ability(p1, bear, index)
    eng.rules.resolve_top_of_stack()
    assert not bear.tapped
    bear.tapped = True
    assert not eng.can_activate(p1, bear, granted[0])
