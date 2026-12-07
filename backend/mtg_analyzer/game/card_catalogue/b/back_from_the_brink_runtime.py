"""Runtime effects for the `back_from_the_brink` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class BackFromTheBrinkEffect(GameEffect):
    """MEC-52 — Back from the Brink: "Exile a creature card from your
    graveyard **and pay its mana cost**: Create a token that's a copy of
    that card. Activate only as a sorcery."

    The cost is a *pick-then-price* one — a variable mana cost the payer
    can't know until they've chosen the graveyard card. `game/costs.py` and
    the activation flow have no such cost, so this is modeled as the
    **resolution** of an otherwise free (sorcery-speed-only) activated
    ability: on resolution the controller picks a creature card in their
    graveyard (`_request_choose_objects` ``action="exile"``, which now also
    seeds `GameContext.previous_targets` with the exiled card), then a
    `PayCostThenPreviousMvEffect` prices the "pay its mana cost" half off
    that card and, if paid, creates the copy (`copy_permanent`
    ``referent="previous"``).

    **Documented simplification:** the exile + payment happen as the
    ability resolves rather than as an activation cost, so (a) the ability
    can be activated with no eligible creature card in the graveyard (it
    then resolves into nothing) and (b) the choice/payment can't be
    responded to between announcement and payment. No printed interaction
    depends on either in a practice game.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        controller = _controller_of(self.source, context)
        if controller is None:
            return
        candidates = [o for o in controller.graveyard if o.is_creature]
        if not candidates:
            return
        context.engine._request_choose_objects(
            controller,
            candidates,
            action="exile",
            count=1,
            source=self.source,
            prompt="Kreaturenkarte aus deinem Friedhof ins Exil schicken",
            then_specs=[{"type": "pay_cost_then_previous_mv", "params": {}}],
        )


EffectRegistry.register(
    # MEC-52 — Back from the Brink: "Exile a creature card from your
    # graveyard and pay its mana cost: Create a token that's a copy of that
    # card." The whole ability body, modeled as a resolution-time flow (a
    # pick-then-price cost the activation flow has no primitive for). See
    # `BackFromTheBrinkEffect`.
    "back_from_the_brink",
    lambda p: BackFromTheBrinkEffect(),
)
