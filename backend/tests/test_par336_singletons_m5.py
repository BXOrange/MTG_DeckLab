"""PAR-336 M5: the top-1,000 singletons (Imp's Mischief, Reconnaissance, Archway of Innovation, Approach of the Second
Sun, Mechanized Production), Mirror Entity's "gain all creature types" and Painful Quandary's plain discard."""

from __future__ import annotations

from mtg_analyzer.game import combat, continuous
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.card_registry.core import specs_for
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone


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


def _on_stack_effects(eng, name, type_line, text, controller="p1"):
    """Resolve a spell's authored effects as if it were resolving (the spell object sits on the stack)."""
    card = Card(id=name, name=name, type_line=type_line, oracle_text=text)
    spell = GameObject(card, owner_id=controller, zone=Zone.STACK)
    spell.controller_id = controller
    (spec,) = specs_for(card)
    return spell, spec


def test_reconnaissance_removes_the_attacker_from_combat_and_untaps_it():
    eng = _engine()
    recon = _battlefield(eng, "Reconnaissance", "Enchantment",
                         "{0}: Remove target attacking creature you control from combat and untap it.")
    bear = _battlefield(eng, "Bear", "Creature — Bear", "", is_creature=True, power=2, toughness=2)
    bear.attacking, bear.tapped = True, True
    p1 = eng.state.player_by_id("p1")
    eng.activate_ability(p1, recon, 0, targets=[bear])
    eng.resolve_until_stable()
    assert not bear.attacking and not bear.tapped  # RULE 506.4: out of combat, and untapped


def test_reconnaissance_cannot_target_a_creature_that_is_not_attacking():
    eng = _engine()
    recon = _battlefield(eng, "Reconnaissance", "Enchantment",
                         "{0}: Remove target attacking creature you control from combat and untap it.")
    bear = _battlefield(eng, "Bear", "Creature — Bear", "", is_creature=True, power=2, toughness=2)
    bear.tapped = True
    p1 = eng.state.player_by_id("p1")
    try:
        eng.activate_ability(p1, recon, 0, targets=[bear])
    except Exception:  # an illegal target is refused (or does nothing)
        pass
    eng.resolve_until_stable()
    assert bear.tapped


def test_imp_s_mischief_authored_shape_changes_the_target_then_loses_life_for_the_spell():
    specs = specs_for(Card(id="im", name="Imp's Mischief", type_line="Instant"))
    (spec,) = specs
    assert [e.type for e in spec.effects] == ["change_target", "bind"]
    assert spec.effects[0].params == {"single_target": True}


def test_archway_grant_is_one_shot_help_pay_and_not_flash():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    eng.state.next_spell_flash_grants.append({
        "player_id": "p1", "turn": eng.state.internal_turn.number, "card_types": [], "entry_counters": {},
        "cant_be_countered": False, "object_filter": {}, "next_only": True, "help_pay_keyword": "improvise"})
    spell = GameObject(Card(id="s", name="Spell", type_line="Sorcery", mana_cost_string="{3}{U}", is_sorcery=True),
                       owner_id="p1", zone=Zone.HAND)
    p1.add_to_zone(spell, Zone.HAND)
    assert eng._help_pay_keyword(spell) == "improvise"  # RULE 702.126a
    # Not a flash permission: a sorcery is still uncastable outside the main-phase window.
    eng.state.stack.append(object())  # a non-empty stack closes the sorcery window
    try:
        assert not eng.can_cast(p1, spell)
    finally:
        eng.state.stack.pop()


def test_archway_ability_registers_the_grant():
    eng = _engine()
    archway = _battlefield(eng, "Archway of Innovation", "Land",
                           "This land enters tapped unless you control an Island.\n{T}: Add {U}.\n"
                           "{U}, {T}: The next spell you cast this turn has improvise.", is_land=True)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("U", 1)
    eng.activate_ability(p1, archway, 0)
    eng.resolve_until_stable()
    assert [g.get("help_pay_keyword") for g in eng.state.next_spell_flash_grants] == ["improvise"]


def test_approach_wins_only_on_a_second_cast_from_hand_and_otherwise_goes_seventh_from_the_top():
    text = ("If this spell was cast from your hand and you've cast another spell named Approach of the Second Sun this "
            "game, you win the game. Otherwise, put Approach of the Second Sun into its owner's library seventh from "
            "the top and you gain 7 life.")
    for casts, zone, wins in ((1, "hand", False), (2, "hand", True), (2, "graveyard", False)):
        eng = _engine()
        p1 = eng.state.player_by_id("p1")
        for _ in range(8):
            c = GameObject(Card(id="x", name="Filler", type_line="Land"), owner_id="p1", zone=Zone.LIBRARY)
            p1.add_to_zone(c, Zone.LIBRARY)
        spell, spec = _on_stack_effects(eng, "Approach of the Second Sun", "Sorcery", text)
        eng.state.stack_for_test = None
        for _ in range(casts):
            eng.state.note_spell_cast("p1", spell.name)
        spell.cast_from_zone = zone
        life = p1.life
        eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], spell)
        if wins:
            assert eng.state.player_by_id("p2").has_lost or eng.state.winner_id == "p1" or p2_lost(eng)
        else:
            assert p1.life == life + 7
            assert spell.zone == Zone.LIBRARY
            assert [o.name for o in reversed(p1.library)].index("Approach of the Second Sun") == 6  # seventh from the top


def p2_lost(eng):
    return any(p.has_lost for p in eng.state.players if p.id != "p1")


def test_mechanized_production_copies_the_artifact_and_wins_on_the_eighth_same_name():
    from mtg_analyzer.models.game.events import EventType, GameEvent

    eng = _engine()
    rock = _battlefield(eng, "Rock", "Artifact", "", controller="p1")
    for _ in range(6):
        _battlefield(eng, "Rock", "Artifact", "", controller="p1")
    aura = _battlefield(eng, "Mechanized Production", "Enchantment — Aura", (
        "Enchant artifact you control\nAt the beginning of your upkeep, create a token that's a copy of enchanted "
        "artifact. Then if you control eight or more artifacts with the same name as one another, you win the game."))
    aura.attached_to = rock.instance_id
    p2 = eng.state.player_by_id("p2")
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep", player_id="p1", controller_id="p1"))
    eng.resolve_until_stable()
    assert sum(1 for o in eng.state.battlefield if o.name == "Rock") == 8
    assert p2.has_lost  # the eighth Rock (the token copy) completes the set; RULE 104.2a


def test_mirror_entity_group_gets_base_pt_x_and_every_creature_type():
    eng = _engine()
    mirror = _battlefield(eng, "Mirror Entity", "Creature — Shapeshifter", (
        "Changeling\n{X}: Until end of turn, creatures you control have base power and toughness X/X and gain all "
        "creature types."), is_creature=True, power=1, toughness=1)
    bear = _battlefield(eng, "Bear", "Creature — Bear", "", is_creature=True, power=2, toughness=2)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("W", 5)
    eng.activate_ability(p1, mirror, 0, x=5)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (bear.power, bear.toughness) == (5, 5)
    assert continuous.has_subtype(bear, "Elf")  # RULE 702.73a: every creature type


def test_painful_quandary_opponent_may_discard_instead_of_losing_five():
    from mtg_analyzer.models.game.events import EventType, GameEvent

    eng = _engine()
    _battlefield(eng, "Painful Quandary", "Enchantment",
                 "Whenever an opponent casts a spell, that player loses 5 life unless they discard a card.")
    p2 = eng.state.player_by_id("p2")
    eng.state.fire_event(GameEvent(EventType.SPELL_CAST, player_id="p2", controller_id="p2",
                                   instance_id=999, object_types=["sorcery"]))
    eng.resolve_until_stable()
    # No card to discard: the choice cannot be paid, so the life is lost (RULE 118.12).
    assert p2.life == 15


def _enter(eng, obj):
    from mtg_analyzer.models.game.events import EventType, GameEvent

    eng.state.fire_event(GameEvent(
        EventType.ENTERS_BATTLEFIELD, instance_id=obj.instance_id, controller_id=obj.controller_id,
        object_types=sorted(obj.type_words), is_token=False))


def test_valakut_triggers_only_with_six_mountains_and_may_hit_any_target():
    eng = _engine()
    valakut = _battlefield(eng, "Valakut, the Molten Pinnacle", "Land", (
        "This land enters tapped.\n{T}: Add {R}.\nWhenever a Mountain you control enters, if you control at least five "
        "other Mountains, you may have this land deal 3 damage to any target."), is_land=True)
    (trig,) = [s for s in specs_for(valakut.card) if s.ability_kind == "triggered"]
    assert trig.optional and trig.trigger["active_if"]["min"] == 6
    mountains = [_battlefield(eng, f"Mountain{i}", "Basic Land — Mountain", "{T}: Add {R}.", is_land=True)
                 for i in range(5)]
    p2 = eng.state.player_by_id("p2")
    _enter(eng, mountains[-1])  # five Mountains: the entering one has only four others
    eng.resolve_until_stable()
    assert not eng.state.stack and eng.state.pending_choice is None
    sixth = _battlefield(eng, "Mountain5", "Basic Land — Mountain", "{T}: Add {R}.", is_land=True)
    _enter(eng, sixth)
    eng.resolve_until_stable()
    assert eng.state.stack or eng.state.pending_choice  # RULE 603.4: six Mountains put the trigger on the stack
    del p2


def test_keeper_of_the_accord_compares_only_the_player_whose_end_step_it_is():
    from mtg_analyzer.game import static_conditions

    eng = _engine()
    for i in range(2):
        _battlefield(eng, f"Wolf{i}", "Creature — Wolf", "", controller="p2", is_creature=True, power=1, toughness=1)
    src = _battlefield(eng, "Keeper", "Creature — Human", "", is_creature=True, power=1, toughness=1)
    cond = {"kind": "opponent_has_more", "of_player": "active_player",
            "selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}}
    eng.state.active_player_index = 1  # the opponent's own end step
    assert static_conditions.condition_holds(cond, eng.state, src, "p1")
    eng.state.active_player_index = 0  # "that player" is me: no opponent is compared
    assert not static_conditions.condition_holds(cond, eng.state, src, "p1")


def test_charismatic_conqueror_opponent_declining_the_tap_gives_the_controller_a_token():
    eng = _engine()
    _battlefield(eng, "Charismatic Conqueror", "Creature — Vampire Soldier", (
        "Vigilance\nWhenever an artifact or creature an opponent controls enters untapped, they may tap that permanent. "
        "If they don't, you create a 1/1 white Vampire creature token with lifelink."),
        is_creature=True, power=2, toughness=2)
    bear = _battlefield(eng, "Bear", "Creature — Bear", "", controller="p2", is_creature=True, power=2, toughness=2)
    _enter(eng, bear)
    eng.resolve_until_stable()
    choice = eng.state.pending_choice
    assert choice is not None and choice.get("player_id") == "p2"  # RULE 608.2d: the entering permanent's controller decides
    eng.rules.resolve_choice("decline")
    eng.resolve_until_stable()
    vampires = [o for o in eng.state.battlefield if o.name == "Vampire"]
    assert len(vampires) == 1 and vampires[0].controller_id == "p1" and not bear.tapped
    # Accepting taps the permanent and makes no token.
    bear2 = _battlefield(eng, "Bear2", "Creature — Bear", "", controller="p2", is_creature=True, power=2, toughness=2)
    _enter(eng, bear2)
    eng.resolve_until_stable()
    eng.rules.resolve_choice("pay")
    eng.resolve_until_stable()
    assert bear2.tapped and len([o for o in eng.state.battlefield if o.name == "Vampire"]) == 1


def test_charismatic_conqueror_ignores_a_permanent_that_enters_tapped():
    eng = _engine()
    _battlefield(eng, "Charismatic Conqueror", "Creature — Vampire Soldier", (
        "Vigilance\nWhenever an artifact or creature an opponent controls enters untapped, they may tap that permanent. "
        "If they don't, you create a 1/1 white Vampire creature token with lifelink."),
        is_creature=True, power=2, toughness=2)
    bear = _battlefield(eng, "Bear", "Creature — Bear", "", controller="p2", is_creature=True, power=2, toughness=2)
    bear.tapped = True
    _enter(eng, bear)
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None and not eng.state.stack


def test_dark_deal_each_player_redraws_their_hand_size_minus_one():
    eng = _engine()
    sizes = {"p1": 3, "p2": 0}
    for pid, n in sizes.items():
        player = eng.state.player_by_id(pid)
        for i in range(n):
            player.add_to_zone(GameObject(Card(id=f"h{pid}{i}", name=f"H{pid}{i}", type_line="Land"), owner_id=pid,
                                          zone=Zone.HAND), Zone.HAND)
        for i in range(6):
            player.add_to_zone(GameObject(Card(id=f"l{pid}{i}", name=f"L{pid}{i}", type_line="Land"), owner_id=pid,
                                          zone=Zone.LIBRARY), Zone.LIBRARY)
    text = "Each player discards all the cards in their hand, then draws that many cards minus one."
    spell, spec = _on_stack_effects(eng, "Dark Deal", "Sorcery", text)
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], spell)
    eng.resolve_until_stable()
    assert len(eng.state.player_by_id("p1").hand) == 2  # three discarded, three minus one drawn
    assert len(eng.state.player_by_id("p2").hand) == 0  # an empty hand draws nothing, not minus one


def test_glamer_gifter_gives_the_chosen_creature_base_pt_and_every_creature_type():
    # The widened `base_pt_until_eot` row on a targeted creature (RULE 702.73a marker, RULE 613.4b base P/T).
    eng = _engine()
    bear = _battlefield(eng, "Bear", "Creature — Bear", "", is_creature=True, power=2, toughness=2)
    gifter = _battlefield(eng, "Glamer Gifter", "Creature — Faerie", (
        "Flash\nFlying\nWhen this creature enters, choose up to one other target creature. Until end of turn, that "
        "creature has base power and toughness 4/4 and gains all creature types."), is_creature=True, power=1,
        toughness=2)
    _enter(eng, gifter)
    eng.resolve_until_stable()
    eng.rules.resolve_choice(str(bear.instance_id))
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert (bear.power, bear.toughness) == (4, 4) and continuous.has_subtype(bear, "Wizard")
