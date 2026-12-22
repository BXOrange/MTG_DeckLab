from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Time counters the exiled card enters exile with ("with two time counters on it", RULE 122.1).
_PLATFORM_TIME_COUNTERS = 2


def _doom_s_time_platform() -> list[AbilitySpec]:
    """Whenever you attack, exile target nonland card from your graveyard with two time counters on it. If it doesn't
    have suspend, it gains suspend. (At the beginning of your upkeep, remove a time counter. When the last is removed,
    you may cast it without paying its mana cost. If it's a creature, it has haste.)

    — MEC-188 (RULE 702.62a, 122.1). "Whenever you attack" is `ATTACKERS_DECLARED` (once per declaration, as for
    Adeline); the body is one `exile` of a RULE 115 target nonland card in your graveyard (the pool the parser itself
    emits for Secret Salvage) with ``exile_counters`` and ``grant_suspend``. With no such card the trigger has no
    target and is never put on the stack (RULE 603.3d).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("exile", {
                "target_kind": {"pools": [{
                    "object": "card", "zone": "graveyard", "scope": "you", "targetable": False,
                    "honours": ["color", "mana_value", "creature_filter", "subtype", "exclude_legendary"],
                    "terms": [{"not_types": ["land"]}],
                }]},
                "exile_counters": {"time": _PLATFORM_TIME_COUNTERS}, "grant_suspend": True,
            })],
            trigger={
                "event": EventType.ATTACKERS_DECLARED, "condition": {"subject": "you"},
                "attackers_declared": {"filter": {"card_type": "creature"}, "min": 1},
            },
        ),
    ]


register("Doom's Time Platform", _doom_s_time_platform)
