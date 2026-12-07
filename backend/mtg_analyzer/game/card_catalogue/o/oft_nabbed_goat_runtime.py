"""Runtime effects for the `owner_draw_others_lose_per_dying_counter` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class OwnerDrawOthersLosePerDyingCounterEffect(GameEffect):
    """"When ~ dies, if it had one or more -1/-1 counters on it, its owner
    draws that many cards and each other player loses that much life."
    (Oft-Nabbed Goat.)

    ``N`` is the ``-1/-1`` count on the firing DIES event's RULE 400.7
    snapshot (the object is already gone). "Its owner" is ~'s owner, not its
    controller — Oft-Nabbed Goat's own ability hands control to an opponent,
    so at death the two usually differ; "each other player" is everyone
    except that owner.
    """

    def __init__(self, counter_kind: str = "-1/-1", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.counter_kind = counter_kind

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        event = context.trigger_event or {}
        n = int((event.get("counters") or {}).get(self.counter_kind, 0) or 0)
        if n <= 0:
            return
        owner = next(
            (p for p in context.state.players if p.id == getattr(self.source, "owner_id", None)),
            None,
        )
        if owner is None:
            return
        context.draw(owner, n)
        for player in context.state.players:
            if player.id != owner.id:
                context.lose_life(player, n)


EffectRegistry.register(
    # "When ~ dies, if it had one or more -1/-1 counters on it, its owner
    # draws that many cards and each other player loses that much life."
    # (Oft-Nabbed Goat) — hand-authored singleton, see the effect's docstring.
    "owner_draw_others_lose_per_dying_counter",
    lambda p: OwnerDrawOthersLosePerDyingCounterEffect(
        counter_kind=str(p.get("counter_kind", "-1/-1")),
    ),
)
