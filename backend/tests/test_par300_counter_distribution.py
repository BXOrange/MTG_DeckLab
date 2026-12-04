"""Counter pools retain chosen target shares rather than splitting evenly."""

import pytest

from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.game.damage_division import requirements
from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from tests.support.star_trek import game, cast, vanilla


def test_real_spell_uses_nonuniform_announced_counter_shares():
    engine, player, _ = game('Blessings of Nature')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    spell, = player.hand
    pools = requirements(spell.spell_effects)
    assert pools == [{'requirement_index': 0, 'total': 4, 'min_each': 1,
                      'resource': 'counters', 'counter_kind': '+1/+1'}]
    cast(engine, player, spell, targets=[first, second], damage_divisions={'0': [3, 1]})
    assert first.counters == {'+1/+1': 3} and second.counters == {'+1/+1': 1}
    assert spell.spell_effects[0].division is None  # announcement is private to the stack


def test_an_illegal_target_loses_its_announced_share_without_redistribution():
    engine, player, _ = game('Blessings of Nature')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    spell, = player.hand
    player.mana_pool.add_many({'C': 4, 'G': 1})
    engine.cast_spell(player, spell, targets=[first, second], damage_divisions={'0': [3, 1]})
    engine.rules.blink(first)
    engine.resolve_until_stable()
    assert not first.counters and second.counters == {'+1/+1': 1}


@pytest.mark.parametrize('shares', [[5, 1], [4, 0], [1], [True, 4], [-1, 6]])
def test_invalid_spell_counter_allocations_are_rejected_before_payment(shares):
    engine, player, _ = game('Blessings of Nature')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    spell, = player.hand
    player.mana_pool.add_many({'C': 4, 'G': 1})
    with pytest.raises(ValueError):
        engine.cast_spell(player, spell, targets=[first, second], damage_divisions={'0': shares})
    assert spell in player.hand and not first.counters and not second.counters


def test_multiple_counter_targets_require_an_explicit_allocation():
    engine, player, _ = game('Blessings of Nature')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    spell, = player.hand
    player.mana_pool.add_many({'C': 4, 'G': 1})
    with pytest.raises(ValueError, match='allocation'):
        engine.cast_spell(player, spell, targets=[first, second])
    assert spell in player.hand and not first.counters and not second.counters


def test_counter_distribution_finishes_every_recipient_after_replacement_choices_and_clone():
    from tests.support.star_trek import on_battlefield

    engine, player, _ = game('Blessings of Nature')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    for name in ['Hardened Scales', 'Branching Evolution']:
        on_battlefield(engine, 'p1', name)
    spell, = player.hand
    cast(engine, player, spell, targets=[first, second], damage_divisions={'0': [3, 1]})
    assert engine.state.pending_choice['kind'] == 'replacement_order'
    clone = GameEngine(engine.state.clone())
    for branch in [engine, clone]:
        for _ in range(2):
            choice = branch.state.pending_choice
            assert choice['kind'] == 'replacement_order'
            branch.resolve_pending_choice(choice['options'][0]['id'])
        a = branch.state.find_object(first.instance_id).counters['+1/+1']
        b = branch.state.find_object(second.instance_id).counters['+1/+1']
        assert a in (7, 8) and b in (3, 4)
        assert not branch.state.pending_choice and not branch.state.deferred_effects


def test_invoke_justice_targets_the_player_and_chooses_recipients_at_resolution():
    engine, player, opponent = game('Invoke Justice')
    first, second = vanilla(engine, 'p2', 'First'), vanilla(engine, 'p2', 'Second')
    excluded = vanilla(engine, 'p1', 'Excluded')
    returned = GameObject(excluded.card, player.id, Zone.GRAVEYARD)
    player.graveyard.append(returned)
    spell, = player.hand
    assert parse_oracle(spell.card).modeled
    assert requirements(spell.spell_effects) == []

    player.mana_pool.add('W', 1)
    cast(engine, player, spell, targets=[returned, opponent])
    assert returned in engine.state.permanents()
    choice = engine.state.pending_choice
    assert choice['player_id'] == player.id
    assert {option['label'] for option in choice['options']} == {'First', 'Second', 'Keine'}
    engine.resolve_pending_choice('0')
    assert not first.counters and not second.counters

    clone = GameEngine(engine.state.clone())
    for branch in [engine, clone]:
        for answer in ['0', '0', '1']:
            branch.resolve_pending_choice(answer)
        assert branch.state.find_object(first.instance_id).counters == {'+1/+1': 3}
        assert branch.state.find_object(second.instance_id).counters == {'+1/+1': 1}
        assert not branch.state.pending_choice


def test_vastwood_hydra_distributes_its_last_known_counter_total():
    engine, player, _ = game('Vastwood Hydra')
    recipient = vanilla(engine, 'p1', 'Recipient')
    hydra, = player.hand
    assert parse_oracle(hydra.card).modeled
    cast(engine, player, hydra, x=2)
    assert hydra.counters == {'+1/+1': 2}

    engine.rules.destroy(hydra)
    engine.resolve_until_stable()
    choice = engine.state.pending_choice
    if choice['kind'] != 'counter_distribution':
        engine.resolve_pending_choice(next(option['id'] for option in choice['options'] if option['id'] != 'decline'))
    assert engine.state.pending_choice['remaining'] == 2
    engine.resolve_pending_choice('0')
    engine.resolve_pending_choice('0')
    assert recipient.counters == {'+1/+1': 2}


@pytest.mark.parametrize(('types', 'expected'), [(3, 0), (4, 2), (6, 4)])
def test_omnivorous_flytrap_checks_delirium_before_targeting_and_doubles_at_six(types, expected):
    engine, player, _ = game('Omnivorous Flytrap')
    recipient = vanilla(engine, player.id, 'Recipient')
    for type_name in ['Artifact', 'Creature', 'Enchantment', 'Instant', 'Land', 'Sorcery'][:types]:
        card = Card(id=type_name, name=type_name, type_line=type_name)
        player.graveyard.append(GameObject(card, player.id, Zone.GRAVEYARD))
    spell, = player.hand
    parsed = parse_oracle(spell.card)
    assert parsed.modeled
    assert parsed.specs[0].trigger['active_if']['amount'] == 4
    cast(engine, player, spell)
    if expected:
        engine.resolve_pending_choice(str(recipient.instance_id))
        engine.resolve_pending_choice('stop')
    assert not engine.state.pending_choice
    assert recipient.counters.get('+1/+1', 0) == expected


@pytest.mark.parametrize(('name', 'clause', 'count', 'target_filter'), [
    ('Cleopatra, Exiled Pharaoh', 'put a +1/+1 counter on each of up to 2 other target legendary creatures',
     2, {'card_type': 'creature', 'legendary': True}),
    ('Katsumasa, the Animator', 'put a +1/+1 counter on each of up to 3 target noncreature artifacts',
     3, {'card_type': 'artifact', 'without_card_type': 'creature'}),
])
def test_filtered_up_to_targets_each_receive_a_counter(name, clause, count, target_filter):
    from tests.support.card_cache import get_cached_card

    assert parse_oracle(get_cached_card(name)).modeled
    spec, = match_clause(clause)
    assert spec.params['target_count'] == count and spec.params['optional']
    assert not spec.params.get('divided')
    assert spec.params['creature_filter'] == target_filter


def trigger_distribution():
    engine, player, _ = game('Verdurous Gearhulk')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    spell, = player.hand
    cast(engine, player, spell)
    engine.resolve_pending_choice(str(first.instance_id))
    engine.resolve_pending_choice(str(second.instance_id))
    if engine.state.pending_choice['kind'] != 'trigger_damage_division':
        engine.resolve_pending_choice('stop')
    assert engine.state.pending_choice['kind'] == 'trigger_damage_division'
    assert 'Marken' in engine.state.pending_choice['prompt']
    return engine, spell, first, second


def test_trigger_counter_shares_are_chosen_before_resolution_and_survive_clone():
    engine, source, first, second = trigger_distribution()
    assert not first.counters and not second.counters
    clone = GameEngine(engine.state.clone())
    for branch, share in [(engine, 3), (clone, 1)]:
        branch.resolve_pending_choice(str(share))
        assert branch.state.find_object(first.instance_id).counters == {'+1/+1': share}
        assert branch.state.find_object(second.instance_id).counters == {'+1/+1': 4 - share}
        assert branch.state.pending_choice is None
    assert source.triggered_abilities[0].effects[0].division is None


def test_invalid_trigger_share_keeps_the_allocation_choice_open():
    engine, _, first, second = trigger_distribution()
    with pytest.raises(ValueError):
        engine.resolve_pending_choice('0')
    assert engine.state.pending_choice['kind'] == 'trigger_damage_division'
    engine.resolve_pending_choice('3')
    assert first.counters == {'+1/+1': 3} and second.counters == {'+1/+1': 1}


def x_spell(player):
    card = Card(id='x-pool', name='Counter Pool', type_line='Sorcery', is_sorcery=True,
                mana_cost_string='{X}{G}', oracle_text=(
                    'Distribute X +1/+1 counters among any number of target creatures you control.'))
    assert parse_oracle(card).modeled
    source = GameObject(card, 'p1', Zone.HAND)
    bind_from_catalogue(source)
    player.hand.append(source)
    return source


def test_x_counter_spell_announces_the_cast_x_without_mutating_the_reusable_effect():
    engine, player, _ = game()
    source = x_spell(player)
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    assert requirements(source.spell_effects)[0]['total_from_x'] == 1
    cast(engine, player, source, x=5, targets=[first, second], damage_divisions={'0': [4, 1]})
    assert first.counters == {'+1/+1': 4} and second.counters == {'+1/+1': 1}
    assert source.spell_effects[0].amount == 'x' and source.spell_effects[0].division is None


def test_copied_x_counter_spell_preserves_the_announced_shares():
    engine, player, _ = game()
    source = x_spell(player)
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    player.mana_pool.add_many({'C': 5, 'G': 1})
    engine.cast_spell(player, source, x=5, targets=[first, second], damage_divisions={'0': [4, 1]})
    engine.rules.copy_spell(engine.state.stack[-1], 'p1')
    engine.resolve_until_stable()
    assert first.counters == {'+1/+1': 8} and second.counters == {'+1/+1': 2}


def test_copied_counter_trigger_preserves_the_announced_shares():
    engine, _, first, second = trigger_distribution()
    # Resolve only the announcement choice, leaving the allocated trigger on stack.
    engine.rules.resolve_choice('3')
    engine.rules.copy_ability(engine.state.stack[-1], 'p1')
    engine.resolve_until_stable()
    assert first.counters == {'+1/+1': 6} and second.counters == {'+1/+1': 2}


def test_zero_x_allows_no_counter_targets():
    engine, player, _ = game()
    source = x_spell(player)
    first = vanilla(engine, 'p1')
    cast(engine, player, source, x=0, targets=[], damage_divisions={'0': []})
    assert not first.counters


def counter_pool(amount=4, **params):
    from mtg_analyzer.parser.oracle.spec import EffectSpec

    return EffectSpec('add_counters', {
        'amount': amount, 'kind': '+1/+1', 'target_kind': 'creature_you_control',
        'any_number': True, 'optional': True, 'divided': True, 'division_required': True,
        **params,
    })


def test_copied_serialized_counter_spell_keeps_its_shares():
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.parser.oracle.spec import EffectSpec

    engine, player, _ = game()
    source = x_spell(player)
    source.spell_effects = build_effects([EffectSpec('seq', {
        'effects': [counter_pool().to_dict()],
    })], source)
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    player.mana_pool.add_many({'C': 1, 'G': 1})
    engine.cast_spell(player, source, x=1, targets=[first, second], damage_divisions={'0': [3, 1]})
    engine.rules.copy_spell(engine.state.stack[-1], 'p1')
    engine.resolve_until_stable()
    assert first.counters == {'+1/+1': 6} and second.counters == {'+1/+1': 2}


def test_multiple_serialized_trigger_pools_allocate_separately_and_copy():
    from mtg_analyzer.game.binding.core import build_effects
    from mtg_analyzer.parser.oracle.spec import EffectSpec

    engine, player, _ = game('Verdurous Gearhulk')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    source, = player.hand
    source.triggered_abilities[0].effects = build_effects([EffectSpec('seq', {
        'effects': [counter_pool().to_dict(), counter_pool(3).to_dict()],
    })], source)
    cast(engine, player, source)
    for _ in range(2):
        engine.resolve_pending_choice(str(first.instance_id))
        engine.resolve_pending_choice(str(second.instance_id))
        if engine.state.pending_choice['kind'] == 'trigger_target_multi':
            engine.resolve_pending_choice('stop')
    assert engine.state.pending_choice['requirement_index'] == 0
    engine.rules.resolve_choice('3')
    assert engine.state.pending_choice['requirement_index'] == 1
    engine.rules.resolve_choice('1')
    engine.rules.copy_ability(engine.state.stack[-1], 'p1')
    engine.resolve_until_stable()
    assert first.counters == {'+1/+1': 8} and second.counters == {'+1/+1': 6}


def test_a_mandatory_minimum_cannot_be_reduced_to_fit_the_pool():
    from mtg_analyzer.game.binding.core import build_effects

    engine, player, _ = game('Verdurous Gearhulk')
    recipients = [vanilla(engine, 'p1', f'Recipient {i}') for i in range(3)]
    source, = player.hand
    source.triggered_abilities[0].effects = build_effects([
        counter_pool(1, any_number=False, optional=False, target_count=2, target_count_max=3),
    ], source)
    cast(engine, player, source)
    assert engine.state.pending_choice is None and not engine.state.stack
    assert all(not obj.counters for obj in recipients)


def test_any_number_distribution_is_not_capped_at_ten_recipients():
    engine, player, _ = game()
    source = x_spell(player)
    recipients = [vanilla(engine, 'p1', f'Recipient {i}') for i in range(12)]
    cast(engine, player, source, x=12, targets=recipients, damage_divisions={'0': [1] * 12})
    assert all(obj.counters == {'+1/+1': 1} for obj in recipients)


def test_broodlord_distributes_its_cast_x_to_other_creatures():
    engine, player, _ = game('Broodlord')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    source, = player.hand
    assert parse_oracle(source.card).modeled
    cast(engine, player, source, x=4)
    assert str(source.instance_id) not in {option['id'] for option in engine.state.pending_choice['options']}
    engine.resolve_pending_choice(str(first.instance_id))
    engine.resolve_pending_choice(str(second.instance_id))
    if engine.state.pending_choice['kind'] != 'trigger_damage_division':
        engine.resolve_pending_choice('stop')
    assert engine.state.pending_choice['kind'] == 'trigger_damage_division'
    engine.resolve_pending_choice('3')
    assert first.counters == {'+1/+1': 3} and second.counters == {'+1/+1': 1}
    assert source.counters == {'+1/+1': 4}


def test_cloudspire_can_put_both_counters_on_an_uncrewed_vehicle():
    from tests.test_par300_counter_operations import board

    engine, player, _ = game('Cloudspire Skycycle')
    vehicle = board(engine, 'Vehicle', type_line='Artifact — Vehicle')
    artifact = board(engine, 'Artifact', type_line='Artifact')
    enemy = board(engine, 'Enemy vehicle', owner='p2', type_line='Artifact — Vehicle')
    source, = player.hand
    assert parse_oracle(source.card).modeled
    cast(engine, player, source)
    offered = {option['id'] for option in engine.state.pending_choice['options']}
    assert str(vehicle.instance_id) in offered
    assert not offered.intersection(str(obj.instance_id) for obj in [source, artifact, enemy])
    engine.resolve_pending_choice(str(vehicle.instance_id))
    if engine.state.pending_choice is not None:
        engine.resolve_pending_choice('stop')
    assert vehicle.counters == {'+1/+1': 2}


def test_rhinos_counter_pool_keeps_its_requirement_index_and_later_group_pronoun():
    from tests.test_par300_counter_operations import board

    engine, player, _ = game('Rhino, Terrible Trampler')
    victim = board(engine, 'Victim', owner='p2', type_line='Artifact')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    source, = player.hand
    assert parse_oracle(source.card).modeled
    cast(engine, player, source)
    for recipient in [victim, first, second]:
        engine.resolve_pending_choice(str(recipient.instance_id))
    if engine.state.pending_choice['kind'] != 'trigger_damage_division':
        engine.resolve_pending_choice('stop')
    assert engine.state.pending_choice['requirement_index'] == 1
    engine.resolve_pending_choice('2')
    assert victim.zone == Zone.GRAVEYARD
    assert first.counters == {'+1/+1': 2} and second.counters == {'+1/+1': 1}
    assert 'trample' in first.granted_keywords and 'trample' in second.granted_keywords


@pytest.mark.parametrize('text', [
    'distribute 4 +1/+1 counters among 1, 3, or 4 target creatures',
    'distribute 4 +1/+1 counters among any number of target players',
    'distribute x +1/+1 counters among any number of other target unknowns',
    'randomly distribute x -0/-1 counters among a random number of random target creatures',
])
def test_distribution_grammar_fails_closed_for_unsupported_quantifiers_or_recipients(text):
    assert match_clause(text) is None
