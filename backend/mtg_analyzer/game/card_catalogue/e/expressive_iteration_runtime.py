"""Runtime effects for the `expressive_iteration` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class ExpressiveIterationEffect(GameEffect):
    """"Look at the top three cards of your library. Put one of them into
    your hand, put one of them on the bottom of your library, and exile one
    of them. You may play the exiled card this turn." (Expressive Iteration,
    PAR-60.)

    Two interactive picks: the hand card (``"library_to_hand"``), then which
    of the remaining two to exile (``"choose_permanent"`` stamps the id,
    `expressive_iteration_exile_step` finishes — exile it with a
    this-turn play window, the last card to the bottom).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context) or context.active_player
        if player is None or not player.library:
            return
        top3 = list(reversed(player.library[-3:]))  # top-of-library first
        # Stashed on the state, not the source: a resolving *spell* has
        # already left the stack by the time `then_specs` run and cannot be
        # recovered by instance id (`_object_by_instance_id`).
        context.state._expressive_iteration_ids = [o.instance_id for o in top3]
        context.state._expressive_iteration_player = player.id
        context.engine._request_choose_objects(
            player, top3, "library_to_hand", count=1, optional=False,
            prompt="Expressive Iteration: eine Karte auf die Hand",
            source=self.source,
            then_specs=[{"type": "expressive_iteration_exile_step", "params": {}}],
        )


EffectRegistry.register(
    # "Look at the top three cards … one to hand, one to bottom, exile one
    # (playable this turn)." (Expressive Iteration, PAR-60)
    "expressive_iteration",
    lambda p: ExpressiveIterationEffect(),
)
