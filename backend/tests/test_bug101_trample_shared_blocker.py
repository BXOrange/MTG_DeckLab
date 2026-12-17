"""BUG-101 -- the trample floor counts damage other creatures assign the same blocker this step.

RULE 702.19b: "When checking for assigned lethal damage, take into account damage already marked on the creature
and damage from other creatures that's being assigned during the same combat damage step". RULE 510.1e: the
player's *total* assignment is what gets checked, so the verdict cannot depend on the order the creatures are asked
in. The CR example: a 2/2 that blocks a 1/1 and a 3/3 trampler can take 1 + 1 while 2 tramples over.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.combat_damage_division import AUTO_OPTION_ID, CHOICE_KIND
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone


def _creature(name, power, toughness, keywords=None):
    return Card(id=name, name=name, type_line="Creature — Human", is_creature=True,
                power=power, toughness=toughness, oracle_text="", keywords=list(keywords or []))


def _put(eng, card, controller="p1"):
    obj = GameObject(card, owner_id=controller, zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _key(obj):
    return f"o{obj.instance_id}"


def _board(attackers, toughness, *, ask=True, defender=None, marked=0, blocker_power=0):
    """``attackers``: (name, power, keywords) tuples all blocked by one Wall that blocks every one of them."""
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)
    eng.state.interactive_combat_damage = ask
    made = [_put(eng, _creature(n, p, 9, kw)) for n, p, kw in attackers]
    wall = _put(eng, _creature("Wall", blocker_power, toughness), "p2")
    wall.damage_marked = marked
    eng.recompute_continuous_effects()
    eng.start()
    while eng.state.current_step != "declare_attackers":
        eng.advance_step()
    eng.declare_attackers(eng.state.active_player, [
        {"attacker": a, "defender": defender(eng)} if defender else a for a in made])
    eng.advance_step()
    # Direct block fields stand in for a "can block additional creatures" grant.
    wall.blocking = made[0].instance_id
    wall.additional_blocking = [a.instance_id for a in made[1:]]
    for a in made:
        a.is_blocked = True
        a.blocked_by = [wall.instance_id]
    for _ in range(8):
        if eng.state.pending_choice or eng.state.current_step == "end_combat":
            break
        eng.advance_step()
    return eng, made, wall


def _life(eng):
    return eng.state.player_by_id("p2").life


TRAMPLE = ["Trample"]


def _shared_board(reverse):
    """Trampler (5) is blocked by Wall (toughness 4) alone; Pup (3) is blocked by Wall and Rat, so both are asked.
    ``reverse`` puts the trampler first in the question order."""
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)
    eng.state.interactive_combat_damage = True
    trampler = _put(eng, _creature("Trampler", 5, 9, TRAMPLE))
    pup = _put(eng, _creature("Pup", 3, 9))
    wall = _put(eng, _creature("Wall", 0, 4), "p2")
    rat = _put(eng, _creature("Rat", 0, 9), "p2")
    eng.recompute_continuous_effects()
    eng.start()
    while eng.state.current_step != "declare_attackers":
        eng.advance_step()
    eng.declare_attackers(eng.state.active_player, [trampler, pup])
    eng.advance_step()
    wall.blocking, wall.additional_blocking = trampler.instance_id, [pup.instance_id]
    rat.blocking = pup.instance_id
    trampler.is_blocked, trampler.blocked_by = True, [wall.instance_id]
    pup.is_blocked, pup.blocked_by = True, [wall.instance_id, rat.instance_id]
    for _ in range(8):
        if eng.state.pending_choice:
            break
        eng.advance_step()
    queue = eng.state.combat_damage_division["queue"]
    assert {d["source_name"] for d in queue} == {"Trampler", "Pup"}
    if reverse:
        queue.reverse()
        eng.state.pending_choice = None
        from mtg_analyzer.game import combat_damage_division as division
        division._ask(eng.rules, queue[0])
    return eng, trampler, pup, wall, rat


@pytest.mark.parametrize("reverse", [False, True])
def test_trampler_may_rely_on_another_attacker_in_either_question_order(reverse):
    """CR 702.19b example shape: Wall takes 3 from Pup, so the trampler needs only 1 on it and 4 trample over."""
    eng, trampler, pup, wall, rat = _shared_board(reverse)
    answers = {"Trampler": [f"{_key(wall)}:1", "pp2:4"], "Pup": [f"{_key(wall)}:3"]}
    while eng.state.pending_choice:
        eng.resolve_pending_choice(answers[eng.state.pending_choice["creature_name"]])
    assert _life(eng) == 16 and wall not in eng.state.battlefield


@pytest.mark.parametrize("reverse", [False, True])
def test_total_too_low_is_refused_in_either_order_and_the_player_asks_again(reverse):
    eng, trampler, pup, wall, rat = _shared_board(reverse)
    answers = {"Trampler": [f"{_key(wall)}:1", "pp2:4"], "Pup": [f"{_key(wall)}:2", f"{_key(rat)}:1"]}  # 1 + 2 < 4
    first = eng.state.pending_choice["creature_name"]
    eng.resolve_pending_choice(answers[first])
    with pytest.raises(ValueError, match="lethal"):
        eng.resolve_pending_choice(answers[eng.state.pending_choice["creature_name"]])
    assert _life(eng) == 20 and wall in eng.state.battlefield  # nothing dealt
    # Back at the moment before the player began assigning (RULE 510.1e): every creature of theirs is asked again.
    pending = eng.state.pending_choice
    assert "lethal" in pending["error"] and len(eng.state.combat_damage_division["queue"]) == 2
    answers["Pup"] = [f"{_key(wall)}:3"]
    while eng.state.pending_choice:
        eng.resolve_pending_choice(answers[eng.state.pending_choice["creature_name"]])
    assert _life(eng) == 16 and wall not in eng.state.battlefield


def test_prompt_floor_is_the_part_that_holds_whatever_the_others_assign():
    eng, made, wall = _board((("Trampler", 5, TRAMPLE), ("Pup", 3, [])), 4)
    recipient = next(r for r in eng.state.pending_choice["recipients"] if r["key"] == _key(wall))
    assert recipient["lethal"] == 4 and recipient["minimum"] == 1  # Pup could assign 3
    with pytest.raises(ValueError, match="lethal"):
        eng.resolve_pending_choice(["pp2:5"])  # not even the unconditional part is met


def test_refused_state_survives_a_clone_and_the_default_always_works():
    eng, trampler, pup, wall, rat = _shared_board(False)
    eng.resolve_pending_choice([f"{_key(wall)}:2", f"{_key(rat)}:1"])
    with pytest.raises(ValueError):
        eng.resolve_pending_choice([f"{_key(wall)}:1", "pp2:4"])
    clone = GameEngine(eng.state.clone())
    assert clone.state.pending_choice["kind"] == CHOICE_KIND and clone.state.combat_damage_division["queue"]
    for e in (eng, clone):
        e.resolve_pending_choice(AUTO_OPTION_ID)  # the defaults are legal on their own
        e.resolve_pending_choice(AUTO_OPTION_ID)
        assert e.state.pending_choice is None and wall not in e.state.battlefield


def test_deathtouch_other_attacker_makes_the_blocker_lethal_for_the_trampler():
    eng, made, wall = _board((("Toucher", 1, ["Deathtouch"]), ("Trampler", 5, TRAMPLE)), 4)
    eng.resolve_pending_choice(["pp2:5"])  # 1 deathtouch damage is already lethal (RULE 702.2c)
    assert _life(eng) == 15 and wall not in eng.state.battlefield


def test_damage_already_marked_counts():
    eng, made, wall = _board((("Pup", 1, []), ("Trampler", 5, TRAMPLE)), 4, marked=2)
    eng.resolve_pending_choice([f"{_key(wall)}:1", "pp2:4"])  # 2 marked + 1 Pup + 1 own = 4
    assert _life(eng) == 16 and wall not in eng.state.battlefield


def test_two_tramplers_may_split_the_lethal_between_them():
    eng, made, wall = _board((("T1", 4, TRAMPLE), ("T2", 4, TRAMPLE)), 4)
    eng.resolve_pending_choice([f"{_key(wall)}:1", "pp2:3"])  # relies on T2 ...
    with pytest.raises(ValueError):  # ... which, short, sends it back
        eng.resolve_pending_choice([f"{_key(wall)}:1", "pp2:3"])
    assert eng.state.pending_choice["creature_name"] == "T1"
    eng.resolve_pending_choice([f"{_key(wall)}:1", "pp2:3"])
    eng.resolve_pending_choice([f"{_key(wall)}:3", "pp2:1"])
    assert _life(eng) == 16 and wall not in eng.state.battlefield


def test_two_tramplers_both_relying_on_each_other_alone_is_illegal():
    eng, made, wall = _board((("T1", 4, TRAMPLE), ("T2", 4, TRAMPLE)), 4)
    eng.resolve_pending_choice([f"{_key(wall)}:1", "pp2:3"])
    with pytest.raises(ValueError, match="lethal"):
        eng.resolve_pending_choice([f"{_key(wall)}:1", "pp2:3"])  # 1 + 1 < 4
    assert _life(eng) == 20


def test_single_trampler_is_unchanged():
    eng, made, wall = _board((("Trampler", 5, TRAMPLE),), 3)
    pending = eng.state.pending_choice
    assert pending["default"] == {_key(wall): 3, "pp2": 2}
    recipient = next(r for r in pending["recipients"] if r["key"] == _key(wall))
    assert recipient["minimum"] == recipient["lethal"] == 3
    with pytest.raises(ValueError, match="lethal"):
        eng.resolve_pending_choice([f"{_key(wall)}:2", "pp2:3"])
    eng.resolve_pending_choice([f"{_key(wall)}:3", "pp2:2"])
    assert _life(eng) == 18


def test_non_interactive_default_spends_no_damage_past_lethal():
    """Goldfish / bots: the auto division leans on the certain damage of the other attacker."""
    eng, made, wall = _board((("Trampler", 5, TRAMPLE), ("Pup", 3, [])), 4, ask=False)
    assert _life(eng) == 16  # 1 on Wall from Trampler, 3 from Pup, 4 over
    assert wall not in eng.state.battlefield


def test_interactive_default_stays_legal_on_its_own():
    """A default must not lean on a creature that has yet to answer: the other one may send its damage elsewhere."""
    eng, trampler, pup, wall, rat = _shared_board(True)  # trampler asked first
    assert eng.state.pending_choice["default"][_key(wall)] == 4
    eng.resolve_pending_choice(AUTO_OPTION_ID)
    eng.resolve_pending_choice([f"{_key(rat)}:3"])  # Pup spares the Wall
    assert _life(eng) == 19 and wall not in eng.state.battlefield


def test_fixed_damage_lowers_the_default_when_nobody_is_asked_to_choose():
    """Pup's one legal division is certain, so the interactive default may lean on it too (RULE 702.19b)."""
    eng, made, wall = _board((("Trampler", 5, TRAMPLE), ("Pup", 3, [])), 4)
    assert eng.state.pending_choice["default"] == {_key(wall): 1, "pp2": 4}


def test_trample_onto_a_planeswalker_counts_the_other_attackers_blocker_damage():
    """RULE 702.19b with a planeswalker as the attacked permanent: the floor is on the blocker only."""
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=20, starting_hand=0)
    eng.state.interactive_combat_damage = True
    walker = _put(eng, Card(id="pw", name="Walker", type_line="Legendary Planeswalker — Test", loyalty=3), "p2")
    trampler = _put(eng, _creature("Trampler", 5, 9, TRAMPLE))
    pup = _put(eng, _creature("Pup", 3, 9))
    wall = _put(eng, _creature("Wall", 0, 4), "p2")
    eng.recompute_continuous_effects()
    eng.start()
    while eng.state.current_step != "declare_attackers":
        eng.advance_step()
    target = {"kind": "planeswalker", "instance_id": walker.instance_id}
    eng.declare_attackers(eng.state.active_player, [{"attacker": trampler, "defender": target},
                                                    {"attacker": pup, "defender": target}])
    eng.advance_step()
    wall.blocking = trampler.instance_id
    wall.additional_blocking = [pup.instance_id]
    for a in (trampler, pup):
        a.is_blocked = True
        a.blocked_by = [wall.instance_id]
    for _ in range(8):
        if eng.state.pending_choice:
            break
        eng.advance_step()
    eng.resolve_pending_choice([f"{_key(wall)}:1", f"{_key(walker)}:4"])  # Pup's fixed 3 on Wall make 1 lethal
    assert wall not in eng.state.battlefield and walker not in eng.state.battlefield  # 4 >= loyalty 3


def test_refusal_through_the_session_keeps_the_player_in_a_legal_state():
    """The session restores its pre-action snapshot when an answer is refused: the last question is simply asked
    again, and the default (legal on its own) always gets the player out."""
    from mtg_analyzer.services.game_session import MULTIPLAYER, GameSession

    eng, trampler, pup, wall, rat = _shared_board(False)
    session = GameSession(eng, mode=MULTIPLAYER, require_setup=False)
    for answer in ([f"{_key(wall)}:2", f"{_key(rat)}:1"], [f"{_key(wall)}:1", "pp2:4"]):  # Pup, then the short total
        pending = session.engine.state.pending_choice
        try:
            session.apply_action({"type": "choose", "selection_id": pending["selection_id"], "option_ids": answer},
                                 actor_id="p1")
        except Exception:
            pass
    assert session.engine.state.pending_choice["kind"] == CHOICE_KIND and _life(session.engine) == 20
    assert [a.get("option_id") for a in session.legal_actions("p1")] == [AUTO_OPTION_ID]
    session.apply_action({"type": "choose", "option_id": AUTO_OPTION_ID}, actor_id="p1")
    assert session.engine.state.pending_choice is None and wall not in session.engine.state.battlefield
    assert _life(session.engine) == 19
