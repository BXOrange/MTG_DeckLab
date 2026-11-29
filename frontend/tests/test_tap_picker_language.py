"""The tap-cost dropdown and direct activation use the board language."""
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest
from playwright.sync_api import sync_playwright

from test_collective_effort import ROOT, Handler
from mtg_analyzer.services.game_session import GameSession
from tests.support.deck_batch import card, filler, game, main_phase


@pytest.mark.parametrize(('lang', 'creature_label', 'permanent_label', 'cancel'), [
    ('en', 'Creature to tap', 'Permanent to tap', 'Cancel'),
    ('de', 'zu tappende Kreatur', 'zu tappende bleibende Karte', 'Abbrechen'),
])
def test_mana_tap_picker_labels(lang, creature_label, permanent_label, cancel):
    engine = game()
    main_phase(engine)
    druid = card(engine, 'Heritage Druid')
    rangers = card(engine, 'Birchlore Rangers')
    filler(engine, 'Elf helper', 'Creature — Elf', power=1, toughness=1)
    Handler.session = GameSession(engine, session_id='tap-picker-test', require_setup=False)
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(ROOT / 'frontend'))) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                page.route('**/tap-picker-test', lambda route: route.fulfill(
                    content_type='text/html',
                    body='<link rel="stylesheet" href="/src/styles/main.css"><main id="board"></main>',
                ))
                page.goto(f'http://127.0.0.1:{server.server_port}/tap-picker-test')
                page.evaluate('''async lang => {
                    const {setLang} = await import('/src/js/i18n.js');
                    setLang(lang);
                    const {createGameBoardView} = await import('/src/js/gameBoardView.js');
                    const board = createGameBoardView({allowRewind:false});
                    board.mount(document.getElementById('board'));
                    board.start('tap-picker-test', await (await fetch('/game-view')).json());
                }''', lang)
                for source, button, label in (
                    (druid, '[data-tap-choice-start]', creature_label),
                    (rangers, '[data-mana-choice-activate]', permanent_label),
                ):
                    page.locator(f'[data-card-menu][data-instance-id="{source.instance_id}"]').click(button='right')
                    page.locator(f'.gf-card-menu:popover-open {button}').click()
                    assert label in page.locator('.gf-target-modal h4').inner_text()
                    cancel_button = page.locator('[data-cast-target-cancel]')
                    assert cancel in cancel_button.inner_text()
                    cancel_button.click()
        finally:
            server.shutdown()
