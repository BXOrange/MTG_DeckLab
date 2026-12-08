"""Chandra, Torch of Defiance's first +1: exile the top card, you may cast it, if you don't she burns each opponent."""
from ...effects.core import EffectRegistry, GameEffect, _controller_of

#: "If you don't, Chandra deals 2 damage to each opponent" -- the parser's own reading of that clause.
_BURN_EACH_OPPONENT = {"type": "damage", "params": {"amount": 2, "selector": "each_opponent"}}


class ChandraExileCastOrBurnEffect(GameEffect):
    def apply(self, context, targets=None):
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        top = player.library[-1] if player.library else None
        if top is not None:
            context.exile(top)
        # RULE 608.2g: the cast is offered now, paid for normally; a land, an uncastable card or a decline all burn.
        context.engine._request_resolution_play(
            player, [top] if top is not None else [], only_spells=True, free=False,
            if_not_cast_specs=[_BURN_EACH_OPPONENT], source=self.source,
        )


EffectRegistry.register("chandra_exile_cast_or_burn", lambda p: ChandraExileCastOrBurnEffect())
