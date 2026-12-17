"""Runtime effect for the `exile_self_collect_evidence_return` effect type, owned by the card catalogue (ENG-75)."""

from __future__ import annotations

from typing import Any, Optional

from ....models.game.game_object import GameObject, Zone
from ...costs import ActivationCost
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of
from ...rules.graveyard_evidence_mixin import EVIDENCE_COLLECTED, evidence_collected_event


class ExileSelfCollectEvidenceReturnEffect(GameEffect):
    """Lamplight Phoenix's optional death-trigger sequence.

    The "you may" is the trigger's own (`AbilitySpec.optional`). The source has already died, so it moves from its owner's
    graveyard to exile, then the controller collects evidence -- BUG-108: the player picks the graveyard cards that make
    the total (RULE 701.59a), through the `pay_cost_then` machinery (`_request_pay_cost_then`, ``ask=False``), and the
    "if you do" half runs this effect again on a dies event marked `EVIDENCE_COLLECTED`. The return is conditional on
    that collection actually completing; moving through the graveyard immediately before the established self-return
    helper preserves its normal entry and event path without exposing an intermediate game action.
    """

    def __init__(self, amount: int, tapped: bool = True, source: Optional[GameObject] = None) -> None:
        super().__init__(source)
        self.amount = int(amount)
        self.tapped = bool(tapped)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        player = _controller_of(source, context)
        if source is None or player is None:
            return
        event = context.trigger_event or {}
        if event.get(EVIDENCE_COLLECTED):
            self._return(context, source)
            return
        # RULE 601.2h-style: the card being exiled is not part of the evidence (it is exiled first, "exile it and").
        if not context.engine.collect_evidence_possible(player, self.amount, exclude=source):
            return
        context.exile(source)
        if source.zone != Zone.EXILE:
            return
        context.engine._request_pay_cost_then(
            player, ActivationCost(collect_evidence=self.amount),
            [{"type": "exile_self_collect_evidence_return", "params": {"amount": self.amount, "tapped": self.tapped}}],
            source, then_trigger_event=evidence_collected_event(event), ask=False,
        )

    def _return(self, context: GameContext, source: GameObject) -> None:
        if source.zone != Zone.EXILE:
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
