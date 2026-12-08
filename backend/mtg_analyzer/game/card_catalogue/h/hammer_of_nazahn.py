from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _hammer_of_nazahn() -> list[AbilitySpec]:
    """Indestructible
    Whenever Hammer of Nazahn or another Equipment you control enters, you may attach that Equipment to target
    creature you control.
    Equipped creature gets +2/+0 and has indestructible.
    Equip {4}

    -- PAR-336. The trigger is Sigarda's Aid's own shape (`attach_triggering_permanent`, the mover is the
    triggering Equipment per RULE 603.3d, the destination target is optional). Hammer is itself an Equipment you
    control, so the group head "an Equipment you control enters" already includes "Hammer of Nazahn or another".
    The static pair and the keywords are the parser's own claims.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("attach_triggering_permanent", {"target_kind": "creature_you_control", "optional": True})],
            trigger={
                "event": EventType.ENTERS_BATTLEFIELD,
                "condition": {"subject": "group", "type": "artifact", "subtypes": ["equipment"], "controller": "you"},
            },
        ),
        AbilitySpec(
            "static",
            [EffectSpec("anthem", {"power": 2, "toughness": 0, "affects": "attached_permanent"}),
             EffectSpec("grant_keyword", {"affects": "attached_permanent", "keywords": ["indestructible"]})],
            raw_text="equipped creature gets +2/+0 and has indestructible.",
        ),
    ]


register("Hammer of Nazahn", _hammer_of_nazahn)
