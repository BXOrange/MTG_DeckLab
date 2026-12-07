"""Runtime effects for the `exile_pool_from_created` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect


class ExilePoolFromCreatedEffect(GameEffect):
    """Hand the cards the immediately preceding impulsive draw exiled to the casting-pool window: after
    `ImpulsiveDrawEffect`, its exiled cards sit in ``context.created_objects`` (MEC-58), and the
    `CastWindowFromExiledPoolEffect` that follows reads the pool from ``context.latest_exiled_visits``."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        context.latest_exiled_visits = [
            (obj, obj.zone_incarnation) for obj in context.created_objects if obj.zone == Zone.EXILE
        ]


EffectRegistry.register(
    "exile_pool_from_created",  # bridge: the impulsive draw's pool becomes the casting-window pool
    lambda p: ExilePoolFromCreatedEffect(),
)
