"""Browser regression checks for the Commander Brackets heuristic (beta update of Dec 14, 2026).
Run: backend/venv/bin/python frontend/tests/test_commander_brackets.py
Uses real ES modules; serves only local fixture data.
"""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import unittest

from playwright.sync_api import sync_playwright


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


# A minimal card record: deckAnalysis only reads these fields for bracket signals.
def card(name, oracle='', type_line='Sorcery', cmc=2, is_land=False):
    return {
        'name': name,
        'oracle_text': oracle,
        'type_line': type_line,
        'converted_mana_cost': cmc,
        'is_land': is_land,
        'color_identity': [],
        'mana_cost': '',
    }


class CommanderBracketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(root)))
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.page = self.browser.new_page()
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.route('**/bracket-test', lambda route: route.fulfill(
            content_type='text/html', body='<html><body><main id="test"></main></body></html>'))
        self.page.goto(self.base + '/bracket-test')

    def tearDown(self):
        self.page.close()
        self.assertEqual(self.errors, [])

    def suggest(self, cases):
        return self.page.evaluate('''async cases => {
          const {suggestBracket}=await import('/src/js/deckAnalysis.js');
          return cases.map(args=>suggestBracket(...args).minimumBracket);
        }''', cases)

    def test_game_changer_list_follows_december_2026_update(self):
        names = ['Griselbrand', 'Sylvan Primordial', 'Entomb', 'Demonic Consultation', 'Tainted Pact',
                 'Displacer Kitten', 'Mana Drain', 'Mox Opal', 'Mox Amber', 'Gemstone Caverns',
                 'Biorhythm', 'Coalition Victory', 'Consecrated Sphinx', 'Panoptic Mirror', 'Sol Ring']
        result = self.page.evaluate('''async names => {
          const {isGameChanger,isFastManaGameChanger}=await import('/src/js/deckAnalysis.js');
          return names.map(name=>[isGameChanger({name}), isFastManaGameChanger({name})]);
        }''', names)
        verdict = dict(zip(names, result))
        for added in names[:10]:
            self.assertTrue(verdict[added][0], added)
        for removed in names[10:]:
            self.assertFalse(verdict[removed][0], removed)
        self.assertEqual(verdict['Mox Opal'], [True, True])
        self.assertEqual(verdict['Mana Drain'], [True, False])

    def test_limits_per_bracket(self):
        # (game changers, of which fast mana, mass land denial, extra turns)
        cases = {
            'clean': ([0, 0, 0, 0], None),
            'one extra turn is fine': ([0, 0, 0, 1], None),
            'three game changers': ([3, 0, 0, 0], 3),
            'fast mana game changer': ([1, 1, 0, 0], 4),
            'six game changers': ([6, 3, 0, 0], 4),
            'seven game changers': ([7, 0, 0, 0], 5),
            'four fast mana game changers': ([4, 4, 0, 0], 5),
            'mass land denial': ([0, 0, 1, 0], 5),
            'two extra turns': ([0, 0, 0, 2], 4),
        }
        actual = self.suggest([args for args, _ in cases.values()])
        for (label, (_, expected)), value in zip(cases.items(), actual):
            self.assertEqual(value, expected, label)

    def test_any_verified_two_card_combo_means_bracket_4(self):
        # Two cheap-but-late pieces: before the update a combo castable only
        # after turn 6 meant Bracket 3; now any two-card combo means 4.
        cards = [card('Piece A', cmc=9), card('Piece B', cmc=9)]
        combo = {'combos': [{'uses': [{'name': 'Piece A', 'quantity': 1}, {'name': 'Piece B', 'quantity': 1}],
                             'produces': ['Infinite damage'], 'requirements': []}]}
        result = self.page.evaluate('''async ([cards, combo]) => {
          const {analyzeDeck}=await import('/src/js/deckAnalysis.js');
          const resolved=new Map(cards.map(c=>[c.name.toLowerCase(), {card:c}]));
          const lib=cards.map(c=>({name:c.name, qty:1}));
          const b=analyzeDeck([], lib, resolved, combo).bracketAnalysis;
          return {min:b.minimumBracket, impact:b.combos[0].bracketImpact, twoCard:b.comboTwoCardCount};
        }''', [cards, combo])
        self.assertEqual(result, {'min': 4, 'impact': 'bracket4', 'twoCard': 1})

    def test_fast_mana_commander_and_land_are_counted(self):
        cards = [card('Gemstone Caverns', type_line='Legendary Land', cmc=0, is_land=True),
                 card('Entomb', oracle='Search your library for a card and put that card into your graveyard.', cmc=1)]
        result = self.page.evaluate('''async cards => {
          const {analyzeDeck}=await import('/src/js/deckAnalysis.js');
          const resolved=new Map(cards.map(c=>[c.name.toLowerCase(), {card:c}]));
          const b=analyzeDeck([], cards.map(c=>({name:c.name, qty:1})), resolved).bracketAnalysis;
          return {gc:b.gameChangers.length, fast:b.fastManaGameChangers.map(c=>c.name), min:b.minimumBracket};
        }''', cards)
        self.assertEqual(result, {'gc': 2, 'fast': ['Gemstone Caverns'], 'min': 4})


if __name__ == '__main__':
    unittest.main()
