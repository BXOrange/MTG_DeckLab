"""Runtime effects for the `gift_of_immortality_dies` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect


class GiftOfImmortalityDiesEffect(GameEffect):
    """Return the dying host and remember its new incarnation for the Aura.

    RULE 400.7e/f/j: the death trigger can find only the immediate graveyard
    visits of its host and Aura, then the delayed effect can find the host
    returned by this effect, rather than a later permanent using the same id.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ....models.game.game_state import DelayedTrigger

        event = context.trigger_event or {}
        creature = context.state.find_object(event.get("instance_id"))
        host_id = host_incarnation = None
        if (creature is not None and creature.zone == Zone.GRAVEYARD
                and creature.zone_incarnation == event.get("graveyard_incarnation")):
            context.return_from_graveyard(creature, "battlefield")
            if creature.zone == Zone.BATTLEFIELD:
                host_id = creature.instance_id
                host_incarnation = creature.zone_incarnation
        source_incarnation = event.get("source_zone_incarnation")
        aura_incarnation = source_incarnation + 1 if source_incarnation is not None else None
        context.state.delayed_triggers.append(
            DelayedTrigger(
                controller_id=getattr(self.source, "controller_id", None)
                or context.active_player.id,
                step="end",
                scope="any",
                effects=[ReturnSelfAttachedEffect(
                    attach_to_id=host_id, host_incarnation=host_incarnation,
                    aura_incarnation=aura_incarnation, source=self.source,
                )],
                description="Gift of Immortality: Aura re-attach",
            )
        )


class ReturnSelfAttachedEffect(GameEffect):
    """Return the remembered Aura attached to the exact returned permanent.

    RULE 303.4i: an undefined or illegal host leaves the Aura in its graveyard;
    it must not enter unattached and generate an erroneous entry event.
    """

    def __init__(self, attach_to_id: Optional[int] = None,
                 host_incarnation: Optional[int] = None,
                 aura_incarnation: Optional[int] = None,
                 source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.attach_to_id = attach_to_id
        self.host_incarnation = host_incarnation
        self.aura_incarnation = aura_incarnation

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        # Resolve ids against the current state, including after snapshot undo.
        aura = context.state.find_object(getattr(self.source, "instance_id", None))
        host = context.state.find_object(self.attach_to_id) if self.attach_to_id is not None else None
        if (aura is None or aura.zone != Zone.GRAVEYARD
                or aura.zone_incarnation != self.aura_incarnation
                or host is None or host.zone != Zone.BATTLEFIELD
                or host.zone_incarnation != self.host_incarnation
                or not context.engine._attachment_legal(aura, host, check_control=False)):
            return
        context.return_from_graveyard(aura, "battlefield", attach_to=host)
        context.recompute()


EffectRegistry.register(
    # "…return that card under its owner's control. Return this card
    # attached to that creature at the beginning of the next end step."
    # (Gift of Immortality, PAR-60)
    "gift_of_immortality_dies",
    lambda p: GiftOfImmortalityDiesEffect(),
)
