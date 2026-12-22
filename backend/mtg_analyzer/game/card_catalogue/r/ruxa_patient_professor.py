from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

_YOUR_BLANK_CREATURES = {
    "zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "no_abilities": True},
}


def _ruxa_patient_professor() -> list[AbilitySpec]:
    """Whenever Ruxa enters or attacks, return target creature card with no abilities from your graveyard to your hand.
    Creatures you control with no abilities get +1/+1.
    For each creature you control with no abilities, you may have that creature assign its combat damage as though it
    weren't blocked.

    MEC-197. The trigger is the parser's `return_from_graveyard` shape with the card's ``no_abilities`` qualifier on
    the target (a graveyard card: no rules text, or all abilities lost to Yixlid Jailer). The anthem and the optional
    damage assignment (`combat_restriction` ``damage_as_unblocked``, RULE 510.1c, the attacking player's choice) both
    select the same group, read after layer 6, and neither grants an ability, so they never disqualify a creature.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("return_from_graveyard", {
                "target_kind": "graveyard_creature", "destination": "hand",
                "creature_filter": {"no_abilities": True},
            })],
            trigger={"event": [EventType.ENTERS_BATTLEFIELD, EventType.ATTACKS], "condition": {"subject": "self"}},
            raw_text="whenever ~ enters or attacks, return target creature card with no abilities from your graveyard "
                     "to your hand.",
        ),
        AbilitySpec("static", [EffectSpec("anthem", {
            "affects": dict(_YOUR_BLANK_CREATURES), "power": 1, "toughness": 1,
        })], raw_text="creatures you control with no abilities get +1/+1."),
        AbilitySpec("static", [EffectSpec("combat_restriction", {
            "kind": "damage_as_unblocked", "affects": dict(_YOUR_BLANK_CREATURES),
        })], raw_text="for each creature you control with no abilities, you may have that creature assign its combat "
                      "damage as though it weren't blocked."),
    ]


register("Ruxa, Patient Professor", _ruxa_patient_professor)
