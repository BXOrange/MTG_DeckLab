"""Runtime effects for the `collect_evidence_x_then_board_damage` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class CollectEvidenceXThenBoardDamageEffect(GameEffect):
    """Incinerator of the Guilty (PAR-30): "Whenever this creature deals
    combat damage to a player, you may collect evidence X. When you do, this
    creature deals X damage to each creature and planeswalker **that
    player** controls."

    "That player" is the combat-damage recipient, read off the firing
    `DAMAGE` event's ``target_id``.

    **Documented simplification:** X — the player's choice of how much
    evidence to collect — is taken as the maximum (every card in the
    controller's graveyard is exiled), since a larger X is strictly better
    for the payoff and costs nothing beyond those graveyard cards; the same
    "auto-pick the strongest line" idiom `RulesEngine.collect_evidence`'s
    own highest-MV-first exile already uses. The RULE 603.11 reflexive "when
    you do" is folded in here rather than fired as its own trigger, because
    the payoff takes no RULE 115 target (an untargeted mass selector).
    """

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        controller = _controller_of(src, context)
        event = context.trigger_event or {}
        victim = None
        vid = event.get("target_id")
        if vid is not None:
            try:
                victim = context.state.player_by_id(vid)
            except (KeyError, ValueError):
                victim = None
        if controller is None or victim is None:
            return
        x = sum(c.mana_value for c in controller.graveyard)
        if x <= 0:
            return
        context.engine.collect_evidence(controller, x)  # exiles all; fires COLLECTED_EVIDENCE
        for obj in list(context.state.battlefield):
            if obj.controller_id == victim.id and (
                getattr(obj, "is_creature", False) or getattr(obj, "is_planeswalker", False)
            ):
                context.deal_damage(obj, x, src)


EffectRegistry.register(
    # Incinerator of the Guilty (PAR-30): dynamic "collect evidence X" +
    # "X damage to each creature and planeswalker that player controls".
    "collect_evidence_x_then_board_damage",
    lambda p: CollectEvidenceXThenBoardDamageEffect(),
)
