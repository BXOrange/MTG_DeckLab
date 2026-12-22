"""PAR-353 batch 1: hand-authored cards, each executed on the real engine with its real cached card.

RULE 608.2 (resolution), 603 (triggers), 614 (replacement), 701 (keyword actions).
"""
from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import RICH, activate, answer, attack, card, cast, enter, filler, game, pick_label, put_on_battlefield, stack_library, step


def _in_hand(eng, obj):
    return obj in eng.state.player_by_id(obj.owner_id).hand


# -- Whelming Wave ------------------------------------------------------------------------------------------------------

def test_whelming_wave_spares_only_the_listed_creature_types():
    eng = game()
    bear = filler(eng, "Bear", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Elf", player="p2", power=2, toughness=2)
    kraken = filler(eng, "Kraken", "Creature — Kraken", power=5, toughness=5)
    serpent = filler(eng, "Serpent", "Creature — Serpent", player="p2", power=5, toughness=5)
    wave = card(eng, "Whelming Wave", zone=Zone.HAND)
    cast(eng, wave)
    assert _in_hand(eng, bear) and _in_hand(eng, theirs)
    assert kraken.zone == Zone.BATTLEFIELD and serpent.zone == Zone.BATTLEFIELD


# -- Scourge of Fleets --------------------------------------------------------------------------------------------------

def test_scourge_of_fleets_bounces_opposing_creatures_up_to_the_island_count():
    eng = game()
    for i in range(2):
        card(eng, "Island")
    small = filler(eng, "Small", "Creature — Bear", player="p2", power=1, toughness=2)
    big = filler(eng, "Big", "Creature — Bear", player="p2", power=3, toughness=3)
    mine = filler(eng, "Mine", "Creature — Bear", power=1, toughness=1)
    put_on_battlefield(eng, "Scourge of Fleets")
    answer(eng)
    assert _in_hand(eng, small) and big.zone == Zone.BATTLEFIELD and mine.zone == Zone.BATTLEFIELD


# -- Pact of the Serpent ------------------------------------------------------------------------------------------------

def test_pact_of_the_serpent_counts_the_targets_creatures_of_the_chosen_type():
    eng = game(library=10)
    for i in range(2):
        filler(eng, f"Elf{i}", "Creature — Elf", player="p2", power=1, toughness=1)
    filler(eng, "Goblin", "Creature — Goblin", player="p2", power=1, toughness=1)
    filler(eng, "MyElf", "Creature — Elf", power=1, toughness=1)
    pact = card(eng, "Pact of the Serpent", zone=Zone.HAND)
    victim = eng.state.player_by_id("p2")
    hand_before, life_before = len(victim.hand), victim.life
    cast(eng, pact, targets=[victim])
    answer(eng, pick_label("Elf"))
    assert len(victim.hand) == hand_before + 2 and victim.life == life_before - 2  # the two Elves, not the Goblin or my Elf


# -- Chain of Vapor -----------------------------------------------------------------------------------------------------

def test_chain_of_vapor_bounces_then_the_controller_may_sacrifice_a_land_to_copy():
    eng = game()
    rock = filler(eng, "Rock", "Artifact", player="p2", mv=2)
    land = card(eng, "Forest", player="p2")
    other = filler(eng, "Other", "Artifact", player="p1", mv=1)
    vapor = card(eng, "Chain of Vapor", zone=Zone.HAND)
    cast(eng, vapor, targets=[rock])
    answer(eng, pick_label("Ja", "Other"))  # sacrifice, copy, and retarget the copy (p2 decides, not the caster)
    assert _in_hand(eng, rock) and land.zone == Zone.GRAVEYARD
    assert _in_hand(eng, other)  # the copy, retargeted, bounced the caster's artifact


def test_chain_of_vapor_declined_sacrifice_makes_no_copy():
    eng = game()
    rock = filler(eng, "Rock", "Artifact", player="p2", mv=2)
    land = card(eng, "Forest", player="p2")
    other = filler(eng, "Other", "Artifact", player="p1", mv=1)
    vapor = card(eng, "Chain of Vapor", zone=Zone.HAND)
    cast(eng, vapor, targets=[rock])
    answer(eng, pick_label("Nein"))
    assert _in_hand(eng, rock) and land.zone == Zone.BATTLEFIELD and other.zone == Zone.BATTLEFIELD


# -- Bruvac the Grandiloquent -------------------------------------------------------------------------------------------

def test_bruvac_doubles_an_opponents_mill_but_not_its_controllers():
    eng = game(library=10)
    card(eng, "Bruvac the Grandiloquent")
    opp, me = eng.state.player_by_id("p2"), eng.state.player_by_id("p1")
    eng.rules.mill(opp, 2)
    eng.resolve_until_stable()
    assert len(opp.library) == 10 - 4
    eng.rules.mill(me, 2)
    eng.resolve_until_stable()
    assert len(me.library) == 10 - 2


# -- The Mindskinner ----------------------------------------------------------------------------------------------------

def test_the_mindskinner_turns_damage_to_an_opponent_into_mill_for_each_opponent():
    eng = game(players=3, library=10)
    skinner = card(eng, "The Mindskinner")
    p1, p2, p3 = (eng.state.player_by_id(i) for i in ("p1", "p2", "p3"))
    eng.rules.deal_damage(p2, 3, source=skinner)
    eng.resolve_until_stable()
    assert (p2.life, p3.life) == (20, 20)  # prevented
    assert len(p2.library) == 7 and len(p3.library) == 7 and len(p1.library) == 10


def test_the_mindskinner_leaves_damage_from_opposing_sources_alone():
    eng = game(library=10)
    card(eng, "The Mindskinner")
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    me = eng.state.player_by_id("p1")
    eng.rules.deal_damage(me, 2, source=theirs)
    assert me.life == 18


# -- Kogla and Yidaro ---------------------------------------------------------------------------------------------------

def test_kogla_and_yidaro_enters_and_fights_a_creature_you_dont_control():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    kogla = card(eng, "Kogla and Yidaro", zone=Zone.HAND)
    cast(eng, kogla)
    answer(eng, pick_label("kämpft", "fight", "Fight"))
    assert victim.zone == Zone.GRAVEYARD and kogla.zone == Zone.BATTLEFIELD


def test_kogla_and_yidaro_discard_ability_destroys_shuffles_itself_and_draws():
    eng = game(library=5)
    rock = filler(eng, "Rock", "Artifact", player="p2", mv=1)
    kogla = card(eng, "Kogla and Yidaro", zone=Zone.HAND)
    me = eng.state.player_by_id("p1")
    me.mana_pool.add_many({"R": 1, "G": 1, "C": 2})
    from tests.support.deck_batch import main_phase
    main_phase(eng)
    eng.activate_ability(me, kogla, 0, targets=[rock])
    eng.resolve_until_stable()
    assert rock.zone == Zone.GRAVEYARD
    # shuffled into the library from the graveyard, then the draw: the shuffled card may legally be the one drawn
    assert kogla.zone in (Zone.LIBRARY, Zone.HAND)
    assert len(me.hand) == 1 and len(me.library) == 5 and not me.graveyard


# -- The Last Agni Kai --------------------------------------------------------------------------------------------------

def test_the_last_agni_kai_adds_red_for_excess_damage_and_keeps_it_through_the_phase():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=5, toughness=5)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=1, toughness=2)
    kai = card(eng, "The Last Agni Kai", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    cast(eng, kai, pool={"R": 1, "C": 1}, targets=[mine, theirs])
    assert theirs.zone == Zone.GRAVEYARD
    assert p1.mana_pool.pool.get("R", 0) == 3  # 5 damage - 2 lethal
    from mtg_analyzer.game import continuous
    continuous.empty_mana_pool(eng.state, p1)
    assert p1.mana_pool.pool.get("R", 0) == 3  # "don't lose unspent red mana as steps and phases end"


def test_the_last_agni_kai_ignores_excess_damage_dealt_to_your_own_creature():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=6, toughness=6)
    kai = card(eng, "The Last Agni Kai", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    cast(eng, kai, pool={"R": 1, "C": 1}, targets=[mine, theirs])
    assert mine.zone == Zone.GRAVEYARD and p1.mana_pool.pool.get("R", 0) == 0  # only the opponent's creature's excess counts


# -- Overpowering Attack ------------------------------------------------------------------------------------------------

def test_overpowering_attack_untaps_attackers_and_queues_an_extra_combat_and_main_phase():
    eng = game()
    attacker = filler(eng, "Attacker", "Creature — Bear", power=2, toughness=2)
    idle = filler(eng, "Idle", "Creature — Bear", power=2, toughness=2)
    attacker.attacked_this_turn = True
    attacker.tapped = idle.tapped = True
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2)
    theirs.attacked_this_turn = True
    theirs.tapped = True
    spell = card(eng, "Overpowering Attack", zone=Zone.HAND)
    cast(eng, spell)
    assert not attacker.tapped and idle.tapped and theirs.tapped  # only your creatures that attacked
    assert eng.state.pending_extra_combats == [{
        "main_phase_too": True, "after_current_phase": True, "after_second_main": False,
        "untap_controller_id": None, "untap_selector": None,
    }]


# -- Tinybones, the Pickpocket ------------------------------------------------------------------------------------------

def test_tinybones_casts_a_nonland_permanent_from_the_damaged_players_graveyard_with_any_mana():
    eng = game()
    _make_active(eng, "p1")
    bones = card(eng, "Tinybones, the Pickpocket")
    theirs = card(eng, "Llanowar Elves", player="p2", zone=Zone.GRAVEYARD)
    land = card(eng, "Forest", player="p2", zone=Zone.GRAVEYARD)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"U": 1})  # {G} is paid with blue: mana of any type can be spent
    eng.state.current_phase, eng.state.current_step = "combat", "combat_damage"
    eng.rules.deal_damage(eng.state.player_by_id("p2"), 1, source=bones, combat=True)
    eng.resolve_until_stable()
    assert [o["label"] for o in eng.state.pending_choice["options"]] == ["Llanowar Elves"]  # the land is no legal target
    answer(eng, pick_label("Llanowar"), limit=1)
    eng.resolve_until_stable()
    assert eng.state.pending_choice["kind"] == "play_during_resolution"  # RULE 608.2g: offered during the resolution
    session = GameSession(eng, require_setup=False)
    cast_action = next(a for a in session.legal_actions("p1") if a["type"] == "cast_spell")
    session.apply_action(cast_action, "p1")
    eng.resolve_until_stable()
    assert theirs.zone == Zone.BATTLEFIELD and theirs.controller_id == "p1"
    assert land.zone == Zone.GRAVEYARD  # lands are not offered


def _make_active(eng, player_id):
    eng.state.active_player_index = [p.id for p in eng.state.players].index(player_id)
    eng.state.internal_turn.player_id = player_id


# -- Malcolm, Alluring Scoundrel ----------------------------------------------------------------------------------------

def _malcolm_hits(eng, malcolm):
    eng.state.current_phase, eng.state.current_step = "combat", "combat_damage"
    eng.rules.deal_damage(eng.state.player_by_id("p2"), 1, source=malcolm, combat=True)
    eng.resolve_until_stable()


def test_malcolm_counts_chorus_and_offers_the_free_cast_of_the_discard_only_from_four_counters():
    eng = game()
    _make_active(eng, "p1")
    malcolm = card(eng, "Malcolm, Alluring Scoundrel")
    p1 = eng.state.player_by_id("p1")
    spell = filler(eng, "Spell", "Instant", zone=Zone.HAND, mv=3)
    stack_library(eng, "p1", spell)
    malcolm.counters["chorus"] = 2
    _malcolm_hits(eng, malcolm)
    answer(eng, pick_label("Spell"))
    assert malcolm.counters["chorus"] == 3 and eng.state.pending_choice is None  # below four: no cast offer
    assert spell.zone == Zone.GRAVEYARD
    again = filler(eng, "Again", "Instant", zone=Zone.HAND, mv=3)
    stack_library(eng, "p1", again)
    _malcolm_hits(eng, malcolm)
    answer(eng, pick_label("Again"), limit=1)
    eng.resolve_until_stable()
    assert malcolm.counters["chorus"] == 4
    assert eng.state.pending_choice["kind"] == "play_during_resolution"  # four counters: may cast the discarded card


# -- Call Forth the Tempest ---------------------------------------------------------------------------------------------

def test_call_forth_the_tempest_deals_the_other_spells_total_mana_value_to_opposing_creatures():
    eng = game()
    big = filler(eng, "Big", "Creature — Bear", player="p2", power=1, toughness=6)
    small = filler(eng, "Small", "Creature — Bear", player="p2", power=1, toughness=2)
    mine = filler(eng, "Mine", "Creature — Bear", power=1, toughness=2)
    first = filler(eng, "First", "Instant", zone=Zone.HAND, mv=2)
    second = filler(eng, "Second", "Instant", zone=Zone.HAND, mv=3)
    for earlier in (first, second):
        cast(eng, earlier)
    tempest = card(eng, "Call Forth the Tempest", zone=Zone.HAND, without=True)
    cast(eng, tempest, pool={"R": 10, "C": 10})
    answer(eng)
    assert small.zone == Zone.GRAVEYARD and mine.zone == Zone.BATTLEFIELD
    assert big.zone == Zone.BATTLEFIELD and big.damage_marked == 5  # 2 + 3; the Tempest itself (8) is not "other"


# -- Rise of the Witch-king ---------------------------------------------------------------------------------------------

def test_rise_of_the_witch_king_returns_another_permanent_card_but_not_the_sacrificed_one():
    eng = game()
    mine = filler(eng, "MyCreature", "Creature — Bear", power=1, toughness=1)
    theirs = filler(eng, "TheirCreature", "Creature — Bear", player="p2", power=1, toughness=1)
    old = filler(eng, "OldArtifact", "Artifact", zone=Zone.GRAVEYARD, mv=1)
    spell = card(eng, "Rise of the Witch-king", zone=Zone.HAND)
    cast(eng, spell)
    pending = eng.state.pending_choice
    assert pending is not None
    labels = [o["label"] for o in pending["options"]]
    assert "OldArtifact" in labels and "MyCreature" not in labels  # the sacrificed creature is not "another"
    eng.resolve_pending_choice(str(next(o["id"] for o in pending["options"] if o["label"] == "OldArtifact")))
    eng.resolve_until_stable()
    assert mine.zone == Zone.GRAVEYARD and theirs.zone == Zone.GRAVEYARD
    assert old.zone == Zone.BATTLEFIELD


def test_rise_of_the_witch_king_offers_no_return_when_you_had_no_creature_to_sacrifice():
    eng = game()
    theirs = filler(eng, "TheirCreature", "Creature — Bear", player="p2", power=1, toughness=1)
    old = filler(eng, "OldArtifact", "Artifact", zone=Zone.GRAVEYARD, mv=1)
    spell = card(eng, "Rise of the Witch-king", zone=Zone.HAND)
    cast(eng, spell)
    assert theirs.zone == Zone.GRAVEYARD and old.zone == Zone.GRAVEYARD and eng.state.pending_choice is None


# -- Lightning, Army of One ---------------------------------------------------------------------------------------------

def test_lightning_stagger_doubles_damage_to_that_player_and_their_permanents_until_your_next_turn():
    eng = game()
    _make_active(eng, "p1")
    lightning = card(eng, "Lightning, Army of One")
    bystander = filler(eng, "Bystander", "Creature — Bear", player="p2", power=1, toughness=9)
    mine = filler(eng, "Mine", "Creature — Bear", power=1, toughness=9)
    shocker = filler(eng, "Shocker", "Creature — Bear", player="p2", power=1, toughness=9)
    _malcolm_hits(eng, lightning)  # combat damage to p2 (1)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    life = p2.life
    eng.rules.deal_damage(p2, 3, source=shocker)
    assert p2.life == life - 6  # doubled: any source, damage to that player
    eng.rules.deal_damage(bystander, 2, source=shocker)
    assert bystander.damage_marked == 4  # and to a permanent that player controls
    eng.rules.deal_damage(mine, 2, source=shocker)
    assert mine.damage_marked == 2 and p1.life == 21  # not to the other side of the table (21: lifelink)
    assert any(getattr(e, "until_next_turn_of", None) == "p1" for e in p1.player_effects)  # RULE 611.2b: your next turn
