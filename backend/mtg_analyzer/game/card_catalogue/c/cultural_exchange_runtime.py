"""Runtime effects for the `cultural_exchange` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect, _controller_of
from ...targeting import TargetSpec


class CulturalExchangeEffect(GameEffect):
    """"Choose any number of creatures target player controls. Choose the
    same number of creatures another target player controls. Those players
    exchange control of those creatures. (This effect lasts indefinitely.)"
    (Cultural Exchange) — two independent RULE 115 player targets, then two
    chained interactive rounds: this ability's own controller picks any
    number of the *first* target's creatures to hand to the *second*
    (`RulesEngine._request_choose_objects`, action ``"gain_control_for"``),
    then — via `CulturalExchangeRound2Effect`, run through the first
    round's own ``then_specs``/``else_specs`` so it fires either way — the
    same from the second target's creatures back to the first.

    **Documented simplification**: the printed "choose the **same**
    number" — the second round's count matching however many the first
    round picked exactly — isn't modeled; both rounds are independently
    "any number of" instead (`_request_choose_objects` has no "count =
    however many a separate, already-finished choice ended up with"
    primitive, and this is the only card that would ever need one). The
    actual control transfer — every creature picked from the first target
    moves to the second and vice versa — is otherwise exact, including
    "lasts indefinitely" (a bare `controller_id` reassignment, permanent
    like every other exchange-control effect, never a duration-bounded
    grab).
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="player")
        self.extra_target_specs = (TargetSpec(kind="player"),)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        a = targets[0] if targets and len(targets) > 0 else None
        b = targets[1] if targets and len(targets) > 1 else None
        caster = _controller_of(self.source, context)
        if a is None or b is None or a is b or caster is None:
            return
        round2 = [{
            "type": "cultural_exchange_round2",
            "params": {"from_player_id": b.id, "to_player_id": a.id},
        }]
        a_creatures = [
            o for o in context.state.permanents() if o.controller_id == a.id and o.is_creature
        ]
        if not a_creatures:
            context.apply_effect_specs(round2, self.source)
            return
        context.engine._request_choose_objects(
            caster, a_creatures, "gain_control_for", count=len(a_creatures), optional=True,
            source=self.source, control_recipient_id=b.id,
            prompt="Kreatur an den anderen Spieler abgeben?",
            then_specs=round2, else_specs=round2,
        )


EffectRegistry.register(
    # PAR-30 (RULE 701.10 residue, Cultural Exchange) — see
    # CulturalExchangeEffect.
    "cultural_exchange",
    lambda p: CulturalExchangeEffect(),
)
