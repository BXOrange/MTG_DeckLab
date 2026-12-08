from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _arid_archway() -> list[AbilitySpec]:
    """This land enters tapped.
    When this land enters, return a land you control to its owner's hand. If another Desert was returned this way, surveil 1.
    {T}: Add {C}{C}.

    The tapped entry and the mana ability come from the printed text outside the catalogue. The trigger is the
    Karoo-land bounce (`choose_objects` ``return_to_hand``) inside a `mark_event_log` window (RULE 608.2c: "this way"),
    then `surveil` gated on the ``returned`` pool holding a Desert. "Another" (RULE 201.5) is the second operand: only
    one land comes back, so a Desert that returned while this land is still on the battlefield was another one; when
    this land bounced itself it is in hand and the gate fails.
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("mark_event_log", {}),
                EffectSpec("choose_objects", {
                    "action": "return_to_hand", "what": "land", "count": 1, "excludes_source": False,
                    "permanent_filter": {"card_type": "land"},
                }),
                EffectSpec("surveil", {"count": 1}, condition={"kind": "all", "conditions": [
                    {"kind": "this_way_pool", "pool": "returned", "subtype": "Desert"},
                    {"kind": "source_on_battlefield"},
                ]}),
            ],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Arid Archway", _arid_archway)
