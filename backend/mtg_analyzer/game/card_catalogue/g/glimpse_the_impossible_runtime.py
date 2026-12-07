"""Runtime effects for the `glimpse_arm_cleanup` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ...effects.counters_tokens import CreateTokenEffect
from ...effects.library import ReturnRemainingExiledEffect
from ...effects.core import EffectRegistry, GameContext, GameEffect


#: Printed text of the Eldrazi Spawn token Glimpse the Impossible makes (its sacrifice mana ability).
_SPAWN_ORACLE = "Sacrifice this token: Add {C}."


class GlimpseCleanupEffect(GameEffect):
    """RULE 603.7 delayed trigger body for Glimpse the Impossible: "at the beginning of the next end step, if any of
    those cards remain exiled, put them into your graveyard, then create a 0/1 colorless Eldrazi Spawn creature token
    for each card put into your graveyard this way." Only the cards still in exile move (the rest were cast or played
    and have left exile), and the token count is exactly the number that moved. ``instance_ids`` is plain data, so
    it survives `GameState.clone`."""

    def __init__(self, instance_ids: list[int], source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.instance_ids = list(instance_ids)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        leftovers = []
        for iid in self.instance_ids:
            obj = context.state.find_object(iid)
            if obj is not None and obj.zone == Zone.EXILE:
                leftovers.append(iid)
        if not leftovers:
            return
        ReturnRemainingExiledEffect(leftovers, source=self.source).apply(context)
        CreateTokenEffect(
            count=len(leftovers), token_name="Eldrazi Spawn", power=0, toughness=1, colors=[],
            subtypes=["Eldrazi", "Spawn"], oracle_text=_SPAWN_ORACLE, source=self.source,
        ).apply(context)


class ArmGlimpseCleanupEffect(GameEffect):
    """Arm the end-step cleanup for the cards the preceding impulsive draw exiled (``context.created_objects``).
    Mirrors `GraveyardImpulsiveCastEffect`'s delayed-trigger arming: `DelayedTrigger` with ``step="end"`` and
    ``scope="any"`` is "the next end step" of any turn."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ....models.game.game_state import DelayedTrigger  # function-scoped: game_state imports effects

        controller_id = getattr(self.source, "controller_id", None) or context.active_player.id
        exiled_ids = [obj.instance_id for obj in context.created_objects if obj.zone == Zone.EXILE]
        if not exiled_ids:
            return
        source_name = self.source.name if self.source is not None else None
        context.state.delayed_triggers.append(DelayedTrigger(
            controller_id=controller_id, step="end", scope="any",
            effects=[GlimpseCleanupEffect(exiled_ids, source=self.source)],
            description=f"{source_name}: übrige Karten ins Grab, Eldrazi-Brut" if source_name else "",
        ))


EffectRegistry.register(
    "glimpse_arm_cleanup",  # Glimpse the Impossible: arm the next-end-step leftover cleanup
    lambda p: ArmGlimpseCleanupEffect(),
)
