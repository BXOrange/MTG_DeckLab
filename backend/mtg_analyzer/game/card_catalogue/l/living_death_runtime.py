"""Runtime effects for the `living_death` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.returns_graveyards import ReturnFromGraveyardEffect
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect


class LivingDeathEffect(GameEffect):
    """RULE 608.2c/e: exile graveyards, sacrifice boards, return only that exile batch."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        returning = [obj for p in context.state.living_players()
                     for obj in list(p.graveyard) if obj.is_creature]
        with context.state.simultaneous():
            for obj in returning:
                context.exile(obj)
        returning = [obj for obj in returning if obj.zone == Zone.EXILE]
        victims = [obj for obj in context.state.battlefield
                   if obj.is_creature and not obj.cant_be_sacrificed_this_turn]
        with context.state.simultaneous():
            for obj in victims:
                context.engine.put_into_graveyard(obj)
        with context.state.simultaneous():
            for obj in returning:
                if obj.zone == Zone.EXILE:
                    ReturnFromGraveyardEffect(source=self.source)._apply_one(context, obj)


EffectRegistry.register("living_death", lambda p: LivingDeathEffect())
