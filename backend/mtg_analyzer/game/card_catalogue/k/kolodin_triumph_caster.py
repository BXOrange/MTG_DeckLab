from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _kolodin_triumph_caster() -> list[AbilitySpec]:
    """Mounts and Vehicles you control have haste.
    Whenever a Mount you control enters, it becomes saddled until end of turn.
    Whenever a Vehicle you control enters, it becomes an artifact creature until end of turn.

    The haste grant and the Vehicle trigger are the parser's own readings. The Mount trigger is the same group
    trigger with ``become_saddled`` acting on the entering Mount (RULE 702.171b, ``previous_subject`` is "it").
    """
    return [
        AbilitySpec("static", [EffectSpec("grant_keyword", {
            "affects": {"zone": "battlefield", "of": "you", "filter": {"any_of": [
                {"card_type": "creature", "subtype": "Mount"}, {"card_type": "artifact", "subtype": "Vehicle"}]}},
            "keywords": ["haste"],
        })]),
        AbilitySpec(
            "triggered",
            [EffectSpec("trigger_subject_referent", {"referent": "trigger_subject", "effects": [
                {"type": "become_saddled", "params": {"previous_subject": True}}], "event_key": "__group_subject__"})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {
                "subject": "group", "controller": "you", "other": False, "subtypes": ["mount"], "nontoken": False}},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("trigger_subject_referent", {"referent": "trigger_subject", "effects": [
                {"type": "grant_until", "params": {
                    "static": {"type": "type_change", "params": {
                        "affects": "self", "add_types": ["artifact", "creature"], "pt_selector": "vehicle"}},
                    "duration": "end_of_turn",
                    "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield",
                                               "honours": ["color", "mana_value", "creature_filter"],
                                               "emit_controller": True, "attach_host": True}]}}}],
                "event_key": "__group_subject__"})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {
                "subject": "group", "controller": "you", "other": False, "subtypes": ["vehicle"], "nontoken": False}},
        ),
    ]


register("Kolodin, Triumph Caster", _kolodin_triumph_caster)
