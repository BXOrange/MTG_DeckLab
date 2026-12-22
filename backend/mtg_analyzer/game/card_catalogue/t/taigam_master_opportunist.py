from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "the second spell each turn" (flurry) and the time counters the spell is exiled with (RULE 122.1).
_FLURRY_SPELL_ORDINAL = 2
_TAIGAM_TIME_COUNTERS = 4


def _taigam_master_opportunist() -> list[AbilitySpec]:
    """Flurry — Whenever you cast your second spell each turn, copy it, then exile the spell you cast with four time
    counters on it. If it doesn't have suspend, it gains suspend. (At the beginning of its owner's upkeep, they remove
    a time counter. When the last is removed, they may play it without paying its mana cost. If it's a creature, it
    has haste.)

    — MEC-188 (RULE 702.62a, 707.10, 400.1). The trigger head is Eris's/Shiko's ``is_nth_spell_cast_this_turn``; the
    body is `copy_spell` of the cast spell (the copy goes on the stack first and so resolves before the original,
    ruling 2025-04-04) and then an `exile` of that same spell **off the stack** (``spell_or_permanent``) carrying the
    time counters and ``grant_suspend``. The original never resolves; a copy of a copy-spell (no card) just ceases
    to exist and gets no counters.
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("copy_spell", {"spell_from_trigger_event": "instance_id"}),
                EffectSpec("exile", {
                    "target_kind": "trigger_subject", "spell_or_permanent": True,
                    "exile_counters": {"time": _TAIGAM_TIME_COUNTERS}, "grant_suspend": True,
                }),
            ],
            trigger={
                "event": EventType.SPELL_CAST, "condition": {"subject": "you"},
                "is_nth_spell_cast_this_turn": _FLURRY_SPELL_ORDINAL,
            },
        ),
    ]


register("Taigam, Master Opportunist", _taigam_master_opportunist)
