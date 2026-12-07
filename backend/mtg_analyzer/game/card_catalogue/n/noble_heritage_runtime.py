"""Runtime effects for the `each_player_counter_then_protection` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.player import Player
from ...effects.library import PlayerShieldEffect
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class EachPlayerMayCounterThenProtectionEffect(GameEffect):
    """"Each player may put two +1/+1 counters on a creature they control.
    For each opponent who does, you gain protection from that player until
    your next turn." (Noble Heritage, MEC-62)

    MVP simplification: this engine has no genuine per-player-in-sequence
    "may" chooser yet (each of several players independently offered a real
    optional decision, in turn, before the next clause reads the results) —
    every living player who controls at least one creature is assumed to
    accept, the same "auto-chosen, no chooser in MVP" call this codebase
    already makes for an untargeted optional decision elsewhere
    (`_discard_instead_of_non_first_draw_replacement`'s own docstring, for
    Chains of Mephistopheles), and a reasonable one here specifically since
    accepting is pure upside for every player who's offered it. The
    counters land on that player's own commander if they control one, else
    the first creature on the battlefield in board order — deterministic,
    not a real choice.

    "For each opponent who does" then reads back which opponents actually
    received counters (only players who controlled a creature at all) and
    grants this effect's own controller one `PlayerShieldEffect` per such
    opponent (RULE 611.2b "until your next turn", swept in `GameEngine.
    begin_turn`) — see that class's own docstring for the damage-only scope
    "protection from a player" covers here.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        state = context.state
        accepted: list["Player"] = []
        for player in state.living_players():
            creatures = [
                o for o in state.battlefield
                if o.controller_id == player.id and o.is_creature
            ]
            if not creatures:
                continue
            chosen = next((o for o in creatures if o.is_commander), creatures[0])
            chosen.add_counters("+1/+1", 2)
            accepted.append(player)
        if accepted:
            context.recompute()
        for player in accepted:
            if player.id == controller.id:
                continue
            controller.player_effects.append(PlayerShieldEffect(
                life_locked=False, protection_from_everything=False,
                protected_from_player_id=player.id,
                until_next_turn_of=controller.id, source=self.source,
            ))


EffectRegistry.register(
    # MEC-62: "Each player may put two +1/+1 counters on a creature they
    # control. For each opponent who does, you gain protection from that
    # player until your next turn." (Noble Heritage, PAR-32) — see
    # `EachPlayerMayCounterThenProtectionEffect`'s own docstring for the
    # MVP "every player accepts" simplification.
    "each_player_counter_then_protection",
    lambda p: EachPlayerMayCounterThenProtectionEffect(),
)
