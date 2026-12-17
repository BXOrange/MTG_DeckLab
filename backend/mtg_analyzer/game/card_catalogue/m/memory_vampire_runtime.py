"""Runtime effects for the `memory_vampire_combat` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional

from ...costs import ActivationCost
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of
from ....models.game.game_object import Zone
from ...targeting import TargetSpec


#: Collect evidence 9 (RULE 701.59a), as printed.
MEMORY_VAMPIRE_EVIDENCE = 9
#: The reflexive trigger's target (RULE 115): a nonland card in the graveyard of the player the damage was dealt to.
CAST_TARGET_KIND = "that_player_graveyard_nonland_card"


class MemoryVampireCombatEffect(GameEffect):
    """Memory Vampire (PAR-30): "Whenever this creature deals combat damage
    to a player, any number of target players each mill that many cards. Then
    you may collect evidence 9. When you do, you may cast target nonland
    card from defending player's graveyard without paying its mana cost."

    "That many" / "defending player" are read off the firing `DAMAGE`
    event (``amount`` / ``target_id``).

    BUG-108: both halves are real targets. The trigger's own run (no ``target_kind``) announces "any number of target players"
    (RULE 115.1a, zero allowed, yourself included) as it goes on the stack; resolving it mills each chosen player, then
    offers the optional evidence payment (`_request_pay_cost_then`) where the player picks the graveyard cards that total 9
    (RULE 701.59a). The paid cost enqueues the RULE 603.12 reflexive trigger, the ``target_kind`` run of this same effect, whose
    own target is a nonland card in the damaged player's graveyard; the controller then casts it for free or declines.
    """

    def __init__(self, target_kind: Optional[str] = None, source: Optional[Any] = None) -> None:
        super().__init__(source)
        #: Set on the reflexive trigger's run: the kind of card it targets (RULE 603.12). The trigger's own run targets players.
        self.cast = target_kind is not None
        self.target_spec = TargetSpec(
            kind=target_kind or "player", any_number=target_kind is None, optional=True,
        )

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        src = self.source
        if src is None:
            return
        controller = _controller_of(src, context)
        if controller is None:
            return
        if self.cast:
            # RULE 601.2 / 608.2g: "you may cast target ... without paying its mana cost" -- the ordinary cast of the
            # chosen card; one that cannot be cast, or is no longer there, stays in the graveyard.
            chosen = [o for o in (targets or []) if getattr(o, "zone", None) == Zone.GRAVEYARD]
            context.engine._request_resolution_play(
                controller, chosen, zone="graveyard", free=True, only_spells=True, mandatory=False,
            )
            return
        event = context.trigger_event or {}
        amount = int(event.get("amount") or 0)
        if amount > 0:
            for player in targets or []:
                if getattr(player, "id", None) is not None and not player.has_lost:
                    context.engine.mill(player, amount)
        context.engine._request_pay_cost_then(
            controller, ActivationCost(collect_evidence=MEMORY_VAMPIRE_EVIDENCE),
            [], src, then_trigger_specs=[{"type": "memory_vampire_combat", "params": {"target_kind": CAST_TARGET_KIND}}],
            then_trigger_event=event,
        )


EffectRegistry.register(
    # Memory Vampire (PAR-30): any number of target players mill + collect evidence 9 + free-cast a targeted nonland card
    # from the damaged player's graveyard.
    "memory_vampire_combat",
    lambda p: MemoryVampireCombatEffect(target_kind=p.get("target_kind")),
)
