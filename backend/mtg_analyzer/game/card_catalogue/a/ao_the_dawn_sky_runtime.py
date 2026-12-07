"""Runtime effects for the `budget_dig_onto_battlefield` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.returns_graveyards import _is_permanent_card_obj
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class BudgetDigOntoBattlefieldEffect(GameEffect):
    """"Look at the top N cards of your library. Put any number of nonland
    permanent cards with total mana value M or less from among them onto the
    battlefield. Put the rest on the bottom of your library in a random
    order." (Ao, the Dawn Sky's first mode, PAR-60.)

    Documented simplification: "any number … with total mana value M or
    less" is auto-resolved greedily — take nonland permanent cards
    cheapest-first while the running total stays within ``budget`` — rather
    than an interactive multi-pick.
    """

    def __init__(
        self, look: int = 7, budget: int = 4, source: Optional["GameObject"] = None,
    ) -> None:
        super().__init__(source)
        self.look = int(look)
        self.budget = int(budget)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        import random

        player = _controller_of(self.source, context)
        if player is None or not player.library:
            return
        looked = []
        for _ in range(min(self.look, len(player.library))):
            obj = player.library[-1]
            context.state.reveal_card(obj, player.id)
            looked.append(player.library.pop())
        cands = sorted(
            (o for o in looked if _is_permanent_card_obj(o) and not o.card.is_land),
            key=lambda o: int(getattr(o, "mana_value", 0) or 0),
        )
        taken: list[GameObject] = []
        total = 0
        for o in cands:
            mv = int(getattr(o, "mana_value", 0) or 0)
            if total + mv <= self.budget:
                total += mv
                taken.append(o)
        for o in taken:
            context.engine._put_searched_card(player, o, "battlefield")
        rest = [o for o in looked if o not in taken]
        random.shuffle(rest)
        for o in rest:
            o.zone = Zone.LIBRARY
            player.library.insert(0, o)
        context.recompute()


EffectRegistry.register(
    # "Look at the top N cards. Put any number of nonland permanent cards
    # with total mana value M or less onto the battlefield …" (Ao, the Dawn
    # Sky's first mode, PAR-60)
    "budget_dig_onto_battlefield",
    lambda p: BudgetDigOntoBattlefieldEffect(
        look=int(p.get("look", 7)), budget=int(p.get("budget", 4)),
    ),
)
