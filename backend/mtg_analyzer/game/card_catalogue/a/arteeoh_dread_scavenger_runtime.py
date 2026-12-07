"""Runtime effects for the `exchange_control_then_copy_token` effect type(s), owned by the card catalogue (ENG-73 M4b)."""

from __future__ import annotations

from typing import Any, Optional
from ...effects.core import EffectRegistry, GameContext, GameEffect
from ...targeting import TargetSpec
from ...control import exchange_control


class ExchangeControlThenCopyTokenEffect(GameEffect):
    """"You may exchange control of two other target artifacts. When you
    do, create a token that's a copy of target artifact you don't control,
    except it's a 1/1 green Squirrel creature token in addition to its
    other colors and types." (Arteeoh, Dread Scavenger) — RULE 608.2b's "if
    you do" gated on whether the *exchange* actually happened (same
    composite-effect reason `ExchangeControlThenEnergySacrificeEffect`'s
    own docstring gives), **and** RULE 603.11's "when you do" reflexive
    shape for the copy's own target — a fresh permanent, chosen only once
    the exchange is confirmed, never one of the two just exchanged. Queued
    via `RulesEngine.enqueue_reflexive_trigger` exactly like `pay_cost_
    then.then_trigger` (v206) rather than resolved off-stack, so the copy
    target gets real RULE 115 selection.

    **Documented simplification**: "in addition to its **other colors**" —
    the green addition — isn't modeled (`CopyPermanentEffect` has
    ``set_colors`` (replace) but no *additive* colour param, and this is
    the only card that would ever want one); the type/subtype/P/T additions
    ("1/1 … Squirrel creature … in addition to its other types") are exact.
    """

    def __init__(self, source: Optional["GameObject"] = None) -> None:
        super().__init__(source)
        self.target_spec = TargetSpec(kind="artifact", count=2, optional=True)

    def target_polarity(self) -> Optional[str]:
        return "harmful"

    def apply(self, context: GameContext, targets: Optional[list[Any]] = None) -> None:
        chosen = [t for t in (targets or []) if t is not None]
        if len(chosen) < 2:
            return
        a, b = chosen[0], chosen[1]
        battlefield = context.state.permanents()
        exchangeable = a in battlefield and b in battlefield and a.controller_id != b.controller_id
        if not exchangeable:
            return
        exchange_control(context.state, a, b)
        a.summoning_sick = True
        b.summoning_sick = True
        context.recompute()
        context.enqueue_reflexive_trigger(
            [{
                "type": "copy_permanent",
                "params": {
                    "target_kind": "artifact_you_dont_control",
                    "add_types": ["creature"], "add_subtypes": ["Squirrel"],
                    "set_power": 1, "set_toughness": 1,
                },
            }],
            self.source,
        )


EffectRegistry.register(
    # PAR-30 (Arteeoh, Dread Scavenger) — see ExchangeControlThenCopyTokenEffect.
    "exchange_control_then_copy_token",
    lambda p: ExchangeControlThenCopyTokenEffect(),
)
