"""PAR-339 batch 3 -- mandatory additional costs to cast a spell, from the shared cost grammar (RULE 601.2b, 601.2f-h, 118.8).

Every claimed card runs on a real `GameEngine`: the cost gates castability in `legal_actions` and in `cast_spell`, is paid
as the spell is cast (no stack, nothing to respond to), is paid also when the spell is cast without paying its mana cost,
and a spell whose cost cannot be paid cannot be cast. The caster picks the objects that pay.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH


def _card(name):
    card = CardDatabase(DEFAULT_DB_PATH).get_card(name)
    if card is None:
        pytest.skip(f"{name!r} not present in the local card cache")
    return card


def _engine():
    filler = _card("Grizzly Bears")
    eng = GameEngine.new_game([("p1", "Alice", [filler] * 10), ("p2", "Bob", [filler] * 10)], starting_hand=0)
    while eng.state.current_phase != "precombat_main":
        eng.advance_step()
    return eng, eng.state.player_by_id("p1")


def _put(eng, name, controller="p1", zone=Zone.BATTLEFIELD, tapped=False):
    obj = GameObject(_card(name), owner_id=controller, zone=zone)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    if zone == Zone.BATTLEFIELD:
        eng.state.add_to_battlefield(obj)
        obj.tapped = tapped
    else:
        eng.state.player_by_id(controller).add_to_zone(obj, zone)
    return obj


def _fund(player):
    for colour in "WUBRG":
        player.mana_pool.add(colour, 6)
    player.mana_pool.add("C", 6)


def _resolve(eng):
    eng.resolve_until_stable()
    while eng.state.stack:
        eng.rules.resolve_top_of_stack()
        eng.resolve_until_stable()


def _free(eng, spell):
    """RULE 118.9: a "you may cast it without paying its mana cost" permission (additional costs still apply)."""
    eng.state.free_cast_instance_ids.add(spell.instance_id)


def _locked(eng, player, spell):
    """RULE 601.2b: an unpayable additional cost keeps the spell out of `legal_actions` (or marks its offer locked)."""
    offer = _offer(eng, player, spell)
    return offer is None or bool(offer.get("locked"))


def _offer(eng, player, spell):
    return next((a for a in eng.legal_actions(player) if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id),
                None)


CARDS = (
    "Explosive Singularity", "Hierophant Bio-Titan", "March of Wretched Sorrow",
    "Aether Tide", "Bankrupt in Blood", "Fear of Exposure", "Fodder Launch", "Gaze of Justice", "Goblin Grenade",
    "Guardian of the Great Door", "Lethal Sting", "Magmatic Insight", "Necrotic Fumes", "Phyrexian Tribute",
    "Processor Assault", "Ruthless Disposal", "Scarscale Ritual", "Scorched Earth", "Shared Discovery",
    "Surge of Strength", "Warlord's Elite", "Hulk's Thunderclap",
)


@pytest.mark.parametrize("name", CARDS)
def test_every_claimed_card_is_modeled(name):
    assert parse_oracle(_card(name)).modeled is True


class TestSacrificeCosts:
    def test_two_creatures_are_sacrificed_as_the_spell_is_cast(self):
        eng, p1 = _engine()
        spell = _put(eng, "Bankrupt in Blood", zone=Zone.HAND)
        bears = [_put(eng, "Grizzly Bears") for _ in range(3)]
        _fund(p1)
        picks = [bears[2].instance_id, bears[0].instance_id]
        eng.cast_spell(p1, spell, sacrifice_choices=picks)
        # RULE 601.2h: paid while casting -- the spell is still on the stack and nothing else could respond.
        assert eng.state.stack and spell.zone == Zone.STACK
        assert bears[0].zone == bears[2].zone == Zone.GRAVEYARD and bears[1].zone == Zone.BATTLEFIELD
        before = len(p1.hand)
        _resolve(eng)
        assert len(p1.hand) == before + 3

    def test_one_creature_is_not_enough_and_the_offer_is_locked(self):
        eng, p1 = _engine()
        spell = _put(eng, "Bankrupt in Blood", zone=Zone.HAND)
        bear = _put(eng, "Grizzly Bears")
        _fund(p1)
        assert _locked(eng, p1, spell)
        assert not eng.can_cast(p1, spell)
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell)
        assert spell.zone == Zone.HAND and bear.zone == Zone.BATTLEFIELD

    def test_an_opponents_creatures_cannot_pay(self):
        eng, p1 = _engine()
        spell = _put(eng, "Bankrupt in Blood", zone=Zone.HAND)
        _put(eng, "Grizzly Bears")
        mine, theirs = _put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears", controller="p2")
        _fund(p1)
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, sacrifice_choices=[mine.instance_id, theirs.instance_id])
        assert theirs.zone == Zone.BATTLEFIELD and spell.zone == Zone.HAND

    def test_a_goblin_pays_and_a_bear_does_not(self):
        eng, p1 = _engine()
        spell = _put(eng, "Goblin Grenade", zone=Zone.HAND)
        bear = _put(eng, "Grizzly Bears")
        _fund(p1)
        assert not eng.can_cast(p1, spell)
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, targets=[eng.state.player_by_id("p2")], sacrifice_choices=[bear.instance_id])
        goblin = _put(eng, "Goblin Piker")
        assert eng.can_cast(p1, spell)
        eng.cast_spell(p1, spell, targets=[eng.state.player_by_id("p2")], sacrifice_choices=[goblin.instance_id])
        assert goblin.zone == Zone.GRAVEYARD and bear.zone == Zone.BATTLEFIELD
        _resolve(eng)
        assert eng.state.player_by_id("p2").life == eng.state.player_by_id("p2").starting_life - 5

    def test_the_sacrifice_is_paid_when_the_mana_cost_is_not(self):
        eng, p1 = _engine()
        spell = _put(eng, "Fodder Launch", zone=Zone.HAND)
        goblin = _put(eng, "Goblin Piker")
        _free(eng, spell)
        eng.cast_spell(p1, spell, free=True, targets=[_put(eng, "Grizzly Bears", controller="p2")],
                       sacrifice_choices=[goblin.instance_id])
        assert goblin.zone == Zone.GRAVEYARD  # RULE 118.9: a free cast still pays every additional cost

    def test_the_free_cast_of_an_unpayable_cost_is_refused(self):
        eng, p1 = _engine()
        spell = _put(eng, "Bankrupt in Blood", zone=Zone.HAND)
        _free(eng, spell)
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, free=True)
        assert spell.zone == Zone.HAND


class TestDiscardCosts:
    def test_a_land_card_is_discarded_and_other_cards_cannot_pay(self):
        eng, p1 = _engine()
        spell = _put(eng, "Magmatic Insight", zone=Zone.HAND)
        bear = _put(eng, "Grizzly Bears", zone=Zone.HAND)
        _fund(p1)
        assert not eng.can_cast(p1, spell)
        assert _locked(eng, p1, spell)
        island = _put(eng, "Island", zone=Zone.HAND)
        offer = _offer(eng, p1, spell)
        assert not offer.get("locked")
        assert [o["instance_id"] for o in offer["discard_cost"]["options"]] == [island.instance_id]
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, discard_choices=[bear.instance_id])
        eng.cast_spell(p1, spell, discard_choices=[island.instance_id])
        assert island.zone == Zone.GRAVEYARD and bear.zone == Zone.HAND

    def test_red_or_green_card_pays_a_blue_card_does_not(self):
        eng, p1 = _engine()
        spell = _put(eng, "Surge of Strength", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears")
        blue = _put(eng, "Air Elemental", zone=Zone.HAND)
        _fund(p1)
        assert not eng.can_cast(p1, spell)
        red = _put(eng, "Lightning Bolt", zone=Zone.HAND)
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, targets=[target], discard_choices=[blue.instance_id])
        eng.cast_spell(p1, spell, targets=[target], discard_choices=[red.instance_id])
        assert red.zone == Zone.GRAVEYARD and blue.zone == Zone.HAND

    def test_green_card_also_pays(self):
        eng, p1 = _engine()
        spell = _put(eng, "Surge of Strength", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears")
        green = _put(eng, "Grizzly Bears", zone=Zone.HAND)
        _fund(p1)
        eng.cast_spell(p1, spell, targets=[target], discard_choices=[green.instance_id])
        assert green.zone == Zone.GRAVEYARD

    def test_x_creature_cards_are_discarded_for_x_creatures_returned(self):
        eng, p1 = _engine()
        spell = _put(eng, "Aether Tide", zone=Zone.HAND)
        theirs = [_put(eng, "Grizzly Bears", controller="p2") for _ in range(2)]
        creatures = [_put(eng, "Grizzly Bears", zone=Zone.HAND) for _ in range(2)]
        land = _put(eng, "Island", zone=Zone.HAND)
        _fund(p1)
        offer = _offer(eng, p1, spell)
        assert offer["has_x"] and offer["max_x"] == 2  # two creature cards in hand bound X, the land is not one
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, x=2, targets=theirs, discard_choices=[creatures[0].instance_id, land.instance_id])
        eng.cast_spell(p1, spell, x=2, targets=theirs, discard_choices=[c.instance_id for c in creatures])
        assert all(c.zone == Zone.GRAVEYARD for c in creatures) and land.zone == Zone.HAND
        _resolve(eng)
        assert all(t.zone == Zone.HAND for t in theirs)

    def test_x_larger_than_the_creature_cards_in_hand_is_refused(self):
        eng, p1 = _engine()
        spell = _put(eng, "Scorched Earth", zone=Zone.HAND)
        _put(eng, "Island", zone=Zone.HAND)
        _fund(p1)
        assert not eng.can_cast(p1, spell, x=2)
        assert eng.can_cast(p1, spell, x=1)

    def test_discard_and_sacrifice_are_both_paid(self):
        eng, p1 = _engine()
        spell = _put(eng, "Ruthless Disposal", zone=Zone.HAND)
        victims = [_put(eng, "Grizzly Bears", controller="p2") for _ in range(2)]
        bear = _put(eng, "Grizzly Bears")
        _fund(p1)
        assert not eng.can_cast(p1, spell)  # no card to discard
        card = _put(eng, "Island", zone=Zone.HAND)
        assert eng.can_cast(p1, spell)
        bear.zone = Zone.BATTLEFIELD
        eng.cast_spell(p1, spell, targets=victims, discard_choices=[card.instance_id], sacrifice_choice=bear.instance_id)
        assert card.zone == Zone.GRAVEYARD and bear.zone == Zone.GRAVEYARD

    def test_discard_and_sacrifice_need_both_halves(self):
        eng, p1 = _engine()
        spell = _put(eng, "Ruthless Disposal", zone=Zone.HAND)
        _put(eng, "Island", zone=Zone.HAND)
        _fund(p1)
        assert not eng.can_cast(p1, spell)  # a card, but no creature to sacrifice


class TestTapCosts:
    def test_only_untapped_white_creatures_pay(self):
        eng, p1 = _engine()
        spell = _put(eng, "Gaze of Justice", zone=Zone.HAND)
        whites = [_put(eng, "Savannah Lions") for _ in range(2)]
        green = _put(eng, "Grizzly Bears")
        _fund(p1)
        assert not eng.can_cast(p1, spell)
        third = _put(eng, "Savannah Lions", tapped=True)
        assert not eng.can_cast(p1, spell)  # the tapped one does not count
        third.tapped = False
        offer = _offer(eng, p1, spell)
        assert not offer.get("locked")
        assert {o["instance_id"] for o in offer["tap_cost"]["options"]} == {w.instance_id for w in whites + [third]}
        target = _put(eng, "Grizzly Bears", controller="p2", tapped=True)
        eng.cast_spell(p1, spell, targets=[target], tap_choices=[w.instance_id for w in whites + [third]])
        assert all(w.tapped for w in whites + [third]) and not green.tapped

    def test_creatures_and_or_lands_mix_and_an_opponents_permanents_do_not_count(self):
        eng, p1 = _engine()
        spell = _put(eng, "Fear of Exposure", zone=Zone.HAND)
        _put(eng, "Grizzly Bears", controller="p2")
        _put(eng, "Forest", controller="p2")
        _fund(p1)
        bear = _put(eng, "Grizzly Bears")
        assert not eng.can_cast(p1, spell)
        forest = _put(eng, "Forest")
        assert eng.can_cast(p1, spell)
        art = _put(eng, "Sol Ring")  # an artifact is not "creatures and/or lands"
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, targets=[], tap_choices=[bear.instance_id, art.instance_id])
        assert not bear.tapped
        eng.cast_spell(p1, spell, tap_choices=[bear.instance_id, forest.instance_id])
        assert bear.tapped and forest.tapped

    def test_artifacts_creatures_and_or_lands(self):
        eng, p1 = _engine()
        spell = _put(eng, "Guardian of the Great Door", zone=Zone.HAND)
        _fund(p1)
        mix = [_put(eng, "Sol Ring"), _put(eng, "Grizzly Bears"), _put(eng, "Forest")]
        assert not eng.can_cast(p1, spell)
        mix.append(_put(eng, "Mountain"))
        assert eng.can_cast(p1, spell)
        _put(eng, "Pacifism")  # an enchantment never counts
        eng.cast_spell(p1, spell, tap_choices=[o.instance_id for o in mix])
        assert all(o.tapped for o in mix)

    def test_four_creatures_and_the_free_cast(self):
        eng, p1 = _engine()
        spell = _put(eng, "Shared Discovery", zone=Zone.HAND)
        bears = [_put(eng, "Grizzly Bears") for _ in range(3)]
        _free(eng, spell)
        assert not eng.can_cast(p1, spell, free=True)
        bears.append(_put(eng, "Grizzly Bears"))
        eng.cast_spell(p1, spell, free=True, tap_choices=[b.instance_id for b in bears])
        assert all(b.tapped for b in bears)  # RULE 118.9: the cost is paid although no mana is


class TestOtherCosts:
    def test_exile_a_creature_you_control(self):
        eng, p1 = _engine()
        spell = _put(eng, "Necrotic Fumes", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears", controller="p2")
        _fund(p1)
        assert not eng.can_cast(p1, spell)
        mine = [_put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears")]
        offer = _offer(eng, p1, spell)
        assert offer["sacrifice_count_cost"]["verb"] == "exile"
        eng.cast_spell(p1, spell, targets=[target], sacrifice_choices=[mine[1].instance_id])
        assert mine[1].zone == Zone.EXILE and mine[0].zone == Zone.BATTLEFIELD

    def test_the_exile_cost_refuses_an_opponents_creature(self):
        eng, p1 = _engine()
        spell = _put(eng, "Necrotic Fumes", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears", controller="p2")
        _put(eng, "Grizzly Bears")
        _fund(p1)
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, targets=[target], sacrifice_choices=[target.instance_id])
        assert spell.zone == Zone.HAND and target.zone == Zone.BATTLEFIELD

    def test_a_minus_one_counter_goes_on_a_creature_you_control(self):
        eng, p1 = _engine()
        spell = _put(eng, "Scarscale Ritual", zone=Zone.HAND)
        _fund(p1)
        assert not eng.can_cast(p1, spell)  # RULE 701.68: no creature, no counter, no cast
        bear = _put(eng, "Grizzly Bears")
        assert eng.can_cast(p1, spell)
        eng.cast_spell(p1, spell)
        assert bear.counters.get("-1/-1") == 1

    def test_lethal_sting_needs_a_creature_of_your_own(self):
        eng, p1 = _engine()
        spell = _put(eng, "Lethal Sting", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears", controller="p2")
        _fund(p1)
        assert not eng.can_cast(p1, spell)
        assert _locked(eng, p1, spell)
        mine = _put(eng, "Grizzly Bears")
        eng.cast_spell(p1, spell, targets=[target, mine] if False else [target])
        assert mine.counters.get("-1/-1") == 1

    def test_opponents_exiled_card_goes_to_its_owners_graveyard(self):
        eng, p1 = _engine()
        spell = _put(eng, "Processor Assault", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears", controller="p2")
        _fund(p1)
        assert not eng.can_cast(p1, spell)
        mine = _put(eng, "Island", zone=Zone.EXILE)
        theirs = _put(eng, "Island", controller="p2", zone=Zone.EXILE)
        assert eng.can_cast(p1, spell)
        offer = _offer(eng, p1, spell)
        assert [o["instance_id"] for o in offer["opponent_exile_cost"]["options"]] == [theirs.instance_id]
        eng.cast_spell(p1, spell, targets=[target], hand_card_choices=[theirs.instance_id])
        assert theirs.zone == Zone.GRAVEYARD and mine.zone == Zone.EXILE
        assert theirs in eng.state.player_by_id("p2").graveyard

    def test_phyrexian_tribute_two_creatures(self):
        eng, p1 = _engine()
        spell = _put(eng, "Phyrexian Tribute", zone=Zone.HAND)
        target = _put(eng, "Mind Stone", controller="p2")
        _fund(p1)
        bears = [_put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears")]
        eng.cast_spell(p1, spell, targets=[target], sacrifice_choices=[b.instance_id for b in bears])
        assert all(b.zone == Zone.GRAVEYARD for b in bears)


class TestOptionalBehold:
    def test_the_paying_variant_needs_a_gamma_creature_to_behold(self):
        eng, p1 = _engine()
        spell = _put(eng, "Hulk's Thunderclap", zone=Zone.HAND)
        mine, theirs = _put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears", controller="p2")
        _fund(p1)
        assert eng.can_cast(p1, spell, targets=[mine, theirs])  # the plain cast declines the option
        assert not eng.can_cast(p1, spell, targets=[mine, theirs], pay_additional=True)
        _put(eng, "Gamma Grotesque", controller="p2")  # an opponent's gamma creature cannot be beheld
        assert not eng.can_cast(p1, spell, targets=[mine, theirs], pay_additional=True)
        _put(eng, "Gamma Grotesque", zone=Zone.HAND)  # a gamma creature card in hand can
        assert eng.can_cast(p1, spell, targets=[mine, theirs], pay_additional=True)


def _pool(player, **mana):
    """Exactly this mana in the pool, so the discount decides whether the spell is payable."""
    player.mana_pool.empty()  # RULE 500.4: ManaPool has no `clear`; `empty` is the real thing
    assert player.mana_pool.total() == 0
    for colour, amount in mana.items():
        player.mana_pool.add(colour, amount)


class TestDiscountPerPaidObject:
    """RULE 601.2b, 601.2f: the picks are announced first and each one makes the total cost smaller before it is locked."""

    def test_each_tapped_creature_makes_explosive_singularity_cost_one_less(self):
        eng, p1 = _engine()
        spell = _put(eng, "Explosive Singularity", zone=Zone.HAND)  # {8}{R}{R}
        bears = [_put(eng, "Grizzly Bears") for _ in range(3)]
        spell.announced_cost_object_count = 3
        assert eng.effective_cast_cost(p1, spell).converted_mana_cost == 10 - 3
        spell.announced_cost_object_count = None
        target = eng.state.player_by_id("p2")
        _pool(p1, R=2, C=5)  # {8}{R}{R} - 3 = {5}{R}{R}: payable only because three creatures were tapped
        assert eng.can_cast(p1, spell)  # the offer assumes the best announcement
        for bear in bears:
            bear.tapped = True
        assert not eng.can_cast(p1, spell)  # nothing left to tap: the full price is out of reach
        for bear in bears:
            bear.tapped = False
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, targets=[target], tap_choices=[])
        assert spell.zone == Zone.HAND and not any(b.tapped for b in bears)
        eng.cast_spell(p1, spell, targets=[target], tap_choices=[b.instance_id for b in bears])
        assert all(b.tapped for b in bears) and spell.zone == Zone.STACK
        _resolve(eng)
        assert target.life == target.starting_life - 10

    def test_only_untapped_creatures_you_control_can_be_tapped_for_the_discount(self):
        eng, p1 = _engine()
        spell = _put(eng, "Explosive Singularity", zone=Zone.HAND)
        tapped = _put(eng, "Grizzly Bears", tapped=True)
        theirs = _put(eng, "Grizzly Bears", controller="p2")
        _fund(p1)
        target = eng.state.player_by_id("p2")
        for pick in (tapped, theirs):
            with pytest.raises(Exception):
                eng.cast_spell(p1, spell, targets=[target], tap_choices=[pick.instance_id])
        offer = _offer(eng, p1, spell)
        assert offer["tap_cost"]["count"] == 0 and offer["tap_cost"]["count_max"] == 0
        assert not offer.get("locked")

    def test_each_exiled_black_card_makes_march_of_wretched_sorrow_cost_two_less(self):
        eng, p1 = _engine()
        spell = _put(eng, "March of Wretched Sorrow", zone=Zone.HAND)  # {X}{B}
        black = [_put(eng, "Dark Ritual", zone=Zone.HAND) for _ in range(2)]
        white = _put(eng, "Savannah Lions", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears", controller="p2")
        _pool(p1, B=1, C=1)
        offer = _offer(eng, p1, spell)
        assert [o["instance_id"] for o in offer["hand_exile_cost"]["options"]] == [b.instance_id for b in black]
        _pool(p1, B=1, C=3)  # X = 5: {5}{B} - 2 x {2} = {1}{B}...
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, x=5, targets=[target], hand_card_choices=[white.instance_id])
        assert white.zone == Zone.HAND and spell.zone == Zone.HAND
        _pool(p1, B=1, C=1)
        eng.cast_spell(p1, spell, x=5, targets=[target], hand_card_choices=[b.instance_id for b in black])
        assert all(b.zone == Zone.EXILE for b in black) and white.zone == Zone.HAND
        assert p1.mana_pool.total() == 0  # {5}{B} - {4} = {1}{B}: exactly the two mana funded were paid

    def test_without_exiling_the_full_price_applies(self):
        eng, p1 = _engine()
        spell = _put(eng, "March of Wretched Sorrow", zone=Zone.HAND)
        _put(eng, "Dark Ritual", zone=Zone.HAND)
        target = _put(eng, "Grizzly Bears", controller="p2")
        _pool(p1, B=1, C=1)
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, x=5, targets=[target])

    def test_each_removed_counter_makes_hierophant_bio_titan_cost_two_less(self):
        eng, p1 = _engine()
        spell = _put(eng, "Hierophant Bio-Titan", zone=Zone.HAND)  # {10}{G}{G}
        a, b = _put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears")
        a.counters["+1/+1"], b.counters["+1/+1"] = 2, 1
        theirs = _put(eng, "Grizzly Bears", controller="p2")
        theirs.counters["+1/+1"] = 4
        _pool(p1, G=2, C=4)  # three counters removed: {10}{G}{G} - 6 = {4}{G}{G}
        with pytest.raises(Exception):  # an opponent's counters cannot be removed
            eng.cast_spell(p1, spell, counter_choices=[theirs.instance_id] * 3)
        with pytest.raises(Exception):  # a holder has only two
            eng.cast_spell(p1, spell, counter_choices=[b.instance_id] * 3)
        assert spell.zone == Zone.HAND and a.counters["+1/+1"] == 2
        eng.cast_spell(p1, spell, counter_choices=[a.instance_id, a.instance_id, b.instance_id])
        assert a.counters.get("+1/+1", 0) == 0 and b.counters.get("+1/+1", 0) == 0 and theirs.counters["+1/+1"] == 4

    def test_the_offer_lists_the_counter_holders(self):
        eng, p1 = _engine()
        spell = _put(eng, "Hierophant Bio-Titan", zone=Zone.HAND)
        a = _put(eng, "Grizzly Bears")
        a.counters["+1/+1"] = 2
        _put(eng, "Grizzly Bears")  # carries none
        _pool(p1, G=2, C=8)
        offer = _offer(eng, p1, spell)
        assert offer["counter_removal_cost"]["count_max"] == 2
        assert [o["instance_id"] for o in offer["counter_removal_cost"]["options"]] == [a.instance_id]


class TestHandAuthoredCosts:
    """The four single-card shapes: a qualified sacrifice, a creature type, a whole board, the creature tapped for the cost."""

    def test_treacherous_greed_sacrifices_only_a_creature_that_dealt_damage(self):
        eng, p1 = _engine()
        spell = _put(eng, "Treacherous Greed", zone=Zone.HAND)
        quiet, hurt = _put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears")
        _fund(p1)
        assert _locked(eng, p1, spell)  # RULE 601.2b: no creature has dealt damage, so nothing can pay
        _free(eng, spell)
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, free=True)
        eng.rules.deal_damage(eng.state.player_by_id("p2"), 1, source=hurt)  # RULE 120.1: the creature dealt damage
        options = _offer(eng, p1, spell)["sacrifice_count_cost"]["options"]
        assert [o["instance_id"] for o in options] == [hurt.instance_id]
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, sacrifice_choices=[quiet.instance_id])
        eng.cast_spell(p1, spell, sacrifice_choices=[hurt.instance_id])
        assert hurt.zone == Zone.GRAVEYARD and quiet.zone == Zone.BATTLEFIELD
        before = len(p1.hand)
        _resolve(eng)
        assert len(p1.hand) == before + 3

    def test_kaervek_s_spite_sacrifices_the_board_and_discards_the_hand(self):
        eng, p1 = _engine()
        spell = _put(eng, "Kaervek's Spite", zone=Zone.HAND)
        mine = [_put(eng, "Grizzly Bears"), _put(eng, "Forest")]
        theirs = _put(eng, "Grizzly Bears", controller="p2")
        card = _put(eng, "Grizzly Bears", zone=Zone.HAND)
        _fund(p1)
        target = eng.state.player_by_id("p2")
        eng.cast_spell(p1, spell, targets=[target])
        assert all(o.zone == Zone.GRAVEYARD for o in mine) and theirs.zone == Zone.BATTLEFIELD  # RULE 701.17a
        assert card.zone == Zone.GRAVEYARD  # RULE 701.9a: the hand goes too
        _resolve(eng)
        assert target.life == target.starting_life - 5

    def test_caller_of_the_hunt_announces_a_type_and_counts_it(self):
        eng, p1 = _engine()
        spell = _put(eng, "Caller of the Hunt", zone=Zone.HAND)
        _fund(p1)
        offer = _offer(eng, p1, spell)
        assert offer is not None and "bear" in offer["chosen_type_cost"]["options"]
        with pytest.raises(Exception):
            eng.cast_spell(p1, spell, chosen_type="notatype")
        assert spell.zone == Zone.HAND
        _put(eng, "Grizzly Bears"), _put(eng, "Grizzly Bears", controller="p2")
        eng.cast_spell(p1, spell, chosen_type="bear")
        _resolve(eng)
        assert spell.zone == Zone.BATTLEFIELD and spell.chosen_type == "bear"
        eng.recompute_continuous_effects()
        assert spell.power == spell.toughness == 2  # two Bears (the Caller itself is not a Bear)

    def test_swallow_whole_exiles_a_tapped_creature_and_grows_the_one_that_was_tapped(self):
        eng, p1 = _engine()
        spell = _put(eng, "Swallow Whole", zone=Zone.HAND)
        tapper = _put(eng, "Grizzly Bears")
        victim = _put(eng, "Grizzly Bears", controller="p2", tapped=True)
        _fund(p1)
        eng.cast_spell(p1, spell, targets=[victim], tap_choices=[tapper.instance_id])
        assert tapper.tapped  # RULE 601.2h: tapped as a cost
        _resolve(eng)
        assert victim.zone == Zone.EXILE
        assert tapper.counters.get("+1/+1", 0) == 1

    def test_swallow_whole_needs_an_untapped_creature_to_tap(self):
        eng, p1 = _engine()
        spell = _put(eng, "Swallow Whole", zone=Zone.HAND)
        _put(eng, "Grizzly Bears", tapped=True)
        _put(eng, "Grizzly Bears", controller="p2", tapped=True)
        _fund(p1)
        assert _locked(eng, p1, spell)
