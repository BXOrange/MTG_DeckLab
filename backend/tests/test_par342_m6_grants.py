"""PAR-342 milestone 6: static and quoted grants, group statements and condition phrases, each executed on the real engine
with its real cached card.

RULE 613 (layers), 611.2c (a group fixed on resolution), 604.1 (statics), 305.7 / 205.3i (basic land types),
110.5b (enters tapped), 122.1 (counters), 903.4 (commander), 702.16 (protection), 208.1 (power).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    RICH, answer, card, cast, filler, game, main_phase, step,
)


def _recompute(eng):
    eng.recompute_continuous_effects()


def _attach(eng, source, host):
    source.attached_to = host.instance_id
    _recompute(eng)


def test_tarrasque_has_haste_and_ward_only_when_it_was_cast():
    eng = game()
    placed = card(eng, "The Tarrasque")
    _recompute(eng)
    assert not combat.has(placed, "haste") and not placed.granted_ward_cost
    eng = game()
    hand = card(eng, "The Tarrasque", zone=Zone.HAND)
    cast(eng, hand)
    answer(eng)
    _recompute(eng)
    assert hand.zone == Zone.BATTLEFIELD
    assert combat.has(hand, "haste") and hand.granted_ward_cost == "{10}"


def test_cactusfolk_sureshot_grants_only_creatures_with_power_four_or_more_at_resolution():
    eng = game()
    sureshot = card(eng, "Cactusfolk Sureshot")
    big = filler(eng, "Big", "Creature — Bear", power=4, toughness=4)
    small = filler(eng, "Small", "Creature — Bear", power=3, toughness=3)
    step(eng, "begin_combat")
    answer(eng)
    late = filler(eng, "Late", "Creature — Bear", power=5, toughness=5)  # RULE 611.2c: arrives after resolution
    _recompute(eng)
    assert combat.has(big, "trample") and combat.has(big, "haste")
    assert not combat.has(small, "trample") and not combat.has(late, "trample")
    assert not combat.has(sureshot, "haste")  # "other creatures"


def test_tenza_scales_with_its_hosts_legendary_and_red_states():
    eng = game()
    tenza = card(eng, "Tenza, Godo's Maul")
    plain = filler(eng, "Plain", "Creature — Bear", power=2, toughness=2)
    _attach(eng, tenza, plain)
    assert (plain.power, plain.toughness) == (3, 3) and not combat.has(plain, "trample")
    legend = filler(eng, "Legend", "Legendary Creature — Bear", mv=1, power=2, toughness=2,
                    mana_cost_string="{R}")
    _attach(eng, tenza, legend)
    assert (legend.power, legend.toughness) == (5, 5)  # +1/+1 and the additional +2/+2
    assert combat.has(legend, "trample")


def test_stormsurge_kraken_gets_bigger_and_draws_when_blocked_only_with_its_commander():
    eng = game(library=10)
    kraken = card(eng, "Stormsurge Kraken")
    base = (kraken.power, kraken.toughness)
    _recompute(eng)
    assert (kraken.power, kraken.toughness) == base
    cmd = filler(eng, "Commander", "Legendary Creature — Bear", power=1, toughness=1)
    cmd.is_commander = True
    _recompute(eng)
    assert (kraken.power, kraken.toughness) == (base[0] + 2, base[1] + 2)
    p1 = eng.state.player_by_id("p1")
    blocker = filler(eng, "Blocker", "Creature — Bear", player="p2", power=1, toughness=1)
    before = len(p1.hand)
    state = eng.state
    state.current_phase, state.current_step = "combat", "declare_attackers"
    eng.declare_attackers(state.active_player, [{"attacker": kraken, "defender": eng.legal_defenders_for(state.active_player)[0]}])
    state.current_step = "declare_blockers"
    eng.declare_blockers(eng.state.player_by_id("p2"), [{"blocker": blocker, "attacker": kraken}])
    eng.resolve_until_stable()
    answer(eng)
    assert len(p1.hand) == before + 2


def test_vihaan_turns_all_treasures_into_creatures_until_end_of_turn_and_they_keep_their_abilities():
    eng = game()
    card(eng, "Vihaan, Goldwaker")
    t1 = filler(eng, "Treasure", "Token Artifact — Treasure")
    t2 = filler(eng, "Treasure", "Token Artifact — Treasure")
    other = filler(eng, "Spare", "Artifact")
    step(eng, "begin_combat")
    answer(eng)
    _recompute(eng)
    for t in (t1, t2):
        assert t.is_creature and (t.power, t.toughness) == (3, 3)
        assert continuous.has_subtype(t, "Construct") and continuous.has_subtype(t, "Assassin")
        assert continuous.has_subtype(t, "Treasure")  # "in addition to their other types"
    assert not other.is_creature


def test_shadow_puppeteers_makes_an_attacking_flyer_a_red_4_4_dragon():
    eng = game()
    card(eng, "Shadow Puppeteers")
    flyer = filler(eng, "Flyer", "Creature — Bird", power=1, toughness=1, keywords=["Flying"])
    _recompute(eng)
    from tests.support.deck_batch import attack
    attack(eng, [flyer])
    answer(eng)
    _recompute(eng)
    assert (flyer.power, flyer.toughness) == (4, 4)
    assert continuous.has_subtype(flyer, "Dragon") and continuous.has_subtype(flyer, "Bird")
    assert "R" in flyer.colors


def test_energybending_gives_every_land_all_basic_land_types_and_draws():
    eng = game(library=10)
    p1 = eng.state.player_by_id("p1")
    land = filler(eng, "Wastes", "Land")
    spell = card(eng, "Energybending", zone=Zone.HAND)
    before = len(p1.hand)
    cast(eng, spell)
    _recompute(eng)
    for basic in ("Plains", "Island", "Swamp", "Mountain", "Forest"):
        assert continuous.has_subtype(land, basic)
    assert len(p1.hand) == before  # cast one card, drew one
    # Ruling 2025-10-02: a land with every basic land type taps for any colour of mana (RULE 305.6).
    p1.mana_pool.empty() if hasattr(p1.mana_pool, "empty") else None
    produced = []
    for index in range(5):
        land.tapped = False
        produced.append(eng.tap_for_mana(p1, land, ability_index=index))
    colours = {c for added in produced for c, n in added.items() if n}
    assert colours >= set("WUBRG")


def test_katilda_rising_dawn_aura_grants_flying_lifelink_protection_and_scales_with_spirits_and_enchantments():
    eng = game()
    aura = card(eng, "Katilda, Dawnhart Martyr // Katilda's Rising Dawn")
    assert eng.rules.transform_permanent(aura)  # the back face, Katilda's Rising Dawn, is an Aura
    host = filler(eng, "Host", "Creature — Bear", power=2, toughness=2)
    filler(eng, "Ench", "Enchantment")
    _attach(eng, aura, host)
    assert combat.has(host, "flying") and combat.has(host, "lifelink")
    assert host.power == 2 + 2 and host.toughness == 2 + 2  # the Aura and the other enchantment you control


def test_poppet_stitcher_makes_creature_tokens_vanilla_3_3s():
    eng = game()
    factory = card(eng, "Poppet Stitcher // Poppet Factory")
    assert eng.rules.transform_permanent(factory)  # the back face, Poppet Factory
    token = filler(eng, "Token", "Token Creature — Goblin", power=1, toughness=1, keywords=["Flying"])
    token.is_token = True
    other = filler(eng, "Card", "Creature — Bear", power=1, toughness=1, keywords=["Flying"])
    _recompute(eng)
    assert (token.power, token.toughness) == (3, 3) and getattr(token, "loses_all_abilities", False)
    assert (other.power, other.toughness) == (1, 1) and not getattr(other, "loses_all_abilities", False)


def test_noble_purse_enters_tapped_with_three_coin_counters():
    eng = game()
    purse = card(eng, "Noble's Purse", zone=Zone.HAND)
    cast(eng, purse)
    answer(eng)
    assert purse.zone == Zone.BATTLEFIELD and purse.tapped
    assert purse.counters.get("coin") == 3


def test_reidane_makes_opponents_snow_lands_enter_tapped_but_not_other_lands():
    from mtg_analyzer.models.game.game_object import GameObject

    eng = game()
    card(eng, "Reidane, God of the Worthy // Valkmira, Protector's Shield")
    snow = filler(eng, "Snow-Covered Forest", "Basic Snow Land — Forest", zone=Zone.HAND).card
    plain = filler(eng, "Forest", "Basic Land — Forest", zone=Zone.HAND).card
    # RULE 110.5b / 205.4c: only the opponents' snow lands enter tapped.
    assert continuous.enters_tapped_from_static(eng.state, GameObject(snow, owner_id="p2")) is True
    assert continuous.enters_tapped_from_static(eng.state, GameObject(plain, owner_id="p2")) is False
    assert continuous.enters_tapped_from_static(eng.state, GameObject(snow, owner_id="p1")) is False


def test_hancock_buffs_other_zombies_and_mutants_by_its_counters():
    eng = game()
    hancock = card(eng, "Hancock, Ghoulish Mayor")
    zombie = filler(eng, "Z", "Creature — Zombie", power=1, toughness=1)
    mutant = filler(eng, "M", "Creature — Mutant", power=1, toughness=1)
    both = filler(eng, "Both", "Creature — Zombie Mutant", power=1, toughness=1)
    bear = filler(eng, "B", "Creature — Bear", power=1, toughness=1)
    hancock.counters["+1/+1"] = 2
    hancock.counters["shield"] = 1
    _recompute(eng)
    assert zombie.power == 4 and mutant.power == 4 and both.power == 4  # all three counters count (RULE 122.1)
    assert bear.power == 1


def test_kinbinding_counts_every_creature_that_entered_including_tokens():
    eng = game()
    card(eng, "Kinbinding")
    mine = filler(eng, "Old", "Creature — Bear", power=1, toughness=1)
    _recompute(eng)
    base = mine.power
    from tests.support.deck_batch import enter
    new = filler(eng, "New", "Creature — Bear", power=1, toughness=1)
    enter(eng, new)
    tok = filler(eng, "Tok", "Token Creature — Bear", power=1, toughness=1)
    tok.is_token = True
    enter(eng, tok)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=1, toughness=1)
    enter(eng, theirs)
    _recompute(eng)
    assert mine.power == base + 2  # two creatures entered under my control; the opponent's does not count


def test_blazing_sunsteel_gets_plus_one_power_for_each_opponent():
    eng = game(players=3)
    sun = card(eng, "Blazing Sunsteel")
    host = filler(eng, "Host", "Creature — Bear", power=1, toughness=1)
    _attach(eng, sun, host)
    assert host.power == 3 and host.toughness == 1


def test_getaway_glamer_destroys_only_a_creature_with_the_greatest_power():
    for target_power, destroyed in ((5, True), (3, False)):
        eng = game()
        spell = card(eng, "Getaway Glamer", zone=Zone.HAND)
        target = filler(eng, "Target", "Creature — Bear", player="p2", power=target_power, toughness=2)
        filler(eng, "Peer", "Creature — Bear", power=4, toughness=2)
        main_phase(eng)
        p1 = eng.state.player_by_id("p1")
        p1.mana_pool.add_many(RICH)
        eng.cast_spell(p1, spell, targets=[target], mode=[1])
        eng.resolve_until_stable()
        assert (target.zone == Zone.GRAVEYARD) is destroyed


def test_katilda_aura_protection_from_vampires_is_granted():
    eng = game()
    aura = card(eng, "Katilda, Dawnhart Martyr // Katilda's Rising Dawn")
    assert eng.rules.transform_permanent(aura)
    host = filler(eng, "Host", "Creature — Bear", power=2, toughness=2)
    _attach(eng, aura, host)
    vampire = filler(eng, "Bat", "Creature — Vampire", player="p2", power=1, toughness=1)
    bear = filler(eng, "Cub", "Creature — Bear", player="p2", power=1, toughness=1)
    assert combat.is_protected_from(host, vampire) and not combat.is_protected_from(host, bear)


def test_mirror_shield_destroys_a_deathtouch_blocker_and_spares_a_plain_one():
    """Side gain of the grantable "becomes blocked" trigger (RULE 603.2, 509.1): the equipped creature gets +0/+2 and hexproof
    and destroys a creature with deathtouch that blocks it; a blocker without deathtouch is untouched."""
    for keywords, destroyed in ((["Deathtouch"], True), ([], False)):
        eng = game()
        shield = card(eng, "Mirror Shield")
        host = filler(eng, "Host", "Creature — Bear", power=2, toughness=2)
        _attach(eng, shield, host)
        assert (host.power, host.toughness) == (2, 4) and combat.has(host, "hexproof")
        blocker = filler(eng, "Blocker", "Creature — Snake", player="p2", power=1, toughness=1, keywords=keywords)
        state = eng.state
        state.current_phase, state.current_step = "combat", "declare_attackers"
        eng.declare_attackers(state.active_player, [{"attacker": host, "defender": eng.legal_defenders_for(state.active_player)[0]}])
        state.current_step = "declare_blockers"
        eng.declare_blockers(state.player_by_id("p2"), [{"blocker": blocker, "attacker": host}])
        eng.resolve_until_stable()
        answer(eng)
        assert (blocker.zone == Zone.GRAVEYARD) is destroyed
