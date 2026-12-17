"""BUG-107 -- RULE 608.2d: an effect that says "an opponent" without "target" lets its controller choose the opponent as
it resolves. With several living opponents the engine used to take one itself (the next seat for "an opponent gains
control of ~", the first living one for fateseal and clash).

Real cards on a three- and four-player engine: Wishclaw Talisman / Akroan Horse / Fickle Efreet (control), Spin into
Myth (fateseal), Nath's Elite / Pollen Lullaby (clash). The clauses after the pick wait for it, the ability's controller
asks (not the active player), a source that left the battlefield is not handed away, one opponent asks nothing, an
opponent who lost is not offered, an undone resolution asks again, and bots and the board answer.
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.bot_policies.smart import SmartBot
from mtg_analyzer.services.bots import Bot, GreedyBot
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import (
    RICH, activate, answer, card, cast, filler, game, main_phase, put_on_battlefield, stack_library,
)

CHOICE = "choose_effect_opponent"
TUTOR_COUNTERS = 3  # Wishclaw Talisman enters with three wish counters


def _ids(engine):
    return [o["id"] for o in engine.state.pending_choice["options"]]


def _pending(engine):
    return engine.state.pending_choice and engine.state.pending_choice["kind"]


def _top(engine, player, mv, name):
    stack_library(engine, player, filler(engine, name, "Creature", player, zone=Zone.LIBRARY, mv=mv, power=1, toughness=1))


# --- gain control of the source ------------------------------------------------------------------------------------

def _wishclaw(players=3):
    engine = game(players=players)
    main_phase(engine)
    talisman = card(engine, "Wishclaw Talisman")
    talisman.counters["wish"] = TUTOR_COUNTERS
    return engine, talisman


def _activate_to_the_question(engine, talisman):
    engine.state.player_by_id("p1").mana_pool.add_many({"C": 3})
    engine.activate_ability(engine.state.player_by_id("p1"), talisman, 0)
    engine.resolve_until_stable()
    assert _pending(engine) == "search"  # RULE 608.2c: the search comes before the control change
    assert talisman.controller_id == "p1"
    engine.resolve_pending_choice("decline")


def test_wishclaw_talisman_searches_first_then_the_controller_names_the_opponent():
    engine, talisman = _wishclaw()
    _activate_to_the_question(engine, talisman)
    pending = engine.state.pending_choice
    assert pending["kind"] == CHOICE and pending["player_id"] == "p1" and _ids(engine) == ["p2", "p3"]
    assert talisman.controller_id == "p1"  # nothing is handed away before the answer
    engine.resolve_pending_choice("p3")
    assert talisman.controller_id == "p3" and engine.state.pending_choice is None


def test_the_opponent_is_not_the_next_seat():
    engine, talisman = _wishclaw()
    _activate_to_the_question(engine, talisman)
    engine.resolve_pending_choice("p3")
    assert talisman.controller_id != "p2"


def test_an_answer_outside_the_offer_is_refused_and_the_question_stays_open():
    engine, talisman = _wishclaw()
    _activate_to_the_question(engine, talisman)
    for bad in ("p1", "nobody", "decline"):
        with pytest.raises(ValueError):
            engine.resolve_pending_choice(bad)
        assert _pending(engine) == CHOICE and talisman.controller_id == "p1"


def test_the_ability_controller_asks_even_when_it_is_not_their_turn():
    engine, talisman = _wishclaw()
    _activate_to_the_question(engine, talisman)
    engine.state.active_player_index = 1  # the active player is an opponent: the question is still p1's
    assert engine.state.pending_choice["player_id"] == "p1"


def test_one_living_opponent_is_not_asked():
    engine, talisman = _wishclaw(players=2)
    _activate_to_the_question(engine, talisman)
    assert engine.state.pending_choice is None and talisman.controller_id == "p2"


def test_an_opponent_who_lost_is_not_offered_and_the_last_one_is_taken_silently():
    engine, talisman = _wishclaw(players=4)
    engine.state.player_by_id("p2").has_lost = True
    _activate_to_the_question(engine, talisman)
    assert _ids(engine) == ["p3", "p4"]
    engine.resolve_pending_choice("p4")
    assert talisman.controller_id == "p4"

    engine, talisman = _wishclaw(players=3)
    engine.state.player_by_id("p2").has_lost = True
    _activate_to_the_question(engine, talisman)
    assert engine.state.pending_choice is None and talisman.controller_id == "p3"


def test_no_living_opponent_does_nothing():
    engine, talisman = _wishclaw(players=2)
    engine.state.player_by_id("p2").has_lost = True
    engine.state.player_by_id("p1").mana_pool.add_many({"C": 3})
    engine.activate_ability(engine.state.player_by_id("p1"), talisman, 0)
    engine.resolve_until_stable()
    answer(engine)
    assert talisman.controller_id == "p1" and engine.state.pending_choice is None


def test_a_source_that_left_the_battlefield_is_not_handed_away():
    engine, talisman = _wishclaw()
    _activate_to_the_question(engine, talisman)
    engine.rules.destroy(talisman)  # RULE 400.7: the permanent that started the ability is gone
    engine.resolve_pending_choice("p3")
    assert talisman.zone != Zone.BATTLEFIELD and talisman.controller_id != "p3"


def test_akroan_horse_asks_on_entering_and_its_later_clause_still_works():
    engine = game(players=3)
    horse = put_on_battlefield(engine, "Akroan Horse")
    assert _pending(engine) == CHOICE and _ids(engine) == ["p2", "p3"] and horse.controller_id == "p1"
    engine.resolve_pending_choice("p3")
    assert horse.controller_id == "p3"


def test_fickle_efreet_hands_itself_to_the_chosen_opponent():
    engine = game(players=3)
    efreet = card(engine, "Fickle Efreet")
    engine.rules._apply_effect_specs([{"type": "gain_control_by_source", "params": {"recipient": "opponent"}}], efreet)
    assert _pending(engine) == CHOICE and efreet.controller_id == "p1"
    engine.resolve_pending_choice("p2")
    assert efreet.controller_id == "p2"


def test_fickle_efreet_parses_to_the_untargeted_recipient():
    from mtg_analyzer.parser.oracle.gate import parse_oracle
    from mtg_analyzer.config import DB_PATH
    from mtg_analyzer.services.card_database import CardDatabase
    result = parse_oracle(CardDatabase(DB_PATH).get_card("Fickle Efreet"))
    assert result.modeled and "'recipient': 'opponent'" in repr(result.specs)


# --- fateseal --------------------------------------------------------------------------------------------------------

def _spin(players=3):
    engine = game(players=players)
    main_phase(engine)
    victim = card(engine, "Grizzly Bears", "p2")
    spell = card(engine, "Spin into Myth", zone=Zone.HAND)
    if players > 2:
        _top(engine, "p3", 2, "SecretOfP3")
    _top(engine, "p2", 1, "SecretOfP2")
    return engine, spell, victim


def _cast_spin(engine, spell, victim):
    cast(engine, spell, targets=[victim])


def test_fateseal_looks_at_the_library_of_the_opponent_the_controller_names():
    engine, spell, victim = _spin()
    _cast_spin(engine, spell, victim)
    assert _pending(engine) == CHOICE and engine.state.pending_choice["player_id"] == "p1"
    assert victim.zone == Zone.LIBRARY  # the earlier clause already happened; the fateseal waits behind the pick
    engine.resolve_pending_choice("p3")
    pending = engine.state.pending_choice
    assert pending["kind"] == "fateseal" and pending["library_owner_id"] == "p3" and pending["player_id"] == "p1"
    assert pending["options"][0]["label"] == "SecretOfP3"


def test_fateseal_cards_are_visible_only_to_the_player_who_looks():
    engine, spell, victim = _spin()
    session = GameSession(engine, require_setup=False)
    _cast_spin(engine, spell, victim)
    engine.resolve_pending_choice("p3")
    import json
    assert "SecretOfP3" in json.dumps(session.view("p1"), default=str)
    assert "SecretOfP3" not in json.dumps(session.view("p2"), default=str)
    assert "SecretOfP3" not in json.dumps(session.view("p3"), default=str).split("pending_choice")[-1]


def test_fateseal_with_one_opponent_asks_nothing():
    engine, spell, victim = _spin(players=2)
    _cast_spin(engine, spell, victim)
    assert _pending(engine) == "fateseal" and engine.state.pending_choice["library_owner_id"] == "p2"


def test_fateseal_with_no_opponent_looks_at_nothing():
    engine, spell, victim = _spin(players=2)
    engine.state.player_by_id("p2").has_lost = True
    own_library = list(engine.state.player_by_id("p1").library)
    _cast_spin(engine, spell, victim)
    assert engine.state.pending_choice is None
    assert list(engine.state.player_by_id("p1").library) == own_library


# --- clash -----------------------------------------------------------------------------------------------------------

def _elite(players=3):
    engine = game(players=players)
    _top(engine, "p1", 8, "MineExpensive")
    _top(engine, "p2", 9, "SecondSeatBeatsYou")  # the first opponent would win this clash
    _top(engine, "p3", 0, "ThirdSeatLoses")
    return engine


def test_clash_reveals_only_the_chosen_opponents_card():
    engine = _elite()
    elite = put_on_battlefield(engine, "Nath's Elite")
    assert _pending(engine) == CHOICE and engine.state.pending_choice["player_id"] == "p1"
    assert engine.state.clash_revealed == []  # nothing is revealed before the pick
    engine.resolve_pending_choice("p3")
    revealed = {engine.rules._object_by_instance_id(i).card.name for i in engine.state.clash_revealed}
    assert revealed == {"MineExpensive", "ThirdSeatLoses"}
    assert engine.rules._last_clash_opponent_id == "p3"


def test_the_if_you_win_clause_waits_for_the_pick_and_both_placements():
    engine = _elite()
    elite = put_on_battlefield(engine, "Nath's Elite")
    assert elite.counters.get("+1/+1", 0) == 0
    engine.resolve_pending_choice("p3")
    assert _pending(engine) == "clash" and engine.state.pending_choice["player_id"] == "p1"
    engine.resolve_pending_choice("top")
    assert _pending(engine) == "clash" and engine.state.pending_choice["player_id"] == "p3"  # the chosen one may bottom too
    engine.resolve_pending_choice("bottom")
    engine.resolve_until_stable()
    assert elite.counters.get("+1/+1", 0) == 1
    assert [o.card.name for o in engine.state.player_by_id("p3").library][0] == "ThirdSeatLoses"
    assert engine.state.player_by_id("p2").library[-1].card.name == "SecondSeatBeatsYou"  # untouched


def test_choosing_the_stronger_opponent_loses_the_clash():
    engine = _elite()
    elite = put_on_battlefield(engine, "Nath's Elite")
    engine.resolve_pending_choice("p2")
    answer(engine, lambda c: "top")
    engine.resolve_until_stable()
    assert elite.counters.get("+1/+1", 0) == 0


def test_clash_with_one_opponent_asks_nothing_and_wins_alone_without_one():
    engine = game(players=2)
    _top(engine, "p1", 8, "MineExpensive")
    _top(engine, "p2", 0, "Cheap")
    elite = put_on_battlefield(engine, "Nath's Elite")
    assert _pending(engine) == "clash"

    solo = game(players=2)
    solo.state.player_by_id("p2").has_lost = True
    _top(solo, "p1", 3, "Mine")
    elite2 = put_on_battlefield(solo, "Nath's Elite")
    answer(solo, lambda c: "top")
    solo.resolve_until_stable()
    assert elite2.counters.get("+1/+1", 0) == 1


def test_pollen_lullaby_names_the_chosen_opponent_as_that_player():
    engine = game(players=3)
    main_phase(engine)
    mine = card(engine, "Pollen Lullaby", zone=Zone.HAND)
    bear2 = card(engine, "Grizzly Bears", "p2")
    bear3 = card(engine, "Runeclaw Bear", "p3")
    for bear in (bear2, bear3):
        bear.tapped = True
    _top(engine, "p1", 8, "MineExpensive")
    _top(engine, "p2", 0, "A")
    _top(engine, "p3", 0, "B")
    cast(engine, mine)
    assert _pending(engine) == CHOICE
    engine.resolve_pending_choice("p3")
    answer(engine, lambda c: "top")
    engine.resolve_until_stable()
    assert bear3.skip_next_untap and not bear2.skip_next_untap  # "that player" is the chosen opponent


# --- undo / clone / session / bots -----------------------------------------------------------------------------------

def _session_at_the_wishclaw_question():
    engine, talisman = _wishclaw()
    _activate_to_the_question(engine, talisman)
    session = GameSession(engine, require_setup=False)
    assert session.engine.state.pending_choice["kind"] == CHOICE
    return session, talisman


def test_the_board_answers_through_the_session():
    session, talisman = _session_at_the_wishclaw_question()
    offered = [a for a in session.legal_actions("p1") if a["type"] == "choose"]
    assert sorted(a["option_id"] for a in offered) == ["p2", "p3"]
    session.apply_action(next(a for a in offered if a["option_id"] == "p3"), "p1")
    (hand,) = [o for o in session.engine.state.battlefield if o.card.name == "Wishclaw Talisman"]
    assert hand.controller_id == "p3"


def test_only_the_asked_player_is_offered_the_answers():
    session, _ = _session_at_the_wishclaw_question()
    assert not [a for a in session.legal_actions("p2") if a["type"] == "choose"]
    assert session.view("p1")["pending_choice"]["kind"] == CHOICE
    assert not session.view("p2")["pending_choice"]


def test_undo_keeps_the_pending_question():
    session, talisman = _session_at_the_wishclaw_question()
    session.apply_action({"type": "choose", "option_id": "p2"}, "p1")
    session.rewind(1)
    state = session.engine.state
    assert state.pending_choice["kind"] == CHOICE and [o["id"] for o in state.pending_choice["options"]] == ["p2", "p3"]
    (back,) = [o for o in state.battlefield if o.card.name == "Wishclaw Talisman"]
    assert back.controller_id == "p1"
    session.apply_action({"type": "choose", "option_id": "p3"}, "p1")
    (back,) = [o for o in session.engine.state.battlefield if o.card.name == "Wishclaw Talisman"]
    assert back.controller_id == "p3"


def test_a_cloned_state_keeps_the_open_question_and_answers_it():
    from mtg_analyzer.game.game_engine import GameEngine
    engine, talisman = _wishclaw()
    _activate_to_the_question(engine, talisman)
    clone = engine.state.clone()
    assert clone.pending_choice["kind"] == CHOICE
    GameEngine(clone).resolve_pending_choice("p3")
    (copy,) = [o for o in clone.battlefield if o.card.name == "Wishclaw Talisman"]
    assert copy.controller_id == "p3" and talisman.controller_id == "p1"


def test_the_clash_question_survives_a_clone_and_the_win_branch_follows():
    from mtg_analyzer.game.game_engine import GameEngine
    engine = _elite()
    put_on_battlefield(engine, "Nath's Elite")
    clone = engine.state.clone()
    twin = GameEngine(clone)
    twin.resolve_pending_choice("p3")
    for _ in range(2):
        twin.resolve_pending_choice("top")
    twin.resolve_until_stable()
    (elite,) = [o for o in clone.battlefield if o.card.name == "Nath's Elite"]
    assert elite.counters.get("+1/+1", 0) == 1


@pytest.mark.parametrize("bot_class", [Bot, GreedyBot, SmartBot])
def test_bots_answer_the_question(bot_class):
    session, talisman = _session_at_the_wishclaw_question()
    session.engine.state.player_by_id("p3").life = 30
    reply = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
    session.apply_action(reply, "p1")
    assert session.engine.state.pending_choice is None
    (held,) = [o for o in session.engine.state.battlefield if o.card.name == "Wishclaw Talisman"]
    assert held.controller_id in {"p2", "p3"}


@pytest.mark.parametrize("bot_class", [Bot, GreedyBot, SmartBot])
def test_bots_answer_the_fateseal_question(bot_class):
    engine, spell, victim = _spin()
    session = GameSession(engine, require_setup=False)
    _cast_spin(engine, spell, victim)
    reply = bot_class("p1").answer_choice(session.view("p1"), session.legal_actions("p1"))
    session.apply_action(reply, "p1")
    assert _pending(engine) == "fateseal"


# --- "clash with defending player" (RULE 508.5): named by the attack, never asked ---------------------------------------

def _marvo_attacks(defender_id, players=3):
    engine = game(players=players)
    _top(engine, "p1", 8, "MineExpensive")
    _top(engine, "p2", 9, "SecondSeatBeatsYou")
    if players > 2:
        _top(engine, "p3", 0, "ThirdSeatLoses")
    marvo = card(engine, "Marvo, Deep Operative")
    defender = next(d for d in engine.legal_defenders_for(engine.state.active_player)
                    if engine._defending_player(d).id == defender_id)
    from tests.support.deck_batch import attack
    attack(engine, [marvo], defender=defender)
    return engine, marvo


def test_marvo_clashes_with_the_player_it_attacks_without_asking():
    engine, marvo = _marvo_attacks("p3")
    assert _pending(engine) != CHOICE
    assert engine.rules._last_clash_opponent_id == "p3"
    revealed = {engine.rules._object_by_instance_id(i).card.name for i in engine.state.clash_revealed}
    assert revealed == {"MineExpensive", "ThirdSeatLoses"}


def test_marvo_attacking_the_other_opponent_clashes_with_that_one():
    engine, marvo = _marvo_attacks("p2")
    assert _pending(engine) != CHOICE and engine.rules._last_clash_opponent_id == "p2"


def test_marvo_win_branch_sees_that_clash():
    engine, marvo = _marvo_attacks("p3")  # p1 8 vs p3 0: Marvo's controller wins, so its second ability triggers
    answer(engine, lambda c: "top" if c["kind"] == "clash" else None)
    engine.resolve_until_stable()
    assert len(engine.state.player_by_id("p1").hand) >= 1  # "whenever you win a clash, draw a card"


def test_marvo_attacking_a_player_who_then_lost_clashes_with_nobody():
    from mtg_analyzer.game.effects.game_status import ClashEffect
    engine = game(players=3)
    _top(engine, "p1", 3, "Mine")
    marvo = card(engine, "Marvo, Deep Operative")  # not attacking: there is no defending player to name
    ClashEffect(player={"of": "defending_player"}, source=marvo).apply(engine.rules.context)
    assert _pending(engine) == "clash" and engine.rules._last_clash_opponent_id is None
    assert engine.state.clash_revealed and len(engine.state.clash_revealed) == 1


# --- the chosen opponent clashes too (RULE 701.30b/d) --------------------------------------------------------------------

def _watchers(engine, name, controller):
    return card(engine, name, controller)


def _clash_events(engine):
    from mtg_analyzer.models.game.events import EventType
    seen = []
    engine.state.subscribe(lambda e: seen.append((e.type, e.get("player_id"), e.get("won")))
                           if e.type in (EventType.CLASHED, EventType.WON_CLASH) else None)
    return seen


def _clash_with(engine, chosen):
    put_on_battlefield(engine, "Nath's Elite")
    engine.resolve_pending_choice(chosen)
    answer(engine, lambda c: "top")
    engine.resolve_until_stable()


def test_each_clashing_player_gets_their_own_event_with_their_own_outcome():
    from mtg_analyzer.models.game.events import EventType
    engine = _elite()
    seen = _clash_events(engine)
    _clash_with(engine, "p2")  # p2 reveals 9 against 8: the opponent wins
    assert (EventType.CLASHED, "p1", False) in seen and (EventType.CLASHED, "p2", True) in seen
    assert (EventType.WON_CLASH, "p2", None) in [(t, p, None) for t, p, _ in seen]
    assert not any(t == EventType.WON_CLASH and p == "p1" for t, p, _ in seen)
    assert not any(p == "p3" for _, p, _ in seen)  # a third player did not clash


def test_the_casters_result_is_unchanged_when_the_opponent_wins():
    engine = _elite()
    elite = put_on_battlefield(engine, "Nath's Elite")
    engine.resolve_pending_choice("p2")
    answer(engine, lambda c: "top")
    engine.resolve_until_stable()
    assert elite.counters.get("+1/+1", 0) == 0


def _elite_and(engine, chosen, names_by_player):
    for name, owner in names_by_player:
        card(engine, name, owner)
    elite = put_on_battlefield(engine, "Nath's Elite")
    engine.resolve_pending_choice(chosen)
    answer(engine, lambda c: "top" if c["kind"] == "clash" else None, limit=6)
    return elite


def test_an_opponents_entangling_trap_triggers_only_when_that_opponent_clashes():
    # "Whenever you clash, tap target creature an opponent controls": the only such creature is p1's Nath's Elite.
    engine = _elite()
    elite = _elite_and(engine, "p2", [("Entangling Trap", "p2")])
    engine.resolve_until_stable()
    assert elite.tapped

    engine = _elite()
    elite = _elite_and(engine, "p2", [("Entangling Trap", "p3")])  # p3 did not clash
    engine.resolve_until_stable()
    assert not elite.tapped


def test_an_opponents_sylvan_echoes_triggers_when_that_opponent_wins_and_not_when_they_lose():
    engine = _elite()
    _elite_and(engine, "p2", [("Sylvan Echoes", "p2")])  # p2 wins with 9
    engine.resolve_until_stable()
    drew = len(engine.state.player_by_id("p2").hand)
    pending = engine.state.pending_choice
    assert drew == 1 or (pending and pending["player_id"] == "p2")  # "you may draw": drawn or asked of p2

    engine = _elite()
    _elite_and(engine, "p3", [("Sylvan Echoes", "p3")])  # p3 reveals 0 and loses
    engine.resolve_until_stable()
    assert not engine.state.player_by_id("p3").hand and engine.state.pending_choice is None


def test_a_third_players_clash_watchers_do_not_trigger():
    engine = _elite()
    elite = _elite_and(engine, "p2", [("Sylvan Echoes", "p3"), ("Entangling Trap", "p3")])
    engine.resolve_until_stable()
    assert not elite.tapped and not engine.state.player_by_id("p3").hand
