from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "four or more chorus counters on Malcolm".
_CHORUS_THRESHOLD = 4


def _malcolm_alluring_scoundrel() -> list[AbilitySpec]:
    """Flash
    Flying
    Whenever Malcolm deals combat damage to a player, put a chorus counter on it. Draw a card, then discard a card. If there are four or more chorus counters on Malcolm, you may cast the discarded card without paying its mana cost.

    PAR-353 batch 1. Flash and Flying are keywords. The trigger is a self combat-damage-to-player `DAMAGE` head; the
    body puts the counter first (RULE 122.1), opens a `mark_event_log` window (RULE 608.2c, "the discarded card"), draws
    and discards, then offers the free cast during the resolution (RULE 608.2g: it cannot wait) of exactly the card that
    discard put into the graveyard (``discarded_pool``; a discarded land is not a spell and is not offered), only if the
    counter count read at that moment is four or more.
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("add_counters", {"count": 1, "kind": "chorus"}),
                EffectSpec("mark_event_log", {}),
                EffectSpec("draw", {"count": 1}),
                EffectSpec("discard", {"count": 1}),
                EffectSpec("cast_window_exiled_pool", {
                    "pool_zone": "graveyard", "discarded_pool": True, "resolution_local": True, "free": True,
                    "only_spells": True,
                }, condition={"kind": "source_counters", "counter": "chorus", "min": _CHORUS_THRESHOLD}),
            ],
            trigger={"event": EventType.DAMAGE, "condition": {"subject": "self"},
                     "filter": {"combat": True, "is_player": True}},
        ),
    ]


register("Malcolm, Alluring Scoundrel", _malcolm_alluring_scoundrel)
