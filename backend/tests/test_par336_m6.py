"""PAR-336 M6: the "drawn this turn" / double-power / search-trigger parser rows, per-opponent life loss, Ugin's
"one or more colors" wipe, the escape gate and the two authored ferocious cards."""

from __future__ import annotations

from mtg_analyzer.game import static_conditions
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.card_registry.core import specs_for
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle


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


def _specs_of(card):
    return specs_for(card) or parse_oracle(card).specs


def _specs(name, type_line, text):
    return _specs_of(Card(id=name, name=name, type_line=type_line, oracle_text=text,
                          is_instant="Instant" in type_line, is_sorcery="Sorcery" in type_line))


def _cast(eng, name, text, targets, cost="{1}{R}", mana="RR"):
    """Cast an instant for real (so the spell's own `previous_targets` chain runs) and let it resolve."""
    card = Card(id=name, name=name, type_line="Instant", oracle_text=text, is_instant=True, mana_cost_string=cost,
                converted_mana_cost=2)
    spell = GameObject(card, owner_id="p1", zone=Zone.HAND)
    spell.controller_id = "p1"
    bind_from_catalogue(spell)
    p1 = eng.state.player_by_id("p1")
    p1.add_to_zone(spell, Zone.HAND)
    for color in mana:
        p1.mana_pool.add(color, 1)
    eng.cast_spell(p1, spell, targets=targets)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    return spell


def _resolve(eng, name, type_line, text, targets=None):
    """Apply an untargeted spell's effects as it resolves (the spell object sits on the stack)."""
    card = Card(id=name, name=name, type_line=type_line, oracle_text=text, is_sorcery=True)
    spell = GameObject(card, owner_id="p1", zone=Zone.STACK)
    spell.controller_id = "p1"
    (spec,) = [s for s in _specs_of(card) if s.ability_kind == "spell_effect"]
    eng.rules._apply_effect_specs([e.to_dict() for e in spec.effects], spell, targets)
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    return spell


def _enter(eng, obj):
    eng.state.fire_event(GameEvent(
        EventType.ENTERS_BATTLEFIELD, instance_id=obj.instance_id, controller_id=obj.controller_id,
        object_types=sorted(obj.type_words), is_token=False))


def _library(eng, pid, n):
    player = eng.state.player_by_id(pid)
    for i in range(n):
        player.add_to_zone(GameObject(Card(id=f"l{pid}{i}", name=f"L{pid}{i}", type_line="Land"), owner_id=pid,
                                      zone=Zone.LIBRARY), Zone.LIBRARY)


LEGION = "Until end of turn, double target creature's power and it gains first strike."


def test_legion_leadership_doubles_power_and_grants_first_strike_to_the_same_creature():
    eng = _engine()
    bear = _battlefield(eng, "Bear", "Creature — Bear", "", is_creature=True, power=3, toughness=2)
    _cast(eng, "Legion Leadership", LEGION, [bear])
    assert (bear.power, bear.toughness) == (6, 2)  # RULE 701.10: toughness untouched
    assert "first_strike" in bear.temp_keywords  # RULE 702.7: granted until end of turn
    (spec,) = _specs("Legion Leadership", "Instant", LEGION)
    (pump,) = spec.effects
    assert pump.params["keywords"] == ["first_strike"] and pump.params["self_multiplier"] == 2


TEMUR = ("Target creature gains double strike until end of turn.\nFerocious — That creature also gains trample until "
         "end of turn if you control a creature with power 4 or greater.")


def test_temur_battle_rage_grants_trample_only_with_a_four_power_creature():
    for big, trample in ((False, False), (True, True)):
        eng = _engine()
        bear = _battlefield(eng, "Bear", "Creature — Bear", "", is_creature=True, power=2, toughness=2)
        if big:
            _battlefield(eng, "Ogre", "Creature — Ogre", "", is_creature=True, power=4, toughness=4)
        _cast(eng, "Temur Battle Rage", TEMUR, [bear])
        assert "double_strike" in bear.temp_keywords
        assert ("trample" in bear.temp_keywords) is trample  # RULE 608.2c: checked as the spell resolves


GARRUK = "Destroy all creatures you don't control and all planeswalkers you don't control."


def test_in_garruks_wake_destroys_only_what_you_dont_control():
    eng = _engine()
    mine = _battlefield(eng, "Mine", "Creature — Bear", "", is_creature=True, power=2, toughness=2)
    theirs = _battlefield(eng, "Theirs", "Creature — Bear", "", controller="p2", is_creature=True, power=2, toughness=2)
    walker = _battlefield(eng, "Walker", "Legendary Planeswalker — X", "", controller="p2")
    land = _battlefield(eng, "Forest", "Basic Land — Forest", "", controller="p2", is_land=True)
    _resolve(eng, "In Garruk's Wake", "Sorcery", GARRUK)
    on_field = {o.name for o in eng.state.battlefield}
    assert "Mine" in on_field and "Forest" in on_field
    assert "Theirs" not in on_field and "Walker" not in on_field
    del mine, theirs, walker, land


FISTS = ("Draw a card. Until end of turn, target creature gains trample and gets +1/+0 for each card you've drawn this "
         "turn.")


def test_fists_of_flame_scales_with_cards_drawn_this_turn():
    eng = _engine()
    _library(eng, "p1", 5)
    bear = _battlefield(eng, "Bear", "Creature — Bear", "", is_creature=True, power=2, toughness=2)
    eng.state.fire_event(GameEvent(EventType.DRAW, player_id="p1", count=2, instance_ids=[]))  # two draws earlier
    _cast(eng, "Fists of Flame", FISTS, [bear])  # the spell's own draw makes three
    assert (bear.power, bear.toughness) == (5, 2)
    assert "trample" in bear.temp_keywords


PROFT = ("When Proft's Eidetic Memory enters, draw a card.\nYou have no maximum hand size.\nAt the beginning of combat "
         "on your turn, if you've drawn more than one card this turn, put X +1/+1 counters on target creature you "
         "control, where X is the number of cards you've drawn this turn minus one.")


def test_proft_gates_on_a_second_draw_and_counts_the_draws_minus_one():
    specs = _specs("Proft's Eidetic Memory", "Legendary Enchantment", PROFT)
    (trig,) = [s for s in specs if s.ability_kind == "triggered" and s.trigger.get("event") != EventType.ENTERS_BATTLEFIELD]
    cond = trig.trigger.get("active_if") or trig.trigger.get("condition") or {}
    assert "drawn_cards_at_least" in repr(trig.trigger) and 2 in (cond.get("amount"), *[
        v for v in trig.trigger.values() if isinstance(v, dict) and v.get("amount") == 2 and 2])
    (bind,) = trig.effects
    assert bind.params["amount"] == {"kind": "count_selector", "selector": "cards_drawn_this_turn", "minus": 1,
                                     "minimum": 0}
    eng = _engine()
    src = _battlefield(eng, "Proft", "Legendary Enchantment", "")
    gate = {"kind": "drawn_cards_at_least", "amount": 2}
    eng.state.fire_event(GameEvent(EventType.DRAW, player_id="p1", count=1, instance_ids=[]))
    assert not static_conditions.condition_holds(gate, eng.state, src, "p1")
    eng.state.fire_event(GameEvent(EventType.DRAW, player_id="p1", count=1, instance_ids=[]))
    assert static_conditions.condition_holds(gate, eng.state, src, "p1")


WOUND = ("At the beginning of each end step, each opponent loses life equal to the life they lost this turn.")


def test_wound_reflection_doubles_each_opponents_own_loss():
    eng = _engine()
    p1, p2 = eng.state.player_by_id("p1"), eng.state.player_by_id("p2")
    for pid, amount in (("p1", 5), ("p2", 4)):  # the controller's own loss is never repeated on them
        eng.state.fire_event(GameEvent(EventType.LIFE_LOST, player_id=pid, amount=amount))
    p1.life -= 5
    p2.life -= 4
    (trig,) = [s for s in _specs("Wound Reflection", "Enchantment", WOUND) if s.ability_kind == "triggered"]
    eng.rules._apply_effect_specs([e.to_dict() for e in trig.effects],
                                  _battlefield(eng, "Wound Reflection", "Enchantment", WOUND))
    eng.resolve_until_stable()
    assert p2.life == 12 and p1.life == 15  # the opponent loses the 4 again; the controller loses nothing


def test_bitterbloom_bearer_upkeep_loses_a_life_and_makes_a_faerie():
    eng = _engine()
    text = ("Flash\nFlying\nAt the beginning of your upkeep, you lose 1 life and create a 1/1 blue and black Faerie "
            "creature token with flying.")
    bearer = _battlefield(eng, "Bitterbloom Bearer", "Creature — Faerie Rogue", text, is_creature=True, power=1,
                          toughness=1)
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep", player_id="p1", controller_id="p1"))
    eng.resolve_until_stable()
    faeries = [o for o in eng.state.battlefield if o.name == "Faerie"]
    assert len(faeries) == 1 and set(faeries[0].colors) == {"U", "B"}
    assert eng.state.player_by_id("p1").life == 19
    del bearer


WAN = ("Flash\nFlying\nVigilance\nWhen Wan Shi Tong, Librarian enters, put X +1/+1 counters on it. Then draw half X "
       "cards, rounded down.\nWhenever an opponent searches their library, put a +1/+1 counter on Wan Shi Tong and "
       "draw a card.")


def test_wan_shi_tong_draws_half_x_rounded_down_and_grows_when_an_opponent_searches():
    specs = _specs("Wan Shi Tong, Librarian", "Legendary Creature — Bird Spirit", WAN)
    trig = [s for s in specs if s.ability_kind == "triggered"]
    assert trig[0].effects[1].params["count"] == {"kind": "x_paid", "divide": 2}
    assert trig[1].trigger["event"] == EventType.LIBRARY_SEARCHED
    assert trig[1].trigger["condition"]["scope"] == "not_you"
    eng = _engine()
    _library(eng, "p1", 6)
    wan = _battlefield(eng, "Wan Shi Tong, Librarian", "Legendary Creature — Bird Spirit", WAN, is_creature=True,
                       power=1, toughness=1)
    wan.x_paid = 5
    p1 = eng.state.player_by_id("p1")
    _enter(eng, wan)
    eng.resolve_until_stable()
    assert len(p1.hand) == 2  # half of 5, rounded down
    eng.state.fire_event(GameEvent(EventType.LIBRARY_SEARCHED, player_id="p2"))
    eng.resolve_until_stable()
    assert len(p1.hand) == 3
    eng.state.fire_event(GameEvent(EventType.LIBRARY_SEARCHED, player_id="p1"))  # your own search never triggers it
    eng.resolve_until_stable()
    assert len(p1.hand) == 3


UGIN_X = "−X: Exile each permanent with mana value X or less that's one or more colors."


def test_ugin_the_spirit_dragon_exiles_only_coloured_permanents_up_to_x():
    text = "+2: Ugin deals 3 damage to any target.\n" + UGIN_X
    (activated,) = [s for s in _specs("Ugin, the Spirit Dragon", "Legendary Planeswalker — Ugin", text)
                    if s.ability_kind == "activated" and s.effects[0].type == "exile"]
    assert activated.effects[0].params == {
        "group": {"zone": "battlefield", "of": "any", "filter": {"color_any": ["W", "U", "B", "R", "G"]}},
        "filter": {"max_mana_value": "x"}}
    eng = _engine()
    red2 = _battlefield(eng, "Red Two", "Creature — Goblin", "", is_creature=True, power=1, toughness=1,
                        mana_cost_string="{1}{R}", converted_mana_cost=2)
    red5 = _battlefield(eng, "Red Five", "Creature — Dragon", "", controller="p2", is_creature=True, power=5,
                        toughness=5, mana_cost_string="{3}{R}{R}", converted_mana_cost=5)
    rock = _battlefield(eng, "Rock", "Artifact", "", mana_cost_string="{1}", converted_mana_cost=1)
    eng.rules._apply_effect_specs([activated.effects[0].to_dict() | {"params": {
        **activated.effects[0].params, "filter": {"max_mana_value": 3}}}],
        _battlefield(eng, "Ugin", "Legendary Planeswalker — Ugin", ""))
    eng.resolve_until_stable()
    on_field = {o.name for o in eng.state.battlefield}
    assert "Red Two" not in on_field  # coloured, mana value 2 <= 3
    assert "Red Five" in on_field and "Rock" in on_field  # too expensive / colourless
    del red2, red5, rock


def test_ugin_the_ineffable_destroys_any_coloured_permanent():
    (spec,) = [s for s in _specs("Ugin, the Ineffable", "Legendary Planeswalker — Ugin",
                                 "−3: Destroy target permanent that's one or more colors.")
               if s.ability_kind == "activated" and s.effects[0].type == "destroy"]  # MEC-184 added the +1
    assert spec.effects[0].type == "destroy"
    assert spec.effects[0].params["colors"] == ["W", "U", "B", "R", "G"]


def test_escape_gate_sacrifices_unless_the_permanent_escaped():
    text = "When Uro enters, sacrifice it unless it escaped."
    (spec,) = [s for s in _specs("Uro, Titan of Nature's Wrath", "Legendary Creature — Elder Giant", text)
               if s.ability_kind == "triggered"]
    (sac,) = spec.effects
    assert sac.type == "sacrifice_self"
    cond = sac.condition
    assert cond == {"kind": "not", "condition": {"kind": "flag", "flag": "cast_via_escape"}}
    eng = _engine()
    src = _battlefield(eng, "Uro", "Legendary Creature — Elder Giant", "", is_creature=True, power=6, toughness=6)
    assert static_conditions.condition_holds(cond, eng.state, src, "p1")  # not escaped: sacrifice
    src.cast_via_escape = True
    assert not static_conditions.condition_holds(cond, eng.state, src, "p1")


JIN = ("Whenever an opponent casts an artifact, instant, or sorcery spell, counter that spell. This ability triggers "
       "only once each turn.")


def test_jin_gitaxias_counter_trigger_is_limited_to_once_each_turn():
    (spec,) = [s for s in _specs("Jin-Gitaxias, Progress Tyrant", "Legendary Creature — Phyrexian Praetor", JIN)
               if s.ability_kind == "triggered"]
    assert spec.trigger["event"] == "SPELL_CAST" and spec.trigger.get("limit") is True
    assert [e.type for e in spec.effects] == ["counter"]


def test_brass_tunnel_grinder_pays_discards_then_draws_one_more_card():
    text = "When Brass's Tunnel-Grinder enters, discard any number of cards, then draw that many cards plus one."
    result = parse_oracle(Card(id="b", name="Brass's Tunnel-Grinder", type_line="Legendary Artifact",
                               oracle_text=text))
    (spec,) = [s for s in result.specs if s.ability_kind == "triggered"]
    (payment,) = spec.effects
    assert payment.type == "amount_payment"
    assert payment.params["effects"] == [{"type": "draw", "params": {"count": "$paid"}},
                                         {"type": "draw", "params": {"count": 1}}]


def _brass_choice(eng):
    p1 = eng.state.player_by_id("p1")
    for i in range(3):
        p1.add_to_zone(GameObject(Card(id=f"h{i}", name=f"H{i}", type_line="Land"), owner_id="p1", zone=Zone.HAND),
                       Zone.HAND)
    text = "When Brass's Tunnel-Grinder enters, discard any number of cards, then draw that many cards plus one."
    _enter(eng, _battlefield(eng, "Brass's Tunnel-Grinder", "Legendary Artifact", text))
    eng.resolve_until_stable()
    return p1


def test_brass_tunnel_grinder_discarding_two_draws_three():
    eng = _engine()
    _library(eng, "p1", 8)
    p1 = _brass_choice(eng)
    eng.rules.resolve_choice("pay_x:2")
    while eng.state.pending_choice is not None and eng.state.pending_choice.get("kind") != "amount_payment":
        choice = eng.state.pending_choice
        eng.rules.resolve_choice(str(choice["options"][0]["id"]) if choice.get("options") else None)
    eng.resolve_until_stable()
    assert len(p1.hand) == 1 + 3  # 3 - 2 discarded + (2 + 1) drawn


def test_brass_tunnel_grinder_discarding_nothing_still_draws_one():
    eng = _engine()
    _library(eng, "p1", 8)
    p1 = _brass_choice(eng)
    eng.rules.resolve_choice("decline")
    eng.resolve_until_stable()
    assert len(p1.hand) == 3 + 1  # RULE 608.2d: 0 + 1
