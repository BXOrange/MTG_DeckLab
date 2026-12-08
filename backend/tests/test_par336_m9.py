"""PAR-336 M9: the eight named-missing-piece cards (see the per-card docstrings in game/card_catalogue/)."""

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


def _creature(eng, name="Bear", controller="p1", power=2, toughness=2, type_line="Creature — Bear"):
    return _put(eng, name, type_line, controller=controller, power=power, toughness=toughness, is_creature=True)


def _equip(eng, equipment, creature):
    equipment.attached_to = creature.instance_id
    eng.recompute_continuous_effects()


# --- Caduceus, Staff of Hermes -------------------------------------------------------------------

def _caduceus_on_bear(life):
    eng = _engine()
    eng.state.player_by_id("p1").life = life
    bear = _creature(eng)
    staff = _put(eng, "Caduceus, Staff of Hermes", "Legendary Artifact — Equipment")
    _equip(eng, staff, bear)
    return eng, bear


def test_caduceus_grants_only_lifelink_below_thirty_life():
    eng, bear = _caduceus_on_bear(29)
    assert (bear.power, bear.toughness) == (2, 2)
    assert "lifelink" in bear.granted_keywords and "indestructible" not in bear.granted_keywords
    eng.rules.deal_damage(bear, 1, source=None)
    assert bear.damage_marked == 1


def test_caduceus_at_thirty_life_pumps_makes_indestructible_and_prevents_all_damage():
    eng, bear = _caduceus_on_bear(30)
    assert (bear.power, bear.toughness) == (7, 7)  # RULE 613.6: the gate is live, not a snapshot
    assert {"lifelink", "indestructible"} <= set(bear.granted_keywords)
    eng.rules.deal_damage(bear, 3, source=None)
    assert bear.damage_marked == 0  # RULE 615: prevented
    eng.state.player_by_id("p1").life = 29
    eng.recompute_continuous_effects()
    assert (bear.power, bear.toughness) == (2, 2)
    eng.rules.deal_damage(bear, 1, source=None)
    assert bear.damage_marked == 1


# --- Dark Depths ----------------------------------------------------------------------------------

def test_dark_depths_enters_with_ten_ice_counters_and_a_counter_comes_off_for_three_mana():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    eng.state.current_step = "main1"
    land = _put(eng, "Dark Depths", "Legendary Snow Land", zone=Zone.HAND, is_land=True,
                text="Dark Depths enters with ten ice counters on it.\n{3}: Remove an ice counter from Dark Depths.")
    depths = eng.play_land(p1, land)
    eng.resolve_until_stable()
    assert depths.counters.get("ice") == 10  # RULE 122.6
    (spec,) = [s for s in specs_for(depths.card) if s.ability_kind == "activated"]
    assert spec.cost["text"] == "{3}"
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], depths, [])
    assert depths.counters.get("ice") == 9


def test_dark_depths_with_no_ice_counters_sacrifices_itself_and_makes_marit_lage():
    eng = _engine()
    depths = _put(eng, "Dark Depths", "Legendary Snow Land", is_land=True)
    depths.counters.pop("ice", None)
    eng.check_state_based_actions() if hasattr(eng, "check_state_based_actions") else None
    eng.resolve_until_stable()
    assert depths.zone == Zone.GRAVEYARD  # RULE 603.8: sacrificed by the state trigger
    (token,) = [o for o in eng.state.battlefield if o.name == "Marit Lage"]
    assert (token.power, token.toughness) == (20, 20)
    assert {"flying", "indestructible"} <= {k.lower() for k in token.granted_keywords} | {
        k.lower() for k in (token.card.keywords or [])}
    assert "Legendary" in token.card.type_line and "Avatar" in token.card.type_line


# --- Sting, the Glinting Dagger -------------------------------------------------------------------

def _sting_on(eng, creature):
    sting = _put(eng, "Sting, the Glinting Dagger", "Legendary Artifact — Equipment")
    _equip(eng, sting, creature)
    return sting


def test_sting_pumps_and_hastes_and_untaps_the_host_at_each_combat():
    eng = _engine()
    bear = _creature(eng)
    _sting_on(eng, bear)
    assert (bear.power, bear.toughness) == (3, 3)
    assert "haste" in bear.granted_keywords
    bear.tapped = True
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="begin_combat", controller_id="p1"))
    eng.resolve_until_stable()
    assert bear.tapped is False


def test_sting_gives_first_strike_only_while_in_a_block_with_a_goblin_or_orc():
    for other_type, blocked_by, expect in (("Creature — Goblin", True, True), ("Creature — Orc", False, True),
                                           ("Creature — Elf", True, False), ("Creature — Goblin", None, False)):
        eng = _engine()
        host = _creature(eng)
        foe = _creature(eng, "Foe", controller="p2", type_line=other_type)
        _sting_on(eng, host)
        if blocked_by is True:  # the host attacks and the foe blocks it
            host.attacking = True
            foe.blocking = host.instance_id
            host.blocked_by = [foe.instance_id]
        elif blocked_by is False:  # the host blocks the foe
            foe.attacking = True
            host.blocking = foe.instance_id
            foe.blocked_by = [host.instance_id]
        eng.recompute_continuous_effects()
        assert ("first_strike" in host.granted_keywords) is expect, (other_type, blocked_by)


# --- Galadriel's Dismissal ------------------------------------------------------------------------

def _dismissal(eng, kicked, targets):
    spell = _put(eng, "Galadriel's Dismissal", "Instant", zone=Zone.STACK, is_instant=True)
    spell.kicker_count = 1 if kicked else 0
    (spec,) = [s for s in specs_for(spell.card) if s.ability_kind == "spell_effect" and s.effects]
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], spell, targets)
    eng.resolve_until_stable()
    return spell


def test_galadriels_dismissal_unkicked_phases_out_just_the_target_creature():
    eng = _engine()
    mine, theirs, other = _creature(eng, "Mine"), _creature(eng, "Theirs", "p2"), _creature(eng, "Other", "p2")
    _dismissal(eng, False, [theirs])
    assert theirs.phased_out and not other.phased_out and not mine.phased_out  # RULE 702.26a


def test_galadriels_dismissal_kicked_phases_out_every_creature_the_target_player_controls():
    eng = _engine()
    mine, theirs, other = _creature(eng, "Mine"), _creature(eng, "Theirs", "p2"), _creature(eng, "Other", "p2")
    _dismissal(eng, True, [eng.state.player_by_id("p2")])
    assert theirs.phased_out and other.phased_out and not mine.phased_out


def test_galadriels_dismissal_announces_a_creature_unkicked_and_a_player_kicked():
    eng = _engine()
    spell = _put(eng, "Galadriel's Dismissal", "Instant", zone=Zone.STACK, is_instant=True)
    (spec,) = [s for s in specs_for(spell.card) if s.ability_kind == "spell_effect" and s.effects]
    from mtg_analyzer.game.binding.core import build_effects

    (node,) = build_effects(spec.effects, spell)
    for kicks, kind in ((0, "creature"), (1, "player")):
        spell.kicker_count = kicks
        assert [t.kind for t in node.target_specs] == [kind]  # RULE 601.2c


# --- lands that enter with counters (Dark Depths / Gemstone Mine shape) ---------------------------

def test_a_played_land_enters_with_its_printed_counters():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    eng.state.current_step = "main1"
    land = _put(eng, "Gemstone Mine", "Land", zone=Zone.HAND, is_land=True,
                text="Gemstone Mine enters with three mining counters on it.")
    mine = eng.play_land(p1, land)
    assert mine.counters.get("mining") == 3  # RULE 122.6 / 614.12


# --- The Skullspore Nexus -------------------------------------------------------------------------

def _die(eng, *creatures):
    """Destroy ``creatures`` together (one simultaneous batch, RULE 603.2) and let the triggers resolve."""
    with eng.state.simultaneous():
        for creature in creatures:
            eng.rules.destroy(creature)
    eng.resolve_until_stable()


def _fungus(eng):
    return [o for o in eng.state.battlefield if o.name == "Fungus Dinosaur"]


def test_skullspore_nexus_makes_one_token_with_the_batchs_total_power():
    eng = _engine()
    _put(eng, "The Skullspore Nexus", "Legendary Artifact")
    a, b = _creature(eng, "Big", power=3, toughness=3), _creature(eng, "Small", power=1, toughness=4)
    _die(eng, a, b)
    (token,) = _fungus(eng)  # RULE 603.2: one trigger for the whole batch
    assert (token.power, token.toughness) == (4, 4)  # base P/T each = total power of those creatures
    assert "Dinosaur" in token.card.type_line and "G" in token.colors


def test_skullspore_nexus_ignores_tokens_and_creatures_you_do_not_control():
    eng = _engine()
    _put(eng, "The Skullspore Nexus", "Legendary Artifact")
    token = _creature(eng, "Spirit", power=5, toughness=5)
    token.is_token = True
    foe = _creature(eng, "Foe", "p2", power=6, toughness=6)
    _die(eng, token, foe)
    assert _fungus(eng) == []


# --- Eldrazi Temple -------------------------------------------------------------------------------

def test_eldrazi_temple_second_ability_makes_mana_only_for_colorless_eldrazi():
    from mtg_analyzer.game.mana_abilities import mana_abilities_for, restriction_predicate_for_activation, restriction_predicate_for_cast

    temple = _put(eng := _engine(), "Eldrazi Temple", "Land", is_land=True,
                  text="{T}: Add {C}.\n{T}: Add {C}{C}. Spend this mana only to cast colorless Eldrazi spells or activate abilities of colorless Eldrazi.")
    (_plain, restricted) = sorted(mana_abilities_for(temple), key=lambda a: a.restriction is not None)
    assert restricted.restriction["types"] == [["colorless", "eldrazi"]]
    cast_ok = restriction_predicate_for_cast(_put(eng, "Thought-Knot Seer", "Creature — Eldrazi", zone=Zone.HAND,
                                                  power=4, toughness=4, is_creature=True))
    cast_colored_eldrazi = restriction_predicate_for_cast(_put(eng, "Green Eldrazi", "Creature — Eldrazi", zone=Zone.HAND,
                                                               power=1, toughness=1, is_creature=True, mana_cost_string="{G}"))
    cast_colorless_nonEldrazi = restriction_predicate_for_cast(_put(eng, "Golem", "Artifact Creature — Golem", zone=Zone.HAND,
                                                                    power=1, toughness=1, is_creature=True))
    assert cast_ok(restricted.restriction)  # RULE 105.2c: no colour and an Eldrazi
    assert not cast_colored_eldrazi(restricted.restriction)
    assert not cast_colorless_nonEldrazi(restricted.restriction)
    eldrazi_source = _put(eng, "Eldrazi Scion", "Creature — Eldrazi Scion", power=1, toughness=1, is_creature=True)
    assert restriction_predicate_for_activation(eldrazi_source)(restricted.restriction)
    assert not restriction_predicate_for_activation(_creature(eng))(restricted.restriction)


# --- Marvin, Murderous Mimic ----------------------------------------------------------------------

def _pinger(eng, name, controller="p1"):
    return _put(eng, name, "Creature — Wizard", controller=controller, power=1, toughness=1, is_creature=True,
                text="{T}: This creature deals 1 damage to any target.")


def test_marvin_borrows_activated_abilities_only_from_your_creatures_with_other_names():
    eng = _engine()
    marvin = _put(eng, "Marvin, Murderous Mimic", "Legendary Artifact Creature — Toy", power=2, toughness=2,
                  is_creature=True)
    _pinger(eng, "Pinger One")
    _pinger(eng, "Pinger Two")
    _pinger(eng, "Their Pinger", controller="p2")  # RULE 109.4: not "creatures you control"
    twin = _pinger(eng, "Marvin, Murderous Mimic")  # RULE 201.2: the same name lends nothing
    eng.recompute_continuous_effects()
    assert len(marvin.granted_activated_abilities) == 2
    assert all(a.source is marvin for a in marvin.granted_activated_abilities)
    eng.state.battlefield.remove(twin)
    eng.state.battlefield.remove(next(o for o in eng.state.battlefield if o.name == "Pinger One"))
    eng.recompute_continuous_effects()
    assert len(marvin.granted_activated_abilities) == 1  # live, not a snapshot (RULE 613.1f)


# --- Valakut Exploration --------------------------------------------------------------------------

def _end_step(eng):
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="end", controller_id="p1", player_id="p1"))
    eng.resolve_until_stable()


def _exile_with(eng, source, name):
    card = _put(eng, name, "Instant", zone=Zone.EXILE)
    eng.state.track_exiled_with(source, card)
    return card


def test_valakut_exploration_end_step_buries_the_exiled_cards_and_burns_for_their_number():
    eng = _engine()
    valakut = _put(eng, "Valakut Exploration", "Enchantment")
    cards = [_exile_with(eng, valakut, f"Spark {i}") for i in range(3)]
    _end_step(eng)
    assert all(card.zone == Zone.GRAVEYARD for card in cards)
    assert eng.state.player_by_id("p2").life == 17  # that much = 3 cards put into graveyards
    assert eng.state.player_by_id("p1").life == 20


def test_valakut_exploration_does_nothing_at_the_end_step_with_nothing_exiled():
    eng = _engine()
    _put(eng, "Valakut Exploration", "Enchantment")
    _end_step(eng)
    assert eng.state.player_by_id("p2").life == 20

