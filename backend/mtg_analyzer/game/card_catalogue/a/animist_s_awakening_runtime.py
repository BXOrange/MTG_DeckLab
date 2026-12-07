"""Runtime effects for the `animists_awakening` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class AnimistsAwakeningEffect(GameEffect):
    """"Reveal the top X cards of your library. Put all land cards from among
    them onto the battlefield tapped and the rest on the bottom of your
    library in a random order. Spell mastery — If there are two or more
    instant and/or sorcery cards in your graveyard, untap those lands."
    (Animist's Awakening, PAR-60.)

    ``count`` accepts the ``"x"`` sentinel `_substitute_x` rewrites with the
    announced {X}. Distinct from `RevealUntilMatchingEffect` (reveal *until*
    N hits): this reveals a *fixed* X and takes *every* land among them.
    """

    #: RULE 702.101a — spell mastery threshold.
    _SPELL_MASTERY_MIN = 2

    def __init__(self, count: Any = "x", source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.count = count

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        import random

        player = _controller_of(self.source, context)
        if player is None:
            return
        count = self.count if isinstance(self.count, int) else 0
        if count <= 0 or not player.library:
            return
        revealed: list[GameObject] = []
        for _ in range(count):
            if not player.library:
                break
            obj = player.library[-1]
            context.state.reveal_card(obj, player.id)
            player.library.pop()
            revealed.append(obj)
        lands = [o for o in revealed if o.card.is_land]
        rest = [o for o in revealed if o not in lands]
        placed: list[GameObject] = []
        for land in lands:
            context.engine._put_searched_card(player, land, "battlefield_tapped")
            placed.append(land)
        random.shuffle(rest)
        for o in rest:
            o.zone = Zone.LIBRARY
            player.library.insert(0, o)  # bottom
        # spell mastery
        is_count = sum(
            1 for c in player.graveyard
            if getattr(c.card, "is_instant", False) or getattr(c.card, "is_sorcery", False)
        )
        if is_count >= self._SPELL_MASTERY_MIN:
            for land in placed:
                context.set_tapped(land, tapped=False)


EffectRegistry.register(
    # "Reveal the top X cards. Put all land cards onto the battlefield
    # tapped … Spell mastery — … untap those lands." (Animist's Awakening)
    "animists_awakening",
    lambda p: AnimistsAwakeningEffect(count=p.get("count", "x")),
)
