"""MEC-194 -- extra votes (RULE 701.38d), the "players finish voting" event and repeated villainous choices (701.55c).

Cards: Brago's Representative, Ballot Broker, Tivit, The Valeyard (extra votes; Valeyard and the villainous choice),
Grudge Keeper, Erestor of the Council, Model of Unity (finish-voting triggers). Each is played in a real engine.
"""
from __future__ import annotations

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.events import EventType
from mtg_analyzer.models.game.game_object import GameObject, Zone


def _engine(players=3):
    seats = [(f"p{i+1}", chr(65 + i), []) for i in range(players)]
    eng = GameEngine.new_game(seats, starting_life=20, starting_hand=0)
    eng.begin_turn()
    eng.state.current_step = "main1"
    for p in eng.state.players:
        for i in range(8):
            p.library.append(GameObject(
                Card(id=f"{p.id}L{i}", name=f"Filler{i}", type_line="Land — Plains"), owner_id=p.id, zone=Zone.LIBRARY))
    return eng, eng.state


def _permanent(st, name, type_line, pid="p1", **kw) -> GameObject:
    o = GameObject(Card(id=name[:6], name=name, type_line=type_line, **kw), owner_id=pid, zone=Zone.BATTLEFIELD)
    o.controller_id = pid
    st.add_to_battlefield(o)
    bind_from_catalogue(o)
    return o


def _vote(eng, src, options=("a", "b")):
    eng.rules._request_vote(
        source=src, controller_id="p1", options=list(options),
        per_vote_specs=[{"option": 0, "effects": [{"type": "gain_life", "params": {"amount": 1}}], "scale": 1}],
    )


def _ask(st):
    assert st.pending_choice and st.pending_choice["kind"] == "vote", st.pending_choice
    return st.pending_choice["player_id"]


def _ballots(eng, st, src, answers, players=2):
    """Cast ``answers`` (in ask order) and return the finishing ballots from the fired event."""
    for ans in answers:
        _ask(st)
        eng.resolve_pending_choice(ans)
    eng.resolve_until_stable()
    return [e for e in st.event_log if e.type == EventType.PLAYERS_FINISHED_VOTING]


def test_brago_gives_a_forced_extra_vote_before_the_next_player_votes():
    eng, st = _engine(2)
    src = _permanent(st, "Vote Source", "Sorcery")
    _permanent(st, "Brago's Representative", "Creature — Human Advisor", is_creature=True, power=1, toughness=1)
    _vote(eng, src)
    order = []
    for ans in ["0", "1", "0"]:
        order.append(_ask(st))
        assert not any(o["id"] == "decline" for o in st.pending_choice["options"])  # forced, not declinable
        eng.resolve_pending_choice(ans)
    assert order == ["p1", "p1", "p2"]
    events = [e for e in st.event_log if e.type == EventType.PLAYERS_FINISHED_VOTING]
    assert events[-1].get("ballots") == [["p1", 0], ["p1", 1], ["p2", 0]]


def test_brago_is_cumulative_and_only_helps_its_controller():
    eng, st = _engine(2)
    src = _permanent(st, "Vote Source", "Sorcery")
    for _ in range(2):
        _permanent(st, "Brago's Representative", "Creature — Human Advisor", is_creature=True, power=1, toughness=1)
    _permanent(st, "Brago's Representative", "Creature — Human Advisor", pid="p2", is_creature=True, power=1, toughness=1)
    _vote(eng, src)
    order = [_ask(st)]
    for _ in range(4):
        eng.resolve_pending_choice("0")
        if st.pending_choice:
            order.append(_ask(st))
    assert order == ["p1", "p1", "p1", "p2", "p2"]


def test_ballot_broker_extra_vote_is_optional_and_the_first_is_mandatory():
    eng, st = _engine(2)
    src = _permanent(st, "Vote Source", "Sorcery")
    _permanent(st, "Ballot Broker", "Creature — Human Advisor", is_creature=True, power=1, toughness=1)
    _vote(eng, src)
    first = st.pending_choice
    assert first["player_id"] == "p1" and not any(o["id"] == "decline" for o in first["options"])
    eng.resolve_pending_choice("1")
    second = st.pending_choice
    assert second["player_id"] == "p1" and any(o["id"] == "decline" for o in second["options"])
    eng.resolve_pending_choice("decline")
    assert _ask(st) == "p2"
    eng.resolve_pending_choice("0")
    eng.resolve_until_stable()
    assert [e for e in st.event_log if e.type == EventType.PLAYERS_FINISHED_VOTING][-1].get("ballots") == [
        ["p1", 1], ["p2", 0]]


def test_ballot_broker_accepting_the_extra_vote_counts_it():
    eng, st = _engine(2)
    src = _permanent(st, "Vote Source", "Sorcery")
    _permanent(st, "Ballot Broker", "Creature — Human Advisor", is_creature=True, power=1, toughness=1)
    _vote(eng, src)
    eng.resolve_pending_choice("0")
    eng.resolve_pending_choice("0")   # accept: a second vote for option 0
    eng.resolve_pending_choice("1")   # p2
    eng.resolve_until_stable()
    assert st.player_by_id("p1").life == 22   # per_vote gain_life scaled by the 2 votes for option 0


def test_tivit_enters_votes_and_makes_clues_and_treasures_with_an_extra_vote():
    eng, st = _engine(2)
    tivit = _permanent(st, "Tivit, Seller of Secrets", "Legendary Creature — Sphinx Rogue",
                       is_creature=True, power=3, toughness=3)
    eng.resolve_until_stable()
    # re-fire the enters trigger the way a cast would: drive the bound ability through the event bus
    from mtg_analyzer.models.game.events import GameEvent
    st.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=tivit.instance_id, controller_id="p1",
                            player_id="p1", card_types=["creature"], object=tivit.name))
    eng.resolve_until_stable()
    assert _ask(st) == "p1"
    eng.resolve_pending_choice("0")                  # evidence
    assert "decline" in [o["id"] for o in st.pending_choice["options"]]   # Tivit's own extra vote
    eng.resolve_pending_choice("1")                  # bribery
    assert _ask(st) == "p2"
    eng.resolve_pending_choice("0")                  # evidence
    eng.resolve_until_stable()
    names = sorted(o.card.name for o in st.battlefield if o.is_token)
    assert names.count("Clue") == 2 and names.count("Treasure") == 1


def test_valeyard_opponent_faces_a_villainous_choice_twice_and_the_valeyard_may_vote_extra():
    eng, st = _engine(2)
    src = _permanent(st, "Choice Source", "Sorcery")
    _permanent(st, "The Valeyard", "Legendary Creature — Time Lord Noble", is_creature=True, power=4, toughness=4)
    eng.rules._request_villainous_choice(
        src, "p1", facing_ids=["p2"],
        option_a=[{"type": "lose_life", "params": {"amount": 3, "target_kind": "player"}}],
        option_b=[{"type": "lose_life", "params": {"amount": 1, "target_kind": "player"}}],
    )
    assert st.pending_choice["kind"] == "villainous_choice" and st.pending_choice["player_id"] == "p2"
    eng.resolve_pending_choice("0")
    assert st.pending_choice["kind"] == "villainous_choice" and st.pending_choice["player_id"] == "p2"
    eng.resolve_pending_choice("1")   # "the same or different choices"
    assert st.pending_choice is None
    assert st.player_by_id("p2").life == 20 - 3 - 1
    # The Valeyard's own controller faces it once (it only repeats for opponents), and votes optionally twice
    eng.rules._request_villainous_choice(src, "p1", facing_ids=["p1"],
                                         option_a=[{"type": "lose_life", "params": {"amount": 1}}], option_b=[])
    eng.resolve_pending_choice("0")
    assert st.pending_choice is None
    _vote(eng, src)
    eng.resolve_pending_choice("0")
    assert "decline" in [o["id"] for o in st.pending_choice["options"]]


def test_two_valeyards_make_an_opponent_face_it_three_times():
    eng, st = _engine(3)
    src = _permanent(st, "Choice Source", "Sorcery")
    for pid in ("p1", "p3"):   # legendary: one per controller; both are opponents of p2
        _permanent(st, "The Valeyard", "Legendary Creature — Time Lord Noble", pid=pid, is_creature=True,
                   power=4, toughness=4)
    eng.rules._request_villainous_choice(src, "p1", facing_ids=["p2"], option_a=[], option_b=[])
    n = 0
    while st.pending_choice:
        eng.resolve_pending_choice("0")
        n += 1
    assert n == 3


def test_grudge_keeper_drains_only_opponents_who_voted_apart_once():
    eng, st = _engine(3)
    src = _permanent(st, "Vote Source", "Sorcery")
    _permanent(st, "Grudge Keeper", "Creature — Zombie Wizard", is_creature=True, power=2, toughness=2)
    _permanent(st, "Brago's Representative", "Creature — Human Advisor", pid="p3", is_creature=True, power=1, toughness=1)
    _vote(eng, src)
    for ans in ["0", "0", "1", "0"]:   # p1 a; p2 a (alike); p3 b then a (one apart choice, one alike)
        _ask(st)
        eng.resolve_pending_choice(ans)
    eng.resolve_until_stable()
    life = {p.id: p.life for p in st.players}
    assert life["p2"] == 20 and life["p3"] == 20 - 2
    assert life["p1"] == 20 + 3   # the vote's own per-vote gain (three votes for a); Grudge Keeper's drain is not self-aimed


def test_grudge_keeper_two_apart_choices_still_costs_two_life_once():
    eng, st = _engine(2)
    src = _permanent(st, "Vote Source", "Sorcery")
    _permanent(st, "Grudge Keeper", "Creature — Zombie Wizard", is_creature=True, power=2, toughness=2)
    _permanent(st, "Brago's Representative", "Creature — Human Advisor", pid="p2", is_creature=True, power=1, toughness=1)
    _vote(eng, src, options=("a", "b", "c"))
    for ans in ["0", "1", "2"]:   # p1 votes a; p2 votes b and c, both choices p1 didn't vote for
        _ask(st)
        eng.resolve_pending_choice(ans)
    eng.resolve_until_stable()
    assert st.player_by_id("p2").life == 18


def test_grudge_keeper_triggers_after_the_vote_resolves_even_for_object_votes():
    eng, st = _engine(2)
    src = _permanent(st, "Vote Source", "Sorcery")
    _permanent(st, "Grudge Keeper", "Creature — Zombie Wizard", is_creature=True, power=2, toughness=2)
    a = _permanent(st, "Their Bear", "Creature — Bear", pid="p2", is_creature=True, power=2, toughness=2)
    b = _permanent(st, "Their Ox", "Creature — Ox", pid="p2", is_creature=True, power=2, toughness=2)
    eng.rules._request_object_vote(source=src, controller_id="p1", candidates=[a, b], outcome="exile")
    eng.resolve_pending_choice(str(a.instance_id))
    eng.resolve_pending_choice(str(b.instance_id))
    eng.resolve_until_stable()
    assert st.player_by_id("p2").life == 18   # voted for b, which p1 did not vote for
    assert a.zone == Zone.EXILE and b.zone == Zone.EXILE   # tied for most votes


def test_erestor_treasure_for_alike_scry_for_apart_and_always_draws():
    eng, st = _engine(3)
    src = _permanent(st, "Vote Source", "Sorcery")
    _permanent(st, "Erestor of the Council", "Legendary Creature — Elf Noble", is_creature=True, power=2, toughness=3)
    hand_before = len(st.player_by_id("p1").hand)
    _vote(eng, src)
    for ans in ["0", "0", "1"]:   # p1 a; p2 a (alike -> Treasure); p3 b (apart -> scry 1)
        _ask(st)
        eng.resolve_pending_choice(ans)
    eng.resolve_until_stable()
    scries = []
    while st.pending_choice:
        scries.append((st.pending_choice["kind"], st.pending_choice["player_id"]))
        eng.resolve_pending_choice(None)   # decline: leave the top card where it is
        eng.resolve_until_stable()
    assert scries == [("scry", "p1")]      # X = 1 (only p3 voted apart), and it is Erestor's controller who scries
    treasures = [o for o in st.battlefield if o.is_token and o.card.name == "Treasure"]
    assert [o.controller_id for o in treasures] == ["p2"]
    assert len(st.player_by_id("p1").hand) == hand_before + 1


def test_erestor_an_opponent_with_two_votes_counts_in_both_groups():
    eng, st = _engine(2)
    src = _permanent(st, "Vote Source", "Sorcery")
    _permanent(st, "Erestor of the Council", "Legendary Creature — Elf Noble", is_creature=True, power=2, toughness=3)
    _permanent(st, "Brago's Representative", "Creature — Human Advisor", pid="p2", is_creature=True, power=1, toughness=1)
    _vote(eng, src)
    for ans in ["0", "0", "1"]:
        _ask(st)
        eng.resolve_pending_choice(ans)
    eng.resolve_until_stable()
    assert any(o.is_token and o.card.name == "Treasure" and o.controller_id == "p2" for o in st.battlefield)
    assert st.pending_choice is not None   # the scry 1 for the one apart opponent is open


def test_model_of_unity_each_alike_player_may_scry():
    eng, st = _engine(3)
    src = _permanent(st, "Vote Source", "Sorcery")
    _permanent(st, "Model of Unity", "Artifact")
    _vote(eng, src)
    for ans in ["0", "0", "1"]:   # p1 a; p2 a (alike); p3 b (apart: no scry)
        _ask(st)
        eng.resolve_pending_choice(ans)
    eng.resolve_until_stable()
    asked = []
    while st.pending_choice:
        ch = st.pending_choice
        asked.append((ch["kind"], ch["player_id"]))
        eng.resolve_pending_choice("yes" if ch["kind"] == "composite_optional" else None)
        eng.resolve_until_stable()
    kinds_by_player = {pid: [k for k, p in asked if p == pid] for pid in ("p1", "p2", "p3")}
    assert kinds_by_player["p1"] and kinds_by_player["p2"] and not kinds_by_player["p3"]
