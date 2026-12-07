"""Runtime effects for the `exile_opponent_graveyards_copy_creature` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameEffect, _controller_of


class ExileOpponentGraveyardsCopyCreatureEffect(GameEffect):
    """Exile opponents' graveyards, then announce the reflexive optional target."""

    def apply(self, context, targets=None):
        player = _controller_of(self.source, context)
        if player is None:
            return
        candidates = []
        with context.state.simultaneous():
            for opponent in context.state.living_players_apnap():
                if opponent.id == player.id:
                    continue
                for obj in list(opponent.graveyard):
                    context.exile(obj)
                    if obj.is_creature and obj.zone == Zone.EXILE:
                        candidates.append(obj)
        if candidates:
            context.enqueue_reflexive_trigger([{"type": "copy_exiled_creature_as_artifact", "params": {
                "records": [{"id": obj.instance_id, "incarnation": obj.zone_incarnation} for obj in candidates],
            }}], self.source)


EffectRegistry.register('exile_opponent_graveyards_copy_creature', lambda p: ExileOpponentGraveyardsCopyCreatureEffect())
