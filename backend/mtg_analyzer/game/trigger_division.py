"""RULE 603.3d / 601.2d: allocate triggered pools before priority resumes."""

import copy

from . import continuations
from .damage_division import _copy_effect, _walk, preserve_bound_announcements


def has_divisions(effects):
    return any(getattr(effect, 'announce_trigger_division', False) for effect, _ in _walk(effects))


def impossible_division(effects):
    return any(getattr(effect, 'announced_total', None) is not None
               and any(not spec.optional and spec.count > effect.announced_total for spec in effect.target_specs)
               for effect, _ in _walk(effects) if getattr(effect, 'announce_trigger_division', False))


def freeze_divisions(effects, state, event):
    """Keep the reusable ability untouched, including serialized bodies."""
    cloned = [_copy_effect(effect) for effect in effects]
    for effect, raw in _walk(cloned):
        if not getattr(effect, 'announce_trigger_division', False):
            continue
        if getattr(effect, 'announced_total', None) is None:
            frozen = effect.announced_copy(state, event)
            effect.__dict__.update(frozen.__dict__)
        if raw is not None:
            raw.setdefault('params', {}).update(
                amount=effect.amount, announced_total=effect.announced_total,
                target_count=effect.target_spec.count,
                target_count_max=effect.target_spec.count_max,
                any_number=effect.target_spec.any_number,
            )
        bound = getattr(effect, '_bound_spec', None)
        if bound is not None:
            effect._bound_spec = copy.deepcopy(bound)
            effect._bound_spec.params.update(amount=effect.amount,
                                             announced_total=effect.announced_total)
            if hasattr(effect, '_apply_counter_distribution'):
                effect._bound_spec.params.update(target_count=effect.target_spec.count,
                                                target_count_max=effect.target_spec.count_max,
                                                any_number=effect.target_spec.any_number)
    for effect in cloned:
        preserve_bound_announcements(effect)
    return cloned


def _pools(item):
    from .targeting import effects_target_specs, partition_targets

    groups = item.target_groups
    if groups is None:
        specs = effects_target_specs(item.effects)
        groups = [item.targets or []] if len(specs) == 1 else partition_targets(specs, item.targets)
    index = 0
    for effect, raw in _walk(item.effects):
        specs = effect.target_specs
        if specs and getattr(effect, 'announce_trigger_division', False):
            yield index, effect, raw, groups[index]
        index += len(specs)


def _store(effect, raw, shares):
    effect.division = list(shares)
    if raw is not None:
        raw.setdefault('params', {})['division'] = list(shares)
    bound = getattr(effect, '_bound_spec', None)
    if bound is not None:
        effect._bound_spec = copy.deepcopy(bound)
        effect._bound_spec.params['division'] = list(shares)


def _finish(rules, item):
    # RULE 707.10: a later copy must inherit the allocation too.
    for effect in item.effects:
        preserve_bound_announcements(effect)
    if item.stack_id in rules.state.copiable_stack_recipes:
        from .copy_event_state import freeze
        rules.state.copiable_stack_recipes[item.stack_id] = freeze(rules, item)


def begin_division(rules, item, after=-1):
    for index, effect, raw, targets in _pools(item):
        if index <= after:
            continue
        allows_partial = getattr(effect, 'allow_partial_division', False)
        if not targets or (len(targets) == 1 and not allows_partial):
            _store(effect, raw, [effect.announced_total] if targets else [])
            continue
        _ask(rules, item, index, effect, targets, [], effect.announced_total)
        return
    _finish(rules, item)


def _ask(rules, item, index, effect, targets, shares, remaining):
    target = targets[len(shares)]
    maximum = remaining - (len(targets) - len(shares) - 1)
    if maximum < 1:
        raise ValueError('each divided target must receive at least one')
    unit = 'Marken' if hasattr(effect, '_apply_counter_distribution') else 'Schaden'
    rules.open_choice({
        'kind': 'trigger_damage_division', 'player_id': item.controller_id,
        'stack_id': item.stack_id, 'requirement_index': index,
        'shares': shares, 'remaining': remaining,
        'prompt': f'{unit} für {target.name} wählen', 'allow_decline': False,
        'options': [{'id': str(amount), 'label': str(amount)} for amount in range(1, maximum + 1)],
    })


@continuations.choice('trigger_damage_division', answer=continuations.ANSWER_INT_REQUIRED, rule='603.3d')
def _resume_division(rules, choice, amount):
    item = next((item for item in rules.state.stack if item.stack_id == choice['stack_id']), None)
    if item is None:
        raise ValueError('the trigger is no longer on the stack')
    if str(amount) not in {option['id'] for option in choice['options']}:
        rules.open_choice(choice)
        raise ValueError('invalid divided share')
    index, effect, raw, targets = next(pool for pool in _pools(item)
                                     if pool[0] == choice.get('requirement_index', 0))
    shares = [*choice['shares'], amount]
    remaining = choice['remaining'] - amount
    allows_partial = getattr(effect, 'allow_partial_division', False)
    automatic_last = not allows_partial and len(shares) == len(targets) - 1
    if automatic_last:
        shares.append(remaining)
    if len(shares) < len(targets):
        _ask(rules, item, index, effect, targets, shares, remaining)
        return
    _store(effect, raw, shares)
    begin_division(rules, item, after=index)
    if rules.state.pending_choice is None:
        queue = rules._pending_trigger_queue
        rules._pending_trigger_queue = []
        rules._place_triggers(queue)
