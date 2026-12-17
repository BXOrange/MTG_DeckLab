"""BUG-104 -- trample over planeswalkers (RULE 702.19c-g) on a real GameEngine.

RULE 702.19c: a creature with trample over planeswalkers that attacks a planeswalker assigns lethal damage to its
blockers, then at least the planeswalker's loyalty (counting damage other creatures assign it in the same step) to the
planeswalker, and may assign the rest to the planeswalker's controller. RULE 702.19d/e: with no blockers left it divides
what it has; if the planeswalker has left combat the defending player takes its place. RULE 702.19f: without the variant
none of the damage goes to the player. The variant is its own keyword ability (RULE 702.19g), so "loses trample" does not
remove it and it needs no plain trample beside it.
"""

from __future__ import annotations

import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.combat_damage_division import AUTO_OPTION_ID, CHOICE_KIND
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone

VARIANT_TEXT = "Trample over planeswalkers"
#: Thrasta's real keyword lines: the Scryfall array lists "Trample" for both of its lines.
THRASTA_TEXT = "Trample, haste\nTrample over planeswalkers (This creature can deal excess combat damage to the controller of the planeswalker it's attacking.)"
START_LIFE = 20


def _creature(name, power, toughness, text="", keywords=()):
    return Card(id=name, name=name, type_line="Creature — Human", is_creature=True,
                power=power, toughness=toughness, oracle_text=text, keywords=list(keywords))


def _put(eng, card, controller="p1"):
    obj = GameObject(card, owner_id=controller, zone=Zone.BATTLEFIELD)
    obj.summoning_sick = False
    bind_from_catalogue(obj)
    eng.state.add_to_battlefield(obj)
    return obj


def _key(obj):
    return f"o{obj.instance_id}"


def _life(eng):
    return eng.state.player_by_id("p2").life


class Board:
    """Alice (p1) attacks Bob's (p2) planeswalker, or Bob directly, with the given creatures."""

    def __init__(self, attackers, *, loyalty=3, blocks=None, ask=True, at_player=False, walker_gone=False,
                 blockers_gone=False):
        """``attackers``: name -> (power, text, keywords); ``blocks``: blocker name -> (power, toughness, [attacker names])."""
        self.eng = eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=START_LIFE,
                                             starting_hand=0)
        eng.state.interactive_combat_damage = ask
        self.walker = _put(eng, Card(id="pw", name="Walker", type_line="Legendary Planeswalker — Test", loyalty=loyalty), "p2")
        self.attackers = {n: _put(eng, _creature(n, p, 9, text, kw)) for n, (p, text, kw) in attackers.items()}
        self.blockers = {n: _put(eng, _creature(n, p, t), "p2") for n, (p, t, _) in (blocks or {}).items()}
        eng.recompute_continuous_effects()
        eng.start()
        while eng.state.current_step != "declare_attackers":
            eng.advance_step()
        target = ({"kind": "player", "id": "p2"} if at_player
                  else {"kind": "planeswalker", "instance_id": self.walker.instance_id})
        eng.declare_attackers(eng.state.active_player, [{"attacker": a, "defender": target} for a in self.attackers.values()])
        eng.advance_step()
        for name, (_, _, blocked) in (blocks or {}).items():
            blocker, ids = self.blockers[name], [self.attackers[a].instance_id for a in blocked]
            blocker.blocking, blocker.additional_blocking = ids[0], ids[1:]
            for a in blocked:
                self.attackers[a].is_blocked = True
                self.attackers[a].blocked_by.append(blocker.instance_id)
        if blockers_gone:  # RULE 509.1h: the attacker stays blocked although nothing blocks it any more
            for blocker in self.blockers.values():
                eng.state.battlefield.remove(blocker)
        if walker_gone:  # RULE 506.4: the planeswalker leaves the battlefield and so combat
            eng.state.battlefield.remove(self.walker)
            eng.state.player_by_id("p2").graveyard.append(self.walker)
        for _ in range(8):
            if eng.state.pending_choice or eng.state.current_step == "end_combat":
                break
            eng.advance_step()

    @property
    def loyalty(self):
        return self.walker.counters.get("loyalty", 0)

    def recipients(self):
        return {r["name"]: r for r in self.eng.state.pending_choice["recipients"]}


def _variant(power):
    return (power, VARIANT_TEXT, [])


# -- the keyword itself ---------------------------------------------------------------------------


def test_thrasta_has_both_keywords_and_the_variant_is_not_plain_trample():
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=START_LIFE, starting_hand=0)
    thrasta = _put(eng, _creature("Thrasta", 7, 7, THRASTA_TEXT, ["Haste", "Trample"]))
    variant_only = _put(eng, _creature("Kevin", 3, 3, VARIANT_TEXT, ["Trample"]))  # Scryfall folds the variant into Trample
    plain = _put(eng, _creature("Plain", 3, 3, "Trample", ["Trample"]))
    assert combat.has_trample(thrasta) and combat.has_trample_over_planeswalkers(thrasta)
    assert combat.has_trample_over_planeswalkers(variant_only) and not combat.has_trample(variant_only)
    assert combat.tramples(variant_only)  # RULE 702.19c: "a variant of trample", assigned as 702.19b describes
    assert combat.has_trample(plain) and not combat.has_trample_over_planeswalkers(plain)


def test_losing_trample_leaves_the_variant_and_the_other_way_round():
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=START_LIFE, starting_hand=0)
    thrasta = _put(eng, _creature("Thrasta", 7, 7, THRASTA_TEXT, ["Haste", "Trample"]))
    thrasta.temp_removed_keywords = {"trample"}
    assert not combat.has_trample(thrasta) and combat.has_trample_over_planeswalkers(thrasta)
    thrasta.temp_removed_keywords = {"trample_over_planeswalkers"}
    assert combat.has_trample(thrasta) and not combat.has_trample_over_planeswalkers(thrasta)
    thrasta.temp_removed_keywords = set()
    thrasta._loses_all_abilities = True
    assert not combat.tramples(thrasta)


def test_the_variant_can_be_granted():
    eng = GameEngine.new_game([("p1", "Alice", []), ("p2", "Bob", [])], starting_life=START_LIFE, starting_hand=0)
    bear = _put(eng, _creature("Bear", 2, 2))
    bear._granted_keywords = {"trample_over_planeswalkers"}
    assert combat.has_trample_over_planeswalkers(bear) and not combat.has_trample(bear)


# -- unblocked attackers ----------------------------------------------------------------------------


def test_unblocked_variant_divides_between_the_planeswalker_and_its_controller():
    board = Board({"Thrasta": _variant(7)}, loyalty=3)
    pending = board.eng.state.pending_choice
    assert pending["kind"] == CHOICE_KIND
    recipients = board.recipients()
    assert recipients["Walker"]["minimum"] == 3 and recipients["Walker"]["loyalty"]
    assert recipients["Bob"]["controller"] and recipients["Bob"]["defender"]
    assert pending["default"] == {_key(board.walker): 3, "pp2": 4}
    board.eng.resolve_pending_choice([f"{_key(board.walker)}:4", "pp2:3"])
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 3


def test_unblocked_variant_may_not_pass_the_loyalty_floor():
    board = Board({"Thrasta": _variant(7)}, loyalty=3)
    with pytest.raises(ValueError, match="loyalty"):
        board.eng.resolve_pending_choice([f"{_key(board.walker)}:2", "pp2:5"])
    assert _life(board.eng) == START_LIFE and board.loyalty == 3  # nothing dealt
    assert board.eng.state.pending_choice["kind"] == CHOICE_KIND  # the player is asked again
    board.eng.resolve_pending_choice(AUTO_OPTION_ID)
    assert _life(board.eng) == START_LIFE - 4


def test_unblocked_variant_with_no_excess_has_nothing_to_divide():
    board = Board({"Thrasta": _variant(3)}, loyalty=3)
    assert board.eng.state.pending_choice is None  # exactly one legal division: all of it to the planeswalker
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE


def test_unblocked_variant_keeps_the_default_when_not_interactive():
    """Goldfish / bots: the automatic division is lethal to the planeswalker, the rest to its controller."""
    board = Board({"Thrasta": _variant(7)}, loyalty=3, ask=False)
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 4


def test_plain_unblocked_creature_still_hits_only_the_planeswalker():
    board = Board({"Bear": (7, "", [])}, loyalty=3)
    assert board.eng.state.pending_choice is None
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE


# -- blocked attackers ------------------------------------------------------------------------------


def test_blocked_variant_assigns_blockers_then_loyalty_then_the_controller():
    board = Board({"Thrasta": _variant(9)}, loyalty=3, blocks={"Wall": (0, 2, ["Thrasta"])})
    recipients = board.recipients()
    assert recipients["Wall"]["minimum"] == 2 and recipients["Walker"]["minimum"] == 3
    assert board.eng.state.pending_choice["default"] == {_key(board.blockers["Wall"]): 2, _key(board.walker): 3, "pp2": 4}
    with pytest.raises(ValueError, match="lethal"):  # the controller before the blocker has lethal damage
        board.eng.resolve_pending_choice([f"{_key(board.blockers['Wall'])}:1", f"{_key(board.walker)}:3", "pp2:5"])
    board.eng.resolve_pending_choice([f"{_key(board.blockers['Wall'])}:2", f"{_key(board.walker)}:4", "pp2:3"])
    assert board.blockers["Wall"] not in board.eng.state.battlefield
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 3


def test_blocked_variant_may_put_the_excess_on_the_planeswalker_or_a_blocker():
    board = Board({"Thrasta": _variant(9)}, loyalty=3, blocks={"Wall": (0, 2, ["Thrasta"])})
    board.eng.resolve_pending_choice([f"{_key(board.blockers['Wall'])}:3", f"{_key(board.walker)}:6"])
    assert _life(board.eng) == START_LIFE and board.walker not in board.eng.state.battlefield


def test_blocked_variant_still_needs_the_loyalty_before_any_goes_to_the_controller():
    board = Board({"Thrasta": _variant(5)}, loyalty=3, blocks={"Wall": (0, 2, ["Thrasta"])})
    with pytest.raises(ValueError, match="loyalty"):
        board.eng.resolve_pending_choice([f"{_key(board.blockers['Wall'])}:2", f"{_key(board.walker)}:2", "pp2:1"])
    board.eng.resolve_pending_choice([f"{_key(board.blockers['Wall'])}:2", f"{_key(board.walker)}:3"])  # the default
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE


def test_blocked_variant_default_is_legal_when_not_interactive():
    board = Board({"Thrasta": _variant(9)}, loyalty=3, blocks={"Wall": (0, 2, ["Thrasta"])}, ask=False)
    assert board.blockers["Wall"] not in board.eng.state.battlefield
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 4


def test_blocked_variant_whose_blockers_are_gone_divides_as_unblocked():
    """RULE 702.19d: blocked, but nothing blocks it when damage is assigned."""
    board = Board({"Thrasta": _variant(7)}, loyalty=3, blocks={"Wall": (0, 2, ["Thrasta"])}, blockers_gone=True)
    assert board.attackers["Thrasta"].is_blocked
    assert board.eng.state.pending_choice["default"] == {_key(board.walker): 3, "pp2": 4}
    board.eng.resolve_pending_choice(AUTO_OPTION_ID)
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 4


def test_blocked_plain_trampler_whose_blockers_are_gone_only_hits_the_planeswalker():
    board = Board({"Trampler": (7, "Trample", ["Trample"])}, loyalty=3, blocks={"Wall": (0, 2, ["Trampler"])},
                  blockers_gone=True, ask=False)
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE


def test_plain_trample_never_reaches_the_controller_of_the_planeswalker():
    """RULE 702.19b/f: the excess goes among the blockers and the planeswalker, never to the player."""
    board = Board({"Trampler": (9, "Trample", ["Trample"])}, loyalty=3, blocks={"Wall": (0, 2, ["Trampler"])})
    assert set(board.recipients()) == {"Wall", "Walker"}
    assert board.eng.state.pending_choice["default"] == {_key(board.blockers["Wall"]): 2, _key(board.walker): 7}
    board.eng.resolve_pending_choice(AUTO_OPTION_ID)
    assert _life(board.eng) == START_LIFE and board.walker not in board.eng.state.battlefield


def test_plain_trample_default_is_unchanged_when_not_interactive():
    board = Board({"Trampler": (9, "Trample", ["Trample"])}, loyalty=3, blocks={"Wall": (0, 2, ["Trampler"])}, ask=False)
    assert _life(board.eng) == START_LIFE and board.walker not in board.eng.state.battlefield


def test_variant_attacking_a_player_tramples_over_blockers_like_plain_trample():
    board = Board({"Thrasta": _variant(9)}, blocks={"Wall": (0, 2, ["Thrasta"])}, at_player=True)
    assert set(board.recipients()) == {"Wall", "Bob"}
    board.eng.resolve_pending_choice([f"{_key(board.blockers['Wall'])}:2", "pp2:7"])
    assert _life(board.eng) == START_LIFE - 7 and board.loyalty == 3


def test_plain_trample_attacking_a_player_is_unchanged():
    board = Board({"Trampler": (9, "Trample", ["Trample"])}, blocks={"Wall": (0, 2, ["Trampler"])}, at_player=True, ask=False)
    assert _life(board.eng) == START_LIFE - 7


# -- the planeswalker has left combat -----------------------------------------------------------------


def test_unblocked_variant_whose_planeswalker_left_combat_hits_the_defending_player():
    """RULE 702.19e: all its damage is assigned to the defending player; it does not become an attacker of the player."""
    board = Board({"Thrasta": _variant(7)}, walker_gone=True)
    assert board.eng.state.pending_choice is None
    assert _life(board.eng) == START_LIFE - 7
    assert board.attackers["Thrasta"].combat_defender["kind"] == "planeswalker"


def test_blocked_variant_whose_planeswalker_left_combat_assigns_the_defending_player_the_rest():
    board = Board({"Thrasta": _variant(9)}, blocks={"Wall": (0, 2, ["Thrasta"])}, walker_gone=True)
    assert set(board.recipients()) == {"Wall", "Bob"}
    board.eng.resolve_pending_choice(AUTO_OPTION_ID)
    assert _life(board.eng) == START_LIFE - 7 and board.blockers["Wall"] not in board.eng.state.battlefield


def test_plain_trample_whose_planeswalker_left_combat_assigns_the_player_nothing():
    """RULE 702.19f."""
    board = Board({"Trampler": (9, "Trample", ["Trample"])}, blocks={"Wall": (0, 2, ["Trampler"])}, walker_gone=True, ask=False)
    assert _life(board.eng) == START_LIFE
    board = Board({"Trampler": (9, "Trample", ["Trample"])}, walker_gone=True, ask=False)
    assert _life(board.eng) == START_LIFE


# -- the loyalty floor counts what other creatures assign the planeswalker ---------------------------------


def test_other_creatures_damage_counts_toward_the_loyalty_floor():
    """CR 702.19c example: a 1/1 and a 7/7 with the variant attack a planeswalker with 3 loyalty: 1 + 2 to it, 5 to the player."""
    board = Board({"Thrasta": _variant(7), "Pup": (1, "", [])}, loyalty=3)
    assert board.recipients()["Walker"]["minimum"] == 2  # Pup assigns 1
    assert board.eng.state.pending_choice["default"] == {_key(board.walker): 2, "pp2": 5}
    board.eng.resolve_pending_choice([f"{_key(board.walker)}:2", "pp2:5"])
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 5


def test_the_floor_met_by_others_alone_lets_the_variant_skip_the_planeswalker():
    board = Board({"Thrasta": _variant(4), "Ogre": (5, "", [])}, loyalty=3)
    assert board.recipients()["Walker"]["minimum"] == 0
    board.eng.resolve_pending_choice(["pp2:4"])
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 4


def test_a_variant_that_leaves_the_floor_to_a_short_creature_is_refused():
    board = Board({"Thrasta": _variant(7), "Pup": (1, "", [])}, loyalty=3)
    with pytest.raises(ValueError, match="loyalty"):
        board.eng.resolve_pending_choice([f"{_key(board.walker)}:1", "pp2:6"])  # 1 + 1 < 3
    assert _life(board.eng) == START_LIFE and board.loyalty == 3


@pytest.mark.parametrize("reverse", [False, True])
def test_two_variants_may_share_the_floor_in_either_question_order(reverse):
    board = Board({"A": _variant(4), "B": _variant(4)}, loyalty=3)
    queue = board.eng.state.combat_damage_division["queue"]
    assert {d["source_name"] for d in queue} == {"A", "B"}
    if reverse:
        queue.reverse()
        board.eng.state.pending_choice = None
        from mtg_analyzer.game import combat_damage_division as division
        division._ask(board.eng.rules, queue[0])
    answers = {"A": [f"{_key(board.walker)}:1", "pp2:3"], "B": [f"{_key(board.walker)}:2", "pp2:2"]}  # 1 + 2 = loyalty
    while board.eng.state.pending_choice:
        board.eng.resolve_pending_choice(answers[board.eng.state.pending_choice["creature_name"]])
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 5


@pytest.mark.parametrize("reverse", [False, True])
def test_two_variants_that_each_rely_on_the_other_alone_are_refused(reverse):
    board = Board({"A": _variant(4), "B": _variant(4)}, loyalty=3)
    queue = board.eng.state.combat_damage_division["queue"]
    if reverse:
        queue.reverse()
        board.eng.state.pending_choice = None
        from mtg_analyzer.game import combat_damage_division as division
        division._ask(board.eng.rules, queue[0])
    answer = [f"{_key(board.walker)}:1", "pp2:3"]
    board.eng.resolve_pending_choice(answer)
    with pytest.raises(ValueError, match="loyalty"):
        board.eng.resolve_pending_choice(answer)  # 1 + 1 < 3
    assert _life(board.eng) == START_LIFE and board.loyalty == 3
    assert len(board.eng.state.combat_damage_division["queue"]) == 2  # the player is back before they began
    while board.eng.state.pending_choice:
        board.eng.resolve_pending_choice(AUTO_OPTION_ID)
    assert board.walker not in board.eng.state.battlefield


def test_a_plain_trampler_on_the_planeswalker_counts_toward_the_floor():
    board = Board({"Thrasta": _variant(7), "Trampler": (2, "Trample", ["Trample"])}, loyalty=3)
    assert board.recipients()["Walker"]["minimum"] == 1
    board.eng.resolve_pending_choice([f"{_key(board.walker)}:1", "pp2:6"])
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 6


# -- deathtouch ----------------------------------------------------------------------------------------


def test_deathtouch_makes_one_damage_lethal_to_the_blocker_but_not_to_the_planeswalker():
    board = Board({"Toucher": (9, "Deathtouch\nTrample over planeswalkers", ["Deathtouch"])}, loyalty=3,
                  blocks={"Wall": (0, 5, ["Toucher"])})
    recipients = board.recipients()
    assert recipients["Wall"]["minimum"] == 1 and recipients["Walker"]["minimum"] == 3
    with pytest.raises(ValueError, match="loyalty"):
        board.eng.resolve_pending_choice([f"{_key(board.blockers['Wall'])}:1", f"{_key(board.walker)}:2", "pp2:6"])
    board.eng.resolve_pending_choice([f"{_key(board.blockers['Wall'])}:1", f"{_key(board.walker)}:3", "pp2:5"])
    assert board.blockers["Wall"] not in board.eng.state.battlefield  # deathtouch killed it
    assert board.walker not in board.eng.state.battlefield and _life(board.eng) == START_LIFE - 5


def test_another_attackers_deathtouch_damage_does_not_cover_the_loyalty():
    board = Board({"Thrasta": _variant(7), "Toucher": (1, "Deathtouch", ["Deathtouch"])}, loyalty=3)
    assert board.recipients()["Walker"]["minimum"] == 2  # 1 assigned, deathtouch irrelevant to loyalty
    with pytest.raises(ValueError, match="loyalty"):
        board.eng.resolve_pending_choice([f"{_key(board.walker)}:1", "pp2:6"])


# -- commander damage, triggers, clone and undo --------------------------------------------------------------


def test_commander_damage_and_damage_triggers_see_the_controller_as_the_recipient():
    text = VARIANT_TEXT + "\nWhenever ~ deals combat damage to a player, you gain 1 life."
    board = Board({"Thrasta": (7, text, [])}, loyalty=3)
    board.attackers["Thrasta"].is_commander = True
    board.eng.resolve_pending_choice([f"{_key(board.walker)}:3", "pp2:4"])
    bob = board.eng.state.player_by_id("p2")
    assert sum(entry["amount"] for entry in bob.commander_damage.values()) == 4  # the 4 to Bob, not the 3 to the walker
    assert board.eng.state.player_by_id("p1").life == START_LIFE + 1  # the trigger saw a player recipient


def test_all_damage_to_the_planeswalker_is_no_damage_to_a_player():
    text = VARIANT_TEXT + "\nWhenever ~ deals combat damage to a player, you gain 1 life."
    board = Board({"Thrasta": (3, text, [])}, loyalty=3)
    board.attackers["Thrasta"].is_commander = True
    assert board.eng.state.player_by_id("p1").life == START_LIFE
    assert not board.eng.state.player_by_id("p2").commander_damage


def test_pending_division_survives_a_clone_and_the_default_is_legal():
    board = Board({"Thrasta": _variant(9)}, loyalty=3, blocks={"Wall": (0, 2, ["Thrasta"])})
    with pytest.raises(ValueError):
        board.eng.resolve_pending_choice([f"{_key(board.blockers['Wall'])}:2", "pp2:7"])  # skips the loyalty
    clone = GameEngine(board.eng.state.clone())
    assert clone.state.pending_choice["kind"] == CHOICE_KIND and clone.state.combat_damage_division["queue"]
    recipients = {r["name"]: r for r in clone.state.pending_choice["recipients"]}
    assert recipients["Walker"]["loyalty"] and recipients["Bob"]["controller"]
    for engine in (board.eng, clone):
        engine.resolve_pending_choice(AUTO_OPTION_ID)
        assert engine.state.pending_choice is None
        assert engine.state.player_by_id("p2").life == START_LIFE - 4


def test_refusal_through_the_session_keeps_the_player_in_a_legal_state():
    from mtg_analyzer.services.game_session import MULTIPLAYER, GameSession

    board = Board({"Thrasta": _variant(7)}, loyalty=3)
    session = GameSession(board.eng, mode=MULTIPLAYER, require_setup=False)
    pending = session.engine.state.pending_choice
    try:
        session.apply_action({"type": "choose", "selection_id": pending["selection_id"],
                              "option_ids": [f"{_key(board.walker)}:1", "pp2:6"]}, actor_id="p1")
    except Exception:
        pass
    pending = session.engine.state.pending_choice
    assert pending is not None and pending["kind"] == CHOICE_KIND  # asked again, nothing dealt
    session.apply_action({"type": "choose", "option_id": AUTO_OPTION_ID}, actor_id="p1")
    assert session.engine.state.player_by_id("p2").life == START_LIFE - 4


def test_undo_restores_the_division_before_the_answer():
    from mtg_analyzer.services.game_session import MULTIPLAYER, GameSession

    board = Board({"Thrasta": _variant(7)}, loyalty=3)
    session = GameSession(board.eng, mode=MULTIPLAYER, require_setup=False)
    snapshot = session.engine.state.clone()
    pending = session.engine.state.pending_choice
    session.apply_action({"type": "choose", "option_id": AUTO_OPTION_ID}, actor_id="p1")
    assert session.engine.state.player_by_id("p2").life == START_LIFE - 4
    restored = GameEngine(snapshot)
    assert restored.state.player_by_id("p2").life == START_LIFE and restored.state.pending_choice["kind"] == CHOICE_KIND
    assert restored.state.pending_choice["default"] == pending["default"]
