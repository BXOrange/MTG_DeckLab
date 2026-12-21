from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _belligerent_yearling() -> list[AbilitySpec]:
    """Trample
    Whenever another Dinosaur you control enters, you may have this creature's base power become equal to that creature's power until end of turn.

    PAR-342. Trample is the keyword catalogue's. The entering Dinosaur's power is bound once as the ability resolves
    (``characteristic`` of ``trigger_subject``, RULE 608.2h), then a layer-7b `pt_set` on the source sets only the
    power (``toughness`` None leaves it alone). Per the official rulings a later-timestamp set overwrites it and
    modifiers/counters apply on top of the new base (RULE 613.4).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "trample"}, raw_text="Trample"),
        AbilitySpec(
            "triggered",
            [EffectSpec("bind", {
                "name": "p", "amount": {"kind": "characteristic", "characteristic": "power", "of": "trigger_subject"},
                "effects": [{"type": "grant_until", "params": {
                    "static": {"type": "pt_set", "params": {"affects": "self", "power": "$p", "toughness": None}},
                    "duration": "end_of_turn", "target_kind": None, "self_subject": True}}],
            })],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {
                "subject": "group", "controller": "you", "other": True, "subtypes": ["dinosaur"], "nontoken": False}},
            optional=True,
        ),
    ]


register("Belligerent Yearling", _belligerent_yearling)
