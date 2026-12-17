"""Runtime effects for the `memory_vampire_combat` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class MemoryVampireCombatEffect(GameEffect):
    """Memory Vampire (PAR-30): "Whenever this creature deals combat damage
    to a player, any number of target players each mill that many cards.
    Then you may collect evidence 9. When you do, you may cast target
    nonland card from defending player's graveyard without paying its mana
    cost."

    "That many" / "defending player" are read off the firing `DAMAGE`
    event (``amount`` / ``target_id``).

    **Documented simplifications:**
    * "any number of target players" → every opponent mills ``amount``
      cards (the aggressive intent; a self-mill line isn't auto-taken).
    * "you may collect evidence 9. When you do, you may cast …" → the
      collect is auto-taken when able, the follow-up cast is offered to the
      controller as an ordinary free cast, and the
      RULE 115 "target nonland card" is the highest-mana-value nonland card
      in the damaged player's graveyard — the same "auto-pick the strongest
      line, no chooser in this MVP" idiom `collect_evidence` itself uses.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        controller = _controller_of(src, context)
        event = context.trigger_event or {}
        amount = int(event.get("amount") or 0)
        victim = None
        vid = event.get("target_id")
        if vid is not None:
            try:
                victim = context.state.player_by_id(vid)
            except (KeyError, ValueError):
                victim = None
        if controller is None or victim is None or amount <= 0:
            return
        for player in context.state.living_players():
            if player.id != controller.id:
                context.engine.mill(player, amount)
        if not context.engine.collect_evidence_possible(controller, 9):
            return
        context.engine.collect_evidence(controller, 9)
        candidates = [
            c for c in list(victim.graveyard)
            if not getattr(c.card, "is_land", False)
        ]
        if not candidates:
            return
        pick = max(candidates, key=lambda c: c.mana_value or 0)
        # "you may cast target nonland card ... without paying its mana cost" (RULE 601.2): the ordinary cast, offered
        # to the controller, who may decline; an uncastable card stays in the graveyard.
        context.engine._request_free_cast(controller, pick, mandatory=False)


EffectRegistry.register(
    # Memory Vampire (PAR-30): dynamic multi-target mill + collect evidence
    # 9 + free-cast a nonland card from the defending player's graveyard.
    "memory_vampire_combat",
    lambda p: MemoryVampireCombatEffect(),
)
