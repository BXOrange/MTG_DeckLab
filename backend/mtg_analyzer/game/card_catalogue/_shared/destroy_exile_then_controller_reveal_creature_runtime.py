"""Runtime effects for the `destroy_exile_then_controller_reveal_creature` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect
from ...targeting import TargetSpec

#: RULE 110.4 / 205.2a: the card types a permanent card can have (a land is a permanent card too).
PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})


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
        rest_destination: str = "library_shuffled",
        shares_type_with: Optional[str] = None,
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)
        self.mode = mode
        self.criteria = criteria
        #: "...until they reveal a permanent card that **shares a card type with that permanent**" (Wild Magic Surge):
        #: only ``"target"``, the removed permanent, whose card types are read before it leaves (RULE 608.2h).
        self.shares_type_with = shares_type_with if shares_type_with == "target" else None
        #: Where the rest of the revealed cards go: shuffled in (Polymorph) or "on the bottom of their library in a
        #: random order" (Wild Magic Surge).
        self.rest_destination = rest_destination if rest_destination in ("library_shuffled", "library_bottom_random") \
            else "library_shuffled"

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        controller_id = getattr(target, "controller_id", None)
        criteria = self.criteria
        if self.shares_type_with == "target":
            # RULE 205.2a: the permanent card must share at least one card type with the target (read now, RULE 608.2h).
            criteria = {"type": sorted(word.lower() for word in target.type_words if word.lower() in PERMANENT_TYPES)}
        if self.mode == "exile":
            context.exile(target)
        else:
            # "destroy_regenerable": Wild Magic Surge has no "It can't be regenerated" sentence (RULE 701.19c).
            context.destroy(target, can_be_regenerated=self.mode == "destroy_regenerable")
        if controller_id is None:
            return
        try:
            player = context.state.player_by_id(controller_id)
        except (KeyError, ValueError):
            return
        context.engine.dig_until(
            player, criteria,
            hit_destination="battlefield", rest_destination=self.rest_destination,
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
        rest_destination=p.get("rest_destination", "library_shuffled"), shares_type_with=p.get("shares_type_with"),
    ),
)
