"""Runtime effects for the `intermediate_chirography_l3` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class IntermediateChirographyL3Effect(GameEffect):
    """Intermediate Chirography's level-3 body — "At the beginning of each
    end step, if a modified creature died under your control this turn,
    create a 2/1 white and black Inkling creature token with flying."

    Self-gates on `GameState.modified_creatures_died_this_turn` (a
    ``creatures_died_this_turn`` sibling), the same inline-gate idiom
    `ZimoneAllQuestioningEndStepEffect` uses rather than a `static_
    conditions` intervening-if. Fires at every player's end step (no
    ``phase_relation``); the level-3 gate is on the trigger.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ....services.token_database import synthesize_token_card

        cid = getattr(self.source, "controller_id", None)
        if cid is None:
            return
        if context.state.modified_creatures_died_this_turn.get(cid, 0) <= 0:
            return
        card = synthesize_token_card(
            "Inkling", power=2, toughness=1, colors=["W", "B"],
            subtypes=["Inkling"], keywords=["Flying"],
        )
        context.create_token(cid, card, 1)


EffectRegistry.register(
    # Intermediate Chirography level 3 — "at the beginning of each end step,
    # if a modified creature died under your control this turn, create an
    # Inkling." (PAR-60 round 4)
    "intermediate_chirography_l3",
    lambda p: IntermediateChirographyL3Effect(),
)
