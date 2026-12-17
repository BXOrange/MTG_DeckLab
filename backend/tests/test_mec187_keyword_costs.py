"""MEC-187 -- the keyword costs that ask for more than mana, on a real `GameEngine` (RULE 601.2b, 118.8, 702.21a, 702.33, 702.42a,
702.47a, 702.56a, 701.4a, 118.9).

Families: splice onto Arcane, entwine "Sacrifice N lands", replicate "Tap an untapped <type>" / `{E}`, flashback "behold" and
"exile X blue cards", freerunning "return a blue creature", ward "Discard a card or pay {2}". For each: the cost is paid
whole, a cost that cannot be paid is not offered, and the caster picks what pays.
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.support.deck_batch import card, filler, game
from tests.support.star_trek import advance_to


def _board():
    eng = game()
    advance_to(eng, "main1")
    return eng, eng.state.players[0], eng.state.players[1]


def _offers(eng, player, spell):
    return [a for a in eng.legal_actions(player) if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id]


def _settle(eng):
    eng.resolve_until_stable()
    while eng.state.stack:
        eng.rules.resolve_top_of_stack()
        eng.resolve_until_stable()


def _red(player, amount=8):
    player.mana_pool.add_many({"R": amount})


@pytest.mark.parametrize("name", [
    "Horobi's Whisper", "Roar of Jukai", "Hundred-Talon Strike", "Torrent of Stone", "Veil of Secrecy", "Solar Tide",
    "Betrayal of Flesh", "Exterminate!", "Psionic Ritual", "Reiterating Bolt", "Kindle the Inner Flame", "Flash of Insight",
    "Escape Detection", "Titania, Rugged Rumbler"])
def test_the_ticket_cards_are_modeled(name):
    eng, p1, _ = _board()
    assert parse_oracle(card(eng, name, zone=Zone.HAND).card).modeled


# ---- Splice onto Arcane ---------------------------------------------------------------------------------------------

def test_splice_with_a_cost_exiles_nothing_it_cannot_pay_and_adds_its_text():
    eng, p1, p2 = _board()
    host = card(eng, "Glacial Ray", zone=Zone.HAND)
    torrent = card(eng, "Torrent of Stone", zone=Zone.HAND)
    mountains = [card(eng, "Mountain") for _ in range(3)]
    victim = card(eng, "Grizzly Bears", player="p2")
    _red(p1)
    offer = next(a for a in _offers(eng, p1, host) if a.get("splice_ids"))
    assert offer["sacrifice_count_cost"]["count"] == 2  # Torrent's "Sacrifice two Mountains"
    eng.cast_spell(p1, host, targets=[p2, victim], splice_ids=[torrent.instance_id],
                   sacrifice_choices=[mountains[0].instance_id, mountains[2].instance_id])
    assert mountains[1].zone == Zone.BATTLEFIELD and mountains[0].zone == mountains[2].zone == Zone.GRAVEYARD
    _settle(eng)
    assert victim.zone == Zone.GRAVEYARD and p2.life == 18  # the host's 2 damage and the spliced text both resolved
    assert torrent.zone == Zone.HAND  # RULE 702.47: the spliced card stays in hand


def test_splice_not_offered_when_its_cost_cannot_be_paid_or_the_host_is_not_arcane():
    eng, p1, p2 = _board()
    host = card(eng, "Glacial Ray", zone=Zone.HAND)
    torrent = card(eng, "Torrent of Stone", zone=Zone.HAND)
    card(eng, "Mountain")  # one Mountain: "Sacrifice two Mountains" is unpayable
    _red(p1)
    assert not any(a.get("splice_ids") for a in _offers(eng, p1, host))
    with pytest.raises(ValueError):
        eng.cast_spell(p1, host, targets=[p2], splice_ids=[torrent.instance_id])
    other = card(eng, "Lightning Bolt", zone=Zone.HAND)  # not Arcane
    assert not any(a.get("splice_ids") for a in _offers(eng, p1, other))


# ---- Entwine --------------------------------------------------------------------------------------------------------

def test_entwine_sacrifice_lands_runs_both_modes_and_charges_the_lands():
    eng, p1, _ = _board()
    spell = card(eng, "Solar Tide", zone=Zone.HAND)
    lands = [card(eng, "Plains") for _ in range(3)]
    bear, angel = card(eng, "Grizzly Bears"), card(eng, "Serra Angel")
    p1.mana_pool.add_many({"W": 6})
    both = next(a for a in _offers(eng, p1, spell) if a.get("entwine"))
    assert both["sacrifice_count_cost"]["count"] == 2
    eng.cast_spell(p1, spell, mode="both", entwine=True, sacrifice_choices=[lands[0].instance_id, lands[2].instance_id])
    _settle(eng)
    assert [l.zone for l in lands] == [Zone.GRAVEYARD, Zone.BATTLEFIELD, Zone.GRAVEYARD]
    assert bear.zone == angel.zone == Zone.GRAVEYARD  # both modes (power 2 or less, then power 4 or greater)


def test_entwine_unpayable_and_plain_modes_still_free_of_the_cost():
    eng, p1, _ = _board()
    spell = card(eng, "Solar Tide", zone=Zone.HAND)
    land = card(eng, "Plains")
    p1.mana_pool.add_many({"W": 6})
    offers = _offers(eng, p1, spell)
    assert any(a["mode"] == 0 for a in offers)
    both = next((a for a in offers if a.get("entwine")), None)
    assert both is None or both.get("locked")
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell, mode="both", entwine=True)
    assert land.zone == Zone.BATTLEFIELD


# ---- Replicate ------------------------------------------------------------------------------------------------------

def test_replicate_energy_is_paid_per_copy_and_each_copy_resolves():
    eng, p1, p2 = _board()
    spell = card(eng, "Reiterating Bolt", zone=Zone.HAND)
    victim = card(eng, "Grizzly Bears", player="p2")
    p1.counters["energy"] = 7
    _red(p1)
    assert _offers(eng, p1, spell)[0]["replicate_costs"] == ["Pay {E}{E}{E}"]
    eng.cast_spell(p1, spell, targets=[victim], replicate=[2])
    assert p1.counters["energy"] == 1  # 2 copies x 3 energy
    assert len(eng.state.stack) >= 1


def test_replicate_energy_unpayable_is_refused():
    eng, p1, _ = _board()
    spell = card(eng, "Reiterating Bolt", zone=Zone.HAND)
    victim = card(eng, "Grizzly Bears", player="p2")
    p1.counters["energy"] = 5
    _red(p1)
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell, targets=[victim], replicate=[2])
    assert p1.counters["energy"] == 5 and spell.zone == Zone.HAND


def test_replicate_tap_cost_taps_a_distinct_permanent_per_copy():
    eng, p1, p2 = _board()
    spell = card(eng, "Exterminate!", zone=Zone.HAND)
    daleks = [filler(eng, "Dalek", type_line="Creature — Dalek", power=1, toughness=1) for _ in range(3)]
    victim = card(eng, "Grizzly Bears", player="p2")
    p1.mana_pool.add_many({"B": 8, "C": 8})
    offer = _offers(eng, p1, spell)[0]
    assert offer["replicate_costs"]
    eng.cast_spell(p1, spell, targets=[victim], replicate=[2],
                   tap_choices=[daleks[0].instance_id, daleks[2].instance_id])
    assert [d.tapped for d in daleks] == [True, False, True]


def test_replicate_tap_cost_refused_without_enough_untapped_permanents():
    eng, p1, p2 = _board()
    spell = card(eng, "Exterminate!", zone=Zone.HAND)
    filler(eng, "Dalek", type_line="Creature — Dalek", power=1, toughness=1)
    victim = card(eng, "Grizzly Bears", player="p2")
    p1.mana_pool.add_many({"B": 8, "C": 8})
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell, targets=[victim], replicate=[2])


# ---- Flashback ------------------------------------------------------------------------------------------------------

def test_flashback_behold_asks_for_three_elementals_and_reveals_hand_cards():
    eng, p1, _ = _board()
    spell = card(eng, "Kindle the Inner Flame", zone=Zone.GRAVEYARD)
    target = card(eng, "Grizzly Bears")
    on_board = [card(eng, "Air Elemental"), card(eng, "Water Elemental")]
    in_hand = card(eng, "Earth Elemental", zone=Zone.HAND)
    p1.mana_pool.add_many({"R": 8})
    offer = _offers(eng, p1, spell)[0]
    assert offer["reveal_cost"]["count"] == 3 and len(offer["reveal_cost"]["options"]) == 3
    picks = [in_hand.instance_id, *(o.instance_id for o in on_board)]
    eng.cast_spell(p1, spell, targets=[target], hand_card_choices=picks)
    assert spell.zone == Zone.STACK and in_hand.zone == Zone.HAND  # beholding moves nothing
    _settle(eng)
    assert spell.zone == Zone.EXILE


def test_flashback_behold_with_two_elementals_is_not_offered():
    eng, p1, _ = _board()
    spell = card(eng, "Kindle the Inner Flame", zone=Zone.GRAVEYARD)
    card(eng, "Grizzly Bears")
    card(eng, "Air Elemental"), card(eng, "Water Elemental")
    p1.mana_pool.add_many({"R": 8})
    assert not _offers(eng, p1, spell) or _offers(eng, p1, spell)[0].get("locked")
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell, targets=[eng.state.battlefield[0]])


def test_flashback_exile_x_blue_cards_scales_with_x_and_never_exiles_itself():
    eng, p1, _ = _board()
    spell = card(eng, "Flash of Insight", zone=Zone.GRAVEYARD)
    blue = [card(eng, n, zone=Zone.GRAVEYARD) for n in ("Air Elemental", "Counterspell", "Opt")]
    red = card(eng, "Lightning Bolt", zone=Zone.GRAVEYARD)
    p1.mana_pool.add_many({"U": 8, "C": 8})
    offer = _offers(eng, p1, spell)[0]
    assert offer["max_x"] == 3
    pool = {o["instance_id"] for o in offer["graveyard_exile_cost"]["options"]}
    assert pool == {c.instance_id for c in blue} and spell.instance_id not in pool and red.instance_id not in pool
    eng.cast_spell(p1, spell, x=2, graveyard_exile_choices=[blue[0].instance_id, blue[2].instance_id])
    assert blue[0].zone == blue[2].zone == Zone.EXILE and blue[1].zone == Zone.GRAVEYARD and red.zone == Zone.GRAVEYARD


def test_flashback_exile_x_refuses_a_red_card_or_too_few_picks():
    eng, p1, _ = _board()
    spell = card(eng, "Flash of Insight", zone=Zone.GRAVEYARD)
    blue = card(eng, "Opt", zone=Zone.GRAVEYARD)
    red = card(eng, "Lightning Bolt", zone=Zone.GRAVEYARD)
    p1.mana_pool.add_many({"U": 8, "C": 8})
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell, x=1, graveyard_exile_choices=[red.instance_id])
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell, x=2, graveyard_exile_choices=[blue.instance_id])
    assert blue.zone == Zone.GRAVEYARD and spell.zone == Zone.GRAVEYARD


# ---- Freerunning ----------------------------------------------------------------------------------------------------

def test_freerunning_returns_a_blue_creature_the_caster_picks():
    eng, p1, p2 = _board()
    spell = card(eng, "Escape Detection", zone=Zone.HAND)
    assassin = filler(eng, "Assassin", type_line="Creature — Assassin", power=1, toughness=1)
    blue = [card(eng, "Air Elemental"), card(eng, "Wind Drake")]
    red = card(eng, "Goblin Piker")
    eng.rules.deal_damage(p2, 1, source=assassin, combat=True)
    assert eng.can_cast(p1, spell, alt_cost=True)
    target = card(eng, "Grizzly Bears", player="p2")
    eng.cast_spell(p1, spell, alt_cost=True, targets=[target])
    while eng.state.pending_choice:
        ids = [int(o["id"]) for o in eng.state.pending_choice["options"]]
        assert red.instance_id not in ids and assassin.instance_id not in ids
        eng.resolve_pending_choice(str(blue[1].instance_id))
    assert blue[1].zone == Zone.HAND and blue[0].zone == Zone.BATTLEFIELD and red.zone == Zone.BATTLEFIELD


def test_freerunning_without_a_blue_creature_cannot_be_cast():
    eng, p1, p2 = _board()
    spell = card(eng, "Escape Detection", zone=Zone.HAND)
    assassin = filler(eng, "Assassin", type_line="Creature — Assassin", power=1, toughness=1)
    card(eng, "Goblin Piker")
    eng.rules.deal_damage(p2, 1, source=assassin, combat=True)
    assert not eng.can_cast(p1, spell, alt_cost=True)


# ---- Ward -----------------------------------------------------------------------------------------------------------

def _ward_board(hand=2, mana=2):
    eng, p1, p2 = _board()
    titania = card(eng, "Titania, Rugged Rumbler", player="p2")
    bolt = card(eng, "Lightning Bolt", zone=Zone.HAND)
    discards = [card(eng, n, zone=Zone.HAND) for n in ("Grizzly Bears", "Llanowar Elves")[:hand]]
    p1.mana_pool.add_many({"R": 1, "C": mana})
    eng.cast_spell(p1, bolt, targets=[titania])
    eng.rules.resolve_top_of_stack()
    return eng, p1, titania, bolt, discards


def test_ward_choice_offers_both_costs_and_discard_pays():
    eng, p1, titania, bolt, discards = _ward_board()
    pending = eng.state.pending_choice
    assert pending["kind"] == "ward" and [o["id"] for o in pending["options"]] == ["pay:0", "pay:1", "decline"]
    eng.resolve_pending_choice("pay:0")
    pick = eng.state.pending_choice
    assert pick["kind"] == "choose_objects"
    eng.resolve_pending_choice(str(discards[1].instance_id))
    _settle(eng)
    assert discards[1].zone == Zone.GRAVEYARD and discards[0].zone == Zone.HAND
    assert p1.mana_pool.total() == 2  # the {2} was not paid
    assert titania.zone == Zone.BATTLEFIELD and bolt.zone == Zone.GRAVEYARD


def test_ward_choice_paying_mana_leaves_the_hand_alone():
    eng, p1, titania, bolt, discards = _ward_board()
    eng.resolve_pending_choice("pay:1")
    _settle(eng)
    assert all(d.zone == Zone.HAND for d in discards) and p1.mana_pool.total() == 0


def test_ward_choice_only_offers_the_payable_alternatives():
    eng, p1, titania, bolt, discards = _ward_board(hand=0, mana=2)
    assert [o["id"] for o in eng.state.pending_choice["options"]] == ["pay:1", "decline"]
    eng.resolve_pending_choice("decline")
    _settle(eng)
    assert bolt.zone == Zone.GRAVEYARD and titania.zone == Zone.BATTLEFIELD


# ---- Free casts and undo ----------------------------------------------------------------------------------------------

def test_a_free_cast_still_owes_the_replicate_energy():
    eng, p1, _ = _board()
    spell = card(eng, "Reiterating Bolt", zone=Zone.HAND)
    victim = card(eng, "Grizzly Bears", player="p2")
    eng.state.free_cast_instance_ids.add(spell.instance_id)  # RULE 118.9: additional costs still apply
    p1.counters["energy"] = 2
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell, targets=[victim], replicate=[1])
    p1.counters["energy"] = 3
    eng.cast_spell(p1, spell, targets=[victim], replicate=[1])
    assert p1.counters.get("energy", 0) == 0 and p1.mana_pool.total() == 0


def test_a_free_cast_still_owes_the_entwine_lands():
    eng, p1, _ = _board()
    spell = card(eng, "Solar Tide", zone=Zone.HAND)
    land = card(eng, "Plains")
    eng.state.free_cast_instance_ids.add(spell.instance_id)
    with pytest.raises(ValueError):
        eng.cast_spell(p1, spell, mode="both", entwine=True)
    assert land.zone == Zone.BATTLEFIELD


def test_a_cloned_engine_keeps_the_ward_choice_alternatives():
    import copy
    eng, p1, titania, bolt, discards = _ward_board()
    clone = copy.deepcopy(eng)
    assert [o["id"] for o in clone.state.pending_choice["options"]] == ["pay:0", "pay:1", "decline"]
    clone.resolve_pending_choice("pay:1")
    assert clone.state.pending_choice is None or clone.state.pending_choice["kind"] != "ward"
