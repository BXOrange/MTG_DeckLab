"""The Ur-Dragon: Eminence Dragon discount from the command zone; attack draws that many, then may put a permanent."""
from mtg_analyzer.game import continuous
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import answer, card, filler, game


def test_eminence_discounts_other_dragons_from_command_zone():
    engine = game()
    ur = card(engine, "The Ur-Dragon", zone=Zone.COMMAND)
    dragon = filler(engine, "Other Dragon", type_line="Creature — Dragon", mv=5, zone=Zone.HAND)
    human = filler(engine, "Human", type_line="Creature — Human", mv=5, zone=Zone.HAND)
    me = engine.state.player_by_id("p1")
    assert continuous.cost_reduction_for(engine.state, me, dragon)[0] == 1
    assert continuous.cost_reduction_for(engine.state, me, human)[0] == 0
    assert continuous.cost_reduction_for(engine.state, me, ur)[0] == 0  # "other" Dragon spells only


def test_eminence_applies_on_the_battlefield_and_only_to_its_controller():
    engine = game()
    card(engine, "The Ur-Dragon")
    mine = filler(engine, "Dragon", type_line="Creature — Dragon", mv=5, zone=Zone.HAND)
    theirs = filler(engine, "Their Dragon", type_line="Creature — Dragon", mv=5, player="p2", zone=Zone.HAND)
    assert continuous.cost_reduction_for(engine.state, engine.state.player_by_id("p1"), mine)[0] == 1
    assert continuous.cost_reduction_for(engine.state, engine.state.player_by_id("p2"), theirs)[0] == 0


def test_attack_draws_that_many_then_may_put_a_permanent_from_hand():
    engine = game(library=10)
    ur = card(engine, "The Ur-Dragon")
    other = filler(engine, "Drake", type_line="Creature — Dragon", power=2, toughness=2)
    perm = filler(engine, "Hand Permanent", type_line="Artifact", mv=3, zone=Zone.HAND)
    me = engine.state.player_by_id("p1")
    before = len(me.hand)
    engine.state.fire_event(GameEvent(EventType.ATTACKERS_DECLARED, player_id="p1", controller_id="p1",
                                      attacker_ids=[ur.instance_id, other.instance_id], count=2))
    engine.resolve_until_stable()
    answer(engine, pick=lambda c: str(c["options"][0]["id"]) if c.get("options") else None)
    assert len(me.hand) + (perm.zone == Zone.BATTLEFIELD) == before + 2  # drew two; the pick left hand if taken
    assert perm.zone == Zone.BATTLEFIELD
