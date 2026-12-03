"""Actual counters, separated from compatibility storage for designations."""

from collections.abc import Mapping

# RULE 717.2b: Class levels are designations. Their UI-compatible storage
# in GameObject.counters does not make them counters under RULE 122.1.
COUNTER_DESIGNATIONS = frozenset({'class_level'})


def counter_totals(subject) -> dict[str, int]:
    raw = subject if isinstance(subject, Mapping) else subject.counters
    result = {kind: amount for kind, amount in raw.items() if kind not in COUNTER_DESIGNATIONS}
    if not isinstance(subject, Mapping) and getattr(subject, 'poison', 0):
        result['poison'] = subject.poison
    return result
