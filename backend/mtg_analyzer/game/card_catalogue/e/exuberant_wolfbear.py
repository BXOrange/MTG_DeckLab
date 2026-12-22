from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _exuberant_wolfbear() -> list[AbilitySpec]:
    """Whenever this creature attacks, you may have the base power and toughness of target Human you control become
    equal to this creature's power and toughness until end of turn.

    PAR-342. The target Human is announced with the trigger; whether to apply the change is the controller's choice as
    it resolves (official ruling), the trigger's ``optional``. The wolfbear's actual power and toughness are measured once
    (`bind`, RULE 608.2h, last known information if it left) and set as a layer-7b `pt_set` on the Human until end of
    turn (RULE 613.4b, 611.2c: later changes to the wolfbear do not follow).
    """
    return [
        AbilitySpec("triggered", [EffectSpec("bind", {
            "name": "becomes_p", "amount": {"kind": "characteristic", "characteristic": "power", "of": "source"},
            "effects": [{"type": "bind", "params": {
                "name": "becomes_t", "amount": {"kind": "characteristic", "characteristic": "toughness", "of": "source"},
                "effects": [{"type": "grant_until", "params": {
                    "target_kind": "creature_you_control", "creature_filter": {"subtype": "Human"},
                    "duration": "end_of_turn",
                    "static": {"type": "pt_set", "params": {"power": "$becomes_p", "toughness": "$becomes_t"}}}}],
            }}],
        })], trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}}, optional=True),
    ]


register("Exuberant Wolfbear", _exuberant_wolfbear)
