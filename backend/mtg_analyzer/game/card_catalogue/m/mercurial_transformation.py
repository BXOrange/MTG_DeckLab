from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _mercurial_transformation() -> list[AbilitySpec]:
    """Until end of turn, target nonland permanent loses all abilities and becomes your choice of a blue Frog creature with base power and toughness 1/1 or a blue Octopus creature with base power and toughness 4/4.

    PAR-342. The target is announced with the spell; Frog or Octopus is chosen as it resolves (RULE 608.2d, Urborg's
    shape). Each option is three `grant_until` effects until end of turn on the announced permanent: layer 6 loses all
    abilities, layer 4 adds the creature type with the chosen creature subtype (replacing the old subtypes, RULE 205.1a
    / 613.4b) and base P/T, layer 5 sets blue.
    """
    def becomes(subtype: str, power: int, toughness: int) -> list[dict]:
        def until_eot(static: dict) -> dict:
            return {"type": "grant_until", "params": {"static": static, "duration": "end_of_turn",
                                                      "target_kind": "nonland_permanent"}}
        return [
            until_eot({"type": "remove_all_abilities", "params": {}}),
            until_eot({"type": "type_change", "params": {
                "add_types": ["creature"], "set_subtypes": [subtype], "power": power, "toughness": toughness}}),
            until_eot({"type": "color_change", "params": {"colors": ["U"], "set": True}}),
        ]

    return [AbilitySpec("spell_effect", [EffectSpec("choose_effect_on_resolution", {
        "options": [becomes("Frog", 1, 1), becomes("Octopus", 4, 4)],
        "descriptions": ["Blue Frog 1/1", "Blue Octopus 4/4"],
        "target_kind": "nonland_permanent",
    })])]


register("Mercurial Transformation", _mercurial_transformation)
