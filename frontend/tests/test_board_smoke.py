"""Smoke tests for the shared game board against a real engine session.

They pin the user-visible flows (play a land, advance the step, declare an
attacker) so refactors of `gameBoardView.js` have a behavioural safety net.
Cast targeting is covered by test_modal_drag.py.
"""
import sys
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from playwright.sync_api import sync_playwright
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.services.game_session import GameSession
from test_cross_player_attachments import QuietHandler

SHOTS = Path('/private/tmp/claude-501/s/865479456004/scratchpad/mec186')
SHOTS.mkdir(parents=True, exist_ok=True)
BOARD_PAGE = ('<html><head><link rel="stylesheet" href="/src/styles/main.css"></head>'
              '<body><main id="board"></main></body></html>')


def position(step='main1'):
    """P1 on their own turn with a Forest in hand and a Bear that may attack."""
    forest = Card(id='forest', name='Forest', type_line='Basic Land — Forest', is_land=True)
    engine = GameEngine.new_game([('p1', 'Human', [forest] * 10), ('p2', 'Bot', [forest] * 10)], starting_hand=0)
    engine.begin_turn()
    engine.state.current_phase = 'precombat_main' if step == 'main1' else 'combat'
    engine.state.current_step = step
    land = GameObject(forest, owner_id='p1', zone=Zone.HAND)
    engine.state.player_by_id('p1').hand.append(land)
    bear = GameObject(Card(id='bear', name='Test Bear', type_line='Creature — Bear', is_creature=True,
                           power=2, toughness=2), owner_id='p1', zone=Zone.BATTLEFIELD)
    engine.state.add_to_battlefield(bear)
    bear.summoning_sick = False
    return GameSession(engine, mode='replay', require_setup=False), land, bear


class BoardSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT / 'frontend')))
        Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def open_board(self, session):
        """Mount the board on `session`; actions go through the real engine and are recorded in `window.actions`."""
        page = self.browser.new_page(viewport={'width': 1600, 'height': 1000})
        self.addCleanup(page.close)
        self.errors = []
        page.on('pageerror', lambda error: self.errors.append(str(error)))
        page.route('**/smoke-test', lambda route: route.fulfill(content_type='text/html', body=BOARD_PAGE))

        def action(route):
            result = session.apply_action(route.request.post_data_json, actor_id='p1')
            route.fulfill(json={'ok': True, 'data': result})
        page.route('**/game-action', action)
        page.goto(f'http://127.0.0.1:{self.server.server_port}/smoke-test')
        page.evaluate('''async view => {
            const {createGameBoardView} = await import('/src/js/gameBoardView.js');
            window.actions = [];
            const board = createGameBoardView({allowRewind: false, transport: {sendAction: async action => {
                actions.push(action);
                const response = await fetch('/game-action', {method: 'POST',
                    headers: {'Content-Type': 'application/json'}, body: JSON.stringify(action)});
                return window.lastResult = await response.json();
            }}});
            board.mount(document.getElementById('board'));
            board.start(view.session_id, view);
        }''', session.view(perspective='p1'))
        return page

    @staticmethod
    def click_action(page, action_type):
        """Click the rendered button whose `data-action` has this type (menu buttons live in popovers)."""
        page.evaluate('''type => [...document.querySelectorAll('[data-action]')]
            .find(el => JSON.parse(el.dataset.action).type === type).click()''', action_type)

    def test_playing_a_land_moves_it_to_the_battlefield(self):
        session, land, _ = position()
        page = self.open_board(session)
        self.click_action(page, 'play_land')
        page.wait_for_function('window.lastResult != null')
        self.assertEqual(page.evaluate('actions'), [{'type': 'play_land', 'instance_id': land.instance_id, 'name': 'Forest'}])
        player = session.engine.state.player_by_id('p1')
        self.assertEqual([o.name for o in player.hand], [])
        self.assertIn('Forest', [o.name for o in session.engine.state.battlefield])
        # The repaint no longer offers the land from hand.
        page.wait_for_function('!document.querySelector(\'[data-action*="play_land"]\')')
        self.assertEqual(self.errors, [])

    def test_advance_step_button_sends_advance_step(self):
        session, _, _ = position()
        page = self.open_board(session)
        page.locator('#gf-advance').click()
        page.wait_for_function('window.lastResult != null')
        self.assertEqual(page.evaluate('actions'), [{'type': 'advance_step'}])
        self.assertEqual(self.errors, [])

    def test_attacker_is_drafted_then_declared_on_confirm(self):
        session, _, bear = position('declare_attackers')
        page = self.open_board(session)
        self.click_action(page, 'declare_attackers')
        # Choosing an attacker only drafts it: nothing is sent until the player confirms.
        page.locator('[data-attack-confirm]').wait_for()
        self.assertEqual(page.evaluate('actions'), [])
        page.locator('[data-attack-confirm]').click()
        page.wait_for_function('window.actions.length > 0')
        sent = page.evaluate('actions')
        self.assertEqual([a['type'] for a in sent], ['declare_attackers'])
        self.assertEqual([d['instance_id'] for d in sent[0]['declarations']], [bear.instance_id])
        self.assertEqual(sent[0]['declarations'][0]['defender']['id'], 'p2')
        self.assertEqual(self.errors, [])

    def test_plot_button_exiles_the_hand_card(self):
        session, _, _ = position()
        player = session.engine.state.active_player
        card = Card(id='plot', name='Plot Creature', is_creature=True, type_line='Creature — Human',
                    power=2, toughness=2, oracle_text='Plot {G}', keywords=['Plot'])
        obj = GameObject(card, owner_id=player.id, zone=Zone.HAND)
        bind_from_catalogue(obj)
        player.hand.append(obj)
        player.mana_pool.add('G', 1)
        page = self.open_board(session)
        self.click_action(page, 'plot')
        page.wait_for_function('window.lastResult != null')
        self.assertTrue(obj.plotted_card)
        self.assertIn(obj, player.exile)
        self.assertEqual(self.errors, [])

    def test_enlist_is_selected_with_the_attack_declaration(self):
        session, _, helper = position('declare_attackers')
        card = Card(id='enlist', name='Enlisting Creature', is_creature=True, type_line='Creature — Human',
                    power=2, toughness=2, oracle_text='Enlist', keywords=['Enlist'])
        attacker = GameObject(card, owner_id='p1', zone=Zone.BATTLEFIELD)
        bind_from_catalogue(attacker)
        session.engine.state.add_to_battlefield(attacker)
        attacker.summoning_sick = False
        page = self.open_board(session)
        page.evaluate('''() => [...document.querySelectorAll('[data-action]')]
            .find(el => JSON.parse(el.dataset.action).name === "Enlisting Creature"
                && JSON.parse(el.dataset.action).type === "declare_attackers").click()''')
        page.locator('[data-enlist-attacker]').select_option(str(helper.instance_id))
        page.locator('[data-attack-confirm]').click()
        page.wait_for_function('window.lastResult != null')
        self.assertEqual(page.evaluate('actions')[0]['declarations'][0]['enlist_ids'], [helper.instance_id])
        self.assertTrue(helper.tapped)
        self.assertFalse(helper.attacking)
        self.assertEqual(self.errors, [])

    def open_recording_board(self, view):
        """Mount the board on a hand-built `view`; actions are only recorded, never answered."""
        page = self.browser.new_page(viewport={'width': 1600, 'height': 1000})
        self.addCleanup(page.close)
        self.errors = []
        page.on('pageerror', lambda error: self.errors.append(str(error)))
        page.route('**/smoke-test', lambda route: route.fulfill(content_type='text/html', body=BOARD_PAGE))
        page.goto(f'http://127.0.0.1:{self.server.server_port}/smoke-test')
        page.evaluate('''async view => {
            const {createGameBoardView} = await import('/src/js/gameBoardView.js');
            window.actions = [];
            const board = createGameBoardView({allowRewind: false, transport: {sendAction: action => {
                actions.push(action);
                return new Promise(() => {});
            }}});
            board.mount(document.getElementById('board'));
            board.start(view.session_id, view);
        }''', view)
        return page

    def test_block_assignment_is_drafted_then_declared_on_confirm(self):
        session, _, bear = position()
        engine = session.engine
        attacker = GameObject(Card(id='wolf', name='Test Wolf', type_line='Creature — Wolf', is_creature=True,
                                   power=3, toughness=3), owner_id='p2', zone=Zone.BATTLEFIELD)
        engine.state.add_to_battlefield(attacker)
        view = session.view(perspective='p1')
        view['legal_actions'] = [{'type': 'declare_blockers', 'instance_id': bear.instance_id, 'name': bear.name,
                                  'legal_attackers': [{'instance_id': attacker.instance_id, 'name': attacker.name}]}]
        page = self.open_recording_board(view)
        confirm = page.locator('#gf-submit-blocks')
        before = confirm.inner_text()
        page.select_option(f'[data-block-blocker="{bear.instance_id}"]', str(attacker.instance_id))
        # Picking a blocker only updates the draft (and the confirm label); nothing is sent yet.
        self.assertNotEqual(page.locator('#gf-submit-blocks').inner_text(), before)
        self.assertEqual(page.evaluate('actions'), [])
        page.locator('#gf-submit-blocks').click()
        page.wait_for_function('window.actions.length > 0')
        sent = page.evaluate('actions')[0]
        self.assertEqual(sent['type'], 'declare_blockers')
        self.assertEqual(sent['assignments'], [{'blocker': bear.instance_id, 'attacker': attacker.instance_id}])
        self.assertEqual(self.errors, [])

    def chooser_position(self):
        """MEC-182: three players, p1 attacks p2 and p3 and chooses both defenders' blocks (the Odric / Invasion Plans shape)."""
        forest = Card(id='forest', name='Forest', type_line='Basic Land — Forest', is_land=True)
        engine = GameEngine.new_game([(f'p{n}', f'Seat{n}', [forest] * 10) for n in (1, 2, 3)], starting_hand=0)
        engine.begin_turn()

        def creature(name, owner):
            obj = GameObject(Card(id=name, name=name, type_line='Creature — Bear', is_creature=True, power=2, toughness=2),
                             owner_id=owner, zone=Zone.BATTLEFIELD)
            engine.state.add_to_battlefield(obj)
            obj.summoning_sick = False
            return obj
        raiders = {'p2': creature('Raider A', 'p1'), 'p3': creature('Raider B', 'p1')}
        walls = {'p2': creature('Wall Two', 'p2'), 'p3': creature('Wall Three', 'p3')}
        engine.state.current_phase, engine.state.current_step = 'combat', 'declare_attackers'
        engine.declare_attackers(engine.state.active_player, [
            {'attacker': raiders[d], 'defender': engine.state.player_by_id(d)} for d in raiders])
        engine.state.current_step = 'declare_blockers'
        engine.state.block_choosers_this_turn.update({'p2': 'p1', 'p3': 'p1'})
        engine.recompute_continuous_effects()
        session = GameSession(engine, mode='multiplayer', require_setup=False)
        session._setup_pending = set()
        return session, raiders, walls

    def test_chooser_declares_one_block_per_defender(self):
        session, raiders, walls = self.chooser_position()
        page = self.open_board(session)
        sections = page.locator('.gf-block-panel')
        self.assertEqual(sections.count(), 2)
        self.assertIn('Seat2', sections.nth(0).locator('h4').inner_text())
        self.assertIn('Seat3', sections.nth(1).locator('h4').inner_text())
        # The two defenders' drafts do not collide: each section holds only its own creatures.
        self.assertEqual(sections.nth(0).locator('[data-block-blocker]').count(), 1)
        page.select_option(f'[data-block-blocker="{walls["p2"].instance_id}"]', str(raiders['p2'].instance_id))
        page.select_option(f'[data-block-blocker="{walls["p3"].instance_id}"]', str(raiders['p3'].instance_id))
        page.locator('[data-submit-blocks="p2"]').click()
        page.wait_for_function('window.lastResult != null')
        sent = page.evaluate('actions')
        self.assertEqual(sent, [{'type': 'declare_blockers', 'player_id': 'p2', 'pay_block_tax': True,
                                 'assignments': [{'blocker': walls['p2'].instance_id, 'attacker': raiders['p2'].instance_id}]}])
        # Seat2's section is gone; Seat3's stays, with its pick preserved across the repaint.
        page.wait_for_function('document.querySelectorAll(".gf-block-panel").length === 1')
        self.assertEqual(page.locator(f'[data-block-blocker="{walls["p3"].instance_id}"]').input_value(),
                         str(raiders['p3'].instance_id))
        page.evaluate('window.lastResult = null')
        page.locator('[data-submit-blocks="p3"]').click()
        page.wait_for_function('window.lastResult != null')
        self.assertEqual(page.evaluate('actions')[1]['player_id'], 'p3')
        self.assertEqual(page.locator('.gf-block-panel').count(), 0)
        state = session.engine.state
        self.assertEqual(state.find_object(walls['p2'].instance_id).blocking, raiders['p2'].instance_id)
        self.assertEqual(state.find_object(walls['p3'].instance_id).blocking, raiders['p3'].instance_id)
        self.assertEqual(self.errors, [])

    def test_chooser_who_is_the_attacker_gets_a_named_section_and_hint(self):
        session, raiders, walls = self.chooser_position()
        engine = session.engine
        # One defender only (1v1 shape): the chooser still sees whose blocks these are, with the attacker-chooser hint.
        engine.state.player_by_id('p3').lost = True
        engine.state.block_choosers_this_turn.pop('p3')
        page = self.open_board(session)
        self.assertEqual(page.locator('.gf-block-panel').count(), 1)
        self.assertIn('Seat2', page.locator('.gf-block-panel h4').inner_text())
        self.assertIn('Seat2', page.locator('.gf-block-panel .hint').inner_text())
        self.assertNotIn('greift an', page.locator('.gf-block-panel .hint').inner_text())

    def test_defender_whose_block_is_chosen_by_the_attacker_sees_no_panel(self):
        session, _, _ = self.chooser_position()
        view = session.view(perspective='p2')
        view['legal_actions'] = session.legal_actions('p2')
        page = self.open_recording_board(view)
        self.assertEqual(page.locator('.gf-block-panel').count(), 0)

    def test_ordinary_single_defender_keeps_the_plain_heading(self):
        session, _, _ = self.chooser_position()
        session.engine.state.block_choosers_this_turn.clear()
        session.engine.state.player_by_id('p3').lost = True
        view = session.view(perspective='p2')
        view['legal_actions'] = session.legal_actions('p2')
        page = self.open_recording_board(view)
        self.assertEqual(page.locator('.gf-block-panel').count(), 1)
        self.assertNotIn('Seat', page.locator('.gf-block-panel h4').inner_text())

    def division_position(self, trample=False, rat_name='Cave Rat'):
        """P1's 5/5 is blocked by two P2 creatures and the session is waiting on P1's RULE 510.1c division."""
        forest = Card(id='forest', name='Forest', type_line='Basic Land — Forest', is_land=True)
        engine = GameEngine.new_game([('p1', 'Human', [forest] * 10), ('p2', 'Bot', [forest] * 10)], starting_hand=0)
        keywords = ['Trample'] if trample else []

        def put(name, power, toughness, owner, keywords=()):
            obj = GameObject(Card(id=name, name=name, type_line='Creature — Bear', is_creature=True, power=power,
                                  toughness=toughness, keywords=list(keywords)), owner_id=owner, zone=Zone.BATTLEFIELD)
            obj.summoning_sick = False
            engine.state.add_to_battlefield(obj)
            return obj

        attacker = put('Big Bear', 5, 5, 'p1', keywords)
        wall, rat = put('Stone Wall', 0, 3, 'p2'), put(rat_name, 1, 2, 'p2')
        engine.recompute_continuous_effects()
        engine.start()
        session = GameSession(engine, mode='replay', require_setup=False)
        while engine.state.current_step != 'declare_attackers':
            engine.advance_step()
        engine.declare_attackers(engine.state.active_player, [attacker])
        engine.advance_step()
        engine.declare_blockers(engine.state.player_by_id('p2'), [{'blocker': wall, 'attacker': attacker},
                                                                 {'blocker': rat, 'attacker': attacker}])
        while not engine.state.pending_choice:
            engine.advance_step()
        return session, attacker, wall, rat

    def test_combat_damage_division_dialog_sends_the_typed_division(self):
        session, attacker, wall, rat = self.division_position()
        page = self.open_board(session)
        page.locator('[data-combat-damage-input]').first.wait_for()
        self.assertEqual(page.locator('[data-combat-damage-input]').count(), 2)
        self.assertIn('Big Bear', page.locator('.gf-combat-damage legend').inner_text())
        page.screenshot(path=str(SHOTS / 'division_dialog.png'))
        # A wrong total is refused client-side and nothing is sent.
        page.locator(f'[data-combat-damage-input="o{wall.instance_id}"]').fill('1')
        page.locator(f'[data-combat-damage-input="o{rat.instance_id}"]').fill('1')
        page.locator('[data-combat-damage-confirm]').click()
        self.assertNotEqual(page.locator('[data-combat-damage-error]').inner_text(), '')
        self.assertEqual(page.evaluate('actions'), [])
        page.screenshot(path=str(SHOTS / 'division_invalid_total.png'))
        # All 5 on the rat (RULE 510.1c: any split) is sent as an atomic answer and dealt by the real engine.
        page.locator(f'[data-combat-damage-input="o{wall.instance_id}"]').fill('0')
        page.locator(f'[data-combat-damage-input="o{rat.instance_id}"]').fill('5')
        page.locator('[data-combat-damage-confirm]').click()
        page.wait_for_function('window.lastResult != null')
        sent = page.evaluate('actions')
        self.assertEqual(sent[0]['type'], 'choose')
        self.assertEqual(sent[0]['option_ids'], [f'o{rat.instance_id}:5'])
        self.assertIsNone(session.engine.state.pending_choice)
        self.assertIn(wall, session.engine.state.battlefield)
        self.assertNotIn(rat, session.engine.state.battlefield)
        page.wait_for_function('!document.querySelector("[data-combat-damage-input]")')
        page.screenshot(path=str(SHOTS / 'division_after.png'))
        self.assertEqual(self.errors, [])

    def test_combat_damage_trample_dialog_names_the_player_and_enforces_lethal_first(self):
        session, attacker, wall, rat = self.division_position(trample=True)
        page = self.open_board(session)
        page.locator('[data-combat-damage-input]').first.wait_for()
        self.assertEqual(page.locator('[data-combat-damage-input]').count(), 3)  # two blockers and the defender
        player_key = 'pp2'
        # 3 to the player with the rat short of lethal (2) is refused before sending.
        page.locator(f'[data-combat-damage-input="o{wall.instance_id}"]').fill('1')
        page.locator(f'[data-combat-damage-input="o{rat.instance_id}"]').fill('1')
        page.locator(f'[data-combat-damage-input="{player_key}"]').fill('3')
        page.locator('[data-combat-damage-confirm]').click()
        self.assertIn('Trample', page.locator('[data-combat-damage-error]').inner_text())
        self.assertEqual(page.evaluate('actions'), [])
        page.screenshot(path=str(SHOTS / 'division_trample_refused.png'))
        page.locator(f'[data-combat-damage-input="o{wall.instance_id}"]').fill('3')
        page.locator(f'[data-combat-damage-input="o{rat.instance_id}"]').fill('2')
        page.locator(f'[data-combat-damage-input="{player_key}"]').fill('0')
        page.locator('[data-combat-damage-confirm]').click()
        page.wait_for_function('window.lastResult != null')
        self.assertEqual(session.engine.state.player_by_id('p2').life, 40)
        self.assertEqual(self.errors, [])

    def test_combat_damage_trample_dialog_accepts_the_floor_other_attackers_leave(self):
        """BUG-101 / RULE 702.19b: a second attacker's 3 damage on the same blocker lowers the trampler's floor."""
        forest = Card(id='forest', name='Forest', type_line='Basic Land — Forest', is_land=True)
        engine = GameEngine.new_game([('p1', 'Human', [forest] * 10), ('p2', 'Bot', [forest] * 10)], starting_hand=0)

        def put(name, power, toughness, owner, keywords=()):
            obj = GameObject(Card(id=name, name=name, type_line='Creature — Bear', is_creature=True, power=power,
                                  toughness=toughness, keywords=list(keywords)), owner_id=owner, zone=Zone.BATTLEFIELD)
            obj.summoning_sick = False
            engine.state.add_to_battlefield(obj)
            return obj

        trampler, pup, wall = put('Big Bear', 5, 5, 'p1', ['Trample']), put('Pup', 3, 3, 'p1'), put('Stone Wall', 0, 4, 'p2')
        engine.recompute_continuous_effects()
        engine.start()
        session = GameSession(engine, mode='replay', require_setup=False)
        while engine.state.current_step != 'declare_attackers':
            engine.advance_step()
        engine.declare_attackers(engine.state.active_player, [trampler, pup])
        engine.advance_step()
        wall.blocking, wall.additional_blocking = trampler.instance_id, [pup.instance_id]
        for attacker in (trampler, pup):
            attacker.is_blocked, attacker.blocked_by = True, [wall.instance_id]
        while not engine.state.pending_choice:
            engine.advance_step()
        page = self.open_board(session)
        page.locator('[data-combat-damage-input]').first.wait_for()
        self.assertIn('1', page.locator('.gf-combat-damage label', has_text='Stone Wall').inner_text())
        # 1 on the Wall (Pup's 3 make it lethal) and 4 to the player is sent, not refused client-side.
        page.locator(f'[data-combat-damage-input="o{wall.instance_id}"]').fill('1')
        page.locator('[data-combat-damage-input="pp2"]').fill('4')
        page.locator('[data-combat-damage-confirm]').click()
        page.wait_for_function('window.lastResult != null')
        self.assertEqual(page.evaluate('actions')[0]['option_ids'], [f'o{wall.instance_id}:1', 'pp2:4'])
        self.assertEqual(engine.state.player_by_id('p2').life, 36)  # replay boards start at 40
        self.assertNotIn(wall, engine.state.battlefield)
        self.assertEqual(self.errors, [])

    def test_combat_damage_trample_over_planeswalkers_dialog_asks_loyalty_before_the_controller(self):
        """BUG-104 / RULE 702.19c: the controller of the attacked planeswalker is its own row, after the loyalty."""
        forest = Card(id='forest', name='Forest', type_line='Basic Land — Forest', is_land=True)
        engine = GameEngine.new_game([('p1', 'Human', [forest] * 10), ('p2', 'Bot', [forest] * 10)], starting_hand=0)

        def put(card, owner):
            obj = GameObject(card, owner_id=owner, zone=Zone.BATTLEFIELD)
            obj.summoning_sick = False
            engine.state.add_to_battlefield(obj)
            return obj

        thrasta = put(Card(id='thrasta', name='Thrasta', type_line='Creature — Dinosaur', is_creature=True, power=7,
                           toughness=7, oracle_text='Trample over planeswalkers', keywords=['Trample']), 'p1')
        walker = put(Card(id='walker', name='Test Walker', type_line='Legendary Planeswalker — Test', loyalty=3), 'p2')
        engine.recompute_continuous_effects()
        engine.start()
        session = GameSession(engine, mode='replay', require_setup=False)
        while engine.state.current_step != 'declare_attackers':
            engine.advance_step()
        engine.declare_attackers(engine.state.active_player, [
            {'attacker': thrasta, 'defender': {'kind': 'planeswalker', 'instance_id': walker.instance_id}}])
        while not engine.state.pending_choice:
            engine.advance_step()
        page = self.open_board(session)
        page.locator('[data-combat-damage-input]').first.wait_for()
        self.assertEqual(page.locator('[data-combat-damage-input]').count(), 2)  # the planeswalker and its controller
        walker_row = page.locator('.gf-combat-damage label', has_text='Test Walker')
        self.assertIn('3', walker_row.inner_text())
        self.assertIn('Bot', page.locator('.gf-combat-damage label', has_text='Bot').inner_text())
        page.screenshot(path=str(SHOTS / 'division_trample_over_planeswalkers.png'))
        # 2 on the planeswalker (below its loyalty) and 5 to its controller is refused before sending.
        page.locator(f'[data-combat-damage-input="o{walker.instance_id}"]').fill('2')
        page.locator('[data-combat-damage-input="pp2"]').fill('5')
        page.locator('[data-combat-damage-confirm]').click()
        self.assertIn('Trample', page.locator('[data-combat-damage-error]').inner_text())
        self.assertEqual(page.evaluate('actions'), [])
        self.assertEqual(engine.state.player_by_id('p2').life, 40)
        page.locator(f'[data-combat-damage-input="o{walker.instance_id}"]').fill('3')
        page.locator('[data-combat-damage-input="pp2"]').fill('4')
        page.locator('[data-combat-damage-confirm]').click()
        page.wait_for_function('!document.querySelector("[data-combat-damage-input]")')
        self.assertEqual(engine.state.player_by_id('p2').life, 36)
        self.assertNotIn(walker, engine.state.battlefield)

    def test_combat_damage_default_button_answers_auto(self):
        session, *_ = self.division_position()
        page = self.open_board(session)
        page.locator('[data-combat-damage-auto]').click()
        page.wait_for_function('window.lastResult != null')
        self.assertEqual(page.evaluate('actions')[0], {'type': 'choose', 'option_id': 'auto'})
        self.assertIsNone(session.engine.state.pending_choice)
        self.assertEqual(self.errors, [])

    def test_combat_damage_dialog_escapes_creature_names(self):
        session, attacker, wall, rat = self.division_position(rat_name='<img src=x onerror=window.pwned=1>')
        page = self.open_board(session)
        page.locator('[data-combat-damage-input]').first.wait_for()
        self.assertIsNone(page.evaluate('window.pwned'))
        self.assertIn('<img', page.locator('.gf-combat-damage').inner_text())

    def test_right_click_opens_the_card_menu(self):
        session, _, bear = position()
        page = self.open_recording_board(session.view(perspective='p1'))
        slot = page.locator(f'[data-card-menu][data-instance-id="{bear.instance_id}"]')
        self.assertEqual(page.locator('.gf-card-menu:popover-open').count(), 0)
        slot.click(button='right')
        self.assertEqual(page.locator('.gf-card-menu:popover-open').count(), 1)
        self.assertIn('Test Bear', page.locator('.gf-card-menu:popover-open').get_attribute('aria-label'))
        self.assertEqual(self.errors, [])


if __name__ == '__main__':
    unittest.main()
