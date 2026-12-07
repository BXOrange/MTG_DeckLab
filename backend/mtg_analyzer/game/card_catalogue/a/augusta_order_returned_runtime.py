"""Runtime effects for the `each_player_exile_from_graveyard_then_counters` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect
from ...targeting import TargetSpec


class EachPlayerExileFromGraveyardThenCountersEffect(GameEffect):
    """"Whenever Augusta attacks, each player exiles a card from their
    graveyard. When one or more nonland cards are exiled this way, put that
    many +1/+1 counters on target attacking creature." (Augusta, Order
    Returned, PAR-60.)

    A single atomic effect over one shared RULE 115 target (``creature`` +
    ``{"attacking": True}``), the same "two targeting effects would
    double-prompt" reason `CounterUntapGrantKeywordEffect` is one effect.
    Documented simplification: "each player exiles a card **of their
    choice**" is modeled as auto-exiling each player's oldest graveyard card
    — the interactive per-player pick would need the `SacrificeEffect.
    _sacrifice_each_in_order` deferred-choice chain threaded through the
    counter payoff, disproportionate for one card; the payoff (growth
    scaled by how many nonland cards were dredged up) is preserved.
    """

    def __init__(
        self, target: Any = None, source: Optional["GameObject"] = None,
        target_kind: str = "creature",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(
            kind=target_kind, creature_filter={"attacking": True},
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        nonland = 0
        for player in context.state.players:
            if not player.graveyard:
                continue
            card_obj = player.graveyard[0]  # oldest — see class docstring
            was_land = bool(getattr(card_obj, "is_land", False))
            context.exile(card_obj)
            if not was_land:
                nonland += 1
        if nonland > 0 and target is not None:
            context.add_counters(target, nonland, "+1/+1", source=self.source)
            context.recompute()


EffectRegistry.register(
    # "each player exiles a card from their graveyard. When one or more
    # nonland cards are exiled this way, put that many +1/+1 counters on
    # target attacking creature." (Augusta, Order Returned, PAR-60)
    "each_player_exile_from_graveyard_then_counters",
    lambda p: EachPlayerExileFromGraveyardThenCountersEffect(
        target_kind=p.get("target_kind", "creature"),
    ),
)
