"""Runtime effects for the `expressive_iteration, expressive_iteration_exile_step, expressive_iteration_finish` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ....models.game.events import EventType, GameEvent
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class ExpressiveIterationEffect(GameEffect):
    """"Look at the top three cards of your library. Put one of them into
    your hand, put one of them on the bottom of your library, and exile one
    of them. You may play the exiled card this turn." (Expressive Iteration,
    PAR-60.)

    Two interactive picks: the hand card (``"library_to_hand"``), then which
    of the remaining two to exile (``"choose_permanent"`` stamps the id,
    `expressive_iteration_exile_step` finishes — exile it with a
    this-turn play window, the last card to the bottom).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context) or context.active_player
        if player is None or not player.library:
            return
        top3 = list(reversed(player.library[-3:]))  # top-of-library first
        # Stashed on the state, not the source: a resolving *spell* has
        # already left the stack by the time `then_specs` run and cannot be
        # recovered by instance id (`_object_by_instance_id`).
        context.state._expressive_iteration_ids = [o.instance_id for o in top3]
        context.state._expressive_iteration_player = player.id
        context.engine._request_choose_objects(
            player, top3, "library_to_hand", count=1, optional=False,
            prompt="Expressive Iteration: eine Karte auf die Hand",
            source=self.source,
            then_specs=[{"type": "expressive_iteration_exile_step", "params": {}}],
        )


EffectRegistry.register(
    # "Look at the top three cards … one to hand, one to bottom, exile one
    # (playable this turn)." (Expressive Iteration, PAR-60)
    "expressive_iteration",
    lambda p: ExpressiveIterationEffect(),
)


class ExpressiveIterationExileStepEffect(GameEffect):
    """``then_specs`` tail of `ExpressiveIterationEffect`: of the two cards
    left on top of the library, pick one to exile with a this-turn play
    window; the last goes to the bottom."""

    def _player(self, context: GameContext) -> Any:
        pid = getattr(context.state, "_expressive_iteration_player", None)
        if pid is not None:
            try:
                return context.state.player_by_id(pid)
            except (KeyError, ValueError):
                pass
        return _controller_of(self.source, context) or context.active_player

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = self._player(context)
        ids = list(getattr(context.state, "_expressive_iteration_ids", None) or [])
        remaining = [
            o for o in (context.state.find_object(i) for i in ids)
            if o is not None and o.zone == Zone.LIBRARY
        ]
        if player is None or not remaining:
            return
        if len(remaining) == 1:
            ExpressiveIterationFinishEffect(source=self.source)._mark_playable(
                context, player, remaining[0]
            )
            context.state._expressive_iteration_ids = []
            return
        context.engine._request_choose_objects(
            player, remaining, "exile", count=1, optional=False,
            prompt="Expressive Iteration: eine Karte verbannen (diesen Zug spielbar)",
            source=self.source,
            then_specs=[{"type": "expressive_iteration_finish", "params": {}}],
        )


class ExpressiveIterationFinishEffect(GameEffect):
    """``then_specs`` tail of the exile pick: the ``"exile"`` action already
    moved the chosen card to exile and left it on ``context.previous_targets``
    — grant it a this-turn play window; the last library card to the bottom.
    """

    def _mark_playable(self, context: GameContext, player: Any, obj: "GameObject") -> None:
        if obj is None:
            return
        if obj.zone == Zone.LIBRARY:  # single-remaining shortcut path
            if obj in player.library:
                player.library.remove(obj)
            obj.zone = Zone.EXILE
            player.exile.append(obj)
            context.state.fire_event(GameEvent(
                EventType.EXILE, player_id=player.id, object=obj.name, from_zone="library",
            ))
        context.engine._grant_temp_play_permission(
            obj, player, "Expressive Iteration", True, None
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        pid = getattr(context.state, "_expressive_iteration_player", None)
        try:
            player = context.state.player_by_id(pid) if pid is not None else None
        except (KeyError, ValueError):
            player = None
        player = player or context.active_player
        ids = list(getattr(context.state, "_expressive_iteration_ids", None) or [])
        context.state._expressive_iteration_ids = []
        prev = list(context.previous_targets or [])
        exiled = prev[0] if prev else None
        if exiled is not None:
            self._mark_playable(context, player, exiled)
        for o in (context.state.find_object(i) for i in ids):
            if o is not None and o is not exiled and o.zone == Zone.LIBRARY:
                if o in player.library:
                    player.library.remove(o)
                o.zone = Zone.LIBRARY
                player.library.insert(0, o)  # bottom


EffectRegistry.register(
    "expressive_iteration_exile_step", lambda p: ExpressiveIterationExileStepEffect(),
)
EffectRegistry.register(
    "expressive_iteration_finish", lambda p: ExpressiveIterationFinishEffect(),
)
