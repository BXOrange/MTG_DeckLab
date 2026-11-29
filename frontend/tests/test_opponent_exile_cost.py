"""VIS-25: board activations let the player pick the exiled card that pays."""
import sys
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from mtg_analyzer.models.game.game_object import Zone
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import RICH, card, filler, game
from test_cross_player_attachments import QuietHandler


@pytest.mark.parametrize('name', ['Cryptic Cruiser', 'Oracle of Dust', 'Void Attendant'])
def test_board_pays_with_the_selected_exiled_card(name):
    engine = game()
    source = card(engine, name)
    victim = filler(engine, 'Target creature', player='p2', power=2, toughness=2)
    hidden = filler(engine, 'Hidden identity', player='p2', zone=Zone.EXILE)
    hidden.face_down_in_exile = True
    selected = filler(engine, 'Selected payment', player='p2', zone=Zone.EXILE)
    own = filler(engine, 'Own exile', player='p1', zone=Zone.EXILE)
    engine.state.player_by_id('p1').mana_pool.add_many(RICH)
    session = GameSession(engine, mode='replay', require_setup=False)

    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT / 'frontend')))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.route('**/exile-cost-test', lambda route: route.fulfill(
                content_type='text/html', body='<link rel="stylesheet" href="/src/styles/main.css"><main id="board"></main>',
            ))

            def apply_action(route):
                result = session.apply_action(route.request.post_data_json, actor_id='p1')
                route.fulfill(json={'ok': True, 'data': result})

            page.route('**/game-action', apply_action)
            page.goto(f'http://127.0.0.1:{server.server_port}/exile-cost-test')
            page.evaluate('''async view => {
                const {createGameBoardView} = await import('/src/js/gameBoardView.js');
                window.sentActions = [];
                const board = createGameBoardView({allowRewind:false, transport:{sendAction:async action => {
                    sentActions.push(action);
                    const response = await fetch('/game-action', {method:'POST',
                        headers:{'Content-Type':'application/json'}, body:JSON.stringify(action)});
                    return window.lastResult = await response.json();
                }}});
                board.mount(document.getElementById('board'));
                board.start(view.session_id, view);
            }''', session.view(perspective='p1'))
            page.locator(f'[data-card-menu][data-instance-id="{source.instance_id}"]').click(button='right')
            page.locator('.gf-card-menu:popover-open [data-cast-target-start]').first.click()
            options = page.locator('[data-cast-target-pick]')
            if name == 'Cryptic Cruiser':
                options.filter(has_text='Target creature').click()
            assert options.count() == 2
            assert options.filter(has_text='Hidden identity').count() == 0
            assert options.filter(has_text='Own exile').count() == 0
            assert page.evaluate('sentActions.length') == 0
            options.filter(has_text='Selected payment').click()
            page.wait_for_function('window.lastResult?.ok')
            assert page.evaluate('sentActions[0].opponent_exile_choices') == [selected.instance_id]
            if name == 'Cryptic Cruiser':
                assert page.evaluate('sentActions[0].targets') == [{'instance_id': victim.instance_id}]
            assert selected in engine.state.player_by_id('p2').graveyard
            assert hidden.zone == own.zone == Zone.EXILE
            assert errors == []
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
