from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _m_baku_jabari_chieftain() -> list[AbilitySpec]:
    """At the beginning of your end step, if there is no monarch, target opponent becomes the monarch.
    Whenever a creature attacks one of your opponents, if that player is the monarch, that creature gets +1/+1 and gains trample until end of turn.

    PAR-342. The end-step trigger is the parser's own reading. The attack trigger is the group ATTACKS head (any creature
    attacking one of your opponents, RULE 508.1) with the trigger-level ``attacked_player_is_monarch`` intervening-if
    (RULE 603.4, read live off the event's defending player), pumping the attacking creature that fired it.
    """
    return [
        AbilitySpec("triggered", [EffectSpec("become_monarch", {"target_kind": "opponent"}, condition={"kind": "no_monarch"})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "end"}, "phase_relation": "you",
                     "active_if": {"kind": "no_monarch"}}),
        AbilitySpec("triggered", [
            EffectSpec("trigger_subject_referent", {"event_key": "__group_subject__"}),
            EffectSpec("pump", {"power": 1, "toughness": 1, "previous_subject": True, "keywords": ["trample"]}),
        ], trigger={"event": EventType.ATTACKS, "attacked_player_is_monarch": True, "condition": {
            "subject": "group", "controller": "any", "other": False, "attacks_opponent": True, "type": "creature"}}),
    ]


register("M'Baku, Jabari Chieftain", _m_baku_jabari_chieftain)
