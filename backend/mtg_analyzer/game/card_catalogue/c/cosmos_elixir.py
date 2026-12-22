from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "greater than your starting life total" is at least one life more than it (RULE 103.4, integer life totals).
_LIFE_OVER_STARTING = 1
#: "Otherwise, you gain 2 life."
_CONSOLATION_LIFE = 2


def _cosmos_elixir() -> list[AbilitySpec]:
    """At the beginning of your end step, draw a card if your life total is greater than your starting life total.
    Otherwise, you gain 2 life.

    PAR-353: one `if_else` (RULE 608.2c, the condition is read as the trigger resolves) over the existing
    `life_over_starting_at_least` state read, with ``amount`` 1 meaning strictly greater (RULE 103.4)."""
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("if_else", {
                "condition": {"kind": "life_over_starting_at_least", "amount": _LIFE_OVER_STARTING},
                "then": [{"type": "draw", "params": {"count": 1}}],
                "else": [{"type": "gain_life", "params": {"amount": _CONSOLATION_LIFE}}],
            })],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "end"}, "phase_relation": "you"},
        ),
    ]


register("Cosmos Elixir", _cosmos_elixir)
