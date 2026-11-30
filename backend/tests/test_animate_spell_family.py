"""MEC-180 -- Animate Spell: an Aura that enchants an instant or sorcery spell on the stack (RULE 303.4, 702.5a).

The Aura targets the spell as it is cast, attaches to it as it resolves (`RulesEngine._attach_to_stack_spell`,
`ATTACHED_TO_SPELL`), its first ability puts the card onto the battlefield as a creature with power and toughness
equal to its mana value, and when the Aura leaves, the card's owner sacrifices it unless they cast it.
"""

from __future__ import annotations

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.mana.mana_cost import ManaCost

from tests.support.game import creature, instant, make_engine


def _named(name):
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.services.card_database import CardDatabase

    return CardDatabase(DB_PATH).get_card(name)


def _sorcery(name="Big Spell", cost="{2}{R}"):
    return Card(
        id=name, name=name, type_line="Sorcery", mana_cost_string=cost,
        converted_mana_cost=ManaCost.parse(cost).converted_mana_cost, is_sorcery=True,
    )


def _board(spell_card=None):
    """p1 holds Animate Spell and casts ``spell_card`` first; returns (engine, p1, aura, spell_item)."""
    spell_card = spell_card or _sorcery()
    eng = make_engine([_named("Animate Spell"), spell_card], [creature("Filler")], hand=2)
    eng.begin_turn()
    eng.state.current_step = "main1"
    p1 = eng.state.active_player
    aura = next(o for o in p1.hand if o.card.name == "Animate Spell")
    spell = next(o for o in p1.hand if o is not aura)
    bind_from_catalogue(aura)
    p1.mana_pool.add_many({"R": 3, "U": 4})
    item = eng.cast_spell(p1, spell)
    return eng, p1, aura, item


def _cast_aura_on(eng, p1, aura, item):
    return eng.cast_spell(p1, aura, targets=[item])


def test_the_aura_offers_instants_and_sorceries_on_the_stack_but_not_creature_spells():
    from mtg_analyzer.game.targeting import legal_targets, spell_target_specs

    eng, p1, aura, item = _board()
    bear = GameObject(creature("Bear"), owner_id="p1", zone=Zone.HAND)
    bear.intrinsic_keywords.add("flash")
    p1.hand.append(bear)
    p1.mana_pool.add_many({"G": 2})
    bear_item = eng.cast_spell(p1, bear)
    (spec,) = spell_target_specs(aura)
    offered = {t["instance_id"] for t in legal_targets(eng.state, "p1", spec, source=aura)}
    assert offered == {item.obj.instance_id}  # the sorcery, not the creature spell
    assert eng.can_cast(p1, aura)
    # Announcement relies on the offered targets (as for every spell); a creature spell still never hosts the Aura.
    eng.cast_spell(p1, aura, targets=[bear_item])
    eng.rules.resolve_top_of_stack()
    assert aura not in eng.state.battlefield and aura in p1.graveyard
def test_resolving_puts_the_spell_onto_the_battlefield_as_a_creature_with_pt_equal_to_its_mana_value():
    eng, p1, aura, item = _board()
    spell = item.obj
    _cast_aura_on(eng, p1, aura, item)
    eng.resolve_until_stable()

    assert spell in eng.state.battlefield and aura in eng.state.battlefield
    assert not any(i.obj is spell for i in eng.state.stack)  # the spell never resolved
    assert aura.attached_to == spell.instance_id
    eng.recompute_continuous_effects()
    assert spell.is_creature and spell.is_sorcery  # a creature in addition to its other types
    assert (spell.power, spell.toughness) == (3, 3)
    assert spell.controller_id == spell.owner_id == "p1"


def test_x_spell_uses_the_announced_x_for_power_and_toughness():
    x_spell = _sorcery("X Burn", "{X}{R}")
    eng, p1, aura, _ = _board(x_spell)
    # `_board` cast it with X = 0; recast with X = 2 by a fresh board.
    eng = make_engine([_named("Animate Spell"), x_spell], [creature("Filler")], hand=2)
    eng.begin_turn()
    eng.state.current_step = "main1"
    p1 = eng.state.active_player
    aura = next(o for o in p1.hand if o.card.name == "Animate Spell")
    spell = next(o for o in p1.hand if o is not aura)
    bind_from_catalogue(aura)
    p1.mana_pool.add_many({"R": 3, "U": 4})
    item = eng.cast_spell(p1, spell, x=2)
    _cast_aura_on(eng, p1, aura, item)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (spell.power, spell.toughness) == (3, 3)  # mana value 1 + X 2, not the battlefield's X = 0


def test_aura_leaving_sacrifices_the_card_when_the_owner_does_not_cast_it():
    eng, p1, aura, item = _board()
    spell = item.obj
    _cast_aura_on(eng, p1, aura, item)
    eng.resolve_until_stable()

    eng.rules.put_into_graveyard(aura)
    eng.resolve_until_stable()
    assert eng.state.resolution_play_choice is not None  # the owner is offered a cast from the battlefield
    eng.rules.resolve_choice("decline")
    assert spell not in eng.state.battlefield
    assert spell in p1.graveyard


def test_aura_leaving_lets_the_owner_cast_the_card_from_the_battlefield_paying_its_cost():
    eng, p1, aura, item = _board()
    spell = item.obj
    _cast_aura_on(eng, p1, aura, item)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert spell.is_creature

    eng.rules.put_into_graveyard(aura)
    eng.resolve_until_stable()
    p1.mana_pool.add_many({"R": 3})
    eng.play_resolution_card(p1, spell)

    assert any(i.obj is spell for i in eng.state.stack)  # cast from the battlefield, back on the stack
    assert spell not in eng.state.battlefield and spell not in p1.graveyard
    assert not spell.is_creature  # it stopped being a creature as it moved to the stack


def test_the_card_cannot_be_cast_if_it_left_the_battlefield_before_the_aura():
    eng, p1, aura, item = _board()
    spell = item.obj
    _cast_aura_on(eng, p1, aura, item)
    eng.resolve_until_stable()

    eng.rules.put_into_graveyard(spell)  # state-based actions then send the unattached Aura away too
    eng.resolve_until_stable()
    assert aura not in eng.state.battlefield
    assert eng.state.resolution_play_choice is None
    assert spell in p1.graveyard


def test_the_spell_countered_in_response_to_the_trigger_sends_the_aura_to_the_graveyard():
    eng, p1, aura, item = _board()
    spell = item.obj
    _cast_aura_on(eng, p1, aura, item)
    eng.rules.resolve_top_of_stack()  # the Aura resolves; its attach trigger is now on the stack above the spell
    assert aura in eng.state.battlefield and aura.attached_to == spell.instance_id

    eng.rules.counter_spell(item)
    eng.resolve_until_stable()
    assert spell in p1.graveyard and spell not in eng.state.battlefield
    assert aura not in eng.state.battlefield and aura in p1.graveyard  # RULE 704.5m


def test_the_spell_resolving_without_the_trigger_leaves_no_attached_aura():
    eng, p1, aura, item = _board(instant("Cheap Trick", "{R}"))
    _cast_aura_on(eng, p1, aura, item)
    eng.rules.resolve_top_of_stack()
    assert aura.attached_to == item.obj.instance_id
    # RULE 704.5m: the host leaves the stack by any route other than the trigger, so the Aura is not attached to a legal object.
    item.obj.zone = Zone.GRAVEYARD
    eng.state.stack.remove(item)
    p1.graveyard.append(item.obj)
    eng.rules.check_state_based_actions()
    assert aura not in eng.state.battlefield


def test_the_aura_fizzles_when_its_target_spell_is_gone_before_it_resolves():
    eng, p1, aura, item = _board()
    spell = item.obj
    aura_item = _cast_aura_on(eng, p1, aura, item)
    eng.rules.counter_spell(item)  # RULE 608.2b: the only target is now illegal
    assert aura_item in eng.state.stack
    eng.resolve_until_stable()
    assert aura not in eng.state.battlefield and aura in p1.graveyard
    assert spell in p1.graveyard and spell not in eng.state.battlefield
