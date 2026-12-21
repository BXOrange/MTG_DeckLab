"""PAR-293: bare (durationless) keyword grants and group/pronoun grants after a counter, run against a real engine."""
from __future__ import annotations

from mtg_analyzer.parser.oracle.segmenter import parse_effect_body
from tests.support.game import creature
from tests.test_par210_object_phrases import cast
from tests.test_par210_player_references import board, game
from tests.test_par217_becomes import end_turn, refresh


def _keywords(obj) -> set[str]:
    return {k.lower() for k in obj.granted_keywords} | {k.lower() for k in obj.temp_keywords}


def test_counter_then_bare_keyword_grant_is_indefinite():
    eng = game()
    target = board(eng, creature('Bear'), 'p1')
    other = board(eng, creature('Other'), 'p1')
    cast(eng, 'Put a +2/+2 counter on target creature. It gains first strike.', [target])
    refresh(eng)
    assert 'first_strike' in _keywords(target) and 'first_strike' not in _keywords(other)
    end_turn(eng)
    assert 'first_strike' in _keywords(target)  # RULE 611.2a: no duration, so it does not end with the turn


def test_counter_on_each_attacking_creature_then_they_gain_a_keyword():
    eng = game()
    attacker = board(eng, creature('Attacker'), 'p1')
    idle = board(eng, creature('Idle'), 'p1')
    attacker.attacking = True
    cast(eng, 'Put a +1/+1 counter on each attacking creature. They gain indestructible until end of turn.')
    refresh(eng)
    assert 'indestructible' in _keywords(attacker) and 'indestructible' not in _keywords(idle)
    assert attacker.power == idle.power + 1 and attacker.toughness == idle.toughness + 1


def test_counters_and_untap_then_pronoun_grant_follow_the_same_target():
    eng = game()
    target = board(eng, creature('Bear'), 'p1')
    other = board(eng, creature('Other'), 'p1')
    cast(eng, 'Put 2 +1/+1 counters on target creature and untap it. It gains hexproof until end of turn.', [target])
    refresh(eng)
    assert 'hexproof' in _keywords(target) and 'hexproof' not in _keywords(other)


def test_a_bare_grant_with_a_condition_or_unknown_keyword_stays_unclaimed():
    assert parse_effect_body('put a +1/+1 counter on target creature. it gains banana') is None


def _protections(obj) -> set[str]:
    return set(obj._granted_protections)


def test_target_gains_fixed_protection_and_flag_keyword_until_end_of_turn():
    eng = game()
    target = board(eng, creature('Bear'), 'p1')
    other = board(eng, creature('Other'), 'p1')
    cast(eng, 'Target creature gains flying and protection from red and from artifacts until end of turn.', [target])
    refresh(eng)
    assert {'R', 'artifacts'} <= _protections(target) and not _protections(other)  # RULE 702.16a
    assert 'flying' in _keywords(target) and 'flying' not in _keywords(other)
    end_turn(eng)
    assert not _protections(target) and 'flying' not in _keywords(target)  # RULE 611.2a: ends at cleanup


def test_fixed_protection_grants_reject_groups_players_and_unknown_qualities():
    for text in ('creatures you control gain protection from red until end of turn.',
                 'target creature gains protection from goblins until end of turn.'):
        assert parse_effect_body(text) is None or 'grant_protection_static' not in str(parse_effect_body(text))
    # PAR-342 M10 (Cliffside Rescuer): "each of your opponents" is a vocabulary quality the engine judges (RULE 702.16), so the
    # fixed grant now claims it and carries exactly that quality.
    claimed = parse_effect_body('target creature gains protection from each of your opponents until end of turn.')
    assert claimed is not None and "'protections': ['each of your opponents']" in str(claimed)


def test_chosen_color_protection_grant_uses_the_pick():
    from tests.test_par217_becomes import pick
    eng = game()
    target = board(eng, creature('Bear'), 'p1')
    cast(eng, 'Choose a color. Target creature gains protection from the chosen color until end of turn.', [target])
    if eng.state.pending_choice is not None:
        pick(eng, eng.state.pending_choice['options'][0]['id'])
    refresh(eng)
    assert len(_protections(target)) == 1  # RULE 702.16a: exactly the one chosen colour


def test_x_targets_gain_chosen_color_protection():
    from tests.test_par217_becomes import pick
    eng = game()
    bears = [board(eng, creature(f'Bear {i}'), 'p1') for i in range(3)]
    cast(eng, 'Choose a color. X target creatures gain protection from the chosen color until end of turn.',
         bears[:2])
    if eng.state.pending_choice is not None:
        pick(eng, eng.state.pending_choice['options'][0]['id'])
    refresh(eng)
    assert [len(_protections(b)) for b in bears] == [1, 1, 0]


def test_target_gets_signed_x_pump_measured_from_the_board_until_end_of_turn():
    # RULE 107.1b: the printed sign flips the measured amount; the count comes from the real board, not the test.
    eng = game()
    victim = board(eng, creature('Victim', power=5, toughness=5), 'p1')
    for i in range(3):
        board(eng, creature(f'Filler{i}'), 'p1')
    cast(eng, 'Target creature gets -x/-0 until end of turn, where x is the number of creatures you control.', [victim])
    refresh(eng)
    assert (victim.power, victim.toughness) == (5 - 4, 5)  # four creatures including the victim
    end_turn(eng)
    assert (victim.power, victim.toughness) == (5, 5)


def test_target_gains_keyword_and_gets_mixed_sign_x_pump_with_leading_duration():
    eng = game()
    target = board(eng, creature('Bear', power=2, toughness=4), 'p1')
    cast(eng, 'Until end of turn, target creature you control gains trample and gets +x/-x, where x is its power.', [target])
    refresh(eng)
    assert 'trample' in _keywords(target)
    assert (target.power, target.toughness) == (4, 2)  # X is its power as the effect resolves (RULE 608.2h)
    end_turn(eng)
    assert 'trample' not in _keywords(target) and (target.power, target.toughness) == (2, 4)


def test_where_x_pump_needs_exactly_one_duration():
    assert parse_effect_body('target creature gets -x/-0, where x is the number of cards in your hand.') is None


def test_fatal_frenzy_pumps_by_the_targets_power_then_sacrifices_it_at_end_step():
    # Unpinned from test_par188 (stays-unmodeled list): the parser now claims it, so prove the real behaviour.
    from tests.support.star_trek import advance_to, cast, game as hand_game, vanilla
    eng, p1, _p2 = hand_game('Fatal Frenzy', via_steps=True)
    bear = vanilla(eng, 'p1', power=3, toughness=2)
    cast(eng, p1, next(o for o in p1.hand if o.name == 'Fatal Frenzy'), targets=[bear])
    eng.resolve_until_stable()
    eng.recompute_continuous_effects()
    assert bear.power == 6 and 'trample' in _keywords(bear)  # RULE 608.2h: X is its power as the spell resolves
    advance_to(eng, 'end')
    eng.resolve_until_stable()
    assert bear.zone.name != 'BATTLEFIELD'


def test_group_gains_keyword_and_gets_x_pump_measured_from_the_board():
    eng = game()
    bears = [board(eng, creature(f'Bear{i}', power=2, toughness=2), 'p1') for i in range(2)]
    board(eng, creature('Foe', power=2, toughness=2), 'p2')
    for i in range(3):
        board(eng, creature(f'Golem{i}', type_line='Artifact Creature — Golem'), 'p1')
    cast(eng, 'Creatures you control gain trample and get +x/+0 until end of turn, '
              'where x is the number of artifacts you control.')
    refresh(eng)
    assert all('trample' in _keywords(b) and b.power == 5 for b in bears)  # RULE 608.2h: X = 3, fixed at resolution
    end_turn(eng)
    assert all('trample' not in _keywords(b) and b.power == 2 for b in bears)


def test_opponents_group_gets_negative_x_pump():
    eng = game()
    foes = [board(eng, creature(f'Foe{i}', power=4, toughness=4), 'p2') for i in range(2)]
    mine = board(eng, creature('Mine', power=4, toughness=4), 'p1')
    cast(eng, 'Creatures your opponents control get -x/-0 until end of turn, where x is the number of creatures you control.')
    refresh(eng)
    assert [f.power for f in foes] == [3, 3] and mine.power == 4  # one creature of mine: X = 1


def test_source_power_referent_and_self_subject_parse():
    for text in ("~ gets +x/+0 until end of turn, where x is the number of artifacts you control.",
                 "until end of turn, another target attacking creature gains flying and gets +x/+0, where x is ~'s power."):
        assert parse_effect_body(text) is not None


def test_base_power_toughness_until_end_of_turn_for_a_target_and_a_group():
    eng = game()
    target = board(eng, creature('Bear', power=5, toughness=5), 'p1')
    foe = board(eng, creature('Foe', power=4, toughness=4), 'p2')
    cast(eng, 'Target creature has base power and toughness 0/2 until end of turn.', [target])
    refresh(eng)
    assert (target.power, target.toughness) == (0, 2)  # RULE 613.4b: layer 7b sets the base values
    end_turn(eng)
    assert (target.power, target.toughness) == (5, 5)  # RULE 611.2a: ends at cleanup
    cast(eng, 'Creatures your opponents control have base power and toughness 0/1 until end of turn.')
    refresh(eng)
    assert (foe.power, foe.toughness) == (0, 1) and (target.power, target.toughness) == (5, 5)


def test_base_power_toughness_other_than_source_excludes_the_source():
    from mtg_analyzer.models.cards.card import Card
    from mtg_analyzer.parser.oracle.gate import UNMODELED, parse_oracle
    card = Card(id='SS', name='Serendib Sorcerer', type_line='Creature — Human Wizard', is_creature=True, power=2,
                toughness=2, oracle_text='{T}: Target creature other than Serendib Sorcerer has base power and '
                                         'toughness 0/2 until end of turn.')
    parsed = parse_oracle(card)
    assert parsed.coverage != UNMODELED  # RULE 109.5: the "other than" source exclusion rides on the grant
    assert parsed.specs[0].effects[0].params['excludes_source'] is True


def _choice_then_pick(eng, quality):
    from tests.test_par217_becomes import pick
    assert eng.state.pending_choice['kind'] == 'grant_protection_color'
    assert quality in {o['id'] for o in eng.state.pending_choice['options']}
    pick(eng, quality)


def test_protection_from_artifacts_or_a_chosen_color_offers_both():
    eng = game()
    target = board(eng, creature('Bear'), 'p1')
    cast(eng, 'Target creature you control gains protection from artifacts or from the color of your choice until end of turn.',
         [target])
    _choice_then_pick(eng, 'artifacts')
    refresh(eng)
    assert 'artifacts' in set(target.temp_protections)  # RULE 702.16a
    end_turn(eng)
    assert not target.temp_protections  # RULE 514.2


def test_protection_from_colorless_or_a_chosen_color_offers_colorless():
    eng = game()
    target = board(eng, creature('Bear'), 'p1')
    cast(eng, 'Target creature you control gains protection from colorless or from the color of your choice until end of turn.',
         [target])
    _choice_then_pick(eng, 'colorless')
    assert 'colorless' in set(target.temp_protections)


def test_controllers_choice_protection_is_picked_by_the_targets_controller():
    eng = game()
    foe_bear = board(eng, creature('Foe Bear'), 'p2')
    cast(eng, "Target creature gains protection from the color of its controller's choice until end of turn.", [foe_bear])
    assert eng.state.pending_choice['player_id'] == 'p2'


def _lost(eng, obj) -> bool:
    eng.recompute_continuous_effects()
    return bool(getattr(obj, 'loses_all_abilities', False))


def test_opponents_group_loses_all_abilities_and_gets_base_power_toughness():
    eng = game()
    foes = [board(eng, creature(f'Foe{i}', power=4, toughness=4, oracle_text='Flying'), 'p2') for i in range(2)]
    mine = board(eng, creature('Mine', power=3, toughness=3, oracle_text='Flying'), 'p1')
    cast(eng, 'Creatures your opponents control lose all abilities and have base power and toughness 1/1 '
              'until end of turn.')
    assert all(_lost(eng, f) and (f.power, f.toughness) == (1, 1) for f in foes)  # RULE 613.7f, 613.4b
    assert not _lost(eng, mine) and (mine.power, mine.toughness) == (3, 3)
    late = board(eng, creature('Late', power=4, toughness=4), 'p2')
    assert (late.power, late.toughness) == (4, 4)  # RULE 611.2c: the group was fixed on resolution
    end_turn(eng)
    assert not _lost(eng, foes[0]) and (foes[0].power, foes[0].toughness) == (4, 4)


def test_target_players_creatures_lose_abilities_and_become_a_frog():
    eng = game()
    victim = board(eng, creature('Victim', power=5, toughness=5, oracle_text='Flying'), 'p2')
    mine = board(eng, creature('Mine', power=3, toughness=3), 'p1')
    cast(eng, 'Each creature target player controls loses all abilities and becomes a blue Frog with base power '
              'and toughness 1/1 until end of turn.', [eng.state.player_by_id('p2')])
    assert _lost(eng, victim) and (victim.power, victim.toughness) == (1, 1)
    assert (mine.power, mine.toughness) == (3, 3) and not _lost(eng, mine)


def test_may_have_get_reads_as_the_plain_pump_and_a_downside_rider_does_not():
    from mtg_analyzer.parser.oracle.segmenter.optional_peel import rewrite_may_have_get
    assert rewrite_may_have_get('you may have other attacking creatures get +1/+1 until end of turn') == \
        'you may other attacking creatures get +1/+1 until end of turn'
    assert rewrite_may_have_get('you may have ~ gain flying') == 'you may ~ gains flying'
    rider = 'you may have it get +4/+0 until end of turn. if you do, sacrifice it at the beginning of the next end step.'
    assert rewrite_may_have_get(rider) == rider  # declining is the real choice: left to the optional wrapper
    assert parse_effect_body('you may have other attacking creatures get +1/+1 until end of turn') is not None
    # RULE 603.5: "you may" survives every "have ..." rewrite as the optional wrapper; declining stays possible.
    for body in ("you may have ~'s base power and toughness become 4/2 until end of turn.",
                 "you may have ~ get +1/+1 until end of turn.", "you may have target creature gain flying until end of turn."):
        assert [s.type for s in parse_effect_body(body)] == ["optional"], body


def test_may_have_source_become_and_base_power_toughness_cards_are_modeled():
    from tests.test_par210_player_references import DB
    from mtg_analyzer.parser.oracle.gate import parse_oracle
    for name in ("Mirkwood Meditator", "Angel's Tomb", "Cultivator of Blades", "Sudden Spoiling"):
        card = DB.get_card(name)
        assert card is not None and parse_oracle(card).modeled, name


_PUMP_THEN_SACRIFICE = ('You may have target creature you control get +2/+0 and gain haste until end of turn. '
                        'If you do, sacrifice it at the beginning of the next end step.')


def _answer_optional(eng, accept):
    choice = eng.state.pending_choice
    assert choice is not None and choice['kind'] == 'composite_optional'
    eng.resolve_pending_choice('yes' if accept else 'no')
    eng.resolve_until_stable()


def test_optional_pump_with_sacrifice_rider_runs_both_or_neither():
    for accept in (True, False):
        eng = game()
        target = board(eng, creature('Bear', power=2, toughness=2), 'p1')
        cast(eng, _PUMP_THEN_SACRIFICE, [target])
        _answer_optional(eng, accept)  # RULE 608.2c: declining skips the pump and the sacrifice together
        refresh(eng)
        assert (target.power == 4) is accept and ('haste' in _keywords(target)) is accept
        from tests.support.star_trek import advance_to
        advance_to(eng, 'end')
        eng.resolve_until_stable()
        assert (target.zone.name == 'BATTLEFIELD') is (not accept)  # RULE 603.7: the delayed sacrifice exists only if accepted


def test_pump_sacrifice_riders_are_modeled_by_the_parser():
    from tests.test_par210_player_references import DB
    from mtg_analyzer.parser.oracle.gate import parse_oracle
    for name in ("Hazoret's Favor", "Junkyo Bell", "Attack-in-the-Box"):
        card = DB.get_card(name)
        assert card is not None and parse_oracle(card).modeled, name


def test_measured_pump_with_sacrifice_rider_sacrifices_the_pumped_creature():
    from tests.support.star_trek import advance_to
    eng = game()
    target = board(eng, creature('Bear', power=2, toughness=2), 'p1')
    spare = board(eng, creature('Spare', power=2, toughness=2), 'p1')
    cast(eng, 'You may have target creature you control get +X/+X until end of turn, where X is the number of '
              'creatures you control. If you do, sacrifice that creature at the beginning of the next end step.', [target])
    _answer_optional(eng, True)
    refresh(eng)
    assert target.power == 4
    advance_to(eng, 'end')
    eng.resolve_until_stable()
    assert target.zone.name != 'BATTLEFIELD' and spare.zone.name == 'BATTLEFIELD'
