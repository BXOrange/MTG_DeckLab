from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _scourge_of_fleets() -> list[AbilitySpec]:
    """When this creature enters, return each creature your opponents control with toughness X or less to its owner's hand, where X is the number of Islands you control.

    PAR-353 batch 1. Self-ETB trigger; `return_to_hand` over the opponents' creatures narrowed by the shared
    ``stat_count_bound`` filter (toughness <= count of Islands you control). RULE 608.2h: X is read once on
    resolution, before any creature moves; the bound is evaluated against the source's controller.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("return_to_hand", {"group": {"zone": "battlefield", "of": "opponents", "filter": {
                "card_type": "creature",
                "stat_count_bound": {"stat": "toughness", "cmp": "le",
                                     "selector": {"zone": "battlefield", "of": "you", "filter": {"subtype": "island"}}},
            }}})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Scourge of Fleets", _scourge_of_fleets)
