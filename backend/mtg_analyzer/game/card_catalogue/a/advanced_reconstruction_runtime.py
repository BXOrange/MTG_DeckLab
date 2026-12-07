"""Runtime effects for the `advanced_reconstruction_l1` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class AdvancedReconstructionL1Effect(GameEffect):
    """Advanced Reconstruction's level-1 body — "At the beginning of your
    first main phase, mill a card, then exile a card from your graveyard at
    random. You may play the exiled card this turn."

    Mill + a uniformly-random graveyard pick + `RulesEngine._grant_temp_
    play_permission` (a normal-cost "you may play this" window, not a free
    cast).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        import random

        player = _controller_of(self.source, context)
        if player is None:
            return
        context.mill(player, 1)
        if not player.graveyard:
            return
        pick = random.choice(list(player.graveyard))
        context.exile(pick)
        name = self.source.name if self.source is not None else "Advanced Reconstruction"
        context.engine._grant_temp_play_permission(pick, player, name, True, None)


EffectRegistry.register(
    # Advanced Reconstruction level 1 — "mill a card, then exile a card from
    # your graveyard at random. You may play it this turn." (PAR-60 round 4)
    "advanced_reconstruction_l1",
    lambda p: AdvancedReconstructionL1Effect(),
)
