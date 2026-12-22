"""Exile → intervening instructions → exact return → successful-return riders.

Timing, recipients, entry options and instruction bodies are independent axes.
Captured values live in ordinary effect objects, so the existing resolution
and entry continuations own suspension, cloning and undo.
"""
from .core import GameEffect, _controller_of, _apply_effects_partitioned
from .composition import _build
from ..targeting import TargetSpec
from ...models.game.game_object import GameObject, Zone
from ...models.game.game_state import DelayedTrigger


class _SuccessfulReturnEffect(GameEffect):
    def __init__(self, effects, source=None):
        super().__init__(source)
        self.effects = effects

    def apply(self, context, targets=None):
        if targets:
            # RULE 608.2h: measurements in this body see the new permanent,
            # after entry choices and continuous effects, rather than its LKI.
            context.recompute()
            _apply_effects_partitioned(self.effects, context, targets, None,
                                      source=self.source, previous_targets=targets)


class _ReturnPhaseEffect(GameEffect):
    def __init__(self, effect, player_id, step, scope, source=None, step_player_id=None):
        super().__init__(source)
        self.effect, self.player_id = effect, player_id
        self.step, self.scope = step, scope
        #: "at the beginning of **that player's** next end step" (The Eternal Wanderer): whose step it waits for, when
        #: that is not the effect's controller (RULE 603.7).
        self.step_player_id = step_player_id

    def apply(self, context, targets=None):
        if self.step:
            context.state.delayed_triggers.append(DelayedTrigger(
                self.player_id, self.step, [self.effect], scope=self.scope, step_player_id=self.step_player_id))
        else:
            outer = context.resolving_controller_id
            context.resolving_controller_id = self.player_id
            try:
                self.effect.apply(context)
            finally:
                context.resolving_controller_id = outer


def _copy_departing(context, source, captured_card, owner_id, player_id, params, visits):
    from ..copy_mechanics import become_copy
    from ..combat import matches_object_filter

    if params.get('requires_exile') and not visits:
        return
    recipients = params.get('recipients', 'self')
    if recipients == 'self':
        expected = context.resolving_source_incarnation
        objects = [source] if (source is not None and source.zone == Zone.BATTLEFIELD
            and (expected is None or source.zone_incarnation == expected)) else []
    elif recipients == 'you_control':
        context.recompute()
        objects = [obj for obj in context.state.permanents_controlled_by(player_id)
                   if matches_object_filter(obj, params.get('filter') or {},
                                            reference=source, state=context.state)]
    else:
        raise ValueError('Unknown departing-copy recipients')
    # RULE 707.2 / 611.2c: one frozen copiable face and one fixed recipient
    # set; later objects never join it, and a controller change doesn't end it.
    proxy = GameObject(captured_card, owner_id=owner_id, zone=Zone.BATTLEFIELD)
    for obj in objects:
        become_copy(obj, proxy, duration=params.get('duration'))


class BlinkEffect(GameEffect):
    """Compose one exile/return instruction from independent data axes.

    Numeric LKI belongs in an outer ``bind``; ``departing_copy`` freezes
    copiable values. Intervening effects finish before the return is armed.
    Entry options and successful-return bodies reuse the shared entry batch.
    """
    def __init__(self, target=None, source=None, target_kind='creature_you_control',
                 under_your_control=False, creature_filter=None, optional=False,
                 count=1, count_max=None, trigger_event_key=None, tapped=False,
                 attacking=False, entry_counters=None, typed_entry_counters=None,
                 transformed=False, face_down_kind=None, return_step=None,
                 return_scope='any', return_effects=None, tapped_if_types=None,
                 subject='targets', exile_effects=None, departing_copy=None,
                 return_if_successful=False, return_to_battlefield=True,
                 group=None, group_player=None, selector=None, selector_filter=None):
        super().__init__(source)
        if subject not in {'targets', 'source', 'previous_targets', 'event_visits', 'group'}:
            raise ValueError('Unknown blink subject')
        if group is not None and selector is not None:
            raise ValueError('A blink group needs one selector')
        self.target, self.subject = target, subject
        self.group, self.group_player = group, group_player
        self.selector, self.selector_filter = selector, selector_filter
        self._captured_target_incarnation = None
        self._captured_target_zone = None
        self.creature_filter = creature_filter
        self._trigger_subject_mode = target_kind == 'trigger_subject'
        self.trigger_event_key = trigger_event_key or 'instance_id'
        self.target_spec = TargetSpec(kind=target_kind, creature_filter=creature_filter,
            optional=optional, count=count, count_max=count_max) if (
                subject == 'targets' and not self._trigger_subject_mode) else None
        if subject == 'group' and group_player in {'player', 'opponent'}:
            self.target_spec = TargetSpec(kind=group_player)
        self.under_your_control = under_your_control
        options = dict(tapped=tapped, attacking=attacking,
            entry_counters=entry_counters, typed_entry_counters=typed_entry_counters,
            transformed=transformed, face_down_kind=face_down_kind,
            tapped_if_types=tapped_if_types or [])
        for name, value in options.items():
            setattr(self, name, value)
        self.return_step, self.return_scope = return_step, return_scope
        self.return_effects = list(return_effects or [])
        self.exile_effects = list(exile_effects or [])
        self.departing_copy = dict(departing_copy or {})
        self.return_if_successful = return_if_successful
        self.return_to_battlefield = return_to_battlefield
        self.returned_objects = []

    @property
    def entry_options(self):
        return {name: getattr(self, name) for name in (
            'tapped', 'attacking', 'entry_counters', 'typed_entry_counters',
            'transformed', 'face_down_kind', 'tapped_if_types')}

    def apply(self, context, targets=None):
        from .choices_actions import ReturnSpecificToBattlefieldEffect
        from .flicker_composites import _exile_batch

        player = _controller_of(self.source, context)
        source_incarnation = (context.resolving_source_incarnation
            if context.resolving_source_incarnation is not None
            else getattr(self.source, "zone_incarnation", None))
        if self.subject == 'source':
            expected = context.resolving_source_incarnation
            chosen = [self.source] if (self.source is not None
                and (expected is None or self.source.zone_incarnation == expected)) else []
        elif self.subject == 'group':
            # RULE 608.2c: snapshot the ordinary exile selector once before
            # any member moves; return the captured set as one entry batch.
            if self.group is not None:
                from .damage_draw import _mass_group_objects
                chosen = _mass_group_objects(context, self.group, self.group_player,
                                             self.source, (targets or [None])[0], self.selector_filter) or []
            elif self.selector is not None:
                from .damage_draw import _mass_selector_objects
                chosen = _mass_selector_objects(context, self.selector,
                                                self.selector_filter, source=self.source)
            else:
                chosen = []
        elif self.subject == 'previous_targets':
            chosen = list(context.previous_targets)
        elif self.subject == 'event_visits':
            from ..combat import matches_object_filter
            context.recompute()
            chosen = []
            for instance_id, incarnation in (context.trigger_event or {}).get(self.trigger_event_key, []):
                obj = context.state.find_object(instance_id)
                if (obj is not None and obj.zone_incarnation == incarnation
                        and matches_object_filter(obj, self.creature_filter,
                            reference=self.source, state=context.state)):
                    chosen.append(obj)
        elif self._trigger_subject_mode:
            obj = context.state.find_object((context.trigger_event or {}).get(self.trigger_event_key))
            chosen = [obj] if obj is not None else []
        else:
            chosen = list(targets or ([self.target] if self.target is not None else []))
        chosen = [obj for obj in chosen if obj.zone == Zone.BATTLEFIELD]
        # RULE 603.7c: reuse delayed effects' captured target visit, including
        # source captures; a later battlefield visit is a different object.
        if self._captured_target_incarnation is not None:
            chosen = [obj for obj in chosen if obj is self.target
                and obj.zone_incarnation == self._captured_target_incarnation
                and obj.zone == self._captured_target_zone]

        if not chosen:
            return
        # Capture before exile restores a copied/transformed physical card.
        captured = chosen[0].card.as_copy() if self.departing_copy else None
        owner_id = chosen[0].owner_id
        intervening = _build(self.exile_effects, self.source)
        effects = _build(self.return_effects, self.source)
        for obj in chosen:
            context.engine._detach_attachments_from(obj)
        source_was_chosen = (self.source in chosen
            and self.source.zone_incarnation == source_incarnation)
        visits = _exile_batch(context, chosen)
        if self.departing_copy:
            _copy_departing(context, self.source, captured, owner_id, player.id, self.departing_copy, visits)
        objects = [obj for iid, incarnation in visits
                   if (obj := context.state.find_object(iid)) is not None
                   and obj.zone == Zone.EXILE and obj.zone_incarnation == incarnation]
        if not self.return_to_battlefield:
            # RULE 400.7h: an exile-phase grant applies only to the cards
            # actually moved by this instruction. Future return choices
            # belong to that grant, not an unconditional blink return.
            if objects:
                _apply_effects_partitioned(intervening, context, objects, None,
                                          source=self.source, previous_targets=objects)
            return
        returned = ReturnSpecificToBattlefieldEffect(objects, source=self.source,
            under_your_control=self.under_your_control, source_incarnation=source_incarnation,
            source_return_visit=next((visit for visit in visits
                if source_was_chosen and visit[0] == self.source.instance_id), None),
            **self.entry_options)
        if self.return_if_successful:
            effects = [_SuccessfulReturnEffect(effects, self.source)]
        # Entry batches own the successful-return continuation. Keeping the
        # already-built body also preserves measurements across delayed firing.
        returned.after_effects = effects
        # ``return_scope == "owner"``: the exiled card's owner's own next such step (the delayed trigger's controller is
        # still this effect's controller; only the step it waits for changes).
        owner_scope = self.return_scope == 'owner'
        phase = _ReturnPhaseEffect(returned, player.id, self.return_step, 'controller' if owner_scope else self.return_scope,
                                   self.source, step_player_id=owner_id if owner_scope else None)
        _apply_effects_partitioned([*intervening, phase],
                                  context, [], None, source=self.source)
        self.returned_objects = returned.returned_objects
