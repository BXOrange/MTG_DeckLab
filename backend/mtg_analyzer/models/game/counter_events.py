"""Announce a simultaneous placement's kinds together for each recipient."""

from .events import EventType, GameEvent


def announce_counter_placements(state, batch_of, members):
    if batch_of != EventType.COUNTER:
        return
    grouped = {}
    for member in members:
        key = (member.get('target_id'), member.get('target_zone_incarnation'),
               member.get('source_controller_id'), bool(member.get('is_player')))
        grouped.setdefault(key, []).append(member)
    for group in grouped.values():
        counters = {}
        for member in group:
            kind, amount = member.get('kind'), member.get('amount', 0)
            if isinstance(kind, str) and amount > 0:
                counters[kind] = counters.get(kind, 0) + amount
        if counters:
            data = {key: value for key, value in group[0].data.items()
                    if key not in ('kind', 'amount')}
            state.fire_event(GameEvent(EventType.COUNTERS_PLACED, **data,
                                       counters=counters, amount=sum(counters.values())))
