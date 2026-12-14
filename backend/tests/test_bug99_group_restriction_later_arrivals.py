"""BUG-99: a turn-long group combat restriction also covers creatures that arrive later (RULE 611.2c).

"Creatures your opponents control block this turn if able" (Brutal Hordechief), "black creatures you control can't be
blocked this turn except by black creatures" (Dread Charge) and "creatures you control can't be blocked this turn"
(Keeper of Keys) change neither characteristics nor control, so the set they affect is the description, not the objects
present when the ability resolved. Cards, real engine."""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import activate, attack, card, cast, filler, game, step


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


def _hordechief_board():
    eng = game()
    chief = card(eng, "Brutal Hordechief", "p1")
    attacker = _creature(eng, "Raider", "p1")
    early = _creature(eng, "Early Wall", "p2")
    eng.state.player_by_id("p1").mana_pool.add_many({"R": 5})
    activate(eng, chief, index=0)
    return eng, attacker, early


def test_hordechief_requires_a_flash_creature_that_arrives_later_to_block():
    eng, attacker, early = _hordechief_board()
    late = _creature(eng, "Flash Bear", "p2")  # enters after the ability resolved
    attack(eng, [attacker], defender=eng.state.player_by_id("p2"))
    _to_blockers(eng)
    from mtg_analyzer.game import combat
    assert combat.combat_restrictions(early, "must_block_if_able")
    assert combat.combat_restrictions(late, "must_block_if_able")
    with pytest.raises(ValueError, match="must block"):
        eng._enforce_block_requirements()


def test_the_restriction_is_a_floating_static_not_a_stamp_and_never_reaches_your_own_creatures():
    eng, attacker, early = _hordechief_board()
    assert not early.temp_combat_restrictions  # nothing stamped on the objects present at resolution
    assert len(eng.state.floating_statics) == 1
    assert not [r for r in attacker.combat_restrictions if r["kind"] == "must_block_if_able"]
    ally = _creature(eng, "Late Ally", "p1")
    assert not [r for r in ally.combat_restrictions if r["kind"] == "must_block_if_able"]


def test_group_restriction_expires_at_cleanup():
    eng, attacker, early = _hordechief_board()
    late = _creature(eng, "Flash Bear", "p2")
    assert [r for r in late.combat_restrictions if r["kind"] == "must_block_if_able"]
    _end_turn_cleanup(eng)
    assert not eng.state.floating_statics
    assert not [r for r in late.combat_restrictions if r["kind"] == "must_block_if_able"]
    after = _creature(eng, "Next Turn Bear", "p2")
    assert not [r for r in after.combat_restrictions if r["kind"] == "must_block_if_able"]


def test_group_restriction_survives_clone_and_undo():
    eng, attacker, early = _hordechief_board()
    clone = eng.state.clone()
    assert len(clone.floating_statics) == 1
    twin = clone.floating_statics[0]
    assert twin is not eng.state.floating_statics[0]
    assert twin.duration == "end_of_turn" and twin.affects["of"] == "opponents"
    # The session's undo snapshot round-trips the same list.
    session = GameSession(eng, mode="multiplayer")
    restored = session.engine.state.clone()
    late = _creature(eng, "Flash Bear", "p2")
    assert [r for r in late.combat_restrictions if r["kind"] == "must_block_if_able"]
    assert restored.floating_statics


def test_dread_charge_covers_a_black_creature_that_arrives_after_it_resolved():
    eng = game()
    charge = card(eng, "Dread Charge", "p1", zone=Zone.HAND)
    early = _creature(eng, "Early Black", "p1", mana_cost_string="{B}", mv=1)
    cast(eng, charge)
    late = _creature(eng, "Late Black", "p1", mana_cost_string="{B}", mv=1)
    red = _creature(eng, "Late Red", "p1", mana_cost_string="{R}", mv=1)
    white_blocker = _creature(eng, "White Wall", "p2", mana_cost_string="{W}", mv=1)
    black_blocker = _creature(eng, "Black Wall", "p2", mana_cost_string="{B}", mv=1)
    p2 = eng.state.player_by_id("p2")
    attack(eng, [early, late, red], defender=p2)
    _to_blockers(eng)
    assert not eng.can_block(p2, white_blocker, late)  # the later black creature is covered too
    assert not eng.can_block(p2, white_blocker, early)
    assert eng.can_block(p2, black_blocker, late)
    assert eng.can_block(p2, white_blocker, red)  # the description is "black creatures"


def test_keeper_of_keys_group_unblockable_covers_a_later_arrival():
    eng = game()
    keeper = card(eng, "Keeper of Keys", "p1")
    eng.state.monarch_id = "p1"
    step(eng, "upkeep", "p1")
    late = _creature(eng, "Late Raider", "p1")
    blocker = _creature(eng, "Wall", "p2")
    p2 = eng.state.player_by_id("p2")
    attack(eng, [late], defender=p2)
    _to_blockers(eng)
    assert not eng.can_block(p2, blocker, late)
    _end_turn_cleanup(eng)
    assert not eng.state.floating_statics
    assert not [r for r in late.combat_restrictions if r["kind"] == "cant_be_blocked_by"]


def test_a_targeted_restriction_stays_locked_to_its_targets():
    """"Up to two target creatures can't block this turn" names objects: a later arrival is not affected."""
    eng = game()
    spell = card(eng, "Abandon the Post", "p1", zone=Zone.HAND)
    victim = _creature(eng, "Victim", "p2")
    cast(eng, spell, targets=[victim])
    late = _creature(eng, "Late Wall", "p2")
    attacker = _creature(eng, "Raider", "p1")
    p2 = eng.state.player_by_id("p2")
    attack(eng, [attacker], defender=p2)
    _to_blockers(eng)
    assert not eng.can_block(p2, victim, attacker)
    assert eng.can_block(p2, late, attacker)
    assert not eng.state.floating_statics


def test_legion_loyalist_keeps_the_characteristic_half_locked_but_opens_the_restriction():
    """First strike / trample change characteristics (locked to the creatures present); the token bar does not."""
    eng = game()
    card(eng, "Legion Loyalist", "p1")
    a = _creature(eng, "A", "p1")
    b = _creature(eng, "B", "p1")
    loyalist = next(o for o in eng.state.battlefield if o.name == "Legion Loyalist")
    attack(eng, [loyalist, a, b], defender=eng.state.player_by_id("p2"))
    late = _creature(eng, "Late", "p1")
    eng.recompute_continuous_effects()
    assert "first_strike" in a.granted_keywords or a.temp_keywords
    assert "first_strike" not in set(late.granted_keywords) | set(late.temp_keywords)
    assert [r for r in late.combat_restrictions if r["kind"] == "cant_be_blocked_by"]
    assert [r for r in a.combat_restrictions if r["kind"] == "cant_be_blocked_by"]


def test_a_relational_scope_keeps_the_resolution_time_stamp():
    """``chosen``/``defending``/``attached_controller`` read their source when asked, so they stay stamped."""
    from mtg_analyzer.game.effects.attachments_transforms import _described_group
    assert _described_group({"zone": "battlefield", "of": "opponents", "filter": {"card_type": "creature"}})
    assert not _described_group({"zone": "battlefield", "of": "defending"})
    assert not _described_group({"zone": "battlefield", "of": "chosen"})
    assert not _described_group("attached_permanent")
    assert not _described_group({"zone": "graveyard", "of": "you"})


def test_cant_block_group_form_covers_a_later_arrival_and_keeps_the_filter():
    """The mass `cant_block_this_turn` ("creatures without flying can't block this turn") shares the flaw."""
    from mtg_analyzer.game.effects.core import EffectRegistry, GameContext
    eng = game()
    source = _creature(eng, "Source", "p1")
    early = _creature(eng, "Early", "p2")
    flyer = _creature(eng, "Flyer", "p2", keywords=["flying"])
    effect = EffectRegistry.create("cant_block_this_turn", {
        "selector": {"zone": "battlefield", "of": "opponents", "filter": {"card_type": "creature"}},
        "filter": {"without_keyword": "flying"},
    })
    effect.source = source
    effect.apply(GameContext(state=eng.state, engine=eng.rules), [])
    late = _creature(eng, "Late", "p2")
    attacker = _creature(eng, "Raider", "p1")
    p2 = eng.state.player_by_id("p2")
    attack(eng, [attacker], defender=p2)
    _to_blockers(eng)
    assert not eng.can_block(p2, early, attacker)
    assert not eng.can_block(p2, late, attacker)
    assert eng.can_block(p2, flyer, attacker)  # outside the described group
