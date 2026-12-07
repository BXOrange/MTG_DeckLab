"""Runtime effect for the `random_graveyard_exile_copy_loop` effect type, owned by the card catalogue (ENG-75)."""

from __future__ import annotations

from typing import Any, Optional

from ....models.cards.card_query import PERMANENT_CARD_TYPES
from ....models.game.events import EventType, GameEvent
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


def _printed_main_types(card: Any) -> set[str]:
    """The lowercased main-type words on a printed type line (before the em
    dash), for a card *not* on the battlefield (so `GameObject.type_words`'
    always-on "permanent" doesn't apply)."""
    head = str(getattr(card, "type_line", "") or "").partition("—")[0]
    return {w for w in head.strip().lower().split() if w}


_PERMANENT_TYPE_WORDS: frozenset[str] = PERMANENT_CARD_TYPES  # RULE 110.4


class RandomGraveyardExileCopyLoopEffect(GameEffect):
    """"Exile a permanent card from your graveyard at random, then create a
    tapped token that's a copy of that card. If the exiled card is a land
    card, repeat this process." (Sin, Spira's Punishment) — RULE 706
    randomization + RULE 707.2 token copy, looped while each exiled card is
    a land (so it terminates the moment a non-land is hit, or the graveyard
    runs out of permanent cards)."""

    #: A graveyard can't realistically hold this many permanent cards; a
    #: hard stop regardless, so a modeling slip can't spin forever.
    MAX_ITER = 200

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None:
            return
        for _ in range(self.MAX_ITER):
            pool = [
                o for o in list(player.graveyard)
                if _printed_main_types(o.card) & _PERMANENT_TYPE_WORDS
            ]
            if not pool:
                return
            chosen = context.engine.random_choice(pool)
            player.remove_from_zone(chosen, Zone.GRAVEYARD)
            player.add_to_zone(chosen, Zone.EXILE)
            context.state.fire_event(
                GameEvent(
                    EventType.EXILE, player_id=player.id, object=chosen.name,
                    from_zone="graveyard",
                )
            )
            made = context.engine.create_token(player.id, chosen.card, 1) or []
            for tok in made:
                tok.tapped = True
            context.created_objects.extend(made)
            if "land" not in _printed_main_types(chosen.card):
                return


EffectRegistry.register("random_graveyard_exile_copy_loop", lambda p: RandomGraveyardExileCopyLoopEffect())
