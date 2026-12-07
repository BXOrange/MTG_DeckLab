"""Runtime effects for the `celestial_reunion_search` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class CelestialReunionSearchEffect(GameEffect):
    """Celestial Reunion (PAR-30): "Search your library for a creature card
    with mana value X or less, reveal it, put it into your hand, then
    shuffle. If this spell's additional cost was paid and the revealed card
    is the chosen type, put that card onto the battlefield instead of
    putting it into your hand."

    X is the spell's own announced ``{X}`` (`GameObject.x_paid`). The
    conditional destination rides `_request_search`'s ``destination_if``: a
    ``{"type": <chosen creature type>}`` criteria → ``"battlefield"``,
    active only when the optional "choose a creature type and behold two
    creatures of that type" additional cost was paid
    (`GameObject.additional_cost_paid` + `GameObject.chosen_type`, both
    stamped by `GameEngine._pay_additional_cast_cost`).
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        player = _controller_of(src, context)
        if player is None:
            return
        x = getattr(src, "x_paid", 0) or 0
        criteria: dict[str, Any] = {"type": "Creature", "max_mana_value": x}
        destination_if = None
        chosen = getattr(src, "chosen_type", None)
        if getattr(src, "additional_cost_paid", False) and chosen:
            destination_if = [
                {"criteria": {"type": str(chosen)}, "destination": "battlefield"}
            ]
        context._request_search(
            player, criteria, "hand", 1, optional=True,
            destination_if=destination_if, source=src,
        )


EffectRegistry.register(
    # Celestial Reunion (PAR-30): search for a creature card with mana value
    # X or less; onto the battlefield instead of into hand if the optional
    # behold-two additional cost was paid and it's the chosen type.
    "celestial_reunion_search",
    lambda p: CelestialReunionSearchEffect(),
)
