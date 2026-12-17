"""MEC-187: a replicated spell whose cost taps a permanent asks for one tap per replication.

Exterminate! ("Replicate--Tap an untapped Dalek you control") paid twice makes the board ask for two distinct Daleks, and what
it sends is what the engine pays. Real cards on a real `GameSession` in Chromium.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import card, filler
from test_par339_cast_cost_pickers import Board, pool, setup_game


def test_replicate_twice_asks_for_two_daleks_and_taps_exactly_those():
    engine = setup_game()
    spell = card(engine, 'Exterminate!', zone=Zone.HAND)
    daleks = [filler(engine, 'Dalek', type_line='Creature — Dalek', power=1, toughness=1) for _ in range(3)]
    victim = card(engine, 'Grizzly Bears', player='p2')
    pool(engine, B=8, C=8)
    with Board(engine) as board:
        board.page.evaluate('window.lastResult = null')
        board.page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
        board.page.locator('.gf-card-menu:popover-open [data-replicate-input]').first.fill('2')
        board.page.locator('.gf-card-menu:popover-open [data-cast-target-start]').first.click()
        board.pick('Grizzly Bears')
        board.pick('Dalek', nth=0)
        board.pick('Dalek', nth=0)  # the first pick leaves the list: a Dalek cannot pay twice
        sent = board.sent()
        assert sent['replicate'] == [2] and len(sent['tap_choices']) == 2 and len(set(sent['tap_choices'])) == 2
        assert board.wait_result()['ok'] is True
        tapped = [board.obj(d).tapped for d in daleks]
        assert sorted(tapped) == [False, True, True]
