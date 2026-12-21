"""PAR-342 milestone 10: grants to a group or another subject ("<group> get(s) +N/+N / gain(s) <keyword>"), each executed on
the real engine with its real cached card, members and non-members of the group.

RULE 611.2c (a continuous effect from a resolving spell or ability affects the objects it found when it began), 613.4c
(P/T-changing effects, "an additional" stacks), 604.1 (static abilities), 303.4 (an Aura's host), 109.5 (the source's own
exclusion for "other"), 506.2 / 509.1c (attacking you, blocking or blocked by), 702.16 (protection), 702.11b (player hexproof).
"""
from __future__ import annotations

from mtg_analyzer.game import combat
from mtg_analyzer.game.continuous import player_has_hexproof
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, attack, card, cast, enter, filler, game, main_phase

ME, OPP = "p1", "p2"


def _pt(obj):
    return obj.power, obj.toughness


def _recompute(eng):
    eng.recompute_continuous_effects()


def _activate(eng, source, index=0, pool=None, **kw):
    """Activate ``source``'s ability ``index`` paid from ``pool`` (default: plenty of every colour), then resolve it."""
    main_phase(eng)
    player = eng.state.player_by_id(source.controller_id)
    player.mana_pool.add_many(pool if pool is not None else RICH)
    eng.activate_ability(player, source, index, **kw)
    eng.resolve_until_stable()


def _attach(eng, source, host):
    source.attached_to = host.instance_id
    _recompute(eng)


def _bear(eng, name="Bear", player=ME, types="Creature — Bear", power=2, toughness=2, **kw):
    return filler(eng, name, types, player=player, power=power, toughness=toughness, **kw)


def _fill(eng, player, count, types="Creature — Elf", zone=Zone.GRAVEYARD):
    for index in range(count):
        filler(eng, f"Fill{player}{zone.name}{index}", types, player=player, power=1, toughness=1, zone=zone)


# -- two-sided pumps ------------------------------------------------------------------------------------------------------


def test_zealous_persecution_pumps_yours_and_shrinks_your_opponents_until_end_of_turn():
    eng = game()
    mine, theirs = _bear(eng), _bear(eng, "Theirs", OPP)
    cast(eng, card(eng, "Zealous Persecution", zone=Zone.HAND))
    assert _pt(mine) == (3, 3) and _pt(theirs) == (1, 1)


def test_zealous_persecution_does_not_touch_a_creature_that_enters_afterwards():
    # RULE 611.2c: the spell's effect found its objects when it resolved.
    eng = game()
    cast(eng, card(eng, "Zealous Persecution", zone=Zone.HAND))
    late = _bear(eng, "Late")
    _recompute(eng)
    assert _pt(late) == (2, 2)


def test_skulduggery_pumps_your_target_and_shrinks_the_opponents_target_only():
    eng = game()
    mine, other_mine, theirs = _bear(eng), _bear(eng, "Mine2"), _bear(eng, "Theirs", OPP)
    cast(eng, card(eng, "Skulduggery", zone=Zone.HAND), targets=[mine, theirs])
    assert _pt(mine) == (3, 3) and _pt(theirs) == (1, 1) and _pt(other_mine) == (2, 2)


def test_rookie_mistake_gives_two_different_targets_their_own_modifier():
    eng = game()
    first, second, bystander = _bear(eng, "First"), _bear(eng, "Second", OPP), _bear(eng, "Bystander")
    cast(eng, card(eng, "Rookie Mistake", zone=Zone.HAND), targets=[first, second])
    assert _pt(first) == (2, 4) and _pt(second) == (0, 2) and _pt(bystander) == (2, 2)


def test_stronghold_overseer_pumps_shadow_creatures_and_shrinks_the_others():
    eng = game()
    overseer = card(eng, "Stronghold Overseer")
    shaded = _bear(eng, "Shaded", OPP, power=3, toughness=3, keywords=["Shadow"], oracle_text="Shadow")
    plain = _bear(eng, "Plain", power=3, toughness=3)
    _recompute(eng)
    _activate(eng, overseer)
    assert _pt(shaded) == (4, 3)
    assert _pt(plain) == (2, 3)
    assert overseer.power == overseer.card.power + 1  # the Overseer has shadow itself: it is in the pumped group


# -- until end of turn groups ---------------------------------------------------------------------------------------------


def test_hazardous_conditions_shrinks_only_creatures_with_no_counters():
    eng = game()
    bare = _bear(eng, "Bare", power=3, toughness=3)
    marked = _bear(eng, "Marked", power=3, toughness=3)
    marked.counters["+1/+1"] = 1
    _recompute(eng)
    cast(eng, card(eng, "Hazardous Conditions", zone=Zone.HAND))
    assert _pt(bare) == (1, 1)
    assert _pt(marked) == (4, 4)


def test_flowstone_slide_adds_x_power_and_removes_x_toughness_from_every_creature():
    eng = game()
    mine, theirs = _bear(eng, power=2, toughness=5), _bear(eng, "Theirs", OPP, power=1, toughness=4)
    cast(eng, card(eng, "Flowstone Slide", zone=Zone.HAND), pool={"R": 3, "C": 4}, x=2)
    assert _pt(mine) == (4, 3) and _pt(theirs) == (3, 2)


def test_take_to_the_streets_stacks_an_additional_bonus_on_citizens():
    eng = game()
    citizen = _bear(eng, "Citizen", types="Creature — Citizen")
    bear = _bear(eng)
    foe = _bear(eng, "Foe", OPP, types="Creature — Citizen")
    cast(eng, card(eng, "Take to the Streets", zone=Zone.HAND))
    assert _pt(citizen) == (5, 5) and combat.has(citizen, "vigilance")
    assert _pt(bear) == (4, 4) and not combat.has(bear, "vigilance")
    assert _pt(foe) == (2, 2)


def test_rise_of_the_hobgoblins_ability_gives_red_and_white_creatures_first_strike():
    eng = game()
    source = card(eng, "Rise of the Hobgoblins")
    red = _bear(eng, "Red", mana_cost_string="{R}")
    white = _bear(eng, "White", mana_cost_string="{W}")
    green = _bear(eng, "Green", mana_cost_string="{G}")
    foe = _bear(eng, "Foe", OPP, mana_cost_string="{R}")
    _recompute(eng)
    _activate(eng, source)
    assert combat.has(red, "first strike") and combat.has(white, "first strike")
    assert not combat.has(green, "first strike") and not combat.has(foe, "first strike")


# -- triggered and activated groups with a membership filter -------------------------------------------------------------


def test_triceraton_commander_pumps_other_dinosaurs_when_it_attacks():
    eng = game()
    commander = card(eng, "Triceraton Commander", without=True)
    dino = _bear(eng, "Dino", types="Creature — Dinosaur")
    bear = _bear(eng)
    foe_dino = _bear(eng, "FoeDino", OPP, types="Creature — Dinosaur")
    commander.summoning_sick = False
    attack(eng, [commander])
    assert _pt(dino) == (3, 3) and combat.has(dino, "flying")
    assert _pt(bear) == (2, 2) and not combat.has(bear, "flying")
    assert _pt(foe_dino) == (2, 2)
    assert commander.power == commander.card.power  # "other than ~"


def test_sprite_noble_pumps_only_other_flyers_you_control():
    eng = game()
    noble = card(eng, "Sprite Noble")
    flyer = _bear(eng, "Flyer", keywords=["Flying"], oracle_text="Flying")
    ground = _bear(eng, "Ground")
    foe_flyer = _bear(eng, "FoeFlyer", OPP, keywords=["Flying"], oracle_text="Flying")
    _recompute(eng)
    before = noble.power
    assert _pt(flyer) == (2, 3)  # the static "other creatures you control with flying get +0/+1"
    _activate(eng, noble, 0)
    assert _pt(flyer) == (3, 3) and _pt(ground) == (2, 2) and _pt(foe_flyer) == (2, 2)
    assert noble.power == before


def test_junkyard_genius_gives_other_creatures_menace_and_haste_and_power_after_the_sacrifice():
    eng = game()
    genius = card(eng, "Junkyard Genius")
    fodder, bear = _bear(eng, "Fodder"), _bear(eng)
    foe = _bear(eng, "Foe", OPP)
    before = genius.power
    _activate(eng, genius, 0, sacrifice_choice=fodder.instance_id)
    assert fodder.zone == Zone.GRAVEYARD
    assert _pt(bear) == (3, 2) and combat.has(bear, "menace") and combat.has(bear, "haste")
    assert _pt(foe) == (2, 2) and genius.power == before


def test_devoted_paladin_pumps_your_creatures_when_it_enters():
    eng = game()
    bear, foe = _bear(eng), _bear(eng, "Foe", OPP)
    paladin = card(eng, "Devoted Paladin", zone=Zone.HAND)
    cast(eng, paladin)
    assert _pt(bear) == (3, 3) and combat.has(bear, "vigilance")
    assert _pt(foe) == (2, 2)


def test_pendelhaven_elder_pumps_exactly_the_one_one_creatures_you_control():
    eng = game()
    elder = card(eng, "Pendelhaven Elder")
    tiny = _bear(eng, "Tiny", power=1, toughness=1)
    wide = _bear(eng, "Wide", power=1, toughness=2)
    big = _bear(eng, "Big", power=2, toughness=1)
    foe_tiny = _bear(eng, "FoeTiny", OPP, power=1, toughness=1)
    _recompute(eng)
    _activate(eng, elder, 0)
    assert _pt(tiny) == (2, 3)
    assert _pt(wide) == (1, 2) and _pt(big) == (2, 1) and _pt(foe_tiny) == (1, 1)


def test_tromp_the_domains_counts_basic_land_types_among_your_lands():
    eng = game()
    bear, foe = _bear(eng), _bear(eng, "Foe", OPP)
    card(eng, "Forest"), card(eng, "Island"), card(eng, "Forest")
    _recompute(eng)
    cast(eng, card(eng, "Tromp the Domains", zone=Zone.HAND))
    assert _pt(bear) == (4, 4) and combat.has(bear, "trample")  # Forest and Island: two basic land types among the lands you control
    assert _pt(foe) == (2, 2)


# -- Auras and Equipment counting the HOST's controller's zones (RULE 303.4, 109.4) ----------------------------------------


def test_righteous_authority_counts_the_hosts_controllers_hand_not_the_auras_controllers():
    eng = game()
    host = _bear(eng, "Host", OPP)
    aura = card(eng, "Righteous Authority")
    _fill(eng, OPP, 3, zone=Zone.HAND)
    _fill(eng, ME, 1, zone=Zone.HAND)
    _attach(eng, aura, host)
    assert _pt(host) == (5, 5)  # 2/2 + one per card in the OPPONENT's hand


def test_deaths_approach_counts_creature_cards_in_the_hosts_controllers_graveyard():
    eng = game()
    host = _bear(eng, "Host", OPP, power=4, toughness=4)
    aura = card(eng, "Death's Approach")
    _fill(eng, OPP, 2)  # creature cards
    filler(eng, "Relic", "Artifact", player=OPP, zone=Zone.GRAVEYARD)
    _fill(eng, ME, 3)
    _attach(eng, aura, host)
    assert _pt(host) == (2, 2)


def test_disturbing_conversion_shrinks_power_by_the_hosts_controllers_graveyard_size():
    eng = game()
    host = _bear(eng, "Host", OPP, power=4, toughness=4)
    aura = card(eng, "Disturbing Conversion")
    _fill(eng, OPP, 3)
    _fill(eng, ME, 2)
    _attach(eng, aura, host)
    assert _pt(host) == (1, 4)  # -X/-0 with X = 3


def test_the_hosts_controller_count_follows_a_change_of_control_of_the_host():
    eng = game()
    host = _bear(eng, "Host", OPP)
    aura = card(eng, "Righteous Authority")
    _fill(eng, OPP, 1, zone=Zone.HAND)
    _fill(eng, ME, 4, zone=Zone.HAND)
    _attach(eng, aura, host)
    assert host.power == 3
    host.controller_id = ME
    _recompute(eng)
    assert host.power == 6


# -- Auras and Equipment granting more than a keyword ----------------------------------------------------------------------


def test_indrik_umbra_forces_every_creature_able_to_block_the_host_to_block_it():
    eng = game()
    host = _bear(eng, "Host", power=2, toughness=2)
    aura = card(eng, "Indrik Umbra")
    _attach(eng, aura, host)
    assert _pt(host) == (6, 6) and combat.has(host, "first strike")
    assert combat.has(host, "all_must_block")
    other = _bear(eng, "Other")
    assert not combat.has(other, "all_must_block")


def test_swashbuckler_s_whip_gives_the_equipped_creature_reach_and_two_activated_abilities():
    eng = game()
    host, bystander = _bear(eng, "Host"), _bear(eng, "Bystander")
    whip = card(eng, "Swashbuckler's Whip")
    foe = _bear(eng, "Foe", OPP)
    _attach(eng, whip, host)
    assert combat.has(host, "reach") and not combat.has(bystander, "reach")
    host.summoning_sick = False
    _activate(eng, host, 0, targets=[foe])
    assert foe.tapped


def test_alms_beast_gives_lifelink_to_creatures_blocking_or_blocked_by_it_only():
    eng = game()
    beast = card(eng, "Alms Beast")
    bystander = _bear(eng, "Bystander", OPP)
    blocker = _bear(eng, "Blocker", OPP)
    beast.summoning_sick = False
    assert not combat.has(blocker, "lifelink")
    attack(eng, [beast])
    eng.state.current_step = "declare_blockers"
    eng.declare_blockers(eng.state.player_by_id(OPP), [{"blocker": blocker, "attacker": beast}])
    _recompute(eng)
    assert combat.has(blocker, "lifelink") and not combat.has(bystander, "lifelink")
    assert not combat.has(beast, "lifelink")  # the Beast itself is neither blocking nor blocked by itself


def test_alms_beast_also_covers_the_creature_it_blocks():
    eng = game()
    beast = card(eng, "Alms Beast", player=OPP)
    attacker, idle = _bear(eng, "Attacker"), _bear(eng, "Idle")
    attacker.summoning_sick = False
    attack(eng, [attacker])
    eng.state.current_step = "declare_blockers"
    eng.declare_blockers(eng.state.player_by_id(OPP), [{"blocker": beast, "attacker": attacker}])
    _recompute(eng)
    assert combat.has(attacker, "lifelink") and not combat.has(idle, "lifelink")


# -- you and a group, protection, targets other than the source ---------------------------------------------------------


def test_sigarda_gives_you_and_your_humans_hexproof_but_not_other_creatures_or_the_opponent():
    eng = game()
    sigarda = card(eng, "Sigarda, Heron's Grace")
    human = _bear(eng, "Human", types="Creature — Human")
    bear = _bear(eng)
    foe_human = _bear(eng, "FoeHuman", OPP, types="Creature — Human")
    _recompute(eng)
    assert player_has_hexproof(eng.state, ME) and not player_has_hexproof(eng.state, OPP)
    assert combat.has(human, "hexproof") and not combat.has(bear, "hexproof") and not combat.has(foe_human, "hexproof")
    assert combat.has(sigarda, "hexproof") is False  # Sigarda is an Angel, not a Human


def test_spare_from_evil_protects_your_creatures_from_non_human_creature_sources_only():
    eng = game()
    mine = _bear(eng, "Mine")
    human = _bear(eng, "HumanSource", OPP, types="Creature — Human")
    beast = _bear(eng, "BeastSource", OPP, types="Creature — Beast")
    artifact = filler(eng, "Gem", "Artifact", player=OPP)
    cast(eng, card(eng, "Spare from Evil", zone=Zone.HAND))
    assert combat.is_protected_from(mine, beast)
    assert not combat.is_protected_from(mine, human)
    assert not combat.is_protected_from(mine, artifact)  # not a creature: "non-Human creatures" does not name it


def test_devoted_caretaker_protects_the_target_from_instant_and_sorcery_spells():
    eng = game()
    caretaker = card(eng, "Devoted Caretaker")
    ally = _bear(eng, "Ally")
    caretaker.summoning_sick = False
    _activate(eng, caretaker, 0, targets=[ally])
    instant = filler(eng, "Bolt", "Instant", player=OPP)
    sorcery = filler(eng, "Burn", "Sorcery", player=OPP)
    creature = _bear(eng, "Foe", OPP)
    assert combat.is_protected_from(ally, instant) and combat.is_protected_from(ally, sorcery)
    assert not combat.is_protected_from(ally, creature)


def test_cliffside_rescuer_gives_protection_from_each_opponent_to_the_target_permanent_only():
    eng = game()
    rescuer = card(eng, "Cliffside Rescuer")
    ally, other = _bear(eng, "Ally"), _bear(eng, "Other")
    rescuer.summoning_sick = False
    _activate(eng, rescuer, 0, targets=[ally])
    assert rescuer.zone == Zone.GRAVEYARD  # sacrificed as the cost
    foe_source = _bear(eng, "Foe", OPP)
    assert combat.is_protected_from(ally, foe_source, source_controller_id=OPP)
    assert not combat.is_protected_from(other, foe_source, source_controller_id=OPP)


def test_elegant_entourage_pumps_a_creature_other_than_itself_when_another_creature_enters():
    eng = game()
    entourage = card(eng, "Elegant Entourage")
    ally = _bear(eng, "Ally")
    newcomer = _bear(eng, "Newcomer")
    enter(eng, newcomer)
    from tests.support.deck_batch import answer
    answer(eng)
    _recompute(eng)
    pumped = [obj for obj in (entourage, ally, newcomer) if obj.power > obj.card.power]
    assert len(pumped) == 1 and entourage not in pumped
    assert pumped[0].toughness == pumped[0].card.toughness + 1 and combat.has(pumped[0], "trample")


def test_weed_pruner_poplar_never_offers_itself_as_the_target():
    eng = game()
    poplar = card(eng, "Weed-Pruner Poplar")
    other = _bear(eng, "Other", OPP, power=3, toughness=3)
    from tests.support.deck_batch import step, answer
    step(eng, "upkeep")
    answer(eng)
    _recompute(eng)
    assert _pt(other) == (2, 2)
    assert poplar.toughness == poplar.card.toughness


def test_weed_pruner_poplar_alone_on_the_battlefield_has_no_legal_target():
    eng = game()
    poplar = card(eng, "Weed-Pruner Poplar")
    from tests.support.deck_batch import step, answer
    step(eng, "upkeep")
    answer(eng)
    _recompute(eng)
    assert poplar.toughness == poplar.card.toughness


# -- one target, several coordinated predicates under one duration (RULE 608.2c) -----------------------------------------


def test_traitor_s_clutch_pumps_blackens_and_gives_shadow_to_the_one_target():
    eng = game()
    target, bystander = _bear(eng, "Target", OPP, mana_cost_string="{G}"), _bear(eng, "Bystander", OPP, mana_cost_string="{G}")
    cast(eng, card(eng, "Traitor's Clutch", zone=Zone.HAND), targets=[target])
    assert _pt(target) == (3, 2) and combat.has(target, "shadow") and target.colors == {"B"}
    assert _pt(bystander) == (2, 2) and not combat.has(bystander, "shadow") and bystander.colors == {"G"}


def test_viridescent_wisps_makes_the_target_green_and_pumps_it():
    eng = game()
    target, bystander = _bear(eng, "Target", mana_cost_string="{R}"), _bear(eng, "Bystander", mana_cost_string="{R}")
    cast(eng, card(eng, "Viridescent Wisps", zone=Zone.HAND), targets=[target])
    assert target.colors == {"G"} and _pt(target) == (3, 2)
    assert bystander.colors == {"R"} and _pt(bystander) == (2, 2)


def test_chariot_of_the_sun_gives_flying_and_base_toughness_one_to_your_target():
    eng = game()
    chariot = card(eng, "Chariot of the Sun")
    target, bystander = _bear(eng, "Target", power=2, toughness=5), _bear(eng, "Bystander", power=2, toughness=5)
    _activate(eng, chariot, 0, targets=[target])
    assert combat.has(target, "flying") and _pt(target) == (2, 1)
    assert not combat.has(bystander, "flying") and _pt(bystander) == (2, 5)


def test_stegron_gives_the_target_plus_three_plus_one_and_the_dinosaur_type():
    eng = game()
    stegron = card(eng, "Stegron the Dinosaur Man", zone=Zone.HAND)
    target, bystander = _bear(eng, "Target"), _bear(eng, "Bystander")
    _activate(eng, stegron, 0, targets=[target])
    assert _pt(target) == (5, 3) and target.has_subtype("Dinosaur")
    assert _pt(bystander) == (2, 2) and not bystander.has_subtype("Dinosaur")


def test_mirkwood_channeler_pumps_only_an_elf_you_control_by_your_forest_count():
    eng = game()
    channeler = card(eng, "Mirkwood Channeler")
    elf = _bear(eng, "Elf", types="Creature — Elf")
    bear = _bear(eng)
    foe_elf = _bear(eng, "FoeElf", OPP, types="Creature — Elf")
    card(eng, "Forest"), card(eng, "Forest")
    _recompute(eng)
    from tests.support.deck_batch import answer, pick_label, step
    step(eng, "begin_combat")
    answer(eng, pick_label("Elf"))
    _recompute(eng)
    assert _pt(elf) == (4, 4)  # two Forests
    assert channeler.power == channeler.card.power  # it is an Elf too, but the player picked the other one
    assert _pt(bear) == (2, 2) and _pt(foe_elf) == (2, 2)


# -- fail-closed pins: shapes the new rewrites must keep declining -------------------------------------------------------


def _parser_verdict(name):
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.parser.oracle import parse_oracle
    from mtg_analyzer.services.card_database import CardDatabase

    return parse_oracle(CardDatabase(DB_PATH).get_card(name))


def test_sigil_blessing_stays_unmodeled_because_other_must_exclude_the_chosen_target():
    # RULE 115.3 / 109.5: "other creatures you control" excludes the target, which `excludes_source` cannot express.
    assert not _parser_verdict("Sigil Blessing").modeled


def test_wargling_stays_unmodeled_because_the_leading_duration_covers_both_halves():
    # RULE 611.2: "until end of turn, ~ gets +1/+0 and creatures you control gain trample" -- the duration is for both halves.
    assert not _parser_verdict("Wargling").modeled


def test_creatures_target_player_controls_grants_stay_declined():
    for name in ("Savage Alliance", "Ego Erasure", "Mass Diminish"):
        assert not _parser_verdict(name).modeled, name


def test_the_duration_rewrites_refuse_a_pair_whose_second_subject_excludes_the_first_target():
    from mtg_analyzer.parser.oracle.catalogue.pump_duration_rewrites import move_leading_duration, split_pump_pair

    assert split_pump_pair("target creature you control gets +3/+3 and other creatures you control get +1/+1 until end of turn.") is None
    assert move_leading_duration("until end of turn, ~ gets +1/+0 and creatures you control gain trample.") is None
    assert move_leading_duration("until end of turn, other creatures you control get +1/+0 and gain menace and haste.") == (
        "other creatures you control get +1/+0 and gain menace and haste until end of turn.")


def test_lovestruck_beast_attacks_only_while_you_control_a_one_one_creature():
    # RULE 508.1c: the restriction is checked as attackers are declared; "1/1" is the exact power and toughness (a 2/1 does not count).
    for companion, may_attack in ((("Tiny", 1, 1), True), (("Wide", 2, 1), False)):
        eng = game()
        beast = card(eng, "Lovestruck Beast // Heart's Desire")
        _bear(eng, companion[0], power=companion[1], toughness=companion[2])
        beast.summoning_sick = False
        _recompute(eng)
        try:
            attack(eng, [beast])
        except ValueError:
            assert not may_attack
        assert beast.tapped is may_attack  # attacking taps it (no vigilance); a refused declaration leaves it untapped
