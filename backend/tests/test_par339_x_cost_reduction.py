"""PAR-339 batch 4, part A -- a generic cost reduction applies to the mana an announced {X} became.

RULE 601.2f: the total cost is the printed cost plus increases, minus reductions; a reduction lowers generic mana only,
never a coloured pip, never below zero. RULE 107.3f: once X is announced it is generic mana of that total. Every case runs
real cards on a real `GameEngine` and funds exactly the discounted price, so a missing discount means the cast fails and
a missing floor/tax means mana is left over or short."""

from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.models.mana.mana_cost import ManaCost
from tests.test_par339_additional_cast_costs import _engine, _offer, _pool, _put, _resolve


def _cast_blaze(eng, p1, x, **mana):
    spell = _put(eng, "Blaze", zone=Zone.HAND)  # {X}{R}
    _pool(p1, **mana)
    eng.cast_spell(p1, spell, x=x, targets=[eng.state.player_by_id("p2")])
    return spell


class TestGoblinElectromancerBlaze:
    def test_x_zero_costs_only_the_red_pip(self):
        eng, p1 = _engine()
        _put(eng, "Goblin Electromancer")
        spell = _put(eng, "Blaze", zone=Zone.HAND)
        # {X}{R} with X=0 has no generic mana to reduce: a reduction never touches the coloured pip.
        assert eng.effective_cast_cost(p1, spell, x=0).render() == "{X}{R}"
        _pool(p1, R=1)
        eng.cast_spell(p1, spell, x=0, targets=[eng.state.player_by_id("p2")])
        assert p1.mana_pool.total() == 0 and spell.zone == Zone.STACK

    def test_x_four_costs_one_less_in_total(self):
        eng, p1 = _engine()
        _put(eng, "Goblin Electromancer")
        spell = _put(eng, "Blaze", zone=Zone.HAND)
        cost = eng.effective_cast_cost(p1, spell, x=4)
        assert cost.resolved_value == 4 and cost.has_variable  # {4}{R} - {1}: X mana 3 plus the pip
        _pool(p1, R=1, C=2)  # one short of the full price {4}{R}, one short of the discounted {3}{R}
        assert not eng.can_cast(p1, spell, x=4)
        _pool(p1, R=1, C=3)
        eng.cast_spell(p1, spell, x=4, targets=[eng.state.player_by_id("p2")])
        assert p1.mana_pool.total() == 0
        _resolve(eng)
        assert eng.state.player_by_id("p2").life == eng.state.player_by_id("p2").starting_life - 4  # X stays 4

    def test_without_the_electromancer_the_full_price_is_asked(self):
        eng, p1 = _engine()
        spell = _put(eng, "Blaze", zone=Zone.HAND)
        _pool(p1, R=1, C=3)
        assert not eng.can_cast(p1, spell, x=4)

    def test_the_offer_lets_the_larger_x_through(self):
        eng, p1 = _engine()
        _put(eng, "Goblin Electromancer")
        spell = _put(eng, "Blaze", zone=Zone.HAND)
        _pool(p1, R=1, C=3)  # 4 mana: without the discount X tops out at 3
        assert _offer(eng, p1, spell)["max_x"] == 4
        assert eng.max_affordable_x(p1, spell) == 4


class TestMarchOfWretchedSorrow:
    def _setup(self, exiled):
        eng, p1 = _engine()
        spell = _put(eng, "March of Wretched Sorrow", zone=Zone.HAND)  # {X}{B}
        black = [_put(eng, "Dark Ritual", zone=Zone.HAND) for _ in range(exiled)]
        target = _put(eng, "Grizzly Bears", controller="p2")
        return eng, p1, spell, black, target

    def test_partial_discount_pays_the_rest(self):
        eng, p1, spell, black, target = self._setup(1)
        _pool(p1, B=1, C=2)  # X=5: {5}{B} - {2} = {3}{B}; one short of that
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, x=5, targets=[target], hand_card_choices=[black[0].instance_id])
        assert spell.zone == Zone.HAND and black[0].zone == Zone.HAND and p1.mana_pool.total() == 3
        _pool(p1, B=1, C=3)
        eng.cast_spell(p1, spell, x=5, targets=[target], hand_card_choices=[black[0].instance_id])
        assert p1.mana_pool.total() == 0 and black[0].zone == Zone.EXILE

    def test_an_excess_discount_never_goes_below_zero(self):
        eng, p1, spell, black, target = self._setup(3)
        _pool(p1, B=1)  # X=2: {2}{B} - {6} = {B}: the surplus is lost, the black pip stays
        eng.cast_spell(p1, spell, x=2, targets=[target], hand_card_choices=[b.instance_id for b in black])
        assert p1.mana_pool.total() == 0 and all(b.zone == Zone.EXILE for b in black)

    def test_the_discount_does_not_remove_the_coloured_pip(self):
        eng, p1, spell, black, target = self._setup(3)
        _pool(p1, C=3)  # {2}{B} - {6}: all the generic is gone, the black pip still needs black mana
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, x=2, targets=[target], hand_card_choices=[b.instance_id for b in black])
        assert spell.zone == Zone.HAND and p1.mana_pool.total() == 3


class TestTaxesAndFloors:
    def test_a_tax_on_an_x_spell_adds_to_the_total(self):
        eng, p1 = _engine()
        _put(eng, "Sphere of Resistance")  # spells cost {1} more
        spell = _put(eng, "Blaze", zone=Zone.HAND)
        assert eng.effective_cast_cost(p1, spell, x=4).resolved_value == 6
        _pool(p1, R=1, C=4)
        assert not eng.can_cast(p1, spell, x=4)
        _pool(p1, R=1, C=5)
        eng.cast_spell(p1, spell, x=4, targets=[eng.state.player_by_id("p2")])
        assert p1.mana_pool.total() == 0

    def test_tax_and_reduction_net_out_on_x(self):
        eng, p1 = _engine()
        _put(eng, "Sphere of Resistance")
        _put(eng, "Goblin Electromancer")
        spell = _put(eng, "Blaze", zone=Zone.HAND)
        assert eng.effective_cast_cost(p1, spell, x=4).resolved_value == 5  # {4}{R} +1 -1

    def test_a_floor_counts_the_announced_x(self):
        eng, p1 = _engine()
        _put(eng, "Trinisphere")
        spell = _put(eng, "Blaze", zone=Zone.HAND)
        # RULE 601.2f / 107.3f: X=4 already makes five mana, Trinisphere adds nothing; X=0 is {R}, three mana is the floor.
        assert eng.effective_cast_cost(p1, spell, x=4).resolved_value == 5
        assert eng.effective_cast_cost(p1, spell, x=0).resolved_value == 3
        _pool(p1, R=1, C=2)
        eng.cast_spell(p1, spell, x=2, targets=[eng.state.player_by_id("p2")])  # {2}{R} = three mana, no floor top-up
        assert p1.mana_pool.total() == 0


class TestActivatedAbilityWithX:
    def test_heartstone_reduces_an_x_activation_but_keeps_one_mana(self):
        eng, p1 = _engine()
        _put(eng, "Heartstone")  # activated abilities of creatures cost {1} less, never below one mana
        nectars = _put(eng, "Oracle of Nectars")  # {X}, {T}: you gain X life
        life = p1.life
        _pool(p1, C=3)  # X=4 costs {3} with the reduction
        eng.activate_ability(p1, nectars, 0, x=4)
        assert p1.mana_pool.total() == 0
        _resolve(eng)
        assert p1.life == life + 4

    def test_the_offer_shows_the_larger_x(self):
        eng, p1 = _engine()
        _put(eng, "Heartstone")
        nectars = _put(eng, "Oracle of Nectars")
        _pool(p1, C=3)
        offer = next(a for a in eng.legal_actions(p1) if a["type"] == "activate_ability" and a["instance_id"] == nectars.instance_id)
        assert offer["max_x"] == 4

    def test_the_floor_of_one_mana_holds_for_a_small_x(self):
        eng, p1 = _engine()
        _put(eng, "Heartstone")
        nectars = _put(eng, "Oracle of Nectars")
        ability = nectars.activated_abilities[0]
        reduced = eng._reduced_activation_mana(nectars, ability.cost.mana.with_x(1), ability.cost, activating_player_id="p1")
        assert reduced.resolved_value == 1  # {1} - {1} would be free; the floor keeps one mana

    def test_x_mana_spent_only_on_one_colour_is_not_reduced(self):
        eng, p1 = _engine()
        _put(eng, "Heartstone")
        rats = _put(eng, "Crypt Rats")  # {X}: spend only black mana on X
        ability = rats.activated_abilities[0]
        mana = eng._reduced_activation_mana(
            rats, eng._activation_mana_with_x(ability.cost, 3), ability.cost, activating_player_id="p1",
        )
        assert mana.render() == "{B}{B}{B}"


def test_reduce_generic_reaches_x_but_never_the_coloured_pips():
    cost = ManaCost.parse("{X}{R}").with_x(4)
    assert cost.reduce_generic(1).resolved_value == 4
    assert cost.reduce_generic(10).render() == "{X}{R}" and cost.reduce_generic(10).resolved_value == 1
    colored = ManaCost.parse("{X}{R}").with_x_colored(4, "R")
    assert colored.reduce_generic(2).resolved_value == 5  # X spent only on red is not generic mana
