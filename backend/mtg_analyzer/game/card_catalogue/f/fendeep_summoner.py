from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _fendeep_summoner() -> list[AbilitySpec]:
    """{T}: Up to two target Swamps each become 3/5 Treefolk Warrior creatures in addition to their other types
    until end of turn.

    RULE 205.1b / 613.1d: a layer 4 `type_change` adds the creature type and subtypes and sets 3/5, so the Swamps
    stay lands (and Swamps). Targets are lands narrowed to Swamps by the filter.
    """
    return [
        AbilitySpec(
            "activated",
            [EffectSpec("grant_until", {
                "duration": "end_of_turn", "target_kind": "land", "count": 2, "count_max": 2, "optional": True,
                "creature_filter": {"subtype": "swamp"},
                "static": {"type": "type_change", "params": {
                    "add_types": ["creature"], "add_subtypes": ["Treefolk", "Warrior"], "power": 3, "toughness": 5}},
            })],
            cost={"text": "{T}"},
        ),
    ]


register("Fendeep Summoner", _fendeep_summoner)
