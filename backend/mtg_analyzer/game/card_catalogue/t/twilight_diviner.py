from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "surveil 2".
SURVEIL_COUNT = 2


def _twilight_diviner() -> list[AbilitySpec]:
    """When this creature enters, surveil 2.
    Whenever one or more other creatures you control enter, if they entered or were cast from a graveyard, create a
    token that's a copy of one of them. This ability triggers only once each turn.

    -- PAR-353. The surveil is the parser's own. The second ability is Kotis's batch trigger (RULE 603.2c: one trigger
    for the creatures that entered together; ``from_zone_or_cast_from: "graveyard"`` keeps those that entered from a
    graveyard or whose spell was cast from one, RULE 601.2a) over *other* creatures, ``limit`` once each turn
    (RULE 603.2i-style "triggers only once each turn"). "One of them" is a resolution-time pick (no target) among those
    members (`choose_objects`, new ``pool_zone: "batch_members"``, the firing event's ``matching_ids``) that then feeds
    Season of Weaving's `copy_permanent` over the picked object: the token copies the copiable values only (RULE 707.2;
    rulings 2025-11-17).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("surveil", {"count": SURVEIL_COUNT})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            raw_text="when ~ enters, surveil 2.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("choose_objects", {
                "action": "select_referent", "what": "creature", "count": 1, "pool_zone": "batch_members",
                "prompt": "Wähle eine Kreatur zum Kopieren",
                "then": [{"type": "copy_permanent", "params": {"target_kind": None, "referent": "previous"}}],
            })],
            trigger={
                "event": "EVENT_BATCH",
                "condition": {"subject": "group", "controller": "you", "other": True, "filter": {"card_type": "creature"}},
                "batch": {"of": EventType.ENTERS_BATTLEFIELD, "min": 1},
                "from_zone_or_cast_from": "graveyard",
                "limit": True,
            },
            raw_text="whenever 1 or more other creatures you control enter, if they entered or were cast from a "
                     "graveyard, create a token that's a copy of 1 of them. this ability triggers only once each turn.",
        ),
    ]


register('Twilight Diviner', _twilight_diviner)
