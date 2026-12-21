"""A resolve-time cascade grant for a player's next spell this turn."""
from __future__ import annotations

from .core import GameEffect, _controller_of


class GrantNextSpellCascadeEffect(GameEffect):
    def apply(self, context, targets=None):
        player = self._operand_player(context, targets, {"of": "previous_player"})
        if player is None:
            # "the next spell **you** cast this turn has cascade" (TARDIS): no earlier clause named a player, so the
            # grant is the ability controller's own.
            player = _controller_of(self.source, context)
        if player is None:
            return
        # RULE 702.85a: the chosen player's next cast receives its own cascade trigger.
        context.state.next_spell_cascade_grants.append({
            "player_id": player.id, "turn": context.state.internal_turn.number,
        })
