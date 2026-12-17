"""Runtime effects for the `collect_evidence_x_then_board_damage` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...costs import COLLECT_EVIDENCE_X, ActivationCost
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


#: "…this creature deals X damage to each creature and planeswalker that player controls." -- the reflexive trigger's body, as
#: data: ``"x"`` is bound to the announced X (`RulesEngine._resume_pay_cost_then`), "that player" is the damaged player the
#: carried trigger event names (``group_player="event_player"``).
_BOARD_DAMAGE_SPECS = [{"type": "damage", "params": {
    "amount": "x", "group_player": "event_player",
    "group": {"zone": "battlefield", "of": "you", "filter": {"card_type_any": ["creature", "planeswalker"]}},
}}]


class CollectEvidenceXThenBoardDamageEffect(GameEffect):
    """Incinerator of the Guilty (PAR-30): "Whenever this creature deals combat
    damage to a player, you may collect evidence X. When you do, this
    creature deals X damage to each creature and planeswalker that player
    controls."

    BUG-108: the controller announces X (RULE 107.3, 601.2b-style: any total up to their graveyard's mana value) as part
    of the optional payment, then picks the graveyard cards that make it (RULE 701.59a: total mana value X or more, any
    number), through the ordinary `pay_cost_then` machinery (`_request_pay_cost_then`, ``COLLECT_EVIDENCE_X``). The
    RULE 603.12 "When you do" is the reflexive trigger it enqueues once the cards are exiled, carrying the damage event
    so "that player" is still the damaged player. Collecting evidence 0 is not offered (nothing to collect, nothing to
    deal): an empty graveyard asks nothing.
    """

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        controller = _controller_of(src, context)
        event = context.trigger_event or {}
        if controller is None or event.get("target_id") is None:
            return
        if sum(c.mana_value for c in controller.graveyard) <= 0:
            return
        context.engine._request_pay_cost_then(
            controller, ActivationCost(collect_evidence=COLLECT_EVIDENCE_X), [], src,
            prompt="Beweise sammeln X?", then_trigger_specs=_BOARD_DAMAGE_SPECS, then_trigger_event=event,
        )


EffectRegistry.register(
    # Incinerator of the Guilty (PAR-30): dynamic "collect evidence X" +
    # "X damage to each creature and planeswalker that player controls".
    "collect_evidence_x_then_board_damage",
    lambda p: CollectEvidenceXThenBoardDamageEffect(),
)
