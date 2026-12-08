from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _arwen_weaver_of_hope() -> list[AbilitySpec]:
    """Each other creature you control enters with a number of additional +1/+1 counters on it equal to Arwen's toughness.

    RULE 614.1c: the `extra_etb_counter` entry replacement over the other creatures the controller controls, its amount
    the live ``source_toughness`` selector (Arwen's derived toughness, read as each creature enters).
    """
    return [
        AbilitySpec("static", [EffectSpec("extra_etb_counter", {
            "kind": "+1/+1", "count_selector": "source_toughness",
        })]),
    ]


register("Arwen, Weaver of Hope", _arwen_weaver_of_hope)
