"""Runtime effects for the `exile_self_with_counters` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect


class ExileSelfWithCountersEffect(GameEffect):
    """"Exile ~ with three time counters on it." (Suspended Sentence — a resolving instant/sorcery exiles *itself* instead of going to the
    graveyard, `RulesEngine._resolve_spell_post`'s "an effect already moved it" branch honouring it.) With its printed Suspend, the
    time counters then run the card's own suspend upkeep trigger (RULE 702.62a)."""

    def __init__(self, kind: str = "time", count: int = 1, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.kind = str(kind)
        self.count = max(0, int(count))

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        source = self.source
        if source is None:
            return
        context.exile(source)
        if source.zone == Zone.EXILE:
            source.add_counters(self.kind, self.count)


EffectRegistry.register(  # "Exile ~ with three time counters on it." (Suspended Sentence)
    "exile_self_with_counters",
    lambda p: ExileSelfWithCountersEffect(kind=str(p.get("kind", "time")), count=int(p.get("count", 1) or 1)),
)
