"""Runtime effects for the `oversimplify` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect


class OversimplifyEffect(GameEffect):
    """"Exile all creatures. Each player creates a 0/0 green and blue Fractal
    creature token and puts a number of +1/+1 counters on it equal to the
    total power of creatures they controlled that were exiled this way."
    (Oversimplify, PAR-60.)

    Per-player power totals are snapshotted before the exile (RULE 400.7),
    then one Fractal token per player gets that many +1/+1 counters.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        from ....services.token_database import synthesize_token_card

        totals: dict[str, int] = {}
        creatures = [o for o in list(context.state.battlefield) if o.is_creature]
        for o in creatures:
            pid = o.controller_id
            if pid is not None:
                totals[pid] = totals.get(pid, 0) + max(0, int(o.power or 0))
        for o in creatures:
            context.exile(o)
        for player in list(context.state.players):
            card = synthesize_token_card(
                "Fractal", power=0, toughness=0, colors=["G", "U"], subtypes=["Fractal"],
            )
            made = context.create_token(player.id, card, 1)
            n = totals.get(player.id, 0)
            for tok in made or []:
                if n > 0:
                    context.add_counters(tok, n, "+1/+1", source=self.source)
        context.recompute()


EffectRegistry.register(
    # "Exile all creatures. Each player creates a 0/0 Fractal … +1/+1
    # counters = total power of their exiled creatures." (Oversimplify)
    "oversimplify",
    lambda p: OversimplifyEffect(),
)
