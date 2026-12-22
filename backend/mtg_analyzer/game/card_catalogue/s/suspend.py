from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: Time counters the exiled creature receives (RULE 122.1; "put two time counters on it").
_SUSPEND_TIME_COUNTERS = 2


def _suspend() -> list[AbilitySpec]:
    """Exile target creature and put two time counters on it. If it doesn't have suspend, it gains suspend. (At the
    beginning of its owner's upkeep, they remove a time counter. When the last is removed, they may play it without
    paying its mana cost. If it's a creature, it has haste.)

    — MEC-188 (RULE 702.62a, 122.1). One `exile` of a RULE 115 target creature whose exile visit carries
    ``exile_counters`` (the counters arrive with the card, as Altair's memory counters do) and ``grant_suspend``
    ("if it doesn't have suspend, it gains suspend": `GameObject.granted_suspend`, so the *owner's* upkeep removes the
    counters and the last removal opens the owner's free cast, whoever controlled the creature).
    """
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("exile", {
                "target_kind": "creature", "exile_counters": {"time": _SUSPEND_TIME_COUNTERS}, "grant_suspend": True,
            })],
        ),
    ]


register("Suspend", _suspend)
