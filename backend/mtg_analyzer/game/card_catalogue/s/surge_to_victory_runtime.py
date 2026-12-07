"""Runtime effects for the `surge_to_victory` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect
from ...targeting import TargetSpec


class SurgeToVictoryEffect(GameEffect):
    """"Exile target instant or sorcery card from your graveyard. Creatures
    you control get +X/+0 until end of turn, where X is that card's mana
    value. Whenever a creature you control deals combat damage to a player
    this turn, copy the exiled card. You may cast the copy without paying
    its mana cost." (Surge to Victory, PAR-60.)

    Documented simplification: the "copy the exiled card on combat damage"
    rider is dropped (no per-firing "copy a remembered exiled card" delayed
    trigger primitive) — the anthem (+X/+0 for the alpha strike) is the
    card's dominant effect and is kept.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="graveyard_instant_or_sorcery")

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        card_obj = targets[0] if targets else None
        if card_obj is None:
            return
        mv = int(getattr(card_obj, "mana_value", 0) or 0)
        context.exile(card_obj)
        if mv > 0:
            context.engine._apply_effect_specs(
                [{"type": "pump", "params": {
                    "power": mv, "toughness": 0,
                    "selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}},
                }}],
                self.source,
            )


EffectRegistry.register(
    # "Exile target instant or sorcery card from your graveyard. Creatures
    # you control get +X/+0 …" (Surge to Victory, PAR-60 — copy-on-damage
    # rider dropped)
    "surge_to_victory",
    lambda p: SurgeToVictoryEffect(),
)
