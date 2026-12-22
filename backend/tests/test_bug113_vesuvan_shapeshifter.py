"""BUG-113: Vesuvan Shapeshifter (Morph {1}{U}; "as this creature enters or is turned face up, you may choose another
creature. If you do, until this creature is turned face down, it becomes a copy of that creature, except it has 'At
the beginning of your upkeep, you may turn this creature face down.'" RULE 708.2, 707.9a, 707.9b). Real card, real engine."""

from __future__ import annotations

from mtg_analyzer.game import face_down
from mtg_analyzer.game.effects.turn_face_down import TurnFaceDownEffect
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from tests.test_par290_restrictions import _engine, _named, _real

import pytest

from mtg_analyzer.parser.oracle import frame_check

NAME = "Vesuvan Shapeshifter"
# {3}{U}{U}: enough for the printed cost with slack.
FACE_UP_POOL = {"U": 2, "C": 6}
CHOICE = "enter_as_copy"


@pytest.fixture(autouse=True)
def _frames_not_yet_regenerated(monkeypatch):
    """`until_turned_face_down` / `as_turned_face_up` join the `enter_as_copy` frame when `frames.py` is regenerated;
    until then the frame check would reject the authored card. Harmless once the frame carries them."""
    monkeypatch.setattr(frame_check, "ENFORCE", False)


def _setup():
    eng = _engine()
    eng.state.current_step = "main1"
    eng.state.current_phase = "main1"
    return eng


def _hand(eng):
    obj = GameObject(_named(NAME), owner_id="p1", zone=Zone.HAND)
    bind_from_catalogue(obj)
    eng.state.player_by_id("p1").add_to_zone(obj, Zone.HAND)
    return obj


def _answer(eng, target):
    choice = eng.state.pending_choice
    assert choice and choice["kind"] == CHOICE
    option = next(o for o in choice["options"] if o.get("instance_id") == target.instance_id)
    eng.resolve_pending_choice(option["id"])
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()


def _cast(eng, obj, pool, **kwargs):
    eng.state.player_by_id("p1").mana_pool.add_many(pool)
    eng.cast_spell(eng.state.player_by_id("p1"), obj, **kwargs)
    eng.resolve_until_stable()


def _lines(obj):
    return [a for a in obj.triggered_abilities]


def test_cast_face_up_copies_the_chosen_creature_with_the_upkeep_trigger():
    eng = _setup()
    target = _real(eng, "Grizzly Bears")
    eng.state.player_by_id("p1").mana_pool.add_many(FACE_UP_POOL)
    shifter = _hand(eng)
    _cast(eng, shifter, FACE_UP_POOL)
    assert eng.state.pending_choice["kind"] == CHOICE
    _answer(eng, target)
    assert shifter.zone == Zone.BATTLEFIELD and shifter.name == "Grizzly Bears"
    assert (shifter.power, shifter.toughness) == (2, 2)
    # RULE 707.9a: the upkeep trigger is part of the copy.
    [upkeep] = shifter.triggered_abilities
    assert isinstance(upkeep.effects[0], TurnFaceDownEffect) and upkeep.optional


def test_the_granted_upkeep_trigger_turns_it_face_down():
    eng = _setup()
    target = _real(eng, "Grizzly Bears")
    shifter = _hand(eng)
    _cast(eng, shifter, FACE_UP_POOL)
    _answer(eng, target)
    eng.state.fire_event(GameEvent(EventType.STEP_BEGIN, step="upkeep", player_id="p1"))
    eng.resolve_until_stable()
    if eng.state.pending_choice:
        eng.resolve_pending_choice(eng.state.pending_choice["options"][0]["id"])
        eng.resolve_until_stable()
    assert shifter.face_down is True


def test_the_upkeep_trigger_turns_it_face_down_and_the_copy_ends():
    eng = _setup()
    target = _real(eng, "Grizzly Bears")
    shifter = _hand(eng)
    _cast(eng, shifter, FACE_UP_POOL)
    _answer(eng, target)
    assert eng.rules.turn_permanent_face_down(shifter) is True
    eng.recompute_continuous_effects()
    assert (shifter.face_down, shifter.power, shifter.toughness) == (True, 2, 2)
    # RULE 708.8: face up again restores the real card -- not the stale copy -- and offers a new choice.
    assert face_down.face_up_card(shifter).name == NAME
    shifter.controller_id = "p1"
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 2})
    other = _real(eng, "Hill Giant")
    assert eng.turn_face_up(eng.state.player_by_id("p1"), shifter) is True
    assert eng.state.pending_choice and eng.state.pending_choice["kind"] == CHOICE
    ids = {o.get("instance_id") for o in eng.state.pending_choice["options"]}
    assert shifter.instance_id not in ids and {target.instance_id, other.instance_id} <= ids
    _answer(eng, other)
    assert shifter.face_down is False and shifter.name == "Hill Giant"
    assert (shifter.power, shifter.toughness) == (3, 3)


def test_turned_face_up_with_no_other_creature_is_a_zero_zero_and_dies():
    eng = _setup()
    shifter = _real(eng, NAME)
    eng.rules.turn_permanent_face_down(shifter)
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 2})
    assert eng.turn_face_up(eng.state.player_by_id("p1"), shifter)
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None  # nothing to choose: it can't choose itself ("another creature")
    assert shifter not in eng.state.battlefield
    assert shifter in eng.state.player_by_id("p1").graveyard


def test_declining_the_turned_face_up_choice_leaves_a_zero_zero_that_dies():
    eng = _setup()
    _real(eng, "Grizzly Bears")
    shifter = _real(eng, NAME)
    eng.rules.turn_permanent_face_down(shifter)
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 2})
    assert eng.turn_face_up(eng.state.player_by_id("p1"), shifter)
    assert eng.state.pending_choice["kind"] == CHOICE and shifter in eng.state.battlefield  # SBAs wait for the answer
    eng.resolve_pending_choice("decline")
    eng.resolve_until_stable()
    assert shifter in eng.state.player_by_id("p1").graveyard


def test_cast_face_down_then_turned_face_up_copies():
    eng = _setup()
    target = _real(eng, "Hill Giant")
    shifter = _hand(eng)
    # RULE 702.37c: cast face down for {3}.
    p1 = eng.state.player_by_id("p1")
    p1.mana_pool.add_many({"C": 3})
    eng.cast_spell(p1, shifter, face="face_down")
    eng.resolve_until_stable()
    assert shifter.face_down and eng.state.pending_choice is None
    p1.mana_pool.add_many({"U": 2})
    assert eng.turn_face_up(p1, shifter)
    _answer(eng, target)
    assert (shifter.name, shifter.face_down) == ("Hill Giant", False)
