from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "mana value 3 or greater" floor of the revealed card, and the time counters it is exiled with (RULE 122.1).
_SOOTHSAYER_MIN_MANA_VALUE = 3
_SOOTHSAYER_TIME_COUNTERS = 3


def _sibylline_soothsayer() -> list[AbilitySpec]:
    """Temporal Foresight — When this creature enters, reveal cards from the top of your library until you reveal a
    nonland card with mana value 3 or greater. Exile that card with three time counters on it. If it doesn't have
    suspend, it gains suspend. Put the rest of the revealed cards on the bottom of your library in a random order.

    — MEC-188 (RULE 702.62a, 701.20). `dig_until` (``reveal``: RULE 701.20, the cards stay in the library until placed) with ``hit_destination: exile`` (the hit leaves the library for
    exile and becomes the next clause's "that card") and the rest on the bottom in random order, then
    `time_counters_on_exiled` with a fixed count and ``grant_suspend``.
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("dig_until", {
                    "criteria": {"without_type": "Land", "min_mana_value": _SOOTHSAYER_MIN_MANA_VALUE},
                    "reveal": True, "hit_destination": "exile", "rest_destination": "library_bottom_random",
                }),
                EffectSpec("time_counters_on_exiled", {"count": _SOOTHSAYER_TIME_COUNTERS, "grant_suspend": True}),
            ],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Sibylline Soothsayer", _sibylline_soothsayer)
