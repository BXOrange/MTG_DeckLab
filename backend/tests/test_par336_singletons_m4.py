"""PAR-336 M4: coloured-only spell discounts (Morophon) and the singletons closed in this milestone."""

from __future__ import annotations

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone

MOROPHON_TEXT = (
    "Changeling\nAs Morophon enters, choose a creature type.\n"
    "Spells of the chosen type you cast cost {W}{U}{B}{R}{G} less to cast. This effect reduces only the amount of colored mana you pay.\n"
    "Other creatures you control of the chosen type get +1/+1."
)


def _engine():
    return GameEngine.new_game([("p1", "A", []), ("p2", "B", [])], starting_life=20, starting_hand=0)


def _battlefield(eng, name, type_line, text, controller="p1", **extra):
    c = Card(id=name, name=name, type_line=type_line, oracle_text=text, **extra)
    obj = GameObject(c, owner_id=controller, zone=Zone.BATTLEFIELD)
    obj.controller_id = controller
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    eng.recompute_continuous_effects()
    return obj


def _hand_spell(eng, name, type_line, cost, owner="p1", **extra):
    c = Card(id=name, name=name, type_line=type_line, mana_cost_string=cost, **extra)
    obj = GameObject(c, owner_id=owner, zone=Zone.HAND)
    eng.state.player_by_id(owner).add_to_zone(obj, Zone.HAND)
    return obj


def test_morophon_removes_one_pip_per_colour_and_keeps_generic():
    # RULE 601.2f: "reduces only the amount of colored mana you pay" -- generic stays.
    eng = _engine()
    morophon = _battlefield(eng, "Morophon, the Boundless", "Legendary Creature — Shapeshifter", MOROPHON_TEXT,
                            is_creature=True, power=6, toughness=6)
    morophon.chosen_type = "Elf"
    p1 = eng.state.player_by_id("p1")
    elf = _hand_spell(eng, "Big Elf", "Creature — Elf", "{3}{W}{U}{G}{G}", is_creature=True, power=2, toughness=2)
    assert eng.effective_cast_cost(p1, elf).render() == "{3}{G}"  # one pip of each colour comes off, the {3} stays
    # A spell of another type is untouched, and the opponent's spell of the chosen type too ("you cast").
    goblin = _hand_spell(eng, "Goblin", "Creature — Goblin", "{2}{R}", is_creature=True, power=1, toughness=1)
    assert eng.effective_cast_cost(p1, goblin).render() == "{2}{R}"
    foe = _hand_spell(eng, "Foe Elf", "Creature — Elf", "{1}{G}", owner="p2", is_creature=True, power=1, toughness=1)
    assert eng.effective_cast_cost(eng.state.player_by_id("p2"), foe).render() == "{1}{G}"


def test_cavern_hoard_dragon_discount_is_the_largest_single_opponent_artifact_count():
    # RULE 102.2: the greatest number one opponent controls, not the sum across opponents.
    eng = GameEngine.new_game([("p1", "A", []), ("p2", "B", []), ("p3", "C", [])], starting_life=20, starting_hand=0)
    from mtg_analyzer.game import continuous
    for owner, n in (("p2", 2), ("p3", 3)):
        for i in range(n):
            _battlefield(eng, f"Rock {owner}{i}", "Artifact", "", controller=owner)
    text = ("Flying\nThis spell costs {X} less to cast, where X is the greatest number of artifacts an opponent controls."
            "\nCavern-Hoard Dragon has trample as long as it's a creature.")
    dragon = _hand_spell(eng, "Cavern-Hoard Dragon", "Creature — Dragon", "{7}{R}{R}", is_creature=True, power=7,
                         toughness=6, oracle_text=text)
    bind_from_catalogue(dragon)
    reduction, _ = continuous.self_cost_reduction_for(dragon, eng.state, caster_id="p1")
    assert reduction == 3


HAMMER_TEXT = (
    "Indestructible\nWhenever Hammer of Nazahn or another Equipment you control enters, you may attach that Equipment to "
    "target creature you control.\nEquipped creature gets +2/+0 and has indestructible.\nEquip {4}"
)


def _enter(eng, obj):
    from mtg_analyzer.models.game.events import EventType, GameEvent

    eng.state.fire_event(GameEvent(
        EventType.ENTERS_BATTLEFIELD, instance_id=obj.instance_id, controller_id=obj.controller_id,
        object_types=["artifact"], subtypes=["equipment"], is_token=False))
    eng.resolve_until_stable()


def test_hammer_of_nazahn_attaches_itself_and_other_equipment_as_each_enters():
    # RULE 603.3d: "that Equipment" is the permanent whose entering fired the trigger.
    eng = _engine()
    bear = _battlefield(eng, "Bear", "Creature — Bear", "", is_creature=True, power=2, toughness=2)
    hammer = _battlefield(eng, "Hammer of Nazahn", "Legendary Artifact — Equipment", HAMMER_TEXT, is_legendary=True)
    _enter(eng, hammer)
    eng.rules.resolve_choice(str(bear.instance_id))
    eng.resolve_until_stable()
    assert hammer.attached_to == bear.instance_id
    sword = _battlefield(eng, "Plain Sword", "Artifact — Equipment", "Equipped creature gets +1/+1.")
    cub = _battlefield(eng, "Cub", "Creature — Bear", "", is_creature=True, power=1, toughness=1)
    _enter(eng, sword)
    eng.rules.resolve_choice(str(cub.instance_id))
    eng.resolve_until_stable()
    assert sword.attached_to == cub.instance_id


def test_six_grants_retrace_to_nonland_permanent_cards_on_your_turn_only():
    from mtg_analyzer.game import continuous

    eng = _engine()
    _battlefield(eng, "Six", "Legendary Creature — Treefolk", (
        "Reach\nWhenever Six attacks, mill three cards. You may put a land card from among them into your hand.\n"
        "During your turn, nonland permanent cards in your graveyard have retrace."), is_creature=True, power=2,
        toughness=4, is_legendary=True)
    p1 = eng.state.player_by_id("p1")

    def grave(name, type_line, **kw):
        obj = GameObject(Card(id=name, name=name, type_line=type_line, **kw), owner_id="p1", zone=Zone.GRAVEYARD)
        p1.add_to_zone(obj, Zone.GRAVEYARD)
        return obj

    bear = grave("Bear", "Creature — Bear", is_creature=True, power=2, toughness=2)
    bolt = grave("Bolt", "Instant", is_instant=True)
    forest = grave("Forest", "Basic Land — Forest", is_land=True)
    eng.state.active_player_index = 0  # RULE 613.6: "your turn" is the grantor's controller's turn
    assert continuous.granted_retrace_for(eng.state, bear) is not None
    assert continuous.granted_retrace_for(eng.state, bolt) is None  # not a permanent card
    assert continuous.granted_retrace_for(eng.state, forest) is None  # nonland
    eng.state.active_player_index = 1
    assert continuous.granted_retrace_for(eng.state, bear) is None


def test_trouble_in_pairs_has_three_opponent_triggers_that_each_draw():
    from mtg_analyzer.game.card_registry.core import specs_for

    specs = specs_for(Card(id="tp", name="Trouble in Pairs", type_line="Enchantment"))
    triggers = [s for s in specs if s.ability_kind == "triggered"]
    assert [t.trigger.get("event") for t in triggers if t.trigger] and len(triggers) == 3
    assert all([e.type for e in t.effects] == ["draw"] for t in triggers)
    assert triggers[0].trigger["defender_is_you"] and triggers[0].trigger["attackers_at_least"] == 2
    assert triggers[1].trigger["is_nth_draw_this_turn"] == 2
    assert triggers[2].trigger["is_nth_spell_cast_this_turn"] == 2
    assert any(s.effects and s.effects[0].type == "grant_skip_extra_turns" for s in specs)


def test_unbreakable_formation_adds_counters_and_vigilance_only_when_cast_in_a_main_phase():
    from mtg_analyzer.game.card_registry.core import specs_for

    for in_main in (True, False):
        eng = _engine()
        bears = [_battlefield(eng, f"Bear{i}", "Creature — Bear", "", is_creature=True, power=2, toughness=2)
                 for i in range(2)]
        spell = GameObject(Card(id="uf", name="Unbreakable Formation", type_line="Instant", is_instant=True),
                           owner_id="p1", zone=Zone.STACK)
        spell.cast_during_your_main_phase = in_main
        (spec,) = specs_for(spell.card)
        eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], spell)
        eng.recompute_continuous_effects()
        from mtg_analyzer.game import combat
        for bear in bears:
            assert combat.has(bear, "indestructible")
            assert bear.power == (3 if in_main else 2), in_main
            assert combat.has(bear, "vigilance") is in_main
            assert bear.power == (3 if in_main else 2)


def test_caged_sun_adds_one_more_mana_only_for_a_land_tapped_for_the_chosen_color():
    eng = _engine()
    sun = _battlefield(eng, "Caged Sun", "Artifact", (
        "As this artifact enters, choose a color.\nCreatures you control of the chosen color get +1/+1.\n"
        "Whenever a land's ability causes you to add one or more mana of the chosen color, add an additional one mana "
        "of that color."))
    sun.chosen_color = "R"
    p1 = eng.state.player_by_id("p1")
    mountain = _battlefield(eng, "Mountain", "Basic Land — Mountain", "{T}: Add {R}.", is_land=True)
    island = _battlefield(eng, "Island", "Basic Land — Island", "{T}: Add {U}.", is_land=True)
    eng.tap_for_mana(p1, mountain)
    eng.resolve_until_stable()
    assert p1.mana_pool.pool["R"] == 2  # RULE 605.1b: the mana ability's own mana plus the extra one
    eng.tap_for_mana(p1, island)
    eng.resolve_until_stable()
    assert p1.mana_pool.pool["U"] == 1


def test_descent_into_avernus_counts_before_it_pays_out_to_each_player():
    from mtg_analyzer.game.card_registry.core import specs_for

    eng = _engine()
    src = _battlefield(eng, "Descent into Avernus", "Enchantment", "")
    (spec,) = specs_for(src.card)
    for expected in (2, 4):
        eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], src)
        assert src.counters.get("descent") == expected
        for pid in ("p1", "p2"):
            assert eng.state.player_by_id(pid).life == 20 - sum(range(2, expected + 1, 2))
    treasures = [o for o in eng.state.battlefield if o.card.name == "Treasure"]
    assert len(treasures) == 2 * (2 + 4)
    assert {o.controller_id for o in treasures} == {"p1", "p2"}


def test_torment_of_hailfire_repeats_the_opponent_sweep_x_times():
    from mtg_analyzer.parser.oracle.gate import parse_oracle

    text = ("Repeat the following process X times. Each opponent loses 3 life unless that player sacrifices a nonland "
            "permanent of their choice or discards a card.")
    card = Card(id="th", name="Torment of Hailfire", type_line="Sorcery", oracle_text=text, is_sorcery=True,
                mana_cost_string="{X}{B}{B}")
    parsed = parse_oracle(card)
    assert parsed.modeled and parsed.specs[0].effects[0].type == "for_each"
    eng = _engine()
    spell = GameObject(card, owner_id="p1", zone=Zone.STACK)
    spell.x_paid = 2
    eng.rules._apply_effect_specs([e.to_dict() for s in parsed.specs for e in s.effects], spell)
    # An opponent with no hand and no nonland permanent can pay neither alternative: 3 life per pass.
    assert eng.state.player_by_id("p2").life == 20 - 2 * 3
    assert eng.state.player_by_id("p1").life == 20


def test_spelunking_gains_life_only_when_the_land_put_onto_the_battlefield_is_a_cave():
    from mtg_analyzer.game.card_registry.core import specs_for

    for type_line, life in (("Land — Cave", 24), ("Basic Land — Forest", 20)):
        eng = _engine()
        p1 = eng.state.player_by_id("p1")
        src = _battlefield(eng, "Spelunking", "Enchantment", "")
        land = GameObject(Card(id="l", name="Land X", type_line=type_line, is_land=True), owner_id="p1", zone=Zone.HAND)
        p1.add_to_zone(land, Zone.HAND)
        filler = GameObject(Card(id="f", name="Filler", type_line="Sorcery", is_sorcery=True), owner_id="p1",
                            zone=Zone.LIBRARY)
        p1.add_to_zone(filler, Zone.LIBRARY)
        spec = next(s for s in specs_for(src.card) if s.ability_kind == "triggered")
        eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], src)
        choice = eng.state.pending_choice
        assert choice is not None
        eng.rules.resolve_choice([str(land.instance_id)] if isinstance(choice.get("options", None), list) and
                                 choice.get("max_picks", 1) != 1 else str(land.instance_id))
        eng.resolve_until_stable()
        assert land.zone == Zone.BATTLEFIELD
        assert p1.life == life, type_line
