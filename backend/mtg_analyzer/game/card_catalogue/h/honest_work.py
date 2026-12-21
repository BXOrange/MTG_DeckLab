from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _honest_work() -> list[AbilitySpec]:
    """Enchant creature an opponent controls
    When this Aura enters, tap enchanted creature and remove all counters from it.
    Enchanted creature loses all abilities and is a Citizen with base power and toughness 1/1 and "{T}: Add {C}" named Humble Merchant. (It loses all other creature types and names.)

    PAR-342. The ETB clause is the parser's own reading; the static is Witness Protection's shape (name layer 3 / type
    layer 4 / abilities layer 6 / base P/T layer 7b) with the granted mana ability listed AFTER `remove_all_abilities`:
    RULE 613.7 orders layer-6 effects by timestamp, so the later grant survives the same Aura's ability loss. Only
    creature *types* are replaced (``set_subtypes``): it stays a creature, and keeps its colour (RULE 205.1b).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "enchant", "quality": "creature", "controller": "not_you"},
                    raw_text="Enchant creature an opponent controls"),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("tap", {"target_kind": "attached_permanent", "untap": False}),
                EffectSpec("trigger_subject_referent", {"referent": "previous_subject", "effects": [
                    {"type": "remove_counters", "params": {"target_kind": {"pools": [{
                        "object": "permanent", "zone": "battlefield",
                        "honours": ["color", "mana_value", "creature_filter"],
                        "emit_controller": True, "attach_host": True}]}}}]}),
            ],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "static",
            [
                EffectSpec("remove_all_abilities", {"affects": "attached_permanent"}),
                EffectSpec("name_change", {"affects": "attached_permanent", "name": "Humble Merchant"}),
                EffectSpec("type_change", {
                    "affects": "attached_permanent", "set_subtypes": ["Citizen"], "power": 1, "toughness": 1,
                }),
                EffectSpec("grant_mana_ability", {"affects": "attached_permanent", "mana": [{"C": 1}]}),
            ],
        ),
    ]


register("Honest Work", _honest_work)
