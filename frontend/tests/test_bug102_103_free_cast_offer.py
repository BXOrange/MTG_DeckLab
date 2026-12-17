"""BUG-102 / BUG-103: the board offers a free cast opened by cascade or discover like any other cast.

The hit sits in exile under a `play_during_resolution` choice. The board must show the choice's prompt, let the player pick
what pays an additional cost ("sacrifice a creature") before the cast is sent, and word the decline of a discover as taking
the card into the hand. Runs in Chromium against a real `GameSession`.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, filler
from test_par339_cast_cost_pickers import Board, pool, setup_game


class JsonBoard(Board):
    """`Board` mounting the view as the HTTP API sends it (JSON: a choice's integer-keyed maps become string keys)."""

    def __init__(self, engine):
        super().__init__(engine)
        view = self.session.view
        self.session.view = lambda *args, **kwargs: json.loads(json.dumps(view(*args, **kwargs), default=str))


def _discover_into_village_rites():
    engine = setup_game()
    keep = filler(engine, 'Keep', power=2, toughness=2)
    pay = filler(engine, 'Pay', power=1, toughness=1)
    rites = card(engine, 'Village Rites', zone=Zone.LIBRARY)
    p1 = engine.state.player_by_id('p1')
    p1.library.remove(rites)
    p1.library.append(rites)
    engine.rules._request_discover(p1, 3)
    return engine, rites, keep, pay


def test_discover_offer_shows_its_prompt_the_hand_option_and_the_sacrifice_picker():
    engine, rites, keep, pay = _discover_into_village_rites()
    pool(engine, C=1)
    with JsonBoard(engine) as board:
        text = board.page.locator('#board').inner_text()
        assert 'Discover' in text  # the choice's own prompt
        assert 'Auf die Hand nehmen' in text  # declining a discover takes the card
        board.page.evaluate('window.lastResult = null')
        board.page.locator('.gf-choice-options [data-cast-target-start]').click()
        board.pick('Pay')  # the sacrifice is the caster's pick; one pick of one completes the cost
        result = board.wait_result()
        assert result['ok'] is True
        assert board.obj(pay).zone == Zone.GRAVEYARD and board.obj(keep).zone == Zone.BATTLEFIELD
        assert board.obj(rites).zone == Zone.STACK


def test_declining_the_discover_offer_takes_the_card_into_the_hand():
    engine, rites, keep, pay = _discover_into_village_rites()
    with JsonBoard(engine) as board:
        board.page.evaluate('window.lastResult = null')
        board.page.locator('.gf-choice-options [data-action*="decline"]').click()
        assert board.wait_result()['ok'] is True
        assert board.obj(rites).zone == Zone.HAND and board.obj(pay).zone == Zone.BATTLEFIELD
