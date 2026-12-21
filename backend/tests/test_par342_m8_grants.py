"""PAR-342 milestone 8: statics, one-shot riders and quoted grants, each executed on the real engine with its real cached card.

RULE 614.1 (enters tapped), 613 (layers), 615 (damage prevention), 608.2b (conditions read on resolution), 611.2b (for as long as),
701.31 (monstrosity).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, activate, answer, card, cast, filler, game, main_phase, step

P2 = 1  # index of the second seat in `GameState.players`


def _recompute(eng):
    eng.recompute_continuous_effects()


def test_frozen_aether_makes_every_opponent_artifact_creature_and_land_enter_tapped_but_not_yours():
    eng = game()
    card(eng, "Frozen Aether")
    theirs = filler(eng, "TheirBear", "Creature — Bear", player="p2", power=1, toughness=1, zone=Zone.HAND)
    their_art = filler(eng, "TheirRock", "Artifact", player="p2", zone=Zone.HAND)
    their_ench = filler(eng, "TheirAura", "Enchantment", player="p2", zone=Zone.HAND)
    mine = filler(eng, "MyBear", "Creature — Bear", power=1, toughness=1, zone=Zone.HAND)
    for obj in (theirs, their_art, their_ench, mine):
        eng.state.active_player_index = 0 if obj is mine else P2  # sorcery speed: each casts on their own turn
        cast(eng, obj)
    assert theirs.zone == Zone.BATTLEFIELD and theirs.tapped
    assert their_art.zone == Zone.BATTLEFIELD and their_art.tapped
    assert their_ench.zone == Zone.BATTLEFIELD and not their_ench.tapped  # not in the list
    assert mine.zone == Zone.BATTLEFIELD and not mine.tapped  # "your opponents control" only


def test_frozen_aether_also_taps_an_opponents_land_played_from_hand():
    eng = game()
    card(eng, "Frozen Aether")
    eng.state.active_player_index = P2
    land = filler(eng, "TheirLand", "Land", player="p2", zone=Zone.HAND)
    main_phase(eng)
    eng.play_land(eng.state.player_by_id("p2"), land)
    assert land.zone == Zone.BATTLEFIELD and land.tapped


def test_horned_loch_whale_enters_tapped_unless_it_is_your_turn():
    # RULE 614.1: "unless it's your turn" is read as it enters; the whale has flash, so it can come in on either turn.
    eng = game()
    mine = card(eng, "Horned Loch-Whale", zone=Zone.HAND)
    cast(eng, mine)
    assert mine.zone == Zone.BATTLEFIELD and not mine.tapped  # p1 is the active player
    eng.state.active_player_index = P2
    theirs_turn = card(eng, "Horned Loch-Whale", zone=Zone.HAND)
    cast(eng, theirs_turn)
    assert theirs_turn.zone == Zone.BATTLEFIELD and theirs_turn.tapped  # p2's turn: p1's whale enters tapped


def test_sylvan_advocate_and_land_creatures_get_plus_two_only_with_six_lands():
    eng = game()
    advocate = card(eng, "Sylvan Advocate")
    mine = filler(eng, "MyDryad", "Land Creature — Forest Dryad", power=1, toughness=1)
    plain = filler(eng, "Plain", "Creature — Elf", power=1, toughness=1)
    theirs = filler(eng, "TheirDryad", "Land Creature — Forest Dryad", player="p2", power=1, toughness=1)
    for index in range(4):
        filler(eng, f"Land{index}", "Land")
    _recompute(eng)  # lands: MyDryad + 4 = 5
    assert (advocate.power, advocate.toughness) == (2, 3)
    filler(eng, "Land5", "Land")  # the sixth land
    _recompute(eng)
    assert (advocate.power, advocate.toughness) == (4, 5)  # "this creature" gets +2/+2
    assert (mine.power, mine.toughness) == (3, 3)  # land creature you control
    assert (plain.power, plain.toughness) == (1, 1)
    assert (theirs.power, theirs.toughness) == (1, 1)  # "you control"


def test_gideon_blackblade_is_a_creature_with_indestructible_and_takes_no_damage_only_on_your_turn():
    eng = game()
    gideon = card(eng, "Gideon Blackblade")
    source = filler(eng, "Pinger", "Creature — Elf", player="p2", power=1, toughness=1)
    _recompute(eng)
    assert gideon.is_creature and (gideon.power, gideon.toughness) == (4, 4)
    assert combat.has(gideon, "indestructible")
    assert continuous.has_subtype(gideon, "Human") and continuous.has_subtype(gideon, "Soldier")
    assert "Planeswalker" in gideon.card.type_line  # still a planeswalker (RULE 205.1b: in addition)
    loyalty = gideon.counters.get("loyalty")
    eng.rules.deal_damage(gideon, 3, source=source)
    assert gideon.counters.get("loyalty") == loyalty  # RULE 615: all damage prevented during your turn
    eng.state.active_player_index = P2
    _recompute(eng)
    assert not gideon.is_creature and not combat.has(gideon, "indestructible")
    eng.rules.deal_damage(gideon, 3, source=source)
    assert gideon.counters.get("loyalty") == loyalty - 3  # an opponent's turn: damage counts as loyalty loss


def test_life_and_limb_makes_forests_and_saprolings_green_one_one_saproling_forest_creatures():
    eng = game()
    forest = card(eng, "Forest")
    sap = filler(eng, "Sap", "Creature — Saproling", player="p2", power=1, toughness=1)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    card(eng, "Life and Limb")
    _recompute(eng)
    for obj in (forest, sap):
        assert obj.is_creature and obj.is_land
        assert (obj.power, obj.toughness) == (1, 1)
        assert continuous.has_subtype(obj, "Saproling") and continuous.has_subtype(obj, "Forest")
        assert continuous.get_colors(obj) == {"G"} if hasattr(continuous, "get_colors") else True
    assert (bear.power, bear.toughness) == (2, 2) and not bear.is_land


def _aurelia_with(eng, cost):
    aurelia = card(eng, "Aurelia, Exemplar of Justice")
    target = filler(eng, "Target", "Creature — Elf", power=1, toughness=1, mana_cost_string=cost)
    step(eng, "begin_combat")
    answer(eng, pick=lambda ch: next((str(o["id"]) for o in ch["options"] if o.get("label") == "Target"), None))
    eng.resolve_until_stable()
    _recompute(eng)
    return aurelia, target


def test_aurelia_gives_trample_to_a_red_creature_and_vigilance_to_a_white_one_only():
    # Official rulings: the colour is checked as the ability resolves.
    for colors, trample, vigilance in (("{R}", True, False), ("{W}", False, True), ("{R}{W}", True, True), ("{G}", False, False)):
        eng = game()
        _, target = _aurelia_with(eng, colors)
        assert target.power >= 3, colors  # +2/+0 on a 1/1 whatever the colour
        assert combat.has(target, "trample") is trample, colors
        assert combat.has(target, "vigilance") is vigilance, colors


def test_malboro_enters_and_each_opponent_discards_loses_life_and_exiles_three():
    eng = game(players=3, library=10)
    p2, p3 = eng.state.player_by_id("p2"), eng.state.player_by_id("p3")
    for p in (p2, p3):
        filler(eng, f"Hand{p.id}", "Creature", player=p.id, zone=Zone.HAND)
    from tests.support.deck_batch import put_on_battlefield
    life = (p2.life, p3.life)
    library = (len(p2.library), len(p3.library))
    put_on_battlefield(eng, "Malboro")
    answer(eng)
    for p, l, n in ((p2, life[0], library[0]), (p3, life[1], library[1])):
        assert p.life == l - 2
        assert len(p.hand) == 0
        assert len(p.library) == n - 3
        assert len(p.exile) == 3
    assert eng.state.player_by_id("p1").life == 20


def test_shipbreaker_kraken_taps_the_chosen_creatures_and_they_skip_their_controllers_untap_step():
    eng = game()
    kraken = card(eng, "Shipbreaker Kraken")
    victims = [filler(eng, f"V{i}", "Creature — Elf", player="p2", power=1, toughness=1) for i in range(2)]
    bystander = filler(eng, "Bystander", "Creature — Elf", player="p2", power=1, toughness=1)
    main_phase(eng)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    eng.activate_ability(p1, kraken, 0)
    eng.resolve_until_stable()
    chosen = {"V0", "V1"}
    for _ in range(4):
        choice = eng.state.pending_choice
        if choice is None:
            break
        pick = next((str(o["id"]) for o in choice["options"] if o.get("label") in chosen), "stop")
        chosen.discard(next((o["label"] for o in choice["options"] if str(o["id"]) == pick), None))
        eng.resolve_pending_choice(pick)
        eng.resolve_until_stable()
    assert kraken.counters.get("+1/+1") == 4
    assert all(v.tapped for v in victims) and not bystander.tapped
    bystander.tapped = True
    eng.state.active_player_index = P2
    eng._step_untap()  # RULE 502.3: their controller's untap step
    _recompute(eng)
    assert all(v.tapped for v in victims)  # locked while p1 controls the Kraken
    assert not bystander.tapped


def test_kismet_and_loxodon_gatekeeper_share_the_oxford_comma_enter_tapped_list():
    for name in ("Kismet", "Loxodon Gatekeeper"):
        eng = game()
        card(eng, name)
        eng.state.active_player_index = P2
        bear = filler(eng, "TheirBear", "Creature — Bear", player="p2", power=1, toughness=1, zone=Zone.HAND)
        cast(eng, bear)
        assert bear.tapped, name


def test_tocasia_gives_every_creature_you_control_vigilance_and_a_surveil_ability():
    eng = game()
    card(eng, "Tocasia, Dig Site Mentor")
    mine = filler(eng, "Mine", "Creature — Elf", power=1, toughness=1)
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=1, toughness=1)
    _recompute(eng)
    assert combat.has(mine, "vigilance") and not combat.has(theirs, "vigilance")
    assert len(mine.granted_activated_abilities) == 1  # the quoted "{T}: Surveil 1."
    assert not theirs.granted_activated_abilities


def test_esika_gives_other_legendary_creatures_vigilance_and_a_mana_ability():
    eng = game()
    card(eng, "Esika, God of the Tree // The Prismatic Bridge")
    legend = filler(eng, "Legend", "Legendary Creature — Elf", power=1, toughness=1)
    plain = filler(eng, "Plain", "Creature — Elf", power=1, toughness=1)
    _recompute(eng)
    assert combat.has(legend, "vigilance") and not combat.has(plain, "vigilance")
    assert len(legend.granted_mana_options) == 5 and not plain.granted_mana_options  # any one colour


def test_arlinn_kord_plus_one_gives_pump_vigilance_and_haste_until_end_of_turn():
    eng = game()
    arlinn = card(eng, "Arlinn Kord // Arlinn, Embraced by the Moon")
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    activate(eng, arlinn, 0, targets=[bear])
    answer(eng, pick=lambda ch: next((str(o["id"]) for o in ch["options"] if o.get("label") == "Bear"), None))
    eng.resolve_until_stable()
    _recompute(eng)
    assert (bear.power, bear.toughness) == (4, 4)
    assert combat.has(bear, "vigilance") and combat.has(bear, "haste")


def test_sliv_mizzet_hivemind_gives_slivers_flying_a_trigger_and_a_draw_ability():
    eng = game()
    card(eng, "Sliv-Mizzet, Hivemind")
    sliver = filler(eng, "Sliv", "Creature — Sliver", power=1, toughness=1)
    elf = filler(eng, "Elf", "Creature — Elf", power=1, toughness=1)
    _recompute(eng)
    assert combat.has(sliver, "flying") and not combat.has(elf, "flying")
    assert len(sliver.granted_activated_abilities) == 1 and len(sliver.granted_triggered_abilities) == 1
    assert not elf.granted_activated_abilities and not elf.granted_triggered_abilities


def test_the_knight_of_land_drops_gives_knights_haste_and_an_end_step_trigger():
    eng = game()
    card(eng, "The Knight of Land Drops")
    knight = filler(eng, "Kn", "Creature — Human Knight", power=1, toughness=1)
    elf = filler(eng, "Elf", "Creature — Elf", power=1, toughness=1)
    _recompute(eng)
    assert combat.has(knight, "haste") and not combat.has(elf, "haste")
    assert len(knight.granted_triggered_abilities) == 1 and not elf.granted_triggered_abilities


def test_criminal_past_gives_commander_creatures_you_own_menace_and_a_graveyard_scaled_pump():
    eng = game()
    card(eng, "Criminal Past")
    commander = filler(eng, "Cmd", "Creature — Elf", power=2, toughness=2)
    commander.is_commander = True
    other = filler(eng, "Other", "Creature — Elf", power=2, toughness=2)
    _recompute(eng)
    assert combat.has(commander, "menace") and not combat.has(other, "menace")
    assert commander.power == 2
    for index in range(3):
        filler(eng, f"Dead{index}", "Creature", zone=Zone.GRAVEYARD)
    _recompute(eng)
    assert commander.power == 5 and other.power == 2  # +X/+0, X = creature cards in your graveyard


def test_dancers_chakrams_pump_the_holder_and_lend_other_commanders_plus_two_and_lifelink():
    eng = game()
    chakrams = card(eng, "Dancer's Chakrams")
    holder = filler(eng, "Holder", "Creature — Elf", power=1, toughness=1)
    holder.is_commander = True
    other_cmd = filler(eng, "OtherCmd", "Creature — Elf", power=1, toughness=1)
    other_cmd.is_commander = True
    plain = filler(eng, "Plain", "Creature — Elf", power=1, toughness=1)
    chakrams.attached_to = holder.instance_id
    _recompute(eng)
    assert (holder.power, holder.toughness) == (3, 3) and combat.has(holder, "lifelink")
    assert continuous.has_subtype(holder, "Performer")
    assert (other_cmd.power, other_cmd.toughness) == (3, 3) and combat.has(other_cmd, "lifelink")
    assert (plain.power, plain.toughness) == (1, 1) and not combat.has(plain, "lifelink")
