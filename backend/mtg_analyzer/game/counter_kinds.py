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


def placement_recipient_matches(context, event, filt, source=None):
    """RULE 603.4 / 608.2h: recheck the recipient's exact battlefield visit."""
    from .combat import matches_object_filter

    # RULE 613: the placement may itself enable a continuous type change.
    context.recompute()
    iid, visit = event.get('target_id'), event.get('target_zone_incarnation')
    obj = context.state.find_object(iid)
    if obj is None or obj.zone_incarnation != visit or obj not in context.state.permanents():
        obj = context.state.zone_visit_sources.get((iid, visit))
    return obj is not None and matches_object_filter(obj, filt, reference=source, state=context.state)
