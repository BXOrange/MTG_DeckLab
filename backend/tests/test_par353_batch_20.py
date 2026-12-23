"""PAR-353 batch 20: hand-authored cards, each executed on the real engine with its real cached card.

RULE 508.1b (attacks a player), 406 (exile), 609.4 (mana of any colour), 608.2 (resolution), 603 (triggers).
"""
from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (RICH, activate, answer, attack, card, cast, enter, filler, game, main_phase,
                                      pick_label, put_on_battlefield, stack_library, step)


def _p(eng, pid="p1"):
    return eng.state.player_by_id(pid)


# -- Elder Brain --------------------------------------------------------------------------------------------------------

def test_elder_brain_exiles_the_defenders_hand_they_draw_that_many_and_you_may_play_the_exiled_cards():
    eng = game()
    brain = card(eng, "Elder Brain", without=True)
    bolt = card(eng, "Lightning Bolt", player="p2", zone=Zone.HAND)
    forest = filler(eng, "Spare Forest", "Basic Land — Forest", player="p2", zone=Zone.HAND)
    p2 = _p(eng, "p2")
    attack(eng, [brain])
    answer(eng)
    assert bolt.zone == Zone.EXILE and forest.zone == Zone.EXILE
    assert len(p2.hand) == 2  # "then they draw that many cards" (the defender draws, not the Brain's controller)
    assert len(_p(eng).hand) == 0
    # for as long as they remain exiled: Elder Brain's controller may CAST the spell with mana of any colour...
    p1 = _p(eng)
    main_phase(eng)
    p1.mana_pool.add_many({"G": 1})
    eng.cast_spell(p1, bolt, targets=[p2])
    eng.resolve_until_stable()
    assert bolt.zone == Zone.GRAVEYARD and p2.life == 17
    # ...and PLAY the exiled land (it is the Brain's controller's land drop)
    eng.play_land(p1, forest)
    assert forest.zone == Zone.BATTLEFIELD and forest.controller_id == "p1"


def test_elder_brain_does_not_trigger_when_it_attacks_a_planeswalker():
    eng = game()
    brain = card(eng, "Elder Brain", without=True)
    walker = card(eng, "Jace, the Mind Sculptor", player="p2")
    hand = filler(eng, "InHand", "Sorcery", player="p2", zone=Zone.HAND)
    attack(eng, [brain], defender={"kind": "planeswalker", "instance_id": walker.instance_id})
    answer(eng)
    assert hand.zone == Zone.HAND


# -- Ultron, Artificial Malevolence -------------------------------------------------------------------------------------

def _ultron_board():
    eng = game()
    ultron = card(eng, "Ultron, Artificial Malevolence", without=True)
    return eng, ultron


def _tokens_named(eng, name):
    return [o for o in eng.state.battlefield if o.name == name and o.is_token]


def test_ultron_copies_a_noncreature_artifact_as_a_2_2_robot_villain_creature():
    eng, ultron = _ultron_board()
    _p(eng).mana_pool.add_many({"C": 2})
    rock = put_on_battlefield(eng, "Sol Ring")
    answer(eng)
    copies = _tokens_named(eng, "Sol Ring")
    assert len(copies) == 1
    eng.recompute_continuous_effects()
    token = copies[0]
    assert token.is_creature and (token.power, token.toughness) == (2, 2)
    assert {"robot", "villain"} <= continuous.derived_subtype_words(token) and "artifact" in token.type_words
    assert _p(eng).mana_pool.total() == 0  # {2} paid
    assert not rock.is_creature  # the original is untouched


def test_ultron_copy_of_a_creature_artifact_keeps_its_own_size_and_types():
    eng, ultron = _ultron_board()
    _p(eng).mana_pool.add_many({"C": 2})
    put_on_battlefield(eng, "Myr Retriever")
    answer(eng)
    copies = _tokens_named(eng, "Myr Retriever")
    assert len(copies) == 1
    eng.recompute_continuous_effects()
    assert (copies[0].power, copies[0].toughness) == (1, 1) and "robot" not in continuous.derived_subtype_words(copies[0])


def test_ultron_declined_payment_makes_no_token():
    eng, ultron = _ultron_board()
    put_on_battlefield(eng, "Sol Ring")
    answer(eng, pick=lambda c: "decline")
    assert not _tokens_named(eng, "Sol Ring")


# -- Invoke Calamity ----------------------------------------------------------------------------------------------------

def _calamity_board():
    eng = game()
    calamity = card(eng, "Invoke Calamity", zone=Zone.HAND)
    return eng, calamity


def _offered_names(eng):
    choice = eng.state.pending_choice
    assert choice and choice["kind"] == "play_during_resolution"
    return {eng.state.find_object(i).name for i in choice["instance_ids"]}


def test_invoke_calamity_casts_two_spells_from_hand_and_graveyard_free_and_exiles_them_and_itself():
    eng, calamity = _calamity_board()
    bolt = card(eng, "Lightning Bolt", zone=Zone.HAND)
    gy_bolt = card(eng, "Shock", zone=Zone.GRAVEYARD)
    creature = card(eng, "Grizzly Bears", zone=Zone.HAND)  # a creature spell is never offered
    p2 = _p(eng, "p2")
    cast(eng, calamity)
    assert _offered_names(eng) == {"Lightning Bolt", "Shock"}
    p1 = _p(eng)
    eng.play_resolution_card(p1, bolt, targets=[p2])
    eng.play_resolution_card(p1, gy_bolt, targets=[p2])
    eng.resolve_until_stable()
    assert p2.life == 20 - 3 - 2
    assert bolt.zone == Zone.EXILE and gy_bolt.zone == Zone.EXILE  # exiled instead of the graveyard
    assert calamity.zone == Zone.EXILE and creature.zone == Zone.HAND
    assert p1.mana_pool.total() == sum(RICH.values()) - 5  # only Invoke Calamity's own {1}{R}{R}{R}{R}


def test_invoke_calamity_total_mana_value_cap_leaves_only_what_still_fits():
    eng, calamity = _calamity_board()
    big = filler(eng, "Big Sorcery", "Sorcery", mv=4, zone=Zone.HAND)
    medium = filler(eng, "Medium Sorcery", "Sorcery", mv=3, zone=Zone.GRAVEYARD)
    small = filler(eng, "Small Instant", "Instant", mv=2, zone=Zone.GRAVEYARD)
    cast(eng, calamity)
    p1 = _p(eng)
    eng.play_resolution_card(p1, big)  # 4 of the 6 spent
    # only the 2-mana-value spell still fits; the 3-mana-value one would make 7
    offered = {eng.state.find_object(a["instance_id"]).name for a in eng.resolution_play_actions(p1)
               if a["type"] == "cast_spell"}
    assert offered == {"Small Instant"}
    try:
        eng.play_resolution_card(p1, medium)
        raise AssertionError("a spell over the remaining total mana value must be refused")
    except ValueError:
        pass
    eng.play_resolution_card(p1, small)
    eng.resolve_until_stable()
    assert medium.zone == Zone.GRAVEYARD
    assert big.zone == Zone.EXILE and small.zone == Zone.EXILE


# -- Tasha, the Witch Queen ---------------------------------------------------------------------------------------------

def _tasha_board():
    eng = game()
    tasha = card(eng, "Tasha, the Witch Queen")
    tasha.counters["loyalty"] = 3
    return eng, tasha


def test_tasha_plus_one_draws_one_card_and_exiles_an_opponents_instant_with_a_page_counter():
    eng, tasha = _tasha_board()
    spell = card(eng, "Lightning Bolt", player="p2", zone=Zone.GRAVEYARD)
    creature = card(eng, "Grizzly Bears", player="p2", zone=Zone.GRAVEYARD)
    hand = len(_p(eng).hand)
    activate(eng, tasha, 0, targets=[spell])
    answer(eng)
    assert len(_p(eng).hand) == hand + 1 and len(_p(eng, "p2").hand) == 0  # only Tasha's controller draws
    assert spell.zone == Zone.EXILE and spell.counters.get("page") == 1
    assert creature.zone == Zone.GRAVEYARD  # only an instant or sorcery card can be exiled
    assert tasha.counters["loyalty"] == 4


def test_tasha_minus_three_casts_a_page_counter_card_free_once_during_resolution_only():
    eng, tasha = _tasha_board()
    bolt = card(eng, "Lightning Bolt", player="p2", zone=Zone.GRAVEYARD)
    plain = card(eng, "Shock", player="p2", zone=Zone.GRAVEYARD)
    for obj in (bolt, plain):  # exiled by an earlier +1 (bolt) / by something else (plain)
        eng.rules.exile(obj)
    bolt.add_counters("page", 1)
    life = _p(eng, "p2").life
    activate(eng, tasha, 1)
    choice = eng.state.pending_choice
    assert choice["kind"] == "play_during_resolution" and choice["instance_ids"] == [bolt.instance_id]
    eng.play_resolution_card(_p(eng), bolt, targets=[_p(eng, "p2")])
    eng.resolve_until_stable()
    assert _p(eng, "p2").life == life - 3 and bolt.zone == Zone.GRAVEYARD
    assert _p(eng).mana_pool.total() == 0  # cast without paying its mana cost
    assert plain.zone == Zone.EXILE


# -- Fireball -----------------------------------------------------------------------------------------------------------

def _bears(eng, n, player="p2"):
    return [filler(eng, f"Bear{i}", "Creature — Bear", player=player, power=2, toughness=9) for i in range(n)]


def test_fireball_divides_x_evenly_rounded_down_and_charges_one_more_per_extra_target():
    eng = game()
    bears = _bears(eng, 3)
    fireball = card(eng, "Fireball", zone=Zone.HAND)
    p1 = _p(eng)
    cast(eng, fireball, pool={"R": 11}, targets=bears, x=7)
    # X=7 over three legal targets: 2 each (the remainder is lost); total cost {7}{R} + {2} for the extra targets
    assert [b.damage_marked for b in bears] == [2, 2, 2]
    assert p1.mana_pool.total() == 11 - (7 + 1 + 2)  # {7}{R} plus {1} for each target beyond the first


def test_fireball_more_legal_targets_than_x_deals_no_damage():
    eng = game()
    bears = _bears(eng, 3)
    cast(eng, card(eng, "Fireball", zone=Zone.HAND), targets=bears, x=2)
    assert [b.damage_marked for b in bears] == [0, 0, 0]


def test_fireball_hits_players_too_and_may_have_no_target():
    eng = game()
    p2 = _p(eng, "p2")
    bear = _bears(eng, 1)[0]
    cast(eng, card(eng, "Fireball", zone=Zone.HAND), targets=[p2, bear], x=5)
    assert p2.life == 18 and bear.damage_marked == 2
    eng2 = game()
    cast(eng2, card(eng2, "Fireball", zone=Zone.HAND), targets=[], x=4)
    assert _p(eng2, "p2").life == 20


# -- Purphoros, Bronze-Blooded --------------------------------------------------------------------------------------------

def test_purphoros_puts_a_red_or_artifact_creature_from_hand_and_sacrifices_it_at_the_next_end_step():
    eng = game()
    purph = card(eng, "Purphoros, Bronze-Blooded")
    red = card(eng, "Goblin Guide", zone=Zone.HAND)
    green = card(eng, "Grizzly Bears", zone=Zone.HAND)
    golem = card(eng, "Myr Retriever", zone=Zone.HAND)
    spell = card(eng, "Lightning Bolt", zone=Zone.HAND)
    _p(eng).mana_pool.add_many({"R": 1, "C": 2})
    activate(eng, purph, 0)
    choice = eng.state.pending_choice
    offered = {eng.state.find_object(i).name for i in choice.get("instance_ids", [])} if choice.get("instance_ids") else \
        {str(o.get("label")) for o in choice.get("options", [])}
    assert any("Goblin Guide" in n for n in offered) and any("Myr Retriever" in n for n in offered)
    assert not any("Grizzly Bears" in n or "Lightning Bolt" in n for n in offered)
    answer(eng, pick=pick_label("Myr Retriever"))
    assert golem.zone == Zone.BATTLEFIELD and red.zone == Zone.HAND
    step(eng, "end")
    assert golem.zone == Zone.GRAVEYARD  # sacrificed at the beginning of the next end step


# -- Brightglass Gearhulk -----------------------------------------------------------------------------------------------

def test_brightglass_gearhulk_finds_up_to_two_cheap_artifact_creature_or_enchantment_cards_into_hand():
    eng = game()
    gear = card(eng, "Brightglass Gearhulk", zone=Zone.HAND, without=True)
    p1 = _p(eng)
    wanted = [card(eng, n, zone=Zone.LIBRARY) for n in ("Sol Ring", "Elvish Mystic", "Mother of Runes")]
    # Sol Ring is mana value 1 (artifact); Elvish Mystic mv 1 (creature); Mother of Runes mv 1 (creature)
    too_big = card(eng, "Grizzly Bears", zone=Zone.LIBRARY)  # mana value 2
    land = card(eng, "Forest", zone=Zone.LIBRARY)  # not an artifact/creature/enchantment card
    spell = card(eng, "Lightning Bolt", zone=Zone.LIBRARY)  # an instant
    cast(eng, gear)
    choice = eng.state.pending_choice
    offered = {str(o.get("label")) for o in (choice.get("options") or [])}
    assert not any("Grizzly Bears" in n or "Lightning Bolt" in n or "Forest" in n for n in offered)
    answer(eng, pick=pick_label("Sol Ring"))
    answer(eng, pick=pick_label("Elvish Mystic"))
    answer(eng)
    in_hand = {o.name for o in p1.hand}
    assert {"Sol Ring", "Elvish Mystic"} <= in_hand and "Mother of Runes" not in in_hand  # "up to two"
    assert too_big.zone == Zone.LIBRARY and spell.zone == Zone.LIBRARY


# -- You Find Some Prisoners --------------------------------------------------------------------------------------------

def test_you_find_some_prisoners_destroys_target_artifact():
    eng = game()
    rock = card(eng, "Sol Ring", player="p2")
    cast(eng, card(eng, "You Find Some Prisoners", zone=Zone.HAND), targets=[rock], mode=0)
    assert rock.zone == Zone.GRAVEYARD


def test_you_find_some_prisoners_interrogate_exiles_three_and_lets_you_play_one_of_them_with_any_colour():
    eng = game()
    p2 = _p(eng, "p2")
    bolt = card(eng, "Lightning Bolt", player="p2", zone=Zone.LIBRARY)
    mid = filler(eng, "Mid", "Sorcery", player="p2", mv=2, zone=Zone.LIBRARY)
    low = filler(eng, "Low", "Sorcery", player="p2", mv=2, zone=Zone.LIBRARY)
    deeper = filler(eng, "Deeper", "Sorcery", player="p2", mv=1, zone=Zone.LIBRARY)
    stack_library(eng, "p2", deeper, low, mid, bolt)  # Lightning Bolt is on top
    cast(eng, card(eng, "You Find Some Prisoners", zone=Zone.HAND), targets=[p2], mode=1)
    answer(eng, pick=pick_label("Lightning Bolt"))
    assert {bolt.zone, mid.zone, low.zone} == {Zone.EXILE} and deeper.zone == Zone.LIBRARY  # exactly the top three
    p1 = _p(eng)
    main_phase(eng)
    p1.mana_pool.clear() if hasattr(p1.mana_pool, "clear") else None
    p1.mana_pool.add_many({"G": 1})  # {R} paid with green: mana of any colour
    eng.cast_spell(p1, bolt, targets=[p2])
    eng.resolve_until_stable()
    assert p2.life == 17
    # the two cards that were not chosen stay exiled and cannot be cast
    p1.mana_pool.add_many({"C": 5})
    try:
        eng.cast_spell(p1, mid)
        raise AssertionError("an unchosen card must not be playable")
    except ValueError:
        pass


# -- The Deck of Many Things --------------------------------------------------------------------------------------------

def _deck_roll(eng, natural):
    """Fix the d20 to ``natural`` (random_int is 0-based)."""
    real = eng.rules.random_int
    eng.rules.random_int = lambda n, _v=natural: _v - 1 if n == 20 else real(n)
    deck = [o for o in eng.state.battlefield if o.name == "The Deck of Many Things"][0]
    _p(eng).mana_pool.add_many({"C": 2})
    activate(eng, deck, 0)


def test_deck_of_many_things_result_after_subtracting_hand_size_zero_or_less_discards_the_hand():
    eng = game()
    card(eng, "The Deck of Many Things")
    hand = [filler(eng, f"H{i}", "Sorcery", zone=Zone.HAND) for i in range(4)]
    _deck_roll(eng, 4)  # 4 - 4 cards in hand = 0
    assert all(h.zone == Zone.GRAVEYARD for h in hand) and not _p(eng).hand


def test_deck_of_many_things_low_row_returns_a_random_graveyard_card_to_hand():
    eng = game()
    card(eng, "The Deck of Many Things")
    gy = filler(eng, "Dead", "Sorcery", zone=Zone.GRAVEYARD)
    _deck_roll(eng, 5)  # empty hand: result 5 -> row 1-9
    assert gy.zone == Zone.HAND


def test_deck_of_many_things_middle_row_draws_two_and_hand_size_shifts_the_row():
    eng = game()
    card(eng, "The Deck of Many Things")
    _deck_roll(eng, 12)  # empty hand: 12 -> draw two
    assert len(_p(eng).hand) == 2
    eng2 = game()
    card(eng2, "The Deck of Many Things")
    for i in range(3):
        filler(eng2, f"H{i}", "Sorcery", zone=Zone.HAND)
    _deck_roll(eng2, 12)  # 12 - 3 = 9: the graveyard row instead (graveyard empty: nothing), no draw
    assert len(_p(eng2).hand) == 3


def test_deck_of_many_things_twenty_steals_a_creature_whose_death_makes_its_owner_lose():
    eng = game()
    card(eng, "The Deck of Many Things")
    corpse = card(eng, "Grizzly Bears", player="p2", zone=Zone.GRAVEYARD)
    _deck_roll(eng, 20)
    answer(eng)
    assert corpse.zone == Zone.BATTLEFIELD and corpse.controller_id == "p1" and corpse.owner_id == "p2"
    eng.rules.destroy(corpse)
    eng.resolve_until_stable()
    assert _p(eng, "p2").has_lost and not _p(eng).has_lost


# -- Archetype of Courage -----------------------------------------------------------------------------------------------

def test_archetype_of_courage_gives_you_first_strike_and_takes_it_from_opponents_even_when_granted_later():
    eng = game()
    mine = filler(eng, "Mine", "Creature — Bear", power=2, toughness=2)
    theirs = filler(eng, "Theirs", "Creature — Bear", player="p2", power=2, toughness=2, keywords=["First strike"])
    assert combat.has(theirs, "first strike") and not combat.has(mine, "first strike")  # it really has it to lose
    card(eng, "Archetype of Courage")
    eng.recompute_continuous_effects()
    assert combat.has(mine, "first strike") and not combat.has(theirs, "first strike")
    theirs.temp_keywords.add("first strike")  # "can't have or gain": a later gain is removed as well
    eng.recompute_continuous_effects()
    assert not combat.has(theirs, "first strike")


# -- Katilda, Dawnhart Prime --------------------------------------------------------------------------------------------

def test_katilda_humans_tap_for_one_mana_of_their_own_colours_and_nonhumans_cannot():
    from mtg_analyzer.game import mana_abilities
    eng = game()
    katilda = card(eng, "Katilda, Dawnhart Prime")
    human = card(eng, "Thalia, Guardian of Thraben")  # a white Human
    colourless_human = filler(eng, "Pale Human", "Creature — Human", power=1, toughness=1)
    bear = card(eng, "Grizzly Bears")
    eng.recompute_continuous_effects()
    opts = lambda o: [a.options for a in mana_abilities.mana_abilities_for(o, eng.state)]
    assert [{"W": 1}] in opts(human)  # a white Human: only white
    assert {"G", "W"} <= {c for options in opts(katilda) for opt in options for c in opt}  # Katilda is Human, too
    assert all(not options for options in opts(colourless_human))
    assert opts(bear) == []


# -- Kalain, Reclusive Painter ------------------------------------------------------------------------------------------

def test_kalain_other_creatures_enter_with_a_counter_per_treasure_mana_spent_and_none_otherwise():
    eng = game()
    kalain = card(eng, "Kalain, Reclusive Painter", zone=Zone.HAND)
    cast(eng, kalain)
    eng.state.player_by_id("p1").mana_pool.empty()  # the cast's RICH pool must not pay for the creatures below
    treasures = [o for o in eng.state.battlefield if o.name == "Treasure"]
    assert len(treasures) == 1  # Kalain's own ETB
    me = eng.state.player_by_id("p1")
    eng.tap_for_mana(me, treasures[0])
    cub = filler(eng, "Cub", power=1, toughness=1, mv=1, zone=Zone.HAND)
    cast(eng, cub, pool={})
    assert cub.counters.get("+1/+1") == 1 and cub.mana_spent_to_cast_treasure == 1
    plain = filler(eng, "Plain", power=1, toughness=1, mv=2, zone=Zone.HAND)
    cast(eng, plain, pool={"G": 2})
    assert not plain.counters.get("+1/+1")
    assert not kalain.counters.get("+1/+1")  # "other": Kalain itself gets no counter


# -- Freya Crescent -----------------------------------------------------------------------------------------------------

def test_freya_crescent_mana_carries_the_equipment_or_equip_restriction_and_only_equip_pays_an_activation():
    from mtg_analyzer.game import mana_abilities
    eng = game()
    freya = card(eng, "Freya Crescent")
    sword = card(eng, "Short Sword")
    [ability] = [a for a in mana_abilities.mana_abilities_for(freya, eng.state) if a.options == [{"R": 1}]]
    restriction = ability.restriction
    assert restriction["types"] == ["equipment"] and restriction["allow_ability"]
    cast_ok = mana_abilities.restriction_predicate_for_cast
    assert cast_ok(sword)(restriction)  # an Equipment spell
    assert not cast_ok(card(eng, "Lightning Bolt", zone=Zone.HAND))(restriction)
    assert not cast_ok(card(eng, "Grizzly Bears", zone=Zone.HAND))(restriction)
    activation_ok = mana_abilities.restriction_predicate_for_activation
    assert activation_ok(sword, attach_kind="equip")(restriction)  # RULE 702.6a: the equip ability itself
    assert not activation_ok(sword, attach_kind=None)(restriction)  # another ability of an Equipment
    assert not activation_ok(sword, attach_kind="reconfigure")(restriction)


def test_freya_crescent_restricted_mana_really_pays_for_equip_and_not_for_a_bolt():
    eng = game()
    freya = card(eng, "Freya Crescent")
    sword = card(eng, "Short Sword")
    bear = card(eng, "Grizzly Bears")
    bolt = card(eng, "Lightning Bolt", zone=Zone.HAND)
    me = _p(eng)
    main_phase(eng)
    me.mana_pool.empty()
    eng.tap_for_mana(me, freya)
    assert me.mana_pool.total() == 1
    try:
        eng.cast_spell(me, bolt, targets=[bear])
    except Exception:
        pass
    assert bolt.zone == Zone.HAND  # the restricted R cannot pay a Lightning Bolt
    index = next(i for i, a in enumerate(a for a in sword.activated_abilities) if a.attach_kind == "equip")
    eng.activate_ability(me, sword, index, targets=[bear])
    eng.resolve_until_stable()
    assert sword.attached_to in (bear, bear.instance_id) and me.mana_pool.total() == 0


# -- Labyrinth of Skophos -----------------------------------------------------------------------------------------------

def test_labyrinth_of_skophos_removes_an_attacker_from_combat_but_cannot_target_a_creature_outside_combat():
    eng = game()
    lab = card(eng, "Labyrinth of Skophos", player="p2")
    attacker = card(eng, "Grizzly Bears", without=True)
    idle = card(eng, "Runeclaw Bear")
    attack(eng, [attacker])
    assert attacker.attacking and not idle.attacking
    defender = _p(eng, "p2")
    defender.mana_pool.add_many({"C": 4})
    try:
        eng.activate_ability(defender, lab, 0, targets=[idle])  # not attacking or blocking: no legal target
    except Exception:
        pass
    eng.resolve_until_stable()
    assert not lab.tapped and attacker.attacking
    eng.activate_ability(defender, lab, 0, targets=[attacker])
    eng.resolve_until_stable()
    assert not attacker.attacking and lab.tapped  # RULE 506.4


# -- Sokrates, Athenian Teacher -----------------------------------------------------------------------------------------

def _sokrates_setup():
    eng = game()
    sokrates = card(eng, "Sokrates, Athenian Teacher", without=True)
    ogre = filler(eng, "Ogre", "Creature — Ogre", power=5, toughness=5)
    return eng, sokrates, ogre


def test_sokrates_dialogue_prevents_combat_damage_to_a_player_and_each_draws_half_rounded_down():
    eng, sokrates, ogre = _sokrates_setup()
    for pid in ("p1", "p2"):
        stack_library(eng, pid, *[filler(eng, f"Spare {pid} {n}", "Creature — Bear", player=pid, zone=Zone.LIBRARY) for n in range(6)])
    activate(eng, sokrates, 0, targets=[ogre])
    p1, p2 = _p(eng), _p(eng, "p2")
    life, hand1, hand2 = p2.life, len(p1.hand), len(p2.hand)
    attack(eng, [ogre])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    assert p2.life == life  # all 5 prevented
    assert len(p1.hand) - hand1 == 2 and len(p2.hand) - hand2 == 2  # floor(5 / 2) each


def test_sokrates_dialogue_does_not_stop_damage_to_creatures_or_unaffected_creatures():
    eng, sokrates, ogre = _sokrates_setup()
    other = filler(eng, "Other", "Creature — Ogre", power=3, toughness=3)
    activate(eng, sokrates, 0, targets=[ogre])
    p2 = _p(eng, "p2")
    life = p2.life
    attack(eng, [other])
    eng._deal_combat_damage_step(first_strike_step=False)
    eng.resolve_until_stable()
    assert p2.life == life - 3  # the shield belongs to the targeted Ogre only
    # a direct non-player hit by the shielded creature is not prevented
    blocker = filler(eng, "Wall", "Creature — Wall", power=0, toughness=9, player="p2")
    eng.rules.deal_damage(blocker, 4, source=ogre, combat=True)
    assert blocker.damage_marked == 4


def test_sokrates_has_hexproof_only_while_untapped():
    eng, sokrates, ogre = _sokrates_setup()
    eng.recompute_continuous_effects()
    assert combat.has(sokrates, "hexproof")
    sokrates.tapped = True
    eng.recompute_continuous_effects()
    assert not combat.has(sokrates, "hexproof")
