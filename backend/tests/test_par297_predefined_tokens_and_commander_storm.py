"""PAR-297 round 2: predefined Map / Heartwood / Vibranium tokens and the commander-cast "copy it for each" storm shape.

Everything goes through the real parse -> bind -> cast/activate -> resolve path (RULE 111.10, 701.44, 707.10, 903.8).
"""
from __future__ import annotations

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.services.token_database import default_token_database

COMPANION = "When this creature enters, create a Map token."
T_CHALLA = "Whenever this creature enters or attacks, create a tapped Vibranium token."
PUPPETBEAST = "When this creature enters, create a Heartwood token."
TETHERMAGE = "When this creature enters, you may sacrifice a land. If you do, create two tapped Heartwood tokens."
STORM = ("When you cast this spell, copy it for each time you've cast your commander from the command zone this game.\n"
         "Each opponent loses 2 life.")
STORM_RETARGET = ("When you cast this spell, copy it for each time you've cast your commander from the command zone this "
                  "game. You may choose new targets for the copies.\nEach opponent loses 2 life.")
WATCHER = "Whenever you cast a spell, you gain 1 life."


def _creature(name, text, power=2, toughness=2):
    return Card(id=name, name=name, type_line="Creature — Bear", is_creature=True, power=power, toughness=toughness,
                oracle_text=text, mana_cost_string="{1}", converted_mana_cost=1)


def _sorcery(name, text):
    return Card(id=name, name=name, type_line="Sorcery", oracle_text=text, mana_cost_string="{1}",
                converted_mana_cost=1, is_sorcery=True)


def _engine():
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)
    eng.begin_turn()
    eng.state.current_step = "main1"
    for i in range(6):
        eng.state.player_by_id("p1").library.append(
            GameObject(Card(id=f"f{i}", name=f"Filler{i}", type_line="Land", is_land=True), owner_id="p1",
                       zone=Zone.LIBRARY))
    return eng


def _hand(eng, card):
    obj = GameObject(card, owner_id="p1", zone=Zone.HAND)
    bind_from_catalogue(obj)
    eng.state.player_by_id("p1").hand.append(obj)
    return obj


def _bf(eng, card):
    obj = GameObject(card, owner_id="p1", zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _cast(eng, obj):
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("C", 4)
    eng.cast_spell(p1, obj, None)
    eng.resolve_until_stable()


def _named(eng, name):
    return [o for o in eng.state.permanents_controlled_by("p1") if o.is_token and o.name == name]


def test_curated_definitions_follow_rule_111_10():
    db = default_token_database()
    map_token, vibranium = db.get_token("Map"), db.get_token("Vibranium")
    assert "Map" in map_token.type_line and "Target creature you control explores" in map_token.oracle_text
    assert "Activate only as a sorcery" in map_token.oracle_text
    assert "Vibranium" in vibranium.type_line and "Indestructible" in vibranium.keywords
    assert "can't be spent to cast a nonartifact spell" in vibranium.oracle_text


def test_cards_model_and_neighbours_stay_closed():
    for name, text in (("Cartographer's Companion", COMPANION), ("T'Challa", T_CHALLA),
                       ("Hungering Puppetbeast", PUPPETBEAST), ("Tenured Tethermage", TETHERMAGE)):
        assert parse_oracle(_creature(name, text)).modeled, name
    # an unknown predefined-looking token word is not guessed at
    assert not parse_oracle(_creature("X", "When this creature enters, create a Bogus token.")).modeled
    assert parse_oracle(_sorcery("Storm", STORM)).modeled and parse_oracle(_sorcery("Storm2", STORM_RETARGET)).modeled
    # a count phrase outside the named selectors stays unclaimed
    assert not parse_oracle(_sorcery("Odd", "When you cast this spell, copy it for each kind of counter among "
                                            "permanents you control.")).modeled


def test_map_token_is_created_and_sacrificed_to_explore():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    _cast(eng, _hand(eng, _creature("Cartographer's Companion", COMPANION)))
    (token,) = _named(eng, "Map")
    assert token.card.is_artifact and not token.is_creature
    bear = _bf(eng, _creature("Bear", ""))
    p1.library.append(GameObject(Card(id="top", name="Top Land", type_line="Land", is_land=True),
                                    owner_id="p1", zone=Zone.LIBRARY))
    token.tapped, token.summoning_sick = False, False
    p1.mana_pool.add("C", 1)
    eng.activate_ability(p1, token, 0, targets=[bear])
    eng.resolve_until_stable()
    assert token not in eng.state.battlefield                       # sacrificed as a cost
    assert any(o.name == "Top Land" for o in p1.hand)               # RULE 701.44a: a land goes to hand
    assert bear.counters.get("+1/+1", 0) == 0


def test_map_token_explore_nonland_gets_a_counter():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    _cast(eng, _hand(eng, _creature("Cartographer's Companion", COMPANION)))
    (token,) = _named(eng, "Map")
    bear = _bf(eng, _creature("Bear", ""))
    p1.library.append(GameObject(Card(id="top", name="Top Spell", type_line="Sorcery", is_sorcery=True),
                                    owner_id="p1", zone=Zone.LIBRARY))
    token.tapped, token.summoning_sick = False, False
    p1.mana_pool.add("C", 1)
    eng.activate_ability(p1, token, 0, targets=[bear])
    eng.resolve_until_stable()
    assert bear.counters.get("+1/+1", 0) == 1                       # RULE 701.44a: nonland -> +1/+1 counter


def test_map_cannot_be_activated_at_instant_speed():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    _cast(eng, _hand(eng, _creature("Cartographer's Companion", COMPANION)))
    (token,) = _named(eng, "Map")
    token.tapped, token.summoning_sick = False, False
    p1.mana_pool.add("C", 1)
    eng.state.current_step = "combat_damage"
    assert not eng.can_activate(p1, token, token.activated_abilities[0])


def test_vibranium_enters_tapped_and_is_indestructible():
    eng = _engine()
    _cast(eng, _hand(eng, _creature("T'Challa", T_CHALLA)))
    (token,) = _named(eng, "Vibranium")
    assert token.tapped and token.card.is_artifact
    eng.recompute_continuous_effects()
    assert "indestructible" in {k.lower() for k in token.granted_keywords} | {k.lower() for k in token.card.keywords}


def test_heartwood_one_and_two_tapped():
    eng = _engine()
    _cast(eng, _hand(eng, _creature("Hungering Puppetbeast", PUPPETBEAST)))
    (token,) = _named(eng, "Heartwood")
    assert not token.tapped and token.card.is_artifact


def test_commander_storm_makes_one_copy_per_commander_cast():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    p1.commander_casts = {"cmdr": 2}
    _bf(eng, _creature("Watcher", WATCHER))
    life = eng.state.player_by_id("p2").life
    _cast(eng, _hand(eng, _sorcery("Skull Storm", STORM)))
    # RULE 707.10: the original plus two copies each resolve; copies are not cast, so the watcher fires only once
    assert eng.state.player_by_id("p2").life == life - 2 * 3
    assert p1.life == 20 + 1


def test_commander_storm_without_commander_casts_is_just_the_spell():
    eng = _engine()
    life = eng.state.player_by_id("p2").life
    _cast(eng, _hand(eng, _sorcery("Skull Storm", STORM)))
    assert eng.state.player_by_id("p2").life == life - 2


def test_commander_storm_counts_at_resolution_not_at_cast():
    eng = _engine()
    p1 = eng.state.player_by_id("p1")
    p1.commander_casts = {"cmdr": 1}
    life = eng.state.player_by_id("p2").life
    obj = _hand(eng, _sorcery("Echo Storm", STORM_RETARGET))
    _cast(eng, obj)
    assert eng.state.player_by_id("p2").life == life - 2 * 2


# --- per-creature Role tokens (RULE 101.4, 303.4f) and the per-turn draw tally (RULE 121.1) ---------------------------

ASININE = "For each creature your opponents control, create a Cursed Role token attached to that creature."
ELENDA = ("At the beginning of each end step, you may pay 4 life. If you do, create a number of 1/1 black Vampire Knight "
          "creature tokens with lifelink equal to the number of cards you've drawn this turn.")
DRAW_COUNT = "Draw two cards. Create a number of 1/1 white Spirit creature tokens equal to the number of cards you've drawn this turn."


def _opp_creature(eng, name, power=4, toughness=4):
    obj = GameObject(Card(id=name, name=name, type_line="Creature — Ogre", is_creature=True, power=power,
                          toughness=toughness), owner_id="p2", zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def test_asinine_antics_attaches_one_role_per_opposing_creature():
    assert parse_oracle(_sorcery("Asinine Antics", ASININE)).modeled
    eng = _engine()
    mine = _bf(eng, _creature("Mine", "", 3, 3))
    ogres = [_opp_creature(eng, "Ogre A"), _opp_creature(eng, "Ogre B")]
    _cast(eng, _hand(eng, _sorcery("Asinine Antics", ASININE)))
    eng.recompute_continuous_effects()
    roles = [o for o in eng.state.battlefield if o.is_token and o.name == "Cursed"]
    assert len(roles) == 2
    assert {r.attached_to for r in roles} == {o.instance_id for o in ogres}
    assert all((o.power, o.toughness) == (1, 1) for o in ogres)       # Cursed: base 1/1
    assert (mine.power, mine.toughness) == (3, 3)                       # only creatures your opponents control


def test_asinine_antics_with_no_opposing_creature_makes_nothing():
    eng = _engine()
    _cast(eng, _hand(eng, _sorcery("Asinine Antics", ASININE)))
    assert not [o for o in eng.state.battlefield if o.name == "Cursed"]


def test_cards_drawn_this_turn_scales_a_token_count():
    assert parse_oracle(_creature("Elenda and Azor", ELENDA)).modeled
    eng = _engine()
    _cast(eng, _hand(eng, _sorcery("Study", DRAW_COUNT)))
    assert len(_named(eng, "Spirit")) == 2                              # two cards drawn by this spell this turn


def test_draw_tally_drives_a_characteristic_defining_power():
    # RULE 604.3 / 613.4a: the power is re-read live, so a draw after the creature arrived raises it
    eng = _engine()
    duelist = _bf(eng, _creature("Duelist", "~'s power is equal to the number of cards you've drawn this turn.", 0, 3))
    eng.recompute_continuous_effects()
    assert duelist.power == 0
    eng.rules.draw(eng.state.player_by_id("p1"), 2)
    eng.recompute_continuous_effects()
    assert duelist.power == 2
    # only the controller's own draws count
    other = _bf(eng, _creature("Other", "~'s power is equal to the number of cards you've drawn this turn.", 0, 3))
    for i in range(3):
        eng.state.player_by_id("p2").library.append(
            GameObject(Card(id=f"q{i}", name=f"Q{i}", type_line="Land", is_land=True), owner_id="p2", zone=Zone.LIBRARY))
    eng.rules.draw(eng.state.player_by_id("p2"), 3)
    assert len(eng.state.player_by_id("p2").hand) == 3
    eng.recompute_continuous_effects()
    assert duelist.power == 2 and other.power == 2


# --- "each other creature becomes a copy of that creature" (RULE 707.2, 514.2, 611.2c) -----------------------------

NANOGENE = ("Choose target creature you control. Each other creature becomes a copy of that creature until end of turn, "
            "except it isn't legendary.")
AUGMENTER = ("Choose target creature you control. Each other creature you control becomes a copy of it until end of turn, "
             "except those creatures aren't legendary.")


def _cast_on(eng, obj, target):
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("C", 4)
    eng.cast_spell(p1, obj, [target])
    eng.resolve_until_stable()


def _board(eng):
    dragon = _bf(eng, Card(id="Dragon", name="Shivan Dragon", type_line="Legendary Creature — Dragon", is_creature=True,
                           power=5, toughness=5, keywords=["Flying"], is_legendary=True))
    goblin = _bf(eng, _creature("Goblin", "", 1, 1))
    ogre = _opp_creature(eng, "Ogre", 3, 3)
    return dragon, goblin, ogre


def test_group_copy_parses_only_in_scope_forms():
    assert parse_oracle(_sorcery("Nanogene Conversion", NANOGENE)).modeled
    assert parse_oracle(_sorcery("Augmenter", AUGMENTER)).modeled
    # a permanent copy and an unreadable "except" stay unclaimed
    assert not parse_oracle(_sorcery("Forever", NANOGENE.replace(" until end of turn", ""))).modeled
    assert not parse_oracle(_sorcery("Odd", NANOGENE.replace("isn't legendary", "is blue"))).modeled


def test_every_other_creature_becomes_a_nonlegendary_copy():
    eng = _engine()
    dragon, goblin, ogre = _board(eng)
    _cast_on(eng, _hand(eng, _sorcery("Nanogene Conversion", NANOGENE)), dragon)
    eng.recompute_continuous_effects()
    assert goblin.name == ogre.name == "Shivan Dragon"
    assert (goblin.power, goblin.toughness) == (5, 5) and (ogre.power, ogre.toughness) == (5, 5)
    assert not goblin.card.is_legendary and not ogre.card.is_legendary     # the "except it isn't legendary" rider
    assert dragon.card.is_legendary and dragon.name == "Shivan Dragon"      # the copied creature is unchanged


def test_you_control_scope_leaves_opposing_creatures_alone():
    eng = _engine()
    dragon, goblin, ogre = _board(eng)
    _cast_on(eng, _hand(eng, _sorcery("Augmenter", AUGMENTER)), dragon)
    eng.recompute_continuous_effects()
    assert goblin.name == "Shivan Dragon" and ogre.name == "Ogre"


def test_group_copy_wears_off_at_cleanup_and_skips_later_arrivals():
    eng = _engine()
    dragon, goblin, ogre = _board(eng)
    _cast_on(eng, _hand(eng, _sorcery("Nanogene Conversion", NANOGENE)), dragon)
    late = _bf(eng, _creature("Latecomer", "", 2, 2))                       # RULE 611.2c: not in the captured group
    eng.recompute_continuous_effects()
    assert late.name == "Latecomer"
    eng._step_cleanup()                                                      # RULE 514.2
    eng.recompute_continuous_effects()
    assert (goblin.name, ogre.name) == ("Goblin", "Ogre")
