"""Runtime effects for the `destroy_exile_then_controller_reveal_creature` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect
from ...targeting import TargetSpec


class DestroyExileThenControllerRevealCreatureEffect(GameEffect):
    """"Destroy/Exile target creature. It can't be regenerated
    [destroy mode only]. Its controller reveals cards from the top of
    their library until they reveal a creature card. [That/The] player
    puts that card onto the battlefield, then shuffles [all other cards
    revealed this way/the rest] into their library." (Polymorph/
    Transmogrify-shaped) — one atomic effect, not a two-effect list,
    since the dig is run by the *target's own controller* (read before the
    removal — RULE 400.7's zone change would otherwise leave nothing to
    read a controller off of once it's in the graveyard/exile) rather than
    this ability's own controller, the same "read before it leaves the
    battlefield" idiom Nature's Claim's composition (`destroy` + a referent recipient, ENG-37) uses.

    ``mode`` picks destroy (``can_be_regenerated=False``, Polymorph) or
    exile (Transmogrify, which has no regeneration clause to carry since
    exile was never regenerable in the first place).
    """

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "creature",
        mode: str = "destroy",
        criteria: Any = "Creature",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)
        self.mode = mode
        self.criteria = criteria

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        controller_id = getattr(target, "controller_id", None)
        if self.mode == "exile":
            context.exile(target)
        else:
            context.destroy(target, can_be_regenerated=False)
        if controller_id is None:
            return
        try:
            player = context.state.player_by_id(controller_id)
        except (KeyError, ValueError):
            return
        context.engine.dig_until(
            player, self.criteria,
            hit_destination="battlefield", rest_destination="library_shuffled",
            reveal=True,  # RULE 701.20a: "reveals cards ... until they reveal" (Polymorph)
        )


EffectRegistry.register(
    # "Destroy/Exile target creature. … Its controller reveals cards from
    # the top of their library until they reveal a creature card, puts it
    # onto the battlefield, then shuffles the rest into their library."
    # (Polymorph destroy-mode / Transmogrify exile-mode)
    "destroy_exile_then_controller_reveal_creature",
    lambda p: DestroyExileThenControllerRevealCreatureEffect(
        target=p.get("target"), target_kind=p.get("target_kind", "creature"),
        mode=p.get("mode", "destroy"), criteria=p.get("criteria", "Creature"),
    ),
)
