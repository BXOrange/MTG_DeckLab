"""Runtime effects for the `return_to_library_then_dig_shared_type` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of
from ...targeting import TargetSpec


class ReturnToLibraryThenDigSharedTypeEffect(GameEffect):
    """"Put target permanent you own on the bottom of your library. Reveal
    cards from the top of your library until you reveal a card that shares
    a card type with that permanent. Put that card onto the battlefield and
    the rest on the bottom of your library in a random order." (Reality
    Scramble) — the type-matching predicate is read live off the
    just-bottomed permanent's own printed type words (RULE 205's main types
    only; ``GameObject.type_words`` also carries a supertype like
    "legendary" and the always-added "permanent", neither of which counts
    as a "card type" a `card_query` type match should require), so one
    effect covers whatever gets targeted rather than a fixed criteria.
    """

    _MAIN_TYPES = (
        "land", "creature", "artifact", "enchantment",
        "planeswalker", "instant", "sorcery", "battle", "kindred",
    )

    def __init__(
        self,
        target: Any = None,
        source: Optional["GameObject"] = None,
        target_kind: str = "permanent_you_control",
    ) -> None:
        super().__init__(source)
        self.target = target
        self.target_spec = TargetSpec(kind=target_kind)

    def target_polarity(self) -> Optional[str]:
        return "beneficial"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        target = (targets[0] if targets else None) or self.target
        if target is None:
            return
        player = _controller_of(self.source, context)
        if player is None:
            return
        shared_types = [t for t in self._MAIN_TYPES if t in target.type_words]
        context.return_to_library(target, "bottom")
        if not shared_types:
            return
        context.engine.dig_until(
            player, {"type": shared_types},
            hit_destination="battlefield", rest_destination="library_bottom_random",
            reveal=True,  # RULE 701.20a: "reveal cards ... until you reveal" (Reality Scramble)
        )


EffectRegistry.register(
    # "Put target permanent you own on the bottom of your library. Reveal
    # cards from the top of your library until you reveal a card that
    # shares a card type with that permanent…" (Reality Scramble)
    "return_to_library_then_dig_shared_type",
    lambda p: ReturnToLibraryThenDigSharedTypeEffect(
        target=p.get("target"), target_kind=p.get("target_kind", "permanent_you_control"),
    ),
)
