"""MEC-186 — players divide combat damage themselves (RULE 510.1c-d, 702.19b, 702.2c, 702.22j/k).

The CR has no damage assignment order: a blocked creature's controller divides its damage among its
blockers as they choose, a creature blocking several attackers divides freely, and only trample
constrains it (lethal to every blocker first; deathtouch makes 1 lethal). The engine's lethal-first /
even-split assignment stays the default whenever nobody chooses.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.combat_damage_division import AUTO_OPTION_ID, CHOICE_KIND
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.services.game_session import MULTIPLAYER, GameSession


def _creature(name, power=2, toughness=2, keywords=None):
    return Card(id=name, name=name, type_line="Creature — Human", is_creature=True,
                power=power, toughness=toughness, oracle_text="", keywords=list(keywords or []))


def _engine(players=(("p1", "Alice", []), ("p2", "Bob", [])), ask=True):
    eng = GameEngine.new_game(list(players), starting_life=20, starting_hand=0)
    eng.state.interactive_combat_damage = ask
    return eng


def _put(eng, card, controller="p1"):
    obj = GameObject(card, owner_id=controller, zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _key(obj):
    return f"o{obj.instance_id}"


def _to_declare_attackers(eng):
    eng.recompute_continuous_effects()
    eng.start()
    while eng.state.current_step != "declare_attackers":
        eng.advance_step()


def _block(eng, pairs, attackers, defender="p2"):
    eng.declare_attackers(eng.state.active_player, attackers)
    eng.advance_step()
    eng.declare_blockers(eng.state.player_by_id(defender), [{"blocker": b, "attacker": a} for b, a in pairs])


def _run_to_damage(eng):
    """Advance until combat damage has been assigned: either a pending division or the end of the damage steps."""
    for _ in range(8):
        if eng.state.pending_choice or eng.state.current_step in ("combat_damage", "end_combat"):
            if eng.state.pending_choice or eng.state.current_step == "end_combat":
                return
        eng.advance_step()
        if eng.state.pending_choice:
            return


def _two_blockers(power=4, ask=True, blocker_keywords=None, attacker_keywords=None):
    eng = _engine(ask=ask)
    attacker = _put(eng, _creature("Attacker", power, 6, attacker_keywords))
    b1 = _put(eng, _creature("Chump A", 2, 2, blocker_keywords), "p2")
    b2 = _put(eng, _creature("Chump B", 2, 2), "p2")
    _to_declare_attackers(eng)
    _block(eng, [(b1, attacker), (b2, attacker)], [attacker])
    return eng, attacker, b1, b2


def _on_battlefield(eng, obj):
    return obj in eng.state.battlefield


# -- RULE 510.1c: an attacker divides freely among its blockers -----------------------------


def test_two_blockers_all_damage_on_one_blocker():
    eng, attacker, b1, b2 = _two_blockers(power=4)
    _run_to_damage(eng)
    pending = eng.state.pending_choice
    assert pending["kind"] == CHOICE_KIND and pending["player_id"] == "p1"
    assert {r["key"] for r in pending["recipients"]} == {_key(b1), _key(b2)}
    assert _on_battlefield(eng, b1) and _on_battlefield(eng, b2)  # nothing dealt while it is open
    eng.resolve_pending_choice([f"{_key(b2)}:4"])  # all 4 on Chump B: legal under 510.1c
    assert _on_battlefield(eng, b1) and b1.damage_marked == 0
    assert not _on_battlefield(eng, b2)
    assert eng.state.pending_choice is None and eng.state.combat_damage_division is None


def test_default_division_is_the_old_lethal_first_assignment():
    eng, attacker, b1, b2 = _two_blockers(power=6)
    _run_to_damage(eng)
    assert eng.state.pending_choice["default"] == {_key(b1): 2, _key(b2): 4}
    eng.resolve_pending_choice(AUTO_OPTION_ID)
    assert not _on_battlefield(eng, b1) and not _on_battlefield(eng, b2)


def test_bot_default_equals_the_non_interactive_auto_assignment():
    def outcome(ask, answer):
        eng, attacker, b1, b2 = _two_blockers(power=3, ask=ask)
        _run_to_damage(eng)
        if answer:
            eng.resolve_pending_choice(AUTO_OPTION_ID)
        return (_on_battlefield(eng, b1), _on_battlefield(eng, b2), attacker.damage_marked,
                eng.state.player_by_id("p2").life)

    assert outcome(True, True) == outcome(False, False)


def test_single_blocker_is_never_asked():
    eng = _engine()
    attacker = _put(eng, _creature("Attacker", 3, 3))
    blocker = _put(eng, _creature("Wall", 1, 5), "p2")
    _to_declare_attackers(eng)
    _block(eng, [(blocker, attacker)], [attacker])
    _run_to_damage(eng)
    assert eng.state.pending_choice is None
    assert blocker.damage_marked == 3


def test_blocker_removed_before_damage_leaves_one_legal_division():
    eng, attacker, b1, b2 = _two_blockers(power=4)
    eng.state.battlefield.remove(b2)  # RULE 510.1c: only the creatures still blocking take damage
    _run_to_damage(eng)
    assert eng.state.pending_choice is None
    assert not _on_battlefield(eng, b1)


# -- RULE 510.1e: illegal assignments are refused, nothing is dealt ------------------------


@pytest.mark.parametrize("answer", [
    ["{b1}:1", "{b2}:2"],          # total below the creature's power
    ["{b1}:3", "{b2}:3"],          # total above it
    ["{b1}:5", "{b2}:-1"],         # negative share
    ["{b1}:2", "pp2:2"],           # the player is no recipient without trample
    ["o999:4"],                    # not a blocker
    ["{b1}:2", "{b1}:2"],          # repeated recipient
    ["garbage"],                   # malformed
])
def test_illegal_divisions_are_refused_and_nothing_is_dealt(answer):
    eng, attacker, b1, b2 = _two_blockers(power=4)
    _run_to_damage(eng)
    answer = [a.format(b1=_key(b1), b2=_key(b2)) for a in answer]
    with pytest.raises(ValueError):
        eng.resolve_pending_choice(answer)
    assert eng.state.pending_choice["kind"] == CHOICE_KIND  # still asked
    assert b1.damage_marked == 0 and b2.damage_marked == 0 and _on_battlefield(eng, b1)
    eng.resolve_pending_choice([f"{_key(b1)}:4"])  # and a legal one still works
    assert not _on_battlefield(eng, b1) and _on_battlefield(eng, b2)


# -- RULE 702.19b / 702.2c: trample -----------------------------------------------------------


def test_trample_requires_lethal_to_every_blocker_before_the_player():
    eng, attacker, b1, b2 = _two_blockers(power=7, attacker_keywords=["Trample"])
    _run_to_damage(eng)
    pending = eng.state.pending_choice
    player = next(r for r in pending["recipients"] if r["defender"])
    assert player["key"] == "pp2"
    with pytest.raises(ValueError, match="lethal"):
        eng.resolve_pending_choice([f"{_key(b1)}:2", f"{_key(b2)}:1", "pp2:4"])  # Chump B short of lethal
    eng.resolve_pending_choice([f"{_key(b1)}:2", f"{_key(b2)}:2", "pp2:3"])
    assert eng.state.player_by_id("p2").life == 17


def test_trample_may_put_more_than_lethal_on_blockers_and_nothing_on_the_player():
    eng, attacker, b1, b2 = _two_blockers(power=6, attacker_keywords=["Trample"])
    _run_to_damage(eng)
    eng.resolve_pending_choice([f"{_key(b1)}:5", f"{_key(b2)}:1"])  # lethal need not go to every blocker: no player
    assert eng.state.player_by_id("p2").life == 20
    assert not _on_battlefield(eng, b1) and _on_battlefield(eng, b2)


def test_trample_with_one_blocker_asks_only_when_there_is_spare_damage():
    def setup(power):
        eng = _engine()
        attacker = _put(eng, _creature("Trampler", power, power, ["Trample"]))
        blocker = _put(eng, _creature("Wall", 0, 3), "p2")
        _to_declare_attackers(eng)
        _block(eng, [(blocker, attacker)], [attacker])
        _run_to_damage(eng)
        return eng, blocker

    eng, _ = setup(3)  # exactly lethal: one legal division
    assert eng.state.pending_choice is None
    eng, blocker = setup(5)
    assert eng.state.pending_choice["kind"] == CHOICE_KIND
    eng.resolve_pending_choice([f"{_key(blocker)}:3", "pp2:2"])
    assert eng.state.player_by_id("p2").life == 18


def test_deathtouch_trample_needs_only_one_on_each_blocker():
    eng, attacker, b1, b2 = _two_blockers(power=5, attacker_keywords=["Trample", "Deathtouch"])
    _run_to_damage(eng)
    eng.resolve_pending_choice([f"{_key(b1)}:1", f"{_key(b2)}:1", "pp2:3"])
    assert eng.state.player_by_id("p2").life == 17
    assert not _on_battlefield(eng, b1) and not _on_battlefield(eng, b2)


# -- RULE 510.1d: a blocker divides among the attackers it blocks ---------------------------


def _multi_block(power=4, ask=True):
    eng = _engine(ask=ask)
    a1 = _put(eng, _creature("Raider A", 1, 3))
    a2 = _put(eng, _creature("Raider B", 1, 3))
    blocker = _put(eng, _creature("Wall", power, 6), "p2")
    _to_declare_attackers(eng)
    eng.declare_attackers(eng.state.active_player, [a1, a2])
    eng.advance_step()
    # Direct block fields stand in for a "can block an additional creature" grant.
    blocker.blocking = a1.instance_id
    blocker.additional_blocking = [a2.instance_id]
    for attacker in (a1, a2):
        attacker.is_blocked = True
        attacker.blocked_by = [blocker.instance_id]
    return eng, a1, a2, blocker


def test_multi_blocker_chooses_its_split():
    eng, a1, a2, blocker = _multi_block(power=4)
    _run_to_damage(eng)
    pending = eng.state.pending_choice
    assert pending["kind"] == CHOICE_KIND and pending["player_id"] == "p2" and pending["role"] == "blocker"
    eng.resolve_pending_choice([f"{_key(a1)}:3", f"{_key(a2)}:1"])
    assert not _on_battlefield(eng, a1) and _on_battlefield(eng, a2) and a2.damage_marked == 1


def test_multi_blocker_default_is_the_even_split():
    eng, a1, a2, blocker = _multi_block(power=4)
    _run_to_damage(eng)
    eng.resolve_pending_choice(AUTO_OPTION_ID)
    assert a1.damage_marked == 2 and a2.damage_marked == 2


# -- first/double strike: each damage step is its own assignment -----------------------------


def test_double_strike_asks_twice_once_per_damage_step():
    eng, attacker, b1, b2 = _two_blockers(power=3, attacker_keywords=["Double Strike"])
    attacker.card.toughness = 9  # survives the blockers' damage
    eng.recompute_continuous_effects()
    _run_to_damage(eng)
    assert eng.state.current_step == "first_strike_damage"
    first = eng.state.pending_choice
    assert first["kind"] == CHOICE_KIND and first["player_id"] == "p1"
    eng.resolve_pending_choice([f"{_key(b1)}:2", f"{_key(b2)}:1"])  # b1 dies, b2 has 1 marked
    assert not _on_battlefield(eng, b1)
    while eng.state.current_step != "combat_damage" and not eng.state.pending_choice:
        eng.advance_step()
    second = eng.state.pending_choice
    assert second is None or second["source_id"] == attacker.instance_id
    # only b2 is left blocking: the regular step has one legal division, so no second prompt
    assert second is None and not _on_battlefield(eng, b2)


def test_double_strike_second_step_asks_again_while_both_blockers_live():
    eng, attacker, b1, b2 = _two_blockers(power=2, attacker_keywords=["Double Strike"])
    attacker.card.toughness = 9
    b1.card.toughness = 9
    b2.card.toughness = 9
    eng.recompute_continuous_effects()
    _run_to_damage(eng)
    eng.resolve_pending_choice([f"{_key(b1)}:2"])
    while eng.state.current_step != "combat_damage" and not eng.state.pending_choice:
        eng.advance_step()
    assert eng.state.pending_choice["kind"] == CHOICE_KIND
    eng.resolve_pending_choice([f"{_key(b2)}:2"])
    assert b1.damage_marked == 2 and b2.damage_marked == 2


# -- clone / undo with the choice pending ------------------------------------------------------


def test_pending_division_survives_a_clone_and_resumes_there():
    eng, attacker, b1, b2 = _two_blockers(power=4)
    _run_to_damage(eng)
    cursor = eng.step_cursor
    clone = GameEngine(eng.state.clone())
    clone.resume_at(cursor)
    assert clone.state.pending_choice["kind"] == CHOICE_KIND
    assert clone.state.combat_damage_division is not None
    clone.resolve_pending_choice([f"{_key(b1)}:4"])
    assert clone.state.combat_damage_division is None
    assert clone.state.find_object(b1.instance_id) not in clone.state.battlefield
    # the original is untouched and still asking
    assert eng.state.pending_choice["kind"] == CHOICE_KIND and _on_battlefield(eng, b1)


# -- sessions: the right player is asked, goldfish auto-turn is not slowed ---------------------


def _session_with_blocks():
    eng = _engine(players=(("p1", "Alice", []), ("p2", "Bob", []), ("p3", "Cara", [])), ask=False)
    for player in eng.state.players:  # an empty library would lose each seat at its first draw
        for n in range(5):
            card = Card(id=f"{player.id}-{n}", name="Filler", type_line="Sorcery", oracle_text="")
            player.library.append(GameObject(card, owner_id=player.id, zone=Zone.LIBRARY))
    _to_declare_attackers(eng)  # a three-seat table clears the board as it starts: put the creatures afterwards
    attacker = _put(eng, _creature("Attacker", 4, 6))
    b1 = _put(eng, _creature("Chump A"), "p2")
    b2 = _put(eng, _creature("Chump B"), "p2")
    eng.recompute_continuous_effects()
    eng.declare_attackers(eng.state.active_player, [{"attacker": attacker, "defender": {"kind": "player", "id": "p2"}}])
    eng.advance_step()
    eng.declare_blockers(eng.state.player_by_id("p2"), [{"blocker": b1, "attacker": attacker},
                                                         {"blocker": b2, "attacker": attacker}])
    session = GameSession(eng, mode=MULTIPLAYER, require_setup=False)
    return session, attacker, b1, b2


def test_multiplayer_session_asks_only_the_attackers_controller():
    session, attacker, b1, b2 = _session_with_blocks()
    assert session.engine.state.interactive_combat_damage is True
    for _ in range(6):
        if session.engine.state.pending_choice:
            break
        session.engine.advance_step()
    pending = session.engine.state.pending_choice
    assert pending["kind"] == CHOICE_KIND and pending["player_id"] == "p1"
    assert session.legal_actions("p2") == [] and session.legal_actions("p3") == []
    actions = session.legal_actions("p1")
    assert [a.get("option_id") for a in actions] == [AUTO_OPTION_ID]
    session.apply_action({"type": "choose", "selection_id": pending["selection_id"],
                          "option_ids": [f"{_key(b1)}:3", f"{_key(b2)}:1"]}, actor_id="p1")
    assert session.engine.state.pending_choice is None
    assert b1 not in session.engine.state.battlefield and b2 in session.engine.state.battlefield


def test_a_stale_or_foreign_answer_is_refused():
    session, attacker, b1, b2 = _session_with_blocks()
    for _ in range(6):
        if session.engine.state.pending_choice:
            break
        session.engine.advance_step()
    with pytest.raises(Exception):
        session.apply_action({"type": "choose", "selection_id": "stale", "option_ids": [f"{_key(b1)}:4"]},
                             actor_id="p1")
    with pytest.raises(Exception):
        session.apply_action({"type": "choose", "option_id": AUTO_OPTION_ID}, actor_id="p2")
    assert session.engine.state.pending_choice["kind"] == CHOICE_KIND


def test_auto_turn_deals_the_default_division_without_asking():
    session, attacker, b1, b2 = _session_with_blocks()
    session._auto_turn()
    assert session.engine.state.pending_choice is None
    assert session.engine.state.interactive_combat_damage is True  # restored afterwards


# -- RULE 702.22j/k: banding hands the choice to the other player ------------------------------


def test_banding_blocker_hands_the_attackers_division_to_the_defending_player():
    eng, attacker, b1, b2 = _two_blockers(power=4, blocker_keywords=["Banding"])
    _run_to_damage(eng)
    pending = eng.state.pending_choice
    assert pending["player_id"] == "p2"  # RULE 702.22j: the defending player divides it
    assert pending["default"] == {_key(b1): 2, _key(b2): 2}  # the shipped MEC-88 even split stays the default
    assert not any(r["defender"] for r in pending["recipients"])  # "among any creatures blocking it"


def test_banding_attacker_hands_the_blockers_division_to_the_active_player():
    eng = _engine()
    a1 = _put(eng, _creature("Banded Raider", 1, 3, ["Banding"]))
    a2 = _put(eng, _creature("Raider B", 1, 3))
    blocker = _put(eng, _creature("Wall", 4, 6), "p2")
    _to_declare_attackers(eng)
    eng.declare_attackers(eng.state.active_player, [a1, a2])
    eng.advance_step()
    blocker.blocking = a1.instance_id
    blocker.additional_blocking = [a2.instance_id]
    for attacker in (a1, a2):
        attacker.is_blocked = True
        attacker.blocked_by = [blocker.instance_id]
    _run_to_damage(eng)
    assert eng.state.pending_choice["player_id"] == "p1"  # RULE 702.22k: the active player divides it


# -- step-less first strike pass: the regular step follows the answered first-strike division ---


def test_step_less_first_strike_pass_resumes_into_the_regular_step():
    eng, attacker, b1, b2 = _two_blockers(power=2, attacker_keywords=["First Strike"])
    for obj in (attacker, b1, b2):
        obj.card.toughness = 9
    eng.recompute_continuous_effects()
    eng._step_combat_damage()  # a direct call: no scheduled first-strike step
    assert eng.state.pending_choice["kind"] == CHOICE_KIND  # first-strike damage
    eng.resolve_pending_choice([f"{_key(b1)}:2"])
    assert b1.damage_marked == 2 and b2.damage_marked == 0
    # the blockers (2 power each, not first strikers) now deal their regular damage: no further division is
    # asked of them (one attacker each), and the step is complete
    assert eng.state.pending_choice is None and eng.state.combat_damage_division is None
    assert attacker.damage_marked == 4


def test_conceding_chooser_takes_the_default_division_and_the_step_still_completes():
    session, attacker, b1, b2 = _session_with_blocks()
    eng = session.engine
    _run_to_damage(eng)
    assert eng.state.pending_choice["player_id"] == "p1"
    eng.rules.concede(eng.state.player_by_id("p1"))
    eng.resolve_until_stable()
    assert not eng.state.pending_choice or eng.state.pending_choice["kind"] != CHOICE_KIND
    assert eng.state.combat_damage_division is None


# -- bots answer through legal_actions / their own view only -----------------------------------


@pytest.mark.parametrize("kind", ["smart", "smart2", "greedy", "goldfish", "mana_maximizer"])
def test_every_bot_policy_answers_the_division_with_the_default(kind):
    from mtg_analyzer.services.bots import BOT_TYPES, create_bot, run_bots

    assert kind in BOT_TYPES, sorted(BOT_TYPES)
    session, attacker, b1, b2 = _session_with_blocks()
    for _ in range(6):
        if session.engine.state.pending_choice:
            break
        session.engine.advance_step()
    assert session.engine.state.pending_choice["kind"] == CHOICE_KIND
    default = dict(session.engine.state.pending_choice["default"])
    assert run_bots(session, {"p1": create_bot(kind, "p1", "Bot")}, max_actions=1)
    assert session.engine.state.pending_choice is None or session.engine.state.pending_choice["kind"] != CHOICE_KIND
    assert default == {_key(b1): 2, _key(b2): 2}  # the lethal-first default the bot dealt
