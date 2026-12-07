"""Runtime effects for the `descendants_fury_sacrifice` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class DescendantsFurySacrificeEffect(GameEffect):
    """Descendants' Fury triggered ability (MEC-72).

    Prompts the controller with an optional choice to sacrifice one of the
    creatures that dealt combat damage to a player.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        event = context.trigger_event
        contributor_ids = event.get("contributor_ids") if event else []
        candidates = [
            context.state.find_object(iid)
            for iid in contributor_ids
        ]
        candidates = [
            c for c in candidates
            if c is not None and c in context.state.battlefield and c.controller_id == player.id
        ]
        if not candidates:
            return
        context.engine._request_choose_objects(
            player,
            candidates,
            action="sacrifice_for_descendants_fury",
            count=1,
            optional=True,
            prompt="Kreatur für Nachfahrenzorn opfern",
            source=self.source,
        )


EffectRegistry.register(
    "descendants_fury_sacrifice",
    lambda p: DescendantsFurySacrificeEffect(),
)
