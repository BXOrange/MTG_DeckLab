"""PAR-336 M7: hand-authored top-2,000 singletons (see the per-card docstrings in game/card_catalogue/)."""

from __future__ import annotations

from mtg_analyzer.game import combat, mana_abilities
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.card_registry.core import specs_for
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.mana.mana_cost import ManaCost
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


def _counters(obj, kind="+1/+1"):
    return int(obj.counters.get(kind, 0))


def _cast_event(eng, spent, player="p1"):
    eng.state.fire_event(GameEvent(EventType.SPELL_CAST, player_id=player, mana_spent=spent, mana_value=spent,
                                   instance_id="spell-x"))
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()


def test_liberator_grows_only_when_the_spell_cost_more_than_its_power():
    eng = _engine()
    lib = _put(eng, "Liberator, Urza's Battlethopter", "Legendary Artifact Creature — Thopter", power=1, toughness=2, is_creature=True)
    assert specs_for(lib.card)
    _cast_event(eng, 1)
    assert _counters(lib) == 0
    _cast_event(eng, 2)
    assert _counters(lib) == 1 and lib.power == 2
    _cast_event(eng, 2)  # 2 is no longer greater than power 2
    assert _counters(lib) == 1


def test_overlord_of_the_hauntwoods_makes_a_tapped_every_basic_land_token_on_entry_and_attack():
    eng = _engine()
    ov = _put(eng, "Overlord of the Hauntwoods", "Enchantment Creature — Avatar Horror", power=6, toughness=5,
              is_creature=True)
    for event in (EventType.ENTERS_BATTLEFIELD, EventType.ATTACKS):
        eng.state.fire_event(GameEvent(event, instance_id=ov.instance_id, controller_id="p1"))
        eng.resolve_until_stable()
    tokens = [o for o in eng.state.permanents() if o.is_token and o.name == "Everywhere"]
    assert len(tokens) == 2
    for token in tokens:
        assert token.is_land and token.tapped
        assert {"Plains", "Island", "Swamp", "Mountain", "Forest"} <= set(token.card.type_line.replace("—", " ").split())


def test_charming_prince_modes_scry_gain_and_blink_another_owned_creature():
    from mtg_analyzer.game import targeting

    eng = _engine()
    prince = _put(eng, "Charming Prince", "Creature — Human Noble", power=2, toughness=2, is_creature=True)
    (spec,) = [s for s in specs_for(prince.card) if s.ability_kind == "triggered"]
    assert len(spec.modes["options"]) == 3
    other = _put(eng, "Bear", "Creature — Bear", power=2, toughness=2, is_creature=True)
    legal = targeting.legal_targets(eng.state, "p1", targeting.TargetSpec(kind="other_creature_you_own"), prince)
    assert [o["instance_id"] for o in legal] == [other.instance_id]
    blink = spec.modes["options"][2][0]
    assert blink.params == {"target_kind": "other_creature_you_own", "return_step": "end"}
    eng.rules._apply_effect_specs([blink.to_dict()], prince, [other])
    eng.resolve_until_stable()
    assert other.zone == Zone.EXILE  # returns at the beginning of the next end step (RULE 603.7)


def test_venser_bounces_a_permanent_to_its_owners_hand():
    eng = _engine()
    venser = _put(eng, "Venser, Shaper Savant", "Legendary Creature — Human Wizard", power=2, toughness=2,
                  is_creature=True)
    victim = _put(eng, "Bear", "Creature — Bear", controller="p2", power=2, toughness=2, is_creature=True)
    (spec,) = [s for s in specs_for(venser.card) if s.ability_kind == "triggered"]
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], venser, [victim])
    eng.resolve_until_stable()
    assert victim.zone == Zone.HAND and victim in eng.state.player_by_id("p2").hand


def _library_cards(eng, pid, names_types):
    player = eng.state.player_by_id(pid)
    for name, type_line in names_types:
        player.add_to_zone(GameObject(Card(id=name, name=name, type_line=type_line), owner_id=pid,
                                      zone=Zone.LIBRARY), Zone.LIBRARY)


def _resolve_spell(eng, name, type_line="Sorcery", targets=None, **extra):
    spell = _put(eng, name, type_line, zone=Zone.STACK, is_sorcery=True, **extra)
    (spec,) = [s for s in specs_for(spell.card) if s.ability_kind == "spell_effect"]
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], spell, targets)
    return spell


def test_demonic_counsel_searches_demons_until_delirium_then_any_card():
    for graveyard_types, expected in ((0, 1), (4, 3)):  # candidate counts (the pick list also has "decline")
        eng = _engine()
        _library_cards(eng, "p1", [("Imp", "Creature — Demon"), ("Bear", "Creature — Bear"), ("Rock", "Artifact")])
        p1 = eng.state.player_by_id("p1")
        for i, type_line in enumerate(["Land", "Creature — X", "Instant", "Artifact"][:graveyard_types]):
            p1.add_to_zone(GameObject(Card(id=f"g{i}", name=f"G{i}", type_line=type_line), owner_id="p1",
                                      zone=Zone.GRAVEYARD), Zone.GRAVEYARD)
        _resolve_spell(eng, "Demonic Counsel")
        choice = eng.state.pending_choice
        assert choice is not None, graveyard_types
        assert len([o for o in choice["options"] if o["id"] != "decline"]) == expected, (graveyard_types, choice["options"])


def test_taunt_from_the_rampart_goads_and_stops_blocking_until_your_next_turn():
    eng = _engine()
    theirs = _put(eng, "Bear", "Creature — Bear", controller="p2", power=2, toughness=2, is_creature=True)
    mine = _put(eng, "Ox", "Creature — Ox", power=2, toughness=2, is_creature=True)
    _resolve_spell(eng, "Taunt from the Rampart")
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert theirs.goaded_by and not mine.goaded_by
    assert "cant_block" in theirs.granted_keywords and "cant_block" not in mine.granted_keywords
    # RULE 611.2b: parked on the "until your next turn" clock, not the end-of-turn cleanup.
    assert any(getattr(s, "duration", None) == "your_next_turn" for s in eng.state.floating_statics)


def test_witness_protection_makes_the_enchanted_creature_a_1_1_legitimate_businessperson():
    eng = _engine()
    victim = _put(eng, "Dragon", "Creature — Dragon", controller="p2", power=5, toughness=5, is_creature=True,
                  color_identity={"R"})
    aura = _put(eng, "Witness Protection", "Enchantment — Aura")
    aura.attached_to = victim.instance_id
    eng.recompute_continuous_effects()
    assert (victim.power, victim.toughness) == (1, 1)
    assert victim.name == "Legitimate Businessperson"
    assert set(victim.colors) == {"G", "W"}


def test_arwen_gives_other_creatures_counters_equal_to_her_toughness():
    from mtg_analyzer.game import continuous

    eng = _engine()
    _put(eng, "Arwen, Weaver of Hope", "Legendary Creature — Elf Noble", power=2, toughness=1, is_creature=True)
    newcomer = _put(eng, "Bear", "Creature — Bear", zone=Zone.HAND, power=2, toughness=2, is_creature=True)
    assert continuous.extra_etb_counters_for(eng.state, newcomer) == {"+1/+1": 1}
    foe = _put(eng, "Foe", "Creature — Bear", controller="p2", zone=Zone.HAND, power=2, toughness=2, is_creature=True)
    assert continuous.extra_etb_counters_for(eng.state, foe) == {}


def test_phyrexian_obliterator_makes_the_damaging_sources_controller_sacrifice_that_many_permanents():
    eng = _engine()
    obl = _put(eng, "Phyrexian Obliterator", "Creature — Phyrexian Horror", power=5, toughness=5, is_creature=True)
    attacker = _put(eng, "Bear", "Creature — Bear", controller="p2", power=2, toughness=2, is_creature=True)
    for i in range(3):
        _put(eng, f"Land{i}", "Land", controller="p2")
    eng.rules.deal_damage(obl, 2, source=attacker)
    eng.resolve_until_stable()
    while eng.state.pending_choice is not None:
        choice = eng.state.pending_choice
        eng.rules.resolve_choice(str(choice["options"][0]["id"]))
        eng.resolve_until_stable()
    # RULE 120.3: 2 damage -> 2 of the 4 permanents (the Bear and three lands) are sacrificed; Obliterator is not.
    assert len(eng.state.permanents_controlled_by("p2")) == 4 - 2
    assert obl.zone == Zone.BATTLEFIELD


def test_kazuul_makes_an_ogre_unless_the_attackers_controller_pays_three():
    eng = _engine()
    _put(eng, "Kazuul, Tyrant of the Cliffs", "Legendary Creature — Ogre Warrior", power=5, toughness=4,
         is_creature=True)
    raider = _put(eng, "Raider", "Creature — Goblin", controller="p2", power=1, toughness=1, is_creature=True)
    eng.state.fire_event(GameEvent(EventType.ATTACKS, attacker="Raider", player_id="p2", controller_id="p2",
                                   instance_id=raider.instance_id, object_types=sorted(raider.type_words),
                                   defending_player_id="p1", declared=True))
    eng.resolve_until_stable()
    # p2 has no mana to pay {3}, so the unpaid branch resolves (RULE 118.12).
    ogres = [o for o in eng.state.permanents_controlled_by("p1") if o.name == "Ogre"]
    assert len(ogres) == 1 and (ogres[0].power, ogres[0].toughness) == (3, 3)


def test_kazuul_pays_nothing_when_the_attacker_can_pay_the_tax():
    eng = _engine()
    _put(eng, "Kazuul, Tyrant of the Cliffs", "Legendary Creature — Ogre Warrior", power=5, toughness=4,
         is_creature=True)
    raider = _put(eng, "Raider", "Creature — Goblin", controller="p2", power=1, toughness=1, is_creature=True)
    p2 = eng.state.player_by_id("p2")
    p2.mana_pool.add("C", 3)
    eng.state.fire_event(GameEvent(EventType.ATTACKS, attacker="Raider", player_id="p2", controller_id="p2",
                                   instance_id=raider.instance_id, object_types=sorted(raider.type_words),
                                   defending_player_id="p1", declared=True))
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice is not None
    eng.rules.resolve_choice("pay" if any(o["id"] == "pay" for o in choice["options"]) else
                             str(choice["options"][0]["id"]))
    eng.resolve_until_stable()
    assert not [o for o in eng.state.permanents_controlled_by("p1") if o.name == "Ogre"]


def test_anticausal_vestige_draws_then_puts_a_permanent_no_costlier_than_your_lands_from_hand():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    vestige = _put(eng, "Anticausal Vestige", "Creature — Eldrazi", power=7, toughness=5, is_creature=True)
    _put(eng, "Plains", "Basic Land — Plains", is_land=True)
    _library_cards(eng, "p1", [("Drawn", "Instant")])
    cheap = GameObject(Card(id="cheap", name="Cheap", type_line="Artifact", converted_mana_cost=1), owner_id="p1",
                       zone=Zone.HAND)
    dear = GameObject(Card(id="dear", name="Dear", type_line="Artifact", converted_mana_cost=3), owner_id="p1",
                      zone=Zone.HAND)
    for card in (cheap, dear):
        p1.add_to_zone(card, Zone.HAND)
    eng.state.fire_event(GameEvent(EventType.LEAVES_BATTLEFIELD, instance_id=vestige.instance_id,
                                   controller_id="p1", to_zone="graveyard"))
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice is not None
    assert sorted(o["label"] for o in choice["options"] if o["id"] != "decline") == ["Cheap"]  # RULE 202.3: MV <= 1 land
    eng.rules.resolve_choice(str(next(o["id"] for o in choice["options"] if o["label"] == "Cheap")))
    eng.resolve_until_stable()
    assert cheap.zone == Zone.BATTLEFIELD and cheap.tapped
    assert any(c.name == "Drawn" for c in p1.hand)


def test_cultivator_colossus_keeps_putting_lands_and_drawing_until_none_is_placed():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    colossus = _put(eng, "Cultivator Colossus", "Creature — Plant Beast", power=0, toughness=0, is_creature=True)
    _library_cards(eng, "p1", [("Draw2", "Instant"), ("Draw1", "Instant")])
    for i in range(2):
        p1.add_to_zone(GameObject(Card(id=f"land{i}", name=f"Land{i}", type_line="Basic Land — Forest",
                                       is_land=True), owner_id="p1", zone=Zone.HAND), Zone.HAND)
    eng.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=colossus.instance_id,
                                   controller_id="p1", object_types=["creature"]))
    eng.resolve_until_stable()
    for _ in range(6):
        choice = eng.state.pending_choice
        if choice is None:
            break
        pick = next((o for o in choice["options"] if o["id"] != "decline"), None)
        eng.rules.resolve_choice(str(pick["id"]) if pick else "decline")
        eng.resolve_until_stable()
    lands = [o for o in eng.state.permanents_controlled_by("p1") if o.is_land]
    assert len(lands) == 2 and all(o.tapped for o in lands)
    # Two draws, one per placed land; the third pass found no land card in hand and so ended the loop.
    assert sorted(c.name for c in p1.hand) == ["Draw1", "Draw2"]


def test_terastodon_gives_each_destroyed_permanents_controller_an_elephant():
    eng = _engine()
    tera = _put(eng, "Terastodon", "Creature — Elephant", power=9, toughness=9, is_creature=True)
    mine = _put(eng, "Rock", "Artifact")
    theirs = _put(eng, "Relic", "Artifact", controller="p2")
    (spec,) = [s for s in specs_for(tera.card) if s.ability_kind == "triggered"]
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], tera, [mine, theirs])
    eng.resolve_until_stable()
    for _ in range(4):
        choice = eng.state.pending_choice
        if choice is None:
            break
        eng.rules.resolve_choice(str(choice["options"][0]["id"]))
        eng.resolve_until_stable()
    assert mine.zone == Zone.GRAVEYARD and theirs.zone == Zone.GRAVEYARD
    for pid in ("p1", "p2"):
        elephants = [o for o in eng.state.permanents_controlled_by(pid) if o.name == "Elephant"]
        assert len(elephants) == 1 and (elephants[0].power, elephants[0].toughness) == (3, 3)


def test_scheming_symmetry_makes_each_chosen_player_search_and_put_a_card_on_top():
    eng = _engine()
    _library_cards(eng, "p1", [("Mine1", "Instant"), ("Mine2", "Instant")])
    _library_cards(eng, "p2", [("Their1", "Instant"), ("Their2", "Instant")])
    spell = _put(eng, "Scheming Symmetry", "Instant", zone=Zone.HAND, is_instant=True, mana_cost_string="{B}",
                 converted_mana_cost=1)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("B", 1)
    eng.cast_spell(p1, spell, targets=[eng.state.player_by_id("p1"), eng.state.player_by_id("p2")])
    eng.resolve_until_stable()
    seen = []
    for _ in range(6):
        choice = eng.state.pending_choice
        if choice is None:
            break
        seen.append(choice["player_id"])
        pick = next(o for o in choice["options"] if o["id"] != "decline" and o["label"].endswith("2"))
        eng.rules.resolve_choice(str(pick["id"]))
        eng.resolve_until_stable()
    assert sorted(seen) == ["p1", "p2"]  # RULE 701.19a: each targeted player answers their own search
    assert eng.state.player_by_id("p1").library[-1].name == "Mine2"
    assert eng.state.player_by_id("p2").library[-1].name == "Their2"


def test_rankle_offers_the_three_each_player_modes_as_an_optional_any_number_block():
    eng = _engine()
    rankle = _put(eng, "Rankle, Master of Pranks", "Legendary Creature — Faerie Rogue", power=3, toughness=3,
                  is_creature=True)
    (spec,) = [s for s in specs_for(rankle.card) if s.ability_kind == "triggered"]
    assert spec.optional and spec.modes["at_least"] and len(spec.modes["options"]) == 3
    # The second mode resolves for every player: each loses 1 life (RULE 119.3) and draws.
    _library_cards(eng, "p1", [("A", "Instant")])
    _library_cards(eng, "p2", [("B", "Instant")])
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.modes["options"][1]], rankle, None)
    eng.resolve_until_stable()
    assert [p.life for p in eng.state.players] == [19, 19]
    assert [len(p.hand) for p in eng.state.players] == [1, 1]


def test_jaxis_copies_another_creature_with_haste_a_dies_draw_and_an_end_step_sacrifice():
    eng = _engine()
    jaxis = _put(eng, "Jaxis, the Troublemaker", "Legendary Creature — Human Warrior", power=2, toughness=3,
                 is_creature=True)
    bear = _put(eng, "Bear", "Creature — Bear", power=2, toughness=2, is_creature=True)
    (spec,) = [s for s in specs_for(jaxis.card) if s.ability_kind == "activated"]
    assert spec.cost["discard"] == 1 and spec.cost["sorcery_speed_only"]
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], jaxis, [bear])
    eng.resolve_until_stable()
    tokens = [o for o in eng.state.permanents_controlled_by("p1") if o.is_token]
    assert len(tokens) == 1 and tokens[0].name == "Bear"
    eng.recompute_continuous_effects()
    assert combat.has(tokens[0], "haste")
    assert tokens[0].triggered_abilities  # "When this token dies, draw a card."
    _library_cards(eng, "p1", [("Spare", "Instant")])
    eng.rules.destroy(tokens[0])
    eng.resolve_until_stable()
    assert [c.name for c in eng.state.player_by_id("p1").hand] == ["Spare"]


def test_feldon_of_the_third_path_copies_a_graveyard_creature_as_a_hasty_artifact_token():
    eng = _engine()
    feldon = _put(eng, "Feldon of the Third Path", "Legendary Creature — Human Artificer", power=2, toughness=3,
                  is_creature=True)
    p1 = eng.state.player_by_id("p1")
    dead = GameObject(Card(id="d", name="Dead Bear", type_line="Creature — Bear", power=2, toughness=2,
                           is_creature=True), owner_id="p1", zone=Zone.GRAVEYARD)
    p1.add_to_zone(dead, Zone.GRAVEYARD)
    (spec,) = [s for s in specs_for(feldon.card) if s.ability_kind == "activated"]
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], feldon, [dead])
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    (token,) = [o for o in eng.state.permanents_controlled_by("p1") if o.is_token]
    assert token.name == "Dead Bear" and token.is_creature
    assert "artifact" in token.card.type_line.lower() and combat.has(token, "haste")
    assert dead.zone == Zone.GRAVEYARD  # the card itself stays put


_CODSWORTH_TEXT = ("Commanders you control have ward {2}.\n{T}: Add {W}{W}. Spend this mana only to cast Aura and/or "
                   "Equipment spells.\n{T}: Attach target Aura or Equipment you control to target creature you control. "
                   "Activate only as a sorcery.")


def test_codsworth_attaches_equipment_and_taps_for_restricted_mana():
    eng = _engine()
    cods = _put(eng, "Codsworth, Handy Helper", "Legendary Artifact Creature — Robot", _CODSWORTH_TEXT, power=2,
                toughness=3, is_creature=True)
    sword = _put(eng, "Sword", "Artifact — Equipment")
    bear = _put(eng, "Bear", "Creature — Bear", power=2, toughness=2, is_creature=True)
    attach = next(s for s in specs_for(cods.card) if s.ability_kind == "activated"
                  and s.effects[0].type == "attach_chosen")
    assert attach.effects[0].params["what_kind"] == "aura_or_equipment_you_control"
    eng.rules._apply_effect_specs([e.to_dict() for e in attach.effects], cods, [sword, bear])
    eng.resolve_until_stable()
    assert sword.attached_to == bear.instance_id
    cods.summoning_sick = False
    p1 = eng.state.player_by_id("p1")
    eng.tap_for_mana(p1, cods)
    assert p1.mana_pool.total() == 2
    ww = ManaCost.parse("{W}{W}")
    equipment_spell = GameObject(Card(id="e", name="Axe", type_line="Artifact — Equipment"), owner_id="p1",
                                 zone=Zone.HAND)
    creature_spell = GameObject(Card(id="c", name="Knight", type_line="Creature — Knight", is_creature=True),
                                owner_id="p1", zone=Zone.HAND)
    # RULE 605.3a: the {W}{W} pays Aura and Equipment spells only.
    assert p1.mana_pool.can_pay(ww, allows_restriction=mana_abilities.restriction_predicate_for_cast(equipment_spell))
    assert not p1.mana_pool.can_pay(ww, allows_restriction=mana_abilities.restriction_predicate_for_cast(creature_spell))


def _attackers_scene():
    eng = _engine()
    gm = _put(eng, "Ghalta and Mavren", "Legendary Creature — Dinosaur Vampire", power=12, toughness=12,
              is_creature=True)
    big = _put(eng, "Big", "Creature — Ox", power=5, toughness=5, is_creature=True)
    small = _put(eng, "Small", "Creature — Ox", power=2, toughness=2, is_creature=True)
    for creature in (gm, big, small):
        creature.attacking = True
    (spec,) = [s for s in specs_for(gm.card) if s.ability_kind == "triggered"]
    return eng, gm, spec


def test_ghalta_and_mavren_dinosaur_mode_is_as_big_as_the_greatest_other_attacker():
    eng, gm, spec = _attackers_scene()
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.modes["options"][0]], gm, None)
    eng.resolve_until_stable()
    (dino,) = [o for o in eng.state.permanents_controlled_by("p1") if o.name == "Dinosaur"]
    assert (dino.power, dino.toughness) == (5, 5)  # Ghalta's own 12 power is excluded


def test_ghalta_and_mavren_vampire_mode_makes_one_per_other_attacker():
    eng, gm, spec = _attackers_scene()
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.modes["options"][1]], gm, None)
    eng.resolve_until_stable()
    assert len([o for o in eng.state.permanents_controlled_by("p1") if o.name == "Vampire"]) == 2


def test_koma_sacrifices_a_serpent_to_tap_and_lock_a_permanent_or_become_indestructible():
    from mtg_analyzer.game import continuous

    eng = _engine()
    koma = _put(eng, "Koma, Cosmos Serpent", "Legendary Creature — Serpent", power=7, toughness=7, is_creature=True)
    koma.summoning_sick = False
    p1 = eng.state.player_by_id("p1")
    target = _put(eng, "Relic", "Artifact", controller="p2")
    coil = _put(eng, "Koma's Coil", "Token Creature — Serpent", power=3, toughness=3, is_creature=True)
    coil.is_token = True
    eng.activate_ability(p1, koma, 0, targets=[target], mode=0, sacrifice_choice=coil.instance_id)
    eng.resolve_until_stable()
    assert coil.zone != Zone.BATTLEFIELD  # RULE 701.17: the Serpent was sacrificed as the cost
    assert target.tapped and continuous.activation_prohibited(eng.state, target)  # RULE 602.5: locked this turn
    coil2 = _put(eng, "Koma's Coil", "Token Creature — Serpent", power=3, toughness=3, is_creature=True)
    coil2.is_token = True
    eng.activate_ability(p1, koma, 0, mode=1, sacrifice_choice=coil2.instance_id)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert combat.has(koma, "indestructible")
    trigger = next(s for s in specs_for(koma.card) if s.ability_kind == "triggered")
    eng.rules._apply_effect_specs([e.to_dict() for e in trigger.effects], koma, None)
    eng.resolve_until_stable()
    made = [o for o in eng.state.permanents_controlled_by("p1") if o.name == "Koma's Coil"]
    assert len(made) == 1 and (made[0].power, made[0].toughness) == (3, 3)

