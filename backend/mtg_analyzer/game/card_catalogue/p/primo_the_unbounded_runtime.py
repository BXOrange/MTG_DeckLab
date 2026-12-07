"""Runtime effects for the `base0_combat_damage_fractal` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class Base0CombatDamageFractalEffect(GameEffect):
    """Primo, the Unbounded's second ability — "Whenever one or more
    creatures you control with base power 0 deal combat damage to a player,
    create a 0/0 green and blue Fractal creature token. Put a number of
    +1/+1 counters on it equal to the damage dealt."

    The base-power-0 filter is the trigger's per-contributor ``base_power``
    filter (PAR-131). This effect reads `EventType.CREATURES_DEALT_COMBAT_
    DAMAGE_TO_PLAYER`'s ``base_power_0_amount`` (stamped by
    `combat_mixin._apply_combat_damage`) for the counter count — the combat
    damage those base-power-0 creatures dealt to that player this step.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ....services.token_database import synthesize_token_card

        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        event = context.trigger_event or {}
        n = int(event.get("base_power_0_amount") or event.get("amount") or 0)
        card = synthesize_token_card(
            "Fractal", power=0, toughness=0, colors=["G", "U"], subtypes=["Fractal"],
        )
        made = context.create_token(cid, card, 1)
        for tok in made or []:
            if n > 0:
                context.add_counters(tok, n, "+1/+1", source=self.source)
        context.recompute()


EffectRegistry.register(
    # Primo, the Unbounded's second ability — base-power-0 creatures deal
    # combat damage -> sized Fractal token. (PAR-60 round 4)
    "base0_combat_damage_fractal",
    lambda p: Base0CombatDamageFractalEffect(),
)
