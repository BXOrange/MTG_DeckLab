from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _bloodspore_thrinax() -> list[AbilitySpec]:
    """Devour 1 (As this creature enters, you may sacrifice any number of creatures. It enters with that many +1/+1
    counters on it.)
    Each other creature you control enters with an additional X +1/+1 counters on it, where X is the number of
    +1/+1 counters on this creature.

    RULE 614.1c / 122.6: Devour is the engine's keyword. The grant is the `extra_etb_counter` replacement over each
    other creature, X read live off the Thrinax as the creature enters.
    """
    return [
        AbilitySpec("static", [EffectSpec("extra_etb_counter", {
            "kind": "+1/+1", "filter": {"card_type": "creature"}, "other": True,
            "count_selector": "plus_one_counters_on_source",
        })]),
    ]


register("Bloodspore Thrinax", _bloodspore_thrinax)
