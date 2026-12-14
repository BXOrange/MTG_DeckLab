"""MEC-184: a lasting watch on the token the ability just created (RULE 603.7c, 607.2a) -- Ugin, the Ineffable's +1
and the Mechtitan Core / Mechtitan pair that already did the same through the token's name."""
import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle.gate import parse_oracle
from tests.test_par290_restrictions import _engine, _named, _real


def _plus_one(eng, ugin):
    return next(i for i, a in enumerate(ugin.activated_abilities) if getattr(a.cost, "loyalty", None) == 1)


def _stock(eng, name, owner="p1"):
    """A distinct library card on top (the library's end is its top)."""
    card = Card(id=name, name=name, type_line="Sorcery", oracle_text="")
    obj = GameObject(card, owner_id=owner, zone=Zone.LIBRARY)
    eng.state.player_by_id(owner).library.append(obj)
    return obj


def _activate(eng, ugin):
    eng.activate_ability(eng.state.player_by_id("p1"), ugin, _plus_one(eng, ugin))
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()


def _spirits(eng):
    return [o for o in eng.state.battlefield if o.is_token and "Spirit" in o.card.type_line]


def _setup():
    eng = _engine()
    eng.state.current_step = "main1"
    eng.state.current_phase = "main1"
    ugin = _real(eng, "Ugin, the Ineffable")
    ugin.counters["loyalty"] = 4
    return eng, ugin


def _kill(eng, token, how):
    {"dies": eng.rules.destroy, "bounce": eng.rules.return_to_hand, "exile": eng.rules.exile}[how](token)
    eng.resolve_until_stable()


def test_ugin_binds_and_is_modeled():
    eng, ugin = _setup()
    assert _plus_one(eng, ugin) is not None


def test_plus_one_exiles_face_down_and_makes_a_spirit():
    eng, ugin = _setup()
    top = _stock(eng, "Top Card")
    _activate(eng, ugin)
    assert ugin.counters.get("loyalty") == 5
    assert top.zone == Zone.EXILE and top.face_down_in_exile
    assert len(_spirits(eng)) == 1


@pytest.mark.parametrize("how", ["dies", "bounce", "exile"])
def test_body_fires_once_when_the_token_leaves_and_returns_the_exiled_card(how):
    eng, ugin = _setup()
    top = _stock(eng, "Top Card")
    _activate(eng, ugin)
    (token,) = _spirits(eng)
    assert top not in eng.state.player_by_id("p1").hand
    _kill(eng, token, how)
    hand = eng.state.player_by_id("p1").hand
    assert hand.count(top) == 1
    assert top.zone == Zone.HAND
    assert not eng.state.turn_scoped_triggers


def test_an_exiled_card_that_already_left_exile_is_not_fetched():
    eng, ugin = _setup()
    top = _stock(eng, "Top Card")
    _activate(eng, ugin)
    (token,) = _spirits(eng)
    # RULE 400.7: the card left exile (here to its owner's graveyard), so it is a new object, not "the exiled card".
    eng.state.player_by_id("p1").exile.remove(top)
    eng.state.player_by_id("p1").graveyard.append(top)
    top.zone = Zone.GRAVEYARD
    top.zone_incarnation += 1
    _kill(eng, token, "dies")
    assert top not in eng.state.player_by_id("p1").hand
    assert top.zone == Zone.GRAVEYARD


def test_a_second_activation_has_its_own_independent_link():
    eng, ugin = _setup()
    first = _stock(eng, "First Card")
    _activate(eng, ugin)
    second = _stock(eng, "Second Card")
    ugin.activated_loyalty_this_turn = False  # RULE 606.3: a later turn's activation, same board
    _activate(eng, ugin)
    token_one, token_two = sorted(_spirits(eng), key=lambda o: o.instance_id)
    eng.rules.destroy(token_two)
    eng.resolve_until_stable()
    hand = eng.state.player_by_id("p1").hand
    assert second in hand and first not in hand
    eng.rules.destroy(token_one)
    eng.resolve_until_stable()
    assert first in hand and hand.count(second) == 1


def test_the_watch_survives_clone_and_undo_and_fires_once_afterwards():
    from mtg_analyzer.services.game_session import GameSession, MULTIPLAYER

    eng, ugin = _setup()
    top = _stock(eng, "Top Card")
    session = GameSession(eng, mode=MULTIPLAYER)
    _activate(eng, ugin)
    (token,) = _spirits(eng)
    copy = eng.state.clone()
    (entry,) = copy.turn_scoped_triggers
    assert entry.bound_object_id == token.instance_id and entry.bound_incarnation == token.zone_incarnation
    assert entry.once and entry.install_turn is None
    # What undo does: the restored state, not the original objects, must carry the link and fire it.
    session._restore(copy, 0)
    live = session.engine
    (twin,) = _spirits(live)
    live.rules.destroy(twin)
    live.resolve_until_stable()
    hand = live.state.player_by_id("p1").hand
    assert [c.name for c in hand] == ["Top Card"]
    assert not live.state.turn_scoped_triggers
    # The abandoned original line is unaffected by the restored one.
    assert top not in eng.state.player_by_id("p1").hand
