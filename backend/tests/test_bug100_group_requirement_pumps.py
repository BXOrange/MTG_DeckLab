"""BUG-100: a group pump's turn-long *requirement* flags also bind later arrivals (RULE 611.2c).

"Each creature you control gets +3/+3 until end of turn and must be blocked this turn if able" (Joraga Invocation):
the +3/+3 is a characteristic change (locked to the creatures present when it resolved), the must-be-blocked
requirement is not (it covers a creature that arrives later). Targeted and counted pumps stay locked. Real engine."""
from __future__ import annotations

import pytest

from mtg_analyzer.game.effects.core import EffectRegistry, GameContext
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import attack, card, cast, filler, game

YOU_CREATURES = {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}


def _creature(eng, name, player, **kw):
    obj = filler(eng, name, player=player, power=kw.pop("power", 2), toughness=kw.pop("toughness", 2), **kw)
    obj.summoning_sick = False
    return obj


def _to_blockers(eng):
    eng.state.current_phase, eng.state.current_step = "combat", "declare_blockers"
    eng.recompute_continuous_effects()


def _end_turn_cleanup(eng):
    eng.state.current_step = "cleanup"
    eng._step_cleanup()
    eng.recompute_continuous_effects()


def _invocation_board():
    eng = game()
    spell = card(eng, "Joraga Invocation", "p1", zone=Zone.HAND)
    early = _creature(eng, "Early", "p1")
    cast(eng, spell)
    return eng, early


def _requirement(obj, flag):
    from mtg_analyzer.game import combat
    return combat.has(obj, flag)


def test_joraga_invocation_binds_a_creature_that_arrives_after_it_resolved():
    eng, early = _invocation_board()
    late = _creature(eng, "Late", "p1")
    eng.recompute_continuous_effects()
    assert _requirement(early, "must_be_blocked") and _requirement(late, "must_be_blocked")
    # The opponent's creatures are not in the described group.
    assert not _requirement(_creature(eng, "Theirs", "p2"), "must_be_blocked")


def test_the_characteristic_half_stays_locked_to_the_creatures_present():
    eng, early = _invocation_board()
    late = _creature(eng, "Late", "p1")
    eng.recompute_continuous_effects()
    assert (early.power, early.toughness) == (5, 5)
    assert (late.power, late.toughness) == (2, 2)
    # The flag is no longer stamped per object: it lives on one floating static.
    assert "must_be_blocked" not in early.temp_keywords
    assert len(eng.state.floating_statics) == 1


def test_the_requirement_is_enforced_in_combat_for_the_later_arrival():
    eng, early = _invocation_board()
    late = _creature(eng, "Late", "p1")
    blocker = _creature(eng, "Wall", "p2")
    p2 = eng.state.player_by_id("p2")
    attack(eng, [late], defender=p2)
    _to_blockers(eng)
    with pytest.raises(ValueError, match="must be blocked"):
        eng._enforce_block_requirements()
    assert blocker.zone == Zone.BATTLEFIELD


def test_requirement_and_pump_end_at_cleanup():
    eng, early = _invocation_board()
    late = _creature(eng, "Late", "p1")
    _end_turn_cleanup(eng)
    assert not eng.state.floating_statics
    assert not _requirement(early, "must_be_blocked") and not _requirement(late, "must_be_blocked")
    after = _creature(eng, "Next Turn", "p1")
    assert not _requirement(after, "must_be_blocked")


def test_attacks_if_able_group_pump_binds_a_later_arrival_with_a_subtype_narrowing():
    """The same path for the attack-side flag, with the pump's own ``subtypes`` narrowing the description."""
    eng = game()
    source = _creature(eng, "Source", "p1")
    goblin = _creature(eng, "Early Goblin", "p1", type_line="Creature — Goblin")
    effect = EffectRegistry.create("pump", {
        "power": 1, "toughness": 0, "keywords": ["haste", "attacks_if_able"],
        "selector": YOU_CREATURES, "subtypes": ["goblin"]})
    effect.source = source
    effect.apply(GameContext(state=eng.state, engine=eng.rules), [])
    late_goblin = _creature(eng, "Late Goblin", "p1", type_line="Creature — Goblin")
    late_bear = _creature(eng, "Late Bear", "p1", type_line="Creature — Bear")
    eng.recompute_continuous_effects()
    assert _requirement(goblin, "attacks_if_able") and _requirement(late_goblin, "attacks_if_able")
    assert not _requirement(late_bear, "attacks_if_able") and not _requirement(source, "attacks_if_able")
    # haste and +1/+0 are characteristics: locked to the group present at resolution.
    assert "haste" in goblin.temp_keywords and "haste" not in late_goblin.temp_keywords
    assert goblin.power == 3 and late_goblin.power == 2


def test_a_targeted_requirement_pump_stays_locked_to_its_target():
    eng = game()
    spell = card(eng, "Boiling Blood", "p1", zone=Zone.HAND)
    victim = _creature(eng, "Victim", "p2")
    cast(eng, spell, targets=[victim])
    late = _creature(eng, "Late", "p2")
    eng.recompute_continuous_effects()
    assert _requirement(victim, "attacks_if_able") and not _requirement(late, "attacks_if_able")
    assert not eng.state.floating_statics


def test_a_relational_group_keeps_the_resolution_time_stamp():
    """``of: created`` (Legion Warboss's token) names what the clause made: later arrivals are not part of it."""
    eng = game()
    source = _creature(eng, "Source", "p1")
    early = _creature(eng, "Early", "p1")
    effect = EffectRegistry.create("pump", {
        "keywords": ["attacks_if_able"], "selector": {"zone": "battlefield", "of": "chosen"}})
    effect.source = source
    effect.apply(GameContext(state=eng.state, engine=eng.rules), [])
    assert not eng.state.floating_statics and not early.temp_keywords


def test_group_requirement_survives_clone_and_session_snapshot():
    eng, early = _invocation_board()
    clone = eng.state.clone()
    assert len(clone.floating_statics) == 1 and clone.floating_statics[0] is not eng.state.floating_statics[0]
    assert clone.floating_statics[0].duration == "end_of_turn"
    session = GameSession(eng, mode="multiplayer")
    restored = session.engine.state.clone()
    assert restored.floating_statics
    late = _creature(eng, "Late", "p1")
    eng.recompute_continuous_effects()
    assert _requirement(late, "must_be_blocked")


def test_bident_of_thassa_attack_requirement_binds_an_opposing_creature_that_arrives_later():
    """A resolve-time ``grant_until`` of the flag over a described group (Bident, EDHREC 446) is open-ended too."""
    from tests.support.deck_batch import activate
    eng = game()
    bident = card(eng, "Bident of Thassa", "p1")
    early = _creature(eng, "Early", "p2")
    eng.state.player_by_id("p1").mana_pool.add_many({"U": 2})
    activate(eng, bident, index=0)
    late = _creature(eng, "Late", "p2")
    mine = _creature(eng, "Mine", "p1")
    eng.recompute_continuous_effects()
    assert _requirement(early, "attacks_if_able") and _requirement(late, "attacks_if_able")
    assert not _requirement(mine, "attacks_if_able")
    _end_turn_cleanup(eng)
    assert not _requirement(early, "attacks_if_able") and not _requirement(late, "attacks_if_able")


def test_grant_until_requirement_with_an_empty_group_still_binds_a_later_arrival():
    from mtg_analyzer.game.effects.core import EffectRegistry, GameContext
    eng = game()
    source = _creature(eng, "Source", "p1")
    effect = EffectRegistry.create("grant_until", {
        "static": {"type": "grant_keyword", "params": {
            "affects": {"zone": "battlefield", "of": "opponents", "filter": {"card_type": "creature"}},
            "keywords": ["haste", "attacks_if_able"]}},
        "duration": "end_of_turn", "target_kind": None, "lock_group": True})
    effect.source = source
    effect.apply(GameContext(state=eng.state, engine=eng.rules), [])
    late = _creature(eng, "Late", "p2")
    eng.recompute_continuous_effects()
    assert _requirement(late, "attacks_if_able")
    assert "haste" not in late.granted_keywords  # the characteristic half had an empty group at resolution


def test_goblin_diplomats_binds_every_creature_including_a_later_arrival():
    """Goblin Diplomats (EDHREC 11,763): "Each creature attacks this turn if able" (any controller)."""
    from tests.support.deck_batch import activate
    eng = game()
    diplomats = card(eng, "Goblin Diplomats", "p1")
    diplomats.summoning_sick = False
    early = _creature(eng, "Early", "p2")
    activate(eng, diplomats, index=0)
    late = _creature(eng, "Late", "p1")
    eng.recompute_continuous_effects()
    assert _requirement(early, "attacks_if_able") and _requirement(late, "attacks_if_able")
    _end_turn_cleanup(eng)
    assert not _requirement(early, "attacks_if_able") and not _requirement(late, "attacks_if_able")
