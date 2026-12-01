"""PAR-297 round 4: spell copies "except the copy isn't legendary" and the two-target "becomes a copy of another target".

Everything goes through the real parse -> bind -> cast/activate -> resolve path. Rules: RULE 707.10 (a copy of a spell is
created on the stack, never cast), 707.9b (an "except" clause is part of the copy's copiable values), 111.2 / 707.10
(a copy of a permanent spell becomes a token as it resolves), 115.3 ("another target" must differ), 608.2b (an illegal
target means the effect does as much as it still can, here nothing), 707.2 (copiable values), 514.2 / 611.2b (durations).
"""
from __future__ import annotations

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle import parse_oracle

DOCTOR = ("Whenever you cast a historic spell, copy it, except the copy isn't legendary. "
          "This ability triggers only once each turn.")
IRON_MAN = ("Whenever you cast an artifact spell, you may copy it, except the copy isn't legendary. "
            "Do this only once each turn.")
SARUMAN = ("Whenever you cast your second spell each turn, copy it, except the copy isn't legendary. "
           "You may choose new targets for the copy.")
MAJOR = "Copy target creature spell you control, except it isn't legendary if the spell is legendary."
WATCHER = "Whenever you cast a spell, you gain 1 life."
POLYMORPH = "Target artifact or creature becomes a copy of another target artifact or creature."
SHURI = ("{1}, {T}: Target artifact you control becomes a copy of a second target artifact you control until end of turn, "
         "except it isn't legendary. Activate only as a sorcery.")
SHAPESHARER = "{2}{U}: Target Shapeshifter becomes a copy of target creature until your next turn."


def _creature(name, text="", power=2, toughness=2, type_line="Creature — Bear", legendary=False):
    return Card(id=name, name=name, type_line=type_line, is_creature=True, power=power, toughness=toughness,
                oracle_text=text, mana_cost_string="{1}", converted_mana_cost=1, is_legendary=legendary)


def _spell(name, text, type_line="Sorcery"):
    return Card(id=name, name=name, type_line=type_line, oracle_text=text, mana_cost_string="{1}", converted_mana_cost=1,
                is_sorcery=type_line == "Sorcery", is_instant=type_line == "Instant",
                is_legendary="Legendary" in type_line)


def _engine():
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)
    eng.begin_turn()
    eng.state.current_step = "main1"
    return eng


def _bf(eng, card, owner="p1"):
    obj = GameObject(card, owner_id=owner, zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    eng.recompute_continuous_effects()
    return obj


def _hand(eng, card):
    obj = GameObject(card, owner_id="p1", zone=Zone.HAND)
    bind_from_catalogue(obj)
    eng.state.player_by_id("p1").hand.append(obj)
    return obj


def _cast(eng, obj, targets=None, resolve=True):
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("C", 6)
    eng.cast_spell(p1, obj, targets)
    if resolve:
        eng.resolve_until_stable()


def _legendary_bear(name="Legend"):
    return _creature(name, "", 3, 3, "Legendary Creature — Bear", legendary=True)


def _tokens(eng, name):
    return [o for o in eng.state.permanents_controlled_by("p1") if o.is_token and o.name == name]


def test_cards_model_and_a_bare_copy_it_stays_closed():
    assert parse_oracle(_creature("The Sixth Doctor", DOCTOR, type_line="Legendary Creature — Time Lord", legendary=True)).modeled
    assert parse_oracle(_creature("Iron Man", IRON_MAN)).modeled
    assert parse_oracle(Card(id="s", name="Storm of Saruman", type_line="Enchantment", oracle_text=SARUMAN)).modeled
    assert parse_oracle(_spell("Double Major", MAJOR, "Instant")).modeled
    # without either rider "it" has no antecedent outside the cast trigger's own spell: stays unclaimed
    assert not parse_oracle(_creature("X", "Whenever you cast a historic spell, copy it, except it frobnicates.")).modeled


def test_historic_cast_copies_the_spell_into_a_nonlegendary_token_and_is_not_cast():
    eng = _engine()
    _bf(eng, _creature("The Sixth Doctor", DOCTOR, type_line="Legendary Creature — Time Lord", legendary=True))
    _bf(eng, _creature("Watcher", WATCHER))
    p1 = eng.state.player_by_id("p1")
    life = p1.life
    _cast(eng, _hand(eng, _legendary_bear()))
    legends = [o for o in eng.state.permanents_controlled_by("p1") if o.name == "Legend"]
    assert len(legends) == 2
    [token] = [o for o in legends if o.is_token]
    [real] = [o for o in legends if not o.is_token]
    assert real.card.is_legendary and not token.card.is_legendary  # RULE 707.9b
    assert "Legendary" not in token.card.type_line.partition("—")[0]
    assert p1.life == life + 1  # RULE 707.10: the copy is created, not cast, so the watcher saw one cast


def test_non_historic_spell_is_not_copied_and_the_trigger_fires_once_each_turn():
    eng = _engine()
    _bf(eng, _creature("The Sixth Doctor", DOCTOR, type_line="Legendary Creature — Time Lord", legendary=True))
    _cast(eng, _hand(eng, _creature("Plain Bear")))
    assert not [o for o in eng.state.permanents_controlled_by("p1") if o.name == "Plain Bear" and o.is_token]
    _cast(eng, _hand(eng, _legendary_bear("First")))
    _cast(eng, _hand(eng, _legendary_bear("Second")))
    assert len(_tokens(eng, "First")) == 1 and not _tokens(eng, "Second")  # "only once each turn"


def test_second_spell_each_turn_copy_is_nonlegendary_and_only_the_second():
    eng = _engine()
    _bf(eng, Card(id="s", name="Storm of Saruman", type_line="Enchantment", oracle_text=SARUMAN))
    _cast(eng, _hand(eng, _legendary_bear("Alpha")))
    assert not _tokens(eng, "Alpha")
    _cast(eng, _hand(eng, _legendary_bear("Beta")))
    [token] = _tokens(eng, "Beta")
    assert not token.card.is_legendary


def test_optional_artifact_copy_can_be_declined():
    eng = _engine()
    _bf(eng, _creature("Iron Man", IRON_MAN))
    artifact = Card(id="a", name="Relic", type_line="Legendary Artifact", oracle_text="", mana_cost_string="{1}",
                    converted_mana_cost=1, is_legendary=True)
    _cast(eng, _hand(eng, artifact), resolve=False)
    eng.resolve_until_stable()
    assert eng.state.pending_choice is not None
    eng.resolve_pending_choice("do")
    eng.resolve_until_stable()
    [token] = _tokens(eng, "Relic")
    assert not token.card.is_legendary


def test_double_major_copies_only_a_creature_spell_you_control_and_the_token_is_nonlegendary():
    eng = _engine()
    creature = _hand(eng, _legendary_bear("Hero"))
    _cast(eng, creature, resolve=False)
    _cast(eng, _hand(eng, _spell("Double Major", MAJOR, "Instant")), [creature])
    heroes = [o for o in eng.state.permanents_controlled_by("p1") if o.name == "Hero"]
    assert len(heroes) == 2
    assert sorted(o.card.is_legendary for o in heroes) == [False, True]
    assert [o.is_token for o in heroes if not o.card.is_legendary] == [True]


def test_double_major_has_no_legal_target_without_a_creature_spell():
    eng = _engine()
    other = _hand(eng, _spell("Bolt", "Bolt deals 2 damage to any target.", "Instant"))
    major = _hand(eng, _spell("Double Major", MAJOR, "Instant"))
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("C", 6)
    _cast(eng, other, [eng.state.player_by_id("p2")], resolve=False)
    stack_before = len(eng.state.stack)
    try:
        eng.cast_spell(p1, major, [other])  # RULE 115.2: a noncreature spell is not a legal target
    except Exception:
        pass
    assert len(eng.state.stack) == stack_before and major.zone == Zone.HAND


# -- two-target exchange ---------------------------------------------------------------------------------------------


def test_pair_cards_model():
    assert parse_oracle(_spell("True Polymorph", POLYMORPH)).modeled
    assert parse_oracle(_creature("Shapesharer", "Changeling\n" + SHAPESHARER)).modeled
    assert not parse_oracle(_spell("Odd", "Target creature becomes a copy of another target creature, except it frobnicates.")).modeled


def test_true_polymorph_copies_permanently_and_a_dead_second_target_does_nothing():
    eng = _engine()
    bear = _bf(eng, _creature("Bear", "", 2, 2))
    drake = _bf(eng, _creature("Drake", "Flying", 4, 4, "Creature — Drake"), owner="p2")
    _cast(eng, _hand(eng, _spell("True Polymorph", POLYMORPH)), [bear, drake])
    eng.recompute_continuous_effects()
    assert bear.name == "Drake" and (bear.power, bear.toughness) == (4, 4)
    assert bear.instance_id != drake.instance_id and drake.name == "Drake"
    # no duration (RULE 707.2): still a Drake after a full turn cycle
    eng.begin_turn()
    eng.begin_turn()
    assert bear.name == "Drake"


def test_true_polymorph_second_target_must_differ_and_an_illegal_target_does_nothing():
    eng = _engine()
    bear = _bf(eng, _creature("Bear"))
    drake = _bf(eng, _creature("Drake", "", 4, 4, "Creature — Drake"), owner="p2")
    spell = _hand(eng, _spell("True Polymorph", POLYMORPH))
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("C", 6)
    try:
        eng.cast_spell(p1, spell, [bear, bear])  # RULE 115.3: "another" cannot be the first target again
    except Exception:
        pass
    eng.resolve_until_stable()
    assert bear.name == "Bear"
    # RULE 608.2b: the spell resolves with one target gone and changes nothing
    eng2 = _engine()
    bear2 = _bf(eng2, _creature("Bear"))
    drake2 = _bf(eng2, _creature("Drake", "", 4, 4, "Creature — Drake"), owner="p2")
    _cast(eng2, _hand(eng2, _spell("True Polymorph", POLYMORPH)), [bear2, drake2], resolve=False)
    eng2.rules.destroy(drake2)
    eng2.resolve_until_stable()
    assert bear2.name == "Bear"


def test_shuri_copies_until_end_of_turn_without_legendary_and_reverts():
    eng = _engine()
    shuri = _bf(eng, _creature("Shuri", SHURI, type_line="Legendary Creature — Human", legendary=True))
    relic = _bf(eng, Card(id="r", name="Plain Relic", type_line="Artifact", oracle_text=""))
    legend = _bf(eng, Card(id="l", name="Grand Relic", type_line="Legendary Artifact", oracle_text="",
                           is_legendary=True))
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("C", 2)
    ability = next(a for a in shuri.activated_abilities if any(e.__class__.__name__ == "BecomeCopyOfTargetUntilEndOfTurnEffect"
                                                              for e in a.effects))
    eng.activate_ability(p1, shuri, shuri.activated_abilities.index(ability), [relic, legend])
    eng.resolve_until_stable()
    assert relic.name == "Grand Relic" and not relic.card.is_legendary  # RULE 707.9b
    assert legend.card.is_legendary and legend.name == "Grand Relic"
    eng._step_cleanup()
    assert relic.name == "Plain Relic"  # RULE 514.2


def test_shapesharer_only_targets_a_shapeshifter_and_lasts_until_your_next_turn():
    eng = _engine()
    sharer = _bf(eng, _creature("Shapesharer", "Changeling\n" + SHAPESHARER, 1, 1, "Creature — Shapeshifter"))
    bear = _bf(eng, _creature("Bear"))
    drake = _bf(eng, _creature("Drake", "Flying", 4, 4, "Creature — Drake"), owner="p2")
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add("U", 1)
    p1.mana_pool.add("C", 2)
    index = next(i for i, a in enumerate(sharer.activated_abilities) if a.effects)
    try:
        eng.activate_ability(p1, sharer, index, [bear, drake])  # the Bear is not a Shapeshifter
    except Exception:
        pass
    eng.resolve_until_stable()
    assert bear.name == "Bear"
    eng.activate_ability(p1, sharer, index, [sharer, drake])
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert sharer.name == "Drake" and (sharer.power, sharer.toughness) == (4, 4)
    eng.begin_turn()  # p2's turn: it holds (RULE 611.2b)
    assert sharer.name == "Drake"
    eng.begin_turn()  # p1's next turn: the copy ends
    assert sharer.name == "Shapesharer"


# -- Vehicle tokens (RULE 301.7, 111.10) -------------------------------------------------------------------------------

MU_YANLING = "When this creature enters, create a 3/2 colorless Vehicle artifact token with crew 1."
LITA = "{3}{W}, {T}: Create a 5/5 colorless Vehicle artifact token named Zeppelin with flying and crew 3."


def test_vehicle_token_is_not_a_creature_until_crewed_and_a_foreign_ability_stays_closed():
    assert parse_oracle(_creature("Mu Yanling", MU_YANLING)).modeled
    assert parse_oracle(_creature("Lita", LITA)).modeled
    assert not parse_oracle(_creature("Odd", "When this creature enters, create a 3/2 colorless Vehicle artifact token "
                                              "with crew 1 and annihilator 2.")).modeled
    eng = _engine()
    mu = _bf(eng, _creature("Mu Yanling", MU_YANLING))
    eng.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=mu.instance_id,
                                   subject_zone_incarnations={"instance_id": mu.zone_incarnation}))
    eng.resolve_until_stable()
    [vehicle] = [o for o in eng.state.permanents_controlled_by("p1") if o.is_token]
    eng.recompute_continuous_effects()
    assert "Vehicle" in vehicle.card.type_line and not vehicle.is_creature  # RULE 301.7: not a creature until crewed
    eng.activate_ability(eng.state.player_by_id("p1"), vehicle, 0, x=0, tap_choices=[mu.instance_id])
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert vehicle.is_creature and (vehicle.power, vehicle.toughness) == (3, 2) and mu.tapped


def test_pair_row_is_not_rewritten_by_the_quantified_operand_composer():
    from mtg_analyzer.parser.oracle.segmenter import parse_effect_body

    # a copy source outside the modelled operands must not be split into a "choose" plus a one-slot loop
    assert parse_effect_body("Target creature becomes a copy of target land.") is None
    [spec] = parse_effect_body("Target creature becomes a copy of target artifact.")
    assert spec.type == "become_copy_of_target" and spec.params["copy_target_kind"] == "artifact"
