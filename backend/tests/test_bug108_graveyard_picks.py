"""BUG-108 -- collect evidence (RULE 701.59) and forage (RULE 701.61): the graveyard cards a player exiles are the player's pick.

Real cards on a real engine. Effect forms ask through the ordinary `choose_objects` chooser (any number of cards whose mana
values total N or more; a Food or three cards); cost forms take the pick announced with the cast or activation and refuse a
short or foreign pick with nothing paid.
"""
from __future__ import annotations

import pytest

from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.bot_policies.smart import SmartBot
from mtg_analyzer.services.bots import Bot, GreedyBot
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import (
    RICH, activate, answer, card, cast, filler, game, main_phase, put_on_battlefield, step,
)


def _kind(engine):
    return engine.state.pending_choice and engine.state.pending_choice["kind"]


def _option_ids(engine):
    return [str(o["id"]) for o in engine.state.pending_choice["options"]]


def _graveyard(engine, *values, player="p1"):
    """Sorcery cards of the given mana values in ``player``'s graveyard, oldest first."""
    return [filler(engine, f"{player}-GY{i}-mv{mv}", "Sorcery", player, mv=mv, zone=Zone.GRAVEYARD)
            for i, mv in enumerate(values)]


def _exiled(engine, player="p1"):
    return sorted(o.name for o in engine.state.player_by_id(player).exile)


def _collected(engine):
    seen = []
    engine.state.subscribe(lambda e: seen.append(e.get("amount")) if e.type == EventType.COLLECTED_EVIDENCE else None)
    return seen


def _foraged(engine):
    seen = []
    engine.state.subscribe(lambda e: seen.append(True) if e.type == EventType.FORAGED else None)
    return seen


def _monitor(values=(1, 2, 3, 5)):
    """Surveillance Monitor cast with the collect-evidence-4 trigger pending its "you may" (its own optional ask)."""
    engine = game()
    gy = _graveyard(engine, *values)
    cast(engine, card(engine, "Surveillance Monitor", zone=Zone.HAND))
    return engine, gy


def _thopters(engine):
    return [o for o in engine.state.battlefield if o.name == "Thopter"]


# --- Collect evidence, effect form (Surveillance Monitor: "you may collect evidence 4") -------------------------------

def test_collect_evidence_the_player_picks_the_cards_and_may_overshoot_the_total():
    engine, gy = _monitor()
    seen = _collected(engine)
    engine.resolve_pending_choice("do")  # "you may collect evidence 4"
    assert _kind(engine) == "choose_objects" and _option_ids(engine) == [str(c.instance_id) for c in gy]
    assert "decline" not in _option_ids(engine)  # finishing short of the total is not offered
    engine.resolve_pending_choice(str(gy[3].instance_id))  # mana value 5 alone is enough ...
    assert "decline" in _option_ids(engine)
    engine.resolve_pending_choice(str(gy[0].instance_id))  # ... and more cards may still go: over-total is allowed
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert _exiled(engine) == [gy[0].name, gy[3].name] and seen == [4]
    assert len(_thopters(engine)) == 1  # "whenever you collect evidence" read the finished action
    assert [c.name for c in engine.state.player_by_id("p1").graveyard] == [gy[1].name, gy[2].name]


def test_collect_evidence_a_short_finish_and_an_unlisted_card_are_refused_and_the_question_stays_open():
    engine, gy = _monitor()
    stranger = filler(engine, "Stranger", "Sorcery", "p2", mv=9, zone=Zone.GRAVEYARD)
    engine.resolve_pending_choice("do")
    for bad in ("decline", None, str(stranger.instance_id), "99999"):
        with pytest.raises(ValueError):
            engine.resolve_pending_choice(bad)
        assert _kind(engine) == "choose_objects" and not _exiled(engine)
    engine.resolve_pending_choice(str(gy[0].instance_id))  # 1 of 4: finishing is still refused
    with pytest.raises(ValueError):
        engine.resolve_pending_choice("decline")
    assert _kind(engine) == "choose_objects" and _exiled(engine) == [gy[0].name]
    assert str(gy[0].instance_id) not in _option_ids(engine)  # a card already exiled is not offered twice


def test_collect_evidence_asks_nothing_when_every_card_is_needed():
    engine, gy = _monitor(values=(1, 3))  # total exactly 4: dropping either card falls short
    seen = _collected(engine)
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert _kind(engine) is None and _exiled(engine) == sorted(c.name for c in gy) and seen == [4]


def test_collect_evidence_a_graveyard_that_cannot_reach_the_total_exiles_nothing():
    engine, gy = _monitor(values=(1, 2))
    seen = _collected(engine)
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert _kind(engine) is None and not _exiled(engine) and seen == [] and not _thopters(engine)


def test_collect_evidence_a_free_card_is_still_a_choice():
    engine, gy = _monitor(values=(0, 4))  # the mana-value-0 card is not needed but may go
    engine.resolve_pending_choice("do")
    assert _kind(engine) == "choose_objects"
    engine.resolve_pending_choice(str(gy[1].instance_id))
    engine.resolve_pending_choice("decline")
    assert _exiled(engine) == [gy[1].name]


def _session_at_the_pick():
    engine, gy = _monitor()
    engine.resolve_pending_choice("do")
    session = GameSession(engine, require_setup=False)
    assert session.engine.state.pending_choice["kind"] == "choose_objects"
    return session, gy


def test_collect_evidence_the_board_offers_finishing_only_once_the_total_is_reached_and_only_to_the_chooser():
    session, gy = _session_at_the_pick()
    assert not session.legal_actions("p2")
    first = [a for a in session.legal_actions("p1")]
    assert {a["type"] for a in first} == {"choose"} and {a["mana_value"] for a in first} == {1, 2, 3, 5}
    session.apply_action(next(a for a in first if a["mana_value"] == 5), "p1")
    assert "decline" in {a["type"] for a in session.legal_actions("p1")}


def test_collect_evidence_undo_and_clone_keep_the_question_and_what_was_picked():
    session, gy = _session_at_the_pick()
    session.apply_action({"type": "choose", "option_id": str(gy[2].instance_id)}, "p1")  # mana value 3, not enough
    twin = GameEngine(session.engine.state.clone())
    assert _kind(twin) == "choose_objects" and "decline" not in _option_ids(twin)
    twin.resolve_pending_choice(str(gy[0].instance_id))
    twin.resolve_pending_choice("decline")  # 3 + 1 = 4 in the clone
    assert not _exiled(session.engine)[1:] and _kind(session.engine) == "choose_objects"
    session.rewind(1)
    assert session.engine.state.pending_choice["kind"] == "choose_objects" and not _exiled(session.engine)


@pytest.mark.parametrize("bot_class", [Bot, GreedyBot, SmartBot])
def test_collect_evidence_bots_finish_the_action_and_never_hang(bot_class):
    session, gy = _session_at_the_pick()
    for _ in range(len(gy) + 1):
        if session.engine.state.pending_choice is None:
            break
        reply = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
        session.apply_action(reply, "p1")
    assert session.engine.state.pending_choice is None
    exiled = [c for c in session.engine.state.player_by_id("p1").exile]
    assert sum(c.mana_value for c in exiled) >= 4


def test_collect_evidence_the_smart_bot_spends_the_fewest_cards():
    session, gy = _session_at_the_pick()
    reply = SmartBot("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
    session.apply_action(reply, "p1")
    assert len(session.engine.state.player_by_id("p1").exile) == 1  # not the whole graveyard


# --- Evidence Examiner: the trigger asks "you may", then the pick ----------------------------------------------------

def test_evidence_examiner_the_player_picks_and_the_clue_follows_the_pick():
    engine = game()
    gy = _graveyard(engine, 1, 4)
    card(engine, "Evidence Examiner")
    step(engine, "begin_combat")
    assert _kind(engine) == "trigger_target"  # "you may"
    engine.resolve_pending_choice("do")
    assert _kind(engine) == "choose_objects"
    engine.resolve_pending_choice(str(gy[1].instance_id))
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert _exiled(engine) == [gy[1].name]
    assert any(o.name == "Clue" for o in engine.state.battlefield)


# --- Forage, effect form (Corpseberry Cultivator) -------------------------------------------------------------------

def _cultivator(graveyard=(1, 2, 3, 4), foods=0):
    engine = game()
    gy = _graveyard(engine, *graveyard)
    food = [filler(engine, f"Food{i}", "Artifact — Food", "p1") for i in range(foods)]
    cultivator = card(engine, "Corpseberry Cultivator")
    step(engine, "begin_combat")
    return engine, gy, food, cultivator


def test_forage_with_food_and_cards_asks_which_way_then_which_cards():
    engine, gy, food, cultivator = _cultivator(foods=1)
    seen = _foraged(engine)
    engine.resolve_pending_choice("do")  # "you may forage"
    assert _kind(engine) == "forage" and _option_ids(engine) == ["food", "graveyard"]
    engine.resolve_pending_choice("graveyard")
    assert _kind(engine) == "choose_objects" and _option_ids(engine) == [str(c.instance_id) for c in gy]
    for pick in (gy[3], gy[0], gy[2]):
        engine.resolve_pending_choice(str(pick.instance_id))
    engine.resolve_until_stable()
    assert _exiled(engine) == sorted(c.name for c in (gy[0], gy[2], gy[3])) and food[0].zone == Zone.BATTLEFIELD
    assert seen == [True]
    assert cultivator.counters.get("+1/+1", 0) == 1  # "whenever you forage" read the finished action


def test_forage_sacrifices_the_food_the_player_names_and_keeps_the_graveyard():
    engine, gy, food, cultivator = _cultivator(graveyard=(1, 2, 3), foods=2)
    engine.resolve_pending_choice("do")
    engine.resolve_pending_choice("food")
    assert _kind(engine) == "choose_objects" and _option_ids(engine) == [str(f.instance_id) for f in food]
    engine.resolve_pending_choice(str(food[1].instance_id))
    engine.resolve_until_stable()
    assert food[1].zone == Zone.GRAVEYARD and food[0].zone == Zone.BATTLEFIELD and not _exiled(engine)


def test_forage_an_invalid_way_or_pick_is_refused_and_the_question_stays_open():
    engine, gy, food, cultivator = _cultivator(foods=1)
    stranger = filler(engine, "Stranger", "Sorcery", "p2", zone=Zone.GRAVEYARD)
    engine.resolve_pending_choice("do")
    for bad in ("decline", None, "moon"):
        with pytest.raises(ValueError):
            engine.resolve_pending_choice(bad)
        assert _kind(engine) == "forage"
    engine.resolve_pending_choice("graveyard")
    with pytest.raises(ValueError):
        engine.resolve_pending_choice(str(stranger.instance_id))
    assert _kind(engine) == "choose_objects" and not _exiled(engine)


def test_forage_asks_nothing_where_there_is_one_way_and_one_pick():
    engine, gy, food, cultivator = _cultivator(graveyard=(1, 2), foods=1)  # too few cards: the single Food
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert _kind(engine) is None and food[0].zone == Zone.GRAVEYARD
    engine, gy, food, cultivator = _cultivator(graveyard=(1, 2, 3), foods=0)  # exactly three cards, no Food
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert _kind(engine) is None and len(_exiled(engine)) == 3


def test_forage_with_neither_does_nothing():
    engine, gy, food, cultivator = _cultivator(graveyard=(1, 2), foods=0)
    seen = _foraged(engine)
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert _kind(engine) is None and not _exiled(engine) and seen == []


def _forage_session():
    engine, gy, food, cultivator = _cultivator(foods=1)
    engine.resolve_pending_choice("do")
    return GameSession(engine, require_setup=False), gy, food


def test_forage_the_board_answers_for_the_forager_only_and_undo_keeps_the_question():
    session, gy, food = _forage_session()
    assert not session.legal_actions("p2")
    assert {a["option_id"] for a in session.legal_actions("p1")} == {"food", "graveyard"}
    session.apply_action({"type": "choose", "option_id": "food"}, "p1")
    assert food[0].zone == Zone.GRAVEYARD or session.engine.state.find_object(food[0].instance_id).zone == Zone.GRAVEYARD
    session.rewind(1)
    assert session.engine.state.pending_choice["kind"] == "forage"
    twin = GameEngine(session.engine.state.clone())
    assert _kind(twin) == "forage"


@pytest.mark.parametrize("bot_class", [Bot, GreedyBot, SmartBot])
def test_forage_bots_finish_the_action_and_never_hang(bot_class):
    session, gy, food = _forage_session()
    for _ in range(6):
        if session.engine.state.pending_choice is None:
            break
        reply = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
        session.apply_action(reply, "p1")
    assert session.engine.state.pending_choice is None


# --- Lamplight Phoenix: "you may exile it and collect evidence 4. If you do, return this card" -----------------------

def _phoenix(values=(1, 2, 3, 4)):
    engine = game()
    gy = _graveyard(engine, *values)
    phoenix = card(engine, "Lamplight Phoenix")
    engine.rules.put_into_graveyard(phoenix)  # dies
    engine.resolve_until_stable()
    return engine, gy, phoenix


def test_lamplight_phoenix_the_player_picks_the_evidence_and_the_return_waits_for_it():
    engine, gy, phoenix = _phoenix()
    assert _kind(engine) == "trigger_target"  # its own "you may"
    engine.resolve_pending_choice("do")
    assert _kind(engine) == "choose_objects" and phoenix.zone == Zone.EXILE  # "exile it and collect evidence 4"
    assert str(phoenix.instance_id) not in _option_ids(engine)  # the Phoenix itself is not evidence
    engine.resolve_pending_choice(str(gy[3].instance_id))  # mana value 4 alone
    assert phoenix.zone == Zone.EXILE  # the return waits until the pick is finished
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert phoenix.zone == Zone.BATTLEFIELD and phoenix.tapped and _exiled(engine) == [gy[3].name]


def test_lamplight_phoenix_a_short_pick_is_refused_and_a_graveyard_too_small_leaves_it_in_the_graveyard():
    engine, gy, phoenix = _phoenix()
    engine.resolve_pending_choice("do")
    engine.resolve_pending_choice(str(gy[0].instance_id))
    with pytest.raises(ValueError):
        engine.resolve_pending_choice("decline")
    assert _kind(engine) == "choose_objects" and phoenix.zone == Zone.EXILE

    engine, gy, phoenix = _phoenix(values=(1, 2))  # the Phoenix's own mana value does not count as evidence
    engine.resolve_pending_choice("do")
    engine.resolve_until_stable()
    assert _kind(engine) is None and phoenix.zone == Zone.GRAVEYARD and not _exiled(engine)


def test_lamplight_phoenix_undo_clone_and_bots():
    engine, gy, phoenix = _phoenix()
    engine.resolve_pending_choice("do")
    twin = GameEngine(engine.state.clone())
    assert _kind(twin) == "choose_objects"
    twin.resolve_pending_choice(str(gy[3].instance_id))
    twin.resolve_pending_choice("decline")
    twin.resolve_until_stable()
    assert twin.state.find_object(phoenix.instance_id).zone == Zone.BATTLEFIELD and phoenix.zone == Zone.EXILE
    for bot_class in (Bot, GreedyBot, SmartBot):
        engine, gy, phoenix = _phoenix()
        engine.resolve_pending_choice("do")
        session = GameSession(engine, require_setup=False)
        for _ in range(6):
            if session.engine.state.pending_choice is None:
                break
            session.apply_action(bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1")), "p1")
        session.engine.resolve_until_stable()
        assert session.engine.state.pending_choice is None
        assert session.engine.state.find_object(phoenix.instance_id).zone == Zone.BATTLEFIELD


# --- Incinerator of the Guilty: "you may collect evidence X. When you do, X damage to each ..." ---------------------

def _incinerator(values=(2, 5, 3)):
    engine = game()
    gy = _graveyard(engine, *values)
    incinerator = card(engine, "Incinerator of the Guilty")
    big = filler(engine, "Ox", "Creature", "p2", power=6, toughness=6)
    small = filler(engine, "Cat", "Creature", "p2", power=1, toughness=2)
    mine = filler(engine, "Mine", "Creature", "p1", power=1, toughness=1)
    engine.state.fire_event(GameEvent(EventType.DAMAGE, source_id=incinerator.instance_id, target_id="p2",
                                      amount=6, combat=True, is_player=True))
    engine.resolve_until_stable()
    return engine, gy, big, small, mine


def test_incinerator_the_player_announces_x_then_picks_cards_and_x_damage_follows():
    engine, gy, big, small, mine = _incinerator()
    seen = _collected(engine)
    assert _kind(engine) == "pay_cost_then" and "pay_x:10" in _option_ids(engine) and "pay_x:0" in _option_ids(engine)
    engine.resolve_pending_choice("pay_x:5")  # X = 5, though the graveyard holds 10
    assert _kind(engine) == "choose_objects"
    engine.resolve_pending_choice(str(gy[1].instance_id))  # the mana value 5 card is exactly enough
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert _exiled(engine) == [gy[1].name] and seen == [5]
    assert small.zone == Zone.GRAVEYARD and big.zone == Zone.BATTLEFIELD and big.damage_marked == 5  # X damage, not the graveyard
    assert mine.zone == Zone.BATTLEFIELD  # "that player controls"


def test_incinerator_declining_collects_nothing_and_a_short_pick_is_refused():
    engine, gy, big, small, mine = _incinerator()
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert not _exiled(engine) and small.zone == Zone.BATTLEFIELD and _kind(engine) is None

    engine, gy, big, small, mine = _incinerator()
    engine.resolve_pending_choice("pay_x:7")
    engine.resolve_pending_choice(str(gy[0].instance_id))  # 2 of 7
    with pytest.raises(ValueError):
        engine.resolve_pending_choice("decline")
    assert _kind(engine) == "choose_objects" and _exiled(engine) == [gy[0].name]


def test_incinerator_an_empty_graveyard_asks_nothing():
    engine, gy, big, small, mine = _incinerator(values=())
    assert _kind(engine) is None and small.zone == Zone.BATTLEFIELD


def test_incinerator_undo_clone_and_bots():
    engine, gy, big, small, mine = _incinerator()
    session = GameSession(engine, require_setup=False)
    twin = GameEngine(session.engine.state.clone())
    assert _kind(twin) == "pay_cost_then"
    for bot_class in (Bot, GreedyBot, SmartBot):
        engine, gy, big, small, mine = _incinerator()
        session = GameSession(engine, require_setup=False)
        for _ in range(8):
            if session.engine.state.pending_choice is None:
                break
            session.apply_action(bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1")), "p1")
        session.engine.resolve_until_stable()
        assert session.engine.state.pending_choice is None


# --- Memory Vampire: "Then you may collect evidence 9. When you do, you may cast target nonland card ..." -------------

def _aim(engine, *ids):
    """Answer the trigger's "any number of target players" announcement: the listed players, then no more."""
    assert _kind(engine) == "trigger_target_multi"
    for pid in ids:
        engine.resolve_pending_choice(pid)
    if _kind(engine) == "trigger_target_multi":
        engine.resolve_pending_choice("stop")
    engine.resolve_until_stable()


def _vampire(values=(4, 6, 2), targets=("p2",)):
    engine = game()
    gy = _graveyard(engine, *values)
    vampire = card(engine, "Memory Vampire")
    prize = card(engine, "Lightning Bolt", "p2", zone=Zone.GRAVEYARD)
    land = card(engine, "Mountain", "p2", zone=Zone.GRAVEYARD)
    engine.state.player_by_id("p2").library.clear()
    engine.state.fire_event(GameEvent(EventType.DAMAGE, source_id=vampire.instance_id, target_id="p2",
                                      amount=1, combat=True, is_player=True))
    engine.resolve_until_stable()
    if targets is not None:
        _aim(engine, *targets)
    return engine, gy, prize, land


def test_memory_vampire_the_player_picks_the_evidence_then_the_card_to_cast():
    engine, gy, prize, land = _vampire()
    assert _kind(engine) == "pay_cost_then"
    engine.resolve_pending_choice("pay")
    assert _kind(engine) == "choose_objects"
    engine.resolve_pending_choice(str(gy[1].instance_id))  # 6
    engine.resolve_pending_choice(str(gy[2].instance_id))  # + 2 = 8: not yet 9
    assert "decline" not in _option_ids(engine)
    engine.resolve_pending_choice(str(gy[0].instance_id))  # + 4 = 12
    engine.resolve_until_stable()
    assert _exiled(engine) == sorted(c.name for c in gy)
    # RULE 603.12: the reflexive trigger's own target is announced as it goes on the stack, a nonland card of the damaged
    # player's graveyard (the Mountain is not offered), and only then is the free cast offered.
    assert _kind(engine) == "trigger_target"
    assert [i for i in _option_ids(engine) if i != "decline"] == [str(prize.instance_id)]  # "decline": the cast is optional
    engine.resolve_pending_choice(str(prize.instance_id))
    engine.resolve_until_stable()
    assert _kind(engine) == "play_during_resolution"
    engine.resolve_pending_choice("decline")
    assert prize in engine.state.player_by_id("p2").graveyard and land in engine.state.player_by_id("p2").graveyard


def test_memory_vampire_declining_the_payment_collects_nothing_and_offers_no_cast():
    engine, gy, prize, land = _vampire()
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert not _exiled(engine) and _kind(engine) is None


def test_memory_vampire_a_graveyard_below_nine_is_never_asked():
    engine, gy, prize, land = _vampire(values=(4, 3))
    assert _kind(engine) is None and not _exiled(engine)


def test_memory_vampire_undo_clone_and_bots():
    engine, gy, prize, land = _vampire()
    engine.resolve_pending_choice("pay")
    twin = GameEngine(engine.state.clone())
    assert _kind(twin) == "choose_objects"
    for bot_class in (Bot, GreedyBot, SmartBot):
        engine, gy, prize, land = _vampire()
        session = GameSession(engine, require_setup=False)
        for _ in range(10):
            if session.engine.state.pending_choice is None:
                break
            session.apply_action(bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1")), "p1")
        session.engine.resolve_until_stable()
        assert session.engine.state.pending_choice is None


# --- Collect evidence as an additional cost to cast (RULE 601.2b): the pick is announced with the cast -------------------

#: card -> (the total mana value it asks for, a way to give it the targets it needs)
EVIDENCE_SPELLS = {
    "Analyze the Pollen": 8, "Extract a Confession": 6, "Behind the Mask": 6, "Crimestopper Sprite": 6,
    "Bite Down on Crime": 6, "Vitu-Ghazi Inspector": 6,
}


def _spell_board(name, values=(1, 2, 3, 5, 2, 4)):
    engine = game()
    gy = _graveyard(engine, *values)
    spell = card(engine, name, zone=Zone.HAND)
    mine = filler(engine, "Mine", "Creature", "p1", power=2, toughness=2)
    theirs = filler(engine, "Theirs", "Creature", "p2", power=3, toughness=3)
    stranger = filler(engine, "Stranger", "Sorcery", "p2", mv=9, zone=Zone.GRAVEYARD)
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many(RICH)
    session = GameSession(engine, require_setup=False)
    return session, spell, gy, mine, theirs, stranger


def _offer(session, spell, paying=True):
    offers = [a for a in session.legal_actions("p1")
              if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id and bool(a.get("pay_additional")) == paying]
    assert len(offers) == 1
    offer = dict(offers[0])
    targets = []
    for requirement in offer.get("targets", []):
        options = requirement["options"]
        targets.append({"instance_id": options[0]["instance_id"]})
    if targets:
        offer["targets"] = targets
    return offer


def _pool(session):
    return dict(session.engine.state.player_by_id("p1").mana_pool.pool)


@pytest.mark.parametrize("name", sorted(EVIDENCE_SPELLS))
def test_evidence_cast_cost_announces_the_cards_and_honours_the_pick_even_past_the_total(name):
    session, spell, gy, mine, theirs, stranger = _spell_board(name)
    total = EVIDENCE_SPELLS[name]
    offer = _offer(session, spell)
    cost = offer["graveyard_exile_cost"]
    assert cost["minimum_mana_value"] == total and cost["count"] == 0
    assert {o["instance_id"] for o in cost["options"]} == {c.instance_id for c in gy}  # own graveyard only, never the stranger's
    pick = [gy[3].instance_id, gy[5].instance_id, gy[0].instance_id, gy[1].instance_id]  # 5 + 4 + 1 + 2 = 12: past either total
    session.apply_action({**offer, "graveyard_exile_choices": pick}, "p1")
    live = session.engine.state
    assert sorted(o.name for o in live.player_by_id("p1").exile) == sorted(gy[i].name for i in (3, 5, 0, 1))
    assert {c.name for c in live.player_by_id("p1").graveyard} == {gy[2].name, gy[4].name}  # the rest stayed
    stacked = live.stack[-1].obj
    assert stacked.additional_cost_paid  # "if evidence was collected"
    assert live.player_by_id("p2").graveyard[-1].name == stranger.name


@pytest.mark.parametrize("name", sorted(EVIDENCE_SPELLS))
def test_evidence_cast_cost_a_short_or_foreign_pick_is_refused_with_nothing_paid(name):
    session, spell, gy, mine, theirs, stranger = _spell_board(name)
    offer = _offer(session, spell)
    pool_before = _pool(session)
    total = EVIDENCE_SPELLS[name]
    short = [gy[0].instance_id, gy[1].instance_id]  # 1 + 2 = 3 < either total
    for bad in ([], short, [gy[0].instance_id, gy[0].instance_id, gy[3].instance_id, gy[5].instance_id],
                [stranger.instance_id], [spell.instance_id, gy[3].instance_id, gy[5].instance_id], [999999]):
        with pytest.raises(Exception):
            session.apply_action({**offer, "graveyard_exile_choices": bad}, "p1")
        state = session.engine.state
        assert not state.stack and not state.player_by_id("p1").exile
        assert _pool(session) == pool_before and spell.instance_id in {o.instance_id for o in state.player_by_id("p1").hand}
    assert total > 3


@pytest.mark.parametrize("name", sorted(EVIDENCE_SPELLS))
def test_evidence_cast_cost_the_plain_cast_collects_nothing_and_takes_no_pick(name):
    session, spell, gy, mine, theirs, stranger = _spell_board(name)
    plain = _offer(session, spell, paying=False)
    assert "graveyard_exile_cost" not in plain
    session.apply_action(plain, "p1")
    assert not session.engine.state.player_by_id("p1").exile and not session.engine.state.stack[-1].obj.additional_cost_paid


def test_evidence_cast_cost_a_graveyard_below_the_total_offers_no_evidence_variant():
    session, spell, gy, mine, theirs, stranger = _spell_board("Extract a Confession", values=(1, 2))
    offers = [a for a in session.legal_actions("p1") if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id]
    assert [bool(a.get("pay_additional")) for a in offers] == [False]


def test_evidence_cast_cost_the_spell_being_cast_never_pays_for_itself():
    session, spell, gy, mine, theirs, stranger = _spell_board("Extract a Confession")
    player = session.engine.state.player_by_id("p1")
    session.engine.rules.exile  # (the spell can sit in the graveyard under a cast permission: it must not be offered)
    player.hand.remove(spell)
    spell.zone = Zone.GRAVEYARD
    player.graveyard.append(spell)
    assert spell not in session.engine.rules._evidence_pool(player, exclude=spell)
    assert session.engine.rules._evidence_selection(player, 6, [spell.instance_id, gy[3].instance_id], exclude=spell) is None
    assert not session.engine.rules.collect_evidence_possible(player, 99, exclude=spell)


def test_evidence_cast_cost_extract_a_confession_reads_the_collected_evidence():
    session, spell, gy, mine, theirs, stranger = _spell_board("Extract a Confession")
    weak = filler(session.engine, "Weak", "Creature", "p2", power=1, toughness=1)
    offer = _offer(session, spell)
    session.apply_action({**offer, "graveyard_exile_choices": [gy[3].instance_id, gy[5].instance_id]}, "p1")  # 5 + 4
    session.engine.resolve_until_stable()
    answer(session.engine, pick=lambda choice: None)
    state = session.engine.state
    assert state.find_object(theirs.instance_id).zone == Zone.GRAVEYARD  # greatest power: evidence was collected
    assert state.find_object(weak.instance_id).zone == Zone.BATTLEFIELD


def test_evidence_cast_cost_undo_restores_the_graveyard_and_clone_keeps_the_pick_valid():
    session, spell, gy, mine, theirs, stranger = _spell_board("Extract a Confession")
    offer = _offer(session, spell)
    twin = GameEngine(session.engine.state.clone())
    session.apply_action({**offer, "graveyard_exile_choices": [gy[3].instance_id, gy[5].instance_id]}, "p1")
    assert len(session.engine.state.player_by_id("p1").exile) == 2
    session.rewind(1)
    after = session.engine.state.player_by_id("p1")
    assert not after.exile and len(after.graveyard) == 6 and spell.instance_id in {o.instance_id for o in after.hand}
    assert len(twin.state.player_by_id("p1").graveyard) == 6


@pytest.mark.parametrize("bot_class", [GreedyBot, SmartBot])
def test_evidence_cast_cost_bots_announce_a_payable_pick_when_they_take_the_variant(bot_class):
    session, spell, gy, mine, theirs, stranger = _spell_board("Extract a Confession")
    offer = _offer(session, spell)
    if bot_class is GreedyBot:
        built = GreedyBot.fill_graveyard_exile_cost(offer, dict(offer))
        assert built
        filled = dict(offer)
        GreedyBot.fill_graveyard_exile_cost(offer, filled)
        pick = filled["graveyard_exile_choices"]
    else:
        from mtg_analyzer.services.bot_policies.smart2 import SmartBot2
        from mtg_analyzer.services.smart_bot2.choices import fill_costs

        pick = fill_costs(SmartBot2("p1")._context(session.view("p1")), offer)["graveyard_exile_choices"]
    assert sum(c.mana_value for c in gy if c.instance_id in pick) >= 6 and len(pick) <= 2  # the fewest cards
    session.apply_action({**offer, "graveyard_exile_choices": pick}, "p1")
    assert len(session.engine.state.player_by_id("p1").exile) == len(pick)


def test_evidence_cast_cost_a_bot_skips_the_variant_its_graveyard_cannot_pay():
    offer = {"graveyard_exile_cost": {"count": 0, "count_max": 1, "minimum_mana_value": 6,
                                      "options": [{"instance_id": 1, "mana_value": 2}]}}
    assert GreedyBot.fill_graveyard_exile_cost(offer, {}) is False


# --- Collect evidence as an activation cost (RULE 602.2b): Tenth District Hero --------------------------------------

def _hero(values=(1, 2, 3)):
    engine = game()
    gy = _graveyard(engine, *values)
    hero = card(engine, "Tenth District Hero")
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many(RICH)
    session = GameSession(engine, require_setup=False)
    offers = [a for a in session.legal_actions("p1") if a["type"] == "activate_ability" and a["instance_id"] == hero.instance_id]
    return session, hero, gy, offers


def test_tenth_district_hero_activation_announces_the_cards_and_honours_the_pick():
    session, hero, gy, offers = _hero()
    first = next(a for a in offers if a["graveyard_exile_cost"]["minimum_mana_value"] == 2)
    assert first["graveyard_exile_cost"]["count_max"] == 3
    session.apply_action({**first, "graveyard_exile_choices": [gy[2].instance_id]}, "p1")  # the mana value 3 card, past 2
    session.engine.resolve_until_stable()
    state = session.engine.state
    assert [o.name for o in state.player_by_id("p1").exile] == [gy[2].name]
    assert state.find_object(hero.instance_id).power == 4  # "becomes a Human Detective with base 4/4"


def test_tenth_district_hero_activation_a_short_or_foreign_pick_is_refused_with_nothing_paid():
    session, hero, gy, offers = _hero()
    stranger = filler(session.engine, "Stranger", "Sorcery", "p2", mv=9, zone=Zone.GRAVEYARD)
    first = next(a for a in offers if a["graveyard_exile_cost"]["minimum_mana_value"] == 2)
    pool_before = _pool(session)
    for bad in ([], [gy[0].instance_id], [stranger.instance_id], [gy[0].instance_id, gy[0].instance_id]):
        with pytest.raises(Exception):
            session.apply_action({**first, "graveyard_exile_choices": bad}, "p1")
        assert not session.engine.state.stack and not session.engine.state.player_by_id("p1").exile
        assert _pool(session) == pool_before


def test_tenth_district_hero_the_second_ability_is_offered_only_when_its_total_is_reachable():
    session, hero, gy, offers = _hero(values=(1, 2, 3))  # 6 in all: both 2 and 4 are reachable
    assert sorted(a["graveyard_exile_cost"]["minimum_mana_value"] for a in offers) == [2, 4]
    session, hero, gy, offers = _hero(values=(1, 2))
    assert sorted(a["graveyard_exile_cost"]["minimum_mana_value"] for a in offers) == [2]


# --- Dance with Calamity: go on or stop after every exiled card --------------------------------------------------------

def _dance(values):
    engine = game()
    p1 = engine.state.player_by_id("p1")
    p1.library.clear()
    cards = [filler(engine, f"Lib{i}-mv{mv}", "Sorcery", "p1", mv=mv, zone=Zone.LIBRARY) for i, mv in enumerate(values)]
    cast(engine, card(engine, "Dance with Calamity", zone=Zone.HAND))
    return engine, p1, cards


def _on_exile(p1):
    return sorted(o.mana_value for o in p1.exile)


def test_dance_with_calamity_asks_after_every_card_and_stops_when_the_player_says_so():
    engine, p1, cards = _dance([3, 3, 3, 3])
    assert _kind(engine) == "exile_gamble" and not p1.exile  # nothing is exiled before the player says so
    engine.resolve_pending_choice("exile")
    assert _kind(engine) == "exile_gamble" and engine.state.pending_choice["total_mana_value"] == 3
    engine.resolve_pending_choice("exile")
    engine.resolve_pending_choice("decline")  # stop at 6, with two cards still in the library
    assert _on_exile(p1) == [3, 3] and len(p1.library) == 2
    assert _kind(engine) == "play_during_resolution"  # "cast any number of spells from among those cards"
    engine.resolve_pending_choice("decline")
    assert _on_exile(p1) == [3, 3] and _kind(engine) is None


def test_dance_with_calamity_going_over_the_budget_forfeits_the_casts_and_keeps_the_cards_exiled():
    engine, p1, cards = _dance([7, 7, 7])
    engine.resolve_pending_choice("exile")
    engine.resolve_pending_choice("exile")  # 14 > 13: nothing prevents the gamble, it only loses the casts
    engine.resolve_pending_choice("decline")
    assert _on_exile(p1) == [7, 7] and _kind(engine) is None


def test_dance_with_calamity_may_cast_several_spells_one_after_another_within_the_budget():
    engine, p1, cards = _dance([1, 2, 2])
    engine.resolve_pending_choice("exile")
    engine.resolve_pending_choice("exile")
    engine.resolve_pending_choice("decline")
    assert _kind(engine) == "play_during_resolution"
    first = next(a for a in GameSession(engine, require_setup=False).legal_actions("p1") if a["type"] == "cast_spell")
    GameSession(engine, require_setup=False).apply_action(first, "p1")
    engine.resolve_until_stable()
    assert _kind(engine) == "play_during_resolution"  # "any number": the offer comes back for the rest
    engine.resolve_pending_choice("decline")


def test_dance_with_calamity_refuses_a_foreign_answer_and_an_empty_library_asks_nothing():
    engine, p1, cards = _dance([2, 2])
    with pytest.raises(ValueError):
        engine.resolve_pending_choice("moon")
    assert _kind(engine) == "exile_gamble"
    engine.resolve_pending_choice("exile")
    engine.resolve_pending_choice("exile")  # the library is empty now: nothing left to ask about
    assert _kind(engine) == "play_during_resolution" and not p1.library


def test_dance_with_calamity_undo_clone_and_bots():
    engine, p1, cards = _dance([2, 2, 2])
    session = GameSession(engine, require_setup=False)
    assert not session.legal_actions("p2")
    session.apply_action({"type": "choose", "option_id": "exile"}, "p1")
    twin = GameEngine(session.engine.state.clone())
    assert _kind(twin) == "exile_gamble" and twin.state.pending_choice["total_mana_value"] == 2
    session.rewind(1)
    assert session.engine.state.pending_choice["total_mana_value"] == 0 and not session.engine.state.player_by_id("p1").exile
    for bot_class in (Bot, GreedyBot, SmartBot):
        engine, p1, cards = _dance([2, 2, 2])
        session = GameSession(engine, require_setup=False)
        for _ in range(12):
            if session.engine.state.pending_choice is None:
                break
            session.apply_action(bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1")), "p1")
        assert session.engine.state.pending_choice is None


# --- Kotis, Sibsig Champion: "exile three other cards from your graveyard" as the price of a graveyard cast -----------

def _kotis(extra=5):
    engine = game()
    card(engine, "Kotis, Sibsig Champion")
    bear = filler(engine, "Bear", "Creature", "p1", mv=1, power=2, toughness=2, zone=Zone.GRAVEYARD)
    rest = [filler(engine, f"G{i}", "Sorcery", "p1", mv=i, zone=Zone.GRAVEYARD) for i in range(extra)]
    stranger = filler(engine, "Stranger", "Sorcery", "p2", zone=Zone.GRAVEYARD)
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many(RICH)
    session = GameSession(engine, require_setup=False)
    offer = next(a for a in session.legal_actions("p1") if a["type"] == "cast_spell" and a["instance_id"] == bear.instance_id)
    return session, offer, bear, rest, stranger


def test_kotis_the_player_names_the_three_cards_and_the_cast_spell_never_pays_for_itself():
    session, offer, bear, rest, stranger = _kotis()
    cost = offer["graveyard_exile_cost"]
    assert cost["count"] == 3 and bear.instance_id not in {o["instance_id"] for o in cost["options"]}
    pick = [rest[4].instance_id, rest[0].instance_id, rest[2].instance_id]
    session.apply_action({**offer, "graveyard_exile_choices": pick}, "p1")
    live = session.engine.state
    assert sorted(o.name for o in live.player_by_id("p1").exile) == ["G0", "G2", "G4"]
    assert live.stack and live.stack[-1].obj.instance_id == bear.instance_id


def test_kotis_a_wrong_pick_is_refused_with_nothing_paid():
    session, offer, bear, rest, stranger = _kotis()
    before = _pool(session)
    for bad in ([], [rest[0].instance_id], [rest[0].instance_id] * 3, [bear.instance_id, rest[0].instance_id, rest[1].instance_id],
                [stranger.instance_id, rest[0].instance_id, rest[1].instance_id]):
        with pytest.raises(Exception):
            session.apply_action({**offer, "graveyard_exile_choices": bad}, "p1")
        live = session.engine.state
        assert not live.stack and not live.player_by_id("p1").exile and _pool(session) == before


@pytest.mark.parametrize("bot_class", [GreedyBot, SmartBot])
def test_kotis_bots_announce_three_cards_of_their_own(bot_class):
    session, offer, bear, rest, stranger = _kotis()
    if bot_class is GreedyBot:
        filled = dict(offer)
        assert GreedyBot.fill_graveyard_exile_cost(offer, filled)
        pick = filled["graveyard_exile_choices"]
    else:
        from mtg_analyzer.services.bot_policies.smart2 import SmartBot2
        from mtg_analyzer.services.smart_bot2.choices import fill_costs

        pick = fill_costs(SmartBot2("p1")._context(session.view("p1")), offer)["graveyard_exile_choices"]
    assert len(set(pick)) == 3 and bear.instance_id not in pick
    session.apply_action({**offer, "graveyard_exile_choices": pick}, "p1")
    assert len(session.engine.state.player_by_id("p1").exile) == 3


def _vampire_milling(targets):
    engine = game(players=3)
    _graveyard(engine, 9)
    vampire = card(engine, "Memory Vampire")
    for pid in ("p1", "p2", "p3"):
        for i in range(5):
            filler(engine, f"{pid}-lib{i}", "Sorcery", pid, zone=Zone.LIBRARY)
    before = {pid: len(engine.state.player_by_id(pid).library) for pid in ("p1", "p2", "p3")}
    engine.state.fire_event(GameEvent(EventType.DAMAGE, source_id=vampire.instance_id, target_id="p2",
                                      amount=2, combat=True, is_player=True))
    engine.resolve_until_stable()
    _aim(engine, *targets)
    return engine, {pid: before[pid] - len(engine.state.player_by_id(pid).library) for pid in before}


def test_memory_vampire_mills_exactly_the_players_the_controller_targets_including_itself_or_nobody():
    engine, milled = _vampire_milling(("p3",))
    assert milled == {"p1": 0, "p2": 0, "p3": 2}  # the damaged player is not milled unless named
    engine, milled = _vampire_milling(("p1", "p2"))
    assert milled == {"p1": 2, "p2": 2, "p3": 0}  # "any number": the controller may name itself
    engine, milled = _vampire_milling(())
    assert milled == {"p1": 0, "p2": 0, "p3": 0}  # zero targets is legal; the evidence question still follows
    assert _kind(engine) == "pay_cost_then"


def test_memory_vampire_target_announcement_is_the_controllers_and_survives_clone_and_bots():
    engine = game()
    vampire = card(engine, "Memory Vampire")
    engine.state.fire_event(GameEvent(EventType.DAMAGE, source_id=vampire.instance_id, target_id="p2",
                                      amount=1, combat=True, is_player=True))
    engine.resolve_until_stable()
    assert engine.state.pending_choice["player_id"] == "p1" and _kind(engine) == "trigger_target_multi"
    twin = GameEngine(engine.state.clone())
    assert _kind(twin) == "trigger_target_multi"
    for bot_class in (Bot, GreedyBot, SmartBot):
        engine = game()
        vampire = card(engine, "Memory Vampire")
        engine.state.fire_event(GameEvent(EventType.DAMAGE, source_id=vampire.instance_id, target_id="p2",
                                          amount=1, combat=True, is_player=True))
        engine.resolve_until_stable()
        session = GameSession(engine, require_setup=False)
        for _ in range(6):
            if session.engine.state.pending_choice is None:
                break
            session.apply_action(bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1")), "p1")
        assert session.engine.state.pending_choice is None


# --- Feed the Cycle: "As an additional cost to cast this spell, forage or pay {B}" ------------------------------------

def _feed(graveyard=(0, 1, 2, 3), foods=1, pool=None):
    engine = game()
    gy = _graveyard(engine, *graveyard)
    food = [filler(engine, f"Food{i}", "Artifact — Food", "p1") for i in range(foods)]
    spell = card(engine, "Feed the Cycle", zone=Zone.HAND)
    victim = filler(engine, "Victim", power=2, toughness=2, player="p2")
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many(RICH if pool is None else pool)
    session = GameSession(engine, require_setup=False)
    return session, spell, gy, food, victim


def _feed_offers(session, spell, victim):
    offers = [dict(a) for a in session.legal_actions("p1") if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id]
    for offer in offers:
        offer["targets"] = []
    return {bool(o.get("pay_additional")): o for o in offers}


def _live(session, obj):
    return session.engine.state.find_object(obj.instance_id)


def test_feed_the_cycle_is_an_either_or_cost_the_caster_announces():
    session, spell, gy, food, victim = _feed()
    offers = _feed_offers(session, spell, victim)
    assert set(offers) == {False, True}
    assert offers[False]["effective_cost"].count("{B}") == offers[True]["effective_cost"].count("{B}") + 1  # pay {B} instead
    cost = offers[True]["graveyard_exile_cost"]
    assert cost["forage"] is True and cost["count"] == 3
    assert [f["instance_id"] for f in cost["food_options"]] == [food[0].instance_id]
    assert {o["instance_id"] for o in cost["options"]} == {c.instance_id for c in gy}
    assert "graveyard_exile_cost" not in offers[False]


def test_feed_the_cycle_the_player_sacrifices_the_food_or_exiles_three_cards_of_their_pick():
    session, spell, gy, food, victim = _feed(foods=2)
    offer = _feed_offers(session, spell, victim)[True]
    session.apply_action({**offer, "graveyard_exile_choices": [food[1].instance_id]}, "p1")
    assert _live(session, food[1]).zone == Zone.GRAVEYARD and _live(session, food[0]).zone == Zone.BATTLEFIELD
    assert not session.engine.state.player_by_id("p1").exile

    session, spell, gy, food, victim = _feed(foods=2)
    seen = _foraged(session.engine)
    offer = _feed_offers(session, spell, victim)[True]
    session.apply_action({**offer, "graveyard_exile_choices": [gy[3].instance_id, gy[0].instance_id, gy[2].instance_id]}, "p1")
    assert sorted(o.name for o in session.engine.state.player_by_id("p1").exile) == sorted(gy[i].name for i in (0, 2, 3))
    assert all(_live(session, f).zone == Zone.BATTLEFIELD for f in food)
    assert session.engine.state.stack[-1].obj.instance_id == spell.instance_id


def test_feed_the_cycle_the_plain_cast_pays_the_extra_mana_and_forages_nothing():
    session, spell, gy, food, victim = _feed()
    before = sum(session.engine.state.player_by_id("p1").mana_pool.pool.values())
    offers = _feed_offers(session, spell, victim)
    session.apply_action(offers[False], "p1")
    after = sum(session.engine.state.player_by_id("p1").mana_pool.pool.values())
    assert before - after == 3  # {1}{B} and the extra {B}
    assert not session.engine.state.player_by_id("p1").exile and _live(session, food[0]).zone == Zone.BATTLEFIELD


def test_feed_the_cycle_a_wrong_forage_pick_is_refused_with_nothing_paid():
    session, spell, gy, food, victim = _feed()
    stranger = filler(session.engine, "Stranger", "Sorcery", "p2", zone=Zone.GRAVEYARD)
    their_food = filler(session.engine, "TheirFood", "Artifact — Food", "p2")
    creature = filler(session.engine, "Bear", power=1, toughness=1)
    offer = _feed_offers(session, spell, victim)[True]
    before = _pool(session)
    bad_picks = ([], [food[0].instance_id, gy[0].instance_id], [gy[0].instance_id, gy[1].instance_id],
                 [gy[0].instance_id] * 3, [spell.instance_id, gy[0].instance_id, gy[1].instance_id],
                 [stranger.instance_id, gy[0].instance_id, gy[1].instance_id], [their_food.instance_id],
                 [creature.instance_id], [999999])
    for bad in bad_picks:
        with pytest.raises(Exception):
            session.apply_action({**offer, "graveyard_exile_choices": bad}, "p1")
        live = session.engine.state
        assert not live.stack and not live.player_by_id("p1").exile and _pool(session) == before
        assert _live(session, food[0]).zone == Zone.BATTLEFIELD
        assert spell.instance_id in {o.instance_id for o in live.player_by_id("p1").hand}


def test_feed_the_cycle_with_neither_forage_nor_the_extra_mana_it_is_not_castable():
    session, spell, gy, food, victim = _feed(graveyard=(1, 2), foods=0, pool={"B": 1, "C": 1})  # exactly {1}{B}
    offers = [a for a in session.legal_actions("p1") if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id]
    assert offers == []  # no forage, and no mana for the {B} alternative
    session, spell, gy, food, victim = _feed(graveyard=(1, 2), foods=0)
    assert set(_feed_offers(session, spell, victim)) == {False}  # forage impossible: only the mana branch is offered
    session, spell, gy, food, victim = _feed(graveyard=(1, 2), foods=1, pool={"B": 1, "C": 1})
    assert set(_feed_offers(session, spell, victim)) == {True}  # the Food pays what the mana could not


def test_feed_the_cycle_a_free_cast_still_owes_the_additional_cost():
    # RULE 118.9: casting without paying the mana cost does not waive an additional cost: forage, or pay {B}.
    session, spell, gy, food, victim = _feed(pool={"B": 1})
    engine = session.engine
    engine.state.free_cast_instance_ids.add(spell.instance_id)
    p1 = engine.state.player_by_id("p1")
    engine.cast_spell(p1, spell, targets=[victim], free=True)
    assert sum(p1.mana_pool.pool.values()) == 0  # the printed {1}{B} was free, the {B} alternative was paid

    session, spell, gy, food, victim = _feed(pool={"C": 5})
    engine = session.engine
    engine.state.free_cast_instance_ids.add(spell.instance_id)
    p1 = engine.state.player_by_id("p1")
    with pytest.raises(Exception):
        engine.cast_spell(p1, spell, targets=[victim], free=True)  # no {B} and no forage named: not castable
    assert spell.zone == Zone.HAND and sum(p1.mana_pool.pool.values()) == 5
    engine.cast_spell(p1, spell, targets=[victim], free=True, pay_additional=True,
                      graveyard_exile_choices=[food[0].instance_id])
    assert _live(session, food[0]).zone == Zone.GRAVEYARD and sum(p1.mana_pool.pool.values()) == 5  # forage, no mana


def test_feed_the_cycle_undo_clone_and_bots():
    session, spell, gy, food, victim = _feed()
    offer = _feed_offers(session, spell, victim)[True]
    twin = GameEngine(session.engine.state.clone())
    session.apply_action({**offer, "graveyard_exile_choices": [food[0].instance_id]}, "p1")
    assert _live(session, food[0]).zone == Zone.GRAVEYARD
    session.rewind(1)
    assert _live(session, food[0]).zone == Zone.BATTLEFIELD and len(twin.state.player_by_id("p1").graveyard) == 4
    from mtg_analyzer.services.bot_policies.smart2 import SmartBot2
    from mtg_analyzer.services.smart_bot2.choices import fill_costs

    filled = dict(offer)
    assert GreedyBot.fill_graveyard_exile_cost(offer, filled) and filled["graveyard_exile_choices"] == [food[0].instance_id]
    smart = fill_costs(SmartBot2("p1")._context(session.view("p1")), offer)
    assert smart["graveyard_exile_choices"] == [food[0].instance_id]
    session.apply_action({**offer, "graveyard_exile_choices": smart["graveyard_exile_choices"]}, "p1")
    session, spell, gy, food, victim = _feed(foods=0)  # no Food: the three cheapest cards are named
    offer = _feed_offers(session, spell, victim)[True]
    filled = dict(offer)
    assert GreedyBot.fill_graveyard_exile_cost(offer, filled) and len(filled["graveyard_exile_choices"]) == 3
    session.apply_action({**offer, "graveyard_exile_choices": filled["graveyard_exile_choices"]}, "p1")
    assert len(session.engine.state.player_by_id("p1").exile) == 3


# --- Forage as an activation cost (RULE 602.2b, 701.61a): Camellia, the Seedmiser ------------------------------------

def _camellia(graveyard=(0, 1, 2, 3), foods=1):
    engine = game()
    gy = _graveyard(engine, *graveyard)
    food = [filler(engine, f"Food{i}", "Artifact — Food", "p1") for i in range(foods)]
    camellia = card(engine, "Camellia, the Seedmiser")
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many(RICH)
    session = GameSession(engine, require_setup=False)
    offers = [a for a in session.legal_actions("p1")
              if a["type"] == "activate_ability" and a["instance_id"] == camellia.instance_id and a.get("graveyard_exile_cost")]
    return session, camellia, gy, food, offers


def test_camellia_forage_activation_announces_the_food_or_three_cards_and_honours_the_pick():
    session, camellia, gy, food, offers = _camellia(foods=2)
    assert len(offers) == 1
    cost = offers[0]["graveyard_exile_cost"]
    assert cost["forage"] is True and {f["instance_id"] for f in cost["food_options"]} == {f.instance_id for f in food}
    session.apply_action({**offers[0], "graveyard_exile_choices": [food[1].instance_id]}, "p1")
    assert _live(session, food[1]).zone == Zone.GRAVEYARD and _live(session, food[0]).zone == Zone.BATTLEFIELD
    assert not session.engine.state.player_by_id("p1").exile

    session, camellia, gy, food, offers = _camellia(foods=2)
    session.apply_action({**offers[0], "graveyard_exile_choices": [gy[3].instance_id, gy[1].instance_id, gy[2].instance_id]}, "p1")
    assert sorted(o.name for o in session.engine.state.player_by_id("p1").exile) == sorted(gy[i].name for i in (1, 2, 3))
    assert all(_live(session, f).zone == Zone.BATTLEFIELD for f in food)


def test_camellia_forage_activation_refused_picks_pay_nothing():
    session, camellia, gy, food, offers = _camellia()
    stranger = filler(session.engine, "Stranger", "Sorcery", "p2", zone=Zone.GRAVEYARD)
    before = _pool(session)
    bad_picks = ([], [gy[0].instance_id], [gy[0].instance_id, gy[1].instance_id, stranger.instance_id],
                 [food[0].instance_id, gy[0].instance_id], [gy[0].instance_id] * 3)
    for bad in bad_picks:
        with pytest.raises(Exception):
            session.apply_action({**offers[0], "graveyard_exile_choices": bad}, "p1")
        assert not session.engine.state.player_by_id("p1").exile and not session.engine.state.stack
        assert _live(session, food[0]).zone == Zone.BATTLEFIELD and _pool(session) == before


def test_camellia_forage_activation_needs_a_way_to_forage_and_undo_clone_bots():
    session, camellia, gy, food, offers = _camellia(graveyard=(0, 1), foods=0)
    assert offers == []  # two cards and no Food: forage is not possible
    session, camellia, gy, food, offers = _camellia()
    twin = GameEngine(session.engine.state.clone())
    offer = offers[0]
    filled = dict(offer)
    assert GreedyBot.fill_graveyard_exile_cost(offer, filled) and filled["graveyard_exile_choices"] == [food[0].instance_id]
    from mtg_analyzer.services.bot_policies.smart2 import SmartBot2
    from mtg_analyzer.services.smart_bot2.choices import fill_costs

    smart = fill_costs(SmartBot2("p1")._context(session.view("p1")), offer)
    assert smart["graveyard_exile_choices"] == [food[0].instance_id]
    session.apply_action({**offer, "graveyard_exile_choices": smart["graveyard_exile_choices"]}, "p1")
    assert _live(session, food[0]).zone == Zone.GRAVEYARD
    session.rewind(1)
    assert _live(session, food[0]).zone == Zone.BATTLEFIELD and len(twin.state.player_by_id("p1").graveyard) == 4


# --- Conspiracy Unraveler: "collect evidence 10 rather than pay the mana cost" is announced with the cast -------------

def _unraveler(values=(6, 5, 4, 1)):
    engine = game()
    gy = _graveyard(engine, *values)
    card(engine, "Conspiracy Unraveler")
    spell = card(engine, "Divination", zone=Zone.HAND)  # any spell the player cannot afford
    main_phase(engine)
    session = GameSession(engine, require_setup=False)
    offers = [a for a in session.legal_actions("p1")
              if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id and a.get("alt_cost")]
    return session, spell, gy, offers


def test_unraveler_alternative_cast_announces_the_evidence_and_honours_the_pick():
    session, spell, gy, offers = _unraveler()
    assert len(offers) == 1
    cost = offers[0]["graveyard_exile_cost"]
    assert cost["minimum_mana_value"] == 10 and {o["instance_id"] for o in cost["options"]} == {c.instance_id for c in gy}
    pick = [gy[0].instance_id, gy[2].instance_id]  # 6 + 4, not the highest values the engine would have taken first
    session.apply_action({**offers[0], "graveyard_exile_choices": pick}, "p1")
    assert sorted(o.name for o in session.engine.state.player_by_id("p1").exile) == sorted(gy[i].name for i in (0, 2))
    assert session.engine.state.stack[-1].obj.instance_id == spell.instance_id


def test_unraveler_alternative_cast_a_short_or_foreign_pick_is_refused_with_nothing_paid():
    session, spell, gy, offers = _unraveler()
    stranger = filler(session.engine, "Stranger", "Sorcery", "p2", mv=9, zone=Zone.GRAVEYARD)
    for bad in ([], [gy[0].instance_id], [gy[0].instance_id, stranger.instance_id], [gy[0].instance_id, gy[0].instance_id]):
        with pytest.raises(Exception):
            session.apply_action({**offers[0], "graveyard_exile_choices": bad}, "p1")
        assert not session.engine.state.stack and not session.engine.state.player_by_id("p1").exile
        assert _live(session, spell).zone == Zone.HAND


def test_unraveler_alternative_cast_undo_clone_and_bots():
    session, spell, gy, offers = _unraveler()
    twin = GameEngine(session.engine.state.clone())
    filled = dict(offers[0])
    assert GreedyBot.fill_graveyard_exile_cost(offers[0], filled)
    from mtg_analyzer.services.bot_policies.smart2 import SmartBot2
    from mtg_analyzer.services.smart_bot2.choices import fill_costs

    smart = fill_costs(SmartBot2("p1")._context(session.view("p1")), offers[0])
    total = sum(c.mana_value for c in gy if c.instance_id in smart["graveyard_exile_choices"])
    assert total >= 10 and len(smart["graveyard_exile_choices"]) == 2  # the fewest cards that reach the total
    session.apply_action({**offers[0], **smart}, "p1")
    assert len(session.engine.state.player_by_id("p1").exile) == 2
    session.rewind(1)
    assert not session.engine.state.player_by_id("p1").exile and len(twin.state.player_by_id("p1").graveyard) == 4


def test_unraveler_on_a_spell_with_its_own_collect_evidence_pays_both_from_one_answer():
    """RULE 601.2b, 118.9: the additional evidence (8) takes the picks up to its total, the alternative cost (10) the rest."""
    from mtg_analyzer.services.bot_policies.smart2 import SmartBot2
    from mtg_analyzer.services.smart_bot2.choices import fill_costs

    engine = game()
    gy = _graveyard(engine, 5, 4, 7, 3, 1, 9)
    card(engine, "Conspiracy Unraveler")
    spell = card(engine, "Analyze the Pollen", zone=Zone.HAND)
    main_phase(engine)
    session = GameSession(engine, require_setup=False)
    offer = next(a for a in session.legal_actions("p1") if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id
                 and a.get("alt_cost") and a.get("graveyard_exile_costs"))
    assert [c["minimum_mana_value"] for c in offer["graveyard_exile_costs"]] == [8, 10]
    ids = [c.instance_id for c in gy]
    for short in (ids[:2], [ids[0], ids[1], ids[2]]):  # 9 for the first; nothing / 7 of 10 for the second
        with pytest.raises(Exception):
            session.apply_action({**offer, "graveyard_exile_choices": short}, "p1")
        assert not session.engine.state.stack and not session.engine.state.player_by_id("p1").exile
    greedy, smart = dict(offer), fill_costs(SmartBot2("p1")._context(session.view("p1")), offer)
    assert GreedyBot.fill_graveyard_exile_cost(offer, greedy)
    for filled in (greedy, smart):  # what a bot announces is accepted as it stands
        session.apply_action({**offer, **filled}, "p1")
        assert len(session.engine.state.stack) == 1
        session.rewind(1)
    session.apply_action({**offer, "graveyard_exile_choices": ids[:4]}, "p1")  # 5 + 4, then 7 + 3
    state = session.engine.state
    assert {o.instance_id for o in state.player_by_id("p1").exile} == set(ids[:4])
    assert state.stack[-1].obj.instance_id == spell.instance_id


def test_unraveler_does_not_offer_both_evidence_costs_when_the_graveyard_covers_only_one():
    engine = game()
    _graveyard(engine, 6, 5, 4)  # 15 of the 18 both costs need
    card(engine, "Conspiracy Unraveler")
    spell = card(engine, "Analyze the Pollen", zone=Zone.HAND)
    main_phase(engine)
    offers = [a for a in GameSession(engine, require_setup=False).legal_actions("p1")
              if a.get("instance_id") == spell.instance_id and a.get("alt_cost")]
    assert len(offers) == 1 and not offers[0].get("pay_additional")


# --- Mana-ability costs (RULE 605.3: no stack, still the player's pick): Cryptex, Thornvault Forager --------------------

def _mana_source(name, graveyard=(1, 2, 3, 4), foods=1):
    engine = game()
    gy = _graveyard(engine, *graveyard)
    food = [filler(engine, f"Food{i}", "Artifact — Food", "p1") for i in range(foods)]
    source = card(engine, name)
    main_phase(engine)
    session = GameSession(engine, require_setup=False)
    offers = [a for a in session.legal_actions("p1") if a["type"] == "tap_for_mana" and a["instance_id"] == source.instance_id
              and a.get("graveyard_exile_cost")]
    return session, source, gy, food, offers


def test_cryptex_mana_ability_announces_the_evidence_and_honours_the_pick():
    session, source, gy, food, offers = _mana_source("Cryptex")
    assert len(offers) == 1 and offers[0]["graveyard_exile_cost"]["minimum_mana_value"] == 3
    pick = [gy[0].instance_id, gy[1].instance_id]  # 1 + 2, not the single highest card the engine would take
    session.apply_action({**offers[0], "graveyard_exile_choices": pick}, "p1")
    assert sorted(o.name for o in session.engine.state.player_by_id("p1").exile) == sorted(gy[i].name for i in (0, 1))
    assert not session.engine.state.stack  # RULE 605.3b: a mana ability does not use the stack
    assert sum(session.engine.state.player_by_id("p1").mana_pool.pool.values()) == 1


def test_cryptex_mana_ability_a_short_pick_is_refused_with_nothing_paid():
    session, source, gy, food, offers = _mana_source("Cryptex")
    for bad in ([], [gy[0].instance_id], [gy[0].instance_id, gy[0].instance_id]):
        with pytest.raises(Exception):
            session.apply_action({**offers[0], "graveyard_exile_choices": bad}, "p1")
        live = _live(session, source)
        assert not live.tapped and not session.engine.state.player_by_id("p1").exile
        assert sum(session.engine.state.player_by_id("p1").mana_pool.pool.values()) == 0


def test_thornvault_forager_mana_ability_the_player_names_the_food_or_the_cards():
    session, source, gy, food, offers = _mana_source("Thornvault Forager", foods=2)
    assert len(offers) == 1 and offers[0]["graveyard_exile_cost"]["forage"] is True
    session.apply_action({**offers[0], "graveyard_exile_choices": [food[1].instance_id]}, "p1")
    assert _live(session, food[1]).zone == Zone.GRAVEYARD and _live(session, food[0]).zone == Zone.BATTLEFIELD
    assert sum(session.engine.state.player_by_id("p1").mana_pool.pool.values()) == 2

    session, source, gy, food, offers = _mana_source("Thornvault Forager", foods=2)
    for bad in ([], [gy[0].instance_id], [food[0].instance_id, food[1].instance_id]):
        with pytest.raises(Exception):
            session.apply_action({**offers[0], "graveyard_exile_choices": bad}, "p1")
        assert not session.engine.state.player_by_id("p1").exile and all(_live(session, f).zone == Zone.BATTLEFIELD for f in food)
    session.apply_action({**offers[0], "graveyard_exile_choices": [gy[3].instance_id, gy[0].instance_id, gy[1].instance_id]}, "p1")
    assert sorted(o.name for o in session.engine.state.player_by_id("p1").exile) == sorted(gy[i].name for i in (0, 1, 3))


@pytest.mark.parametrize("name", ["Cryptex", "Thornvault Forager"])
def test_automatic_mana_payment_never_spends_graveyard_cards_or_a_food_on_its_own(name):
    from mtg_analyzer.models.mana.mana_cost import ManaCost

    engine = game()
    _graveyard(engine, 1, 2, 3, 4)
    food = filler(engine, "Food0", "Artifact — Food", "p1")
    card(engine, name)
    main_phase(engine)
    p1 = engine.state.player_by_id("p1")
    with pytest.raises(ValueError):
        engine.auto_tap_for(p1, cost=ManaCost.parse("{G}{G}"))  # only the evidence / forage ability could pay two
    assert not p1.exile and engine.state.find_object(food.instance_id).zone == Zone.BATTLEFIELD


@pytest.mark.parametrize("name", ["Cryptex", "Thornvault Forager"])
def test_mana_ability_bots_never_tap_a_graveyard_spending_source_on_their_own(name):
    from mtg_analyzer.services.bot_policies.mana_maximizer import ManaMaximizerBot

    session, source, gy, food, offers = _mana_source(name)
    actions = [a for a in session.legal_actions("p1") if a["type"] == "tap_for_mana"]
    view = session.view("p1")
    for bot in (GreedyBot("p1"), ManaMaximizerBot("p1")):
        choice = bot.play(view, actions)
        assert choice is None or choice.get("ability_index") != offers[0]["ability_index"]  # Forager's plain {T} ability is fine
    from mtg_analyzer.services.bot_policies.smart2 import SmartBot2
    from mtg_analyzer.services.smart_bot2.choices import fill_costs

    filled = fill_costs(SmartBot2("p1")._context(view), offers[0])  # a bot that does tap it names its own pick
    assert filled["graveyard_exile_choices"]
    session.apply_action({**offers[0], **filled}, "p1")
    assert len(session.engine.state.player_by_id("p1").exile) + sum(
        _live(session, f).zone == Zone.GRAVEYARD for f in food) >= 1


# --- Two graveyard-exile costs on one cast (RULE 601.2b): Kotis's three cards plus the spell's own collect evidence ------

def _kotis_two_costs(spell_name, foods=1):
    engine = game()
    card(engine, "Kotis, Sibsig Champion")
    spell = card(engine, spell_name, zone=Zone.GRAVEYARD)
    rest = [filler(engine, f"G{i}", "Sorcery", "p1", mv=i + 1, zone=Zone.GRAVEYARD) for i in range(8)]
    food = [filler(engine, f"Food{i}", "Artifact — Food", "p1") for i in range(foods)]
    victim = filler(engine, "Victim", power=2, toughness=2, player="p2")
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many(RICH)
    session = GameSession(engine, require_setup=False)
    offers = [dict(a) for a in session.legal_actions("p1") if a["type"] == "cast_spell" and a["instance_id"] == spell.instance_id]
    for offer in offers:
        offer["targets"] = []
    return session, spell, rest, food, {bool(o.get("pay_additional")): o for o in offers}


def test_a_cast_with_two_exile_costs_offers_both_and_the_player_names_every_card():
    session, spell, rest, food, offers = _kotis_two_costs("Crimestopper Sprite")
    offer = offers[True]
    assert [c["kind"] for c in offer["graveyard_exile_costs"]] == ["grant", "evidence"]
    assert offer["graveyard_exile_cost"] == offer["graveyard_exile_costs"][0]
    assert offer["graveyard_exile_costs"][1]["minimum_mana_value"] == 6
    kotis = [rest[7].instance_id, rest[0].instance_id, rest[3].instance_id]  # mana values 8, 1 and 4: the three cards Kotis eats
    evidence = [rest[6].instance_id]  # 7 alone reaches "collect evidence 6"
    session.apply_action({**offer, "graveyard_exile_choices": kotis + evidence}, "p1")
    assert sorted(o.name for o in session.engine.state.player_by_id("p1").exile) == ["G0", "G3", "G6", "G7"]


def test_a_cast_with_two_exile_costs_refuses_a_card_named_twice_or_a_short_answer_with_nothing_paid():
    session, spell, rest, food, offers = _kotis_two_costs("Crimestopper Sprite")
    ids = [rest[i].instance_id for i in range(8)]
    for bad in ([ids[0], ids[1], ids[2]], [ids[0], ids[1], ids[2], ids[3]],  # evidence 4 < 6
                [ids[0], ids[1], ids[2], ids[2], ids[7]], [ids[0], ids[1], ids[2], ids[0], ids[7]]):
        with pytest.raises(Exception):
            session.apply_action({**offers[True], "graveyard_exile_choices": bad}, "p1")
        assert not session.engine.state.player_by_id("p1").exile and not session.engine.state.stack


def test_a_cast_with_two_exile_costs_bots_name_both():
    session, spell, rest, food, offers = _kotis_two_costs("Crimestopper Sprite")
    offer = offers[True]
    filled = dict(offer)
    assert GreedyBot.fill_graveyard_exile_cost(offer, filled)
    session.apply_action({**offer, "graveyard_exile_choices": filled["graveyard_exile_choices"]}, "p1")
    assert len(session.engine.state.player_by_id("p1").exile) >= 4 and session.engine.state.stack
    from mtg_analyzer.services.bot_policies.smart2 import SmartBot2
    from mtg_analyzer.services.smart_bot2.choices import fill_costs

    session, spell, rest, food, offers = _kotis_two_costs("Crimestopper Sprite")
    smart = fill_costs(SmartBot2("p1")._context(session.view("p1")), offers[True])
    session.apply_action({**offers[True], **smart}, "p1")
    assert session.engine.state.stack and len(session.engine.state.player_by_id("p1").exile) >= 4


# --- Probes of the other collect-evidence / forage cards: every one lets the paying player pick ------------------------

def _resolves_to_a_pick(engine):
    """Say yes to every "you may" until a real graveyard question (or nothing) is left; returns the open choice's kind."""
    for _ in range(4):
        if _kind(engine) in ("choose_objects", "forage"):
            return _kind(engine)
        if engine.state.pending_choice is None:
            return None
        engine.resolve_pending_choice("pay" if _kind(engine) == "pay_cost_then" else "do")
    return _kind(engine)


@pytest.mark.parametrize("name,values", [("Izoni, Center of the Web", (1, 2, 3, 5))])
def test_probe_enters_collect_evidence_the_player_picks(name, values):
    engine = game()
    gy = _graveyard(engine, *values)
    cast(engine, card(engine, name, zone=Zone.HAND))
    assert _resolves_to_a_pick(engine) == "choose_objects" and _option_ids(engine) == [str(c.instance_id) for c in gy]
    engine.resolve_pending_choice(str(gy[3].instance_id))
    engine.resolve_pending_choice("decline")
    engine.resolve_until_stable()
    assert _exiled(engine) == [gy[3].name]


@pytest.mark.parametrize("name", ["Bushy Bodyguard", "Treetop Sentries", "Curious Forager"])
def test_probe_enters_forage_the_player_names_the_food_or_the_cards(name):
    engine = game()
    gy = _graveyard(engine, 1, 2, 3, 4)
    food = [filler(engine, f"Food{i}", "Artifact — Food", "p1") for i in range(2)]
    cast(engine, card(engine, name, zone=Zone.HAND))
    assert _resolves_to_a_pick(engine) == "forage" and _option_ids(engine) == ["food", "graveyard"]
    engine.resolve_pending_choice("food")
    assert _kind(engine) in ("choose_objects", "forage") or engine.state.pending_choice is not None
    options = _option_ids(engine)
    assert options == [str(f.instance_id) for f in food]  # which Food is the player's pick
    engine.resolve_pending_choice(str(food[1].instance_id))
    engine.resolve_until_stable()
    live = {f.instance_id: engine.state.find_object(f.instance_id).zone for f in food}
    assert live == {food[0].instance_id: Zone.BATTLEFIELD, food[1].instance_id: Zone.GRAVEYARD}
    assert not _exiled(engine)


def test_probe_sample_collector_attack_trigger_asks_which_cards():
    engine = game()
    gy = _graveyard(engine, 1, 2, 3)
    collector = card(engine, "Sample Collector")
    collector.summoning_sick = False
    step(engine, "declare_attackers")
    engine.declare_attackers(engine.state.player_by_id("p1"), [collector])
    engine.resolve_until_stable()
    assert _resolves_to_a_pick(engine) == "choose_objects"
    assert _option_ids(engine) == [str(c.instance_id) for c in gy]


@pytest.mark.parametrize("name,minimum", [("Forensic Researcher", 3), ("Polygraph Orb", 3), ("Hedge Whisperer", 4)])
def test_probe_activated_collect_evidence_cards_announce_the_cards_and_honour_the_pick(name, minimum):
    engine = game()
    gy = _graveyard(engine, 1, 2, 3, 4)
    source = card(engine, name)
    filler(engine, "Their creature", power=3, toughness=3, player="p2")
    land = filler(engine, "Forest", "Land", "p1")
    main_phase(engine)
    engine.state.player_by_id("p1").mana_pool.add_many(RICH)
    session = GameSession(engine, require_setup=False)
    offers = [a for a in session.legal_actions("p1") if a["type"] == "activate_ability" and a["instance_id"] == source.instance_id
              and a.get("graveyard_exile_cost")]
    assert len(offers) == 1 and offers[0]["graveyard_exile_cost"]["minimum_mana_value"] == minimum
    cost = offers[0]["graveyard_exile_cost"]
    pick = [gy[3].instance_id] if minimum == 4 else [gy[0].instance_id, gy[1].instance_id]
    action = {**offers[0], "graveyard_exile_choices": pick}
    if offers[0].get("requires_target"):
        action["targets"] = [{"instance_id": next(o.instance_id for o in engine.state.battlefield if o.name == (
            "Their creature" if name == "Forensic Researcher" else "Forest"))}]
    session.apply_action(action, "p1")
    assert sorted(o.instance_id for o in session.engine.state.player_by_id("p1").exile) == sorted(pick)
    assert land and cost["count_max"] == 4


def test_probe_axebane_ferox_ward_asks_the_caster_which_cards():
    engine = game()
    ferox = card(engine, "Axebane Ferox", player="p1")
    gy = _graveyard(engine, 1, 2, 3, 5, player="p2")
    bolt = card(engine, "Lightning Bolt", player="p2", zone=Zone.HAND)
    engine.state.active_player_index = 1
    main_phase(engine)
    p2 = engine.state.player_by_id("p2")
    p2.mana_pool.add_many(RICH)
    engine.cast_spell(p2, bolt, targets=[ferox])
    engine.resolve_until_stable()
    assert _kind(engine) in ("ward", "choose_objects")
    if _kind(engine) == "ward":
        engine.resolve_pending_choice("pay")
    assert _kind(engine) == "choose_objects" and _option_ids(engine) == [str(c.instance_id) for c in gy]
