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
