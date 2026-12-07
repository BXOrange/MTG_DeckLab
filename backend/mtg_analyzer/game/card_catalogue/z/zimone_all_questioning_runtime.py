"""Runtime effects for the `zimone_all_questioning_end_step` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


def _is_prime(n: int) -> bool:
    """RULE-neutral helper — Zimone's own reminder text enumerates 2, 3, 5,
    7, 11, 13, 17, 19, 23, 29, 31; 1 and 0 are not prime."""
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    i = 3
    while i * i <= n:
        if n % i == 0:
            return False
        i += 2
    return True


class ZimoneAllQuestioningEndStepEffect(GameEffect):
    """"At the beginning of your end step, if a land entered the battlefield
    under your control this turn and you control a prime number of lands,
    create Primo, the Indivisible, a legendary 0/0 green and blue Fractal
    creature token, then put that many +1/+1 counters on it." (Zimone,
    All-Questioning, PAR-60.)

    Self-gating: the "a land entered … this turn" + "prime number of lands"
    intervening-if is checked here at resolution rather than via new
    condition-key plumbing (`GameState.lands_entered_this_turn`, added
    alongside its creature sibling).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ....services.token_database import synthesize_token_card

        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        if int(context.state.lands_entered_this_turn.get(cid, 0)) <= 0:
            return
        land_count = sum(
            1 for o in context.state.permanents_controlled_by(cid) if o.is_land
        )
        if not _is_prime(land_count):
            return
        card = synthesize_token_card(
            "Primo, the Indivisible", power=0, toughness=0,
            colors=["G", "U"], subtypes=["Fractal"],
        )
        card.type_line = "Legendary Creature — Fractal"
        made = context.create_token(cid, card, 1)
        for tok in made or []:
            context.add_counters(tok, land_count, "+1/+1", source=self.source)
        context.recompute()


EffectRegistry.register(
    # "…if a land entered this turn and you control a prime number of lands,
    # create Primo, the Indivisible …" (Zimone, All-Questioning, PAR-60)
    "zimone_all_questioning_end_step",
    lambda p: ZimoneAllQuestioningEndStepEffect(),
)
