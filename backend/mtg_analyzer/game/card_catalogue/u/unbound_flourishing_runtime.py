"""Runtime effects for the `double_cast_x` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.returns_graveyards import _is_permanent_card_obj
from ...effects.core import EffectRegistry, GameContext, GameEffect


class DoubleCastXEffect(GameEffect):
    """Unbound Flourishing's first ability — "Whenever you cast a permanent
    spell with a mana cost that contains {X}, double the value of X."

    Finds the just-cast spell's `StackItem` (via the SPELL_CAST event's
    ``instance_id``) and doubles its announced X (RULE 107.3-adjacent) so
    the spell's own resolution — X entering counters, an X/X body, X tokens
    — sees 2X.

    Documented simplification: the trigger fires for every {X} spell you
    cast; this effect no-ops unless the spell is a *permanent* spell (the
    clause's own scope), and doubles the value on the stack item already
    announced rather than as a RULE 614 cast-announcement replacement —
    the same board state for every permanent spell in scope.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        event = context.trigger_event or {}
        iid = event.get("instance_id")
        if iid is None:
            return
        for item in list(context.state.stack):
            obj = getattr(item, "obj", None)
            if obj is None or obj.instance_id != iid:
                continue
            if not _is_permanent_card_obj(obj):
                return
            if getattr(item, "x", 0):
                item.x = int(item.x) * 2
            if getattr(obj, "x_paid", 0):
                obj.x_paid = int(obj.x_paid) * 2
            return


EffectRegistry.register(
    # Unbound Flourishing's first ability — double a permanent spell's
    # announced X on the stack. (PAR-60 round 4)
    "double_cast_x",
    lambda p: DoubleCastXEffect(),
)
