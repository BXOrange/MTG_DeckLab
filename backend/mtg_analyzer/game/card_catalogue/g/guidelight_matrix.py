from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _guidelight_matrix() -> list[AbilitySpec]:
    """When this artifact enters, draw a card.
    {2}, {T}: Target Mount you control becomes saddled until end of turn. Activate only as a sorcery.
    {2}, {T}: Target Vehicle you control becomes an artifact creature until end of turn.

    PAR-342. The ETB draw and the Vehicle ability are the parser's own readings. The Mount ability is the Vehicle
    ability's target announcement (``choose_targets`` over "permanent you control" narrowed to the Mount subtype)
    followed by `become_saddled` on that target (RULE 702.171b; `for_each` hands the chosen Mount to `become_saddled`, which now saddles a handed-in target).
    """
    vehicle_pools = {"pools": [{"object": "permanent", "zone": "battlefield",
                                "honours": ["color", "mana_value", "creature_filter"],
                                "emit_controller": True, "attach_host": True}]}
    return [
        AbilitySpec("triggered", [EffectSpec("draw", {"count": 1})],
                    trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
        AbilitySpec(
            "activated",
            [EffectSpec("seq", {"effects": [
                {"type": "choose_targets", "params": {
                    "kinds": ["permanent_you_control"], "count": 1, "optional": False,
                    "creature_filter": {"subtype": "mount"}}},
                {"type": "for_each", "params": {"over": {"targets": True, "simultaneous": True}, "effects": [
                    {"type": "become_saddled", "params": {}}]}},
            ]})],
            cost={"text": "{2}, {T}", "sorcery_speed_only": True},
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("seq", {"effects": [
                {"type": "choose_targets", "params": {
                    "kinds": ["permanent_you_control"], "count": 1, "optional": False,
                    "creature_filter": {"subtype": "vehicle"}}},
                {"type": "for_each", "params": {"over": {"targets": True, "simultaneous": True}, "effects": [
                    {"type": "grant_until", "params": {
                        "static": {"type": "type_change", "params": {
                            "affects": "self", "add_types": ["artifact", "creature"], "pt_selector": "vehicle"}},
                        "duration": "end_of_turn", "target_kind": vehicle_pools}}]}},
            ]})],
            cost={"text": "{2}, {T}"},
        ),
    ]


register("Guidelight Matrix", _guidelight_matrix)
