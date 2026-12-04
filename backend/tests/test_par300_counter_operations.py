"""PAR-300: counter kinds and independently scoped conjunctive placement."""

import pytest

from mtg_analyzer.game.binding.core import bind_from_catalogue, build_effects
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.catalogue.handlers import match_clause
from mtg_analyzer.parser.oracle.segmenter import parse_effect_body


def game():
    return GameEngine.new_game(
        [('p1', 'Alice', []), ('p2', 'Bob', [])], starting_hand=0,
    )


def board(engine, name='Bear', owner='p1', type_line='Creature — Bear', text=''):
    card = Card(
        id=name, name=name, type_line=type_line, oracle_text=text,
        is_creature='Creature' in type_line, is_instant=type_line == 'Instant',
        power=6 if 'Creature' in type_line else None,
        toughness=6 if 'Creature' in type_line else None,
    )
    obj = GameObject(card, owner_id=owner, zone=Zone.BATTLEFIELD)
    engine.state.add_to_battlefield(obj)
    return obj


@pytest.mark.parametrize('recipients', [
    'any number of target creatures', '1 or 2 target creatures',
    'up to 2 target creatures',
])
@pytest.mark.parametrize('kind', ['-2/-1', '+0/+1', '+2/+2'])
def test_distribution_preserves_counter_identity(recipients, kind):
    spec, = match_clause(f'distribute 2 {kind} counters among {recipients}')
    assert spec.type == 'add_counters'
    assert spec.params['kind'] == kind
    assert spec.params['count'] == 2
    assert spec.params['divided']


def test_contagion_is_modeled_and_its_counters_have_the_correct_pt():
    engine = game()
    source = board(engine, 'Contagion', type_line='Instant', text=(
        'You may pay 1 life and exile a black card from your hand rather than pay this spell\'s mana cost.\n'
        'Distribute two -2/-1 counters among one or two target creatures.'
    ))
    assert parse_oracle(source.card).modeled
    bind_from_catalogue(source)
    assert source.spell_effects
    first, second = board(engine, 'First'), board(engine, 'Second')
    effect, = source.spell_effects
    effect.division = [1, 1]
    effect.apply(engine.rules.context, [first, second])
    engine.recompute_continuous_effects()
    assert first.counters == second.counters == {'-2/-1': 1}
    assert (first.power, first.toughness) == (4, 5)


@pytest.mark.parametrize('amount', ['a', '5'])
def test_elided_put_keeps_each_groups_counter_kind_and_amount(amount):
    specs = parse_effect_body(
        f'put {amount} +1/+1 counters on each creature you control and '
        f'{amount} loyalty counters on each other planeswalker you control'
    )
    assert specs is not None
    engine = game()
    source = board(engine, 'Ajani', type_line='Planeswalker — Ajani')
    ally = board(engine, 'Ally')
    walker = board(engine, 'Other walker', type_line='Planeswalker — Jace')
    enemy = board(engine, 'Enemy', owner='p2')
    for effect in build_effects(specs, source):
        effect.apply(engine.rules.context)
    n = 1 if amount == 'a' else 5
    assert ally.counters == {'+1/+1': n}
    assert walker.counters == {'loyalty': n}
    assert not source.counters and not enemy.counters


@pytest.mark.parametrize('text', [
    'put a +1/+1 counter on each creature you control and a mystery counter on each wizard in your sideboard',
    'distribute 2 -2/-1 counters among 1 or 2 target players',
    'distribute 2 -2/-1 counters among 1 or 2 target creatures and draw a card',
])
def test_counter_operations_fail_closed(text):
    assert match_clause(text) is None
    if 'sideboard' in text:
        assert parse_effect_body(text) is None


def move_group(engine, source, text):
    specs = parse_effect_body(text)
    assert specs is not None
    effect, = build_effects(specs, source)
    assert effect.target_spec is None
    effect.apply(engine.rules.context)


def allocate(engine, donor, recipient, count=1):
    for _ in range(count):
        frame = engine.state.pending_choice
        pair_id = next(str(i) for i, pair in enumerate(frame['pairs'])
                       if pair['from'][0] == donor.instance_id and pair['to'][0] == recipient.instance_id)
        engine.resolve_pending_choice(pair_id)


def test_group_to_source_moves_only_chosen_counters_and_never_targets():
    engine = game()
    source, first, second = board(engine, 'Marauder'), board(engine, 'First'), board(engine, 'Second')
    enemy = board(engine, 'Enemy', owner='p2')
    first.counters.update({'+1/+1': 3, 'charge': 1})
    second.counters['+1/+1'] = enemy.counters['+1/+1'] = 2
    move_group(engine, source, 'move any number of +1/+1 counters from other permanents you control onto ~')
    assert {pair['from'][0] for pair in engine.state.pending_choice['pairs']} == {first.instance_id, second.instance_id}
    allocate(engine, first, source, 2)
    allocate(engine, second, source)
    assert not source.counters  # the allocation does not perform partial moves
    engine.resolve_pending_choice('done')
    assert source.counters == {'+1/+1': 3}
    assert first.counters == {'+1/+1': 1, 'charge': 1}
    assert second.counters == {'+1/+1': 1} and enemy.counters == {'+1/+1': 2}


def test_source_to_group_can_split_and_leave_counters_on_source():
    engine = game()
    source, first, second = board(engine, 'Ancient'), board(engine, 'First'), board(engine, 'Second', owner='p2')
    source.counters['+1/+1'] = 5
    move_group(engine, source, 'move any number of +1/+1 counters from ~ onto other creatures')
    allocate(engine, source, first, 2)
    allocate(engine, source, second)
    engine.resolve_pending_choice('done')
    assert source.counters == first.counters == {'+1/+1': 2}
    assert second.counters == {'+1/+1': 1}


def test_group_move_cannot_finish_before_its_mandatory_minimum():
    engine = game()
    source, recipient = board(engine, 'Source'), board(engine, 'Recipient')
    source.counters['+1/+1'] = 2
    move_group(engine, source, 'move 1 or more +1/+1 counters from ~ onto other creatures')
    assert 'done' not in {option['id'] for option in engine.state.pending_choice['options']}
    with pytest.raises(ValueError):
        engine.resolve_pending_choice('done')
    assert engine.state.pending_choice is not None
    assert source.counters == {'+1/+1': 2} and not recipient.counters
    allocate(engine, source, recipient)
    engine.resolve_pending_choice('done')
    assert source.counters == recipient.counters == {'+1/+1': 1}


def test_group_move_can_choose_zero_and_resumes_after_cloning():
    engine = game()
    source, recipient = board(engine, 'Ancient'), board(engine, 'Recipient')
    source.counters['+1/+1'] = 3
    move_group(engine, source, 'move any number of +1/+1 counters from ~ onto other creatures')
    cloned = engine.state.clone()
    engine.resolve_pending_choice('done')
    assert source.counters == {'+1/+1': 3} and not recipient.counters
    # Resume the saved selection independently in a new engine.
    other = GameEngine(cloned)
    allocate(other, source, recipient)
    other.resolve_pending_choice('done')
    assert cloned.find_object(source.instance_id).counters == {'+1/+1': 2}
    assert cloned.find_object(recipient.instance_id).counters == {'+1/+1': 1}
    assert source.counters == {'+1/+1': 3}


def test_group_move_does_not_follow_a_recipient_through_a_zone_change():
    engine = game()
    source, recipient = board(engine, 'Ancient'), board(engine, 'Recipient')
    source.counters['+1/+1'] = 3
    move_group(engine, source, 'move any number of +1/+1 counters from ~ onto other creatures')
    allocate(engine, source, recipient)
    recipient.zone_incarnation += 2
    engine.resolve_pending_choice('done')
    assert source.counters == {'+1/+1': 3} and not recipient.counters


@pytest.mark.parametrize('name,text', [
    ('Aetherborn Marauder', 'Flying, lifelink\nWhen this creature enters, move any number of +1/+1 counters from other permanents you control onto this creature.'),
    ('Forgotten Ancient', 'Whenever a player casts a spell, you may put a +1/+1 counter on this creature.\nAt the beginning of your upkeep, you may move any number of +1/+1 counters from this creature onto other creatures.'),
])
def test_real_group_move_cards_parse(name, text):
    source = board(game(), name, text=text)
    assert parse_oracle(source.card).modeled


@pytest.mark.parametrize('text', [
    'move counters from ~ onto other creatures',
    'move any number of +1/+1 counters from cards in your graveyard onto ~',
    'move any number of +1/+1 counters from target creature onto other creatures',
    'move any number of +1/+1 counters from other permanents you control onto target player',
])
def test_unknown_group_moves_stay_unclaimed(text):
    assert match_clause(text) is None


def test_target_player_controls_the_group_not_the_counters_controller():
    from mtg_analyzer.game.targeting import legal_targets

    engine = game()
    source, own, enemy = board(engine, 'Source'), board(engine, 'Own'), board(engine, 'Enemy', owner='p2')
    specs = parse_effect_body('put a -1/-1 counter on each creature target player controls')
    assert specs is not None
    effect, = build_effects(specs, source)
    assert effect.target_spec.kind == 'player'
    assert {t['player_id'] for t in legal_targets(engine.state, 'p1', effect.target_spec, source=source)} == {'p1', 'p2'}
    effect.apply(engine.rules.context, [engine.state.player_by_id('p2')])
    assert enemy.counters == {'-1/-1': 1}
    assert not source.counters and not own.counters


def test_lore_placement_crosses_every_saga_chapter():
    from mtg_analyzer.models.game.events import EventType

    engine = game()
    source = board(engine, 'Source')
    saga = board(engine, 'Saga', type_line='Enchantment — Saga', text='I, II, III — You gain 1 life.')
    assert saga.counters == {'lore': 1}  # its normal entry already crossed chapter I
    seen = []
    engine.state.subscribe(lambda event: seen.append(event.get('chapter'))
                           if event.type == EventType.SAGA_CHAPTER else None)
    specs = parse_effect_body('put 2 lore counters on target saga you control')
    assert specs is not None
    for effect in build_effects(specs, source):
        effect.apply(engine.rules.context, [saga])
    assert saga.counters == {'lore': 3}
    assert seen == [2, 3]


def test_each_existing_counter_kind_adds_one_including_player_poison():
    engine = game()
    source, permanent = board(engine, 'Source'), board(engine, 'Permanent')
    permanent.counters.update({'charge': 3, '+1/+1': 2, 'class_level': 4})
    player = engine.state.player_by_id('p2')
    player.poison = 2
    player.counters['energy'] = 3
    specs = parse_effect_body('for each kind of counter on target permanent or player, give that permanent or player another counter of that kind')
    assert specs is not None
    effect, = build_effects(specs, source)
    effect.apply(engine.rules.context, [permanent])
    assert permanent.counters == {'charge': 4, '+1/+1': 3, 'class_level': 4}
    effect.apply(engine.rules.context, [player])
    assert player.poison == 3 and player.counters['energy'] == 4


def test_choice_of_existing_counter_kind_changes_only_that_kind():
    engine = game()
    source, target = board(engine, 'Module'), board(engine, 'Recipient')
    target.counters.update({'charge': 3, '+1/+1': 2})
    specs = parse_effect_body('choose a counter on target permanent or player. give that permanent or player another counter of that kind')
    assert specs is not None
    effect, = build_effects(specs, source)
    effect.apply(engine.rules.context, [target])
    assert engine.state.pending_choice['kind'] == 'existing_counter_kind'
    engine.resolve_pending_choice('charge')
    assert target.counters == {'charge': 4, '+1/+1': 2}


def test_each_existing_kind_has_an_independent_add_or_remove_choice():
    engine = game()
    source, target = board(engine, 'Hauler'), board(engine, 'Recipient')
    target.counters.update({'charge': 3, '+1/+1': 2})
    specs = parse_effect_body('for each kind of counter on target permanent, put another counter of that kind on it or remove 1 from it')
    assert specs is not None
    effect, = build_effects(specs, source)
    effect.apply(engine.rules.context, [target])
    assert engine.state.pending_choice['counter_kind'] == '+1/+1'
    engine.resolve_pending_choice('add')
    assert engine.state.pending_choice['counter_kind'] == 'charge'
    engine.resolve_pending_choice('remove')
    assert not engine.state.pending_choice
    assert target.counters == {'charge': 2, '+1/+1': 3}


def test_permanent_or_player_targets_include_lands_and_self_but_not_spells():
    from mtg_analyzer.game.targeting import TargetSpec, legal_targets

    engine = game()
    source = board(engine, 'Source')
    land = board(engine, 'Land', type_line='Land')
    offered = legal_targets(engine.state, 'p1', TargetSpec(kind='permanent_or_player'), source=source)
    assert {t['instance_id'] for t in offered if 'instance_id' in t} == {source.instance_id, land.instance_id}
    assert {t['player_id'] for t in offered if 'player_id' in t} == {'p1', 'p2'}


@pytest.mark.parametrize('name', [
    'Animation Module', 'Skyship Plunderer', 'Maulfist Revolutionary',
    'Quarry Hauler', "Dramatist's Puppet", 'Powerful Broker',
    'Keldon Warcaller', 'Myth Realized',
    'Aetherborn Marauder', 'Forgotten Ancient', 'Contagion',
    'Brokers Ascendancy',
])
def test_cached_counter_family_cards_are_modeled(name):
    from tests.support.card_cache import get_cached_card

    card = get_cached_card(name)
    assert card is not None, name
    result = parse_oracle(card)
    assert result.modeled, (name, result.unclaimed)


def test_satsukis_counter_ability_is_claimed_independently_of_its_modal_return():
    from tests.support.card_cache import get_cached_card

    result = parse_oracle(get_cached_card('Satsuki, the Living Lore'))
    assert any(spec.ability_kind == 'activated' and any(
        effect.type == 'add_counters' and effect.params.get('kind') == 'lore'
        for effect in spec.effects
    ) for spec in result.specs)


def test_symmetric_pt_counter_is_not_interchangeable_with_plus_one_counters():
    engine = game()
    source, target = board(engine, 'Source'), board(engine, 'Recipient')
    specs = parse_effect_body('put a +2/+2 counter on target creature')
    for effect in build_effects(specs, source):
        effect.apply(engine.rules.context, [target])
    assert target.counters == {'+2/+2': 1}
    engine.recompute_continuous_effects()
    assert (target.power, target.toughness) == (8, 8)
    for effect in build_effects(parse_effect_body('remove a +1/+1 counter from target creature'), source):
        effect.apply(engine.rules.context, [target])
    assert target.counters == {'+2/+2': 1}
    for effect in build_effects(parse_effect_body('move a +2/+2 counter from target creature onto ~'), source):
        effect.apply(engine.rules.context, [target])
    assert source.counters == {'+2/+2': 1} and not target.counters


@pytest.mark.parametrize('kind', ['reach', 'flying', 'indestructible', '+2/+2'])
def test_counter_placement_on_each_created_token_uses_the_same_kind_vocabulary(kind):
    from mtg_analyzer.game.effects.core import _apply_effects_partitioned

    engine = game()
    source = board(engine, 'Source')
    text = f'create 2 1/1 green saproling creature tokens. put a {kind} counter on each of them'
    specs = parse_effect_body(text)
    assert specs is not None
    _apply_effects_partitioned(build_effects(specs, source), engine.rules.context, None, None, source=source)
    tokens = [obj for obj in engine.state.permanents() if obj.is_token]
    assert len(tokens) == 2
    assert all(obj.counters == {kind: 1} for obj in tokens)
    assert not source.counters


def test_each_of_them_still_requires_an_antecedent():
    assert parse_effect_body('put a reach counter on each of them') is None


def test_unnamed_group_moves_allow_each_kind_without_converting_the_counter():
    engine = game()
    source, donor = board(engine, 'Ooze'), board(engine, 'Donor')
    donor.counters.update({'charge': 2, '+2/+2': 1})
    move_group(engine, source, 'move any number of counters from other creatures you control onto ~')
    frame = engine.state.pending_choice
    assert {pair['counter_kind'] for pair in frame['pairs']} == {'charge', '+2/+2'}
    pair_id = next(str(i) for i, pair in enumerate(frame['pairs']) if pair['counter_kind'] == '+2/+2')
    engine.resolve_pending_choice(pair_id)
    engine.resolve_pending_choice('done')
    assert source.counters == {'+2/+2': 1} and donor.counters == {'charge': 2}


def test_mandatory_group_move_takes_all_named_counters_without_a_choice():
    engine = game()
    source, own, enemy = board(engine, 'Cannibal'), board(engine, 'Own'), board(engine, 'Enemy', owner='p2')
    own.counters.update({'+1/+1': 2, 'charge': 1})
    enemy.counters['+1/+1'] = 3
    move_group(engine, source, 'move all +1/+1 counters from all creatures onto ~')
    assert not engine.state.pending_choice
    assert source.counters == {'+1/+1': 5}
    assert own.counters == {'charge': 1} and not enemy.counters


def test_typed_removal_choice_counts_only_the_requested_kind():
    engine = game()
    source, target = board(engine, 'Mine'), board(engine, 'Artifact', type_line='Artifact')
    target.counters.update({'charge': 2, '+1/+1': 5})
    specs = parse_effect_body('remove up to 4 charge counters from target noncreature artifact')
    assert specs is not None
    effect, = build_effects(specs, source)
    effect.apply(engine.rules.context, [target])
    assert engine.state.pending_choice['max'] == 2
    engine.resolve_pending_choice('1')
    assert not engine.state.pending_choice
    assert target.counters == {'charge': 1, '+1/+1': 5}


def test_x_removal_uses_the_announced_value_on_each_real_activation():
    engine = game()
    source = board(engine, 'Parasite', text='{X}{B/P}: Remove up to X counters from target permanent.')
    assert parse_oracle(source.card).modeled
    bind_from_catalogue(source)
    target = board(engine, 'Recipient')
    target.counters['charge'] = 7
    player = engine.state.player_by_id('p1')
    player.mana_pool.add_many({'B': 3, 'C': 10})
    for x in (2, 1):
        engine.activate_ability(player, source, 0, [target], x=x)
        engine.rules.resolve_top_of_stack()
        assert engine.state.pending_choice['max'] == x
        engine.resolve_pending_choice(str(x))
    assert target.counters == {'charge': 4}


def test_x_can_remove_zero_named_counters_and_twice_x_has_its_own_amount():
    engine = game()
    source, target = board(engine, 'Source'), board(engine, 'Recipient')
    target.counters['loyalty'] = 6
    for text, x, remaining in [
        ('remove x loyalty counters from target planeswalker', 0, 6),
        ('remove twice x loyalty counters from target planeswalker', 2, 2),
    ]:
        specs = parse_effect_body(text)
        assert specs is not None
        effect, = build_effects(specs, source)
        engine.rules._substitute_x([effect], x)
        effect.apply(engine.rules.context, [target])
        assert target.counters['loyalty'] == remaining


def test_unnamed_self_removal_retains_the_counter_kind_choice():
    engine = game()
    source = board(engine, 'Source')
    source.counters.update({'charge': 2, 'oil': 1})
    specs = parse_effect_body('remove a counter from ~')
    effect, = build_effects(specs, source)
    effect.apply(engine.rules.context)
    assert {option['id'] for option in engine.state.pending_choice['options']} == {'charge', 'oil'}
    engine.resolve_pending_choice('oil')
    assert source.counters == {'charge': 2}


def test_removal_choice_does_not_follow_the_target_through_blink():
    engine = game()
    source, target = board(engine, 'Source'), board(engine, 'Recipient')
    target.counters['charge'] = 3
    specs = parse_effect_body('remove up to 2 counters from target permanent')
    effect, = build_effects(specs, source)
    effect.apply(engine.rules.context, [target])
    target.zone_incarnation += 2
    engine.resolve_pending_choice('2')
    assert target.counters == {'charge': 3}


@pytest.mark.parametrize('type_line,expected', [('Creature — Bear', 0), ('Planeswalker — Jace', 1)])
def test_subsystem_counter_pronoun_names_the_previous_target(type_line, expected):
    from mtg_analyzer.game.effects.core import _apply_effects_partitioned

    engine = game()
    source, target = board(engine, 'Teyo'), board(engine, 'Recipient', type_line=type_line)
    specs = parse_effect_body("target permanent you control gains hexproof until end of turn. put a loyalty counter on it if it's a planeswalker")
    assert specs is not None
    _apply_effects_partitioned(build_effects(specs, source), engine.rules.context, [target], None, source=source)
    assert target.counters.get('loyalty', 0) == expected
    assert not source.counters


@pytest.mark.parametrize('word_order', ['before', 'after'])
@pytest.mark.parametrize('verb,prep,expected', [('put', 'on', 16), ('remove', 'from', 4)])
def test_counter_characteristic_amounts_compose_kind_verb_and_word_order(word_order, verb, prep, expected):
    from mtg_analyzer.parser.oracle.catalogue.clause_reading import ClauseReading

    engine = game()
    source, referent = board(engine, 'Source', type_line='Planeswalker — Jace'), board(engine, 'Referent')
    source.counters['loyalty'] = 10
    characteristic = "equal to that creature's power"
    tail = f'{characteristic} {prep} ~' if word_order == 'before' else f'{prep} ~ {characteristic}'
    text = f'{verb} a number of loyalty counters {tail}'
    specs = parse_effect_body(text, reading=ClauseReading(previous_subject=True))
    assert specs is not None, text
    engine.rules.context.previous_targets = [referent]
    for effect in build_effects(specs, source):
        effect.apply(engine.rules.context)
    assert source.counters['loyalty'] == expected
    assert not referent.counters


def test_counter_characteristic_amounts_do_not_reverse_the_operations_preposition():
    from mtg_analyzer.parser.oracle.catalogue.clause_reading import ClauseReading

    assert parse_effect_body("remove a number of loyalty counters on ~ equal to its power",
                             reading=ClauseReading(self_subject=True)) is None


def test_optional_counter_removal_target_remains_optional():
    engine = game()
    source = board(engine, 'Source')
    specs = parse_effect_body('remove up to 2 counters from up to 1 target permanent')
    assert specs is not None
    effect, = build_effects(specs, source)
    assert effect.target_spec.optional
    effect.apply(engine.rules.context, [])
    assert engine.state.pending_choice is None


def test_invalid_counter_kind_answer_keeps_the_choice_open_and_cloneable():
    engine = game()
    source, target = board(engine, 'Module'), board(engine, 'Recipient')
    target.counters['charge'] = 1
    specs = parse_effect_body('choose a counter on target permanent or player. give that permanent or player another counter of that kind')
    effect, = build_effects(specs, source)
    effect.apply(engine.rules.context, [target])
    with pytest.raises(ValueError):
        engine.resolve_pending_choice('unknown')
    assert engine.state.pending_choice['kind'] == 'existing_counter_kind'
    clone = GameEngine(engine.state.clone())
    clone.resolve_pending_choice('charge')
    assert clone.state.find_object(target.instance_id).counters == {'charge': 2}
    assert target.counters == {'charge': 1}


def test_class_level_storage_is_never_removed_doubled_or_proliferated_as_a_counter():
    from mtg_analyzer.game.effects.core import DoubleCountersOnTargetEffect, ProliferateEffect

    engine = game()
    source, target = board(engine, 'Source'), board(engine, 'Class', type_line='Enchantment — Class')
    target.counters.update({'class_level': 2, 'charge': 1})
    DoubleCountersOnTargetEffect(target_kind='permanent', source=source).apply(engine.rules.context, [target])
    assert target.counters == {'class_level': 2, 'charge': 2}
    effect, = build_effects(parse_effect_body('remove all counters from target permanent'), source)
    effect.apply(engine.rules.context, [target])
    assert target.counters == {'class_level': 2}
    ProliferateEffect(source=source).apply(engine.rules.context)
    assert engine.state.pending_choice is None  # there are no actual counters to choose


def test_class_level_does_not_make_an_unnamed_removal_choice_payable():
    engine = game()
    source = board(engine, 'Class', type_line='Enchantment — Class')
    source.counters['class_level'] = 2
    effect, = build_effects(parse_effect_body('remove a counter from ~'), source)
    effect.apply(engine.rules.context)
    assert engine.state.pending_choice is None
    assert source.counters == {'class_level': 2}


def test_targeted_move_does_not_remove_a_counter_when_placement_is_prohibited():
    from mtg_analyzer.game.effects.core import StaticAbility

    engine = game()
    source, donor, recipient = board(engine, 'Source'), board(engine, 'Donor'), board(engine, 'Recipient')
    donor.counters['+1/+1'] = 2
    recipient.static_effects.append(StaticAbility('counter_placement_prohibition', affects='self',
                                                    params={'counter_kind': '+1/+1'}, source=recipient))
    effect, = build_effects(parse_effect_body('move all +1/+1 counters from target creature onto another target creature'), source)
    effect.apply(engine.rules.context, [donor, recipient])
    assert donor.counters == {'+1/+1': 2} and not recipient.counters


def test_unnamed_targeted_move_lets_the_controller_choose_the_kind():
    engine = game()
    source, donor, recipient = board(engine, 'Source'), board(engine, 'Donor'), board(engine, 'Recipient')
    donor.counters.update({'charge': 2, '+1/+1': 1})
    effect, = build_effects(parse_effect_body('move a counter from target permanent you control onto another target permanent'), source)
    effect.apply(engine.rules.context, [donor, recipient])
    frame = engine.state.pending_choice
    choice_id = next(str(i) for i, kind in enumerate(frame['available']) if kind == '+1/+1')
    engine.resolve_pending_choice(choice_id)
    assert donor.counters == {'charge': 2} and recipient.counters == {'+1/+1': 1}


def test_one_or_more_moves_require_a_selection_and_preserve_unmoved_kinds():
    engine = game()
    source, recipient = board(engine, 'Goldberry'), board(engine, 'Recipient')
    source.counters.update({'charge': 2, '+1/+1': 1})
    effect, = build_effects(parse_effect_body('move 1 or more counters from ~ onto another target permanent you control'), source)
    effect.apply(engine.rules.context, [recipient])
    frame = engine.state.pending_choice
    assert 'done' not in {option['id'] for option in frame['options']}
    engine.resolve_pending_choice('0')
    assert 'done' in {option['id'] for option in engine.state.pending_choice['options']}
    engine.resolve_pending_choice('done')
    assert recipient.counters == {'charge': 1}
    assert source.counters == {'charge': 1, '+1/+1': 1}


def test_one_of_each_missing_counter_kind_leaves_existing_kinds_and_extra_copies():
    engine = game()
    source, donor = board(engine, 'Goldberry'), board(engine, 'Donor')
    source.counters['charge'] = 1
    donor.counters.update({'charge': 3, '+1/+1': 2, 'oil': 1})
    specs = parse_effect_body('move a counter of each kind not on ~ from another target permanent you control onto ~')
    assert specs is not None
    effect, = build_effects(specs, source)
    effect.apply(engine.rules.context, [donor])
    assert source.counters == {'charge': 1, '+1/+1': 1, 'oil': 1}
    assert donor.counters == {'charge': 3, '+1/+1': 1}


def test_targeted_move_substitutes_x_without_coercing_the_spec_at_binding():
    engine = game()
    source, recipient = board(engine, 'Source'), board(engine, 'Recipient')
    source.counters['+1/+1'] = 5
    effect, = build_effects(parse_effect_body('move x +1/+1 counters from ~ onto another target creature'), source)
    engine.rules._substitute_x([effect], 2)
    effect.apply(engine.rules.context, [recipient])
    assert source.counters == {'+1/+1': 3} and recipient.counters == {'+1/+1': 2}
