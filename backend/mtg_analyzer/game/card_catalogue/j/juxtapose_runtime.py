"""Runtime effects for the `juxtapose` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_state import GameState
from ....models.game.player import Player
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of
from ...targeting import TargetSpec
from ...control import exchange_control


class JuxtaposeEffect(GameEffect):
    """"You and target player exchange control of the creature you each
    control with the greatest mana value. Then exchange control of
    artifacts the same way." (Juxtapose) — RULE 701.10's own "the X with
    the greatest mana value" dynamic selection, run twice (creatures, then
    artifacts) against the same pair of players.

    **Documented simplification**: "If two or more permanents a player
    controls are tied for greatest, their controller chooses one of them."
    is read as the lowest ``instance_id`` among the tied permanents (the
    one that entered the battlefield first) rather than an interactive
    choice — a real board tie has no gameplay-relevant difference between
    the tied permanents' mana values, so this one card doesn't justify a
    new interactive-choice type of its own.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="player")

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    @staticmethod
    def _greatest(state: "GameState", player_id: str, want_creature: bool) -> Optional["GameObject"]:
        candidates = [
            o for o in state.permanents()
            if o.controller_id == player_id
            and (o.is_creature if want_creature else bool(o.is_artifact))
        ]
        if not candidates:
            return None
        best_mv = max(o.mana_value or 0 for o in candidates)
        tied = [o for o in candidates if (o.mana_value or 0) == best_mv]
        return min(tied, key=lambda o: o.instance_id)

    def _swap_round(self, context: GameContext, you: "Player", them: "Player", want_creature: bool) -> None:
        mine = self._greatest(context.state, you.id, want_creature)
        theirs = self._greatest(context.state, them.id, want_creature)
        if mine is None or theirs is None:
            return
        exchange_control(context.state, mine, theirs)
        mine.summoning_sick = True
        theirs.summoning_sick = True

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        you = _controller_of(self.source, context)
        them = targets[0] if targets else None
        if you is None or them is None or you is them:
            return
        self._swap_round(context, you, them, want_creature=True)
        self._swap_round(context, you, them, want_creature=False)
        context.recompute()


EffectRegistry.register(
    # PAR-30 (RULE 701.10 residue, Juxtapose) — see JuxtaposeEffect.
    "juxtapose",
    lambda p: JuxtaposeEffect(),
)
