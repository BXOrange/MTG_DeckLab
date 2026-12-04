"""Placement-event references, offered only inside a COUNTER trigger body."""

import re

from ..spec import EffectSpec
from .subgrammars import TARGET, resolve_target_kind, target_is_optional
from .characteristic_phrase import parse_object_phrase


_SAME = re.compile(r'(you |they )?put the same number and kind of counters on ~\.?')
_KINDS = re.compile(rf'put 1 of each of those kinds of counters on {TARGET}\.?')
_IF_NOT_SUBTYPE = re.compile(
    r"if (?:(?:it|that creature) (?:isn't|is not)|it's not) an? (?P<subtype>[a-z-]+), "
    r"(?:you may )?(?P<body>.+)"
)


def placement_counter_copy(body):
    gate = _IF_NOT_SUBTYPE.fullmatch(body)
    if gate is not None:
        parsed = parse_object_phrase(f"non-{gate.group('subtype')} creature")
        effects = placement_counter_copy(gate.group('body'))
        if parsed is None or effects is None:
            return None
        return [EffectSpec(effect.type, {**effect.params, 'recipient_filter': parsed[0]})
                for effect in effects]
    same = _SAME.fullmatch(body)
    if same is not None:
        return [EffectSpec('copy_placed_counters', {'original_placer': same.group(1) == 'they '})]
    kinds = _KINDS.fullmatch(body)
    if kinds is None:
        return None
    target = kinds.group('target')
    other = 'other ' in target
    kind = resolve_target_kind(target.replace('other ', ''))
    if kind not in ('creature', 'creature_you_control', 'permanent', 'permanent_you_control'):
        return None
    return [EffectSpec('copy_placed_counters', {
        'target_kind': kind, 'optional': target_is_optional(kinds),
        'one_each': True, 'other': other,
    })]
