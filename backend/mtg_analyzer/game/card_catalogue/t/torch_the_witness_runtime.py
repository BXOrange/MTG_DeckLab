"""Runtime effects for the `damage_then_investigate_if_excess` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of
from ...targeting import TargetSpec


class DamageThenInvestigateIfExcessEffect(GameEffect):
    """"~ deals twice X damage to target creature. If excess damage was
    dealt to that creature this way, investigate." (Torch the Witness) —
    RULE 120.9's "excess damage" (more than needed to be lethal): the
    dealt amount compared against the target's toughness net of damage
    already marked, read *before* this damage lands — a single atomic
    effect since the check needs that pre-damage snapshot, not the
    post-damage `GameObject.damage_marked` total (which could already
    include unrelated damage from earlier this turn).
    """

    def __init__(
        self, target: Any = None, source: Optional["GameObject"] = None, target_kind: str = "creature",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        x_paid = getattr(self.source, "x_paid", 0) or 0
        amount = x_paid * 2
        if self._excess_dealt(context, target, amount) > 0:
            player = _controller_of(self.source, context)
            if player is not None:
                from ....services.token_database import default_token_database

                clue = default_token_database().get_token("Clue")
                if clue is not None:
                    context.create_token(player.id, clue, 1)

    def _excess_dealt(self, context: GameContext, target: Any, amount: int) -> int:
        before = context.excess_damage_this_way
        context.deal_damage(target, amount, self.source)
        return context.excess_damage_this_way - before


EffectRegistry.register(
    "damage_then_investigate_if_excess",  # Torch the Witness
    lambda p: DamageThenInvestigateIfExcessEffect(
        target=p.get("target"), target_kind=p.get("target_kind", "creature"),
    ),
)
