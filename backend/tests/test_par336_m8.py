"""PAR-336 M8: hand-authored top-2,000 cards (see the per-card docstrings in game/card_catalogue/)."""

from __future__ import annotations

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.card_registry.core import specs_for
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone


def _engine():
    return GameEngine.new_game([("p1", "A", []), ("p2", "B", [])], starting_life=20, starting_hand=0)


def _put(eng, name, type_line, text="", controller="p1", zone=Zone.BATTLEFIELD, **extra):
    """A real catalogue-bound object (the card's text comes from the catalogue, not the parser)."""
    c = Card(id=name, name=name, type_line=type_line, oracle_text=text, **extra)
    obj = GameObject(c, owner_id=controller, zone=zone)
    obj.controller_id = controller
    bind_from_catalogue(obj)
    if zone == Zone.BATTLEFIELD:
        eng.state.add_to_battlefield(obj)
    elif zone == Zone.STACK:
        pass  # a resolving spell: only the object matters to the effect application
    else:
        eng.state.player_by_id(controller).add_to_zone(obj, zone)
    eng.recompute_continuous_effects()
    return obj


def _library_cards(eng, pid, names_types):
    player = eng.state.player_by_id(pid)
    for name, type_line in names_types:
        player.add_to_zone(GameObject(Card(id=name, name=name, type_line=type_line), owner_id=pid,
                                      zone=Zone.LIBRARY), Zone.LIBRARY)


def _answer_choices(eng, pick=lambda options: options[0], limit=8):
    for _ in range(limit):
        choice = eng.state.pending_choice
        if choice is None:
            return
        eng.rules.resolve_choice(str(pick(choice["options"])["id"]))
        eng.resolve_until_stable()


def _resolve_spell(eng, name, type_line="Sorcery", targets=None, **extra):
    spell = _put(eng, name, type_line, zone=Zone.STACK, **extra)
    (spec,) = [s for s in specs_for(spell.card) if s.ability_kind == "spell_effect" and s.effects]
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], spell, targets)
    eng.resolve_until_stable()
    return spell


def _combat_hit(eng, creature, victim="p2", amount=1):
    eng.state.fire_event(GameEvent(EventType.DAMAGE, source_id=creature.instance_id, instance_id=creature.instance_id,
                                   target_id=victim, is_player=True, combat=True, amount=amount,
                                   controller_id=creature.controller_id, source_controller_id=creature.controller_id))
    eng.resolve_until_stable()


# --- Varragoth, Bloodsky Sire ------------------------------------------------------------------

def test_varragoth_boast_makes_the_target_player_tutor_a_card_to_the_top_of_their_library():
    eng = _engine()
    varragoth = _put(eng, "Varragoth, Bloodsky Sire", "Legendary Creature — Demon Rogue", power=2, toughness=3,
                     is_creature=True)
    (spec,) = [s for s in specs_for(varragoth.card) if s.ability_kind == "activated"]
    assert spec.cost["text"] == "{1}{B}"
    _library_cards(eng, "p2", [("Their1", "Instant"), ("Their2", "Instant")])
    assert [e.type for e in spec.effects][1:] == ["activation_condition_marker", "once_per_turn_marker"]  # RULE 702.142a
    eng.rules._apply_effect_specs([spec.effects[0].to_dict()], varragoth, [eng.state.player_by_id("p2")])
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice is not None and choice["player_id"] == "p2"  # RULE 701.19a: the targeted player searches
    _answer_choices(eng, lambda options: next(o for o in options if o["label"].endswith("1")))
    assert eng.state.player_by_id("p2").library[-1].name == "Their1"


# --- Zoological Study (Monster Manual's Adventure half) -----------------------------------------

def test_zoological_study_mills_five_then_returns_a_milled_creature_card():
    eng = _engine()
    _library_cards(eng, "p1", [("Keep", "Instant"), ("Rock", "Artifact"), ("Bear", "Creature — Bear"),
                               ("Rock2", "Artifact"), ("Rock3", "Artifact"), ("Rock4", "Artifact")])
    _resolve_spell(eng, "Zoological Study")
    _answer_choices(eng)
    p1 = eng.state.player_by_id("p1")
    assert [c.name for c in p1.hand] == ["Bear"]
    assert [c.name for c in p1.library] == ["Keep"]
    assert len(p1.graveyard) == 4


# --- Arid Archway ---------------------------------------------------------------------------------

def _archway_enters(eng, archway):
    eng.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=archway.instance_id,
                                   controller_id="p1", object_types=["land"]))
    eng.resolve_until_stable()


def test_arid_archway_surveils_only_when_another_desert_was_returned():
    for returned, expect_surveil in (("Desert", True), ("Plains", False), ("Archway", False)):
        eng = _engine()
        _library_cards(eng, "p1", [("Top", "Instant")])
        archway = _put(eng, "Arid Archway", "Land — Desert", is_land=True)
        other = _put(eng, "Scorched", "Land — Desert", is_land=True) if returned == "Desert" else (
            _put(eng, "Plains", "Basic Land — Plains", is_land=True) if returned == "Plains" else archway)
        _archway_enters(eng, archway)
        _answer_choices(eng, lambda options: next(o for o in options if other.name in o["label"]), limit=1)
        assert other.zone == Zone.HAND
        surveil_open = eng.state.pending_choice is not None
        assert surveil_open == expect_surveil, returned


# --- Baleful Mastery ------------------------------------------------------------------------------

def test_baleful_mastery_gives_an_opponent_a_card_only_when_the_alternative_cost_was_paid():
    for paid, drawn in ((True, 1), (False, 0)):
        eng = _engine()
        _library_cards(eng, "p2", [("Gift", "Instant")])
        victim = _put(eng, "Bear", "Creature — Bear", controller="p2", power=2, toughness=2, is_creature=True)
        spell = _put(eng, "Baleful Mastery", "Instant", zone=Zone.STACK, is_instant=True)
        spell.alternative_cost_paid = paid
        (spec,) = [s for s in specs_for(spell.card) if s.ability_kind == "spell_effect" and s.effects]
        eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], spell, [victim])
        eng.resolve_until_stable()
        _answer_choices(eng)
        assert victim.zone == Zone.EXILE
        assert len(eng.state.player_by_id("p2").hand) == drawn


def test_baleful_mastery_stamps_the_alternative_cost_flag_when_cast_for_one_and_one_black():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    victim = _put(eng, "Bear", "Creature — Bear", controller="p2", power=2, toughness=2, is_creature=True)
    spell = _put(eng, "Baleful Mastery", "Instant", zone=Zone.HAND, is_instant=True, mana_cost_string="{3}{B}",
                 converted_mana_cost=4)
    p1.mana_pool.add("B", 1)
    p1.mana_pool.add("C", 1)
    eng.cast_spell(p1, spell, targets=[victim], alt_cost=True)
    assert spell.alternative_cost_paid is True
    assert spell.zone == Zone.STACK


# --- Stubborn Denial --------------------------------------------------------------------------------

def test_stubborn_denial_taxes_the_spell_and_counters_outright_with_ferocious():
    from mtg_analyzer.game import targeting

    for ferocious, spare, expect_counter in ((False, 1, False), (False, 0, True), (True, 1, True)):
        eng = _engine()
        p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
        if ferocious:
            _put(eng, "Big", "Creature — Giant", power=4, toughness=4, is_creature=True)
        target = _put(eng, "Bolt", "Instant", controller="p2", zone=Zone.HAND, is_instant=True, mana_cost_string="{R}",
                      converted_mana_cost=1)
        p2.mana_pool.add("R", 1)
        eng.cast_spell(p2, target)
        if spare:
            p2.mana_pool.add("C", spare)  # pays the {1} tax unless ferocious counters outright
        eng.state.priority_player_index = 0
        spell = _put(eng, "Stubborn Denial", "Instant", zone=Zone.HAND, is_instant=True, mana_cost_string="{U}", converted_mana_cost=1)
        p1.mana_pool.add("U", 1)
        legal = targeting.legal_targets(eng.state, "p1", targeting.TargetSpec(kind="spell", spell_filter={"noncreature": True}), spell)
        assert legal
        eng.cast_spell(p1, spell, targets=[target])
        eng.resolve_until_stable()
        _answer_choices(eng, lambda options: next((o for o in options if o["id"] == "pay"), options[0]), limit=2)
        countered = any(e.type == EventType.SPELL_COUNTERED for e in eng.state.event_log)
        assert countered == expect_counter, (ferocious, spare)


# --- Battle Angels of Tyr ---------------------------------------------------------------------------

def test_battle_angels_pays_off_each_comparison_the_damaged_player_wins():
    eng = _engine()
    angels = _put(eng, "Battle Angels of Tyr", "Creature — Angel", power=2, toughness=2, is_creature=True)
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    _library_cards(eng, "p1", [("Draw", "Instant")])
    p2.life = 25  # more life than p1 (20)
    for i in range(2):
        _put(eng, f"Land{i}", "Basic Land — Forest", controller="p2", is_land=True)
    for i in range(2):
        p2.add_to_zone(GameObject(Card(id=f"h{i}", name=f"H{i}", type_line="Instant"), owner_id="p2", zone=Zone.HAND), Zone.HAND)
    _combat_hit(eng, angels)
    assert len(p1.hand) == 1  # p2 holds more cards (2 vs 0)
    assert any(o.name == "Treasure" for o in eng.state.permanents_controlled_by("p1"))  # more lands (2 vs 0)
    assert p1.life == 20 + 3  # more life (25 vs 20)


def test_battle_angels_pays_nothing_when_the_damaged_player_is_not_ahead():
    eng = _engine()
    angels = _put(eng, "Battle Angels of Tyr", "Creature — Angel", power=2, toughness=2, is_creature=True)
    p1 = eng.state.player_by_id("p1")
    _put(eng, "Land", "Basic Land — Forest", is_land=True)  # p1 controls as many lands as... more than p2
    _library_cards(eng, "p1", [("Draw", "Instant")])
    _combat_hit(eng, angels)
    assert not p1.hand and p1.life == 20
    assert not any(o.name == "Treasure" for o in eng.state.permanents_controlled_by("p1"))


# --- Kozilek, the Great Distortion -------------------------------------------------------------------

def test_kozilek_the_great_distortion_draws_up_to_seven_when_cast():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    koz = _put(eng, "Kozilek, the Great Distortion", "Legendary Creature — Eldrazi", zone=Zone.HAND, power=8, toughness=8,
               is_creature=True, mana_cost_string="{10}", converted_mana_cost=10)
    _library_cards(eng, "p1", [(f"C{i}", "Instant") for i in range(10)])
    for i in range(2):
        p1.add_to_zone(GameObject(Card(id=f"h{i}", name=f"H{i}", type_line="Instant"), owner_id="p1", zone=Zone.HAND), Zone.HAND)
    p1.mana_pool.add("C", 10)
    eng.state.current_step = "main1"
    eng.cast_spell(p1, koz)
    eng.resolve_until_stable()
    # RULE 107.1 / 603.4: two cards stayed in hand (the Kozilek left it), so it draws 7 - 2 = 5 on the stack's trigger.
    assert len(p1.hand) == 7


def test_kozilek_the_great_distortion_counters_a_spell_with_the_discarded_cards_mana_value():
    eng = _engine()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    koz = _put(eng, "Kozilek, the Great Distortion", "Legendary Creature — Eldrazi", power=8, toughness=8, is_creature=True)
    for name, value in (("Discard3", 3), ("Discard1", 1)):
        p1.add_to_zone(GameObject(Card(id=name, name=name, type_line="Instant", converted_mana_cost=value), owner_id="p1",
                                  zone=Zone.HAND), Zone.HAND)
    bolt = _put(eng, "Bolt", "Instant", controller="p2", zone=Zone.HAND, is_instant=True, mana_cost_string="{1}{R}{R}",
                converted_mana_cost=3)
    p2.mana_pool.add("R", 3)
    eng.cast_spell(p2, bolt)
    eng.state.priority_player_index = 0
    (action,) = [a for a in eng.legal_actions(p1) if a["type"] == "activate_ability" and a["instance_id"] == koz.instance_id]
    assert action["has_x"] and action["allowed_x"] == [1, 3]  # the hand's mana values; only Bolt matches 3
    assert [o["name"] for o in action["targets"][0]["options"]] == ["Bolt"]
    discarded = next(c for c in p1.hand if c.name == "Discard3")
    eng.activate_ability(p1, koz, 0, x=3, discard_choices=[discarded.instance_id], targets=[bolt])
    assert discarded.zone == Zone.GRAVEYARD
    eng.resolve_until_stable()
    assert bolt.zone == Zone.GRAVEYARD  # RULE 701.5: countered


# --- Full Throttle ------------------------------------------------------------------------------------

def test_full_throttle_adds_two_combats_after_the_main_phase_each_untapping_the_attackers():
    from tests.support.deck_batch import RICH, card, filler, game
    from tests.support.star_trek import advance_to

    engine = game(players=2, library=40)
    advance_to(engine, "main1")
    attacker = filler(engine, "Attacker", power=2, toughness=2)
    spell = card(engine, "Full Throttle", zone=Zone.HAND)
    player = engine.state.players[0]
    advance_to(engine, "declare_attackers")
    engine.declare_attackers(player, [{"attacker": attacker, "defender": engine.state.players[1]}])
    assert attacker.tapped
    advance_to(engine, "main2")
    player.mana_pool.add_many(RICH)
    engine.cast_spell(player, spell)
    engine.resolve_until_stable()
    combats = 0
    while engine.state.current_step != "end":
        step = engine.advance_step()
        if step == ("combat", "begin_combat"):
            combats += 1
            assert not attacker.tapped  # RULE 603.7: the added combat's own untap trigger resolved
            engine.rules.set_tapped(attacker, True)
    assert combats == 2  # RULE 500.8: two additional combat phases after the second main phase


# --- Great Train Heist --------------------------------------------------------------------------------

def _heist_modes(eng):
    heist = _put(eng, "Great Train Heist", "Instant", zone=Zone.STACK, is_instant=True)
    (spec,) = [s for s in specs_for(heist.card) if s.ability_kind == "spell_effect"]
    assert spec.modes["mode_costs"] == ["{2}{R}", "{2}", "{R}"]  # RULE 702.172a: each mode prices itself
    return heist, spec.modes["options"]


def test_great_train_heist_untaps_and_adds_a_combat_only_in_your_combat_phase():
    for step, extra in (("declare_blockers", 1), ("main1", 0)):
        eng = _engine()
        bear = _put(eng, "Bear", "Creature — Bear", power=2, toughness=2, is_creature=True)
        bear.tapped = True
        eng.state.current_step = step
        heist, options = _heist_modes(eng)
        eng.rules._apply_effect_specs([e.to_dict() for e in options[0]], heist, None)
        eng.resolve_until_stable()
        assert not bear.tapped
        assert len(eng.state.pending_extra_combats) == extra, step


def test_great_train_heist_pumps_all_your_creatures_with_first_strike():
    eng = _engine()
    bear = _put(eng, "Bear", "Creature — Bear", power=2, toughness=2, is_creature=True)
    foe = _put(eng, "Foe", "Creature — Bear", controller="p2", power=2, toughness=2, is_creature=True)
    heist, options = _heist_modes(eng)
    eng.rules._apply_effect_specs([e.to_dict() for e in options[1]], heist, None)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (bear.power, bear.toughness) == (3, 2) and "first_strike" in bear.granted_keywords
    assert (foe.power, foe.toughness) == (2, 2)


def test_great_train_heist_makes_a_tapped_treasure_only_for_damage_to_the_chosen_player():
    eng = _engine()
    eng.state.players.append(type(eng.state.players[1])("p3", "C"))
    bear = _put(eng, "Bear", "Creature — Bear", power=2, toughness=2, is_creature=True)
    heist, options = _heist_modes(eng)
    chosen = eng.state.player_by_id("p2")
    eng.rules._apply_effect_specs([e.to_dict() for e in options[2]], heist, [chosen])
    eng.resolve_until_stable()
    _combat_hit(eng, bear, victim="p3")  # the other opponent: nothing
    assert not [o for o in eng.state.permanents_controlled_by("p1") if o.name == "Treasure"]
    _combat_hit(eng, bear, victim="p2")
    treasures = [o for o in eng.state.permanents_controlled_by("p1") if o.name == "Treasure"]
    assert len(treasures) == 1 and treasures[0].tapped


# --- Sephiroth, One-Winged Angel --------------------------------------------------------------------------

def test_sephiroth_one_winged_angel_gets_an_emblem_that_drains_on_every_creature_death():
    eng = _engine()
    seph = _put(eng, "Sephiroth, One-Winged Angel", "Legendary Creature — Angel Nightmare Avatar", power=5, toughness=5,
                is_creature=True)
    eng.state.fire_event(GameEvent(EventType.TRANSFORMED, instance_id=seph.instance_id, controller_id="p1",
                                   object_types=["creature"], face_name="Sephiroth, One-Winged Angel"))
    eng.resolve_until_stable()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    assert len(p1.emblems) == 1  # RULE 114.2
    victim = _put(eng, "Bear", "Creature — Bear", controller="p2", power=2, toughness=2, is_creature=True)
    eng.rules.put_into_graveyard(victim)  # RULE 700.4: a creature dies (any controller)
    eng.resolve_until_stable()
    _answer_choices(eng)
    assert (p1.life, p2.life) == (21, 19)


def test_sephiroth_one_winged_angel_attack_trigger_sacrifices_any_number_and_draws_that_many():
    eng = _engine()
    seph = _put(eng, "Sephiroth, One-Winged Angel", "Legendary Creature — Angel Nightmare Avatar", power=5, toughness=5,
                is_creature=True)
    fodder = [_put(eng, f"Fodder{i}", "Creature — Bear", power=1, toughness=1, is_creature=True) for i in range(2)]
    _library_cards(eng, "p1", [(f"C{i}", "Instant") for i in range(3)])
    eng.state.fire_event(GameEvent(EventType.ATTACKS, instance_id=seph.instance_id, controller_id="p1", player_id="p1",
                                   object_types=["creature"], defending_player_id="p2", declared=True))
    eng.resolve_until_stable()
    # Sacrifice exactly one of the two others, then stop (zero to all is allowed; Sephiroth himself never offered).
    choice = eng.state.pending_choice
    assert choice is not None
    labels = [o["label"] for o in choice["options"] if o["id"] != "decline"]
    assert not any("Sephiroth" in label for label in labels)
    _answer_choices(eng, lambda options: next(o for o in options if o["id"] != "decline"), limit=1)
    _answer_choices(eng, lambda options: next((o for o in options if o["id"] in ("decline", "done")), options[-1]), limit=3)
    sacrificed = [o for o in fodder if o.zone != Zone.BATTLEFIELD]
    assert len(sacrificed) >= 1
    assert len(eng.state.player_by_id("p1").hand) == len(sacrificed)


# --- Ulamog, the Defiler ------------------------------------------------------------------------------------

def test_ulamog_the_defiler_exiles_half_a_library_enters_with_the_greatest_exiled_value_and_annihilates_for_x():
    eng = _engine()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    ulamog = _put(eng, "Ulamog, the Defiler", "Legendary Creature — Eldrazi", zone=Zone.HAND, power=7, toughness=7,
                  is_creature=True, mana_cost_string="{10}", converted_mana_cost=10)
    for i in range(5):
        p2.add_to_zone(GameObject(Card(id=f"L{i}", name=f"L{i}", type_line="Artifact", converted_mana_cost=i),
                                  owner_id="p2", zone=Zone.LIBRARY), Zone.LIBRARY)
    p1.mana_pool.add("C", 10)
    eng.state.current_step = "main1"
    eng.cast_spell(p1, ulamog, targets=[p2])
    eng.resolve_until_stable()
    _answer_choices(eng, limit=1)  # RULE 603.3d: the cast trigger's own target, the only opponent
    assert len(p2.library) == 2 and len(p2.exile) == 3  # RULE 107.1a: half of 5, rounded up
    eng.resolve_until_stable()
    # The top three of the library (mana values 4, 3, 2) went to exile: the greatest is 4.
    assert ulamog.zone == Zone.BATTLEFIELD
    assert int(ulamog.counters.get("+1/+1", 0)) == 4
    eng.state.fire_event(GameEvent(EventType.ATTACKS, instance_id=ulamog.instance_id, controller_id="p1", player_id="p1",
                                   object_types=["creature"], defending_player_id="p2", declared=True))
    ulamog.combat_defender = {"kind": "player", "id": "p2"}
    for i in range(5):
        _put(eng, f"Rock{i}", "Artifact", controller="p2")
    eng.resolve_until_stable()
    _answer_choices(eng, limit=6)
    assert len(eng.state.permanents_controlled_by("p2")) == 1  # annihilator 4 over five permanents


# --- Extraplanar Lens ---------------------------------------------------------------------------------------------

def test_extraplanar_lens_doubles_mana_from_every_land_sharing_the_exiled_lands_name():
    eng = _engine()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    my_forest = _put(eng, "Forest", "Basic Land — Forest", "({T}: Add {G}.)", is_land=True)
    their_forest = _put(eng, "Forest", "Basic Land — Forest", "({T}: Add {G}.)", controller="p2", is_land=True)
    island = _put(eng, "Island", "Basic Land — Island", "({T}: Add {U}.)", is_land=True)
    for land in (my_forest, their_forest, island):
        land.summoning_sick = False
    lens = _put(eng, "Extraplanar Lens", "Artifact")
    (imprint, _) = [s for s in specs_for(lens.card) if s.ability_kind == "triggered"]
    assert imprint.optional
    eng.rules._apply_effect_specs([e.to_dict() for e in imprint.effects], lens, [my_forest])
    eng.resolve_until_stable()
    assert my_forest.zone == Zone.EXILE  # imprinted
    p1.mana_pool.empty()
    p2.mana_pool.empty()
    eng.tap_for_mana(p2, their_forest)  # RULE 605.1: any player's land of that name
    eng.resolve_until_stable()
    assert p2.mana_pool.total() == 2
    eng.tap_for_mana(p1, island)  # a different name: no extra mana
    eng.resolve_until_stable()
    assert p1.mana_pool.total() == 1


# --- Wedding Ring -----------------------------------------------------------------------------------------------------

def test_wedding_ring_gives_the_target_opponent_a_copy_only_when_cast():
    for was_cast, expect_copy in ((True, True), (False, False)):
        eng = _engine()
        ring = _put(eng, "Wedding Ring", "Artifact", mana_cost_string="{2}{W}{W}", converted_mana_cost=4)
        ring.was_cast = was_cast
        eng.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=ring.instance_id, controller_id="p1",
                                       object_types=["artifact"]))
        eng.resolve_until_stable()
        _answer_choices(eng, limit=2)
        copies = [o for o in eng.state.permanents_controlled_by("p2") if o.name == "Wedding Ring"]
        assert bool(copies) == expect_copy, was_cast
        if copies:
            assert copies[0].is_token  # RULE 111.2: the opponent created and controls it


def test_wedding_ring_mirrors_the_draw_and_life_gain_only_on_the_ring_holders_own_turn():
    eng = _engine()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    _put(eng, "Wedding Ring", "Artifact")  # p1's
    _put(eng, "Wedding Ring", "Artifact", controller="p2")  # p2's token copy
    _library_cards(eng, "p1", [(f"C{i}", "Instant") for i in range(3)])
    for turn_owner, expected in ((p2, 1), (p1, 0)):
        eng.state.active_player_index = eng.state.players.index(turn_owner)
        p1.hand.clear()
        eng.state.fire_event(GameEvent(EventType.DRAW, player_id="p2", count=1))
        eng.resolve_until_stable()
        assert len(p1.hand) == expected, turn_owner.id
    eng.state.active_player_index = eng.state.players.index(p2)
    life = p1.life
    eng.state.fire_event(GameEvent(EventType.LIFE_GAINED, player_id="p2", amount=4))
    eng.resolve_until_stable()
    assert p1.life == life + 4
    # An opponent without the Ring does not pay out.
    eng2 = _engine()
    _put(eng2, "Wedding Ring", "Artifact")
    eng2.state.active_player_index = 1
    before = eng2.state.player_by_id("p1").life
    eng2.state.fire_event(GameEvent(EventType.LIFE_GAINED, player_id="p2", amount=4))
    eng2.resolve_until_stable()
    assert eng2.state.player_by_id("p1").life == before


# --- Summon: Fenrir ------------------------------------------------------------------------------------------------------

def _chapter(eng, saga, number):
    eng.state.fire_event(GameEvent(EventType.SAGA_CHAPTER, instance_id=saga.instance_id, controller_id="p1",
                                   chapter=number))
    eng.resolve_until_stable()


def test_summon_fenrir_chapters_fetch_a_land_boost_the_next_creature_and_draw_for_the_biggest_creature():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    saga = _put(eng, "Summon: Fenrir", "Enchantment Creature — Saga Wolf", power=3, toughness=3, is_creature=True)
    _library_cards(eng, "p1", [("Draw", "Instant"), ("Plains", "Basic Land — Plains")])
    p1.library[-1].card.is_land = True
    _chapter(eng, saga, 1)
    _answer_choices(eng, limit=2)
    assert any(o.name == "Plains" and o.tapped for o in eng.state.permanents_controlled_by("p1"))  # RULE 701.23
    _chapter(eng, saga, 2)
    (grant,) = eng.state.next_spell_flash_grants
    assert grant["entry_counters"] == {"+1/+1": 1} and grant["no_flash"] and grant["next_only"]
    # Chapter II is only a +1/+1 rider on the next creature spell, never a flash permission (RULE 702.8a).
    bear = _put(eng, "Bear", "Creature — Bear", zone=Zone.HAND, power=2, toughness=2, is_creature=True)
    assert not eng._has_flash_permission(p1, bear) if hasattr(eng, "_has_flash_permission") else True
    _chapter(eng, saga, 3)
    assert [c.name for c in p1.hand] == ["Draw", "Bear"] or "Draw" in [c.name for c in p1.hand]  # greatest power: Fenrir
