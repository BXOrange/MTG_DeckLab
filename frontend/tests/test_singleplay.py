"""Browser regression for offline identity and global deck editing."""
import os
import sys
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect
from mtg_analyzer import config
from mtg_analyzer.api import dependencies
from mtg_analyzer.api.app import create_app
from mtg_analyzer.services.deck_database import DeckDatabase
from mtg_analyzer.services.lazy_card_loader import LoadCardsResult


class SingleplayTest(unittest.TestCase):
    def test_global_deck_workflow_without_player_data(self):
        with TemporaryDirectory() as directory, patch.object(config, 'SINGLEPLAY', True), patch.object(config, 'RUN_MODE', 'localdev'), patch.object(
            dependencies, 'PlayerAssetStore', side_effect=AssertionError('Opened player storage')
        ), DeckDatabase(Path(directory) / 'decks.db') as database:
            app = create_app()
            app.dependency_overrides[dependencies.get_deck_database] = lambda: database
            class Loader:
                def load_cards(self, names):
                    assert not names
                    return LoadCardsResult(cards={}, not_found=[])
            class Cards:
                def count(self):
                    return 0
            app.dependency_overrides[dependencies.get_lazy_card_loader] = Loader
            app.dependency_overrides[dependencies.get_card_database] = Cards
            with TestClient(app, base_url='http://localhost', client=('127.0.0.1', 50000)) as client:
                class Handler(SimpleHTTPRequestHandler):
                    def log_message(self, *args):
                        pass

                    def api(self):
                        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
                        response = client.request(self.command, self.path, content=body,
                                                  headers={'Content-Type': 'application/json'})
                        self.send_response(response.status_code)
                        self.send_header('Content-Type', response.headers.get('Content-Type', 'application/json'))
                        self.end_headers()
                        try:
                            self.wfile.write(response.content)
                        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                            pass  # The browser can cancel pending reads on reload.

                    def do_GET(self):
                        if self.path.startswith('/api/'):
                            self.api()
                        else:
                            super().do_GET()

                    def do_POST(self):
                        self.api()

                server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(ROOT / 'frontend')))
                Thread(target=server.serve_forever, daemon=True).start()
                try:
                    with sync_playwright() as playwright:
                        browser = playwright.chromium.launch(headless=True, channel=os.environ.get('MTG_TEST_BROWSER_CHANNEL') or None)
                        page = browser.new_page()
                        errors, requests = [], []
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        page.on('request', lambda request: requests.append(request.url))
                        origin = f'http://127.0.0.1:{server.server_port}'
                        page.context.add_cookies([{'name': 'mtg_player_name', 'value': 'Existing player', 'url': origin}])
                        page.goto(origin)
                        expect(page.get_by_text('Singleplay · Offline', exact=True)).to_be_visible()
                        expect(page.locator('[data-group="multiplayer"]')).to_be_hidden()
                        expect(page.locator('[data-tab="profile"]')).to_be_hidden()
                        self.assertEqual(page.evaluate("async () => (await import('/src/js/auth.js')).displayPlayerName()"), 'Offline')
                        page.locator('[data-group="deckManagement"] .nav-group-toggle').click()
                        page.locator('[data-tab="import"]').click()
                        expect(page.locator('#deck-sleeve-select')).to_be_hidden()
                        page.locator('#deck-name-input').fill('Offline global')
                        page.locator('#save-new-deck-btn').click()
                        expect(page.locator('#save-status')).to_have_class('server-status ok')
                        page.locator('#deck-name-input').fill('Offline edited')
                        page.locator('#update-deck-btn').click()
                        expect(page.locator('#save-status')).to_have_class('server-status ok')
                        page.locator('[data-tab="savedDecks"]').click()
                        expect(page.get_by_text('Offline edited', exact=True)).to_be_visible()
                        page.locator('[data-group="singleplayer"] .nav-group-toggle').click()
                        page.locator('[data-tab="goldfish"]').click()
                        expect(page.locator('#gf-deck-select option').filter(has_text='Offline edited')).to_have_count(1)
                        page.locator('[data-tab="solo"]').click()
                        expect(page.locator('#solo-deck-select option').filter(has_text='Offline edited')).to_have_count(1)
                        page.reload()
                        expect(page.get_by_text('Singleplay · Offline', exact=True)).to_be_visible()
                        self.assertEqual([deck.name for deck in database.list_global()], ['Offline edited'])
                        self.assertFalse(any('/api/me/' in url for url in requests))
                        self.assertFalse(any('/api/multiplayer/connect' in url or '/ws/lobby' in url for url in requests))
                        self.assertEqual(errors, [])
                        browser.close()
                finally:
                    server.shutdown()
                    server.server_close()


if __name__ == '__main__':
    unittest.main()
