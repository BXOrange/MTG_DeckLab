"""The cast form sends the player's counter shares and rejects a bad total."""

import sys
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.services.game_session import GameSession
from test_cross_player_attachments import QuietHandler


def position():
    forest = Card(id='forest', name='Forest', type_line='Basic Land — Forest', is_land=True)
    engine = GameEngine.new_game([('p1', 'Human', [forest] * 10), ('p2', 'Other', [forest] * 10)], starting_hand=0)
    engine.begin_turn()
    engine.state.current_phase, engine.state.current_step = 'precombat_main', 'main1'
    card = Card(id='distribution', name='Counter Distribution', type_line='Sorcery', is_sorcery=True,
                mana_cost_string='{4}{G}', converted_mana_cost=5,
                oracle_text='Distribute four +1/+1 counters among any number of target creatures you control.')
    source = GameObject(card, 'p1', Zone.HAND)
    bind_from_catalogue(source)
    player = engine.state.player_by_id('p1')
    player.hand.append(source)
    player.mana_pool.add_many({'C': 4, 'G': 1})
    recipients = []
    for name in ['First', 'Second']:
        creature = GameObject(Card(id=name, name=name, type_line='Creature — Bear', is_creature=True,
                                   power=2, toughness=2), 'p1', Zone.BATTLEFIELD)
        engine.state.add_to_battlefield(creature)
        recipients.append(creature)
    return GameSession(engine, mode='replay', require_setup=False), source, recipients


def test_counter_allocation_form_executes_the_chosen_nonuniform_distribution():
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT / 'frontend')))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        session, source, recipients = position()
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.route('**/counter-test', lambda route: route.fulfill(content_type='text/html', body=(
                '<html><head><link rel="stylesheet" href="/src/styles/main.css"></head>'
                '<body><main id="board"></main></body></html>')))
            def action(route):
                result = session.apply_action(route.request.post_data_json, actor_id='p1')
                route.fulfill(json={'ok': True, 'data': result})
            page.route('**/game-action', action)
            page.goto(f'http://127.0.0.1:{server.server_port}/counter-test')
            page.evaluate('''async view => {
                const {createGameBoardView} = await import('/src/js/gameBoardView.js');
                window.actions = [];
                const board = createGameBoardView({allowRewind:false, transport:{sendAction:async action => {
                    actions.push(action);
                    const response = await fetch('/game-action', {method:'POST',
                        headers:{'Content-Type':'application/json'}, body:JSON.stringify(action)});
                    return window.lastResult = await response.json();
                }}});
                board.mount(document.getElementById('board')); board.start(view.session_id, view);
            }''', session.view(perspective='p1'))
            page.evaluate('''({source, target}) => {
                const slot = document.querySelector(`[data-card-menu][data-instance-id="${source}"]`);
                const dt = new DataTransfer();
                slot.querySelector('[data-draggable-card="true"]').dispatchEvent(new DragEvent('dragstart',
                    {bubbles:true, dataTransfer:dt}));
                document.querySelector(`[data-instance-id="${target}"]`)
                    .dispatchEvent(new DragEvent('drop', {bubbles:true, cancelable:true, dataTransfer:dt}));
            }''', {'source': source.instance_id, 'target': recipients[0].instance_id})
            page.wait_for_selector('.gf-target-modal, .gf-card-menu:popover-open')
            cast_button = page.locator('.gf-card-menu:popover-open [data-cast-target-start]')
            if cast_button.count():
                cast_button.click()
            for recipient in recipients[1:]:
                page.evaluate('''iid => [...document.querySelectorAll('[data-cast-target-pick]')]
                    .find(el => JSON.parse(el.dataset.castTargetPick).target?.instance_id === iid).click()''',
                              recipient.instance_id)
            page.evaluate('''() => [...document.querySelectorAll('[data-cast-target-pick]')]
                .find(el => JSON.parse(el.dataset.castTargetPick).target === null)?.click()''')
            page.wait_for_selector('[data-damage-confirm]')
            assert page.locator('.gf-target-modal h4').inner_text() == 'Distribute counters'
            fields = page.locator('[data-damage-requirement="0"]')
            assert fields.count() == 2
            page.locator('[data-damage-confirm]').click()
            assert page.locator('[data-damage-error]').inner_text()
            assert page.evaluate('actions.length') == 0
            fields.nth(0).fill('3')
            fields.nth(1).fill('1')
            page.locator('[data-damage-confirm]').click()
            page.wait_for_function('window.lastResult != null')
            assert page.evaluate('lastResult.ok')
            assert page.evaluate('actions[0].damage_divisions') == {'0': [3, 1]}
            session.engine.resolve_until_stable()
            assert [obj.counters for obj in recipients] == [{'+1/+1': 3}, {'+1/+1': 1}]
            assert errors == []
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
