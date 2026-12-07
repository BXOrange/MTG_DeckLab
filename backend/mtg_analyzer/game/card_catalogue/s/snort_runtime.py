"""Runtime effects for the `snort` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from ...effects.life_sacrifice import _continue_snort
from ...effects.core import EffectRegistry, GameEffect, _controller_of


class SnortEffect(GameEffect):
    """Choose in APNAP order, then discard/draw, then deal the printed damage."""
    def apply(self, context, targets=None):
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        _continue_snort(context.engine, {
            "players": [player.id for player in context.state.living_players_apnap()],
            "accepted": [], "controller_id": controller.id,
            "source_id": getattr(self.source, "instance_id", None),
        })


EffectRegistry.register("snort", lambda params: SnortEffect())
