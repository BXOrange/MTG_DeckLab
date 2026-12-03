"""Counter operations over the existing kinds on one target (RULE 122.1)."""

from .shared import EffectHandler, compile_clause
from ..subgrammars import TARGET, resolve_target_kind, target_is_optional
from ...spec import EffectSpec


def _existing(m):
    target_kind = resolve_target_kind(m.group('target'))
    if target_kind not in ('permanent', 'permanent_or_player') or target_is_optional(m):
        return None
    return [EffectSpec('existing_counter_kinds', {
        'target_kind': target_kind,
        'choose_kind': bool(m.groupdict().get('choose_kind')),
        'choose_delta': bool(m.groupdict().get('choose_delta')),
    })]


ROWS = [
    EffectHandler('existing_counter_kinds', compile_clause(
        rf'for each kind of counter on {TARGET}, '
        r'(?:give that permanent or player another counter of that kind'
        r'|(?P<choose_delta>put another counter of that kind on it or remove 1 from it))'
    ), _existing),
    EffectHandler('choose_existing_counter_kind', compile_clause(
        rf'(?P<choose_kind>choose a counter) on {TARGET}\. '
        r'give that permanent or player another counter of that kind'
    ), _existing),
]
