"""Runtime effects for the `exile_self_and_grantor_until_attack` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect


class ExileSelfAndGrantorUntilAttackEffect(GameEffect):
    """Meandered Towershell's granted attack ability (RULE 603.7/400.7).

    The creature controls its own granted trigger, independently of the Aura.
    Both exile visits are captured; the Aura can return only attached to the
    exact creature this delayed ability returned.
    """
    capture_grantor = True
    grantor = None
    grantor_incarnation = None

    def apply(self, context: GameContext, targets=None) -> None:
        from ....models.game.game_state import DelayedTrigger

        creature = self.source
        aura = self.grantor
        item = getattr(context, "resolving_stack_item", None)
        source_incarnation = getattr(item, "source_zone_incarnation", None)
        if creature is None or creature not in context.state.battlefield or (
            source_incarnation is not None and creature.zone_incarnation != source_incarnation
        ):
            return
        controller_id = context.resolving_controller_id or creature.controller_id
        context.exile(creature)
        if aura is not None and aura in context.state.battlefield and aura.zone_incarnation == self.grantor_incarnation:
            context.exile(aura)
        else:
            aura = None
        context.state.delayed_triggers.append(DelayedTrigger(
            controller_id=controller_id, step="declare_attackers", scope="controller",
            min_turn=context.state.internal_turn.number + 1,
            effects=[ReturnExiledCreatureAndAuraEffect(creature, aura, source=creature)],
        ))


class ReturnExiledCreatureAndAuraEffect(GameEffect):
    """RULE 400.7/303.4f: return the captured creature, then its captured Aura attached."""

    def __init__(self, creature, aura, source=None):
        super().__init__(source)
        self.creature = creature
        self.aura = aura
        self.creature_incarnation = creature.zone_incarnation
        self.aura_incarnation = getattr(aura, "zone_incarnation", None)

    def apply(self, context: GameContext, targets=None) -> None:
        creature, aura = self.creature, self.aura
        if creature.zone != Zone.EXILE or creature.zone_incarnation != self.creature_incarnation:
            return
        context.return_from_graveyard(
            creature, "battlefield_attacking", controller_id=context.resolving_controller_id,
        )
        if (creature not in context.state.battlefield or aura is None or aura.zone != Zone.EXILE
                or aura.zone_incarnation != self.aura_incarnation):
            return
        if context.engine._attachment_legal(aura, creature, check_control=False):
            context.return_from_graveyard(aura, "battlefield", attach_to=creature)


EffectRegistry.register("exile_self_and_grantor_until_attack", lambda p: ExileSelfAndGrantorUntilAttackEffect())
