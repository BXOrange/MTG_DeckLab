"""Runtime effects for the `reveal_top_then_creature_and_or_land_battlefield, ojer_kaslem_land_pick` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

import random
from typing import Any, Optional
from ....models.game.game_object import Zone
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of


class RevealTopThenCreatureAndOrLandBattlefieldEffect(GameEffect):
    """"Reveal that many cards from the top of your library. You may put a
    creature card and/or a land card from among them onto the battlefield.
    Put the rest on the bottom in a random order." (Ojer Kaslem, Deepest
    Growth's combat-damage trigger) — ``amount`` is the operand that reads "that many" off
    the firing DAMAGE event's own ``amount``.

    Only one `GameState.pending_choice` can be open at a time (see its own
    docstring), so the "up to one creature *and* up to one land" pair can't
    both be offered in this same `apply()` call — they're two independent
    optional picks over the same revealed batch, chained the way `Scroll
    RackEffect`/`ScrollRackFinishEffect` chain theirs: the revealed cards
    are bottomed in random order *immediately* (their final resting place
    unless a following pick lifts one back out — `LookTopKeepOneOnTopEffect`'s
    own "commit first, relocate on pick" trick, since `request_choose_
    objects`'s ``"library_to_battlefield"`` action already finds an object
    wherever it currently sits in the library), the land candidates' ids are
    stashed on this ability's own source via `GameObject.exiled_with_ids`
    (a generic scratch list already reused this way by other single-use
    continuations), and the creature choice is opened with a `then_specs`/
    `else_specs` pair that both point at ``ojer_kaslem_land_pick`` — so the
    land choice opens next regardless of whether a creature was taken
    (`else_specs` also covers "no creature was even offered").
    """

    def __init__(self, amount: Any = 0, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.amount = amount

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        player = _controller_of(self.source, context)
        if player is None or self.source is None:
            return
        amount = self._measured(self.amount, context, targets)
        if amount <= 0 or not player.library:
            return
        revealed = []
        for _ in range(min(amount, len(player.library))):
            context.state.reveal_card(player.library[-1], player.id)
            revealed.append(player.library.pop())
        if not revealed:
            return
        random.shuffle(revealed)
        for obj in revealed:
            player.library.insert(0, obj)  # bottom of library, per the card
        self.source.exiled_with_ids = [
            obj.instance_id for obj in revealed if obj.card.is_land
        ]
        creature_candidates = [obj for obj in revealed if obj.is_creature]
        land_pick = [{"type": "ojer_kaslem_land_pick", "params": {}}]
        context.engine._request_choose_objects(
            player, creature_candidates, "library_to_battlefield", count=1, optional=True,
            prompt="Lege bis zu eine der aufgedeckten Kreaturenkarten auf das Schlachtfeld",
            source=self.source, then_specs=land_pick, else_specs=land_pick,
        )


EffectRegistry.register(
    # "Whenever ~ deals combat damage to a player, reveal that many cards
    # from the top of your library. You may put a creature card and/or a
    # land card from among them onto the battlefield. Put the rest on the
    # bottom in a random order." (Ojer Kaslem, Deepest Growth)
    "reveal_top_then_creature_and_or_land_battlefield",
    lambda p: RevealTopThenCreatureAndOrLandBattlefieldEffect(
        amount=p.get("amount", 0),
    ),
)


class OjerKaslemLandPickEffect(GameEffect):
    """The land half of `RevealTopThenCreatureAndOrLandBattlefieldEffect`,
    run as that effect's own `then_specs`/`else_specs` continuation once the
    creature pick resolves (see that class's docstring for why this can't
    just be the second half of one `apply()` call). Reads the land
    candidates' ids back off `GameObject.exiled_with_ids` and re-resolves
    them (`GameState.find_object`, still ``Zone.LIBRARY`` — nothing but this
    same continuation ever moves them) rather than trusting stale object
    references, the same caution `ScrollRackFinishEffect` takes with its own
    stashed ids.
    """

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        if self.source is None:
            return
        player = _controller_of(self.source, context)
        if player is None:
            return
        land_ids = list(getattr(self.source, "exiled_with_ids", None) or [])
        self.source.exiled_with_ids = []
        if not land_ids:
            return
        land_candidates = [
            obj for obj in (context.state.find_object(iid) for iid in land_ids)
            if obj is not None and obj.zone == Zone.LIBRARY
        ]
        context.engine._request_choose_objects(
            player, land_candidates, "library_to_battlefield", count=1, optional=True,
            prompt="Lege bis zu eine der aufgedeckten Landkarten auf das Schlachtfeld",
            source=self.source,
        )


EffectRegistry.register(
    # `RevealTopThenCreatureAndOrLandBattlefieldEffect`'s own land-half
    # continuation — never placed in a card's own `AbilitySpec`, only in
    # that effect's own `then_specs`/`else_specs`.
    "ojer_kaslem_land_pick",
    lambda p: OjerKaslemLandPickEffect(),
)
