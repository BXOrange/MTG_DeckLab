"""BUG-110: an alternative cost replaces only the mana cost (RULE 118.9d), so the spell's additional costs are still
offered and paid (RULE 601.2b): Village Rites' sacrifice is the caster's pick, Kicker and Bargain ride on top."""

from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, filler, game, main_phase
from tests.test_par299_granted_alt_costs import ALL_FIVE, _board, _hand

GENERIC_FIVE = {"C": 5}  # Rite of Replication's kicker {5}


def _offers(engine, player, spell, **flags):
    return [a for a in engine.legal_actions(player)
            if a.get("type") == "cast_spell" and a.get("instance_id") == spell.instance_id
            and all(a.get(k) == v for k, v in flags.items())]


def test_village_rites_asks_which_creature_pays_under_fist_of_suns():
    engine, player = _board()
    keep, pay = card(engine, "Grizzly Bears"), card(engine, "Runeclaw Bear")
    rites = _hand(engine, "Village Rites")
    player.mana_pool.add_many(ALL_FIVE)
    [offer] = _offers(engine, player, rites, alt_cost=True)
    assert {o["instance_id"] for o in offer["sacrifice_count_cost"]["options"]} == {keep.instance_id, pay.instance_id}
    assert offer["additional_cost_label"] == "Sacrifice a creature"
    engine.cast_spell(player, rites, alt_cost=True, sacrifice_choices=[pay.instance_id])
    assert pay.zone == Zone.GRAVEYARD and keep.zone == Zone.BATTLEFIELD


def test_village_rites_alt_offer_locks_without_a_creature_to_sacrifice():
    engine, player = _board()
    rites = _hand(engine, "Village Rites")
    player.mana_pool.add_many(ALL_FIVE)
    assert not engine.can_cast(player, rites, alt_cost=True)


def test_rite_of_replication_kicker_is_offered_and_charged_under_fist_of_suns():
    engine, player = _board()
    target = card(engine, "Grizzly Bears")
    rite = _hand(engine, "Rite of Replication")
    player.mana_pool.add_many(ALL_FIVE)
    [offer] = _offers(engine, player, rite, alt_cost=True)
    assert offer["has_kicker"] and offer["max_kicker"] == 0      # {5} more is out of reach with five coloured mana
    assert not engine.can_cast(player, rite, alt_cost=True, kicked=1)
    player.mana_pool.add_many(GENERIC_FIVE)
    [offer] = _offers(engine, player, rite, alt_cost=True)
    assert offer["max_kicker"] == 1
    engine.cast_spell(player, rite, targets=[target], alt_cost=True, kicked=1)
    assert player.mana_pool.total() == 0                          # the alternative cost and the kicker were both paid


def _treasure(engine):
    token = filler(engine, "Treasure", "Artifact — Treasure")
    token.is_token = True
    return token


def test_torch_the_tower_bargain_pick_is_the_casters_under_fist_of_suns():
    engine, player = _board()
    victim = card(engine, "Grizzly Bears")
    treasure = _treasure(engine)
    torch = _hand(engine, "Torch the Tower")
    player.mana_pool.add_many(ALL_FIVE)
    assert len(_offers(engine, player, torch, alt_cost=True)) == 2
    [bargained] = _offers(engine, player, torch, alt_cost=True, bargained=True)
    assert bargained["alt_cost"]
    fist = next(o for o in engine.state.permanents_controlled_by("p1") if o.name == "Fist of Suns")
    assert {o["instance_id"] for o in bargained["sacrifice_count_cost"]["options"]} == {fist.instance_id, treasure.instance_id}
    engine.cast_spell(player, torch, targets=[victim], alt_cost=True, bargained=True,
                      sacrifice_choices=[treasure.instance_id])
    assert torch.bargained and player.mana_pool.total() == 0
    assert treasure not in engine.state.permanents_controlled_by("p1")
    assert fist in engine.state.permanents_controlled_by("p1")


def test_plain_bargain_sacrifices_the_picked_permanent():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    victim = card(engine, "Grizzly Bears")
    first = filler(engine, "Trinket", "Artifact")
    treasure = _treasure(engine)
    torch = _hand(engine, "Torch the Tower")
    player.mana_pool.add_many({"R": 1})
    [offer] = _offers(engine, player, torch, bargained=True, alt_cost=None)
    assert {o["instance_id"] for o in offer["sacrifice_count_cost"]["options"]} == {first.instance_id, treasure.instance_id}
    engine.cast_spell(player, torch, targets=[victim], bargained=True, sacrifice_choices=[first.instance_id])
    battlefield = engine.state.permanents_controlled_by("p1")
    assert first not in battlefield and treasure in battlefield and torch.bargained


def test_a_free_cast_offer_also_carries_the_additional_cost_pick():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    pay = card(engine, "Grizzly Bears")
    rites = _hand(engine, "Village Rites")
    rites.free_cast_condition = {"your_turn": True}      # RULE 118.9: cast without paying its mana cost
    [offer] = _offers(engine, player, rites, free=True)
    assert [o["instance_id"] for o in offer["sacrifice_count_cost"]["options"]] == [pay.instance_id]
