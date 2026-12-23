"""PAR-353 batch 13: hand-authored cards, each executed on the real engine with its real cached card.

RULE 603 (triggers), 608.2 (resolution), 705.1 (coin flips), 707.10 (copying spells), 701.5 (counter).
"""
from __future__ import annotations

import pytest

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import (
    RICH, activate, answer, attack, card, cast, enter, filler, game, pick_label, main_phase, put_on_battlefield, stack_library, step,
)


def _life(eng, pid):
    return eng.state.player_by_id(pid).life


def _hand(eng, pid="p1"):
    return len(eng.state.player_by_id(pid).hand)


# -- Krark, the Thumbless -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("won", [True, False])
def test_krark_flip_copies_on_win_and_returns_the_spell_on_loss(monkeypatch, won):
    eng = game()
    card(eng, "Krark, the Thumbless")
    monkeypatch.setattr(eng.rules, "coin_flip", lambda *a, **k: won)
    bolt = card(eng, "Lightning Bolt", zone=Zone.HAND)
    p1 = eng.state.player_by_id("p1")
    main_phase(eng)
    p1.mana_pool.add_many(RICH)
    eng.cast_spell(p1, bolt, targets=[eng.state.player_by_id("p2")])
    eng.resolve_until_stable()
    answer(eng, limit=4)
    if won:
        assert _life(eng, "p2") == 14  # the original and the copy each deal 3
        assert bolt.zone == Zone.GRAVEYARD
    else:
        assert _life(eng, "p2") == 20  # returned to hand, never resolved
        assert bolt in p1.hand


# -- Spellstutter Sprite --------------------------------------------------------------------------------------------------

def _opponent_spell(eng, name):
    """``name`` (a real instant) cast by p2 at p1's face and left on the stack for p1's Sprite to answer."""
    spell = card(eng, name, player="p2", zone=Zone.HAND)
    p2 = eng.state.player_by_id("p2")
    p2.mana_pool.add_many(RICH)
    eng.cast_spell(p2, spell, targets=[eng.state.player_by_id("p1")])
    return spell


@pytest.mark.parametrize("name,countered", [("Lightning Bolt", True), ("Searing Spear", False)])
def test_spellstutter_sprite_counters_spells_up_to_the_faerie_count(name, countered):
    eng = game()
    spell = _opponent_spell(eng, name)  # mana value 1 / 2; the Sprite alone is one Faerie: X = 1
    put_on_battlefield(eng, "Spellstutter Sprite")
    answer(eng, limit=4)
    eng.resolve_until_stable()
    assert spell.zone == Zone.GRAVEYARD
    assert _life(eng, "p1") == (20 if countered else 17)  # an out-of-range spell is no legal target: it resolves


def test_spellstutter_sprite_counts_every_faerie_you_control():
    eng = game()
    filler(eng, "Pixie", "Creature — Faerie", power=1, toughness=1)
    spell = _opponent_spell(eng, "Searing Spear")
    put_on_battlefield(eng, "Spellstutter Sprite")  # two Faeries: X = 2
    answer(eng, limit=4)
    eng.resolve_until_stable()
    assert spell.zone == Zone.GRAVEYARD and _life(eng, "p1") == 20


# -- Come Back Wrong ------------------------------------------------------------------------------------------------------

def test_come_back_wrong_steals_the_destroyed_creature_until_your_next_end_step():
    eng = game()
    victim = filler(eng, "Victim", "Creature — Bear", player="p2", power=2, toughness=2)
    spell = card(eng, "Come Back Wrong", zone=Zone.HAND)
    cast(eng, spell, targets=[victim])
    answer(eng, limit=4)
    assert victim.zone == Zone.BATTLEFIELD and victim.controller_id == "p1"  # a new object under the caster's control
    step(eng, "end")
    assert victim.zone == Zone.GRAVEYARD  # sacrificed (RULE 701.21), back in its owner's graveyard


def test_come_back_wrong_returns_nothing_for_an_indestructible_creature():
    eng = game()
    victim = filler(eng, "Rock", "Creature — Golem", player="p2", power=2, toughness=2, keywords=["Indestructible"])
    cast(eng, card(eng, "Come Back Wrong", zone=Zone.HAND), targets=[victim])
    answer(eng, limit=4)
    assert victim.zone == Zone.BATTLEFIELD and victim.controller_id == "p2"


# -- Mardu Siegebreaker ---------------------------------------------------------------------------------------------------

def test_mardu_siegebreaker_copies_the_exiled_creature_into_the_attack_for_each_opponent_then_sacrifices_them():
    eng = game(players=3)
    ally = filler(eng, "Ally", "Creature — Bear", power=3, toughness=3)
    siege = put_on_battlefield(eng, "Mardu Siegebreaker")
    answer(eng, pick_label("Ally"), limit=4)
    assert ally.zone == Zone.EXILE
    siege.summoning_sick = False
    attack(eng, [siege])
    answer(eng, limit=6)
    copies = [o for o in eng.state.battlefield if o.is_token and o.name == "Ally"]
    assert len(copies) == 2 and all(o.tapped and o.attacking for o in copies)
    assert {o.combat_defender["id"] for o in copies} == {"p2", "p3"}  # one per opponent
    step(eng, "end")
    assert not [o for o in eng.state.battlefield if o.is_token]


# -- Omnath, Locus of Mana ------------------------------------------------------------------------------------------------

def test_omnath_grows_per_unspent_green_mana_and_keeps_that_mana_between_steps():
    eng = game()
    omnath = card(eng, "Omnath, Locus of Mana")
    pool = eng.state.player_by_id("p1").mana_pool
    pool.add_many({"G": 3, "R": 2, "C": 1})  # only green counts
    eng.recompute_continuous_effects()
    assert (omnath.power, omnath.toughness) == (4, 4)
    from mtg_analyzer.game import continuous
    continuous.empty_mana_pool(eng.state, eng.state.player_by_id("p1"))  # a step ends (RULE 500.4)
    eng.recompute_continuous_effects()
    assert pool.pool["G"] == 3 and pool.pool["R"] == 0 and (omnath.power, omnath.toughness) == (4, 4)


# -- Screaming Nemesis ----------------------------------------------------------------------------------------------------

def _nemesis_hit(eng, nemesis, amount, target_id):
    """Deal ``amount`` damage to the Nemesis from an opposing creature, then aim its trigger at ``target_id``."""
    eng.rules.deal_damage(nemesis, amount, filler(eng, "Shocker", "Creature", player="p2", power=amount, toughness=amount))
    eng.resolve_until_stable()
    assert eng.state.pending_choice["kind"] == "trigger_target"
    eng.resolve_pending_choice(str(target_id))
    eng.resolve_until_stable()


def test_screaming_nemesis_redirects_the_damage_to_a_player_who_then_cannot_gain_life_for_the_rest_of_the_game():
    eng = game()
    nemesis = card(eng, "Screaming Nemesis")
    p2 = eng.state.player_by_id("p2")
    _nemesis_hit(eng, nemesis, 2, "p2")
    assert _life(eng, "p2") == 18  # "that much" damage
    eng.rules.gain_life(p2, 5)
    assert _life(eng, "p2") == 18  # RULE 119.7: can't gain life
    # The lock is not "this turn": the end-of-turn sweep of life-gain shields keeps it (RULE 611.2c).
    turn = eng.state.internal_turn.number
    for _ in range(40):
        if eng.state.internal_turn.number > turn:
            break
        eng.advance_step()
    assert eng.state.internal_turn.number > turn
    eng.rules.gain_life(p2, 5)
    assert _life(eng, "p2") == 18
    eng.rules.gain_life(eng.state.player_by_id("p1"), 3)
    assert _life(eng, "p1") == 23


def test_screaming_nemesis_hitting_a_creature_locks_no_life_gain():
    eng = game()
    nemesis = card(eng, "Screaming Nemesis")
    bear = filler(eng, "Bear", "Creature — Bear", player="p2", power=5, toughness=5)
    _nemesis_hit(eng, nemesis, 2, bear.instance_id)
    assert bear.damage_marked == 2
    eng.rules.gain_life(eng.state.player_by_id("p2"), 4)
    assert _life(eng, "p2") == 24
