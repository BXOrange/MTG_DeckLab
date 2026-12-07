"""Runtime effects for the `plargg_and_nassari` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ....models.game.events import EventType, GameEvent
from ...effects.core import EffectRegistry, GameContext, GameEffect


class PlarggAndNassariEffect(GameEffect):
    """"At the beginning of your upkeep, each player exiles cards from the
    top of their library until they exile a nonland card. An opponent
    chooses a nonland card exiled this way. You may cast up to two spells
    from among the other cards exiled this way without paying their mana
    costs." (Plargg and Nassari, PAR-60.)

    Documented simplification: "an opponent chooses a nonland card exiled
    this way" is auto-resolved — the highest-mana-value nonland exiled is
    the one denied; up to two of the remaining nonland cards (highest mana
    value first) get a this-turn free-cast window.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        cid = getattr(self.source, "controller_id", None)
        name = self.source.name if self.source is not None else "Plargg and Nassari"
        nonlands: list[GameObject] = []
        for player in list(context.state.players):
            while player.library:
                top = player.library.pop()
                top.zone = Zone.EXILE
                player.exile.append(top)
                context.state.fire_event(GameEvent(
                    EventType.EXILE, player_id=player.id, object=top.name,
                    from_zone="library",
                ))
                if not top.card.is_land:
                    nonlands.append(top)
                    break
        if not nonlands:
            return
        nonlands.sort(
            key=lambda o: int(getattr(o, "mana_value", 0) or 0), reverse=True,
        )
        denied = nonlands[0]
        castable = [o for o in nonlands[1:] if not o.card.is_land][:2]
        try:
            caster = context.state.player_by_id(cid) if cid is not None else None
        except (KeyError, ValueError):
            caster = None
        for o in castable:
            holder = caster or context.state.player_by_id(o.owner_id)
            context.engine._grant_temp_play_permission(o, holder, name, True, None)
            context.state.free_cast_instance_ids.add(o.instance_id)
        _ = denied  # stays exiled with no permission


EffectRegistry.register(
    # "…each player exiles from the top until a nonland. An opponent denies
    # one; cast up to two of the rest free." (Plargg and Nassari, PAR-60)
    "plargg_and_nassari",
    lambda p: PlarggAndNassariEffect(),
)
