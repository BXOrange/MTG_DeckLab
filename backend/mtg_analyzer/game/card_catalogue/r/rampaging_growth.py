from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _rampaging_growth() -> list[AbilitySpec]:
    """Search your library for a basic land card, put it onto the battlefield, then shuffle. Until end of turn, that
    land becomes a 4/3 Insect creature with reach and haste. It's still a land.

    PAR-342. The search puts the land onto the battlefield untapped (RULE 701.23); the found land is then animated until
    end of turn by Hunting Wilds' shape: a layer-4 `type_change` adding the creature type and the Insect subtype with
    base 4/3 (RULE 613.4b, "still a land" because types are added, RULE 205.1b), plus a reach and haste grant.
    """
    return [AbilitySpec("spell_effect", [EffectSpec("search", {
        "criteria": {"basic": True}, "destination": "battlefield",
        "then_specs": [{"type": "for_each", "params": {
            "over": {"previous_targets": True}, "effects": [
                {"type": "grant_until", "params": {
                    "duration": "end_of_turn", "target_kind": "permanent",
                    "static": {"type": "type_change", "params": {
                        "affects": "self", "add_types": ["creature"], "add_subtypes": ["Insect"],
                        "power": 4, "toughness": 3}},
                    "extra_statics": [{"type": "grant_keyword", "params": {"affects": "self", "keywords": ["reach", "haste"]}}],
                }},
            ],
        }}],
    })])]


register("Rampaging Growth", _rampaging_growth)
