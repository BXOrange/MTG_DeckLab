"""Runtime effects for the `kindred_summons` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class KindredSummonsEffect(GameEffect):
    """Resolve Kindred Summons after its creature-type choice (MEC-72).

    Counts creatures controller controls of the chosen type, then reveals
    until that many creature cards of the chosen type are revealed, putting
    them onto the battlefield and shuffling the rest into the library.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ... import continuous
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        chosen = str(getattr(self.source, "chosen_type", "") or "").lower()
        if not chosen:
            return
        x = sum(
            1 for o in context.state.battlefield
            if o.controller_id == player.id and o.is_creature and continuous.has_subtype(o, chosen)
        )
        context.engine.reveal_until_creature_type(
            player,
            creature_types=[chosen],
            count=x,
            hit_destination="battlefield",
            rest_destination="library_shuffled",
        )


EffectRegistry.register(
    "kindred_summons",
    lambda p: KindredSummonsEffect(),
)
