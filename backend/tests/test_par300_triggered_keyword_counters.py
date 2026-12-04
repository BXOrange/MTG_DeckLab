"""PAR-300: keyword counters grant abilities, including their triggers."""

import pytest

from mtg_analyzer.game import combat
from mtg_analyzer.game.binding.core import bind_from_catalogue, build_effects
from mtg_analyzer.game.game_engine import GameEngine
from mtg_analyzer.game.effects.core import StaticAbility
from mtg_analyzer.models.game.game_object import GameObject, Zone
from mtg_analyzer.parser.oracle import parse_oracle
from mtg_analyzer.parser.oracle.segmenter import parse_effect_body
from tests.support.card_cache import get_cached_card
from tests.support.star_trek import game as real_game, cast, vanilla, on_battlefield
from tests.test_par202_end_of_combat import _engine, _creature, _attack, _end_of_combat


@pytest.mark.parametrize('name', ['Emissary of Soulfire', 'Rot-Curse Rakshasa'])
def test_real_triggered_keyword_counter_cards_are_modeled(name):
    result = parse_oracle(get_cached_card(name))
    assert result.modeled, result.unclaimed


def test_exalted_counters_stack_with_printed_exalted_and_keep_trigger_identities():
    engine = _engine()
    host = _creature(engine, 'Host', oracle='Exalted', keywords=['Exalted'])
    attacker = _creature(engine, 'Attacker')
    host.counters['exalted'] = 2
    engine.recompute_continuous_effects()
    assert combat.keyword_instances(host, 'exalted') == 3
    identities = [id(ability) for ability in host._granted_triggered_abilities]
    engine.recompute_continuous_effects()
    assert [id(ability) for ability in host._granted_triggered_abilities] == identities
    _attack(engine, [attacker])
    engine.advance_step()  # finish the announcement before ATTACKS_ALONE
    engine.resolve_until_stable()
    assert (attacker.power, attacker.toughness) == (5, 8)


def test_exalted_counters_do_not_trigger_when_two_creatures_attack():
    engine = _engine()
    first, second = _creature(engine, 'First'), _creature(engine, 'Second')
    first.counters['exalted'] = 2
    engine.recompute_continuous_effects()
    _attack(engine, [first, second])
    engine.advance_step()
    engine.resolve_until_stable()
    assert first.power == second.power == 2


def test_moving_the_last_exalted_counter_moves_its_trigger_without_duplicates():
    engine = _engine()
    donor, recipient = _creature(engine, 'Donor'), _creature(engine, 'Recipient')
    donor.counters['exalted'] = 1
    engine.recompute_continuous_effects()
    effect, = build_effects(parse_effect_body(
        'move an exalted counter from target creature onto another target creature'), donor)
    effect.apply(engine.rules.context, [donor, recipient])
    engine.recompute_continuous_effects()
    assert combat.keyword_instances(donor, 'exalted') == 0
    assert combat.keyword_instances(recipient, 'exalted') == 1
    assert not donor._granted_triggered_abilities
    cloned = GameEngine(engine.state.clone())
    cloned.recompute_continuous_effects()
    attacker = cloned.state.find_object(donor.instance_id)
    _attack(cloned, [attacker])
    cloned.advance_step()
    cloned.resolve_until_stable()
    assert attacker.power == 3


@pytest.mark.parametrize('printed', [False, True])
def test_decayed_blocks_and_restores_blocking_only_after_the_last_instance_is_gone(printed):
    engine = _engine()
    attacker = _creature(engine, 'Attacker')
    blocker = _creature(engine, 'Blocker', owner='p2', oracle='Decayed' if printed else '',
                        keywords=['Decayed'] if printed else [])
    blocker.counters['decayed'] = 2
    engine.recompute_continuous_effects()
    assert not combat.can_block(attacker, blocker)
    engine.rules.add_counters(blocker, -2, 'decayed')
    engine.recompute_continuous_effects()
    assert combat.can_block(attacker, blocker) is (not printed)


@pytest.mark.parametrize('printed', [False, True])
def test_decayed_attack_arms_a_sacrifice_even_when_the_ability_is_removed_later(printed):
    engine = _engine()
    attacker = _creature(engine, 'Attacker', oracle='Decayed' if printed else '',
                         keywords=['Decayed'] if printed else [])
    if not printed:
        attacker.counters['decayed'] = 1
    engine.recompute_continuous_effects()
    _attack(engine, [attacker])
    engine.resolve_until_stable()
    assert attacker.zone == Zone.BATTLEFIELD and engine.state.delayed_triggers
    attacker.counters.clear()
    attacker.temp_removed_keywords.add('decayed')
    engine.recompute_continuous_effects()
    clone = GameEngine(engine.state.clone())
    for branch in (engine, clone):
        _end_of_combat(branch)
        assert branch.state.find_object(attacker.instance_id).zone == Zone.GRAVEYARD


def test_decayed_delayed_sacrifice_does_not_follow_a_blink_or_changed_controller():
    for change in ('blink', 'controller'):
        engine = _engine()
        attacker = _creature(engine, 'Attacker')
        attacker.counters['decayed'] = 1
        engine.recompute_continuous_effects()
        _attack(engine, [attacker])
        engine.resolve_until_stable()
        if change == 'blink':
            engine.rules.blink(attacker)
        else:
            attacker.controller_id = 'p2'
        _end_of_combat(engine)
        assert attacker.zone == Zone.BATTLEFIELD


def test_a_decayed_token_has_the_same_attack_trigger_as_a_printed_creature():
    engine = _engine()
    source = _creature(engine, 'Source')
    effect, = build_effects(parse_effect_body('create a 2/2 black zombie creature token with decayed'), source)
    effect.apply(engine.rules.context)
    token, = [obj for obj in engine.state.battlefield if obj.is_token]
    token.summoning_sick = False
    _attack(engine, [token])
    engine.resolve_until_stable()
    assert engine.state.delayed_triggers
    _end_of_combat(engine)
    assert token not in engine.state.battlefield


def test_emissary_really_pays_energy_to_grant_an_exalted_counter():
    engine, player, _ = real_game('Emissary of Soulfire', via_steps=True)
    emissary, = player.hand
    cast(engine, player, emissary)
    assert player.counters['energy'] == 3
    recipient = vanilla(engine, 'p1', 'Recipient')
    engine.activate_ability(player, emissary, 0, [recipient])
    engine.resolve_until_stable()
    assert player.counters['energy'] == 1
    assert combat.keyword_instances(recipient, 'exalted') == 1


@pytest.mark.parametrize('x', [0, 2])
def test_rakshasa_renews_from_the_graveyard_with_exactly_x_targets(x):
    engine, player, _ = real_game(via_steps=True)
    source = GameObject(get_cached_card('Rot-Curse Rakshasa'), 'p1', Zone.GRAVEYARD)
    bind_from_catalogue(source)
    player.graveyard.append(source)
    recipients = [vanilla(engine, 'p1', name) for name in ('First', 'Second')]
    player.mana_pool.add_many({'C': 2, 'B': 2})
    if x:
        with pytest.raises(ValueError):
            engine.activate_ability(player, source, 0, recipients[:1], x=x)
        assert source.zone == Zone.GRAVEYARD
    engine.activate_ability(player, source, 0, recipients[:x], x=x)
    engine.resolve_until_stable()
    assert source.zone == Zone.EXILE
    for recipient in recipients:
        assert recipient.counters.get('decayed', 0) == bool(x)


@pytest.mark.parametrize('prefix,optional', [('x', False), ('up to x', True)])
def test_x_counter_target_quantities_preserve_the_optional_quantifier(prefix, optional):
    spec, = parse_effect_body(f'put a decayed counter on each of {prefix} target creatures')
    assert bool(spec.params.get('optional')) == optional


def ability_loss(engine):
    source = GameObject(get_cached_card('Dress Down'), 'p1', Zone.BATTLEFIELD)
    engine.state.add_to_battlefield(source)
    creatures = {'zone': 'battlefield', 'of': 'any', 'filter': {'card_type': 'creature'}}
    source.static_effects.append(StaticAbility('ability', affects=creatures,
                                              params={'lose_all_abilities': True}, source=source))
    return source


@pytest.mark.parametrize('kind', ['flying', 'exalted', 'decayed'])
def test_adding_a_counter_refreshes_every_same_kind_counter_after_ability_loss(kind):
    engine = _engine()
    host = _creature(engine, 'Host')
    engine.rules.add_counters(host, 1, kind)
    old_timestamp = host.counter_timestamps[kind]
    loss = ability_loss(engine)
    engine.recompute_continuous_effects()
    assert not combat.has(host, kind)
    assert host.counters[kind] == 1 and old_timestamp < loss.timestamp
    engine.rules.add_counters(host, 1, kind)
    engine.recompute_continuous_effects()
    assert combat.has(host, kind)
    assert host.counter_timestamps[kind] > loss.timestamp
    assert combat.keyword_instances(host, kind) == 2
    if kind == 'exalted':
        _attack(engine, [host])
        engine.advance_step()
        engine.resolve_until_stable()
        assert host.power == 4  # both counter-granted instances function after ability loss


def test_counter_timestamps_survive_clone_and_only_disappear_with_the_last_counter():
    engine = _engine()
    host = _creature(engine, 'Host')
    engine.rules.add_counters(host, 2, 'flying')
    timestamp = host.counter_timestamps['flying']
    clone = engine.state.clone()
    engine.rules.add_counters(host, -1, 'flying')
    assert host.counter_timestamps['flying'] == timestamp
    engine.rules.add_counters(host, 1, 'flying')
    assert host.counter_timestamps['flying'] > timestamp
    assert clone.find_object(host.instance_id).counter_timestamps == {'flying': timestamp}
    engine.rules.add_counters(host, -2, 'flying')
    assert not host.counter_timestamps
    engine.rules.add_counters(host, 1, 'flying')
    engine.rules.blink(host)
    assert not host.counters and not host.counter_timestamps


def test_counters_entering_with_a_permanent_share_its_entry_timestamp():
    engine = _engine()
    loss = ability_loss(engine)
    host = GameObject(get_cached_card('Grizzly Bears'), 'p1', Zone.GRAVEYARD)
    host.counters['flying'] = 1
    engine.state.add_to_battlefield(host)
    engine.recompute_continuous_effects()
    assert host.counter_timestamps['flying'] == host.timestamp > loss.timestamp
    assert combat.has_flying(host)
