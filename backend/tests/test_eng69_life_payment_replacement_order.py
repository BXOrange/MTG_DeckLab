"""ENG-69: a life payment is a life loss (RULE 119.4) and passes the replaceable LIFE_LOSS pre-event, so two applicable
replacements make the affected player order them (RULE 616.1e) in the middle of a cost payment. Real cards, real
paths: an opponent pays Arid Mesa's "Pay 1 life" / Gut Shot's Phyrexian mana on the Bloodletter controller's turn
(RULE 107.4f: a Phyrexian pip is paid with 2 life). The ticket's premise (the order "cannot be asked") did not hold:
`lose_life` already stashes a `GameState.replacement_continuation` and the payment finishes on resume."""
from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import activate, card, game, main_phase

STARTING_LIFE = 20
#: Two Bloodletters double an opponent's life loss twice (RULE 616.1f applies both).
TWO_DOUBLERS = 2 * 2
MESA_LIFE = 1
#: RULE 107.4f: one Phyrexian mana symbol is paid with 2 life.
PHYREXIAN_PIP_LIFE = 2


def _two_bloodletters(eng):
    card(eng, "Bloodletter of Aclazotz", "p1")
    card(eng, "Bloodletter of Aclazotz", "p1")


def _pending_order(eng, player="p2"):
    choice = eng.state.pending_choice
    assert choice is not None and choice["kind"] == "replacement_order" and choice["player_id"] == player
    assert len(choice["options"]) == 2
    return choice


def test_fetchland_life_payment_asks_the_paying_player_and_finishes_on_resume():
    eng = game()
    _two_bloodletters(eng)
    mesa = card(eng, "Arid Mesa", "p2")
    p2 = eng.state.player_by_id("p2")
    assert eng.state.active_player.id == "p1"  # RULE: Bloodletter only applies during its controller's turn
    activate(eng, mesa, player="p2")
    _pending_order(eng)
    assert p2.life == STARTING_LIFE  # the payment is suspended, not dropped
    eng.resolve_pending_choice("1")
    eng.resolve_until_stable()
    assert eng.state.pending_choice is None
    assert p2.life == STARTING_LIFE - MESA_LIFE * TWO_DOUBLERS
    assert mesa.zone == Zone.GRAVEYARD and not eng.state.stack


def test_phyrexian_mana_payment_asks_and_the_spell_still_resolves():
    eng = game()
    _two_bloodletters(eng)
    bears = card(eng, "Grizzly Bears", "p1")
    shot = card(eng, "Gut Shot", "p2", zone=Zone.HAND)
    p2 = eng.state.player_by_id("p2")
    main_phase(eng)
    eng.cast_spell(p2, shot, targets=[bears])
    _pending_order(eng)
    assert p2.life == STARTING_LIFE and shot.zone == Zone.STACK
    eng.resolve_pending_choice("0")
    eng.resolve_until_stable()
    assert p2.life == STARTING_LIFE - PHYREXIAN_PIP_LIFE * TWO_DOUBLERS
    assert shot.zone == Zone.GRAVEYARD


def test_choice_survives_clone_and_is_answerable_through_the_session():
    eng = game()
    _two_bloodletters(eng)
    mesa = card(eng, "Arid Mesa", "p2")
    activate(eng, mesa, player="p2")
    _pending_order(eng)
    session = GameSession(eng)
    restored = session.engine.state.clone()
    assert restored.pending_choice["kind"] == "replacement_order"
    assert restored.replacement_continuation is not None
    session.apply_action({"type": "choose", "option_id": "0"}, actor_id="p2")
    session.engine.resolve_until_stable()
    assert session.engine.state.pending_choice is None
    assert session.engine.state.player_by_id("p2").life == STARTING_LIFE - MESA_LIFE * TWO_DOUBLERS


def test_life_gain_order_is_observable_and_resumable():
    """LIFE_GAIN has the same shape and is order-sensitive for real cards: Angel of Vitality (+1) with Boon Reflection
    (x2) gives (g+1)*2 or g*2+1. No cost payment gains life, and `gain_life` already carries a resumable callback."""
    results = []
    for pick in ("0", "1"):
        eng = game()
        card(eng, "Angel of Vitality", "p1")
        card(eng, "Boon Reflection", "p1")
        p1 = eng.state.player_by_id("p1")
        eng.rules.gain_life(p1, 3)
        _pending_order(eng, "p1")
        eng.resolve_pending_choice(pick)
        assert eng.state.pending_choice is None
        results.append(p1.life - STARTING_LIFE)
    assert sorted(results) == [7, 8]
