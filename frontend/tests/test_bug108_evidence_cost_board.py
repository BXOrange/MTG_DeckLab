"""BUG-108: the board asks for the graveyard cards that pay a "collect evidence N" cast cost (RULE 701.59, 601.2b).

Real board (Chromium) over a real `GameSession`: the player right-clicks the spell, picks cards one by one while the progress
line counts their mana value, can finish only once the total is reached, and what the board sends is what the engine accepts.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from mtg_analyzer.models.game.game_object import Zone
from tests.support.deck_batch import RICH, card, filler
from test_par339_cast_cost_pickers import Board, setup_game


def _board_game(values=(1, 2, 3, 5, 2, 4)):
    engine = setup_game()
    spell = card(engine, 'Extract a Confession', zone=Zone.HAND)
    graveyard = [filler(engine, f'Evidence {i}', 'Sorcery', mv=mv, zone=Zone.GRAVEYARD) for i, mv in enumerate(values)]
    filler(engine, 'Their creature', power=3, toughness=3, player='p2')
    engine.state.player_by_id('p1').mana_pool.add_many(RICH)
    return engine, spell, graveyard


def _open_evidence_variant(board, spell):
    page = board.page
    page.evaluate('window.lastResult = null')
    page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
    assert page.locator('.gf-card-menu:popover-open [data-action]').count() == 1  # the plain cast is a direct action
    buttons = page.locator('.gf-card-menu:popover-open [data-cast-target-start]')
    assert buttons.count() == 1 and 'Collect evidence 6' in buttons.inner_text()  # the variant that pays the evidence
    buttons.click()


def test_board_collects_evidence_with_the_players_own_cards_and_finishes_only_at_the_total():
    engine, spell, graveyard = _board_game()
    with Board(engine) as board:
        _open_evidence_variant(board, spell)
        modal = board.modal()
        assert modal.locator('[data-cast-target-pick]:not(.gf-decline)').count() == len(graveyard)  # only the own graveyard
        assert board.page.locator('[data-cast-target-pick].gf-decline').count() == 0  # nothing picked: finishing is not offered
        board.pick('Evidence 3 (5)')
        assert board.page.locator('[data-cast-target-pick].gf-decline').count() == 0  # 5 of 6
        assert '5' in modal.inner_text() and '6' in modal.inner_text()  # the progress line counts the mana value
        board.pick('Evidence 0 (1)')
        assert board.page.locator('[data-cast-target-pick].gf-decline').count() == 1  # 6 of 6: the player may finish
        board.pick('Evidence 5 (4)')  # and may keep going past the total
        board.finish()
        result = board.wait_result()
        assert result['ok'] is True, (result, str(board.sent()))
        assert sorted(board.sent()['graveyard_exile_choices']) == sorted(
            graveyard[i].instance_id for i in (3, 0, 5))
        exiled = engine.state.player_by_id('p1').exile
        assert sorted(o.name for o in exiled) == ['Evidence 0', 'Evidence 3', 'Evidence 5']
        assert board.obj(spell).zone == Zone.STACK and board.errors == []


def test_board_plain_cast_asks_for_no_evidence():
    engine, spell, graveyard = _board_game()
    with Board(engine) as board:
        page = board.page
        page.evaluate('window.lastResult = null')
        page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
        page.locator('.gf-card-menu:popover-open [data-action]').first.click()
        assert board.wait_result()['ok'] is True
        assert not engine.state.player_by_id('p1').exile and board.errors == []


def _feed_game(foods=1, graveyard=4):
    engine = setup_game()
    spell = card(engine, 'Feed the Cycle', zone=Zone.HAND)
    cards = [filler(engine, f'Evidence {i}', 'Sorcery', mv=i, zone=Zone.GRAVEYARD) for i in range(graveyard)]
    food = [filler(engine, f'Snack {i}', 'Artifact — Food') for i in range(foods)]
    victim = filler(engine, 'Their creature', power=3, toughness=3, player='p2')
    engine.state.player_by_id('p1').mana_pool.add_many(RICH)
    return engine, spell, cards, food, victim


def _open_forage_variant(board, spell):
    page = board.page
    page.evaluate('window.lastResult = null')
    page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
    buttons = page.locator('.gf-card-menu:popover-open [data-cast-target-start]')
    assert buttons.count() == 2, buttons.all_inner_texts()  # the plain cast (pay {B}) and the forage variant, both targeted
    buttons.nth(1).click()  # the variant that pays the additional cost (forage) is listed second


def test_board_forage_cost_a_food_pays_and_the_cast_goes_out_at_once():
    engine, spell, cards, food, victim = _feed_game(foods=2)
    with Board(engine) as board:
        _open_forage_variant(board, spell)
        board.pick('Their creature')
        modal = board.modal()
        assert modal.locator('[data-cast-target-pick]:not(.gf-decline)').count() == len(cards) + len(food)
        assert board.page.locator('[data-cast-target-pick].gf-decline').count() == 0  # nothing picked: not a complete answer
        board.pick('Snack 1')  # a Food is a complete answer: nothing more could be added, so the cast is sent
        result = board.wait_result()
        assert result['ok'] is True, (result, str(board.sent()))
        assert board.sent()['graveyard_exile_choices'] == [food[1].instance_id]
        assert board.obj(food[1]).zone == Zone.GRAVEYARD and board.obj(food[0]).zone == Zone.BATTLEFIELD
        assert not engine.state.player_by_id('p1').exile and board.errors == []


def test_board_forage_cost_three_graveyard_cards_of_the_players_pick():
    engine, spell, cards, food, victim = _feed_game(foods=1, graveyard=5)
    with Board(engine) as board:
        _open_forage_variant(board, spell)
        board.pick('Their creature')
        for name in ('Evidence 4', 'Evidence 0'):
            board.pick(name)
            assert board.page.locator('[data-cast-target-pick].gf-decline').count() == 0  # two of three: not yet complete
        board.pick('Evidence 2')
        result = board.wait_result()
        assert result['ok'] is True, (result, str(board.sent()))
        assert sorted(board.sent()['graveyard_exile_choices']) == sorted(cards[i].instance_id for i in (4, 0, 2))
        assert sorted(o.name for o in engine.state.player_by_id('p1').exile) == ['Evidence 0', 'Evidence 2', 'Evidence 4']
        assert board.obj(food[0]).zone == Zone.BATTLEFIELD and board.errors == []


def test_board_forage_activation_cost_the_player_names_the_food(tmp_path=None):
    """Camellia, the Seedmiser: "{2}, Forage" -- the activation asks which Food (or three cards) pays."""
    engine = setup_game()
    camellia = card(engine, 'Camellia, the Seedmiser')
    cards = [filler(engine, f'Evidence {i}', 'Sorcery', mv=i, zone=Zone.GRAVEYARD) for i in range(4)]
    food = [filler(engine, f'Snack {i}', 'Artifact — Food') for i in range(2)]
    engine.state.player_by_id('p1').mana_pool.add_many(RICH)
    with Board(engine) as board:
        page = board.page
        page.evaluate('window.lastResult = null')
        page.locator(f'[data-card-menu][data-instance-id="{camellia.instance_id}"]').click(button='right')
        page.locator('.gf-card-menu:popover-open [data-cast-target-start]').first.click()
        assert board.modal().locator('[data-cast-target-pick]:not(.gf-decline)').count() == len(cards) + len(food)
        board.pick('Snack 1')
        result = board.wait_result()
        assert result['ok'] is True, (result, str(board.sent()))
        assert board.sent()['graveyard_exile_choices'] == [food[1].instance_id]
        assert board.obj(food[1]).zone == Zone.GRAVEYARD and board.obj(food[0]).zone == Zone.BATTLEFIELD
        assert board.errors == []


def test_board_collect_evidence_activation_asks_which_cards_are_exiled():
    """Tenth District Hero: "{1}{U}, Collect evidence 2" -- the activation picker takes cards until the total is reached."""
    engine = setup_game()
    hero = card(engine, 'Tenth District Hero')
    cards = [filler(engine, f'Evidence {i}', 'Sorcery', mv=i + 1, zone=Zone.GRAVEYARD) for i in range(3)]
    engine.state.player_by_id('p1').mana_pool.add_many(RICH)
    with Board(engine) as board:
        page = board.page
        page.evaluate('window.lastResult = null')
        page.locator(f'[data-card-menu][data-instance-id="{hero.instance_id}"]').click(button='right')
        page.locator('.gf-card-menu:popover-open [data-cast-target-start]').first.click()
        board.pick('Evidence 0 (1)')
        assert board.page.locator('[data-cast-target-pick].gf-decline').count() == 0  # 1 of 2: finishing is not offered yet
        board.pick('Evidence 1 (2)')
        board.finish()
        result = board.wait_result()
        assert result['ok'] is True, (result, str(board.sent()))
        assert sorted(board.sent()['graveyard_exile_choices']) == sorted(c.instance_id for c in cards[:2])
        assert sorted(o.name for o in engine.state.player_by_id('p1').exile) == ['Evidence 0', 'Evidence 1']
        assert board.errors == []


def test_board_collect_evidence_mana_ability_asks_which_cards_are_exiled():
    """Cryptex's "{T}, Collect evidence 3: Add one mana" skips the stack but not the player's pick."""
    engine = setup_game()
    cryptex = card(engine, 'Cryptex')
    cards = [filler(engine, f'Evidence {i}', 'Sorcery', mv=i + 1, zone=Zone.GRAVEYARD) for i in range(3)]
    engine.state.player_by_id('p1').mana_pool.add_many(RICH)
    with Board(engine) as board:
        page = board.page
        page.evaluate('window.lastResult = null')
        page.locator(f'[data-card-menu][data-instance-id="{cryptex.instance_id}"]').click(button='right')
        page.locator('.gf-card-menu:popover-open [data-mana-choice-activate]').first.click()
        board.pick('Evidence 2 (3)')  # the mana value 3 card alone reaches "collect evidence 3"
        assert board.page.locator('[data-cast-target-pick].gf-decline').count() == 1
        board.finish()
        result = board.wait_result()
        assert result['ok'] is True, (result, str(board.sent()))
        assert board.sent()['type'] == 'tap_for_mana' and board.sent()['graveyard_exile_choices'] == [cards[2].instance_id]
        assert [o.name for o in engine.state.player_by_id('p1').exile] == ['Evidence 2']
        assert board.errors == []


def test_board_two_graveyard_exile_costs_on_one_cast_are_answered_in_one_list():
    """Kotis's "exile three other cards" plus Crimestopper Sprite's "collect evidence 6": every card is named on the board."""
    engine = setup_game()
    card(engine, 'Kotis, Sibsig Champion')
    sprite = card(engine, 'Crimestopper Sprite', zone=Zone.GRAVEYARD)
    cards = [filler(engine, f'G{i}', 'Sorcery', mv=i + 1, zone=Zone.GRAVEYARD) for i in range(8)]
    filler(engine, 'Their creature', power=3, toughness=3, player='p2')
    engine.state.player_by_id('p1').mana_pool.add_many(RICH)
    with Board(engine) as board:
        page = board.page
        page.evaluate('window.lastResult = null')
        page.locator(f'[data-card-menu][data-instance-id="{sprite.instance_id}"]').click(button='right')
        buttons = page.locator('.gf-card-menu:popover-open [data-cast-target-start]')
        assert buttons.count() == 2, buttons.all_inner_texts()  # Kotis alone, and Kotis plus the optional evidence
        buttons.nth(1).click()
        for name in ('G0 (1)', 'G1 (2)', 'G2 (3)'):  # Kotis's three
            board.pick(name)
            assert page.locator('[data-cast-target-pick].gf-decline').count() == 0
        board.pick('G7 (8)')  # the evidence: 8 reaches 6, and finishing is now offered
        assert page.locator('[data-cast-target-pick].gf-decline').count() == 1
        board.finish()
        result = board.wait_result()
        assert result['ok'] is True, (result, str(board.sent()))
        assert board.sent()['graveyard_exile_choices'] == [cards[i].instance_id for i in (0, 1, 2, 7)]
        assert sorted(o.name for o in engine.state.player_by_id('p1').exile) == ['G0', 'G1', 'G2', 'G7']
        assert board.errors == []


def test_board_two_collect_evidence_costs_split_the_picks_at_the_first_total():
    """Conspiracy Unraveler's alternative cost (10) on Analyze the Pollen with its own evidence (8): RULE 118.9d."""
    engine = setup_game()
    card(engine, 'Conspiracy Unraveler')
    spell = card(engine, 'Analyze the Pollen', zone=Zone.HAND)
    graveyard = [filler(engine, f'Evidence {i}', 'Sorcery', mv=mv, zone=Zone.GRAVEYARD) for i, mv in enumerate((5, 4, 7, 3, 1))]
    with Board(engine) as board:
        page = board.page
        page.evaluate('window.lastResult = null')
        page.locator(f'[data-card-menu][data-instance-id="{spell.instance_id}"]').click(button='right')
        page.locator('.gf-card-menu:popover-open [data-cast-target-start]').filter(has_text='Collect evidence 8').click()
        decline = page.locator('[data-cast-target-pick].gf-decline')
        for name in ('Evidence 0 (5)', 'Evidence 1 (4)', 'Evidence 2 (7)'):
            board.pick(name)
            assert decline.count() == 0  # 9 of 8 for the first cost, then 7 of 10 for the second
        board.pick('Evidence 3 (3)')
        assert decline.count() == 1
        board.finish()
        result = board.wait_result()
        assert result['ok'] is True, (result, str(board.sent()))
        assert {o.instance_id for o in engine.state.player_by_id('p1').exile} == {c.instance_id for c in graveyard[:4]}
        assert board.obj(spell).zone == Zone.STACK and board.errors == []
