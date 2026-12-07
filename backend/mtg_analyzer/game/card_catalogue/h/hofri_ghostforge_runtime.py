"""Runtime effects for the `hofri_ghostforge_dies` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect


class HofriGhostforgeDiesEffect(GameEffect):
    """"Whenever another nontoken creature you control dies, exile it. If you
    do, create a token that's a copy of that creature, except it's a Spirit
    in addition to its other types and it has 'When this token leaves the
    battlefield, return the exiled card to its owner's graveyard.'" (Hofri
    Ghostforge, PAR-60.)

    Reads the firing DIES event's ``instance_id`` (the dead creature, now in
    its owner's graveyard), exiles it, and makes a token copy with Spirit
    added to its types (`RulesEngine.copy_permanent`'s ``add_subtypes``).
    Documented simplification: the "when this token leaves … return the
    exiled card to its owner's graveyard" rider is dropped — the reanimated
    Spirit copy is the effect's payoff.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        cid = getattr(self.source, "controller_id", None)
        iid = (context.trigger_event or {}).get("instance_id")
        if cid is None or iid is None:
            return
        dead = context.state.find_object(iid)
        if dead is None or dead.zone != Zone.GRAVEYARD:
            return
        context.exile(dead)
        context.engine.copy_permanent(cid, dead, 1, add_subtypes=["Spirit"])
        context.recompute()


EffectRegistry.register(
    # "Whenever another nontoken creature you control dies, exile it. If you
    # do, create a token that's a copy of that creature, except it's a
    # Spirit …" (Hofri Ghostforge, PAR-60 — leave-return rider dropped)
    "hofri_ghostforge_dies",
    lambda p: HofriGhostforgeDiesEffect(),
)
