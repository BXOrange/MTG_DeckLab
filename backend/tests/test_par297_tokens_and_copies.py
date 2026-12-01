"""PAR-297: token-size X, "that's attacking" riders and two different tokens in one create.

Cards go through the real parse -> bind -> cast/resolve path (RULE 111, 107.3, 508.4, 608.2h, 614.1).
"""
from __future__ import annotations

from mtg_analyzer.game.binding.core import build_effects
from mtg_analyzer.game.effects.core import GameContext
from mtg_analyzer.models.game.events import EventType
from mtg_analyzer.parser.oracle.catalogue.clause_reading import ClauseReading
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game import combat
from test_mec106_gift import _bf, _creature, _engine, _hand, _tokens

TWICE = "If 1 or more tokens would be created under your control, twice that many of those tokens are created instead."
MIMING_SLIME = "Create an X/X green Ooze creature token, where X is the greatest power among creatures you control."
WURMCALLING = "Create an X/X green Wurm creature token."
FLESH_CARVER = ("{1}{B}, Sacrifice another creature: Put two +1/+1 counters on this creature.\n"
                "When this creature dies, create an X/X black Horror creature token, where X is this creature's power.")
REBIRTH = ("Destroy all creatures, then create an X/X colorless Phyrexian Horror artifact creature token, "
           "where X is the number of creatures destroyed this way.")
WURMCOIL = ("When this creature dies, create a 3/3 colorless Phyrexian Wurm artifact creature token with deathtouch "
            "and a 3/3 colorless Phyrexian Wurm artifact creature token with lifelink.")
BRIMAZ = "Whenever this creature attacks, create a 1/1 white Cat Soldier creature token with vigilance that's attacking."


def _sorcery(name, text, cost="{2}{G}", mv=3):
    return Card(id=name, name=name, type_line="Sorcery", oracle_text=text, mana_cost_string=cost,
                converted_mana_cost=mv, is_sorcery=True)


def _cast(engine, obj, mana=6, targets=None, x=None):
    p1 = engine.state.player_by_id("p1")
    p1.mana_pool.add("C", mana)
    p1.mana_pool.add("G", 3)
    p1.mana_pool.add("W", 2)
    if x is None:
        engine.cast_spell(p1, obj, targets)
    else:
        engine.cast_spell(p1, obj, targets, x=x)
    engine.resolve_until_stable()


def _doubler(engine):
    return _bf(engine, Card(id="dbl", name="Mondrak", type_line="Creature — Phyrexian", is_creature=True,
                            power=1, toughness=1, oracle_text=TWICE))


def _by_name(engine, name, player="p1"):
    return [o for o in engine.state.permanents_controlled_by(player) if o.name == name]


def test_cards_model():
    for name, text in (("Miming Slime", MIMING_SLIME), ("Wurmcalling", WURMCALLING)):
        assert parse_oracle(_sorcery(name, text)).modeled
    assert parse_oracle(Card(id="fc", name="Flesh Carver", type_line="Creature — Human", is_creature=True,
                             power=1, toughness=1, oracle_text=FLESH_CARVER)).modeled
    assert parse_oracle(_sorcery("Phyrexian Rebirth", REBIRTH, "{4}{W}{W}", 6)).modeled


def test_size_x_token_out_of_scope_stays_open():
    # no definition of X at all, and an unknown X definition, stay unclaimed
    assert not parse_oracle(Card(id="a", name="A", type_line="Sorcery", oracle_text="Create an X/X green Ooze creature token, "
                                 "where X is the airspeed of a swallow.", is_sorcery=True)).modeled


def test_miming_slime_is_as_big_as_the_greatest_power():
    eng = _engine()
    _bf(eng, _creature("Bear", 2, 2))
    _bf(eng, _creature("Ogre", 5, 3))
    _cast(eng, _hand(eng, _sorcery("Miming Slime", MIMING_SLIME)))
    (ooze,) = _tokens(eng, "p1", "Ooze")
    eng.recompute_continuous_effects()
    assert (ooze.power, ooze.toughness) == (5, 5)  # RULE 608.2h: measured once, on resolution


def test_miming_slime_with_a_token_doubler_makes_two_oozes_of_the_same_size():
    eng = _engine()
    _doubler(eng)
    _cast(eng, _hand(eng, _sorcery("Miming Slime", MIMING_SLIME)))
    oozes = _tokens(eng, "p1", "Ooze")
    eng.recompute_continuous_effects()
    # RULE 614.1: the doubler doubles the creation; X was fixed once (greatest power = Mondrak's 1)
    assert len(oozes) == 2 and {(o.power, o.toughness) for o in oozes} == {(1, 1)}


def test_wurmcalling_reads_the_paid_x():
    eng = _engine()
    _cast(eng, _hand(eng, _sorcery("Wurmcalling", WURMCALLING, "{X}{G}", 1)), x=3)
    (wurm,) = _tokens(eng, "p1", "Wurm")
    eng.recompute_continuous_effects()
    assert (wurm.power, wurm.toughness) == (3, 3)


def test_phyrexian_rebirth_counts_the_creatures_destroyed():
    eng = _engine()
    for i in range(3):
        _bf(eng, _creature(f"Bear{i}"))
    _bf(eng, _creature("Theirs"), "p2")
    _cast(eng, _hand(eng, _sorcery("Phyrexian Rebirth", REBIRTH, "{4}{W}{W}", 6)), mana=8)
    (horror,) = _tokens(eng, "p1", "Phyrexian Horror")
    eng.recompute_continuous_effects()
    assert (horror.power, horror.toughness) == (4, 4)


def test_two_different_tokens_parse_as_two_creations():
    specs = match_clause("create a 3/3 colorless phyrexian wurm artifact creature token with deathtouch and a 3/3 "
                         "colorless phyrexian wurm artifact creature token with lifelink")
    assert [s.params["keywords"] for s in specs] == [["deathtouch"], ["lifelink"]]
    # a lone token with a keyword list must not be split
    assert len(match_clause("create a 1/1 white cat creature token with flying and vigilance")) == 1
    # a second half the grammar cannot read fails closed
    assert match_clause("create a 1/1 white cat creature token and a 2/2 mystery blob") is None


def test_wurmcoil_dies_into_both_tokens_and_a_doubler_doubles_each():
    eng = _engine()
    _doubler(eng)
    coil = _bf(eng, Card(id="wc", name="Wurmcoil Engine", type_line="Artifact Creature — Phyrexian Wurm",
                         is_creature=True, power=6, toughness=6, oracle_text=WURMCOIL))
    eng.rules.destroy(coil)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    wurms = _tokens(eng, "p1", "Phyrexian Wurm")
    # RULE 614.1: the doubler doubles each of the two creations
    assert len(wurms) == 4
    kinds = [(combat.has_deathtouch(w), combat.has_lifelink(w)) for w in wurms]
    assert sorted(kinds) == [(False, True)] * 2 + [(True, False)] * 2
    assert all(w.is_artifact and (w.power, w.toughness) == (3, 3) for w in wurms)


def test_flesh_carver_leaves_a_horror_as_big_as_its_last_known_power():
    eng = _engine()
    carver = _bf(eng, Card(id="fc", name="Flesh Carver", type_line="Creature — Human Wizard", is_creature=True,
                           power=2, toughness=2, oracle_text=FLESH_CARVER))
    eng.rules.destroy(carver)
    eng.resolve_until_stable()
    (horror,) = _tokens(eng, "p1", "Horror")
    eng.recompute_continuous_effects()
    assert (horror.power, horror.toughness) == (2, 2)  # RULE 608.2h / 400.7: last known information


def test_brimaz_style_token_enters_attacking_untapped_without_an_attack_trigger():
    eng = _engine()
    eng.state.current_phase = "combat"
    eng.state.current_step = "declare_attackers"
    brimaz = _bf(eng, Card(id="br", name="Brimaz", type_line="Creature — Cat Soldier", is_creature=True,
                           power=3, toughness=4, oracle_text=BRIMAZ))
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.game.effects.core import GameContext
    specs = match_clause("create a 1/1 white cat soldier creature token with vigilance that's attacking")
    build_effects(specs, brimaz)[0].apply(GameContext(eng.state, eng.rules), None)
    (cat,) = _tokens(eng, "p1", "Cat Soldier")
    assert cat.attacking and not cat.tapped and cat.attacked_this_turn is False  # RULE 508.4
    assert (cat.combat_defender or {}).get("id") == "p2"


def test_attacking_token_is_untapped_and_was_never_declared():
    specs = match_clause("create a 1/1 white cat soldier creature token with vigilance that's attacking")
    assert specs[0].params["attacking"] is True and "tapped" not in specs[0].params
    two = match_clause("create 2 4/4 white angel creature tokens with flying and vigilance that are attacking")
    assert two[0].params["count"] == 2 and two[0].params["attacking"] is True
    # the tapped form keeps tapping, the plain form never attacks
    assert match_clause("create a 1/1 white cat soldier creature token that's tapped and attacking")[0].params["tapped"]
    assert "attacking" not in match_clause("create a 1/1 white cat soldier creature token with vigilance")[0].params


def test_miming_slime_with_no_creature_makes_a_zero_zero_that_dies():
    # ruling 2018-12-07: X is 0 with no creature, and the 0/0 Ooze is put into the graveyard as a state-based action
    eng = _engine()
    _cast(eng, _hand(eng, _sorcery("Miming Slime", MIMING_SLIME)))
    eng.recompute_continuous_effects()
    assert _tokens(eng, "p1", "Ooze") == []


def test_phyrexian_rebirth_does_not_count_an_indestructible_creature():
    # ruling 2013-07-01: a creature with indestructible is not counted in X
    eng = _engine()
    _bf(eng, _creature("Bear0"))
    _bf(eng, _creature("Stone", keywords=["Indestructible"]))
    _cast(eng, _hand(eng, _sorcery("Phyrexian Rebirth", REBIRTH, "{4}{W}{W}", 6)), mana=8)
    (horror,) = _tokens(eng, "p1", "Phyrexian Horror")
    eng.recompute_continuous_effects()
    assert (horror.power, horror.toughness) == (1, 1)


# --- Role tokens (RULE 111.10j-r, 303.7, 704.5z) ---------------------------------------------------------------------

WICKED = "Create a Wicked Role token attached to target creature you control."
ROYAL = "Create a Royal Role token attached to up to one target creature you control."
MONSTER = "Create a Monster Role token attached to target creature you control."


def _roles(eng, host):
    return [o for o in eng.state.battlefield if o.is_token and o.has_subtype("Role") and o.attached_to == host.instance_id]


def test_role_clauses_model_and_pronoun_phrasings_stay_open():
    for text in (WICKED, ROYAL, MONSTER, "Create a Young Hero Role token attached to up to one other target creature you control."):
        assert parse_oracle(_sorcery("R", text)).modeled, text
    assert not parse_oracle(_sorcery("R", "Create a Wicked Role token attached to that creature.")).modeled
    assert not parse_oracle(_sorcery("R", "Create a Wicked Role token attached to target land you control.")).modeled


def test_wicked_role_is_an_aura_enchanting_the_target_and_pumps_it():
    eng = _engine()
    bear = _bf(eng, _creature("Bear"))
    _cast(eng, _hand(eng, _sorcery("Spell", WICKED)), targets=[bear])
    (role,) = _roles(eng, bear)
    eng.recompute_continuous_effects()
    assert role.name == "Wicked" and role.is_enchantment and role.has_subtype("Aura")
    assert (bear.power, bear.toughness) == (3, 3)


def test_wicked_role_with_a_doubler_makes_two_roles_of_which_one_stays():
    # RULE 614.1: the doubler doubles the creation; RULE 704.5z then keeps only the newest Role on the creature
    eng = _engine()
    _doubler(eng)
    bear = _bf(eng, _creature("Bear"))
    _cast(eng, _hand(eng, _sorcery("Spell", WICKED)), targets=[bear])
    eng.recompute_continuous_effects()
    assert len(_roles(eng, bear)) == 1
    assert (bear.power, bear.toughness) == (3, 3)


def test_a_second_role_from_the_same_player_replaces_the_first():
    eng = _engine()
    bear = _bf(eng, _creature("Bear"))
    _cast(eng, _hand(eng, _sorcery("Spell", WICKED)), targets=[bear])
    _cast(eng, _hand(eng, _sorcery("Spell2", MONSTER)), targets=[bear])
    eng.recompute_continuous_effects()
    (role,) = _roles(eng, bear)
    assert role.name == "Monster"
    assert (bear.power, bear.toughness) == (3, 3) and combat.has_trample(bear)


def test_roles_of_different_controllers_coexist_on_one_creature():
    # RULE 303.7a / 704.5z: only Roles controlled by the *same* player conflict
    eng = _engine()
    bear = _bf(eng, _creature("Bear"))
    _cast(eng, _hand(eng, _sorcery("Spell", MONSTER)), targets=[bear])
    from mtg_analyzer.services.token_database import default_token_database
    (theirs,) = eng.rules.create_token("p2", default_token_database().get_token("Monster"), 1)
    eng.rules.attach_to_target(theirs, bear, check_control=False)
    eng.resolve_until_stable()
    assert len(_roles(eng, bear)) == 2


def test_wicked_role_drains_each_opponent_when_it_goes_to_the_graveyard():
    eng = _engine()
    bear = _bf(eng, _creature("Bear"))
    _cast(eng, _hand(eng, _sorcery("Spell", WICKED)), targets=[bear])
    life = eng.state.player_by_id("p2").life
    eng.rules.destroy(bear)  # the Aura falls off (RULE 704.5m) and goes to the graveyard
    eng.resolve_until_stable()
    assert eng.state.player_by_id("p2").life == life - 1


def test_up_to_one_with_no_target_does_not_leave_a_role_behind():
    eng = _engine()
    _cast(eng, _hand(eng, _sorcery("Spell", ROYAL)), targets=[])
    assert not [o for o in eng.state.battlefield if o.is_token and o.has_subtype("Role")]


def _role_events(eng):
    events: list = []
    eng.state.subscribe(lambda e: events.append(e))
    return events


def _no_role_was_made(eng, events, p2_life):
    # RULE 303.4g: with nothing legal to enchant the Role token "isn't created": no object, no events, no Wicked drain
    assert not [o for o in eng.state.battlefield if o.has_subtype("Role")]
    assert not [e for e in events if e.type in (EventType.CREATE_TOKENS, EventType.ENTERS_BATTLEFIELD)]
    assert eng.state.player_by_id("p2").life == p2_life


def test_wicked_role_with_no_target_chosen_is_not_created_at_all():
    eng = _engine()
    events = _role_events(eng)
    life = eng.state.player_by_id("p2").life
    _cast(eng, _hand(eng, _sorcery("Spell", "Create a Wicked Role token attached to up to one target creature you control.")),
          targets=[])
    _no_role_was_made(eng, [e for e in events if e.get("is_token") or e.type == EventType.CREATE_TOKENS], life)


def test_role_is_not_created_when_the_host_has_protection_from_enchantments():
    eng = _engine()
    pro = _bf(eng, _creature("Shielded", oracle_text="Protection from enchantments"))
    eng.recompute_continuous_effects()
    events = _role_events(eng)
    life = eng.state.player_by_id("p2").life
    specs = match_clause("create a wicked role token attached to target creature you control")
    build_effects(specs, pro)[0].apply(GameContext(eng.state, eng.rules), [pro])
    eng.resolve_until_stable()
    _no_role_was_made(eng, events, life)


def test_role_attached_to_it_is_not_created_when_the_host_left_the_battlefield():
    # Cursed Courtier-style: the source is gone by the time the enters trigger resolves
    eng = _engine()
    courtier = _bf(eng, _creature("Courtier"))
    eng.rules.destroy(courtier)
    eng.resolve_until_stable()
    events = _role_events(eng)
    life = eng.state.player_by_id("p2").life
    specs = match_clause("create a wicked role token attached to it", reading=ClauseReading(self_subject=True))
    build_effects(specs, courtier)[0].apply(GameContext(eng.state, eng.rules), None)
    eng.resolve_until_stable()
    _no_role_was_made(eng, events, life)


def test_role_enters_already_attached_with_no_intermediate_unattached_object():
    eng = _engine()
    bear = _bf(eng, _creature("Bear"))
    seen: list = []
    eng.state.subscribe(lambda e: seen.append(
        next((o.attached_to for o in eng.state.battlefield if o.instance_id == e.get("instance_id")), "gone"))
        if e.type == EventType.ENTERS_BATTLEFIELD and e.get("is_token") else None)
    _cast(eng, _hand(eng, _sorcery("Spell", WICKED)), targets=[bear])
    assert seen == [bear.instance_id]  # attached at the moment its enters event fired (RULE 303.4f)


RAGE = "Target creature you control gets +2/+0 until end of turn. Create a Monster Role token attached to it."
COURTIER = "When this creature enters, create a Cursed Role token attached to it."


def test_role_attached_to_the_previous_target_pronoun():
    assert parse_oracle(_sorcery("Rage", RAGE)).modeled
    eng = _engine()
    bear = _bf(eng, _creature("Bear"))
    other = _bf(eng, _creature("Other"))
    _cast(eng, _hand(eng, _sorcery("Rage", RAGE)), targets=[bear])
    assert [r.name for r in _roles(eng, bear)] == ["Monster"] and _roles(eng, other) == []


def test_role_attached_to_it_in_an_enters_trigger_is_the_source():
    card = Card(id="cc", name="Cursed Courtier", type_line="Creature — Human Noble", is_creature=True, power=2,
                toughness=3, oracle_text=COURTIER, mana_cost_string="{1}{W}", converted_mana_cost=2)
    assert parse_oracle(card).modeled
    eng = _engine()
    bystander = _bf(eng, _creature("Bystander", 4, 4))
    obj = _hand(eng, card)
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("W", 1)
    p1.mana_pool.add("C", 1)
    eng.cast_spell(p1, obj, None)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert [r.name for r in _roles(eng, obj)] == ["Cursed"] and _roles(eng, bystander) == []
    assert (obj.power, obj.toughness) == (1, 1)  # RULE 111.10j: base power and toughness 1/1


def test_not_dead_after_all_role_is_attached_to_the_returned_creature():
    # the quoted "dies" trigger returns the creature (a new object, RULE 400.7), then the Role goes onto that returned creature
    text = ('Until end of turn, target creature you control gains "When this creature dies, return it to the battlefield '
            'tapped under its owner\'s control, then create a Wicked Role token attached to it."')
    eng = _engine()
    bear = _bf(eng, _creature("Bear"))
    spell = _hand(eng, Card(id="n", name="Not Dead After All", type_line="Instant", oracle_text=text, is_instant=True,
                            mana_cost_string="{B}", converted_mana_cost=1))
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("B", 2)
    eng.cast_spell(p1, spell, [bear])
    eng.resolve_until_stable()
    life = eng.state.player_by_id("p2").life
    eng.rules.destroy(bear)
    eng.resolve_until_stable()
    (returned,) = [o for o in eng.state.battlefield if o.name == "Bear"]
    assert returned.tapped and [r.name for r in _roles(eng, returned)] == ["Wicked"]
    assert eng.state.player_by_id("p2").life == life  # the Role stayed on the battlefield: no drain
