"""PAR-339 batch 5: the "unless <player> pays" prompt reaches the payer, and only the payer, on a shared board."""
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
from mtg_analyzer.services.game_session import GameSession, MULTIPLAYER
from tests.support.deck_batch import activate, card, filler, game
from test_cross_player_attachments import QuietHandler


def _shared_board_with_portal_prompt():
    """Erratic Portal activated by p1 on p2's creature: p2 (not the activator) is asked to pay {1}."""
    engine = game()
    portal = card(engine, 'Erratic Portal')
    victim = filler(engine, 'Victim', player='p2', power=2, toughness=2)
    engine.state.player_by_id('p1').mana_pool.empty()
    engine.state.player_by_id('p2').mana_pool.empty()
    engine.state.player_by_id('p1').mana_pool.add('C', 1)
    engine.state.player_by_id('p2').mana_pool.add('C', 1)
    session = GameSession(engine, mode=MULTIPLAYER, require_setup=False)
    activate(engine, portal, targets=[victim])
    assert engine.state.pending_choice['kind'] == 'pay_cost_then' and engine.state.pending_choice['player_id'] == 'p2'
    return engine, session, victim


def _mount(page, view, server):
    page.route('**/unless-test', lambda route: route.fulfill(
        content_type='text/html', body='<link rel="stylesheet" href="/src/styles/main.css"><main id="board"></main>'))
    page.goto(f'http://127.0.0.1:{server.server_port}/unless-test')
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
    }''', view)


@pytest.fixture
def server():
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT / 'frontend')))
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_the_payer_sees_the_prompt_and_answers_it(server):
    engine, session, victim = _shared_board_with_portal_prompt()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1600, 'height': 1000})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))

        def apply_action(route):
            result = session.apply_action(route.request.post_data_json, actor_id='p2')
            route.fulfill(json={'ok': True, 'data': result})

        page.route('**/game-action', apply_action)
        _mount(page, session.view(perspective='p2'), server)
        options = page.locator('.gf-choice-options button')
        options.first.wait_for()
        labels = [text.strip() for text in options.all_inner_texts()]
        assert any('{1}' in label for label in labels) and len(labels) == 2, labels
        assert 'Erratic Portal' in page.locator('.gf-modal-source').inner_text()
        options.filter(has_text='{1}').click()
        page.wait_for_function('window.lastResult?.ok')
        sent = page.evaluate('sentActions[0]')
        assert (sent['type'], sent['option_id']) == ('choose', 'pay')
        assert victim.zone == Zone.BATTLEFIELD  # paid: it stays
        assert engine.state.player_by_id('p2').mana_pool.total() == 0
        assert errors == []
        browser.close()


def test_the_activator_sees_no_prompt_and_is_told_to_wait(server):
    engine, session, victim = _shared_board_with_portal_prompt()
    view = session.view(perspective='p1')
    assert view['pending_choice'] is None  # the choice is the payer's, so it is redacted for everyone else
    assert view['state'].get('waiting_on_choice')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1600, 'height': 1000})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        _mount(page, view, server)
        page.wait_for_timeout(300)
        assert page.locator('.gf-choice-options button').count() == 0
        assert page.locator('[data-pass-priority]').is_disabled()
        assert errors == []
        browser.close()


def test_an_any_player_prompt_names_the_effect_and_reaches_the_opponent(server):
    """Icy Prison: at its controller's upkeep the opponent, not the controller, is the one asked to pay {3}."""
    engine = game()
    prison = card(engine, 'Icy Prison')
    for pid in ('p1', 'p2'):
        engine.state.player_by_id(pid).mana_pool.empty()
    engine.state.player_by_id('p2').mana_pool.add('C', 3)
    session = GameSession(engine, mode=MULTIPLAYER, require_setup=False)
    from mtg_analyzer.models.game.events import EventType, GameEvent
    engine.state.fire_event(GameEvent(EventType.STEP_BEGIN, step='upkeep', phase='beginning'))
    engine.rules.put_triggers_on_stack()
    engine.rules.resolve_top_of_stack()
    assert engine.state.pending_choice['kind'] == 'all_decline_or' and engine.state.pending_choice['player_id'] == 'p2'
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1600, 'height': 1000})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))

        def apply_action(route):
            result = session.apply_action(route.request.post_data_json, actor_id='p2')
            route.fulfill(json={'ok': True, 'data': result})

        page.route('**/game-action', apply_action)
        _mount(page, session.view(perspective='p2'), server)
        options = page.locator('.gf-choice-options button')
        options.first.wait_for()
        assert 'Icy Prison' in page.locator('.gf-modal-source').inner_text()
        options.filter(has_text='{3}').click()
        page.wait_for_function('window.lastResult?.ok')
        assert prison.zone == Zone.BATTLEFIELD and engine.state.player_by_id('p2').mana_pool.total() == 0
        assert errors == []
        browser.close()
