"""BUG-105: the board answers the non-mana part of a keyword cost.

A bought-back cast is its own offer carrying the `buyback` flag, and its sacrifice is the player's pick; a morph that costs a
discard is one offer per card that can pay, and what the board sends is what the engine pays. Real cards on a real
`GameSession` in Chromium.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card
from test_par339_cast_cost_pickers import Board, pool, setup_game


def test_buyback_sacrifice_is_a_pick_and_the_cast_carries_the_flag():
    engine = setup_game()
    spell = card(engine, 'Constant Mists', zone=Zone.HAND)
    forest = card(engine, 'Forest')
    pool(engine, G=1, C=1)
    with Board(engine) as board:
        board.start_cast(spell)
        board.pick('Forest')
        sent = board.sent()
        assert sent['type'] == 'cast_spell' and sent['buyback'] is True
        assert board.wait_result()['ok'] is True
        assert board.obj(forest).zone == Zone.GRAVEYARD  # the sacrificed land
        assert board.obj(spell).buyback_paid


def test_morph_discard_is_offered_per_card_and_paid_when_turned_face_up():
    engine = setup_game()
    raiders = card(engine, 'Gathan Raiders')
    keep = card(engine, 'Forest', zone=Zone.HAND)
    pay = card(engine, 'Mountain', zone=Zone.HAND)
    engine.rules.turn_face_down(raiders, 'morph')
    with Board(engine) as board:
        board.page.evaluate('window.lastResult = null')
        board.page.locator(f'[data-card-menu][data-instance-id="{raiders.instance_id}"]').click(button='right')
        buttons = board.page.locator('.gf-card-menu:popover-open [data-action*="turn_face_up"]')
        assert buttons.count() == 2  # one per card that can pay
        labels = [buttons.nth(i).inner_text() for i in range(2)]
        assert any('Forest' in label for label in labels) and any('Mountain' in label for label in labels)
        buttons.filter(has_text='Mountain').click()
        result = board.wait_result()
        assert result['ok'] is True
        assert not board.obj(raiders).face_down
        assert board.obj(pay).zone == Zone.GRAVEYARD and board.obj(keep).zone == Zone.HAND
