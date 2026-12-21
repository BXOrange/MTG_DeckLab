"""PAR-342 milestone 4: static and quoted grants, each real cached card executed on the real engine.

RULE 614.1c (enters tapped), 613.1d / 205.3 (type additions), 702.16 (protection), 702.9 / 613.1f (keyword grants),
603.4 (intervening if), 608.2d (variable payment), 701.44 (explore).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.game.game_object import GameObject, Zone
from tests.support.deck_batch import answer, attack, card, cast, filler, game, main_phase, stack_library, step


def test_phyrexian_censor_taps_every_non_phyrexian_creature_as_it_enters_for_every_player():
    eng = game()
    card(eng, "Phyrexian Censor")
    bear = filler(eng, "Bear", "Creature — Bear", zone=Zone.HAND).card
    phyrexian = filler(eng, "Praetor", "Creature — Phyrexian Wizard", zone=Zone.HAND).card
    for owner in ("p1", "p2"):
        assert continuous.enters_tapped_from_static(eng.state, GameObject(bear, owner_id=owner)) is True
        assert continuous.enters_tapped_from_static(eng.state, GameObject(phyrexian, owner_id=owner)) is False
    land = filler(eng, "Wood", "Basic Land — Forest", zone=Zone.HAND).card
    assert continuous.enters_tapped_from_static(eng.state, GameObject(land, owner_id="p1")) is False  # creatures only


def test_laughing_jasper_flint_makes_only_creatures_you_control_but_dont_own_mercenaries():
    # Official ruling 2024-04-12: the grant applies to creatures you control but don't own as they enter.
    eng = game()
    card(eng, "Laughing Jasper Flint")
    stolen = filler(eng, "Stolen", "Creature — Elf", player="p2", power=2, toughness=2)
    stolen.controller_id = "p1"
    own = filler(eng, "Own", "Creature — Elf", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=2, toughness=2)
    eng.recompute_continuous_effects()
    assert continuous.has_subtype(stolen, "Mercenary")
    assert continuous.has_subtype(stolen, "Elf")  # "in addition to its other types"
    assert not continuous.has_subtype(own, "Mercenary") and not continuous.has_subtype(theirs, "Mercenary")
    stolen.controller_id = "p2"  # control returns: the grant ends with it
    eng.recompute_continuous_effects()
    assert not continuous.has_subtype(stolen, "Mercenary")


def test_dion_gives_flying_to_itself_and_other_knights_on_your_turn_only():
    # Official ruling 2025-06-06: Dion has flying during your turn even if it somehow isn't a Knight.
    eng = game()
    dion = card(eng, "Dion, Bahamut's Dominant")
    knight = filler(eng, "Sir", "Creature — Human Knight", power=2, toughness=2)
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    eng.state.active_player_index = 0
    eng.recompute_continuous_effects()
    assert combat.has(dion, "flying") and combat.has(knight, "flying") and not combat.has(bear, "flying")
    eng.state.active_player_index = 1
    eng.recompute_continuous_effects()
    assert not combat.has(dion, "flying") and not combat.has(knight, "flying")


def test_scion_of_draco_gives_each_creature_the_keyword_of_each_of_its_colours():
    eng = game()
    card(eng, "Scion of Draco")
    white = filler(eng, "White", "Creature — Soldier", power=1, toughness=1, mana_cost_string="{W}")
    blue_black = filler(eng, "Blue black", "Creature — Wizard", power=1, toughness=1, mana_cost_string="{U}{B}")
    red = filler(eng, "Red", "Creature — Goblin", power=1, toughness=1, mana_cost_string="{R}")
    green = filler(eng, "Green", "Creature — Elf", power=1, toughness=1, mana_cost_string="{G}")
    colorless = filler(eng, "Colorless", "Artifact Creature — Golem", power=1, toughness=1)
    theirs = filler(eng, "Theirs", "Creature — Soldier", player="p2", power=1, toughness=1, mana_cost_string="{W}")
    eng.recompute_continuous_effects()
    assert combat.has(white, "vigilance") and not combat.has(white, "trample")
    assert combat.has(blue_black, "hexproof") and combat.has(blue_black, "lifelink")
    assert combat.has(red, "first_strike") and combat.has(green, "trample")
    assert not any(combat.has(colorless, k) for k in ("vigilance", "hexproof", "lifelink", "first_strike", "trample"))
    assert not combat.has(theirs, "vigilance")  # "creature you control"


def test_unctus_gives_other_blue_creatures_a_loot_trigger_when_they_become_tapped():
    eng = game(library=10)
    unctus = card(eng, "Unctus, Grand Metatect")
    blue = filler(eng, "Blue", "Creature — Wizard", power=1, toughness=1, mana_cost_string="{U}")
    red = filler(eng, "Red", "Creature — Goblin", power=1, toughness=1, mana_cost_string="{R}")
    p1 = eng.state.player_by_id("p1")
    filler(eng, "Spare", "Creature", zone=Zone.HAND)
    eng.recompute_continuous_effects()
    hand_before, library_before = len(p1.hand), len(p1.library)
    eng.rules.set_tapped(red, True)
    eng.resolve_until_stable()
    answer(eng)
    assert len(p1.library) == library_before  # a red creature has no loot
    eng.rules.set_tapped(blue, True)
    eng.resolve_until_stable()
    answer(eng)
    assert len(p1.library) == library_before - 1 and len(p1.hand) == hand_before  # drew one, discarded one
    assert unctus.name == "Unctus, Grand Metatect"


def test_wand_of_orcus_grants_deathtouch_to_the_equipped_creature_and_your_zombies_when_it_attacks():
    eng = game()
    wand = card(eng, "Wand of Orcus")
    host = filler(eng, "Host", "Creature — Human", power=2, toughness=2)
    zombie = filler(eng, "Walker", "Creature — Zombie", power=2, toughness=2)
    other = filler(eng, "Other", "Creature — Human", power=2, toughness=2)
    theirs = filler(eng, "TheirZombie", "Creature — Zombie", player="p2", power=2, toughness=2)
    wand.attached_to = host.instance_id
    eng.recompute_continuous_effects()
    attack(eng, [host])
    eng.recompute_continuous_effects()
    assert combat.has(host, "deathtouch") and combat.has(zombie, "deathtouch")
    assert not combat.has(other, "deathtouch") and not combat.has(theirs, "deathtouch")


def test_rammas_echor_gives_your_defenders_exalted_for_the_turn_at_the_start_of_combat():
    eng = game()
    card(eng, "Rammas Echor, Ancient Shield")
    wall = filler(eng, "Wall", "Creature — Wall", power=0, toughness=4, keywords=["Defender"])
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    eng.recompute_continuous_effects()
    step(eng, "begin_combat")
    eng.recompute_continuous_effects()
    assert combat.has(wall, "exalted") and not combat.has(bear, "exalted")


def test_absolute_virtue_protects_its_controller_from_opponent_sources_only():
    # Official ruling 2025-06-06: protection from a player is protection from each object that player controls.
    eng = game()
    card(eng, "Absolute Virtue")
    mine = filler(eng, "Mine", "Creature — Bear", power=3, toughness=3)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=3, toughness=3)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    assert continuous.player_protected_from_source(eng.state, p1, theirs) is True
    assert continuous.player_protected_from_source(eng.state, p1, mine) is False
    assert continuous.player_protected_from_source(eng.state, p2, mine) is False
    life = p1.life
    eng.rules.deal_damage(p1, 3, source=theirs)
    assert p1.life == life  # damage from an opponent's source is prevented (RULE 702.16e)
    eng.rules.deal_damage(p1, 3, source=mine)
    assert p1.life == life - 3


def test_the_ten_rings_draws_up_to_ten_cards_at_your_end_step_and_not_when_the_hand_is_full():
    eng = game(library=20)
    card(eng, "The Ten Rings")
    p1 = eng.state.player_by_id("p1")
    for i in range(7):
        filler(eng, f"In hand {i}", "Creature", zone=Zone.HAND)
    step(eng, "end")
    assert len(p1.hand) == 10  # drew the difference: three
    step(eng, "end")
    assert len(p1.hand) == 10  # not fewer than ten any more: nothing drawn
    assert continuous.has_no_maximum_hand_size(eng.state, p1) is False


def test_the_ten_rings_does_not_trigger_on_an_opponents_end_step():
    eng = game(library=20)
    card(eng, "The Ten Rings")
    p1 = eng.state.player_by_id("p1")
    eng.state.active_player_index = 1  # RULE 513: "your end step" is the controller's own
    step(eng, "end", player="p2")
    assert len(p1.hand) == 0


def _amalia_gain_life(top_is_land, power_before):
    """Amalia with ``power_before`` once it has explored a land (a nonland top card adds a +1/+1 counter first)."""
    eng = game(library=10)
    amalia = card(eng, "Amalia Benavides Aguirre")
    other = filler(eng, "Other", "Creature — Bear", power=2, toughness=2)
    foe = filler(eng, "Foe", "Creature — Bear", player="p2", power=2, toughness=2)
    eng.recompute_continuous_effects()
    amalia.counters["+1/+1"] = power_before - amalia.power
    eng.recompute_continuous_effects()
    assert amalia.power == power_before
    if not top_is_land:
        stack_library(eng, "p1", filler(eng, "Spell", "Sorcery", zone=Zone.LIBRARY))
    eng.rules.gain_life(eng.state.player_by_id("p1"), 1)
    eng.resolve_until_stable()
    answer(eng)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    return amalia, other, foe


def test_amalia_wipes_the_other_creatures_only_when_its_power_is_exactly_twenty_after_exploring():
    # Official ruling 2023-11-10: the power must be exactly 20 as the ability resolves, after it finishes exploring.
    amalia, other, foe = _amalia_gain_life(top_is_land=True, power_before=20)  # a land: no counter, stays 20
    assert amalia.power == 20 and amalia.zone == Zone.BATTLEFIELD
    assert other.zone != Zone.BATTLEFIELD and foe.zone != Zone.BATTLEFIELD
    amalia, other, foe = _amalia_gain_life(top_is_land=False, power_before=19)  # a nonland: counter makes it 20
    assert amalia.power == 20
    assert other.zone != Zone.BATTLEFIELD and foe.zone != Zone.BATTLEFIELD


def test_amalia_leaves_the_board_alone_at_any_other_power_and_explore_still_happens():
    for top_is_land, power in ((True, 19), (False, 20), (True, 21)):
        amalia, other, foe = _amalia_gain_life(top_is_land=top_is_land, power_before=power)
        assert other.zone == Zone.BATTLEFIELD and foe.zone == Zone.BATTLEFIELD, (top_is_land, power)
        assert amalia.zone == Zone.BATTLEFIELD


def test_collective_voyage_fetches_basic_lands_for_each_player_equal_to_all_the_mana_paid():
    eng = game(library=10)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    spell = card(eng, "Collective Voyage", zone=Zone.HAND)
    main_phase(eng)
    p1.mana_pool.add_many({"G": 1})
    eng.cast_spell(p1, spell)
    p1.mana_pool.add("C", 3)
    p2.mana_pool.add("C", 3)
    lands = lambda p: [o for o in eng.state.battlefield if o.controller_id == p.id and o.is_land]
    before = {p.id: len(lands(p)) for p in (p1, p2)}
    eng.rules.resolve_top_of_stack()
    for who, amount in (("p1", 2), ("p2", 1)):  # "starting with you"
        choice = eng.state.pending_choice
        assert choice["player_id"] == who
        eng.resolve_pending_choice(f"pay_x:{amount}")
    answer(eng)
    eng.resolve_until_stable()
    for p in (p1, p2):
        fetched = lands(p)[before[p.id]:]
        assert len(fetched) == 3 and all(o.tapped for o in fetched)  # X is the total paid by everyone: 2 + 1
    assert p1.mana_pool.total() == 1 and p2.mana_pool.total() == 2  # each paid only their own share


def test_mind_flayer_steals_the_target_for_as_long_as_you_control_it():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    flayer = card(eng, "Mind Flayer", zone=Zone.HAND)
    cast(eng, flayer)
    answer(eng)
    eng.resolve_until_stable()
    assert victim.controller_id == "p1"
    eng.rules.destroy(flayer)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert victim.controller_id == "p2"  # RULE 611.2b: control lasts only as long as you control Mind Flayer


def test_mind_flayer_changes_nothing_when_it_left_before_its_ability_resolved():
    # Official ruling 2021-07-23: if Mind Flayer leaves the battlefield before the ability resolves, control doesn't change.
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    flayer = card(eng, "Mind Flayer", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many({"U": 2, "C": 3})
    eng.cast_spell(p1, flayer)
    eng.rules.resolve_top_of_stack()  # the creature spell resolves; the enters trigger goes on the stack
    answer(eng)
    eng.rules.destroy(flayer)  # in response, before the trigger resolves
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert victim.controller_id == "p2"


def test_dionus_untaps_a_tapped_elf_and_grows_it_once_each_turn_on_your_turn_only():
    # Side gain of the granted "becomes tapped" trigger: "untap it" is the Elf itself, once per turn per Elf (RULE 603.2).
    eng = game()
    card(eng, "Dionus, Elvish Archdruid")
    elf = filler(eng, "Elf A", "Creature — Elf", power=1, toughness=1)
    other_elf = filler(eng, "Elf B", "Creature — Elf", power=1, toughness=1)
    bear = filler(eng, "Bear", "Creature — Bear", power=1, toughness=1)
    eng.recompute_continuous_effects()
    eng.rules.set_tapped(elf, True)
    eng.resolve_until_stable()
    assert not elf.tapped and elf.counters.get("+1/+1") == 1
    assert not other_elf.tapped and other_elf.counters.get("+1/+1") is None and not bear.tapped
    eng.rules.set_tapped(elf, True)
    eng.resolve_until_stable()
    assert elf.tapped and elf.counters.get("+1/+1") == 1  # "triggers only once each turn"
    eng.rules.set_tapped(bear, True)
    eng.resolve_until_stable()
    assert bear.tapped  # not an Elf
    eng.state.active_player_index = 1  # "during your turn": an opponent's turn does not trigger it
    eng.rules.set_tapped(other_elf, True)
    eng.resolve_until_stable()
    assert other_elf.tapped and other_elf.counters.get("+1/+1") is None


def test_collective_voyage_with_nobody_paying_fetches_nothing_and_is_still_resolved():
    # Official ruling 2011-09-22: any number of lands up to X is allowed, including zero.
    eng = game(library=10)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    spell = card(eng, "Collective Voyage", zone=Zone.HAND)
    main_phase(eng)
    p1.mana_pool.add("G", 1)
    eng.cast_spell(p1, spell)
    p1.mana_pool.add("C", 1)
    p2.mana_pool.add("C", 1)
    before = sum(1 for o in eng.state.battlefield if o.is_land)
    eng.rules.resolve_top_of_stack()
    for _ in ("p1", "p2"):
        eng.resolve_pending_choice("decline")
    answer(eng)
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None and not eng.state.stack
    assert sum(1 for o in eng.state.battlefield if o.is_land) == before and spell.zone == Zone.GRAVEYARD
