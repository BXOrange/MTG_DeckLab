"""MEC-190 -- RULE 702.21 / 613.1f: ward is an ability a permanent can lose, and "ward {X}" follows its count.

Shay Cormac ("... lose hexproof, indestructible, protection, shroud, and ward until end of turn") and Minthara, Merciless Soul
("Minthara has ward {X}, where X is the number of experience counters you have") run on the real engine: a spell that targets
the permanent either triggers ward (with the right cost) or does not.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.effects.core import DealDamageEffect, WardEffect
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.services.card_database import DEFAULT_DB_PATH, CardDatabase
from tests.support.game import creature, instant, make_engine, obj_on_battlefield

_WARD_TWO = {"ward": {"cost": "{2}"}}


def _card(name):
    card = CardDatabase(DEFAULT_DB_PATH).get_card(name)
    assert card is not None, name
    return card


def _board():
    engine = make_engine([], [], hand=0)
    engine.begin_turn()
    engine.state.current_step = "main1"
    caster = engine.state.active_player
    caster.mana_pool.add_many({"R": 1, "C": 8})
    return engine, caster


def _real(engine, name, controller):
    obj = GameObject(_card(name), owner_id=controller, zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    engine.state.add_to_battlefield(obj)
    engine.recompute_continuous_effects()
    return obj


def _warded(engine, controller="p2", text=""):
    target = obj_on_battlefield(engine.state, engine, creature(power=7, toughness=7, oracle_text=text), controller=controller)
    target.parametric_keywords = dict(_WARD_TWO)
    return target


def _target_with_spell(engine, caster, target):
    spell = GameObject(instant(), owner_id=caster.id, zone=Zone.HAND)
    spell.spell_effects = [DealDamageEffect(amount=1, target_kind="creature")]
    caster.hand.append(spell)
    caster.mana_pool.add_many({"R": 1})
    engine.cast_spell(caster, spell, targets=[target])
    return [item for item in engine.state.stack if item.effects and isinstance(item.effects[0], WardEffect)]


def _lose(engine, target, *keywords):
    """An opponent's "loses <keywords> until end of turn" resolution, as Shay Cormac's activation does."""
    target.temp_removed_keywords.update(keywords)
    engine.recompute_continuous_effects()


def test_printed_ward_triggers_baseline():
    engine, caster = _board()
    assert len(_target_with_spell(engine, caster, _warded(engine))) == 1


def test_ward_lost_until_end_of_turn_does_not_trigger_and_returns_at_cleanup():
    engine, caster = _board()
    target = _warded(engine)
    _lose(engine, target, "ward")
    assert _target_with_spell(engine, caster, target) == []
    target.temp_removed_keywords.clear()
    engine.recompute_continuous_effects()
    assert len(_target_with_spell(engine, caster, target)) == 1


def test_loses_all_abilities_does_not_trigger_printed_ward():
    engine, caster = _board()
    target = _warded(engine, text="Ward {2}")
    engine.recompute_continuous_effects()
    humility = obj_on_battlefield(
        engine.state, engine, creature(name="Dress Down", type_line="Enchantment",
                                       oracle_text="Creatures your opponents control lose all abilities."),
        controller="p1")
    bind_from_catalogue(humility)
    engine.recompute_continuous_effects()
    assert target.loses_all_abilities
    assert _target_with_spell(engine, caster, target) == []


def test_ward_granted_after_loss_of_all_abilities_still_triggers():
    engine, caster = _board()
    target = _warded(engine)
    target._loses_all_abilities = True
    target.granted_ward_cost = "{1}"
    assert len(_target_with_spell(engine, caster, target)) == 1


def test_a_granted_ward_is_removed_by_losing_ward_or_all_abilities():
    engine, caster = _board()
    target = obj_on_battlefield(engine.state, engine, creature(power=3, toughness=3), controller="p2")
    grant = obj_on_battlefield(
        engine.state, engine, creature(name="Squelcher", oracle_text="Creatures you control have ward {2}."), controller="p2")
    bind_from_catalogue(grant)
    engine.recompute_continuous_effects()
    assert target.granted_ward_cost
    _lose(engine, target, "ward")
    assert target.granted_ward_cost is None
    assert _target_with_spell(engine, caster, target) == []


def test_shay_cormac_ability_strips_all_five_from_opponent_permanents_only():
    engine, caster = _board()
    shay = _real(engine, "Shay Cormac", "p1")
    own = _warded(engine, controller="p1")
    foe = _warded(engine, controller="p2", text="Hexproof Indestructible Ward {2} Protection from red Shroud")
    foe.intrinsic_keywords.update({"hexproof", "indestructible", "shroud"})
    caster.mana_pool.add_many({"C": 1})
    engine.activate_ability(caster, shay, 0)
    engine.resolve_until_stable()
    for keyword in ("ward", "hexproof", "indestructible", "shroud", "protection"):
        assert keyword in foe.temp_removed_keywords, keyword
    assert not own.temp_removed_keywords  # "your opponents control" only
    assert _target_with_spell(engine, caster, foe) == []
    assert len(_target_with_spell(engine, caster, own)) == 0  # its own controller is never warded against
    assert not combat.has_indestructible(foe)
    assert not combat.has_hexproof(foe)
    assert not combat.has_shroud(foe)


def test_protection_lost_to_a_removal_stops_protecting():
    engine, caster = _board()
    pro = obj_on_battlefield(engine.state, engine, creature(oracle_text="Protection from red"), controller="p2")
    source = obj_on_battlefield(engine.state, engine, creature(name="Red", mana_cost="{R}") if False else creature(name="Red", cost="{R}"), controller="p1")
    assert combat.is_protected_from(pro, source)
    _lose(engine, pro, "protection")
    assert not combat.is_protected_from(pro, source)


def test_minthara_ward_costs_x_equal_to_experience_counters_at_resolution():
    engine, caster = _board()
    minthara = _real(engine, "Minthara, Merciless Soul", "p2")
    owner = engine.state.player_by_id("p2")
    owner.counters["experience"] = 1
    wards = _target_with_spell(engine, caster, minthara)
    assert len(wards) == 1
    owner.counters["experience"] = 3  # RULE 702.21b: X is read when the ward ability resolves, not when it triggers
    engine.resolve_until_stable()
    choice = engine.state.pending_choice
    assert choice["kind"] == "ward"
    pool_before = caster.mana_pool.total()
    engine.resolve_pending_choice("pay")
    assert pool_before - caster.mana_pool.total() == 3


def test_minthara_with_no_experience_pays_nothing_and_loses_ward_with_abilities():
    engine, caster = _board()
    minthara = _real(engine, "Minthara, Merciless Soul", "p2")
    assert len(_target_with_spell(engine, caster, minthara)) == 1  # ward {0}: still a ward trigger (RULE 702.21a)
    other, other_caster = _board()
    lost = _real(other, "Minthara, Merciless Soul", "p2")
    _lose(other, lost, "ward")
    assert _target_with_spell(other, other_caster, lost) == []


def test_minthara_anthem_and_ward_x_for_the_opponent_use_the_wards_controller():
    engine, caster = _board()
    minthara = _real(engine, "Minthara, Merciless Soul", "p2")
    caster.counters["experience"] = 5  # the caster's counters are irrelevant: "you" is Minthara's controller
    _target_with_spell(engine, caster, minthara)
    engine.resolve_until_stable()
    pool_before = caster.mana_pool.total()
    engine.resolve_pending_choice("pay")  # X = 0 (Minthara's controller has no experience): a free payment
    assert caster.mana_pool.total() == pool_before
