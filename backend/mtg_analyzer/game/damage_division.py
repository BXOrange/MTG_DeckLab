"""RULE 601.2d: announce damage or counter shares alongside selected targets.

Composite bodies remain serialized. Walk the already-announced branch and
write allocations into a private stack copy, so rebuilding that body at
resolution preserves the announcement without changing the reusable card.
"""
from __future__ import annotations

import copy

from . import effect_conditions


def _walk(effects):
    from .effects.composition import BindEffect, IfElseEffect
    from .effects.game_status import ConditionalEffect

    for effect in effects:
        if isinstance(effect, IfElseEffect):
            decided = effect_conditions.announced_state(effect.condition, effect.source)
            if decided is not None:
                specs = effect.then_specs if decided else effect.else_specs
                yield from _walk_specs(specs, effect.source)
                continue
        elif isinstance(effect, ConditionalEffect):
            if effect_conditions.announced_state(effect.condition, effect.source) is not False:
                yield from _walk([effect.inner])
            continue
        elif hasattr(effect, 'inner_specs'):
            # RULE 608.2c: a bind's measured amount ("$die") does not exist yet while the trigger is placed.
            built_from = effect.unmeasured_specs() if isinstance(effect, BindEffect) else None
            yield from _walk_specs(effect.inner_specs, effect.source, built_from)
            continue
        elif isinstance(getattr(effect, 'effects', None), list):
            yield from _walk(effect.effects)
            continue
        yield effect, None


def _walk_specs(specs, source, built_from=None):
    """Walk the effects ``specs`` build; ``built_from`` (same length) are the specs to build instead while the
    originals are still what is yielded, so a recorded division lands on the real spec."""
    from .effects.composition import _build

    for spec, buildable in zip(specs, built_from if built_from is not None else specs):
        built = _build([buildable], source)
        for leaf, raw in _walk(built):
            yield leaf, raw if raw is not None else spec


def _is_damage_division(effect):
    from .effects.damage_draw import DealDamageEffect
    from .effects.counters_tokens import AddCountersEffect

    if isinstance(effect, AddCountersEffect):
        return effect.announce_trigger_division
    return isinstance(effect, DealDamageEffect) and effect.divided


def announced_total(effect, state):
    """RULE 601.2d / 107.3: the damage total of an ``announced_amount`` division ("X damage divided ..., where X is the
    number of Mountains you control as you cast this spell"), measured now for the spell's controller; ``None`` when
    the effect has no such amount or no state to measure it on."""
    selector = getattr(effect, 'announced_amount', None)
    source = getattr(effect, 'source', None)
    if selector is None or state is None or source is None:
        return None
    from .continuous import count_selector  # function-scoped: continuous imports the effects package

    return max(0, count_selector(state, source.controller_id, selector, source=source))


def requirements(effects, state=None):
    """Division metadata indexed by the ordinary target requirement."""
    index = 0
    result = []
    for effect, _ in _walk(effects):
        targets = effect.target_specs
        if _is_damage_division(effect) and targets:
            total = effect.amount
            measured = announced_total(effect, state)
            if getattr(effect, 'announced_amount', None) is not None:
                # No state means the total cannot be known, so no requirement is offered (fail closed).
                total = measured
            counter_pool = hasattr(effect, '_apply_counter_distribution')
            from_x = counter_pool and total == 'x'
            if from_x:
                total = int(getattr(effect.source, 'x_paid', 0) or 0)
            if isinstance(total, int) and not isinstance(total, bool):
                double_at = getattr(effect, 'double_at', None)
                if double_at is not None and total >= double_at:
                    total *= 2
                entry = {'requirement_index': index, 'total': total, 'min_each': 1}
                if counter_pool:
                    entry.update(resource='counters', counter_kind=effect.kind)
                if from_x:
                    entry['total_from_x'] = 1
                elif getattr(effect, 'x_multiplier', None) is not None and double_at is None:
                    entry['total_from_x'] = effect.x_multiplier
                result.append(entry)
        index += len(targets)
    return result


def _copy_effect(effect):
    cloned = copy.copy(effect)
    for field in ('then_specs', 'else_specs', 'inner_specs'):
        if hasattr(effect, field):
            setattr(cloned, field, copy.deepcopy(getattr(effect, field)))
    if isinstance(getattr(effect, 'effects', None), list):
        cloned.effects = [_copy_effect(child) for child in effect.effects]
    from .effects.game_status import ConditionalEffect
    if isinstance(effect, ConditionalEffect):
        cloned.inner = _copy_effect(effect.inner)
    return cloned


def preserve_bound_announcements(effect):
    """Keep private parser specs in sync with announced runtime operands."""
    from .effects.game_status import ConditionalEffect

    children = getattr(effect, 'effects', []) or []
    if isinstance(effect, ConditionalEffect):
        children = [effect.inner]
        effect.target_spec = effect.inner.target_spec
    for child in children:
        preserve_bound_announcements(child)
    bound = getattr(effect, '_bound_spec', None)
    if bound is None:
        return
    bound = copy.deepcopy(bound)
    for field, key in (('then_specs', 'then'), ('else_specs', 'else'), ('inner_specs', 'effects')):
        if hasattr(effect, field):
            bound.params[key] = copy.deepcopy(getattr(effect, field))
    # ConditionalEffect wraps the operation without introducing an IR node.
    if len(children) == 1:
        child_spec = getattr(children[0], '_bound_spec', None)
        if child_spec is not None and child_spec.type == bound.type:
            bound.params = copy.deepcopy(child_spec.params)
    if getattr(effect, 'division', None) is not None:
        bound.params['division'] = list(effect.division)
    if getattr(effect, 'frozen_amount', None) is not None:
        bound.params['amount'] = effect.frozen_amount
        bound.params.pop('announced_amount', None)
    effect._bound_spec = bound


def prepare(effects, targets, groups, announced, state=None):
    """Validate every pool, and return independently allocated stack effects.

    ``state`` lets an ``announced_amount`` division measure its total as the spell is cast (RULE 601.2d); the clone then
    carries that total as its plain amount, so the stack object never re-measures it."""
    from .targeting import effects_target_specs, partition_targets

    pools = requirements(effects, state)
    totals = {pool['requirement_index']: pool['total'] for pool in pools}
    if announced is None and not any(_is_damage_division(effect) and getattr(effect, 'division_required', False) for effect, _ in _walk(effects)):
        return effects
    specs = effects_target_specs(effects)
    groups = groups if groups is not None else ([targets or []] if len(specs) == 1 else partition_targets(specs, targets))
    if (not isinstance(groups, (list, tuple)) or len(groups) != len(specs)
            or any(not isinstance(group, (list, tuple)) for group in groups)):
        raise ValueError('allocations require one target group per requirement')
    # A zero- or one-recipient pool has only one possible division; callers
    # need only supply shares when the announcement actually offers a choice.
    if announced is None and all(len(groups[pool['requirement_index']]) <= 1 for pool in pools):
        announced = {str(pool['requirement_index']): [pool['total']] if groups[pool['requirement_index']] else []
                     for pool in pools}
    payload = {} if announced is None else announced
    if not isinstance(payload, dict):
        raise ValueError('damage_divisions must map requirement indices to integer shares')
    expected = {str(pool['requirement_index']) for pool in pools}
    if set(payload) != expected:
        raise ValueError('announce exactly one allocation per divided requirement')
    if not pools:
        return effects
    for pool in pools:
        index = pool['requirement_index']
        shares = payload[str(index)]
        picked = groups[index]
        keys = [(type(target), getattr(target, 'instance_id', getattr(target, 'id', getattr(target, 'stack_id', None))))
                for target in picked]
        if len(set(keys)) != len(keys):
            raise ValueError('a divided requirement cannot target the same object or player twice')
        if (not isinstance(shares, list) or len(shares) != len(picked)
                or any(not isinstance(n, int) or isinstance(n, bool) or n < 1 for n in shares)
                or (picked and sum(shares) != pool['total'])):
            raise ValueError('shares must give each target at least one and sum to the announced total')
    cloned = [_copy_effect(effect) for effect in effects]
    index = 0
    for effect, raw in _walk(cloned):
        if _is_damage_division(effect) and effect.target_specs:
            shares = list(payload[str(index)])
            if getattr(effect, 'announced_amount', None) is not None:
                effect.amount = effect.frozen_amount = totals[index]
                effect.announced_amount = None
            if raw is None:
                effect.division = shares
            else:
                raw.setdefault('params', {})['division'] = shares
                if getattr(effect, 'frozen_amount', None) is not None:
                    raw['params']['amount'] = effect.frozen_amount
                    raw['params'].pop('announced_amount', None)
        index += len(effect.target_specs)
    for effect in cloned:
        preserve_bound_announcements(effect)
    return cloned
