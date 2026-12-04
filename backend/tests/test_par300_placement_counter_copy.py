"""Placement references retain the event's kind, quantity and placing player."""

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue, build_effects
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.game.events import EventType, GameEvent
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.catalogue.object_trigger_head import parse_object_trigger_head
from mtg_analyzer.parser.oracle.segmenter import segment_line, parse_effect_body
from mtg_analyzer.parser.oracle.spec import ParserProvenance
from tests.support.card_cache import get_cached_card
from tests.test_par138_counters_put_trigger import _engine, _bf, _card


COPY = ('Whenever an opponent puts one or more counters on a creature they control, '
        'they put the same number and kind of counters on this creature.')


def segment(text):
    return segment_line(text, allow_spell_effect=False, provenance=ParserProvenance())


@pytest.mark.parametrize('name', ['Bold Plagiarist', 'Aragorn, Company Leader', 'Captain Marvel, Apex Avenger'])
def test_real_placement_copy_cards_are_modeled_and_bind(name):
    card = get_cached_card(name)
    parsed = parse_oracle(card)
    assert parsed.modeled, parsed.unclaimed
    source = _bf(_engine(), card)
    assert source.triggered_abilities


@pytest.mark.parametrize('kind', ['+1/+1', '+2/+2', 'first strike', 'charge'])
def test_copy_reads_the_placement_instead_of_the_recipients_current_counters(kind):
    engine = _engine()
    source = _bf(engine, _card('Copy', COPY))
    donor = _bf(engine, _card('Donor'), 'p2')
    donor.counters[kind] = 4
    engine.rules.add_counters(donor, 2, kind, source=donor)
    engine.rules.add_counters(donor, -6, kind)
    engine.resolve_until_stable()
    assert source.counters == {kind: 2}


@pytest.mark.parametrize('placer,recipient', [('p1', 'p1'), ('p1', 'p2'), ('p2', 'p1')])
def test_opponent_and_their_own_creature_are_separate_requirements(placer, recipient):
    engine = _engine()
    source = _bf(engine, _card('Copy', COPY))
    donor = _bf(engine, _card('Donor'), recipient)
    cause = _bf(engine, _card('Cause'), placer)
    engine.rules.add_counters(donor, 2, 'charge', source=cause)
    engine.resolve_until_stable()
    assert not source.counters


def test_copy_keeps_the_original_placing_player_for_further_triggers():
    engine = _engine()
    source = _bf(engine, _card('Copy', COPY))
    donor = _bf(engine, _card('Donor'), 'p2')
    engine.rules.add_counters(donor, 3, 'charge', source=donor)
    engine.resolve_until_stable()
    copied = [e for e in engine.state.event_log if e.type == EventType.COUNTER
              and e.get('target_id') == source.instance_id]
    assert len(copied) == 1
    assert copied[0]['source_controller_id'] == 'p2'
    assert source.counters == {'charge': 3}


def test_placement_copy_survives_clone_with_trigger_on_stack():
    engine = _engine()
    source = _bf(engine, _card('Copy', COPY))
    donor = _bf(engine, _card('Donor'), 'p2')
    engine.rules.add_counters(donor, 3, 'charge', source=donor)
    engine.rules.put_triggers_on_stack()
    clone = GameEngine(engine.state.clone())
    clone.resolve_until_stable()
    assert clone.state.find_object(source.instance_id).counters == {'charge': 3}
    assert not source.counters


def test_blinked_source_does_not_receive_its_old_trigger_counters():
    engine = _engine()
    source = _bf(engine, _card('Copy', COPY))
    donor = _bf(engine, _card('Donor'), 'p2')
    engine.rules.add_counters(donor, 3, 'charge', source=donor)
    engine.rules.put_triggers_on_stack()
    engine.rules.blink(source)
    engine.resolve_until_stable()
    assert not source.counters


def test_event_references_are_not_free_standing_effects():
    for text in ['put the same number and kind of counters on ~',
                 'put 1 of each of those kinds of counters on target creature']:
        assert parse_effect_body(text) is None
        assert not segment('whenever ~ attacks, ' + text).claimed


def test_one_of_each_copies_one_and_excludes_the_source_from_optional_targets():
    engine = _engine()
    source = _bf(engine, _card('Copy', ''))
    target = _bf(engine, _card('Recipient'))
    parsed = segment('whenever you put 1 or more counters on ~, '
                           'put 1 of each of those kinds of counters on up to 1 other target creature')
    assert parsed.claimed
    effect, = build_effects(parsed.spec.effects, source)
    assert effect.target_spec.optional
    assert effect.target_spec.exclude_source
    engine.rules.context.trigger_event = GameEvent(EventType.COUNTER, kind='first strike', amount=3)
    effect.apply(engine.rules.context, [target])
    assert target.counters == {'first strike': 1}


def test_placing_actor_grammar_fails_closed_for_unknown_relations():
    assert parse_object_trigger_head('an opponent puts 1 or more counters on a creature their team controls') is None


def test_simultaneous_kinds_make_one_copy_trigger_and_retain_all_quantities():
    engine = _engine()
    source = _bf(engine, _card('Copy', COPY))
    donor = _bf(engine, _card('Donor'), 'p2')
    with engine.state.simultaneous():
        engine.rules.add_counters(donor, 2, 'charge', source=donor)
        engine.rules.add_counters(donor, 3, 'first strike', source=donor)
    engine.rules.put_triggers_on_stack()
    assert len(engine.state.stack) == 1
    engine.resolve_until_stable()
    assert source.counters == {'charge': 2, 'first strike': 3}
    copied = [e for e in engine.state.event_log if e.type == EventType.COUNTERS_PLACED
              and e.get('target_id') == source.instance_id]
    assert len(copied) == 1
    assert copied[0].get('counters') == source.counters


def test_simultaneous_different_recipients_make_separate_copy_triggers():
    engine = _engine()
    source = _bf(engine, _card('Copy', COPY))
    donors = [_bf(engine, _card(name), 'p2') for name in ['First', 'Second']]
    with engine.state.simultaneous():
        for donor in donors:
            engine.rules.add_counters(donor, 2, 'charge', source=donor)
    engine.rules.put_triggers_on_stack()
    assert len(engine.state.stack) == 2
    engine.resolve_until_stable()
    assert source.counters == {'charge': 4}


@pytest.mark.parametrize('type_line', ['Creature — Kree', 'Creature — Shapeshifter'])
def test_captain_does_not_trigger_for_a_kree_or_another_krees_counters(type_line):
    engine = _engine()
    captain = _bf(engine, get_cached_card('Captain Marvel, Apex Avenger'))
    donor = _bf(engine, _card('Donor', type_line=type_line,
                            oracle_text='' if 'Kree' in type_line else 'Changeling',
                            keywords=[] if 'Kree' in type_line else ['Changeling']))
    engine.rules.add_counters(donor, 2, 'charge', source=captain)
    engine.resolve_until_stable()
    assert not captain.counters and engine.state.pending_choice is None


@pytest.mark.parametrize('decline', [False, True])
def test_captain_can_accept_or_decline_copying_a_non_kree_placement(decline):
    engine = _engine()
    captain = _bf(engine, get_cached_card('Captain Marvel, Apex Avenger'))
    donor = _bf(engine, _card('Donor'))
    engine.rules.add_counters(donor, 2, 'charge', source=captain)
    engine.resolve_until_stable()
    assert engine.state.pending_choice['kind'] == 'trigger_target'
    engine.resolve_pending_choice('decline' if decline else 'do')
    engine.resolve_until_stable()
    assert captain.counters == ({} if decline else {'charge': 2})


def test_captain_rechecks_the_recipients_subtype_at_resolution():
    engine = _engine()
    captain = _bf(engine, get_cached_card('Captain Marvel, Apex Avenger'))
    donor = _bf(engine, _card('Donor'))
    engine.rules.add_counters(donor, 2, 'charge', source=captain)
    engine.rules.put_triggers_on_stack()
    engine.rules.resolve_choice('do')
    # A characteristic change while the triggered ability waits on the stack.
    donor.card.type_line = 'Creature — Kree'
    engine.resolve_until_stable()
    assert not captain.counters


def test_captain_sees_subtypes_that_the_new_counters_make_active():
    from mtg_analyzer.game.effects.core import StaticAbility

    engine = _engine()
    captain = _bf(engine, get_cached_card('Captain Marvel, Apex Avenger'))
    donor = _bf(engine, _card('Donor'))
    donor.static_effects.append(StaticAbility('type', affects='self', source=donor, params={
        'add_subtypes': ['Kree'],
        'active_if': {'kind': 'source_counters', 'counter': 'charge', 'min': 1},
    }))
    engine.recompute_continuous_effects()
    engine.rules.add_counters(donor, 2, 'charge', source=captain)
    assert not engine.rules.pending_triggers
    engine.resolve_until_stable()
    assert engine.state.pending_choice is None and not captain.counters


def test_placement_triggers_see_a_recipient_the_new_counters_turn_into_a_creature():
    from mtg_analyzer.game.effects.core import StaticAbility
    from tests.test_par300_counter_operations import board

    engine = _engine()
    captain = _bf(engine, get_cached_card('Captain Marvel, Apex Avenger'))
    donor = board(engine, 'Machine', type_line='Artifact')
    donor.static_effects.append(StaticAbility('type', affects='self', source=donor, params={
        'add_types': ['creature'],
        'active_if': {'kind': 'source_counters', 'counter': 'charge', 'min': 1},
    }))
    engine.recompute_continuous_effects()
    assert not donor.is_creature
    engine.rules.add_counters(donor, 2, 'charge', source=captain)
    assert len(engine.rules.pending_triggers) == 1


def test_captain_uses_last_known_subtypes_after_the_recipient_leaves():
    engine = _engine()
    captain = _bf(engine, get_cached_card('Captain Marvel, Apex Avenger'))
    donor = _bf(engine, _card('Donor'))
    engine.rules.add_counters(donor, 2, 'charge', source=captain)
    engine.rules.put_triggers_on_stack()
    engine.rules.resolve_choice('do')
    engine.rules.blink(donor)
    donor.card = _card('New visit', type_line='Creature — Kree')
    engine.resolve_until_stable()
    assert captain.counters == {'charge': 2}


def test_unknown_subtype_in_a_counter_copy_condition_is_not_claimed():
    assert not segment('whenever you put 1 or more counters on another creature, '
                       "if it's not a madeupcreaturetype, you may put the same number and kind of counters on ~").claimed


def test_aragorn_chooses_one_recipient_for_every_simultaneously_placed_kind():
    engine = _engine()
    aragorn = _bf(engine, get_cached_card('Aragorn, Company Leader'))
    recipient = _bf(engine, _card('Recipient'))
    with engine.state.simultaneous():
        engine.rules.add_counters(aragorn, 2, 'charge', source=aragorn)
        engine.rules.add_counters(aragorn, 3, 'first strike', source=aragorn)
    engine.resolve_until_stable()
    frame = engine.state.pending_choice
    assert frame['kind'] == 'trigger_target'
    assert str(aragorn.instance_id) not in {option['id'] for option in frame['options']}
    engine.resolve_pending_choice(str(recipient.instance_id))
    assert recipient.counters == {'charge': 1, 'first strike': 1}
    assert engine.state.pending_choice is None


def test_aragorn_can_decline_his_optional_recipient():
    engine = _engine()
    aragorn = _bf(engine, get_cached_card('Aragorn, Company Leader'))
    recipient = _bf(engine, _card('Recipient'))
    engine.rules.add_counters(aragorn, 2, 'charge', source=aragorn)
    engine.resolve_until_stable()
    engine.resolve_pending_choice('decline')
    assert not recipient.counters


def test_copy_resumes_remaining_kinds_after_replacement_order_and_clone():
    engine = _engine()
    source = _bf(engine, _card('Copy', COPY))
    donor = _bf(engine, _card('Donor'), 'p2')
    with engine.state.simultaneous():
        engine.rules.add_counters(donor, 2, '+1/+1', source=donor)
        engine.rules.add_counters(donor, 1, 'flying', source=donor)
    for name in ['Hardened Scales', 'Branching Evolution']:
        _bf(engine, get_cached_card(name))
    engine.resolve_until_stable()
    assert engine.state.pending_choice['kind'] == 'replacement_order'
    clone = GameEngine(engine.state.clone())
    for branch in [engine, clone]:
        frame = branch.state.pending_choice
        branch.resolve_pending_choice(frame['options'][0]['id'])
        assert branch.state.pending_choice is None and not branch.state._batch_hold
        copied = branch.state.find_object(source.instance_id)
        assert copied.counters['+1/+1'] in (5, 6)
        assert copied.counters['flying'] == 1
        events = [e for e in branch.state.event_log if e.type == EventType.COUNTERS_PLACED
                  and e.get('target_id') == source.instance_id]
        assert events[-1].get('counters') == copied.counters


def test_real_compound_counter_spell_is_one_simultaneous_placement():
    from tests.support.star_trek import game, cast, vanilla, on_battlefield

    engine, player, _ = game('Unexpected Fangs')
    recipient = vanilla(engine, 'p1', 'Recipient')
    copier = on_battlefield(engine, 'p2', 'Bold Plagiarist')
    spell, = player.hand
    cast(engine, player, spell, targets=[recipient])
    assert recipient.counters == copier.counters == {'+1/+1': 1, 'lifelink': 1}
    placements = [event for event in engine.state.event_log if event.type == EventType.COUNTERS_PLACED
                  and event.get('target_id') == recipient.instance_id]
    assert len(placements) == 1
    assert placements[0].get('counters') == recipient.counters


def test_compound_kinds_under_a_group_head_all_follow_the_firing_creature():
    engine = _engine()
    source = _bf(engine, _card('Watcher', 'Whenever another creature you control enters, '
                               'put a +1/+1 counter and a flying counter on it.'))
    recipient = _bf(engine, _card('Newcomer'))
    engine.state.fire_event(GameEvent(EventType.ENTERS_BATTLEFIELD,
                                      instance_id=recipient.instance_id,
                                      controller_id='p1', object_types=['creature']))
    engine.resolve_until_stable()
    assert recipient.counters == {'+1/+1': 1, 'flying': 1}
    assert not source.counters
    placements = [event for event in engine.state.event_log if event.type == EventType.COUNTERS_PLACED
                  and event.get('target_id') == recipient.instance_id]
    assert len(placements) == 1


def test_real_compound_counter_spell_retains_its_target_across_replacement_choice_and_clone():
    from tests.support.star_trek import game, cast, vanilla, on_battlefield

    engine, player, _ = game('Unexpected Fangs')
    recipient = vanilla(engine, 'p1', 'Recipient')
    copier = on_battlefield(engine, 'p2', 'Bold Plagiarist')
    for name in ['Hardened Scales', 'Branching Evolution']:
        on_battlefield(engine, 'p1', name)
    spell, = player.hand
    cast(engine, player, spell, targets=[recipient])
    assert engine.state.pending_choice['kind'] == 'replacement_order'
    clone = GameEngine(engine.state.clone())
    for branch in [engine, clone]:
        frame = branch.state.pending_choice
        branch.resolve_pending_choice(frame['options'][0]['id'])
        first = branch.state.find_object(recipient.instance_id)
        second = branch.state.find_object(copier.instance_id)
        assert first.counters == second.counters
        assert first.counters['+1/+1'] in (3, 4) and first.counters['lifelink'] == 1
        assert branch.state.pending_choice is None and not branch.state._batch_hold
        placements = [event for event in branch.state.event_log if event.type == EventType.COUNTERS_PLACED
                      and event.get('target_id') == recipient.instance_id]
        assert len(placements) == 1


def test_separate_counter_instructions_keep_separate_placement_events():
    from mtg_analyzer.game.effects.core import _apply_effects_partitioned

    engine = _engine()
    source, recipient = _bf(engine, _card('Spell')), _bf(engine, _card('Recipient'))
    effects = build_effects(parse_effect_body(
        'put a +1/+1 counter on target creature. then put a flying counter on it'), source)
    _apply_effects_partitioned(effects, engine.rules.context, [recipient], None, source=source)
    placements = [event for event in engine.state.event_log if event.type == EventType.COUNTERS_PLACED
                  and event.get('target_id') == recipient.instance_id]
    assert len(placements) == 2
