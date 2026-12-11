"""PAR-330: face-down piles exiled, shuffled, then manifested or put back on top (RULE 406.3, 701.20, 701.40).

Ghastly Conscription, Jeskai Infiltrator, Triumph of Saint Katherine on a real engine."""

from __future__ import annotations

from mtg_analyzer.models.game.game_object import Zone

from tests.support.deck_batch import attack, card, cast, filler, game, stack_library
from tests.test_par292_dynamic_search_qualities import _modeled


def test_cards_are_modeled():
    for name in ("Ghastly Conscription", "Jeskai Infiltrator", "Triumph of Saint Katherine"):
        assert _modeled(name), name


def test_ghastly_conscription_manifests_every_creature_card_of_the_targets_graveyard():
    eng = game()
    victim = eng.state.player_by_id("p2")
    for n in ("Bear", "Wolf"):
        filler(eng, n, player="p2", zone=Zone.GRAVEYARD, power=2, toughness=2)
    filler(eng, "Rock", type_line="Artifact", player="p2", zone=Zone.GRAVEYARD)
    cast(eng, card(eng, "Ghastly Conscription", zone=Zone.HAND), targets=[victim])
    manifested = [o for o in eng.state.battlefield if o.face_down]
    assert len(manifested) == 2 and all(o.controller_id == "p1" and o.owner_id == "p2" for o in manifested)
    assert all(o.power == 2 and o.toughness == 2 for o in manifested)
    assert [o.name for o in victim.graveyard] == ["Rock"]  # only creature cards left the graveyard
    assert not victim.exile  # nothing is left in the face-down pile


def test_ghastly_conscription_with_no_creature_cards_does_nothing():
    eng = game()
    victim = eng.state.player_by_id("p2")
    cast(eng, card(eng, "Ghastly Conscription", zone=Zone.HAND), targets=[victim])
    assert not [o for o in eng.state.battlefield if o.face_down]


def test_jeskai_infiltrator_manifests_itself_and_the_top_card():
    eng = game()
    jeskai = card(eng, "Jeskai Infiltrator")
    top = filler(eng, "Top", type_line="Sorcery", zone=Zone.LIBRARY)
    stack_library(eng, "p1", top)
    attack(eng, [jeskai], defender=eng.state.player_by_id("p2"))
    eng._step_combat_damage()
    eng.resolve_until_stable()
    face_down = [o for o in eng.state.battlefield if o.face_down]
    assert len(face_down) == 2 and {o.instance_id for o in face_down} >= {top.instance_id}
    assert all(o.controller_id == "p1" for o in face_down)


def test_triumph_of_saint_katherine_puts_itself_and_six_cards_back_on_top_shuffled():
    eng = game(library=12)
    triumph = card(eng, "Triumph of Saint Katherine", without=True)
    p1 = eng.state.player_by_id("p1")
    before = list(p1.library)
    eng.rules.destroy(triumph)
    eng.resolve_until_stable()
    assert triumph.zone == Zone.LIBRARY and triumph in p1.library[-7:]
    assert len(p1.library) == len(before) + 1
    assert p1.library[:-7] == before[:-6]  # the library under the pile is untouched
    assert set(p1.library[-7:]) == {triumph, *before[-6:]}
    assert not p1.exile and not p1.graveyard


def test_triumph_does_not_exile_a_source_that_already_left_the_graveyard():
    eng = game(library=12)
    triumph = card(eng, "Triumph of Saint Katherine", without=True)
    p1 = eng.state.player_by_id("p1")
    eng.rules.destroy(triumph)
    # the trigger is on the stack; the card leaves the graveyard before it resolves (RULE 400.7: a new object)
    p1.remove_from_zone(triumph, Zone.GRAVEYARD)
    triumph.zone = Zone.HAND
    p1.add_to_zone(triumph, Zone.HAND)
    library_before = list(p1.library)
    eng.resolve_until_stable()
    assert triumph.zone == Zone.HAND
    assert p1.library == library_before and not p1.exile  # all or nothing: nothing exiled, nothing reordered


# --- combat piles: Stand or Fall, Fight or Flight (RULE 508.1a, 509.1a, 700.3, 101.4) -------------------------------------

from tests.support.deck_batch import step  # noqa: E402


def _answer(eng, who, option):
    assert eng.state.pending_choice["player_id"] == who
    eng.resolve_pending_choice(option)


def test_combat_pile_cards_are_modeled():
    assert all(_modeled(n) for n in ("Stand or Fall", "Fight or Flight", "Whims of the Fates"))


def test_stand_or_fall_only_the_chosen_pile_may_block_and_late_creatures_may_not():
    eng = game()
    card(eng, "Stand or Fall")
    a, b, c = (filler(eng, n, player="p2", power=1, toughness=1) for n in "ABC")
    attacker = filler(eng, "Attacker", player="p1", power=1, toughness=1)
    step(eng, "begin_combat")
    _answer(eng, "p1", str(a.instance_id))  # the controller separates: pile one is {A}
    _answer(eng, "p1", "decline")
    assert eng.state.pending_choice["player_id"] == "p2"  # the defending player chooses the pile
    _answer(eng, "p2", "first")
    p2 = eng.state.player_by_id("p2")
    attack(eng, [attacker], defender=p2)
    assert eng.can_block(p2, a, attacker)
    assert not eng.can_block(p2, b, attacker) and not eng.can_block(p2, c, attacker)
    late = filler(eng, "Late", player="p2", power=1, toughness=1)
    assert not eng.can_block(p2, late, attacker)  # RULE 400.7: it was in no pile
    assert eng.can_block(eng.state.player_by_id("p2"), a, attacker)


def test_stand_or_fall_leaves_creatures_that_may_attack_alone():
    eng = game()
    card(eng, "Stand or Fall")
    a, b = (filler(eng, n, player="p2", power=1, toughness=1) for n in "AB")
    step(eng, "begin_combat")
    _answer(eng, "p1", str(a.instance_id))
    _answer(eng, "p1", "decline")
    _answer(eng, "p2", "second")
    attacker = filler(eng, "X", player="p1", power=1, toughness=1)
    p2 = eng.state.player_by_id("p2")
    attack(eng, [attacker], defender=p2)
    assert eng.can_block(p2, b, attacker) and not eng.can_block(p2, a, attacker)


def test_fight_or_flight_only_the_chosen_pile_may_attack_on_the_opponents_turn():
    eng = game()
    card(eng, "Fight or Flight")  # p1 controls it; the trigger fires on p2's turn
    a, b = (filler(eng, n, player="p2", power=1, toughness=1) for n in "AB")
    for o in (a, b):
        o.summoning_sick = False
    eng.state.active_player_index = 1  # p2's turn
    step(eng, "begin_combat", player="p2")
    _answer(eng, "p1", str(a.instance_id))  # the enchantment's controller separates
    _answer(eng, "p1", "decline")
    assert eng.state.pending_choice["player_id"] == "p2"
    _answer(eng, "p2", "first")
    p2 = eng.state.player_by_id("p2")
    assert eng._can_attack(p2, a) and not eng._can_attack(p2, b)


# --- Whims of the Fates: three piles, one picked at random (RULE 700.3, 706, 701.21) ------------------------------------


def _whims_outcome(seed):
    eng = game()
    eng.state.rng_seed = seed
    mine = [filler(eng, n, player="p1", power=1, toughness=1) for n in ("A", "B", "C", "D")]
    theirs = [filler(eng, n, player="p2", power=1, toughness=1) for n in ("W", "X", "Y")]
    cast(eng, card(eng, "Whims of the Fates", zone=Zone.HAND))
    # starting with you: p1 builds {A}, {B} and {C, D}; then p2 builds {W}, {X, Y} and nothing
    _answer(eng, "p1", str(mine[0].instance_id))
    _answer(eng, "p1", "decline")
    _answer(eng, "p1", str(mine[1].instance_id))
    _answer(eng, "p1", "decline")
    _answer(eng, "p2", str(theirs[0].instance_id))
    _answer(eng, "p2", "decline")
    _answer(eng, "p2", str(theirs[1].instance_id))
    _answer(eng, "p2", str(theirs[2].instance_id))
    assert eng.state.pending_choice is None
    gone = lambda objs: sorted(o.name for o in objs if o.zone != Zone.BATTLEFIELD)
    return gone(mine), gone(theirs)


def test_whims_sacrifices_exactly_one_whole_pile_per_player():
    mine_valid = [["A"], ["B"], ["C", "D"]]
    theirs_valid = [["W"], ["X", "Y"], []]  # the third pile is empty: a legal pile, nothing is sacrificed
    seen = set()
    for seed in range(12):
        mine, theirs = _whims_outcome(seed)
        assert mine in mine_valid and theirs in theirs_valid
        seen.add((tuple(mine), tuple(theirs)))
    assert len({m for m, _ in seen}) > 1  # the pile is picked at random, not fixed


def test_two_pile_limits_in_one_turn_intersect():
    """RULE 509.1a: each resolution is its own restriction, so a creature must be in the chosen pile of both."""
    eng = game()
    card(eng, "Stand or Fall")
    card(eng, "Stand or Fall")
    a, b = (filler(eng, n, player="p2", power=1, toughness=1) for n in "AB")
    attacker = filler(eng, "Attacker", player="p1", power=1, toughness=1)
    step(eng, "begin_combat")
    # first enchantment: pile {A} chosen; second: pile {B} chosen
    for chosen in ("first", "second"):
        _answer(eng, "p1", str(a.instance_id))
        _answer(eng, "p1", "decline")
        _answer(eng, "p2", chosen)
    p2 = eng.state.player_by_id("p2")
    attack(eng, [attacker], defender=p2)
    assert not eng.can_block(p2, a, attacker) and not eng.can_block(p2, b, attacker)
    assert len(eng.state.pile_combat_limits_this_turn[("block", "p2")]) == 2


def test_triumph_with_fewer_than_six_cards_in_library_does_nothing():
    eng = game(library=4)
    triumph = card(eng, "Triumph of Saint Katherine", without=True)
    p1 = eng.state.player_by_id("p1")
    before = list(p1.library)
    eng.rules.destroy(triumph)
    eng.resolve_until_stable()
    assert triumph.zone == Zone.GRAVEYARD and p1.library == before and not p1.exile
