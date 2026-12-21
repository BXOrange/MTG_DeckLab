from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _relic_axe() -> list[AbilitySpec]:
    """When this Equipment enters, attach it to target creature you control.
    Equipped creature gets +1/+1. If it's a Warrior, it gets +2/+1 instead.
    Equip {2}

    PAR-342. The enters trigger is the parser's `attach`; Equip {2} is the printed keyword. The "instead" is two
    complementary `anthem` gates on the host (RULE 614.1: a replacement of the +1/+1, not an addition): +1/+1 while
    the equipped creature is not a Warrior, +2/+1 while it is (RULE 205.3m).
    """
    return [
        AbilitySpec("triggered", [EffectSpec("attach", {"target_kind": "creature_you_control"})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}}),
        AbilitySpec("static", [
            EffectSpec("anthem", {"power": 1, "toughness": 1, "affects": "attached_permanent", "active_if": {
                "kind": "not", "condition": {"kind": "is_subtype", "subtype": "Warrior", "of": "attached"}}}),
            EffectSpec("anthem", {"power": 2, "toughness": 1, "affects": "attached_permanent", "active_if": {
                "kind": "is_subtype", "subtype": "Warrior", "of": "attached"}}),
        ]),
    ]


register('Relic Axe', _relic_axe)
