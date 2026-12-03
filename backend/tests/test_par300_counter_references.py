"""PAR-300: the counter-kind donor is independent of its recipients."""

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue, build_effects
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.segmenter import parse_effect_body
from tests.support.card_cache import get_cached_card
from test_par300_counter_operations import game, board


SAFEGUARD = ('choose a kind of counter on a creature you control. '
             'put a counter of that kind on each other creature you control')
COURIER = ('choose a counter on a permanent you control. '
           'put a counter of that kind on target permanent you control '
           "if it doesn't have a counter of that kind on it")


def effect(text, source):
    specs = parse_effect_body(text)
    assert specs is not None
    result, = build_effects(specs, source)
    return result


def choose_host(engine, host, kind):
    frame = engine.state.pending_choice
    answer = next(key for key, item in frame['choices'].items()
                  if item['counter_source']['instance_id'] == host.instance_id and item['counter_kind'] == kind)
    engine.resolve_pending_choice(answer)


@pytest.mark.parametrize('name', ['Contractual Safeguard', 'Aven Courier', 'Denry Klin, Editor in Chief'])
def test_real_counter_reference_cards_parse_completely(name):
    parsed = parse_oracle(get_cached_card(name))
    assert parsed.modeled, parsed.unclaimed


def test_untargeted_kind_choice_excludes_its_chosen_host_from_the_recipient_group():
    engine = game()
    source = board(engine, 'Safeguard', type_line='Instant')
    first, second = board(engine, 'First'), board(engine, 'Second')
    enemy = board(engine, 'Enemy', owner='p2')
    first.counters.update({'flying': 1, 'class_level': 4})
    second.counters['flying'] = 1
    enemy.counters['trample'] = 1
    action = effect(SAFEGUARD, source)
    assert action.target_spec is None
    action.apply(engine.rules.context)
    assert {item['counter_kind'] for item in engine.state.pending_choice['choices'].values()} == {'flying'}
    choose_host(engine, second, 'flying')
    assert first.counters == {'flying': 2, 'class_level': 4}
    assert second.counters == {'flying': 1} and enemy.counters == {'trample': 1}


def test_safeguards_real_cast_can_copy_its_new_addendum_shield_counter():
    from tests.support.star_trek import game as real_game, cast, vanilla

    engine, player, _ = real_game('Contractual Safeguard')
    first, second = vanilla(engine, 'p1', 'First'), vanilla(engine, 'p1', 'Second')
    spell, = player.hand
    cast(engine, player, spell)
    assert engine.state.pending_choice['kind'] == 'counter_recipient'
    engine.resolve_pending_choice(str(first.instance_id))
    assert first.counters == {'shield': 1}
    assert engine.state.pending_choice['kind'] == 'existing_counter_kind'
    choose_host(engine, first, 'shield')
    assert first.counters == second.counters == {'shield': 1}
    assert spell.zone == Zone.GRAVEYARD


def test_counter_choice_and_recipient_visits_survive_cloning():
    engine = game()
    source, donor, recipient = board(engine, 'Courier'), board(engine, 'Donor'), board(engine, 'Recipient')
    donor.counters['reach'] = 1
    action = effect(COURIER, source)
    assert action.target_spec.kind == 'permanent_you_control'
    action.apply(engine.rules.context, [recipient])
    clone = engine.state.clone()
    other = GameEngine(clone)
    choose_host(other, donor, 'reach')
    assert clone.find_object(recipient.instance_id).counters == {'reach': 1}
    assert not recipient.counters
    recipient.zone_incarnation += 2
    choose_host(engine, donor, 'reach')
    assert not recipient.counters


def test_counter_choice_never_follows_its_donor_through_a_zone_change():
    engine = game()
    source, donor, recipient = board(engine, 'Courier'), board(engine, 'Donor'), board(engine, 'Recipient')
    donor.counters['reach'] = 1
    effect(COURIER, source).apply(engine.rules.context, [recipient])
    donor.zone_incarnation += 2
    choose_host(engine, donor, 'reach')
    assert not recipient.counters


def test_courier_can_choose_an_existing_kind_without_adding_it_again():
    engine = game()
    source, donor, recipient = board(engine, 'Courier'), board(engine, 'Donor'), board(engine, 'Recipient')
    donor.counters.update({'reach': 1, 'flying': 1})
    recipient.counters['reach'] = 2
    action = effect(COURIER, source)
    action.apply(engine.rules.context, [recipient])
    choose_host(engine, donor, 'reach')
    assert recipient.counters == {'reach': 2}
    action.apply(engine.rules.context, [recipient])
    choose_host(engine, donor, 'flying')
    assert recipient.counters == {'reach': 2, 'flying': 1}


def test_additional_counter_spelling_chooses_only_one_kind():
    engine = game()
    source, recipient = board(engine, 'Gauntlet'), board(engine, 'Recipient')
    recipient.counters.update({'shield': 2, 'charge': 3})
    effect('choose a counter on target permanent. put an additional counter of that kind on that permanent',
           source).apply(engine.rules.context, [recipient])
    engine.resolve_pending_choice('shield')
    assert recipient.counters == {'shield': 3, 'charge': 3}


def test_denry_copies_each_kind_and_amount_to_the_entering_creature():
    engine = game()
    source = GameObject(get_cached_card('Denry Klin, Editor in Chief'), 'p1', Zone.BATTLEFIELD)
    bind_from_catalogue(source)
    engine.state.add_to_battlefield(source)
    source.counters.update({'+2/+2': 2, 'trample': 1, 'class_level': 5})
    recipient = board(engine, 'Newcomer')
    engine.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=recipient.instance_id,
                                    object=recipient.name, controller_id='p1', object_types=['creature']))
    engine.resolve_until_stable()
    assert recipient.counters == {'+2/+2': 2, 'trample': 1}
    assert source.counters == {'+2/+2': 2, 'trample': 1, 'class_level': 5}


@pytest.mark.parametrize('initial_counters', [0, 1])
def test_denrys_explicit_source_counter_gate_is_checked_twice(initial_counters):
    engine = game()
    source = GameObject(get_cached_card('Denry Klin, Editor in Chief'), 'p1', Zone.BATTLEFIELD)
    bind_from_catalogue(source)
    engine.state.add_to_battlefield(source)
    if initial_counters:
        source.counters['flying'] = initial_counters
    recipient = board(engine, 'Newcomer')
    engine.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=recipient.instance_id,
                                    object=recipient.name, controller_id='p1', object_types=['creature']))
    assert bool(engine.rules.pending_triggers) == bool(initial_counters)
    source.counters.clear()
    engine.resolve_until_stable()
    assert not recipient.counters


def test_group_placement_resumes_every_recipient_after_replacement_order_and_clone():
    engine = game()
    source = board(engine, 'Safeguard', type_line='Instant')
    donor, first, second = board(engine, 'Donor'), board(engine, 'First'), board(engine, 'Second')
    donor.counters['+1/+1'] = 1
    for name in ('Hardened Scales', 'Branching Evolution'):
        replacement = GameObject(get_cached_card(name), 'p1', Zone.BATTLEFIELD)
        bind_from_catalogue(replacement)
        engine.state.add_to_battlefield(replacement)
    effect(SAFEGUARD, source).apply(engine.rules.context)
    choose_host(engine, donor, '+1/+1')
    assert engine.state.pending_choice['kind'] == 'replacement_order'
    cloned = GameEngine(engine.state.clone())
    for branch in (engine, cloned):
        # Two recipients, each ordering its two replacement effects.
        for _ in range(4):
            if branch.state.pending_choice is None:
                break
            frame = branch.state.pending_choice
            assert frame['kind'] == 'replacement_order'
            branch.resolve_pending_choice(frame['options'][0]['id'])
        assert branch.state.pending_choice is None
        assert not branch.state._batch_hold
        assert branch.state.find_object(donor.instance_id).counters == {'+1/+1': 1}
        for recipient in (first, second):
            assert branch.state.find_object(recipient.instance_id).counters['+1/+1'] in (3, 4)
    assert cloned.state.find_object(first.instance_id).counters == first.counters
    assert cloned.state.find_object(second.instance_id).counters == second.counters


def test_copy_reads_the_resolving_source_visits_last_known_counters():
    engine = game()
    source, recipient = board(engine, 'Source'), board(engine, 'Recipient')
    old_visit = source.zone_incarnation
    engine.state.zone_visit_counters[(source.instance_id, old_visit)] = {'flying': 1, '+2/+2': 3}
    source.zone_incarnation += 2
    source.counters['reach'] = 5
    engine.rules.context.resolving_source_incarnation = old_visit
    effect('put the same number of each kind of counter on target creature', source).apply(
        engine.rules.context, [recipient])
    assert recipient.counters == {'flying': 1, '+2/+2': 3}


def test_denrys_queued_trigger_retains_counters_after_its_source_dies():
    engine = game()
    source = GameObject(get_cached_card('Denry Klin, Editor in Chief'), 'p1', Zone.BATTLEFIELD)
    bind_from_catalogue(source)
    engine.state.add_to_battlefield(source)
    source.counters.update({'flying': 1, '+2/+2': 2})
    recipient = board(engine, 'Newcomer')
    engine.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD, instance_id=recipient.instance_id,
                                    object=recipient.name, controller_id='p1', object_types=['creature']))
    assert engine.rules.pending_triggers
    engine.rules.destroy(source)
    assert source.zone == Zone.GRAVEYARD
    engine.resolve_until_stable()
    assert recipient.counters == {'flying': 1, '+2/+2': 2}


def test_optional_counter_copy_uses_the_shared_optional_target_composition():
    engine = game()
    source, recipient = board(engine, 'Source'), board(engine, 'Recipient')
    source.counters['reach'] = 2
    action = effect('put the same number of each kind of counter on up to 1 target creature', source)
    assert len(action.target_specs) == 1 and action.target_specs[0].optional
    action.apply(engine.rules.context, [])
    assert not recipient.counters
    action.apply(engine.rules.context, [recipient])
    assert recipient.counters == {'reach': 2}


@pytest.mark.parametrize('kind,type_line', [('planeswalker', 'Planeswalker'), ('battle', 'Battle')])
def test_single_type_counter_targets_have_a_live_frame_including_the_source(kind, type_line):
    from mtg_analyzer.game.targeting import TargetSpec, legal_targets

    engine = game()
    source = board(engine, 'Source', type_line=type_line)
    other = board(engine, 'Other', type_line=type_line, owner='p2')
    board(engine, 'Creature')
    board(engine, 'Artifact', type_line='Artifact')
    offered = legal_targets(engine.state, 'p1', TargetSpec(kind=kind), source=source)
    assert {target['instance_id'] for target in offered} == {source.instance_id, other.instance_id}


@pytest.mark.parametrize('text', [
    'choose a counter on a permanent you control. put a counter of that kind on target spell',
    'choose a kind of counter on a creature card in your graveyard. put a counter of that kind on each other creature you control',
    'choose a counter on a permanent you control. put a counter of that kind on target permanent you control if you gained life this turn',
])
def test_counter_reference_grammar_keeps_unknown_operands_or_gates_unclaimed(text):
    assert parse_effect_body(text) is None
