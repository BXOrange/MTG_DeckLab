"""Runtime effects for the `abstract_performance` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ....models.game.events import EventType, GameEvent
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class AbstractPerformanceEffect(GameEffect):
    """"Exile the top four cards of your library in a face-down pile, then
    exile the top four cards of your library in a face-up pile. An opponent
    chooses one of those piles. Put that pile into your graveyard. Look at
    the cards in the other pile. You may cast a spell from among them
    without paying its mana cost. Put the rest into your hand." (Abstract
    Performance, PAR-60.)

    Documented simplification: "an opponent chooses one of those piles" is
    auto-resolved — the pile with the higher total mana value goes to your
    graveyard (the denial an opponent would pick). From the kept pile, the
    highest-mana-value non-land card gets a this-turn free-cast window; the
    rest go to your hand.
    """

    _PILE = 4

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return

        def _take(n: int) -> list[GameObject]:
            out: list[GameObject] = []
            for _ in range(n):
                if not player.library:
                    break
                out.append(player.library.pop())
            return out

        pile_a = _take(self._PILE)
        pile_b = _take(self._PILE)
        if not pile_a and not pile_b:
            return

        def _mv(pile: list[GameObject]) -> int:
            return sum(int(getattr(o, "mana_value", 0) or 0) for o in pile)

        to_graveyard, kept = (
            (pile_a, pile_b) if _mv(pile_a) >= _mv(pile_b) else (pile_b, pile_a)
        )
        for o in to_graveyard:
            context.engine._move_to_graveyard(o)  # RULE 614.1: the pile is put into the graveyard
        spells = sorted(
            (o for o in kept if not o.card.is_land),
            key=lambda o: int(getattr(o, "mana_value", 0) or 0),
            reverse=True,
        )
        free = spells[0] if spells else None
        name = self.source.name if self.source is not None else "Abstract Performance"
        for o in kept:
            if o is free:
                o.zone = Zone.EXILE
                player.exile.append(o)
                context.state.fire_event(GameEvent(
                    EventType.EXILE, player_id=player.id, object=o.name, from_zone="library",
                ))
                context.engine._grant_temp_play_permission(o, player, name, True, None)
                context.state.free_cast_instance_ids.add(o.instance_id)
            else:
                o.zone = Zone.HAND
                player.hand.append(o)


EffectRegistry.register(
    # "Exile two piles of four. An opponent chooses one -> graveyard. From
    # the other, cast one spell free; rest to hand." (Abstract Performance)
    "abstract_performance",
    lambda p: AbstractPerformanceEffect(),
)
