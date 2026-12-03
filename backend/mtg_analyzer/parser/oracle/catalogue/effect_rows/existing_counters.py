"""Counter operations over the existing kinds on one target (RULE 122.1)."""

from .shared import EffectHandler, compile_clause
from ..subgrammars import TARGET, resolve_target_kind, target_is_optional
from ...spec import EffectSpec
from ..count_phrase import parse_count_phrase
from .shared import SINGLE_TYPE_PERMANENT_KINDS


def _existing(m):
    target_kind = resolve_target_kind(m.group('target'))
    if target_kind not in ('permanent', 'permanent_or_player') or target_is_optional(m):
        return None
    return [EffectSpec('existing_counter_kinds', {
        'target_kind': target_kind,
        'choose_kind': bool(m.groupdict().get('choose_kind')),
        'choose_delta': bool(m.groupdict().get('choose_delta')),
    })]


def _choose_group(m):
    # RULE 115.1: choosing a counter from a group does not target its host.
    group = parse_count_phrase(m.group('counter_group'))
    if group is None or group.get('zone') != 'battlefield':
        return None
    params = {'counter_group': group, 'choose_kind': True}
    if m.groupdict().get('recipient_group'):
        recipients = parse_count_phrase(m.group('recipient_group'))
        if recipients is None or recipients.get('zone') != 'battlefield':
            return None
        params.update(target_kind=None, recipient_group=recipients,
                      exclude_chosen=bool(m.group('other')))
    else:
        kind = resolve_target_kind(m.group('target'))
        if kind not in ('permanent', 'creature', 'permanent_you_control', 'creature_you_control',
                        *SINGLE_TYPE_PERMANENT_KINDS) or target_is_optional(m):
            return None
        params.update(target_kind=kind, only_missing=bool(m.group('missing')))
    return [EffectSpec('existing_counter_kinds', params)]


def _copy_source(m):
    kind = resolve_target_kind(m.group('target'))
    if (kind not in ('permanent', 'creature', 'creature_you_control', *SINGLE_TYPE_PERMANENT_KINDS)
            or target_is_optional(m)):
        return None
    return [EffectSpec('existing_counter_kinds', {
        'target_kind': kind, 'counter_source': 'source', 'copy_amounts': True,
    })]


ROWS = [
    EffectHandler('existing_counter_kinds', compile_clause(
        rf'for each kind of counter on {TARGET}, '
        r'(?:give that permanent or player another counter of that kind'
        r'|(?P<choose_delta>put another counter of that kind on it or remove 1 from it))'
    ), _existing),
    EffectHandler('choose_existing_counter_kind', compile_clause(
        rf'(?P<choose_kind>choose a counter) on {TARGET}\. '
        r'(?:give that permanent or player another counter of that kind'
        r'|put an additional counter of that kind on that permanent)'
    ), _existing),
    EffectHandler('choose_counter_from_group_for_group', compile_clause(
        r'choose (?:a counter|a kind of counter) on an? (?P<counter_group>.+?)\. '
        r'put a counter of that kind on each (?P<other>other )?(?P<recipient_group>.+)'
    ), _choose_group),
    EffectHandler('choose_counter_from_group_for_target', compile_clause(
        r'choose (?:a counter|a kind of counter) on an? (?P<counter_group>.+?)\. '
        rf'put a counter of that kind on {TARGET}'
        r"(?P<missing> if it doesn't have a counter of that kind on it)?"
    ), _choose_group),
    EffectHandler('copy_source_counter_kinds', compile_clause(
        rf'put the same number of each kind of counter on {TARGET}'
    ), _copy_source),
]
