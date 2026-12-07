"""Runtime effects for the `redoubled_stormsinger_copies` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class RedoubledStormsingerCopiesEffect(GameEffect):
    """"Whenever this creature attacks, for each creature token you control
    that entered this turn, create a tapped and attacking token that's a
    copy of that token." (Redoubled Stormsinger, PAR-60.)

    Each copy is appended to `GameContext.created_objects` so a following
    ``create_delayed_trigger`` with ``capture="created_objects"`` +
    ``sacrifice_specific`` picks them up for the "sacrifice those tokens at
    the beginning of the next end step" clause.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        turn = context.state.internal_turn.number
        originals = [
            o for o in context.state.permanents_controlled_by(cid)
            if o.is_creature and getattr(o, "is_token", False) and o is not self.source
            and getattr(o, "turn_entered", None) == turn
        ]
        for tok in originals:
            for copy in context.engine.copy_permanent(cid, tok, 1) or []:
                context.set_tapped(copy, tapped=True)
                context.engine.put_onto_battlefield_attacking(copy)
                context.created_objects.append(copy)
        context.recompute()


EffectRegistry.register(
    # "…for each creature token you control that entered this turn, create a
    # tapped and attacking token that's a copy of that token." (Redoubled
    # Stormsinger, PAR-60)
    "redoubled_stormsinger_copies",
    lambda p: RedoubledStormsingerCopiesEffect(),
)
