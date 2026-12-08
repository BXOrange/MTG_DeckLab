"""PAR-336 M2: copy a stack object, counter with a stack-item qualifier, one-turn group grants (RULE 707.10, 115.1, 611.2).

Strionic Resonator ("target triggered ability you control"), Lithoform Engine ("permanent spell"), Thousand-Year Storm
("for each other instant and sorcery spell you've cast before it this turn"), Illusionist's Bracers (hand-authored),
Siren Stormtamer / Rebuff the Wicked ("that targets ..."), Null Elemental Blast ("multicolored"), Dawn's Truce and Flare
of Fortitude (a player half beside the group grant).
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game import targeting
from mtg_analyzer.game.targeting import TargetSpec
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.models.game.game_state import StackItem
from mtg_analyzer.parser.oracle import target_frames as tf
from mtg_analyzer.parser.oracle.catalogue.subgrammars import STACK_TARGET_PHRASES
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.test_par181_targeted_stack_copy import engine, fund, original, put

CARD = {
    "Strionic Resonator": ("Artifact", "{2}, {T}: Copy target triggered ability you control. You may choose new targets for the copy."),
    "Lithoform Engine": ("Artifact", "{4}, {T}: Copy target permanent spell you control."),
    "Thousand-Year Storm": ("Enchantment", "Whenever you cast an instant or sorcery spell, copy it for each other instant and sorcery spell you've cast before it this turn. You may choose new targets for the copies."),
    "Rebuff the Wicked": ("Instant", "Counter target spell that targets a permanent you control."),
    "Null Elemental Blast": ("Instant", "Counter target multicolored spell."),
    "Siren Stormtamer": ("Creature", "{U}, Sacrifice this creature: Counter target spell or ability that targets you or a creature you control."),
    "Dawn's Truce": ("Instant", "Gift a card\nYou and permanents you control gain hexproof until end of turn. If the gift was promised, permanents you control also gain indestructible until end of turn."),
    "Flare of Fortitude": ("Instant", "Until end of turn, your life total can't change, and permanents you control gain hexproof and indestructible."),
}


def _card(name: str, **extra) -> Card:
    type_line, text = CARD[name]
    return Card(id=name, name=name, type_line=type_line, oracle_text=text, is_instant="Instant" in type_line,
                is_creature="Creature" in type_line, **extra)


def _effects(name: str) -> list:
    parsed = parse_oracle(_card(name))
    assert parsed.modeled, name
    return [e for spec in parsed.specs for e in spec.effects]


# --- the closed vocabulary --------------------------------------------------------------------------------------

def test_stack_target_phrases_map_into_the_closed_class_vocabulary():
    # RULE 115.1: every phrase of the "that targets <X>" tail names classes of `STACK_TARGET_CLASSES`, nothing else.
    for classes in STACK_TARGET_PHRASES.values():
        assert set(classes) <= set(tf.STACK_TARGET_CLASSES)


# --- cluster 3: copy a stack object ------------------------------------------------------------------------------

def test_strionic_resonator_names_only_triggered_abilities():
    (effect,) = _effects("Strionic Resonator")
    assert effect.type == "copy_target_ability" and effect.params["choose_new_targets"] is True
    frame = tf.frame_or_none("triggered_ability_you_control")
    assert frame is not None and frame.names_triggered_abilities() and not frame.names_activated_abilities()


@pytest.mark.parametrize("category,copies", [("triggered_ability", 2), ("activated_ability", 0)])
def test_strionic_resonator_copies_a_triggered_ability_but_refuses_an_activated_one(category, copies):
    # RULE 603.1 / 707.10: the copy is of a triggered ability only; an activated ability is no legal target.
    eng = engine()
    item = original(eng, kind="ability", category=category)
    source = put(eng, _card("Strionic Resonator"))
    fund(eng)
    player = eng.state.player_by_id("p1")
    if copies:
        eng.activate_ability(player, source, 0, targets=[item])
        eng.rules.resolve_top_of_stack()
        eng.rules.resolve_choice("decline")  # keep the original targets
        assert len(eng.state.stack) == copies
    else:
        with pytest.raises(ValueError):
            eng.activate_ability(player, source, 0, targets=[item])
        assert not source.tapped


def test_lithoform_engine_copies_a_permanent_spell_not_an_instant():
    # RULE 707.10 / 110.1: "permanent spell" is any spell that is not an instant or a sorcery.
    effects = _effects("Lithoform Engine")
    (copy,) = effects
    assert copy.type == "copy_spell" and copy.params["card_types"] == ["permanent"]
    eng = engine()
    creature = put(eng, Card(id="c", name="Bear", type_line="Creature — Bear", is_creature=True, power=2, toughness=2),
                   zone=Zone.STACK)
    instant = put(eng, Card(id="i", name="Bolt", type_line="Instant", is_instant=True), zone=Zone.STACK)
    for obj in (creature, instant):
        eng.state.stack.append(StackItem(kind="spell", controller_id="p1", obj=obj, effects=[], targets=[]))
    spec = TargetSpec(kind="spell_you_control", spell_filter={"card_types": ["permanent"]})
    offered = {o["instance_id"] for o in targeting.legal_targets(eng.state, "p1", spec)}
    assert offered == {creature.instance_id}


def test_thousand_year_storm_counts_only_casts_before_the_triggering_spell():
    (effect,) = _effects("Thousand-Year Storm")
    assert effect.type == "copy_spell"
    assert effect.params["count_from_trigger_event"] == "prior_instant_sorcery_casts"
    eng = engine()
    put(eng, _card("Thousand-Year Storm"))
    stamps = []
    for index in range(3):
        bolt = put(eng, Card(id=f"b{index}", name=f"Bolt {index}", type_line="Instant", is_instant=True,
                             oracle_text="Deal 1 damage to target player."), zone=Zone.HAND)
        eng.cast_spell(eng.state.player_by_id("p1"), bolt, targets=[eng.state.player_by_id("p2")])
        cast = next(e for e in eng.state.events_this_turn() if e.type == EventType.SPELL_CAST)
        stamps.append(cast.get("prior_instant_sorcery_casts"))
    # RULE 601.2: the tally is taken at each cast, so a later cast does not inflate an earlier trigger's count.
    assert stamps == [0, 1, 2]


def test_illusionist_bracers_copies_only_the_equipped_creatures_ability():
    eng = engine()
    bracers = put(eng, Card(id="br", name="Illusionist's Bracers", type_line="Artifact — Equipment",
                            oracle_text="Whenever an ability of equipped creature is activated, if it isn't a mana ability, copy that ability. You may choose new targets for the copy.\nEquip {3}"))
    pinger = Card(id="p", name="Pinger", type_line="Creature — Wizard", is_creature=True, power=1, toughness=1,
                  oracle_text="{T}: Pinger deals 1 damage to target player.")
    equipped, other = put(eng, pinger), put(eng, pinger)
    bracers.attached_to = equipped.instance_id
    player = eng.state.player_by_id("p1")
    eng.activate_ability(player, other, 0, targets=[eng.state.player_by_id("p2")])
    eng.rules.put_triggers_on_stack()
    assert [i.kind for i in eng.state.stack] == ["ability"]  # the unequipped creature's ability is not copied
    eng.state.stack.clear()
    eng.activate_ability(player, equipped, 0, targets=[eng.state.player_by_id("p2")])
    eng.rules.put_triggers_on_stack()
    assert len(eng.state.stack) == 2  # the activated ability and the Bracers trigger above it
    eng.rules.resolve_top_of_stack()  # the Bracers trigger resolves: RULE 707.10 copy of the activated ability
    if eng.state.pending_choice:
        eng.rules.resolve_choice("decline")
    assert sum(i.kind == "ability" for i in eng.state.stack) == 2


# --- cluster 4: counter with a stack-item qualifier ---------------------------------------------------------------

def _spell_item(eng, owner, name, targets, cost=""):
    obj = put(eng, Card(id=name, name=name, type_line="Instant", is_instant=True, mana_cost_string=cost),
              owner, Zone.STACK)
    item = StackItem(kind="spell", controller_id=owner, obj=obj, effects=[], targets=list(targets))
    eng.state.stack.append(item)
    return item


def test_rebuff_the_wicked_offers_only_spells_that_target_a_permanent_you_control():
    (effect,) = _effects("Rebuff the Wicked")
    assert effect.type == "counter" and effect.params["spell_filter"] == {"targets_any": ["permanent_you_control"]}
    eng = engine()
    mine = put(eng, Card(id="m", name="Mine", type_line="Creature", is_creature=True, power=1, toughness=1))
    theirs = put(eng, Card(id="t", name="Theirs", type_line="Creature", is_creature=True, power=1, toughness=1), "p2")
    hits_mine = _spell_item(eng, "p2", "Hits Mine", [mine])
    _spell_item(eng, "p2", "Hits Theirs", [theirs])
    _spell_item(eng, "p2", "Hits Player", [eng.state.player_by_id("p1")])
    counter = put(eng, _card("Rebuff the Wicked"), zone=Zone.HAND)
    (built,) = [e for e in counter.spell_effects if e.__class__.__name__ == "CounterSpellEffect"]
    offered = {o["instance_id"] for o in targeting.legal_targets(eng.state, "p1", built.target_spec, counter)}
    assert offered == {hits_mine.obj.instance_id}


def test_siren_stormtamer_counts_spells_and_abilities_that_target_you_or_your_creature():
    (effect,) = _effects("Siren Stormtamer")
    assert effect.params["spell_filter"] == {"targets_any": ["you", "creature_you_control"]}
    eng = engine()
    mine = put(eng, Card(id="m", name="Mine", type_line="Creature", is_creature=True, power=1, toughness=1))
    land = put(eng, Card(id="l", name="Forest", type_line="Land"))
    me = eng.state.player_by_id("p1")
    on_player = _spell_item(eng, "p2", "At Me", [me])
    on_creature = _spell_item(eng, "p2", "At Bear", [mine])
    _spell_item(eng, "p2", "At Land", [land])  # a land is a permanent but not a creature: not named
    ability = original(eng, owner="p2", kind="ability")
    ability.targets = [me]
    stormtamer = put(eng, _card("Siren Stormtamer"))
    (built,) = [e for a in stormtamer.activated_abilities for e in a.effects
                if e.__class__.__name__ == "CounterSpellEffect"]
    options = targeting.legal_targets(eng.state, "p1", built.target_spec, stormtamer)
    assert {o.get("instance_id") for o in options if "instance_id" in o} == {on_player.obj.instance_id, on_creature.obj.instance_id}
    assert {o.get("stack_id") for o in options if "stack_id" in o} == {ability.stack_id}


def test_null_elemental_blast_counters_only_a_multicolored_spell():
    (effect,) = _effects("Null Elemental Blast")
    assert effect.params["spell_filter"] == {"multicolored": True}
    eng = engine()
    gold = _spell_item(eng, "p2", "Gold", [], cost="{W}{U}")
    _spell_item(eng, "p2", "Mono", [], cost="{W}")
    _spell_item(eng, "p2", "Colorless", [])
    blast = put(eng, _card("Null Elemental Blast"), zone=Zone.HAND)
    (built,) = [e for e in blast.spell_effects if e.__class__.__name__ == "CounterSpellEffect"]
    offered = {o["instance_id"] for o in targeting.legal_targets(eng.state, "p1", built.target_spec, blast)}
    assert offered == {gold.obj.instance_id}


# --- cluster 5: one-turn group grants with a player half ---------------------------------------------------------------

def test_dawn_s_truce_grants_the_player_hexproof_beside_the_permanents():
    effects = _effects("Dawn's Truce")
    assert [e.type for e in effects] == ["pump", "grant_player_hexproof_until_eot", "pump"]
    assert effects[0].params["keywords"] == ["hexproof"] and effects[2].params["keywords"] == ["indestructible"]


def test_flare_of_fortitude_locks_the_life_total_for_the_turn_only():
    effects = _effects("Flare of Fortitude")
    assert [e.type for e in effects] == ["lock_player_life_until_eot", "pump"]
    eng = engine()
    flare = put(eng, _card("Flare of Fortitude"), zone=Zone.HAND)
    player = eng.state.player_by_id("p1")
    eng.cast_spell(player, flare)
    eng.resolve_until_stable()
    life = player.life
    eng.rules.lose_life(player, 3)
    eng.rules.gain_life(player, 3)
    assert player.life == life  # RULE 119.6: neither change happens while the lock stands
    eng._step_cleanup()  # RULE 514.2: "until end of turn" ends; the lock does not survive into the next turn
    assert not any(getattr(e, "player_life_locked", False) for e in player.player_effects)
    eng.rules.lose_life(player, 3)
    assert player.life == life - 3
