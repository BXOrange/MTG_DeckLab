from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _ballroom_brawlers() -> list[AbilitySpec]:
    """Whenever this creature attacks, this creature and up to one other target creature you control both gain your choice of first strike or lifelink until end of turn.

    PAR-342. The optional ("up to one", RULE 115.1a) other creature you control is announced with the trigger; first
    strike or lifelink is chosen as it resolves (RULE 608.2d), once for both creatures ("both gain your choice"). Each
    option is two `pump` keyword grants until end of turn, one on this creature and one on the announced target.
    """
    def both(slug: str) -> list[dict]:
        return [
            {"type": "pump", "params": {"power": 0, "toughness": 0, "keywords": [slug]}},
            {"type": "pump", "params": {"power": 0, "toughness": 0, "keywords": [slug], "target_kind": "other_creature_you_control"}},
        ]

    return [AbilitySpec("triggered", [EffectSpec("choose_effect_on_resolution", {
        "options": [both("first_strike"), both("lifelink")],
        "descriptions": ["First strike", "Lifelink"],
        "target_kind": "other_creature_you_control", "optional": True,
    })], trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}})]


register("Ballroom Brawlers", _ballroom_brawlers)
