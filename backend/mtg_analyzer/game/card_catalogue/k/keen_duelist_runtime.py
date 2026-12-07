"""Runtime effects for the `mutual_reveal_compare_mana_value` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of
from ...targeting import TargetSpec


class MutualRevealCompareManaValueEffect(GameEffect):
    """"You and target opponent each reveal the top card of your library.
    You each lose life equal to the mana value of the card revealed by the
    other player. You each put the card you revealed into your hand."
    (MEC-43 round 4F — Keen Duelist) — a genuinely new *simultaneous,
    two-player* reveal-and-compare, unlike this file's several existing
    single-player "reveal your own top card, then act on it" effects
    (`RevealTopThenTakeAndLoseLifeEffect` just above): each player's life
    loss here reads the *other* player's reveal, so both cards must be
    known before either life total changes — the whole reason this is one
    atomic effect rather than two effects trying to share a resolve-time
    referent (`GameContext.previous_targets` names an *object* a previous
    clause targeted/created, not "whichever card the other player just
    revealed", so it doesn't fit this shape). Fully deterministic — the
    only player choice at all is RULE 115's own opponent target — so no
    interactive `pending_choice` is needed. If either library is empty,
    that player simply reveals nothing (RULE 701.20a's "you may reveal a
    card only if you have one"-adjacent default): the other player's life
    loss from it is 0, and nothing is added to that player's hand.
    """

    def __init__(
        self, target: Any = None, source: Optional["GameObject"] = None, target_kind: str = "opponent",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        opponent = (targets[0] if targets else None) or self.target
        if opponent is None:
            return
        player = _controller_of(self.source, context)
        if player is None:
            return

        def _reveal(p: Any) -> Optional[Any]:
            if not p.library:
                return None
            obj = p.library[-1]
            context.state.reveal_card(obj, p.id)
            p.library.pop()
            obj.zone = Zone.HAND
            p.hand.append(obj)
            return obj

        # Both reveals happen before either life total changes — the
        # loss amount for one player depends on what the *other* one just
        # revealed, so neither `lose_life` call can run first.
        player_card = _reveal(player)
        opponent_card = _reveal(opponent)
        player_loss = int(getattr(opponent_card, "mana_value", 0) or 0) if opponent_card else 0
        opponent_loss = int(getattr(player_card, "mana_value", 0) or 0) if player_card else 0
        if player_loss:
            context.lose_life(player, player_loss)
        if opponent_loss:
            context.lose_life(opponent, opponent_loss)


EffectRegistry.register(
    # "You and target opponent each reveal the top card of your library.
    # You each lose life equal to the mana value of the card revealed by
    # the other player. You each put the card you revealed into your
    # hand." (MEC-43 round 4F, Keen Duelist) — the genuinely new
    # simultaneous two-player sibling of `reveal_top_then_take_and_lose_
    # life` just above.
    "mutual_reveal_compare_mana_value",
    lambda p: MutualRevealCompareManaValueEffect(target_kind=p.get("target_kind", "opponent")),
)
