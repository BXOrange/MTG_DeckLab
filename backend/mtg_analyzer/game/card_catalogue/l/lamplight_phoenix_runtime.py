"""Runtime effect for the `exile_self_collect_evidence_return` effect type, owned by the card catalogue (ENG-75)."""

from __future__ import annotations

from typing import Any, Optional

from ....models.game.game_object import GameObject, Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class ExileSelfCollectEvidenceReturnEffect(GameEffect):
    """Lamplight Phoenix's optional death-trigger sequence.

    The source has already died, so it moves from its owner's graveyard to
    exile, then the controller collects evidence.  The return is conditional
    on that collection actually completing; moving through the graveyard
    immediately before the established self-return helper preserves its
    normal entry and event path without exposing an intermediate game action.
    """

    def __init__(self, amount: int, tapped: bool = True, source: Optional[GameObject] = None) -> None:
        super().__init__(source)
        self.amount = int(amount)
        self.tapped = bool(tapped)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        
        source = self.source
        player = _controller_of(source, context)
        if source is None or player is None or not context.engine.collect_evidence_possible(player, self.amount):
            return
        context.exile(source)
        if source.zone != Zone.EXILE or not context.engine.collect_evidence(player, self.amount):
            return
        owner = context.state.player_by_id(source.owner_id)
        if owner is None:
            return
        context.engine._move_to_graveyard(source)  # RULE 614.1: exile to graveyard first, then the return
        if source.zone != Zone.GRAVEYARD:
            return  # a graveyard replacement (Rest in Peace) kept it from reaching the graveyard to be returned
        context.return_from_graveyard(
            source, "battlefield_tapped" if self.tapped else "battlefield"
        )


EffectRegistry.register(
    "exile_self_collect_evidence_return",
    lambda p: ExileSelfCollectEvidenceReturnEffect(
        amount=int(p.get("amount", 0) or 0), tapped=bool(p.get("tapped", True)),
    ),
)
