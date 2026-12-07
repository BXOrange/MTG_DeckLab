"""Runtime effects for the `triple_exchange` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ....models.game.player import Player
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of
from ...control import gain_control


class TripleExchangeEffect(GameEffect):
    """"Exchange life totals with that player, exchange control of all
    permanents you and that player control, and exchange cards in your
    hands, cards in your libraries, and cards in your graveyards." (Mirror
    Mirror, delayed to "the beginning of the next end step" — see
    `CreateDelayedTriggerEffect`'s ``capture="target_player"``, which
    stamps ``player`` here with the player chosen when the ability first
    resolved, since the delayed firing itself carries no target of its own).

    RULE 701.10's three swaps, all at once. Not modeled as three separate
    registered effects composed in the delayed trigger's own ``effects``
    list: `ExchangeControlEffect`'s battlefield swap only ever handles ONE
    RULE 115-targeted pair, never "every permanent both players control" —
    an untargeted mass form this card is the only one to want — so the
    whole thing is one bespoke effect instead of three ordinary ones.

    Hand/library/graveyard are all owner-scoped zones (RULE 400.3 — each
    player has their own), so "exchanging" their contents genuinely swaps
    **ownership** of every card in them (RULE 701.10h), unlike the
    battlefield swap (control only, ownership never moves for a permanent
    exchange). Exile/command/the stack are untouched — not part of the
    printed effect.
    """

    def __init__(self, source: Optional["GameObject"] = None, player: Optional["Player"] = None) -> None:
        super().__init__(source)
        self.player = player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        you = _controller_of(self.source, context)
        them = self.player
        if you is None or them is None or you is them:
            return
        you.life, them.life = them.life, you.life
        for obj in context.state.permanents():
            if obj.controller_id == you.id:
                gain_control(context.state, obj, them.id)
                obj.summoning_sick = True
            elif obj.controller_id == them.id:
                gain_control(context.state, obj, you.id)
                obj.summoning_sick = True
        context.recompute()
        for zone in (Zone.HAND, Zone.LIBRARY, Zone.GRAVEYARD):
            you_cards = list(you.zones.get(zone, []))
            them_cards = list(them.zones.get(zone, []))
            for obj in you_cards:
                obj.owner_id = them.id
                obj.controller_id = them.id
            for obj in them_cards:
                obj.owner_id = you.id
                obj.controller_id = you.id
            you.zones[zone], them.zones[zone] = them_cards, you_cards


EffectRegistry.register(
    # PAR-30 (RULE 701.10i residue, Mirror Mirror) — see TripleExchangeEffect.
    "triple_exchange",
    lambda p: TripleExchangeEffect(),
)
