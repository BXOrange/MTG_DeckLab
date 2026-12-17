"""PAR-339 batch 3: the game session passes the answers to an additional cast cost on to the engine (RULE 601.2b).

The board answers a cast with `hand_card_choices` (cards exiled from the hand), `counter_choices` (one entry per
counter removed), `chosen_type` (the announced creature type) and `opponent_exile_choices` (the exiled card put into its
owner's graveyard); each reaches `cast_spell` and a wrong answer is a refused action that leaves the game untouched.
"""

import pytest

from tests.support.deck_batch import card, filler, game
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.game_session import GameActionError, GameSession


def _session():
    engine = game()
    while engine.state.current_phase != "precombat_main":
        engine.advance_step()
    engine.state.player_by_id("p1").mana_pool.add_many({"W": 5, "U": 5, "B": 5, "R": 5, "G": 5, "C": 15})
    return engine, GameSession(engine, mode="replay", require_setup=False)


def _cast(session, spell, **answers):
    return session.apply_action({"type": "cast_spell", "instance_id": spell.instance_id, **answers}, actor_id="p1")


def _live(session, obj):
    return session.engine.state.find_object(obj.instance_id)


def test_hand_card_choices_exile_the_chosen_cards():
    engine, session = _session()
    spell = card(engine, "March of Wretched Sorrow", zone=Zone.HAND)
    black = card(engine, "Dark Ritual", zone=Zone.HAND)
    white = card(engine, "Savannah Lions", zone=Zone.HAND)
    victim = filler(engine, "Victim", power=2, toughness=2, player="p2")
    target = [{"instance_id": victim.instance_id}]
    with pytest.raises(GameActionError):  # RULE 601.2b: only black cards can be exiled for this cost
        _cast(session, spell, x=0, targets=target, hand_card_choices=[white.instance_id])
    assert _live(session, spell).zone == Zone.HAND and _live(session, white).zone == Zone.HAND
    _cast(session, spell, x=0, targets=target, hand_card_choices=[black.instance_id])
    assert _live(session, black).zone == Zone.EXILE and _live(session, spell).zone == Zone.STACK


def test_counter_choices_remove_one_counter_per_entry():
    engine, session = _session()
    spell = card(engine, "Hierophant Bio-Titan", zone=Zone.HAND)
    holder = filler(engine, "Alpha", power=2, toughness=2)
    holder.counters["+1/+1"] = 2
    with pytest.raises(GameActionError):  # a holder has only two counters
        _cast(session, spell, counter_choices=[holder.instance_id] * 3)
    assert _live(session, holder).counters["+1/+1"] == 2
    _cast(session, spell, counter_choices=[holder.instance_id] * 2)
    assert _live(session, holder).counters.get("+1/+1", 0) == 0 and _live(session, spell).zone == Zone.STACK


def test_chosen_type_is_announced_with_the_cast():
    engine, session = _session()
    spell = card(engine, "Caller of the Hunt", zone=Zone.HAND)
    with pytest.raises(GameActionError):
        _cast(session, spell, chosen_type="notatype")
    assert _live(session, spell).zone == Zone.HAND
    _cast(session, spell, chosen_type="bear")
    assert _live(session, spell).chosen_type == "bear" and _live(session, spell).zone == Zone.STACK


def test_opponent_exile_choices_put_the_card_into_its_owners_graveyard():
    engine, session = _session()
    spell = card(engine, "Processor Assault", zone=Zone.HAND)
    victim = filler(engine, "Victim", power=2, toughness=2, player="p2")
    mine = filler(engine, "Own exile", player="p1", zone=Zone.EXILE)
    theirs = filler(engine, "Their exile", player="p2", zone=Zone.EXILE)
    target = [{"instance_id": victim.instance_id}]
    with pytest.raises(GameActionError):  # the card must be an opponent's
        _cast(session, spell, targets=target, opponent_exile_choices=[mine.instance_id])
    assert _live(session, mine).zone == Zone.EXILE
    _cast(session, spell, targets=target, opponent_exile_choices=[theirs.instance_id])
    assert _live(session, theirs).zone == Zone.GRAVEYARD and _live(session, spell).zone == Zone.STACK
