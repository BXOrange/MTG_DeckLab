"""Runtime effects for the `nils_end_step_counters` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class NilsEndStepCountersEffect(GameEffect):
    """Nils, Discipline Enforcer's first ability — "At the beginning of your
    end step, for each player, put a +1/+1 counter on up to one target
    creature that player controls."

    Documented simplification: "up to one target creature that player
    controls" is auto-resolved per player rather than an interactive pick —
    Nils's controller would spread counters to grow their own board and to
    load opponents' best attackers with the (clause-2) attack tax, so the
    pick is that player's highest-power creature.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        for player in list(context.state.players):
            creatures = [
                o for o in context.state.permanents_controlled_by(player.id) if o.is_creature
            ]
            if not creatures:
                continue
            pick = max(creatures, key=lambda o: int(o.power or 0))
            context.add_counters(pick, 1, "+1/+1", source=self.source)
        context.recompute()


EffectRegistry.register(
    # Nils, Discipline Enforcer — "for each player, put a +1/+1 counter on
    # up to one target creature that player controls." (PAR-60 round 4)
    "nils_end_step_counters",
    lambda p: NilsEndStepCountersEffect(),
)
