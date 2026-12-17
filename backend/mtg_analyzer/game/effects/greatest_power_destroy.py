"""Per-opponent "greatest power" destruction (Highcliff Felidar, Commander Cube singleton batch).

"For each opponent, choose a creature with the greatest power among creatures that player controls. Destroy those
creatures." The choice is made per opponent, from that opponent's own creatures, so one creature per opponent is
destroyed and the set can be as large as the number of opponents.
"""
from __future__ import annotations

from typing import Any, Optional

from .. import continuous
from .core import EffectRegistry, GameContext, GameEffect, _controller_of


class DestroyGreatestPowerPerOpponentEffect(GameEffect):
    """RULE 701.8: destroy one creature with the greatest power from each opponent's creatures.

    Power is read after a RULE 613 recompute, since the layer engine owns derived power. The controller chooses (RULE
    608.2d) among the creatures tied for the greatest power of one opponent; a single leader, or an opponent without
    creatures, asks nothing. The opponents are the ordinary `for_each` over `each_opponent` (one question per tied
    opponent, in turn order, the whole loop one simultaneous instruction -- RULE 603.2c), whose body is this same
    effect handed one opponent as its target.
    """

    def __init__(self, source: Optional[Any] = None) -> None:
        super().__init__(source)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ...models.game.player import Player

        opponent = next((t for t in (targets or []) if isinstance(t, Player)), None)
        if opponent is None:
            context.engine._apply_effect_specs(
                [{"type": "for_each", "params": {
                    "over": {"players": "each_opponent", "simultaneous": True},
                    "effects": [{"type": "destroy_greatest_power_per_opponent", "params": {}}],
                }}],
                self.source,
            )
            return
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        # RULE 613: derived power is only current after a layer recompute (see CLAUDE.md's derived-state invariant).
        continuous.recompute(context.state)
        creatures = [o for o in context.state.battlefield if o.is_creature and o.controller_id == opponent.id]
        if not creatures:
            return
        top = max(int(o.power or 0) for o in creatures)
        leaders = [o for o in creatures if int(o.power or 0) == top]
        if len(leaders) == 1:
            context.destroy(leaders[0], can_be_regenerated=True)
            return
        context.engine._request_choose_objects(
            controller, leaders, "destroy", count=1, source=self.source,
            prompt=f"Wähle eine Kreatur mit der größten Stärke von {opponent.name}",
        )


EffectRegistry.register(
    "destroy_greatest_power_per_opponent",  # Highcliff Felidar
    lambda p: DestroyGreatestPowerPerOpponentEffect(),
)
