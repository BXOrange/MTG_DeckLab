"""Runtime effects for the `transfer_exiled_with_to_created` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class TransferExiledWithToCreatedEffect(GameEffect):
    """Hand the cards this source exiled (`GameObject.exiled_with_ids`, RULE 607.2a) to the token(s) the earlier clause of this
    resolution created, so *their* "return all cards exiled with ~" leaves-the-battlefield ability finds them (Mechtitan Core's
    Mechtitan: "return all cards exiled with this Vehicle except this card")."""

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None:
            return
        incarnation = context.resolving_source_incarnation
        if incarnation is None:
            incarnation = source.zone_incarnation
        visits = list(context.state.linked_exile_visits.get((source.instance_id, incarnation), []))
        for token in list(getattr(context, "created_objects", None) or []):
            context.state.linked_exile_visits[(token.instance_id, token.zone_incarnation)] = list(visits)
            token.exiled_with_ids = [instance_id for instance_id, _ in visits]


EffectRegistry.register("transfer_exiled_with_to_created", lambda p: TransferExiledWithToCreatedEffect())  # Mechtitan Core
