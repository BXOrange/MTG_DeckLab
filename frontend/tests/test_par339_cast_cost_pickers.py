"""PAR-339 batch 3: the board asks for every additional cost of a cast instead of sending the cast at once.

Each card runs through the real board (Chromium) against a real `GameSession`: the player right-clicks the spell, the
cost pickers open after the targets, and what the board sends is what the session accepts. A cast with too few picks is
refused by the server; the error shows in the header and the board stays usable. Set `PAR339_SHOTS` to a directory to
keep one screenshot per picker.
"""
import os
import re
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
from mtg_analyzer.services.game_session import GameActionError, GameSession
from tests.support.deck_batch import card, filler, game
from test_cross_player_attachments import QuietHandler

SHOTS = os.environ.get('PAR339_SHOTS')
PAGE = ('<html><head><link rel="stylesheet" href="/src/styles/main.css"></head><body>'
        '<div id="header-message" hidden></div><main id="board"></main></body></html>')


def pool(engine, **mana):
    """Add exactly this mana to a fresh game's pool (the pool starts empty, and has no clear)."""
    player = engine.state.player_by_id('p1')
    for colour, amount in mana.items():
        player.mana_pool.add(colour, amount)


class Board:
    """One mounted board over a session; `sent` records every action the board posted."""

    def __init__(self, engine):
        self.engine = engine
        self.session = GameSession(engine, mode='replay', require_setup=False)

    def __enter__(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT / 'frontend')))
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=True)
        self.page = self.browser.new_page(viewport={'width': 1600, 'height': 1000})
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.route('**/par339', lambda route: route.fulfill(content_type='text/html', body=PAGE))

        def apply_action(route):
            try:
                result = self.session.apply_action(route.request.post_data_json, actor_id='p1')
                route.fulfill(json={'ok': True, 'data': result})
            except GameActionError as error:
                route.fulfill(json={'ok': False, 'status': 400, 'data': {'detail': str(error)}})

        self.page.route('**/game-action', apply_action)
        self.page.goto(f'http://127.0.0.1:{self.server.server_port}/par339')
        self.page.evaluate('''async view => {
            (await import('/src/js/i18n.js')).setLang('de');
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
        }''', self.session.view(perspective='p1'))
        return self

    def __exit__(self, *exc):
        self.browser.close()
        self.playwright.stop()
        self.server.shutdown()
        self.server.server_close()

    def start_cast(self, spell):
        self.page.evaluate('window.lastResult = null')
        self.page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
        self.page.locator('.gf-card-menu:popover-open [data-cast-target-start]').first.click()

    def pick(self, text, nth=0):
        """Click the candidate whose name is exactly `text` (a controller chip or counter suffix after it is ignored)."""
        pattern = re.compile(rf'^\S+ {re.escape(text)}')
        self.page.locator('[data-cast-target-pick]', has_text=pattern).nth(nth).click()

    def finish(self):
        self.page.locator('[data-cast-target-pick].gf-decline').click()

    def shot(self, name):
        if SHOTS:
            self.page.wait_for_timeout(300)  # let the modal finish painting
            Path(SHOTS).mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(Path(SHOTS) / f'{name}.png'))

    def sent(self, index=-1):
        return self.page.evaluate(f'sentActions.at({index})')

    def wait_result(self):
        self.page.wait_for_function('window.lastResult != null')
        return self.page.evaluate('lastResult')

    def obj(self, game_object):
        """The live object: a refused action restores a snapshot, so objects held from before are stale."""
        return self.session.engine.state.find_object(game_object.instance_id)

    def modal(self):
        return self.page.locator('.gf-target-modal')


def setup_game():
    engine = game()
    while engine.state.current_phase != 'precombat_main':
        engine.advance_step()
    return engine


def test_explosive_singularity_taps_any_number_and_a_short_pick_is_refused():
    engine = setup_game()
    spell = card(engine, 'Explosive Singularity', zone=Zone.HAND)
    bears = [filler(engine, name, power=2, toughness=2) for name in ('Alpha', 'Bravo', 'Charlie')]
    pool(engine, R=2, C=5)  # {8}{R}{R} less three: payable only when all three creatures are tapped
    with Board(engine) as board:
        board.start_cast(spell)
        board.pick('1')  # the target: any target, here the opponent
        assert board.modal().locator('.gf-modal-who').inner_text().strip() == '1 von 3'
        board.shot('explosive_singularity_picker')
        board.pick('Alpha')
        board.finish()  # one of three: the discount is too small, the server refuses
        result = board.wait_result()
        assert result['ok'] is False
        assert board.sent()['tap_choices'] == [bears[0].instance_id]
        assert board.page.locator('#header-message').inner_text().strip() != ''
        board.shot('explosive_singularity_refused')
        assert board.obj(spell).zone == Zone.HAND and not board.obj(bears[0]).tapped
        assert board.page.locator('.gf-target-modal').count() == 0  # the board is usable again
        board.start_cast(spell)
        board.pick('1')
        for bear in bears:
            board.pick(bear.name)
        assert board.wait_result()['ok'] is True
        assert sorted(board.sent()['tap_choices']) == sorted(b.instance_id for b in bears)
        assert all(board.obj(b).tapped for b in bears) and board.obj(spell).zone == Zone.STACK
        assert board.errors == []


def test_explosive_singularity_zero_picks_is_a_valid_announcement():
    engine = setup_game()
    spell = card(engine, 'Explosive Singularity', zone=Zone.HAND)
    filler(engine, 'Alpha', power=2, toughness=2)
    pool(engine, R=2, C=8)
    with Board(engine) as board:
        board.start_cast(spell)
        board.pick('1')
        board.finish()
        assert board.wait_result()['ok'] is True
        assert board.sent()['tap_choices'] == [] and board.obj(spell).zone == Zone.STACK
        assert board.errors == []


def test_march_of_wretched_sorrow_exiles_black_cards_from_the_hand():
    engine = setup_game()
    spell = card(engine, 'March of Wretched Sorrow', zone=Zone.HAND)
    black = [card(engine, 'Dark Ritual', zone=Zone.HAND) for _ in range(2)]
    white = card(engine, 'Savannah Lions', zone=Zone.HAND)
    victim = filler(engine, 'Victim', power=2, toughness=2, player='p2')
    pool(engine, B=1, C=1)  # X = 5: {5}{B} less {2} for each of the two exiled cards is {1}{B}; nothing else is funded
    with Board(engine) as board:
        page = board.page
        page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
        page.locator('.gf-card-menu:popover-open [data-x-input]').first.fill('5')
        page.locator('.gf-card-menu:popover-open [data-cast-target-start]').first.click()
        board.pick('Victim')
        assert page.locator('[data-cast-target-pick]', has_text='Savannah Lions').count() == 0  # only black cards
        board.shot('march_picker')
        board.pick('Dark Ritual')
        board.pick('Dark Ritual')
        result = board.wait_result()
        assert result['ok'] is True, (result, str(board.sent()))
        assert sorted(board.sent()['hand_card_choices']) == sorted(b.instance_id for b in black)
        assert all(board.obj(b).zone == Zone.EXILE for b in black) and board.obj(white).zone == Zone.HAND
        assert board.obj(spell).zone == Zone.STACK and board.errors == []
        assert engine.state.player_by_id('p1').mana_pool.total() == 0  # exactly the discounted price was paid


def test_hierophant_bio_titan_with_too_few_counters_is_refused_and_the_board_stays_usable():
    engine = setup_game()
    spell = card(engine, 'Hierophant Bio-Titan', zone=Zone.HAND)
    holder = filler(engine, 'Alpha', power=2, toughness=2)
    holder.counters['+1/+1'] = 3
    pool(engine, G=2, C=4)  # payable only when all three counters come off
    with Board(engine) as board:
        board.start_cast(spell)
        board.pick('Alpha')
        board.finish()  # one counter of three: {10}{G}{G} less {2} is far out of reach
        assert board.wait_result()['ok'] is False
        assert board.page.locator('#header-message').inner_text().strip() != ''
        assert board.obj(holder).counters['+1/+1'] == 3 and board.obj(spell).zone == Zone.HAND
        assert board.page.locator('.gf-target-modal').count() == 0
        board.shot('hierophant_refused')
        board.start_cast(spell)  # the same cast can be announced again
        for _ in range(3):
            board.pick('Alpha')
        assert board.wait_result()['ok'] is True and board.obj(spell).zone == Zone.STACK
        assert board.errors == []


def test_hierophant_bio_titan_removes_counters_one_pick_per_counter():
    engine = setup_game()
    spell = card(engine, 'Hierophant Bio-Titan', zone=Zone.HAND)
    first = filler(engine, 'Alpha', power=2, toughness=2)
    second = filler(engine, 'Bravo', power=2, toughness=2)
    first.counters['+1/+1'], second.counters['+1/+1'] = 2, 1
    pool(engine, G=2, C=4)  # {10}{G}{G} less three counters at {2} each
    with Board(engine) as board:
        board.start_cast(spell)
        modal = board.modal()
        assert '(2)' in modal.inner_text() and '(1)' in modal.inner_text()
        board.shot('hierophant_picker')
        board.pick('Alpha')
        assert '(1)' in modal.inner_text()  # the holder is offered once per remaining counter
        board.pick('Alpha')
        assert board.page.locator('[data-cast-target-pick]', has_text='Alpha').count() == 0
        board.pick('Bravo')
        assert board.wait_result()['ok'] is True
        assert sorted(board.sent()['counter_choices']) == sorted([first.instance_id] * 2 + [second.instance_id])
        assert board.obj(first).counters.get('+1/+1', 0) == 0 and board.obj(spell).zone == Zone.STACK
        assert board.errors == []


def test_hierophant_bio_titan_without_counters_asks_for_nothing():
    engine = setup_game()
    spell = card(engine, 'Hierophant Bio-Titan', zone=Zone.HAND)
    pool(engine, G=2, C=10)
    with Board(engine) as board:
        board.page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
        board.page.locator('.gf-card-menu:popover-open .gf-card-action').first.click()
        assert board.wait_result()['ok'] is True and board.obj(spell).zone == Zone.STACK


def test_caller_of_the_hunt_asks_for_a_creature_type_before_it_is_cast():
    engine = setup_game()
    spell = card(engine, 'Caller of the Hunt', zone=Zone.HAND)
    pool(engine, G=1, C=2)
    with Board(engine) as board:
        page = board.page
        page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
        page.locator('.gf-card-menu:popover-open .gf-card-action').first.click()
        assert page.evaluate('sentActions.length') == 0  # nothing is sent before the type is announced
        field = page.locator('[data-cast-chosen-type-input]')
        board.shot('caller_type_picker')
        field.fill('notatype')
        page.locator('[data-cast-chosen-type-form] button[type=submit]').click()
        assert page.locator('[data-cast-chosen-type-error]').inner_text().strip() != ''
        assert page.evaluate('sentActions.length') == 0
        field.fill('Bear')  # any case of a legal type
        page.locator('[data-cast-chosen-type-form] button[type=submit]').click()
        assert board.wait_result()['ok'] is True
        assert board.sent()['chosen_type'] == 'bear' and board.obj(spell).zone == Zone.STACK
        assert board.errors == []


def test_shared_discovery_taps_four_creatures():
    engine = setup_game()
    spell = card(engine, 'Shared Discovery', zone=Zone.HAND)
    bears = [filler(engine, name, power=2, toughness=2) for name in ('Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo')]
    pool(engine, U=1)
    with Board(engine) as board:
        board.start_cast(spell)
        assert board.modal().locator('.gf-modal-who').inner_text().strip() == '1 von 4'
        board.shot('shared_discovery_picker')
        for bear in bears[:4]:
            board.pick(bear.name)
        assert board.wait_result()['ok'] is True
        assert sorted(board.sent()['tap_choices']) == sorted(b.instance_id for b in bears[:4])
        assert not board.obj(bears[4]).tapped and board.errors == []


def test_processor_assault_puts_an_opponents_exiled_card_into_their_graveyard():
    engine = setup_game()
    spell = card(engine, 'Processor Assault', zone=Zone.HAND)
    victim = filler(engine, 'Victim', power=2, toughness=2, player='p2')
    exiled = filler(engine, 'Exiled card', player='p2', zone=Zone.EXILE)
    pool(engine, R=1, C=1)
    with Board(engine) as board:
        board.start_cast(spell)
        board.pick('Victim')
        board.shot('processor_assault_picker')
        board.pick('Exiled card')
        assert board.wait_result()['ok'] is True
        assert board.sent()['opponent_exile_choices'] == [exiled.instance_id]
        assert board.obj(exiled).zone == Zone.GRAVEYARD and board.obj(spell).zone == Zone.STACK
        assert board.errors == [] and board.obj(victim).zone == Zone.BATTLEFIELD


def test_necrotic_fumes_exiles_a_creature_you_control():
    engine = setup_game()
    spell = card(engine, 'Necrotic Fumes', zone=Zone.HAND)
    mine = filler(engine, 'Alpha', power=2, toughness=2)
    other = filler(engine, 'Bravo', power=2, toughness=2)
    victim = filler(engine, 'Victim', power=2, toughness=2, player='p2')
    pool(engine, B=2, C=1)
    with Board(engine) as board:
        board.start_cast(spell)
        board.pick('Victim')
        board.shot('necrotic_fumes_picker')
        board.pick('Alpha')
        assert board.wait_result()['ok'] is True
        assert board.sent()['sacrifice_choices'] == [mine.instance_id]
        assert board.obj(mine).zone == Zone.EXILE and board.obj(other).zone == Zone.BATTLEFIELD
        assert board.obj(spell).zone == Zone.STACK and board.errors == [] and victim.instance_id


def test_magmatic_insight_discards_the_chosen_land():
    engine = setup_game()
    spell = card(engine, 'Magmatic Insight', zone=Zone.HAND)
    land_a = card(engine, 'Mountain', zone=Zone.HAND)
    land_b = card(engine, 'Forest', zone=Zone.HAND)
    pool(engine, R=1)
    with Board(engine) as board:
        board.page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
        board.page.locator('.gf-card-menu:popover-open [data-discard-choice-start], .gf-card-menu:popover-open [data-cast-target-start]').first.click()
        board.shot('magmatic_insight_picker')
        board.pick('Forest')
        assert board.wait_result()['ok'] is True
        assert board.sent()['discard_choices'] == [land_b.instance_id]
        assert board.obj(land_b).zone == Zone.GRAVEYARD and board.obj(land_a).zone == Zone.HAND
        assert board.errors == []


def drought_board():
    engine = setup_game()
    card(engine, 'Drought')
    swamps = [card(engine, 'Swamp') for _ in range(3)]
    for swamp in swamps:
        swamp.tapped = True  # a tapped land never auto-pays, so the pool is the only mana
    return engine, swamps


def test_drought_asks_which_swamp_pays_a_spells_extra_cost():
    engine, swamps = drought_board()
    spell = card(engine, 'Doom Blade', zone=Zone.HAND)
    victim = filler(engine, 'Victim', power=2, toughness=2, player='p2')
    pool(engine, B=1, C=1)
    with Board(engine) as board:
        board.start_cast(spell)
        board.pick('Victim')
        board.shot('drought_spell_picker')
        board.pick('Swamp', nth=1)
        assert board.wait_result()['ok'] is True
        assert board.sent()['sacrifice_choices'] == [swamps[1].instance_id]
        assert [board.obj(s).zone for s in swamps] == [Zone.BATTLEFIELD, Zone.GRAVEYARD, Zone.BATTLEFIELD]
        assert board.obj(spell).zone == Zone.STACK and board.errors == [] and victim.instance_id


def test_drought_asks_for_two_swamps_for_two_black_symbols():
    engine, swamps = drought_board()
    spell = card(engine, 'Vampire Nighthawk', zone=Zone.HAND)
    pool(engine, B=2, C=1)
    with Board(engine) as board:
        board.start_cast(spell)
        board.shot('drought_two_swamps_picker')
        board.pick('Swamp', nth=0)
        board.pick('Swamp', nth=0)  # the first pick leaves the list
        assert board.wait_result()['ok'] is True
        assert len(board.sent()['sacrifice_choices']) == 2
        assert sum(board.obj(s).zone == Zone.GRAVEYARD for s in swamps) == 2
        assert board.obj(spell).zone == Zone.STACK and board.errors == []


def test_drought_asks_for_a_swamp_for_every_black_symbol_of_an_activated_ability():
    engine, swamps = drought_board()
    knight = card(engine, 'Knight of Stromgald')
    pool(engine, B=2)
    with Board(engine) as board:
        page = board.page
        page.locator(f'[data-card-menu][data-instance-id="{knight.instance_id}"]').click(button='right')
        page.locator('.gf-card-menu:popover-open [data-sacrifice-choice-start]').nth(1).click()  # the {B}{B} ability
        board.shot('drought_ability_picker')
        board.pick('Swamp', nth=0)
        board.pick('Swamp', nth=0)
        assert board.wait_result()['ok'] is True
        assert len(board.sent()['tap_choices']) == 2
        assert sum(board.obj(s).zone == Zone.GRAVEYARD for s in swamps) == 2 and board.errors == []
