from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _robaran_mercenaries() -> list[AbilitySpec]:
    """Vigilance
    This creature has all activated abilities of all legendary creatures you control.

    PAR-342. Vigilance is the keyword catalogue's. The grant is the standing group-scoped
    `grant_borrowed_activated_ability` (Drana and Linvala's shape) over the legendary creatures the controller controls,
    re-read every layer pass (RULE 613.1f / 113.7c), so a legendary creature that leaves or stops being legendary stops
    lending.
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "vigilance"}, raw_text="Vigilance"),
        AbilitySpec("static", [EffectSpec("grant_borrowed_activated_ability", {
            "affects": "self", "source_mode": "group",
            "source_affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "legendary": True}},
        })]),
    ]


register("Robaran Mercenaries", _robaran_mercenaries)
