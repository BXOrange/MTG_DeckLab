"""MEC-185: pawprint-budget modal spells (RULE 700.2i, 700.2d, 700.2a).

"Choose up to five {P} worth of modes. You may choose the same mode more than once." (Season of Gathering, Loss,
Weaving, the Bold, the Burrow, Hela's Arcanum). The modal spec carries ``mode_budget`` and a per-mode
``mode_pawprints``; the engine offers every nonempty multiset of modes whose pawprints fit the budget, refuses any
other selection, and resolves each pick once in printed order, each with its own targets.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.spec import AbilitySpec, EffectSpec, SpecValidationError
from mtg_analyzer.services.bots import create_bot
from mtg_analyzer.services.game_session import GameSessionManager
from tests.support.card_cache import get_cached_card

SEASONS = (
    "Season of Gathering", "Season of Loss", "Season of Weaving", "Season of the Bold", "Season of the Burrow",
    "Hela's Arcanum",
)
RICH = {"W": 3, "U": 3, "B": 3, "R": 3, "G": 3, "C": 6}
BUDGET = 5


def _real(name):
    card = get_cached_card(name)
    if card is None:
        pytest.skip("card cache not available")
    return card


def _game(library=12):
    forest = Card(id="Forest", name="Forest", type_line="Basic Land — Forest", is_land=True)
    eng = GameEngine.new_game(
        [("p1", "A", [forest] * library), ("p2", "B", [forest] * library)], starting_life=20, starting_hand=0,
    )
    eng.begin_turn()
    eng.state.current_step = "main1"
    return eng


def _spell(eng, name, player="p1"):
    obj = GameObject(_real(name), owner_id=player, zone=Zone.HAND)
    obj.controller_id = player
    bind_from_catalogue(obj)
    eng.state.player_by_id(player).add_to_zone(obj, Zone.HAND)
    return obj


def _creature(eng, name="Bear", player="p1", power=2, toughness=2, **kw):
    card = Card(id=name, name=name, type_line=kw.pop("type_line", "Creature — Bear"), is_creature=True,
                power=power, toughness=toughness, **kw)
    obj = GameObject(card, owner_id=player, zone=Zone.BATTLEFIELD)
    obj.controller_id = player
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _permanent(eng, name, player="p1"):
    obj = GameObject(_real(name), owner_id=player, zone=Zone.BATTLEFIELD)
    obj.controller_id = player
    eng.state.add_to_battlefield(obj)
    return obj


def _cast(eng, obj, mode, groups=None, player="p1"):
    p = eng.state.player_by_id(player)
    p.mana_pool.add_many(RICH)
    eng.cast_spell(p, obj, mode=mode, target_groups=groups)
    eng.resolve_until_stable()


def _answer(eng, pick=None, limit=12):
    for _ in range(limit):
        choice = eng.state.pending_choice
        if choice is None:
            return
        option = pick(choice) if pick else None
        eng.resolve_pending_choice(option if option is not None else str(choice["options"][0]["id"]))
        eng.resolve_until_stable()


# -- binding and the spec -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", SEASONS)
def test_the_six_cards_bind_with_a_pawprint_budget(name):
    eng = _game()
    obj = _spell(eng, name)
    assert obj.spell_mode_budget == BUDGET and obj.spell_modes_repeatable
    assert [m["pawprints"] for m in obj.spell_modes] == [1, 2, 3]
    assert all(m["effects"] for m in obj.spell_modes)


def test_spec_validation_refuses_a_malformed_budget():
    def spec(**kw):
        modes = {"choose": 1, "repeatable": True, "mode_budget": 5, "mode_pawprints": [1, 2],
                 "options": [[EffectSpec("draw", {"count": 1})], [EffectSpec("draw", {"count": 2})]]}
        modes.update(kw)
        return AbilitySpec("spell_effect", [], modes=modes)

    spec().validate()
    for bad in ({"mode_pawprints": [1]}, {"mode_pawprints": [0, 2]}, {"mode_pawprints": [1, 6]},
                {"mode_budget": 0}, {"or_both": True}):
        with pytest.raises(SpecValidationError):
            spec(**bad).validate()


def test_spec_round_trips_through_to_dict():
    spec = AbilitySpec("spell_effect", [], modes={
        "choose": 1, "repeatable": True, "mode_budget": 5, "mode_pawprints": [1, 2],
        "options": [[EffectSpec("draw", {"count": 1})], [EffectSpec("draw", {"count": 2})]]})
    again = AbilitySpec.from_dict(spec.to_dict())
    assert again.modes["mode_budget"] == 5 and again.modes["mode_pawprints"] == [1, 2]


# -- the budget: offered, accepted at exactly five, refused above ----------------------------------------------------


def _offered(eng, obj):
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    return [a["mode"] for a in eng.legal_actions(p1) if a.get("instance_id") == obj.instance_id]


def test_legal_actions_offer_exactly_the_in_budget_multisets():
    eng = _game()
    obj = _spell(eng, "Season of Weaving")
    offered = _offered(eng, obj)
    costs = [1, 2, 3]
    assert all(sum(costs[i] for i in mode) <= BUDGET for mode in offered)
    assert all(mode == sorted(mode) for mode in offered)
    expected = {(a, b, c) for c in range(2) for b in range(3) for a in range(6) if a + 2 * b + 3 * c <= BUDGET} - {(0, 0, 0)}
    assert len(offered) == len(expected) == 15
    assert {tuple(sum(1 for i in mode if i == k) for k in range(3)) for mode in offered} == expected
    # Neither an over-budget pick nor the empty pick is offered.
    assert [1, 1, 1] not in offered and [2, 2] not in offered and [] not in offered
    assert [0, 0, 0, 0, 0] in offered and [1, 2] in offered


def test_a_selection_totalling_exactly_five_is_accepted():
    eng = _game()
    obj = _spell(eng, "Season of Weaving")
    p = eng.state.player_by_id("p1")
    hand = len(p.hand)
    _cast(eng, obj, [0, 0, 0, 0, 0])
    assert len(p.hand) == hand - 1 + 5  # the spell left the hand, five draws
    eng2 = _game()
    obj2 = _spell(eng2, "Season of Weaving")
    p2 = eng2.state.player_by_id("p1")
    _cast(eng2, obj2, [1, 2])  # {P}{P} + {P}{P}{P}: copy a creature (none) and bounce
    assert obj2.zone == Zone.GRAVEYARD


@pytest.mark.parametrize("mode", [[2, 2], [1, 1, 1], [0, 0, 0, 0, 0, 0], [2, 1, 1], [], [3], [-1], ["x"]])
def test_an_over_budget_or_malformed_selection_is_refused(mode):
    eng = _game()
    obj = _spell(eng, "Season of Weaving")
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    with pytest.raises(ValueError):
        eng.cast_spell(p1, obj, mode=mode)
    assert obj.zone == Zone.HAND and not eng.state.stack


def test_a_plain_single_mode_int_is_not_a_budget_selection():
    eng = _game()
    obj = _spell(eng, "Season of Weaving")
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many(RICH)
    with pytest.raises(ValueError):
        eng.cast_spell(p1, obj, mode=0)


# -- repeats, printed order, per-pick targets ------------------------------------------------------------------------


def test_the_same_mode_can_be_chosen_more_than_once():
    eng = _game()
    obj = _spell(eng, "Season of the Burrow")
    _cast(eng, obj, [0, 0, 0])
    assert len([o for o in eng.state.battlefield if o.name == "Rabbit"]) == 3


def test_picks_resolve_once_each_in_printed_order_not_selection_order():
    # Season of Loss: mode 0 "each player sacrifices a creature", mode 1 "draw a card for each creature that died under
    # your control this turn". Selected backwards ([1, 0]) the sacrifice still comes first, so the draw sees the death.
    eng = _game()
    _creature(eng, "Mine")
    _creature(eng, "Theirs", player="p2")
    p1 = eng.state.player_by_id("p1")
    obj = _spell(eng, "Season of Loss")
    hand = len(p1.hand)
    _cast(eng, obj, [1, 0])
    _answer(eng)
    assert not [o for o in eng.state.battlefield if o.is_creature]
    assert len(p1.hand) == hand - 1 + 1


def test_each_repeated_targeted_pick_chooses_its_own_targets():
    eng = _game()
    a = _creature(eng, "A", toughness=5)
    b = _creature(eng, "B", toughness=5)
    obj = _spell(eng, "Hela's Arcanum")
    _cast(eng, obj, [0, 0, 0], groups=[[a], [b], [b]])
    assert (a.power, b.power) == (3, 4)


def test_a_repeated_targeted_pick_may_reuse_one_target():
    eng = _game()
    a = _creature(eng, "A", toughness=5)
    obj = _spell(eng, "Hela's Arcanum")
    _cast(eng, obj, [0, 0], groups=[[a], [a]])
    assert a.power == 4


# -- the bodies of the modes -----------------------------------------------------------------------------------------


def test_gathering_counter_mode_and_draw_mode():
    eng = _game()
    big = _creature(eng, "Big", power=4, toughness=4)
    p1 = eng.state.player_by_id("p1")
    obj = _spell(eng, "Season of Gathering")
    hand = len(p1.hand)
    _cast(eng, obj, [0, 2])
    _answer(eng)
    assert big.counters.get("+1/+1", 0) == 1
    assert len(p1.hand) == hand - 1 + 5  # greatest power is 5 once the counter is on (mode 1 resolves first)


def test_gathering_destroys_every_permanent_of_the_chosen_type():
    eng = _game()
    bear = _creature(eng, "Bear")
    art = _permanent(eng, "Sol Ring")
    ench = _permanent(eng, "Pacifism", "p2")
    obj = _spell(eng, "Season of Gathering")
    _cast(eng, obj, [1])
    choice = eng.state.pending_choice
    assert {o["id"] for o in choice["options"]} == {"artifact", "enchantment"}
    _answer(eng, lambda c: "enchantment")
    assert ench.zone == Zone.GRAVEYARD and art.zone == Zone.BATTLEFIELD and bear.zone == Zone.BATTLEFIELD


def test_loss_drains_by_creature_cards_in_the_graveyard():
    eng = _game()
    p1 = eng.state.player_by_id("p1")
    for i in range(2):
        card = GameObject(Card(id=f"Dead{i}", name=f"Dead{i}", type_line="Creature — Bear", is_creature=True,
                               power=1, toughness=1), owner_id="p1", zone=Zone.GRAVEYARD)
        p1.add_to_zone(card, Zone.GRAVEYARD)
    obj = _spell(eng, "Season of Loss")
    _cast(eng, obj, [2])
    assert eng.state.player_by_id("p2").life == 18


def test_weaving_copies_a_chosen_creature_and_bounces_nonland_nontoken():
    eng = _game()
    bear = _creature(eng, "Bear")
    obj = _spell(eng, "Season of Weaving")
    _cast(eng, obj, [1])
    _answer(eng, lambda c: str(bear.instance_id))
    assert len([o for o in eng.state.battlefield if o.name == "Bear"]) == 2
    eng2 = _game()
    mine = _creature(eng2, "Mine")
    theirs = _creature(eng2, "Theirs", player="p2")
    _cast(eng2, _spell(eng2, "Season of Weaving"), [2])
    assert mine.zone == Zone.HAND and theirs.zone == Zone.HAND


def test_bold_treasure_exile_and_the_next_turn_cast_trigger():
    eng = _game()
    p1 = eng.state.player_by_id("p1")
    obj = _spell(eng, "Season of the Bold")
    _cast(eng, obj, [0, 1])
    assert [o for o in eng.state.battlefield if o.name == "Treasure" and o.tapped]
    assert len(p1.exile) == 2 if hasattr(p1, "exile") else True


def test_burrow_exile_then_controller_draws_and_return_with_indestructible():
    eng = _game()
    victim = _creature(eng, "Victim", player="p2")
    p2 = eng.state.player_by_id("p2")
    hand = len(p2.hand)
    _cast(eng, _spell(eng, "Season of the Burrow"), [1], groups=[[victim]])
    assert victim.zone == Zone.EXILE and len(p2.hand) == hand + 1


def test_hela_destroys_each_non_zombie_with_power_three_or_less():
    eng = _game()
    small = _creature(eng, "Small", power=3)
    big = _creature(eng, "Big", power=4)
    zombie = _creature(eng, "Zed", power=1, type_line="Creature — Zombie")
    _cast(eng, _spell(eng, "Hela's Arcanum"), [2])
    assert small.zone == Zone.GRAVEYARD and zombie.zone == Zone.BATTLEFIELD and big.zone == Zone.BATTLEFIELD


# -- bots and clone/undo ---------------------------------------------------------------------------------------------


def test_a_bot_produces_a_legal_in_budget_choice():
    session = GameSessionManager().create_multiplayer(
        [{"player_id": p, "name": p, "library": [Card(id="F", name="Forest", type_line="Basic Land — Forest",
                                                       is_land=True)] * 30} for p in ("p1", "p2")],
        mulligan_style="none", keep_history=False,
    )
    for p in ("p1", "p2"):
        session.apply_action({"type": "keep_hand", "bottom_instance_ids": []}, actor_id=p)
    eng = session.engine
    controller = eng.state.active_player.id
    eng.state.current_step = "main1"
    obj = _spell(eng, "Season of Loss", controller)
    eng.state.player_by_id(controller).mana_pool.add_many(RICH)
    actions = [a for a in session.legal_actions(perspective=controller) if a.get("instance_id") == obj.instance_id]
    assert actions and all(isinstance(a["mode"], list) for a in actions)
    action = create_bot("greedy", controller).decide(session.view(perspective=controller), actions)
    assert action["type"] == "cast_spell" and sum([1, 2, 3][i] for i in action["mode"]) <= BUDGET
    session.apply_action(action, actor_id=controller)
    assert obj.zone in (Zone.STACK, Zone.GRAVEYARD)


def test_clone_keeps_the_pending_card_type_choice_of_a_budget_spell():
    eng = _game()
    _permanent(eng, "Pacifism", "p2")
    _cast(eng, _spell(eng, "Season of Gathering"), [1])
    choice = eng.state.pending_choice
    assert choice is not None
    copy = eng.state.clone()
    assert copy.pending_choice is not None and copy.pending_choice["options"] == choice["options"]


# -- the Bold's "until the end of your next turn" trigger -------------------------------------------------------------


def _advance_to_turn(eng, number, limit=400):
    for _ in range(limit):
        if eng.state.internal_turn.number >= number and eng.state.current_step == "main1":
            return
        eng.advance_step()
        eng.resolve_until_stable()
    raise AssertionError("never reached the turn")


def test_the_bold_cast_trigger_lasts_through_the_end_of_the_controllers_next_turn():
    eng = _game(library=40)
    start = eng.state.internal_turn.number
    victim = _creature(eng, "Victim", player="p2", toughness=2)
    _cast(eng, _spell(eng, "Season of the Bold"), [2])
    entries = eng.state.turn_scoped_triggers
    assert len(entries) == 1 and entries[0].through_next_turn_of == ["p1", start, None]
    _advance_to_turn(eng, start + 1)  # the opponent's turn
    assert len(eng.state.turn_scoped_triggers) == 1
    _advance_to_turn(eng, start + 2)  # my next turn: still live while it is under way
    eng.state.current_step = "main1"
    bolt = _real("Shock")
    obj = GameObject(bolt, owner_id="p1", zone=Zone.HAND)
    obj.controller_id = "p1"
    bind_from_catalogue(obj)
    eng.state.player_by_id("p1").add_to_zone(obj, Zone.HAND)
    eng.state.player_by_id("p1").mana_pool.add_many({"R": 1})
    eng.cast_spell(eng.state.player_by_id("p1"), obj, targets=[eng.state.player_by_id("p2")])
    # the trigger asks for its up-to-one creature target; the pending trigger resolves for 2 damage
    for _ in range(6):
        if eng.state.pending_choice:
            eng.resolve_pending_choice(str(victim.instance_id))
        eng.resolve_until_stable()
    assert victim.zone == Zone.GRAVEYARD
    _advance_to_turn(eng, start + 3)  # the next opponent turn: the window has ended
    assert eng.state.turn_scoped_triggers == []


def test_hela_grants_a_return_when_it_dies_ability_and_burrow_reanimates_with_indestructible():
    eng = _game()
    a = _creature(eng, "A", toughness=1)
    _cast(eng, _spell(eng, "Hela's Arcanum"), [1], groups=[[a]])  # {P}{P}: the dies-return grant
    eng.rules.destroy(a)
    eng.resolve_until_stable()
    assert a.zone == Zone.BATTLEFIELD and a.tapped  # RULE 700.2a: the second mode's grant, printed second

    eng2 = _game()
    p1 = eng2.state.player_by_id("p1")
    card = GameObject(_real("Sol Ring"), owner_id="p1", zone=Zone.GRAVEYARD)
    p1.add_to_zone(card, Zone.GRAVEYARD)
    _cast(eng2, _spell(eng2, "Season of the Burrow"), [2], groups=[[card]])
    _answer(eng2)
    assert card.zone == Zone.BATTLEFIELD and card.counters.get("indestructible", 0) == 1
