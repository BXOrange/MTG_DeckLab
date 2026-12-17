"""PAR-339 batch 4, part B -- cost changes of activated abilities and keyword costs.

RULE 601.2f / 602.2b: an activated ability's total cost is its printed cost plus increases, minus reductions (generic only,
never below zero); a change that depends on the chosen targets is judged after they are chosen (RULE 601.2c), and the offer
before that shows the best case for a discount and none for a tax. Every case runs the real card on a real `GameEngine` and
asserts the exact mana the engine would charge, positive and negative."""

from __future__ import annotations

import pytest

from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.test_par339_additional_cast_costs import _card, _engine, _pool, _put, _resolve


def _cost(eng, obj, targets=None, *, kind=None, index=0, player="p1", x=0):
    """The mana `GameEngine._reduced_activation_mana` charges for ``obj``'s ``index``-th (optionally equip) ability."""
    abilities = [a for a in obj.activated_abilities if kind is None or a.attach_kind == kind]
    ability = abilities[index]
    mana = eng._reduced_activation_mana(
        obj, eng._activation_mana_with_x(ability.cost, x), ability.cost, targets=targets, activating_player_id=player,
    )
    return mana.render() or "{0}"


def _cost_value(eng, obj, targets=None, *, kind=None, index=0, player="p1", x=0):
    """The total mana (X included) charged for the ability."""
    abilities = [a for a in obj.activated_abilities if kind is None or a.attach_kind == kind]
    ability = abilities[index]
    return eng._reduced_activation_mana(
        obj, eng._activation_mana_with_x(ability.cost, x), ability.cost, targets=targets, activating_player_id=player,
    ).resolved_value


def _bear(eng, controller="p1", name="Grizzly Bears"):
    return _put(eng, name, controller=controller)


CARDS = (
    "Arm-Mounted Anchor", "Auriok Steelshaper", "Baru, Wurmspeaker", "Belt of Giant Strength", "Cosmos Charger",
    "Doc Aurlock, Grizzled Genius", "Exiled Doomsayer", "Fugitive Codebreaker", "Ghostfire Blade",
    "Glamdring, Foe-hammer // Gleam of Death", "Gloom", "Hylda's Crown of Winter", "Kopala, Warden of Waves",
    "Loreseeker's Stone", "Oppressive Rays", "Raft Security Officer", "Strong Back", "Tezzeret, Betrayer of Flesh",
    "Thaumaton Torpedo", "Wayta, Trainer Prodigy", "Warrior's Blades", "Plate Armor", "Draco",
)


@pytest.mark.parametrize("name", CARDS)
def test_every_claimed_card_is_modeled(name):
    result = parse_oracle(_card(name))
    assert result.coverage == "MODELED", result.unclaimed


class TestOwnAbilityCostChange:
    def test_a_window_gate_discounts_only_inside_the_window(self):
        eng, p1 = _engine()
        crown = _put(eng, "Hylda's Crown of Winter")
        assert eng.state.active_player is p1
        assert _cost(eng, crown) == "{0}"  # {1} less on my turn
        eng.state.active_player_index = 1
        assert _cost(eng, crown) == "{1}"

    def test_the_real_activation_charges_the_reduced_price(self):
        eng, p1 = _engine()
        crown = _put(eng, "Hylda's Crown of Winter")
        victim = _bear(eng, "p2")
        _pool(p1)  # nothing in the pool: the price is {0} on my turn
        eng.activate_ability(p1, crown, 0, targets=[victim])
        _resolve(eng)
        assert victim.tapped and p1.mana_pool.total() == 0

    def test_a_tax_per_card_in_hand(self):
        eng, p1 = _engine()
        stone = _put(eng, "Loreseeker's Stone")
        assert _cost(eng, stone) == "{3}"
        for _ in range(2):
            _put(eng, "Grizzly Bears", zone=Zone.HAND)
        assert _cost(eng, stone) == "{5}"  # {1} more for each of the two cards in hand

    def test_greatest_power_among_wurms_discounts_x_and_never_goes_below_the_coloured_pip(self):
        eng, p1 = _engine()
        baru = _put(eng, "Baru, Wurmspeaker")
        assert _cost(eng, baru) == "{7}{G}"
        _put(eng, "Wurmcoil Engine")  # a 6/6 Wurm, +2/+2 from Baru: X = 8
        eng.recompute_continuous_effects()
        assert _cost(eng, baru) == "{G}"
        _put(eng, "Wurmcoil Engine", controller="p2")  # only Wurms I control count
        assert _cost(eng, baru) == "{G}"

    def test_a_negative_for_wurms_you_do_not_control(self):
        eng, p1 = _engine()
        baru = _put(eng, "Baru, Wurmspeaker")
        _put(eng, "Wurmcoil Engine", controller="p2")
        assert _cost(eng, baru) == "{7}{G}"

    def test_a_game_event_gate(self):
        eng, p1 = _engine()
        torpedo = _put(eng, "Thaumaton Torpedo")
        assert _cost(eng, torpedo) == "{6}"
        ship = _put(eng, "Grizzly Bears")

        def attack(types, subtypes):
            eng.state.fire_event(GameEvent(
                EventType.ATTACKS, player_id="p1", instance_id=ship.instance_id, declared=True,
                defending_player_id="p2", object_types=types, subtypes=subtypes,
            ))
        attack(["creature"], ["bear"])
        assert _cost(eng, torpedo) == "{6}"  # a Bear is no Spacecraft
        attack(["artifact"], ["spacecraft"])
        assert _cost(eng, torpedo) == "{3}"

    def test_the_attack_event_records_the_subtypes_it_was_declared_with(self):
        eng, p1 = _engine()
        bear = _bear(eng)
        while eng.state.current_step != "declare_attackers":
            eng.advance_step()
        eng.declare_attackers(p1, [bear])
        recorded = [e for e in eng.state.event_log if e.type == EventType.ATTACKS and e.get("declared")]
        assert recorded and recorded[-1].get("subtypes") == ["bear"]


class TestTargetDependentOwnCost:
    def test_power_bound_target_gate(self):
        eng, p1 = _engine()
        officer = _put(eng, "Raft Security Officer")  # {2},{T}: tap target creature; {1} less if power <= 3
        small, big = _bear(eng, "p2"), _put(eng, "Wurmcoil Engine", controller="p2")
        assert _cost(eng, officer, [small]) == "{1}"
        assert _cost(eng, officer, [big]) == "{2}"
        assert _cost(eng, officer, None) == "{1}"  # the offer shows the best case

    def test_two_creatures_you_control(self):
        eng, p1 = _engine()
        wayta = _put(eng, "Wayta, Trainer Prodigy")  # {2}{G},{T}: fight; {2} less if it targets two creatures you control
        mine, mine2, theirs = _bear(eng), _bear(eng), _bear(eng, "p2")
        assert _cost(eng, wayta, [mine, mine2]) == "{G}"
        assert _cost(eng, wayta, [mine, theirs]) == "{2}{G}"
        assert _cost(eng, wayta, [theirs]) == "{2}{G}"


class TestEquipCostChanges:
    def test_a_hand_size_gate(self):
        eng, p1 = _engine()
        anchor = _put(eng, "Arm-Mounted Anchor")
        host = _bear(eng)
        assert _cost(eng, anchor, [host], kind="equip") == "{0}"  # no cards in hand: {2} less
        for _ in range(2):
            _put(eng, "Grizzly Bears", zone=Zone.HAND)
        assert _cost(eng, anchor, [host], kind="equip") == "{2}"  # two cards: no reduction
        eng.state.player_by_id("p1").hand.pop()
        assert _cost(eng, anchor, [host], kind="equip") == "{0}"  # one card is "one or fewer"

    def test_the_power_of_the_target_scales_the_discount(self):
        eng, p1 = _engine()
        belt = _put(eng, "Belt of Giant Strength")
        bears, wurm = _bear(eng), _put(eng, "Wurmcoil Engine")
        assert _cost(eng, belt, [bears], kind="equip") == "{8}"
        assert _cost(eng, belt, [wurm], kind="equip") == "{4}"

    def test_colorless_target_gate(self):
        eng, p1 = _engine()
        blade = _put(eng, "Ghostfire Blade")
        colourless, green = _put(eng, "Wurmcoil Engine"), _bear(eng)
        assert _cost(eng, blade, [colourless], kind="equip") == "{1}"
        assert _cost(eng, blade, [green], kind="equip") == "{3}"

    def test_steelshaper_lowers_only_my_equip_costs(self):
        eng, p1 = _engine()
        _put(eng, "Auriok Steelshaper")
        mine, theirs = _put(eng, "Loxodon Warhammer"), _put(eng, "Loxodon Warhammer", controller="p2")
        host = _bear(eng)
        assert _cost(eng, mine, [host], kind="equip") == "{2}"
        assert _cost(eng, theirs, [host], kind="equip", player="p2") == "{3}"

    def test_strong_back_discounts_equips_that_target_the_enchanted_creature(self):
        eng, p1 = _engine()
        host, other = _bear(eng), _bear(eng)
        aura = _put(eng, "Strong Back")
        aura.attached_to = host.instance_id
        sword = _put(eng, "Loxodon Warhammer")
        assert _cost(eng, sword, [host], kind="equip") == "{0}"  # {3} less, never below zero
        assert _cost(eng, sword, [other], kind="equip") == "{3}"

    def test_strong_back_discounts_aura_spells_that_target_the_enchanted_creature(self):
        eng, p1 = _engine()
        host, other = _bear(eng), _bear(eng)
        aura = _put(eng, "Strong Back")
        aura.attached_to = host.instance_id
        spell = _put(eng, "Strong Back", zone=Zone.HAND)  # {1}{G}
        assert eng.effective_cast_cost(p1, spell, targets=[host]).render() == "{G}"  # {3} less than {2}{G}: the pip stays
        assert eng.effective_cast_cost(p1, spell, targets=[other]).render() == "{2}{G}"


class TestStaticsOverAClassOfAbilities:
    def test_gloom_taxes_activated_abilities_of_white_enchantments_only(self):
        eng, p1 = _engine()
        armistice = _put(eng, "Armistice")  # a white enchantment: {3}{W}{W}
        seal = _put(eng, "Seal of Fire")  # a red enchantment, no mana in its cost
        oracle = _put(eng, "Oracle of Nectars")  # white, but a creature
        assert _cost(eng, armistice) == "{3}{W}{W}"
        _put(eng, "Gloom")
        assert _cost(eng, armistice) == "{6}{W}{W}"
        assert _cost(eng, seal) == "{0}"
        assert _cost_value(eng, oracle, x=2) == 2

    def test_oppressive_rays_taxes_the_enchanted_creatures_abilities(self):
        eng, p1 = _engine()
        host = _put(eng, "Oracle of Nectars")  # {X},{T}: gain X life
        other = _put(eng, "Oracle of Nectars")
        rays = _put(eng, "Oppressive Rays")
        rays.attached_to = host.instance_id
        assert _cost_value(eng, host, x=2) == 5  # X=2 plus {3}
        assert _cost_value(eng, other, x=2) == 2

    def test_kopala_taxes_opponents_abilities_that_target_my_merfolk(self):
        eng, p1 = _engine()
        _put(eng, "Kopala, Warden of Waves")
        merfolk = _put(eng, "Merfolk of the Pearl Trident")
        stranger = _bear(eng)
        crown = _put(eng, "Hylda's Crown of Winter", controller="p2")
        eng.state.active_player_index = 1
        assert _cost(eng, crown, [merfolk], player="p2") == "{2}"  # {1} printed, {1} less on its turn, {2} more
        assert _cost(eng, crown, [stranger], player="p2") == "{0}"

    def test_kopala_leaves_my_own_abilities_alone(self):
        eng, p1 = _engine()
        _put(eng, "Kopala, Warden of Waves")
        merfolk = _put(eng, "Merfolk of the Pearl Trident")
        crown = _put(eng, "Hylda's Crown of Winter")
        assert _cost(eng, crown, [merfolk]) == "{0}"

    def test_tezzeret_discounts_only_the_first_artifact_ability_each_turn(self):
        eng, p1 = _engine()
        _put(eng, "Tezzeret, Betrayer of Flesh")
        stone = _put(eng, "Loreseeker's Stone")
        assert _cost(eng, stone) == "{1}"  # {3} - {2}
        _pool(p1, C=3)
        eng.activate_ability(p1, stone, 0)
        assert p1.mana_pool.total() == 2  # paid {1} of the three
        stone.tapped = False
        assert _cost(eng, stone) == "{3}"  # the second one this turn is full price


class TestKeywordCosts:
    def _face_down(self, eng, name, kind="morph"):
        obj = _put(eng, name)
        eng.rules.turn_face_down(obj, kind)
        return obj

    def _turn_up_label(self, eng, p1, obj):
        [action] = eng.turn_face_up_actions(p1, obj)
        return action["cost_label"]

    def test_morph_costs_cost_two_more_for_every_player(self):
        eng, p1 = _engine()
        mine = self._face_down(eng, "Aphetto Exterminator")  # Morph {3}{B}
        _pool(p1, B=1, C=3)
        assert self._turn_up_label(eng, p1, mine) == "{3}{B}"
        _put(eng, "Exiled Doomsayer", controller="p2")  # "all morph costs", an opponent's permanent included
        _pool(p1, B=1, C=4)
        assert eng.turn_face_up_actions(p1, mine) == []  # {5}{B} is out of reach
        _pool(p1, B=1, C=5)
        eng.turn_face_up(p1, mine)
        assert mine.face_down is False and p1.mana_pool.total() == 0

    def test_doomsayer_leaves_the_face_down_cast_alone(self):
        eng, p1 = _engine()
        _put(eng, "Exiled Doomsayer")
        card = _put(eng, "Aphetto Exterminator", zone=Zone.HAND)
        _pool(p1, C=3)
        [offer] = [a for a in eng.legal_actions(p1) if a["type"] == "cast_spell" and a.get("face") == "face_down"
                   and a["instance_id"] == card.instance_id]
        assert offer["cost_label"] == "{3}"  # "This doesn't affect the cost to cast creature spells face down"

    def test_disguise_cost_is_reduced_per_instant_and_sorcery_in_the_graveyard(self):
        eng, p1 = _engine()
        coder = self._face_down(eng, "Fugitive Codebreaker", "disguise")  # Disguise {5}{R}
        _pool(p1, R=1, C=5)
        assert self._turn_up_label(eng, p1, coder) == "{5}{R}"
        for name in ("Lightning Bolt", "Divination", "Grizzly Bears"):
            p1.add_to_zone(_put(eng, name, zone=Zone.HAND), Zone.GRAVEYARD)
        _pool(p1, R=1, C=3)  # two instants/sorceries: {5}{R} - {2} = {3}{R}
        assert self._turn_up_label(eng, p1, coder) == "{3}{R}"
        eng.turn_face_up(p1, coder)
        assert coder.face_down is False and p1.mana_pool.total() == 0

    def test_plotting_costs_two_less_for_my_cards_only(self):
        eng, p1 = _engine()
        alchemist = _put(eng, "Aloe Alchemist", zone=Zone.HAND)  # Plot {1}{G}
        assert eng._plot_action_cost(p1, alchemist).render() == "{1}{G}"
        _put(eng, "Doc Aurlock, Grizzled Genius")
        assert eng._plot_action_cost(p1, alchemist).render() == "{G}"
        theirs = _put(eng, "Aloe Alchemist", controller="p2", zone=Zone.HAND)
        assert eng._plot_action_cost(eng.state.player_by_id("p2"), theirs).render() == "{1}{G}"
        _pool(p1, G=1)
        eng.plot(p1, alchemist)
        assert p1.mana_pool.total() == 0 and alchemist.zone == Zone.EXILE

    def test_foretelling_costs_one_less_and_works_on_any_turn(self):
        eng, p1 = _engine()
        crush = _put(eng, "Crush the Weak", zone=Zone.HAND)
        eng.state.active_player_index = 1  # the opponent's turn
        _pool(p1, C=2)
        assert not eng.can_foretell(p1, crush)
        charger = _put(eng, "Cosmos Charger")
        assert eng._foretell_action_cost(p1, crush).render() == "{1}"
        assert eng.can_foretell(p1, crush)
        _pool(p1, C=1)
        eng.foretell(p1, crush)
        assert p1.mana_pool.total() == 0 and crush.foretold
        del charger

    def test_an_opponents_charger_gives_me_nothing(self):
        eng, p1 = _engine()
        crush = _put(eng, "Crush the Weak", zone=Zone.HAND)
        _put(eng, "Cosmos Charger", controller="p2")
        assert eng._foretell_action_cost(p1, crush).render() == "{2}"


class TestSpellSide:
    def test_glamdring_discounts_instants_and_sorceries_by_the_equipped_creatures_power(self):
        eng, p1 = _engine()
        glamdring = _put(eng, "Glamdring, Foe-hammer // Gleam of Death")
        host = _bear(eng)
        bolt = _put(eng, "Divination", zone=Zone.HAND)  # {2}{U}
        assert eng.effective_cast_cost(p1, bolt).render() == "{2}{U}"  # nothing equipped
        glamdring.attached_to = host.instance_id
        eng.recompute_continuous_effects()
        assert eng.effective_cast_cost(p1, bolt).render() == "{U}"  # power 2 takes the two generic
        creature = _put(eng, "Grizzly Bears", zone=Zone.HAND)
        assert eng.effective_cast_cost(p1, creature).render() == "{1}{G}"  # not an instant or sorcery


class TestEndOfUpkeepPayment:
    def test_draco_pays_less_per_basic_land_type(self):
        eng, p1 = _engine()
        draco = _put(eng, "Draco")
        for land in ("Island", "Swamp"):
            _put(eng, land)
        _pool(p1, C=6)
        from mtg_analyzer.game.effects.life_sacrifice import SacrificeUnlessPayEffect
        effect = SacrificeUnlessPayEffect(cost="{10}", source=draco, generic=2, per="basic_land_types_among_lands_you_control")
        assert effect.reduction_generic == 2
        # Two basic land types: {10} - {4} = {6}; the payment is requested for exactly that.
        asked = []
        eng.rules._request_sacrifice_unless_pay = eng._request_sacrifice_unless_pay = (
            lambda player, cost, subject: asked.append(cost.mana.render()))
        effect.apply(eng.rules.context)
        assert asked == ["{6}"]


class TestCarthTheLion:
    def _loyalty(self, eng, walker, index):
        abilities = [a for a in walker.activated_abilities if a.cost.loyalty is not None]
        return eng._cost_with_additions(walker, abilities[index].cost).loyalty

    def test_every_loyalty_ability_gets_an_extra_plus_one(self):
        eng, p1 = _engine()
        walker = _put(eng, "Tezzeret, Betrayer of Flesh")  # +1, -2, -6
        assert [self._loyalty(eng, walker, i) for i in range(3)] == [1, -2, -6]
        _put(eng, "Carth the Lion")
        assert [self._loyalty(eng, walker, i) for i in range(3)] == [2, -1, -5]

    def test_it_is_paid_when_the_ability_is_activated(self):
        eng, p1 = _engine()
        walker = _put(eng, "Tezzeret, Betrayer of Flesh")
        artifact = _put(eng, "Loreseeker's Stone")
        _put(eng, "Carth the Lion")
        start = walker.loyalty
        eng.activate_ability(p1, walker, [a for a in walker.activated_abilities].index(
            [a for a in walker.activated_abilities if a.cost.loyalty == -2][0]), targets=[artifact])
        assert walker.loyalty == start - 1  # -2 and the extra +1

    def test_an_opponents_walker_is_untouched(self):
        eng, p1 = _engine()
        _put(eng, "Carth the Lion")
        theirs = _put(eng, "Tezzeret, Betrayer of Flesh", controller="p2")
        assert self._loyalty(eng, theirs, 0) == 1
