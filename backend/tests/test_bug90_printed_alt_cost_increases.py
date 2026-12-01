"""BUG-90: RULE 601.2f applies cost increases (and reductions) to the total cost, an alternative cost or a
"without paying its mana cost" cast included, so Thalia's {1} is owed on Force of Will's pitch cost.

Official rulings checked (understand-card ``rulings``): Thalia, Guardian of Thraben (the additional {1} is paid on top of
any alternative cost / free cast); Force of Will (the alternative cost is paid instead of the mana cost, other cost
increases still apply); Hand of Emrakul (Thalia-style increases are added to the alternative cost); Deadly Rollick /
Fierce Guardianship (a free cast still pays cost increases)."""

from __future__ import annotations

from tests import turn_history_events as history
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.models.game.game_state import StackItem
from tests.support.deck_batch import card, game, main_phase


def _enemy_spell(engine):
    """A spell on the stack for Force of Will to target."""
    bolt = card(engine, "Lightning Bolt", player="p2", zone=Zone.HAND)
    bolt.zone = Zone.STACK
    engine.state.player_by_id("p2").hand.remove(bolt)
    engine.state.stack.append(StackItem(kind="spell", controller_id="p2", obj=bolt, description=bolt.name, effects=[]))
    return bolt


def _board(*, taxed=True, hand=("Force of Will",)):
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    if taxed:
        card(engine, "Thalia, Guardian of Thraben", player="p2")  # noncreature spells cost {1} more (RULE 601.2f)
    spells = [card(engine, name, zone=Zone.HAND) for name in hand]
    if "Force of Will" in hand:
        _enemy_spell(engine)
    card(engine, "Brainstorm", zone=Zone.HAND)  # the blue card exiled to pitch
    return engine, player, spells


def test_pitch_cost_owes_the_cost_increase_and_spends_it():
    engine, player, (fow,) = _board()
    assert not engine.can_cast(player, fow, alt_cost=True)
    player.mana_pool.add_many({"C": 1})
    assert engine.can_cast(player, fow, alt_cost=True)
    engine.cast_spell(player, fow, targets=[engine.state.stack[0].obj], alt_cost=True)
    assert player.mana_pool.total() == 0


def test_pitch_cost_without_a_cost_increase_needs_no_mana():
    engine, player, (fow,) = _board(taxed=False)
    assert engine.can_cast(player, fow, alt_cost=True)
    player.mana_pool.add_many({"C": 1})
    engine.cast_spell(player, fow, targets=[engine.state.stack[0].obj], alt_cost=True)
    assert player.mana_pool.total() == 1


def test_a_reduction_never_makes_the_pitch_cost_need_negative_mana():
    engine, player, (fow,) = _board(taxed=False)
    card(engine, "Goblin Electromancer")  # instants and sorceries cost {1} less (RULE 118.7)
    assert engine.can_cast(player, fow, alt_cost=True)
    engine.cast_spell(player, fow, targets=[engine.state.stack[0].obj], alt_cost=True)
    assert player.mana_pool.total() == 0


def test_a_reduction_and_an_increase_net_out_on_the_pitch_cost():
    engine, player, (fow,) = _board()
    card(engine, "Goblin Electromancer")
    assert engine.can_cast(player, fow, alt_cost=True)  # {0} + {1} - {1}


def test_free_cast_still_pays_the_cost_increase():
    engine, player, (rollick,) = _board(hand=("Deadly Rollick",))
    commander = card(engine, "Grizzly Bears", zone=Zone.COMMAND)
    commander.is_commander = True
    assert not engine.can_cast(player, rollick, free=True)
    player.mana_pool.add_many({"C": 1})
    assert engine.can_cast(player, rollick, free=True)
    engine.cast_spell(player, rollick, targets=[engine.state.permanents_controlled_by("p2")[0]], free=True)
    assert player.mana_pool.total() == 0


def test_free_cast_without_a_cost_increase_stays_free():
    engine, player, (rollick,) = _board(taxed=False, hand=("Deadly Rollick",))
    commander = card(engine, "Grizzly Bears", zone=Zone.COMMAND)
    commander.is_commander = True
    assert engine.can_cast(player, rollick, free=True)


def test_trap_free_cast_condition_owes_the_cost_increase():
    engine, player, (trap,) = _board(hand=("Mindbreak Trap",))
    history.cast_spell(engine.state, "p2", times=3)  # "if an opponent has cast three or more spells this turn"
    assert not engine.can_cast(player, trap, free=True)
    player.mana_pool.add_many({"C": 1})
    assert engine.can_cast(player, trap, free=True)


def test_legal_actions_stop_offering_the_pitch_cast_when_the_tax_cannot_be_paid():
    engine, player, (fow,) = _board()
    def alt_casts():
        return [a for a in engine.legal_actions(player) if a.get("instance_id") == fow.instance_id
                and a.get("alt_cost")]
    assert alt_casts() == []
    player.mana_pool.add_many({"C": 1})
    assert alt_casts()


# --- commander tax (RULE 903.8) on every cost basis, owed once -------------------------------------------------------

def _commander(engine, player, name, casts):
    commander = card(engine, name, zone=Zone.COMMAND)
    commander.is_commander = True
    player.commander_casts[commander.instance_id] = casts
    return commander


def test_commander_tax_is_owed_on_a_pitch_style_alternative_cost():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    card(engine, "Fist of Suns")  # WUBRG instead of the mana cost
    commander = _commander(engine, player, "Serra Angel", casts=1)
    player.mana_pool.add_many({"W": 1, "U": 1, "B": 1, "R": 1, "G": 1})
    assert not engine.can_cast(player, commander, alt_cost=True)  # alt cost + {2}
    player.mana_pool.add_many({"C": 2})
    assert engine.can_cast(player, commander, alt_cost=True)
    engine.cast_spell(player, commander, alt_cost=True)
    assert player.mana_pool.total() == 0


def test_commander_tax_is_not_owed_on_a_first_cast_or_from_hand():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    card(engine, "Fist of Suns")
    first = _commander(engine, player, "Serra Angel", casts=0)
    in_hand = card(engine, "Grizzly Bears", zone=Zone.HAND)
    in_hand.is_commander = True
    player.commander_casts[in_hand.instance_id] = 3  # cast from hand: no tax (RULE 903.8)
    player.mana_pool.add_many({"W": 1, "U": 1, "B": 1, "R": 1, "G": 1})
    assert engine.can_cast(player, first, alt_cost=True)
    assert engine.can_cast(player, in_hand, alt_cost=True)


def test_commander_tax_is_owed_on_a_free_cast_from_the_command_zone():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    card(engine, "Grizzly Bears", player="p2")  # Deadly Rollick's target
    rollick = _commander(engine, player, "Deadly Rollick", casts=2)
    assert not engine.can_cast(player, rollick, free=True)
    player.mana_pool.add_many({"C": 4})
    assert engine.can_cast(player, rollick, free=True)
    engine.cast_spell(player, rollick, targets=[engine.state.permanents_controlled_by("p2")[0]], free=True)
    assert player.mana_pool.total() == 0


def test_the_ordinary_recast_still_pays_the_commander_tax_exactly_once():
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    commander = _commander(engine, player, "Grizzly Bears", casts=1)  # {1}{G}
    player.mana_pool.add_many({"G": 1, "C": 3})
    assert engine.can_cast(player, commander)
    engine.cast_spell(player, commander)
    assert player.mana_pool.total() == 0


# --- dash: the increase applies once ---------------------------------------------------------------------------------

def _dash_board(*sources):
    engine = game()
    player = engine.state.player_by_id("p1")
    main_phase(engine)
    for source in sources:
        card(engine, source, player="p2")
    return engine, player, card(engine, "Mardu Scout", zone=Zone.HAND)  # Goblin, dash {1}{R}


def test_dash_cost_owes_a_cost_increase_exactly_once():
    engine, player, zurgo = _dash_board("Sphere of Resistance")  # spells cost {1} more
    player.mana_pool.add_many({"R": 1, "C": 1})
    assert not engine.can_cast(player, zurgo, alt_cost=True)  # dash {1}{R} + {1} = three mana
    player.mana_pool.add_many({"C": 1})
    assert engine.can_cast(player, zurgo, alt_cost=True)
    engine.cast_spell(player, zurgo, alt_cost=True)
    assert player.mana_pool.total() == 0  # not {2} extra


def test_dash_cost_takes_a_generic_reduction_once():
    engine, player, zurgo = _dash_board()
    card(engine, "Goblin Warchief")  # creature spells cost {1} less
    player.mana_pool.add_many({"R": 1})
    assert engine.can_cast(player, zurgo, alt_cost=True)  # {1}{R} - {1}
    engine.cast_spell(player, zurgo, alt_cost=True)
    assert player.mana_pool.total() == 0
