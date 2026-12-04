"""Keyword-counter grants share ordinary layer-6 timestamp ordering."""

# RULE 122.1b: the parser's pure counterpart is pinned by the counter tests.
KEYWORD_COUNTER_SLUGS = {
    'flying': 'flying', 'first strike': 'first_strike', 'double strike': 'double_strike',
    'deathtouch': 'deathtouch', 'haste': 'haste', 'hexproof': 'hexproof',
    'indestructible': 'indestructible', 'lifelink': 'lifelink', 'menace': 'menace',
    'reach': 'reach', 'shadow': 'shadow', 'trample': 'trample', 'vigilance': 'vigilance',
    'decayed': 'decayed', 'exalted': 'exalted',
}


def counter_grants(state):
    from .effects.core import StaticAbility

    grants = []
    for obj in state.permanents():
        for kind, keyword in KEYWORD_COUNTER_SLUGS.items():
            count = obj.counters.get(kind, 0)
            if count <= 0:
                continue
            grant = StaticAbility('ability', affects='self', source=obj, params={
                'keywords': [keyword], 'keyword_counter_kind': kind, 'keyword_counter_count': count,
            })
            # RULE 613.7c: counters are independent effects, not printed
            # abilities that disappear when their permanent loses abilities.
            grant.object_ids = [obj.instance_id]
            grant.timestamp = obj.counter_timestamps.get(kind, obj.timestamp)
            grants.append(grant)
    return grants
